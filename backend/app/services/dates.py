"""Service de normalisation des échéances textuelles en dates calendaires."""

import calendar
from datetime import date, datetime, timedelta
import logging
import re
from typing import Optional

import dateparser
import dateparser.search

logger = logging.getLogger(__name__)

# Liste des termes vagues ou non résolubles qui doivent renvoyer None
AMBIGUOUS_PATTERNS = [
    "bientôt",
    "bientot",
    "plus tard",
    "un de ces jours",
    "au fil de l'eau",
    "au fil de l eau",
    "quand j'aurai",
    "quand j aurai",
    "quand possible",
    "dès que possible",
    "des que possible",
    "à l'occasion",
    "a l occasion",
    "prochainement",
    "sans date",
    "sans fixer",
    "éventuellement",
    "eventuellement",
]

# Dictionnaire des jours de la semaine en français
WEEKDAYS = {
    "lundi": 0,
    "mardi": 1,
    "mercredi": 2,
    "jeudi": 3,
    "vendredi": 4,
    "samedi": 5,
    "dimanche": 6,
}

# Motif pour éliminer les préfixes de formulation temporelle
PREFIX_STRIP_REGEX = re.compile(
    r"^(?:pour|d\s*['’]?\s*ici|avant|au plus tard|vers|dès|le)\s+(?:le|la|les|l\s*['’])?\s*",
    re.IGNORECASE,
)


def normalize_deadline(
    echeance_texte: Optional[str],
    meeting_date: Optional[date] = None,
) -> Optional[date]:
    """Normalise une expression temporelle brute en date calendaire.

    Utilise dateparser avec la langue française et la date de la réunion comme base
    temporelle de référence. Les dates futures sont privilégiées.
    En cas d'ambiguïté ou d'expression non résolvable, retourne None.

    Args:
        echeance_texte (Optional[str]): Mention textuelle brute de l'échéance.
        meeting_date (Optional[date]): Date de tenue de la réunion (base de calcul).

    Returns:
        Optional[date]: Date normalisée ou None.
    """
    if not echeance_texte or not echeance_texte.strip():
        return None

    raw = echeance_texte.strip()
    lower_text = raw.lower()

    # 1. Rejet immédiat des expressions ambiguës ou sans engagement temporel
    for pattern in AMBIGUOUS_PATTERNS:
        if pattern in lower_text:
            logger.debug("Échéance ambiguë détectée : '%s' -> None", raw)
            return None

    # 2. Cas spécifique : "fin du mois" / "avant la fin du mois"
    if "fin du mois" in lower_text:
        ref_date = meeting_date or date.today()
        last_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
        return date(ref_date.year, ref_date.month, last_day)

    # 3. Cas spécifique : "fin de semaine" / "avant la fin de la semaine"
    if "fin de semaine" in lower_text or "fin de la semaine" in lower_text:
        ref_date = meeting_date or date.today()
        # Vendredi de la semaine courante (0=lundi, 4=vendredi)
        days_ahead = (4 - ref_date.weekday()) % 7
        return ref_date + timedelta(days=days_ahead)

    # 4. Cas spécifique : "<jour> prochain" (ex: "vendredi prochain", "pour vendredi prochain")
    weekday_match = re.search(
        r"\b(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+prochain\b",
        lower_text,
    )
    if weekday_match:
        target_day = WEEKDAYS[weekday_match.group(1)]
        ref_date = meeting_date or date.today()
        days_ahead = (target_day - ref_date.weekday()) % 7
        if days_ahead == 0:
            days_ahead = 7
        return ref_date + timedelta(days=days_ahead)

    # 4. Nettoyage des préfixes français usuels ("pour le", "d'ici le", etc.)
    cleaned_phrase = PREFIX_STRIP_REGEX.sub("", raw).strip()

    # Remplacement des locutions relatives usuelles
    if "deux semaines" in cleaned_phrase.lower() or "2 semaines" in cleaned_phrase.lower():
        cleaned_phrase = "dans 2 semaines"
    elif "une semaine" in cleaned_phrase.lower() or "1 semaine" in cleaned_phrase.lower():
        cleaned_phrase = "dans 1 semaine"

    # 5. Configuration de dateparser
    base_datetime = (
        datetime(meeting_date.year, meeting_date.month, meeting_date.day, 12, 0)
        if meeting_date
        else datetime.now()
    )

    settings = {
        "PREFER_DATES_FROM": "future",
        "RELATIVE_BASE": base_datetime,
        "REQUIRE_PARTS": ["day"],
    }

    # Tentative 1 : parse direct de l'expression nettoyée
    parsed_dt = dateparser.parse(
        cleaned_phrase,
        languages=["fr"],
        settings=settings,
    )

    # Tentative 2 : recherche d'entité temporelle si échec du parse direct
    if not parsed_dt:
        search_results = dateparser.search.search_dates(
            cleaned_phrase,
            languages=["fr"],
            settings=settings,
        )
        if search_results:
            parsed_dt = search_results[0][1]

    # Tentative 3 : tentative sur la chaîne brute originale
    if not parsed_dt:
        search_results_raw = dateparser.search.search_dates(
            raw,
            languages=["fr"],
            settings=settings,
        )
        if search_results_raw:
            parsed_dt = search_results_raw[0][1]

    if parsed_dt:
        res_date = parsed_dt.date()
        logger.debug("Échéance normalisée : '%s' -> %s", raw, res_date)
        return res_date

    logger.debug("Échéance non résoluble : '%s' -> None", raw)
    return None
