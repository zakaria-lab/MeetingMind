"""Script d'initialisation de données de démonstration sans appel au LLM.

Cible la base de DATABASE_URL (PostgreSQL). Le schéma doit exister au
préalable : lancer `alembic upgrade head` depuis backend/.
"""

from datetime import date, timedelta
from typing import Optional
import os
import sys

# Ajout du dossier parent pour importer le module app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import inspect

from app.db import SessionLocal, engine
from app.models import Decision, Meeting, Task
from app.services.dates import normalize_deadline


def seed_demo_data() -> None:
    """Insère une réunion de démonstration avec décisions et tâches en base."""
    if not inspect(engine).has_table("meetings"):
        print(
            "[ERREUR] Schéma absent : lancez d'abord `alembic upgrade head` dans backend/.",
            file=sys.stderr,
        )
        sys.exit(1)
    db = SessionLocal()

    try:
        # Réunion datée de 10 jours avant aujourd'hui : la démo montre une tâche
        # en retard et des échéances à venir. Les dates sont calculées par le code
        # à partir du texte d'échéance (règle d'or), jamais fixées à la main.
        meeting_date = date.today() - timedelta(days=10)

        def deadline(texte: str) -> Optional[date]:
            """Date d'échéance calculée comme dans le pipeline."""
            return normalize_deadline(texte, meeting_date)

        meeting = Meeting(
            titre="Comité de Pilotage Produit Q4",
            date_reunion=meeting_date,
            transcription=(
                "Alice : Bonjour à tous. Nous validons le lancement de la version 2.0 pour la fin du mois.\n"
                "Marc : D'accord. Je prends en charge la revue de sécurité de l'infrastructure dans trois jours.\n"
                "Sophie : Je vais rédiger les guides utilisateurs de la nouvelle interface dans deux semaines.\n"
                "Julien : J'ai terminé l'archivage des métriques de l'ancienne version hier.\n"
                "Alice : Parfait. Il faudra aussi que quelqu'un contacte les premiers clients bêta dans douze jours.\n"
                "Marc : On pourrait peut-être regarder une extension de garantie, mais rien n'est décidé."
            ),
            resume=(
                "Validation du lancement de la version 2.0 pour la fin du mois et organisation "
                "des chantiers opérationnels (sécurité, documentation, communication clients)."
            ),
            statut="brouillon",
        )
        db.add(meeting)
        db.flush()

        # Décision 1 : Validée
        dec1 = Decision(
            meeting_id=meeting.id,
            texte="Lancement officiel de la version 2.0 pour la fin du mois.",
            source="Nous validons le lancement de la version 2.0 pour la fin du mois.",
            a_verifier=False,
            raison_verification=None,
        )

        # Décision 2 : À vérifier (douteuse)
        dec2 = Decision(
            meeting_id=meeting.id,
            texte="Souscription immédiate à une extension de garantie hébergement.",
            source="On pourrait peut-être regarder une extension de garantie, mais rien n'est décidé.",
            a_verifier=True,
            raison_verification="Formulation hypothétique : ce n'est probablement pas une décision.",
        )
        db.add_all([dec1, dec2])

        # Tâche 1 : En retard (échéance passée, non terminée)
        task1 = Task(
            meeting_id=meeting.id,
            description="Finaliser la revue de sécurité de l'infrastructure.",
            responsable="Marc",
            echeance_texte="dans trois jours",
            echeance_date=deadline("dans trois jours"),
            statut="a_faire",
            source="Je prends en charge la revue de sécurité de l'infrastructure dans trois jours.",
            a_verifier=False,
            raison_verification=None,
        )

        # Tâche 2 : En cours (échéance future)
        task2 = Task(
            meeting_id=meeting.id,
            description="Rédiger les guides utilisateurs de la nouvelle interface.",
            responsable="Sophie",
            echeance_texte="dans deux semaines",
            echeance_date=deadline("dans deux semaines"),
            statut="en_cours",
            source="Je vais rédiger les guides utilisateurs de la nouvelle interface dans deux semaines.",
            a_verifier=False,
            raison_verification=None,
        )

        # Tâche 3 : À vérifier (responsable absent)
        task3 = Task(
            meeting_id=meeting.id,
            description="Contacter les premiers clients bêta.",
            responsable=None,
            echeance_texte="dans douze jours",
            echeance_date=deadline("dans douze jours"),
            statut="a_faire",
            source="Il faudra aussi que quelqu'un contacte les premiers clients bêta dans douze jours.",
            a_verifier=True,
            raison_verification="Responsable absent des locuteurs et du texte de la transcription.",
        )

        # Tâche 4 : Terminée
        task4 = Task(
            meeting_id=meeting.id,
            description="Archiver les métriques de l'ancienne version.",
            responsable="Julien",
            echeance_texte="hier",
            echeance_date=deadline("hier"),
            statut="terminee",
            source="J'ai terminé l'archivage des métriques de l'ancienne version hier.",
            a_verifier=False,
            raison_verification=None,
        )

        db.add_all([task1, task2, task3, task4])
        db.commit()

        print(
            f"[SUCCÈS] Réunion de démonstration #{meeting.id} '{meeting.titre}' créée avec succès !"
        )
        print(f"  - 2 décisions (dont 1 à vérifier)")
        print(f"  - 4 tâches (dont 1 en retard et 1 à vérifier)")
        print(f"  - Statut : {meeting.statut}")

    except Exception as e:
        db.rollback()
        print(f"[ERREUR] Échec du peuplement des données : {e}", file=sys.stderr)
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed_demo_data()
