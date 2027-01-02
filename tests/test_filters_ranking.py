from datetime import datetime, timezone
from ftworthtv.examples import example_stories
from ftworthtv.filters import blocked, filter_stories, infer_category, relevance_score
from ftworthtv.models import Story
from ftworthtv.ranking import pick, rank
from ftworthtv.state import State


def _story(title, summary="", **kw):
    return Story(id=title, source="t", source_kind="rss", title=title, summary=summary, url="https://x/" + title, **kw)


def test_relevance_scoring_prefers_title_hits():
    kws = ["fort worth", "stockyards", "arlington"]
    assert relevance_score(_story("Fort Worth opens new park"), kws) == 2
    assert relevance_score(_story("New park", "in the Stockyards near Fort Worth"), kws) == 2
    assert relevance_score(_story("Austin news"), kws) == 0


def test_blocklist_and_categories():
    assert blocked(_story("Obituary: beloved teacher"), ["obituary"]) == "obituary"
    assert infer_category(_story("Severe thunderstorm warning for Tarrant County")) == "weather"
    assert infer_category(_story("Crash closes I-35W lanes downtown")) == "traffic"
    assert infer_category(_story("Fort Worth City Council approves budget after vote")) == "politics"
    assert infer_category(_story("New barbecue restaurant opens on Magnolia")) == "food"


def test_filter_pipeline_on_examples(settings, now, tmp_path):
    state = State(tmp_path / "s.json")
    stories = example_stories(settings, now)
    kept, dropped = filter_stories(stories, settings, state, now)
    reasons = {s.title: r for s, r in dropped}
    assert any("blocklist" in r for t, r in reasons.items() if t.startswith("Obituary"))
    titles = {s.title for s in kept}
    by_title = {s.title: s for s in kept}
    # the study: state/local politics is the reference page's best topic, so it stays (capped per day in brand.yaml)
    assert "Fort Worth City Council approves budget after marathon meeting" in titles
    assert by_title["Fort Worth City Council approves budget after marathon meeting"].category == "politics"
    # Texas-wide stories are kept at a lower weight with a non-local scope, instead of being dropped
    texas = by_title.get("Texas Legislature weighs statewide property tax changes")
    assert texas is not None and texas.extra.get("scope") == "texas" and texas.weight < 1.0
    # ... but another DFW city's school board is that city's government (Nov 26: the owner skips another city's government)
    assert reasons.get("Dallas ISD trustees debate new school start times") == "another city's government"
    assert "Arlington police arrest suspect after chase ends near AT&T Stadium" in titles   # Arlington counts as local
    assert by_title["Arlington police arrest suspect after chase ends near AT&T Stadium"].extra.get("scope") == "local"
    assert all(s.category for s in kept)


def test_already_posted_is_dropped(settings, now, tmp_path):
    state = State(tmp_path / "s.json")
    stories = example_stories(settings, now)
    state.data["posted"][stories[0].id] = {"at": now.isoformat()}
    kept, dropped = filter_stories(stories, settings, state, now)
    assert stories[0].id not in {s.id for s in kept}
    assert any(r == "already posted" for _, r in dropped)


def test_ranking_puts_severe_weather_first_and_pick_is_diverse(settings, now, tmp_path):
    state = State(tmp_path / "s.json")
    kept, _ = filter_stories(example_stories(settings, now), settings, state, now)
    ranked = rank(kept, now)
    assert ranked[0].source_kind == "nws_alert"
    picked = pick(ranked, 4)
    assert len(picked) == 4
    cats = [p.category for p in picked if not p.is_urgent]
    assert len(cats) == len(set(cats))   # no duplicate categories among non-urgent picks


def test_keywords_match_whole_words_only():
    assert infer_category(_story("Fitch upgrades Fort Worth's Drainage Rev Bonds to AAA")) != "weather"
    assert infer_category(_story("Heavy rain floods Fort Worth streets")) == "weather"


def test_culture_calendar_post_outranks_a_plain_rss_item_in_its_category(settings, now):
    from datetime import date
    from ftworthtv.sources.calendar import active_moments, load_moments, moment_story
    m, start, idx = next(x for x in active_moments(load_moments(settings), date(2026, 11, 21)) if x[0]["slug"] == "parade-of-lights")
    culture = moment_story(m, start, idx, now, "Fort Worth"); culture.category = "culture"; culture.relevance = 0
    rss = _story("Free & Fun Events in Arlington: November 19 - 25, 2026", "Stay informed.", always_relevant=True, weight=0.6, published=now)
    rss.category = "culture"; rss.relevance = 2
    assert rank([rss, culture], now)[0] is culture


def test_obituaries_are_blocked_even_without_the_word():
    assert blocked(_story("Pamela Rose Hiles – June 29, 1932 – Nov. 8, 2026"), []) is not None
    assert blocked(_story("Eddie Ray Brewer - Dec. 8, 1952 - Nov. 14, 2026"), []) is not None
    assert blocked(_story("Fort Worth marks 150 years since 1876 railroad arrival, celebrates through 2026"), []) is None


def test_same_story_from_two_outlets_is_posted_once(settings, now, tmp_path):
    from ftworthtv.filters import same_story
    from ftworthtv.models import Story
    a = "Cowboys strip play-calling duties from defensive coordinator Christian Parker"
    b = "Dallas Cowboys take play-calling away from defensive coordinator Christian Parker, sources say"
    c = "Fort Worth Parade of Lights 2026: street closures, parking and more tips"
    assert same_story(a, b) and not same_story(a, c)
    state = State(tmp_path / "s.json")
    state.data["posted"]["x1"] = {"at": now.isoformat(), "title": a, "url": "https://x/1"}
    stories = [Story(id="y2", source="WFAA", source_kind="rss", title=b, summary="The Cowboys made the change Tuesday, the team confirmed in a statement.",
                     url="https://x/2", published=now, always_relevant=True)]
    kept, dropped = filter_stories(stories, settings, state, now)
    assert not kept and "another outlet" in dropped[0][1]


def test_non_local_share_is_counted_per_day(settings, now, tmp_path):
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    state = State(tmp_path / "s.json")
    day = now.date().isoformat()
    for i, scope in enumerate(("texas", "dfw", "local")):
        story = Story(id=f"n{i}", source="x", source_kind="rss", title=f"Story {i} with enough words here", summary="", url=f"https://x/{i}", extra={"scope": scope})
        draft = PostDraft(story=story, copy=PostCopy(headline="h", caption="c", category="sports"), writer="template")
        state.record(draft, PublishResult(ok=True, publisher="dryrun", detail="", post_id=None, url=None), now, day)
    assert state.non_local_posts_on(day) == 2 and state.posts_on(day) == 3


def test_another_metros_weekend_roundup_is_not_ours():
    from ftworthtv.filters import other_metro_roundup
    assert other_metro_roundup("Austin weekend: Theater performances, Bastrop B-day")
    assert other_metro_roundup("Things to do in Houston this weekend")
    assert not other_metro_roundup("These are the 14 best things to do in Fort Worth this weekend")
    assert not other_metro_roundup("Austin ISD trustees vote to close four schools")


def test_another_regions_story_is_not_ours():
    from ftworthtv.filters import other_region
    assert other_region("Why fall foliage looks different across South Central Texas")
    assert not other_region("North Texas fall foliage peaks this week")
    assert not other_region("Texas public schools lose 135,000 students")
    assert not other_region("Hill Country flooding kills 3 as rivers rise overnight")   # a disaster anywhere in Texas is statewide news


def test_the_same_reopening_under_two_headlines_is_one_story():
    from ftworthtv.filters import same_story
    assert same_story("Downton Fort Worth restaurant reopens three years after an explosion",
                      "Fort Worth restaurant will reopen nearly three years after hotel explosion")
    assert not same_story("Fort Worth restaurant will reopen nearly three years after hotel explosion",
                          "Fort Worth police searching for Kenneth Gaines")


def test_a_story_posted_yesterday_is_not_posted_again_under_another_headline(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    first = Story(id="v1", source="WFAA", source_kind="video", title="Downton Fort Worth restaurant reopens three years after an explosion", summary="",
                  url="https://www.youtube.com/watch?v=x", published=now - timedelta(hours=5), category_hint="food", extra={"scope": "local"})
    state.record(PostDraft(story=first, copy=PostCopy(category="food", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), now - timedelta(hours=4), now.astimezone(settings.tz).date().isoformat())
    second = Story(id="a1", source="WFAA", source_kind="rss", title="Fort Worth restaurant will reopen nearly three years after hotel explosion",
                   summary="Musume in downtown Fort Worth reopens after the hotel explosion in Fort Worth.", url="https://www.wfaa.com/y",
                   published=now - timedelta(hours=1), category_hint="food", extra={"scope": "local"})
    kept, dropped = filter_stories([second], settings, state, now)
    assert not kept and dropped and dropped[0][1].startswith("same story already posted")


def test_a_story_the_session_skipped_is_not_drafted_again(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    story = Story(id="d1", source="WFAA Sports", source_kind="rss", title="Dallas installs 10 new hydration stations at White Rock Lake",
                  summary="Ten new hydration stations at White Rock Lake Park in Dallas, North Texas.", url="https://www.wfaa.com/z",
                  published=now - timedelta(hours=1), category_hint="community", extra={"scope": "dfw"})
    state.mark_skipped("d1", "a Dallas park amenity is not Fort Worth news", now)
    kept, dropped = filter_stories([story], settings, state, now)
    assert not kept and dropped[0][1] == "skipped by the reviewing session"


def test_another_citys_government_is_that_citys_news():
    from ftworthtv.filters import other_metro_local
    assert other_metro_local("Austin Mayor Pro Tem announces resignation, run for Texas Senate")
    assert other_metro_local("Houston City Council approves $7 billion budget")
    assert not other_metro_local("Fort Worth City Council approves budget")
    assert not other_metro_local("Texas Senate passes property tax cut")


def test_another_citys_ballot_fight_is_that_citys_news():
    from ftworthtv.filters import other_metro_local
    assert other_metro_local("Austin voter files lawsuit challenging approved Prop J")
    assert not other_metro_local("Tarrant County voters approve $1.2 billion bond")


def test_three_headlines_about_one_reopening_are_one_story():
    from ftworthtv.filters import same_story
    assert same_story("Downton Fort Worth restaurant reopens three years after an explosion",
                      "Musume restaurant reopens 3 years after hotel blast in downtown Fort Worth")
    assert not same_story("Musume restaurant reopens 3 years after hotel blast in downtown Fort Worth",
                          "Fort Worth restaurant week returns with 3 new spots downtown")


def test_a_gift_guide_is_not_news():
    from ftworthtv.filters import shopping_guide
    assert shopping_guide("The Top Texas Gifts of 2026", "https://www.texasmonthly.com/style/top-texas-gift-guide-2026/")
    assert shopping_guide("Best gifts for the Cowboys fan in your life")
    assert not shopping_guide("Fort Worth toy drive collects 4,000 gifts for Tarrant County kids")


def test_a_conference_name_does_not_make_a_georgia_story_texas_news(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    georgia = Story(id="g1", source="ESPN College Football", source_kind="rss", title="Georgia AG encourages SEC to take 'action' vs. LSU, 'including expulsion'",
                    summary="The Georgia Attorney General blasted LSU in a letter to SEC commissioner Greg Sankey.", url="https://www.espn.com/a",
                    published=now - timedelta(hours=1), category_hint="sports", extra={"national": True})
    cowboys = Story(id="c1", source="ESPN NFL", source_kind="rss", title="Cowboys beat Eagles 24-17 as Dak Prescott throws three touchdowns",
                    summary="The Dallas Cowboys beat the Philadelphia Eagles at AT&T Stadium in Arlington, Texas.", url="https://www.espn.com/b",
                    published=now - timedelta(hours=1), category_hint="sports", extra={"national": True})
    kept, dropped = filter_stories([georgia, cowboys], settings, State(settings.state_path), now)
    assert [s.id for s in kept] == ["c1"] and dropped and dropped[0][0].id == "g1"


def test_a_hire_announcement_is_not_news_unless_the_role_is_public():
    from ftworthtv.filters import personnel_move
    assert personnel_move("Unbound Now names Andrea Sparks to executive leadership team")
    assert personnel_move("Acme Bank promotes Jane Doe to chief lending officer")
    assert not personnel_move("Fort Worth names Eddie Garcia police chief")
    assert not personnel_move("TCU names new head coach after Dykes exit")
    assert not personnel_move("Keller ISD board names interim superintendent")


def test_a_story_a_daily_cap_held_back_gets_a_second_day(settings, now):
    from datetime import timedelta
    settings.since_hours = 14
    yesterday = now - timedelta(hours=20)
    held = Story(id="meals", source="Fort Worth ISD", source_kind="rss", title="Fort Worth ISD serves free meals during Thanksgiving break",
                 summary="Students can pick up free meals at campuses during the break, the district said.", url="https://x/meals",
                 published=yesterday, always_relevant=True)
    plain = Story(id="library", source="Fort Worth ISD", source_kind="rss", title="Fort Worth ISD opens a new library at Paschal High",
                  summary="The library opened Monday, the district said.", url="https://x/library", published=yesterday, always_relevant=True)
    stale = Story(id="lot", source="Fort Worth ISD", source_kind="rss", title="Fort Worth ISD repaves the parking lot at Arlington Heights High",
                  summary="The work wraps up this week, the district said.", url="https://x/lot", published=now - timedelta(hours=40), always_relevant=True)
    state = State(settings.state_path)
    state.defer("meals", held.title, "daily cap for community reached", now - timedelta(hours=12))
    state.defer("lot", stale.title, "daily cap for community reached", now - timedelta(hours=30))
    kept, dropped = filter_stories([held, plain, stale], settings, state, now)
    assert [s.id for s in kept] == ["meals"]                                  # the cap-held story gets its second day
    reasons = {s.id: r for s, r in dropped}
    assert reasons["library"].startswith("older than") and reasons["lot"].startswith("older than")   # the window holds for the rest


def test_a_stale_dated_forecast_and_a_bare_listing_leave_the_pool_before_ranking(settings, now):
    stale = Story(id="fc", source="NWS", source_kind="nws_forecast", title="Fort Worth forecast for Tuesday, November 17", summary="Sunny.",
                  url="https://x/fc", published=now, official=True, always_relevant=True)
    bare = Story(id="ev", source="Ticketmaster", source_kind="event", title="Women's Funkytown Showdown at Dickies Arena", summary="Sun, Nov 22 12:00 PM",
                 url="https://x/ev", published=now, always_relevant=True)
    pictured = Story(id="ev2", source="Ticketmaster", source_kind="event", title="Cody Johnson at Dickies Arena", summary="Sat, Nov 28 7:00 PM",
                     url="https://x/ev2", published=now, always_relevant=True, image_url="https://x/ev2.jpg", image_policy="source_image", image_license="ticketmaster")
    kept, dropped = filter_stories([stale, bare, pictured], settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert reasons["fc"] == "dated for a day that has passed" and reasons["ev"] == "event listing without its own picture"
    assert [s.id for s in kept] == ["ev2"]


def test_an_article_outranks_the_channels_video_of_the_same_story(now):
    # the owner wants original posts: a video can only be shared as a link, so the article twin (with its own picture) goes first
    art = Story(id="a", source="Fort Worth ISD", source_kind="rss", title="Fort Worth ISD serves free meals during Thanksgiving break", summary="",
                url="https://x/a", published=now, always_relevant=True, category="community")
    vid = Story(id="v", source="Fort Worth ISD", source_kind="video", title="Fort Worth ISD to serve free meals over Thanksgiving Break", summary="",
                url="https://youtube.com/watch?v=x", published=now, always_relevant=True, category="community")
    assert [s.id for s in rank([vid, art], now)] == ["a", "v"]


def test_another_metro_stations_forecast_page_is_that_metros_weather():
    from ftworthtv.filters import other_metro_forecast
    assert other_metro_forecast("KVUE Austin", "Forecast: What to expect across Texas as Thanksgiving travel gets underway",
                                "https://www.kvue.com/article/weather/forecast/austin-weather-central-texas-forecast/269-43840919")
    assert other_metro_forecast("KHOU 11 Houston", "Cold front arrives Sunday", "https://www.khou.com/article/weather/cold-front/285-1")
    assert not other_metro_forecast("NBC 5 DFW", "Forecast: Cold front brings freezing temps to North Texas", "https://www.nbcdfw.com/weather/x/")
    assert not other_metro_forecast("KXAN Austin", "Texas Senate passes property tax bill", "https://www.kxan.com/news/texas-politics/x/")


def test_a_column_label_marks_a_column():
    from ftworthtv.filters import column_label
    assert column_label("Bob on Business: Biz in the front, party in the back as One University Place breaks ground")
    assert column_label("Opinion: Fort Worth needs a bigger convention center")
    assert column_label("Commentary | The Stockyards are changing")
    assert not column_label("Fort Worth council votes on the budget")
    assert not column_label("Review of the year: the biggest Fort Worth stories")


def test_a_sale_guide_is_a_shopping_guide_not_news():
    from ftworthtv.filters import shopping_guide
    assert shopping_guide("A Guide to the Best Black Friday Streaming Deals: See Platforms, Prices & Plans")
    assert shopping_guide("Eureka Ergonomic Has Black Friday Deals to Give Your Space the Upgrade It Needs")
    assert not shopping_guide("Fort Worth council approves deal with developer for downtown tower")
    assert not shopping_guide("Rangers deal pitcher to the Yankees for two prospects")


def test_a_watch_it_free_pitch_is_an_ad_not_news():
    """Nov 26, render 277: Billboard's halftime-show 'Watch Online for Free' piece from its product-recommendations section."""
    from ftworthtv.filters import shopping_guide
    t = "Goo Goo Dolls’ Halftime Show at the Chiefs vs. Bills Thanksgiving Game: Watch Online for Free"
    assert shopping_guide(t)
    assert shopping_guide("Goo Goo Dolls halftime show", "https://www.billboard.com/culture/product-recommendations/goo-goo-dolls-1236389230/")
    assert shopping_guide("How to watch the Cowboys game without cable")
    assert shopping_guide("Stream the Macy's parade for free: every option")
    assert not shopping_guide("Fort Worth library offers free movie screenings this weekend")
    assert not shopping_guide("Watch: Fort Worth firefighters free a dog trapped in a storm drain")
    assert not shopping_guide("Fort Worth police release video of the chase", "https://www.nbcdfw.com/news/local/fort-worth-chase/3912345/")


def test_another_metros_local_story_is_that_metros_news_whatever_the_beat(settings, now):
    from ftworthtv.filters import other_metro_title
    assert other_metro_title("HPD: Teens find man's body in elevator shaft of abandoned downtown Houston building")
    assert other_metro_title("Harris County opens new animal shelter")
    assert not other_metro_title("Texas Senate passes property tax bill in Austin")        # the state's news names the state
    assert not other_metro_title("Fort Worth and Houston split the state's new water money")
    houston = Story(id="h", source="KHOU 11 Houston", source_kind="rss", title="HPD: Teens find man's body in elevator shaft of abandoned downtown Houston building",
                    summary="Houston police said the teens were exploring the building Friday night when they found the body.", url="https://x/h", published=now)
    kept, dropped = filter_stories([houston], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] in ("another metro's local story", "other-metro crime, not statewide", "not local enough (relevance 0 < 2)")


def test_an_outlets_digest_is_not_a_story():
    from ftworthtv.filters import digest_title
    assert digest_title("Hot dog chain Portillo's closes 2 DFW restaurants and more top stories")
    assert digest_title("5 things to know this Monday in Fort Worth")
    assert not digest_title("Hot dog chain Portillo's closes 2 DFW restaurants")


def test_a_crash_on_another_metros_stretch_of_i_35_is_that_metros_news(settings, now):
    from datetime import timedelta
    crash = Story(id="sa", source="KENS 5 San Antonio", source_kind="rss", title="One person dead in 18-wheeler explosion at I-35 on San Antonio's northeast side, police say",
                  summary="San Antonio police said the truck caught fire after a crash on Interstate 35 early Saturday.", url="https://x/sa", published=now - timedelta(hours=1))
    kept, dropped = filter_stories([crash], settings, State(settings.state_path), now)
    assert not kept and ("other-metro" in dropped[0][1] or "another metro" in dropped[0][1] or "not local enough" in dropped[0][1])


def test_another_dfw_citys_police_blotter_is_not_ours():
    from ftworthtv.filters import another_citys_blotter
    assert another_citys_blotter("Juvenile shot in vehicle in stable condition, Dallas police say no arrests made yet")
    assert another_citys_blotter("Police shot at suspected burglars in Far East Dallas, no injuries reported")
    assert not another_citys_blotter("Dallas Cowboys fan dies after altercation during 49ers game, Arlington police say")   # a death runs
    assert not another_citys_blotter("Fort Worth police: one person shot in stable condition near the Stockyards")          # ours runs


def test_sportsbook_picks_and_promos_are_not_news():
    from ftworthtv.filters import betting_promo
    assert betting_promo("Cowboys vs. Eagles odds, picks, best bets: Proven model reveals NFL Week 12 predictions")
    assert betting_promo("F1 odds, predictions: Get almost $4,000 in bonuses from betting apps, sportsbooks for Las Vegas")
    assert betting_promo("NFL Week 11 last-minute picks, best bets: Fernando Mendoza's Raiders face tough task")
    assert betting_promo("Mavericks vs. Lakers", "Use this DraftKings promo code to claim bonus bets before tipoff")
    assert betting_promo("Cowboys vs. Commanders prediction, pick, odds, spread: Dallas looks to stay alive")   # singular "pick" slipped through
    assert betting_promo("Week 12 NFL score predictions, best picks today: Expert reveals exact scores")
    assert not betting_promo("Cowboys beat Eagles 31-24 as Prescott throws three touchdowns")
    assert not betting_promo("Mavericks beat the odds to win in overtime")
    assert betting_promo("Prisco's Week 11 NFL picks: 49ers over Vikings, Cowboys rout Titans, Panthers edge Falcons")   # Nov 22
    assert not betting_promo("Cowboys pick up a fifth-round pick in the trade")
    assert betting_promo("NFL Week 11 upset alert: Can Titans shock Cowboys? Two straight losses for Steelers?")   # Nov 22
    assert not betting_promo("Rangers games will stay on FanDuel Sports Network Southwest next season")
    assert not betting_promo("Texas Lottery: Powerball jackpot climbs to $900 million")


def test_a_teams_game_notes_sheet_is_not_a_story():
    from ftworthtv.filters import game_notes
    for title in ("Postgame Notes - vs. Utah", "Pregame Notes: TCU at Baylor", "Game Notes vs. Kansas State", "Notes & Quotes: Utah",
                  "Box Score: TCU 24, Utah 31", "Week 13 Notes", "TCU Football Weekly Release: Baylor"):
        assert game_notes(title), title
    for title in ("Stats: How are the Texas Longhorns performing in the 2026 season?",
                  "College football grades: Texas earns 'A' for dominant win, Indiana gets 'D' on Week 12 report card"):
        assert game_notes(title), title                                              # Nov 22: KXAN's explainer, CBS's grades column
    for title in ("TCU Falls to Utah in Home Finale", "Mavericks notebook: Flagg's rookie season so far",
                  "Fort Worth council notes concerns over budget"):
        assert not game_notes(title), title


def test_an_experts_view_is_not_the_story_and_cold_fronts_are_weather():
    from datetime import datetime, timezone
    from ftworthtv.filters import expert_commentary, infer_category
    from ftworthtv.models import Story
    assert expert_commentary("Medical ethicist weighs in on North Texas transplant case involving brain-dead woman")
    assert expert_commentary("Medical ethics expert weighs in on Dallas organ donation dispute")
    assert not expert_commentary("Fort Worth mayor weighs in on the budget vote")          # an official's view is news
    s = Story(id="cf", source="CBS Texas", source_kind="video", title="Cold fronts in store for North Texas this week",
              summary="A cold front on Sunday will keep temps across North Texas in the 60s into Monday.", url="https://x",
              published=datetime(2026, 11, 22, tzinfo=timezone.utc))
    assert infer_category(s) == "weather"                                                   # was "business" ("in store")


def test_two_results_naming_the_same_teams_are_one_game():
    """Render 115, Nov 22: KXAN's 'No. 5 Texas avoids letdown, routs Arkansas 45-3 on Senior Day' was drafted the morning
    after 'Arch Manning steps up as Longhorns blow out Arkansas' went out."""
    from ftworthtv.filters import same_game
    assert same_game("No. 5 Texas avoids letdown, routs Arkansas 45-3 on Senior Day", "Arch Manning steps up as Longhorns blow out Arkansas")
    assert same_game("TCU Falls to Utah in Home Finale", "Horned Frogs come up short against No. 2 Utah")
    assert not same_game("Sarkisian hopes to send Texas seniors out in style against Arkansas", "Arch Manning steps up as Longhorns blow out Arkansas")
    assert not same_game("Mavericks top the Clippers 110-100", "Stars edge Blues in shootout")


def test_a_feature_naming_a_big_event_is_not_the_event_and_a_second_recap_is_the_same_game():
    """Render 116, Nov 22: ESPN's 'From 100 losses to ... building a World Series contender? Why Mike Trout has new hope'
    passed on the watchlist term 'world series'; 'Lone unbeaten Utah seals spot in Big 12 title game win over TCU' came
    after 'TCU Falls to Utah in Home Finale' had gone out."""
    from ftworthtv.filters import _HYPOTHETICAL_RE, same_game
    assert _HYPOTHETICAL_RE.search("From 100 losses to ... building a World Series contender? Why Mike Trout has new hope for Angels")
    assert not _HYPOTHETICAL_RE.search("Rangers win the World Series in Game 5")
    assert same_game("Lone unbeaten Utah seals spot in Big 12 title game win win over TCU", "TCU Falls to Utah in Home Finale")


def test_a_final_score_is_sports_and_setting_a_fire_is_crime():
    """Nov 26, render 278: WFAA Sports' Bourque goal story and WFAA's Family Dollar arson attempt were both filed as "other",
    so the hockey story could not take a sports text card and the arson attempt slipped past the crime cap."""
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story

    def cat(title, source="WFAA", hint=None):
        st = Story(id="x", title=title, url="u", source=source, source_kind="rss", summary="")
        st.category_hint = hint
        return infer_category(st)

    assert cat("Mavrik Bourque returns to Dallas and scores his first goal for Nashville in 3-1 win") == "sports"
    assert cat("Stars beat the Blues 4-2 behind Robertson's hat trick") == "sports"
    assert cat("Man attempts to set fire to Dallas Family Dollar, DFR says") == "crime"
    assert cat("Arson investigators look into east Fort Worth church fire") == "crime"
    assert cat("Fort Worth council approves budget in 7-2 vote") != "sports"
    assert cat("Tarrant County home prices down 5-10% from last year") != "sports"
    assert cat("Rangers beat Astros 5-4 in 10 innings") == "sports"
    assert cat("Home workshop sparks early morning fire on Thanksgiving in Fort Worth") == "breaking"


def test_the_wfaa_sports_feed_is_a_sports_feed():
    import yaml
    from pathlib import Path
    cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "sources.yaml").read_text())
    feeds = [f for group in cfg.values() if isinstance(group, list) for f in group if isinstance(f, dict)]
    wfaa = [f for f in feeds if f.get("name") == "WFAA Sports"]
    assert wfaa and wfaa[0].get("category_hint") == "sports"


def test_the_holiday_is_when_not_what_a_story_is():
    """Nov 26, render 281: on Thanksgiving a Fort Worth house fire with a rescue (WFAA) and a holiday-crash study (CultureMap) were
    filed as community for "Thanksgiving" and "holiday" (title words count double) and held by the community cap."""
    from ftworthtv.filters import fire_incident, infer_category
    from ftworthtv.models import Story

    def cat(title, summary="", source="WFAA"):
        return infer_category(Story(id="x", title=title, url="u", source=source, source_kind="rss", summary=summary))

    fire = "Neighbors kick in door to rescue elderly couple as Thanksgiving fire burns North Texas homes"
    assert fire_incident(fire) and cat(fire) == "breaking"
    assert cat("North Texas leads state in severe holiday crashes on major interstates",
               "Texas interstates saw the most severe crashes over the holidays.", source="CultureMap Fort Worth") == "traffic"
    assert cat("Happy Thanksgiving Fort Worth") == "community"
    assert cat("Thanksgiving dinner served to 500 at Fort Worth shelter by volunteers") == "community"
    assert cat("Christmas in the Garden returns to Fort Worth Botanic Garden") == "events"   # a light show (Nov 26, render 288)
    assert cat("Botanic Garden opens new Japanese garden pavilion for the holidays") == "culture"
    assert not fire_incident("Thanksgiving fire safety tips from Fort Worth firefighters")


def test_a_headline_set_in_another_metro_is_its_news_even_with_texas_in_a_later_clause():
    """Nov 26, render 283: KXAN's "Rabid dog found in San Marcos as Texas rabies cases top 2025 totals" was drafted with a
    photo of a Plaza San Marcos shopping centre's signs."""
    from ftworthtv.filters import other_metro_title
    from ftworthtv.images.subject import plan_subject
    title = "Rabid dog found in San Marcos as Texas rabies cases top 2025 totals"
    assert other_metro_title(title)
    assert other_metro_title("Shooting in downtown Houston leaves 3 hurt, police say")
    assert not other_metro_title("Texas Senate passes property tax bill in Austin")
    assert not other_metro_title("Austin-based Dell to cut 1,000 Texas jobs")
    assert not other_metro_title("Fort Worth man arrested in Houston after chase")
    plan = plan_subject(title, "A dog in San Marcos tested positive for rabies as Texas surpassed last year's total.", "other")
    assert "San Marcos" not in plan.search_names


def test_a_critics_review_of_a_named_work_is_a_column():
    """Nov 26, render 284: the Fort Worth Report's film review reached the photo step."""
    from ftworthtv.filters import column_label
    assert column_label("‘Club Kid’ Review: From dance beats to heartbeats, Jordan Firstman’s vibrant and touching debut feature")
    assert column_label("Movie review: 'Wicked: For Good' sticks the landing")
    assert column_label("Restaurant Review: A new Tex-Mex spot on Magnolia Avenue")
    assert not column_label("Review of the year: the biggest Fort Worth stories")
    assert not column_label("Fort Worth council to review zoning plan for Stockyards")
    assert not column_label("'Wicked: For Good' tops the Thanksgiving box office")


def test_a_reactions_roundup_is_not_news_and_an_injury_exit_is_a_happening():
    """Nov 26, render 290: Jason Kelce's reactions to the Eagles' win and Cooper DeJean's concussion, both from the game the
    page had already posted, drafted with a text card and the AT&T Stadium stands."""
    from ftworthtv.filters import roundup_column
    from ftworthtv.images.subject import happened
    assert roundup_column("'Happy Thanksgiving America': Jason Kelce leads reactions to Eagles' win over Cowboys")
    assert roundup_column("Fans react to Cowboys' collapse against the Eagles")
    assert roundup_column("NFL world reacts to Cowboys' fourth-down call")
    assert not roundup_column("Fort Worth residents react to council's budget vote")
    assert happened("Eagles DB DeJean (concussion) exits win early at Cowboys", "rss")
    assert not happened("Walgreens exits two Fort Worth locations next month", "rss")


def test_a_road_closed_last_night_has_reopened_by_morning():
    """Nov 27, render 295: WFAA's 8:55 p.m. Denton I-35 closure (crews cleaning the roadway) was drafted for 8:02 a.m. as crime."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category, stale_closure
    from ftworthtv.models import Story
    now = datetime(2026, 11, 27, 13, 14, tzinfo=timezone.utc)
    st = Story(id="x", title="Northbound I-35 closed in Denton due to 'hazard' damaging tires, police say", url="u", source="WFAA",
               source_kind="rss", summary="Denton Police say drivers will have to exit at Fort Worth Drive as crews clean the roadway.",
               published=datetime(2026, 11, 27, 2, 55, tzinfo=timezone.utc))
    assert stale_closure(st, now) and infer_category(st) == "traffic"
    assert not stale_closure(st, datetime(2026, 11, 27, 4, 0, tzinfo=timezone.utc))          # an hour later it was news
    planned = Story(id="y", title="I-30 lanes closed this weekend for bridge work in west Fort Worth", url="u", source="WFAA",
                    source_kind="rss", summary="TxDOT says the lanes will be closed through Monday.",
                    published=datetime(2026, 11, 26, 20, 0, tzinfo=timezone.utc))
    assert not stale_closure(planned, now)


def test_another_citys_arson_attempt_is_its_blotter_and_its_skyline_is_no_sports_picture():
    """Nov 27, render 297: a day-old Dallas Family Dollar arson attempt (no one hurt) and a Frisco flag-football feature with the
    Dallas skyline."""
    from ftworthtv.filters import another_citys_blotter
    from ftworthtv.images.library import topics_for
    assert another_citys_blotter("Man attempts to set fire to Dallas Family Dollar, DFR says")
    assert not another_citys_blotter("Man arrested after setting fire to Fort Worth apartment complex")
    assert not another_citys_blotter("Arson suspect sought after fire kills 2 in Dallas")
    t = "A groundbreaking new chapter for girls' flag football arrives in Frisco"
    assert "dallas-skyline" not in topics_for(t.lower(), "sports", "dfw", title=t)


def test_the_winning_sides_recap_is_the_same_game_and_predictions_are_not_news():
    """Nov 27, render 298: ESPN's Eagles-side recap and the Cowboys channel's schedule predictions the morning after the
    page posted the 39-38 result; Jerry Jones backing his coach is news."""
    from ftworthtv.filters import hypothetical_sports, same_game
    posted = "Cowboys blow 21-point lead in 39-38 Thanksgiving loss to Eagles"
    assert same_game("Joe Milton has huge game as Eagles shock Cowboys on Thanksgiving", posted)
    assert not same_game("Cowboys' Jones backing Schottenheimer despite 'damning setbacks'", posted)
    assert not same_game("Eagles beat Commanders 24-20", posted)
    assert hypothetical_sports("Predicting the Cowboys' Tough Final Stretch | Special Edition")
    assert hypothetical_sports("2027 NFL Draft: Remaining games that will determine the draft order, including No. 1 overall")
    assert not hypothetical_sports("Cowboys' Jones backing Schottenheimer despite 'damning setbacks'")


def test_a_tiered_ranking_is_a_column_and_another_metros_things_to_do_is_its_event():
    """Nov 27, render 304: CBS Sports' tiered ranking of Cowboys coach candidates, and KXAN's Austin watch party with Kyle Field."""
    from ftworthtv.filters import other_metro_url, roundup_column
    from ftworthtv.images.library import drop_stadiums_off_the_field
    assert roundup_column("A premature, unauthorized, tiered ranking of every possible Dallas Cowboys coach -- should Jerry Jones need it")
    assert not roundup_column("Cowboys' Jones backing Schottenheimer despite 'damning setbacks'")
    assert other_metro_url("https://www.kxan.com/things-to-do/state-theatre-to-host-free-texas-vs-texas-am-rivalry-watch-party/")
    assert not other_metro_url("https://www.wfaa.com/things-to-do/fort-worth-stock-show/")
    assert drop_stadiums_off_the_field(["texas-am"], "State Theatre to host free Texas vs. Texas A&M rivalry watch party") == []


def test_an_agencys_name_does_not_make_another_metros_crime_statewide(settings, now):
    """Nov 27, render 305: KENS 5's "Suspect arrested after alleged shooting, pursuit involving DPS trooper in downtown San
    Antonio" passed as statewide news for "A Texas DPS trooper" in its summary. DPS works every city; the story is San Antonio's."""
    from ftworthtv.filters import set_in_other_metro, statewide
    t = "Suspect arrested after alleged shooting, pursuit involving DPS trooper in downtown San Antonio"
    summ = ("A Texas DPS trooper discharged a weapon while pursuing a suspect who allegedly fired at a victim in downtown "
            "San Antonio early Friday, police said.")
    kens = Story(id="k", source="KENS 5 San Antonio", source_kind="rss", title=t, summary=summ,
                 url="https://www.kens5.com/article/news/local/shooting-at-alamo-plaza-downtown-san-antonio/273-b2ff13d7",
                 published=now, extra={"scope": "texas"})
    assert set_in_other_metro(t, summ)
    assert not statewide(kens)
    kept, dropped = filter_stories([kens], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] in ("other-metro crime, not statewide", "another metro's local story",
                                          "not local enough (relevance 0 < 2)")
    # the headline alone need not name the city: the summary's first sentence sets it there
    assert set_in_other_metro("Suspect arrested after pursuit involving DPS trooper", summ)
    # a word about the story's reach still carries it, wherever it started
    amber = Story(id="a", source="KENS 5 San Antonio", source_kind="rss", title="Amber Alert issued for 4-year-old taken in San Antonio",
                  summary="Texas DPS issued an Amber Alert early Friday.", url="https://x/a", published=now)
    assert statewide(amber)
    # an agency story no other metro claims stays statewide
    dps = Story(id="d", source="KXAN Austin", source_kind="rss", title="Texas DPS warns of new driver license text scam",
                summary="The Texas DPS says the texts ask drivers to pay a fake renewal fee.", url="https://x/d", published=now)
    assert statewide(dps)
    # our own city named: not another metro's story
    assert not set_in_other_metro("DPS trooper hurt in crash on I-35W in Fort Worth",
                                  "The trooper was taken to a hospital in Fort Worth after the crash near San Antonio's convoy.")


def test_another_citys_community_feature_and_the_same_vote_of_confidence(settings, now):
    """Nov 27, render 309: WFAA's Dallas ministry Thanksgiving dinner was drafted as regional news with a stock turkey plate,
    and WFAA's "Jerry Jones says he still believes in Brian Schottenheimer ..." six hours after ESPN's "Cowboys' Jones backing
    Schottenheimer despite 'damning setbacks'" went out."""
    from ftworthtv.filters import another_citys_community_feature, same_vote_of_confidence
    from ftworthtv.images.subject import happened
    dallas = "Forced to flee their countries, Dallas gave them a place at the table this Thanksgiving"
    assert another_citys_community_feature(dallas)
    assert another_citys_community_feature("'A little bit of joy': Dallas Animal Shelter dogs get a Thanksgiving feast")
    assert not another_citys_community_feature("North Texas community rallies to keep local students in Macy's Thanksgiving Day Parade")
    assert not another_citys_community_feature("Fort Worth and Dallas churches team up for toy drive")
    assert not another_citys_community_feature("Grapevine family's lights display draws crowds")
    story = Story(id="wfaa", source="WFAA", source_kind="rss", title=dallas,
                  summary="For 16 years, a Dallas couple and their ministry have welcomed hundreds of refugees to the Thanksgiving table.",
                  url="https://www.wfaa.com/article/life/heartwarming/forced-to-flee/287-943ef796", published=now)
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "another city's community feature"
    assert happened(dallas)                          # a dinner that took place is a happening: no stock plate
    assert not happened("Where to find Thanksgiving dinner in Fort Worth")
    posted = "Cowboys' Jones backing Schottenheimer despite 'damning setbacks'"
    assert same_vote_of_confidence("Jerry Jones says he still believes in Brian Schottenheimer despite mounting meltdowns by Cowboys",
                                   "Jerry Jones says he still believes Brian Schottenheimer is the right coach for the Dallas Cowboys.", posted)
    assert not same_vote_of_confidence("Jerry Jones says Cowboys will sign Micah Parsons to an extension", "", posted)
    assert not same_vote_of_confidence("Rangers back Bochy for 2027 season", "", posted)


def test_a_uniforms_listicle_is_a_column_and_no_other_citys_skyline_stands_in():
    """Nov 27, render 310: ESPN's "Houston's all-black threads top best uniforms of college football Week 13" drafted as Texas
    sports with the Houston skyline."""
    from ftworthtv.filters import roundup_column
    from ftworthtv.images.library import topics_for
    t = "Houston's all-black threads top best uniforms of college football Week 13"
    assert roundup_column(t)
    assert roundup_column("Rams and Cowboys top Week 12 uniforms")
    assert not roundup_column("TCU unveils new uniforms for rivalry game")
    assert not roundup_column("Cowboys top Chiefs 31-28 in throwback uniforms")
    assert not roundup_column("Cowboys top Lions in uniforms")
    assert roundup_column("The top 10 uniforms of rivalry week")
    body = "Houston's threads will blend into the Texas sky for its Week 13 clash against Baylor."
    for cat in ("sports", "community", "crime"):
        topics = topics_for(f"{t} {body}".lower(), cat, "texas", title=t)
        assert not any(x in topics for x in ("houston-skyline", "dallas-skyline", "austin-skyline", "san-antonio-skyline")), (cat, topics)


def test_a_fire_two_days_gone_is_not_breaking_and_another_states_story_is_its_own():
    """Nov 27, render 311: NBC 5's Weatherford aerospace-plant fire (the lead: the city "lifted a shelter-in-place order on
    Wednesday morning after a two alarm fire") came through the feed on Friday as breaking news, and CBS Texas's "Pregnant
    prisoner escapes ... after officers stop at Whataburger in New Mexico" passed as Texas news on "Whataburger"."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import another_states_story, stale_happening
    friday = datetime(2026, 11, 27, 15, 15, tzinfo=ZoneInfo("America/Chicago"))
    t = "‘Everything is under control' after fire at Aerospace facility: Weatherford fire chief"
    lead = ("The city of Weatherford lifted a shelter-in-place order on Wednesday morning after a two alarm fire at Weatherford "
            "Aerospace. No one was hurt and the cause of the fire is under investigation.")
    assert stale_happening(t, lead, friday) == "Wednesday"
    assert stale_happening("Two hurt in Tuesday night shooting in Fort Worth", "Two people were shot Tuesday night.", friday) == "Tuesday"
    assert not stale_happening("Crews battle house fire in east Fort Worth", "Firefighters battled a house fire Friday morning.", friday)
    assert not stale_happening("Crash closes I-35W lanes", "A crash on Thursday night closed lanes.", friday)        # yesterday
    assert not stale_happening("Police identify man killed in Wednesday crash", "Police identified the man killed Wednesday.", friday)
    assert not stale_happening("Trial set in shooting case", "The trial will begin Monday in the shooting case.", friday)
    assert another_states_story("Pregnant prisoner escapes in corrections vehicle after officers stop at Whataburger in New Mexico")
    assert not another_states_story("Chiefs fans celebrate in Kansas City")
    assert not another_states_story("Fort Worth man arrested in Oklahoma")
    assert not another_states_story("Texas family missing in Mexico")
    assert infer_category(_story("Pregnant prisoner escapes in corrections vehicle")) == "crime"


def test_an_advice_piece_is_not_news_and_a_month_old_dallas_crime_is_old():
    """Nov 28, render 331: NBC 5's "Holiday stress adding up? North Texas experts share tips to protect your mental health"
    was drafted as community news with the Fort Worth skyline, and NBC 5's "'Fighting for her remains': Family seeks to bring
    Dallas shooting victim home" (a Halloween-night Deep Ellum shooting, nearly a month ago) as a crime text card."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import another_citys_old_crime, evergreen_explainer
    assert evergreen_explainer("Holiday stress adding up? North Texas experts share tips to protect your mental health")
    assert evergreen_explainer("Doctors offer tips to stay healthy during flu season")
    assert not evergreen_explainer("Fort Worth police share tips after rash of car break-ins")
    saturday = datetime(2026, 11, 28, 8, 15, tzinfo=ZoneInfo("America/Chicago"))
    lead = ("The siblings of a woman killed during a series of shootings in Dallas' Deep Ellum entertainment district on "
            "Halloween night are fighting to bring her home to Iowa nearly a month after her death.")
    assert another_citys_old_crime("‘Fighting for her remains': Family seeks to bring Dallas shooting victim home", saturday, lead)
    assert not another_citys_old_crime("Dallas police investigate overnight shooting", saturday, "Police were called at 2 a.m.")


def test_a_match_card_is_a_listing_and_next_years_opener_is_a_schedule_note():
    """Nov 28, render 336: CBS Sports' "WWE Survivor Series 2026 card: Complete list of matches ..." and "USC vs. Texas Tech to
    open 2027 season ..." were drafted as sports text cards."""
    from ftworthtv.filters import digest_title, future_season_schedule
    assert digest_title("WWE Survivor Series 2026 card: Complete list of matches and participants for WarGames in Houston")
    assert digest_title("UFC 330 full card and start time")
    assert future_season_schedule("USC vs. Texas Tech to open 2027 season: Trojans, Red Raiders set for Las Vegas meeting", 2026)
    assert future_season_schedule("TCU, Notre Dame set 2028 season opener in Dublin", 2026)
    assert not future_season_schedule("TCU to open 2026 season against Utah", 2026)
    assert not digest_title("Cowboys beat Chiefs to open the season")


def test_defeated_by_is_a_result_and_the_in_store_idiom_is_not_a_shop():
    """Nov 28, render 337: WFAA's "No. 9 Texas Tech beats TCU 48-27 ..." was still drafting a day after TCU Athletics'
    "TCU Defeated by No. 11 Texas Tech" went out, and CBS News Texas's "Windy weekend for North Texas in store" was business."""
    from ftworthtv.filters import infer_category, same_game
    from ftworthtv.models import Story
    assert same_game("No. 9 Texas Tech beats TCU 48-27 to secure spot against No. 2 Utah in Big 12 title game",
                     "TCU Defeated by No. 11 Texas Tech")
    assert same_game("Horned Frogs fall at Baylor", "Baylor tops TCU 31-24")
    assert not same_game("Bill defeated in Texas Senate", "Texas Senate passes bill")
    windy = Story(id="w", source="CBS News Texas", source_kind="rss", title="Windy weekend for North Texas in store", summary="", url="u")
    assert infer_category(windy) == "weather"
    shop = Story(id="s", source="FW Report", source_kind="rss", title="New H-E-B store opens in Fort Worth's Alliance area",
                 summary="The store opens Wednesday with 400 jobs.", url="u")
    assert infer_category(shop) == "business"


def test_weekend_box_office_grosses_are_trade_numbers():
    """Nov 28, render 338: Deadline's Thanksgiving box-office update went to a draft with 4DX theater seats."""
    from ftworthtv.filters import industry_trade
    assert industry_trade("‘Sunrise On The Reaping’ Warming Up $83M+ 5-Day As Thanksgiving Stretch Box Office Sees $220M+ – Update")
    assert industry_trade("Box Office: ‘Hunger Games: Sunrise on the Reaping’ Continues Its Rule With $22.5 Million")
    assert industry_trade("‘Wicked: For Good’ Box Office Climbs To $400M Worldwide – Update")
    assert not industry_trade("‘Wicked: For Good’ tops box office with $150 million opening")    # the result is the moment
    assert not industry_trade("Fort Worth Stock Show sets attendance record")


def test_one_teams_other_games_are_not_the_same_game():
    """Nov 28, render 337: TCU women's basketball results and the Mavericks' other NBA Cup games were dropped as "the same game"
    as a TCU men's result or a Mavericks game already posted ("Horned" + "Frogs", a Title Case "Win", a player's two names)."""
    from ftworthtv.filters import same_game
    posted_tcu = "Horned Frogs Fall to Blue Jays, 95-87"
    assert not same_game("Horned Frogs Rally Past Georgia Tech in Fort Myers", posted_tcu)
    assert not same_game("Horned Frogs Fall in Overtime to Aggies, 97-92", posted_tcu)
    assert not same_game("Stout Defense Keys No. 15 TCU in Blowout Win Over Utah State",
                         "TCU Finishes Third at Players Era after 88-69 Win over Baylor")
    assert not same_game("Big Second Half Leads TCU to 84-71 Win over No. 17 Miami",
                         "TCU Finishes Third at Players Era after 88-69 Win over Baylor")
    posted_mavs = "Cooper Flagg leads Mavericks' rally to beat Suns, finish 4-0 in NBA Cup group play"
    assert not same_game("Kyrie Irving scores 25, Cooper Flagg 22 as the Mavericks top the Clippers 110-100", posted_mavs)
    assert not same_game("Cooper Flagg has 24 points and 12 assists as Mavericks beat Nuggets 120-101 in NBA Cup contest", posted_mavs)
    # the same game, told another way
    assert same_game("Mavericks beat Suns 120-115 to sweep NBA Cup group", posted_mavs)      # "finish 4-0" is a record
    assert same_game("Creighton beats TCU 95-87", posted_tcu)                                # one score, one shared team


def test_the_result_of_a_previewed_local_game_is_local(tmp_path):
    """Nov 28, render 338: "Sanchez hat trick sends USWNT to the World Cup with 8-0 qualifying victory over El Salvador" was
    'not local enough' the night after "USWNT plays El Salvador in Texas Health Mansfield Stadium" went out."""
    from datetime import datetime, timezone
    from ftworthtv.filters import previewed_local_game
    from ftworthtv.models import Story
    from ftworthtv.state import State
    st = State(tmp_path / "posted.json")
    st.data.setdefault("posted", {})["p1"] = {"at": "2026-11-27T16:43:00-06:00", "category": "sports", "scope": "local",
                                              "title": "USWNT plays El Salvador in Texas Health Mansfield Stadium"}
    st.data["posted"]["p2"] = {"at": "2026-11-27T07:37:00-06:00", "category": "sports", "scope": "local",
                               "title": "TCU Defeated by No. 11 Texas Tech"}
    now = datetime(2026, 11, 28, 4, 0, tzinfo=timezone.utc)
    result = Story(id="r", source="WFAA Sports", source_kind="rss", url="u", summary="",
                   title="Sanchez hat trick sends USWNT to the World Cup with 8-0 qualifying victory over El Salvador")
    assert previewed_local_game(st, result, now) == "USWNT plays El Salvador in Texas Health Mansfield Stadium"
    # a posted result is not a preview: another game of the same opponent stays where it is
    other = Story(id="o", source="ESPN", source_kind="rss", url="u", summary="", title="Texas Tech beats Utah 30-20 for Big 12 title")
    assert previewed_local_game(st, other, now) is None
    preview_like = Story(id="q", source="ESPN", source_kind="rss", url="u", summary="", title="USWNT to face El Salvador again in March")
    assert previewed_local_game(st, preview_like, now) is None                 # not a result


def test_a_world_cup_qualifier_is_sports():
    """Nov 28, render 339: WFAA's "USWNT qualifies for 2027 FIFA Women's World Cup with win in North Texas" was filed as other."""
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story
    s = Story(id="u", source="WFAA", source_kind="video", url="u", title="USWNT qualifies for 2027 FIFA Women's World Cup with win in North Texas",
              summary="The U.S. women beat El Salvador 8-0 in the 2026 Concacaf W Championship quarterfinal.")
    assert infer_category(s) == "sports"


def test_qualifying_with_a_win_is_a_result():
    """Nov 28: after WFAA's video "USWNT qualifies for 2027 FIFA Women's World Cup with win in North Texas" went out, WFAA
    Sports' article on the same 8-0 game must read as the same game."""
    from ftworthtv.filters import same_game
    posted = "USWNT qualifies for 2027 FIFA Women's World Cup with win in North Texas"
    assert same_game("Sanchez hat trick sends USWNT to the World Cup with 8-0 qualifying victory over El Salvador", posted)
    assert not same_game("USWNT to face El Salvador again in March", posted)


def test_one_deadly_incident_told_twice_is_the_same_news():
    """Nov 28, render 342: CBS News Texas's "Arlington shooting leaves teen dead, police report" came seven hours after WFAA's
    "Arlington police investigating fatal apartment complex shooting, officials say" went out."""
    import inspect
    from ftworthtv import pipeline
    from ftworthtv.filters import same_fatal_incident
    posted = "Arlington police investigating fatal apartment complex shooting, officials say"
    assert same_fatal_incident("Arlington shooting leaves teen dead, police report", "", posted)
    assert not same_fatal_incident("Arlington police arrest teen in deadly apartment shooting", "", posted)   # an arrest is news
    assert not same_fatal_incident("Another deadly shooting in Arlington overnight", "", posted)
    assert not same_fatal_incident("Fort Worth shooting leaves man dead", "", posted)
    assert not same_fatal_incident("Arlington crash leaves 1 dead", "", posted)
    assert not same_fatal_incident("Arlington shooting leaves man hurt", "", posted)
    assert pipeline.FATAL_TWIN_HOURS == 18      # from the later story's own publication (render 1113)
    assert "hours=FATAL_TWIN_HOURS" in inspect.getsource(pipeline)


def test_a_possessive_ends_a_name_in_the_incident_check():
    """Nov 28, render 345: NBC 5's "Chris Bosh's Texas home burns in massive fire" drafted five hours after WFAA's "Fire burns
    at mansion linked to NBA star Chris Bosh, officials say" went out."""
    from ftworthtv.filters import same_incident
    assert same_incident("Chris Bosh's Texas home burns in massive fire", "",
                         "Fire burns at mansion linked to NBA star Chris Bosh, officials say")
    assert not same_incident("Fort Worth's Magnolia Avenue fire displaces family", "", "Fire at Chris Bosh mansion")


def test_a_tournament_guide_is_a_roundup_and_another_metros_nba_scuffle_is_sports():
    """Nov 28, render 352: ESPN's "Women's Feast Week guide: Silva leads TCU to 10-0 start" drafted after TCU's own 10-0 result
    went out, and KENS 5's "WATCH: Fan shoves Luka Doncic after wristband thrown following Spurs-Lakers game" was "other" and
    drew the Spurs' arena."""
    from ftworthtv.filters import digest_title, infer_category
    from ftworthtv.images.subject import happened
    from ftworthtv.models import Story
    assert digest_title("Women's Feast Week guide: Silva leads TCU to 10-0 start")
    assert not digest_title("Guide to the Fort Worth Stock Show opens Saturday")
    s = Story(id="k", source="KENS 5 San Antonio", source_kind="rss", url="u",
              title="WATCH: Fan shoves Luka Doncic after wristband thrown following Spurs-Lakers game",
              summary="Luka Doncic was shoved by a fan after throwing his wristband toward the seats.")
    assert infer_category(s) == "sports"
    assert happened(s.title)


def test_a_passed_shopping_day_another_programs_recruit_and_a_dated_incident():
    """Nov 29, render 362: NBC 5's Small Business Saturday video drafted for Sunday morning; CBS Sports' Longhorns recruiting
    story; FOX 4's "Memorial grows ..." about the Friday-night Arlington shooting we posted Saturday morning."""
    import inspect
    from datetime import datetime, timezone, timedelta
    from ftworthtv import pipeline
    from ftworthtv.filters import incident_date, other_program_recruiting, stale_dated_title
    central = timezone(timedelta(hours=-6))
    sunday = datetime(2026, 11, 29, 6, 45, tzinfo=central)
    assert stale_dated_title("North Texas shops hope personal touch wins over shoppers on Small Business Saturday", sunday)
    saturday = datetime(2026, 11, 28, 9, 0, tzinfo=central)
    assert not stale_dated_title("North Texas shops gear up for Small Business Saturday", saturday)
    assert other_program_recruiting("Texas lands No. 1 overall prospect Beckham Black as Longhorns continue recruiting momentum")
    assert not other_program_recruiting("TCU lands four-star quarterback from Aledo")
    assert not other_program_recruiting("Cowboys sign veteran linebacker")
    pub = datetime(2026, 11, 28, 21, 18, tzinfo=central)
    assert incident_date("Arlington police are investigating a shooting that killed a 15-year-old boy Friday night.", pub).isoformat() == "2026-11-27"
    assert incident_date("Police are investigating a shooting.", pub) is None
    assert "incident_date" in inspect.getsource(pipeline)


def test_co_stars_are_not_the_dallas_stars_and_windy_is_a_wind_day():
    """Nov 29, render 364: ESPN's "Lakers taught important playoff lesson by Spurs: Co-stars matter" passed the other-metro team
    rule on "Co-stars", and CBS News Texas's "Chilly, windy Sunday in store for North Texas" drew the calm blue-sky skyline."""
    from ftworthtv.filters import other_metro_team
    from ftworthtv.images.subject import weather_topics
    assert other_metro_team("Lakers taught important playoff lesson by Spurs: Co-stars matter")
    assert not other_metro_team("Stars rally past Rockets in overtime")
    assert weather_topics("chilly, windy sunday in store for north texas") == []
    assert "sunshine" in weather_topics("breezy and sunny, high near 60")


def test_two_outlets_reporting_one_signing_are_one_story():
    """Nov 29, render 368: MLB.com's "Rangers adding Imanaga to rotation (source)" and ESPN's "Sources: Left-hander Imanaga,
    Rangers agree to 3-year contract" were drafted in one run."""
    from ftworthtv.filters import same_signing
    posted = "Rangers adding Imanaga to rotation (source)"
    assert same_signing("Sources: Left-hander Imanaga, Rangers agree to 3-year contract", "", posted)
    assert same_signing("Texas Rangers Agree to Three-Year Deal With Shota Imanaga", "", "Imanaga, Rangers finalize three-year contract")
    assert not same_signing("Rangers agree to deal with Imanaga", "", "Rangers sign Eovaldi to two-year extension")   # another player
    assert not same_signing("Cowboys sign kicker Brandon Aubrey to extension", "", posted)                          # another team
    assert not same_signing("Rangers beat Astros 5-3", "", posted)                                                # not a signing


def test_a_former_players_story_with_another_team_is_not_dfw_news():
    """Nov 29, render 374: CBS Sports' "Joe Milton resisted leaving Cowboys after being signed by Eagles but may have found a home
    in Philly" (a feature on the Eagles' quarterback three days after Thanksgiving) was drafted as local sports."""
    from ftworthtv.filters import former_player_elsewhere
    assert former_player_elsewhere("Joe Milton resisted leaving Cowboys after being signed by Eagles but may have found a home in Philly")
    assert former_player_elsewhere("Former Cowboys QB Cooper Rush leads Ravens past Steelers")
    assert not former_player_elsewhere("Cowboys' Micah Parsons leaving for Packers in blockbuster trade")    # the Cowboys' own move
    assert not former_player_elsewhere("Cowboys trade former first-rounder to Eagles for pick")
    assert not former_player_elsewhere("Joe Milton has huge game as Eagles shock Cowboys on Thanksgiving")      # their game
    assert not former_player_elsewhere("Klay Thompson has found a home with the Mavericks")


def test_a_recap_of_an_old_game_and_one_ceremony_told_twice():
    """Nov 30, render 396: NBC 5's "Milton 'super composed' while leading Philly to Thanksgiving victory over Dallas" ("... in
    Dallas on Thursday") on Monday, four days after the game's result went out; FOX 4's "Fort Worth breaks ground on Panther
    Island canals and three-acre park" an hour after WFAA's "Fort Worth's Panther Island hosting groundbreaking today"."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import same_ceremony, stale_result
    mon = datetime(2026, 11, 30, 6, 45, tzinfo=ZoneInfo("America/Chicago"))
    assert stale_result("Milton ‘super composed' while leading Philly to Thanksgiving victory over Dallas",
                        "Joe Milton carved out his own little bit of Eagles legacy in Dallas on Thursday.", mon)
    assert not stale_result("Cowboys beat Giants 30-10", "Dallas beat New York on Sunday at AT&T Stadium.", mon)     # yesterday
    assert not stale_result("Mavericks top Suns 110-100", "Dallas will face the Lakers on Thursday after the win.", mon)  # ahead
    assert same_ceremony("Fort Worth breaks ground on Panther Island canals and three-acre park",
                         "Fort Worth's Panther Island hosting groundbreaking today")
    assert not same_ceremony("Fort Worth breaks ground on new Northside library", "Fort Worth's Panther Island hosting groundbreaking today")


def test_one_arrest_described_by_the_same_role_is_one_story():
    """Nov 30, render 398: CBS News Texas's "Fort Worth narcotics officer facing drug charges in Parker County, department reports"
    a day after WFAA's "Fort Worth narcotics officer arrested for possession of controlled substance, officials say" went out."""
    from ftworthtv.filters import same_charged_person
    assert same_charged_person("Fort Worth narcotics officer facing drug charges in Parker County, department reports", "",
                               "Fort Worth narcotics officer arrested for possession of controlled substance, officials say")
    assert not same_charged_person("Fort Worth police officer charged with DWI", "", "Fort Worth police officer arrested in assault case")
    assert not same_charged_person("Arlington narcotics officer arrested", "", "Fort Worth narcotics officer arrested for possession")


def test_someone_from_one_city_arrested_in_another_is_one_arrest():
    """Nov 30, render 403: "Dallas man arrested after allegedly arranging to meet 15-year-old in Prosper" was held by the crime
    cap for the next day, after FOX 4's "Dallas man arrested on felony online solicitation charge after Prosper police track
    vehicle with drone" went out that morning."""
    from ftworthtv.filters import same_charged_person
    posted = "Dallas man arrested on felony online solicitation charge after Prosper police track vehicle with drone"
    assert same_charged_person("Dallas man arrested after allegedly arranging to meet 15-year-old in Prosper", "", posted)
    assert not same_charged_person("Dallas man arrested after crash in Plano", "", posted)                    # another city
    assert not same_charged_person("Fort Worth man arrested in Fort Worth shooting", "", "Fort Worth man arrested for DWI crash")


def test_another_teams_player_status_and_a_class_of_commits_are_not_ours():
    """Nov 30, render 407: ESPN's "UGA RB Frazier will try to practice on injured ankle ahead of SEC clash vs. Texas" and
    "Men's 2027 commit fits: No. 1 Beckham Black gives Texas a massive win" (the commitment skipped the day before)."""
    from ftworthtv.filters import opponents_player_status, other_program_recruiting
    assert opponents_player_status("UGA RB Frazier will try to practice on injured ankle ahead of SEC clash vs. Texas")
    assert opponents_player_status("Eagles' Hurts questionable vs. Cowboys")
    assert not opponents_player_status("Texas QB Manning practices on injured ankle ahead of SEC title game vs. Georgia")
    assert not opponents_player_status("Georgia, Texas meet in final SEC championship with playoff stakes and history on the line")
    assert not opponents_player_status("Georgia beats Texas 35-10 for SEC title")                        # a result is ours too
    assert other_program_recruiting("Men's 2027 commit fits: No. 1 Beckham Black gives Texas a massive win")
    assert not other_program_recruiting("TCU lands 2027 commit from Aledo")                              # a local program's


def test_only_a_games_result_follows_its_preview_and_a_hot_board_is_no_story(tmp_path):
    """Nov 30, render 409: KHOU's "Pregnant inmate with Houston-area ties back in custody after New Mexico escape" became local
    through the 12:50 post "TCU targets Jason Eck as next coach: New Mexico boss emerges ..." ("escape" read as a result, "New
    Mexico" as the opponent); and CBS Sports' coaching "hot board" came after the search's real news went out."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import digest_title, previewed_local_game
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2026, 11, 30, 19, 12, tzinfo=timezone.utc)
    st = State(tmp_path / "posted.json")
    st.data["posted"]["eck"] = {"at": (now - timedelta(minutes=22)).isoformat(), "category": "sports", "scope": "local",
                                "title": "TCU targets Jason Eck as next coach: New Mexico boss emerges as leading candidate to replace Sonny Dykes"}
    inmate = Story(id="k", source="KHOU 11 Houston", source_kind="rss", url="https://www.khou.com/x",
                   title="Pregnant inmate with Houston-area ties back in custody after New Mexico escape",
                   summary="A pregnant inmate is back in custody after escaping from a prison transport vehicle in New Mexico.")
    assert previewed_local_game(st, inmate, now) is None
    st.data["posted"]["eck"]["title"] = "TCU hosts New Mexico in the Frogs' bowl game tonight"     # a real preview still works
    result = Story(id="r", source="ESPN", source_kind="rss", url="https://espn.com/x", category_hint="sports",
                   title="TCU beats New Mexico 31-17 in bowl game", summary="TCU beat New Mexico 31-17.")
    assert previewed_local_game(st, result, now) == "TCU hosts New Mexico in the Frogs' bowl game tonight"
    assert digest_title("TCU football coaching search 2026: Candidates, hot board, names to watch from Horned Frogs experts")
    assert not digest_title("TCU narrows coaching search to two candidates as Horned Frogs inch closer to tapping Sonny Dykes' successor")


def test_a_numbered_list_of_coaches_a_team_should_consider_is_a_hot_board():
    """Dec 28, render 1380: CBS Sports' "Jerry Jones says Bill Parcells-like hire may be 'great idea:' 7 coaches Cowboys should
    consider" was drafted as a text card whose caption was the column's own stat line, not anything Jones said."""
    from ftworthtv.filters import digest_title
    assert digest_title("Jerry Jones says Bill Parcells-like hire may be 'great idea:' 7 coaches Cowboys should consider")
    assert digest_title("5 quarterbacks the Cowboys could target this offseason")
    assert digest_title("3 trade targets the Stars should pursue before the deadline")
    assert digest_title("10 candidates TCU could hire to replace Sonny Dykes")
    assert not digest_title("Jerry Jones says Bill Parcells-like hire may be 'great idea'")      # what he said is news
    assert not digest_title("Cowboys interview 3 candidates for head coach")
    assert not digest_title("7 coaches fired on NFL's Black Monday")
    assert not digest_title("3 candidates file for Fort Worth City Council seat")
    assert not digest_title("2 players could miss Sunday's game with injuries")


def test_render_1380_satire_an_advice_column_a_readers_letter_a_results_map_and_a_company_profile_never_draft(settings, now):
    """Dec 28, render 1380: five items waited for the writer that are not news. Texas Monthly's annual satire ("... Are Our Bum
    Steers of the Year!", where the governor's library portrait would have gone over its jokes) and its advice column ("The
    Texanist: ..."); the Texas Tribune's end-of-year letter to its readers; KXAN's precinct results maps of the Nov. 3 election,
    re-dated eight weeks later; and the Fort Worth Business Press's profile of a construction firm, its name and a slogan filed
    under its own name. Each is dropped ahead of the writer, and the news about the same people and places stays."""
    from datetime import timedelta
    from ftworthtv.filters import column_label, company_profile, filter_stories, reader_appeal, results_map
    from ftworthtv.state import State
    assert column_label("Greg Abbott, Dan Patrick, and Ken Paxton Are Our Bum Steers of the Year!")
    assert column_label("The Texanist: Is Texas Still Texas if Liberals Are in Charge?")
    assert column_label("Texanist: Why do Texans say 'fixin' to'?")
    assert not column_label("Steers sell for record price at Fort Worth Stock Show")
    assert not column_label("Abbott, Patrick and Paxton back new property tax plan")
    assert reader_appeal("After a historic year for Texas and the Tribune, we’re grateful for your support")
    assert reader_appeal("Thank you to our readers: a note from our editor", "")
    assert reader_appeal("A year of Texas news", "Support from readers helped us keep that work free and independent.",
                         "https://www.texastribune.org/2026/12/28/texas-tribune-end-of-year-letter/")
    assert not reader_appeal("'We're grateful for your support,' family of fallen officer says")
    assert not reader_appeal("“We’re grateful for your support,” family says after house fire")
    assert not reader_appeal("Family says they're grateful for community support after fire")
    assert not reader_appeal("Weekly paper closes after 40 years", "The paper relied on support from readers.",
                             "https://example.org/weekly-paper-closes/")      # one signal in the lead is not the outlet's letter
    assert results_map("A comprehensive map of how Texans voted in the 2026 Senate election")
    assert results_map("A comprehensive map of how Texans voted in the 2026 gubernatorial election")
    assert results_map("Interactive map: Tarrant County election results by precinct")
    assert results_map("Results", "https://www.kxan.com/news/your-local-election-hq/2026-governor-precinct-results-map/")
    assert not results_map("Interactive map shows Fort Worth flood zones")
    assert not results_map("Map: Where Fort Worth's new bike lanes will go")
    assert not results_map("Tarrant County voters approve $1.2 billion bond")
    tags = ["Construction", "Featured", "Evans Construction & Consulting"]
    assert company_profile("Evans Consulting & Construction: Building Trust, Moving Forward", tags)
    assert not company_profile("Evans Consulting & Construction: Building Trust, Moving Forward", ["Construction", "Featured"])
    assert not company_profile("Evans Construction wins Fort Worth city contract", tags)
    assert not company_profile("Bell Textron: Company lands $1B Army contract", ["Bell Textron"])
    assert not company_profile("Fort Worth: Growing Fast, Building Big", ["Fort Worth"])     # a place, not a firm

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    when = now - timedelta(hours=1)

    def story(i, source, title, summary="", url="", tags=None, hint="politics"):
        return Story(id=f"r1380-{i}", source=source, source_kind="rss", title=title, summary=summary,
                     url=url or f"https://example.org/r1380-{i}", published=when, category_hint=hint,
                     extra={"feed_tags": tags or []})
    stories = [
        story(1, "Texas Monthly", "Greg Abbott, Dan Patrick, and Ken Paxton Are Our Bum Steers of the Year!"),
        story(2, "Texas Monthly", "The Texanist: Is Texas Still Texas if Liberals Are in Charge?"),
        story(3, "Texas Tribune", "After a historic year for Texas and the Tribune, we’re grateful for your support",
              "We covered elections, a transition of power and the impact of policy decisions across the state. Support from "
              "readers helped us keep that work free and independent.",
              "https://www.texastribune.org/2026/12/28/texas-tribune-end-of-year-letter/", hint="culture"),
        story(4, "KXAN", "A comprehensive map of how Texans voted in the 2026 Senate election",
              "KXAN has mapped precinct-level results in counties across the state to get a better picture of how Texans voted "
              "in the 2026 U.S. Senate election.",
              "https://www.kxan.com/news/your-local-election-hq/2026-senate-precinct-results-map/"),
        story(5, "Fort Worth Business Press", "Evans Consulting & Construction: Building Trust, Moving Forward",
              "For Evans Consulting & Construction, moving forward has meant more than starting a company. It has meant turning "
              "decades of construction experience into a family business built around relationships, personal service and "
              "deliberate growth.",
              "https://fortworthbusiness.com/construction/evans-consulting-construction-building-trust-moving-forward/",
              tags=tags, hint="business"),
    ]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert not kept
    assert reasons["r1380-1"] == reasons["r1380-2"] == "a column"
    assert reasons["r1380-3"].startswith("an outlet's letter to its readers")
    assert reasons["r1380-4"].startswith("an outlet's results map")
    assert reasons["r1380-5"].startswith("a company's profile")


def test_a_ranked_list_of_the_weeks_events_is_a_digest():
    """Nov 30, render 410: CultureMap's "Festive classes top 7 best food and drink events in Fort Worth this week"."""
    from ftworthtv.filters import digest_title
    assert digest_title("Festive classes top 7 best food and drink events in Fort Worth this week")
    assert digest_title("The best holiday events in Fort Worth this weekend")
    assert not digest_title("Fort Worth's Christmas parade returns downtown Saturday")


def test_a_team_names_the_place_of_one_indictment_and_indicts_is_a_happening():
    """Nov 30, render 422: WFAA's "Grand jury indicts former TCU player accused of aggravated assault against teammate" came
    eight hours after NBC 5's "Fmr. TCU player indicted for allegedly hitting teammate in head after practice: docs", with a
    2009 TCU game photo."""
    from ftworthtv.filters import same_charged_person
    from ftworthtv.images.subject import happened
    posted = "Fmr. TCU player indicted for allegedly hitting teammate in head after practice: docs"
    assert same_charged_person("Grand jury indicts former TCU player accused of aggravated assault against teammate", "", posted)
    assert not same_charged_person("Former SMU player arrested for DWI", "", posted)                       # another team
    assert happened("Grand jury indicts former TCU player accused of aggravated assault against teammate")


def test_render_676_two_crime_headlines_in_two_cities_are_two_stories():
    # Dec 8, render 676: WFAA's South Dallas arrest was dropped as the story of Arlington's parking lot shooting arrest,
    # posted at 7:21 pm, on a crime headline's stock words alone (arrest, fatal, police, shooting, year-old)
    from ftworthtv.filters import same_story
    dallas = "Juvenile arrested, charged in November fatal shooting of 29-year-old woman in South Dallas, police say"
    arlington = "Arlington police arrest 19-year-old suspect in fatal parking lot shooting"
    assert not same_story(dallas, arlington)
    assert not same_story(arlington, dallas)
    # one story from two outlets is still one: the same city, or a name both headlines share
    assert same_story("Arlington woman killed; Fort Worth police arrest man in fatal shooting",
                      "Fort Worth police arrest man in fatal shooting of Arlington woman")
    assert same_story("Tarrant County jury convicts Fort Worth man in 2024 fatal shooting",
                      "Fort Worth man convicted in 2024 fatal shooting, Tarrant County DA says")
    assert same_story("Dallas Cowboys star arrested in Frisco on DWI charge, police say",
                      "Cowboys star arrested on DWI charge in Frisco, police say")
    from ftworthtv.filters import two_cities
    # a team's city is the team's, a county holds its cities, and "Dallas-area" or "near" only places a story near a city
    assert not two_cities("Dallas Cowboys star arrested on DWI charge, police say", "Frisco police arrest NFL star on DWI charge")
    assert not two_cities("Tarrant County jury convicts man in fatal shooting", "Fort Worth man convicted in fatal shooting")
    assert not two_cities("Dallas-area teen killed in crash on I-30", "Grand Prairie teen killed in crash")
    assert not two_cities("Man killed in crash near Arlington", "Grand Prairie man killed in crash")
    # a school district spans cities: Keller ISD's middle schools include north Fort Worth's
    assert not two_cities("Man used \"bear hug\" to steal middle school student's phone, Fort Worth police say",
                          "Man arrested after stealing Keller ISD middle school student's phone")
    assert two_cities("1 person killed in a single-vehicle crash, Dallas police say", "One person killed in Fort Worth crash, police say")
    assert two_cities(dallas, arlington)


def test_render_679_an_outlets_own_ticketed_event_is_its_promotion_and_advocates_is_not_a_name(settings, now, tmp_path):
    # Dec 9, render 679: the Fort Worth Business Press's own awards event, sold through its own shop, drafted as events news with
    # Wikimedia volunteers at a summit in Manila for a picture (a search for "Advocates")
    from ftworthtv.filters import own_event_promotion
    from ftworthtv.images.subject import entities
    from ftworthtv.models import Story
    title = "2027 Business Press Advocates for Healthcare"
    url = "https://fortworthbusiness.com/featured/2027-business-press-advocates-for-healthcare/"
    summary = ("In today’s rapidly changing healthcare landscape, this event honors the remarkable individuals and organizations "
               "making a true difference. These Advocates for Healthcare honorees exemplify dedication and support across every "
               "facet of the medical field. Join us as we celebrate their impact, passion, and unwavering commitment to those who "
               "care for us all. Tickets available https://fortworthbusiness.com/shop/individual-ticket-advocates-for-healthcare/")
    assert own_event_promotion(summary, url)
    # a link into its own shop alone, or "join us" with tickets for sale, is enough
    assert own_event_promotion("Reserve a table: https://www.fortworthbusiness.com/shop/table-of-ten/", url)
    assert own_event_promotion("Join us for the CultureMap Tastemaker Awards. Tickets are on sale now.",
                               "https://fortworth.culturemap.com/news/restaurants/tastemakers/")
    # news of someone else's event is not the outlet's promotion
    assert not own_event_promotion("Lynyrd Skynyrd and Foreigner will play Dickies Arena. Tickets go on sale Friday at 10 a.m. "
                                   "through Ticketmaster.", "https://fortworth.culturemap.com/news/entertainment/skynyrd/")
    assert not own_event_promotion("Tickets are available at the garden's website.", "https://www.star-telegram.com/news/x.html")
    assert not own_event_promotion("'Join us,' the organizers said at the vigil.", "https://www.fox4news.com/news/vigil")
    # the words an award uses for people are not a name to search for
    assert entities(title, summary) == [] and entities(title, "") == []
    assert entities("Immigration advocates criticize Dallas County sheriff", "") == ["Dallas County sheriff"]
    # and the filter drops it before a writer or a photo search sees it; a city's own "join us" stays
    state = State(tmp_path / "s.json")
    press = Story(id="fwbp", source="Fort Worth Business Press", source_kind="rss", title=title, summary=summary, url=url,
                  published=now, always_relevant=True)
    city = Story(id="city", source="City of Fort Worth", source_kind="rss", official=True,
                 title="Fort Worth tree lighting returns to Sundance Square Plaza",
                 summary="Join us for the tree lighting downtown. Tickets are available for the reserved seating area.",
                 url="https://www.fortworthtexas.gov/news/2026/12/tree-lighting", published=now, always_relevant=True)
    kept, dropped = filter_stories([press, city], settings, state, now)
    reasons = {s.id: r for s, r in dropped}
    assert reasons.get("fwbp", "").startswith("an outlet selling tickets to its own event")
    assert "city" not in reasons or not reasons["city"].startswith("an outlet selling tickets")


def test_render_679_the_blocklist_matches_words_not_letters_inside_words(settings):
    terms = settings.relevance["blocklist"]              # the live list in config/sources.yaml
    # Dec 9, render 679: "rape" fired inside "skyscraper" and inside "Grapevine", a Tarrant County city
    assert blocked(_story("Iran-backed Houthi rebels strike skyscraper in Saudi capital"), terms) is None
    assert blocked(_story("Grapevine, the Christmas Capital of Texas, kicks off 2026 holiday season"), terms) is None
    assert blocked(_story("Customers support mom-and-pop stores", "Shoppers filled Main Street in Grapevine."), terms) is None
    assert blocked(_story("Bob on Business: GameStop, eBay in joystick battle", "The Grapevine-based retailer said..."), terms) is None
    assert blocked(_story("Fort Worth trumpet player joins the symphony"), terms) is None
    assert blocked(_story("GTA VI's pretentious puzzler makes indie developers feel part of larger culture"), terms) is None
    from ftworthtv.filters import blocklist_hit
    assert not blocklist_hit("rape", "grapevine grapes drapes trapeze scraped")
    # the words themselves, their plurals and the longer forms listed on purpose still block
    assert blocked(_story("Man charged with rape in Fort Worth"), terms) == "rape"
    assert blocked(_story("Arlington man accused of having raped a teen"), terms) == "raped"
    assert blocked(_story("Convicted rapists' parole hearing set"), terms) == "rapist"
    assert blocked(_story("Teacher faces child sexual assault charge"), terms) == "child sexual"
    assert blocked(_story("Conroe ISD teacher arrested on child pornography charges"), terms) == "child pornography"
    assert blocked(_story("Death penalty opponents press governor to curb Texas executions"), terms) == "execution"
    assert blocked(_story("Apple Reveals Top Podcasts of 2026"), terms) == "podcast"
    assert blocked(_story("Trump's tariffs hit Texas ranchers"), terms) == "trump"
    assert blocked(_story("Team discusses show's Trumpian villain"), terms) == "trumpian"
    assert blocked(_story("Photos: Stock Show parade downtown"), terms) == "photos:"
    assert blocked(_story("WFAA+ streams the parade live"), terms) == "wfaa+"
    assert blocklist_hit("quiz", "News quiz: how well do you know Cowtown?")


def test_render_680_a_blade_by_another_name_is_the_stabbing_already_posted_and_a_bar_fight_is_crime():
    from ftworthtv.filters import same_fatal_incident
    posted = "1 dead, 2 injured after stabbing inside Fort Worth bar restroom"       # FOX 4, scheduled for 6:27 am Dec 9
    video = 'Deadly fight with "cutting instrument" reported at Fort Worth bar'      # CBS Texas on YouTube, drafted for 7:17
    lead = ("Police say a man is dead and another is in critical condition after a fight around 2 a.m. Wednesday morning. "
            "Officers said a sharp weapon was used.")
    assert same_fatal_incident(video, lead, posted)
    assert same_fatal_incident("Man dies after knife attack in Fort Worth, police say", "", posted)
    # another city, another kind of incident, or news the first did not have is not the same story
    assert not same_fatal_incident('Deadly fight with "cutting instrument" reported at Arlington bar', "", posted)
    assert not same_fatal_incident("Deadly shooting at Fort Worth bar", "", posted)
    assert not same_fatal_incident('Suspect arrested in deadly "cutting instrument" fight at Fort Worth bar', "", posted)
    # the fight and the weapon are the story, the bar is where: crime, never food
    assert infer_category(_story(video, lead)) == "crime"
    assert infer_category(_story("New cocktail bar opens on Magnolia Avenue", "The bar serves small plates and cocktails.")) == "food"
    # a family's search for a kidney donor is community, whatever its "campaign" for donors is called
    kidney = _story("North Texas family launches website to find kidney donor for 'Uncle Mike'",
                    "The family of a North Texas man is turning to social media and a new website in hopes of finding a kidney "
                    "donor. So far, the campaign continues to reach more potential donors online.")
    assert infer_category(kidney) == "community"


def test_render_682_a_prison_term_for_a_crash_is_a_court_story_not_traffic():
    """Dec 9, render 682: FOX 4's "Texas man gets 20 years for 2025 Fort Worth crash that killed two 19-year-olds" was drafted for
    8:40 as traffic for "crash", so the day's local crime count stayed at one and NBC 5's demolition crackdown came next as a
    second crime text card: four crime cards (a stabbing, a fraud ring, a sentencing, a crackdown) by 9:05 am."""
    sentence = _story("Texas man gets 20 years for 2025 Fort Worth crash that killed two 19-year-olds",
                      "A Tarrant County jury found Brian Hoy guilty of manslaughter and sentenced him to 20 years in prison in "
                      "connection with an April 2025 chain-reaction crash that killed at least three people in south Fort Worth.")
    assert infer_category(sentence) == "crime"
    assert infer_category(_story("Driver given 15 years after deadly I-35W wreck", "The crash killed a mother of two.")) == "crime"
    assert infer_category(_story("Manslaughter charge for driver in Fort Worth crash", "Police say the driver ran a red light.")) == "crime"
    # a crash itself, a contract's years and a time served before stay what they are
    assert infer_category(_story("2 dead after crash on I-35W in north Fort Worth", "Lanes were closed for hours.")) == "traffic"
    assert infer_category(_story("Fort Worth man who spent 20 years in prison for a crash now mentors drivers",
                                 "He talks to teens about the crash on the highway.")) != "crime"
    assert infer_category(_story("TCU coach gets 5 more years in contract extension", "The Horned Frogs extended the coach.")) != "crime"
    assert infer_category(_story("How To Get Cheap Game Pass Ultimate This Black Friday – I Got 26 Months for Under £200",
                                 "A neat trick for the subscription.")) != "crime"


def test_render_784_a_games_highlights_are_sports_whatever_sport_the_words_leave_out():
    """Dec 12, render 784: NBC 5's "Big Game Friday: Mansfield Timberview vs. Argyle highlights" ("Check out our Big Game Friday
    highlights from Mansfield Timberview vs. Argyle") was filed as "other": neither line names a sport, so a playoff game would
    not have counted toward the day's sports posts. A game's highlights between two named sides is a game."""
    from ftworthtv.filters import game_highlights

    nbc = Story(id="v", source="NBC 5 DFW", source_kind="video", title="Big Game Friday: Mansfield Timberview vs. Argyle highlights",
                summary="Check out our Big Game Friday highlights from Mansfield Timberview vs. Argyle", url="https://y/v",
                extra={"scope": "local", "channel": "NBC 5 DFW"})
    assert infer_category(nbc) == "sports"
    assert infer_category(_story("Aledo vs. Denton Ryan highlights | Big Game Friday")) == "sports"
    assert infer_category(_story("Highlights: Cowboys vs. Lions")) == "sports"
    assert infer_category(_story("Big Game Friday: the night's best plays")) == "sports"
    assert infer_category(_story("Southlake Carroll versus Duncanville: full highlights")) == "sports"
    # a debate's, a hearing's or a trial's highlights between two sides stay what they are
    assert not game_highlights("Debate highlights: Cornyn vs. Paxton in the Senate runoff")
    assert not game_highlights("Trial highlights: State vs. Rodriguez, day 3")
    assert not game_highlights("Highlights from the Fort Worth council budget hearing")
    assert infer_category(_story("Debate highlights: Cornyn vs. Paxton in the Senate runoff")) != "sports"
    # highlights with no game in them are not a game
    assert not game_highlights("Holiday light show highlights at the Fort Worth Botanic Garden")
    assert infer_category(_story("Holiday light show highlights at the Fort Worth Botanic Garden")) != "sports"
    # a wrestling show's matchup is still a show, as render 480 decided
    assert infer_category(_story("SmackDown highlights: Cody Rhodes vs. Drew McIntyre at Dickies Arena")) == "events"


def test_render_790_tarrant_countys_small_cities_are_local_news_and_their_namesakes_elsewhere_are_not(settings, now, tmp_path):
    """Dec 12, render 790: WFAA's "Forest Hill Police arrest fugitive wanted for attempted murder in California" was dropped as
    "not local enough (relevance 0 < 2)", and FOX 4's "No injuries after house fire spreads to two sheds in Forest Hill" before
    it: the keywords named Tarrant County's bigger cities and left out the small ones around Fort Worth."""
    keywords = settings.relevance["keywords"]
    for title in ("Forest Hill Police arrest fugitive wanted for attempted murder in California",
                  "No injuries after house fire spreads to two sheds in Forest Hill",
                  "Everman ISD names new superintendent", "Kennedale council approves new police station",
                  "Lake Worth ISD superintendent plans to stay amid uncertainty over state takeover",
                  "Watauga police investigate overnight shooting", "Richland Hills opens new library",
                  "Haslet family loses home in fire", "Pantego police chief retires",
                  "Sansom Park man charged after chase", "Blue Mound water main break leaves homes dry"):
        assert relevance_score(_story(title), keywords) >= 2, title
    # a namesake in another state is not the Tarrant County city, and the Westlake in the news is Austin's
    for title in ("Lake Worth Beach commissioners approve new pier", "Manatees crowd the Lake Worth Lagoon",
                  "Flooding closes roads in Watauga County, N.C.", "Fire destroys home in Forest Hill, Md.",
                  "Westlake's season ends in state semifinals after second-half collapse against C.E. King"):
        assert relevance_score(_story(title), keywords) < 2, title
    # North Richland Hills is one place, not two
    assert relevance_score(_story("North Richland Hills opens new library"), keywords) == 2
    # the WFAA story itself is local news again
    wfaa = Story(id="fh", source="WFAA", source_kind="rss", title="Forest Hill Police arrest fugitive wanted for attempted murder in California",
                 summary="", url="https://www.wfaa.com/article/news/local/forest-hill-police-arrest-fugitive/287-x", published=now)
    kept, dropped = filter_stories([wfaa], settings, State(tmp_path / "s.json"), now)
    assert [s.title for s in kept] == [wfaa.title], dropped
    assert kept[0].extra.get("scope") == "local"


def test_render_1077_a_dallas_neighborhood_is_dallas_and_parents_shot_dead_are_crime(settings, tmp_path):
    """Dec 20, render 1077: NBC 5's "West Oak Cliff community left shaken after young parents killed days apart" was dropped as
    "not local enough (relevance 0 < 2)": the DFW tier read "Dallas" in a headline but not the city's neighborhoods (WFAA's
    southeast Oak Cliff grocery store fire went the same way on Dec 17). Let through, it was filed as community for its
    headline's "community", though its lead says the two parents were shot and killed."""
    from datetime import datetime, timezone

    from ftworthtv.filters import violent_death

    dfw = settings.relevance["dfw_keywords"]
    for title in ("West Oak Cliff community left shaken after young parents killed days apart",
                  "Significant damage to southeast Oak Cliff grocery store after overnight fire",
                  "Shooting near Deep Ellum bar leaves 2 hurt", "Police chase ends in Pleasant Grove crash",
                  "Southwest flight returns to Love Field after bird strike", "Body found in White Rock Lake"):
        assert relevance_score(_story(title), dfw) >= 2, title
    # a neighborhood is Dallas once: with "Dallas police" in the lead it is one place, not two
    assert relevance_score(_story("Two killed at apartment complex", "Shots rang out in Oak Cliff. Dallas police said ..."), dfw) == 1
    # names that mean other places stay out, and Pleasant Grove, Utah is not Dallas's
    for title in ("Pleasant Grove, Utah man charged after crash", "Lakewood Church service draws thousands",
                  "Highland Park parade shooting suspect sentenced"):
        assert relevance_score(_story(title), dfw) < 2, title
    # the Fort Worth keywords are untouched: Oak Cliff is not local news
    assert relevance_score(_story("West Oak Cliff community left shaken after young parents killed days apart"),
                           settings.relevance["keywords"]) == 0

    lead = ("Demetrics Watson worries about walking past the windows in her own apartment. Two people, both 21 and parents of young "
            "sons, were shot and killed last week at the sprawling Fairway Village Apartments in west Oak Cliff. Lakeevon Coats died "
            "Sunday and LaKenya Marsh died Tuesday. Dallas police haven’t announced any arrests or said whether the shootings are "
            "connected. The killings have left families grieving and residents questioning their safety less than a week before "
            "Christmas.")
    now = datetime(2026, 12, 20, 21, 42, tzinfo=timezone.utc)
    nbc = Story(id="oc", source="NBC 5 DFW", source_kind="rss", title="West Oak Cliff community left shaken after young parents killed days apart",
                summary=lead, url="https://www.nbcdfw.com/news/local/west-oak-cliff-community-shaken-young-parents-killed/4120227/",
                published=now)
    assert infer_category(nbc) == "crime"
    kept, dropped = filter_stories([nbc], settings, State(tmp_path / "s.json"), now)
    assert [s.title for s in kept] == [nbc.title], dropped
    assert kept[0].extra.get("scope") == "dfw" and kept[0].category == "crime"
    # a neighborhood's church food drive is still another city's community feature
    church = Story(id="ch", source="CBS News Texas", source_kind="rss", title="Oak Cliff church hopes to reach more families in need: Free food, no questions",
                   summary="", url="https://www.cbsnews.com/texas/news/oak-cliff-church-families-in-need/", published=now)
    kept, dropped = filter_stories([church], settings, State(tmp_path / "s2.json"), now)
    assert not kept and dropped[0][1] == "another city's community feature"

    # "killed" is crime only when the lead says they were shot or stabbed, and the headline names no crash, fire, bill or film
    assert violent_death("Young parents killed days apart", "were shot and killed last week")
    assert violent_death("Man slain outside Fort Worth convenience store", "Police said he was fatally shot.")
    assert not violent_death("Young parents killed days apart", "The two died in separate crashes.")
    assert not violent_death("Two killed in crash on I-35W", "A gunman was not involved; the shootings last week were elsewhere.")
    assert not violent_death("Bill to raise gun age killed in committee", "filed after the Uvalde shooting")
    assert not violent_death("New documentary revisits the man who killed Kennedy", "the assassination's gunfire")
    assert not violent_death("Fort Worth family killed in house fire", "Neighbors heard what sounded like gunshots, then flames.")


def test_render_1080_an_announced_weekday_that_has_passed_is_gone(settings, tmp_path):
    """Dec 20, render 1080: NBC 5's "Volunteers to lay more than 61,000 wreaths at DFW National Cemetery Saturday", published that
    Saturday morning, was still waiting for a picture on Sunday evening: had one turned up, the page would have announced Saturday's
    wreath-laying a day after it happened."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from ftworthtv.filters import passed_announced_day

    tz = ZoneInfo("America/Chicago")
    title = "Volunteers to lay more than 61,000 wreaths at DFW National Cemetery Saturday"
    saturday = datetime(2026, 12, 19, 14, 32, 39, tzinfo=timezone.utc)          # 8:32 am Central, the day of the event
    sunday = datetime(2026, 12, 20, 16, 42, tzinfo=tz)
    assert passed_announced_day(title, saturday, sunday) == "Saturday"
    assert passed_announced_day(title, saturday, datetime(2026, 12, 19, 20, 0, tzinfo=tz)) == ""     # that evening it still stands
    monday = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
    assert passed_announced_day("Fort Worth to host tree lighting Saturday", monday, sunday) == "Saturday"
    assert passed_announced_day("Fort Worth to host tree lighting Saturday", monday, datetime(2026, 12, 18, 9, 0, tzinfo=tz)) == ""
    assert passed_announced_day("Funeral set for Saturday for slain officer", monday, sunday) == "Saturday"
    assert passed_announced_day("City council to vote on budget Tuesday", monday, sunday) == "Tuesday"
    # the weekday is counted from the day the story came out: Wednesday's "Tuesday" is the coming one
    assert passed_announced_day("City council to vote on budget Tuesday", datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc), sunday) == ""
    # a report of what happened, a "to" after a verb, "next Saturday" and a headline with no weekday are left alone
    assert passed_announced_day("Volunteers lay 61,000 wreaths at DFW National Cemetery Saturday", saturday, sunday) == ""
    assert passed_announced_day("Man taken to hospital after shooting Saturday", saturday, sunday) == ""
    assert passed_announced_day("TCU to face Holy Cross next Saturday", monday, sunday) == ""
    assert passed_announced_day("Home for the holidays: Eight North Texas shelters seek short-term pet fosters", saturday, sunday) == ""
    assert passed_announced_day("Severe storms expected to hit North Texas Tuesday", saturday, sunday) == ""
    assert passed_announced_day(title, None, sunday) == ""

    summary = ("Volunteers will place wreaths on the graves of veterans at DFW National Cemetery on Saturday as part of Wreaths Across "
               "America. The ceremony begins at 11 a.m.")
    story = Story(id="wr", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary,
                  url="https://www.nbcdfw.com/news/local/wreaths-across-america-dfw-national-cemetery/4119000/", published=saturday)
    kept, dropped = filter_stories([story], settings, State(tmp_path / "s.json"), sunday.astimezone(timezone.utc))
    assert not kept and "Saturday" in dropped[0][1] and "has passed" in dropped[0][1], dropped
    kept, dropped = filter_stories([story], settings, State(tmp_path / "s2.json"),
                                   datetime(2026, 12, 19, 16, 0, tzinfo=timezone.utc))
    assert not any("has passed" in why for _, why in dropped), dropped


def test_render_1483_a_headline_announcement_takes_the_day_its_lead_sets(settings, tmp_path):
    """Dec 31, render 1483: NBC 5's "Dallas police to release body camera video, provide update on officer shot in 'ambush'"
    ("Dallas police will hold a news conference Thursday morning to provide an update ...") was held by that day's crime cap
    for the next morning, when it would have announced Thursday's news conference on Friday: the rule read a weekday in the
    headline only."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from ftworthtv.filters import passed_announced_day

    tz = ZoneInfo("America/Chicago")
    title = "Dallas police to release body camera video, provide update on officer shot in 'ambush'"
    lead = ("Dallas police will hold a news conference Thursday morning to provide an update on the shooting of an officer in "
            "what the police chief described as an \u201cambush\u201d earlier this week. The news conference is scheduled for 10 a.m. "
            "at police headquarters, where police will show body camera footage of the Dec. 29 shooting.")
    thursday = datetime(2026, 12, 31, 14, 43, tzinfo=timezone.utc)          # 8:43 am Central, the day of the news conference
    friday = datetime(2027, 1, 1, 6, 11, tzinfo=tz)
    assert passed_announced_day(title, thursday, friday, lead) == "Thursday"
    assert passed_announced_day(title, thursday, datetime(2026, 12, 31, 16, 0, tzinfo=tz), lead) == ""   # that day it stands
    assert passed_announced_day(title, thursday, friday) == ""                # the headline alone names no day
    fox = ("Dallas police leaders will hold a news conference Thursday at 10 a.m. to release body-worn camera footage from a "
           "Dallas ambush shooting that wounded an officer. Two juvenile suspects are in custody.")
    assert passed_announced_day("Dallas police to release body camera video from ambush shooting that wounded officer",
                                thursday, friday, fox) == "Thursday"
    # Wednesday evening's "Thursday" is the next day, gone by Friday; a lead's "this morning" is the day the story came out
    wednesday = datetime(2026, 12, 31, 2, 30, tzinfo=timezone.utc)
    assert passed_announced_day(title, wednesday, friday, lead) == "Thursday"
    assert passed_announced_day(title, wednesday, datetime(2026, 12, 31, 9, 0, tzinfo=tz), lead) == ""
    assert passed_announced_day("Fort Worth police to give update on officer shooting", thursday, friday,
                                "Fort Worth police will hold a news conference this morning to share what they know.") == "Thursday"
    # a headline that reports what happened, a lead that sets next week's day and a day the lead's second sentence names stay
    assert passed_announced_day("Dallas police release body camera video from ambush shooting", thursday, friday, fox) == ""
    assert passed_announced_day(title, thursday, friday, "Dallas police will hold a news conference next Thursday.") == ""
    assert passed_announced_day(title, thursday, friday,
                                "An officer was shot early Tuesday in northeast Dallas. Police will hold a news conference "
                                "Thursday.") == ""
    # a headline that sets its own day keeps it: Thursday's "Saturday" has not come by Friday
    assert passed_announced_day("Governor to sign flood bill Saturday", thursday, friday,
                                "The governor will sign the bill Thursday, his office said.") == ""
    assert passed_announced_day("Governor to sign flood bill Saturday", thursday, datetime(2027, 1, 3, 9, 0, tzinfo=tz)) == "Saturday"

    story = Story(id="bc", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead,
                  url="https://www.nbcdfw.com/news/local/dallas-police-to-release-body-camera-video/4123401/", published=thursday)
    kept, dropped = filter_stories([story], settings, State(tmp_path / "s.json"), friday.astimezone(timezone.utc))
    assert not kept and "Thursday" in dropped[0][1] and "has passed" in dropped[0][1], dropped
    kept, dropped = filter_stories([story], settings, State(tmp_path / "s2.json"),
                                   datetime(2026, 12, 31, 16, 0, tzinfo=timezone.utc))
    assert not any("has passed" in why for _, why in dropped), dropped


def test_render_1089_a_banks_chief_is_business_and_a_food_bank_is_no_bank():
    """Dec 20, render 1089: the Fort Worth Report's "JPMorgan CEO bullish on Fort Worth, Texas with growing presence" was filed
    as culture for the "Cultural District" its offices will be in: no business word came in its first 900 characters."""
    dimon = ("Jamie Dimon, the longtime CEO of New York-based JPMorganChase, is bullish on North Texas, and the bank is continuing to "
             "commit resources to growing its presence here. He expects it to stay that way even with new political leadership "
             "taking over next year. That commitment ranges from raising the bank's profile with plans to become the anchor tenant "
             "occupying the top three floors of the Crescent Offices West in Fort Worth Cultural District to growing its branch count.")
    assert infer_category(_story("JPMorgan CEO bullish on Fort Worth, Texas with growing presence", dimon)) == "business"
    # a food bank, a blood bank and a riverbank are no bank
    for title, summary in (("Tarrant Area Food Bank receives $5.75 million donation",
                            "The Tarrant Area Food Bank received a $5.75 million donation to feed families across 13 counties."),
                           ("Carter BloodCare asks donors to give before the holidays",
                            "The blood bank says its supply is low heading into Christmas week, when donations drop."),
                           ("Volunteers clear trash along the Trinity River",
                            "Dozens of volunteers cleared trash from the banks of the Trinity River near Panther Island.")):
        assert infer_category(_story(title, summary)) != "business", title


def test_render_1081_a_preview_read_after_its_game_began_is_overtaken(settings, tmp_path):
    """Dec 20, render 1081: NBC 5's (AP) "Cowboys, Rams seek skid-snapping win late in seasons rife with disappointment" came
    through the feed at 4:35 pm that Sunday and was drafted for 5:51, with the 3:25 kickoff two and a half hours gone."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from ftworthtv.filters import preview_game_begun

    tz = ZoneInfo("America/Chicago")
    title = "Cowboys, Rams seek skid-snapping win late in seasons rife with disappointment"
    lead = ("Both of these teams are coming off back-to-back losses. Although the Dallas Cowboys and the Los Angeles Rams are still "
            "part of the NFC playoff race, they're currently on the outside looking in. When the Cowboys (5-8) visit SoFi Stadium on "
            "Sunday, they realize they'll need a win to stay playoff-eligible if the New York Giants beat Cleveland earlier in the day.")
    sunday_pm = datetime(2026, 12, 20, 22, 35, 55, tzinfo=timezone.utc)
    thursday = datetime(2026, 12, 17, 15, 0, tzinfo=timezone.utc)
    assert preview_game_begun(title, lead, sunday_pm, datetime(2026, 12, 20, 17, 12, tzinfo=tz)) == "Sunday"
    assert preview_game_begun(title, lead, thursday, datetime(2026, 12, 18, 10, 0, tzinfo=tz)) == ""          # days ahead
    assert preview_game_begun(title, lead, thursday, datetime(2026, 12, 20, 9, 0, tzinfo=tz)) == ""           # game-day morning
    assert preview_game_begun(title, lead, thursday, datetime(2026, 12, 21, 9, 0, tzinfo=tz)) == "Sunday"     # played
    # a kickoff the lead names counts (an ET time is an hour earlier here); a night game counts from 6 pm
    timed = lead.replace("on Sunday", "on Sunday at 7:20 p.m. ET")
    assert preview_game_begun(title, timed, sunday_pm, datetime(2026, 12, 20, 17, 0, tzinfo=tz)) == ""
    assert preview_game_begun(title, timed, sunday_pm, datetime(2026, 12, 20, 17, 55, tzinfo=tz)) == "Sunday"
    night = "Dallas hosts Los Angeles on Sunday night at American Airlines Center."
    assert preview_game_begun("Mavericks host Lakers tonight", night, sunday_pm, datetime(2026, 12, 20, 16, 0, tzinfo=tz)) == ""
    assert preview_game_begun("Mavericks host Lakers tonight", night, sunday_pm, datetime(2026, 12, 20, 17, 45, tzinfo=tz)) == "Sunday"
    # a result, off-field news, a ruling's day, a game already played, a show's name and "next Sunday" are no preview's game day
    late = datetime(2026, 12, 20, 21, 0, tzinfo=tz)
    assert preview_game_begun("Cowboys beat Rams 27-20 to stay alive", "Dallas won on Sunday.", sunday_pm, late) == ""
    assert preview_game_begun("Cowboys fire defensive coordinator", "The Cowboys visit the Rams on Sunday.", sunday_pm, late) == ""
    assert preview_game_begun("Judge clears Texas Tech QB Thomas Castellanos to play in College Football Playoff at Miami",
                              "A hometown judge on Thursday night cleared the way for Castellanos to play in the first-round "
                              "College Football Playoff game at Miami this weekend.", thursday, datetime(2026, 12, 18, 7, 12, tzinfo=tz)) == ""
    assert preview_game_begun("Cowboys look to regroup after facing Eagles", "Dallas played Philadelphia on Sunday. The Cowboys "
                              "visit the Rams next week.", sunday_pm, late) == ""
    assert preview_game_begun("Big Game Friday: North Crowley hopes to win 6A state championship", "",
                              datetime(2026, 12, 18, 14, 0, tzinfo=timezone.utc), datetime(2026, 12, 18, 18, 42, tzinfo=tz)) == ""
    assert preview_game_begun(title, "The Cowboys visit the Rams next Sunday.", sunday_pm, late) == ""

    story = Story(id="cr", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead, published=sunday_pm,
                  url="https://www.nbcdfw.com/news/sports/cowboys-rams-both-seek-a-skid-snapping-win-late-in-seasons-rife-with-disappointment/4120257/")
    kept, dropped = filter_stories([story], settings, State(tmp_path / "s.json"), datetime(2026, 12, 20, 23, 12, tzinfo=timezone.utc))
    assert not kept and "a preview of Sunday's game" in dropped[0][1], (kept, dropped)
    early = Story(id="cr2", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead, published=thursday, url=story.url + "?x")
    kept, dropped = filter_stories([early], settings, State(tmp_path / "s2.json"), datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc))
    assert not any("a preview of" in why for _, why in dropped), dropped


def test_render_1085_a_preview_skip_does_not_hold_the_result_rewritten_at_its_address(settings, tmp_path):
    """Dec 20, render 1085: NBC 5 rewrote AP's preview "Cowboys, Rams seek skid-snapping win late in seasons rife with
    disappointment" (skipped by the session at 5:22, after kickoff) into AP's game story, "Dallas Cowboys eliminated from
    playoff race after loss to Los Angeles Rams", at the same address: the same story id, and the skip held the result back."""
    from datetime import datetime, timezone

    from ftworthtv.filters import skip_outgrown

    preview = "Cowboys, Rams seek skid-snapping win late in seasons rife with disappointment"
    result = "Dallas Cowboys eliminated from playoff race after loss to Los Angeles Rams"
    assert skip_outgrown(preview, result)
    assert not skip_outgrown(preview, preview)                    # the preview itself stays skipped
    assert not skip_outgrown(preview, "Cowboys, Rams both seek a skid-snapping win late in seasons rife with disappointment")
    assert not skip_outgrown("Man shot during altercation in east Fort Worth", "Man dies after shooting in east Fort Worth")
    assert not skip_outgrown("", result)

    now = datetime(2026, 12, 21, 0, 47, tzinfo=timezone.utc)
    state = State(tmp_path / "s.json")
    state.mark_skipped("5f35ff8505291cf3", "a preview of today's Cowboys-Rams game, which kicked off at 3:25 pm: the result is "
                       "the story", datetime(2026, 12, 20, 23, 22, tzinfo=timezone.utc), title=preview)
    url = "https://www.nbcdfw.com/news/sports/cowboys-rams-both-seek-a-skid-snapping-win-late-in-seasons-rife-with-disappointment/4120257/"
    summary = ("Blake Corum rushed for 150 yards and a touchdown, Matthew Stafford threw scoring passes to Kyren Williams and Konata "
               "Mumpfield in the second half, and the Los Angeles Rams eliminated the Dallas Cowboys from playoff contention with a "
               "30-23 victory Sunday.")
    story = Story(id="5f35ff8505291cf3", source="NBC 5 DFW", source_kind="rss", title=result, summary=summary, url=url,
                  published=datetime(2026, 12, 20, 22, 35, 55, tzinfo=timezone.utc))
    kept, dropped = filter_stories([story], settings, state, now)
    assert not any("skipped by the reviewing session" in why for _, why in dropped), dropped
    assert not state.skipped("5f35ff8505291cf3", result) and state.skipped("5f35ff8505291cf3")
    # the page as it read when it was skipped stays skipped
    old = Story(id="5f35ff8505291cf3", source="NBC 5 DFW", source_kind="rss", title=preview, url=url,
                summary="When the Cowboys (5-8) visit SoFi Stadium on Sunday, they will try to end a three-game skid.",
                published=datetime(2026, 12, 20, 22, 35, 55, tzinfo=timezone.utc))
    kept, dropped = filter_stories([old], settings, state, now)
    assert not kept and dropped[0][1] == "skipped by the reviewing session", (kept, dropped)


def test_render_1087_one_crash_and_one_deadly_argument_told_again_are_repeats():
    """Dec 20, render 1087: NBC 5's "3 dead after pickup truck crashes into tree, catches fire in Arlington" came ten hours
    after CBS's "Arlington crash kills 3 people, injures 2 others, police say" went out ("crashes" was not read as a crash),
    and NBC 5's "Argument between two men ends in fatal Fort Worth shooting" 40 minutes after FOX 4's "Man dead after two men
    pull guns during east Fort Worth altercation, police say" ("pull guns" was no kind of incident): both were drafted as new."""
    from ftworthtv.filters import same_count_incident, same_fatal_incident
    crash = "3 dead after pickup truck crashes into tree, catches fire in Arlington"
    posted_crash = "Arlington crash kills 3 people, injures 2 others, police say"
    assert same_count_incident(crash, "", posted_crash) and same_fatal_incident(crash, "", posted_crash)
    assert not same_count_incident(crash, "", "Arlington crash kills 2 people, police say")            # another toll
    assert not same_count_incident(crash, "", "Fort Worth crash kills 3 people, police say")           # another city
    assert same_count_incident("2 hurt in Fort Worth shootings", "", "Fort Worth shooting leaves 2 hurt")
    argument = "Argument between two men ends in fatal Fort Worth shooting"
    posted = "Man dead after two men pull guns during east Fort Worth altercation, police say"
    assert same_fatal_incident(argument, "", posted)
    assert not same_fatal_incident("Man arrested after argument ends in fatal Fort Worth shooting", "", posted)   # an arrest is news
    assert not same_fatal_incident("Argument between two men ends in fatal Arlington shooting", "", posted)      # another city
    assert not same_fatal_incident("Two men pull guns during argument at Fort Worth gas station", "", posted)      # nobody died
    assert not same_fatal_incident("Man dies in Fort Worth crash", "", posted)                                   # another kind


def test_render_791_a_second_victim_hurt_in_the_same_shooting_is_not_a_newer_fact():
    """Dec 12, render 791: CBS's "Teen killed, another wounded after shooting in Fort Worth, police say" waited behind the crime
    cap after WFAA's write-up of the same Hardy Street shooting went out at 11:25 am; "another" read as a newer fact, so the
    page would have told the shooting twice."""
    from ftworthtv.filters import same_fatal_incident, same_rare_fatal_incident

    posted = "17-year-old killed in Fort Worth in shooting following an argument. Police searching for suspect"
    assert same_fatal_incident("Teen killed, another wounded after shooting in Fort Worth, police say", "", posted)
    assert same_fatal_incident("1 dead, another hospitalized after Fort Worth shooting", "", posted)
    assert same_fatal_incident("Teen killed, second teen injured in Fort Worth shooting", "", posted)
    # a second death, another shooting, an arrest or a name is still news
    assert not same_fatal_incident("Second victim dies after Fort Worth shooting that killed teen", "", posted)
    assert not same_fatal_incident("Another deadly shooting in Fort Worth overnight", "", posted)
    assert not same_fatal_incident("Teen killed, another wounded in Fort Worth shooting; suspect arrested", "", posted)
    assert not same_fatal_incident("Fort Worth police name teen killed in shooting, another wounded", "", posted)
    # a street race: one killed and another hurt is the race itself
    raced = "Spectator killed in Fort Worth street racing crash"
    assert same_rare_fatal_incident("1 killed, another injured in Fort Worth street racing crash", "", raced)
    assert not same_rare_fatal_incident("Another street racing crash kills driver in Fort Worth", "", raced)


def test_render_800_a_results_page_that_asks_who_won_is_not_a_story(settings, tmp_path):
    """Dec 12, render 800: WFAA's "Dallas Marathon results: Who won the 10K, 5K?" ("With the marathon, half marathon and
    ultra marathon still to come, already a number of other races have gotten the weekend going") was drafted for 4:20 pm as
    a sports text card whose caption named no winner."""
    from datetime import datetime, timezone
    from ftworthtv.filters import digest_title, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    assert digest_title("Dallas Marathon results: Who won the 10K, 5K?")
    assert digest_title("Cowtown Marathon results: See who won the half marathon")
    assert digest_title("Fort Worth Stock Show rodeo results: Which cowboys took home the top prizes")
    assert not digest_title("Kenyan runner wins Dallas Marathon for third straight year")            # the winner is the story
    assert not digest_title("Who won the Cowtown Marathon? Fort Worth runner takes the half")
    assert not digest_title("Tarrant County election results show who won the runoff")             # a story about the results
    now = datetime(2026, 12, 12, 21, 42, tzinfo=timezone.utc)
    story = Story(id="f24eff1e1f44fe5d", source="WFAA Sports", source_kind="rss", title="Dallas Marathon results: Who won the 10K, 5K?",
                  summary=("With the marathon, half marathon and ultra marathon still to come, already a number of other races "
                           "have gotten the weekend going."),
                  url="https://www.wfaa.com/article/news/local/dallas-county/dallas-marathon-results-who-won-races/287-3be72086",
                  published=datetime(2026, 12, 12, 21, 19, 37, tzinfo=timezone.utc), category_hint="sports")
    kept, dropped = filter_stories([story], settings, State(tmp_path / "s.json"), now)
    assert not kept and dict((s.title, r) for s, r in dropped).get(story.title) == "a digest, not a story", dropped


def test_render_815_the_arrest_the_post_reported_is_no_newer_fact():
    """Dec 13, render 815: WFAA's YouTube "Juvenile arrested in connection to deadly shooting in Fort Worth" was drafted for
    6:55 am, twenty-five minutes after FOX 4's "Teen charged with murder of 17-year-old girl after opening fire on vehicle in
    Fort Worth, police say" went out on the same Hardy Street shooting: opening fire was a fire to the incident kinds and no
    shooting, and the arrest read as a newer fact."""
    from ftworthtv.filters import _INCIDENT_KINDS, same_fatal_incident

    kinds = dict(_INCIDENT_KINDS)
    for shots in ("after opening fire on vehicle", "Officers returned fire", "A gunman opened fire at a party"):
        assert kinds["shooting"].search(shots) and not kinds["fire"].search(shots), shots
    for fire in ("1 dead in Fort Worth house fire", "Crews battle blaze at Fort Worth apartments", "Fire crews open hydrants"):
        assert kinds["fire"].search(fire) and not kinds["shooting"].search(fire), fire
    posted = "Teen charged with murder of 17-year-old girl after opening fire on vehicle in Fort Worth, police say"
    assert same_fatal_incident("Juvenile arrested in connection to deadly shooting in Fort Worth", "", posted)
    assert same_fatal_incident("Police arrest teen in deadly Fort Worth shooting", "", posted)
    # an arrest the post did not report, a second arrest, someone else arrested, a name or another city is still news
    first = "17-year-old killed in Fort Worth in shooting following an argument. Police searching for suspect"
    assert not same_fatal_incident("Juvenile arrested in connection to deadly shooting in Fort Worth", "", first)
    assert not same_fatal_incident("Second teen arrested in deadly Fort Worth shooting", "", posted)
    assert not same_fatal_incident("Man arrested in deadly Fort Worth shooting", "", posted)
    assert not same_fatal_incident("Teen's mother charged after deadly Fort Worth shooting", "", posted)
    assert not same_fatal_incident("Fort Worth police name teen arrested in deadly shooting", "", posted)
    assert not same_fatal_incident("Teen arrested in deadly Arlington shooting", "", posted)
    assert not same_fatal_incident("Juvenile arrested after deadly Fort Worth house fire", "", posted)


def test_render_816_a_north_texas_mosques_gathering_in_allen_is_allens(settings, tmp_path):
    """Dec 13, render 816: FOX 4's "North Texas mosque hosts interfaith gathering in response to recent attacks" (lead: "ALLEN,
    Texas - One day after a deadly shooting at a Milwaukee mosque, a North Texas mosque is opening its doors ...") was filed as
    crime for the Milwaukee shooting in its lead and drafted for 8:10 am as a crime text card: an Allen congregation's gathering
    with no tie to our side, like render 783's video of North Texas Muslim leaders reacting to the attack."""
    from datetime import datetime, timezone
    from ftworthtv.filters import faith_gathering, filter_stories, infer_category
    from ftworthtv.models import Story
    from ftworthtv.state import State
    assert faith_gathering("North Texas mosque hosts interfaith gathering in response to recent attacks")
    assert faith_gathering("Fort Worth churches hold prayer vigil for flood victims")
    assert faith_gathering("Arlington synagogue opens its doors to neighbors for Hanukkah")
    assert not faith_gathering("Man arrested after shooting outside church vigil")     # still crime
    assert not faith_gathering("Church van stolen from Fort Worth parking lot")
    assert not faith_gathering("Fort Worth church celebrates 150 years")                 # no gathering in the headline
    now = datetime(2026, 12, 13, 12, 42, 21, tzinfo=timezone.utc)
    summary = ("ALLEN, Texas - One day after a deadly shooting at a Milwaukee mosque, a North Texas mosque is opening its doors to "
               "people of different faiths. You don't have to be Muslim to walk through the doors of the Baitul Ikram Mosque in Allen. "
               "In fact, the people who worship there said they want to hear from those who don't share their beliefs. \"We want to "
               "remove those misunderstandings, misconceptions,\" said Irshad Malhi Imam. \"So we are, you know, welcome to all "
               "people. We welcome all people, whatever they have feeling, let them come, and we can talk.\" It's an invitation that "
               "carries a different weight after Friday’s targeted attack on the Milwaukee Islamic Dawah Center. One person was "
               "killed and another was wounded by a shooter outside the mosque. The FBI is also investigating arson after two "
               "mosques in South Texas caught fire within hours of each other earlier this month. Organizers of…")

    def story(title: str, text: str, sid: str) -> Story:
        return Story(id=sid, source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=text,
                     url="https://www.fox4news.com/news/north-texas-mosque-hosts-interfaith-gathering-response-recent-attacks",
                     published=datetime(2026, 12, 13, 3, 23, 35, tzinfo=timezone.utc),
                     extra={"feed_title": "Latest News | FOX 4 News", "national": False, "feed_tags": []})
    allen = story("North Texas mosque hosts interfaith gathering in response to recent attacks", summary, "202821ee8e3da3f5")
    assert infer_category(allen) == "community"
    kept, dropped = filter_stories([allen], settings, State(tmp_path / "s.json"), now)
    assert not kept and dict((s.title, r) for s, r in dropped).get(allen.title) == "another city's community feature", dropped
    # the same gathering at a mosque on our side stays
    ours = story("North Texas mosque hosts interfaith gathering in response to recent attacks",
                 summary.replace("ALLEN, Texas", "FORT WORTH, Texas").replace("Mosque in Allen", "Mosque in Fort Worth"), "ours816")
    kept, dropped = filter_stories([ours], settings, State(tmp_path / "s2.json"), now)
    assert [s.title for s in kept] == [ours.title], dropped
    assert kept[0].category == "community"


def test_render_818_a_teen_suspect_arrested_is_the_teen_the_post_reported_charged(tmp_path):
    """Dec 13, render 818: NBC 5's "Teen suspect arrested in fatal Fort Worth shooting that killed teen girl" waited on the day's
    crime cap, one pace fill away from going out after FOX 4's "Teen charged with murder of 17-year-old girl after opening fire
    on vehicle in Fort Worth, police say" (6:30 am) on the same Hardy Street shooting: the arrest read as a newer fact because
    the word ahead of "arrested" was "suspect", no kind of person."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import _accused_groups, same_fatal_incident
    from ftworthtv.state import State

    posted = "Teen charged with murder of 17-year-old girl after opening fire on vehicle in Fort Worth, police say"
    nbc = "Teen suspect arrested in fatal Fort Worth shooting that killed teen girl"
    lead = ("Police arrested a teenager in connection to a shooting in Fort Worth’s Northwest Division that killed a teenage girl "
            "and injured a boy early Saturday morning. Fort Worth officers were dispatched to a shooting call at a residential "
            "roadway in the 3700 block of Hardy Street.")
    assert _accused_groups(nbc) == {"teen"}
    assert same_fatal_incident(nbc, lead, posted) and same_fatal_incident(nbc, "", posted)
    assert same_fatal_incident("Juvenile suspect arrested in deadly Fort Worth shooting", "", posted)
    # two suspects, a suspect of no stated kind, another kind of person, another city or a name is still news
    assert not same_fatal_incident("Teen suspects arrested in deadly Fort Worth shooting", "", posted)
    assert not same_fatal_incident("Suspect arrested in deadly Fort Worth shooting", "", posted)
    assert not same_fatal_incident("Man suspect arrested in deadly Fort Worth shooting", "", posted)
    assert not same_fatal_incident("Teen suspect arrested in deadly Arlington shooting", "", posted)
    assert not same_fatal_incident("Fort Worth police name teen suspect arrested in deadly shooting", "", posted)
    # the shooting's first post, before any arrest, leaves the arrest news
    first = "17-year-old killed in Fort Worth in shooting following an argument. Police searching for suspect"
    assert not same_fatal_incident(nbc, lead, first)
    # the 6:30 am post holds it back for the rest of the day, as the pipeline looks it up
    tz = ZoneInfo("America/Chicago")
    state = State(tmp_path / "posted.json")
    state.data["posted"]["caa96982d3cd3629"] = {"at": datetime(2026, 12, 13, 6, 30, tzinfo=tz).isoformat(), "title": posted}
    now = datetime(2026, 12, 13, 7, 43, tzinfo=tz)
    assert state.recent_title_like(nbc, now, hours=18, match=lambda x, y: same_fatal_incident(x, lead, y)) == posted


def test_render_851_a_bar_owner_giving_away_presents_to_families_is_community():
    # Dec 14, render 851: WFAA's "Fort Worth bar owner gives away hundreds of presents to families" tied "bar" with
    # "families" and was filed as food & drink: presents handed out to families are the community's, whoever hands them out
    desc = "Fort Worth bar owner gives away hundreds of presents to families who have fallen on hard times this season."
    assert infer_category(_story("Fort Worth bar owner gives away hundreds of presents to families", desc)) == "community"
    assert infer_category(_story("Arlington restaurant owner hands out 500 coats to kids in need")) == "community"
    assert infer_category(_story("Taco shop gave away free turkeys to families before Thanksgiving")) == "community"
    assert infer_category(_story("Fort Worth brewery hosts bike giveaway for kids")) == "community"
    # a bar's or a restaurant's own news stays food, and a team that gives away a lead stays sports
    assert infer_category(_story("New barbecue restaurant opens on Magnolia")) == "food"
    assert infer_category(_story("Fort Worth bar owner opens second location on Magnolia")) == "food"
    assert infer_category(_story("Cowboys give away late lead, fall to Eagles 24-21")) == "sports"


def test_render_856_another_citys_council_meeting_notice_that_names_no_business_is_dropped(tmp_path):
    # Dec 14, render 856: the City of Arlington's "Arlington City Council Meets Tuesday, December 15, 2026" (the hours and the
    # rooms, the city's "COUNCIL UPDATE" graphic) was drafted for 10:15: another city's council meeting, when and where only
    from datetime import datetime, timedelta, timezone
    from ftworthtv.config import Settings
    from ftworthtv.filters import other_city_council_notice
    from pathlib import Path
    arl = ("Stay informed with this twice-weekly e-newsletter sent right to your inbox. The Arlington City Council will hold its "
           "afternoon and evening meetings on Tuesday, December 15, 2026. The 3 p.m. afternoon work session will be held in the "
           "City Council Briefing Room on the 3rd Floor of Arlington City Hall, 101 W. Abram St. The 6:30 p.m. evening meeting "
           "will be held in the Council Chamber. Click here to view the Arlington City Council meeting schedules, agendas and…")
    title = "Arlington City Council Meets Tuesday, December 15, 2026"
    assert other_city_council_notice(title, arl, "City of Arlington")
    assert other_city_council_notice("City Council Meets Tuesday, December 15, 2026", arl, "City of Arlington")   # the city's own feed
    assert other_city_council_notice("Grapevine City Council to meet Tuesday", "The council meets at 6 p.m. at City Hall.", "")
    # Fort Worth's own notices stay, as render 526's and render 252's went out
    fw = "Fort Worth City Council will conduct a meeting at 6 p.m. Tuesday, Dec. 8, at City Hall, 100 Fort Worth Trail."
    assert not other_city_council_notice("City Council sets final 2026 meeting for Tuesday", fw, "City of Fort Worth")
    assert not other_city_council_notice("Fort Worth City Council meets Tuesday, Dec. 15", fw, "Fort Worth Report")
    assert not other_city_council_notice("Work session, special called meeting scheduled Dec. 1", fw, "City of Fort Worth")
    assert not other_city_council_notice("Tarrant County Commissioners Court meets Tuesday", "The court meets at 10 a.m.", "")   # ours
    assert other_city_council_notice("Dallas County Commissioners Court meets Tuesday", "The court meets at 9 a.m.", "")
    # a notice that names what the council will take up, and a headline that is the decision itself, are left to the review
    assert not other_city_council_notice(title, arl + " The council will consider a $50 million contract for the entertainment "
                                         "district.", "City of Arlington")
    assert not other_city_council_notice("Arlington City Council approves entertainment district plan", arl, "City of Arlington")
    assert not other_city_council_notice("City Council Meets Tuesday, December 15, 2026", arl, "NBC 5 Dallas-Fort Worth")   # whose?
    # in a run, the City of Arlington's notice is dropped and its next news item is not
    root = Path(__file__).resolve().parents[1]
    settings = Settings.load(root=root, env={"FTWTV_PUBLISHER": "dryrun", "FTWTV_OUT_DIR": str(tmp_path / "out"),
                                             "FTWTV_STATE_PATH": str(tmp_path / "state" / "posted.json")})
    settings.offline = True
    now = datetime(2026, 12, 14, 15, 45, tzinfo=timezone.utc)
    stories = [Story(id="arl-council", source="City of Arlington", source_kind="rss", official=True, title=title, summary=arl,
                     url="https://www.arlingtontx.gov/News-Articles/2026/December/Arlington-City-Council-Meets-Tuesday-December-15-2026",
                     published=now - timedelta(hours=2), category_hint="community"),
               Story(id="arl-leaves", source="City of Arlington", source_kind="rss", official=True,
                     title="Curbside Collection of Bagged Leaves Begins in December",
                     summary="Arlington residents can set out up to 10 bags of leaves on their regular collection day in December.",
                     url="https://www.arlingtontx.gov/News-Articles/2026/December/leaves", published=now - timedelta(hours=2),
                     category_hint="community")]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why.get("arl-council") == "another city's council meeting notice: when and where, nothing it will take up", why
    assert "arl-leaves" not in why or "council" not in why["arl-leaves"], why


def test_render_859_a_citys_heritage_feature_on_a_place_that_keeps_its_history_is_dropped(tmp_path):
    # Dec 14, render 859: the City of Arlington's "Handley Hill Cemetery Preserves Generations of Arlington History" (its press
    # room's feature, one sentence of summary) was drafted as community news for 11:55 with the city's photo of a flag at an old
    # grave: a heritage piece, not news
    from datetime import datetime, timedelta, timezone
    from ftworthtv.config import Settings
    from ftworthtv.filters import city_heritage_feature
    from pathlib import Path
    title = "Handley Hill Cemetery Preserves Generations of Arlington History"
    summary = ("Today, the cemetery contains nearly 260 gravesites, a small pavilion and a wrought-iron fence surrounding the "
               "grounds.")
    assert city_heritage_feature(title, summary, True)
    assert city_heritage_feature("Fort Worth Library Archive Keeps 150 Years of City History", "", True)
    assert city_heritage_feature("Historic Fielder House Tells the Story of Arlington's Past", "", True)
    assert city_heritage_feature("Rosedale Park Pavilion Keeping Neighborhood Memories Alive", "", True)
    # an outlet's feature is left to the other rules
    assert not city_heritage_feature(title, summary, False)
    # something happening keeps its news, in the title or in the lead
    for news in ("Handley Hill Cemetery restoration preserves generations of Arlington history",
                 "City will dedicate marker that preserves decades of Arlington history",
                 "Vandals damage cemetery that preserves generations of Arlington history",
                 "New exhibit tells the history of the Fort Worth Stockyards",
                 "Council approves plan that keeps Arlington's history at the old courthouse"):
        assert not city_heritage_feature(news, "", True), news
    assert not city_heritage_feature(title, "The city will dedicate a historical marker at the cemetery on Saturday.", True)
    # and headlines that only share a word stay
    for other in ("Police say the man holds a record of prior arrests", "Mayor tells residents to prepare for the freeze",
                  "Arlington keeps its triple-A bond rating", "City Council Meets Tuesday, December 15, 2026"):
        assert not city_heritage_feature(other, "", True), other
    # in a run, the City of Arlington's heritage feature is dropped and its next news item is not
    root = Path(__file__).resolve().parents[1]
    settings = Settings.load(root=root, env={"FTWTV_PUBLISHER": "dryrun", "FTWTV_OUT_DIR": str(tmp_path / "out"),
                                             "FTWTV_STATE_PATH": str(tmp_path / "state" / "posted.json")})
    settings.offline = True
    now = datetime(2026, 12, 14, 17, 12, tzinfo=timezone.utc)
    stories = [Story(id="arl-handley", source="City of Arlington", source_kind="rss", official=True, title=title, summary=summary,
                     url="https://www.arlingtontx.gov/News-Articles/2026/December/Handley-Hill-Cemetery-Preserves-Generations-of-"
                         "Arlington-History", published=now - timedelta(hours=1), category_hint="community"),
               Story(id="arl-leaves", source="City of Arlington", source_kind="rss", official=True,
                     title="Curbside Collection of Bagged Leaves Begins in December",
                     summary="Arlington residents can set out up to 10 bags of leaves on their regular collection day in December.",
                     url="https://www.arlingtontx.gov/News-Articles/2026/December/leaves", published=now - timedelta(hours=1),
                     category_hint="community")]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why.get("arl-handley") == "a city's heritage feature on a place that keeps its history: not news", why
    assert "arl-leaves" not in why or "heritage" not in why["arl-leaves"], why


def test_render_860_a_headline_that_leads_with_the_least_you_can_pay_is_a_deal_post(tmp_path):
    # Dec 14, render 860: IGN's "How to Get a Switch 2 Console + Nintendo Switch Sports Resort Bundle for as Little as $400" passed
    # the shopping check and reached the writer, held only for want of a picture; IGN's earlier deal posts were caught only
    # because they named Black Friday
    from datetime import datetime, timedelta, timezone
    from ftworthtv.config import Settings
    from ftworthtv.filters import shopping_guide
    from pathlib import Path
    title = "How to Get a Switch 2 Console + Nintendo Switch Sports Resort Bundle for as Little as $400"
    assert shopping_guide(title)
    assert shopping_guide("You can lock in Hulu and Disney Plus for as low as $5 per month for a year")
    assert shopping_guide("Grab Star Wars: Zero Company for As Little as £32 in Amazon’s Sale — Record-Low Price")
    # a price for a home or a rent is a market story; a share of a price, a margin or a time is no deal
    for other in ("Fort Worth homes are selling for as little as $180,000 in these ZIP codes",
                  "Apartments in Arlington rent for as low as $900 a month as new units open",
                  "Gas prices fell as little as 2 cents in Fort Worth this week",
                  "Rangers win for as little as they hit: a 1-0 game", "The Cowboys lost by as little as a field goal",
                  "What do 9-month-low gas prices mean for Texas?"):
        assert not shopping_guide(other), other
    # in a run, the deal post is dropped as a shopping post before any gate weighs it
    root = Path(__file__).resolve().parents[1]
    settings = Settings.load(root=root, env={"FTWTV_PUBLISHER": "dryrun", "FTWTV_OUT_DIR": str(tmp_path / "out"),
                                             "FTWTV_STATE_PATH": str(tmp_path / "state" / "posted.json")})
    settings.offline = True
    now = datetime(2026, 12, 14, 17, 43, tzinfo=timezone.utc)
    stories = [Story(id="ign-switch-deal", source="IGN", source_kind="rss", title=title,
                     summary="Nintendo's Switch 2 bundle with Switch Sports Resort is down to $400 at several retailers.",
                     url="https://www.ign.com/articles/switch-2-console-nintendo-switch-sports-resort-bundle-on-sale-december-2026",
                     published=now - timedelta(hours=2))]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why.get("ign-switch-deal") == "shopping guide, not news", why


def test_render_861_an_outlets_own_giving_campaign_with_a_sponsor_is_its_promotion(tmp_path):
    # Dec 14, render 861: CBS News Texas's "11 Days of Giving: How LifeLine for Families makes a difference in Grand Prairie"
    # was drafted with the station's campaign pitch for a caption and a tree in India for a picture
    from datetime import datetime, timedelta, timezone
    from ftworthtv.config import Settings
    from ftworthtv.filters import own_campaign_promotion
    from pathlib import Path
    title = "11 Days of Giving: How LifeLine for Families makes a difference in Grand Prairie"
    summary = ("CBS News Texas has partnered with Tom Thumb Albertsons to provide a $1,000 donation to a non-profit that helps "
               "vulnerable families. CBS News Texas is joining forces with Tom Thumb Albertsons to spotlight 11 local non-profits "
               "making a major difference in communities across North Texas. LifeLine for Families is one of them.")
    assert own_campaign_promotion("CBS News Texas", summary)
    # the station's YouTube channel goes by a shorter name; another station's own drive is the same promotion
    assert own_campaign_promotion("CBS Texas", "CBS News Texas is joining forces with Tom Thumb Albertsons to spotlight 11 "
                                               "local non-profits making a difference in North Texas.")
    assert own_campaign_promotion("FOX 4 Dallas-Fort Worth", "FOX 4 has teamed up with the North Texas Food Bank for its "
                                                             "annual Share Your Holidays food drive.")
    # a newsroom partnership to report is news; a sponsor partnering with someone else, or a story that never names the
    # outlet as the partner, is not the outlet's campaign
    assert not own_campaign_promotion("WFAA", "WFAA partnered with the Texas Tribune to review state inspection records "
                                              "for every nursing home in Tarrant County.")
    assert not own_campaign_promotion("CBS News Texas", "Tom Thumb Albertsons has partnered with the Tarrant Area Food Bank to "
                                                        "provide holiday donations to families.")
    assert not own_campaign_promotion("Fort Worth Report", "The nonprofit has partnered with Fort Worth ISD to donate 5,000 "
                                                           "coats to students this winter.")
    assert not own_campaign_promotion("", summary)
    # in a run, the campaign story is dropped before any gate weighs it
    root = Path(__file__).resolve().parents[1]
    settings = Settings.load(root=root, env={"FTWTV_PUBLISHER": "dryrun", "FTWTV_OUT_DIR": str(tmp_path / "out"),
                                             "FTWTV_STATE_PATH": str(tmp_path / "state" / "posted.json")})
    settings.offline = True
    now = datetime(2026, 12, 14, 18, 15, tzinfo=timezone.utc)
    stories = [Story(id="cbs-lifeline", source="CBS News Texas", source_kind="rss", title=title, summary=summary,
                     url="https://www.cbsnews.com/texas/news/lifeline-for-families-11-days-of-giving-north-texas-12-14-2026/",
                     published=now - timedelta(minutes=30))]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why.get("cbs-lifeline") == "an outlet's own giving campaign with a sponsor: its promotion, not news", why


def test_check_in_1215_a_recap_re_dated_three_days_on_is_the_game_already_posted(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, posted_game
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    # Dec 14 at 9:50: WFAA's feed dated the wire recap of Thursday's game Monday morning, three days after CBS's version went out
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    posted = "Cooper Flagg, Daniel Gafford lead Dallas Mavericks to 129-95 win over Portland Trail Blazers"
    first = Story(id="cbs", source="CBS News Texas", source_kind="rss", title=posted,
                  summary="Cooper Flagg had 25 points, 10 assists and eight rebounds, and Daniel Gafford had 22 points, nine rebounds "
                          "and a season-high four blocks as the Dallas Mavericks beat the Portland Trail Blazers 129-95 on Monday night.",
                  url="https://www.cbsnews.com/texas/news/cooper-flagg-daniel-gafford-dallas-mavericks-win-portland-trail-blazers-game-score/",
                  published=now - timedelta(hours=74), category_hint="sports", extra={"scope": "dfw"})
    at = now - timedelta(hours=73)
    state.record(PostDraft(story=first, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), at, at.astimezone(settings.tz).date().isoformat())
    again = Story(id="wfaa", source="WFAA Sports", source_kind="rss",
                  title="Cooper Flagg, Daniel Gafford lead Mavericks to 129-95 rout of Trail Blazers",
                  summary="Cooper Flagg had 25 points, 10 assists and eight rebounds and Daniel Gafford had 22 points.",
                  url="https://www.wfaa.com/article/sports/nba/mavericks/cooper-flagg-daniel-gafford-lead-mavericks-to-129-95-rout-of-trail-blazers/616-08a72ed0-f96d-41eb-a725-0c14f48ee2d0",
                  published=now - timedelta(hours=1), category_hint="sports", extra={"scope": "dfw"})
    kept, dropped = filter_stories([again], settings, state, now)
    assert not kept and dropped[0][1] == "a game already posted: " + posted[:60], dropped
    tz = settings.tz
    # a lead that puts the game on the day before the post went out (Sunday; the post went out Monday afternoon) is that game
    assert posted_game(state, "Mavericks rout Trail Blazers 129-95",
                       "The Dallas Mavericks beat the Portland Trail Blazers 129-95 on Sunday night.", now, tz) == posted
    # another score, another opponent, or a lead that puts the game after the post went out is another game
    assert posted_game(state, "Mavericks beat Trail Blazers 110-102 behind Flagg's 30", "", now, tz) is None
    assert posted_game(state, "Flagg scores 30 as Mavericks beat Bucks 129-95", "", now, tz) is None
    assert posted_game(state, "Mavericks rout Trail Blazers 129-95 again",
                       "The Dallas Mavericks beat the Portland Trail Blazers 129-95 on Wednesday night.", now, tz) is None
    assert posted_game(state, "Mavericks host Trail Blazers on Friday", "", now, tz) is None
    # the same morning, the same feed: the AP recap of a Sunday game CBS's "Seahawks dominate Cowboys 36-10" told six days before
    sunday = Story(id="cbs-sea", source="CBS News Texas", source_kind="rss", title="Seahawks dominate Cowboys 36-10", summary="",
                   url="https://www.cbsnews.com/texas/news/seahawks-dominate-cowboys-36-10-12-07-26/",
                   published=now - timedelta(days=6, hours=3), category_hint="sports", extra={"scope": "dfw"})
    at = now - timedelta(days=6, hours=2)
    state.record(PostDraft(story=sunday, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="2"), at, at.astimezone(settings.tz).date().isoformat())
    assert posted_game(state, "Zach Charbonnet leads dominant Seahawks running game in 36-10 rout of Cowboys",
                       "Zach Charbonnet rushed for 111 yards and two touchdowns.", now, tz) == "Seahawks dominate Cowboys 36-10"
    # "to 129-95 rout" is the final score, not the Mavericks' record ("improve to 5-2")
    from ftworthtv.filters import _final_scores
    assert _final_scores(again.title) == {(129, 95)} and _final_scores("Mavericks improve to 15-10 with win over Suns") == set()
    # ten days on, a score is no longer a repeat
    assert posted_game(state, again.title, again.summary, now + timedelta(days=8), tz) is None
    assert posted_game(state, "Zach Charbonnet leads dominant Seahawks running game in 36-10 rout of Cowboys", "",
                       now + timedelta(days=5), tz) is None


def test_render_886_a_player_out_for_a_game_already_played_is_no_news(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import player_status_note, status_game_played
    # Dec 15, 7:14 am: WFAA's feed filed the wire's note before Monday night's game eight minutes after that game's recap
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    note = Story(id="wfaa-kyrie", source="WFAA Sports", source_kind="rss",
                 title="Kyrie Irving out for Mavericks in first game since fracturing thumb on non-shooting hand",
                 summary="Kyrie Irving is out for the Dallas Mavericks in their first game since he fractured the thumb on his "
                         "non-shooting hand. Coach Dusty May ruled Irving out before...",
                 url="https://www.wfaa.com/article/sports/nba/mavericks/kyrie-irving-out-for-mavericks-in-first-game-since-fracturing-thumb-on-non-shooting-hand/616-e5e2a62b-9f9a-4d85-9dc5-f19017402599",
                 published=now - timedelta(minutes=30), category_hint="sports", extra={"scope": "dfw"})
    recap = Story(id="wfaa-bucks", source="WFAA Sports", source_kind="rss",
                  title="Cooper Flagg has 35 points, 11 assists and 7 rebounds as the Mavericks beat the Bucks 119-104",
                  summary="Cooper Flagg had 35 points, 11 assists and seven rebounds, and the Dallas Mavericks beat the Milwaukee "
                          "Bucks 119-104 on Monday night.",
                  url="https://www.wfaa.com/article/sports/nba/mavericks/cooper-flagg-mavericks-beat-bucks/616-0",
                  published=note.published - timedelta(minutes=8), category_hint="sports", extra={"scope": "dfw"})
    kept, dropped = filter_stories([note, recap], settings, state, now)
    reasons = {s.id: r for s, r in dropped}
    assert note not in kept and reasons["wfaa-kyrie"] == "a player's status for a game already played: " + recap.title[:60], reasons
    assert status_game_played(note, [note, recap]) == recap.title
    # a recap filed nine hours before the note is an earlier game, as far as the dates tell; one filed hours after is the game
    cbs = Story(id="cbs", source="CBS News Texas", source_kind="rss", title="Cooper Flagg leads Mavericks past Bucks 119-104",
                summary="", url="https://www.cbsnews.com/texas/news/cooper-flagg-leads-mavericks-past-bucks-119-104-dec-14-26/",
                published=note.published - timedelta(hours=9, minutes=30), category_hint="sports")
    assert status_game_played(note, [note, cbs]) is None
    assert status_game_played(note, [note, cbs.__class__(**{**cbs.__dict__, "published": note.published + timedelta(hours=3)})]) == cbs.title
    # the next evening's note for the next game stands while only the night before's results are in hand
    tonight = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title="Kyrie Irving ruled out again for Mavericks against Lakers",
                    summary="", url="https://www.nbcdfw.com/news/sports/nba/kyrie-irving-ruled-out-lakers/1/",
                    published=recap.published + timedelta(hours=10), category_hint="sports")
    assert status_game_played(tonight, [tonight, recap, cbs]) is None
    # another team's score, a story with no score, and a note that names no team prove nothing
    stars = Story(id="stars", source="WFAA Sports", source_kind="rss",
                  title="Esa Lindell and Tyler Myers get 1st goals as Stars score season high in 8-4 win over Blues", summary="",
                  url="https://www.wfaa.com/article/sports/nhl/stars/1/", published=note.published, category_hint="sports")
    fight = Story(id="fight", source="WFAA Sports", source_kind="rss",
                  title="Bucks' Rollins and Mavericks' Washington ejected after late-game altercation", summary="",
                  url="https://www.wfaa.com/article/sports/nba/mavericks/2/", published=note.published, category_hint="sports")
    assert status_game_played(note, [note, stars, fight]) is None
    assert status_game_played(Story(id="x", source="AP", source_kind="rss", title="Kyrie Irving out in first game since thumb fracture",
                                    summary="", url="https://example.com/x", published=note.published), [recap]) is None
    # a player's status for one game, not injury news or a result
    assert player_status_note("Dereck Lively II questionable vs. Lakers with ankle sprain")
    assert player_status_note("Cowboys' CeeDee Lamb won't play Sunday against the Eagles")
    assert not player_status_note("Cowboys' Micah Parsons out for the season with torn ACL")
    assert not player_status_note("Mavericks' Irving has thumb fracture, but considered day-to-day")
    assert not player_status_note("Irving sits out as Mavericks beat Bucks 119-104 behind Flagg's 35")
    assert not player_status_note("Mavs star Kyrie Irving plans to play through fractured thumb on his non-shooting hand, coach says")
    # a name, then "out": the two posts the rule's first draft read as notes are not notes
    assert player_status_note("Dereck Lively II (ankle) out vs. Lakers on Tuesday")
    assert player_status_note("Mavericks rule Kyrie Irving out against the Bucks")
    assert not player_status_note("Sarkisian hopes to send Texas seniors out in style against Arkansas")
    assert not player_status_note("Keller-based music store speaks out against tariffs")
    assert not player_status_note("Music Store Speaks Out Against Tariffs on Friday")
    assert not player_status_note("Fans fume over questionable call in Cowboys' Sunday game")


def test_render_1501_an_odds_piece_is_no_result_for_a_status_note(now):
    from datetime import timedelta
    from ftworthtv.filters import _final_scores, status_game_played
    # Dec 31, render 1501: CBS Sports' injury note for that night's game was read as a note on a game already played, the
    # "result" being the same site's picks piece, whose "32-14 run" is the tipster's record. A Cowboys note would go the same way
    assert _final_scores("'Thursday Night Football' odds, prediction, time: Ravens vs. Bengals picks from expert on 32-14 run") == set()
    assert _final_scores("Cowboys vs. Eagles picks from model on a 38-20 roll") == set()
    assert _final_scores("Mavericks use 21-0 run to rout Blazers 129-95") == {(129, 95)}
    note = Story(id="note", source="CBS Sports", source_kind="rss", title="CeeDee Lamb ruled out vs. Eagles", summary="",
                 url="https://www.cbssports.com/nfl/news/ceedee-lamb-ruled-out-vs-eagles/", published=now - timedelta(minutes=20),
                 category_hint="sports")
    odds = Story(id="odds", source="CBS Sports", source_kind="rss", summary="",
                 title="Cowboys vs. Eagles odds, prediction, time: NFL picks from expert on 32-14 run",
                 url="https://www.cbssports.com/nfl/news/cowboys-vs-eagles-odds-prediction-time-nfl-picks-from-expert-on-32-14-run/",
                 published=now - timedelta(minutes=40), category_hint="sports")
    # a projected score in a picks headline is no final either
    proj = Story(id="proj", source="CBS Sports", source_kind="rss", summary="",
                 title="Cowboys vs. Eagles prediction, odds: SportsLine model projects 27-24 finish",
                 url="https://www.cbssports.com/nfl/news/cowboys-vs-eagles-prediction-odds-sportsline-model/",
                 published=now - timedelta(minutes=30), category_hint="sports")
    assert status_game_played(note, [note, odds]) is None
    assert status_game_played(note, [note, proj]) is None
    # the game's real result still marks the note as one for a game already played
    recap = Story(id="recap", source="WFAA Sports", source_kind="rss", title="Eagles beat Cowboys 27-24", summary="",
                  url="https://www.wfaa.com/article/sports/nfl/cowboys/eagles-beat-cowboys/1/", published=now - timedelta(minutes=10),
                  category_hint="sports")
    assert status_game_played(note, [note, odds, proj, recap]) == recap.title


def test_render_886_a_visit_to_another_texas_city_is_that_citys_calendar(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import event_held_elsewhere
    title = "800-year-old St. Francis relic makes only Texas stop at Mission San José"
    lead = "The relic’s first journey outside Italy brings it to San Antonio Dec. 16–20. Admission is free, and people of all faiths are welcome."
    assert event_held_elsewhere(title, lead)
    assert event_held_elsewhere("Holiday train exhibit comes to Houston for the season")
    # a visit to our side, or our people going elsewhere, stays ours
    assert not event_held_elsewhere("Relic makes only Texas stop in Fort Worth", "It comes to Fort Worth Dec. 16–20.")
    assert not event_held_elsewhere("Fort Worth nonprofit brings coats to Dallas kids")
    assert not event_held_elsewhere("North Texas teen heads to Austin for state spelling bee")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    relic = Story(id="kens-relic", source="KENS 5 San Antonio", source_kind="rss", title=title, summary=lead,
                  url="https://www.kens5.com/article/news/local/800-year-old-st-francis-relic-makes-only-texas-stop-mission-san-jose-assisi-catholic-pilgrimage-veneration-franciscan-free-december/273-14e564a6-2993-4ea6-bde8-8393f567670f",
                  published=now - timedelta(minutes=20), extra={"scope": "texas", "feed_tags": ["local", "news", "home"]})
    kept, dropped = filter_stories([relic], settings, state, now)
    assert not kept and dict((s.id, r) for s, r in dropped)["kens-relic"] in (
        "another city's event, not Fort Worth or regional news", "another city's show"), dropped


def test_render_887_another_north_texas_city_is_the_city_its_lead_names(settings, now):
    """Dec 15, render 887: WFAA's "As Texas defies federal hemp-THC ban, another North Texas city is working to regulate the
    shops that sell the products" (lead: a McKinney City Council member on the shops; link filed under /local/collin-county/)
    was drafted as DFW politics: "North Texas" in the headline spared it, and the city it leaves unnamed is McKinney, whose
    council is McKinney's news."""
    from datetime import timedelta
    from ftworthtv.filters import unnamed_citys_government
    title = ("As Texas defies federal hemp-THC ban, another North Texas city is working to regulate the shops that sell the "
             "products")
    lead = 'One McKinney City Council member told WFAA he thinks shops that sell THC "detract from our quality of life."'
    url = ("https://www.wfaa.com/article/news/local/collin-county/as-texas-defies-federal-hemp-thc-ban-another-north-texas-city-"
           "working-regulate-shops/287-1d5c5313-ae9d-4360-952a-9ad94b47ade1")
    assert unnamed_citys_government(title, lead, url)
    assert unnamed_citys_government(title, "", url)                    # the county the link is filed under says whose it is
    assert unnamed_citys_government("Another North Texas city votes to ban smoke shops near schools",
                                    "Plano City Council voted 6-2 Monday night to keep the shops 1,000 feet from campuses.")
    # a lead on our side keeps it ours; a headline that names its city is the other checks' business; no action, no government
    assert not unnamed_citys_government(title, "Fort Worth City Council member Elizabeth Beck said the shops need limits.", url)
    assert not unnamed_citys_government("Another North Texas city is working to regulate THC shops",
                                        "Arlington's council will take up the rules Tuesday.")
    assert not unnamed_citys_government("McKinney is working to regulate THC shops", lead, url)
    assert not unnamed_citys_government("North Texas family loses everything in a fire weeks after moving to a new town",
                                        "Dallas Fire-Rescue said no one was hurt.")
    assert not unnamed_citys_government("Another North Texas city is working to regulate THC shops", "The shops say sales are down.")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    hemp = Story(id="wfaa-hemp", source="WFAA", source_kind="rss", title=title, summary=lead, url=url,
                 published=now - timedelta(minutes=20), extra={"scope": "dfw", "feed_tags": ["collin-county", "local", "news"]})
    kept, dropped = filter_stories([hemp], settings, state, now)
    assert not kept and dict((s.id, r) for s, r in dropped)["wfaa-hemp"] == "another city's government", dropped


def test_render_888_a_countys_property_taxes_are_politics_and_take_the_courthouse():
    """Dec 15, render 888: CBS News Texas's "Tarrant County property taxes: what homeowners can expect in 2027" was filed as
    community for its teaser's "school districts" and drew the downtown skyline as the community beat. What a county taxes
    and how its appraisal district values homes is government: politics, and a county's government takes its courthouse."""
    from ftworthtv.images.subject import _plan_subject
    title = "Tarrant County property taxes: what homeowners can expect in 2027"
    teaser = ("School districts and cities are warning about budget gaps, and homeowners want to know if their property taxes "
              "will be going up.")
    cat = infer_category(_story(title, teaser))
    assert cat == "politics"
    plan = _plan_subject(title, teaser, cat)
    assert plan.mode == "institution" and plan.fallback_topics == ["courthouse"], plan
    assert infer_category(_story("Early voting begins in Tarrant Appraisal District board runoff")) == "politics"
    assert infer_category(_story("Fort Worth ISD students collect coats for families in need")) == "community"


def test_render_916_a_charitys_holiday_drive_is_community_not_a_political_campaign():
    """Dec 15, render 916: CBS News Texas's "Salvation Army's Red Kettle Campaign faces volunteer shortage in North Texas" and
    CBS Texas's "Salvation Army of North Texas struggles to recruit holiday bell ringers" were filed as politics for the kettle
    "Campaign" (a tie with "volunteer" in the first, the only word in the second) and held back by the politics cap."""
    kettle = _story("Salvation Army's Red Kettle Campaign faces volunteer shortage in North Texas",
                    "Fundraising is down about 30% from a year ago.")
    bells = _story("Salvation Army of North Texas struggles to recruit holiday bell ringers",
                   "The Salvation Army of North Texas is facing challenges recruiting volunteers with just over a week remaining in "
                   "its Red Kettle Campaign.")
    assert infer_category(kettle) == "community"
    assert infer_category(bells) == "community"
    # an election campaign is still politics
    assert infer_category(_story("Tarrant County judge candidate launches campaign",
                                 "The former commissioner announced her campaign for county judge on Monday.")) == "politics"


def test_render_926_a_stations_holiday_shopping_segment_is_a_shopping_guide(settings, now):
    """Dec 16, render 926: CBS Texas's YouTube "How to find gifts that give back in North Texas" (the Communities Foundation
    of Texas and Dallas Pets Alive on "how you can do some good with your holiday shopping!") was drafted as a link post; NBC
    DFW's "Holiday gifts that give back to North Texas nonprofits" and "Shop local in North Texas for one-of-a-kind gifts"
    had been held back only by the day's video cap. A station's holiday-shopping segment is a shopping guide."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, shopping_guide
    from ftworthtv.models import Story
    from ftworthtv.state import State
    for t in ("How to find gifts that give back in North Texas", "Holiday gifts that give back to North Texas nonprofits | NBC DFW",
              "Shop local in North Texas for one-of-a-kind gifts", "4 Tech Gift Ideas from Insta360, Segway, Bose, and Oura Ring",
              "Gifts for her 2026: Thoughtful finds she'll actually love",
              "Last-minute gifts you can still get in Fort Worth", "How to choose the perfect gift for a Cowboys fan",
              "Shop small in Fort Worth for gifts this season"):
        assert shopping_guide(t), t
    # a drive collects presents for people in need, and one person's gift is a story
    for t in ("Fort Worth toy drive collects 4,000 gifts for Tarrant County kids",
              "Central Texas holiday gift drives work to ensure teens aren't overlooked",
              "Fort Worth ISD holds last-minute gift drive for families displaced by fire",
              "A gift that gives back: Fort Worth man donates kidney to a stranger",
              "Fort Worth officers 'Shop with a Cop' with 100 kids", "Fort Worth nonprofit delivers holiday gifts to 500 families",
              "Shop local: Fort Worth's small businesses brace for a slow Small Business Saturday",
              "Salvation Army Angel Tree still needs gifts for 1,200 Tarrant County children"):
        assert not shopping_guide(t), t
    video = Story(id="yt926", source="CBS Texas", source_kind="video", title="How to find gifts that give back in North Texas",
                  summary=("The Communities Foundation of Texas and Dallas Pets Alive share how you can do some good with your "
                           "holiday shopping!"),
                  url="https://www.youtube.com/watch?v=jNjJ7YiKFCA", published=now - timedelta(minutes=10),
                  extra={"video_id": "jNjJ7YiKFCA", "channel": "CBS Texas", "handle": "@CBSTexas", "scope": "dfw"})
    kept, dropped = filter_stories([video], settings, State(settings.state_path), now)
    assert not kept and dropped and dropped[0][1] == "shopping guide, not news", dropped


def test_render_1126_an_emergency_another_state_had_is_not_breaking_news_here():
    """Dec 21, render 1126: CBS Texas's "North Texas Muslim leaders call for action over threats, vandalism, anti-Muslim
    rhetoric" (the North Texas Islamic Council's news conference on threats to mosques in Fort Worth and West Dallas) was filed
    as breaking news for its lead's "after an active shooter targeted a mosque in Milwaukee, Wisconsin", a fact from another
    state, and drafted for 8:26 pm as a breaking-news text card."""
    from datetime import datetime, timezone
    from ftworthtv.filters import breaking_elsewhere, infer_category
    from ftworthtv.models import Story
    summary = ("Protection and security are affecting prayer and fellowship for the approximately 139,000 followers of the Islamic "
               "faith throughout the DFW region, officials said Monday. \"We have received five credible threats across North "
               "Texas,\" said Mujeeb Kazi with the North Texas Islamic Council. The North Texas Islamic Council spoke on Monday "
               "about a wave of anti-Muslim acts, from the fire that burned mosques in South Texas to reports of vandalism in Plano "
               "after an active shooter targeted a mosque in Milwaukee, Wisconsin . Mosques in Fort Worth and West Dallas were "
               "threatened, Kazi said. \"We consider this to be an organized effort to create fear among Muslims,\" Kazi said.")

    def story(title: str, text: str) -> Story:
        return Story(id="3f09a3f3d19bed1f", source="CBS News Texas", source_kind="rss", title=title, summary=text,
                     url="https://www.cbsnews.com/texas/news/north-texas-muslim-leaders-call-for-action-threats-vandalism-anti-"
                         "muslim-rhetoric-12-21-26/",
                     published=datetime(2026, 12, 22, 0, 48, 49, tzinfo=timezone.utc),
                     extra={"feed_title": "Home - CBS Texas", "national": False, "scope": "dfw",
                            "feed_tags": ["Local News", "Syndicated Local"]})
    title = "North Texas Muslim leaders call for action over threats, vandalism, anti-Muslim rhetoric"
    cbs = story(title, summary)
    assert breaking_elsewhere(cbs)
    assert infer_category(cbs) == "other"
    # an emergency the lead sets here is still breaking news, and so is one the headline names
    here = story(title, summary.replace("Plano after an active shooter targeted a mosque in Milwaukee, Wisconsin .",
                                        "Plano. An active shooter was reported at a mosque in Fort Worth on Monday."))
    assert not breaking_elsewhere(here) and infer_category(here) == "breaking"
    both = story(title, summary + " A Fort Worth mosque was placed on lockdown Monday afternoon.")
    assert not breaking_elsewhere(both)
    named = story("Active shooter targets mosque in Milwaukee, Wisconsin", summary)
    assert not breaking_elsewhere(named)
    # a city's name alone is no state: Kansas City is no Kansas
    kc = story(title, summary.replace("Milwaukee, Wisconsin .", "Kansas City on Friday."))
    assert not breaking_elsewhere(kc)


def _render_1128_story(sid, source, title, summary, url, scope, feed_tags, feed_title, published):
    from datetime import datetime, timezone
    return Story(id=sid, source=source, source_kind="rss", title=title, summary=summary, url=url,
                 published=datetime.fromisoformat(published).astimezone(timezone.utc),
                 extra={"feed_title": feed_title, "national": False, "feed_tags": feed_tags, "scope": scope})


def test_render_1128_a_charitys_free_toy_store_is_community_not_business():
    """Dec 21, render 1128: FOX 4's "Mission Arlington runs free toy store for families ahead of Christmas" was filed as business
    for "store": a charity's free store gives the toys away, like a toy drive. A store that sells toys stays business."""
    st = Story(id="3179efbb89fcc270", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
               title="Mission Arlington runs free toy store for families ahead of Christmas",
               summary="A North Texas charity is offering free toys to families in Arlington and Grand Prairie with just a few days "
                       "left before Christmas. Mission Arlington has been operating its free Christmas Store since December 12.",
               url="https://www.fox4news.com/news/mission-arlington-opens-free-toy-store-families-ahead-christmas")
    assert infer_category(st) == "community"
    shop = Story(id="x1", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                 title="New toy store opens at Hulen Mall with holiday sales",
                 summary="The retailer's new Fort Worth store opened Saturday with discounts on board games and dolls.",
                 url="https://example.com/a")
    assert infer_category(shop) == "business"


def test_render_1128_a_headline_about_speculation_is_not_news(settings):
    """Dec 21, render 1128: NBC 5's "Jerry's next move will be subject of rife speculation; Cowboys miss playoffs again" (whether
    Jones fires his coach; "any talk of the next move is nothing more than speculation") was drafted as sports news. A headline
    that announces speculation or rumors is about the guessing; one that reports a denial or a decision is news."""
    from datetime import datetime, timezone
    from ftworthtv.filters import speculation_headline
    for title in ("Jerry's next move will be subject of rife speculation; Cowboys miss playoffs again",
                  "Speculation swirls around Schottenheimer's future after Cowboys' loss",
                  "Rumors fly as Rangers weigh trade for All-Star closer",
                  "Cowboys coach the subject of rampant speculation after third straight loss"):
        assert speculation_headline(title), title
    for title in ("Jerry Jones shuts down speculation, says Schottenheimer will return in 2027",
                  "Cowboys eliminated from playoff race with 30-23 loss to Rams",
                  "Police dismiss rumors of a second shooter at Hulen Mall"):
        assert not speculation_headline(title), title
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    st = _render_1128_story(
        "0fa503d144d4e505", "NBC 5 DFW", "Jerry's next move will be subject of rife speculation; Cowboys miss playoffs again",
        "Cowboys head coach Brian Schottenheimer has yet to win an NFC game outside of the East Division. Since Jones has said "
        "Brian Schottenheimer will finish his second year as coach of the Cowboys, any talk of the next move is nothing more than "
        "speculation.",
        "https://www.nbcdfw.com/news/sports/blue-star/jerry-jones-next-move-will-be-the-subject-of-rampant-speculation-as-cowboys-"
        "miss-playoffs-again/4120507/", "local", ["post"], "NBC 5 Dallas-Fort Worth", "2026-12-21T17:51:31+00:00")
    kept, dropped = filter_stories([st], settings, State(settings.state_path), datetime(2026, 12, 22, 2, 12, tzinfo=timezone.utc))
    assert not kept and dropped[0][1].startswith("speculation, not news"), dropped


def test_render_1128_another_dfw_citys_restaurant_closing_is_that_citys_news(settings):
    """Dec 21, render 1128: WFAA's "Korean restaurant frequented by UNT students closes" (The Taste, in Denton) was drafted as DFW
    food news with UNT's Crumley Hall: one restaurant's opening or closing in another DFW city is that city's news, and its
    customers' campus is not the restaurant. Ours stay, and so does a restaurant from elsewhere opening here."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_citys_restaurant
    from ftworthtv.images.library import topics_for
    title = "Korean restaurant frequented by UNT students closes"
    summary = ("The restaurant posted about the news on their social media page, saying that the popular eatery is permanently "
               "closed. DALLAS — A restaurant frequented by University of North Texas students has permanently closed, with a new "
               "concept set to open in the space. The Taste in Denton announced its closure on the restaurant's Facebook page, "
               "saying that after 10 years of running the business it would be taking a step back. The post went on to thank "
               "Denton neighbors and \"all the UNT students\" who had made the restaurant a part of their lives.")
    assert another_citys_restaurant(title, summary)
    assert another_citys_restaurant("Beloved Plano bakery closes after 30 years", "")
    assert not another_citys_restaurant("Beloved Fort Worth bakery closes after 30 years", "")
    assert not another_citys_restaurant("Korean restaurant frequented by TCU students closes",
                                        summary.replace("Denton", "Fort Worth").replace("University of North Texas", "TCU"))
    assert not another_citys_restaurant("Popular Dallas taqueria opens second location",
                                        "The taqueria's new location in Fort Worth's Near Southside opens Friday.")
    assert not another_citys_restaurant("Denton approves new budget", "The Denton City Council approved the budget Tuesday.")

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    st = _render_1128_story(
        "b6d8c233089fbf93", "WFAA", title, summary,
        "https://www.wfaa.com/article/news/local/denton-county/korean-restaurant-frequented-unt-students-closes/287-dd252909-1548-"
        "4172-bf6d-a7a2221b3971", "dfw", ["denton-county", "news", "local"], "WFAA RSS Feed: local", "2026-12-22T02:09:55+00:00")
    kept, dropped = filter_stories([st], settings, State(settings.state_path), datetime(2026, 12, 22, 2, 12, tzinfo=timezone.utc))
    assert not kept and dropped[0][1] == "another city's restaurant news", dropped

    # the picture: the customers' campus is not the restaurant; a campus's own dining hall is on the campus
    assert "unt" not in topics_for(f"{title} {summary}", "food", "dfw", title=title)
    assert "tcu" not in topics_for("Burger joint popular with TCU fans closes", "food", "local", title="Burger joint popular with TCU fans closes")
    hall = "UNT opens new dining hall for students on Denton campus"
    assert "unt" in topics_for(hall, "food", "dfw", title=hall)


def test_render_1132_an_old_game_told_as_memories_is_a_history_feature(settings):
    """Dec 21, render 1132: KXAN's "The 2006 Rose Bowl through the eyes of current Longhorns" (today's players remembering a game
    from twenty years ago) was drafted as a Texas sports text card for 10:27 pm: the history rule reads dated days ("On July 30,
    1973"), and this headline names its game by its year. Told as memories, an old game is a history feature; a reunion, an
    honor, a question, a new finding or a program named by its year ("2018 bond projects") keeps the news."""
    from datetime import datetime, timezone
    from ftworthtv.filters import old_year_memories
    now = datetime(2026, 12, 22, 4, 14, tzinfo=timezone.utc)
    for title in ("The 2006 Rose Bowl through the eyes of current Longhorns",
                  "1994 strike: Rangers fans remember the season that never ended",
                  "The 2011 Rangers, as told by the players who were there",
                  "2005 Longhorns relive the drive that beat USC"):
        assert old_year_memories(title, now), title
    for title in ("2006 Rose Bowl champions reunite before Texas returns to Pasadena",      # a reunion
                  "2006 Rose Bowl team to be honored at halftime",                         # an honor
                  "The 2006 Rose Bowl: do today's Longhorns remember it?",                 # a question
                  "2018 bond projects finally done, city says, as residents remember the delays",
                  "The 2021 storm: Fort Worth residents remember the freeze",              # five years: not history yet
                  "Texas returns to the Rose Bowl for the first time since 2006"):
        assert not old_year_memories(title, now), title

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    st = Story(id="88088d4fd985497b", source="KXAN Austin", source_kind="rss",
               title="The 2006 Rose Bowl through the eyes of current Longhorns",
               summary="With another impressive campaign under head coach Steve Sarkisian, the Longhorns are back in the Rose Bowl.",
               url="https://www.kxan.com/sports-general/horns-report/the-2006-rose-bowl-through-the-eyes-of-current-longhorns/",
               published=datetime(2026, 12, 22, 4, 8, 24, tzinfo=timezone.utc),
               extra={"feed_title": "KXAN Austin", "national": False, "feed_tags": ["Horns Report", "Austin", "Local", "Local Sports"]})
    kept, dropped = filter_stories([st], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1].startswith("a history feature (a game from years ago told as memories)"), dropped


def test_render_1141_a_weeks_slate_of_games_is_a_listing_not_a_story():
    """Dec 22, render 1141: NBC 5's "Who is playing in NFL Week 16? Here's the full schedule" (the league's five days of games,
    "a Christmas Day tripleheader") was drafted as a sports text card: a week's slate is a listing, like the TV schedule."""
    from ftworthtv.filters import game_notes
    for title in ("Who is playing in NFL Week 16? Here's the full schedule", "NFL Week 16 schedule: Christmas tripleheader set",
                  "College football bowl season: here's the full TV schedule", "Who's playing in the NFL on Christmas Day?"):
        assert game_notes(title), title
    for title in ("Cowboys rally past Eagles in Week 16", "Rangers release 2027 schedule", "Who's playing at Dickies Arena this weekend",
                  "Here's the full schedule for Fort Worth's Christmas parade", "Fort Worth ISD changes its bell schedule"):
        assert not game_notes(title), title


def test_render_1142_a_page_filed_under_last_december_is_old_whatever_its_feed_says(settings, now):
    """Dec 22, render 1142: the City of Arlington's feed dated "Make a Long-Lasting Impact This Holiday Season by Recycling"
    noon Tuesday, Dec 22, 2026, but its address files it under News-Articles/2025/December, with last December's articles:
    the feed re-dated an old page, and the address keeps the month it was written."""
    from datetime import timedelta
    from ftworthtv.filters import old_address
    from ftworthtv.state import State
    dated = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)
    old = "https://www.arlingtontx.gov/News-Articles/2025/December/Make-a-Long-Lasting-Impact-This-Holiday-Season-by-Recycling"
    assert old_address(old, dated) == "December 2025"
    assert old_address("https://example.com/2024/05/old-page/", dated) == "May 2024"
    for url in ("https://www.arlingtontx.gov/News-Articles/2026/December/Tee-Up-for-Toys-Arlington-Golf",
                "https://www.arlingtontx.gov/News-Articles/2026/November/Holiday-Cooking-and-Potluck-Food-Safety-Tips",
                "https://fortworthreport.org/2026/12/21/could-bill-put-high-speed-rail-back-on-track/",
                "https://fortworthreport.org/2026/10/23/a-page-two-months-old/",
                "https://www.nbcdfw.com/news/local/arlington-crash/4120673/", ""):
        assert old_address(url, dated) == "", url
    assert old_address(old, None) == ""
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    def story(sid, url):
        return Story(id=sid, source="City of Arlington", source_kind="rss", title="Arlington opens a holiday recycling drop-off at the Landfill",
                     summary="Arlington residents can drop off holiday boxes and lights at the city's recycling center through January.",
                     url=url, published=now - timedelta(hours=1), category_hint="community", extra={"scope": "local"})
    kept, dropped = filter_stories([story("old", "https://www.arlingtontx.gov/News-Articles/2025/November/Holiday-Recycling-Drop-Off")],
                                   settings, state, now)
    assert not kept and dropped[0][1] == "an old page the feed re-dated: its address files it under November 2025"
    kept, dropped = filter_stories([story("new", "https://www.arlingtontx.gov/News-Articles/2026/November/Holiday-Recycling-Drop-Off")],
                                   settings, state, now)
    assert not any("address" in why for _, why in dropped)


def test_render_1146_a_headline_that_reads_a_hint_into_somebodys_words_is_not_news(settings):
    """Dec 22, render 1146: CBS Sports' "Jerry Jones drops telling hint about Brian Schottenheimer's future as Cowboys coach" was
    drafted as a sports text card whose caption said Jones' comments "raise questions" and "hint at Dallas' potential plans" and
    never said what he said; the piece argues with him ("Jones is, naturally, somewhat off base here"). A headline that says
    somebody dropped a hint, or calls one telling or cryptic, is the writer's reading; the words themselves stay news."""
    from ftworthtv.filters import hint_reading
    for title in ("Jerry Jones drops telling hint about Brian Schottenheimer's future as Cowboys coach",
                  "Jerry Jones drops another hint on Cowboys coaching search",
                  "Dirk Nowitzki dropped a major hint about his Mavericks role",
                  "Bruce Bochy's cryptic hint about the Rangers' rotation",
                  "Cowboys owner drops hints about offseason plans"):
        assert hint_reading(title), title
    for title in ("Jerry Jones hints at coaching change: 'We certainly didn't anticipate' it",
                  "Jerry Jones says Cowboys did not anticipate a change after Schottenheimer's second year",
                  "Temperatures drop as a hint of winter arrives in North Texas",
                  "First hint of winter weather could bring sleet to Fort Worth",
                  "Fort Worth police find new clues in 1999 cold case",
                  "Rangers drop opener, but Bochy hints at lineup changes"):
        assert not hint_reading(title), title
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    st = _render_1128_story(
        "aa726aa002ecf809", "CBS Sports", "Jerry Jones drops telling hint about Brian Schottenheimer's future as Cowboys coach",
        "Jerry Jones' latest comments raise questions about Brian Schottenheimer's Cowboys future and hint at Dallas' potential "
        "plans for its next head coach. Dallas Cowboys coach Brian Schottenheimer has been under fire all season.",
        "https://www.cbssports.com/nfl/news/dallas-cowboys-coach-jerry-jones-brian-schottenheimers/", "local", [],
        "CBS Sports Headlines", "2026-12-22T16:14:51+00:00")
    kept, dropped = filter_stories([st], settings, State(settings.state_path), datetime(2026, 12, 22, 16, 42, tzinfo=timezone.utc))
    assert not kept and dropped[0][1].startswith("a writer's reading of somebody's words"), dropped


def test_render_1398_a_sports_headline_that_hedges_somebodys_fate_as_sealed_is_speculation(settings):
    """Dec 28, render 1398: NBC 5's copy of the AP's "Brian Schottenheimer's fate with Cowboys sounds sealed, but Jerry Jones
    isn't being specific" was drafted as a sports text card whose caption carried the writer's reading ("his comments only add
    to the speculation", "the also-ran Dallas Cowboys"): nobody had decided anything, and the headline says the owner said
    nothing specific. A sports headline that hedges somebody's fate or future as sealed or decided ("sounds", "seems",
    "appears", "looks") is the writer's reading of the signs, as a dropped hint is (render 1146). A firing, a decision still to
    come, an owner's own words (", Jones says") and a building's fate after a council vote, which is no sports story, stay."""
    from datetime import datetime, timezone
    from ftworthtv.filters import fate_reading
    nbc_title = "Brian Schottenheimer's fate with Cowboys sounds sealed, but Jerry Jones isn't being specific"
    for title in (nbc_title,
                  "Jason Kidd's future with the Mavericks seems sealed after another loss",
                  "Bruce Bochy's fate appears all but sealed as the Rangers miss the playoffs",
                  "Schottenheimer's future in Dallas looks to be decided",
                  "Fort Worth theater's fate appears sealed after council vote"):
        assert fate_reading(title), title
    for title in ("Cowboys fire Brian Schottenheimer; his fate was sealed by a 7-10 season",
                  "Jerry Jones says Schottenheimer's future will be decided after the season",
                  "Schottenheimer's fate seems sealed, Jerry Jones says",
                  "Cowboys' future looks bright after rookie's breakout game",
                  "Rangers' fate in the division race is sealed with loss to Astros",
                  "Person found dead inside Fate home after hours-long welfare check"):
        assert not fate_reading(title), title
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime(2026, 12, 28, 21, 43, tzinfo=timezone.utc)
    st = _render_1128_story(
        "107076c8644a154b", "NBC 5 DFW", nbc_title,
        "Jerry Jones won't get specific about Brian Schottenheimer after another Cowboys loss, but his comments only add to the "
        "speculation. Before the also-ran Dallas Cowboys played in primetime yet again, pregame commentary was rooted in the "
        "assumption that Brian Schottenheimer won't return as coach.",
        "https://www.nbcdfw.com/news/sports/blue-star/brian-schottenheimers-cowboys-jerry-jones/4122429/", "local", [],
        "NBC 5 Dallas-Fort Worth", "2026-12-28T20:53:00+00:00")
    assert infer_category(st) == "sports"
    kept, dropped = filter_stories([st], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1].startswith("speculation, not news: the headline hedges somebody's fate"), dropped
    # a building's fate after a council vote is no sports story: the fate rule leaves it to the other rules
    theater = _render_1128_story(
        "x1398", "Fort Worth Report", "Fort Worth theater's fate appears sealed after council vote",
        "Fort Worth City Council members voted Tuesday to approve the demolition of the shuttered theater on Main Street.",
        "https://fortworthreport.org/2026/12/28/fort-worth-theater-fate-council-vote/", "local", [],
        "Fort Worth Report", "2026-12-28T20:00:00+00:00")
    assert infer_category(theater) != "sports"
    kept, dropped = filter_stories([theater], settings, State(settings.state_path), now)
    assert not any(why.startswith("speculation, not news: the headline hedges") for _, why in dropped), dropped


def test_render_1170_smuggling_people_or_drugs_is_crime_not_a_community_feature():
    """Dec 22, render 1170: FOX 4's "Dallas man charged in human smuggling ring that transported migrants in car trunks" was
    filed as other ("charged in" counted only before a named crime, and smuggling was no crime word) and dropped as "another
    city's community feature": smuggling people, drugs or guns is crime, as trafficking is, so the story is DFW crime news and
    meets the day's DFW share and crime rules like any other. A film or a place called "Smugglers" stays what it is."""
    assert infer_category(_story("Dallas man charged in human smuggling ring that transported migrants in car trunks")) == "crime"
    assert infer_category(_story("Two charged in drug smuggling operation at DFW Airport")) == "crime"
    assert infer_category(_story("Man accused of smuggling fentanyl through Fort Worth")) == "crime"
    assert infer_category(_story("Border Patrol: man caught smuggling 12 migrants in tractor-trailer near Laredo")) == "crime"
    assert infer_category(_story("Arlington man charged in gun trafficking ring")) == "crime"
    assert infer_category(_story("Smugglers Notch ski resort opens for the season")) != "crime"



def test_render_1236_the_metroplex_suburbs_the_stations_cover_are_dfw(settings, tmp_path):
    """Dec 24, render 1236: NBC 5's "Coppell's beloved Santa on Havencrest Lane prepares to hang up his red suit" was dropped as
    "not local enough (relevance 0 < 2)", and so were 16 more DFW-station headlines over the day's renders (a Carrollton
    recycling plant fire, Richardson and Little Elm shootings, Mesquite police arrests): the DFW tier named a dozen suburbs and
    left out the rest of the Metroplex. They count now; the ones that are also surnames or words (Garland, Mesquite, McKinney,
    Richardson) count only as places, and their councils and community features are still those cities' own news."""
    from datetime import datetime, timezone

    dfw = settings.relevance["dfw_keywords"]
    for title in ("2-alarm fire engulfs Carrollton recycling facility", "Coppell's beloved Santa on Havencrest Lane prepares to hang up his red suit",
                  "13-year-old girl shot during gun cleaning ‘incident': Little Elm PD", "Flower Mound council approves new apartment complex",
                  "Rockwall County deputies investigate deadly crash", "Lewisville Lake drowning victim identified",
                  "Farmers Branch police seek driver in hit-and-run", "Waxahachie man charged after standoff",
                  "2 juveniles arrested by Mesquite police after chase, officials say",
                  "Richardson police charge 19-year-old man with shooting, killing woman", "Crash closes lanes in Garland, Texas",
                  "McKinney ISD trustees approve new calendar"):
        assert relevance_score(_story(title), dfw) >= 2, title
    # a surname, a decoration, smoke and the other states' towns stay out
    for title in ("Merrick Garland testifies before House committee", "How to hang Christmas garland without damaging your walls",
                  "Colts bench Anthony Richardson for Sunday's game", "Mesquite-smoked brisket recipe for the holidays",
                  "McKinney-Vento funding helps homeless students", "Carrollton, Georgia man arrested in Houston",
                  "Lewisville, N.C. woman wins lottery"):
        assert relevance_score(_story(title), dfw) < 2, title
    # the Fort Worth keywords are untouched: Coppell is not local news
    assert relevance_score(_story("Coppell's beloved Santa on Havencrest Lane prepares to hang up his red suit"), settings.relevance["keywords"]) == 0

    now = datetime(2026, 12, 24, 20, 12, tzinfo=timezone.utc)

    def run(title: str, source: str = "WFAA", lead: str = ""):
        s = Story(id=str(abs(hash(title))), source=source, source_kind="rss", title=title, summary=lead,
                  url="https://www.wfaa.com/article/news/local/" + str(abs(hash(title))) + "/", published=now)
        return filter_stories([s], settings, State(tmp_path / f"{s.id}.json"), now)

    kept, dropped = run("2 juveniles arrested by Mesquite police after chase, officials say")
    assert [s.category for s in kept] == ["crime"] and kept[0].extra.get("scope") == "dfw", dropped
    kept, dropped = run("Coppell's beloved Santa on Havencrest Lane prepares to hang up his red suit", source="NBC 5 DFW")
    assert not kept and dropped[0][1] == "another city's community feature"
    kept, dropped = run("Flower Mound council approves new apartment complex")
    assert not kept and dropped[0][1] == "another city's government"
    kept, dropped = run("Rowlett appoints new fire chief after search delay")
    assert not kept and dropped[0][1] == "another city's government"


def test_render_1238_another_citys_shelter_is_its_own_service(settings, tmp_path):
    """Dec 24, render 1238: WFAA's "City of Dallas opens inclement weather shelter Christmas Eve as temperatures fall" was drafted
    as a DFW weather text card for 3:25 pm. Where and when Dallas takes people in from the cold is a service for Dallas's
    residents, as its park's new splash pad is: another DFW city's (or county's) shelter, warming center, library, rec center or
    pool opening or closing is that city's government. Fort Worth's own shelter and the region's warming centers stay."""
    from datetime import datetime, timezone

    from ftworthtv.filters import another_dfw_citys_government

    for title in ("City of Dallas opens inclement weather shelter Christmas Eve as temperatures fall",
                  "Dallas opens warming centers as freeze arrives", "Dallas to open overnight warming stations Friday",
                  "Denton County opens cold weather shelter", "Plano adds three splash pads", "Garland closes libraries for the holidays"):
        assert another_dfw_citys_government(title), title
    for title in ("City prepared to provide emergency overflow shelter in cold weather",      # the City of Fort Worth's, Dec 23
                  "Fort Worth opens overflow shelter as cold settles in", "North Texas cities open warming centers",
                  "Arlington opens warming center at library", "Dallas animal shelter at capacity, waives adoption fees",
                  "Dallas police open investigation into shelter fire", "Dallas Stars open season at home",
                  "Mavericks' Flagg opens up on rookie season"):
        assert not another_dfw_citys_government(title), title

    now = datetime(2026, 12, 24, 21, 12, tzinfo=timezone.utc)
    wfaa = Story(id="f6da855f42169ad6", source="WFAA", source_kind="rss",
                 title="City of Dallas opens inclement weather shelter Christmas Eve as temperatures fall",
                 summary="Temperatures expected to dip below freezing for the second night in a row.",
                 url="https://www.wfaa.com/article/news/local/city-of-dallas-opens-inclement-weather-shelter-christmas-eve-as-temperatures-fall/287-283c7ee6-88a9-4c9a-bc46-d70901e7bd27",
                 published=datetime(2026, 12, 24, 21, 2, 49, tzinfo=timezone.utc))
    kept, dropped = filter_stories([wfaa], settings, State(tmp_path / "s.json"), now)
    assert not kept and dropped[0][1] == "another city's government", dropped


def test_render_1242_the_suburbs_south_and_east_of_dallas_are_dfw(settings, tmp_path):
    """Dec 24, render 1242: NBC 5's "Two teens and a child airlifted after Christmas Eve house fire in Forney" was dropped as "not
    local enough (relevance 0 < 2)", and so were WFAA's and CBS News Texas' versions ("3 children hospitalized after Christmas Eve
    house fire in Kaufman County"), as Lancaster shootings, an Allen HS coach, a Celina ISD sentencing and a Collin County House
    seat had been over the week's renders: the DFW tier left out the suburbs south and east of Dallas and in Collin County. They
    count now; Lancaster, DeSoto, Addison, Allen and Celina are also names or other states' towns and count only as places, and
    "<town> man", "<town> woman" and "<town> HS" name the town."""
    from datetime import datetime, timezone

    dfw = settings.relevance["dfw_keywords"]
    for title in ("Two teens and a child airlifted after Christmas Eve house fire in Forney", "Forney fire sends 3 children to hospitals",
                  "3 children hospitalized after Christmas Eve house fire in Kaufman County, officials say",
                  "20-year-old Lancaster woman shot, killed by 20-year-old man",
                  "Lancaster man charged with murder after girlfriend killed during argument: affidavit",
                  "Allen HS football coach serves jail time for April DWI arrest just hours after state title win, officials say",
                  "Former Celina ISD bus monitor sentenced to life in prison, police say",
                  "Democrat vows to contest election after losing state House seat in Collin County by 5 votes",
                  "Wylie police investigate deadly crash on Highway 78", "Cedar Hill woman killed in crash", "DeSoto police search for gunman",
                  "Crash closes lanes in Addison", "Ellis County deputies arrest suspect", "Midlothian ISD approves bond election"):
        assert relevance_score(_story(title), dfw) >= 2, title
    # a name, a namesake town in another state, a surname's family or home, a university's student stay out
    for title in ("Justin Timberlake says he experienced abuse as a toddler", "Burt Lancaster classic returns to theaters",
                  "Lancaster, Pennsylvania man arrested in Houston", "Lancaster County, Pa. Amish community mourns",
                  "DeSoto County, Mississippi deputies arrest man", "Allen County, Indiana man charged", "Addison Rae announces tour",
                  "Midlothian, Virginia man wins lottery", "Ellis County, Kansas wind farm approved", "Celina, Ohio plant closes",
                  "Temple student wins award", "Christmas garland home ideas"):
        assert relevance_score(_story(title), dfw) < 2, title
    # the Fort Worth keywords are untouched: Forney is not local news
    assert relevance_score(_story("Forney fire sends 3 children to hospitals"), settings.relevance["keywords"]) == 0

    now = datetime(2026, 12, 24, 23, 12, tzinfo=timezone.utc)

    def run(title: str, source: str = "NBC 5 DFW", lead: str = ""):
        s = Story(id=str(abs(hash(title))), source=source, source_kind="rss", title=title, summary=lead,
                  url="https://www.nbcdfw.com/news/local/" + str(abs(hash(title))) + "/", published=now)
        return filter_stories([s], settings, State(tmp_path / f"{s.id}.json"), now)

    # the fire is DFW news now, and one home's fire in another DFW city with no one killed is still that city's news (Nov 27,
    # render 301; Nov 30, render 419's airlifted Forney woman), whatever the injuries; "sent to hospitals" is no "no one hurt"
    for title in ("Two teens and a child airlifted after Christmas Eve house fire in Forney", "Forney fire sends 3 children to hospitals"):
        kept, dropped = run(title, lead="Three children were taken to hospitals after a house fire in Forney on Christmas Eve.")
        assert not kept and dropped[0][1] == "another city's house fire", (title, dropped)
    kept, dropped = run("Dallas family escapes devastating Christmas Eve fire")
    assert not kept and dropped[0][1] == "another city's minor incident: no one hurt", dropped
    # a Lancaster murder charge is DFW crime news
    kept, dropped = run("Lancaster man charged with murder after girlfriend killed during argument: affidavit",
                        lead="Lancaster police say the man shot his girlfriend during an argument at their apartment.")
    assert len(kept) == 1 and kept[0].extra.get("scope") == "dfw" and kept[0].category == "crime", dropped
    # their councils stay those cities' own news
    kept, dropped = run("Forney city council approves new water rates")
    assert not kept and dropped[0][1] == "another city's government", dropped


def test_render_1243_a_house_fire_named_by_its_county_is_another_citys(settings, tmp_path):
    """Dec 24, render 1243: CBS News Texas' "3 children hospitalized after Christmas Eve house fire in Kaufman County, officials
    say" reached the session an hour after the house-fire rule held NBC 5's and WFAA's tellings of the same Forney fire: the rule
    knew the towns of the DFW tier and not its counties. One home's fire with no one killed in Kaufman, Collin or Ellis County is
    that county's news, as in Forney; a death or a multi-alarm stays regional, and Tarrant County is ours."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_citys_house_fire

    assert another_citys_house_fire("3 children hospitalized after Christmas Eve house fire in Kaufman County, officials say")
    assert another_citys_house_fire("Collin County family loses home in Christmas morning fire")
    assert another_citys_house_fire("Ellis County house fire displaces family of five")
    assert not another_citys_house_fire("Woman dies in Kaufman County house fire")
    assert not another_citys_house_fire("2-alarm fire destroys Collin County home")
    assert not another_citys_house_fire("Tarrant County house fire leaves family homeless")

    now = datetime(2026, 12, 24, 23, 43, tzinfo=timezone.utc)
    s = Story(id="eb8f997b2f723a01", source="CBS News Texas", source_kind="rss",
              title="3 children hospitalized after Christmas Eve house fire in Kaufman County, officials say",
              summary=("Three children have been hospitalized after a Christmas Eve house fire in Kaufman County, officials said. "
                       "Forney firefighters were called to the 3000 block of Marble Falls Drive Thursday afternoon."),
              url="https://www.cbsnews.com/texas/news/three-hospitalized-christmas-eve-house-fire-kaufman-county-12-24-26/",
              published=now)
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert not kept and dropped[0][1] == "another city's house fire", dropped


def test_render_1244_stolen_gifts_that_donors_replaced_are_the_communitys(settings, tmp_path):
    """Dec 24, render 1244: FOX 4's "Christmas Miracle: Hundreds of toys stolen from South Dallas church replaced" (Toys for Tots
    trucked in donations) was held all afternoon by the crime cap for "stolen", to be carried into Christmas Day as a crime text
    card. The theft went out the day before; the donors' answer to it is the community's story, and a Dallas church's is
    Dallas's. A headline that carries the case itself (an arrest, a charge, a suspect) stays the crime desk's."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category, theft_answered

    assert theft_answered("Christmas Miracle: Hundreds of toys stolen from South Dallas church replaced")
    assert theft_answered("Community donates nearly 3 times the toys stolen from church, saving Christmas for 1,700 kids")
    assert theft_answered("Donors replace bikes stolen from Fort Worth nonprofit days before Christmas")
    assert theft_answered("Neighbors rally after thieves steal Arlington family's Christmas decorations")
    assert not theft_answered("Thieves steal bikes, toys meant for 1,700 Dallas children days before Christmas")
    assert not theft_answered("Dallas police seek suspects after Grinches allegedly steal toys meant for 1,700 kids")
    assert not theft_answered("Suspect arrested after toys stolen from church were replaced")
    assert not theft_answered("Man stole donations from Fort Worth church, police say")
    assert not theft_answered("Thief steals donated toys from Arlington charity")
    assert not theft_answered("Thieves replaced VIN numbers on stolen trucks, police say")
    assert not theft_answered("Texans rally to steal win over Eagles")
    assert not theft_answered("Community mourns after deadly shooting in east Fort Worth")

    now = datetime(2026, 12, 25, 0, 12, tzinfo=timezone.utc)
    s = Story(id="1bfd3ded678cec88", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
              title="Christmas Miracle: Hundreds of toys stolen from South Dallas church replaced",
              summary=("North Texas Toys for Tots delivered truckloads of donations to the Dallas International Street Church to "
                       "replace the massive pile of toys stolen from its warehouse just before a Christmas Eve giveaway."),
              url="https://www.fox4news.com/news/christmas-miracle-christmas-gifts-stolen-from-south-dallas-church-replaced",
              published=datetime(2026, 12, 24, 16, 59, tzinfo=timezone.utc))
    assert infer_category(s) == "community"
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert not kept and dropped[0][1] == "another city's community feature", dropped
    # the theft itself is still the crime desk's
    theft = Story(id="d546abf17a8e03de", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                  title="Thieves steal bikes, toys meant for 1,700 Dallas children days before Christmas", summary="",
                  url="https://www.fox4news.com/news/thieves-steal-bikes-toys-meant-1700-dallas-children-days-before-christmas",
                  published=now)
    assert infer_category(theft) == "crime"


def test_render_1245_a_dallas_churchs_gifts_told_as_north_texans_are_dallass(settings, tmp_path):
    """Dec 24, render 1245: NBC 5's "North Texans replace more than 1,000 stolen gifts in just one day" passed as Texas news on
    "texans", and its lead put it at a Dallas church only by the church's name ("Dallas International Street Church has enough
    gifts ..."), never "in Dallas". North Texans are the Metroplex's people, and a church, a shelter or a district named for
    another city is that city's, unless the story is also on our side."""
    from datetime import datetime, timezone
    from ftworthtv.filters import event_held_elsewhere

    lead = ("Dallas International Street Church has enough gifts for up to 2,500 children after North Texans rallied to replace "
            "more than 1,000 stolen presents.")
    assert event_held_elsewhere("North Texans replace more than 1,000 stolen gifts in just one day", lead)
    assert event_held_elsewhere("Volunteers serve holiday meals", "Plano Community Church served 400 meals on Christmas Day.")
    assert event_held_elsewhere("Zoo welcomes baby giraffe", "The Dallas Zoo welcomed a baby giraffe on Tuesday.")
    assert not event_held_elsewhere("Cowboys give back", "Dallas Cowboys star visits church to hand out toys to families.")
    assert not event_held_elsewhere("Toy giveaway draws hundreds",
                                    "Dallas International Street Church partnered with a Fort Worth nonprofit for the giveaway.")
    assert not event_held_elsewhere("Fort Worth church replaces stolen gifts", "Broadway Baptist Church restocked its shelves.")

    now = datetime(2026, 12, 25, 0, 43, tzinfo=timezone.utc)
    s = Story(id="2b3b48e1f880d575", source="NBC 5 DFW", source_kind="rss",
              title="North Texans replace more than 1,000 stolen gifts in just one day", summary=lead,
              url="https://www.nbcdfw.com/news/local/north-texans-replace-stolen-christmas-gifts/4121717/",
              published=datetime(2026, 12, 24, 21, 53, tzinfo=timezone.utc))
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert not kept and dropped[0][1] == "another city's community feature", (kept, dropped)


def test_render_1246_north_texas_answering_a_theft_off_our_side_is_that_citys(settings, tmp_path):
    """Dec 24, render 1246: CBS Texas' "North Texas comes together to save Christmas after donated toys stolen" was filed as
    crime for "stolen" and kept as DFW news: its lead never names the South Dallas church whose toys were taken, while the other
    outlets' tellings of the same gifts dropped as another city's community feature. It would have been carried into Christmas
    Day, with a fresh video share and crime count, a day after the page posted the theft itself."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category, theft_answered, theft_answered_elsewhere

    title = "North Texas comes together to save Christmas after donated toys stolen"
    lead = ("North Texas came together to overcome the disappointment that burglars left behind earlier this week when they stole "
            "toys meant for 1,700 children.")
    assert theft_answered(title)
    assert theft_answered("DFW rallies to replace bikes stolen from charity")
    assert not theft_answered("North Texas police arrest suspects after toys stolen from church")
    assert not theft_answered("Thieves steal bikes, toys meant for 1,700 Dallas children days before Christmas")
    assert theft_answered_elsewhere(title, lead)
    assert not theft_answered_elsewhere("Fort Worth comes together after toys stolen from church", "")
    assert not theft_answered_elsewhere("North Texans replace stolen gifts", "Arlington's Mission Arlington restocked its shelves.")
    assert not theft_answered_elsewhere("Thieves steal bikes, toys meant for 1,700 Dallas children days before Christmas", "")

    now = datetime(2026, 12, 25, 12, 12, tzinfo=timezone.utc)
    s = Story(id="998feb85458de88f", source="CBS Texas", source_kind="video", title=title, summary=lead,
              url="https://www.youtube.com/watch?v=aiLX9veDWuI", published=datetime(2026, 12, 24, 23, 12, tzinfo=timezone.utc))
    assert infer_category(s) == "community"
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert not kept and dropped[0][1] == "another city's community feature", (kept, dropped)


def test_render_1249_children_dying_after_a_skipped_house_fire_is_regional_news(settings, tmp_path):
    """Dec 24, render 1249: the session skipped CBS News Texas' "3 children hospitalized after Christmas Eve house fire in Kaufman
    County, officials say" as another city's house fire, no one killed. Two of the children died, and both tellings of it were
    dropped: NBC 5's "Two children die after Christmas Eve house fire in Forney" as an old story ("on Christmas Eve" was read as
    a death on a Christmas Day that had not come yet) and WFAA's "2 children dead ..." as another outlet's version of the skipped
    story. A death is what makes another city's house fire regional news; "on Christmas Eve" is dated to the eve."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_citys_house_fire, death_since, holiday_not_yet

    nbc_title = "Two children die after Christmas Eve house fire in Forney"
    nbc_lead = ("Two children died after firefighters rescued three minors from a burning home in Forney on Christmas Eve, the "
                "Kaufman County Fire Marshal’s Office said Thursday. Authorities received a 911 call at approximately 12:30 p.m. "
                "reporting a fire inside a home in the 3100 block of Marble Falls Drive. Firefighters found three minors inside the "
                "residence, rescued them and provided emergency medical care at the scene. All three were airlifted to area "
                "hospitals, where two died from their injuries, officials said.")
    for hour in (15, 21, 23):
        assert not holiday_not_yet(nbc_title, nbc_lead, datetime(2026, 12, 24, hour, 16, tzinfo=timezone.utc))
    assert not holiday_not_yet("Man killed after New Year's Eve party shooting", "", datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc))
    # a death on the holiday itself, or the night before one that has not come, is still an old story brought back
    assert holiday_not_yet("Man killed on Christmas in Dallas crash", "", datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc))
    assert holiday_not_yet("Crash report details how Fort Worth CEO, two children were killed the night before Thanksgiving", "",
                           datetime(2026, 11, 23, 15, 0, tzinfo=timezone.utc))
    assert holiday_not_yet("Two killed on Christmas Eve in Grand Prairie crash", "", datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc))

    skipped = "3 children hospitalized after Christmas Eve house fire in Kaufman County, officials say"
    assert another_citys_house_fire(skipped)
    assert not another_citys_house_fire(nbc_title)
    assert not another_citys_house_fire("2 children dead after Christmas Eve house fire in Forney")
    assert another_citys_house_fire("Forney family escapes house fire on Christmas Eve")
    assert another_citys_house_fire("Forney soldier's family escapes Christmas Eve house fire")      # "die" is a word, not a stem
    assert death_since("2 children dead after Christmas Eve house fire in Forney", skipped)
    assert death_since(nbc_title, skipped)
    assert not death_since("3 children airlifted after Christmas Eve house fire in Forney", skipped)
    assert not death_since("Woman dies after Forney house fire", "Woman killed in Forney house fire")

    now = datetime(2026, 12, 25, 2, 42, tzinfo=timezone.utc)
    state = State(tmp_path / "state.json")
    state.mark_skipped("eb8f997b2f723a01", "another city's house fire: one home in Forney (Kaufman County), no one killed",
                       datetime(2026, 12, 24, 23, 44, tzinfo=timezone.utc), title=skipped)
    nbc = Story(id="nbc-forney-1249", source="NBC 5 DFW", source_kind="rss", title=nbc_title, summary=nbc_lead,
                url="https://www.nbcdfw.com/news/local/christmas-eve-fire-forney/4121703/",
                published=datetime(2026, 12, 24, 21, 16, 33, tzinfo=timezone.utc))
    wfaa = Story(id="wfaa-forney-1249", source="WFAA", source_kind="rss",
                 title="2 children dead after Christmas Eve house fire in Forney",
                 summary=("Three girls, ages 8, 11 and 14, were rescued from a burning home Thursday afternoon. Two later died "
                          "from their injuries."),
                 url="https://www.wfaa.com/article/news/local/forney-fire-sends-3-children-to-hospitals/287-51aa71ab-6c4c-440c-b70f-1e177bea4bf6",
                 published=datetime(2026, 12, 25, 2, 20, 16, tzinfo=timezone.utc))
    kept, dropped = filter_stories([nbc, wfaa], settings, state, now)
    reasons = {s.id: why for s, why in dropped}
    assert not any("old story" in why or "session skipped" in why or "house fire" in why for why in reasons.values()), reasons
    assert {s.id for s in kept} & {"nbc-forney-1249", "wfaa-forney-1249"}, reasons

    # the hospitalized telling itself, from another outlet, is still the skipped story
    abc = Story(id="other-forney-1249", source="FOX 4", source_kind="rss",
                title="3 children airlifted after Christmas Eve house fire in Forney",
                summary="Three children were airlifted to hospitals after a house fire in Forney on Thursday afternoon.",
                url="https://www.fox4news.com/news/forney-house-fire-3-children-airlifted", published=now)
    kept, dropped = filter_stories([abc], settings, state, now)
    assert not kept and dropped, (kept, dropped)


def test_render_1255_heartwarming_feature_in_the_sports_feed_is_another_citys(settings, tmp_path):
    """Dec 25, render 1255: WFAA's "Viral video helps San Antonio family find SMU tuba player who played for their son" (an SMU
    band member's 'VeggieTales' song for a 9-year-old with autism, filed under /article/life/heartwarming/ and carried by the
    station's sports feed, tagged "sports" and "ncaa" for the school) was drafted as a DFW sports text card. The link's own
    desk makes it a feature, and a San Antonio family's story that only an SMU band member ties to the region is another
    city's community feature."""
    from ftworthtv.filters import another_citys_community_feature, feature_link_in_sports_feed, infer_category

    title = "Viral video helps San Antonio family find SMU tuba player who played for their son"
    lead = ("An SMU tuba player took a 'VeggieTales' request from Tony Crocker Jr., a 9-year-old with autism. The video took "
            "off, and social media helped the family find him.")
    url = ("https://www.wfaa.com/article/life/heartwarming/viral-video-helps-san-antonio-family-find-smu-tuba-player-who-"
           "played-for-their-son/287-2b6406fe-b673-4843-9587-1008d1cef010")

    def story(t=title, u=url):
        return Story(id="7e1c901db345f580", source="WFAA Sports", source_kind="rss", title=t, summary=lead, url=u,
                     published=datetime(2026, 12, 25, 5, 30, 51, tzinfo=timezone.utc), category_hint="sports",
                     extra={"feed_title": "WFAA RSS Feed: sports", "feed_tags": ["heartwarming", "life", "smu", "sports", "ncaa"]})

    s = story()
    assert feature_link_in_sports_feed(s)
    assert infer_category(s) not in ("sports", "crime", "breaking", "traffic", "weather")
    # the sports desk's own link, or a headline that names the sport, stays sports
    on_sports_desk = story(u="https://www.wfaa.com/article/sports/ncaa/smu/smu-band-tuba-player/287-1")
    assert not feature_link_in_sports_feed(on_sports_desk) and infer_category(on_sports_desk) == "sports"
    names_sport = story(t="SMU football player surprises San Antonio boy with autism")
    assert not feature_link_in_sports_feed(names_sport) and infer_category(names_sport) == "sports"

    assert another_citys_community_feature(title)
    assert another_citys_community_feature("Houston family thanks strangers who found their lost dog")
    # metros that are also first names or words stay out, and one of our places keeps a story ours
    assert not another_citys_community_feature("Austin, 9, gets his Christmas wish from a neighbor's tuba")
    assert not another_citys_community_feature("Tyler and his dad build a sleigh for the neighbors")
    assert not another_citys_community_feature("Fort Worth family helps San Antonio boy find his tuba player")

    now = datetime(2026, 12, 25, 12, 12, tzinfo=timezone.utc)
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert not kept
    assert [r for _, r in dropped] in (["another city's community feature"], ["another city's arts or culture feature"]), dropped


def test_render_1257_a_crime_days_before_christmas_and_another_citys_casino_petition(settings, tmp_path):
    """Dec 25, render 1257: WFAA's "Little Elm victims want vandal identified after tires slashed days before Christmas" was
    dropped on Christmas morning as "dated for a day that has passed" (the holiday dates the crime, not an event set ahead of
    it), and its "Irving residents petitioning to give voters a say in whether to allow gambling in their city" as "a gambling
    pitch that names no Texas place" (Irving is one). Both stay dropped, for the right reasons."""
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import another_dfw_citys_government, gambling_advertorial, holiday_dates_a_deed, stale_dated_title
    tz = ZoneInfo("America/Chicago")
    christmas = datetime(2026, 12, 25, 6, 42, tzinfo=tz)
    vandal = "Little Elm victims want vandal identified after tires slashed days before Christmas"
    assert holiday_dates_a_deed(vandal)
    assert not stale_dated_title(vandal, christmas)
    assert not stale_dated_title("Fort Worth woman killed in crash days before Christmas", christmas)
    assert not stale_dated_title("Family loses home to fire days before Christmas", christmas)
    # a story set ahead of the holiday, or a warning about one, still goes stale with it
    assert stale_dated_title("Toy drive collects gifts ahead of Christmas", christmas)
    assert stale_dated_title("Police warn of package thefts ahead of Christmas", christmas)
    assert stale_dated_title("Fire department collects toys ahead of Christmas", christmas)
    assert stale_dated_title("Dallas food pantry sees increased need ahead of Thanksgiving", datetime(2026, 11, 26, 9, tzinfo=tz))

    petition = "Irving residents petitioning to give voters a say in whether to allow gambling in their city"
    lead = ("The petition, launched under the slogan \"Don't Vegas my Irving,\" would place a proposed amendment on the May 2027 "
            "ballot to ban casino gaming in Irving.")
    assert not gambling_advertorial(petition, lead)
    assert gambling_advertorial("Game Show Sets Have Found a Second Life on Interactive Live Streams",
                                "Some streams let adults wager on the action and take the challenge")   # "allen" in "challenge"
    assert another_dfw_citys_government(petition)
    assert another_dfw_citys_government("Frisco homeowners gather signatures to stop data center")
    assert not another_dfw_citys_government("Fort Worth residents petition to put streetlights on the ballot")
    assert not another_dfw_citys_government("Grapevine residents petition for casino vote")
    assert not another_dfw_citys_government("Irving residents mourn teen killed in crash")

    now = datetime(2026, 12, 25, 12, 42, tzinfo=timezone.utc)
    little_elm = Story(id="le", source="WFAA", source_kind="rss", title=vandal,
                       summary="Neighbors come together to share video of suspect after multiple cars vandalized in the early "
                               "morning hours of December 22.",
                       url="https://www.wfaa.com/article/news/local/denton-county/little-elm-victims-want-vandal-identified-after-"
                           "tires-slashed-days-before-christmas/287-a8a6101d-19d0-4ebe-bb10-add68beddde8",
                       published=datetime(2026, 12, 25, 0, 33, tzinfo=timezone.utc),
                       extra={"feed_title": "WFAA RSS Feed: local", "feed_tags": ["denton-county", "news", "local", "crime"]})
    irving = Story(id="irv", source="WFAA", source_kind="rss", title=petition, summary=lead,
                   url="https://www.wfaa.com/article/news/local/dallas-county/irving-residents-petitioning-give-voters-say-in-"
                       "whether-allow-gambling-city/287-add10494-badc-4590-98f8-3e81a507414f",
                   published=datetime(2026, 12, 25, 7, 26, tzinfo=timezone.utc),     # (it ran Dec 23; fresh here for the rule)
                   extra={"feed_title": "WFAA RSS Feed: local", "feed_tags": ["dallas-county", "news", "local"]})
    kept, dropped = filter_stories([little_elm], settings, State(tmp_path / "le.json"), now)
    assert not kept and [r for _, r in dropped] == ["another city's police blotter"], dropped
    kept, dropped = filter_stories([irving], settings, State(tmp_path / "irv.json"), now)
    assert not kept and [r for _, r in dropped] == ["another city's government"], dropped


def test_render_1260_news_about_betting_is_not_a_betting_promo(settings, tmp_path):
    """Dec 25, render 1260: ESPN's "DraftKings sued by California for offering daily fantasy sports contests" (California's
    attorney general announced the lawsuit) was dropped as "sports betting picks or promo" on "daily fantasy". A lawsuit,
    bill, ban or charge about betting is news about the business: a national one is still dropped, as national, and a Texas
    one (a bill whose lead names the sportsbooks it would allow) reaches the news rules. Picks, odds, a promo code, a bonus
    or the betting desk's address still make it the desk's pitch."""
    from ftworthtv.filters import betting_news, betting_promo
    lawsuit = "DraftKings sued by California for offering daily fantasy sports contests"
    lawsuit_lead = ("California attorney general Rob Bonta on Monday announced a lawsuit against DraftKings, accusing the "
                    "company of offering daily fantasy sports contests, options that constitute \"unlawful bookmaking, pool "
                    "setting, and other gambling related activities.\"")
    bill = "Texas lawmakers file bill to legalize sports betting"
    bill_lead = ("The proposal would let online sportsbooks such as DraftKings and FanDuel take bets in Texas, with betting "
                 "apps licensed by the state, if voters approve a constitutional amendment.")
    for t, s in ((lawsuit, lawsuit_lead), (bill, bill_lead), ("Paxton sues Kalshi, Polymarket over sports event contracts", ""),
                 ("Judge blocks Texas ban on daily fantasy sports sites", ""), ("Texas Lottery Commission bans courier sportsbooks", "")):
        assert betting_news(t, s), t
        assert not betting_promo(t, s), t
    # the desk's pitch stays a pitch, news word or not
    assert betting_promo("Kalshi sued by Nevada regulators", "Kalshi customers can trade on the game with the best Kalshi promo "
                         "code CBSSPORTS55, and receive a $55 bonus after $25 in trades.")
    assert betting_promo("Arrested Development? NFL Week 16 odds, picks and best bets for every game")
    assert betting_promo("Chargers charged up for Christmas: DraftKings daily fantasy lineup advice")    # "charged up" is no charge
    assert betting_promo(bill, bill_lead, "https://www.cbssports.com/betting/news/texas-sports-betting-bill/")
    assert betting_promo("Use FanDuel promo code to get $150 in bonus bets on Bills vs. Broncos, Rams vs. Seahawks, NFL Christmas Day")
    assert betting_promo("Week 16 NFL picks, best bets from proven model: This 5-leg parlay returns nearly 30-1")
    now = datetime(2026, 12, 25, 14, 12, tzinfo=timezone.utc)
    espn = Story(id="dk", source="ESPN MLB", source_kind="rss", title=lawsuit, summary=lawsuit_lead, category_hint="sports",
                 url="https://www.espn.com/nfl/story/_/id/50852123/california-sues-draftkings-offering-daily-fantasy-contests",
                 published=datetime(2026, 12, 25, 13, 30, tzinfo=timezone.utc),     # (it ran Dec 23; fresh here for the rule)
                 extra={"national": True})
    kept, dropped = filter_stories([espn], settings, State(tmp_path / "dk.json"), now)
    # (render 1267: and dropped as national, not as the gambling pitch its lead's "gambling related activities" read as)
    assert not kept and [r for _, r in dropped] == ["national outlet, no watchlist or shared big-moment term"], dropped
    tribune = Story(id="tt", source="The Texas Tribune", source_kind="rss", title=bill, summary=bill_lead,
                    url="https://www.texastribune.org/2026/12/25/texas-sports-betting-bill-legislature/",
                    published=datetime(2026, 12, 25, 13, 30, tzinfo=timezone.utc))
    kept, dropped = filter_stories([tribune], settings, State(tmp_path / "tt.json"), now)
    assert all(r != "sports betting picks or promo, not news" for _, r in dropped), dropped


def test_render_1263_a_feature_video_that_names_no_place_nearer_than_north_texas_is_not_shared(settings, tmp_path):
    """Dec 25, render 1263: CBS Texas's video "North Texas Santa spreads holiday cheer after lifesaving transplant" ("Two years
    ago, Ray Lewis received the gift of life when his son donated a kidney to him.") was drafted as a link post: a feature that
    names no place nearer than North Texas is not clearly Fort Worth news, and a video goes out only as a link. A feature that
    names a DFW city or a venue stays, and so does regional news that is no feature (a forecast, a crash, a ceremony filed as
    other news)."""
    from ftworthtv.filters import filter_stories, region_only_feature_video
    from ftworthtv.state import State
    title = "North Texas Santa spreads holiday cheer after lifesaving transplant"
    lead = ("Sometimes the greatest gifts are the ones you can’t wrap. ❤️🎁 Two years ago, Ray Lewis received the gift of life "
            "when his son donated a kidney to him.")
    assert region_only_feature_video(title, lead, "community")
    assert region_only_feature_video("DFW family's holiday light display raises money for a cause", "", "events")
    for t, cat in (("North Texans line up to receive free food from the Tarrant Area Food Bank", "community"),
                   ("North Texas preschoolers donate food to Mission Arlington ahead of Thanksgiving", "community"),
                   ("North Texas families pack AT&T Stadium for a holiday light show", "events"),
                   ("New restaurants coming to TCU campus", "community"),
                   ("Students who attend failing North Texas schools can transfer next year, including at Fort Worth ISD", "community"),
                   ("Dallas-Fort Worth's oldest Santa returns to Grapevine Main Street", "culture"),
                   ("DFW Weather: Seasonally cool temperatures for the rest of Christmas weekend", "weather"),
                   ("Vietnam War veteran's long-lost Medal of Honor returned to son in North Texas ceremony", "other"),
                   ("Holiday travel and weather impacts as storms head for North Texas", "weather")):
        assert not region_only_feature_video(t, "", cat), t
    now = datetime(2026, 12, 25, 15, 12, tzinfo=timezone.utc)
    story = Story(id="2e927f32245c6623", source="CBS Texas", source_kind="video", title=title, summary=lead,
                  url="https://www.youtube.com/watch?v=RWISjEQws74", published=datetime(2026, 12, 25, 15, 2, 34, tzinfo=timezone.utc),
                  extra={"video_id": "RWISjEQws74", "channel": "CBS Texas", "handle": "@CBSTexas"})
    kept, dropped = filter_stories([story], settings, State(tmp_path / "x.json"), now)
    assert not kept and dropped[0][1].startswith("a feature video that names no place nearer than North Texas"), dropped


def test_render_1267_a_national_outlets_news_about_gambling_is_no_pitch_and_a_local_paid_post_still_is(settings, tmp_path):
    """Dec 25, render 1267: with ESPN's feeds back, "DraftKings sued by California for offering daily fantasy sports contests"
    passed betting_promo as news about betting (render 1260) and was then dropped as "a gambling pitch that names no Texas
    place" on its lead's "unlawful bookmaking, pool setting, and other gambling related activities", the lawsuit's own words.
    A national outlet's lawsuit, bill or ban goes on to the national rules; a local site's paid post that names no place is
    still a pitch, a news word in its headline or not."""
    now = datetime(2026, 12, 25, 17, 14, tzinfo=timezone.utc)
    pub = datetime(2026, 12, 25, 16, 30, tzinfo=timezone.utc)
    espn = Story(id="dk", source="ESPN MLB", source_kind="rss",
                 title="DraftKings sued by California for offering daily fantasy sports contests",
                 summary=("California attorney general Rob Bonta on Monday announced a lawsuit against DraftKings, accusing the "
                          "company of offering daily fantasy sports contests, options that constitute \"unlawful bookmaking, "
                          "pool setting, and other gambling related activities.\""), category_hint="sports",
                 url="https://www.espn.com/nfl/story/_/id/50852123/california-sues-draftkings-offering-daily-fantasy-contests",
                 published=pub, extra={"national": True})
    kept, dropped = filter_stories([espn], settings, State(tmp_path / "dk.json"), now)
    assert not kept and [r for _, r in dropped] == ["national outlet, no watchlist or shared big-moment term"], dropped
    weekly = Story(id="fw", source="Fort Worth Weekly", source_kind="rss",
                   title="Sweepstakes casinos banned in more states, so players are finding new ways to play",
                   summary="Some sites still let adults wager on live dealers and slots games from home.",
                   url="https://www.fwweekly.com/2026/12/25/sweepstakes-casinos-banned/", published=pub)
    kept, dropped = filter_stories([weekly], settings, State(tmp_path / "fw.json"), now)
    assert not kept and [r for _, r in dropped] == ["a gambling pitch that names no Texas place, not news"], dropped


def test_render_1315_decatur_the_wise_county_seat_is_dfw(settings, tmp_path):
    """Dec 26, render 1315: CBS News Texas' "Decatur police shoot, wound woman who reportedly wielded knife, department says" was
    dropped as "not local enough (relevance 0 < 2)" while WFAA's telling of the same shooting ("Fort Worth woman shot by Decatur
    police officer during traffic stop, department says") was local news: the DFW tier knew the Metroplex suburbs and not Wise
    County or its seat, Decatur, though both are in Fort Worth's own metro division. Decatur is also a Georgia, Illinois and
    Alabama town, a county in five other states and a street (Fort Worth's North Side has a Decatur Avenue), so it counts only as a
    place: "Decatur police", "in Decatur", "Decatur ISD", "Decatur, Texas"."""
    from datetime import datetime, timezone

    dfw = settings.relevance["dfw_keywords"]
    for title in ("Decatur police shoot, wound woman who reportedly wielded knife, department says",
                  "Wise County deputies arrest man after chase", "Crash closes US 287 in Decatur", "Decatur ISD approves new calendar",
                  "Decatur man charged with murder", "Fire destroys barn near Decatur, Texas"):
        assert relevance_score(_story(title), dfw) >= 2, title
    for title in ("Decatur, Georgia police arrest suspect in Atlanta-area shooting", "Decatur, Ill. plant to close",
                  "Decatur, Ala. police chief resigns", "Decatur County, Indiana man charged", "Stephen Decatur's sword sold at auction",
                  "Crash at Decatur Avenue and Northeast 28th Street", "Wise County, Virginia coal mine reopens"):
        assert relevance_score(_story(title), dfw) < 2, title
    # the Fort Worth keywords are untouched: Decatur is not local news
    assert relevance_score(_story("Decatur police shoot, wound woman who reportedly wielded knife, department says"),
                           settings.relevance["keywords"]) == 0

    now = datetime(2026, 12, 26, 21, 12, tzinfo=timezone.utc)
    s = Story(id="0c5d0e4b9a1f2e37", source="CBS News Texas", source_kind="rss",
              title="Decatur police shoot, wound woman who reportedly wielded knife, department says",
              summary="Police say she is now in stable condition with non-life-threatening injuries.",
              url="https://www.cbsnews.com/texas/news/decatur-police-shooting-incident-12-26-2026/", published=now)
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "dfw" and kept[0].category == "crime", dropped


def test_render_1394_cleburne_the_johnson_county_seat_is_dfw_and_a_semi_struck_by_a_train_is_traffic(settings, tmp_path):
    """Dec 28, render 1394: CBS News Texas' "Semi-truck driver transported to hospital after vehicle struck by train car in
    Cleburne, fire department says" was dropped as "not local enough (relevance 0 < 2)" while NBC 5's telling of the same crash
    ("18-wheeler driver airlifted after crash with train in Cleburne") was local only because its lead sent the driver to a Fort
    Worth hospital. Johnson County and its seat, Cleburne, are in Fort Worth's own metro division, as Wise County and Decatur
    are (render 1315). The CBS headline has no "crash" in it and was filed as "other", which would have made it another city's
    community feature: a semi and a vehicle struck by a train are traffic. Cleburne County (Alabama, Arkansas), Gen. Patrick
    Cleburne, Old Cleburne Crowley Road and the other states' Johnson Counties are no Cleburne."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_dfw_citys_government

    dfw = settings.relevance["dfw_keywords"]
    cbs_title = "Semi-truck driver transported to hospital after vehicle struck by train car in Cleburne, fire department says"
    for title in (cbs_title, "18-wheeler driver airlifted after crash with train in Cleburne",
                  "Johnson County deputies investigate deadly crash near Joshua", "Cleburne police arrest man after standoff",
                  "Cleburne ISD names new superintendent", "Fire destroys home in Cleburne, Texas"):
        assert relevance_score(_story(title), dfw) >= 2, title
    for title in ("Cleburne County, Alabama man charged in shooting", "Cleburne County deputies search for missing hunter",
                  "Statue of Patrick Cleburne moved from Arkansas park", "Heber Springs, Cleburne, Ark. storm damage",
                  "Crash closes lanes on Old Cleburne Crowley Road", "Johnson County, Kansas commissioners approve budget",
                  "Johnson County Community College adds nursing program", "Johnson County, Mo. deputies search for missing hunter",
                  "Johnson County judge blocks Kansas abortion law",
                  "Kansas prosecutors charge Johnson County man in Overland Park shooting"):
        assert relevance_score(_story(title), dfw) < 2, title
    # the Fort Worth keywords are untouched: Cleburne is not local news
    assert relevance_score(_story(cbs_title), settings.relevance["keywords"]) == 0
    # and Cleburne's council is another city's government, as Decatur's is
    assert another_dfw_citys_government("Cleburne City Council approves new water rates")

    now = datetime(2026, 12, 28, 19, 43, tzinfo=timezone.utc)
    s = Story(id="5be1c0d2a7f94e18", source="CBS News Texas", source_kind="rss", title=cbs_title,
              summary="Cleburne Fire told CBS News Texas that the driver of the semi was trapped inside the cab and was extricated "
                      "after about 45 minutes.",
              url="https://www.cbsnews.com/texas/news/train-semi-crash-cleburne-texas-johnson-county-12-28-26/",
              published=datetime(2026, 12, 28, 19, 37, tzinfo=timezone.utc))
    assert infer_category(s) == "traffic"
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    # a crash on Cleburne's roads that killed no one is Cleburne's traffic, as a Decatur or a Denton one is; never a feature
    assert not kept and [r for _, r in dropped] == ["another city's traffic"], dropped
    nbc = Story(id="3ded4402b7b4bb0a", source="NBC 5 DFW", source_kind="rss",
                title="18-wheeler driver airlifted after crash with train in Cleburne",
                summary="The driver of an 18-wheeler was airlifted to a Fort Worth hospital Monday morning following a crash "
                        "involving a train in Cleburne, according to the Cleburne Fire Department. The crash happened around 10 "
                        "a.m. near Highway 171 and Chisholm Trail Parkway.",
                url="https://www.nbcdfw.com/news/local/cleburne-train-crash-18-wheeler-driver-airlifted/4122396/",
                published=datetime(2026, 12, 28, 18, 18, tzinfo=timezone.utc))
    kept, dropped = filter_stories([s, nbc], settings, State(tmp_path / "state2.json"), now)
    assert [(k.source, k.category) for k in kept] == [("NBC 5 DFW", "traffic")], dropped


def test_render_1421_another_six_flags_park_is_not_six_flags_over_texas(settings, tmp_path):
    """Dec 29, render 1421: The Hollywood Reporter's "Six Flags Magic Mountain to Demolish X2 Coaster After Brain Injury Claims
    Forced Its Closure" (a park in Valencia, California) scored local on the "six flags" keyword, which is there for Six Flags
    Over Texas in Arlington, and waited for a picture as Fort Worth community news. A headline naming another Six Flags park is
    that park's news; Arlington's parks, and the company named alone, stay local."""
    from datetime import datetime, timezone

    kws = settings.relevance["keywords"]
    for title in ("Six Flags Over Texas announces new coaster for 2027", "Six Flags Hurricane Harbor Arlington adds new slide",
                  "'Holiday in the Park' kicks off at Six Flags Over Texas with new lights",
                  "Six Flags Over Texas and Six Flags Magic Mountain get new coasters",
                  "Six Flags to close park early for the season"):
        assert relevance_score(_story(title), kws) >= 2, title
    thr_title = "Six Flags Magic Mountain to Demolish X2 Coaster After Brain Injury Claims Forced Its Closure"
    for title in (thr_title, "Six Flags Great Adventure's Kingda Ka is demolished", "Six Flags Fiesta Texas unveils new coaster",
                  "Six Flags Hurricane Harbor Splashtown closes for season", "Six Flags Over Georgia guest hurt on ride",
                  "Six Flags St. Louis opens new water ride", "Six Flags America to close after 2025 season",
                  "Six Flags Great America worker injured"):
        assert relevance_score(_story(title), kws) == 0, title

    now = datetime(2026, 12, 29, 15, 12, tzinfo=timezone.utc)
    thr = Story(id="914b3f91e5e84723", source="The Hollywood Reporter", source_kind="rss", title=thr_title,
                summary='The theme park giant said that it would "permanently retire" X2 in September.',
                url="https://www.hollywoodreporter.com/business/business-news/six-flags-magic-mountain-demolish-x2-coaster-brain-"
                    "injury-1236786670/",
                published=datetime(2026, 12, 29, 15, 5, tzinfo=timezone.utc), extra={"national": True})
    kept, dropped = filter_stories([thr], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == ["national outlet, no watchlist or shared big-moment term"], dropped


def test_render_1447_a_headline_naming_the_company_is_the_park_its_lead_names(settings, tmp_path):
    """Dec 29, render 1447: NBC 5's "Six Flags to demolish X2 coaster amid reports of injuries and deaths" (filed under
    national-international, from NBCLosAngeles.com) waited as Arlington community news: its headline names only the company,
    and its lead names the park, Six Flags Magic Mountain in California. A headline that names the company is about the park its
    lead names; a lead that names Arlington's park, or names no park, leaves the headline local as it was."""
    from datetime import datetime, timezone
    from ftworthtv.filters import headline_company_is_another_park

    kws = settings.relevance["keywords"]
    title = "Six Flags to demolish X2 coaster amid reports of injuries and deaths"
    lead = ("Six Flags Magic Mountain in California will scrap its notorious X2 roller coaster as a result of multiple brain "
            "injury and death claims linked to the attraction, according to multiple news reports Tuesday. The Valencia theme "
            "park closed the coaster over the summer.")
    assert headline_company_is_another_park("six flags", title.lower(), lead.lower())
    assert relevance_score(_story(title, lead), kws) == 0
    # the company quoted later in the story is still the other park's owner
    assert relevance_score(_story(title, lead + " Six Flags said the ride will be removed this winter."), kws) == 0
    # Arlington's park in the story, or no park named at all, keeps the headline's "Six Flags" Arlington's
    assert relevance_score(_story("Six Flags to add new coaster in 2027", "Six Flags Over Texas in Arlington will add a new "
                                  "coaster next spring, the park said."), kws) >= 2
    assert relevance_score(_story("Six Flags to demolish X2 coaster", lead + " Six Flags Over Texas in Arlington has no plans "
                                  "to retire its rides."), kws) >= 2
    assert relevance_score(_story("Six Flags to raise season pass prices", "The theme park company said prices rise in March."),
                           kws) >= 2
    assert relevance_score(_story("Six Flags to close park early for the season"), kws) >= 2

    now = datetime(2026, 12, 30, 12, 12, tzinfo=timezone.utc)
    nbc = Story(id="a8d6a51840776ea6", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead,
                url="https://www.nbcdfw.com/news/national-international/six-flags-to-demolish-x2-coaster-amid-reports-of-"
                    "injuries-and-deaths/4122898/",
                published=datetime(2026, 12, 30, 1, 14, tzinfo=timezone.utc))
    kept, dropped = filter_stories([nbc], settings, State(tmp_path / "state.json"), now)
    assert not kept and dropped and dropped[0][0] is nbc, dropped


def test_render_1318_a_coach_named_by_his_dfw_suburb_is_that_suburb(settings, tmp_path):
    """Dec 26, render 1318: FOX 4's "Affidavit details claims that Garland boxing coach exploited teens' trust to sexually abuse
    them" was dropped as "not local enough (relevance 0 < 2)": Garland is also Merrick Garland and a Christmas garland, so it
    counted only after "in" or before "police", "man", "woman" and the like, and a coach named by his town did not count. A
    coach, a teacher or a pastor named by the DFW suburb he works in is that suburb; a university's coach (Temple's, Marshall's)
    is not a Texas town's, and Merrick Garland, a Christmas garland or Anthony Richardson is no suburb."""
    from datetime import datetime, timezone
    dfw = settings.relevance.get("dfw_keywords") or []
    texas = settings.relevance.get("texas_keywords") or []
    for title in ("Affidavit details claims that Garland boxing coach exploited teens' trust to sexually abuse them",
                  "Affidavit reveals details about sexual assault investigation of Garland youth boxing coach",
                  "Mesquite teacher arrested on charges of improper relationship with student",
                  "Allen football coach resigns after 12 seasons",
                  "McKinney youth pastor charged"):
        assert relevance_score(_story(title), dfw) >= 2, title
    for title in ("Merrick Garland criticizes Justice Department layoffs",
                  "Judy Garland family home sold",
                  "How to hang garland outside your home",
                  "Anthony Richardson coach says starter decision coming",
                  "Kyrie Irving coach says the guard's knee is improving"):
        assert relevance_score(_story(title), dfw) < 2, title
    for title in ("Temple basketball coach fired after three seasons", "Marshall football coach leaves for Power Four job"):
        assert relevance_score(_story(title), texas) == 0, title
    now = datetime(2026, 12, 26, 22, 42, tzinfo=timezone.utc)
    # the suburb rule on a coach's story of the same shape (Dec 27, render 1333: FOX 4's own story is a brand-safety matter,
    # its sexual abuse of teens a blocklist subject, and is dropped before the suburb is asked)
    s = Story(id="5e1c0a3d7b9f2468", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
              title="Affidavit details claims that Garland boxing coach stole thousands from youth program",
              summary="A Garland youth boxing coach is accused of taking thousands of dollars from the program he ran, according "
                      "to an arrest affidavit.",
              url="https://www.fox4news.com/news/garland-boxing-coach-affidavit-theft",
              published=datetime(2026, 12, 26, 20, 30, tzinfo=timezone.utc))
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "dfw" and kept[0].category == "crime", dropped
    fox4 = Story(id="d7d052c78ade6a19", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                 title="Affidavit details claims that Garland boxing coach exploited teens' trust to sexually abuse them",
                 summary="A newly obtained arrest affidavit is now shedding light on allegations of sexual abuse going back five "
                         "years involving a former coach at the Garland Police Boxing Gym.",
                 url="https://www.fox4news.com/news/affidavit-claims-garland-boxing-coach-took-advantage-teens-trust-sexually-abuse-them",
                 published=datetime(2026, 12, 26, 22, 13, tzinfo=timezone.utc))
    kept, dropped = filter_stories([fox4], settings, State(tmp_path / "state2.json"), now)
    assert not kept and dropped[0][1] == "blocklist: sexual abuse", dropped


def test_render_1319_a_traffic_stop_named_by_its_dfw_suburb_is_that_suburb(settings, tmp_path):
    """Dec 26, render 1319: NBC 5's "Woman shot after threatening police during Decatur traffic stop, police say" was dropped as
    "not local enough (relevance 1 < 2)" while CBS News Texas' account of the same shooting was DFW crime: Decatur counts only
    as a place ("in Decatur", "Decatur police"), and the headline named the traffic stop by the town, with "in Decatur" in the
    lead only. A traffic stop named by the DFW suburb it happened in is that suburb's; Merrick Garland's, Kyrie Irving's or
    Josh Allen's is not, nor one in another state's Decatur or on a Decatur Street."""
    from datetime import datetime, timezone
    dfw = settings.relevance.get("dfw_keywords") or []
    for title in ("Woman shot after threatening police during Decatur traffic stop, police say",
                  "Garland traffic stop leads to drug arrest",
                  "Mesquite traffic stops up 20 percent this year"):
        assert relevance_score(_story(title), dfw) >= 2, title
    for title in ("Merrick Garland traffic stop video", "Kyrie Irving traffic stop video surfaces",
                  "Josh Allen traffic stop", "Decatur, Ga. traffic stop ends in arrest",
                  "Traffic stop on Decatur Street ends in chase"):
        assert relevance_score(_story(title), dfw) < 2, title
    now = datetime(2026, 12, 26, 23, 12, tzinfo=timezone.utc)
    s = Story(id="nbc5-decatur-traffic-stop", source="NBC 5 DFW", source_kind="rss",
              title="Woman shot after threatening police during Decatur traffic stop, police say",
              summary="One person was shot during a traffic stop in Decatur early Saturday morning, according to the Decatur "
                      "Police Department.",
              url="https://www.nbcdfw.com/news/local/woman-shot-decatur-traffic-stop/",
              published=datetime(2026, 12, 26, 22, 46, tzinfo=timezone.utc))
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "dfw" and kept[0].category == "crime", dropped


def test_render_1325_an_outlets_county_tag_places_the_story(settings, tmp_path):
    """Dec 26, render 1325: WFAA's "Woman stabbed in forehead by another woman over DoorDash order, police say" was dropped as
    "not local enough (relevance 0 < 2)": neither the headline nor the feed's one sentence names a place, but the station's
    feed tags the item "tarrant-county". An outlet's own county tag counts as its headline naming the county: Tarrant County's
    is local, a Dallas or Collin County tag the DFW tier's, and a county outside the Metroplex (or no county tag) counts for
    nothing."""
    from ftworthtv.filters import tagged_counties
    local = settings.relevance.get("keywords") or []
    dfw = settings.relevance.get("dfw_keywords") or []

    def story(tags):
        return Story(id="6ad84382a13c4fdc", source="WFAA", source_kind="rss",
                     title="Woman stabbed in forehead by another woman over DoorDash order, police say",
                     summary="Police say the the victim asked the suspect for proof to pick up a DoorDash order, after which the "
                             "suspect reportedly stabbed her with a sharp object from her car.",
                     url="https://www.wfaa.com/article/news/local/tarrant-county/woman-stabbed-in-forehead-over-doordash-order-"
                         "police/287-6ad84382-a13c-4fdc-b5e6-d80bebb8e6c0",
                     published=datetime(2026, 12, 27, 1, 54, tzinfo=timezone.utc), extra={"feed_tags": list(tags)})

    tagged = ["tarrant-county", "news", "local", "crime"]
    assert tagged_counties(story(tagged)) == "tarrant county"
    assert tagged_counties(story(["Tarrant County"])) == "tarrant county"
    assert tagged_counties(story(["news", "local", "crime"])) == ""
    assert relevance_score(story(tagged), local) == 2
    assert relevance_score(story([]), local) == 0
    assert relevance_score(story(["dallas-county"]), local) == 0 and relevance_score(story(["dallas-county"]), dfw) == 2
    assert relevance_score(story(["collin-county"]), dfw) == 2
    assert relevance_score(story(["harris-county"]), local) == 0 and relevance_score(story(["harris-county"]), dfw) == 0
    now = datetime(2026, 12, 27, 2, 12, tzinfo=timezone.utc)
    kept, dropped = filter_stories([story(tagged)], settings, State(tmp_path / "a.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "local" and kept[0].category == "crime", dropped
    kept, dropped = filter_stories([story(["news", "local", "crime"])], settings, State(tmp_path / "b.json"), now)
    assert not kept and "not local enough" in dropped[0][1], dropped


def test_render_1424_a_stations_page_dateline_places_the_story(settings, tmp_path, monkeypatch):
    """Dec 29, render 1424: FOX 4's "Man walks into police station to confess after shooting family member on Christmas
    morning" was dropped as "not local enough (relevance 0 < 2)": neither the headline nor the feed's one sentence names a
    place, and FOX 4's feed files no county (WFAA's tag placed render 1325's story). The page opens "ARLINGTON, Texas -
    Officers arrested ...". A feed that sets read_datelines has the pages of its fresh items that name no place read for the
    dateline, and the filter counts the dateline's place as the headline's: Arlington is local, Garland the DFW tier's,
    Lubbock another metro's crime. Placed, the confession story goes as what it is, a crime from Christmas morning four days
    before; a same-day one is kept. An item that names its place is not read, nor an old one."""
    from datetime import timedelta
    from ftworthtv.filters import names_no_place
    from ftworthtv.sources import article, rss
    from ftworthtv.sources.article import dateline_place

    assert dateline_place("ARLINGTON, Texas - Officers arrested a 39-year-old man after he walked into ...") == "arlington"
    assert dateline_place("NORTH RICHLAND HILLS, Texas - A man was hurt ...") == "north richland hills"
    assert dateline_place("DALLAS - North Texas drivers ...") == "dallas"
    assert dateline_place("FORT WORTH, Texas \u2014 Police said ...") == "fort worth"
    assert dateline_place("FRISCO, Texas -- Dak Prescott said ...") == "frisco"
    assert dateline_place("ARLINGTON, Va. - A man was arrested ...") == ""          # another state's Arlington
    assert dateline_place("UPDATE - The road has reopened ...") == ""             # a newsroom's note, not a place
    assert dateline_place("Officers arrested a 39-year-old man ...") == ""
    assert dateline_place("A 39-year-old man - who police say ...") == ""

    now = datetime(2026, 12, 29, 16, 42, tzinfo=timezone.utc)
    lead = ("Officers arrested a 39-year-old man after he walked into a public safety center and confessed to shooting a "
            "family member on Christmas morning.")

    def story(sid="5e1c0a77d2b94f10", title="Man walks into police station to confess after shooting family member on "
              "Christmas morning", summary=lead, hours_old=0.8):
        return Story(id=sid, source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=summary,
                     url=f"https://www.fox4news.com/news/{sid}", published=now - timedelta(hours=hours_old))

    confess = story()
    assert names_no_place(confess, settings.relevance)
    assert not names_no_place(story(title="Arlington man walks into police station to confess after shooting family member"),
                              settings.relevance)
    kept, dropped = filter_stories([story()], settings, State(tmp_path / "a.json"), now)
    assert not kept and "not local enough" in dropped[0][1], dropped          # no dateline read: dropped as before

    reads = []

    def fake_fetch(url):
        reads.append(url)
        return {"title": confess.title, "description": lead,
                "summary": "ARLINGTON, Texas - " + lead + " Police responded to a reported shooting at an apartment complex "
                           "just before 8:30 a.m. on Friday, Dec. 25."}

    monkeypatch.setattr(article, "fetch_article", fake_fetch)
    named = story(sid="0b7d33e1a4c2f9e8", title="Fort Worth police search for driver in deadly hit-and-run")
    old = story(sid="9f3e2d1c0b4a5968", hours_old=40)
    assert rss.read_datelines([confess, named, old], settings, now, max_age=14) == 1
    assert reads == [confess.url] and confess.extra.get("dateline") == "arlington"
    assert "dateline" not in named.extra and "dateline" not in old.extra
    assert relevance_score(confess, settings.relevance.get("keywords") or []) == 2
    kept, dropped = filter_stories([confess], settings, State(tmp_path / "b.json"), now)
    # placed, the story is judged on its own merit: the shooting and the confession were on Christmas morning, four days
    # before FOX 4 posted it, so it goes as a days-old crime story, not as one from nowhere
    assert not kept and "days ago" in dropped[0][1] and "not local" not in dropped[0][1], dropped
    today = story(sid="3c4d5e6f7a8b9c0d", title="Man walks into police station to confess after shooting family member",
                  summary="Officers arrested a 39-year-old man after he walked into a public safety "
                  "center and confessed to shooting a family member, police said.")
    today.extra["dateline"] = "arlington"
    kept, dropped = filter_stories([today], settings, State(tmp_path / "d.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "local" and kept[0].category == "crime", dropped

    lubbock = story(sid="7a6b5c4d3e2f1a0b", title=today.title, summary=today.summary)
    lubbock.extra["dateline"] = "lubbock"
    kept, dropped = filter_stories([lubbock], settings, State(tmp_path / "c.json"), now)
    assert not kept and "other-metro crime" in dropped[0][1], dropped
    garland = story(sid="1a2b3c4d5e6f7a8b", title=today.title, summary=today.summary)
    garland.extra["dateline"] = "garland"
    assert relevance_score(garland, settings.relevance.get("keywords") or []) == 0
    assert relevance_score(garland, settings.relevance.get("dfw_keywords") or []) >= 2



def test_render_1425_a_traveler_stranded_abroad_told_again_is_the_posted_story(settings, tmp_path):
    """Dec 29, render 1425: FOX 4's YouTube "A Burleson woman is stranded in Havana after a U.S. strike." was scheduled for
    1:06 pm; FOX 4's own article on her, "North Texas woman stuck in Cuba after FAA halts flights following U.S. strike",
    waited for a picture retry, and no matcher saw one story in the two headlines."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import filter_stories, same_stranded_traveler
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    video_title = "A Burleson woman is stranded in Havana after a U.S. strike."
    article_title = "North Texas woman stuck in Cuba after FAA halts flights following U.S. strike"
    lead = ("American Airlines is among the airlines that canceled flights to and from Cuba due to Federal Aviation "
            "Administration (FAA) restrictions. The airline does not plan to resume flights until at least the new year.")
    assert same_stranded_traveler(article_title, lead, video_title)
    assert same_stranded_traveler(video_title, "", article_title)
    for other in ("Historian from UT-Arlington returned from Cuba days before strike",
                  "Cuban Americans in North Texas celebrate after US air strike",
                  "Cuban Americans in North Texas share mixed reactions to U.S. military strike on Cuba",
                  "Arlington woman stuck in Cuba after flights are canceled",           # another city's woman
                  "North Texas couple stranded in Cancun after flights are canceled",   # another country, another kind
                  "North Texas man stuck in Cuba after FAA halts flights"):             # another kind of traveler
        assert not same_stranded_traveler(other, "", video_title), other
    posted_at = datetime(2026, 12, 29, 19, 6, tzinfo=timezone.utc)
    video = Story(id="v1425", source="FOX 4 Dallas-Fort Worth", source_kind="video", title=video_title, summary="",
                  url="https://www.youtube.com/watch?v=example1425", published=posted_at - timedelta(hours=2),
                  extra={"channel": "FOX 4 Dallas-Fort Worth", "scope": "local"})
    article = Story(id="a1425", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=article_title, summary=lead,
                    url="https://www.fox4news.com/news/north-texas-woman-stuck-cuba-after-faa-halts-flights-following-u-s-strike",
                    published=posted_at - timedelta(hours=16), extra={"scope": "dfw"})
    now = posted_at + timedelta(minutes=40)
    kept, dropped = filter_stories([article], settings, State(tmp_path / "alone.json"), now)
    assert [s.id for s in kept] == ["a1425"], dropped
    state = State(tmp_path / "state.json")
    state.record(PostDraft(story=video, copy=PostCopy(category="other", headline=video_title, caption="WATCH: " + video_title,
                                                      first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), posted_at, "2026-12-29")
    kept, dropped = filter_stories([article], settings, state, now)
    assert not kept and dropped[0][1].startswith("same story already posted"), dropped

def test_render_1328_a_projected_draft_pick_is_a_player_not_a_projection(settings, tmp_path):
    """Dec 26, render 1328: ESPN's "Iowa OL Pieper, a projected 1st-round pick, DB Lutmer to return next season" was dropped as
    "a what-if sports piece (scenarios, projections)": the bare word "projected" made it one. A projected first-round pick is a
    player, and late December is when TCU's and SMU's players announce that they return or declare for the draft. A projection
    piece still reads as one: "projected to land", "projected draft order", "bowl projections"."""
    from ftworthtv.filters import hypothetical_sports
    assert not hypothetical_sports("Iowa OL Pieper, a projected 1st-round pick, DB Lutmer to return next season")
    assert not hypothetical_sports("TCU's leading receiver, a projected second-round pick, returns for his senior season")
    assert not hypothetical_sports("Projected first-rounder declares for NFL draft after Frogs' bowl win")
    assert not hypothetical_sports("SMU's star, a projected top-10 pick, enters the NFL draft")
    assert not hypothetical_sports("Projected No. 3 overall pick skips bowl game to prepare for the draft")
    assert hypothetical_sports("Cowboys projected to land No. 18 pick after loss to Jaguars")
    assert hypothetical_sports("Projected 2027 draft order: Where the Cowboys pick")
    assert hypothetical_sports("Bowl projections: Where TCU lands after its final regular-season game")
    assert hypothetical_sports("Projected picks for every Week 17 game")
    assert hypothetical_sports("Projected starting lineups for Sunday's games")

    now = datetime(2026, 12, 27, 3, 15, tzinfo=timezone.utc)
    returning = Story(id="d1a2b3c4e5f60718", source="CBS News Texas", source_kind="rss",
                      title="TCU's leading receiver, a projected second-round pick, returns for his senior season",
                      summary="TCU's leading receiver said Saturday that he will return to Fort Worth for his senior season "
                              "instead of entering the NFL draft.",
                      url="https://www.cbsnews.com/texas/news/tcu-leading-receiver-returns-senior-season/",
                      published=datetime(2026, 12, 27, 2, 0, tzinfo=timezone.utc))
    kept, dropped = filter_stories([returning], settings, State(tmp_path / "a.json"), now)
    assert len(kept) == 1 and kept[0].category == "sports" and kept[0].extra.get("scope") == "local", dropped


def test_render_1330_an_incident_named_by_its_dfw_suburb_is_that_suburb(settings, tmp_path):
    """Dec 26, render 1330: NBC 5's "Five years after deadly Garland shooting, a mother still waits for justice" ("... three
    teenage boys were shot and killed inside a Garland convenience store") was dropped as "not local enough (relevance 0 < 2)"
    while WFAA's account of the same killings was DFW crime. A shooting, a crash or a robbery named by the DFW suburb it
    happened in is that suburb's, and so is a store, a home or an apartment there; a player's shooting ("Darius Garland
    shooting slump"), a Christmas garland at home and a family's home ("the Richardson home") are not."""
    from datetime import datetime, timezone
    dfw = settings.relevance.get("dfw_keywords") or []
    for title in ("Five years after deadly Garland shooting, a mother still waits for justice",
                  "Garland triple homicide suspect still at large",
                  "Teen killed in a McKinney crash on Christmas night",
                  "Fire damages an Irving apartment complex",
                  "Families remember victims three years after Allen mall shooting",
                  "Clerk hurt in robbery at a Richardson convenience store",
                  "Man found dead inside a Mesquite home",
                  "Police identify driver in fatal Denton crash"):
        assert relevance_score(_story(title), dfw) >= 2, title
    for title in ("Darius Garland shooting slump continues as Cavaliers fall",
                  "Ray Allen shooting record falls to Curry",
                  "Kyrie Irving shooting woes continue in loss",
                  "Merrick Garland shooting investigation update",
                  "Christmas garland home decor ideas for 2026",
                  "Make a garland home decor craft with kids",
                  "Police called to the Richardson home after dispute",
                  "Josh Allen crash course in playoff football",
                  "Allen fires 4 TD passes, Bills edge Bears, win AFC East",
                  "Allen chases franchise record in finale",
                  "Garland crashes the lane for a late layup"):
        assert relevance_score(_story(title), dfw) < 2, title
    now = datetime(2026, 12, 27, 4, 14, tzinfo=timezone.utc)
    s = Story(id="nbc5-garland-five-years", source="NBC 5 DFW", source_kind="rss",
              title="Five years after deadly Garland shooting, a mother still waits for justice",
              summary="Five years after three teenage boys were shot and killed inside a Garland convenience store, the "
                      "suspected shooter remains at large, and a mother is still waiting for justice.",
              url="https://www.nbcdfw.com/news/local/five-years-after-deadly-garland-shooting-a-mother-still-waits-for-justice/"
                  "4122023/",
              published=datetime(2026, 12, 27, 3, 1, tzinfo=timezone.utc), extra={"feed_tags": ["post"]})
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "dfw" and kept[0].category == "crime", dropped


def test_render_1331_two_outlets_marking_one_anniversary_are_one_story(settings, tmp_path):
    """Dec 26, render 1331: NBC 5's "Five years after deadly Garland shooting, a mother still waits for justice" and WFAA's "Five
    years later, Garland triple homicide suspect still at large" were both held by the day's crime cap for the next morning.
    Their headlines share two content words, under same_story's four, so once one went out the other would have followed it
    onto the page. Two headlines marking the same anniversary of a killing in the same city, within two days, are one story;
    another anniversary, another city or another kind of case is not."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import _anniversary_years, same_anniversary
    from ftworthtv.models import PostCopy, PostDraft, PublishResult
    nbc = "Five years after deadly Garland shooting, a mother still waits for justice"
    wfaa = "Five years later, Garland triple homicide suspect still at large"
    fox = "Garland triple homicide suspect remains at large nearly 5 years after gas station shooting"
    lead = ("Five years after three teenage boys were shot and killed inside a Garland convenience store, the suspected shooter "
            "remains at large, and a mother is still waiting for justice.")
    assert same_anniversary(nbc, lead, wfaa) and same_anniversary(wfaa, "", nbc) and same_anniversary(fox, "", nbc)
    assert not same_anniversary("Four years after deadly Garland shooting, a family still waits for answers", "", wfaa)
    assert not same_anniversary("Five years after deadly Mesquite shooting, a mother still waits for justice", "", wfaa)
    assert not same_anniversary("Five years after deadly Garland crash, a family pushes for a traffic signal", "", nbc)
    assert not same_anniversary("Five years after it opened, a Garland bakery doubles in size", "", nbc)
    assert not same_anniversary("Garland triple homicide suspect still at large", "", nbc)        # no anniversary in it
    assert _anniversary_years("She disappeared on Christmas Eve in 1999. Twenty-seven years later, she's still missing") == 27
    assert _anniversary_years("A year after the crash") == 1 and _anniversary_years("fifth anniversary of the fire") == 5
    assert _anniversary_years("Year after year, the parade returns") == 0
    stories = {
        "nbc": Story(id="nbc5-garland-five-years", source="NBC 5 DFW", source_kind="rss", title=nbc, summary=lead,
                     url="https://www.nbcdfw.com/news/local/five-years-after-deadly-garland-shooting-a-mother-still-waits-for-"
                         "justice/4122023/",
                     published=datetime(2026, 12, 27, 3, 1, tzinfo=timezone.utc), extra={"feed_tags": ["post"]}),
        "wfaa": Story(id="wfaa-garland-five-years", source="WFAA", source_kind="rss", title=wfaa, summary="",
                      url="https://www.wfaa.com/article/news/local/dallas-county/years-later-garland-triple-homicide-suspect-"
                          "still-at-large/287-a28bf5be-4ad3-40dd-9c79-f3383b701a49",
                      published=datetime(2026, 12, 27, 3, 58, tzinfo=timezone.utc),
                      extra={"feed_tags": ["dallas-county", "news", "local", "crime"]}),
    }
    posted_at = datetime(2026, 12, 27, 12, 30, tzinfo=timezone.utc)              # 6:30 am the next morning
    day = posted_at.astimezone(settings.tz).date().isoformat()
    for first, second in (("wfaa", "nbc"), ("nbc", "wfaa")):
        fresh = State(tmp_path / f"fresh-{second}.json")
        kept, dropped = filter_stories([stories[second]], settings, fresh, posted_at + timedelta(minutes=42))
        assert len(kept) == 1 and kept[0].category == "crime", (second, dropped)       # alone, each account is news
        state = State(tmp_path / f"state-{first}.json")
        state.record(PostDraft(story=stories[first], copy=PostCopy(category="crime", headline="h", caption="c", first_comment=""),
                               writer="template"), PublishResult(ok=True, publisher="dryrun", post_id="1"), posted_at, day)
        kept, dropped = filter_stories([stories[second]], settings, state, posted_at + timedelta(minutes=42))
        assert not kept and dropped[0][1].startswith("same story already posted"), (first, dropped)


def test_render_1333_the_blocklist_reaches_the_verb_forms_of_sexual_assault_and_abuse(settings):
    # Dec 27, render 1333: FOX 4's "Affidavit details claims that Garland boxing coach exploited teens' trust to sexually abuse
    # them" reached the writer, and Dec 18's "Fort Worth sex offender gets life in prison for sexually assaulting girl" was
    # posted: a whole-word term reaches its plural, never its verb forms, so "sexual assault" missed both
    terms = settings.relevance["blocklist"]              # the live list in config/sources.yaml
    fox4 = "Affidavit details claims that Garland boxing coach exploited teens' trust to sexually abuse them"
    lead = ("A newly obtained arrest affidavit is now shedding light on allegations of sexual abuse going back five years "
            "involving a former coach at the Garland Police Boxing Gym.")
    assert blocked(_story(fox4, lead), terms) == "sexual abuse"
    assert blocked(_story(fox4), terms) == "sexually abuse"
    assert blocked(_story("Former youth boxing coach arrested", lead), terms) == "sexual abuse"
    assert blocked(_story("Fort Worth sex offender gets life in prison for sexually assaulting girl, prosecutors say"),
                   terms) == "sexually assaulting"
    assert blocked(_story("North Texas man sentenced to life for sexually abusing multiple children"), terms) == "sexually abusing"
    assert blocked(_story("Singer reveals he was sexually abused as a child"), terms) == "sexually abused"
    assert blocked(_story("Man charged with indecency with a child after incident at restaurant"), terms) == \
        "indecency with a child"
    assert blocked(_story("Coach accused of molesting players"), terms) == "molesting"
    assert blocked(_story("Man accused of raping woman in parking lot"), terms) == "raping"
    # abuse that is not sexual, and words that only share letters, are no blocklist matter
    assert blocked(_story("1-year-old boy found dead in backpack at Dallas park; 20-year-old man charged with abuse"), terms) is None
    assert blocked(_story("Texas could make it much harder for teachers who abuse students to avoid prison time"), terms) is None
    assert blocked(_story("Abused dogs rescued from Fort Worth home"), terms) is None
    assert blocked(_story("Fort Worth adds sexual harassment training for city staff"), terms) is None
    # every brand-safety term asked of the article's lead is a blocklist term as well
    assert set(settings.relevance["lead_blocklist"]) <= set(terms)


def test_render_1487_an_inappropriate_relationship_with_a_student_is_a_brand_safety_drop(settings, tmp_path):
    """Dec 31, render 1487: WFAA's "Former North Texas teacher arrested, accused of having an inappropriate relationship with a
    student" reached the writer as a crime text card. The words are Texas news's name for an educator's sexual misconduct with a
    student (the "improper relationship between educator and student" charge), the sexual abuse the blocklist keeps out, and no
    single blocklist word names it. They are asked of the headline, the teaser and the article's lead; a relationship between
    adults, sexual conduct with no minor named and a teacher's ties with students are no such story."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import child_misconduct_term, lead_blocked
    terms = settings.relevance["blocklist"]
    wfaa = "Former North Texas teacher arrested, accused of having an inappropriate relationship with a student"
    teaser = ("North Richland Hills Police launched an investigation in October. They say the former teacher worked at a high "
              "school.")
    assert blocked(_story(wfaa, teaser), terms) == "inappropriate relationship with a student"
    for title, words in [
        ("Teacher accused of improper relationship with student", "improper relationship with student"),
        ("Coach charged with improper relationship between educator and student",
         "improper relationship between educator and student"),
        ("Former band director accused of inappropriate relationships with students",
         "inappropriate relationships with students"),
        ("Teacher arrested on suspicion of sexual relationship with a 16-year-old", "sexual relationship with a 16-year-old"),
        ("Man accused of sexual contact with a child at daycare", "sexual contact with a child"),
        ("Coach accused of having sex with a high school student", "having sex with a high school student"),
        ("Substitute teacher charged with online solicitation of a minor", "online solicitation of a minor"),
        ("Former coach accused of an inappropriate relationship with one of his students",
         "inappropriate relationship with one of his students"),
        ("Teacher placed on leave over alleged improper teacher-student relationship", "improper teacher-student relationship"),
        ("Aide accused of inappropriately touching students at elementary school", "inappropriately touching students"),
        ("Youth pastor arrested for sexual conduct with a minor", "sexual conduct with a minor"),
    ]:
        assert child_misconduct_term(title) == words, title
        assert blocked(_story(title), terms) == words, title
    # adults, no minor named, a teacher's ties with students, and contact with families are no such story
    for title in ["Dallas police fire one officer after arrest, another over harassment and on-duty sexual conduct",
                  "City manager resigns after inappropriate relationship with a staffer",
                  "Mayor's improper relationship with a vendor under review",
                  "Teacher of the year shares her relationship with students",
                  "Accused of having sex with a 25-year-old coworker",
                  "Students build inappropriate-content filter for school laptops",
                  "FWISD boosts contact with students' families",
                  "Fort Worth adds sexual harassment training for city staff"]:
        assert child_misconduct_term(title) is None, title
        assert blocked(_story(title), terms) is None, title
    # a teaser that keeps it back and a lead that says it: the lead check catches it
    lead = ("A former North Richland Hills teacher was arrested Wednesday. Police said she had an inappropriate relationship "
            "with a student.")
    assert lead_blocked(_story("Former North Texas teacher arrested", lead), settings.relevance["lead_blocklist"]) == \
        "inappropriate relationship with a student"
    assert lead_blocked(_story("Former North Texas teacher honored", "She taught for 30 years."),
                        settings.relevance["lead_blocklist"]) is None
    now = datetime(2026, 12, 31, 17, 42, tzinfo=timezone.utc)
    story = Story(id="9c95d72cd50bf3cb", source="WFAA", source_kind="rss", title=wfaa, summary=teaser,
                  url="https://www.wfaa.com/article/news/crime/former-north-texas-teacher-under-investigation/287-1",
                  published=now - timedelta(minutes=22), extra={"feed_tags": ["crime", "news", "tarrant-county", "local"]})
    kept, dropped = filter_stories([story], settings, State(tmp_path / "state.json"), now)
    assert not kept
    assert [why for _, why in dropped] == ["blocklist: inappropriate relationship with a student"]


def test_render_1371_a_persons_milestone_told_again_days_later_is_a_repeat(settings, tmp_path):
    """Dec 27, render 1371: NBC 5's "Brad Sham in elite company, calls 1,000th Dallas Cowboys game" (the Dallas Morning News's
    preview: he "will call his 1,000th NFL game Sunday") was drafted as that game was ending, five days after WFAA Sports' "The
    voice behind it: Brad Sham's 1,000-game journey" went out, and every repeat check looked back two days. The same person and
    the same milestone number are one piece of news for two weeks; another person, another number or a team's count is not."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import MILESTONE_REPEAT_HOURS, _milestones, same_milestone
    from ftworthtv.models import PostCopy, PostDraft, PublishResult
    wfaa = "The voice behind it: Brad Sham's 1,000-game journey"
    nbc = "Brad Sham in elite company, calls 1,000th Dallas Cowboys game"
    lead = ("After 48 years as the Cowboys' voice, Brad Sham will call his 1,000th NFL game Sunday. See why it's so rare. On "
            "Sunday, Brad Sham will reach a milestone he didn't think was possible.")
    assert same_milestone(nbc, lead, wfaa) and same_milestone(wfaa, "", nbc)
    assert _milestones(nbc) == {1000} and _milestones(wfaa) == {1000}
    assert _milestones("Coach Dana Reyes reaches 500 career wins") == {500}
    assert _milestones("Pat Lee earns 100th win as Stars coach") == {100}
    assert _milestones("Rangers' 2026 games move to a new TV home") == set()           # a year is not a count
    assert _milestones("Stars win 5th straight game") == set()                           # a streak, not a milestone
    assert not same_milestone("Merrill Reese calls 1,000th Philadelphia Eagles game", "", wfaa)   # another person
    assert not same_milestone("Brad Sham calls 1,100th Dallas Cowboys game", "", wfaa)           # another milestone
    assert not same_milestone("Dallas Cowboys play their 1,000th game", "", wfaa)               # a team's count, no person
    assert MILESTONE_REPEAT_HOURS >= 10 * 24
    story = Story(id="nbc5-sham-1000th", source="NBC 5 DFW", source_kind="rss", title=nbc, summary=lead,
                  url="https://www.nbcdfw.com/news/sports/brad-sham-in-elite-company-calls-1000th-dallas-cowboys-game/4122100/",
                  published=datetime(2026, 12, 28, 3, 42, tzinfo=timezone.utc), extra={"feed_tags": ["post"]})
    now = datetime(2026, 12, 28, 4, 12, tzinfo=timezone.utc)
    kept, dropped = filter_stories([story], settings, State(tmp_path / "fresh.json"), now)
    assert len(kept) == 1, dropped                                                      # alone, the milestone is news
    posted_at = now - timedelta(days=5, hours=15)                                        # Dec 22, 7:20 am
    first = Story(id="wfaa-sham-journey", source="WFAA Sports", source_kind="rss", title=wfaa, summary="",
                  url="https://www.wfaa.com/article/sports/nfl/cowboys/brad-sham-1000-game-journey/287-1",
                  published=posted_at - timedelta(hours=2))
    state = State(tmp_path / "state.json")
    state.record(PostDraft(story=first, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""),
                           writer="template"), PublishResult(ok=True, publisher="dryrun", post_id="1"), posted_at,
                 posted_at.astimezone(settings.tz).date().isoformat())
    kept, dropped = filter_stories([story], settings, state, now)
    assert not kept and dropped[0][1].startswith("a person's milestone already posted: The voice behind it"), dropped


def test_render_1411_a_theft_the_holiday_dates_and_another_metros_protest_in_a_national_section(settings, tmp_path):
    """Dec 28, render 1411: KHOU's "Houston Heights families warn of keyless car thefts after SUVs stolen days before Christmas"
    was dropped as "dated for a day that has passed" (its "warn" read as a warning set ahead of the holiday; the holiday dates
    the thefts), and KVUE's "Austin protesters react to US airstrikes in Cuba as others celebrate military action", filed under
    nation-world, as "a station's national-news story with no Texas place in its headline" (Austin is one). Both stay
    dropped, as other metros' news."""
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import holiday_dates_a_deed, stale_dated_title
    tz = ZoneInfo("America/Chicago")
    after = datetime(2026, 12, 28, 22, 15, tzinfo=tz)
    heights = "Houston Heights families warn of keyless car thefts after SUVs stolen days before Christmas"
    assert holiday_dates_a_deed(heights) and not stale_dated_title(heights, after)
    assert not stale_dated_title("Fort Worth police warn drivers after trucks stolen two days before Christmas", after)
    assert not stale_dated_title("Neighbors warn others after packages swiped just before Christmas", after)
    # a warning set ahead of the holiday still goes stale with it
    assert stale_dated_title("Police warn of package thefts ahead of Christmas", after)
    assert stale_dated_title("Police warn shoppers to guard their packages before Christmas", after)

    now = datetime(2026, 12, 29, 4, 15, tzinfo=timezone.utc)
    khou = Story(id="khou", source="KHOU 11 Houston", source_kind="rss", title=heights,
                 summary="Two SUVs were stolen within 24 hours in Houston Heights, prompting their owners to warn drivers about "
                         "potential vulnerabilities in keyless entry systems.",
                 url="https://www.khou.com/article/news/local/suv-keyless-car-thefts-houston-heights/"
                     "285-95cd9da1-dc40-4f98-b9a7-2397feb78a01",
                 published=datetime(2026, 12, 29, 3, 57, tzinfo=timezone.utc), weight=0.6,
                 extra={"feed_tags": ["local", "news", "home"]})
    kvue = Story(id="kvue", source="KVUE Austin", source_kind="rss",
                 title="Austin protesters react to US airstrikes in Cuba as others celebrate military action",
                 summary="A group of Austinites gathered at the Texas Capitol on Monday evening to protest the strikes on Cuba.",
                 url="https://www.kvue.com/article/news/nation-world/austin-protest-cuban-airstrikes/"
                     "269-ad751fea-5c42-42c6-a58b-c6504612172d",
                 published=datetime(2026, 12, 29, 4, 3, tzinfo=timezone.utc), weight=0.6,
                 extra={"feed_tags": ["nation-world", "news", "protests", "local", "politics", "home"]})
    nowhere = Story(id="kvue2", source="KVUE Austin", source_kind="rss",
                    title="Cuban Americans mark US strikes on Cuba with a mix of celebration and concern",
                    summary="Across the country, Cuban Americans gathered after the strikes.",
                    url="https://www.kvue.com/article/news/nation-world/cuban-americans-mark-us-strikes/"
                        "269-0b6f0e5e-2c1d-4a8e-9f3b-5d1e2a7c9b10",
                    published=datetime(2026, 12, 29, 3, 40, tzinfo=timezone.utc), weight=0.6,
                    extra={"feed_tags": ["nation-world", "news"]})
    kept, dropped = filter_stories([khou, kvue, nowhere], settings, State(tmp_path / "s.json"), now)
    reasons = {s.id: r for s, r in dropped}
    assert not kept, kept
    assert reasons == {"khou": "other-metro crime, not statewide", "kvue": "another metro's local story",
                       "kvue2": "a station's national-news story with no Texas place in its headline"}, reasons


def test_render_1442_the_states_us_senators_are_texas_news_by_name(settings, tmp_path):
    """Dec 29, render 1442: the Texas Tribune's "James Talarico to serve on Senate committees addressing ICE, military and
    banking policy" (carried by KXAN and WFAA) and CBS News Texas's "Here's when James Talarico will be sworn in as a U.S.
    Senator" were dropped as "not local enough (relevance 0 < 2)": the headline names the state's senator-elect and no Texas
    word, and the teaser says "The Texas Democrat" (one point of the two the Texas tier asks) or names no place at all. The
    state's US senators are Texas news by name, as its governor is; a national outlet's story about one still needs a Texas
    place in its headline, and another state's senator is no keyword's. The CBS headline named no politics word either
    ("senate" is not "senator") and was filed as other: a senator is the politics desk's, the Ottawa Senators the sports desk's."""
    from datetime import datetime, timezone
    now = datetime(2026, 12, 30, 0, 12, tzinfo=timezone.utc)
    committees = "James Talarico to serve on Senate committees addressing ICE, military and banking policy"
    dek = ("The Texas Democrat could have roles in addressing border security, immigration enforcement and the federal "
           "interrogation of Jensen Huang and chip export policy.")

    def story(sid, source, title, summary, url, extra):
        return Story(id=sid, source=source, source_kind="rss", title=title, summary=summary, url=url,
                     published=datetime(2026, 12, 29, 23, 39, tzinfo=timezone.utc), weight=0.6, extra=dict(extra))

    def stories():
        return [
            story("tt", "The Texas Tribune", committees, dek,
                  "https://feeds.texastribune.org/link/16799/17578511/texas-james-talarico-senate-committee-assignments",
                  {"feed_tags": ["Congress", "Politics", "State Government", "James Talarico"]}),
            story("kxan", "KXAN Austin", committees, dek,
                  "https://www.kxan.com/news/texas/james-talarico-to-serve-on-senate-committees-addressing-ice-military-and-"
                  "banking-policy/", {"feed_tags": ["Texas", "Local", "National News", "News", "Top Stories"]}),
            story("wfaa", "WFAA", committees, dek,
                  "https://www.wfaa.com/article/news/politics/national-politics/james-talarico-serve-senate-committees-"
                  "addressing-ice-military-banking-policy/287-a146a90d-c26e-4112-b3aa-8e9a43c0ec98",
                  {"feed_tags": ["national-politics", "news", "politics", "texas", "local", "texas-news", "state"]}),
            story("cbs", "CBS News Texas", "Here's when James Talarico will be sworn in as a U.S. Senator",
                  "The Democratic former educator flipped a seat that had long been held by Republicans.",
                  "https://www.cbsnews.com/texas/news/james-talarico-senator-swearing-in-12-29-2026/",
                  {"feed_tags": ["Local News", "Politics"]}),
        ]

    for s in stories():
        kept, dropped = filter_stories([s], settings, State(tmp_path / f"{s.id}.json"), now)
        assert [(k.extra.get("scope"), k.category) for k in kept] == [("texas", "politics")], (s.id, dropped)
    # the cause: without the senators' names the Texas tier reads one "Texas" in a teaser, or none
    texas = settings.relevance["texas_keywords"]
    assert {"ted cruz", "cornyn", "talarico"} <= set(texas)
    settings.relevance["texas_keywords"] = [k for k in texas if k not in ("ted cruz", "cornyn", "talarico")]
    try:
        for s in stories():
            kept, dropped = filter_stories([s], settings, State(tmp_path / f"without-{s.id}.json"), now)
            assert not kept and [r for _, r in dropped] == ["not local enough (relevance 0 < 2)"], (s.id, dropped)
    finally:
        settings.relevance["texas_keywords"] = texas
    # the senior senator and the outgoing one are the state's news by name too
    for title in ("Ted Cruz files bill to block federal rules on gas stoves",
                  "Cornyn delivers farewell speech on the Senate floor after 24 years",
                  "Sen.-elect Talarico names his chief of staff"):
        assert relevance_score(_story(title), texas) >= 2, title
    # a name's other bearers and another state's senator are no keyword's
    for title in ("Penélope Cruz joins the cast of a new thriller", "Cruz Azul wins the Liga MX final",
                  "Santa Cruz County beaches close after storm", "Raphael Warnock to serve on Senate committees on banking"):
        assert relevance_score(_story(title), texas) < 2, title
    warnock = story("kxan2", "KXAN Austin", "Raphael Warnock to serve on Senate committees addressing banking policy",
                    "The Georgia Democrat could have a role in addressing chip export policy.",
                    "https://www.kxan.com/news/politics/raphael-warnock-senate-committees/", {"feed_tags": ["Politics"]})
    kept, dropped = filter_stories([warnock], settings, State(tmp_path / "warnock.json"), now)
    assert not kept and [r for _, r in dropped] == ["not local enough (relevance 0 < 2)"], dropped
    # a national outlet's story about the state's senator still needs a Texas place in its headline
    verge = story("verge", "The Verge", "Ted Cruz's AI moratorium is back in the Senate's must-pass bill",
                  "The senator wants to stop states from regulating artificial intelligence for a decade.",
                  "https://www.theverge.com/policy/ted-cruz-ai-moratorium-senate-bill", {"national": True})
    kept, dropped = filter_stories([verge], settings, State(tmp_path / "verge.json"), now)
    assert not kept and [r for _, r in dropped] == ["national outlet, no watchlist or shared big-moment term"], dropped
    # a senator is the politics desk's; the Ottawa Senators stay the sports desk's
    assert infer_category(_story("Here's when James Talarico will be sworn in as a U.S. Senator")) == "politics"
    assert infer_category(_story("Former state senator dies at 80", "He served Tarrant County for two decades.")) == "politics"
    assert infer_category(_story("Stars host Senators in Ottawa on Tuesday night",
                                 "Dallas looks to extend its win streak against Ottawa.")) == "sports"
    assert infer_category(_story("Senators rally late to beat Stars 4-3 in overtime")) == "sports"


def test_render_1443_a_stations_video_of_an_old_crash_and_this_weeks_holiday(settings, tmp_path):
    """Dec 29, render 1443: NBC 5's article "Car crashes into Fort Worth home a day after family gathered for Christmas" was
    dropped as a traffic story from the day after Christmas, days ago, but the station's YouTube "Car crashes into Fort Worth
    home day after Christmas" waited behind the traffic cap for the next day: a video was never read for its date, and "day
    after Christmas" with no "the" was no date. And a holiday not yet come this year was read as last year's even a few days
    ahead of it: on Dec 29, a warning against shooting guns "on New Year's Eve" read as a shooting on Dec 31 a year ago."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import stale_happening
    central = ZoneInfo("America/Chicago")
    tuesday = datetime(2026, 12, 29, 18, 42, tzinfo=central)
    title = "Car crashes into Fort Worth home day after Christmas | NBC DFW"
    lead = ("Imagine celebrating Christmas with your family, only for a car to crash into that same room the very next day. "
            "That's what happened to one Fort Worth couple.")
    assert stale_happening(title, lead, tuesday) == "the day after Christmas"
    assert stale_happening("Car crashes into Fort Worth home a day after Christmas", "", tuesday) == "the day after Christmas"
    assert stale_happening("Car crashes into Fort Worth home the day after Christmas", "", tuesday) == "the day after Christmas"
    assert not stale_happening(title, lead, datetime(2026, 12, 27, 9, 0, tzinfo=central))         # the next day
    assert not stale_happening("Crashes rise every day after Christmas, insurers say", "", tuesday)  # no date
    # this week's holiday, still ahead, is this year's: a warning, not a happening
    for warning in ("Fort Worth police warn against shooting guns on New Year's Eve",
                    "Fireworks spark fires on New Year's Eve every year, Fort Worth firefighters say",
                    "DWI crashes spike over New Year's, police say"):
        assert not stale_happening(warning, "", tuesday), warning
    assert not stale_happening("Police warn of crashes on Christmas Day", "", datetime(2026, 12, 20, 9, 0, tzinfo=central))
    # a holiday gone is still gone, and a holiday months ahead is still last year's
    assert stale_happening("Man killed in crash on Christmas Day in Fort Worth", "", tuesday) == "on Christmas"
    assert stale_happening("Man shot on New Year's Eve in east Fort Worth", "",
                           datetime(2027, 1, 3, 9, 0, tzinfo=central)) == "on New Year's Eve"
    assert not stale_happening("Man shot on New Year's Eve in east Fort Worth", "", datetime(2027, 1, 1, 9, 0, tzinfo=central))
    assert stale_happening("Fire on Halloween night destroys Fort Worth home", "",
                           datetime(2027, 7, 1, 9, 0, tzinfo=central)) == "on Halloween"
    # the filter reads a station's video as it reads its article
    now = datetime(2026, 12, 30, 0, 43, tzinfo=timezone.utc)
    video = Story(id="aa084cc522d14b12", source="NBC 5 DFW", source_kind="video", title=title, summary=lead,
                  url="https://www.youtube.com/watch?v=IO40rofHCzo", extra={"scope": "local"},
                  published=datetime(2026, 12, 30, 0, 22, tzinfo=timezone.utc))
    kept, dropped = filter_stories([video], settings, State(tmp_path / "video.json"), now)
    assert not kept and [r for _, r in dropped] == ["a traffic story from the day after Christmas, days ago"], dropped
    # the same report's tally of the year names no day gone, and stays
    tally = Story(id="707dee41954dd7e0", source="NBC 5 DFW", source_kind="video",
                  title="Fort Worth firefighters respond to about 145 crashes into structures this year | NBC DFW",
                  summary="The Fort Worth Fire Department reported about 145 calls involving vehicles crashing into structures "
                          "across its service area this year.",
                  url="https://www.youtube.com/watch?v=T8qkbvEYbxk", extra={"scope": "local"},
                  published=datetime(2026, 12, 30, 0, 24, tzinfo=timezone.utc))
    kept, dropped = filter_stories([tally], settings, State(tmp_path / "tally.json"), now)
    assert [k.id for k in kept] == ["707dee41954dd7e0"], dropped
    # a warning ahead of this week's holiday is news today
    warning = Story(id="w1", source="WFAA", source_kind="rss",
                    title="Fort Worth police warn against shooting guns on New Year's Eve",
                    summary="Police say anyone caught firing a gun into the air on New Year's Eve could face charges.",
                    url="https://www.wfaa.com/article/news/local/fort-worth-police-warn-celebratory-gunfire/287-1",
                    extra={"scope": "local"}, published=now - timedelta(hours=1))
    kept, dropped = filter_stories([warning], settings, State(tmp_path / "warning.json"), now)
    assert not any("days ago" in r for _, r in dropped), dropped


def test_render_1440_a_fantasy_league_preview_is_advice_not_news(settings, tmp_path):
    """Dec 29, render 1440: CBS Sports' "Fantasy football Week 17 wide receiver preview: Malik Nabers could break the slate vs.
    Dallas with Jameis" waited on the day's sports cap and was kept for the next day as Cowboys news. A fantasy league's preview,
    rankings or projections, or anything filed under a sports site's fantasy desk, is advice for its players, as daily-fantasy
    picks are; a story about a fantasy league (a fight, a lawsuit) and a team's own week preview stay news."""
    from datetime import datetime, timezone
    from ftworthtv.filters import betting_promo

    title = "Fantasy football Week 17 wide receiver preview: Malik Nabers could break the slate vs. Dallas with Jameis"
    for t in (title, "Fantasy Football Week 17 rankings: CeeDee Lamb a top-10 play", "Week 17 fantasy football running back rankings",
              "Fantasy football Week 17: Five sleepers to start", "Fantasy football mock draft 2027: Cowboys receivers go early",
              "Fantasy football Week 16 recap: Cowboys' offense carries managers"):
        assert betting_promo(t), t
    assert betting_promo("Cowboys' CeeDee Lamb: Expected to play Sunday", "",
                         "https://www.cbssports.com/fantasy/football/news/cowboys-ceedee-lamb-expected-to-play-sunday/")
    for t in ("Man charged after fight over fantasy football league turns violent, police say",
              "DraftKings sued by California for offering daily fantasy sports contests",
              "Cowboys Week 17 preview: What to watch against the Giants"):
        assert not betting_promo(t), t
    assert not betting_promo("Cowboys' CeeDee Lamb expected to play Sunday", "",
                             "https://www.cbssports.com/nfl/news/cowboys-ceedee-lamb-expected-to-play-sunday/")

    now = datetime(2026, 12, 30, 12, 12, tzinfo=timezone.utc)
    cbs = Story(id="48d0dbc6d9b92830", source="CBS Sports", source_kind="rss", title=title,
                summary="The Giants visit Dallas with a backup quarterback, and the wide receivers on both sides could feast.",
                url="https://www.cbssports.com/fantasy/football/news/fantasy-football-week-17-wide-receiver-preview-malik-nabers-"
                    "could-break-the-slate-vs-dallas-with-jameis/",
                published=datetime(2026, 12, 29, 21, 35, tzinfo=timezone.utc))
    kept, dropped = filter_stories([cbs], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == ["sports betting picks or promo, not news"], dropped


def test_render_1448_a_channels_top_videos_of_the_year_is_a_look_back(settings, tmp_path):
    """Dec 29, render 1448: the City of Arlington's YouTube upload "City of Arlington's Top Videos of 2026" waited on the day's
    video shares as Arlington community news. The year's top videos are the channel's look back at its year, as its top stories
    and photos are; police releasing a video of a 2026 shooting, and videos to watch next year, are not."""
    from datetime import datetime, timezone
    from ftworthtv.filters import year_lookback

    title = "City of Arlington's Top Videos of 2026"
    for t in (title, "2026 in videos: Fort Worth's year", "Year in video", "Most-watched videos of the year",
              "Our best videos of 2026"):
        assert year_lookback(t), t
    for t in ("Police release videos of 2026 shooting", "Top videos to watch before 2027", "Video shows crash on I-30",
              "Arlington police release body camera videos from December shooting"):
        assert not year_lookback(t), t

    now = datetime(2026, 12, 30, 3, 13, tzinfo=timezone.utc)
    video = Story(id="7c3281467d9a8e32", source="City of Arlington", source_kind="video", title=title, summary="",
                  url="https://www.youtube.com/watch?v=pDSHTQVzQxY", published=datetime(2026, 12, 29, 17, 54, tzinfo=timezone.utc),
                  official=True, always_relevant=True)
    kept, dropped = filter_stories([video], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == ["an outlet's look back at the year, not news"], dropped


def test_render_1449_a_runners_tally_of_marathons_is_a_profile_not_a_race(settings, tmp_path):
    """Dec 29, render 1449: WFAA's "At 79, Plano's 'Marathon Man' has run more than 800 marathons — and isn't slowing down" (a
    profile of a Plano runner who "has since completed marathons in all 50 states") was filed as sports for its marathons and
    held by the day's sports cap for the next morning, where it would have gone out as a sports text card. The count of races
    someone has run over the years is the runner's profile, not a race anyone ran: another city's community feature. A race
    someone finishes or wins, and a race's crowd, stay sports."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category, race_title

    title = "At 79, Plano's 'Marathon Man' has run more than 800 marathons — and isn't slowing down"
    for t in (title, "Arlington runner has run 50 half marathons in 50 states", "Mansfield man, 500 marathons and counting",
              "Keller grandmother who's completed 100 triathlons shares her secret"):
        assert not race_title(t), t
    for t in ("Southlake cousins finish as fastest American men at Antarctic Ice Marathon, tied for 7th",
              "Runners fill downtown for the Cowtown Marathon", "Fort Worth woman, 70, finishes her 100th marathon at Cowtown",
              "Keller teen wins Cowtown Marathon 5K"):
        assert race_title(t), t

    now = datetime(2026, 12, 30, 3, 44, tzinfo=timezone.utc)
    story = Story(id="e185d74dc5f95e3a", source="WFAA", source_kind="rss", title=title,
                  summary=("The man who once struggled to run around the block has since completed marathons in all 50 states "
                           "— 10 times — and on every continent three times."),
                  url=("https://www.wfaa.com/article/news/local/collin-county/at-79-plano-marathon-man-has-run-more-than-800-"
                       "marathons-isnt-slowing-down/287-e87f016d-3025-4fc7-b552-f16b67bef9ca"),
                  published=datetime(2026, 12, 30, 3, 16, 12, tzinfo=timezone.utc))
    assert infer_category(story) != "sports"
    kept, dropped = filter_stories([story], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == ["another city's community feature"], dropped


def test_render_1452_a_washington_story_about_another_regions_congressman_is_national_politics(settings, tmp_path):
    """Dec 30, render 1452: the Texas Tribune's "Exiting Chip Roy wants GOP to be the party of more than just tax cuts and
    business interests" (filed from Washington: "Rep. Chip Roy, R-Austin, offered an amendment ...", an exit interview about an
    Austin-area congressman's record in the House) passed as Texas politics and was drafted with his portrait. A Washington
    story about one House member whose home is outside our metro is that district's news and national politics. Ours stay
    ours, and so do a statewide race the headline names, the delegation as a whole, a tag that names no district and a state
    legislator's story filed from Austin."""
    from ftworthtv.filters import other_regions_house_member

    title = "Exiting Chip Roy wants GOP to be the party of more than just tax cuts and business interests"
    lead = ("WASHINGTON — In December of 2025, Rep. Chip Roy , R-Austin, offered an amendment to a bill knowing it would become "
            "an issue in his Texas attorney general primary. Rep. Marjorie Taylor Greene, R-Georgia, had offered a bill to make "
            "providing gender-affirming care to minors a federal crime that was coming up to a vote.")
    assert other_regions_house_member(title, lead) == "Chip Roy"
    assert other_regions_house_member("Alma Quintero wants Democrats to talk about rent",
                                      "WASHINGTON, D.C. — Rep. Alma Quintero, D-Houston, said Monday ...") == "Alma Quintero"
    assert other_regions_house_member("John Bucy III files rail bill",
                                      "WASHINGTON — Rep. John H. Bucy III, D-Austin, filed a bill.") == "John H. Bucy"
    for t, lede in (
            # ours, by headline or by tag
            ("Drawn out of his seat, Fort Worth’s Marc Veasey leaves Congress calling for fair maps in all 50 states",
             "WASHINGTON — U.S. Rep. Marc Veasey, D-Fort Worth, is leaving Congress."),
            ("Marc Veasey leaves Congress calling for fair maps", "WASHINGTON — Rep. Marc Veasey, D-Fort Worth, is leaving."),
            ("Brandon Gill files bill to rename a post office", "WASHINGTON — Rep. Brandon Gill, R-Flower Mound, filed a bill."),
            ("Lance Gooden files bill on border wall", "WASHINGTON — Rep. Lance Gooden, R-Terrell, filed a bill."),
            ("Roy and Veasey team up on maps bill",
             "WASHINGTON — Rep. Chip Roy, R-Austin, and Rep. Marc Veasey, D-Fort Worth, filed a bill."),
            # a statewide race, the delegation, a tag that places no one, a story filed from Austin
            ("Chip Roy concedes attorney general primary to Mayes Middleton", "WASHINGTON — Rep. Chip Roy, R-Austin, conceded."),
            ("Texas Republicans in Congress split over spending deal", "WASHINGTON — Rep. Chip Roy, R-Austin, voted no."),
            ("Chip Roy wants a vote on spending cuts", "WASHINGTON (AP) — Rep. Chip Roy, R-Texas, said Tuesday he wants a vote."),
            ("Joe Moody files bill to end the death penalty", "AUSTIN — Rep. Joe Moody, D-El Paso, filed a bill."),
            ("Chip Roy wants GOP to be more than the party of tax cuts", "Rep. Chip Roy, R-Austin, said in an interview ...")):
        assert other_regions_house_member(t, lede) == "", t

    now = datetime(2026, 12, 30, 12, 12, tzinfo=timezone.utc)
    full = (lead + " Roy, though a supporter of limiting youth transitions, was concerned about the constitutionality of the "
            "bill. A broad opponent of creating new federal laws and in expanding the use of the Commerce Clause, he offered an "
            "amendment that would narrow the bill’s scope to only target clinics that take federal funding. Ultimately, Roy "
            "withdrew his amendment in service of Republican unity on the issue, and voted for the bill, which passed the House "
            "but never became law. But he was attacked relentlessly over the issue in his primary, which he ultimately lost to "
            "state Sen. Mayes…")
    roy = Story(id="00f465e27df60920", source="The Texas Tribune", source_kind="rss", title=title, summary=full,
                url="https://feeds.texastribune.org/link/16799/17578691/texas-chip-roy-congress-exit-legacy",
                published=datetime(2026, 12, 30, 11, 0, tzinfo=timezone.utc), weight=0.56,
                extra={"feed_tags": ["Congress", "Politics", "Chip Roy", "Democrats", "John Cornyn", "Ken Paxton",
                                     "Mayes Middleton", "Republicans", "Ted Cruz"]})
    assert infer_category(roy) == "politics"
    kept, dropped = filter_stories([roy], settings, State(tmp_path / "roy.json"), now)
    assert not kept and [r for _, r in dropped] == [
        "another region's member of Congress: a Washington story about their record is national politics, "
        "not Fort Worth or regional news"], dropped
    veasey = Story(id="v", source="The Texas Tribune", source_kind="rss",
                   title="Drawn out of his seat, Fort Worth’s Marc Veasey leaves Congress calling for fair maps in all 50 states",
                   summary=("WASHINGTON — U.S. Rep. Marc Veasey, D-Fort Worth, is leaving Congress after redistricting drew him "
                            "out of his seat. Veasey calls the federal money he brought to Fort Worth his greatest achievement."),
                   url="https://feeds.texastribune.org/link/16799/1/texas-marc-veasey-congress-exit",
                   published=datetime(2026, 12, 30, 11, 0, tzinfo=timezone.utc), weight=0.56,
                   extra={"feed_tags": ["Congress", "Politics", "Marc Veasey"]})
    kept, dropped = filter_stories([veasey], settings, State(tmp_path / "veasey.json"), now)
    assert [(k.extra.get("scope"), k.category) for k in kept] == [("local", "politics")], dropped


def test_render_1453_a_person_a_car_hit_is_a_traffic_story_not_a_crime():
    """Dec 30, render 1453: WFAA's "Man killed Tuesday evening after being hit by moving car, Fort Worth police said" (filed
    under local news, never under crime) was drafted as a crime text card for the "police" of its headline. A person a car, a
    truck or a bus hit is a crash's victim: traffic. A crime the headline or lead names (a hit-and-run, a driver who fled or
    was arrested, drunk driving, a chase, street racing, a shooting) or a crime desk keeps it crime."""
    from ftworthtv.filters import struck_by_vehicle

    wfaa = _story("Man killed Tuesday evening after being hit by moving car, Fort Worth police said",
                  "According to Fort Worth police, the man was taken to a local hospital, where he died from his injury.")
    wfaa.url = ("https://www.wfaa.com/article/news/local/tarrant-county/man-killed-after-being-hit-by-moving-car-fort-worth-police/"
                "287-38639ff8-334c-4456-843c-02e39acf9eaa")
    assert struck_by_vehicle(wfaa) and infer_category(wfaa) == "traffic"
    for title, lead in (
            ("Pedestrian killed after being struck by vehicle in Fort Worth", "Police said the driver stayed at the scene."),
            ("Man hit and killed by car in Fort Worth", "Police said the man died at the scene."),
            ("Woman struck by SUV in Arlington parking lot, police say", "She was taken to a hospital."),
            ("Juvenile taken to hospital after being hit by car, Dallas police say", "Police said the child was crossing.")):
        assert infer_category(_story(title, lead)) == "traffic", title
    for title, lead in (
            ("Fort Worth man dead after early morning hit-and-run", "Police are looking for the driver."),
            ("Man hit by car during police chase, suspect arrested", "Police said the suspect fled."),
            ("Pedestrian killed in street racing incident, Fort Worth police say", "Police said two cars were racing."),
            ("Woman struck by stray bullet in Fort Worth, police say", "Police are investigating."),
            ("Man hit by car after being shot, police say", "Police said the man was shot first."),
            ("Man killed after being hit by a car, Fort Worth police said",
             "The driver was arrested on suspicion of intoxication manslaughter.")):
        assert infer_category(_story(title, lead)) == "crime", title
    desk = _story("Pedestrian struck and killed by driver in Fort Worth, police say",
                  "Police said the driver remained at the scene.", extra={"feed_tags": ["Crime"]})
    assert not struck_by_vehicle(desk) and infer_category(desk) == "crime"


def test_render_1476_an_agencys_year_recap_video_is_a_look_back(settings, tmp_path):
    """Dec 31, render 1476: Trinity Metro's YouTube "Trinity Metro 2026 Recap" ("What a whirlwind year it's been for Trinity
    Metro!") was drafted as a traffic text card for 7:42. An agency's recap of its year is its look back, as its top videos
    are; a recap of a game, a bowl or a meeting is that event's news."""
    from datetime import datetime, timezone
    from ftworthtv.filters import year_lookback, year_recap

    title, lead = "Trinity Metro 2026 Recap", "What a whirlwind year it’s been for Trinity Metro! 🚌🚆"
    for t, s in ((title, lead), (title, ""), ("Our 2026 Rewind", ""), ("Fort Worth Zoo 2026 Wrapped", ""),
                 ("Year-end recap: the stories that shaped Arlington", ""), ("Recapping 2026 at the Fort Worth Zoo", ""),
                 ("Trinity Metro highlights", "What a year it has been for our riders!")):
        assert year_recap(t, s) and year_lookback(t, s), t
    for t, s in (("Cotton Bowl 2026 recap", ""), ("TCU vs. Baylor recap", ""), ("Recap of tonight's council meeting", ""),
                 ("Big 12 Championship 2026 recap", ""), ("Police recap 2026 shooting on East Lancaster", ""),
                 ("Thank you, riders!", "What a year it's been for Trinity Metro!"),
                 ("Fort Worth council recaps budget fight", "Council members argued for hours.")):
        assert not year_recap(t, s), t

    now = datetime(2026, 12, 31, 12, 31, tzinfo=timezone.utc)
    video = Story(id="de8d36641ed84d81", source="Trinity Metro", source_kind="video", title=title, summary=lead,
                  url="https://www.youtube.com/watch?v=xM3q6LzvboA", published=datetime(2026, 12, 31, 2, 0, 24, tzinfo=timezone.utc),
                  category_hint="traffic", official=True, always_relevant=True,
                  extra={"channel": "Trinity Metro", "scope": "local", "text_card": True})
    kept, dropped = filter_stories([video], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == ["an outlet's look back at the year, not news"], dropped


def test_render_1476_a_north_texas_video_about_dallas_police_is_dallas_news(settings, tmp_path):
    """Dec 31, render 1476: CBS Texas's YouTube "North Texas law enforcement prepares to increase patrols as revelers ring in
    the new year" was drafted as a link post: the title names only the region, and the description is Dallas police's downtown
    closures ("A map provided by DPD shows ..."). A video is shared as a link, and only clear Fort Worth news is; one that
    names Fort Worth police, a forecast, or a title that names its city is not this rule's."""
    from datetime import datetime, timezone
    from ftworthtv.filters import region_video_of_another_city

    title = "North Texas law enforcement prepares to increase patrols as revelers ring in the new year"
    lead = ("A map provided by DPD shows that most, if not all, roads leading downtown will close on Thursday in preparation "
            "for fireworks. Police will start reducing lanes at 9 p.m. Thursday, with full road closures from 11:45 p.m. "
            "until 12:10 a.m.")
    assert region_video_of_another_city(title, lead, "crime") == "Dallas"
    assert region_video_of_another_city(title, "Plano police say more officers will patrol on New Year's Eve.", "crime") == "Plano"
    assert region_video_of_another_city("DFW: road closures for New Year's Eve", "Road closures in downtown Dallas start at 9 p.m.",
                                        "traffic") == "Dallas"
    for t, s, c in ((title, "Fort Worth police will add officers downtown for the fireworks.", "crime"),
                    (title, "FWPD and DPD will both add officers on New Year's Eve.", "crime"),
                    (title, "Police departments across the region will add patrols.", "crime"),
                    ("Dallas police plan New Year's Eve closures", lead, "crime"),
                    ("North Texas forecast: a mild New Year's Eve", "DPD says to plan for road closures downtown.", "weather"),
                    ("North Texas teams ring in the new year", "Dallas police officers were at the game.", "sports")):
        assert region_video_of_another_city(t, s, c) == "", (t, s)

    now = datetime(2026, 12, 31, 12, 31, tzinfo=timezone.utc)
    video = Story(id="85d387e16292f406", source="CBS Texas", source_kind="video", title=title, summary=lead,
                  url="https://www.youtube.com/watch?v=4nAxnT4er8o", published=datetime(2026, 12, 31, 12, 4, 2, tzinfo=timezone.utc),
                  extra={"channel": "CBS Texas", "scope": "dfw"})
    kept, dropped = filter_stories([video], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == [
        "a North Texas video about Dallas's police or fire department: a video is shared as a link, and only clear Fort Worth "
        "news is"], dropped


def test_render_1477_an_event_called_off_elsewhere_with_the_game_still_on_is_that_citys_news(settings, tmp_path):
    """Dec 31, render 1477: ESPN's "Rose Parade postponed in historic first; Wake-Texas CFP quarterfinal remains on" would have
    been drafted as a Texas sports text card, and KXAN's "Rose Parade postponed due to severe weather; Texas-Wake Forest game
    still on schedule" waited behind it, while CBS Sports' copy of the same news was dropped as another region's weather. A
    parade in Pasadena called off by a California storm is Pasadena's news, and a game that "remains on" is no news of the
    game. The game itself postponed, an event of ours called off, or a headline with no game still on is not this rule's."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import event_called_off_elsewhere

    espn = "Rose Parade postponed in historic first; Wake-Texas CFP quarterfinal remains on"
    kxan = "Rose Parade postponed due to severe weather; Texas-Wake Forest game still on schedule"
    for t in (espn, kxan, "2027 Rose Bowl Game weather update: Parade postponed amid severe storm threat, CFP game still on",
              "Fiesta Bowl fan fest canceled, game will be played as scheduled",
              "Orange Bowl parade called off; Texas Tech game still on"):
        assert event_called_off_elsewhere(t), t
    for t in ("Rose Bowl postponed by storm", "Rose Parade postponed in historic first", "Game postponed in Pasadena",
              "Cotton Bowl parade canceled; game still on", "Christmas parade canceled; game still on",
              "Arlington parade canceled; Cowboys game still on", "Fort Worth Stock Show parade postponed; TCU game still on",
              "Texas-Wake Forest game still on schedule despite storms"):
        assert not event_called_off_elsewhere(t), t
    # a parade elsewhere with one of our bands in it is ours
    assert not event_called_off_elsewhere(espn, "Keller's Timber Creek band is waiting to march.")

    now = datetime(2026, 12, 31, 13, 15, tzinfo=timezone.utc)
    lead = ("The 138th Rose Parade was postponed for the first time in its history because of a severe storm forecast for "
            "Pasadena. The quarterfinal between Texas and Wake Forest is still set for Thursday.")
    stories = [Story(id="espn", source="ESPN Top Headlines", source_kind="rss", title=espn, summary=lead,
                     url="https://www.espn.com/college-football/story/_/id/1/rose-parade-postponed", category_hint="sports",
                     published=now - timedelta(hours=3), extra={"scope": "texas"}),
               Story(id="kxan", source="KXAN", source_kind="rss", title=kxan, summary=lead,
                     url="https://www.kxan.com/sports/rose-parade-postponed-texas-wake-forest/", category_hint="sports",
                     published=now - timedelta(hours=2), extra={"scope": "texas"})]
    kept, dropped = filter_stories(stories, settings, State(tmp_path / "state.json"), now)
    assert not kept, [s.title for s in kept]
    assert {s.id: r for s, r in dropped} == {
        "espn": "another region's news: an event there called off, the game still on as planned",
        "kxan": "another region's news: an event there called off, the game still on as planned"}, dropped


def test_render_1492_animals_a_fire_killed_are_no_death_that_makes_another_citys_fire_ours(settings, tmp_path):
    """Dec 31, render 1492: WFAA's "Fire damages two homes in Dallas, multiple birds killed" (a fire spread from one house to the
    next; no one was hurt) passed the house-fire rule on "killed" and was drafted as a breaking text card. The birds were the
    household's: animals a fire kills are no death that makes another city's house fire regional news. A person's death still
    does, pets or none, and a house fire in Fort Worth is ours whatever it killed."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_citys_house_fire

    title = "Fire damages two homes in Dallas, multiple birds killed"
    assert another_citys_house_fire(title)
    assert another_citys_house_fire("Dallas house fire kills 2 dogs")
    assert another_citys_house_fire("Family dog dies in Garland house fire")
    assert another_citys_house_fire("Garland house fire claims the lives of 3 cats")
    assert not another_citys_house_fire("Fire kills woman and her dog in Dallas home")
    assert not another_citys_house_fire("2 dead, dogs killed in Dallas house fire")
    assert not another_citys_house_fire("Dallas house fire kills 1, dogs rescued")
    assert not another_citys_house_fire("Fort Worth house fire kills family dog")

    now = datetime(2026, 12, 31, 20, 12, tzinfo=timezone.utc)
    s = Story(id="bb11ccadb0acd17a", source="WFAA", source_kind="rss", title=title,
              summary="A fire spread from one home to a neighboring residence in Dallas Thursday morning.",
              url="https://www.wfaa.com/article/news/local/dallas-fire-birds-killed/287-e29b8170-16e7-4107-af23-eb1a7d583a2b",
              published=datetime(2026, 12, 31, 20, 0, 17, tzinfo=timezone.utc),
              extra={"feed_tags": ["local", "news", "home"]})
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert not kept and dropped[0][1] == "another city's house fire", (kept, dropped)


def test_render_1492_the_parties_in_the_plural_are_politics(settings, tmp_path):
    """Dec 31, render 1492: KXAN's "When do Democrats take power in Texas? Here's the inauguration timeline" ("Gina Hinojosa,
    James Talarico and other Democrats are ushering in a new era of Texas politics") was filed as other with no desk's word
    found: "democrat" does not match "Democrats" as a word, and the politics desk had neither "republicans" nor "democratic".
    Of 11,464 past headlines these words refile 36, each a party's news (a speaker race, a new caucus, the parties' bills), from
    other, community, culture or business to politics, and the filter keeps and drops the same stories as before. An
    inauguration alone is not the desk's: a school mariachi group hoping to play at one is its town's feature."""
    from datetime import datetime, timezone
    now = datetime(2026, 12, 31, 20, 12, tzinfo=timezone.utc)
    s = Story(id="dc2c3410d45ff007", source="KXAN Austin", source_kind="rss",
              title="When do Democrats take power in Texas? Here's the inauguration timeline",
              summary=("Gina Hinojosa, James Talarico and other Democrats are ushering in a new era of Texas politics. Here's "
                       "when they'll take office and how they'll celebrate."),
              url="https://www.kxan.com/news/texas-politics/when-do-democrats-take-power-in-texas-heres-the-inauguration-timeline/",
              published=datetime(2026, 12, 31, 19, 52, 57, tzinfo=timezone.utc), weight=0.6,
              extra={"feed_tags": ["Texas Politics", "Austin", "News", "Political News", "Texas", "Top Stories"]})
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert [(k.extra.get("scope"), k.category) for k in kept] == [("texas", "politics")], dropped

    def cat(title, summary=""):
        return infer_category(Story(id="x", source="CBS News Texas", source_kind="rss", title=title, summary=summary,
                                    url="https://example.com/", published=now))

    assert cat("Texas Republicans choose their speaker candidate for upcoming legislative session") == "politics"
    assert cat("With more power next year, Texas Democrats eye intercity rail, public transit") == "politics"
    assert cat("Incoming Texas Democratic leaders turn to experienced Republicans as they build their teams") == "politics"
    assert cat("San Marcos High School mariachi group hopes to perform at Gina Hinojosa's inauguration") == "community"


def test_render_1501_a_holiday_is_no_subject_and_a_countdown_ends_with_its_year(settings):
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import filter_stories, same_subjects, stale_dated_title
    from ftworthtv.state import State
    # Dec 31, render 1501: WFAA's New Year's Eve video was dropped as a video of the Dec 30 post on celebratory gunfire, the two
    # sharing only "Fort Worth" and "New Year's": a place and a date (render 1264), not two subjects
    gunfire = "Fort Worth police urge New Year's revelers to avoid celebratory gunfire amid safety warnings"
    video = Story(id="count", source="WFAA", source_kind="video", title="North Texas counting down to 2027",
                  summary="Preparations and early New Year's celebrations are underway across North Texas, including a big one at "
                          "Sundance Square in Fort Worth.",
                  url="https://www.youtube.com/watch?v=aaaaaaaaaaa", published=datetime(2026, 12, 31, 23, 33, tzinfo=timezone.utc),
                  extra={"channel": "WFAA"})
    assert not same_subjects(f"{video.title}. {video.summary}", gunfire)
    # two real subjects still make one story, whatever holiday the video names (render 152)
    assert same_subjects("Salvation Army kicks off Christmas campaign with the Cowboys",
                         "Dallas Cowboys mark 30 years of giving back with Salvation Army")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["gunfire"] = {"at": "2026-12-30T12:41:00-06:00", "category": "crime", "scope": "local", "kind": "rss",
                                       "source": "WFAA", "title": gunfire}
    state.save()
    kept, dropped = filter_stories([video], settings, State(settings.state_path), datetime(2026, 12, 31, 23, 42, tzinfo=timezone.utc))
    assert kept == [video], dropped
    # once 2027 has begun, a countdown to it, or getting ready to ring it in, is over
    kept, dropped = filter_stories([video], settings, State(settings.state_path), datetime(2027, 1, 1, 12, 11, tzinfo=timezone.utc))
    assert not kept and dropped[0][1] == "dated for a day that has passed", dropped
    tz = ZoneInfo("America/Chicago")
    eve, day = datetime(2026, 12, 31, 18, 0, tzinfo=tz), datetime(2027, 1, 1, 6, 11, tzinfo=tz)
    for t in ("North Texas counting down to 2027", "Countdown to 2027: where to watch fireworks in Fort Worth",
              "Fort Worth gets ready to ring in 2027 at Sundance Square"):
        assert not stale_dated_title(t, eve) and stale_dated_title(t, day), t
    # what happened at midnight, and a year's plans, are New Year's Day news
    assert not stale_dated_title("Fort Worth rings in 2027 with fireworks at Sundance Square", day)
    assert not stale_dated_title("Fort Worth prepares for 2027 legislative session", day)


def test_render_1506_a_national_outlets_headline_naming_the_cowboys_coach_is_dfw_news(settings, tmp_path):
    """Dec 31, render 1506: ESPN's "Pickens applauds support from Dak, Jones but mum on Schottenheimer relationship" (the Cowboys
    receiver on his quarterback, his owner and his head coach) was dropped as "national outlet, no watchlist or shared big-moment
    term": the headline calls the quarterback "Dak" and the owner "Jones", and the DFW keywords knew "cowboys", "dak prescott" and
    "jerry jones" but not the head coach. A headline that names Brian Schottenheimer is the Cowboys' news, as one that names the
    Cowboys is: local (the team plays in Arlington) and DFW. His late father Marty and his uncle Kurt, coaches of other teams, are
    no keyword, and the Cowboys' own channel's press conferences stay local (render 1470)."""
    from datetime import timedelta

    local, dfw = settings.relevance["keywords"], settings.relevance["dfw_keywords"]
    title = "Pickens applauds support from Dak, Jones but mum on Schottenheimer relationship"
    for t in (title, "Schottenheimer out after two seasons", "Jones on Schottenheimer's future: 'We'll look at everything'",
              "Sources: Schottenheimer expected to meet with Jones on Monday"):
        assert relevance_score(_story(t), local) >= 2 and relevance_score(_story(t), dfw) >= 2, t
    for t in ("Remembering Marty Schottenheimer, the Chiefs coach who won 200 games",
              "Kurt Schottenheimer on coaching beside his brother in Kansas City", "Marty Schottenheimer's 'Martyball' explained"):
        assert relevance_score(_story(t), local) == 0 and relevance_score(_story(t), dfw) == 0, t

    now = datetime(2027, 1, 1, 1, 43, tzinfo=timezone.utc)
    espn = Story(id="pk", source="ESPN Top Headlines", source_kind="rss", title=title,
                 summary="The receiver thanked his quarterback and the team's owner for backing him and declined to discuss "
                         "his coach.", url="https://www.espn.com/nfl/story/_/id/1/pickens-support-dak-jones-schottenheimer",
                 category_hint="sports", published=now - timedelta(hours=3), extra={"national": True})
    kept, dropped = filter_stories([espn], settings, State(tmp_path / "state.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "local" and kept[0].category == "sports", dropped
    # and a national outlet's story of the father is still national news with no local term
    marty = Story(id="ms", source="ESPN Top Headlines", source_kind="rss",
                  title="Remembering Marty Schottenheimer, the Chiefs coach who won 200 games", summary="",
                  url="https://www.espn.com/nfl/story/_/id/2/marty-schottenheimer", category_hint="sports",
                  published=now - timedelta(hours=3), extra={"national": True})
    kept, dropped = filter_stories([marty], settings, State(tmp_path / "state2.json"), now)
    assert not kept, [s.title for s in kept]


def test_render_1541_a_headline_naming_tcus_hall_of_fame_coach_is_tcu_news(settings, tmp_path):
    """Jan 1, render 1541: CBS Sports' "Gary Patterson retires after one season at USC, as Lincoln Riley seeks third DC in four
    years" (its lead: "Patterson, the College Football Hall of Fame coach, announced his retirement Friday ...") was dropped as
    "national outlet, no watchlist or shared big-moment term": neither line names TCU, whose head coach he was for 21 seasons. The
    man who made his name at TCU is TCU's news wherever he coaches, as the Cowboys' coach is the Cowboys' (render 1506); another
    man of the name is not, so the name counts only in a story about football, and not as the man another is hired to replace."""
    from datetime import timedelta

    local = settings.relevance["keywords"]
    title = "Gary Patterson retires after one season at USC, as Lincoln Riley seeks third DC in four years"
    lead = ("Patterson, the College Football Hall of Fame coach, announced his retirement Friday, as the Trojans start over once "
            "again on defense")
    assert relevance_score(_story(title, lead), local) >= 2
    for t, s in (("Gary Patterson retires", "The Hall of Fame coach announced his retirement Friday."),
                 ("Gary Patterson returns to TCU as a special assistant", ""),
                 ("Gary Patterson statue unveiled outside Amon G. Carter Stadium", "The former Horned Frogs coach was honored.")):
        assert relevance_score(_story(t, s), local) >= 2, t
    # another man of the name, and the man hired in his place
    for t, s in (("Gary Patterson, 52, charged in Ohio fraud case", "A Columbus man was charged Friday with wire fraud."),
                 ("Gary Patterson named new CEO of Ohio credit union", "The credit union named its new chief executive Friday."),
                 ("USC hires Pat Doe to replace Gary Patterson as defensive coordinator", "The Trojans named a new coordinator.")):
        assert relevance_score(_story(t, s), local) == 0, t

    now = datetime(2027, 1, 2, 0, 13, tzinfo=timezone.utc)
    cbs = Story(id="gp", source="CBS Sports", source_kind="rss", title=title, summary=lead,
                url="https://www.cbssports.com/college-football/news/gary-patterson-retires-usc-defensive-coordinator-lincoln-riley/",
                category_hint="sports", published=now - timedelta(minutes=30), extra={"national": True})
    kept, dropped = filter_stories([cbs], settings, State(tmp_path / "state.json"), now)
    assert len(kept) == 1 and kept[0].extra.get("scope") == "local" and kept[0].category == "sports", dropped


def test_render_1515_a_new_years_eve_guide_is_over_once_the_year_begins():
    """Jan 1, render 1515: WFAA's YouTube "Need a place to celebrate the New Year in DFW?" (uploaded at 8:43 pm on New Year's
    Eve) reached the next morning's render as a video to share. A guide to where or how to ring in the new year, or to the
    eve's events, is over once the night has passed; a report of the night, a guide to New Year's Day itself and a guide to a
    year still ahead are not."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import passed_nye_guide, stale_dated_title
    tz = ZoneInfo("America/Chicago")
    eve, midnight, morning = (datetime(2026, 12, 31, 20, 0, tzinfo=tz), datetime(2027, 1, 1, 0, 30, tzinfo=tz),
                              datetime(2027, 1, 1, 7, 0, tzinfo=tz))
    for t in ("Need a place to celebrate the New Year in DFW?", "Where to ring in 2027 in Fort Worth",
              "Best places to watch fireworks on New Year's Eve in DFW", "New Year's Eve events happening tonight in Fort Worth",
              "Things to do on New Year's Eve in Fort Worth", "How to spend New Year's Eve in Tarrant County"):
        assert stale_dated_title(t, morning) and passed_nye_guide(t, datetime(2027, 1, 3, 12, 0, tzinfo=tz)), t
        assert not stale_dated_title(t, eve) and not passed_nye_guide(t, midnight), t
    for t in ("Thousands ring in 2027 at Sundance Square", "Where to eat black-eyed peas on New Year's Day in Fort Worth",
              "Ways to celebrate New Year's Day in Fort Worth", "Crowds celebrate the new year in downtown Fort Worth",
              "Where to ring in 2028"):
        assert not stale_dated_title(t, morning), t
    # what happened on the night, a history piece and another new year are no guide
    for t in ("New Year's Eve celebrations in Fort Worth draw thousands", "New Year's Eve party in Dallas ends in shooting",
              "The first New Year's Eve event in Times Square didn't have a ball drop, but something more dangerous",
              "Where to celebrate Lunar New Year in Fort Worth"):
        assert not passed_nye_guide(t, morning) and not passed_nye_guide(t, datetime(2027, 1, 25, 12, 0, tzinfo=tz)), t
    # a guide read in another month is no New Year's morning
    assert not passed_nye_guide("Where to ring in the new year", datetime(2026, 12, 1, 12, 0, tzinfo=tz))


def test_render_1531_violence_the_police_investigate_is_crime_whatever_crashes_share_the_headline():
    """Jan 1, render 1531: FOX 4's "Dallas police investigate busy night of New Year's violence and crashes that left at least 2
    dead" (the department's morning report: multiple shootings, a stabbing and several major crashes overnight) was drafted as a
    traffic text card while the crime cap held every account of the same night's shooting: "police" and "crashes" tied two to
    two, and the traffic desk is counted first. Violence the police investigate is crime, whatever crashes share the headline;
    a violent crash is a crash, and a program to prevent violence is no crime."""
    from ftworthtv.filters import police_violence

    fox = _story("Dallas police investigate busy night of New Year’s violence and crashes that left at least 2 dead",
                 "Dallas police are investigating a busy night of New Year’s violence and crashes that left at least two dead, "
                 "alongside 132 celebratory gunfire calls and 273 fireworks complaints.")
    assert police_violence(fox.title) and infer_category(fox) == "crime"
    for title in ("Fort Worth police investigating weekend of violence across the city",
                  "Arlington police respond to violence outside Entertainment District bar",
                  "Sheriff’s office investigates violence at Tarrant County jail",
                  "Police looking into domestic violence call that turned deadly in Keller"):
        assert police_violence(title) and infer_category(_story(title)) == "crime", title
    # a violent crash is a crash; violence prevention, interrupters and awareness are no crime; crashes alone stay traffic
    for title in ("Police investigate violent crash that killed 2 on I-35W",
                  "Fort Worth police looking into violence prevention grant",
                  "Dallas police respond to violence interrupters program cuts",
                  "Police investigate crashes on Loop 820 overnight"):
        assert not police_violence(title), title
    for title in ("Police investigate violent crash that killed 2 on I-35W", "Police investigate crashes on Loop 820 overnight"):
        assert infer_category(_story(title)) == "traffic", title
    # the feed's sports desk keeps a game's story its own
    assert infer_category(_story("Police investigate violence after Mansfield playoff game", category_hint="sports")) == "sports"


def test_render_1544_hunt_county_is_in_the_dallas_metro_division(settings, tmp_path):
    """Jan 1, render 1544: FOX 4's "Woman killed in Hunt County New Year's Eve ATV crash; driver charged with intoxication
    manslaughter" and CBS News Texas' "Woman killed, man arrested after New Year's Eve ATV crash in Hunt County, DPS says" were
    dropped as "not local enough (relevance 0 < 2)": the DFW tier knew Kaufman, Rockwall and Collin counties and not Hunt
    County, east of them in the Dallas metro division. Only the county's name counts: its seat, Greenville, is also Dallas'
    Lower Greenville and a Carolinas city, and Commerce is a word."""
    dfw = settings.relevance["dfw_keywords"]
    fox_title = "Woman killed in Hunt County New Year’s Eve ATV crash; driver charged with intoxication manslaughter"
    cbs_title = "Woman killed, man arrested after New Year's Eve ATV crash in Hunt County, DPS says"
    for title in (fox_title, cbs_title, "Hunt County deputies investigate deadly crash near Quinlan",
                  "Hunt County commissioners approve new jail contract"):
        assert relevance_score(_story(title), dfw) >= 2, title
    for title in ("Deputies end manhunt, county officials say", "Duck hunt, county fair and more this weekend",
                  "Greenville, S.C. police arrest suspect in downtown shooting", "East Carolina beats Marshall in Greenville",
                  "Commerce Department reports retail sales rose in December"):
        assert relevance_score(_story(title), dfw) < 2, title
    # the Fort Worth keywords are untouched: Hunt County is not local news
    assert relevance_score(_story(fox_title), settings.relevance["keywords"]) == 0

    now = datetime(2027, 1, 2, 1, 45, tzinfo=timezone.utc)
    fox = Story(id="e1a4c2b7d9f03a65", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox_title,
                summary="A 48-year-old woman died New Year's Eve after being ejected from a rolling ATV in Hunt County. The "
                        "driver was arrested on intoxication manslaughter and weapon charges.",
                url="https://www.fox4news.com/news/woman-killed-hunt-county-new-years-eve-atv-crash-driver-charged-intoxication-"
                    "manslaughter",
                published=datetime(2027, 1, 2, 1, 7, tzinfo=timezone.utc))
    kept, dropped = filter_stories([fox], settings, State(tmp_path / "state.json"), now)
    # a drunk-driving death with a charge is crime (render 1453), and DFW news now
    assert len(kept) == 1 and kept[0].extra.get("scope") == "dfw" and kept[0].category == "crime", dropped


def test_render_1544_a_stars_verdict_on_texas_bbq_is_no_news(settings, tmp_path):
    """Jan 1, render 1544: WFAA Sports' "Soccer superstar Erling Haaland says Texas BBQ reigns supreme" ("The Norwegian
    striker reflected fondly on his time in Texas during the World Cup in a vlog on his YouTube page.") waited as Texas sports
    news under the day's spent DFW/Texas share, and the next morning's fresh share would have drafted it. A star's verdict on a
    dish, from his own vlog, is his travel diary: chatter, and a plug for the pitmaster. The feed's teaser shares no word with
    the headline and is dropped, so the headline alone tells; a restaurant a star opens, and what he announces, stay news."""
    from ftworthtv.filters import star_vlog_verdict

    title = "Soccer superstar Erling Haaland says Texas BBQ reigns supreme"
    teaser = ("The Norwegian striker reflected fondly on his time in Texas during the World Cup in a vlog on his YouTube "
              "page.")
    assert star_vlog_verdict(title) and star_vlog_verdict(title, teaser)
    for t, s in (("Rapper says Texas tacos are the best he's had", ""),
                 ("Taylor Swift raves about Kansas City BBQ in TikTok video", ""),
                 # a milder verdict counts when the star's own vlog or post is the source
                 ("Haaland tries Texas brisket for the first time", "The striker shared the visit in a vlog on his YouTube "
                                                                    "channel.")):
        assert star_vlog_verdict(t, s), t
    for t, s in (("Haaland announces transfer in a YouTube video", ""),
                 ("Cowboys star CeeDee Lamb opens BBQ restaurant in Frisco", ""),
                 ("TCU commit announces decision on Instagram", ""),
                 ("Haaland tries Texas brisket for the first time", "He ate at a Dallas restaurant."),
                 ("4 Dallas-Fort Worth dishes make Texas Monthly's best taco and BBQ lists", ""),
                 ("Whataburger brings back fan-favorite A.1. Thick & Hearty Burger after nearly a decade", ""),
                 ("Pitmaster says brisket prices are rising", ""),
                 ("Stars' Robertson loves playing in Dallas", "")):
        assert not star_vlog_verdict(t, s), t

    now = datetime(2027, 1, 2, 1, 45, tzinfo=timezone.utc)
    s = Story(id="d4cc2802cfe1ea91", source="WFAA Sports", source_kind="rss", title=title, summary="",
              url="https://www.wfaa.com/article/sports/soccer/erling-haaland-texas-bbq-terry-blacks/287-0f3c2b1a",
              published=datetime(2027, 1, 2, 1, 37, tzinfo=timezone.utc), category_hint="sports")
    kept, dropped = filter_stories([s], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == ["a star's verdict on a dish (chatter from his vlog), not news"], dropped


def test_render_1552_an_out_of_market_stations_watch_party_is_that_citys_event(settings, tmp_path):
    """Jan 2, render 1552: KXAN's "Texas to host Rose Bowl watch party at Moody Center ahead of Florida basketball game"
    ("Longhorns fans can get an early start at Moody Center on Saturday, with doors opening at 2 p.m. CT and happy hour
    concession prices available") was drafted as Texas sports: the things-to-do check (render 304) reads only the link's
    section, and this listing sat in the station's sports pages. A watch party is held at a place, so from an out-of-market
    station it is that city's event listing, whichever team it cheers. One in Fort Worth, one a DFW outlet announces, and the
    station's game stories stay."""
    from ftworthtv.filters import other_metro_fan_event

    title = "Texas to host Rose Bowl watch party at Moody Center ahead of Florida basketball game"
    lead = ("Longhorns fans can get an early start at Moody Center on Saturday, with doors opening at 2 p.m. CT and happy hour "
            "concession prices available ahead of the men's basketball game.")
    url = ("https://www.kxan.com/sports-general/horns-report/"
           "texas-to-host-rose-bowl-watch-party-at-moody-center-ahead-of-florida-basketball-game/")

    def st(t, summary="", source="KXAN Austin", link=url):
        return Story(id=t, source=source, source_kind="rss", title=t, summary=summary, url=link,
                     published=datetime(2027, 1, 2, 4, 46, tzinfo=timezone.utc), category_hint="sports",
                     extra={"feed_tags": ["Horns Report", "Austin", "Local", "Local Sports", "Sports", "Top Stories"]})

    assert other_metro_fan_event(st(title, lead))
    for t, src, link in (("Texans to host watch party at NRG Stadium for wild-card game", "KHOU 11", "https://www.khou.com/x"),
                         ("Spurs Fan Fest returns downtown this weekend", "KENS 5 San Antonio", "https://www.kens5.com/x"),
                         ("Eclipse viewing party planned at Zilker Park", "KVUE", "https://www.kvue.com/x"),
                         ("Longhorns pep rally set for Saturday before the Rose Bowl", "KXAN Austin", url)):
        assert other_metro_fan_event(st(t, source=src, link=link)), t
    for t, summary, src, link in (
            # a DFW outlet's watch party is ours
            (title, lead, "WFAA Sports", "https://www.wfaa.com/article/sports/x"),
            ("Cowboys fans pack downtown Fort Worth watch party", "", "NBC 5 Dallas-Fort Worth", "https://www.nbcdfw.com/x"),
            # an out-of-market station's watch party in one of our places stays
            ("Watch party for TCU-Texas game set for Sundance Square in Fort Worth", "", "KXAN Austin", url),
            ("Texas fans to gather for a watch party", "The watch party will be held in Arlington at Texas Live!.",
             "KXAN Austin", url),
            # the station's game stories are Texas sports
            ("Texas rallies past Florida at Moody Center", "", "KXAN Austin", url),
            ("Longhorns fans pack Moody Center before the Rose Bowl", "", "KXAN Austin", url)):
        assert not other_metro_fan_event(st(t, summary, source=src, link=link)), t

    now = datetime(2027, 1, 2, 12, 13, tzinfo=timezone.utc)
    kept, dropped = filter_stories([st(title, lead)], settings, State(tmp_path / "state.json"), now)
    assert not kept and [r for _, r in dropped] == ["another metro's event: a watch party or fan fest held there"], dropped


def test_render_1561_a_campus_discipline_of_its_fraternity_is_that_campuss_news(settings, tmp_path):
    """Jan 2, render 1561: KENS 5's "Hazing report reveals why cease-and-desist notice was issued to Baylor fraternity" (a story
    from the station's Waco sister, carried by WFAA the day before) waited as Texas news, held only for a picture, on "Baylor",
    the one Texas word in its headline. The Texas tier counts the state's universities for their teams: a campus's discipline of
    its own fraternity, sorority or student group, and the hazing behind it, is that campus's news. A hazing law, the state's
    campuses as a whole, a team's hazing and the school's games are not touched, and a DFW campus's story keeps its tier."""
    from ftworthtv.filters import campus_group_discipline

    title = "Hazing report reveals why cease-and-desist notice was issued to Baylor fraternity"
    lead = ("Baylor University's Hazing Transparency Report details why one of its fraternities was ordered to stop chapter "
            "operations.")
    url = "https://www.kens5.com/article/news/local/hazing-report-cease-and-desist-issued-baylor-fraternity/500-1"

    def st(t, summary="", source="KENS 5 San Antonio", link=url):
        return Story(id=t, source=source, source_kind="rss", title=t, summary=summary, url=link,
                     published=datetime(2027, 1, 2, 16, 2, tzinfo=timezone.utc),
                     extra={"feed_tags": ["local", "news", "education", "home"]})

    assert campus_group_discipline(title, lead)
    for t in ("Baylor University orders fraternity to halt operations over hazing allegations",
              "Texas A&M suspends sorority chapter after hazing investigation",
              "Texas Tech student organization banned from campus for two years",
              "UT Austin fraternity loses recognition over hazing allegations"):
        assert campus_group_discipline(t), t
    for t, summary in (
            # a hazing law or bill, and the state's campuses as a whole, are statewide news
            ("Texas lawmakers file bill to toughen hazing penalties", ""),
            ("New state law requires universities to publish hazing reports", ""),
            ("Texas universities report rise in hazing cases", ""),
            ("Hazing report reveals why notice was issued to Baylor fraternity",
             "A state law passed in 2019 requires every public and private college to publish its hazing violations."),
            # a team's hazing is the sports beat's
            ("Baylor football players suspended over hazing allegations", ""),
            ("Texas A&M baseball team investigated for hazing", ""),
            # no campus group
            ("Baylor beats Missouri in Texas Bowl", ""),
            ("Texas Tech cuts women's and gender studies degree", ""),
            ("Fraternal Order of Police endorses candidate for sheriff", "")):
        assert not campus_group_discipline(t, summary), t

    now = datetime(2027, 1, 2, 16, 20, tzinfo=timezone.utc)
    reason = ("another campus's news: a university's discipline of its own fraternity, sorority or student group, and the "
              "hazing behind it, is that campus's story")
    for t, src, link in ((title, "KENS 5 San Antonio", url),
                         ("Baylor University orders fraternity to halt operations over hazing allegations", "WFAA",
                          "https://www.wfaa.com/article/news/local/baylor-fraternity-halt-operations-hazing/287-1")):
        kept, dropped = filter_stories([st(t, lead, source=src, link=link)], settings, State(tmp_path / "state.json"), now)
        assert not kept and [r for _, r in dropped] == [reason], (t, dropped)
    # a DFW campus's fraternity is scored on the DFW tier, which this rule leaves alone
    smu = st("SMU fraternity suspended over hazing allegations", "", source="WFAA",
             link="https://www.wfaa.com/article/news/local/smu-fraternity-suspended-hazing/287-2")
    kept, dropped = filter_stories([smu], settings, State(tmp_path / "state.json"), now)
    assert reason not in [r for _, r in dropped], dropped
