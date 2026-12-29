"""RSS / Atom ingestion for local outlets, city hall and the police department."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

import feedparser

from .. import http
from ..config import Settings
from ..models import Story
from ..textutil import collapse_ws, derived_root, stable_id, strip_html, truncate

log = logging.getLogger(__name__)
_IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)

# Dec 8, render 675: NBC 5's items carry their photo's caption (<media:description> inside <media:content>) ahead of the item's
# own <description>. feedparser files both under one key: the first became the summary and the description was moved to
# content, so "Jerry Jones insists that Brian Schottenheimer will finish the season for the fading Cowboys" had "Dallas Cowboys
# head coach Brian Schottenheimer speaks to reporters ... (AP Photo/Lindsey Wasson)" for a summary and was skipped as a
# headline with nothing under it (35 of the feed's 50 items had their photo's caption for a summary). A photo's caption
# belongs to the photo: where an item has a description of its own, the caption is dropped before the feed is parsed
_ITEM_PARTS = (r"<item\b.*?</item\s*>", r"<description\b", r"<media:description\b[^>]*?(?:/>|>.*?</media:description\s*>)")
_ITEM_RES = {str: [re.compile(p, re.S | re.I) for p in _ITEM_PARTS],
             bytes: [re.compile(p.encode(), re.S | re.I) for p in _ITEM_PARTS]}


def drop_photo_captions(content: bytes | str) -> bytes | str:
    """The feed body with each item's media:description removed where the item has a <description> of its own."""
    item_re, description_re, caption_re = _ITEM_RES[bytes if isinstance(content, bytes) else str]
    empty = content[:0]

    def one(m: re.Match) -> bytes | str:
        item = m.group(0)
        return caption_re.sub(empty, item) if description_re.search(item) else item
    return item_re.sub(one, content)


_AMPM_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\s*[AP]\.?M\b", re.I)
_TZ_TAIL_RE = re.compile(r"(?:[+-]\d{2}:?\d{2}|\b(?:GMT|UTC|UT|Z)\b)\s*$", re.I)
LOCAL_TZ = "America/Chicago"


def _entry_time(entry) -> datetime | None:
    # Nov 28: NBC 5's "Sat, Nov 28 2026 04:08:49 PM" was read as 04:08 UTC (feedparser drops the PM and assumes UTC), 18 hours
    # early: a 12-hour clock with no zone is the station's local time
    keys = set(entry.keys()) if hasattr(entry, "keys") else set()
    for key in ("published", "updated", "created"):
        raw = str(entry[key] or "") if key in keys else ""      # never .get("updated"): feedparser warns on its fallback
        if raw and _AMPM_RE.search(raw) and not _TZ_TAIL_RE.search(raw):
            from dateutil import parser as _dtparse
            from zoneinfo import ZoneInfo
            try:
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    dt = _dtparse.parse(raw)
            except (ValueError, OverflowError):
                continue
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=ZoneInfo(LOCAL_TZ))
            return dt.astimezone(timezone.utc)
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        tm = entry.get(key)
        if tm:
            try:
                return datetime(*tm[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
    return None


def _entry_image(entry) -> str | None:
    for media in entry.get("media_content", []) or []:
        url = media.get("url")
        if url and (media.get("medium", "image") == "image" or str(media.get("type", "")).startswith("image")):
            return url
    for thumb in entry.get("media_thumbnail", []) or []:
        if thumb.get("url"):
            return thumb["url"]
    for link in entry.get("links", []) or []:
        if link.get("rel") == "enclosure" and str(link.get("type", "")).startswith("image") and link.get("href"):
            return link["href"]
    for content in entry.get("content", []) or []:
        m = _IMG_RE.search(content.get("value", "") or "")
        if m:
            return m.group(1)
    m = _IMG_RE.search(entry.get("summary", "") or "")
    return m.group(1) if m else None


_FEED_NOISE = re.compile(r"\s*(The post .{0,200}? appeared first on .{0,80}?(\.|$)|Continue reading\b.*$|Read more\b.*$|The article .{0,200}? appeared first on .{0,80}?(\.|$))", re.I)


# Dec 24, render 1234: The Hollywood Reporter's feed carries the page's "Related Stories" box inside its description ("...
# France recognizes. Related Stories TV The New 'Harry Potter' Trio Prepares to Stupefy Us All TV 'Maxton Hall' Stars Break
# Down the Finale's Big Takedown ..."): other stories' headlines, read as this story's text (the photo search took "Stars"
# for a name the text writes capitalised). The box and what follows it are cut; the lead before it is the caption's
_RELATED_BOX = re.compile(r"\s*\bRelated (?:Stories|Articles|Content|Posts)\b.*$", re.S)


def clean_feed_text(text: str) -> str:
    """WordPress feeds append 'The post X appeared first on Y.' and truncate with '[…]'; neither belongs in a caption."""
    text = _FEED_NOISE.sub("", text or "")
    text = _RELATED_BOX.sub("", text)
    text = re.sub(r"\s*\[(…|\.\.\.|&hellip;)\]\s*", " … ", text)
    return collapse_ws(text)


# a headline's abbreviations, spelled out the way a description says them
_TITLE_ALIASES = {"uswnt": "united states women's national soccer team", "usmnt": "united states men's national soccer team",
                  "dfw": "dallas fort worth", "fwpd": "fort worth police", "dps": "department public safety troopers",
                  "isd": "school district", "tcu": "horned frogs", "uta": "arlington mavericks", "unt": "north mean green"}


# Dec 25, render 1272: WFAA's "1 dead, 3 hospitalized after Christmas Eve crash in Collin County" lost its dek ("A Ford F-250
# failed to slow down and struck a Toyota Corolla stopped at a stop sign late Thursday. Here's what DPS says happened in the
# deadly wreck.") for sharing no word with it: a dek says "deadly wreck" for a headline's "dead ... crash"
_SAME_SENSE = {"dead": "death", "deadly": "death", "die": "death", "dies": "death", "died": "death", "killed": "death",
               "kills": "death", "fatal": "death", "fatally": "death", "deaths": "death", "fatalities": "death",
               "wreck": "crash", "wrecks": "crash", "wrecked": "crash", "collision": "crash", "collisions": "crash",
               "crashed": "crash", "crashes": "crash",
               # Dec 29, render 1427: WFAA's "1 killed, 4 injured in crash on North Texas highway, officials say" lost its
               # only sentence, "A man was attempting to push his disabled car to the shoulder when he was hit by another
               # vehicle.", for sharing no word with it: a vehicle that hit or struck someone is the headline's crash
               "hit": "crash", "struck": "crash"}


def _sense(word: str) -> str:
    return derived_root(_stem(_SAME_SENSE.get(word, word)))


def about_headline(title: str, text: str) -> bool:
    """Does a feed's description talk about its own headline? NBC 5's feed (Nov 23) carried one Sunday Night Football article
    under every item, so "Christmas in the Garden returns to Fort Worth Botanic Garden" was filed as sports news.
    Nov 27, render 312: WFAA's "USWNT plays El Salvador in Texas Health Mansfield Stadium" lost its description ("The United
    States women's soccer team takes on El Salvador in North Texas on Friday night.") for sharing one word with a six-word
    headline: abbreviations are spelled out, and a short headline needs one shared word (a description repeated under several
    headlines, the broken feed's mark, is caught separately)."""
    from .article import _words
    t = _words(title)
    if not text or not t:
        return True
    spelled = t | _words(" ".join(_TITLE_ALIASES[w] for w in t if w in _TITLE_ALIASES))
    # Nov 27, render 317: WFAA's "Fort Worth police tighten pursuit policy ..." lost "Nearly 1,000 police pursuits over five
    # years resulted in hundreds of crashes and 10 deaths." for "pursuit" against "pursuits": words are compared by their stems
    # Dec 25, render 1269: "legislation" in the headline is the dek's "legislative": a word's derived forms are the same word
    # (and a dek's "deadly wreck" is the headline's "dead ... crash", render 1272)
    shared = len({_sense(w) for w in spelled} & {_sense(w) for w in _words(text[:700])})
    # Nov 27, render 325: WFAA's "Arlington police investigating fatal apartment complex shooting, officials say" lost "Police say
    # the victim was found dead in the parking lot Friday evening.": a one-line dek words the headline its own way ("found dead"
    # for "fatal"), so a short description needs one shared word; the broken feed's long, repeated article still needs two
    short = len(text.strip()) <= 160
    if shared < (1 if len(t) <= 6 or short else 2):
        return False
    # Dec 1, render 457: NBC 5's "Gov.-elect Gina Hinojosa vows to keep politics out of public safety as she prepares to lead
    # Texas" carried the whole Dallas Mavericks arena article ("... would keep the team in the heart of downtown ... She said
    # negotiations ..."), which shared "keep" and "she" with it, was filed as sports and held for the next morning by the sports
    # cap: an article's full text names the people and places its headline names
    names = headline_names(title)
    if len(text.strip()) > 300 and names:
        low = text[:900].lower()
        return any(n.lower() in low for n in names)
    return True


# capitalized words a description never needs to repeat: the region, the first word of a sentence-case headline's clauses
_GENERIC_NAMES = {"texas", "north", "fort", "worth", "dallas", "dfw", "county", "city", "state", "the", "new", "police", "officials",
                  "says", "say", "report", "reports", "watch", "live", "video", "update", "breaking", "here", "what", "why", "how",
                  "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march",
                  "april", "may", "june", "july", "august", "september", "october", "november", "december", "christmas",
                  "thanksgiving", "gov", "sen", "rep", "mayor", "president", "american", "americans", "texans"}


def headline_names(title: str) -> list[str]:
    """The proper names a sentence-case headline carries ('Gina', 'Hinojosa' in "Gov.-elect Gina Hinojosa vows to keep politics
    out of public safety as she prepares to lead Texas"). A Title Case headline capitalizes every word, so it names nothing
    this way."""
    words = re.findall(r"[A-Za-z][A-Za-z'’.-]*", title or "")
    if not words:
        return []
    caps = [w for w in words if w[0].isupper()]
    if len(caps) > 0.6 * len(words):
        return []                                    # "Jason Eck Named TCU's Head Football Coach"
    names = []
    for i, w in enumerate(words):
        core = re.sub(r"['’]s$", "", w).strip(".-'’")
        if i == 0 or not core[:1].isupper() or len(core) < 3 or core.lower() in _GENERIC_NAMES:
            continue
        if core.isupper():
            continue                                 # "ICE", "TCU": an abbreviation a description spells out
        names.append(core)
    return names


def _stem(word: str) -> str:
    """'pursuits' -> 'pursuit', 'policies' -> 'policy', 'crashes' -> 'crash', 'closing' -> 'clos', 'closed' -> 'clos'."""
    if word.endswith("ies") and len(word) > 5:
        return word[:-3] + "y"
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def skipped_section(tags, skip_sections) -> bool:
    """Is the item filed under one of the sections the feed's config skips? Dec 9, render 700: Fort Worth Weekly's holiday
    cover story on Pentatonix ("Happy Days Are Here Again") was filed under "Cover", "Holidays" and "Living Local", and only
    the first was read: WordPress lists an item's categories in alphabetical order, so the section can come anywhere among
    them. The first term matches in any case, as before; the later ones by their exact name, since the feed's lowercase tags
    ("art", "film", "events") follow its categories and are not sections."""
    names = {str(x).strip() for x in (skip_sections or []) if str(x).strip()}
    terms = [str((t or {}).get("term") or "").strip() for t in (tags or [])]
    terms = [t for t in terms if t]
    if not names or not terms:
        return False
    return terms[0].lower() in {n.lower() for n in names} or any(t in names for t in terms[1:])


def parse_feed(cfg: dict, content: bytes | str, now: datetime) -> list[Story]:
    """Parse one feed's body into Stories. Pure function so it is testable without network."""
    parsed = feedparser.parse(drop_photo_captions(content))
    name = cfg["name"]
    stories: list[Story] = []
    seen: dict[str, set[str]] = {}               # the same description under different headlines is a broken feed
    for entry in parsed.entries:
        text = clean_feed_text(strip_html(entry.get("summary") or ""))
        if not text and entry.get("content"):
            # Dec 1, render 457: NBC 5's items carried the Mavericks arena article in content:encoded with no description
            text = clean_feed_text(strip_html(entry["content"][0].get("value", "")))
        text = text[:300]
        if text:
            seen.setdefault(text, set()).add(strip_html(entry.get("title") or ""))
    for entry in parsed.entries:
        link = (entry.get("link") or "").strip()
        title = strip_html(entry.get("title") or "")
        if not link or not title:
            continue
        # a weekly's reviews, listings and advertorials are not news: Nov 25, Fort Worth Weekly's "Hexed: 'Cause It's Witchcraft"
        # (Film Reviews), "Film Shorts // ..." (Film Shorts), "Ate Days of Thanksgiving Leftovers" and a sweepstakes-casino
        # pitch (Living Local); the feed names each item's section first
        if skipped_section(entry.get("tags"), cfg.get("skip_sections")):
            continue
        # a feed's own column names ("The Dish:" at the Fort Worth Report, Dec 1, render 449) are skipped by title
        if any(str(x).lower() in title.lower() for x in (cfg.get("skip_in_title") or [])):
            continue
        summary = clean_feed_text(strip_html(entry.get("summary") or ""))
        if not summary and entry.get("content"):
            summary = clean_feed_text(strip_html(entry["content"][0].get("value", "")))
        if summary and (len(seen.get(summary[:300], ())) > 1 or not about_headline(title, summary)):
            excerpt = clean_feed_text(strip_html(entry.get("excerpt") or ""))
            summary = excerpt if excerpt and about_headline(title, excerpt) else ""   # the article is read later (enrich_summary)
        stories.append(Story(
            id=stable_id("rss", entry.get("id") or link),
            source=name,
            source_kind="rss",
            title=truncate(title, 200),
            summary=truncate(summary, 700),
            url=link,
            published=_entry_time(entry),
            category_hint=cfg.get("category_hint"),
            image_url=_entry_image(entry),
            image_credit=f"Photo: {name}",
            image_license=cfg.get("image_license") or ("official" if cfg.get("official") else "source-owned"),
            image_policy=cfg.get("image_policy", "none"),
            official=bool(cfg.get("official", False)),
            always_relevant=bool(cfg.get("always_relevant", False)),
            weight=float(cfg.get("weight", 1.0)),
            extra={"feed_title": strip_html(parsed.feed.get("title", "")) if parsed.feed else "", "national": bool(cfg.get("national", False)),
                   # every section and tag the feed files the item under ("Featured", "Opinion", ...): Dec 7, render 630
                   "feed_tags": [t for t in (str((tag or {}).get("term") or "").strip() for tag in (entry.get("tags") or [])[:20]) if t],
                   **({"social_tag": cfg["social_tag"]} if cfg.get("social_tag") else {})},
        ))
    unreliable_feed_dates(stories)
    return stories


def unreliable_feed_dates(stories: list[Story]) -> None:
    """Nov 28: every item in NBC 5's feed carries the feed's build time ("Sat, Nov 28 2026 04:08:49 PM" on all 50, a Nov. 8
    scores page included), so in the morning a weeks-old page looked fresh and by afternoon every story looked 18 hours old.
    When most of a feed's items share one timestamp, it is not theirs: the date is left unknown and read from the article
    page when the story is drafted (enrich_summary)."""
    from collections import Counter
    dated = [s.published for s in stories if s.published]
    if len(dated) < 3:
        return
    common, n = Counter(dated).most_common(1)[0]
    if n < max(3, 0.8 * len(dated)):
        return
    for s in stories:
        if s.published == common:
            s.published = None
            s.extra["feed_date_unreliable"] = True


_CHALLENGE_MARKERS = (b"awsWafCookieDomainList", b"AwsWafIntegration", b"challenge-platform", b"_cf_chl_opt", b"Just a moment...")


def feed_problem(status: int, content: bytes) -> str | None:
    """Why a 2xx answer is not a feed: ESPN's WAF answers 202 with a JavaScript challenge page, a Sidearm site answers 200
    with nothing. Both used to log as "0 items", which reads like a quiet news day instead of a broken source."""
    head = (content or b"")[:4000]
    if status == 202 or any(m in head for m in _CHALLENGE_MARKERS):
        return f"blocked by a bot challenge (HTTP {status})"
    if not head.strip():
        return f"empty body (HTTP {status})"
    return None


def fetch_one(cfg: dict, now: datetime) -> list[Story]:
    resp = http.get(cfg["url"], headers={"Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8"},
                    timeout=(10, 30), quick=True)
    problem = feed_problem(resp.status_code, resp.content)
    if problem:
        raise ValueError(problem)
    return parse_feed(cfg, resp.content, now)


def fetch(settings: Settings, now: datetime) -> list[Story]:
    if settings.offline:
        return []
    from .article import enrich
    stories: list[Story] = []
    max_age = float(settings.since_hours or 36)
    for cfg in settings.sources.get("rss", []) or []:
        if not cfg.get("enabled", True):
            continue
        try:
            found = fetch_one(cfg, now)
            log.info("rss %-32s %3d items", cfg["name"], len(found))
            if cfg.get("fetch_article") or cfg.get("image_policy") == "source_image":
                fresh = [s for s in found if (not s.image_url or cfg.get("image_policy") == "source_image") and (s.published is None or s.age_hours(now) <= max_age)]
                for story in fresh[: int(cfg.get("max_article_fetches", 6))]:
                    enrich(story)
            if cfg.get("read_datelines"):
                read_datelines(found, settings, now, max_age, int(cfg.get("max_dateline_reads", 4)))
            stories.extend(found)
        except Exception as exc:
            log.warning("rss %s failed (%s): %s", cfg["name"], cfg.get("url"), exc)
    return stories


def read_datelines(stories: list[Story], settings: Settings, now: datetime, max_age: float, limit: int = 4) -> int:
    """Dec 29, render 1424: a station's item whose headline and teaser name no place at all (FOX 4's "Man walks into police
    station to confess after shooting family member on Christmas morning", an Arlington story) has its page read for the
    dateline (sources.article.read_dateline), which the filter counts as the headline's place. Fresh items only, a few a feed
    a run. Returns how many pages were read."""
    from ..filters import names_no_place
    from .article import read_dateline
    n = 0
    for story in stories:
        if n >= limit:
            break
        if story.published is not None and story.age_hours(now) > max_age:
            continue
        if not story.url or not names_no_place(story, settings.relevance):
            continue
        n += 1
        place = read_dateline(story)
        log.info("dateline %-20s %s", place or "(none)", story.title[:70])
    return n


def check(settings: Settings) -> list[dict]:
    """For `ftworthtv sources check`: hit every feed and report what came back."""
    report = []
    now = datetime.now(timezone.utc)
    for cfg in settings.sources.get("rss", []) or []:
        row = {"name": cfg["name"], "url": cfg["url"], "ok": False, "items": 0, "with_image": 0, "newest": None, "error": "",
               "enabled": bool(cfg.get("enabled", True)), "blocked": False}
        try:
            found = fetch_one(cfg, now)
            row.update(ok=True, items=len(found), with_image=sum(1 for s in found if s.image_url))
            times = [s.published for s in found if s.published]
            row["newest"] = max(times).isoformat() if times else None
        except Exception as exc:
            row["error"] = str(exc)[:200]
            row["blocked"] = row["error"].startswith("blocked by a bot challenge")
        report.append(row)
    return report
