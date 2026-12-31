from ftworthtv.examples import example_stories
from ftworthtv.filters import filter_stories
from ftworthtv.models import PostCopy
from ftworthtv.state import State
from ftworthtv.writer import build_system_prompt, finalize, template_copy, write_copy


def test_template_writer_covers_every_kind(settings, now, tmp_path):
    kept, _ = filter_stories(example_stories(settings, now), settings, State(tmp_path / "s.json"), now)
    kinds_seen = set()
    for story in kept:
        copy, writer = write_copy(story, settings, now)   # no ANTHROPIC_API_KEY in tests -> template
        assert writer == "template"
        assert not copy.skip
        assert copy.caption and len(copy.caption) < 900
        assert "http" not in copy.caption and "#" not in copy.caption
        assert "{photo_credit}" in copy.first_comment and story.url in copy.first_comment
        assert copy.hashtags == []                                   # dallas style: no hashtags on Facebook
        assert len(copy.headline) <= 120
        assert "Follow us" not in copy.caption                        # no follow line, like the Dallas captions
        body = copy.caption.split("\n\nFollow us")[0]
        assert "📍" not in body and "•" not in body and len(body) <= 420
        kinds_seen.add(story.source_kind)
    assert {"rss", "nws_alert", "event", "event_roundup"} <= kinds_seen


def test_alert_template_mentions_end_time(settings, now, tmp_path):
    kept, _ = filter_stories(example_stories(settings, now), settings, State(tmp_path / "s.json"), now)
    alert = next(s for s in kept if s.source_kind == "nws_alert")
    copy = template_copy(alert, settings, now)
    assert copy.caption.startswith("The National Weather Service has issued a Severe Thunderstorm Warning for Tarrant, TX until")
    settings.brand["caption"]["style"] = "detailed"
    copy = template_copy(alert, settings, now)
    assert copy.caption.startswith("⚠️ Severe Thunderstorm Warning")


def test_finalize_strips_urls_and_hashtags_and_fills_defaults(settings, now, tmp_path):
    settings.brand["caption"]["hashtags"] = True
    kept, _ = filter_stories(example_stories(settings, now), settings, State(tmp_path / "s.json"), now)
    story = kept[0]
    raw = PostCopy(headline="A very long headline that keeps going and going well past sixty characters.", caption="Hook #FortWorth https://x.y/z\n\n\n\nmore",
                   first_comment="", hashtags=["#one", "two", "#one"], category="food")
    out = finalize(raw, story, settings)
    assert "http" not in out.caption and "#" not in out.caption and "\n\n\n" not in out.caption
    assert out.hashtags[:2] == ["#one", "#two"] and len(out.hashtags) <= 8
    assert story.url in out.first_comment and "{photo_credit}" in out.first_comment
    assert len(out.headline) <= 121


def test_system_prompt_carries_brand(settings):
    prompt = build_system_prompt(settings)
    assert settings.brand["page_name"] in prompt and settings.brand["handle"] in prompt and "{photo_credit}" in prompt



def test_dallas_caption_shapes(settings, now, tmp_path):
    from ftworthtv.models import Story
    from ftworthtv.writer import dallas_caption, finalize, template_copy
    s = Story(id="x", source="Fort Worth Report", source_kind="rss", title="New barbecue joint opens on Magnolia Avenue in Near Southside",
              summary="A family-run smokehouse opened its doors on Magnolia Avenue this week. Lines wrapped around the block.", url="https://x/y", category="food")
    # "Lines wrapped around the block." is five words: too short to be a real sentence, so the title leads and it is dropped
    # the headline is on the card; the caption carries the article's own sentence (never the headline again)
    assert dallas_caption(s, settings, now, "food") == ["A family-run smokehouse opened its doors on Magnolia Avenue this week."]
    t = Story(id="t", source="FOX 4", source_kind="rss", title="Crash shuts down northbound I-35W near downtown Fort Worth during morning rush",
              summary="All northbound lanes were closed after a multi-vehicle crash.", url="https://x/z", category="traffic")
    assert dallas_caption(t, settings, now, "traffic") == ["All northbound lanes were closed after a multi-vehicle crash."]
    w = Story(id="w", source="Fort Worth Police Department", source_kind="wanted", title="WANTED: Sample Person", summary="", url="https://x/w", category="crime",
              extra={"agency": "Fort Worth Police Department", "name": "Sample Person", "charge": "Aggravated Robbery", "reward": "$2,000", "tip_phone": "817-469-TIPS (8477)"})
    lines = dallas_caption(w, settings, now, "crime")
    assert lines[0].startswith("Fort Worth police are looking for Sample Person, wanted for aggravated robbery.")
    out = finalize(template_copy(t, settings, now), t, settings)
    assert "Follow us" not in out.caption and out.hashtags == [] and "🚨" not in out.caption   # no emoji, like the reference captions


def test_submitted_clip_credit_matches_dallas_shape(settings, now):
    from ftworthtv.models import Story
    from ftworthtv.writer import dallas_caption
    s = Story(id="c", source="Submission", source_kind="rss", title="Large fire on I-35W and Western Center this afternoon", summary="",
              url="", category="breaking", extra={"credit": "IG/ username"})
    assert dallas_caption(s, settings, now, "breaking") == ["Large fire on I-35W and Western Center this afternoon"]
    from ftworthtv.writer import finalize, template_copy
    out = finalize(template_copy(s, settings, now), s, settings)
    assert "via" not in out.caption and "IG/ username" in out.first_comment        # credit lives in the first comment now


def test_claude_code_writer_parses_headless_output(settings, now, tmp_path, monkeypatch):
    import json, os, stat
    from ftworthtv.models import Story
    from ftworthtv.writer import write_copy
    fake = tmp_path / "claude"
    inner = {"skip": False, "skip_reason": "", "category": "food", "headline": "New BBQ on Magnolia", "caption": "New barbecue spot just opened on Magnolia Avenue",
             "first_comment": "Source: Fort Worth Report https://x/y\n{photo_credit}", "hashtags": [], "image_query": "Texas barbecue plate", "location": "Fort Worth, TX"}
    fake.write_text("#!/bin/sh\nprintf '%s' '" + json.dumps({"type": "result", "subtype": "success", "result": json.dumps(inner)}).replace("'", "'\"'\"'") + "'\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    settings.claude_code_oauth_token = "sk-ant-oat01-test"
    settings.writer = "auto"
    story = Story(id="s", source="Fort Worth Report", source_kind="rss", title="New barbecue joint opens on Magnolia Avenue",
                  summary="A new barbecue spot opened on Magnolia Avenue this week, the owner said.", url="https://x/y", category="food")   # a headline alone is skipped before any writer
    copy, writer = write_copy(story, settings, now)
    assert writer == "claude-code" and copy.caption.startswith("New barbecue spot just opened on Magnolia Avenue")
    assert "Follow us" not in copy.caption
    settings.writer = "template"
    _, writer = write_copy(story, settings, now)
    assert writer == "template"


def test_all_caps_titles_are_tidied(settings, now):
    from ftworthtv.models import Story
    from ftworthtv.writer import dallas_caption
    s = Story(id="g", source="Fort Worth Business Press", source_kind="rss", title="GOODWILL NORTH CENTRAL TEXAS ANNOUNCES NEW HASLET STORE AND DONATION CENTER", summary="", url="https://x/g", category="business")
    assert dallas_caption(s, settings, now, "business") == ["Goodwill North Central Texas Announces New Haslet Store And Donation Center"]


def test_topic_image_queries(settings, now):
    from ftworthtv.models import Story
    from ftworthtv.writer import template_copy
    s = Story(id="p", source="CultureMap", source_kind="rss", title="Fort Worth Parade of Lights 2026: street closures, parking & more", summary="", url="https://x/p", category="events")
    assert template_copy(s, settings, now).image_query == "Fort Worth Parade of Lights"
    c = Story(id="c", source="NBC 5", source_kind="rss", title="Cowboys host Eagles at AT&T Stadium on Thanksgiving", summary="", url="https://x/c", category="sports")
    assert template_copy(c, settings, now).image_query == "category:AT&T Stadium"
    # render 1495: a team story that is no game at its stadium searches no stadium, and no turkey stands in for the players
    c = Story(id="c", source="NBC 5", source_kind="rss", title="Cowboys trade football for food service in Thanksgiving tradition", summary="", url="https://x/c", category="sports")
    assert template_copy(c, settings, now).image_query == "football stadium Texas"


def test_a_charge_qualifier_is_not_a_second_charge():
    """Render 108, Nov 22: FWPD lists "Aggravated Assault, Deadly Weapon"; the card said "wanted for aggravated assault and
    deadly weapon"."""
    from ftworthtv.writer import charge_phrase
    assert charge_phrase("Aggravated Assault, Deadly Weapon") == "for aggravated assault with a deadly weapon"
    assert charge_phrase("Aggravated Assault W/Deadly Weapon") == "for aggravated assault with a deadly weapon"
    assert charge_phrase("Assault, Family Violence") == "for assault involving family violence"
    assert charge_phrase("Aggravated Assault, Parole Violation") == "for aggravated assault and parole violation"
    assert charge_phrase("Failure to Comply, Sex Offender") == "on a sex offender failure-to-comply charge"


def test_a_sentence_that_restates_the_one_before_is_dropped():
    """Render 121, Nov 22: the Cowboys' red-light caption said the same thing twice in other words; the TCC caption ended on
    'The courses will remain available to students.' after opening with the same fact."""
    from ftworthtv.writer import _sentences, _similar
    a = "AT&T Stadium will glow red Nov. 23 as the Dallas Cowboys celebrate 30 years with The Salvation Army Red Kettle campaign."
    b = ("The Dallas Cowboys will bathe AT&T Stadium in Arlington in red light to celebrate the 30th anniversary of the team's "
         "partnership with The Salvation Army's Red Kettle campaign.")
    assert _similar(a, b)
    assert _similar("The eliminated courses are not being discontinued and will remain active in TCC's catalog and available for enrollment.",
                    "The courses will remain available to students.")
    assert not _similar("Police arrested the man Saturday night near Camp Bowie.", "The man was released Sunday after posting bond.")
    assert len(_sentences(a + " " + b)) == 1


def test_render_1101_a_race_finish_is_sports_said_once_and_spelled_as_the_headline(settings):
    """Dec 21, render 1101: NBC 5's "Southlake cousins finish as fastest American men at Antarctic Ice Marathon, tied for 7th"
    was filed as crime for a runner's "we all wanted to do the most extreme marathon" (its video, "Southlake cousins conquer
    Antarctic marathon after just 3 years of running", went to weather for "the icy challenge"), and its caption opened on the
    page's dek ("... finished the Antarctic Ice Marathon in 4:17, tying for seventh place.") with the lede saying the time and
    the place again, as "Two cousins from South Lake ...". A race someone runs, finishes or wins is sports; wanting something
    is no "wanted" poster; a race's time or placing said twice is a repeat; a place the headline writes as one word keeps it."""
    from datetime import datetime, timezone

    from ftworthtv.filters import infer_category, race_title
    from ftworthtv.models import Story
    from ftworthtv.writer import joined_place, race_result_terms, write_copy
    title = "Southlake cousins finish as fastest American men at Antarctic Ice Marathon, tied for 7th"
    summary = ("Kaleb Bryan and Giovanni Ganzalez trained for months and finished the Antarctic Ice Marathon in 4:17, tying for "
               "seventh place. Two cousins from South Lake are among the fastest American men to finish the Runbuk's Antarctic "
               "Ice Marathon, after completing the 26.2-mile race in 4 hours, 17 minutes and tying for seventh place. Kaleb Bryan "
               "and Giovanni Ganzalez have only been running for about three years, but their shared passion for challenging "
               "themselves led them to take on one of the most extreme marathon experiences imaginable. For the cousins, the "
               "challenge was about more than running. It was about pushing their limits and taking on an unforgettable experience "
               "together. \u201cEveryone there gives, goes all in, in everything that they do. So we were all there to run a marathon, "
               "but we all wanted to do the most extreme marathon. We all wanted it to go all in on this experience,\u201d Bryan said.")
    story = Story(id="ice", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary,
                  url="https://www.nbcdfw.com/news/local/southlake-cousins-antarctic-ice-marathon-finish-tied-7th/4120319/",
                  published=datetime(2026, 12, 21, 4, 4, tzinfo=timezone.utc), extra={"scope": "local"})
    assert infer_category(story) == "sports"
    video = Story(id="v", source="NBC 5 DFW", source_kind="youtube",
                  title="Southlake cousins conquer Antarctic marathon after just 3 years of running",
                  summary="NBC 5's Jala Washington shares how the cousins prepared for the icy challenge and what inspired them.",
                  url="https://www.youtube.com/watch?v=66lO9-YH2xg", published=datetime(2026, 12, 21, 5, 5, tzinfo=timezone.utc))
    assert infer_category(video) == "sports"
    for other in ("Council approves budget after marathon meeting", "UTA Dance Marathon raises $300K for Cook Children's",
                  "Cowtown Marathon road closures: what to know", "Netflix movie marathon record set by Fort Worth fan"):
        assert not race_title(other), other
    assert race_title("Runners fill downtown for the Cowtown Marathon")
    # "wanted" by the police is still a crime word
    wanted = Story(id="w", source="NBC 5 DFW", source_kind="rss", title="Fort Worth police search for man in east side robbery",
                   summary="The suspect is wanted for aggravated robbery and is considered armed.", url="https://www.nbcdfw.com/x/1/",
                   published=datetime(2026, 12, 21, 4, 4, tzinfo=timezone.utc))
    assert infer_category(wanted) == "crime"

    assert race_result_terms("finished in 4:17, tying for seventh place.") == {"time 4:17", "place 7"}
    assert race_result_terms("completing the race in 4 hours, 17 minutes and tying for seventh place") == {"time 4:17", "place 7"}
    assert race_result_terms("The doors open at 4:17 p.m. In the first place, nobody asked.") == set()
    assert joined_place("Two cousins from South Lake are among", title) == "Two cousins from Southlake are among"
    assert joined_place("near South Lake Worth", "Southlake man wins") == "near South Lake Worth"

    story.category = "sports"
    copy, _ = write_copy(story, settings, datetime(2026, 12, 21, 14, 10, tzinfo=timezone.utc))
    assert not copy.skip, copy.skip_reason
    assert copy.caption.startswith("Two cousins from Southlake are among the fastest American men"), copy.caption
    assert "South Lake" not in copy.caption and copy.caption.count("seventh place") == 1, copy.caption


def test_render_1325_a_function_word_typed_twice_is_one_word(settings):
    """Dec 26, render 1325: WFAA's only sentence on the DoorDash stabbing read "Police say the the victim asked the suspect for
    proof ...", and the caption would have carried the station's slip. A short function word typed twice is one word; "that
    that" and "is is" can be English ("what it is is a scam") and stay."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.writer import _sentences
    out = " ".join(_sentences("Police say the the victim asked the suspect for proof to pick up a DoorDash order."))
    assert "the the" not in out and "Police say the victim asked" in out, out
    assert "The victim" in " ".join(_sentences("The the victim was taken to a hospital in stable condition."))
    kept = " ".join(_sentences("What it is is a scam, police said. They said that that car was stolen."))
    assert "it is is a scam" in kept and "that that car" in kept, kept
    assert "at AT&T Stadium" in " ".join(_sentences("The tour will include a stop at AT&T Stadium in Arlington on Monday."))
    story = Story(id="6ad84382a13c4fdc", source="WFAA", source_kind="rss", category="crime",
                  title="Woman stabbed in forehead by another woman over DoorDash order, police say",
                  summary="Police say the the victim asked the suspect for proof to pick up a DoorDash order, after which the "
                          "suspect reportedly stabbed her with a sharp object from her car.",
                  url="https://www.wfaa.com/article/news/local/tarrant-county/woman-stabbed-in-forehead-over-doordash-order-"
                      "police/287-6ad84382-a13c-4fdc-b5e6-d80bebb8e6c0",
                  published=datetime(2026, 12, 27, 1, 54, tzinfo=timezone.utc),
                  extra={"feed_tags": ["tarrant-county", "news", "local", "crime"], "scope": "local"})
    copy, _ = write_copy(story, settings, datetime(2026, 12, 27, 2, 12, tzinfo=timezone.utc))
    assert not copy.skip, copy.skip_reason
    assert "the the" not in copy.caption.lower() and copy.caption.startswith("Police say the victim asked the suspect"), copy.caption
