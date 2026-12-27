"""Configuration de l'application chargée depuis l'environnement."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Racine du dépôt (le dossier qui contient backend/ et frontend/).
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# URLs par défaut : le Postgres local lancé par docker-compose.yml.
DEFAULT_DATABASE_URL = "postgresql+psycopg://meetingmind:meetingmind@localhost:55432/meetingmind"
DEFAULT_TEST_DATABASE_URL = (
    "postgresql+psycopg://meetingmind:meetingmind@localhost:55432/meetingmind_test"
)


class Settings(BaseSettings):
    """Paramètres globaux de l'application."""

    model_config = SettingsConfigDict(
        # Le .env de la racine est lu quel que soit le dossier de lancement
        # (backend/ pour uvicorn, racine pour evaluation/) ; un .env du
        # dossier courant, s'il existe, reste prioritaire.
        env_file=(PROJECT_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    LLM_PROVIDER: str = "gemini"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "gemini-1.5-flash"

    # Base de données : URL SQLAlchemy avec le pilote psycopg (v3).
    # Supabase : ajouter « ?sslmode=require ».
    DATABASE_URL: str = DEFAULT_DATABASE_URL
    # À activer uniquement derrière le pooler Supabase en mode transaction
    # (port 6543), qui ne prend pas en charge les requêtes préparées.
    DB_DISABLE_PREPARED_STATEMENTS: bool = False
    # Base dédiée aux tests (jamais la base de développement ou de production).
    TEST_DATABASE_URL: str = DEFAULT_TEST_DATABASE_URL

    # --- Authentification (Supabase Auth) ---
    # false : mode local sans authentification (développement, démonstrations).
    AUTH_ENABLED: bool = False
    # URL du projet, ex. https://<PROJECT_REF>.supabase.co (émetteur des jetons
    # et adresse des clés publiques JWKS).
    SUPABASE_URL: str = ""
    # Secret JWT historique (HS256). Uniquement pour un projet qui n'a pas
    # encore migré vers les clés de signature asymétriques ; sinon, laisser vide.
    SUPABASE_JWT_SECRET: str = ""

    # --- Intégration n8n (local, http://localhost:5678) ---
    # URL du webhook de production du workflow « Nouvelles tâches ».
    # Vide : intégration désactivée, la validation fonctionne sans envoi.
    N8N_WEBHOOK_URL: str = ""
    # Secret partagé, envoyé dans l'en-tête X-MeetingMind-Secret (dans les deux sens).
    N8N_SHARED_SECRET: str = ""
    # Délai maximal d'un appel au webhook, en secondes.
    N8N_TIMEOUT_SECONDS: float = 10.0

    # --- CORS ---
    # Origines autorisées à appeler l'API, séparées par des virgules. En
    # production, ajouter l'URL de l'interface (Azure Static Web Apps).
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    def cors_origins_list(self) -> list[str]:
        """Origines CORS sous forme de liste (espaces et entrées vides ignorés)."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    # --- Extraction ---
    # Version du prompt (backend/app/prompts/extraction_<version>.md). v3 reste la
    # version par défaut ; v4 (points discutés et points ouverts) ne doit être
    # adoptée qu'après comparaison chiffrée avec v3 (evaluation/evaluate.py).
    EXTRACTION_PROMPT_VERSION: str = "v3"

    # --- Enregistrement et transcription (phase 4) ---
    # Dossier des morceaux audio (ignoré par Git). Relatif à la racine du dépôt.
    RECORDINGS_DIR: str = "backend/storage/recordings"
    # Taille maximale d'un morceau et d'un enregistrement complet.
    RECORDING_MAX_CHUNK_BYTES: int = 10 * 1024 * 1024
    RECORDING_MAX_TOTAL_BYTES: int = 400 * 1024 * 1024
    # false (défaut) : l'audio est supprimé dès que la transcription est terminée.
    RECORDING_KEEP_AUDIO: bool = False
    # « faster_whisper » (local) ou « mock » (tests, démonstration sans modèle).
    TRANSCRIBER: str = "faster_whisper"
    # Nom de modèle ou dossier local (relatif à la racine du dépôt).
    WHISPER_MODEL: str = "models/faster-whisper-large-v3-turbo"
    WHISPER_DEVICE: str = "cpu"
    WHISPER_COMPUTE_TYPE: str = "int8"
    WHISPER_THREADS: int = 8
    WHISPER_BEAM_SIZE: int = 5
    WHISPER_LANGUAGE: str = "fr"
    # Réglages anti-hallucination mesurés en phase 3 (texte inventé sur les silences).
    WHISPER_STRICT: bool = True
    # true : aucun téléchargement de modèle (réseau lent, confidentialité).
    WHISPER_LOCAL_ONLY: bool = True


def resolve_project_path(value: str) -> Path:
    """Chemin absolu : tel quel s'il est absolu, sinon relatif à la racine du dépôt."""
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


settings = Settings()
