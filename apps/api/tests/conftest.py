"""Tests run against a throwaway Postgres database (TEST_DATABASE_URL, default aimantra_test on dev).
The database is created fresh for the session and dropped at the end. No network or paid calls."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

TEST_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://aimantra:aimantra@127.0.0.1:5433/aimantra_test")


def _admin_url(url: str) -> str:
    return url.rsplit("/", 1)[0] + "/postgres"


@pytest.fixture(scope="session", autouse=True)
def test_database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    name = TEST_URL.rsplit("/", 1)[1]
    with psycopg.connect(_admin_url(TEST_URL), autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    media: Path = tmp_path_factory.mktemp("media")
    os.environ.update(
        DATABASE_URL=TEST_URL,
        ENV="test",
        MEDIA_ROOT=str(media),
        LOG_JSON="true",
        RENDERER_URL="http://127.0.0.1:9",
    )  # port 9 (discard): the renderer is absent in unit tests
    from aimantra.core.config import get_settings
    from aimantra.core.db import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()
    yield TEST_URL
    get_engine().dispose()
    with psycopg.connect(_admin_url(TEST_URL), autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
