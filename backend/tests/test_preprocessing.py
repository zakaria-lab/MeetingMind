"""Tests unitaires du service de prétraitement des transcriptions."""

from pathlib import Path
import pytest

from app.services.preprocessing import (
    MAX_FILE_SIZE_BYTES,
    TranscriptValidationError,
    clean_transcript,
    detect_speakers,
    split_into_chunks,
    validate_transcript_import,
)

DATA_TRANSCRIPTS_DIR = (
    Path(__file__).resolve().parent.parent.parent / "data" / "transcripts"
)


# ==============================================================================
# 1. Tests clean_transcript
# ==============================================================================


def test_clean_transcript_empty_and_whitespace() -> None:
    """Vérifie le comportement de clean_transcript sur texte vide ou ne contenant que des espaces."""
    assert clean_transcript("") == ""
    assert clean_transcript("   \n\n\t  \n  ") == ""


def test_clean_transcript_single_line() -> None:
    """Vérifie le nettoyage d'une seule ligne."""
    raw = "   Sophie : Bonjour tout le monde.   \r\n"
    expected = "Sophie : Bonjour tout le monde."
    assert clean_transcript(raw) == expected


def test_clean_transcript_removes_multiple_empty_lines() -> None:
    """Vérifie que les lignes vides consécutives sont réduites sans altérer les paragraphes."""
    raw = "Ligne 1\n\n\n\nLigne 2\r\n\r\n\r\nLigne 3"
    cleaned = clean_transcript(raw)
    assert "\n\n\n" not in cleaned
    assert "Ligne 1\n\nLigne 2\n\nLigne 3" == cleaned


@pytest.mark.parametrize("index", range(1, 9))
def test_clean_transcript_does_not_modify_any_word_on_dataset(index: int) -> None:
    """Vérifie le critère d'acceptation strict : clean_transcript ne change aucun mot.

    Chaque mot et son ordre doivent être préservés à 100% sur l'ensemble du jeu de données.
    """
    file_path = DATA_TRANSCRIPTS_DIR / f"reunion_{index:02d}.txt"
    original_text = file_path.read_text(encoding="utf-8")
    cleaned_text = clean_transcript(original_text)

    # La liste des mots (tokens séparés par des espaces) doit être strictement identique
    original_words = original_text.split()
    cleaned_words = cleaned_text.split()

    assert (
        cleaned_words == original_words
    ), f"Des mots ont été altérés dans {file_path.name}"


# ==============================================================================
# 2. Tests detect_speakers
# ==============================================================================


def test_detect_speakers_empty() -> None:
    """Vérifie qu'aucun locuteur n'est détecté sur un texte vide ou sans réplique."""
    assert detect_speakers("") == []
    assert (
        detect_speakers("Ceci est un texte informatif sans aucun locuteur identifie.")
        == []
    )


def test_detect_speakers_single_line() -> None:
    """Vérifie la détection d'un locuteur unique sur une seule ligne."""
    assert detect_speakers("Camille : Nous commençons la réunion.") == ["Camille"]


def test_detect_speakers_deduplication_and_order() -> None:
    """Vérifie la déduplication des locuteurs et le respect de l'ordre d'apparition."""
    raw = (
        "Alice : Bonjour.\n"
        "Bob : Bonjour Alice.\n"
        "Alice : Comment vas-tu ?\n"
        "Charlie : Bonjour tout le monde.\n"
        "Bob : Très bien."
    )
    assert detect_speakers(raw) == ["Alice", "Bob", "Charlie"]


def test_detect_speakers_on_real_transcripts() -> None:
    """Vérifie la détection exacte des locuteurs sur des transcriptions cibles du jeu de données."""
    text_01 = (DATA_TRANSCRIPTS_DIR / "reunion_01.txt").read_text(encoding="utf-8")
    speakers_01 = detect_speakers(text_01)
    assert speakers_01 == ["Sophie", "Marc", "Julien", "Camille"]

    text_07 = (DATA_TRANSCRIPTS_DIR / "reunion_07.txt").read_text(encoding="utf-8")
    speakers_07 = detect_speakers(text_07)
    assert speakers_07 == ["Mathilde", "Thomas Martin", "Thomas Bernard"]


# ==============================================================================
# 3. Tests split_into_chunks
# ==============================================================================


def test_split_into_chunks_invalid_max_chars() -> None:
    """Vérifie que max_chars <= 0 lève une ValueError."""
    with pytest.raises(ValueError):
        split_into_chunks("Test", max_chars=0)
    with pytest.raises(ValueError):
        split_into_chunks("Test", max_chars=-10)


def test_split_into_chunks_empty() -> None:
    """Vérifie le découpage d'un texte vide."""
    assert split_into_chunks("", max_chars=500) == []
    assert split_into_chunks("   \n  ", max_chars=500) == []


def test_split_into_chunks_short_text() -> None:
    """Vérifie qu'un texte court inférieur à max_chars n'est pas découpé."""
    text = "Ligne 1\nLigne 2\nLigne 3"
    chunks = split_into_chunks(text, max_chars=500)
    assert chunks == [text]


def test_split_into_chunks_two_lines_overlap_on_real_transcripts() -> None:
    """Vérifie que les chunks se découpent par lignes entières avec un chevauchement de 2 lignes."""
    text_01 = (DATA_TRANSCRIPTS_DIR / "reunion_01.txt").read_text(encoding="utf-8")
    max_chars = 450
    chunks = split_into_chunks(text_01, max_chars=max_chars)

    assert len(chunks) > 1, "Le texte devrait être découpé en plusieurs blocs."

    for i in range(len(chunks) - 1):
        chunk_lines_current = chunks[i].splitlines()
        chunk_lines_next = chunks[i + 1].splitlines()

        # Chaque chunk doit avoir au moins 2 lignes
        assert len(chunk_lines_current) >= 2
        assert len(chunk_lines_next) >= 2

        # Les 2 dernières lignes du chunk courant doivent être identiques aux 2 premières du chunk suivant
        overlap_from_current = chunk_lines_current[-2:]
        overlap_from_next = chunk_lines_next[:2]

        assert (
            overlap_from_current == overlap_from_next
        ), f"Le chevauchement de 2 lignes a échoué entre chunk {i} et chunk {i+1}."


def test_split_into_chunks_very_long_text() -> None:
    """Vérifie le comportement avec une transcription très longue."""
    lines = [f"Participant {i % 5} : Intervention technique numéro {i}." for i in range(200)]
    long_text = "\n".join(lines)
    chunks = split_into_chunks(long_text, max_chars=300)

    assert len(chunks) > 10
    # Vérifie qu'aucune ligne n'a été tronquée au milieu
    for chunk in chunks:
        for line in chunk.splitlines():
            assert line.startswith("Participant ")
            assert line.endswith(".")


# ==============================================================================
# 4. Tests validate_transcript_import
# ==============================================================================


def test_validate_import_valid_file() -> None:
    """Vérifie la validation d'un fichier .txt UTF-8 valide."""
    content = "Sophie : Bonjour tout le monde.\nMarc : Bonjour Sophie.".encode("utf-8")
    result = validate_transcript_import("reunion.txt", content)
    assert "Sophie : Bonjour" in result


def test_validate_import_case_insensitive_txt_extension() -> None:
    """Vérifie l'acceptation des extensions .TXT en majuscules."""
    content = "Claire : Bonjour.".encode("utf-8")
    result = validate_transcript_import("NOTES.TXT", content)
    assert result == "Claire : Bonjour."


def test_validate_import_rejects_non_txt_extension() -> None:
    """Vérifie le rejet des extensions autres que .txt."""
    content = "Contenu quelconque".encode("utf-8")
    with pytest.raises(TranscriptValidationError) as exc:
        validate_transcript_import("compte_rendu.pdf", content)
    assert "Seuls les fichiers .txt sont acceptés" in str(exc.value)

    with pytest.raises(TranscriptValidationError):
        validate_transcript_import("notes.docx", content)

    with pytest.raises(TranscriptValidationError):
        validate_transcript_import("donnees.json", content)


def test_validate_import_rejects_empty_file() -> None:
    """Vérifie le rejet d'un fichier vide (0 octet)."""
    with pytest.raises(TranscriptValidationError) as exc:
        validate_transcript_import("vide.txt", b"")
    assert "vide (0 octet)" in str(exc.value)


def test_validate_import_rejects_whitespace_only_file() -> None:
    """Vérifie le rejet d'un fichier ne contenant que des espaces ou des sauts de ligne."""
    with pytest.raises(TranscriptValidationError) as exc:
        validate_transcript_import("espaces.txt", b"   \n\n\t  \r\n ")
    assert "ne contient aucun texte valide" in str(exc.value)


def test_validate_import_rejects_file_exceeding_max_size() -> None:
    """Vérifie le rejet d'un fichier excédant 1 Mo."""
    oversized_content = b"a" * (MAX_FILE_SIZE_BYTES + 1)
    with pytest.raises(TranscriptValidationError) as exc:
        validate_transcript_import("trop_lourd.txt", oversized_content)
    assert "dépasse la taille maximale autorisée" in str(exc.value)


def test_validate_import_rejects_invalid_utf8_encoding() -> None:
    """Vérifie le rejet d'un fichier qui n'est pas encodé en UTF-8 valide."""
    invalid_utf8_bytes = b"Participant : Voil\xe0 les r\xe9sultats."  # Encodage Windows-1252 / Latin-1
    with pytest.raises(TranscriptValidationError) as exc:
        validate_transcript_import("latin1.txt", invalid_utf8_bytes)
    assert "UTF-8 valide" in str(exc.value)
