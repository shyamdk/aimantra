"""F3: trend sources, fetching with per-source isolation, storing, clustering into stories, the
seed and the API. Fixtures and a fake web only; no network."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from aimantra.core.config import get_settings
from aimantra.identity.models import AuditEvent, User
from aimantra.trends import service
from aimantra.trends.models import RawItem, SourceKind, Story, StoryItem, TrendSource
from aimantra.trends.schemas import SourceCreate
from fake_web import FakeWeb, fixture, rss

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
WIKI = "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{date}"
YOUTUBE = "https://www.googleapis.com/youtube/v3/videos?part=snippet&chart=mostPopular&videoCategoryId=28"


@pytest.fixture
def web() -> FakeWeb:
    return FakeWeb()


@pytest.fixture
def add_source(db: Session) -> Callable[..., TrendSource]:
    def add(name: str, url: str, kind: str = "rss", tier: int = 2, enabled: bool = True) -> TrendSource:
        s = TrendSource(
            name=name, kind=SourceKind(kind), url=url, tier=tier, enabled=enabled, poll_minutes=60
        )
        db.add(s)
        db.commit()
        return s

    return add


def fetch(db: Session, web: FakeWeb, *sources: TrendSource, now: datetime = NOW) -> list[service.Outcome]:
    with web.fetcher() as f:
        return [service.fetch_source(db, s.id, f, now=now) for s in sources]


def stories(db: Session) -> list[tuple[str, int]]:
    """(story title, number of items) for every story, oldest first."""
    rows = db.execute(
        select(Story.title, func.count(StoryItem.id))
        .join(StoryItem, StoryItem.story_id == Story.id)
        .group_by(Story.id)
        .order_by(Story.created_at, Story.title)
    ).all()
    return [(t, n) for t, n in rows]


# ---------------------------------------------------------------- fetching and isolation


def test_a_broken_or_slow_feed_does_not_stop_the_others(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    good = add_source("NASA", "https://nasa.example/feed")
    html = add_source("Moved", "https://moved.example/feed")
    slow = add_source("Slow", "https://slow.example/feed")
    private = add_source("Internal", "http://10.0.0.8/feed")
    also_good = add_source("ESA", "https://esa.example/feed")
    web.add("https://nasa.example/feed", fixture("nasa.rss.xml"))
    web.add("https://moved.example/feed", fixture("not_a_feed.html"))

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    web.on("https://slow.example/feed", timeout)
    web.add("https://esa.example/feed", fixture("esa.rss.xml"))

    with web.fetcher() as f:
        outcomes = service.fetch_sources(db, [good.id, html.id, slow.id, private.id, also_good.id], f)

    assert [(o.source, o.ok, o.new_items) for o in outcomes] == [
        ("NASA", True, 3),
        ("Moved", False, 0),
        ("Slow", False, 0),
        ("Internal", False, 0),
        ("ESA", True, 4),
    ]
    db.expire_all()
    assert html.last_error == "not a valid RSS or Atom feed"
    assert slow.last_error is not None and "timed out" in slow.last_error
    assert private.last_error is not None and "private or internal" in private.last_error
    assert good.last_error is None and good.last_ok_at is not None and good.last_new_items == 3
    assert db.scalar(select(func.count()).select_from(RawItem)) == 7


def test_an_unexpected_crash_in_one_source_is_recorded_and_contained(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource], monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = add_source("Bad", "https://bad.example/feed")
    good = add_source("Good", "https://good.example/feed")
    web.add("https://bad.example/feed", rss([("Something", "https://bad.example/a")]))
    web.add("https://good.example/feed", rss([("Other thing", "https://good.example/a")]))
    real = service._ingest

    def explode(db: Session, source: TrendSource, *a: Any, **k: Any) -> service.Outcome:
        if source.name == "Bad":
            raise RuntimeError("bug")
        return real(db, source, *a, **k)

    monkeypatch.setattr(service, "_ingest", explode)
    out = fetch(db, web, bad, good)
    assert [(o.ok, o.error) for o in out] == [
        (False, "unexpected error (RuntimeError); see the worker log"),
        (True, None),
    ]
    assert db.scalar(select(func.count()).select_from(RawItem)) == 1  # nothing half-saved from Bad


def test_errors_clear_after_a_good_fetch(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    s = add_source("Flaky", "https://flaky.example/feed")
    web.add("https://flaky.example/feed", b"", status=404)
    fetch(db, web, s)
    db.expire_all()
    assert s.last_error == "https://flaky.example/feed answered 404"
    web.add("https://flaky.example/feed", rss([("Hello", "https://flaky.example/1")]))
    fetch(db, web, s)
    db.expire_all()
    assert s.last_error is None and s.last_new_items == 1


# ---------------------------------------------------------------- storing items


def test_refetching_does_not_duplicate_or_resolve_again(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    s = add_source("Outlet", "https://outlet.example/feed")
    web.add(
        "https://outlet.example/feed",
        rss([("Webb finds water on a distant moon", "https://feeds.example/~r/1")]),
    )
    web.redirect("https://feeds.example/~r/1", "https://www.outlet.example/space/webb-water?utm_source=rss")

    first = fetch(db, web, s)[0]
    item = db.scalars(select(RawItem)).one()
    assert item.canonical_url == "https://outlet.example/space/webb-water"
    assert item.link_url == "https://feeds.example/~r/1"
    assert (first.new_items, first.new_stories) == (1, 1)

    heads = len(web.urls("HEAD"))
    second = fetch(db, web, s, now=NOW + timedelta(hours=1))[0]
    assert (second.new_items, second.seen) == (0, 1)
    assert len(web.urls("HEAD")) == heads  # recognised by its feed link, not resolved again
    assert db.scalar(select(func.count()).select_from(RawItem)) == 1


def test_url_variants_from_two_sources_are_one_item(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    a = add_source("A", "https://a.example/feed")
    b = add_source("B", "https://b.example/feed")
    web.add(
        "https://a.example/feed",
        rss([("Robot learns to fold laundry", "https://www.lab.example/robot?utm_source=a")]),
    )
    web.add(
        "https://b.example/feed", rss([("Robot learns to fold laundry", "http://lab.example/robot/#top")])
    )
    out = fetch(db, web, a, b)
    assert [(o.new_items, o.seen) for o in out] == [(1, 0), (0, 1)]
    assert db.scalars(select(RawItem.canonical_url)).all() == ["https://lab.example/robot"]


# ---------------------------------------------------------------- clustering into stories


def test_title_variants_from_different_outlets_group_into_one_story(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource], login: Login, make_user: MakeUser
) -> None:
    a = add_source("Space Daily", "https://a.example/feed", tier=2)
    b = add_source("NASA", "https://b.example/feed", tier=1)
    web.add(
        "https://a.example/feed",
        rss(
            [
                (
                    "NASA's Perseverance rover finds signs of ancient lake on Mars - Space Daily",
                    "https://a.example/1",
                ),
                ("Boston Dynamics unveils new electric Atlas robot", "https://a.example/2"),
            ],
            title="Space Daily",
        ),
    )
    web.add(
        "https://b.example/feed",
        rss(
            [
                ("Perseverance Rover Finds Signs of an Ancient Lake on Mars", "https://b.example/9"),
                ("Boston Dynamics unveils all-new electric Atlas humanoid robot", "https://b.example/8"),
            ]
        ),
    )
    out = fetch(db, web, a, b)
    assert [o.new_stories for o in out] == [2, 0]
    assert sorted(stories(db)) == [
        ("Boston Dynamics unveils new electric Atlas robot", 2),
        ("NASA's Perseverance rover finds signs of ancient lake on Mars", 2),
    ]

    listed = login(make_user("e@example.com")).get("/api/stories").json()
    mars = next(s for s in listed if "Perseverance" in s["title"])
    assert mars["source_count"] == 2
    assert [(i["source_name"], i["source_tier"], i["url"]) for i in mars["items"]] == [
        ("NASA", 1, "https://b.example/9"),  # every source link kept, best tier first
        ("Space Daily", 2, "https://a.example/1"),
    ]


def test_similar_but_different_stories_stay_separate(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    a = add_source("A", "https://a.example/feed")
    b = add_source("B", "https://b.example/feed")
    web.add(
        "https://a.example/feed",
        rss(
            [
                ("NASA delays Artemis III moon landing", "https://a.example/1"),
                ("New study links coffee to longer life", "https://a.example/2"),
                ("Fusion breakthrough confirmed by independent lab", "https://a.example/3"),
            ]
        ),
    )
    web.add(
        "https://b.example/feed",
        rss(
            [
                ("NASA delays Artemis IV moon landing", "https://b.example/1"),
                ("New study links tea to longer life", "https://b.example/2"),
                ("Fusion breakthrough not confirmed by independent lab", "https://b.example/3"),
            ]
        ),
    )
    fetch(db, web, a, b)
    assert len(stories(db)) == 6 and all(n == 1 for _, n in stories(db))


def test_only_stories_from_the_last_72_hours_are_matched(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    a = add_source("A", "https://a.example/feed")
    b = add_source("B", "https://b.example/feed")
    web.add(
        "https://a.example/feed", rss([("Comet Tsuchinshan brightens in evening sky", "https://a.example/1")])
    )
    web.add(
        "https://b.example/feed",
        rss([("Comet Tsuchinshan brightens in the evening sky", "https://b.example/1")]),
    )
    fetch(db, web, a)
    fetch(db, web, b, now=NOW + timedelta(hours=73))
    assert [n for _, n in stories(db)] == [1, 1]


# ---------------------------------------------------------------- chart sources


def test_wikipedia_uses_yesterday_and_falls_back_a_day(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    s = add_source("Wikipedia", WIKI, kind="wikipedia", tier=3)
    yesterday = WIKI.replace("{date}", "2026/12/13")
    day_before = WIKI.replace("{date}", "2026/12/12")
    web.add(yesterday, b"", status=404)  # not published yet
    web.add(day_before, fixture("wikipedia_top.json"))
    out = fetch(db, web, s)[0]
    assert out.ok and out.new_items == 50
    assert web.urls("GET") == [yesterday, day_before]
    item = db.scalar(select(RawItem).where(RawItem.title == "Lee Majors"))
    assert item is not None and item.metrics["day"] == "2026-12-12"  # the day the list is for
    assert item.metrics["history"] == {"2026-12-12": 735726}
    assert not web.urls("HEAD")  # API links are not resolved


def test_a_chart_entry_seen_again_updates_its_numbers_and_story(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    s = add_source("Wikipedia", WIKI, kind="wikipedia", tier=3)
    web.add(WIKI.replace("{date}", "2026/12/13"), fixture("wikipedia_top.json"))
    fetch(db, web, s)
    later = NOW + timedelta(days=1)
    body = fixture("wikipedia_top.json").replace(b'"views": 735726', b'"views": 900000')
    web.add(WIKI.replace("{date}", "2026/12/14"), body)
    out = fetch(db, web, s, now=later)[0]
    assert out.new_items == 0 and out.seen == 50
    item = db.scalar(select(RawItem).where(RawItem.title == "Lee Majors"))
    assert item is not None
    db.refresh(item)
    assert item.metrics["history"] == {"2026-12-13": 735726, "2026-12-14": 900000}
    story = db.scalar(select(Story).join(StoryItem).where(StoryItem.raw_item_id == item.id))
    assert story is not None and story.last_seen_at == later


@pytest.fixture
def youtube_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-test-key")
    get_settings.cache_clear()
    yield "yt-test-key"
    monkeypatch.delenv("YOUTUBE_API_KEY")
    get_settings.cache_clear()


def test_youtube_needs_a_key(db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]) -> None:
    s = add_source("YouTube", YOUTUBE, kind="youtube_chart", tier=3)
    out = fetch(db, web, s)[0]
    assert not out.ok and out.error is not None and "YOUTUBE_API_KEY" in out.error
    assert web.requests == []


def test_youtube_sends_the_key_but_never_stores_it(
    db: Session, web: FakeWeb, add_source: Callable[..., TrendSource], youtube_key: str
) -> None:
    s = add_source("YouTube", YOUTUBE, kind="youtube_chart", tier=3)
    web.add(f"{YOUTUBE}&key={youtube_key}", fixture("youtube_chart.json"))
    assert fetch(db, web, s)[0].new_items == 2
    web.add(f"{YOUTUBE}&key={youtube_key}", b"", status=403)
    out = fetch(db, web, s, now=NOW + timedelta(hours=3))[0]
    db.expire_all()
    assert out.error == "https://www.googleapis.com/youtube/v3/videos answered 403"
    assert youtube_key not in (s.last_error or "")


# ---------------------------------------------------------------- seed and scheduling


def test_seed_creates_the_approved_sources_once(db: Session) -> None:
    entries = yaml.safe_load(service.SEED_FILE.read_text())
    assert 12 <= len(entries) <= 16
    for e in entries:
        SourceCreate.model_validate(e)
    sources = db.scalars(select(TrendSource)).all()
    assert len(sources) == len(entries)
    assert {s.name for s in sources if not s.enabled} == {
        "YouTube most popular, Science & Technology (India)"
    }
    assert all(60 <= s.poll_minutes <= 180 for s in sources)
    assert service.seed_if_empty(db) == 0


def test_due_sources(db: Session, add_source: Callable[..., TrendSource]) -> None:
    db.execute(text("DELETE FROM trend_sources"))
    fresh = add_source("Fresh", "https://a.example/feed")
    recent = add_source("Recent", "https://b.example/feed")
    old = add_source("Old", "https://c.example/feed")
    add_source("Off", "https://d.example/feed", enabled=False)
    recent.last_attempt_at = NOW - timedelta(minutes=30)
    old.last_attempt_at = NOW - timedelta(minutes=61)
    db.commit()
    assert sorted(s.name for s in service.due_sources(db, NOW)) == sorted([fresh.name, old.name])


def test_fetch_jobs_are_registered_and_dispatch_is_periodic() -> None:
    from aimantra.trends import jobs  # noqa: F401  (registers the tasks)
    from aimantra.worker import app

    assert {"trends.dispatch", "trends.fetch_source"} <= set(app.tasks)
    assert any(p.periodic_id == "trends-dispatch" for p in app.periodic_registry.periodic_tasks.values())


# ---------------------------------------------------------------- API


@pytest.fixture
def owner(login: Login, make_user: MakeUser) -> TestClient:
    return login(make_user("o@example.com", "owner"))


NEW = {"name": "Quanta Test", "kind": "rss", "url": "https://q.example/feed", "tier": 2, "poll_minutes": 120}


def test_owner_manages_sources_and_it_is_logged(owner: TestClient, db: Session) -> None:
    r = owner.post("/api/trend-sources", json=NEW)
    assert r.status_code == 201, r.text
    src = r.json()
    assert (src["status"], src["item_count"], src["enabled"]) == ("never", 0, True)
    r = owner.patch(f"/api/trend-sources/{src['id']}", json={"enabled": False, "tier": 1})
    assert (r.json()["status"], r.json()["tier"]) == ("off", 1)
    assert owner.delete(f"/api/trend-sources/{src['id']}").status_code == 204
    actions = db.scalars(select(AuditEvent.action).order_by(AuditEvent.created_at)).all()
    assert [a for a in actions if a.startswith("source.") and a != "source.seeded"] == [
        "source.created",
        "source.updated",
        "source.deleted",
    ]
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "source.updated"))
    assert ev is not None and ev.data["changes"] == {
        "enabled": {"from": True, "to": False},
        "tier": {"from": 2, "to": 1},
    }


def test_source_list_shows_status_per_source(
    owner: TestClient, db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    s = add_source("Broken", "https://broken.example/feed")
    fetch(db, web, s)
    row = next(x for x in owner.get("/api/trend-sources").json() if x["name"] == "Broken")
    assert row["status"] == "error" and row["last_error"] == "https://broken.example/feed answered 404"


@pytest.mark.parametrize(
    ("change", "field", "message"),
    [
        ({"tier": 4}, "tier", ""),
        ({"poll_minutes": 5}, "poll_minutes", "at least 60"),
        ({"url": "ftp://x.example/feed"}, "", "https://"),
        ({"kind": "wikipedia"}, "", "Wikimedia top-pageviews"),
        ({"kind": "youtube_chart", "url": YOUTUBE + "&key=abc"}, "", "must not contain the API key"),
        ({"name": ""}, "name", "can't be empty"),
        ({"surprise": 1}, "surprise", "isn't a known field"),
    ],
)
def test_source_validation_is_clear(
    owner: TestClient, change: dict[str, Any], field: str, message: str
) -> None:
    r = owner.post("/api/trend-sources", json=NEW | change)
    assert r.status_code == 422, r.text
    errors = r.json()["errors"]
    assert any(e["field"] == field and message in e["message"] for e in errors), errors


def test_patch_rechecks_the_whole_source(owner: TestClient) -> None:
    src = owner.post("/api/trend-sources", json=NEW).json()
    r = owner.patch(f"/api/trend-sources/{src['id']}", json={"kind": "wikipedia"})
    assert r.status_code == 422 and "Wikimedia" in r.json()["detail"]


def test_duplicate_names_and_deleting_used_sources_are_refused(
    owner: TestClient, db: Session, web: FakeWeb, add_source: Callable[..., TrendSource]
) -> None:
    assert owner.post("/api/trend-sources", json=NEW).status_code == 201
    assert owner.post("/api/trend-sources", json=NEW | {"name": "quanta TEST"}).status_code == 409
    s = add_source("Used", "https://used.example/feed")
    web.add("https://used.example/feed", rss([("Hello", "https://used.example/1")]))
    fetch(db, web, s)
    r = owner.delete(f"/api/trend-sources/{s.id}")
    assert r.status_code == 409 and "Turn it off" in r.json()["detail"]


def test_editors_see_and_fetch_but_do_not_manage(login: Login, make_user: MakeUser, db: Session) -> None:
    editor = login(make_user("e@example.com", "editor"))
    sources = editor.get("/api/trend-sources").json()
    assert len(sources) >= 12
    assert editor.post("/api/trend-sources", json=NEW).status_code == 403
    assert editor.patch(f"/api/trend-sources/{sources[0]['id']}", json={"tier": 1}).status_code == 403

    r = editor.post(f"/api/trend-sources/{sources[0]['id']}/fetch")
    assert r.status_code == 202 and r.json() == {"queued": 1, "already_queued": 0}
    assert editor.post(f"/api/trend-sources/{sources[0]['id']}/fetch").json() == {
        "queued": 0,
        "already_queued": 1,
    }
    enabled = sum(1 for s in sources if s["enabled"])
    assert editor.post("/api/trend-sources/fetch-all").json() == {"queued": enabled - 1, "already_queued": 1}

    jobs = db.execute(text("SELECT task_name, args FROM procrastinate_jobs WHERE status = 'todo'")).all()
    assert len(jobs) == enabled and {t for t, _ in jobs} == {"trends.fetch_source"}
    assert {a["source_id"] for _, a in jobs} == {s["id"] for s in sources if s["enabled"]}
    requested = db.scalars(select(AuditEvent).where(AuditEvent.action == "source.fetch_requested")).all()
    assert len(requested) == 3


def test_fetch_now_for_a_missing_source_is_404(owner: TestClient) -> None:
    assert owner.post(f"/api/trend-sources/{uuid.uuid4()}/fetch").status_code == 404
