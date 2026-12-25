"""Small text helpers shared across the pipeline."""
from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def fold(text: str | None) -> str:
    """Lowercase ASCII: "Stèle à la mémoire" -> "stele a la memoire", "Kraków" -> "krakow"."""
    return unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<\s*br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"</\s*(p|div|li|h\d)\s*>", " ", text, flags=re.I)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return collapse_ws(text)


# Dec 25, render 1269: the Fort Worth Report's "A Tarrant lawmaker's bill aims to target spinal birth defect through food
# legislation" lost its dek ("State Rep. Salman Bhojani's proposal ahead of next year's legislative session would require the
# fortification of masa with folic acid.") as a description about something else, and its caption was then the article's opening
# anecdote, which the caption check stopped: the stems the checks compare are cut by inflection only, so "legislation" and
# "legislative" were two words. A word's derived forms (-ation, -ative, -ator, -ature, -ion, -ive, -or, -ure) share one root
# when six letters or more are left; the stem may already have lost its final "e" ("legislativ", "structur")
_DERIVED_RE = re.compile(r"(?:ation|ativ|ator|atur|ion|iv|or|ur)e?$")


def derived_root(stem: str) -> str:
    """One root for a word's derived forms, taken from its inflection stem: 'legislation', 'legislativ(e)', 'legislator' and
    'legislatur(e)' -> 'legisl'; 'investigation', 'investigator' -> 'investig'; 'governor' -> 'govern'; 'structur(e)' ->
    'struct'. With fewer than six letters left the stem stays whole ('election', 'education', 'station', 'question')."""
    w = (stem or "").lower()
    m = _DERIVED_RE.search(w)
    return w[: m.start()] if m and m.start() >= 6 else w


def collapse_ws(text: str) -> str:
    return _WS_RE.sub(" ", text or "").strip()


def truncate(text: str, limit: int, ellipsis: str = "…") -> str:
    text = collapse_ws(text)
    if len(text) <= limit:
        return text
    cut = text[: max(0, limit - len(ellipsis))]
    # don't cut in the middle of a word if we can avoid it
    if " " in cut[-20:]:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:-") + ellipsis


def slugify(text: str, limit: int = 48) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").lower()).strip("-")
    return (text[:limit] or "post").strip("-")


def stable_id(*parts: str) -> str:
    h = hashlib.sha1("|".join(p or "" for p in parts).encode("utf-8")).hexdigest()
    return h[:16]


def to_local(dt: datetime | None, tz: ZoneInfo) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz)


def fmt_time(dt: datetime | None, tz: ZoneInfo) -> str:
    """'6:45 PM'"""
    local = to_local(dt, tz)
    if not local:
        return ""
    return local.strftime("%I:%M %p").lstrip("0")


def fmt_day(dt: datetime | None, tz: ZoneInfo) -> str:
    """'Sat, Nov 22'"""
    local = to_local(dt, tz)
    if not local:
        return ""
    return local.strftime("%a, %b %d").replace(" 0", " ")


def relative_day(dt: datetime, now: datetime, tz: ZoneInfo) -> str:
    """'Tonight' / 'Tomorrow' / 'This Saturday' / 'Nov 22' for event captions."""
    d = to_local(dt, tz).date()
    today = to_local(now, tz).date()
    delta = (d - today).days
    if delta <= 0:
        return "Tonight" if to_local(dt, tz).hour >= 16 else "Today"
    if delta == 1:
        return "Tomorrow"
    if delta < 7:
        return "This " + to_local(dt, tz).strftime("%A")
    return fmt_day(dt, tz)


def clean_hashtag(tag: str) -> str:
    tag = re.sub(r"[^0-9A-Za-z_]", "", tag.strip())
    return f"#{tag}" if tag else ""


CLAUSE_BREAKS = (": ", " — ", " – ", ", ", "; ", " after ", " as ", " at ", " in ", " of ", " for ", " with ", " to ", " and ")


# Dec 22, render 1142: KHOU's "Pet raccoons, vasectomies and criminalizing balloon releases: Some of the unusual bills Texas
# lawmakers are proposing for 2027" went on the card as "Pet raccoons, vasectomies and criminalizing balloon releases: Some":
# the last break before the limit (" of ") cut the clause after the colon down to its first word. A cut never ends on a word
# that needs what follows it ("Some", "the", "of") or leaves a stub of fewer than three words after a colon or a dash; and when
# the part before the colon only lists examples ("A, B and C: ..."), the clause after it is the headline
_DANGLING_WORDS = frozenset(("a", "an", "the", "some", "many", "most", "one", "all", "each", "every", "several",
                             "of", "to", "for", "and", "or", "but", "nor", "with", "from", "by", "on", "in", "at", "as", "into",
                             "how", "why", "what", "who", "when", "where", "which", "that", "this", "these", "those", "his",
                             "her", "their", "its", "our", "your", "is", "are", "was", "were", "be", "will", "here's", "here’s"))
_LIST_SPLIT_RE = re.compile(r",\s*|\s+(?:and|or)\s+", re.I)


def _list_teaser(head: str) -> bool:
    """'Pet raccoons, vasectomies and criminalizing balloon releases': three or more short items and nothing else, not a
    sentence that holds a list ("Kyle Davis Talks Tears for Fears, Jackson Browne and Coach Kelly Clarkson")."""
    parts = [p for p in _LIST_SPLIT_RE.split(head) if p.strip()]
    return len(parts) >= 3 and all(len(p.split()) <= 4 for p in parts)


def _dangles(cut: str) -> bool:
    words = cut.rstrip(" ,;:–—").split()
    if not words or words[-1].lower().strip("'\"‘’“”") in _DANGLING_WORDS:
        return True
    for sep in (": ", " — ", " – "):
        if sep in cut and len(cut.rsplit(sep, 1)[1].split()) < 3:
            return True
    return False


def smart_headline(title: str, limit: int = 60, min_len: int = 28) -> str:
    """Trim a long title at a clause boundary so the card headline reads as a complete thought."""
    title = collapse_ws(title)
    if len(title) <= limit:
        return title
    head, sep, tail = title.partition(": ")
    if sep and _list_teaser(head) and min_len <= len(tail) <= limit and tail[0] not in "'\"‘“":
        return tail[0].upper() + tail[1:]
    best = ""
    for sep in CLAUSE_BREAKS:
        idx = title.rfind(sep, 0, limit + 1)
        if idx >= min_len and idx > len(best) and not _dangles(title[:idx]):
            best = title[:idx]
    if best:
        return best.rstrip(" ,;:–—")
    return truncate(title, limit)
