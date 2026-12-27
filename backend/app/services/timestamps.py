"""Reconstruction du texte à partir des segments et horodatage des citations.

Les horodatages sont calculés par le code, jamais par le LLM : chaque
citation ``source`` est retrouvée dans le texte reconstruit, et le début du
segment où elle commence donne l'instant (en secondes).

Le texte envoyé au pipeline est au format habituel « Nom : texte », une
réplique par ligne : les segments consécutifs d'un même locuteur sont réunis
sur une ligne.
"""

import logging
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable, Optional, Protocol, Sequence

logger = logging.getLogger(__name__)

# Recherche approchée : bloc commun d'au moins 60 % de la citation (et 15 caractères).
MIN_FUZZY_RATIO = 0.6
MIN_FUZZY_CHARS = 15


class SegmentLike(Protocol):
    """Ce dont la reconstruction a besoin d'un segment (modèle ou objet de test)."""

    debut: float
    locuteur: str
    texte: str


@dataclass(frozen=True)
class Span:
    """Plage de caractères du texte reconstruit couverte par un segment."""

    start: int
    end: int
    debut: float


@dataclass(frozen=True)
class TimedTranscript:
    """Texte « Nom : texte » reconstruit et correspondance caractères -> instants."""

    text: str
    spans: tuple[Span, ...]

    def locate(self, source: Optional[str]) -> Optional[float]:
        """Début (s) du segment où commence la citation ; None si introuvable."""
        if not source or not source.strip() or not self.spans:
            return None
        position = _find_position(" ".join(source.split()), self.text)
        if position is None:
            return None
        for span in self.spans:
            if position < span.end:
                return span.debut
        return self.spans[-1].debut


def _normalize(text: str) -> str:
    """Espaces multiples réduits à un seul (comme les garde-fous)."""
    return " ".join(text.split())


def build_timed_transcript(segments: Iterable[SegmentLike]) -> TimedTranscript:
    """Reconstruit le texte « Nom : texte » et la position de chaque segment."""
    lines: list[str] = []
    spans: list[Span] = []
    offset = 0
    current_speaker: Optional[str] = None
    for segment in segments:
        texte = _normalize(segment.texte)
        if not texte:
            continue
        speaker = _normalize(segment.locuteur)
        if speaker == current_speaker and lines:
            lines[-1] += " "
            offset += 1
            lines[-1] += texte
        else:
            if lines:
                offset += 1  # saut de ligne
            prefix = f"{speaker} : "
            lines.append(prefix + texte)
            offset += len(prefix)
            current_speaker = speaker
        spans.append(Span(offset, offset + len(texte), float(segment.debut)))
        offset += len(texte)
    return TimedTranscript("\n".join(lines), tuple(spans))


def _find_position(source: str, text: str) -> Optional[int]:
    """Position de la citation : exacte, puis sans casse, puis approchée."""
    position = text.find(source)
    if position != -1:
        return position
    position = text.lower().find(source.lower())
    if position != -1:
        return position
    matcher = SequenceMatcher(None, text, source, autojunk=False)
    match = matcher.find_longest_match(0, len(text), 0, len(source))
    if match.size >= max(MIN_FUZZY_CHARS, MIN_FUZZY_RATIO * len(source)):
        # Début présumé de la citation dans le texte = début du bloc commun
        # moins sa position dans la citation.
        return max(0, match.a - match.b)
    logger.info("Citation non localisée dans les segments : horodatage absent.")
    return None


def locate_all(
    transcript: TimedTranscript, sources: Sequence[Optional[str]]
) -> list[Optional[float]]:
    """Horodatage de plusieurs citations (même ordre)."""
    return [transcript.locate(source) for source in sources]
