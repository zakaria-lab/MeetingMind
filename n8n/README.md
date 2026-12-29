# Intégration n8n : MeetingMind AI

n8n tourne de deux façons :

- **hébergé sur Azure** (depuis le 2026-12-29), pour l'API Azure et les démonstrations :
  `https://meetingmind-n8n-clkjv.azurewebsites.net` (voir « Instance hébergée sur Azure ») ;
- **en local** pour le développement (`npx n8n`, éditeur sur http://localhost:5678), avec l'API locale.

Deux workflows sont versionnés ici, sans aucun identifiant :

| Fichier | Rôle |
|---|---|
| `workflow-nouvelles-taches.json` | À la validation d'une réunion : un événement Google Calendar « toute la journée » par tâche avec échéance (mis à jour s'il existe déjà), retour de l'identifiant au backend, e-mail Gmail au responsable si son adresse est connue. |
| `workflow-rappels-quotidiens.json` | Chaque jour à 8 h (Africa/Casablanca) : un seul e-mail récapitulatif des tâches en retard ou à échéance sous 3 jours. Aucun e-mail s'il n'y a rien à signaler. |
| `build_workflows.py` | Génère les deux JSON. Modifier ce script puis le relancer plutôt que d'éditer les JSON. |

## Contrainte : n8n et l'API doivent se joindre

Un backend hébergé ne peut pas joindre un n8n qui tourne sur cette machine, et inversement.
On associe donc **API Azure ↔ n8n Azure** et **API locale ↔ n8n local**. Si n8n est arrêté, la validation
d'une réunion fonctionne quand même : le statut d'envoi passe à `echec`, et le bouton
« Renvoyer vers n8n » (ou `POST /meetings/{id}/resend`) relance l'envoi.

*Solution de secours :* si l'instance Azure est indisponible, le n8n local peut être relié à l'API
Azure par un tunnel Cloudflare (voir « Secours : tunnel Cloudflare » plus bas).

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

## Instance hébergée sur Azure

| Élément | Valeur |
|---|---|
| Web app | `meetingmind-n8n-clkjv` (groupe `rg-meetingmind`), même plan `plan-meetingmind` (B1 Linux) que l'API : **aucun coût en plus** |
| Image | `n8nio/n8n:2.22.6` (version figée, identique au n8n local) |
| Éditeur | `https://meetingmind-n8n-clkjv.azurewebsites.net` (HTTPS imposé, TLS 1.2 minimum, FTP désactivé) |
| Webhook de production | `https://meetingmind-n8n-clkjv.azurewebsites.net/webhook/meetingmind` |
| Données | SQLite dans `/home/n8n/.n8n`, sur le stockage persistant de l'App Service (`WEBSITES_ENABLE_APP_SERVICE_STORAGE=true`) : workflows et credentials survivent aux redémarrages |
| Chiffrement des credentials | `N8N_ENCRYPTION_KEY` aléatoire, générée au déploiement, stockée seulement dans l'App Service (ne pas la changer : les credentials deviendraient illisibles) |
| Always On | activé : le déclencheur des rappels de 8 h tourne même sans visite |
| Variables | `MEETINGMIND_API_URL` = l'API Azure, `GENERIC_TIMEZONE`/`TZ` = `Africa/Casablanca`, `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`, télémétrie n8n désactivée |

### Mise en route (étapes manuelles, une seule fois)

1. **Créer le compte propriétaire tout de suite** : ouvrir l'éditeur, saisir e-mail et mot de passe.
   Tant que ce compte n'existe pas, la première personne qui ouvre la page peut le créer.
2. **Google Cloud Console** → *APIs et services* → *Identifiants* → le client OAuth utilisé par n8n →
   *URI de redirection autorisés* : ajouter
   `https://meetingmind-n8n-clkjv.azurewebsites.net/rest/oauth2-credential/callback`
   (garder l'URI `localhost` pour le n8n local).
3. Dans n8n hébergé : créer les trois credentials (§ 3 ci-dessus), importer les deux workflows (§ 4),
   choisir les credentials dans chaque nœud, puis **activer** les deux workflows.
   Dans « Configuration » (rappels), mettre l'adresse du récapitulatif.
4. **API Azure** (portail → `meetingmind-api-clkjv` → *Variables d'environnement*) :
   - `N8N_SHARED_SECRET` = la même valeur que le credential `MeetingMind - Secret` ;
   - `N8N_WEBHOOK_URL` = `https://meetingmind-n8n-clkjv.azurewebsites.net/webhook/meetingmind`.

   Ajouter le secret **avant ou en même temps** que l'URL : l'API refuse de démarrer avec une URL sans secret.
   *Fait le 2026-12-29 ; vérifié : webhook sans secret → 403, avec le secret → 200 ; `GET /n8n/tasks`
   avec le secret → 200, avec un faux secret → 401.* Les tests de fumée du pipeline vérifient à chaque
   déploiement que n8n est prêt et que le webhook refuse un appel sans secret.
5. Faire le test de bout en bout ci-dessus depuis `https://meetingmind-clkjv.azurewebsites.net`
   (dans l'étape 4, remplacer `http://127.0.0.1:8000` par l'URL de l'API Azure, avec un jeton).

Avant chaque démonstration : reconnecter les credentials Google si l'autorisation a expiré (mode Test,
environ 7 jours), et vérifier que les deux workflows sont actifs.

Limites : la mémoire du plan B1 (1,75 Go) est partagée par l'API, l'interface et n8n, ce qui suffit
pour une démonstration. SQLite sur le stockage réseau de l'App Service est lent au premier démarrage
(environ 1 minute pour créer la base) ; pour un usage réel, passer n8n sur PostgreSQL (`DB_TYPE=postgresdb`).

## Secours : tunnel Cloudflare vers le n8n local

Solution de secours si l'instance Azure n'est pas utilisable. Le script `scripts/demo-n8n-tunnel.ps1` relie les deux pour la durée de la démonstration :

1. il lance n8n avec `MEETINGMIND_API_URL` = l'API Azure (retour des identifiants d'événements) ;
2. il ouvre un tunnel Cloudflare rapide (`https://<aléatoire>.trycloudflare.com`, sans compte)
   vers `http://localhost:5678` ;
3. il écrit `N8N_WEBHOOK_URL` sur l'App Service (l'API redémarre, environ 1 minute) ;
4. à l'arrêt (Ctrl+C), il remet la valeur précédente de `N8N_WEBHOOK_URL` (le n8n hébergé) ;
   si elle était absente, il retire le paramètre.

### Une seule fois

- Installer le client du tunnel : `winget install -e --id Cloudflare.cloudflared`.
- Ajouter **`N8N_SHARED_SECRET`** sur l'App Service (portail Azure → `meetingmind-api-clkjv` →
  *Variables d'environnement*), avec **la même valeur** que le credential n8n `MeetingMind - Secret`
  (celle de votre `.env` local). Le script refuse de démarrer sans elle.
- `az login` (Azure CLI) sur le compte Azure for Students.

### Avant chaque démonstration

1. Arrêter tout n8n déjà lancé (le script le relance avec les bonnes variables).
2. Lancer `.\scripts\demo-n8n-tunnel.ps1` et attendre « Prêt ».
3. Dans n8n (http://localhost:5678) : reconnecter les credentials Google si l'autorisation a
   expiré (mode Test, environ 7 jours) et vérifier que le workflow « Nouvelles tâches » est **actif**.
4. Attendre environ 1 minute (redémarrage de l'API), puis valider une réunion sur
   `https://meetingmind-clkjv.azurewebsites.net` : événements créés, e-mails envoyés, identifiants
   enregistrés (colonne `calendar_event_id`), et une re-validation met à jour sans doublon.

Limites : l'adresse du tunnel change à chaque lancement (le script met Azure à jour) ; le PC et
n8n doivent rester allumés pendant la démonstration ; le workflow de rappels quotidiens ne tourne
que lorsque n8n est lancé. Si le tunnel tombe, la validation fonctionne toujours (statut `echec`,
bouton « Renvoyer vers n8n »).
