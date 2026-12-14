"""Read a source article as plain text (docs/03 §8): through the SSRF-guarded fetcher, only where the
site's robots.txt allows our user agent, and never round a paywall or a login. No cookies are ever
sent; a page that shows only a teaser is recorded as such, not worked around."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from courlan import extract_domain

from aimantra.trends.fetch import FetchError, SafeFetcher

with warnings.catch_warnings():  # trafilatura's urllib3 import warns about optional SOCKS support
    warnings.simplefilter("ignore")
    import trafilatura

ROBOTS_AGENT = "AIMantra"
MIN_CHARS = 600  # less than this after extraction: a teaser, a paywall or a login wall
MAX_CHARS = 12_000  # per article sent to research
PAYWALL_HINTS = ("subscribe to continue", "subscribe to read", "sign in to continue", "log in to continue",
                 "this content is for subscribers", "already a subscriber")  # fmt: skip


@dataclass
class Article:
    url: str
    final_url: str = ""
    publisher: str = ""
    title: str = ""
    published_at: date | None = None
    status: str = "ok"  # ok / robots / paywall / too_short / not_html / failed
    note: str = ""
    text: str = ""


def publisher_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return host.removeprefix("www.")


def site_of(url: str) -> str:
    """The registered domain, so science.nasa.gov and www.nasa.gov count as one publisher and
    news.bbc.co.uk as bbc.co.uk. Uses the bundled public-suffix list; never the network."""
    return (extract_domain(url, fast=True) or publisher_of(url)).lower()


class Robots:
    """robots.txt per site, fetched once per run. A missing file (4xx) allows everything; a server
    error or an unreachable file disallows, as the robots standard says."""

    def __init__(self, fetcher: SafeFetcher):
        self.fetcher = fetcher
        self.cache: dict[str, RobotFileParser | None] = {}

    def allowed(self, url: str) -> bool:
        p = urlsplit(url)
        site = f"{p.scheme}://{p.netloc}"
        if site not in self.cache:
            self.cache[site] = self._load(site)
        rules = self.cache[site]
        return True if rules is None else rules.can_fetch(ROBOTS_AGENT, url)

    def _load(self, site: str) -> RobotFileParser | None:
        rp = RobotFileParser()
        try:
            got = self.fetcher.get(f"{site}/robots.txt", accept="text/plain")
        except FetchError as e:
            if e.status is not None and 400 <= e.status < 500:
                return None  # no robots.txt: allowed
            rp.parse(["User-agent: *", "Disallow: /"])
            return rp
        rp.parse(got.content.decode("utf-8", "replace").splitlines())
        return rp


def read_article(url: str, fetcher: SafeFetcher, robots: Robots) -> Article:
    art = Article(url=url, publisher=publisher_of(url))
    if not robots.allowed(url):
        art.status, art.note = "robots", "the site's robots.txt doesn't allow automated reading"
        return art
    try:
        got = fetcher.get(url, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.5")
    except FetchError as e:
        art.status, art.note = "failed", str(e)[:300]
        return art
    art.final_url = got.url
    art.publisher = publisher_of(got.url)
    if got.url != url and not robots.allowed(got.url):
        art.status, art.note = "robots", "the site's robots.txt doesn't allow automated reading"
        return art
    if "html" not in got.content_type.lower():
        art.status, art.note = "not_html", f"not a web page ({got.content_type or 'unknown type'})"
        return art
    return extract(art, got.content.decode("utf-8", "replace"))


def extract(art: Article, html: str) -> Article:
    """Main text, title, site name and date from a page we already have. Never fetches anything."""
    doc = trafilatura.bare_extraction(
        html, url=art.final_url or art.url, with_metadata=True, include_comments=False, favor_precision=True
    )
    text = (getattr(doc, "text", None) or "").strip() if doc else ""
    if doc:
        art.title = (getattr(doc, "title", None) or "")[:300]
        art.publisher = (getattr(doc, "sitename", None) or art.publisher)[:120]
        raw_date = getattr(doc, "date", None)
        if raw_date:
            try:
                art.published_at = date.fromisoformat(str(raw_date)[:10])
            except ValueError:
                art.published_at = None
    low = text.lower()
    if len(text) < MIN_CHARS:
        teaser = any(h in low or h in html.lower() for h in PAYWALL_HINTS)
        art.status = "paywall" if teaser else "too_short"
        art.note = "only a teaser is readable without a subscription" if teaser else "too little text to use"
        art.text = text
        return art
    art.text = text[:MAX_CHARS]
    return art
