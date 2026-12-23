"""Schéma initial : réunions, décisions et tâches.

Reprend fidèlement les tables existantes (meetings, decisions, tasks avec
a_verifier et raison_verification), avec les types propres à PostgreSQL :
timestamptz, Text, CHECK sur les statuts, ON DELETE CASCADE, index et
colonne owner_id (uuid, nullable) prête pour l'authentification.

Révision : 0001
Révision parente : aucune
Créée le : 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crée les tables meetings, decisions et tasks."""
    op.create_table(
        "meetings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("titre", sa.Text(), nullable=False),
        sa.Column("date_reunion", sa.Date(), nullable=False),
        sa.Column("transcription", sa.Text(), nullable=False),
        sa.Column("resume", sa.Text(), nullable=True),
        sa.Column("statut", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "statut IN ('brouillon', 'valide')", name=op.f("ck_meetings_statut")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meetings")),
    )
    op.create_index(op.f("ix_meetings_owner_id"), "meetings", ["owner_id"])
    op.create_index(op.f("ix_meetings_date_reunion"), "meetings", ["date_reunion"])

    op.create_table(
        "decisions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("meeting_id", sa.Integer(), nullable=False),
        sa.Column("texte", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("a_verifier", sa.Boolean(), nullable=False),
        sa.Column("raison_verification", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_decisions_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decisions")),
    )
    op.create_index(op.f("ix_decisions_meeting_id"), "decisions", ["meeting_id"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("meeting_id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("responsable", sa.Text(), nullable=True),
        sa.Column("echeance_texte", sa.Text(), nullable=True),
        sa.Column("echeance_date", sa.Date(), nullable=True),
        sa.Column("statut", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("a_verifier", sa.Boolean(), nullable=False),
        sa.Column("raison_verification", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "statut IN ('a_faire', 'en_cours', 'terminee')",
            name=op.f("ck_tasks_statut"),
        ),
        sa.ForeignKeyConstraint(
            ["meeting_id"],
            ["meetings.id"],
            name=op.f("fk_tasks_meeting_id_meetings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
    )
    op.create_index(op.f("ix_tasks_meeting_id"), "tasks", ["meeting_id"])
    op.create_index(op.f("ix_tasks_owner_id"), "tasks", ["owner_id"])
    op.create_index(op.f("ix_tasks_statut"), "tasks", ["statut"])
    op.create_index(op.f("ix_tasks_echeance_date"), "tasks", ["echeance_date"])


def downgrade() -> None:
    """Supprime les tables (ordre inverse des dépendances)."""
    op.drop_table("tasks")
    op.drop_table("decisions")
    op.drop_table("meetings")
