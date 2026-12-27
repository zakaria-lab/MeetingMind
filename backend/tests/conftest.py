"""Fixtures de base de données partagées par les tests.

Toute la suite tourne sur un PostgreSQL réel (seule base prise en charge) :
la base de test ``TEST_DATABASE_URL`` (par défaut ``meetingmind_test`` du
Postgres local de ``docker-compose.yml``). Le schéma y est créé par
``alembic upgrade head``, exactement comme en production.

Chaque test démarre sur des tables vides (base isolée par test).
"""

import os
from pathlib import Path
from typing import Callable, Generator

import pytest
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.config import settings
from app.db import build_engine

BACKEND_DIR = Path(__file__).resolve().parent.parent
APP_TABLES = (
    "transcript_segments",
    "recordings",
    "discussion_points",
    "open_points",
    "tasks",
    "decisions",
    "meetings",
    "contacts",
)


def get_test_database_url() -> str:
    """Retourne l'URL PostgreSQL de la base de test."""
    return os.environ.get("TEST_DATABASE_URL") or settings.TEST_DATABASE_URL


def alembic_config(url: str) -> Config:
    """Construit une configuration Alembic pointant vers ``url``."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    config.attributes["skip_logging"] = True
    return config


def _check_not_dev_database(url: str) -> None:
    """Refuse de lancer les tests sur la base de développement."""
    if url == settings.DATABASE_URL:
        raise RuntimeError(
            "TEST_DATABASE_URL est identique à DATABASE_URL : les tests vident "
            "les tables, utilisez une base dédiée (ex. meetingmind_test)."
        )


def _clean_tables(engine: Engine) -> None:
    """Vide les tables applicatives entre deux tests."""
    with engine.begin() as connection:
        connection.execute(
            text("TRUNCATE TABLE " + ", ".join(APP_TABLES) + " RESTART IDENTITY CASCADE")
        )


@pytest.fixture(scope="session")
def db_engine() -> Generator[Engine, None, None]:
    """Moteur de test sur PostgreSQL, schéma recréé par Alembic."""
    url = get_test_database_url()
    _check_not_dev_database(url)
    engine = build_engine(url)
    try:
        with engine.connect():
            pass
    except OperationalError as exc:
        pytest.exit(
            "PostgreSQL de test injoignable. Lancez « docker compose up -d db » "
            f"ou vérifiez TEST_DATABASE_URL. Détail : {exc.orig}",
            returncode=2,
        )
    config = alembic_config(url)
    # Repart d'un schéma vierge : vérifie aussi que downgrade fonctionne.
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session_factory(db_engine: Engine) -> Generator[Callable[[], Session], None, None]:
    """Fabrique de sessions sur des tables vides, nettoyées après le test."""
    _clean_tables(db_engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    yield factory
    _clean_tables(db_engine)
