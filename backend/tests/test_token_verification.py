"""Only tokens signed by a key we trust may identify a user."""
import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.config import settings
from app.services import auth
from tests.test_academic_planning import Session, client, engine  # noqa: F401  (shared fixtures)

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
    # Our shared secret must not open accounts once Supabase is in use.
    with pytest.raises(jwt.PyJWTError):
        auth._verified_claims(hs256(settings.SUPABASE_JWT_SECRET))


def test_nobody_can_make_themselves_admin(client):
    token = hs256(settings.SUPABASE_JWT_SECRET, sub="wannabe-admin", email="w@test.com",
                  user_metadata={"role": "admin"})
    me = client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["role"] == "student"


def test_local_login_needs_the_right_password(client, monkeypatch):
    from app.api import endpoints

    monkeypatch.setattr(endpoints, "supabase_client", None)
    monkeypatch.setattr(endpoints, "parse_grading_scale_table", lambda _: {"rows": [], "error_code": None})
    made = client.post("/api/auth/signup", data={"email": "pw@example.com", "password": "right-password"},
                       files={"grading_scale_image": ("s.png", b"x", "image/png")})
    assert made.status_code == 201, made.text
    assert b"right-password" not in endpoints.LOCAL_PASSWORD_HASHES["pw@example.com"]

    def login(password):
        return client.post("/api/auth/login", data={"username": "pw@example.com", "password": password}).status_code

    assert (login("right-password"), login("another-guess")) == (200, 401)
    endpoints.LOCAL_PASSWORD_HASHES.clear()  # as after a restart
    assert login("right-password") == 401


def test_google_key_stays_out_of_error_messages(monkeypatch):
    import httpx
    from app.services import ocr

    def fail(url, **kwargs):
        return httpx.Response(403, request=httpx.Request("POST", url))

    monkeypatch.setattr(ocr.httpx, "post", fail)
    with pytest.raises(httpx.HTTPStatusError) as error:
        ocr._call_vision_api_key(b"image", "my-google-key")
    assert "my-google-key" not in str(error.value)
