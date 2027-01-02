import json

from ftworthtv.examples import example_stories
from ftworthtv.pipeline import in_quiet_hours, run
from ftworthtv.queue import load_draft, publish_run


def test_offline_dry_run_end_to_end(settings, now):
    settings.max_posts = 3
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    assert report.candidates >= 15
    assert len(report.drafts) == 3 and all(r.ok for r in report.results)
    assert report.drafts[0].story.source_kind == "nws_alert"          # severe weather first
    assert report.drafts[1].scheduled_at is not None                    # later posts are spaced out
    for draft in report.drafts:
        assert draft.image and draft.image.path.exists()
        folder = draft.image.path.parent
        assert (folder / "post.json").exists() and (folder / "caption.txt").exists()
    assert (report.run_dir / "preview.html").exists() and (report.run_dir / "report.json").exists()
    assert (settings.out_dir / "latest-preview.html").exists()
    assert not settings.state_path.exists()                             # dry runs never touch the real memory
    assert (report.run_dir / "state-after-dry-run.json").exists()


def test_two_phase_publish_reloads_drafts(settings, now):
    settings.max_posts = 2
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    folder = report.drafts[0].image.path.parent
    draft = load_draft(folder)
    assert draft and draft.story.title == report.drafts[0].story.title and draft.image.path.exists()
    results = publish_run(report.run_dir, settings, "dryrun")
    assert len(results) == 2 and all(r.ok for _, r in results)


def test_quiet_hours_only_allow_urgent(settings, now):
    from datetime import datetime, timezone
    late = datetime(2026, 11, 20, 8, 30, tzinfo=timezone.utc)  # 2:30am Central
    assert in_quiet_hours(late.astimezone(settings.tz), [23, 6])
    report = run(settings, now=late, stories=example_stories(settings, late), publisher_name="dryrun")
    assert all(d.story.is_urgent for d in report.drafts) and len(report.drafts) == 1


def test_link_mode_for_news(settings, now):
    settings.brand["posting"]["news_photo_mode"] = "link"
    settings.max_posts = 3
    report = run(settings, now=now, stories=[s for s in example_stories(settings, now) if s.source_kind == "rss"], publisher_name="dryrun")
    assert report.drafts and all(d.mode == "link" and d.link for d in report.drafts)
    data = json.loads((report.run_dir / "report.json").read_text())
    assert data["posts"][0]["mode"] == "link"


def test_outlet_story_without_a_verified_photo_is_skipped_not_linked(settings, now):
    from datetime import timedelta
    from ftworthtv.models import Story
    story = Story(id="l1", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title="Fort Worth country club expels Bo French after social media controversies",
                  summary="A Fort Worth country club has expelled Bo French, the Tarrant County Republican chairman, after a series of social media posts.",
                  url="https://www.fox4news.com/news/fort-worth-country-club-bo-french", published=now - timedelta(hours=1), category_hint="politics", extra={"scope": "local"})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts and any(why == "no picture of the subject that we may use" for _, why in report.skipped)
    settings.brand["posting"]["link_when_no_photo"] = True                 # the old behaviour stays available, off by default
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert report.drafts and report.drafts[0].mode == "link"


def test_session_manifest_and_record(settings, now):
    import json as _json
    from ftworthtv.session import build_manifest, record_posted
    settings.max_posts = 2
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    rows = build_manifest(report.run_dir, settings, branch="renders/test-1", repo="me/repo", start=now)
    live = [r for r in rows if not r.get("skip")]
    assert len(live) == 2 and live[0]["image_url"].startswith("https://raw.githubusercontent.com/me/repo/renders/test-1/out/runs/")
    assert live[0]["metricool"]["post"]["media"] == [live[0]["image_url"]] and live[0]["metricool"]["post"]["facebookData"] == {"type": "POST"}
    assert live[0]["metricool"]["story"]["facebookData"] == {"type": "STORY"} and live[1]["at"] > live[0]["at"]
    n = record_posted(report.run_dir, settings, {live[0]["story_id"]: {"post_id": "123", "story_post_id": "124", "at": now.isoformat()}})
    assert n == 1
    from ftworthtv.state import State
    assert State(settings.state_path).has(live[0]["story_id"])
    rows2 = build_manifest(report.run_dir, settings, branch="renders/test-1", repo="me/repo", start=now)
    assert any(r.get("skip") == "already posted" for r in rows2)


def test_session_record_keeps_the_caption_that_went_out(settings, now):
    """Dec 7, render 615: the session posted the caption a writer rule fixed the same cycle; the review log keeps that one."""
    import json as _json
    from ftworthtv.session import build_manifest, record_posted
    settings.max_posts = 1
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    live = [r for r in build_manifest(report.run_dir, settings, branch="renders/t", repo="me/repo", start=now) if not r.get("skip")]
    sid = live[0]["story_id"]
    assert record_posted(report.run_dir, settings, {sid: {"post_id": "9", "at": now.isoformat(), "caption": "The caption that went out."}}) == 1
    day = now.astimezone(settings.tz).date().isoformat()
    rows = [_json.loads(x) for x in (settings.state_path.parent / "review" / f"{day}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["caption"] == "The caption that went out."


def test_session_record_counts_the_category_the_post_is(settings, now):
    """Dec 7, render 621: the City of Arlington's Colonial Estates street project was rendered as sports; the session posted it
    as the neighborhood story it is, and the day's sports count stays free for a game."""
    from ftworthtv.session import build_manifest, record_posted
    from ftworthtv.state import State
    settings.max_posts = 1
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    live = [r for r in build_manifest(report.run_dir, settings, branch="renders/t", repo="me/repo", start=now) if not r.get("skip")]
    sid, rendered = live[0]["story_id"], live[0]["category"]
    other = "community" if rendered != "community" else "events"
    assert record_posted(report.run_dir, settings, {sid: {"post_id": "9", "at": now.isoformat(), "category": other}}) == 1
    day = now.astimezone(settings.tz).date().isoformat()
    state = State(settings.state_path)
    assert state.posts_on_by_category(day, other) == 1
    assert state.posts_on_by_category(day, rendered) == 0


def test_session_record_keeps_the_credit_that_went_out(settings, now):
    """Dec 13, render 838: the session posted the Report's Our Lady of Guadalupe clip credited to both its photographers;
    the review log keeps the credit that went out, not the one rendered."""
    import json as _json
    from ftworthtv.session import build_manifest, record_posted
    settings.max_posts = 1
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    live = [r for r in build_manifest(report.run_dir, settings, branch="renders/t", repo="me/repo", start=now) if not r.get("skip")]
    sid = live[0]["story_id"]
    sent = "Photo: Elvis Martinez-Cartagena, Marissa Greene | Fort Worth Report (CC BY-ND)"
    assert record_posted(report.run_dir, settings, {sid: {"post_id": "9", "at": now.isoformat(), "credit": sent}}) == 1
    day = now.astimezone(settings.tz).date().isoformat()
    rows = [_json.loads(x) for x in (settings.state_path.parent / "review" / f"{day}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["image"]["credit"] == sent and rows[-1]["credit"] == sent


def test_session_manifest_uses_the_brand_networks(settings, now):
    from ftworthtv.session import build_manifest
    settings.brand.setdefault("posting", {})["networks"] = ["facebook", "instagram"]
    settings.max_posts = 1
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    live = [r for r in build_manifest(report.run_dir, settings, branch="renders/t", repo="me/repo", start=now) if not r.get("skip")]
    nets = [p["network"] for p in live[0]["metricool"]["post"]["providers"]]
    assert nets == ["facebook", "instagram"] and live[0]["metricool"]["post"]["instagramData"]["type"] == "POST"


def test_posts_scheduled_ahead_do_not_block_the_next_render(settings, now):
    from datetime import timedelta
    from ftworthtv.session import build_manifest, record_posted
    settings.max_posts = 1
    first = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    rows = [r for r in build_manifest(first.run_dir, settings, branch="renders/t", repo="me/repo", start=now) if not r.get("skip")]
    later = now + timedelta(minutes=50)                                   # the session scheduled it for later
    record_posted(first.run_dir, settings, {rows[0]["story_id"]: {"post_id": "1", "at": later.isoformat()}})
    second = run(settings, now=now + timedelta(minutes=5), stories=example_stories(settings, now), publisher_name="dryrun")
    assert second.drafts and not any("too soon" in n for n in second.notes)
    rows2 = [r for r in build_manifest(second.run_dir, settings, branch="renders/t", repo="me/repo", start=now + timedelta(minutes=5)) if not r.get("skip")]
    from datetime import datetime as _dt
    assert _dt.fromisoformat(rows2[0]["at"]) >= later + timedelta(minutes=25)


def test_wanted_bulletins_have_a_daily_cap(settings, now):
    from datetime import timedelta
    from ftworthtv.models import PostDraft, PostCopy, PublishResult, Story
    from ftworthtv.state import State
    settings.sources.setdefault("wanted", {})["max_per_day"] = 1
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    earlier = Story(id="w0", source="Fort Worth Police Department", source_kind="wanted", title="WANTED: Someone Else", summary="", url="https://police.fortworthtexas.gov/x",
                    published=now - timedelta(hours=3), category_hint="crime", extra={"name": "Someone Else", "agency": "Fort Worth Police Department", "charge": "Theft"})
    state.record(PostDraft(story=earlier, copy=PostCopy(category="crime", headline="h", caption="c", first_comment=""), writer="template"), PublishResult(ok=True, publisher="dryrun", post_id="1"),
                 now - timedelta(hours=3), now.astimezone(settings.tz).date().isoformat())
    state.save()
    settings.max_posts = 3
    fresh = Story(id="w1", source="Fort Worth Police Department", source_kind="wanted", title="WANTED: Test Person",
                  summary="Test Person is wanted by the Fort Worth Police Department for Theft in Fort Worth, Tarrant County.", url="https://police.fortworthtexas.gov/y",
                  published=now - timedelta(hours=1), category_hint="crime",
                  extra={"name": "Test Person", "agency": "Fort Worth Police Department", "charge": "Theft", "reward": "$2,000",
                         "tip_phone": "817-469-TIPS (8477)", "tip_url": "https://police.fortworthtexas.gov/y", "city": "Fort Worth", "scope": "local"})
    report = run(settings, now=now, stories=[fresh], publisher_name="dryrun")
    assert not any(d.story.source_kind == "wanted" for d in report.drafts)
    assert any(reason == "wanted bulletins for today are used up" for _, reason in report.skipped)


def test_a_play_that_happened_never_takes_the_stadium_as_a_stand_in(settings, now):
    from datetime import timedelta
    from ftworthtv.models import Story
    story = Story(id="p1", source="NBC 5 DFW (AP)", source_kind="rss", title="Cowboys beat Eagles 24-17 at AT&T Stadium as Dak Prescott throws three touchdowns",
                  summary="The Dallas Cowboys beat the Philadelphia Eagles 24-17 on Thursday at AT&T Stadium in Arlington.", url="https://www.nbcdfw.com/x",
                  published=now - timedelta(hours=2), category_hint="sports", extra={"scope": "local"})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert report.drafts and report.drafts[0].image.provider == "card"   # no picture of the play: a text card, never the stadium, never a link preview
    assert any(n.startswith("text card") for n in report.notes)          # and the run says so


def test_a_teams_basketball_preview_is_a_text_card_not_its_football_stadium(settings, now):
    """Dec 31, render 1494: TCU Athletics' men's basketball "Preview: at No. 3 Houston" was drafted with Amon G. Carter Stadium."""
    from datetime import timedelta
    from ftworthtv.models import Story
    story = Story(id="mbb", source="TCU Athletics (men's basketball)", source_kind="rss", title="Preview: at No. 3 Houston",
                  summary="FORT WORTH – TCU (12-2) will open its 15th season of Big 12 Conference play at No. 3 Houston (13-1) on "
                          "Saturday at 7 p.m. on ESPN2.",
                  url="https://gofrogs.com/news/2026/11/19/mens-basketball-preview-at-no-3-houston", published=now - timedelta(hours=1),
                  category_hint="sports", extra={"scope": "local", "feed_tags": ["Men's Basketball"]})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert report.drafts and report.drafts[0].image.provider == "card", (report.drafts and report.drafts[0].image.subject, report.skipped)
    assert "tcu-football" not in str(report.drafts[0].image.subject or "")
    # render 1495: nor the writer's search for the stadium, which found a view of downtown filed under it
    assert "Amon G. Carter" not in (report.drafts[0].copy.image_query or "")


def test_a_cap_held_draft_is_remembered_for_tomorrow(settings, now):
    import json as _json
    from datetime import datetime as _dt, timedelta, timezone as _tz
    from ftworthtv.session import cap_held, record_posted
    from ftworthtv.state import State
    run_dir = settings.state_path.parent / "run-held"
    run_dir.mkdir(parents=True)
    (run_dir / "report.json").write_text(_json.dumps({"posts": [], "skipped_by_writer": [
        {"title": "Fort Worth ISD serves free meals during Thanksgiving break", "reason": "daily cap for community reached", "id": "meals", "published": now.isoformat()},
        {"title": "Fort Worth forecast for Tuesday", "reason": "dated for a day that has passed", "id": "fc", "published": None},
        {"title": "an old report without ids", "reason": "daily cap for sports reached"},
    ]}), encoding="utf-8")
    assert cap_held(run_dir) == [("meals", "Fort Worth ISD serves free meals during Thanksgiving break", "daily cap for community reached")]
    assert record_posted(run_dir, settings, {}, {}) == 0                     # nothing posted, nothing skipped by hand
    state = State(settings.state_path)
    assert state.deferred("meals") and not state.deferred("fc")
    state.prune(_dt.now(_tz.utc) + timedelta(hours=49))
    assert not state.deferred("meals")                                        # forgotten two days later


def test_the_writer_looks_past_candidates_the_caps_hold_back(settings, now):
    from datetime import timedelta
    from ftworthtv.models import Story
    settings.max_posts = 1
    settings.brand.setdefault("content_mix", {})["caps_per_day"] = {"community": 0, "business": 0, "weather": 0}

    def story(sid, title, cat, weight=1.5):
        return Story(id=sid, source=f"desk-{sid}", source_kind="rss", title=title, summary="The change starts Monday, the city said in a release.",
                     url=f"https://x/{sid}", published=now - timedelta(hours=1), category_hint=cat, always_relevant=True, weight=weight)
    held = [story("c", "Fort Worth opens a new senior center in Como", "community"),
            story("b", "Fort Worth water rates will rise 4 percent in January", "business"),
            story("w", "Fort Worth cools into the 40s this weekend", "weather")]
    fourth = story("p", "TCU football sets kickoff times for the last two home games", "sports", weight=1.0)
    report = run(settings, now=now, stories=held + [fourth], publisher_name="dryrun")
    assert sum(1 for _, r in report.skipped if r.startswith("daily cap for")) == 3
    seen = {d.story.id for d in report.drafts} | {s.id for s, _ in report.skipped}
    assert "p" in seen                                   # the fourth candidate was written, not starved by the three the caps held


def test_wanted_bulletins_do_not_use_up_the_crime_cap(settings, now):
    from datetime import timedelta
    from ftworthtv.models import PostDraft, PostCopy, PublishResult, Story
    from ftworthtv.state import State
    settings.brand.setdefault("content_mix", {})["caps_per_day"] = {"crime": 2}
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    for i in range(2):                                                   # the morning's two bulletins
        w = Story(id=f"w{i}", source="Fort Worth Police Department", source_kind="wanted", title=f"WANTED: Person {i}", summary="", url=f"https://police.fortworthtexas.gov/{i}",
                  published=now - timedelta(hours=3), category_hint="crime", extra={"name": f"Person {i}", "agency": "Fort Worth Police Department", "charge": "Theft"})
        state.record(PostDraft(story=w, copy=PostCopy(category="crime", headline="h", caption="c", first_comment=""), writer="template"),
                     PublishResult(ok=True, publisher="dryrun", post_id=str(i)), now - timedelta(hours=3), day)
    state.save()
    settings.max_posts = 1
    news = Story(id="n", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title="Arlington pastor convicted in $6M real estate and investment fraud scheme",
                 summary="An Arlington pastor was convicted Thursday of defrauding followers out of more than $6 million, prosecutors said.", url="https://x/n",
                 published=now - timedelta(hours=1), always_relevant=True)
    report = run(settings, now=now, stories=[news], publisher_name="dryrun")
    reasons = [r for s, r in report.skipped if s.id == "n"]
    assert not any(r.startswith("daily cap for crime") for r in reasons)     # the conviction is judged on its own, not silenced by bulletins


def test_a_candidate_that_fails_does_not_spend_the_non_local_share(settings, now, monkeypatch):
    from datetime import timedelta
    from ftworthtv.models import Story
    monkeypatch.setenv("FTWTV_NON_LOCAL_PER_RUN", "1")
    settings.max_posts = 2
    first = Story(id="d1", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title="Police shot at suspected burglars in Far East Dallas, no injuries reported",
                  summary="Dallas police fired at two suspected burglars early Saturday, the department said. Nobody was hurt.", url="https://x/d1",
                  published=now - timedelta(hours=1), always_relevant=True, extra={"scope": "dfw"})
    second = Story(id="d2", source="NBC 5 DFW", source_kind="rss", title="DFW Weather: Dry weather expected Wednesday across Texas before Thanksgiving",
                   summary="Travelers across North Texas can expect dry roads Wednesday, the NBC 5 forecast says.", url="https://x/d2",
                   published=now - timedelta(hours=1), always_relevant=True, extra={"scope": "dfw"})
    report = run(settings, now=now, stories=[first, second], publisher_name="dryrun")
    reasons = {s.id: r for s, r in report.skipped}
    assert "share used" not in reasons.get("d2", "")              # the first story failed on its picture: the share is still there for the second


def test_a_render_for_the_session_does_not_wait_out_the_posting_gap(settings, now):
    from datetime import timedelta
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["last_post_at"] = (now - timedelta(minutes=10)).isoformat()      # the session's last post went out ten minutes ago
    state.save()
    settings.max_posts = 2
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    assert report.drafts and not any("too soon" in n for n in report.notes)     # the manifest spaces the next post; the render drafts anyway


def test_hard_news_without_a_picture_goes_out_as_a_text_card_and_soft_news_waits(settings, now):
    from datetime import timedelta
    from ftworthtv.models import Story
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False      # the live setting: no fake skyline
    settings.max_posts = 2
    death = Story(id="c", source="WFAA", source_kind="rss", title="Dallas Cowboys fan dies after altercation during 49ers game, Arlington police say",
                  # the clock is a Thursday: the game was the night before (a death four days gone would be stale_happening)
                  summary="A man died after an altercation in the stands during Wednesday's game at AT&T Stadium, Arlington police said Thursday.", url="https://x/c",
                  published=now - timedelta(hours=1), always_relevant=True, category_hint="crime")
    cafe = Story(id="f", source="CultureMap Fort Worth", source_kind="rss", title="A new coffee shop opens on Magnolia Avenue this weekend",
                 summary="The shop opens Saturday with pastries from a local bakery, the owners said.", url="https://x/f",
                 published=now - timedelta(hours=1), always_relevant=True, category_hint="food")
    report = run(settings, now=now, stories=[death, cafe], publisher_name="dryrun")
    ids = [d.story.id for d in report.drafts]
    assert "c" in ids and report.drafts[ids.index("c")].image.provider == "card"   # an original post with nothing to mismatch
    assert "f" not in ids and any(s.id == "f" and r.startswith("no picture") for s, r in report.skipped)


def test_a_sports_result_without_a_picture_goes_out_as_a_text_card(settings, now):
    from datetime import timedelta
    from ftworthtv.models import Story
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False
    settings.max_posts = 1
    game = Story(id="hs", source="Fort Worth Star-Telegram", source_kind="rss", title="Wilmer-Hutchins and White Settlement Brewer keep playoff hopes alive",
                 summary="Brewer beat Wilmer-Hutchins 28-21 on Wednesday night to stay alive in the playoffs, the coaches said.", url="https://x/hs",
                 published=now - timedelta(hours=1), always_relevant=True, category_hint="sports")
    report = run(settings, now=now, stories=[game], publisher_name="dryrun")
    assert [d.story.id for d in report.drafts] == ["hs"] and report.drafts[0].image.provider == "card"


def test_kinds_whose_daily_share_is_spent_do_not_fill_the_writer_pool(settings, now):
    """Nov 21, 10:49 pm: six wanted bulletins (the day's two already out) and three videos (share used) took the pool's
    slots and the Mavericks' recap, ranked lower, was never written."""
    from datetime import timedelta
    from ftworthtv.models import Story
    settings.max_posts = 1
    settings.sources.setdefault("wanted", {})["max_per_day"] = 0
    settings.sources.setdefault("youtube", {})["max_per_day"] = 0

    def stuck(i, kind):
        # the videos are a parade's scenes: a local crime or fire video whose share is spent goes out as a text card (render 1041)
        return Story(id=f"{kind}{i}", source=f"agency-{i}", source_kind=kind, title=f"WANTED: Person Number{i}" if kind == "wanted" else f"Fort Worth clip {i}",
                     summary="Police are asking for help finding this person, the department said." if kind == "wanted" else
                     "Scenes from the holiday parade downtown, the city said.", url=f"https://x/{kind}{i}",
                     published=now - timedelta(minutes=30), category_hint="crime" if kind == "wanted" else "community", always_relevant=True, weight=3.0)
    blockers = [stuck(i, "wanted") for i in range(10)] + [stuck(i, "video") for i in range(6)]
    recap = Story(id="mavs", source="WFAA Sports", source_kind="rss", title="Mavericks beat the Clippers 110-100 behind Irving and Flagg in Dallas",
                  summary="Kyrie Irving scored 25 points and Cooper Flagg had 22 as the Dallas Mavericks beat the Los Angeles Clippers 110-100 on Wednesday night.",
                  url="https://x/mavs", published=now - timedelta(hours=1), category_hint="sports", always_relevant=True, weight=0.5)
    report = run(settings, now=now, stories=blockers + [recap], publisher_name="dryrun")
    reasons = {s.id: r for s, r in report.skipped}
    assert reasons.get("wanted3") == "wanted bulletins for today are used up" and reasons.get("video2", "").startswith("video share used")
    seen = {d.story.id for d in report.drafts} | {s.id for s, r in report.skipped if not r.startswith(("wanted", "video"))}
    assert "mavs" in seen                                 # written (or judged by the writer), not starved by sixteen stuck candidates


def test_wanted_bulletins_the_run_cannot_draft_take_no_writer_pool_slot(settings, now):
    """Dec 31, render 1490: the run drafted one Arlington bulletin, and the list's eight other bulletins, ranked above a
    Watauga theft story and WFAA's BB-gun arrest, filled the rest of the twelve-story pool though a run drafts one bulletin:
    neither local story was written."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import WANTED_TURN_REASON
    settings.max_posts = 3
    settings.sources.setdefault("wanted", {}).update({"max_per_day": 2, "max_per_run": 1, "min_hours_between": 3})

    def bulletin(i):
        return Story(id=f"w{i}", source="Arlington Police Department", source_kind="wanted", title=f"WANTED: Person Number{i}",
                     summary=f"Person Number{i} is wanted by the Arlington Police Department for Burglary. Crime Stoppers will pay up to "
                             "$2,000 for information leading to an arrest.", url="https://x/wanted",
                     published=now - timedelta(minutes=30), category_hint="crime", always_relevant=True, weight=3.0,
                     extra={"name": f"Person Number{i}", "agency": "Arlington Police Department", "charge": "Burglary", "reward": "$2,000",
                            "tip_phone": "817-469-TIPS (8477)", "tip_url": "https://469tips.com", "city": "Arlington", "scope": "local"})
    theft = Story(id="cards", source="WFAA", source_kind="rss", title="Fort Worth police search for man who stole trading cards from a game store",
                  summary="Fort Worth police are searching for a man who stole about $3,000 in trading cards from a game store on "
                          "Tuesday, the department said.", url="https://x/cards", published=now - timedelta(hours=1),
                  category_hint="crime", always_relevant=True, weight=0.5, extra={"scope": "local"})
    report = run(settings, now=now, stories=[bulletin(i) for i in range(13)] + [theft], publisher_name="dryrun")
    assert sum(1 for d in report.drafts if d.story.source_kind == "wanted") == 1
    waiting = [s.id for s, r in report.skipped if r == WANTED_TURN_REASON]
    assert len(waiting) == 11                             # one drafted, one spare in the pool, the other eleven wait their turn
    seen = {d.story.id for d in report.drafts} | {s.id for s, r in report.skipped if s.source_kind != "wanted"}
    assert "cards" in seen                                # written (or judged by the writer), not starved by bulletins the run cannot use


def test_last_post_at_keeps_the_latest_time_whatever_order_posts_are_recorded(settings):
    """Nov 22: the 8:10 wanted bulletin was recorded before the 7:45 TCU post, and last_post_at went back to 7:45."""
    from datetime import datetime, timezone
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    state = State(settings.state_path)
    def draft(sid):
        story = Story(id=sid, source="x", source_kind="rss", title=f"story {sid}", summary="", url=f"https://x/{sid}")
        copy = PostCopy(skip=False, skip_reason="", category="community", headline="h", caption="c", first_comment="", hashtags=[], image_query="", location="")
        return PostDraft(story=story, copy=copy, writer="template", image=None, mode="photo")
    late = datetime(2026, 11, 22, 14, 10, tzinfo=timezone.utc)
    early = datetime(2026, 11, 22, 13, 45, tzinfo=timezone.utc)
    state.record(draft("a"), PublishResult(ok=True, publisher="metricool"), late, "2026-11-22")
    state.record(draft("b"), PublishResult(ok=True, publisher="metricool"), early, "2026-11-22")
    assert state.last_post_at == late


def test_categories_whose_daily_cap_is_spent_do_not_fill_the_writer_pool(settings, now):
    """Nov 23, render 167: community, crime and weather stories whose daily caps were used took the pool's slots, and NBC 5's
    "TCU interim HC Andy Avalos introduced ahead of regular-season finale", ranked lower, was never written."""
    from datetime import timedelta
    from ftworthtv.models import Story
    settings.max_posts = 1
    settings.brand.setdefault("content_mix", {}).setdefault("caps_per_day", {})["community"] = 0

    def stuck(i):
        return Story(id=f"comm{i}", source=f"outlet-{i}", source_kind="rss", title=f"Fort Worth library hosts holiday craft day number {i}",
                     summary="The Fort Worth Public Library will host a holiday craft day for families this weekend, the city said.",
                     url=f"https://x/comm{i}", published=now - timedelta(minutes=30), category_hint="community", always_relevant=True, weight=3.0)
    tcu = Story(id="tcu", source="NBC 5 DFW", source_kind="rss", title="TCU interim HC Andy Avalos introduced ahead of regular-season finale against TTU",
                summary="TCU introduced Andy Avalos as interim head coach on Monday ahead of the Horned Frogs' regular-season finale against Texas Tech.",
                url="https://x/tcu", published=now - timedelta(hours=1), category_hint="sports", always_relevant=True, weight=0.5)
    report = run(settings, now=now, stories=[stuck(i) for i in range(16)] + [tcu], publisher_name="dryrun")
    reasons = {s.id: r for s, r in report.skipped}
    assert reasons.get("comm3") == "daily cap for community reached"
    seen = {d.story.id for d in report.drafts} | {s.id for s, r in report.skipped if not r.startswith("daily cap")}
    assert "tcu" in seen                                  # written (or judged by the writer), not starved by sixteen capped stories


def test_a_hire_made_official_days_later_is_the_same_news(settings, now):
    """Nov 30, render 399: NBC 5's "Jeff Traylor named Baylor's coach after building a successful UTSA program" drafted 48 hours
    and six minutes after WFAA's "Baylor football expected to hire UTSA head coach" went out: one hire, a week's window."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["wfaa"] = {"at": (now - timedelta(hours=48, minutes=6)).isoformat(), "category": "sports", "scope": "texas",
                                    "title": "Baylor football expected to hire UTSA head coach"}
    state.save()
    settings.max_posts = 1
    named = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title="Jeff Traylor named Baylor's coach after building a successful UTSA program",
                  summary="Baylor named Jeff Traylor its coach Sunday amid the Texas native's successful seven-season run at UTSA.",
                  url="https://www.nbcdfw.com/news/sports/ncaaf/jeff-traylor/4111865/", published=now - timedelta(hours=2),
                  category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[named], publisher_name="dryrun")
    assert not report.drafts and any(why.startswith("same news already posted: Baylor football expected") for _, why in report.skipped)


def test_a_second_report_of_a_pending_hire_is_the_same_news_and_the_home_teams_announcement_is_not(settings, now):
    """Dec 1, render 429: NBC 5's "TCU turns to New Mexico's Jason Eck to revive Horned Frogs football" ("TCU is finalizing a
    deal") drafted eighteen hours after CBS Sports' "TCU targets Jason Eck as next coach: New Mexico boss emerges as leading
    candidate to replace Sonny Dykes" went out, with nothing announced in between."""
    from datetime import timedelta
    from ftworthtv.filters import official_hire, same_hire
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "TCU targets Jason Eck as next coach: New Mexico boss emerges as leading candidate to replace Sonny Dykes"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["cbs"] = {"at": (now - timedelta(hours=18)).isoformat(), "category": "sports", "scope": "local",
                                   "title": posted}
    state.save()
    settings.max_posts = 1
    again = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title="TCU turns to New Mexico's Jason Eck to revive Horned Frogs football",
                  summary="TCU is finalizing a deal with New Mexico coach Jason Eck after firing Sonny Dykes.",
                  url="https://www.nbcdfw.com/news/sports/tcu-turns-to-new-mexicos-jason-eck/4112188/", published=now - timedelta(hours=13),
                  category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[again], publisher_name="dryrun")
    assert not report.drafts and any(why.startswith("same news already posted: TCU targets Jason Eck") for _, why in report.skipped)
    # the school's own announcement is the news the reports were waiting for; another city's program stays one post
    assert official_hire("TCU names Jason Eck head football coach") and not official_hire("TCU hiring Jason Eck after Sonny Dykes firing")
    assert not same_hire("TCU names Jason Eck head football coach", "", posted)
    assert same_hire("Jeff Traylor named Baylor's coach after building a successful UTSA program", "",
                     "Baylor football expected to hire UTSA head coach")
    assert not same_hire("Fort Worth names new police chief", "", "Fort Worth ISD targets truancy with new program")


def test_a_culture_moment_without_its_picture_is_not_posted(settings, now):
    """Dec 1, render 429: "The Stockyards in December is a whole vibe" (Christmas in the Stockyards) with the Stock Yards arch
    under June-green trees; with the arch kept out of winter and no picture of the Stockyards at Christmas, the moment would
    have gone out as a text card."""
    from datetime import date
    from ftworthtv.sources.calendar import load_moments, moment_story
    moment = next(m for m in load_moments(settings) if m["slug"] == "stockyards-christmas")
    story = moment_story(moment, date(2026, 12, 1), 0, now, "Fort Worth")
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == story.id and why == "no picture of the moment that we may use" for s, why in report.skipped)


def test_students_moved_from_one_campus_told_twice_is_the_same_news(settings, now):
    """Dec 1, render 430: WFAA's video "Fort Worth ISD relocates students from South Hi Mount Elementary" came ten hours after
    WFAA's "Fort Worth elementary school students face move after safety concerns force campus closure" went out."""
    from datetime import timedelta
    from ftworthtv.filters import same_school_move
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Fort Worth elementary school students face move after safety concerns force campus closure"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["wfaa"] = {"at": (now - timedelta(hours=10)).isoformat(), "category": "community", "scope": "local",
                                    "title": posted}
    state.save()
    settings.max_posts = 1
    again = Story(id="wfaa2", source="WFAA", source_kind="rss", title="Fort Worth ISD relocates students from South Hi Mount Elementary",
                  summary="South Hi Mount Elementary students are moving to a vacant campus while their school undergoes repairs.",
                  url="https://www.wfaa.com/article/news/local/x/287-1", published=now - timedelta(hours=1),
                  category_hint="community", always_relevant=True)
    report = run(settings, now=now, stories=[again], publisher_name="dryrun")
    assert not report.drafts and any(why.startswith("same news already posted: Fort Worth elementary") for _, why in report.skipped)
    assert not same_school_move("Arlington ISD relocates students from Pope Elementary", "", posted)        # another city's school
    assert not same_school_move("Fort Worth students move up in state rankings", "", posted)                # no school word


def test_a_roundup_of_posted_signings_and_a_theft_told_again_are_the_same_news(settings, now):
    """Dec 1, render 433: WFAA's "Texas Rangers finalize deals with LHP Shota Imanaga and OFs Cedric Mullins and Luke Raley" came
    after all three signings went out, and WFAA's "North Texas grandmother speaks out after grandson robbed of phone near Fort
    Worth middle school" thirteen hours after FOX 4's "Man arrested after stealing Keller ISD middle school student's phone"."""
    from datetime import timedelta
    from ftworthtv.filters import infer_category, same_theft
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["espn"] = {"at": (now - timedelta(hours=46)).isoformat(), "category": "sports", "scope": "local",
                                    "title": "Sources: Left-hander Imanaga, Rangers agree to 3-year contract"}
    state.data["posted"]["fox4"] = {"at": (now - timedelta(hours=13)).isoformat(), "category": "crime", "scope": "local",
                                    "title": "Man arrested after stealing Keller ISD middle school student's phone"}
    state.save()
    settings.max_posts = 2
    roundup = Story(id="wfaa1", source="WFAA Sports", source_kind="rss",
                    title="Texas Rangers finalize deals with LHP Shota Imanaga and OFs Cedric Mullins and Luke Raley",
                    summary="The Texas Rangers have finalized a $51 million, three-year contract with Japanese left-hander Shota Imanaga.",
                    url="https://www.wfaa.com/article/sports/mlb/rangers/x/616-1", published=now - timedelta(minutes=20),
                    category_hint="sports", always_relevant=True)
    grandma = Story(id="wfaa2", source="WFAA", source_kind="rss",
                    title="North Texas grandmother speaks out after grandson robbed of phone near Fort Worth middle school",
                    summary="Fort Worth police confirmed that one person was taken into custody after the incident near Fossil Hill Middle School.",
                    url="https://www.wfaa.com/article/news/crime/x/287-2", published=now - timedelta(minutes=40), always_relevant=True)
    assert infer_category(grandma) == "crime"
    report = run(settings, now=now, stories=[roundup, grandma], publisher_name="dryrun")
    assert not report.drafts
    why = {s.id: r for s, r in report.skipped}
    assert why["wfaa1"].startswith("same news already posted: Sources: Left-hander Imanaga")
    assert why["wfaa2"].startswith("same news already posted: Man arrested after stealing")
    # an arrest after a reported theft is news; another thing stolen somewhere else is another theft
    assert not same_theft("Man arrested after stealing student's phone near middle school", "", "Student's phone stolen near Fort Worth middle school")
    assert not same_theft("Arlington man's truck stolen from church parking lot", "", "Man arrested after stealing Keller ISD middle school student's phone")


def test_grand_theft_auto_is_not_a_theft():
    """Dec 1: 'theft' joined the crime words in headlines; a game called Grand Theft Auto stays a game."""
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story
    gta = Story(id="g", source="The Verge", source_kind="rss", title="Grand Theft Auto VI release date confirmed: Rockstar picks May 2027",
                summary="Rockstar confirmed the date.", url="https://www.theverge.com/x")
    assert infer_category(gta) != "crime"
    theft = Story(id="t", source="FOX 4", source_kind="rss", title="Catalytic converter thefts rise in Fort Worth",
                  summary="Police say thefts are up.", url="https://www.fox4news.com/x")
    assert infer_category(theft) == "crime"


def test_one_signing_is_one_post_for_a_week(settings, now):
    """Dec 1, render 437: WFAA's "Shota Imanaga agrees to a $51 million, 3-year contract with the Texas Rangers, AP source says"
    came 48 hours and 24 minutes after ESPN's "Sources: Left-hander Imanaga, Rangers agree to 3-year contract" went out, just
    past the two-day same-news window."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["espn"] = {"at": (now - timedelta(hours=48, minutes=24)).isoformat(), "category": "sports", "scope": "local",
                                    "title": "Sources: Left-hander Imanaga, Rangers agree to 3-year contract"}
    state.save()
    settings.max_posts = 1
    again = Story(id="wfaa", source="WFAA Sports", source_kind="rss",
                  title="Shota Imanaga agrees to a $51 million, 3-year contract with the Texas Rangers, AP source says",
                  summary="Left-hander Shota Imanaga is moving to Texas, agreeing to a $51 million, three-year contract with the Rangers.",
                  url="https://www.wfaa.com/article/sports/mlb/rangers/x/616-3", published=now - timedelta(hours=1),
                  category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[again], publisher_name="dryrun")
    assert not report.drafts and any(why.startswith("same news already posted: Sources: Left-hander Imanaga") for _, why in report.skipped)


def test_one_players_move_to_the_transfer_portal_is_one_story():
    """Dec 31, render 1488: ESPN's "Aggies QB Reed headed to transfer portal after rough finish to season" was drafted 39
    minutes after CBS Sports' "Texas A&M QB Marcel Reed expected to enter transfer portal after disappointing 2026" went out:
    the team by its nickname, the player by his surname, too few shared words for a twin."""
    from ftworthtv.filters import same_portal_entry
    posted = "Texas A&M QB Marcel Reed expected to enter transfer portal after disappointing 2026"
    assert same_portal_entry("Aggies QB Reed headed to transfer portal after rough finish to season", "", posted)
    assert same_portal_entry("Texas A&M QB Marcel Reed officially enters transfer portal", "", posted)
    assert same_portal_entry("Texas A&M Quarterback Marcel Reed Expected To Enter Transfer Portal", "", posted)
    assert same_portal_entry("Mustangs QB Avery headed to portal", "", "SMU QB Cole Avery enters transfer portal")
    assert same_portal_entry("North Texas running back Dane Corley to enter transfer portal", "",
                             "UNT RB Dane Corley enters transfer portal")                 # the full name, the team two ways
    assert not same_portal_entry("Texas A&M WR Dane Corley to enter transfer portal", "", posted)          # another player
    assert not same_portal_entry("Baylor QB Reed to enter transfer portal", "", posted)                    # another team's Reed
    assert not same_portal_entry("TCU WR Jordan Price enters transfer portal", "",
                                 "TCU QB Jordan Hale enters transfer portal")            # one first name, two players
    assert not same_portal_entry("Oregon State WR Corley to enter transfer portal", "",
                                 "Oregon State QB Hale to enter transfer portal")        # a school is no player's name
    assert not same_portal_entry("Texas A&M WR Corley enters portal as coach Mike Elko reshapes roster", "",
                                 "Texas A&M QB Hale enters portal; coach Mike Elko says Aggies will reload")   # the coach
    assert not same_portal_entry("Former Texas A&M QB Marcel Reed commits to Texas Tech", "", posted)      # where he goes next
    assert not same_portal_entry("Texas A&M QB Marcel Reed withdraws from transfer portal, returns to Aggies", "", posted)
    assert not same_portal_entry("Texas A&M QB Marcel Reed visits LSU after entering transfer portal", "", posted)
    assert not same_portal_entry("Students who attend failing North Texas schools can transfer next year", "",
                                 "Families at 272 F-rated Texas schools can ask to transfer")


def test_a_players_portal_entry_told_again_is_held_as_the_same_news(settings, now):
    """Render 1488 end to end: the ESPN account drafted after the CBS Sports post is held as news already posted."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["cbs"] = {"at": (now - timedelta(minutes=39)).isoformat(), "category": "sports", "scope": "texas",
                                   "title": "Texas A&M QB Marcel Reed expected to enter transfer portal after disappointing 2026"}
    state.save()
    settings.max_posts = 1
    again = Story(id="espn", source="ESPN College Football", source_kind="rss",
                  title="Aggies QB Reed headed to transfer portal after rough finish to season",
                  summary="After a rough end to his season, Texas A&M quarterback Marcel Reed will enter the transfer portal "
                          "with one year of eligibility remaining.",
                  url="https://www.espn.com/college-football/story/_/id/1/after-late-season-slide-qb-marcel-reed-headed-portal",
                  published=now - timedelta(minutes=20), category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[again], publisher_name="dryrun")
    assert not report.drafts and any(why.startswith("same news already posted: Texas A&M QB Marcel Reed")
                                     for _, why in report.skipped)


def test_one_officials_swearing_in_is_one_story():
    """Jan 1, render 1520: WFAA's "Tarrant County judges sworn in overnight" was drafted 70 minutes after CBS Texas's "Alisa
    Simmons sworn in as Tarrant County's first female and Black county judge" went out: its headline names no one, its lead
    names the judge. A preview is not the ceremony, on either side, and a headline with news of its own is not a repeat."""
    from ftworthtv.filters import same_swearing_in
    posted = "Alisa Simmons sworn in as Tarrant County’s first female and Black county judge"
    lead = "Tarrant County Judge Alisa Simmons was among those sworn into office at midnight on New Year's Day."
    assert same_swearing_in("Tarrant County judges sworn in overnight", lead, posted)
    assert same_swearing_in("Tarrant County judges sworn in overnight", "", posted)           # the same county and office
    assert same_swearing_in("Alisa Simmons takes oath as Tarrant County judge", "", posted)
    assert same_swearing_in("Simmons takes office as Tarrant County judge", "", posted)
    assert same_swearing_in("New county judge sworn in at midnight", lead, posted)            # the lead names her
    assert same_swearing_in(posted, "", "Tarrant County judges sworn in overnight")           # the other way round
    # a preview is not the ceremony, on either side
    assert not same_swearing_in(posted, "", "Newly elected North Texas officials to be sworn in to kick off 2027")
    assert not same_swearing_in("Tarrant County judge-elect Alisa Simmons to be sworn in at midnight", "", posted)
    assert not same_swearing_in("What to know about Tarrant County's swearing-in ceremony", "", posted)
    # another office, another county, no swearing-in, news of its own
    assert not same_swearing_in("Tarrant County sheriff sworn in for a third term", "", posted)
    assert not same_swearing_in("Dallas County judges sworn in overnight", "", posted)
    assert not same_swearing_in("Tarrant County sheriff signals fresh start with judge-elect Alisa Simmons", "", posted)
    assert not same_swearing_in("Alisa Simmons sworn in, names chief of staff on first day", "", posted)
    assert not same_swearing_in("Protesters interrupt Tarrant County judge's swearing-in", "", posted)


def test_a_second_stations_swearing_in_video_is_held_as_the_same_news(settings, now):
    """Render 1520 end to end: WFAA's video of the midnight swearing-in, drafted after CBS Texas's video of it went out, is
    held as news already posted."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["cbs"] = {"at": (now - timedelta(minutes=70)).isoformat(), "category": "politics", "scope": "local",
                                   "title": "Alisa Simmons sworn in as Tarrant County’s first female and Black county judge"}
    state.save()
    settings.max_posts = 1
    video = Story(id="wfaa", source="WFAA", source_kind="video", title="Tarrant County judges sworn in overnight",
                  summary="Tarrant County Judge Alisa Simmons was among those sworn into office at midnight on New Year's Day.",
                  url="https://www.youtube.com/watch?v=vc1dXbcYdNw", published=now - timedelta(minutes=30),
                  extra={"video_id": "vc1dXbcYdNw", "channel": "WFAA", "scope": "local"}, always_relevant=True)
    report = run(settings, now=now, stories=[video], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: Alisa Simmons sworn in") for _, why in report.skipped), report.skipped


def test_render_1551_a_countys_officials_sworn_in_together_are_that_swearing_in():
    """Jan 1, render 1551: WFAA's YouTube "A historic group of Tarrant County elected officials gets sworn in at a midnight
    swearing-in" waited behind the day's spent video shares, and the next morning's video share would have posted it: the
    midnight ceremony whose county judge and clerks had both gone out that day. It names no office and no person. A county's
    elected officials sworn in together are that county's swearing-in, either way round; another county, no county, a
    preview or news of its own is not."""
    from ftworthtv.filters import same_swearing_in
    group = "A historic group of Tarrant County elected officials gets sworn in at a midnight swearing-in"
    lead = ("A historic group of Tarrant County elected officials gets sworn in at a midnight swearing-in. A barrier-breaking "
            "judge was the one to swear them in.")
    judge = "Alisa Simmons sworn in as Tarrant County’s first female and Black county judge"
    clerks = "Tarrant County swears in first Democratic county and district clerks in decades"
    assert same_swearing_in(group, lead, judge) and same_swearing_in(group, lead, clerks)
    assert same_swearing_in(group, "", judge)
    assert same_swearing_in(judge, "", group) and same_swearing_in("New Tarrant County sheriff sworn in", "", group)
    assert same_swearing_in("Newly elected Tarrant County leaders take the oath of office", "", clerks)
    assert same_swearing_in("Tarrant County officials-elect sworn in at midnight", "", judge)
    assert not same_swearing_in("Dallas County elected officials sworn in at midnight ceremony", "", judge)
    assert not same_swearing_in("Elected officials sworn in at midnight ceremony", "", judge)
    assert not same_swearing_in("Tarrant County elected officials to be sworn in at midnight", "", judge)
    assert not same_swearing_in("Tarrant County elected officials sworn in; new judge names chief of staff", "", judge)
    assert not same_swearing_in(group, lead, "Tarrant County commissioners approve budget")
    assert not same_swearing_in("Tarrant County elected officials sworn in", "",
                                "Dallas County elected officials sworn in at midnight")


def test_render_1551_the_group_swearing_in_video_is_held_at_the_next_mornings_render(settings):
    """Render 1551 end to end, at the next morning's first render: with the county judge's and the clerks' swearing-in posts
    out, WFAA's video of the county's officials sworn in together is held as news already posted."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2027, 1, 2, 12, 12, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["cbs"] = {"at": "2027-01-01T09:31:00-06:00", "category": "politics", "scope": "local",
                                   "title": "Alisa Simmons sworn in as Tarrant County’s first female and Black county judge"}
    state.data["posted"]["fwr"] = {"at": "2027-01-01T21:48:00-06:00", "category": "politics", "scope": "local",
                                   "title": "Tarrant County swears in first Democratic county and district clerks in decades"}
    state.save()
    settings.max_posts = 3
    video = Story(id="wfaa", source="WFAA", source_kind="video",
                  title="A historic group of Tarrant County elected officials gets sworn in at a midnight swearing-in",
                  summary=("A historic group of Tarrant County elected officials gets sworn in at a midnight swearing-in. A "
                           "barrier-breaking judge was the one to swear them in."),
                  url="https://www.youtube.com/watch?v=g1551swear0", published=datetime(2027, 1, 2, 4, 33, tzinfo=timezone.utc),
                  extra={"video_id": "g1551swear0", "channel": "WFAA", "feed_title": "WFAA"})
    report = run(settings, now=now, stories=[video], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: ") for _, why in report.skipped), report.skipped


def test_one_crash_death_charged_as_murder_is_one_story():
    """Jan 1, render 1520: a station's "<city> man charged with murder after deadly crash, police say" went out while another
    station's account of the same chase, naming the police who gave chase instead of the man's home town, waited on the crime
    cap. A murder charge over a crash death is one case across outlets unless the headlines tell two apart."""
    from ftworthtv.filters import same_crash_murder_charge as same
    posted = "Mansfield man charged with murder after deadly crash, police say"
    chase = "Man charged with murder after fleeing Kennedale police, killing a 79-year-old woman in a crash"
    assert same(chase, "", posted) and same(posted, "", chase)
    assert same("Driver faces murder charge after deadly Mansfield crash", "", posted)
    assert not same("Burleson man charged with murder after deadly crash", "", posted)                 # two home towns
    assert not same("Man charged with murder after deadly crash in Keller", "", "Man charged with murder after deadly crash in Hurst")
    assert not same("Teen charged with murder after deadly crash, police say", "", posted)             # another person
    assert not same("Man charged with murder after crash kills 79-year-old woman", "",
                    "Man charged with murder after crash kills 30-year-old man")                       # other victims
    assert not same("Third DWI-related arrest leads to murder charge in Fort Worth after deadly head-on crash", "", posted)
    assert not same("Mansfield man indicted on murder charge in deadly crash", "", posted)             # newer: an indictment
    assert not same("Man charged with murder after shooting driver following crash", "", posted)
    assert not same("Man charged with murder after fleeing Kennedale police", "", posted)              # no crash
    assert not same("Mansfield man killed in crash after fleeing police", "", posted)                  # no charge


def test_a_second_stations_crash_murder_charge_is_held_as_the_same_news(settings, now):
    """Render 1520 end to end: the second station's account of the chase that ended in a deadly crash, drafted after the first
    went out, is held as news already posted."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["wfaa"] = {"at": (now - timedelta(minutes=10)).isoformat(), "category": "crime", "scope": "dfw",
                                    "title": "Mansfield man charged with murder after deadly crash, police say"}
    state.save()
    settings.max_posts = 1
    told = Story(id="cbs", source="CBS News Texas", source_kind="rss",
                 title="Man charged with murder after fleeing Kennedale police, killing a 79-year-old woman in a crash",
                 summary="A man is charged with murder after police say he fled a Kennedale officer and crashed into another car, "
                         "killing a 79-year-old woman.",
                 url="https://www.cbsnews.com/texas/news/man-charged-murder-after-fleeing-police-crash/",
                 published=now - timedelta(hours=1), category_hint="crime", always_relevant=True)
    report = run(settings, now=now, stories=[told], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: Mansfield man charged with murder") for _, why in report.skipped), \
        report.skipped


def test_one_teams_pro_bowl_selections_are_one_story():
    """Dec 31, render 1493: after WFAA's account of the Cowboys' Pro Bowl selections went out, a station telling the same
    announcement by one player's selection is the same news; a change to the roster, the game, another team's selections and
    "Pro Bowl" as a player's description are not."""
    from ftworthtv.filters import same_pro_bowl_roster
    posted = "Pro Bowl recognizes three Dallas Cowboys stars; Dak Prescott notably absent amid another standout season"
    assert same_pro_bowl_roster("Cowboys' CeeDee Lamb earns fifth Pro Bowl selection", "", posted)
    assert same_pro_bowl_roster("CeeDee Lamb earns fifth Pro Bowl nod", "Dallas Cowboys wide receiver CeeDee Lamb was named "
                                "to the Pro Bowl for the fifth time on Wednesday.", posted)       # the lead names the team
    assert same_pro_bowl_roster("3 Dallas Cowboys named to 2027 Pro Bowl roster", "", posted)
    assert same_pro_bowl_roster("Dak Prescott snubbed again as Cowboys send three to Pro Bowl", "", posted)
    assert not same_pro_bowl_roster("Dak Prescott added to Pro Bowl roster as injury replacement", "", posted)
    assert not same_pro_bowl_roster("CeeDee Lamb withdraws from Pro Bowl Games", "", posted)
    assert not same_pro_bowl_roster("Texans' C.J. Stroud named to Pro Bowl", "", posted)              # another team
    assert not same_pro_bowl_roster("Former Cowboys Pro Bowl guard dies at 60", "", posted)
    assert not same_pro_bowl_roster("Cowboys sign Pro Bowl linebacker to one-year deal", "", posted)
    assert not same_pro_bowl_roster("Cowboys' CeeDee Lamb fined by NFL for taunting", "", posted)
    assert not same_pro_bowl_roster("Cowboys' Lamb earns Pro Bowl nod", "", "Cowboys' Lamb wins Pro Bowl Games MVP")


def test_a_players_pro_bowl_selection_after_the_teams_is_dropped_as_the_same_story(settings, now):
    """Render 1493 end to end: FOX 4's account of one player's selection, after the team's selections went out."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["wfaa"] = {"at": (now - timedelta(minutes=30)).isoformat(), "category": "sports", "scope": "local",
                                    "title": "Pro Bowl recognizes three Dallas Cowboys stars; Dak Prescott notably absent "
                                             "amid another standout season"}
    state.save()
    settings.max_posts = 1
    again = Story(id="fox4", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                  title="Cowboys' CeeDee Lamb earns fifth Pro Bowl selection",
                  summary="Dallas Cowboys wide receiver CeeDee Lamb was named to the Pro Bowl for the fifth time in his career.",
                  url="https://www.fox4news.com/sports/cowboys-ceedee-lamb-pro-bowl-selection",
                  published=now - timedelta(minutes=10), category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[again], publisher_name="dryrun")
    assert not report.drafts and any(why.startswith("same story already posted (another outlet or format): Pro Bowl")
                                     for _, why in report.dropped)


def test_students_arriving_at_a_temporary_campus_is_the_same_move():
    """Dec 1, render 443: WFAA's video "Students arrive at temporary campus while their Fort Worth school undergoes emergency
    repairs" was the South Hi Mount Elementary move a third time."""
    from ftworthtv.filters import same_school_move
    posted = "Fort Worth elementary school students face move after safety concerns force campus closure"
    assert same_school_move("Students arrive at temporary campus while their Fort Worth school undergoes emergency repairs", "", posted)
    assert not same_school_move("Arlington students arrive at temporary campus after fire", "", posted)


def test_the_caption_is_read_at_the_time_it_goes_out(settings, now):
    # Dec 3, render 476: CBS's rain story was rendered at 7:43 and queued for 9:41, behind the posts already scheduled, still
    # saying the rain "will become widespread during the morning commute"
    from datetime import datetime as _dt, timezone as _tz
    from ftworthtv.session import build_manifest
    settings.max_posts = 1
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    folder = report.drafts[0].image.path.parent
    data = json.loads((folder / "post.json").read_text())
    data["copy"]["caption"] = ("Rain is quickly moving in from the west and will become widespread during the morning commute. "
                               "It's a First Alert Weather Day due to disruptive heavy rain and some thunderstorms throughout Thursday.")
    if (data.get("story") or {}).get("extra", {}).get("ends"):
        data["story"]["extra"]["ends"] = "2026-12-03T19:30:00-06:00"   # the example alert runs into the evening it is posted on
    (folder / "post.json").write_text(json.dumps(data))
    early, late = _dt(2026, 12, 3, 13, 30, tzinfo=_tz.utc), _dt(2026, 12, 3, 15, 41, tzinfo=_tz.utc)     # 7:30 and 9:41 am Central

    def row(start):
        return [r for r in build_manifest(report.run_dir, settings, branch="renders/t", repo="me/repo", start=start) if not r.get("skip")][0]
    assert "morning commute" in row(early)["metricool"]["post"]["text"]
    out = row(late)
    assert out["metricool"]["post"]["text"].startswith("It's a First Alert Weather Day") and "commute" not in out["caption"]
    assert not out["problems"]
    # a window the caption announces that closes before the post goes out is a problem, not a post
    data["copy"]["caption"] = "Crews will close the ramp between 6 and 9 a.m. Thursday for repairs on the bridge deck over I-30."
    (folder / "post.json").write_text(json.dumps(data))
    assert not any("time window" in p for p in row(early)["problems"])
    assert any("time window has passed by 09:41" in p for p in row(late)["problems"])


def test_the_same_peoples_words_and_one_outlets_article_of_its_video_are_the_same_news(settings, now):
    """Dec 3, render 478: ESPN's "Cowboys' Jones commits to Schottenheimer for rest of season, not beyond" (lead: "Jones said ...
    on Wednesday morning") the morning after CBS Sports' Wednesday post of the same remarks, and WFAA's article on an officer's
    youth mentorship program while WFAA's video of the same interview waited for its slot. `now` is a Thursday."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["cbs"] = {"at": (now - timedelta(hours=20)).isoformat(), "category": "sports", "scope": "local", "kind": "rss",
                                   "source": "CBS Sports", "title": "Cowboys' Jerry Jones says Brian Schottenheimer will finish season, "
                                                                     "won't guarantee 2027 return"}
    state.data["posted"]["kidd"] = {"at": (now - timedelta(hours=26)).isoformat(), "category": "sports", "scope": "local", "kind": "rss",
                                    "source": "ESPN NBA", "title": "Mavericks' Jason Kidd says Kyrie Irving will return Friday"}
    state.data["posted"]["wfaa_video"] = {"at": (now + timedelta(hours=2)).isoformat(), "category": "community", "scope": "local",
                                          "kind": "video", "source": "WFAA",
                                          "title": "Arlington mother said her son's life has improved thanks to a local youth program"}
    state.save()
    settings.max_posts = 3
    espn = Story(id="espn", source="ESPN NFL", source_kind="rss",
                 title="Cowboys' Jones commits to Schottenheimer for rest of season, not beyond",
                 summary="Cowboys owner and general manager Jerry Jones backed Brian Schottenheimer but stopped short of saying the head "
                         "coach definitively would be back in 2027. \"Again, there's a decision I've made, is for him to coach this "
                         "weekend and coach into the rest of the season,\" Jones said on 105.3 The Fan in Dallas on Wednesday morning.",
                 url="https://www.espn.com/nfl/story/_/id/1/cowboys-jerry-jones-backs-brian-schottenheimer", published=now - timedelta(hours=1),
                 category_hint="sports", always_relevant=True)
    nba = Story(id="nba", source="NBC 5 DFW", source_kind="rss", title="Kidd: Irving back for Friday's game against the Lakers",
                summary="Mavericks coach Jason Kidd said on Wednesday that Kyrie Irving will be back for Friday's game against the Lakers.",
                url="https://www.nbcdfw.com/news/sports/nba/kidd-irving/1/", published=now - timedelta(hours=2),
                category_hint="sports", always_relevant=True)
    wfaa = Story(id="wfaa", source="WFAA", source_kind="rss",
                 title="North Texas mother shares how an officer's mentorship program helps troubled teens turn their lives around",
                 summary="For those involved with NEX Metropolitan, celebrating young people's accomplishments is just as important as "
                         "helping them overcome challenges. ARLINGTON, Texas — A veteran Arlington police sergeant is working to reach "
                         "young people, especially troubled teens, through a mentorship program that he started outside his police "
                         "duties. Parents say the program is making a difference. \"My son, both of them have calmed down,\" said "
                         "Erica Goosby, a mother who enrolled her teenage son and nephew in the program.",
                 url="https://www.wfaa.com/article/news/community/north-texas-mother-mentorship/287-1", published=now - timedelta(hours=3),
                 always_relevant=True)
    report = run(settings, now=now, stories=[espn, nba, wfaa], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts
    assert why["espn"].startswith("same news already posted: Cowboys' Jerry Jones says")
    assert why["nba"].startswith("same news already posted: Mavericks' Jason Kidd says")
    assert why["wfaa"].startswith("same news already posted: Arlington mother said")


def test_render_1364_a_story_under_our_headline_its_lead_dates_before_our_post_is_the_news_we_posted(settings, now):
    """Dec 27, render 1364: NBC 5's Sunday copy of the AP's "Cowboys star CeeDee Lamb lets his frustration known over what he
    calls constant NFL fines" ("Lamb said ... Thursday") came 72 hours and 16 minutes after CBS's Thursday post of the same
    remarks, past the three-day window. `now` is a Thursday: the post went out on the Monday."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["cbs"] = {"at": (now - timedelta(hours=72, minutes=16)).isoformat(), "category": "sports", "scope": "local",
                                   "kind": "rss", "source": "CBS News Texas",
                                   "title": "Cowboys star CeeDee Lamb frustrated over what he calls constant NFL fines"}
    state.save()
    settings.max_posts = 3
    lead = ("A day after his post on X, CeeDee Lamb says he has been fined after all 14 games for issues from blocks to cleats, "
            "socks and celebrations. CeeDee Lamb is at wit's end over fines from the NFL, and the Dallas Cowboys receiver is "
            "frustrated enough to believe the league is picking on one of its biggest stars. \u201cSure,\u201d Lamb said when "
            "asked that very question {day}.")

    def story(sid, day):
        return Story(id=sid, source="NBC 5 DFW", source_kind="rss",
                     title="Cowboys star CeeDee Lamb lets his frustration known over what he calls constant NFL fines",
                     summary=lead.format(day=day), url=f"https://www.nbcdfw.com/news/sports/blue-star/cowboys-ceedee-lamb-fines/{sid}/",
                     published=now - timedelta(hours=1), category_hint="sports", always_relevant=True)

    report = run(settings, now=now, stories=[story("old", "Monday")], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts and why.get("old", "").startswith("same news already posted: Cowboys star CeeDee Lamb frustrated"), \
        (why, report.dropped)
    # what he says after our post went out is news of its own
    report = run(settings, now=now, stories=[story("new", "Wednesday")], publisher_name="dryrun")
    assert not any(r.startswith("same news already posted") for s, r in report.skipped if s.id == "new"), report.skipped


def test_a_texas_wide_story_its_lead_makes_a_crime_meets_the_other_metro_rule(settings, now, monkeypatch):
    """Dec 3, render 479: KHOU's Supreme Court story passed the filter as "other" on its feed teaser and became crime on its
    lead: a Texas-wide story the lead makes a crime, a crash or a fire meets the same rule as one whose teaser did."""
    from datetime import timedelta
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    def story(sid, title):
        return Story(id=sid, source="KHOU 11 Houston", source_kind="rss", url=f"https://www.khou.com/article/news/local/x/285-{sid}",
                     published=now - timedelta(hours=1), title=title, summary="A Texas family is asking the public for help.")

    def lead(s, min_len=160):
        s.summary = ("HOUSTON — Police say the 19-year-old was shot and killed after leaving a party in southeast Houston in June, and "
                     "no one has been arrested. His mother is asking anyone with information to call Crime Stoppers.")
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    settings.offline = False
    report = run(settings, now=now, stories=[story("khou1", "Texas family pleads for answers months after son never came home")],
                 publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "khou1" and r == "other-metro crime, not statewide" for s, r in report.skipped)
    # Dec 31, render 1481: a headline about a son's disappearance is the crime desk's on its own, and goes at the filter
    report = run(settings, now=now, stories=[story("khou2", "Texas family pleads for answers months after son's disappearance")],
                 publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "khou2" and r == "other-metro crime, not statewide" for s, r in report.dropped), report.dropped


def test_render_1226_another_metros_story_its_lead_makes_a_crime_is_dropped_before_the_crime_cap_holds_it(settings, now, monkeypatch):
    """Dec 24, render 1226: CBS News Texas's (AP) Laredo warehouse collapse passed the filter as "other" on its feed line and
    became crime on its lead, when the day's crime posts were used up: it was held as "daily cap for crime reached", which keeps
    a story for the next day's render. Another metro's crime is dropped for good; the other-metro rule is asked first."""
    from datetime import timedelta
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.sources.article as article
    settings.brand.setdefault("content_mix", {})["caps_per_day"] = {"crime": 2}
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    for i in range(2):                                                   # the day's two crime posts, one from Dallas
        c = Story(id=f"c{i}", source="FOX 4 Dallas-Fort Worth", source_kind="rss", url=f"https://www.fox4news.com/news/c{i}",
                  title=("Fort Worth man arrested in deadly shooting", "Dallas man charged in robbery")[i], summary="",
                  published=now - timedelta(hours=4), category_hint="crime")
        state.record(PostDraft(story=c, copy=PostCopy(category="crime", headline="h", caption="c", first_comment=""), writer="template"),
                     PublishResult(ok=True, publisher="dryrun", post_id=str(i)), now - timedelta(hours=4), day)
    state.save()
    story = Story(id="khou2", source="KHOU 11 Houston", source_kind="rss", url="https://www.khou.com/article/news/local/y/285-2",
                  published=now - timedelta(hours=1), title="Texas family pleads for answers months after son never came home",
                  summary="A Texas family is asking the public for help.")

    def lead(s, min_len=160):
        s.summary = ("HOUSTON — Police say the 19-year-old was shot and killed after leaving a party in southeast Houston in June, and "
                     "no one has been arrested. His mother is asking anyone with information to call Crime Stoppers.")
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = [r for s, r in report.skipped if s.id == "khou2"]
    assert not report.drafts and why == ["other-metro crime, not statewide"], why


def test_render_690_a_story_its_lead_makes_weather_meets_the_weather_holds(settings, now, monkeypatch):
    """Dec 9, render 690: CBS News Texas's "North Texas to warm slightly over the next few days as wind picks up" read as
    "other" on its title and teaser, became weather on its article lead, and was drafted 4 h 50 min after WFAA's weather video
    went out: the weather holds ran under the teaser's category, and the writer kept the lead's weather, so the re-check after
    the writer saw no change. A story whose category changed after the holds ran meets them again."""
    from datetime import timedelta
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    day = now.astimezone(settings.tz).date().isoformat()
    state = State(settings.state_path)
    wfaa = Story(id="wfaa1", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=YQIFM1BGUkc",
                 published=now - timedelta(hours=5), title="DFW Weather: Heading into a warm-up before another major cool-down",
                 summary="", extra={"scope": "dfw"})
    state.record(PostDraft(story=wfaa, copy=PostCopy(category="weather", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), now - timedelta(hours=4, minutes=50), day)
    state.save()
    story = Story(id="cbs1", source="CBS News Texas", source_kind="rss",
                  url="https://www.cbsnews.com/texas/news/north-texas-dfw-weather-forecast-12-9-2026/",
                  published=now - timedelta(minutes=10),
                  title="North Texas to warm slightly over the next few days as wind picks up",
                  summary="Highs warm into the mid-60s.", extra={"scope": "dfw"})

    def lead(s, min_len=160):
        s.summary = ("By this afternoon, highs will warm into the mid-60s, and we'll stay in the 60s for a few days. North Texas "
                     "was less cold Wednesday morning, with temperatures in the 30s and 40s. A weak front moves through but doesn't do "
                     "much to the temperatures. Expect an uptick in winds over the next couple of days with gusts between 15 and 25 mph.")
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)     # no photo search: the hold comes first
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts, why
    assert why.get("cbs1") == "a weather story already went out in the last six hours"


def test_render_534_session_queue_leaves_time_to_look(settings, now, monkeypatch):
    """Dec 4, renders 530 and 534: the queue proposed six minutes after it ran, and the session had to push the post back by hand
    both times; a proposal now leaves twelve minutes for the review and falls on a whole minute."""
    from datetime import datetime, timezone
    from ftworthtv import session
    from ftworthtv.session import build_manifest

    class QueueClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 5, 1, 42, 58, 562834, tzinfo=timezone.utc)      # 7:42:58 pm Central
    monkeypatch.setattr(session, "datetime", QueueClock)
    settings.max_posts = 1
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    live = [r for r in build_manifest(report.run_dir, settings, branch="renders/t", repo="me/repo") if not r.get("skip")]
    assert live[0]["at"] == "2026-12-04T19:55:00-06:00"
    assert live[0]["metricool"]["post"]["publicationDate"]["dateTime"] == "2026-12-04T19:55:00"


def test_render_636_a_third_write_up_of_one_street_racing_death_is_the_same_news(settings, now):
    """Dec 7, render 636: CBS's "Pedestrian killed in street racing incident, Fort Worth police say" went out 20 hours before NBC
    5's "Teen killed in suspected Fort Worth street racing crash days before 20th birthday" was drafted."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["cbs"] = {"at": (now - timedelta(hours=20, minutes=15)).isoformat(), "category": "crime", "scope": "local",
                                   "title": "Pedestrian killed in street racing incident, Fort Worth police say"}
    state.save()
    settings.max_posts = 1
    nbc = Story(id="nbc", source="NBC 5 DFW", source_kind="rss",
                title="Teen killed in suspected Fort Worth street racing crash days before 20th birthday",
                summary=("Police say Alejandro Martinez was on foot when he was struck by a suspected street racer who did not stop to "
                         "help. A suspected street racing crash in Fort Worth left a 19-year-old dead and another teen facing "
                         "criminal charges. A 19-year-old driver was arrested on a charge of racing on highway causing serious "
                         "bodily injury, according to online court records."),
                url="https://www.nbcdfw.com/news/local/teen-killed-in-suspected-fort-worth-street-racing-crash-days-before-20th-birthday/4115397/",
                published=now - timedelta(hours=1), always_relevant=True)
    report = run(settings, now=now, stories=[nbc], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: Pedestrian killed in street racing") for _, why in report.skipped), report.skipped


def test_render_647_a_second_video_of_one_derailment_is_the_same_news(settings, now):
    """Dec 8, render 647: WFAA's YouTube "Several train cars derailed in Saginaw along Business 287. Crews are working to upright
    the cars…" was drafted for 8:57 am, two hours after the station's "Train derails in Saginaw overnight" went out."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["wfaa-1"] = {"at": (now - timedelta(hours=2, minutes=5)).isoformat(), "category": "other", "scope": "local",
                                      "title": "Train derails in Saginaw overnight"}
    state.save()
    settings.max_posts = 1
    video = Story(id="wfaa-2", source="WFAA", source_kind="video",
                  title="Several train cars derailed in Saginaw along Business 287. Crews are working to upright the cars…",
                  summary="Several train cars derailed in Saginaw along Business 287. Crews are working to upright the cars and set "
                          "them back on the track.",
                  url="https://www.youtube.com/watch?v=XRoHeAm_DUY", published=now - timedelta(hours=1), always_relevant=True)
    report = run(settings, now=now, stories=[video], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: Train derails in Saginaw") for _, why in report.skipped), report.skipped


def test_render_672_a_hall_of_fame_vote_told_again_is_the_same_news(settings, now):
    """Dec 8, render 672: MLB.com's "Bochy's return to manage Rangers helped him earn unanimous HOF election" was drafted for
    8:21 pm, 33 hours after "Former Texas Rangers manager Bruce Bochy elected to National Baseball Hall of Fame" went out."""
    from datetime import timedelta
    from ftworthtv.filters import same_honor
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Former Texas Rangers manager Bruce Bochy elected to National Baseball Hall of Fame"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["hof"] = {"at": (now - timedelta(hours=33, minutes=30)).isoformat(), "category": "sports", "scope": "dfw",
                                   "title": posted}
    state.save()
    settings.max_posts = 1
    feature = Story(id="mlb-bochy", source="Texas Rangers (MLB.com)", source_kind="rss",
                    title="Bochy's return to manage Rangers helped him earn unanimous HOF election",
                    summary="Bruce Bochy was undoubtedly a Hall of Famer well before he even stepped onto the podium at Globe Life Field "
                            "and was introduced as the 20th full-time manager of the Texas Rangers in October 2022.",
                    url="https://www.mlb.com/rangers/news/bruce-bochy-on-managing-rangers-after-hall-of-fame-election",
                    published=now - timedelta(minutes=20), category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[feature], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: Former Texas Rangers manager Bruce Bochy") for _, why in report.skipped), \
        report.skipped
    # the same vote told by another outlet, in title case or naming both managers, is that news too
    for t in ("Former managers Bochy, Baker unanimously voted into baseball's Hall of Fame",
              "Bochy's Return To Manage Rangers Helped Him Earn Unanimous HOF Election"):
        assert same_honor(t, "", posted), t
    # another person voted in, a finalist still in the voting, or the same man in other news is not
    for t, other in (("Dusty Baker elected to Baseball Hall of Fame", posted),
                     ("Gary Patterson Inducted to College Football Hall of Fame Class of 2026",
                      "Andy Dalton Elected To College Football Hall Of Fame"),
                     ("Big Ben, Peterson, Gronk, AB, Sherman advance in Pro Football HOF voting",
                      "Adrian Peterson elected to Pro Football Hall of Fame"),
                     ("Rangers' Bochy to retire after season", posted)):
        assert not same_honor(t, "", other), t


def test_render_675_an_owners_backing_said_again_within_the_week_is_the_same_news(settings, now):
    """Dec 8, render 675: NBC 5's "Jerry Jones insists that Brian Schottenheimer will finish the season for the fading Cowboys"
    came six days after "Cowboys' Jerry Jones says Brian Schottenheimer will finish season, won't guarantee 2027 return" went out."""
    from datetime import timedelta
    from ftworthtv.filters import same_backing
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Cowboys' Jerry Jones says Brian Schottenheimer will finish season, won't guarantee 2027 return"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["backing"] = {"at": (now - timedelta(days=6, hours=2)).isoformat(), "category": "sports", "scope": "dfw",
                                       "title": posted}
    state.save()
    settings.max_posts = 1
    story = Story(id="nbc-jones", source="NBC 5 DFW", source_kind="rss",
                  title="Jerry Jones insists that Brian Schottenheimer will finish the season for the fading Cowboys",
                  summary="Jerry Jones is getting more agitated with questions about the future of Dallas Cowboys coach Brian "
                          "Schottenheimer. Jones' stance hadn't changed, though. Schottenheimer will coach to the end of his second "
                          "season, even though he's one defeat from clinching another losing record.",
                  url="https://www.nbcdfw.com/news/sports/blue-star/jerry-jones-brian-schottenheimer-season-cowboys/4115636/",
                  published=now - timedelta(minutes=30), category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: Cowboys' Jerry Jones says Brian Schottenheimer")
               for _, why in report.skipped), report.skipped
    # the same backing worded another way is that news too
    assert same_backing("Jones backs Schottenheimer for the rest of the season despite 36-10 loss", posted)
    # the coach let go, or another owner backing another coach, is news
    for t, other in (("Jerry Jones fires Brian Schottenheimer after Cowboys' loss to Rams", posted),
                     ("Cowboys part ways with Brian Schottenheimer; Jerry Jones names interim coach", posted),
                     ("Jerry Jones insists that Brian Schottenheimer will finish the season",
                      "Texans owner Cal McNair backs DeMeco Ryans for the rest of the season")):
        assert not same_backing(t, other), t


def _render_884_weather(now):
    from datetime import timedelta
    from ftworthtv.models import Story
    fox4 = Story(id="9623c2c18a106542", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                 url="https://www.fox4news.com/weather/dallas-weather-sunshine-returns-today-cedar-fever-flares-up-ahead-another-cold-front",
                 published=now - timedelta(minutes=56),
                 title="Dallas Weather: Sunshine returns today, 'Cedar Fever' flares up ahead of another cold front",
                 summary="North Texans are waking up to freezing temperatures across much of the region this morning before "
                         "sunshine helps afternoon highs climb back to near normal.",
                 extra={"feed_title": "Latest News | FOX 4 News", "national": False, "feed_tags": [], "scope": "dfw"})
    cbs = Story(id="d2f8c2655e62b32b", source="CBS News Texas", source_kind="rss",
                url="https://www.cbsnews.com/texas/news/dfw-north-texas-weather-forecast-12-15-2026/",
                published=now - timedelta(minutes=2),
                title="Cool and sunny Tuesday for North Texas ahead of a gusty Wednesday",
                summary="Tuesday in North Texas is set to feature abundant sunshine, with temperatures climbing to an afternoon "
                        "average of 57 degrees. Winds will be from the northwest at around 5 to 10 mph. Wednesday will start cool, "
                        "but afternoon temperatures will be warmer than average, topping out in the mid-60s due to compressional "
                        "heating ahead of the cold front.",
                extra={"feed_title": "Home - CBS Texas", "national": False, "feed_tags": ["Local News", "Weather"], "scope": "dfw"})
    return fox4, cbs


def test_render_884_one_weather_story_a_run_and_the_one_with_a_picture_goes(settings, monkeypatch):
    """Dec 15, render 884: one run drafted FOX 4's "Dallas Weather: Sunshine returns today ..." for 7:43 as a text card and CBS
    News Texas's "Cool and sunny Tuesday for North Texas ahead of a gusty Wednesday" for 8:33 with downtown Fort Worth under a
    clear sky; the weather holds read only what had gone out before the run, and the session kept CBS's by hand."""
    from datetime import datetime, timedelta, timezone
    from PIL import Image
    from ftworthtv.models import ImageAsset
    import ftworthtv.pipeline as pipeline
    now = datetime(2026, 12, 15, 12, 42, tzinfo=timezone.utc)          # 6:42 am Central, a Tuesday
    fox4, cbs = _render_884_weather(now)

    def plan(draft, settings, state, workdir, exclude_photos=None):
        workdir.mkdir(parents=True, exist_ok=True)
        path = workdir / "post.jpg"
        Image.new("RGB", (64, 40), "white").save(path)
        if draft.story.id == fox4.id:                                    # no picture of the day: a text card
            return ImageAsset(path=path, credit="", license="placeholder", provider="card")
        return ImageAsset(path=path, credit="Photo: DerekAyala27 via Wikimedia Commons (CC BY 4.0)", license="wikimedia-cc",
                          provider="library", photo_id="lib:downtown-fort-worth", subject="beat:sunshine")
    monkeypatch.setattr(pipeline, "plan_image", plan)
    monkeypatch.setenv("FTWTV_NON_LOCAL_PER_RUN", "2")
    settings.max_posts = 3
    first = []
    for minutes in (2, 300):                 # CBS's forecast ranked first (skipped at once), then FOX 4's (drafted, then dropped)
        cbs.published = now - timedelta(minutes=minutes)
        report = run(settings, now=now, stories=[fox4, cbs], publisher_name="dryrun")
        why = {s.id: r for s, r in report.skipped}
        assert [d.story.id for d in report.drafts] == [cbs.id], why
        assert why[fox4.id] == "a weather story already chosen this run: " + cbs.title[:60]
        assert report.drafts[0].scheduled_at is None                        # spaced again: it goes first
        assert not list(report.run_dir.glob("*-dallas-weather-*"))          # the session's queue reads every folder
        first.append(report.drafts[0].image.path.parent.name)
    assert first[0].startswith("01-cool-and-sunny") and first[1].startswith("02-cool-and-sunny"), first


def test_render_884_the_run_keeps_its_first_weather_story_when_none_has_a_picture(settings, now, tmp_path):
    from datetime import timedelta
    from types import SimpleNamespace
    from ftworthtv.models import ImageAsset, PostCopy, PostDraft, Story
    from ftworthtv.pipeline import _one_weather_story_per_run
    fox4, cbs = _render_884_weather(now)
    run_dir = tmp_path / "run"
    gap = timedelta(minutes=25)

    def draft(story, n, category="weather", provider="card", mode="photo"):
        folder = run_dir / f"{n:02d}-{story.id}"
        folder.mkdir(parents=True)
        (folder / "post.jpg").write_bytes(b"jpg")
        image = ImageAsset(path=folder / "post.jpg", credit="", license="placeholder", provider=provider)
        return PostDraft(story=story, copy=PostCopy(category=category, headline="h", caption="c"), writer="template",
                         mode=mode, image=image, scheduled_at=now + gap * (n - 1) if n > 1 else None)
    crash = Story(id="crash1", source="NBC 5", source_kind="rss", url="https://example.com/crash", published=now,
                  title="Crash closes I-30 in west Fort Worth", summary="A crash closed I-30.", extra={"scope": "local"})
    drafts = [draft(fox4, 1), draft(crash, 2, category="traffic"), draft(cbs, 3)]
    report = SimpleNamespace(skipped=[])
    kept = _one_weather_story_per_run(drafts, report, now, gap, run_dir)
    assert [d.story.id for d in kept] == [fox4.id, crash.id]                    # no picture either way: the first stays
    assert report.skipped == [(cbs, "a weather story already chosen this run: " + fox4.title[:60])]
    assert not (run_dir / f"03-{cbs.id}").exists() and (run_dir / f"01-{fox4.id}").exists()
    assert kept[1].scheduled_at == now + gap
    # one weather story, or an urgent one beside a forecast, is left alone
    urgent = Story(id="warn1", source="NBC 5", source_kind="rss", url="https://example.com/warn", published=now,
                   title="BREAKING: Tornado warning for Tarrant County", summary="A tornado warning.", extra={"scope": "local"})
    assert urgent.is_urgent
    alone = [draft(urgent, 4), draft(cbs, 5, provider="library")]
    assert _one_weather_story_per_run(alone, SimpleNamespace(skipped=[]), now, gap, run_dir) == alone


def test_session_pull_forgets_a_post_pulled_back_to_a_draft(settings, now):
    """Dec 16, morning check-in: CBS's YouTube "First burn unit opens in Tarrant County" was scheduled for 8:34 am and
    recorded, then pulled back to a Metricool draft as a repeat of the Report's burn-unit story the evening before. The
    pull leaves the posted memory, the day's counts and the review log of the posts that went out, and stays a skip."""
    import json as _json
    from datetime import timedelta
    from ftworthtv.session import build_manifest, pull_posted, record_posted
    from ftworthtv.state import State
    settings.max_posts = 2
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    live = [r for r in build_manifest(report.run_dir, settings, branch="renders/t", repo="me/repo", start=now) if not r.get("skip")]
    first, second = live[0]["story_id"], live[1]["story_id"]
    early, late = now + timedelta(minutes=10), now + timedelta(minutes=40)
    assert record_posted(report.run_dir, settings, {first: {"post_id": "1", "at": early.isoformat()},
                                                     second: {"post_id": "2", "at": late.isoformat()}}) == 2
    day = now.astimezone(settings.tz).date().isoformat()
    before = State(settings.state_path)
    cat = before.data["posted"][second]["category"]
    counts = (before.posts_on(day), before.posts_on_by_category(day, cat), before.total_posts)
    assert pull_posted(settings, second, "a repeat: the burn unit went out last night", now=now)["post_id"] == "2"
    state = State(settings.state_path)
    assert not state.has(second) and state.has(first) and state.skipped(second)
    assert state.data["skipped"][second]["reason"].startswith("a repeat")
    assert (state.posts_on(day), state.posts_on_by_category(day, cat), state.total_posts) == tuple(c - 1 for c in counts)
    assert state.last_post_at == early                                    # the latest post is the one before it now
    rows = [_json.loads(x) for x in (settings.state_path.parent / "review" / f"{day}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["post_id"] for r in rows] == ["1"]
    assert pull_posted(settings, second, "again", now=now) is None        # pulling twice changes nothing
    assert State(settings.state_path).posts_on(day) == counts[0] - 1


def test_dec16_a_station_video_of_a_new_burn_unit_is_the_report_story_again(settings, now):
    """Dec 16, morning check-in: CBS Texas's YouTube "First burn unit opens in Tarrant County" was scheduled for 8:34 am, 14
    hours after the Fort Worth Report's "Texas Health expands capacity for burn care with opening of dedicated unit" went
    out, and was pulled back to a draft."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["fwr-burn"] = {"at": (now - timedelta(hours=14, minutes=40)).isoformat(), "category": "business",
                                        "scope": "local",
                                        "title": "Texas Health expands capacity for burn care with opening of dedicated unit"}
    state.save()
    settings.max_posts = 1
    video = Story(id="cbs-burn", source="CBS Texas", source_kind="video", title="First burn unit opens in Tarrant County",
                  summary="Trevor Sochocki gets a closer look from Texas Health Harris Methodist Hospital.",
                  url="https://www.youtube.com/watch?v=qycXKdXzrXo", published=now - timedelta(minutes=25),
                  extra={"video_id": "qycXKdXzrXo", "channel": "CBS Texas", "scope": "local"}, always_relevant=True)
    report = run(settings, now=now, stories=[video], publisher_name="dryrun")
    assert not report.drafts
    assert any(why.startswith("same news already posted: Texas Health expands capacity for burn care") for _, why in report.skipped), \
        report.skipped


def test_render_1041_a_local_breaking_video_whose_share_is_spent_goes_out_as_a_text_card(settings, now):
    """Dec 19, render 1041: WFAA's YouTube "Firefighters from multiple agencies responding to fire near southwest Fort Worth",
    the run's best-scored local story, was skipped because the day's two video shares were used. A local breaking, crime or
    traffic video whose link share is spent goes out as a text card (an original post, never a link post, spending no video
    share); a video of anything else still waits for tomorrow's shares."""
    from datetime import timedelta
    from ftworthtv.models import Story
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False
    settings.max_posts = 2
    settings.sources.setdefault("youtube", {})["max_per_day"] = 0
    fire = Story(id="fire", source="WFAA", source_kind="video",
                 title="Firefighters from multiple agencies responding to fire near southwest Fort Worth",
                 summary="Firefighters from Fort Worth, Everman, Edgecliff Village and other cities are responding to the incident.",
                 url="https://www.youtube.com/watch?v=fx5c90l5G-o", published=now - timedelta(minutes=30), always_relevant=True)
    lights = Story(id="lights", source="City of Fort Worth", source_kind="video", title="Fort Worth lights its holiday tree at City Hall",
                   summary="The City of Fort Worth lit its holiday tree outside City Hall with music from local schools.",
                   url="https://www.youtube.com/watch?v=abc", published=now - timedelta(minutes=40), always_relevant=True,
                   category_hint="community")
    report = run(settings, now=now, stories=[fire, lights], publisher_name="dryrun")
    drafts = {d.story.id: d for d in report.drafts}
    assert "fire" in drafts, (report.skipped, report.dropped)
    assert drafts["fire"].mode == "photo" and drafts["fire"].link is None and drafts["fire"].image.provider == "card"
    caption = drafts["fire"].copy.caption or ""
    # a text card has nothing to watch: the description alone, the station credited in the first comment
    assert "WATCH" not in caption and "Video:" not in caption and "Edgecliff Village" in caption, caption
    assert "youtube.com/watch?v=fx5c90l5G-o" in (drafts["fire"].copy.first_comment or "")
    assert "lights" not in drafts
    assert any(s.id == "lights" and r.startswith("video share used") for s, r in report.skipped) or \
        any(s.id == "lights" for s, r in report.dropped)


def test_render_1096_a_game_result_a_day_late_is_not_queued(settings, tmp_path):
    """Dec 20, render 1096: ESPN's "Miami rallies from brink, stuns Texas Tech in 2OT to reach CFP quarterfinals" (Saturday
    night's game, in the feed since 1:23 am Sunday and re-dated 12:27 pm) waited all Sunday behind the day's DFW/Texas share,
    and the 10:13 pm render queued it for 6:30 Monday morning, 33 hours after the final whistle. Its lead names no day for the
    two-days-back check to read: a game's result going out more than sixteen hours after the feed carried it is a day late."""
    import json as _json
    from datetime import datetime, timezone

    from PIL import Image

    from ftworthtv.filters import RESULT_FRESH_HOURS, game_result, late_result
    from ftworthtv.session import build_manifest
    title = "Miami rallies from brink, stuns Texas Tech in 2OT to reach CFP quarterfinals"
    lead = ("With a 3.3% chance to win in the final minute of regulation, Miami rallied behind Darian Mensah to beat Texas Tech "
            "35-33 and set up a CFP quarterfinal with Utah.")
    fed = datetime(2026, 12, 20, 18, 27, 3, tzinfo=timezone.utc)                  # 12:27 pm Sunday, the feed's date
    assert RESULT_FRESH_HOURS == 16 and game_result(title, lead)
    assert late_result(title, lead, fed, datetime(2026, 12, 21, 12, 30, tzinfo=timezone.utc))      # 6:30 am Monday
    assert not late_result(title, lead, fed, datetime(2026, 12, 21, 4, 27, tzinfo=timezone.utc))   # 10:27 pm Sunday
    # Sunday night's game queued for Monday's first slot is the next morning's news
    snf = "Cowboys beat Eagles 27-24 on Sunday Night Football"
    assert not late_result(snf, "Dallas beat Philadelphia 27-24.", datetime(2026, 12, 21, 4, 35, tzinfo=timezone.utc),
                           datetime(2026, 12, 21, 12, 30, tzinfo=timezone.utc))
    # news of its own under a score, a preview, or a story with no score is no game's result
    assert not game_result("Source: Cowboys' Pickens benched for 1st series for disciplinary reasons", "Pickens was benched in the 31-17 loss.")
    assert not game_result("Texas Tech's Joey McGuire discusses playoff rematch, quarterback change", "McGuire spoke Monday.")
    assert not late_result(title, lead, None, datetime(2026, 12, 21, 12, 30, tzinfo=timezone.utc))

    run_dir = tmp_path / "out" / "runs" / "20261220-221354"
    folder = run_dir / "01-miami-rallies-from-brink"
    folder.mkdir(parents=True)
    Image.new("RGB", (108, 135), "white").save(folder / "post.jpg")
    _json.dump({"story": {"id": "23772d57b64093a6", "source": "ESPN College Football", "source_kind": "rss", "title": title,
                          "summary": lead, "url": "https://www.espn.com/college-football/story/_/id/50835070/x",
                          "published": fed.isoformat(), "category_hint": "sports", "extra": {"scope": "texas"}},
                "copy": {"category": "sports", "headline": title, "caption": lead, "first_comment": "Source: ESPN"},
                "writer": "template", "mode": "photo",
                "image": {"path": "post.jpg", "credit": "Card: FWD", "license": "", "provider": "card"}},
               (folder / "post.json").open("w", encoding="utf-8"))
    late = datetime(2026, 12, 21, 4, 45, tzinfo=timezone.utc)                     # 10:45 pm Sunday: the next slot is 6:30 Monday
    row = [r for r in build_manifest(run_dir, settings, branch="renders/t", repo="me/repo", start=late) if not r.get("skip")][0]
    assert row["at"].startswith("2026-12-21T06:30"), row["at"]
    assert any("a day late" in p for p in row["problems"]), row["problems"]
    early = datetime(2026, 12, 21, 4, 0, tzinfo=timezone.utc)                     # 10:00 pm Sunday: it goes out that night
    row = [r for r in build_manifest(run_dir, settings, branch="renders/t", repo="me/repo", start=early) if not r.get("skip")][0]
    assert row["at"].startswith("2026-12-20T22:"), row["at"]
    assert not any("a day late" in p for p in row["problems"]), row["problems"]


def test_render_1521_a_video_counts_its_age_at_the_time_its_post_goes_out(settings, now, tmp_path):
    """Jan 1, render 1521: CBS Texas's YouTube "Watching the first weekend of 2027 for rain, thunderstorms in North Texas",
    posted at 9:37 pm on New Year's Eve, was 11 hours 35 minutes old when the 9:12 am render read it, inside the twelve hours
    a video stays news, and was queued for 11:11 behind the posts scheduled ahead: 13 hours 34 minutes after it was posted,
    the day after. A video is news the day it is posted: its age counts at the time its link share goes out."""
    import json as _json
    from dataclasses import replace
    from datetime import datetime, timedelta, timezone

    from ftworthtv.filters import late_video
    from ftworthtv.models import Story
    from ftworthtv.session import build_manifest
    from ftworthtv.state import State
    title = "Watching the weekend for rain, thunderstorms in North Texas"
    lead = "Watching the weekend for rain and the possibility of thunderstorms in North Texas."
    posted = datetime(2027, 1, 1, 3, 37, 27, tzinfo=timezone.utc)                  # 9:37 pm New Year's Eve
    video = Story(id="v", source="CBS Texas", source_kind="video", title=title, summary=lead,
                  url="https://www.youtube.com/watch?v=abc", published=posted)
    eleven_eleven = datetime(2027, 1, 1, 17, 11, tzinfo=timezone.utc)
    assert round(late_video(video, eleven_eleven, 12), 1) == 13.6
    assert late_video(video, datetime(2027, 1, 1, 14, 37, tzinfo=timezone.utc), 12) == 0          # 8:37 am: 11 hours on
    assert late_video(replace(video, published=None), eleven_eleven, 12) == 0
    assert late_video(replace(video, source_kind="rss"), eleven_eleven, 12) == 0                   # an article has its own rules

    # the render: a video 11 1/2 hours old drafts when its post would go out now, and is held when the posts already
    # scheduled put its slot past the twelve hours
    def forecast(n: int) -> Story:
        return Story(id=f"w{n}", source="CBS Texas", source_kind="video", title=title, summary=lead,
                     url=f"https://www.youtube.com/watch?v=wx{n}", published=now - timedelta(hours=11, minutes=30),
                     extra={"video_id": f"wx{n}", "channel": "CBS Texas", "scope": "local"}, always_relevant=True)
    report = run(settings, now=now, stories=[forecast(1)], publisher_name="dryrun")
    assert [d.story.id for d in report.drafts] == ["w1"], (report.skipped, report.dropped)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["last_post_at"] = (now + timedelta(hours=1)).isoformat()          # the session's posts run to an hour from now
    state.save()
    report = run(settings, now=now, stories=[forecast(2)], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "w2" and r.startswith("a video is news the day it is posted") for s, r in report.skipped), report.skipped

    # the queue: the same video drafted at 9:12 goes out at 9:12 with nothing ahead of it, and is a problem at 11:11
    run_dir = tmp_path / "out" / "runs" / "20270101-091251"
    folder = run_dir / "01-watching-the-weekend-for-rain"
    folder.mkdir(parents=True)
    _json.dump({"story": {"id": "v1", "source": "CBS Texas", "source_kind": "video", "title": title, "summary": lead,
                          "url": video.url, "published": posted.isoformat(),
                          "extra": {"video_id": "abc", "channel": "CBS Texas", "scope": "dfw"}},
                "copy": {"category": "weather", "headline": title, "caption": f"WATCH: {title}\n\nVideo: CBS Texas on YouTube",
                         "first_comment": f"Source: CBS Texas on YouTube {video.url}"},
                "writer": "template", "mode": "link", "link": video.url, "image": None},
               (folder / "post.json").open("w", encoding="utf-8"))
    render = datetime(2027, 1, 1, 15, 12, tzinfo=timezone.utc)                    # 9:12 am
    state = State(settings.state_path)
    state.data["posted"] = {}
    state.save()
    row = [r for r in build_manifest(run_dir, settings, branch="renders/t", repo="me/repo", start=render) if not r.get("skip")][0]
    assert row["at"].startswith("2027-01-01T09:12"), row["at"]
    assert not any("a video is news the day it is posted" in p for p in row["problems"]), row["problems"]
    state.data["posted"] = {"earlier": {"at": "2027-01-01T10:46:00-06:00"}}      # the morning's posts scheduled to 10:46
    state.save()
    row = [r for r in build_manifest(run_dir, settings, branch="renders/t", repo="me/repo", start=render) if not r.get("skip")][0]
    assert row["at"].startswith("2027-01-01T11:11"), row["at"]
    assert any("a video is news the day it is posted" in p for p in row["problems"]), row["problems"]


def test_render_1138_a_result_the_article_lead_dates_days_back_is_skipped(settings, now, monkeypatch):
    """Dec 22, render 1138: WFAA's (AP) "Jake Oettinger has NHL-best 6th shutout in Stars' 3-0 win over Maple Leafs" passed the
    filter on its feed teaser, cut at "... beat the Toronto Maple Leafs 3-0 on...", and the lead the page gave put the game on
    "Wednesday night", thirteen days back: the feed had re-dated the recap. The check for a result dated two days back runs
    again on the lead (the fixture's now is a Thursday: Monday is three days back, Wednesday the night before)."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import STALE_RESULT_LEAD
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    title = "Jake Oettinger has NHL-best 6th shutout in Stars' 3-0 win over Maple Leafs"
    teaser = ("Jake Oettinger stopped 29 shots for his NHL-leading sixth shutout of the season, his career high, and the Dallas "
              "Stars beat the Toronto Maple Leafs 3-0 on...")

    def story():
        return Story(id="wfaa1", source="WFAA Sports", source_kind="rss", title=title, summary=teaser,
                     url="https://www.wfaa.com/article/sports/nhl/stars/jake-oettinger-shutout-stars-maple-leafs/616-1",
                     published=now - timedelta(minutes=30), extra={"scope": "dfw"})

    def lead_on(day):
        def lead(s, min_len=160):
            s.summary = (f"DALLAS (AP) — Jake Oettinger stopped 30 shots for his NHL-leading sixth shutout of the season, his career "
                         f"high, and the Dallas Stars beat the Toronto Maple Leafs 3-0 on {day} night. Tyler Seguin, Nils Lundqvist "
                         f"and Jason Robertson scored.")
            return s
        return lead

    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    settings.offline = False
    monkeypatch.setattr(article, "enrich_summary", lead_on("Monday"))
    report = run(settings, now=now, stories=[story()], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts and why.get("wfaa1") == STALE_RESULT_LEAD, why
    monkeypatch.setattr(article, "enrich_summary", lead_on("Wednesday"))
    report = run(settings, now=now, stories=[story()], publisher_name="dryrun")
    assert {s.id: r for s, r in report.skipped}.get("wfaa1") != STALE_RESULT_LEAD


def test_render_1139_a_wire_story_its_page_dates_days_back_is_skipped(settings, now, monkeypatch):
    """Dec 22, render 1139: WFAA's feed dated the AP's "Stars' Mikko Rantanen goes on injured reserve after taking a puck to
    the left hand" 7:21 am Tuesday, its last edit; the page was published 8:14 pm Sunday, before the Stars' rematch at
    Winnipeg it says the coach spoke ahead of. The article page's date decides, and the window is the render's."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import REDATED_TOO_OLD
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    title = "Stars' Mikko Rantanen goes on injured reserve after taking a puck to the left hand"
    lead = ("WINNIPEG, Manitoba (AP) — Mikko Rantanen could be out long term after the Dallas Stars put the Finnish forward on "
            "injured reserve. Rantanen took a puck to the left hand off a stick from teammate Wyatt Johnston at Winnipeg. "
            "Coach Glen Gulutzan said the injury is worse than a week on injured reserve.")

    def story():
        return Story(id="wfaa2", source="WFAA Sports", source_kind="rss", title=title,
                     summary="Mikko Rantanen could be out long term after the Dallas Stars put the Finnish forward on injured "
                             "reserve. Rantanen took a puck to the left hand off a stick from...",
                     url="https://www.wfaa.com/article/sports/nhl/stars/stars-mikko-rantanen-injured-reserve/616-2",
                     published=now - timedelta(minutes=30), extra={"scope": "dfw", "feed_tags": ["syndication", "associatedpress"]})

    def page(age):
        return lambda url: {"title": title, "description": "Mikko Rantanen could be out long term.", "summary": lead,
                            "published": now - age}

    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    settings.offline = False
    settings.since_hours = 14                       # the cycles' render window
    monkeypatch.setattr(article, "fetch_article", page(timedelta(hours=35)))
    report = run(settings, now=now, stories=[story()], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts and why.get("wfaa2") == REDATED_TOO_OLD, why
    monkeypatch.setattr(article, "fetch_article", page(timedelta(hours=3)))
    report = run(settings, now=now, stories=[story()], publisher_name="dryrun")
    assert {s.id: r for s, r in report.skipped}.get("wfaa2") != REDATED_TOO_OLD


def test_render_1156_a_ceremony_its_page_lead_names_is_the_one_posted(settings, now, monkeypatch):
    """Dec 22, render 1156: the Arlington Report's "Time is up for Arlington 150th observances as sculpture marks new era for
    city" passed the filter on its feed dek ("The installation ceremony, which caps the city's yearlong celebration, shines light
    on Arlington's founding..."), which names neither the work nor its dedication; the lead the page gave names both ("On Dec.
    18, the city held a dedication ceremony for 'Touched by Time'"), four days after the city's own post of that dedication."""
    from datetime import timedelta
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    state = State(settings.state_path)
    city = Story(id="arl1", source="City of Arlington", source_kind="rss", url="https://example.com/arl1",
                 published=now - timedelta(hours=96), title="City Dedicates Public Art, 'Touched by Time,' in Downtown Arlington",
                 summary="The City of Arlington dedicated its new public art piece.", extra={"scope": "local"})
    at = now - timedelta(hours=94)
    state.record(PostDraft(story=city, copy=PostCopy(category="community", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    story = Story(id="fwr1", source="Fort Worth Report", source_kind="rss", published=now - timedelta(hours=4),
                  url="https://fortworthreport.org/2026/12/22/time-is-up-for-arlington-150th-observances-as-sculpture-marks-new-"
                      "era-for-city/",
                  title="Time is up for Arlington 150th observances as sculpture marks new era for city",
                  summary="The installation ceremony, which caps the city’s yearlong celebration, shines light on Arlington’s "
                          "founding.", category_hint="community", extra={"scope": "local"})

    def lead(s, min_len=160):
        s.summary = ("The installation ceremony, which caps the city’s yearlong celebration, shines light on Arlington’s founding "
                     "and its ‘place in the universe.’ Arlington installed a new centerpiece sculpture downtown as time wound down "
                     "on the city’s yearlong celebrations of a milestone birthday. On Dec. 18, the city held a dedication ceremony "
                     "for “Touched by Time,” an art sculpture honoring its 150th anniversary.")
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)     # no photo search: the hold comes first
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts, why
    assert why["fwr1"].startswith("same news already posted: City Dedicates Public Art"), why


def test_render_1162_an_election_called_for_a_seat_told_again_is_the_one_posted(settings, now, monkeypatch):
    """Dec 22, render 1162: the Fort Worth Report's "Fort Worth Texas House election set for Feb. 2 after Democratic winner ruled
    ineligible" (Gov. Abbott's Monday proclamation) was drafted the next afternoon, though FOX 4's "Gov. Abbott sets special
    election for Texas House District 93 after winner ruled ineligible" had gone out at 6:21 pm Monday: the headlines share few
    words, the Report's names no district, and its feed dek ("Republican Alan Blaylock and Democrat Gwenn Burud are the only
    candidates so far.") names no election; the page's lead names District 93."""
    from datetime import timedelta
    from ftworthtv.filters import same_election_call
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    posted = "Gov. Abbott sets special election for Texas House District 93 after winner ruled ineligible"
    title = "Fort Worth Texas House election set for Feb. 2 after Democratic winner ruled ineligible"
    lead_text = ("Republican Alan Blaylock and Democrat Gwenn Burud are the only candidates so far. The filing period ends Dec. 30. "
                 "North Fort Worth’s Texas House seat is set to return to voters Feb. 2 after the Democrat elected in the November "
                 "midterms was deemed ineligible to take office because of her past felony convictions. Candidates have until 5 "
                 "p.m. Dec. 30 to file for a place on the special election ballot, according to a Monday afternoon proclamation "
                 "from outgoing Gov. Greg Abbott setting the election. Early voting will take place Jan. 20-29. The now-vacant Texas "
                 "House District 93 seat will be the only race on the ballot for Tarrant County voters.")
    assert same_election_call(title, lead_text, posted)
    # another outlet's headline with no district, for the same reason, is the same call too
    assert same_election_call("Gov. Abbott sets special election for North Texas House seat after Democratic winner ruled "
                              "ineligible", lead_text, posted)
    # another district, another chamber, a ruling with no election called, another reason: not the same
    assert not same_election_call(title, lead_text.replace("District 93", "District 94"), posted)
    assert not same_election_call("Abbott sets special election for Senate District 9 seat", "", posted)
    assert not same_election_call("Democrat who won Texas House District 93 ruled ineligible to serve over past felony "
                                  "conviction", lead_text, posted)
    assert not same_election_call("Arlington sets special election for council seat after member resigns", "",
                                  "Gov. Abbott sets special election for North Texas House seat after Democratic winner ruled "
                                  "ineligible")
    assert same_election_call("Special election called for congressional seat after Rep. dies", "",
                              "Governor sets special election for Congress seat after death of congressman")
    # end to end: FOX 4's post the evening before holds the Report's story once its page names the district
    state = State(settings.state_path)
    fox = Story(id="0ab23617b893dad0", source="FOX 4 Dallas-Fort Worth", source_kind="rss", published=now - timedelta(hours=23),
                url="https://www.fox4news.com/news/gov-abbott-sets-special-election-texas-house-district-93-after-winner-ruled-"
                    "ineligible", title=posted, summary="Gov. Greg Abbott set a special election.", extra={"scope": "local"})
    at = now - timedelta(hours=22)
    state.record(PostDraft(story=fox, copy=PostCopy(category="politics", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    story = Story(id="0cf54ded4bc6ed86", source="Fort Worth Report", source_kind="rss", published=now - timedelta(hours=1),
                  url="https://fortworthreport.org/2026/12/22/fort-worth-texas-house-election-set-for-feb-2-after-democratic-"
                      "winner-ruled-ineligible/", title=title,
                  summary="Republican Alan Blaylock and Democrat Gwenn Burud are the only candidates so far. The filing period "
                          "ends Dec. 30.", extra={"scope": "local"})

    def lead(s, min_len=160):
        s.summary = lead_text
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)     # no photo search: the hold comes first
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts, why
    assert why["0cf54ded4bc6ed86"].startswith("same news already posted: Gov. Abbott sets special election"), why



def test_render_1240_a_race_won_by_the_same_margin_told_again_is_the_one_posted(settings, now, monkeypatch):
    """Dec 24, render 1240: KXAN's "Texas House race decided by 5 votes, but Democrat disputes recount results" was drafted for
    4:26 pm, though the Texas Tribune's "Hand recount of Texas House race finds Republican won by five votes" had gone out at
    8:31 am, its caption already saying the Democrat's challenge loomed: the headlines share five of nine content words, under
    same_story's share, and neither names the district. One race in one chamber, decided by one margin, is one story; a new step
    in the fight (a contest filed, a court's ruling) is new news."""
    from datetime import timedelta
    from ftworthtv.filters import same_story, same_vote_margin, vote_margins
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    posted = "Hand recount of Texas House race finds Republican won by five votes"
    title = "Texas House race decided by 5 votes, but Democrat disputes recount results"
    dek = ("A recount narrowed Republican Keresa Richardson's lead over Brittany Black from seven votes to five. Black alleges "
           "problems with the recount and says she's nearly certain she'll contest the results.")
    assert not same_story(title, posted)                  # the miss: five of nine words
    assert vote_margins(posted) == vote_margins(title) == {5}
    assert vote_margins("a 12-vote margin") == {12} and vote_margins("won by seventeen votes") == {17}
    assert same_vote_margin(title, dek, posted)
    # another margin, another chamber, another city, another district, or a new step: not the same
    assert not same_vote_margin("Texas House race decided by 7 votes", "", posted)
    assert not same_vote_margin("Texas Senate race decided by five votes", "", posted)
    assert not same_vote_margin("Arlington council race decided by five votes", "", posted)
    assert not same_vote_margin("Keller mayor race decided by two votes after recount", "", "Southlake mayor wins race by two votes")
    assert not same_vote_margin("Texas House District 61 race decided by five votes", "",
                                "Texas House District 62 recount: Republican won by five votes")
    assert not same_vote_margin("Democrat files contest in Texas House race decided by five votes", "", posted)
    assert not same_vote_margin("Judge rules in Texas House race decided by five votes", "", posted)
    assert not same_vote_margin("Democrat disputes Texas House recount results", dek, posted)   # no margin named: no match
    # the same race told with its district, or a city race told twice, is the same
    assert same_vote_margin("Texas House District 61 race decided by five votes", "",
                            "Texas House District 61 recount: Republican won by five votes")
    assert same_vote_margin("Keller mayor race decided by two votes after recount", "", "Keller mayor wins race by two votes")
    # end to end: the Tribune's post that morning holds KXAN's story
    state = State(settings.state_path)
    tribune = Story(id="9a1c2e7d40b5f613", source="The Texas Tribune", source_kind="rss", published=now - timedelta(hours=20),
                    url="https://feeds.texastribune.org/link/16799/17576267/texas-house-district-61-keresa-richardson-brittany-"
                        "black-recount", title=posted, summary="A hand recount found Keresa Richardson won by five votes.",
                    extra={"scope": "texas"})
    at = now - timedelta(hours=8)
    state.record(PostDraft(story=tribune, copy=PostCopy(category="politics", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    story = Story(id="f3854d518f61dc79", source="KXAN Austin", source_kind="rss", published=now - timedelta(minutes=25),
                  url="https://www.kxan.com/news/texas-politics/texas-house-race-decided-by-5-votes-but-democrat-disputes-"
                      "recount-results/", title=title, summary=dek, extra={"scope": "texas"})
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)     # no photo search: the hold comes first
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why["f3854d518f61dc79"].startswith("same news already posted: Hand recount of Texas House race"), why


def test_render_1241_a_team_that_tabs_its_coordinators_has_announced_the_hire(settings, now, monkeypatch):
    """Dec 24, render 1241: TCU Athletics' own "Eck Tabs Grubb, Nowinsky to Lead Offense and Defense" went out at 12:21 pm, and
    CBS News Texas' "TCU hires former Alabama offensive coordinator Ryan Grubb, picks Spence Nowinsky to run defense" was drafted
    for 4:56. "Tabs" was no word of an announcement, so the CBS story read as a home team's announcement after a report, which is
    news of its own. A team that tabs or taps someone, with no source or report words, has made the hire."""
    from datetime import timedelta
    from ftworthtv.filters import official_hire, same_hire
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    posted = "Eck Tabs Grubb, Nowinsky to Lead Offense and Defense"
    title = "TCU hires former Alabama offensive coordinator Ryan Grubb, picks Spence Nowinsky to run defense"
    report_dec19 = "Source: TCU finalizing deal to hire ex-Bama OC Grubb"
    assert official_hire(posted) and official_hire("Texas Tech taps Smith as defensive coordinator")
    assert not official_hire("Sources: TCU taps Eck as next coach") and not official_hire(report_dec19)
    assert same_hire(title, "", posted)
    # the announcement after a report is still news of its own (the 12:21 post itself, after Dec 19's report)
    assert not same_hire(title, "", report_dec19) and not same_hire(posted, "", report_dec19)
    # end to end: the 12:21 post holds the CBS story
    state = State(settings.state_path)
    tcu = Story(id="ddb0780276ff5635", source="TCU Athletics", source_kind="rss", published=now - timedelta(hours=5),
                url="https://gofrogs.com/news/2026/12/24/football-eck-tabs-grubb-nowinsky-to-lead-offense-and-defense",
                title=posted, summary="TCU head coach Jason Eck has named Ryan Grubb and Spence Nowinsky coordinators.",
                extra={"scope": "local"})
    at = now - timedelta(hours=4, minutes=20)
    state.record(PostDraft(story=tcu, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    story = Story(id="890d8c95b7520224", source="CBS News Texas", source_kind="rss", published=now - timedelta(minutes=25),
                  url="https://www.cbsnews.com/texas/news/tcu-hires-former-alabama-offensive-coordinator-ryan-grubb-spence-"
                      "nowinsky-defense/", title=title,
                  summary=("TCU coach Jason Eck has hired former Alabama offensive coordinator Ryan Grubb for the same job with "
                           "the Horned Frogs, while Spence Nowinsky is coming with Eck after serving as his defensive coordinator "
                           "at New Mexico."), extra={"scope": "local"})
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why["890d8c95b7520224"].startswith("same news already posted: Eck Tabs Grubb"), why


def test_render_1296_a_coordinator_following_his_coach_is_a_hire_not_a_result(settings, now, monkeypatch):
    """Dec 25, render 1296: ESPN's "New Mexico DC Nowinsky to follow ex-Lobos coach Eck to TCU" was held as a game result two
    days old: the fourth sentence of its lead gives the Frisco Bowl score ("Nowinsky was the interim coach who led the Lobos to
    a 34-20 victory over Liberty in the Frisco Bowl on Wednesday"). A coach or coordinator following his head coach to a new
    school, or joining a staff, is a hire, news of its own: the story is the hire TCU Athletics announced the day before, and
    is held as that post, not as an old score (the fixture's now is a Thursday: Tuesday is two days back)."""
    from datetime import timedelta
    from ftworthtv.filters import game_result, same_game_told, staff_move
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.pipeline import STALE_RESULT_LEAD
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    title = "New Mexico DC Nowinsky to follow ex-Lobos coach Eck to TCU"
    lead = ("FORT WORTH, Texas -- Spence Nowinsky is coming with new TCU coach Jason Eck after serving as his defensive "
            "coordinator at New Mexico. TCU also made official the hiring of former Alabama offensive coordinator Ryan Grubb. "
            "Eck, who was introduced as coach two weeks ago, is replacing Sonny Dykes, who was fired after five seasons. "
            "Nowinsky was the interim coach who led the Lobos to a 34-20 victory over Liberty in the Frisco Bowl on Tuesday.")
    assert staff_move(title) and not game_result(title, lead)
    assert staff_move("Texas Tech OC joins Eck's staff at TCU") and staff_move("Arlington Bowie coach to join Baylor staff")
    # the bowl result we posted is another story
    assert not same_game_told(title, lead, "No. 25 New Mexico beats Liberty 34-20 in Frisco Bowl for school-record 12th victory")
    # a player who joins a club, or a win that follows a loss, is still the game's result
    seager = "Seager joins exclusive club with 3-homer game in Rangers' 7-4 win"
    assert not staff_move(seager) and game_result(seager, "Corey Seager hit three homers as Texas beat Houston 7-4.")
    giants = "Win over Giants follows loss to Eagles for Cowboys, 30-20"
    assert not staff_move(giants) and game_result(giants, "Dallas beat New York 30-20.")
    # end to end: yesterday's 12:21 pm post of TCU's announcement holds the story
    state = State(settings.state_path)
    tcu = Story(id="ddb0780276ff5635", source="TCU Athletics", source_kind="rss", published=now - timedelta(hours=30),
                url="https://gofrogs.com/news/2026/12/24/football-eck-tabs-grubb-nowinsky-to-lead-offense-and-defense",
                title="Eck Tabs Grubb, Nowinsky to Lead Offense and Defense",
                summary="TCU head coach Jason Eck has named Ryan Grubb and Spence Nowinsky coordinators.", extra={"scope": "local"})
    at = now - timedelta(hours=29, minutes=9)                                     # 12:21 pm Wednesday
    state.record(PostDraft(story=tcu, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    story = Story(id="b1bf18fe060bcb2e", source="ESPN College Football", source_kind="rss", published=now - timedelta(hours=3),
                  url="https://www.espn.com/college-football/story/_/id/50874948/tcu-hires-new-mexico-defensive-coordinator-"
                      "spence-nowinsky", title=title,
                  summary="Spence Nowinsky is coming with new TCU coach Jason Eck.", extra={"scope": "local"})

    def read_lead(s, min_len=160):
        s.summary = lead
        return s
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    monkeypatch.setattr(article, "enrich_summary", read_lead)
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why["b1bf18fe060bcb2e"] != STALE_RESULT_LEAD, why
    assert why["b1bf18fe060bcb2e"].startswith("same news already posted: Eck Tabs Grubb"), why


def test_render_1303_a_coach_explaining_what_a_post_reported_is_that_news_again(settings, now, monkeypatch):
    """Dec 26, render 1303: CBS Sports's "Cowboys' game plan vs. Jaguars compromised? Brian Schottenheimer explains what really
    happened" came 12 hours after ESPN's "Schottenheimer: Cowboys' scout team cards found, not game plan" went out. The headlines
    share four words of the news's own (Schottenheimer, Cowboys, game, plan) but only half of the shorter one's, so it was no
    twin: it was held only because the feed gave a headline alone, and with the article's lead it would have gone out. Someone
    explaining, clarifying or addressing what a post reported is that news again; an explanation of something else is not."""
    from datetime import timedelta
    from ftworthtv.filters import same_reaction, same_story
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    title = "Cowboys' game plan vs. Jaguars compromised? Brian Schottenheimer explains what really happened"
    posted = "Schottenheimer: Cowboys' scout team cards found, not game plan"
    assert not same_story(title, posted) and same_reaction(title, "", posted)
    assert same_reaction("Schottenheimer addresses report Cowboys left game plan at New Mexico's facility", "", posted)
    # the same coach explaining another matter, or the post itself being someone's response, is not this rule's
    assert not same_reaction("Brian Schottenheimer explains decision to start Joe Milton against the Jaguars", "", posted)
    assert not same_reaction(title, "", "Schottenheimer responds to report the Cowboys' game plan was found")
    lead = ("Schottenheimer said what was found was not game plan-related ahead of the Cowboys (5-9) hosting the Jacksonville "
            "Jaguars on Sunday night. Dallas checked with New Mexico's staff on what was found after this week's report "
            "initially surfaced.")
    state = State(settings.state_path)
    espn = Story(id="97c589cd9fb8a954", source="ESPN Top Headlines", source_kind="rss", published=now - timedelta(hours=14),
                 url="https://www.espn.com/nfl/story/_/id/50880331/schottenheimer-cowboys-scout-team-cards-found-not-game-plan",
                 title=posted, summary="No, the Dallas Cowboys did not leave their game plan inside Ford Center after practice "
                                       "Wednesday.", extra={"scope": "local"})
    at = now - timedelta(hours=12)
    state.record(PostDraft(story=espn, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    story = Story(id="5b7a1acb1c07349c", source="CBS Sports", source_kind="rss", published=now - timedelta(hours=1),
                  url="https://www.cbssports.com/nfl/news/cowboys-game-plan-vs-jaguars-compromised-brian-schottenheimer-"
                      "explains-what-happened/", title=title, summary="", extra={"scope": "local"})

    def read_lead(s, min_len=160):
        s.summary = lead
        return s
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    monkeypatch.setattr(article, "enrich_summary", read_lead)
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why["5b7a1acb1c07349c"].startswith("same news already posted: Schottenheimer: Cowboys' scout team"), why


def test_render_1317_a_headline_quoting_the_coach_who_cleared_the_air_is_the_posted_news(settings, now, monkeypatch):
    """Dec 26, render 1317: WFAA's "Dallas Cowboys game plan vs. Jaguars not left behind at The Star, Schottenheimer says" came
    19 hours after ESPN's "Schottenheimer: Cowboys' scout team cards found, not game plan" went out. Its headline names no
    reaction, only who said it, so the render 1303 rule passed it; its lead says the coach "cleared the air about what was left
    behind". A headline giving a named person's word over a lead saying that person cleared something up is the news of a post
    that named the same person; an update in the same person's words, or anything "police say", is not."""
    from datetime import timedelta
    from ftworthtv.filters import same_reaction, same_story
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    title = "Dallas Cowboys game plan vs. Jaguars not left behind at The Star, Schottenheimer says"
    lead = ("Cowboys head coach Brian Schottenheimer cleared the air about what was left behind on a bench in the Ford Center "
            "at The Star during the Frisco Bowl.")
    posted = "Schottenheimer: Cowboys' scout team cards found, not game plan"
    assert not same_story(title, posted) and same_reaction(title, lead, posted)
    assert same_reaction("Schottenheimer clears the air on Cowboys game plan left at The Star", "", posted)
    # the headline alone names no reaction; an update in the coach's words clears nothing up; another speaker, or "police say",
    # is not the person the post named
    assert not same_reaction(title, "", posted)
    assert not same_reaction("Prescott ruled out for Sunday, Schottenheimer says",
                             "Schottenheimer said Wednesday that Prescott will miss Sunday's game.",
                             "Schottenheimer: Prescott questionable for Sunday")
    assert not same_reaction("Cowboys game plan was not left behind, Jerry Jones says",
                             "Jones cleared the air about what was left behind.", posted)
    assert not same_reaction("Man killed in shooting at east Fort Worth apartment complex, police say",
                             "Police responded to the reports of a shooting at the complex.",
                             "Man killed in shooting at north Fort Worth apartment complex")
    state = State(settings.state_path)
    espn = Story(id="97c589cd9fb8a954", source="ESPN Top Headlines", source_kind="rss", published=now - timedelta(hours=21),
                 url="https://www.espn.com/nfl/story/_/id/50880331/schottenheimer-cowboys-scout-team-cards-found-not-game-plan",
                 title=posted, summary="No, the Dallas Cowboys did not leave their game plan inside Ford Center after practice "
                                       "Wednesday.", extra={"scope": "local"})
    at = now - timedelta(hours=19)
    state.record(PostDraft(story=espn, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    story = Story(id="1f455f8be4703b0a", source="WFAA Sports", source_kind="rss", published=now - timedelta(minutes=20),
                  url="https://www.wfaa.com/article/sports/nfl/cowboys/dallas-cowboys-misplaced-game-prep-update/"
                      "287-70f5d541-127e-43c0-913c-83a8f88030e3", title=title, summary=lead, extra={"scope": "local"})
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    monkeypatch.setattr(article, "enrich_summary", lambda s, min_len=160: s)
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why["1f455f8be4703b0a"].startswith("same news already posted: Schottenheimer: Cowboys' scout team"), why


def test_render_1304_a_sky_only_forecast_on_the_weather_desk_is_weather(settings, now, monkeypatch):
    """Dec 26, render 1304: CBS News Texas's "Sunshine, high clouds for the day after Christmas in North Texas" (feed tags "Local
    News" and "Weather") was filed as community: the sky's conditions are no category word, the feed's text named no weather that
    render, and "Christmas" made it the holiday's story, so it slipped past the six-hour hold on a second forecast and went
    looking for a picture of the day after Christmas. A story whose words name no desk is the outlet's weather desk's, before
    any holiday it names; words that name a desk still decide."""
    from datetime import timedelta
    from ftworthtv.filters import infer_category
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    title = "Sunshine, high clouds for the day after Christmas in North Texas"
    url = "https://www.cbsnews.com/texas/news/dallas-fort-worth-north-texas-weather-forecast-12-26-2026/"

    def story_with(tags, headline=title, summary=""):
        return Story(id="cbs1", source="CBS News Texas", source_kind="rss", url=url, published=now - timedelta(minutes=30),
                     title=headline, summary=summary, extra={"scope": "dfw", "feed_tags": tags})
    assert infer_category(story_with(["Local News", "Weather"])) == "weather"
    assert infer_category(story_with(["Local News"])) == "community"           # no desk named: the holiday's, as before
    assert infer_category(story_with(["Weather"], "Fort Worth ISD cancels classes Friday")) == "community"   # words decide
    # end to end: a forecast went out three hours ago, so the sky-only forecast waits its turn
    day = now.astimezone(settings.tz).date().isoformat()
    state = State(settings.state_path)
    wfaa = Story(id="wfaa1", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=YQIFM1BGUkc",
                 published=now - timedelta(hours=3, minutes=30), title="DFW Weather: Windy Saturday ahead of a cold front",
                 summary="", extra={"scope": "dfw"})
    state.record(PostDraft(story=wfaa, copy=PostCopy(category="weather", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), now - timedelta(hours=3, minutes=16), day)
    state.save()
    story = story_with(["Local News", "Weather"])
    monkeypatch.setattr(article, "enrich_summary", lambda s, min_len=160: s)
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)     # no photo search: the hold comes first
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts, why
    assert story.category == "weather"
    assert why.get("cbs1") == "a weather story already went out in the last six hours", why


def test_render_1309_an_outlets_story_of_the_company_it_posted_is_that_news_again(settings, now, monkeypatch):
    """Dec 26, render 1309: NBC 5's noon "Flock allows TX law enforcement agencies to use cams for free into '27" (its lead: "Flock
    Safety says it will keep them running into 2027 ... The company announced Tuesday ...") was drafted fifteen hours after NBC
    5's "Future of Flock cameras in North Texas could become clearer in 2027" went out, whose own lead was that extension. The
    headlines share the company's name, cams (cameras) and '27 (2027), and the lead dates the news before our post: the outlet's
    own story told again. News the lead dates after our post, or another company's, is not this rule's."""
    from datetime import timedelta
    from ftworthtv.filters import same_outlet_subject
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    title = "Flock allows TX law enforcement agencies to use cams for free into '27"
    posted = "Future of Flock cameras in North Texas could become clearer in 2027"
    lead = ("The state has not paid $19m in promised Flock grants to cities and counties that use the surveillance cams, which "
            "have faced a lot of scrutiny this year. Lawmakers are weighing restrictions on the technology. More than 300 Dallas "
            "police cameras were at risk of going offline at the end of December. Flock Safety says it will keep them running "
            "into 2027. Dallas is among the Texas law enforcement agencies getting an extension after outgoing Gov. Greg Abbott "
            "paused state funding for Flock's license plate readers. The company announced Tuesday that agencies can keep their "
            "cameras running through at least July 31. Dallas police struck a deal with Flock in late September to keep that "
            "portion of the city's nearly 700-camera network running through the end of the year. Flock's offer comes as "
            "Democratic Gov.-elect Gina Hinojosa, who called for the cameras to be taken down during her campaign\u2026")
    assert same_outlet_subject(title, lead, posted)
    # a company's other news, a place's cameras, and a headline in Title Case are not
    assert not same_outlet_subject("Whataburger opens its first store in Brooklyn", "", "Fort Worth's Whataburger on Camp Bowie closes")
    assert not same_outlet_subject(title, lead, "Dallas police add 50 cameras downtown in 2027")
    assert not same_outlet_subject(title, lead, "Future Of Flock Cameras In North Texas Could Become Clearer In 2027")
    state = State(settings.state_path)
    nbc = Story(id="2a8eadddbd4ba7a5", source="NBC 5 DFW", source_kind="rss", published=now - timedelta(hours=24),
                url="https://www.nbcdfw.com/news/local/future-of-flock-cameras-in-north-texas-could-become-clearer-in-2027/4121906/",
                title=posted, summary="Flock is extending free camera service to Texas law enforcement agencies following a pause "
                                      "in state funding.", extra={"scope": "dfw"})
    at = now - timedelta(hours=21)                     # Wednesday 8:30 pm; the new story's news is Tuesday's
    state.record(PostDraft(story=nbc, copy=PostCopy(category="politics", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()

    def story(lead_text: str) -> Story:
        return Story(id="df9f6f15c69c1d67", source="NBC 5 DFW", source_kind="rss", published=now - timedelta(hours=1),
                     url="https://www.nbcdfw.com/news/tech/sat-12-26-noon-flock-allows-tx-law-enforcement-agencies-to-use-cams-"
                         "for-free-next-year-amid-state-funding-pause/4121644/",
                     title=title, summary=lead_text,
                     extra={"scope": "texas", "feed_title": "NBC 5 Dallas-Fort Worth", "feed_tags": ["post"]})
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    monkeypatch.setattr(article, "enrich_summary", lambda s, min_len=160: s)
    settings.offline = False
    report = run(settings, now=now, stories=[story(lead)], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why["df9f6f15c69c1d67"].startswith("same news already posted: Future of Flock cameras"), why
    # an announcement the lead dates after our post is news of its own
    report = run(settings, now=now, stories=[story(lead.replace("announced Tuesday", "announced Thursday"))],
                 publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not why.get("df9f6f15c69c1d67", "").startswith("same news already posted"), why


def test_render_1422_another_players_injury_is_not_the_outlets_posted_injury(settings, monkeypatch):
    """Dec 29, render 1422: CBS Sports' "Giants' J.J. McCarthy suffers thumb injury vs. Lions, status uncertain for Week 17
    showdown with Cowboys" (its lead: "After leaving Monday night's 17-10 loss ...") was held as "same news already posted" by
    the outlet's Monday "CeeDee Lamb in concussion protocol: What Cowboys injury means for Week 17, NFC East race". The two
    headlines shared "Week", read as a company both named, and "injury" and "Cowboys": another team's player, another injury.
    A schedule's week, a league and the word that opens a sentence after a colon or a dash are no company's name; a company
    named after a colon in one headline and mid-sentence in the other still is."""
    from datetime import datetime, timezone
    from ftworthtv.filters import _company_names, same_outlet_subject
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    title = "Giants' J.J. McCarthy suffers thumb injury vs. Lions, status uncertain for Week 17 showdown with Cowboys"
    posted = "CeeDee Lamb in concussion protocol: What Cowboys injury means for Week 17, NFC East race"
    lead = ("After leaving Monday night's 17-10 loss to the Lions late with an injury to his right (throwing) thumb, Giants "
            "quarterback J.J. McCarthy said the team will know more about his Week 17 status Tuesday. McCarthy had X-rays after "
            "suffering the injury, but said, \"we'll keep it in house, and we'll know more tomorrow\" when asked about the "
            "results. The injury occurred when McCarthy's hand hit the helmet of Detroit edge rusher D.J. Wonnum on the "
            "follow-through of a deep pass.")
    assert not same_outlet_subject(title, lead, posted)
    assert not {"week", "what", "nfc"} & (_company_names(title) | _company_names(posted))
    flock = "Future of Flock cameras in North Texas could become clearer in 2027"
    assert same_outlet_subject("Report: Flock to keep Dallas police cams running into '27", "", flock)
    assert "flock" in _company_names("Cowboys–Flock deal puts cameras around the stadium lots")      # no space: not a break
    assert "whataburger" not in _company_names("Cowboys fans line up early - Whataburger opens at the stadium today")
    state = State(settings.state_path)
    lamb = Story(id="0011f254c4dd880a", source="CBS Sports", source_kind="rss", title=posted,
                 published=datetime(2026, 12, 28, 16, 20, tzinfo=timezone.utc),
                 url="https://www.cbssports.com/nfl/news/ceedee-lamb-concussion-protocol-cowboys-week-17/",
                 summary="The Cowboys' top receiver entered the concussion protocol after Sunday's game.")
    at = datetime(2026, 12, 28, 18, 51, tzinfo=timezone.utc)          # Monday 12:51 pm; the Giants' injury came that night
    state.record(PostDraft(story=lamb, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    mccarthy = Story(id="3a1db27bef1b4ecb", source="CBS Sports", source_kind="rss", title=title, summary=lead,
                     url="https://www.cbssports.com/nfl/news/giants-j-j-mccarthy-injury-week-17-cowboys/",
                     published=datetime(2026, 12, 29, 14, 45, 7, tzinfo=timezone.utc), category_hint="sports",
                     extra={"national": True})
    report = run(settings, now=datetime(2026, 12, 29, 15, 43, tzinfo=timezone.utc), stories=[mccarthy], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not why.get("3a1db27bef1b4ecb", "").startswith("same news already posted"), why
    assert [d.story.id for d in report.drafts] == ["3a1db27bef1b4ecb"], why


def test_render_1311_a_caption_whose_condition_another_account_has_since_changed_waits(settings, now, monkeypatch):
    """Dec 26, render 1311: WFAA's "Fort Worth woman shot by Decatur police officer during traffic stop, department says" was
    drafted with its feed's only sentence, "... is in critical condition after being shot by a Decatur police officer on Highway
    81." CBS News Texas's account of the same shooting, in the same render, read "Police say she is now in stable condition with
    non-life-threatening injuries.": the caption's condition was the morning's. It waits until the accounts agree; the same
    condition, a condition with no update, another incident, or a death the caption tells does not."""
    from datetime import timedelta
    from dataclasses import replace
    from ftworthtv.filters import changed_condition
    from ftworthtv.models import Story
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    caption = ("A 36-year-old Fort Worth woman, allegedly armed with a knife, is in critical condition after being shot by a "
               "Decatur police officer on Highway 81.")
    wfaa = Story(id="7abd40f0e1973f7d", source="WFAA", source_kind="rss", published=now - timedelta(minutes=30),
                 url="https://www.wfaa.com/article/news/crime/fort-worth-woman-shot-decatur-police-officer-during-traffic-stop/"
                     "287-6df53865-b4bd-4413-8c94-e229c97ba8f2",
                 title="Fort Worth woman shot by Decatur police officer during traffic stop, department says", summary=caption)
    cbs = Story(id="0c5d0e4b9a1f2e37", source="CBS News Texas", source_kind="rss", published=now - timedelta(hours=1, minutes=30),
                url="https://www.cbsnews.com/texas/news/decatur-police-shooting-incident-12-26-2026/",
                title="Decatur police shoot, wound woman who reportedly wielded knife, department says",
                summary="Police say she is now in stable condition with non-life-threatening injuries.")
    assert changed_condition(caption, wfaa, [wfaa, cbs]).startswith("CBS News Texas: Police say she is now in stable condition")
    died = replace(cbs, summary="Police say the woman later died at a hospital.")
    assert changed_condition(caption, wfaa, [died]).startswith("CBS News Texas: Police say the woman later died")
    assert changed_condition(caption, wfaa, [replace(cbs, summary="Police say she is now in critical condition.")]) == ""
    assert changed_condition(caption, wfaa, [replace(cbs, summary="Police say she is in stable condition.")]) == ""
    assert changed_condition(caption, wfaa, [replace(cbs, title="Arlington man shot outside bar, police say",
                                                                    summary="He is now in stable condition.")]) == ""
    assert changed_condition("A woman shot by a Decatur police officer has died, police say.", wfaa, [cbs]) == ""
    assert changed_condition("A Decatur police officer shot a woman during a traffic stop.", wfaa, [cbs]) == ""
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    monkeypatch.setattr(article, "enrich_summary", lambda s, min_len=160: s)
    settings.offline = False
    report = run(settings, now=now, stories=[wfaa, cbs], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why["7abd40f0e1973f7d"].startswith("another account of the incident says the condition has changed: CBS News Texas: "
                                              "Police say she is now in stable condition"), why
    # with no other account in the run, the station's story is not held for its condition
    report = run(settings, now=now, stories=[wfaa], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not why.get("7abd40f0e1973f7d", "").startswith("another account"), why


def test_render_1333_a_teaser_that_passed_and_a_lead_that_names_sexual_assault_is_skipped(settings, now, monkeypatch):
    """Dec 27, render 1333: the blocklist was asked of the feed's headline and teaser only. CBS News Texas's Dec 18 sentencing
    story (render 999) passed on its teaser and its article lead said "aggravated sexual assault of a child"; the brand-safety
    subjects are asked of the lead too. The filler and national-politics terms are not: a local lead that quotes a podcast or
    mentions the president keeps its story."""
    from datetime import timedelta
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    cbs = Story(id="cbs1", source="CBS News Texas", source_kind="rss", url="https://www.cbsnews.com/texas/news/sentence-1/",
                published=now - timedelta(hours=1), title="Tarrant County jury sentences man to life in prison",
                summary="State records list two previous offenses.", always_relevant=True)
    council = Story(id="fwr1", source="Fort Worth Report", source_kind="rss", url="https://fortworthreport.org/2026/12/27/budget/",
                    published=now - timedelta(hours=1), title="Fort Worth council weighs how to replace lost federal grants",
                    summary="Council members will take up the plan Tuesday.", always_relevant=True)
    leads = {"cbs1": ("A Tarrant County jury has sentenced a registered sex offender to life in prison, prosecutors said. He was "
                      "convicted this week of aggravated sexual assault of a child, according to the district attorney's office."),
             "fwr1": ("Fort Worth council members will weigh how to replace federal grants the Trump administration cut this fall. "
                      "The mayor, speaking on a local podcast last week, said the city would not raise the tax rate to do it.")}

    def lead(s, min_len=160):
        s.summary = leads[s.id]
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    settings.offline = False
    report = run(settings, now=now, stories=[cbs, council], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert why.get("cbs1") == "blocklist: sexual assault (in the article's lead)", why
    assert not any(s.id == "cbs1" for s in (d.story for d in report.drafts))
    assert not why.get("fwr1", "").startswith("blocklist"), why


def test_render_1382_report_lists_every_dropped_story_with_the_total(settings, now):
    """Dec 28, render 1382: report.json kept only the first 600 drops, so the sources filtered last (the Fort Worth police
    listing) never showed in a Dec 27 report, and month-old releases looked new the morning the list reached them."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import REPORT_DROPS, RunReport, write_report
    run_dir = settings.out_dir / "runs" / "drops"
    run_dir.mkdir(parents=True)
    report = RunReport(started=now, run_dir=run_dir, candidates=700)
    for i in range(699):
        story = Story(id=f"d{i}", source="TCU Athletics (men's basketball)", source_kind="rss", title=f"Game notes {i}",
                      summary="", url=f"https://gofrogs.com/news/{i}", published=now - timedelta(days=3))
        report.dropped.append((story, "older than 14h"))
    police = Story(id="fwpd", source="Fort Worth Police Department", source_kind="rss", title="Homicide Investigation - 600 Height Dr.",
                   summary="", url="https://police.fortworthtexas.gov/news-articles/2026/Homicide_Investigation_600_Height_Dr_",
                   published=now - timedelta(days=36))
    report.dropped.append((police, "older than 14h"))
    write_report(report, settings)
    data = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert data["dropped_total"] == 700 and len(data["dropped"]) == 700
    assert data["dropped"][-1] == {"title": "Homicide Investigation - 600 Height Dr.", "source": "Fort Worth Police Department",
                                   "reason": "older than 14h"}
    assert REPORT_DROPS >= 2000


def test_render_1410_one_indictment_told_by_two_outlets_is_one_post(settings, now):
    """Dec 28, render 1410: FOX 4's "Feds indict 21 in $300M+ North Texas bank fraud, Spectra Bank bribery case" (its first case
    "a 33-count superseding indictment charging 18 people") and NBC 5's "18 people charged in Dallas-based bank takeover scheme"
    ("losses ... well over 300 million") were both held by the crime cap for the next morning: one prosecutor's announcement.
    Whichever goes out first, the other is the news we posted."""
    from datetime import timedelta
    from ftworthtv.filters import same_charges_case
    from ftworthtv.models import Story
    from ftworthtv.state import State
    fox_title = "Feds indict 21 in $300M+ North Texas bank fraud, Spectra Bank bribery case"
    fox_lead = ("Federal authorities in North Texas announced two sweeping indictments on Monday, charging 21 people in connection "
                "with two alleged criminal schemes, one targeting banks from the outside and the other exploiting them from within. "
                "The first case involves a 33-count superseding indictment charging 18 people across seven states.")
    nbc_title = "18 people charged in Dallas-based bank takeover scheme"
    nbc_lead = ("Federal prosecutors announced expanded charges in a nationwide scheme to steal money from victims' bank accounts "
                "using stolen identities. In total, 18 people have been indicted in connection with the alleged scheme, three of "
                "whom have pleaded guilty. \"The potential losses identified in this spreadsheet are well over 300 million,\" the "
                "U.S. attorney said.")
    for posted_title, story in (
            (fox_title, Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=nbc_title, summary=nbc_lead,
                              url="https://www.nbcdfw.com/news/local/18-people-charged-in-dallas-based-bank-takeover-scheme/4122446/",
                              published=now - timedelta(hours=3), category_hint="crime", always_relevant=True)),
            (nbc_title, Story(id="fox", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox_title, summary=fox_lead,
                              url="https://www.fox4news.com/news/feds-indict-21-300m-north-texas-bank-fraud-spectra-bank-bribery-ases",
                              published=now - timedelta(hours=3), category_hint="crime", always_relevant=True))):
        settings.state_path.parent.mkdir(parents=True, exist_ok=True)
        state = State(settings.state_path)
        state.data["posted"] = {"first": {"at": (now - timedelta(hours=10)).isoformat(), "category": "crime", "scope": "dfw",
                                          "title": posted_title}}
        state.save()
        settings.max_posts = 1
        report = run(settings, now=now, stories=[story], publisher_name="dryrun")
        assert not report.drafts, posted_title
        assert any(why.startswith(f"same news already posted: {posted_title[:20]}") for _, why in report.skipped), report.skipped
    # the same number charged (five or more) or the same sum, in a story of the same kind of crime
    assert same_charges_case("Uncle Nearest whiskey founders arrested in DFW and Georgia in alleged $250 million fraud scheme", "",
                             "Uncle Nearest co-founder arrested at DFW Airport in $250M whiskey fraud case")
    assert same_charges_case("Fraudulent loans: 7 people indicted", "", "Feds charge 7 in fraudulent loan scheme")
    # a small count is not a case of its own, another crime is another case, an age is not a count, a small sum is any case's,
    # and a sum outside a charges story is not one
    assert not same_charges_case("Teen charged in bank fraud", "Police charged 18-year-old", "Feds charge 18 in bank fraud scheme")
    assert not same_charges_case("Woman indicted in $1 million bank fraud", "", "Man charged in $1 million bank fraud scheme")
    assert not same_charges_case("Man charged in something odd", "He was charged with 18 counts.", "Feds charge 18 in meth ring")
    assert not same_charges_case("2 men charged in Fort Worth bank robbery", "Police said the men robbed a bank on Monday.",
                                 "2 people charged in Arlington bank robbery")
    assert not same_charges_case("Feds charge 18 in Fort Worth drug trafficking ring", "Prosecutors said 18 people were charged.",
                                 nbc_title)
    assert not same_charges_case("Fort Worth approves $300 million bond for road repairs", "The council voted 9-0.", fox_title)
    assert not same_charges_case("Man sentenced to 18 years in bank fraud scheme", "A judge sentenced the man Tuesday.", nbc_title)


def test_render_1416_a_pedestrian_crash_a_warming_forecast_and_a_verdict_dek(settings):
    """Dec 29, render 1416 (the re-render of 1415). FOX 4's "Mansfield pedestrian killed after being hit by multiple cars on US
    287" was drafted for 8:56 am, two hours after NBC 5's "Pedestrian killed on Mansfield Highway Monday night" went out (6:51):
    neither headline says "crash", so the deadly-incident match found no kind of incident. CBS Texas's YouTube "North Texas sees
    freezing mornings as afternoons warm into 60s ahead of New Year's Eve" was drafted for 9:21 beside the 8:06 NWS forecast:
    "freezing" read as a freeze. Texas Monthly's "Texas Republicans Are Spending Their Last Weeks in Office Doling Out Favors to
    Big Corporations" was drafted under the governor's portrait with a dek that passes judgment in the writer's voice."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv import pipeline
    from ftworthtv.filters import filter_stories, same_fatal_incident, verdict_voice
    from ftworthtv.models import Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    now = datetime(2026, 12, 29, 13, 32, tzinfo=timezone.utc)

    # 1. one pedestrian's death on US 287, told by two outlets
    posted = "Pedestrian killed on Mansfield Highway Monday night"
    fox = "Mansfield pedestrian killed after being hit by multiple cars on US 287"
    fox_lead = ("A man died late Monday night after multiple cars hit him on a Mansfield highway, shutting down southbound lanes "
                "into the Tuesday morning commute. Mansfield police responded to a major crash on southbound U.S. 287 around 10:55 "
                "p.m. on Monday.")
    assert same_fatal_incident(fox, fox_lead, posted)
    assert same_fatal_incident("Pedestrian dies after being hit by multiple cars on Mansfield Highway", "", posted)
    assert same_fatal_incident("Pedestrian struck and killed by pickup in Mansfield", "", posted)
    # an arrest is news, and so is another city's death; a pedestrian hurt is not the death we posted
    assert not same_fatal_incident("Driver arrested after Mansfield pedestrian killed on US 287", "", posted)
    assert not same_fatal_incident("Arlington pedestrian killed after being struck by a car", "", posted)
    assert not same_fatal_incident("Mansfield pedestrian hurt after being hit by a car", "", posted)
    assert not same_fatal_incident("Mansfield man killed after being hit by stray gunfire", "", posted)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"4500a42da55bf159": {"at": "2026-12-29T06:51:00-06:00", "category": "traffic", "kind": "rss",
                                                 "scope": "local", "source": "NBC 5 DFW", "title": posted,
                                                 "lead": "Police say an adult man was hit and killed on southbound U.S. 287."}}
    state.save()
    story = Story(id="9bc64f9c20506f76", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox, summary=fox_lead,
                  url="https://www.fox4news.com/news/mansfield-pedestrian-killed-after-being-hit-multiple-cars-us-287",
                  published=datetime(2026, 12, 29, 12, 54, 36, tzinfo=timezone.utc), category_hint="traffic",
                  always_relevant=True)
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(why.startswith(f"same news already posted: {posted[:20]}") for _, why in report.skipped), report.skipped

    # 2. the cold mornings of a warming forecast are the everyday forecast the NWS post already tells
    title = "North Texas sees freezing mornings as afternoons warm into 60s ahead of New Year’s Eve"
    teaser = "Temperatures will continue to warm and will reach the 70s by New Year's Eve across North Texas."
    assert not pipeline.weather_hazard(f"{title} {teaser}")
    for hazard in ("Hard freeze tonight before temperatures warm up this weekend", "Freezing rain early, warmer by afternoon",
                   "Freeze warning: freezing nights before a warm-up", "Freezing temperatures arrive tonight in North Texas",
                   "Freezing nights ahead as warming centers open across Fort Worth"):
        assert pipeline.weather_hazard(hazard), hazard
    state.data["posted"] = {"forecast-2026-12-29": {"at": "2026-12-29T08:06:00-06:00", "category": "weather",
                                                    "kind": "nws_forecast", "title": "Fort Worth forecast for Tuesday, December 29"}}
    cbs = Story(id="53209b484ad8a222", source="CBS Texas", source_kind="video", title=title, summary=teaser,
                url="https://www.youtube.com/watch?v=QkJZIq4OmMM",
                published=datetime(2026, 12, 29, 12, 56, 12, tzinfo=timezone.utc), category_hint="weather")
    assert pipeline._nws_forecast_near(state, cbs, now) == "08:06"
    hard = Story(id="hard", source="CBS Texas", source_kind="video", title="Hard freeze tonight before temperatures warm up",
                 summary="", url="https://www.youtube.com/watch?v=x", published=cbs.published, category_hint="weather")
    assert pipeline._nws_forecast_near(state, hard, now) == ""          # a hard freeze is news of its own

    # 3. a dek that passes judgment in the writer's voice is a column's rhetoric, from the feed or from the page
    dek = ("Corruption was a major issue in the midterm elections. Greg Abbott and others are doing their best to prove their "
           "anti-corruption critics right.")
    assert verdict_voice(dek)
    assert verdict_voice("The Mavericks proved the critics right again on Tuesday night.")
    assert not verdict_voice("“We proved our critics wrong,” coach Sonny Dykes said Sunday.")
    assert not verdict_voice("Critics say the governor's appointments reward donors; his office says they were made on merit.")
    tm = Story(id="65659d03a93a19a7", source="Texas Monthly", source_kind="rss",
               title="Texas Republicans Are Spending Their Last Weeks in Office Doling Out Favors to Big Corporations",
               summary=dek, url="https://www.texasmonthly.com/news-politics/abbott-huffines-patrick-last-acts/",
               published=datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc),
               extra={"feed_tags": ["Politics & Policy", "Texas GOP", "Republican", "Elections 2026", "Corruption"]})
    kept, dropped = filter_stories([tm], settings, State(settings.state_path.parent / "fresh.json"), now)
    assert not kept and dropped[0][1].startswith("a column's rhetoric"), dropped
    tm.summary = ("Lame ducks can still squawk. " + dek + " On November 3, Texas voters brought a dramatic and sudden end to "
                  "thirty years of Republican control of the state.")
    copy, _ = write_copy(tm, settings, now, force_template=True)
    assert copy.skip and copy.skip_reason.startswith("a column's rhetoric"), copy.skip_reason


def test_render_1417_a_crash_named_by_its_region_and_another_citys_burglary(settings):
    """Dec 29, render 1417. CBS News Texas's "3 cars fatally hit man on North Texas highway, police say" was drafted for 8:56 am
    under the library's Dallas skyline, two hours after NBC 5's "Pedestrian killed on Mansfield Highway Monday night" went out
    (6:51): the headline names the region and no city (its lead names Mansfield), and "cars fatally hit man" was no kind of
    incident, so the deadly-incident match never joined them, and the picture planner read no crash. WFAA's "'A sad icky feeling'
    | Another Dallas business burglary caught on camera" (a Bishop Arts break-in, no one hurt) was drafted as a text card for 9:21:
    "burglar" never read "burglary", so Dallas's blotter was kept."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_citys_blotter, filter_stories, same_fatal_incident, vehicle_hit
    from ftworthtv.images.subject import happened
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2026, 12, 29, 13, 46, tzinfo=timezone.utc)

    # 1. the region's headline takes the city its lead names
    posted = "Pedestrian killed on Mansfield Highway Monday night"
    cbs = "3 cars fatally hit man on North Texas highway, police say"
    lead = ("The Mansfield Police Department is investigating after they say witnesses reported that three cars hit a man late "
            "Monday night, leading to his death. The department said it happened around 11 p.m. along the southbound lanes of "
            "US-287.")
    assert same_fatal_incident(cbs, lead, posted)
    # another city's death in the lead, or a lead that names none, is not the death we posted
    assert not same_fatal_incident(cbs, lead.replace("Mansfield", "Arlington"), posted)
    assert not same_fatal_incident(cbs, "Police say three cars hit a man late Monday night.", posted)
    # a headline that names its own city keeps it, whatever the lead says
    assert not same_fatal_incident("3 cars fatally hit man on Arlington highway", lead, posted)
    # a person on foot hit by a vehicle is a crash, however the headline puts it; a bullet, a storm or lightning is not
    for t in (cbs, "Woman struck and killed by train in Fort Worth", "Teen killed after being hit by 18-wheeler in Arlington",
              "Driver hits pedestrian on I-30", "Pickup fatally strikes cyclist in Benbrook"):
        assert vehicle_hit(t) and happened(t), t
    for t in ("Man hit by stray bullet in Dallas", "Cowboys hit by injuries", "Fort Worth hit by storms",
              "Man struck by lightning at Lake Worth", "Train hits truck in Cleburne"):
        assert not vehicle_hit(t), t
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"4500a42da55bf159": {"at": "2026-12-29T06:51:00-06:00", "category": "traffic", "kind": "rss",
                                                 "scope": "local", "source": "NBC 5 DFW", "title": posted,
                                                 "lead": "Police say an adult man was hit and killed on southbound U.S. 287."}}
    state.save()
    story = Story(id="7a988f0d7bc3e455", source="CBS News Texas", source_kind="rss", title=cbs, summary=lead,
                  url="https://www.cbsnews.com/texas/news/deadly-mansfield-pedestrian-crashes-12-29-2026/",
                  published=datetime(2026, 12, 29, 13, 35, 34, tzinfo=timezone.utc), category_hint="traffic",
                  always_relevant=True)
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(why.startswith(f"same news already posted: {posted[:20]}") for _, why in report.skipped), report.skipped

    # 2. another city's business burglary, no one hurt, is that city's blotter
    wfaa = "'A sad icky feeling' | Another Dallas business burglary caught on camera"
    assert another_citys_blotter(wfaa)
    assert another_citys_blotter("Burglars hit three Plano businesses overnight")
    assert another_citys_blotter("Garland home burglarized while family was away")
    assert not another_citys_blotter("Fort Worth business burglary caught on camera")
    assert not another_citys_blotter("Dallas homeowner killed during burglary")
    burglary = Story(id="a5aafd02437839e4", source="WFAA", source_kind="rss", title=wfaa,
                     summary=("It's at least the second overnight break-in to a business in the neighborhood in as many weeks. "
                              "Dallas Police crime data shows burglaries down citywide this year."),
                     url="https://www.wfaa.com/article/news/local/dallas-county/another-bishop-arts-business-burglary-caught-camera/",
                     published=datetime(2026, 12, 29, 5, 31, 50, tzinfo=timezone.utc))
    kept, dropped = filter_stories([burglary], settings, State(settings.state_path.parent / "fresh.json"), now)
    assert not kept and dropped[0][1] == "another city's police blotter", dropped


def test_render_1419_a_forecast_whose_headline_names_only_the_cold_is_weather(settings, monkeypatch):
    """Dec 29, render 1419: CBS Texas's YouTube "Very cold morning ahead for North Texas" ("Tuesday will be partly cloudy and the
    coldest day for the rest of the year, with highs topping out in the upper 50s"), made at 10:25 pm, was filed as "other" and
    drafted as a link post for 10:11 am, after the 6:26 freeze card and the 8:06 NWS forecast: "cold" is no category word, and
    neither are "partly cloudy" or "highs topping out", so neither the weather cap nor the hold on a station's everyday forecast
    saw it. A headline whose words name no desk and that tells how the air or the sky will be for a part of the day or the
    week, as what is coming or with a lead that gives the sky or the day's highs, is the forecast; a cold case, a hot start, a
    warm welcome or a cool weekend's events are not."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category, sky_forecast
    from ftworthtv.models import Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    import ftworthtv.sources.article as article
    now = datetime(2026, 12, 29, 14, 12, 40, tzinfo=timezone.utc)
    title = "Very cold morning ahead for North Texas"
    lead = ("Tuesday will be partly cloudy and the coldest day for the rest of the year, with highs topping out in the upper "
            "50s.")

    def video(headline, summary=""):
        return Story(id="e87220d48937688d", source="CBS Texas", source_kind="video", title=headline, summary=summary,
                     url="https://www.youtube.com/watch?v=gql1aX_KdmA", published=datetime(2026, 12, 29, 4, 25, 46, tzinfo=timezone.utc),
                     extra={"video_id": "gql1aX_KdmA", "channel": "CBS Texas", "handle": "@CBSTexas", "scope": "dfw"})
    assert infer_category(video(title, lead)) == "weather"
    assert infer_category(video(title)) == "weather"                    # "ahead" says it is coming, lead or none
    for forecast in ("Warmer weekend ahead for North Texas", "Sunny and cool Sunday in store for North Texas",
                     "Cool Sunday start for North Texas", "Cloudy Monday, but a strong front arriving Tuesday"):
        assert infer_category(video(forecast)) == "weather", forecast
    assert sky_forecast("Cold start, warmer afternoon", "Highs near 60 under mostly sunny skies.")    # the lead's sky
    assert not sky_forecast("Cold start, warmer afternoon")                                         # nothing says when
    for other in ("Cold case solved in Fort Worth", "Warm welcome for troops returning to Fort Worth",
                  "Cool weekend events in Fort Worth", "Cold Stone Creamery opens in Keller"):
        assert infer_category(video(other)) != "weather", other
    assert infer_category(video("Mavericks off to hot start Tuesday")) == "sports"                    # a desk's word decides
    # end to end: the NWS forecast went out at 8:06, so the station's everyday forecast is held as the same forecast
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"forecast-2026-12-29": {"at": "2026-12-29T08:06:00-06:00", "category": "weather",
                                                    "kind": "nws_forecast", "title": "Fort Worth forecast for Tuesday, December 29"}}
    state.save()
    story = video(title, lead)
    monkeypatch.setattr(article, "enrich_summary", lambda s, min_len=160: s)
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)     # no photo search: the hold comes first
    settings.offline = False
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts, why
    assert story.category == "weather"
    assert why.get("e87220d48937688d", "").startswith("the NWS forecast for Fort Worth went out at 08:06"), why


def test_render_1423_a_stabbing_about_the_same_business_is_the_posted_stabbing(settings, monkeypatch):
    """Dec 29, render 1423: FOX 4's "Woman pretending to be DoorDash driver stabs Fort Worth employee in the forehead, police
    say" (its lead: police "responded to a stabbing call around 4:15 p.m. on Saturday at a business on Camp Bowie West
    Boulevard") was drafted for 11:01 am, 61 hours after WFAA's "Woman stabbed in forehead by another woman over DoorDash order,
    police say" went out (Dec 26, 9:04 pm). The 48-hour repeat window had passed; the dated-incident match wanted a city in both
    headlines and a teen, a child, a student or an officer in both; and "stabs" was no stabbing. An incident dated on or before
    our post's day, of the same kind, about the same named business, in no other city, is the incident we posted. The card's
    picture was the jail its suspect was booked into: a stabbing is a happening in any voice, a picture of it or none."""
    from datetime import datetime, timezone
    from ftworthtv.filters import same_named_incident
    from ftworthtv.images.subject import happened
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    title = "Woman pretending to be DoorDash driver stabs Fort Worth employee in the forehead, police say"
    posted = "Woman stabbed in forehead by another woman over DoorDash order, police say"
    assert same_named_incident(title, "", posted) and same_named_incident(posted, "", title)
    assert happened(title) and not happened("Mayor takes stabs at the budget plan")
    # another city, another kind, a killing against an injury, a Title Case headline, a city or an agency alone: two incidents
    for a, b in (("Man shot at Arlington Walmart, police say", "Teen shot outside Dallas Walmart on Saturday, police say"),
                 ("Man shot at Walmart, police say", "Woman stabbed at Walmart, police say"),
                 ("Man killed in shooting at QuikTrip, police say", "Two injured in shooting at QuikTrip parking lot"),
                 ("Man Shot At Walmart Police Say", "Man Shot At Walmart Store Police Say"),
                 ("Man shot in Fort Worth, police say", "Woman shot in Fort Worth, police say"),
                 ("FBI investigates shooting in Arlington", "FBI says shooting suspect arrested in Arlington"),
                 ("Mayor takes stabs at Walmart in budget speech", "Man stabbed at Walmart, police say")):
        assert not same_named_incident(a, "", b), (a, b)
    lead = ("Fort Worth police arrested a woman who posed as a DoorDash driver and stabbed an employee in the forehead after staff "
            "refused to hand over an order. Fort Worth police responded to a stabbing call around 4:15 p.m. on Saturday at a "
            "business on Camp Bowie West Boulevard. Police say the woman walked into the business and claimed she was picking up "
            "a DoorDash order. When employees asked her for proof of the pickup, an argument broke out and staff took the order "
            "back. She then stabbed a female employee in the forehead and drove away. Officers later caught her and booked her "
            "into the Tarrant County Corrections Center on Dec. 27.")
    state = State(settings.state_path)
    wfaa = Story(id="6b21c16160a7fb22", source="WFAA", source_kind="rss", title=posted,
                 published=datetime(2026, 12, 27, 1, 54, tzinfo=timezone.utc),
                 url="https://www.wfaa.com/article/news/local/tarrant-county/woman-stabbed-in-forehead-over-doordash-order-police/",
                 summary="Police say the the victim asked the suspect for proof to pick up a DoorDash order, after which the "
                         "suspect reportedly stabbed her with a sharp object from her car.")
    at = datetime(2026, 12, 27, 3, 4, tzinfo=timezone.utc)            # Saturday Dec 26, 9:04 pm
    state.record(PostDraft(story=wfaa, copy=PostCopy(category="crime", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    state.save()
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    fox = Story(id="a4e3183544bc8fb8", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=lead,
                url="https://www.fox4news.com/news/woman-pretending-be-doordash-driver-stabs-fort-worth-employee-forehead-police-say",
                published=datetime(2026, 12, 29, 15, 26, 19, tzinfo=timezone.utc), extra={"scope": "local"})
    report = run(settings, now=datetime(2026, 12, 29, 16, 12, tzinfo=timezone.utc), stories=[fox], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why.get("a4e3183544bc8fb8", "").startswith("same news already posted: Woman stabbed in forehead"), why


def test_render_1438_two_outlets_hall_of_fame_finalists_story_is_one_story(settings, monkeypatch):
    """Dec 29, render 1438: WFAA Sports' "Cowboys legends Jason Witten, Darren Woodson named 2027 Pro Football Hall of Fame
    finalists" waited on the day's spent sports cap, carried to the next morning, ninety minutes after CBS News Texas's "Cowboys
    legends Witten, Woodson advance in voting process for NFL Hall of Fame's 2027 class" went out (2:46 pm). The repeat check of
    a hall of fame read only its vote or induction: a step on the way to the vote, told by two outlets, is news once too."""
    from datetime import datetime, timezone
    from ftworthtv.filters import same_honor
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    import ftworthtv.pipeline as pipeline
    posted = "Cowboys legends Witten, Woodson advance in voting process for NFL Hall of Fame's 2027 class"
    title = "Cowboys legends Jason Witten, Darren Woodson named 2027 Pro Football Hall of Fame finalists"
    assert same_honor(title, "", posted) and same_honor(posted, "", title)
    assert same_honor("Witten, Woodson Named Pro Football Hall Of Fame Finalists", "", posted)
    # another finalist, the vote that follows, a vote that names the person's finalist years, another hall, an earlier step,
    # or the same man in other news: not the news we posted
    for a, b in (("Andre Johnson named 2027 Pro Football Hall of Fame finalist", posted),
                 ("Jason Witten elected to Pro Football Hall of Fame", posted),
                 ("Jason Witten elected to Pro Football Hall of Fame in his third year as a finalist", title),
                 ("Witten, Woodson named finalists for election to Pro Football Hall of Fame",
                  "Jason Witten elected to Pro Football Hall of Fame"),
                 ("Jason Witten named Texas Sports Hall of Fame finalist", posted),
                 ("Witten, Woodson named Pro Football Hall of Fame semifinalists", title),
                 ("Witten reflects on his long wait for the Hall of Fame", posted)):
        assert not same_honor(a, "", b), (a, b)
    state = State(settings.state_path)
    cbs = Story(id="c616908b04e3ef28", source="CBS News Texas", source_kind="rss", title=posted,
                published=datetime(2026, 12, 29, 19, 40, tzinfo=timezone.utc),
                url="https://www.cbsnews.com/texas/news/cowboys-witten-woodson-pro-football-hall-of-fame-finalists/",
                summary="Two Dallas Cowboys greats moved a step closer to Canton.")
    at = datetime(2026, 12, 29, 20, 46, tzinfo=timezone.utc)          # Monday Dec 29, 2:46 pm
    state.record(PostDraft(story=cbs, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="metricool-session", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    held = datetime(2026, 12, 29, 22, 13, tzinfo=timezone.utc)
    state.defer("c603799876ab7644", title, "daily cap for sports reached", held)
    state.save()
    monkeypatch.setattr(pipeline, "plan_image", lambda *a, **k: None)
    wfaa = Story(id="c603799876ab7644", source="WFAA Sports", source_kind="rss", title=title,
                 summary="Witten and Woodson are among 15 candidates still in contention for the Hall of Fame's Class of 2027, "
                         "which will be announced Feb. 13.",
                 url="https://www.wfaa.com/article/sports/nfl/cowboys/cowboys-legends-jason-witten-darren-woodson-named-pro-football-"
                     "hall-of-fame-finalists/287-0d5c3a51",
                 published=datetime(2026, 12, 29, 21, 5, 15, tzinfo=timezone.utc), category_hint="sports", always_relevant=True)
    # the next morning's first render, the sports cap spent no more
    report = run(settings, now=datetime(2026, 12, 30, 12, 12, tzinfo=timezone.utc), stories=[wfaa], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why.get("c603799876ab7644", "").startswith("same news already posted: Cowboys legends Witten, Woodson"), why


def test_render_1475_one_girls_later_death_told_by_two_outlets_is_one_post(settings):
    """Dec 31, render 1475: NBC 5's "Third girl, 11, dies days after Forney Christmas Eve house fire" and CBS News Texas's
    "11-year-old dies days after Christmas Eve fire killed her two older sisters in Kaufman County" were drafted in one render for
    6:52 and 7:17 am: one girl's death after the Christmas Eve fire, told by two outlets. The fire match wanted a city both
    headlines name (CBS names the county, NBC the town in it). Whichever is drafted or posted first, the other is that news."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_later_death
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2026, 12, 31, 12, 13, tzinfo=timezone.utc)
    nbc_title = "Third girl, 11, dies days after Forney Christmas Eve house fire"
    nbc_lead = ("An 11-year-old who had been hospitalized in intensive care has died, bringing the death toll to three as "
                "investigators work to determine what caused the fire. According to the Kaufman County Fire Marshal's Office, "
                "firefighters arrived to find flames and smoke coming from the single-story brick home.")
    cbs_title = "11-year-old dies days after Christmas Eve fire killed her two older sisters in Kaufman County"
    cbs_lead = ("An 11-year-old girl has died after a Christmas Eve house fire in Kaufman County, the family confirmed, bringing "
                "the death toll to three young sisters. Forney firefighters were called to the house around 12:30 p.m. after "
                "receiving a 911 call reporting a fire in the house.")

    def stories():
        return [Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=nbc_title, summary=nbc_lead,
                      url="https://www.nbcdfw.com/news/local/third-girl-dies-forney-christmas-eve-house-fire/4123329/",
                      published=now - timedelta(hours=8, minutes=27), category_hint="breaking", always_relevant=True,
                      extra={"scope": "dfw"}),
                Story(id="cbs", source="CBS News Texas", source_kind="rss", title=cbs_title, summary=cbs_lead,
                      url="https://www.cbsnews.com/texas/news/11-year-old-dies-christmas-eve-fire-killed-sisters-kaufman-county-"
                          "12-30-26/",
                      published=now - timedelta(hours=8, minutes=6), category_hint="breaking", always_relevant=True,
                      extra={"scope": "dfw"})]
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 3
    report = run(settings, now=now, stories=stories(), publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert len(report.drafts) == 1, ([d.story.title for d in report.drafts], why)
    other = "cbs" if report.drafts[0].story.id == "nbc" else "nbc"
    assert why.get(other, "").startswith("same news already posted"), why
    # either outlet's story posted, the other's is that news again
    for posted_title, story in ((nbc_title, stories()[1]), (cbs_title, stories()[0])):
        state = State(settings.state_path)
        state.data["posted"] = {"first": {"at": (now - timedelta(hours=5)).isoformat(), "category": "breaking", "scope": "dfw",
                                          "title": posted_title}}
        state.save()
        report = run(settings, now=now, stories=[story], publisher_name="dryrun")
        why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
        assert not report.drafts, why
        assert why.get(story.id, "").startswith((f"same news already posted: {posted_title[:20]}",
                                                 f"already posted from another outlet: {posted_title[:20]}")), why
    assert same_later_death(cbs_title, cbs_lead, nbc_title) and same_later_death(nbc_title, nbc_lead, cbs_title)
    # the first report of the deaths, a victim of another age, a death in another town and another kind of incident are news
    assert not same_later_death(nbc_title, nbc_lead, "Two children die after Christmas Eve house fire in Forney")
    assert not same_later_death("Second girl, 12, dies days after Forney house fire", "Forney firefighters ...", nbc_title)
    assert not same_later_death("11-year-old dies days after Mesquite house fire", "Mesquite firefighters ...", nbc_title)
    assert not same_later_death("11-year-old dies days after Forney crash", "Forney police said ...", nbc_title)
    assert not same_later_death("11-year-old hurt in Forney house fire", "Forney firefighters ...", nbc_title)


def test_render_1477_another_outlets_story_of_the_posted_band_trip_is_that_story(settings):
    """Dec 31, render 1477: WFAA's video "North Texas band scheduled to perform in Rose Parade waits after event's first-ever
    postponement" (Keller's Timber Creek band) was scheduled for 8:32 am while CBS News Texas's "North Texas high school
    marching band in limbo as extreme weather postpones Rose Parade" waited only for a picture, and NBC 5's "Timber Creek High
    School band's Rose Parade performance up in the air" was in the same render: one band's trip to one parade, three outlets.
    Two bands of two schools, or what happened next (the band marched, came home, pulled out), are news."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_band_trip
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2026, 12, 31, 13, 15, tzinfo=timezone.utc)
    posted = "North Texas band scheduled to perform in Rose Parade waits after event's first-ever postponement"
    cbs_title = "North Texas high school marching band in limbo as extreme weather postpones Rose Parade"
    nbc_title = "Timber Creek High School band's Rose Parade performance up in the air"
    stories = [Story(id="cbs", source="CBS News Texas", source_kind="rss", title=cbs_title,
                     summary=("The Keller ISD's Timber Creek High School was the only marching band from Texas selected to "
                              "participate in the 138th Rose Parade."),
                     url="https://www.cbsnews.com/texas/news/north-texas-marching-band-limbo-rose-parade-postponed/",
                     published=now - timedelta(hours=4), extra={"scope": "local"}),
               Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=nbc_title,
                     summary="The Timber Creek High School band from Keller traveled to Pasadena to march in the Rose Parade.",
                     url="https://www.nbcdfw.com/news/local/timber-creek-band-rose-parade/4123400/",
                     published=now - timedelta(hours=3), extra={"scope": "local"})]
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"band": {"at": (now - timedelta(minutes=5)).isoformat(), "category": "events", "scope": "dfw",
                                     "title": posted}}
    state.save()
    settings.max_posts = 3
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, ([d.story.title for d in report.drafts], why)
    for sid in ("cbs", "nbc"):
        assert why.get(sid, "").startswith(("same story already posted (another outlet or format): North Texas band",
                                            "same news already posted: North Texas band")), why
    assert same_band_trip(nbc_title, "", cbs_title) and same_band_trip(cbs_title, "", nbc_title)
    for t in ("Keller ISD band returns home after Rose Parade", "Timber Creek band marches in rescheduled Rose Parade",
              "Rose Parade gets new date; North Texas band still set to march", "Plano band marches in Macy's Thanksgiving Day Parade",
              "Rose Parade postponed in historic first; Wake-Texas CFP quarterfinal remains on"):
        assert not same_band_trip(t, "", posted), t
    assert not same_band_trip("Allen High School band's Rose Parade performance up in the air", "", nbc_title)
    assert not same_band_trip("Plano band marches in Rose Parade", "", "Keller band marches in Rose Parade")


def test_render_1509_an_airline_waiving_the_bands_fees_is_what_happened_next(settings):
    """Dec 31, render 1509: NBC 5's "American Airlines to waive flight change fees for Timber Creek band after Rose Parade
    postponement" (the band can now stay for Saturday's parade) was dropped as a repeat of WFAA's 8:32 am video of the band
    waiting. The trip's costs waived or covered, or the band now able to stay, is what happened next; FOX 4's band "scrambling
    to stay" is still the same wait, and a second outlet's copy of the waiver is the waiver told twice."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_band_trip
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2027, 1, 1, 2, 44, tzinfo=timezone.utc)
    posted = "North Texas band scheduled to perform in Rose Parade waits after event's first-ever postponement"
    aa_title = "American Airlines to waive flight change fees for Timber Creek band after Rose Parade postponement"
    fox_title = "North Texas high school band scrambling to stay in California after storm postpones Rose Parade"
    stories = [Story(id="aa", source="NBC 5 DFW", source_kind="rss", title=aa_title,
                     summary=("The Timber Creek Falcon Band said they will be able to stay in California to perform in the "
                              "rescheduled Rose Parade after American Airlines agreed to waive all fees associated with changing "
                              "the students' flights. Keller ISD announced the agreement on Facebook Thursday."),
                     url="https://www.nbcdfw.com/news/local/american-airlines-waive-fees-timber-creek-band-rose-parade/4123575/",
                     published=now - timedelta(hours=1), extra={"scope": "local"}),
               Story(id="fox", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox_title,
                     summary=("Heavy rain and lightning forced the first-ever weather postponement of the Rose Parade to "
                              "Saturday, leaving Keller ISD's Timber Creek Falcon Band scrambling for extra lodging and flight "
                              "costs."),
                     url="https://www.fox4news.com/news/north-texas-high-school-band-scrambling-stay-california-after-storm",
                     published=now - timedelta(hours=13), extra={"scope": "local"})]
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"band": {"at": (now - timedelta(hours=18)).isoformat(), "category": "events", "scope": "dfw",
                                     "title": posted}}
    state.save()
    settings.max_posts = 3
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert why.get("fox", "").startswith(("same story already posted (another outlet or format): North Texas band",
                                          "same news already posted: North Texas band")), why
    assert not why.get("aa", "").startswith(("same story already posted", "same news already posted")), why
    assert not same_band_trip(aa_title, "", posted)
    assert same_band_trip(fox_title, "", posted)
    assert same_band_trip("North Texas High School band asks for help after Rose Parade weather delay", "", posted)
    for t in ("Keller band can stay for Rose Parade after airline waives fees", "Donors cover costs so band gets to stay for Rose Parade",
              "Airline picks up the tab for Keller band's longer Rose Parade trip"):
        assert not same_band_trip(t, "", posted), t
    # another outlet's copy of the waiver, once the waiver is posted, is the waiver again
    assert same_band_trip("American Airlines waives fees so North Texas band can stay for Rose Parade", "", aa_title)


def test_render_1539_an_extra_flight_for_the_band_is_someone_helping(settings):
    """Jan 1, render 1539: FOX 4's "American Airlines adds extra flight to bring Timber Creek High School band home after Rose
    Parade delay" was dropped as a repeat of WFAA's Dec 31 video of the band waiting on the postponed parade. An extra flight
    added, or a plane or bus chartered, for the band is someone helping, as a waiver is; a band still trying to get home, or
    hoping for a flight, is the same wait, and a second outlet's copy of the extra flight is the flight told twice."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_band_trip
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2027, 1, 1, 23, 43, tzinfo=timezone.utc)
    posted = "North Texas band scheduled to perform in Rose Parade waits after event's first-ever postponement"
    fox_title = "American Airlines adds extra flight to bring Timber Creek High School band home after Rose Parade delay"
    stories = [Story(id="fox", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox_title,
                     summary=("American Airlines is adding an extra Sunday flight from LAX to DFW to bring Keller ISD's Timber "
                              "Creek Falcon Band home in time for school after severe weather postponed the Rose Parade."),
                     url="https://www.fox4news.com/news/american-airlines-adds-extra-flight-bring-timber-creek-high-school-band-home",
                     published=now - timedelta(minutes=53), extra={"scope": "local"})]
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"band": {"at": (now - timedelta(hours=39)).isoformat(), "category": "events", "scope": "dfw",
                                     "title": posted}}
    state.save()
    settings.max_posts = 3
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not why.get("fox", "").startswith(("same story already posted", "same news already posted")), why
    assert not same_band_trip(fox_title, "", posted)
    for t in ("Airline adding a special flight for Keller band after Rose Parade delay",
              "District charters a plane to bring Mansfield band back from Rose Parade",
              "Booster club charters buses for Burleson band after Rose Parade delay"):
        assert not same_band_trip(t, "", posted), t
    # still the wait: a band trying to get home, asking for help, or hoping an airline will add a flight
    for t in ("North Texas band asks for help to get home after Rose Parade delay",
              "Timber Creek band still waiting on flights home after Rose Parade delay",
              "Band hopes airline will add an extra flight after Rose Parade delay"):
        assert same_band_trip(t, "", posted), t
    # another outlet's copy of the extra flight, once it is posted, is the flight again
    assert same_band_trip("American Airlines adding extra flight for Timber Creek High School band after Rose Parade postponement",
                          "", fox_title)
    # the lead's "an extra Sunday flight" is the flight's day, not a day the news was done or said
    from ftworthtv.filters import incident_date, lead_day
    pub = (now - timedelta(minutes=53)).astimezone(settings.tz)
    lead = stories[0].summary
    assert lead_day(lead, pub) is None and incident_date(lead, pub) is None
    assert lead_day("The district will hold a Saturday service for the band in Keller.", pub) is None
    for text in ("A man was shot Sunday night in Mansfield, police said.", "A car hit a pole in a parking lot Sunday, police said.",
                 "The crash happened on a Sunday afternoon in Burleson.", "Keller ISD announced the agreement on Facebook Sunday."):
        assert lead_day(text, pub) == incident_date(text, pub) == pub.date() - timedelta(days=(pub.weekday() + 1) % 7 or 7), text

def test_render_1477_a_second_outlets_bb_gun_arrest_is_the_posted_arrest(settings):
    """Dec 31, render 1477: FOX 4's "'I felt a sharp pain': Teen arrested after dozens of drivers hit by BB gun fire in North
    Fort Worth" was scheduled for 8:07 am while WFAA's "Juvenile arrested for firing BB gun at vehicles on Fort Worth roadway,
    police say" waited on its headline-only feed: one teenager's BB-gun shots at passing cars, an arrest in both, two shared
    words. A charge, an injury, a second shooter or another city's shots are news."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_bb_gun_incident
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2026, 12, 31, 13, 15, tzinfo=timezone.utc)
    fox = "‘I felt a sharp pain’: Teen arrested after dozens of drivers hit by BB gun fire in North Fort Worth"
    wfaa = "Juvenile arrested for firing BB gun at vehicles on Fort Worth roadway, police say"
    story = Story(id="wfaa", source="WFAA", source_kind="rss", title=wfaa,
                  summary="Police said several drivers reported their vehicles were hit by BB gun fire on a north Fort Worth road.",
                  url="https://www.wfaa.com/article/news/local/fort-worth-juvenile-arrested-bb-gun-vehicles/287-1/",
                  published=now - timedelta(hours=5), category_hint="crime", extra={"scope": "local"})
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"fox": {"at": (now - timedelta(minutes=10)).isoformat(), "category": "crime", "scope": "local",
                                    "title": fox}}
    state.save()
    settings.max_posts = 3
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why.get("wfaa", "").startswith(("same news already posted: ‘I felt a sharp pain’",
                                           "already posted from another outlet: ‘I felt a sharp pain’")), why
    assert same_bb_gun_incident(wfaa, "", fox) and same_bb_gun_incident(fox, "", wfaa)
    assert same_bb_gun_incident("Teen arrested for shooting BB gun at moving cars in North Fort Worth", "", fox)
    for t in ("Teen charged after BB gun shots hit cars in Fort Worth", "Second teen arrested in Fort Worth BB gun shootings",
              "Driver hurt by BB gun fire in Arlington", "Teen arrested after shooting at cars in Fort Worth",
              "Driver hurt by BB gun fire in Fort Worth"):
        assert not same_bb_gun_incident(t, "", fox), t


def test_render_1542_another_stations_video_of_the_posted_holiday_shooting_is_that_story(settings):
    """Jan 1, render 1542: NBC 5's YouTube "Boy critically injured minutes into new year in Arlington shooting | NBCDFW" and
    WFAA's "Child shot during New Year's Eve celebrations in Arlington" were held that evening by the crime cap, hours after
    FOX 4's "Arlington boy injured by possible celebratory gunfire on New Year's Day" went out, and the next morning's first
    render would have taken NBC 5's as new: one child shot in one city as the year turned, the headlines sharing the city, the
    boy and "injured". A death, an arrest, a name, a second child, the family's words, another city, another holiday, a girl
    for a boy, a teenager or a man for a child, or other ages are news."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_holiday_child_shooting
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2027, 1, 2, 12, 12, tzinfo=timezone.utc)
    fox = "Arlington boy injured by possible celebratory gunfire on New Year's Day"
    nbc = "Boy critically injured minutes into new year in Arlington shooting | NBCDFW"
    wfaa = "Child shot during New Year's Eve celebrations in Arlington"
    story = Story(id="nbc", source="NBC 5 DFW", source_kind="video", title=nbc,
                  summary="Police believe a 9-year-old boy may have been struck by celebratory gunfire.",
                  url="https://www.youtube.com/watch?v=example0001", published=now - timedelta(hours=3),
                  category_hint="crime", image_credit="Video: NBC 5 DFW", image_policy="none",
                  extra={"scope": "local", "video_id": "example0001", "channel": "NBC 5 DFW"})
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"fox": {"at": (now - timedelta(hours=19)).isoformat(), "category": "crime", "scope": "local",
                                    "title": fox}}
    state.save()
    settings.max_posts = 3
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why.get("nbc", "").startswith(("same news already posted: Arlington boy injured by possible celebratory gunfire",
                                          "already posted from another outlet: Arlington boy injured by possible celebratory")), why
    assert same_holiday_child_shooting(nbc, "", fox) and same_holiday_child_shooting(fox, "", nbc)
    assert same_holiday_child_shooting(wfaa, "", fox) and same_holiday_child_shooting(nbc, "", wfaa)
    assert same_holiday_child_shooting("Keller 9-year-old hurt by stray bullet on New Year's Eve", "",
                                       "Child wounded by celebratory gunfire in Keller as the new year began")
    assert same_holiday_child_shooting("Boy shot minutes into 2027 in Mansfield", "",
                                       "Mansfield boy injured by celebratory gunfire on New Year's Day")
    for t in ("Arlington boy hit by celebratory gunfire on New Year's dies",
              "Man arrested in New Year's gunfire that hurt Arlington boy",
              "Arlington boy shot on New Year's Eve named as police search for shooter",
              "Two children shot during New Year's Eve celebrations in Arlington",
              "Mother of Arlington boy shot on New Year's asks shooter to come forward",
              "Arlington boy hit by celebratory gunfire on New Year's back home from hospital",
              "Girl shot during New Year's Eve celebrations in Arlington",
              "Teen shot during New Year's Eve celebrations in Arlington",
              "Arlington man injured by celebratory gunfire on New Year's Day",
              "Boy injured by celebratory gunfire on New Year's Day in Mansfield",
              "Arlington boy injured in shooting on Fourth of July",
              "Arlington boy hurt in New Year's Day crash"):
        assert not same_holiday_child_shooting(t, "", fox), t
    assert not same_holiday_child_shooting("Mansfield boy, 9, shot on New Year's Eve", "",
                                           "Mansfield 12-year-old injured by celebratory gunfire on New Year's Day")


def test_render_1550_another_stations_account_of_the_posted_hospital_crash_is_that_story(settings, monkeypatch):
    """Jan 1, render 1550: three stations' accounts of one New Year's shooting in Dallas whose wounded crashed through a
    hospital's emergency room entrance were all held by the day's crime cap and deferred, and the next day's renders could
    have posted two: the headlines share the city and a car crashing into a hospital, and no repeat check paired them. How
    many were shot is the incident itself; an arrest, a charge, a name, a later death, a lawsuit, a second crash, the
    entrance reopened, another city or another named hospital is news."""
    import itertools
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_hospital_crash
    from ftworthtv.models import Story
    from ftworthtv.state import State
    wfaa = "Car crashes into Dallas hospital after 3 injured, 1 killed in shooting, police say"
    fox = "Victims crash into Dallas hospital after East Oak Cliff shooting"
    nbc = "Car crashes through emergency room entrance at Methodist Dallas Medical Center"
    for new, posted in itertools.permutations((wfaa, fox, nbc), 2):
        assert same_hospital_crash(new, "", posted), (new, posted)
    assert same_hospital_crash("SUV slams into Medical City Arlington emergency room", "",
                               "Driver plows into Medical City Arlington ER")
    assert same_hospital_crash("Car barrels through ER doors at Fort Worth hospital", "",
                               "Vehicle crashes into Fort Worth hospital emergency room entrance")
    for t in ("Man arrested after car crashes into Dallas hospital following shooting",
              "Driver charged after car crashes through Methodist Dallas Medical Center ER",
              "Shooting victim who crashed into Dallas hospital dies",
              "Victims identified after car crashes into Dallas hospital",
              "Methodist Dallas emergency room entrance reopens after car crashes through it",
              "Second car crashes into Dallas hospital in two days",
              "Family sues after car crashes into Dallas hospital",
              "Car crashes into Fort Worth hospital after shooting",                  # another city
              "Car crashes into Parkland Memorial Hospital emergency room in Dallas",  # another hospital
              "Car crashes into Dallas home after shooting",                          # no hospital
              "Car crashes into home near Dallas hospital",
              "Victims of Dallas shooting driven to hospital"):
        assert not same_hospital_crash(t, "", nbc), t

    now = datetime(2027, 1, 2, 12, 12, tzinfo=timezone.utc)
    stories = {
        "wfaa": Story(id="wfaa", source="WFAA", source_kind="rss", title=wfaa,
                      summary="Dallas police said four people were shot and one died. Two of the wounded drove themselves "
                              "to the hospital and crashed into it, police said.",
                      url="https://www.wfaa.com/article/news/crime/car-crashes-into-dallas-hospital-after-shooting/287-example",
                      published=now - timedelta(hours=12), category_hint="crime"),
        "fox": Story(id="fox", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox,
                     summary="Dallas police are investigating a shooting that left one person dead and three others hurt on "
                             "New Year's Day. A car carrying two of the wounded crashed into the hospital.",
                     url="https://www.fox4news.com/news/victims-crash-into-dallas-hospital-after-shooting",
                     published=now - timedelta(hours=20), category_hint="crime"),
    }
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 3
    # NBC 5's account went out; WFAA's, held overnight by the crime cap, is the morning's candidate
    state = State(settings.state_path)
    state.data["posted"] = {"nbc": {"at": (now - timedelta(hours=3)).isoformat(), "category": "crime", "scope": "dfw",
                                    "title": nbc}}
    state.save()
    report = run(settings, now=now, stories=[stories["wfaa"]], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, why
    assert why.get("wfaa", "").startswith("same news already posted: Car crashes through emergency room entrance"), why
    # ... and two accounts new in one run are one draft, whichever comes first (the render allows two DFW stories a run)
    monkeypatch.setenv("FTWTV_NON_LOCAL_PER_RUN", "2")
    for order in (("wfaa", "fox"), ("fox", "wfaa")):
        state = State(settings.state_path)
        state.data["posted"], state.data["deferred"] = {}, {}
        state.save()
        report = run(settings, now=now, stories=[stories[k] for k in order], publisher_name="dryrun")
        assert len(report.drafts) == 1, (order, [d.story.title for d in report.drafts], report.skipped, report.dropped)
        assert any(r.startswith("same news already posted: ") for _, r in report.skipped), (order, report.skipped)


def test_render_1514_one_years_heat_record_told_by_a_second_outlet_is_that_story(settings):
    """Jan 1, render 1514: FOX 4's "2026 was the hottest year on record for Dallas-Fort Worth" was drafted for the morning
    after CBS News Texas's "2026 is officially the warmest year in Dallas-Fort Worth history, National Weather Service
    confirms" went out at 8:57 pm. One year's record for one place is one story; another year, another kind of record or the
    planet's record is other news."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_record_year
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2027, 1, 1, 12, 13, tzinfo=timezone.utc)
    posted = "2026 is officially the warmest year in Dallas-Fort Worth history, National Weather Service confirms"
    fox_title = "2026 was the hottest year on record for Dallas-Fort Worth"
    stories = [Story(id="fox", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox_title, category="weather",
                     summary=("DALLAS - It wasn't just hot in North Texas in 2026, it was record-setting hot. The National Weather "
                              "Service reports that 2026 was the hottest year on record for the Dallas-Fort Worth metroplex. The "
                              "average daily temperature in DFW in 2026 came in at 71.2°."),
                     url="https://www.fox4news.com/weather/2026-was-hottest-year-record-dallas-fort-worth",
                     published=now - timedelta(hours=6, minutes=30), extra={"scope": "local"})]
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"] = {"warm": {"at": (now - timedelta(hours=9, minutes=16)).isoformat(), "category": "weather",
                                     "scope": "local", "title": posted}}
    state.save()
    settings.max_posts = 3
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, ([d.story.title for d in report.drafts], why)
    assert why.get("fox", "").startswith(("same news already posted: 2026 is officially the warmest",
                                          "same story already posted (another outlet or format): 2026 is officially")), why
    assert same_record_year(fox_title, "", posted)
    assert same_record_year("2026 was the hottest year on record, NWS says",
                            "The National Weather Service reports that 2026 was the hottest year on record for the Dallas-Fort "
                            "Worth metroplex.", posted)
    for t in ("2025 was the hottest year on record for Dallas-Fort Worth", "2026 was Earth's hottest year on record, scientists say",
              "2026 was the driest year on record for Dallas-Fort Worth", "Hottest day of the year: 2026 ends warm in DFW",
              "US had its hottest year on record in 2026"):
        assert not same_record_year(t, "", posted), t


def test_render_1516_a_games_result_after_a_post_that_gave_its_score_is_that_game(settings):
    """Jan 1, render 1516: WFAA's "Missouri-Baylor brawl in Texas Bowl leads to 8 players ejected and apologies from both
    programs" went out at 8:16 am with the caption "The final minute of Missouri's 31-28 win over Baylor in the Texas Bowl was
    marred by a bench-clearing brawl that ended with eight players ejected.", and another outlet's "Baylor falls to Missouri
    31-28 in Texas Bowl" read as a game not yet posted: the game check compared the result with the posted headline, which gave
    no score, and the caption's 25-word first sentence was too long for the record to keep as its lead. A sports post's record
    keeps its caption's score sentence, and a later result of that game is the game already posted. Another game between the
    two teams (another score), another bowl, and news of its own (a suspension) are not."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_game_told
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State, posted_result
    now = datetime(2027, 1, 1, 15, 42, tzinfo=timezone.utc)                  # 9:42 am Central
    posted = "Missouri-Baylor brawl in Texas Bowl leads to 8 players ejected and apologies from both programs"
    caption = ("The final minute of Missouri's 31-28 win over Baylor in the Texas Bowl was marred by a bench-clearing brawl "
               "that ended with eight players ejected.")
    brawl = Story(id="brawl", source="WFAA Sports", source_kind="rss", title=posted, summary=caption,
                  url="https://www.wfaa.com/article/sports/ncaa/ncaaf/missouri-baylor-brawl-in-texas-bowl/616-1",
                  category_hint="sports", published=now - timedelta(hours=3, minutes=30), extra={"scope": "texas"})
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.record(PostDraft(story=brawl, copy=PostCopy(category="sports", headline="h", caption=caption, first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), datetime(2027, 1, 1, 8, 16, tzinfo=settings.tz),
                 "2027-01-01")
    state.save()
    rec = State(settings.state_path).data["posted"]["brawl"]
    assert "lead" not in rec and rec["result"] == caption            # too long for a lead; the score sentence is kept

    result = Story(id="cbs", source="CBS News Texas", source_kind="rss", title="Baylor falls to Missouri 31-28 in Texas Bowl",
                   summary=("Missouri beat Baylor 31-28 in a fight-filled Texas Bowl that included a late benches-clearing brawl "
                            "Thursday night."),
                   url="https://www.cbsnews.com/texas/news/baylor-falls-to-missouri-texas-bowl/", category_hint="sports",
                   published=now - timedelta(hours=1), extra={"scope": "texas"})
    settings.max_posts = 3
    report = run(settings, now=now, stories=[result], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped} | {s.id: r for s, r in report.dropped}
    assert not report.drafts, ([d.story.title for d in report.drafts], why)
    assert why.get("cbs", "").startswith("same news already posted: Missouri-Baylor brawl in Texas Bowl"), why

    told = f"{posted} {rec['result']}"
    assert not same_game_told(result.title, result.summary, posted)          # the headline alone gives no score
    assert same_game_told(result.title, result.summary, told)
    assert same_game_told("Missouri holds off Baylor 31-28 in Texas Bowl marred by late brawl",
                          "Missouri beat Baylor 31-28 on Thursday night in Houston.", told)
    assert not same_game_told("Baylor beats Missouri 70-65 in men's basketball", "Baylor beat Missouri 70-65 on Saturday.", told)
    assert not same_game_told("Texas beats Wake Forest 35-21 in Rose Bowl", "Texas beat Wake Forest 35-21 Thursday.", told)
    assert not same_game_told("Big 12 suspends four Baylor players after Texas Bowl brawl",
                              "Baylor lost 31-28 to Missouri in the Texas Bowl.", told)
    assert posted_result(caption, "crime") == ""                              # only a sports post keeps a score sentence
    assert posted_result("TCU named its new defensive coordinator on Thursday.", "sports") == ""
