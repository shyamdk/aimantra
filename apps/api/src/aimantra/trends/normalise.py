"""Normalising fetched items (docs/03 §7 step 2): canonical URLs, clean titles, language."""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Sequence
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "fbclid",
    "gclid",
    "dclid",
    "yclid",
    "msclkid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
    "ref_url",
    "cmpid",
    "cmp",
    "ito",
    "spm",
    "_ga",
    "_gl",
    "guccounter",
    "rss",
    "src",
    "feature",
    "si",
}
TRACKING_PREFIXES = ("utm_", "at_", "ns_", "pk_", "mtm_", "hsa_", "trk_")
YOUTUBE_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com"}


def _is_tracking(key: str) -> bool:
    k = key.lower()
    return k in TRACKING_PARAMS or k.startswith(TRACKING_PREFIXES)


def canonical_url(url: str) -> str:
    """https, lower-case host without www, no default port, no fragment, no tracking parameters,
    remaining parameters sorted, no trailing slash (except the root). youtu.be links become
    youtube.com/watch?v=…"""
    p = urlsplit(url.strip())
    host = (p.hostname or "").lower().rstrip(".")
    host = host.removeprefix("www.")
    port = p.port if p.port not in (None, 80, 443) else None
    netloc = f"{host}:{port}" if port else host
    path = quote(unquote(p.path or "/"), safe="/:@!$&'()*+,;=-._~%")
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if not _is_tracking(k)]
    if host == "youtu.be" and path.strip("/"):
        netloc, query, path = "youtube.com", [("v", path.strip("/"))], "/watch"
    elif host in YOUTUBE_HOSTS:
        netloc = "youtube.com"
        if path == "/watch":
            query = [(k, v) for k, v in query if k == "v"]
    if len(path) > 1:
        path = path.rstrip("/")
    return urlunsplit(("https", netloc, path, urlencode(sorted(query)), ""))


_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_BEFORE_PUNCT = re.compile(r" ([.,;:!?)])")  # left by a removed tag, e.g. "<b>Webb</b>."
_SUFFIX_SEPARATORS = (" | ", " \u2014 ", " \u2013 ", " - ", " :: ")


def clean_text(text: str) -> str:
    """Strip HTML tags and entities, normalise Unicode and collapse white space."""
    text = html.unescape(_TAGS.sub(" ", html.unescape(text or "")))
    text = unicodedata.normalize("NFKC", text)
    return _BEFORE_PUNCT.sub(r"\1", _SPACE.sub(" ", text)).strip()


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def clean_title(title: str, site_names: Sequence[str] = ()) -> str:
    """Clean a headline and drop a trailing site name, e.g. "… | The Hindu" or "… - Space.com".
    A suffix after " | " is always dropped when it is short; after a dash only when it names the site."""
    t = clean_text(title)
    sites = [_squash(s) for s in site_names if _squash(s)]
    for sep in _SUFFIX_SEPARATORS:
        if sep not in t:
            continue
        head, tail = t.rsplit(sep, 1)
        if not head.strip():
            continue
        short = len(tail.split()) <= 4
        names_site = any(_squash(tail) and (_squash(tail) in s or s in _squash(tail)) for s in sites)
        if (sep == " | " and short) or (short and names_site):
            t = head.strip()
    return t


def language_of(declared: str | None) -> str | None:
    """'en-US' → 'en'. Only what the source declares; None when it doesn't say."""
    if not declared:
        return None
    code = declared.strip().lower().replace("_", "-").split("-", 1)[0]
    return code if code.isalpha() and 2 <= len(code) <= 3 else None


def summary_text(text: str, limit: int = 1000) -> str:
    t = clean_text(text)
    return t if len(t) <= limit else t[: limit - 1].rsplit(" ", 1)[0] + "…"
