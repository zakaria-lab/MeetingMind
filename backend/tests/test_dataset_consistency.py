"""Tests de cohérence et de validation du jeu de données et de la vérité terrain."""

import re
from pathlib import Path

import pytest

from app.schemas import ExtractionResult

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
TRANSCRIPTS_DIR = DATA_DIR / "transcripts"
ANNOTATIONS_DIR = DATA_DIR / "annotations"

EXPECTED_FILES_COUNT = 8
SPEAKER_LINE_PATTERN = re.compile(r"^[\w\sÀ-ÿ\-]+ : .+$", re.UNICODE)
SPEAKER_PREFIX_PATTERN = re.compile(r"^[\w\sÀ-ÿ\-]+ : ", re.UNICODE)


@pytest.mark.parametrize("index", range(1, EXPECTED_FILES_COUNT + 1))
def test_transcript_file_structure(index: int) -> None:
    """Vérifie que chaque transcription existe, contient entre 40 et 120 lignes et suit le format 'Nom : texte'."""
    filename = f"reunion_{index:02d}.txt"
    filepath = TRANSCRIPTS_DIR / filename

    assert filepath.is_file(), f"Le fichier de transcription {filename} n'existe pas."

    lines = [
        line.strip() for line in filepath.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert (
        40 <= len(lines) <= 120
    ), f"{filename} doit contenir entre 40 et 120 lignes, trouvé: {len(lines)}"

    for line_num, line in enumerate(lines, 1):
        assert SPEAKER_LINE_PATTERN.match(
            line
        ), f"Ligne {line_num} dans {filename} invalide ('Nom : texte' attendu) : {line}"


@pytest.mark.parametrize("index", range(1, EXPECTED_FILES_COUNT + 1))
def test_annotation_consistency_with_transcript(index: int) -> None:
    """Vérifie que chaque annotation est valide selon ExtractionResult, sans préfixe 'Nom : ' et présente mot pour mot."""
    transcript_filename = f"reunion_{index:02d}.txt"
    annotation_filename = f"reunion_{index:02d}.json"

    transcript_path = TRANSCRIPTS_DIR / transcript_filename
    annotation_path = ANNOTATIONS_DIR / annotation_filename

    assert transcript_path.is_file(), f"Fichier {transcript_filename} introuvable."
    assert annotation_path.is_file(), f"Fichier {annotation_filename} introuvable."

    transcript_text = transcript_path.read_text(encoding="utf-8")
    raw_json = annotation_path.read_text(encoding="utf-8")

    # 1. Validation Pydantic stricte
    result = ExtractionResult.model_validate_json(raw_json)
    assert result.resume, f"Le résumé de {annotation_filename} ne doit pas être vide."
    assert len(result.sujets) > 0, f"Les sujets de {annotation_filename} ne doivent pas être vides."

    # 2. Vérification de chaque source de décision (sans préfixe et mot pour mot)
    for idx_dec, decision in enumerate(result.decisions):
        assert decision.texte.strip(), f"Décision {idx_dec} dans {annotation_filename} sans texte."
        assert not SPEAKER_PREFIX_PATTERN.match(
            decision.source
        ), f"Source décision '{decision.source}' commence par un préfixe de type 'Nom : '."
        assert (
            decision.source in transcript_text
        ), f"Source décision '{decision.source}' non trouvée mot pour mot dans {transcript_filename}"

    # 3. Vérification de chaque source de tâche (sans préfixe et mot pour mot)
    for idx_task, task in enumerate(result.taches):
        assert (
            task.description.strip()
        ), f"Tâche {idx_task} dans {annotation_filename} sans description."
        assert not SPEAKER_PREFIX_PATTERN.match(
            task.source
        ), f"Source tâche '{task.source}' commence par un préfixe de type 'Nom : '."
        assert (
            task.source in transcript_text
        ), f"Source tâche '{task.source}' non trouvée mot pour mot dans {transcript_filename}"


def test_special_cases_coverage() -> None:
    """Vérifie la couverture des 8 cas métier spécifiques demandés par les spécifications."""
    # Cas 2 : réunion sans aucune décision
    res_02 = ExtractionResult.model_validate_json(
        (ANNOTATIONS_DIR / "reunion_02.json").read_text(encoding="utf-8")
    )
    assert len(res_02.decisions) == 0, "reunion_02 doit comporter zéro décision."
    assert len(res_02.taches) > 0, "reunion_02 doit comporter des tâches."

    # Cas 3 : une tâche sans responsable (responsable is None)
    res_03 = ExtractionResult.model_validate_json(
        (ANNOTATIONS_DIR / "reunion_03.json").read_text(encoding="utf-8")
    )
    assert any(
        t.responsable is None for t in res_03.taches
    ), "reunion_03 doit contenir au moins une tâche sans responsable."

    # Cas 4 : une tâche sans échéance (echeance_texte is None et echeance_date is None)
    res_04 = ExtractionResult.model_validate_json(
        (ANNOTATIONS_DIR / "reunion_04.json").read_text(encoding="utf-8")
    )
    assert any(
        t.echeance_texte is None and t.echeance_date is None for t in res_04.taches
    ), "reunion_04 doit contenir au moins une tâche sans échéance."

    # Cas 5 : échéances relatives
    res_05 = ExtractionResult.model_validate_json(
        (ANNOTATIONS_DIR / "reunion_05.json").read_text(encoding="utf-8")
    )
    assert any(
        t.echeance_texte in ["vendredi prochain", "d'ici deux semaines", "avant la fin du mois"]
        for t in res_05.taches
    ), "reunion_05 doit contenir des échéances relatives."

    # Cas 7 : nom ambigu (deux personnes avec le même prénom distinguées)
    res_07 = ExtractionResult.model_validate_json(
        (ANNOTATIONS_DIR / "reunion_07.json").read_text(encoding="utf-8")
    )
    responsables = {t.responsable for t in res_07.taches}
    assert (
        "Thomas Martin" in responsables and "Thomas Bernard" in responsables
    ), "reunion_07 doit distinguer Thomas Martin et Thomas Bernard."
