"""Contrôles statiques des workflows n8n versionnés dans n8n/.

Vérifie qu'ils sont importables (JSON valide, connexions cohérentes), qu'ils
ne contiennent aucun identifiant, et qu'ils respectent le contrat du backend.
"""

import json
from pathlib import Path

import pytest

N8N_DIR = Path(__file__).resolve().parent.parent.parent / "n8n"
WORKFLOW_FILES = ["workflow-nouvelles-taches.json", "workflow-rappels-quotidiens.json"]


def _load(filename: str) -> dict:
    """Charge un workflow."""
    return json.loads((N8N_DIR / filename).read_text(encoding="utf-8"))


def _nodes_by_name(workflow: dict) -> dict:
    """Index des nœuds par nom."""
    return {node["name"]: node for node in workflow["nodes"]}


@pytest.mark.parametrize("filename", WORKFLOW_FILES)
def test_workflow_structure_is_consistent(filename: str) -> None:
    """Noms et identifiants uniques, connexions vers des nœuds existants, fuseau Casablanca."""
    workflow = _load(filename)
    nodes = _nodes_by_name(workflow)
    assert len(nodes) == len(workflow["nodes"])
    assert len({n["id"] for n in workflow["nodes"]}) == len(workflow["nodes"])
    for source, outputs in workflow["connections"].items():
        assert source in nodes
        for branch in outputs["main"]:
            for target in branch:
                assert target["node"] in nodes
    assert workflow["settings"]["timezone"] == "Africa/Casablanca"
    assert workflow["active"] is False


@pytest.mark.parametrize("filename", WORKFLOW_FILES)
def test_workflow_contains_no_credentials_or_secrets(filename: str) -> None:
    """Aucun credential ni secret dans les fichiers versionnés."""
    raw = (N8N_DIR / filename).read_text(encoding="utf-8")
    workflow = json.loads(raw)
    assert all("credentials" not in node for node in workflow["nodes"])
    for forbidden in ("transcription", "apiKey", "password", "Bearer "):
        assert forbidden not in raw


def test_new_tasks_webhook_contract() -> None:
    """Webhook POST /meetingmind protégé par en-tête, mise à jour ou création, retour d'identifiant."""
    nodes = _nodes_by_name(_load("workflow-nouvelles-taches.json"))
    webhook = nodes["Webhook MeetingMind"]["parameters"]
    assert webhook["httpMethod"] == "POST"
    assert webhook["path"] == "meetingmind"
    assert webhook["authentication"] == "headerAuth"

    assert nodes["Mettre à jour l'événement"]["parameters"]["operation"] == "update"
    assert (
        "calendar_event_id"
        in nodes["Événement existant ?"]["parameters"]["conditions"]["conditions"][0]["leftValue"]
    )

    callback = nodes["Retour de l'identifiant"]["parameters"]
    assert callback["method"] == "PATCH"
    assert callback["url"].endswith("/calendar")
    assert callback["genericAuthType"] == "httpHeaderAuth"

    assert "responsable_email" in nodes["E-mail au responsable"]["parameters"]["sendTo"]


def test_new_tasks_all_day_event_uses_exclusive_end() -> None:
    """Événement « toute la journée » : fin = échéance + 1 jour (calculée dans le nœud Code)."""
    nodes = _nodes_by_name(_load("workflow-nouvelles-taches.json"))
    assert "echeance_fin" in nodes["Créer l'événement"]["parameters"]["end"]
    assert nodes["Créer l'événement"]["parameters"]["additionalFields"]["allday"] == "yes"
    assert "setUTCDate(d.getUTCDate() + 1)" in nodes["Une ligne par tâche"]["parameters"]["jsCode"]


def test_daily_reminders_contract() -> None:
    """Déclenchement à 8 h, lecture de /n8n/tasks avec le secret, un seul e-mail récapitulatif."""
    nodes = _nodes_by_name(_load("workflow-rappels-quotidiens.json"))
    rule = nodes["Chaque jour à 8 h"]["parameters"]["rule"]["interval"][0]
    assert rule["triggerAtHour"] == 8
    request = nodes["Tâches ouvertes"]["parameters"]
    assert request["method"] == "GET"
    assert request["url"].endswith("/n8n/tasks")
    assert request["genericAuthType"] == "httpHeaderAuth"
    digest = nodes["Filtrer et composer"]["parameters"]["jsCode"]
    assert "days: 3" in digest
    assert "return [];" in digest  # rien à signaler : aucun e-mail
