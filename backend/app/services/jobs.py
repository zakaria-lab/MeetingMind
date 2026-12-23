"""Exécution des traitements longs (transcription, analyse) hors de la requête.

Un seul travail à la fois (``max_workers=1``) : Whisper occupe jusqu'à 1,8 Go
de mémoire et tous les cœurs du processeur (phase 3) ; deux transcriptions en
parallèle ne seraient pas plus rapides et risqueraient de saturer la machine.

Les travaux en cours sont suivis par clé (ex. ``recording:12``) pour refuser
un deuxième lancement du même traitement. Après un redémarrage de l'API, plus
rien n'est en cours : la route de reprise permet de relancer.
"""

from concurrent.futures import ThreadPoolExecutor
import logging
import threading
from typing import Callable

logger = logging.getLogger(__name__)


class JobRunner:
    """File de travaux exécutés par un unique thread de fond."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="meetingmind-job")
        self._running: set[str] = set()
        self._lock = threading.Lock()

    def is_running(self, key: str) -> bool:
        """Indique si un travail portant cette clé est en file ou en cours."""
        with self._lock:
            return key in self._running

    def submit(self, key: str, fn: Callable[[], None]) -> bool:
        """Planifie ``fn`` ; renvoie False si un travail de même clé existe déjà."""
        with self._lock:
            if key in self._running:
                return False
            self._running.add(key)
        self._executor.submit(self._run, key, fn)
        return True

    def _run(self, key: str, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception:  # le travail enregistre lui-même son erreur ; filet de sécurité
            logger.exception("Échec inattendu du travail %s", key)
        finally:
            with self._lock:
                self._running.discard(key)


class InlineJobRunner(JobRunner):
    """Exécution immédiate et synchrone (tests) : même interface, sans thread."""

    def __init__(self) -> None:
        super().__init__()
        self.submitted: list[str] = []

    def submit(self, key: str, fn: Callable[[], None]) -> bool:
        with self._lock:
            if key in self._running:
                return False
            self._running.add(key)
        self.submitted.append(key)
        self._run(key, fn)
        return True


_runner = JobRunner()


def get_job_runner() -> JobRunner:
    """Dépendance FastAPI : exécuteur de travaux du processus."""
    return _runner
