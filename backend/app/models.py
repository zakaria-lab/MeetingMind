"""Modèles SQLAlchemy pour la persistance des réunions, décisions et tâches.

Le schéma cible PostgreSQL (hébergement Supabase) : horodatages avec fuseau
(UTC), colonnes texte en ``Text``, statuts contraints par ``CHECK``, clés
étrangères en ``ON DELETE CASCADE`` et colonne ``owner_id`` (uuid) prête pour
l'authentification de la phase 1b. Les types restent portables pour que les
tests unitaires rapides puissent tourner sur SQLite en mémoire.
"""

import uuid
from datetime import date, datetime, timezone
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Convention de nommage explicite : les migrations Alembic obtiennent des noms
# de contraintes et d'index stables, identiques en local et sur Supabase.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

MEETING_STATUSES = ("brouillon", "valide")
TASK_STATUSES = ("a_faire", "en_cours", "terminee")
N8N_SEND_STATUSES = ("envoye", "echec")
MEETING_ORIGINS = ("import", "enregistrement")
# Cycle de vie d'un enregistrement (phase 4).
RECORDING_STATUSES = (
    "enregistrement",  # morceaux audio en cours de réception
    "en_attente",      # enregistrement terminé, transcription en file
    "transcription",   # Whisper en cours
    "relecture",       # segments prêts : relecture humaine obligatoire
    "analyse",         # extraction LLM en cours
    "termine",         # compte rendu créé (meeting_id renseigné)
    "erreur",          # échec (message_erreur renseigné)
)


def _in_list(column: str, values: tuple[str, ...]) -> str:
    """Construit l'expression SQL d'une contrainte CHECK « colonne IN (...) »."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


def _utc_now() -> datetime:
    """Retourne l'instant courant en UTC (horodatage avec fuseau)."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Classe de base déclarative pour SQLAlchemy."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Meeting(Base):
    """Représente une réunion enregistrée."""

    __tablename__ = "meetings"
    __table_args__ = (
        CheckConstraint(_in_list("statut", MEETING_STATUSES), name="statut"),
        CheckConstraint(
            _in_list("envoi_n8n_statut", N8N_SEND_STATUSES), name="envoi_n8n_statut"
        ),
        CheckConstraint(_in_list("origine", MEETING_ORIGINS), name="origine"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, nullable=True, index=True
    )
    titre: Mapped[str] = mapped_column(Text, nullable=False)
    date_reunion: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    transcription: Mapped[str] = mapped_column(Text, nullable=False)
    resume: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    statut: Mapped[str] = mapped_column(Text, default="brouillon", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    # Dernier envoi vers n8n (None : jamais envoyé ou intégration désactivée).
    envoi_n8n_statut: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    envoi_n8n_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    envoi_n8n_erreur: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # « import » (fichier .txt) ou « enregistrement » (audio transcrit, phase 4).
    origine: Mapped[str] = mapped_column(
        Text, default="import", server_default="import", nullable=False
    )

    decisions: Mapped[List["Decision"]] = relationship(
        "Decision",
        back_populates="meeting",
        cascade="all, delete-orphan",
    )
    tasks: Mapped[List["Task"]] = relationship(
        "Task",
        back_populates="meeting",
        cascade="all, delete-orphan",
    )
    points_discutes: Mapped[List["DiscussionPoint"]] = relationship(
        "DiscussionPoint",
        back_populates="meeting",
        cascade="all, delete-orphan",
        order_by="DiscussionPoint.ordre",
    )
    points_ouverts: Mapped[List["OpenPoint"]] = relationship(
        "OpenPoint",
        back_populates="meeting",
        cascade="all, delete-orphan",
        order_by="OpenPoint.ordre",
    )


class Decision(Base):
    """Représente une décision extraite d'une réunion."""

    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    texte: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    a_verifier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raison_verification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Début (s) du passage cité dans l'enregistrement, calculé par le code.
    debut_secondes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    meeting: Mapped["Meeting"] = relationship("Meeting", back_populates="decisions")


class Task(Base):
    """Représente une tâche d'action extraite d'une réunion."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(_in_list("statut", TASK_STATUSES), name="statut"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("meetings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, nullable=True, index=True
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    responsable: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    echeance_texte: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    echeance_date: Mapped[Optional[date]] = mapped_column(
        Date, nullable=True, index=True
    )
    statut: Mapped[str] = mapped_column(
        Text, default="a_faire", nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(Text, nullable=False)
    a_verifier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raison_verification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Identifiant de l'événement Google Calendar renvoyé par n8n (anti-doublon).
    calendar_event_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Début (s) du passage cité dans l'enregistrement, calculé par le code.
    debut_secondes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    meeting: Mapped["Meeting"] = relationship("Meeting", back_populates="tasks")


class Contact(Base):
    """Annuaire des personnes : associe un nom de responsable à son e-mail.

    Le nom est unique par propriétaire, sans tenir compte de la casse
    (« Bob » et « bob » désignent le même contact).
    """

    __tablename__ = "contacts"
    __table_args__ = (
        Index(
            "uq_contacts_owner_id_nom",
            "owner_id",
            text("lower(nom)"),
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, nullable=True, index=True
    )
    nom: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class DiscussionPoint(Base):
    """Grand point discuté pendant la réunion (compte rendu structuré, phase 4)."""

    __tablename__ = "discussion_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordre: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    titre: Mapped[str] = mapped_column(Text, nullable=False)
    synthese: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    a_verifier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raison_verification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    debut_secondes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    meeting: Mapped["Meeting"] = relationship("Meeting", back_populates="points_discutes")


class OpenPoint(Base):
    """Question restée sans réponse ou point non tranché (phase 4)."""

    __tablename__ = "open_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    meeting_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordre: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    a_verifier: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raison_verification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    debut_secondes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    meeting: Mapped["Meeting"] = relationship("Meeting", back_populates="points_ouverts")


class Recording(Base):
    """Session d'enregistrement audio d'une réunion complète (phase 4).

    L'audio est reçu par morceaux, transcrit localement (Whisper), relu par
    l'utilisateur, puis analysé par le pipeline existant, qui crée une réunion.
    """

    __tablename__ = "recordings"
    __table_args__ = (
        CheckConstraint(_in_list("statut", RECORDING_STATUSES), name="statut"),
        # Le consentement est une condition de création, pas une option.
        CheckConstraint("consentement", name="consentement"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, nullable=True, index=True)
    titre: Mapped[str] = mapped_column(Text, nullable=False)
    date_reunion: Mapped[date] = mapped_column(Date, nullable=False)
    statut: Mapped[str] = mapped_column(
        Text, default="enregistrement", nullable=False, index=True
    )
    consentement: Mapped[bool] = mapped_column(Boolean, nullable=False)
    mime_type: Mapped[str] = mapped_column(Text, nullable=False)
    nb_morceaux: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    taille_octets: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duree_secondes: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    message_erreur: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    audio_supprime: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    meeting_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )

    segments: Mapped[List["TranscriptSegment"]] = relationship(
        "TranscriptSegment",
        back_populates="recording",
        cascade="all, delete-orphan",
        order_by="TranscriptSegment.ordre",
    )


class TranscriptSegment(Base):
    """Segment de transcription horodaté, éditable pendant la relecture."""

    __tablename__ = "transcript_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recording_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("recordings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ordre: Mapped[int] = mapped_column(Integer, nullable=False)
    debut: Mapped[float] = mapped_column(Float, nullable=False)
    fin: Mapped[float] = mapped_column(Float, nullable=False)
    locuteur: Mapped[str] = mapped_column(Text, nullable=False)
    texte: Mapped[str] = mapped_column(Text, nullable=False)

    recording: Mapped["Recording"] = relationship("Recording", back_populates="segments")
