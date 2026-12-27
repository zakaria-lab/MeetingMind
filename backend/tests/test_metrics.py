"""Tests de la supervision : route /metrics, métriques métier et CORS configurable."""

from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app.config import Settings
from app.main import app
from app.metrics import record_guarded_result
from app.schemas import GuardedDecision, GuardedResult, GuardedTask


def _valeur(nom: str, labels: dict[str, str]) -> float:
    """Valeur courante d'un compteur (0 s'il n'a jamais été incrémenté)."""
    return REGISTRY.get_sample_value(nom, labels) or 0.0


def test_metrics_route_exposes_business_metrics() -> None:
    """GET /metrics répond 200 au format Prometheus avec les métriques MeetingMind."""
    response = TestClient(app).get("/metrics")
    assert response.status_code == 200
    assert "meetingmind_elements_a_verifier_total" in response.text
    assert "meetingmind_validations_total" in response.text


def test_record_guarded_result_counts_flagged_items() -> None:
    """Les éléments extraits et ceux marqués à vérifier sont comptés par type."""
    avant_extraits = _valeur("meetingmind_elements_extraits_total", {"type": "decision"})
    avant_douteux = _valeur("meetingmind_elements_a_verifier_total", {"type": "decision"})
    avant_taches = _valeur("meetingmind_elements_a_verifier_total", {"type": "tache"})

    record_guarded_result(
        GuardedResult(
            resume="Résumé.",
            sujets=[],
            decisions=[
                GuardedDecision(texte="A", source="a"),
                GuardedDecision(
                    texte="B", source="b", a_verifier=True, raison_verification="absente"
                ),
            ],
            taches=[GuardedTask(description="T", source="t")],
        )
    )

    assert (
        _valeur("meetingmind_elements_extraits_total", {"type": "decision"}) == avant_extraits + 2
    )
    assert (
        _valeur("meetingmind_elements_a_verifier_total", {"type": "decision"}) == avant_douteux + 1
    )
    assert _valeur("meetingmind_elements_a_verifier_total", {"type": "tache"}) == avant_taches


def test_metrics_contain_no_meeting_data() -> None:
    """Aucune donnée de réunion (texte, citation) ne fuit dans /metrics."""
    record_guarded_result(
        GuardedResult(
            resume="Résumé confidentiel.",
            sujets=["Sujet secret"],
            decisions=[GuardedDecision(texte="Décision secrète", source="citation secrète")],
            taches=[],
        )
    )
    body = TestClient(app).get("/metrics").text
    assert "secret" not in body


def test_cors_origins_are_configurable() -> None:
    """CORS_ORIGINS accepte une liste séparée par des virgules (espaces ignorés)."""
    settings = Settings(CORS_ORIGINS=" https://a.example ,https://b.example,, ")
    assert settings.cors_origins_list() == ["https://a.example", "https://b.example"]


def test_mock_provider_returns_empty_valid_extraction() -> None:
    """Le fournisseur « mock » (démonstration, JMeter) n'invente aucun élément."""
    from datetime import date

    from app.services.extraction import extract
    from app.services.llm_client import SIMULATED_SUMMARY, create_llm_client

    result = extract(
        transcript="Alice : Bonjour.\nBob : Nous validons le budget.",
        meeting_date=date(2026, 1, 15),
        llm_client=create_llm_client("mock"),
    )
    assert result.resume == SIMULATED_SUMMARY
    assert result.decisions == [] and result.taches == []
