from __future__ import annotations

import json

import pytest
import structlog

from aimantra.core.config import Settings
from aimantra.core.logging import REDACTED, configure_logging, get_logger, redact


def test_redacts_sensitive_keys_including_nested() -> None:
    out = redact(
        None, "info", {"event": "x", "api_key": "sk-123", "headers": {"Authorization": "Bearer t"}, "n": 1}
    )
    assert out["api_key"] == REDACTED
    assert out["headers"]["Authorization"] == REDACTED
    assert out["n"] == 1


def test_logs_are_json_and_never_contain_the_secret(capsys: pytest.CaptureFixture[str]) -> None:
    structlog.reset_defaults()
    configure_logging("INFO", json=True)
    get_logger("t").info("calling_provider", token="secret-value", provider="x")
    line = capsys.readouterr().out.strip().splitlines()[-1]
    data = json.loads(line)
    assert data["token"] == REDACTED
    assert "secret-value" not in line


def test_invalid_setting_stops_startup() -> None:
    with pytest.raises(ValueError):
        Settings(database_url="not-a-url")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Settings(env="prod")  # type: ignore[arg-type]


def test_sqlalchemy_url_uses_psycopg_driver() -> None:
    s = Settings(database_url="postgresql://u:p@127.0.0.1:5433/db")  # type: ignore[arg-type]
    assert s.sqlalchemy_url.startswith("postgresql+psycopg://")


def test_heartbeat_task_is_periodic() -> None:
    from aimantra.worker import app, heartbeat

    assert heartbeat(123) == 123
    assert "core.heartbeat" in app.tasks
    assert any(p.periodic_id == "heartbeat" for p in app.periodic_registry.periodic_tasks.values())


def test_the_worker_knows_every_table() -> None:
    """A job only imports its own domain; foreign keys to other domains (stories.prompt_id →
    topic_prompts) must still resolve, or every flush fails in the worker (v0.5.0 bug)."""
    import subprocess
    import sys

    code = (
        "import importlib, aimantra.worker as w\n"
        "for path in w.app.import_paths: importlib.import_module(path)\n"  # as the worker loads them
        "from sqlalchemy.orm import configure_mappers\n"
        "from aimantra.core.db import Base\n"
        "configure_mappers()\n"
        "for t in Base.metadata.sorted_tables: [fk.column for fk in t.foreign_keys]\n"
        "print(len(Base.metadata.tables))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)  # noqa: S603
    assert out.returncode == 0, out.stderr[-2000:]
