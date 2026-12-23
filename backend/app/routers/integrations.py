"""État des intégrations, pour l'interface (écran Paramètres, suivi des envois)."""

from typing import Optional
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import get_current_owner_id
from app.services.n8n import N8nNotifier, get_n8n_notifier

router = APIRouter(prefix="/integrations", tags=["integrations"])


class N8nIntegrationStatus(BaseModel):
    """L'intégration n8n est-elle configurée côté backend ? (aucun secret exposé)"""

    actif: bool


@router.get("/n8n", response_model=N8nIntegrationStatus, summary="État de l'intégration n8n")
def n8n_status(
    _owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
    notifier: Optional[N8nNotifier] = Depends(get_n8n_notifier),
) -> N8nIntegrationStatus:
    """Indique si les réunions validées sont envoyées à n8n."""
    return N8nIntegrationStatus(actif=notifier is not None)
