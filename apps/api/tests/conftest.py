"""Tests run against a throwaway Postgres database (TEST_DATABASE_URL, default aimantra_test on dev).
The database is created fresh for the session and dropped at the end. No network or paid calls."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.orm import Session

from fake_google import FakeGoogle
from fake_image import FakeImage
from fake_llm import FakeLLM
from fake_renderer import FakeRenderer
from fake_tts import FakeTTS

if TYPE_CHECKING:
    from aimantra.identity.models import User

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
        GOOGLE_CLIENT_ID="test-client.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="test-secret",
        PUBLIC_ORIGINS="http://testserver,https://studio.example",
    )  # port 9 (discard): the renderer is absent in unit tests
    from aimantra.core.config import get_settings
    from aimantra.core.db import get_engine

    get_settings.cache_clear()
    get_engine.cache_clear()
    yield TEST_URL
    from aimantra.core import queue

    queue.close()
    get_engine().dispose()
    with psycopg.connect(_admin_url(TEST_URL), autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


# ---------------------------------------------------------------- identity (F1) fixtures

IDENTITY_TABLES = "audit_events, sessions, login_links, invites, users"
CONTENT_TABLES = (
    "renders, picture_requests, audio_tracks, scene_assets, assets, notifications, comments, approvals, "
    "content_versions, "
    "claim_sources, claims, pack_articles, "
    "research_packs, cost_entries, safety_checks, content_items, "
    "story_scores, story_items, stories, topic_prompts, "
    "raw_items, trend_sources, channels, feature_flags"
)


@pytest.fixture
def db() -> Iterator[Session]:
    """Migrated database: empty identity tables and job queue, the seeded channel and trend sources,
    approval rule back on."""
    from aimantra.core import migrate
    from aimantra.core.db import get_engine, session_factory

    migrate.upgrade()
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {CONTENT_TABLES} CASCADE"))
        conn.execute(text("TRUNCATE procrastinate_jobs CASCADE"))
    migrate.apply_seeds()  # fresh copies of the seeded channel and sources for every test
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {IDENTITY_TABLES} CASCADE"))
        conn.execute(text("UPDATE team_settings SET approval_rule_enabled = true, monthly_cap_inr = 2000"))
    from aimantra.identity.deps import signin_limiter

    signin_limiter.reset()
    with session_factory()() as s:
        yield s


@pytest.fixture(autouse=True)
def llm() -> Iterator[FakeLLM]:
    """Every test gets fake AI providers: no network, no paid calls. The local (Ollama) one fails by
    default, so a local route falls back to the fake Claude like a missing model would."""
    from aimantra.providers import llm as llm_module

    fake = FakeLLM("claude")
    local = FakeLLM("ollama", responders={})
    local.responders.clear()
    llm_module.set_providers({"claude": fake, "ollama": local})
    yield fake
    llm_module.set_providers(None)


@pytest.fixture(autouse=True)
def voice() -> Iterator[dict[str, FakeTTS]]:
    """Every test gets fake voices (F8): the free one as "kokoro", a paid one as "elevenlabs"."""
    from aimantra.providers import tts

    fakes = {"kokoro": FakeTTS("kokoro"), "elevenlabs": FakeTTS("elevenlabs", paid=True)}
    tts.set_providers(dict(fakes))
    yield fakes
    tts.set_providers(None)


@pytest.fixture(autouse=True)
def picture() -> Iterator[FakeImage]:
    """Every test gets a fake picture model (F7, D34)."""
    from aimantra.providers import image

    fake = FakeImage()
    image.set_provider(fake)
    yield fake
    image.set_provider(None)


@pytest.fixture(autouse=True)
def renderer() -> Iterator[FakeRenderer]:
    """Every test gets a fake renderer (F9): FFmpeg makes a small real MP4, no Chromium."""
    from aimantra.render import client, service

    fake = FakeRenderer()
    client.set_renderer(fake)
    service.reset_cache()
    yield fake
    client.set_renderer(None)
    service.reset_cache()


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
def app(db: Session, google: FakeGoogle) -> FastAPI:
    from aimantra.identity.deps import get_google
    from aimantra.main import create_app

    application = create_app()
    application.dependency_overrides[get_google] = lambda: google.client
    return application


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    from aimantra.identity.models import Role, User, UserStatus

    def make(email: str, role: str = "editor", status: str = "active", sub: str | None = None) -> User:
        u = User(email=email, role=Role(role), status=UserStatus(status), google_sub=sub)
        db.add(u)
        db.commit()
        return u

    return make


@pytest.fixture
def login(app: FastAPI, db: Session) -> Callable[[User], TestClient]:
    """A client signed in as `user`, sending the CSRF header like the web app does."""
    from aimantra.identity import service
    from aimantra.identity.deps import SESSION_COOKIE
    from aimantra.identity.tokens import csrf_for

    def signed_in(user: User) -> TestClient:
        token = service.start_session(db, user, method="google", ip="127.0.0.1", user_agent="pytest")
        db.commit()
        c = TestClient(app, follow_redirects=False, headers={"x-csrf-token": csrf_for(token)})
        c.cookies.set(SESSION_COOKIE, token)
        return c

    return signed_in


@pytest.fixture(autouse=True)
def media(tmp_path: Path) -> Iterator[Path]:
    """Every test stores files in its own temporary folder (F7)."""
    from aimantra.core.storage import LocalStorage, set_storage

    root = tmp_path / "media"
    set_storage(LocalStorage(root))
    yield root
    set_storage(None)
