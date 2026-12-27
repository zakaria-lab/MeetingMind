"""Enregistrement d'une réunion complète : morceaux audio, transcription, relecture, analyse.

Cycle de vie (``Recording.statut``) :
``enregistrement`` -> ``en_attente`` -> ``transcription`` -> ``relecture``
-> ``analyse`` -> ``termine`` ; ``erreur`` en cas d'échec de la transcription.
Un échec de l'analyse ramène à ``relecture`` (message conservé) pour pouvoir
relancer sans perdre la relecture.

Confidentialité : l'audio reste sur la machine (dossier ``RECORDINGS_DIR``),
il est transcrit localement et supprimé dès la fin de la transcription
(sauf ``RECORDING_KEEP_AUDIO=true``). Seul le texte relu part vers le LLM.
"""

import logging
import re
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.config import resolve_project_path, settings
from app.metrics import DUREE_TRANSCRIPTION, TRANSCRIPTIONS
from app.models import Recording, TranscriptSegment
from app.schemas import RecordingCreate, SegmentUpdate
from app.services import meeting_service
from app.services.llm_client import LLMClient
from app.services.timestamps import build_timed_transcript
from app.services.transcription import Transcriber, TranscriptionError

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], Session]

# Formats produits par MediaRecorder (Chrome, Firefox : WebM/Ogg ; Safari : MP4),
# plus WAV et MP3 pour un fichier existant. Extension du fichier assemblé.
ALLOWED_MIME_TYPES: dict[str, str] = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
}
MAX_CHUNK_INDEX = 100_000
DEFAULT_SPEAKER = "Intervenant 1"
GENERIC_SPEAKER = re.compile(r"^Intervenant \d+$")
MAX_ERROR_LENGTH = 500


class RecordingInputError(ValueError):
    """Donnée envoyée invalide (format, taille, contenu) : 400."""


class RecordingStateError(Exception):
    """Action impossible dans l'état actuel de l'enregistrement : 409."""


def base_mime_type(value: Optional[str]) -> str:
    """Type MIME sans paramètres (« audio/webm;codecs=opus » -> « audio/webm »)."""
    return (value or "").split(";", 1)[0].strip().lower()


def _looks_like(mime: str, data: bytes) -> bool:
    """Contrôle de la signature du premier morceau (les suivants n'ont pas d'en-tête)."""
    if mime == "audio/webm":
        return data.startswith(b"\x1a\x45\xdf\xa3")  # EBML
    if mime == "audio/ogg":
        return data.startswith(b"OggS")
    if mime in ("audio/wav", "audio/x-wav"):
        return data.startswith(b"RIFF") and data[8:12] == b"WAVE"
    if mime == "audio/mp4":
        return data[4:8] == b"ftyp"
    if mime == "audio/mpeg":
        return data.startswith(b"ID3") or (
            len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0
        )
    return False


@dataclass(frozen=True)
class RecordingStorage:
    """Emplacement des fichiers audio (un dossier par enregistrement)."""

    root: Path
    keep_audio: bool = False

    def folder(self, recording_id: int) -> Path:
        return self.root / str(recording_id)

    def chunk_path(self, recording_id: int, index: int) -> Path:
        return self.folder(recording_id) / f"{index:06d}.part"

    def chunk_indices(self, recording_id: int) -> list[int]:
        folder = self.folder(recording_id)
        if not folder.is_dir():
            return []
        return sorted(int(p.stem) for p in folder.glob("*.part") if p.stem.isdigit())

    def chunks_size(self, recording_id: int) -> int:
        folder = self.folder(recording_id)
        return sum(p.stat().st_size for p in folder.glob("*.part")) if folder.is_dir() else 0

    def audio_path(self, recording: Recording) -> Path:
        extension = ALLOWED_MIME_TYPES.get(recording.mime_type, "bin")
        return self.folder(recording.id) / f"audio.{extension}"

    def has_audio(self, recording: Recording) -> bool:
        return self.audio_path(recording).is_file() or bool(self.chunk_indices(recording.id))

    def delete(self, recording_id: int) -> None:
        shutil.rmtree(self.folder(recording_id), ignore_errors=True)


def get_recording_storage() -> RecordingStorage:
    """Dépendance FastAPI : stockage configuré (remplacé par un dossier temporaire en test)."""
    return RecordingStorage(
        resolve_project_path(settings.RECORDINGS_DIR), settings.RECORDING_KEEP_AUDIO
    )


# --------------------------------------------------------------------------
# Lecture et création
# --------------------------------------------------------------------------


def create_recording(
    db: Session, data: RecordingCreate, owner_id: Optional[uuid.UUID]
) -> Recording:
    """Ouvre une session d'enregistrement (consentement déjà vérifié par le schéma)."""
    mime = base_mime_type(data.mime_type)
    if mime not in ALLOWED_MIME_TYPES:
        raise RecordingInputError(
            f"Format audio non pris en charge : {data.mime_type}. "
            f"Formats acceptés : {', '.join(sorted(ALLOWED_MIME_TYPES))}."
        )
    recording = Recording(
        owner_id=owner_id,
        titre=data.titre,
        date_reunion=data.date_reunion,
        consentement=data.consentement,
        mime_type=mime,
        statut="enregistrement",
    )
    db.add(recording)
    db.commit()
    db.refresh(recording)
    return recording


def get_recording(
    db: Session, recording_id: int, owner_id: Optional[uuid.UUID]
) -> Optional[Recording]:
    """Enregistrement du propriétaire (None si absent ou appartenant à un autre)."""
    query = db.query(Recording).filter(Recording.id == recording_id)
    if owner_id is not None:
        query = query.filter(Recording.owner_id == owner_id)
    return query.first()


def list_recordings(db: Session, owner_id: Optional[uuid.UUID]) -> list[Recording]:
    """Enregistrements du propriétaire, du plus récent au plus ancien."""
    query = db.query(Recording)
    if owner_id is not None:
        query = query.filter(Recording.owner_id == owner_id)
    return query.order_by(Recording.created_at.desc(), Recording.id.desc()).all()


def _require_status(recording: Recording, *allowed: str) -> None:
    if recording.statut not in allowed:
        raise RecordingStateError(
            f"Action impossible : l'enregistrement est au statut « {recording.statut} »."
        )


# --------------------------------------------------------------------------
# Réception des morceaux
# --------------------------------------------------------------------------


def save_chunk(
    db: Session,
    storage: RecordingStorage,
    recording: Recording,
    index: int,
    data: bytes,
    content_type: Optional[str],
) -> Recording:
    """Enregistre un morceau (idempotent : renvoyer le même index le remplace)."""
    _require_status(recording, "enregistrement")
    if not 0 <= index <= MAX_CHUNK_INDEX:
        raise RecordingInputError("Index de morceau invalide.")
    if not data:
        raise RecordingInputError("Morceau audio vide.")
    if len(data) > settings.RECORDING_MAX_CHUNK_BYTES:
        raise RecordingInputError(
            f"Morceau trop volumineux (maximum {settings.RECORDING_MAX_CHUNK_BYTES // (1024 * 1024)} Mo)."
        )
    sent_type = base_mime_type(content_type)
    if sent_type and sent_type not in (recording.mime_type, "application/octet-stream"):
        raise RecordingInputError(
            f"Type du morceau ({sent_type}) différent de celui de l'enregistrement ({recording.mime_type})."
        )
    if index == 0 and not _looks_like(recording.mime_type, data):
        raise RecordingInputError(
            f"Le contenu ne correspond pas à un fichier {recording.mime_type}."
        )

    path = storage.chunk_path(recording.id, index)
    previous = path.stat().st_size if path.is_file() else 0
    total = storage.chunks_size(recording.id) - previous + len(data)
    if total > settings.RECORDING_MAX_TOTAL_BYTES:
        raise RecordingInputError(
            f"Enregistrement trop volumineux (maximum {settings.RECORDING_MAX_TOTAL_BYTES // (1024 * 1024)} Mo)."
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)  # écriture atomique : un morceau n'est jamais à moitié écrit

    recording.nb_morceaux = len(storage.chunk_indices(recording.id))
    recording.taille_octets = total
    db.commit()
    db.refresh(recording)
    return recording


def finish_recording(
    db: Session, storage: RecordingStorage, recording: Recording, duree_secondes: Optional[float]
) -> Recording:
    """Clôt la réception : tous les morceaux 0..n-1 doivent être présents."""
    _require_status(recording, "enregistrement")
    indices = storage.chunk_indices(recording.id)
    if not indices:
        raise RecordingInputError("Aucun morceau audio reçu.")
    missing = sorted(set(range(indices[-1] + 1)) - set(indices))
    if missing:
        raise RecordingInputError(
            f"Morceaux manquants : {', '.join(map(str, missing[:20]))}. Renvoyez-les avant de terminer."
        )
    recording.duree_secondes = duree_secondes
    recording.statut = "en_attente"
    recording.message_erreur = None
    db.commit()
    db.refresh(recording)
    return recording


def prepare_retry(db: Session, storage: RecordingStorage, recording: Recording) -> Recording:
    """Remet en file une transcription échouée ou interrompue (audio encore présent)."""
    _require_status(recording, "erreur", "en_attente", "transcription")
    if recording.segments:
        raise RecordingStateError("La transcription existe déjà : passez à la relecture.")
    if not storage.has_audio(recording):
        raise RecordingStateError(
            "L'audio n'est plus disponible : impossible de relancer la transcription."
        )
    recording.statut = "en_attente"
    recording.message_erreur = None
    db.commit()
    db.refresh(recording)
    return recording


# --------------------------------------------------------------------------
# Transcription (travail de fond)
# --------------------------------------------------------------------------


def _assemble_audio(storage: RecordingStorage, recording: Recording) -> Path:
    """Concatène les morceaux dans l'ordre (les morceaux de MediaRecorder se suivent)."""
    target = storage.audio_path(recording)
    indices = storage.chunk_indices(recording.id)
    if not indices:
        if target.is_file():
            return target  # déjà assemblé (reprise)
        raise TranscriptionError("Aucun morceau audio à transcrire.")
    with target.open("wb") as output:
        for index in indices:
            output.write(storage.chunk_path(recording.id, index).read_bytes())
    for index in indices:
        storage.chunk_path(recording.id, index).unlink()
    return target


def _short(message: str) -> str:
    return message if len(message) <= MAX_ERROR_LENGTH else message[: MAX_ERROR_LENGTH - 1] + "…"


def run_transcription(
    session_factory: SessionFactory,
    storage: RecordingStorage,
    recording_id: int,
    transcriber: Transcriber,
) -> None:
    """Transcrit l'audio, crée les segments, supprime l'audio, passe en relecture."""
    db = session_factory()
    try:
        recording = db.get(Recording, recording_id)
        if recording is None or recording.statut != "en_attente":
            return
        recording.statut = "transcription"
        db.commit()
        try:
            audio = _assemble_audio(storage, recording)
            debut = time.perf_counter()
            segments = transcriber.transcribe(audio)
            DUREE_TRANSCRIPTION.observe(time.perf_counter() - debut)
            if not segments:
                raise TranscriptionError("Aucune parole détectée dans l'enregistrement.")
        except Exception as exc:  # toute erreur est enregistrée, l'audio est conservé pour relancer
            logger.warning(
                "Échec de la transcription de l'enregistrement %s : %s", recording_id, exc
            )
            recording.statut = "erreur"
            recording.message_erreur = _short(str(exc) or exc.__class__.__name__)
            db.commit()
            TRANSCRIPTIONS.labels(resultat="erreur").inc()
            return

        for ordre, segment in enumerate(segments):
            db.add(
                TranscriptSegment(
                    recording_id=recording.id,
                    ordre=ordre,
                    debut=segment.debut,
                    fin=segment.fin,
                    locuteur=DEFAULT_SPEAKER,
                    texte=segment.texte,
                )
            )
        if recording.duree_secondes is None:
            recording.duree_secondes = segments[-1].fin
        if not storage.keep_audio:
            storage.delete(recording.id)
            recording.audio_supprime = True
        recording.statut = "relecture"
        recording.message_erreur = None
        db.commit()
        TRANSCRIPTIONS.labels(resultat="succes").inc()
        logger.info("Enregistrement %s transcrit : %d segments", recording_id, len(segments))
    finally:
        db.close()


# --------------------------------------------------------------------------
# Relecture
# --------------------------------------------------------------------------


def get_segment(recording: Recording, segment_id: int) -> Optional[TranscriptSegment]:
    """Segment de cet enregistrement (None sinon)."""
    return next((s for s in recording.segments if s.id == segment_id), None)


def update_segment(
    db: Session, recording: Recording, segment: TranscriptSegment, data: SegmentUpdate
) -> TranscriptSegment:
    """Corrige le texte ou le locuteur d'un segment (relecture uniquement)."""
    _require_status(recording, "relecture")
    if data.texte is not None:
        segment.texte = data.texte
    if data.locuteur is not None:
        segment.locuteur = data.locuteur
    db.commit()
    db.refresh(segment)
    return segment


def rename_speaker(db: Session, recording: Recording, ancien: str, nouveau: str) -> int:
    """Renomme un intervenant dans tous les segments ; renvoie le nombre de segments modifiés."""
    _require_status(recording, "relecture")
    count = 0
    for segment in recording.segments:
        if segment.locuteur == ancien:
            segment.locuteur = nouveau
            count += 1
    if count == 0:
        raise RecordingInputError(f"Aucun segment attribué à « {ancien} ».")
    db.commit()
    return count


def generic_speakers(recording: Recording) -> list[str]:
    """Intervenants encore nommés « Intervenant N » (relecture incomplète)."""
    return sorted({s.locuteur for s in recording.segments if GENERIC_SPEAKER.match(s.locuteur)})


# --------------------------------------------------------------------------
# Analyse (travail de fond)
# --------------------------------------------------------------------------


def start_analysis(db: Session, recording: Recording) -> Recording:
    """Vérifie que la relecture est complète puis met l'analyse en file.

    Sans nom de locuteur, « je vais faire X » n'a pas de responsable : tous les
    « Intervenant N » doivent avoir été renommés.
    """
    _require_status(recording, "relecture")
    if not recording.segments:
        raise RecordingStateError("Aucun segment à analyser.")
    remaining = generic_speakers(recording)
    if remaining:
        raise RecordingStateError(
            "Relecture incomplète : renommez d'abord "
            + ", ".join(f"« {name} »" for name in remaining)
            + " (sans nom, une tâche n'a pas de responsable)."
        )
    recording.statut = "analyse"
    recording.message_erreur = None
    db.commit()
    db.refresh(recording)
    return recording


def run_analysis(session_factory: SessionFactory, recording_id: int, llm_client: LLMClient) -> None:
    """Reconstruit « Nom : texte », lance le pipeline existant et lie la réunion créée."""
    db = session_factory()
    try:
        recording = db.get(Recording, recording_id)
        if recording is None or recording.statut != "analyse":
            return
        timed = build_timed_transcript(recording.segments)
        try:
            meeting = meeting_service.create_meeting_from_transcript(
                db,
                transcript=timed.text,
                titre=recording.titre,
                date_reunion=recording.date_reunion,
                llm_client=llm_client,
                owner_id=recording.owner_id,
                origine="enregistrement",
                timed=timed,
            )
        except Exception as exc:  # retour en relecture pour pouvoir relancer
            db.rollback()
            logger.warning("Échec de l'analyse de l'enregistrement %s : %s", recording_id, exc)
            recording = db.get(Recording, recording_id)
            recording.statut = "relecture"
            recording.message_erreur = _short(f"Analyse impossible : {exc}")
            db.commit()
            return
        recording.meeting_id = meeting.id
        recording.statut = "termine"
        db.commit()
        logger.info("Enregistrement %s analysé : réunion %s", recording_id, meeting.id)
    finally:
        db.close()


def delete_recording(db: Session, storage: RecordingStorage, recording: Recording) -> None:
    """Supprime l'enregistrement, ses segments et son audio (la réunion créée est conservée)."""
    storage.delete(recording.id)
    db.delete(recording)
    db.commit()
