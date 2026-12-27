"""Tests unitaires des garde-fous anti-invention et vérification des citations/responsables."""

from app.schemas import (
    ExtractedDecision,
    ExtractedTask,
    ExtractionResult,
    GuardedResult,
)
from app.services.guardrails import (
    apply_guardrails,
    verify_responsible_presence,
    verify_source_presence,
)

SAMPLE_TRANSCRIPT = (
    "Sophie : Bonjour à tous, nous ouvrons la séance technique.\n"
    "Marc : Nous validons l'adoption de PostgreSQL en remplacement de MySQL.\n"
    "Sophie : C'est une excellente décision. Julien, peux-tu t'occuper de la suite ?\n"
    "Julien : Je prends en charge la rédaction du plan de migration pour le 15 décembre 2026.\n"
    "Camille : Je vais configurer le cluster Kubernetes de test d'ici le 20 décembre 2026.\n"
    "Sophie : Merci à tous, la séance est levée."
)

SAMPLE_SPEAKERS = ["Sophie", "Marc", "Julien", "Camille"]


def test_verify_source_presence_exact_and_spaces() -> None:
    """Vérifie la détection d'une source exacte même avec des variations d'espacement."""
    exact_source = "Nous validons l'adoption de PostgreSQL en remplacement de MySQL."
    is_valid, reason = verify_source_presence(exact_source, SAMPLE_TRANSCRIPT)
    assert is_valid is True
    assert reason is None

    spaced_source = "Nous  validons   l'adoption de   PostgreSQL en remplacement de MySQL."
    is_valid_spaces, _ = verify_source_presence(spaced_source, SAMPLE_TRANSCRIPT)
    assert is_valid_spaces is True


def test_verify_source_presence_high_similarity() -> None:
    """Vérifie qu'une citation très proche (similarité >= 0.90) est acceptée."""
    # Omission mineure d'un mot ou légère faute de frappe
    close_source = "Nous validons l'adoption de PostgreSQL en remplacement de MySQL"
    is_valid, reason = verify_source_presence(close_source, SAMPLE_TRANSCRIPT)
    assert is_valid is True
    assert reason is None


def test_verify_source_presence_invented_fails() -> None:
    """Vérifie qu'une citation totalement inventée est rejetée avec un motif clair."""
    invented_source = "Nous avons décidé d'acheter dix nouveaux serveurs pour les bureaux."
    is_valid, reason = verify_source_presence(invented_source, SAMPLE_TRANSCRIPT)
    assert is_valid is False
    assert reason is not None
    assert "Citation source non retrouvée" in reason


def test_verify_responsible_presence_speaker_and_text() -> None:
    """Vérifie qu'un responsable locuteur ou présent dans le texte est validé."""
    # Cas locuteur
    resp, flag, reason = verify_responsible_presence("Julien", SAMPLE_TRANSCRIPT, SAMPLE_SPEAKERS)
    assert resp == "Julien"
    assert flag is False
    assert reason is None

    # Cas absent légitime (None)
    resp_none, flag_none, reason_none = verify_responsible_presence(
        None, SAMPLE_TRANSCRIPT, SAMPLE_SPEAKERS
    )
    assert resp_none is None
    assert flag_none is False
    assert reason_none is None


def test_verify_responsible_presence_invented_resets_to_none() -> None:
    """Vérifie qu'un responsable absent de la transcription et des locuteurs devient None et est signalé."""
    resp, flag, reason = verify_responsible_presence(
        "Alexandre", SAMPLE_TRANSCRIPT, SAMPLE_SPEAKERS
    )
    assert resp is None
    assert flag is True
    assert reason is not None
    assert "Alexandre" in reason


def test_apply_guardrails_end_to_end() -> None:
    """Vérifie l'application complète des garde-fous sur un résultat d'extraction."""
    extraction_input = ExtractionResult(
        resume="Synthèse technique de cadrage.",
        sujets=["Base de données", "Infrastructure"],
        decisions=[
            # Décision 1 : Valide
            ExtractedDecision(
                texte="Adoption de PostgreSQL.",
                source="Nous validons l'adoption de PostgreSQL en remplacement de MySQL.",
            ),
            # Décision 2 : Citation inventée
            ExtractedDecision(
                texte="Achat de serveurs.",
                source="Nous achetons des serveurs immédiatement.",
            ),
        ],
        taches=[
            # Tâche 1 : Valide
            ExtractedTask(
                description="Rédiger le plan de migration.",
                responsable="Julien",
                echeance_texte="15 décembre 2026",
                echeance_date=None,
                source="Je prends en charge la rédaction du plan de migration pour le 15 décembre 2026.",
            ),
            # Tâche 2 : Responsable inventé (Bob) et citation inventée
            ExtractedTask(
                description="Installer les postes clients.",
                responsable="Bob",
                echeance_texte=None,
                echeance_date=None,
                source="Bob doit installer les postes clients demain.",
            ),
        ],
    )

    guarded = apply_guardrails(extraction_input, SAMPLE_TRANSCRIPT, SAMPLE_SPEAKERS)

    assert isinstance(guarded, GuardedResult)

    # 1. Aucun élément supprimé
    assert len(guarded.decisions) == 2
    assert len(guarded.taches) == 2

    # 2. Vérification de la décision 1
    assert guarded.decisions[0].a_verifier is False
    assert guarded.decisions[0].raison_verification is None

    # 3. Vérification de la décision 2 (citation inventée)
    assert guarded.decisions[1].a_verifier is True
    assert "Citation source non retrouvée" in (guarded.decisions[1].raison_verification or "")

    # 4. Vérification de la tâche 1 (valide)
    assert guarded.taches[0].a_verifier is False
    assert guarded.taches[0].responsable == "Julien"
    assert guarded.taches[0].raison_verification is None

    # 5. Vérification de la tâche 2 (Bob absent -> responsable None, a_verifier True)
    assert guarded.taches[1].a_verifier is True
    assert guarded.taches[1].responsable is None
    assert "absent des locuteurs" in (guarded.taches[1].raison_verification or "")
    assert "Citation source non retrouvée" in (guarded.taches[1].raison_verification or "")
