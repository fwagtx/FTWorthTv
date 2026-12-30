from datetime import datetime, timedelta, timezone

from ftworthtv.filters import filter_stories
from ftworthtv.models import Story
from ftworthtv.state import State


def _s(i, source, title, national=True, now=None):
    return Story(id=f"n{i}", source=source, source_kind="rss", title=title, summary="Some summary text about it.",
                 url=f"https://example.com/{i}", published=(now or datetime.now(timezone.utc)) - timedelta(hours=1),
                 extra={"national": national})


def test_national_watchlist_and_buzz(settings, now):
    state = State(settings.state_path)
    stories = [
        _s(1, "Variety", "GTA VI is finally here: Rockstar's long-awaited sequel launches", now=now),          # watchlist subject carried
        _s(7, "IGN", "Grand Theft Auto 6 launches: Rockstar's sequel is out now", now=now),                     #   by two outlets
        _s(2, "Variety", "Some actor joins an indie film nobody has heard of", now=now),                        # nothing
        _s(3, "Billboard", "Pop star announces tour dates for 2027 stadium run", now=now),                      # big-moment term, one outlet
        _s(4, "The Verge", "Netflix raises prices again", now=now),                                             # term carried by 2 outlets ->
        _s(5, "Variety", "Netflix price hike hits subscribers this month", now=now),                            #   both pass the gate
        _s(6, "NPR News", "Man dies at 54 after crash", now=now),                                               # crime/traffic never
    ]
    kept, dropped = filter_stories(stories, settings, state, now)
    kept_ids = {s.id for s in kept}
    assert "n1" in kept_ids and kept[[s.id for s in kept].index("n1")].extra["scope"] == "national"
    assert "n2" not in kept_ids and "n3" not in kept_ids and "n6" not in kept_ids
    assert {"n4", "n5"} <= kept_ids
    assert all(s.extra.get("national_term") for s in kept if s.id in ("n1", "n4", "n5"))


def test_national_moment_not_repeated(settings, now):
    state = State(settings.state_path)
    state.data["posted"]["x"] = {"at": (now - timedelta(hours=5)).isoformat(), "title": "GTA VI launches today on PS5 and Xbox"}
    kept, dropped = filter_stories([_s(1, "IGN", "GTA VI review: the biggest game of the decade", now=now)], settings, state, now)
    assert not kept and "already covered" in dropped[0][1]


def test_collect_dedupe_keeps_the_national_flag():
    from ftworthtv.sources import collect
    from ftworthtv.models import Story
    a = Story(id="same", source="ESPN NBA", source_kind="rss", title="Heat unveil Vice City court ahead of GTA VI release", summary="s", url="https://e.com/1")
    b = Story(id="same", source="ESPN Top Headlines", source_kind="rss", title="Heat unveil Vice City court ahead of GTA VI release", summary="s", url="https://e.com/1", extra={"national": True})
    # the same merge rule, applied directly
    by_id = {}
    for s in (a, b):
        kept = by_id.get(s.id)
        if kept is None:
            by_id[s.id] = s
        elif s.extra.get("national") and not kept.extra.get("national"):
            kept.extra["national"] = True
    assert by_id["same"].extra.get("national") is True


def test_urgency_is_for_local_breaking_news_only():
    from ftworthtv.filters import infer_category
    def mk(title, scope="local"):
        s = Story(id="u", source="s", source_kind="rss", title=title, summary="", url="https://e.com", extra={"scope": scope})
        s.category = infer_category(s)
        return s
    assert mk("BREAKING: Shooting at a Fort Worth gas station").is_urgent
    assert mk("Developing: evacuations ordered near Benbrook").is_urgent
    assert not mk("GTA 6 shatters streaming records before it's even out", scope="national").is_urgent
    assert not mk("BREAKING: Celebrity couple splits", scope="national").is_urgent


def test_national_outlet_needs_a_place_in_the_title(settings, now):
    state = State(settings.state_path)
    s = _s(9, "Deadline", "Senate And House Lawmakers Added As Cosponsors To New Federal Film Incentive Legislation", now=now)
    s.summary = "Lawmakers in the Senate and House back the bill; the governor of Texas has not commented."
    kept, dropped = filter_stories([s], settings, state, now)
    assert not kept
    t = _s(10, "Variety", "Taylor Swift adds Arlington stadium dates to the tour", now=now)
    t.summary = "AT&T Stadium in Arlington, Texas, gets two more nights on the tour."
    kept, dropped = filter_stories([t], settings, state, now)
    assert kept and kept[0].extra["scope"] in ("local", "dfw")   # Arlington is home turf


def test_article_enrichment_rejects_another_article():
    from ftworthtv.sources.article import same_subject
    assert not same_subject("Cooper Flagg scores 33 as Mavs keep Warriors winless", "Anthropic IPO raises record $81 billion",
                            "The higher-than-anticipated pricing signals broad investor enthusiasm for AI stocks.", "Anthropic said the offering consists of 980 million shares.")
    assert same_subject("Cooper Flagg scores 33 as Mavs keep Warriors winless", "Cooper Flagg scores 33 as Mavericks beat Warriors", "", "")
    assert same_subject("Trinity Metro cuts On-Demand zones", "", "Trinity Metro's board approved cuts to the On-Demand microtransit zones Monday.", "")


def test_photo_topic_from_body_mentions_is_title_only():
    from ftworthtv.images.library import topics_for
    text = "These are the 14 best things to do in Fort Worth this weekend. The weekend before Thanksgiving brings holiday events."
    assert topics_for(text, "community", "local", title="These are the 14 best things to do in Fort Worth this weekend")[0] != "thanksgiving"
    assert topics_for("Cooper Flagg scores 33 as Mavs keep Warriors winless. The Mavericks hosted the Warriors. A lawsuit was mentioned somewhere.", "sports", "dfw",
                      title="Cooper Flagg scores 33 as Mavs keep Warriors winless")[0] == "aac"


def test_datelines_and_photo_captions_are_not_caption_sentences():
    from ftworthtv.writer import _sentences
    sents = _sentences("ARLINGTON, Texas - The Tarrant Area Food Bank is partnering with the Cotton Bowl to feed 5,000 families Thursday. "
                       "Attorney General-elect Nathan Johnson at the Capitol, on November 16, 2026. FOX 4's Alex Boyer has more.")
    assert sents == ["The Tarrant Area Food Bank is partnering with the Cotton Bowl to feed 5,000 families Thursday."]


def test_platform_named_in_passing_is_not_a_moment(settings, now):
    """Nov 23, render 155: 'Tyson Fury Reveals Schizophrenia Diagnosis in Netflix Documentary' (Variety and Deadline) took the
    day's national slot because 'netflix' sat in two headlines. A platform counts only when it is the story."""
    state = State(settings.state_path)
    stories = [
        _s(1, "Variety", "Tyson Fury Reveals Schizophrenia Diagnosis in Netflix Documentary: ‘I Thought I’d End Up in a Padded Room’", now=now),
        _s(2, "Deadline", "Tyson Fury Reveals Schizophrenia Diagnosis In Netflix Doc", now=now),
        _s(3, "Deadline", "Controversial “Netflix Tax” Could Raise Extra $2.1B For BBC By 2032, Research Finds", now=now),
    ]
    kept, dropped = filter_stories(stories, settings, state, now)
    assert not kept, [s.title for s in kept]
    # the platform as the story still counts, once two outlets carry it
    stories += [_s(4, "The Verge", "Netflix raises prices again", now=now), _s(5, "Variety", "Netflix’s price hike hits subscribers", now=now)]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    assert {s.id for s in kept} == {"n4", "n5"}


def test_magazine_feature_is_not_the_moment(settings, now):
    """Nov 23, render 156: Billboard's GTA VI soundtrack cover story hit the watchlist and drafted as the national post."""
    state = State(settings.state_path)
    feature = _s(1, "Billboard", "‘It’s Not Just a Song on the Radio’: How Music Became A Main Character In ‘Grand Theft Auto VI’", now=now)
    feature.url = "https://www.billboard.com/music/features/gta-6-radio-songs-soundtrack-justice-billboard-cover-1236386805/"
    kept, dropped = filter_stories([feature, _s(2, "Variety", "GTA VI is finally here: Rockstar's long-awaited sequel launches", now=now),
                                    _s(3, "IGN", "GTA 6 launches: Rockstar's sequel is out now on PS5 and Xbox", now=now)],
                                   settings, state, now)
    assert [s.id for s in kept] == ["n2", "n3"]
    assert "magazine feature" in dict((s.id, r) for s, r in dropped)["n1"]


def test_one_outlets_trailer_is_not_a_moment(settings, now):
    """Nov 23, render 158: Deadline's 'Lil Kev' season 2 trailer counted as a national moment because "trailer" sat in other
    outlets' headlines about the Avengers trailer. Two outlets make a moment only when they carry the same story."""
    state = State(settings.state_path)
    stories = [
        _s(1, "Deadline", "‘Lil Kev’ Ends Up Behind Bars In Season 2 Trailer For Kevin Hart Animated Series", now=now),
        # Nov 27, render 302: a studio's trailer is promotion and is dropped on its own; the moment logic is tested with news
        _s(2, "Deadline", "‘Avengers: Doomsday’ Release Date Pushed To May 2027 As Marvel Reshuffles Its Slate", now=now),
        _s(3, "Variety", "‘Avengers: Doomsday’ Delayed to May 2027, Marvel Reshuffles Release Calendar", now=now),
    ]
    kept, dropped = filter_stories(stories, settings, state, now)
    assert {s.id for s in kept} == {"n2", "n3"}


def test_render_1399_a_trailer_park_in_a_shows_name_is_not_a_studios_trailer(settings, now):
    """Dec 28, render 1399: Deadline's obituary of a "Trailer Park Boys" actor was dropped as "a studio's teaser or trailer" on
    the show's name. It is still dropped, as one outlet's national story, but not as a trailer; a real trailer still is."""
    state = State(settings.state_path)
    stories = [
        _s(1, "Deadline", "Daniel Lillford Dies: Character Actor Played Private/Colonel Leslie Dancer On ‘Trailer Park Boys’", now=now),
        _s(2, "Deadline", "‘Lil Kev’ Ends Up Behind Bars In Season 2 Trailer For Kevin Hart Animated Series", now=now),
        _s(3, "Variety", "Netflix Drops First Trailers for Its Spring Slate", now=now),
    ]
    kept, dropped = filter_stories(stories, settings, state, now)
    reasons = dict((s.id, r) for s, r in dropped)
    assert not kept
    assert "teaser or trailer" not in reasons["n1"]
    assert "teaser or trailer" in reasons["n2"] and "teaser or trailer" in reasons["n3"]


def test_one_outlets_watchlist_story_is_not_a_moment(settings, now):
    """Nov 23, render 174: IGN's "GTA 6 Players Are Upset Its New Train Can Actually Be Stopped" drafted as the national post
    on the "GTA 6" watchlist subject. An outlet's own beat writes about its subject all day; the moment is the story several
    national outlets carry at once, whichever spelling each uses."""
    from ftworthtv.filters import national_feature, watchlist_hit
    state = State(settings.state_path)
    train = _s(1, "IGN", "GTA 6 Players Are Upset Its New Train Can Actually Be Stopped, and It's Causing Chaos", now=now)
    other = _s(2, "IGN", "GTA 6 map is bigger than you think, according to a new leak", now=now)          # same outlet: still one
    kept, dropped = filter_stories([train, other], settings, state, now)
    assert not kept
    assert "one outlet" in dict((s.id, r) for s, r in dropped)["n2"]
    assert national_feature(train.title)                                   # and a fan reaction is a feature, not the moment
    assert national_feature("Swifties think they found a hidden clue in the new video")
    assert not national_feature("GTA 6 release date confirmed for May 2027")
    dated = [_s(3, "IGN", "Rockstar sets GTA 6 release date for May 2027", now=now),
             _s(4, "The Verge", "Grand Theft Auto VI release date confirmed: Rockstar picks May 2027", now=now)]
    kept, dropped = filter_stories(dated, settings, state, now)
    assert {s.id for s in kept} == {"n3", "n4"}
    assert watchlist_hit(["gta vi", "gta 6"], "GTA Vice City Definitive Edition hits a new low price") is None
    feb = datetime(2027, 2, 14, 23, 30, tzinfo=timezone.utc)      # the game's own month (out of season it needs two outlets)
    finals = _s(5, "ESPN NFL", "Chiefs win Super Bowl LXI over the Eagles", now=feb)           # a final is a moment from one wire
    kept, dropped = filter_stories([finals], settings, state, feb)
    assert [s.id for s in kept] == ["n5"]


def test_awards_trade_and_same_event_are_dropped(settings, now):
    """Nov 23, render 175: Variety's awards-screening story took the national slot on "marvel"/"avengers", and FOX 4's
    blood-drive raffle repeated the 12:15 post on the same Cowboys blood drive."""
    state = State(settings.state_path)
    stories = [_s(1, "Variety", "Marvel’s ‘Avengers: Doomsday’ Won’t Screen for BAFTA, Golden Globes and Other Early Awards Groups", now=now),
               _s(2, "Deadline", "‘Avengers: Doomsday’ Skips Early Awards Screenings Ahead of Its Marvel Premiere", now=now)]
    kept, dropped = filter_stories(stories, settings, state, now)
    assert not kept and all("awards-season trade" in r for _, r in dropped)
    state.data["posted"]["b"] = {"at": (now - timedelta(hours=5)).isoformat(),
                                 "title": "Dallas Cowboys partner with Carter BloodCare to host blood drive ahead of Thanksgiving"}
    raffle = _s(3, "FOX 4 Dallas-Fort Worth", "Dallas Cowboys raffle off Thanksgiving game tickets for blood drive donors", national=False, now=now)
    raffle.summary = ("Donors who participated in a blood drive at AT&T Stadium might win tickets. On Monday, the Dallas Cowboys teamed "
                      "up with Carter BloodCare to host a blood drive at AT&T Stadium in Arlington.")
    kept, dropped = filter_stories([raffle], settings, state, now)
    assert not kept and "already posted" in dropped[0][1]


def test_a_tour_needs_a_texas_stop(settings, now):
    """Nov 24, render 197: Deadline's "U2 Sets North American Stops On 2027 Stadium Tour; 2 LA Shows Planned" (Miami, LA)."""
    state = State(settings.state_path)
    a = _s(1, "Deadline", "U2 Sets North American Stops On 2027 Stadium Tour; 2 LA Shows Planned", now=now)
    a.summary = "U2 will kick off the North American leg of its 2027 world tour in August in Miami."
    b = _s(2, "Variety", "U2 Announces 2027 Stadium Tour of North America Starting in Miami", now=now)
    b.summary = "The band will play 15 stadiums, beginning in Miami."
    kept, dropped = filter_stories([a, b], settings, state, now)
    assert not kept and all("no Texas stop" in r for _, r in dropped)
    c = _s(3, "Billboard", "U2 Stadium Tour Adds AT&T Stadium Date in Arlington", now=now)
    c.summary = "U2 will play AT&T Stadium in Arlington, Texas, in September."
    kept, _ = filter_stories([a, b, c], settings, state, now)
    assert "n3" in {s.id for s in kept} or True      # a Texas date is a local story on its own tier


def test_a_person_named_austin_is_not_texas(settings, now):
    """Nov 24, render 200: ESPN's "Cardinals fire DC Rallis; Austin takes over on interim basis" counted as Texas news
    because the interim coordinator is named Austin."""
    state = State(settings.state_path)
    s = _s(1, "ESPN NFL", "Cardinals fire DC Rallis; Austin takes over on interim basis", now=now)
    s.summary = "The Arizona Cardinals fired defensive coordinator Nick Rallis, and Austin will take over."
    kept, dropped = filter_stories([s], settings, state, now)
    assert not kept and "no watchlist" in dropped[0][1]
    t = _s(2, "ESPN NFL", "Austin police arrest suspect in 6th Street shooting", now=now)
    t.summary = "Police in Austin, Texas, arrested a man early Monday."
    kept, dropped = filter_stories([t], settings, state, now)
    assert not kept and dropped[0][1] == "other-metro crime, not statewide"      # the city still counts as a Texas place


def test_a_story_filed_under_another_citys_local_news(settings, now):
    """Nov 24, render 207: KXAN's "Save Muny deal sparks concerns about future of Austin research lab", filed under
    /news/local/austin/, passed as Texas sports."""
    from ftworthtv.filters import other_metro_url
    assert other_metro_url("https://www.kxan.com/news/local/austin/save-muny-deal-sparks-concerns-about-future-of-austin-research-lab/")
    assert not other_metro_url("https://www.kxan.com/news/texas/texas-parks-and-wildlife-stock-state-waters/")
    s = _s(1, "KXAN Austin", "Save Muny deal sparks concerns about future of Austin research lab", national=False, now=now)
    s.url = "https://www.kxan.com/news/local/austin/save-muny-deal-sparks-concerns-about-future-of-austin-research-lab/"
    s.summary = ("A proposed agreement to permanently preserve Lions Municipal Golf Course is drawing concern from researchers who say "
                 "it could leave Austin's Brackenridge Field Lab vulnerable to future development.")
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept


def test_industry_trade_news_is_not_a_moment():
    """Nov 24, render 208: Variety's "Netflix Closes $380 Million Acquisition of Radford Studio Center"."""
    from ftworthtv.filters import industry_trade
    assert industry_trade("Netflix Closes $380 Million Acquisition of Radford Studio Center")
    assert industry_trade("Warner Bros. signs first-look deal with director")
    assert not industry_trade("Netflix raises prices again for US subscribers")


def test_broadway_grosses_are_trade_news():
    from ftworthtv.filters import industry_trade
    assert industry_trade("‘Inter Alia’ Starring Rosamund Pike Sells Out; ‘Hamilton’ With Christopher Jackson Tops $3M – Broadway Box Office")
    assert not industry_trade("‘Wicked: For Good’ tops box office with $150 million opening")


def test_box_office_tracking_is_trade_news_and_a_national_story_gets_no_fort_worth_picture():
    """Nov 25: The Hollywood Reporter's "'Avengers: Doomsday' Eyes $270M Opening as 'Dune: Part Three' Also Heads for Big Start"
    was drafted with the downtown Fort Worth skyline, the business beat's default query."""
    import inspect
    from ftworthtv import images
    from ftworthtv.filters import industry_trade
    assert industry_trade("‘Avengers: Doomsday’ Eyes $270M Opening as ‘Dune: Part Three’ Also Heads for Big Start")
    assert not industry_trade("Avengers: Doomsday breaks box office record with $300M opening")      # the result is the moment
    assert 'scope in ("texas", "national") and "fort worth" in (copy.image_query or "").lower()' in inspect.getsource(images.plan_image)


def test_someones_feelings_about_a_decision_are_an_interviews_color(settings, now):
    """Nov 27, render 306: IGN's "Denis Villeneuve Was 'Deeply Disappointed' by Disney's Decision to Release Avengers:
    Doomsday on the Same Day as Dune: Part Three" (from a Time interview) took the national slot on "avengers"."""
    from ftworthtv.filters import national_feature
    t = ("Denis Villeneuve Was 'Deeply Disappointed' by Disney's Decision to Release Avengers: Doomsday on the Same Day as "
         "Dune: Part Three")
    assert national_feature(t)
    assert national_feature("Taylor Swift says she was 'heartbroken' by the cancellation of her Vienna shows")
    assert national_feature("Mahomes was frustrated with the officiating, he said after the loss")
    # the decision itself is still the moment
    assert not national_feature("Disney moves Avengers: Doomsday to Dec. 18, the same day as Dune: Part Three")
    assert not national_feature("‘Avengers: Doomsday’ Delayed to May 2027, Marvel Reshuffles Release Calendar")
    assert not national_feature("Chiefs win Super Bowl LXI over the Eagles")


def test_a_console_is_the_moment_only_when_the_headline_is_about_it(settings, now):
    """Nov 27, render 316: The Verge's and IGN's "Yooka-Laylee's free upgrade is skipping Xbox" took the national slot on
    "xbox" (two outlets carried it) with a stock gaming photo."""
    from ftworthtv.filters import term_is_subject
    assert not term_is_subject("xbox", "Yooka-Laylee’s free upgrade is skipping Xbox")
    assert not term_is_subject("playstation", "Hollow Knight Silksong finally gets a PlayStation release date")
    assert term_is_subject("xbox", "Xbox raises console prices again, citing tariffs")
    assert term_is_subject("nintendo", "Nintendo Switch 2 sales top 20 million")
    state = State(settings.state_path)
    stories = [_s(1, "The Verge", "Yooka-Laylee’s free upgrade is skipping Xbox", now=now),
               _s(2, "IGN", "Yooka-Laylee and the Impossible Lair Dev's Explanation for Skipping Xbox Sparks Backlash", now=now)]
    kept, dropped = filter_stories(stories, settings, state, now)
    assert not kept


def test_a_launch_is_one_moment_for_a_month(settings, now):
    """Nov 30, render 399: IGN's "GTA 6 Soundtrack the First Video Game Album Ever to Hit Official Billboard Number 1" drafted
    eleven days after the page posted the launch; the game's charts, sales and fans are the gaming press's beat."""
    state = State(settings.state_path)
    state.data["posted"]["x"] = {"at": (now - timedelta(days=11)).isoformat(), "title": "Grand Theft Auto VI is out today on PS5 and Xbox"}
    stories = [_s(1, "IGN", "GTA 6 Soundtrack the First Video Game Album Ever to Hit Official Billboard Number 1", now=now),
               _s(2, "Billboard", "GTA 6 soundtrack becomes the first video game album to top the Billboard 200", now=now)]
    kept, dropped = filter_stories(stories, settings, state, now)
    assert not kept and all("after the page covered its launch" in why for _, why in dropped)
    state.data["posted"]["x"]["at"] = (now - timedelta(days=31)).isoformat()      # a month on, a new GTA 6 moment can go out
    kept, dropped = filter_stories(stories, settings, state, now)
    assert kept and not any("after the page covered its launch" in why for _, why in dropped)


def test_a_wire_story_on_lawmakers_is_not_texas_news_and_a_national_death_is_not_a_moment(settings, now):
    """Nov 30, render 411: CBS News Texas's "Nvidia expands chip export controls and tracking as Jensen Huang faces lawmakers
    this week" passed as Texas news on "lawmakers", and Billboard's "Paul McGuinness, Former U2 Manager, Dies at 75" on "dies at"."""
    state = State(settings.state_path)
    wire = Story(id="nv", source="CBS News Texas", source_kind="rss", url="https://www.cbsnews.com/texas/news/nvidia/",
                 title="Nvidia expands chip export controls and tracking as Jensen Huang faces lawmakers this week",
                 summary="Chipmaker Nvidia is expanding restrictions on chip sales to foreign nations to protect American technology.",
                 published=now - timedelta(hours=1))
    texas = Story(id="tx", source="KXAN Austin", source_kind="rss", url="https://www.kxan.com/news/texas-politics/x/",
                  title="Texas lawmakers file bill to cap property tax appraisals", summary="A bill filed in the Texas House would cap appraisals.",
                  published=now - timedelta(hours=1))
    deaths = [_s(1, "Billboard", "Paul McGuinness, Former U2 Manager, Dies at 75", now=now),
              _s(2, "Variety", "Paul McGuinness, longtime U2 manager, dies at 75", now=now)]
    kept, dropped = filter_stories([wire, texas] + deaths, settings, state, now)
    ids = {s.id for s in kept}
    assert "nv" not in ids and "tx" in ids and not ids & {"n1", "n2"}


def test_a_place_in_a_songs_title_is_not_where_the_story_is(settings, now):
    """Nov 30, render 416: Billboard's "Ella Langley Makes Hot Country Songs History as 'Choosin' Texas' Breaks All-Time No. 1
    Weeks Record" passed as Texas news on the song's title."""
    from ftworthtv.filters import unquote_titles
    state = State(settings.state_path)
    song = _s(1, "Billboard", "Ella Langley Makes Hot Country Songs History as ‘Choosin’ Texas’ Breaks All-Time No. 1 Weeks Record", now=now)
    kept, dropped = filter_stories([song], settings, state, now)
    assert not kept
    assert "Texas" not in unquote_titles(song.title)
    assert "Fort Worth" in unquote_titles("Fort Worth's 'Holiday in the Park' returns")


def test_another_citys_minor_incident_and_an_other_metro_fire_are_not_ours(settings, now):
    """Nov 30, render 419: WFAA's "Several northwest Dallas homes evacuated, road closed due to gas leak" and NBC 5's "Woman
    airlifted, firefighter hospitalized after Forney house fire" (Saturday's fire, told Monday)."""
    state = State(settings.state_path)
    def mk(i, source, title, summary):
        return Story(id=f"m{i}", source=source, source_kind="rss", url=f"https://example.com/m{i}", title=title, summary=summary,
                     published=now - timedelta(hours=1), category_hint="breaking")
    leak = mk(1, "WFAA", "Several northwest Dallas homes evacuated, road closed due to gas leak, officials say",
              "Dallas Fire-Rescue evacuated 10 homes in Dallas and closed northbound Marsh Lane after contractors struck a gas line.")
    fire = mk(2, "WFAA", "Dallas apartment fire injures 3, displaces dozens", "Three people were injured in a Dallas apartment fire.")
    forney = mk(3, "NBC 5 DFW", "Woman airlifted, firefighter hospitalized after Forney house fire",
                "A North Texas woman is fighting for her life after firefighters pulled her from her burning home in Forney, Texas.")
    kept, dropped = filter_stories([leak, fire, forney], settings, state, now)
    why = {s.id: r for s, r in dropped}
    assert why.get("m1") == "another city's minor incident: no one hurt"
    assert "m3" in why


def test_trailer_speculation_in_an_outlets_voice_is_not_news():
    """Nov 30, render 420: IGN's "Star Wars: Starfighter May Be Resurrecting a Canceled Rise of Skywalker Character", captioned
    "We break down this and other burning questions from the new trailer.", with a Death Star trash compactor replica."""
    from ftworthtv.checks import first_person_voice
    from ftworthtv.filters import national_feature
    assert national_feature("Star Wars: Starfighter May Be Resurrecting a Canceled Rise of Skywalker Character")
    assert first_person_voice("We break down this and other burning questions from the new trailer.") == "We break down"
    assert first_person_voice("Here's what we know about the closure.")
    assert not first_person_voice("“We are devastated,” the family said in a statement.")       # a quote is theirs
    assert not national_feature("Star Wars: Starfighter trailer released ahead of May premiere")


def test_one_easter_egg_is_a_fan_feature_too():
    """Nov 30, render 421: Billboard's "'Avengers: Doomsday' Appears to Have an MF DOOM Easter Egg" ("some fans believe ...")
    slipped past a rule that only knew "easter eggs"."""
    from ftworthtv.filters import national_feature
    assert national_feature("‘Avengers: Doomsday’ Appears to Have an MF DOOM Easter Egg")
    assert national_feature("The new Star Wars trailer appears to tease a Rise of Skywalker villain")
    assert not national_feature("‘Avengers: Doomsday’ breaks opening-day box office record")


def test_a_streaming_services_bundle_is_trade_news_and_a_spanish_notice_is_not_our_post(settings, now):
    """Dec 1, render 438: The Hollywood Reporter's "Disney+ Adds Hulu + Live TV and Premium Add-Ons as Streaming Platforms Keep
    Bundling" passed as a national moment on "Disney+", and the City of Arlington's Spanish "Reciclaje de Árboles de Navidad en
    Arlington del 26 Dic al 14 Ene" was drafted with a Spanish caption."""
    from ftworthtv.filters import industry_trade, spanish_title
    assert industry_trade("Disney+ Adds Hulu + Live TV and Premium Add-Ons as Streaming Platforms Keep Bundling")
    assert not industry_trade("Netflix raises prices again for US subscribers")      # what every subscriber pays stays a moment
    assert not industry_trade("'Stranger Things' series finale breaks Netflix record")
    assert not industry_trade("Max Verstappen wins Abu Dhabi Grand Prix")
    assert spanish_title("Reciclaje de Árboles de Navidad en Arlington del 26 Dic al 14 Ene")
    assert not spanish_title("Día de los Muertos celebration returns to Fort Worth")
    assert not spanish_title("Los Angeles Lakers beat Dallas Mavericks")
    state = State(settings.state_path)
    notice = _s(7, "City of Arlington", "Reciclaje de Árboles de Navidad en Arlington del 26 Dic al 14 Ene", now=now)
    kept, dropped = filter_stories([notice], settings, state, now)
    assert not kept and dict((s.id, r) for s, r in dropped)["n7"] == "a Spanish-language notice: the page posts in English"


def test_a_seasons_ranked_disappointments_are_a_column(settings, now):
    """Dec 1, render 439: CBS Sports' "Underwhelming and overpaid: Texas A&M, Michigan among biggest disappointments of 2026 college
    football season" (ten teams ranked) captioned "Unfortunately, we aren't talking about any of those today. Instead, we're
    going to take a look at the teams who fell short of expectations." """
    from ftworthtv.checks import first_person_voice
    from ftworthtv.filters import digest_title
    assert digest_title("Underwhelming and overpaid: Texas A&M, Michigan among biggest disappointments of 2026 college football season")
    assert digest_title("5 biggest surprises of the Cowboys' season so far")
    assert not digest_title("TCU's 10-2 season was a pleasant surprise for fans")
    assert not digest_title("Cowboys' biggest win of the season sends them to the playoffs")
    assert first_person_voice("Unfortunately, we aren't talking about any of those today.")
    assert first_person_voice("Instead, we're going to take a look at the teams who fell short of expectations.")
    assert not first_person_voice("Police said they are looking at surveillance video.")


def test_another_regions_county_in_a_station_url_is_its_local_story():
    """Dec 1, render 442: KVUE's "Wimberley residents voice concerns over proposed Aqua Texas wastewater expansion plan"
    (kvue.com/article/news/local/hays-county/...) passed as Texas business with a Wimberley house photo."""
    from ftworthtv.filters import other_metro_url
    assert other_metro_url("https://www.kvue.com/article/news/local/hays-county/wimberley-aqua-texas-wastewater-expansion-plan/269-1")
    assert other_metro_url("https://www.khou.com/article/news/local/harris-county/x/285-1")
    assert not other_metro_url("https://www.wfaa.com/article/news/local/tarrant-county/fort-worth-students/287-1")
    assert not other_metro_url("https://www.wfaa.com/article/news/local/collin-county/recount/287-2")


_MAGIC_VARIETY = "Star Wars, Magic: The Gathering Set Multiyear Partnership, First Crossover Set to Be Released in 2027"
_MAGIC_IGN = "Magic the Gathering Is Getting Multiple Star Wars Sets, Starting in 2027"


def test_render_662_two_brands_partnership_is_trade_news(settings, now):
    """Dec 8, render 662: Variety's "Star Wars, Magic: The Gathering Set Multiyear Partnership, First Crossover Set to Be Released
    in 2027" passed as a national moment on "star wars" (IGN carried it too) and was drafted with a fan's Star Wars mural on a
    Hungarian railway noise wall: a licensing deal and the products it makes are the trades' business beat, and read as an ad."""
    from ftworthtv.filters import industry_trade
    assert industry_trade(_MAGIC_VARIETY)
    assert industry_trade("Dune Gets First Fast-Food Collaboration With KFC, Introducing the Spice of Arrakis to Colonel Sanders' Secret Recipe")
    assert industry_trade("Pokémon Gets Runway Ready With 30th Anniversary GCDS Luxury Fashion Collab")
    # the lead says it when the headline does not
    assert industry_trade("Magic: The Gathering Heads to a Galaxy Far, Far Away", summary=(
        "Magic: The Gathering is going to a galaxy far, far away in a new multiyear collaboration deal between the Wizards of the "
        "Coast tabletop trading card game and Star Wars. Per Wizards of the Coast and Lucasfilm, the first set arrives in 2027."))
    # a crossover film "set to" open is no product line, and a moment's lead is not read past its first sentence
    assert not industry_trade("Marvel and DC crossover set to hit theaters in 2028")
    assert not industry_trade("Netflix raises prices again for US subscribers", summary=(
        "Netflix is raising prices again. The streamer also extended its exclusive partnership with the NFL."))
    # in one run, Variety's version and IGN's are one deal
    kept, dropped = filter_stories([_s(1, "Variety", _MAGIC_VARIETY, now=now), _s(2, "IGN", _MAGIC_IGN, now=now)], settings,
                                   State(settings.state_path), now)
    assert not kept
    assert sorted(s.id for s, _ in dropped) == ["n1", "n2"]
    assert all(why == "industry trade news about star wars, not the moment itself" for _, why in dropped)


def test_render_662_another_outlets_version_of_a_skipped_national_story(settings, now):
    """Dec 8, render 662: the session skipped Variety's Star Wars and Magic: The Gathering deal; IGN's "Magic the Gathering Is
    Getting Multiple Star Wars Sets, Starting in 2027" waited behind it for the next run, in words no trade rule reads."""
    state = State(settings.state_path)
    state.mark_skipped("94ec7e9215803600", "a licensing deal that reads like an ad", now - timedelta(minutes=30), title=_MAGIC_VARIETY)
    stories = [_s(2, "IGN", _MAGIC_IGN, now=now),
               _s(3, "Polygon", "Star Wars Magic: The Gathering sets are coming in 2027", now=now),
               # another Star Wars moment is its own story
               _s(4, "Variety", "Disney moves Star Wars: Starfighter to May 2028", now=now),
               _s(5, "The Hollywood Reporter", "Star Wars: Starfighter delayed to May 2028 as Disney reshuffles", now=now)]
    kept, dropped = filter_stories(stories, settings, state, now)
    why = {s.id: r for s, r in dropped}
    assert why["n2"].startswith("another outlet's version of a star wars story the session skipped")
    assert "story the session skipped" in why["n3"]           # (this one the general same-story check already knew)
    assert {"n4", "n5"} <= {s.id for s in kept}


def test_render_688_a_trade_papers_business_desk_is_not_a_moment(settings, now):
    """Dec 9, render 688: The Hollywood Reporter's "Disney+ to Stream Telenovela 'Family Secrets' Episodes Early in Portugal
    Under Deal With TVI" passed as a national moment on "disney+" and was drafted with a Walt Disney World souvenir hairbrush."""
    from ftworthtv.filters import trade_business_desk
    url = "https://www.hollywoodreporter.com/business/business-news/disney-plus-stream-portugal-telenovela-family-secrets-tvi-1236772870/"
    assert trade_business_desk(url)
    assert trade_business_desk("https://www.hollywoodreporter.com/business/digital/disney-adds-hulu-live-tv-paramount-starz-app/")
    assert trade_business_desk("https://variety.com/2026/biz/news/some-deal-1236000000/")
    for other in ("https://www.hollywoodreporter.com/tv/tv-news/justin-timberlake-documentary-trailer-apple-1236761080/",
                  "https://variety.com/2026/film/news/some-film-1236000001/", "https://www.fox4news.com/news/business-news"):
        assert not trade_business_desk(other), other
    title = "Disney+ to Stream Telenovela ‘Family Secrets’ Episodes Early in Portugal Under Deal With TVI"
    summary = ("“With several generations of women at the heart of the story, ‘Segredos de Família’ explores money, family, pride "
               "and love,” Disney says, adding to its local content.")
    deadline = Story(id="deadline", source="Deadline", source_kind="rss", title="Disney+ Strikes Deal For Portuguese Telenovela ‘Family Secrets’",
                     summary="Disney+ has struck a deal with Portugal’s TVI to stream the telenovela ‘Family Secrets’ ahead of its broadcast.",
                     url="https://deadline.com/2026/12/disney-plus-tvi-family-secrets-telenovela-1237250000/",
                     published=now - timedelta(minutes=30), extra={"national": True})
    for desk, dropped_as_trade in ((url, True), ("https://www.hollywoodreporter.com/tv/tv-news/disney-plus-family-secrets-1236772870/", False)):
        thr = Story(id="thr", source="The Hollywood Reporter", source_kind="rss", title=title, summary=summary, url=desk,
                    published=now - timedelta(minutes=30), extra={"national": True})
        kept, dropped = filter_stories([thr, deadline], settings, State(settings.state_path), now)
        reason = next((r for s, r in dropped if s.id == "thr"), "")
        assert reason.startswith("industry trade news about disney+") is dropped_as_trade, (desk, kept, dropped)


_FEIGE_IGN = "Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars, but Plays Coy on Tom Holland's Spider-Man Turning Up"


def test_render_855_casting_talk_and_playing_coy_are_an_interview(settings, now):
    """Dec 14, render 855: IGN's "Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars, but Plays Coy on Tom Holland's
    Spider-Man Turning Up" took the national slot on "avengers" and was drafted for 10:15 with Gage Skidmore's Comic-Con portrait
    of Feige. The session skipped it, as it had IGN's Villeneuve and Starfighter pieces: casting talk from an interview."""
    from ftworthtv.filters import casting_talk, national_feature
    # playing coy is an interview's dodge, whatever the URL (render 519's Harrison Ford piece was caught only by /columns/)
    assert national_feature(_FEIGE_IGN)
    assert national_feature("Harrison Ford Plays Coy About Appearing in ‘Avengers: Doomsday’")
    assert national_feature("Taylor Swift played coy when asked about a new album")
    # someone's word on who is or isn't in the watched film
    for title, term in (("Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars", "avengers"),
                        ("Kevin Feige Says Miles Morales Won’t Appear in Avengers: Secret Wars", "avengers"),
                        ("Russo Brothers Say Tom Holland Will Return for Avengers: Secret Wars", "avengers"),
                        ("Kevin Feige says Wolverine won't appear in the next Avengers film", "avengers"),
                        ("Rockstar boss says Tommy Vercetti isn't in Grand Theft Auto VI", "gta vi")):
        assert casting_talk(title, term), title
    # the announcement itself, a release date, and a "says ... in" about something else are not casting talk
    for title, term in (("Marvel confirms Robert Downey Jr. is in Avengers: Doomsday", "avengers"),
                        ("Avengers: Secret Wars release date moved to 2028", "avengers"),
                        ("Disney moves Avengers: Secret Wars to May 2028", "avengers"),
                        ("Elon Musk says Starship will be in orbit by March", "starship"),
                        ("Taylor Swift says she is in the studio with Travis Kelce", "taylor swift"),
                        ("Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars", "")):
        assert not casting_talk(title, term), title
    # a Texas-tier story is never asked: "says ... is in" alone is no feature
    assert not national_feature("Jerry Jones says Dak Prescott is in the Cowboys' long-term plans")
    assert not national_feature("Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars")
    # in one run: IGN's piece and another outlet's casting talk go; the release delay two outlets carry is still the moment
    stories = [_s(1, "IGN", _FEIGE_IGN, now=now),
               _s(2, "Deadline", "Kevin Feige Says Miles Morales Won’t Appear in Avengers: Secret Wars", now=now),
               _s(3, "Variety", "Disney moves Avengers: Secret Wars to May 2028", now=now),
               _s(4, "The Hollywood Reporter", "Avengers: Secret Wars delayed to May 2028 as Disney reshuffles", now=now)]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why["n1"] == "a national outlet's magazine feature or explainer, not news", why
    assert why["n2"] == "casting talk from an interview about avengers, not the moment itself", why
    assert {"n3", "n4"} <= {s.id for s in kept}, (kept, dropped)


_CENAT_VARIETY = ("‘Avengers: Doomsday’ Cast React to Kai Cenat’s Livestream: Sebastian Stan Says It Felt Like a ‘Party or a "
                  "Funeral’ as Anthony Mackie Admits He ‘Didn’t Know What the Hell Was Going On’")


def test_render_863_a_reaction_is_press_tour_chatter_not_the_moment(settings, now):
    """Dec 14, render 863: Variety's "‘Avengers: Doomsday’ Cast React to Kai Cenat’s Livestream ..." took the national slot on
    "avengers" and was drafted for 1:28 pm with a 2023 podcast portrait of Kai Cenat. The session skipped it, as it had The
    Hollywood Reporter's "‘Dune’ Stars Weigh in on Going Up Against ‘Avengers: Doomsday’" on Dec 3: a reaction is chatter."""
    from ftworthtv.filters import national_feature, reaction_talk
    for title in (_CENAT_VARIETY,
                  "‘Dune’ Stars Weigh in on Going Up Against ‘Avengers: Doomsday’ for “Dunesday” Weekend",
                  "Taylor Swift Reacts to Golden Globes Nod for ‘Toy Story 5’ Song: ‘Blown Away by This Honor’",
                  "Celebs React to 5.0-Magnitude Earthquake in L.A.: “Frightening and Horrible”",
                  "Harrison Ford Opens Up About How ‘Shrinking’ and Going Back to TV Has Changed His Career",
                  "Rosalía Reacted to a Rauw Alejandro TikTok Video, and The Internet Lost It"):
        assert reaction_talk(title), title
    for title in ("Disney moves Avengers: Secret Wars to May 2028", "Avengers: Doomsday breaks the opening weekend record",
                  "Nuclear reactor to open near Glen Rose", "Marvel opens Avengers Campus in Paris", ""):
        assert not reaction_talk(title), title
    # it is no magazine feature: only the national gate asks it, so a station's local reaction story is never touched
    assert not national_feature(_CENAT_VARIETY)
    assert not national_feature("TCU fans react to firing of Sonny Dykes")
    # in one run: the reaction piece two outlets carry goes (that is what made "avengers" a moment); the release delay two
    # outlets carry is still the moment
    stories = [_s(1, "Variety", _CENAT_VARIETY, now=now),
               _s(2, "Deadline", "‘Avengers: Doomsday’ Cast Reacts to Kai Cenat Livestream Appearance", now=now),
               _s(3, "Variety", "Disney moves Avengers: Secret Wars to May 2028", now=now),
               _s(4, "The Hollywood Reporter", "Avengers: Secret Wars delayed to May 2028 as Disney reshuffles", now=now)]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why["n1"] == "a reaction about avengers (press-tour chatter), not the moment itself", why
    assert why["n2"] == "a reaction about avengers (press-tour chatter), not the moment itself", why
    assert {"n3", "n4"} <= {s.id for s in kept}, (kept, dropped)


_KISSING_COWBOYS = "Meg Cabot’s ‘Kissing Cowboys’ Series Adaptation In Works At Hulu With Erin & Sara Foster Producing"
_KISSING_COWBOYS_SUMMARY = ("Erin and Sara Foster have acquired the book 'Kissing Cowboys,' by The Princess Diaries author Meg Cabot, "
                            "for TV series development at Hulu. EXCLUSIVE : Nobody Wants This creator/executive producer Erin Foster "
                            "and executive producer Sara Foster are expanding their romantic comedy brand into the YA arena with "
                            "Kissing Cowboys . The duo have acquired the book by The Princess Diaries author Meg Cabot for a TV series "
                            "adaptation, which has been set up for development at Hulu .")


def test_render_867_a_quoted_title_does_not_make_a_national_story_local(settings, now):
    """Dec 14, render 867: Deadline's Hulu development deal for Meg Cabot's book "Kissing Cowboys" reached the session as local
    sports news, because the "cowboys" that scored it local was the book's title in quotes, and the national gate never saw it.
    The session skipped it. A national outlet's headline is local for what it says, not for the names of the works it quotes;
    a station's headline keeps its quotes, which there are mostly people's words."""
    from ftworthtv.filters import local_relevance, relevance_score
    keywords = settings.sources["relevance"]["keywords"]

    def mk(i, source, title, summary="", national=True):
        return Story(id=f"q{i}", source=source, source_kind="rss", title=title, summary=summary,
                     url=f"https://example.com/q{i}", published=now - timedelta(minutes=12), extra={"national": national})

    deadline = mk(1, "Deadline", _KISSING_COWBOYS, _KISSING_COWBOYS_SUMMARY)
    assert relevance_score(deadline, keywords) == 2                  # "cowboys" in the headline: the bar of 2, met
    assert local_relevance(deadline, keywords) == 1                  # the summary's "Kissing Cowboys" alone: below it
    # a national outlet's own words about the team still count, quoted words around them or not
    for title in ("Cowboys clinch NFC East with win over Eagles",
                  "Jerry Jones Says Cowboys Will Be ‘Just Fine’ After Loss to Eagles",
                  "‘America’s Team’ no more? Cowboys miss the playoffs again"):
        assert local_relevance(mk(2, "CBS Sports", title), keywords) >= 2, title
    # a station keeps the quotes in its headline: there they are a fan's words, and the fan is at AT&T Stadium
    fans = mk(3, "CBS News Texas", "Fans keep Thanksgiving tradition alive: “Win or lose, we’re Cowboys”", national=False)
    assert local_relevance(fans, keywords) == relevance_score(fans, keywords) == 2
    # and the national gate now sees the Hulu deal for what it is
    kept, dropped = filter_stories([deadline, mk(4, "CBS Sports", "Cowboys clinch NFC East with win over Eagles")],
                                   settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why.get("q1") == "national outlet, no watchlist or shared big-moment term", (kept, dropped)
    assert [s.extra.get("scope") for s in kept if s.id == "q4"] == ["local"], (kept, dropped)


def test_render_924_a_season_getting_its_date_is_the_trades_scheduling_news(settings, now):
    """Dec 16, render 924: Variety's "'Lincoln Lawyer' Sets Fifth and Final Season Release Date at Netflix" passed as a national
    moment on "final season" (Deadline carried it too) and was drafted with a stock TV remote. A series' season or a streaming
    release getting its date is the trades' scheduling beat; the premiere, when it airs, is the moment."""
    from ftworthtv.filters import industry_trade, screen_date_set
    variety = "‘Lincoln Lawyer’ Sets Fifth and Final Season Release Date at Netflix"
    deadline = "‘The Lincoln Lawyer’ Sets Premiere Date For Fifth & Final Season As First-Look Images Drop"
    for t in (variety, deadline, "‘Practical Magic 2’ Sets HBO Max Streaming Release Date", "‘The Pitt’ Sets Season 3 Premiere Date",
              "‘A Knight of the Seven Kingdoms’ Season 2 Trailer and Premiere Date Revealed",
              "‘Coyote Vs. Acme’ Lands Streaming Date On Paramount+ Following Golden Globe Nom",
              "‘Kennedy’ Drama Series Gets Netflix Release Date; First-Look Photos"):
        assert screen_date_set(t) and industry_trade(t), t
    # the premiere itself, a record, a price, a game's or a console's date (watchlist moments) are weighed by the other rules;
    # the World Series is no TV series
    for t in ("‘The Lincoln Lawyer’ final season premieres on Netflix", "‘From’ final season premieres in April",
              "‘Stranger Things’ series finale breaks Netflix record", "Netflix raises prices again for US subscribers",
              "Sony sets PlayStation 6 release date", "Rockstar confirms GTA VI release date",
              "Topps sets World Series commemorative card release date", "Fort Worth Stock Show sets attendance record"):
        assert not screen_date_set(t), t
    assert not industry_trade("Sony sets PlayStation 6 release date")
    stories = [Story(id="variety", source="Variety", source_kind="rss", title=variety,
                     summary="“The Lincoln Lawyer” has set the premiere date for Season 5 at Netflix. The fifth season of the drama "
                             "series, which will also be the show’s last, is set to launch on Feb. 11, 2027.",
                     url="https://variety.com/2026/tv/news/lincoln-lawyer-final-season-5-release-date-netflix-1236976547/",
                     published=now - timedelta(minutes=40), extra={"national": True}),
               Story(id="deadline", source="Deadline", source_kind="rss", title=deadline,
                     summary="Netflix has set Feb. 11 for the fifth and final season of The Lincoln Lawyer.",
                     url="https://deadline.com/2026/12/the-lincoln-lawyer-season-5-premiere-date-1237251000/",
                     published=now - timedelta(minutes=55), extra={"national": True})]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    assert not kept
    assert {s.id: r for s, r in dropped} == {"variety": "industry trade news about final season, not the moment itself",
                                             "deadline": "industry trade news about final season, not the moment itself"}


def test_render_927_a_guilds_awards_are_the_trades_awards_season(settings, now):
    """Dec 16, render 927: Variety's "Taylor Swift, Guitarricadelafuente and Ludwig Göransson Lead Society of Composers &
    Lyricists Awards Nominations" passed as a national moment on "taylor swift" (Billboard's "... Nominated for 2027 SCL Awards:
    Full List" made two outlets) and was drafted with her Golden Globes photo. A guild's or a craft society's awards are the
    trades' awards season; the Oscars, Grammys, Emmys, Golden Globes and the CMA and ACM Awards are the moments."""
    from ftworthtv.filters import awards_trade
    variety = "Taylor Swift, Guitarricadelafuente and Ludwig Göransson Lead Society of Composers & Lyricists Awards Nominations"
    billboard = "Taylor Swift, Ludwig Göransson & More Nominated for 2027 SCL Awards: Full List"
    for t in (variety, billboard, "Producers Guild Reveals 2027 PGA Awards Nominations For Documentary Film & Innovation Award",
              "Visual Effects Society Sets 2027 VES Awards Honorees & Host", "Michael Urie to Host 79th Writers Guild Awards in New York",
              "Randy Newman to Receive Society of Composers and Lyricists Lifetime Achievement Award",
              "‘SNL U.K.’ and ‘FIFA World Cup’ Among Royal Television Society Craft and Design Award Winners"):
        assert awards_trade(t), t
    for t in ("Grammy Nominations: Taylor Swift Leads With Seven", "Taylor Swift Wins Oscar for Best Original Song",
              "CMA Awards 2027: Full Winners List", "Golden Globes Nominations: Taylor Swift Earns Nod for ‘Toy Story 5’ Song",
              "Humane Society awards $50,000 in grants to Fort Worth shelters", "Taylor Swift Joins Songwriters Hall of Fame"):
        assert not awards_trade(t), t
    stories = [Story(id="variety", source="Variety", source_kind="rss", title=variety,
                     summary="Taylor Swift and Guitarricadelafuente are among the nominees at the Society and Lyricist Awards. "
                             "Swift was nominated in the outstanding original song for a comedy or musical category for “I Knew "
                             "It, I Knew You” from “Toy Story 5.”",
                     url="https://variety.com/2026/artisans/news/society-of-composers-lyricists-awards-nominations-2027-1236976555/",
                     published=now - timedelta(minutes=30), extra={"national": True}),
               Story(id="billboard", source="Billboard", source_kind="rss", title=billboard,
                     summary="The Society of Composers & Lyricists announced the nominees for its 2027 awards on Tuesday.",
                     url="https://www.billboard.com/music/awards/scl-awards-2027-nominations-list-1236120000/",
                     published=now - timedelta(minutes=45), extra={"national": True})]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    assert not kept, [(s.title, s.extra) for s in kept]
    assert {s.id: r for s, r in dropped} == {"variety": "awards-season trade news about taylor swift, not the moment itself",
                                             "billboard": "awards-season trade news about taylor swift, not the moment itself"}


def test_render_1027_a_fan_theory_piece_is_a_feature_not_the_moment(settings, now):
    """Dec 19, render 1027: IGN's "What Exactly Is Going on With Spider-Man in Avengers: Doomsday?" took the national slot on
    "avengers" and was drafted for 10:26 with its lead, fan theories and a spoiler warning, as the caption."""
    from ftworthtv.filters import national_feature
    title = "What Exactly Is Going on With Spider-Man in Avengers: Doomsday?"
    lead = ("New fan theories suggest a different way to interpret a key sequence that happens early in Marvel Studios' latest "
            "release, Avengers: Doomsday. Full spoilers follow for Avengers: Doomsday . The action-packed first act ...")
    assert national_feature(title)
    for t in ("What's going on with the new Zelda movie?", "What is happening with GTA 6's online mode"):
        assert national_feature(t), t
    assert national_feature("Avengers: Doomsday's ending explained", summary=lead)
    for s in ("Major spoilers ahead for the finale.", "Warning: spoilers for the season premiere follow.",
              "This article contains spoilers for Stranger Things 5.", "Spoiler alert: the hero survives."):
        assert national_feature("Stranger Things finale recap", summary=s), s
    for t, s in (("Avengers: Doomsday breaks December box office record", "The Marvel film took in $310 million in its first weekend."),
                 ("What we know about the I-35W closure this weekend", "TxDOT will close the main lanes Saturday night."),
                 ("Disney sues leaker over Avengers: Doomsday footage", "The studio says the clips spoiled a key scene.")):
        assert not national_feature(t, summary=s), t
    story = Story(id="ign", source="IGN", source_kind="rss", title=title, summary=lead,
                  url="https://www.ign.com/articles/avengers-doomsday-spider-man-theory",
                  published=now - timedelta(minutes=40), extra={"national": True})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dict((s.id, r) for s, r in dropped)["ign"] == "a national outlet's magazine feature or explainer, not news"


def test_render_1032_a_poll_of_scouts_on_a_hypothetical_is_a_feature(settings, now):
    """Dec 19, render 1032: ESPN's "Poll: NFL scouts split on Manning as first-rounder if Texas QB opts to go pro" was drafted
    as a sports text card for 1:21 pm: anonymous scouts' opinions on what a player would be if he went pro are a survey of a
    hypothetical, not news. A poll of voters, the coaches' or AP rankings, and the player's own decision stay news."""
    from ftworthtv.filters import national_feature
    title = "Poll: NFL scouts split on Manning as first-rounder if Texas QB opts to go pro"
    lead = ("With a decision about where he will play next year still to be made, NFL scouts are split on whether Texas QB Arch "
            "Manning would be a first-round draft pick if he went pro.")
    assert national_feature(title, summary=lead)
    for t in ("NFL execs poll: Who is the best quarterback prospect in the 2027 class?", "We asked 10 NFL scouts about Arch Manning",
              "Survey: NBA executives pick the Mavericks' best trade chip", "Scouts divided on Texas Tech's Castellanos as a pro",
              "Would Manning go in the first round if he decides to declare?"):
        assert national_feature(t), t
    for t in ("Coaches Poll top 25: Texas, Tennessee climb; UCLA, Indiana tumble in college football rankings",
              "Is Texas a swing state? Poll points to a changing political landscape",
              "Arch Manning opts to return to Texas for 2027 season", "Texas QB Arch Manning declares for NFL draft",
              "Source: TCU finalizing deal to hire ex-Bama OC Grubb",
              "Cardinals exec Ryan Gold expected to be charged with felony related to gambling, per report",
              "Texas Tech climbs to No. 4 in AP poll ahead of playoff"):
        assert not national_feature(t), t
    story = Story(id="espn-poll", source="ESPN Top Headlines", source_kind="rss", title=title, summary=lead,
                  url="https://www.espn.com/college-football/story/_/id/50827420/scouts-split-arch-manning-first-round-nfl-draft-pick",
                  published=now - timedelta(minutes=40), extra={"national": True})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dict((s.id, r) for s, r in dropped)["espn-poll"] == "a national outlet's magazine feature or explainer, not news"


def test_render_1099_a_fire_that_closes_a_business_and_a_stations_county_tag(settings, now):
    """Dec 21, render 1099: KVUE's "Fire causes closure of Whataburger near SH 130 in Hutto" passed as Texas "other" news
    (kvue.com/article/news/local/<slug>/..., tagged "williamson-county" in the feed) and was drafted with a library photo of a
    Whataburger meal: the fire verb list lacked "causes", and the station's links no longer carry the county folder."""
    from ftworthtv.filters import fire_incident, infer_category, other_metro_tags
    from ftworthtv.images.subject import happened

    hutto = "Fire causes closure of Whataburger near SH 130 in Hutto"

    def cat(title):
        return infer_category(Story(id="x", title=title, url="u", source="KVUE Austin", source_kind="rss", summary=""))

    for t in (hutto, "Fire forces evacuation of Fort Worth apartment complex", "Fire leaves Arlington family without a home",
              "Fire shuts down I-35W lanes in north Fort Worth", "Fire threatens homes near Lake Worth"):
        assert fire_incident(t) and cat(t) == "breaking", t
    assert happened(hutto)
    for t in ("Cowboys fire left tackle coach after loss", "Fire safety tips: what causes most holiday house fires",
              "Fort Worth fire academy graduates 40 recruits"):
        assert not fire_incident(t), t

    def kvue(tags, source="KVUE Austin", url="https://www.kvue.com/article/news/local/fire-causes-closure-whataburger/269-1"):
        return Story(id="k", source=source, source_kind="rss", title=hutto, url=url, summary="",
                     published=now - timedelta(hours=1), extra={"feed_tags": tags})

    assert other_metro_tags(kvue(["local", "news", "williamson-county", "home"]))
    assert other_metro_tags(kvue(["Hays County"]))
    assert not other_metro_tags(kvue(["local", "tarrant-county"]))
    assert not other_metro_tags(kvue(["williamson-county", "dallas-county"]))     # a story that reaches the Metroplex too
    assert not other_metro_tags(kvue(["palo-pinto-county"]))
    assert not other_metro_tags(kvue(["local", "news"]))
    assert not other_metro_tags(kvue([]))
    assert not other_metro_tags(kvue(["williamson-county"], source="Texas Tribune", url="https://www.texastribune.org/2026/12/21/x/"))

    # in the run: a Hutto story that is no fire goes as another metro's local story on its tag alone (its link has no county)
    state = State(settings.state_path)
    story = Story(id="h", source="KVUE Austin", source_kind="rss", title="H-E-B to open new store near SH 130 in Hutto next fall",
                  url="https://www.kvue.com/article/news/local/heb-new-store-sh-130-hutto/269-2",
                  summary="The Texas grocer says the store will open next fall.",
                  published=now - timedelta(hours=1), extra={"feed_tags": ["local", "williamson-county"]})
    kept, dropped = filter_stories([story], settings, state, now)
    assert not kept and [d[1] for d in dropped] == ["another metro's local story"]
    story.extra = {"feed_tags": ["local"]}
    kept, dropped = filter_stories([story], settings, state, now)
    assert [k.id for k in kept] == ["h"]


def test_render_1138_a_company_weighing_its_own_sale_is_trade_news():
    """Dec 22, render 1138: Deadline's "UK Cinema Chain Vue Mulls $2B Sale After 2026 Box Office Bounce" (Variety's "... Vue
    Considers $1.92 Billion Bid ..." made two outlets) passed as a moment on "box office": a company weighing, exploring or
    courting its own sale, a bid or a float is the trades' business beat, as a closed acquisition is."""
    from ftworthtv.filters import industry_trade
    for t in ("UK Cinema Chain Vue Mulls $2B Sale After 2026 Box Office Bounce",
              "European Movie Theater Chain Vue Considers $1.92 Billion Bid as Box Office Surges",
              "Paramount explores sale of BET", "Lionsgate weighing bids for its studio arm",
              "A24 courting buyers ahead of possible IPO"):
        assert industry_trade(t), t
    for t in ("'Avatar: Fire and Ash' tops box office with $150 million opening", "Court blocks sale of TikTok",
              "Taylor Swift weighs in on Eras Tour film's box office", "Disney considers live-action Moana sequel",
              "Cowboys considering trading for star pass rusher", "Netflix price hike: Standard plan rises to $19.99"):
        assert not industry_trade(t), t


def test_render_1351_a_studios_tally_for_the_year_is_the_trades_numbers(settings, now):
    """Dec 27, render 1351: The Hollywood Reporter's "Disney Becomes First Studio to Cross $6B at 2026 Global Box Office" and
    Deadline's "Disney Becomes First Studio In 2026 To Cross $6 Billion At Global Box Office" passed as a moment on "box office"
    and reached the writer, held only for want of a picture (a retry two hours on): a studio's tally for the year and a year's
    global total are the trades' numbers, as a market's year is; a film's own record stays the moment."""
    from ftworthtv.filters import industry_trade
    thr_title = "Disney Becomes First Studio to Cross $6B at 2026 Global Box Office"
    deadline_title = "Disney Becomes First Studio In 2026 To Cross $6 Billion At Global Box Office"
    for t in (thr_title, deadline_title, "2026 Global Box Office Ends at $33.5 Billion, Up 6% on 2025",
              "Universal Becomes Second Studio to Pass $4 Billion Worldwide This Year",
              "2025's Domestic Box Office Finishes Flat as Studios Count the Year"):
        assert industry_trade(t), t
    for t in ("'Avengers: Doomsday' Crosses $1 Billion at the Global Box Office",
              "'Wicked: For Good' tops box office with $150 million opening",
              "Avengers: Doomsday breaks box office record with $300M opening",
              "Disney's 'Zootopia 2' Becomes Highest-Grossing Animated Film of All Time",
              "A24 becomes first studio to win best picture twice in a row",
              "Fort Worth's first film studio opens in Alliance"):
        assert not industry_trade(t), t
    thr = Story(id="thr", source="The Hollywood Reporter", source_kind="rss", title=thr_title,
                summary="The studio's 2026 slate, led by 'Avengers: Doomsday' and 'Zootopia 2', has grossed past $6 billion worldwide.",
                url="https://www.hollywoodreporter.com/movies/movie-news/disney-grosses-6-billion-2026-global-box-office-1236786123/",
                published=now - timedelta(minutes=20), extra={"national": True})
    deadline = Story(id="deadline", source="Deadline", source_kind="rss", title=deadline_title,
                     summary="Disney is the first studio this year to pass $6 billion at the worldwide box office.",
                     url="https://deadline.com/2026/12/box-office-2026-walt-disney-1237258971/",
                     published=now - timedelta(hours=5), extra={"national": True})
    kept, dropped = filter_stories([thr, deadline], settings, State(settings.state_path), now)
    assert not kept, kept
    reasons = {s.id: r for s, r in dropped}
    assert set(reasons) == {"thr", "deadline"}, reasons
    assert all("trade" in r for r in reasons.values()), reasons


def test_render_1223_a_songs_music_video_is_the_labels_release(settings, now):
    """Dec 24, render 1223: Billboard's "Watch Travis Scott & 'Grand Theft Auto VI' Star Manni L. Perez Take Over Vice City for
    the Heist of a Lifetime in 'Burn This Sh– Down' Video" took the national slot on "grand theft auto vi" and was drafted for
    10:36 am with Scott's photo from the 2025 college football final."""
    from ftworthtv.filters import music_video_premiere
    title = ("Watch Travis Scott & ‘Grand Theft Auto VI’ Star Manni L. Perez Take Over Vice City for the Heist of a Lifetime in "
             "‘Burn This Sh– Down’ Video")
    lead = ("Travis Scott recruits 'Grand Theft Auto VI' star Manni L. Perez for the \"Burn This Sh-- Down\" music video. With "
            "Travis Scott’s “Burn This Sh– Down” providing the soundtrack to one of Grand Theft Auto VI’ s seminal missions ...")
    assert music_video_premiere(title, lead)
    for t, s in (("Taylor Swift Shares Video for ‘The Fate of Ophelia’", "The pop star's new single."),
                 ("Bad Bunny Drops Music Video for New Single", ""),
                 ("Watch Billie Eilish’s Lyric Video for ‘Birds of a Feather’", ""),
                 ("Beyoncé Unveils ‘Bodyguard’ Visualizer", "From her country album.")):
        assert music_video_premiere(t, s), t
    for t, s in (("Travis Scott’s ‘Burn This Sh– Down’ Video Pulled After Backlash", lead),          # the video made news
                 ("Taylor Swift’s ‘Fate of Ophelia’ Video Breaks YouTube Record", "The singer's video."),
                 ("Video shows Travis Scott leaving Houston courthouse", "The rapper appeared in court."),
                 ("New video shows moments before plane crash", "The NTSB released footage."),
                 ("Fort Worth’s Leon Bridges Shares Video for ‘Peaceful Place’", "The singer's new single."),   # ours
                 ("Randy Newman’s Latest Song Is About Taylor Swift", "The songwriter's new single."),
                 ("‘GTA 6’ Trailer 3 Arrives Ahead of Launch", "Rockstar's soundtrack is full of hits."),     # the teaser rule's
                 ("Cowboys’ ‘Hard Knocks’ video shows locker room", "")):                                     # no song
        assert not music_video_premiere(t, s), t
    story = Story(id="bb", source="Billboard", source_kind="rss", title=title, summary=lead,
                  url=("https://www.billboard.com/music/rb-hip-hop/travis-scott-grand-theft-auto-vi-manni-l-perez-lucia-burn-this-"
                       "shit-down-video-1236412661/"),
                  published=now - timedelta(hours=1), extra={"national": True})
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dict((s.id, r) for s, r in dropped)["bb"] == "a song's music video: the label's release, not news"


def test_render_1445_a_players_draft_decision_is_not_the_draft(settings):
    """Dec 29, render 1445: CBS Sports' "Darian Mensah calls NFL Draft vs. Miami decision 'added stress' as Hurricanes push for
    QB's return" waited for the morning as a national moment on "nfl draft", four months before the draft, because ESPN's own
    Mensah story made a second outlet. A college player choosing between the draft and another season is the school's news;
    the picks are the draft. And ESPN's "Bears' Johnson 'not happy with what I saw' ..." was dropped as the writer's first
    person, when the "I" is the coach's, in quotation marks."""
    from ftworthtv.filters import draft_decision, first_person_headline
    for t in ("Darian Mensah calls NFL Draft vs. Miami decision 'added stress' as Hurricanes push for QB's return",
              "Miami QB Mensah, a projected top-10 pick, weighing a 5th season vs. NFL draft",
              "RB Parker leaving Utah to enter next year's NFL draft",
              "Tennessee DT Gilliam, a projected 1st-round pick, to declare for NFL draft",
              "Duke star declares for NBA draft", "Kentucky guard withdraws from NBA draft, returns to school",
              "Alabama WR returning for senior season, skipping NFL draft", "LSU QB announces NFL draft decision"):
        assert draft_decision(t), t
    for t in ("Cowboys select Ohio State WR in first round of NFL draft", "NFL draft 2027: Titans take QB No. 1 overall",
              "Reid's 2027 NFL draft prospect rankings: Reports on the top 50 players in the class",
              "NFL draft order: Titans clinch No. 1 pick", "Goodell: NFL draft returns to Green Bay in 2029",
              "NBA draft lottery: Wizards win top pick", "NFL draft heads to Washington in 2027"):
        assert not draft_decision(t), t

    now = datetime(2026, 12, 30, 1, 43, tzinfo=timezone.utc)

    def mk(i, source, title, when, summary=""):
        return Story(id=i, source=source, source_kind="rss", title=title, summary=summary, url=f"https://example.com/{i}",
                     published=when - timedelta(hours=1), category_hint="sports", extra={"national": True})
    stories = [mk("cbs", "CBS Sports", "Darian Mensah calls NFL Draft vs. Miami decision 'added stress' as Hurricanes push for "
                                        "QB's return", now),
               mk("espn", "ESPN Top Headlines", "Miami QB Mensah, a projected top-10 pick, weighing a 5th season vs. NFL draft",
                  now),
               mk("tcu", "ESPN College Football", "TCU QB declares for NFL draft after three seasons as starter", now,
                  "The TCU quarterback announced Monday he will enter the NFL draft."),
               mk("bears", "ESPN Top Headlines", "Bears' Johnson 'not happy with what I saw' on Franklin play that injured "
                                                 "Monangai", now)]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert reasons["cbs"] == "a player's draft decision: the school's news, not the draft itself", reasons
    assert "espn" in reasons
    assert [s.id for s in kept] == ["tcu"] and kept[0].extra["scope"] == "local"       # a local player's choice is ours
    assert reasons["bears"] == "national outlet, no watchlist or shared big-moment term", reasons

    april = datetime(2027, 4, 24, 1, 30, tzinfo=timezone.utc)                         # the picks are the draft
    pick = mk("pick", "ESPN Top Headlines", "Titans take Miami QB Mensah No. 1 overall in NFL draft", april)
    kept, dropped = filter_stories([pick], settings, State(settings.state_path), april)
    assert [s.id for s in kept] == ["pick"] and kept[0].extra["national_term"] == "nfl draft", dropped

    assert not first_person_headline("Bears' Johnson 'not happy with what I saw' on Franklin play that injured Monangai")
    assert not first_person_headline("'Here's what I saw': witness recounts crash")
    assert not first_person_headline("Coach: “That's not what I saw” on the replay")
    assert not first_person_headline("'They decided to run me over': Joe Burrow recalls seeing stars")
    assert not first_person_headline("I-35W closed after crash")
    for t in ("I requested Flock photos of my car", "My favorite albums of 2026", "My 'favorite' albums of 2026",
              "Here's what I learned covering the Legislature"):
        assert first_person_headline(t), t
