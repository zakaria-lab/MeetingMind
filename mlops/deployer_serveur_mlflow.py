"""Installe le script de démarrage du serveur MLflow hébergé sur Azure.

App Service découpe la commande de démarrage d'un conteneur sur les espaces,
sans tenir compte des guillemets : un ``sh -c '...'`` y arrive coupé
(« Unterminated quoted string »). Le script ``mlops/serveur-mlflow.sh`` est
donc déposé sur le stockage persistant de l'application (``/home``, par l'API
de fichiers Kudu), et la commande de démarrage devient simplement
``sh /home/mlflow/demarrage.sh``, sans guillemets.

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
CHEMIN_DISTANT = "mlflow/demarrage.sh"  # relatif à /home
COMMANDE = f"sh /home/{CHEMIN_DISTANT}"
KUDU = f"https://{APPLICATION}.scm.azurewebsites.net/api/vfs"
RESSOURCE_ARM = "https://management.azure.com/"


def contenu_du_script() -> bytes:
    """Script avec des fins de ligne Unix (un CR ferait échouer sh)."""
    return SCRIPT.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8")


def _az() -> str:
    return shutil.which("az") or r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"


def _rest(arguments: list[str], verifier: bool = True) -> int:
    resultat = subprocess.run([_az(), "rest", "--output", "none", *arguments], check=verifier)
    return resultat.returncode


def deposer_script() -> None:
    """Crée le dossier (s'il existe déjà, Kudu répond 409 : ignoré) puis écrit le script."""
    dossier = CHEMIN_DISTANT.rsplit("/", 1)[0]
    _rest(
        ["--method", "put", "--url", f"{KUDU}/{dossier}/", "--resource", RESSOURCE_ARM],
        verifier=False,
    )
    with tempfile.NamedTemporaryFile("wb", suffix=".sh", delete=False) as f:
        f.write(contenu_du_script())
    try:
        _rest(
            [
                "--method",
                "put",
                "--url",
                f"{KUDU}/{CHEMIN_DISTANT}",
                "--resource",
                RESSOURCE_ARM,
                "--headers",
                "If-Match=*",
                "Content-Type=application/octet-stream",
                "--body",
                f"@{f.name}",
            ]
        )
    finally:
        Path(f.name).unlink(missing_ok=True)


def ecrire_commande() -> None:
    """Écrit la commande de démarrage (sans guillemets) dans la configuration du site."""
    abonnement = subprocess.run(
        [_az(), "account", "show", "--query", "id", "-o", "tsv"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    url = (
        f"https://management.azure.com/subscriptions/{abonnement}/resourceGroups/{GROUPE}"
        f"/providers/Microsoft.Web/sites/{APPLICATION}/config/web?api-version=2023-12-01"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump({"properties": {"appCommandLine": COMMANDE}}, f)
    try:
        _rest(["--method", "patch", "--url", url, "--body", f"@{f.name}"])
    finally:
        Path(f.name).unlink(missing_ok=True)


def main() -> int:
    deposer_script()
    ecrire_commande()
    print(f"Script déposé sur /home/{CHEMIN_DISTANT} ; commande : {COMMANDE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
