from datetime import datetime, timezone

from ftworthtv.sources.youtube import parse_feed

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
 <title>City of Fort Worth</title>
 <entry>
  <id>yt:video:abc123XYZ00</id><yt:videoId>abc123XYZ00</yt:videoId>
  <title>Fort Worth City Council approves 2027 budget</title>
  <link rel="alternate" href="https://www.youtube.com/watch?v=abc123XYZ00"/>
  <published>2026-11-19T13:00:00+00:00</published>
  <media:group>
   <media:title>Fort Worth City Council approves 2027 budget</media:title>
   <media:thumbnail url="https://i2.ytimg.com/vi/abc123XYZ00/hqdefault.jpg" width="480" height="360"/>
   <media:description>The council voted 9-2 on Tuesday. Watch the full discussion.</media:description>
   <media:community><media:statistics views="1234"/></media:community>
  </media:group>
 </entry>
 <entry>
  <id>yt:video:live0000001</id><yt:videoId>live0000001</yt:videoId>
  <title>LIVE: City Council meeting</title>
  <published>2026-11-19T12:00:00+00:00</published>
 </entry>
</feed>"""


def test_youtube_feed_becomes_a_video_story():
    now = datetime(2026, 11, 19, 14, 0, tzinfo=timezone.utc)
    stories = parse_feed({"name": "City of Fort Worth", "always_relevant": True, "category_hint": "community"}, ATOM, now)
    assert len(stories) == 1                      # the live stream is skipped
    s = stories[0]
    assert s.source_kind == "video" and s.url.endswith("abc123XYZ00") and s.extra["views"] == 1234
    assert s.summary.startswith("The council voted 9-2")
    assert s.image_policy == "none" and s.always_relevant


def test_video_caption_and_link_mode(settings, now):
    from ftworthtv.writer import write_copy
    s = parse_feed({"name": "City of Fort Worth", "always_relevant": True}, ATOM, now)[0]
    copy, writer = write_copy(s, settings, now)
    assert copy.caption.startswith("WATCH: Fort Worth City Council approves 2027 budget")
    assert "Video: City of Fort Worth on YouTube" in copy.caption
    assert "youtube.com/watch?v=abc123XYZ00" in copy.first_comment


def test_video_gate_is_cautious():
    from ftworthtv.sources.youtube import wanted_title
    g = {"skip_in_title": ["meeting", "podcast"]}
    assert wanted_title({"name": "City of Fort Worth"}, "Fort Worth opens new fire station on the west side", g)
    assert not wanted_title({"name": "City of Fort Worth"}, "City Council meeting - November 18, 2026", g)
    station = {"name": "FOX 4", "title_must_name_place": True}
    assert wanted_title(station, "Fort Worth police investigate overnight shooting", g)
    assert not wanted_title(station, "Heavy rain floods streets in Houston suburbs", g)
    assert not wanted_title(station, "Vehicle crashes into Dallas home overnight, injuring four.", g)     # Dallas alone is not our beat
    assert not wanted_title(station, "Dallas ISD to vote on closing 6 schools amid budget deficit", g)
    assert not wanted_title(station, "Cold Front Approaches Texas Ahead of Thanksgiving", g)              # nor Texas alone
    assert not wanted_title(station, "Rude awakening: car crashes into South Dallas home overnight, injuring one | NBC DFW", g)   # the station tag is not a place
    assert not wanted_title(station, "Family of the victim in a Denton home invasion speaks out after their grandpa was shot", g)
    assert wanted_title(station, "DFW gas prices drop ahead of Thanksgiving travel | FOX 4", g)             # DFW in the title itself counts
    assert wanted_title(station, "Warming trend continues through weekend in North Texas", g)             # the region as a whole is
    assert wanted_title(station, "Arlington police release video from Cowboys game arrest", g)
    assert not wanted_title({"name": "City of Arlington"}, "Arlington Eats at Mariano's Hacienda", {"skip_in_title": ["eats at"]})
    team = {"name": "Dallas Cowboys", "require_any_in_title": ["highlights", "recap", "wins", "press conference"]}
    assert wanted_title(team, "Cowboys vs. 49ers highlights | Week 11", g)
    assert not wanted_title(team, "Mic'd up: a day with the rookies", g)
    assert not wanted_title(team, "Cheerleaders behind the scenes", g)


def test_old_videos_are_not_news():
    now = datetime(2026, 11, 20, 14, 0, tzinfo=timezone.utc)      # a day later
    assert parse_feed({"name": "City of Fort Worth", "always_relevant": True}, ATOM, now, {"max_age_hours": 12}) == []


def test_wire_channels_only_share_watchlisted_moments():
    from ftworthtv.sources.youtube import wanted_title
    g = {"skip_in_title": ["podcast"], "video_watchlist": ["anthropic", "ipo", "texas"]}
    wire = {"name": "Bloomberg Television", "require_watchlist_in_title": True, "require_any_in_title": ["ipo", "opening bell", "rings"]}
    assert wanted_title(wire, "Anthropic Executive Team Rings Nasdaq Opening Bell", g)
    assert not wanted_title(wire, "Fed holds rates steady as markets wobble", g)            # no watchlist subject
    assert not wanted_title(wire, "Anthropic CEO on the future of AI | full interview", g)  # not an event


def test_a_dallas_institution_is_not_ours_because_the_title_says_north_texas():
    from ftworthtv.sources.youtube import names_our_place
    assert not names_our_place("The Dallas Foundation awards nearly $2.7 million to North Texas nonprofits")
    assert names_our_place("Tarrant Area Food Bank hands out Thanksgiving meals to North Texas families")
    assert names_our_place("North Texas storms knock out power overnight | NBC DFW")
    assert not names_our_place("Dallas City Council approves budget | FOX 4")


def test_a_station_tag_without_spaces_does_not_pass_the_place_gate():
    from ftworthtv.sources.youtube import names_our_place, place_text
    assert place_text("Stuffing takes the top spot as America's favorite Thanksgiving side dish: new report | NBCDFW") == \
        "Stuffing takes the top spot as America's favorite Thanksgiving side dish: new report"
    assert not names_our_place("Stuffing takes the top spot as America's favorite Thanksgiving side dish: new report | NBCDFW")


def test_a_channels_boilerplate_is_cut_from_the_description_and_a_conviction_is_crime():
    from datetime import timedelta
    from ftworthtv.filters import infer_category
    from ftworthtv.sources.youtube import description_lead, parse_feed
    raw = ("An Arlington pastor could face up to 20 years in prison after he was convicted for defrauding followers out of over $6 million dollars. "
           "FOX 4's David Sentendrey has more. Dallas news, weather, sports and traffic from KDFW FOX 4, serving Dallas-Fort Worth, North Texas and "
           "the state of Texas. Subscribe to FOX 4: https://www.youtube.com/fox4news?sub_confirmation=1 Download the FOX LOCAL app: https://www.fox4news.com/apps")
    lead = description_lead(raw)
    assert lead.endswith("David Sentendrey has more.") and "weather" not in lead
    published = (now_utc := __import__("datetime").datetime(2026, 11, 21, 3, 17, 38, tzinfo=__import__("datetime").timezone.utc)).isoformat()
    atom = f'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/">
<entry><yt:videoId>EkOdxpeKe_8</yt:videoId><title>Arlington pastor convicted for "classic Ponzi scheme"</title><published>{published}</published>
<media:group><media:description>{raw}</media:description><media:thumbnail url="https://i.ytimg.com/vi/EkOdxpeKe_8/hqdefault.jpg"/></media:group></entry></feed>'''
    stories = parse_feed({"name": "FOX 4 Dallas-Fort Worth", "always_relevant": True}, atom, now_utc + timedelta(hours=1), {"max_age_hours": 12})
    assert len(stories) == 1 and "weather" not in stories[0].summary
    assert infer_category(stories[0]) == "crime"


def test_a_north_texas_person_is_ours_only_when_the_description_names_our_side():
    """Nov 25: WFAA's "North Texas woman will return to the Macy's Thanksgiving Day Parade years after participating" named no
    town; a person from North Texas is from anywhere in the region."""
    from ftworthtv.sources.youtube import wanted_title
    station = {"name": "WFAA", "title_must_name_place": True}
    title = "North Texas woman will return to the Macy's Thanksgiving Day Parade years after participating"
    assert not wanted_title(station, title, {}, "A North Texas woman will return to the Macy's Thanksgiving Day Parade years after "
                                                "participating as a high schooler.")
    assert wanted_title(station, title, {}, "The Keller woman marched with her high school band in 1998.")
    assert not wanted_title(station, "North Texas high school student wins national science prize", {}, "")
    assert wanted_title(station, "North Texas braces for first hard freeze of the season", {}, "")     # the region itself still counts
    assert wanted_title(station, "DFW gas prices drop ahead of Thanksgiving travel | FOX 4", {}, "")


def test_north_texas_performers_need_our_side_named():
    """Nov 27, render 294: WFAA's video on North Texas dance teams stuck in New York named no town of ours."""
    from ftworthtv.sources.youtube import names_our_place
    title = "Macy's parade delay leaves North Texas performers scrambling to stay"
    assert not names_our_place(title, "Hundreds of North Texas dancers face extra hotel and flight costs after Macy's moved its parade.")
    assert names_our_place(title, "Dance teams from Keller and Mansfield face extra hotel costs after Macy's moved its parade.")
    assert names_our_place("North Texas storms knock out power overnight | NBC DFW")


def test_a_trip_that_leaves_dfw_is_not_our_place_and_fans_sharing_feelings_is_a_feature():
    """Nov 28, render 328: WFAA's YouTube "3 strangers, 1 rental car: An unlikely road trip from DFW to Tucson" passed the
    place gate on "DFW", and WFAA's "'It's just pitiful. It's ridiculous.' | Dallas Cowboys superfans share their frustration
    and angst" was drafted as a sports text card."""
    from ftworthtv.filters import roundup_column
    from ftworthtv.sources.youtube import names_our_place
    assert not names_our_place("3 strangers, 1 rental car: An unlikely road trip from DFW to Tucson")
    assert names_our_place("DFW Airport expects record Thanksgiving travel")
    assert names_our_place("Fort Worth family drives from DFW to Tucson")
    assert roundup_column("'It's just pitiful. It's ridiculous.' | Dallas Cowboys superfans share their frustration and angst")
    assert roundup_column("Rangers fans sound off on the offseason")
    assert not roundup_column("Cowboys fans pack AT&T Stadium for Thanksgiving game")


def test_a_team_outside_tarrant_needs_our_side_in_its_video_title():
    """Nov 29, render 363: FC Dallas's "FC Dallas at Portland Timbers Highlights" (a playoff win in Portland) was drafted as a
    link post; a video goes out only when it is clearly Fort Worth news."""
    import yaml
    from pathlib import Path
    from ftworthtv.sources.youtube import wanted_title
    cfg = {"name": "FC Dallas", "title_must_name_tarrant": True, "require_any_in_title": ["highlights"]}
    assert not wanted_title(cfg, "FC Dallas at Portland Timbers Highlights | November 28, 2026")
    assert wanted_title(cfg, "FC Dallas highlights from the Arlington exhibition")
    channels = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "sources.yaml").read_text())["youtube"]["channels"]
    for team in ("Dallas Mavericks", "Dallas Stars", "FC Dallas"):
        assert next(c for c in channels if c["name"] == team).get("title_must_name_tarrant") is True


def test_a_team_talk_show_is_not_the_news():
    """Nov 30, render 406: the Cowboys' "Recapping The Loss to the Eagles | Talkin' Cowboys", a panel show four days after the
    game, passed the team's "recap" word and was drafted as a link post."""
    import yaml
    from pathlib import Path
    from ftworthtv.sources.youtube import wanted_title
    y = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "sources.yaml").read_text(encoding="utf-8"))["youtube"]
    cowboys = next(c for c in y["channels"] if c["name"] == "Dallas Cowboys")
    assert not wanted_title(cowboys, "Recapping The Loss to the Eagles | Talkin’ Cowboys", y)
    assert not wanted_title(cowboys, "Jerry Jones reacts to the Thanksgiving loss", y)
    assert wanted_title(cowboys, "Cowboys vs. Eagles Highlights | Week 13", y)
    station = next(c for c in y["channels"] if c.get("title_must_name_place"))
    assert wanted_title(station, "Fort Worth leaders react to the council vote", y)        # a station's news can quote reactions


def test_a_north_texas_store_is_ours_only_when_the_description_says_so():
    """Dec 1, render 432: CBS Texas's "Sikh community calls for hate crime investigation into attack at North Texas 7-Eleven"
    (the store is in Dallas; the description names no town) was drafted as a link post."""
    from ftworthtv.sources.youtube import names_our_place
    t = "sikh community calls for hate crime investigation into attack at north texas 7-eleven"
    d = ("A North Texas Sikh community is speaking out after a 64-year-old gas station worker was violently assaulted over "
         "Thanksgiving weekend. The attack was captured on surveillance video.")
    assert not names_our_place(t, d)
    assert names_our_place(t, d + " The store is on Camp Bowie Boulevard in Fort Worth.")
    assert not names_our_place("crash closes north texas highway for hours", "Drivers were stuck for hours.")
    assert names_our_place("north texas weather: storms possible thursday", "")             # the region's weather stays the region's


def test_the_zoos_own_channel_is_news_only_when_an_animal_is_the_news():
    """Dec 1, render 440: "Fort Worth Zoo's Beastro 2026" (the zoo's ticketed dining-and-music fundraiser) was drafted as a link post."""
    import yaml
    from pathlib import Path
    from ftworthtv.sources.youtube import wanted_title
    cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "sources.yaml").read_text(encoding="utf-8"))
    found = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("name") == "Fort Worth Zoo" and x.get("id"):
                found.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(cfg)
    zoo = found[0]
    assert not wanted_title(zoo, "Fort Worth Zoo's Beastro 2026 🎺")
    assert not wanted_title(zoo, "Zoo Lights tickets on sale now")
    assert wanted_title(zoo, "Fort Worth Zoo welcomes baby giraffe")
    assert wanted_title(zoo, "Meet the zoo's newest elephant calf")


def test_a_business_profile_video_is_a_feature_not_news():
    """Dec 1, render 452: CBS Texas's "Arlington's Airways Hamburgers leaves lasting impression on loyal customers" (a burger
    restaurant's profile) was drafted as a link post."""
    from ftworthtv.sources.youtube import wanted_title
    cfg = {"title_must_name_place": True}
    assert not wanted_title(cfg, "Arlington's Airways Hamburgers leaves lasting impression on loyal customers")
    assert not wanted_title(cfg, "Fort Worth's hidden gem: a taqueria on the Northside")
    assert wanted_title(cfg, "Fort Worth's Optimist Club offers real Christmas trees for the season")
    assert wanted_title(cfg, "Fire destroys Arlington restaurant overnight")


def test_render_747_a_numbered_episode_of_a_channels_series_is_a_program_not_news():
    """Dec 11, render 747: the City of Arlington's "Arlington Archives Episode 12: “Across the Atlantic: The Story of
    Arlington's Sister City”" (its local-history series) was drafted as a link post."""
    from pathlib import Path

    import yaml
    from ftworthtv.sources.youtube import wanted_title
    cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "sources.yaml").read_text(encoding="utf-8"))
    found = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("name") == "City of Arlington" and x.get("id"):
                found.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(cfg)
    arlington = found[0]
    assert not wanted_title(arlington, "Arlington Archives Episode 12: “Across the Atlantic: The Story of Arlington's Sister City”")
    assert not wanted_title(arlington, "Inside Arlington, Ep. 4: Meet the Parks Department")
    assert not wanted_title({"title_must_name_place": True}, "Fort Worth Report Podcast Episode #31: Council recap")
    # the city's news still gets in, and so does a title where "episode" is no series' number
    assert wanted_title(arlington, "Arlington opens new east library branch")
    assert wanted_title({"title_must_name_place": True}, "Fort Worth police investigate road rage episode on I-30")
    assert wanted_title({"title_must_name_place": True}, "Arlington crews repair water main break on Cooper Street")


def test_render_766_a_shows_name_and_a_date_is_its_episode_not_news():
    """Dec 11, render 766: the City of Arlington's "MyArlingtonTV News | December 13, 2026" (its weekly city news show, dated
    for the Sunday it airs; the thumbnail was the show's segment on its Arlington Archives Ep. 12 podcast) was drafted as a
    link post that said only "WATCH: MyArlingtonTV News". A show's name and a date is that program's episode, not a story."""
    from pathlib import Path

    import yaml
    from ftworthtv.sources.youtube import program_episode, wanted_title
    cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "sources.yaml").read_text(encoding="utf-8"))
    found = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("name") == "City of Arlington" and x.get("id"):
                found.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(cfg)
    arlington = found[0]
    assert not wanted_title(arlington, "MyArlingtonTV News | December 13, 2026")
    assert not wanted_title(arlington, "MyArlingtonTV News | December 6, 2026")     # last week's, held only by the video budget
    for t in ("NBC 5 News Today - Dec. 11, 2026", "Fort Worth Weekly: 12/4/2026", "The Tarrant Report | Friday, December 11",
              "City Hall Update // December 9th"):
        assert program_episode(t), t
    # a story names what happened: a council meeting set for a date, a parade's return, a team's highlights, a report still
    # to come and the city's own news all stay
    for t in ("Arlington City Council Meets Tuesday, December 8, 2026", "Arlington Holiday Lights Parade Returns on Dec. 12, 2026",
              "FC Dallas at Portland Timbers Highlights | November 28, 2026", "Fort Worth police chief to deliver report Dec. 10",
              "Arlington opens new east library branch"):
        assert not program_episode(t), t
    assert wanted_title(arlington, "Arlington opens new east library branch")
    assert wanted_title(arlington, "Arlington Holiday Lights Parade Returns on Dec. 12, 2026")


def test_render_781_one_business_somewhere_in_north_texas_is_ours_only_when_the_description_says_so():
    """Dec 12, render 781: WFAA's "Doña Maria's final chapter in North Texas" ("A mother & daughter opened a restaurant with a
    simple goal, to share a tasted of their Dominican culture. But now, they tell WFAA why it's time for a new chapter.") was
    drafted as a link post; the restaurant was in Irving (WFAA's article that night: "Popular Irving-based Dominican restaurant
    to close its doors"). One business somewhere in a 13-county region is ours only when the description puts it on our side."""
    from ftworthtv.sources.youtube import names_one_business, names_our_place, wanted_title
    wfaa = {"name": "WFAA", "title_must_name_place": True}
    title = "Doña Maria's final chapter in North Texas"
    desc = ("A mother & daughter opened a restaurant with a simple goal, to share a tasted of their Dominican culture. But now, "
            "they tell WFAA why it's time for a new chapter.")
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title(wfaa, title, {}, desc)
    assert names_our_place(title.lower(), desc.replace("opened a restaurant", "opened a restaurant in Fort Worth"))
    assert wanted_title(wfaa, title, {}, desc.replace("opened a restaurant", "opened a restaurant on Magnolia Avenue in Fort Worth"))
    for d in ("The bakery is closing its doors after 40 years.", "They own a food truck that serves birria.",
              "The family is closing their restaurant after 20 years.", "The couple started their own business in 2019.",
              "The cafe will close for good on Sunday.", "He opened up a barbershop on the east side."):
        assert names_one_business(d.lower()), d
        assert not names_our_place("a family's farewell in north texas", d), d
    # many businesses, a store in the weather's story, a shopper's errand and a business owner's view are not one business's
    # story, and the region's weather stays the region's
    for d in ("Small businesses are closing their doors.", "Shoppers ran to the store before the freeze.",
              "The store is closing early because of ice.", "Workers are closing the store early as ice moves in.",
              "Small business owners say prices keep rising.", "A gunman opened fire at a store.", "Kroger is closing 3 stores.",
              "The store reopened after power came back.", "Officials opened for business at 9."):
        assert not names_one_business(d.lower()), d
    assert names_our_place("north texas weather: ice possible friday", "Shoppers ran to the store before the freeze.")
    assert wanted_title(wfaa, "DFW Weather: Heading into a warm-up before another major cool-down", {}, "")
    assert wanted_title(wfaa, "Historic Fort Worth Public Market reopens after 30 years", {},
                        "The building's owners opened the market's doors to shoppers Friday.")


def test_render_782_a_concert_still_to_come_and_what_to_expect_is_its_preview():
    """Dec 12, render 782: NBC 5's "NBC 5 Exclusive: Kirk Franklin talks holiday concert with Arlington students" ("... will share
    the stage with Arlington high school students this weekend for a special holiday concert. ... sat down exclusively with
    Franklin to discuss what the performance means to him and what audiences can expect.") was drafted as a link post: a show
    still to come and what its audience can expect is a preview that sells it, and a video goes out only when it is clearly news."""
    from ftworthtv.sources.youtube import performance_preview, wanted_title
    nbc = {"name": "NBC 5 DFW", "title_must_name_place": True}
    title = "NBC 5 Exclusive: Kirk Franklin talks holiday concert with Arlington students"
    desc = ("It’s a holiday performance Arlington ISD students won’t soon forget. Multiple Grammy Award-winning gospel artist Kirk "
            "Franklin will share the stage with Arlington high school students this weekend for a special holiday concert. NBC "
            "5’s Jala Washington went inside a high school choir rehearsal as students prepared for their big moment and sat down "
            "exclusively with Franklin to discuss what the performance means to him and what audiences can expect.")
    assert performance_preview(title, desc)
    assert not wanted_title(nbc, title, {}, desc)
    for t, d in (("Fort Worth Symphony gets ready for Saturday's holiday concert", "Here is what to expect at Bass Hall."),
                 ("Arlington choir to perform at the Kennedy Center next week", "We went inside a rehearsal at Martin High."),
                 ("Fort Worth band talks upcoming tour", "The band will take the stage at Billy Bob's this weekend.")):
        assert performance_preview(t, d), t
    # the show that happened, the show's own news, and the weekend's weather are news
    for t, d in (("Kirk Franklin surprises Arlington students at holiday concert", "Franklin sang with the choir Saturday night."),
                 ("Arlington holiday concert canceled this weekend", "Organizers said the concert will not go on; here is what to "
                                                                    "expect for refunds."),
                 ("Fire at Bass Hall forces evacuation ahead of this weekend's concert", "Crews went inside the hall; here is "
                                                                                     "what to expect."),
                 ("North Texas weather: what to expect this weekend", "Rain moves in Saturday."),
                 ("What to expect at Fort Worth City Council this week", "The council will vote on the budget."),
                 ("Fort Worth students rehearse for the STAAR test next week", "Teachers say they are ready.")):
        assert not performance_preview(t, d), t
    assert wanted_title(nbc, "Kirk Franklin surprises Arlington students at holiday concert", {},
                        "Franklin sang with the choir Saturday night.")


def test_render_783_a_north_texas_community_reacting_to_news_from_elsewhere_is_not_ours():
    """Dec 12, render 783: NBC 5's "North Texas Muslim community reacts after deadly Milwaukee mosque attack" ("... drawing a
    response from Muslim community leaders in North Texas ... following the violence in Wisconsin"; no town named) was drafted
    as a link post: a North Texas community, congregation or faith group is people anywhere in a 13-county region, and a video
    goes out only when it is clearly Fort Worth news."""
    from ftworthtv.sources.youtube import names_our_place, wanted_title
    nbc = {"name": "NBC 5 DFW", "title_must_name_place": True}
    title = "North Texas Muslim community reacts after deadly Milwaukee mosque attack"
    desc = ("A deadly attack on a mosque in Milwaukee is drawing a response from Muslim community leaders in North Texas. One "
            "person was killed and another injured in the targeted attack. The 19-year-old gunman was also shot and killed by an "
            "armed individual. NBC 5’s Candace Sweat reports on the response from North Texas Muslim leaders following the "
            "violence in Wisconsin.")
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title(nbc, title, {}, desc)
    for t in ("Small North Texas community recovers after tornado", "North Texas Jewish congregation holds vigil for victims",
              "DFW worshippers gather after church shooting", "North Texas faith communities respond to the attack"):
        assert not names_our_place(t.lower(), "Residents are picking up the pieces."), t
    # our side named, in the title or the description: ours
    assert names_our_place(title.lower(), desc + " Leaders at the Islamic Association of Tarrant County added security.")
    assert names_our_place("fort worth muslim community gathers after milwaukee mosque attack", "")
    # the region's communities as a whole stay the region's
    assert names_our_place("north texas communities brace for ice storm", "Crews are treating roads across the region.")
    assert names_our_place("north texas community foundation announces grants", "")    # the Fort Worth grant-maker's name
    assert names_our_place("north texas weather: storms move in tonight", "")


def test_render_850_a_north_texas_golfer_with_no_town_is_not_ours():
    """Dec 14, render 850: WFAA's "Loved ones gather to honor North Texas golfer who died unexpectedly" ("Loved ones gather to
    honor a North Texas golfer who died unexpectedly. He is remembered for much more than his golf game."; no name, no town)
    was drafted as a link post: an athlete named by their sport is someone from anywhere in a 13-county region, and a video
    goes out only when it is clearly Fort Worth news."""
    from ftworthtv.sources.youtube import names_our_place, wanted_title
    wfaa = {"name": "WFAA", "title_must_name_place": True}
    title = "Loved ones gather to honor North Texas golfer who died unexpectedly"
    desc = "Loved ones gather to honor a North Texas golfer who died unexpectedly. He is remembered for much more than his golf game."
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title(wfaa, title, {}, desc)
    for t in ("North Texas high school runner sets state record", "DFW-area swimmer qualifies for the Olympic trials",
              "North Texas bull rider wins world title", "North Texas quarterback commits to Baylor"):
        assert not names_our_place(t.lower(), "The family is proud."), t
    # our side named, in the title or the description: ours
    assert names_our_place(title.lower(), desc + " He grew up playing at Rockwood Park in Fort Worth.")
    assert names_our_place("fort worth golfer honored after his death", "")
    assert wanted_title(wfaa, "Arlington golfer wins state title", {}, "")
    # the region's weather and roads stay the region's
    assert names_our_place("north texas weather: freeze tonight", "")
    assert names_our_place("widespread freeze expected across north texas tonight", "")


def test_render_923_an_organization_named_for_north_texas_is_ours_only_when_the_description_says_so():
    """Dec 16, render 923: CBS Texas's "Salvation Army of North Texas struggles to recruit holiday bell ringers" ("The Salvation
    Army of North Texas is facing challenges recruiting volunteers with just over a week remaining in its Red Kettle Campaign.")
    was drafted as a link post. "North Texas" there is part of a charity's name, not where the story happened; a video goes out
    only when it is clearly Fort Worth news."""
    from ftworthtv.sources.youtube import names_our_place, wanted_title
    cbs = {"name": "CBS Texas", "title_must_name_place": True}
    title = "Salvation Army of North Texas struggles to recruit holiday bell ringers"
    desc = ("The Salvation Army of North Texas is facing challenges recruiting volunteers with just over a week remaining in its "
            "Red Kettle Campaign.")
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title(cbs, title, {}, desc)
    # the same gate held the others that had passed on the region's name alone
    for t, d in (("Make-A-Wish North Texas: 1,100 children waiting for wishes", "Wishes are on hold for hundreds of kids."),
                 ("North Texas Food Bank helps feed 1,000 families ahead of Thanksgiving", "Volunteers packed boxes on Saturday."),
                 ("North Texas Commission announces potential impact of casino resorts", "A new report weighs the costs."),
                 ("Ballet North Texas brings holiday magic to life with “The Nutcracker”", "The show runs through December."),
                 ("North Texas medical center files for bankruptcy, puts historic hospital's future in limbo", "Patients worry."),
                 ("University of North Texas students rally for a new stadium", "Students marched across campus.")):
        assert not names_our_place(t.lower(), d), t
    # our side named, in the title or the description: ours
    assert names_our_place(title.lower(), desc + " Kettles at Fort Worth stores are short of ringers.")
    # Fort Worth's own organizations that carry the region's name are ours, as a town is
    assert names_our_place("humane society of north texas takes in dozens of dogs", "The dogs were rescued from a hoarding case.")
    assert names_our_place("north texas community foundation announces grants", "")
    assert names_our_place("unt health science center opens a new clinic", "")
    assert names_our_place("north texans line up to receive free food from the tarrant area food bank", "")
    assert wanted_title(cbs, "Fort Worth Salvation Army opens its doors for the freeze", {}, "")
    # the region's weather, a freeze across North Texas, and a game won in North Texas stay as they were
    assert names_our_place("cool and sunny tuesday for north texas ahead of a gusty wednesday", "")
    assert names_our_place("widespread freeze expected across north texas tonight", "")
    assert names_our_place("north texas weather: storms possible thursday", "")


def test_render_1091_a_north_texas_nonprofit_is_ours_only_when_the_description_says_so():
    """Dec 20, render 1091: NBC 5's "North Texas nonprofit supports domestic violence survivors during the holidays" (Hope's
    Door New Beginning Center, which serves Dallas and Collin counties) was drafted as a link post: a video goes out only when
    it is clearly Fort Worth news."""
    from ftworthtv.sources.youtube import names_our_place, wanted_title
    nbc = {"name": "NBC 5 DFW", "title_must_name_place": True}
    title = "North Texas nonprofit supports domestic violence survivors during the holidays"
    desc = ("While the holiday season brings many families together, it can be an especially difficult time for survivors of "
            "domestic violence. Hope’s Door New Beginning Center, a nonprofit that has served Dallas and Collin counties for "
            "about 40 years, says it sees an increase in calls for help during the holidays.")
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title(nbc, title, {}, desc)
    for t, d in (("North Texas organization collects coats for kids", "Volunteers sorted coats in Plano."),
                 ("Eight North Texas shelters seek short-term pet fosters", "Shelters in Dallas and Denton need help."),
                 ("North Texas non-profit organization gives away bikes", "Kids picked out bikes on Saturday."),
                 ("North Texas agency warns of utility scam", "Customers got calls asking for payment.")):
        assert not names_our_place(t.lower(), d), t
    # our side named in the description: ours
    assert names_our_place(title.lower(), "SafeHaven of Tarrant County sees more calls for help during the holidays.")
    assert names_our_place("north texas nonprofit opens a new shelter", "The shelter opened in east Fort Worth on Saturday.")
    # the region's weather and a game stay as they were; "nonprofits" Dallas gives to are still Dallas's
    assert names_our_place("north texas weather: storms possible thursday", "")
    assert not names_our_place("The Dallas Foundation awards nearly $2.7 million to North Texas nonprofits")



def test_render_1100_a_regional_councils_statement_is_ours_only_when_the_description_says_so():
    """Dec 21, render 1100: WFAA's "Mosque threats spark security concerns in North Texas" ("The North Texas Islamic Council says
    it will call on the community to encourage safety and religious freedom."), the council's answer to the Milwaukee mosque
    shooting and the vandalism of a Plano mosque, was drafted as a link post: the region in the title and a regional
    organization as the description's speaker name no place on our side."""
    from ftworthtv.sources.youtube import names_our_place, wanted_title
    wfaa = {"name": "WFAA", "title_must_name_place": True}
    title = "Mosque threats spark security concerns in North Texas"
    desc = "The North Texas Islamic Council says it will call on the community to encourage safety and religious freedom."
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title(wfaa, title, {}, desc)
    assert not names_our_place("water restrictions tighten across north texas",
                               "The North Texas Municipal Water District moved to stage 2 on Monday.")
    # the council at a Fort Worth mosque, or one of Fort Worth's own regional organizations: ours
    assert names_our_place(title.lower(), "The North Texas Islamic Council met at a mosque in east Fort Worth on Sunday.")
    assert names_our_place("pets need homes before christmas in north texas",
                           "The Humane Society of North Texas has more than 200 animals waiting for families.")
    # a description with no organization stays as it was: the region's weather, a title naming our side
    assert names_our_place("north texas weather: storms possible thursday", "Rain moves in after midnight.")
    assert names_our_place("fort worth council approves budget", "The North Texas Tollway Authority was not part of the vote.")


def test_render_1139_a_video_set_in_grand_prairie_alone_needs_our_side_in_its_description():
    """Dec 22, render 1139: CBS Texas's "Grand Prairie church praying for a Christmas miracle" ("Joy to the world may be a
    heavy lift this Christmas for Pastor Julius Bamibe.") was drafted as a link post: Grand Prairie spans Dallas, Tarrant and
    Ellis counties, most of it in Dallas County. Set there alone, a video is ours only when its description says so."""
    from ftworthtv.sources.youtube import names_our_place
    title = "Grand Prairie church praying for a Christmas miracle"
    assert not names_our_place(title, "Joy to the world may be a heavy lift this Christmas for Pastor Julius Bamibe.")
    assert names_our_place(title, "The church near the Arlington city line serves families from Tarrant County.")
    assert names_our_place("Arlington and Grand Prairie police search for a driver after a chase", "")
    assert names_our_place("Fort Worth church praying for a Christmas miracle", "")


def test_render_1222_a_trade_booming_across_the_region_is_a_trend_feature():
    """Dec 24, render 1222: NBC 5's "North Texas estate sales boom as shoppers hunt for bargains and profits" (downsizing baby
    boomers fuel the estate-sale business; nothing on our side) was drafted as a link post: a video goes out only when it is
    clearly Fort Worth news, and a trade booming across the region, told through its shoppers, is a trend feature."""
    from ftworthtv.sources.youtube import regional_trend_feature, wanted_title
    nbc = {"name": "NBC 5 DFW", "title_must_name_place": True}
    title = "North Texas estate sales boom as shoppers hunt for bargains and profits | NBCDFW"
    desc = ("While homes are sitting on the market longer, demand for what’s inside is growing. Downsizing baby boomers are "
            "fueling the estate sale business, creating opportunities for bargain hunters and resellers looking to supplement "
            "their income.")
    assert regional_trend_feature(title, desc)
    assert not wanted_title(nbc, title, {}, desc)
    for t in ("Thrift shopping booms in North Texas as prices climb", "DFW resale market is booming",
              "Holiday shoppers flock to North Texas outlet malls", "North Texas buyers scramble for last-minute deals"):
        assert regional_trend_feature(t, ""), t
    # the trend on our side is ours; news about the trade, a game, the weather and a loud boom are not trend features
    assert not regional_trend_feature(title, "Estate sale companies in Fort Worth say they are busier than ever.")
    assert not regional_trend_feature("Fort Worth estate sales boom as shoppers hunt for bargains", "")
    for t in ("North Texas estate sale scams boom as shoppers hunt for bargains",
              "Police warn North Texas shoppers looking for deals on Facebook Marketplace",
              "North Texas stores close early as shoppers look for last-minute gifts",
              "Loud boom heard across North Texas", "Thunder booms as storms roll across North Texas",
              "Stars' power play booms in win over Blues", "North Texas weather: storms possible thursday"):
        assert not regional_trend_feature(t, ""), t
    assert wanted_title(nbc, "North Texas weather: storms possible thursday", {}, "")


def test_render_1389_a_meet_the_maker_video_is_a_profile_not_news():
    """Dec 28, render 1389: the City of Arlington's "Meet the Artist Behind Arlington’s New ‘Touched by Time’ Sculpture | Justin
    Ginsberg" was drafted as a link post; the sculpture's dedication went out Dec 18. A video about the maker behind a thing is
    a profile, a feature, and a video only goes out as news."""
    from pathlib import Path

    import yaml
    from ftworthtv.sources.youtube import maker_profile, wanted_title
    cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "sources.yaml").read_text(encoding="utf-8"))
    found = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("name") == "City of Arlington" and x.get("id"):
                found.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(cfg)
    arlington = found[0]
    assert not wanted_title(arlington, "Meet the Artist Behind Arlington’s New ‘Touched by Time’ Sculpture | Justin Ginsberg")
    for profile in ("The artists behind Arlington's newest mural", "New mural downtown | The artist behind it",
                    "Meet the family who has run this Arlington bakery for 40 years", "Meet the team behind the Arlington Christmas parade"):
        assert maker_profile(profile) and not wanted_title(arlington, profile), profile
    # news stays news
    for news in ("Arlington dedicates new 'Touched by Time' sculpture downtown", "Meet the zoo's newest elephant calf",
                 "Meet the new owners of the Fort Worth Stockyards", "Woman behind the wheel in fatal Fort Worth crash charged",
                 "Police: man behind string of Arlington break-ins arrested"):
        assert not maker_profile(news), news
    assert wanted_title(arlington, "Arlington dedicates new 'Touched by Time' sculpture downtown")
    assert wanted_title({"title_must_name_place": True}, "Woman behind the wheel in fatal Fort Worth crash charged")
