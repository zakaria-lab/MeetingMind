"""Porte de performance : lit results.jtl (JMeter) et échoue si un seuil est dépassé.

Seuils (repris du TP et adaptés par route) :
- taux d'erreur global <= 1 % ;
- p95 par route <= seuil de SEUILS_P95_MS (l'import analyse une transcription,
  il a donc un seuil plus large que les lectures).

Usage : python performance/check_results.py [results.jtl]
"""

import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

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


TAUX_ERREUR_MAX = 0.01
SEUILS_P95_MS = {
    "GET /health": 200,
    "GET /meetings": 500,
    "GET /meetings?q=budget": 500,
    "GET /tasks?en_retard=true": 500,
    "POST /meetings": 1500,
}
SEUIL_P95_PAR_DEFAUT_MS = 500


def percentile(valeurs: list[int], p: float) -> int:
    """Percentile par la méthode du rang supérieur (comme le TP)."""
    ordonnees = sorted(valeurs)
    return ordonnees[math.ceil(p * len(ordonnees)) - 1]


def main(chemin: Path) -> int:
    """Affiche le bilan par route et renvoie 0 si toutes les portes sont franchies."""
    with chemin.open(encoding="utf-8") as fichier:
        lignes = list(csv.DictReader(fichier))
    if not lignes:
        print("Aucun résultat JMeter.")
        return 1

    durees: dict[str, list[int]] = defaultdict(list)
    erreurs = 0
    for ligne in lignes:
        durees[ligne["label"]].append(int(ligne["elapsed"]))
        erreurs += ligne["success"].lower() != "true"

    echecs: list[str] = []
    print(f"{'Route':<28} {'Requêtes':>8} {'p95 (ms)':>9} {'Seuil':>6}")
    for route, valeurs in sorted(durees.items()):
        p95 = percentile(valeurs, 0.95)
        seuil = SEUILS_P95_MS.get(route, SEUIL_P95_PAR_DEFAUT_MS)
        print(f"{route:<28} {len(valeurs):>8} {p95:>9} {seuil:>6}")
        if p95 > seuil:
            echecs.append(f"{route} : p95 {p95} ms > {seuil} ms")

    taux = erreurs / len(lignes)
    print(f"Total : {len(lignes)} requêtes, taux d'erreur {taux:.2%}")
    if taux > TAUX_ERREUR_MAX:
        echecs.append(f"taux d'erreur {taux:.2%} > {TAUX_ERREUR_MAX:.0%}")

    if echecs:
        print("Échec de la validation de performance :\n- " + "\n- ".join(echecs))
        return 1
    print("Performance validée.")
    return 0


if __name__ == "__main__":
    sys.exit(main(chemin_dans_le_depot(sys.argv[1] if len(sys.argv) > 1 else "results.jtl")))
