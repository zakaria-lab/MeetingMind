"""Enregistrement de réunions complètes et compte rendu structuré (phase 4).

- ``recordings`` : session d'enregistrement (statut, consentement obligatoire,
  morceaux reçus, durée, erreur, suppression de l'audio, réunion créée).
- ``transcript_segments`` : segments horodatés issus de Whisper, éditables
  pendant la relecture (locuteur « Intervenant N » renommé par l'utilisateur).
- ``discussion_points`` et ``open_points`` : grands points discutés et
  questions non tranchées, avec citation ``source`` et statut « à vérifier ».
- ``debut_secondes`` sur ``decisions`` et ``tasks`` : début du passage cité,
  calculé par le code à partir des segments (jamais par le LLM).
- ``meetings.origine`` : ``import`` (défaut, réunions existantes) ou
  ``enregistrement``.
- Même sécurité que les autres tables : RLS activée, droits de l'API publique
  (anon, authenticated) révoqués.

Révision : 0004
Révision parente : 0003
Créée le : 2026-12-23
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

API_ROLES = ("anon", "authenticated")
RECORDING_STATUSES = (
    "enregistrement", "en_attente", "transcription", "relecture", "analyse", "termine", "erreur",
)
NEW_TABLES = ("discussion_points", "open_points", "recordings", "transcript_segments")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    """Expression SQL « colonne IN (...) » (identique à celle des modèles)."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def _secure_table(table: str) -> None:
    """Active la RLS et révoque les droits des rôles de l'API publique (s'ils existent)."""
    op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
    for role in API_ROLES:
        op.execute(
            "DO $$ BEGIN "
            f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
            f"REVOKE ALL ON TABLE public.{table} FROM {role}; "
            "END IF; END $$"
        )


def _point_columns() -> list[sa.Column]:
    """Colonnes communes aux points discutés et aux points ouverts."""
    return [
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("a_verifier", sa.Boolean(), nullable=False),
        sa.Column("raison_verification", sa.Text(), nullable=True),
        sa.Column("debut_secondes", sa.Float(), nullable=True),
    ]


def upgrade() -> None:
    """Crée les tables d'enregistrement et de compte rendu structuré."""
    op.add_column(
        "meetings",
        sa.Column("origine", sa.Text(), server_default="import", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_meetings_origine"), "meetings", _in_list("origine", ("import", "enregistrement"))
    )
    op.add_column("decisions", sa.Column("debut_secondes", sa.Float(), nullable=True))
    op.add_column("tasks", sa.Column("debut_secondes", sa.Float(), nullable=True))

    op.create_table(
        "discussion_points",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("meeting_id", sa.Integer(), nullable=False),
        sa.Column("ordre", sa.Integer(), nullable=False),
        sa.Column("titre", sa.Text(), nullable=False),
        sa.Column("synthese", sa.Text(), nullable=False),
        *_point_columns(),
        sa.ForeignKeyConstraint(
            ["meeting_id"], ["meetings.id"], ondelete="CASCADE",
            name=op.f("fk_discussion_points_meeting_id_meetings"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discussion_points")),
    )
    op.create_index(op.f("ix_discussion_points_meeting_id"), "discussion_points", ["meeting_id"])

    op.create_table(
        "open_points",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("meeting_id", sa.Integer(), nullable=False),
        sa.Column("ordre", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        *_point_columns(),
        sa.ForeignKeyConstraint(
            ["meeting_id"], ["meetings.id"], ondelete="CASCADE",
            name=op.f("fk_open_points_meeting_id_meetings"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_open_points")),
    )
    op.create_index(op.f("ix_open_points_meeting_id"), "open_points", ["meeting_id"])

    op.create_table(
        "recordings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("titre", sa.Text(), nullable=False),
        sa.Column("date_reunion", sa.Date(), nullable=False),
        sa.Column("statut", sa.Text(), nullable=False),
        sa.Column("consentement", sa.Boolean(), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("nb_morceaux", sa.Integer(), nullable=False),
        sa.Column("taille_octets", sa.Integer(), nullable=False),
        sa.Column("duree_secondes", sa.Float(), nullable=True),
        sa.Column("message_erreur", sa.Text(), nullable=True),
        sa.Column("audio_supprime", sa.Boolean(), nullable=False),
        sa.Column("meeting_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(_in_list("statut", RECORDING_STATUSES), name=op.f("ck_recordings_statut")),
        sa.CheckConstraint("consentement", name=op.f("ck_recordings_consentement")),
        sa.ForeignKeyConstraint(
            ["meeting_id"], ["meetings.id"], ondelete="SET NULL",
            name=op.f("fk_recordings_meeting_id_meetings"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recordings")),
    )
    op.create_index(op.f("ix_recordings_owner_id"), "recordings", ["owner_id"])
    op.create_index(op.f("ix_recordings_statut"), "recordings", ["statut"])
    op.create_index(op.f("ix_recordings_meeting_id"), "recordings", ["meeting_id"])

    op.create_table(
        "transcript_segments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("recording_id", sa.Integer(), nullable=False),
        sa.Column("ordre", sa.Integer(), nullable=False),
        sa.Column("debut", sa.Float(), nullable=False),
        sa.Column("fin", sa.Float(), nullable=False),
        sa.Column("locuteur", sa.Text(), nullable=False),
        sa.Column("texte", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["recording_id"], ["recordings.id"], ondelete="CASCADE",
            name=op.f("fk_transcript_segments_recording_id_recordings"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcript_segments")),
    )
    op.create_index(
        op.f("ix_transcript_segments_recording_id"), "transcript_segments", ["recording_id"]
    )

    if op.get_context().dialect.name == "postgresql":
        for table in NEW_TABLES:
            _secure_table(table)


def downgrade() -> None:
    """Supprime les tables et colonnes de la phase 4."""
    op.drop_table("transcript_segments")
    op.drop_table("recordings")
    op.drop_table("open_points")
    op.drop_table("discussion_points")
    op.drop_column("tasks", "debut_secondes")
    op.drop_column("decisions", "debut_secondes")
    op.drop_constraint(op.f("ck_meetings_origine"), "meetings", type_="check")
    op.drop_column("meetings", "origine")
