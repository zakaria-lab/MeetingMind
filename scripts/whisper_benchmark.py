"""Mesure de faisabilité de faster-whisper sur la machine locale (phase 3).

Pour chaque taille de modèle : temps de chargement, durée de transcription,
facteur temps réel (durée de traitement / durée de l'audio), pic de mémoire
du processus et taux d'erreur de mots (WER) par rapport à un texte de référence.

Chaque modèle est mesuré dans un sous-processus distinct, pour que le pic de
mémoire de l'un ne fausse pas celui du suivant.

Le WER est implémenté ici (distance de Levenshtein sur les mots), sans
dépendance : les fonctions ``normalize_text`` et ``word_error_rate`` n'ont
besoin que de la bibliothèque standard et sont testées par pytest.

À lancer avec le venv jetable (jamais celui du backend) :

    .venv-whisper-test\\Scripts\\python.exe scripts\\whisper_benchmark.py ^
        --audio data\\whisper\\echantillon_tts_fr.wav ^
        --reference data\\whisper\\reference_fr.txt --models tiny base small medium
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import json
import logging
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import unicodedata

logger = logging.getLogger("whisper_benchmark")

APOSTROPHES = "\u2019\u2018\u02bc`\u00b4"
# Tout ce qui n'est ni lettre, ni chiffre, ni apostrophe devient un séparateur.
NON_WORD = re.compile(r"[^\w']+", re.UNICODE)


# --------------------------------------------------------------------------
# WER (sans dépendance)
# --------------------------------------------------------------------------


def normalize_text(text: str) -> list[str]:
    """Normalise un texte en liste de mots pour le calcul du WER.

    Minuscules, Unicode NFC (accents conservés), apostrophes typographiques
    unifiées, ponctuation et tirets retirés. Les élisions sont séparées
    (« l'équipe » -> « l' », « équipe ») pour qu'une erreur sur l'article ne
    compte pas comme une erreur sur le nom.
    """
    text = unicodedata.normalize("NFC", text).lower()
    for apostrophe in APOSTROPHES:
        text = text.replace(apostrophe, "'")
    text = text.replace("_", " ")
    words: list[str] = []
    for chunk in NON_WORD.split(text):
        for part in re.findall(r"[^']+'|[^']+", chunk):
            part = part.strip()
            if part and part != "'":
                words.append(part)
    return words


@dataclass
class WerResult:
    """Résultat détaillé d'un calcul de WER."""

    wer: float
    substitutions: int
    deletions: int
    insertions: int
    reference_words: int
    errors: list[tuple[str, str]] = field(default_factory=list)


def word_error_rate(reference: str, hypothesis: str) -> WerResult:
    """Calcule le WER = (S + D + I) / N par programmation dynamique.

    ``errors`` liste les écarts alignés (mot de référence, mot reconnu), avec
    une chaîne vide pour une suppression ou une insertion.
    """
    ref = normalize_text(reference)
    hyp = normalize_text(hypothesis)
    rows, cols = len(ref) + 1, len(hyp) + 1
    # cost[i][j] : distance entre ref[:i] et hyp[:j]
    cost = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        cost[i][0] = i
    for j in range(cols):
        cost[0][j] = j
    for i in range(1, rows):
        for j in range(1, cols):
            substitution = cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1])
            cost[i][j] = min(substitution, cost[i - 1][j] + 1, cost[i][j - 1] + 1)

    substitutions = deletions = insertions = 0
    errors: list[tuple[str, str]] = []
    i, j = len(ref), len(hyp)
    while i > 0 or j > 0:
        if i > 0 and j > 0 and cost[i][j] == cost[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            if ref[i - 1] != hyp[j - 1]:
                substitutions += 1
                errors.append((ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and cost[i][j] == cost[i - 1][j] + 1:
            deletions += 1
            errors.append((ref[i - 1], ""))
            i -= 1
        else:
            insertions += 1
            errors.append(("", hyp[j - 1]))
            j -= 1
    errors.reverse()
    total = len(ref)
    wer = (substitutions + deletions + insertions) / total if total else float(bool(hyp))
    return WerResult(wer, substitutions, deletions, insertions, total, errors)


# --------------------------------------------------------------------------
# Mesure d'un modèle (sous-processus)
# --------------------------------------------------------------------------


class PeakMemory:
    """Échantillonne la mémoire résidente du processus pour en garder le pic."""

    def __init__(self, interval: float = 0.05) -> None:
        import psutil  # dépendance du venv jetable uniquement

        self._process = psutil.Process()
        self._interval = interval
        self._stop = threading.Event()
        self.peak = self._process.memory_info().rss
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.peak = max(self.peak, self._process.memory_info().rss)
            time.sleep(self._interval)

    def __enter__(self) -> "PeakMemory":
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop.set()
        self._thread.join()


def audio_duration(path: Path) -> float:
    """Durée de l'audio en secondes (lue par PyAV, livré avec faster-whisper)."""
    import av

    with av.open(str(path)) as container:
        return float(container.duration) / av.time_base


def load_wav_16k_mono(path: Path):
    """Lit un WAV PCM 16 bits, 16 kHz, mono, sans PyAV (bibliothèque standard + numpy).

    Contournement de l'incompatibilité faster-whisper 1.2.1 / PyAV >= 15
    (argument ``metadata_errors`` supprimé de ``av.open``) : Whisper reçoit
    directement le signal, comme le ferait ``decode_audio``.
    """
    import wave

    import numpy as np

    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Le décodeur « wave » exige un WAV PCM 16 bits, 16 kHz, mono.")
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def measure_model(args: argparse.Namespace) -> dict:
    """Charge un modèle, transcrit l'audio et renvoie les mesures."""
    from faster_whisper import WhisperModel

    audio = Path(args.audio)
    reference = Path(args.reference).read_text(encoding="utf-8")
    if args.decoder == "wave":
        samples = load_wav_16k_mono(audio)
        duration = len(samples) / 16000
        audio_input = samples
    else:
        duration = audio_duration(audio)
        audio_input = str(audio)

    with PeakMemory() as memory:
        start = time.perf_counter()
        model = WhisperModel(
            args.one_model,
            device=args.device,
            compute_type=args.compute_type,
            cpu_threads=args.threads,
            local_files_only=args.local_only,
        )
        load_seconds = time.perf_counter() - start

        start = time.perf_counter()
        segments, info = model.transcribe(
            audio_input,
            language=args.language,
            beam_size=args.beam_size,
            vad_filter=True,
            # Mode strict : limite les hallucinations (texte inventé sur les
            # silences, ex. « Sous-titrage Société Radio-Canada »).
            # hallucination_silence_threshold n'agit qu'avec word_timestamps.
            condition_on_previous_text=not args.strict,
            word_timestamps=args.strict,
            hallucination_silence_threshold=2.0 if args.strict else None,
        )
        text = " ".join(segment.text.strip() for segment in segments)  # générateur : la transcription a lieu ici
        transcribe_seconds = time.perf_counter() - start

    result = word_error_rate(reference, text)
    return {
        "modele": Path(args.one_model).name,  # nom court si un dossier local est fourni
        "appareil": args.device,
        "calcul": args.compute_type,
        "decodeur": args.decoder,
        "strict": args.strict,
        "threads": args.threads,
        "beam_size": args.beam_size,
        "duree_audio_s": round(duration, 2),
        "chargement_s": round(load_seconds, 2),
        "transcription_s": round(transcribe_seconds, 2),
        "facteur_temps_reel": round(transcribe_seconds / duration, 3),
        "memoire_pic_mo": round(memory.peak / 2**20),
        "langue_detectee": info.language,
        "wer": round(result.wer, 4),
        "substitutions": result.substitutions,
        "suppressions": result.deletions,
        "insertions": result.insertions,
        "mots_reference": result.reference_words,
        "ecarts": result.errors,
        "transcription": text,
    }


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------


def run_in_subprocess(model: str, args: argparse.Namespace) -> dict:
    """Mesure un modèle dans un processus Python neuf (mémoire indépendante)."""
    command = [
        sys.executable, __file__,
        "--one-model", model,
        "--audio", args.audio,
        "--reference", args.reference,
        "--device", args.device,
        "--compute-type", args.compute_type,
        "--threads", str(args.threads),
        "--beam-size", str(args.beam_size),
        "--language", args.language,
        "--decoder", args.decoder,
    ]
    if args.strict:
        command.append("--strict")
    if args.local_only:
        command.append("--local-only")
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    if completed.returncode != 0:
        tail = completed.stderr.strip().splitlines()[-3:]
        return {"modele": Path(model).name, "erreur": " | ".join(tail) or f"code {completed.returncode}"}
    return json.loads(completed.stdout.strip().splitlines()[-1])


def markdown_table(results: list[dict]) -> str:
    """Tableau Markdown des mesures, prêt à coller dans le rapport."""
    lines = [
        "| Modèle | Chargement (s) | Transcription (s) | Facteur temps réel | Mémoire pic (Mo) | WER | S / D / I |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if "erreur" in r:
            lines.append(f"| {r['modele']} | échec : {r['erreur']} | | | | | |")
            continue
        lines.append(
            f"| {r['modele']} | {r['chargement_s']} | {r['transcription_s']} | "
            f"{r['facteur_temps_reel']} | {r['memoire_pic_mo']} | {r['wer']:.1%} | "
            f"{r['substitutions']} / {r['suppressions']} / {r['insertions']} |"
        )
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Arguments de la ligne de commande."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--audio", required=True, help="Fichier audio (wav, mp3, webm…)")
    parser.add_argument("--reference", required=True, help="Texte de référence (UTF-8)")
    parser.add_argument(
        "--models", nargs="+", default=["tiny", "base", "small"],
        help="Noms de modèles (téléchargés au besoin) ou dossiers locaux (models/faster-whisper-small)",
    )
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--compute-type", default="int8")
    parser.add_argument("--threads", type=int, default=8, help="Threads CPU (défaut : 8 = cœurs physiques)")
    parser.add_argument("--beam-size", type=int, default=5)
    parser.add_argument("--language", default="fr")
    parser.add_argument(
        "--decoder", choices=["av", "wave"], default="av",
        help="av : décodage de faster-whisper (PyAV) ; wave : WAV 16 kHz mono lu sans PyAV",
    )
    parser.add_argument("--local-only", action="store_true", help="N'utilise que les modèles déjà téléchargés")
    parser.add_argument(
        "--strict", action="store_true",
        help="Réglages anti-hallucination (pas de conditionnement sur le texte précédent, seuil de silence)",
    )
    parser.add_argument("--output", default="data/whisper/resultats", help="Dossier des résultats (ignoré par Git)")
    parser.add_argument("--one-model", help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée : un modèle (sous-processus) ou l'ensemble des mesures."""
    args = parse_args(argv)
    if args.one_model:
        print(json.dumps(measure_model(args), ensure_ascii=False))
        return 0

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    results = []
    for model in args.models:
        logger.info("Mesure du modèle %s…", model)
        result = run_in_subprocess(model, args)
        if "erreur" in result:
            logger.error("  échec : %s", result["erreur"])
        else:
            logger.info(
                "  chargement %.1f s, transcription %.1f s (x%.2f temps réel), %d Mo, WER %.1f %%",
                result["chargement_s"], result["transcription_s"], result["facteur_temps_reel"],
                result["memoire_pic_mo"], result["wer"] * 100,
            )
        results.append(result)

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    stem = Path(args.audio).stem
    (output / f"{stem}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    table = markdown_table(results)
    (output / f"{stem}.md").write_text(table + "\n", encoding="utf-8")
    print(table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
