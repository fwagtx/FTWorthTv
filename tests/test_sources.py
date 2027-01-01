import json

from ftworthtv.examples import _fill, example_stories
from ftworthtv.sources import nws, rss, ticketmaster


def test_rss_parse_extracts_items_images_and_dates(examples_dir, now):
    cfg = {"name": "Fort Worth Report", "always_relevant": True, "image_policy": "none", "weight": 1.0}
    stories = rss.parse_feed(cfg, _fill((examples_dir / "fortworth_report_feed.xml").read_text(), now, now.tzinfo), now)
    assert len(stories) == 7
    bbq = next(s for s in stories if "barbecue" in s.title.lower())
    assert bbq.image_url == "https://example.com/images/bbq.jpg"
    assert bbq.published is not None and bbq.age_hours(now) < 1
    assert bbq.summary.startswith("A family-run smokehouse")
    assert bbq.always_relevant and bbq.image_policy == "none"


def test_rss_thumbnail_extraction(examples_dir, now):
    cfg = {"name": "FOX 4 Dallas-Fort Worth", "weight": 0.8}
    stories = rss.parse_feed(cfg, _fill((examples_dir / "fox4_feed.xml").read_text(), now, now.tzinfo), now)
    herd = next(s for s in stories if "cattle drive" in s.title.lower())
    assert herd.image_url == "https://example.com/images/stockyards.jpg"


def test_nws_alert_parsing_filters_minor_and_keeps_severe(examples_dir, now, settings):
    payload = json.loads(_fill((examples_dir / "nws_alerts.json").read_text(), now, settings.tz))
    stories = nws.parse_alerts(payload, settings.sources["nws"], now)
    assert len(stories) == 1
    alert = stories[0]
    assert alert.is_urgent and alert.source_kind == "nws_alert"
    assert alert.image_url.endswith("KFWS_0.gif") and alert.image_policy == "source_image"
    assert alert.extra["event"] == "Severe Thunderstorm Warning"


def test_nws_forecast_parsing(now, settings):
    payload = {"properties": {"periods": [
        {"name": "Today", "temperature": 72, "temperatureUnit": "F", "shortForecast": "Sunny", "windSpeed": "10 mph", "windDirection": "S",
         "isDaytime": True, "probabilityOfPrecipitation": {"value": 20}, "detailedForecast": "Sunny, with a high near 72."},
        {"name": "Tonight", "temperature": 48, "shortForecast": "Clear", "isDaytime": False}]}}
    story = nws.parse_forecast(payload, now, settings.tz, settings.sources["nws"])
    assert story.id.startswith("forecast-2026-11-19")
    assert "high near 72" in story.summary and story.extra["low"] == 48


def test_ticketmaster_parsing_and_roundup(examples_dir, now, settings):
    payload = json.loads(_fill((examples_dir / "ticketmaster_events.json").read_text(), now, settings.tz))
    events = ticketmaster.parse_events(payload, settings.sources["ticketmaster"], now, settings.tz)
    assert len(events) == 4
    country = next(e for e in events if "Country" in e.title)
    assert country.image_url.endswith("country-16x9.jpg")       # widest 16:9 wins
    assert country.weight > 1.0                                  # Dickies Arena boost
    assert country.extra["venue"] == "Dickies Arena"
    rodeo = next(e for e in events if "Rodeo" in e.title)
    assert rodeo.category_hint == "sports"
    roundup = ticketmaster.roundup_story(events, now, settings.tz)
    assert roundup and roundup.source_kind == "event_roundup" and len(roundup.extra["events"]) == 4


def test_example_stories_loads_everything(settings, now):
    stories = example_stories(settings, now)
    kinds = {s.source_kind for s in stories}
    assert {"rss", "nws_alert", "event", "event_roundup"} <= kinds
    assert len(stories) >= 15


def test_article_parser_reads_og_tags_and_body_image():
    from ftworthtv.sources.article import parse_article
    html = """<html><head><meta property="og:title" content="Suspect Arrested in Robbery"/>
    <meta property="og:description" content="FWPD arrested a 24-year-old man."/>
    <meta property="article:published_time" content="2026-11-16T15:00:00-06:00"/></head>
    <body><main><img src="/logo.svg"><img src="/files/assets/police/booking-photo.jpg">
    <p>Fort Worth Police arrested a 24-year-old man on Monday in connection with a string of robberies on East Lancaster Avenue.</p>
    <p>Short.</p></main></body></html>"""
    info = parse_article(html, "https://police.fortworthtexas.gov/news-articles/x")
    assert info["title"] == "Suspect Arrested in Robbery"
    assert info["image"] == "https://police.fortworthtexas.gov/files/assets/police/booking-photo.jpg"
    assert info["summary"].startswith("Fort Worth Police arrested")
    assert info["published"].year == 2026


def test_article_parser_prefers_og_image():
    from ftworthtv.sources.article import parse_article
    html = '<meta name="twitter:image" content="https://x/y.jpg"><img src="/other.jpg">'
    assert parse_article(html, "https://x/")["image"] == "https://x/y.jpg"


def test_opencities_listing_parser(settings, now):
    from pathlib import Path
    from ftworthtv.sources.opencities import parse_listing
    html = Path(__file__).parent.joinpath("fixtures/opencities_fwpd_listing.html").read_text(encoding="utf-8")
    cfg = {"name": "Fort Worth Police Department", "category_hint": "crime", "official": True, "image_policy": "source_image"}
    stories = parse_listing(html, "https://police.fortworthtexas.gov/news-articles", cfg, now, settings.tz)
    assert len(stories) == 3
    s = stories[0]
    assert s.url.startswith("https://police.fortworthtexas.gov/news-articles/2026/")
    assert s.title and s.summary and s.published is not None and s.published.year == 2026
    assert s.official and s.image_policy == "source_image" and s.category_hint == "crime"
    assert s.extra["generic_image"] is True and s.image_url is None   # the "news release" graphic is not used as the photo


def test_arrest_log_parser_and_roundup(settings):
    from datetime import datetime, timezone
    from pathlib import Path
    from ftworthtv.sources.arrests import clean_charge, parse_entries, roundup_story
    html = Path(__file__).parent.joinpath("fixtures/fwpd_recent_arrests.html").read_text(encoding="utf-8")
    entries = parse_entries(html)
    assert len(entries) == 3
    assert entries[0]["name"] == "DOE, JOHN" and entries[0]["age"] == 40 and entries[0]["booked"].year == 2026
    assert entries[1]["degree"] == "F2" and len(entries[1]["charges"]) == 2
    assert clean_charge(entries[1]["charges"][0]).startswith("Aggravated Assault")
    now = datetime(2026, 11, 17, 18, 0, tzinfo=timezone.utc)
    story = roundup_story(entries, now, settings.tz, {"window_hours": 48, "min_degree": "MA", "min_entries": 1})
    assert story and story.source_kind == "arrest_log" and story.extra["entries"][0]["degree"] in ("F2", "F3")
    assert "•" in story.summary


def test_wanted_parsers_skip_juveniles_and_keep_local(settings, now):
    from pathlib import Path
    from ftworthtv.sources.wanted import parse_arlington, parse_dps, parse_fwpd, person_story
    fx = Path(__file__).parent / "fixtures"
    fw = parse_fwpd(fx.joinpath("fwpd_most_wanted.html").read_text(encoding="utf-8"), "https://police.fortworthtexas.gov/Crime-Public-Info/most-wanted", now)
    assert [p["name"] for p in fw] == ["Sample Adult", "Sample Minor"]
    assert fw[0]["charge"] == "Aggravated Robbery" and fw[0]["reward"] == "$2,000" and fw[0]["age"] == 36
    assert fw[0]["image"] == "https://police.fortworthtexas.gov/files/assets/police/v/1/most-wanted/images/2026/sample-adult.png"
    agency = {"name": "Fort Worth Police Department", "city": "Fort Worth"}
    assert person_story(fw[0], agency, "https://x", now, "Fort Worth").source_kind == "wanted"
    assert person_story(fw[1], agency, "https://x", now, "Fort Worth") is None      # 16-year-old: never posted
    ar = parse_arlington(fx.joinpath("arlington_wanted.html").read_text(encoding="utf-8"), "https://www.arlingtontx.gov/x", now)
    assert len(ar) == 2 and ar[0]["name"] == "Sample ONE" and ar[1]["charge"] == "Burglary" and ar[0]["image"].startswith("https://www.arlingtontx.gov/files/")
    dps = parse_dps(fx.joinpath("dps_fugitives.html").read_text(encoding="utf-8"), "https://www.dps.texas.gov/texas10mostwanted/mostwanted/fugitives", now)
    assert len(dps) == 1 and dps[0]["name"] == "Sample Local" and dps[0]["image"].startswith("data:image/jpeg") and dps[0]["reward"] == "$7,500"


def test_wanted_story_renders_as_contained_mugshot_card(settings, now, tmp_path):
    from pathlib import Path
    from PIL import Image
    from ftworthtv.images import plan_image
    from ftworthtv.models import PostDraft
    from ftworthtv.sources.wanted import parse_dps, person_story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    fx = Path(__file__).parent / "fixtures"
    person = parse_dps(fx.joinpath("dps_fugitives.html").read_text(encoding="utf-8"), "https://www.dps.texas.gov/x", now)[0]
    story = person_story(person, {"name": "Texas DPS"}, "https://www.dps.texas.gov/x", now, "Fort Worth")
    story.category = "crime"
    copy, writer = write_copy(story, settings, now)
    assert copy.caption.startswith("Texas DPS is looking for Sample Local, wanted for") and copy.hashtags == []
    assert "Call " in copy.caption and "#" not in copy.caption and "Follow us" not in copy.caption
    settings.offline = False  # the data: URI needs no network
    draft = PostDraft(story=story, copy=copy, writer=writer)
    asset = plan_image(draft, settings, State(tmp_path / "s0.json"), tmp_path / "w0")
    assert asset.provider == "source" and asset.license == "official" and asset.path.name == "post.jpg"   # default: our post card
    settings.brand["card"]["style"] = "plain"
    asset = plan_image(draft, settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset.provider == "source" and asset.license == "official"
    with Image.open(asset.path) as im:   # plain style: the booking photo as-is (upscaled), never cropped
        assert im.height > im.width and min(im.size) >= 720
    settings.brand["card"]["style"] = "headline"
    asset = plan_image(draft, settings, State(tmp_path / "s2.json"), tmp_path / "w2")
    with Image.open(asset.path) as im:
        assert im.size == (1080, 1350)


def test_culture_calendar_windows_and_captions(settings):
    from datetime import date, datetime, timezone
    from ftworthtv.sources.calendar import active_moments, load_moments, moment_story
    moments = load_moments(settings)
    assert len(moments) >= 15
    act = active_moments(moments, date(2026, 11, 21))
    slugs = {m["slug"] for m, _, _ in act}
    assert "parade-of-lights" in slugs and "stock-show" not in slugs
    jan = active_moments(moments, date(2027, 1, 20))
    assert {"stock-show", "freeze", "mlk-parade"} <= {m["slug"] for m, _, _ in jan}
    m, start, idx = next(x for x in act if x[0]["slug"] == "parade-of-lights")
    story = moment_story(m, start, idx, datetime(2026, 11, 21, 18, tzinfo=timezone.utc), "Fort Worth")
    assert story.source_kind == "culture" and story.id == "culture-parade-of-lights-2026-0" and "Parade of Lights" in story.title
    # weekly repeats inside a long window get distinct ids
    s2 = active_moments(moments, date(2026, 12, 9))
    xmas = next(x for x in s2 if x[0]["slug"] == "stockyards-christmas")
    assert xmas[2] == 1


def test_daily_category_caps(settings, now, tmp_path):
    from ftworthtv.examples import example_stories
    from ftworthtv.pipeline import run
    settings.brand["content_mix"]["caps_per_day"] = {"events": 0, "sports": 0, "food": 0, "culture": 0, "business": 0, "community": 0, "traffic": 1, "weather": 1}
    settings.max_posts = 5
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    cats = [d.copy.category for d in report.drafts]
    assert cats.count("events") == 0 and cats.count("traffic") <= 1
    assert any("daily cap" in r for _, r in report.skipped)


def test_article_page_photo_credit_is_read():
    from ftworthtv.sources.article import parse_article
    html = """<html><head><meta property="og:title" content="Northwest ISD approves boundaries"><meta property="og:image" content="https://fortworthreport.org/wp-content/uploads/2026/11/nisd.jpg"></head>
    <body><article><figure><img src="/wp-content/uploads/2026/11/nisd.jpg"><figcaption>Parents fill the Northwest ISD boardroom on Monday. (Photo by Matthew Sgroi | Fort Worth Report)</figcaption></figure>
    <p>Northwest ISD trustees voted 6-0 to approve revised high school attendance boundaries for next school year, keeping hundreds of students in place.</p></article></body></html>"""
    info = parse_article(html, "https://fortworthreport.org/2026/11/18/x/")
    assert info["image"] == "https://fortworthreport.org/wp-content/uploads/2026/11/nisd.jpg"
    assert info["credit"] == "Matthew Sgroi"
    html2 = html.replace("(Photo by Matthew Sgroi | Fort Worth Report)", "(Courtesy of Northwest ISD)")
    assert parse_article(html2, "https://x/")["credit"] == "Northwest ISD"


def test_feed_config_sets_photo_policy_and_licence():
    from ftworthtv.sources.rss import parse_feed
    from datetime import datetime, timezone
    xml = """<rss><channel><title>Fort Worth Report</title><item><title>Keller ISD weighs a bond</title><link>https://fortworthreport.org/2026/11/20/keller-isd-bond/</link>
    <description>Trustees will vote next month on a $300 million bond package.</description></item></channel></rss>"""
    s = parse_feed({"name": "Fort Worth Report", "image_policy": "source_image", "image_license": "cc-by-nc-nd", "fetch_article": True}, xml, datetime(2026, 11, 20, tzinfo=timezone.utc))[0]
    assert s.image_policy == "source_image" and s.image_license == "cc-by-nc-nd"


def test_a_photographer_named_twice_by_the_page_is_credited_once():
    from ftworthtv.sources.article import photo_credit
    html = '<figure><img src="x.jpg"><figcaption><span>Credit:</span> Bob Daemmrich Bob Daemmrich for The Texas Tribune</figcaption></figure>'
    assert photo_credit(html, {}) == "Bob Daemmrich for The Texas Tribune"
    assert photo_credit('<figcaption>Photo by Jane Doe / Fort Worth Report</figcaption>', {}) == "Jane Doe"


def test_render_838_every_name_in_a_parenthesized_credit_list_is_the_credit():
    """Dec 13, render 838: the Report's "'We gotta come take care of Momma': Fort Worth Catholics honor Our Lady of Guadalupe"
    led with a clip credited "(Elvis Martinez-Cartagena, Marissa Greene | Fort Worth Report)"; the post credited Marissa Greene
    alone. Every name in a parenthesized credit list is the credit."""
    from ftworthtv.sources.article import parse_article, photo_credit
    cap = ("Holy Name of Jesus Catholic Church during the Feast of Our Lady of Guadalupe on Dec. 11, 2026, in Fort Worth. "
           "(Elvis Martinez-Cartagena, Marissa Greene | Fort Worth Report)")
    html = (f'<html><head><meta property="og:image" content="https://fortworthreport.org/wp-content/uploads/2026/12/clip.gif"></head>'
            f'<body><article><figure><img src="/wp-content/uploads/2026/12/clip.gif"><figcaption>{cap}</figcaption></figure>'
            f'<p>Hundreds of Fort Worth Catholics filled Holy Name of Jesus on Friday for the Feast of Our Lady of Guadalupe.</p>'
            f'</article></body></html>')
    info = parse_article(html, "https://fortworthreport.org/2026/12/13/we-gotta-come-take-care-of-momma/")
    assert info["credit"] == "Elvis Martinez-Cartagena, Marissa Greene | Fort Worth Report"

    def credit(text):
        return photo_credit(f"<figure><figcaption>{text}</figcaption></figure>", {})
    assert credit("A crowd gathers. (Jane Doe and John Smith for The Texas Tribune)") == "Jane Doe and John Smith for The Texas Tribune"
    assert credit("A crowd gathers. (Jane Doe, John Smith, and Ann Lee | Fort Worth Report)") == "Jane Doe, John Smith, and Ann Lee | Fort Worth Report"
    assert credit("A crowd gathers. (Jane Doe & John Smith / KERA News)") == "Jane Doe & John Smith / KERA News"
    # one photographer keeps the whole name, and a byline outside parentheses keeps the two-word rule
    assert credit("A crowd gathers. (Mary Abby Goss | Fort Worth Report)") == "Mary Abby Goss | Fort Worth Report"
    assert credit("A crowd gathers. (Cristian ArguetaSoto | Fort Worth Report)") == "Cristian ArguetaSoto | Fort Worth Report"
    assert credit("Students walk in Lago Vista Sergio Flores for The Texas Tribune") == "Sergio Flores for The Texas Tribune"
    assert credit("Gov. Greg Abbott speaks in Austin. Michael Cavazos for The Texas Tribune") == "Michael Cavazos for The Texas Tribune"
    assert credit("Fans cheer. (Courtesy of Northwest ISD)") == "Northwest ISD"


def test_a_bot_challenge_or_an_empty_body_is_a_failure_not_a_quiet_feed():
    from ftworthtv.sources.rss import feed_problem
    waf = b'<!DOCTYPE html><html><head><script>window.awsWafCookieDomainList = [];</script></head></html>'
    assert feed_problem(202, waf) == "blocked by a bot challenge (HTTP 202)"
    assert feed_problem(200, b"<html><title>Just a moment...</title></html>").startswith("blocked by a bot challenge")
    assert feed_problem(200, b"") == "empty body (HTTP 200)"
    assert feed_problem(200, b'<?xml version="1.0"?><rss><channel><title>x</title></channel></rss>') is None


def _serve_429_then(monkeypatch, answers):
    """A local server that answers each GET with the next (status, headers) in `answers` (the last one repeats)."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, headers = answers[min(len(hits), len(answers) - 1)]
            hits.append(self.path)
            body = b"{}"
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, hits


def test_render_970_a_long_retry_after_fails_the_request_instead_of_sleeping(monkeypatch):
    """Dec 17, render 970: Openverse's anonymous search quota answered 429 with "Retry-After: 57636" (16 hours), urllib3 slept
    that long inside one photo search and the job hit its 15-minute limit with nothing pushed. A wait longer than
    http.RETRY_AFTER_MAX_S fails the request at once, in both sessions, without asking again."""
    import time
    import pytest
    import requests
    from ftworthtv import http
    slept = []
    monkeypatch.setattr("urllib3.util.retry.time.sleep", lambda s: slept.append(s))
    server, hits = _serve_429_then(monkeypatch, [(429, {"Retry-After": "57636"})])
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/images/"
        for quick in (True, False):
            hits.clear()
            started = time.monotonic()
            with pytest.raises(requests.exceptions.RetryError, match="asks to retry after"):   # urllib3 itself caps it at 6 hours
                http.get_json(url, params={"q": "Red Bird"}, timeout=(3, 3), quick=quick)
            assert time.monotonic() - started < 5 and len(hits) == 1
        assert not [s for s in slept if s > http.RETRY_AFTER_MAX_S]
    finally:
        server.shutdown()


def test_a_short_retry_after_is_still_waited_out(monkeypatch):
    from ftworthtv import http
    slept = []
    monkeypatch.setattr("urllib3.util.retry.time.sleep", lambda s: slept.append(s))
    server, hits = _serve_429_then(monkeypatch, [(429, {"Retry-After": "1"}), (200, {})])
    try:
        assert http.get_json(f"http://127.0.0.1:{server.server_address[1]}/feed", timeout=(3, 3), quick=True) == {}
        assert len(hits) == 2 and slept == [1.0]
    finally:
        server.shutdown()


def test_feeds_use_the_quick_session_so_a_tarpit_costs_one_timeout():
    from ftworthtv import http
    retry = http.quick_session().get_adapter("https://example.com/feed").max_retries
    assert retry.read == 0 and retry.total == 1
    assert http.session().get_adapter("https://example.com/feed").max_retries.total == 3     # pages and photos keep their retries


def test_a_teaser_story_is_recategorized_after_its_lead_is_read(settings, now, monkeypatch):
    """Nov 24, render 205: NBC 5's "Affidavit: Dallas mother ambushed on her birthday by brother-in-law, nephew" was "other" on
    its teaser; the article lead made it crime, and the day's crime posts were used up, but it went out as "other"."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    import ftworthtv.sources.article as article
    story = Story(id="aff1", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/x/1/", published=now - timedelta(hours=1),
                  title="Affidavit: Fort Worth mother ambushed on her birthday by brother-in-law, nephew",
                  summary="What first raised fears of road rage was an alleged family ambush.")
    def lead(s, min_len=160):
        s.summary = ("Police say a Fort Worth mother of four was shot and killed while driving home from work on her birthday. "
                     "Police arrested a suspect on a murder charge on Sunday.")
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    settings.offline = False
    settings.brand["content_mix"]["caps_per_day"] = {"crime": 0}
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "aff1" and r == "daily cap for crime reached" for s, r in report.skipped)


def test_one_weather_story_a_morning(settings, now, monkeypatch):
    """Nov 25, render 227: CBS Texas's YouTube "Freezing temps hit parts of North Texas" an hour after CBS News Texas's freeze warning."""
    from datetime import timedelta
    from ftworthtv.pipeline import _recent_weather_story
    from ftworthtv.state import State
    state = State(settings.state_path)
    state.data.setdefault("posted", {})["w1"] = {"category": "weather", "kind": "rss", "at": (now - timedelta(hours=1)).isoformat()}
    assert _recent_weather_story(state, now)
    assert not _recent_weather_story(state, now + timedelta(hours=7))
    state.data["posted"]["w1"]["kind"] = "nws_forecast"
    assert not _recent_weather_story(state, now)


def test_a_numbered_seats_race_is_the_same_news_until_a_decision():
    """Nov 25: the Fort Worth Report's "Texas Supreme Court mulls candidate's eligibility in House 93 race" was drafted the
    morning after FOX 4's "Texas House District 93 winner remains unknown amid eligibility dispute" went out."""
    from ftworthtv.filters import same_seat_news
    posted = "Texas House District 93 winner remains unknown amid eligibility dispute"
    assert same_seat_news("Texas Supreme Court mulls candidate’s eligibility in House 93 race", "", posted)
    assert not same_seat_news("Texas Supreme Court rules Lomick ineligible in House 93 race", "", posted)       # a decision is news
    assert not same_seat_news("Lomick sworn in as House District 93 representative", "", posted)
    assert not same_seat_news("Texas Senate District 9 race heads to runoff", "", posted)                     # another seat


def test_a_campaigns_headshots_on_a_newsroom_page_are_not_the_newsrooms():
    """Nov 25: the Fort Worth Report's House 93 story carried the candidates' headshots credited "Ericka Lomick and Alan
    Blaylock campaigns"; the Report's licence covers its own photographers' work."""
    from ftworthtv.images import _THIRD_PARTY_RE
    assert _THIRD_PARTY_RE.search("Ericka Lomick and Alan Blaylock campaigns")
    assert _THIRD_PARTY_RE.search("Photo provided by the family")
    assert _THIRD_PARTY_RE.search("Photo via Wikimedia")                          # the old patterns still hold
    assert not _THIRD_PARTY_RE.search("Maria Crane | Fort Worth Report")
    assert not _THIRD_PARTY_RE.search("Leila Saidane for The Texas Tribune")


def test_one_person_spelled_two_ways_holds_the_caption():
    """Nov 24: FOX 4's House District 93 caption went out with "Erick Lomick" and "Erika Lomick" (her name is Ericka)."""
    from ftworthtv.checks import name_spellings
    bad = ("Three weeks after the election, it's still not clear who will represent Tarrant County's Texas House District 93. "
           "Democrat Erika Lomick narrowly beat Republican Alan Blaylock. Erick Lomick suspended her campaign in September.")
    assert name_spellings(bad) == ["one person spelled two ways: Erick Lomick / Erika Lomick"]
    assert name_spellings("Ericka Lomick beat Alan Blaylock in Fort Worth; Fort Worth police said nothing.") == []
    assert name_spellings("John Smith and Jane Smith, his wife, spoke to the Fort Worth City Council.") == []


def test_another_dfw_citys_crime_from_days_ago_is_not_ours():
    """Nov 25 (a Wednesday): WFAA's "North Texas man dead following shooting Sunday, Garland police say"."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import another_citys_old_crime
    wed = datetime(2026, 11, 25, 8, 30, tzinfo=ZoneInfo("America/Chicago"))
    assert another_citys_old_crime("North Texas man dead following shooting Sunday, Garland police say", wed) == "Sunday"
    assert another_citys_old_crime("Man killed in Dallas shooting Tuesday night, police say", wed) == ""      # yesterday
    assert another_citys_old_crime("Fort Worth man killed in shooting Sunday", wed) == ""                     # ours stays


def test_the_citys_stock_notice_graphic_is_not_a_photo():
    """Nov 25: "City seeks input on 2025-26 federal housing funds" came with city-news-request-for-public-comment.jpg."""
    from datetime import datetime, timezone
    from ftworthtv.sources.opencities import parse_listing
    html = ('<article><a href="/news/2026/11/caper"><h2 class="list-item-title">City seeks input on 2025-26 federal housing funds</h2>'
            '<img src="/files/assets/public/v/1/news/images/city-news-request-for-public-comment.jpg?w=300">'
            '<p class="published-on small-text">Published on November 25, 2026</p><p>The City is inviting residents to comment.</p></a></article>')
    story = parse_listing(html, "https://www.fortworthtexas.gov/news", {"name": "City of Fort Worth"}, datetime.now(timezone.utc))[0]
    assert story.image_url is None and story.extra["generic_image"]


def test_an_explainer_about_a_posted_subject_is_the_same_story():
    """Nov 25: WFAA's "What is Weatherford Aerospace?" an hour after the shelter-in-place post about the fire there."""
    from ftworthtv.filters import explainer_of_posted
    posted = "Residents told to shelter in place as crews respond to a fire at Weatherford Aerospace"
    assert explainer_of_posted("What is Weatherford Aerospace?", "", posted)
    assert explainer_of_posted("What we know about the Weatherford Aerospace fire", "", posted)
    assert not explainer_of_posted("Weatherford Aerospace fire under control, officials say", "", posted)   # an update is news
    assert not explainer_of_posted("What is the Fort Worth Stock Show?", "", posted)


def test_one_incident_at_one_place_is_one_story_until_something_new():
    """Nov 25: WFAA's YouTube "A fire was reported at Weatherford Aerospace ..." two hours after the shelter-in-place post."""
    from ftworthtv.filters import same_incident
    posted = "Residents told to shelter in place as crews respond to a fire at Weatherford Aerospace"
    assert same_incident("A fire was reported at Weatherford Aerospace on West 3rd Street in Weatherford, officials said.", "", posted)
    assert not same_incident("Weatherford Aerospace to rebuild after fire, CEO says", "", posted)          # a follow-up is news
    assert not same_incident("Shelter-in-place lifted after Weatherford Aerospace fire", "", posted)
    assert not same_incident("Fire at Fort Worth apartment complex displaces families", "", "Fire at Arlington apartment complex injures two")


def test_a_pundits_prediction_is_not_news():
    """Nov 25, CBS Sports: "Cowboys vs. Eagles Thanksgiving prediction: ..." and "One bold prediction for each NFL Thanksgiving game"."""
    from ftworthtv.filters import betting_promo
    assert betting_promo("Cowboys vs. Eagles Thanksgiving prediction: Dallas looks for first win streak of 2026 vs. ex-QB")
    assert betting_promo("One bold prediction for each NFL Thanksgiving game, including Cowboys' Dak Prescott to feast on Eagles")
    assert not betting_promo("Cowboys beat Eagles 27-20 on Thanksgiving")


def test_a_weekly_listings_page_is_a_column():
    """Nov 25: Fort Worth Weekly's "Film Shorts // November 25 – December 1, 2026" drew the Stockyards' cattle pens."""
    from ftworthtv.filters import roundup_column
    assert roundup_column("Film Shorts // November 25 – December 1, 2026")
    assert roundup_column("Night & Day // Nov 26 – Dec 2, 2026")
    assert not roundup_column("Fort Worth film festival returns in March")


def test_another_team_with_our_teams_nickname_is_not_ours():
    """Nov 25: CBS Sports' "Oklahoma State rewards Eric Morris with contract extension after Cowboys' dramatic turnaround"
    counted as local news and drew a Dallas Cowboys photo."""
    from ftworthtv.filters import other_teams_nickname
    from ftworthtv.images.subject import plan_subject, provider_queries
    t = "Oklahoma State rewards Eric Morris with contract extension after Cowboys' dramatic turnaround"
    assert other_teams_nickname(f"{t}. Morris has led the Cowboys to a 7-4 record in Stillwater.") == "oklahoma state"
    assert other_teams_nickname("Rangers beat Islanders at Madison Square Garden") == "madison square garden"
    assert other_teams_nickname("Cowboys beat Eagles 27-20 on Thanksgiving at AT&T Stadium") == ""
    assert other_teams_nickname("Dallas Cowboys face former Oklahoma State star in Week 13") == ""
    pairs = provider_queries(plan_subject(t, "", "sports"), t, "sports")
    assert not any("dallas cowboys" in lab for _, lab in pairs)


def test_render_1450_our_team_named_in_full_is_ours_whoever_it_plays_next(settings, tmp_path):
    """Dec 29, render 1450: NBC 5's "Wyatt Johnston scores twice as Dallas Stars fall to Ottawa Senators" (the AP recap)
    ended "Up next Stars: Host New York Rangers on Thursday night" and was dropped as the New York Rangers' story."""
    from datetime import datetime, timezone
    from ftworthtv.filters import filter_stories, infer_category, other_teams_nickname
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Wyatt Johnston scores twice as Dallas Stars fall to Ottawa Senators"
    summary = ("Shane Pinto and Claude Giroux each had a goal and an assist and the Ottawa Senators beat the Dallas Stars 5-2 on "
               "Tuesday night. Wyatt Johnston scored twice for the Stars (22-13-3). Jake Oettinger turned aside 20 shots. Up next "
               "Stars: Host New York Rangers on Thursday night. Senators: Host Pittsburgh on Thursday.")
    url = ("https://www.nbcdfw.com/news/sports/dallas-mavericks/wyatt-johnston-scores-twice-as-dallas-stars-fall-to-ottawa-"
           "senators/4122910/")
    assert other_teams_nickname(f"{title} {summary}", "NBC 5 DFW", url) == ""
    assert other_teams_nickname("TCU beats the Oklahoma State Cowboys 31-24 in Stillwater") == ""     # TCU's game
    assert other_teams_nickname("Rangers beat Islanders at Madison Square Garden") == "madison square garden"
    assert other_teams_nickname("Stars great's son signs with the New York Rangers") == "new york rangers"   # no team in full
    stars = Story(id="5a0c7e1b2d3f4a69", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary, url=url,
                  published=datetime(2026, 12, 30, 3, 21, 9, tzinfo=timezone.utc))
    assert infer_category(stars) == "sports"
    kept, dropped = filter_stories([stars], settings, State(tmp_path / "state.json"),
                                   datetime(2026, 12, 30, 4, 13, tzinfo=timezone.utc))
    assert [k.id for k in kept] == [stars.id] and not dropped, dropped
    assert kept[0].extra.get("scope") == "dfw"


def test_render_1530_a_game_against_ours_told_in_the_headline_is_ours(settings, tmp_path):
    """Jan 1, render 1530: WFAA Sports' "Tye Kartye and Alexis Lafreniere each score twice as Rangers rally past Stars 5-4" was
    dropped as the New York Rangers' story: its feed lead stops before it names the Dallas Stars in full."""
    from datetime import datetime, timezone
    from ftworthtv.filters import _game_against_ours, filter_stories, other_teams_nickname
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Tye Kartye and Alexis Lafreniere each score twice as Rangers rally past Stars 5-4"
    summary = ("Tye Kartye and Alexis Lafreniere each scored his second goal of the game in the first 3 1/2 minutes of the third "
               "period as the New York Rangers rallied for a 5-4...")
    url = ("https://www.wfaa.com/article/sports/nhl/stars/tye-kartye-and-alexis-lafreniere-each-score-twice-as-rangers-rally-"
           "past-stars-5-4/616-1de684a6-6ecc-4e0b-8a6b-17644cdbd81f")
    text = f"{title} {summary}".lower()
    assert other_teams_nickname(text, "WFAA Sports", url) == "new york rangers"          # no headline: as before
    assert other_teams_nickname(text, "WFAA Sports", url, title) == ""
    assert _game_against_ours("Stars fall 4-1 to the New York Rangers at Madison Square Garden", "rangers")
    assert _game_against_ours("New York Rangers hand Stars third straight loss", "rangers")
    assert _game_against_ours("Oklahoma State Cowboys edge Texas Tech in Stillwater", "cowboys")
    # no game, the word not the team, the city, Detroit's Red Wings, or our own nickname
    assert not _game_against_ours("Stars great's son signs with the New York Rangers", "rangers")
    assert other_teams_nickname("Stars great's son signs with the New York Rangers", "", "",
                                "Stars great's son signs with the New York Rangers") == "new york rangers"
    assert not _game_against_ours("Panarin stars as the New York Rangers beat the Devils 4-2", "rangers")
    assert not _game_against_ours("Former Dallas defenseman scores twice as New York Rangers beat Islanders 3-2", "rangers")
    assert not _game_against_ours("New York Rangers beat the Red Wings 4-1 at Madison Square Garden", "rangers")
    assert not _game_against_ours("Rangers beat Islanders 3-2 at Madison Square Garden", "rangers")
    assert not _game_against_ours("Omaha Mavericks beat the Mavs' G League affiliate 101-99", "mavericks")
    wfaa = Story(id="1de684a66ecc4e0b", source="WFAA Sports", source_kind="rss", title=title, summary=summary, url=url,
                 category_hint="sports", published=datetime(2027, 1, 1, 12, 12, 28, tzinfo=timezone.utc))
    kept, dropped = filter_stories([wfaa], settings, State(tmp_path / "state.json"),
                                   datetime(2027, 1, 1, 12, 40, tzinfo=timezone.utc))
    assert not any("nickname" in reason for _, reason in dropped), dropped
    assert [k.id for k in kept] == [wfaa.id], dropped
    assert kept[0].extra.get("scope") == "dfw"


def test_a_recipe_feature_and_a_menu_reveal_are_not_text_card_news(settings, now):
    """Nov 25: Fort Worth Weekly's "Ate Days of Thanksgiving Leftovers" (a salsa brand's recipes) and NBC 5's "Annual Dallas
    Cowboys Thanksgiving Day game menu revealed" (a concessionaire's menu, drafted as a sports text card)."""
    from ftworthtv.filters import _RECIPE_RE, infer_category
    from ftworthtv.models import Story
    assert _RECIPE_RE.search("Ate Days of Thanksgiving Leftovers")
    menu = Story(id="m", source="NBC 5 DFW", source_kind="rss", title="Annual Dallas Cowboys Thanksgiving Day game menu revealed",
                 summary="Fans will once again be able to enjoy all their favorite Thanksgiving holiday menu classics.", url="u",
                 category_hint="sports")
    assert infer_category(menu) == "food"


def test_a_beat_is_searched_on_commons_only(monkeypatch, settings):
    """Nov 25: Openverse's Flickr result for "Sundance Square Fort Worth" was Bass Hall on a rainy day, for a tree lighting."""
    import inspect
    from ftworthtv import images
    src = inspect.getsource(images.plan_image)
    assert 'queries, labels = [f"commons:{copy.image_query}"]' in src


def test_a_bar_guide_a_training_grant_and_a_june_street_in_november():
    """Nov 25: CultureMap's "Get holly jolly at these 2026 holiday pop-up bars around Fort Worth" (a guide's list, with a June
    2016 Main Street photo) and KVUE's "Texas State's ALERRT Center receives $10M to expand active shooter response training"
    (filed as breaking news, drafted as a text card)."""
    from ftworthtv.filters import infer_category, roundup_column
    from ftworthtv.images.library import in_season
    from ftworthtv.models import Story
    assert roundup_column("Get holly jolly at these 2026 holiday pop-up bars around Fort Worth")
    assert not roundup_column("Fort Worth bar owner charged after fight")
    grant = Story(id="a", source="KVUE Austin", source_kind="rss", title="Texas State's ALERRT Center receives $10M to expand active "
                  "shooter response training", summary="The money will fund the Preparing for Active Shooter Situations program.", url="u")
    assert infer_category(grant) != "breaking"
    real = Story(id="b", source="WFAA", source_kind="rss", title="Active shooter reported at Fort Worth mall, police say",
                 summary="Police responded to reports of an active shooter.", url="u")
    assert infer_category(real) in ("breaking", "crime")
    assert not in_season({"title": "File:Fort Worth June 2016 09 (Main Street).jpg"}, 11)
    assert in_season({"title": "File:Fort Worth skyline.jpg"}, 11)


def test_a_postponed_parade_is_not_canceled_and_is_searched_as_the_parade():
    """Nov 25: Billboard's "Hold Your Turkeys! Macy's 100th Thanksgiving Day Parade Has Been Postponed" came with the dek "...
    has officially been canceled", which the caption kept, and searched "Macy" (the Herald Square store)."""
    from ftworthtv.checks import status_clash
    from ftworthtv.images.subject import plan_subject
    t = "Hold Your Turkeys! Macy’s 100th Thanksgiving Day Parade Has Been Postponed: Here’s the New Date"
    assert status_clash(t, "The Macy's 100th Thanksgiving Day Parade 2026 has officially been canceled.")
    assert not status_clash("Parade canceled due to storms", "The parade was canceled.")
    names = plan_subject(t, "Macy’s 100th Thanksgiving Day parade will be postponed to Saturday.", "events").search_names
    assert "Macy" not in names and any(n.startswith("Macy") and "Thanksgiving" in n for n in names)


def test_a_weeklys_review_and_listing_sections_are_skipped():
    """Nov 25: Fort Worth Weekly's film review ("Hexed: 'Cause It's Witchcraft", Film Reviews) was drafted with the Stockyards'
    Cantina Cadillac, the culture beat's default search."""
    import inspect
    from datetime import datetime, timezone
    from ftworthtv import images
    from ftworthtv.sources.rss import parse_feed
    feed = ("<rss><channel><title>FW Weekly</title>"
            "<item><title>Hexed: 'Cause It's Witchcraft</title><link>https://x/hexed</link><category><![CDATA[Film Reviews]]></category>"
            "<description>A review of the Disney film.</description></item>"
            "<item><title>City council approves budget</title><link>https://x/budget</link><category><![CDATA[News]]></category>"
            "<description>The Fort Worth City Council approved the budget Tuesday.</description></item></channel></rss>")
    got = parse_feed({"name": "Fort Worth Weekly", "skip_sections": ["Film Reviews"]}, feed, datetime.now(timezone.utc))
    assert [s.title for s in got] == ["City council approves budget"]
    assert "DEFAULT_IMAGE_QUERIES.get(copy.category)" in inspect.getsource(images.plan_image)


def test_a_leagues_uniform_roundup_is_a_column():
    """Nov 25: ESPN's "Rams and Cowboys top Week 12 uniforms" ("what each NFL team is wearing in Week 12")."""
    from ftworthtv.filters import roundup_column
    assert roundup_column("Rams and Cowboys top Week 12 uniforms")
    assert not roundup_column("Cowboys unveil throwback uniforms for Thanksgiving game")


def test_the_page_image_passes_the_same_stock_graphic_check_as_the_listing(monkeypatch):
    """Nov 25, render 252: the listing rejected city-news-work-session-room_1.jpg as a stock graphic and enrich() put it straight
    back as the page's og:image. The page's image now passes the same check; the City's photo of the room a noticed meeting is
    held in is that meeting's place, and a real photo under /sites/default/files/ is no stock graphic."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.sources import article
    from ftworthtv.sources.opencities import generic_image, parse_listing

    room = "https://www.fortworthtexas.gov/files/assets/public/v/1/news/images/city-news-work-session-room_1.jpg?w=1200"
    notice = "https://www.fortworthtexas.gov/files/assets/public/v/1/news/images/city-news-request-for-public-comment.jpg?w=1200"
    assert not generic_image(room, "Work session, special called meeting scheduled Dec. 1")
    assert generic_image(room, "City seeks input on 2025-26 federal housing funds")      # the room is not that story's picture
    assert generic_image(notice, "City seeks input on 2025-26 federal housing funds")
    assert not generic_image("https://example.org/sites/default/files/2026-11/parade.jpg", "Parade of Lights")

    html = ('<article><a href="/news/2026/11/ws"><h2 class="list-item-title">Work session, special called meeting scheduled Dec. 1</h2>'
            '<img src="/files/assets/public/v/1/news/images/city-news-work-session-room_1.jpg?dimension=smallthumbnail&w=300">'
            '<p class="published-on small-text">Published on November 25, 2026</p><p>Both meetings will be held at City Hall.</p></a></article>')
    story = parse_listing(html, "https://www.fortworthtexas.gov/news", {"name": "City of Fort Worth"}, datetime.now(timezone.utc))[0]
    assert story.image_url and not story.extra["generic_image"]

    caper = Story(id="c", source="City of Fort Worth", source_kind="rss", title="City seeks input on 2025-26 federal housing funds",
                  summary="The City is inviting residents to comment on the plan before it goes to the council in December.", url="u")
    monkeypatch.setattr(article, "fetch_article", lambda url: {"image": notice, "summary": "", "description": "", "credit": ""})
    article.enrich(caper)
    assert caper.image_url is None


def test_a_ranking_listicle_is_a_column():
    """Nov 25, render 257: CBS Sports' "NFL on Thanksgiving halftime shows: Ranking the 10 most memorable performances"."""
    from ftworthtv.filters import roundup_column
    assert roundup_column("NFL on Thanksgiving halftime shows: Ranking the 10 most memorable performances")
    assert roundup_column("Ranking every Cowboys Thanksgiving uniform")
    assert roundup_column("The 25 greatest Horned Frogs of all time")
    assert not roundup_column("TCU ranked No. 12 in the latest College Football Playoff rankings")
    assert not roundup_column("Fort Worth ranks among the best cities for first-time homebuyers")
    assert not roundup_column("Ranking member Veasey tours Fort Worth flood project")


def _beat_fallbacks(settings, tmp_path, monkeypatch, title, summary, scope):
    from ftworthtv import images
    from ftworthtv.models import PostCopy, PostDraft, Story
    from ftworthtv.state import State
    calls = []

    def fake_find_photo(queries, *args, **kwargs):
        calls.append(kwargs.get("fallback"))
        return None
    monkeypatch.setattr(images, "find_photo", fake_find_photo)
    monkeypatch.setattr("ftworthtv.images.library.pick", lambda *a, **k: None)     # nothing in the library: the search runs
    settings.offline = False
    story = Story(id="h", source="CBS Sports", source_kind="rss", title=title, summary=summary, url="https://x/h",
                  category="sports", extra={"scope": scope})
    copy = PostCopy(category="sports", headline=title, caption=summary, image_query="category:AT&T Stadium")
    images.plan_image(PostDraft(story=story, copy=copy, writer="template"), settings, State(tmp_path / "s.json"), tmp_path / "w")
    return calls


def test_the_city_skyline_stands_in_only_for_a_story_about_the_city(settings, tmp_path, monkeypatch):
    """Nov 25, render 257: the halftime-shows list found no AT&T Stadium file and fell back to a 2007 downtown Fort Worth
    skyline, for a national story that never names Fort Worth."""
    national = _beat_fallbacks(settings, tmp_path, monkeypatch, "NFL on Thanksgiving halftime shows through the years",
                               "Thanksgiving has featured big performances from top artists since 1997. Miranda Lambert performs in Texas.",
                               "national")
    assert national and not any(national)
    local = _beat_fallbacks(settings, tmp_path, monkeypatch, "Fort Worth budget hearing set for Tuesday",
                            "The Fort Worth City Council will hear residents on the budget Tuesday.", "local")
    assert local and all(local)


def test_a_wanted_name_in_capitals_is_printed_in_proper_case_and_keeps_its_id():
    """Nov 26, render 259: Arlington's "Ezequiel MONTEMAYOR" was drafted as "Arlington police searching for Ezequiel
    MONTEMAYOR, wanted for theft" (and Nov 23-25 bulletins went out the same way). The card and caption print the name in
    proper case; the story id stays on the agency's spelling so a bulletin already posted is never posted again."""
    from datetime import datetime, timezone
    from ftworthtv.sources.wanted import person_story, proper_name
    from ftworthtv.textutil import stable_id
    assert proper_name("Ezequiel MONTEMAYOR") == "Ezequiel Montemayor"
    assert proper_name("Lou Ann MIDDLETON") == "Lou Ann Middleton"
    assert proper_name("Sean MCDONALD") == "Sean McDonald"
    assert proper_name("Shaquille O'NEAL") == "Shaquille O'Neal"
    assert proper_name("Ana SMITH-JONES") == "Ana Smith-Jones"
    assert proper_name("Robert GRIFFIN III") == "Robert Griffin III"
    assert proper_name("DeShawn McKinney") == "DeShawn McKinney"           # mixed case stays as written
    agency = {"name": "Arlington Police Department", "city": "Arlington"}
    p = {"name": "Ezequiel MONTEMAYOR", "charge": "Theft", "reward": "$2,000", "image": "https://x/m.jpg", "age": None}
    story = person_story(p, agency, "https://x", datetime.now(timezone.utc), "Fort Worth")
    assert story.title == "WANTED: Ezequiel Montemayor" and story.extra["name"] == "Ezequiel Montemayor"
    assert story.id == stable_id("wanted", "Arlington Police Department", "Ezequiel MONTEMAYOR", "Theft")


def test_a_fire_headline_is_breaking_news_whatever_day_it_fell_on():
    """Nov 26, render 260: WFAA's "Home workshop sparks early morning fire on Thanksgiving in Fort Worth" was filed as
    community, its "Thanksgiving" outscoring the fire."""
    from ftworthtv.filters import fire_incident, infer_category
    from ftworthtv.models import Story
    story = Story(id="f", source="WFAA", source_kind="video", title="Home workshop sparks early morning fire on Thanksgiving in Fort Worth",
                  summary="A home business sparked an early morning fire in Fort Worth on Thanksgiving. The American Red Cross is "
                          "assisting the several people that were displaced.", url="https://www.youtube.com/watch?v=x")
    assert infer_category(story) == "breaking"
    assert fire_incident("Fire damages Weatherford Aerospace plant building")
    assert fire_incident("Crews battle two-alarm apartment fire in east Fort Worth")
    assert not fire_incident("Cowboys fire offensive coordinator after loss")
    assert not fire_incident("TCU stays on fire at home with win over Baylor")
    assert not fire_incident("Fort Worth fire chief to retire after 30 years")
    assert not fire_incident("Fire department recruits battle live fire in academy drill")


def test_to_hail_someone_is_not_a_hailstorm():
    """Nov 26, render 261: the Fort Worth Report's state-bird story ("Others hail the mockingbird") drew a supercell."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.library import topics_for
    from ftworthtv.models import Story
    title = "Two state legislators want to change the state bird. Tarrant County birders weigh in"
    text = (f"{title} Some Texans support elevating the golden-cheeked warbler. Others hail the mockingbird, nearly 100 years into "
            "holding the honorary title.")
    assert "storm" not in topics_for(text, "community", "local", title=title)
    assert "storm" not in topics_for("Fort Worth native hailed as a hero after rescue", "community", "local")
    assert "storm" in topics_for("Large hail pounds Fort Worth as storms roll through", "weather", "local")
    story = Story(id="b", source="Fort Worth Report", source_kind="rss", title=title, summary=text, url="u")
    assert infer_category(story) != "weather"


def test_the_nws_forecast_stands_down_after_a_stations_forecast_that_morning(settings, now):
    """Nov 26, render 261: FOX 4's "festive chill" forecast (sunny, high of 53) went out at 6:43 and the NWS "Fort Worth
    forecast: sunny, high near 53" was drafted for 7:58."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    state = State(settings.state_path)
    state.data.setdefault("posted", {})["fox"] = {"category": "weather", "kind": "rss", "source": "FOX 4 Dallas-Fort Worth",
                                                   "title": "Breezy, near-freezing festive chill grips North Texas",
                                                   "at": (now - timedelta(hours=3)).isoformat()}
    state.save()
    forecast = Story(id="forecast-x", source="National Weather Service Fort Worth", source_kind="nws_forecast",
                     title="Fort Worth forecast for Thursday, November 19", summary="Sunny, with a high near 53.",
                     url="https://forecast.weather.gov/x", published=now - timedelta(hours=1), category_hint="weather",
                     official=True, always_relevant=True)
    report = run(settings, now=now, stories=[forecast], publisher_name="dryrun")
    assert any(s.id == "forecast-x" and r == "a station's forecast already went out this morning" for s, r in report.skipped)


def test_a_forecast_takes_a_picture_in_season_or_a_text_card(settings, tmp_path, monkeypatch):
    """Nov 25: the NWS "Fort Worth forecast: sunny, high near 54" went out with a summer skyline (green lawns, full trees).
    The library's skylines carry their season, and a weather story never searches the web for a stand-in."""
    from ftworthtv import images
    from ftworthtv.models import PostCopy, PostDraft, Story
    from ftworthtv.state import State
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append(a) or None)
    monkeypatch.setattr("ftworthtv.images.library.pick", lambda *a, **k: None)      # nothing in season for this sky
    settings.offline = False
    story = Story(id="fc", source="National Weather Service Fort Worth", source_kind="nws_forecast",
                  title="Fort Worth forecast for Thursday, November 26", summary="Mostly cloudy, with a high near 48.",
                  url="https://forecast.weather.gov/x", category="weather", official=True, extra={"short": "Mostly Cloudy"})
    copy = PostCopy(category="weather", headline="Fort Worth forecast: mostly cloudy, high near 48", caption="Mostly cloudy.",
                    image_query="Fort Worth skyline")
    images.plan_image(PostDraft(story=story, copy=copy, writer="template"), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls == []


def test_dec16_a_sunny_winter_forecast_has_more_than_one_picture_in_season():
    """Dec 16: from November to February the sunshine topic held one picture in season (its other two show June), so every
    sunny winter forecast drew the same Downtown Fort Worth skyline: 11 of the last 80 photos posted. The library keeps
    winter sunshine pictures to rotate, each file on disk, and a picture seen lately gives way to another one."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import in_season, load_library, pick
    root = Path(__file__).resolve().parents[1]
    lib = load_library(root)
    new = {"lib-amon-carter-museum-view-jpg", "lib-fort-worth-skyline-2025-cropped-jpg"}
    for month in (11, 12, 1, 2):
        winter = {e["id"] for e in lib if e.get("topic") == "sunshine" and in_season(e, month) and (root / e["file"]).exists()}
        assert {"sunshine-lib-downtown-fort-worth-jpg"} | new <= winter, month
    assert all(not in_season(e, 7) for e in lib if e["id"] in new)       # bare trees stay out of a July forecast
    seen_lately = lambda pid: "downtown-fort-worth-jpg" in (pid or "")
    got = [pick(root, ["sunshine", "skyline"], recently_used=seen_lately, rng=random.Random(seed), month=12) for seed in range(8)]
    assert None not in got and {p.topic for p in got} == {"sunshine"}
    assert {p.id for p in got} <= new and len({p.id for p in got}) == 2


def test_dec16_when_every_right_picture_ran_lately_the_one_seen_longest_ago_goes_next(tmp_path):
    """Dec 16: the school-bus topic's two pictures had both run in the last 80 posts, so each ISD story drew one at random,
    and Dell City ISD's bus ran on seven ISD stories in a row from Dec 5 to Dec 14 (8 of the last 80 photos) while the Army's
    "Back to school" buses, last seen Dec 4, waited. When every right picture ran lately, the one seen longest ago goes next."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import pick
    from ftworthtv.state import State
    root = Path(__file__).resolve().parents[1]
    army, dell = "lib-back-to-school-start-of-school-year-brings-new-goals-new-fri", "lib-dell-city-isd-school-bus-jpg"
    state = State(tmp_path / "posted.json")
    state.data["used_photos"] = [army, "lib-x", army, "lib-y", dell, "lib-z", dell, dell]
    assert (state.photo_last_seen(army), state.photo_last_seen(dell), state.photo_last_seen("lib-never")) == (2, 7, -1)
    assert state.photo_last_seen("school-bus-" + dell) == 7                  # a topic's copy of a file is the same photo
    text = "Fort Worth ISD managers approved $5 million for fuel services and school repairs"

    def picks(**kw):
        return {pick(root, ["school-bus", "schools"], rng=random.Random(seed), text=text, month=12, **kw).id for seed in range(12)}

    memory = {"recently_used": state.photo_recently_used, "last_seen": state.photo_last_seen}
    assert picks(**memory) == {army}
    state.data["used_photos"].append(army)                 # the Army's buses ran last: Dell City's bus goes next
    assert picks(**memory) == {dell}
    state.data["used_photos"] = [army]                     # a picture that has not run lately still comes first
    assert picks(**memory) == {dell}
    assert len(picks()) == 2                               # with no memory the pick stays a draw among the right ones


def test_another_dfw_citys_cold_case_and_a_traditions_history_are_not_this_pages_news():
    """Nov 26, render 263: FOX 4's "Trackdown: Help find Dallas rapper BFG Baandz's killer" (a shooting "earlier this year")
    and CBS News Texas's "Why do the Detroit Lions and Dallas Cowboys play every year on Thanksgiving? The history"."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import another_citys_old_crime, evergreen_explainer
    thu = datetime(2026, 11, 26, 8, 15, tzinfo=ZoneInfo("America/Chicago"))
    assert another_citys_old_crime("Trackdown: Help find Dallas rapper BFG Baandz’s killer", thu,
                                   "Dallas police are searching for two suspects in the fatal shooting of a rap artist earlier this year.")
    assert another_citys_old_crime("Dallas police release video of suspects in shooting", thu,
                                   "The shooting happened in June outside a club.") == "in June"
    assert another_citys_old_crime("Dallas police investigating overnight shooting", thu, "Police said the shooting happened just after midnight.") == ""
    assert another_citys_old_crime("Trackdown: Help find Fort Worth man's killer", thu, "The shooting happened earlier this year.") == ""
    assert evergreen_explainer("Why do the Detroit Lions and Dallas Cowboys play every year on Thanksgiving? The history")
    assert evergreen_explainer("The history of the Fort Worth Stock Show parade")
    assert not evergreen_explainer("Cowboys beat Eagles on Thanksgiving behind Prescott's three touchdowns")
    assert not evergreen_explainer("Why gas prices are falling ahead of Thanksgiving travel")


def test_a_freezing_forecast_on_thanksgiving_is_weather():
    """Nov 26, render 263: CBS News Texas's "North Texas faces freezing Thanksgiving morning before weekend warmup" was filed as
    community and drew a smoked turkey."""
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story
    story = Story(id="w", source="CBS News Texas", source_kind="rss", url="u",
                  title="North Texas faces freezing Thanksgiving morning before weekend warmup",
                  summary="Sunny skies, warmer temperatures and gusty winds are ahead. Expect a seasonably cool but sunny Thanksgiving.")
    assert infer_category(story) == "weather"


def test_a_weekly_events_column_and_another_dfw_citys_officials_are_not_this_pages_news():
    """Nov 26, render 264: the Arlington Report's "Out and About in Arlington: ..." column (with "Alice out and about in
    Nairobi" for its picture) and FOX 4's "Top Dallas Police spokesperson reinstated after public integrity investigation"."""
    from ftworthtv.filters import another_dfw_citys_government, roundup_column
    assert roundup_column("Out and About in Arlington: Christmas spirit gobbles up Thanksgiving festivities")
    assert another_dfw_citys_government("Top Dallas Police spokesperson reinstated after public integrity investigation")
    assert another_dfw_citys_government("Dallas police chief's publishing company, book signing events raise ethics questions")
    assert another_dfw_citys_government("Plano ISD board votes to close two schools")
    assert not another_dfw_citys_government("Dallas police: man killed in overnight shooting")       # a crime is still a crime story
    assert not another_dfw_citys_government("Fort Worth police chief named")



def test_render_971_another_dfw_city_selling_its_land_is_that_citys_government():
    """Dec 17, render 971: FOX 4's "Dallas could sell undeveloped Red Bird property meant for homeless housing for millions in
    losses" (land the City of Dallas bought for permanent housing) was drafted as DFW business: the city as a landowner is its
    government. A developer, a team or an owner's firm buying land there is not the city, and our cities' land stays ours."""
    from ftworthtv.filters import another_dfw_citys_government
    assert another_dfw_citys_government(
        "Dallas could sell undeveloped Red Bird property meant for homeless housing for millions in losses")
    assert another_dfw_citys_government("Frisco buys 20 acres for new park")
    assert another_dfw_citys_government("Plano to sell former city hall building")
    assert not another_dfw_citys_government("Cowboys owner Jerry Jones' firm buys nearly 300 acres for major project in Denton County")
    assert not another_dfw_citys_government("Dallas developer buys 40 acres near Frisco for new homes")
    assert not another_dfw_citys_government("Dallas Cowboys buy land for new practice facility")
    assert not another_dfw_citys_government("Fort Worth could sell former Central Library land")
    assert not another_dfw_citys_government("Dallas sold out: holiday shows")

def test_one_verdict_told_twice_a_verdicts_picture_and_a_holiday_that_has_come():
    """Nov 26, render 265: FOX 4's "Fort Worth country singer found not guilty after murder trial" (the Tarrant County
    Courthouse for its picture) a day after CBS's "Fort Worth recording artist acquitted of murder ...", and CBS's "Dallas food
    pantry sees increased need ahead of Thanksgiving" (a supermarket aisle) on Thanksgiving morning."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import same_verdict, stale_dated_title
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.subject import happened
    posted = "Fort Worth recording artist acquitted of murder in 2025 shooting death of man, court records show"
    assert same_verdict("Fort Worth country singer found not guilty after murder trial", "", posted)
    assert not same_verdict("Fort Worth man sentenced to life for 2023 murder", "", "Fort Worth woman sentenced for murder of toddler")
    assert not same_verdict("Arlington man found guilty of robbery", "", posted)
    assert happened("Fort Worth country singer found not guilty after murder trial")
    tz = ZoneInfo("America/Chicago")
    title = "Dallas food pantry sees increased need ahead of Thanksgiving"
    assert stale_dated_title(title, datetime(2026, 11, 26, 9, tzinfo=tz))
    assert not stale_dated_title(title, datetime(2026, 11, 24, 9, tzinfo=tz))
    assert stale_dated_title("Toy drive collects gifts ahead of Christmas", datetime(2026, 12, 26, 9, tzinfo=tz))
    assert stale_dated_title("Fireworks rules ahead of New Year's", datetime(2027, 1, 1, 9, tzinfo=tz))
    assert not stale_dated_title("Fireworks rules ahead of New Year's", datetime(2026, 12, 30, 9, tzinfo=tz))
    assert "grocery" not in topics_for(f"{title} The Stewpot food bank serves 300 a day.", "community", "dfw", title=title)
    assert "grocery" in topics_for("SNAP benefits delay hits grocery budgets", "community", "local")


def test_a_stores_promotion_and_one_shooting_told_twice():
    """Nov 26, render 266: KENS 5's "Here, everything's better: H-E-B offers holiday savings to help fill the family table" and
    FOX 4's "Fort Worth shooting leaves three men hospitalized after fight" after NBC 5's "Investigation underway after 3
    injured in Fort Worth shooting" went out."""
    from ftworthtv.filters import retail_promotion, same_count_incident
    assert retail_promotion("Here, everything’s better: H-E-B offers holiday savings to help fill the family table")
    assert retail_promotion("Walmart rolls out Black Friday deals early")
    assert not retail_promotion("H-E-B to open new store in Fort Worth's Alliance area")
    assert not retail_promotion("City offers savings on water bills for seniors")
    posted = "Investigation underway after 3 injured in Fort Worth shooting"
    assert same_count_incident("Fort Worth shooting leaves three men hospitalized after fight", "", posted)
    assert not same_count_incident("2 killed in Fort Worth crash on I-35W", "", posted)
    assert not same_count_incident("Three hurt in Dallas shooting", "", posted)


def test_the_holiday_table_is_only_the_greetings_picture():
    """Nov 26, render 267: NBC 5's "North Texas volunteers prepare 7,000 Thanksgiving meals for neighbors in need" drew a family
    carving a turkey at home."""
    from ftworthtv.images.library import topics_for
    title = "North Texas volunteers prepare 7,000 Thanksgiving meals for neighbors in need"
    assert "thanksgiving" not in topics_for(f"{title} Operation Turkey is delivering meals.", "community", "dfw", title=title)
    assert "thanksgiving" in topics_for("Happy Thanksgiving Fort Worth", "community", "local", title="Happy Thanksgiving Fort Worth")


def test_the_writers_category_is_the_one_the_days_rules_count(settings, now, monkeypatch):
    """Nov 26, render 267: NBC 5's "Fort Worth prepared to provide emergency overflow shelter as cold settles in" passed the
    weather checks under another category and came out of the writer as weather, hours after the day's forecast went out."""
    from datetime import timedelta
    from ftworthtv import pipeline
    from ftworthtv.models import Story
    from ftworthtv.state import State
    state = State(settings.state_path)
    state.data.setdefault("posted", {})["fox"] = {"category": "weather", "kind": "rss", "source": "FOX 4 Dallas-Fort Worth",
                                                   "title": "Breezy, near-freezing festive chill grips North Texas",
                                                   "at": (now - timedelta(hours=3)).isoformat()}
    state.save()
    real = pipeline.write_copy

    def as_weather(story, *a, **k):
        copy, writer = real(story, *a, **k)
        return copy.model_copy(update={"category": "weather"}), writer
    monkeypatch.setattr(pipeline, "write_copy", as_weather)
    story = Story(id="shelter", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/x/1/",
                  title="Fort Worth opens emergency overflow shelter for people experiencing homelessness",
                  summary="The city of Fort Worth is reminding residents of resources available to people experiencing homelessness "
                          "and outlining when the emergency overflow shelter will open this week.",
                  published=now - timedelta(hours=1))
    report = pipeline.run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert any(s.id == "shelter" and r == "a weather story already went out in the last six hours" for s, r in report.skipped)


def test_a_verdict_on_a_team_is_a_column_and_another_match_is_not_its_picture():
    """Nov 26, render 268: ESPN's "With World Cup qualification at stake, the USWNT has no excuses" with "Levi's Stadium 2026
    FIFA World Cup Australia v. Paraguay" (the USWNT plays El Salvador in Mansfield)."""
    from ftworthtv.filters import roundup_column
    from ftworthtv.images.providers import other_event_photo
    assert roundup_column("With World Cup qualification at stake, the USWNT has no excuses")
    story = ("The USWNT faces El Salvador in the Concacaf quarterfinal on Friday in Mansfield, Texas, one win from the 2027 "
             "Women's World Cup.")
    assert other_event_photo("Levi's Stadium 2026 FIFA World Cup Australia v. Paraguay", "World Cup", story)
    assert not other_event_photo("USWNT vs El Salvador 2024 friendly", "USWNT", story)
    assert not other_event_photo("TCU vs. Baylor 2024", "TCU", "TCU hosts Baylor on Saturday at Amon G. Carter Stadium.")


def test_daily_fantasy_advice_is_a_betting_column():
    """Nov 26, render 269: CBS Sports' "NFL DFS, Thanksgiving Day: Top daily Fantasy picks, lineups for Bears-Lions, Cowboys-Eagles,
    Chiefs-Bills" as a sports text card."""
    from ftworthtv.filters import _BETTING_RE
    assert _BETTING_RE.search("NFL DFS, Thanksgiving Day: Top daily Fantasy picks, lineups for Bears-Lions, Cowboys-Eagles, Chiefs-Bills")
    assert _BETTING_RE.search("Week 13 fantasy rankings: CeeDee Lamb a top-five receiver")
    assert _BETTING_RE.search("Start 'em, sit 'em: Week 13")
    assert not _BETTING_RE.search("Cowboys beat Eagles 31-24 on Thanksgiving")
    assert not _BETTING_RE.search("Fantasy football star CeeDee Lamb leads Cowboys past Eagles")


def test_another_citys_skyline_is_not_a_features_picture():
    """Nov 26, render 270: NBC 5's "Private social clubs: Dallas' new 'third place for the wealthy'" drew the Dallas skyline."""
    from ftworthtv.images.library import topics_for
    title = "Private social clubs: Dallas' new ‘third place for the wealthy'"
    assert "dallas-skyline" not in topics_for(f"{title} Members-only spaces in Highland Park Village.", "community", "dfw", title=title)
    # nor, since render 768 (Dec 11), of another city's council: a city view stands in for a government (render 545)
    assert "dallas-skyline" not in topics_for("Dallas City Council approves new budget", "politics", "dfw", title="Dallas City Council approves new budget")


def test_a_writers_own_voice_is_a_column():
    """Nov 26, render 271: the Fort Worth Report's "Weekend Worthy" column captioned "Nothing like the delicious smell of turkey
    roasting in the oven to remind me: Happy Thanksgiving!"."""
    from ftworthtv.checks import first_person_voice
    from ftworthtv.filters import roundup_column
    assert first_person_voice("Nothing like the delicious smell of turkey roasting in the oven to remind me: Happy Thanksgiving!") == "me"
    assert first_person_voice("My favorite holiday market opens Friday.") == "My"
    assert first_person_voice("“Because it’s fun and it tastes good,” Max said. “I love it,” he added.") == ""
    assert first_person_voice("A crash closed I-35W northbound near Meacham Boulevard.") == ""
    assert roundup_column("Weekend Worthy: Cliburn piano concert sets Christmas scene at Stockyards")


def test_an_alert_until_a_time_this_morning_is_over_by_afternoon():
    """Nov 26, render 273: CBS's "A First Alert Weather Day is in effect this morning until 9 a.m." drafted for 1:35 p.m."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.writer import passed_window
    tz = ZoneInfo("America/Chicago")
    caption = "Thanksgiving is off to a cold start. A First Alert Weather Day is in effect this morning until 9 a.m. due to the first freeze."
    assert passed_window(caption, datetime(2026, 11, 26, 13, 12, tzinfo=tz)) == "until 9 a.m."
    assert passed_window(caption, datetime(2026, 11, 26, 7, 30, tzinfo=tz)) == ""
    assert passed_window("The westbound lanes will stay closed until 5 p.m. Friday.", datetime(2026, 11, 26, 18, 0, tzinfo=tz)) == ""


def test_a_national_slate_of_impact_games_is_a_list():
    """Nov 26, render 274: CBS Sports' "Week 13 College Football Playoff impact games: USC-UCLA, Alabama-Auburn hold major
    implications" (no local team)."""
    from ftworthtv.filters import rankings_list
    assert rankings_list("Week 13 College Football Playoff impact games: USC-UCLA, Alabama-Auburn hold major implications")
    assert rankings_list("College football Week 14 games to watch")
    assert not rankings_list("TCU's playoff impact games: what the Horned Frogs need this weekend")


def test_a_later_story_about_the_mornings_fire_is_the_same_fire():
    """Nov 26, render 282: WFAA's 5 p.m. rescue angle on the fire the 7:33 a.m. post covered."""
    from ftworthtv.filters import same_fire
    posted = "Home workshop sparks early morning fire on Thanksgiving in Fort Worth"
    title = "Neighbors kick in door to rescue elderly couple as Thanksgiving fire burns North Texas homes"
    summary = ("A fire that started at a home business in the back of a house spread to a neighboring home early Thanksgiving "
               "morning in Fort Worth, officials said.")
    assert same_fire(title, summary, posted)
    # the afternoon's other fires are other fires
    assert not same_fire("2 pets die, 1 rescued as Fort Worth firefighters respond to multiple fires amid cold weather",
                         "Fort Worth firefighters responded to several fires Thursday as temperatures dropped.", posted)
    assert not same_fire("Early morning apartment fire in north Fort Worth displaces 12",
                         "An apartment fire early Thursday displaced 12 residents in north Fort Worth.",
                         "Early morning house fire in east Fort Worth")
    # a death or a cause is news
    assert not same_fire("Fire marshal: home workshop fire on Thanksgiving in Fort Worth caused by space heater",
                         "The early morning fire was caused by a space heater.", posted)
    # another city's fire is another fire
    assert not same_fire("Thanksgiving fire burns two homes in Arlington",
                         "A home business fire spread to a neighboring home early Thanksgiving morning in Arlington.", posted)


def test_the_venue_and_the_team_are_not_the_subject_of_a_story_about_people_working_there():
    """Nov 26, render 282: "At AT&T Stadium, a Cowboys game-day job can open doors for people with disabilities" drew the
    stands at a Wisconsin bowl game."""
    from ftworthtv.images.library import drop_stadiums_off_the_field, venue_or_team
    from ftworthtv.images.subject import plan_subject
    title = "At AT&T Stadium, a Cowboys game-day job can open doors for people with disabilities"
    body = ("More than 50 people work at the stadium's condiment stations through a program that began in 2009. "
            "Clarinda Maria Otto has been part of it for 15 years.")
    plan = plan_subject(title, body, "sports")
    assert plan.search_names == [] and "att-stadium" not in plan.entity_topics
    assert drop_stadiums_off_the_field(["att-stadium"], f"{title} {body}") == []
    assert venue_or_team("AT&T Stadium") and venue_or_team("Cowboys") and not venue_or_team("Clarinda Maria Otto")
    # a game keeps its team and its venue
    game = plan_subject("Cowboys beat Eagles 31-24 on Thanksgiving at AT&T Stadium", "Dak Prescott threw for 300 yards.", "sports")
    assert game.search_names or game.entity_topics


def test_a_photo_of_another_sport_or_a_white_house_visit_is_not_the_story():
    """Nov 26, render 286: "Texas football grateful ahead of Texas A&M game" drew the Texas A&M women's volleyball team at the
    White House."""
    from ftworthtv.images.providers import other_sport_photo
    story = ("Texas football grateful ahead of Texas A&M game. As Texas football gears up for the regular season finale against "
             "rival Texas A&M, they do so feeling grateful during the Thanksgiving holiday.")
    assert other_sport_photo("texas a&m women’s volleyball at white house 2026.jpg Texas A&M Women's Volleyball at White House 2026", story)
    assert other_sport_photo("Kyle Field Texas A&M softball 2024.jpg", story)
    assert not other_sport_photo("Texas Longhorns football at Darrell K Royal stadium 2025.jpg", story)
    assert not other_sport_photo("TCU volleyball 2026.jpg", "TCU volleyball sweeps Baylor in Big 12 opener")
    assert not other_sport_photo("LSU national champions at White House.jpg", "LSU football team visits the White House")


def test_the_opponent_in_a_sports_headline_is_never_the_photo_subject():
    """Nov 26, render 286: the planner searched "Texas A&M" for "Texas football grateful ahead of Texas A&M game"."""
    from ftworthtv.images.subject import plan_subject
    assert "Texas A&M" not in plan_subject("Texas football grateful ahead of Texas A&M game", "", "sports").search_names
    assert plan_subject("Cowboys vs. Eagles: Thanksgiving game info", "", "sports").search_names == ["Cowboys"]
    # a venue after "at" is where the game is, not the other side
    assert "Dickies Arena" in plan_subject("Women's Funkytown Showdown at Dickies Arena, Sun, Nov 22 12:00 PM", "", "sports").search_names


def test_two_roundups_of_a_citys_fires_are_one_story():
    """Nov 27, render 293: NBC 5's 27-fires count repeated the Nov 26 1:10 p.m. post on the same run of fires."""
    from ftworthtv.filters import same_fire
    posted = "2 pets die, 1 rescued as Fort Worth firefighters respond to multiple fires amid cold weather"
    title = "Fort Worth firefighters battle 27 fires in just over 24 hours"
    summary = ("Fort Worth firefighters battled 27 fires across the city in just over 24 hours this week. No one was killed or "
               "injured, but one family lost two pets.")
    assert same_fire(title, summary, posted)
    assert not same_fire(title, summary, "Home workshop sparks early morning fire on Thanksgiving in Fort Worth")
    assert not same_fire("Arlington firefighters battle 12 fires overnight", "Arlington firefighters battled 12 fires.", posted)


def test_one_hit_and_run_told_twice_is_one_story():
    """Nov 27, render 296: FOX 4's morning video on the hit-and-run the page posted from FOX 4's story the night before."""
    from ftworthtv.filters import same_hit_and_run
    posted = "Fort Worth motorcyclist recovering after hit-and-run"
    assert same_hit_and_run("Fort Worth police searching for hit-and-run suspect",
                            "Fort Worth police are asking for the public's help identifying a driver after a hit and run.", posted)
    assert not same_hit_and_run("Driver arrested in Fort Worth hit-and-run that injured motorcyclist", "", posted)   # news
    assert not same_hit_and_run("Arlington police searching for hit-and-run suspect", "", posted)                     # another city
    assert not same_hit_and_run("Fort Worth police searching for robbery suspect", "", posted)


def test_a_competition_is_not_a_photo_subject_and_a_campus_stadium_is_for_home_games():
    """Nov 27, render 299: the Big 12 title game (at AT&T Stadium) drew Texas Tech's Jones Stadium in Lubbock, and the Mavericks'
    NBA Cup game in Phoenix drew the Lakers' NBA Cup court; AP's automated stats preview is not news."""
    from ftworthtv.filters import automated_preview
    from ftworthtv.images.library import venue_fits
    from ftworthtv.images.subject import plan_subject
    t = "2026 Big 12 Championship Game: Utah vs. Texas Tech set as final league title matchup carries heavy CFP stakes"
    body = "No. 2 Utah and No. 11 Texas Tech battle at AT&T Stadium in Arlington, Texas."
    plan = plan_subject(t, body, "sports")
    assert "texas-tech" not in plan.entity_topics and not any(n in ("Championship Game", "CFP") for n in plan.search_names)
    assert not venue_fits("texas-tech", f"{t} {body}", t)
    mavs = plan_subject("Dallas Mavericks visit Phoenix Suns Friday in NBA Cup group stage", "", "sports")
    assert mavs.search_names == ["Dallas Mavericks"]
    assert automated_preview("BOTTOM LINE: The Dallas Mavericks travel to play the Phoenix Suns in an NBA Cup matchup.")
    assert not automated_preview("Kyrie Irving scored 25 points as the Mavericks beat the Suns.")


def test_another_citys_house_fire_is_its_news_and_any_fire_is_a_happening():
    """Nov 27, render 301: "Dallas family escapes devastating Thanksgiving Day fire" was filed as community with a courthouse."""
    from ftworthtv.filters import another_citys_house_fire, fire_incident
    from ftworthtv.images.subject import happened
    t = "Dallas family escapes devastating Thanksgiving Day fire"
    assert fire_incident(t) and happened(t, "rss")
    assert another_citys_house_fire(t)
    assert not another_citys_house_fire("Fort Worth family escapes devastating Thanksgiving Day fire")
    assert not another_citys_house_fire("3-alarm fire destroys Dallas apartment complex, dozens displaced")
    assert not another_citys_house_fire("2 killed in Dallas house fire on Thanksgiving")


def test_a_nickname_portrait_is_a_strangers_photo_and_a_teaser_is_promotion():
    """Nov 27, render 302: IGN's Avengers: Doomsday teaser drew 'John "Doomsday" Howard in 2025', a fighter."""
    import re
    from ftworthtv.filters import _TEASER_RE
    from ftworthtv.images.providers import unnamed_person_photo
    story = "New Avengers: Doomsday Teaser Shows Steve Rogers in Latveria, Potentially Names Doom's Son"
    assert unnamed_person_photo('John "Doomsday" Howard in 2025', "Doomsday", story)
    assert not unnamed_person_photo('John "Doomsday" Howard in 2025', "John Howard", "John Howard wins his fight in Fort Worth")
    assert _TEASER_RE.search(story)
    assert not _TEASER_RE.search("Marvel's Avengers: Doomsday tops the box office with $200 million")


def test_a_late_copy_of_the_morning_forecast_is_the_same_forecast(settings, now):
    """Nov 27, render 306: WFAA's weekend forecast went out at 6:22, and NBC 5's YouTube "Forecast video shows warmer temps
    and strong winds in North Texas", published at 7:29, was drafted for 12:49 once the six-hour hold had passed."""
    from datetime import timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import _same_forecast_cycle
    from ftworthtv.state import State
    state = State(settings.state_path)
    posted_at = now - timedelta(hours=6, minutes=27)
    state.data.setdefault("posted", {})["w1"] = {
        "category": "weather", "kind": "video", "at": posted_at.isoformat(),
        "title": "DFW Weather: Sunny and warmer to start the weekend, but a cold front brings cooler, windy Sunday"}
    late = Story(id="nbc", source="NBC 5 DFW", source_kind="video",
                 title="Forecast video shows warmer temps and strong winds in North Texas | NBCDFW", summary="",
                 url="https://www.youtube.com/watch?v=4nO16Yy7pxY", published=posted_at + timedelta(hours=1, minutes=7))
    assert _same_forecast_cycle(state, late).startswith("DFW Weather: Sunny and warmer")
    # a forecast made at noon, six and a half hours after the morning one, is the next forecast
    fresh = Story(id="noon", source="NBC 5 DFW", source_kind="video", title="Noon forecast: wind advisory possible Sunday",
                  summary="", url="https://x/noon", published=posted_at + timedelta(hours=6, minutes=30))
    assert not _same_forecast_cycle(state, fresh)
    # a story with no time is left to the other holds
    undated = Story(id="u", source="NBC 5 DFW", source_kind="video", title="Forecast", summary="", url="https://x/u")
    assert not _same_forecast_cycle(state, undated)


def test_an_away_game_preview_gets_no_home_stadium_and_a_read_article_is_checked_again(settings, now):
    """Nov 27, render 307: NBC 5's "Portland Timbers host FC Dallas in Western Conference semifinals" drew Toyota Stadium in
    Frisco (the game is in Portland), and the article behind the feed's teaser was the wire's automated betting preview."""
    from ftworthtv.filters import automated_preview
    from ftworthtv.images.library import venue_fits
    from ftworthtv.models import Story
    from ftworthtv.writer import write_copy
    t = "Portland Timbers host FC Dallas in Western Conference semifinals"
    body = ("Dallas either advances with a win or hosts a winner-take-all game next weekend. FC Dallas (16-8-10) vs. Portland "
            "Timbers (13-14-7), Portland, Oregon; Saturday, 9:30 p.m. CST LINE: Portland +108, FC Dallas +197; over/under is "
            "3.5 goals BOTTOM LINE: The Portland Timbers host Dallas in the Western Conference semifinals.")
    assert not venue_fits("toyota-stadium", f"{t}. {body}", t)
    assert venue_fits("toyota-stadium", "FC Dallas hosts Portland Timbers in Western Conference semifinal game",
                      "FC Dallas hosts Portland Timbers in Western Conference semifinal game")
    assert venue_fits("tcu-football", "TCU hosts Utah on Saturday", "TCU hosts Utah on Saturday")
    assert not venue_fits("att-stadium", "Chiefs host Cowboys on Sunday night", "Chiefs host Cowboys on Sunday night")
    assert automated_preview("LINE: Portland +108, FC Dallas +197; over/under is 3.5 goals")
    assert not automated_preview("FC Dallas beat Portland 3-0 on Saturday to reach the conference final.")
    story = Story(id="fcd", source="NBC 5 DFW", source_kind="rss", title=t, summary=body,
                  url="https://www.nbcdfw.com/news/sports/soccer/portland-timbers-host-fc-dallas/4111290/", published=now)
    story.category = "sports"
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert copy.skip and "automated stats preview" in copy.skip_reason


def test_a_story_the_writer_could_not_use_gives_its_slot_away_for_two_hours(settings, now, tmp_path):
    """Nov 27, render 308: eight stories with no picture we may use and four headline-only items took all twelve writer
    slots four runs running, and NBC 5's Weatherford aerospace-plant fire, ranked thirteenth, was never written."""
    from datetime import datetime, timedelta
    from ftworthtv.models import Story
    from ftworthtv.pipeline import RETRY_HOURS, _tried_recently, run
    from ftworthtv.session import record_posted, writer_failed
    from ftworthtv.state import State
    # the session's record step remembers the writer's failures from the run's report
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "report.json").write_text(json.dumps({"skipped_by_writer": [
        {"id": "musume", "title": "Musume restaurant reopens nearly 3 years after downtown Fort Worth explosion",
         "reason": "no picture of the subject that we may use"},
        {"id": "stars", "title": "St. Louis Blues take on Dallas Stars", "reason": "no summary to post: the feed gave only a headline"},
        {"id": "capped", "title": "Arlington police officer shoots dog", "reason": "daily cap for crime reached"}]}), encoding="utf-8")
    assert [r[0] for r in writer_failed(run_dir)] == ["musume", "stars"]
    record_posted(run_dir, settings, {}, {})
    state = State(settings.state_path)
    assert state.tried("musume") and state.tried("stars") and not state.tried("capped")
    # the next run skips it while it is fresh and tries it again after RETRY_HOURS
    tried_at = datetime.fromisoformat(state.tried("musume")["at"])
    musume = Story(id="musume", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/musume/1/",
                   published=tried_at - timedelta(hours=1),
                   title="Musume restaurant reopens nearly 3 years after downtown Fort Worth explosion",
                   summary="The Fort Worth restaurant inside the Sandman Signature hotel reopened Friday.")
    assert _tried_recently(state, musume, tried_at + timedelta(minutes=30), settings.tz).startswith("tried at ")
    assert _tried_recently(state, musume, tried_at + timedelta(hours=RETRY_HOURS, minutes=1), settings.tz) is None
    report = run(settings, now=tried_at + timedelta(minutes=30), stories=[musume], publisher_name="dryrun")
    assert any(s.id == "musume" and r.startswith("tried at ") for s, r in report.skipped), (report.skipped, report.dropped)


def test_render_1074_a_retry_falls_due_at_the_run_nearest_two_hours(settings, tmp_path):
    """Dec 20, render 1074: the Medal of Honor Museum, the DFW National Cemetery wreaths and the pet fosters, tried by the 12:12
    render, were marked "tried at 12:13", the minute the session recorded the run, and the 14:12 render found them a minute
    short of their retry: every retry waited a fifth half hour. The marker carries the render's own time, and a retry falls
    due at the run nearest the two-hour mark, never a half hour early."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.models import Story
    from ftworthtv.pipeline import RETRY_DUE_HOURS, RETRY_HOURS, _tried_recently
    from ftworthtv.session import record_posted, run_started
    from ftworthtv.state import State
    assert RETRY_HOURS - 0.5 < RETRY_DUE_HOURS < RETRY_HOURS
    # the 12:12 render, placed a few minutes back on this clock: recording prunes markers a day old (state.TRIED_PRUNE_HOURS),
    # so a fixed date failed every run a day after it (Dec 21)
    started = (datetime.now(timezone.utc) - timedelta(minutes=5)).replace(microsecond=0)
    museum = "Arlington's National Medal of Honor Museum accepts world's most beautiful museum award in Paris"
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "report.json").write_text(json.dumps({"started": started.isoformat(), "skipped_by_writer": [
        {"id": "museum", "title": museum, "reason": "no picture of the subject that we may use"}]}), encoding="utf-8")
    assert run_started(run_dir) == started
    record_posted(run_dir, settings, {}, {"held": "retry: the card was drawn from the feed's 300-pixel copy"})
    state = State(settings.state_path)
    assert datetime.fromisoformat(state.tried("museum")["at"]) == started
    assert datetime.fromisoformat(state.tried("held")["at"]) == started          # a session's hold is stamped the same way
    story = Story(id="museum", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/museum/1/",
                  published=started - timedelta(hours=1), title=museum,
                  summary="The National Medal of Honor Museum in Arlington was named the world's most beautiful museum.")
    # the 13:42 render still gives the slot away; the 14:12 render, seconds short of two hours, tries the story again
    assert _tried_recently(state, story, started + timedelta(hours=1, minutes=30), settings.tz).startswith(
        f"tried at {started.astimezone(settings.tz):%H:%M} ")
    assert _tried_recently(state, story, started + timedelta(hours=RETRY_HOURS, seconds=-40), settings.tz) is None
    # a report without its start time, or one that starts ahead of this clock, is stamped when it is recorded
    (run_dir / "report.json").write_text(json.dumps({"started": "soon"}), encoding="utf-8")
    assert run_started(run_dir) is None
    late = tmp_path / "late"
    late.mkdir()
    ahead = datetime.now(timezone.utc) + timedelta(hours=1)
    (late / "report.json").write_text(json.dumps({"started": ahead.isoformat(), "skipped_by_writer": [
        {"id": "wreaths", "title": "Volunteers to lay more than 61,000 wreaths at DFW National Cemetery Saturday",
         "reason": "no picture of the subject that we may use"}]}), encoding="utf-8")
    record_posted(late, settings, {}, {})
    assert datetime.fromisoformat(State(settings.state_path).tried("wreaths")["at"]) <= datetime.now(timezone.utc)


def test_a_fire_at_a_named_place_is_a_fire():
    """Nov 27, render 308: NBC 5's "'Everything is under control' after fire at Aerospace facility: Weatherford fire chief"
    was filed as "other", so it could neither be breaking news nor take a text card."""
    from ftworthtv.filters import fire_incident, infer_category
    from ftworthtv.models import Story
    t = "‘Everything is under control' after fire at Aerospace facility: Weatherford fire chief"
    assert fire_incident(t)
    assert infer_category(Story(id="w", source="NBC 5 DFW", source_kind="rss", title=t, summary="", url="https://x")) == "breaking"
    assert fire_incident("Crews battle fire at Fort Worth apartment complex")
    assert fire_incident("Fire at the Stockyards barn forces evacuations")
    assert not fire_incident("Rangers fire at will in 12-2 rout")
    assert not fire_incident("Critics fire at the new Netflix show")


def test_a_data_plot_is_not_a_photo_and_planes_clipping_wings_is_breaking():
    """Nov 27, render 319: FOX 4's "Dallas-bound American Airlines flight clips wings with another plane at Reagan National"
    was filed as business and drew "Average daily wind speed reagan national.png", a NOAA plot, from a Commons search."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    from ftworthtv.images.subject import happened
    from ftworthtv.models import Story
    chart = PhotoCandidate(id="commons-195942859", url="https://upload.wikimedia.org/x.png", credit="Photo: Ldecola via Wikimedia Commons (CC0)",
                           license="wikimedia-cc", provider="wikimedia",
                           source_url="https://commons.wikimedia.org/wiki/File:Average_daily_wind_speed_reagan_national.png",
                           title="Average daily wind speed reagan national")
    assert not_a_photo(chart)
    jets = PhotoCandidate(id="commons-1", url="https://upload.wikimedia.org/y.jpg", credit="Photo: x via Wikimedia Commons (CC BY 2.0)",
                          license="wikimedia-cc", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/wiki/File:American_Airlines_737-800_taxiing_at_DCA.jpg",
                          title="American Airlines 737-800 taxiing at DCA")
    assert not not_a_photo(jets)
    t = "Dallas-bound American Airlines flight clips wings with another plane at Reagan National"
    story = Story(id="aa", source="FOX 4", source_kind="rss", title=t,
                  summary="Two American Airlines flights taxiing for departure at Ronald Reagan Washington National Airport clipped wings Friday.",
                  url="https://www.fox4news.com/news/x")
    assert infer_category(story) == "breaking"
    assert happened(t)


def test_a_wind_alert_gets_no_rain_photo_and_a_video_of_a_posted_topic_is_a_repeat():
    """Nov 28, render 327: a Wind Advisory for 46 counties drew raindrops on an umbrella ("Rains" County was in its headline's
    list), and WFAA's YouTube "Full interview: Fort Worth Police Chief Eddie Garcia discusses changes to FWPD's pursuit policy"
    came the morning after "Fort Worth police tighten pursuit policy ..." went out."""
    from ftworthtv.filters import same_topic_phrase
    from ftworthtv.images.subject import weather_topics
    assert weather_topics("wind advisory") == []                 # wind has no library picture: a text card
    assert weather_topics("high wind warning") == []
    assert weather_topics("chance rain showers, high near 49")[0] == "rain"
    assert weather_topics("freeze warning")[0] == "frost"
    assert same_topic_phrase("Full interview: Fort Worth Police Chief Eddie Garcia discusses changes to FWPD's pursuit policy",
                             "Fort Worth police tighten pursuit policy to reduce risk without compromising crimefighting ability")
    assert not same_topic_phrase("Cowboy Santa arrives to the Fort Worth Stockyards",
                                 "Fort Worth police tighten pursuit policy to reduce risk without compromising crimefighting ability")
    assert not same_topic_phrase("Fort Worth police chief talks budget", "Fort Worth police chief named in lawsuit")


def test_a_breezy_sunny_forecast_keeps_its_sky_and_a_highlights_roundup_is_a_reel():
    """Nov 28, render 329: "Sunny, high near 74 ... gusts as high as 35 mph" was held because "gusts" read as a wind day, and
    CBS Texas's YouTube "North Texas high school football teams battle in regionals" was drafted as a link post."""
    from ftworthtv.filters import highlight_reel
    from ftworthtv.images.subject import weather_topics
    assert weather_topics("today: sunny, high near 74. south wind 5 to 20 mph, with gusts as high as 35 mph.")[0] == "sunshine"
    assert weather_topics("wind advisory") == []
    assert highlight_reel("North Texas high school football teams battle in regionals")
    assert highlight_reel("Friday night highlights: Week 12 playoff scores")
    assert not highlight_reel("Aledo wins state title in overtime thriller")


def test_a_dek_without_a_full_stop_does_not_run_into_the_lead_and_one_hire_is_one_story(monkeypatch):
    """Nov 28, render 330: CBS Sports' dek "Reed suffered multiple unconfirmed injuries at WWE Crown Jewel on Nov. 7" ran into
    the article's first sentence ("... on Nov. 7 Jermaine Haley, better known as ..."), and CBS's "Baylor set to hire UTSA
    coach Jeff Traylor ..." came after WFAA's "Baylor football expected to hire UTSA head coach" was scheduled."""
    from ftworthtv.filters import same_hire
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    monkeypatch.setattr(article, "fetch_article", lambda url: {
        "title": "Bronson Reed dies at 38: WWE superstar passes unexpectedly due to medical complications",
        "description": "Reed suffered multiple unconfirmed injuries at WWE Crown Jewel on Nov. 7",
        "summary": "Jermaine Haley, better known as WWE superstar Bronson Reed, has died at age 38, the company announced Friday night."})
    s = Story(id="r", source="CBS Sports", source_kind="rss", url="https://www.cbssports.com/wwe/news/x/",
              title="Bronson Reed dies at 38: WWE superstar passes unexpectedly due to medical complications", summary="")
    article.enrich_summary(s)
    assert "on Nov. 7. Jermaine Haley" in s.summary
    assert same_hire("Baylor set to hire UTSA coach Jeff Traylor after leading Roadrunners to new heights", "",
                     "Baylor football expected to hire UTSA head coach")
    assert not same_hire("TCU names Jeff Traylor head coach", "", "Baylor football expected to hire UTSA head coach")


def test_a_scores_page_is_a_digest_and_an_occupied_home_is_a_happening():
    """Nov 28, render 335: NBC 5's "Texas High School Football Playoffs: Regional round scores" (a schedule page whose scores
    "will be updated throughout the playoffs") as a sports text card, and NBC 5's "North Texas family says Israeli soldiers
    occupied their West Bank home" with water pipes in a museum display."""
    from ftworthtv.filters import digest_title
    from ftworthtv.images.subject import happened
    assert digest_title("Texas High School Football Playoffs: Regional round scores")
    assert digest_title("Week 12 Texas high school football: scoreboard")
    assert not digest_title("Aledo routs Mansfield Summit to reach regional final")
    assert happened("North Texas family says Israeli soldiers occupied their West Bank home")
    assert happened("Police raided a Fort Worth game room overnight")
    assert not happened("Fort Worth's historic Ridglea Theater gets new owner")


def test_a_feed_that_stamps_every_item_with_its_build_time_has_no_dates(monkeypatch):
    """Nov 28: all 50 items in NBC 5's feed carried "Sat, Nov 28 2026 04:08:49 PM" (the feed's build time, a Nov. 8 scores
    page included), and feedparser read it as 04:08 UTC: in the morning weeks-old pages looked fresh, by afternoon every
    story looked 18 hours old."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.sources import article
    from ftworthtv.sources.rss import _entry_time, parse_feed
    assert _entry_time({"published": "Sat, Nov 28 2026 04:08:49 PM"}) == datetime(2026, 11, 28, 22, 8, 49, tzinfo=timezone.utc)
    items = "".join(f"<item><title>Story number {i} about Fort Worth</title><link>https://x/{i}</link><guid>{i}</guid>"
                    f"<pubDate>Sat, Nov 28 2026 04:08:49 PM</pubDate></item>" for i in range(4))
    xml = f'<?xml version="1.0"?><rss version="2.0"><channel><title>NBC 5</title>{items}</channel></rss>'
    stories = parse_feed({"name": "NBC 5 DFW"}, xml, datetime(2026, 11, 28, 22, 40, tzinfo=timezone.utc))
    assert stories and all(s.published is None and s.extra.get("feed_date_unreliable") for s in stories)
    # a feed with its own per-item dates keeps them
    own = "".join(f"<item><title>Story number {i} about Fort Worth</title><link>https://y/{i}</link><guid>y{i}</guid>"
                  f"<pubDate>Sat, 28 Nov 2026 1{i}:00:00 -0600</pubDate></item>" for i in range(4))
    kept = parse_feed({"name": "FOX 4"}, f'<?xml version="1.0"?><rss version="2.0"><channel>{own}</channel></rss>',
                      datetime(2026, 11, 28, 22, 40, tzinfo=timezone.utc))
    assert all(s.published is not None and not s.extra.get("feed_date_unreliable") for s in kept)
    # the article page's own date is read when the story is drafted
    page_date = datetime(2026, 11, 8, 2, 27, tzinfo=timezone.utc)
    monkeypatch.setattr(article, "fetch_article", lambda url: {"title": "Texas High School Football Playoffs: Regional round scores",
                                                               "description": "Scores from the regional round of the Texas high school football playoffs.",
                                                               "summary": "Texas High School Football Playoffs regional round scores from across North Texas.",
                                                               "published": page_date})
    s = Story(id="s", source="NBC 5 DFW", source_kind="rss", url="https://x/2", summary="",
              title="Texas High School Football Playoffs: Regional round scores", extra={"feed_date_unreliable": True})
    article.enrich_summary(s)
    assert s.published == page_date


def test_the_pipeline_drops_an_undated_story_whose_page_is_old():
    import inspect
    from ftworthtv import pipeline, session
    src = inspect.getsource(pipeline)
    assert "feed_date_unreliable" in src and "UNDATED_TOO_OLD" in src
    assert pipeline.UNDATED_TOO_OLD in session.WRITER_RETRY_REASONS


def test_a_page_without_a_meta_date_gives_its_json_ld_date():
    """Nov 28, render 349: NBC 5's pages carry only JSON-LD "datePublished", so the article date stayed unknown and fresh NBC 5
    stories ("Teenage boy found shot, killed in Arlington", 4:08 p.m.) were held back as older than the window."""
    from ftworthtv.sources.article import parse_article
    html = ('<html><head><meta property="og:title" content="Teenage boy found shot, killed in Arlington">'
            '<script type="application/ld+json">{"@type":"NewsArticle","datePublished":"2026-11-28T16:08:49-06:00"}</script>'
            '</head><body><article><p>Arlington police say a teenage boy was found shot and killed Saturday afternoon.</p></article></body></html>')
    info = parse_article(html, "https://www.nbcdfw.com/news/local/x/4111584/")
    assert info["published"] is not None and info["published"].isoformat() == "2026-11-28T16:08:49-06:00"


def test_a_quiet_gap_is_filled_with_dfw_news_never_another_metros_statewide_story(settings, now):
    """Nov 29, render 381: the gap-filler took KHOU's "Another Republican leader has a message for Texans following Democrats'
    election victories" (drawn with the Houston skyline) ahead of NBC 5's North Texas story."""
    from datetime import timedelta
    from ftworthtv import pipeline
    from ftworthtv.models import Story
    from ftworthtv.state import State
    day = now.astimezone(settings.tz).date().isoformat()
    state = State(settings.state_path)
    state.data["daily_by_scope"] = {day: {"dfw": 8}}
    state.data["last_post_at"] = (now - timedelta(hours=2)).isoformat()
    state.save()
    khou = Story(id="khou", source="KHOU 11 Houston", source_kind="rss", url="https://www.khou.com/article/news/local/texas/x/1",
                 title="Another Republican leader has a message for Texans following Democrats' election victories",
                 summary="Days after Louisiana launched billboards targeting Houston residents, another state's incoming Republican "
                         "governor is encouraging Texans to relocate.", published=now - timedelta(hours=1), extra={"scope": "texas"})
    nbc = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/x/2/",
                title="Gene and Jerry Jones family gives historic gift to Salvation Army of North Texas",
                summary="The Jones family announced a historic gift to the Salvation Army of North Texas on Sunday, the largest in the "
                        "organization's history in the region.", published=now - timedelta(hours=1), extra={"scope": "dfw"})
    report = pipeline.run(settings, now=now, stories=[khou, nbc], publisher_name="dryrun")
    held = {s.id: r for s, r in report.skipped}
    assert held.get("khou", "").startswith("DFW/Texas share used")
    assert not held.get("nbc", "").startswith("DFW/Texas share used")


def test_another_metros_skyline_and_another_states_governor_are_not_the_picture():
    """Nov 29, render 381: the Houston skyline for "Another Republican leader has a message for Texans ..." (another state's
    incoming governor courting Texans); with it gone the Texas Capitol came next."""
    from ftworthtv.images.library import topic_excluded, topics_for
    title = "Another Republican leader has a message for Texans following Democrats' election victories"
    text = (f"{title} Days after Louisiana launched billboards targeting Houston residents, another state's incoming Republican "
            "governor is encouraging Texans to relocate.")
    topics = topics_for(text, "politics", "texas", title)
    assert "houston-skyline" not in topics and "capitol" not in topics
    assert topic_excluded("capitol", "Alabama's incoming governor urges Texans to move")
    assert not topic_excluded("capitol", "Gov. Abbott answers Louisiana's governor: Texans are staying")
    assert "capitol" in topics_for("Texas House passes property tax bill in special session", "politics", "texas",
                                   "Texas House passes property tax bill in special session")


def test_a_search_that_goes_on_is_the_incident_already_posted(settings, now):
    """Nov 30, render 397: CBS Texas's "Search ongoing for deadly Arlington shooting suspect" ("police continue to look for who
    killed a 15-year-old boy") came two days after "Arlington police investigating fatal apartment complex shooting" went out."""
    from datetime import timedelta
    from ftworthtv import pipeline
    from ftworthtv.filters import ONGOING_RE
    from ftworthtv.models import Story
    from ftworthtv.state import State
    assert ONGOING_RE.search("police continue to look for who killed a 15-year-old boy")
    assert ONGOING_RE.search("The suspect remains at large")
    assert not ONGOING_RE.search("Police arrested a 19-year-old in the shooting")
    state = State(settings.state_path)
    state.data.setdefault("posted", {})["a"] = {"category": "crime", "kind": "rss", "source": "NBC 5 DFW", "scope": "local",
                                                 "title": "Arlington police investigating fatal apartment complex shooting, officials say",
                                                 "at": (now - timedelta(hours=49)).isoformat()}
    state.save()
    story = Story(id="ongoing", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/x/3/",
                  title="Search ongoing for deadly Arlington shooting suspect",
                  summary="Arlington police continue to look for who killed a 15-year-old boy at an apartment complex.",
                  published=now - timedelta(hours=1))
    report = pipeline.run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert any(s.id == "ongoing" and r.startswith("same news already posted") for s, r in report.skipped)


def test_floridas_governor_is_not_the_capitol_and_a_crime_is_never_the_skyline():
    """Nov 30, render 398: KHOU's "Another Republican governor has a message for Texans" ("Florida Gov. Ron DeSantis is urging
    them to stay") drew the Texas Capitol; CBS News Texas's "Fort Worth narcotics officer facing drug charges in Parker County"
    drew the downtown skyline when no police photo fit."""
    from ftworthtv.images.library import topic_excluded, topics_for
    txt = ("Another Republican governor has a message for Texans — but this one is different. While Republican leaders in other "
           "states are encouraging Texans to relocate, Florida Gov. Ron DeSantis is urging them to stay.")
    assert topic_excluded("capitol", txt)
    assert not topic_excluded("capitol", "Gov. Abbott signs the property tax bill at the Capitol")
    officer = "Fort Worth narcotics officer facing drug charges in Parker County, department reports"
    assert not {"skyline", "downtown", "sundance-square", "skyline-night"} & set(topics_for(officer, "crime", "local", officer))
    crash = "Two killed in crash on I-30 in Fort Worth"
    assert not {"skyline", "downtown"} & set(topics_for(crash, "traffic", "local", crash))


def test_a_pages_author_box_and_share_bar_are_not_the_article(monkeypatch):
    """Nov 30, render 411: Billboard's McGuinness obituary carried "Ariel King More Stories by Ariel Severe Weather, Radius
    Clauses ... View All Share on Facebook ... Post a Comment Share on Tumblr", and "Severe Weather" made it a weather story."""
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    body = ("Paul McGuinness, who managed U2 for 35 years, died at the age of 75. Ariel King More Stories by Ariel Severe Weather, "
            "Radius Clauses and Finding the Next Generation of Festival Headliners View All Share on Facebook Share on X Share on "
            "Pinterest Share on Reddit Send an Email Print this article Post a Comment Share on Tumblr U2 announced on Instagram that "
            "the band's longtime manager died on Monday.")
    monkeypatch.setattr(article, "fetch_article", lambda url: {"title": "Paul McGuinness, Former U2 Manager, Dies at 75",
                                                               "description": "", "summary": body})
    s = Story(id="b", source="Billboard", source_kind="rss", url="https://www.billboard.com/pro/x/",
              title="Paul McGuinness, Former U2 Manager, Dies at 75", summary="")
    article.enrich_summary(s)
    assert "More Stories" not in s.summary and "Share on" not in s.summary and "Severe Weather" not in s.summary
    assert "died at the age of 75. U2 announced on Instagram" in s.summary
    assert infer_category(s) != "weather"


def test_a_feeds_column_is_skipped_by_title_and_santa_needs_christmas_in_the_file():
    """Dec 1, render 449: the Fort Worth Report's food column "The Dish: Tarrant County spots toast Jingle Bell Bubbles, visit
    from Santa" drew "Schenna (IT), Chiesa di Santa Maria Assunta" (a church in Italy at night) for "Santa"."""
    from datetime import datetime, timezone
    from ftworthtv.images.subject import plan_subject, provider_queries
    from ftworthtv.sources.rss import parse_feed
    feed = """<?xml version="1.0"?><rss version="2.0"><channel><title>FWR</title>
      <item><title>The Dish: Tarrant County spots toast Jingle Bell Bubbles, visit from Santa</title><link>https://fortworthreport.org/a/</link>
        <description>Several restaurants around Tarrant County are offering Christmas specials.</description></item>
      <item><title>Fort Worth council approves new budget</title><link>https://fortworthreport.org/b/</link>
        <description>The Fort Worth City Council approved the budget on Tuesday.</description></item></channel></rss>"""
    stories = parse_feed({"name": "Fort Worth Report", "skip_in_title": ["the dish:"]}, feed, datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert [s.title for s in stories] == ["Fort Worth council approves new budget"]
    t = "The Dish: Tarrant County spots toast Jingle Bell Bubbles, visit from Santa"
    plan = plan_subject(t, "Several restaurants around Tarrant County are offering up Christmas-related specials.", "food")
    santa = [words for (q, avoid, words), lab in provider_queries(plan, t, "food") if "santa" in str(q).lower()]
    assert santa and all(any("claus" in w for w in ws) for ws in santa)


def test_a_pitchers_nickname_is_not_the_sheriff_and_a_venues_meal_offer_is_an_ad(settings, now, tmp_path):
    """Dec 1, render 454: CBS News Texas's "Sheriff Shota: Left-hander Imanaga begins his Texas Rangers introduction with 'Howdy,
    y'all'" was filed as crime and the City of Arlington's "Christmas To-Go Meals from Texas Rangers Golf Club" as sports."""
    from ftworthtv.filters import filter_stories, infer_category, meal_offer
    from ftworthtv.models import Story
    from ftworthtv.state import State
    shota = Story(id="s", source="CBS News Texas", source_kind="rss", url="https://www.cbsnews.com/texas/news/shota-imanaga/",
                  title="Sheriff Shota: Left-hander Imanaga begins his Texas Rangers introduction with \"Howdy, y'all\"",
                  summary="The Japanese left-hander finalized a $51 million, three-year contract with the Rangers on Monday night.")
    assert infer_category(shota) == "sports"
    idiom = Story(id="c", source="WFAA", source_kind="rss", url="https://www.wfaa.com/a/",
                  title="Cowboy Shota strides into Texas, lets fans know 'there's a new sheriff in town'",
                  summary="The new pitcher wore a cowboy hat to his introduction at Globe Life Field.")
    assert infer_category(idiom) != "crime"
    deputies = Story(id="d", source="WFAA", source_kind="rss", url="https://www.wfaa.com/b/",
                     title="Tarrant County sheriff's deputies arrest man after chase", summary="Deputies arrested the man in Haltom City.")
    assert infer_category(deputies) == "crime"
    assert meal_offer("Christmas To-Go Meals from Texas Rangers Golf Club")
    assert meal_offer("Order your Thanksgiving dinner from Joe T. Garcia's")
    assert meal_offer("Easter brunch packages at the Worthington")
    assert not meal_offer("North Texas volunteers prepare 7,000 Thanksgiving meals for neighbors in need")
    assert not meal_offer("Free Christmas to-go meals for seniors at the Fort Worth senior center")
    golf = Story(id="g", source="City of Arlington", source_kind="city",
                 url="https://www.arlingtontx.gov/News-Articles/2026/December/Christmas-To-Go-Meals-from-Texas-Rangers-Golf-Club",
                 title="Christmas To-Go Meals from Texas Rangers Golf Club", summary="Order holiday meals for pickup.", official=True,
                 always_relevant=True)
    kept, dropped = filter_stories([golf], settings, State(tmp_path / "s.json"), now)
    assert not kept and "meal offer" in dropped[0][1]


def test_a_players_release_reported_again_and_a_magazines_best_of_list():
    """Dec 2, render 464: ESPN's "Cowboys waive pass rusher Von Miller, NFL's active sacks leader" was drafted the morning after
    NBC 5's "Von Miller waived by Dallas Cowboys after recording one sack in 12 games" went out, and Texas Monthly's "The Best
    Things in Texas" (texasmonthly.com/interactive/, "Our annual celebration ...") drafted with a poster for its picture."""
    from ftworthtv.filters import digest_title, magazine_section, same_release
    posted = "Von Miller waived by Dallas Cowboys after recording one sack in 12 games"
    assert same_release("Cowboys waive pass rusher Von Miller, NFL's active sacks leader", "", posted)
    assert same_release("Dallas Cowboys release North Texas native Von Miller after just three months", "", posted)
    assert same_release("Dallas defensive woes: Cowboys waives veteran pass rusher Von Miller as struggles continue", "", posted)
    assert not same_release("Cowboys release Micah Parsons", "", posted)                  # another player
    assert not same_release("Rangers release Von Miller bobblehead", "", posted)           # another team
    assert not same_release("Cowboys sign Von Miller", "", posted)                         # a signing is not a release
    assert digest_title("The Best Things in Texas") and digest_title("Best Things in Texas 2026")
    assert not digest_title("Fort Worth named one of the best places to live in the U.S.")
    assert magazine_section("https://www.texasmonthly.com/interactive/best-things-in-texas-2026/")


def test_a_video_players_placeholder_an_off_subject_caption_and_another_citys_police_personnel():
    """Dec 2, render 465: WFAA's "Wyatt Johnston has a hat trick to lead the Stars to a 4-2 win over the Kraken" was captioned
    only "Brandon Montour and Jordan Eberle scored for Seattle (12-11-2)." (the player's placeholder "Example video title will go
    here for this video" glued itself to the AP lead), and FOX 4's "Two Dallas police officers on leave after misdemeanor
    indictments" drafted as a crime card."""
    from ftworthtv import writer
    from ftworthtv.checks import off_subject
    from ftworthtv.filters import other_city_police_personnel
    summary = ("Wyatt Johnston had a hat trick and Jake Oettinger made 14 saves as the Dallas Stars beat the Seattle Kraken 4-2 in "
               "the first of two consecutive games between the... Example video title will go here for this video Example video "
               "title will go here for this video SEATTLE(AP) — Wyatt Johnston had a hat trick and Jake Oettinger made 14 saves as "
               "the Dallas Stars beat the Seattle Kraken 4-2 in the first of two consecutive games between the teams on Tuesday "
               "night. Brandon Montour and Jordan Eberle scored for Seattle (12-11-2). Joey Daccord stopped 30 shots.")
    title = "Wyatt Johnston has a hat trick to lead the Stars to a 4-2 win over the Kraken"
    sents = writer._sentences(summary, title=title)
    assert sents[0].startswith("Wyatt Johnston had a hat trick") and "Example video" not in " ".join(sents)
    assert not any("(AP)" in s for s in sents)
    assert off_subject("Brandon Montour and Jordan Eberle scored for Seattle (12-11-2).", title)
    assert not off_subject(" ".join(sents[:2]), title)
    assert other_city_police_personnel("Two Dallas police officers on leave after misdemeanor indictments")
    assert other_city_police_personnel("2 Dallas police officers indicted by grand juries, department says")
    assert not other_city_police_personnel("Dallas police sergeant arrested in Arlington after crash")       # a Tarrant place
    assert not other_city_police_personnel("Fort Worth police officer placed on leave after shooting")       # ours
    assert not other_city_police_personnel("Dallas County sheriff's deputies indicted in jail death")        # a death is news
    assert not other_city_police_personnel("Dallas police investigating shooting near Fair Park")            # an incident


def test_a_theft_named_in_the_lead_and_a_partner_newsrooms_city_story():
    """Dec 2, render 466: CBS Texas's "Child escapes Fort Worth man who used 'bear hug' to rob him near school, police say" named
    the phone only in its lead, two days after FOX 4's "Man arrested after stealing Keller ISD middle school student's phone"
    went out; the Texas Tribune's feed carried its partner Austin Current's Austin ISD story with the partner line in the caption."""
    from ftworthtv import writer
    from ftworthtv.filters import partner_newsroom_city_story, same_theft
    posted = "Man arrested after stealing Keller ISD middle school student's phone"
    lead = ('A man was arrested Monday after Fort Worth Police said he used a "bear hug" from behind a middle school student who '
            "was walking to campus, stealing the boy's phone.")
    assert same_theft('Child escapes Fort Worth man who used "bear hug" to rob him near school, police say', lead, posted)
    assert not same_theft("Man steals truck from Fort Worth gas station", "Police say the truck was taken overnight.", posted)
    partner = ("A shift in Texas politics could offer the Austin school district relief. Austin Current is a nonprofit local news "
               "organization supported by The Texas Tribune, reporting on Austin government, education and community.")
    assert partner_newsroom_city_story("Texas Democrats want to rewrite school rules, but some may not come soon enough for Austin",
                                       partner)
    assert not partner_newsroom_city_story("Texas lawmakers to vote on school funding", "The Texas House voted Tuesday.")
    sents = writer._sentences(partner + " The Austin school district is running out of time to address mounting crises.",
                              title="Texas Democrats want to rewrite school rules")
    assert not any("nonprofit local news organization" in s for s in sents)


def test_a_check_presentation_video_and_another_citys_property_fight():
    """Dec 2, render 467: FOX 4's YouTube "Mansfield ISD presents check donations to Toys for Tots" was drafted as a link post,
    and NBC 5's "$7M Dallas mansion caught in fight between government and convicted physician" as a crime text card."""
    from ftworthtv.filters import other_city_property_fight
    from ftworthtv.sources.youtube import wanted_title
    assert not wanted_title({}, "Mansfield ISD presents check donations to Toys for Tots")
    assert not wanted_title({}, "Fort Worth police chief presents $10,000 check to food bank")
    assert wanted_title({}, "Mansfield ISD board approves new school calendar")
    assert other_city_property_fight("$7M Dallas mansion caught in fight between government and convicted physician")
    assert not other_city_property_fight("Fort Worth home caught in court fight over HOA fees")       # ours
    assert not other_city_property_fight("Dallas house fire kills two")                             # an incident
    assert not other_city_property_fight("Dallas County appraisal values rise for homes")           # not a fight


def test_a_reaction_to_posted_news_and_a_brands_tie_in_product():
    """Dec 2, render 469: CBS News Texas's "Immigration advocates criticize Dallas County sheriff's agreement with ICE" came the
    morning after "Dallas County Sheriff signs controversial agreement with ICE" went out, and Variety's "Robert Downey Jr.'s
    Coffee Company Celebrates 'Avengers: Doomsday' With Independent Theaters" (a limited-edition coffee) drafted as news."""
    from ftworthtv.filters import same_reaction, tie_in_product
    posted = "Dallas County Sheriff signs controversial agreement with ICE"
    assert same_reaction("Immigration advocates criticize Dallas County sheriff's agreement with ICE", "", posted)
    assert not same_reaction("Parents criticize Fort Worth ISD's new bell schedule", "", posted)
    assert not same_reaction("Dallas County sheriff's office announces new jail policy", "", posted)    # no reaction word
    assert tie_in_product("Robert Downey Jr.’s Coffee Company Celebrates ‘Avengers: Doomsday’ With Independent Theaters",
                          "Happy is teaming up with Cinema United to deliver a limited-edition coffee collection")
    assert not tie_in_product("Avengers: Doomsday box office opening projected at $250 million", "Marvel's film opens Dec. 18.")


def test_a_page_description_cut_from_the_lead_is_not_a_dek():
    """Dec 3, render 473: the Fort Worth Business Press page's description was the release's lead cut mid-word ("... to host a
    large-scale holi"); with a full stop added, "holi." went into the caption."""
    from ftworthtv.sources.article import truncated_copy
    lead = ("Arlington, Texas — Tarrant Area Food Bank (TAFB), the Texas Rangers Baseball Foundation, and American Airlines today "
            "announced plans to host a large-scale holiday mobile food distribution at Globe Life Field on Tuesday, December 15.")
    cut = ("Arlington, Texas — Tarrant Area Food Bank (TAFB), the Texas Rangers Baseball Foundation,and American Airlines today "
           "announced plans to host a large-scale holi")
    assert truncated_copy(cut, lead)
    assert not truncated_copy("Reed suffered multiple unconfirmed injuries at WWE Crown Jewel on Nov. 7", "Jermaine Haley, better known as Reed, ...")
    assert not truncated_copy("The food bank will hand out holiday meals at the ballpark.", lead)   # a dek of its own


def test_a_food_giveaway_at_the_ballpark_is_community_news():
    """Dec 3, render 473: the food bank's holiday distribution with the Rangers' foundation at Globe Life Field was filed as sports."""
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story
    s = Story(id="x", source="Fort Worth Business Press", source_kind="rss",
              title="TARRANT AREA FOOD BANK TO PARTNER WITH TEXAS RANGERS BASEBALL FOUNDATION & AMERICAN AIRLINES TO HOST HOLIDAY "
                    "FOOD DISTRIBUTION AT GLOBE LIFE FIELD ON TUESDAY, DECEMBER 15",
              summary="The Texas Rangers Baseball Foundation and the food bank will hand out food at Globe Life Field.", url="",
              category_hint="business")
    assert infer_category(s) == "community"
    s2 = Story(id="y", source="WFAA Sports", source_kind="rss", title="Rangers beat Astros 5-3 at Globe Life Field",
               summary="The Rangers won.", url="")
    assert infer_category(s2) == "sports"


def test_a_quiet_page_takes_one_local_story_past_its_category_cap(settings, now):
    """Dec 6 morning check-in: on Saturday, Dec 5, the page went quiet from 11:01 am to 4:56 pm and from 5:21 to 9:25 pm while
    "20-year-old man fatally shot in Arlington business parking lot" and FWPD's "Deadly Shooting Investigation" waited on the
    day's two crime posts. After two hours of silence one local story may go out past its category's cap, twice a day."""
    from datetime import timedelta
    from ftworthtv import pipeline
    from ftworthtv.models import Story
    from ftworthtv.state import State
    day = now.astimezone(settings.tz).date().isoformat()
    settings.brand["content_mix"]["caps_per_day"] = {"crime": 0}
    settings.max_posts = 3                             # room for more than one draft: the fill is still one a run

    def stories():
        return [Story(id="arl", source="FOX 4 Dallas-Fort Worth", source_kind="rss", url="https://www.fox4news.com/news/arlington-shooting",
                      title="20-year-old man fatally shot in Arlington business parking lot",
                      summary="A 20-year-old man was shot and killed in the parking lot of an Arlington business Thursday afternoon, "
                              "police said. Officers found him with a gunshot wound in the 2200 block of East Lamar Boulevard, and no arrest "
                              "has been made.", published=now - timedelta(hours=1)),
                Story(id="fw", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/fort-worth-checks/2/",
                      title="Fort Worth police search for two men accused of stealing, cashing checks",
                      summary="Fort Worth police are asking for help finding two men accused of stealing checks from mailboxes in west "
                              "Fort Worth and cashing them at banks across the city, police said Thursday.",
                      published=now - timedelta(hours=1)),
                Story(id="dal", source="NBC 5 DFW", source_kind="rss", url="https://www.nbcdfw.com/news/local/uptown/3/",
                      title="Man arrested, charged after fatal shooting in Uptown Dallas",
                      summary="Dallas police arrested a man and charged him with murder after a fatal shooting in Uptown Dallas on "
                              "Thursday.", published=now - timedelta(hours=1), extra={"scope": "dfw"})]

    def run(last_post_minutes: int, fills_today: int = 0):
        state = State(settings.state_path)
        state.data = {"last_post_at": (now - timedelta(minutes=last_post_minutes)).isoformat(),
                      "posted": {f"f{i}": {"at": f"{day}T09:0{i}:00-06:00", "title": f"fill {i}", "category": "crime", "fill": "cap"}
                                 for i in range(fills_today)}}
        state.save()
        return pipeline.run(settings, now=now, stories=stories(), publisher_name="dryrun")

    busy = run(50)                                     # a post 50 minutes ago: the cap holds
    assert not busy.drafts
    assert {s.id for s, r in busy.skipped if r == "daily cap for crime reached"} >= {"arl", "fw"}

    quiet = run(180)                                   # three hours of silence: one local story fills the gap
    assert len(quiet.drafts) == 1 and quiet.drafts[0].story.id in ("arl", "fw")
    assert quiet.drafts[0].story.extra.get("cap_fill") is True
    held = {s.id: r for s, r in quiet.skipped}
    assert held.get({"arl": "fw", "fw": "arl"}[quiet.drafts[0].story.id]) == "daily cap for crime reached"   # one a run
    assert "dal" not in {d.story.id for d in quiet.drafts}                                                  # local news only

    spent = run(180, fills_today=2)                    # two fills already today
    assert not spent.drafts

    # the state counts a fill, and a newsletter never fills a gap
    state = State(settings.state_path)
    state.data = {"posted": {"a": {"at": f"{day}T12:00:00-06:00", "fill": "cap"}, "b": {"at": f"{day}T13:00:00-06:00"}}}
    assert state.cap_fills_on(day) == 1
    letter = Story(id="n", source="Arlington Police Department", source_kind="rss", url="https://www.arlingtontx.gov/x",
                   title="Arlington Police Department's 'On Call' Newsletter for December 2026", summary="", published=now)
    assert not pipeline.cap_fill_story(letter)
    assert pipeline.cap_fill_story(stories()[0]) and not pipeline.cap_fill_story(stories()[2])


def test_a_day_behind_its_pace_takes_one_local_story_one_past_its_category_cap(settings):
    """Dec 8 morning check-in: Dec 5, 6 and 7 ended at 14, 17 and 19 posts (the page runs 20 a day). On Dec 7 the overnight
    backlog had used up the day's community and crime posts by 12:53 pm; after the 8:55 pm toll-roads post the Fort Worth
    Report's James L. West campus and WFAA's dark-web meth sentence waited on those caps until the window closed, and the
    two-hour quiet rule never fired (46, 76 and 106 minutes at the 9:41, 10:11 and 10:41 pm renders)."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv import pipeline
    from ftworthtv.models import Story
    from ftworthtv.state import State
    day = "2026-12-07"
    settings.brand["content_mix"]["caps_per_day"] = {"community": 3, "crime": 2, "culture": 0}
    settings.max_posts = 3                             # room for more than one draft: the fill is still one a run
    when = lambda h, m: datetime(2026, 12, 7, h, m, tzinfo=timezone(timedelta(hours=-6)))

    def stories(now):
        return [Story(id="jlw", source="Fort Worth Report", source_kind="rss", url="https://fortworthreport.org/2026/12/07/james-l-west/",
                      title="It takes a village: James L. West announces 110-acre campus, new HQ in west Fort Worth",
                      summary="The James L. West Center for Dementia Care will build a 110-acre campus and a new headquarters in west "
                              "Fort Worth, the nonprofit announced Monday, as the number of North Texans living with dementia grows.",
                      category_hint="community", published=now - timedelta(hours=1)),
                Story(id="meth", source="WFAA", source_kind="rss", url="https://www.wfaa.com/article/news/crime/fort-worth-dark-web/1",
                      title="Fort Worth woman convicted of running dark web methamphetamine operation gets 200 months in prison",
                      summary="A Fort Worth woman who ran a dark web methamphetamine operation was sentenced to 200 months in federal "
                              "prison, prosecutors said Monday.", published=now - timedelta(hours=1)),
                Story(id="trail", source="WFAA", source_kind="rss", url="https://www.wfaa.com/article/news/crime/arlington-trail/2",
                      title="Man, 30, fatally shot near Arlington trail; police say attack wasn't random",
                      summary="A 30-year-old man was shot and killed near a trail in Arlington on Monday evening, and police said the "
                              "attack was not random.", published=now - timedelta(hours=1)),
                Story(id="mg", source="FOX 4 Dallas-Fort Worth", source_kind="rss", url="https://www.fox4news.com/news/dallas-machine-gun",
                      title="Dallas man indicted on federal machine gun charge over modified handgun",
                      summary="A Dallas man was indicted on a federal machine gun charge after police found a modified handgun, "
                              "prosecutors said.", published=now - timedelta(hours=1), extra={"scope": "dfw"})]

    def run(h, m, posts=19, community=3, last=(20, 55)):
        now = when(h, m)
        posted = {f"p{i}": {"at": when(6 + i // 3, (i % 3) * 20).isoformat(), "title": f"post {i}", "category": "politics",
                            "scope": "local", "kind": "rss"} for i in range(posts - community - 2)}
        posted.update({f"c{i}": {"at": when(7, 40 + i).isoformat(), "title": f"community {i}", "category": "community",
                                 "scope": "local", "kind": "rss"} for i in range(community)})
        posted.update({f"k{i}": {"at": when(12, 50 + i).isoformat(), "title": f"crime {i}", "category": "crime",
                                 "scope": "local", "kind": "rss"} for i in range(2)})
        state = State(settings.state_path)
        state.data = {"last_post_at": when(*last).isoformat(), "posted": posted, "daily": {day: posts},
                      "daily_by_category": {day: {"politics": posts - community - 2, "community": community, "crime": 2}},
                      "daily_by_scope": {day: {"local": posts}}, "daily_by_kind": {day: {"rss": posts}}}
        state.save()
        return pipeline.run(settings, now=now.astimezone(timezone.utc), stories=stories(now), publisher_name="dryrun")

    on_pace = run(21, 11)                              # 19 posts at 9:11 pm: the pace asks for 18.4, the caps hold
    assert not on_pace.drafts
    assert {s.id for s, r in on_pace.skipped if r.startswith("daily cap for")} >= {"jlw", "meth", "trail"}

    behind = run(21, 41)                               # 19 posts at 9:41 pm: the pace asks for 19.0, one local story fills
    assert len(behind.drafts) == 1 and behind.drafts[0].story.id in ("jlw", "meth", "trail")
    assert behind.drafts[0].story.extra.get("cap_fill") == "pace"
    assert ("mg", "daily cap for crime reached") in [(s.id, r) for s, r in behind.skipped]                   # local only

    roomy = run(21, 41, posts=17)                      # room for three more today: still one fill a run
    assert len(roomy.drafts) == 1 and roomy.drafts[0].story.id in ("meth", "trail")
    assert any(s.id in ("meth", "trail") and r == "daily cap for crime reached" for s, r in roomy.skipped)

    # one past the cap at most: with a fourth community post already out, the campus story is held by its cap
    over = run(21, 41, posts=19, community=4)
    assert dict((s.id, r) for s, r in over.skipped).get("jlw") == "daily cap for community reached"
    assert len(over.drafts) == 1 and over.drafts[0].story.id in ("meth", "trail")
    # a cap of nothing stays nothing, and the window's close ends the day's pace
    settings.brand["content_mix"]["caps_per_day"] = {"community": 0, "crime": 0}
    assert not run(21, 41).drafts
    settings.brand["content_mix"]["caps_per_day"] = {"community": 3, "crime": 2}
    posting = {"daily_cap": 20, "last_post_local": "22:30"}
    state = State(settings.state_path)
    state.data = {"daily": {day: 19}}
    assert pipeline.behind_pace(state, day, when(22, 11), posting)
    assert not pipeline.behind_pace(state, day, when(22, 41), posting)       # the draft would go out tomorrow at 6:30
    assert not pipeline.behind_pace(state, day, when(5, 50), posting)
    state.data = {"daily": {day: 20}}
    assert not pipeline.behind_pace(state, day, when(22, 11), posting)

    # the state keeps a pace fill apart from the quiet page's two a day
    from ftworthtv.models import PostCopy, PostDraft, PublishResult
    story = behind.drafts[0].story
    state = State(settings.state_path)
    state.data = {"posted": {}}
    state.record(PostDraft(story=story, copy=PostCopy(headline="x", caption="x", category="community"), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1", url=""), when(21, 55), day)
    assert state.data["posted"][story.id]["fill"] == "pace" and state.cap_fills_on(day) == 0


def test_render_649_one_sentence_told_in_months_and_in_years(tmp_path):
    """Dec 8, render 649: FOX 4's "Fort Worth woman sentenced to over 16 years for selling meth disguised as Adderall on dark
    web" was drafted for 9:22, 25 minutes after WFAA's "Fort Worth woman convicted of running dark web methamphetamine
    operation gets 200 months in prison" went out (200 months is 16 years and 8 months)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import _VERDICT_CLASSES, same_verdict, sentence_months
    from ftworthtv.state import State
    posted = "Fort Worth woman convicted of running dark web methamphetamine operation gets 200 months in prison"
    fox4 = "Fort Worth woman sentenced to over 16 years for selling meth disguised as Adderall on dark web"
    assert same_verdict(fox4, "", posted) and same_verdict(posted, "", fox4)
    assert sentence_months(posted) == (200, 200) and sentence_months(fox4) == (192, 204)
    assert sentence_months("Arlington man sentenced to nearly 10 years") == (108, 120)
    assert sentence_months("Fort Worth man sentenced to life for 2023 murder") is None
    # another term, another kind of person or another crime is another case
    assert not same_verdict("Fort Worth woman sentenced to 5 years for selling meth on dark web", "", posted)
    assert not same_verdict("Fort Worth man sentenced to over 16 years for selling meth on dark web", "", posted)
    assert not same_verdict("Fort Worth woman sentenced to over 16 years for fraud scheme", "", posted)
    assert not same_verdict("Dallas woman sentenced to over 16 years for selling meth", "", posted)
    # time served and a possible term are no sentence
    sentence = dict(_VERDICT_CLASSES)["sentence"]
    assert sentence.search(posted) and sentence.search("Human smuggling leader gets life in prison after Texas border crash")
    assert not sentence.search("Dallas man freed after 30+ years in prison for wrongful murder conviction")
    assert not sentence.search("Fort Worth man faces up to 20 years in prison")
    # the earlier verdict cases stand
    assert not same_verdict("Fort Worth man sentenced to life for 2023 murder", "", "Fort Worth woman sentenced for murder of toddler")
    # the post scheduled for 8:57 holds the 8:12 render's twin back, though its time is still ahead
    tz = ZoneInfo("America/Chicago")
    state = State(tmp_path / "posted.json")
    state.data["posted"]["26f123300012465f"] = {"at": datetime(2026, 12, 8, 8, 57, tzinfo=tz).isoformat(), "title": posted}
    now = datetime(2026, 12, 8, 8, 12, tzinfo=tz)
    assert state.recent_title_like(fox4, now, hours=48, match=lambda x, y: same_verdict(x, "", y)) == posted


def test_render_650_another_citys_new_coach_introduced_is_the_hire_already_posted(settings):
    """Dec 8, render 650: WFAA's "New Baylor coach Jeff Traylor believes timing and situation were right after 7 years at UTSA"
    (his introduction on Monday, Dec 7) was drafted for 9:22, ten days after "Baylor football expected to hire UTSA head coach"
    went out (Nov 28, 8:10 am) and after CBS Sports' and NBC 5's versions of that hire were skipped as repeats."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv import pipeline
    from ftworthtv.filters import same_hire, same_introduced_hire
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Baylor football expected to hire UTSA head coach"
    intro = "New Baylor coach Jeff Traylor believes timing and situation were right after 7 years at UTSA"
    assert same_introduced_hire(intro, "", posted)
    assert not same_hire(intro, "", posted)                 # no hiring word in the introduction's headline
    assert same_introduced_hire("Baylor introduces UTSA's Jeff Traylor as football coach", "", posted)
    # a home team's new coach speaking is news of its own; another program's introduction is another hire
    assert not same_introduced_hire("New TCU coach Jason Eck believes Horned Frogs can win now", "", "TCU names New Mexico coach Jason Eck")
    assert not same_introduced_hire("New Texas A&M coach introduced after Aggies' coaching search", "", posted)
    assert not same_introduced_hire("Baylor's Jeff Traylor hires UTSA staff", "", posted)
    assert pipeline.INTRODUCED_HIRE_HOURS == 24 * 14

    tz = timezone(timedelta(hours=-6))
    now = datetime(2026, 12, 8, 8, 42, tzinfo=tz)
    state = State(settings.state_path)
    state.data = {"posted": {"baylor-hire": {"at": datetime(2026, 11, 28, 8, 10, tzinfo=tz).isoformat(), "title": posted,
                                             "category": "sports", "scope": "texas", "kind": "rss"}}}
    state.save()
    story = Story(id="78c313e8fd1e4af1", source="WFAA Sports", source_kind="rss", title=intro,
                  url="https://www.wfaa.com/article/sports/football/new-baylor-coach-jeff-traylor/500-1",
                  summary="Two days after UTSA won the American Conference title, Traylor was introduced Monday as Baylor’s coach.",
                  category_hint="sports", published=now - timedelta(hours=2), extra={"scope": "texas"})
    report = pipeline.run(settings, now=now.astimezone(timezone.utc), stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert ("78c313e8fd1e4af1", f"same news already posted: {posted[:60]}") in [(s.id, r) for s, r in report.skipped]


def test_render_652_a_brokers_release_about_its_own_deal_is_an_ad(settings, now):
    """Dec 8, render 652: the Fort Worth Business Press's "Vision Commercial Completes Significant Office Sale in Flower Mound"
    was the brokerage's own release, drafted as business news with its pitch for a caption ("The property offers excellent
    accessibility ... making it an attractive location for professional office users")."""
    from datetime import timedelta
    from ftworthtv.filters import brokerage_release, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Vision Commercial Completes Significant Office Sale in Flower Mound"
    body = ("FLOWER MOUND, TX – December 2026 – Vision Commercial Real Estate has completed the sale of a 14,785-square-foot office "
            "property at 3360 Long Prairie Road in Flower Mound, acquired by an undisclosed buyer for its legal practice. The "
            "transaction closed October 9, 2026, bringing a prominent professional law firm to one of Flower Mound’s major "
            "intersections. The property offers excellent accessibility and proximity to the area’s established retail, dining, and "
            "business destinations, making it an attractive location for professional office users. Vision Commercial’s Founder and "
            "Principal, Roger Smeltzer, and Associate, Isaac Blandford, represented the seller. Chase Traughber, Vice President of "
            "Axis Realty Group, represented the buyer. About Vision Commercial Founded in…")
    assert brokerage_release(title, body)
    assert brokerage_release(title, body.split(" About Vision")[0])          # its people credited with the seller's side
    assert brokerage_release("Vision Commercial closes office lease in Southlake", "About Vision Commercial Founded in 2009")
    # news of a sale, a signing or a deal that credits no broker of its own stays
    assert not brokerage_release(title, "The transaction closed October 9, 2026.")
    assert not brokerage_release("Netflix Closes $380 Million Acquisition of Radford Studio Center", "CBRE represented the seller.")
    assert not brokerage_release("Texas Rangers finalize $3.75M, one-year deal with veteran CF Cedric Mullins", "")
    assert not brokerage_release("Burnett Plaza sells to Dallas investor", "Vision Commercial represented the seller.")

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="71cbc17f11958e7e", source="Fort Worth Business Press", source_kind="rss", title=title, summary=body,
                  url="https://fortworthbusiness.com/featured/vision-commercial-completes-significant-office-sale-in-flower-mound/",
                  published=now - timedelta(hours=1), category_hint="business", always_relevant=True, weight=0.5,
                  image_policy="none", extra={"scope": "local", "feed_title": "The Business Press"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a broker's release about a deal it brokered (reads like an ad)"


def test_render_653_an_application_window_told_when_announced_and_again_the_day_it_opens(settings):
    """Dec 8, render 653: NBC 5's "Texas school voucher applications open Tuesday as lawmakers prepare to debate program's future"
    was drafted for 10:25 on Tuesday, Dec 8, four days after the page posted NBC 5's "Applications for Texas' school voucher program
    open Dec. 8 for 2027 school year" with the same school-bus photo and the same uncertain future under the governor-elect."""
    from datetime import date, datetime, timedelta, timezone
    from ftworthtv import pipeline
    from ftworthtv.filters import same_window_opening
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Applications for Texas' school voucher program open Dec. 8 for 2027 school year"
    today = "Texas school voucher applications open Tuesday as lawmakers prepare to debate program's future"
    tuesday = date(2026, 12, 8)
    assert same_window_opening(today, posted, tuesday)
    assert same_window_opening(today, posted, date(2026, 12, 7))            # Monday night's story of Tuesday's opening
    assert same_window_opening("Texas school voucher applications now open", posted, tuesday)
    assert same_window_opening("Garth Brooks tickets go on sale today", "Tickets for Garth Brooks at Dickies Arena go on sale Dec. 11",
                               date(2026, 12, 11))
    # another day, another window, or a place that opens (an event of its own on its day) is other news
    assert not same_window_opening(today, posted, date(2026, 12, 9))
    assert not same_window_opening(today, "Applications for Texas' school voucher program open Jan. 5 for 2027 school year", tuesday)
    assert not same_window_opening("TCU early decision applications open Tuesday", posted, tuesday)
    assert not same_window_opening("Fort Worth's new library opens Saturday", "Fort Worth's new library opens Dec. 12", date(2026, 12, 12))
    assert not same_window_opening(today, "Texas lawmakers to debate school voucher program's future in January", tuesday)
    assert pipeline.WINDOW_OPENING_HOURS == 24 * 30

    tz = timezone(timedelta(hours=-6))
    now = datetime(2026, 12, 8, 10, 12, tzinfo=tz)
    state = State(settings.state_path)
    state.data = {"posted": {"c367b724c78830bb": {"at": datetime(2026, 12, 4, 10, 5, tzinfo=tz).isoformat(), "title": posted,
                                                  "category": "community", "scope": "texas", "kind": "rss"}}}
    state.save()
    story = Story(id="f03cc7987049bbb5", source="NBC 5 DFW", source_kind="rss", title=today,
                  url="https://www.nbcdfw.com/news/local/texas-school-voucher-applications-open-tuesday/4115516/",
                  summary="Texas families can apply for Education Freedom Accounts starting Dec. 8, but the $1 billion voucher program’s "
                          "future is up for debate in January.",
                  category_hint="community", published=now - timedelta(hours=2), extra={"scope": "texas"})
    report = pipeline.run(settings, now=now.astimezone(timezone.utc), stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert ("f03cc7987049bbb5", f"same news already posted: {posted[:60]}") in [(s.id, r) for s, r in report.skipped]


def test_render_682_an_opening_day_headline_that_names_no_day_is_the_window_already_posted(settings):
    """Dec 9, render 682: CBS News Texas's "Texas school choice program opens applications with new priorities for families
    seeking funding" (10:25 pm on Tuesday, Dec 8, the day the window opened) was drafted for 9:30 the next morning with the
    same school-bus photo, after the community cap held it overnight: the page posted "Applications for Texas' school voucher
    program open Dec. 8 for 2027 school year" on Dec 4, and NBC 5's "... open Tuesday" was skipped as that news on Dec 8."""
    from datetime import date, datetime, timedelta, timezone
    from ftworthtv import pipeline
    from ftworthtv.filters import same_window_opening
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Applications for Texas' school voucher program open Dec. 8 for 2027 school year"
    cbs = "Texas school choice program opens applications with new priorities for families seeking funding"
    assert same_window_opening(cbs, posted, date(2026, 12, 8))
    assert same_window_opening("Texas Education Freedom Accounts program opens applications for 2027-28 school year", posted,
                               date(2026, 12, 8))
    # announced before its day, or a window still ahead, is not the opening day
    assert not same_window_opening(cbs, posted, date(2026, 12, 4))
    assert not same_window_opening("Texas school choice program opens applications next week for families", posted,
                                   date(2026, 12, 8))
    assert not same_window_opening("TCU opens early decision applications", posted, date(2026, 12, 8))

    tz = timezone(timedelta(hours=-6))
    now = datetime(2026, 12, 9, 6, 41, tzinfo=tz)
    state = State(settings.state_path)
    state.data = {"posted": {"c367b724c78830bb": {"at": datetime(2026, 12, 4, 10, 5, tzinfo=tz).isoformat(), "title": posted,
                                                  "category": "community", "scope": "texas", "kind": "rss"}}}
    state.save()
    story = Story(id="dee97de2c25f9a04", source="CBS News Texas", source_kind="rss", title=cbs,
                  url="https://www.cbsnews.com/texas/news/texas-education-freedom-accounts-school-choice-2027-28-applications/",
                  summary="Siblings of current participants will get first priority. A growing number of Texas families are "
                          "turning to taxpayer-funded education accounts to help pay for private school and homeschooling.",
                  category_hint="community", published=datetime(2026, 12, 8, 22, 25, tzinfo=tz), extra={"scope": "texas"})
    report = pipeline.run(settings, now=now.astimezone(timezone.utc), stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert ("dee97de2c25f9a04", f"same news already posted: {posted[:60]}") in [(s.id, r) for s, r in report.skipped]


def test_render_654_a_team_getting_destroyed_in_the_first_half_is_the_game_still_on(settings, now):
    """Dec 8, render 654: WFAA's "Pack it up. The Cowboys are getting destroyed in Seattle." ("It's been an embarrassing first half
    for the Dallas Cowboys on Monday Night Football"), filed at 9 p.m. during the game, was drafted at 10:55 the next morning as a
    sports text card, three and a half hours after the final ("Seahawks dominate Cowboys 36-10") went out."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, in_game_update
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Pack it up. The Cowboys are getting destroyed in Seattle."
    lead = "It's been an embarrassing first half for the Dallas Cowboys on Monday Night Football."
    assert in_game_update(title, lead)
    assert in_game_update(title)                                       # a home team "getting destroyed" is a game still on
    assert in_game_update("Cowboys vs. Seahawks: Monday Night Football", lead)
    assert in_game_update("Mavericks can't buy a bucket in Denver", "It has been a nightmare second half for the Mavericks.")
    # a season's first half, a recap that tells the halves, and a building "getting destroyed" are not a game in progress
    assert not in_game_update("Mavericks at the All-Star break", "It's been a strong first half of the season for the Mavericks.")
    assert not in_game_update("Seahawks dominate Cowboys 36-10", "The Cowboys had an embarrassing first half. Seattle won 36-10.")
    assert not in_game_update("Fort Worth's historic hotel is getting destroyed by neglect", "")
    assert not in_game_update("Post Malone to headline Cowboys Thanksgiving halftime show", "")

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="e14ac6e5560d726d", source="WFAA Sports", source_kind="rss", title=title, summary=lead,
                  url="https://www.wfaa.com/article/sports/nfl/cowboys/pack-it-up-cowboys-getting-destroyed-in-seattle/287-12d6ee15",
                  published=now - timedelta(hours=2), category_hint="sports", extra={"scope": "local"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "an in-game score update: the final is the post"


def test_render_656_a_speech_filed_before_it_was_given_waits_for_what_was_said(settings, now):
    """Dec 8, render 656: KXAN's "Abbott delivers remarks on border response amid wait for federal reimbursement" was drafted
    for 11:56 with a caption that said only that he "will deliver remarks at an Operation Lone Star (OLS) task force meeting
    east of San Antonio", nothing of what he said or of the reimbursement."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    lead = ("HALLETTSVILLE, Texas (Nexstar) -- Greg Abbott, in one of his last public appearances as governor of Texas, will "
            "deliver remarks at an Operation Lone Star (OLS) task force meeting east of San Antonio. Abbott launched OLS in "
            "March 2021 in response to a surge of migrants crossing the southern border during the Biden Administration.")
    story = Story(id="9758f9608c6f1bea", source="KXAN Austin", source_kind="rss",
                  title="Abbott delivers remarks on border response amid wait for federal reimbursement", summary=lead,
                  url="https://www.kxan.com/news/texas/abbott-delivers-remarks-on-border-response-amid-wait-for-federal-reimbursement/",
                  published=now - timedelta(minutes=20), category_hint="politics", extra={"scope": "texas"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a speech filed before it was given: the news is what is said"
    # the outlet's update, with what was said, comes through
    said = Story(id="9758f9608c6f1bea", source="KXAN Austin", source_kind="rss", title=story.title, url=story.url,
                 summary=("HALLETTSVILLE, Texas (Nexstar) -- Gov. Greg Abbott said Tuesday that Texas is still waiting on $11 "
                          "billion in federal reimbursement for Operation Lone Star."),
                 published=now - timedelta(minutes=20), category_hint="politics", extra={"scope": "texas"})
    _, dropped = filter_stories([said], settings, State(settings.state_path), now)
    assert not any(reason == "a speech filed before it was given: the news is what is said" for _, reason in dropped)


def test_render_659_a_writers_named_feature_is_a_column(settings, now):
    """Dec 8, render 659: CBS Sports' "Trotter's Trends: Unpacking the eight remaining undefeated teams from Texas and LSU to
    Houston and High Point" was drafted for 14:11 as a Texas sports text card on "Texas" and "Houston", its caption in the
    writer's voice ("Travis Steele's boys", "a look into the crystal ball"). A writer's named feature is a column."""
    from datetime import timedelta
    from ftworthtv.filters import column_label, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Trotter's Trends: Unpacking the eight remaining undefeated teams from Texas and LSU to Houston and High Point"
    story = Story(id="406cd93266706fa1", source="CBS Sports", source_kind="rss", title=title,
                  summary=("Digging into the secret sauces behind the eight undefeated teams left in college basketball, plus a look "
                           "into the crystal ball of how long the streaks will last. Only eight unblemished teams remain."),
                  url=("https://www.cbssports.com/college-basketball/news/"
                       "remaining-undefeated-teams-houston-texas-lsu-vanderbilt-indiana-high-point/"),
                  published=now - timedelta(minutes=10), category_hint="sports", extra={"scope": "texas"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a column", dropped
    for t in ("Snyder's Soapbox: MLB says a salary cap is about the fans, but we can barely afford to get in the gate",
              "Karabell's notebook: Was Paul George this season's biggest draft-day steal?",
              "An Agent's Take: Deshaun Watson's expensive exit from his Cleveland Browns contract",
              "Tom Fornelli's CFP Vibe Check: Big Ten bloodbath leaves league on brink as Big 12 surges",
              "Kiper's Big Board: Ranking the top 25 NFL draft prospects",
              "Reid's midseason NFL mock draft: 32 prospect landing spots, four QBs and one big trade"):
        assert column_label(t), t
    for t in ("Fort Worth's housing trends: prices fall for a third month", "TCU's Sonny Dykes: 'We have to be better'",
              "Trump's picks: who would lead the Pentagon", "Texas' new laws: what changes Jan. 1",
              "Women's Feast Week guide: Silva leads TCU to 10-0 start",
              "Parker's State of the City: Fort Worth mayor lays out 2027 plans"):
        assert not column_label(t), t


def test_render_659_a_call_to_vote_in_a_contest_is_not_news(settings, now):
    """Dec 8, render 659: WFAA's "North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote." was
    drafted for 13:46 as a sports text card; the caption ended "Fans can vote online through Dec. 20." and could not say whose
    mascots Biscuit the Bulldog and Buzzy the Hornet are. How to vote in an election stays news."""
    from datetime import timedelta
    from ftworthtv.filters import contest_vote_call, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="07eea7ad25d9bee5", source="WFAA Sports", source_kind="rss",
                  title="North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote.",
                  summary=("North Texas mascots, including Biscuit the Bulldog and Buzzy the Hornet, vie for top honors in the "
                           "2026 Mascot Awards. Fans can vote online through Dec. 20."),
                  url="https://www.wfaa.com/article/sports/2026-mascot-awards-vote/287-a3ad8af9-c9e8-4b4b-8ebe-158db78b80c9",
                  published=now - timedelta(minutes=10), category_hint="sports", extra={"scope": "dfw"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a call to vote in a contest, not news", dropped
    assert contest_vote_call("Photo of the Month poll: Vote for the best viewer photo of November")
    assert not contest_vote_call("Tarrant County runoff: Here's how to vote")
    assert not contest_vote_call("Early voting opens Nov. 30 for Tarrant Appraisal District runoff election")
    assert not contest_vote_call("Fort Worth bond election: How to vote and where")
    assert not contest_vote_call("Fort Worth council votes to approve budget")


def test_render_661_a_speech_still_to_come_in_the_headline_is_the_schedule_too(settings, now):
    """Dec 8, render 661: two hours after render 656 the same KXAN page came back as "LIVE: Abbott to deliver remarks on border
    response amid wait for federal reimbursement", over the same lead ("... will deliver remarks at an Operation Lone Star (OLS)
    task force meeting east of San Antonio"), and was drafted for 14:51 with Abbott's portrait."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, remarks_not_yet_given
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    lead = ("HALLETTSVILLE, Texas (Nexstar) -- Greg Abbott, in one of his last public appearances as governor of Texas, will "
            "deliver remarks at an Operation Lone Star (OLS) task force meeting east of San Antonio. Abbott launched OLS in "
            "March 2021 in response to a surge of migrants crossing the southern border during the Biden Administration.")
    url = "https://www.kxan.com/news/texas/abbott-delivers-remarks-on-border-response-amid-wait-for-federal-reimbursement/"
    title = "LIVE: Abbott to deliver remarks on border response amid wait for federal reimbursement"
    story = Story(id="9758f9608c6f1bea", source="KXAN Austin", source_kind="rss", title=title, summary=lead, url=url,
                  published=now - timedelta(minutes=30), extra={"scope": "texas"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a speech filed before it was given: the news is what is said", dropped
    # the page updated with what was said comes through; a speech announced with no lead about it is not this rule's
    assert not remarks_not_yet_given(title, "HALLETTSVILLE, Texas (Nexstar) -- Gov. Greg Abbott said Tuesday that Texas is "
                                            "still waiting on $11 billion in federal reimbursement for Operation Lone Star.")
    assert remarks_not_yet_given("Parker to speak on Fort Worth's budget at noon", "Mayor Mattie Parker will speak at noon.")
    assert not remarks_not_yet_given("Parker says Fort Worth budget is balanced", "Mayor Mattie Parker will speak at noon.")


def test_render_675_a_photo_caption_is_not_the_story_summary():
    """Dec 8, render 675: NBC 5's items carry their photo's caption (media:description inside media:content) ahead of their
    own description; feedparser made the caption the summary, and "Jerry Jones insists that Brian Schottenheimer will finish
    the season for the fading Cowboys" was skipped as a headline with nothing under it."""
    from datetime import datetime, timezone
    from ftworthtv.sources.rss import drop_photo_captions, parse_feed
    caption = ('<media:description type="html"><![CDATA[<p>Dallas Cowboys head coach Brian Schottenheimer speaks to reporters '
               'following an NFL football game against the Seattle Seahawks, in Seattle, Monday, Dec. 7, 2026. (AP Photo/Lindsey '
               'Wasson)</p>\n]]></media:description>')
    description = ('<description>\n<![CDATA[\n<p>Jerry Jones is getting more agitated with questions about the future of Dallas '
                   'Cowboys coach Brian Schottenheimer.</p>\n<p>The Dallas owner and general manager, a bit edgy in the moments '
                   'after a 36-10 loss to Seattle, was more reflective on his radio show Tuesday morning, about 10 hours after the '
                   'effective squashing of what was left of the Cowboys&#8217; fading playoff hopes.</p>\n]]></description>')
    item = ('<item >\n<title>Jerry Jones insists that Brian Schottenheimer will finish the season for the fading Cowboys</title>\n'
            '<link>https://www.nbcdfw.com/news/sports/blue-star/jerry-jones-brian-schottenheimer-season-cowboys/4115636/</link>\n'
            '<guid isPermaLink="false">4115636</guid>\n<pubDate>Tue, 08 Dec 2026 18:52:24 +0000</pubDate>\n'
            '<media:content url="https://media.nbcdfw.com/2026/12/AP26342169954565.jpg" medium="image" type="image/jpeg">\n'
            '<media:title type="html"><![CDATA[Cowboys Seahawks Football]]></media:title>\n' + caption + '\n'
            '<media:credit>AP Photo/Lindsey Wasson</media:credit>\n</media:content>\n'
            '<excerpt><![CDATA[The Dallas Cowboys next play against the Los Angeles Rams on Dec. 20.]]></excerpt>\n'
            + description + '\n</item>')
    feed = ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">'
            f'<channel><title>NBC 5 Dallas-Fort Worth</title>\n{item}\n</channel></rss>')
    now = datetime(2026, 12, 9, 3, 12, tzinfo=timezone.utc)
    for body in (feed, feed.encode("utf-8")):
        [story] = rss.parse_feed({"name": "NBC 5 DFW"}, body, now)
        assert story.summary.startswith("Jerry Jones is getting more agitated with questions about the future"), story.summary
        assert "AP Photo" not in story.summary and "speaks to reporters" not in story.summary
    # an item with no description of its own keeps the media:description, the only text it has
    bare = feed.replace(description, "")
    assert caption in drop_photo_captions(bare)
    assert drop_photo_captions(bare.encode("utf-8")) == bare.encode("utf-8")
    assert parse_feed is rss.parse_feed


def test_render_748_a_release_that_leads_with_its_brokers_is_theirs(settings, now):
    """Dec 11, render 748: the Fort Worth Business Press's "Howdy, Fort Worth! Howdy Honey Brings Its Coffee and Bakery Concept to
    North Main" opened "Fort Worth, TEXAS – LanCarte Commercial's Laurie Carter and Brittany Doyle, CCIM, have facilitated a
    1,143-square-foot seven-year lease for Howdy Honey ..." and quoted a broker: the brokerage's release, drafted as food news
    with its dateline and its brokers' credentials for a caption."""
    from datetime import timedelta
    from ftworthtv.filters import brokerage_release, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    from ftworthtv.writer import _sentences
    title = "Howdy, Fort Worth! Howdy Honey Brings Its Coffee and Bakery Concept to North Main"
    body = ("Fort Worth, TEXAS – LanCarte Commercial’s Laurie Carter and Brittany Doyle, CCIM, have facilitated a 1,143-square-foot "
            "seven-year lease for Howdy Honey at 1500 N. Main St., Suite 115, in Fort Worth, bringing the coffee shop and "
            "micro-bakery to a new market. First established in downtown Grapevine, Howdy Honey is known for its handcrafted "
            "coffee, house-made syrups and fresh sourdough baked daily. “Howdy Honey is a great addition to the North Main Street "
            "corridor,” said Brittany Doyle, CCIM, of LanCarte Commercial.")
    assert brokerage_release(title, body)
    # the tenant's own news that names its broker later, and a city's or a company's own deal, stay
    assert not brokerage_release("Howdy Honey to open second coffee shop on North Main in Fort Worth",
                                 "Howdy Honey will open its second shop at 1500 N. Main St. LanCarte Commercial represented the tenant.")
    assert not brokerage_release("Fort Worth sells old City Hall annex to developer",
                                 "The city has negotiated a sale of the old City Hall annex to a developer for $15 million.")
    assert not brokerage_release("Alcon signs lease for new Fort Worth headquarters",
                                 "Alcon has negotiated a lease for 200,000 square feet at Clearfork, the company said.")
    # the release's "Fort Worth, TEXAS –" dateline is no part of a sentence
    assert _sentences(body)[0].startswith("LanCarte Commercial’s Laurie Carter")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="a8730cc267aba8c6", source="Fort Worth Business Press", source_kind="rss", title=title, summary=body,
                  url="https://fortworthbusiness.com/business/howdy-fort-worth-howdy-honey-brings-its-coffee-and-bakery-concept-to-north-main/",
                  published=now - timedelta(hours=1), category_hint="business", always_relevant=True, weight=0.5,
                  image_policy="none", extra={"scope": "local", "feed_title": "The Business Press"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a broker's release about a deal it brokered (reads like an ad)"


def test_render_781_one_business_opening_or_closing_in_another_city_is_that_citys_news(settings, now):
    """Dec 12, render 781: WFAA's "Popular Irving-based Dominican restaurant to close its doors" (food, dfw) waited in the queue the
    morning its video, "Doña Maria's final chapter in North Texas", was skipped as not Fort Worth news. One business opening,
    closing or moving in another city is that city's news; a chain's news across the region and a business on our side stay."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, other_city_business
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Popular Irving-based Dominican restaurant to close its doors"
    assert other_city_business(title)
    for t in ("Houston Vietnamese restaurant thanks community as it prepares to shut down after 37 years",
              "‘Our story does not end here’ | Houston Filipino café closes after costly building upgrade requirement",
              "Dallas bakery opens second location in Bishop Arts", "Plano's oldest bookstore says goodbye after 50 years"):
        assert other_city_business(t), t
    for t in ("Hot dog chain Portillo's closes 2 DFW restaurants", "Dallas restaurant opens Fort Worth location on Magnolia",
              "Historic Fort Worth Public Market reopens after 30 years", "Irving police investigate shooting outside restaurant",
              "Dallas Cowboys open practice to fans", "H-E-B to open its first store in Arlington",
              "Fire destroys Dallas restaurant overnight"):
        assert not other_city_business(t), t
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="c1ba82e58a280d67", source="WFAA", source_kind="rss", title=title, summary="",
                  url="https://www.wfaa.com/article/news/local/irving-dominican-restaurant-closing/287-0000",
                  published=now - timedelta(hours=1), weight=0.6, image_policy="none",
                  extra={"scope": "dfw", "feed_title": "WFAA"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "one business opening or closing in another city, not Fort Worth or regional news"


def test_render_782_an_outlets_call_to_vote_in_its_own_awards_is_its_promotion(settings, now):
    """Dec 12, render 782: Fort Worth Weekly's "The Music Awards Ballot for 2026 is Now Live!" ("Complete your online ballot by
    New Year's Eve. Here at the Weekly, winter means Music Awards season! ...") was drafted as culture news with another awards
    show's stage: an outlet's call to vote in its own awards or readers' poll is its promotion, not news. The winners are news,
    and an election's ballot names no awards or favorites."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, own_awards_ballot
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "The Music Awards Ballot for 2026 is Now Live!"
    summary = ("Complete your online ballot by New Year’s Eve. Here at the Weekly, winter means Music Awards season! During the "
               "November voting phase, we asked you to nominate your favorites in various categories, and you did not disappoint. "
               "Along with your top choices, we added a few of our critics’ picks, and now it’s time to make your final selections "
               "by Thu, Dec 31 at midnight.")
    assert own_awards_ballot(title, summary) and own_awards_ballot(title)
    for t, s in (("Voting is open for Best of Fort Worth 2026", "Cast your votes in 90 categories."),
                 ("Readers' Choice 2026: vote for your favorite barbecue joint", ""),
                 ("Pick the People's Choice winner of the Fort Worth Food + Wine Festival", "Vote now through Sunday.")):
        assert own_awards_ballot(t, s), t
    # the winners, an election's ballot and a poll of voters are news
    for t, s in (("Here are the winners of the 2026 Fort Worth Weekly Music Awards", "Voting closes Dec. 31; the ballot was live "
                                                                                     "for a month."),
                 ("Early voting is now open in Tarrant County's runoff", "Voters can cast your ballot at any of 40 sites; the two "
                                                                         "party nominees meet Saturday."),
                 ("North Texas voters head back to the polls Saturday", "Polls are open from 7 a.m. to 7 p.m."),
                 ("Poll: Fort Worth residents split on the bond", "Voting ends Tuesday for the bond election."),
                 ("Leon Bridges up for Grammy Awards", "The Fort Worth singer earned two nominations.")):
        assert not own_awards_ballot(t, s), t
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="58cf1ab3dce09a53", source="Fort Worth Weekly", source_kind="rss", title=title, summary=summary,
                  url="https://www.fwweekly.com/2026/12/11/the-music-awards-ballot-for-2026-is-now-live/",
                  published=now - timedelta(hours=1), weight=0.7, image_policy="search", always_relevant=True,
                  extra={"scope": "local", "feed_title": "Fort Worth Weekly", "national": False,
                         "feed_tags": ["Crosstown Sounds", "Music Awards", "817", "arlington", "band", "bands", "fort worth",
                                       "FWWMAF26", "local", "music", "music awards"]})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "an outlet's call to vote in its own awards or readers' poll: its promotion, not news"


def test_render_849_a_broker_that_represented_both_sides_is_an_ad_and_its_town_is_no_subject(settings, now):
    """Dec 14, render 849: the Fort Worth Business Press's "LanCarte Commercial Completes 105-Acre Land Sale in Cleburne Amid
    Growing Industrial Investment" was LanCarte's own release ("Sarah LanCarte, Finn Wilson and Riley Dean, represented both
    the buyer and seller in the transaction"), drafted as business news; and "Cleburne" was searched as its subject and found
    a felt banner of Cleburne's Business and Professional Women's Club."""
    from datetime import timedelta
    from ftworthtv.filters import brokerage_release, filter_stories
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.subject import _is_place, plan_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "LanCarte Commercial Completes 105-Acre Land Sale in Cleburne Amid Growing Industrial Investment"
    body = ("Cleburne, TEXAS –December 2026 – LanCarte Commercial has completed the sale of approximately 105 acres located at "
            "3856 Windmill Rd just off the Chisholm Trail in Cleburne, Texas. Sarah LanCarte, Finn Wilson and Riley Dean, "
            "represented both the buyer and seller in the transaction. Plans for the property include approximately 1 million "
            "square feet of industrial development, representing another significant investment in Cleburne’s expanding "
            "industrial market.")
    assert brokerage_release(title, body)
    assert brokerage_release("LanCarte Commercial closes industrial lease in Burleson",
                             "LanCarte Commercial's Riley Dean represented both parties.")
    assert brokerage_release("LanCarte Commercial closes industrial lease in Burleson",
                             "LanCarte Commercial represented both buyer and seller.")
    # a deal story that credits no broker, or another firm's brokers, stays news
    assert not brokerage_release(title, "Plans for the property include approximately 1 million square feet of development.")
    assert not brokerage_release("Hillwood Completes Sale of Alliance Warehouse", "CBRE represented both the buyer and seller.")
    assert not brokerage_release("Burnett Plaza sells to Dallas investor", "CBRE represented both the buyer and the seller.")
    assert not brokerage_release("LanCarte Commercial completes land sale in Cleburne", "The deal represented both a gain and a loss.")

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="e531b6ecc849af6c", source="Fort Worth Business Press", source_kind="rss", title=title, summary=body,
                  url="https://fortworthbusiness.com/featured/lancarte-commercial-completes-105-acre-land-sale-in-cleburne-amid-"
                      "growing-industrial-investment/",
                  published=now - timedelta(hours=1), category_hint="business", always_relevant=True, weight=0.5,
                  image_policy="none", extra={"scope": "local", "feed_title": "The Business Press"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a broker's release about a deal it brokered (reads like an ad)"

    # the town is where the story happens, never its photo's subject, and Fort Worth's police cars, fire trucks and city
    # hall never stand in for its own
    assert "Cleburne" not in plan_subject(title, body, "business").search_names
    for town in ("Cleburne", "Granbury", "Mineral Wells", "Decatur", "Waxahachie", "Midlothian", "Stephenville", "Glen Rose",
                 "Springtown", "Willow Park", "Haltom City", "Richland Hills", "Kennedale", "Everman", "Pantego"):
        assert _is_place(town), town
    assert not _is_place("LanCarte Commercial")
    head = "Cleburne police arrest man after chase on Main Street"
    assert "police" not in topics_for(head, "crime", "local", title=head)
    head = "Granbury firefighters battle house fire overnight"
    assert "fire" not in topics_for(head, "breaking", "local", title=head)
    head = "Cleburne city council approves new budget"
    assert "city-hall" not in topics_for(head, "politics", "local", title=head)
    head = "Fort Worth police arrest man after chase on Main Street"            # Fort Worth's own keep their pictures
    assert "police" in topics_for(head, "crime", "local", title=head)


def test_render_884_an_update_still_to_come_is_the_schedule_not_the_news(settings):
    """Dec 15, render 884: WFAA's YouTube "Today: Fort Worth police to provide an update on police shooting" (up at 6:21 am, five
    views) was drafted as a link for 8:08, four days after NBC 5's post on the Dec 11 shooting at the Camp Bowie Boulevard
    clinic: it said only that an update was coming."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import filter_stories, update_not_yet_given
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2026, 12, 15, 12, 42, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Today: Fort Worth police to provide an update on police shooting"
    lead = "Today: Fort Worth police to provide an update on the police shooting that killed a man in a mental health facility."
    video = Story(id="d40ed23c479e9cb5", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=IzuOXOUw7_k",
                  published=now - timedelta(minutes=21), title=title, summary=lead,
                  extra={"video_id": "IzuOXOUw7_k", "channel": "WFAA", "handle": "@WFAA8", "views": 5, "feed_title": "WFAA",
                         "scope": "local"})
    kept, dropped = filter_stories([video], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "an update still to come: the update itself is the news", dropped
    assert update_not_yet_given(title, lead)
    assert update_not_yet_given("TCU to hold news conference introducing new coach", "")          # no lead: the headline
    assert update_not_yet_given("Fort Worth ISD to give update on school closures",
                                "Fort Worth ISD is expected to give an update on its school closure plan Tuesday.")
    # the update given, or a lead with news in it, is a story
    assert not update_not_yet_given("Fort Worth police give update on police shooting at mental health clinic", lead)
    assert not update_not_yet_given(title, "Police on Monday identified the man killed Friday at a Camp Bowie Boulevard "
                                           "clinic. Chief Eddie Garcia will provide an update at 2 p.m.")
    assert not update_not_yet_given("Fort Worth police identify man killed at mental health clinic", lead)
    assert not update_not_yet_given("Fort Worth police release bodycam video of clinic shooting",
                                    "Fort Worth police released body camera video Tuesday.")


def test_check_in_1215_the_weekly_feed_check_fails_only_on_an_enabled_feed(settings, monkeypatch, capsys):
    import argparse
    from ftworthtv import cli
    # the check had failed every Monday since Nov 24 on the same ten feeds: three switched off, seven ESPN feeds behind a bot
    # challenge that lets some runs through. Both are still tried and printed; neither fails the run
    settings.sources["rss"] = [{"name": "FOX 4 Dallas-Fort Worth", "url": "https://www.fox4news.com/rss/category/local-news"},
                               {"name": "KERA News", "url": "https://www.keranews.org/news.rss", "enabled": False},
                               {"name": "ESPN NFL", "url": "https://www.espn.com/espn/rss/nfl/news"}]

    def fetch_one(cfg, now):
        if cfg["name"] == "KERA News":
            raise ValueError("403 Client Error: Forbidden for url: https://www.kera.org/news")
        if cfg["name"] == "ESPN NFL":
            raise ValueError(rss.feed_problem(202, b"<html>challenge</html>"))
        return []
    monkeypatch.setattr(rss, "fetch_one", fetch_one)
    rows = rss.check(settings)
    assert [(r["name"], r["ok"], r["enabled"], r["blocked"]) for r in rows] == [
        ("FOX 4 Dallas-Fort Worth", True, True, False), ("KERA News", False, False, False), ("ESPN NFL", False, True, True)]
    monkeypatch.setattr(cli, "_settings", lambda args: settings)
    assert cli.cmd_sources(argparse.Namespace()) == 0
    out = capsys.readouterr().out
    assert "OFF  KERA News" in out and "BLOCKED ESPN NFL" in out and "1/3 feeds OK, 1 switched off, 1 behind a bot challenge" in out
    assert "Fix or delete" not in out
    # an enabled feed that is gone fails the run, as the check is for
    settings.sources["rss"].append({"name": "Fort Worth Report", "url": "https://fortworthreport.org/feed/"})
    real = fetch_one

    def gone(cfg, now):
        if cfg["name"] == "Fort Worth Report":
            raise ValueError("404 Client Error: Not Found for url: https://fortworthreport.org/feed/")
        return real(cfg, now)
    monkeypatch.setattr(rss, "fetch_one", gone)
    assert cli.cmd_sources(argparse.Namespace()) == 1
    out = capsys.readouterr().out
    assert "FAIL Fort Worth Report" in out and "Fix or delete failing entries" in out


def test_render_893_a_company_profile_of_its_catalog_and_clients_is_an_ad_and_a_client_team_is_no_sports(settings, now):
    """Dec 15, render 893: the City of Arlington's "Local Business Leverages Arlington EDC Programs for Continued Growth" was
    drafted for 1:08 with the company's catalog for a caption ("providing a wide range of rental products ... Their offerings
    include dumpsters, portable restrooms, temporary and sound fencing ...") and filed as sports for the Texas Rangers on its
    client list."""
    from datetime import timedelta
    from ftworthtv.filters import company_pitch, filter_stories, infer_category
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Local Business Leverages Arlington EDC Programs for Continued Growth"
    body = ("Stay informed with this twice-weekly e-newsletter sent right to your inbox. For Leonard and Barbara Oldums, owners "
            "of Arlington-based Industrial Solutions Company, business success comes in many forms. Beyond providing quality "
            "products and services, they value building relationships and investing in their community. For 15 years, the "
            "Oldums have served Tarrant and Dallas counties and surrounding areas, providing a wide range of rental products for "
            "industrial and construction use. Their offerings include dumpsters, portable restrooms, temporary and sound "
            "fencing, jobsite trailers, generators, barricades, and handwashing stations. The company also distributes wholesale "
            "safety and janitorial supplies and manufactures converted disposable wipes. Industrial Solutions Company serves a "
            "range of clientele, including the Texas Rangers, City of Arlington, DFW Airport, Live! by Loews and Texas…")
    assert company_pitch(title, body)
    assert company_pitch("Meet the family behind Cowtown Rentals",
                         "The shop offers a full range of party rentals. Its clients include the Fort Worth Zoo and TCU.")
    assert company_pitch("Small business spotlight: Panther City Supply",
                         "Its products include safety vests and gloves, and its customers include Bell Textron.")
    # one passing description of a company's line of work is a news story's, and it stays
    assert not company_pitch(title, body.split(" Their offerings")[0].replace("quality products and services", "work"))
    assert not company_pitch("Lockheed Martin to add 1,000 jobs at Fort Worth plant",
                             "The plant builds the F-35, and its customers include the U.S. Air Force and 19 other nations.")
    assert not company_pitch("New taqueria opens on Magnolia Avenue",
                             "The restaurant offers a wide variety of tacos, from barbacoa to al pastor, and opens at 7 a.m.")
    assert not company_pitch("Fort Worth hardware store closes after 70 years",
                             "Customers lined up Saturday to say goodbye to the store's longtime owners.")

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="779773a20d8cb4c4", source="City of Arlington", source_kind="rss", title=title, summary=body,
                  url="https://www.arlingtontx.gov/News-Articles/2026/December/Local-Business-Leverages-Arlington-EDC-Programs-for-"
                      "Continued-Growth",
                  published=now - timedelta(hours=1), category_hint="community", official=True, always_relevant=True,
                  weight=1.0, image_policy="source_image",
                  image_url="https://www.arlingtontx.gov/files/assets/city/v/1/news/2026/december/articles-oldums-2026-12-15.jpg",
                  image_credit="Photo: City of Arlington", extra={"scope": "local"})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a company profile that lists what it sells and to whom (reads like an ad)"

    # a team on a company's client list is its customer: the story is the company's, never sports
    assert infer_category(story) != "sports"
    news = Story(id="x", source="Fort Worth Report", source_kind="rss", title="Arlington uniform maker expands into a new plant",
                 summary="The company's clients include the Texas Rangers and the Dallas Cowboys. It will hire 80 workers.",
                 url="https://fortworthreport.org/x", published=now, category_hint="business")
    assert infer_category(news) == "business"
    game = Story(id="y", source="Fort Worth Report", source_kind="rss", title="Texas Rangers beat Astros in Arlington",
                 summary="The Texas Rangers won 5-3 on Tuesday night.", url="https://fortworthreport.org/y", published=now)
    assert infer_category(game) == "sports"


def test_render_958_another_version_waits_for_the_one_held_for_a_retry(settings, now, tmp_path):
    """Dec 17, render 958: FOX 4's "Mansfield ISD approves plan to consolidate campuses amid $20M shortfall" was drafted while
    the Fort Worth Report's "2 schools will close as Mansfield ISD addresses budget, enrollment issues" (the same board vote,
    with the district's own photo of its buses) waited out a retry for a sharper card, and WFAA's version waited in the pool
    behind it. The version the session held for a retry keeps its place until the retry comes back; a writer's failure holds
    nothing back, and the version held first is never held behind a later one."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import same_district_plan
    from ftworthtv.models import Story
    from ftworthtv.pipeline import RETRY_HOURS, run
    from ftworthtv.state import State
    held_at = datetime(2026, 12, 17, 15, 18, tzinfo=timezone.utc)
    report_title = "2 schools will close as Mansfield ISD addresses budget, enrollment issues"
    fox = "Mansfield ISD approves plan to consolidate campuses amid $20M shortfall"
    state = State(settings.state_path)
    state.mark_tried("fwr", report_title, "retry: the card was drawn from the feed's 300-pixel copy of the article's photo",
                     held_at)
    state.mark_tried("nopic", "Fort Worth ISD to close 3 schools next year", "no picture of the subject that we may use",
                     held_at)
    state.save()

    def match(a, b):
        return same_district_plan(a, "", b)
    assert state.pending_retry_like(fox, held_at + timedelta(minutes=30), RETRY_HOURS, match) == report_title
    assert state.pending_retry_like(fox, held_at + timedelta(hours=RETRY_HOURS, minutes=1), RETRY_HOURS, match) is None
    # a writer's failure (no picture we may use) holds no other version back
    assert state.pending_retry_like("Fort Worth ISD approves plan to close 3 schools", held_at + timedelta(minutes=30),
                                    RETRY_HOURS, match) is None
    # the version held first keeps its place: FOX 4's, held after it, does not hold the Report's back
    state.mark_tried("fox", fox, "retry: the same board vote as the Fort Worth Report's", held_at + timedelta(minutes=30))
    assert state.pending_retry_like(report_title, held_at + timedelta(hours=2, minutes=24), RETRY_HOURS, match,
                                    story_id="fwr") is None
    assert state.pending_retry_like(fox, held_at + timedelta(minutes=45), RETRY_HOURS, match, story_id="fox") == report_title
    # in a run, WFAA's version waits for the Report's retry
    wfaa = Story(id="wfaa", source="WFAA", source_kind="rss",
                 url="https://www.wfaa.com/article/news/education/mansfield-isd-approves-plan-to-consolidate-schools/287-1",
                 published=held_at - timedelta(hours=10), title="Mansfield ISD approves plan to consolidate schools",
                 summary="Mansfield ISD trustees approved a plan Tuesday night to consolidate campuses in Mansfield.")
    report = run(settings, now=held_at + timedelta(minutes=40), stories=[wfaa], publisher_name="dryrun")
    assert any(s.id == "wfaa" and r.startswith("the same news as a draft held for a retry") for s, r in report.skipped), \
        (report.skipped, report.dropped)


def test_render_1139_a_wire_story_the_feed_dated_by_its_last_edit_takes_its_pages_date(monkeypatch):
    """Dec 22, render 1139: WFAA's feed carried the AP's "Stars' Mikko Rantanen goes on injured reserve after taking a puck
    to the left hand" at 7:21 am Tuesday, its last edit; its page says it was published at 8:14 pm Sunday ("og:article:
    published_time" 02:14 UTC Monday, the JSON-LD "datePublished": "8:14 PM CST December 20, 2026"). An AP story takes its
    page's date when the feed's is hours later; a local newsroom's update keeps the feed's."""
    from datetime import datetime, timezone, timedelta
    from ftworthtv.models import Story
    from ftworthtv.sources import article
    from ftworthtv import pipeline, session
    html = ('<html><head><meta property="og:title" content="Stars\' Mikko Rantanen goes on injured reserve"/>'
            '<meta property="og:article:published_time" content="2026-12-21T02:14:06Z"/></head><body></body></html>')
    assert article.parse_article(html, "https://www.wfaa.com/a")["published"] == datetime(2026, 12, 21, 2, 14, 6, tzinfo=timezone.utc)
    ld = '<html><head></head><body><script>{"datePublished":"8:14 PM CST December 20, 2026"}</script></body></html>'
    assert article.parse_article(ld, "https://www.wfaa.com/b")["published"] == datetime(2026, 12, 21, 2, 14, tzinfo=timezone.utc)

    feed_date = datetime(2026, 12, 22, 13, 21, 32, tzinfo=timezone.utc)
    page_date = datetime(2026, 12, 21, 2, 14, 6, tzinfo=timezone.utc)
    title = "Stars' Mikko Rantanen goes on injured reserve after taking a puck to the left hand"
    lead = ("WINNIPEG, Manitoba (AP) — Mikko Rantanen could be out long term after the Dallas Stars put the Finnish forward on "
            "injured reserve. Rantanen took a puck to the left hand off a stick from teammate Wyatt Johnston on Saturday night.")

    def page(published):
        return lambda url: {"title": title, "description": "Mikko Rantanen could be out long term.", "summary": lead,
                            "published": published}

    def story(tags=("stars", "syndication", "associatedpress", "sports", "nhl")):
        return Story(id="r", source="WFAA Sports", source_kind="rss", url="https://www.wfaa.com/article/sports/nhl/stars/r/616-1",
                     title=title, published=feed_date, extra={"feed_tags": list(tags), "scope": "dfw"},
                     summary="Mikko Rantanen could be out long term after the Dallas Stars put the Finnish forward on injured "
                             "reserve. Rantanen took a puck to the left hand off a stick from...")

    monkeypatch.setattr(article, "fetch_article", page(page_date))
    s = article.enrich_summary(story())
    assert s.published == page_date and s.extra.get("feed_redated") == feed_date.isoformat()
    # the AP dateline alone marks the wire story
    s = article.enrich_summary(story(tags=("sports",)))
    assert s.published == page_date
    # a local newsroom's story the feed dates by its update keeps the feed's date
    monkeypatch.setattr(article, "fetch_article", lambda url: {**page(page_date)(url), "summary": lead.replace(" (AP) —", " —")})
    s = article.enrich_summary(story(tags=("sports",)))
    assert s.published == feed_date and not s.extra.get("feed_redated")
    # a wire story edited within hours of going up keeps the feed's date
    monkeypatch.setattr(article, "fetch_article", page(feed_date - timedelta(hours=2)))
    s = article.enrich_summary(story())
    assert s.published == feed_date and not s.extra.get("feed_redated")
    assert pipeline.REDATED_TOO_OLD in session.WRITER_RETRY_REASONS


def test_render_1143_a_page_unedited_since_the_night_before_is_a_resend_not_news(monkeypatch):
    """Dec 22, render 1143: ESPN's feed carried the AP's "Texas State drops 65 points on Western Michigan in Potato Bowl rout"
    at 8:47 am Tuesday and it was drafted for 10:40 am as a text card; the page says "datePublished" and "dateModified"
    5:31 pm Monday (the dateline "BOISE, Idaho --", printed without "(AP)"). A page last edited hours before the date the feed
    gives it was re-sent, not updated: its own date counts, and the result was a day late by 10:40."""
    from datetime import datetime, timezone, timedelta
    from ftworthtv.filters import late_result
    from ftworthtv.models import Story
    from ftworthtv.sources import article
    ld = ('<html><head></head><body><script>{"datePublished":"2026-12-21T23:31:18Z","dateModified":"2026-12-21T23:31:18Z"}'
          '</script></body></html>')
    info = article.parse_article(ld, "https://www.espn.com/a")
    assert info["published"] == info["modified"] == datetime(2026, 12, 21, 23, 31, 18, tzinfo=timezone.utc)
    meta = '<html><head><meta property="article:modified_time" content="2026-12-22T09:00:00-06:00"/></head><body></body></html>'
    assert article.parse_article(meta, "https://x/b")["modified"] == datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)

    feed_date = datetime(2026, 12, 22, 14, 47, 11, tzinfo=timezone.utc)
    page_date = datetime(2026, 12, 21, 23, 31, 18, tzinfo=timezone.utc)
    title = "Texas State drops 65 points on Western Michigan in Potato Bowl rout"
    lead = ("BOISE, Idaho -- Torrance Burgess Jr. ran for 174 yards and four touchdowns, Brad Jackson accounted for 272 yards and "
            "two scores, and Texas State rolled to a 65-17 victory over Western Michigan on Monday in the Famous Idaho Potato "
            "Bowl at Albertsons Stadium. Texas State (8-5) moves to 4-0 in bowl games.")

    def page(modified):
        return lambda url: {"title": title, "description": "Texas State rolled to a 65-17 victory over Western Michigan on "
                            "Monday in the Famous Idaho Potato Bowl at Albertsons Stadium.", "summary": lead,
                            "published": page_date, "modified": modified}

    def story():
        return Story(id="t", source="ESPN College Football", source_kind="rss", title=title, published=feed_date,
                     url="https://www.espn.com/college-football/story/_/id/50852413/texas-state-drops-65-points-wmu-potato-bowl-rout",
                     summary="Texas State rolled to a 65-17 victory over Western Michigan on Monday in the Famous Idaho Potato "
                             "Bowl at Albertsons Stadium.", extra={"scope": "texas"})

    monkeypatch.setattr(article, "fetch_article", page(page_date))
    s = article.enrich_summary(story())
    assert s.published == page_date and s.extra.get("feed_redated") == feed_date.isoformat()
    assert late_result(s.title, s.summary, s.published, datetime(2026, 12, 22, 16, 40, tzinfo=timezone.utc))
    # a page edited within hours of the feed's date carried an update: the feed's date stands
    monkeypatch.setattr(article, "fetch_article", page(feed_date - timedelta(hours=1)))
    s = article.enrich_summary(story())
    assert s.published == feed_date and not s.extra.get("feed_redated")
    # no record of an edit, or a page time with no zone, tells nothing
    monkeypatch.setattr(article, "fetch_article", page(None))
    assert article.enrich_summary(story()).published == feed_date
    monkeypatch.setattr(article, "fetch_article", page(page_date.replace(tzinfo=None)))
    assert article.enrich_summary(story()).published == feed_date


def test_render_1498_a_second_outlets_store_fire_is_the_posted_business_fire():
    """Dec 31, render 1498: WFAA's "Pool store catches fire, sending smoke billowing in West Fort Worth" came an hour after
    CBS's "Fort Worth firefighters are battling a three-alarm fire at a pool supply company" went out. It was filed as business
    news and held only for a picture, so a retry would have posted the same fire twice: a store that catches fire is a fire
    that happened, and one business burning is the same fire whatever each outlet calls it (a company, a store)."""
    from datetime import datetime, timezone

    from ftworthtv.filters import fire_incident, infer_category, same_fire
    from ftworthtv.models import Story
    posted = "Fort Worth firefighters are battling a three-alarm fire at a pool supply company, officials say"
    title = "Pool store catches fire, sending smoke billowing in West Fort Worth"
    summary = "Thick black smoke was seen billowing from a fire that began at a Fort Worth pool supply store."
    assert same_fire(title, summary, posted)
    assert same_fire(title, summary, posted.replace("three-alarm", "two-alarm"))
    # a business of another trade is another fire, and another city's store is another store
    assert not same_fire("Fire damages auto parts store in west Fort Worth",
                         "Crews put out a fire at an auto parts store on Thursday.", posted)
    assert not same_fire("Pool store catches fire in Arlington",
                         "Smoke rose from a pool supply store in Arlington on Thursday.", posted)
    # a hurt firefighter or a cause is news of its own
    assert not same_fire("Firefighter injured battling pool store fire in west Fort Worth", "", posted)
    # a name with no trade in it ("a Fort Worth business") says nothing about which business
    assert not same_fire("Smoke pours from a Fort Worth business", "Crews were called to a Fort Worth business.", posted)

    # the store fire is a fire that happened: breaking news, not a business story waiting for a picture
    assert fire_incident(title)
    assert fire_incident("Vehicle caught fire in hospital parking lot, fire department says")
    assert not fire_incident("Mavericks' offense catches fire in win over Kings")
    story = Story(id="t1498", title=title, summary=summary, url="https://www.wfaa.com/article/news/local/fort-worth-fire/287-x",
                  source="WFAA", source_kind="rss", published=datetime(2026, 12, 31, 22, 8, tzinfo=timezone.utc))
    assert infer_category(story) == "breaking"


def test_render_1499_other_outlets_big_business_fire_is_the_posted_fire(settings, tmp_path):
    """Dec 31, render 1499: twelve minutes after the page posted CBS's three-alarm fire at a pool supply company in southwest
    Fort Worth, NBC 5's "Firefighters battle large business fire in southwest Fort Worth" and CBS's own YouTube "Large fire
    breaks out in southwest Fort Worth" were both drafted. Neither names the trade, so the store-fire rule (render 1498) had
    nothing to match: a big fire at a business in the same part of the same city, hours apart, is the same fire."""
    from datetime import datetime, timezone

    from ftworthtv.filters import big_fire_post_twin, filter_stories, same_big_fire
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Fort Worth firefighters are battling a three-alarm fire at a pool supply company, officials say"
    lead = ("Fort Worth firefighters are battling a three-alarm fire at a pool supply company on the city's southwest side, "
            "Thursday afternoon.")
    nbc = "Firefighters battle large business fire in southwest Fort Worth"
    nbc_summary = "Firefighters are battling a large business fire in southwest Fort Worth on Thursday afternoon."
    assert same_big_fire(nbc, nbc_summary, posted, lead)
    assert same_big_fire("Large fire breaks out in southwest Fort Worth", "", posted, lead)
    assert same_big_fire("Large fire at Fort Worth business", "Crews are fighting a large fire at a business.", posted, lead)
    # another part of town, another kind of building, another city or another trade is another fire
    assert not same_big_fire("Large apartment fire in north Fort Worth", "Crews battled a large fire at an apartment complex.",
                             posted, lead)
    assert not same_big_fire("Large fire breaks out in north Fort Worth", "", posted, lead)
    assert not same_big_fire("Large house fire in southwest Fort Worth", "A home was destroyed.", posted, lead)
    assert not same_big_fire("Large grass fire burns in southwest Fort Worth", "", posted, lead)
    assert not same_big_fire("Large fire at Arlington warehouse", "Crews fought a large warehouse fire.", posted, lead)
    assert not same_big_fire("Large fire at tire shop in southwest Fort Worth", "A tire shop burned.", posted, lead)
    # a hurt firefighter, a cause or a chief's news is news of its own
    assert not same_big_fire("Firefighter injured in large business fire in southwest Fort Worth", "", posted, lead)
    assert not same_big_fire("Cause of large business fire in southwest Fort Worth released", "", posted, lead)
    assert not same_big_fire("Fort Worth fire chief retires after 30 years", "", posted, lead)

    entry = {"at": "2026-12-31T16:08:00-06:00", "title": posted, "lead": lead, "url": "https://example.com/fire"}
    now = datetime(2026, 12, 31, 22, 42, tzinfo=timezone.utc)
    story = Story(id="t1499", title=nbc, summary=nbc_summary, url="https://www.nbcdfw.com/news/local/fort-worth-fire/1/",
                  source="NBC 5 DFW", source_kind="rss", published=datetime(2026, 12, 31, 22, 20, tzinfo=timezone.utc))
    assert big_fire_post_twin(story, entry, now)
    # a fire told nine hours after the post is not taken for it
    later = Story(id="t1499b", title=nbc, summary=nbc_summary, url=story.url, source="NBC 5 DFW", source_kind="rss",
                  published=datetime(2027, 1, 1, 7, 20, tzinfo=timezone.utc))
    assert not big_fire_post_twin(later, entry, now)

    state = State(tmp_path / "s.json")
    state.data["posted"]["p1499"] = entry
    kept, dropped = filter_stories([story], settings, state, now)
    assert not kept and "already posted" in dropped[0][1]


def test_render_1502_a_strip_mall_fire_is_a_fire_and_the_posted_big_fire(settings, tmp_path):
    """Dec 31, render 1502: WFAA's YouTube "Hours of work ahead of responders of Fort Worth strip mall fire", a video of the
    three-alarm fire at a pool supply company the page had posted at 4:08 pm, was drafted as a text card with the library's
    parked fire truck. "strip mall fire" was no fire the headline rule knew, so the big-fire rule never set it beside the post
    and the planner took it for no happening. A mall, strip center, shopping center, store, shop or storage unit fire is a
    fire; a fire sale, fire pits, a fire alarm or drill, a shop's fire station or a store that fires its manager is not."""
    from datetime import datetime, timezone

    from ftworthtv.filters import filter_stories, fire_incident, same_big_fire
    from ftworthtv.images.subject import happened
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Hours of work ahead of responders of Fort Worth strip mall fire"
    summary = ("The now-3 alarm fire has brought out dozens of firefighters and crews to the location. Expectations are for "
               "hours more work in containing the fire.")
    assert fire_incident(title) and happened(title)
    for fire in ("Strip mall fire forces evacuation in Arlington", "Crews battle shopping center fire in Hurst",
                 "Storage unit fire damages dozens of units", "Pet shop fire kills dozens of animals"):
        assert fire_incident(fire), fire
    for not_fire in ("Furniture store fire sale ends Sunday", "Mall fire pits are the new holiday hangout",
                     "Mall fire alarm sends shoppers outside", "Store fires manager after viral video",
                     "Black Friday shop fire deals", "Coffee shop fire station opens", "Fort Worth mall fire drill planned",
                     "Shop fire extinguishers before the holidays"):
        assert not fire_incident(not_fire), not_fire

    posted = "Fort Worth firefighters are battling a three-alarm fire at a pool supply company, officials say"
    lead = ("Fort Worth firefighters are battling a three-alarm fire at a pool supply company on the city's southwest side, "
            "Thursday afternoon.")
    assert same_big_fire(title, summary, posted, lead)
    # a strip mall fire in another city is another fire
    assert not same_big_fire("Hours of work ahead of responders of Arlington strip mall fire", summary, posted, lead)

    entry = {"at": "2026-12-31T16:08:00-06:00", "title": posted, "lead": lead, "url": "https://example.com/fire"}
    now = datetime(2027, 1, 1, 0, 12, tzinfo=timezone.utc)
    story = Story(id="t1502", title=title, summary=summary, url="https://www.youtube.com/watch?v=t1502abc",
                  source="WFAA", source_kind="video", published=datetime(2027, 1, 1, 0, 3, tzinfo=timezone.utc))
    state = State(tmp_path / "s.json")
    state.data["posted"]["p1502"] = entry
    kept, dropped = filter_stories([story], settings, state, now)
    assert not kept and "already posted" in dropped[0][1], dropped

def test_render_1503_a_custom_pool_business_is_the_posted_pool_supply_company(settings, tmp_path):
    """Dec 31, render 1503: FOX 4's "Fire damages Fort Worth custom pool business showroom" ("a large fire broke out on
    Thursday afternoon at a custom pool business") was the pool supply company whose three-alarm fire the page had posted at
    4:08 pm, drafted again as a text card: "custom pool" and "pool supply" each had a word the other lacked, so the trade
    rule (render 1498) took them for two trades. What a business does with its trade is not which trade it is."""
    from datetime import datetime, timezone

    from ftworthtv.filters import filter_stories, same_big_fire, same_fire, same_fire_site
    from ftworthtv.models import Story
    from ftworthtv.state import State
    posted = "Fort Worth firefighters are battling a three-alarm fire at a pool supply company, officials say"
    lead = ("Fort Worth firefighters are battling a three-alarm fire at a pool supply company on the city's southwest side, "
            "Thursday afternoon.")
    title = "Fire damages Fort Worth custom pool business showroom"
    summary = ("Fort Worth firefighters are still monitoring hot spots after a large fire broke out on Thursday afternoon at a "
               "custom pool business. The fire department said the first call came from firefighters who saw the smoke.")
    assert same_fire_site(title, posted) and same_fire_site("a pool repair shop", posted)
    assert same_big_fire(title, summary, posted, lead) and same_fire(title, summary, posted)
    # another trade is another fire, whatever the business does with it
    for other in ("Fire damages Fort Worth tire repair shop", "Fire damages Fort Worth custom cabinet business showroom",
                  "Large fire at Fort Worth auto parts store"):
        assert not same_fire(other, "", posted), other
        assert not same_big_fire(other, "A large fire broke out on Thursday afternoon.", posted, lead), other
    assert not same_fire_site("a supply company", "a custom business")

    entry = {"at": "2026-12-31T16:08:00-06:00", "title": posted, "lead": lead, "url": "https://example.com/fire"}
    now = datetime(2027, 1, 1, 0, 42, tzinfo=timezone.utc)
    story = Story(id="t1503", title=title, summary=summary, url="https://www.fox4news.com/news/fire-t1503",
                  source="FOX 4 Dallas-Fort Worth", source_kind="rss", published=datetime(2027, 1, 1, 0, 20, tzinfo=timezone.utc))
    state = State(tmp_path / "s.json")
    state.data["posted"]["p1503"] = entry
    kept, dropped = filter_stories([story], settings, state, now)
    assert not kept and "already posted" in dropped[0][1], dropped

def test_render_1499_a_counted_year_photo_look_back_is_not_news():
    """Dec 31, render 1499: the Report's "Eyes from near and far were fixed on Arlington in 2026. Here's what they saw"
    ("here are five notable events the Arlington Report photographed this year") is a year-end photo look-back, not news.
    A count of notable events of the year in the lead is one; a count of events coming up is not."""
    from ftworthtv.filters import year_lookback
    assert year_lookback("Eyes from near and far were fixed on Arlington in 2026. Here's what they saw",
                         "From the World Cup to a milestone birthday and a school closure, here are five notable events the "
                         "Arlington Report photographed this year.", "")
    assert year_lookback("A look at the year in Tarrant County", "Here are 10 memorable moments from 2026 in Tarrant County.", "")
    assert not year_lookback("Things to do in Arlington", "Here are five notable events happening this weekend in Arlington.", "")
    assert not year_lookback("Arlington's calendar", "Here are the 10 biggest events planned for this year in Arlington.", "")
    assert not year_lookback("Fort Worth council votes on budget",
                             "The council voted 7-2. Here are the five biggest changes in the budget.", "")


def test_render_1499_a_newscast_time_stamp_is_no_video_description(settings):
    """Dec 31, render 1499: CBS Texas's YouTube "Large fire breaks out in southwest Fort Worth" came with the description
    "REPORTED AT 4 P.M. | DEC. 31, 2026" and nothing else, and was drafted as a text card whose whole caption was that stamp.
    A description made only of when a report aired says nothing: no text card from it, and no stamp line in a link share."""
    from datetime import datetime, timezone

    from ftworthtv.filters import broadcast_slug_only
    from ftworthtv.models import Story
    from ftworthtv.pipeline import video_as_text_card
    from ftworthtv.writer import write_copy
    slug = "REPORTED AT 4 P.M. | DEC. 31, 2026"
    assert broadcast_slug_only(slug)
    assert broadcast_slug_only("UPDATED AT 10:15 A.M. | JAN. 2, 2027")
    assert not broadcast_slug_only("The fire was reported at 4 p.m. Thursday.")
    assert not broadcast_slug_only(f"{slug} Firefighters battled a blaze at a business.")
    assert not broadcast_slug_only("")

    def video(summary):
        return Story(id="v1499", title="Large fire breaks out in southwest Fort Worth", summary=summary,
                     url="https://www.youtube.com/watch?v=abc", source="CBS Texas", source_kind="video",
                     published=datetime(2026, 12, 31, 22, 11, tzinfo=timezone.utc), category="breaking")
    assert not video_as_text_card(video(slug))
    assert video_as_text_card(video("Firefighters are battling a large fire at a business in southwest Fort Worth."))
    copy, _ = write_copy(video(slug), settings, datetime(2026, 12, 31, 22, 42, tzinfo=timezone.utc), force_template=True)
    assert "REPORTED AT" not in copy.caption and copy.caption.startswith("WATCH: Large fire breaks out")
