"""Publishing from a Claude session through the Metricool connector, with a person looking at every card first.

GitHub Actions generates the posts (render.yml: live sources, dry run, cards committed to a renders/<run> branch). A
scheduled Claude session then runs `ftworthtv session queue <run_dir> --branch <renders branch>`, which writes a
manifest with, for every draft, the headline, the caption, the first comment, the public image URLs and the exact
Metricool payloads; the session opens each card, keeps or fixes it, schedules the kept ones with the connector, and
records them with `ftworthtv session record`. No API token, no secret, and nothing is posted that nobody looked at.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .checks import preflight
from .config import Settings
from .models import PostDraft, PublishResult
from .queue import load_draft, review_log
from .state import State

log = logging.getLogger(__name__)
RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"


def raw_url(repo: str, branch: str, run_dir: Path, path: Path | None, root: Path) -> str | None:
    """Public URL of a file in the run folder as committed on the renders branch (the branch holds out/runs/<run>/...)."""
    if not path or not Path(path).exists():
        return None
    posix = Path(path).as_posix()
    if "out/runs/" not in posix:
        return None
    rel = "out/runs/" + posix.split("out/runs/", 1)[-1]
    return RAW.format(repo=repo, branch=branch, path=rel)


def payloads(draft: PostDraft, image_url: str | None, story_url: str | None, when_local: datetime, tz, networks: list[str],
             stories_cfg: dict) -> dict:
    """The Metricool createScheduledPost `info` for the post and (when a story image exists) its Story."""
    text = draft.caption_text()
    media = [image_url] if image_url and draft.mode != "link" else []
    nets = list(networks)
    if not media and "instagram" in nets:
        nets.remove("instagram")                     # Instagram takes no link posts
    if draft.mode in ("link", "share") or not media:
        text += f"\n\n{draft.link or draft.story.url}"
    post = {
        "providers": [{"network": n} for n in nets],
        "publicationDate": {"dateTime": when_local.strftime("%Y-%m-%dT%H:%M:%S"), "timezone": str(tz)},
        "text": text, "media": media, "mediaAltText": [draft.copy.headline] if media else [],
        "autoPublish": True, "draft": False, "firstCommentText": draft.first_comment_text(), "shortener": False,
        "descendants": [], "smartLinkData": {"ids": []}, "hasNotReadNotes": False,
    }
    if "facebook" in nets:
        post["facebookData"] = {"type": "POST"}
    if "instagram" in nets:
        post["instagramData"] = {"type": "POST", "showReelOnFeed": True, "isAiGenerated": False}
    story = None
    if story_url and stories_cfg.get("enabled", True) and media:
        wanted = [n for n in (stories_cfg.get("networks") or ["facebook", "instagram"]) if n in networks]
        at = when_local + timedelta(minutes=int(stories_cfg.get("delay_minutes", 2)))
        story = {
            "providers": [{"network": n} for n in wanted],
            "publicationDate": {"dateTime": at.strftime("%Y-%m-%dT%H:%M:%S"), "timezone": str(tz)},
            "text": "", "media": [story_url], "mediaAltText": [draft.copy.headline], "autoPublish": True, "draft": False,
            "firstCommentText": "", "shortener": False, "descendants": [], "smartLinkData": {"ids": []}, "hasNotReadNotes": False,
        }
        if "facebook" in wanted:
            story["facebookData"] = {"type": "STORY"}
        if "instagram" in wanted:
            story["instagramData"] = {"type": "STORY", "showReelOnFeed": True, "isAiGenerated": False}
    return {"post": post, "story": story}


def latest_scheduled(state: State) -> datetime | None:
    """The latest publication time recorded in state (a session may have scheduled posts for later today)."""
    times = []
    for info in state.data.get("posted", {}).values():
        try:
            times.append(datetime.fromisoformat(info["at"]))
        except Exception:
            continue
    return max(times) if times else None


def in_posting_window(when: datetime, posting: dict) -> datetime:
    """Nov 27, render 326: the 10:41 pm cycle proposed 10:48 pm for WFAA's Arlington shooting, after the page's last post
    time. Nothing goes out after 10:30 pm or before 6 am Central: a slot outside the window moves to the next 6:30 am."""
    last_h, last_m = (int(x) for x in str(posting.get("last_post_local", "22:30")).split(":"))
    first_h, first_m = (int(x) for x in str(posting.get("first_post_local", "06:30")).split(":"))
    opens = when.replace(hour=6, minute=0, second=0, microsecond=0)
    closes = when.replace(hour=last_h, minute=last_m, second=0, microsecond=0)
    if when > closes:
        return (when + timedelta(days=1)).replace(hour=first_h, minute=first_m, second=0, microsecond=0)
    if when < opens:
        return when.replace(hour=first_h, minute=first_m, second=0, microsecond=0)
    return when


# Dec 4, renders 530 and 534: the queue proposed six minutes after it ran (17:48 and 19:48 pm), and both times the session had
# to push the post back by hand (to 17:55 and 19:55) because looking at the card and the caption takes longer than that
SESSION_LEAD_MINUTES = 12


def _ceil_minute(t: datetime) -> datetime:
    """Round up to the whole minute: a post goes out at 7:55, not at 7:54:58.562834."""
    return t if (t.second, t.microsecond) == (0, 0) else (t + timedelta(minutes=1)).replace(second=0, microsecond=0)


def build_manifest(run_dir: Path, settings: Settings, *, branch: str, repo: str, start: datetime | None = None,
                   spacing_minutes: int | None = None) -> list[dict]:
    """One entry per draft folder: what to look at, what to check, what to send. Posts already in the memory are skipped
    and the rest are spaced like the pipeline would space them."""
    state = State(settings.state_path)
    posting = settings.brand.get("posting", {}) or {}
    spacing = int(spacing_minutes or posting.get("min_minutes_between_posts", 25))
    networks = [str(n) for n in (posting.get("networks") or ["facebook", "instagram"])]   # the brand's networks, not an env var
    tz = settings.tz
    when = _ceil_minute((start or datetime.now(timezone.utc) + timedelta(minutes=SESSION_LEAD_MINUTES)).astimezone(tz))
    latest = latest_scheduled(state)
    if latest is not None and latest + timedelta(minutes=spacing) > when:   # posts already scheduled ahead: queue behind them
        when = (latest + timedelta(minutes=spacing)).astimezone(tz)
    rows: list[dict] = []
    for folder in sorted(p for p in Path(run_dir).iterdir() if p.is_dir()):
        draft = load_draft(folder)
        if not draft:
            continue
        if state.has(draft.story.id):
            rows.append({"folder": str(folder), "story_id": draft.story.id, "skip": "already posted", "headline": draft.copy.headline})
            continue
        if not draft.story.is_urgent:
            when = in_posting_window(when, posting)
        card = next((folder / n for n in ("post.jpg", "card.jpg", "photo.jpg", "quote.jpg") if (folder / n).exists()), None)
        story_img = folder / "story.jpg" if (folder / "story.jpg").exists() else None
        image_url = raw_url(repo, branch, run_dir, card, settings.root) if draft.mode != "link" else None
        story_url = raw_url(repo, branch, run_dir, story_img, settings.root)
        problems = preflight(draft, network=False)
        # Dec 3, render 476: CBS's "... will become widespread during the morning commute." was rendered at 7:43 and queued
        # for 9:41, behind the posts already scheduled: the caption is read at the time the post goes out
        from .writer import drop_passed_commute, passed_daypart, passed_window
        fresh = drop_passed_commute(draft.copy.caption or "", when)
        if fresh != (draft.copy.caption or ""):
            if fresh.strip():
                draft.copy = draft.copy.model_copy(update={"caption": fresh})
            else:
                problems.append(f"its only sentence looks ahead to a commute that is over by {when:%H:%M}")
        # Dec 9, render 700: a morning forecast's "By this afternoon, highs will warm ..." queued for 5:21 pm
        stale = passed_daypart(draft.copy.caption or "", when)
        if stale:
            problems.append(f"it looks ahead to a time of day that is over by {when:%H:%M}: {stale[:90]}")
        if (draft.copy.category or "") == "weather":
            # Dec 10, render 741: "On Thursday, North Texans can expect it to be sunny ..." going out that Thursday evening
            from .writer import spent_day_sentence
            spent = spent_day_sentence(draft.copy.caption or "", when)
            if spent:
                problems.append(f"it forecasts a day that is spent by {when:%H:%M}: {spent[:90]}")
        window = passed_window(draft.copy.caption or "", when,
                               draft.story.published.astimezone(when.tzinfo) if draft.story.published else None)
        if window:
            problems.append(f"its time window has passed by {when:%H:%M}: {window}")
        im = draft.image
        rows.append({
            "folder": str(folder), "story_id": draft.story.id, "headline": draft.copy.headline, "title": draft.story.title,
            "source": draft.story.source, "url": draft.story.url, "category": draft.copy.category,
            "scope": draft.story.extra.get("scope", "local"), "mode": draft.mode, "link": draft.link,
            "card": str(card) if card else None, "image_url": image_url, "story_url": story_url,
            "photo": {"subject": im.subject, "credit": im.credit, "provider": im.provider, "source_url": im.source_url} if im else None,
            "caption": draft.caption_text(), "first_comment": draft.first_comment_text(),
            "problems": problems, "at": when.isoformat(),
            "metricool": payloads(draft, image_url, story_url, when, tz, networks, settings.brand.get("stories", {}) or {}),
        })
        when += timedelta(minutes=spacing)
    return rows


def cap_held(run_dir: Path) -> list[tuple[str, str, str]]:
    """(story_id, title, reason) for the run's drafts that only a daily category cap kept out (from report.json)."""
    path = Path(run_dir) / "report.json"
    if not path.exists():
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("skipped_by_writer", []) or []
    except (json.JSONDecodeError, AttributeError):
        return []
    return [(str(r["id"]), str(r.get("title", "")), str(r.get("reason", ""))) for r in rows
            if isinstance(r, dict) and r.get("id") and str(r.get("reason", "")).startswith("daily cap for")]


# what the writer says when a story it tried cannot be used as it stands; the same story fails the same way next run
# Dec 10, render 718: the calendar's "The Stockyards in December is a whole vibe" found no picture of the moment in renders 716,
# 717 and 718 and was searched for again on Commons and Openverse every half hour: a moment with no picture waits like a story
WRITER_RETRY_REASONS = ("no picture of the subject that we may use", "no summary to post: the feed gave only a headline",
                        "older than the window by the article page's own date (the feed's dates are its build time)",
                        "no picture of the moment that we may use")


def writer_failed(run_dir: Path) -> list[tuple[str, str, str]]:
    """(story_id, title, reason) for the run's stories the writer tried and could not use (from report.json)."""
    path = Path(run_dir) / "report.json"
    if not path.exists():
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("skipped_by_writer", []) or []
    except (json.JSONDecodeError, AttributeError):
        return []
    return [(str(r["id"]), str(r.get("title", "")), str(r.get("reason", ""))) for r in rows
            if isinstance(r, dict) and r.get("id") and str(r.get("reason", "")) in WRITER_RETRY_REASONS]


RETRY_PREFIX = "retry:"      # a skip reason that starts so: the story is good and only its picture failed


def record_posted(run_dir: Path, settings: Settings, posted: dict[str, dict], skipped: dict[str, str] | None = None) -> int:
    """posted: {story_id: {"post_id": ..., "story_post_id": ..., "at": iso}} -> state + review log, like the publish step.
    skipped: {story_id: reason} for drafts the session chose not to post; they are remembered so no later render redrafts them.
    A reason that starts "retry:" (a good story whose picture failed, fixed by a rule the same cycle) is tried again later."""
    state = State(settings.state_path)
    n = 0
    titles = {}
    for folder in sorted(p for p in Path(run_dir).iterdir() if p.is_dir()):
        try:
            d = load_draft(folder)
            titles[d.story.id] = d.story.title
        except Exception:
            continue
    for story_id, reason in (skipped or {}).items():
        if state.has(story_id):
            continue
        if reason.lower().startswith(RETRY_PREFIX):
            # Dec 3, render 486: FOX 4's H-E-B Arlington store came with a closing-store photo the same cycle's rule fixed;
            # a draft skipped for its picture alone is tried again after pipeline.RETRY_HOURS instead of being dropped
            state.mark_tried(story_id, titles.get(story_id, ""), reason, datetime.now(timezone.utc))
        else:
            state.mark_skipped(story_id, reason, datetime.now(timezone.utc), title=titles.get(story_id, ""))
    for sid, title, reason in cap_held(Path(run_dir)):
        if not state.has(sid) and sid not in posted and not state.skipped(sid):
            state.defer(sid, title, reason, datetime.now(timezone.utc))      # tomorrow's render may still take it
    for sid, title, reason in writer_failed(Path(run_dir)):
        if not state.has(sid) and sid not in posted and not state.skipped(sid):
            state.mark_tried(sid, title, reason, datetime.now(timezone.utc))   # the next runs give its slot to another story
    for folder in sorted(p for p in Path(run_dir).iterdir() if p.is_dir()):
        draft = load_draft(folder)
        if not draft or draft.story.id not in posted or state.has(draft.story.id):
            continue
        info = posted[draft.story.id]
        if info.get("caption"):
            # Dec 7, render 615: the session posted the caption a writer rule fixed the same cycle (the opinion lede gone);
            # the log keeps what went out, not what was rendered
            draft.copy = draft.copy.model_copy(update={"caption": info["caption"]})
        if info.get("category"):
            # Dec 7, render 621: the City of Arlington's Colonial Estates street project was rendered as sports (the golf
            # tournament's "Colonial"); the day's category counts keep what the post is, so the sports cap is not spent on it
            draft.copy = draft.copy.model_copy(update={"category": str(info["category"])})
        when =datetime.fromisoformat(info["at"]) if info.get("at") else datetime.now(timezone.utc)
        result = PublishResult(ok=True, publisher="metricool-session", post_id=str(info.get("post_id") or ""),
                               url=info.get("url"), detail=f"scheduled from a session; story {info.get('story_post_id', '')}")
        day = when.astimezone(settings.tz).date().isoformat()
        state.record(draft, result, when, day)
        review_log(settings, draft, result, when, extra={k: info[k] for k in ("image_url", "networks", "caption") if info.get(k)})
        n += 1
    state.prune(datetime.now(timezone.utc))
    state.save()
    return n
