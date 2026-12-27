"""Couche d'abstraction et interfaces pour les clients LLM."""

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Callable, List, Optional, Union

from app.config import settings
from app.metrics import APPELS_LLM, DUREE_LLM

logger = logging.getLogger(__name__)


class LLMClient(ABC):
    """Interface abstraite pour les fournisseurs de modèles de langage."""

    @abstractmethod
    def generate(self, system: str, user: str) -> str:
        """Génère une réponse textuelle à partir d'un prompt système et d'un prompt utilisateur.

        Args:
            system (str): Consignes système.
            user (str): Contenu du message utilisateur.

        Returns:
            str: Réponse générée par le modèle.
        """
        pass


class GeminiLLMClient(LLMClient):
    """Implémentation réelle du client LLM pour Google Gemini via le SDK google-genai."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        temperature: float = 0.1,
    ) -> None:
        """Initialise le client Gemini.

        Args:
            api_key (Optional[str]): Clé d'API Google Gemini.
            model_name (Optional[str]): Nom du modèle (défaut issu de settings).
            temperature (float): Température de sampling (inférieure ou égale à 0.2).
        """
        self.api_key = api_key or settings.LLM_API_KEY
        self.model_name = model_name or settings.LLM_MODEL
        self.temperature = min(temperature, 0.2)

        if not self.api_key:
            logger.warning(
                "Aucune clé API Gemini fournie. Les appels réels échoueront sans variable LLM_API_KEY."
            )

        # Import différé pour ne pas contraindre l'utilisation des mocks
        from google import genai
        from google.genai import types

        self.types = types
        self.client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )

    def generate(self, system: str, user: str) -> str:
        """Appelle l'API Gemini avec la configuration système et une température <= 0.2."""
        config = self.types.GenerateContentConfig(
            system_instruction=system,
            temperature=self.temperature,
        )
        debut = time.perf_counter()
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=user,
                config=config,
            )
        except Exception:
            APPELS_LLM.labels(resultat="erreur").inc()
            raise
        finally:
            DUREE_LLM.observe(time.perf_counter() - debut)
        APPELS_LLM.labels(resultat="succes").inc()
        return response.text or ""


class MockLLMClient(LLMClient):
    """Client factice configurable pour les tests unitaires et d'intégration sans réseau."""

    def __init__(
        self,
        responses: Optional[Union[str, List[str], Callable[[str, str], str]]] = None,
    ) -> None:
        """Initialise le mock avec une ou plusieurs réponses prévues.

        Args:
            responses: Une réponse fixe, une liste séquentielle de réponses,
                       ou une fonction de rappel dynamique.
        """
        self.calls: List[dict[str, str]] = []
        if responses is None:
            self._responses: List[str] = []
            self._callable: Optional[Callable[[str, str], str]] = None
        elif callable(responses):
            self._responses = []
            self._callable = responses
        elif isinstance(responses, str):
            self._responses = [responses]
            self._callable = None
        else:
            self._responses = list(responses)
            self._callable = None

    def add_response(self, response: str) -> None:
        """Ajoute une réponse à la file de réponses mockées."""
        self._responses.append(response)

    def generate(self, system: str, user: str) -> str:
        """Enregistre l'appel et retourne la réponse programmée."""
        self.calls.append({"system": system, "user": user})

        if self._callable is not None:
            return self._callable(system, user)

        if not self._responses:
            raise RuntimeError(
                f"MockLLMClient : aucune réponse disponible pour l'appel #{len(self.calls)}."
            )

        return self._responses.pop(0)


SIMULATED_SUMMARY = "Analyse simulée (LLM_PROVIDER=mock) : aucun appel au LLM."


def simulated_response(system: str, user: str) -> str:
    """Réponse du fournisseur « mock » : une extraction vide mais valide.

    Règle d'or : rien n'est inventé. Aucune décision, tâche ni point n'est
    produit ; seul le résumé signale clairement que l'analyse est simulée.
    La seconde passe des transcriptions longues (résumé global) attend du texte.
    """
    if "texte du résumé" in system:
        return SIMULATED_SUMMARY
    return json.dumps({"resume": SIMULATED_SUMMARY, "sujets": [], "decisions": [], "taches": []})


def get_llm_client() -> LLMClient:
    """Dépendance FastAPI : client LLM configuré par LLM_PROVIDER.

    Sans paramètre, pour qu'aucun appelant de l'API ne puisse choisir le
    fournisseur (un paramètre ici deviendrait un paramètre d'URL ``?provider=``).
    """
    return create_llm_client()


def create_llm_client(provider: Optional[str] = None) -> LLMClient:
    """Fabrique retournant le client LLM configuré.

    Args:
        provider (Optional[str]): Fournisseur souhaité ('gemini' ou 'mock').
                                  Par défaut, utilise settings.LLM_PROVIDER.

    Returns:
        LLMClient: Instance du client correspondant.
    """
    chosen_provider = (provider or settings.LLM_PROVIDER).lower()

    if chosen_provider == "gemini":
        return GeminiLLMClient()
    elif chosen_provider == "mock":
        # Démonstration sans quota et tests de charge (JMeter) : réponses simulées
        # sans aucun appel réseau.
        return MockLLMClient(responses=simulated_response)
    else:
        raise ValueError(
            f"Fournisseur LLM inconnu : '{chosen_provider}'. Fournisseurs supportés : 'gemini', 'mock'."
        )
