"""Background jobs (procrastinate, stored in Postgres).

Run with: procrastinate --app=aimantra.worker.app worker
"""

from __future__ import annotations

import procrastinate

import aimantra.models  # noqa: F401  every table, so cross-domain foreign keys resolve in jobs
from aimantra.core.config import get_settings
from aimantra.core.logging import configure_logging, get_logger

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(conninfo=get_settings().libpq_url),
    import_paths=[
        "aimantra.worker",
        "aimantra.trends.jobs",
        "aimantra.topics.jobs",
        "aimantra.research.jobs",
        "aimantra.editorial.jobs",
        "aimantra.assets.jobs",
        "aimantra.audio.jobs",
        "aimantra.render.jobs",
    ],
)
configure_logging(get_settings().log_level, get_settings().log_json)  # every task logs the same way


@app.periodic(cron="*/10 * * * *", periodic_id="heartbeat")
@app.task(name="core.heartbeat", queue="default")
def heartbeat(timestamp: int) -> int:
    """No-op periodic task (F0): proves the scheduler and worker run. Returns the scheduled timestamp."""
    configure_logging(get_settings().log_level, get_settings().log_json)
    get_logger("worker").info("heartbeat", scheduled_at=timestamp)
    return timestamp
