"""Conservative story clustering (docs/03 §7 step 3).

Two headlines are the same story only when
- their trigram similarity (the measure Postgres pg_trgm uses) is at least MATCH_THRESHOLD, and
- they agree on every number, roman numeral and negation (so "Artemis III" never joins
  "Artemis IV", and "is confirmed" never joins "is not confirmed"), and
- no word was swapped: if each headline has a content word the other lacks ("coffee" vs "tea"),
  they stay apart however similar they look.

Borderline pairs (between BORDERLINE and MATCH_THRESHOLD) stay separate. F4 adds a Haiku "same
story?" check for them; until then, when unsure, keep stories apart."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

MATCH_THRESHOLD = 0.75
BORDERLINE = 0.5
WINDOW_HOURS = 72
RSQUO = "\u2019"  # typographic apostrophe, as in NASA\u2019s

_ROMAN = re.compile(r"^(?=[MDCLXVI]{2,}$)M*(C[MD]|D?C{0,3})(X[CL]|L?X{0,3})(I[XV]|V?I{0,3})$")
NEGATIONS = {"not", "no", "never", "without", "isnt", "arent", "wasnt", "werent", "wont", "cant", "dont"}
NEGATIONS |= {"doesnt", "didnt", "fails", "failed", "denies", "denied", "cancelled", "canceled", "false"}


def normalise(title: str) -> str:
    t = unicodedata.normalize("NFKD", title.replace(RSQUO, "'")).encode("ascii", "ignore").decode()
    t = re.sub(r"'s\b", "", t.lower()).replace("'", "")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


@lru_cache(maxsize=4096)
def trigrams(title: str) -> frozenset[str]:
    """pg_trgm-style trigrams: each word padded with two spaces in front and one behind."""
    grams: set[str] = set()
    for word in normalise(title).split():
        w = f"  {word} "
        grams.update(w[i : i + 3] for i in range(len(w) - 2))
    return frozenset(grams)


def similarity(a: str, b: str) -> float:
    ta, tb = trigrams(a), trigrams(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


@lru_cache(maxsize=4096)
def key_tokens(title: str) -> frozenset[str]:
    """Numbers, roman numerals and negations: words two headlines must share to be one story."""
    raw = re.findall(rf"[A-Za-z0-9{RSQUO}']+", unicodedata.normalize("NFKC", title))
    out: set[str] = set()
    for tok in raw:
        plain = tok.replace(RSQUO, "").replace("'", "")
        if any(c.isdigit() for c in plain):
            out.add(plain.lower())
        elif _ROMAN.match(plain):
            out.add(plain)
        elif plain.lower() in NEGATIONS:
            out.add("¬")
    return frozenset(out)


STOPWORDS = frozenset(
    "a an the of in on at to for from by with and or as is are was were be been its it this that these"
    " those new how why what who when where after before over into about than via says say said".split()
)


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


@lru_cache(maxsize=4096)
def content_words(title: str) -> frozenset[str]:
    return frozenset(_stem(w) for w in normalise(title).split() if w not in STOPWORDS)


def swapped_words(a: str, b: str) -> bool:
    wa, wb = content_words(a), content_words(b)
    return bool(wa - wb) and bool(wb - wa)


def same_story(a: str, b: str) -> bool:
    return key_tokens(a) == key_tokens(b) and similarity(a, b) >= MATCH_THRESHOLD and not swapped_words(a, b)


def borderline(a: str, b: str) -> bool:
    """Similar enough that a person might call them one story, but not matched by the rules above:
    F4's "same story?" AI check decides these."""
    return similarity(a, b) >= BORDERLINE and not same_story(a, b)


def best_match(title: str, candidates: dict[object, list[str]]) -> object | None:
    """The candidate (story key → its item titles) this headline belongs to, or None for a new story."""
    best, best_score = None, 0.0
    for key, titles in candidates.items():
        for other in titles:
            if not same_story(title, other):
                continue
            score = similarity(title, other)
            if score > best_score:
                best, best_score = key, score
    return best
