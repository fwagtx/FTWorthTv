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
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .checks import preflight
from .config import Settings
from .models import PostDraft, PublishResult
from .queue import load_draft, review_log
from .state import State

log = logging.getLogger(__name__)
RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"


# Dec 22, render 1173: the Weather Service's Special Weather Statement for a line of strong storms crossing Tarrant County "until
# 9:15 PM" was rendered at 9:12 pm and queued for 9:25 pm, behind the 25-minute spacing: an alert goes out while it still has
# time to run (a quarter hour at least), or not at all
ALERT_MIN_LEFT = timedelta(minutes=15)


def alert_over(story, at: datetime) -> str | None:
    """The problem line for a weather alert that ends before (or within 15 minutes of) the time its post goes out."""
    if story.source_kind != "nws_alert" or not (story.extra or {}).get("ends"):
        return None
    try:
        ends = datetime.fromisoformat(str(story.extra["ends"]).replace("Z", "+00:00"))
    except ValueError:
        return None
    if ends.tzinfo is None or ends - at >= ALERT_MIN_LEFT:
        return None
    ends_local = ends.astimezone(at.tzinfo) if at.tzinfo else ends
    return f"the alert ends at {ends_local:%H:%M}, too close to or before its {at:%H:%M} slot: it would be over when it goes out"


# Dec 28, render 1375: FOX 4's "SWAT standoff underway in West Oak Cliff" (out at 6:20 am, its lead "The situation has been
# going on for at least two hours") was queued for 8:10, behind the posts already scheduled (a Dallas story takes no first free
# slot); FOX 4 rewrote it as "West Oak Cliff SWAT standoff ends with suspect taken to hospital" well before then, and the morning
# check-in pulled the post back to a draft at 7:38. A police scene the headline reports as under way is true while it lasts: the
# post goes out within ACTIVE_SCENE_POST_MINUTES of the report or is held for a retry, which reads the outlet's headline again
ACTIVE_SCENE_POST_MINUTES = 90


def late_scene(draft: PostDraft, at: datetime) -> str | None:
    """The problem line for a post whose headline reports a police scene as still under way (filters.active_scene) and that
    goes out more than ACTIVE_SCENE_POST_MINUTES after the story's own time."""
    from .filters import active_scene
    story = draft.story
    if story.published is None or not (active_scene(story.title) or active_scene(draft.copy.headline or "")):
        return None
    minutes = (at - story.published).total_seconds() / 60
    if minutes <= ACTIVE_SCENE_POST_MINUTES:
        return None
    told = story.published.astimezone(at.tzinfo) if at.tzinfo else story.published
    return (f"its headline reports a police scene as under way at {told:%H:%M} and it goes out at {at:%H:%M}, "
            f"{minutes:.0f} minutes later: by then the scene has likely ended (hold it for a retry)")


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


# Dec 11, render 754: NBC 5's "Police responding to officer-involved shooting in Fort Worth" (published 9:09 am: "It is unclear
# if anyone was injured ... Fort Worth police are expected to hold a press conference ... later this morning") was queued for
# 11:54, behind three posts already scheduled, though 9:49 to 10:39 had room for one; the session moved it to 10:14 by hand.
# Dec 11, render 756: FOX 4's "Fort Worth police fatally shoot suspect armed with knife" (published 10:07 am: the same shooting,
# the man now dead and the chief's account given) was queued for 1:09 pm behind a city call for artists, though 11:54 was free,
# because its lead no longer read as unfolding; the session moved it to 11:54 by hand. Hard news from our area just reported,
# unfolding or not, takes the first free slot, spaced from the posts on both sides of it; the rest queues behind the latest post
HARD_NEWS_CATEGORIES = ("crime", "breaking", "traffic")
HARD_NEWS_HOURS = 3


def fresh_hard_news(draft: PostDraft, now: datetime) -> bool:
    """A Fort Worth-area crime, breaking or traffic story out within the last three hours."""
    story = draft.story
    if story.extra.get("scope", "local") != "local" or story.source_kind in ("video", "submission", "wanted"):
        return False
    if (draft.copy.category or story.category or "") not in HARD_NEWS_CATEGORIES and not story.is_urgent:
        return False
    return story.published is not None and 0 <= (now - story.published).total_seconds() <= HARD_NEWS_HOURS * 3600


def scheduled_times(state: State) -> list[datetime]:
    """Every publication time recorded in state that carries its time zone."""
    out = []
    for info in state.data.get("posted", {}).values():
        try:
            at = datetime.fromisoformat(info["at"])
        except Exception:
            continue
        if at.tzinfo is not None:
            out.append(at)
    return out


def free_slot(taken: list[datetime], soonest: datetime, before: datetime, spacing: int, posting: dict) -> datetime | None:
    """The first whole minute from `soonest` and before `before` that is inside the posting window and at least `spacing`
    minutes from every time in `taken`, or None."""
    gap = timedelta(minutes=spacing)
    near = [x for x in taken if abs(x - soonest) <= timedelta(days=1)]
    t = _ceil_minute(soonest)
    while t < before:
        if in_posting_window(t, posting) == t and all(abs(t - x) >= gap for x in near):
            return t
        t += timedelta(minutes=1)
    return None


def build_manifest(run_dir: Path, settings: Settings, *, branch: str, repo: str, start: datetime | None = None,
                   spacing_minutes: int | None = None) -> list[dict]:
    """One entry per draft folder: what to look at, what to check, what to send. Posts already in the memory are skipped
    and the rest are spaced like the pipeline would space them."""
    state = State(settings.state_path)
    posting = settings.brand.get("posting", {}) or {}
    spacing = int(spacing_minutes or posting.get("min_minutes_between_posts", 25))
    networks = [str(n) for n in (posting.get("networks") or ["facebook", "instagram"])]   # the brand's networks, not an env var
    tz = settings.tz
    ref = start or datetime.now(timezone.utc)
    when = _ceil_minute((start or datetime.now(timezone.utc) + timedelta(minutes=SESSION_LEAD_MINUTES)).astimezone(tz))
    soonest = when                                       # the first time a post could go out, gaps included
    taken = scheduled_times(state)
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
        slot = free_slot(taken, soonest, when, spacing, posting) if fresh_hard_news(draft, ref) else None
        if slot is None:
            # Dec 30, render 1459: CBS News Texas's Rowlett lawsuit ("The announcement is being made at a planned news
            # conference on Wednesday, Dec. 30 at 10 a.m.") was queued for 11:01 behind the fireworks explainer, though 9:46
            # was free: a caption that looks ahead to a time later in the day takes the first free slot before that time
            from .writer import first_clock_ahead
            published = draft.story.published.astimezone(tz) if draft.story.published else None
            ahead = first_clock_ahead(draft.copy.caption or "", soonest, published)
            if ahead is not None and soonest < ahead <= when:
                slot = free_slot(taken, soonest, ahead, spacing, posting)
        at = (slot or when).astimezone(tz)
        card = next((folder / n for n in ("post.jpg", "card.jpg", "photo.jpg", "quote.jpg") if (folder / n).exists()), None)
        story_img = folder / "story.jpg" if (folder / "story.jpg").exists() else None
        image_url = raw_url(repo, branch, run_dir, card, settings.root) if draft.mode != "link" else None
        story_url = raw_url(repo, branch, run_dir, story_img, settings.root)
        problems = preflight(draft, network=False)
        # Dec 11, render 754: "Trustees are expected to vote today ..." written Thursday, going out Friday: a later day's
        # post drops what looked ahead to the day it was written (before the same-day checks below read it)
        from .writer import drop_spent_today
        published_local = draft.story.published.astimezone(tz) if draft.story.published else None
        unspent = drop_spent_today(draft.copy.caption or "", published_local, at)
        if unspent != (draft.copy.caption or ""):
            if unspent.strip():
                draft.copy = draft.copy.model_copy(update={"caption": unspent})
            else:
                problems.append(f"it only looks ahead to {published_local:%A}, the day it was written, and goes out {at:%A}")
        # Dec 17, render 955: "After a meeting today, the College Football Playoff is siding ..." written Wednesday, going out
        # Thursday: an article's "today" that dates what already happened goes (a forecast's and a video title's are left to
        # their own rules)
        if draft.story.source_kind == "rss" and (draft.copy.category or "") != "weather":
            from .writer import drop_reported_today
            reported = drop_reported_today(draft.copy.caption or "", published_local, at)
            if reported != (draft.copy.caption or ""):
                draft.copy = draft.copy.model_copy(update={"caption": reported})
        # Dec 3, render 476: CBS's "... will become widespread during the morning commute." was rendered at 7:43 and queued
        # for 9:41, behind the posts already scheduled: the caption is read at the time the post goes out
        from .writer import drop_passed_commute, passed_daypart, passed_window
        fresh = drop_passed_commute(draft.copy.caption or "", at)
        if fresh != (draft.copy.caption or ""):
            if fresh.strip():
                draft.copy = draft.copy.model_copy(update={"caption": fresh})
            else:
                problems.append(f"its only sentence looks ahead to a commute that is over by {at:%H:%M}")
        # Dec 30, render 1459: with no free slot before it, a sentence that looks ahead to a time of day that has passed by
        # the time the post goes out ("... at a planned news conference on Wednesday, Dec. 30 at 10 a.m." at 11:01) goes
        from .writer import drop_passed_clock
        timely = drop_passed_clock(draft.copy.caption or "", at, published_local)
        if timely != (draft.copy.caption or ""):
            if timely.strip():
                draft.copy = draft.copy.model_copy(update={"caption": timely})
            else:
                problems.append(f"its only sentence looks ahead to a time of day that has passed by {at:%H:%M}")
        # Dec 9, render 700: a morning forecast's "By this afternoon, highs will warm ..." queued for 5:21 pm
        stale = passed_daypart(draft.copy.caption or "", at)
        if stale:
            problems.append(f"it looks ahead to a time of day that is over by {at:%H:%M}: {stale[:90]}")
        if (draft.copy.category or "") == "weather":
            # Dec 10, render 741: "On Thursday, North Texans can expect it to be sunny ..." going out that Thursday evening
            from .writer import spent_day_headline, spent_day_sentence
            spent = spent_day_sentence(draft.copy.caption or "", at)
            if spent:
                problems.append(f"it forecasts a day that is spent by {at:%H:%M}: {spent[:90]}")
            # Dec 22, render 1174: "... storms possible in North Texas Tuesday ..." queued for 9:35 pm that Tuesday
            day = spent_day_headline(draft.copy.headline or draft.story.title, at)
            if day:
                problems.append(f"its headline forecasts {day}, the day it goes out, and goes out at {at:%H:%M}: the day is spent")
            # Dec 14, render 866: a morning forecast ("Monday in North Texas is off to a chilly, windy start") queued for 2:57 pm
            from .writer import spent_morning_start
            morning = spent_morning_start(draft.copy.caption or "", at)
            if morning:
                problems.append(f"it opens on how this morning started and goes out at {at:%H:%M}: {morning[:90]}")
        window = passed_window(draft.copy.caption or "", at,
                               draft.story.published.astimezone(at.tzinfo) if draft.story.published else None)
        if window:
            problems.append(f"its time window has passed by {at:%H:%M}: {window}")
        over = alert_over(draft.story, at)
        if over:
            problems.append(over)
        scene = late_scene(draft, at)                    # Dec 28, render 1375: a standoff "underway" queued 110 minutes on
        if scene:
            problems.append(scene)
        if (draft.copy.category or "") == "sports" and published_local is not None:
            # Dec 20, render 1096: Saturday night's Miami-Texas Tech result, held all Sunday by the DFW/Texas share, queued for
            # 6:30 Monday morning (filters.late_result)
            from .filters import RESULT_FRESH_HOURS, late_result
            if late_result(draft.story.title, draft.story.summary or "", draft.story.published, at):
                problems.append(f"a game's result the feeds carried since {published_local:%A %H:%M} goes out {at:%A %H:%M}, "
                                f"more than {RESULT_FRESH_HOURS} hours later: a day late")
        if draft.mode == "link" and published_local is not None:
            # Jan 1, render 1521: CBS Texas's New Year's Eve forecast video (9:37 pm) queued for 11:11 the next morning
            # (filters.late_video)
            from .filters import late_video
            late = late_video(draft.story, at, float((settings.sources.get("youtube", {}) or {}).get("max_age_hours", 12)))
            if late:
                problems.append(f"a video posted {published_local:%A %H:%M} goes out {at:%A %H:%M}, {late:.0f} hours later: "
                                f"a video is news the day it is posted")
        im = draft.image
        rows.append({
            "folder": str(folder), "story_id": draft.story.id, "headline": draft.copy.headline, "title": draft.story.title,
            "source": draft.story.source, "url": draft.story.url, "category": draft.copy.category,
            "scope": draft.story.extra.get("scope", "local"), "mode": draft.mode, "link": draft.link,
            "card": str(card) if card else None, "image_url": image_url, "story_url": story_url,
            "photo": {"subject": im.subject, "credit": im.credit, "provider": im.provider, "source_url": im.source_url} if im else None,
            "caption": draft.caption_text(), "first_comment": draft.first_comment_text(),
            "problems": problems, "at": at.isoformat(),
            "metricool": payloads(draft, image_url, story_url, at, tz, networks, settings.brand.get("stories", {}) or {}),
        })
        taken.append(at)
        if slot is None:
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
                        "older than the window by the article page's own date (the feed dated a wire story by its last edit, render 1139)",
                        "no picture of the moment that we may use",
                        # Dec 31, render 1478: a feed sentence that puts the headline's game in another round waits for an edit
                        "a sentence puts the headline's game in another round: the source contradicts itself",
                        # Jan 1, render 1519: a caption that would only repeat the headline waits for the feed's next edit
                        "no sentence to post under the headline: the caption would only repeat it")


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


def run_started(run_dir: Path) -> datetime | None:
    """When the render looked at its stories (report.json's "started"). Dec 20, render 1074: a story tried by the 12:12 render
    was marked "tried at 12:13", the minute the session recorded the run, and the 14:12 render found it a minute short of
    its retry; a story the writer could not use is tried again RETRY_HOURS after the run that tried it."""
    try:
        raw = json.loads((Path(run_dir) / "report.json").read_text(encoding="utf-8")).get("started")
        at = datetime.fromisoformat(str(raw))
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def record_posted(run_dir: Path, settings: Settings, posted: dict[str, dict], skipped: dict[str, str] | None = None) -> int:
    """posted: {story_id: {"post_id": ..., "story_post_id": ..., "at": iso}} -> state + review log, like the publish step.
    skipped: {story_id: reason} for drafts the session chose not to post; they are remembered so no later render redrafts them.
    A reason that starts "retry:" (a good story whose picture failed, fixed by a rule the same cycle) is tried again later."""
    state = State(settings.state_path)
    n = 0
    titles = {}
    now = datetime.now(timezone.utc)
    tried_at = min(run_started(Path(run_dir)) or now, now)     # when the render tried the story, not when it was recorded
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
            state.mark_tried(story_id, titles.get(story_id, ""), reason, tried_at)
        else:
            state.mark_skipped(story_id, reason, datetime.now(timezone.utc), title=titles.get(story_id, ""))
    for sid, title, reason in cap_held(Path(run_dir)):
        if not state.has(sid) and sid not in posted and not state.skipped(sid, title):
            state.defer(sid, title, reason, datetime.now(timezone.utc))      # tomorrow's render may still take it
    for sid, title, reason in writer_failed(Path(run_dir)):
        if not state.has(sid) and sid not in posted and not state.skipped(sid, title):
            state.mark_tried(sid, title, reason, tried_at)     # the next runs give its slot to another story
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
        if info.get("credit") and draft.image:
            # Dec 13, render 838: the Report's Our Lady of Guadalupe clip was credited to both its photographers; the session
            # posted the first comment with both names, and the review log keeps the credit that went out
            draft.image = replace(draft.image, credit=str(info["credit"]))
        when =datetime.fromisoformat(info["at"]) if info.get("at") else datetime.now(timezone.utc)
        result = PublishResult(ok=True, publisher="metricool-session", post_id=str(info.get("post_id") or ""),
                               url=info.get("url"), detail=f"scheduled from a session; story {info.get('story_post_id', '')}")
        day = when.astimezone(settings.tz).date().isoformat()
        state.record(draft, result, when, day)
        review_log(settings, draft, result, when, extra={k: info[k] for k in ("image_url", "networks", "caption", "credit") if info.get(k)})
        n += 1
    state.prune(datetime.now(timezone.utc))
    state.save()
    return n


def pull_posted(settings: Settings, story_id: str, reason: str, now: datetime | None = None) -> dict | None:
    """`session pull STORY --reason R`: a scheduled post the session pulled back to a Metricool draft (updateScheduledPost
    with draft: true) before it went out leaves the posted memory, its day's counts and its day's review log (the posts
    that went out), and is remembered as a skip with the reason. Returns the posted entry, or None when it was not posted."""
    now = now or datetime.now(timezone.utc)
    state = State(settings.state_path)
    entry = state.unrecord(story_id, reason, now, settings.tz)
    if entry is None:
        return None
    day = datetime.fromisoformat(entry["at"]).astimezone(settings.tz).date().isoformat()
    path = settings.state_path.parent / "review" / f"{day}.jsonl"
    if path.exists():
        def same(line: str) -> bool:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                return False
            if entry.get("post_id") and row.get("post_id"):
                return str(row["post_id"]) == str(entry["post_id"])
            return row.get("url") == entry.get("url") and row.get("at") == entry.get("at")
        lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        path.write_text("".join(ln + "\n" for ln in lines if not same(ln)), encoding="utf-8")
    state.save()
    return entry
