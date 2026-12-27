"""Intégration avec n8n (agenda Google et e-mails aux responsables).

Sens sortant : à la validation d'une réunion, ses tâches sont envoyées en
tâche de fond au webhook n8n (``N8N_WEBHOOK_URL``), avec l'en-tête
``X-MeetingMind-Secret``. Seules des données minimales partent : réunion (id,
titre, date) et tâches. **Jamais la transcription.**

Une panne de n8n ne fait jamais échouer la validation : le résultat est
enregistré sur la réunion (``envoye`` / ``echec``) et peut être relancé
(``POST /meetings/{id}/resend``).

Sens entrant : n8n renvoie l'identifiant d'événement Google Calendar de chaque
tâche (route protégée par le même secret), ce qui évite les doublons lors d'un
nouvel envoi.
"""

import hmac
import logging
from datetime import datetime, timezone
from typing import Callable, Optional

import httpx
from fastapi import Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.metrics import ENVOIS_N8N
from app.models import Contact, Meeting
from app.schemas import N8nMeeting, N8nPayload, N8nTask

logger = logging.getLogger(__name__)

SECRET_HEADER = "X-MeetingMind-Secret"
MAX_ERROR_LENGTH = 500


class N8nError(Exception):
    """Échec de l'envoi vers n8n (réseau, délai dépassé, réponse en erreur)."""


class N8nNotifier:
    """Client du webhook n8n."""

    def __init__(
        self,
        webhook_url: str,
        secret: str,
        timeout: float = 10.0,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        """Initialise le client.

        Args:
            webhook_url (str): URL du webhook de production n8n.
            secret (str): Secret partagé (en-tête X-MeetingMind-Secret).
            timeout (float): Délai maximal d'un appel, en secondes.
            transport: Transport httpx (remplacé par un faux serveur dans les tests).
        """
        self.webhook_url = webhook_url
        self.secret = secret
        self.timeout = timeout
        self.transport = transport

    def send(self, payload: N8nPayload) -> None:
        """Envoie la charge utile au webhook.

        Raises:
            N8nError: Si n8n est injoignable ou répond par une erreur.
        """
        try:
            with httpx.Client(transport=self.transport, timeout=self.timeout) as client:
                response = client.post(
                    self.webhook_url,
                    json=payload.model_dump(mode="json"),
                    headers={SECRET_HEADER: self.secret},
                )
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise N8nError(f"n8n a répondu {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise N8nError(f"n8n injoignable ({type(exc).__name__})") from exc


def check_n8n_settings() -> None:
    """Refuse de démarrer si le webhook est configuré sans secret partagé.

    Raises:
        RuntimeError: Si ``N8N_WEBHOOK_URL`` est défini et ``N8N_SHARED_SECRET`` vide.
    """
    if settings.N8N_WEBHOOK_URL and not settings.N8N_SHARED_SECRET:
        raise RuntimeError("N8N_WEBHOOK_URL exige N8N_SHARED_SECRET.")


def get_n8n_notifier() -> Optional[N8nNotifier]:
    """Dépendance FastAPI : client n8n, ou ``None`` si l'intégration est désactivée."""
    if not settings.N8N_WEBHOOK_URL:
        return None
    return N8nNotifier(
        webhook_url=settings.N8N_WEBHOOK_URL,
        secret=settings.N8N_SHARED_SECRET,
        timeout=settings.N8N_TIMEOUT_SECONDS,
    )


def require_n8n_secret(
    x_meetingmind_secret: Optional[str] = Header(None, alias=SECRET_HEADER),
) -> None:
    """Dépendance FastAPI : exige le secret partagé (routes appelées par n8n).

    Raises:
        HTTPException: 401 si le secret est absent, faux, ou non configuré.
    """
    expected = settings.N8N_SHARED_SECRET
    provided = x_meetingmind_secret or ""
    if not expected or not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Secret n8n invalide.",
        )


def _contact_emails(db: Session, meeting: Meeting) -> dict[str, str]:
    """Annuaire du propriétaire de la réunion : nom en minuscules -> e-mail."""
    query = db.query(Contact)
    if meeting.owner_id is None:
        query = query.filter(Contact.owner_id.is_(None))
    else:
        query = query.filter(Contact.owner_id == meeting.owner_id)
    return {name_key(contact.nom): contact.email for contact in query.all()}


def name_key(value: str) -> str:
    """Clé de recherche d'un nom : minuscules et espaces normalisés."""
    return " ".join(value.split()).lower()


def build_payload(db: Session, meeting: Meeting) -> N8nPayload:
    """Construit la charge utile d'une réunion (sans transcription).

    L'e-mail du responsable vient de la table contacts ; responsable inconnu
    de l'annuaire : ``responsable_email`` vaut ``None`` (jamais deviné).
    """
    emails = _contact_emails(db, meeting)
    tasks = [
        N8nTask(
            id=task.id,
            description=task.description,
            responsable=task.responsable,
            responsable_email=(
                emails.get(name_key(task.responsable)) if task.responsable else None
            ),
            echeance_date=task.echeance_date,
            echeance_texte=task.echeance_texte,
            statut=task.statut,
            calendar_event_id=task.calendar_event_id,
        )
        for task in sorted(meeting.tasks, key=lambda t: t.id)
    ]
    return N8nPayload(
        reunion=N8nMeeting(id=meeting.id, titre=meeting.titre, date_reunion=meeting.date_reunion),
        taches=tasks,
    )


def send_meeting(db: Session, meeting: Meeting, notifier: N8nNotifier) -> Meeting:
    """Envoie une réunion à n8n et enregistre le résultat (sans lever d'erreur).

    Returns:
        Meeting: La réunion avec ``envoi_n8n_statut`` à jour.
    """
    error: Optional[str] = None
    try:
        notifier.send(build_payload(db, meeting))
    except N8nError as exc:
        error = str(exc)[:MAX_ERROR_LENGTH]
        logger.warning("Envoi n8n de la réunion #%s en échec : %s", meeting.id, error)
    else:
        logger.info("Réunion #%s envoyée à n8n.", meeting.id)

    meeting.envoi_n8n_statut = "echec" if error else "envoye"
    ENVOIS_N8N.labels(statut=meeting.envoi_n8n_statut).inc()
    meeting.envoi_n8n_erreur = error
    meeting.envoi_n8n_date = datetime.now(timezone.utc)
    db.commit()
    db.refresh(meeting)
    return meeting


def send_meeting_in_background(
    session_factory: Callable[[], Session],
    meeting_id: int,
    notifier: N8nNotifier,
) -> None:
    """Tâche de fond : envoie une réunion avec sa propre session de base.

    La session de la requête est déjà fermée quand la tâche s'exécute. Aucune
    exception ne remonte : un échec est journalisé et enregistré.
    """
    db = session_factory()
    try:
        meeting = db.get(Meeting, meeting_id)
        if meeting is None:
            logger.warning("Envoi n8n : réunion #%s introuvable.", meeting_id)
            return
        send_meeting(db, meeting, notifier)
    except Exception:  # noqa: BLE001 - une tâche de fond ne doit jamais planter l'API
        logger.exception("Erreur inattendue lors de l'envoi n8n de la réunion #%s.", meeting_id)
        db.rollback()
    finally:
        db.close()
