"""Script d'évaluation reproductible du pipeline d'extraction de MeetingMind AI.

Mesure la précision, le rappel, le F1-score, l'exactitude des attributs
(responsable, échéance) et le taux d'hallucination par rapport à la vérité terrain.
Gère un cache disque persistant, le respect des quotas (limite, pause 5s) et
l'interruption propre en cas d'erreur 429.
"""

import argparse
from datetime import date, datetime
from difflib import SequenceMatcher
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

# Configuration des chemins d'importation vers le backend
CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
BACKEND_DIR = PROJECT_ROOT / "backend"


def chemin_dans_le_depot(valeur: "str | Path") -> Path:
    """Résout un chemin reçu en argument et refuse ce qui sort du dépôt.

    Protection contre la traversée de chemin (``../``) : les scripts ne lisent et
    n'écrivent que dans le dépôt.
    """
    chemin = (Path.cwd() / valeur).resolve()
    if not chemin.is_relative_to(PROJECT_ROOT):
        raise SystemExit(f"Chemin refusé, hors du dépôt : {valeur}")
    return chemin
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Chargement du fichier .env racine s'il existe
try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

from app.config import settings
from app.schemas import ExtractedDecision, ExtractedTask, ExtractionResult
from app.services.dates import normalize_deadline
from app.services.extraction import ExtractionError, extract
from app.services.llm_client import LLMClient, get_llm_client

logger = logging.getLogger("evaluate")
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

# Date de référence standard du jeu de test
REFERENCE_MEETING_DATE = date(2026, 11, 17)
MATCH_SIMILARITY_THRESHOLD = 0.70


# ==============================================================================
# 1. Gestion du Cache Disque
# ==============================================================================


def compute_cache_key(model_name: str, prompt_version: str, transcript: str) -> str:
    """Calcule la clé de hachage SHA-256 unique pour une transcription donnée."""
    raw_key = f"{model_name.strip()}:{prompt_version.strip()}:{transcript.strip()}"
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def get_cached_result(cache_dir: Path, cache_key: str) -> Optional[ExtractionResult]:
    """Récupère le résultat extrait depuis le cache disque s'il existe."""
    cache_file = cache_dir / f"{cache_key}.json"
    if cache_file.is_file():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            return ExtractionResult.model_validate(data["result"])
        except Exception as e:
            logger.warning("Échec de lecture du cache pour la clé %s : %s", cache_key, e)
    return None


def save_cached_result(
    cache_dir: Path,
    cache_key: str,
    model_name: str,
    prompt_version: str,
    result: ExtractionResult,
) -> None:
    """Sauvegarde le résultat d'extraction dans le cache disque."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{cache_key}.json"
    payload = {
        "key": cache_key,
        "model": model_name,
        "prompt_version": prompt_version,
        "created_at": datetime.now().isoformat(),
        "result": result.model_dump(),
    }
    cache_file.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# ==============================================================================
# 2. Métriques et Appariement
# ==============================================================================


def normalize_spaces(text: str) -> str:
    """Normalise les espaces et retours à la ligne en minuscules."""
    return " ".join(text.split()).strip().lower()


def match_items(
    extracted_items: List[Any],
    annotated_items: List[Any],
    text_attr: str = "texte",
) -> Tuple[List[Tuple[Any, Any]], List[Any], List[Any]]:
    """Apparie les éléments extraits et annotés de façon univoque.

    Critères d'appariement :
    1. Citation source identique (après normalisation des espaces).
    2. À défaut, similarité textuelle >= 0.70 sur le texte ou la source.

    Returns:
        Tuple: (matched_pairs, unmatched_extracted [FP], unmatched_annotated [FN])
    """
    candidates = []

    for i, ext in enumerate(extracted_items):
        ext_source = normalize_spaces(ext.source)
        ext_text = normalize_spaces(getattr(ext, text_attr))

        for j, ann in enumerate(annotated_items):
            ann_source = normalize_spaces(ann.source)
            ann_text = normalize_spaces(getattr(ann, text_attr))

            # 1. Correspondance exacte sur la source
            if ext_source == ann_source:
                score = 1.0
                candidates.append((score, i, j))
                continue

            # 2. Similarité textuelle sur le contenu ou la source
            text_sim = SequenceMatcher(None, ext_text, ann_text).ratio()
            src_sim = SequenceMatcher(None, ext_source, ann_source).ratio()
            best_sim = max(text_sim, src_sim)

            if best_sim >= MATCH_SIMILARITY_THRESHOLD:
                candidates.append((best_sim, i, j))

    # Tri glouton par score décroissant
    candidates.sort(key=lambda x: x[0], reverse=True)

    matched_pairs: List[Tuple[Any, Any]] = []
    used_ext = set()
    used_ann = set()

    for _, i, j in candidates:
        if i not in used_ext and j not in used_ann:
            used_ext.add(i)
            used_ann.add(j)
            matched_pairs.append((extracted_items[i], annotated_items[j]))

    unmatched_ext = [ext for i, ext in enumerate(extracted_items) if i not in used_ext]
    unmatched_ann = [ann for j, ann in enumerate(annotated_items) if j not in used_ann]

    return matched_pairs, unmatched_ext, unmatched_ann


def compute_prf1(tp: int, fp: int, fn: int) -> Tuple[float, float, float]:
    """Calcule Précision, Rappel et F1-score."""
    precision = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1


def detect_hallucinations(extracted_items: List[Any], transcript: str) -> List[Any]:
    """Détecte les éléments dont la citation source est absente de la transcription (avant garde-fous)."""
    norm_transcript = normalize_spaces(transcript)
    hallucinated = []
    for item in extracted_items:
        norm_source = normalize_spaces(item.source)
        if norm_source not in norm_transcript:
            hallucinated.append(item)
    return hallucinated


def parse_date_safely(date_val: Any) -> Optional[date]:
    """Convertit une valeur de date en objet date si nécessaire."""
    if not date_val:
        return None
    if isinstance(date_val, date):
        return date_val
    if isinstance(date_val, str):
        try:
            return date.fromisoformat(date_val.strip())
        except ValueError:
            return None
    return None


# ==============================================================================
# 3. Évaluation d'une réunion individuelle
# ==============================================================================


class TranscriptEvaluationResult:
    """Résultat de l'évaluation sur une transcription."""

    def __init__(self, filename: str):
        self.filename = filename
        self.decisions_tp = 0
        self.decisions_fp = 0
        self.decisions_fn = 0
        self.tasks_tp = 0
        self.tasks_fp = 0
        self.tasks_fn = 0
        self.correct_responsables = 0
        self.correct_deadlines = 0
        self.hallucinated_count = 0
        self.total_extracted = 0
        self.discrepancies: List[str] = []

    @property
    def decisions_prf1(self) -> Tuple[float, float, float]:
        return compute_prf1(self.decisions_tp, self.decisions_fp, self.decisions_fn)

    @property
    def tasks_prf1(self) -> Tuple[float, float, float]:
        return compute_prf1(self.tasks_tp, self.tasks_fp, self.tasks_fn)

    @property
    def acc_responsable(self) -> float:
        return (
            self.correct_responsables / self.tasks_tp
            if self.tasks_tp > 0
            else 1.0
        )

    @property
    def acc_deadline(self) -> float:
        return (
            self.correct_deadlines / self.tasks_tp
            if self.tasks_tp > 0
            else 1.0
        )

    @property
    def hallucination_rate(self) -> float:
        return (
            self.hallucinated_count / self.total_extracted
            if self.total_extracted > 0
            else 0.0
        )


def evaluate_single_transcript(
    transcript_name: str,
    transcript_text: str,
    ground_truth: ExtractionResult,
    extracted: ExtractionResult,
    ref_date: date = REFERENCE_MEETING_DATE,
) -> TranscriptEvaluationResult:
    """Compare une extraction avec la vérité terrain et calcule l'ensemble des métriques."""
    res = TranscriptEvaluationResult(filename=transcript_name)

    # 1. Décisions
    matched_dec, fp_dec, fn_dec = match_items(
        extracted.decisions, ground_truth.decisions, text_attr="texte"
    )
    res.decisions_tp = len(matched_dec)
    res.decisions_fp = len(fp_dec)
    res.decisions_fn = len(fn_dec)

    for item in fp_dec:
        res.discrepancies.append(
            f"[Faux Positif - Décision] Non annotée : « {item.texte} » (source : « {item.source} »)"
        )
    for item in fn_dec:
        res.discrepancies.append(
            f"[Faux Négatif - Décision] Manquée : « {item.texte} »"
        )

    # 2. Tâches
    matched_tasks, fp_tasks, fn_tasks = match_items(
        extracted.taches, ground_truth.taches, text_attr="description"
    )
    res.tasks_tp = len(matched_tasks)
    res.tasks_fp = len(fp_tasks)
    res.tasks_fn = len(fn_tasks)

    for item in fp_tasks:
        res.discrepancies.append(
            f"[Faux Positif - Tâche] Non annotée : « {item.description} » (resp : {item.responsable})"
        )
    for item in fn_tasks:
        res.discrepancies.append(
            f"[Faux Négatif - Tâche] Manquée : « {item.description} »"
        )

    # 3. Exactitude Responsable et Échéance sur les tâches appariées
    for ext_task, ann_task in matched_tasks:
        # Responsable
        ext_resp = normalize_spaces(ext_task.responsable) if ext_task.responsable else None
        ann_resp = normalize_spaces(ann_task.responsable) if ann_task.responsable else None
        if ext_resp == ann_resp:
            res.correct_responsables += 1
        else:
            res.discrepancies.append(
                f"[Écart Responsable] Tâche « {ann_task.description} » : extrait='{ext_task.responsable}' vs annoté='{ann_task.responsable}'"
            )

        # Échéance calculée par normalize_deadline
        ext_calc_date = normalize_deadline(ext_task.echeance_texte, meeting_date=ref_date)
        ann_date = parse_date_safely(ann_task.echeance_date)
        if ext_calc_date == ann_date:
            res.correct_deadlines += 1
        else:
            res.discrepancies.append(
                f"[Écart Échéance] Tâche « {ann_task.description} » : calculé='{ext_calc_date}' vs annoté='{ann_date}' (texte: '{ext_task.echeance_texte}')"
            )

    # 4. Détection d'hallucinations avant garde-fous
    all_extracted = extracted.decisions + extracted.taches
    res.total_extracted = len(all_extracted)
    hallucinated = detect_hallucinations(all_extracted, transcript_text)
    res.hallucinated_count = len(hallucinated)

    for h in hallucinated:
        txt = getattr(h, "texte", getattr(h, "description", "inconnu"))
        res.discrepancies.append(
            f"[Hallucination] Citation source non retrouvée dans le texte : « {h.source} » (élément : « {txt} »)"
        )

    return res


# ==============================================================================
# 4. Orchestration globale et Rapport Markdown
# ==============================================================================


def is_rate_limit_error(exc: Exception) -> bool:
    """Détecte si une exception correspond à une erreur de quota ou de rate limit 429."""
    msg = str(exc).lower()
    return "429" in msg or "resource_exhausted" in msg or "rate limit" in msg or "quota" in msg


def compute_global_metrics(
    model_name: str,
    prompt_version: str,
    results: List[TranscriptEvaluationResult],
    n_target: int,
    stopped_early_due_to_quota: bool,
) -> dict[str, Any]:
    """Métriques globales chiffrées (micro-moyennes), sans aucun texte extrait.

    Ce dictionnaire est exporté en JSON (option ``--json-out``) pour la sélection
    du champion dans MLflow : il ne contient que des nombres, jamais de réponse du LLM.
    """
    dec = compute_prf1(
        sum(r.decisions_tp for r in results),
        sum(r.decisions_fp for r in results),
        sum(r.decisions_fn for r in results),
    )
    tsk_tp = sum(r.tasks_tp for r in results)
    tsk = compute_prf1(
        tsk_tp, sum(r.tasks_fp for r in results), sum(r.tasks_fn for r in results)
    )
    tot_items = sum(r.total_extracted for r in results)
    tot_hallu = sum(r.hallucinated_count for r in results)
    return {
        "model": model_name,
        "prompt_version": prompt_version,
        "n_reunions": len(results),
        "n_reunions_prevues": n_target,
        "complet": (not stopped_early_due_to_quota) and len(results) == n_target,
        "decisions": {"precision": dec[0], "rappel": dec[1], "f1": dec[2]},
        "taches": {
            "precision": tsk[0],
            "rappel": tsk[1],
            "f1": tsk[2],
            "exactitude_responsable": (
                sum(r.correct_responsables for r in results) / tsk_tp if tsk_tp else 1.0
            ),
            "exactitude_echeance": (
                sum(r.correct_deadlines for r in results) / tsk_tp if tsk_tp else 1.0
            ),
        },
        "hallucinations_avant_garde_fous": tot_hallu / tot_items if tot_items else 0.0,
        "elements_extraits": tot_items,
    }


def format_results_markdown(
    model_name: str,
    prompt_version: str,
    results: List[TranscriptEvaluationResult],
    all_transcript_names: List[str],
    stopped_early_due_to_quota: bool = False,
) -> str:
    """Génère le bloc de rapport Markdown complet."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    md = []
    md.append(f"## Évaluation — Modèle : `{model_name}` | Prompt : `{prompt_version}` | Date : `{now_str}`\n")

    if stopped_early_due_to_quota:
        processed_set = {r.filename for r in results}
        remaining = [name for name in all_transcript_names if name not in processed_set]
        md.append(
            "> [!WARNING]\n"
            f"> **Interruption sur quota atteint (429)** : {len(results)} réunions traitées sur {len(all_transcript_names)}.\n"
            f"> Réunions restantes à exécuter ultérieurement : `{', '.join(remaining)}`.\n\n"
        )

    # Tableau récapitulatif
    md.append("| Réunion | Décisions (P / R / F1) | Tâches (P / R / F1) | Exact. Resp. | Exact. Échéance | Hallucinations |")
    md.append("| :--- | :---: | :---: | :---: | :---: | :---: |")

    # Agrégateurs globaux
    tot_dec_tp = sum(r.decisions_tp for r in results)
    tot_dec_fp = sum(r.decisions_fp for r in results)
    tot_dec_fn = sum(r.decisions_fn for r in results)

    tot_tsk_tp = sum(r.tasks_tp for r in results)
    tot_tsk_fp = sum(r.tasks_fp for r in results)
    tot_tsk_fn = sum(r.tasks_fn for r in results)

    tot_resp_ok = sum(r.correct_responsables for r in results)
    tot_dead_ok = sum(r.correct_deadlines for r in results)

    tot_hallu = sum(r.hallucinated_count for r in results)
    tot_items = sum(r.total_extracted for r in results)

    for r in results:
        dp, dr, df1 = r.decisions_prf1
        tp, tr, tf1 = r.tasks_prf1
        md.append(
            f"| `{r.filename}` | {dp*100:.1f}% / {dr*100:.1f}% / **{df1:.2f}** | "
            f"{tp*100:.1f}% / {tr*100:.1f}% / **{tf1:.2f}** | "
            f"{r.acc_responsable*100:.1f}% | {r.acc_deadline*100:.1f}% | "
            f"{r.hallucination_rate*100:.1f}% ({r.hallucinated_count}) |"
        )

    # Ligne globale
    g_dp, g_dr, g_df1 = compute_prf1(tot_dec_tp, tot_dec_fp, tot_dec_fn)
    g_tp, g_tr, g_tf1 = compute_prf1(tot_tsk_tp, tot_tsk_fp, tot_tsk_fn)
    g_acc_resp = (tot_resp_ok / tot_tsk_tp * 100) if tot_tsk_tp > 0 else 100.0
    g_acc_dead = (tot_dead_ok / tot_tsk_tp * 100) if tot_tsk_tp > 0 else 100.0
    g_hallu_rate = (tot_hallu / tot_items * 100) if tot_items > 0 else 0.0

    md.append(
        f"| **GLOBAL ({len(results)} réunions)** | "
        f"**{g_dp*100:.1f}% / {g_dr*100:.1f}% / {g_df1:.2f}** | "
        f"**{g_tp*100:.1f}% / {g_tr*100:.1f}% / {g_tf1:.2f}** | "
        f"**{g_acc_resp:.1f}%** | **{g_acc_dead:.1f}%** | "
        f"**{g_hallu_rate:.1f}% ({tot_hallu})** |"
    )

    # Section détaillée des écarts
    md.append("\n### Analyse détaillée des écarts constatés\n")
    has_any_discrepancy = False
    for r in results:
        if r.discrepancies:
            has_any_discrepancy = True
            md.append(f"#### `{r.filename}`")
            for disc in r.discrepancies:
                md.append(f"- {disc}")
            md.append("")

    if not has_any_discrepancy:
        md.append("- Aucun écart constaté sur l'ensemble des réunions évaluées.\n")

    md.append("\n---\n")
    return "\n".join(md)


def run_evaluation(
    model_name: Optional[str] = None,
    prompt_version: str = "v3",
    limit: Optional[int] = None,
    only_subset: Optional[List[str]] = None,
    cache_dir_path: Optional[Path] = None,
    results_file_path: Optional[Path] = None,
    pause_seconds: float = 5.0,
    llm_client: Optional[LLMClient] = None,
    json_out_path: Optional[Path] = None,
) -> Tuple[List[TranscriptEvaluationResult], bool]:
    """Exécute l'évaluation globale sur le jeu de données avec cache et gestion des quotas."""
    model = model_name or settings.LLM_MODEL
    cache_dir = cache_dir_path or (PROJECT_ROOT / "evaluation" / "cache")
    results_file = results_file_path or (PROJECT_ROOT / "evaluation" / "results.md")

    transcripts_dir = PROJECT_ROOT / "data" / "transcripts"
    annotations_dir = PROJECT_ROOT / "data" / "annotations"

    # Récupération des fichiers disponibles
    available_files = sorted(
        [f.stem for f in transcripts_dir.glob("*.txt")]
    )

    if only_subset:
        target_files = [
            f for f in available_files
            if any(sub.lower() in f.lower() for sub in only_subset)
        ]
    else:
        target_files = available_files

    if not target_files:
        logger.warning("Aucun fichier de transcription trouvé correspondant aux critères.")
        return [], False

    client = llm_client or get_llm_client()

    eval_results: List[TranscriptEvaluationResult] = []
    real_calls_count = 0
    stopped_on_quota = False

    print(f"\n=======================================================")
    print(f" Démarrage de l'évaluation reproductible MeetingMind AI")
    print(f" Modèle : {model} | Prompt : {prompt_version}")
    print(f" Transcriptions ciblées : {len(target_files)}")
    print(f" Limite d'appels réels : {limit if limit is not None else 'Aucune'}")
    print(f"=======================================================\n")

    for idx, fname in enumerate(target_files, 1):
        txt_path = transcripts_dir / f"{fname}.txt"
        json_path = annotations_dir / f"{fname}.json"

        if not txt_path.is_file() or not json_path.is_file():
            logger.warning("Fichiers incomplets pour %s, passage au suivant.", fname)
            continue

        transcript_text = txt_path.read_text(encoding="utf-8")
        ground_truth = ExtractionResult.model_validate_json(
            json_path.read_text(encoding="utf-8")
        )

        cache_key = compute_cache_key(
            model_name=model,
            prompt_version=prompt_version,
            transcript=transcript_text,
        )

        # 1. Vérification dans le cache
        cached_res = get_cached_result(cache_dir, cache_key)
        if cached_res is not None:
            print(f"[{idx}/{len(target_files)}] {fname} : ✅ Trouvé en cache (aucun appel API)")
            extracted_res = cached_res
        else:
            # Vérification de la limite d'appels réels
            if limit is not None and real_calls_count >= limit:
                print(f"[{idx}/{len(target_files)}] {fname} : ⏹️ Limite atteinte ({limit} appels réels max)")
                break

            # Pause obligatoire entre deux appels réels
            if real_calls_count > 0 and pause_seconds > 0:
                print(f"   ⏳ Pause de {pause_seconds}s entre appels réels...")
                time.sleep(pause_seconds)

            print(f"[{idx}/{len(target_files)}] {fname} : 🚀 Appel réel à l'API LLM...")
            try:
                extracted_res = extract(
                    transcript=transcript_text,
                    meeting_date=REFERENCE_MEETING_DATE,
                    llm_client=client,
                    prompt_version=prompt_version,
                )
                real_calls_count += 1
                save_cached_result(cache_dir, cache_key, model, prompt_version, extracted_res)
            except Exception as e:
                if is_rate_limit_error(e):
                    print(f"\n[ATTENTION 429] Quota atteint ou rate-limit détecté : {e}")
                    print("Arrêt propre immédiat avec sauvegarde des résultats déjà calculés.")
                    stopped_on_quota = True
                    break
                else:
                    logger.error("Erreur d'extraction sur %s : %s", fname, e)
                    raise

        # Évaluation de la transcription
        eval_res = evaluate_single_transcript(
            transcript_name=fname,
            transcript_text=transcript_text,
            ground_truth=ground_truth,
            extracted=extracted_res,
            ref_date=REFERENCE_MEETING_DATE,
        )
        eval_results.append(eval_res)

    # Écriture du rapport dans evaluation/results.md
    if eval_results:
        report_markdown = format_results_markdown(
            model_name=model,
            prompt_version=prompt_version,
            results=eval_results,
            all_transcript_names=target_files,
            stopped_early_due_to_quota=stopped_on_quota,
        )

        # Initialisation du fichier de résultats s'il n'existe pas
        if not results_file.is_file():
            results_file.parent.mkdir(parents=True, exist_ok=True)
            results_file.write_text(
                "# Résultats des évaluations reproductibles MeetingMind AI\n\n",
                encoding="utf-8",
            )

        # Ajout du nouveau bloc sans écraser les précédents
        with open(results_file, "a", encoding="utf-8") as f:
            f.write(report_markdown)

        if json_out_path is not None:
            metrics = compute_global_metrics(
                model, prompt_version, eval_results, len(target_files), stopped_on_quota
            )
            json_out_path.parent.mkdir(parents=True, exist_ok=True)
            json_out_path.write_text(
                json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            print(f"✅ Métriques chiffrées exportées dans {json_out_path}")

        print(f"\n✅ Rapport d'évaluation enregistré dans {results_file}")

    return eval_results, stopped_on_quota


def main() -> None:
    """Point d'entrée CLI pour lancer l'évaluation."""
    parser = argparse.ArgumentParser(
        description="Évaluation reproductible du pipeline d'extraction MeetingMind AI."
    )
    parser.add_argument(
        "--model",
        default=settings.LLM_MODEL,
        help="Nom du modèle LLM à évaluer (défaut issu de settings)",
    )
    parser.add_argument(
        "--prompt-version",
        default="v3",
        choices=["v1", "v2", "v3", "v4"],
        help="Version du gabarit de prompt ('v1' à 'v4' ; v4 ajoute points discutés et ouverts)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Nombre maximal d'appels réels à autoriser",
    )
    parser.add_argument(
        "--only",
        type=str,
        default=None,
        help="Sous-ensemble de transcriptions (ex: '01,02' ou 'reunion_01')",
    )
    parser.add_argument(
        "--cache-dir",
        default=None,
        help="Chemin personnalisé vers le dossier de cache",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Fichier JSON des métriques globales (pour MLflow), ex. evaluation/metrics/v3.json",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="Désactive la temporisation de 5 secondes entre appels réels",
    )

    args = parser.parse_args()

    subset = [s.strip() for s in args.only.split(",")] if args.only else None
    cache_path = chemin_dans_le_depot(args.cache_dir) if args.cache_dir else None
    pause = 0.0 if args.no_pause else 5.0

    run_evaluation(
        model_name=args.model,
        prompt_version=args.prompt_version,
        limit=args.limit,
        only_subset=subset,
        cache_dir_path=cache_path,
        pause_seconds=pause,
        json_out_path=chemin_dans_le_depot(args.json_out) if args.json_out else None,
    )


if __name__ == "__main__":
    main()
