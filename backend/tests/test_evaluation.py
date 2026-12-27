"""Tests unitaires et d'intégration du module d'évaluation reproductible."""

import json

# Import des fonctions du module evaluation/evaluate.py
import sys
from pathlib import Path

import pytest

from app.schemas import ExtractedDecision, ExtractedTask, ExtractionResult
from app.services.llm_client import MockLLMClient

EVAL_DIR = Path(__file__).resolve().parent.parent.parent / "evaluation"
if str(EVAL_DIR) not in sys.path:
    sys.path.insert(0, str(EVAL_DIR))

from evaluate import (  # noqa: E402 (après l'ajout de evaluation/ au chemin)
    compute_cache_key,
    compute_prf1,
    detect_hallucinations,
    get_cached_result,
    match_items,
    run_evaluation,
    save_cached_result,
)

# ==============================================================================
# 1. Tests d'appariement et calcul de métriques (P / R / F1)
# ==============================================================================


def test_match_items_exact_source_and_similarity() -> None:
    """Vérifie l'appariement sur citation exacte, sur similarité >= 0.70 et le rejet < 0.70."""
    extracted = [
        ExtractedDecision(
            texte="Migration vers PostgreSQL",
            source="Nous validons l'adoption de PostgreSQL.",
        ),
        ExtractedDecision(
            texte="Déploiement sur cluster Kubernetes",
            source="Déploiement immédiat sur K8s.",
        ),
        ExtractedDecision(
            texte="Achat de nouveaux serveurs dédiés",
            source="Nous achetons de nouveaux serveurs dédiés.",
        ),
    ]

    annotated = [
        # Correspondance exacte de source
        ExtractedDecision(
            texte="Adoption de PostgreSQL en base principale",
            source="Nous validons l'adoption de PostgreSQL.",
        ),
        # Correspondance par similarité textuelle élevée (>= 0.70)
        ExtractedDecision(
            texte="Déploiement sur le cluster Kubernetes de production",
            source="Déploiement sur K8s validé collectivement.",
        ),
        # Décision annotée non couverte par l'extraction
        ExtractedDecision(
            texte="Gel des recrutements pour le trimestre",
            source="Nous actons le gel des recrutements.",
        ),
    ]

    matched, fp, fn = match_items(extracted, annotated, text_attr="texte")

    assert len(matched) == 2
    assert len(fp) == 1
    assert fp[0].texte == "Achat de nouveaux serveurs dédiés"
    assert len(fn) == 1
    assert fn[0].texte == "Gel des recrutements pour le trimestre"


def test_compute_prf1_metrics() -> None:
    """Vérifie la formule mathématique de la précision, du rappel et du F1-score."""
    # Cas parfait : 5 TP, 0 FP, 0 FN -> 1.0, 1.0, 1.0
    p, r, f1 = compute_prf1(tp=5, fp=0, fn=0)
    assert p == 1.0 and r == 1.0 and f1 == 1.0

    # Cas partiel : 2 TP, 1 FP, 1 FN
    # P = 2 / (2+1) = 0.666..., R = 2 / (2+1) = 0.666..., F1 = 0.666...
    p, r, f1 = compute_prf1(tp=2, fp=1, fn=1)
    assert pytest.approx(p, 0.01) == 0.667
    assert pytest.approx(r, 0.01) == 0.667
    assert pytest.approx(f1, 0.01) == 0.667

    # Cas vide : 0 TP, 0 FP, 0 FN -> 1.0, 1.0, 0.0
    p, r, f1 = compute_prf1(tp=0, fp=0, fn=0)
    assert p == 1.0 and r == 1.0


# ==============================================================================
# 2. Tests de détection d'hallucinations
# ==============================================================================


def test_detect_hallucinations_before_guardrails() -> None:
    """Vérifie l'identification exacte des éléments dont la source est absente de la transcription."""
    transcript = (
        "Alice : Nous validons le projet Alpha pour le mois prochain.\n"
        "Bob : Je vais rédiger la documentation."
    )

    valid_dec = ExtractedDecision(
        texte="Validation du projet Alpha",
        source="Nous validons le projet Alpha pour le mois prochain.",
    )
    hallucinated_task = ExtractedTask(
        description="Acheter du matériel",
        responsable="Charlie",
        source="Charlie : Je vais acheter 10 ordinateurs demain matin.",
    )

    hallucinations = detect_hallucinations([valid_dec, hallucinated_task], transcript)
    assert len(hallucinations) == 1
    assert hallucinations[0].source == "Charlie : Je vais acheter 10 ordinateurs demain matin."


# ==============================================================================
# 3. Tests du Cache Disque
# ==============================================================================


def test_cache_save_and_retrieve(tmp_path: Path) -> None:
    """Vérifie la cohérence de l'enregistrement et de la lecture dans le cache disque."""
    model_name = "test-model"
    prompt_version = "v3"
    transcript = "Alice : Bonjour.\nBob : Salut."

    key = compute_cache_key(model_name, prompt_version, transcript)
    assert get_cached_result(tmp_path, key) is None

    sample_result = ExtractionResult(
        resume="Résumé test",
        sujets=["Sujet test"],
        decisions=[ExtractedDecision(texte="Décision test", source="Alice : Bonjour.")],
        taches=[],
    )

    save_cached_result(tmp_path, key, model_name, prompt_version, sample_result)

    retrieved = get_cached_result(tmp_path, key)
    assert retrieved is not None
    assert retrieved.resume == "Résumé test"
    assert len(retrieved.decisions) == 1
    assert retrieved.decisions[0].texte == "Décision test"


def test_evaluation_second_run_uses_cache_without_calling_llm(tmp_path: Path) -> None:
    """Vérifie qu'une deuxième évaluation sur les mêmes données utilise le cache sans rappel LLM."""
    cache_dir = tmp_path / "cache"
    results_file = tmp_path / "results.md"

    mock_response = json.dumps(
        {
            "resume": "Synthèse réunion 01",
            "sujets": ["Base de données"],
            "decisions": [
                {
                    "texte": "Adoption de PostgreSQL en remplacement de MySQL.",
                    "source": "Nous validons l'adoption de PostgreSQL en remplacement de MySQL.",
                }
            ],
            "taches": [
                {
                    "description": "Rédaction du plan de migration vers PostgreSQL.",
                    "responsable": "Julien",
                    "echeance_texte": "15 décembre 2026",
                    "echeance_date": None,
                    "source": "Je prends en charge la rédaction du plan de migration pour le 15 décembre 2026.",
                }
            ],
        }
    )

    mock_client = MockLLMClient(responses=[mock_response])

    # 1. Premier run : exécute l'appel LLM et peuple le cache
    results_1, stopped_1 = run_evaluation(
        model_name="mock-model",
        prompt_version="v3",
        only_subset=["reunion_01"],
        cache_dir_path=cache_dir,
        results_file_path=results_file,
        pause_seconds=0.0,
        llm_client=mock_client,
    )

    assert len(results_1) == 1
    assert not stopped_1
    assert len(mock_client.calls) == 1  # 1 appel effectué

    # 2. Deuxième run : le mock ne contient plus de réponse programmée ;
    # s'il était appelé, il lèverait une exception RuntimeError.
    results_2, stopped_2 = run_evaluation(
        model_name="mock-model",
        prompt_version="v3",
        only_subset=["reunion_01"],
        cache_dir_path=cache_dir,
        results_file_path=results_file,
        pause_seconds=0.0,
        llm_client=mock_client,
    )

    assert len(results_2) == 1
    assert not stopped_2
    assert len(mock_client.calls) == 1  # Toujours 1 seul appel au total !


# ==============================================================================
# 4. Test d'arrêt propre sur erreur 429 simulée
# ==============================================================================


def test_evaluation_clean_stop_on_429_rate_limit(tmp_path: Path) -> None:
    """Vérifie l'interruption propre lors d'une erreur 429 (quota épuisé) avec sauvegarde partielle."""
    cache_dir = tmp_path / "cache"
    results_file = tmp_path / "results.md"

    # Réponse valide pour la première réunion
    valid_response = json.dumps(
        {
            "resume": "Synthèse valide",
            "sujets": ["Sujet"],
            "decisions": [],
            "taches": [],
        }
    )

    # Fonction simulant une exception 429 au 2e appel
    call_count = 0

    def mock_generate(system: str, user: str) -> str:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return valid_response
        raise RuntimeError("429 RESOURCE_EXHAUSTED : Quota exceeded for model")

    mock_client = MockLLMClient(responses=mock_generate)

    # Évaluation sur reunion_01 et reunion_02
    results, stopped_on_quota = run_evaluation(
        model_name="mock-model-429",
        prompt_version="v3",
        only_subset=["reunion_01", "reunion_02"],
        cache_dir_path=cache_dir,
        results_file_path=results_file,
        pause_seconds=0.0,
        llm_client=mock_client,
    )

    # L'exécution doit s'arrêter proprement au 2e appel sans lever d'exception
    assert stopped_on_quota is True
    assert len(results) == 1  # La première réunion a été traitée et sauvegardée
    assert results[0].filename == "reunion_01"

    # Vérification que le fichier de résultats a bien consigné l'alerte 429
    content = results_file.read_text(encoding="utf-8")
    assert "Interruption sur quota atteint (429)" in content
    assert "reunion_02" in content


def test_evaluation_exports_numeric_metrics_only(tmp_path: Path) -> None:
    """L'export --json-out ne contient que des métriques chiffrées, jamais de texte extrait."""
    json_out = tmp_path / "metrics" / "mock__v3.json"
    secret = "Texte extrait qui ne doit jamais sortir dans le fichier de métriques."
    mock_response = json.dumps(
        {
            "resume": secret,
            "sujets": [secret],
            "decisions": [{"texte": secret, "source": secret}],
            "taches": [],
        }
    )

    run_evaluation(
        model_name="mock-model",
        prompt_version="v3",
        only_subset=["reunion_01"],
        cache_dir_path=tmp_path / "cache",
        results_file_path=tmp_path / "results.md",
        pause_seconds=0.0,
        llm_client=MockLLMClient(responses=[mock_response]),
        json_out_path=json_out,
    )

    contenu = json_out.read_text(encoding="utf-8")
    metrics = json.loads(contenu)
    assert secret not in contenu
    assert metrics["model"] == "mock-model"
    assert metrics["prompt_version"] == "v3"
    assert metrics["n_reunions"] == 1
    assert metrics["complet"] is True
    assert set(metrics["decisions"]) == {"precision", "rappel", "f1"}
    assert 0.0 <= metrics["taches"]["f1"] <= 1.0
    # La décision inventée est comptée comme hallucination avant garde-fous.
    assert metrics["hallucinations_avant_garde_fous"] > 0
