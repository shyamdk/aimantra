"""Deferring background jobs from the API process.

The worker opens its own connection pool; the API opens procrastinate's synchronous one here, once
per process, the first time a request queues a job. The worker module is imported lazily so its
database URL is read from the settings in force at that moment (tests point it at the test database)."""

from __future__ import annotations

import threading

import procrastinate

_lock = threading.Lock()
_opened: procrastinate.App | None = None


def job_app() -> procrastinate.App:
    global _opened
    with _lock:
        if _opened is None:
            from aimantra.worker import app

            app.open()
            _opened = app
        return _opened


def close() -> None:
    global _opened
    with _lock:
        if _opened is not None:
            _opened.close()
            _opened = None
