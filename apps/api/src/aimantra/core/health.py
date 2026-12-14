"""Health endpoints, the only routes that never require sign-in (docs/04 §8)."""

from __future__ import annotations

import tempfile
from typing import Any

import httpx
from fastapi import APIRouter, Response, status

from aimantra import __version__
from aimantra.core import db, migrate
from aimantra.core.config import get_settings

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict[str, Any]:
    return {"status": "ok", "version": __version__}


def _check_database() -> tuple[bool, str]:
    try:
        db.ping()
        return True, "reachable"
    except Exception as exc:
        return False, f"unreachable: {type(exc).__name__}"


def _check_migrations() -> tuple[bool, str]:
    try:
        cur, head = migrate.current_revision(), migrate.head_revision()
        if cur != head:
            return False, f"at {cur}, head is {head}"
        if not migrate.job_schema_present():
            return False, "job queue schema missing"
        return True, f"at {cur}"
    except Exception as exc:
        return False, f"unknown: {type(exc).__name__}"


def _check_media() -> tuple[bool, str]:
    root = get_settings().media_root
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=root, prefix=".health-"):
            pass
        return True, "writable"
    except OSError as exc:
        return False, f"not writable: {type(exc).__name__}"


def _check_renderer() -> tuple[bool, str]:
    try:
        r = httpx.get(f"{get_settings().renderer_url}/health", timeout=2.0)
        return (r.status_code == 200, "present" if r.status_code == 200 else f"status {r.status_code}")
    except httpx.HTTPError as exc:
        return False, f"unreachable: {type(exc).__name__}"


CHECKS = {
    "database": _check_database,
    "migrations": _check_migrations,
    "media": _check_media,
    "renderer": _check_renderer,
}


@router.get("/ready")
def ready(response: Response) -> dict[str, Any]:
    results = {name: dict(zip(("ok", "detail"), fn(), strict=True)) for name, fn in CHECKS.items()}
    ok = all(r["ok"] for r in results.values())
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if ok else "degraded", "version": __version__, "checks": results}
