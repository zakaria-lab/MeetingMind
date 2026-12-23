"""Intégration n8n : annuaire des contacts, statut d'envoi et identifiant d'événement.

- Table ``contacts`` (nom, e-mail, owner_id) : remplace l'annuaire codé en dur
  dans le nœud Code de n8n. Nom unique par propriétaire, sans tenir compte de
  la casse (``NULLS NOT DISTINCT`` : unique aussi en mode local, owner_id NULL ;
  disponible depuis PostgreSQL 15, donc en local comme sur Supabase).
- ``meetings`` : statut du dernier envoi vers n8n (``envoye`` / ``echec``),
  date et message d'erreur.
- ``tasks.calendar_event_id`` : identifiant de l'événement Google Calendar
  renvoyé par n8n, pour mettre à jour l'événement au lieu d'en créer un autre.
- Même sécurité que les autres tables : RLS activée, droits de l'API publique
  (anon, authenticated) révoqués.

Révision : 0003
Révision parente : 0002
Créée le : 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

API_ROLES = ("anon", "authenticated")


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


def upgrade() -> None:
    """Crée la table contacts et ajoute les colonnes de suivi n8n."""
    op.create_table(
        "contacts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("nom", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contacts")),
    )
    op.create_index(op.f("ix_contacts_owner_id"), "contacts", ["owner_id"])
    op.create_index(
        "uq_contacts_owner_id_nom",
        "contacts",
        ["owner_id", sa.text("lower(nom)")],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )
    _secure_table("contacts")

    op.add_column("meetings", sa.Column("envoi_n8n_statut", sa.Text(), nullable=True))
    op.add_column(
        "meetings",
        sa.Column("envoi_n8n_date", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("meetings", sa.Column("envoi_n8n_erreur", sa.Text(), nullable=True))
    op.create_check_constraint(
        op.f("ck_meetings_envoi_n8n_statut"),
        "meetings",
        "envoi_n8n_statut IN ('envoye', 'echec')",
    )

    op.add_column("tasks", sa.Column("calendar_event_id", sa.Text(), nullable=True))


def downgrade() -> None:
    """Retire les colonnes de suivi n8n et la table contacts."""
    op.drop_column("tasks", "calendar_event_id")
    op.drop_constraint(op.f("ck_meetings_envoi_n8n_statut"), "meetings", type_="check")
    op.drop_column("meetings", "envoi_n8n_erreur")
    op.drop_column("meetings", "envoi_n8n_date")
    op.drop_column("meetings", "envoi_n8n_statut")
    op.drop_table("contacts")
