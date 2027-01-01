"""Persistent memory of what was posted (committed back to the repo by the GitHub Actions workflow)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import PostDraft, PublishResult

# Dec 20, render 1056: CBS News Texas's "North Texas families trade Christmas traditions for holiday getaways" went out at 2:45
# pm on Dec 19 with the caption's first sentence "DFW Airport expects 4.8 million holiday travelers.", and the next morning CBS
# Texas's video "DFW Airport expects nearly 5 million travelers over the holidays" was drafted as news of its own: the twin
# check compares headlines, and the posted headline was the families' getaways. A post keeps the first sentence it gave
# readers when that is a short line of its own (a dek: twenty words at most), so a later headline that tells that line's news
# is the same story. A long lede shares too many stock words to say so, and a link post's "WATCH: <headline>" is the headline
POSTED_LEAD_MAX_WORDS = 20
POSTED_SUMMARY_MAX_CHARS = 300   # a link post's summary line, as its record keeps it (render 1211)
# Jan 1, render 1516: WFAA's "Missouri-Baylor brawl in Texas Bowl leads to 8 players ejected and apologies from both programs"
# went out at 8:16 am with the caption "The final minute of Missouri's 31-28 win over Baylor in the Texas Bowl was marred by a
# bench-clearing brawl ...", a 25-word sentence the record could not keep as its lead, and another outlet's "Baylor falls to
# Missouri 31-28 in Texas Bowl" read as a game not yet posted: the game check compares a result with the posted headline, and
# that headline gave no score. A sports post keeps the sentence of its caption that gives a game's final score
POSTED_RESULT_MAX_CHARS = 300


def posted_lead(caption: str, title: str) -> str:
    """The first sentence of a post's caption when it is a short line other than the headline, else ""."""
    import re
    from .writer import _split_sentences
    first = re.split(r"\n\s*\n", (caption or "").strip(), maxsplit=1)[0].strip()
    first = re.sub(r"^(?:WATCH|LISTEN|VIDEO|BREAKING|UPDATE|LIVE)\s*:\s*", "", first, flags=re.I)
    parts = _split_sentences(first)
    lead = (parts[0] if parts else first).strip()

    def norm(t: str) -> str:
        return re.sub(r"\W+", " ", t or "").strip().lower()
    if not lead or norm(lead) == norm(title) or not 4 <= len(lead.split()) <= POSTED_LEAD_MAX_WORDS:
        return ""
    return lead

def posted_summary(caption: str, title: str) -> str:
    """A link post's summary line: the paragraph after its "WATCH: <headline>" first line (the source's description, as the
    caption carried it), when the caption opens on the headline and that paragraph is no credit line or link, else "" (Dec 23,
    render 1211: the record of WFAA's "Fort Worth police chief said work is far from over" kept no line naming Eddie Garcia)."""
    import re
    paras = [p.strip() for p in re.split(r"\n\s*\n", (caption or "").strip()) if p.strip()]
    if len(paras) < 2:
        return ""
    first = re.sub(r"^(?:WATCH|LISTEN|VIDEO|BREAKING|UPDATE|LIVE)\s*:\s*", "", paras[0], flags=re.I)

    def norm(t: str) -> str:
        return re.sub(r"\W+", " ", t or "").strip().lower()
    if norm(first) != norm(title) or re.match(r"(?:https?://|(?:video|photo|source|credit|read more|more)\b)", paras[1], re.I):
        return ""
    return paras[1][:POSTED_SUMMARY_MAX_CHARS]


def posted_result(caption: str, category: str) -> str:
    """A sports post's score sentence: the first sentence of its caption that gives a game's final score (render 1516), else
    "". Other categories keep none: a crash or a fire has no final score."""
    if (category or "") != "sports":
        return ""
    from .filters import result_sentence
    return result_sentence(caption or "")[:POSTED_RESULT_MAX_CHARS]


PRUNE_DAYS = 45
MAX_USED_PHOTOS = 80
DEFER_PRUNE_HOURS = 48      # a cap-held story is forgotten two days after it was held
TRIED_PRUNE_HOURS = 24      # a story the writer could not use is forgotten a day after its last try


def photo_key(photo_id: str) -> str:
    """One library file filed under several topics is one photo: Nov 30, the Sunday and Monday forecasts both went out with
    Downtown_Fort_Worth.jpg, once as "sunshine-lib-downtown-fort-worth-jpg" and once as "lib-downtown-fort-worth-jpg"."""
    i = (photo_id or "").find("lib-")
    return photo_id[i:] if i >= 0 else (photo_id or "")


class State:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.data = {"version": 1, "posted": {}, "used_photos": [], "last_post_at": None,
                     "daily": {}, "total_posts": 0, "flags": {}}
        self.load()

    # ---- io -------------------------------------------------------------
    def load(self) -> None:
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8") or "{}")
                if isinstance(loaded, dict):
                    self.data.update(loaded)
            except json.JSONDecodeError:
                pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    # ---- queries ----------------------------------------------------------
    def has(self, story_id: str) -> bool:
        return story_id in self.data["posted"]

    def skipped(self, story_id: str, title: str = "") -> bool:
        """A story the reviewing session chose not to post. Given the headline the story carries now, a skip of the game
        preview that once stood at the same address does not hold the result it was rewritten into (render 1085)."""
        entry = (self.data.get("skipped", {}) or {}).get(story_id)
        if entry is None:
            return False
        if title and isinstance(entry, dict) and entry.get("title"):
            from .filters import skip_outgrown
            if skip_outgrown(entry["title"], title):
                return False
        return True

    def mark_skipped(self, story_id: str, reason: str, when: datetime, title: str = "") -> None:
        """A story the reviewing session chose not to post (a Dallas park amenity, a column): it must not be drafted again,
        and neither must another outlet's version of it (the title is kept to recognise that twin)."""
        entry = {"reason": reason[:140], "at": when.isoformat()}
        if title:
            entry["title"] = title[:200]
        self.data.setdefault("skipped", {})[story_id] = entry

    def recent_skipped_titles(self, now: datetime, hours: int = 72) -> list[str]:
        out = []
        for entry in (self.data.get("skipped", {}) or {}).values():
            try:
                at = datetime.fromisoformat(entry.get("at", ""))
            except (TypeError, ValueError):
                continue
            if entry.get("title") and (now - at).total_seconds() <= hours * 3600:
                out.append(entry["title"])
        return out

    def deferred(self, story_id: str) -> bool:
        return story_id in self.data.get("deferred", {})

    def defer(self, story_id: str, title: str, reason: str, when: datetime) -> None:
        """A story a daily cap held back (the fourth community item of a busy day): remembered so the next day's render
        may still draft it while it is under filters.DEFERRED_MAX_AGE_HOURS old, instead of letting it age out of the window."""
        self.data.setdefault("deferred", {}).setdefault(story_id, {"title": title[:140], "reason": reason[:140], "at": when.isoformat()})

    def tried(self, story_id: str) -> dict | None:
        return (self.data.get("tried", {}) or {}).get(story_id)

    def mark_tried(self, story_id: str, title: str, reason: str, when: datetime) -> None:
        """A story the writer tried and could not use (no picture we may use, a headline with nothing under it): remembered
        so the next runs give its writer slot to another story and try it again later (pipeline.RETRY_HOURS)."""
        self.data.setdefault("tried", {})[story_id] = {"title": title[:140], "reason": reason[:140], "at": when.isoformat()}

    def stale_copies(self) -> list[tuple[str, str]]:
        """(story_id, title) of the stories the writer held as older than the window by their article page's own date, kept
        while their retries last (TRIED_PRUNE_HOURS): another outlet's later copy of one tells news no fresher (render 1232)."""
        return [(sid, str(info.get("title", ""))) for sid, info in (self.data.get("tried", {}) or {}).items()
                if isinstance(info, dict) and info.get("title")
                and str(info.get("reason", "")).startswith("older than the window by the article page's own date")]

    @property
    def last_post_at(self) -> datetime | None:
        raw = self.data.get("last_post_at")
        return datetime.fromisoformat(raw) if raw else None

    def posts_on(self, day: str) -> int:
        return int(self.data.get("daily", {}).get(day, 0))

    def posts_on_by_category(self, day: str, category: str) -> int:
        return int(self.data.get("daily_by_category", {}).get(day, {}).get(category, 0))

    def non_local_posts_on(self, day: str) -> int:
        """DFW-wide and Texas-wide posts made on `day` (the share of the feed that is not Fort Worth / Tarrant County)."""
        by_scope = self.data.get("daily_by_scope", {}).get(day, {})
        return int(by_scope.get("dfw", 0)) + int(by_scope.get("texas", 0)) + int(by_scope.get("national", 0))

    def local_posts_on_by_category(self, day: str, category: str, tz, exclude_kinds: tuple[str, ...] = ()) -> int:
        """Posts on `day` (a local date) in `category` whose story was Fort Worth / Tarrant County news."""
        n = 0
        for info in (self.data.get("posted", {}) or {}).values():
            if not isinstance(info, dict) or info.get("category") != category or info.get("scope", "local") != "local" \
                    or info.get("kind") in exclude_kinds:
                continue
            try:
                at = datetime.fromisoformat(info.get("at", ""))
            except Exception:
                continue
            if at.tzinfo is not None and at.astimezone(tz).date().isoformat() == day:
                n += 1
        return n

    def posts_on_scope(self, day: str, scope: str) -> int:
        return int(self.data.get("daily_by_scope", {}).get(day, {}).get(scope, 0))

    def pending_retry_like(self, title: str, now: datetime, hours: float, match, story_id: str = "") -> str | None:
        """The title of a draft the session held for a retry ("retry: ...") in the last `hours`, not posted or skipped since,
        that `match(title, held_title)` calls the same news, else None. A writer's failure is no such hold, and a story held
        for its own retry before that one keeps its place (Dec 17, render 958)."""
        tried = self.data.get("tried", {}) or {}

        def _at(info):
            try:
                at = datetime.fromisoformat(str((info or {}).get("at", "")))
            except ValueError:
                return None
            return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
        own = _at(tried[story_id]) if story_id and isinstance(tried.get(story_id), dict) else None
        for sid, info in tried.items():
            if sid == story_id or not isinstance(info, dict) or self.has(sid) or self.skipped(sid):
                continue
            if not str(info.get("reason", "")).lower().startswith("retry:"):
                continue
            at = _at(info)
            if at is None or not timedelta(0) <= now - at < timedelta(hours=hours):
                continue
            if own is not None and own <= at:
                continue
            if match(title, info.get("title", "")):
                return info.get("title", "")
        return None

    def recent_title_like(self, title: str, now: datetime, hours: int = 48, match=None) -> str | None:
        """The title of a post from the last `hours` that `match(title, posted_title)` says is the same story, else None."""
        if match is None:
            return None
        for info in self.data.get("posted", {}).values():
            try:
                at = datetime.fromisoformat(info.get("at", ""))
            except Exception:
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            if abs((now - at).total_seconds()) <= hours * 3600 and match(title, info.get("title", "")):
                return info.get("title", "")
        return None

    def recent_lead_like(self, title: str, now: datetime, hours: int = 48, match=None) -> str | None:
        """The title of a post from the last `hours` whose caption's first line (its kept `lead`) `match(title, lead)` says
        tells this headline's news, else None (Dec 20, render 1056)."""
        if match is None:
            return None
        for info in self.data.get("posted", {}).values():
            lead = info.get("lead") if isinstance(info, dict) else None
            if not lead:
                continue
            try:
                at = datetime.fromisoformat(info.get("at", ""))
            except Exception:
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            if abs((now - at).total_seconds()) <= hours * 3600 and match(title, lead):
                return info.get("title", "")
        return None

    def recent_post(self, now: datetime, hours: int = 48, match=None) -> str | None:
        """The title of a post from the last `hours` whose stored entry (its title, kept `lead` and `source`) `match(entry)`
        accepts, else None (Dec 22, render 1175)."""
        if match is None:
            return None
        for info in self.data.get("posted", {}).values():
            if not isinstance(info, dict):
                continue
            try:
                at = datetime.fromisoformat(info.get("at", ""))
            except Exception:
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone.utc)
            if abs((now - at).total_seconds()) <= hours * 3600 and match(info):
                return info.get("title", "")
        return None

    def posts_on_kind(self, day: str, kind: str) -> int:
        return int(self.data.get("daily_by_kind", {}).get(day, {}).get(kind, 0))

    def cap_fills_on(self, day: str) -> int:
        """Posts on `day` that went out past their category's daily cap because the page had gone quiet."""
        return sum(1 for info in (self.data.get("posted", {}) or {}).values()
                   if isinstance(info, dict) and info.get("fill") == "cap" and str(info.get("at", ""))[:10] == day)

    def photo_recently_used(self, photo_id: str | None) -> bool:
        if not photo_id:
            return False
        key = photo_key(photo_id)
        return any(photo_key(u) == key for u in self.data.get("used_photos", []))

    def photo_last_seen(self, photo_id: str | None) -> int:
        """Where a photo last ran among the recent ones (a larger number is more recent), or -1 when it has not run lately:
        when every right picture has run lately, the one seen longest ago goes next (Dec 16)."""
        if not photo_id:
            return -1
        key = photo_key(photo_id)
        return max((i for i, u in enumerate(self.data.get("used_photos", [])) if photo_key(u) == key), default=-1)

    def flag(self, name: str) -> str | None:
        return self.data.get("flags", {}).get(name)

    def set_flag(self, name: str, value: str) -> None:
        self.data.setdefault("flags", {})[name] = value

    def recent_titles(self, now: datetime, hours: int = 72) -> list[str]:
        """Titles posted in the last `hours`, so the same story from a second outlet is not posted twice."""
        cutoff = now - timedelta(hours=hours)
        out = []
        for v in self.data.get("posted", {}).values():
            try:
                if datetime.fromisoformat(v["at"]) >= cutoff and v.get("title"):
                    out.append(v["title"])
            except (KeyError, ValueError):
                continue
        return out

    @property
    def total_posts(self) -> int:
        return int(self.data.get("total_posts", 0))

    # ---- mutations --------------------------------------------------------
    def record(self, draft: PostDraft, result: PublishResult, when: datetime, day: str) -> None:
        story = draft.story
        lead = posted_lead(draft.copy.caption, story.title)        # the caption's own first line (render 1056)
        summary = "" if lead else posted_summary(draft.copy.caption, story.title)   # a link post's summary line (render 1211)
        score = posted_result(draft.copy.caption, draft.copy.category)    # a sports post's score sentence (render 1516)
        self.data["posted"][story.id] = {
            "at": when.isoformat(),
            "title": story.title[:140],
            "url": story.url,
            "source": story.source,
            "kind": story.source_kind,
            "category": draft.copy.category,
            "publisher": result.publisher,
            "post_id": result.post_id,
            "post_url": result.url,
            "mode": draft.mode,
            "scope": story.extra.get("scope", "local"),   # the one-post-a-day rule counts an outlet's statewide/national posts only
            # a quiet page's post past its category's cap ("cap"), or a day behind its pace's ("pace", not one of the quiet two)
            **({"fill": "pace" if story.extra.get("cap_fill") == "pace" else "cap"} if story.extra.get("cap_fill") else {}),
            **({"lead": lead} if lead else {}),
            **({"summary": summary} if summary else {}),
            **({"result": score} if score else {}),
        }
        prev = self.last_post_at
        if prev is None or when > prev:               # a session records several posts in any order: keep the latest time
            self.data["last_post_at"] = when.isoformat()
        self.data.setdefault("daily", {})[day] = self.posts_on(day) + 1
        cat = draft.copy.category or "other"
        by_cat = self.data.setdefault("daily_by_category", {}).setdefault(day, {})
        by_cat[cat] = int(by_cat.get(cat, 0)) + 1
        scope = story.extra.get("scope", "local")
        by_scope = self.data.setdefault("daily_by_scope", {}).setdefault(day, {})
        by_scope[scope] = int(by_scope.get(scope, 0)) + 1
        by_kind = self.data.setdefault("daily_by_kind", {}).setdefault(day, {})
        by_kind[story.source_kind] = int(by_kind.get(story.source_kind, 0)) + 1
        self.data["total_posts"] = self.total_posts + 1
        if draft.image and draft.image.photo_id:
            used = self.data.setdefault("used_photos", [])
            used.append(draft.image.photo_id)
            del used[:-MAX_USED_PHOTOS]

    def unrecord(self, story_id: str, reason: str, when: datetime, tz) -> dict | None:
        """A recorded post the session pulled back to a Metricool draft before it went out (Dec 16: CBS's burn-unit video,
        a repeat of the Report's story the evening before, found by the morning check-in): it leaves the posted memory and
        its day's counts, and is remembered as a skip so neither it nor its twin is drafted again."""
        entry = self.data.get("posted", {}).pop(story_id, None)
        if entry is None:
            return None
        day = datetime.fromisoformat(entry["at"]).astimezone(tz).date().isoformat()

        def drop(key: str, bucket: str | None = None) -> None:
            counts = self.data.get(key, {})
            if bucket is None:
                if day in counts:
                    counts[day] = max(0, int(counts[day]) - 1)
                return
            by = counts.get(day, {})
            if bucket in by:
                by[bucket] = int(by[bucket]) - 1
                if by[bucket] <= 0:
                    del by[bucket]

        drop("daily")
        drop("daily_by_category", entry.get("category") or "other")
        drop("daily_by_scope", entry.get("scope", "local"))
        drop("daily_by_kind", entry.get("kind"))
        self.data["total_posts"] = max(0, self.total_posts - 1)
        if self.data.get("last_post_at") == entry["at"]:   # the latest post is now the one before it
            times = [v["at"] for v in self.data.get("posted", {}).values() if v.get("at")]
            self.data["last_post_at"] = max(times, key=datetime.fromisoformat) if times else None
        self.mark_skipped(story_id, reason, when, title=entry.get("title", ""))
        return entry

    def prune(self, now: datetime | None = None, days: int = PRUNE_DAYS) -> int:
        now = now or datetime.now(timezone.utc)
        cutoff = now - timedelta(days=days)
        posted = self.data.get("posted", {})
        stale = [k for k, v in posted.items() if datetime.fromisoformat(v["at"]) < cutoff]
        for k in stale:
            del posted[k]
        deferred = self.data.get("deferred", {})
        for k in [k for k, v in deferred.items() if datetime.fromisoformat(v["at"]) < now - timedelta(hours=DEFER_PRUNE_HOURS)]:
            del deferred[k]
        tried = self.data.get("tried", {})
        for k in [k for k, v in tried.items() if datetime.fromisoformat(v["at"]) < now - timedelta(hours=TRIED_PRUNE_HOURS)]:
            del tried[k]
        for key in ("daily", "daily_by_category", "daily_by_scope"):
            daily = self.data.get(key, {})
            for day in [d for d in daily if d < cutoff.date().isoformat()]:
                del daily[day]
        return len(stale)
