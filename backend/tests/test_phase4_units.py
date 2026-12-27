"""Tests unitaires de la phase 4 : horodatages, contrat d'extraction v2, transcripteur, travaux."""

import json
import threading
from dataclasses import dataclass

import pytest

from app.config import settings
from app.schemas import ExtractionResult
from app.services import transcription
from app.services.extraction import extract
from app.services.guardrails import apply_guardrails
from app.services.jobs import JobRunner
from app.services.llm_client import MockLLMClient
from app.services.preprocessing import clean_transcript, detect_speakers
from app.services.timestamps import build_timed_transcript
from app.services.transcription import (
    FasterWhisperTranscriber,
    MockTranscriber,
    TranscriptionError,
)


@dataclass
class Seg:
    debut: float
    locuteur: str
    texte: str


SEGMENTS = [
    Seg(0.0, "Alice", "Bonjour à tous."),
    Seg(2.5, "Alice", "Nous validons   le budget."),
    Seg(6.0, "Bruno", "Je vais préparer le planning."),
    Seg(9.0, "Alice", "Le fournisseur reste à choisir."),
]


# --------------------------------------------------------------------------
# Reconstruction et horodatages
# --------------------------------------------------------------------------


def test_rebuild_merges_consecutive_speaker_segments() -> None:
    timed = build_timed_transcript(SEGMENTS)
    assert timed.text == (
        "Alice : Bonjour à tous. Nous validons le budget.\n"
        "Bruno : Je vais préparer le planning.\n"
        "Alice : Le fournisseur reste à choisir."
    )
    assert detect_speakers(timed.text) == ["Alice", "Bruno"]
    # Le nettoyage du pipeline ne modifie pas le texte reconstruit (positions intactes).
    assert clean_transcript(timed.text) == timed.text


def test_locate_exact_case_insensitive_and_fuzzy() -> None:
    timed = build_timed_transcript(SEGMENTS)
    assert timed.locate("Nous validons le budget.") == 2.5
    assert timed.locate("bonjour à tous.") == 0.0
    assert (
        timed.locate("Je vais préparer le planing.") == 6.0
    )  # faute de frappe : recherche approchée
    assert timed.locate("Le fournisseur reste à choisir.") == 9.0


def test_locate_returns_none_when_absent() -> None:
    timed = build_timed_transcript(SEGMENTS)
    assert timed.locate("Nous changeons de serveur demain matin.") is None
    assert timed.locate("") is None
    assert timed.locate(None) is None
    assert build_timed_transcript([]).locate("Bonjour") is None


def test_empty_segments_are_skipped() -> None:
    timed = build_timed_transcript([Seg(0.0, "Alice", "   "), Seg(1.0, "Alice", "Bonjour.")])
    assert timed.text == "Alice : Bonjour."
    assert timed.locate("Bonjour.") == 1.0


# --------------------------------------------------------------------------
# Contrat d'extraction v2
# --------------------------------------------------------------------------

V1_RESPONSE = {
    "resume": "R",
    "sujets": ["S"],
    "decisions": [],
    "taches": [],
}


def test_v1_response_still_valid_with_empty_new_lists() -> None:
    result = ExtractionResult.model_validate(V1_RESPONSE)
    assert result.points_discutes == [] and result.points_ouverts == []


def test_v2_rejects_unknown_fields_in_points() -> None:
    bad = {
        **V1_RESPONSE,
        "points_discutes": [{"titre": "T", "synthese": "S", "source": "x", "minute": 3}],
    }
    with pytest.raises(ValueError):
        ExtractionResult.model_validate(bad)


def test_guardrails_flag_invented_point_sources() -> None:
    transcript = "Alice : Nous validons le budget.\nBruno : On verra pour le fournisseur."
    result = ExtractionResult.model_validate(
        {
            **V1_RESPONSE,
            "points_discutes": [
                {"titre": "Budget", "synthese": "Validé.", "source": "Nous validons le budget."},
                {
                    "titre": "Serveur",
                    "synthese": "Inventé.",
                    "source": "Nous changeons de serveur.",
                },
            ],
            "points_ouverts": [
                {"question": "Fournisseur ?", "source": "On verra pour le fournisseur."}
            ],
        }
    )
    guarded = apply_guardrails(result, transcript, ["Alice", "Bruno"])
    assert [p.a_verifier for p in guarded.points_discutes] == [False, True]
    assert guarded.points_discutes[1].raison_verification
    assert guarded.points_ouverts[0].a_verifier is False
    assert len(guarded.points_discutes) == 2  # jamais de suppression silencieuse


def test_chunked_extraction_merges_points_without_duplicates() -> None:
    lines = [f"Alice : Phrase numéro {i} de la réunion." for i in range(12)]
    transcript = "\n".join(lines)
    point = {"titre": "Budget", "synthese": "S", "source": "Phrase numéro 1 de la réunion."}
    responses = []

    def respond(system: str, user: str) -> str:
        if "résumés partiels" in user:
            return "Résumé global."
        responses.append(user)
        return json.dumps(
            {
                **V1_RESPONSE,
                "points_discutes": [point],
                "points_ouverts": [
                    {"question": f"Q{len(responses)}", "source": "Phrase numéro 2 de la réunion."}
                ],
            }
        )

    result = extract(
        transcript, llm_client=MockLLMClient(respond), max_chunk_chars=150, prompt_version="v4"
    )
    assert len(responses) > 1  # découpage effectif
    assert result.points_discutes == [
        ExtractionResult.model_validate(
            {**V1_RESPONSE, "points_discutes": [point]}
        ).points_discutes[0]
    ]
    assert [p.question for p in result.points_ouverts] == [
        f"Q{i}" for i in range(1, len(responses) + 1)
    ]
    assert result.resume == "Résumé global."


def test_prompt_v4_exists_and_v3_is_kept() -> None:
    from app.services.extraction import _load_prompt_template

    v3 = _load_prompt_template("v3")
    v4 = _load_prompt_template("v4")
    assert "points_discutes" not in v3
    assert "points_discutes" in v4 and "points_ouverts" in v4
    assert "Décider de ne pas décider" in v4  # règle v3 conservée
    assert settings.EXTRACTION_PROMPT_VERSION == "v3"  # v4 non adopté sans évaluation


# --------------------------------------------------------------------------
# Transcripteur et travaux de fond
# --------------------------------------------------------------------------


def test_transcriber_factory(monkeypatch) -> None:
    transcription._configured_transcriber.cache_clear()
    monkeypatch.setattr(settings, "TRANSCRIBER", "mock")
    assert isinstance(transcription.get_transcriber(), MockTranscriber)
    transcription._configured_transcriber.cache_clear()
    monkeypatch.setattr(settings, "TRANSCRIBER", "inconnu")
    with pytest.raises(ValueError):
        transcription.get_transcriber()
    transcription._configured_transcriber.cache_clear()
    monkeypatch.setattr(settings, "TRANSCRIBER", "faster_whisper")
    assert isinstance(transcription.get_transcriber(), FasterWhisperTranscriber)
    transcription._configured_transcriber.cache_clear()


def test_faster_whisper_missing_model_fails_without_download(tmp_path) -> None:
    """Modèle absent + local_only : erreur claire, aucun téléchargement."""
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF0000WAVE")
    transcriber = FasterWhisperTranscriber(model="models/modele-inexistant", local_only=True)
    with pytest.raises(TranscriptionError, match="WHISPER_MODEL"):
        transcriber.transcribe(audio)


def test_job_runner_refuses_duplicate_key() -> None:
    runner = JobRunner()
    started, release, done = threading.Event(), threading.Event(), threading.Event()

    def job() -> None:
        started.set()
        release.wait(5)
        done.set()

    assert runner.submit("recording:1", job) is True
    assert started.wait(5)
    assert runner.is_running("recording:1")
    assert runner.submit("recording:1", job) is False
    release.set()
    assert done.wait(5)
    runner._executor.shutdown(wait=True)
    assert not runner.is_running("recording:1")


def test_job_runner_survives_exception() -> None:
    runner = JobRunner()

    def failing() -> None:
        raise RuntimeError("boom")

    assert runner.submit("x", failing)
    runner._executor.shutdown(wait=True)
    assert not runner.is_running("x")
