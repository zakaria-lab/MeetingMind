# Intégration n8n : MeetingMind AI

n8n reste **en local** sur la machine (`npx n8n`, éditeur sur http://localhost:5678).
Deux workflows sont versionnés ici, sans aucun identifiant :

| Fichier | Rôle |
|---|---|
| `workflow-nouvelles-taches.json` | À la validation d'une réunion : un événement Google Calendar « toute la journée » par tâche avec échéance (mis à jour s'il existe déjà), retour de l'identifiant au backend, e-mail Gmail au responsable si son adresse est connue. |
| `workflow-rappels-quotidiens.json` | Chaque jour à 8 h (Africa/Casablanca) : un seul e-mail récapitulatif des tâches en retard ou à échéance sous 3 jours. Aucun e-mail s'il n'y a rien à signaler. |
| `build_workflows.py` | Génère les deux JSON. Modifier ce script puis le relancer plutôt que d'éditer les JSON. |

## Contrainte : tout tourne en local

Un backend hébergé ne peut pas joindre un n8n qui tourne sur cette machine, et inversement.
Pour les démonstrations, **le backend tourne aussi en local**. Si n8n est arrêté, la validation
d'une réunion fonctionne quand même : le statut d'envoi passe à `echec`, et le bouton
« Renvoyer vers n8n » (ou `POST /meetings/{id}/resend`) relance l'envoi.

*Si un jour le backend est hébergé :* exposer n8n par un tunnel (Cloudflare Tunnel, ngrok) ou
héberger n8n, puis mettre à jour `N8N_WEBHOOK_URL` et `MEETINGMIND_API_URL`. Rien n'est implémenté pour cela.

## Ce qui circule

- **Backend → n8n** (`POST /webhook/meetingmind`, en-tête `X-MeetingMind-Secret`) : réunion
  (id, titre, date) et tâches (id, description, responsable, e-mail, `echeance_date`,
  `echeance_texte`, statut, `calendar_event_id`). **Jamais la transcription.**
- **n8n → backend**, avec le même en-tête :
  - `PATCH /tasks/{id}/calendar` : identifiant de l'événement créé ;
  - `GET /n8n/tasks` : tâches ouvertes avec échéance, pour les rappels.

  Ces routes répondent 401 si le secret est absent ou faux.

## Mise en place (étapes manuelles dans n8n)

### 1. Backend

Dans le `.env` de la racine :

```ini
N8N_WEBHOOK_URL=http://localhost:5678/webhook/meetingmind
N8N_SHARED_SECRET=<une longue valeur aléatoire>
```

Pour générer un secret :

```powershell
.\backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

L'API refuse de démarrer si `N8N_WEBHOOK_URL` est défini sans `N8N_SHARED_SECRET`.
Les e-mails des responsables se gèrent dans l'application (page **Paramètres → Contacts**).

### 2. Lancer n8n

```powershell
npx n8n
```

Facultatif : si le backend n'est pas sur `http://127.0.0.1:8000`, lancer n8n avec
`MEETINGMIND_API_URL` (et `MEETINGMIND_RECAP_EMAIL` pour les rappels). Si votre version de n8n bloque l'accès
aux variables d'environnement dans les nœuds, modifiez directement la valeur par défaut au début
des nœuds Code « Une ligne par tâche » et « Configuration ».

### 3. Créer les credentials (une seule fois)

Menu **Credentials → Add credential** :

1. **Header Auth**, nommé `MeetingMind - Secret` : *Name* = `X-MeetingMind-Secret`, *Value* = la valeur de `N8N_SHARED_SECRET`.
2. **Google Calendar OAuth2 API** : se connecter avec le compte Google de démonstration.
3. **Gmail OAuth2** : même compte.

En mode « Test » de Google Cloud, l'autorisation OAuth **expire environ tous les 7 jours** :
reconnecter les deux credentials Google avant chaque démonstration.

### 4. Importer les workflows

**Workflows → Import from File**, pour chacun des deux fichiers JSON, puis dans chaque nœud qui l'exige :

| Nœud | Credential à choisir |
|---|---|
| Webhook MeetingMind | Header Auth `MeetingMind - Secret` |
| Retour de l'identifiant / Tâches ouvertes | *Generic → Header Auth* `MeetingMind - Secret` |
| Mettre à jour / Créer l'événement | Google Calendar |
| E-mail au responsable / E-mail récapitulatif | Gmail |

Dans « Configuration » (rappels), remplacer l'adresse du récapitulatif si `MEETINGMIND_RECAP_EMAIL` n'est pas défini.
Vérifier que le fuseau du workflow est `Africa/Casablanca` (**Settings** du workflow).

### 5. Activer

Activer les deux workflows (interrupteur **Active**). Le webhook de production est alors
`http://localhost:5678/webhook/meetingmind` (l'URL `/webhook-test/...` ne sert qu'en mode test de l'éditeur).

## Test de bout en bout (à faire après la mise en place)

Utiliser des adresses Gmail `+alias` (ex. `vous+bob@gmail.com`) pour les contacts.

1. Dans **Paramètres → Contacts**, ajouter `Bob` → `vous+bob@gmail.com`.
2. Importer une réunion dont une tâche est attribuée à Bob avec une échéance, corriger les éléments « à vérifier », puis **Valider**.
3. Attendu : statut d'envoi `envoye` sur la réunion ; dans n8n, une exécution réussie ; un événement
   « toute la journée » dans Google Calendar à la date d'échéance ; un e-mail reçu sur `vous+bob@gmail.com`.
4. Vérifier que l'identifiant est enregistré :

   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/meetings/<id>
   ```

   Chaque tâche avec échéance doit avoir un `calendar_event_id`.
5. Modifier l'échéance de la tâche, puis **Renvoyer vers n8n** : l'événement existant est **déplacé** (aucun doublon dans l'agenda).
6. Arrêter n8n, valider une autre réunion : la validation réussit, le statut d'envoi passe à `echec` ;
   relancer n8n puis **Renvoyer** : le statut repasse à `envoye`.
7. Rappels : exécuter manuellement « MeetingMind - Rappels quotidiens » (**Execute workflow**) avec une tâche
   en retard : un seul e-mail récapitulatif arrive ; sans tâche concernée, aucune exécution n'envoie d'e-mail.

Remarque : chaque envoi (validation ou renvoi) renvoie aussi l'e-mail au responsable. L'agenda, lui, n'a pas de doublon.
