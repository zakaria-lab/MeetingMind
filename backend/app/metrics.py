"""Métriques Prometheus propres à MeetingMind (exposées sur /metrics).

Règle de confidentialité : aucune donnée de réunion (titre, nom, citation)
ne doit apparaître dans un label. Seuls des compteurs et des durées sont exposés.
"""

from prometheus_client import Counter, Histogram

from app.schemas import GuardedResult

ELEMENTS_EXTRAITS = Counter(
    "meetingmind_elements_extraits_total",
    "Éléments produits par l'extraction, après passage des garde-fous.",
    ["type"],
)
ELEMENTS_A_VERIFIER = Counter(
    "meetingmind_elements_a_verifier_total",
    "Éléments marqués « à vérifier » par les garde-fous.",
    ["type"],
)
VALIDATIONS = Counter(
    "meetingmind_validations_total",
    "Demandes de validation d'un compte rendu, par code de réponse.",
    ["code"],
)
DUREE_LLM = Histogram(
    "meetingmind_llm_duree_secondes",
    "Durée d'un appel au LLM.",
    buckets=(0.5, 1, 2, 5, 10, 20, 40, 80),
)
APPELS_LLM = Counter(
    "meetingmind_llm_appels_total",
    "Appels au LLM, par résultat.",
    ["resultat"],
)
DUREE_TRANSCRIPTION = Histogram(
    "meetingmind_transcription_duree_secondes",
    "Durée d'une transcription audio.",
    buckets=(5, 15, 30, 60, 120, 300, 600, 1200, 2400),
)
TRANSCRIPTIONS = Counter(
    "meetingmind_transcriptions_total",
    "Transcriptions terminées, par résultat.",
    ["resultat"],
)
ENVOIS_N8N = Counter(
    "meetingmind_envois_n8n_total",
    "Envois des tâches vers n8n, par statut.",
    ["statut"],
)


def record_guarded_result(result: GuardedResult) -> None:
    """Compte les éléments extraits et ceux marqués à vérifier, par type."""
    familles = {
        "decision": result.decisions,
        "tache": result.taches,
        "point_discute": result.points_discutes,
        "point_ouvert": result.points_ouverts,
    }
    for type_element, elements in familles.items():
        ELEMENTS_EXTRAITS.labels(type=type_element).inc(len(elements))
        douteux = sum(1 for element in elements if element.a_verifier)
        ELEMENTS_A_VERIFIER.labels(type=type_element).inc(douteux)
