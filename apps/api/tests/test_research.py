"""F5 research pack: article reading (robots, paywalls), the claim rules, the research job, editing
claims, cancelling, failures and the safety check. Fake web and fake AI only."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aimantra.core.costs import CostEntry
from aimantra.editorial.models import ContentItem
from aimantra.identity.models import AuditEvent, User
from aimantra.providers.llm.base import Usage
from aimantra.research import service
from aimantra.research.extract import MAX_CHARS, Article, Robots, extract, read_article, site_of
from aimantra.research.models import Claim, PackArticle, PackStatus, ResearchPack
from aimantra.research.schemas import AIClaim, AISource, ResearchOut
from aimantra.safety.service import CategoryScores, SafetyVerdict
from aimantra.topics import routes as topic_routes
from aimantra.trends.models import RawItem, StoryItem
from fake_llm import FakeLLM, failing
from fake_llm import research as fake_research
from fake_web import FakeWeb
from test_topics import add_story

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]

PARA = (
    "Engineers at the agency confirmed on Monday that the lunar rover had found water ice in a shaded "
    "crater near the south pole, a result scientists have waited on for more than a decade. "
)


def page(title: str, paragraphs: int = 8, extra: str = "") -> bytes:
    body = "".join(f"<p>{PARA}Paragraph {n}.</p>" for n in range(paragraphs))
    return (
        f"<html><head><title>{title}</title><meta property='og:site_name' content='Example News'>"
        f"<meta name='date' content='2026-12-01'></head><body><article><h1>{title}</h1>{body}{extra}"
        "</article></body></html>"
    ).encode()


HTML = {"content-type": "text/html; charset=utf-8"}


# ---------------------------------------------------------------- reading articles


def test_a_readable_article_gives_its_text_title_and_date() -> None:
    web = FakeWeb()
    web.add("https://news.example/a", page("Rover finds ice"), headers=HTML)
    with web.fetcher() as f:
        art = read_article("https://news.example/a", f, Robots(f))
    assert art.status == "ok" and "water ice" in art.text and len(art.text) <= MAX_CHARS
    assert art.title == "Rover finds ice" and str(art.published_at) == "2026-12-01"
    assert "https://news.example/robots.txt" in web.urls("GET")  # robots.txt checked first


@pytest.mark.parametrize(
    ("robots", "status", "expected"),
    [
        (b"User-agent: *\nDisallow: /", 200, "robots"),
        (b"User-agent: AIMantra\nDisallow: /news/", 200, "robots"),
        (b"User-agent: *\nDisallow: /private/", 200, "ok"),
        (b"", 404, "ok"),  # no robots.txt: allowed
        (b"", 503, "robots"),  # can't tell: not allowed
    ],
)
def test_robots_txt_is_respected(robots: bytes, status: int, expected: str) -> None:
    web = FakeWeb()
    web.add("https://site.example/robots.txt", robots, status=status, headers={"content-type": "text/plain"})
    web.add("https://site.example/news/a", page("Story"), headers=HTML)
    with web.fetcher(retries=0) as f:
        art = read_article("https://site.example/news/a", f, Robots(f))
    assert art.status == expected
    if expected == "robots":
        assert "https://site.example/news/a" not in web.urls()  # the page itself is never fetched


def test_a_paywall_teaser_is_recorded_not_worked_around() -> None:
    web = FakeWeb()
    teaser = page("Big story", paragraphs=1, extra="<p>Subscribe to continue reading.</p>")
    web.add("https://paper.example/a", teaser, headers=HTML)
    with web.fetcher() as f:
        art = read_article("https://paper.example/a", f, Robots(f))
    assert art.status == "paywall" and "subscription" in art.note
    assert [r.headers.get("cookie") for r in web.requests] == [None] * len(web.requests)  # no cookies sent
    assert web.urls("GET").count("https://paper.example/a") == 1  # one plain request, no tricks


def test_short_pages_and_non_html_are_skipped() -> None:
    assert extract(
        Article(url="https://x.example/a"), "<html><body><p>Too short.</p></body></html>"
    ).status == ("too_short")
    web = FakeWeb()
    web.add("https://x.example/f.pdf", b"%PDF-1.7", headers={"content-type": "application/pdf"})
    with web.fetcher() as f:
        assert read_article("https://x.example/f.pdf", f, Robots(f)).status == "not_html"


def test_subdomains_count_as_one_publisher() -> None:
    assert site_of("https://science.nasa.gov/a") == site_of("https://www.nasa.gov/b") == "nasa.gov"
    assert site_of("https://news.bbc.co.uk/x") == "bbc.co.uk"
    assert service.independent(["https://www.nasa.gov/a", "https://science.nasa.gov/b"]) == 1
    assert service.independent(["https://www.nasa.gov/a", "https://www.bbc.co.uk/b"]) == 2


# ---------------------------------------------------------------- claim rules


def _claim(status: str, *urls: str) -> AIClaim:
    return AIClaim(
        text="A claim.",
        kind="fact",
        status=status,  # type: ignore[arg-type]
        notes="",
        sources=[AISource(url=u, publisher="", published_at="", quote="") for u in urls],
    )


def test_claim_rules_are_enforced_in_code_not_trusted_from_the_ai() -> None:
    kept, dropped = service.clean_claims(
        [
            _claim("verified", "https://a.example/1", "https://b.example/2"),
            _claim("verified", "https://a.example/1", "https://a.example/2"),  # same publisher twice
            _claim("single_source", "https://a.example/1", "https://b.example/2"),  # upgraded: two publishers
            _claim("disputed", "https://a.example/1", "https://b.example/2"),
            _claim("verified"),  # no source: dropped
            _claim("verified", "javascript:alert(1)"),  # not a web address: no usable source, dropped
            _claim(
                "verified", "https://a.example/1", "https://a.example/1"
            ),  # a duplicate isn't a second source
        ]
    )
    assert [s.value for _, s, _ in kept] == [
        "verified",
        "single_source",
        "verified",
        "disputed",
        "single_source",
    ]
    assert dropped == 2
    assert "single-source" in kept[1][2]  # the downgrade is explained
    assert len(kept[4][0].sources) == 1


# ---------------------------------------------------------------- the research job


def _video(
    db: Session, login: Login, make_user: MakeUser, *, tiers: tuple[int, ...] = (1, 2, 3)
) -> tuple[TestClient, ContentItem, ResearchPack]:
    story = add_story(db, "NASA moon rover finds ice", tiers=tiers)
    c = login(make_user("ed@example.com", "editor"))
    assert c.post(f"/api/topics/{story.id}/generate").status_code == 201
    item = db.scalars(select(ContentItem)).one()
    pack = db.scalars(select(ResearchPack)).one()
    return c, item, pack


def _web_for(db: Session, item: ContentItem) -> FakeWeb:
    web = FakeWeb()
    rows = db.execute(
        select(RawItem.canonical_url).join(StoryItem, StoryItem.raw_item_id == RawItem.id)
        .where(StoryItem.story_id == item.story_id)
    ).all()  # fmt: skip
    for (u,) in rows:
        web.add(u, page("Rover finds ice"), headers=HTML)
    return web


def test_research_reads_sources_keeps_claims_with_sources_and_flags_them(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    llm.usage["ResearchOut"] = Usage(input_tokens=20_000, output_tokens=3_000, web_searches=4, web_fetches=2)
    c, item, pack = _video(db, login, make_user)
    with _web_for(db, item).fetcher() as f:
        assert service.run_pack(db, pack.id, f) == PackStatus.ready

    research = next(x for x in llm.calls if x.schema == "ResearchOut")
    assert research.model == "claude-opus-5-5" and set(research.tools) == {"web_search", "web_fetch"}
    assert "water ice" in research.user  # the article text went to the AI
    assert research.user.count("<article ") == 2  # tier 3 (popularity only) isn't a source

    detail = c.get(f"/api/videos/{item.id}").json()
    p = detail["pack"]
    assert detail["status"] == "research" and p["status"] == "ready" and p["number"] == 1
    assert [(cl["status"], cl["independent_sources"]) for cl in p["claims"]] == [
        ("verified", 2),
        ("single_source", 1),  # two NASA pages are one publisher
        ("disputed", 2),
    ]
    assert all(cl["sources"] for cl in p["claims"])  # every claim shows its sources
    assert p["counts"] == {"verified": 1, "single_source": 1, "disputed": 1, "removed": 0}
    assert "1 claim(s) without a source were left out." in p["open_questions"]
    assert [a["status"] for a in p["articles"]] == ["ok", "ok"]
    assert p["safety_status"] == "pass" and p["web_searches"] == 4

    # the cost of the run, with its searches, is in the ledger and on the video
    row = db.scalars(select(CostEntry).where(CostEntry.task == "research_pack")).one()
    assert row.web_searches == 4 and row.content_item_id == item.id and row.model == "claude-opus-5-5"
    assert Decimal(p["cost_inr"]) == row.cost_inr > 0
    assert Decimal(detail["cost_inr"]) >= row.cost_inr
    actions = set(db.scalars(select(AuditEvent.action)))
    assert {"research.requested", "research.ready"} <= actions


def test_prompt_links_are_read_and_blocked_or_paywalled_ones_are_listed(
    db: Session, login: Login, make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = login(make_user("ed@example.com", "editor"))
    monkeypatch.setattr(topic_routes, "RESOLVER", FakeWeb().resolver)  # no live DNS
    links = ["https://open.example/a", "https://closed.example/b"]
    topic = c.post(
        "/api/topic-prompts", json={"text": "How do bees see colour?", "source_urls": links}
    ).json()
    topic = topic["topic"]
    assert c.post(f"/api/topics/{topic['id']}/generate").status_code == 201
    pack = db.scalars(select(ResearchPack)).one()
    web = FakeWeb()
    web.add("https://open.example/a", page("Bees"), headers=HTML)
    web.add(
        "https://closed.example/robots.txt",
        b"User-agent: *\nDisallow: /",
        headers={"content-type": "text/plain"},
    )
    with web.fetcher() as f:
        assert service.run_pack(db, pack.id, f) == PackStatus.ready
    arts = db.scalars(select(PackArticle).order_by(PackArticle.created_at)).all()
    assert [(a.origin, a.status) for a in arts] == [("prompt_link", "ok"), ("prompt_link", "robots")]
    assert "https://closed.example/b" not in web.urls()


def test_a_safety_block_on_the_research_stops_the_video(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    c, item, pack = _video(db, login, make_user)
    none = dict.fromkeys(CategoryScores.model_fields, "none")
    llm.on(
        SafetyVerdict,
        lambda s, u: (
            SafetyVerdict(
                categories=CategoryScores(**{**none, "self_harm": "high"}),
                banned_topic="",
                reason="Describes self-harm methods.",
            )
            if "What is known" in u
            else SafetyVerdict(categories=CategoryScores(**none), banned_topic="", reason="Fine.")
        ),
    )
    with _web_for(db, item).fetcher() as f:
        assert service.run_pack(db, pack.id, f) == PackStatus.blocked
    p = c.get(f"/api/videos/{item.id}").json()["pack"]
    assert p["status"] == "blocked" and p["safety_status"] == "block" and "self-harm" in p["safety_reason"]
    assert c.post(f"/api/research-packs/{pack.id}/claims", json=_claim_body()).status_code == 409


def test_a_failed_ai_call_or_the_budget_cap_fails_the_pack_clearly(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    c, item, pack = _video(db, login, make_user)
    llm.on(ResearchOut, failing("overloaded"))
    with _web_for(db, item).fetcher() as f:
        assert service.run_pack(db, pack.id, f) == PackStatus.failed
    assert "overloaded" in (db.get(ResearchPack, pack.id) or pack).error  # type: ignore[operator]
    assert db.scalars(select(Claim)).all() == []

    # run again: a new pack, number 2; this time the cap is reached
    llm.on(ResearchOut, fake_research)
    assert c.post(f"/api/videos/{item.id}/research").status_code == 202
    db.execute(text("UPDATE team_settings SET monthly_cap_inr = 0"))
    db.commit()
    second = service.latest_pack(db, item.id)
    assert second is not None and second.number == 2
    with _web_for(db, item).fetcher() as f:
        assert service.run_pack(db, second.id, f) == PackStatus.failed
    db.refresh(second)
    assert "cap" in (second.error or "").lower()


def test_cancelling_stops_the_job_before_the_ai_call(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    c, item, pack = _video(db, login, make_user)
    assert c.post(f"/api/videos/{item.id}/research").status_code == 409  # already queued
    r = c.post(f"/api/research-packs/{pack.id}/cancel")
    assert r.status_code == 200 and r.json()["pack"]["status"] == "cancelled"
    with _web_for(db, item).fetcher() as f:
        assert service.run_pack(db, pack.id, f) == PackStatus.cancelled
    assert "ResearchOut" not in llm.tasks()
    assert c.post(f"/api/research-packs/{pack.id}/cancel").status_code == 409  # not running any more
    assert c.post(f"/api/videos/{item.id}/research").status_code == 202  # can start again


# ---------------------------------------------------------------- editing claims


def _claim_body(*urls: str, disputed: bool = False) -> dict[str, object]:
    return {
        "text": "The rover weighs 450 kg.",
        "kind": "number",
        "notes": "From the mission page.",
        "disputed": disputed,
        "sources": [{"url": u, "quote": "450 kg"} for u in (urls or ("https://www.nasa.gov/rover",))],
    }


def _ready(db: Session, login: Login, make_user: MakeUser) -> tuple[TestClient, ContentItem, ResearchPack]:
    c, item, pack = _video(db, login, make_user)
    with _web_for(db, item).fetcher() as f:
        service.run_pack(db, pack.id, f)
    return c, item, pack


def test_editors_add_edit_and_remove_claims_and_the_status_follows_the_sources(
    db: Session, login: Login, make_user: MakeUser
) -> None:
    c, _, pack = _ready(db, login, make_user)
    r = c.post(f"/api/research-packs/{pack.id}/claims", json=_claim_body())
    assert r.status_code == 201
    added = r.json()["pack"]["claims"][-1]
    assert added["status"] == "single_source" and added["position"] == 4 and added["added_by"]

    two = _claim_body("https://www.nasa.gov/rover", "https://www.esa.int/rover")
    r = c.put(f"/api/claims/{added['id']}", json=two)
    assert r.json()["pack"]["claims"][-1]["status"] == "verified"
    r = c.put(f"/api/claims/{added['id']}", json={**two, "disputed": True})
    assert r.json()["pack"]["claims"][-1]["status"] == "disputed"

    # a reviewer can remove a claim; it stays on record as removed
    rev = login(make_user("rev@example.com", "reviewer"))
    r = rev.delete(f"/api/claims/{added['id']}")
    assert r.status_code == 200 and r.json()["pack"]["claims"][-1]["status"] == "removed"
    assert r.json()["pack"]["counts"]["removed"] == 1
    actions = [e.action for e in db.scalars(select(AuditEvent).where(AuditEvent.subject_type == "claim"))]
    assert sorted(actions) == ["claim.added", "claim.edited", "claim.edited", "claim.removed"]


@pytest.mark.parametrize(
    "body",
    [
        {**_claim_body(), "sources": []},  # every claim needs a source
        _claim_body("ftp://files.example/x"),
        _claim_body("javascript:alert(1)"),
        {**_claim_body(), "text": ""},
        {**_claim_body(), "surprise": 1},
    ],
)
def test_claims_without_a_proper_source_are_refused(
    db: Session, login: Login, make_user: MakeUser, body: dict[str, object]
) -> None:
    c, _, pack = _ready(db, login, make_user)
    assert c.post(f"/api/research-packs/{pack.id}/claims", json=body).status_code == 422


def test_only_the_latest_finished_pack_can_be_edited(db: Session, login: Login, make_user: MakeUser) -> None:
    c, item, first = _ready(db, login, make_user)
    claim = db.scalars(select(Claim).where(Claim.pack_id == first.id)).first()
    assert claim is not None
    assert c.post(f"/api/videos/{item.id}/research").status_code == 202
    assert c.put(f"/api/claims/{claim.id}", json=_claim_body()).status_code == 409  # an older pack
    detail = c.get(f"/api/videos/{item.id}").json()
    assert [(p["number"], p["status"]) for p in detail["packs"]] == [(1, "ready"), (2, "queued")]
    assert c.get(f"/api/videos/{uuid.uuid4()}").status_code == 404
    assert c.delete(f"/api/claims/{uuid.uuid4()}").status_code == 404


def test_a_failed_safety_screen_means_review_not_pass(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser
) -> None:
    c, item, pack = _video(db, login, make_user)
    llm.on(SafetyVerdict, failing("safety model down"))
    with _web_for(db, item).fetcher() as f:
        assert service.run_pack(db, pack.id, f) == PackStatus.ready
    p = c.get(f"/api/videos/{item.id}").json()["pack"]
    assert p["safety_status"] == "review"


def test_an_unexpected_error_fails_the_pack_instead_of_leaving_it_running(
    db: Session, llm: FakeLLM, login: Login, make_user: MakeUser, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, item, pack = _video(db, login, make_user)

    def boom(*a: object, **k: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(service, "read_article", boom)
    with _web_for(db, item).fetcher() as f:
        assert service.run_pack(db, pack.id, f) == PackStatus.failed
    p = c.get(f"/api/videos/{item.id}").json()["pack"]
    assert p["status"] == "failed" and "worker log" in p["error"]
    assert c.post(f"/api/videos/{item.id}/research").status_code == 202  # can run again
