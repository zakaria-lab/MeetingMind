"""Router FastAPI pour les routes relatives aux réunions et leurs sous-ressources."""

import logging
import uuid
from datetime import date
from typing import Callable, List, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.auth import get_current_owner_id
from app.db import get_db, get_session_factory
from app.metrics import VALIDATIONS
from app.models import Decision, DiscussionPoint, OpenPoint, Task
from app.schemas import (
    DecisionCreate,
    DecisionRead,
    DecisionUpdate,
    DiscussionPointRead,
    DiscussionPointUpdate,
    MeetingRead,
    MeetingSummaryRead,
    MeetingUpdate,
    OpenPointRead,
    OpenPointUpdate,
    TaskCreate,
    TaskRead,
    TaskUpdate,
)
from app.services import meeting_service, n8n
from app.services.extraction import ExtractionError
from app.services.llm_client import LLMClient, get_llm_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/meetings", tags=["meetings"])


@router.post(
    "",
    response_model=MeetingRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer et analyser une nouvelle réunion",
)
async def create_meeting(
    file: UploadFile = File(..., description="Fichier transcription (.txt)"),
    titre: str = Form(..., description="Titre de la réunion"),
    date_reunion: date = Form(..., description="Date de tenue de la réunion (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    llm_client: LLMClient = Depends(get_llm_client),
) -> MeetingRead:
    """Traite et enregistre une nouvelle réunion via le pipeline complet.

    Pipeline :
    validate_transcript_import -> clean_transcript -> detect_speakers ->
    extract -> apply_guardrails -> normalize_deadline -> enregistrement brouillon.
    """
    content_bytes = await file.read()

    try:
        meeting = meeting_service.process_and_create_meeting(
            db=db,
            filename=file.filename or "",
            content_bytes=content_bytes,
            titre=titre,
            date_reunion=date_reunion,
            llm_client=llm_client,
            owner_id=owner_id,
        )
        return meeting
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        ) from e
    except ExtractionError as e:
        logger.error("Erreur d'extraction LLM : %s", e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Échec de l'extraction LLM : {str(e)}",
        ) from e
    except Exception as e:
        logger.exception("Erreur inattendue du fournisseur LLM : %s", e)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Erreur du fournisseur LLM : {str(e)}",
        ) from e


@router.get(
    "",
    response_model=List[MeetingSummaryRead],
    summary="Lister les réunions",
)
def list_meetings(
    q: Optional[str] = None,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> List[MeetingSummaryRead]:
    """Retourne la liste des réunions triées par date décroissante avec recherche textuelle optionnelle."""
    return meeting_service.get_meetings(db=db, q=q, owner_id=owner_id)


@router.get(
    "/{meeting_id}",
    response_model=MeetingRead,
    summary="Obtenir le détail d'une réunion",
)
def get_meeting(
    meeting_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> MeetingRead:
    """Retourne le compte rendu complet d'une réunion avec ses décisions et tâches."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    return meeting


@router.patch(
    "/{meeting_id}",
    response_model=MeetingRead,
    summary="Modifier le titre ou le résumé d'une réunion",
)
def patch_meeting(
    meeting_id: int,
    update_data: MeetingUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> MeetingRead:
    """Met à jour le titre ou la synthèse d'une réunion existante."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    return meeting_service.update_meeting(
        db=db,
        meeting=meeting,
        titre=update_data.titre,
        resume=update_data.resume,
    )


@router.post(
    "/{meeting_id}/validate",
    response_model=MeetingRead,
    summary="Valider formellement une réunion",
)
def validate_meeting_endpoint(
    meeting_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    notifier: Optional[n8n.N8nNotifier] = Depends(n8n.get_n8n_notifier),
    session_factory: Callable[[], Session] = Depends(get_session_factory),
) -> MeetingRead:
    """Passe la réunion au statut 'valide'. Rejette en 409 s'il reste des éléments à vérifier.

    Si l'intégration n8n est configurée, les tâches lui sont envoyées en tâche
    de fond, après la réponse : une panne de n8n ne fait jamais échouer la
    validation (statut d'envoi enregistré, renvoi possible).
    """
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    try:
        validated = meeting_service.validate_meeting(db=db, meeting=meeting)
    except meeting_service.ConflictError as e:
        VALIDATIONS.labels(code="409").inc()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        ) from e
    VALIDATIONS.labels(code="200").inc()
    if notifier is not None:
        background_tasks.add_task(
            n8n.send_meeting_in_background, session_factory, validated.id, notifier
        )
    return validated


@router.post(
    "/{meeting_id}/resend",
    response_model=MeetingRead,
    summary="Renvoyer une réunion validée vers n8n",
)
def resend_meeting_endpoint(
    meeting_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    notifier: Optional[n8n.N8nNotifier] = Depends(n8n.get_n8n_notifier),
) -> MeetingRead:
    """Renvoie immédiatement la réunion à n8n et retourne le nouveau statut d'envoi.

    Un échec d'envoi n'est pas une erreur HTTP : la réponse porte
    ``envoi_n8n_statut = "echec"`` et le motif. 409 si la réunion n'est pas
    validée, 503 si l'intégration est désactivée.
    """
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    if meeting.statut != "valide":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Seule une réunion validée peut être envoyée vers n8n.",
        )
    if notifier is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Intégration n8n désactivée (N8N_WEBHOOK_URL non configurée).",
        )
    return n8n.send_meeting(db=db, meeting=meeting, notifier=notifier)


# ==============================================================================
# Sous-ressources : Décisions (/meetings/{id}/decisions)
# ==============================================================================


@router.post(
    "/{meeting_id}/decisions",
    response_model=DecisionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter manuellement une décision",
)
def add_decision(
    meeting_id: int,
    decision_in: DecisionCreate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> DecisionRead:
    """Ajoute manuellement une décision. La correction manuelle affecte a_verifier = False."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    return meeting_service.create_decision(
        db=db,
        meeting_id=meeting_id,
        decision_in=decision_in,
    )


@router.patch(
    "/{meeting_id}/decisions/{decision_id}",
    response_model=DecisionRead,
    summary="Modifier une décision",
)
def patch_decision(
    meeting_id: int,
    decision_id: int,
    update_data: DecisionUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> DecisionRead:
    """Modifie une décision existante. Une correction manuelle met a_verifier = False."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    decision = (
        db.query(Decision)
        .filter(Decision.id == decision_id, Decision.meeting_id == meeting_id)
        .first()
    )
    if not decision:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Décision #{decision_id} introuvable dans la réunion #{meeting_id}.",
        )
    return meeting_service.update_decision(
        db=db,
        decision=decision,
        update_data=update_data,
    )


@router.delete(
    "/{meeting_id}/decisions/{decision_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une décision",
)
def remove_decision(
    meeting_id: int,
    decision_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Response:
    """Supprime une décision."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    decision = (
        db.query(Decision)
        .filter(Decision.id == decision_id, Decision.meeting_id == meeting_id)
        .first()
    )
    if not decision:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Décision #{decision_id} introuvable dans la réunion #{meeting_id}.",
        )
    meeting_service.delete_decision(db=db, decision=decision)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ==============================================================================
# Sous-ressources : Tâches (/meetings/{id}/tasks)
# ==============================================================================


@router.post(
    "/{meeting_id}/tasks",
    response_model=TaskRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter manuellement une tâche",
)
def add_task(
    meeting_id: int,
    task_in: TaskCreate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> TaskRead:
    """Ajoute manuellement une tâche. La correction manuelle affecte a_verifier = False."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    return meeting_service.create_task(
        db=db,
        meeting=meeting,
        task_in=task_in,
    )


@router.patch(
    "/{meeting_id}/tasks/{task_id}",
    response_model=TaskRead,
    summary="Modifier une tâche depuis la réunion",
)
def patch_task_in_meeting(
    meeting_id: int,
    task_id: int,
    update_data: TaskUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> TaskRead:
    """Modifie une tâche. Une correction manuelle met a_verifier = False."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    task = db.query(Task).filter(Task.id == task_id, Task.meeting_id == meeting_id).first()
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tâche #{task_id} introuvable dans la réunion #{meeting_id}.",
        )
    return meeting_service.update_task(
        db=db,
        task=task,
        update_data=update_data,
        meeting_date=meeting.date_reunion,
    )


@router.delete(
    "/{meeting_id}/tasks/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer une tâche",
)
def remove_task(
    meeting_id: int,
    task_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Response:
    """Supprime une tâche d'une réunion."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Réunion #{meeting_id} introuvable.",
        )
    task = db.query(Task).filter(Task.id == task_id, Task.meeting_id == meeting_id).first()
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tâche #{task_id} introuvable dans la réunion #{meeting_id}.",
        )
    meeting_service.delete_task(db=db, task=task)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Points discutés et points ouverts (phase 4) ---


def _get_point(
    db: Session,
    model: type[DiscussionPoint] | type[OpenPoint],
    meeting_id: int,
    point_id: int,
    owner_id: Optional[uuid.UUID],
) -> DiscussionPoint | OpenPoint:
    """Point d'une réunion du propriétaire, sinon 404."""
    meeting = meeting_service.get_meeting_by_id(db=db, meeting_id=meeting_id, owner_id=owner_id)
    if not meeting:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Réunion #{meeting_id} introuvable.")
    point = db.query(model).filter(model.id == point_id, model.meeting_id == meeting_id).first()
    if not point:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"Point #{point_id} introuvable dans la réunion #{meeting_id}.",
        )
    return point


@router.patch(
    "/{meeting_id}/points-discutes/{point_id}",
    response_model=DiscussionPointRead,
    summary="Corriger ou confirmer un point discuté",
)
def patch_discussion_point(
    meeting_id: int,
    point_id: int,
    update_data: DiscussionPointUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> DiscussionPointRead:
    """Une correction du contenu ou ``a_verifier: false`` lève « à vérifier »."""
    point = _get_point(db, DiscussionPoint, meeting_id, point_id, owner_id)
    return meeting_service.update_discussion_point(db, point, update_data)


@router.delete(
    "/{meeting_id}/points-discutes/{point_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un point discuté",
)
def remove_discussion_point(
    meeting_id: int,
    point_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Response:
    """Suppression explicite par l'utilisateur."""
    point = _get_point(db, DiscussionPoint, meeting_id, point_id, owner_id)
    meeting_service.delete_meeting_item(db, point)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{meeting_id}/points-ouverts/{point_id}",
    response_model=OpenPointRead,
    summary="Corriger ou confirmer un point ouvert",
)
def patch_open_point(
    meeting_id: int,
    point_id: int,
    update_data: OpenPointUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> OpenPointRead:
    """Une correction du contenu ou ``a_verifier: false`` lève « à vérifier »."""
    point = _get_point(db, OpenPoint, meeting_id, point_id, owner_id)
    return meeting_service.update_open_point(db, point, update_data)


@router.delete(
    "/{meeting_id}/points-ouverts/{point_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un point ouvert",
)
def remove_open_point(
    meeting_id: int,
    point_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Response:
    """Suppression explicite par l'utilisateur."""
    point = _get_point(db, OpenPoint, meeting_id, point_id, owner_id)
    meeting_service.delete_meeting_item(db, point)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
