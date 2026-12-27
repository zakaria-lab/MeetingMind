"""Tests de l'intégration n8n avec un faux serveur (httpx.MockTransport, aucun réseau).

Couvre : charge utile, secret, panne sans échec de validation, renvoi, retour
de l'identifiant d'événement, secret invalide refusé, absence de transcription,
contacts, rappels quotidiens.
"""

import json
import uuid
from datetime import date, timedelta
from typing import Callable, Iterator, List, Optional

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth import get_current_owner_id
from app.db import get_db, get_session_factory
from app.main import app
from app.models import Contact, Meeting, Task
from app.services import n8n as n8n_service
from app.services.llm_client import MockLLMClient, get_llm_client
from app.services.n8n import N8nNotifier, get_n8n_notifier

WEBHOOK_URL = "http://n8n.test/webhook/meetingmind"
SECRET = "secret-partage-de-test"
TRANSCRIPT = "Alice : Bonjour.\nBob : Je prépare le budget confidentiel 2027."


class FakeN8n:
    """Faux serveur n8n : enregistre les requêtes et répond selon le mode choisi."""

    def __init__(self) -> None:
        """Démarre en mode « disponible »."""
        self.requests: List[httpx.Request] = []
        self.mode = "ok"

    def handler(self, request: httpx.Request) -> httpx.Response:
        """Traite une requête reçue par le faux webhook."""
        self.requests.append(request)
        if self.mode == "down":
            raise httpx.ConnectError("connexion refusée", request=request)
        if self.mode == "error":
            return httpx.Response(500, json={"message": "Workflow en erreur"})
        return httpx.Response(200, json={"message": "Workflow was started"})

    @property
    def last_json(self) -> dict:
        """Corps JSON de la dernière requête reçue."""
        return json.loads(self.requests[-1].content)


@pytest.fixture
def fake_n8n() -> FakeN8n:
    """Faux serveur n8n propre à chaque test."""
    return FakeN8n()


@pytest.fixture
def owner() -> dict:
    """Propriétaire courant, modifiable par le test (None = mode local)."""
    return {"id": None}


@pytest.fixture
def client(db_session_factory, fake_n8n: FakeN8n, owner: dict, monkeypatch) -> Iterator[TestClient]:
    """TestClient avec n8n activé vers le faux serveur et le secret de test."""
    monkeypatch.setattr(n8n_service.settings, "N8N_SHARED_SECRET", SECRET)

    def override_get_db():
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    notifier = N8nNotifier(
        WEBHOOK_URL, SECRET, timeout=2, transport=httpx.MockTransport(fake_n8n.handler)
    )
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm_client] = lambda: MockLLMClient()
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    app.dependency_overrides[get_n8n_notifier] = lambda: notifier
    app.dependency_overrides[get_current_owner_id] = lambda: owner["id"]
    with TestClient(app) as test_client:
        test_client.db_session_factory = db_session_factory
        yield test_client
    app.dependency_overrides.clear()


def _seed_meeting(
    factory: Callable,
    owner_id: Optional[uuid.UUID] = None,
    a_verifier: bool = False,
) -> int:
    """Crée une réunion brouillon avec deux tâches (responsable connu / inconnu)."""
    session = factory()
    try:
        meeting = Meeting(
            owner_id=owner_id,
            titre="Comité budget",
            date_reunion=date(2026, 12, 1),
            transcription=TRANSCRIPT,
            resume="Budget.",
        )
        session.add(meeting)
        session.flush()
        session.add_all(
            [
                Task(
                    meeting_id=meeting.id,
                    owner_id=owner_id,
                    description="Préparer le budget.",
                    responsable="Bob",
                    echeance_texte="d'ici le 15 décembre",
                    echeance_date=date(2026, 12, 15),
                    source="Je prépare le budget confidentiel 2027.",
                    a_verifier=a_verifier,
                ),
                Task(
                    meeting_id=meeting.id,
                    owner_id=owner_id,
                    description="Réserver la salle.",
                    responsable="Zoé",
                    source="Bonjour.",
                ),
            ]
        )
        session.add(Contact(owner_id=owner_id, nom="bob", email="bob+test@gmail.com"))
        session.commit()
        return meeting.id
    finally:
        session.close()


def _secret_headers(value: str = SECRET) -> dict[str, str]:
    """En-tête du secret partagé."""
    return {"X-MeetingMind-Secret": value}


# ==============================================================================
# 1. Envoi sortant à la validation
# ==============================================================================


def test_validate_sends_expected_payload(client: TestClient, fake_n8n: FakeN8n) -> None:
    """La validation envoie réunion + tâches au webhook, avec le secret et l'e-mail du contact."""
    meeting_id = _seed_meeting(client.db_session_factory)

    response = client.post(f"/meetings/{meeting_id}/validate")

    assert response.status_code == 200
    assert len(fake_n8n.requests) == 1
    request = fake_n8n.requests[0]
    assert str(request.url) == WEBHOOK_URL
    assert request.headers["X-MeetingMind-Secret"] == SECRET
    body = fake_n8n.last_json
    assert body["evenement"] == "reunion_validee"
    assert body["reunion"] == {
        "id": meeting_id,
        "titre": "Comité budget",
        "date_reunion": "2026-12-01",
    }
    first, second = body["taches"]
    assert first["responsable"] == "Bob"
    assert first["responsable_email"] == "bob+test@gmail.com"  # casse ignorée
    assert first["echeance_date"] == "2026-12-15"
    assert first["echeance_texte"] == "d'ici le 15 décembre"
    assert first["calendar_event_id"] is None
    assert set(first) == {
        "id",
        "description",
        "responsable",
        "responsable_email",
        "echeance_date",
        "echeance_texte",
        "statut",
        "calendar_event_id",
    }
    assert second["responsable_email"] is None  # inconnu de l'annuaire : jamais deviné
    assert second["echeance_date"] is None


def test_payload_never_contains_transcript(client: TestClient, fake_n8n: FakeN8n) -> None:
    """Ni le champ transcription ni le texte de la transcription ne partent vers n8n."""
    meeting_id = _seed_meeting(client.db_session_factory)
    client.post(f"/meetings/{meeting_id}/validate")
    raw = fake_n8n.requests[0].content.decode("utf-8")
    assert "transcription" not in raw
    assert "confidentiel" not in raw
    assert "source" not in fake_n8n.last_json["taches"][0]


def test_successful_send_is_recorded(client: TestClient) -> None:
    """Le statut d'envoi « envoye » et sa date sont enregistrés sur la réunion."""
    meeting_id = _seed_meeting(client.db_session_factory)
    client.post(f"/meetings/{meeting_id}/validate")
    detail = client.get(f"/meetings/{meeting_id}").json()
    assert detail["envoi_n8n_statut"] == "envoye"
    assert detail["envoi_n8n_date"] is not None
    assert detail["envoi_n8n_erreur"] is None


@pytest.mark.parametrize("mode,expected_error", [("down", "injoignable"), ("error", "500")])
def test_n8n_failure_never_fails_validation(
    client: TestClient, fake_n8n: FakeN8n, mode: str, expected_error: str
) -> None:
    """n8n en panne : la validation réussit quand même, l'échec est enregistré."""
    fake_n8n.mode = mode
    meeting_id = _seed_meeting(client.db_session_factory)

    response = client.post(f"/meetings/{meeting_id}/validate")

    assert response.status_code == 200
    assert response.json()["statut"] == "valide"
    detail = client.get(f"/meetings/{meeting_id}").json()
    assert detail["statut"] == "valide"
    assert detail["envoi_n8n_statut"] == "echec"
    assert expected_error in detail["envoi_n8n_erreur"]
    assert SECRET not in detail["envoi_n8n_erreur"]


def test_blocked_validation_sends_nothing(client: TestClient, fake_n8n: FakeN8n) -> None:
    """Validation refusée (409, élément à vérifier) : rien n'est envoyé."""
    meeting_id = _seed_meeting(client.db_session_factory, a_verifier=True)
    assert client.post(f"/meetings/{meeting_id}/validate").status_code == 409
    assert fake_n8n.requests == []


def test_integration_disabled_without_webhook_url(client: TestClient, fake_n8n: FakeN8n) -> None:
    """Sans N8N_WEBHOOK_URL, la validation fonctionne sans envoi ni erreur."""
    app.dependency_overrides[get_n8n_notifier] = lambda: None
    meeting_id = _seed_meeting(client.db_session_factory)
    response = client.post(f"/meetings/{meeting_id}/validate")
    assert response.status_code == 200
    assert response.json()["envoi_n8n_statut"] is None
    assert fake_n8n.requests == []


def test_get_n8n_notifier_disabled_when_url_missing(monkeypatch) -> None:
    """La fabrique renvoie None quand l'URL du webhook est absente."""
    monkeypatch.setattr(n8n_service.settings, "N8N_WEBHOOK_URL", "")
    assert get_n8n_notifier() is None


def test_webhook_url_without_secret_refuses_to_start(monkeypatch) -> None:
    """Un webhook configuré sans secret partagé est refusé au démarrage."""
    monkeypatch.setattr(n8n_service.settings, "N8N_WEBHOOK_URL", WEBHOOK_URL)
    monkeypatch.setattr(n8n_service.settings, "N8N_SHARED_SECRET", "")
    with pytest.raises(RuntimeError):
        n8n_service.check_n8n_settings()


# ==============================================================================
# 2. Renvoi
# ==============================================================================


def test_resend_after_failure(client: TestClient, fake_n8n: FakeN8n) -> None:
    """Après une panne, le renvoi réussit et met le statut à « envoye »."""
    fake_n8n.mode = "down"
    meeting_id = _seed_meeting(client.db_session_factory)
    client.post(f"/meetings/{meeting_id}/validate")

    fake_n8n.mode = "ok"
    response = client.post(f"/meetings/{meeting_id}/resend")

    assert response.status_code == 200
    assert response.json()["envoi_n8n_statut"] == "envoye"
    assert response.json()["envoi_n8n_erreur"] is None
    assert len(fake_n8n.requests) == 2


def test_resend_failure_is_reported_not_raised(client: TestClient, fake_n8n: FakeN8n) -> None:
    """Un renvoi en échec répond 200 avec le statut « echec » et son motif."""
    meeting_id = _seed_meeting(client.db_session_factory)
    client.post(f"/meetings/{meeting_id}/validate")
    fake_n8n.mode = "error"
    response = client.post(f"/meetings/{meeting_id}/resend")
    assert response.status_code == 200
    assert response.json()["envoi_n8n_statut"] == "echec"


def test_resend_requires_validated_meeting(client: TestClient, fake_n8n: FakeN8n) -> None:
    """Une réunion brouillon ne peut pas être renvoyée (409)."""
    meeting_id = _seed_meeting(client.db_session_factory)
    assert client.post(f"/meetings/{meeting_id}/resend").status_code == 409
    assert fake_n8n.requests == []


def test_resend_when_integration_disabled(client: TestClient) -> None:
    """Renvoi demandé alors que l'intégration est désactivée : 503."""
    meeting_id = _seed_meeting(client.db_session_factory)
    client.post(f"/meetings/{meeting_id}/validate")
    app.dependency_overrides[get_n8n_notifier] = lambda: None
    assert client.post(f"/meetings/{meeting_id}/resend").status_code == 503


def test_resend_unknown_meeting(client: TestClient) -> None:
    """Renvoi d'une réunion inexistante : 404."""
    assert client.post("/meetings/999/resend").status_code == 404


# ==============================================================================
# 3. Retour de l'identifiant d'événement (protégé par le secret)
# ==============================================================================


def test_calendar_callback_stores_event_id(client: TestClient, fake_n8n: FakeN8n) -> None:
    """n8n enregistre l'identifiant d'événement ; le renvoi suivant le transmet (pas de doublon)."""
    meeting_id = _seed_meeting(client.db_session_factory)
    client.post(f"/meetings/{meeting_id}/validate")
    task_id = fake_n8n.last_json["taches"][0]["id"]

    response = client.patch(
        f"/tasks/{task_id}/calendar",
        json={"calendar_event_id": "evt_abc123"},
        headers=_secret_headers(),
    )

    assert response.status_code == 200
    assert response.json()["calendar_event_id"] == "evt_abc123"
    client.post(f"/meetings/{meeting_id}/resend")
    assert fake_n8n.last_json["taches"][0]["calendar_event_id"] == "evt_abc123"


@pytest.mark.parametrize(
    "headers",
    [{}, _secret_headers("mauvais-secret"), _secret_headers("")],
    ids=["absent", "faux", "vide"],
)
def test_calendar_callback_rejects_invalid_secret(client: TestClient, headers: dict) -> None:
    """Secret absent, faux ou vide : 401, et rien n'est modifié."""
    meeting_id = _seed_meeting(client.db_session_factory)
    session = client.db_session_factory()
    task_id = session.query(Task).filter(Task.meeting_id == meeting_id).first().id
    session.close()

    response = client.patch(
        f"/tasks/{task_id}/calendar", json={"calendar_event_id": "evt_pirate"}, headers=headers
    )

    assert response.status_code == 401
    session = client.db_session_factory()
    try:
        assert session.get(Task, task_id).calendar_event_id is None
    finally:
        session.close()


def test_calendar_callback_refused_when_secret_not_configured(
    client: TestClient, monkeypatch
) -> None:
    """Sans secret configuré côté backend, la route refuse tout (401)."""
    monkeypatch.setattr(n8n_service.settings, "N8N_SHARED_SECRET", "")
    response = client.patch(
        "/tasks/1/calendar", json={"calendar_event_id": "x"}, headers=_secret_headers("")
    )
    assert response.status_code == 401


def test_calendar_callback_unknown_task(client: TestClient) -> None:
    """Tâche inconnue : 404."""
    response = client.patch(
        "/tasks/999/calendar", json={"calendar_event_id": "x"}, headers=_secret_headers()
    )
    assert response.status_code == 404


# ==============================================================================
# 4. Rappels quotidiens
# ==============================================================================


def test_reminder_tasks_require_secret(client: TestClient) -> None:
    """La liste des tâches pour les rappels exige le secret."""
    assert client.get("/n8n/tasks").status_code == 401


def test_reminder_tasks_lists_open_tasks_with_deadline(client: TestClient) -> None:
    """Seules les tâches non terminées avec échéance sont listées, sans transcription."""
    meeting_id = _seed_meeting(client.db_session_factory)
    session = client.db_session_factory()
    session.add(
        Task(
            meeting_id=meeting_id,
            description="Tâche close.",
            source="Bonjour.",
            statut="terminee",
            echeance_date=date.today() - timedelta(days=3),
        )
    )
    session.commit()
    session.close()

    response = client.get("/n8n/tasks", headers=_secret_headers())

    assert response.status_code == 200
    tasks = response.json()
    assert [t["description"] for t in tasks] == ["Préparer le budget."]
    assert tasks[0]["reunion_titre"] == "Comité budget"
    assert "confidentiel" not in response.text


# ==============================================================================
# 5. Contacts
# ==============================================================================


def test_contact_crud(client: TestClient) -> None:
    """Création (normalisée), lecture triée, modification et suppression d'un contact."""
    created = client.post(
        "/contacts", json={"nom": "  Alice   Durand ", "email": " Alice@Example.COM "}
    )
    assert created.status_code == 201
    contact = created.json()
    assert contact["nom"] == "Alice Durand"
    assert contact["email"] == "alice@example.com"

    client.post("/contacts", json={"nom": "Bob", "email": "bob@example.com"})
    assert [c["nom"] for c in client.get("/contacts").json()] == ["Alice Durand", "Bob"]

    updated = client.patch(f"/contacts/{contact['id']}", json={"email": "alice+demo@gmail.com"})
    assert updated.status_code == 200
    assert updated.json()["email"] == "alice+demo@gmail.com"

    assert client.delete(f"/contacts/{contact['id']}").status_code == 204
    assert client.get(f"/contacts/{contact['id']}").status_code in (404, 405)
    assert [c["nom"] for c in client.get("/contacts").json()] == ["Bob"]


def test_contact_name_is_unique_ignoring_case(client: TestClient) -> None:
    """Deux contacts « Bob » et « bob » : le second est refusé (409)."""
    assert (
        client.post("/contacts", json={"nom": "Bob", "email": "a@example.com"}).status_code == 201
    )
    response = client.post("/contacts", json={"nom": "bob", "email": "b@example.com"})
    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload", [{"nom": "Bob", "email": "pas-un-email"}, {"nom": "   ", "email": "a@b.co"}]
)
def test_contact_invalid_input(client: TestClient, payload: dict) -> None:
    """E-mail mal formé ou nom vide : 422."""
    assert client.post("/contacts", json=payload).status_code == 422


def test_contacts_are_isolated_by_owner(client: TestClient, owner: dict) -> None:
    """Chaque propriétaire a son annuaire ; le même nom peut exister chez deux propriétaires."""
    owner["id"] = uuid.UUID("11111111-1111-4111-8111-111111111111")
    created = client.post("/contacts", json={"nom": "Bob", "email": "bob-a@example.com"}).json()

    owner["id"] = uuid.UUID("22222222-2222-4222-8222-222222222222")
    assert client.get("/contacts").json() == []
    assert client.patch(f"/contacts/{created['id']}", json={"email": "x@y.zz"}).status_code == 404
    assert (
        client.post("/contacts", json={"nom": "Bob", "email": "bob-b@example.com"}).status_code
        == 201
    )


def test_payload_uses_owner_contacts_only(
    client: TestClient, fake_n8n: FakeN8n, owner: dict
) -> None:
    """L'e-mail du responsable vient de l'annuaire du propriétaire de la réunion, pas d'un autre."""
    user_a = uuid.UUID("11111111-1111-4111-8111-111111111111")
    owner["id"] = user_a
    meeting_id = _seed_meeting(client.db_session_factory, owner_id=user_a)
    session = client.db_session_factory()
    session.add(Contact(owner_id=None, nom="Zoé", email="zoe-local@example.com"))
    session.commit()
    session.close()

    client.post(f"/meetings/{meeting_id}/validate")

    first, second = fake_n8n.last_json["taches"]
    assert first["responsable_email"] == "bob+test@gmail.com"
    assert second["responsable_email"] is None
