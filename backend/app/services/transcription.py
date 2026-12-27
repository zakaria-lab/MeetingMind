"""Transcription audio locale derrière une interface commune (phase 4).

- ``FasterWhisperTranscriber`` : modèle Whisper local (faster-whisper,
  CPU ``int8`` par défaut), réglages issus de la phase 3. Le modèle est chargé
  une seule fois, à la première transcription (import différé : les tests et
  le reste de l'API n'ont pas besoin de faster-whisper).
- ``MockTranscriber`` : segments prédéfinis, pour les tests (aucun modèle,
  aucun réseau).

Aucun audio n'est envoyé à un service externe.
"""

import logging
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional, Sequence

from app.config import resolve_project_path, settings

logger = logging.getLogger(__name__)


class TranscriptionError(Exception):
    """Échec de la transcription (modèle absent, audio illisible, ...)."""


@dataclass(frozen=True)
class TranscribedSegment:
    """Segment horodaté produit par le moteur de transcription."""

    debut: float
    fin: float
    texte: str


class Transcriber(ABC):
    """Interface d'un moteur de transcription."""

    @abstractmethod
    def transcribe(self, audio_path: Path) -> list[TranscribedSegment]:
        """Transcrit un fichier audio en segments horodatés (secondes)."""


class FasterWhisperTranscriber(Transcriber):
    """Transcription locale avec faster-whisper (CTranslate2)."""

    def __init__(
        self,
        model: str,
        device: str = "cpu",
        compute_type: str = "int8",
        threads: int = 8,
        beam_size: int = 5,
        language: str = "fr",
        strict: bool = True,
        local_only: bool = True,
    ) -> None:
        self._model_name = model
        self._device = device
        self._compute_type = compute_type
        self._threads = threads
        self._beam_size = beam_size
        self._language = language
        self._strict = strict
        self._local_only = local_only
        self._model: Optional[Any] = None
        self._lock = threading.Lock()

    def _model_reference(self) -> str:
        """Dossier local s'il existe (relatif à la racine), sinon nom de modèle."""
        path = resolve_project_path(self._model_name)
        return str(path) if path.exists() else self._model_name

    def _load(self) -> Any:
        """Charge le modèle une seule fois (thread-safe)."""
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:  # dépendance absente de l'environnement
                    raise TranscriptionError(
                        "faster-whisper n'est pas installé (pip install -r requirements.txt)."
                    ) from exc
                reference = self._model_reference()
                logger.info(
                    "Chargement du modèle Whisper %s (%s, %s)",
                    reference,
                    self._device,
                    self._compute_type,
                )
                try:
                    self._model = WhisperModel(
                        reference,
                        device=self._device,
                        compute_type=self._compute_type,
                        cpu_threads=self._threads,
                        local_files_only=self._local_only,
                    )
                except Exception as exc:
                    raise TranscriptionError(
                        f"Modèle Whisper introuvable ou illisible ({self._model_name}). "
                        "Vérifiez WHISPER_MODEL (voir docs/whisper-faisabilite.md)."
                    ) from exc
            return self._model

    def transcribe(self, audio_path: Path) -> list[TranscribedSegment]:
        """Transcrit l'audio ; mode strict = réglages anti-hallucination de la phase 3."""
        model = self._load()
        try:
            segments, _info = model.transcribe(
                str(audio_path),
                language=self._language,
                beam_size=self._beam_size,
                vad_filter=True,
                condition_on_previous_text=not self._strict,
                word_timestamps=self._strict,
                hallucination_silence_threshold=2.0 if self._strict else None,
            )
            result = [
                TranscribedSegment(round(s.start, 2), round(s.end, 2), s.text.strip())
                for s in segments  # générateur : la transcription a lieu ici
                if s.text.strip()
            ]
        except Exception as exc:
            raise TranscriptionError(f"Transcription impossible : {exc}") from exc
        return result


class MockTranscriber(Transcriber):
    """Transcripteur factice : renvoie des segments prédéfinis ou lève une erreur."""

    DEFAULT_SEGMENTS: tuple[TranscribedSegment, ...] = (
        TranscribedSegment(0.0, 4.2, "Bonjour à tous, nous validons le budget du projet."),
        TranscribedSegment(4.2, 9.8, "Je vais préparer le planning d'ici vendredi."),
        TranscribedSegment(9.8, 14.0, "La question du fournisseur reste ouverte."),
    )

    def __init__(
        self,
        segments: Optional[Sequence[TranscribedSegment]] = None,
        error: Optional[str] = None,
    ) -> None:
        self.segments = list(segments if segments is not None else self.DEFAULT_SEGMENTS)
        self.error = error
        self.calls: list[Path] = []

    def transcribe(self, audio_path: Path) -> list[TranscribedSegment]:
        """Enregistre l'appel et renvoie les segments prévus."""
        self.calls.append(audio_path)
        if not audio_path.is_file():
            raise TranscriptionError("Fichier audio introuvable.")
        if self.error:
            raise TranscriptionError(self.error)
        return list(self.segments)


@lru_cache(maxsize=1)
def _configured_transcriber() -> Transcriber:
    """Instance unique : le modèle Whisper n'est chargé qu'une fois par processus."""
    if settings.TRANSCRIBER == "mock":
        return MockTranscriber()
    if settings.TRANSCRIBER != "faster_whisper":
        raise ValueError(
            f"TRANSCRIBER inconnu : {settings.TRANSCRIBER!r} (faster_whisper ou mock)."
        )
    return FasterWhisperTranscriber(
        model=settings.WHISPER_MODEL,
        device=settings.WHISPER_DEVICE,
        compute_type=settings.WHISPER_COMPUTE_TYPE,
        threads=settings.WHISPER_THREADS,
        beam_size=settings.WHISPER_BEAM_SIZE,
        language=settings.WHISPER_LANGUAGE,
        strict=settings.WHISPER_STRICT,
        local_only=settings.WHISPER_LOCAL_ONLY,
    )


def get_transcriber() -> Transcriber:
    """Dépendance FastAPI : transcripteur configuré (remplacé par un mock dans les tests)."""
    return _configured_transcriber()
