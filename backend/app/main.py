"""Point d'entrée principal de l'API FastAPI pour MeetingMind AI."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from app.auth import check_auth_settings
from app.config import settings
from app.routers import contacts, integrations, meetings, n8n, recordings, tasks
from app.services.n8n import check_n8n_settings

# Configuration incohérente (authentification ou n8n incomplets) : arrêt immédiat.
check_auth_settings()
check_n8n_settings()

# Le schéma de base n'est plus créé au démarrage (fin de create_all) :
# il est appliqué par les migrations Alembic (`alembic upgrade head`).
app = FastAPI(
    title="MeetingMind AI",
    description="API de transformation de transcriptions de réunions en comptes rendus structurés.",
    version="0.1.0",
)

# CORS : origines de l'interface (Vite en local, Static Web Apps en production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(meetings.router)
app.include_router(tasks.router)
app.include_router(contacts.router)
app.include_router(n8n.router)
app.include_router(integrations.router)
app.include_router(recordings.router)

# Métriques Prometheus (/metrics) : trafic HTTP et métriques métier de app.metrics.
# Aucune donnée de réunion n'y figure (compteurs et durées uniquement).
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.get("/health")
def health_check() -> dict[str, str]:
    """Vérifie la disponibilité du service backend.

    Returns:
        dict[str, str]: Dictionnaire indiquant le statut opérationnel.
    """
    return {"status": "ok"}
