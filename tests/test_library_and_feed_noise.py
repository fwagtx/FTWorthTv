from datetime import datetime, timezone
from pathlib import Path

from ftworthtv.images.library import avoid_words_for, pick, topics_for
from ftworthtv.sources.rss import clean_feed_text


def test_feed_noise_is_removed():
    t = clean_feed_text("Students cook side dishes as part […] The post Ate Days of Thanksgiving Love appeared first on Fort Worth Weekly .")
    assert "appeared first" not in t and "[…]" not in t
    assert t.startswith("Students cook side dishes as part")


def test_library_topics_put_the_subject_first():
    assert topics_for("Trinity Metro approved cuts to its On-Demand service", "traffic", "local")[0] == "transit"
    assert topics_for("Largest enrollment drop in Texas history, Morath says", "community", "texas")[:2] == ["school-bus", "schools"]
    # Nov 25: a statewide story that never names Fort Worth or Tarrant County gets no Fort Worth landmark: the Tarrant County
    # Courthouse is not a Kendall County courtroom (KHOU's Tomball pharmacy recall was drafted with the downtown skyline)
    assert "courthouse" not in topics_for("A Kendall County jury found the man guilty", "crime", "texas")
    assert topics_for("A Tarrant County jury found the man guilty", "crime", "texas")[0] == "courthouse"
    recall = "Texas pharmacy recalls medications nationwide. Tomball-based Greenwich Rx is recalling certain medications."
    assert not {"skyline", "downtown", "capitol"} & set(topics_for(recall, "other", "texas", title="Texas pharmacy recalls medications nationwide"))
    # a Houston story never gets the Fort Worth skyline by default
    # Nov 29, render 381: a city outside the metroplex is never the picture on this page (another city's government is not
    # news here either), so a Houston council story gets no Houston skyline
    assert "houston-skyline" not in topics_for("Houston council votes on new budget", "politics", "texas")
    assert topics_for("Something happened", "other", "local")[0] == "skyline"
    # a Dallas City Hall story must not get Fort Worth City Hall or the Fort Worth skyline; since render 768 (Dec 11) not the
    # Dallas skyline either: a city view, Dallas's included, never stands in for a government or an election
    t = topics_for("Voters will decide Dallas City Hall's future in May", "politics", "dfw")
    assert "city-hall" not in t and "skyline" not in t and "dallas-skyline" not in t


def test_other_city_words_are_avoided():
    words = avoid_words_for("Trinity Metro cuts across Fort Worth")
    assert "houston" in words and "dallas" in words
    assert "dallas" not in avoid_words_for("Fort Worth and Dallas share the airport")


def test_pick_from_library(tmp_path: Path):
    lib = tmp_path / "assets" / "photos"
    lib.mkdir(parents=True)
    (lib / "a.jpg").write_bytes(b"x")
    (lib / "b.jpg").write_bytes(b"x")
    (lib / "library.json").write_text('[{"id": "lib-a", "file": "assets/photos/a.jpg", "topic": "transit", "credit": "Photo: A"},'
                                      ' {"id": "lib-b", "file": "assets/photos/b.jpg", "topic": "skyline", "credit": "Photo: B"}]')
    assert pick(tmp_path, ["transit", "skyline"]).id == "lib-a"
    assert pick(tmp_path, ["transit", "skyline"], used={"lib-a"}).id == "lib-b"
    # recently used is a preference, not a ban: the right subject wins over novelty
    assert pick(tmp_path, ["transit", "skyline"], used={"lib-a"}, recently_used=lambda i: i == "lib-b").id == "lib-b"
    assert pick(tmp_path, ["transit", "skyline"], used={"lib-a", "lib-b"}) is None


def test_sports_story_about_a_school_wants_its_stadium():
    from ftworthtv.images.library import topics_for
    text = "No. 2 Utah (10-0) comes to Fort Worth on Saturday night and can clinch a spot in the Big 12 championship game with a win over TCU. The Horned Frogs need to win one of their last two games."
    topics = topics_for(text, "sports", "local", title="Utah visits TCU, close to Big 12 title game")
    assert topics[0] == "tcu-football" and "tcu" not in topics       # Dec 6, render 595: a game never falls back to the campus
    campus = topics_for("TCU opens a new nursing building on campus", "community", "local", title="TCU opens a new nursing building")
    assert campus[0] == "tcu" and "tcu-football" not in campus


def test_a_basketball_preview_never_takes_the_football_stadium():
    """Dec 31, render 1494: TCU Athletics' "Preview: at No. 3 Houston" (men's basketball, a game in Houston) was drafted with an
    empty Amon G. Carter Stadium: the school's name reached its football stadium with no check that a game is played there."""
    from ftworthtv.images.library import another_sport, drop_stadiums_of_another_sport, topics_for
    title = "Preview: at No. 3 Houston"
    body = ("FORT WORTH – TCU (12-2) will open its 15th season of Big 12 Conference play at No. 3 Houston (13-1) on Saturday at "
            "7 p.m. on ESPN2.")
    got = topics_for(f"{title} {body}", "sports", "local", title=title)
    assert "tcu-football" not in got and "tcu" not in got           # a road game: not the home stadium, and never the campus
    # the library's school stadiums are football grounds: never a picture of another sport, however they were reached; the
    # team's own feed names the sport a preview's text may not
    assert another_sport(body, "men's basketball") and not another_sport(body, "") and not another_sport(body, "football")
    assert drop_stadiums_of_another_sport(["tcu-football", "skyline"], f"{title} {body}", "men's basketball", title=title) == ["skyline"]
    tech = "Texas Tech baseball opens its season at home against Kansas"
    assert drop_stadiums_of_another_sport(["texas-tech"], tech, title=tech) == []
    assert drop_stadiums_of_another_sport(["baylor"], "Baylor volleyball sweeps Kansas State", title="Baylor volleyball sweeps") == []
    # football keeps its stadium, and a headline that names the stadium keeps it for any sport
    assert drop_stadiums_of_another_sport(["tcu-football"], "TCU hosts Baylor", "football", title="TCU hosts Baylor") == ["tcu-football"]
    assert drop_stadiums_of_another_sport(["texas-tech"], "Texas Tech football hosts Kansas", title="Texas Tech football hosts Kansas") == ["texas-tech"]
    outdoor = "TCU basketball to play an outdoor game at Amon G. Carter Stadium"
    assert drop_stadiums_of_another_sport(["tcu-football"], outdoor, "men's basketball", title=outdoor) == ["tcu-football"]


def test_a_venue_named_only_in_the_body_is_not_the_picture():
    from ftworthtv.images.library import topics_for
    body = ("Richard Reinaldo Garcia, 53, was found guilty in a $6 million fraud scheme. Prosecutors said he met victims at a church "
            "in Arlington, not far from AT&T Stadium, and told congregants the Cowboys owner had blessed the fund.")
    topics = topics_for(body, "crime", "dfw", title="North Texas man convicted of defrauding $6M from 70 churches, congregants")
    assert "att-stadium" not in topics


def test_a_team_name_brings_its_stadium_only_for_a_game_there():
    away = topics_for("Cowboys face last-place Titans with new defensive play-caller. The Cowboys travel to Nashville on Sunday.", "sports", "local",
                      title="Cowboys face last-place Titans with new defensive play-caller")
    assert "att-stadium" not in away
    named = topics_for("Cowboys face last-place Titans. Dak Prescott (4) looks to pass at Nissan Stadium in Nashville.", "sports", "local",
                       title="Cowboys face last-place Titans")
    assert "att-stadium" not in named
    home = topics_for("Cowboys host the Eagles on Sunday at AT&T Stadium in Arlington.", "sports", "local", title="Cowboys host the Eagles on Sunday")
    assert home[0] == "att-stadium"


def test_a_venue_is_a_picture_for_a_game_never_for_a_coaching_story():
    coaching = topics_for("Parker disappointed Cowboys pulled play-calling duties, but keeps focus on team. Christian Parker lost the duties Friday.",
                          "sports", "local", title="Parker disappointed Cowboys pulled play-calling duties, but keeps focus on team")
    assert "att-stadium" not in coaching
    game = topics_for("Cowboys beat the Eagles 24-17 on Sunday at AT&T Stadium.", "sports", "local", title="Cowboys beat the Eagles 24-17")
    assert "att-stadium" in game
    # Nov 24: NBC 5's Mavs NBA Cup preview went out with the American Airlines Center; the game was in Denver. A story that does
    # not say where the game is played gets no home venue.
    unknown = topics_for("Cowboys beat the Eagles 24-17 on Sunday.", "sports", "local", title="Cowboys beat the Eagles 24-17")
    assert "att-stadium" not in unknown
    t = "Mavs enter NBA Cup matchup on NBC with eye on building foundation for success"
    mavs = topics_for(f"{t}. Dallas sits atop the West Group A standings entering Tuesday's nationally televised matchup against "
                      "the Denver Nuggets.", "sports", "dfw", title=t)
    assert "aac" not in mavs
    hosts = topics_for("Mavericks host the Nuggets on Tuesday in the NBA Cup.", "sports", "dfw", title="Mavericks host the Nuggets in NBA Cup")
    assert "aac" in hosts
    wire = topics_for("Mavericks beat Nuggets 120-110. DENVER (AP) — Dallas won its third straight.", "sports", "dfw",
                      title="Mavericks beat Nuggets 120-110")
    assert "aac" not in wire
    itself = topics_for("Dickies Arena adds a second entrance ahead of the stock show.", "community", "local", title="Dickies Arena adds a second entrance")
    assert itself[0] == "dickies-arena"


def test_north_texas_is_the_region_never_the_unt_campus():
    t = "5 North Texas police officers among 30 nationwide honored by Justice Department"
    assert "unt" not in topics_for(t, "crime", "local", title=t)
    assert topics_for("UNT Mean Green beat Rice in Denton", "sports", "dfw", title="UNT Mean Green beat Rice in Denton")[0] in ("unt", "unt-football")
    u = "University of North Texas opens a new research hall"
    assert "unt" in topics_for(u, "community", "dfw", title=u)


def test_an_agency_branded_library_photo_is_only_for_that_agencys_story(tmp_path):
    import json as _json
    from ftworthtv.images.library import _cache, pick
    (tmp_path / "assets" / "photos" / "police").mkdir(parents=True)
    (tmp_path / "assets" / "photos" / "police" / "airport.jpg").write_bytes(b"x")
    (tmp_path / "assets" / "photos" / "library.json").write_text(_json.dumps([
        {"id": "lib-airport", "file": "assets/photos/police/airport.jpg", "topic": "police", "credit": "Photo: J", "only_when": ["dfw airport", "airport police"]}]))
    _cache.clear()
    assert pick(tmp_path, ["police"], text="5 North Texas police officers among 30 nationwide honored by Justice Department") is None
    assert pick(tmp_path, ["police"], text="DFW Airport police arrest a man at Terminal D").id == "lib-airport"
    _cache.clear()


def test_a_hospital_named_baylor_is_not_the_waco_campus():
    """Render 112, Nov 22: 'Medical ethicist weighs in on North Texas transplant case' (a lawsuit against Baylor University
    Medical Center in Dallas) drew McLane Stadium in Waco."""
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.subject import plan_subject
    text = "A North Texas transplant agency has sued Baylor University Medical Center."
    assert "baylor" not in topics_for(text, "other", "dfw", title="Medical ethicist weighs in on North Texas transplant case")
    assert "baylor" not in plan_subject("Baylor Scott & White opens new Fort Worth clinic", "", "community").entity_topics
    assert "baylor" in topics_for("Baylor beat TCU 31-24 in Waco.", "sports", "texas", title="Baylor beats TCU")


def test_topic_words_match_whole_words():
    """Nov 25: "snow" matched inside "Amanda Yesnowitz" and "development" inside "in development as new stage musical": a novel's
    musical adaptation was drafted with a 2021 snowstorm map."""
    from ftworthtv.images.library import phrase_in, topics_for
    assert not phrase_in("snow", " amanda yesnowitz ") and phrase_in("snow", " heavy snow tonight ")
    assert phrase_in("storm", " storms roll in ") and phrase_in("tornado", " two tornadoes touched down ")
    t = "Sandra Brown’s novel RAINWATER in development as new stage musical"
    got = topics_for(f"{t}. Brian Feinstein and Amanda Yesnowitz lead the musical adaptation.", "business", "local", title=t)
    assert "ice" not in got and "apartments" not in got
    assert "apartments" in topics_for("Developer plans 300 apartments near the Stockyards", "business", "local",
                                      title="Developer plans 300 apartments near the Stockyards")


def test_an_air_travel_story_never_gets_a_train():
    """Nov 25: FOX 4's "Smooth start to Thanksgiving travel in DFW ... short airport lines" was drafted with TEXRail at the DFW
    Airport Terminal B station: every photo filed under dfw-airport was a rail station."""
    import json as _json
    from pathlib import Path
    lib = _json.loads((Path(__file__).resolve().parents[1] / "assets" / "photos" / "library.json").read_text(encoding="utf-8"))
    items = lib if isinstance(lib, list) else lib.get("photos", [])
    airport = [e for e in items if e.get("topic") == "dfw-airport"]
    assert not any(w in e.get("title", "").lower() for e in airport for w in ("station", "texrail", "dart", "train"))


def test_our_skyline_does_not_stand_in_for_a_regional_feature():
    """Nov 28, renders 331 and 332: NBC 5's "Holiday stress adding up? North Texas experts share tips ..." and "The hidden
    costs North Texas homeowners are weighing before deciding to move" drew the downtown Fort Worth skyline."""
    t = "The hidden costs North Texas homeowners are weighing before deciding to move"
    body = "A 2024 Redfin figure showed that 59.4% of homeowners had mortgage rates below 4%."
    topics = topics_for(f"{t} {body}".lower(), "other", "dfw", title=t)
    assert not {"skyline", "downtown", "sundance-square", "skyline-night"} & set(topics)
    t2 = "Holiday stress adding up? North Texas experts share tips to protect your mental health"
    assert not {"skyline", "downtown"} & set(topics_for(t2.lower(), "community", "dfw", title=t2))
    t3 = "Fort Worth unveils new downtown holiday lights"                              # (Nov 30: a library branch takes the
    assert "downtown" in topics_for(t3.lower(), "community", "dfw", title=t3)          # library or nothing) a story about our city keeps it


def test_a_school_in_a_sports_story_is_its_team_and_its_feed_names_the_sport():
    """Nov 28, render 345: TCU women's basketball's "No. 15 TCU Handles Mississippi State, Off to 10-0 Start" drew a 2009
    Flickr photo of a TCU football line of scrimmage under "entity:tcu"."""
    from datetime import datetime, timezone
    from ftworthtv.images.providers import other_sport_photo
    from ftworthtv.images.subject import sports_photo_bar, story_sport
    stamp = datetime(2026, 11, 28, 20, 45, tzinfo=timezone.utc)
    assert sports_photo_bar("entity:tcu", "sports", stamp) == "2023-11-29"          # three years, as for any team
    assert sports_photo_bar("entity:tcu", "community", stamp) == ""                 # the university keeps its campus photos
    assert sports_photo_bar("entity:dickies arena", "sports", stamp) == ""          # a venue keeps its file photos
    sport = story_sport("TCU Athletics (women's basketball)",
                        "https://gofrogs.com/news/2026/11/28/womens-basketball-no-15-tcu-handles-mississippi-state")
    assert sport == "women's basketball"
    assert other_sport_photo("tcu football vs virginia 2009.jpg", f"No. 15 TCU Handles Mississippi State {sport}")


def test_a_students_profile_gets_no_school_bus_and_no_skyline():
    """Nov 28, render 348: the Fort Worth Report's "This Southwest Christian School senior explores Fort Worth through community
    service" drew a Dell City ISD school bus."""
    from ftworthtv.images.library import topics_for
    t = "This Southwest Christian School senior explores Fort Worth through community service"
    body = "Since Pompa was a freshman in 2023, the now-high school senior has amassed over 700 hours of community service in Fort Worth."
    assert topics_for(f"{t} {body}", "community", "local", title=t) == []
    district = "Fort Worth ISD board votes to close 18 schools"
    assert "school-bus" in topics_for(f"{district}. Enrollment has fallen for years.", "community", "local", title=district)


def test_the_weather_a_headline_names_first_picks_the_picture():
    """Nov 29, render 365: FOX 4's "Dallas weather: 40 to 60 mph wind gusts before midweek warmup and widespread storms" drew a
    May 2019 supercell for a windy Sunday."""
    from ftworthtv.images.subject import weather_topics
    assert weather_topics("dallas weather: 40 to 60 mph wind gusts before midweek warmup and widespread storms") == []
    assert weather_topics("severe storms bring high winds to north texas") == ["storm"]
    assert weather_topics("ice storm warning for tarrant county")[0] == "ice"


def test_a_politician_in_the_file_is_not_a_teams_signing_and_odds_are_betting():
    """Nov 29, render 367: MLB.com's "Rangers adding Imanaga to rotation" drew "Biden-Texas-Rangers.jpg" (the 2024 White House
    visit), and CBS Sports' "College football conference championship odds: ..." was drafted as a sports text card."""
    from ftworthtv.filters import betting_promo
    from ftworthtv.images.providers import politician_photo
    assert politician_photo("biden-texas-rangers.jpg Biden Texas Rangers", "Photo: State Representative John Bucy III",
                            "Rangers adding Imanaga to rotation (source)")
    assert not politician_photo("globe life field 2025.jpg", "Photo: Jane Doe", "Rangers adding Imanaga to rotation")
    assert not politician_photo("governor abbott signs bill.jpg", "Photo: Office of the Governor", "Governor Abbott signs the bill")
    assert not politician_photo("patrick mahomes 2025.jpg", "Photo: Jane Doe", "Mahomes leads Chiefs past Broncos")
    assert betting_promo("College football conference championship odds: Georgia favored over Texas, Indiana a two-touchdown favorite", "")
    assert not betting_promo("TCU beats Baylor 31-24 in Big 12 opener", "")


def test_a_named_facility_never_takes_the_skyline():
    """Nov 30, render 407: the City of Fort Worth's "Library nets award for boosting accessibility" drew the downtown skyline."""
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, topics_for
    t = "Library nets award for boosting accessibility"
    assert not GENERIC_CITY_TOPICS & set(topics_for(t + " Accessibility is a key part of library service.", "community", "local", title=t))
    t = "Fort Worth celebrates downtown holiday tree lighting"
    assert GENERIC_CITY_TOPICS & set(topics_for(t, "community", "local", title=t))       # a downtown event still can


def test_a_story_about_pets_never_takes_the_skyline():
    """Nov 30, render 413: the Fort Worth Report's "Where to help Tarrant area pets this holiday season" drew the skyline."""
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, topics_for
    t = "Where to help Tarrant area pets this holiday season"
    body = "Animal shelters in Tarrant County are seeking items such as blankets, toys and pet food."
    assert not GENERIC_CITY_TOPICS & set(topics_for(f"{t} {body}".lower(), "community", "local", title=t))
    t = "Baylor Bulldogs fans pack downtown Fort Worth bars"                       # a nickname is not an animal
    assert GENERIC_CITY_TOPICS & set(topics_for(t.lower(), "community", "local", title=t))


def test_unt_health_is_not_the_denton_campus_and_a_pantry_is_not_the_skyline():
    """Nov 30, render 417: "UNT Health Fort Worth food pantry helps future caregivers care for their own families" drew the UNT
    campus in Denton (Avenue C)."""
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, topics_for
    t = "UNT Health Fort Worth food pantry helps future caregivers care for their own families"
    got = set(topics_for(t.lower() + " students across the fort worth campus", "community", "local", title=t))
    assert not got & ({"unt", "school-bus", "schools"} | GENERIC_CITY_TOPICS)
    game = topics_for("unt mean green beat rice", "sports", "dfw", title="UNT Mean Green beat Rice")
    assert game[0] == "unt-football" and "unt" not in game          # Dec 6, render 595: the team, never the Denton dorms


def test_a_story_about_violence_at_home_never_takes_a_city_view(settings, now):
    """Dec 1, render 435: the City of Fort Worth's "Love shouldn't hurt: Help stop family violence" drew the downtown skyline."""
    from ftworthtv.images.library import topics_for
    from ftworthtv.models import Story
    t = "Love shouldn’t hurt: Help stop family violence"
    b = ("The holidays are often seen as a time of joy and celebration. But for people living with domestic violence, the "
         "season can bring an increased risk of danger rather than comfort.")
    assert topics_for(f"{t} {b}".lower(), "community", "local", title=t) == []
    assert "skyline" in topics_for("fort worth unveils new downtown holiday lights", "community", "local",
                                   title="Fort Worth unveils new downtown holiday lights")
    psa = Story(id="cfw", source="City of Fort Worth", source_kind="rss", title=t, summary=b,
                url="https://www.fortworthtexas.gov/news/2026/12/Love-shouldnt-hurt-Help-stop-family-violence", published=now,
                category_hint="community", always_relevant=True)
    from ftworthtv.pipeline import run
    settings.max_posts = 1
    report = run(settings, now=now, stories=[psa], publisher_name="dryrun")
    assert not report.drafts
    assert dict((s.id, r) for s, r in report.skipped).get("cfw") == "no picture of the subject that we may use"


def test_a_living_tracker_page_is_a_digest(settings, now):
    """Dec 1, render 440: MLB.com's "Latest Rangers injuries & transactions", a page "updated throughout the offseason" whose
    newest entry was Sept. 27, was drafted as a sports text card captioned with its entries ("... (Last updated: September 27) More >>")."""
    from ftworthtv.filters import digest_title, filter_stories, living_page
    from ftworthtv.models import Story
    from ftworthtv.state import State
    assert digest_title("Latest Rangers injuries & transactions")
    assert living_page("This page will be updated throughout the offseason to reflect the team's latest transactions.")
    assert not living_page("Police are still investigating. This story will be updated.")
    page = Story(id="mlb", source="Texas Rangers (MLB.com)", source_kind="rss", title="Rangers offseason roster notes",
                 summary="This page will be updated throughout the offseason to reflect the team's latest transactions and any injury updates.",
                 url="https://www.mlb.com/rangers/news/rangers-injuries-and-roster-moves", published=now, always_relevant=True)
    kept, dropped = filter_stories([page], settings, State(settings.state_path), now)
    assert not kept and dict((s.id, r) for s, r in dropped)["mlb"] == "a digest, not a story"


def test_a_sponsored_article_is_an_ad(settings, now):
    """Dec 1, render 441: the Fort Worth Report's "A Very Fort Worth Gift Idea: Shop the Kimbell" ("... in this sponsored article
    by Kimbell Art Museum") was captioned with its membership pitch."""
    from ftworthtv.filters import filter_stories, sponsored
    from ftworthtv.models import Story
    from ftworthtv.state import State
    summary = ("Learn more about the Kimbell Art Museum's holiday gift options in this sponsored article by Kimbell Art Museum. "
               "Give a Year's Membership, a Gift Certificate, or Stop In to Shop.")
    assert sponsored("A Very Fort Worth Gift Idea: Shop the Kimbell", summary)
    assert not sponsored("Kimbell Art Museum opens new exhibition of Impressionist works", "The exhibition runs through May.")
    ad = Story(id="ad", source="Fort Worth Report", source_kind="rss", title="A Very Fort Worth Gift Idea: Shop the Kimbell",
               summary=summary, url="https://fortworthreport.org/2026/12/01/a-very-fort-worth-gift-idea-shop-the-kimbell/",
               published=now, always_relevant=True)
    kept, dropped = filter_stories([ad], settings, State(settings.state_path), now)
    assert not kept and dict((s.id, r) for s, r in dropped)["ad"] == "a sponsored article: an ad, not news"


def test_a_call_to_apply_for_a_program_is_a_notice():
    """Dec 1, render 445: the City of Arlington's "Apply Now for Spring 2027 Arlington Water Utilities University" (a resident
    class meeting March to May) was drafted captioned with its class hours."""
    from ftworthtv.filters import call_to_apply
    assert call_to_apply("Apply Now for Spring 2027 Arlington Water Utilities University")
    assert call_to_apply("Register now for the Fort Worth Citizens Police Academy")
    assert not call_to_apply("Register now for free flu shots at Fort Worth libraries")
    assert not call_to_apply("Curbside Collection of Bagged Leaves Begins in December")
    assert not call_to_apply("TCU applies for NCAA waiver for transfer guard")


def test_a_nonprofit_and_its_students_never_take_a_city_view():
    """Dec 1, render 450: the Fort Worth Report's "Nonprofit gives Fort Worth college students resources, support needed for
    studies abroad" drew the downtown skyline."""
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, topics_for
    t = "Nonprofit gives Fort Worth college students resources, support needed for studies abroad"
    b = "Fort Worth Abroad started in 2016 and has distributed $49,000 to 34 students."
    assert not set(topics_for(f"{t} {b}".lower(), "community", "local", title=t)) & GENERIC_CITY_TOPICS
    assert "skyline" in topics_for("fort worth unveils new downtown holiday lights", "community", "local",
                                   title="Fort Worth unveils new downtown holiday lights")


def test_render_904_a_charitable_food_system_never_takes_a_city_view():
    """Dec 15, render 904: the Fort Worth Report's "Tarrant-area charitable food system feels the pressure of increased need"
    drew the downtown skyline over the Trinity: the render 450 rule knew "nonprofit" and "charity", not "charitable", nor the
    food banks and pantries the story is about."""
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, topics_for
    cases = [
        ("Tarrant-area charitable food system feels the pressure of increased need",
         "Rising food insecurity, coupled with changes in federal assistance programs, has led to increasing costs for food "
         "pantries and nonprofits.", "other"),
        ("Fort Worth food pantries brace for longer lines this winter", "Pantries across the city expect more families.", "community"),
        ("Tarrant Area Food Bank sets record for holiday food drive", "Donations came from across the county.", "community"),
        ("Fort Worth soup kitchen marks 40 years of serving downtown", "The kitchen serves 300 meals a day.", "community"),
        ("Food insecurity rises across Tarrant County, report finds", "One in seven residents is affected.", "other"),
    ]
    for title, body, category in cases:
        got = topics_for(f"{title} {body}".lower(), category, "local", title=title)
        assert not set(got) & GENERIC_CITY_TOPICS, (title, got)
        assert "grocery" not in got, (title, got)       # render 265: a pantry's line is never a supermarket aisle
    # a city view is still the picture of a story about the city's own view
    assert "skyline" in topics_for("fort worth skyline glows for the holidays", "community", "local",
                                   title="Fort Worth skyline glows for the holidays")


def test_the_old_city_hall_photo_stands_only_for_the_old_building():
    """Dec 12 morning check-in: the library's only city-hall photo is Michael Barera's June 2016 "City Hall" at 1000
    Throckmorton, the building Fort Worth left in 2025 (meetings are now "at City Hall, 100 Fort Worth Trail"). Out of
    season it had never been drawn, but from April a council story would have shown the former building with "CITY HALL"
    across it: the file stands only for stories about the old building."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import pick
    root = Path(__file__).resolve().parents[1]
    old = "assets/photos/city-hall/fort-worth-june-2016-16-city-hall-jpg.jpg"
    for text in ("fort worth city council approves 2027 budget", "city hall closes for the holidays",
                 "city manager names new police chief at city hall"):
        for seed in range(10):
            got = pick(root, ["city-hall"], text=text, month=5, rng=random.Random(seed))
            assert got is None or str(got.path.relative_to(root)) != old, text
    for text in ("developer buys the old city hall downtown", "what happens to the former city hall",
                 "council weighs offers for 1000 throckmorton"):
        got = pick(root, ["city-hall"], text=text, month=5, rng=random.Random(0))
        assert got is not None and str(got.path.relative_to(root)) == old, text


def test_render_1188_an_air_travel_story_has_an_airport_picture():
    """Dec 23, render 1188: FOX 4's "DFW Airport sees 261,000 passengers on busiest holiday travel day as storms threaten
    flights" went out of the run without a picture: since its rail stations moved to transit (Nov 25) the dfw-airport topic
    held no file, and the search found no verified one. The terminal the Dec 19 holiday-getaways card used is in the library."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import pick, topics_for
    root = Path(__file__).resolve().parents[1]
    title = "DFW Airport sees 261,000 passengers on busiest holiday travel day as storms threaten flights"
    body = ("DFW Airport expects 261,000 passengers on its busiest holiday travel day Wednesday as a North Texas Wind Advisory "
            "and U.S. storms threaten flight delays.")
    topics = topics_for(f"{title} {body}", "community", "local", title=title)
    assert topics[0] == "dfw-airport"
    for seed in range(10):
        got = pick(root, topics[:1], rng=random.Random(seed), text=f"{title} {body}", month=12)
        assert got is not None and got.topic == "dfw-airport", got
        assert not any(w in got.path.name.lower() for w in ("station", "texrail", "dart", "train")), got.path
        assert got.credit.startswith("Photo: ") and "CC BY" in got.credit, got.credit
