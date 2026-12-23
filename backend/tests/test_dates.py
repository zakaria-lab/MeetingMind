"""Tests unitaires du service de normalisation des échéances textuelles."""

from datetime import date
import pytest

from app.services.dates import normalize_deadline


MEETING_REF_DATE = date(2026, 11, 17)  # Mardi 17 novembre 2026


def test_normalize_real_world_phrases() -> None:
    """Vérifie la normalisation exacte des formulations réelles exigées par les spécifications."""
    # Dates absolues avec préfixes français usuels
    assert (
        normalize_deadline("pour le 15 décembre 2026", MEETING_REF_DATE)
        == date(2026, 12, 15)
    )
    assert (
        normalize_deadline("d'ici le 20 décembre 2026", MEETING_REF_DATE)
        == date(2026, 12, 20)
    )
    assert (
        normalize_deadline("d'ici le 10 janvier 2027", MEETING_REF_DATE)
        == date(2027, 1, 10)
    )


def test_normalize_relative_friday_next() -> None:
    """Vérifie que 'vendredi prochain' avec une réunion le mardi 17 nov donne le vendredi 20 nov 2026."""
    resolved = normalize_deadline("vendredi prochain", MEETING_REF_DATE)
    assert resolved == date(2026, 11, 20)


def test_normalize_end_of_month() -> None:
    """Vérifie que 'avant la fin du mois' avec une réunion en novembre 2026 donne le 30 novembre 2026."""
    resolved = normalize_deadline("avant la fin du mois", MEETING_REF_DATE)
    assert resolved == date(2026, 11, 30)


def test_normalize_two_weeks_ahead() -> None:
    """Vérifie que 'd'ici deux semaines' ou 'dans deux semaines' calcule correctement +14 jours."""
    resolved = normalize_deadline("d'ici deux semaines", MEETING_REF_DATE)
    assert resolved == date(2026, 12, 1)

    resolved_alt = normalize_deadline("dans deux semaines", MEETING_REF_DATE)
    assert resolved_alt == date(2026, 12, 1)


def test_normalize_end_of_week() -> None:
    """Vérifie la résolution de 'fin de semaine' vers le vendredi de la semaine en cours."""
    resolved = normalize_deadline("avant la fin de semaine", MEETING_REF_DATE)
    assert resolved == date(2026, 11, 20)


@pytest.mark.parametrize(
    "ambiguous_text",
    [
        "bientôt",
        "bientot",
        "plus tard",
        "un de ces jours",
        "au fil de l'eau",
        "quand j'aurai le temps",
        "sans date fixée",
        "prochainement",
        "",
        "   ",
        None,
    ],
)
def test_normalize_ambiguous_and_unresolvable_returns_none(
    ambiguous_text: str | None,
) -> None:
    """Vérifie que toute expression ambiguë ou non résolvable retourne impérativement None."""
    assert normalize_deadline(ambiguous_text, MEETING_REF_DATE) is None
