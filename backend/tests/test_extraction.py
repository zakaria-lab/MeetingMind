"""Tests unitaires de la couche d'extraction LLM avec MockLLMClient."""

import json
from datetime import date

import pytest

from app.schemas import ExtractionResult
from app.services.extraction import ExtractionError, clean_json_response, extract
from app.services.llm_client import MockLLMClient

VALID_EXTRACTION_JSON = json.dumps(
    {
        "resume": "Validation du nouveau socle technique et attribution des premières tâches.",
        "sujets": ["Architecture", "Base de données"],
        "decisions": [
            {
                "texte": "Migration vers PostgreSQL.",
                "source": "Marc : Nous validons l'adoption de PostgreSQL.",
            }
        ],
        "taches": [
            {
                "description": "Préparer les scripts de migration.",
                "responsable": "Julien",
                "echeance_texte": "15 décembre 2026",
                "echeance_date": None,
                "source": "Julien : Je prépare les scripts pour le 15 décembre 2026.",
            }
        ],
    },
    ensure_ascii=False,
)

SAMPLE_TRANSCRIPT = (
    "Marc : Bonjour a tous. Nous validons l'adoption de PostgreSQL.\n"
    "Julien : Je prépare les scripts pour le 15 décembre 2026.\n"
    "Marc : Parfait, la séance est levée."
)


# ==============================================================================
# 1. Tests utilitaires : clean_json_response
# ==============================================================================


def test_clean_json_response_clean() -> None:
    """Vérifie le parsing d'un JSON brut valide."""
    raw = '{"status": "ok"}'
    assert clean_json_response(raw) == '{"status": "ok"}'


def test_clean_json_response_with_markdown_and_surrounding_text() -> None:
    """Vérifie l'extraction d'un JSON enveloppé dans des balises markdown et du texte parasite."""
    raw = (
        "Bonjour, voici l'analyse que vous m'avez demandée :\n"
        "```json\n"
        '{\n  "resume": "Analyse terminée"\n}\n'
        "```\n"
        "J'espère que ce résultat répond à vos attentes."
    )
    cleaned = clean_json_response(raw)
    assert cleaned == '{\n  "resume": "Analyse terminée"\n}'


def test_clean_json_response_without_braces_raises_error() -> None:
    """Vérifie qu'un texte sans accolades lève une ExtractionError."""
    with pytest.raises(ExtractionError):
        clean_json_response("Désolé, je ne peux pas traiter cette demande.")


# ==============================================================================
# 2. Tests de la fonction extract avec MockLLMClient
# ==============================================================================


def test_extract_valid_json() -> None:
    """Vérifie l'extraction nominale réussie au premier appel."""
    mock_client = MockLLMClient(VALID_EXTRACTION_JSON)

    result = extract(
        transcript=SAMPLE_TRANSCRIPT,
        meeting_date=date(2026, 11, 17),
        llm_client=mock_client,
    )

    assert isinstance(result, ExtractionResult)
    assert (
        result.resume
        == "Validation du nouveau socle technique et attribution des premières tâches."
    )
    assert len(result.decisions) == 1
    assert result.decisions[0].texte == "Migration vers PostgreSQL."
    assert len(result.taches) == 1
    assert result.taches[0].responsable == "Julien"
    assert result.taches[0].echeance_date is None
    assert len(mock_client.calls) == 1


def test_extract_invalid_then_valid_retry() -> None:
    """Vérifie qu'une première réponse invalide déclenche une relance avec l'erreur de validation.

    L'extraction doit réussir dès la deuxième tentative.
    """
    # 1ère réponse : champ source manquant dans la décision (invalide selon le schéma)
    invalid_json = json.dumps(
        {
            "resume": "Résumé test",
            "sujets": ["Test"],
            "decisions": [{"texte": "Décision sans source"}],
            "taches": [],
        }
    )

    # 2ème réponse : JSON parfaitement valide
    mock_client = MockLLMClient([invalid_json, VALID_EXTRACTION_JSON])

    result = extract(
        transcript=SAMPLE_TRANSCRIPT,
        meeting_date=date(2026, 11, 17),
        llm_client=mock_client,
    )

    assert isinstance(result, ExtractionResult)
    assert len(mock_client.calls) == 2
    # Vérifie que la relance contient bien la mention de l'erreur
    second_call_user = mock_client.calls[1]["user"]
    assert "erreur de validation" in second_call_user


def test_extract_invalid_three_times_raises_extraction_error() -> None:
    """Vérifie qu'après 3 échecs consécutifs (tentative initiale + 2 relances), ExtractionError est levée."""
    invalid_json = '{"texte": "incomplet et invalide"}'
    mock_client = MockLLMClient([invalid_json, invalid_json, invalid_json])

    with pytest.raises(ExtractionError) as exc_info:
        extract(
            transcript=SAMPLE_TRANSCRIPT,
            meeting_date=date(2026, 11, 17),
            llm_client=mock_client,
        )

    assert "Échec de l'extraction après 3 tentatives" in str(exc_info.value)
    assert len(mock_client.calls) == 3


def test_extract_json_surrounded_by_parasite_text() -> None:
    """Vérifie la robustesse face au texte bavard et balises ajoutées par le modèle."""
    parasite_response = (
        "Voici le JSON généré conformément à vos consignes strictes :\n\n"
        f"```json\n{VALID_EXTRACTION_JSON}\n```\n\n"
        "N'hésitez pas à me solliciter pour d'autres analyses."
    )
    mock_client = MockLLMClient(parasite_response)

    result = extract(
        transcript=SAMPLE_TRANSCRIPT,
        meeting_date=date(2026, 11, 17),
        llm_client=mock_client,
    )

    assert isinstance(result, ExtractionResult)
    assert len(result.decisions) == 1
    assert result.decisions[0].source == "Marc : Nous validons l'adoption de PostgreSQL."


def test_extract_long_transcript_chunks_and_merge() -> None:
    """Vérifie le traitement des transcriptions longues : découpage en blocs, dédoublonnage et résumé global."""
    long_transcript = (
        "Alice : Bonjour tout le monde, bienvenue a cette seance de synthese.\n"
        "Bob : Nous validons le lancement du projet pilote.\n"
        "Claire : Je prends en charge la configuration de l'environnement pour le 10 decembre.\n"
        "Alice : Parfait, verifions a present le volet financier.\n"
        "David : Nous actons le budget global de 50000 euros.\n"
        "Emma : Je prepare le tableau des flux de tresorerie pour le 15 decembre.\n"
        "Alice : Merci a tous, fin de cette reunion d'orientation."
    )

    # Réponse chunk 1
    chunk_1_json = json.dumps(
        {
            "resume": "Lancement du projet pilote validé et configuration planifiée.",
            "sujets": ["Projet pilote"],
            "decisions": [
                {
                    "texte": "Lancement du projet pilote.",
                    "source": "Bob : Nous validons le lancement du projet pilote.",
                }
            ],
            "taches": [
                {
                    "description": "Configuration de l'environnement.",
                    "responsable": "Claire",
                    "echeance_texte": "10 decembre",
                    "echeance_date": None,
                    "source": "Claire : Je prends en charge la configuration de l'environnement pour le 10 decembre.",
                }
            ],
        }
    )

    # Réponse chunk 2 (qui redit la décision de Bob en raison du chevauchement de 2 lignes, pour tester le dédoublonnage)
    chunk_2_json = json.dumps(
        {
            "resume": "Validation budgétaire et suivi de trésorerie.",
            "sujets": ["Projet pilote", "Budget"],
            "decisions": [
                {
                    "texte": "Lancement du projet pilote.",
                    "source": "Bob : Nous validons le lancement du projet pilote.",
                },
                {
                    "texte": "Validation du budget global de 50000 euros.",
                    "source": "David : Nous actons le budget global de 50000 euros.",
                },
            ],
            "taches": [
                {
                    "description": "Préparation du tableau des flux.",
                    "responsable": "Emma",
                    "echeance_texte": "15 decembre",
                    "echeance_date": None,
                    "source": "Emma : Je prepare le tableau des flux de tresorerie pour le 15 decembre.",
                }
            ],
        }
    )

    # Réponse seconde passe (résumé global)
    global_summary_text = (
        "La réunion a permis d'acter le lancement du projet pilote avec un budget alloué de 50000 euros, "
        "tout en confiant la configuration technique à Claire et la trésorerie à Emma."
    )

    mock_client = MockLLMClient([chunk_1_json, chunk_2_json, global_summary_text])

    # Seuil calibré pour forcer exactement 2 blocs avec chevauchement de 2 lignes
    result = extract(
        transcript=long_transcript,
        meeting_date=date(2026, 11, 17),
        llm_client=mock_client,
        max_chunk_chars=350,
    )

    assert isinstance(result, ExtractionResult)
    # Vérification du résumé issu de la seconde passe
    assert result.resume == global_summary_text
    # Vérification de la fusion des sujets
    assert result.sujets == ["Projet pilote", "Budget"]
    # Vérification du dédoublonnage des décisions (la décision de Bob ne doit apparaître qu'une seule fois)
    assert len(result.decisions) == 2
    decision_texts = [d.texte for d in result.decisions]
    assert "Lancement du projet pilote." in decision_texts
    assert "Validation du budget global de 50000 euros." in decision_texts
    # Vérification des tâches
    assert len(result.taches) == 2
    # 2 appels pour les chunks + 1 appel pour le résumé global = 3 appels
    assert len(mock_client.calls) == 3


def test_extract_empty_transcript_raises_error() -> None:
    """Vérifie qu'une transcription vide lève une ExtractionError sans appeler le LLM."""
    mock_client = MockLLMClient()

    with pytest.raises(ExtractionError):
        extract(transcript="", llm_client=mock_client)

    with pytest.raises(ExtractionError):
        extract(transcript="   \n\n\t  ", llm_client=mock_client)

    assert len(mock_client.calls) == 0
