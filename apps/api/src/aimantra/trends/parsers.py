"""Turning a fetched body into items, per source kind. No network here."""

from __future__ import annotations

import calendar
import io
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote

import feedparser  # type: ignore[import-untyped]

from aimantra.trends.normalise import clean_text, clean_title, language_of, summary_text

WIKIPEDIA_TOP_N = 50
# pages that aren't articles, or are always near the top whatever is happening
WIKIPEDIA_SKIP_PREFIXES = (
    "Special:",
    "Wikipedia:",
    "File:",
    "Portal:",
    "Help:",
    "Template:",
    "Category:",
    "Talk:",
    "User:",
    "Draft:",
    "Module:",
    "MediaWiki:",
    "Deaths_in_",
    "List_of_",
)
WIKIPEDIA_SKIP = {"Main_Page", "-"}


class ParseError(Exception):
    """The body isn't what the source kind expects. The message is safe to show."""


@dataclass
class ParsedItem:
    url: str
    title: str
    summary: str = ""
    author: str = ""
    language: str | None = None
    published_at: datetime | None = None
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedFeed:
    items: list[ParsedItem]
    site_title: str = ""


def _struct_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(value), UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def parse_feed(body: bytes, *, site_names: list[str]) -> ParsedFeed:
    """RSS 0.9x/1.0/2.0 or Atom. Entries without a link or a title are skipped."""
    # a stream, never bytes or str: given a string that looks like a URL or a path, feedparser would
    # fetch it or read the file itself, around the SSRF guard
    d = feedparser.parse(io.BytesIO(body), sanitize_html=True, resolve_relative_uris=False)
    site = clean_text(str(d.feed.get("title", "")))
    names = [*site_names, site] if site else list(site_names)
    lang = language_of(str(d.feed.get("language", "")) or None)
    items = []
    for e in d.entries:
        link = str(e.get("link", "")).strip()
        title = clean_title(str(e.get("title", "")), names)
        if not link or not title:
            continue
        items.append(
            ParsedItem(
                url=link,
                title=title[:500],
                summary=summary_text(str(e.get("summary", ""))),
                author=clean_text(str(e.get("author", "")))[:300],
                language=language_of(str(e.get("language", "")) or None) or lang,
                published_at=_struct_time(e.get("published_parsed") or e.get("updated_parsed")),
            )
        )
    if not items and (d.get("bozo") or not d.get("version")):
        # an HTML page, a broken download or an unknown format; a valid feed may be empty
        raise ParseError("not a valid RSS or Atom feed")
    return ParsedFeed(items, site)


def _json(body: bytes) -> Any:
    try:
        return json.loads(body)
    except ValueError as e:
        raise ParseError("the response isn't valid JSON") from e


def parse_wikipedia_top(body: bytes, *, project: str, day: date) -> ParsedFeed:
    """Wikimedia REST "pageviews/top": the day's most-viewed articles, minus non-articles."""
    data = _json(body)
    try:
        articles = data["items"][0]["articles"]
    except (KeyError, IndexError, TypeError) as e:
        raise ParseError("unexpected Wikipedia response: no articles") from e
    lang = project.split(".", 1)[0]
    published = datetime(day.year, day.month, day.day, tzinfo=UTC)
    items = []
    for a in articles:
        name = str(a.get("article", ""))
        if not name or name in WIKIPEDIA_SKIP or name.startswith(WIKIPEDIA_SKIP_PREFIXES):
            continue
        items.append(
            ParsedItem(
                url=f"https://{project}.org/wiki/{quote(name, safe='')}",
                title=name.replace("_", " ")[:500],
                language=language_of(lang),
                published_at=published,
                metrics={
                    "views": int(a.get("views", 0)),
                    "rank": int(a.get("rank", 0)),
                    "day": day.isoformat(),
                },
            )
        )
        if len(items) >= WIKIPEDIA_TOP_N:
            break
    return ParsedFeed(items, "Wikipedia")


def parse_youtube_chart(body: bytes) -> ParsedFeed:
    """YouTube Data API v3 videos.list?chart=mostPopular."""
    data = _json(body)
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ParseError("unexpected YouTube response: no items")
    items = []
    for rank, v in enumerate(data["items"], start=1):
        vid, sn, st = v.get("id"), v.get("snippet") or {}, v.get("statistics") or {}
        title = clean_text(str(sn.get("title", "")))
        if not vid or not title:
            continue
        published = None
        if sn.get("publishedAt"):
            try:
                published = datetime.fromisoformat(str(sn["publishedAt"]).replace("Z", "+00:00"))
            except ValueError:
                published = None
        items.append(
            ParsedItem(
                url=f"https://www.youtube.com/watch?v={quote(str(vid), safe='')}",
                title=title[:500],
                summary=summary_text(str(sn.get("description", ""))),
                author=clean_text(str(sn.get("channelTitle", "")))[:300],
                language=language_of(sn.get("defaultAudioLanguage") or sn.get("defaultLanguage")),
                published_at=published,
                metrics={"views": int(st.get("viewCount", 0) or 0), "rank": rank},
            )
        )
    return ParsedFeed(items, "YouTube")
