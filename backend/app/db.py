"""Moteur SQLAlchemy et gestion des sessions.

Le schéma n'est plus créé au démarrage : il est géré par les migrations
Alembic (``alembic upgrade head``, voir ``backend/alembic/``).
"""

import logging
from typing import Any, Callable, Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)

POSTGRES_URL_PREFIX = "postgresql+psycopg://"


def build_engine(url: str, disable_prepared_statements: bool = False) -> Engine:
    """Construit un moteur SQLAlchemy PostgreSQL (seule base prise en charge).

    Args:
        url (str): URL SQLAlchemy ``postgresql+psycopg://...``.
        disable_prepared_statements (bool): Désactive les requêtes préparées de
            psycopg, nécessaire derrière le pooler Supabase en mode transaction.

    Returns:
        Engine: Moteur prêt à l'emploi.

    Raises:
        ValueError: Si l'URL ne désigne pas PostgreSQL avec le pilote psycopg.
    """
    if not url.startswith(POSTGRES_URL_PREFIX):
        raise ValueError(
            f"URL de base de données non prise en charge : elle doit commencer par "
            f"« {POSTGRES_URL_PREFIX} » (PostgreSQL, pilote psycopg v3). "
            "SQLite n'est plus pris en charge : mettez à jour DATABASE_URL dans .env. "
            "Attention : une variable d'environnement DATABASE_URL (par exemple "
            "définie dans la session PowerShell avec $env:DATABASE_URL) a priorité "
            "sur .env ; supprimez-la avec « Remove-Item Env:DATABASE_URL »."
        )
    connect_args: dict[str, Any] = {}
    if disable_prepared_statements:
        # psycopg 3 : prepare_threshold=None désactive toute préparation.
        connect_args["prepare_threshold"] = None

    return create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
        echo=False,
    )


engine = build_engine(
    settings.DATABASE_URL,
    disable_prepared_statements=settings.DB_DISABLE_PREPARED_STATEMENTS,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db() -> Generator[Session, None, None]:
    """Fournit une session de base de données avec fermeture automatique.

    Yields:
        Session: Session SQLAlchemy active.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_factory() -> Callable[[], Session]:
    """Dépendance FastAPI : fabrique de sessions pour les tâches de fond.

    Une tâche de fond s'exécute après la réponse, quand la session de la
    requête est fermée : elle ouvre donc sa propre session.
    """
    return SessionLocal
