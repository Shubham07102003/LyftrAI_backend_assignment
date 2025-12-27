import os
from pathlib import Path

DEFAULT_DB = Path("test_default.db").resolve()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{DEFAULT_DB.as_posix()}")
os.environ.setdefault("WEBHOOK_SECRET", "defaultsecret")

import hashlib
import hmac
import json
from typing import Dict, Tuple

import pytest
from fastapi.testclient import TestClient

from app import config as app_config
from app.main import create_app


def _body_and_headers(payload: Dict[str, str], secret: str) -> Tuple[bytes, Dict[str, str]]:
    body = json.dumps(payload).encode("utf-8")
    signature = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Signature": signature,
    }
    return body, headers


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "app.db"
    secret = "testsecret"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("WEBHOOK_SECRET", secret)
    app_config.reset_settings_cache()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def test_webhook_rejects_invalid_signature(client: TestClient) -> None:
    payload = {
        "message_id": "msg-1",
        "from": "+10000000001",
        "to": "+10000000002",
        "ts": "2024-01-01T00:00:00Z",
        "text": "Hi",
    }
    body = json.dumps(payload)
    response = client.post(
        "/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Signature": "badsign"},
    )
    assert response.status_code == 401
    assert response.json() == {"detail": "invalid signature"}


def test_webhook_idempotent_insert(client: TestClient) -> None:
    payload = {
        "message_id": "msg-2",
        "from": "+10000000003",
        "to": "+10000000004",
        "ts": "2024-01-02T00:00:00Z",
        "text": "First",
    }
    body, headers = _body_and_headers(payload, "testsecret")

    first = client.post("/webhook", content=body, headers=headers)
    assert first.status_code == 200
    assert first.json() == {"status": "ok"}

    second = client.post("/webhook", content=body, headers=headers)
    assert second.status_code == 200
    assert second.json() == {"status": "ok"}

    messages = client.get("/messages").json()
    assert messages["total"] == 1
    assert messages["data"][0]["message_id"] == "msg-2"
