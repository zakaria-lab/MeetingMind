"""Row Level Security sur toutes les tables applicatives.

- RLS activée sans aucune politique : d'après la documentation Supabase,
  « RLS with no policies denies every request » pour les rôles de l'API
  publique (anon, authenticated).
- Les droits accordés automatiquement par Supabase à anon et authenticated
  sur les tables de public sont révoqués (défense en profondeur).
- Le backend se connecte avec le rôle propriétaire (postgres sur Supabase,
  qui a l'attribut BYPASSRLS) : il n'est pas concerné.

Les rôles anon et authenticated n'existent que sur Supabase (ou dans le
Postgres local qui les simule) : la révocation est conditionnelle pour que la
migration fonctionne sur n'importe quel PostgreSQL. Sans effet sur SQLite.

Révision : 0002
Révision parente : 0001
Créée le : 2026-12-21
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("meetings", "decisions", "tasks")
API_ROLES = ("anon", "authenticated")


def _revoke_sql(table: str, role: str) -> str:
    """Construit un bloc SQL qui révoque les droits d'un rôle s'il existe."""
    return (
        "DO $$ BEGIN "
        f"IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
        f"REVOKE ALL ON TABLE public.{table} FROM {role}; "
        "END IF; END $$"
    )


def upgrade() -> None:
    """Active la RLS et retire les droits des rôles de l'API publique."""
    if op.get_context().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        for role in API_ROLES:
            op.execute(_revoke_sql(table, role))


def downgrade() -> None:
    """Désactive la RLS (les droits révoqués ne sont pas rétablis)."""
    if op.get_context().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
