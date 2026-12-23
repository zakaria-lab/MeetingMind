"""Tests de l'authentification Supabase (jetons JWT) et du cloisonnement par propriétaire.

Aucun appel réseau : les clés de signature sont générées localement et la
source JWKS est simulée.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import io
import json
from typing import Any, Iterator
import uuid

from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi.testclient import TestClient
import jwt
import pytest

from app import auth
from app.auth import AuthError, TokenVerifier, build_token_verifier, get_token_verifier
from app.db import get_db
from app.main import app
from app.models import Meeting, Task
from app.services.llm_client import MockLLMClient, get_llm_client
from app.services.n8n import get_n8n_notifier

SUPABASE_URL = "https://projet-test.supabase.co"
ISSUER = f"{SUPABASE_URL}/auth/v1"
LEGACY_SECRET = "secret-de-test-hs256-uniquement-pour-les-tests-0123456789"
USER_A = uuid.UUID("11111111-1111-4111-8111-111111111111")
USER_B = uuid.UUID("22222222-2222-4222-8222-222222222222")

EC_KEY = ec.generate_private_key(ec.SECP256R1())
RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_EC_KEY = ec.generate_private_key(ec.SECP256R1())


@dataclass
class _SigningKey:
    """Équivalent minimal de ``jwt.PyJWK`` : expose la clé publique."""

    key: Any


class FakeKeySource:
    """Source JWKS simulée : associe un ``kid`` à une clé publique."""

    def __init__(self) -> None:
        """Enregistre les clés publiques ES256 et RS256 de test."""
        self.keys = {
            "cle-ec": EC_KEY.public_key(),
            "cle-rsa": RSA_KEY.public_key(),
        }

    def get_signing_key_from_jwt(self, token: str) -> _SigningKey:
        """Retourne la clé publique correspondant au ``kid`` du jeton."""
        kid = jwt.get_unverified_header(token).get("kid")
        if kid not in self.keys:
            raise jwt.PyJWKClientError(f"kid inconnu : {kid}")
        return _SigningKey(self.keys[kid])


def make_token(
    sub: Any = USER_A,
    algorithm: str = "ES256",
    key: Any = None,
    kid: str = "cle-ec",
    **overrides: Any,
) -> str:
    """Fabrique un jeton d'accès au format Supabase, modifiable champ par champ."""
    now = datetime.now(timezone.utc)
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": "authenticated",
        "role": "authenticated",
        "sub": str(sub),
        "iat": now,
        "exp": now + timedelta(hours=1),
        "email": "test@example.com",
    }
    if sub is None:
        claims.pop("sub")
    for name, value in overrides.items():
        if value is None:
            claims.pop(name, None)
        else:
            claims[name] = value
    if key is None:
        key = {"ES256": EC_KEY, "RS256": RSA_KEY, "HS256": LEGACY_SECRET}[algorithm]
    headers = {"kid": kid} if algorithm != "HS256" else {}
    return jwt.encode(claims, key, algorithm=algorithm, headers=headers)


@pytest.fixture
def verifier() -> TokenVerifier:
    """Vérificateur de test (JWKS simulé, secret HS256 historique configuré)."""
    return TokenVerifier(
        issuer=ISSUER, key_source=FakeKeySource(), legacy_secret=LEGACY_SECRET
    )


# ==============================================================================
# 1. Vérification des jetons
# ==============================================================================


@pytest.mark.parametrize(
    "algorithm,kid", [("ES256", "cle-ec"), ("RS256", "cle-rsa"), ("HS256", "")]
)
def test_valid_token_returns_user_id(
    verifier: TokenVerifier, algorithm: str, kid: str
) -> None:
    """Un jeton valide (clés asymétriques ou secret historique) donne l'identifiant de l'utilisateur."""
    token = make_token(algorithm=algorithm, kid=kid)
    assert verifier.verify(token) == USER_A


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        {"aud": "autre-application"},
        {"iss": "https://autre-projet.supabase.co/auth/v1"},
        {"role": "anon"},
        {"sub": None},
        {"exp": None},
        {"sub": "pas-un-uuid"},
    ],
    ids=["expire", "audience", "emetteur", "role-anon", "sans-sub", "sans-exp", "sub-invalide"],
)
def test_invalid_claims_are_rejected(verifier: TokenVerifier, overrides: dict) -> None:
    """Expiration, audience, émetteur, rôle et identifiant sont tous contrôlés."""
    token = make_token(**overrides)
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_token_signed_with_unknown_key_is_rejected(verifier: TokenVerifier) -> None:
    """Une signature faite avec une autre clé que celle du projet est refusée."""
    with pytest.raises(AuthError):
        verifier.verify(make_token(key=OTHER_EC_KEY))


def test_token_with_unknown_kid_is_rejected(verifier: TokenVerifier) -> None:
    """Un identifiant de clé absent du JWKS est refusé."""
    with pytest.raises(AuthError):
        verifier.verify(make_token(kid="cle-inconnue"))


def test_unsigned_token_is_rejected(verifier: TokenVerifier) -> None:
    """Un jeton non signé (alg « none ») est refusé."""
    token = jwt.encode(
        {"iss": ISSUER, "aud": "authenticated", "role": "authenticated", "sub": str(USER_A)},
        key=None,
        algorithm="none",
    )
    with pytest.raises(AuthError):
        verifier.verify(token)


def test_hs256_rejected_without_legacy_secret() -> None:
    """Sans secret historique configuré, un jeton HS256 est refusé."""
    strict = TokenVerifier(issuer=ISSUER, key_source=FakeKeySource(), legacy_secret=None)
    with pytest.raises(AuthError):
        strict.verify(make_token(algorithm="HS256"))


def test_garbage_token_is_rejected(verifier: TokenVerifier) -> None:
    """Une chaîne qui n'est pas un JWT est refusée."""
    with pytest.raises(AuthError):
        verifier.verify("pas-un-jeton")


def test_build_token_verifier_uses_project_urls() -> None:
    """L'émetteur et l'adresse JWKS sont déduits de SUPABASE_URL (sans appel réseau)."""
    built = build_token_verifier(SUPABASE_URL + "/")
    assert built.issuer == ISSUER
    assert built.key_source.uri == f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"
    assert built.legacy_secret is None


def test_auth_enabled_without_supabase_url_refuses_to_start(monkeypatch) -> None:
    """AUTH_ENABLED=true sans SUPABASE_URL est une configuration refusée."""
    monkeypatch.setattr(auth.settings, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth.settings, "SUPABASE_URL", "")
    with pytest.raises(RuntimeError):
        auth.check_auth_settings()


def test_auth_disabled_by_default_means_local_mode(monkeypatch) -> None:
    """Mode local (AUTH_ENABLED=false) : aucun vérificateur, donc aucun filtrage."""
    monkeypatch.setattr(auth.settings, "AUTH_ENABLED", False)
    assert get_token_verifier() is None


# ==============================================================================
# 2. API avec authentification active : 401 et cloisonnement par propriétaire
# ==============================================================================


@pytest.fixture
def auth_client(db_session_factory) -> Iterator[TestClient]:
    """TestClient avec l'authentification active (vérificateur de test)."""

    def override_get_db():
        session = db_session_factory()
        try:
            yield session
        finally:
            session.close()

    mock_llm = MockLLMClient()
    test_verifier = TokenVerifier(issuer=ISSUER, key_source=FakeKeySource())
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_llm_client] = lambda: mock_llm
    # n8n désactivé : ces tests ne dépendent jamais de la configuration locale.
    app.dependency_overrides[get_n8n_notifier] = lambda: None
    app.dependency_overrides[get_token_verifier] = lambda: test_verifier

    with TestClient(app) as test_client:
        test_client.mock_llm = mock_llm
        test_client.db_session_factory = db_session_factory
        yield test_client

    app.dependency_overrides.clear()


def _headers(user: uuid.UUID) -> dict[str, str]:
    """En-tête d'autorisation d'un utilisateur de test."""
    return {"Authorization": f"Bearer {make_token(sub=user)}"}


def _create_meeting(client: TestClient, user: uuid.UUID) -> dict:
    """Importe une réunion (LLM simulé) pour l'utilisateur donné."""
    client.mock_llm.add_response(
        json.dumps(
            {
                "resume": "Point d'équipe.",
                "sujets": ["Démonstration"],
                "decisions": [],
                "taches": [
                    {
                        "description": "Préparer la démonstration.",
                        "responsable": "Bob",
                        "echeance_texte": None,
                        "echeance_date": None,
                        "source": "Je prépare la démonstration.",
                    }
                ],
            }
        )
    )
    transcript = "Alice : Bonjour.\nBob : Je prépare la démonstration.\n"
    response = client.post(
        "/meetings",
        data={"titre": "Réunion de A", "date_reunion": "2026-12-01"},
        files={"file": ("r.txt", io.BytesIO(transcript.encode("utf-8")), "text/plain")},
        headers=_headers(user),
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_missing_token_returns_401(auth_client: TestClient) -> None:
    """Sans jeton, les routes métier répondent 401 avec WWW-Authenticate."""
    for path in ("/meetings", "/tasks", "/meetings/1"):
        response = auth_client.get(path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


def test_invalid_token_returns_401(auth_client: TestClient) -> None:
    """Un jeton expiré est refusé avec un message générique."""
    expired = make_token(exp=datetime.now(timezone.utc) - timedelta(minutes=5))
    response = auth_client.get("/meetings", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Jeton d'accès invalide ou expiré."


def test_health_stays_public(auth_client: TestClient) -> None:
    """La route de santé reste accessible sans jeton."""
    assert auth_client.get("/health").status_code == 200


def test_created_meeting_and_tasks_belong_to_user(auth_client: TestClient) -> None:
    """La réunion et ses tâches sont enregistrées avec l'identifiant du créateur."""
    created = _create_meeting(auth_client, USER_A)
    session = auth_client.db_session_factory()
    try:
        meeting = session.get(Meeting, created["id"])
        assert meeting.owner_id == USER_A
        assert [t.owner_id for t in session.query(Task).all()] == [USER_A]
    finally:
        session.close()


def test_owner_sees_own_data(auth_client: TestClient) -> None:
    """Le propriétaire retrouve sa réunion et ses tâches."""
    created = _create_meeting(auth_client, USER_A)
    headers = _headers(USER_A)
    assert [m["id"] for m in auth_client.get("/meetings", headers=headers).json()] == [
        created["id"]
    ]
    assert auth_client.get(f"/meetings/{created['id']}", headers=headers).status_code == 200
    assert len(auth_client.get("/tasks", headers=headers).json()) == 1


def test_other_user_cannot_see_or_modify(auth_client: TestClient) -> None:
    """Un autre utilisateur ne voit rien et obtient 404 sur chaque élément du propriétaire."""
    created = _create_meeting(auth_client, USER_A)
    meeting_id = created["id"]
    task_id = created["tasks"][0]["id"]
    headers_b = _headers(USER_B)

    assert auth_client.get("/meetings", headers=headers_b).json() == []
    assert auth_client.get("/tasks", headers=headers_b).json() == []

    attempts = [
        auth_client.get(f"/meetings/{meeting_id}", headers=headers_b),
        auth_client.patch(f"/meetings/{meeting_id}", json={"titre": "Piraté"}, headers=headers_b),
        auth_client.post(f"/meetings/{meeting_id}/validate", headers=headers_b),
        auth_client.post(
            f"/meetings/{meeting_id}/decisions",
            json={"texte": "X", "source": "Bonjour."},
            headers=headers_b,
        ),
        auth_client.post(
            f"/meetings/{meeting_id}/tasks",
            json={"description": "X", "source": "Bonjour."},
            headers=headers_b,
        ),
        auth_client.patch(
            f"/meetings/{meeting_id}/tasks/{task_id}",
            json={"statut": "terminee"},
            headers=headers_b,
        ),
        auth_client.delete(f"/meetings/{meeting_id}/tasks/{task_id}", headers=headers_b),
        auth_client.patch(f"/tasks/{task_id}", json={"statut": "terminee"}, headers=headers_b),
    ]
    assert [r.status_code for r in attempts] == [404] * len(attempts)

    # Les données du propriétaire sont intactes.
    detail = auth_client.get(f"/meetings/{meeting_id}", headers=_headers(USER_A)).json()
    assert detail["titre"] == "Réunion de A"
    assert detail["decisions"] == []
    assert [t["statut"] for t in detail["tasks"]] == ["a_faire"]


def test_task_added_manually_inherits_owner(auth_client: TestClient) -> None:
    """Une tâche ajoutée à la main reçoit le propriétaire de sa réunion."""
    created = _create_meeting(auth_client, USER_A)
    response = auth_client.post(
        f"/meetings/{created['id']}/tasks",
        json={"description": "Envoyer le compte rendu.", "source": "Bonjour."},
        headers=_headers(USER_A),
    )
    assert response.status_code == 201
    session = auth_client.db_session_factory()
    try:
        assert session.get(Task, response.json()["id"]).owner_id == USER_A
    finally:
        session.close()
