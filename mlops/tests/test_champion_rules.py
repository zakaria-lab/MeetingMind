"""Tests des règles de sélection du champion (sans MLflow, sans réseau)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from champion_rules import (  # noqa: E402 (après l'ajout du dossier au chemin)
    ValidationGateError,
    choisir_extracteur,
    choisir_transcripteur,
    etiquettes_ci,
)


def _extracteur(prompt: str, f1_dec: float, f1_tache: float, complet: bool = True) -> dict:
    """Métriques d'extraction factices, au format de evaluate.py --json-out."""
    return {
        "model": "modele-test",
        "prompt_version": prompt,
        "complet": complet,
        "decisions": {"precision": 1.0, "rappel": 1.0, "f1": f1_dec},
        "taches": {
            "precision": 1.0,
            "rappel": 1.0,
            "f1": f1_tache,
            "exactitude_responsable": 1.0,
            "exactitude_echeance": 1.0,
        },
        "hallucinations_avant_garde_fous": 0.0,
    }


def test_extracteur_meilleur_f1_moyen_gagne() -> None:
    decision = choisir_extracteur(
        [_extracteur("v3", 0.90, 0.80), _extracteur("v4", 0.92, 0.84)], seuil_f1=0.80
    )
    assert decision.candidat["prompt_version"] == "v4"
    assert decision.score == pytest.approx(0.88)


def test_extracteur_sous_le_seuil_bloque_le_deploiement() -> None:
    with pytest.raises(ValidationGateError, match="F1 moyen"):
        choisir_extracteur([_extracteur("v3", 0.60, 0.70)], seuil_f1=0.80)


def test_extracteur_evaluation_incomplete_ignoree() -> None:
    """Une évaluation coupée par le quota (429) ne peut pas devenir champion."""
    decision = choisir_extracteur(
        [_extracteur("v4", 0.99, 0.99, complet=False), _extracteur("v3", 0.85, 0.85)],
        seuil_f1=0.80,
    )
    assert decision.candidat["prompt_version"] == "v3"


def test_extracteur_sans_metrique_bloque() -> None:
    with pytest.raises(ValidationGateError, match="Aucune métrique"):
        choisir_extracteur([], seuil_f1=0.80)


def _whisper(modele: str, wer: float, rtf: float, memoire: int) -> dict:
    return {"modele": modele, "wer": wer, "facteur_temps_reel": rtf, "memoire_pic_mo": memoire}


def test_transcripteur_wer_le_plus_bas_sous_contraintes() -> None:
    candidats = [_whisper("small", 0.041, 0.33, 691), _whisper("large-v3-turbo", 0.004, 0.70, 1816)]
    assert choisir_transcripteur(candidats, 1.0, 3000).candidat["modele"] == "large-v3-turbo"
    # Avec peu de mémoire (offre Azure modeste), le modèle léger est retenu.
    assert choisir_transcripteur(candidats, 1.0, 1000).candidat["modele"] == "small"


def test_transcripteur_trop_lent_bloque() -> None:
    with pytest.raises(ValidationGateError):
        choisir_transcripteur([_whisper("lent", 0.01, 1.5, 500)], 1.0, 3000)


def test_etiquettes_ci_en_local() -> None:
    """Hors de GitHub Actions, seule l'origine est indiquée."""
    assert etiquettes_ci({}) == {"origine": "local"}


def test_etiquettes_ci_dans_github_actions() -> None:
    """Dans la CI, le run est relié à son commit et à la page du run GitHub."""
    env = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_SHA": "33c3ac6abcdef0123456789",
        "GITHUB_REF_NAME": "main",
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "zakaria-lab/MeetingMind",
        "GITHUB_RUN_ID": "52588080305",
    }
    assert etiquettes_ci(env) == {
        "origine": "github-actions",
        "commit": "33c3ac6abcde",
        "branche": "main",
        "run_github": "https://github.com/zakaria-lab/MeetingMind/actions/runs/52588080305",
    }
