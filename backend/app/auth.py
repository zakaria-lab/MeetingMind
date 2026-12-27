"""Authentification des requêtes par les jetons d'accès Supabase Auth.

Deux modes, choisis par ``AUTH_ENABLED`` :
- désactivé (mode local) : aucune vérification, les données ne sont pas
  filtrées par propriétaire (``owner_id`` vaut ``None``) ;
- activé : chaque requête doit porter ``Authorization: Bearer <jeton>``. Le
  jeton est vérifié localement (signature, ``exp``, ``iss``, ``aud``, ``sub``,
  ``role``) et l'identifiant de l'utilisateur (``sub``) sert de propriétaire.

Vérification de la signature (documentation Supabase, *JWT Signing Keys*) :
- clés asymétriques ES256 / RS256 récupérées sur le point JWKS du projet
  (``<SUPABASE_URL>/auth/v1/.well-known/jwks.json``), avec cache ;
- secret historique HS256 seulement s'il est configuré (compatibilité).
"""

import logging
import uuid
from functools import lru_cache
from typing import Any, Optional, Protocol

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

logger = logging.getLogger(__name__)

AUDIENCE = "authenticated"
ASYMMETRIC_ALGORITHMS = ("ES256", "RS256")
LEGACY_ALGORITHM = "HS256"
# Durée de vie du cache des clés publiques : celle du cache de Supabase
# (10 min). Une clé inconnue (``kid``) déclenche de toute façon un rechargement.
JWKS_CACHE_SECONDS = 600

bearer_scheme = HTTPBearer(auto_error=False)


class AuthError(Exception):
    """Jeton absent, invalide, expiré ou non destiné à cette application."""


class SigningKeySource(Protocol):
    """Source de clés publiques (interface de ``jwt.PyJWKClient``)."""

    def get_signing_key_from_jwt(self, token: str) -> Any:
        """Retourne la clé (objet avec un attribut ``key``) qui a signé le jeton."""
        ...


class TokenVerifier:
    """Vérifie un jeton d'accès Supabase et retourne l'identifiant de l'utilisateur."""

    def __init__(
        self,
        issuer: str,
        key_source: Optional[SigningKeySource],
        legacy_secret: Optional[str] = None,
    ) -> None:
        """Initialise le vérificateur.

        Args:
            issuer (str): Émetteur attendu (``<SUPABASE_URL>/auth/v1``).
            key_source: Source des clés publiques JWKS (``None`` : désactivée).
            legacy_secret: Secret HS256 historique (``None`` : refusé).
        """
        self.issuer = issuer
        self.key_source = key_source
        self.legacy_secret = legacy_secret or None

    def _decode(self, token: str) -> dict[str, Any]:
        """Vérifie la signature et les revendications, puis retourne ces dernières.

        L'algorithme n'est jamais lu dans l'en-tête du jeton (non vérifié) : il est
        imposé par la clé de confiance. Clé JWKS trouvée (``kid``) : ES256 ou RS256
        seulement. Aucune clé JWKS (jeton historique sans ``kid``) : HS256 avec le
        secret historique, s'il est configuré.
        """
        options = {"require": ["exp", "iss", "aud", "sub"]}
        if self.key_source is not None:
            try:
                key = self.key_source.get_signing_key_from_jwt(token).key
            except jwt.PyJWKClientError as exc:
                if self.legacy_secret is None:
                    raise AuthError("clé de signature introuvable") from exc
            else:
                return jwt.decode(
                    token,
                    key,
                    algorithms=list(ASYMMETRIC_ALGORITHMS),
                    audience=AUDIENCE,
                    issuer=self.issuer,
                    options=options,
                )
        if self.legacy_secret is None:
            raise AuthError("aucune clé de vérification configurée")
        return jwt.decode(
            token,
            self.legacy_secret,
            algorithms=[LEGACY_ALGORITHM],
            audience=AUDIENCE,
            issuer=self.issuer,
            options=options,
        )

    def verify(self, token: str) -> uuid.UUID:
        """Vérifie le jeton et retourne l'identifiant (``sub``) de l'utilisateur.

        Raises:
            AuthError: Si le jeton est invalide pour quelque raison que ce soit.
        """
        try:
            claims = self._decode(token)
        except jwt.PyJWTError as exc:
            raise AuthError(str(exc)) from exc

        if claims.get("role") != AUDIENCE:
            raise AuthError("rôle non autorisé")
        try:
            return uuid.UUID(str(claims["sub"]))
        except ValueError as exc:
            raise AuthError("identifiant d'utilisateur invalide") from exc


def build_token_verifier(supabase_url: str, legacy_secret: str = "") -> TokenVerifier:
    """Construit le vérificateur à partir de l'URL du projet Supabase."""
    base_url = supabase_url.rstrip("/")
    key_source = jwt.PyJWKClient(
        f"{base_url}/auth/v1/.well-known/jwks.json",
        cache_keys=True,
        lifespan=JWKS_CACHE_SECONDS,
    )
    return TokenVerifier(
        issuer=f"{base_url}/auth/v1",
        key_source=key_source,
        legacy_secret=legacy_secret,
    )


def check_auth_settings() -> None:
    """Refuse de démarrer si l'authentification est activée sans configuration.

    Raises:
        RuntimeError: Si ``AUTH_ENABLED`` est vrai et ``SUPABASE_URL`` vide.
    """
    if settings.AUTH_ENABLED and not settings.SUPABASE_URL:
        raise RuntimeError("AUTH_ENABLED=true exige SUPABASE_URL (ex. https://<ref>.supabase.co).")


@lru_cache(maxsize=1)
def _configured_verifier() -> TokenVerifier:
    """Vérificateur unique du processus (le cache JWKS est ainsi partagé)."""
    return build_token_verifier(settings.SUPABASE_URL, settings.SUPABASE_JWT_SECRET)


def get_token_verifier() -> Optional[TokenVerifier]:
    """Dépendance FastAPI : vérificateur actif, ou ``None`` en mode local."""
    if not settings.AUTH_ENABLED:
        return None
    return _configured_verifier()


def get_current_owner_id(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    verifier: Optional[TokenVerifier] = Depends(get_token_verifier),
) -> Optional[uuid.UUID]:
    """Dépendance FastAPI : identifiant du propriétaire des données de la requête.

    Returns:
        Optional[uuid.UUID]: L'utilisateur authentifié, ou ``None`` en mode
        local (authentification désactivée : aucun filtrage).

    Raises:
        HTTPException: 401 si l'authentification est active et que le jeton
        est absent ou invalide.
    """
    if verifier is None:
        return None
    if credentials is None:
        raise _unauthorized("Authentification requise.")
    try:
        return verifier.verify(credentials.credentials)
    except AuthError as exc:
        # Le motif précis reste dans les journaux, jamais le jeton.
        logger.info("Jeton refusé : %s", exc)
        raise _unauthorized("Jeton d'accès invalide ou expiré.") from exc


def _unauthorized(detail: str) -> HTTPException:
    """Construit une réponse 401 conforme (en-tête WWW-Authenticate)."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )
