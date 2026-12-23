"""Router FastAPI pour les opérations transverses sur les tâches."""

import logging
from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import get_current_owner_id
from app.db import get_db
from app.schemas import TaskRead, TaskStatus, TaskUpdate
from app.services import meeting_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get(
    "",
    response_model=List[TaskRead],
    summary="Lister et filtrer les tâches",
)
def list_tasks(
    statut: Optional[TaskStatus] = Query(None, description="Filtre par statut de la tâche"),
    responsable: Optional[str] = Query(None, description="Filtre par nom du responsable"),
    en_retard: Optional[bool] = Query(
        None, description="Tâches dont l'échéance est dépassée et non terminées"
    ),
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> List[TaskRead]:
    """Retourne la liste des tâches avec filtres multicritères."""
    return meeting_service.get_tasks(
        db=db,
        statut=statut,
        responsable=responsable,
        en_retard=en_retard,
        owner_id=owner_id,
    )


@router.patch(
    "/{task_id}",
    response_model=TaskRead,
    summary="Mettre à jour une tâche",
)
def patch_task(
    task_id: int,
    update_data: TaskUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> TaskRead:
    """Met à jour une tâche (notamment le statut). Une correction manuelle met a_verifier = False."""
    task = meeting_service.get_task_by_id(db=db, task_id=task_id, owner_id=owner_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tâche #{task_id} introuvable.",
        )

    # Récupération de la date de la réunion pour recalcul éventuel d'échéance
    meeting_date = task.meeting.date_reunion if task.meeting else None

    return meeting_service.update_task(
        db=db,
        task=task,
        update_data=update_data,
        meeting_date=meeting_date,
    )
