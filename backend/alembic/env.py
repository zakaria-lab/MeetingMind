"""Environnement d'exécution des migrations Alembic.

L'URL de connexion vient, par ordre de priorité :
1. de ``config.attributes["database_url"]`` (utilisé par les tests) ;
2. de ``settings.DATABASE_URL`` (variable d'environnement ou ``.env``).
"""

from logging.config import fileConfig

from alembic import context

from app.config import settings
from app.db import build_engine
from app.models import Base

config = context.config

# Les tests demandent de ne pas reconfigurer la journalisation (pytest/caplog).
if config.config_file_name is not None and not config.attributes.get("skip_logging"):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    """Retourne l'URL de la base ciblée par la migration."""
    return config.attributes.get("database_url") or settings.DATABASE_URL


def run_migrations_offline() -> None:
    """Génère le SQL des migrations sans connexion (``alembic upgrade head --sql``)."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Applique les migrations sur une connexion réelle."""
    engine = build_engine(
        _database_url(),
        disable_prepared_statements=settings.DB_DISABLE_PREPARED_STATEMENTS,
    )
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
