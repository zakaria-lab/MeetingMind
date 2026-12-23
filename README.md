<p align="center">
  <img src="docs/images/banniere.svg" alt="MeetingMind AI : vos réunions, transformées en actions" width="100%">
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white">
  <img alt="Vite" src="https://img.shields.io/badge/Vite-5-646CFF?logo=vite&logoColor=white">
  <img alt="Whisper" src="https://img.shields.io/badge/Whisper-local-4255FF">
  <img alt="Gemini" src="https://img.shields.io/badge/Gemini-2.5%20Flash-8E75B2?logo=googlegemini&logoColor=white">
  <img alt="n8n" src="https://img.shields.io/badge/n8n-automatisation-EA4B71?logo=n8n&logoColor=white">
  <img alt="Tests" src="https://img.shields.io/badge/tests-229%20réussis-0B694D">
</p>

<p align="center">
  <b>Assistant intelligent de réunion</b> : de l'enregistrement audio jusqu'aux tâches inscrites dans l'agenda,<br>
  avec une règle d'or : <b>ne jamais inventer</b>.
</p>

<p align="center">
  <a href="#-fonctionnalités">Fonctionnalités</a> ·
  <a href="#-aperçu">Aperçu</a> ·
  <a href="#-architecture">Architecture</a> ·
  <a href="#-installation">Installation</a> ·
  <a href="#-configuration">Configuration</a> ·
  <a href="#-tests">Tests</a> ·
  <a href="#-évaluation">Évaluation</a>
</p>

---

## ✨ En bref

**MeetingMind AI** transforme une réunion en **compte rendu structuré** (résumé, points discutés, décisions, tâches, responsables, échéances, points restés ouverts). Après **validation humaine**, chaque tâche est inscrite dans **Google Calendar** et son responsable est prévenu par **Gmail**, grâce à des workflows **n8n**.

Projet d'école (ingénierie IA et Data Science, EMSI Marrakech) : la rigueur, la mesure et la traçabilité comptent autant que les fonctionnalités.

> [!IMPORTANT]
> **La règle d'or : ne jamais inventer.** Chaque élément extrait porte une citation **littérale** de la transcription, **vérifiée par le code**. Un élément douteux n'est jamais supprimé en silence : il est marqué *à vérifier* et **bloque la validation** (HTTP 409) jusqu'à ce qu'un humain le confirme. Les dates et les horodatages ne sont **jamais** calculés par le modèle de langage.

## 🚀 Fonctionnalités

<table>
<tr>
<td width="50%" valign="top">

### 📄 De la transcription à l'action
- Import d'une transcription `.txt` (`Nom : texte`)
- Extraction par **Gemini 2.5 Flash** (prompts versionnés v1 à v4)
- Garde-fous : citation exacte, sinon similarité ≥ 0,90
- Responsable inconnu → `null` + *à vérifier*
- Échéances calculées par le code (`dateparser`, langue fr)
- Validation humaine, puis **agenda et e-mails** via n8n

</td>
<td width="50%" valign="top">

### 🎙️ Enregistrement de la réunion complète
- Micro ou **audio d'un onglet** (réunions en ligne)
- **Consentement obligatoire** avant de démarrer
- Envoi par morceaux de 10 s, **reprise après coupure**
- Transcription **100 % locale** (faster-whisper, CPU `int8`)
- Relecture : segments éditables, intervenants renommés
- Compte rendu riche : **points discutés horodatés**, points ouverts

</td>
</tr>
<tr>
<td valign="top">

### 🔁 Automatisation n8n
- Un événement Google Calendar par tâche datée
- **Pas de doublon** : l'identifiant d'événement revient au backend
- E-mail au responsable (annuaire de contacts)
- Récapitulatif quotidien à 8 h des retards et échéances proches
- Une panne de n8n ne bloque jamais la validation (renvoi possible)

</td>
<td valign="top">

### 🔐 Données et sécurité
- PostgreSQL, migrations **Alembic**, compatible **Supabase**
- **Row Level Security** sur toutes les tables
- Authentification Supabase (JWT vérifié par JWKS), cloisonnement par propriétaire
- Audio **supprimé** après transcription, jamais envoyé à l'extérieur
- Aucune transcription dans les données envoyées à n8n

</td>
</tr>
</table>

## 👀 Aperçu

<p align="center">
  <img src="docs/images/tableau-de-bord.png" alt="Tableau de bord" width="100%">
  <br><sub><b>Tableau de bord</b> : réunions, tâches ouvertes, retards, éléments signalés par les garde-fous, échéances proches.</sub>
</p>

<table>
<tr>
<td width="50%"><img src="docs/images/compte-rendu-taches.png" alt="Tâches d'un compte rendu"><br><sub><b>Compte rendu</b> : responsable, échéance calculée, citation source, inscription à l'agenda.</sub></td>
<td width="50%"><img src="docs/images/points-a-verifier.png" alt="Points discutés et élément à vérifier"><br><sub><b>Garde-fous</b> : points horodatés par le code, élément douteux signalé avec son motif.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/enregistrer.png" alt="Enregistrer une réunion"><br><sub><b>Enregistrer</b> : source du son et consentement obligatoire.</sub></td>
<td width="50%"><img src="docs/images/suivi-enregistrement.png" alt="Suivi d'un enregistrement"><br><sub><b>Suivi</b> : étapes du traitement et transcription horodatée.</sub></td>
</tr>
<tr>
<td width="50%"><img src="docs/images/suivi-taches.png" alt="Suivi des tâches"><br><sub><b>Tâches</b> : tableau ou colonnes, filtres, retards en évidence.</sub></td>
<td width="50%"><img src="docs/images/tableau-de-bord-sombre.png" alt="Thème sombre"><br><sub><b>Thème sombre</b> : préférence système ou choix manuel.</sub></td>
</tr>
</table>

<p align="center">
  <img src="docs/images/mobile.png" alt="Interface sur téléphone" width="75%">
  <br><sub><b>Sur téléphone</b> : l'enregistrement peut se faire depuis un mobile posé sur la table.</sub>
</p>

## 🏛️ Architecture

```mermaid
flowchart LR
    subgraph front["Navigateur"]
        ui["Interface React<br/>Vite 5, TypeScript"]
        mic["MediaRecorder<br/>morceaux de 10 s"]
    end
    subgraph back["Backend FastAPI"]
        routes["Routeurs HTTP"]
        svc["Services métier<br/>garde-fous, dates, horodatages"]
        jobs["JobRunner<br/>traitements de fond"]
    end
    llm["Gemini 2.5 Flash<br/>LLMClient"]
    whisper["faster-whisper<br/>local, CPU int8"]
    db[("PostgreSQL 17<br/>Alembic, RLS")]
    n8n["n8n local"]
    google["Google Calendar<br/>et Gmail"]

    ui -->|HTTPS JSON| routes
    mic -->|morceaux audio| routes
    routes --> svc
    svc --> db
    svc --> llm
    routes --> jobs
    jobs --> whisper
    jobs --> db
    svc -->|webhook et secret| n8n
    n8n --> google
    n8n -->|calendar_event_id| routes
```

### Pipeline d'analyse

```mermaid
flowchart LR
    A["Transcription<br/>ou segments relus"] --> B["Prétraitement<br/>locuteurs · découpage"]
    B --> C["LLM<br/>prompt versionné<br/>température ≤ 0,2"]
    C --> D["Validation<br/>schéma Pydantic"]
    D --> E["Garde-fous<br/>citations · responsables"]
    E --> F["Échéances<br/>normalize_deadline"]
    F --> G["Horodatages<br/>citation → segment"]
    G --> H{"Élément<br/>à vérifier ?"}
    H -- "oui" --> I["409 : confirmation humaine"]
    H -- "non" --> K["✅ Validé → n8n"]
    I --> K
    style C fill:#FEF3C7,stroke:#92400E
    style E fill:#EBEDFF,stroke:#4255FF
    style F fill:#EBEDFF,stroke:#4255FF
    style G fill:#EBEDFF,stroke:#4255FF
    style K fill:#E7F6EF,stroke:#0B694D
```

Seule l'extraction est confiée au modèle de langage ; **toutes les autres étapes sont du code déterministe et testé**.

### Stack technique

| Couche | Technologies |
|---|---|
| **API** | FastAPI, Pydantic v2, SQLAlchemy 2.0, psycopg 3 |
| **Base de données** | PostgreSQL 17 (Docker en local, Supabase en hébergement), Alembic, Row Level Security |
| **IA** | Gemini 2.5 Flash (`google-genai`), faster-whisper 1.2.1 (CTranslate2), `dateparser` |
| **Frontend** | React 18, Vite 5, TypeScript strict, système de design CSS sans dépendance |
| **Authentification** | Supabase Auth, PyJWT (JWKS) |
| **Automatisation** | n8n (local) : Google Calendar, Gmail |
| **Tests** | pytest, PostgreSQL de test, `MockLLMClient`, `MockTranscriber` |

## 🎧 Transcription locale : mesures

Mesures sur un AMD Ryzen 7 5700U sans GPU, CPU `int8`, 8 fils, échantillon français de 93 s (236 mots). Détails : [`docs/whisper-faisabilite.md`](docs/whisper-faisabilite.md).

| Modèle | Mode | Facteur temps réel | Mémoire | WER |
|---|---|:---:|:---:|:---:|
| `small` | standard | 0,40 | 621 Mo | 4,1 % |
| `small` | strict | 0,33 | 692 Mo | 4,5 % |
| `large-v3-turbo` | standard | 0,87 | 1 815 Mo | 2,4 % |
| **`large-v3-turbo`** | **strict** ✅ | **0,69** | **1 828 Mo** | **0,4 %** |

> [!NOTE]
> En réglages standard, Whisper a ajouté une phrase jamais prononcée (« Sous-titrage Société Radio-Canada »). Le **mode strict**, activé par défaut, la supprime : la règle d'or vaut aussi pour la transcription.

## 📦 Installation

### Prérequis
- **Python** 3.11 ou plus (testé en 3.13)
- **Node.js** 18 ou plus, et npm
- **Docker** (PostgreSQL local de développement et de test)
- *(optionnel)* **n8n** (`npx n8n`) pour l'agenda et les e-mails

### 1. Cloner et installer

```powershell
git clone https://github.com/zakaria-lab/MeetingMind.git
cd MeetingMind

# Backend
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

# Frontend
cd frontend
npm install
cd ..
```

### 2. Base de données

```powershell
docker compose up -d db          # PostgreSQL 17 sur le port 55432 (+ base de test)
cd backend
.\.venv\Scripts\alembic.exe upgrade head
```

### 3. Configuration

```powershell
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env
```

Renseignez au minimum `LLM_API_KEY` dans `.env` (ou `LLM_PROVIDER=mock` pour une démonstration sans clé).

### 4. Modèle Whisper (pour l'enregistrement)

Les modèles ne sont pas versionnés. Téléchargez `faster-whisper-large-v3-turbo` (ou `faster-whisper-small` en repli) dans `models/` ; liens et empreintes dans [`docs/whisper-faisabilite.md`](docs/whisper-faisabilite.md).

### 5. Lancer

```powershell
# Terminal 1 : API (documentation interactive sur http://127.0.0.1:8000/docs)
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

```powershell
# Terminal 2 : interface sur http://localhost:5173
cd frontend
npm run dev
```

Données de démonstration, sans appel au modèle :

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\seed_demo.py
```

## ⚙️ Configuration

Toutes les variables sont documentées, sans valeur réelle, dans [`.env.example`](.env.example) et [`frontend/.env.example`](frontend/.env.example).

<details>
<summary><b>Modèle de langage et base de données</b></summary>

| Variable | Rôle |
|---|---|
| `LLM_PROVIDER` | `gemini` ou `mock` |
| `LLM_API_KEY` | Clé de l'API Gemini (jamais versionnée) |
| `LLM_MODEL` | `gemini-2.5-flash` |
| `EXTRACTION_PROMPT_VERSION` | `v3` (défaut) ou `v4` (points discutés et points ouverts) |
| `DATABASE_URL` | `postgresql+psycopg://…` ; Supabase : pooler en mode session et `sslmode=require` |
| `DB_DISABLE_PREPARED_STATEMENTS` | `true` uniquement avec le pooler en mode transaction |
| `TEST_DATABASE_URL` | Base de test dédiée, jamais la base de travail |

</details>

<details>
<summary><b>Authentification (Supabase)</b></summary>

| Variable | Rôle |
|---|---|
| `AUTH_ENABLED` | `false` par défaut : mode local sans connexion |
| `SUPABASE_URL` | URL du projet (émetteur des jetons et JWKS) |
| `SUPABASE_JWT_SECRET` | Secret HS256 historique, seulement si nécessaire |
| `VITE_AUTH_ENABLED`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` | Côté frontend : clé **publiable** uniquement, jamais `service_role` |

</details>

<details>
<summary><b>n8n : agenda et e-mails</b></summary>

| Variable | Rôle |
|---|---|
| `N8N_WEBHOOK_URL` | URL de production du webhook ; vide = intégration désactivée |
| `N8N_SHARED_SECRET` | Secret de l'en-tête `X-MeetingMind-Secret`, dans les deux sens |
| `N8N_TIMEOUT_SECONDS` | Délai maximal d'un appel (10 s) |

Les workflows à importer et la procédure pas à pas sont dans [`n8n/`](n8n/README.md).

</details>

<details>
<summary><b>Enregistrement et transcription</b></summary>

| Variable | Rôle |
|---|---|
| `TRANSCRIBER` | `faster_whisper` ou `mock` |
| `WHISPER_MODEL` | `models/faster-whisper-large-v3-turbo` |
| `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`, `WHISPER_THREADS` | `cpu`, `int8`, `8` |
| `WHISPER_STRICT` | Mode anti-hallucination (`true`) |
| `WHISPER_LOCAL_ONLY` | Aucun téléchargement automatique (`true`) |
| `RECORDING_KEEP_AUDIO` | `false` : audio supprimé après transcription |
| `RECORDING_MAX_CHUNK_BYTES`, `RECORDING_MAX_TOTAL_BYTES` | 10 Mo par morceau, 400 Mo au total |

</details>

## 🧪 Tests

```powershell
docker compose up -d db
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

```text
229 passed in 32.01s
```

- **229 tests** sur un **PostgreSQL réel** : schéma créé par les migrations, tables vidées à chaque test.
- **Aucun appel réseau** : `MockLLMClient`, `MockTranscriber` et faux serveur n8n.
- Domaines couverts : garde-fous, dates, prétraitement, API et blocage 409, authentification JWT, RLS, n8n (secret, panne, renvoi, absence de transcription), enregistrement par morceaux, horodatages, WER.

```powershell
cd frontend
npm run build                    # TypeScript strict, sans erreur ni avertissement
```

## 📊 Évaluation

`evaluation/evaluate.py` compare les sorties du pipeline à la vérité terrain de **8 réunions fictives** (`data/transcripts/`, `data/annotations/`) : précision, rappel et F1 pour les décisions et les tâches, exactitude des responsables et des échéances, taux d'hallucination avant garde-fous.

```powershell
.\backend\.venv\Scripts\python.exe evaluation\evaluate.py --prompt-version v3
.\backend\.venv\Scripts\python.exe evaluation\evaluate.py --prompt-version v3 --only 01,02
```

Chaque réponse du modèle est **mise en cache sur disque** (aucun quota consommé en cas de relance) et une erreur 429 arrête proprement le script. Les résultats sont consignés dans `evaluation/results.md`.

## 🗂️ Structure du dépôt

```text
MeetingMind/
├── backend/
│   ├── app/
│   │   ├── routers/        meetings, tasks, recordings, contacts, n8n
│   │   ├── services/       extraction, garde-fous, dates, transcription, n8n…
│   │   └── prompts/        extraction_v1.md → extraction_v4.md
│   ├── alembic/versions/   0001 → 0004 (schéma, RLS, contacts, enregistrements)
│   └── tests/              229 tests
├── frontend/src/
│   ├── pages/              tableau de bord, enregistrer, réunions, tâches…
│   ├── components/         ui/, meeting/, barre latérale
│   └── styles/             système de design (thèmes clair et sombre)
├── data/                   8 transcriptions fictives et leurs annotations
├── evaluation/             évaluation reproductible avec cache
├── n8n/                    workflows importables et guide
├── scripts/                banc d'essai Whisper et calcul du WER
└── docs/                   décisions, design, faisabilité Whisper
```

## 🔒 Confidentialité

- L'audio est traité **sur la machine** et **supprimé** dès la fin de la transcription.
- Seul le texte relu est envoyé au modèle de langage ; **n8n ne reçoit jamais la transcription**.
- Le consentement des participants est demandé avant chaque enregistrement.
- Les données de développement sont **entièrement fictives**.
- Conception alignée sur la loi marocaine **09-08** (protection des données personnelles).

## ⚠️ Limites connues

- Pas de diarisation automatique : les intervenants sont nommés lors de la relecture (obligatoire avant l'analyse).
- WER mesuré sur une voix de synthèse : à reconfirmer sur des enregistrements réels.
- Quota gratuit du modèle de langage limité ; une réunion longue consomme plusieurs requêtes.
- n8n tourne en local : un backend hébergé ne peut pas le joindre sans tunnel.

## 🔮 Pistes d'amélioration

- Campagne d'évaluation chiffrée v3 / v4 avant d'adopter v4 par défaut
- Diarisation automatique (pyannote.audio)
- Sortie JSON structurée native du modèle
- Journal des corrections humaines (taux de correction mesuré)
- Export du compte rendu en PDF et Markdown
- Intégration continue (tests PostgreSQL et build à chaque commit)

---

<p align="center">
  <sub>Projet réalisé à l'<b>EMSI Marrakech</b>, filière Ingénierie Intelligence Artificielle et Data Science · 2026</sub>
</p>
