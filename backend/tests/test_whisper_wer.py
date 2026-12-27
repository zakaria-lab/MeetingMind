"""Tests du calcul de WER de scripts/whisper_benchmark.py (bibliothèque standard seule)."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "whisper_benchmark.py"
spec = importlib.util.spec_from_file_location("whisper_benchmark", SCRIPT)
bench = importlib.util.module_from_spec(spec)
sys.modules["whisper_benchmark"] = bench  # requis par dataclasses
spec.loader.exec_module(bench)  # n'importe pas faster-whisper (imports différés)


def test_normalize_lowercase_punctuation_and_elisions() -> None:
    """Minuscules, ponctuation retirée, accents gardés, élisions séparées."""
    assert bench.normalize_text("Bonjour, l’équipe ! Est-ce prêt ?") == [
        "bonjour",
        "l'",
        "équipe",
        "est",
        "ce",
        "prêt",
    ]


def test_identical_texts_give_zero() -> None:
    """Texte identique à la ponctuation près : WER nul."""
    result = bench.word_error_rate("Le chat dort.", "le chat dort")
    assert result.wer == 0.0
    assert result.errors == []


def test_substitution_deletion_insertion_counts() -> None:
    """Substitution + insertion, puis deux suppressions, sur 4 mots : WER 50 % chaque fois."""
    result = bench.word_error_rate("a b c d", "a x c d e")
    assert (result.substitutions, result.deletions, result.insertions) == (1, 0, 1)
    assert result.wer == pytest.approx(0.5)
    result = bench.word_error_rate("a b c d", "a c")
    assert (result.substitutions, result.deletions, result.insertions) == (0, 2, 0)
    assert result.wer == pytest.approx(0.5)


def test_errors_are_aligned_pairs() -> None:
    """Les écarts sont des paires (référence, reconnu) dans l'ordre du texte."""
    result = bench.word_error_rate("Benoît prendra la correction", "Benoit prendra correction")
    assert result.errors == [("benoît", "benoit"), ("la", "")]


def test_accent_errors_count() -> None:
    """Un accent manquant sur un nom propre compte comme une erreur (pas de normalisation abusive)."""
    assert bench.word_error_rate("Chloé", "Chloe").wer == 1.0


def test_empty_reference() -> None:
    """Référence vide : 0 si l'hypothèse est vide, 1 sinon (pas de division par zéro)."""
    assert bench.word_error_rate("", "").wer == 0.0
    assert bench.word_error_rate("", "bruit").wer == 1.0
