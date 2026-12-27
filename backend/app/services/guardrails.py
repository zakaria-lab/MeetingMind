"""Module de garde-fous anti-invention vérifiant les citations et responsables."""

import logging
from difflib import SequenceMatcher
from typing import List, Optional, Tuple

from app.metrics import record_guarded_result
from app.schemas import (
    ExtractionResult,
    GuardedDecision,
    GuardedDiscussionPoint,
    GuardedOpenPoint,
    GuardedResult,
    GuardedTask,
)

logger = logging.getLogger(__name__)

# Seuil minimal de similarité textuelle pour accepter une citation approchée
SIMILARITY_THRESHOLD = 0.90


def _normalize_spaces(text: str) -> str:
    """Normalise les espaces et retours à la ligne en espaces simples."""
    return " ".join(text.split()).strip()


def verify_source_presence(source: str, transcript: str) -> Tuple[bool, Optional[str]]:
    """Vérifie si la citation source est présente dans la transcription.

    Effectue d'abord une recherche exacte après normalisation des espaces,
    puis à défaut recherche une similarité >= 0.90 sur les segments de la transcription.

    Args:
        source (str): Citation source à valider.
        transcript (str): Texte intégral de la transcription.

    Returns:
        Tuple[bool, Optional[str]]: (est_valide, motif_si_invalide)
    """
    if not source or not source.strip():
        return False, "Citation source absente ou vide."

    clean_source = _normalize_spaces(source).lower()
    clean_transcript = _normalize_spaces(transcript).lower()

    # 1. Comparaison exacte après normalisation des espaces
    if clean_source in clean_transcript:
        return True, None

    # 2. Recherche par similarité (fenêtrage sur les lignes et paires de lignes)
    lines = [line.strip() for line in transcript.splitlines() if line.strip()]
    candidate_segments: List[str] = []

    for i, line in enumerate(lines):
        norm_line = _normalize_spaces(line).lower()
        candidate_segments.append(norm_line)

        # Retrait du préfixe "Nom : " si présent dans la transcription
        if " : " in line:
            without_speaker = _normalize_spaces(line.split(" : ", 1)[1]).lower()
            candidate_segments.append(without_speaker)

        # Bloc de deux lignes consécutives
        if i + 1 < len(lines):
            norm_two_lines = _normalize_spaces(f"{line} {lines[i+1]}").lower()
            candidate_segments.append(norm_two_lines)

    best_ratio = 0.0
    for segment in candidate_segments:
        ratio = SequenceMatcher(None, clean_source, segment).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            if best_ratio >= SIMILARITY_THRESHOLD:
                return True, None

    return (
        False,
        f"Citation source non retrouvée dans la transcription (similarité maximale: {best_ratio:.2f} < {SIMILARITY_THRESHOLD:.2f}).",
    )


def verify_responsible_presence(
    responsable: Optional[str],
    transcript: str,
    speakers: List[str],
) -> Tuple[Optional[str], bool, Optional[str]]:
    """Vérifie si le responsable mentionné existe dans les locuteurs ou le texte.

    Si le responsable est absent de la transcription et des locuteurs, il est réinitialisé
    à None et marqué comme devant être vérifié.

    Args:
        responsable (Optional[str]): Nom du responsable extrait par le LLM.
        transcript (str): Texte intégral de la transcription.
        speakers (List[str]): Liste des locuteurs détectés.

    Returns:
        Tuple[Optional[str], bool, Optional[str]]: (responsable_corrigé, a_verifier, motif)
    """
    if not responsable or not responsable.strip():
        return None, False, None

    clean_resp = responsable.strip()
    norm_resp = clean_resp.lower()
    norm_transcript = transcript.lower()
    norm_speakers = [s.strip().lower() for s in speakers]

    # Vérification d'appartenance aux locuteurs (exacte ou inclusion)
    is_speaker = any(norm_resp == s or norm_resp in s or s in norm_resp for s in norm_speakers)

    # Vérification d'apparition dans le corps de la transcription
    in_transcript = norm_resp in norm_transcript

    if is_speaker or in_transcript:
        return clean_resp, False, None

    logger.warning("Responsable inventé détecté : '%s' -> réinitialisé à None", clean_resp)
    return (
        None,
        True,
        f"Responsable '{clean_resp}' absent des locuteurs et du texte de la transcription.",
    )


def apply_guardrails(
    result: ExtractionResult,
    transcript: str,
    speakers: List[str],
) -> GuardedResult:
    """Applique les garde-fous anti-invention sur les résultats d'extraction.

    Aucun élément n'est supprimé silencieusement. Les éléments douteux sont marqués
    avec a_verifier = True et accompagnés de leur motif de vérification.

    Args:
        result (ExtractionResult): Résultat brut extrait par le LLM.
        transcript (str): Texte intégral de la transcription de référence.
        speakers (List[str]): Liste des locuteurs de la réunion.

    Returns:
        GuardedResult: Résultat enrichi avec les statuts et motifs de vérification.
    """
    guarded_decisions: List[GuardedDecision] = []
    for dec in result.decisions:
        is_src_valid, src_reason = verify_source_presence(dec.source, transcript)
        a_verifier = not is_src_valid
        guarded_decisions.append(
            GuardedDecision(
                texte=dec.texte,
                source=dec.source,
                a_verifier=a_verifier,
                raison_verification=src_reason if a_verifier else None,
            )
        )

    guarded_tasks: List[GuardedTask] = []
    for task in result.taches:
        is_src_valid, src_reason = verify_source_presence(task.source, transcript)
        resp_val, resp_flag, resp_reason = verify_responsible_presence(
            task.responsable, transcript, speakers
        )

        reasons: List[str] = []
        if not is_src_valid and src_reason:
            reasons.append(src_reason)
        if resp_flag and resp_reason:
            reasons.append(resp_reason)

        a_verifier = bool(reasons)
        guarded_tasks.append(
            GuardedTask(
                description=task.description,
                responsable=resp_val,
                echeance_texte=task.echeance_texte,
                echeance_date=task.echeance_date,
                source=task.source,
                a_verifier=a_verifier,
                raison_verification=" | ".join(reasons) if reasons else None,
            )
        )

    # Contrat v2 : les citations des points discutés et ouverts sont vérifiées
    # de la même façon (élément douteux conservé et marqué, jamais supprimé).
    guarded_points: List[GuardedDiscussionPoint] = []
    for point in result.points_discutes:
        is_src_valid, src_reason = verify_source_presence(point.source, transcript)
        guarded_points.append(
            GuardedDiscussionPoint(
                titre=point.titre,
                synthese=point.synthese,
                source=point.source,
                a_verifier=not is_src_valid,
                raison_verification=None if is_src_valid else src_reason,
            )
        )

    guarded_open: List[GuardedOpenPoint] = []
    for open_point in result.points_ouverts:
        is_src_valid, src_reason = verify_source_presence(open_point.source, transcript)
        guarded_open.append(
            GuardedOpenPoint(
                question=open_point.question,
                source=open_point.source,
                a_verifier=not is_src_valid,
                raison_verification=None if is_src_valid else src_reason,
            )
        )

    guarded = GuardedResult(
        resume=result.resume,
        sujets=result.sujets,
        decisions=guarded_decisions,
        taches=guarded_tasks,
        points_discutes=guarded_points,
        points_ouverts=guarded_open,
    )
    record_guarded_result(guarded)
    return guarded
