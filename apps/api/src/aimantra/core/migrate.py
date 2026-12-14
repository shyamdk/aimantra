"""One entry point for schema changes, used by `make`, CI and the release script:
Alembic migrations (our tables) plus the procrastinate job-queue schema (applied once, if missing)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from aimantra.core.db import get_engine
from aimantra.core.logging import configure_logging, get_logger

API_ROOT = Path(__file__).resolve().parents[3]


def alembic_config() -> Config:
    cfg = Config(os.environ.get("ALEMBIC_INI", str(API_ROOT / "alembic.ini")))
    cfg.set_main_option("script_location", str(API_ROOT / "migrations"))
    return cfg


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision() -> str | None:
    with get_engine().connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def job_schema_present() -> bool:
    return inspect(get_engine()).has_table("procrastinate_jobs")


def apply_job_schema() -> bool:
    """Apply procrastinate's schema when its tables are missing. Returns True if it was applied."""
    if job_schema_present():
        return False
    from aimantra.worker import app

    with app.open():
        app.schema_manager.apply_schema()
    return True


def apply_seeds() -> dict[str, object]:
    """Starting data that must exist: the first channel (seeds/channel.yaml), the approved trend
    sources (seeds/trend_sources.yaml) and a row per declared feature flag. Never overwrites rows."""
    from aimantra.channels.service import seed_if_empty
    from aimantra.core import flags
    from aimantra.core.db import session_factory
    from aimantra.trends import service as trends

    with session_factory()() as db:
        seeded = seed_if_empty(db)
        sources = trends.seed_if_empty(db)
        added = flags.sync(db)
        db.commit()
    return {"channel_seeded": seeded, "sources_seeded": sources, "flags_added": added}


def upgrade() -> None:
    log = get_logger("migrate")
    command.upgrade(alembic_config(), "head")
    applied = apply_job_schema()
    seeds = apply_seeds()
    log.info("migrations_applied", revision=current_revision(), job_schema_applied=applied, **seeds)


def main() -> None:
    configure_logging()
    args = sys.argv[1:] or ["upgrade"]
    if args[0] == "upgrade":
        upgrade()
    elif args[0] == "check":
        cur, head = current_revision(), head_revision()
        print(f"current={cur} head={head} job_schema={job_schema_present()}")
        sys.exit(0 if cur == head and job_schema_present() else 1)
    else:
        sys.exit(f"unknown command {args[0]!r}; use upgrade or check")


if __name__ == "__main__":
    main()
