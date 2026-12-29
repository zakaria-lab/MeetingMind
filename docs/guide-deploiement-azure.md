# Guide de déploiement MLOps sur Azure : MeetingMind AI

Ce guide décrit comment déployer MeetingMind AI sur **Microsoft Azure**. Le déploiement suit une chaîne **GitHub Actions** complète :
- qualité du code ;
- tests ;
- **SonarQube** ;
- sélection du modèle **champion** avec **MLflow** ;
- tests de charge **JMeter** ;
- déploiement ;
- tests de fumée ;
- supervision **Prometheus + Grafana**.

Il reprend la structure du TP de référence `iris-mlops/` : mêmes jobs, mêmes portes de validation, même cible Azure App Service. Il l'adapte aux particularités de MeetingMind : PostgreSQL, LLM à quota, Whisper, n8n local.

> **Statut (2026-12-27)** : les fichiers sont créés dans le dépôt et les ressources Azure existent. Le guide ci-dessous garde la démarche générale ; l'**état réel** est résumé ici et prime sur le reste du texte.

### État réel du déploiement

| Élément | Valeur |
|---|---|
| Abonnement | Azure for Students. Régions autorisées par stratégie : belgiumcentral, denmarkeast, canadacentral, **spaincentral**, austriaeast |
| Groupe de ressources | `rg-meetingmind` (Espagne Centre) |
| Plan | `plan-meetingmind`, Linux, **B1** (partagé par les deux applications) |
| API | `meetingmind-api-clkjv` → https://meetingmind-api-clkjv.azurewebsites.net (Python 3.12) |
| Interface | `meetingmind-clkjv` → https://meetingmind-clkjv.azurewebsites.net (Node 24, `pm2 serve --spa`) : remplace Static Web Apps, absent des régions autorisées |
| Connexion GitHub → Azure | identité managée `id-github-meetingmind`, identifiants fédérés `repo:zakaria-lab/MeetingMind:environment:production` et `repo:zakaria-lab@73137187/MeetingMind@1509080747:environment:production` (nouveau format de sujet envoyé par GitHub, avec les identifiants immuables du compte et du dépôt ; sans lui, erreur `AADSTS700213`), rôle Contributeur sur `rg-meetingmind` |
| Champion | prompt **v3** (F1 moyen 0,972 contre 0,957 pour v4), seuil 0,90 ; transcripteur `large-v3-turbo` (local) |
| Whisper sur Azure | simulé (`TRANSCRIBER=mock`) : l'audio ne quitte pas la machine |
| SonarQube | SonarQube Cloud (`sonar-project.properties`) |

Variables GitHub à créer (*Settings → Secrets and variables → Actions → Variables*) : `AZURE_RESOURCE_GROUP`, `AZURE_WEBAPP_NAME`, `AZURE_WEBAPP_URL`, `AZURE_FRONTEND_NAME`, `AZURE_FRONTEND_URL`, `VITE_API_URL`, `VITE_AUTH_ENABLED`, `VITE_SUPABASE_URL`, et `SEUIL_F1` (facultatif). Secrets : `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `SONAR_TOKEN`, `VITE_SUPABASE_PUBLISHABLE_KEY`. Le secret `AZURE_STATIC_WEB_APPS_API_TOKEN` du § 7 n'est **plus utilisé**.

---

## Sommaire

1. Ce que le professeur va vérifier
2. Architecture cible
3. Écarts entre MeetingMind et le TP de référence
4. Prérequis
5. Étape 1 : adapter le code
6. Étape 2 : créer les ressources Azure
7. Étape 3 : connexion GitHub → Azure sans mot de passe (OIDC)
8. Étape 4 : SonarQube
9. Étape 5 : MLflow et le modèle champion
10. Étape 6 : tests de performance JMeter
11. Étape 7 : le workflow GitHub Actions complet
12. Étape 8 : Prometheus et Grafana
13. Étape 9 : répétition de la démonstration
14. Questions probables du jury et réponses
15. Points de vigilance (coûts, sécurité, confidentialité)

---

## 1. Ce que le professeur va vérifier

Cette liste est déduite du TP `iris-mlops` : son workflow `ci-cd.yml`, `train.py`, `check_results.py`, `sonar-project.properties` et `monitoring/`. Chaque ligne doit pouvoir se montrer en direct.

| # | Point vérifié | Preuve à montrer |
|---|---|---|
| 1 | Le pipeline se déclenche sur `push` vers `main` (et manuellement) | Onglet **Actions** de GitHub, une exécution verte |
| 2 | **Qualité du code** : Ruff et Black | Job `quality` vert ; `ruff check` et `black --check` sans erreur |
| 3 | **Tests unitaires et d'intégration** avec couverture | Job `tests` ; artefacts `coverage.xml` et `pytest-report.xml` |
| 4 | **SonarQube** : analyse et *Quality Gate* passée | Tableau de bord SonarQube : bugs, vulnérabilités, *code smells*, couverture, duplication |
| 5 | **MLflow** : expériences comparées, métriques enregistrées, **champion** choisi par une règle | Interface MLflow : runs, métriques, modèle enregistré avec l'alias `champion` |
| 6 | **Porte de validation du modèle** : le pipeline échoue si le champion est sous le seuil | Code de `select_champion.py` et une exécution qui échoue volontairement |
| 7 | **JMeter** : test de charge et seuils (taux d'erreur ≤ 1 %, p95 ≤ 500 ms dans le TP) | Rapport HTML JMeter en artefact ; sortie de `check_results.py` |
| 8 | **Déploiement automatique sur Azure** après réussite de tous les jobs | Job `deploy` ; URL publique de l'application |
| 9 | **Connexion OIDC** (aucun mot de passe Azure dans GitHub) | `azure/login` avec `client-id`, `tenant-id`, `subscription-id` ; identifiant fédéré |
| 10 | **Tests de fumée** après déploiement | `/health`, `/metrics` et une route fonctionnelle répondent |
| 11 | **Supervision** : Prometheus collecte `/metrics` de l'application Azure, Grafana affiche un tableau de bord | Grafana en direct : requêtes par seconde, latence, erreurs, métriques métier |
| 12 | **Secrets** hors du dépôt | GitHub *Secrets* et *Variables*, paramètres d'application Azure ; `.env` ignoré |
| 13 | **Artefacts** conservés à chaque étape | Rapports de tests, rapports MLflow, rapport JMeter, paquet de l'application |
| 14 | **Documentation** : README avec les commandes | Section « Déploiement » du README |

Points souvent ajoutés à l'oral :
- `needs:` ordonne les jobs ;
- `concurrency` empêche deux déploiements simultanés ;
- savoir expliquer ce qui se passe en cas d'échec : le déploiement n'a pas lieu, puisque `deploy` dépend de tous les autres jobs ;
- savoir revenir en arrière : redéployer un commit précédent avec `workflow_dispatch`.

---

## 2. Architecture cible

```mermaid
flowchart LR
  dev[Développeur] -->|git push main| gh[GitHub]
  gh --> ci[GitHub Actions]
  ci -->|1 qualité, 2 tests| ci
  ci -->|3 analyse| sonar[SonarQube]
  ci -->|4 sélection champion| mlflow[MLflow]
  ci -->|5 charge| jmeter[JMeter]
  ci -->|6 OIDC + déploiement| app[Azure App Service<br/>API FastAPI]
  ci -->|6 bis| swa[Azure Static Web Apps<br/>Interface React]
  swa -->|HTTPS| app
  app -->|SQL + TLS| db[(Supabase PostgreSQL)]
  app -->|extraction| gemini[Gemini API]
  prom[Prometheus] -->|collecte /metrics| app
  graf[Grafana] --> prom
```

| Composant | Service | Pourquoi |
|---|---|---|
| API FastAPI | **Azure App Service (Linux, Python)** | Même cible que le TP, déploiement d'un paquet de code, « Always On » pour les traitements de fond |
| Interface React | **Azure Static Web Apps (offre gratuite)** | Fichiers statiques Vite, HTTPS et CDN inclus, gratuit |
| Base de données | **Supabase PostgreSQL** (déjà décidé) | Pooler en mode session, `sslmode=require` (voir `docs/DECISIONS.md`) |
| Suivi des modèles | **MLflow** (base SQLite en artefact dans la CI, interface en local) | Comme le TP |
| Supervision | **Prometheus + Grafana en Docker sur votre machine**, qui collectent l'URL Azure | Comme le TP, gratuit |
| n8n | **Azure App Service (conteneur `n8nio/n8n:2.22.6`)** sur le même plan B1 que l'API | Décidé le 2026-12-29 : aucun coût en plus, Always On pour les rappels, voir `n8n/README.md` |
| MLflow (en ligne) | **Azure App Service (conteneur `ghcr.io/mlflow/mlflow:v3.19.0`)** sur un plan B1 dédié (`plan-meetingmind-mlflow`) | Décidé le 2026-12-29, plan dédié le 2026-12-30 (la mémoire du plan partagé saturait) : la CI y écrit sur `main`, connexion obligatoire ; voir § « MLflow hébergé » |

---

## 3. Écarts entre MeetingMind et le TP de référence

| Élément | TP `iris-mlops` | MeetingMind aujourd'hui | À faire |
|---|---|---|---|
| Dossier `.github/workflows/` | présent | **absent** | Créer `ci-cd.yml` (§ 11) |
| Ruff et Black | `pyproject.toml` | **absents** | Ajouter la configuration, puis formater une fois (§ 5.1) |
| Route `/metrics` | `prometheus-fastapi-instrumentator` | **absente** | Ajouter l'instrumentation et des métriques métier (§ 5.2) |
| CORS | ouvert | **codé en dur pour `localhost:5173`** | Le rendre configurable (§ 5.3) |
| Modèle et MLflow | entraînement scikit-learn | **pas d'entraînement** : un LLM, des prompts et Whisper | Champion = meilleure **configuration** (prompt + modèle), choisie par l'évaluation (§ 9) |
| JMeter | `test.jmx` | **absent** | Créer `performance/test.jmx` (§ 10) |
| SonarQube | `sonar-project.properties` | **absent** | Le créer pour un dépôt à deux langages, Python et TypeScript (§ 8) |
| Base de données | aucune | **PostgreSQL obligatoire** | Service Postgres dans la CI ; Supabase en production |
| Appels externes payants ou à quota | aucun | **Gemini, 20 requêtes par jour** | La CI n'appelle **jamais** Gemini : `LLM_PROVIDER=mock` |
| Modèles lourds | `model.joblib` (quelques Ko) | **Whisper**, de 460 Mo à 1,6 Go, ignoré par Git | `TRANSCRIBER=mock` en CI ; choix à faire pour Azure (§ 15) |
| Dossier `iris-mlops/` | — | **non suivi par Git** dans ce dépôt | Le sortir du dépôt ou l'ajouter à `.gitignore` avant le prochain commit |

---

## 4. Prérequis

1. **Compte Azure for Students** (crédit offert, sans carte bancaire) : https://azure.microsoft.com/free/students. Connexion avec l'adresse de l'école.
2. **Azure CLI** sur Windows :
   ```powershell
   winget install -e --id Microsoft.AzureCLI
   ```
   puis
   ```powershell
   az login
   ```
3. **Dépôt GitHub** : `zakaria-lab/MeetingMind`, branche `main`.
4. **Projet Supabase** de production, distinct de la base de tests.
5. **Docker Desktop**, déjà installé, pour Prometheus, Grafana et éventuellement SonarQube.
6. **Java 17 et JMeter 5.6.3** en local, pour écrire et rejouer le plan de test. La CI les installe elle-même.
7. **MLflow** dans le venv du backend, en dépendance de développement :
   ```powershell
   backend\.venv\Scripts\python.exe -m pip install mlflow
   ```

---

## 5. Étape 1 : adapter le code

### 5.1 Ruff et Black

Créer `backend/pyproject.toml` :

```toml
[tool.black]
line-length = 100
target-version = ["py312"]

[tool.ruff]
line-length = 100
extend-exclude = ["alembic/versions"]

[tool.ruff.lint]
select = ["E", "F", "I"]
```

Créer `backend/requirements-dev.txt`. Ces outils servent à la CI et à MLflow, pas à l'application en production.

```text
-r requirements.txt
pytest-cov
ruff
black
mlflow
```

Formater une seule fois, dans un commit séparé et sans autre changement. Ce commit ne contient que de la mise en forme : le comportement ne change pas.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m black app tests
.\.venv\Scripts\python.exe -m ruff check app tests --fix
.\.venv\Scripts\python.exe -m pytest -q
```

### 5.2 Route `/metrics` et métriques métier

Ajouter à `backend/requirements.txt` les deux dépendances suivantes. Elles exposent les métriques au format Prometheus, comme dans le TP.

```text
prometheus-client
prometheus-fastapi-instrumentator
```

Dans `backend/app/main.py`, après la création de `app` :

```python
from prometheus_fastapi_instrumentator import Instrumentator

Instrumentator().instrument(app).expose(app, include_in_schema=False)
```

Créer `backend/app/metrics.py` pour les métriques propres à MeetingMind. Ce sont elles qui distinguent votre tableau de bord de celui du TP.

```python
"""Métriques Prometheus propres à MeetingMind."""

from prometheus_client import Counter, Histogram

EXTRACTIONS = Counter(
    "meetingmind_extractions_total", "Analyses de transcription", ["resultat"]
)
ELEMENTS_A_VERIFIER = Counter(
    "meetingmind_elements_a_verifier_total",
    "Éléments marqués à vérifier par les garde-fous",
    ["type"],  # decision, tache, point_discute, point_ouvert
)
VALIDATIONS = Counter(
    "meetingmind_validations_total", "Validations de compte rendu", ["code"]  # 200, 409
)
DUREE_LLM = Histogram(
    "meetingmind_llm_duree_secondes", "Durée d'un appel au LLM",
    buckets=(0.5, 1, 2, 5, 10, 20, 40),
)
DUREE_TRANSCRIPTION = Histogram(
    "meetingmind_transcription_duree_secondes", "Durée d'une transcription Whisper",
    buckets=(5, 15, 30, 60, 120, 300, 600),
)
ENVOIS_N8N = Counter("meetingmind_envois_n8n_total", "Envois vers n8n", ["statut"])
```

Incrémenter ces compteurs aux endroits concernés :
- `apply_guardrails` : un élément marqué `a_verifier` ;
- la route `validate` : une réponse 200 ou 409 ;
- le client Gemini : la durée d'un appel ;
- `run_transcription` : la durée d'une transcription ;
- l'envoi vers n8n : `envoye` ou `echec`.

Ajouter un test `test_metrics_route` : `GET /metrics` renvoie 200 et contient `meetingmind_`.

> **Sécurité** : `/metrics` ne doit contenir **aucune** donnée de réunion, seulement des compteurs. Ne jamais mettre un titre, un nom ou une citation dans un *label* Prometheus.

### 5.3 CORS configurable

Dans `config.py` :

```python
# Origines autorisées, séparées par des virgules (ajouter l'URL Static Web Apps en production).
CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
```

Dans `main.py` :

```python
allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
```

### 5.4 Chemins et stockage sur App Service

Sur App Service, le code est copié dans `/home/site/wwwroot`, et seul `/home` est persistant. `PROJECT_ROOT` vaut donc `/home/site`. Il faut fixer des chemins **absolus** dans les paramètres de l'application :
- `RECORDINGS_DIR=/home/data/recordings` ;
- `WHISPER_MODEL=/home/data/models/faster-whisper-small`, si vous activez Whisper.

---

## 6. Étape 2 : créer les ressources Azure

Toutes les commandes se lancent dans PowerShell après `az login`. Remplacez `mmind-<initiales>` par un nom unique : il fait partie de l'URL.

```powershell
$RG = "rg-meetingmind"
$LOC = "francecentral"
$PLAN = "plan-meetingmind"
$APP = "mmind-api-<initiales>"
```

```powershell
az group create --name $RG --location $LOC
```

Plan Linux. **B1** (1,75 Go de mémoire) suffit sans Whisper. **B2** (3,5 Go) est conseillé si Whisper `small` tourne sur Azure.

```powershell
az appservice plan create --name $PLAN --resource-group $RG --is-linux --sku B1
```

Vérifiez les versions de Python proposées, puis créez l'application avec la plus récente disponible en 3.12 ou 3.13 :

```powershell
az webapp list-runtimes --os linux --output table
```

```powershell
az webapp create --name $APP --resource-group $RG --plan $PLAN --runtime "PYTHON:3.12"
```

« Always On » : les transcriptions et les envois n8n tournent en tâche de fond dans le processus.

```powershell
az webapp config set --name $APP --resource-group $RG --always-on true
```

Commande de démarrage : migrations Alembic, puis **un seul** processus Uvicorn. Les tâches de fond vivent dans le processus : plusieurs *workers* se partageraient mal le suivi des enregistrements.

```powershell
az webapp config set --name $APP --resource-group $RG --startup-file "python -m alembic upgrade head && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
```

**Paramètres de l'application** : ce sont les variables d'environnement, l'équivalent du `.env`. Saisissez-les **dans le portail Azure**, onglet *Configuration* → *Paramètres de l'application*. Ainsi, les valeurs secrètes ne passent ni par l'historique PowerShell ni par le dépôt.

| Nom | Valeur | Secret |
|---|---|---|
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | `true` (Azure installe `requirements.txt`) | non |
| `WEBSITES_PORT` | `8000` | non |
| `WEBSITES_CONTAINER_START_TIME_LIMIT` | `600` (première installation longue) | non |
| `DATABASE_URL` | URL du pooler Supabase, mode session, `?sslmode=require` | **oui** |
| `LLM_PROVIDER` | `gemini` (ou `mock` pour une démonstration sans quota) | non |
| `LLM_API_KEY` | clé Gemini | **oui** |
| `LLM_MODEL` | `gemini-2.5-flash` | non |
| `EXTRACTION_PROMPT_VERSION` | **écrit par la CI** depuis le champion MLflow | non |
| `AUTH_ENABLED` | `true` (obligatoire : l'application est publique) | non |
| `SUPABASE_URL` | `https://<ref>.supabase.co` | non |
| `CORS_ORIGINS` | URL de l'application Static Web Apps | non |
| `TRANSCRIBER` | `mock` ou `faster_whisper` (voir § 15) | non |
| `RECORDINGS_DIR` | `/home/data/recordings` | non |
| `N8N_WEBHOOK_URL` | vide : intégration désactivée proprement (voir § 15) | non |

**Interface React** : créer une application Static Web Apps (offre *Free*) dans le portail, *Créer une ressource* → *Static Web App*.
- Source : *Other*. Le déploiement passe par notre workflow.
- Récupérez son **jeton de déploiement** (*Manage deployment token*) pour le secret GitHub `AZURE_STATIC_WEB_APPS_API_TOKEN`.
- Créez `frontend/public/staticwebapp.config.json`, pour que les routes de React Router fonctionnent après un rechargement :

```json
{
  "navigationFallback": { "rewrite": "/index.html", "exclude": ["/assets/*"] }
}
```

---

## 7. Étape 3 : connexion GitHub → Azure sans mot de passe (OIDC)

GitHub reçoit un jeton temporaire signé, et Azure l'accepte grâce à une **identité fédérée**. Aucun mot de passe n'est stocké : c'est ce que vérifie le point 9 du § 1.

```powershell
$SUB = az account show --query id -o tsv
$TENANT = az account show --query tenantId -o tsv
```

```powershell
$APPID = az ad app create --display-name "github-meetingmind" --query appId -o tsv
```

```powershell
az ad sp create --id $APPID
```

Droit « Contributeur » limité au **seul** groupe de ressources :

```powershell
az role assignment create --assignee $APPID --role Contributor --scope "/subscriptions/$SUB/resourceGroups/$RG"
```

Identité fédérée : seuls les workflows de la branche `main` de ce dépôt sont acceptés. Créez `federated.json` :

```json
{
  "name": "github-main",
  "issuer": "https://token.actions.githubusercontent.com",
  "subject": "repo:zakaria-lab/MeetingMind:ref:refs/heads/main",
  "audiences": ["api://AzureADTokenExchange"]
}
```

```powershell
az ad app federated-credential create --id $APPID --parameters federated.json
```

Affichez les trois identifiants à copier dans GitHub. Ce sont des identifiants publics, pas des secrets :

```powershell
"AZURE_CLIENT_ID=$APPID"; "AZURE_TENANT_ID=$TENANT"; "AZURE_SUBSCRIPTION_ID=$SUB"
```

**Dans GitHub**, *Settings* → *Secrets and variables* → *Actions* :

| Type | Nom | Valeur |
|---|---|---|
| Secret | `AZURE_CLIENT_ID` | `appId` ci-dessus |
| Secret | `AZURE_TENANT_ID` | identifiant du locataire |
| Secret | `AZURE_SUBSCRIPTION_ID` | identifiant de l'abonnement |
| Secret | `AZURE_STATIC_WEB_APPS_API_TOKEN` | jeton de Static Web Apps |
| Secret | `SONAR_TOKEN` | jeton SonarQube (§ 8) |
| Secret | `SONAR_HOST_URL` | URL du serveur SonarQube |
| Variable | `AZURE_RESOURCE_GROUP` | `rg-meetingmind` |
| Variable | `AZURE_WEBAPP_NAME` | `mmind-api-<initiales>` |
| Variable | `AZURE_WEBAPP_URL` | `https://mmind-api-<initiales>.azurewebsites.net` |
| Variable | `VITE_API_URL` | même URL que l'API |
| Variable | `VITE_SUPABASE_URL` | URL du projet Supabase |
| Secret | `VITE_SUPABASE_PUBLISHABLE_KEY` | clé **publiable** (jamais la `service_role`) |
| Variable | `VITE_AUTH_ENABLED` | `true` (écran de connexion actif en production) |

> Ce sont les quatre variables lues par le frontend : `VITE_API_URL`, `VITE_AUTH_ENABLED`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`. Elles sont **intégrées au build** : modifier l'une d'elles demande de relancer le workflow.

---

## 8. Étape 4 : SonarQube

**Où héberger le serveur ?** Les machines de GitHub Actions doivent pouvoir le joindre. Trois options :

| Option | Pour | Contre |
|---|---|---|
| **Serveur SonarQube fourni par le professeur** | C'est probablement ce qui est attendu : demandez l'URL | — |
| **SonarQube Cloud** (sonarcloud.io), gratuit pour un dépôt public | Rien à héberger | Configuration un peu différente (organisation, `sonar.organization`) |
| SonarQube en Docker sur votre machine | Gratuit | Injoignable depuis GitHub sans tunnel ; analyse à lancer en local |

Pour une démonstration locale :

```powershell
docker run -d --name sonarqube -p 9000:9000 sonarqube:community
```

Ouvrez http://localhost:9000 et changez le mot de passe initial. Puis créez le projet `meetingmind` et un jeton.

Créez `sonar-project.properties` à la racine. Le dépôt contient deux langages :

```properties
sonar.projectKey=meetingmind
sonar.projectName=MeetingMind AI

sonar.sources=backend/app,frontend/src,evaluation,mlops
sonar.tests=backend/tests
sonar.exclusions=**/node_modules/**,**/dist/**,backend/alembic/versions/**,backend/app/prompts/**

sonar.python.version=3.12
sonar.python.coverage.reportPaths=backend/coverage.xml
sonar.python.xunit.reportPath=backend/pytest-report.xml
# Scripts d'évaluation hors couverture (ils appellent un service externe à quota).
sonar.coverage.exclusions=evaluation/**,mlops/**,frontend/src/**

sonar.sourceEncoding=UTF-8
sonar.qualitygate.wait=true
```

`sonar.qualitygate.wait=true` fait **échouer le job** si la *Quality Gate* est rouge. C'est ce que le professeur veut voir.

Le frontend n'a pas encore de tests : il est exclu de la couverture, mais reste analysé (bugs, sécurité, duplication). C'est à dire à l'oral, et c'est une piste d'amélioration (Vitest).

---

## 9. Étape 5 : MLflow et le modèle champion

### 9.1 Ce qu'est un « modèle » dans MeetingMind

Dans le TP, on **entraîne** deux classifieurs et on garde le meilleur. MeetingMind **n'entraîne rien** : il utilise un LLM pré-entraîné et un modèle Whisper pré-entraîné. Ce qui varie, c'est la **configuration** :

| Famille | Candidats | Métrique principale | Contrainte |
|---|---|---|---|
| **Extracteur** (LLM + prompt) | `gemini-2.5-flash` × prompts `v1`, `v2`, `v3`, `v4` | F1 moyen (décisions + tâches) sur les 8 réunions annotées | Taux d'hallucination résiduel après garde-fous = 0 ; F1 ≥ seuil |
| **Transcripteur** (Whisper) | `tiny`, `base`, `small`, `large-v3-turbo` (mesures de la phase 3) | WER le plus bas | Facteur temps réel < 1 sur la machine cible |

Le **champion** est la configuration qui gagne selon cette règle. Elle est enregistrée dans le *Model Registry* de MLflow avec l'**alias `champion`**. Les autres restent comparables : c'est l'équivalent du `best_score` de `train.py`.

> C'est la phrase à dire au jury : « Nous ne réentraînons pas de modèle : nous faisons de la **sélection de configuration** évaluée sur une vérité terrain annotée, tracée dans MLflow, avec une porte de validation qui bloque le déploiement. »

### 9.2 Règle d'or : la CI n'appelle jamais Gemini

Le quota gratuit est de 20 requêtes par jour, et `CLAUDE.md` interdit tout appel réel non demandé. Le flux est donc en deux temps :

1. **En local, une fois, sur décision de l'équipe** : lancer l'évaluation réelle. 8 réunions × 2 prompts (`v3`, `v4`) = **16 appels**, soit une journée de quota ; le cache évite de repayer. Exporter les **métriques chiffrées seulement**, sans aucune réponse du LLM, dans `evaluation/metrics/<modele>__<prompt>.json`. Ce fichier est versionné.
2. **Dans la CI, à chaque `push`** : le job `champion` journalise ces métriques dans MLflow, applique la règle, enregistre le champion et **échoue** si aucun candidat ne passe le seuil.

Il faut ajouter à `evaluation/evaluate.py` une option `--json-out` qui écrit ce fichier :

```json
{
  "model": "gemini-2.5-flash",
  "prompt_version": "v3",
  "n_reunions": 8,
  "decisions": {"precision": 0.0, "rappel": 0.0, "f1": 0.0},
  "taches": {"precision": 0.0, "rappel": 0.0, "f1": 0.0, "exactitude_responsable": 0.0, "exactitude_echeance": 0.0},
  "hallucinations_avant_garde_fous": 0.0,
  "hallucinations_apres_garde_fous": 0.0
}
```

Les zéros ne sont que la forme du fichier. Les vrais chiffres viendront de **votre** évaluation, et **aucune valeur ne doit être inventée**.

### 9.3 Script `mlops/select_champion.py`

```python
"""Sélection du champion MeetingMind et enregistrement dans MLflow.

Lit les métriques exportées par evaluation/evaluate.py (aucun appel au LLM),
journalise un run par configuration, choisit le champion selon une règle
explicite et lui attribue l'alias « champion » dans le Model Registry.
"""

import argparse
import json
import logging
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient

logger = logging.getLogger(__name__)

NOM_MODELE = "meetingmind-extracteur"
PROMPTS_DIR = Path("backend/app/prompts")


class ConfigurationExtracteur(mlflow.pyfunc.PythonModel):
    """Enveloppe MLflow d'une configuration : modèle LLM + version de prompt."""

    def predict(self, context, model_input):  # noqa: D401
        """Non utilisé en production : l'API lit la version via EXTRACTION_PROMPT_VERSION."""
        raise NotImplementedError


def score(m: dict) -> float:
    """F1 moyen décisions + tâches : métrique de classement."""
    return (m["decisions"]["f1"] + m["taches"]["f1"]) / 2


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--metrics-dir", default="evaluation/metrics")
    parser.add_argument("--seuil-f1", type=float, required=True)
    parser.add_argument("--sortie", default="champion.json")
    args = parser.parse_args()

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment("MeetingMind-Extraction")

    candidats = []
    for fichier in sorted(Path(args.metrics_dir).glob("*.json")):
        m = json.loads(fichier.read_text(encoding="utf-8"))
        with mlflow.start_run(run_name=f"{m['model']}__{m['prompt_version']}") as run:
            mlflow.log_params({"llm": m["model"], "prompt_version": m["prompt_version"],
                               "n_reunions": m["n_reunions"], "temperature": 0.2})
            mlflow.log_metrics({
                "f1_decisions": m["decisions"]["f1"], "f1_taches": m["taches"]["f1"],
                "f1_moyen": score(m),
                "exactitude_responsable": m["taches"]["exactitude_responsable"],
                "exactitude_echeance": m["taches"]["exactitude_echeance"],
                "hallucinations_avant": m["hallucinations_avant_garde_fous"],
                "hallucinations_apres": m["hallucinations_apres_garde_fous"],
            })
            prompt = PROMPTS_DIR / f"extraction_{m['prompt_version']}.md"
            mlflow.log_artifact(str(prompt), artifact_path="prompt")
            info = mlflow.pyfunc.log_model(
                name="extracteur", python_model=ConfigurationExtracteur(),
                registered_model_name=NOM_MODELE,
            )
            candidats.append((m, info.registered_model_version))

    eligibles = [(m, v) for m, v in candidats
                 if m["hallucinations_apres_garde_fous"] == 0 and score(m) >= args.seuil_f1]
    if not eligibles:
        raise SystemExit("Aucune configuration ne passe la porte de validation : déploiement bloqué.")

    champion, version = max(eligibles, key=lambda c: score(c[0]))
    MlflowClient().set_registered_model_alias(NOM_MODELE, "champion", version)
    Path(args.sortie).write_text(json.dumps({
        "model": champion["model"], "prompt_version": champion["prompt_version"],
        "f1_moyen": score(champion), "mlflow_version": version,
    }, indent=2), encoding="utf-8")
    logger.info("Champion : %s %s (F1 moyen %.3f)", champion["model"],
                champion["prompt_version"], score(champion))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
```

- **Seuil** : fixez `--seuil-f1` à partir de vos vrais résultats, puis notez la valeur et sa justification dans `docs/DECISIONS.md`.
- **Égalité entre `v3` et `v4`** : la règle choisit la première. Ajoutez un critère secondaire, par exemple l'exactitude des responsables.
- **Transcripteur** : même principe avec `mlops/select_whisper.py`, qui lit les mesures déjà faites en phase 3 (`docs/whisper-faisabilite.md`) et classe par WER sous la contrainte du facteur temps réel.

Pour ouvrir MLflow en local et le montrer :

```powershell
backend\.venv\Scripts\mlflow.exe ui --backend-store-uri sqlite:///mlflow.db --port 5000
```

Ensuite, téléchargez l'artefact `mlflow-reports` de la CI et ouvrez http://localhost:5000. On y voit les runs, les métriques côte à côte, puis l'onglet *Models* avec `meetingmind-extracteur@champion`.

Ajoutez à `.gitignore` : `mlflow.db`, `mlruns/`, `mlartifacts/`, `champion.json`.

---

## 10. Étape 6 : tests de performance JMeter

### 10.1 Principe

La CI démarre l'API **en local sur le runner** : Postgres en service, `LLM_PROVIDER=mock`, `TRANSCRIBER=mock`, `AUTH_ENABLED=false`. On mesure ainsi **notre code** (FastAPI, SQLAlchemy, garde-fous), sans dépendre de Gemini et sans consommer de quota.

> La latence de Gemini, plusieurs secondes, est mesurée à part, par l'histogramme `meetingmind_llm_duree_secondes` dans Grafana. Ce n'est pas un test de charge : on ne charge pas un service à quota.

### 10.2 Scénario `performance/test.jmx`

Construisez-le dans l'interface de JMeter avec la commande `jmeter.bat`.

- *Thread Group* : 20 utilisateurs, montée en 5 s, 10 boucles, comme dans le TP.
- *HTTP Request Defaults* : `127.0.0.1`, port `8000`, `http`.
- Échantillons :
  1. `GET /health` ;
  2. `GET /meetings` ;
  3. `GET /meetings?q=budget`, la recherche ;
  4. `GET /tasks?en_retard=true` ;
  5. `POST /meetings` en *multipart* : *Use multipart/form-data* coché, onglet *Files Upload* avec `data/transcripts/<une transcription>.txt`, paramètre `file`, type `text/plain`, plus les paramètres `titre` et `date_reunion` (`2026-01-15`).
- *Response Assertion* : code `200` (et `201` pour la création, selon la réponse réelle de la route).
- Enregistrez avec un chemin de fichier **relatif** à la racine du dépôt.

Copiez `performance/check_results.py` depuis le TP, mais avec des seuils **par route**. L'import est plus lent que les lectures.

```python
SEUILS_P95_MS = {"GET /health": 200, "GET /meetings": 500, "GET /tasks": 500, "POST /meetings": 1500}
TAUX_ERREUR_MAX = 0.01
```

Lancement local :

```powershell
jmeter -n -t performance/test.jmx -l results.jtl -e -o jmeter-report
```

Ouvrez `jmeter-report/index.html` pour voir le débit, les latences (p90, p95, p99) et les erreurs. C'est la capture à mettre dans le rapport.

**Option bonus Grafana** : le *Backend Listener* de JMeter (InfluxDB) envoie les résultats en direct vers InfluxDB, que Grafana affiche pendant le test. Ajoutez un service `influxdb` au `docker-compose` de supervision.

Ajoutez à `.gitignore` : `results.jtl`, `jmeter-report/`, `api.log`, `release/`.

---

## 11. Étape 7 : le workflow GitHub Actions complet

Fichier `.github/workflows/ci-cd.yml` :

```yaml
name: MeetingMind CI-CD

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: meetingmind-production
  cancel-in-progress: false

env:
  PYTHON_VERSION: "3.12"
  # Aucune dépendance externe dans la CI : ni Gemini, ni Whisper, ni n8n.
  LLM_PROVIDER: mock
  TRANSCRIBER: mock
  AUTH_ENABLED: "false"
  DATABASE_URL: postgresql+psycopg://meetingmind:meetingmind@localhost:5432/meetingmind
  TEST_DATABASE_URL: postgresql+psycopg://meetingmind:meetingmind@localhost:5432/meetingmind_test
  PGPASSWORD: meetingmind

jobs:
  # ===================== 1. QUALITÉ =====================
  quality:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "${{ env.PYTHON_VERSION }}" }
      - run: pip install ruff black
      - name: Ruff
        working-directory: backend
        run: ruff check app tests
      - name: Black
        working-directory: backend
        run: black --check app tests

  # ===================== 2. TESTS (PostgreSQL réel) =====================
  tests:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:17-alpine
        env:
          POSTGRES_USER: meetingmind
          POSTGRES_PASSWORD: meetingmind
          POSTGRES_DB: meetingmind
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U meetingmind"
          --health-interval 5s --health-timeout 5s --health-retries 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "${{ env.PYTHON_VERSION }}"
          cache: pip
          cache-dependency-path: backend/requirements*.txt
      - name: Base de test et rôles Supabase simulés
        run: psql -h localhost -U meetingmind -d meetingmind -f docker/postgres-init/01-init.sql
      - run: pip install -r backend/requirements-dev.txt
      - name: Pytest
        working-directory: backend
        run: >-
          python -m pytest -v --cov=app --cov-report=xml
          --junitxml=pytest-report.xml
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: test-reports
          path: |
            backend/coverage.xml
            backend/pytest-report.xml

  # ===================== 2 bis. FRONTEND =====================
  frontend:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: "20"
          cache: npm
          cache-dependency-path: frontend/package-lock.json
      - working-directory: frontend
        run: npm ci
      - name: Build (TypeScript strict)
        working-directory: frontend
        env:
          VITE_API_URL: ${{ vars.VITE_API_URL }}
          VITE_AUTH_ENABLED: ${{ vars.VITE_AUTH_ENABLED }}
          VITE_SUPABASE_URL: ${{ vars.VITE_SUPABASE_URL }}
          VITE_SUPABASE_PUBLISHABLE_KEY: ${{ secrets.VITE_SUPABASE_PUBLISHABLE_KEY }}
        run: npm run build
      - uses: actions/upload-artifact@v4
        with: { name: frontend-dist, path: frontend/dist }

  # ===================== 3. SONARQUBE =====================
  sonarqube:
    needs: [quality, tests]
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: actions/download-artifact@v4
        with: { name: test-reports, path: backend }
      - name: SonarQube Scan
        uses: SonarSource/sonarqube-scan-action@v5
        env:
          SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
          SONAR_HOST_URL: ${{ secrets.SONAR_HOST_URL }}

  # ===================== 4. CHAMPION (MLflow) =====================
  champion:
    needs: sonarqube
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "${{ env.PYTHON_VERSION }}" }
      - run: pip install mlflow
      - name: Sélection et porte de validation
        run: python mlops/select_champion.py --seuil-f1 0.80 --sortie champion.json
      - uses: actions/upload-artifact@v4
        with: { name: champion, path: champion.json }
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: mlflow-reports
          path: |
            mlflow.db
            mlruns/
            mlartifacts/

  # ===================== 5. PERFORMANCE (JMeter) =====================
  performance:
    needs: champion
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:17-alpine
        env:
          POSTGRES_USER: meetingmind
          POSTGRES_PASSWORD: meetingmind
          POSTGRES_DB: meetingmind
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U meetingmind"
          --health-interval 5s --health-timeout 5s --health-retries 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "${{ env.PYTHON_VERSION }}"
          cache: pip
          cache-dependency-path: backend/requirements*.txt
      - run: psql -h localhost -U meetingmind -d meetingmind -f docker/postgres-init/01-init.sql
      - run: pip install -r backend/requirements.txt
      - name: Migrations
        working-directory: backend
        run: python -m alembic upgrade head
      - uses: actions/setup-java@v4
        with: { distribution: temurin, java-version: "17" }
      - name: Installer JMeter
        run: |
          curl -fSL https://archive.apache.org/dist/jmeter/binaries/apache-jmeter-5.6.3.tgz -o jmeter.tgz
          tar -xzf jmeter.tgz
      - name: Démarrer l'API
        working-directory: backend
        run: |
          nohup python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > ../api.log 2>&1 &
          for i in {1..30}; do curl -fs http://127.0.0.1:8000/health && exit 0; sleep 1; done
          exit 1
      - name: JMeter
        run: apache-jmeter-5.6.3/bin/jmeter -n -t performance/test.jmx -l results.jtl -e -o jmeter-report
      - name: Seuils de performance
        run: python performance/check_results.py
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: performance-reports
          path: |
            results.jtl
            jmeter-report/
            api.log
      - name: Paquet de l'application
        run: |
          mkdir release
          cp -r backend/app backend/alembic backend/alembic.ini backend/requirements.txt release/
      - uses: actions/upload-artifact@v4
        with: { name: application, path: release/ }

  # ===================== 6. DÉPLOIEMENT AZURE =====================
  deploy:
    needs: [performance, frontend]
    if: github.event_name != 'pull_request'
    runs-on: ubuntu-latest
    environment: production
    permissions:
      id-token: write
      contents: read
    steps:
      - uses: actions/download-artifact@v4
        with: { name: application, path: release }
      - uses: actions/download-artifact@v4
        with: { name: champion }
      - uses: actions/download-artifact@v4
        with: { name: frontend-dist, path: dist }

      - name: Connexion Azure (OIDC)
        uses: azure/login@v2
        with:
          client-id: ${{ secrets.AZURE_CLIENT_ID }}
          tenant-id: ${{ secrets.AZURE_TENANT_ID }}
          subscription-id: ${{ secrets.AZURE_SUBSCRIPTION_ID }}

      - name: Appliquer la configuration du champion
        run: |
          PROMPT=$(python3 -c "import json;print(json.load(open('champion.json'))['prompt_version'])")
          az webapp config appsettings set \
            --name "${{ vars.AZURE_WEBAPP_NAME }}" \
            --resource-group "${{ vars.AZURE_RESOURCE_GROUP }}" \
            --settings EXTRACTION_PROMPT_VERSION="$PROMPT" --output none

      - name: Déployer l'API
        uses: azure/webapps-deploy@v3
        with:
          app-name: ${{ vars.AZURE_WEBAPP_NAME }}
          package: release

      - name: Déployer l'interface
        uses: Azure/static-web-apps-deploy@v1
        with:
          azure_static_web_apps_api_token: ${{ secrets.AZURE_STATIC_WEB_APPS_API_TOKEN }}
          action: upload
          app_location: dist
          skip_app_build: true

      - name: Tests de fumée
        env:
          APP_URL: ${{ vars.AZURE_WEBAPP_URL }}
        run: |
          curl --fail --retry 20 --retry-all-errors --retry-delay 15 "$APP_URL/health"
          curl --fail "$APP_URL/metrics" | grep -q meetingmind_
          # Authentification active en production : sans jeton, l'API doit refuser (401).
          test "$(curl -s -o /dev/null -w '%{http_code}' "$APP_URL/meetings")" = "401"
```

À propos de ce workflow :
- L'**environnement `production`** (*Settings* → *Environments*) peut exiger une **approbation manuelle** avant le déploiement. C'est un bon point à montrer.
- Le dernier test de fumée prouve que les données ne sont **pas** publiques.
- Avec `pull_request`, une PR lance tous les contrôles sans déployer.
- `concurrency` met les déploiements en file : aucun n'est annulé en cours de route.

---

## 12. Étape 8 : Prometheus et Grafana

Créez `monitoring/docker-compose.yml`, repris du TP :

```yaml
services:
  prometheus:
    image: prom/prometheus
    ports: ["127.0.0.1:9090:9090"]
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml:ro
      - prometheus_data:/prometheus
  grafana:
    image: grafana/grafana
    ports: ["127.0.0.1:3000:3000"]
    volumes:
      - grafana_data:/var/lib/grafana
    depends_on: [prometheus]
volumes:
  prometheus_data:
  grafana_data:
```

`monitoring/prometheus.yml` collecte l'API Azure et, en option, l'API locale :

```yaml
global:
  scrape_interval: 15s
scrape_configs:
  - job_name: meetingmind-azure
    scheme: https
    metrics_path: /metrics
    static_configs:
      - targets: ["mmind-api-<initiales>.azurewebsites.net"]
  - job_name: meetingmind-local
    metrics_path: /metrics
    static_configs:
      - targets: ["host.docker.internal:8000"]
```

```powershell
cd monitoring
```

```powershell
docker compose up -d
```

Ensuite :
1. Vérifiez sur http://localhost:9090 → *Status* → *Targets* que les cibles sont **UP**.
2. Ouvrez Grafana sur http://localhost:3000, avec `admin` / `admin` au premier lancement, puis changez le mot de passe.
3. *Connections* → *Data sources* → *Prometheus*, URL `http://prometheus:9090`.
4. Créez le tableau de bord « MeetingMind ». Exportez-le en JSON dans `monitoring/grafana-dashboard.json` pour le rendre reproductible.

Panneaux conseillés (requêtes PromQL) :

| Panneau | Requête |
|---|---|
| Requêtes par seconde | `sum(rate(http_requests_total[5m])) by (handler)` |
| Latence p95 par route | `histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[5m])) by (le, handler))` |
| Taux d'erreurs 5xx | `sum(rate(http_requests_total{status="5xx"}[5m]))` |
| Validations refusées (409) | `sum(increase(meetingmind_validations_total{code="409"}[1h]))` |
| Éléments à vérifier par type | `sum(increase(meetingmind_elements_a_verifier_total[1d])) by (type)` |
| Latence du LLM p95 | `histogram_quantile(0.95, sum(rate(meetingmind_llm_duree_secondes_bucket[1h])) by (le))` |
| Envois n8n en échec | `sum(increase(meetingmind_envois_n8n_total{statut="echec"}[1d]))` |

> Les noms `http_requests_total` et `http_request_duration_seconds` sont ceux de `prometheus-fastapi-instrumentator`. Vérifiez-les dans votre `/metrics`, car ils peuvent varier selon la version.

**Alerte bonus** : une règle Grafana « taux d'erreurs 5xx > 1 % pendant 5 min », pour montrer la boucle complète : supervision → alerte.

---

## 13. Étape 9 : répétition de la démonstration (environ 10 minutes)

1. **Montrer le code** : `ci-cd.yml`, les six jobs et leurs `needs:`.
2. **Faire un petit commit**, par exemple sur le README. Pousser, puis ouvrir l'onglet *Actions* : les jobs s'enchaînent en direct.
3. **Pendant l'exécution**, montrer SonarQube (*Quality Gate* verte, couverture) puis MLflow (runs `v3` et `v4`, alias `champion`).
4. **Montrer le rapport JMeter** en artefact : débit, p95, 0 % d'erreur.
5. **Après le déploiement**, ouvrir l'application Azure, se connecter, importer une transcription et montrer le badge « à vérifier » et le 409.
6. **Grafana** : les courbes bougent pendant la démonstration, et la validation 409 apparaît.
7. **Montrer un échec voulu** :
   - dans une branche, monter `--seuil-f1` à `0.99` ;
   - ouvrir une PR : le job `champion` échoue, donc rien n'est déployé ;
   - puis refermer la PR.

À préparer la veille :
- relancer la CI pour qu'elle soit verte ;
- vérifier que l'App Service n'est pas arrêtée, et que le crédit Azure est suffisant ;
- vérifier la connexion Supabase ;
- lancer `docker compose up -d` dans `monitoring/` ;
- avoir des captures d'écran de secours au cas où le Wi-Fi tomberait.

---

## 14. Questions probables du jury et réponses

| Question | Réponse courte |
|---|---|
| Pourquoi un « champion » sans entraînement ? | Nous sélectionnons une **configuration** (LLM + prompt) mesurée sur une vérité terrain annotée. MLflow trace chaque candidat, et une règle explicite choisit le champion. |
| Pourquoi la CI n'appelle pas Gemini ? | Quota de 20 requêtes par jour, coût et non-déterminisme. La CI teste **notre** code avec `MockLLMClient` ; l'évaluation réelle est faite à part, et ses métriques sont versionnées. |
| Comment évitez-vous les mots de passe Azure dans GitHub ? | OIDC : jeton temporaire signé par GitHub, identité fédérée limitée à `main`, droit « Contributeur » limité au groupe de ressources. |
| Que se passe-t-il si un test échoue ? | Les jobs suivants ne s'exécutent pas (`needs:`) : aucun déploiement. |
| Comment revenir en arrière ? | Relancer le workflow sur un commit précédent (`workflow_dispatch`), ou utiliser les *deployment slots* d'App Service (offre Standard). |
| Pourquoi un seul *worker* Uvicorn ? | Les transcriptions et les envois n8n sont des tâches de fond dans le processus. Pour passer à l'échelle : une file de tâches (Celery, Azure Queue) et un *worker* séparé. |
| Que mesure JMeter exactement ? | Nos routes (API, base, garde-fous) avec un LLM simulé. La latence de Gemini est suivie à part dans Grafana. |
| Les données sont-elles protégées ? | Authentification Supabase obligatoire en production, filtrage par propriétaire, RLS, TLS vers la base, aucun secret dans le dépôt, aucune donnée de réunion dans `/metrics`. |

---

## 15. Points de vigilance

### Coûts
- App Service **B1** coûte environ une dizaine de dollars par mois (prix à vérifier sur la page de tarifs Azure de votre région). Il est payé par le crédit étudiant.
- **Arrêtez l'application** hors démonstration :
  ```powershell
  az webapp stop --name $APP --resource-group $RG
  ```
- Supprimez tout à la fin du module :
  ```powershell
  az group delete --name $RG
  ```
- Static Web Apps *Free* et Supabase *Free* : gratuits, avec des limites.
- Une **alerte de budget** se crée dans *Cost Management* → *Budgets*.

### n8n sur Azure
- n8n est hébergé dans la web app `meetingmind-n8n-clkjv`, sur le plan `plan-meetingmind` (le plan est facturé, pas les applications : aucun coût en plus).
- Une API sur Azure **ne peut pas joindre** `http://localhost:5678` sur votre machine : on associe l'API Azure au n8n Azure. Avec `N8N_WEBHOOK_URL` vide, l'intégration est désactivée proprement : la validation fonctionne, sans envoi.
- Secours : `scripts/demo-n8n-tunnel.ps1` relie l'API Azure au n8n local par un tunnel Cloudflare.
- Mise en route (compte propriétaire, URI de redirection Google, credentials, variables de l'API) : `n8n/README.md`, section « Instance hébergée sur Azure ».

### Whisper sur Azure : décision à prendre en équipe
- **Option A**, conseillée pour la soutenance : `TRANSCRIBER=mock` sur Azure. La fonctionnalité d'enregistrement réelle se montre **en local**.
- **Option B** : Whisper `small` sur App Service **B2** ou plus, sans GPU. Le modèle se dépose dans `/home/data/models`. La transcription sera lente (facteur temps réel à remesurer sur la machine Azure).
- **Confidentialité** : avec l'option B, **l'audio des réunions quitte votre machine** pour un serveur Azure. C'est contraire au principe « audio local » du projet, tant que l'équipe ne l'a pas décidé explicitement et ne l'a pas mentionné dans la page de consentement et dans le README (loi 09-08).

### Sécurité
- `AUTH_ENABLED=true` est **obligatoire** en production.
- Ne jamais mettre la clé `service_role` de Supabase dans le frontend ni dans GitHub.
- Activez *HTTPS Only* sur l'App Service :
  ```powershell
  az webapp update --https-only true --name $APP --resource-group $RG
  ```
- Le dossier `iris-mlops/` n'est pas suivi par Git : ne le poussez pas par accident (`git status` avant chaque commit).

---

## Ordre de réalisation conseillé

1. Code : Ruff/Black, `/metrics`, CORS, chemins (§ 5). Tests verts.
2. Workflow sans déploiement : jobs `quality`, `tests`, `frontend` (§ 11). CI verte.
3. SonarQube (§ 8).
4. Évaluation réelle en local, puis `select_champion.py` et le job `champion` (§ 9).
5. JMeter en local, puis le job `performance` (§ 10).
6. Ressources Azure et OIDC (§ 6 et § 7), puis le job `deploy`.
7. Prometheus et Grafana (§ 12).
8. Répétition de la démonstration (§ 13).

### MLflow hébergé (suivi en direct)

- Web app `meetingmind-mlflow-clkjv` : https://meetingmind-mlflow-clkjv.azurewebsites.net (identifiant et
  mot de passe obligatoires, sauf `/health`).
- Commande de démarrage : `mlops/serveur-mlflow.sh`, appliquée par `python mlops/deployer_serveur_mlflow.py`.
- Mise en route (une seule fois, par l'utilisateur) :
  1. App Service `meetingmind-mlflow-clkjv` → *Variables d'environnement* : `MLFLOW_ADMIN_PASSWORD` = un mot
     de passe long choisi par l'équipe (l'identifiant est `meetingmind-admin`), puis redémarrer.
  2. GitHub → *Settings → Secrets and variables → Actions* :
     - **secret de dépôt** (onglet *Secrets*, pas l'environnement) `MLFLOW_TRACKING_PASSWORD` = le même mot de passe ;
     - **variables** `MLFLOW_TRACKING_URI` = `https://meetingmind-mlflow-clkjv.azurewebsites.net` et
       `MLFLOW_TRACKING_USERNAME` = `meetingmind-admin`.
  3. Relancer le pipeline : le job « champion » écrit dans MLflow hébergé, les tests de fumée vérifient
     `/health` (200) et la page d'accueil sans identifiants (401).
- Sans la variable `MLFLOW_TRACKING_URI`, la CI garde la base SQLite en artefact, comme avant.
- MLflow injoignable : la CI se replie sur la base SQLite avec un avertissement, et le déploiement continue.
- Plan dédié `plan-meetingmind-mlflow` (B1). Avec MLflow sur le plan de l'API, la mémoire était saturée
  (n8n ne répondait plus). Réglages qui gardent MLflow à environ 0,4 Go : 1 worker,
  `MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false` et `MLFLOW_SERVER_JOB_ENABLE_PERIODIC_TASKS=false`.
- Pour économiser le crédit en dehors des démonstrations : `az webapp stop -g rg-meetingmind -n meetingmind-mlflow-clkjv`.
  Seul un changement de niveau du plan arrête la facturation : un plan B1 est facturé même quand l'application est arrêtée.
