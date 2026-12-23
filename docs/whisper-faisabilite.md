# Phase 3 : faisabilité de la transcription locale (Whisper)

Mesures du 22 et 23 décembre 2026, faites sur la machine de développement. Script : `scripts/whisper_benchmark.py`. Résultats bruts : `data/whisper/resultats/` (ignoré par Git).

## 1. Configuration de la machine

| Élément | Valeur |
|---|---|
| Processeur | AMD Ryzen 7 5700U, 8 cœurs / 16 threads |
| Mémoire | 15,3 Go, dont **2,6 à 3 Go libres** pendant les mesures (Docker, navigateur, VS Code ouverts) |
| GPU | AMD Radeon intégré, sans CUDA (`nvidia-smi` absent) : **CPU uniquement** |
| Disque | 165 Go libres |
| Système | Windows 11, Python 3.13.7 |
| Réseau vers Hugging Face | environ 110 Ko/s (mesuré avec `curl`) |

CTranslate2 (le moteur de faster-whisper) n'accélère que les GPU NVIDIA (CUDA). Le GPU AMD n'est pas utilisable : tout tourne sur le processeur en `int8`.

## 2. Compatibilité avec Python 3.13

Test dans un venv jetable (`.venv-whisper-test/`, ignoré par Git). Le venv du backend n'a pas été touché.

| Paquet | Version | Python 3.13 / Windows |
|---|---|---|
| faster-whisper | 1.2.1 | OK (pur Python) |
| ctranslate2 | 4.9.4 | OK (roue précompilée) ; types CPU : `float32`, `int8`, `int8_float32` |
| onnxruntime | 1.32.0 | OK (VAD Silero) |
| av (PyAV) | 19.1.0 installé par défaut | **incompatible** avec faster-whisper 1.2.1 |
| av (PyAV) | **16.1.0** | OK : WAV et WebM/Opus décodés |

**Incompatibilité constatée.** faster-whisper 1.2.1 appelle `av.open(..., metadata_errors="ignore")`, et cet argument n'existe plus depuis **PyAV 17**. J'ai vérifié dans les sources des versions publiées : il est présent jusqu'à la 16.1.0 et absent dans les 17.0.0, 18.0.0 et 19.0.0. pip installe la dernière version (19.1.0), et tout fichier audio échoue alors avec `TypeError: open() got an unexpected keyword argument 'metadata_errors'`.

Les solutions vérifiées :

- **Épingler `av>=16,<17`** (16.1.0 existe en roue `cp313-win_amd64`). Les versions 14.4.0 et 17 à 19 n'ont pas de roue `cp313` dédiée ; la 14.4.0 tente une compilation qui échoue.
- Ou passer à faster-whisper un signal déjà décodé (tableau numpy à 16 kHz). Le script le fait avec l'option `--decoder wave`.

**Conclusion : Python 3.13 convient**, à condition d'épingler PyAV. Ni une autre version de Python ni whisper.cpp ne sont nécessaires.

## 3. Échantillon et méthode

- **Texte de référence** : `data/whisper/reference_fr.txt`, 236 mots. C'est un compte rendu de réunion fictif qui contient des noms propres accentués (Valérie Moreau, Benoît Lambert, Chloé Garnier), des anglicismes (sprint, backlog), un nom de produit (MeetingMind, PostgreSQL), des nombres et des dates.
- **Audio** : synthèse vocale Windows (voix française *Hortense*), WAV PCM 16 kHz mono de **93,1 s**, plus une copie en **WebM/Opus 32 kbit/s** (le format de `MediaRecorder`), produite avec `ffmpeg`. Les fichiers audio sont ignorés par Git.
- **WER** : implémenté dans le script, sans dépendance (distance de Levenshtein sur les mots). Avant le calcul, le texte est passé en minuscules, en Unicode NFC (**accents conservés** : « Chloe » au lieu de « Chloé » compte comme une erreur), sans ponctuation ni tirets, et les élisions sont séparées (« l'équipe » donne « l' » et « équipe »). Le calcul est testé par `backend/tests/test_whisper_wer.py` (6 tests).
- **Réglages communs** : CPU, `int8`, 8 threads (un par cœur physique), `beam_size=5`, langue forcée `fr`, VAD activé. Chaque modèle est mesuré dans un **processus séparé**, pour que le pic de mémoire de l'un n'affecte pas l'autre.
- **Mode strict** (`--strict`) : `condition_on_previous_text=False`, `word_timestamps=True`, `hallucination_silence_threshold=2.0`.
- **Modèles mesurés** : `small` et `large-v3-turbo`, choisis avec l'utilisateur comme « le plus léger correct » et « le plus précis ». Ils ont été téléchargés à la main dans `models/` (ignoré par Git) à cause du débit réseau. L'empreinte SHA-256 de turbo a été vérifiée. `tiny`, `base` et `medium` n'ont pas été mesurés (voir section 6).

## 4. Mesures

### 4.1 Réglages standard (WAV)

| Modèle | Chargement (s) | Transcription (s) | Facteur temps réel | Mémoire pic (Mo) | WER | S / D / I |
|---|---|---|---|---|---|---|
| small | 1,97 | 37,36 | 0,40 | 621 | 4,1 % | 6 / 0 / 4 |
| large-v3-turbo | 6,38 | 81,03 | 0,87 | 1 815 | 2,4 % | 1 / 0 / 5 |

### 4.2 Mode strict (anti-hallucination)

| Modèle | Entrée | Chargement (s) | Transcription (s) | Facteur temps réel | Mémoire pic (Mo) | WER | S / D / I |
|---|---|---|---|---|---|---|---|
| small | WAV | 2,06 | 30,58 | 0,33 | 692 | 4,5 % | 6 / 1 / 4 |
| large-v3-turbo | WAV | 6,25 | 64,56 | 0,69 | 1 828 | **0,4 %** | 1 / 0 / 0 |
| small | WebM/Opus (PyAV 16.1) | 2,38 | 30,71 | 0,33 | 691 | 4,1 % | 6 / 0 / 4 |
| large-v3-turbo | WebM/Opus (PyAV 16.1) | 6,33 | 65,52 | 0,70 | 1 816 | **0,4 %** | 1 / 0 / 0 |

Facteur temps réel = durée de traitement / durée de l'audio. Avec 0,70, une réunion d'une heure demande environ 42 minutes de calcul.

### 4.3 Erreurs observées

**large-v3-turbo**
- En réglages standard, il ajoute à la fin une phrase qui n'existe pas dans l'audio : « Sous-titrage Société Radio-Canada » (5 insertions). C'est une hallucination connue de Whisper sur les silences, apprise sur des sous-titres de télévision. **Le mode strict la supprime.**
- En mode strict, il ne reste qu'une erreur : « PostgreSQL » transcrit « PostGRSQL ». Les noms propres accentués (Benoît, Chloé, Valérie Moreau) sont justes.

**small**
- Il transcrit « Chloé Garnier » en « Clau et Garnier », ce qui fait **disparaître le nom d'une responsable de tâche**.
- Il écrit « Benoit » au lieu de « Benoît ».
- Il transcrit « MeetingMind » en « Meet-In-Mind » et « PostgreSQL » en « Post-JRSQL ».
- Il fait des fautes d'accord : « ses » au lieu de « ces », « proposent » au lieu de « propose ».
- Le mode strict ne l'améliore pas.

## 5. Limites constatées

1. **L'échantillon est optimiste.** Une voix de synthèse est claire et régulière, et ne contient ni bruit, ni chevauchement de paroles, ni accent, ni hésitation. Sur une vraie réunion, le WER sera plus élevé, en particulier pour `small`. Il faut le mesurer sur un enregistrement réel (même script, voir section 7) avant de figer le choix. Cette mesure est prévue en phase 6.
2. **Noms propres.** C'est le point faible de `small`, et c'est grave pour MeetingMind : un responsable mal transcrit devient un responsable absent ou faux. La relecture obligatoire de la phase 4 (renommage des intervenants, segments éditables) et les garde-fous existants (responsable absent des locuteurs : `a_verifier`) restent indispensables.
3. **Mélange de langues.** Les anglicismes courants (sprint, backlog) sont bien reconnus par les deux modèles. Les noms de produits et les sigles techniques le sont moins (PostgreSQL). Une liste de termes passée par `initial_prompt` est une piste à tester en phase 4.
4. **Hallucinations.** Les réglages standard peuvent inventer du texte sur les silences. C'est contraire à la règle d'or : le mode strict doit être activé par défaut.
5. **Mémoire.** Turbo occupe environ 1,8 Go, alors qu'il ne restait que 2,6 à 3 Go libres avec les outils de développement ouverts. C'est suffisant, mais juste : il faut un modèle de repli configurable.
6. **Durée de traitement.** Avec un facteur de 0,70, une réunion de 2 heures demande environ 1 h 25 de calcul après coup. La transcription doit donc être asynchrone, et idéalement commencer pendant l'enregistrement, morceau par morceau (phase 4).
7. **Réseau.** À environ 110 Ko/s, le téléchargement automatique d'un modèle au démarrage n'est pas envisageable. Les modèles doivent être fournis localement (dossier `models/` ou cache), et le chargement doit se faire sans réseau (`local_files_only`).
8. **Diarisation.** Whisper ne sépare pas les locuteurs : c'est hors du périmètre de cette mesure (voir phase 4).

## 6. Écarts avec le cahier des charges

- **`tiny`, `base` et `medium` non mesurés.** L'utilisateur a choisi de ne télécharger que les deux meilleurs candidats pour le français, compte tenu du débit réseau. `tiny` et `base` sont attendus moins bons que `small`, qui fait déjà des erreurs sur les noms propres. `medium` est plus lent que turbo pour une précision comparable ou inférieure. Si une comparaison complète est demandée pour le rapport d'école : `tiny` fait environ 75 Mo et `base` environ 145 Mo, mesurables avec la même commande.
- **Mesure du WER sur un échantillon synthétique**, et non sur un enregistrement humain (voir la limite 1).

## 7. Recommandation

**Par défaut : `large-v3-turbo`, CPU, `int8`, 8 threads, `beam_size=5`, langue `fr`, VAD activé, mode strict activé.**

- WER de 0,4 % sur l'échantillon (contre 4,1 à 4,5 % pour `small`), noms propres accentués corrects, aucune hallucination en mode strict.
- Facteur temps réel de 0,70 (environ 42 min de calcul pour une heure de réunion), 1,8 Go de mémoire, chargement en 6 s.

**Repli : `small`** (facteur 0,33, soit environ 20 min de calcul par heure ; 0,7 Go), à utiliser si la machine manque de mémoire ou si la vitesse prime. Avec `small`, la relecture des noms est encore plus nécessaire.

Paramétrage prévu pour la phase 4 (variables d'environnement, valeurs par défaut) :

| Variable | Défaut proposé |
|---|---|
| `WHISPER_MODEL` | `models/faster-whisper-large-v3-turbo` (nom ou dossier local) |
| `WHISPER_DEVICE` | `cpu` |
| `WHISPER_COMPUTE_TYPE` | `int8` |
| `WHISPER_THREADS` | `8` |
| `WHISPER_BEAM_SIZE` | `5` |
| `WHISPER_STRICT` | `true` |

Dépendances à ajouter au backend en phase 4 : `faster-whisper==1.2.1` et `av>=16,<17`, l'épinglage de PyAV étant obligatoire (section 2).

**Verdict : la transcription locale est viable sur cette machine.** La phase 4 peut s'appuyer sur `FasterWhisperTranscriber`, sans fournisseur externe. Il faudra reconfirmer le WER sur un enregistrement réel.

## 8. Reproduire les mesures

```powershell
py -3.13 -m venv .venv-whisper-test
.\.venv-whisper-test\Scripts\python.exe -m pip install faster-whisper psutil "av>=16,<17"
$env:HF_HUB_OFFLINE = "1"
.\.venv-whisper-test\Scripts\python.exe scripts\whisper_benchmark.py --audio data\whisper\echantillon_tts_fr.webm --reference data\whisper\reference_fr.txt --models models\faster-whisper-small models\faster-whisper-large-v3-turbo --local-only --strict
```

L'audio de synthèse se régénère à partir du texte de référence avec la voix Windows *Hortense* (`System.Speech`, 16 kHz, 16 bits, mono). Pour un enregistrement réel, lire `reference_fr.txt` à voix normale, l'enregistrer en WAV ou WebM et passer ce fichier à `--audio`.
