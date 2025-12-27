import os
from pathlib import Path

DEFAULT_DB = Path("test_default.db").resolve()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{DEFAULT_DB.as_posix()}")
os.environ.setdefault("WEBHOOK_SECRET", "defaultsecret")

import hashlib
import hmac
import json
from typing import Dict, List, Tuple

import pytest
from fastapi.testclient import TestClient

from app import config as app_config
from app.main import create_app

SECRET = "testsecret"


def _body_and_headers(payload: Dict[str, str]) -> Tuple[bytes, Dict[str, str]]:
    body = json.dumps(payload).encode("utf-8")
    signature = hmac.new(SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Signature": signature,
    }
    return body, headers


def _post_messages(client: TestClient, payloads: List[Dict[str, str]]) -> None:
    for payload in payloads:
        body, headers = _body_and_headers(payload)
        response = client.post("/webhook", content=body, headers=headers)
        assert response.status_code == 200


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "app.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("WEBHOOK_SECRET", SECRET)
    app_config.reset_settings_cache()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def test_messages_filters_and_pagination(client: TestClient) -> None:
    payloads = [
        {"message_id": "a", "from": "+101", "to": "+201", "ts": "2024-01-01T00:00:00Z", "text": "hello there"},
        {"message_id": "b", "from": "+101", "to": "+202", "ts": "2024-01-02T00:00:00Z", "text": "second"},
        {"message_id": "c", "from": "+102", "to": "+203", "ts": "2024-01-03T00:00:00Z", "text": "searchable text"},
    ]
    _post_messages(client, payloads)

    resp = client.get("/messages", params={"limit": 2, "offset": 1})
    body = resp.json()
    assert body["limit"] == 2
    assert body["offset"] == 1
    assert body["total"] == 3
    assert [item["message_id"] for item in body["data"]] == ["b", "c"]

    resp = client.get("/messages", params={"from": "+101"})
    assert resp.json()["total"] == 2

    resp = client.get("/messages", params={"since": "2024-01-02T00:00:00Z"})
    assert resp.json()["total"] == 2

    resp = client.get("/messages", params={"q": "searchable"})
    body = resp.json()
    assert body["total"] == 1
    assert body["data"][0]["message_id"] == "c"
