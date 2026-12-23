"""Génère les workflows n8n de MeetingMind AI (fichiers JSON importables).

Usage : python n8n/build_workflows.py

Les fichiers ne contiennent aucun identifiant (credentials, secrets, adresses
réelles) : les credentials se choisissent dans l'éditeur n8n après import.
Régénérer après toute modification plutôt que d'éditer les JSON à la main.
"""

import json
from pathlib import Path
import uuid

HERE = Path(__file__).resolve().parent
TIMEZONE = "Africa/Casablanca"
NAMESPACE = uuid.UUID("6f1c2d3e-4b5a-4c6d-8e7f-90a1b2c3d4e5")

# URL du backend lue dans la variable d'environnement n8n MEETINGMIND_API_URL
# si n8n l'autorise ; sinon valeur par défaut (backend local).
API_URL_JS = """let apiUrl = 'http://127.0.0.1:8000';
try {
  if ($env.MEETINGMIND_API_URL) apiUrl = $env.MEETINGMIND_API_URL;
} catch (e) {
  // Accès aux variables d'environnement bloqué par n8n : valeur par défaut.
}
apiUrl = apiUrl.replace(/\\/+$/, '');"""


def node_id(name: str) -> str:
    """Identifiant de nœud stable (même valeur à chaque génération)."""
    return str(uuid.uuid5(NAMESPACE, name))


def node(name: str, node_type: str, version: float, position: list, parameters: dict, **extra) -> dict:
    """Construit un nœud n8n."""
    return {
        "parameters": parameters,
        "id": node_id(name),
        "name": name,
        "type": node_type,
        "typeVersion": version,
        "position": position,
        **extra,
    }


def if_not_empty(name: str, position: list, expression: str) -> dict:
    """Nœud If : vrai si l'expression donne une chaîne non vide."""
    return node(
        name,
        "n8n-nodes-base.if",
        2,
        position,
        {
            "conditions": {
                "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
                "conditions": [
                    {
                        "id": node_id(name + "-condition"),
                        "leftValue": expression,
                        "rightValue": "",
                        "operator": {"type": "string", "operation": "notEmpty", "singleValue": True},
                    }
                ],
                "combinator": "and",
            },
            "options": {},
        },
    )


def link(*targets: str) -> dict:
    """Sortie principale vers un ou plusieurs nœuds."""
    return {"main": [[{"node": t, "type": "main", "index": 0} for t in targets]]}


def branches(true_target: list, false_target: list) -> dict:
    """Sorties vrai / faux d'un nœud If."""
    def out(targets: list) -> list:
        return [{"node": t, "type": "main", "index": 0} for t in targets]

    return {"main": [out(true_target), out(false_target)]}


def header_auth_request(name: str, position: list, method: str, url: str, **parameters) -> dict:
    """Nœud HTTP Request authentifié par en-tête (credential « MeetingMind - Secret »)."""
    return node(
        name,
        "n8n-nodes-base.httpRequest",
        4.2,
        position,
        {
            "method": method,
            "url": url,
            "authentication": "genericCredentialType",
            "genericAuthType": "httpHeaderAuth",
            "options": {"timeout": 10000},
            **parameters,
        },
    )


# ==============================================================================
# Workflow 1 : Nouvelles tâches (agenda + e-mail au responsable)
# ==============================================================================

SPLIT_JS = API_URL_JS + """

// Une ligne par tâche non terminée. Fin d'un événement « toute la journée » :
// exclusive, donc échéance + 1 jour.
const body = $input.first().json.body || {};
const reunion = body.reunion || {};
const lendemain = (iso) => {
  const d = new Date(iso + 'T00:00:00Z');
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
};

return (body.taches || [])
  .filter((t) => t.statut !== 'terminee')
  .map((t) => ({
    json: {
      ...t,
      echeance_fin: t.echeance_date ? lendemain(t.echeance_date) : null,
      reunion_id: reunion.id,
      reunion_titre: reunion.titre,
      reunion_date: reunion.date_reunion,
      api_url: apiUrl,
    },
  }));"""

EVENT_SUMMARY = "={{ $json.description }}"
EVENT_DESCRIPTION = (
    "=Tâche issue de la réunion « {{ $json.reunion_titre }} » du {{ $json.reunion_date }}.\n"
    "Responsable : {{ $json.responsable || 'non attribué' }}\n"
    "Échéance indiquée : {{ $json.echeance_texte || '-' }}\n"
    "(MeetingMind AI, tâche #{{ $json.id }})"
)
CALENDAR = {"__rl": True, "value": "primary", "mode": "id"}
TASK_REF = "$('Une ligne par tâche').item.json"

nouvelles_taches = {
    "name": "MeetingMind - Nouvelles tâches",
    "nodes": [
        node(
            "Webhook MeetingMind",
            "n8n-nodes-base.webhook",
            2,
            [0, 300],
            {
                "httpMethod": "POST",
                "path": "meetingmind",
                # Vérification du secret : credential « Header Auth »
                # (nom X-MeetingMind-Secret) à choisir dans l'éditeur.
                "authentication": "headerAuth",
                "responseMode": "onReceived",
                "options": {},
            },
            webhookId=node_id("webhook-meetingmind"),
        ),
        node(
            "Une ligne par tâche",
            "n8n-nodes-base.code",
            2,
            [220, 300],
            {"mode": "runOnceForAllItems", "jsCode": SPLIT_JS},
        ),
        if_not_empty("Échéance présente ?", [440, 160], "={{ $json.echeance_date }}"),
        if_not_empty("Événement existant ?", [660, 160], "={{ $json.calendar_event_id }}"),
        node(
            "Mettre à jour l'événement",
            "n8n-nodes-base.googleCalendar",
            1.3,
            [900, 60],
            {
                "operation": "update",
                "calendar": CALENDAR,
                "eventId": "={{ $json.calendar_event_id }}",
                "updateFields": {
                    "allday": "yes",
                    "start": "={{ $json.echeance_date }}",
                    "end": "={{ $json.echeance_fin }}",
                    "summary": EVENT_SUMMARY,
                    "description": EVENT_DESCRIPTION,
                },
            },
        ),
        node(
            "Créer l'événement",
            "n8n-nodes-base.googleCalendar",
            1.3,
            [900, 260],
            {
                "calendar": CALENDAR,
                "start": "={{ $json.echeance_date }}",
                "end": "={{ $json.echeance_fin }}",
                "additionalFields": {
                    "allday": "yes",
                    "summary": EVENT_SUMMARY,
                    "description": EVENT_DESCRIPTION,
                },
            },
        ),
        header_auth_request(
            "Retour de l'identifiant",
            [1140, 160],
            "PATCH",
            f"={{{{ {TASK_REF}.api_url }}}}/tasks/{{{{ {TASK_REF}.id }}}}/calendar",
            sendBody=True,
            specifyBody="json",
            jsonBody="={{ JSON.stringify({ calendar_event_id: $json.id }) }}",
        ),
        if_not_empty("E-mail présent ?", [440, 460], "={{ $json.responsable_email }}"),
        node(
            "E-mail au responsable",
            "n8n-nodes-base.gmail",
            2.1,
            [660, 460],
            {
                "sendTo": "={{ $json.responsable_email }}",
                "subject": "=[MeetingMind] Nouvelle tâche : {{ $json.description }}",
                "emailType": "text",
                "message": (
                    "=Bonjour {{ $json.responsable }},\n\n"
                    "Une tâche vous a été attribuée lors de la réunion « {{ $json.reunion_titre }} » "
                    "du {{ $json.reunion_date }} :\n\n"
                    "- {{ $json.description }}\n"
                    "- Échéance : {{ $json.echeance_date || $json.echeance_texte || 'non précisée' }}\n\n"
                    "Message envoyé automatiquement par MeetingMind AI."
                ),
                "options": {"appendAttribution": False},
            },
        ),
    ],
    "connections": {
        "Webhook MeetingMind": link("Une ligne par tâche"),
        "Une ligne par tâche": link("Échéance présente ?", "E-mail présent ?"),
        "Échéance présente ?": branches(["Événement existant ?"], []),
        "Événement existant ?": branches(["Mettre à jour l'événement"], ["Créer l'événement"]),
        "Mettre à jour l'événement": link("Retour de l'identifiant"),
        "Créer l'événement": link("Retour de l'identifiant"),
        "E-mail présent ?": branches(["E-mail au responsable"], []),
    },
    "pinData": {},
    "settings": {"executionOrder": "v1", "timezone": TIMEZONE},
    "active": False,
}


# ==============================================================================
# Workflow 2 : Rappels quotidiens (8 h, Africa/Casablanca)
# ==============================================================================

CONFIG_JS = API_URL_JS + """

// Destinataire du récapitulatif : variable MEETINGMIND_RECAP_EMAIL si n8n
// l'autorise, sinon remplacer l'adresse ci-dessous.
let recapEmail = 'votre.adresse+meetingmind@gmail.com';
try {
  if ($env.MEETINGMIND_RECAP_EMAIL) recapEmail = $env.MEETINGMIND_RECAP_EMAIL;
} catch (e) {
  // Accès aux variables d'environnement bloqué par n8n.
}
return [{ json: { api_url: apiUrl, recap_email: recapEmail } }];"""

DIGEST_JS = """// Tâches non terminées en retard ou à échéance sous 3 jours ; rien à signaler :
// aucune sortie, donc aucun e-mail.
const config = $('Configuration').first().json;
const today = $now.setZone('Africa/Casablanca').startOf('day');
const limit = today.plus({ days: 3 });

const lignes = (t) => `- ${t.description} (${t.responsable || 'sans responsable'}, ` +
  `échéance ${t.echeance_date}, réunion « ${t.reunion_titre} »)`;

const tasks = $input.all().map((item) => item.json).filter((t) => t && t.echeance_date);
const enRetard = [];
const bientot = [];
for (const t of tasks) {
  if (t.statut === 'terminee') continue;
  const d = DateTime.fromISO(t.echeance_date, { zone: 'Africa/Casablanca' });
  if (d < today) enRetard.push(t);
  else if (d <= limit) bientot.push(t);
}

if (enRetard.length === 0 && bientot.length === 0) return [];

const parties = [];
if (enRetard.length) parties.push(`En retard (${enRetard.length}) :\\n` + enRetard.map(lignes).join('\\n'));
if (bientot.length) parties.push(`Échéance sous 3 jours (${bientot.length}) :\\n` + bientot.map(lignes).join('\\n'));

return [{
  json: {
    to: config.recap_email,
    subject: `[MeetingMind] ${enRetard.length} en retard, ${bientot.length} à échéance proche`,
    text: `Bonjour,\\n\\n${parties.join('\\n\\n')}\\n\\nRécapitulatif envoyé automatiquement par MeetingMind AI.`,
  },
}];"""

rappels = {
    "name": "MeetingMind - Rappels quotidiens",
    "nodes": [
        node(
            "Chaque jour à 8 h",
            "n8n-nodes-base.scheduleTrigger",
            1.2,
            [0, 300],
            {"rule": {"interval": [{"field": "days", "triggerAtHour": 8}]}},
        ),
        node(
            "Configuration",
            "n8n-nodes-base.code",
            2,
            [220, 300],
            {"mode": "runOnceForAllItems", "jsCode": CONFIG_JS},
        ),
        header_auth_request(
            "Tâches ouvertes",
            [440, 300],
            "GET",
            "={{ $json.api_url }}/n8n/tasks",
        ),
        node(
            "Filtrer et composer",
            "n8n-nodes-base.code",
            2,
            [660, 300],
            {"mode": "runOnceForAllItems", "jsCode": DIGEST_JS},
        ),
        node(
            "E-mail récapitulatif",
            "n8n-nodes-base.gmail",
            2.1,
            [880, 300],
            {
                "sendTo": "={{ $json.to }}",
                "subject": "={{ $json.subject }}",
                "emailType": "text",
                "message": "={{ $json.text }}",
                "options": {"appendAttribution": False},
            },
        ),
    ],
    "connections": {
        "Chaque jour à 8 h": link("Configuration"),
        "Configuration": link("Tâches ouvertes"),
        "Tâches ouvertes": link("Filtrer et composer"),
        "Filtrer et composer": link("E-mail récapitulatif"),
    },
    "pinData": {},
    "settings": {"executionOrder": "v1", "timezone": TIMEZONE},
    "active": False,
}


def main() -> None:
    """Écrit les deux fichiers JSON à côté de ce script."""
    for filename, workflow in (
        ("workflow-nouvelles-taches.json", nouvelles_taches),
        ("workflow-rappels-quotidiens.json", rappels),
    ):
        path = HERE / filename
        path.write_text(json.dumps(workflow, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Écrit : {path.name}")


if __name__ == "__main__":
    main()
