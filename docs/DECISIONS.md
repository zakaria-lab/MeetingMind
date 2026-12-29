# Journal des décisions : MeetingMind AI

Format : date, décision, raison. Sert de base au rapport.

---

## Phase 0 : audit (2026-12-21)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-21 | Dépôt Git initialisé (branche `main`), `tp_jmeter/` exclu par `.gitignore`. | `tp_jmeter/` est un autre TP (JMeter), sans rapport avec MeetingMind ; choix validé par l'utilisateur. |

## Phase 1 : PostgreSQL et Supabase (2026-12-21)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-21 | Pilote `psycopg` v3 (`psycopg[binary]`), URL `postgresql+psycopg://...`. | Imposé par le cahier des charges ; la variante binaire évite une compilation sous Windows. |
| 2026-12-21 | Schéma géré par **Alembic** ; `init_db()` / `create_all` supprimés du démarrage de l'API et du script de démonstration. | Le schéma doit être identique et versionné entre local, tests et Supabase. |
| 2026-12-21 | Migration `0001` : tables existantes reprises à l'identique (mêmes colonnes), avec `timestamptz`, `Text`, `CHECK` sur les statuts, `ON DELETE CASCADE`, index (`meetings.date_reunion`, `tasks.statut`, `tasks.echeance_date`, `tasks.meeting_id`, `decisions.meeting_id`). | Schéma propre et portable demandé (section 4 de la phase 1). L'index sur `decisions.meeting_id` est ajouté par cohérence (même usage que `tasks.meeting_id`). |
| 2026-12-21 | Colonne `owner_id uuid` **nullable** et indexée sur `meetings` et `tasks` dès la phase 1. | L'authentification est retenue (phase 1b) : les tables doivent être prêtes. Nullable pour ne pas casser le mode local sans authentification (`AUTH_ENABLED`, phase 1b). La table `contacts` (phase 2) la recevra à sa création. |
| 2026-12-21 | Convention de nommage des contraintes et index dans `Base.metadata` (`pk_`, `fk_`, `ck_`, `ix_`). | Noms stables entre environnements, migrations futures prévisibles. |
| 2026-12-21 | Statuts stockés en `Text` + `CHECK` (pas de type `ENUM` Postgres). | Demandé par le cahier des charges ; un `CHECK` se modifie plus facilement qu'un `ENUM` dans une migration. |
| 2026-12-21 | Migration `0002` : `ENABLE ROW LEVEL SECURITY` sur `meetings`, `decisions`, `tasks`, **sans politique**, et `REVOKE ALL` pour `anon` et `authenticated` (si ces rôles existent). | Documentation Supabase (consultée le 2026-12-21, *Row Level Security* et *Securing your API*) : « RLS with no policies denies every request » ; les tables créées dans `public` reçoivent par défaut des droits pour `anon`/`authenticated`, qu'il est recommandé de révoquer. Le rôle `postgres` utilisé par le backend a l'attribut `BYPASSRLS` et n'est pas concerné. La révocation est conditionnelle pour que la migration fonctionne sur tout PostgreSQL. |
| 2026-12-21 | **Mode de connexion Supabase : pooler partagé (Supavisor) en mode session, port 5432, `sslmode=require`.** | D'après *Connecting to Postgres* : la connexion directe n'est accessible qu'en IPv6 sur les offres Free/Pro (IPv4 payant) ; pour un backend durable sur un réseau IPv4, Supabase recommande le pooler en mode session. Le mode transaction (6543) ne gère pas les requêtes préparées : il reste possible via `DB_DISABLE_PREPARED_STATEMENTS=true` (`prepare_threshold=None` dans psycopg). Option alternative si l'hébergeur a l'IPv6 : connexion directe. |
| 2026-12-21 | `pool_pre_ping=True` sur le moteur. | Les poolers et les hébergeurs ferment les connexions inactives ; évite des erreurs sur la première requête après une pause. |
| 2026-12-21 | Postgres local via `docker-compose.yml` (`postgres:17-alpine`), **port hôte 55432**, base de test `meetingmind_test` séparée, rôles `anon`/`authenticated` simulés. | Docker est installé. Des PostgreSQL natifs occupent déjà les ports 5432 et 5433. Postgres 17 correspond à la version des nouveaux projets Supabase. Les rôles simulés rendent le test de RLS représentatif. Identifiants factices, locaux uniquement. |
| 2026-12-21 | **Tout en PostgreSQL, y compris les tests** : `conftest.py` commun, base `meetingmind_test` (ou `TEST_DATABASE_URL`), schéma créé par `alembic downgrade base` + `upgrade head`, tables vidées (`TRUNCATE ... RESTART IDENTITY CASCADE`) avant et après chaque test. Plus de mode SQLite ; refus de lancer les tests si `TEST_DATABASE_URL == DATABASE_URL`. | Demande explicite de l'utilisateur (« le tout va être en PostgreSQL ») pour éviter tout écart entre développement, tests et hébergement. Respecte la règle 7 de la phase 1 et la section 7 (base isolée par test). |
| 2026-12-21 | `build_engine` refuse toute URL qui ne commence pas par `postgresql+psycopg://` (message explicite). | Même raison : une URL SQLite restée dans un `.env` doit échouer clairement au démarrage plutôt que fonctionner sur une autre base. |
| 2026-12-21 | Le `.env` de la racine est lu quel que soit le dossier de lancement (`env_file=(racine/.env, .env)`). | Écart constaté en phase 0 : lancé depuis `backend/`, l'API ne lisait pas le `.env` de la racine. |
| 2026-12-21 | Extensions PostgreSQL utilisées : **aucune**. Types utilisés : `serial`, `uuid`, `text`, `date`, `timestamptz`, `boolean` (natifs, disponibles en local et sur Supabase). | Exigence de compatibilité (tâche 9). |
| 2026-12-21 | Pas de script de transfert des données SQLite existantes vers Postgres ; `seed_demo.py` adapté (vérifie que le schéma existe). | Tâche 8 optionnelle ; la base SQLite de développement ne contient que des données de démonstration recréables. |

## Phase 1b : authentification Supabase (2026-12-21)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-21 | Vérification **locale** des jetons d'accès avec `PyJWT[crypto]` : clés asymétriques ES256/RS256 lues sur `<SUPABASE_URL>/auth/v1/.well-known/jwks.json` (cache 10 min, rechargement sur `kid` inconnu) ; secret HS256 historique accepté seulement s'il est configuré. | Documentation Supabase consultée le 2026-12-21 (*JWT Signing Keys*, *JWTs*) : les clés asymétriques sont la voie recommandée, le secret partagé n'est gardé que pour compatibilité. Vérification locale = pas d'appel réseau par requête. Le cache de 10 min correspond à celui de Supabase. PyJWT est la bibliothèque JWT de référence en Python et fournit le client JWKS. |
| 2026-12-21 | Contrôles du jeton : signature, `exp`, `iss = <SUPABASE_URL>/auth/v1`, `aud = authenticated`, `role = authenticated`, `sub` (uuid) obligatoires ; `alg: none` et algorithmes non attendus refusés. | Champs listés par la page *JWT Claims Reference* de Supabase. |
| 2026-12-21 | `AUTH_ENABLED=false` par défaut (mode local) : aucune vérification et **aucun filtrage** (`owner_id` = `None`). L'API refuse de démarrer si `AUTH_ENABLED=true` sans `SUPABASE_URL`. | Exigence du cahier des charges : ne pas casser le mode local pour le développement et les démonstrations. Une configuration incomplète doit échouer tôt et clairement. |
| 2026-12-21 | Accès à un élément d'un autre propriétaire : **404** (et non 403). | Ne pas révéler l'existence des données d'autrui. |
| 2026-12-21 | `owner_id` enregistré sur les réunions et les tâches (les tâches ajoutées à la main héritent de celui de la réunion) ; les décisions sont protégées via leur réunion. Pas de nouvelle migration : la colonne existe depuis la phase 1. | Cahier des charges : `owner_id` sur réunions, contacts et tâches. La table `contacts` (phase 2) le recevra à sa création. |
| 2026-12-21 | Pas de politiques RLS `auth.uid()` pour l'instant. | Les tables restent fermées à l'API publique (RLS sans politique + révocation, phase 1) et le backend filtre lui-même. `auth.uid()` n'existe que sur Supabase : une migration qui l'utilise casserait le Postgres local de test. À réévaluer si le frontend doit un jour lire les tables directement. |
| 2026-12-21 | Frontend : `@supabase/supabase-js` v2, client isolé dans `src/auth.ts`, connexion e-mail + mot de passe, déconnexion `scope: 'local'`, jeton ajouté par `api.ts` (aucun `fetch` dans les composants) ; une réponse 401 ferme la session. Clé **publiable** uniquement. | Client officiel (gestion et rafraîchissement de session). `scope: 'local'` est recommandé par la documentation pour ne pas déconnecter les autres appareils. |
| 2026-12-21 | `npm audit` : 4 alertes (esbuild via Vite 5, react-router), **identiques avant et après** l'ajout de supabase-js. Non corrigées. | Règle 8 : pas de `npm audit fix --force` ni de mise à jour majeure (Vite reste en 5.4.21). |
| 2026-12-21 | `.claude/launch.json` : configuration d'aperçu du frontend en mode authentification avec une URL Supabase **factice**. | Vérification visuelle de l'écran de connexion sans projet Supabase réel. |

## Phase 2 : intégration n8n (2026-12-21)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-21 | **n8n reste en local** (`npx n8n`, `http://localhost:5678`) : le backend doit aussi tourner en local pour les démonstrations. Un backend hébergé ne peut pas joindre un n8n sur la machine de l'utilisateur (ni l'inverse). URL du backend vue par n8n configurable (`MEETINGMIND_API_URL`, défaut `http://127.0.0.1:8000`). | Décision de l'utilisateur. Si le backend est un jour hébergé : tunnel (Cloudflare Tunnel, ngrok) ou n8n hébergé, rien d'implémenté. |
| 2026-12-21 | Table `contacts` (nom, e-mail, `owner_id`), index unique sur `(owner_id, lower(nom))` avec `NULLS NOT DISTINCT` (PostgreSQL ≥ 15). L'e-mail du responsable est trouvé par nom, sans tenir compte de la casse, parmi les contacts du même propriétaire. | Remplace l'annuaire codé en dur dans le nœud Code. `NULLS NOT DISTINCT` garantit l'unicité aussi en mode local (`owner_id` nul). |
| 2026-12-21 | Envoi après validation en **tâche de fond** (`BackgroundTasks`, session de base propre) ; statut `envoye` / `echec`, date et erreur (500 caractères max) enregistrés sur la réunion. Une panne de n8n ne fait jamais échouer la validation. | Cahier des charges (tâches 2 et 3). |
| 2026-12-21 | Charge utile minimale : réunion (id, titre, date) et tâches (id, description, responsable, e-mail, échéances, statut, `calendar_event_id`). **Jamais** la transcription, le résumé ni les citations. | Minimisation des données (section 6). Vérifié par un test. |
| 2026-12-21 | `POST /meetings/{id}/resend` **synchrone** : 200 avec le statut obtenu (y compris `echec`), 409 si la réunion n'est pas validée, 503 si l'intégration est désactivée. | L'utilisateur voit immédiatement le résultat du renvoi. |
| 2026-12-21 | Routes appelées par n8n protégées par `X-MeetingMind-Secret` (comparaison à temps constant, 401 sinon, y compris si aucun secret n'est configuré) : `PATCH /tasks/{id}/calendar` et **`GET /n8n/tasks`** pour les rappels. | `GET /tasks` exige un jeton utilisateur quand l'authentification est active : n8n ne peut pas l'appeler. Route dédiée, limitée aux tâches non terminées avec échéance. L'API refuse de démarrer si l'URL du webhook est renseignée sans secret. |
| 2026-12-21 | Pas de doublon d'événement : le workflow met à jour l'événement si `calendar_event_id` existe, sinon le crée et renvoie l'identifiant. Les e-mails, eux, sont renvoyés à chaque renvoi. | Cahier des charges (tâche 5). Renvoyer l'e-mail informe le responsable d'une correction. |
| 2026-12-21 | Workflows générés par `n8n/build_workflows.py` (identifiants stables, aucun credential), testés structurellement par pytest. Fuseau `Africa/Casablanca`, inactifs à l'import. | JSON reproductible et relu ; l'utilisateur crée les credentials et active les workflows. |
| 2026-12-21 | `GET /integrations/n8n` renvoie seulement `{"actif": bool}`. | L'interface doit savoir si un envoi est attendu, sans rien exposer de la configuration. |
| 2026-12-21 | Correction : `get_llm_client()` ne prend plus de paramètre. | FastAPI exposait le paramètre `provider` comme paramètre de requête (`?provider=`) sur l'import : un appelant pouvait choisir le client LLM. |
| 2026-12-21 | Correction de la règle « à vérifier » : un **changement de statut seul ne lève plus** le drapeau ; une correction du contenu le lève ; `a_verifier: false` explicite = confirmation humaine (bouton « Confirmer » dans l'interface). Le test existant `test_patch_task_status_and_validation` a été adapté en conséquence (renforcé, pas affaibli). | Règle d'or : passer une tâche « en cours » n'est pas une vérification du responsable ou de l'échéance. Sans bouton de confirmation, il fallait modifier un élément correct pour pouvoir valider. |
| 2026-12-21 | Correction des mises à jour partielles : `null` efface désormais responsable et échéance ; si seul `echeance_texte` change, la date est recalculée par `normalize_deadline`. | Avant : effacer un responsable était silencieusement ignoré, et la date pouvait rester incohérente avec le texte. |
| 2026-12-21 | Frontend : dates du jour calculées en heure locale (`src/dates.ts`) au lieu de `toISOString()` ; envoi des seuls champs modifiés ; panneau « Agenda et e-mails (n8n) » avec renvoi ; page Paramètres (état n8n, contacts). | `toISOString()` donne la veille entre minuit et 1 h à Casablanca (UTC+1) : date de réunion et calcul du retard faux. |
| 2026-12-21 | `seed_demo.py` : données de démonstration rendues conformes à la règle d'or (échéances présentes dans la transcription, dates calculées par `normalize_deadline`, citations littérales sans préfixe « Nom : »), réunion datée de J-10. | Les anciennes données avaient des dates sans rapport avec le texte (« avant le 10 novembre » -> date de décembre) et des citations avec préfixe. |
| 2026-12-21 | `*.tsbuildinfo` ajouté à `.gitignore` et retiré de l'index. | Fichiers générés par `tsc -b`, modifiés à chaque compilation. |

## Phase 3 : faisabilité de Whisper (2026-12-23)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-22 | Mesures dans un venv jetable `.venv-whisper-test` (Python 3.13), hors du venv du backend, ignoré par Git. | Cahier des charges : ne pas toucher à l'environnement existant pendant une investigation. |
| 2026-12-22 | Seuls `small` et `large-v3-turbo` ont été mesurés (choix de l'utilisateur) ; modèles téléchargés à la main dans `models/` (ignoré par Git), empreinte SHA-256 de turbo vérifiée. | Débit réseau vers Hugging Face d'environ 110 Ko/s ; le protocole Xet de `huggingface_hub` s'est bloqué. `tiny`, `base` et `medium` sont jugés moins pertinents pour le français ou trop coûteux. |
| 2026-12-22 | Échantillon de référence : texte fictif de 236 mots lu par la voix de synthèse Windows « Hortense » (93 s, WAV 16 kHz et WebM/Opus). | Texte de référence exact et données fictives ; limite assumée (WER optimiste), à reconfirmer sur un enregistrement réel en phase 6. |
| 2026-12-22 | WER codé dans le script (Levenshtein sur les mots) ; accents conservés dans la normalisation, élisions séparées ; testé par pytest. | Cahier des charges (sans dépendance). Un accent perdu sur un nom propre est une vraie erreur pour l'attribution des tâches. |
| 2026-12-23 | **faster-whisper 1.2.1 est incompatible avec PyAV >= 17** (`metadata_errors` retiré) : épingler `av>=16,<17` (roue `cp313` disponible en 16.1.0). | Constaté à l'exécution, puis vérifié dans les sources des versions de PyAV. |
| 2026-12-23 | **Recommandation : `large-v3-turbo`, CPU `int8`, 8 threads, mode strict** (`condition_on_previous_text=False`, `hallucination_silence_threshold=2.0`) ; repli `small`. | WER de 0,4 % contre 4,1 % ; noms propres justes ; le mode strict supprime une hallucination (« Sous-titrage Société Radio-Canada ») contraire à la règle d'or. Facteur temps réel 0,70, 1,8 Go. |

## Phase 4 : enregistrement de réunion complet (2026-12-23)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-23 | Envoi par morceaux de 10 s (`PUT /recordings/{id}/chunks/{index}`, corps brut, idempotent), concaténés dans l'ordre à la fin ; `GET .../chunks` permet de renvoyer seulement les manquants ; `finish` refuse un trou dans la numérotation (400). | Réunions de 1 à 2 h : une coupure réseau ne doit faire perdre ni l'enregistrement ni du temps de renvoi. Les morceaux de MediaRecorder forment un seul flux une fois concaténés. |
| 2026-12-23 | Contrôles : types `audio/webm`, `ogg`, `mp4`, `wav`, `mpeg` ; signature vérifiée sur le premier morceau ; 10 Mo par morceau, 400 Mo au total (400 sinon). | Section 6 : validation stricte du type, de la taille et du contenu. |
| 2026-12-23 | Traitements de fond dans **un seul fil d'exécution** (`JobRunner`), un traitement à la fois par enregistrement (409 sinon) ; états relus par le navigateur toutes les 3 s. | Whisper occupe les 8 cœurs : deux transcriptions en parallèle seraient plus lentes que deux à la suite. Pas de file externe (Redis, Celery) pour un projet local. Un redémarrage de l'API pendant une transcription laisse le statut « transcription » : route `retry`. |
| 2026-12-23 | Audio **supprimé dès la fin de la transcription** (paramètre `RECORDING_KEEP_AUDIO`), conservé en cas d'échec pour pouvoir relancer. | Consentement et minimisation des données personnelles ; aucun audio ne sort de la machine. |
| 2026-12-23 | Pas de diarisation : tous les segments sont attribués à « Intervenant 1 » ; l'analyse est **refusée (409)** tant qu'un « Intervenant N » subsiste, et exige `confirmer_relecture: true`. | Sans locuteur, « je vais faire X » n'a pas de responsable. `pyannote.audio` reste une option à proposer (modèles soumis à conditions sur Hugging Face, environ 1 à 2 Go de plus, lent sur CPU). |
| 2026-12-23 | Les segments sont liés à `recordings`, la réunion créée est liée par `recordings.meeting_id` (`ON DELETE SET NULL`) ; supprimer l'enregistrement conserve la réunion. | La réunion validée est le document de référence ; la transcription brute est une donnée de travail. |
| 2026-12-23 | Contrat d'extraction v2 : `points_discutes` et `points_ouverts` à valeur par défaut vide ; garde-fous et blocage de la validation (409) étendus à ces éléments ; prompt `extraction_v4.md`. **v3 reste la version par défaut** (`EXTRACTION_PROMPT_VERSION`) tant que la comparaison chiffrée v3 / v4 n'a pas été lancée. | CLAUDE.md : adoption de v4 seulement après évaluation, sans appel réel sans accord. Les réponses au format v1 restent valides. |
| 2026-12-23 | Horodatages calculés par le code : le texte « Nom : texte » est reconstruit depuis les segments relus (répliques consécutives fusionnées) en gardant la position de chaque segment ; la citation est retrouvée (exacte, sans casse, puis approchée) et donne le début. Introuvable : `null`. | Règle d'or : le LLM ne fournit jamais d'horodatage. |
| 2026-12-23 | Un échec de l'analyse ramène à « relecture » avec le message, sans réunion créée. | La relecture (travail humain) n'est jamais perdue. |
| 2026-12-23 | Démonstration locale : configuration `backend-demo-enregistrement` (`LLM_PROVIDER=mock`, sans authentification, sans n8n). | Montrer le parcours sans quota Gemini. |

## Phase 5 : refonte de l'interface (2026-12-23)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-23 | Direction visuelle inspirée de hinoter.com (demande de l'utilisateur) : fonds blancs, accent unique `#4255FF`, bordures fines, ombres douces, pilules. Aucune reprise de leur marque, logo, texte ou image ; logo propre (onde sonore). | Style demandé ; s'inspirer d'un style sans copier une identité. |
| 2026-12-23 | Système de design en CSS pur (`src/styles/` : jetons, base, mise en page, composants), thème clair et sombre (`prefers-color-scheme` + choix manuel mémorisé). **Aucune nouvelle dépendance** : pile de polices système, icônes SVG dessinées pour le projet. | CLAUDE.md : pas de framework lourd ; une police ou une bibliothèque d'icônes n'apportait rien d'indispensable. |
| 2026-12-23 | `src/index.css` et `components/Navbar.tsx` remplacés (signalé) par `src/styles/` et `components/Sidebar.tsx` ; `components/MeetingPoints.tsx` (phase 4) remplacé par `components/meeting/PointsPanel.tsx`. | La barre latérale et le système de design remplacent l'ancienne mise en page ; les règles métier des écrans sont conservées à l'identique (champs modifiés seuls envoyés, confirmation explicite, date recalculée par le serveur). |
| 2026-12-23 | Nouveau Tableau de bord sur `/` ; l'historique passe à `/meetings`. | Feuille de route de la phase 5. |
| 2026-12-23 | Confirmations par un dialogue `<dialog>` natif (au lieu de `window.confirm`) et notifications (toasts) partagées. | Cohérence visuelle, focus et touche Échap gérés par le navigateur. |
| 2026-12-23 | Onglet actif de la réunion dans l'URL (`?onglet=`), vue des tâches mémorisée, recherche des réunions et filtre responsable au fil de la saisie. | Ergonomie : liens directs depuis le tableau de bord et les tâches. |

## Phase 6 : CI/CD, MLOps et déploiement Azure (2026-12-27)

| Date | Décision | Raison |
|---|---|---|
| 2026-12-27 | Hébergement : **Azure** (choix de l'équipe, pack Azure for Students). API sur **App Service Linux Python 3.12**, offre B1, un seul processus Uvicorn, « Always On » ; interface sur **Static Web Apps** (gratuit) ; base **Supabase** (pooler en mode session). | Structure du TP du module (`iris-mlops`). Un seul processus : les transcriptions et envois n8n sont des tâches de fond internes. F1 (gratuit) écarté : 1 Go de disque, 60 min de calcul par jour, pas d'« Always On ». |
| 2026-12-27 | Chaîne GitHub Actions en 6 jobs : qualité (Ruff, Black) → tests sur PostgreSQL réel → SonarQube Cloud (Quality Gate bloquante) → champion MLflow → JMeter → déploiement (OIDC) avec tests de fumée. | Reprend les portes de validation du TP. OIDC : aucun mot de passe Azure dans GitHub. |
| 2026-12-27 | Reformatage unique du backend par **Black** (ligne de 100) et tri des imports par **Ruff** ; 7 imports inutilisés supprimés (vérifiés un par un). `E501` ignoré par Ruff : Black est seul juge de la longueur des lignes. Comportement inchangé (229 tests verts avant et après). | Exigence du TP ; un seul commit de mise en forme, séparé du reste. |
| 2026-12-27 | `/metrics` (`prometheus-fastapi-instrumentator`) et métriques métier (`app/metrics.py`) : éléments extraits et à vérifier par type, validations 200/409, durée et résultat des appels au LLM, durée des transcriptions, envois n8n. **Aucune donnée de réunion dans les labels** (testé). | Supervision Grafana demandée par le module. |
| 2026-12-27 | `CORS_ORIGINS` configurable (liste séparée par des virgules), défaut inchangé (`localhost:5173`, `127.0.0.1:5173`). | L'interface hébergée a une autre origine. |
| 2026-12-27 | Fournisseur `LLM_PROVIDER=mock` : renvoie une extraction **vide mais valide** (aucune décision, tâche ni point ; résumé signalé comme simulé), au lieu de lever une erreur. | Tests de charge et démonstration sans quota, sans rien inventer. Aucun test ne dépendait de l'ancien comportement. |
| 2026-12-27 | **Champion** = meilleure **configuration** mesurée, pas un modèle entraîné. Extracteur : F1 moyen (décisions + tâches) sur les 8 réunions, évaluation **complète** obligatoire, seuil `SEUIL_F1` = **0,90** (variable GitHub, modifiable), départage par l'exactitude des responsables puis le taux d'hallucination. Transcripteur : WER le plus bas sous un facteur temps réel < 1 et un plafond de mémoire, à partir des mesures réelles de la phase 3. Alias MLflow `champion` dans le Model Registry ; la CI applique `EXTRACTION_PROMPT_VERSION` du champion. | MeetingMind utilise des modèles pré-entraînés : ce qui se choisit, c'est la configuration. La CI n'appelle jamais Gemini : elle lit `evaluation/metrics/*.json` (chiffres seuls, option `--json-out` de `evaluate.py`). |
| 2026-12-27 | MLflow dans un venv dédié (`mlops/.venv`, `mlops/requirements.txt`), pas dans celui du backend. | MLflow est lourd et ne sert qu'à la sélection ; l'API n'en dépend pas. |
| 2026-12-27 | JMeter contre l'API démarrée **dans la CI** (PostgreSQL de service, LLM et transcription simulés) : santé, historique, recherche, tâches en retard, import. Seuils : erreurs ≤ 1 %, p95 ≤ 500 ms par lecture, ≤ 1 500 ms pour l'import. | On mesure notre code, sans charger un service à quota ; la latence réelle de Gemini est suivie dans Grafana. |
| 2026-12-27 | Prometheus et Grafana en Docker **sur la machine de démonstration**, qui collectent l'App Service ; tableau de bord fourni par provisionnement (`monitoring/grafana/`). | Comme le TP ; gratuit ; aucun service de supervision payant. |
| 2026-12-27 | n8n reste local : sur Azure, `N8N_WEBHOOK_URL` vide (intégration désactivée proprement). La démonstration agenda et e-mails se fait avec l'API locale. | Décision de projet : un backend hébergé ne joint pas un n8n local. |
| 2026-12-27 | **Évaluation réelle** (autorisée par l'utilisateur, 17 appels Gemini) : v3 → F1 décisions 1,00, F1 tâches 0,944, responsables 100 %, échéances 82,4 %, hallucinations 0 % ; v4 → 1,00 / 0,914 / 100 % / 81,3 % / 0 %. **Champion : v3** (F1 moyen 0,972 contre 0,957). Seuil fixé à 0,90 : les deux passent, une régression nette bloque le déploiement. | v4 ajoute points discutés et ouverts mais perd une tâche ; v3 reste la version de production, conformément à la règle « v4 seulement après comparaison chiffrée ». Chiffres seuls versionnés dans `evaluation/metrics/`. |
| 2026-12-27 | Régions : l'abonnement étudiant n'autorise que belgiumcentral, denmarkeast, canadacentral, spaincentral, austriaeast. Ressources en **Espagne Centre** (`rg-meetingmind`). Static Web Apps n'y étant pas proposé, l'interface est une **2e application du même plan B1** (Node, `pm2 serve --spa`), sans coût supplémentaire. | Stratégie Azure « Allowed resource deployment regions » ; région la plus proche du Maroc. |
| 2026-12-27 | Connexion GitHub → Azure par **identité managée affectée par l'utilisateur** (`id-github-meetingmind`) avec identifiant fédéré limité à `repo:zakaria-lab/MeetingMind:environment:production`, rôle Contributeur sur le seul groupe de ressources. | Équivalent OIDC sans inscription d'application (souvent interdite aux comptes d'école) ; aucun secret Azure dans GitHub. |
| 2026-12-27 | Whisper **simulé** sur Azure (`TRANSCRIBER=mock`) : l'audio ne quitte jamais la machine ; l'enregistrement réel se démontre en local. | Choix de l'utilisateur ; confidentialité (audio local) et offre B1. |

### 2026-12-27 : corrections exigées par la Quality Gate SonarQube Cloud

Première analyse complète dans la CI : Quality Gate refusée (note de sécurité E, 8 vulnérabilités).
- **JWT (python:S5659, `backend/app/auth.py`)** : l'algorithme n'est plus lu dans l'en-tête non vérifié
  du jeton. Il est imposé par la clé de confiance : clé JWKS trouvée → ES256/RS256 uniquement ; aucune
  clé JWKS (jeton historique sans `kid`) → HS256 avec le secret historique, seulement s'il est configuré.
  Protège contre la confusion d'algorithme. Les tests d'authentification existants passent sans changement.
- **Traversée de chemin (pythonsecurity:S8707)** dans `evaluation/evaluate.py`, `mlops/select_champion.py`,
  `performance/check_results.py` : les chemins reçus en argument sont résolus et refusés s'ils sortent du
  dépôt (`chemin_dans_le_depot`).
- **URL avec mot de passe (secrets:S6698, `backend/app/config.py`)** : exception déclarée dans
  `sonar-project.properties`. Il s'agit des identifiants du Postgres local de `docker-compose.yml`
  (développement, déjà publics dans ce fichier). Les retirer cassait la configuration locale des tests.
  Les vraies URL (Supabase) restent dans `.env` et dans l'App Service.
- Action `SonarSource/sonarqube-scan-action` passée de v5 à v6 (v5 signalée non maintenue et vulnérable).

### 2026-12-27 : n8n reste local, joint depuis Azure par un tunnel (option B)

- **Décision (choix de l'utilisateur, option B)** : n8n n'est pas hébergé. Pour les démonstrations
  avec l'API Azure, `scripts/demo-n8n-tunnel.ps1` ouvre un tunnel Cloudflare rapide (gratuit, sans
  compte) vers le n8n local et écrit `N8N_WEBHOOK_URL` sur l'App Service ; il le retire à l'arrêt.
- **Pourquoi** : respecte la règle « n8n en local », aucun coût, aucun nouvel hébergement, et le
  parcours complet (validation → agenda → e-mail → retour de l'identifiant) fonctionne depuis Azure.
- **Écartés** : héberger n8n sur Azure (mémoire du plan B1 partagée avec l'API, OAuth Google à
  reconnecter, changement de règle) ; ngrok (compte requis, adresse changeante en gratuit).
- **Sécurité** : le webhook n8n et les routes de retour restent protégés par `N8N_SHARED_SECRET`
  (en-tête `X-MeetingMind-Secret`) ; seules la réunion (id, titre, date) et les tâches transitent,
  jamais la transcription. Le tunnel n'existe que pendant la démonstration.

### 2026-12-27 : second identifiant fédéré pour GitHub Actions

La connexion OIDC du job de déploiement échouait (`AADSTS700213`) : GitHub présente désormais un sujet
avec identifiants immuables (`repo:zakaria-lab@73137187/MeetingMind@1509080747:environment:production`).
Ajout de l'identifiant fédéré `github-production-ids` avec ce sujet sur `id-github-meetingmind` ; l'ancien
est conservé. La portée reste la même : ce dépôt, environnement `production` uniquement.

### 2026-12-29 : n8n hébergé sur Azure App Service

- **Décision (choix de l'utilisateur)** : n8n est hébergé dans une web app conteneur
  `meetingmind-n8n-clkjv` (image `n8nio/n8n:2.22.6`, version figée) sur le plan `plan-meetingmind`
  déjà utilisé par l'API et l'interface. Elle remplace, pour l'API Azure, l'option B du 2026-12-27
  (tunnel vers le n8n local), qui reste le secours. Le n8n local reste la cible du développement.
- **Pourquoi** : la démonstration ne dépend plus du PC ; les rappels quotidiens de 8 h tournent
  (Always On) ; un plan App Service est facturé au plan, pas à l'application : aucun coût en plus.
- **Écarté** : Azure Container Apps (ressource de plus, une réplique toujours active pour le
  déclencheur planifié).
- **Configuration** : stockage persistant de l'App Service pour SQLite (`/home/n8n/.n8n`), clé de
  chiffrement aléatoire générée au déploiement et jamais affichée, HTTPS seul, TLS 1.2, FTP désactivé,
  télémétrie n8n désactivée, fuseau `Africa/Casablanca`, `MEETINGMIND_API_URL` = l'API Azure.
- **Sécurité** : compte propriétaire n8n à créer immédiatement ; webhook et routes de retour toujours
  protégés par `N8N_SHARED_SECRET` ; jamais de transcription envoyée.
- **Limites** : mémoire B1 (1,75 Go) partagée par trois applications ; SQLite sur stockage réseau
  (lent au premier démarrage). Pour un usage réel : n8n sur PostgreSQL.
- La règle « n8n reste en local » de `CLAUDE.md` n'a pas été modifiée (fichier de l'utilisateur).

### 2026-12-29 : API Azure branchée sur le n8n hébergé

- `N8N_SHARED_SECRET` et `N8N_WEBHOOK_URL` (n8n hébergé) définis sur l'App Service de l'API par
  l'utilisateur, workflows importés et activés. Vérifié sans afficher le secret : webhook sans secret
  → 403, avec le secret (charge utile sans tâche) → 200 ; `GET /n8n/tasks` avec le secret → 200,
  faux secret → 401.
- **Tests de fumée du déploiement** étendus : `GET /healthz/readiness` de n8n, webhook sans secret → 403,
  `GET /n8n/tasks` avec un faux secret → 401. URL de n8n : variable GitHub `AZURE_N8N_URL`, avec
  l'adresse actuelle par défaut.
- **Script de tunnel corrigé** : à l'arrêt, il retirait `N8N_WEBHOOK_URL`, ce qui aurait coupé le n8n
  hébergé. Il remet maintenant la valeur d'avant la démonstration.
- `CLAUDE.md` (fichier local, non versionné) mis à jour à la demande de l'utilisateur : la règle
  « n8n reste en local » devient « n8n hébergé sur Azure, local pour le développement ».

### 2026-12-29 : MLflow hébergé sur Azure, alimenté en direct par la CI

- **Décision (choix de l'utilisateur)** : serveur MLflow dans une web app conteneur
  `meetingmind-mlflow-clkjv` (image officielle `ghcr.io/mlflow/mlflow:v3.19.0`) sur un plan
  dédié `plan-meetingmind-mlflow` (B1, voir l'entrée « MLflow sur son propre plan » ci-dessous). Le job « champion » y écrit sur `main` :
  pendant la soutenance, un run relancé apparaît en direct dans MLflow (runs, versions, alias `champion`).
- **Pourquoi** : la base SQLite publiée en artefact ne se consulte qu'après téléchargement ; le jury
  doit voir le registre à jour en ligne. Écarté : DagsHub (compte externe en plus).
- **Sécurité** : authentification intégrée de MLflow (`--app-name basic-auth`, permission par défaut
  READ) ; mot de passe administrateur choisi par l'utilisateur, stocké seulement dans l'App Service
  (`MLFLOW_ADMIN_PASSWORD`) et dans le secret GitHub `MLFLOW_TRACKING_PASSWORD` ; le serveur refuse de
  démarrer sans lui. Clé CSRF aléatoire (`MLFLOW_FLASK_SERVER_SECRET_KEY`), jamais affichée.
  `--allowed-hosts` limité au nom de l'application. HTTPS seul, TLS 1.2, FTP désactivé.
- **Dépendance** : `Flask-WTF<2` installé au démarrage du conteneur, en paquets binaires seulement
  (`--only-binary :all:`, aucun script d'installation exécuté ; exigé par la Quality Gate, règle
  `shell:S8541`). Flask-WTF est exigé par l'authentification de MLflow 3.19 et absent de l'image officielle. `mlops/requirements.txt` épinglé sur `mlflow==3.19.0`
  pour que le client de la CI ait la même version que le serveur.
- **Pull requests** : base SQLite locale (artefact `mlflow-reports`), pour ne jamais déplacer l'alias
  `champion` sans déploiement. Chaque run porte les tags `origine`, `commit`, `branche`, `run_github`.
- **Démarrage** : script versionné dans `mlops/serveur-mlflow.sh`, déposé sur
  `/home/mlflow/demarrage.sh` (API de fichiers Kudu) par `mlops/deployer_serveur_mlflow.py` ; la
  commande de démarrage est `sh /home/mlflow/demarrage.sh`. Raison : App Service découpe la commande
  d'un conteneur sur les espaces sans tenir compte des guillemets, un `sh -c '...'` y échouait
  (« Unterminated quoted string »), alors que le même essai passait sous Docker en local.
- **Premier démarrage lent** (environ 10 minutes : installation de Flask-WTF et création des bases
  SQLite sur le stockage réseau). `WEBSITES_CONTAINER_START_TIME_LIMIT=600`.
- **Limites** : SQLite sur le stockage réseau de l'App Service (faible volume : deux runs par
  pipeline). Le mot de passe
  administrateur n'est lu qu'à la création de la base d'authentification : pour le changer ensuite,
  passer par l'API d'administration de MLflow.

### 2026-12-30 : MLflow sur son propre plan B1, en configuration légère

- **Constat** : avec MLflow sur le plan partagé, la mémoire du plan est montée à 97 % et le
  processeur à 100 %. n8n et la console d'administration ne répondaient plus, et le job « champion »
  échouait. Mesure locale (Docker, 1 processeur) : MLflow 3.19 occupe **2,1 Go** avec 2 workers et
  1,85 Go avec 1 worker. Tout vient des exécuteurs de tâches GenAI lancés par défaut. Sans eux
  (`MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false`, `MLFLOW_SERVER_JOB_ENABLE_PERIODIC_TASKS=false`) et
  avec 1 worker : **0,4 Go**, sélection complète du champion réussie.
- **Décision (choix de l'utilisateur)** : MLflow déplacé sur un plan dédié `plan-meetingmind-mlflow`
  (B1 Linux, Spain Central, environ 13 $ par mois sur le crédit Azure for Students). L'API, l'interface
  et n8n restent sur `plan-meetingmind`, revenu à son niveau habituel (82 % de mémoire, 18 % de
  processeur). En plus : 1 worker et exécuteurs de tâches désactivés.
- **Écarté** : DagsHub (gratuit, mais compte externe et données hors d'Azure), MLflow sur le PC avec
  un tunnel (PC allumé pendant la soutenance).
- **CI** : si MLflow hébergé ne répond pas sur `/health`, le job « champion » se replie sur la base
  SQLite locale (artefact `mlflow-reports`) avec un avertissement visible, et le déploiement continue.
  Le test de fumée ne fait qu'avertir quand MLflow est injoignable. S'il répond, il doit refuser
  l'accès sans identifiants (401), sinon le déploiement échoue.
- **Correction** : le mot de passe administrateur avait été ajouté sur l'API. Il a été déplacé sur
  l'application MLflow sans être affiché, puis retiré de l'API.
