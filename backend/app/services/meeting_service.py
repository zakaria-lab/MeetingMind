"""Service métier de persistance et d'orchestration des réunions, décisions et tâches.

Propriétaire des données (``owner_id``) : quand il est fourni (authentification
active), il est enregistré à la création et toutes les lectures sont filtrées
sur lui ; un élément d'un autre propriétaire est traité comme introuvable.
``None`` correspond au mode local sans authentification : aucun filtrage.
"""

from datetime import date
import logging
from typing import List, Optional
import uuid

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Decision, DiscussionPoint, Meeting, OpenPoint, Task
from app.schemas import (
    DecisionCreate,
    DecisionUpdate,
    DiscussionPointUpdate,
    OpenPointUpdate,
    TaskCreate,
    TaskUpdate,
)
from app.services.dates import normalize_deadline
from app.services.extraction import ExtractionError, extract
from app.services.guardrails import apply_guardrails
from app.services.llm_client import LLMClient
from app.services.preprocessing import (
    clean_transcript,
    detect_speakers,
    validate_transcript_import,
)
from app.services.timestamps import TimedTranscript

logger = logging.getLogger(__name__)


class ConflictError(Exception):
    """Exception levée en cas de conflit métier (ex: validation bloquée)."""

    pass


def process_and_create_meeting(
    db: Session,
    filename: str,
    content_bytes: bytes,
    titre: str,
    date_reunion: date,
    llm_client: LLMClient,
    owner_id: Optional[uuid.UUID] = None,
) -> Meeting:
    """Orchestre le pipeline complet de création d'une réunion depuis un fichier .txt.

    1. validate_transcript_import
    2. clean_transcript
    3. à 7. ``create_meeting_from_transcript`` (locuteurs, extraction,
       garde-fous, échéances, enregistrement au statut « brouillon »)

    Args:
        db (Session): Session de base de données.
        filename (str): Nom du fichier importé.
        content_bytes (bytes): Contenu brut du fichier.
        titre (str): Titre de la réunion.
        date_reunion (date): Date de tenue de la réunion.
        llm_client (LLMClient): Client LLM utilisé pour l'extraction.
        owner_id (Optional[uuid.UUID]): Propriétaire (None en mode local).

    Returns:
        Meeting: Instance de la réunion créée avec ses décisions et tâches.

    Raises:
        ValueError: Si le fichier est invalide ou l'encodage non UTF-8.
        ExtractionError: En cas d'échec d'extraction LLM.
    """
    # 1. Validation de l'import du fichier et décodage
    raw_text = validate_transcript_import(
        filename=filename,
        content=content_bytes,
    )

    # 2. Nettoyage de la transcription
    cleaned = clean_transcript(raw_text)

    return create_meeting_from_transcript(
        db,
        transcript=cleaned,
        titre=titre,
        date_reunion=date_reunion,
        llm_client=llm_client,
        owner_id=owner_id,
    )


def create_meeting_from_transcript(
    db: Session,
    transcript: str,
    titre: str,
    date_reunion: date,
    llm_client: LLMClient,
    owner_id: Optional[uuid.UUID] = None,
    origine: str = "import",
    timed: Optional[TimedTranscript] = None,
) -> Meeting:
    """Cœur du pipeline, commun à l'import texte et à l'enregistrement audio.

    3. detect_speakers
    4. extract (version de prompt : ``EXTRACTION_PROMPT_VERSION``)
    5. apply_guardrails
    6. normalize_deadline pour chaque tâche (jamais la date du LLM)
    7. Enregistrement au statut « brouillon »

    Avec ``timed`` (enregistrement), chaque élément reçoit l'horodatage de sa
    citation, calculé par le code à partir des segments relus.
    """
    # 3. Détection des locuteurs
    speakers = detect_speakers(transcript)

    # 4. Extraction par le LLM
    extracted_result = extract(
        transcript=transcript,
        meeting_date=date_reunion,
        llm_client=llm_client,
        prompt_version=settings.EXTRACTION_PROMPT_VERSION,
    )

    # 5. Application des garde-fous anti-invention
    guarded_result = apply_guardrails(
        result=extracted_result,
        transcript=transcript,
        speakers=speakers,
    )

    def timestamp(source: str) -> Optional[float]:
        """Horodatage de la citation (None pour un import texte)."""
        return timed.locate(source) if timed is not None else None

    # 6 & 7. Enregistrement en base de données
    meeting = Meeting(
        owner_id=owner_id,
        titre=titre.strip(),
        date_reunion=date_reunion,
        transcription=transcript,
        resume=guarded_result.resume,
        statut="brouillon",
        origine=origine,
    )
    db.add(meeting)
    db.flush()

    # Décisions
    for dec in guarded_result.decisions:
        decision = Decision(
            meeting_id=meeting.id,
            texte=dec.texte,
            source=dec.source,
            a_verifier=dec.a_verifier,
            raison_verification=dec.raison_verification,
            debut_secondes=timestamp(dec.source),
        )
        db.add(decision)

    # Tâches (la date est toujours recalculée par normalize_deadline, jamais prise du LLM)
    for t in guarded_result.taches:
        calc_deadline = normalize_deadline(t.echeance_texte, date_reunion)
        task = Task(
            meeting_id=meeting.id,
            owner_id=owner_id,
            description=t.description,
            responsable=t.responsable,
            echeance_texte=t.echeance_texte,
            echeance_date=calc_deadline,
            statut="a_faire",
            source=t.source,
            a_verifier=t.a_verifier,
            raison_verification=t.raison_verification,
            debut_secondes=timestamp(t.source),
        )
        db.add(task)

    # Points discutés et points ouverts (contrat v2 ; listes vides avec v1 à v3)
    for ordre, point in enumerate(guarded_result.points_discutes):
        db.add(
            DiscussionPoint(
                meeting_id=meeting.id,
                ordre=ordre,
                titre=point.titre,
                synthese=point.synthese,
                source=point.source,
                a_verifier=point.a_verifier,
                raison_verification=point.raison_verification,
                debut_secondes=timestamp(point.source),
            )
        )
    for ordre, open_point in enumerate(guarded_result.points_ouverts):
        db.add(
            OpenPoint(
                meeting_id=meeting.id,
                ordre=ordre,
                question=open_point.question,
                source=open_point.source,
                a_verifier=open_point.a_verifier,
                raison_verification=open_point.raison_verification,
                debut_secondes=timestamp(open_point.source),
            )
        )

    db.commit()
    db.refresh(meeting)
    return meeting


def get_meetings(
    db: Session,
    q: Optional[str] = None,
    owner_id: Optional[uuid.UUID] = None,
) -> List[Meeting]:
    """Retourne la liste des réunions triées par date décroissante."""
    query = db.query(Meeting).order_by(Meeting.date_reunion.desc(), Meeting.id.desc())
    if owner_id is not None:
        query = query.filter(Meeting.owner_id == owner_id)
    if q and q.strip():
        query = query.filter(Meeting.titre.ilike(f"%{q.strip()}%"))
    return query.all()


def get_meeting_by_id(
    db: Session,
    meeting_id: int,
    owner_id: Optional[uuid.UUID] = None,
) -> Optional[Meeting]:
    """Retourne le détail d'une réunion avec ses relations (None si absente ou d'un autre propriétaire)."""
    query = db.query(Meeting).filter(Meeting.id == meeting_id)
    if owner_id is not None:
        query = query.filter(Meeting.owner_id == owner_id)
    return query.first()


def update_meeting(
    db: Session,
    meeting: Meeting,
    titre: Optional[str] = None,
    resume: Optional[str] = None,
) -> Meeting:
    """Met à jour le titre ou le résumé d'une réunion."""
    if titre is not None:
        meeting.titre = titre.strip()
    if resume is not None:
        meeting.resume = resume
    db.commit()
    db.refresh(meeting)
    return meeting


def validate_meeting(db: Session, meeting: Meeting) -> Meeting:
    """Valide une réunion et la passe en statut 'valide'.

    Raises:
        ConflictError: S'il subsiste des éléments à vérifier (a_verifier = True).
    """
    items = [
        *meeting.decisions,
        *meeting.tasks,
        *meeting.points_discutes,
        *meeting.points_ouverts,
    ]
    if any(item.a_verifier for item in items):
        raise ConflictError(
            "Impossible de valider la réunion : des éléments restent à vérifier."
        )

    meeting.statut = "valide"
    db.commit()
    db.refresh(meeting)
    return meeting


def create_decision(
    db: Session,
    meeting_id: int,
    decision_in: DecisionCreate,
) -> Decision:
    """Crée manuellement une décision rattachée à une réunion (a_verifier = False)."""
    decision = Decision(
        meeting_id=meeting_id,
        texte=decision_in.texte,
        source=decision_in.source,
        a_verifier=False,
        raison_verification=None,
    )
    db.add(decision)
    db.commit()
    db.refresh(decision)
    return decision


DECISION_CONTENT_FIELDS = ("texte", "source")
TASK_CONTENT_FIELDS = ("description", "responsable", "echeance_texte", "echeance_date", "source")


DISCUSSION_POINT_CONTENT_FIELDS = ("titre", "synthese", "source")
OPEN_POINT_CONTENT_FIELDS = ("question", "source")


def _apply_verification(
    item: Decision | Task | DiscussionPoint | OpenPoint,
    fields_set: set[str],
    update_data: DecisionUpdate | TaskUpdate | DiscussionPointUpdate | OpenPointUpdate,
    content_fields: tuple[str, ...],
) -> None:
    """Met à jour le drapeau « à vérifier » selon la règle d'or.

    - ``a_verifier`` fourni explicitement : il est appliqué (confirmation
      humaine avec ``False``, ou nouveau doute avec ``True`` et un motif) ;
    - sinon, une correction du contenu par l'utilisateur lève le drapeau ;
    - un simple changement de statut ne confirme rien : drapeau inchangé.
    """
    if "a_verifier" in fields_set and update_data.a_verifier is not None:
        item.a_verifier = update_data.a_verifier
        item.raison_verification = (
            update_data.raison_verification if update_data.a_verifier else None
        )
    elif any(field in fields_set for field in content_fields):
        item.a_verifier = False
        item.raison_verification = None


def update_decision(
    db: Session,
    decision: Decision,
    update_data: DecisionUpdate,
) -> Decision:
    """Met à jour une décision. Une correction manuelle du contenu met a_verifier = False."""
    fields_set = update_data.model_fields_set
    if update_data.texte is not None:
        decision.texte = update_data.texte
    if update_data.source is not None:
        decision.source = update_data.source
    _apply_verification(decision, fields_set, update_data, DECISION_CONTENT_FIELDS)

    db.commit()
    db.refresh(decision)
    return decision


def delete_decision(db: Session, decision: Decision) -> None:
    """Supprime une décision."""
    db.delete(decision)
    db.commit()


def create_task(
    db: Session,
    meeting: Meeting,
    task_in: TaskCreate,
) -> Task:
    """Crée manuellement une tâche rattachée à une réunion (a_verifier = False)."""
    calc_date = task_in.echeance_date or normalize_deadline(
        task_in.echeance_texte, meeting.date_reunion
    )
    task = Task(
        meeting_id=meeting.id,
        owner_id=meeting.owner_id,
        description=task_in.description,
        responsable=task_in.responsable,
        echeance_texte=task_in.echeance_texte,
        echeance_date=calc_date,
        statut=task_in.statut,
        source=task_in.source,
        a_verifier=False,
        raison_verification=None,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def update_task(
    db: Session,
    task: Task,
    update_data: TaskUpdate,
    meeting_date: Optional[date] = None,
) -> Task:
    """Met à jour une tâche (mise à jour partielle).

    - Un champ envoyé à ``null`` est effacé (responsable, échéance).
    - Date d'échéance : celle fournie explicitement par l'utilisateur ; sinon,
      si seul le texte change, elle est recalculée par le code
      (``normalize_deadline``), jamais devinée.
    - Une correction du contenu lève « à vérifier » ; un changement de statut seul, non.
    """
    fields_set = update_data.model_fields_set
    if update_data.description is not None:
        task.description = update_data.description
    if update_data.source is not None:
        task.source = update_data.source
    if "responsable" in fields_set:
        task.responsable = (update_data.responsable or "").strip() or None
    if "echeance_texte" in fields_set:
        task.echeance_texte = (update_data.echeance_texte or "").strip() or None

    if "echeance_date" in fields_set:
        task.echeance_date = update_data.echeance_date
    elif "echeance_texte" in fields_set and meeting_date is not None:
        task.echeance_date = normalize_deadline(task.echeance_texte, meeting_date)

    if update_data.statut is not None:
        task.statut = update_data.statut
    _apply_verification(task, fields_set, update_data, TASK_CONTENT_FIELDS)

    db.commit()
    db.refresh(task)
    return task


def delete_task(db: Session, task: Task) -> None:
    """Supprime une tâche."""
    db.delete(task)
    db.commit()


def get_task_by_id(
    db: Session,
    task_id: int,
    owner_id: Optional[uuid.UUID] = None,
) -> Optional[Task]:
    """Retourne une tâche (None si absente ou d'un autre propriétaire)."""
    query = db.query(Task).filter(Task.id == task_id)
    if owner_id is not None:
        query = query.filter(Task.owner_id == owner_id)
    return query.first()


def get_tasks(
    db: Session,
    statut: Optional[str] = None,
    responsable: Optional[str] = None,
    en_retard: Optional[bool] = None,
    owner_id: Optional[uuid.UUID] = None,
) -> List[Task]:
    """Retourne la liste filtrée des tâches."""
    query = db.query(Task)
    if owner_id is not None:
        query = query.filter(Task.owner_id == owner_id)
    if statut is not None:
        query = query.filter(Task.statut == statut)
    if responsable is not None and responsable.strip():
        query = query.filter(
            func.lower(Task.responsable) == responsable.strip().lower()
        )
    if en_retard is True:
        today = date.today()
        query = query.filter(
            Task.echeance_date.isnot(None),
            Task.echeance_date < today,
            Task.statut != "terminee",
        )
    elif en_retard is False:
        today = date.today()
        query = query.filter(
            or_(
                Task.echeance_date.is_(None),
                Task.echeance_date >= today,
                Task.statut == "terminee",
            )
        )

    return query.order_by(Task.echeance_date.asc().nullslast(), Task.id.asc()).all()


def update_discussion_point(
    db: Session, point: DiscussionPoint, update_data: DiscussionPointUpdate
) -> DiscussionPoint:
    """Corrige ou confirme un point discuté (même règle « à vérifier » que les décisions)."""
    fields_set = update_data.model_fields_set
    for field in DISCUSSION_POINT_CONTENT_FIELDS:
        value = getattr(update_data, field)
        if value is not None:
            setattr(point, field, value)
    _apply_verification(point, fields_set, update_data, DISCUSSION_POINT_CONTENT_FIELDS)
    db.commit()
    db.refresh(point)
    return point


def update_open_point(db: Session, point: OpenPoint, update_data: OpenPointUpdate) -> OpenPoint:
    """Corrige ou confirme un point ouvert."""
    fields_set = update_data.model_fields_set
    for field in OPEN_POINT_CONTENT_FIELDS:
        value = getattr(update_data, field)
        if value is not None:
            setattr(point, field, value)
    _apply_verification(point, fields_set, update_data, OPEN_POINT_CONTENT_FIELDS)
    db.commit()
    db.refresh(point)
    return point


def delete_meeting_item(db: Session, item: DiscussionPoint | OpenPoint) -> None:
    """Supprime un point discuté ou un point ouvert."""
    db.delete(item)
    db.commit()
