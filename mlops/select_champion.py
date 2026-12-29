"""Sélection du champion MeetingMind et enregistrement dans MLflow.

Lit uniquement des métriques chiffrées déjà mesurées (aucun appel au LLM,
aucun téléchargement de modèle) :
- extracteur : evaluation/metrics/*.json (produits par evaluate.py --json-out) ;
- transcripteur : mlops/metrics/transcripteur.json (mesures de la phase 3).

Pour chaque famille, un run MLflow par candidat est journalisé, chaque candidat
est enregistré dans le Model Registry, et le gagnant reçoit l'alias « champion ».
Le script échoue (code 1) si une porte de validation n'est pas franchie :
la CI ne déploie alors rien.

Usage :
    python mlops/select_champion.py --seuil-f1 0.80 --sortie champion.json
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

import mlflow
from mlflow.tracking import MlflowClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

from champion_rules import (  # noqa: E402 (après l'ajout du dossier au chemin)
    Decision,
    ValidationGateError,
    choisir_extracteur,
    choisir_transcripteur,
    etiquettes_ci,
    score_extracteur,
)

logger = logging.getLogger("champion")

RACINE = Path(__file__).resolve().parent.parent


def chemin_dans_le_depot(valeur: "str | Path") -> Path:
    """Résout un chemin reçu en argument et refuse ce qui sort du dépôt.

    Protection contre la traversée de chemin (``../``) : les scripts ne lisent et
    n'écrivent que dans le dépôt.
    """
    chemin = (Path.cwd() / valeur).resolve()
    if not chemin.is_relative_to(RACINE):
        raise SystemExit(f"Chemin refusé, hors du dépôt : {valeur}")
    return chemin


PROMPTS = RACINE / "backend" / "app" / "prompts"
MODELE_EXTRACTEUR = "meetingmind-extracteur"
MODELE_TRANSCRIPTEUR = "meetingmind-transcripteur"


class Configuration(mlflow.pyfunc.PythonModel):
    """Enveloppe MLflow d'une configuration (aucun poids : des paramètres).

    L'API ne charge pas ce modèle : elle lit sa configuration par variables
    d'environnement (EXTRACTION_PROMPT_VERSION, WHISPER_MODEL), que la CI
    renseigne depuis champion.json.
    """

    def predict(self, context: Any, model_input: Any, params: Any = None) -> Any:
        """Non utilisé : la configuration est appliquée par variables d'environnement."""
        raise NotImplementedError("Configuration seulement : voir champion.json.")


def _enregistrer(nom_modele: str, params: dict[str, Any], metrics: dict[str, float]) -> str:
    """Journalise un run, enregistre le candidat et renvoie sa version dans le registre."""
    mlflow.set_tags(etiquettes_ci(os.environ))
    mlflow.log_params(params)
    mlflow.log_metrics(metrics)
    info = mlflow.pyfunc.log_model(
        name="configuration",
        python_model=Configuration(),
        registered_model_name=nom_modele,
    )
    return str(info.registered_model_version)


def _promouvoir(nom_modele: str, version: str, decision: Decision) -> None:
    """Attribue l'alias « champion » et documente le motif dans le registre."""
    client = MlflowClient()
    client.set_registered_model_alias(nom_modele, "champion", version)
    client.set_model_version_tag(nom_modele, version, "motif", decision.motif)


def extracteurs(dossier: Path, seuil_f1: float) -> dict[str, Any]:
    """Journalise les évaluations d'extraction et promeut le champion."""
    mlflow.set_experiment("MeetingMind-Extraction")
    candidats: list[dict[str, Any]] = []
    versions: dict[int, str] = {}
    for fichier in sorted(dossier.glob("*.json")):
        m = json.loads(fichier.read_text(encoding="utf-8"))
        with mlflow.start_run(run_name=f"{m['model']}__{m['prompt_version']}"):
            prompt = PROMPTS / f"extraction_{m['prompt_version']}.md"
            if prompt.is_file():
                mlflow.log_artifact(str(prompt), artifact_path="prompt")
            versions[id(m)] = _enregistrer(
                MODELE_EXTRACTEUR,
                {
                    "llm": m["model"],
                    "prompt_version": m["prompt_version"],
                    "n_reunions": m["n_reunions"],
                    "complet": m["complet"],
                },
                {
                    "f1_moyen": score_extracteur(m),
                    "f1_decisions": m["decisions"]["f1"],
                    "precision_decisions": m["decisions"]["precision"],
                    "rappel_decisions": m["decisions"]["rappel"],
                    "f1_taches": m["taches"]["f1"],
                    "precision_taches": m["taches"]["precision"],
                    "rappel_taches": m["taches"]["rappel"],
                    "exactitude_responsable": m["taches"]["exactitude_responsable"],
                    "exactitude_echeance": m["taches"]["exactitude_echeance"],
                    "hallucinations_avant_garde_fous": m["hallucinations_avant_garde_fous"],
                },
            )
        candidats.append(m)

    decision = choisir_extracteur(candidats, seuil_f1)
    _promouvoir(MODELE_EXTRACTEUR, versions[id(decision.candidat)], decision)
    logger.info("Champion extracteur : %s", decision.motif)
    return {
        "model": decision.candidat["model"],
        "prompt_version": decision.candidat["prompt_version"],
        "f1_moyen": round(decision.score, 4),
        "motif": decision.motif,
    }


def transcripteurs(fichier: Path, facteur_max: float, memoire_max_mo: int) -> dict[str, Any]:
    """Journalise les mesures Whisper et promeut le champion."""
    mlflow.set_experiment("MeetingMind-Transcription")
    donnees = json.loads(fichier.read_text(encoding="utf-8"))
    versions: dict[str, str] = {}
    for c in donnees["candidats"]:
        with mlflow.start_run(run_name=f"whisper-{c['modele']}"):
            mlflow.set_tag("source", donnees["source"])
            versions[c["modele"]] = _enregistrer(
                MODELE_TRANSCRIPTEUR,
                {"modele": c["modele"], "appareil": "cpu", "calcul": "int8"},
                {
                    "wer": c["wer"],
                    "facteur_temps_reel": c["facteur_temps_reel"],
                    "memoire_pic_mo": c["memoire_pic_mo"],
                    "chargement_s": c["chargement_s"],
                },
            )

    decision = choisir_transcripteur(donnees["candidats"], facteur_max, memoire_max_mo)
    _promouvoir(MODELE_TRANSCRIPTEUR, versions[decision.candidat["modele"]], decision)
    logger.info("Champion transcripteur : %s", decision.motif)
    return {"modele": decision.candidat["modele"], "wer": decision.score, "motif": decision.motif}


def main() -> int:
    """Point d'entrée : 0 si les deux portes sont franchies, 1 sinon."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seuil-f1", type=float, required=True, help="F1 moyen minimal")
    parser.add_argument("--facteur-temps-reel-max", type=float, default=1.0)
    parser.add_argument("--memoire-max-mo", type=int, default=3000)
    parser.add_argument("--metriques-extraction", default=str(RACINE / "evaluation" / "metrics"))
    parser.add_argument(
        "--metriques-transcription",
        default=str(RACINE / "mlops" / "metrics" / "transcripteur.json"),
    )
    parser.add_argument("--tracking-uri", default="sqlite:///mlflow.db")
    parser.add_argument("--sortie", default="champion.json")
    args = parser.parse_args()

    mlflow.set_tracking_uri(args.tracking_uri)
    try:
        champion = {
            "transcripteur": transcripteurs(
                chemin_dans_le_depot(args.metriques_transcription),
                args.facteur_temps_reel_max,
                args.memoire_max_mo,
            ),
            "extracteur": extracteurs(
                chemin_dans_le_depot(args.metriques_extraction), args.seuil_f1
            ),
        }
    except ValidationGateError as exc:
        logger.error("Porte de validation non franchie : %s", exc)
        return 1

    chemin_dans_le_depot(args.sortie).write_text(
        json.dumps(champion, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    logger.info("Champion écrit dans %s", args.sortie)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main())
