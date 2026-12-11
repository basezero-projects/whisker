"""Tests for HMAC middleware that verifies gateway-signed requests."""
import hashlib
import hmac
import time

import pytest


def _sign(secret: str, body: str, ts: int) -> str:
    mac = hmac.new(secret.encode(), f"{ts}.{body}".encode(), hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


@pytest.fixture
def client(monkeypatch, tmp_db):
    monkeypatch.setenv("WHISKER_INTERNAL_SECRET", "test-secret")
    import importlib
    from backend import main
    importlib.reload(main)
    from fastapi.testclient import TestClient
    return TestClient(main.app)


def test_internal_endpoint_rejects_unsigned(client):
    res = client.get("/api/internal/health")
    assert res.status_code == 401


def test_internal_endpoint_rejects_bad_signature(client):
    res = client.get(
        "/api/internal/health",
        headers={
            "X-Whisker-Timestamp": str(int(time.time())),
            "X-Whisker-Signature": "sha256=deadbeef",
        },
    )
    assert res.status_code == 401


def test_internal_endpoint_accepts_valid_signature(client):
    ts = int(time.time())
    body = ""
    sig = _sign("test-secret", body, ts)
    res = client.get(
        "/api/internal/health",
        headers={
            "X-Whisker-Timestamp": str(ts),
            "X-Whisker-Signature": sig,
        },
    )
    assert res.status_code == 200


def test_public_endpoint_unaffected(client):
    res = client.get("/api/transcripts")
    assert res.status_code == 200


def test_internal_transcripts_requires_signature(client):
    res = client.get("/api/internal/transcripts")
    assert res.status_code == 401
