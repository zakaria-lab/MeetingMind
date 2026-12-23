"""Schémas Pydantic pour la validation des sorties LLM et les contrats d'API."""

from datetime import date, datetime
import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ==============================================================================
# 1. Schémas de sortie du LLM (Extraction brute)
# ==============================================================================


class ExtractedDecision(BaseModel):
    """Décision brute extraite par le modèle de langage."""

    model_config = ConfigDict(extra="forbid")

    texte: str = Field(..., description="Contenu de la décision prise")
    source: str = Field(..., description="Citation exacte copiée de la transcription")


class ExtractedTask(BaseModel):
    """Tâche d'action brute extraite par le modèle de langage."""

    model_config = ConfigDict(extra="forbid")

    description: str = Field(..., description="Description de l'action à réaliser")
    responsable: Optional[str] = Field(
        default=None,
        description="Nom de la personne responsable si mentionné, sinon None",
    )
    echeance_texte: Optional[str] = Field(
        default=None,
        description="Mention textuelle de l'échéance si présente, sinon None",
    )
    echeance_date: Optional[date] = Field(
        default=None,
        description="Date normalisée de l'échéance si déductible, sinon None",
    )
    source: str = Field(..., description="Citation exacte copiée de la transcription")


class ExtractedDiscussionPoint(BaseModel):
    """Grand point discuté (contrat d'extraction v2, prompt v4)."""

    model_config = ConfigDict(extra="forbid")

    titre: str = Field(..., description="Intitulé court du point discuté")
    synthese: str = Field(..., description="Synthèse fidèle des échanges sur ce point")
    source: str = Field(..., description="Citation exacte copiée de la transcription")


class ExtractedOpenPoint(BaseModel):
    """Question restée sans réponse ou point non tranché (contrat v2)."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., description="Question ou sujet laissé en suspens")
    source: str = Field(..., description="Citation exacte copiée de la transcription")


class ExtractionResult(BaseModel):
    """Résultat complet structuré retourné par le pipeline d'extraction LLM.

    Contrat v2 : ``points_discutes`` et ``points_ouverts`` sont facultatifs et
    vides par défaut, pour que les réponses au format v1 (prompts v1 à v3) et
    les annotations existantes restent valides.
    """

    model_config = ConfigDict(extra="forbid")

    resume: str = Field(..., description="Synthèse globale de la réunion")
    sujets: List[str] = Field(..., description="Liste des thématiques et points abordés")
    decisions: List[ExtractedDecision] = Field(
        ..., description="Liste des décisions formelles identifiées"
    )
    taches: List[ExtractedTask] = Field(
        ..., description="Liste des actions et tâches à accomplir"
    )
    points_discutes: List[ExtractedDiscussionPoint] = Field(
        default_factory=list, description="Grands points discutés (v2)"
    )
    points_ouverts: List[ExtractedOpenPoint] = Field(
        default_factory=list, description="Questions non tranchées (v2)"
    )


# ==============================================================================
# 2. Schémas après Garde-Fous (GuardedResult)
# ==============================================================================


class GuardedDecision(BaseModel):
    """Décision validée ou signalée par les garde-fous anti-invention."""

    texte: str
    source: str
    a_verifier: bool = False
    raison_verification: Optional[str] = None


class GuardedTask(BaseModel):
    """Tâche d'action validée ou signalée par les garde-fous anti-invention."""

    description: str
    responsable: Optional[str] = None
    echeance_texte: Optional[str] = None
    echeance_date: Optional[date] = None
    source: str
    a_verifier: bool = False
    raison_verification: Optional[str] = None


class GuardedDiscussionPoint(BaseModel):
    """Point discuté après vérification de sa citation."""

    titre: str
    synthese: str
    source: str
    a_verifier: bool = False
    raison_verification: Optional[str] = None


class GuardedOpenPoint(BaseModel):
    """Point ouvert après vérification de sa citation."""

    question: str
    source: str
    a_verifier: bool = False
    raison_verification: Optional[str] = None


class GuardedResult(BaseModel):
    """Résultat consolidé post-garde-fous anti-invention et normalisation."""

    resume: str
    sujets: List[str]
    decisions: List[GuardedDecision]
    taches: List[GuardedTask]
    points_discutes: List[GuardedDiscussionPoint] = []
    points_ouverts: List[GuardedOpenPoint] = []


# ==============================================================================
# 3. Schémas de l'API REST (Séparés des schémas LLM)
# ==============================================================================

MeetingStatus = Literal["brouillon", "valide"]
TaskStatus = Literal["a_faire", "en_cours", "terminee"]
N8nSendStatus = Literal["envoye", "echec"]
MeetingOrigin = Literal["import", "enregistrement"]
RecordingStatus = Literal[
    "enregistrement", "en_attente", "transcription", "relecture", "analyse", "termine", "erreur"
]


# --- Décisions (API) ---


class DecisionBase(BaseModel):
    """Attributs de base d'une décision pour l'API."""

    texte: str
    source: str
    a_verifier: bool = False
    raison_verification: Optional[str] = None


class DecisionCreate(DecisionBase):
    """Schéma pour la création manuelle d'une décision."""

    pass


class DecisionUpdate(BaseModel):
    """Schéma pour la mise à jour partielle d'une décision."""

    texte: Optional[str] = None
    source: Optional[str] = None
    a_verifier: Optional[bool] = None
    raison_verification: Optional[str] = None


class DecisionRead(DecisionBase):
    """Schéma de lecture d'une décision persitée."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    meeting_id: int
    # Début du passage cité dans l'enregistrement (s) ; None pour un import texte.
    debut_secondes: Optional[float] = None


# --- Tâches (API) ---


class TaskBase(BaseModel):
    """Attributs de base d'une tâche pour l'API."""

    description: str
    responsable: Optional[str] = None
    echeance_texte: Optional[str] = None
    echeance_date: Optional[date] = None
    statut: TaskStatus = "a_faire"
    source: str
    a_verifier: bool = False
    raison_verification: Optional[str] = None


class TaskCreate(TaskBase):
    """Schéma pour la création d'une tâche."""

    pass


class TaskUpdate(BaseModel):
    """Schéma pour la mise à jour partielle d'une tâche."""

    description: Optional[str] = None
    responsable: Optional[str] = None
    echeance_texte: Optional[str] = None
    echeance_date: Optional[date] = None
    statut: Optional[TaskStatus] = None
    source: Optional[str] = None
    a_verifier: Optional[bool] = None
    raison_verification: Optional[str] = None


class TaskRead(TaskBase):
    """Schéma de lecture d'une tâche persistée."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    meeting_id: int
    calendar_event_id: Optional[str] = None
    debut_secondes: Optional[float] = None


class CalendarEventUpdate(BaseModel):
    """Identifiant d'événement Google Calendar renvoyé par n8n (None pour l'effacer)."""

    model_config = ConfigDict(extra="forbid")

    calendar_event_id: Optional[str] = Field(None, min_length=1, max_length=1024)


# --- Réunions (API) ---


class MeetingBase(BaseModel):
    """Attributs fondamentaux d'une réunion."""

    titre: str
    date_reunion: date


class MeetingCreate(MeetingBase):
    """Schéma pour la création d'une réunion avec sa transcription."""

    transcription: str


class MeetingUpdate(BaseModel):
    """Schéma pour la modification du titre ou du résumé d'une réunion."""

    titre: Optional[str] = None
    resume: Optional[str] = None


class MeetingSummaryRead(MeetingBase):
    """Schéma résumé pour les listes de réunions."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    statut: MeetingStatus
    created_at: datetime
    envoi_n8n_statut: Optional[N8nSendStatus] = None
    envoi_n8n_date: Optional[datetime] = None
    origine: MeetingOrigin = "import"


class MeetingRead(MeetingSummaryRead):
    """Schéma complet incluant le détail des décisions et tâches."""

    model_config = ConfigDict(from_attributes=True)

    transcription: str
    resume: Optional[str] = None
    envoi_n8n_erreur: Optional[str] = None
    decisions: List[DecisionRead] = []
    tasks: List[TaskRead] = []
    points_discutes: List["DiscussionPointRead"] = []
    points_ouverts: List["OpenPointRead"] = []


# --- Contacts (annuaire des responsables) ---

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_name(value: str) -> str:
    """Normalise un nom de contact (espaces superflus) et refuse un nom vide."""
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Le nom ne peut pas être vide.")
    return cleaned


def _clean_email(value: str) -> str:
    """Normalise une adresse e-mail et vérifie sa forme."""
    cleaned = value.strip().lower()
    if not EMAIL_PATTERN.match(cleaned):
        raise ValueError("Adresse e-mail invalide.")
    return cleaned


class ContactCreate(BaseModel):
    """Création d'un contact (nom du responsable tel qu'il apparaît dans les réunions)."""

    model_config = ConfigDict(extra="forbid")

    nom: str = Field(..., max_length=255)
    email: str = Field(..., max_length=320)

    _nom = field_validator("nom")(_clean_name)
    _email = field_validator("email")(_clean_email)


class ContactUpdate(BaseModel):
    """Mise à jour partielle d'un contact."""

    model_config = ConfigDict(extra="forbid")

    nom: Optional[str] = Field(None, max_length=255)
    email: Optional[str] = Field(None, max_length=320)

    @field_validator("nom")
    @classmethod
    def _nom(cls, value: Optional[str]) -> Optional[str]:
        """Normalise le nom s'il est fourni."""
        return None if value is None else _clean_name(value)

    @field_validator("email")
    @classmethod
    def _email(cls, value: Optional[str]) -> Optional[str]:
        """Normalise l'e-mail s'il est fourni."""
        return None if value is None else _clean_email(value)


class ContactRead(BaseModel):
    """Lecture d'un contact."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    nom: str
    email: str


# --- Charge utile envoyée à n8n (données minimales, jamais la transcription) ---


class N8nMeeting(BaseModel):
    """Réunion telle que transmise à n8n."""

    model_config = ConfigDict(extra="forbid")

    id: int
    titre: str
    date_reunion: date


class N8nTask(BaseModel):
    """Tâche telle que transmise à n8n."""

    model_config = ConfigDict(extra="forbid")

    id: int
    description: str
    responsable: Optional[str]
    responsable_email: Optional[str]
    echeance_date: Optional[date]
    echeance_texte: Optional[str]
    statut: TaskStatus
    calendar_event_id: Optional[str]


class N8nPayload(BaseModel):
    """Charge utile du webhook « nouvelles tâches » (réunion validée)."""

    model_config = ConfigDict(extra="forbid")

    evenement: Literal["reunion_validee"] = "reunion_validee"
    reunion: N8nMeeting
    taches: List[N8nTask]


class N8nReminderTask(BaseModel):
    """Tâche ouverte transmise au workflow de rappels quotidiens."""

    model_config = ConfigDict(extra="forbid")

    id: int
    meeting_id: int
    reunion_titre: str
    description: str
    responsable: Optional[str]
    echeance_date: Optional[date]
    statut: TaskStatus


# --- Points discutés et points ouverts (API, phase 4) ---


class DiscussionPointRead(BaseModel):
    """Point discuté persisté, avec horodatage calculé par le code."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    meeting_id: int
    ordre: int
    titre: str
    synthese: str
    source: str
    a_verifier: bool
    raison_verification: Optional[str] = None
    debut_secondes: Optional[float] = None


class DiscussionPointUpdate(BaseModel):
    """Correction ou confirmation d'un point discuté."""

    model_config = ConfigDict(extra="forbid")

    titre: Optional[str] = Field(None, min_length=1)
    synthese: Optional[str] = Field(None, min_length=1)
    source: Optional[str] = Field(None, min_length=1)
    a_verifier: Optional[bool] = None
    raison_verification: Optional[str] = None


class OpenPointRead(BaseModel):
    """Point ouvert persisté."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    meeting_id: int
    ordre: int
    question: str
    source: str
    a_verifier: bool
    raison_verification: Optional[str] = None
    debut_secondes: Optional[float] = None


class OpenPointUpdate(BaseModel):
    """Correction ou confirmation d'un point ouvert."""

    model_config = ConfigDict(extra="forbid")

    question: Optional[str] = Field(None, min_length=1)
    source: Optional[str] = Field(None, min_length=1)
    a_verifier: Optional[bool] = None
    raison_verification: Optional[str] = None


MeetingRead.model_rebuild()


# --- Enregistrements (API, phase 4) ---


class RecordingCreate(BaseModel):
    """Ouverture d'une session d'enregistrement : le consentement est obligatoire."""

    model_config = ConfigDict(extra="forbid")

    titre: str = Field(..., min_length=1, max_length=200)
    date_reunion: date
    consentement: bool = Field(
        ..., description="Tous les participants ont été informés de l'enregistrement."
    )
    mime_type: str = Field(..., min_length=1, max_length=100)

    @field_validator("titre")
    @classmethod
    def _strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Le titre ne peut pas être vide.")
        return cleaned

    @field_validator("consentement")
    @classmethod
    def _require_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError(
                "Le consentement est obligatoire : tous les participants doivent être informés."
            )
        return value


class RecordingFinish(BaseModel):
    """Fin d'enregistrement (durée mesurée côté navigateur, facultative)."""

    model_config = ConfigDict(extra="forbid")

    duree_secondes: Optional[float] = Field(None, ge=0)


class RecordingRead(BaseModel):
    """État d'un enregistrement et de son traitement."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    titre: str
    date_reunion: date
    statut: RecordingStatus
    mime_type: str
    nb_morceaux: int
    taille_octets: int
    duree_secondes: Optional[float] = None
    message_erreur: Optional[str] = None
    audio_supprime: bool
    meeting_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class ChunkList(BaseModel):
    """Index des morceaux déjà reçus (reprise après une coupure)."""

    indices: List[int]


class SegmentRead(BaseModel):
    """Segment de transcription horodaté."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    ordre: int
    debut: float
    fin: float
    locuteur: str
    texte: str


class SegmentUpdate(BaseModel):
    """Correction d'un segment pendant la relecture."""

    model_config = ConfigDict(extra="forbid")

    texte: Optional[str] = Field(None, min_length=1)
    locuteur: Optional[str] = Field(None, min_length=1, max_length=100)

    @field_validator("texte", "locuteur")
    @classmethod
    def _strip(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("La valeur ne peut pas être vide.")
        return cleaned


class SpeakerRename(BaseModel):
    """Renommage global d'un intervenant (« Intervenant 1 » -> « Alice »)."""

    model_config = ConfigDict(extra="forbid")

    ancien: str = Field(..., min_length=1, max_length=100)
    nouveau: str = Field(..., min_length=1, max_length=100)

    @field_validator("ancien", "nouveau")
    @classmethod
    def _strip(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Le nom ne peut pas être vide.")
        if ":" in cleaned:
            raise ValueError("Le nom ne peut pas contenir « : » (format « Nom : texte »).")
        return cleaned


class SpeakerRenameResult(BaseModel):
    """Nombre de segments renommés."""

    segments_modifies: int


class RecordingAnalyze(BaseModel):
    """Lancement de l'analyse : la relecture doit être confirmée explicitement."""

    model_config = ConfigDict(extra="forbid")

    confirmer_relecture: bool

    @field_validator("confirmer_relecture")
    @classmethod
    def _require_review(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Confirmez la relecture de la transcription avant l'analyse.")
        return value
