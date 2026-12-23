"""Tests du schéma PostgreSQL, des migrations Alembic et de la sécurité (RLS).

Ils s'exécutent sur la base PostgreSQL de test (voir conftest.py).
"""

from datetime import date
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

import app.db as app_db
from app.models import Base, Meeting, Task

APP_DIR = Path(__file__).resolve().parent.parent / "app"
TABLES = (
    "meetings", "decisions", "tasks", "contacts",
    "recordings", "transcript_segments", "discussion_points", "open_points",
)

def _insert_meeting(engine: Engine) -> int:
    """Insère une réunion minimale et retourne son identifiant."""
    with engine.begin() as connection:
        return connection.execute(
            text(
                "INSERT INTO meetings (titre, date_reunion, transcription, statut, created_at) "
                "VALUES ('Réunion test', '2026-12-01', 'Alice : Bonjour.', 'brouillon', "
                "CURRENT_TIMESTAMP) RETURNING id"
            )
        ).scalar_one()


# ==============================================================================
# Démarrage de l'API : plus de create_all
# ==============================================================================


def test_api_startup_does_not_create_schema() -> None:
    """Le démarrage de l'API ne crée plus le schéma : Alembic s'en charge."""
    assert not hasattr(app_db, "init_db")
    for module in ("main.py", "db.py"):
        source = (APP_DIR / module).read_text(encoding="utf-8")
        assert "create_all(" not in source, module


def test_engine_rejects_non_postgres_url() -> None:
    """Seul PostgreSQL (pilote psycopg) est accepté : SQLite est refusé."""
    with pytest.raises(ValueError, match="PostgreSQL"):
        app_db.build_engine("sqlite:///./meetingmind.db")


# ==============================================================================
# Contraintes
# ==============================================================================


def test_check_constraint_rejects_unknown_meeting_status(db_session_factory) -> None:
    """Un statut de réunion hors liste est refusé par la base (CHECK)."""
    session = db_session_factory()
    try:
        session.add(
            Meeting(
                titre="X",
                date_reunion=date(2026, 12, 1),
                transcription="Alice : Bonjour.",
                statut="archivee",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
    finally:
        session.rollback()
        session.close()


def test_check_constraint_rejects_unknown_task_status(db_session_factory) -> None:
    """Un statut de tâche hors liste est refusé par la base (CHECK)."""
    session = db_session_factory()
    try:
        meeting = Meeting(
            titre="X", date_reunion=date(2026, 12, 1), transcription="Alice : Bonjour."
        )
        session.add(meeting)
        session.commit()
        session.add(
            Task(
                meeting_id=meeting.id,
                description="Tâche",
                source="Bonjour.",
                statut="annulee",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
    finally:
        session.rollback()
        session.close()


# ==============================================================================
# Schéma PostgreSQL issu des migrations
# ==============================================================================


def test_migrations_match_models(db_engine: Engine, db_session_factory) -> None:
    """Le schéma créé par Alembic correspond exactement aux modèles SQLAlchemy."""
    with db_engine.connect() as connection:
        context = MigrationContext.configure(connection)
        differences = compare_metadata(context, Base.metadata)
    assert differences == []


def test_timestamps_are_timestamptz(db_engine: Engine, db_session_factory) -> None:
    """Les horodatages sont stockés en « timestamp with time zone »."""
    with db_engine.connect() as connection:
        data_type = connection.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_name = 'meetings' AND column_name = 'created_at'"
            )
        ).scalar_one()
    assert data_type == "timestamp with time zone"


def test_expected_indexes_exist(db_engine: Engine, db_session_factory) -> None:
    """Les index demandés existent (date de réunion, statut, échéance, réunion, propriétaire)."""
    expected = {
        "ix_meetings_date_reunion",
        "ix_meetings_owner_id",
        "ix_tasks_statut",
        "ix_tasks_echeance_date",
        "ix_tasks_meeting_id",
        "ix_tasks_owner_id",
        "ix_decisions_meeting_id",
    }
    with db_engine.connect() as connection:
        found = set(
            connection.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
            ).scalars()
        )
    assert expected <= found


def test_foreign_keys_cascade_in_database(db_engine: Engine, db_session_factory) -> None:
    """Supprimer une réunion en SQL brut supprime ses décisions et tâches (ON DELETE CASCADE)."""
    meeting_id = _insert_meeting(db_engine)
    with db_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO tasks (meeting_id, description, statut, source, a_verifier) "
                "VALUES (:m, 'Tâche', 'a_faire', 'Bonjour.', false)"
            ),
            {"m": meeting_id},
        )
        connection.execute(
            text(
                "INSERT INTO decisions (meeting_id, texte, source, a_verifier) "
                "VALUES (:m, 'Décision', 'Bonjour.', false)"
            ),
            {"m": meeting_id},
        )
        connection.execute(text("DELETE FROM meetings WHERE id = :m"), {"m": meeting_id})
        remaining = connection.execute(
            text(
                "SELECT (SELECT count(*) FROM tasks) + (SELECT count(*) FROM decisions)"
            )
        ).scalar_one()
    assert remaining == 0


# ==============================================================================
# Sécurité Supabase : Row Level Security
# ==============================================================================


def test_rls_enabled_on_all_tables(db_engine: Engine, db_session_factory) -> None:
    """La RLS est activée sur toutes les tables applicatives."""
    with db_engine.connect() as connection:
        rows = dict(
            connection.execute(
                text(
                    "SELECT relname, relrowsecurity FROM pg_class "
                    "WHERE relname = ANY(:tables) AND relkind = 'r'"
                ),
                {"tables": list(TABLES)},
            ).all()
        )
    assert rows == {table: True for table in TABLES}


def _api_roles_exist(engine: Engine) -> bool:
    """Indique si les rôles anon et authenticated existent (Supabase ou docker local)."""
    with engine.connect() as connection:
        count = connection.execute(
            text("SELECT count(*) FROM pg_roles WHERE rolname IN ('anon', 'authenticated')")
        ).scalar_one()
    return count == 2


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_api_roles_have_no_privileges(
    db_engine: Engine, db_session_factory, role: str
) -> None:
    """Les rôles de l'API publique ne peuvent pas lire les tables (droits révoqués)."""
    if not _api_roles_exist(db_engine):
        pytest.skip("Rôles anon/authenticated absents de cette base.")
    _insert_meeting(db_engine)
    for table in TABLES:
        with db_engine.connect() as connection:
            connection.execute(text(f"SET LOCAL ROLE {role}"))
            with pytest.raises(ProgrammingError, match="permission denied"):
                connection.execute(text(f"SELECT * FROM {table}"))
            connection.rollback()


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_rls_hides_rows_even_with_select_grant(
    db_engine: Engine, db_session_factory, role: str
) -> None:
    """Même si un droit SELECT était rétabli par erreur, la RLS sans politique ne renvoie aucune ligne."""
    if not _api_roles_exist(db_engine):
        pytest.skip("Rôles anon/authenticated absents de cette base.")
    _insert_meeting(db_engine)
    with db_engine.connect() as connection:
        # Tout se passe dans une transaction annulée : le droit n'est jamais conservé.
        connection.execute(text(f"GRANT SELECT ON meetings TO {role}"))
        connection.execute(text(f"SET LOCAL ROLE {role}"))
        visible = connection.execute(text("SELECT count(*) FROM meetings")).scalar_one()
        connection.rollback()
    assert visible == 0


def test_backend_role_bypasses_rls(db_engine: Engine, db_session_factory) -> None:
    """Le rôle du backend (propriétaire des tables) lit les données malgré la RLS."""
    _insert_meeting(db_engine)
    with db_engine.connect() as connection:
        visible = connection.execute(text("SELECT count(*) FROM meetings")).scalar_one()
    assert visible == 1
