"""Tests de l'enregistrement complet (phase 4) : morceaux, transcription, relecture, analyse.

Aucun modèle Whisper ni appel réseau : ``MockTranscriber``, ``MockLLMClient``,
exécution des travaux en ligne (``InlineJobRunner``) et dossier audio temporaire.
"""

import json
from datetime import date
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db import get_db, get_session_factory
from app.main import app
from app.models import Meeting, Recording
from app.services import recording_service
from app.services.jobs import InlineJobRunner, get_job_runner
from app.services.llm_client import MockLLMClient, get_llm_client
from app.services.n8n import get_n8n_notifier
from app.services.recording_service import RecordingStorage, get_recording_storage
from app.services.transcription import (
    MockTranscriber,
    TranscribedSegment,
    TranscriptionError,
    get_transcriber,
)

WEBM_HEADER = b"\x1a\x45\xdf\xa3" + b"\x00" * 60
WEBM_NEXT = b"\x42\x86" + b"\x01" * 40

SEGMENTS = [
    TranscribedSegment(0.0, 4.2, "Bonjour à tous, nous validons le budget du projet."),
    TranscribedSegment(4.2, 9.8, "Je vais préparer le planning d'ici vendredi prochain."),
    TranscribedSegment(9.8, 14.0, "La question du fournisseur reste ouverte."),
]


def llm_response(**overrides) -> str:
    """Réponse JSON du LLM au format v2 (points discutés et ouverts)."""
    data = {
        "resume": "Validation du budget et préparation du planning.",
        "sujets": ["Budget", "Planning"],
        "decisions": [
            {"texte": "Budget du projet validé.", "source": "nous validons le budget du projet."}
        ],
        "taches": [
            {
                "description": "Préparer le planning.",
                "responsable": "Bruno",
                "echeance_texte": "d'ici vendredi prochain",
                "echeance_date": None,
                "source": "Je vais préparer le planning d'ici vendredi prochain.",
            }
        ],
        "points_discutes": [
            {
                "titre": "Budget",
                "synthese": "Le budget est validé.",
                "source": "Bonjour à tous, nous validons le budget du projet.",
            },
            {
                "titre": "Hébergement",
                "synthese": "Discussion inventée.",
                "source": "Nous changeons d'hébergeur demain.",
            },
        ],
        "points_ouverts": [
            {
                "question": "Quel fournisseur choisir ?",
                "source": "La question du fournisseur reste ouverte.",
            }
        ],
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


class CapturingTranscriber(MockTranscriber):
    """Mock qui garde aussi le contenu du fichier assemblé (supprimé ensuite)."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.contents: list[bytes] = []

    def transcribe(self, audio_path: Path):
        if audio_path.is_file():
            self.contents.append(audio_path.read_bytes())
        return super().transcribe(audio_path)


@pytest.fixture
def ctx(db_session_factory, tmp_path) -> Iterator[dict]:
    """Client de test et doublures (transcripteur, LLM, travaux, stockage)."""
    state = {
        "transcriber": CapturingTranscriber(SEGMENTS),
        "llm": MockLLMClient(lambda system, user: llm_response()),
        "storage": RecordingStorage(tmp_path / "recordings"),
        "runner": InlineJobRunner(),
    }

    def override_get_db():
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    app.dependency_overrides[get_transcriber] = lambda: state["transcriber"]
    app.dependency_overrides[get_llm_client] = lambda: state["llm"]
    app.dependency_overrides[get_recording_storage] = lambda: state["storage"]
    app.dependency_overrides[get_job_runner] = lambda: state["runner"]
    app.dependency_overrides[get_n8n_notifier] = lambda: None
    with TestClient(app) as client:
        state["client"] = client
        state["factory"] = db_session_factory
        yield state
    app.dependency_overrides.clear()


def create(client: TestClient, **overrides) -> dict:
    """Ouvre un enregistrement valide."""
    body = {
        "titre": "Point projet",
        "date_reunion": "2026-12-01",
        "consentement": True,
        "mime_type": "audio/webm;codecs=opus",
    }
    body.update(overrides)
    response = client.post("/recordings", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def put_chunk(client: TestClient, rec_id: int, index: int, data: bytes, mime: str = "audio/webm"):
    return client.put(
        f"/recordings/{rec_id}/chunks/{index}", content=data, headers={"Content-Type": mime}
    )


def record_and_finish(ctx: dict) -> dict:
    """Crée, envoie deux morceaux et termine : transcription exécutée en ligne."""
    client = ctx["client"]
    rec = create(client)
    assert put_chunk(client, rec["id"], 0, WEBM_HEADER).status_code == 200
    assert put_chunk(client, rec["id"], 1, WEBM_NEXT).status_code == 200
    response = client.post(f"/recordings/{rec['id']}/finish", json={"duree_secondes": 14.5})
    assert response.status_code == 202, response.text
    return client.get(f"/recordings/{rec['id']}").json()


def review(ctx: dict, rec_id: int) -> None:
    """Relecture : Alice pour tous, puis Bruno pour le deuxième segment."""
    client = ctx["client"]
    assert (
        client.post(
            f"/recordings/{rec_id}/speakers/rename",
            json={"ancien": "Intervenant 1", "nouveau": "Alice"},
        ).status_code
        == 200
    )
    segments = client.get(f"/recordings/{rec_id}/segments").json()
    assert (
        client.patch(
            f"/recordings/{rec_id}/segments/{segments[1]['id']}", json={"locuteur": "Bruno"}
        ).status_code
        == 200
    )


# --------------------------------------------------------------------------
# Création et consentement
# --------------------------------------------------------------------------


def test_consent_is_mandatory(ctx: dict) -> None:
    client = ctx["client"]
    body = {"titre": "R", "date_reunion": "2026-12-01", "mime_type": "audio/webm"}
    assert client.post("/recordings", json={**body, "consentement": False}).status_code == 422
    assert client.post("/recordings", json=body).status_code == 422


def test_create_normalizes_mime_and_title(ctx: dict) -> None:
    rec = create(ctx["client"], titre="  Point projet  ")
    assert rec["statut"] == "enregistrement"
    assert rec["mime_type"] == "audio/webm"
    assert rec["titre"] == "Point projet"


def test_unsupported_format_is_rejected(ctx: dict) -> None:
    response = ctx["client"].post(
        "/recordings",
        json={
            "titre": "R",
            "date_reunion": "2026-12-01",
            "consentement": True,
            "mime_type": "video/x-msvideo",
        },
    )
    assert response.status_code == 400


# --------------------------------------------------------------------------
# Morceaux
# --------------------------------------------------------------------------


def test_first_chunk_content_is_checked(ctx: dict) -> None:
    rec = create(ctx["client"])
    response = put_chunk(ctx["client"], rec["id"], 0, b"<html>pas de l'audio</html>")
    assert response.status_code == 400
    assert "ne correspond pas" in response.json()["detail"]


def test_chunk_resend_replaces_previous(ctx: dict) -> None:
    client = ctx["client"]
    rec = create(client)
    put_chunk(client, rec["id"], 0, WEBM_HEADER)
    put_chunk(client, rec["id"], 1, WEBM_NEXT)
    response = put_chunk(client, rec["id"], 1, WEBM_NEXT + b"\x02" * 10)
    assert response.status_code == 200
    assert response.json()["nb_morceaux"] == 2
    assert response.json()["taille_octets"] == len(WEBM_HEADER) + len(WEBM_NEXT) + 10
    assert client.get(f"/recordings/{rec['id']}/chunks").json() == {"indices": [0, 1]}


def test_chunk_size_limits(ctx: dict, monkeypatch) -> None:
    client = ctx["client"]
    rec = create(client)
    monkeypatch.setattr(settings, "RECORDING_MAX_CHUNK_BYTES", 100)
    assert put_chunk(client, rec["id"], 0, WEBM_HEADER + b"\x00" * 100).status_code == 400
    assert put_chunk(client, rec["id"], 0, b"").status_code == 400
    monkeypatch.setattr(settings, "RECORDING_MAX_TOTAL_BYTES", 100)
    assert put_chunk(client, rec["id"], 0, WEBM_HEADER).status_code == 200
    assert put_chunk(client, rec["id"], 1, WEBM_NEXT).status_code == 400  # total dépassé


def test_chunk_with_other_content_type_is_rejected(ctx: dict) -> None:
    rec = create(ctx["client"])
    assert put_chunk(ctx["client"], rec["id"], 0, WEBM_HEADER, mime="audio/mpeg").status_code == 400
    assert (
        put_chunk(
            ctx["client"], rec["id"], 0, WEBM_HEADER, mime="application/octet-stream"
        ).status_code
        == 200
    )


def test_finish_requires_all_chunks(ctx: dict) -> None:
    client = ctx["client"]
    rec = create(client)
    assert (
        client.post(f"/recordings/{rec['id']}/finish", json={}).status_code == 400
    )  # aucun morceau
    put_chunk(client, rec["id"], 0, WEBM_HEADER)
    put_chunk(client, rec["id"], 2, WEBM_NEXT)
    response = client.post(f"/recordings/{rec['id']}/finish", json={})
    assert response.status_code == 400
    assert "Morceaux manquants : 1" in response.json()["detail"]
    assert client.get(f"/recordings/{rec['id']}").json()["statut"] == "enregistrement"


# --------------------------------------------------------------------------
# Transcription
# --------------------------------------------------------------------------


def test_finish_transcribes_and_deletes_audio(ctx: dict) -> None:
    rec = record_and_finish(ctx)
    assert rec["statut"] == "relecture"
    assert rec["audio_supprime"] is True
    assert rec["duree_secondes"] == 14.5
    # Les morceaux ont été concaténés dans l'ordre avant la transcription.
    assert ctx["transcriber"].contents == [WEBM_HEADER + WEBM_NEXT]
    assert not ctx["storage"].folder(rec["id"]).exists()
    segments = ctx["client"].get(f"/recordings/{rec['id']}/segments").json()
    assert [s["locuteur"] for s in segments] == ["Intervenant 1"] * 3
    assert [s["debut"] for s in segments] == [0.0, 4.2, 9.8]
    assert ctx["runner"].submitted == [f"recording:{rec['id']}"]


def test_audio_kept_when_configured(ctx: dict) -> None:
    ctx["storage"] = RecordingStorage(ctx["storage"].root, keep_audio=True)
    rec = record_and_finish(ctx)
    assert rec["audio_supprime"] is False
    assert (ctx["storage"].folder(rec["id"]) / "audio.webm").read_bytes() == WEBM_HEADER + WEBM_NEXT


def test_chunk_after_finish_is_conflict(ctx: dict) -> None:
    rec = record_and_finish(ctx)
    assert put_chunk(ctx["client"], rec["id"], 2, WEBM_NEXT).status_code == 409


def test_transcription_error_keeps_audio_and_allows_retry(ctx: dict) -> None:
    ctx["transcriber"] = CapturingTranscriber(error="Modèle Whisper introuvable")
    rec = record_and_finish(ctx)
    assert rec["statut"] == "erreur"
    assert "Modèle Whisper introuvable" in rec["message_erreur"]
    assert rec["audio_supprime"] is False
    assert (ctx["storage"].folder(rec["id"]) / "audio.webm").is_file()

    ctx["transcriber"] = CapturingTranscriber(SEGMENTS)
    response = ctx["client"].post(f"/recordings/{rec['id']}/retry")
    assert response.status_code == 202
    after = ctx["client"].get(f"/recordings/{rec['id']}").json()
    assert after["statut"] == "relecture"
    assert after["message_erreur"] is None
    assert ctx["transcriber"].contents == [WEBM_HEADER + WEBM_NEXT]


def test_no_speech_is_an_error(ctx: dict) -> None:
    ctx["transcriber"] = CapturingTranscriber([])
    rec = record_and_finish(ctx)
    assert rec["statut"] == "erreur"
    assert "Aucune parole" in rec["message_erreur"]


def test_retry_refused_after_success(ctx: dict) -> None:
    rec = record_and_finish(ctx)
    assert ctx["client"].post(f"/recordings/{rec['id']}/retry").status_code == 409


# --------------------------------------------------------------------------
# Relecture
# --------------------------------------------------------------------------


def test_segment_edit_and_validation(ctx: dict) -> None:
    client = ctx["client"]
    rec = record_and_finish(ctx)
    segment = client.get(f"/recordings/{rec['id']}/segments").json()[0]
    response = client.patch(
        f"/recordings/{rec['id']}/segments/{segment['id']}", json={"texte": "  Bonjour   à tous.  "}
    )
    assert response.status_code == 200
    assert response.json()["texte"] == "Bonjour à tous."
    assert (
        client.patch(
            f"/recordings/{rec['id']}/segments/{segment['id']}", json={"texte": "   "}
        ).status_code
        == 422
    )
    assert (
        client.patch(f"/recordings/{rec['id']}/segments/999999", json={"texte": "x"}).status_code
        == 404
    )


def test_segment_edit_refused_outside_review(ctx: dict) -> None:
    client = ctx["client"]
    rec = record_and_finish(ctx)
    review(ctx, rec["id"])
    client.post(f"/recordings/{rec['id']}/analyze", json={"confirmer_relecture": True})
    segment = client.get(f"/recordings/{rec['id']}/segments").json()[0]
    assert (
        client.patch(
            f"/recordings/{rec['id']}/segments/{segment['id']}", json={"texte": "x"}
        ).status_code
        == 409
    )


def test_rename_speaker(ctx: dict) -> None:
    client = ctx["client"]
    rec = record_and_finish(ctx)
    url = f"/recordings/{rec['id']}/speakers/rename"
    response = client.post(url, json={"ancien": "Intervenant 1", "nouveau": "Alice"})
    assert response.json() == {"segments_modifies": 3}
    assert client.post(url, json={"ancien": "Intervenant 9", "nouveau": "Bob"}).status_code == 400
    assert client.post(url, json={"ancien": "Alice", "nouveau": "Alice : Bob"}).status_code == 422


# --------------------------------------------------------------------------
# Analyse
# --------------------------------------------------------------------------


def test_analysis_requires_confirmation_and_named_speakers(ctx: dict) -> None:
    client = ctx["client"]
    rec = record_and_finish(ctx)
    url = f"/recordings/{rec['id']}/analyze"
    assert client.post(url, json={"confirmer_relecture": False}).status_code == 422
    response = client.post(url, json={"confirmer_relecture": True})
    assert response.status_code == 409
    assert "Intervenant 1" in response.json()["detail"]
    assert ctx["llm"].calls == []  # rien n'est parti vers le LLM


def test_full_flow_with_timestamps(ctx: dict, monkeypatch) -> None:
    """Parcours complet avec le prompt v4 : horodatages calculés, garde-fous, validation."""
    monkeypatch.setattr(settings, "EXTRACTION_PROMPT_VERSION", "v4")
    client = ctx["client"]
    rec = record_and_finish(ctx)
    review(ctx, rec["id"])

    response = client.post(f"/recordings/{rec['id']}/analyze", json={"confirmer_relecture": True})
    assert response.status_code == 202
    rec = client.get(f"/recordings/{rec['id']}").json()
    assert rec["statut"] == "termine"

    # Texte envoyé au LLM : reconstruit au format « Nom : texte » depuis les segments relus.
    sent = ctx["llm"].calls[0]["user"]
    assert (
        "Alice : Bonjour à tous, nous validons le budget du projet.\n"
        "Bruno : Je vais préparer le planning d'ici vendredi prochain.\n"
        "Alice : La question du fournisseur reste ouverte."
    ) in sent
    assert "points_discutes" in sent  # prompt v4

    meeting = client.get(f"/meetings/{rec['meeting_id']}").json()
    assert meeting["origine"] == "enregistrement"
    assert meeting["statut"] == "brouillon"
    assert meeting["decisions"][0]["debut_secondes"] == 0.0
    task = meeting["tasks"][0]
    assert task["responsable"] == "Bruno"
    assert task["debut_secondes"] == 4.2
    assert (
        task["echeance_date"] == "2026-12-04"
    )  # calculée par le code (« vendredi prochain » = vendredi de la semaine)
    assert meeting["points_ouverts"][0]["debut_secondes"] == 9.8
    budget, invented = meeting["points_discutes"]
    assert (budget["a_verifier"], budget["debut_secondes"]) == (False, 0.0)
    # Citation absente de la transcription : conservée, marquée, sans horodatage.
    assert invented["a_verifier"] is True
    assert invented["debut_secondes"] is None

    # Un point « à vérifier » bloque la validation, comme décisions et tâches.
    assert client.post(f"/meetings/{meeting['id']}/validate").status_code == 409
    patched = client.patch(
        f"/meetings/{meeting['id']}/points-discutes/{invented['id']}", json={"a_verifier": False}
    )
    assert patched.json()["a_verifier"] is False
    assert client.post(f"/meetings/{meeting['id']}/validate").status_code == 200


def test_open_point_routes(ctx: dict, monkeypatch) -> None:
    monkeypatch.setattr(settings, "EXTRACTION_PROMPT_VERSION", "v4")
    client = ctx["client"]
    rec = record_and_finish(ctx)
    review(ctx, rec["id"])
    client.post(f"/recordings/{rec['id']}/analyze", json={"confirmer_relecture": True})
    meeting_id = client.get(f"/recordings/{rec['id']}").json()["meeting_id"]
    point = client.get(f"/meetings/{meeting_id}").json()["points_ouverts"][0]
    url = f"/meetings/{meeting_id}/points-ouverts/{point['id']}"
    edited = client.patch(url, json={"question": "Quel fournisseur retenir ?"})
    assert edited.json()["question"] == "Quel fournisseur retenir ?"
    assert client.patch(url, json={"inconnu": 1}).status_code == 422
    assert client.delete(url).status_code == 204
    assert client.get(f"/meetings/{meeting_id}").json()["points_ouverts"] == []
    assert client.delete(url).status_code == 404


def test_default_prompt_v3_gives_no_points(ctx: dict) -> None:
    """Avec v3 (défaut) et une réponse au format v1, les nouvelles listes restent vides."""
    ctx["llm"] = MockLLMClient(
        lambda s, u: llm_response(points_discutes=None, points_ouverts=None).replace(
            ', "points_discutes": null, "points_ouverts": null', ""
        )
    )
    client = ctx["client"]
    rec = record_and_finish(ctx)
    review(ctx, rec["id"])
    client.post(f"/recordings/{rec['id']}/analyze", json={"confirmer_relecture": True})
    meeting = client.get(
        f"/meetings/{client.get(f'/recordings/{rec['id']}').json()['meeting_id']}"
    ).json()
    assert meeting["points_discutes"] == [] and meeting["points_ouverts"] == []
    assert "points_discutes" not in ctx["llm"].calls[0]["user"]


def test_analysis_failure_returns_to_review(ctx: dict) -> None:
    ctx["llm"] = MockLLMClient(lambda s, u: "pas du JSON")
    client = ctx["client"]
    rec = record_and_finish(ctx)
    review(ctx, rec["id"])
    client.post(f"/recordings/{rec['id']}/analyze", json={"confirmer_relecture": True})
    after = client.get(f"/recordings/{rec['id']}").json()
    assert after["statut"] == "relecture"
    assert after["meeting_id"] is None
    assert after["message_erreur"].startswith("Analyse impossible")
    session = ctx["factory"]()
    try:
        assert session.query(Meeting).count() == 0
    finally:
        session.close()


def test_delete_recording_keeps_meeting(ctx: dict) -> None:
    client = ctx["client"]
    rec = record_and_finish(ctx)
    review(ctx, rec["id"])
    client.post(f"/recordings/{rec['id']}/analyze", json={"confirmer_relecture": True})
    meeting_id = client.get(f"/recordings/{rec['id']}").json()["meeting_id"]
    assert client.delete(f"/recordings/{rec['id']}").status_code == 204
    assert client.get(f"/recordings/{rec['id']}").status_code == 404
    assert client.get(f"/meetings/{meeting_id}").status_code == 200


def test_list_recordings_and_owner_filter(ctx: dict) -> None:
    import uuid

    client = ctx["client"]
    first = create(client, titre="A")
    second = create(client, titre="B")
    assert [r["id"] for r in client.get("/recordings").json()] == [second["id"], first["id"]]
    session = ctx["factory"]()
    try:
        other = Recording(
            owner_id=uuid.uuid4(),
            titre="Autre",
            date_reunion=date(2026, 12, 1),
            consentement=True,
            mime_type="audio/webm",
        )
        session.add(other)
        session.commit()
        assert recording_service.get_recording(session, other.id, uuid.uuid4()) is None
        assert recording_service.get_recording(session, other.id, other.owner_id).id == other.id
        assert recording_service.list_recordings(session, uuid.uuid4()) == []
    finally:
        session.close()


def test_job_already_running_is_conflict(ctx: dict) -> None:
    client = ctx["client"]
    rec = create(client)
    put_chunk(client, rec["id"], 0, WEBM_HEADER)
    ctx["runner"]._running.add(f"recording:{rec['id']}")  # simule un traitement en cours
    assert client.post(f"/recordings/{rec['id']}/finish", json={}).status_code == 409
    assert client.delete(f"/recordings/{rec['id']}").status_code == 409


def test_mock_transcriber_requires_file(tmp_path) -> None:
    with pytest.raises(TranscriptionError):
        MockTranscriber().transcribe(tmp_path / "absent.webm")
