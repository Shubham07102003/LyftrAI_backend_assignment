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

SECRET = "testsecret"


def _body_and_headers(payload: Dict[str, str]) -> Tuple[bytes, Dict[str, str]]:
    body = json.dumps(payload).encode("utf-8")
    signature = hmac.new(SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    headers = {"Content-Type": "application/json", "X-Signature": signature}
    return body, headers


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "app.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("WEBHOOK_SECRET", SECRET)
    app_config.reset_settings_cache()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def _send(client: TestClient, payload: Dict[str, str]) -> None:
    body, headers = _body_and_headers(payload)
    response = client.post("/webhook", content=body, headers=headers)
    assert response.status_code == 200


def test_stats_endpoint_returns_aggregates(client: TestClient) -> None:
    messages = [
        {"message_id": "m1", "from": "+111", "to": "+211", "ts": "2024-02-01T00:00:00Z", "text": "alpha"},
        {"message_id": "m2", "from": "+111", "to": "+212", "ts": "2024-02-02T00:00:00Z", "text": "beta"},
        {"message_id": "m3", "from": "+112", "to": "+213", "ts": "2024-02-03T00:00:00Z", "text": "gamma"},
    ]
    for payload in messages:
        _send(client, payload)

    stats = client.get("/stats").json()
    assert stats["total_messages"] == 3
    assert stats["senders_count"] == 2
    assert stats["first_message_ts"] == "2024-02-01T00:00:00Z"
    assert stats["last_message_ts"] == "2024-02-03T00:00:00Z"
    assert stats["messages_per_sender"][0]["from_msisdn"] == "+111"
    assert stats["messages_per_sender"][0]["count"] == 2


def test_ready_fails_without_secret(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "app.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    app_config.reset_settings_cache()
    app = create_app()
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 503
