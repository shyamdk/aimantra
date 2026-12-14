"""F3 building blocks without the database: the safe fetcher (SSRF guard, limits, retries),
normalising, clustering and the parsers. Recorded fixtures only; no network."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from aimantra.trends import cluster
from aimantra.trends.fetch import BlockedAddress, FetchError, check_url
from aimantra.trends.normalise import canonical_url, clean_title, language_of
from aimantra.trends.parsers import ParseError, parse_feed, parse_wikipedia_top, parse_youtube_chart
from fake_web import FakeWeb, fixture

# ---------------------------------------------------------------- SSRF guard


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/feed",
        "http://10.0.0.5/feed",
        "http://172.16.3.4/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",  # cloud metadata
        "http://100.64.0.1/",  # carrier-grade NAT
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[fd00::1]/",
        "http://[::ffff:127.0.0.1]/",  # IPv4 loopback hidden in IPv6
        "http://localhost/feed",
        "http://studio.internal/",
        "ftp://example.com/feed",
        "file:///etc/passwd",
        "http://example.com:8080/feed",
        "http://user:pw@example.com/",
    ],
)
def test_guard_blocks_private_and_odd_addresses(url: str) -> None:
    with pytest.raises(BlockedAddress):
        check_url(url, FakeWeb().resolver)


def test_guard_blocks_a_name_that_resolves_to_a_private_address() -> None:
    web = FakeWeb(dns={"sneaky.example": ["93.184.216.34", "10.1.2.3"]})
    with pytest.raises(BlockedAddress, match="private or internal"):
        check_url("https://sneaky.example/feed", web.resolver)


def test_guard_allows_public_https() -> None:
    check_url("https://www.nasa.gov/news-release/feed/", FakeWeb().resolver)
    check_url("http://93.184.216.34:80/", FakeWeb().resolver)


def test_redirect_to_a_private_address_is_blocked_before_it_is_requested() -> None:
    web = FakeWeb()
    web.redirect("https://feeds.example/rss", "http://169.254.169.254/latest/meta-data/")
    with web.fetcher() as f, pytest.raises(BlockedAddress):
        f.get("https://feeds.example/rss")
    assert web.urls() == ["https://feeds.example/rss"]


def test_redirects_are_followed_at_most_three_times() -> None:
    web = FakeWeb()
    for i in range(3):
        web.redirect(f"https://a.example/{i}", f"https://a.example/{i + 1}")
    web.add("https://a.example/3", b"ok")
    with web.fetcher() as f:
        got = f.get("https://a.example/0")
    assert (got.url, got.content) == ("https://a.example/3", b"ok")
    web.redirect("https://a.example/3", "https://a.example/4")
    with web.fetcher() as f, pytest.raises(FetchError, match="more than 3"):
        f.get("https://a.example/0")


def test_responses_over_the_size_limit_are_refused() -> None:
    web = FakeWeb()
    web.on(
        "https://big.example/stream", lambda r: httpx.Response(200, content=iter([b"x" * 600, b"x" * 600]))
    )
    web.add("https://big.example/declared", b"x" * 10, headers={"content-length": "5000"})
    with web.fetcher(max_bytes=1000) as f:
        for url in ("https://big.example/stream", "https://big.example/declared"):
            with pytest.raises(FetchError, match="larger than"):
                f.get(url)


def test_retries_with_backoff_then_succeeds() -> None:
    web = FakeWeb()
    answers = iter([503, 429, 200])
    web.on("https://flaky.example/", lambda r: httpx.Response(next(answers), content=b"fine"))
    with web.fetcher() as f:
        assert f.get("https://flaky.example/").content == b"fine"
    assert web.sleeps == [1.0, 2.0]


def test_gives_up_after_three_retries_on_timeouts() -> None:
    web = FakeWeb()

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    web.on("https://slow.example/feed", slow)
    with web.fetcher() as f, pytest.raises(FetchError, match="timed out"):
        f.get("https://slow.example/feed")
    assert len(web.requests) == 4 and web.sleeps == [1.0, 2.0, 4.0]


def test_errors_never_include_the_query_string() -> None:
    web = FakeWeb()
    web.add("https://api.example/v?key=SECRET123", b"", status=403)
    with web.fetcher() as f, pytest.raises(FetchError) as e:
        f.get("https://api.example/v?key=SECRET123")
    assert "SECRET123" not in str(e.value) and e.value.status == 403


def test_resolve_follows_redirects_and_falls_back_to_the_link() -> None:
    web = FakeWeb()
    web.redirect("https://feeds.example/~r/1", "https://www.example.com/story?utm_source=rss")
    web.redirect("https://feeds.example/~r/2", "http://10.0.0.1/")
    with web.fetcher() as f:
        assert f.resolve("https://feeds.example/~r/1") == "https://www.example.com/story?utm_source=rss"
        assert f.resolve("https://feeds.example/~r/2") == "https://feeds.example/~r/2"


# ---------------------------------------------------------------- normalising


@pytest.mark.parametrize(
    "variant",
    [
        "https://example.com/space/webb-finds-water",
        "http://www.example.com/space/webb-finds-water/",
        "https://EXAMPLE.com:443/space/webb-finds-water?utm_source=rss&utm_medium=feed",
        "https://example.com/space/webb-finds-water#comments",
        "https://www.example.com/space/webb-finds-water?fbclid=abc&gclid=1",
    ],
)
def test_url_variants_have_one_canonical_form(variant: str) -> None:
    assert canonical_url(variant) == "https://example.com/space/webb-finds-water"


def test_canonical_url_keeps_meaningful_parameters_sorted() -> None:
    assert (
        canonical_url("https://x.example/a?page=2&id=7&utm_campaign=z") == "https://x.example/a?id=7&page=2"
    )
    assert canonical_url("https://youtu.be/abc123") == "https://youtube.com/watch?v=abc123"
    assert canonical_url("https://m.youtube.com/watch?v=abc123&feature=share&t=10") == (
        "https://youtube.com/watch?v=abc123"
    )


@pytest.mark.parametrize(
    ("raw", "sites", "clean"),
    [
        ("Webb spots water | The Hindu", [], "Webb spots water"),
        ("Webb spots water - Space.com", ["Space.com"], "Webb spots water"),
        ("Webb spots water &amp; ice <b>again</b>", [], "Webb spots water & ice again"),
        ("Webb spots water - again", ["Space.com"], "Webb spots water - again"),  # not the site: kept
        ("  Webb\n spots   water ", [], "Webb spots water"),
    ],
)
def test_clean_title(raw: str, sites: list[str], clean: str) -> None:
    assert clean_title(raw, sites) == clean


def test_language_code() -> None:
    assert [language_of(x) for x in ("en-US", "EN_gb", "hi", "", None, "x1")] == [
        "en",
        "en",
        "hi",
        None,
        None,
        None,
    ]


# ---------------------------------------------------------------- clustering

SAME = [
    (
        "NASA\u2019s Perseverance rover finds signs of ancient lake on Mars",
        "NASA's Perseverance Rover Finds Signs of Ancient Lake on Mars",
    ),
    (
        "NASA's Perseverance rover finds signs of ancient lake on Mars",
        "Perseverance rover finds signs of an ancient lake on Mars",
    ),
    (
        "James Webb telescope spots the most distant galaxy ever seen",
        "James Webb Space Telescope spots most distant galaxy ever seen",
    ),
    (
        "Boston Dynamics unveils new electric Atlas robot",
        "Boston Dynamics unveils all-new electric Atlas humanoid robot",
    ),
]
DIFFERENT = [
    ("NASA delays Artemis III moon landing", "NASA delays Artemis IV moon landing"),
    ("SpaceX Starship flight 7 explodes after launch", "SpaceX Starship flight 8 explodes after launch"),
    (
        "Fusion breakthrough confirmed by independent lab",
        "Fusion breakthrough not confirmed by independent lab",
    ),
    ("New study links coffee to longer life", "New study links tea to longer life"),
    ("New study links coffee to longer life", "New study links coffee to shorter life"),
    ("Webb finds water on exoplanet K2-18b", "Webb finds carbon dioxide on exoplanet K2-18b"),
    ("ISRO launches Chandrayaan-4 mission", "ISRO launches Gaganyaan test mission"),
    ("Mars rover finds organic molecules", "Mars rover finds organic molecules in ancient rock"),
]


@pytest.mark.parametrize(("a", "b"), SAME)
def test_headline_variants_are_one_story(a: str, b: str) -> None:
    assert cluster.same_story(a, b) and cluster.same_story(b, a)


@pytest.mark.parametrize(("a", "b"), DIFFERENT)
def test_similar_but_different_stories_stay_apart(a: str, b: str) -> None:
    assert not cluster.same_story(a, b) and not cluster.same_story(b, a)


def test_best_match_picks_the_closest_story() -> None:
    candidates: dict[object, list[str]] = {
        "artemis-3": ["NASA delays Artemis III moon landing"],
        "webb": ["James Webb telescope spots the most distant galaxy ever seen"],
    }
    assert (
        cluster.best_match("James Webb Space Telescope spots most distant galaxy ever seen", candidates)
        == "webb"
    )
    assert cluster.best_match("NASA delays Artemis IV moon landing", candidates) is None


# ---------------------------------------------------------------- parsers (recorded fixtures)


def test_rss_fixture_parses() -> None:
    feed = parse_feed(fixture("nasa.rss.xml"), site_names=["NASA news releases"])
    assert feed.site_title == "NASA" and len(feed.items) == 3
    item = feed.items[2]
    assert item.title == "Kazakhstan Joins Artemis Accords as NASA Reaches Record Signing Year"
    assert item.url.startswith("https://www.nasa.gov/news-release/")
    assert item.author == "Elizabeth Shaw" and item.language == "en"
    assert item.published_at is not None and item.published_at.isoformat() == "2026-12-13T16:59:26+00:00"


def test_atom_fixture_parses() -> None:
    feed = parse_feed(fixture("conversation.atom.xml"), site_names=["The Conversation"])
    assert len(feed.items) == 3
    assert all(i.url.startswith("https://theconversation.com/") and i.published_at for i in feed.items)


def test_a_truncated_feed_keeps_the_entries_it_has() -> None:
    feed = parse_feed(fixture("truncated.rss.xml"), site_names=[])
    assert [i.title for i in feed.items] == [
        "Arrival: BepiColombo becomes first two-spacecraft mission at Mercury"
    ]


@pytest.mark.parametrize(
    "body",
    [
        fixture("not_a_feed.html"),
        b'<?xml version="1.0"?><rss version="2.0"><channel><title>Broken</title><item><title>Half an it',
        b"",
        b"\x00\xff\xfe garbage",
    ],
)
def test_things_that_are_not_feeds_are_errors(body: bytes) -> None:
    with pytest.raises(ParseError, match="not a valid RSS or Atom feed"):
        parse_feed(body, site_names=[])


def test_a_valid_empty_feed_is_fine() -> None:
    assert (
        parse_feed(b'<rss version="2.0"><channel><title>Quiet</title></channel></rss>', site_names=[]).items
        == []
    )


def test_parse_feed_never_fetches_a_url_or_reads_a_file() -> None:
    """feedparser fetches strings that look like URLs or paths; we only ever hand it a stream."""
    for body in (b"http://169.254.169.254/latest/meta-data/", b"/etc/passwd"):
        with pytest.raises(ParseError):
            parse_feed(body, site_names=[])


def test_wikipedia_fixture_drops_non_articles() -> None:
    feed = parse_wikipedia_top(fixture("wikipedia_top.json"), project="en.wikipedia", day=date(2026, 12, 13))
    titles = [i.title for i in feed.items]
    assert len(titles) == 50
    assert not any(t.startswith(("Main Page", "Special:", "Wikipedia:", "Deaths in")) for t in titles)
    first = feed.items[0]
    assert first.url == "https://en.wikipedia.org/wiki/Lee_Majors"
    assert first.metrics == {"views": 735726, "rank": 2, "day": "2026-12-13"} and first.language == "en"


def test_youtube_fixture_parses() -> None:
    feed = parse_youtube_chart(fixture("youtube_chart.json"))
    assert [(i.url, i.metrics["rank"]) for i in feed.items] == [
        ("https://www.youtube.com/watch?v=abc123XYZ_0", 1),
        ("https://www.youtube.com/watch?v=def456XYZ_1", 2),
    ]
    assert feed.items[0].language == "en" and feed.items[0].summary == "A look at Webb."


@pytest.mark.parametrize("body", [b"not json", b"{}", b'{"items": []}'])
def test_bad_api_responses_are_errors(body: bytes) -> None:
    with pytest.raises(ParseError):
        parse_wikipedia_top(body, project="en.wikipedia", day=date(2026, 12, 13))
    if body != b'{"items": []}':
        with pytest.raises(ParseError):
            parse_youtube_chart(body)
