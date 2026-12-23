"""Pipeline d'extraction structurée des comptes rendus de réunions par LLM."""

from datetime import date
import json
import logging
from pathlib import Path
import re
from typing import List, Optional

from pydantic import ValidationError

from app.schemas import (
    ExtractedDecision,
    ExtractedDiscussionPoint,
    ExtractedOpenPoint,
    ExtractedTask,
    ExtractionResult,
)
from app.services.llm_client import LLMClient, get_llm_client
from app.services.preprocessing import detect_speakers, split_into_chunks

logger = logging.getLogger(__name__)

PROMPT_TEMPLATE_PATH = (
    Path(__file__).resolve().parent.parent / "prompts" / "extraction_v3.md"
)

# Seuil par défaut pour découper en chunks les transcriptions longues
DEFAULT_MAX_CHUNK_CHARS = 3500


class ExtractionError(Exception):
    """Exception levée en cas d'erreur lors du pipeline d'extraction LLM."""

    pass


def clean_json_response(raw_text: str) -> str:
    """Nettoie la réponse brute d'un LLM en extrayant l'objet JSON valide.

    Retire les balises markdown ```json et le texte parasite environnant.

    Args:
        raw_text (str): Texte brut généré par le modèle.

    Returns:
        str: Chaîne JSON nettoyée.

    Raises:
        ExtractionError: Si aucun objet JSON n'est détecté.
    """
    cleaned = raw_text.strip()

    # Retrait des blocs de code markdown ```json ... ``` ou ``` ... ```
    if "```" in cleaned:
        pattern = r"```(?:json)?\s*([\s\S]*?)\s*```"
        match = re.search(pattern, cleaned, re.IGNORECASE)
        if match:
            cleaned = match.group(1).strip()

    # Extraction depuis la première accolade ouvrante jusqu'à la dernière fermante
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")

    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        cleaned = cleaned[first_brace : last_brace + 1].strip()
    elif not (cleaned.startswith("{") and cleaned.endswith("}")):
        raise ExtractionError("Aucun bloc JSON valide délimité par des accolades n'a été trouvé.")

    return cleaned


def _load_prompt_template(version: str = "v3") -> str:
    """Charge le gabarit du prompt d'extraction depuis le disque selon la version souhaitée."""
    clean_version = version.lower().strip()
    if not clean_version.startswith("v"):
        clean_version = f"v{clean_version}"

    prompt_path = (
        Path(__file__).resolve().parent.parent / "prompts" / f"extraction_{clean_version}.md"
    )
    if not prompt_path.is_file():
        raise ExtractionError(
            f"Fichier de prompt introuvable pour la version '{version}' : {prompt_path}"
        )
    return prompt_path.read_text(encoding="utf-8")


def _extract_single_chunk(
    chunk_text: str,
    speakers: List[str],
    meeting_date: Optional[date],
    llm_client: LLMClient,
    max_retries: int = 2,
    prompt_version: str = "v3",
) -> ExtractionResult:
    """Extrait les éléments structurés d'un bloc de transcription avec jusqu'à 2 relances.

    Args:
        chunk_text (str): Texte du bloc à analyser.
        speakers (List[str]): Locuteurs identifiés.
        meeting_date (Optional[date]): Date de la réunion.
        llm_client (LLMClient): Client LLM.
        max_retries (int): Nombre maximal de relances autorisées (2).
        prompt_version (str): Version du prompt ('v1', 'v2', 'v3'). Défaut 'v3'.

    Returns:
        ExtractionResult: Résultat validé selon le schéma Pydantic.

    Raises:
        ExtractionError: Si la validation échoue après épuisement des tentatives.
    """
    prompt_template = _load_prompt_template(version=prompt_version)

    speakers_str = "\n".join(f"- {s}" for s in speakers) if speakers else "Non spécifiés"
    date_str = meeting_date.isoformat() if meeting_date else "Non spécifiée"

    user_prompt = (
        prompt_template.replace("{speakers_list}", speakers_str)
        .replace("{meeting_date}", date_str)
        .replace("{transcript_text}", chunk_text)
    )

    system_instruction = (
        "Tu es un analyste de réunions expert. Réponds uniquement avec du JSON valide respectant "
        "strictement le schéma demandé, sans texte autour. N'invente rien."
    )

    last_error: Optional[str] = None
    conversation_user = user_prompt

    total_attempts = 1 + max_retries

    for attempt in range(1, total_attempts + 1):
        try:
            logger.info("Appel LLM pour extraction (tentative %d/%d)", attempt, total_attempts)
            raw_response = llm_client.generate(system=system_instruction, user=conversation_user)
            cleaned_json_str = clean_json_response(raw_response)
            result = ExtractionResult.model_validate_json(cleaned_json_str)
            return result
        except (ExtractionError, ValidationError, json.JSONDecodeError) as exc:
            last_error = str(exc)
            logger.warning(
                "Échec de validation lors de la tentative %d/%d : %s",
                attempt,
                total_attempts,
                last_error,
            )
            if attempt < total_attempts:
                conversation_user = (
                    f"Votre réponse précédente a provoqué l'erreur de validation suivante :\n"
                    f"{last_error}\n\n"
                    f"Veuillez corriger impérativement ces erreurs et renvoyer UNIQUEMENT le JSON "
                    f"valide conforme au schéma demandé, sans aucun commentaire ni texte autour."
                )

    raise ExtractionError(
        f"Échec de l'extraction après {total_attempts} tentatives. Dernière erreur : {last_error}"
    )


def _generate_global_summary(
    partial_summaries: List[str], llm_client: LLMClient
) -> str:
    """Synthétise plusieurs résumés partiels en un résumé global en une seconde passe."""
    if not partial_summaries:
        return ""
    if len(partial_summaries) == 1:
        return partial_summaries[0]

    system_instruction = (
        "Tu es un analyste de réunions. Tu rédiges une synthèse globale fluide et concise "
        "à partir des résumés des différentes parties d'une réunion. Réponds uniquement avec le texte du résumé."
    )
    user_prompt = (
        "Voici les résumés partiels des différentes sections de la réunion :\n"
        + "\n".join(f"- {res}" for res in partial_summaries)
        + "\n\nRédige un résumé global et cohérent de l'ensemble de la réunion."
    )

    summary = llm_client.generate(system=system_instruction, user=user_prompt).strip()
    return summary


def extract(
    transcript: str,
    meeting_date: Optional[date] = None,
    llm_client: Optional[LLMClient] = None,
    max_chunk_chars: int = DEFAULT_MAX_CHUNK_CHARS,
    prompt_version: str = "v3",
) -> ExtractionResult:
    """Extrait un compte rendu structuré depuis une transcription de réunion.

    Si la transcription est longue, elle est découpée en blocs avec un chevauchement
    de 2 lignes, extraite par blocs, dédoublonnée, puis synthétisée globalement.

    Args:
        transcript (str): Texte brut ou nettoyé de la transcription.
        meeting_date (Optional[date]): Date de tenue de la réunion.
        llm_client (Optional[LLMClient]): Fournisseur LLM (défaut issu de settings).
        max_chunk_chars (int): Seuil de découpage pour transcription longue.
        prompt_version (str): Version du prompt ('v1' à 'v4'). Défaut 'v3'.
            Seul 'v4' demande les points discutés et les points ouverts.

    Returns:
        ExtractionResult: Objet validé contenant résumé, sujets, décisions et tâches
        (et, avec v4, points discutés et points ouverts).

    Raises:
        ExtractionError: En cas d'erreur non résolue lors de l'extraction.
    """
    if not transcript or not transcript.strip():
        raise ExtractionError("La transcription fournie est vide.")

    client = llm_client or get_llm_client()
    speakers = detect_speakers(transcript)

    chunks = split_into_chunks(transcript, max_chars=max_chunk_chars)

    # Cas standard : un seul bloc
    if len(chunks) <= 1:
        return _extract_single_chunk(
            chunk_text=transcript,
            speakers=speakers,
            meeting_date=meeting_date,
            llm_client=client,
            prompt_version=prompt_version,
        )

    # Cas transcription longue : extraction par blocs, fusion et seconde passe pour le résumé
    logger.info("Transcription longue détectée : découpage en %d blocs", len(chunks))
    partial_results: List[ExtractionResult] = []

    for idx, chunk in enumerate(chunks, 1):
        logger.info("Traitement du bloc %d/%d", idx, len(chunks))
        chunk_result = _extract_single_chunk(
            chunk_text=chunk,
            speakers=speakers,
            meeting_date=meeting_date,
            llm_client=client,
            prompt_version=prompt_version,
        )
        partial_results.append(chunk_result)

    # Fusion des sujets avec dédoublonnage tout en préservant l'ordre
    all_subjects: List[str] = []
    seen_subjects = set()
    for res in partial_results:
        for subj in res.sujets:
            norm_subj = subj.strip().lower()
            if norm_subj not in seen_subjects:
                seen_subjects.add(norm_subj)
                all_subjects.append(subj.strip())

    # Fusion des décisions avec dédoublonnage (comparaison sur le texte ou la source)
    all_decisions: List[ExtractedDecision] = []
    seen_decision_keys = set()
    for res in partial_results:
        for dec in res.decisions:
            key = (dec.texte.strip().lower(), dec.source.strip().lower())
            if key not in seen_decision_keys:
                seen_decision_keys.add(key)
                all_decisions.append(dec)

    # Fusion des tâches avec dédoublonnage
    all_tasks: List[ExtractedTask] = []
    seen_task_keys = set()
    for res in partial_results:
        for task in res.taches:
            key = (
                task.description.strip().lower(),
                task.source.strip().lower(),
            )
            if key not in seen_task_keys:
                seen_task_keys.add(key)
                all_tasks.append(task)

    # Contrat v2 : fusion des points discutés et ouverts, dédoublonnés de la même façon.
    all_points: List[ExtractedDiscussionPoint] = []
    seen_point_keys = set()
    for res in partial_results:
        for point in res.points_discutes:
            key = (point.titre.strip().lower(), point.source.strip().lower())
            if key not in seen_point_keys:
                seen_point_keys.add(key)
                all_points.append(point)

    all_open: List[ExtractedOpenPoint] = []
    seen_open_keys = set()
    for res in partial_results:
        for open_point in res.points_ouverts:
            key = (open_point.question.strip().lower(), open_point.source.strip().lower())
            if key not in seen_open_keys:
                seen_open_keys.add(key)
                all_open.append(open_point)

    # Seconde passe : génération du résumé global
    partial_summaries = [res.resume for res in partial_results if res.resume]
    global_summary = _generate_global_summary(partial_summaries, llm_client=client)

    return ExtractionResult(
        resume=global_summary,
        sujets=all_subjects,
        decisions=all_decisions,
        taches=all_tasks,
        points_discutes=all_points,
        points_ouverts=all_open,
    )
