"""Background scoring job (procrastinate): every 15 minutes, merge borderline same-story pairs, score
new trend stories and refresh the rest. Stops AI calls at the monthly cap."""

from __future__ import annotations

from aimantra.core.db import session_factory
from aimantra.trends import scoring
from aimantra.worker import app


@app.periodic(cron="*/15 * * * *", periodic_id="topics-score")
@app.task(name="topics.score", queue="default", lock="topics-score")  # never two at once
def score(timestamp: int) -> dict[str, int]:
    with session_factory()() as db:
        return scoring.run_all(db)
