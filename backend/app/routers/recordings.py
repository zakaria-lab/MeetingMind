"""Routes de l'enregistrement de réunion complet (phase 4).

Parcours : créer (consentement) -> envoyer les morceaux -> terminer
(transcription en tâche de fond) -> suivre l'état -> relire (segments,
intervenants) -> analyser (tâche de fond) -> réunion créée au statut
« brouillon », validée ensuite comme une réunion importée.
"""

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.auth import get_current_owner_id
from app.config import settings
from app.db import get_db, get_session_factory
from app.models import Recording
from app.schemas import (
    ChunkList,
    RecordingAnalyze,
    RecordingCreate,
    RecordingFinish,
    RecordingRead,
    SegmentRead,
    SegmentUpdate,
    SpeakerRename,
    SpeakerRenameResult,
)
from app.services import recording_service as service
from app.services.jobs import JobRunner, get_job_runner
from app.services.llm_client import LLMClient, get_llm_client
from app.services.recording_service import (
    RecordingInputError,
    RecordingStateError,
    RecordingStorage,
    SessionFactory,
    get_recording_storage,
)
from app.services.transcription import Transcriber, get_transcriber

router = APIRouter(prefix="/recordings", tags=["recordings"])


def _job_key(recording_id: int) -> str:
    return f"recording:{recording_id}"


def _get_or_404(db: Session, recording_id: int, owner_id: Optional[uuid.UUID]) -> Recording:
    recording = service.get_recording(db, recording_id, owner_id)
    if recording is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail=f"Enregistrement #{recording_id} introuvable."
        )
    return recording


def _http_error(exc: Exception) -> HTTPException:
    """Traduit les erreurs du service : entrée invalide 400, état incompatible 409."""
    code = (
        status.HTTP_409_CONFLICT
        if isinstance(exc, RecordingStateError)
        else status.HTTP_400_BAD_REQUEST
    )
    return HTTPException(code, detail=str(exc))


@router.post(
    "",
    response_model=RecordingRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ouvrir un enregistrement",
)
def create_recording(
    data: RecordingCreate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Recording:
    """Le consentement (« tous les participants ont été informés ») est obligatoire (422 sinon)."""
    try:
        return service.create_recording(db, data, owner_id)
    except RecordingInputError as exc:
        raise _http_error(exc) from exc


@router.get("", response_model=List[RecordingRead], summary="Lister les enregistrements")
def list_recordings(
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> list[Recording]:
    return service.list_recordings(db, owner_id)


@router.get("/{recording_id}", response_model=RecordingRead, summary="État d'un enregistrement")
def get_recording(
    recording_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Recording:
    return _get_or_404(db, recording_id, owner_id)


async def _read_body_limited(request: Request, limit: int) -> bytes:
    """Lit le corps sans dépasser la limite (refus dès le dépassement)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"Morceau trop volumineux (maximum {limit // (1024 * 1024)} Mo).",
        )
    received = bytearray()
    async for part in request.stream():
        received.extend(part)
        if len(received) > limit:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                detail=f"Morceau trop volumineux (maximum {limit // (1024 * 1024)} Mo).",
            )
    return bytes(received)


@router.put(
    "/{recording_id}/chunks/{index}",
    response_model=RecordingRead,
    summary="Envoyer un morceau audio",
)
async def upload_chunk(
    recording_id: int,
    index: int,
    request: Request,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    storage: RecordingStorage = Depends(get_recording_storage),
) -> Recording:
    """Corps brut du morceau (Content-Type audio/…). Renvoyer un index le remplace (reprise)."""
    recording = _get_or_404(db, recording_id, owner_id)
    data = await _read_body_limited(request, settings.RECORDING_MAX_CHUNK_BYTES)
    try:
        return service.save_chunk(
            db, storage, recording, index, data, request.headers.get("content-type")
        )
    except (RecordingInputError, RecordingStateError) as exc:
        raise _http_error(exc) from exc


@router.get("/{recording_id}/chunks", response_model=ChunkList, summary="Morceaux déjà reçus")
def list_chunks(
    recording_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    storage: RecordingStorage = Depends(get_recording_storage),
) -> ChunkList:
    """Permet au navigateur de ne renvoyer que les morceaux manquants après une coupure."""
    recording = _get_or_404(db, recording_id, owner_id)
    return ChunkList(indices=storage.chunk_indices(recording.id))


def _submit_transcription(
    runner: JobRunner,
    session_factory: SessionFactory,
    storage: RecordingStorage,
    recording_id: int,
    transcriber: Transcriber,
) -> None:
    submitted = runner.submit(
        _job_key(recording_id),
        lambda: service.run_transcription(session_factory, storage, recording_id, transcriber),
    )
    if not submitted:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Un traitement est déjà en cours pour cet enregistrement.",
        )


@router.post(
    "/{recording_id}/finish",
    response_model=RecordingRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Terminer l'enregistrement et lancer la transcription",
)
def finish_recording(
    recording_id: int,
    data: RecordingFinish,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    storage: RecordingStorage = Depends(get_recording_storage),
    runner: JobRunner = Depends(get_job_runner),
    session_factory: SessionFactory = Depends(get_session_factory),
    transcriber: Transcriber = Depends(get_transcriber),
) -> Recording:
    """202 : la transcription tourne en arrière-plan ; suivre avec ``GET /recordings/{id}``."""
    recording = _get_or_404(db, recording_id, owner_id)
    try:
        service.finish_recording(db, storage, recording, data.duree_secondes)
    except (RecordingInputError, RecordingStateError) as exc:
        raise _http_error(exc) from exc
    _submit_transcription(runner, session_factory, storage, recording.id, transcriber)
    db.refresh(recording)
    return recording


@router.post(
    "/{recording_id}/retry",
    response_model=RecordingRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Relancer une transcription échouée ou interrompue",
)
def retry_transcription(
    recording_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    storage: RecordingStorage = Depends(get_recording_storage),
    runner: JobRunner = Depends(get_job_runner),
    session_factory: SessionFactory = Depends(get_session_factory),
    transcriber: Transcriber = Depends(get_transcriber),
) -> Recording:
    recording = _get_or_404(db, recording_id, owner_id)
    if runner.is_running(_job_key(recording.id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Un traitement est déjà en cours pour cet enregistrement.",
        )
    try:
        service.prepare_retry(db, storage, recording)
    except RecordingStateError as exc:
        raise _http_error(exc) from exc
    _submit_transcription(runner, session_factory, storage, recording.id, transcriber)
    db.refresh(recording)
    return recording


@router.get(
    "/{recording_id}/segments",
    response_model=List[SegmentRead],
    summary="Segments de la transcription",
)
def list_segments(
    recording_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> list:
    return list(_get_or_404(db, recording_id, owner_id).segments)


@router.patch(
    "/{recording_id}/segments/{segment_id}",
    response_model=SegmentRead,
    summary="Corriger un segment (texte, locuteur)",
)
def patch_segment(
    recording_id: int,
    segment_id: int,
    data: SegmentUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
):
    recording = _get_or_404(db, recording_id, owner_id)
    segment = service.get_segment(recording, segment_id)
    if segment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Segment #{segment_id} introuvable.")
    try:
        return service.update_segment(db, recording, segment, data)
    except RecordingStateError as exc:
        raise _http_error(exc) from exc


@router.post(
    "/{recording_id}/speakers/rename",
    response_model=SpeakerRenameResult,
    summary="Renommer un intervenant dans toute la transcription",
)
def rename_speaker(
    recording_id: int,
    data: SpeakerRename,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> SpeakerRenameResult:
    recording = _get_or_404(db, recording_id, owner_id)
    try:
        count = service.rename_speaker(db, recording, data.ancien, data.nouveau)
    except (RecordingInputError, RecordingStateError) as exc:
        raise _http_error(exc) from exc
    return SpeakerRenameResult(segments_modifies=count)


@router.post(
    "/{recording_id}/analyze",
    response_model=RecordingRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Lancer l'analyse (compte rendu structuré)",
)
def analyze_recording(
    recording_id: int,
    data: RecordingAnalyze,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    runner: JobRunner = Depends(get_job_runner),
    session_factory: SessionFactory = Depends(get_session_factory),
    llm_client: LLMClient = Depends(get_llm_client),
) -> Recording:
    """Exige la confirmation de la relecture et des intervenants nommés (409 sinon)."""
    recording = _get_or_404(db, recording_id, owner_id)
    if runner.is_running(_job_key(recording.id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="Un traitement est déjà en cours pour cet enregistrement.",
        )
    try:
        service.start_analysis(db, recording)
    except RecordingStateError as exc:
        raise _http_error(exc) from exc
    runner.submit(
        _job_key(recording.id),
        lambda: service.run_analysis(session_factory, recording.id, llm_client),
    )
    db.refresh(recording)
    return recording


@router.delete(
    "/{recording_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Supprimer un enregistrement"
)
def delete_recording(
    recording_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    storage: RecordingStorage = Depends(get_recording_storage),
    runner: JobRunner = Depends(get_job_runner),
) -> Response:
    """Supprime l'audio, la transcription et la session ; la réunion créée est conservée."""
    recording = _get_or_404(db, recording_id, owner_id)
    if runner.is_running(_job_key(recording.id)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="Traitement en cours : réessayez une fois terminé."
        )
    service.delete_recording(db, storage, recording)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
