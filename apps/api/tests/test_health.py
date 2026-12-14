from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from aimantra.core import health, migrate


@pytest.fixture
def client() -> TestClient:
    from aimantra.main import create_app

    return TestClient(create_app())


def test_live_needs_nothing(client: TestClient) -> None:
    r = client.get("/health/live")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.headers["x-request-id"]


def test_ready_reports_each_check_and_fails_without_migrations(client: TestClient) -> None:
    r = client.get("/health/ready")
    assert r.status_code == 503
    checks = r.json()["checks"]
    assert set(checks) == {"database", "migrations", "media", "renderer"}
    assert checks["database"]["ok"] is True
    assert checks["media"]["ok"] is True
    assert checks["renderer"]["ok"] is False  # no renderer in unit tests


def test_ready_ok_when_every_check_passes(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    migrate.upgrade()
    monkeypatch.setitem(health.CHECKS, "renderer", lambda: (True, "present"))
    body: dict[str, Any] = client.get("/health/ready").json()
    assert body["status"] == "ok", body
    assert body["checks"]["migrations"]["ok"] is True


def test_request_id_is_echoed(client: TestClient) -> None:
    assert client.get("/health/live", headers={"x-request-id": "abc"}).headers["x-request-id"] == "abc"
