"""Écrit la commande de démarrage du serveur MLflow hébergé dans la configuration Azure.

La commande vient de ``mlops/serveur-mlflow.sh`` (une commande par ligne,
commentaires ignorés). Elle est envoyée par ``az rest`` avec un corps JSON en
fichier, ce qui évite les problèmes de guillemets de l'invite Windows.

Usage : python mlops/deployer_serveur_mlflow.py
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GROUPE = "rg-meetingmind"
APPLICATION = "meetingmind-mlflow-clkjv"
SCRIPT = Path(__file__).resolve().parent / "serveur-mlflow.sh"


def commande_de_demarrage() -> str:
    """Lignes utiles du script, jointes en une seule commande ``sh -c``."""
    lignes = [
        ligne.strip()
        for ligne in SCRIPT.read_text(encoding="utf-8").splitlines()
        if ligne.strip() and not ligne.strip().startswith("#")
    ]
    script = "; ".join(lignes)
    if "'" in script:
        raise SystemExit("Le script ne doit pas contenir d'apostrophe droite (encadrement sh -c).")
    return f"sh -c '{script}'"


def main() -> int:
    az = shutil.which("az") or r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"
    abonnement = subprocess.run(
        [az, "account", "show", "--query", "id", "-o", "tsv"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    url = (
        f"https://management.azure.com/subscriptions/{abonnement}/resourceGroups/{GROUPE}"
        f"/providers/Microsoft.Web/sites/{APPLICATION}/config/web?api-version=2023-12-01"
    )
    corps = {"properties": {"appCommandLine": commande_de_demarrage()}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(corps, f)
    try:
        subprocess.run(
            [
                az,
                "rest",
                "--method",
                "patch",
                "--url",
                url,
                "--body",
                f"@{f.name}",
                "--output",
                "none",
            ],
            check=True,
        )
    finally:
        Path(f.name).unlink(missing_ok=True)
    print(f"Commande de démarrage écrite sur {APPLICATION}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
