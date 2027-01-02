"""One scheduled run: collect -> filter -> rank -> write -> illustrate -> publish -> remember."""
from __future__ import annotations

import re

import html
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import Settings
from .filters import filter_stories
from .images import plan_image
from .images.subject import weather_response
from .images.video import gif_to_mp4
from .models import PostDraft, PublishResult, Story
from .publishers import get_publisher
from .ranking import pick, rank
from .sources import collect
from .state import State
from .textutil import slugify
from .writer import write_copy

log = logging.getLogger(__name__)


@dataclass
class RunReport:
    started: datetime
    run_dir: Path
    candidates: int = 0
    drafts: list[PostDraft] = field(default_factory=list)
    results: list[PublishResult] = field(default_factory=list)
    dropped: list[tuple[Story, str]] = field(default_factory=list)
    skipped: list[tuple[Story, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    ranked: list[Story] = field(default_factory=list)          # kept after the filters, best first (the review sees what waits)

    def summary(self) -> str:
        lines = [f"run {self.run_dir.name}: {self.candidates} candidates, {len(self.drafts)} post(s)"]
        for draft, result in zip(self.drafts, self.results):
            flag = "OK " if result.ok else "ERR"
            lines.append(f"  {flag} [{draft.copy.category}] {draft.story.title[:70]}  ->  {result.publisher}: {result.detail}")
        for note in self.notes:
            lines.append(f"  note: {note}")
        return "\n".join(lines)


# a story from a feed whose dates are its build time, whose article page is older than the window or carries no date
UNDATED_TOO_OLD = "older than the window by the article page's own date (the feed's dates are its build time)"
STALE_RESULT_LEAD = "a game result two or more days old: the article's lead dates the game (render 1138)"
REDATED_TOO_OLD = "older than the window by the article page's own date (the feed dated a wire story by its last edit, render 1139)"


def drop_contradicted_forecasts(kept: list[Story], settings: Settings, now: datetime) -> tuple[list[Story], list[tuple[Story, str]]]:
    """A station's forecast whose headline the National Weather Service's forecast contradicts ('Chilly and breezy start to
    the weekend' with Friday night at 54 and Saturday at 74) is dropped (render 770). The forecast is fetched only when a
    weather headline makes a claim to hold to it; offline or on failure nothing is dropped."""
    from .filters import forecast_claim, forecast_contradiction
    from .sources import nws
    claims = [s for s in kept if s.source_kind in ("video", "rss") and s.category == "weather" and forecast_claim(s.title or "")]
    if not claims:
        return kept, []
    periods = nws.fetch_periods(settings)
    if not periods:
        return kept, []
    local = now.astimezone(settings.tz)
    dropped: list[tuple[Story, str]] = []
    for s in claims:
        why = forecast_contradiction(s.title or "", periods, local)
        if why:
            dropped.append((s, f"a forecast the weather service contradicts: {why}"))
    gone = {id(s) for s, _ in dropped}
    return [s for s in kept if id(s) not in gone], dropped


def in_quiet_hours(local: datetime, window) -> bool:
    if not window or len(window) != 2:
        return False
    start, end = int(window[0]), int(window[1])
    if start == end:
        return False
    if start < end:
        return start <= local.hour < end
    return local.hour >= start or local.hour < end


WRITER_POOL_MIN = 12      # ranked candidates the writer may look at in one run, however few posts it needs
WANTED_TURN_REASON = "wanted bulletins past this run's share wait their turn"     # bulletins the run cannot draft take no pool slot
RETRY_HOURS = 2           # a story the writer could not use is tried again this long after, not every run
# Dec 20, render 1074: the Medal of Honor Museum, the DFW National Cemetery wreaths and the pet fosters, tried by the 12:12
# render, were still "tried at 12:13" for the 14:12 render and waited for the 14:42 one: the runs start at the same minute past
# the half hour, and the marker carried the minute the session recorded the run. A retry falls due at the run nearest the
# two-hour mark (session.run_started stamps the render's own time), so it never waits a fifth half hour
RETRY_EARLY_MINUTES = 10
RETRY_DUE_HOURS = RETRY_HOURS - RETRY_EARLY_MINUTES / 60
INTRODUCED_HIRE_HOURS = 24 * 14   # another city's new coach introduced after his hire went out: the same hire for two weeks
WINDOW_OPENING_HOURS = 24 * 30   # an application or ticket window announced for a date, then reported on that date (render 653)
FATAL_TWIN_HOURS = 18             # one deadly incident told by two outlets, hours apart (render 342), from the later story's own time
SMALL_CITY_ARREST_HOURS = 24 * 4  # a small city's shooting arrest we posted, reported again by a slower outlet (render 888)
DWI_MURDER_HOURS = 24 * 4         # a drunk driver charged with murder over a crash death, told again days later (render 930)
DATED_TWIN_HOURS = 24 * 7         # a story under our post's headline whose lead dates its news on or before our post (render 1364)
TEXT_CARD_CATEGORIES = ("crime", "breaking", "traffic", "weather", "sports")   # hard news and results may go out as a text card when no licensed picture exists
# Dec 19, render 1041: WFAA's YouTube "Firefighters from multiple agencies responding to fire near southwest Fort Worth"
# ("Firefighters from Fort Worth, Everman, Edgecliff Village and other cities are responding to the incident."), out half an
# hour before the run and its best-scored local story, was skipped because the day's two video shares were used. A video can
# only be shared as a link, and that budget keeps the feed original posts first; but a local fire, crime or crash is news in
# whatever form the outlet gave it. Once the video shares are spent (or the run has its one), a local breaking, crime or
# traffic video with words of its own goes out as a text card, as an article with no licensed picture would: an original
# post, the station credited in the first comment. It never becomes a link post and never spends a video share
VIDEO_CARD_CATEGORIES = ("breaking", "crime", "traffic")


def video_as_text_card(story: Story) -> bool:
    """A local breaking, crime or traffic video whose link share is spent, with a description to tell it: a text card (render 1041)."""
    from .filters import broadcast_slug_only
    return story.source_kind == "video" and story.extra.get("scope", "local") == "local" and \
        (story.category or "") in VIDEO_CARD_CATEGORIES and bool((story.summary or "").strip()) and \
        not broadcast_slug_only(story.summary or "")    # "REPORTED AT 4 P.M. | DEC. 31, 2026" tells nothing (render 1499)


def run(settings: Settings, *, now: datetime | None = None, stories: list[Story] | None = None,
        publisher_name: str | None = None, only_kinds: list[str] | None = None) -> RunReport:
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(settings.tz)
    day = local.date().isoformat()
    posting = settings.posting
    run_dir = settings.out_dir / "runs" / local.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    report = RunReport(started=now, run_dir=run_dir)
    state = State(settings.state_path)

    # 1. collect + filter + rank
    stories = collect(settings, now) if stories is None else stories
    if only_kinds:
        stories = [s for s in stories if s.source_kind in only_kinds]
    report.candidates = len(stories)
    kept, report.dropped = filter_stories(stories, settings, state, now)
    kept, wrong_weather = drop_contradicted_forecasts(kept, settings, now)
    report.dropped.extend(wrong_weather)
    ranked = rank(kept, now)
    report.ranked = list(ranked)
    log.info("%d candidates -> %d kept after filters", len(stories), len(kept))

    # 2. cadence gates
    quiet = in_quiet_hours(local, posting.get("quiet_hours_local"))
    min_gap = timedelta(minutes=int(posting.get("min_minutes_between_posts", 75)))
    last_at = state.last_post_at
    scheduled_ahead = last_at is not None and last_at > now           # a session scheduled the last post for later
    publisher_label = (publisher_name or settings.publisher).lower()
    renders_for_session = publisher_label == "dryrun"               # the session spaces its posts itself (build_manifest): a render never waits
    gap_ok = last_at is None or scheduled_ahead or renders_for_session or (now - last_at) >= min_gap
    cap_left = int(posting.get("daily_cap", 10)) - state.posts_on(day)
    per_run = settings.max_posts
    if local.hour in (posting.get("peak_hours_local") or []):       # the reference page's 7-11am and 4pm waves
        per_run = max(per_run, int(posting.get("peak_max_posts_per_run", per_run)))
    k = max(0, min(per_run, cap_left))
    mix = settings.brand.get("content_mix", {}) or {}
    import os
    non_local_left = int(os.environ.get("FTWTV_NON_LOCAL_PER_RUN") or mix.get("non_local_per_run", 1))
    non_local_day_left = int(mix.get("non_local_per_day", 8)) - state.non_local_posts_on(day)
    gap_fill = False
    if non_local_day_left <= 0 and quiet_feed(state, now, float(mix.get("non_local_fill_after_minutes", 90))) \
            and state.non_local_posts_on(day) < int(mix.get("non_local_fill_max_per_day", 12)):
        non_local_day_left = 1         # the page has gone quiet: one regional story may fill the gap ...
        gap_fill = True                # ... a DFW one, never another metro's statewide news (Nov 29, render 381: KHOU's
        # "Another Republican leader has a message for Texans ..." filled the gap ahead of NBC 5's and WFAA's North Texas stories)
        report.notes.append("the page has had no post for a while: one DFW story may fill the gap past the day's share")
    # Dec 6 morning check-in: on Saturday, Dec 5, the page went quiet from 11:01 am to 4:56 pm and from 5:21 to 9:25 pm while
    # "20-year-old man fatally shot in Arlington business parking lot" and FWPD's "Deadly Shooting Investigation" waited on
    # the day's two crime posts. When the page has had no post for a while, one local story whose category is used up may
    # fill the gap, a couple of times a day; the caps keep the mix on a busy day.
    cap_fill = quiet_feed(state, now, float(mix.get("cap_fill_after_minutes", 120))) \
        and state.cap_fills_on(day) < int(mix.get("cap_fill_max_per_day", 2))
    if cap_fill:
        report.notes.append("the page has had no post for a while: one local story may fill the gap past its category's cap")
    # Dec 8 morning check-in: Dec 5, 6 and 7 ended at 14, 17 and 19 posts while Fort Worth's own evening news waited on the
    # categories the overnight backlog had used up by noon. A day behind its pace takes one local story a run, one past its
    # category's cap at most.
    pace_fill = behind_pace(state, day, local, posting)
    if pace_fill and not cap_fill:
        report.notes.append("the day is behind its pace: one local story may go one past its category's cap")
    national_day_left = int(mix.get("national_per_day", 2)) - state.posts_on_scope(day, "national")
    videos_day_left = int((settings.sources.get("youtube", {}) or {}).get("max_per_day", 4)) - state.posts_on_kind(day, "video")
    clips_day_left = int((settings.sources.get("submissions", {}) or {}).get("max_per_day", 2)) - state.posts_on_kind(day, "submission")
    wanted_day_left = int((settings.sources.get("wanted", {}) or {}).get("max_per_day", 3)) - state.posts_on_kind(day, "wanted")
    wanted_held = wanted_too_soon(state, now, float((settings.sources.get("wanted", {}) or {}).get("min_hours_between", 3)))
    if quiet:
        report.notes.append(f"quiet hours ({local.strftime('%H:%M')} local): only severe weather posts")
    if not gap_ok:
        report.notes.append("too soon since the last post: only severe weather posts")
    if scheduled_ahead:
        report.notes.append(f"last post is scheduled ahead ({last_at.astimezone(settings.tz).strftime('%H:%M')} local); new posts are spaced after it")
    if cap_left <= 0:
        report.notes.append("daily cap reached")

    # 3. write + illustrate
    drafts: list[PostDraft] = []
    used_photos: set[str] = set()
    pool = max(max(k, 1) * 3, WRITER_POOL_MIN)           # a few stuck candidates (a cap, a twin) must not starve the run

    def day_budget_spent(story: Story) -> str | None:
        """A kind whose share of the day is already used can never be drafted today: it must not take a pool slot.
        Nov 21, 10:49 pm: six wanted bulletins and three videos filled the pool and the Mavericks' and FC Dallas'
        recaps, ranked 13th and 14th, were never written."""
        if story.is_urgent:
            return None
        if story.source_kind == "wanted" and wanted_day_left <= 0:
            return "wanted bulletins for today are used up"
        if story.source_kind == "wanted" and wanted_held:
            return "a wanted bulletin went out less than three hours ago"
        if story.source_kind == "video" and videos_day_left <= 0 and not video_as_text_card(story):
            return "video share used (a few a day, one a run)"
        if story.source_kind == "submission" and clips_day_left <= 0:
            return "viewer clip used (a couple a day, one a run)"
        if story.extra.get("scope", "local") != "local":
            if non_local_day_left <= 0 or (gap_fill and story.extra.get("scope") != "dfw"):
                return "DFW/Texas share used (per run or per day)"
            if story.extra.get("scope") == "national" and national_day_left <= 0:
                return "national share used (two a day, one a run)"
        # Nov 23, render 167: community, crime and weather stories whose caps were already used filled the pool, and the
        # TCU interim coach story (ranked lower) was never written. A category spent for the day takes no pool slot.
        caps = (settings.brand.get("content_mix", {}) or {}).get("caps_per_day", {}) or {}
        cat = story.category or "other"
        if cat in caps and story.source_kind not in ("wanted", "submission"):
            used = cap_used(state, day, cat, story, settings.tz)
            if used >= int(caps[cat]) and not (cap_fill and cap_fill_story(story)) \
                    and not (pace_fill and cap_fill_story(story) and 0 < int(caps[cat]) == used):
                return f"daily cap for {cat} reached"
        if story.extra.get("scope") in ("texas", "national") and story.source_kind == "rss" and _source_posts_on(state, story.source, day) >= 1:
            return "this statewide outlet already had its post today"
        return None

    # Dec 31, render 1490: the 1:26 pm Arlington bulletin took the run's one wanted slot, and the list's eight other bulletins,
    # ranked 0.77, filled the rest of the twelve-story pool past the one story a category the diversity pass allows. None could
    # be drafted that run, and KENS 5's "Watauga police search for 'Pokémon Bandit' ..." (0.71) and WFAA's BB-gun arrest were
    # never written. The pool takes the bulletins the run may draft and one spare (a bulletin whose photo fails); the rest wait
    wanted_run_cap = int(os.environ.get("FTWTV_WANTED_MAX_PER_RUN") or (settings.sources.get("wanted", {}) or {}).get("max_per_run", 1))
    wanted_room = max(0, min(wanted_run_cap, wanted_day_left))
    wanted_pool = wanted_room + 1 if wanted_room else 0
    draftable: list[Story] = []
    for story in ranked:
        why = day_budget_spent(story) or _tried_recently(state, story, now, settings.tz)
        if not why and story.source_kind == "wanted" and not story.is_urgent \
                and sum(1 for s in draftable if s.source_kind == "wanted") >= wanted_pool:
            why = WANTED_TURN_REASON
        if why:
            report.skipped.append((story, why))
        else:
            draftable.append(story)
    for story in pick(draftable, pool):
        if len(drafts) >= k and not story.is_urgent:
            break
        if (quiet or not gap_ok or cap_left <= 0) and not story.is_urgent:
            continue
        wanted_cap = int(os.environ.get("FTWTV_WANTED_MAX_PER_RUN") or (settings.sources.get("wanted", {}) or {}).get("max_per_run", 1))
        if story.source_kind == "wanted" and sum(1 for d in drafts if d.story.source_kind == "wanted") >= wanted_cap:
            continue
        if story.source_kind == "wanted" and wanted_day_left - sum(1 for d in drafts if d.story.source_kind == "wanted") <= 0:
            report.skipped.append((story, "wanted bulletins for today are used up"))   # a feed is not a registry
            continue
        caps = (settings.brand.get("content_mix", {}) or {}).get("caps_per_day", {}) or {}
        cat = held_cat = story.category or "other"          # held_cat: the category the weather holds below run under
        if cat == "weather" and story.source_kind in ("rss", "video") and _same_outlet_forecast(state, story, now):
            report.skipped.append((story, "this outlet's forecast already went out in the last 12 hours"))
            continue
        if cat == "weather" and story.source_kind in ("rss", "video") and not story.is_urgent and _nws_forecast_near(state, story, now):
            report.skipped.append((story, f"the NWS forecast for Fort Worth went out at {_nws_forecast_near(state, story, now)}: "
                                          "a station's everyday forecast is the same forecast"))
            continue
        if cat == "weather" and story.source_kind in ("rss", "video") and not story.is_urgent and _recent_weather_story(state, now):
            report.skipped.append((story, "a weather story already went out in the last six hours"))
            continue
        if cat == "weather" and story.source_kind in ("rss", "video") and not story.is_urgent:
            cycle_twin = _same_forecast_cycle(state, story)
            if cycle_twin:
                report.skipped.append((story, f"a forecast made within six hours of the one posted: {cycle_twin[:60]}"))
                continue
            day_twin = _same_day_forecast(state, story, settings.tz)
            if day_twin:                                   # render 931: today's forecast told again in the afternoon
                report.skipped.append((story, f"today's forecast already went out: {day_twin[:60]}"))
                continue
            run_twin = _run_weather_twin(drafts)
            if run_twin:                                   # render 884: one weather story a run, its picture chosen
                report.skipped.append((story, f"a weather story already chosen this run: {run_twin[:60]}"))
                continue
        if story.source_kind == "nws_forecast" and not story.is_urgent:
            # Nov 26, render 261: FOX 4's "festive chill" forecast (sunny, high of 53) went out at 6:43 and the NWS "Fort Worth
            # forecast: sunny, high near 53" was drafted for 7:58. A station's forecast that morning is the day's forecast.
            local = now.astimezone(settings.tz)
            since_midnight = (local - local.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() / 3600
            if _recent_weather_story(state, now, hours=since_midnight):
                report.skipped.append((story, "a station's forecast already went out this morning"))
                continue
        from .filters import (same_anniversary, same_block_incident, same_city_killing, same_crowd_incident, same_hours_guide,
                              same_killing, same_lawsuit_news, same_officer_arrests, same_safety_appeal, same_story, same_wreck)
        if any(same_story(story.title, d.story.title) or same_killing(story.title, story.summary or "", d.story.title)
               or same_city_killing(story.title, story.summary or "", d.story.title)                          # render 1264
               or same_anniversary(story.title, story.summary or "", d.story.title)                           # render 1331
               or same_block_incident(story.title, story.summary or "", d.story.title, d.story.summary or "")   # render 754
               or same_hours_guide(story.title, d.story.title)                                                # render 1204
               or same_safety_appeal(story.title, d.story.title)                                              # render 1441
               or same_officer_arrests(story.title, story.summary or "", d.story.title)                       # render 1451
               or same_lawsuit_news(story.title, story.summary or "", d.story.title, d.story.summary or "")   # render 1465
               or same_lawsuit_news(d.story.title, d.story.summary or "", story.title, story.summary or "")
               or same_wreck(story.title, story.summary or "", d.story.title, d.story.summary or "")          # render 1466
               or same_wreck(d.story.title, d.story.summary or "", story.title, story.summary or "")
               or same_crowd_incident(story.title, story.summary or "", d.story.title, d.story.summary or "")  # render 1533
               or same_crowd_incident(d.story.title, d.story.summary or "", story.title, story.summary or "")
               for d in drafts):
            report.skipped.append((story, "same story as one already chosen this run"))
            continue
        if story.source_kind == "video":
            if videos_day_left <= 0 or any(d.story.source_kind == "video" and not d.story.extra.get("text_card") for d in drafts):
                if not video_as_text_card(story):
                    report.skipped.append((story, "video share used (a few a day, one a run)"))
                    continue
                story.extra["text_card"] = True      # its link share is spent: a local fire or crash goes out as a text card (render 1041)
        if story.source_kind == "video" and not story.extra.get("text_card") and not story.is_urgent:
            # Jan 1, render 1521: last night's 9:37 pm forecast video, drafted at 9:12 am for 11:11 behind the posts scheduled
            # ahead: a link share is read at the time it would go out (filters.late_video)
            from .filters import late_video
            goes_out = (max(now, last_at + min_gap) if last_at is not None else now) + min_gap * len(drafts)
            late = late_video(story, goes_out, float((settings.sources.get("youtube", {}) or {}).get("max_age_hours", 12)))
            if late:
                report.skipped.append((story, f"a video is news the day it is posted: this one would go out "
                                              f"{late:.0f} hours after it was posted"))
                continue
        from .filters import stale_dated_title
        if stale_dated_title(story.title, now.astimezone(settings.tz)):
            report.skipped.append((story, "dated for a day that has passed"))
            continue
        if story.source_kind == "submission":
            if clips_day_left <= 0 or any(d.story.source_kind == "submission" for d in drafts):
                report.skipped.append((story, "viewer clip used (a couple a day, one a run)"))
                continue
        if story.extra.get("scope") in ("texas", "national") and story.source_kind == "rss" and not story.is_urgent \
                and _source_posts_on(state, story.source, day) >= 1:
            report.skipped.append((story, "this statewide outlet already had its post today"))   # Nov 23: two Texas Tribune
            continue                                                                             # agenda explainers in an hour
        if story.extra.get("scope", "local") != "local" and not story.is_urgent:
            if non_local_left <= 0 or non_local_day_left <= 0 or (gap_fill and story.extra.get("scope") != "dfw"):
                report.skipped.append((story, "DFW/Texas share used (per run or per day)"))
                continue
            if story.extra.get("scope") == "national":
                if national_day_left <= 0 or any(d.story.extra.get("scope") == "national" for d in drafts):
                    report.skipped.append((story, "national share used (two a day, one a run)"))
                    continue
        def cap_reached(c: str) -> bool:
            if c not in caps or story.is_urgent or story.source_kind in ("wanted", "submission"):
                return False            # bulletins have their own daily cap (wanted.max_per_day), viewer clips theirs
            used = cap_used(state, day, c, story, settings.tz, drafts)
            if used < int(caps[c]):
                return False
            if cap_fill_story(story) and not any(d.story.extra.get("cap_fill") for d in drafts):
                if cap_fill:
                    story.extra["cap_fill"] = True     # the quiet page's one story past its category's cap this run
                    return False
                if pace_fill and 0 < int(caps[c]) == used:
                    story.extra["cap_fill"] = "pace"   # a day behind its pace: one story, one past the cap at most
                    return False
            return True

        if cap_reached(cat):
            report.skipped.append((story, f"daily cap for {cat} reached"))
            continue
        from .writer import cut_off
        undated = bool(story.extra.get("feed_date_unreliable"))
        from .sources.article import dek_misses_headline, identification_withheld
        if not settings.offline and story.source_kind == "rss" and not story.official and (len(story.summary or "") < 160 or cut_off(story.summary or "") or undated
                                                                                           or dek_misses_headline(story.title, story.summary or "")
                                                                                           or identification_withheld(story.title, story.summary or "")):
            # Dec 23, render 1183: a feed summary that says under a third of the headline's words is an older version's dek
            from .sources.article import enrich_summary
            enrich_summary(story)      # the feed gave a teaser (short, or cut off with "..."): read the article lead
            from .filters import lead_blocked
            term = lead_blocked(story, settings.relevance.get("lead_blocklist", []))
            if term:
                # Dec 27, render 1333: the Dec 18 sentencing story passed on its teaser and its lead named the crime
                report.skipped.append((story, f"blocklist: {term} (in the article's lead)"))
                continue
            from .filters import adviser_qa, sponsored
            if sponsored(story.title, story.summary or ""):
                # Dec 3, render 485: the Fort Worth Report's "Be the Host with the Most this Holiday Season" passed the filter
                # on its feed teaser; the lead the page gave opened "... in this sponsored article by Central Market/H-E-B"
                report.skipped.append((story, "a sponsored article: an ad, not news"))
                continue
            if adviser_qa(story.title, story.summary or ""):
                report.skipped.append((story, "an adviser's Q&A on what the firm sells: an ad, not news"))
                continue
            from .filters import another_citys_downtown_business
            if story.extra.get("scope") in ("dfw", "texas") and another_citys_downtown_business(story.title, story.summary or ""):
                report.skipped.append((story, "another city's downtown business story"))   # render 618: the dateline is in the lead
                continue
            from .filters import betting_promo
            if betting_promo(story.title, story.summary or "", story.url or ""):
                # Dec 5, render 548: CBS Sports' Kalshi piece on the Cowboys' playoff odds passed the filter on its one-line
                # feed teaser; the lead the page gave carried "Kalshi promo code CBSSPORTS55" and a $55 sign-up bonus
                report.skipped.append((story, "sports betting picks or promo, not news"))
                continue
            from .filters import game_result, stale_result
            if cat == "sports" and game_result(story.title, story.summary or "") and \
                    stale_result(story.title, story.summary or "", now.astimezone(settings.tz)):
                # Dec 22, render 1138: WFAA's (AP) "Jake Oettinger has NHL-best 6th shutout in Stars' 3-0 win over Maple Leafs"
                # passed the filter on its feed teaser, cut at "... beat the Toronto Maple Leafs 3-0 on...", and the lead the page
                # gave put the game on "Wednesday night": a recap the feed re-dated thirteen days after the game, which the page
                # had posted from NBC 5 on Dec 10. The check for a result dated two days back runs again on the lead
                report.skipped.append((story, STALE_RESULT_LEAD))
                continue
            if undated or story.extra.get("feed_redated"):
                # the feed stamps every item with its build time (Nov 28, NBC 5), or a wire story with its last edit (Dec 22,
                # render 1139, WFAA's AP copy): the article page's date decides
                window = float(settings.since_hours or 14)
                if story.published is None or story.age_hours(now) > window:
                    report.skipped.append((story, UNDATED_TOO_OLD if undated else REDATED_TOO_OLD))
                    continue
            if cat == "other":
                from .filters import infer_category
                story.category = cat = infer_category(story)
                # Dec 3, render 479: KHOU's Supreme Court story passed the filter as "other" on its feed teaser and became crime
                # on its lead ("gun violence"): a Texas-wide story the lead makes a crime, a crash or a fire meets the same rule
                # as one whose teaser did. Dec 24, render 1226: asked before the day's cap, which once came first: CBS News
                # Texas's (AP) "3 killed, 3 injured in Texas after warehouse under construction collapses" (near Laredo) became
                # crime on its lead and was held as "daily cap for crime reached", which keeps a story for the next day's
                # render; another metro's crime is dropped for good, cap or no cap
                from .filters import statewide
                if story.extra.get("scope") == "texas" and cat in ("crime", "traffic", "food", "events", "breaking") \
                        and not statewide(story):
                    report.skipped.append((story, f"other-metro {cat}, not statewide"))
                    continue
                # Nov 24: NBC 5's "Affidavit: Dallas mother ambushed on her birthday by brother-in-law, nephew" named no crime
                # in its teaser; the lead ("shot and killed", "a murder charge") does, and the day's crime posts were used up
                if cap_reached(cat):
                    report.skipped.append((story, f"daily cap for {cat} reached"))
                    continue
        from .filters import unnamed_place
        which = unnamed_place(story.title, story.summary or "") if story.source_kind in ("rss", "video") else ""
        if which:
            # Dec 10, render 731: WFAA's "This North Texas stadium was named a host venue for the 2027 Concacaf Gold Cup" had
            # only its dek to go on (WFAA's page does not open to us), and the post would never have said which stadium.
            # Checked after the article lead was read, which may name it
            report.skipped.append((story, f"a teaser headline that keeps back which {which} it means, and nothing we can post "
                                          "names it"))
            continue
        if story.source_kind in ("rss", "video") and not story.official:
            from .filters import (explainer_of_posted, same_count_incident, same_fire, same_hit_and_run, same_incident,
                                  same_personnel_news, same_seat_news, same_verdict, same_vote_of_confidence, same_hire,
                                  same_signing, same_charged_person, same_school_move, same_theft, same_release,
                                  same_reaction, same_reelection_news, same_store_news, same_district_plan,
                                  same_rare_fatal_incident, same_rare_incident, same_honor, same_small_city_incident,
                                  same_injury, same_new_facility, same_charges_case, same_stranded_traveler,
                                  same_later_death, same_bb_gun_incident, same_band_trip, same_portal_entry, same_record_year,
                                  same_swearing_in, same_crash_murder_charge, same_holiday_child_shooting,
                                  same_hospital_crash)

            def _same_news(x: str, y: str) -> bool:
                return (same_personnel_news(x, story.summary or "", y) or same_seat_news(x, story.summary or "", y)
                        or explainer_of_posted(x, story.summary or "", y) or same_incident(x, story.summary or "", y)
                        or same_verdict(x, story.summary or "", y) or same_count_incident(x, story.summary or "", y)
                        or same_fire(x, story.summary or "", y) or same_hit_and_run(x, story.summary or "", y)
                        or same_vote_of_confidence(x, story.summary or "", y) or same_hire(x, story.summary or "", y)
                        or same_signing(x, story.summary or "", y) or same_charged_person(x, story.summary or "", y)
                        or same_school_move(x, story.summary or "", y)
                        or same_theft(x, story.summary or "", y)
                        or same_release(x, story.summary or "", y)
                        or same_reaction(x, story.summary or "", y)
                        or same_reelection_news(x, story.summary or "", y)
                        or same_store_news(x, story.summary or "", y)
                        or same_district_plan(x, story.summary or "", y)
                        or same_rare_fatal_incident(x, story.summary or "", y, story.url or "")   # one street-racing death told three times (render 636)
                        or same_rare_incident(x, story.summary or "", y)          # one Saginaw derailment, two videos (render 647)
                        or same_small_city_incident(x, story.summary or "", y)    # one White Settlement shooting, two outlets (render 793)
                        or same_injury(x, story.summary or "", y)                 # one Irving thumb fracture, two outlets (render 796)
                        or same_new_facility(x, y)                                # one burn unit opening, told again (Dec 16 check-in)
                        or same_charges_case(x, story.summary or "", y)           # one indictment, two outlets (render 1410)
                        or same_stranded_traveler(x, story.summary or "", y)      # one traveler stranded abroad, video and article (render 1425)
                        or same_later_death(x, story.summary or "", y)            # one girl's later death in the Forney fire, two outlets (render 1475)
                        or same_bb_gun_incident(x, story.summary or "", y)        # one BB-gun spree, two outlets (render 1477)
                        or same_band_trip(x, story.summary or "", y)              # one band's parade trip, three outlets (render 1477)
                        or same_portal_entry(x, story.summary or "", y)           # one player into the portal, two outlets (render 1488)
                        or same_record_year(x, story.summary or "", y)           # one year's heat record, two outlets (render 1514)
                        or same_swearing_in(x, story.summary or "", y)           # one judge's swearing-in, two stations (render 1520)
                        or same_crash_murder_charge(x, story.summary or "", y)  # one crash death charged as murder, two stations (render 1520)
                        or same_holiday_child_shooting(x, story.summary or "", y)  # one child shot as the year turned, two stations (render 1542)
                        or same_hospital_crash(x, story.summary or "", y)       # one car through a hospital's ER doors, three stations (render 1550)
                        or same_honor(x, story.summary or "", y))                 # one Hall of Fame vote, told again (render 672)
            twin = state.recent_title_like(story.title, now, hours=48, match=_same_news)
            twin = twin or next((d.story.title for d in drafts if _same_news(story.title, d.story.title)), None)
            # Dec 31, render 1499: two outlets' accounts of one large business fire, both new in one run, hours apart at most
            from .filters import SAME_BIG_FIRE_HOURS, same_big_fire
            twin = twin or next((d.story.title for d in drafts
                                 if abs(((story.published or now) - (d.story.published or now)).total_seconds())
                                 <= SAME_BIG_FIRE_HOURS * 3600
                                 and same_big_fire(story.title, story.summary or "", d.story.title,
                                                   (d.story.summary or "")[:300])), None)
            # a hire reported as expected is the same news when it is made official days later: Nov 30, render 399, NBC 5's
            # "Jeff Traylor named Baylor's coach after building a successful UTSA program" came 48 hours and six minutes after
            # WFAA's "Baylor football expected to hire UTSA head coach" went out. A signing is the same: Dec 1, render 437,
            # WFAA's "Shota Imanaga agrees to a $51 million, 3-year contract with the Texas Rangers, AP source says" came 48
            # hours and 24 minutes after ESPN's "Sources: Left-hander Imanaga, Rangers agree to 3-year contract" went out
            # Dec 8, render 675: an owner's backing of his coach, said again within the week, is the backing we posted
            # Dec 22, render 1156: the Arlington Report's write-up of the "Touched by Time" dedication passed the filter on its
            # feed dek, which names neither the work nor the ceremony; the lead the page gave names both
            # Dec 22, render 1162: an election called for a seat, told again the next day by another outlet, its district only in
            # the page's lead
            # Dec 24, render 1240: a House race won by five votes, told again that afternoon by another outlet, no district named
            # Dec 31, render 1488: a player's move to the transfer portal, reported as expected and then as made, is one piece of news
            from .filters import ceremony_told_again, same_backing, same_election_call, same_vote_margin
            twin = twin or state.recent_title_like(story.title, now, hours=24 * 7,
                                                   match=lambda x, y: same_hire(x, story.summary or "", y)
                                                   or same_signing(x, story.summary or "", y)
                                                   or same_release(x, story.summary or "", y)
                                                   or same_portal_entry(x, story.summary or "", y)
                                                   or same_honor(x, story.summary or "", y)
                                                   or same_backing(x, y)
                                                   or ceremony_told_again(x, story.summary or "", y)
                                                   or same_election_call(x, story.summary or "", y)
                                                   or same_vote_margin(x, story.summary or "", y))
            # Dec 8, render 650: another city's new coach introduced ten days after his hire went out is that hire again
            from .filters import same_introduced_hire
            twin = twin or state.recent_title_like(story.title, now, hours=INTRODUCED_HIRE_HOURS,
                                                   match=lambda x, y: same_introduced_hire(x, story.summary or "", y))
            # Dec 8, render 653: a window for applications posted when its date was announced is the same news the day it opens
            from .filters import same_window_opening
            open_day = (story.published or now).astimezone(settings.tz).date()
            twin = twin or state.recent_title_like(story.title, now, hours=WINDOW_OPENING_HOURS,
                                                   match=lambda x, y: same_window_opening(x, y, open_day))
            if not twin:
                from .filters import DEFERRED_MAX_AGE_HOURS, same_fatal_incident
                # one deadly incident, two outlets, hours apart (Nov 28, render 342: Arlington's fatal parking-lot shooting). The
                # hours are the outlets' own: Dec 21, render 1113, WFAA's "Man fatally shot during argument outside Fort Worth
                # home, police say", published three hours after FOX 4's "Man dead after two men pull guns during east Fort Worth
                # altercation, police say" went out and held overnight by the crime cap, was drafted 18 hours and 11 minutes
                # after that post. The window runs from 18 hours before the story came out, however long a cap held it
                age_h = min(max(0.0, (now - story.published).total_seconds() / 3600) if story.published else 0.0,
                            DEFERRED_MAX_AGE_HOURS)
                twin = state.recent_title_like(story.title, now, hours=FATAL_TWIN_HOURS + age_h,
                                               match=lambda x, y: same_fatal_incident(x, story.summary or "", y, story.url or ""))
                twin = twin or next((d.story.title for d in drafts if same_fatal_incident(story.title, "", d.story.title, story.url or "")), None)
            if not twin:
                from .filters import ONGOING_RE, same_fatal_incident as _sfi_ongoing
                if ONGOING_RE.search(f"{story.title} {story.summary or ''}"):
                    # "the search goes on" is a follow-up of an incident already posted, however many days back
                    twin = state.recent_title_like(story.title, now, hours=96,
                                                   match=lambda x, y: _sfi_ongoing(x, story.summary or "", y))
            if not twin:
                # Dec 15, render 888: WFAA's Monday "Suspect arrested after 2 people shot Friday in White Settlement", held a
                # day by the crime cap, came 48 hours and 7 minutes after NBC 5's Sunday post of the arrest: one arrest, told
                # again past the same-news window
                from .filters import same_small_city_arrest
                twin = state.recent_title_like(story.title, now, hours=SMALL_CITY_ARREST_HOURS,
                                               match=lambda x, y: same_small_city_arrest(x, story.summary or "", y))
            if not twin:
                # Dec 16, render 930: NBC 5's video of the Blue Mound Road crash ("Medellin is charged with murder") came 49 hours
                # after CBS's "Third DWI-related arrest leads to murder charge in Fort Worth after deadly head-on crash" went
                # out: one drunk driver charged with murder over a crash death, told again past the same-news window
                from .filters import same_dwi_murder
                twin = state.recent_title_like(story.title, now, hours=DWI_MURDER_HOURS,
                                               match=lambda x, y: same_dwi_murder(x, story.summary or "", y))
                twin = twin or next((d.story.title for d in drafts
                                     if same_dwi_murder(story.title, story.summary or "", d.story.title)), None)
            if not twin:
                # an incident its lead dates before our post on it (a weekday) is the one we posted, even days later
                from .filters import (incident_date, lead_day, same_dated_incident, same_fatal_incident as _sfi, same_named_incident,
                                      same_people)
                from .filters import same_outlet, same_outlet_subject
                published_local = (story.published or now).astimezone(settings.tz)
                inc_day = incident_date(story.summary or "", published_local)
                said_day = lead_day(story.summary or "", published_local)
                for info in (state.data.get("posted", {}) or {}).values():
                    if not (inc_day or said_day):
                        break
                    if not isinstance(info, dict):
                        continue
                    try:
                        at = datetime.fromisoformat(info.get("at", ""))
                    except Exception:
                        continue
                    age = (now - at).total_seconds() if at.tzinfo else -1
                    if not 0 <= age <= 72 * 3600:
                        continue
                    posted_day, posted_title = at.astimezone(settings.tz).date(), info.get("title", "")
                    # Dec 29, render 1423: a stabbing about DoorDash, one headline with a city and one without (same_named_incident)
                    if inc_day and inc_day <= posted_day and (_sfi(story.title, story.summary or "", posted_title)
                                                              or same_dated_incident(story.title, story.summary or "", posted_title)
                                                              or same_named_incident(story.title, story.summary or "", posted_title)):
                        twin = posted_title
                        break
                    # Dec 3, render 478: ESPN's "Cowboys' Jones commits to Schottenheimer for rest of season, not beyond" (lead:
                    # "Jones said ... on Wednesday morning") the morning after CBS's Wednesday post of the same remarks: what the
                    # same two people said or did on our post's day or before it is the news we posted
                    if said_day and said_day <= posted_day and age <= 48 * 3600 and same_people(story.title, story.summary or "", posted_title):
                        twin = posted_title
                        break
                    # Dec 26, render 1309: NBC 5's noon "Flock allows TX law enforcement agencies to use cams for free into '27"
                    # ("The company announced Tuesday ...") fifteen hours after NBC 5's "Future of Flock cameras in North Texas
                    # could become clearer in 2027" went out, whose lead was that extension: an outlet's story of the company its
                    # posted story named, dated on or before our post, is the news we posted
                    if said_day and said_day <= posted_day and age <= 48 * 3600 and same_outlet(info.get("source") or "", story.source) and \
                            same_outlet_subject(story.title, story.summary or "", posted_title):
                        twin = posted_title
                        break
                    # Dec 11, render 759: the AP's story of Jason Eck's introduction at TCU ("Eck said Thursday") the morning after
                    # ESPN's story of it went out on Thursday night: a coach introduced is news once, from whichever outlet
                    from .filters import same_introduction
                    if said_day and said_day <= posted_day and age <= 48 * 3600 and \
                            same_introduction(story.title, story.summary or "", posted_title):
                        twin = posted_title
                        break
                # Dec 27, render 1364: NBC 5's Sunday copy of the AP's "Cowboys star CeeDee Lamb lets his frustration known over
                # what he calls constant NFL fines" ("Lamb said ... Thursday") came 72 hours and 16 minutes after CBS's Thursday post
                # of the same remarks ("... frustrated over what he calls constant NFL fines"), past the three-day window above: a
                # story under our post's headline whose lead dates its news on or before our post's day is the news we posted,
                # for a week
                told = min(d for d in (inc_day, said_day) if d) if (inc_day or said_day) else None
                if not twin and told:
                    from .filters import same_story as _same_headline
                    for info in (state.data.get("posted", {}) or {}).values():
                        if not isinstance(info, dict):
                            continue
                        try:
                            at = datetime.fromisoformat(info.get("at", ""))
                        except Exception:
                            continue
                        age = (now - at).total_seconds() if at.tzinfo else -1
                        if 0 <= age <= DATED_TWIN_HOURS * 3600 and told <= at.astimezone(settings.tz).date() and \
                                _same_headline(story.title, info.get("title", "")):
                            twin = info.get("title", "")
                            break
            if not twin:
                # Dec 3, render 478: WFAA's article on the youth mentorship program drafted while WFAA's video of the same
                # interview waited for its 10:06 slot: one outlet's article and video of a story are one post
                # (Dec 23, render 1211: or that name the same person and a topic besides, read in the post's kept summary
                # line, for two days: WFAA's article on its police chief interview, held by the crime cap for the next morning)
                from .filters import same_outlet, same_outlet_report, same_outlet_story
                for info in (state.data.get("posted", {}) or {}).values():
                    if not isinstance(info, dict) or not same_outlet(info.get("source") or "", story.source) or \
                            info.get("kind") in (None, story.source_kind):
                        continue
                    try:
                        at = datetime.fromisoformat(info.get("at", ""))
                    except Exception:
                        continue
                    age = abs((now - at).total_seconds()) if at.tzinfo else None
                    if age is None:
                        continue
                    if (age <= 24 * 3600 and same_outlet_story(story.title, story.summary or "", info.get("title", ""))) or \
                            (age <= 48 * 3600 and same_outlet_report(story.title, story.summary or "", info.get("title", ""),
                                                                    info.get("summary") or info.get("lead") or "")):
                        twin = info.get("title", "")
                        break
                twin = twin or next((d.story.title for d in drafts if same_outlet(d.story.source, story.source)
                                     and d.story.source_kind != story.source_kind
                                     and (same_outlet_story(story.title, story.summary or "", d.story.title)
                                          or same_outlet_report(story.title, story.summary or "", d.story.title,
                                                                d.story.summary or ""))), None)
            if not twin:
                # Dec 5, render 542: the Texas Tribune's report of the House District 93 ruling ("North Texas House seat" in its
                # headline, the district in its link) was drafted the morning after FOX 4's report of it went out: one decision
                # on a numbered seat is one post
                from .filters import same_seat_decision
                for info in (state.data.get("posted", {}) or {}).values():
                    if not isinstance(info, dict):
                        continue
                    try:
                        at = datetime.fromisoformat(info.get("at", ""))
                    except Exception:
                        continue
                    if at.tzinfo and abs((now - at).total_seconds()) <= 72 * 3600 and same_seat_decision(
                            story.title, story.summary or "", info.get("title", ""), story.url or "", info.get("url", "")):
                        twin = info.get("title", "")
                        break
                twin = twin or next((d.story.title for d in drafts if same_seat_decision(
                    story.title, story.summary or "", d.story.title, story.url or "", d.story.url or "")), None)
            if not twin and cat == "sports":
                # Dec 5, render 549: AP's "No. 8 Texas Tech's collapse prevents a 2nd straight Big 12 title, but playoff spot
                # likely awaits" was drafted 50 minutes after ESPN's "McGuire touts Texas Tech for top-8 CFP seed after taking
                # Utah 'down to the wire'" went out: its headline names one team, the lead's score sentence the other. A game is
                # one post; a game the lead puts on a later day than the post went out is another game
                from .filters import game_day as _game_day, game_told_hours, same_game_told
                game_day = _game_day(story.summary or "", now.astimezone(settings.tz))
                for info in (state.data.get("posted", {}) or {}).values():
                    if not isinstance(info, dict) or info.get("category") != "sports":
                        continue
                    try:
                        at = datetime.fromisoformat(info.get("at", ""))
                    except Exception:
                        continue
                    # a day back, or six for a football game (render 1092: a troll of the opponent 25 hours after the result)
                    hours = game_told_hours(story.title, story.summary or "", story.url or "", info.get("title", ""),
                                            info.get("url", ""))
                    if not at.tzinfo or abs((now - at).total_seconds()) > hours * 3600:
                        continue
                    if game_day and at.astimezone(settings.tz).date() < game_day:
                        continue
                    # Jan 1, render 1516: or with the score sentence its caption gave ("The final minute of Missouri's 31-28 win
                    # over Baylor in the Texas Bowl was marred by a bench-clearing brawl ..."), when the headline was the brawl
                    if same_game_told(story.title, story.summary or "", info.get("title", "")) or (info.get("result") and
                            same_game_told(story.title, story.summary or "", f"{info.get('title', '')} {info['result']}")):
                        twin = info.get("title", "")
                        break
                from .state import posted_result
                twin = twin or next((d.story.title for d in drafts if (d.copy.category or d.story.category) == "sports"
                                     and (same_game_told(story.title, story.summary or "", d.story.title)
                                          or (posted_result(d.copy.caption, "sports") and same_game_told(
                                              story.title, story.summary or "",
                                              f"{d.story.title} {posted_result(d.copy.caption, 'sports')}")))), None)
            if twin:                  # the lead the article gave names the departure already posted ("Change in Leadership");
                report.skipped.append((story, f"same news already posted: {twin[:60]}"))   # Nov 24: a 160-character teaser
                continue               # skipped the check, so WFAA's copy of a story NBC 5's was skipped for went through
            # Dec 17, render 958: FOX 4's "Mansfield ISD approves plan to consolidate campuses amid $20M shortfall" was drafted
            # while the Fort Worth Report's "2 schools will close as Mansfield ISD addresses budget, enrollment issues" (the same
            # board vote, with the district's own photo of its buses) waited out a retry for a sharper card, and WFAA's version
            # waited in the pool behind it. The version the session held for a retry keeps its place: another outlet's version
            # of that news waits until the retry comes back. Breaking news never waits
            from .filters import same_story as _same_story
            held = None if story.is_urgent else state.pending_retry_like(
                story.title, now, RETRY_DUE_HOURS, match=lambda x, y: _same_story(x, y) or _same_news(x, y), story_id=story.id)
            if held:
                report.skipped.append((story, f"the same news as a draft held for a retry: {held[:60]}"))
                continue
        if story.source_kind == "rss" and story.official:
            # Dec 7, render 618: the City of Arlington's "Homicide Investigation - Report #2026-03400289" was drafted the morning
            # after NBC 5's "Man found shot, killed near Stovall Park in Arlington" went out: an official release about an
            # incident we posted, dated in its lead on or before our post's day, with nothing newer, is the news we posted
            from .filters import calendar_day, incident_date as _rel_day, same_released_incident
            rel_local = (story.published or now).astimezone(settings.tz)
            # Dec 10, render 723: a police release dates its incident by the calendar ("On December 9, 2026, at approximately
            # 2:10 a.m.") as often as by the weekday
            rel_day = _rel_day(story.summary or "", rel_local) or calendar_day(story.summary or "", rel_local)
            twin = None
            for info in ((state.data.get("posted", {}) or {}).values() if rel_day else ()):
                if not isinstance(info, dict):
                    continue
                try:
                    at = datetime.fromisoformat(info.get("at", ""))
                except Exception:
                    continue
                if not at.tzinfo or not -24 * 3600 <= (now - at).total_seconds() <= 72 * 3600:
                    continue
                if rel_day <= at.astimezone(settings.tz).date() and same_released_incident(story.title, story.summary or "",
                                                                                          info.get("title", "")):
                    twin = info.get("title", "")
                    break
            twin = twin or next((d.story.title for d in drafts
                                 if same_released_incident(story.title, story.summary or "", d.story.title)), None)
            if twin:
                report.skipped.append((story, f"same news already posted: {twin[:60]}"))
                continue
        copy, writer = write_copy(story, settings, now, force_template=story.source_kind == "submission")   # a viewer's words stay theirs
        if copy.skip:
            report.skipped.append((story, copy.skip_reason or "writer skipped"))
            continue
        final_cat = copy.category or "other"
        if final_cat != held_cat:
            # Nov 26, render 267: NBC 5's "Fort Worth prepared to provide emergency overflow shelter as cold settles in" passed
            # the weather checks under its feed category and came out of the writer as weather, three and a half hours after
            # FOX 4's forecast: the category the post goes out under is the one the day's rules count.
            # Dec 9, render 690: CBS News Texas's "North Texas to warm slightly ..." read as "other" on its teaser and became
            # weather on its article lead (above), so the writer's weather matched and nothing was checked again, 4 h 50 min
            # after WFAA's weather video: the holds ran under the teaser's category, and any change since then meets them again
            if cap_reached(final_cat):
                report.skipped.append((story, f"daily cap for {final_cat} reached"))
                continue
            if final_cat == "weather" and story.source_kind in ("rss", "video") and not story.is_urgent:
                if _nws_forecast_near(state, story, now):
                    report.skipped.append((story, f"the NWS forecast for Fort Worth went out at {_nws_forecast_near(state, story, now)}: "
                                                  "a station's everyday forecast is the same forecast"))
                    continue
                if _same_outlet_forecast(state, story, now):
                    report.skipped.append((story, "this outlet's forecast already went out in the last 12 hours"))
                    continue
                if _recent_weather_story(state, now):
                    report.skipped.append((story, "a weather story already went out in the last six hours"))
                    continue
                cycle_twin = _same_forecast_cycle(state, story)
                if cycle_twin:
                    report.skipped.append((story, f"a forecast made within six hours of the one posted: {cycle_twin[:60]}"))
                    continue
                day_twin = _same_day_forecast(state, story, settings.tz)
                if day_twin:
                    report.skipped.append((story, f"today's forecast already went out: {day_twin[:60]}"))
                    continue
                run_twin = _run_weather_twin(drafts)
                if run_twin:
                    report.skipped.append((story, f"a weather story already chosen this run: {run_twin[:60]}"))
                    continue
        if story.source_kind == "rss" and _stale_relative_time(state, story, copy.caption or "", now):
            report.skipped.append((story, "its caption says 'overnight' or 'this morning', but the event was first reported over 14 hours ago"))
            continue
        if story.source_kind == "rss" and (copy.category or "") == "weather":
            from .filters import past_forecast_day
            gone = past_forecast_day(copy.caption or "", now.astimezone(settings.tz))
            if gone:                   # Dec 3, render 474: "off to a cool and breezy start to Wednesday", posted Thursday
                report.skipped.append((story, f"a forecast written for {gone}, a day that has passed"))
                continue
            from .writer import spent_morning_start
            morning = spent_morning_start(copy.caption or "", now.astimezone(settings.tz))
            if morning:                # Dec 14, render 866: "Monday in North Texas is off to a chilly, windy start" at 2:43 pm
                report.skipped.append((story, f"a forecast written for this morning, going out after noon: {morning[:80]}"))
                continue
            from .writer import spent_day_headline
            day = spent_day_headline(copy.headline or story.title, now.astimezone(settings.tz))
            if day:                    # Dec 22, render 1174: "... storms possible in North Texas Tuesday ..." at 9:21 pm Tuesday
                report.skipped.append((story, f"a forecast headline for {day}, the day it would go out, rendered after 9 pm"))
                continue
        from .writer import drop_stale_weekdays, passed_window, shift_stale_month
        try:
            first_published = datetime.fromisoformat(str(story.extra.get("page_published"))) if story.extra.get("page_published") else None
        except ValueError:
            first_published = None
        undated = drop_stale_weekdays(copy.caption or "", now.astimezone(settings.tz), first_published)   # render 1183
        undated = shift_stale_month(undated, now.astimezone(settings.tz),
                                    story.published.astimezone(settings.tz) if story.published else None)
        from .writer import drop_passed_commute
        fresh = drop_passed_commute(undated, now.astimezone(settings.tz))
        if not fresh.strip():          # Dec 3, render 476: "... will become widespread during the morning commute." at 9:41 am
            report.skipped.append((story, "its only sentence looks ahead to a commute that is over"))
            continue
        undated = fresh
        if undated != (copy.caption or ""):            # Nov 30: "on Saturday morning" nine days after a Nov. 21 shootout
            copy = copy.model_copy(update={"caption": undated})
        window = passed_window(copy.caption or "", now.astimezone(settings.tz),
                               story.published.astimezone(settings.tz) if story.published else None)
        if window:                     # Nov 24: "will escort the remains ... between 6 and 7 a.m. Tuesday", drafted Tuesday at 1:42 pm
            report.skipped.append((story, f"its time window has passed: {window}"))
            continue
        from .checks import caption_problems
        problems = caption_problems(copy, story, writer=writer)
        if problems and writer != "template":        # a Claude caption the source does not support: use the source's own sentences
            log.warning("caption by %s failed the source check (%s); using the template writer", writer, problems[0])
            copy, writer = write_copy(story, settings, now, force_template=True)
            problems = [] if copy.skip else caption_problems(copy, story, writer=writer)
        if problems:
            report.skipped.append((story, "caption not supported by the source: " + problems[0]))
            continue
        from .filters import changed_condition
        changed = changed_condition(copy.caption or "", story, stories)
        if changed:                    # Dec 26, render 1311: WFAA "is in critical condition"; CBS Texas "now in stable condition"
            report.skipped.append((story, "another account of the incident says the condition has changed: " + changed[:160]))
            continue
        draft = PostDraft(story=story, copy=copy, writer=writer)
        n = len(drafts) + 1
        workdir = run_dir / f"{n:02d}-{slugify(story.title)}"
        link_mode = posting.get("news_photo_mode", "card") == "link"
        if story.extra.get("facebook_post_url"):   # submissions / sources that give us a public post: share it as a nested post
            draft.mode, draft.link = "share", story.extra["facebook_post_url"]
            workdir.mkdir(parents=True, exist_ok=True)
        elif story.source_kind == "submission" and story.extra.get("video_path") and Path(story.extra["video_path"]).exists():   # a viewer photo falls through to the photo path
            workdir.mkdir(parents=True, exist_ok=True)       # the clip itself is the post: cycle.sh hosts it, the publisher posts it
            import shutil
            draft.video_path = Path(shutil.copyfile(story.extra["video_path"], workdir / "clip.mp4"))
            draft.mode = "video"
        elif (story.source_kind in ("reddit", "video") and not story.extra.get("text_card")) or \
                (story.source_kind == "rss" and link_mode and (story.image_policy == "none" or not story.image_url)):
            draft.mode, draft.link = "link", story.url     # a YouTube link: Facebook renders the channel's video, playable, credited
            workdir.mkdir(parents=True, exist_ok=True)
        else:
            draft.mode = "photo"
            try:
                draft.image = plan_image(draft, settings, state, workdir, exclude_photos=used_photos)
                if draft.image is None:
                    workdir.mkdir(parents=True, exist_ok=True)
                    draft.mode, draft.link = ("link", story.url) if story.url else ("text", None)
                if draft.image and draft.image.photo_id:
                    used_photos.add(draft.image.photo_id)
                if draft.image and draft.image.provider in ("card", "placeholder") and story.source_kind == "event":
                    report.skipped.append((story, "event listing without its own picture"))
                    draft = None
                if draft is None:
                    continue
                if draft.image and draft.image.provider in ("card", "placeholder") and story.url and \
                        (story.source_kind == "rss" or story.extra.get("text_card")):
                    if posting.get("link_when_no_photo", False) and not story.extra.get("text_card"):
                        # the article's own photo appears through Facebook's link preview (the outlet's image, no copy made)
                        draft.image, draft.story_path, draft.mode, draft.link = None, None, "link", story.url
                        report.notes.append(f"link post (outlet's own photo in the preview): {story.title[:60]}")
                    elif draft.image.provider == "card" and (story.is_urgent or (copy.category or "other") in TEXT_CARD_CATEGORIES
                                                              and (story.extra.get("scope") != "national" or _national_result(story.title))):
                        # hard news with no licensed picture of it still goes out, as a text card: an original post with
                        # nothing to mismatch (a fan's death at the stadium must not wait for a photo that cannot exist)
                        report.notes.append(f"text card (no licensed picture of the subject): {story.title[:60]}")
                    else:
                        # the owner wants original posts only: a link preview reads as a post inside a post. No picture
                        # of the subject, no post.
                        report.skipped.append((story, "no picture of the subject that we may use"))
                        continue
                if draft.image and draft.image.provider in ("card", "placeholder") and story.source_kind == "culture":
                    # Dec 1, render 429: a calendar moment is its picture ("The Stockyards in December is a whole vibe" with
                    # the Stockyards at Christmas); with no picture of the moment there is nothing to post, never a text card
                    report.skipped.append((story, "no picture of the moment that we may use"))
                    continue
                stories_cfg = settings.brand.get("stories", {}) or {}
                if draft.image and stories_cfg.get("enabled", True) and Path(draft.image.path).exists():
                    try:
                        from .images.card import render_story
                        card_cfg = settings.brand.get("card", {}) or {}
                        logo = settings.root / str(card_cfg.get("logo") or settings.brand.get("logo") or "assets/logo.png")
                        draft.story_path = render_story(Path(draft.image.path), workdir / "story.jpg", brand=settings.brand,
                                                        fonts_dir=settings.fonts_dir, logo=logo)
                    except Exception as exc:
                        log.warning("story image failed for %s: %s", story.title[:60], exc)
                crime_cfg = settings.brand.get("crime", {}) or {}
                if copy.category == "crime" and draft.image and draft.image.provider == "source" and crime_cfg.get("disclaimer"):
                    draft.copy = copy.model_copy(update={"first_comment": copy.first_comment.rstrip() + "\n" + crime_cfg["disclaimer"]})
            except Exception as exc:
                log.warning("image pipeline failed for %s: %s", story.title[:60], exc)
                draft.mode, draft.link = "link", story.url
            if story.extra.get("text_card") and (draft.mode != "photo" or draft.image is None):
                # a spent video share never comes back as a link post (render 1041)
                report.skipped.append((story, "video share used (a few a day, one a run), and no text card could be made"))
                continue
            if story.source_kind == "nws_alert" and posting.get("weather_radar_video", False) and story.extra.get("radar_loop") and not settings.offline:
                try:
                    from . import http
                    gif = http.download(story.extra["radar_loop"], workdir / "radar_loop.gif", headers={"User-Agent": settings.nws_user_agent})
                    mp4 = gif_to_mp4(gif, workdir / "radar.mp4")
                    if mp4:
                        draft.video_path, draft.mode = mp4, "video"
                except Exception as exc:
                    log.warning("radar video failed: %s", exc)
        if drafts:  # space multiple posts out instead of dropping them at the same minute
            draft.scheduled_at = now + min_gap * len(drafts)
        sponsor = settings.brand.get("sponsor", {}) or {}
        if sponsor.get("enabled") and sponsor.get("line") and (state.total_posts + len(drafts) + 1) % max(1, int(sponsor.get("every_n_posts", 5))) == 0:
            draft.sponsor_line = sponsor["line"]
        drafts.append(draft)
        # the shares are spent by drafts, never by candidates that failed on the way (a Dallas story with no picture must not
        # use up the DFW share for the NBC 5 forecast behind it)
        if story.source_kind == "video" and not story.extra.get("text_card"):
            videos_day_left -= 1
        if story.source_kind == "submission":
            clips_day_left -= 1
        if story.extra.get("scope", "local") != "local" and not story.is_urgent:
            non_local_left -= 1
            non_local_day_left -= 1
            if story.extra.get("scope") == "national":
                national_day_left -= 1
    drafts = _one_weather_story_per_run(drafts, report, now, min_gap, run_dir)

    # 4. publish + remember
    publisher = get_publisher(publisher_label, settings, run_dir)
    for draft in drafts:
        result = publisher.publish(draft)
        report.drafts.append(draft)
        report.results.append(result)
        if result.ok:
            state.record(draft, result, now, day)
        log.info("%s %s -> %s", "posted" if result.ok else "FAILED", draft.story.title[:60], result.detail)
    if publisher.name == "dryrun":
        state.path = run_dir / "state-after-dry-run.json"  # never let a dry run pollute the real memory
    state.prune(now)
    state.save()
    write_report(report, settings)
    return report


def _rel(path: Path | None, root: Path) -> str | None:
    if path is None:
        return None
    try:
        return str(Path(path).resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


# Every story the filters dropped goes in report.json (up to a bound), with the total. Dec 28, render 1382: at 600 the list was full
# before it reached the last sources, so the Fort Worth police releases never showed in a Dec 27 report, and a month-old release
# looked new the morning the list happened to reach it. The reviewing session compares drops run to run; it needs them all.
REPORT_DROPS = 2000


def write_report(report: RunReport, settings: Settings) -> None:
    rows = []
    for draft, result in zip(report.drafts, report.results):
        rows.append({
            "title": draft.story.title, "source": draft.story.source, "kind": draft.story.source_kind, "category": draft.copy.category,
            "mode": draft.mode, "writer": draft.writer, "score": draft.story.score, "ok": result.ok, "publisher": result.publisher,
            "post_id": result.post_id, "post_url": result.url, "detail": result.detail,
            "scheduled_at": draft.scheduled_at.isoformat() if draft.scheduled_at else None,
            "image": _rel(draft.image.path if draft.image else None, settings.root),
        })
    data = {
        "started": report.started.isoformat(), "candidates": report.candidates, "posts": rows,
        "skipped_by_writer": [{"title": s.title, "reason": r, "id": s.id, "source": s.source, "url": s.url,
                               "published": s.published.isoformat() if s.published else None}
                              for s, r in report.skipped],          # source + url: the reviewing session can look the story up
        "dropped": [{"title": s.title, "source": s.source, "reason": r} for s, r in report.dropped[:REPORT_DROPS]],
        "dropped_total": len(report.dropped),
        # every story that passed the filters, best first: a TCU result that waits behind three drafts is visible to the review
        "waiting": [{"title": s.title, "source": s.source, "id": s.id, "category": s.category, "score": round(float(getattr(s, "score", 0) or 0), 4),
                     "scope": s.extra.get("scope", "local"), "published": s.published.isoformat() if s.published else None}
                    for s in report.ranked[:60] if s.id not in {d.story.id for d in report.drafts}],
        "notes": report.notes,
    }
    (report.run_dir / "report.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_preview(report, settings)


def write_preview(report: RunReport, settings: Settings) -> Path:
    """A Facebook-feed-looking HTML page of this run's posts, for eyeballing before you go live."""
    b = settings.brand
    cards = []
    for draft, result in zip(report.drafts, report.results):
        img = ""
        if draft.image:
            rel = Path(draft.image.path).relative_to(report.run_dir).as_posix()
            img = f'<img src="{html.escape(rel)}" alt="">'
        elif draft.mode == "share":
            img = f'<div class="linkbox">🔁 Shared post: Facebook renders the original post nested inside ours<br><small>{html.escape(draft.link or "")}</small></div>'
        elif draft.mode == "link":
            img = f'<div class="linkbox">🔗 Link post: Facebook will render the outlet\'s own preview photo<br><small>{html.escape(draft.link or "")}</small></div>'
        when = draft.scheduled_at.astimezone(settings.tz).strftime("%b %d, %I:%M %p") if draft.scheduled_at else "Just now"
        status = "✅ " + html.escape(result.detail) if result.ok else "❌ " + html.escape(result.detail)
        cards.append(f"""
<article class="post">
  <header><div class="avatar">{html.escape(b.get('short_name', 'FTW'))[:3]}</div>
    <div><b>{html.escape(b.get('page_name', ''))}</b><br><small>{when} · 🌎 · {html.escape(draft.copy.category)} · {html.escape(draft.writer)} writer</small></div></header>
  <pre class="caption">{html.escape(draft.caption_text())}</pre>
  {img}
  <div class="meta">👍 ❤️ 😮 &nbsp; <span>{status}</span></div>
  <div class="comment"><div class="avatar small">{html.escape(b.get('short_name', 'FTW'))[:3]}</div><pre>{html.escape(draft.first_comment_text())}</pre></div>
  <details><summary>story + scoring</summary><pre>{html.escape(json.dumps({
      'source': draft.story.source, 'kind': draft.story.source_kind, 'score': draft.story.score, 'relevance': draft.story.relevance,
      'url': draft.story.url, 'image_license': draft.image.license if draft.image else None, 'image_credit': draft.image.credit if draft.image else None,
  }, indent=2, ensure_ascii=False))}</pre></details>
</article>""")
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in report.notes)
    skipped = "".join(f"<li><b>{html.escape(s.title[:90])}</b> — {html.escape(r)}</li>" for s, r in report.skipped)
    dropped = "".join(f"<li>{html.escape(s.title[:90])} <small>({html.escape(s.source)}: {html.escape(r)})</small></li>" for s, r in report.dropped[:60])
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(b.get('page_name', 'FTWorthTv'))} preview</title>
<style>
:root{{--bg:#f0f2f5;--card:#fff;--text:#050505;--muted:#65676b;--accent:{b.get('colors', {}).get('accent', '#F2B134')}}}
@media (prefers-color-scheme:dark){{:root{{--bg:#18191a;--card:#242526;--text:#e4e6eb;--muted:#b0b3b8}}}}
body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.4 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif}}
main{{max-width:560px;margin:0 auto;padding:16px}}
.post{{background:var(--card);border-radius:10px;box-shadow:0 1px 2px rgba(0,0,0,.2);margin:0 0 20px;overflow:hidden}}
header{{display:flex;gap:10px;align-items:center;padding:12px 16px}}
.avatar{{width:40px;height:40px;border-radius:50%;background:var(--accent);color:#14182B;font-weight:800;display:flex;align-items:center;justify-content:center;flex:none;font-size:13px}}
.avatar.small{{width:28px;height:28px;font-size:10px}}
pre{{white-space:pre-wrap;font:inherit;margin:0}}
.caption{{padding:0 16px 12px}}
img{{display:block;width:100%}}
.linkbox{{margin:0 16px 12px;padding:16px;border:1px solid #ccd0d5;border-radius:8px;color:var(--muted)}}
.meta{{padding:10px 16px;color:var(--muted);border-top:1px solid rgba(0,0,0,.08);display:flex;justify-content:space-between;gap:12px}}
.comment{{display:flex;gap:8px;padding:8px 16px 14px}}
.comment pre{{background:var(--bg);border-radius:16px;padding:8px 12px;flex:1}}
details{{padding:0 16px 14px;color:var(--muted)}} summary{{cursor:pointer}}
h1{{font-size:18px}} ul{{color:var(--muted);font-size:13px}} small{{color:var(--muted)}}
</style></head><body><main>
<h1>{html.escape(b.get('page_name', ''))} — run {html.escape(report.run_dir.name)}</h1>
<p><small>{report.candidates} candidates · {len(report.drafts)} post(s) · publisher: {html.escape(report.results[0].publisher if report.results else settings.publisher)}</small></p>
{''.join(cards) or '<p>No posts this run.</p>'}
{f'<h3>Notes</h3><ul>{notes}</ul>' if notes else ''}
{f'<h3>Skipped by the writer</h3><ul>{skipped}</ul>' if skipped else ''}
{f'<h3>Filtered out ({len(report.dropped)})</h3><ul>{dropped}</ul>' if dropped else ''}
</main></body></html>"""
    out = report.run_dir / "preview.html"
    out.write_text(page, encoding="utf-8")
    latest = settings.out_dir / "latest-preview.html"
    latest.write_text(page.replace('src="', f'src="runs/{report.run_dir.name}/'), encoding="utf-8")
    return out


def _recent_weather_story(state, now, hours: float = 6) -> bool:
    """Nov 25: CBS News Texas's freeze warning went out at 6:20, and CBS Texas's YouTube "Freezing temps hit parts of North
    Texas" was drafted for 7:35: one outlet's weather story is the morning's weather story, whoever else tells it. The NWS
    forecast and alerts are their own posts."""
    from datetime import datetime as _dt, timezone as _tz
    for info in (state.data.get("posted", {}) or {}).values():
        if info.get("category") != "weather" or info.get("kind") not in ("rss", "video"):
            continue
        try:
            at = _dt.fromisoformat(str(info.get("at", "")))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=_tz.utc)
        if abs((now - at).total_seconds()) <= hours * 3600:
            return True
    return False


# Dec 15, render 884: one run drafted FOX 4's "Dallas Weather: Sunshine returns today, 'Cedar Fever' flares up ahead of another
# cold front" for 7:43 (a text card) and CBS News Texas's "Cool and sunny Tuesday for North Texas ahead of a gusty Wednesday" for
# 8:33 (downtown Fort Worth under a clear sky): the weather holds above read only what had gone out before the run, so two
# stations' forecasts for the same day were drafted side by side, and the session kept CBS's by hand. One station's weather
# story is the run's weather story, as it is the morning's; the one with a picture of the day goes out over a text card
def _station_weather(draft) -> bool:
    """A station's or paper's everyday weather story (by the category it goes out under), not an alert."""
    return ((draft.copy.category or draft.story.category) == "weather" and draft.story.source_kind in ("rss", "video")
            and not draft.story.is_urgent)


def _pictured(draft) -> bool:
    return bool(draft.mode == "photo" and draft.image is not None and draft.image.provider not in ("card", "placeholder"))


def _run_weather_twin(drafts) -> str:
    """The title of this run's weather story once it has a picture: no later weather story can do better, so none is drafted."""
    return next((d.story.title for d in drafts if _station_weather(d) and _pictured(d)), "")


def _one_weather_story_per_run(drafts: list, report, now, min_gap, run_dir: Path) -> list:
    """Keep one of the run's weather stories (the first with a picture, else the first), drop the others with their folders
    (the session's queue reads every folder) and space what is left again."""
    weather = [d for d in drafts if _station_weather(d)]
    if len(weather) < 2:
        return drafts
    import shutil
    keep = next((d for d in weather if _pictured(d)), weather[0])
    kept = []
    for d in drafts:
        if d is keep or not _station_weather(d):
            kept.append(d)
            continue
        report.skipped.append((d.story, f"a weather story already chosen this run: {keep.story.title[:60]}"))
        folder = d.image.path.parent if d.image else next(
            (p for p in sorted(Path(run_dir).glob(f"*-{slugify(d.story.title)}")) if p.is_dir()), None)
        if folder is not None and folder.is_dir() and folder.resolve().parent == Path(run_dir).resolve():
            shutil.rmtree(folder, ignore_errors=True)
    for i, d in enumerate(kept):
        d.scheduled_at = now + min_gap * i if i else None
    return kept


def _tried_recently(state, story, now, tz) -> str | None:
    """Nov 27, render 308: the same eight stories with no picture we may use and four headline-only items took all twelve
    writer slots four runs running, and NBC 5's Weatherford aerospace-plant fire, ranked thirteenth, was never written. A
    story the writer tried and could not use gives its slot to another story and is tried again RETRY_HOURS later."""
    if story.is_urgent:
        return None
    info = state.tried(story.id)
    if not info:
        return None
    try:
        at = datetime.fromisoformat(str(info.get("at", "")))
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if timedelta(0) <= now - at < timedelta(hours=RETRY_DUE_HOURS):
        return f"tried at {at.astimezone(tz).strftime('%H:%M')} ({info.get('reason', '')}): tried again after {RETRY_HOURS} hours"
    return None


# Dec 6, render 580: CBS News Texas's "North Texas gets a cooler, windy Sunday" (clearing skies, highs in the mid-60s, a dry
# week ahead) was drafted for 8:13, 25 minutes after the NWS forecast for Fort Worth ("Sunny and a high of 66"). A station's
# everyday forecast is the morning's forecast already posted; storms, a watch or a warning, a freeze or record heat are news.
_WEATHER_HAZARD_RE = re.compile(r"\b(?:warnings?|advisor(?:y|ies)|severe|storms?(?! team)|thunder\w*|tornado(?:es)?|hail|"
                                r"flood\w*|freez\w*|frost|ice|icy|sleet|snow\w*|wintry|winter weather|heat|record|fire weather|"
                                r"red flag|blizzard|damaging|weather (?:alert |impact |aware )?days?|(?:tornado|flood|winter storm|"
                                r"fire weather|freeze|frost) watch(?:es)?)\b", re.I)
# Dec 29, render 1416: CBS Texas's YouTube "North Texas sees freezing mornings as afternoons warm into 60s ahead of New Year's
# Eve" ("Temperatures will continue to warm and will reach the 70s by New Year's Eve"), made at 6:56 am, was drafted for 9:21
# beside the 8:06 NWS forecast ("Mostly cloudy and a high of 58 in Fort Worth today"): "freezing" read as a freeze, which is news
# of its own. Cold mornings in a forecast whose headline warms the afternoons are the season's everyday weather; a freeze
# tonight, a hard freeze, freezing rain or a freeze warning are still news
_COLD_MORNINGS_RE = re.compile(r"\b(?:freezing|frost|sub-?freezing|below[- ]freezing)\s+(?:mornings?|starts?|lows?|nights?)\b", re.I)
_WARMING_RE = re.compile(r"\bwarm(?:s|ing)?\s+(?:up|into|to|back)\b|\bwarm-?ups?\b|"
                         r"\bwarming\b(?!\s+(?:centers?|centres?|stations?|shelters?|sites?|locations?|spaces?))|\bwarmer\b|\bmilder\b",
                         re.I)


def weather_hazard(text: str) -> bool:
    """Does a station's weather story name a hazard (storms, a watch or a warning, a freeze, record heat)? The cold mornings of a
    warming forecast ("freezing mornings as afternoons warm into 60s") are no freeze (render 1416)."""
    hits = list(_WEATHER_HAZARD_RE.finditer(text or ""))
    if not hits:
        return False
    if not _WARMING_RE.search(text or ""):
        return True
    mornings = [m.span() for m in _COLD_MORNINGS_RE.finditer(text or "")]
    return any(not any(a <= h.start() < b for a, b in mornings) for h in hits)


# Dec 13, render 842: FOX 4's "Rain, thunderstorms Sunday ahead of freezing temperatures in North Texas" went out at 12:55
# ("... before even colder temperatures settle into the region"), and by evening WFAA's "Light sleet, snow possible for parts of
# North Texas overnight Sunday, Monday morning" and CBS's "Snow flurries possible for North Texas overnight" were held as the
# same forecast. The same words as above, by the kind of weather they name: a forecast naming a kind the posted one did not
# (snow after thunderstorms, a warning after a forecast) is the next forecast.
_HAZARD_KINDS = {
    "storm": re.compile(r"\b(?:severe|(?<!winter )storms?(?! team)|thunder\w*|tornado(?:es)?|hail|damaging)\b", re.I),
    "flood": re.compile(r"\bflood\w*", re.I),
    "freeze": re.compile(r"\b(?:freez\w*|frost\w*)", re.I),
    "winter": re.compile(r"\b(?:ice|icy|sleet|snow\w*|flurr(?:y|ies)|wintry|winter (?:weather|storms?)|blizzards?|"
                         r"freezing (?:rain|drizzle))\b", re.I),
    "heat": re.compile(r"\bheat\b", re.I),
    "record": re.compile(r"\brecords?\b", re.I),
    "fire": re.compile(r"\b(?:fire weather|red flag)\b", re.I),
    "alert": re.compile(r"\b(?:warnings?|advisor(?:y|ies)|(?:tornado|flood|winter storm|fire weather|freeze|frost) watch(?:es)?|"
                        r"weather (?:alert |impact |aware )?days?)\b", re.I),
}


def hazard_kinds(text: str) -> set[str]:
    """The kinds of weather a forecast headline names: {'storm', 'freeze'} for "Rain, thunderstorms Sunday ahead of freezing
    temperatures", {'winter'} for "Snow flurries possible overnight", none for an everyday forecast."""
    return {kind for kind, rx in _HAZARD_KINDS.items() if rx.search(text or "")}


# Dec 14, render 869: a shelter opening, a closure, a delayed start, a cancellation, a postponement or an outage is what
# the weather made people do, not a forecast of it (images/subject.py: weather_response, which the picture follows too)


def _nws_forecast_near(state, story, now, hours: float = 6) -> str:
    """The NWS forecast post for Fort Worth within `hours` of now (gone out or scheduled ahead), when the station story is an
    everyday forecast: no hazard in its title or lead. Returns the posted forecast's local time ('07:48'), or ''.
    Dec 12, render 799: WFAA's YouTube "Cooler temperatures and rain expected for DFW this weekend", made at 12:59, was held at
    14:42 and drafted at 15:12, six hours and six minutes after the 09:06 NWS forecast went out. As for two stations' forecasts
    (render 306), what counts is when the forecast was made, not only when the feed brought it: a station forecast published
    within `hours` of the NWS post is the same forecast however late a render reaches it."""
    from datetime import datetime as _dt, timezone as _tz
    if weather_hazard(f"{story.title or ''} {story.summary or ''}") or weather_response(story.title):
        return ""                            # a shelter or a closure is no forecast (render 869)
    pub = story.published
    if pub is not None and pub.tzinfo is None:
        pub = pub.replace(tzinfo=_tz.utc)
    for info in (state.data.get("posted", {}) or {}).values():
        if not isinstance(info, dict) or info.get("kind") != "nws_forecast":
            continue
        try:
            at = _dt.fromisoformat(str(info.get("at", "")))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=_tz.utc)
        if abs((now - at).total_seconds()) <= hours * 3600:
            return at.strftime("%H:%M")
        if pub is not None and abs((pub - at).total_seconds()) <= hours * 3600:
            return at.strftime("%H:%M")          # made the same morning, reaching a render after the hold (render 799)
    return ""


def _same_forecast_cycle(state, story, hours: float = 6) -> str:
    """Nov 27, render 306: WFAA's "Sunny and warmer to start the weekend, but a cold front brings cooler, windy Sunday" went
    out at 6:22, and NBC 5's YouTube "Forecast video shows warmer temps and strong winds in North Texas", published at 7:29,
    was drafted for 12:49 once the six-hour hold had passed. A forecast made within six hours of the one posted is the same
    forecast however late it reaches us: what counts is when the forecast was made, not when the feed brought it. Returns the
    posted forecast's title.
    Dec 13, render 842: unless its headline names a kind of weather the posted headline did not. Snow and sleet overnight,
    reported at 5 and 6 pm, are not the 12:55 forecast of rain and thunderstorms ahead of colder temperatures."""
    from datetime import datetime as _dt, timezone as _tz
    if not story.published or weather_response(story.title):
        return ""                            # a shelter or a closure is no forecast (render 869)
    pub = story.published if story.published.tzinfo else story.published.replace(tzinfo=_tz.utc)
    kinds = hazard_kinds(story.title or "")
    for info in (state.data.get("posted", {}) or {}).values():
        if info.get("category") != "weather" or info.get("kind") not in ("rss", "video"):
            continue
        try:
            at = _dt.fromisoformat(str(info.get("at", "")))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=_tz.utc)
        if abs((pub - at).total_seconds()) <= hours * 3600:
            if kinds - hazard_kinds(str(info.get("title") or "")):
                continue                     # it names weather the posted forecast did not: the next forecast (render 842)
            return str(info.get("title") or "a forecast")
    return ""


# Dec 16, render 931: CBS News Texas's "A sunny, windy Wednesday for North Texas is in store" went out at 6:29 ("abundant
# sunshine and compressional heating ahead of an approaching cold front"), and WFAA's YouTube "DFW Weather: Windy conditions
# today, with a cold front heading into town", made at 12:35, six hours and six minutes later, was drafted for 13:46 as a
# link. A forecast for today, once today's forecast has gone out, is that forecast again whenever in the day it was made.
_FORECAST_HEAD_RE = re.compile(r"^[\w .'-]{0,30}\bweather\s*:|\bforecasts?\b|^(?:an?\s+)?(?:sunny|windy|cloudy|partly cloudy|"
                               r"breezy|gusty|warm(?:er)?|cool(?:er)?|cold(?:er)?|chilly|mild|dry|wet|rainy|foggy|hot|humid|"
                               r"pleasant|gr[ae]y|soggy|stormy|clear|calm|crisp|frosty|seasonable)\b", re.I)
_TODAY_RE = re.compile(r"\b(?:today|this (?:morning|afternoon|evening))\b", re.I)
_LOOK_AHEAD_RE = re.compile(r"\b(?:tomorrow|tonight|overnight|weekend|weeks?|next|days|\d+-day|seven-day|extended|holidays?|"
                            r"christmas|thanksgiving|new year'?s?|later|rest of)\b", re.I)
_DAY_WEATHER_EXTRA = {"rain": re.compile(r"\b(?:rain\w*|showers?|drizzle|precip\w*)\b", re.I),
                      "fire": re.compile(r"\b(?:fire (?:danger|risk)|wildfires?|grass ?fires?|burn bans?)\b", re.I)}
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_FORECASTISH_RE = re.compile(r"\b(?:expected|possible|likely|chances?|threat(?:en)?s?|in the cards|in store|on tap|ahead|coming|"
                             r"returns?|arriv\w*|approach\w*|brings?|moves? in|outlook|warnings?|watch(?:es)?|advisor(?:y|ies)|"
                             r"tonight|tomorrow|this week(?:end)?)\b", re.I)


def _day_weather_kinds(title: str) -> set[str]:
    """The kinds of weather a headline names, counting rain and fire danger as well: a dry morning forecast does not
    tell of rain moving in this afternoon."""
    return hazard_kinds(title) | {kind for kind, rx in _DAY_WEATHER_EXTRA.items() if rx.search(title or "")}


def forecast_for_today_only(title: str, day) -> bool:
    """A forecast headline about `day` alone: labelled as weather or a forecast, or led by the conditions ("A sunny, windy
    Wednesday ..."), naming today (today, this afternoon, the weekday) and nothing later (tonight, tomorrow, another weekday,
    the weekend, the week)."""
    title = title or ""
    if not _FORECAST_HEAD_RE.search(title) or weather_response(title):
        return False
    today = _WEEKDAYS[day.weekday()]
    words = set(re.findall(r"[a-z]+", title.lower()))
    if not (_TODAY_RE.search(title) or today in words):
        return False
    return not (_LOOK_AHEAD_RE.search(title) or any(w in words for w in _WEEKDAYS if w != today))


def _same_day_forecast(state, story, tz) -> str:
    """The forecast that went out (or is scheduled) the day `story` was made, when `story` is an everyday forecast (no hazard
    in its title or lead) for that day alone, naming no rain or fire danger the posted headline did not (render 931). Returns
    the posted forecast's title, or ''. A forecast that looks ahead (tonight, tomorrow, the weekend) is the next forecast."""
    from datetime import datetime as _dt, timezone as _tz
    if not story.published or weather_hazard(f"{story.title or ''} {story.summary or ''}"):
        return ""                            # an everyday forecast only: a storm day's updates meet the six-hour holds
    pub = story.published if story.published.tzinfo else story.published.replace(tzinfo=_tz.utc)
    day = pub.astimezone(tz)
    if not forecast_for_today_only(story.title, day):
        return ""
    kinds = _day_weather_kinds(story.title)
    for info in (state.data.get("posted", {}) or {}).values():
        if not isinstance(info, dict):
            continue
        title = str(info.get("title") or "")
        if info.get("kind") != "nws_forecast":
            if info.get("category") != "weather" or info.get("kind") not in ("rss", "video") or weather_response(title):
                continue
            if not (_FORECAST_HEAD_RE.search(title) or (hazard_kinds(title) and _FORECASTISH_RE.search(title))):
                continue                     # a feature ("Dallas Marathon runners enjoy warm weather"), a flood-damage study
        try:
            at = _dt.fromisoformat(str(info.get("at", "")))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=_tz.utc)
        if at.astimezone(tz).date() != day.date() or kinds - _day_weather_kinds(title):
            continue
        return title or "today's forecast"
    return ""


def _same_outlet_forecast(state, story, now) -> bool:
    """Nov 23: WFAA's 'Possible Frost and Freeze for North Texas This Week' went out at 6:47 and WFAA's 'Chilly temperatures
    to start the week, here's your Thanksgiving forecast' was drafted for 7:12: one outlet's forecast is one post a morning."""
    from datetime import datetime as _dt, timezone as _tz
    from .filters import same_outlet
    if weather_response(story.title):
        return False                         # the outlet's shelter or closure story is no second forecast (render 869)
    for info in (state.data.get("posted", {}) or {}).values():
        if info.get("category") != "weather" or not same_outlet(info.get("source") or "", story.source):
            continue
        try:
            at = _dt.fromisoformat(str(info.get("at", "")))
        except ValueError:
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=_tz.utc)
        if abs((now - at).total_seconds()) <= 12 * 3600:
            return True
    return False


def _national_result(title: str) -> bool:
    """A national story goes out as a text card only when it is a result ("Chiefs win Super Bowl LXI"): Nov 23, Variety's
    "Super Bowl 2027 and Jay-Z Halftime Show to Screen in Imax Theaters" drafted as a sports text card."""
    from .images.subject import happened
    head = re.split(r"\b(?:after|as|when|while|following|before)\b", title or "", maxsplit=1, flags=re.I)[0]
    return happened(head)     # Nov 23: "Taylor Swift Shares the Sweetest Moment With Her Niece After Travis Kelce Scores ..." is gossip


def behind_pace(state: State, day: str, local: datetime, posting: dict) -> bool:
    """Dec 8 morning check-in: Dec 5, 6 and 7 ended at 14, 17 and 19 posts (the page runs 20 a day). The overnight backlog
    drains from 6 am and uses up the day's community, crime and culture posts by noon; on Dec 7, after the 8:55 pm toll-roads
    post, the Fort Worth Report's "James L. West announces 110-acre campus, new HQ in west Fort Worth", WFAA's dark-web meth
    sentence for a Fort Worth woman and CBS's QR-code parking scam downtown waited on those caps until the window closed.
    A day is behind its pace when its posts (out and scheduled) are fewer than the daily count's share of the posting window
    (6 am to the last post time) gone by. Once the window has closed, a draft goes out the next morning, under that day's caps."""
    cap = int(posting.get("daily_cap", 20))
    opens = local.replace(hour=6, minute=0, second=0, microsecond=0)
    last_h, last_m = (int(x) for x in str(posting.get("last_post_local", "22:30")).split(":"))
    closes = local.replace(hour=last_h, minute=last_m, second=0, microsecond=0)
    if not opens < local < closes:
        return False
    return state.posts_on(day) < cap * (local - opens) / (closes - opens)


def quiet_feed(state: State, now: datetime, minutes: float = 90.0) -> bool:
    """No post has gone out, or is scheduled, for `minutes`: Nov 29, renders 377-380 drafted nothing from 1:44 pm on while
    fifteen DFW-wide stories (the Jones family's gift to the Salvation Army, $100k raised for a 79-year-old DoorDash driver)
    waited on the day's regional share and Fort Worth's own news had run dry."""
    last = state.last_post_at
    return last is not None and (now - last).total_seconds() >= minutes * 60


# a department's newsletter or a weekly roundup is not news, whatever its category: it never fills a quiet page
_NOT_A_FILL_RE = re.compile(r"\b(?:newsletters?|e-?news|week in review|weekly (?:recap|roundup|update)|annual report|podcast|"
                            r"most[- ]read|popular stories|this week in)\b", re.I)


def cap_fill_story(story: Story) -> bool:
    """A story that may fill a quiet page past its category's daily cap: Fort Worth / Tarrant County news, never a video,
    a viewer's clip or a bulletin (each has its own share of the day), and never a newsletter or a roundup."""
    if story.extra.get("scope", "local") != "local" or story.source_kind in ("video", "submission", "wanted"):
        return False
    return not _NOT_A_FILL_RE.search(story.title or "")


def wanted_too_soon(state: State, now: datetime, hours: float = 3.0) -> bool:
    """Wanted bulletins are spread over the day: Nov 29, render 376 drafted Arlington's "WANTED: Keidasty Walton" for 2:09 pm,
    25 minutes after "WANTED: Zariah Robinson" from the same list. A bulletin waits until `hours` after the last one (whose
    time may still be ahead, scheduled)."""
    last = None
    for info in (state.data.get("posted", {}) or {}).values():
        if not isinstance(info, dict) or info.get("kind") != "wanted":
            continue
        try:
            at = datetime.fromisoformat(info.get("at", ""))
        except Exception:
            continue
        if at.tzinfo is not None and (last is None or at > last):
            last = at
    return last is not None and (now - last).total_seconds() < hours * 3600


def cap_used(state: State, day: str, cat: str, story: Story, tz, drafts=()) -> int:
    """The posts that count against `cat`'s daily cap for this story. The morning's wanted bulletins never count against the
    day's crime news, and a Fort Worth / Tarrant County crime story counts only the day's local crime posts (Nov 29, render 372:
    "6 arrested after shooting, chase ends in Dallas, Mesquite police say" filled the second crime slot at 9:14 am, and three
    outlets' "Fort Worth narcotics officer arrested ..." waited all afternoon behind it). DFW-wide crime still counts them all."""
    def in_run(d) -> bool:
        return (d.copy.category or "other") == cat
    if cat == "crime" and story.extra.get("scope", "local") == "local":
        return state.local_posts_on_by_category(day, cat, tz, exclude_kinds=("wanted",)) + \
            sum(1 for d in drafts if in_run(d) and d.story.extra.get("scope", "local") == "local" and d.story.source_kind != "wanted")
    used = state.posts_on_by_category(day, cat) + sum(1 for d in drafts if in_run(d))
    if cat == "crime":
        used -= state.posts_on_kind(day, "wanted") + sum(1 for d in drafts if d.story.source_kind == "wanted")
    return used


def _source_posts_on(state, source: str, day: str) -> int:
    """How many statewide or national posts one outlet had on a local day. A local station's own local stories do not count:
    Nov 23, NBC 5's Texas Tech result was held as "this statewide outlet already had its post today" after NBC 5's local
    shooting, schedule and parade posts. Entries recorded before scopes were stored count as before."""
    return sum(1 for info in (state.data.get("posted", {}) or {}).values()
               if info.get("source") == source and str(info.get("at", ""))[:10] == day
               and info.get("scope", "texas") in ("texas", "national"))


_RELATIVE_TIME_RE = re.compile(r"\b(?:overnight|last night|this morning|early this morning|this afternoon|this evening|tonight|"
                               r"early (?:today|sunday|monday|tuesday|wednesday|thursday|friday|saturday) morning)\b", re.I)


def _stale_relative_time(state, story, caption: str, now) -> bool:
    """Nov 23: NBC 5's 'Driver arrested after car crashes into Bedford business following pursuit' (published 2 a.m.
    Monday) said 'The crash happened overnight'; FOX 4 had reported the same crash Sunday morning, and a cap held both.
    A caption that dates the event relative to today cannot run once the event is more than 14 hours old.
    Jan 1, render 1517: CBS News Texas's "DeSoto firefighter killed in early morning accident on Highway 67 in Dallas, officials
    say" ("died in an overnight accident", a crash just before 5 a.m. Thursday) was drafted for 9:06 am Friday: the feed dated
    it by its 5:54 pm update, 13 hours 48 minutes before the render, while the page itself says it was published at 2:39 pm.
    The event counts from the page's own publishing time when that is earlier than the feed's."""
    if not _RELATIVE_TIME_RE.search(caption or ""):
        return False
    from datetime import datetime as _dt, timezone as _tz
    from .filters import same_story
    first = story.published
    try:
        page = _dt.fromisoformat(str((story.extra or {}).get("page_published"))) if (story.extra or {}).get("page_published") else None
    except ValueError:
        page = None
    if page is not None:
        if page.tzinfo is None:
            page = page.replace(tzinfo=_tz.utc)
        first = page if first is None or page < first else first
    for bucket in ("deferred", "posted", "skipped"):
        for info in (state.data.get(bucket, {}) or {}).values():
            if not isinstance(info, dict) or not info.get("title") or not same_story(story.title, info["title"]):
                continue
            try:
                at = _dt.fromisoformat(str(info.get("at", "")))
            except ValueError:
                continue
            if at.tzinfo is None:
                at = at.replace(tzinfo=_tz.utc)
            first = at if first is None or at < first else first
    return first is not None and (now - first).total_seconds() > 14 * 3600
