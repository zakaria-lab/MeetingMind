"""Tests des mises à jour partielles de tâches et décisions (correction humaine).

Règle d'or : un élément « à vérifier » n'est levé que par une correction du
contenu ou une confirmation explicite ; les dates restent calculées par le code.
"""

from datetime import date
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from app.db import get_db
from app.main import app
from app.models import Decision, Meeting, Task
from app.services.llm_client import MockLLMClient, get_llm_client
from app.services.n8n import N8nNotifier, get_n8n_notifier

MEETING_DATE = date(2026, 12, 1)  # un mardi


@pytest.fixture
def client(db_session_factory) -> Iterator[TestClient]:
    """TestClient sur la base de test, LLM simulé, n8n désactivé."""

    def override_get_db():
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm_client] = lambda: MockLLMClient()
    app.dependency_overrides[get_n8n_notifier] = lambda: None
    with TestClient(app) as test_client:
        test_client.db_session_factory = db_session_factory
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def ids(client: TestClient) -> dict:
    """Réunion avec une tâche et une décision « à vérifier »."""
    session = client.db_session_factory()
    try:
        meeting = Meeting(titre="R", date_reunion=MEETING_DATE, transcription="Alice : Bonjour.")
        session.add(meeting)
        session.flush()
        task = Task(
            meeting_id=meeting.id,
            description="Préparer la démo.",
            responsable="Bob",
            echeance_texte="le 20 décembre 2026",
            echeance_date=date(2026, 12, 20),
            source="Bonjour.",
            a_verifier=True,
            raison_verification="Responsable absent des locuteurs.",
        )
        decision = Decision(
            meeting_id=meeting.id,
            texte="Lancer la démo.",
            source="Bonjour.",
            a_verifier=True,
            raison_verification="Citation non retrouvée.",
        )
        session.add_all([task, decision])
        session.commit()
        return {"meeting": meeting.id, "task": task.id, "decision": decision.id}
    finally:
        session.close()


def _task_url(ids: dict) -> str:
    """URL d'une tâche dans sa réunion."""
    return f"/meetings/{ids['meeting']}/tasks/{ids['task']}"


def test_null_clears_responsible_and_deadline(client: TestClient, ids: dict) -> None:
    """Envoyer null efface le responsable et l'échéance (avant : ignoré silencieusement)."""
    response = client.patch(
        _task_url(ids), json={"responsable": None, "echeance_texte": None, "echeance_date": None}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["responsable"] is None
    assert data["echeance_texte"] is None
    assert data["echeance_date"] is None
    assert data["a_verifier"] is False  # correction du contenu


def test_changing_deadline_text_recomputes_date(client: TestClient, ids: dict) -> None:
    """Si seul le texte d'échéance change, la date est recalculée par le code."""
    response = client.patch(_task_url(ids), json={"echeance_texte": "le 5 janvier 2027"})
    assert response.json()["echeance_date"] == "2027-01-05"


def test_unresolvable_deadline_text_gives_no_date(client: TestClient, ids: dict) -> None:
    """Texte d'échéance non résolvable : date None, jamais inventée."""
    response = client.patch(_task_url(ids), json={"echeance_texte": "quand ce sera possible"})
    assert response.json()["echeance_date"] is None


def test_explicit_date_wins_over_text(client: TestClient, ids: dict) -> None:
    """Une date saisie par l'utilisateur prime sur le calcul."""
    response = client.patch(
        _task_url(ids), json={"echeance_texte": "le 5 janvier 2027", "echeance_date": "2027-01-08"}
    )
    assert response.json()["echeance_date"] == "2027-01-08"


def test_status_change_keeps_verification_flag(client: TestClient, ids: dict) -> None:
    """Changer le statut ne confirme pas le contenu : « à vérifier » est conservé."""
    response = client.patch(f"/tasks/{ids['task']}", json={"statut": "en_cours"})
    data = response.json()
    assert data["statut"] == "en_cours"
    assert data["a_verifier"] is True
    assert client.post(f"/meetings/{ids['meeting']}/validate").status_code == 409


def test_explicit_confirmation_unblocks_validation(client: TestClient, ids: dict) -> None:
    """Confirmer explicitement tâche et décision lève le blocage 409."""
    meeting = ids["meeting"]
    assert client.patch(_task_url(ids), json={"a_verifier": False}).json()["a_verifier"] is False
    decision = client.patch(
        f"/meetings/{meeting}/decisions/{ids['decision']}", json={"a_verifier": False}
    ).json()
    assert decision["a_verifier"] is False
    assert decision["raison_verification"] is None
    # Le contenu n'a pas bougé.
    assert decision["texte"] == "Lancer la démo."
    assert client.post(f"/meetings/{meeting}/validate").status_code == 200


def test_user_can_flag_item_again(client: TestClient, ids: dict) -> None:
    """L'utilisateur peut remarquer un élément « à vérifier » avec un motif."""
    client.patch(_task_url(ids), json={"a_verifier": False})
    response = client.patch(
        _task_url(ids), json={"a_verifier": True, "raison_verification": "À revoir avec Bob."}
    )
    assert response.json()["a_verifier"] is True
    assert response.json()["raison_verification"] == "À revoir avec Bob."


def test_decision_content_correction_clears_flag(client: TestClient, ids: dict) -> None:
    """Corriger le texte d'une décision lève « à vérifier »."""
    response = client.patch(
        f"/meetings/{ids['meeting']}/decisions/{ids['decision']}",
        json={"texte": "Lancer la démo lundi."},
    )
    assert response.json()["a_verifier"] is False


def test_n8n_integration_status(client: TestClient) -> None:
    """La route d'état indique si l'intégration n8n est active, sans rien exposer d'autre."""
    assert client.get("/integrations/n8n").json() == {"actif": False}
    app.dependency_overrides[get_n8n_notifier] = lambda: N8nNotifier("http://n8n.test/x", "s")
    assert client.get("/integrations/n8n").json() == {"actif": True}
