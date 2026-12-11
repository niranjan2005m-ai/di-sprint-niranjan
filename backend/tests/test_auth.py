"""Authentication, JWT validation, and startup secret enforcement tests."""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app


def test_startup_fails_when_jwt_secret_missing_or_placeholder(monkeypatch):
    for bad_secret in ("", "replace-with-a-strong-random-secret", "short-secret"):
        monkeypatch.setenv("JWT_SECRET_KEY", bad_secret)
        get_settings.cache_clear()
        with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
            with TestClient(app):
                pass


def test_login_all_roles_and_never_return_pin_hash(client, seeded_db):
    accounts = [
        ("0000000101", "1234", "household"),
        ("0000000201", "2345", "staff"),
        ("0000000901", "9999", "owner"),
    ]
    for phone, pin, expected_role in accounts:
        resp = client.post("/auth/login", json={"phone": phone, "pin": pin})
        assert resp.status_code == 200
        body = resp.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        assert body["user"]["role"] == expected_role
        assert "pin_hash" not in body["user"]
        assert "pin_hash" not in resp.text

        me_resp = client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["phone"] == phone
        assert "pin_hash" not in me_resp.json()
        assert "pin_hash" not in me_resp.text


def test_login_rejects_invalid_credentials(client, seeded_db):
    bad_pin = client.post("/auth/login", json={"phone": "0000000101", "pin": "0000"})
    assert bad_pin.status_code == 401

    unknown_phone = client.post("/auth/login", json={"phone": "0000000999", "pin": "1234"})
    assert unknown_phone.status_code == 401


def test_jwt_rejects_missing_invalid_expired_and_wrongly_signed_tokens(client, seeded_db):
    login_resp = client.post("/auth/login", json={"phone": "0000000101", "pin": "1234"})
    user_id = login_resp.json()["user"]["id"]

    # Missing token
    assert client.get("/auth/me").status_code == 401

    # Malformed token
    assert client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401

    # Expired token
    settings = get_settings()
    expired_token = jwt.encode(
        {
            "sub": user_id,
            "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code == 401
    )

    # Wrongly signed token
    wrong_sig_token = jwt.encode(
        {
            "sub": user_id,
            "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp()),
        },
        "completely-wrong-signing-secret-key-123456",
        algorithm=settings.jwt_algorithm,
    )
    assert (
        client.get("/auth/me", headers={"Authorization": f"Bearer {wrong_sig_token}"}).status_code
        == 401
    )
