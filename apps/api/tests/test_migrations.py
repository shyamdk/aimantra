from __future__ import annotations

from alembic import command
from alembic.script import ScriptDirectory

from aimantra.core import migrate


def test_upgrade_on_empty_database_then_round_trip_latest() -> None:
    cfg = migrate.alembic_config()
    migrate.upgrade()
    head = migrate.head_revision()
    assert migrate.current_revision() == head
    assert migrate.job_schema_present()
    # downgrade / upgrade round trip of the latest migration (docs/04 §3)
    down = ScriptDirectory.from_config(cfg).get_revision(head).down_revision
    command.downgrade(cfg, down or "base")
    command.upgrade(cfg, "head")
    assert migrate.current_revision() == head


def test_job_schema_is_applied_only_once() -> None:
    migrate.upgrade()
    assert migrate.apply_job_schema() is False


def test_single_head() -> None:
    assert len(ScriptDirectory.from_config(migrate.alembic_config()).get_heads()) == 1
