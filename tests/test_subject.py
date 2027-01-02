from ftworthtv.images.subject import entities, plan_subject, subject_fits


def test_headline_subjects():
    assert entities("Anthropic's $81.3 billion IPO is the largest ever; shares open at $111.50 on the Nasdaq", "Anthropic raised money.") == ["Anthropic", "Nasdaq"]
    assert entities("Largest enrollment drop in Texas' recorded history means challenges for public schools, Morath says", "Mike Morath said.") == ["Texas"]
    assert entities("Northwest ISD approves revised high school boundaries after parents speak out") == ["Northwest ISD"]
    assert entities("Fort Worth police set new policies for Flock cameras", "Flock cameras.") == ["Fort Worth police", "Flock"]
    # render 940: "City" goes as a common word, and the "Center" left behind is any town's center (a hall beside a lattice tower)
    assert entities("Worthington Bank to Relocate Downtown Fort Worth Headquarters to City Center",
                    "Worthington Bank announces plans to relocate its downtown Fort Worth headquarters and full-service branch to "
                    "City Center Tower One in 2027.") == ["Worthington Bank", "Fort Worth"]
    assert entities("City Hall closes early Friday", "City Hall will close at noon.") == []          # opening the headline too
    assert entities("Protesters gather at City Hall over budget", "Dozens rallied outside City Hall on Tuesday.") == []
    assert entities("Voters will likely decide Dallas City Hall's future in May election") == ["Dallas City Hall"]   # a named one stays
    assert entities("Southlake Town Square tree lighting is Friday", "Southlake Town Square hosts it.") == ["Southlake Town Square"]
    assert entities("Hall scores 20 as TCU beats Baylor", "Micah Hall scored 20 points.")[0] == "Hall"   # a surname: not this rule


def test_plan_picks_the_subject_not_the_venue():
    ipo = plan_subject("Anthropic's $81.3 billion IPO is the largest ever; shares open at $111.50 on the Nasdaq", "Anthropic raised $81.3 billion.", "business")
    assert ipo.mode == "entity" and ipo.primary == "Anthropic" and ipo.entity_topics == ["anthropic"]   # never the exchange building
    tcu = plan_subject("Utah visits TCU, close to Big 12 title game", "Utah comes to Fort Worth.", "sports")
    assert tcu.mode == "entity" and tcu.entity_topics[0] == "tcu-football"
    isd = plan_subject("Northwest ISD approves revised high school boundaries after parents speak out", "", "community")
    assert isd.mode == "entity" and isd.entity_topics == ["northwest-isd"]
    schools = plan_subject("Largest enrollment drop in Texas' recorded history means challenges for public schools, Morath says", "Mike Morath said.", "community")
    assert schools.mode == "beat"
    gta = plan_subject("Grand Theft Auto VI is out today on PS5 and Xbox", "", "culture")
    assert gta.mode == "institution" and gta.fallback_topics == ["gaming"]
    dallas = plan_subject("Voters will likely decide Dallas City Hall's future in May election", "", "politics")
    assert dallas.mode == "search" and dallas.search_names == ["Dallas City Hall"]        # Fort Worth City Hall must not stand in
    flock = plan_subject("Fort Worth police set new policies for Flock cameras", "Flock cameras.", "crime")
    assert flock.mode == "institution" and flock.fallback_topics == ["police"]


def test_publish_time_check_rejects_a_photo_that_rhymes_with_the_story():
    title, body = "Anthropic's $81.3 billion IPO is the largest ever; shares open at $111.50 on the Nasdaq", "Anthropic raised $81.3 billion."
    assert subject_fits(title, body, "business", "beat:stock-market")[0] is False
    assert subject_fits(title, body, "business", "topic:anthropic")[0] is True
    assert subject_fits(title, body, "business", "entity:anthropic")[0] is True
    assert subject_fits(title, body, "business", None)[0] is False
    assert subject_fits("Utah visits TCU, close to Big 12 title game", "", "sports", "topic:tcu-football")[0] is True
    assert subject_fits("Utah visits TCU, close to Big 12 title game", "", "sports", "topic:tcu")[0] is False   # render 595: not the campus
    assert subject_fits("Utah visits TCU, close to Big 12 title game", "", "sports", "beat:skyline")[0] is False


def test_pipeline_records_the_subject_and_holds_a_mismatch(settings, now):
    from datetime import timedelta
    from ftworthtv.checks import preflight
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    tcu = Story(id="t1", source="NBC 5 DFW", source_kind="rss", title="Utah visits TCU, close to Big 12 title game",
                summary="No. 2 Utah comes to Fort Worth on Saturday night and can clinch a spot in the Big 12 championship game with a win over TCU.",
                url="https://example.com/tcu", published=now - timedelta(hours=2), category_hint="sports", extra={"scope": "local"})
    ant = Story(id="a1", source="CBS News", source_kind="rss", title="Anthropic's $81.3 billion IPO is the largest ever; shares open at $111.50 on the Nasdaq",
                summary="Anthropic raised $81.3 billion as part of its IPO. Shares opened at $111.50 on the Nasdaq.",
                url="https://example.com/ant", published=now - timedelta(hours=1), category_hint="business", extra={"scope": "national", "national": True}, always_relevant=True)
    settings.max_posts = 2
    report = run(settings, now=now, stories=[tcu, ant], publisher_name="dryrun")
    by = {d.story.id: d for d in report.drafts}
    assert by["t1"].image.subject == "topic:tcu-football" and "tcu-football" in str(by["t1"].image.path.name or "") or "amon-g-carter" in str(by["t1"].image.photo_id)
    assert "a1" not in by and any(st.id == "a1" and why == "no picture of the subject that we may use" for st, why in report.skipped)
    # no verified Anthropic photo offline: no post at all, never the Nasdaq tower and never a link preview
    assert preflight(by["t1"], network=False) == []
    by["t1"].image.subject = "beat:stock-market"
    assert any("photo does not show the subject" in p for p in preflight(by["t1"], network=False))


def test_headline_lessons_fixture():
    """Every mistake the page has made becomes a row here; the planner must keep getting them right."""
    import json
    from pathlib import Path
    rows = json.loads((Path(__file__).parent / "fixtures" / "headline_subjects.json").read_text(encoding="utf-8"))
    assert len(rows) >= 10
    for row in rows:
        plan = plan_subject(row["title"], row.get("body", ""), row["category"])
        assert plan.mode == row["mode"], (row["title"], plan.mode, row["lesson"])
        for topic in row.get("topics", []):
            assert topic in plan.entity_topics, (row["title"], plan.entity_topics)
        for topic in row.get("not_topics", []):
            assert topic not in plan.entity_topics, (row["title"], plan.entity_topics, row["lesson"])
        if row.get("first_topic"):
            assert plan.entity_topics[0] == row["first_topic"], (row["title"], plan.entity_topics)
        for topic in row.get("fallback", []):
            assert topic in plan.fallback_topics, (row["title"], plan.fallback_topics)
        for topic in row.get("not_fallback", []):
            assert topic not in plan.fallback_topics, (row["title"], plan.fallback_topics, row["lesson"])
        for name in row.get("search", []):
            assert name in plan.search_names, (row["title"], plan.search_names)
        for name in row.get("not_search", []):
            assert name not in plan.search_names, (row["title"], plan.search_names, row["lesson"])
        for photo_title in row.get("rejected_photos", []):   # a found file the photo filters must refuse for this story
            import re
            from ftworthtv.images.providers import (homonym_photo, institution_named_after, other_event_photo, politician_photo,
                                                    unnamed_person_photo)
            from ftworthtv.images.subject import provider_queries
            q = (plan.search_names or [""])[0]
            story_text = f"{row['title']} {row.get('body', '')}"
            plain = " " + re.sub(r"[\s_\-,.:;()'’\"]+", " ", photo_title.lower()).strip() + " "
            # the first search's words must all be in the file ("the rustic", never a rustic moth's pupa: render 716)
            city = "Fort Worth" if row.get("scope", "local") == "local" else ""     # as the render passes a local story's city
            first = provider_queries(plan, row["title"], row["category"], people_allowed=True, city=city)[:1]
            unnamed = any(not all(any(f" {alt} " in plain for alt in w.split("|")) for w in words) for (_, _, words), _ in first)
            assert other_event_photo(photo_title, q, story_text) or unnamed_person_photo(photo_title, q, story_text) or \
                politician_photo(photo_title, "", story_text) or homonym_photo(photo_title, q, story_text) or \
                institution_named_after(plain, q.lower(), story_text) or unnamed, \
                (row["title"], photo_title, row["lesson"])
        for credit in row.get("rejected_credits", []):   # a file whose maker the photo filters must refuse for it (render 1453)
            from ftworthtv.images.providers import PhotoCandidate, other_state_land_photo
            made = PhotoCandidate(id="fixture", url="", credit=credit, license="", provider="wikimedia", source_url="")
            assert other_state_land_photo(made, f"{row['title']} {row.get('body', '')}"), (row["title"], credit, row["lesson"])
        for topic in row.get("not_beat_topics", []):   # a library beat that must never stand in for this story (render 759)
            from ftworthtv.images.library import topics_for
            got = topics_for(f"{row['title']} {row.get('body', '')}", row["category"], row.get("scope", "local"), title=row["title"])
            assert topic not in got, (row["title"], got, row["lesson"])
        if "happened" in row:                      # an event: no library stand-in, a picture of it or a text card
            from ftworthtv.images.subject import happened
            assert happened(row["title"]) == row["happened"], (row["title"], row["lesson"])
        if "weather_response" in row:              # what people do about the weather takes no weather picture (renders 870, 930)
            from ftworthtv.images.subject import weather_response
            assert weather_response(row["title"]) == row["weather_response"], (row["title"], row["lesson"])
        if "weather_topics" in row:                # a weather story's picture follows the weather it names first (render 1337)
            from ftworthtv.images.subject import weather_topics
            assert weather_topics(row["title"].lower()) == row["weather_topics"], (row["title"], row["lesson"])
        if row.get("not_photos"):                  # a library file that must never stand for this story in that month
            import random
            from ftworthtv.images.library import pick
            root = Path(__file__).resolve().parents[1]
            for seed in range(30):
                got = pick(root, row["library_topics"], month=row["month"], rng=random.Random(seed), sky=row.get("sky"))
                assert got is None or str(got.path.relative_to(root)) not in row["not_photos"], (row["title"], got.path, row["lesson"])


def test_a_venue_is_searched_as_a_building_not_as_someone_elses_show():
    from ftworthtv.images.subject import plan_subject, provider_queries
    plan = plan_subject("Women's Funkytown Showdown at Dickies Arena, Sun, Nov 22 12:00 PM", "", "sports")
    pairs = provider_queries(plan, "Women's Funkytown Showdown at Dickies Arena, Sun, Nov 22 12:00 PM", "sports")
    venue = [q for q, lab in pairs if lab == "entity:dickies arena"]
    assert venue and venue[0][0] == "category:Dickies Arena" and "concert" in venue[0][1] and "k-pop" in venue[0][1]
    assert all(("dickies arena",) == q[2] for q in venue)
    ipo = plan_subject("Anthropic's $81.3 billion IPO is the largest ever", "Anthropic raised money.", "business")
    pairs = provider_queries(ipo, "Anthropic's $81.3 billion IPO is the largest ever", "business")
    assert pairs[0][0][0] == "fresh:Anthropic" and "concert" in pairs[0][0][1] and pairs[0][0][2] == ("anthropic",)
    concert = plan_subject("Ty Myers: The Legal Tour 2026 at Dickies Arena", "", "events")
    pairs = provider_queries(concert, "Ty Myers: The Legal Tour 2026 at Dickies Arena", "events")
    assert all("ty myers" not in q[2] for q, _ in pairs)               # a person is never searched for without the visual check
    assert pairs[0][0][0] == "category:Dickies Arena"
    pairs = provider_queries(concert, "Ty Myers: The Legal Tour 2026 at Dickies Arena", "events", people_allowed=True)
    assert "concert" not in pairs[0][0][1] and pairs[0][0][2] == ("ty myers",)   # with Claude looking at the picture, the performer's own show may be a concert photo
    assert "statue" in pairs[0][0][1]                                  # but a statue of a performer is not the performer


def test_find_photo_skips_a_show_photo_when_the_story_is_the_building(monkeypatch, settings):
    from ftworthtv.images import providers
    from ftworthtv.images.providers import PhotoCandidate, find_photo
    show = PhotoCandidate(id="c1", url="https://x/1.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/w/index.php?curid=1", width=2000, height=1300, alt="TWICE World Tour at Dickies Arena")
    bldg = PhotoCandidate(id="c2", url="https://x/2.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/wiki/File:Dickies_Arena_exterior.jpg", width=2000, height=1300, alt="Dickies Arena exterior")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[show, bldg]]))
    got = find_photo([("category:Dickies Arena", providers.PERFORMANCE_WORDS, ("dickies arena",))], settings, None, fallback=False)
    assert got is bldg


def test_a_description_mention_is_not_a_photo_of_the_subject(monkeypatch, settings):
    from ftworthtv.images import providers
    from ftworthtv.images.providers import PhotoCandidate, find_photo
    stranger = PhotoCandidate(id="c1", url="https://x/1.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                              source_url="https://commons.wikimedia.org/wiki/File:LarryBennese.JPG", width=2000, height=1300,
                              alt="Larry Bennese, who once opened for Ty Myers", title="LarryBennese")
    real = PhotoCandidate(id="c2", url="https://x/2.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/wiki/File:Ty_Myers_2025.jpg", width=2000, height=1300, alt="", title="Ty Myers 2025")
    cobb = PhotoCandidate(id="c3", url="https://x/3.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/wiki/File:Ty_Cobb_at_Fort_Myers.jpg", width=2000, height=1300, alt="",
                          title="Ty Cobb, Thomas Edison, and Connie Mack at a Fort Myers baseball park")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[stranger, cobb, real]]))
    assert find_photo([("Ty Myers", (), ("ty myers",))], settings, None, fallback=False) is real
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[stranger, cobb]]))
    assert find_photo([("Ty Myers", (), ("ty myers",))], settings, None, fallback=False) is None


def test_people_and_recent_pictures():
    from ftworthtv.images.subject import looks_like_person, wants_recent_picture
    assert looks_like_person("Ty Myers") and looks_like_person("Cooper Flagg") and looks_like_person("Bo French")
    assert not looks_like_person("Dickies Arena") and not looks_like_person("Northwest ISD") and not looks_like_person("Dallas Cowboys")
    assert wants_recent_picture("Utah visits TCU in Saturday's game", "sports") and wants_recent_picture("Parade of Lights returns downtown", "events")
    assert not wants_recent_picture("Property tax rate set for next year", "politics")


def test_a_generic_event_name_needs_the_city_in_the_photo_name():
    from ftworthtv.images.subject import is_generic_event, plan_subject, provider_queries
    title = "Parade of Lights rolls through downtown Fort Worth this Sunday"
    plan = plan_subject(title, "", "events")
    assert is_generic_event("Parade of Lights") and not is_generic_event("Anthropic")
    pairs = [(q, label) for q, label in provider_queries(plan, title, "events", people_allowed=True, city="Fort Worth") if label == "entity:parade of lights"]
    assert pairs and all("fort worth" in q[2] for q, _ in pairs)          # "Parade of Lights" alone matched Lake Mead's boat parade
    pairs = [(q, label) for q, label in provider_queries(plan, title, "events", people_allowed=True, city="") if label == "entity:parade of lights"]
    assert pairs and all("fort worth" not in q[2] for q, _ in pairs)      # a non-local story is not forced to Fort Worth


def test_a_zoo_story_needs_the_animal_in_the_photo_name():
    from ftworthtv.images.subject import animal_in, plan_subject, provider_queries
    title = "One last love letter: San Antonio Zoo mourns Fiona, Timothy the hippo's longtime sweetheart"
    assert animal_in(title).startswith("hippo") and animal_in("Fort Worth council approves budget") == ""
    plan = plan_subject(title, "", "culture")
    pairs = [q for q, label in provider_queries(plan, title, "culture", people_allowed=True) if label == "entity:san antonio zoo"]
    assert pairs and all(any(w.startswith("hippo") for w in q[2]) for q in pairs)   # an ocelot on an operating table is not the story


def test_a_thing_that_happened_is_recognised():
    from ftworthtv.images.subject import happened
    assert happened("Braswell, in debut for Texans, carted off with knee injury on opening kickoff")
    assert happened("Cooper Flagg scores 33 as Mavs keep Warriors winless since Curry's injury")
    assert happened("Crash shuts down northbound I-35W near downtown")
    assert not happened("No. 2 Utah visits TCU on Saturday night, one win from the Big 12 title game")
    assert not happened("Parade of Lights rolls through downtown Fort Worth this Sunday", "culture")
    assert not happened("Fort Worth police searching for Kenneth Gaines", "wanted")


def test_a_ballot_label_is_not_a_photo_subject():
    from ftworthtv.images.subject import entities, plan_subject
    assert "Prop J" not in entities("Austin voter files lawsuit challenging approved Prop J")
    plan = plan_subject("Texas House District 61 race margin is just seven votes; recount filed with state", "", "politics")
    assert "District 61" not in plan.search_names


def test_a_team_or_person_photo_must_be_recent_and_dated():
    from datetime import datetime, timezone
    from ftworthtv.images.subject import photo_age_bar
    stamp = datetime(2026, 11, 20, tzinfo=timezone.utc)
    assert photo_age_bar("entity:uswnt", stamp) == "2023-11-21"          # a 2012 trophy lift is not the 2026 team
    assert photo_age_bar("entity:ty myers", stamp) == "2023-11-21"
    assert photo_age_bar("entity:dickies arena", stamp) == ""             # a building keeps its file photo
    assert photo_age_bar("entity:northwest isd", stamp) == ""
    assert photo_age_bar("beat:skyline", stamp) == ""


def test_a_conviction_is_a_thing_that_happened():
    from ftworthtv.images.subject import happened
    assert happened("North Texas man convicted of defrauding $6M from 70 churches, congregants")
    assert happened("Fort Worth pastor pleads guilty to wire fraud")


def test_a_brand_written_with_s_is_searched_as_the_brand_not_a_surname():
    from ftworthtv.images.subject import plan_subject, provider_queries
    title = "Hot dog chain Portillo's closes 2 DFW restaurants"
    plan = plan_subject(title, "", "food")
    pairs = [q for q, label in provider_queries(plan, title, "food") if label == "entity:portillo"]
    assert pairs and all(q[2] == ("portillo's|portillo’s|portillos",) for q in pairs)     # a Commons file named for a Coronel Pedro Portillo must not match
    ipo = "Anthropic's $81.3 billion IPO is the largest ever"
    pairs = [q for q, label in provider_queries(plan_subject(ipo, "", "business"), ipo, "business") if label == "entity:anthropic"]
    assert pairs and all(q[2] == ("anthropic",) for q in pairs)                           # an ordinary possessive keeps the plain name


def test_a_team_name_reaches_its_stadium_only_for_a_game_there():
    from ftworthtv.images.subject import plan_subject
    charity = plan_subject("Dallas Cowboys mark 30 years of giving back with Salvation Army",
                           "The Dallas Cowboys celebrated 30 years of partnership with the Salvation Army by serving early "
                           "Thanksgiving meals at facilities in Dallas and Fort Worth.", "sports")
    assert "att-stadium" not in charity.entity_topics            # Nov 21: a Wisconsin bowl game at AT&T Stadium was the picture
    game = plan_subject("Cowboys host Eagles at AT&T Stadium on Thanksgiving", "Kickoff is at 3:30 p.m. in Arlington.", "sports")
    assert "att-stadium" in game.entity_topics


def test_team_nicknames_are_searched_by_the_full_team_name_and_teams_age():
    from datetime import datetime, timezone
    from ftworthtv.images.subject import photo_age_bar, plan_subject, provider_queries
    title = "Kyrie Irving scores 25, Cooper Flagg 22 as the Mavericks top the Clippers 110-100"
    plan = plan_subject(title, "Kyrie Irving scored 25 points and Cooper Flagg had 22 points.", "sports")
    assert "uta" not in plan.entity_topics and "uta-sports" not in plan.entity_topics      # the UTA Mavericks are a college team
    queries = [q[0] for q, _ in provider_queries(plan, title, "sports")]
    assert any("Dallas Mavericks" in q for q in queries)                                    # never OS X Mavericks
    assert not any("Clippers" in q for q in queries)                                        # a bare nickname finds hair clippers
    now = datetime(2026, 11, 22, tzinfo=timezone.utc)
    assert photo_age_bar("entity:dallas cowboys", now) == "2023-11-23"                      # a 2010 Romo wallpaper is not the 2026 team
    assert photo_age_bar("entity:dickies arena", now) == "" and photo_age_bar("entity:fort worth isd", now) == ""
    assert plan_subject("UTA Mavericks beat Abilene Christian in overtime", "", "sports").entity_topics == ["uta-sports"]  # never the campus


def test_a_school_in_a_sports_headline_is_searched_as_its_team_and_artworks_are_not_news_photos():
    """Render 107, Nov 21: "Notre Dame loses safety Talich to injury during SMU's opening drive" found Notre-Dame de Paris;
    "Dallas Cowboys mark 30 years of giving back with Salvation Army" found a bronze Salvation Army memorial relief."""
    from ftworthtv.images.subject import plan_subject, provider_queries
    title = "Notre Dame loses safety Talich to injury during SMU's opening drive"
    pairs = provider_queries(plan_subject(title, "Notre Dame starting safety Luke Talich left the game.", "sports"), title, "sports",
                             people_allowed=True)                  # the render runs with the session reviewing every card
    nd = [q for q, lab in pairs if lab == "entity:notre dame"]
    assert nd and all(any("football" in w for w in q[2]) for q in nd)        # the file must say football (or another sport word)
    title = "Dallas Cowboys mark 30 years of giving back with Salvation Army"
    pairs = provider_queries(plan_subject(title, "The Cowboys served Thanksgiving meals with the Salvation Army.", "sports"), title, "sports")
    assert all("sculpture" in q[1] and "relief" in q[1] and "memorial" in q[1] for q, _ in pairs)
    cowboys = [q for q, lab in pairs if lab == "entity:dallas cowboys"]
    assert cowboys and all(q[2] == ("dallas cowboys",) for q in cowboys)      # a full team name needs no sport word
    statue = "Fort Worth unveils a statue of Bill Pickett at the Stockyards"
    pairs = provider_queries(plan_subject(statue, "", "community"), statue, "community")
    assert all("statue" not in q[1] for q, _ in pairs)                         # the statue is the story here


def test_a_title_and_surname_is_searched_by_the_full_name_and_adjectives_are_not_subjects():
    """Render 108, Nov 22: "Senator Cruz launches Saving Texas to win back the State House and some Congressional seats"
    was searched as "Senator Cruz" (no file is named that) and "Congressional", which found an unnamed congressman's portrait."""
    from ftworthtv.images.subject import plan_subject, resolve_titled
    title = "Senator Cruz launches Saving Texas to win back the State House and some Congressional seats in 2028"
    body = "Following the blue wave election in Texas, U.S. Senator Ted Cruz pledges to recapture the State House."
    plan = plan_subject(title, body, "politics")
    assert "Ted Cruz" in plan.search_names and "Congressional" not in plan.search_names and "Senator Cruz" not in plan.search_names
    assert resolve_titled("Mayor Parker", "Fort Worth Mayor Mattie Parker said Monday ...") == "Mattie Parker"
    assert resolve_titled("Senator Cruz", "The senator spoke Monday.") is None          # a bare surname finds strangers
    assert resolve_titled("Kyrie Irving", "") == "Kyrie Irving"


def test_a_game_result_headline_is_something_that_happened():
    """Render 109, Nov 22: "TCU Falls to Utah in Home Finale" was not read as a result and went out (in review) with an
    empty Amon G. Carter Stadium from 2017; a result takes a picture of the game or none."""
    from ftworthtv.images.subject import happened
    for title in ("TCU Falls to Utah in Home Finale", "TCU Pushes Past Kansas State, 20-10", "Mavericks top the Clippers 110-100",
                  "Stars edge Blues in shootout", "Rangers drop series finale to Astros", "Horned Frogs come up short against Baylor"):
        assert happened(title), title
    assert not happened("Frogs Host No. 2 Utah Under the Lights on Saturday")        # a preview may show the stadium


def test_a_cloudy_forecast_gets_a_gray_sky_and_sunshine_photos_are_sunny():
    import json
    from pathlib import Path
    from ftworthtv.images.subject import weather_topics
    assert weather_topics("Fort Worth forecast for Sunday, November 22 Mostly Cloudy")[0] == "clouds"
    assert weather_topics("Fort Worth forecast Partly Cloudy")[0] == "sunshine"
    lib = json.loads((Path(__file__).parents[1] / "assets" / "photos" / "library.json").read_text(encoding="utf-8"))
    clouds = {e["file"] for e in lib if e["topic"] == "clouds"}
    sunny = {e["file"] for e in lib if e["topic"] == "sunshine"}
    assert clouds and not (clouds & sunny)              # the gray courthouse photo is never a sunshine picture


def test_a_letter_grade_or_a_generic_word_is_not_a_subject():
    """Render 114, Nov 22: "College football grades: Texas earns 'A' ..., Indiana gets 'D'" kept "D" as a name, and "D" sat
    inside nearly every topic phrase, so the plan offered Dickies Arena, AT&T Stadium, Stars ice ... and drew AT&T Stadium."""
    from ftworthtv.images.subject import plan_subject
    plan = plan_subject("College football grades: Texas earns 'A' for dominant win, Indiana gets 'D' on Week 12 report card",
                        "When Texas quarterback Arch Manning takes care of the football ...", "sports")
    assert "D" not in plan.entities and "College" not in plan.entities
    assert "att-stadium" not in plan.entity_topics and "dickies-arena" not in plan.entity_topics


def test_a_quoted_work_title_is_not_mined_for_words():
    """Render 118, Nov 22: "'Hunger Games: Sunrise on the Reaping' Slays $120M at Box Office" searched "Sunrise" and drew
    a sunrise over a mosque."""
    from ftworthtv.images.subject import plan_subject
    plan = plan_subject("‘Hunger Games: Sunrise on the Reaping’ Slays $120M at Box Office as Franchise Heats Back Up",
                        "The sixth film in the Lionsgate series rebounded.", "culture")
    assert not any("sunrise" in n.lower() for n in plan.entities) and "Box Office" not in plan.entities


def test_a_death_is_searched_by_the_person_only_and_an_honor_is_not_a_subject():
    """Render 119, Nov 22: 'Broncos Ring of Fame linebacker and Hall of Fame broadcaster Tom Jackson dies at 75' searched
    'Hall of Fame' (as a building) and drew another man at the San Jose Sports Hall of Fame induction."""
    from ftworthtv.images.subject import plan_subject
    plan = plan_subject("Broncos Ring of Fame linebacker and Hall of Fame broadcaster Tom Jackson dies at 75",
                        "Denver Broncos legend and Ring of Fame linebacker Tom Jackson has died at the age of 75.", "sports")
    assert plan.search_names == ["Tom Jackson"]
    assert "Hall of Fame" not in plan.entities


def test_results_written_as_losses_or_muscling_past_are_things_that_happened():
    """Render 120, Nov 22: 'Udoka says Rockets mentally fragile ... after loss to Nuggets' drew Toyota Center and 'Houston
    muscles past Kansas' drew the Houston skyline: neither was read as a result, so stand-ins were allowed."""
    from ftworthtv.images.subject import happened
    assert happened("Udoka says Rockets 'mentally fragile,' blasts defense after loss to Nuggets")
    assert happened("Houston muscles past Kansas to cap 3-day run, stamps claim to No. 1 ranking")
    assert not happened("Houston hosts Kansas on Saturday night")


def test_title_case_headlines_name_their_subjects():
    """Nov 23, render 155: Variety's "Tyson Fury Reveals Schizophrenia Diagnosis in Netflix Documentary" read as one name and
    'Netflix' in it gave the streaming topic (a TV remote). In a Title Case headline the story text says which words are names;
    without text, a headline verb ends the name."""
    fury = ("Tyson Fury Reveals Schizophrenia Diagnosis in Netflix Documentary: ‘I Thought I’d End Up in a Padded Room’",
            "Netflix’s feature-length documentary 'Tyson Fury' reveals that the boxer has been diagnosed with schizophrenia. "
            "The film will debut on Nov. 27, two weeks before Fury’s live Netflix bout against Anthony Joshua.")
    assert entities(*fury) == ["Tyson Fury", "Netflix"]
    plan = plan_subject(*fury, "culture")
    assert plan.primary == "Tyson Fury" and plan.mode == "search" and plan.fallback_topics == []
    assert subject_fits(*fury, "culture", "topic:streaming")[0] is False
    assert entities("Tyson Fury Reveals Schizophrenia Diagnosis In Netflix Doc") == ["Tyson Fury"]
    assert entities("TCU Falls to Utah in Home Finale", "The Horned Frogs lost to Utah 31-28 on Saturday at Amon G. Carter Stadium.") == ["TCU", "Utah"]
    assert entities("TCU Falls to Utah in Home Finale") == ["TCU", "Utah"]
    assert entities("Mahershala Ali Talks New Role in ‘Blade’ Reboot") == ["Mahershala Ali"]
    assert entities("Dickies Arena Hosts Big 12 Championship Game") == ["Dickies Arena"]
    # the platform as the subject keeps its category photo
    prices = plan_subject("Netflix Raises Prices Again in the US", "Netflix is raising the price of its plans in the United States, the company said.", "business")
    assert prices.mode == "institution" and prices.fallback_topics == ["streaming"]
    # a sentence-case headline is untouched
    assert entities("Fort Worth police set new policies for Flock cameras", "Flock cameras.") == ["Fort Worth police", "Flock"]


def test_attribution_is_only_a_trailing_source():
    """'..., Morath says' credits a source; 'Hailee Steinfeld confirms she's in Avengers' is about her (Nov 23)."""
    assert "Morath" not in entities("Largest enrollment drop in Texas' recorded history means challenges for public schools, Morath says", "Mike Morath said.")
    assert entities("Hailee Steinfeld Confirms She’s In ‘Avengers: Doomsday’", "Hailee Steinfeld has confirmed she will appear in Marvel's upcoming film, the actress said on Sunday.") == ["Hailee Steinfeld"]


def test_a_team_that_fires_a_coach_is_not_a_fire_department():
    """Nov 24, render 200: "Cardinals fire DC Rallis" drew a Fort Worth Fire Department rescue truck."""
    plan = plan_subject("Cardinals fire DC Rallis; Austin takes over on interim basis",
                        "The Cardinals have fired defensive coordinator Nick Rallis.", "sports")
    assert plan.primary == "Cardinals" and "fire" not in plan.fallback_topics and plan.mode != "institution"
    assert "fire" in plan_subject("Fort Worth Fire crews battle blaze at vacant house", "", "breaking").fallback_topics
    assert "police" in plan_subject("Fort Worth police set new policies for Flock cameras", "", "crime").fallback_topics


def test_residents_are_not_a_photo_subject():
    """Nov 24, render 201: "... jury duty scam targeting North Texans" searched photos of "North Texans"."""
    assert "North Texans" not in entities("Georgia prison inmates charged in $1 million jury duty scam targeting North Texans", "")
    from ftworthtv.images.subject import DEMONYM_RE
    assert not DEMONYM_RE.match("texans") and not DEMONYM_RE.match("houston texans")   # the team is still a subject


def test_a_bands_tour_photo_counts_as_context():
    """Nov 24, render 201: "U2 performing in Paris ... on Experience and Innocence Tour" lacked "bring", "greatest" and "world"."""
    from ftworthtv.images.subject import _context_words
    ctx = _context_words("U2 will bring 'Greatest Show' to Arlington on 2027 world tour", "U2")
    assert "tour" in ctx and "performing" in ctx and "concert" in ctx
    assert "tour" not in _context_words("CMA Awards nominees announced", "CMA")


def test_recent_years_are_searched_for_people_and_bands():
    """Nov 24, render 202: U2's photos inside the three-year bar (Sphere, Feb 2024) ranked below older files on Commons."""
    from datetime import datetime, timezone
    from ftworthtv.images.subject import with_recent_years
    stamp = datetime(2026, 11, 24, tzinfo=timezone.utc)
    pairs = [(("fresh:U2", ("statue",), ("u2",)), "entity:u2"), (("U2", ("statue",), ("u2",)), "entity:u2"),
             (("category:Dickies Arena", ("concert",), ()), "entity:dickies arena"), (("Dickies Arena", (), ()), "entity:dickies arena")]
    out = [q[0] for q, _ in with_recent_years(pairs, stamp)]
    assert out == ["fresh:U2", "U2", "commons:U2 2026", "commons:U2 2025", "commons:U2 2024", "category:Dickies Arena", "Dickies Arena"]
    assert with_recent_years(pairs, stamp)[2][0][1:] == (("statue",), ("u2",))       # the same checks on the file name


def test_commons_prefix_searches_commons_only(settings, monkeypatch):
    from ftworthtv.images import providers
    calls = []
    monkeypatch.setattr(providers, "search_openverse", lambda q, s=None, **k: (calls.append(("openverse", q)), [])[1])
    monkeypatch.setattr(providers, "search_wikimedia", lambda q, **k: (calls.append(("wikimedia", q)), [])[1])
    monkeypatch.setattr(providers, "_PROVIDERS_DOWN", set())
    monkeypatch.setattr(providers, "_search_started", [])
    assert providers._search("commons:U2 2024", settings) == []
    assert calls == [("wikimedia", "U2 2024")]


def test_a_band_photo_may_be_taken_in_another_city():
    """Nov 24, render 203: "U2 performing at Sphere in Las Vegas" carried "Nevada" and was refused for U2's Arlington show."""
    from datetime import datetime, timezone
    from ftworthtv.images import place_words
    stamp = datetime(2026, 11, 24, tzinfo=timezone.utc)
    avoid = ("houston", "nevada")
    assert place_words("entity:u2", stamp, avoid) == ()
    assert place_words("entity:dickies arena", stamp, avoid) == avoid          # a building keeps the other-city check
    assert place_words("beat:skyline", stamp, avoid) == avoid


def test_a_series_of_lawsuits_is_not_a_game():
    """Nov 24, render 203: "Paxton drops series of high-profile Texas lawsuits after election loss" read as a game result."""
    from ftworthtv.images.subject import happened
    assert not happened("Paxton drops series of high-profile Texas lawsuits after election loss")
    assert happened("Rangers drop series finale to Astros")


def test_a_teams_stadium_only_for_a_game_there():
    """Nov 24, render 206: "A wave of emotions for TCU after Dykes firing" drew an empty 2017 Amon G. Carter Stadium, and a Texas
    A&M season analysis drew Kyle Field: the sports-ground variant skipped the venue check, and Kyle Field was no venue."""
    assert "tcu-football" not in plan_subject("A wave of emotions for TCU after Dykes firing then a quick trip to No. 9 Texas Tech", "", "sports").entity_topics
    assert "tcu-football" in plan_subject("TCU hosts Baylor at Amon G. Carter Stadium in rivalry game", "", "sports").entity_topics
    assert plan_subject("One year after 11-0 start, Texas A&M enters rivalry week as a cautionary tale", "", "sports").entity_topics == []
    assert "texas-am" in plan_subject("Texas A&M hosts No. 5 Texas at Kyle Field in rivalry game", "", "sports").entity_topics


def test_a_board_or_party_is_an_institution_not_a_person():
    """Nov 24, render 207: "board of education" got the people-and-teams photo bar, so the other-city check was off and a
    Georgia county's board of education building went on the Texas State Board of Education story."""
    from datetime import datetime, timezone
    from ftworthtv.images import place_words
    from ftworthtv.images.subject import photo_age_bar
    stamp = datetime(2026, 11, 24, tzinfo=timezone.utc)
    for name in ("board of education", "texas dems", "texas cyber command"):
        assert photo_age_bar(f"entity:{name}", stamp) == ""
        assert place_words(f"entity:{name}", stamp, ("georgia",)) == ("georgia",)
    assert photo_age_bar("entity:u2", stamp) and photo_age_bar("entity:ken paxton", stamp)


def test_a_named_politician_is_searched_for_not_the_capitol():
    """Nov 24, render 208: "Paxton drops series of high-profile Texas lawsuits after election loss" drew the Texas Capitol; a
    bare surname takes the full name the story gives ("Ken Paxton"), never a namesake."""
    from ftworthtv.images.subject import full_name
    body = "After losing the election, Attorney General Ken Paxton and his office have dropped a series of high-profile lawsuits."
    sp = plan_subject("Paxton drops series of high-profile Texas lawsuits after election loss", body, "politics")
    assert sp.primary == "Ken Paxton" and "capitol" not in sp.entity_topics
    assert full_name("Paxton", "Attorney General Paxton said.") == "Paxton"           # no first name in the story: unchanged
    assert full_name("TCU", "TCU fans cheered.") == "TCU"
    assert "capitol" in plan_subject("Texas lawmakers file bill to cut property taxes", "", "politics").entity_topics + \
        plan_subject("Texas lawmakers file bill to cut property taxes", "", "politics").fallback_topics


def test_quote_marks_do_not_hide_a_named_subject():
    """Nov 24, render 210: "entity:toys r us" against "Toys 'R' Us opens only standalone store in Fort Worth" was held."""
    from ftworthtv.images.subject import subject_fits
    assert subject_fits("Iconic toy retailer Toys 'R' Us opens only standalone store in Fort Worth", "", "business", "entity:toys r us")[0]
    assert not subject_fits("Iconic toy retailer opens only standalone store in Fort Worth", "", "business", "entity:toys r us")[0]


def test_a_columns_name_before_the_colon_is_not_a_subject():
    """Nov 25: the Fort Worth Report's "The Dish: Acquolina brings Italian fare to the slopes of Camp Bowie District" searched
    "Dish" and drew a 16th-century enamel dish in the British Museum."""
    from ftworthtv.images.subject import plan_subject
    plan = plan_subject("The Dish: Acquolina brings Italian fare to the slopes of Camp Bowie District",
                        "Next winter, thanks to Acquolina bringing its wood-fired pizzas to Fort Worth.", "business")
    assert "Dish" not in plan.search_names and "Acquolina" in plan.search_names
    assert "TCU" in plan_subject("TCU: Frogs fall to Baylor 70-62", "TCU lost to Baylor.", "sports").search_names


def test_a_teams_short_name_names_it_and_its_visits_are_not_its_games():
    """Nov 26, renders 266 and 269: "Cowboys vs. Eagles: Thanksgiving game info ..." was held ("headline no longer names
    'dallas cowboys'") and its picture was "Dallas Cowboys Players and Cheerleaders Visit Fort Sill"."""
    from ftworthtv.images.subject import plan_subject, provider_queries, subject_fits
    title = "Cowboys vs. Eagles: Thanksgiving game info, halftime show and national anthem singers"
    body = "The Dallas Cowboys host the Philadelphia Eagles on Thanksgiving."
    assert subject_fits(title, body, "sports", "entity:dallas cowboys")[0] is True
    assert subject_fits("Utah visits TCU, close to Big 12 title game", "", "sports", "entity:dallas cowboys")[0] is False
    pairs = provider_queries(plan_subject(title, body, "sports"), title, "sports")
    team = [q for q, lab in pairs if lab == "entity:dallas cowboys"]
    assert team and all("visit" in q[1] for q in team)
    visit = "Cowboys players visit Cook Children's patients on Thanksgiving week"
    pairs = provider_queries(plan_subject(visit, "The Dallas Cowboys visited patients.", "sports"), visit, "sports")
    assert all("visit" not in q[1] for q, lab in pairs if lab == "entity:dallas cowboys")


def test_an_airlines_picture_is_its_aircraft():
    """Nov 30, render 422: "American Airlines to bring more than 85 World War II veterans to Hawaii" drew a Flickr snapshot of a
    flight attendant and a passenger in a 1970s cabin."""
    from ftworthtv.images.subject import AIRCRAFT_WORDS, plan_subject, provider_queries
    t = "American Airlines to bring more than 85 World War II veterans to Hawaii for 85th anniversary of the attack on Pearl Harbor"
    plan = plan_subject(t, "American Airlines will transport more than 85 World War II veterans to Oahu.", "business")
    aa = [q for q, lab in provider_queries(plan, t, "business") if lab == "entity:american airlines"]
    assert aa and all(AIRCRAFT_WORDS in q[2] for q in aa)


def test_another_countys_agency_never_takes_fort_worths_courthouse_or_police_cars():
    """Dec 1, render 430: KVUE's "Dallas County Sheriff signs controversial agreement with ICE" drew the Tarrant County
    Courthouse from the sheriff's institution fallback."""
    from ftworthtv.images.subject import plan_subject
    dallas = plan_subject("Dallas County Sheriff signs controversial agreement with ICE",
                          "Sheriff Marian Brown signed the agreement with little fanfare.", "crime")
    assert "courthouse" not in dallas.fallback_topics and "police" not in dallas.fallback_topics
    arlington = plan_subject("Arlington police investigate shooting near park", "Arlington police said.", "crime")
    assert "police" not in arlington.fallback_topics
    tarrant = plan_subject("Tarrant County Sheriff signs agreement with ICE", "Sheriff Bill Waybourn signed it.", "crime")
    assert "courthouse" in tarrant.fallback_topics
    fw = plan_subject("Fort Worth police arrest man after chase", "Fort Worth police said.", "crime")
    assert fw.fallback_topics == ["police"]


def test_a_district_that_describes_a_person_is_not_the_photo_subject():
    """Dec 1, render 431: the Fort Worth Report's "Fort Worth ISD teen starts nonprofit collecting used shoes for people in need"
    drew a school bus at an Army post's school from the district's institution fallback."""
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.subject import describes_person, plan_subject
    t = "Fort Worth ISD teen starts nonprofit collecting used shoes for people in need"
    body = "Averly Rose Johnson, a student at FWISD's Paschal High School, was named to Junior Achievement's 18 Under 18 list."
    plan = plan_subject(t, body, "community")
    assert plan.fallback_topics == [] and plan.primary is None
    assert topics_for(f"{t} {body}".lower(), "community", "local", title=t) == []     # a profile: no skyline standing in
    assert describes_person("Fort Worth ISD", t) and describes_person("TCU", "TCU student killed in crash")
    board = plan_subject("Fort Worth ISD board votes to close schools", "The district voted Tuesday.", "community")
    assert board.mode == "institution" and "school-bus" in board.fallback_topics


def test_a_surname_that_is_a_buildings_generic_word_is_a_person():
    """Dec 1, render 444: TCU's "Hall Tabbed Big 12 Freshman of the Week" (Jessie-May Hall) drew Bass Performance Hall."""
    from ftworthtv.images.subject import full_name, plan_subject
    t = "Hall Tabbed Big 12 Freshman of the Week"
    b = ("FORT WORTH – Jessie-May Hall announced herself as one of the country's top first-year players across TCU's stay "
         "along the Florida gulf coast, and the Big 12 Conference accordingly took notice.")
    plan = plan_subject(t, b, "sports")
    assert "bass-hall" not in plan.entity_topics and "city-hall" not in plan.entity_topics
    assert plan.primary == "Jessie-May Hall" and full_name("Hall", b) == "Jessie-May Hall"
    assert plan_subject("Bass Hall announces 2027 Broadway season", "Bass Performance Hall announced its season.", "culture").entity_topics == ["bass-hall"]


def test_a_person_arriving_as_a_role_is_a_job_changing_hands_and_who_qualifies_is_not_sports():
    """Dec 1, render 446: the City of Fort Worth's "McNamara returns to Fort Worth Convention Center as general manager" drew the
    convention center (June 2016), and NBC 5's "Who qualifies for the Amazon returns settlement?" was filed as sports."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import happened
    from ftworthtv.models import Story
    assert happened("McNamara returns to Fort Worth Convention Center as general manager")
    assert happened("Former Cowboys star joins TCU as assistant coach")
    assert not happened("Fort Worth Convention Center returns as host of rodeo finals")
    amazon = Story(id="a", source="NBC 5 DFW", source_kind="rss",
                   title="Deadline to file claim for Amazon returns settlement is Dec. 1. Who qualifies and what to know",
                   summary="Who qualifies for the Amazon returns settlement? Shoppers could be eligible for a payment.", url="https://x/4112659/")
    assert infer_category(amazon) != "sports"
    aledo = Story(id="b", source="WFAA", source_kind="rss", title="Aledo qualifies for state with win over Argyle",
                  summary="Aledo qualifies for state.", url="https://x/1")
    assert infer_category(aledo) == "sports"


def test_render_748_a_street_name_needs_the_city_in_the_photo_name():
    """Dec 11, render 748: the Fort Worth Business Press's "Howdy, Fort Worth! Howdy Honey Brings Its Coffee and Bakery Concept to
    North Main" searched "North Main" and drew "100 North Main Street, Winston-Salem" (a North Carolina office tower)."""
    from ftworthtv.images.subject import is_street, plan_subject, provider_queries
    assert is_street("North Main") and is_street("Main Street") and is_street("University Drive") and is_street("W. Magnolia Ave.")
    assert is_street("Camp Bowie Boulevard") and is_street("N. Main")
    assert not is_street("Howdy Honey") and not is_street("Dickies Arena") and not is_street("Main Event") and not is_street("Mainstay")
    title = "Howdy, Fort Worth! Howdy Honey Brings Its Coffee and Bakery Concept to North Main"
    summary = ("Fort Worth, TEXAS – LanCarte Commercial’s Laurie Carter and Brittany Doyle, CCIM, have facilitated a 1,143-square-foot "
               "seven-year lease for Howdy Honey at 1500 N. Main St., Suite 115, in Fort Worth, bringing the coffee shop and "
               "micro-bakery to a new market. First established in downtown Grapevine, Howdy Honey is known for its handcrafted "
               "coffee, house-made syrups and fresh sourdough baked daily. The concept pairs a neighborhood coffee shop atmosphere "
               "with an in-house bakery focused on fresh, thoughtfully made offerings. “Howdy Honey is a great addition to the North "
               "Main Street corridor. It’s exciting to help a locally established DFW business expand into a new community, and we’re "
               "looking forward to seeing them become part of the Fort Worth market,” said Brittany Doyle, CCIM, of LanCarte "
               "Commercial. “I grew up in Grapevine and now call Fort Worth home, so bringing our second Howdy…")
    plan = plan_subject(title, summary, "food")
    assert "North Main" in plan.search_names
    assert is_street("Main")                                                # "1500 N. Main St." alone gives the plan "Main"
    local = [q for q, label in provider_queries(plan, title, "food", people_allowed=True, city="Fort Worth") if label == "entity:north main"]
    assert local and all("fort worth" in q[2] for q in local)              # Fort Worth's North Main, never Winston-Salem's
    elsewhere = [q for q, label in provider_queries(plan, title, "food", people_allowed=True, city="") if label == "entity:north main"]
    assert elsewhere == []                                                  # no city to check a street against: no search
    honey = [q for q, label in provider_queries(plan, title, "food", people_allowed=True, city="Fort Worth") if label == "entity:howdy honey"]
    assert honey and all("fort worth" not in q[2] for q in honey)           # the shop itself is still searched by its name


def test_render_817_a_partly_sunny_day_that_turns_to_likely_rain_is_shown_as_rain(settings, tmp_path, monkeypatch):
    """Dec 13, render 817: the NWS forecast "Partly Sunny then Rain Showers, high near 57" (rain chance 87%, "rain showers after
    noon") went on the card with the downtown skyline under a cloudless blue sky: the picture followed the sky named first."""
    from ftworthtv import images
    from ftworthtv.images.subject import period_weather, subject_fits, weather_topics
    from ftworthtv.models import PostCopy, PostDraft, Story
    from ftworthtv.state import State
    text = "fort worth forecast for sunday, december 13 partly sunny then rain showers none"
    assert weather_topics(period_weather(text))[0] == "rain"
    assert weather_topics(text)[0] == "sunshine"                 # a station's headline still keeps the order it names
    for later in ("Rain Showers Likely", "Showers And Thunderstorms", "Rain"):
        assert weather_topics(period_weather(f"Mostly Sunny then {later}"))[0] == "rain", later
    for chance in ("Slight Chance Rain Showers", "Chance Rain Showers", "Isolated Showers And Thunderstorms", "Scattered Showers"):
        assert weather_topics(period_weather(f"Partly Sunny then {chance}"))[0] == "sunshine", chance
    assert weather_topics(period_weather("Rain Showers then Partly Sunny"))[0] == "rain"
    assert weather_topics(period_weather("Patchy Fog then Sunny"))[0] == "clouds"
    title = "Fort Worth forecast for Sunday, December 13"
    body = ("Today: Partly Sunny then Rain Showers, high near 57°F. Wind 5 to 15 mph N. Rain chance 87%. Tonight: Chance Rain "
            "Showers then Mostly Cloudy, low near 35°. Rain showers after noon. Partly sunny. High near 57, with temperatures "
            "falling to around 54 in the afternoon. North wind 5 to 15 mph, with gusts as high as 25 mph. Chance of precipitation "
            "is 90%. New rainfall amounts between a tenth and quarter of an inch possible.")
    ok, why = subject_fits(title, body, "weather", "beat:sunshine", kind="nws_forecast")
    assert not ok and "sunshine photo does not show these conditions" in why
    assert subject_fits(title, body, "weather", "beat:rain", kind="nws_forecast")[0]
    sunny = "Today: Sunny, high near 60°F. Wind 5 mph S. Tonight: Partly Cloudy then Rain Showers, low near 45°."
    assert subject_fits(title, sunny, "weather", "beat:sunshine", kind="nws_forecast")[0]   # tonight's rain is tonight's
    # the card's picture is asked of the rain topic first
    asked = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    monkeypatch.setattr("ftworthtv.images.library.pick", lambda root, topics, **k: asked.append(list(topics)) or None)
    story = Story(id="forecast-2026-12-13", source="National Weather Service Fort Worth", source_kind="nws_forecast", title=title,
                  summary=body, url="https://forecast.weather.gov/MapClick.php?lat=32.7555&lon=-97.3308", category="weather",
                  official=True, extra={"high": 57, "short": "Partly Sunny then Rain Showers", "low": 35, "pop": 87,
                                        "icon": "https://api.weather.gov/icons/land/day/bkn/rain_showers,90?size=medium"})
    copy = PostCopy(category="weather", headline="Fort Worth forecast: partly sunny then rain showers, high near 57",
                    caption="Rain showers after noon.", image_query="Fort Worth skyline")
    images.plan_image(PostDraft(story=story, copy=copy, writer="template"), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asked and asked[0][0] == "rain", asked


def test_render_823_a_film_studio_at_the_box_office_is_the_studio_never_a_shop_with_its_name():
    """Dec 13, render 823: Variety's Universal box-office milestone drew a Universal Store clothing shop in Perth, Australia."""
    import re
    from ftworthtv.images.subject import STUDIO_WORDS, film_studio, provider_queries
    title = "Universal Crosses $2 Billion at the Domestic Box Office, Becoming First Studio to Reach Milestone in 2026"
    body = ("Universal has officially surpassed $2 billion at the domestic box office, becoming the first studio to reach the "
            "milestone in 2026 with less than a month until the new year.")
    assert film_studio("Universal", title)
    assert film_studio("Warner Bros.", "Warner Bros. Tops the Box Office Again With 'Minecraft 2'")
    assert film_studio("Disney", "Disney's 'Zootopia 2' Crosses $1 Billion at the Global Box Office")
    assert not film_studio("Universal", "Universal Music Group signs Fort Worth rapper")     # a record label's story
    assert not film_studio("Universal", "Universal Orlando opens new holiday parade")          # a theme park's story
    assert not film_studio("Sony", "Sony raises PlayStation 5 price again")                   # the electronics maker
    assert not film_studio("Delta", "Delta adds 12 daily flights from DFW to new film festival")   # not a studio
    plan = plan_subject(title, body, "culture")
    queries = provider_queries(plan, title, "culture")
    assert queries and all(STUDIO_WORDS in words for (_, _, words), _ in queries), queries

    def found(file_title: str) -> bool:                # read as find_photo reads a file title against the words it requires
        plain = " " + re.sub(r"[\s_\-,.:;()'’\"]+", " ", file_title.lower()).strip() + " "
        (_, _, words), _ = queries[0]
        return all(any(f" {alt} " in plain for alt in w.split("|")) for w in words)

    assert not found("Universal Store Booragoon, 2026 (01).jpg")
    assert not found("Universal_Store_Booragoon,_2026_(01).jpg")
    assert not found("Universal Music Group headquarters, Santa Monica.jpg")
    assert found("Universal Studios Hollywood globe 2024.jpg")
    assert found("Universal Pictures water tower, Universal City.jpg")
    # a record label's story still searches the name alone
    music = "Universal Music Group signs Fort Worth rapper"
    for (_, _, words), _ in provider_queries(plan_subject(music, "", "culture"), music, "culture"):
        assert STUDIO_WORDS not in words


def test_render_861_a_name_that_runs_on_across_for_is_searched_whole():
    # Dec 14, render 861: CBS News Texas's "11 Days of Giving: How LifeLine for Families makes a difference in Grand Prairie"
    # searched "LifeLine" alone and drew "Lifeline of human", a gnarled roadside tree in India
    from ftworthtv.images.subject import provider_queries
    title = "11 Days of Giving: How LifeLine for Families makes a difference in Grand Prairie"
    body = ("CBS News Texas is joining forces with Tom Thumb Albertsons to spotlight 11 local non-profits making a major "
            "difference in communities across North Texas. LifeLine for Families is one of them. Vivian Morris is the "
            "executive director for LifeLine for Families.")
    found = entities(title, body)
    assert "LifeLine for Families" in found and "LifeLine" not in found
    plan = plan_subject(title, body, "community")
    words = {q[2] for q, label in provider_queries(plan, title, "community", people_allowed=True, city="Grand Prairie")
             if label == "entity:lifeline for families"}
    assert words and all(w[0] == "lifeline for families" for w in words), words
    assert not any(label == "entity:lifeline" for _, label in provider_queries(plan, title, "community", people_allowed=True))
    # names the story writes whole, capitals and all
    assert "Habitat for Humanity" in entities("Fort Worth family gets the keys to their new Habitat for Humanity home",
                                              "Habitat for Humanity of Fort Worth handed over the keys on Saturday.")
    assert "Toys for Tots" in entities("Mansfield ISD presents check donations to Toys for Tots",
                                       "Mansfield ISD students raised money for Toys for Tots this month.")
    # the text must write the name: a lowercase phrase, or no text at all, joins nothing
    assert "LifeLine for Families" not in entities(title, "The group is a lifeline for families in Grand Prairie.")
    assert "LifeLine for Families" not in entities(title)
    # a place before "for" is where something goes, a holiday or a day after it is when, and a generic word left alone once
    # the capitalised common word goes is any town's center
    assert not any("for" in e.split() for e in entities("Frogs Head to Lubbock for Thanksgiving Showdown",
                                                        "TCU heads to Lubbock for Thanksgiving to face Texas Tech."))
    assert "Center for Women" not in entities("JPS opens Health Center for Women, the latest master facility plan completion",
                                              "JPS Health Network opened the JPS Health Center for Women on Monday.")
    assert "Fort Worth for Friday" not in entities("Storms expected in Fort Worth for Friday night",
                                                   "Storms are expected in Fort Worth for Friday night games.")


def test_render_862_a_holidays_day_is_never_a_photo_subject():
    # Dec 14, render 862: Variety's "Andy Cohen and Anderson Cooper Officially Returning to CNN for 10th New Year’s Eve Special
    # Together" searched "New Year Eve" and drew "New year eve and foods for celebrations", a 2024 home party table
    from ftworthtv.images.subject import provider_queries
    title = "Andy Cohen and Anderson Cooper Officially Returning to CNN for 10th New Year’s Eve Special Together"
    body = "Andy Cohen and Anderson Cooper will host CNN's New Year's Eve Live for a 10th year together, the network said."
    found = entities(title, body)
    assert "CNN" in found and not any("Eve" in e or "Year" in e for e in found), found
    plan = plan_subject(title, body, "entertainment")
    labels = [label for _, label in provider_queries(plan, title, "entertainment", people_allowed=True)]
    assert not any("eve" in label.split(":")[-1].split() for label in labels), labels
    # what a holiday's day leaves once its first word goes is no name: "Year Eve", a lone "Eve" or "Day"
    found = entities("New Year's Eve fireworks return to Sundance Square",
                     "Sundance Square will host fireworks at midnight on New Year's Eve, the downtown district said.")
    assert found == ["Sundance Square"], found
    assert entities("Christmas Eve church services across Tarrant County",
                    "Churches across Tarrant County will hold Christmas Eve services.") == ["Tarrant County"]
    assert entities("Thanksgiving Day parade returns downtown", "The Thanksgiving Day parade returns downtown on Thursday.") == []
    assert entities("Dallas family escapes devastating Thanksgiving Day fire",
                    "A Dallas family escaped a fire on Thanksgiving Day.") == ["Dallas"]
    assert "Small Business Saturday" not in entities(
        "North Texas shops hope personal touch wins over shoppers on Small Business Saturday",
        "North Texas shop owners hope a personal touch wins over shoppers on Small Business Saturday.")
    # inside a longer name the day stays part of that name
    assert "Veterans Day Parade" in entities("Veterans Day Parade in Fort Worth canceled",
                                             "The Veterans Day Parade in Fort Worth was canceled because of rain.")
    assert any("Thanksgiving Day Parade" in e for e in entities(
        "Macy's Thanksgiving Day Parade draws record crowd", "The Macy's Thanksgiving Day Parade drew a record crowd."))
    # a possessive name owns its day (Macy's parade, Nov 25); a place's day is still only when
    names = plan_subject("Hold Your Turkeys! Macy’s 100th Thanksgiving Day Parade Has Been Postponed: Here’s the New Date",
                         "Macy’s 100th Thanksgiving Day parade will be postponed to Saturday.", "events").search_names
    assert any(n.startswith("Macy") and "Thanksgiving" in n for n in names), names
    assert entities("Fort Worth’s Fourth of July fireworks return to Panther Island",
                    "Fort Worth’s Fourth of July fireworks return to Panther Island Pavilion.") == ["Fort Worth", "Panther Island"]


def test_render_887_an_empty_search_phrase_searches_for_nothing(settings, monkeypatch):
    """Dec 15, render 887: WFAA's story on another North Texas city's hemp-shop rules had no search phrase, and the beat search
    ran "commons:" with nothing after it: Commons answered with any file at all, a young dragonfly in Mannheim."""
    from ftworthtv.images import providers
    dragonfly = providers.PhotoCandidate(
        id="commons-49859205", url="https://upload.wikimedia.org/dragonfly.jpg", credit="Photo: Andreas Eichler via Wikimedia Commons",
        license="wikimedia-cc", provider="wikimedia", title="File:2016.06.10.-04-Kirschgartshaeuser Schlaege Mannheim--Plattbauch-junges Maennchen.jpg",
        source_url="https://commons.wikimedia.org/wiki/File:2016.06.10.-04-Kirschgartshaeuser_Schlaege_Mannheim--Plattbauch-junges_Maennchen.jpg",
        width=1200, height=800)
    calls = []
    monkeypatch.setattr(providers, "search_wikimedia", lambda q, **k: (calls.append(q), [dragonfly])[1])
    monkeypatch.setattr(providers, "search_wikimedia_category", lambda q, **k: (calls.append(q), [dragonfly])[1])
    monkeypatch.setattr(providers, "search_openverse", lambda q, s=None, **k: (calls.append(q), [dragonfly])[1])
    monkeypatch.setattr(providers, "_PROVIDERS_DOWN", set())
    monkeypatch.setattr(providers, "_search_started", [])
    for q in ("commons:", "commons:   ", "commons: 2026", "fresh:", "category: ", "   "):
        assert providers._search(q, settings) == [], q
    assert calls == []
    assert providers._search("commons:THC shop", settings) == [dragonfly]    # a phrase still searches
    assert calls == ["THC shop"]


def test_render_922_an_institution_reacting_in_an_as_clause_is_not_the_subject():
    """Dec 16, render 922: KENS 5's "Bexar County screwworm cases put ranchers, pet owners on alert as Texas lawmakers call for
    urgent federal action" drew the Texas Capitol for "lawmakers". Lawmakers who call for, urge or weigh something in a
    trailing "as ..." clause are the reaction to the headline's news; an institution that acts there is the news itself."""
    from ftworthtv.images.subject import reaction_clause
    title = "Bexar County screwworm cases put ranchers, pet owners on alert as Texas lawmakers call for urgent federal action"
    body = "The latest case of New World screwworm in Bexar County was detected in a dog."
    assert reaction_clause(title) == " as Texas lawmakers call for urgent federal action"
    plan = plan_subject(title, body, "other")
    assert plan.mode == "beat" and "capitol" not in plan.entity_topics + plan.fallback_topics, plan
    assert subject_fits(title, body, "other", "topic:capitol")[0] is False        # the queue holds the Capitol card now
    # the district closing schools is the news; the lawmakers weighing vouchers are not its picture
    fwisd = plan_subject("Fort Worth ISD to close schools as Texas lawmakers weigh vouchers", "", "community")
    assert fwisd.mode == "institution" and fwisd.fallback_topics == ["school-bus", "schools"] and "capitol" not in fwisd.entity_topics
    gas = plan_subject("Gas prices climb across North Texas as Texas lawmakers weigh a fuel tax holiday", "", "business")
    assert "capitol" not in gas.entity_topics + gas.fallback_topics
    # lawmakers who are the headline's own subject keep the Capitol, and a council that acts in the clause keeps City Hall
    own = plan_subject("Texas lawmakers call for urgent federal action on screwworm", "", "other")
    assert own.mode == "institution" and own.fallback_topics == ["capitol"]
    assert reaction_clause("Water bills to rise as Fort Worth City Council approves rate hike") == ""
    assert "city-hall" in plan_subject("Water bills to rise as Fort Worth City Council approves rate hike", "", "politics").entity_topics
    # a headline with no news of its own before "as", a role after "as", and Title Case keep every name
    assert reaction_clause("Fort Worth mourns as Mayor Mattie Parker calls for unity") == ""
    assert reaction_clause("Fort Worth names Jane Doe as Police Chief") == ""
    assert reaction_clause("Bexar County Screwworm Cases Put Ranchers On Alert As Texas Lawmakers Call For Federal Action") == ""
    assert reaction_clause("") == ""


def test_render_925_a_performer_booked_for_a_game_is_the_performer_never_the_teams_arena():
    """Dec 16, render 925: Billboard's "Riley Green to Headline NHL Stadium Series Outdoor Game in Texas" (the country singer's
    set in the first intermission of the Stars and the Golden Knights at AT&T Stadium on Feb. 20) drew the Stars' ice inside
    the American Airlines Center from "NHL". A performer booked to headline, perform or sing at a game is the subject (U2's
    Arlington stop searched for U2, never the stadium), and an outdoor game is never played in the team's arena."""
    from ftworthtv.images.library import topic_excluded, topics_for
    from ftworthtv.images.subject import performer_booked
    title = "Riley Green to Headline NHL Stadium Series Outdoor Game in Texas"
    body = ("Riley Green is set to headline the NHL Stadium Series Outdoor Game in Texas in February. Green will perform during "
            "the first intermission of the Feb. 20 game at AT&T Stadium in Arlington, Texas. There, the Dallas Stars will take "
            "on the Vegas Golden Knights.")
    for cat in ("sports", "events"):
        plan = plan_subject(title, body, cat)
        assert plan.mode == "search" and plan.primary == "Riley Green" and not plan.entity_topics, plan
        assert not {"stars-ice", "aac"} & set(topics_for(f"{title} {body}", cat, "local", title=title))
    # a performer booked for a game, a festival or a stage: to headline, perform, sing the anthem, play the halftime show
    for name, t in (("Riley Green", title), ("Riley Green", "Green to headline NHL Stadium Series game at AT&T Stadium"),
                    ("George Strait", "George Strait to perform at AT&T Stadium in June"),
                    ("Pat Green", "Pat Green to sing national anthem before Rangers opener"),
                    ("Mariah Carey", "Mariah Carey Set to Sing National Anthem at 2027 Super Bowl"),
                    ("Kirk Franklin", "Kirk Franklin headlines special holiday concert in Arlington"),
                    ("Leon Bridges", "Leon Bridges to play the halftime show at the Cotton Bowl")):
        assert performer_booked(name, t), (name, t)
    # a player who leads, scores or plays the hero is the game's own subject, and a tour's colon title books nobody
    for name, t in (("Dak Prescott", "Dak Prescott leads Cowboys past Eagles at AT&T Stadium"),
                    ("Cooper Flagg", "Cooper Flagg scores 33 as Mavs keep Warriors winless since Curry's injury"),
                    ("Jake Oettinger", "Jake Oettinger plays the hero as Stars beat Avalanche"),
                    ("Ty Myers", "Ty Myers: The Legal Tour 2026 at Dickies Arena"),
                    ("Joe Henley", title), ("Riley Green", ""), ("", title)):
        assert not performer_booked(name, t), (name, t)
    anthem = plan_subject("Pat Green to sing national anthem before Rangers opener", "", "sports")
    assert anthem.mode == "search" and anthem.primary == "Pat Green" and not anthem.entity_topics, anthem
    george = plan_subject("George Strait to perform at AT&T Stadium in June", "", "events")
    assert george.mode == "search" and george.primary == "George Strait" and "att-stadium" not in george.entity_topics, george
    # the players and the tour stop keep their pictures
    assert plan_subject("Dak Prescott leads Cowboys past Eagles at AT&T Stadium", "", "sports").entity_topics == ["att-stadium"]
    assert plan_subject("Ty Myers: The Legal Tour 2026 at Dickies Arena", "", "events").entity_topics == ["dickies-arena"]
    # an outdoor game is played in a football or baseball stadium, never in the team's arena; a home game keeps the ice
    outdoor = plan_subject("Stars, Golden Knights to meet in NHL Stadium Series outdoor game at AT&T Stadium", "", "sports")
    assert outdoor.mode == "entity" and outdoor.entity_topics[0] == "att-stadium" and "stars-ice" not in outdoor.entity_topics
    for t in ("Stars to host Blues in the 2027 Winter Classic", "NHL Stadium Series returns to Texas",
              "Stars win outdoor game in front of 70,000"):
        assert topic_excluded("stars-ice", t) and topic_excluded("aac", t), t
    assert not topic_excluded("stars-ice", "Dallas Stars beat Predators 4-2")
    assert plan_subject("Dallas Stars beat Predators 4-2", "", "sports").entity_topics == ["stars-ice"]


def test_render_928_a_booked_performer_is_the_only_name_searched():
    """Dec 16, render 928: WFAA's "Riley Green to headline entertainment at 2027 NHL Stadium Series game at AT&T Stadium" planned
    a search for Riley Green, found no picture of him, and the search went on to the next name: "NHL Stadium Series" drew the
    2019 Flyers-Penguins game in Philadelphia. A booked performer is the only name searched: the performer's picture or none."""
    from ftworthtv.images.subject import provider_queries
    title = "Riley Green to headline entertainment at 2027 NHL Stadium Series game at AT&T Stadium"
    body = ("Riley Green will perform during the first intermission as the Dallas Stars and Vegas Golden Knights face off in "
            "the outdoor game at AT&T Stadium.")
    for cat in ("sports", "events"):
        plan = plan_subject(title, body, cat)
        assert plan.mode == "search" and plan.primary == "Riley Green" and not plan.entity_topics, plan
        assert plan.search_names == ["Riley Green"], plan.search_names
        assert provider_queries(plan, title, cat, people_allowed=False, city="Fort Worth") == []
        labels = [lab for _, lab in provider_queries(plan, title, cat, people_allowed=True, city="Fort Worth")]
        assert labels and all(lab == "entity:riley green" for lab in labels), labels
    # Billboard's version of the same booking, and the other bookings, search for the performer alone
    for name, t in (("Riley Green", "Riley Green to Headline NHL Stadium Series Outdoor Game in Texas"),
                    ("George Strait", "George Strait to perform at AT&T Stadium in June"),
                    ("Pat Green", "Pat Green to sing national anthem before Rangers opener"),
                    ("Kirk Franklin", "Kirk Franklin headlines special holiday concert in Arlington")):
        assert plan_subject(t, "", "events").search_names == [name], t
    # a player's story keeps the team and the venue it names
    dak = plan_subject("Dak Prescott leads Cowboys past Eagles at AT&T Stadium", "", "sports")
    assert dak.entity_topics == ["att-stadium"] and "Dak Prescott" in dak.search_names, dak


def test_render_974_a_shopping_center_named_like_a_station_is_never_the_depot():
    """Dec 17, render 974: "New Era Companies Announces Academy Sports + Outdoors Lease at Cleburne Station" drew Cleburne's Amtrak
    depot ("Cleburne_Station.jpg"): a retail site named like a station must show shops or the site; a rail story keeps the station."""
    from ftworthtv.images.subject import RETAIL_SITE_WORDS, plan_subject, provider_queries
    title = "New Era Companies Announces Academy Sports + Outdoors Lease at Cleburne Station"
    plan = plan_subject(title, "New Era Companies has signed a lease with Academy Sports + Outdoors for a new store at Cleburne "
                               "Station, a 52-acre mixed-use development.", "business")
    station = [words for (q, _, words), label in provider_queries(plan, title, "business", people_allowed=True)
               if label == "entity:cleburne station"]
    assert station and all(RETAIL_SITE_WORDS in words for words in station)
    plain = " cleburne station jpg "
    assert all(not all(any(f" {alt} " in plain for alt in w.split("|")) for w in words) for words in station)
    rail = "Amtrak adds a platform at Cleburne Station"
    rail_plan = plan_subject(rail, "The Texas Eagle stops at Cleburne Station.", "traffic")
    kept = [words for (q, _, words), label in provider_queries(rail_plan, rail, "traffic", people_allowed=True)
            if label == "entity:cleburne station"]
    assert all(RETAIL_SITE_WORDS not in words for words in kept)


def test_render_1173_an_app_in_a_crime_story_is_how_it_happened_never_the_picture():
    """Dec 22, render 1173: NBC 5's "ChatGPT search gives Fort Worth woman new hope in brother's cold case" (a 1992 murder Fort
    Worth's cold case unit is looking at again) searched "ChatGPT" and drew "Strawberries denoised by ChatGPT", a bowl of
    strawberries. An app, a chatbot or a website in a crime or breaking story is how someone found or did something: never searched,
    and the story is planned as if its headline did not name it. A file an AI made or reworked is never a photograph."""
    from ftworthtv.images.providers import PhotoCandidate, ai_made, not_a_photo
    from ftworthtv.images.subject import online_tool, provider_queries
    title = "ChatGPT search gives Fort Worth woman new hope in brother's cold case"
    body = ("Shon Battles says a ChatGPT search revealed a Crime Stoppers report with details she never knew. Police are now taking a "
            "second look at the case.")
    plan = plan_subject(title, body, "crime")
    assert "ChatGPT" not in plan.entities and plan.primary != "ChatGPT" and plan.mode == "beat"
    assert not any(label == "entity:chatgpt" for _, label in provider_queries(plan, title, "crime", people_allowed=True, city="Fort Worth"))
    robbery = plan_subject("Man arrested after Facebook Marketplace robbery in Arlington", "", "crime")
    assert "Facebook Marketplace" not in robbery.search_names
    assert online_tool("ChatGPT") and online_tool("Facebook  Marketplace") and online_tool("TikTok") and not online_tool("Fort Worth")
    assert not online_tool("Smuggling Ring") and not online_tool("Ring of Honor")

    def cand(name):
        return PhotoCandidate(id="x", url="https://upload.wikimedia.org/x.jpg", credit="Alexis Jazz", license="CC0", provider="wikimedia",
                              source_url="https://commons.wikimedia.org/wiki/File:" + name.replace(" ", "_"), title=name)
    assert not_a_photo(cand("Strawberries denoised by ChatGPT, lightened with GIMP.jpg"))
    assert ai_made("AI-generated portrait of a cowboy.jpg") and ai_made("Fort Worth skyline made with Midjourney.png")
    assert ai_made("Courthouse upscaled using Stable Diffusion.jpg")
    for ok in ("Sam Altman at TechCrunch Disrupt 2019.jpg", "Made in Tarrant bakery bread.jpg", "Hand made by artisans in Fort Worth.jpg",
               "Stockyards photo edited in Lightroom.jpg", "Created in 1920 courthouse.jpg"):
        assert not ai_made(ok), ok



def test_render_1184_a_character_someone_plays_is_never_the_picture():
    """Dec 23, render 1184: CBS News Texas's "After receiving a kidney from his son, North Texas man becomes Santa to give back
    the gift of joy" searched "Santa Claus" and drew a store's saxophone-playing Santa figure from Commons."""
    from ftworthtv.images.subject import played_role, plan_subject, provider_queries
    title = "After receiving a kidney from his son, North Texas man becomes Santa to give back the gift of joy"
    body = ("A North Texas man who received a life-saving kidney transplant from his son is giving back this Christmas by "
            "dressing up as Santa Claus and spreading holiday cheer, including at the Fort Worth hospital.")
    assert played_role("Santa", title, body) and played_role("Santa Claus", "", body)
    assert played_role("Grinch", "Arlington officer dresses as the Grinch to hand out candy canes")
    assert played_role("Santa Claus", "Fort Worth firefighter plays Santa Claus for kids at Cook Children's")
    assert played_role("Santa", "Meet the Santa impersonator who has worked Fort Worth malls for 30 years")
    assert not played_role("Santa", "Santa visits the Fort Worth Zoo on Saturday")
    assert not played_role("Santa", "Photos with Santa return to Sundance Square")
    assert not played_role("Santa Claus", "Where to see Santa Claus in Fort Worth this weekend")
    assert not played_role("Ray Lewis", title, body)
    plan = plan_subject(title, body, "community")
    assert plan.private and not plan.search_names and not plan.entity_topics and not plan.fallback_topics
    assert provider_queries(plan, title, "community") == []
    for visit in ("Fort Worth families line up for photos with Santa at Sundance Square", "Where to see Santa in Fort Worth this weekend"):
        assert "Santa" in plan_subject(visit, "", "events").search_names, visit      # a visit from Santa keeps its Santa


def test_render_1285_an_office_before_a_full_name_is_the_job_never_the_name():
    """Dec 25, render 1285: NBC 5's "Gov. Greg Abbott grants Christmas pardons to four Texans" searched "Gov Greg Abbott" all
    evening, and a file must carry the searched name: Commons names its files "Greg Abbott ...", so no search could verify one."""
    from ftworthtv.images.subject import drop_office, provider_queries
    title = "Gov. Greg Abbott grants Christmas pardons to four Texans"
    body = "Texas Gov. Greg Abbott on Wednesday granted pardons to four Texans, his office announced."
    plan = plan_subject(title, body, "politics")
    assert plan.search_names == ["Greg Abbott"] and plan.primary == "Greg Abbott"
    required = [words for (query, _excluded, words), _label in provider_queries(plan, title, "politics", people_allowed=True)]
    assert required and all(words == ("greg abbott",) for words in required)
    # an office (and the place or rank before it) is dropped when a first name and a surname follow
    for name, person in (("Texas Gov Greg Abbott", "Greg Abbott"), ("Governor Greg Abbott", "Greg Abbott"),
                         ("Lt Gov Dan Patrick", "Dan Patrick"), ("U.S Sen Ted Cruz", "Ted Cruz"),
                         ("Fort Worth Mayor Mattie Parker", "Mattie Parker"), ("Tarrant County Judge Tim O'Hare", "Tim O'Hare"),
                         ("Attorney General Ken Paxton", "Ken Paxton"), ("Fort Worth Police Chief Eddie Garcia", "Eddie Garcia"),
                         ("Mayor Pro Tem Carlos Flores", "Carlos Flores"), ("Former President Donald Trump", "Donald Trump"),
                         ("Rep Craig Goldman", "Craig Goldman"), ("Dallas Mayor Eric Johnson", "Eric Johnson")):
        assert drop_office(name) == person, name
    # a brand, a road, an award, a rapper and a team's coach keep their whole name
    for name in ("Dr Pepper", "Coach Outlet Store", "President George Bush Turnpike", "Governor Greg Abbott Award",
                 "Chief Keef", "Cowboys Coach Brian Schottenheimer", "Mayor", "Gov"):
        assert drop_office(name) == name, name
    # a titled surname reads its first name from the story, with or without the title's period
    abbott = "Texas Gov. Greg Abbott signed the bill Tuesday."
    assert plan_subject("Gov. Abbott signs bill on THC", abbott, "politics").search_names[0] == "Greg Abbott"
    assert plan_subject("Sen. Cruz blasts THC ban", "U.S. Sen. Ted Cruz said Monday.", "politics").search_names[0] == "Ted Cruz"
    # the mayor's own library portrait still leads, and City Hall no longer follows her name (it never stands in for her)
    mayor = plan_subject("Fort Worth Mayor Mattie Parker will deliver her last state of the city speech", "", "politics")
    assert mayor.mode == "entity" and mayor.entity_topics == ["mattie-parker"] and mayor.search_names == ["Mattie Parker"]


def test_render_1412_a_person_named_by_their_school_is_the_person_never_the_campus():
    """Dec 28, render 1412: WFAA's "Historian from UT Arlington returned from Cuba days before strike" was drafted with the
    library's Trimble Hall: the school says who the historian is, and Cuba is where he had been. His picture or none."""
    from ftworthtv.images.library import city_view_misfit, person_by_school, topics_for
    from ftworthtv.images.subject import describes_person, named_country
    title = "Historian from UT Arlington returned from Cuba days before strike"
    body = "The historian has spent 25 years studying and photographing the people of Cuba."
    assert describes_person("UT Arlington", title)
    plan = plan_subject(title, body, "other")
    # no campus, no search for Cuba, and no search for the school once Cuba is set aside: no picture at all
    assert plan.primary is None and plan.entity_topics == [] and plan.fallback_topics == [], plan
    assert plan.mode == "institution" and plan.search_names == [], plan
    assert person_by_school(title, "other") and city_view_misfit(title, "other")   # no "Arlington Texas downtown" either
    assert not {"uta", "arlington", "skyline", "downtown"} & set(topics_for(f"{title} {body}", "other", "local", title=title))
    # the other order ("teen from Fort Worth ISD"), and a scholar by the school's name either way
    assert describes_person("Fort Worth ISD", "Teen from Fort Worth ISD starts nonprofit")
    assert describes_person("UTA", "UTA professor weighs in on the strikes")
    assert describes_person("TCU", "Professor at TCU explains what the strikes mean")
    assert not topics_for("Teen from Fort Worth ISD starts nonprofit", "community", "local",
                          title="Teen from Fort Worth ISD starts nonprofit")          # no school bus for her
    # HEB ISD's students are the district's, never the H-E-B grocery's
    heb = "Turkey? No thanks. HEB ISD students dish out Thanksgiving favorites, family traditions"
    assert "heb" not in topics_for(heb, "community", "local", title=heb)
    # a student held at school is the student; the police the headline names stay (and a bus that crashes: render 645)
    arrest = "Chisholm Trail High School student arrested, weapon found after initial search comes up empty, police say"
    got = topics_for(arrest, "crime", "local", title=arrest)
    assert "police" in got and not {"school-bus", "schools"} & set(got), got
    # a scholar's grant, study or award at the school stays the school's news: render 1191 went out with the campus
    grant = "UT Arlington researcher awarded $1.05M to study childhood brain cancer"
    assert not describes_person("UT Arlington", grant) and not person_by_school(grant, "other")
    assert plan_subject(grant, "", "other").entity_topics == ["uta"]
    assert "uta" in topics_for(grant, "other", "local", title=grant)
    assert plan_subject("UTA opens new science building", "", "community").entity_topics == ["uta"]
    # "at" names a scholar's school, never a volunteer's food bank; and a team's player is the team's news
    assert not describes_person("Tarrant Area Food Bank", "Volunteers at Tarrant Area Food Bank pack holiday meals")
    assert not person_by_school("UTA professor weighs in on the strikes", "sports")
    # a country in a headline is where it happens, never searched for its picture, and never leaves a place as the subject
    cup = plan_subject("USA to co-host 2031 FIFA Women's World Cup with Mexico, Costa Rica and Jamaica", "", "sports")
    assert cup.primary is None and cup.search_names == [] and cup.mode == "institution", cup
    bank = plan_subject("North Texas family says Israeli soldiers occupied their West Bank home", "", "community")
    assert bank.primary is None and bank.search_names == [], bank
    assert named_country("Gaza") and named_country("Hong Kong") and named_country("the Netherlands")
    assert not any(named_country(n) for n in ("Wales", "Chile", "Britain", "UK", "US", "Jordan", "Turkey"))
    # render 989's setting still ends with no picture, not a beat (render 988's market: test_render_988_rules)
    held = plan_subject("$67,000 hospital bill keeps man in China after emergency surgery", "", "community")
    assert held.mode == "institution" and not held.search_names, held
    # a set-aside name is not searched after the subject either: "WWII veterans" are veterans, and the war is then (render 536)
    vets = plan_subject("WWII veterans travel to Hawaii to commemorate 85th anniversary of Pearl Harbor attack", "", "community")
    assert "WWII" not in vets.search_names and vets.mode == "beat", vets


def test_render_1514_a_schools_band_is_its_students_and_one_schools_photo_is_not_anothers():
    """Jan 1, render 1514: NBC 5's "American Airlines to waive flight change fees for Timber Creek band after Rose Parade
    postponement" was drafted with the library's Keller ISD photo, the front of Fossil Ridge High School. A school's band is
    its students (their picture or none, never a district building or the city), and a library file of one school never
    stands for another school's story."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import names_school, person_by_school, pick, school_file_mismatch, topics_for
    from ftworthtv.images.subject import describes_person
    title = "American Airlines to waive flight change fees for Timber Creek band after Rose Parade postponement"
    body = ("The Fort Worth-based airline is helping the North Texas high school band extend its stay in California to perform "
            "in the rescheduled parade Jan. 2. Keller ISD announced the agreement on Facebook Thursday.")
    plan = plan_subject(title, body, "events")
    assert "keller-isd" not in plan.entity_topics and "Timber Creek" not in plan.search_names, plan
    got = topics_for(f"{title} {body}", "events", "local", title=title)
    assert not {"keller-isd", "skyline", "downtown", "sundance-square", "skyline-night"} & set(got), got
    assert person_by_school(title, "events") == ["timber creek"]
    assert describes_person("Timber Creek", "Timber Creek High School band's Rose Parade performance up in the air")
    assert describes_person("Timber Creek", "Timber Creek Falcon Band marches in rescheduled Rose Parade")
    assert describes_person("TCU", "TCU band to march in Macy's parade")
    assert not describes_person("Toadies", "Toadies band announces reunion tour")      # a music act, not a school's students
    assert names_school("Timber Creek") and names_school("Fort Worth ISD") and not names_school("American Airlines")
    fossil, keller = "File:Fossil Ridge High School Main.png", "File:Keller High School front 2024.jpg"
    other = "Timber Creek High School evacuated after threat, Keller ISD says"
    assert school_file_mismatch("keller-isd", fossil, other) and school_file_mismatch("keller-isd", keller, other)
    assert not school_file_mismatch("keller-isd", fossil, "Fossil Ridge High School senior wins national award")
    assert not school_file_mismatch("keller-isd", keller, "Keller High School graduate named Rhodes Scholar")
    assert not school_file_mismatch("keller-isd", fossil, "Keller ISD board approves budget with $10M deficit")
    assert not school_file_mismatch("skyline", fossil, other)
    root = Path(__file__).resolve().parents[1]
    for seed in range(20):
        assert pick(root, ["keller-isd"], text=other.lower(), rng=random.Random(seed), month=1) is None
        hit = pick(root, ["keller-isd"], text="fossil ridge high school senior wins national award", rng=random.Random(seed),
                   month=1)
        assert hit is not None and "fossil-ridge" in str(hit.path), hit


def test_render_1515_a_texas_bill_takes_the_capitol_not_what_it_would_allow():
    """Jan 1, render 1515: KXAN's "Texas bill could allow year-round fireworks sales" was drafted with the library's fireworks
    display: the beat of what the bill would allow, not the bill. A Texas bill with no named person takes the Capitol; a bill
    in Congress or another state's legislature does not, and a story about fireworks themselves still takes fireworks."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import pick, texas_bill_headline, topics_for
    title = "Texas bill could allow year-round fireworks sales"
    body = ("A local fireworks retailer said the proposal would give businesses and customers more flexibility without "
            "necessarily requiring stores to remain open every day.")
    assert texas_bill_headline(title, body, "politics", "texas")
    assert topics_for(f"{title} {body}", "politics", "texas", title=title) == ["capitol"]
    for t in ("Texas bill would raise lottery prize payouts", "Texas lawmaker files bill to legalize casinos",
              "HB 1625 makes stealing tips a felony", "Proposed Texas bill would ban THC sales statewide",
              "State rep files bill on balloon releases"):
        assert topics_for(t, "politics", "texas", title=t) == ["capitol"], t
    plan = plan_subject(title, body, "politics")
    assert plan.mode == "beat" and plan.primary is None, plan
    # the pre-publish check holds what the bill would allow; the Capitol passes
    assert subject_fits(title, body, "politics", "beat:capitol")[0]
    ok, why = subject_fits(title, body, "politics", "beat:fireworks")
    assert not ok and "Capitol" in why, why
    # not a Texas bill: Congress's, a national story's, a bill to pay, or no bill at all
    assert "capitol" not in topics_for("Congress passes bill to ban TikTok The U.S. House voted.", "politics", "national",
                                       title="Congress passes bill to ban TikTok")
    assert "capitol" not in topics_for("Senate bill would cap insulin costs nationwide", "politics", "national",
                                       title="Senate bill would cap insulin costs nationwide")
    assert "capitol" not in topics_for("Fort Worth residents foot the bill for water repairs", "community", "local",
                                       title="Fort Worth residents foot the bill for water repairs")
    assert not texas_bill_headline("Trump vetoes Epstein files bill minutes before midnight deadline", "", "politics", "texas")
    assert texas_bill_headline("Democrats file bills to repeal state abortion ban", "", "politics", "texas")
    fireworks = "Can you legally shoot off fireworks in DFW?"
    assert "fireworks" in topics_for(fireworks, "events", "local", title=fireworks)
    assert subject_fits(fireworks, "", "events", "beat:fireworks")[0]
    root = Path(__file__).resolve().parents[1]
    for seed in range(10):
        hit = pick(root, ["capitol"], text=f"{title} {body}".lower(), rng=random.Random(seed), month=1)
        assert hit is not None and "capitol" in str(hit.path), hit


def test_render_1525_a_regions_companies_are_not_the_nasdaq_tower_and_its_ads():
    """Jan 1, render 1525: WFAA's "DFW's best — and worst — stock market performances of 2026 revealed" was drafted with the
    library's Nasdaq tower in Times Square, its screen a TV upfronts billboard naming Disney, Fox, NBCU, Netflix and Warner
    Bros. Discovery. New York's exchange tower never stands for a region's companies, and a tower photo whose screen shows
    someone else's message (the upfronts, NASA's Mars rover, a medical company's ad) goes only to a story about that message."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import pick, regional_stocks, topics_for
    title = "DFW's best — and worst — stock market performances of 2026 revealed"
    body = ("Addison-based Concentra, an operator of occupational health centers and worksite clinics, was the top performer "
            "among DFW companies in the stock market in 2026.")
    assert regional_stocks(title)
    for scope in ("dfw", "local", "texas"):
        assert topics_for(f"{title} {body}", "other", scope, title=title) == [], scope
    plan = plan_subject(title, body, "other")
    assert plan.mode == "beat" and plan.primary is None, plan
    ok, why = subject_fits(title, body, "other", "beat:stock-market")
    assert not ok and "Nasdaq tower" in why, why
    for t in ("North Texas companies' shares soar after strong earnings", "Fort Worth stocks lead the Dow's rally",
              "Texas companies lose $40 billion in market cap as oil slides", "Local IPO: Keller company lists on the Nasdaq"):
        assert regional_stocks(t), t
        assert "stock-market" not in topics_for(t, "business", "dfw", title=t), t
    # the market itself still reads as the stock-market beat
    for t in ("Dow jumps 800 points as stock market rallies", "Nasdaq closes at a record high", "Wall Street slides on rate fears"):
        assert not regional_stocks(t), t
        assert topics_for(t, "business", "national", title=t) == ["stock-market"], t
    for t in ("Dow jumps 800 points as stock market rallies", "Nasdaq closes at a record high"):
        assert subject_fits(t, "", "business", "beat:stock-market")[0], t
    # each tower photo shows another's message on its screen: none stands in for a story that does not name that message
    root = Path(__file__).resolve().parents[1]
    tower = "Dow jumps 800 points as stock market rallies".lower()
    for seed in range(20):
        assert pick(root, ["stock-market"], text=tower, rng=random.Random(seed), month=1) is None
        assert pick(root, ["stock-market"], text=f"{title} {body}".lower(), rng=random.Random(seed), month=1) is None
    hit = pick(root, ["stock-market"], text="nbcuniversal and netflix pitch advertisers at the upfronts", month=5)
    assert hit is not None and hit.id == "lib-nasdaq-tower-may-2026-jpg", hit


def test_render_1559_a_swearing_in_is_a_ceremony_never_the_pool_it_was_held_at():
    """Jan 2, render 1559: The Texas Tribune's "Texas Democrats usher in 2027 with New Year's Day swearing-in ceremonies — and a
    plunge at Barton Springs" searched "Barton Springs" and drew Commons' aerial of the pool crowded with summer swimmers, for an
    oath taken there on New Year's Day: "ceremony" was a happening but not its plural, nor the oath. A swearing-in reported as
    done is a ceremony, a picture of it or none; one still to come, and an official it describes, are not."""
    from ftworthtv.images.subject import happened, oath_taken, wants_recent_picture
    title = ("Texas Democrats usher in 2027 with New Year’s Day swearing-in ceremonies — and a plunge at Barton Springs")
    assert happened(title) and wants_recent_picture(title, "politics")
    for t in ("Pat Doe sworn in as Keller mayor", "Mansfield swears in new council members", "Pat Doe took the oath at Barton Springs",
              "Hurst police swear in 12 new officers", "Tarrant County judges sworn in overnight",
              "Keller council member takes oath of office", "Burleson swore in its first woman police chief Friday"):
        assert oath_taken(t) and happened(t), t
        assert wants_recent_picture(t, "politics"), t      # the search asks for a picture taken at the ceremony first
    assert happened("Opening ceremonies draw crowds to Stock Show")
    for t in ("Pat Doe to be sworn in as Burleson mayor on Monday", "Here's when Pat Doe will be sworn in",
              "Mayor will take the oath Monday", "Newly sworn-in DA lays out priorities for 2027",
              "Sworn-in sheriff faces first budget in Keller", "Recently sworn-in Mansfield mayor outlines road plan",
              "Pat Doe takes office as Keller mayor"):
        assert not oath_taken(t) and not happened(t), t
    assert not happened("Pat Doe named master of ceremonies for Stock Show gala")   # an emcee is a person, not a ceremony
