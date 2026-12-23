"""Routes appelées par n8n, protégées par le secret partagé X-MeetingMind-Secret.

Elles ne dépendent pas de la session d'un utilisateur : n8n n'en a pas. Le
secret est la seule autorisation (401 s'il est absent ou faux).
"""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Meeting, Task
from app.schemas import CalendarEventUpdate, N8nReminderTask, TaskRead
from app.services.n8n import require_n8n_secret

router = APIRouter(tags=["n8n"], dependencies=[Depends(require_n8n_secret)])


@router.patch(
    "/tasks/{task_id}/calendar",
    response_model=TaskRead,
    summary="Enregistrer l'identifiant d'événement Google Calendar (appelé par n8n)",
)
def set_calendar_event(
    task_id: int,
    data: CalendarEventUpdate,
    db: Session = Depends(get_db),
) -> Task:
    """Enregistre l'identifiant d'événement créé ou mis à jour par n8n."""
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tâche #{task_id} introuvable.",
        )
    task.calendar_event_id = data.calendar_event_id
    db.commit()
    db.refresh(task)
    return task


@router.get(
    "/n8n/tasks",
    response_model=List[N8nReminderTask],
    summary="Tâches ouvertes avec échéance (workflow de rappels quotidiens)",
)
def list_open_tasks_for_reminders(db: Session = Depends(get_db)) -> List[N8nReminderTask]:
    """Tâches non terminées ayant une échéance, triées par échéance.

    Le filtre « en retard ou sous 3 jours » est appliqué par le nœud Code du
    workflow ; seules des données minimales sont exposées (pas de transcription).
    """
    rows = (
        db.query(Task, Meeting.titre)
        .join(Meeting, Task.meeting_id == Meeting.id)
        .filter(Task.statut != "terminee", Task.echeance_date.isnot(None))
        .order_by(Task.echeance_date.asc(), Task.id.asc())
        .all()
    )
    return [
        N8nReminderTask(
            id=task.id,
            meeting_id=task.meeting_id,
            reunion_titre=titre,
            description=task.description,
            responsable=task.responsable,
            echeance_date=task.echeance_date,
            statut=task.statut,
        )
        for task, titre in rows
    ]

