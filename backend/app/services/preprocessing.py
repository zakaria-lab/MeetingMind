"""Services de prétraitement, validation et découpage des transcriptions de réunion."""

import logging
from pathlib import Path
import re
from typing import List

logger = logging.getLogger(__name__)

# Taille maximale d'un fichier à l'import (1 Mo)
MAX_FILE_SIZE_BYTES = 1024 * 1024

# Expression régulière pour détecter les locuteurs au format 'Nom : texte'
SPEAKER_PATTERN = re.compile(r"^([^:\n\r]+?)\s*:\s*(.+)$")


class TranscriptValidationError(ValueError):
    """Exception levée lorsqu'une transcription ne respecte pas les critères d'importation."""

    pass


def clean_transcript(text: str) -> str:
    """Normalise les sauts de ligne et les espaces sans modifier aucun mot du texte.

    Les citations exactes de la transcription restent ainsi intégralement retrouvables.

    Args:
        text (str): Texte brut de la transcription.

    Returns:
        str: Texte normalisé sans lignes vides multiples ni espaces superflus de fin de ligne.
    """
    if not text:
        return ""

    # Normalisation des sauts de ligne Windows/Mac vers standard Unix
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    # Nettoyage des espaces de bordure ligne par ligne
    raw_lines = [line.strip() for line in normalized.split("\n")]

    # Suppression des lignes vides consécutives multiples
    compacted_lines: List[str] = []
    previous_was_empty = False

    for line in raw_lines:
        if not line:
            if not previous_was_empty and compacted_lines:
                compacted_lines.append("")
                previous_was_empty = True
        else:
            compacted_lines.append(line)
            previous_was_empty = False

    cleaned = "\n".join(compacted_lines).strip()
    return cleaned


def detect_speakers(text: str) -> List[str]:
    """Détecte la liste ordonnée et unique des locuteurs selon le motif 'Nom : texte'.

    Args:
        text (str): Texte de la transcription.

    Returns:
        List[str]: Liste des noms de locuteurs uniques dans leur ordre de première apparition.
    """
    if not text:
        return []

    speakers: List[str] = []
    seen = set()

    for line in text.splitlines():
        line_clean = line.strip()
        match = SPEAKER_PATTERN.match(line_clean)
        if match:
            speaker_name = match.group(1).strip()
            if speaker_name and speaker_name not in seen:
                seen.add(speaker_name)
                speakers.append(speaker_name)

    return speakers


def split_into_chunks(text: str, max_chars: int) -> List[str]:
    """Découpe la transcription par lignes entières avec un chevauchement de 2 lignes.

    Ne coupe jamais au milieu d'une réplique.

    Args:
        text (str): Texte complet de la transcription.
        max_chars (int): Nombre maximal de caractères par bloc.

    Returns:
        List[str]: Liste ordonnée des blocs de texte.

    Raises:
        ValueError: Si max_chars est inférieur ou égal à zéro.
    """
    if max_chars <= 0:
        raise ValueError("max_chars doit être strictement supérieur à zéro.")

    if not text.strip():
        return []

    lines = text.splitlines()

    # Si le texte entier tient dans max_chars ou contient 2 lignes ou moins
    if len(lines) <= 2 or len(text) <= max_chars:
        return [text]

    chunks: List[str] = []
    start_index = 0
    overlap_line_count = 2

    while start_index < len(lines):
        current_chunk_lines: List[str] = []
        current_char_count = 0
        idx = start_index

        while idx < len(lines):
            line = lines[idx]
            additional_chars = len(line) + (1 if current_chunk_lines else 0)

            # Si l'ajout de cette ligne dépasse max_chars et qu'on a déjà au moins une ligne
            if current_chunk_lines and (current_char_count + additional_chars > max_chars):
                break

            current_chunk_lines.append(line)
            current_char_count += additional_chars
            idx += 1

        chunks.append("\n".join(current_chunk_lines))

        # Si toutes les lignes ont été consommées
        if idx >= len(lines):
            break

        # Calcul de la position de départ suivante avec un chevauchement de 2 lignes
        next_start = idx - overlap_line_count
        # Progression garantie d'au moins une ligne pour éviter toute boucle infinie
        if next_start <= start_index:
            next_start = start_index + 1

        start_index = next_start

    return chunks


def validate_transcript_import(filename: str, content: bytes) -> str:
    """Valide les critères stricts d'importation d'une transcription.

    Critères exigés :
    - Fichier avec extension .txt uniquement
    - Encodage UTF-8 valide
    - Taille maximale de 1 Mo
    - Fichier et contenu non vides

    Args:
        filename (str): Nom du fichier soumis.
        content (bytes): Contenu brut en octets.

    Returns:
        str: Contenu textuel décodé de la transcription.

    Raises:
        TranscriptValidationError: En cas de non-respect de l'un des critères.
    """
    path = Path(filename)
    if path.suffix.lower() != ".txt":
        raise TranscriptValidationError(
            f"Extension de fichier non autorisée : '{path.suffix}'. Seuls les fichiers .txt sont acceptés."
        )

    if len(content) == 0:
        raise TranscriptValidationError("Le fichier importé est vide (0 octet).")

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise TranscriptValidationError(
            f"Le fichier dépasse la taille maximale autorisée de 1 Mo ({len(content)} octets reçus)."
        )

    try:
        decoded_text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise TranscriptValidationError(
            f"Le fichier n'est pas encodé en UTF-8 valide : {exc}"
        ) from exc

    if not decoded_text.strip():
        raise TranscriptValidationError("Le fichier ne contient aucun texte valide.")

    return decoded_text
