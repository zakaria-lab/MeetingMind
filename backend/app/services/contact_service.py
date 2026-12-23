"""Service de l'annuaire des contacts (nom du responsable -> e-mail)."""

from typing import List, Optional
import uuid

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Contact
from app.schemas import ContactCreate, ContactUpdate


class DuplicateContactError(Exception):
    """Un contact du même nom existe déjà pour ce propriétaire."""


def _scoped(db: Session, owner_id: Optional[uuid.UUID]):
    """Requête limitée aux contacts du propriétaire (mode local : owner_id NULL)."""
    query = db.query(Contact)
    if owner_id is None:
        return query.filter(Contact.owner_id.is_(None))
    return query.filter(Contact.owner_id == owner_id)


def list_contacts(db: Session, owner_id: Optional[uuid.UUID]) -> List[Contact]:
    """Retourne les contacts du propriétaire, triés par nom."""
    return _scoped(db, owner_id).order_by(func.lower(Contact.nom), Contact.id).all()


def get_contact(
    db: Session, contact_id: int, owner_id: Optional[uuid.UUID]
) -> Optional[Contact]:
    """Retourne un contact du propriétaire, ou None."""
    return _scoped(db, owner_id).filter(Contact.id == contact_id).first()


def _commit_or_duplicate(db: Session, contact: Contact) -> Contact:
    """Enregistre le contact ; traduit la violation d'unicité du nom."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateContactError(
            f"Un contact nommé « {contact.nom} » existe déjà."
        ) from exc
    db.refresh(contact)
    return contact


def create_contact(
    db: Session, data: ContactCreate, owner_id: Optional[uuid.UUID]
) -> Contact:
    """Crée un contact pour le propriétaire.

    Raises:
        DuplicateContactError: Si le nom existe déjà (casse ignorée).
    """
    contact = Contact(owner_id=owner_id, nom=data.nom, email=data.email)
    db.add(contact)
    return _commit_or_duplicate(db, contact)


def update_contact(db: Session, contact: Contact, data: ContactUpdate) -> Contact:
    """Met à jour le nom et/ou l'e-mail d'un contact.

    Raises:
        DuplicateContactError: Si le nouveau nom existe déjà.
    """
    if data.nom is not None:
        contact.nom = data.nom
    if data.email is not None:
        contact.email = data.email
    return _commit_or_duplicate(db, contact)


def delete_contact(db: Session, contact: Contact) -> None:
    """Supprime un contact."""
    db.delete(contact)
    db.commit()
