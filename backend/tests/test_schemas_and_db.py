"""Tests de validation des schémas Pydantic et des opérations de base de données."""

from datetime import date
import pytest
from pydantic import ValidationError

from app.models import Decision, Meeting, Task
from app.schemas import ExtractedDecision, ExtractedTask, ExtractionResult


# ==============================================================================
# Tests Schémas LLM (ExtractionResult, ExtractedDecision, ExtractedTask)
# ==============================================================================


def test_valid_json_extraction_result() -> None:
    """Vérifie la conformité de validation d'un JSON valide selon ExtractionResult."""
    valid_payload = {
        "resume": "Réunion de cadrage trimestriel.",
        "sujets": ["Budget", "Recrutement"],
        "decisions": [
            {
                "texte": "Validation du budget Q3.",
                "source": "Marc : Nous validons le budget Q3.",
            }
        ],
        "taches": [
            {
                "description": "Publier l'offre d'emploi.",
                "responsable": "Sophie",
                "echeance_texte": "15 novembre",
                "echeance_date": "2026-11-15",
                "source": "Marc : Sophie, publie l'offre avant le 15 novembre.",
            },
            {
                "description": "Préparer le rapport financier.",
                "responsable": None,
                "echeance_texte": None,
                "echeance_date": None,
                "source": "Il faudra préparer le rapport financier.",
            },
        ],
    }

    result = ExtractionResult.model_validate(valid_payload)
    assert result.resume == "Réunion de cadrage trimestriel."
    assert len(result.decisions) == 1
    assert result.decisions[0].texte == "Validation du budget Q3."
    assert len(result.taches) == 2
    assert result.taches[0].responsable == "Sophie"
    assert result.taches[0].echeance_date == date(2026, 11, 15)
    assert result.taches[1].responsable is None


def test_reject_json_with_unknown_field() -> None:
    """Vérifie qu'un champ supplémentaire inconnu est formellement rejeté (extra='forbid')."""
    payload_with_extra = {
        "resume": "Réunion de cadrage.",
        "sujets": ["Budget"],
        "decisions": [],
        "taches": [],
        "champ_inconnu": "valeur non permise",
    }

    with pytest.raises(ValidationError) as exc_info:
        ExtractionResult.model_validate(payload_with_extra)

    errors = exc_info.value.errors()
    assert any(err["type"] == "extra_forbidden" for err in errors)


def test_reject_decision_with_unknown_field() -> None:
    """Vérifie qu'une décision contenant un champ imprévu est rejetée."""
    invalid_decision = {
        "texte": "Décision test",
        "source": "Citation test",
        "score_confiance": 0.95,
    }

    with pytest.raises(ValidationError) as exc_info:
        ExtractedDecision.model_validate(invalid_decision)

    errors = exc_info.value.errors()
    assert any(err["type"] == "extra_forbidden" for err in errors)


def test_reject_task_with_unknown_field() -> None:
    """Vérifie qu'une tâche contenant un champ imprévu est rejetée."""
    invalid_task = {
        "description": "Tâche test",
        "source": "Citation test",
        "priorite": "haute",
    }

    with pytest.raises(ValidationError) as exc_info:
        ExtractedTask.model_validate(invalid_task)

    errors = exc_info.value.errors()
    assert any(err["type"] == "extra_forbidden" for err in errors)


def test_reject_json_with_incorrect_type() -> None:
    """Vérifie qu'un champ avec un type invalide est rejeté avec une erreur explicite."""
    # Test date invalide
    payload_invalid_date = {
        "description": "Faire le bilan",
        "echeance_date": "pas-une-date",
        "source": "Faire le bilan rapidement",
    }
    with pytest.raises(ValidationError) as exc_date:
        ExtractedTask.model_validate(payload_invalid_date)

    assert any(err["loc"] == ("echeance_date",) for err in exc_date.value.errors())

    # Test sujets devant être une liste
    payload_invalid_topics = {
        "resume": "Synthèse",
        "sujets": "ceci n'est pas une liste",
        "decisions": [],
        "taches": [],
    }
    with pytest.raises(ValidationError) as exc_topics:
        ExtractionResult.model_validate(payload_invalid_topics)

    assert any(err["loc"] == ("sujets",) for err in exc_topics.value.errors())


def test_reject_json_with_missing_mandatory_field() -> None:
    """Vérifie qu'une absence de champ obligatoire provoque une erreur explicite."""
    payload_missing_source = {
        "description": "Mettre à jour la documentation",
    }
    with pytest.raises(ValidationError) as exc_info:
        ExtractedTask.model_validate(payload_missing_source)

    errors = exc_info.value.errors()
    assert any(err["loc"] == ("source",) and err["type"] == "missing" for err in errors)


# ==============================================================================
# Tests Persistance Base de Données (SQLAlchemy, PostgreSQL ou SQLite)
# ==============================================================================


@pytest.fixture
def db_session(db_session_factory):
    """Fournit une session isolée (PostgreSQL ou SQLite, voir conftest.py)."""
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


def test_create_and_read_meeting_with_relations(db_session) -> None:
    """Vérifie la création et la lecture en base d'une réunion avec ses décisions et tâches."""
    # 1. Création
    new_meeting = Meeting(
        titre="Réunion de Lancement",
        date_reunion=date(2026, 11, 17),
        transcription="Alice : Bonjour tout le monde. Bob : Nous lançons le projet.",
        resume="Lancement réussi du projet.",
        statut="brouillon",
    )
    db_session.add(new_meeting)
    db_session.commit()
    db_session.refresh(new_meeting)

    decision = Decision(
        meeting_id=new_meeting.id,
        texte="Lancer le développement de l'application.",
        source="Bob : Nous lançons le projet.",
        a_verifier=False,
    )
    task = Task(
        meeting_id=new_meeting.id,
        description="Rédiger le cahier des charges.",
        responsable="Alice",
        echeance_texte="fin de semaine",
        echeance_date=date(2026, 11, 20),
        statut="a_faire",
        source="Alice : Je rédige le cahier des charges pour la fin de semaine.",
        a_verifier=False,
    )
    db_session.add_all([decision, task])
    db_session.commit()

    # 2. Lecture et vérifications
    retrieved_meeting = (
        db_session.query(Meeting).filter(Meeting.id == new_meeting.id).first()
    )
    assert retrieved_meeting is not None
    assert retrieved_meeting.titre == "Réunion de Lancement"
    assert retrieved_meeting.statut == "brouillon"
    assert len(retrieved_meeting.decisions) == 1
    assert retrieved_meeting.decisions[0].texte == "Lancer le développement de l'application."
    assert retrieved_meeting.decisions[0].source == "Bob : Nous lançons le projet."
    assert retrieved_meeting.decisions[0].a_verifier is False

    assert len(retrieved_meeting.tasks) == 1
    assert retrieved_meeting.tasks[0].description == "Rédiger le cahier des charges."
    assert retrieved_meeting.tasks[0].responsable == "Alice"
    assert retrieved_meeting.tasks[0].echeance_date == date(2026, 11, 20)
    assert retrieved_meeting.tasks[0].statut == "a_faire"
    assert retrieved_meeting.tasks[0].a_verifier is False
