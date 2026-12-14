"""A fake internet for fetch tests: canned responses by URL and a fake DNS. No real network is used."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

import httpx

from aimantra.trends.fetch import SafeFetcher

FIXTURES = Path(__file__).parent / "fixtures" / "trends"
PUBLIC_IP = "93.184.216.34"

Responder = Callable[[httpx.Request], httpx.Response]


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


@dataclass
class FakeWeb:
    routes: dict[str, Responder | httpx.Response] = field(default_factory=dict)
    dns: dict[str, list[str]] = field(default_factory=dict)  # host → addresses; others get PUBLIC_IP
    requests: list[httpx.Request] = field(default_factory=list)
    sleeps: list[float] = field(default_factory=list)

    def add(
        self, url: str, body: bytes = b"", status: int = 200, headers: dict[str, str] | None = None
    ) -> None:
        self.routes[url] = httpx.Response(status, content=body, headers=headers or {})

    def redirect(self, url: str, to: str, status: int = 301) -> None:
        self.routes[url] = httpx.Response(status, headers={"location": to})

    def on(self, url: str, responder: Responder) -> None:
        self.routes[url] = responder

    def resolver(self, host: str) -> list[str]:
        return self.dns.get(host, [PUBLIC_IP])

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        route = self.routes.get(str(request.url))
        if route is None:
            # unknown pages: HEAD finds them (no redirect), GET doesn't
            return httpx.Response(200 if request.method == "HEAD" else 404)
        if callable(route):
            return route(request)
        return httpx.Response(route.status_code, content=route.content, headers=route.headers)

    def fetcher(self, **kwargs: object) -> SafeFetcher:
        return SafeFetcher(
            transport=httpx.MockTransport(self._handle),
            resolver=self.resolver,
            sleep=self.sleeps.append,
            **kwargs,  # type: ignore[arg-type]
        )

    def urls(self, method: str | None = None) -> list[str]:
        return [str(r.url) for r in self.requests if method is None or r.method == method]


def rss(
    items: list[tuple[str, str]], *, title: str = "Example Outlet", when: datetime | None = None
) -> bytes:
    """A small RSS 2.0 feed of (headline, link) pairs."""
    date = f"<pubDate>{format_datetime(when)}</pubDate>" if when else ""
    entries = "".join(
        f"<item><title>{escape(t)}</title><link>{escape(link)}</link>{date}</item>" for t, link in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>{escape(title)}</title><language>en-us</language>{entries}</channel></rss>"
    ).encode()
