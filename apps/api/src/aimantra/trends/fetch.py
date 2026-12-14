"""The one HTTP client for outbound fetches of feeds, APIs and links (docs/03 §7 step 1, §14).

- SSRF guard: http and https only, standard ports only, and every address the host resolves to must
  be public. Checked again on every redirect hop.
- Redirects followed by hand, at most 3.
- 10 s connect and 30 s read timeout; responses over 5 MB are refused while streaming.
- At most 3 retries with backoff, for timeouts, connection errors, 429 and 5xx.

Error messages are written here, never copied from httpx, so a URL with a key in it is never logged or
stored."""

from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from aimantra import __version__

MAX_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 3
MAX_RETRIES = 3
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# plain and honest; some publishers' firewalls refuse "Mozilla/5.0 (compatible; …)" bot strings
USER_AGENT = f"AIMantra/{__version__} (feed reader)"
REDIRECTS = {301, 302, 303, 307, 308}
RETRY_STATUS = {429, 500, 502, 503, 504}

Resolver = Callable[[str], list[str]]


class FetchError(Exception):
    """A fetch failed. The message is safe to show and store (no query strings, no keys)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class BlockedAddress(FetchError):
    """The URL points at a private, internal or otherwise disallowed address."""


@dataclass(frozen=True)
class Fetched:
    url: str  # after redirects
    status: int
    content: bytes
    content_type: str


def system_resolver(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise FetchError(f"can't find the server {host}") from e
    return sorted({str(info[4][0]) for info in infos})


def where(url: str) -> str:
    """scheme://host/path, without the query string, for messages."""
    p = urlsplit(url)
    return f"{p.scheme}://{p.hostname or ''}{p.path}"


def _public(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def check_url(url: str, resolver: Resolver = system_resolver) -> None:
    """Raise BlockedAddress unless the URL is http(s) on a standard port at a public address."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https"):
        raise BlockedAddress(f"only http and https links are allowed, not {p.scheme or 'none'}")
    host = p.hostname
    if not host:
        raise BlockedAddress("the link has no host")
    try:
        port = p.port
    except ValueError as e:
        raise BlockedAddress("the link has an invalid port") from e
    if port not in (None, 80, 443):
        raise BlockedAddress(f"port {port} isn't allowed; only 80 and 443")
    if p.username or p.password:
        raise BlockedAddress("links with a user name or password aren't allowed")
    try:
        addrs = [str(ipaddress.ip_address(host))]
    except ValueError:
        if host.lower() in ("localhost",) or host.lower().endswith((".localhost", ".local", ".internal")):
            raise BlockedAddress(f"{host} is an internal address") from None
        addrs = resolver(host)
    if not addrs:
        raise FetchError(f"can't find the server {host}")
    for a in addrs:
        if not _public(a):
            raise BlockedAddress(f"{host} points to a private or internal address")


class SafeFetcher:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        resolver: Resolver = system_resolver,
        max_bytes: int = MAX_BYTES,
        retries: int = MAX_RETRIES,
        backoff: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.resolver = resolver
        self.max_bytes = max_bytes
        self.retries = retries
        self.backoff = backoff
        self.sleep = sleep
        self.client = httpx.Client(
            transport=transport,
            timeout=TIMEOUT,
            follow_redirects=False,
            headers={"user-agent": USER_AGENT},
            trust_env=False,  # no proxies from the environment
        )

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> SafeFetcher:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def get(self, url: str, *, accept: str = "*/*") -> Fetched:
        """GET with retries. Raises FetchError on failure, including any status other than 2xx."""
        attempt = 0
        while True:
            try:
                return self._get_once(url, accept)
            except _Retryable as e:
                if attempt >= self.retries:
                    raise FetchError(str(e), e.status) from None
                self.sleep(self.backoff * 2**attempt)
                attempt += 1

    def resolve(self, url: str) -> str:
        """Where a link ends up after redirects (at most 3). Falls back to the link itself on failure."""
        try:
            return self._follow(url, method="HEAD", accept="*/*").url
        except FetchError:
            return url

    # ---------------------------------------------------------------- internals

    def _get_once(self, url: str, accept: str) -> Fetched:
        return self._follow(url, method="GET", accept=accept)

    def _follow(self, url: str, *, method: str, accept: str) -> Fetched:
        current = url
        for _hop in range(MAX_REDIRECTS + 1):
            check_url(current, self.resolver)
            fetched = self._request(method, current, accept)
            if fetched.status in REDIRECTS:
                location = fetched.content.decode("utf-8", "replace")
                if not location:
                    raise FetchError(f"{where(current)} redirected without a location")
                current = urljoin(current, location)
                continue
            if method == "HEAD" and fetched.status in (403, 405, 501):
                return Fetched(current, fetched.status, b"", "")  # HEAD not supported: keep this URL
            if fetched.status in RETRY_STATUS:
                raise _Retryable(f"{where(current)} answered {fetched.status}", fetched.status)
            if not 200 <= fetched.status < 300:
                raise FetchError(f"{where(current)} answered {fetched.status}", fetched.status)
            return fetched
        raise FetchError(f"{where(url)} redirected more than {MAX_REDIRECTS} times")

    def _request(self, method: str, url: str, accept: str) -> Fetched:
        try:
            with self.client.stream(method, url, headers={"accept": accept}) as r:
                if r.status_code in REDIRECTS:
                    loc = r.headers.get("location", "")
                    return Fetched(url, r.status_code, loc.encode(), "")
                declared = r.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > self.max_bytes:
                    raise FetchError(f"{where(url)} is larger than {self.max_bytes // (1024 * 1024)} MB")
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > self.max_bytes:
                        raise FetchError(f"{where(url)} is larger than {self.max_bytes // (1024 * 1024)} MB")
                return Fetched(url, r.status_code, bytes(body), r.headers.get("content-type", ""))
        except httpx.TimeoutException:
            raise _Retryable(f"{where(url)} timed out") from None
        except httpx.TransportError:
            raise _Retryable(f"couldn't connect to {where(url)}") from None


class _Retryable(FetchError):
    pass
