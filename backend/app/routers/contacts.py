"""Routes de l'annuaire des contacts (e-mail des responsables pour n8n)."""

from typing import List, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.auth import get_current_owner_id
from app.db import get_db
from app.models import Contact
from app.schemas import ContactCreate, ContactRead, ContactUpdate
from app.services import contact_service

router = APIRouter(prefix="/contacts", tags=["contacts"])


def _get_or_404(db: Session, contact_id: int, owner_id: Optional[uuid.UUID]) -> Contact:
    """Retourne le contact du propriétaire ou lève une 404."""
    contact = contact_service.get_contact(db, contact_id, owner_id)
    if contact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Contact #{contact_id} introuvable.",
        )
    return contact


@router.get("", response_model=List[ContactRead], summary="Lister les contacts")
def list_contacts(
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> List[Contact]:
    """Retourne l'annuaire, trié par nom."""
    return contact_service.list_contacts(db, owner_id)


@router.post(
    "",
    response_model=ContactRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ajouter un contact",
)
def create_contact(
    data: ContactCreate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Contact:
    """Ajoute un contact. 409 si le nom existe déjà (casse ignorée)."""
    try:
        return contact_service.create_contact(db, data, owner_id)
    except contact_service.DuplicateContactError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.patch("/{contact_id}", response_model=ContactRead, summary="Modifier un contact")
def update_contact(
    contact_id: int,
    data: ContactUpdate,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Contact:
    """Modifie le nom ou l'e-mail d'un contact."""
    contact = _get_or_404(db, contact_id, owner_id)
    try:
        return contact_service.update_contact(db, contact, data)
    except contact_service.DuplicateContactError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.delete(
    "/{contact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un contact",
)
def delete_contact(
    contact_id: int,
    db: Session = Depends(get_db),
    owner_id: Optional[uuid.UUID] = Depends(get_current_owner_id),
) -> Response:
    """Supprime un contact."""
    contact_service.delete_contact(db, _get_or_404(db, contact_id, owner_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
