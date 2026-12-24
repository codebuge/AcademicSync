"""Only tokens signed by a key we trust may identify a user."""
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.config import settings
from app.services import auth

CLAIMS = {"sub": "student-1", "aud": "authenticated"}


def hs256(secret, **extra):
    return jwt.encode({**CLAIMS, **extra}, secret, algorithm="HS256")


def test_accepts_token_signed_with_our_secret():
    assert auth._verified_claims(hs256(settings.SUPABASE_JWT_SECRET))["sub"] == "student-1"


@pytest.mark.parametrize("token", [
    hs256("attacker-secret-that-is-long-enough-123"),
    hs256(settings.SUPABASE_JWT_SECRET, exp=int(time.time()) - 3600),
    jwt.encode(CLAIMS, None, algorithm="none"),
    "c0ffee00-0000-0000-0000-000000000000",
], ids=["forged", "expired", "unsigned", "bare-user-id"])
def test_rejects_untrusted_token(token):
    from fastapi.testclient import TestClient
    from app.main import app

    response = TestClient(app).get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_es256_is_checked_against_supabase_public_key(monkeypatch):
    ours, attacker = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
    monkeypatch.setattr(auth, "_jwks_client", SimpleNamespace(
        get_signing_key_from_jwt=lambda token: SimpleNamespace(key=ours.public_key())
    ))
    good = jwt.encode(CLAIMS, ours, algorithm="ES256")
    assert auth._verified_claims(good)["sub"] == "student-1"
    with pytest.raises(jwt.PyJWTError):
        auth._verified_claims(jwt.encode(CLAIMS, attacker, algorithm="ES256"))
