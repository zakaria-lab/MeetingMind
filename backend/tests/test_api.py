"""Tests d'intégration de l'API backend pour MeetingMind AI."""

from datetime import date, timedelta
import io
import json

from fastapi.testclient import TestClient
import pytest

from app.db import get_db
from app.main import app
from app.models import Decision, Meeting, Task
from app.services.llm_client import MockLLMClient, get_llm_client
from app.services.n8n import get_n8n_notifier


@pytest.fixture
def client(db_session_factory):
    """Fournit un TestClient FastAPI connecté à une base de test isolée.

    La base vient de ``conftest.py`` : PostgreSQL si TEST_DATABASE_URL est
    défini, SQLite en mémoire sinon.
    """
    TestingSessionLocal = db_session_factory

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    mock_llm = MockLLMClient()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm_client] = lambda: mock_llm
    # n8n désactivé : ces tests ne dépendent jamais de la configuration locale.
    app.dependency_overrides[get_n8n_notifier] = lambda: None

    with TestClient(app) as test_client:
        test_client.mock_llm = mock_llm
        test_client.db_session_factory = TestingSessionLocal
        yield test_client

    app.dependency_overrides.clear()


# ==============================================================================
# 1. Tests POST /meetings (Pipeline complet et erreurs)
# ==============================================================================


def test_post_meeting_valid_import_and_pipeline(client: TestClient) -> None:
    """Vérifie le pipeline complet d'import valide : prétraitement, extraction, garde-fous, dates."""
    transcript_text = (
        "Alice : Bonjour. Nous validons le passage à PostgreSQL pour la rentrée.\n"
        "Bob : Parfait. De mon côté, je vais configurer le cluster d'ici le 20 décembre 2026.\n"
        "Alice : Très bien."
    )
    mock_response = json.dumps(
        {
            "resume": "Validation du passage à PostgreSQL et configuration du cluster.",
            "sujets": ["Migration PostgreSQL", "Infrastructure"],
            "decisions": [
                {
                    "texte": "Passage à PostgreSQL pour la rentrée.",
                    "source": "Nous validons le passage à PostgreSQL pour la rentrée.",
                }
            ],
            "taches": [
                {
                    "description": "Configurer le cluster.",
                    "responsable": "Bob",
                    "echeance_texte": "d'ici le 20 décembre 2026",
                    "echeance_date": None,
                    "source": "Je vais configurer le cluster d'ici le 20 décembre 2026.",
                }
            ],
        }
    )
    client.mock_llm.add_response(mock_response)

    file_bytes = transcript_text.encode("utf-8")
    response = client.post(
        "/meetings",
        data={"titre": "Comité Technique Q4", "date_reunion": "2026-11-17"},
        files={"file": ("reunion.txt", io.BytesIO(file_bytes), "text/plain")},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["id"] is not None
    assert data["titre"] == "Comité Technique Q4"
    assert data["date_reunion"] == "2026-11-17"
    assert data["statut"] == "brouillon"
    assert "PostgreSQL" in data["resume"]

    # Vérification des décisions
    assert len(data["decisions"]) == 1
    dec = data["decisions"][0]
    assert dec["texte"] == "Passage à PostgreSQL pour la rentrée."
    assert dec["a_verifier"] is False
    assert dec["raison_verification"] is None

    # Vérification des tâches et calcul de date par le code
    assert len(data["tasks"]) == 1
    tsk = data["tasks"][0]
    assert tsk["description"] == "Configurer le cluster."
    assert tsk["responsable"] == "Bob"
    assert tsk["echeance_texte"] == "d'ici le 20 décembre 2026"
    assert tsk["echeance_date"] == "2026-12-20"  # Recalculé par le code via dates.py !
    assert tsk["statut"] == "a_faire"
    assert tsk["a_verifier"] is False


def test_post_meeting_rejects_non_txt_file(client: TestClient) -> None:
    """Vérifie le rejet avec 400 d'un fichier avec une extension non autorisée (.pdf)."""
    file_bytes = b"%PDF-1.4 fake pdf content"
    response = client.post(
        "/meetings",
        data={"titre": "Faux PDF", "date_reunion": "2026-11-17"},
        files={"file": ("document.pdf", io.BytesIO(file_bytes), "application/pdf")},
    )
    assert response.status_code == 400
    assert ".txt" in response.json()["detail"].lower()


def test_post_meeting_rejects_empty_file(client: TestClient) -> None:
    """Vérifie le rejet avec 400 d'un fichier .txt vide."""
    response = client.post(
        "/meetings",
        data={"titre": "Fichier Vide", "date_reunion": "2026-11-17"},
        files={"file": ("vide.txt", io.BytesIO(b""), "text/plain")},
    )
    assert response.status_code == 400
    assert "vide" in response.json()["detail"].lower()


def test_post_meeting_handles_llm_failure_as_502(client: TestClient) -> None:
    """Vérifie qu'un échec d'extraction ou une erreur fournisseur renvoie 502 Bad Gateway."""
    transcript_text = "Alice : Bonjour.\nBob : Salut."
    # 3 réponses invalides successives provoquant ExtractionError
    for r in ["invalide 1", "invalide 2", "invalide 3"]:
        client.mock_llm.add_response(r)

    response = client.post(
        "/meetings",
        data={"titre": "Échec LLM", "date_reunion": "2026-11-17"},
        files={
            "file": (
                "reunion.txt",
                io.BytesIO(transcript_text.encode("utf-8")),
                "text/plain",
            )
        },
    )
    assert response.status_code == 502
    assert "llm" in response.json()["detail"].lower()


def test_post_meeting_strips_whitespace_from_title(client: TestClient) -> None:
    """Vérifie que les espaces superflus en début et fin du titre sont supprimés (strip)."""
    transcript_text = "Alice : Bonjour.\nBob : Salut."
    mock_response = json.dumps(
        {
            "resume": "Synthèse",
            "sujets": ["Sujet"],
            "decisions": [],
            "taches": [],
        }
    )
    client.mock_llm.add_response(mock_response)

    response = client.post(
        "/meetings",
        data={
            "titre": "   Comité Technique avec Espaces   ",
            "date_reunion": "2026-11-17",
        },
        files={
            "file": (
                "reunion.txt",
                io.BytesIO(transcript_text.encode("utf-8")),
                "text/plain",
            )
        },
    )
    assert response.status_code == 201
    assert response.json()["titre"] == "Comité Technique avec Espaces"


# ==============================================================================
# 2. Tests GET /meetings, GET /meetings/{id}, PATCH /meetings/{id}
# ==============================================================================


def test_get_meetings_ordering_and_search_filter(client: TestClient) -> None:
    """Vérifie le tri antéchronologique par date_reunion et la recherche avec le paramètre q."""
    session = client.db_session_factory()
    m1 = Meeting(
        titre="Projet Alpha - Cadrage",
        date_reunion=date(2026, 10, 15),
        transcription="texte 1",
        statut="brouillon",
    )
    m2 = Meeting(
        titre="Projet Beta - Architecture",
        date_reunion=date(2026, 11, 20),
        transcription="texte 2",
        statut="brouillon",
    )
    m3 = Meeting(
        titre="Projet Alpha - Bilan",
        date_reunion=date(2026, 12, 5),
        transcription="texte 3",
        statut="brouillon",
    )
    session.add_all([m1, m2, m3])
    session.commit()
    session.close()

    # 1. Liste complète : ordre décroissant (m3 -> m2 -> m1)
    res_all = client.get("/meetings")
    assert res_all.status_code == 200
    meetings = res_all.json()
    assert len(meetings) == 3
    assert [m["date_reunion"] for m in meetings] == [
        "2026-12-05",
        "2026-11-20",
        "2026-10-15",
    ]

    # 2. Recherche avec q="Alpha"
    res_q = client.get("/meetings?q=Alpha")
    assert res_q.status_code == 200
    alpha_meetings = res_q.json()
    assert len(alpha_meetings) == 2
    assert all("Alpha" in m["titre"] for m in alpha_meetings)


def test_get_and_patch_meeting_detail(client: TestClient) -> None:
    """Vérifie l'accès au détail d'une réunion et sa mise à jour partielle (titre, résumé)."""
    session = client.db_session_factory()
    meeting = Meeting(
        titre="Titre Initial",
        date_reunion=date(2026, 11, 17),
        transcription="Alice : Bonjour.",
        resume="Résumé initial.",
        statut="brouillon",
    )
    session.add(meeting)
    session.commit()
    m_id = meeting.id
    session.close()

    # 1. GET détail existant
    res_get = client.get(f"/meetings/{m_id}")
    assert res_get.status_code == 200
    assert res_get.json()["titre"] == "Titre Initial"

    # 2. GET détail inexistant -> 404
    res_404 = client.get("/meetings/99999")
    assert res_404.status_code == 404

    # 3. PATCH réunion
    res_patch = client.patch(
        f"/meetings/{m_id}",
        json={"titre": "Titre Modifié", "resume": "Résumé mis à jour."},
    )
    assert res_patch.status_code == 200
    data_patch = res_patch.json()
    assert data_patch["titre"] == "Titre Modifié"
    assert data_patch["resume"] == "Résumé mis à jour."


# ==============================================================================
# 3. Tests Validation et Garde-fous (409 Conflict vs 200 OK)
# ==============================================================================


def test_validate_meeting_blocked_by_guardrails_then_resolved(
    client: TestClient,
) -> None:
    """Vérifie le blocage 409 de la validation tant qu'un élément est à vérifier, puis succès après correction."""
    session = client.db_session_factory()
    meeting = Meeting(
        titre="Réunion avec incertitude",
        date_reunion=date(2026, 11, 17),
        transcription="Alice : Discussion informelle.",
        statut="brouillon",
    )
    session.add(meeting)
    session.commit()

    decision = Decision(
        meeting_id=meeting.id,
        texte="Décision douteuse",
        source="Citation introuvable dans le texte",
        a_verifier=True,
        raison_verification="Citation non trouvée dans la transcription.",
    )
    task = Task(
        meeting_id=meeting.id,
        description="Tâche avec responsable inconnu",
        responsable=None,
        source="Alice : Quelqu'un doit le faire",
        statut="a_faire",
        a_verifier=False,
    )
    session.add_all([decision, task])
    session.commit()
    m_id = meeting.id
    d_id = decision.id
    session.close()

    # 1. Tentative de validation -> 409 Conflict car decision.a_verifier == True
    res_val_fail = client.post(f"/meetings/{m_id}/validate")
    assert res_val_fail.status_code == 409
    assert "éléments restent à vérifier" in res_val_fail.json()["detail"]

    # 2. Correction manuelle de la décision -> lève automatiquement a_verifier
    res_patch_dec = client.patch(
        f"/meetings/{m_id}/decisions/{d_id}",
        json={"texte": "Décision corrigée et vérifiée par l'utilisateur"},
    )
    assert res_patch_dec.status_code == 200
    assert res_patch_dec.json()["a_verifier"] is False
    assert res_patch_dec.json()["raison_verification"] is None

    # 3. Re-tentative de validation -> 200 OK, statut passe à 'valide'
    res_val_ok = client.post(f"/meetings/{m_id}/validate")
    assert res_val_ok.status_code == 200
    assert res_val_ok.json()["statut"] == "valide"


# ==============================================================================
# 4. Tests CRUD Décisions et Tâches sous /meetings/{id}
# ==============================================================================


def test_crud_decisions_under_meeting(client: TestClient) -> None:
    """Vérifie la création, modification et suppression de décisions sur une réunion."""
    session = client.db_session_factory()
    meeting = Meeting(
        titre="Réunion Décisions",
        date_reunion=date(2026, 11, 17),
        transcription="Texte de réunion.",
        statut="brouillon",
    )
    session.add(meeting)
    session.commit()
    m_id = meeting.id
    session.close()

    # 1. POST décision (création manuelle -> a_verifier = False)
    res_create = client.post(
        f"/meetings/{m_id}/decisions",
        json={
            "texte": "Nouvelle décision actée",
            "source": "Citation manuelle",
        },
    )
    assert res_create.status_code == 201
    dec_data = res_create.json()
    assert dec_data["a_verifier"] is False
    d_id = dec_data["id"]

    # 2. PATCH décision
    res_patch = client.patch(
        f"/meetings/{m_id}/decisions/{d_id}",
        json={"texte": "Décision texte mis à jour"},
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["texte"] == "Décision texte mis à jour"

    # 3. DELETE décision
    res_del = client.delete(f"/meetings/{m_id}/decisions/{d_id}")
    assert res_del.status_code == 204

    # 4. Vérification de suppression
    res_del_404 = client.delete(f"/meetings/{m_id}/decisions/{d_id}")
    assert res_del_404.status_code == 404


def test_crud_tasks_under_meeting(client: TestClient) -> None:
    """Vérifie la création, modification et suppression de tâches sous une réunion."""
    session = client.db_session_factory()
    meeting = Meeting(
        titre="Réunion Tâches",
        date_reunion=date(2026, 11, 17),
        transcription="Texte de réunion.",
        statut="brouillon",
    )
    session.add(meeting)
    session.commit()
    m_id = meeting.id
    session.close()

    # 1. POST tâche (création manuelle avec calcul de date depuis echeance_texte)
    res_create = client.post(
        f"/meetings/{m_id}/tasks",
        json={
            "description": "Préparer le support de présentation",
            "responsable": "Alice",
            "echeance_texte": "pour le 15 décembre 2026",
            "source": "Alice : Je m'en occupe",
        },
    )
    assert res_create.status_code == 201
    task_data = res_create.json()
    assert task_data["a_verifier"] is False
    assert task_data["echeance_date"] == "2026-12-15"
    t_id = task_data["id"]

    # 2. PATCH tâche
    res_patch = client.patch(
        f"/meetings/{m_id}/tasks/{t_id}",
        json={"statut": "en_cours"},
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["statut"] == "en_cours"

    # 3. DELETE tâche
    res_del = client.delete(f"/meetings/{m_id}/tasks/{t_id}")
    assert res_del.status_code == 204


# ==============================================================================
# 5. Tests GET /tasks (Filtres statut, responsable, en_retard) et PATCH /tasks/{id}
# ==============================================================================


def test_get_tasks_filters_and_overdue_logic(client: TestClient) -> None:
    """Vérifie les filtres statut, responsable et en_retard=true sur /tasks."""
    today = date.today()
    session = client.db_session_factory()
    meeting = Meeting(
        titre="Réunion Suivi",
        date_reunion=today,
        transcription="Texte",
        statut="valide",
    )
    session.add(meeting)
    session.commit()

    # Tâche 1 : En retard (échéance passée, non terminée)
    t1 = Task(
        meeting_id=meeting.id,
        description="Tâche en retard",
        responsable="Alice",
        echeance_date=today - timedelta(days=3),
        statut="a_faire",
        source="Citation 1",
    )
    # Tâche 2 : Échéance passée mais terminée -> Pas en retard
    t2 = Task(
        meeting_id=meeting.id,
        description="Tâche terminée à temps",
        responsable="Alice",
        echeance_date=today - timedelta(days=2),
        statut="terminee",
        source="Citation 2",
    )
    # Tâche 3 : Échéance future -> Pas en retard
    t3 = Task(
        meeting_id=meeting.id,
        description="Tâche future",
        responsable="Bob",
        echeance_date=today + timedelta(days=5),
        statut="en_cours",
        source="Citation 3",
    )
    # Tâche 4 : Sans date -> Pas en retard
    t4 = Task(
        meeting_id=meeting.id,
        description="Tâche sans échéance",
        responsable="Charlie",
        echeance_date=None,
        statut="a_faire",
        source="Citation 4",
    )
    session.add_all([t1, t2, t3, t4])
    session.commit()
    t1_id = t1.id
    session.close()

    # 1. Filtre en_retard=true : seule la tâche 1 doit ressortir
    res_overdue = client.get("/tasks?en_retard=true")
    assert res_overdue.status_code == 200
    overdue_tasks = res_overdue.json()
    assert len(overdue_tasks) == 1
    assert overdue_tasks[0]["id"] == t1_id
    assert overdue_tasks[0]["description"] == "Tâche en retard"

    # 2. Filtre statut=terminee
    res_terminee = client.get("/tasks?statut=terminee")
    assert res_terminee.status_code == 200
    assert len(res_terminee.json()) == 1
    assert res_terminee.json()[0]["description"] == "Tâche terminée à temps"

    # 3. Filtre responsable=Alice
    res_alice = client.get("/tasks?responsable=Alice")
    assert res_alice.status_code == 200
    assert len(res_alice.json()) == 2

    # 4. Statut invalide -> 422 Unprocessable Entity
    res_invalid_status = client.get("/tasks?statut=inconnu")
    assert res_invalid_status.status_code == 422


def test_patch_task_status_and_validation(client: TestClient) -> None:
    """Vérifie la mise à jour d'une tâche via PATCH /tasks/{id} et la gestion des erreurs 422/404."""
    session = client.db_session_factory()
    meeting = Meeting(
        titre="Réunion",
        date_reunion=date(2026, 11, 17),
        transcription="Texte",
        statut="brouillon",
    )
    session.add(meeting)
    session.commit()

    task = Task(
        meeting_id=meeting.id,
        description="Action initiale",
        responsable="Marc",
        statut="a_faire",
        source="Source",
        a_verifier=True,
        raison_verification="Doute initial",
    )
    session.add(task)
    session.commit()
    t_id = task.id
    session.close()

    # 1. Mise à jour du statut seul : le statut change, mais ce n'est pas une
    #    confirmation humaine du contenu -> a_verifier est conservé (règle d'or).
    res_patch = client.patch(f"/tasks/{t_id}", json={"statut": "terminee"})
    assert res_patch.status_code == 200
    data = res_patch.json()
    assert data["statut"] == "terminee"
    assert data["a_verifier"] is True
    assert data["raison_verification"] == "Doute initial"

    # 1 bis. Confirmation explicite par l'utilisateur -> a_verifier levé.
    res_confirm = client.patch(f"/tasks/{t_id}", json={"a_verifier": False})
    assert res_confirm.status_code == 200
    assert res_confirm.json()["a_verifier"] is False
    assert res_confirm.json()["raison_verification"] is None

    # 2. Statut invalide -> 422
    res_422 = client.patch(f"/tasks/{t_id}", json={"statut": "statut_inexistant"})
    assert res_422.status_code == 422

    # 3. Tâche inexistante -> 404
    res_404 = client.patch("/tasks/99999", json={"statut": "en_cours"})
    assert res_404.status_code == 404
