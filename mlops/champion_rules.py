"""Règles de sélection du champion MeetingMind (sans dépendance à MLflow).

MeetingMind n'entraîne pas de modèle : il sélectionne des **configurations**
mesurées sur une vérité terrain (8 réunions annotées pour l'extracteur, un texte
de référence pour le transcripteur). Ce module contient uniquement les règles,
pour qu'elles soient testables sans MLflow.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Optional


class ValidationGateError(Exception):
    """Aucun candidat ne passe la porte de validation : le déploiement est bloqué."""


@dataclass(frozen=True)
class Decision:
    """Champion retenu et motif lisible, pour le journal et le rapport."""

    candidat: dict[str, Any]
    score: float
    motif: str


def score_extracteur(metrics: dict[str, Any]) -> float:
    """F1 moyen décisions + tâches (métrique de classement de l'extracteur)."""
    return (metrics["decisions"]["f1"] + metrics["taches"]["f1"]) / 2


def choisir_extracteur(candidats: list[dict[str, Any]], seuil_f1: float) -> Decision:
    """Meilleur F1 moyen parmi les évaluations complètes au-dessus du seuil.

    Départage : exactitude des responsables, puis taux d'hallucination le plus bas.
    """
    if not candidats:
        raise ValidationGateError(
            "Aucune métrique d'extraction : lancer evaluation/evaluate.py --json-out "
            "(évaluation réelle, décidée par l'équipe)."
        )
    complets = [c for c in candidats if c.get("complet")]
    eligibles = [c for c in complets if score_extracteur(c) >= seuil_f1]
    if not eligibles:
        meilleur: Optional[float] = max((score_extracteur(c) for c in complets), default=None)
        detail = f"meilleur F1 moyen {meilleur:.3f}" if meilleur is not None else "aucune complète"
        raise ValidationGateError(
            f"Aucun extracteur ne passe la porte (F1 moyen >= {seuil_f1:.2f}) : {detail}."
        )
    champion = max(
        eligibles,
        key=lambda c: (
            score_extracteur(c),
            c["taches"]["exactitude_responsable"],
            -c["hallucinations_avant_garde_fous"],
        ),
    )
    score = score_extracteur(champion)
    return Decision(
        champion,
        score,
        f"{champion['model']} + prompt {champion['prompt_version']} : "
        f"F1 moyen {score:.3f} >= {seuil_f1:.2f}",
    )


def choisir_transcripteur(
    candidats: list[dict[str, Any]], facteur_max: float, memoire_max_mo: int
) -> Decision:
    """WER le plus bas parmi les modèles assez rapides et assez légers.

    Contraintes : facteur temps réel < ``facteur_max`` (sinon la transcription
    prend plus longtemps que la réunion) et mémoire de pointe ≤ ``memoire_max_mo``.
    """
    eligibles = [
        c
        for c in candidats
        if c["facteur_temps_reel"] < facteur_max and c["memoire_pic_mo"] <= memoire_max_mo
    ]
    if not eligibles:
        raise ValidationGateError(
            f"Aucun transcripteur sous un facteur temps réel de {facteur_max} "
            f"et {memoire_max_mo} Mo de mémoire."
        )
    champion = min(eligibles, key=lambda c: (c["wer"], c["facteur_temps_reel"]))
    return Decision(
        champion,
        champion["wer"],
        f"{champion['modele']} : WER {champion['wer']:.1%}, "
        f"facteur temps réel {champion['facteur_temps_reel']:.2f}",
    )


def etiquettes_ci(environ: Mapping[str, str]) -> dict[str, str]:
    """Étiquettes de traçabilité d'un run lancé par GitHub Actions (vide en local).

    Elles relient chaque version du registre au commit et au run qui l'ont produite.
    """
    if not environ.get("GITHUB_ACTIONS"):
        return {"origine": "local"}
    serveur = environ.get("GITHUB_SERVER_URL", "https://github.com")
    depot = environ.get("GITHUB_REPOSITORY", "")
    numero = environ.get("GITHUB_RUN_ID", "")
    return {
        "origine": "github-actions",
        "commit": environ.get("GITHUB_SHA", "")[:12],
        "branche": environ.get("GITHUB_REF_NAME", ""),
        "run_github": f"{serveur}/{depot}/actions/runs/{numero}" if depot and numero else "",
    }
