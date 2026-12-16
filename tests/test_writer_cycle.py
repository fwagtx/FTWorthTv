"""Lessons from the first session-publishing cycles (Nov 19): what the template writer got wrong and must not again."""
from datetime import datetime, timedelta, timezone

from ftworthtv.models import Story
from ftworthtv.writer import _sentences, charge_phrase, template_copy

HILLWOOD = ("Strong demand drives continued development as Hillwood advances an industrial pipeline totaling 8.9 million square feet "
            "FORT WORTH, Texas (November 19, 2026) — Responding to sustained demand for Class A industrial space in North Texas, Hillwood "
            "today announced plans to develop two speculative industrial buildings totaling 354,593 square feet at AllianceTexas. "
            "Alliance Westport 41 (200,328 …")
DALLAS = ('The City of Dallas is investigating whether statistics showing a drop in violent crime may be inaccurate. Dallas is running an '
          'audit on potential errors in crime reporting. On Tuesday, Dallas City Auditor Rory Galter confirmed the city is investigating if '
          'crime statistics in the city may be inaccurate. "We are aware of possible incorrect reporting of crimes. This was identified in '
          'our entrance conference with the Dallas Police Department," the email read. Galter explained to city leaders on Tuesday that it '
          'is currently unknown how widespread the potential inaccuracies are.')


def test_all_caps_press_release_title_becomes_a_sentence_with_names_cased_from_the_text(settings, now):
    story = Story(id="h1", source="Fort Worth Business Press", source_kind="rss",
                  title="HILLWOOD EXPANDS ALLIANCETEXAS INDUSTRIAL PIPELINE WITH TWO NEW SPECULATIVE BUILDINGS", summary=HILLWOOD,
                  url="https://fortworthbusiness.com/x", published=now - timedelta(hours=1), category_hint="business", extra={"scope": "local"})
    copy = template_copy(story, settings, now)
    assert copy.headline == "Hillwood expands AllianceTexas industrial pipeline with two new speculative buildings"
    assert "TWO" not in copy.caption and "Alliancetexas" not in copy.caption


def test_a_caption_never_cuts_a_quote_in_half():
    sents = _sentences(DALLAS)
    assert sents and all(s.count('"') % 2 == 0 for s in sents)
    assert any("entrance conference" in s for s in sents)       # the quote is kept whole, not dropped


def test_wanted_charges_read_as_charges():
    assert charge_phrase("Aggravated Robbery") == "for aggravated robbery"
    assert charge_phrase("Failure to Comply, Sex Offender") == "on a sex offender failure-to-comply charge"
    assert charge_phrase("Aggravated Assault, Parole Violation") == "for aggravated assault and parole violation"


def test_a_newsrooms_donation_pitch_never_becomes_a_caption_sentence():
    text = ("Matt Krause, soon to be the only Republican on the county's commissioners court, called the midterm election a wake-up call "
            "for the party. The election is over, but the work of holding Texas officials accountable is just beginning. Help us pursue "
            "the truth. Every gift makes a difference. Matt Krause has spent his entire political career in conservative majorities.")
    sents = _sentences(text)
    assert sents and not any("accountable" in s or "gift" in s for s in sents)


def test_an_abbreviation_does_not_end_the_first_sentence():
    from ftworthtv.writer import _first_sentence
    assert _first_sentence("The 4-year-old students at Primrose School of N.E. Fort Worth collected 300 cans for Mission Arlington. More follows.") == \
        "The 4-year-old students at Primrose School of N.E. Fort Worth collected 300 cans for Mission Arlington."


def test_a_columnists_rhetoric_is_not_a_caption_sentence():
    text = ("It would be comforting if Republicans could tell themselves their state had been Californian, but that is not what the data show. "
            "You only search for moral victories when you lose. After the midterms, Republicans stumbled looking for one. "
            "What if the loss was not just a loss for Republicans? Texas added 2.1 million residents between 2020 and 2025, the census estimates.")
    sents = _sentences(text)
    assert "Texas added 2.1 million residents between 2020 and 2025, the census estimates." in sents
    assert not any(x.endswith("?") or "You " in x or x.startswith("It would be") for x in sents)


def test_a_photo_caption_is_never_a_caption_sentence():
    from ftworthtv.writer import _first_sentence
    text = ("Dallas Cowboys quarterback Dak Prescott (4) looks to pass against the Tennessee Titans during the fourth quarter at Nissan Stadium "
            "Thursday, Dec. 29, 2022, in Nashville, Tenn. The Cowboys travel to Nashville on Sunday with a new defensive play-caller, the team said Friday.")
    assert _sentences(text) == ["The Cowboys travel to Nashville on Sunday with a new defensive play-caller, the team said Friday."]
    assert _first_sentence(text) == ""                         # the lead is the figure caption: no sentence, not that one


def test_a_stations_teaser_line_is_not_a_caption_and_the_nut_graf_does_not_open_it():
    assert _sentences("Here are the latest updates from the KVUE Weather Impact Team.") == []
    text = ("The effort is being spearheaded by city council member Michael Crain, United Way of Tarrant County and Junior League of Fort Worth. "
            "Earlier this month, Fort Worth City Council member Michael Crain announced a citywide initiative to volunteer 500,000 hours as a community by April of next year.")
    sents = _sentences(text)
    assert sents[0].startswith("Earlier this month") and sents[1].startswith("The effort is being spearheaded")


def test_a_feed_item_with_nothing_to_say_is_skipped_not_posted_as_its_headline(settings, now):
    from ftworthtv.models import Story
    from ftworthtv.writer import write_copy
    settings.writer = "template"
    bare = Story(id="k", source="KXAN Austin", source_kind="rss", title="Beyond the pills: Texas veterans search for PTSD relief", summary="", url="https://x/k")
    copy, writer = write_copy(bare, settings, now)
    assert copy.skip and copy.skip_reason.startswith("no summary to post")
    told = Story(id="t", source="KXAN Austin", source_kind="rss", title="Beyond the pills: Texas veterans search for PTSD relief",
                 summary="Texas veterans are turning to therapy programs and service dogs as alternatives to medication, the station found.", url="https://x/t")
    copy, writer = write_copy(told, settings, now)
    assert not copy.skip


def test_an_imagn_dateline_caption_is_never_a_caption_sentence():
    from ftworthtv.writer import _first_sentence
    text = ("Nov 15, 2026; Arlington, Texas, USA; Dallas Cowboys defensive coordinator Christian Parker looks on from the sidelines during the game "
            "between the Cowboys and the 49ers at AT&T Stadium. Mandatory Credit: Jerome Miron-Imagn Images. "
            "Parker said Friday he was disappointed to lose play-calling duties but would keep his focus on the team.")
    assert _sentences(text) == ["Parker said Friday he was disappointed to lose play-calling duties but would keep his focus on the team."]
    assert _first_sentence(text) == ""


def test_an_editors_note_is_not_a_caption_sentence():
    text = ("Editor's note: The top Fort Worth news of the week includes sudden shutters and a grand holiday opening. "
            "Read on for our hottest headlines of the week, then plan some festive weekend fun here.")
    assert _sentences(text) == []


def test_a_residents_first_person_essay_is_not_a_caption():
    from ftworthtv.filters import column_label
    assert column_label("Where I Live: Ryanwood resident calls for more city support in east Fort Worth")
    text = ("I typically start my mornings either walking my dogs or running through my neighborhood, Ryanwood, and its Sunset Hills Park. "
            "My wife, Ashlynn, and I moved to this east Fort Worth neighborhood in September 2021. "
            "The city has promised more lighting for Sunset Hills Park by spring, a spokesperson said.")
    assert _sentences(text) == ["The city has promised more lighting for Sunset Hills Park by spring, a spokesperson said."]


def test_a_series_blurb_is_not_a_caption_sentence():
    text = ("William Thorburn's Fish for Life Foundation awards scholarships to help area students cover the cost of higher education. "
            "52 Faces of Community is a Fort Worth Report weekly series spotlighting local unsung heroes. "
            "It is sponsored by Central Market, H-E-B and JPS Health Network.")
    assert _sentences(text) == ["William Thorburn's Fish for Life Foundation awards scholarships to help area students cover the cost of higher education."]


def test_a_ledes_question_stays_when_the_next_sentence_refers_to_it():
    text = ("As more data centers come to Texas, who gets a say in how much water they use? "
            "Democrat Clayton Tucker made that question part of his winning campaign for Texas agriculture commissioner.")
    assert _sentences(text) == ["As more data centers come to Texas, who gets a say in how much water they use?",
                                "Democrat Clayton Tucker made that question part of his winning campaign for Texas agriculture commissioner."]
    alone = "Democrat Clayton Tucker made that question part of his winning campaign for Texas agriculture commissioner."
    assert _sentences(alone) == []                       # "that question" with no question before it is a cut
    rhetorical = "Have you ever wondered where your water comes from? The city council approved a new reservoir plan on Tuesday night."
    assert _sentences(rhetorical) == ["The city council approved a new reservoir plan on Tuesday night."]


def test_at_the_meeting_does_not_open_a_caption():
    text = ("At the meeting, the commission considered residential platting requirements, commercial property redevelopment and city-owned right-of-way. "
            "The Fort Worth City Plan Commission unanimously approved two waiver requests related to subdivisions.")
    sents = _sentences(text)
    assert sents[0].startswith("The Fort Worth City Plan Commission") and sents[1].startswith("At the meeting")


def test_a_meeting_recap_more_than_a_week_old_is_skipped(settings, now):
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.writer import stale_meeting_recap, write_copy
    settings.writer = "template"
    old = Story(id="c", source="Fort Worth Report", source_kind="rss", title="Colleyville City Council considering pet resort permit", url="https://x/c",
                published=datetime(2026, 11, 22, 0, 20, tzinfo=timezone.utc),
                summary=("Editor's note: To learn more about how the transcript that informed this report was created, visit our site. "
                         "A proposed All American Pet Resorts on Colleyville Boulevard dominated the Nov. 4 Colleyville City Council meeting, "
                         "drawing hours of debate from residents, competing business owners, attorneys and council members."))
    assert stale_meeting_recap(old, now)
    copy, _ = write_copy(old, settings, now)
    assert copy.skip and copy.skip_reason == "a meeting recap more than a week old"
    fresh = Story(id="f", source="Fort Worth Report", source_kind="rss", title="Fort Worth council approves budget", url="https://x/f",
                  published=datetime(2026, 11, 22, 0, 20, tzinfo=timezone.utc),
                  summary="The Fort Worth City Council approved the budget at its Nov. 18 meeting after hours of debate, the city said.")
    upcoming = Story(id="u", source="Fort Worth Report", source_kind="rss", title="Council to vote on budget", url="https://x/u",
                     published=datetime(2026, 11, 22, 0, 20, tzinfo=timezone.utc),
                     summary="The Fort Worth City Council will take up the budget at its Dec. 2 meeting, the city said Friday.")
    assert not stale_meeting_recap(fresh, now) and not stale_meeting_recap(upcoming, now)


def test_a_nut_graf_about_programs_moves_and_a_repeated_figure_is_dropped():
    text = ("The city programs highlighted use $7 million of general and state funds to target homeless status among different demographics. "
            "The city outlined its current strategies in curbing homelessness during a Human Relations Commission meeting earlier this month. "
            "Highlighted initiatives include the Rapid Exit, High Impact and Flower Brewer Bridge programs. "
            "The city has $7 million in general and state funds to allow flexibility and piloting of innovative programs.")
    sents = _sentences(text)
    assert sents[0].startswith("The city outlined its current strategies")
    assert sum("$7 million" in s for s in sents) == 1


def test_a_cut_off_wire_recap_keeps_its_first_complete_clause(settings, now):
    """Nov 21: WFAA Sports' AP recaps (Mavericks 110-100, FC Dallas 3-0) came with 165-character teasers ending in "...";
    the article fetch was skipped as long enough and the writer found no sentence, so both went unposted."""
    from ftworthtv.models import Story
    from ftworthtv.writer import cut_off, salvage_lead, write_copy
    lead = ("Kyrie Irving scored 25 points and Cooper Flagg had 22 points, eight rebounds and six assists as the Dallas "
            "Mavericks used a late 11-0 run to beat the Los Angeles...")
    assert cut_off(lead) and not cut_off("The council voted 5-4.")
    assert salvage_lead(lead) == "Kyrie Irving scored 25 points and Cooper Flagg had 22 points."
    assert salvage_lead("Joaquín Valiente scored two second-half goals in a 2-minute span, Samuel Sarver added a stoppage-time "
                        "goal and FC Dallas beat the Portland Timbers 3-0 in Game 1...") == \
        "Joaquín Valiente scored two second-half goals in a 2-minute span."
    # a cut inside an appositive leaves a subject without its verb: nothing to salvage
    assert salvage_lead("Dak Prescott, who threw for 300 yards and three touchdowns, led the Cowboys past the...") == ""
    # a cut right after the score loses only the day (Nov 26, render 279)
    assert salvage_lead("Dak Prescott, who threw for 300 yards and three touchdowns, led the Cowboys past the Eagles 31-24 on...") == \
        "Dak Prescott, who threw for 300 yards and three touchdowns, led the Cowboys past the Eagles 31-24."
    story = Story(id="mavs", source="WFAA Sports", source_kind="rss", category="sports", url="https://www.wfaa.com/article/syndication/x",
                  title="Kyrie Irving scores 25, Cooper Flagg 22 as the Mavericks top the Clippers 110-100", summary=lead, published=now)
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert not copy.skip and "Cooper Flagg had 22 points." in copy.caption


def test_a_cut_off_news_lead_is_not_trimmed_into_a_different_story(settings, now):
    from ftworthtv.models import Story
    from ftworthtv.writer import write_copy
    story = Story(id="fire", source="WFAA", source_kind="rss", category="breaking", url="https://www.wfaa.com/article/news/x",
                  title="Crews contain apartment fire in east Fort Worth",
                  summary="The fire at the apartment complex on East Lancaster Avenue was contained within an hour, but two firefighters were taken to...",
                  published=now)
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert copy.skip and "only a headline" in copy.skip_reason      # never "The fire ... was contained within an hour." alone


def test_the_lead_limit_never_ends_a_sentence_on_a_middle_initial():
    """Render 115, Nov 22: the Arlington pastor caption ended 'After a four-day trial before U.S. District Judge Mark T.'"""
    from ftworthtv.writer import _sentences
    summary = ("A jury found an Arlington pastor guilty on conspiracy and wire fraud charges in a real estate and investment scheme. "
               "Sentencing is March 4, 2027. A federal jury found an Arlington pastor guilty of orchestrating a real estate and "
               "investment fraud scheme that impacted more than 70 victims in the United States, Colombia, Mexico, and the Dominican "
               "Republic, according to the U.S. Attorney's Office. After a four-day trial before U.S. District Judge Mark T. Pittman, "
               "the jury found 53-year-old Richard Reinaldo Garcia, a pastor at several churches in Arlington, guilty on Thursday of "
               "one count of conspiracy to commit wire fraud and three counts of wire fraud.")
    out = _sentences(summary)
    assert out and not any(s.endswith(" T.") for s in out)


CBS_TCU_SUMMARY = ("The move came a day after a 38-17 loss to No. 2 Utah in its home finale. Updated on: November 22, 2026 / 12:51 PM CST / "
                   "CBS/AP CBS Sports Texas has independently confirmed that Texas Christian University fired head football coach Sonny Dykes, "
                   "four years after Dykes led the Horned Frogs to a CFP championship game in his first season in Fort Worth. The Horned Frogs "
                   "were just 5-6 a day after a 38-17 loss to No. 2 Utah in its home finale. The Frogs' five losses before that had all been "
                   "one-score games against Power Four opponents, and by a combined 25 points. The Frogs were coming off back-to-back 9-4 "
                   "seasons when Dykes got a multi-year extension in April.")


def test_cbs_update_stamp_and_attribution_do_not_cost_the_lead():
    """Nov 22, render 122: the CBS lead ('...has independently confirmed that TCU fired Sonny Dykes') was 221 characters with
    its attribution and an 'Updated on:' stamp glued on, so it was dropped and the caption opened 'The Frogs' five losses
    before that...'."""
    from ftworthtv.writer import _sentences
    sents = _sentences(CBS_TCU_SUMMARY)
    assert sents[0].startswith("Texas Christian University fired head football coach Sonny Dykes")
    assert not any("Updated on" in s or "CBS/AP" in s or "has independently confirmed" in s for s in sents)
    assert "before that" not in sents[0]


def test_a_dangling_back_reference_never_opens_the_caption():
    from ftworthtv.writer import _sentences
    sents = _sentences("The Frogs' five losses before that had all been one-score games against Power Four opponents. "
                       "The Frogs were coming off back-to-back 9-4 seasons when Dykes got a multi-year extension in April.")
    assert sents[0].startswith("The Frogs were coming off")


def test_archive_replays_are_dropped_and_live_watch_posts_are_not():
    from ftworthtv.filters import archive_replay
    assert archive_replay("Watch the breaking news, coverage of President JFK's assassination in Dallas as it happened in 1963")
    assert archive_replay("From the archives: Fort Worth's 1971 Stockyards fire")
    assert not archive_replay("WATCH: Fort Worth police chase ends in crash on I-35W")
    assert not archive_replay("Watch party for TCU-Texas Tech set for Sundance Square")


def test_an_arrest_on_a_traffic_stop_is_crime_not_traffic():
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story
    def cat(title):
        return infer_category(Story(id="x", title=title, url="u", source="FOX 4", source_kind="rss", summary=""))
    assert cat("North Texas traffic stop leads to arrest of armed man accused of soliciting 15-year-old on Snapchat") == "crime"
    assert cat("City solicits bids for new Northside library") != "crime"
    assert cat("Runner in cardiac arrest saved by off-duty nurses at Cowtown Marathon") != "crime"


def test_firing_a_coach_is_an_event_and_apps_are_never_photo_subjects():
    from ftworthtv.images.subject import entities, happened
    assert happened("TCU fires Sonny Dykes four years after making CFP championship game")
    assert happened("Cowboys part ways with defensive coordinator")
    assert happened("Rangers dismiss hitting coach after losing season")
    assert not happened("TCU coach Sonny Dykes talks bowl hopes before Texas Tech")
    names = entities("North Texas traffic stop leads to arrest of armed man accused of soliciting 15-year-old on Snapchat")
    assert not any("snapchat" in n.lower() for n in names)


def test_a_text_date_on_commons_cannot_pass_a_date_bar(settings, monkeypatch):
    """Nov 22, render 123: Commons gave DateTimeOriginal as 'July 11, 2016', which sorted after '2026-11-08' letter by
    letter, so a 2016 photo of Sonny Dykes in a Cal polo went on 'TCU fires Sonny Dykes'."""
    from ftworthtv.images import providers
    old = providers.PhotoCandidate(id="commons-50477992", url="https://x/a.jpg", credit="Photo: A", license="wikimedia-cc",
                                   provider="wikimedia", source_url="https://commons.wikimedia.org/wiki/File:Sonny_Dykes_at_2016_Bay_Area_College_Football_Media_Day.jpg",
                                   title="Sonny Dykes at 2016 Bay Area College Football Media Day", taken="July 11, 2016")
    undated_name = providers.PhotoCandidate(id="commons-2", url="https://x/b.jpg", credit="Photo: B", license="wikimedia-cc",
                                            provider="wikimedia", source_url="https://commons.wikimedia.org/wiki/File:Sonny_Dykes_2019.jpg",
                                            title="Sonny Dykes 2019", taken="2026-11-20")
    fresh = providers.PhotoCandidate(id="commons-3", url="https://x/c.jpg", credit="Photo: C", license="wikimedia-cc",
                                     provider="wikimedia", source_url="https://commons.wikimedia.org/wiki/File:Sonny_Dykes_TCU_Utah.jpg",
                                     title="Sonny Dykes TCU Utah", taken="21 November 2026")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[old, undated_name]]))
    assert providers.find_photo("fresh:Sonny Dykes", settings, fallback=False, taken_after="2026-11-08") is None
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[old, undated_name, fresh]]))
    assert providers.find_photo("fresh:Sonny Dykes", settings, fallback=False, taken_after="2026-11-08").id == "commons-3"
    assert providers.iso_date("July 11, 2016") == "2016-07-11" and providers.iso_date("2016:07:11 14:22:05") == "2016-07-11"
    assert providers.iso_date("unknown") == ""


def test_national_rankings_lists_are_dropped_unless_a_local_team_is_named():
    from ftworthtv.filters import rankings_list
    assert rankings_list("Coaches Poll top 25: Texas, Tennessee climb; UCLA, Indiana tumble in college football rankings")
    assert rankings_list("NFL Power Rankings Week 12: Chiefs climb")
    assert not rankings_list("TCU falls out of AP Top 25 after loss to Utah")
    assert not rankings_list("Cowboys climb in NFL power rankings after win over Eagles")


def test_a_name_that_starts_with_a_number_keeps_it():
    """Nov 22, render 124: "'Holiday in the Park' kicks off at Six Flags Over Texas" searched for "Flags Over Texas"."""
    from ftworthtv.images.subject import entities
    assert "Six Flags Over Texas" in entities("'Holiday in the Park' kicks off at Six Flags Over Texas with new lights")
    assert "Fort Worth" in " ".join(entities("Two Fort Worth men charged in Northside robbery"))
    assert not any(n.lower().startswith("two ") for n in entities("Two Fort Worth men charged in Northside robbery"))


def test_a_schools_change_in_leadership_release_is_the_firing_already_posted():
    """Nov 22: TCU Athletics' 'TCU Football Announces Change in Leadership' came an hour after 'TCU fires Sonny Dykes'."""
    from ftworthtv.filters import same_personnel_news
    posted = "TCU fires Sonny Dykes four years after making CFP championship game"
    lead = ("TCU Director of Intercollegiate Athletics Mike Buddie announced Sunday that head football coach Sonny Dykes "
            "has been relieved of his duties.")
    assert same_personnel_news("TCU Football Announces Change in Leadership", lead, posted)
    assert not same_personnel_news("TCU Football Announces Change in Leadership", "", posted)          # nothing to tie it yet
    assert not same_personnel_news("TCU names Jim Smith interim coach after firing Sonny Dykes", lead, posted)   # a hire is news
    assert not same_personnel_news("TCU Football Announces Change in Leadership", lead, "Sonny Dykes talks bowl hopes")


def test_a_word_capitalised_by_a_colon_is_not_a_subject_and_mid_headline_names_keep_their_adjective():
    """Nov 22, render 126: "Made in Tarrant: Gobble up barbecue at Big Bear's Smokehouse" searched for "Gobble" (a turkey
    photo could have passed) and for "Bear Smokehouse"."""
    from ftworthtv.images.subject import entities, plan_subject
    t = "Made in Tarrant: Gobble up barbecue at Big Bear’s Smokehouse"
    names = entities(t, "Big Bear’s Smokehouse in Haltom City smokes turkeys.")
    assert "Gobble" not in names and "Big Bear Smokehouse" in names
    assert plan_subject(t, "Big Bear’s Smokehouse in Haltom City smokes turkeys.", "food").primary != "Gobble"
    assert not any(n.lower().startswith("big") for n in entities("Big crash closes lanes on I-35W in north Fort Worth"))


def test_a_highlight_clip_page_is_skipped_and_clip_sentences_never_reach_a_caption(settings):
    """Nov 22, render 127: CBS Sports' 'Titans' Carnell Tate stuns Cowboys ...' opened 'Watch Titans rookie Carnell Tate
    score a wild 59-yard touchdown ...' (a clip we cannot show) and had 'the Tennessee Titans , stripping'."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.writer import _sentences, write_copy
    summary = ("Watch Titans rookie Carnell Tate score a wild 59-yard touchdown after the Cowboys failed to touch him down during "
               "Sunday's game. The Dallas Cowboys made a change on defense ahead of their matchup with the Tennessee Titans , "
               "stripping defensive coordinator Christian Parker of play-calling duties and handing them to Mike Pettine.")
    story = Story(id="t", title="Titans' Carnell Tate stuns Cowboys with one of NFL season's strangest touchdowns", url="u",
                  source="CBS Sports", source_kind="rss", summary=summary, category="sports")
    copy, _ = write_copy(story, settings, datetime(2026, 11, 22, 20, 44, tzinfo=timezone.utc), force_template=True)
    assert copy.skip and "clip" in copy.skip_reason
    sents = _sentences("The Cowboys won 30-17. Check out the play here: Prescott to Lamb for 40 yards on third down. "
                       "Dallas moved to 7-4 with the win over the Tennessee Titans , their third straight.")
    assert not any(s.lower().startswith("check out") for s in sents)
    assert any("Tennessee Titans, their third straight" in s for s in sents)
    assert not _sentences("Watch out for ice on bridges tonight across Tarrant County, officials said.") == []   # "watch out" is advice


def test_caricatures_and_opinion_art_are_not_photos():
    """Nov 22, render 128: 'Medicare' found DonkeyHotey's 'Dr. Oz Is In Charge of Your Medicare and Medicaid. You Better
    Watch Out!' (captioned 'Medicare for All Sucks, Go Trumpcare!') for a Medicare counseling story."""
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    oz = PhotoCandidate(id="commons-1", url="u", credit="Photo: DonkeyHotey via Wikimedia Commons (CC BY-SA 2.0)", license="wikimedia-cc",
                        provider="wikimedia", source_url="https://commons.wikimedia.org/wiki/File:Dr._Oz_Is_In_Charge_of_Your_Medicare_and_Medicaid._You_Better_Watch_Out!.jpg",
                        title="Dr. Oz Is In Charge of Your Medicare and Medicaid. You Better Watch Out!")
    assert not_a_photo(oz)
    cartoon = PhotoCandidate(id="commons-2", url="u", credit="Photo: A via Wikimedia Commons", license="wikimedia-cc", provider="wikimedia",
                             source_url="https://commons.wikimedia.org/wiki/File:Medicare_editorial_cartoon.jpg", title="Medicare editorial cartoon")
    assert not_a_photo(cartoon)
    card = PhotoCandidate(id="commons-3", url="u", credit="Photo: B via Wikimedia Commons", license="wikimedia-cc", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/wiki/File:Tarrant_County_Courthouse_2019.jpg", title="Tarrant County Courthouse 2019")
    assert not not_a_photo(card)


def test_press_releases_are_dropped_and_a_bar_foundation_is_not_food():
    """Nov 22, render 128: FW Business Press reprinted 'TCYLA is pleased to announce that it has been awarded a grant from
    the Texas Bar Foundation', filed as food because of 'Bar'."""
    from ftworthtv.filters import infer_category, press_release
    from ftworthtv.models import Story
    title = ("Tarrant County Young Lawyers Association Receives Grant from Texas Bar Foundation for Legal Information Clinic for "
             "Local Social Workers")
    summary = ("The Tarrant County Young Lawyers Association (TCYLA) is pleased to announce that it has been awarded a grant from the "
               "Texas Bar Foundation to support a Legal Information Clinic for Social Workers.")
    assert press_release(title, summary)
    assert not press_release("Fort Worth council approves new library", "The council voted 9-0 on Tuesday.")
    assert infer_category(Story(id="x", title=title, url="u", source="FWBP", source_kind="rss", summary=summary)) != "food"


def test_a_caricaturists_work_is_not_a_photo_whatever_its_file_name():
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    plain = PhotoCandidate(id="commons-4", url="u", credit="Photo: DonkeyHotey via Wikimedia Commons (CC BY 2.0)", license="wikimedia-cc",
                           provider="wikimedia", source_url="https://commons.wikimedia.org/wiki/File:Mehmet_Oz.jpg", title="Mehmet Oz")
    assert not_a_photo(plain)


def test_a_demonstrative_opener_needs_the_sentence_before_it():
    """Nov 22, render 129: 'That involves the West Fork and Parker County public utility agencies.' followed a sentence
    that was dropped for length, so 'that' pointed at nothing in the caption."""
    from ftworthtv.writer import _sentences
    long = ("The water district is engaging in conversations with officials from regional planning groups consisting of counties "
            "and municipalities across Wise and Parker counties, chief engineering officer Rachel Ickert shared with board directors Tuesday.")
    text = ("The Tarrant Regional Water District's service area could expand as communities west of the county grow. " + long +
            " That involves the West Fork and Parker County public utility agencies. While yet to be officially established, "
            "13 municipalities have expressed interest in joining the Parker County regional utility, a commissioner said.")
    sents = _sentences(text)
    assert not any(s.startswith("That involves") for s in sents)
    kept = _sentences("Fort Worth will close two pools next summer for repairs. That means families will have to drive farther to swim.")
    assert any(s.startswith("That means") for s in kept)


def test_a_house_fire_is_breaking_news_and_takes_a_picture_of_the_fire_or_none():
    """Nov 22, render 131: WFAA's 'Fort Worth firefighters battle large 2-story house fire' was filed as 'other' and got a
    library photo of a parked Fort Worth Fire rescue truck, a stand-in for a fire that happened."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import happened
    from ftworthtv.models import Story
    t = "Fort Worth firefighters battle large 2-story house fire"
    st = Story(id="x", title=t, url="u", source="WFAA", source_kind="rss",
               summary="Photos of the fire showed flames coming up through the roof of the home. Officials say no injuries were reported.")
    assert infer_category(st) == "breaking"
    assert happened(t)
    assert happened("Apartment fire displaces 12 families in east Fort Worth")
    assert not happened("Fort Worth Fire Department hiring new recruits for spring academy")


def test_in_game_score_updates_are_dropped_but_a_halftime_show_is_not():
    """Nov 22: 'Dominant Cowboys offense shines as they lead Titans 27-9 at halftime' was deferred by the sports cap to the
    next morning, when the game was long over."""
    from ftworthtv.filters import in_game_update
    assert in_game_update("Dominant Cowboys offense shines as they lead Titans 27-9 at halftime")
    assert in_game_update("Rangers lead Astros 4-1 after the third inning")
    assert in_game_update("Cowboys vs. Titans live updates: score, highlights")
    assert not in_game_update("Cowboys dominate Titans 51-30 as Dak Prescott accounts for 5 TDs")
    assert not in_game_update("Post Malone to headline Cowboys Thanksgiving halftime show")


def test_two_fort_worth_events_are_not_the_same_game():
    """Nov 22, render 132: same_game read 'Fort' and 'Worth' as two team names, so NBC 5's '2 minors killed, 3 others
    seriously injured after van crashes and catches fire in Fort Worth' and WFAA's house fire were dropped as the same
    story as a morning shooting post."""
    from ftworthtv.filters import same_game
    shooting = "1 man is dead after being shot following a fight in Fort Worth"
    assert not same_game("2 minors killed, 3 others seriously injured after van crashes and catches fire in Fort Worth", shooting)
    assert not same_game("Fort Worth firefighters battle large 2-story house fire", shooting)
    assert same_game("Arch Manning steps up as Longhorns blow out Arkansas", "No. 5 Texas avoids letdown, routs Arkansas 45-3")
    assert same_game("Cowboys dominate Titans 51-30 as Dak Prescott accounts for 5 TDs", "Prescott, Cowboys rout Titans 51-30")


def test_north_texas_news_is_not_a_unt_game():
    from ftworthtv.filters import same_game
    assert not same_game("North Texas man killed in Dallas crash", "North Texas woman shot in Dallas, police say")


def test_a_fire_or_gunfire_is_not_a_firing_and_a_city_is_not_a_person():
    """Nov 22, render 134: NBC 5's van crash ('... catches fire in Fort Worth') was dropped as the same news as 'Fort Worth
    firefighters battle large 2-story house fire': 'fire' read as a firing and 'Fort Worth' as a person."""
    from ftworthtv.filters import same_personnel_news as same
    assert not same("2 minors killed, 3 others seriously injured after van crashes and catches fire in Fort Worth", "",
                    "Fort Worth firefighters battle large 2-story house fire")
    assert not same("Police: shots fired at officer during chase", "Officer Jane Doe was not hurt.",
                    "Arlington fires police officer Jane Doe after investigation")
    lead = ("TCU Director of Intercollegiate Athletics Mike Buddie announced Sunday that head football coach Sonny Dykes "
            "has been relieved of his duties.")
    assert same("TCU Football Announces Change in Leadership", lead, "TCU fires Sonny Dykes four years after making CFP championship game")


def test_a_scorigami_story_is_the_game_already_posted_and_roundups_are_columns():
    """Nov 22, render 137: 'Cowboys vs. Titans ends in historic scorigami after late Tennessee touchdown' waited for the next
    day under the sports cap although the 51-30 final had gone out, and CBS's 'NFL Week 11 winners and losers' waited too."""
    from ftworthtv.filters import roundup_column, same_game
    assert same_game("Cowboys vs. Titans ends in historic scorigami after late Tennessee touchdown",
                     "Cowboys dominate Titans 51-30 as Dak Prescott accounts for 5 TDs")
    assert roundup_column("NFL Week 11 winners and losers: Cowboys offense makes history in get-right win, Steelers stumble")
    assert roundup_column("3 takeaways from the Cowboys' 51-30 win over the Titans")
    assert not roundup_column("Cowboys dominate Titans 51-30 as Dak Prescott accounts for 5 TDs")


def test_ends_in_alone_does_not_make_a_crime_story_a_game():
    from ftworthtv.filters import _sports_result, same_game
    assert not _sports_result("East Fort Worth altercation ends in deadly shooting, police say")
    assert not same_game("East Fort Worth altercation ends in deadly shooting, police say", "Arlington standoff ends in arrest after 4 hours")
    assert same_game("Cowboys vs. Titans ends in historic scorigami after late Tennessee touchdown",
                     "Cowboys dominate Titans 51-30 as Dak Prescott accounts for 5 TDs")


def test_a_grades_column_is_a_column():
    from ftworthtv.filters import roundup_column
    assert roundup_column("NFL Week 11 grades for every team: Cowboys earn 'A-' for high-flying win, Steelers nearly fail")
    from ftworthtv.filters import game_notes
    assert not roundup_column("Fort Worth ISD grades: TEA releases A-F ratings for district schools")
    assert not game_notes("Fort Worth ISD grades: TEA releases A-F ratings for district schools")
    assert not game_notes("Texas releases school report cards; see how Tarrant County districts did")
    assert game_notes("Cowboys vs. Titans grades: Dak Prescott earns an A in a 51-30 rout")


def test_a_bare_cbs_date_stamp_is_stripped():
    """Nov 22, render 143: 'November 22, 2026 / 7:52 PM CST / CBS Texas A high-speed incident on Highway 360 ...'."""
    from ftworthtv.writer import _sentences
    text = ("A high-speed incident on Highway 360 in Arlington ends in a fiery crash, sending one driver to the hospital on Sunday. "
            "November 22, 2026 / 7:52 PM CST / CBS Texas The Arlington Police Department said officers were conducting speed "
            "enforcement along Hwy. 360 around 3:30 p.m. when they clocked a Chevrolet Malibu.")
    sents = _sentences(text)
    assert not any("CST" in s or "CBS Texas" in s for s in sents)
    assert any(s.startswith("The Arlington Police Department said") for s in sents)


def test_a_price_drop_or_a_grant_win_is_not_a_game_that_happened():
    """Nov 22, render 144: 'Gas prices drop ahead of Thanksgiving, but fewer Texans are hitting the road' counted as an
    event ('drop' is a game result word, and 'Texans' read as the NFL team), so no topic photo could be used."""
    from ftworthtv.images.subject import happened
    assert not happened("Gas prices drop ahead of Thanksgiving, but fewer Texans are hitting the road")
    assert not happened("Fort Worth wins $5 million grant for trails")
    assert not happened("Texas tops list of states with most new residents")
    assert happened("TCU Falls to Utah in Home Finale")
    assert happened("Cowboys drop to 5-6 after loss in Philadelphia")
    assert happened("Texans beat Colts 24-17")


def test_routine_postgame_pressers_are_not_news():
    from ftworthtv.filters import routine_presser
    assert routine_presser("Jerry Jones: Postgame #TENvsDAL | Dallas Cowboys 2026")
    assert routine_presser("Dak Prescott: Postgame Week 11 #TENvsDAL")
    assert not routine_presser("Fort Worth police chief press conference on Sunday shooting")   # news, not routine
    assert routine_presser("Mike McCarthy press conference: Cowboys coach on the Titans game")
    assert not routine_presser("Watch: Fort Worth Zoo welcomes baby giraffe")


def test_a_gas_price_story_gets_a_gas_photo_or_none_and_thanksgiving_as_a_date_is_not_a_subject():
    """Nov 22, render 144: 'Gas prices drop ahead of Thanksgiving ...' would have fallen to the Thanksgiving turkey or the
    Capitol: the library has no gas photo, and 'ahead of Thanksgiving' is when, not what."""
    from ftworthtv.images.library import topic_excluded, topics_for
    t = "Gas prices drop ahead of Thanksgiving, but fewer Texans are hitting the road"
    assert topics_for(t.lower(), "business", "texas", title=t) == ["gas"]
    assert topic_excluded("thanksgiving", t)
    # Nov 26: a meal served, a giveaway or a drive on the holiday is a happening; the holiday table is the greeting's picture only
    assert topic_excluded("thanksgiving", "Food bank hands out turkey dinners ahead of Thanksgiving")
    assert "thanksgiving" not in topics_for("thanksgiving dinner served to 500 at fort worth shelter", "community", "local",
                                            title="Thanksgiving dinner served to 500 at Fort Worth shelter")
    assert "thanksgiving" in topics_for("happy thanksgiving fort worth", "community", "local", title="Happy Thanksgiving Fort Worth")
    # Nov 26, render 277: a game, a halftime show or a concert on the holiday is a happening; the turkey plate never stands in
    h = "Goo Goo Dolls' Halftime Show at the Chiefs vs. Bills Thanksgiving Game"
    assert topic_excluded("thanksgiving", h)
    assert "thanksgiving" not in topics_for(h.lower(), "sports", "national", title=h)
    assert "christmas" not in topics_for("christmas concert at bass hall", "culture", "local", title="Christmas concert at Bass Hall")


def test_a_gas_price_story_searches_for_a_gas_station_not_a_dinner_table():
    """Nov 22, render 146: the gas story's beat search was 'Thanksgiving dinner table' and found a Flickr photo of
    strangers at a family table."""
    from ftworthtv.models import Story
    from ftworthtv.writer import topic_image_query
    st = Story(id="g", title="Gas prices drop ahead of Thanksgiving, but fewer Texans are hitting the road", url="u", source="KXAN",
               source_kind="rss", summary="Gas prices are falling fast ahead of Thanksgiving, but AAA expects fewer Texans on the road.")
    assert topic_image_query(st, "Fort Worth skyline") == "gasoline pump nozzle fueling car"
    st2 = Story(id="h", title="Food bank hands out 2,000 Thanksgiving turkeys in east Fort Worth", url="u", source="FWR",
                source_kind="rss", summary="Volunteers handed out turkeys and sides ahead of Thanksgiving.")
    assert "turkey" not in topic_image_query(st2, "Fort Worth skyline")    # Nov 26: the giveaway is the picture, or none


def test_team_highlight_reels_are_not_news():
    from ftworthtv.filters import highlight_reel
    assert highlight_reel("George Pickens' Best Plays from 102-yard game | Week 11 Highlights")
    assert highlight_reel("Javonte Williams' Best plays from 2-TD game vs. Titans | Week 11 Highlights")
    assert not highlight_reel("Fort Worth police release video of Sunday chase on I-35W")


def test_a_holiday_light_show_takes_a_picture_of_the_lights_or_none():
    """Nov 23, render 150: 'Christmas in the Garden returns to Fort Worth Botanic Garden' came with the garden's arbors on a
    sunny October day in 2019."""
    from ftworthtv.images.subject import LIGHT_WORDS, light_show, plan_subject, provider_queries
    t = "Christmas in the Garden returns to Fort Worth Botanic Garden"
    body = "Christmas in the Garden returns to the Fort Worth Botanic Garden with the Winter Cathedral and new light installations."
    plan = plan_subject(t, body, "culture")
    assert plan.entity_topics == []
    for (query, _avoid, words), _label in provider_queries(plan, t, "culture"):
        assert LIGHT_WORDS in words
    assert light_show("GM Financial Parade of Lights returns to Fort Worth for the 2026 holiday season")
    assert not light_show("Fort Worth Botanic Garden opens new rose garden")


def test_a_photo_credit_is_the_photographer_not_the_town_before_the_name():
    """Nov 23, render 151: a Texas Tribune caption ending '... in Lago Vista Sergio Flores for The Texas Tribune' was
    credited to 'Lago Vista Sergio Flores'."""
    from ftworthtv.sources.article import photo_credit
    html = ("<figure><img src='a.jpg'><figcaption>Students walk the halls between classes at Lago Vista High School in "
            "Lago Vista Sergio Flores for The Texas Tribune</figcaption></figure>")
    assert photo_credit(html, {}) == "Sergio Flores for The Texas Tribune"
    html2 = "<figure><figcaption>(Cristian ArguetaSoto | Fort Worth Report)</figcaption></figure>"
    assert "Cristian ArguetaSoto" in photo_credit(html2, {})


def test_one_forecast_per_outlet_per_morning():
    """Nov 23, render 151: WFAA's 'Chilly temperatures to start the week, here's your Thanksgiving forecast' was drafted
    25 minutes after WFAA's 'Possible Frost and Freeze for North Texas This Week' went out."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.models import Story
    from ftworthtv.pipeline import _same_outlet_forecast
    from ftworthtv.state import State
    now = datetime(2026, 11, 23, 12, 44, tzinfo=timezone.utc)
    state = State.__new__(State)
    state.data = {"posted": {"a": {"at": (now - timedelta(minutes=30)).isoformat(), "category": "weather", "source": "WFAA",
                                   "title": "Possible Frost and Freeze for North Texas This Week"}}}
    wfaa = Story(id="b", title="DFW Weather: Chilly temperatures to start the week", url="u", source="WFAA", source_kind="video", summary="")
    nbc = Story(id="c", title="NBC 5 Forecast: cold front arrives", url="u", source="NBC 5 DFW", source_kind="rss", summary="")
    assert _same_outlet_forecast(state, wfaa, now)
    assert not _same_outlet_forecast(state, nbc, now)
    assert not _same_outlet_forecast(state, wfaa, now + timedelta(hours=13))


def test_render_152_rules():
    """Nov 23, render 152: a Dallas street dedication, 'Photo: Photo: Andreas Praefcke', and WFAA's Salvation Army video the
    morning after the Cowboys-Salvation Army post."""
    from ftworthtv.filters import other_city_civic, same_subjects
    from ftworthtv.images.providers import _clean_artist
    assert other_city_civic("Fair Park streets dedicated in honor of 2 leaders from African American Museum in Dallas")
    assert not other_city_civic("Fort Worth renames Northside park for longtime community leader")
    assert _clean_artist("Photo: Andreas Praefcke") == "Andreas Praefcke"
    assert _clean_artist("Photograph by Jane Doe") == "Jane Doe"
    video = ("Salvation Army kicks off Thanksgiving campaign at AT&T Stadium. The nonprofit is celebrating decades of "
             "partnership with the Cowboys.")
    assert same_subjects(video, "Dallas Cowboys mark 30 years of giving back with Salvation Army")
    assert not same_subjects(video, "Cowboys dominate Titans 51-30 as Dak Prescott accounts for 5 TDs")


def test_render_153_rules():
    """Nov 23, render 153: a Texas Tribune explainer whose caption ended 'Here's what their plans could mean for taxpayers.',
    an hour after another Tribune agenda piece; and KXAN's 'SEC Championship Game scenarios: How Texas can join Georgia'."""
    from ftworthtv.filters import hypothetical_sports
    from ftworthtv.pipeline import _source_posts_on
    from ftworthtv.state import State
    from ftworthtv.writer import _sentences
    sents = _sentences("Texas Democrats are considering cutting property taxes and ending corporate subsidies. Here’s what their "
                       "plans could mean for taxpayers. Texas Republican lawmakers spent years and billions of dollars trying to "
                       "rein in the state’s property taxes.")
    assert not any(s.lower().startswith("here") for s in sents) and len(sents) == 2
    state = State.__new__(State)
    state.data = {"posted": {"a": {"source": "The Texas Tribune", "at": "2026-11-23T07:37:00-06:00"},
                             "b": {"source": "WFAA", "at": "2026-11-23T06:47:00-06:00"}}}
    assert _source_posts_on(state, "The Texas Tribune", "2026-11-23") == 1
    assert _source_posts_on(state, "The Texas Tribune", "2026-11-24") == 0
    assert hypothetical_sports("SEC Championship Game scenarios: How Texas can join Georgia in Atlanta")
    assert hypothetical_sports("What needs to happen for TCU to become bowl eligible")
    assert not hypothetical_sports("TCU fires Sonny Dykes four years after making CFP championship game")


def test_render_154_rules():
    """Nov 23, render 154: ESPN's Rockets feature with the Toyota Center and an 'Original uploader was ...' credit; NBC 5's
    Bedford crash ('The crash happened overnight') the morning after FOX 4 reported the same crash."""
    from datetime import datetime, timezone
    from ftworthtv.filters import other_metro_team
    from ftworthtv.images.providers import _clean_artist
    from ftworthtv.models import Story
    from ftworthtv.pipeline import _stale_relative_time
    from ftworthtv.state import State
    assert _clean_artist("Original uploader was Hequalstohenry of en.wikipedia") == "Hequalstohenry"
    assert other_metro_team("How a season without their 'admiral' showed the Rockets what they were missing")
    assert not other_metro_team("Mavericks beat Rockets 112-104 behind Flagg's 31")
    state = State.__new__(State)
    state.data = {"deferred": {"x": {"at": "2026-11-22T17:44:51+00:00", "reason": "daily cap for crime reached",
                                     "title": "Bedford police arrest suspected intoxicated driver after chase ends in crash into local business"}}}
    st = Story(id="n", title="Driver arrested after car crashes into Bedford business following pursuit", url="u", source="NBC 5 DFW",
               source_kind="rss", summary="", published=datetime(2026, 11, 23, 8, 11, tzinfo=timezone.utc))
    now = datetime(2026, 11, 23, 14, 20, tzinfo=timezone.utc)
    assert _stale_relative_time(state, st, "A driver is under arrest. The crash happened overnight in the 2700 block of Brown Trail.", now)
    assert not _stale_relative_time(state, st, "A driver is under arrest after a crash on Brown Trail.", now)


def test_render_156_rules():
    """Nov 23, render 156: NBC 5's feed put a sentence from further down the story ahead of its lede; Fort Worth Weekly
    carried a gambling-stream advertorial; Billboard's GTA VI soundtrack cover story drafted as the national post."""
    from ftworthtv.filters import gambling_advertorial, national_feature
    from ftworthtv.writer import _sentences
    nbc = ("Detectives learned that the shooting victim and suspect were involved in a verbal and physical altercation when the "
           "suspect shot the victim at least one time. Fort Worth police are investigating a homicide that left a man dead and "
           "another arrested after an altercation on Saturday. Officers were dispatched to a shooting near the 600 block of The "
           "Heights Dr. and found a man with a gunshot wound to his torso. Officials said he was pronounced dead at the scene. "
           "Detectives learned that the shooting victim and suspect were involved in a verbal and physical altercation when the "
           "suspect shot the victim at least one time. Police said that the shooting suspect contacted 911 for medical assistance.")
    out = _sentences(nbc)
    assert out[0].startswith("Fort Worth police are investigating a homicide")
    assert sum(s.startswith("Detectives learned") for s in out) <= 1
    # an excerpt followed by the full text starts at the full text, in order
    excerpt = ("The city council approved the new budget on Tuesday night. The plan adds twelve officers to the patrol division. "
               "The vote was seven to two. The city council approved the new budget on Tuesday night. The plan adds twelve "
               "officers to the patrol division. The vote was seven to two. Two members said the plan spends too much on overtime.")
    out = _sentences(excerpt)
    assert out[0].startswith("The city council approved") and out[1].startswith("The plan adds")
    fww = ("Game Show Sets Have Found a Second Life on Interactive Live Streams",
           "The wheel slows beneath a flapper. Anyone who grew up watching game shows knows the rhythm. Some streams let adults wager on the action.")
    assert gambling_advertorial(*fww)
    assert not gambling_advertorial("Texas lawmakers weigh casino gambling bill", "The Texas House will debate whether to allow casinos.")
    assert not gambling_advertorial("Cowboys' fourth-down gamble pays off in win over Eagles")
    assert national_feature("‘It’s Not Just a Song on the Radio’: How Music Became A Main Character In ‘Grand Theft Auto VI’",
                            "https://www.billboard.com/music/features/gta-6-radio-songs-soundtrack-justice-billboard-cover-1236386805/")
    assert national_feature("Robbing Banks is a Blast, But I Wish There Were More Houses to Repair in GTA 6")
    assert not national_feature("GTA VI is finally here: Rockstar's long-awaited sequel launches")
    assert not national_feature("How to watch the Cowboys Thanksgiving game")


def test_render_157_rules(settings, now):
    """Nov 23, render 157: KENS 5's feed brought back its Nov 2023 story on a Fort Worth CEO and two children killed the night
    before Thanksgiving with a new date; Billboard's list of CMA new-artist winners found a Volvo XC40 for "CMA"."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import filter_stories, holiday_not_yet, national_feature
    from ftworthtv.images.subject import plan_subject, provider_queries
    from ftworthtv.models import Story
    from ftworthtv.state import State
    nov23 = datetime(2026, 11, 23, 15, 23, tzinfo=timezone.utc)                      # Thanksgiving 2026 is Nov 26
    assert holiday_not_yet("Crash report details how Fort Worth CEO, two children were killed the night before Thanksgiving", "", nov23)
    assert holiday_not_yet("Three killed in Thanksgiving Day crash", "", nov23)
    assert not holiday_not_yet("Two killed in crash days before Thanksgiving on I-35W", "", nov23)   # true today
    assert not holiday_not_yet("Man killed while hanging Christmas lights in Keller", "", nov23)    # the lights are not a date
    assert not holiday_not_yet("A year after Thanksgiving crash killed Fort Worth CEO, family remembers", "", nov23)
    assert not holiday_not_yet("Thanksgiving Day forecast: dry and cold, but a dead calm wind", "", nov23)
    assert not holiday_not_yet("Cowboys vs. Chiefs on Thanksgiving Day: Prescott shot down rumors of injury", "", nov23)
    assert not holiday_not_yet("Man killed in crash on Christmas Eve", "", datetime(2026, 12, 25, 3, tzinfo=timezone.utc))
    kens = Story(id="kens", source="KENS 5 San Antonio", source_kind="rss",
                 title="Crash report details how Fort Worth CEO, two children were killed the night before Thanksgiving",
                 summary="Zach Muckleroy, the CEO of Muckleroy & Falls construction company in Fort Worth, and his children died in the crash.",
                 url="https://www.kens5.com/article/news/local/x", published=now - timedelta(hours=1))
    kept, dropped = filter_stories([kens], settings, State(settings.state_path), now)
    assert not kept and "old story" in dropped[0][1]
    assert national_feature("All CMA Awards New Artist of the Year Winners Over 30: Stephen Wilson Jr., Jelly Roll & More",
                            "https://www.billboard.com/lists/cma-awards-new-artist-of-the-year-winners-over-age-30/")
    title = "All CMA Awards New Artist of the Year Winners Over 30: Stephen Wilson Jr., Jelly Roll & More"
    plan = plan_subject(title, "The CMA has presented new artist of the year 46 times.", "culture")
    queries = provider_queries(plan, title, "culture")
    assert queries and all(len(q[2]) == 2 and "awards" in q[2][1].split("|") for q, _ in queries)   # "cma" alone never decides
    bare = plan_subject("CMA is back", "", "culture")
    assert bare.search_names == ["CMA"]
    assert not [q for q, label in provider_queries(bare, "CMA is back", "culture") if label == "entity:cma"]


def test_render_158_rules(settings, now):
    """Nov 23, render 158: Fort Worth Weekly's "Simple Ways To Enjoy The End Of A North Texas Summer" (late September, weeks
    of triple digits) dated the week of Thanksgiving."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import filter_stories, out_of_season
    from ftworthtv.models import Story
    from ftworthtv.state import State
    nov = datetime(2026, 11, 23, 16, tzinfo=timezone.utc)
    summary = ("There is a specific moment every year, usually somewhere in late September, when you step outside in Fort Worth "
               "and realize the air has finally let go. Until then, there are still several weeks of triple digits to negotiate.")
    assert out_of_season("Simple Ways To Enjoy The End Of A North Texas Summer", summary, nov)
    assert not out_of_season("Simple Ways To Enjoy The End Of A North Texas Summer", summary, datetime(2026, 8, 20, tzinfo=timezone.utc))
    assert not out_of_season("Fort Worth ISD summer school changes approved", "The board approved changes.", nov)
    assert not out_of_season("Fort Worth recorded 50 triple-digit days this year", "", nov)
    fww = Story(id="fww", source="Fort Worth Weekly", source_kind="rss", title="Simple Ways To Enjoy The End Of A North Texas Summer",
                summary=summary, url="https://www.fwweekly.com/x", published=now - timedelta(hours=1), always_relevant=True)
    kept, dropped = filter_stories([fww], settings, State(settings.state_path), now)
    assert not kept and "season" in dropped[0][1]


def test_render_159_rules():
    """Nov 23, render 159: Variety's "Justin Timberlake Documentary Trailer: Apple TV Series to Unpack Britney Spears, Janet
    Jackson Controversies" went out of the render with a Fort Worth Stockyards beat photo. The planner was handed
    story.text(), which is lowercased, so every word of a Title Case headline looked like a common word and the names were
    lost; the publish-time check read the same lowercased text and agreed. Both now read the summary as written."""
    from pathlib import Path
    from ftworthtv.checks import photo_subject_problem
    from ftworthtv.images.subject import plan_subject
    from ftworthtv.models import ImageAsset, PostCopy, PostDraft, Story
    title = "Justin Timberlake Documentary Trailer: Apple TV Series to Unpack Britney Spears, Janet Jackson Controversies"
    summary = ("The trailer for Apple TV's upcoming Justin Timberlake documentary teases details about his controversies around "
               "Britney Spears and Janet Jackson. Apple TV has confirmed that it will launch a new four-part documentary.")
    story = Story(id="jt", source="Variety", source_kind="rss", title=title, summary=summary, url="https://variety.com/x")
    plan = plan_subject(title, summary, "culture")
    assert plan.primary == "Justin Timberlake" and plan.mode == "search"
    assert plan_subject(title, story.text(), "culture").mode != "beat"       # even a lowercased text keeps a named subject
    draft = PostDraft(story=story, copy=PostCopy(headline=title, caption=summary, category="culture"), writer="template",
                      image=ImageAsset(path=Path("post.jpg"), credit="Photo: x", license="openverse-cc", provider="openverse",
                                       subject="beat:Fort Worth Stockyards"))
    assert photo_subject_problem(draft) and "Justin Timberlake" in photo_subject_problem(draft)


def test_render_160_rules():
    """Nov 23, render 160: The Hollywood Reporter's page gave "Logo text Justin Timberlake is the subject of ..." and an ad
    script ("blogherads.adq.push(function () { ...") inside the article text."""
    from ftworthtv.writer import _sentences
    thr = ('A "raw, reflective and revealing portrait" of Timberlake is coming to Apple TV. Logo text Justin Timberlake is the '
           'subject of a new four-part documentary series that promises to explore his personal and professional life. '
           "blogherads.adq.push(function () { blogherads .defineSlot( 'medrec', 'gpt-article-mid-article-uid0' ) .setTargeting( 'pos', 'mid' ) });")
    out = _sentences(thr)
    assert out[1].startswith("Justin Timberlake is the subject")
    assert not any("Logo text" in s or "blogherads" in s for s in out)


def test_render_160_broken_feed_descriptions():
    """Nov 23, render 160: NBC 5's feed carried one Sunday Night Football article under every item's <description>, so
    "Christmas in the Garden returns to Fort Worth Botanic Garden" and nine other items were filed as sports news (and sports
    may go out as a text card). A description that is not about its headline, or that repeats under several headlines, is
    dropped for the item's own excerpt or the article."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category
    from ftworthtv.sources.rss import parse_feed
    snf = ("<p>Sunday Night Football is heading to Cleveland for the first time in seven years, as the Browns will host the Las Vegas "
           "Raiders in primetime. The Browns are in the thick of the AFC wild card race; quarterback Deshaun Watson threw a touchdown.</p>")
    feed = f"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>NBC 5</title>
<item><title>Christmas in the Garden returns to Fort Worth Botanic Garden</title><link>https://www.nbcdfw.com/news/local/garden/1/</link>
<excerpt><![CDATA[Christmas in the Garden brings 22 light installations to the Fort Worth Botanic Garden.]]></excerpt>
<description><![CDATA[{snf}]]></description></item>
<item><title>Parade of Lights returns to downtown Fort Worth</title><link>https://www.nbcdfw.com/news/local/parade/2/</link>
<excerpt><![CDATA[The 44th annual Parade of Lights returns with more than 100 floats.]]></excerpt>
<description><![CDATA[{snf}]]></description></item>
<item><title>Browns host Raiders on Sunday Night Football</title><link>https://www.nbcdfw.com/news/sports/snf/3/</link>
<description><![CDATA[The Browns host the Raiders in primetime as quarterback Deshaun Watson faces his former team.]]></description></item>
</channel></rss>"""
    stories = {s.title: s for s in parse_feed({"name": "NBC 5 DFW"}, feed, datetime.now(timezone.utc))}
    garden = stories["Christmas in the Garden returns to Fort Worth Botanic Garden"]
    assert "Sunday Night Football" not in garden.summary and "light installations" in garden.summary
    assert infer_category(garden) != "sports"
    assert infer_category(stories["Parade of Lights returns to downtown Fort Worth"]) != "sports"
    assert "Deshaun Watson" in stories["Browns host Raiders on Sunday Night Football"].summary      # a real description stays


def test_render_161_rules(settings):
    """Nov 23, render 161: NWS's Freeze Warning for Tarrant and 20 other counties said only "until 9:00 AM" (the freeze is
    Tuesday night into Wednesday) under an empty radar map; CBS Texas's Cowboys blood drive caption opened "Texas It's the
    season of giving" and said "next week" for a drive held that day."""
    from datetime import datetime, timezone
    from ftworthtv.images.subject import radar_fits
    from ftworthtv.writer import _UPDATED_RE, alert_area, alert_when, restate_relative_day
    monday = datetime(2026, 11, 23, 18, 0, tzinfo=timezone.utc)
    summary = ("Freeze Warning issued November 23 at 11:24AM CST until November 25 at 9:00AM CST by NWS Fort Worth TX. * WHAT..."
               "Sub-freezing temperatures as low as 27 expected. * WHERE...Areas along and west of a line from Gainesville to Fort "
               "Worth. * WHEN...From 11 PM Tuesday to 9 AM CST Wednesday. * IMPACTS...Frost and freeze conditions could kill crops.")
    assert alert_when(summary, "2026-11-25T09:00:00-06:00", monday, settings.tz) == " from 11 PM Tuesday to 9 AM Wednesday"
    assert alert_when("", "2026-11-25T09:00:00-06:00", monday, settings.tz) == " until 9:00 AM Wednesday"
    assert alert_when("", "2026-11-24T09:00:00-06:00", monday, settings.tz) == " until 9:00 AM tomorrow"
    assert alert_when("", "2026-11-23T21:00:00-06:00", monday, settings.tz) == " until 9:00 PM"
    area = "Montague; Cooke; Young; Jack; Wise; Denton; Stephens; Palo Pinto; Parker; Tarrant; Eastland"
    assert alert_area(area, short=True) == "Tarrant and 10 other North Texas counties"
    assert alert_area("Tarrant; Johnson") == "Tarrant and Johnson counties"
    assert alert_area("Tarrant") == "Tarrant County" and alert_area("Tarrant, TX") == "Tarrant, TX"
    assert not radar_fits("Freeze Warning") and not radar_fits("Heat Advisory") and not radar_fits("Wind Advisory")
    assert radar_fits("Severe Thunderstorm Warning") and radar_fits("Winter Weather Advisory") and radar_fits("Flash Flood Warning")
    cbs = "Updated on: November 23, 2026 / 11:23 AM CST / CBS Texas It's the season of giving."
    assert _UPDATED_RE.sub("", cbs) == "It's the season of giving."
    caption = "The Cowboys are teaming with Carter BloodCare to hold a blood drive at AT&T Stadium in Arlington next week."
    text = "The event, scheduled for Monday, Nov. 23, from 10 a.m. to 6 p.m., will feature Cowboys legends."
    assert restate_relative_day(caption, text, monday, settings.tz).endswith("in Arlington today.")
    assert restate_relative_day(caption, "The event is scheduled for Monday, Nov. 30.", monday, settings.tz) == caption


def test_render_162_rules():
    """Nov 23, render 162: the Freeze Warning (frost, lows near 27) drew the library's only "ice" photo, the February 2021
    Dallas-Fort Worth snowstorm. A dry freeze takes frost (or gray skies), never snow; an ice storm is not a thunderstorm."""
    from ftworthtv.images.subject import subject_fits, weather_topics
    from ftworthtv.writer import alert_image_query
    title = "Freeze Warning: Montague; Cooke; Parker; Tarrant; Johnson"
    body = "Sub-freezing temperatures as low as 27 expected. Frost and freeze conditions could kill crops."
    assert weather_topics(f"{title} {body}")[0] == "frost" and "ice" not in weather_topics(f"{title} {body}")
    assert weather_topics("Ice Storm Warning for Tarrant County")[0] == "ice"
    assert weather_topics("Winter Storm Warning: heavy snow")[0] == "ice"
    assert weather_topics("Severe Thunderstorm Warning")[0] == "storm"
    assert subject_fits(title, body, "weather", "beat:ice", kind="nws_alert")[0] is False
    assert subject_fits(title, body, "weather", "beat:frost", kind="nws_alert")[0] is True
    assert subject_fits(title, body, "weather", "beat:skyline", kind="nws_alert")[0] is True
    assert alert_image_query("Freeze Warning") == "frost on grass"
    assert alert_image_query("Winter Storm Warning") == "snow ice road Texas"


def test_render_164_rules():
    """Nov 23, render 164: NBC 5's Texas Tech result was held as "this statewide outlet already had its post today" because
    NBC 5's local shooting, schedule and parade posts counted. Only an outlet's statewide or national posts count."""
    from ftworthtv.pipeline import _source_posts_on
    from ftworthtv.state import State
    state = State.__new__(State)
    state.data = {"posted": {
        "a": {"source": "NBC 5 DFW", "at": "2026-11-23T09:55:00-06:00", "scope": "local"},
        "b": {"source": "NBC 5 DFW", "at": "2026-11-23T10:58:00-06:00", "scope": "local"},
        "c": {"source": "The Texas Tribune", "at": "2026-11-23T07:37:00-06:00", "scope": "texas"},
        "d": {"source": "KXAN Austin", "at": "2026-11-23T08:00:00-06:00"},                 # recorded before scopes: counts
    }}
    assert _source_posts_on(state, "NBC 5 DFW", "2026-11-23") == 0
    assert _source_posts_on(state, "The Texas Tribune", "2026-11-23") == 1
    assert _source_posts_on(state, "KXAN Austin", "2026-11-23") == 1


def test_render_165_rules():
    """Nov 23, render 165: FOX 4's "Northbound Dallas North Tollway to close overnight at Northwest Highway" drafted as a
    text card, and Variety's "Super Bowl 2027 and Jay-Z Halftime Show to Screen in Imax Theaters" ("Worry not, because Imax
    is bringing Super Bowl LXI to the big screen") drafted as a sports text card."""
    from ftworthtv.filters import another_citys_traffic
    from ftworthtv.pipeline import _national_result
    assert another_citys_traffic("Northbound Dallas North Tollway to close overnight at Northwest Highway")
    assert not another_citys_traffic("I-30 eastbound closed overnight near Cooper Street in Arlington")
    assert not another_citys_traffic("SH 360 lanes close for bridge work")
    assert not another_citys_traffic("Crash shuts down westbound I-20 in Grand Prairie")
    assert not _national_result("Super Bowl 2027 and Jay-Z Halftime Show to Screen in Imax Theaters")
    assert _national_result("Chiefs beat Eagles to win Super Bowl LXI")


def test_render_166_rules(settings, now):
    """Nov 23, render 166: MLB.com's "Miller won't return as Astros' pitching coach in '27 (source)" read as "other" (the
    Astros feed had no sports hint and no sports word matched), so the other-metro team rule let it through with the
    Astros' ballpark as its picture."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, infer_category
    from ftworthtv.models import Story
    from ftworthtv.state import State
    astros = Story(id="hou", source="Houston Astros (MLB.com)", source_kind="rss", title="Miller won't return as Astros' pitching coach in '27 (source)",
                   summary="A longtime fixture on the Astros' coaching staff will not be back next season under new manager Brad Ausmus.",
                   url="https://www.mlb.com/news/x", published=now - timedelta(hours=1))
    assert infer_category(astros) == "sports"
    kept, dropped = filter_stories([astros], settings, State(settings.state_path), now)
    assert not kept and "another metro" in dropped[0][1]
    assert any(src.get("name") == "Houston Astros (MLB.com)" and src.get("category_hint") == "sports" for src in settings.sources.get("rss", []))
    texans = Story(id="tx", source="KXAN Austin", source_kind="rss", title="Texans vote on 17 constitutional amendments", summary="Voters across Texas decide.", url="u")
    assert infer_category(texans) != "sports"


def test_render_168_rules():
    """Nov 23 (a Monday), render 168: NBC 5's "No. 11 Texas Tech moves closer to another Big 12 title game with win at
    Baylor" ("after Tech's 20-10 win over Baylor on Saturday") drew Jones AT&T Stadium from 2013 for a game played at
    Baylor, and "TCU interim HC Andy Avalos introduced ahead of regular-season finale against TTU" drew an empty Amon G.
    Carter Stadium."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import stale_result
    from ftworthtv.images.subject import happened
    assert happened("No. 11 Texas Tech moves closer to another Big 12 title game with win at Baylor")
    assert happened("TCU interim HC Andy Avalos introduced ahead of regular-season finale against TTU")
    assert happened("Fort Worth hires new police chief")
    assert not happened("Fort Worth introduces new recycling carts")
    assert not happened("City council introduced a budget amendment")
    monday = datetime(2026, 11, 23, 14, 0, tzinfo=ZoneInfo("America/Chicago"))
    tech = "coach Joey McGuire said after Tech's 20-10 win over Baylor on Saturday."
    assert stale_result("No. 11 Texas Tech moves closer to another Big 12 title game with win at Baylor", tech, monday)
    assert not stale_result("Cowboys beat Eagles", "The Cowboys beat the Eagles 30-20 on Sunday.", monday)
    assert not stale_result("TCU preview", "TCU visits Texas Tech on Thursday after a loss to Utah.", monday)
    assert stale_result("Mavericks recap", "Saturday's 110-100 win over the Clippers put Dallas at .500.", monday)


def test_render_169_rules():
    """Nov 23, render 169: KXAN's "$850,000 Texas Two Step jackpot set to expire" searched the game's name and found a
    firefly (an iNaturalist record of the Texas Two-step Flasher); IGN's "Family-Friendly Fortnite Streamer Goes Viral After
    Picking Up GTA 6" passed as a national moment with a Monster Jam x Fortnite truck."""
    from ftworthtv.filters import national_feature
    from ftworthtv.images.subject import plan_subject, provider_queries
    plan = plan_subject("$850,000 Texas Two Step jackpot set to expire", "A Texas Two Step ticket worth $850,000 remains unclaimed.", "other")
    assert plan.mode == "entity" and plan.entity_topics == ["lottery"]
    title = "Mavericks guard signs extension with Dallas"
    queries = provider_queries(plan_subject(title, "The Dallas Mavericks signed their guard to a new deal on Monday.", "sports"), title, "sports",
                               people_allowed=True)
    assert queries and all("inaturalist" in q[1] for q, _ in queries)       # a species record is never a picture of a person or a team
    bird = "Rare whooping crane spotted at Fort Worth Nature Center"
    assert all("inaturalist" not in q[1] for q, _ in provider_queries(plan_subject(bird, "", "community"), bird, "community"))
    assert national_feature("Family-Friendly Fortnite Streamer Goes Viral After Picking Up GTA 6 And Performing the Ultimate Heelturn")


def test_render_170_rules():
    """Nov 23, render 170: Billboard's "Taylor Swift Shares the Sweetest Moment With Her Niece After Travis Kelce Scores Epic
    Touchdown" drafted as a national sports text card: the result sat in the "after" clause of a celebrity item."""
    from ftworthtv.pipeline import _national_result
    assert not _national_result("Taylor Swift Shares the Sweetest Moment With Her Niece After Travis Kelce Scores Epic Touchdown")
    assert _national_result("Chiefs beat Eagles to win Super Bowl LXI")
    assert _national_result("Cowboys roll past Eagles after Prescott throws three touchdowns")


def test_render_172_rules():
    """Nov 23, render 172: ESPN's "Texas A&M names Thornton interim athletic director, effective Dec. 1" drew Kyle Field:
    a name between "names" and the role hid the job change from the happening rule."""
    from ftworthtv.images.subject import happened
    assert happened("Texas A&M names Thornton interim athletic director, effective Dec. 1")
    assert happened("Keller ISD board names lone finalist for superintendent")
    assert not happened("Fort Worth names new park after longtime council member")


def test_render_174_rules():
    """Nov 23, render 174: the Fort Worth Report's Keller ISD bond story ended '..."a bond is critical to that work," Wilson
    said.' after the sentence naming Superintendent Cory Wilson was cut: a bare surname is no one to a reader."""
    from ftworthtv.writer import introduce_speakers
    text = ("Keller ISD Superintendent Cory Wilson said the district needs a bond. “There’s a lot of work that needs to take place "
            "within the school district, and a bond is critical to that work,” Wilson said.")
    cap = "Keller ISD could ask voters again in May.\n\n“There’s a lot of work,” Wilson said."
    assert introduce_speakers(cap, text).endswith("“There’s a lot of work,” Superintendent Cory Wilson said.")
    already = "Superintendent Cory Wilson wants a smaller bond. “There’s a lot of work,” Wilson said."
    assert introduce_speakers(already, text) == already
    assert introduce_speakers("“We found him,” Police said.", "Fort Worth Police said they found him.") == "“We found him,” Police said."
    assert introduce_speakers("Cory Wilson said the bond matters.", text) == "Cory Wilson said the bond matters."


def test_render_175_rules():
    """Nov 23, render 175: three drafts, three hand fixes.
    CBS Texas's "Cowboys, Salvation Army to illuminate AT&T Stadium red" captioned only its dek about money raised: the two
    sentences announcing the lighting ceremony ran past the length limit and were dropped whole.
    FOX 4's blood-drive raffle repeated the 12:15 post on the same Cowboys and Carter BloodCare blood drive.
    Variety's "Avengers: Doomsday Won't Screen for BAFTA, Golden Globes ..." took the national slot with a cosplayer photo."""
    from ftworthtv.filters import awards_trade, same_event
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    from ftworthtv.writer import _sentences, trim_trailing_phrase
    summary = ("Since joining forces, the Cowboys and The Salvation Army have helped raise more than $3.4 billion through their "
               "partnership. November 23, 2026 / 5:16 PM CST / CBS Texas The Dallas Cowboys and The Salvation Army will mark a major "
               "milestone in their 30-year partnership with a first-of-its-kind lighting ceremony at AT&T Stadium on Monday, kicking "
               "off Thanksgiving week and celebrating the annual Red Kettle Campaign. Four generations of the Gene and Jerry Jones "
               "family will gather to illuminate AT&T Stadium's exterior in red, recognizing three decades of working together and "
               "the organizations' shared commitment to helping individuals and families in need. Since joining forces, the Cowboys "
               "and The Salvation Army have helped raise more than $3.4 billion through their partnership.")
    out = _sentences(summary)
    assert out[0] == ("The Dallas Cowboys and The Salvation Army will mark a major milestone in their 30-year partnership with a "
                      "first-of-its-kind lighting ceremony at AT&T Stadium on Monday.")
    assert out[1] == "Four generations of the Gene and Jerry Jones family will gather to illuminate AT&T Stadium's exterior in red."
    long_said = ("Fort Worth police officers said Monday, citing a long report from the department's homicide unit and two witnesses "
                 "at the scene, that the man had been shot after an argument outside the convenience store on East Berry Street.")
    assert trim_trailing_phrase(long_said, 120) == ""                    # never cut a sentence down to "police said Monday."
    blood = ("Donors who participated in a blood drive at AT&T Stadium might win tickets. On Monday, November 23, the Dallas Cowboys "
             "teamed up with Carter BloodCare to host a blood drive at AT&T Stadium in Arlington.")
    assert same_event("Dallas Cowboys raffle off Thanksgiving game tickets for blood drive donors", blood,
                      "Dallas Cowboys partner with Carter BloodCare to host blood drive ahead of Thanksgiving")
    assert not same_event("Fort Worth forecast for Tuesday, November 24", "A cold Monday night gives way to a sunny Tuesday.",
                          "Fort Worth forecast for Monday, November 23")
    assert not same_event("Fort Worth police investigate shooting at East Berry gas station", "Fort Worth police said a man was shot.",
                          "Fort Worth police investigate shooting on East Lancaster Avenue")
    assert awards_trade("Marvel’s ‘Avengers: Doomsday’ Won’t Screen for BAFTA, Golden Globes and Other Early Awards Groups")
    assert not awards_trade("Oscars 2027: The full list of winners")
    assert not awards_trade("Golden Globes nominations: 'Wicked' leads the pack")
    cosplay = PhotoCandidate(id="c", url="https://upload.wikimedia.org/x.jpg", credit="Photo: Mickey83 via Wikimedia Commons (CC BY-SA 4.0)",
                             license="wikimedia-cc", provider="wikimedia",
                             source_url="https://commons.wikimedia.org/wiki/File:Cosplayer_di_Scarlet_(Marvel_Cinematic_Universe)_a_Levante_For_2024,_Bari.jpg",
                             title="Cosplayer di Scarlet (Marvel Cinematic Universe) a Levante For 2024, Bari")
    assert not_a_photo(cosplay)


def test_render_176_rules():
    """Nov 23, render 176: KVUE's "Mexico demands SpaceX clean up suspected rocket debris washing ashore near Texas" drew a
    SpaceX hangar at Kennedy Space Center, Florida, and was filed as breaking news for "explosion" in its lead."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import happened
    from ftworthtv.models import Story
    title = "Mexico demands SpaceX clean up suspected rocket debris washing ashore near Texas"
    lead = ("Suspected debris from a SpaceX rocket explosion has washed up in Mexico, prompting cleanup efforts and new questions "
            "about environmental risks near Texas.")
    assert happened(title)
    def mk(t, summary, scope):
        return Story(id="x", source="KVUE Austin", source_kind="rss", title=t, summary=summary, url="https://e.com", extra={"scope": scope})
    assert infer_category(mk(title, lead, "texas")) != "breaking"
    assert infer_category(mk("Explosion rocks chemical plant near Houston", "Crews responded to the explosion.", "texas")) == "breaking"
    assert infer_category(mk("Crews respond to east Fort Worth business", "An explosion shook the building.", "local")) == "breaking"


def test_render_177_rules(settings, now):
    """Nov 23, render 177: FOX 4's "Police, SWAT units responding after 1 shot by barricaded suspect in Arlington home" waited
    behind the day's crime cap forty minutes after it broke: a police scene still under way is breaking news."""
    from ftworthtv.filters import active_scene, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    assert active_scene("Police, SWAT units responding after 1 shot by barricaded suspect in Arlington home")
    assert not active_scene("SWAT standoff ends with suspect in custody in east Fort Worth")
    assert not active_scene("Man shot outside Fort Worth convenience store")
    s = Story(id="swat", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
              title="Police, SWAT units responding after 1 shot by barricaded suspect in Arlington home",
              summary="Arlington police and SWAT units are responding to a home where a barricaded suspect shot one person.",
              url="https://www.fox4news.com/news/arlington-swat", published=now)
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert kept and kept[0].category == "breaking" and kept[0].is_urgent


def test_render_187_rules():
    """Nov 24, render 187: FOX 4's freeze warning went on the card as "Dallas Weather: First freeze warning ...", and its
    caption kept a "DALLAS - " dateline after the dek and a lede restating the dek."""
    from ftworthtv.writer import _sentences, shared_run, strip_section_label
    assert strip_section_label("Dallas Weather: First freeze warning of the season takes effect tonight across parts of North Texas") == \
        "First freeze warning of the season takes effect tonight across parts of North Texas"
    assert strip_section_label("DFW Traffic: I-35W closed in both directions near Alliance") == "I-35W closed in both directions near Alliance"
    assert strip_section_label("Fort Worth forecast: cold, high near 45") == "Fort Worth forecast: cold, high near 45"
    summary = ("The first freeze warning of the season takes effect Tuesday night for parts of North Texas, including Collin, Denton "
               "and Tarrant counties. DALLAS - North Texas faces a gloomy, chilly Tuesday with scattered showers before the first "
               "freeze warning of the season takes effect tonight. The National Weather Service has issued a Freeze Warning for "
               "parts of North Texas from 11 p.m. on Tuesday, November 24 to 8 a.m. on Wednesday, November 25.")
    out = _sentences(summary)
    assert not any("DALLAS -" in s for s in out)
    assert not any(s.startswith("North Texas faces") for s in out)          # the lede restating the dek
    assert out[1].startswith("The National Weather Service has issued a Freeze Warning")
    assert shared_run("the first freeze warning of the season takes effect Tuesday", "before the first freeze warning of the season takes effect tonight")
    assert not shared_run("Fort Worth police arrested a man on Monday night", "Fort Worth police said the woman was taken to a hospital")


def test_render_188_rules():
    """Nov 24, render 188: the City of Arlington's "Discover Unique Stories at the 'People Library' on Dec. 5, 2026" was
    captioned only with its ad copy, no time and no place."""
    from ftworthtv.writer import promo_blurb
    assert promo_blurb("“Borrow” time with community members to hear about their experiences, careers and personal journeys. "
                       "Ask questions, share conversations and discover new perspectives.")
    assert not promo_blurb("Join the city for the tree lighting at Sundance Square at 6 p.m. Friday.")
    assert not promo_blurb("The Fort Worth Public Library will host a 'People Library' on Dec. 5. Ask questions and hear stories.")
    assert not promo_blurb("Arlington police are looking for Edgar CASTELLANOS, wanted for theft.")


def test_render_189_rules():
    """Nov 24, render 189: FOX 4's "DFW gas prices drop below $3 ahead of Thanksgiving travel rush" drew Orange County
    Archives' 1970s gas pump priced at 51.8 cents a gallon."""
    from ftworthtv.images.providers import PhotoCandidate, archive_photo
    def cand(credit, title=""):
        return PhotoCandidate(id="f", url="https://live.staticflickr.com/x.jpg", credit=credit, license="cc-by", provider="flickr",
                              source_url="https://www.flickr.com/photos/30346812@N07/12443400304", title=title)
    assert archive_photo(cand("Photo: Orange County Archives (CC BY 2.0) via Flickr"))
    assert archive_photo(cand("Photo: Jane Doe (CC BY 2.0) via Flickr", "Vintage gas pump, 1970s"))
    assert not archive_photo(cand("Photo: Jane Doe (CC BY 2.0) via Flickr", "Gas pump at a Fort Worth QuikTrip"))


def test_render_190_rules():
    """Nov 24, render 190: the NWS forecast "chance rain showers, high near 49" drew a supercell thunderstorm; ESPN's "To stay
    alive in NFC East, Cowboys need first back-to-back wins in a year" drafted as a sports text card with "FRISCO, Texas --"
    and "the Dallas Cowboys ' 51-30 win" in its caption."""
    from ftworthtv.filters import hypothetical_sports
    from ftworthtv.images.subject import WEATHER_TOPICS
    from ftworthtv.writer import _sentences
    rain = next(topics for words, topics in WEATHER_TOPICS if "showers" in words)
    assert "storm" not in rain and "clouds" in rain
    assert hypothetical_sports("To stay alive in NFC East, Cowboys need first back-to-back wins in a year")
    assert not hypothetical_sports("Cowboys beat Titans 51-30 as six players score touchdowns")
    out = _sentences("If Dallas is going to catch up to New York in the division, it needs to start stringing wins together. "
                     "FRISCO, Texas -- If anything, the Dallas Cowboys ' 51-30 win against the Tennessee Titans kept them afloat with "
                     "six games to play.")
    assert out[1].startswith("If anything, the Dallas Cowboys' 51-30 win")


def test_render_191_rules():
    """Nov 24, render 191: WFAA's "Texas high school football: Playoff matchups, schedule" drew a Dell City ISD school bus, and
    the gas-prices story a Flickr pump stamped 09/06/2010."""
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.providers import PhotoCandidate, parse_flickr, stale_photo
    topics = topics_for("Texas high school football playoffs heat up as teams across the state compete in the regional round.",
                        "sports", "texas", title="Texas high school football: Playoff matchups, schedule")
    assert "school-bus" not in topics and "schools" not in topics
    assert "school-bus" in topics_for("Keller ISD trustees approve a new high school schedule.", "politics", "local",
                                      title="Keller ISD trustees approve new high school schedule")
    cands = parse_flickr({"photos": {"photo": [{"id": "4964526969", "owner": "9148720@N05", "ownername": "wachovia_138", "license": "4",
                                                 "url_l": "https://live.staticflickr.com/x.jpg", "title": "gas pump", "datetaken": "2010-09-06 10:11:12"}]}})
    assert cands and cands[0].taken.startswith("2010") and stale_photo(cands[0], 2026)
    fresh = PhotoCandidate(id="f", url="u", credit="c", license="l", provider="flickr", source_url="https://flickr.com/p/1", taken="2024-05-01")
    assert not stale_photo(fresh, 2026)
    titled = PhotoCandidate(id="t", url="u", credit="c", license="l", provider="wikimedia",
                            source_url="https://commons.wikimedia.org/wiki/File:Gas_station_2009.jpg")
    assert stale_photo(titled, 2026)


def test_render_191_listing():
    from ftworthtv.filters import game_notes
    assert game_notes("Texas high school football: Playoff matchups, schedule")
    assert not game_notes("NFL Thanksgiving schedule: Chiefs-Bills, Eagles-Cowboys, Bears-Lions on the menu")


def test_morning_review_nov24():
    """Nov 24 morning review: "Dallas Cowboys partner with Carter BloodCare to host blood drive ahead of Thanksgiving" (Nov 23)
    went out with an empty June 2020 AT&T Stadium, and the Nov 24 forecast (49 degrees, freezing that night) drew the
    courthouse under May's green trees."""
    from ftworthtv.images.library import drop_stadiums_off_the_field, in_season
    assert drop_stadiums_off_the_field(["att-stadium"], "Dallas Cowboys partner with Carter BloodCare to host blood drive") == []
    assert drop_stadiums_off_the_field(["att-stadium"], "Cowboys beat Eagles on Thanksgiving at AT&T Stadium") == ["att-stadium"]
    assert not in_season({"season": "summer"}, 11) and in_season({"season": "summer"}, 7) and in_season({}, 11)
    import json, pathlib
    lib = json.loads(pathlib.Path("assets/photos/library.json").read_text())
    marked = {e["file"] for e in lib if e.get("season") == "summer"}
    assert any("fort-worth-courthouse" in f for f in marked) and any("arlington-june-2020" in f for f in marked)


def test_card_wrap_no_orphan_number():
    """Nov 24 review: the forecast card ended "... high near" / "49": a short last word never sits alone on its line."""
    from PIL import Image, ImageDraw, ImageFont
    from ftworthtv.images.card import wrap_text
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    font = ImageFont.load_default()
    text = "Fort Worth forecast: chance rain showers, high near 49"
    width = int(draw.textlength("Fort Worth forecast: chance rain showers, high near", font=font)) + 2
    lines = wrap_text(draw, text, font, width)
    assert lines[-1] != "49" and lines[-1].endswith("near 49")


def test_paren_byline_keeps_the_whole_name():
    """Nov 24 review: the Keller ISD post credited "Abby Goss | Fort Worth Report"; the page says "(Mary Abby Goss | Fort Worth
    Report)". The Texas Tribune's unparenthesized "... in Lago Vista Sergio Flores for The Texas Tribune" stays two words."""
    from ftworthtv.sources.article import photo_credit
    keller = '<figure><figcaption>Superintendent Cory Wilson speaks during a board meeting in July 2025. (Mary Abby Goss | Fort Worth Report)</figcaption></figure>'
    assert photo_credit(keller, {}) == "Mary Abby Goss | Fort Worth Report"
    tribune = '<figure><figcaption>A hallway at Lago Vista High School in Lago Vista Sergio Flores for The Texas Tribune</figcaption></figure>'
    assert photo_credit(tribune, {}) == "Sergio Flores for The Texas Tribune"


def test_render_192_rules():
    """Nov 24, render 192: Fort Worth Business Press's "Mamma Mia! coming back to town" (Bass Performance Hall, Dec. 1-6) drew
    a 2017 community-theater staging; WFAA's "How to watch the NFL's Thanksgiving Day games" drafted a day after the
    schedule post."""
    from ftworthtv.filters import game_notes
    from ftworthtv.images.library import STAGE_TOPICS, topics_for
    from ftworthtv.images.providers import PhotoCandidate, other_production
    text = ("performing arts fort worth, the non-profit owner and operator of bass performance hall, is presenting mamma mia! "
            "dec. 1-6 at bass performance hall as part of the musical's 25th anniversary american tour.")
    assert [t for t in topics_for(text, "events", "local", title="Mamma Mia! coming back to town") if t in STAGE_TOPICS] == ["bass-hall"]
    wlmt = PhotoCandidate(id="w", url="u", credit="c", license="l", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/wiki/File:WLMT_Production_of_Mamma_Mia.jpg")
    assert other_production(wlmt)
    assert game_notes("How to watch the NFL's Thanksgiving Day games")
    assert not game_notes("Cowboys beat Eagles on Thanksgiving")


def test_render_193_rules():
    """Nov 24, render 193: Mamma Mia! with the Bass Hall photo was held by the subject check; its caption ended with "The
    ultimate feel-good show ia part of ... presented by PNC Bank"; Texas Monthly's "Shana Feste's Road to 'Heartland' Began
    and Ended in Texas" drew a Flanders art-history chart."""
    from ftworthtv.filters import magazine_section
    from ftworthtv.images.subject import plan_subject, provider_queries, subject_fits
    from ftworthtv.writer import _sentences
    body = "Performing Arts Fort Worth is presenting Mamma Mia! Dec. 1-6 at Bass Performance Hall as part of the musical's tour."
    assert subject_fits("Mamma Mia! coming back to town", body, "events", "topic:bass-hall") == (True, "")
    out = _sentences("Following a sold-out Fort Worth engagement in 2024, this production returns fresh off a celebratory "
                     "anniversary Broadway run. The ultimate feel-good show ia part of the 2026-27 Broadway at the Bass Season "
                     "presented by PNC Bank.")
    assert len(out) == 1 and out[0].startswith("Following a sold-out")
    assert magazine_section("https://www.texasmonthly.com/culture/netflix-heartland-shana-feste-jessica-chastain/")
    assert not magazine_section("https://www.texasmonthly.com/news-politics/texas-legislature-session/")
    title = "Shana Feste’s Road to ‘Heartland’ Began and Ended in Texas"
    plan = plan_subject(title, "In the new Netflix film Heartland, Jessica Chastain plays Misty Jones.", "culture")
    for query, label in provider_queries(plan, title, "culture", people_allowed=True):
        if label == "entity:heartland":
            assert any("netflix" in w for w in query[2])


def test_render_194_rules():
    """Nov 24, render 194: NBC 5's "Perfect offense, tolerable defense give Cowboys something to build on; will they?" (its
    Blue Star column) drafted as a sports text card."""
    from ftworthtv.filters import roundup_column
    assert roundup_column("Perfect offense, tolerable defense give Cowboys something to build on; will they?")
    assert not roundup_column("Will it snow in Fort Worth this week?")
    assert not roundup_column("Cowboys beat Titans 51-30 as Prescott throws four touchdowns")


def test_render_195_rules():
    """Nov 24, render 195: the City of Arlington's TCC item opened "Congratulations to Tarrant County College, which was
    listed ..."; Fort Worth Business Press ran McAdams's hiring press release, and "McAdams" found a pool in Wichita, Kansas."""
    from ftworthtv.images.library import avoid_words_for
    from ftworthtv.writer import _sentences, personnel_press_release
    out = _sentences("Congratulations to Tarrant County College, which was listed among the top community colleges in the "
                     "United States by TIME and data firm Statista.")
    assert out[0].startswith("Tarrant County College was listed among the top community colleges")
    assert personnel_press_release("LEWISVILLE, TEXAS (November 23, 2026) – McAdams, a multidisciplinary planning, design and "
                                   "engineering firm, announced today the appointment of Marilyn Ramirez as vice president.")
    assert not personnel_press_release("Fort Worth police announced today that the suspect was arrested.")
    assert "kansas" in avoid_words_for("McAdams, a Lewisville engineering firm, named a new vice president.")


def test_render_196_rules():
    """Nov 24, render 196: Fort Worth Business Press ran XMX Defense's release ("MINERAL WELLS, Texas Nov. 23, 2026 — ...") with
    an Air Force exercise photo for "Defense"; CBS Sports' "Why the Cowboys and Lions always play on Thanksgiving Day" drew the
    Tarrant County Courthouse; "Arch Manning may be ready to leave Texas. Is he ready to start in the NFL?" drafted as news."""
    from ftworthtv.filters import national_feature, roundup_column
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.subject import plan_subject
    from ftworthtv.writer import press_release
    assert press_release("Seven companies commit. MINERAL WELLS, Texas Nov. 23, 2026 — XMX Defense, an American defense firm, said ...")
    assert not press_release("Fort Worth police said Monday that the man was arrested.")
    assert "Defense" not in plan_subject("Texas Unmanned Systems Defense Center of Excellence gains momentum as national Defense industry leaders rally",
                                         "", "business").search_names
    topics = topics_for("a look at the records and traditions in the nfl on thanksgiving", "sports", "local",
                        title="Why the Cowboys and Lions always play on Thanksgiving Day: All 32 NFL team's record on the holiday")
    assert "courthouse" not in topics
    assert national_feature("Why the Cowboys and Lions always play on Thanksgiving Day: All 32 NFL team's record on the holiday")
    assert roundup_column("Arch Manning may be ready to leave Texas. Is he ready to start in the NFL?")
    assert not roundup_column("Arch Manning declares for the NFL draft")


def test_render_197_rules(settings, now):
    """Nov 24, render 197: WFAA's "Texas A&M names Dr. John Thornton as Interim Athletic Director" drew Kyle Field a day after
    the session skipped ESPN's version ("Dr." hid the job change); Deadline's U2 tour (Miami, two LA shows) drew a North
    American T-6 Texan airplane."""
    from ftworthtv.filters import filter_stories
    from ftworthtv.images.subject import happened, plan_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State
    from datetime import timedelta
    assert happened("Texas A&M names Dr. John Thornton as Interim Athletic Director")
    assert "North American" not in plan_subject("U2 Sets North American Stops On 2027 Stadium Tour; 2 LA Shows Planned",
                                                "U2 will kick off the North American leg of its 2027 world tour.", "events").search_names
    state = State(settings.state_path)
    state.mark_skipped("espn-am", "College Station's athletics office", now - timedelta(hours=20),
                       title="Texas A&M names Thornton interim athletic director, effective Dec. 1")
    s = Story(id="wfaa-am", source="WFAA Sports", source_kind="rss", title="Texas A&M names Dr. John Thornton as Interim Athletic Director",
              summary="Texas A&M has named Dr. John Thornton Interim Athletic Director as Trev Alberts is set to become AD at Michigan.",
              url="https://www.wfaa.com/a", published=now)
    kept, dropped = filter_stories([s], settings, state, now)
    assert not kept and "skipped" in dropped[0][1]


def test_render_198_rules():
    """Nov 24, render 198: KENS 5's San Antonio Rodeo lineup drafted as Texas sports; NBC 5's Mavericks preview drew an August
    2015 American Airlines Center with a circus banner dated July 29 - Aug. 9 (that photo is out of the library)."""
    import json, pathlib
    from ftworthtv.filters import other_metro_event
    assert other_metro_event("Parker McCollum, Lyle Lovett revealed as final performers announced for 2027 San Antonio Rodeo")
    assert not other_metro_event("Fort Worth Stock Show & Rodeo announces 2027 performers")
    lib = json.loads(pathlib.Path("assets/photos/library.json").read_text())
    assert not any("american-airlines-center-august-2015" in e["file"] for e in lib)


def test_render_199_rules():
    """Nov 24, render 199: CBS Texas's "AT&T Stadium lights up kettle red" (a video page, the morning after the lighting post)
    drew a daytime aerial photo of the stadium."""
    from ftworthtv.filters import station_video_page
    from ftworthtv.images.subject import happened
    assert station_video_page("https://www.cbsnews.com/texas/video/at-t-stadium-lights-up-kettle-red/")
    assert not station_video_page("https://www.cbsnews.com/texas/news/cowboys-salvation-army-to-illuminate-at-t-stadium-red/")
    assert happened("AT&T Stadium lights up kettle red")


def test_charged_in_a_scam_is_crime():
    """Nov 24, render 201: FOX 4's "Georgia prison inmates charged in $1 million jury duty scam targeting North Texans" was "other"."""
    from ftworthtv.filters import infer_category
    st = Story(id="x", source="FOX 4 Dallas-Fort Worth", source_kind="rss", url="https://example.com/x", published=datetime.now(timezone.utc),
               title="Georgia prison inmates charged in $1 million jury duty scam targeting North Texans", summary="")
    assert infer_category(st) == "crime"
    st.title = "Electric buses charged in minutes at the new Trinity Metro depot"
    assert infer_category(st) != "crime"


def test_a_gerund_subject_is_not_a_trailing_phrase():
    """Nov 24, render 202: NBC 5's "As North Texans hit the roads for Thanksgiving meals, Black Friday shopping and weekend
    outings, avoiding the region's busiest routes may be inevitable; ..." became "As North Texans hit the roads ... outings."."""
    from ftworthtv.writer import trim_trailing_phrase
    s = ("As North Texans hit the roads for Thanksgiving meals, Black Friday shopping and weekend outings, avoiding the region’s "
         "busiest routes may be inevitable; drivers heading out around midday may encounter the worst of the worst.")
    assert trim_trailing_phrase(s, 220) == ""
    assert not any(x.startswith("As North Texans") for x in _sentences("Highways include I-30 and I-20. " + s))
    t = ("Crews from the Fort Worth Fire Department pulled a woman from a burning home on Tuesday morning in the city's south side, "
         "avoiding what could have been a deadly fire.")
    assert trim_trailing_phrase(t, 150).startswith("Crews from the Fort Worth Fire Department pulled a woman")


def test_a_length_cut_keeps_the_where_and_when():
    """Nov 24, render 204: CultureMap's U2 sentence was cut before ", which will include a stop at AT&T Stadium in Arlington on
    Monday, September 27", leaving the tour's name without the local stop."""
    s = ("Iconic rock band U2 will embark on their first large-scale tour since 2018 with their Carnaval De Luz presents: The Greatest "
         "Show On Earth World Tour 2027 , which will include a stop at AT&T Stadium in Arlington on Monday, September 27.")
    out = _sentences(s)
    assert out and out[0].endswith("at AT&T Stadium in Arlington on Monday, September 27.") and "2027, which" in out[0]


def test_a_closed_time_window_is_stale():
    """Nov 24, render 206: FOX 4's procession for a WWII soldier's remains "between 6 and 7 a.m. Tuesday", drafted at 1:42 pm."""
    from zoneinfo import ZoneInfo
    from ftworthtv.writer import passed_window
    tz = ZoneInfo("America/Chicago")
    cap = ("An Army Honor Guard and family members will escort the remains of U.S. Army Pvt. Carrol J. \"Sonny\" Arrington from DFW "
           "Airport to Biggers Funeral Home in Fort Worth between 6 and 7 a.m. Tuesday.")
    assert passed_window(cap, datetime(2026, 11, 24, 13, 42, tzinfo=tz)) == "between 6 and 7 a.m. Tuesday"
    assert passed_window(cap, datetime(2026, 11, 24, 5, 30, tzinfo=tz)) == ""        # before the window
    assert passed_window(cap, datetime(2026, 11, 23, 13, 0, tzinfo=tz)) == ""        # Monday: Tuesday's window is ahead
    assert passed_window("Crews closed the road between 6 and 7 a.m. Tuesday.", datetime(2026, 11, 24, 13, 0, tzinfo=tz)) == ""


def test_a_cautionary_tale_is_an_analysis():
    """Nov 24, render 206: CBS Sports' Texas A&M season analysis."""
    from ftworthtv.filters import national_feature
    assert national_feature("One year after 11-0 start, Texas A&M enters rivalry week as a cautionary tale")
    assert not national_feature("Texas A&M hosts No. 5 Texas in rivalry game")


def test_a_brand_name_in_quote_marks_is_not_a_quotation():
    """Nov 24, render 209: CultureMap's Toys "R" Us story was dropped for the "quotation" ' Us, the chain that sells toys...'."""
    from ftworthtv.checks import _QUOTE_RE
    cap = 'Toys "R" Us, the chain that sells toys, games, electronics, and baby products, opens its only standalone store in Fort Worth.'
    assert not list(_QUOTE_RE.finditer(cap))
    assert [m.group(0) for m in _QUOTE_RE.finditer('The mayor said "we will rebuild this city together" on Monday.')]


def test_an_interview_headline_is_a_feature():
    """Nov 24, render 209: Variety's James Marsden interview about Cyclops in "Avengers: Doomsday"."""
    from ftworthtv.filters import national_feature
    assert national_feature("‘To Me, My X-Men’: James Marsden Says It Was ‘Important’ for Cyclops to Be a Leader in ‘Avengers: Doomsday’")
    assert not national_feature("‘Wicked: For Good’ tops box office with $150 million opening")


def test_a_suite_number_does_not_end_a_sentence():
    """Nov 24, render 210: "Tanger Outlets Fort Worth, 15853 N Fwy., Ste. 1140, in far north Fort Worth" split at "Ste."."""
    s = ('According to a release, a Toys "R" Us store has opened at Tanger Outlets Fort Worth, 15853 N Fwy., Ste. 1140, '
         'in far north Fort Worth.')
    assert _sentences(s) == [s]


def test_inside_after_a_comma_is_a_feature():
    from ftworthtv.filters import national_feature
    assert national_feature("From a camcorder to a Super Bowl mantra, inside Mike Macdonald's love for game film")


def test_a_pages_photo_caption_is_not_part_of_the_story():
    """Nov 24, render 213: FOX 4's "Erick Lomick (left) and Alan Blaylock (right) Democrat Erika Lomick narrowly beat ..."."""
    s = ("Erick Lomick (left) and Alan Blaylock (right) Democrat Erika Lomick narrowly beat Republican Alan Blaylock in both a "
         "special election and the general election held on Nov. 3.")
    assert _sentences(s) == ["Democrat Erika Lomick narrowly beat Republican Alan Blaylock in both a special election and the "
                             "general election held on Nov. 3."]
    keep = "Mayor Mattie Parker (center) cut the ribbon on Tuesday at the new library branch in east Fort Worth, city officials said."
    assert _sentences(keep) == [keep]


def test_a_video_titles_channel_tag_is_dropped():
    """Nov 25, render 226: "... ahead of reopening after explosion | NBC DFW" in the WATCH line."""
    from ftworthtv.writer import video_title
    assert video_title("First look inside Fort Worth's Sandman Signature Hotel ahead of reopening after explosion | NBC DFW") == \
        "First look inside Fort Worth's Sandman Signature Hotel ahead of reopening after explosion"
    assert video_title("Rangers | Astros | Mariners: the AL West in 2027 and beyond, a long title") .endswith("beyond, a long title")


def test_a_tucked_phrase_is_a_trailing_phrase():
    """Nov 25, render 226: the Texas Tribune's lede about an ABBA-themed hotel ran five characters over and was dropped."""
    s = ("For three nights in June, Texas Juvenile Justice Department’s former executive director stayed at an ABBA-themed luxury "
         "boutique hotel in Stockholm, tucked inside the same building as a museum dedicated to the Swedish pop band.")
    assert _sentences(s) == ["For three nights in June, Texas Juvenile Justice Department’s former executive director stayed at an "
                             "ABBA-themed luxury boutique hotel in Stockholm."]


def test_a_video_posts_watch_line_has_no_channel_tag(settings):
    from datetime import datetime, timezone
    from ftworthtv.writer import write_copy
    st = Story(id="v1", source="NBC 5 DFW", source_kind="video", url="https://www.youtube.com/watch?v=x", published=datetime.now(timezone.utc),
               title="First look inside Fort Worth's Sandman Signature Hotel ahead of reopening after explosion | NBC DFW",
               summary="Nearly three years after an explosion injured 21 people, Fort Worth’s Sandman Signature Hotel is preparing to reopen.")
    st.category = "breaking"
    copy, _ = write_copy(st, settings, datetime.now(timezone.utc), force_template=True)
    assert copy.caption.startswith("WATCH: First look inside Fort Worth's Sandman Signature Hotel ahead of reopening after explosion\n")


def test_render_655_an_emoji_between_two_words_leaves_a_separator(settings):
    """Dec 8, render 655: FOX 4's YouTube Short "The TCU School of Business has a new resident🤖A robot named Benji." was drafted
    for 11:27 as "WATCH: The TCU School of Business has a new residentA robot named Benji." once the emoji was stripped."""
    from datetime import datetime, timezone
    from ftworthtv.writer import write_copy
    st = Story(id="a1160e2cb66f5e79", source="FOX 4 Dallas-Fort Worth", source_kind="video",
               url="https://www.youtube.com/watch?v=ZNWFOiNNNr4", published=datetime.now(timezone.utc),
               title="The TCU School of Business has a new resident🤖A robot named Benji.", summary="")
    st.category = "other"
    copy, _ = write_copy(st, settings, datetime.now(timezone.utc), force_template=True)
    assert copy.caption.startswith("WATCH: The TCU School of Business has a new resident: A robot named Benji.\n")


def test_render_656_a_wire_tag_after_the_dateline_goes_with_it():
    """Dec 8, render 656: KXAN's Abbott story was drafted with "HALLETTSVILLE, Texas (Nexstar) -- Greg Abbott, in one of his
    last public appearances ..." as its caption: the dateline pattern knew only the (AP) and (Reuters) tags."""
    lead = ("HALLETTSVILLE, Texas (Nexstar) -- Greg Abbott, in one of his last public appearances as governor of Texas, will "
            "deliver remarks at an Operation Lone Star (OLS) task force meeting east of San Antonio.")
    assert _sentences(lead)[0].startswith("Greg Abbott, in one of his last public appearances")
    assert _sentences("AUSTIN (Nexstar) — The Texas Senate adjourned Tuesday without a vote on the property tax bill.")[0] \
        .startswith("The Texas Senate adjourned")


def test_strip_emoji_keeps_words_apart_and_drops_the_rest():
    from ftworthtv.writer import strip_emoji
    assert strip_emoji("has a new resident🤖A robot named Benji.") == "has a new resident: A robot named Benji."
    assert strip_emoji("Go🐸frogs") == "Go frogs"
    assert strip_emoji("Dec 8🎄Holiday market opens") == "Dec 8: Holiday market opens"
    assert strip_emoji("🚨 Crash on I-30 🚧") == " Crash on I-30 "            # spaces already there: finalize collapses them
    assert strip_emoji("Fort Worth 🤠") == "Fort Worth "
    assert strip_emoji("Game day!🏈The Frogs host Baylor") == "Game day! The Frogs host Baylor"
    assert strip_emoji("a new resident🤖.") == "a new resident."


def test_a_lead_that_adds_more_than_it_shares_is_not_a_restatement():
    from ftworthtv.writer import _similar
    t = "First look inside Fort Worth's Sandman Signature Hotel ahead of reopening after explosion"
    lead = ("Nearly three years after an explosion injured 21 people, Fort Worth’s Sandman Signature Hotel is preparing to reopen "
            "at the end of December with a renovated lobby, restaurant and guest rooms.")
    assert not _similar(t, lead)


def test_a_teaser_that_opens_a_longer_sentence_further_down_is_dropped():
    """Nov 25, CBS News Texas: the feed's teaser ("On Friday, Nov. 20, a Tarrant County Jury found ... not guilty of murder.")
    came first, then the article's lead, then the teaser's sentence in full; the caption said the verdict twice."""
    text = ("On Friday, Nov. 20, a Tarrant County Jury found Christopher Jerome Blanton Jr., 30, who performs under the name C'ing Jerome, "
            "not guilty of murder. November 25, 2026 / 6:43 AM CST / CBS Texas A country hip-hop artist has been acquitted of murder in the "
            "shooting death of a man during a 2025 traffic encounter in Fort Worth, according to court documents. On Friday, Nov. 20, a Tarrant "
            "County Jury found Christopher Jerome Blanton Jr., 30, who performs under the name C'ing Jerome, not guilty of murder and not guilty "
            "of two counts of aggravated assault in the killing of 32-year-old Cody Scott. The incident happened near East Berry Street and "
            "South Edgewood Terrace in Fort Worth in August 2025.")
    sents = _sentences(text)
    assert sents[0].startswith("A country hip-hop artist has been acquitted")
    # the full verdict sentence is too long to post, so the teaser (the editor's own short form) stands in for it, in its place
    assert sents[1] == ("On Friday, Nov. 20, a Tarrant County Jury found Christopher Jerome Blanton Jr., 30, who performs under the name "
                        "C'ing Jerome, not guilty of murder.")
    assert sum("not guilty of murder" in s for s in sents) == 1
    short = ("A jury found Jane Roe not guilty. Jane Roe, a Fort Worth teacher, was charged after the 2024 crash on Interstate 30. "
             "A jury found Jane Roe not guilty of manslaughter on Friday after two hours of deliberation. Her lawyer thanked the jurors.")
    sents = _sentences(short)
    assert sents[0].startswith("Jane Roe, a Fort Worth teacher")
    assert sents[1].startswith("A jury found Jane Roe not guilty of manslaughter on Friday")   # the full one fits: it is kept


def test_an_all_caps_title_with_lost_spaces_and_a_possessive_reads_right():
    """Nov 25, Fort Worth Business Press: "SANDRA BROWN’S NOVEL RAINWATERIN DEVELOPMENT AS NEW STAGEMUSICAL" became "Sandra
    brown’s novel rainwaterin development as New stagemusical", and "Sandra" alone was searched (two strangers at Wikimania)."""
    from ftworthtv.writer import _tidy
    from ftworthtv.images.subject import plan_subject
    ref = ("RAINWATER, the historical novel by 77-time New York Times bestselling author Sandra Brown, is being adapted into a new "
           "musical aimed at Broadway.")
    head = _tidy("SANDRA BROWN’S NOVEL RAINWATERIN DEVELOPMENT AS NEW STAGEMUSICAL", ref)
    assert head == "Sandra Brown’s novel RAINWATER in development as new stage musical"
    assert _tidy("HILLWOOD EXPANDS ALLIANCETEXAS WITH TWO NEW BUILDINGS", "Hillwood is expanding AllianceTexas with two new buildings.") \
        == "Hillwood expands AllianceTexas with two new buildings"
    assert plan_subject(head, ref, "culture").search_names == ["Sandra Brown"]          # never "Sandra", never "RAINWATER"
    assert plan_subject("Sandra brown’s novel rainwaterin development", ref, "culture").search_names[0] == "Sandra Brown"


def test_a_team_sites_headline_names_the_team():
    """Nov 25: TCU Athletics' "Preview: Fort Myers Tip-Off" named neither TCU nor the sport."""
    from ftworthtv.models import Story
    from ftworthtv.writer import team_headline
    st = Story(id="x", source="TCU Athletics (women's basketball)", source_kind="rss", title="Preview: Fort Myers Tip-Off", summary="", url="u")
    assert team_headline("Preview: Fort Myers Tip-Off", st) == "TCU women's basketball preview: Fort Myers Tip-Off"
    assert team_headline("Horned Frogs top Baylor 70-62", st) == "Horned Frogs top Baylor 70-62"


def test_congress_is_not_the_texas_capitol():
    """Nov 25: KENS 5's federal EV fee story was drafted with the Texas Capitol's rotunda."""
    from ftworthtv.images.library import topics_for
    t = "Proposed federal fee could drive up registration costs for Texas electric vehicle owners"
    assert "capitol" not in topics_for(f"{t}. Congress is considering a $130 annual fee for fully electric vehicles.", "politics", "texas", title=t)
    assert "capitol" in topics_for("Texas lawmakers file bill to cut property taxes", "politics", "texas",
                                   title="Texas lawmakers file bill to cut property taxes")


def test_a_scraped_page_header_and_a_ranking_survive_correctly():
    """Nov 25: TCU Athletics' page text opened "TCU Athletics Frogs Head to Lubbock for Thanksgiving Showdown TCU heads to
    Lubbock ...", and the hashtag filter took "#11" from "#11 Texas Tech"."""
    from ftworthtv.filters import national_feature
    from ftworthtv.writer import HASHTAG_RE, strip_page_header
    t = "Frogs Head to Lubbock for Thanksgiving Showdown"
    x = ("TCU Athletics Frogs Head to Lubbock for Thanksgiving Showdown TCU heads to Lubbock for a Thanksgiving night showdown "
         "vs. #11 Texas Tech. The Battle for the Saddle will air nationally on ESPN.")
    assert strip_page_header(x, t).startswith("TCU heads to Lubbock")
    assert HASHTAG_RE.sub("", "vs. #11 Texas Tech #GoFrogs").strip() == "vs. #11 Texas Tech"
    assert national_feature("‘GTA VI’ Just Might Turn Carly Rae Jepsen Into A “Late in Life Gamer”",
                            "https://www.hollywoodreporter.com/music/music-features/gta-vi-carly-rae-jepsen-runaway-with-me-interview-1236763127/")


def test_a_dek_the_article_repeats_in_fuller_words_goes():
    """Nov 25, Texas Tribune: the dek "Atmos Energy accrued seven violations during a routine inspection ..." ahead of the
    article's "... accrued seven alleged violations during a routine inspection, triggering a monthslong probe ..."."""
    text = ("Atmos Energy accrued seven violations during a routine inspection, prompting action by the state agency that oversees "
            "the oil and gas industry. A Dallas pipeline company that ships natural gas is under investigation by state oil and gas "
            "regulators for a series of deficiencies that may violate state law, possibly exposing it to up to $2 million in fines. "
            "Atmos Energy, which serves more than 2 million customers in Texas, accrued seven alleged violations during a routine "
            "inspection, triggering a monthslong probe by the Texas Railroad Commission.")
    sents = _sentences(text)
    assert sents[0].startswith("A Dallas pipeline company") and any("alleged violations" in s for s in sents)
    assert not any(s.startswith("Atmos Energy accrued seven violations") for s in sents)


_WORK_SESSION_PAGE = """<html><head><meta property="og:title" content="Work session, special called meeting scheduled Dec. 1">
<meta property="og:description" content="Both meetings will be held at Fort Worth City Hall."></head><body><main>
<p>Published on November 25, 2026</p>
<p>The Fort Worth City Council will hold a work session at 2 p.m. Tuesday, Dec. 1. The meeting will be held at City Hall, 100 Fort Worth Trail.</p>
<ul><li>Preparations for cold weather emergency response</li><li>General municipal election polling locations</li></ul>
<p>City Council will hold a special called meeting at noon Tuesday in the Council Chamber at City Hall to discuss Lebow Flood Mitigation Texas Water Development Board grant acceptance.</p>
<p>Get articles like this in your inbox. Subscribe to City News.</p>
<p>Accommodations are available for residents who have accessibility requirements. To learn more about accessibility accommodations available from the City of Fort Worth, visit the Accessibility page.</p>
<p><style>.connected { text-align: center; background-color: #3B5675; padding: 25px; } .connected h2 { color: #fff; }</style>Get Connected. Stay Informed. Get email updates from the City of Fort Worth on the topics you want.</p>
</main></body></html>"""


def test_a_council_meeting_notice_is_politics_and_its_page_notices_stay_out():
    """Nov 25, render 251: the City of Fort Worth's "Work session, special called meeting scheduled Dec. 1" was filed as weather
    (its "Lebow Flood Mitigation" grant), and the template caption opened "The meeting will be held at City Hall" (the lead went
    as a "dek") and closed with the site's "Accommodations are available for residents who have accessibility requirements." """
    from ftworthtv.filters import infer_category
    from ftworthtv.sources.article import parse_article
    info = parse_article(_WORK_SESSION_PAGE, "https://www.fortworthtexas.gov/news/2026/11/Work-session-special-called-meeting-scheduled-Dec-1")
    summary = info["summary"]
    assert summary.startswith("The Fort Worth City Council will hold a work session")
    for junk in ("inbox", "Accommodations", "text-align", "Get email updates", "Stay Informed"):
        assert junk not in summary
    story = Story(id="ws", source="City of Fort Worth", source_kind="rss", title="Work session, special called meeting scheduled Dec. 1",
                  summary=summary, url="https://www.fortworthtexas.gov/news/x", category_hint="community", official=True)
    assert infer_category(story) == "politics"
    sents = _sentences(summary)
    assert sents[0].startswith("The Fort Worth City Council will hold a work session at 2 p.m. Tuesday, Dec. 1")
    # the writer's own list catches the notice when a feed hands it over directly
    assert not any("accessibility" in s.lower() for s in _sentences(
        "The council meets Tuesday at City Hall to discuss a grant for the Lebow Channel. "
        "Accommodations are available for residents who have accessibility requirements."))


def test_a_flood_control_project_is_not_weather_but_a_flood_is():
    from ftworthtv.filters import infer_category
    grant = Story(id="g", source="City of Fort Worth", source_kind="rss", title="City accepts state grant for Lebow Channel project",
                  summary="The Texas Water Development Board grant pays for flood mitigation along Lebow Channel and a floodplain study.",
                  url="u", category_hint="community", official=True)
    assert infer_category(grant) != "weather"
    flood = Story(id="f", source="WFAA", source_kind="rss", title="Flash flooding closes roads in east Fort Worth",
                  summary="Heavy rain flooded several streets and a flood warning remains in effect until 9 p.m.", url="u")
    assert infer_category(flood) == "weather"


def test_a_recap_keeps_the_headlines_spelling_and_the_sentence_cut_before_its_day(settings, now):
    """Nov 26, render 279: WFAA Sports' AP recap led "Mavrick Bourque scored his first goal for Nashville." under the headline
    "Mavrik Bourque returns to Dallas ...", and its second sentence ("... as the Predators beat Dallas 3-1 on...") was dropped
    as cut off, so the caption was one sentence with the player's name misspelled."""
    from ftworthtv.models import Story
    from ftworthtv.writer import headline_spelling, salvage_day_cut, write_copy
    title = "Mavrik Bourque returns to Dallas and scores his first goal for Nashville in 3-1 win"
    summary = ("Mavrick Bourque scored his first goal for Nashville. He got it against the team that traded him nearly five months "
               "ago as the Predators beat Dallas 3-1 on...")
    assert headline_spelling("Mavrick Bourque scored.", title) == "Mavrik Bourque scored."
    assert headline_spelling("North Texans gathered.", "North Texas braces for a freeze") == "North Texans gathered."
    assert headline_spelling("Brandon Smith and Jason Smith scored.", "Brandon Smith leads TCU") == "Brandon Smith and Jason Smith scored."
    assert salvage_day_cut("the Predators beat Dallas 3-1 on Wednesday night...") == ""          # under eight words
    assert salvage_day_cut("He got it as the Predators beat Dallas 3-1 on Wednesday night...") == \
        "He got it as the Predators beat Dallas 3-1."
    assert salvage_day_cut("Police said the driver was taken to a hospital and held on...") == ""   # no score before " on"
    story = Story(id="bourque", source="WFAA Sports", source_kind="rss", category="sports",
                  url="https://www.wfaa.com/article/sports/nhl/stars/x", title=title, summary=summary, published=now)
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert not copy.skip
    assert "Mavrick" not in copy.caption and "Mavrik Bourque scored his first goal for Nashville." in copy.caption
    assert "as the Predators beat Dallas 3-1." in copy.caption


def test_a_hit_and_run_is_a_happening_and_a_light_show_is_an_event():
    """Nov 26, render 288: FOX 4's "Fort Worth motorcyclist recovering after hit-and-run" drew the downtown skyline, and
    "Christmas lights bring families to Texas Motor Speedway" was filed as sports and drafted as a text card."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import happened, light_show
    from ftworthtv.models import Story
    assert happened("Fort Worth motorcyclist recovering after hit-and-run", "rss")
    assert happened("Pedestrian struck by car on I-30 in Fort Worth", "rss")
    title = "Christmas lights bring families to Texas Motor Speedway"
    assert light_show(title) and light_show("Gift of Lights opens at Texas Motor Speedway")
    assert infer_category(Story(id="x", title=title, url="u", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                                summary="Gift of Lights at Texas Motor Speedway opened Thursday night and runs through Jan. 3.")) == "events"
    assert infer_category(Story(id="y", title="Texas Motor Speedway announces 2027 NASCAR schedule", url="u",
                                source="FOX 4 Dallas-Fort Worth", source_kind="rss", summary="")) == "sports"


def test_a_sourcing_tag_and_a_scouts_abbreviation_are_not_headline_words():
    """Nov 27, render 303: "RHP Jiménez continues comeback story, agrees to Minors deal with Rangers (source)" on the card."""
    from ftworthtv.writer import clean_headline_tags
    assert clean_headline_tags("RHP Jiménez continues comeback story, agrees to Minors deal with Rangers (source)") == \
        "Right-hander Jiménez continues comeback story, agrees to Minors deal with Rangers"
    assert clean_headline_tags("Cowboys sign kicker (report)") == "Cowboys sign kicker"
    assert clean_headline_tags("TCU (6-6) accepts bowl bid") == "TCU (6-6) accepts bowl bid"
    assert clean_headline_tags("RHPs to watch in the Rangers' system") == "RHPs to watch in the Rangers' system"


def test_a_description_that_spells_out_the_headline_is_about_it():
    """Nov 27, render 312: WFAA's "USWNT plays El Salvador in Texas Health Mansfield Stadium" lost its description ("The United
    States women's soccer team takes on El Salvador in North Texas on Friday night.") and was dropped as headline-only."""
    from datetime import datetime, timezone
    from ftworthtv.sources.rss import about_headline, parse_feed
    t = "USWNT plays El Salvador in Texas Health Mansfield Stadium"
    d = "The United States women's soccer team takes on El Salvador in North Texas on Friday night."
    assert about_headline(t, d)
    assert not about_headline("Christmas in the Garden returns to Fort Worth Botanic Garden",
                              "Sunday Night Football is heading to Cleveland as the Browns host the Raiders in primetime.")
    feed = f"""<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>WFAA</title>
<item><title>{t}</title><link>https://www.wfaa.com/article/sports/soccer/uswnt/287-1</link><description>{d}</description></item>
</channel></rss>"""
    [story] = parse_feed({"name": "WFAA Sports", "category_hint": "sports"}, feed, datetime.now(timezone.utc))
    assert story.summary == d


def test_a_description_is_matched_to_its_headline_by_word_stems():
    """Nov 27, render 317: WFAA's "Fort Worth police tighten pursuit policy to reduce risk without compromising crimefighting
    ability" lost "Nearly 1,000 police pursuits over five years resulted in hundreds of crashes and 10 deaths." ("pursuit" and
    "pursuits" did not match) and was dropped as headline-only."""
    from ftworthtv.sources.rss import _stem, about_headline
    assert _stem("pursuits") == _stem("pursuit") and _stem("policies") == _stem("policy") and _stem("crashes") == _stem("crash")
    assert about_headline("Fort Worth police tighten pursuit policy to reduce risk without compromising crimefighting ability",
                          "Nearly 1,000 police pursuits over five years resulted in hundreds of crashes and 10 deaths.")
    assert not about_headline("Christmas in the Garden returns to Fort Worth Botanic Garden",
                              "Sunday Night Football is heading to Cleveland as the Browns host the Raiders in primetime.")


def test_a_one_line_dek_needs_one_shared_word():
    """Nov 27, render 325: WFAA's "Arlington police investigating fatal apartment complex shooting, officials say" lost its
    description ("Police say the victim was found dead in the parking lot Friday evening.") and was dropped as headline-only."""
    from ftworthtv.sources.rss import about_headline
    assert about_headline("Arlington police investigating fatal apartment complex shooting, officials say",
                          "Police say the victim was found dead in the parking lot Friday evening.")
    snf = ("Sunday Night Football is heading to Cleveland for the first time in seven years, as the Browns will host the Las Vegas "
           "Raiders in primetime. The Browns are in the thick of the AFC wild card race.")
    assert not about_headline("Fort Worth police investigate deadly crash on Loop 820 near Lake Worth", snf)


def test_a_slot_after_the_last_post_time_moves_to_the_next_morning():
    """Nov 27, render 326: the 10:41 pm cycle proposed 10:48 pm for WFAA's Arlington shooting, after the page's 10:30 pm
    last post; nothing goes out between 10:30 pm and 6 am, and a slot there moves to the next 6:30 am."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.session import in_posting_window
    tz = ZoneInfo("America/Chicago")
    assert in_posting_window(datetime(2026, 11, 27, 22, 48, tzinfo=tz), {}) == datetime(2026, 11, 28, 6, 30, tzinfo=tz)
    assert in_posting_window(datetime(2026, 11, 28, 1, 15, tzinfo=tz), {}) == datetime(2026, 11, 28, 6, 30, tzinfo=tz)
    assert in_posting_window(datetime(2026, 11, 27, 22, 10, tzinfo=tz), {}) == datetime(2026, 11, 27, 22, 10, tzinfo=tz)
    assert in_posting_window(datetime(2026, 11, 27, 6, 5, tzinfo=tz), {}) == datetime(2026, 11, 27, 6, 5, tzinfo=tz)


def test_a_public_bodys_vote_weeks_ago_is_a_late_recap():
    """Nov 28, render 340: the Fort Worth Report's Nov. 28 story on the Landmark Commission's Nov. 9 vote named no "meeting"."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.writer import stale_meeting_recap
    pub = datetime(2026, 11, 28, 18, 15, tzinfo=timezone.utc)
    lead = ("The hotel will be located at North Main and Northeast 23rd streets and include a two-story commercial building. "
            "A new 70-room boutique hotel and commercial project near the southern entrance of the Stockyards received waivers "
            "needed for development. The Fort Worth Historic and Cultural Landmark Commission on Nov. 9 approved nine requested "
            "waivers for the project located at the corner of North Main and Northeast 23rd streets.")
    old = Story(id="h", source="Fort Worth Report", source_kind="rss", url="u", published=pub,
                title="Landmark Commission approves 9 waivers for new Stockyards boutique hotel", summary=lead)
    assert stale_meeting_recap(old, pub)
    recent = Story(id="r", source="Fort Worth Report", source_kind="rss", url="u", published=pub, title="Council approves budget",
                   summary="The Fort Worth City Council on Nov. 25 approved the budget. It takes effect in January.")
    assert not stale_meeting_recap(recent, pub)
    coming = Story(id="c", source="Fort Worth Report", source_kind="rss", url="u", published=pub, title="Council to vote on budget",
                   summary="The Fort Worth City Council on Dec. 9 will vote on the budget.")
    assert not stale_meeting_recap(coming, pub)


def test_a_board_that_heard_a_forecast_weeks_ago_is_a_late_recap():
    """Nov 28, render 341: the Fort Worth Report's Nov. 28 "Downtown Fort Worth could see $2.9B in economic activity by 2030"
    reported what the downtown TIRZ board "heard on Nov. 4"."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.writer import stale_meeting_recap
    pub = datetime(2026, 11, 28, 18, 45, tzinfo=timezone.utc)
    lead = ("Convention center upgrades, new hotels, Texas A&M's planned campus and other major developments are expected to "
            "drive downtown growth. Downtown Fort Worth could generate about $2.9 billion in economic activity by 2030, largely "
            "driven by convention center improvements, new hotels and Texas A&M University's new campus, the Downtown Tax "
            "Increment Reinvestment Zone board heard on Nov. 4.")
    s = Story(id="d", source="Fort Worth Report", source_kind="rss", url="u", published=pub,
              title="Downtown Fort Worth could see $2.9B in economic activity by 2030", summary=lead)
    assert stale_meeting_recap(s, pub)
    soon = Story(id="e", source="Fort Worth Report", source_kind="rss", url="u", published=pub, title="Board approves plan",
                 summary="The board approved a plan that takes effect on Dec. 1.")
    assert not stale_meeting_recap(soon, pub)


def test_a_womens_team_feed_names_the_team_in_the_caption():
    """Nov 28, render 346: "No. 15 TCU led by as many as 21 points ... 89-74 victory over Mississippi State" came from TCU
    women's basketball, the week the men's team was also playing, and never said which team."""
    from ftworthtv.writer import name_the_womens_team
    cap = ("FORT MYERS, Fla. – No. 15 TCU led by as many as 21 points and rollicked its way to an 89-74 victory over "
           "Mississippi State to close out the Elevance Health Fort Myers Tip-Off.")
    out = name_the_womens_team(cap, "No. 15 TCU Handles Mississippi State, Off to 10-0 Start", "TCU Athletics (women's basketball)",
                               "https://gofrogs.com/news/2026/11/28/womens-basketball-no-15-tcu-handles-mississippi-state")
    assert "No. 15 TCU women's basketball led by" in out
    assert name_the_womens_team("TCU beat Baylor 88-69.", "TCU Finishes Third", "TCU Athletics (men's basketball)", "u") == "TCU beat Baylor 88-69."
    assert name_the_womens_team("TCU's women won.", "x", "TCU Athletics (women's basketball)", "u") == "TCU's women won."


def test_an_excerpt_and_full_text_running_on_into_a_shop_bullet_start_at_the_full_text():
    """Nov 29, render 368: MLB.com's summary of the Imanaga signing was the excerpt and then the full text, whose second sentence
    ran on into "• MLB Shop: Cyber Monday ...": the caption opened on "The team has not confirmed the deal" with no deal named."""
    from ftworthtv.writer import _sentences
    a = ("The Rangers made their first major move of the offseason, agreeing to a deal with free agent left-hander Shota Imanaga, "
         "a source told MLB.com's Mark Feinsand on Sunday.")
    b = "The team has not confirmed the deal, which is for three years and $51 million, according to a report from The Athletic."
    summary = (f"{a} {b} {a.replace('Imanaga,', 'Imanaga ,')} {b} • MLB Shop: Cyber Monday Starts Now, Up to 60% Off Savings "
               "The Rangers weren't done making moves on Sunday. Minutes after news of the Imanaga agreement broke, reports emerged "
               "that outfielder Luke Raley was heading to Texas on a one-year deal .")
    out = _sentences(summary)
    assert out[:2] == [a, b]
    assert not any("MLB Shop" in s or "•" in s for s in out)


def test_a_decimal_after_a_space_keeps_its_space():
    """Nov 29, render 370: MLB.com's "In 2026, Raley had 15 home runs and a .723 OPS in 95 games for the Mariners." came out
    as "a.723 OPS": the stray-space fix that closes up "the Tennessee Titans , stripping" took the decimal point for a period."""
    from ftworthtv.writer import _sentences
    out = _sentences("Texas also agreed to a one-year contract with outfielder Luke Raley , a source told MLB.com's Kennedi Landry. "
                     "In 2026, Raley had 15 home runs and a .723 OPS in 95 games for the Mariners.")
    assert out[0].startswith("Texas also agreed to a one-year contract with outfielder Luke Raley, a source")
    assert out[1] == "In 2026, Raley had 15 home runs and a .723 OPS in 95 games for the Mariners."


def test_a_headline_that_promises_the_dates_gets_them_in_the_caption(settings, now):
    """Nov 29, render 371: the Fort Worth Report's "When is winter break for Fort Worth-area students? Here are the dates" was
    drafted with a caption that ended "But when they go back depends on where they're enrolled." and no dates."""
    from ftworthtv.models import Story
    from ftworthtv.writer import dallas_caption, promised_list
    summary = ("Thanksgiving break just ended, but more time off is just around the corner for Fort Worth-area students. Students in "
               "most Fort Worth-area traditional public schools and charters will be out for Christmas break at least two weeks. But "
               "when they go back depends on where they’re enrolled. Here’s when school districts and charters are off for the "
               "holidays: Dec. 18-Jan. 4 : Trinity Basin Preparatory , Richard Milburn Academy Dec. 18-Jan. 6 : International "
               "Leadersh i p of Texas , White Settlement ISD Dec. 21-Jan. 4 : BASIS Benbrook , Burleson ISD , Fort Worth ISD , "
               "Uplift Education…")
    title = "When is winter break for Fort Worth-area students? Here are the dates"
    lines, cut = promised_list(title, summary)
    assert lines == ["Here’s when school districts and charters are off for the holidays:",
                     "Dec. 18–Jan. 4: Trinity Basin Preparatory, Richard Milburn Academy",
                     "Dec. 18–Jan. 6: International Leadership of Texas, White Settlement ISD",
                     "Dec. 21–Jan. 4: BASIS Benbrook, Burleson ISD, Fort Worth ISD"]     # the cut name is left out
    assert cut
    s = Story(id="wb", source="Fort Worth Report", source_kind="rss", title=title, summary=summary, url="https://x/wb", category="community")
    cap = dallas_caption(s, settings, now, "community")
    assert "Dec. 21–Jan. 4: BASIS Benbrook, Burleson ISD, Fort Worth ISD" in cap[-2]
    assert cap[-1] == "The full list is in the Fort Worth Report story linked in the comments."
    assert promised_list("Fort Worth ISD board meets Dec. 4: what to know", "Dec. 4 : budget vote") == ([], False)   # no list promised


def test_a_fort_worth_crime_story_is_not_held_by_a_cap_regional_crime_filled(tmp_path):
    """Nov 29, render 372: "6 arrested after shooting, chase ends in Dallas, Mesquite police say" filled the second crime slot at
    9:14 am, and three outlets' "Fort Worth narcotics officer arrested ..." waited all afternoon behind it."""
    from zoneinfo import ZoneInfo
    from ftworthtv.models import Story
    from ftworthtv.pipeline import cap_used
    from ftworthtv.state import State
    tz = ZoneInfo("America/Chicago")
    st = State(tmp_path / "s.json")
    st.data["posted"] = {
        "a": {"at": "2026-11-29T06:19:00-06:00", "category": "crime", "scope": "local", "kind": "rss", "title": "Tarrant County resident arrested"},
        "b": {"at": "2026-11-29T09:14:00-06:00", "category": "crime", "scope": "dfw", "kind": "rss", "title": "6 arrested after chase ends in Dallas"},
        "c": {"at": "2026-11-28T21:00:00-06:00", "category": "crime", "scope": "local", "kind": "rss", "title": "yesterday's"},
        "w": {"at": "2026-11-29T07:00:00-06:00", "category": "crime", "scope": "local", "kind": "wanted", "title": "WANTED: someone"},
    }
    st.data["daily_by_category"] = {"2026-11-29": {"crime": 3}}
    st.data["daily_by_kind"] = {"2026-11-29": {"wanted": 1, "rss": 2}}
    local = Story(id="l", source="WFAA", source_kind="rss", title="Fort Worth narcotics officer arrested", summary="", url="https://x/l",
                  category="crime", extra={"scope": "local"})
    regional = Story(id="r", source="WFAA", source_kind="rss", title="Dallas police chase", summary="", url="https://x/r",
                     category="crime", extra={"scope": "dfw"})
    assert cap_used(st, "2026-11-29", "crime", local, tz) == 1          # only the Tarrant County arrest counts
    assert cap_used(st, "2026-11-29", "crime", regional, tz) == 2       # every crime post but the bulletin


def test_a_dek_that_names_nothing_in_the_headline_does_not_open_the_caption():
    """Nov 29, render 373: the Fort Worth Report's dek "College-readiness results fell below spring benchmarks, ..." opened the
    caption of "Lake Worth ISD superintendent plans to stay amid uncertainty over state takeover" ahead of the lede naming her."""
    from ftworthtv.writer import _sentences
    title = "Lake Worth ISD superintendent plans to stay amid uncertainty over state takeover"
    dek = ("College-readiness results fell below spring benchmarks, with 5.3% meeting math standards and 3% meeting English "
           "standards.")
    lede = ("Texas-appointed Lake Worth ISD Superintendent Ena Meyers plans to stay in her position for as long as she is allowed, "
            "even as the incoming governor promises to reshape the state’s school district takeovers.")
    later = ("Part of her challenge is addressing the district’s latest college-readiness results that fell well below benchmarks "
             "recorded last spring.")
    out = _sentences(f"{dek} {lede} {later}", title=title)
    assert out[0] == lede and dek not in out
    # a first sentence the article never restates stays: it may be the lede itself
    assert _sentences(f"{dek} {lede}", title=title)[0] == dek
    # without the headline nothing changes
    assert _sentences(f"{dek} {lede} {later}")[0] == dek


def test_wanted_bulletins_are_spread_over_the_day(tmp_path):
    """Nov 29, render 376: Arlington's "WANTED: Keidasty Walton" was drafted for 2:09 pm, 25 minutes after "WANTED: Zariah
    Robinson" from the same list."""
    from datetime import datetime, timezone
    from ftworthtv.pipeline import wanted_too_soon
    from ftworthtv.state import State
    st = State(tmp_path / "s.json")
    st.data["posted"] = {"z": {"at": "2026-11-29T13:44:00-06:00", "kind": "wanted", "title": "WANTED: Zariah Robinson"},
                         "f": {"at": "2026-11-29T13:19:00-06:00", "kind": "rss", "title": "house fire"}}
    assert wanted_too_soon(st, datetime(2026, 11, 29, 19, 47, tzinfo=timezone.utc))          # 1:47 pm: three minutes later
    assert wanted_too_soon(st, datetime(2026, 11, 29, 19, 30, tzinfo=timezone.utc))          # before it has even gone out
    assert not wanted_too_soon(st, datetime(2026, 11, 29, 22, 45, tzinfo=timezone.utc))      # 4:45 pm
    assert not wanted_too_soon(State(tmp_path / "t.json"), datetime(2026, 11, 29, 19, 47, tzinfo=timezone.utc))


def test_a_quiet_feed_lets_one_regional_story_fill_the_gap(tmp_path):
    """Nov 29, renders 377-380 drafted nothing from 1:44 pm on while fifteen DFW-wide stories waited on the day's regional share."""
    from datetime import datetime, timezone
    from ftworthtv.pipeline import quiet_feed
    from ftworthtv.state import State
    st = State(tmp_path / "s.json")
    assert not quiet_feed(st, datetime(2026, 11, 29, 21, 43, tzinfo=timezone.utc))                 # nothing posted yet: no gap to fill
    st.data["last_post_at"] = "2026-11-29T13:44:00-06:00"
    assert quiet_feed(st, datetime(2026, 11, 29, 21, 43, tzinfo=timezone.utc))                      # 3:43 pm: two hours of silence
    assert not quiet_feed(st, datetime(2026, 11, 29, 20, 30, tzinfo=timezone.utc))                  # 2:30 pm: 46 minutes
    st.data["last_post_at"] = "2026-11-29T16:10:00-06:00"
    assert not quiet_feed(st, datetime(2026, 11, 29, 21, 43, tzinfo=timezone.utc))                  # a post is still scheduled ahead


def test_a_features_invitation_to_the_reader_is_not_a_caption_sentence():
    """Nov 29, render 386: the Fort Worth Report's "Mexican-Korean fusion bakery opens in Near Southside" was captioned "Follow
    the aromas into the bakery, and sunlight pours over the flowers and persimmons lining the window sills ..."."""
    from ftworthtv.writer import _sentences
    out = _sentences("Dinette was created by the owners of Cafe Momento, which is next door. Follow the aromas into the bakery, and "
                     "sunlight pours over the flowers and persimmons lining the window sills and white tiled counters. The owners "
                     "opened the Mexican-Korean fusion micro bakery right next door and called it Dinette.")
    assert not any(s.startswith("Follow the aromas") for s in out)
    assert out[-1].startswith("The owners opened the Mexican-Korean fusion micro bakery")
    # news that happens to open with a verb stays
    assert _sentences("Follow-up inspections found no violations at the Fort Worth plant on Friday, officials said.")


def test_a_word_with_digits_before_a_period_ends_the_sentence():
    """Nov 30, render 396: CBS News Texas's "... a high in the low 70s. Monday will start off chilly ..." read "s." as an
    initial, so the forecast's teaser about Tuesday stayed glued to Monday's lede and opened the caption."""
    from ftworthtv.writer import _sentences, _split_sentences
    assert _split_sentences("Highs in the 70s. Lows in the 40s.") == ["Highs in the 70s.", "Lows in the 40s."]
    assert _split_sentences("The game starts at 7 p.m. Tuesday at Dickies Arena. It sold out.") == \
        ["The game starts at 7 p.m. Tuesday at Dickies Arena.", "It sold out."]
    dek = "Tuesday will be warmer, with lows in the mid-40s and a high in the low 70s."
    summary = (f"{dek} Monday will start off chilly and breezy for North Texas, with temperatures nearly 30 degrees cooler than "
               "yesterday morning. Expect partly cloudy skies throughout the day, with a slight breeze from the south. "
               f"{dek} An active weather pattern is expected this week.")
    out = _sentences(summary, title="Breezy, seasonally chilly Monday for North Texas in store")
    assert out[0].startswith("Monday will start off chilly")


def test_an_instruction_to_use_the_articles_tool_is_not_a_caption_sentence():
    """Nov 30, render 397: the Fort Worth Report's "Shopping for college? Compare costs after grants at 126 Texas, Tarrant County
    schools" was captioned "Search by school to compare average costs at TCU, UT Arlington ..." (the article's tool)."""
    from ftworthtv.writer import _sentences
    out = _sentences("Search by school to compare average costs at TCU, UT Arlington and other Texas colleges before and after grant "
                     "aid. An academic year at Texas Christian University carried a $76,604 price tag in 2023-24, according to "
                     "federal data.")
    assert out[0].startswith("An academic year at Texas Christian University")
    assert _sentences("Searchers found the missing hiker near Lake Worth on Sunday, the sheriff's office said.")   # not a tool


def test_a_weekday_the_captions_own_date_puts_a_week_back_is_dropped():
    """Nov 30, render 402: FOX 4's "after a Nov. 21 chase and shootout ... It all started around 3:30 a.m. on Saturday morning",
    drafted on Monday Nov. 30, where "Saturday" reads as two days ago."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.writer import drop_stale_weekdays
    now = datetime(2026, 11, 30, 9, 50, tzinfo=ZoneInfo("America/Chicago"))
    cap = ("Andre Lee, 19, faces a federal charge for possessing an illegal machinegun after a Nov. 21 chase and shootout with a "
           "Dallas police officer. It all started around 3:30 a.m. on Saturday morning at an apartment complex located off John "
           "West Road in Dallas.\n\nThat’s near North Buckner Boulevard and Interstate 30.")
    out = drop_stale_weekdays(cap, now)
    assert "Saturday" not in out and "It all started around 3:30 a.m. at an apartment complex" in out and "\n\nThat’s near" in out
    # a weekday that might be the latest one is dropped too, never turned into the old date
    assert drop_stale_weekdays("The Nov. 14 hit-and-run killed a cyclist. Saturday morning, police arrested the driver.", now) == \
        "The Nov. 14 hit-and-run killed a cyclist. Police arrested the driver."
    for kept in ("The Nov. 21 shooting left one dead. A vigil will be held Saturday at the park.",   # a plan
                 "Police said the Nov. 27 crash happened Friday night.",                             # three days back
                 "The Nov. 21 game was a rout; Saturday's crowd was the largest of the year.",       # a possessive
                 "Officers responded Saturday, Nov. 21, around 3 a.m.",                              # the weekday names its date
                 "No dates here, just Saturday."):
        assert drop_stale_weekdays(kept, now) == kept


def test_a_writers_verdict_on_a_hire_is_not_our_sentence():
    """Nov 30, render 408: CBS Sports' "TCU targets Jason Eck as next coach" was captioned "Eck has been the hottest coaching
    candidate this cycle and is a big coup for TCU"; the next fact (the weekend interview) takes its place."""
    from ftworthtv.writer import _sentences
    text = ("New Mexico's Jason Eck has emerged as the leading candidate for TCU head coach, sources confirmed to CBS Sports. "
            "Eck has been the hottest coaching candidate this cycle and is a big coup for TCU. "
            "Eck interviewed with TCU officials over the weekend, according to sources, emerging as the target of the search.")
    out = _sentences(text)
    assert not any("coup" in s for s in out) and any("interviewed with TCU officials" in s for s in out)
    quoted = "The new plant is a big win for Fort Worth taxpayers, the mayor said. Construction starts in March."
    assert any("big win" in s for s in _sentences(quoted))                      # someone's verdict, attributed, stays


def test_a_story_about_animals_or_a_building_never_searches_the_city():
    """Nov 30, render 414: "Where to help Tarrant area pets this holiday season" searched "Arlington Texas downtown" (for
    "Arlington Animal Services" in its lead) and found the Arlington Public Library."""
    from ftworthtv.models import Story
    from ftworthtv.writer import topic_image_query
    pets = Story(id="p", source="Fort Worth Report", source_kind="rss", url="https://x",
                 title="Where to help Tarrant area pets this holiday season", summary="Arlington Animal Services' drive runs through Jan. 15.")
    assert topic_image_query(pets, "Fort Worth skyline") == "dogs at animal shelter"
    library = Story(id="l", source="City of Fort Worth", source_kind="rss", url="https://x",
                    title="Library nets award for boosting accessibility", summary="The Arlington branch was honored.")
    assert "arlington" not in topic_image_query(library, "Fort Worth skyline").lower()
    plaza = Story(id="c", source="City of Arlington", source_kind="rss", url="https://x", title="Arlington opens new plaza", summary="In Arlington.")
    assert topic_image_query(plaza, "Fort Worth skyline") == "Arlington Texas downtown"          # other stories keep the city beat


def test_a_faiths_words_are_not_our_sentences():
    """Nov 30, render 417: the Sikh parade story's caption carried "The Lord listened to the cries of humanity and sent Guru Nanak
    to this world. With his teachings, Guru Nanak established righteousness upon four pillars ..." in the page's own voice."""
    from ftworthtv.writer import _sentences
    text = ("The parade is part of an international celebration of Guru Nanak, the founder of Sikhism. "
            "The Lord listened to the cries of humanity and sent Guru Nanak to this world. "
            "With his teachings, Guru Nanak established righteousness upon four pillars, bringing together all of humanity. "
            "Members of the Gurdwara Sikh Sangat gathered at the temple Nov. 29 for a nagar kirtan, or a parade.")
    out = _sentences(text)
    assert not any("The Lord" in s or "righteousness" in s for s in out) and any("nagar kirtan" in s for s in out)
    assert _sentences("Sikhs believe God sent Guru Nanak to teach equality. The parade drew hundreds.")[0].startswith("Sikhs believe")


def test_a_guides_opening_invitation_gives_way_to_the_news():
    """Nov 30, render 418: the Fort Worth Report's Arlington holiday guide opened "Celebrate the season with parades, festivals
    and seasonal performances across the city."."""
    from ftworthtv.writer import _sentences
    text = ("Celebrate the season with parades, festivals and seasonal performances across the city. "
            "Arlington is lighting up with all kinds of festivities this December. "
            "Downtown Arlington is ready to light up for the holidays with a Christmas tree lighting event.")
    out = _sentences(text)
    assert out[0].startswith("Arlington is lighting up") and not any(s.startswith("Celebrate") for s in out)
    dated = "Register by Dec. 5 at the Central Library for the toy drive. The drive serves 2,000 families."
    assert _sentences(dated)[0].startswith("Register by Dec. 5")                 # an invitation with a date and a place stays


def test_earlier_this_month_in_text_written_last_month_is_last_month():
    """Dec 1, render 430: KVUE's "Dallas County Sheriff signs controversial agreement with ICE", fed at 4:36 am on Dec. 1, said
    the sheriff "signed the agreement earlier this month" (in November)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.writer import shift_stale_month
    tz = ZoneInfo("America/Chicago")
    cap = "Sheriff Marian Brown signed the agreement earlier this month with little fanfare, documents published Monday show."
    assert "signed the agreement last month with" in shift_stale_month(cap, datetime(2026, 12, 1, 7, tzinfo=tz),
                                                                         datetime(2026, 12, 1, 4, 36, tzinfo=tz))
    assert shift_stale_month("Earlier this month, the council voted.", datetime(2026, 12, 2, 9, tzinfo=tz),
                             datetime(2026, 11, 30, 18, tzinfo=tz)) == "Last month, the council voted."
    assert shift_stale_month(cap, datetime(2026, 12, 9, 7, tzinfo=tz), datetime(2026, 12, 8, 4, tzinfo=tz)) == cap   # mid-month: as written


def test_a_profiles_own_prose_never_reaches_a_caption():
    """Dec 1, render 431: the Fort Worth Report's FWISD teen profile was captioned "Between challenging classes, all-star
    cheerleading and a nonprofit she founded, finding extra hours in the day is something of an art form." and "But for the
    Fort Worth ISD student, the effort is worth it, especially when it means making a difference in someone else's life." """
    from ftworthtv.writer import _sentences
    text = ("Averly Rose Johnson, a student at FWISD's Paschal High School, was named to the 18 Under 18 list. Between challenging "
            "classes, all-star cheerleading and a nonprofit she founded, finding extra hours in the day is something of an art "
            "form. But for the Fort Worth ISD student, the effort is worth it, especially when it means making a difference in "
            "someone else's life. Her nonprofit collects gently used shoes for people who need them.")
    out = " ".join(_sentences(text))
    assert "art form" not in out and "worth it" not in out
    assert "named to the 18 Under 18 list" in out and "collects gently used shoes" in out


def test_a_tip_line_survives_the_second_person_rule():
    """Dec 1, render 447: NBC 5's AMBER Alert for a missing Plano girl lost "If you see her or have info, call 911 and reference
    26-240517." to the rule that drops a columnist's second person."""
    from ftworthtv.writer import _sentences, tip_line
    text = ("Police say Monita Pasham has an autoimmune condition that can cause confusion. If you see her or have info, call 911 "
            "and reference 26-240517. Plano Police said they were looking for Monita Pasham Monday night.")
    assert "If you see her or have info, call 911 and reference 26-240517." in _sentences(text)
    assert tip_line("Anyone with information is asked to call Crime Stoppers at 817-469-8477.")
    assert not tip_line("If you love tacos, you'll want to call your friends.")
    assert "you'll love" not in " ".join(_sentences("The restaurant opens Friday. If you like brisket, you'll love the menu."))


def test_an_articles_full_text_names_the_people_its_headline_names():
    """Dec 1, render 457: NBC 5's "Gov.-elect Gina Hinojosa vows to keep politics out of public safety as she prepares to lead
    Texas" carried the Dallas Mavericks arena article in content:encoded (as did the feed's Kroger, AMBER Alert, forecast,
    Forney fire and Mesquite items), shared "keep" and "she" with it, was filed as sports and held for the next morning."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category
    from ftworthtv.sources.rss import about_headline, headline_names, parse_feed
    mavs = ("The Dallas Mavericks are no longer looking to North Dallas for their next home. Instead, a $3.235 billion development "
            "plan would keep the team in the heart of downtown while preserving Dallas City Hall. The Dallas City Council voted "
            "unanimously Tuesday to advance plans for a new $2 billion basketball arena and entertainment district near City Hall "
            "and the Kay Bailey Hutchison Convention Center. City Manager Kimberly Bizor Tolbert announced the partnership "
            "following a lengthy executive session. She said negotiations between the city and the Mavericks had been underway.")
    gov = "Gov.-elect Gina Hinojosa vows to keep politics out of public safety as she prepares to lead Texas"
    assert headline_names(gov) == ["Gina", "Hinojosa"]
    assert headline_names("Jason Eck Named TCU’s Head Football Coach") == []        # Title Case names nothing this way
    assert not about_headline(gov, mavs)
    assert about_headline("New downtown arena planned for Dallas Mavericks under new deal with City of Dallas", mavs)
    assert about_headline(gov, "Gov.-elect Gina Hinojosa said Tuesday she would keep politics out of public safety decisions "
                               "when she takes office in January, telling a gathering of police chiefs in Austin that the state's "
                               "troopers and local departments would get what they need regardless of which party their cities "
                               "vote for, and that her budget would include raises for officers across the state of Texas.")
    feed = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><title>NBC 5</title>
<item><title>{gov}</title><link>https://www.nbcdfw.com/news/local/gov-elect/1/</link><description></description>
<content:encoded><![CDATA[<p>{mavs}</p>]]></content:encoded></item>
<item><title>Woman airlifted, firefighter hospitalized after Forney house fire</title><link>https://www.nbcdfw.com/news/local/forney/2/</link>
<description></description><content:encoded><![CDATA[<p>{mavs}</p>]]></content:encoded></item>
</channel></rss>"""
    stories = parse_feed({"name": "NBC 5 DFW"}, feed, datetime(2026, 12, 2, tzinfo=timezone.utc))
    assert [s.summary for s in stories] == ["", ""]
    assert infer_category(stories[0]) == "politics"


def test_a_video_description_that_opens_mid_sentence_is_not_a_lead():
    """Dec 2, render 468: WFAA's YouTube "Wienerschnitzel plans new Fort Worth location" came with ", adding to its 40 other
    Texas locations." and the link post's caption carried the fragment."""
    from ftworthtv import writer
    assert writer._first_sentence(", adding to its 40 other Texas locations.", 200) == ""
    assert writer._first_sentence("adding to its 40 other Texas locations across the state.", 200) == ""
    assert writer._first_sentence("The city will hear from residents at an upcoming meeting.", 200)
    assert writer._first_sentence("iPhone owners in Fort Worth report outages across the city today.", 200)


def test_an_all_caps_release_title_keeps_its_names_whole():
    """Dec 3, render 473: word by word, "FOOD" went lower case (the release also says "mobile food distribution") and the card
    read "Tarrant Area food Bank"; the release's own dateline "Arlington, Texas — " opened the caption; and its 245-character
    lead, the only sentence with what and when, was dropped for length."""
    from ftworthtv.writer import _DATELINE_RE, _sentences, _tidy
    title = ("TARRANT AREA FOOD BANK TO PARTNER WITH TEXAS RANGERS BASEBALL FOUNDATION & AMERICAN AIRLINES TO HOST HOLIDAY "
             "FOOD DISTRIBUTION AT GLOBE LIFE FIELD ON TUESDAY, DECEMBER 15")
    body = ("Arlington, Texas — Tarrant Area Food Bank (TAFB), the Texas Rangers Baseball Foundation, and American Airlines today "
            "announced plans to host a large-scale holiday mobile food distribution at Globe Life Field from 10:00 a.m. to 1:00 "
            "p.m. CT on Tuesday, December 15. The event will be open to the public while supplies last and will take place in "
            "Tacoma Lot R and RAV4 Lot Q, located just south of Globe Life Field off Cowboys Way.")
    tidy = _tidy(title, body)
    assert tidy.startswith("Tarrant Area Food Bank to partner with Texas Rangers Baseball Foundation & American Airlines to host "
                           "holiday food distribution at Globe Life Field")
    assert not _DATELINE_RE.sub("", body).startswith("Arlington")
    assert _DATELINE_RE.sub("", "Dallas — the city council voted.") == "Dallas — the city council voted."   # no state, no dateline
    got = _sentences(body)
    assert got and got[0].startswith("Tarrant Area Food Bank") and "December 15" in got[0]


def test_render_474_rules(settings):
    """Dec 3, render 474: WFAA's "Fort Worth Mayor Mattie Parker will not seek reelection in May 2027" was dropped as a company
    press release for its "announced today"; the food bank's release of the night before kept "today announced"; CBS Texas's
    Dec 2 forecast page ("off to a cool and breezy start to Wednesday") was drafted for Thursday morning; and "Port Arthur"
    found a radar satellite scene for KVUE's message-in-a-bottle story, which is Southeast Texas's news, not ours."""
    from datetime import datetime
    from ftworthtv.filters import other_metro_title, past_forecast_day, past_forecast_page
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    from ftworthtv.writer import _sentences, personnel_press_release, press_release
    assert not press_release("Fort Worth Mayor Mattie Parker announced today that she will not seek reelection in May 2027.")
    assert not press_release("Fort Worth police announced today that the suspect was arrested.")
    assert press_release("Acme Widgets Inc. announced today the opening of its new plant in Haslet.")
    assert press_release("Hillwood, a Perot company, today announced plans to develop two speculative buildings.")
    assert personnel_press_release("LEWISVILLE, TEXAS (November 23, 2026) – McAdams, a multidisciplinary planning, design and "
                                   "engineering firm, announced today the appointment of Marilyn Ramirez as vice president.")
    got = _sentences("Arlington, Texas — Tarrant Area Food Bank (TAFB), the Texas Rangers Baseball Foundation, and American Airlines "
                     "today announced plans to host a large-scale holiday mobile food distribution at Globe Life Field on Tuesday, "
                     "December 15. The event will be open to the public while supplies last.")
    assert got[0].startswith("Tarrant Area Food Bank (TAFB), the Texas Rangers Baseball Foundation, and American Airlines announced plans")
    assert "announced today's winning numbers" in " ".join(_sentences(
        "The Texas Lottery announced today's winning numbers at a news conference in Austin on Wednesday night."))
    thursday = datetime(2026, 12, 3, 7, 0)
    cbs = "https://www.cbsnews.com/texas/news/north-texas-dfw-temperatures-forecast-12-2-2026/"
    assert past_forecast_page(cbs, "North Texas temperatures gradually climb ahead of severe weather threat", thursday)
    assert not past_forecast_page(cbs.replace("12-2-2026", "12-3-2026"), "North Texas temperatures climb", thursday)
    assert not past_forecast_page("https://www.cbsnews.com/texas/news/fort-worth-council-vote-12-2-2026/", "Council votes", thursday)
    assert past_forecast_page("https://example.com/weather/2026/12/01/dfw-forecast/", "DFW weather", thursday)
    assert past_forecast_day("North Texas is off to a cool and breezy start to Wednesday, but temperatures will climb.", thursday) == "Wednesday"
    assert past_forecast_day("Expect a wet start to Thursday with storms east of I-35.", thursday) == ""
    assert past_forecast_day("Expect a wet start to Friday with storms east of I-35.", thursday) == ""       # written the night before
    sar = PhotoCandidate(id="x", url="https://upload.wikimedia.org/x.tiff", credit="Photo: Umbra Lab, Inc via Wikimedia Commons (CC BY 4.0)",
                         license="CC BY 4.0", provider="wikimedia", title="File:Port Arthur, Jefferson County, Texas, United States "
                         "(2026-11-11-18-21-15 UMBRA-09).tiff",
                         source_url="https://commons.wikimedia.org/wiki/File:Port_Arthur,_Jefferson_County,_Texas,_United_States_"
                                    "(2026-11-11-18-21-15_UMBRA-09).tiff")
    assert not_a_photo(sar)
    assert other_metro_title("A couple searches for Port Arthur, Texas, family after finding 1967 message in a bottle in Florida")
    assert not other_metro_title("Texas rabies cases top 2025 totals")


def test_the_mayor_is_shown_by_her_own_portrait(settings, now):
    """Dec 3, render 474: every outlet led with "Fort Worth Mayor Mattie Parker won't run for reelection", and each went without a
    picture (a person is never searched for unseen; City Hall is not the mayor). Her portrait, looked at and filed in the
    library, is the story's picture."""
    from datetime import timedelta
    from ftworthtv.images.subject import plan_subject, subject_fits
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    title = "Fort Worth Mayor Mattie Parker won't run for reelection"
    body = "Fort Worth Mayor Mattie Parker said Wednesday she will not seek a fourth term in the May 2027 election."
    plan = plan_subject(title, body, "politics")
    assert plan.entity_topics[0] == "mattie-parker"
    assert subject_fits(title, body, "politics", "topic:mattie-parker")[0]
    assert "mattie-parker" not in plan_subject("Parker County commissioners approve jail contract", "", "politics").entity_topics
    story = Story(id="mp1", source="NBC 5 DFW", source_kind="rss", title=title, summary=body, url="https://example.com/parker",
                  published=now - timedelta(hours=1), category_hint="politics", extra={"scope": "local"})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert [d.story.id for d in report.drafts] == ["mp1"]
    assert report.drafts[0].image.photo_id == "lib-mayor-mattie-parker-wiki-1-of-1-jpg"


def test_the_sentence_that_names_her_in_full_leads():
    # Dec 3, render 475: the dek called the mayor "Parker" ahead of the lede that names her and says she won't run again
    summary = ("After taking office in 2021, Parker led Fort Worth during its rise to 10th largest U.S. city. Fort Worth Mayor "
               "Mattie Parker won’t seek reelection next year, she announced Thursday morning. She headed the city council "
               "through massive economic growth and development, including the opening of the Texas A&M campus in downtown.")
    sents = _sentences(summary, title="Fort Worth Mayor Mattie Parker won’t seek reelection in 2027")
    assert sents[0].startswith("Fort Worth Mayor Mattie Parker won’t seek reelection next year")
    assert sents[1].startswith("After taking office in 2021, Parker led")
    # the same for a signing whose dek starts with the player's surname
    summary = ("Mullins, 32, a one-time top-10 finisher in the AL MVP voting, is now primarily considered an excellent defender "
               "with above-average speed. The Texas Rangers and veteran center fielder Cedric Mullins finalized a $3.75 million, "
               "one-year contract on Monday.")
    sents = _sentences(summary, title="Texas Rangers finalize $3.75M, one-year deal with veteran CF Cedric Mullins")
    assert sents[0].startswith("The Texas Rangers and veteran center fielder Cedric Mullins finalized")
    # a team or a title before the name is not a first name: "Rangers" and "Mayor Parker" stay where they are
    summary = ("The Rangers added depth to the bullpen before the winter meetings. Texas Rangers officials confirmed the deal "
               "on Monday afternoon.")
    sents = _sentences(summary, title="Texas Rangers add a reliever")
    assert sents[0].startswith("The Rangers added depth")
    summary = ("After taking office in 2021, Parker led Fort Worth during its rise. Mayor Parker said Thursday she will not "
               "run for a second full term.")
    sents = _sentences(summary, title="Mayor Parker won’t run again")
    assert sents[0].startswith("After taking office in 2021, Parker led")


def test_render_476_rules():
    from zoneinfo import ZoneInfo
    from ftworthtv.writer import drop_passed_commute
    # a caption that opens on a bare surname names the person the headline names in full
    summary = ("Bibb, the Dallas Wings’ CEO and managing partner, spoke about the WNBA team’s path forward in an interview "
               "with NBC 5’s Wayne Carter on Wednesday. The Dallas Mavericks are working with city leaders to make downtown "
               "their home of the future.")
    sents = _sentences(summary, title="With Mavericks moving downtown, Wings want solutions from Dallas: CEO Greg Bibb")
    assert sents[0].startswith("Greg Bibb, the Dallas Wings’ CEO and managing partner, spoke")
    # ... not from a headline in title case, nor for a word that nothing marks as a person
    summary = "Rain, the first in weeks, will spread across Tarrant County through the morning hours on Thursday."
    assert _sentences(summary, title="Heavy Rain Expected Across North Texas")[0].startswith("Rain, the first in weeks")
    summary = "Crews worked through the night to clear the wreck from the eastbound lanes of Interstate 30."
    assert _sentences(summary, title="Fire Crews clear a wreck on I-30 in Arlington")[0].startswith("Crews worked")
    # a sentence that looks ahead to a commute goes once the commute is over
    tz = ZoneInfo("America/Chicago")
    cap = ("Rain is quickly moving in from the west and will become widespread during the morning commute. It's a First Alert "
           "Weather Day due to disruptive heavy rain and some thunderstorms throughout Thursday.\n\nThe threat of any severe "
           "storms will be well out to the east as the front pushes through.")
    assert drop_passed_commute(cap, datetime(2026, 12, 3, 7, 30, tzinfo=tz)) == cap
    assert drop_passed_commute(cap, datetime(2026, 12, 3, 9, 41, tzinfo=tz)) == (
        "It's a First Alert Weather Day due to disruptive heavy rain and some thunderstorms throughout Thursday.\n\n"
        "The threat of any severe storms will be well out to the east as the front pushes through.")
    past = "Rain slowed the morning commute across Fort Worth, with several crashes reported on Interstate 35W."
    assert drop_passed_commute(past, datetime(2026, 12, 3, 10, 0, tzinfo=tz)) == past
    eve = "Storms could arrive during the evening commute in Fort Worth. Highs reach 76 degrees today."
    assert drop_passed_commute(eve, datetime(2026, 12, 3, 18, 30, tzinfo=tz)) == eve
    assert drop_passed_commute(eve, datetime(2026, 12, 3, 19, 5, tzinfo=tz)) == "Highs reach 76 degrees today."
    assert drop_passed_commute("Expect delays on the morning commute along Loop 820 and I-35W.",
                               datetime(2026, 12, 3, 9, 30, tzinfo=tz)) == ""


def test_a_youth_program_a_police_officer_started_is_community_news():
    # Dec 3, render 476: WFAA's video was filed as crime for the officer who started the program
    from ftworthtv.filters import infer_category
    story = Story(id="y", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=E9KzTPTHQfI",
                  title="Arlington mother said her son's life has improved thanks to a local youth program",
                  summary="Arlington mother said her son's life has improved thanks to a local youth program started by a police officer.")
    assert infer_category(story) == "community"
    crime = Story(id="c", source="WFAA", source_kind="rss", url="https://x/c",
                  title="Police arrest former youth program director on theft charges in Arlington",
                  summary="Arlington police arrested a former youth program director accused of stealing donations.")
    assert infer_category(crime) == "crime"


def test_render_477_rules(settings, now):
    from ftworthtv.filters import elsewhere_opening
    from ftworthtv.writer import roundup_without_picks, write_copy
    # a sentence pointing to the outlet's own list goes
    intro = ("With the beginning of December come many holiday-themed events, with more than half of this week's list devoted "
             "to parades/festivals, concerts, and theater productions celebrating the season. Below are the best ways to spend "
             "your free time this weekend. If you want more options, check out the calendar for an even longer list of the city's "
             "best events.")
    assert not any(s.startswith(("Below are", "If you want more options")) for s in _sentences(intro))
    # a roundup of picks the caption cannot carry is skipped
    title = "These are the 19 best things to do in Fort Worth this weekend"
    assert roundup_without_picks(title, intro)
    assert roundup_without_picks("Where to eat in Fort Worth: 5 tasty new restaurants to try", "")
    assert not roundup_without_picks("2 minors killed, 3 others seriously injured after van crashes and catches fire in Fort Worth", "")
    assert not roundup_without_picks("Fort Worth ISD board votes to close 18 schools", "")
    story = Story(id="r", source="CultureMap Fort Worth", source_kind="rss", title=title, summary=intro,
                  url="https://fortworth.culturemap.com/news/entertainment/weekend-events-12-3-26/", category="culture")
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert copy.skip and copy.skip_reason == "a roundup whose picks the caption cannot carry"
    # a company opening something in a far city is that city's news
    assert elsewhere_opening("Netflix to Open Las Vegas Entertainment Venue in Summer 2027, Including Wonka’s Chocolate Factory Tour") == "las vegas"
    assert elsewhere_opening("Netflix House opens at Galleria Dallas with a Wonka chocolate room") == ""
    assert elsewhere_opening("Taylor Swift opens up about her New York years in a new interview") == ""


def test_render_478_rules(settings, now):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import (elsewhere_opening, lead_day, named_people, same_outlet_story, same_people,
                                   same_vote_of_confidence)
    from ftworthtv.writer import police_beat_misfit, topic_image_query
    # the far city a headline leaves out is read in its lead
    thr = ("The streamer's upcoming Netflix House in Las Vegas will include a 'Charlie & The Chocolate Factory' experience alongside "
           "a familiar 'Squid Game' activation, and will debut an \"& Chill\" bar.")
    assert elsewhere_opening("Netflix Is Recreating Willy Wonka’s Chocolate Factory for Its Latest Experiential Push", thr) == "las vegas"
    assert elsewhere_opening("Taylor Swift announces new album", "Swift will debut the album at her upcoming show in Los Angeles.") == ""
    assert elsewhere_opening("Netflix House comes to Texas", "The upcoming Netflix House in Dallas will include a Wonka room.") == ""
    # an owner saying his coach will finish the season is the same backing as his committing to him for the rest of it
    cbs = "Cowboys' Jerry Jones says Brian Schottenheimer will finish season, won't guarantee 2027 return"
    espn = "Cowboys' Jones commits to Schottenheimer for rest of season, not beyond"
    lead = ("Cowboys owner and general manager Jerry Jones backed Brian Schottenheimer but stopped short of saying the head coach "
            "definitively would be back in 2027. \"Again, there's a decision I've made,\" Jones said on 105.3 The Fan in Dallas on "
            "Wednesday morning.")
    assert same_vote_of_confidence(espn, lead, cbs)
    # the same two people, by the surnames of those named in full
    assert named_people(lead) == {"jones", "schottenheimer"}
    assert named_people("Dallas Cowboys host Detroit Lions at AT&T Stadium") == set()
    assert same_people(espn, lead, cbs)
    assert not same_people("Cowboys' Prescott, Lamb lead rout of Lions", "Dak Prescott and CeeDee Lamb connected twice.", cbs)
    # the day the lead dates what was said or done; a weekday it looks ahead to dates nothing
    thu = datetime(2026, 12, 3, 8, 16, tzinfo=ZoneInfo("America/Chicago"))
    assert lead_day(lead, thu).isoformat() == "2026-12-02"
    assert lead_day("Jones said Schottenheimer will coach Sunday against the Lions.", thu) is None
    # one outlet's article and video of the same interview
    video = "Arlington mother said her son's life has improved thanks to a local youth program"
    article = "North Texas mother shares how an officer's mentorship program helps troubled teens turn their lives around"
    article_lead = ("A veteran Arlington police sergeant is working to reach young people, especially troubled teens, through a "
                    "mentorship program that he started outside his police duties. \"My son, both of them have calmed down,\" said "
                    "Erica Goosby, a mother who enrolled her teenage son and nephew in the program.")
    assert same_outlet_story(article, article_lead, video)
    parade = "Fort Worth Parade of Lights returns for 44th year to kick off holiday season"
    assert not same_outlet_story("Christmas in the Garden returns to Fort Worth Botanic Garden",
                                 "The holiday lights return to kick off the season at the garden for a fifth year.", parade)
    assert not same_outlet_story("Dallas Cowboys to light AT&T Stadium red for Salvation Army Red Kettle milestone",
                                 "The team and The Salvation Army will kick off the charity's holiday fundraising campaign, 30 years on.",
                                 parade)
    # the police beat's picture is for a crime, a crash or breaking news
    story = Story(id="w", source="WFAA", source_kind="rss", title=article, summary=article_lead, url="https://x", category="community")
    assert topic_image_query(story, "Fort Worth downtown street") == "Fort Worth downtown street"
    story.category = "crime"
    assert topic_image_query(story, "police lights street night") == "police car lights"
    assert police_beat_misfit("police car lights", "community") and not police_beat_misfit("police car lights night", "crime")


def test_render_479_rules(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, infer_category, texas_reaction_to_national
    from ftworthtv.state import State
    title = "Supreme Court weighs AR-15 bans. Here’s how a Texas group is responding"
    lead = ("The U.S. Supreme Court is weighing the constitutionality of semiautomatic rifle bans. HOUSTON — The U.S. Supreme Court "
            "heard arguments Wednesday over whether bans on AR-15s and similar semiautomatic rifles violate the Second Amendment. "
            "Texas Gun Sense says a broad ruling could limit how lawmakers respond to gun violence.")
    # a case before the justices is the law being made, not a crime
    story = Story(id="k", source="KHOU 11 Houston", source_kind="rss", title=title, summary=lead,
                  url="https://www.khou.com/article/news/politics/supreme-court-ar-15-bans-texas-reaction/285-1")
    assert infer_category(story) == "politics"
    # a national story told through a Texas group's reaction
    assert texas_reaction_to_national(title)
    assert texas_reaction_to_national("Congress passes farm bill; how Texas farmers are reacting")
    assert not texas_reaction_to_national("Texas Supreme Court weighs eligibility; here's how Texas groups are responding")
    assert not texas_reaction_to_national("Supreme Court to hear Texas redistricting case")
    assert not texas_reaction_to_national("Texans react to Cowboys' loss")
    teaser = Story(id="t", source="KHOU 11 Houston", source_kind="rss", title=title,
                   summary="The U.S. Supreme Court is weighing the constitutionality of semiautomatic rifle bans. Here's why a Texas "
                           "gun violence prevention group is concerned.",
                   url="https://www.khou.com/article/news/politics/supreme-court-ar-15-bans-texas-reaction/285-1",
                   published=now - timedelta(hours=2))
    kept, dropped = filter_stories([teaser], settings, State(settings.state_path), now)
    assert not kept and any("Texas group's reaction" in why for _, why in dropped)


def test_render_480_rules(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import event_held_elsewhere, filter_stories, infer_category
    from ftworthtv.images.providers import foreign_place_photo
    from ftworthtv.images.subject import entities
    from ftworthtv.state import State
    from ftworthtv.writer import _sentences, trim_trailing_phrase
    title = "2027 Advocates for Healthcare: Champions Making a Difference"
    body = ("Healthcare is about more than hospitals, medical procedures, and prescriptions. At its heart, it is about people, the "
            "organizations that step forward to fill critical needs, and the advocates who believe everyone deserves an "
            "opportunity to live healthier, fuller lives. The 2027 Class of Advocates for Healthcare celebrates an extraordinary "
            "group of individuals and organizations whose work reflects a shared commitment to improving healthcare, expanding "
            "access, supporting families and strengthening the well-being of the greater Fort Worth community. Leading this "
            "distinguished class is Barclay Berdan, retired CEO of Texas Health Resources and the 2027 Advocate of the Year.")
    # a lone word the text also writes in lowercase is a common word in a longer name, never a photo search of its own
    found = entities(title, body)
    assert "Advocates" not in found and "Healthcare" not in found
    assert "Mavericks" in entities("Mavericks beat Lakers behind Flagg", "Cooper Flagg scored 30 as the Mavericks beat the Lakers.")
    # a web file set in a country the story never names
    assert foreign_place_photo("File:Wikimania 2026 Celebration by Wiki Advocates Philippines 1.jpg", f"{title} {body}")
    assert not foreign_place_photo("File:Tokyo Joshi Pro Wrestling show in Japan.jpg", "Japanese women's pro wrestling from Tokyo, Japan")
    assert not foreign_place_photo("File:Fort Worth Water Gardens.jpg", f"{title} {body}")
    assert not foreign_place_photo("File:Thanksgiving turkey dinner.jpg", "A turkey giveaway in Fort Worth")
    # a gerund that continues a list of gerunds is not a trailing phrase: the cut would end the sentence mid-list
    listed = ("The 2027 Class of Advocates for Healthcare celebrates an extraordinary group of individuals and organizations whose work "
              "reflects a shared commitment to improving healthcare, expanding access, supporting families and strengthening the "
              "well-being of the greater Fort Worth community.")
    assert trim_trailing_phrase(listed, 220) == ""
    caption = _sentences(body, title=title)
    assert caption and not any(s.endswith("expanding access.") for s in caption)
    kettle = ("The Dallas Cowboys and The Salvation Army will mark a major milestone with a lighting ceremony at AT&T Stadium on "
              "Monday, kicking off Thanksgiving week and celebrating the annual Red Kettle Campaign that raises money for families "
              "across North Texas this season.")
    assert trim_trailing_phrase(kettle, 220).endswith("AT&T Stadium on Monday.")
    # a sentence whose speaker "spoke with" no one lost the outlet's name in the feed
    lead = ('"The Big Kaiju" Shoko Nakajima spoke with about TJPW\'s third tour of Texas and defending her championship. FORNEY, Texas '
            '— Tokyo Joshi Pro Wrestling is returning to North Texas for its third tour of the Lone Star State, once again bringing '
            'its unique blend of hard-hitting pro wrestling action with a Japanese pop idol sensibility. One of the top stars of TJPW, '
            '"The Big Kaiju" Shoko Nakajima, who also holds the company\'s top belt, will be wrestling on the three shows — two on '
            'Dec. 4 and Dec. 5 in Houston and the final on Sunday, Dec. 6, in Forney at The OC, 680 Innovation Blvd.')
    wrestling = "TJPW is bringing Japanese women's pro wrestling action back to North Texas"
    assert not any("spoke with about" in s for s in _sentences(lead, title=wrestling))
    assert any("The mayor spoke to about 200 students" in s
               for s in _sentences("The mayor spoke to about 200 students at Paschal High School on Tuesday morning."))
    # a wrestling show is a show; one held in Houston and Forney is those cities' calendar
    story = Story(id="w", source="WFAA", source_kind="rss", title=wrestling, summary=lead,
                  url="https://www.wfaa.com/article/entertainment/events/tjpw-bringing-japanese-womens-pro-wrestling-action-back-north-texas/287-1",
                  published=now - timedelta(hours=3))
    assert infer_category(story) == "events"
    assert event_held_elsewhere(wrestling, lead)
    assert not event_held_elsewhere("Monster Jam returns to North Texas", "The show plays Jan. 10 in Arlington at AT&T Stadium.")
    assert not event_held_elsewhere("Holiday market returns", "The market opens Friday in downtown Fort Worth.")
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and any("another city's show" in why for _, why in dropped)


def test_render_481_rules(settings, now):
    from ftworthtv.writer import _sentences, roundup_without_picks, write_copy
    # the wire's game line has no period; the feed ran it into the next paragraph
    title = "12-0 Utah, defending champ Texas Tech, go into Big 12 title set for CFP berths"
    summary = ("Tech defeated TCU to clinch their spot; Utah is likely headed for its first College Football Playoffs, but would also "
               "like to win its first appearance in the final Big 12 Championship game. No. 2 Utah (12-0, CFP No. 2) vs. No. 8 Texas "
               "Tech (11-1, CFP No. 9), Friday, 7 p.m. CT (ABC) Utah is a lock to make the College Football Playoff for the first "
               "time. Texas Tech should be in the 12-team field for the second year in a row, outside of an unlikely lopsided loss "
               "to the Utes.")
    out = _sentences(summary, title=title)
    assert "No. 2 Utah (12-0, CFP No. 2) vs. No. 8 Texas Tech (11-1, CFP No. 9), Friday, 7 p.m. CT (ABC)." in out
    assert not any("(ABC) Utah" in s for s in out)
    assert "Utah is a lock to make the College Football Playoff for the first time." in out
    # a network named mid-sentence is not a line's end
    assert any("(ESPN) after" in s for s in _sentences(
        "The game was moved to 7 p.m. CT (ESPN) after the network asked for a later kickoff on Saturday night in Fort Worth."))
    # a numbered list of ideas, getaways or trips is a roundup: its intro alone names none of the picks
    intro = ("December not only brings in the holiday season, it also brings many opportunities to take a quick vacation to enjoy "
             "winter festivities in Dallas-Fort Worth and beyond.")
    assert roundup_without_picks("Top 10 holiday travel ideas for a Texas getaway in December", intro)
    assert roundup_without_picks("5 day trips from Fort Worth for the holidays", intro)
    assert not roundup_without_picks("TCU cracks top 10 in latest CFP rankings", intro)
    assert not roundup_without_picks("Fort Worth council weighs 3 ideas for Panther Island funding", intro)
    story = Story(id="c", source="CultureMap Fort Worth", source_kind="rss", title="Top 10 holiday travel ideas for a Texas getaway in December",
                  summary=intro, url="https://fortworth.culturemap.com/news/travel/texas-travel-ideas-december-2026/", published=now)
    copy, _ = write_copy(story, settings, now)
    assert copy.skip and "roundup" in copy.skip_reason


def test_render_482_rules(settings, now):
    from ftworthtv.filters import infer_category
    from ftworthtv.images.providers import foreign_place_photo
    from ftworthtv.images.subject import entities
    from ftworthtv.writer import _sentences
    # a film's stars are its cast, not the Dallas Stars
    dune = Story(id="d", source="The Hollywood Reporter", source_kind="rss",
                 title="‘Dune’ Stars Weigh in on Going Up Against ‘Avengers: Doomsday’ for “Dunesday” Weekend",
                 summary="Zendaya, Jason Momoa and Denis Villeneuve spoke about the upcoming box office showdown at the 'Dune: Part "
                         "Three' premiere on Wednesday.", url="https://www.hollywoodreporter.com/movies/movie-news/dune-1")
    assert infer_category(dune) != "sports"
    stars = Story(id="s", source="NBC 5 DFW", source_kind="rss", title="Stars beat Blues 4-2 behind Robertson's two goals",
                  summary="Jason Robertson scored twice as the Dallas Stars beat the St. Louis Blues 4-2 on Tuesday night.",
                  url="https://www.nbcdfw.com/news/sports/stars-central/stars-blues/1")
    assert infer_category(stars) == "sports"
    # a phrase the text also writes in lowercase is a common phrase, not a name to search
    title = ("SYNDICATE SMOKEDOWN & MUSIC FESTIVAL ANNOUNCES 2027 RETURN TO FORT WORTH STOCKYARDS HEADLINED BY COUNTRY MUSIC STAR "
             "GAVIN ADCOCK")
    release = ("Fort Worth’s Premier Music Festival & BBQ Competition Returns Saturday, April 17; Featuring New Star-Studded Country "
               "Music Lineup FORT WORTH, TEXAS: Fire up the pits and turn up the music! Hometown event organizers from the Fort Worth "
               "Stock Show Syndicate today announced the return of the Syndicate Smokedown & Music Festival , bringing its signature "
               "blend of country music, award-winning barbecue, and true Texas hospitality back to the historic Fort Worth Stockyards "
               "on Saturday, April 17, 2027 . Fort Worth’s signature spring music and BBQ celebration will feature a new lineup of "
               "nationally recognized country music artists, headlined by Gavin Adcock .")
    found = [e.lower() for e in entities(title, release)]
    assert "country music" not in found
    assert any("gavin adcock" in e for e in found)
    # a web file named for another US state the story never names
    assert foreign_place_photo("File:Midwest Country Music Theater, Sandstone, Minnesota-01.jpg", f"{title} {release}")
    assert not foreign_place_photo("File:Fort Worth Stockyards 2024.jpg", f"{title} {release}")
    assert not foreign_place_photo("File:TCU vs Kansas 2025.jpg", "TCU beat Kansas 31-24 in Lawrence on Saturday.")
    # a release's banner and dateline, and its cheer, are not sentences
    caption = _sentences(release, title=title)
    assert not any("FORT WORTH, TEXAS" in s or "Premier Music Festival" in s or s.endswith("!") for s in caption)
    # an exclamation tacked onto a fact goes alone
    assert _sentences("A freeze warning is in effect for temperatures dipping near or below 32 degrees across North Texas through "
                      "Thursday morning at 9 a.m. It's cold!")[0].endswith("at 9 a.m.")
    assert not _sentences("Fort Worth is shining bright for the holidays! The Parade of Lights draws thousands downtown every year.")[0].endswith("!")
    # a plain dateline still goes, and the sentence after it stays
    assert _sentences("FRISCO, Texas -- The Dallas Cowboys signed a veteran linebacker on Wednesday to bolster their depth before "
                      "Sunday's game.") == ["The Dallas Cowboys signed a veteran linebacker on Wednesday to bolster their depth before Sunday's game."]
    # a lowercased text says nothing about capitals: the names stay
    assert "Justin Timberlake" in entities("Justin Timberlake documentary trailer arrives", "justin timberlake's new documentary arrives.")


def test_render_483_rules():
    from pathlib import Path
    from ftworthtv.images.library import brand_mismatch, pick
    root = Path(__file__).resolve().parents[1]
    # a rival's controller is the wrong subject: the gaming topic's Sony controllers wait for a story that names PlayStation
    xbox = "xbox acquires methodical games to develop new 'halo' game; halo studios to continue work on current titles"
    for _ in range(8):                      # a random pick among the topic's files: every draw must miss the Sony ones
        photo = pick(root, ["gaming"], text=xbox)
        assert photo is None or not any(m in photo.id for m in ("playstation", "ps5", "dualsense"))
    assert brand_mismatch("File:Playstation Dualsense controller.jpg", xbox)
    assert brand_mismatch("File:InclusiveGameLab PS5-Controller CC-BY-SA 02.jpg", "nintendo switch 2 sales top 10 million")
    gta = "gta 6 is coming to playstation 5 and xbox series x|s next fall"
    assert pick(root, ["gaming"], text=gta) is not None
    assert not brand_mismatch("File:Fort Worth Water Gardens.jpg", xbox)


def test_render_484_rules(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, hypothetical_sports, venue_project, venue_saga_covered
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    # a position-by-position matchup breakdown is an analyst's forecast, and its caption was the column's rhetoric
    assert hypothetical_sports("Who has the edge in Texas vs. Georgia? Position-by-position breakdown for SEC Championship Game")
    assert hypothetical_sports("Tale of the tape: Cowboys vs. Eagles")
    assert hypothetical_sports("3 keys to victory for TCU against Baylor")
    assert not hypothetical_sports("Texas faces Georgia in the SEC Championship Game on Saturday in Atlanta")
    assert not hypothetical_sports("Fort Worth mayor hands the keys to the city to the World Series champions")
    # a team's arena project is one running story: a fourth take in two days is dropped, the third is kept
    deal = "Dallas advances $3.2 billion Mavericks arena deal downtown"
    wings = "With Mavericks moving downtown, Wings want solutions from Dallas: CEO Greg Bibb"
    plano = "Plano weighs future Stars arena as exclusive talks end; Mavs choose downtown Dallas"
    price = "Most expensive NBA arena? New proposed Mavericks home ranks among priciest in the league"
    assert all(venue_project(t) for t in (deal, wings, plano, price))
    assert not venue_project("Falcons signing Daniel Jones, per report: Former Colts starter finds new home after being released")
    assert not venue_project("Dallas Mavericks host San Antonio Spurs Friday in NBA Cup Quarterfinals")
    assert not venue_project("Stars beat Kraken 4-2 at Climate Pledge Arena")
    assert venue_saga_covered(plano, [deal, wings]) is None
    assert venue_saga_covered(price, [deal, wings, plano]) == plano
    assert venue_saga_covered("Plano, Stars resume arena talks", [deal, wings, plano]) is None     # one Stars post so far
    assert venue_saga_covered("Dallas Mavericks host San Antonio Spurs Friday in NBA Cup Quarterfinals", [deal, wings, plano]) is None
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    for i, (title, hours) in enumerate(((deal, 30), (wings, 3), (plano, 1))):
        st = Story(id=f"p{i}", source="NBC 5 DFW", source_kind="rss", title=title, summary="", url=f"https://x/{i}",
                   published=now - timedelta(hours=hours + 1), category_hint="sports", extra={"scope": "dfw"})
        state.record(PostDraft(story=st, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""), writer="template"),
                     PublishResult(ok=True, publisher="dryrun", post_id=str(i)), now - timedelta(hours=hours), day)
    take = Story(id="w1", source="WFAA Sports", source_kind="rss", title=price, url="https://www.wfaa.com/article/sports/basketball/x",
                 summary="The new planned Mavericks arena for Downtown Dallas has a reported price tag of $2 billion.",
                 published=now - timedelta(hours=1), category_hint="sports", extra={"scope": "dfw"})
    kept, dropped = filter_stories([take], settings, state, now)
    assert not kept and dropped[0][1].startswith("a team's arena project the page has posted 3 times")


def test_render_485_rules(settings, now, monkeypatch):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, same_reelection_news
    from ftworthtv.images.subject import entities
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    import ftworthtv.sources.article as article
    # an office-holder's decision not to run again is one piece of news, however each outlet words it
    posted = "Fort Worth Mayor Mattie Parker won’t seek reelection in 2027"
    assert same_reelection_news("Fort Worth Mayor Mattie Parker will not run for another term in office",
                                "Fort Worth Mayor Mattie Parker has announced that she will not run for office for another term.", posted)
    assert same_reelection_news("Fort Worth Mayor announces she will not run for re-election - why and what others are saying", "", posted)
    assert not same_reelection_news("Arlington Mayor Jim Ross will not seek reelection", "", posted)
    assert not same_reelection_news("Who will replace Mattie Parker? Candidates line up for Fort Worth mayor", "", posted)
    assert not same_reelection_news("Fort Worth Mayor Mattie Parker to lead regional transit board", "", posted)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    first = Story(id="p1", source="Fort Worth Report", source_kind="rss", title=posted, summary="", url="https://x/p1",
                  published=now - timedelta(hours=5), category_hint="politics", extra={"scope": "local"})
    state.record(PostDraft(story=first, copy=PostCopy(category="politics", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), now - timedelta(hours=4), day)
    again = Story(id="c1", source="CultureMap Fort Worth", source_kind="rss",
                  title="Fort Worth Mayor Mattie Parker will not run for another term in office",
                  summary="Fort Worth Mayor Mattie Parker has announced that she will not run for office for another term.",
                  url="https://fortworth.culturemap.com/news/city-life/mayor-mattie-parker-no-reelection/",
                  published=now - timedelta(hours=1), category_hint="politics", extra={"scope": "local"})
    kept, dropped = filter_stories([again], settings, state, now)
    assert not kept and dropped[0][1].startswith("same story already posted")
    # a season is never a photo subject: the Title Case headline searched "Holiday Season" and found a Navy stand-down
    assert "Holiday Season" not in entities("Be the Host with the Most this Holiday Season", "The most wonderful time of the year.")
    assert entities("Fort Worth Zoo kicks off the Holiday Season with Zoo Lights",
                    "The zoo opens its lights display Friday.") == ["Fort Worth Zoo", "Zoo Lights"]
    # an outlet's sponsored article is an ad, also when only the article's own lead (read after the filter) says so
    ad = Story(id="fwr1", source="Fort Worth Report", source_kind="rss", url="https://fortworthreport.org/2026/11/19/be-the-host/",
               published=now - timedelta(hours=1), title="Be the Host with the Most this Holiday Season",
               summary="The busiest time of the year for Fort Worth hosts, from the Stockyards to Arlington [...]")

    def lead(s, min_len=160):
        s.summary = ("Learn more about Central Market/H-E-B's holiday meal choices in this sponsored article by Central Market/H-E-B. "
                     "The most wonderful time of the year is also one of the busiest in Fort Worth.")
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)
    settings.offline = False
    report = run(settings, now=now, stories=[ad], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "fwr1" and r == "a sponsored article: an ad, not news" for s, r in report.skipped)


def test_render_486_rules(settings, tmp_path):
    import json
    import random
    from pathlib import Path
    from ftworthtv.images.library import closing_file, pick
    from ftworthtv.session import record_posted
    from ftworthtv.state import State
    root = Path(__file__).resolve().parents[1]
    # a store under a "CLOSES" banner says the opposite of an opening: that file is for a story about a closing only
    opening = "h-e-b to open its first store in arlington. no date has been set yet for the store's groundbreaking or opening."
    for seed in range(16):                  # a random pick among the topic's files: no draw may be the closing store
        photo = pick(root, ["heb"], text=opening, rng=random.Random(seed))
        assert photo is not None and photo.id != "lib-hebbellaireold-jpg"
    closing = "h-e-b is closing its bellaire store on sunday"
    assert any(pick(root, ["heb"], text=closing, rng=random.Random(seed)).id == "lib-hebbellaireold-jpg" for seed in range(40))
    assert closing_file("File:Abandoned Kmart store in Arlington.jpg")
    assert closing_file("File:Closed_Sears_at_Hulen_Mall.jpg")
    assert not closing_file("File:H-E-B Grocery (54860188918).jpg")
    # a draft skipped for its picture alone is tried again later; any other skip is remembered for good
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "report.json").write_text(json.dumps({"skipped_by_writer": []}), encoding="utf-8")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    record_posted(run_dir, settings, {}, {"heb1": "retry: a closing-store photo for an opening; the library rule now keeps it out",
                                          "col1": "a column, not news"})
    state = State(settings.state_path)
    assert state.tried("heb1") and not state.skipped("heb1")
    assert state.skipped("col1") and not state.tried("col1")


def test_render_487_rules(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, same_store_news
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    # NBC 5's and FOX 4's headlines for one business's new store in one city are one piece of news
    nbc = "H-E-B confirms expansion plans include North Arlington"
    fox = "H-E-B to open its first store in Arlington"
    assert same_store_news(fox, "", nbc) and same_store_news(nbc, "", fox)
    assert same_store_news("Buc-ee's opening Fort Worth store next year", "", "Buc-ee's Plans New Location In Fort Worth")
    assert same_store_news("Iconic toy retailer Toys 'R' Us opens only standalone store in Fort Worth", "",
                           "Iconic toy retailer Toys 'R' Us opens holiday pop-up store in Fort Worth")
    # another business, another city, a closing, or a "Center" that is only a venue: not the same news
    assert not same_store_news("Kroger plans new store in Fort Worth", "", "Costco opens new store in Fort Worth")
    assert not same_store_news("H-E-B to open store in Fort Worth near Alliance", "", fox)
    assert not same_store_news("H-E-B closes Arlington store", "", fox)
    assert not same_store_news("Ella Langley coming to the American Airlines Center in Dallas this spring", "",
                               "Goldmark Cultural Center hosts free Winter Open Studios and Art Market in Dallas")
    # end to end: FOX 4's story, back on retry after NBC 5's went out, is dropped; both in one render make one draft
    def heb(sid, source, title, hours):
        return Story(id=sid, source=source, source_kind="rss", title=title, url=f"https://example.com/{sid}",
                     summary="H-E-B said Wednesday it will build a store in Arlington, its first in the city.",
                     published=now - timedelta(hours=hours), category_hint="business", extra={"scope": "local"})
    settings.max_posts = 3
    report = run(settings, now=now, stories=[heb("nbc1", "NBC 5 DFW", nbc, 2), heb("fox1", "FOX 4 Dallas-Fort Worth", fox, 1)],
                 publisher_name="dryrun")
    assert len(report.drafts) == 1 and report.drafts[0].story.id in ("nbc1", "fox1")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    state.record(PostDraft(story=heb("nbc2", "NBC 5 DFW", nbc, 2), copy=PostCopy(category="business", headline="h", caption="c",
                                                                                   first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), now - timedelta(hours=1), day)
    kept, dropped = filter_stories([heb("fox2", "FOX 4 Dallas-Fort Worth", fox, 1)], settings, state, now)
    assert not kept and dropped[0][1].startswith("same story already posted")


def test_render_488_rules():
    from ftworthtv.filters import _final_scores, same_game
    # an arena deal is no game: the Mavericks' arena post must not hide a Mavericks result for two days
    assert not same_game("Dallas Mavericks defeated after Orlando Magic comeback in 104-96 win",
                         "Dallas advances $3.2 billion Mavericks arena deal downtown")
    assert not same_game("Dallas Mavericks beat San Antonio Spurs 118-110 in NBA Cup quarterfinal",
                         "New downtown arena planned for Dallas Mavericks under new deal with City of Dallas")
    # a team's record leading a preview is no score, and "Texas Tech" is one team, not "Texas" and "Tech"
    assert _final_scores("12-0 Utah, defending champ Texas Tech, go into Big 12 title set for CFP berths") == set()
    assert _final_scores("No. 9 Texas Tech beats TCU 48-27 to clinch Big 12 title game spot") == {(48, 27)}
    assert not same_game("TCU Defeated by No. 11 Texas Tech",
                         "12-0 Utah, defending champ Texas Tech, go into Big 12 title set for CFP berths")
    # the same game told twice still matches
    assert same_game("Dallas Mavericks defeated after Orlando Magic comeback in 104-96 win",
                     "Franz Wagner scores 26 points for Magic in comeback win against Mavericks")
    assert same_game("No. 9 Texas Tech beats TCU 48-27 to clinch Big 12 title game spot", "TCU Defeated by No. 11 Texas Tech")
    assert same_game("Arch Manning steps up as Longhorns blow out Arkansas", "No. 5 Texas avoids letdown, routs Arkansas 45-3")


def test_render_489_rules():
    from ftworthtv.images.providers import foreign_place_photo
    # a world city in a file name sets the photo there: a Kolkata film school's recital is not the Oscars' Film Academy
    story = ("YouTube’s $415 Million Oscars Deal Revealed as Film Academy Discloses New Financials. The Film Academy retains brand "
             "sponsorship rights, while YouTube holds global ad sales rights.")
    assert foreign_place_photo("annual-event-2025-mermaid-film-academy-kolkata.jpg", story)
    assert foreign_place_photo("file:cathédrale notre-dame de paris (67521).jpg",
                               "Notre Dame loses safety Talich to injury during SMU's opening drive")
    assert foreign_place_photo("file:clear umbrella rain liverpool (unsplash).jpg",
                               "Heavy, disruptive rain possible across North Texas as threat of severe storms returns")
    # the city the story names, and a team's city the story calls by nickname, are not foreign
    assert not foreign_place_photo("File:Tokyo Joshi Pro Wrestling show in Japan.jpg", "Japanese women's pro wrestling from Tokyo, Japan")
    assert not foreign_place_photo("File:Adrian Morejon Toronto Blue Jays.jpg", "Rangers trade for Blue Jays reliever Adrian Morejon")
    assert not foreign_place_photo("File:Paris Texas downtown.jpg", "Paris, Texas, gets a new downtown plaza")


def test_render_491_rules(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, other_metro_url
    from ftworthtv.images.subject import entities
    from ftworthtv.models import Story
    from ftworthtv.state import State
    # an out-of-market station's local section named for an area is that area's news; its statewide stories are not
    kyle = "https://www.kxan.com/news/local/hays/kyle/og-beauty-youtuber-to-be-in-kyle-for-a-meet-and-greet-this-saturday/"
    assert other_metro_url(kyle)
    assert not other_metro_url("https://www.kvue.com/article/news/local/texas/texas-snap-benefit-backlog-delays/269-e2fcd38e")
    assert not other_metro_url("https://www.kens5.com/article/news/local/luka-doncic-fan-shove-video/287-25e60df7")
    assert not other_metro_url("https://www.nbcdfw.com/news/local/fort-worth/some-story/123/")
    assert other_metro_url("https://www.kxan.com/news/local/hays/hays-cisd-takes-precautions-as-new-synthetic-opioid-circulates/")
    assert not other_metro_url("https://www.khou.com/article/news/local/texas-missing/thurlow-buchanan-fort-worth-houston-1987/285-8")
    assert not other_metro_url("https://www.kxan.com/news/local/studentnewsnow/student-news-now-texas-am-opens-moonscape/")
    title = "'OG' beauty YouTuber to be in Kyle for a meet-and-greet this Saturday"
    summary = ("Calling all 2016 makeup enthusiasts: A beauty YouTuber who's been posting videos for over a decade will be at a "
               "meet-and-greet at a Central Texas H-E-B this Saturday, Dec. 5.")
    story = Story(id="kyle1", source="KXAN Austin", source_kind="rss", title=title, summary=summary, url=kyle,
                  published=now - timedelta(hours=1))
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "another metro's local story"
    # a trade is never a photo subject, however its brand capitalises it, and neither is "OG"
    found = [e.lower() for e in entities(title, summary)]
    assert "youtuber" not in found and "og" not in found
    assert "Stockyards" in entities("Influencer arrested after Stockyards stunt", "") and \
        "Influencer" not in entities("Influencer arrested after Stockyards stunt", "")


def test_render_507_rules(settings, now, tmp_path, monkeypatch):
    """Dec 4, render 507: the beat search "Christmas lights downtown" found "Natchitoches Christmas Lights of 2021 01.jpg" (the
    Cane River riverbank in Natchitoches, Louisiana) for CultureMap's "Ultimate guide to Fort Worth's best Christmas lights for
    2026". The file name names only the town; the file's Commons categories and camera location say where it is."""
    import ftworthtv.images as images
    from ftworthtv.images import providers
    from ftworthtv.images.library import avoid_words_for
    from ftworthtv.images.providers import FORT_WORTH, _candidates_from_pages, find_photo, foreign_place_photo, km_between
    from ftworthtv.models import PostCopy, PostDraft
    from ftworthtv.state import State

    def page(pid, title, cats, lat=None, lon=None):
        meta = {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": "Wikilester 3"}, "Categories": {"value": cats}}
        if lat is not None:
            meta.update({"GPSLatitude": {"value": str(lat)}, "GPSLongitude": {"value": str(lon)}})
        return {"pageid": pid, "title": f"File:{title}.jpg",
                "imageinfo": [{"url": f"https://upload.wikimedia.org/{pid}.jpg", "width": 4000, "height": 3000, "extmetadata": meta,
                               "descriptionurl": "https://commons.wikimedia.org/wiki/File:" + title.replace(" ", "_") + ".jpg"}]}
    natchitoches, marshall, sundance, nowhere = _candidates_from_pages({"query": {"pages": [
        page(1, "Natchitoches Christmas Lights of 2021 01", "Brick sidewalks in Louisiana|Cane River Lake at Natchitoches|"
             "Christmas 2021 in Natchitoches, Louisiana|LED Christmas lighting", 31.759578, -93.086121),
        page(2, "Wonderland of Lights 2019 03", "Christmas in Texas|Harrison County Courthouse (Texas)", 32.5449, -94.3674),
        page(3, "Christmas lights in downtown Fort Worth", "Christmas in Fort Worth, Texas|Sundance Square", 32.7537, -97.3327),
        page(4, "Christmas lights on a porch", "Christmas lights"),
    ]}})
    assert "louisiana" in natchitoches.places.lower() and natchitoches.where == (31.759578, -93.086121)
    assert nowhere.where is None and not nowhere.places.count("|")
    assert km_between(FORT_WORTH, natchitoches.where) > 400 and km_between(FORT_WORTH, sundance.where) < 1
    title = "Ultimate guide to Fort Worth's best Christmas lights for 2026"
    text = (f"{title} All is bright around Fort Worth. Christmas lights are switching on across the city and in surrounding "
            "communities, perking up districts, streets, and neighborhoods with holiday sparkle this festive season.")
    # the file's name alone does not say where it is: that is how it got through
    assert not foreign_place_photo("natchitoches christmas lights of 2021 01.jpg " + natchitoches.title, text)

    def search(*cands, story=text, home=FORT_WORTH):
        monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([list(cands)]))
        return find_photo(["commons:Christmas lights downtown"], settings, avoid_words=avoid_words_for(story), fallback=False,
                          story_text=story, headline=title, stand_in=True, home=home)
    assert search(natchitoches) is None                         # its categories set it in Louisiana
    assert search(marshall) is None                             # Texas, but 290 km east: the camera's location says so
    assert search(natchitoches, marshall, nowhere, sundance) is nowhere      # a file that says nothing of where is not refused
    assert search(natchitoches, marshall, sundance) is sundance
    # a Texas story's stand-in may be anywhere in Texas, but a category naming another state is still not Texas
    assert search(marshall, story="Texas towns light up for Christmas", home=None) is marshall
    assert search(natchitoches, story="Texas towns light up for Christmas", home=None) is None
    assert search(natchitoches, story="Natchitoches, Louisiana lights its riverbank", home=None) is natchitoches
    # a named subject is the same wherever its picture was taken: a player's college categories, mistletoe filed under
    # Ukraine and a building's camera location are not where the story is (only a stand-in's are)
    prescott = providers.PhotoCandidate(id="commons-9", url="u", credit="Photo: A via Wikimedia Commons (CC BY-SA 4.0)",
                                        license="wikimedia-cc", provider="wikimedia", title="Dak Prescott 2023",
                                        source_url="https://commons.wikimedia.org/wiki/File:Dak_Prescott_2023.jpg",
                                        places="Mississippi State Bulldogs football players|Dak Prescott", where=(39.9, -75.2))
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[prescott]]))
    assert find_photo(["Dak Prescott"], settings, fallback=False, story_text="Cowboys QB Dak Prescott throws for 300 yards",
                      headline="Dak Prescott throws for 300 yards") is prescott
    mistletoe = providers.PhotoCandidate(id="commons-10", url="u", credit="Photo: B via Wikimedia Commons (CC BY-SA 4.0)",
                                         license="wikimedia-cc", provider="wikimedia", title="Viscum album 2026 G1",
                                         source_url="https://commons.wikimedia.org/wiki/File:Viscum_album_2026_G1.jpg",
                                         places="Viscum album in Ukraine|Ukraine photographs taken on 2026-01-11")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[mistletoe]]))
    story = "Why we kiss under the mistletoe: a Fort Worth botanist explains"
    assert find_photo(["mistletoe"], settings, avoid_words=avoid_words_for(story), fallback=False, story_text=story) is mistletoe
    assert find_photo(["mistletoe"], settings, avoid_words=avoid_words_for(story), fallback=False, story_text=story,
                      stand_in=True, home=FORT_WORTH) is None

    # the beat search of a local story is a stand-in told where home is; a Texas story's is a stand-in with no home
    homes = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: homes.append((k.get("stand_in"), k.get("home"))) or None)
    settings.offline = False
    for scope in ("local", "texas"):
        story = Story(id=f"lights-{scope}", source="CultureMap Fort Worth", source_kind="rss", title=title,
                      summary=text[len(title) + 1:], url="https://fortworth.culturemap.com/news/entertainment/best-christmas-lights-fort-worth/",
                      published=now, category="events", extra={"scope": scope})
        copy = PostCopy(category="events", headline=title, caption="All is bright around Fort Worth.",
                        image_query="Christmas lights downtown")
        images.plan_image(PostDraft(story=story, copy=copy, writer="template"), settings, State(tmp_path / f"{scope}.json"),
                          tmp_path / scope)
        assert homes, scope
        assert homes[0] == (True, FORT_WORTH if scope == "local" else None), (scope, homes)
        homes.clear()


def test_render_508_rules(settings, now):
    """Dec 4, render 508: WFAA's "Mayor Mattie Parker reflects on Fort Worth milestones as she prepares to leave office", whose
    lead tells of "her decision not to seek re-election in 2027", a day after "Fort Worth Mayor Mattie Parker won't seek
    reelection in 2027" went out."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, same_reelection_news
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    posted = "Fort Worth Mayor Mattie Parker won’t seek reelection in 2027"
    title = "Mayor Mattie Parker reflects on Fort Worth milestones as she prepares to leave office"
    summary = ("“I knew it was time for me to pass the torch to someone new to be mayor,” Fort Worth Mattie Parker said. FORT WORTH, "
               "Texas — Mayor Mattie Parker says she knew it was time to pass the torch and let someone new lead Fort Worth. In a "
               "one-on-one interview with WFAA at City Hall, Parker was candid about her decision not to seek re-election in 2027 , "
               "ending her time as mayor after two terms.")
    assert same_reelection_news(title, summary, posted)
    assert same_reelection_news("Keller mayor says she plans not to run again", "", "Keller Mayor Armin Mizani will not run again")
    assert not same_reelection_news("Mayor Mattie Parker reflects on Fort Worth milestones", "She took office in 2021.", posted)
    assert not same_reelection_news("Coach tells players not to run again after the whistle", "", posted)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    first = Story(id="p1", source="NBC 5 DFW", source_kind="rss", title=posted, summary="", url="https://x/p1",
                  published=now - timedelta(hours=23), category_hint="politics", extra={"scope": "local"})
    state.record(PostDraft(story=first, copy=PostCopy(category="politics", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), now - timedelta(hours=22), day)
    again = Story(id="w1", source="WFAA", source_kind="rss", title=title, summary=summary,
                  url="https://www.wfaa.com/article/news/local/mayor-mattie-parker-reflects-on-fort-worth-milestones/287-x",
                  published=now - timedelta(hours=1), category_hint="politics", extra={"scope": "local"})
    kept, dropped = filter_stories([again], settings, state, now)
    assert not kept and dropped[0][1].startswith("same story already posted")


def test_render_509_rules(settings, now):
    """Dec 4, render 509: CBS News Texas's "Texas Education Freedom Account program opens applications ..." drew UNT's
    Crumley Hall ("unt " inside "Account "), and KXAN's "Restaurant Crashes: Could safety barriers prevent injuries and
    deaths in Texas?" (the station's own count of crashes across Texas) passed as statewide traffic."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, station_investigation, statewide
    from ftworthtv.images.subject import entity_topics_for, plan_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "Texas Education Freedom Account program opens applications for second year with new priority system"
    summary = ("Families hoping to receive state funding for private school or homeschooling through the Texas Education Freedom "
               "Account (TEFA) program can begin applying for the 2027-28 school year on Dec. 8.")
    plan = plan_subject(title, summary, "community")
    assert "unt" not in plan.entity_topics and "unt-football" not in plan.entity_topics
    assert entity_topics_for(["Texas Education Freedom Account"], "community", title, summary) == []
    assert "unt" not in entity_topics_for(["Hunt County"], "community", "Hunt County commissioners approve new budget", "")
    assert "unt" not in entity_topics_for(["Mount Vernon"], "community", "Mount Vernon church celebrates 100 years", "")
    # the campus and its teams still find their pictures
    assert "unt" in entity_topics_for(["University of North Texas"], "community", "University of North Texas opens research hall", "")
    assert "unt" in entity_topics_for(["UNT"], "community", "UNT opens new research hall in Denton", "")
    assert "unt" in entity_topics_for(["UNT's"], "community", "UNT's new research hall opens in Denton", "")
    assert entity_topics_for(["Mean Green"], "sports", "Mean Green beat Rice to reach bowl eligibility", "")[0] == "unt-football"
    assert entity_topics_for(["Fort Worth Zoo"], "community", "Fort Worth Zoo welcomes baby giraffe", "") == ["zoo"]

    crashes = Story(id="kx1", source="KXAN Austin", source_kind="rss",
                    title="Restaurant Crashes: Could safety barriers prevent injuries and deaths in Texas?",
                    summary=("A KXAN investigation found 276 crashes involving restaurants across Texas since 2016, including at "
                             "least 15 in Austin, according to data compiled by the nonprofit Storefront Safety Council."),
                    url="https://www.kxan.com/cause-and-effect/restaurant-crashes-could-safety-barriers-prevent-injuries-and-deaths-in-texas/",
                    published=now - timedelta(hours=2))
    assert station_investigation(crashes) and not statewide(crashes)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    kept, dropped = filter_stories([crashes], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "other-metro traffic, not statewide"
    for words in ("KHOU 11 Investigates found 40 crashes statewide", "A KENS 5 analysis of state data found crashes across Texas",
                  "A KVUE Defenders investigation found crashes across Texas", "An investigation by KXAN found crashes across Texas"):
        assert station_investigation(Story(id="x", source="KHOU 11 Houston KENS 5 KVUE KXAN", source_kind="rss", title="Crashes",
                                           summary=words, url="https://x/x", published=now)), words
    # what still reaches the whole state: an Amber Alert, a state agency's warning, news counted across Texas by others
    amber = Story(id="a", source="KXAN Austin", source_kind="rss", title="Amber Alert issued for 2 children",
                  summary="A KXAN investigation is under way; Texas DPS issued an Amber Alert across Texas.", url="https://x/a",
                  published=now)
    assert statewide(amber)
    flu = Story(id="f", source="KXAN Austin", source_kind="rss", title="Flu cases rise across Texas",
                summary="Flu cases are rising across Texas, state health officials said.", url="https://x/f", published=now)
    assert not station_investigation(flu) and statewide(flu)
    ours = Story(id="n", source="NBC 5 DFW", source_kind="rss", title="Restaurant crashes across Texas",
                 summary="An NBC 5 investigation found 276 crashes involving restaurants across Texas since 2016.",
                 url="https://www.nbcdfw.com/investigations/restaurant-crashes/1/", published=now)
    assert not station_investigation(ours) and statewide(ours)


def test_render_510_rules(settings, now):
    """Dec 4, render 510: Billboard's "Taylor Swift Hit the Road and Took in a Chiefs Away Game With MGK and Dakota Johnson"
    (the Chiefs at the Rams in Los Angeles) took the national slot with a 2024 Eras Tour concert photo, and CBS News Texas's
    "Family questions Texas DPS efforts to notify them after veteran's fatal West Texas crash" passed as statewide traffic."""
    from datetime import timedelta
    from ftworthtv.filters import celebrity_outing, filter_stories, set_in_other_region, statewide
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)

    def nat(i, source, title):
        return Story(id=f"t{i}", source=source, source_kind="rss", title=title, summary="Some summary text about it.",
                     url=f"https://example.com/t{i}", published=now - timedelta(hours=1), extra={"national": True})
    swift = "Taylor Swift Hit the Road and Took in a Chiefs Away Game With MGK and Dakota Johnson"
    assert celebrity_outing(swift)
    assert celebrity_outing("Taylor Swift cheers on Travis Kelce at Chiefs-Rams game in Los Angeles")
    assert celebrity_outing("Beyoncé spotted courtside at the Lakers game")
    for title in ("Taylor Swift releases her new album", "Beyoncé performs at halftime of Cowboys Thanksgiving game",
                  "Travis Kelce catches two touchdowns as Chiefs beat Rams", "Fans attend vigil for victims"):
        assert not celebrity_outing(title), title
    kept, dropped = filter_stories([nat(1, "Billboard", swift),
                                    nat(2, "People", "Taylor Swift cheers on Travis Kelce at Chiefs-Rams game in Los Angeles")],
                                   settings, State(settings.state_path), now)
    assert not kept and all("in the stands" in r for _, r in dropped), dropped

    title = "Family questions Texas DPS efforts to notify them after veteran's fatal West Texas crash"
    summary = ("Texas DPS said troopers worked around the clock, on and off duty, for more than a week to locate Smith's family. "
               "The family of an Oklahoma veteran who died in a West Texas crash said they still have questions about why it took "
               "nearly 80 days for authorities to notify them of his death.")
    crash = Story(id="dps1", source="CBS News Texas", source_kind="rss", title=title, summary=summary,
                  url="https://www.cbsnews.com/texas/news/family-questions-texas-dps-veterans-fatal-west-texas-crash-12-03-26/",
                  published=now - timedelta(hours=3))
    assert set_in_other_region(title, summary) and not statewide(crash)
    kept, dropped = filter_stories([crash], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "other-metro traffic, not statewide"
    # a disaster there is still everyone's news, and so is a state agency's story set nowhere else
    flood = Story(id="f", source="CBS News Texas", source_kind="rss", title="Hill Country flood: Texas DPS rescues 20 from rising water",
                  summary="Texas DPS helicopters pulled people from rooftops.", url="https://x/f", published=now)
    assert not set_in_other_region(flood.title, flood.summary) and statewide(flood)
    scam = Story(id="s", source="CBS News Texas", source_kind="rss", title="Texas DPS warns of new driver license text scam",
                 summary="The Texas DPS says the texts ask drivers to pay a fake renewal fee.", url="https://x/s", published=now)
    assert statewide(scam)
    ours = Story(id="o", source="NBC 5 DFW", source_kind="rss", title="Texas DPS trooper hurt in North Texas crash",
                 summary="A trooper was hurt on I-35W in Fort Worth.", url="https://x/o", published=now)
    assert not set_in_other_region(ours.title, ours.summary) and statewide(ours)


def test_render_511_rules():
    """Dec 4, render 511: WFAA's "Texas environmental agency, employee retirement system confirm "cyber incidents" but few
    details" (IT outages at TCEQ and ERS) drew the Capitol rotunda as the Texas politics default. The Capitol is the picture of
    the Legislature and its lawmakers, never a stand-in for a state agency, an elected board or commission, or "Texas" itself."""
    from ftworthtv.images.library import topics_for

    def topics(title, body="", category="politics", scope="texas"):
        return topics_for(f"{title} {body}".lower(), category, scope, title=title)
    cyber = "Texas environmental agency, employee retirement system confirm “cyber incidents” but few details"
    body = ("The Texas Commission on Environmental Quality is experiencing an IT outage caused by a “cyber incident”. "
            "On Thursday, the Employees Retirement System of Texas also reported a “cyber incident”.")
    assert "capitol" not in topics(cyber, body)
    for title in ("Texas Railroad Commission's lone Democrat Jon Rosenthal outlines plans for change",
                  "With new majority, Dems on Texas board could revisit divisive social studies, reading changes",
                  "State of Texas: Agriculture commissioner-elect Clayton Tucker pushes for new data center rules",
                  "Paxton drops series of high-profile Texas lawsuits after election loss"):
        assert "capitol" not in topics(title), title
    # the Legislature, its members, its bills and its sessions keep the Capitol
    for title in ("Texas legislators file over 100 bills to repeal state laws; school vouchers, abortion ban targeted",
                  "Texas House passes bail reform package", "Abbott calls a special session on property taxes",
                  "Lawmakers return to Austin as the session opens", "State Sen. Kelly Hancock files a bill on school safety",
                  "Abbott vetoes THC ban", "Texas Senate approves redistricting map"):
        assert "capitol" in topics(title), title
    # an agency's or a statewide official's own story never gets the default: the rotunda is not their picture
    for title in ("Texas Education Agency releases A-F school ratings", "Gov. Abbott orders flags at half-staff",
                  "Texas comptroller says sales tax revenue rose 4%", "Texas Ethics Commission fines PAC"):
        assert "capitol" not in topics(title), title


def test_render_512_rules(settings, now, tmp_path, monkeypatch):
    """Dec 4, render 512: ESPN NHL's "Rangers explode for first 10-goal game since 1998 in blowout of Sharks" (the New York
    Rangers) became a DFW sports card; the Fort Worth Report's "Holiday happenings 'yule' look forward to across Fort Worth"
    fell back to a June-green downtown skyline, and its caption ran a bold subheading into the next sentence."""
    from datetime import timedelta
    import ftworthtv.images as images
    from ftworthtv.filters import filter_stories, other_teams_nickname, story_league
    from ftworthtv.images.subject import HOLIDAY_WORDS, holiday_season
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.sources.article import parse_article
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. the league names the team: the NHL's Rangers are New York's unless the story names one of ours
    title = "Rangers explode for first 10-goal game since 1998 in blowout of Sharks"
    summary = ("J.T. Miller and Alexis Lafreniere had five points apiece, and the Rangers scored 10 goals in a game for the first "
               "time since November 1998 on Thursday in a 10-3 win over the Sharks.")
    nhl_url = "https://www.espn.com/nhl/story/_/id/50680852/rangers-explode-first-10-goal-game-98-rout-sharks"
    assert story_league("ESPN NHL", nhl_url) == "nhl" and story_league("ESPN College Football", "") == "college football"
    assert story_league("MLB.com Rangers", "https://www.mlb.com/rangers/news/x") == "mlb"
    text = f"{title} {summary}".lower()
    assert other_teams_nickname(text, "ESPN NHL", nhl_url) == "the New York Rangers"
    assert other_teams_nickname(text) == "the New York Rangers"               # no feed: a 10-goal game is hockey
    assert other_teams_nickname("stars beat the rangers 4-2 as robertson scores twice", "ESPN NHL", nhl_url) == ""
    assert other_teams_nickname("rangers sign veteran reliever to a one-year deal", "ESPN MLB", "https://www.espn.com/mlb/story/_/id/1/x") == ""
    assert other_teams_nickname("cowboys beat the eagles on thanksgiving", "ESPN NFL", "https://www.espn.com/nfl/story/_/id/1/x") == ""
    assert other_teams_nickname("cowboys rally late to win the big 12 opener", "ESPN College Football",
                                "https://www.espn.com/college-football/story/_/id/1/x") == "Oklahoma State or Wyoming"
    assert other_teams_nickname("tcu holds off the cowboys in fort worth", "ESPN College Football",
                                "https://www.espn.com/college-football/story/_/id/1/x") == ""
    rangers = Story(id="nyr", source="ESPN NHL", source_kind="rss", title=title, summary=summary, url=nhl_url,
                    published=now - timedelta(hours=2), extra={"national": True})
    kept, dropped = filter_stories([rangers], settings, State(settings.state_path), now)
    assert not kept and "the New York Rangers" in dropped[0][1], dropped

    # 2. a culture or events story about the season takes a picture of the season or none: never the skyline fallback
    assert holiday_season("Holiday happenings ‘yule’ look forward to across Fort Worth", "culture")
    assert holiday_season("Christmas markets to visit in Tarrant County this weekend", "events")
    assert not holiday_season("Holiday travel: DFW Airport expects record crowds", "traffic")
    assert not holiday_season("Fort Worth's holiday closures: what's open and closed", "community")
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda queries, *a, **k: calls.append((queries, k)) or None)
    settings.offline = False
    story = Story(id="hol", source="Fort Worth Report", source_kind="rss",
                  title="Holiday happenings ‘yule’ look forward to across Fort Worth",
                  summary=("The holiday season has swept into Tarrant County, lighting up with all kinds of festivities. Head to the "
                           "Stockyards’ 25th annual Christmas celebration and parade this Saturday."),
                  url="https://fortworthreport.org/2026/12/03/holiday-happenings-yule-look-forward-to-across-fort-worth/",
                  published=now, category_hint="culture")
    story.category = "culture"
    copy, writer = write_copy(story, settings, now)
    images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls, "the beat is still looked for"
    assert all(k.get("fallback") is False for _, k in calls), calls             # no skyline standing in
    assert all(HOLIDAY_WORDS in str(q) for qs, _ in calls for q in qs), calls   # the file must name the season

    # 3. a bold heading, a dateline and a byline are not sentences of the story; a line without a full stop gets one
    page = ('<html><head><meta property="og:title" content="Holiday happenings"></head><body><article>'
            '<p><time datetime="2026-12-03T22:33:50-0600">December 3, 2026 / 10:33 PM CST</time> / CBS Texas</p>'
            '<p>The holiday season has swept into Tarrant County, lighting up with all kinds of festivities and light displays.</p>'
            '<p class="wp-block-paragraph"><a href="https://fortworthstockyards.com/events/x"><strong>Have a yee-haw holiday at the '
            'Fort Worth Stockyards</strong></a></p>'
            '<p class="wp-block-paragraph">Head to the Stockyards’ 25th annual Christmas celebration and parade this Saturday, '
            'with a plethora of festivities to experience throughout the day.</p>'
            '<p class="wp-block-paragraph"><strong>What:</strong> 25th Annual Christmas in the Stockyards</p>'
            '<p><strong>UPDATE: The parade route has moved to Exchange Avenue this year</strong></p>'
            '<p>By Paul L. Underwood</p></article></body></html>')
    got = parse_article(page, "https://fortworthreport.org/x")["summary"]
    assert "yee-haw" not in got and "CST" not in got and "Underwood" not in got, got
    assert "Head to the Stockyards’ 25th annual Christmas celebration" in got
    assert "What: 25th Annual Christmas in the Stockyards. " in got
    assert "UPDATE: The parade route has moved to Exchange Avenue this year." in got


def test_render_513_rules(settings, now):
    """Dec 4, render 513: WFAA's "DEA seizes 160 pounds of meth in Arlington hotel bust, 5 charged in federal indictment" was
    captioned with its dek alone ("Alongside federal drug distribution counts, one suspect faces ..."): the lede that says who is
    charged with what ran 235 characters, over the limit only by ", federal prosecutors announced.", and was dropped whole."""
    from ftworthtv.models import Story
    from ftworthtv.writer import _sentences, template_copy
    dek = ("Alongside federal drug distribution counts, one suspect faces an additional illegal firearm possession charge following "
           "searches by DEA Dallas agents.")
    lede = ("Five people are facing federal charges in connection with a North Texas methamphetamine trafficking ring after "
            "investigators seized more than 160 pounds of the drug across several vehicles and residences, federal prosecutors announced.")
    summary = (f"{dek} ARLINGTON, Texas — {lede} A federal grand jury returned an indictment on Dec. 1 charging Karen Perez, Luis "
               "Jacinto Figueroa, Basil Trey Duke III, Lacey Mann, and Joe Sharpton with conspiracy to distribute and possess with intent "
               "to distribute 500 grams or more of a methamphetamine mixture, according to U.S. Attorney Ryan Raybould.")
    title = "DEA seizes 160 pounds of meth in Arlington hotel bust, 5 charged in federal indictment"
    assert _sentences(summary, title=title)[:2] == [lede, dek]           # the lede keeps its attribution and opens
    story = Story(id="dea", source="WFAA", source_kind="rss", title=title, summary=summary,
                  url="https://www.wfaa.com/article/news/crime/x", published=now, category_hint="crime")
    story.category = "crime"
    assert template_copy(story, settings, now).caption.startswith("Five people are facing federal charges")
    # an additive opener never opens, whatever it adds to
    also = ("Also on Tuesday, the council approved a new contract for the city's trash pickup. Fort Worth City Council voted 7-2 to "
            "raise water rates by 4% starting in January, the city said in a statement.")
    assert _sentences(also, title="Fort Worth raises water rates")[0].startswith("Fort Worth City Council voted")
    # the extra room is for an attribution, never for a run-on: CBS Sports' dek ran into its lede without a full stop
    run_on = ("The former Texas high school coach clinched a spot in the American Conference title game on Friday. The former Texas "
              "high school coaching legend, who went 61-28 with three 10-win seasons at UTSA, takes over in Waco after Dave Aranda "
              "was fired in October Baylor is set to hire UTSA coach Jeff Traylor to the same position, according to CBS Sports' Matt Zenitz.")
    assert not any("October Baylor" in s for s in _sentences(run_on, title="Baylor set to hire UTSA coach Jeff Traylor"))


def test_render_515_rules(settings, now):
    """Dec 4, render 515: CultureMap's "Speedy new drive-thru pizza concept zooms toward north Fort Worth" (Za Zoom Drive-Thru
    Pizza) searched "Fort Worth Zoo" and found a turtle; Variety's "'Practical Magical 2' Sets HBO Max Streaming Release Date"
    passed as a national moment because IGN's "Upcoming LEGO Sets: Release Dates for 2027" also said "Sets"."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, shared_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State
    from ftworthtv.writer import template_copy, topic_image_query
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. a beat keyword is a whole word (plural included): "zoo" is not inside "zooms" or "Za Zoom"
    pizza = Story(id="zaz", source="CultureMap Fort Worth", source_kind="rss",
                  title="Speedy new drive-thru pizza concept zooms toward north Fort Worth",
                  summary=("A handy new drive-through pizza concept is coming to far north Fort Worth, one that owners say they "
                           "developed “out of necessity.” Za Zoom Drive-Thru Pizza is slated for an early 2027 opening at 4941 N. "
                           "Tarrant Pkwy., next-door to another quick-service drive-through, 7 Brew Coffee."),
                  url="https://fortworth.culturemap.com/news/restaurants-bars/za-zoom-drive-thru-pizza/", published=now,
                  category_hint="food")
    pizza.category = "food"
    assert topic_image_query(pizza, "Texas barbecue plate") == "pizza"      # the dish it names, not the beat's barbecue
    assert template_copy(pizza, settings, now).image_query == "pizza"

    def beat(title: str, default: str = "Fort Worth skyline", category: str = "culture", summary: str = "") -> str:
        st = Story(id="b", source="Fort Worth Report", source_kind="rss", title=title, summary=summary, url="https://x.org/b",
                   published=now, category_hint=category)
        st.category = category
        return topic_image_query(st, default)
    assert beat("Fort Worth Zoo welcomes a baby elephant") == "Fort Worth Zoo"
    assert beat("The Fort Worth Zoo's lights return Friday") == "Fort Worth Zoo"
    assert beat("Two Texas zoos trade giraffes") == "Fort Worth Zoo"
    assert beat("Readers pick the best tacos in Tarrant County") == "street tacos"
    assert beat("Arlington's Airways Hamburgers leaves lasting impression on loyal customers", category="food") == "hamburger"
    assert beat("Whataburger adds a spicy chicken sandwich", category="business") == "hamburger"
    # a dish only for a food or business story whose headline names it
    assert beat("Pregnant prisoner escapes in corrections vehicle after officers stop at Whataburger in New Mexico",
                "police lights street night", category="crime") == "police lights street night"
    assert beat("The Dish: Acquolina brings Italian fare to the slopes of Camp Bowie District", "Fort Worth skyline day",
                category="business", summary="The menu runs from wood-fired pizza to handmade pasta.") == "Fort Worth skyline day"
    assert beat("Parades roll through downtown Saturday") == "holiday parade downtown night"
    assert beat("Superstars of country music fill the arena", "concert") == "concert"

    # 2. a headline's verb is no subject: one outlet's film date and another's LEGO list are not one moment
    variety = "‘Practical Magical 2’ Sets HBO Max Streaming Release Date"
    lego = "Upcoming LEGO Sets: Release Dates for 2027"
    assert not shared_subject(variety, lego, "release date")
    assert shared_subject("‘Stranger Things’ final season release date set by Netflix", "Stranger Things 5 release date confirmed",
                          "release date")
    stories = [Story(id="pm2", source="Variety", source_kind="rss", title=variety,
                     summary=("“Practical Magic 2” will cast a spell on HBO Max and begin streaming on Dec. 11 after earning $68 "
                              "million at the domestic box office and $105 million worldwide."),
                     url="https://variety.com/2026/film/news/practical-magic-2-streaming-release-date-hbo-max-1236872740/",
                     published=now - timedelta(hours=1), extra={"national": True}),
               Story(id="lego", source="IGN", source_kind="rss", title=lego, summary="Every LEGO set on the way next year.",
                     url="https://www.ign.com/articles/upcoming-lego-sets-2027", published=now - timedelta(hours=1),
                     extra={"national": True})]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    assert not kept, [(s.title, s.extra) for s in kept]


def test_render_518_rules(settings, now):
    """Dec 4, render 518: Variety's interview "Shawn Levy on Breaking 'Star Wars' 'Rules' With 'Starfighter' and How Ryan
    Gosling's On-Set Improv Shaped His 'Audacious' Character" passed as a national moment: Funko's Star Wars figures headline
    also ended in "Characters", and nothing knew "<name> on <what they talk about>" for an interview."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, national_feature, shared_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    levy = ("Shawn Levy on Breaking ‘Star Wars’ ‘Rules’ With ‘Starfighter’ and How Ryan Gosling’s On-Set Improv Shaped His "
            "‘Audacious’ Character")
    funko = "Funko Unveils Star Wars 50th Anniversary Pop! Figures Featuring Classic Characters"

    # 1. a name, then "on" and what they talk about, is the trades' interview headline
    assert national_feature(levy)
    assert national_feature("Hans Zimmer on Scoring ‘Dune: Part Three,’ ‘Harry Potter’ and Why His Emotional Journey Is Just Getting Started")
    assert national_feature("Peter Berg on the ‘Two Truths’ of War in ‘The Mosquito Bowl’")
    assert national_feature("Mediawan’s Eric Hannezo on Launching French ‘SNL’ and Winning Over Gen Z Audiences")
    assert not national_feature("Elf on the run? Woman in costume arrested after low-speed chase in Massachusetts")
    assert not national_feature("Sunrise on the Reaping Director Reveals That Every Hunger Games Movie Has Initially Been Rated R")
    assert not national_feature("Kansas City Chiefs on the verge of a Super Bowl return")
    assert not national_feature("Star Wars: Episode 10 Casting Reportedly Underway, Several Young Actors Are Already in the Mix")

    # 2. "Character" is no subject: an interview and a toy line are not one moment
    assert not shared_subject(levy, funko, "star wars")
    stories = [Story(id="levy", source="Variety", source_kind="rss", title=levy,
                     summary="Shawn Levy reveals that Ryan Gosling improvised many moments in Star Wars: Starfighter.",
                     url="https://variety.com/2026/film/news/shawn-levy-ryan-gosling-improvisation-star-wars-starfighter-1236965848/",
                     published=now - timedelta(hours=1), extra={"national": True}),
               Story(id="funko", source="IGN", source_kind="rss", title=funko, summary="Funko's new wave marks the saga's 50th year.",
                     url="https://www.ign.com/articles/funko-star-wars-50th-anniversary-pop", published=now - timedelta(hours=1),
                     extra={"national": True})]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    assert not any(s.id == "levy" for s in kept), [(s.title, s.extra) for s in kept]


def test_render_519_rules(settings, now, monkeypatch):
    """Dec 4, render 519: Variety's "Harrison Ford Plays Coy About Appearing in 'Avengers: Doomsday': 'Better Red Than Dead'"
    (a /film/columns/ item) passed as a national moment and drew "N6GU Citation Sovereign, Harrison Ford, Sedona", his jet."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, national_feature
    from ftworthtv.images import providers
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Harrison Ford Plays Coy About Appearing in ‘Avengers: Doomsday’: ‘Better Red Than Dead’"
    url = "https://variety.com/2026/film/columns/harrison-ford-avengers-doomsday-better-red-than-dead-1236965489/"

    # 1. a column is a feature, never a moment
    assert national_feature(title, url)
    news_url = "https://variety.com/2026/film/news/harrison-ford-avengers-doomsday-1236965489/"
    plain = "Harrison Ford Joins ‘Avengers: Doomsday’ as Thunderbolt Ross"
    assert national_feature(plain, url) and not national_feature(plain, news_url)   # the /columns/ URL alone decides
    # Dec 14, render 855: "plays coy" is an interview's dodge in its own right now, whatever the URL
    assert national_feature(title, news_url)
    stories = [Story(id="ford", source="Variety", source_kind="rss", title=title, url=url, published=now - timedelta(hours=1),
                     summary="Harrison Ford remains tightlipped -- but jokey -- when asked if he makes an appearance in “Avengers: Doomsday.”",
                     extra={"national": True}),
               Story(id="thr", source="The Hollywood Reporter", source_kind="rss",
                     title="Chris Hemsworth Charged by Crazed Fan on ‘Avengers: Doomsday’ Red Carpet: “Whoa, Whoa!”",
                     summary="A fan rushed the actor at the film's premiere.", url="https://www.hollywoodreporter.com/movies/x-1236/",
                     published=now - timedelta(hours=1), extra={"national": True})]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    assert not any(s.id == "ford" for s in kept), [(s.title, s.extra) for s in kept]

    # 2. a person's aircraft is not their picture, unless the story is about the aircraft
    jet = providers.PhotoCandidate(id="commons-jet", url="https://upload.wikimedia.org/jet.jpg", credit="Photo: DUNCAN KIRK",
                                   license="wikimedia-cc", provider="wikimedia",
                                   source_url="https://commons.wikimedia.org/wiki/File:N6GU_Citation_Sovereign,_Harrison_Ford,_Sedona_02-12-26_(55111446824).jpg",
                                   title="File:N6GU Citation Sovereign, Harrison Ford, Sedona 02-12-26 (55111446824).jpg")
    portrait = providers.PhotoCandidate(id="commons-ford", url="https://upload.wikimedia.org/ford.jpg", credit="Photo: Gage Skidmore",
                                        license="wikimedia-cc", provider="wikimedia",
                                        source_url="https://commons.wikimedia.org/wiki/File:Harrison_Ford_by_Gage_Skidmore_3.jpg",
                                        title="File:Harrison Ford by Gage Skidmore 3.jpg")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[jet, portrait]]))
    text = f"{title} Harrison Ford remains tightlipped when asked if he makes an appearance in the film."
    assert providers.find_photo(["fresh:Harrison Ford"], settings, story_text=text, headline=title, fallback=False).id == "commons-ford"
    plane = "Harrison Ford's jet lands on the wrong runway at a California airport"
    assert providers.find_photo(["Harrison Ford"], settings, story_text=plane, headline=plane, fallback=False).id == "commons-jet"
    assert providers.person_aircraft_photo(jet.title, "Harrison Ford", text)
    assert not providers.person_aircraft_photo(jet.title, "Fort Worth Meacham Airport", text)   # not a person's search


def test_render_520_rules():
    """Dec 4, render 520: IGN's "More Previously Unseen Clips of Avengers: Doomsday Are Hitting the Internet" opened its caption
    on the fragment "As its official release date nears.", kept "... in the clip, below.", and drew "The First Family from
    Davao City & Avengers Artwork.jpg", a museum wall with the Dutertes' portrait and a meme of them as Avengers."""
    from ftworthtv import writer
    from ftworthtv.images import providers
    title = "More Previously Unseen Clips of Avengers: Doomsday Are Hitting the Internet"
    text = ("as its official release date nears. More previously unseen clips of Avengers: Doomsday are hitting the internet as its "
            "official release date nears. Good Morning America today showed off Chris Hemsworth’s Thor battling Robert Downey Jr.’s "
            "Doom on the same battlefield we’ve seen so much of in pre-launch trailers and TV spots. We have a better, longer look at "
            "how this fight players out in the clip, below. Thor, wielding Stormbreaker, strikes the ground, sending lightning "
            "bolting towards Doom.")
    out = writer._sentences(text, title=title)
    assert out[0].startswith("More previously unseen clips of Avengers: Doomsday are hitting the internet"), out
    assert not any(s.startswith("As its official") for s in out) and not any("below" in s for s in out), out
    # a brand written in lowercase opens a real sentence, and a trailer above a creek is not a pointer
    assert writer._sentences("iPhone 18 owners in Fort Worth lined up at the Apple store on Friday morning. "
                             "The store opened at 8 a.m. with about 200 people waiting outside.")[0].startswith("iPhone 18 owners")
    kept = writer._sentences("Firefighters found a travel trailer above the creek bed after the flood. "
                             "Nobody was inside the trailer when crews reached it Friday morning.")
    assert kept[0].startswith("Firefighters found a travel trailer above the creek bed"), kept
    chase = writer._sentences("Fort Worth police released dashcam video of the chase on Friday afternoon. "
                              "Officers can be seen boxing in the stolen pickup truck in the footage above.")
    assert chase == ["Fort Worth police released dashcam video of the chase on Friday afternoon."], chase

    meme = providers.PhotoCandidate(id="commons-203731279", url="https://upload.wikimedia.org/meme.jpg", credit="Photo: PAULIX04",
                                    license="wikimedia-cc", provider="wikimedia",
                                    source_url="https://commons.wikimedia.org/wiki/File:The_First_Family_from_Davao_City_%26_Avengers_Artwork.jpg",
                                    title="File:The First Family from Davao City & Avengers Artwork.jpg")
    rdj = providers.PhotoCandidate(id="commons-rdj", url="https://upload.wikimedia.org/rdj.jpg", credit="Photo: Gage Skidmore",
                                   license="wikimedia-cc", provider="wikimedia",
                                   source_url="https://commons.wikimedia.org/wiki/File:Robert_Downey_Jr_2014_Comic_Con_(cropped).jpg",
                                   title="File:Robert Downey Jr 2014 Comic Con (cropped).jpg")
    assert providers.not_a_photo(meme) and not providers.not_a_photo(rdj)


def test_render_521_rules(settings, now):
    """Dec 4, render 521: CultureMap Fort Worth's "John Travolta stars in twisty new film about JFK assassination in Dallas" (a
    movie review, /november-1963-jfk-movie-review/) was filed as sports for "stars", searched the hockey rink and went out as a
    sports text card; without "stars" it scored as crime for "assassination" and "murder"."""
    from datetime import timedelta
    from ftworthtv import writer
    from ftworthtv.filters import column_label, filter_stories, infer_category
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "John Travolta stars in twisty new film about JFK assassination in Dallas"
    url = "https://fortworth.culturemap.com/news/entertainment/november-1963-jfk-movie-review/"
    summary = ("It has been 63 years since the assassination of President John F. Kennedy, and conspiracy theories regarding his "
               "murder remain as popular as ever. The film posits that the Mafia played a big part in Kennedy getting elected in 1960.")
    story = Story(id="jfk", source="CultureMap Fort Worth", source_kind="rss", title=title, url=url, published=now - timedelta(hours=1),
                  summary=summary, extra={"scope": "dfw"})
    # 1. a review in its link is a column
    assert column_label(title, url) and not column_label(title)
    assert not column_label("Cowboys at Lions: preview and prediction", "https://www.dallasnews.com/sports/cowboys/game-preview/")
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and any(s.id == "jfk" and r == "a column" for s, r in dropped), dropped
    # 2. a film's star is not the Dallas Stars, and a film about a crime is not a crime story
    assert infer_category(story) == "culture"
    assert infer_category(Story(id="s", source="NBC 5", source_kind="rss", title="Robertson scores twice as Stars beat Blues 4-2",
                                url="https://x/s", published=now, summary="The Dallas Stars beat the St. Louis Blues on Thursday.")) == "sports"
    assert infer_category(Story(id="c", source="WFAA", source_kind="rss", title="Fort Worth man charged with murder in Stop Six shooting",
                                url="https://x/c", published=now, summary="Police said the shooting happened Tuesday night.")) == "crime"
    assert infer_category(Story(id="t", source="CBS Sports", source_kind="rss", url="https://x/t", published=now,
                                title="Why the Cowboys and Lions always play on Thanksgiving Day",
                                summary="The Cowboys have hosted a game on Thanksgiving since 1966.")) != "culture"
    # 3. the hockey rink is the Stars' beat only for a sports story
    story.category = "culture"
    assert writer.topic_image_query(story, "DEFAULT") == "DEFAULT"
    game = Story(id="g", source="NBC 5", source_kind="rss", title="Stars beat Avalanche in overtime", url="https://x/g", published=now,
                 summary="The Dallas Stars won 3-2 in overtime.", category="sports")
    assert writer.topic_image_query(game, "DEFAULT") == "hockey arena ice"


def test_render_522_rules(settings, now):
    """Dec 4, render 522: Variety's "... Producers365 Forges U.K. Alliance With Manchester's House of Dogstar" passed as local news
    for "alliance" (the keyword for AllianceTexas) and drew the Texas Capitol for "House"; the Fort Worth Report's Arlington tree
    lighting was filed as weather for the afternoon rain that had dried up before it."""
    from datetime import timedelta
    from ftworthtv.filters import _place_hit, filter_stories, infer_category
    from ftworthtv.images.subject import light_show, plan_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Ex-Sony, Amazon Production Exec Glenn Gainor’s Producers365 Forges U.K. Alliance With Manchester’s House of Dogstar"
    # 1. "alliance" is AllianceTexas only as a place
    assert not _place_hit("alliance", title.lower())
    assert not _place_hit("alliance", "the agency works in alliance with the city on the program")
    for place in ("amazon to open new fulfillment center near alliance", "alliancetexas adds 2 million square feet",
                  "fire at alliance airport hangar", "traffic is heavy in the alliance area this morning"):
        assert _place_hit("alliance", place), place
    variety = Story(id="v", source="Variety", source_kind="rss", title=title, published=now - timedelta(hours=1),
                    url="https://variety.com/2026/film/news/ex-sony-amazon-exec-glenn-gainor-producers365-dogstar-1236965596/",
                    summary="Ex-Sony, Amazon exec Glenn Gainor's Producers365 network teams with Manchester's House of Dogstar and the "
                            "LMGI, with a pre-Cannes event set for May.", extra={"national": True})
    kept, _ = filter_stories([variety], settings, State(settings.state_path), now)
    assert not kept
    # 2. a house is the Legislature only as one
    assert "capitol" not in plan_subject(title, variety.summary, "other").fallback_topics   # "Manchester's House of Dogstar"
    assert "capitol" not in plan_subject("Woman hospitalized after Benbrook house fire", "", "breaking").fallback_topics
    assert "capitol" not in plan_subject("Turkeys visit White House for presidential pardons", "", "politics").fallback_topics
    assert "capitol" not in plan_subject("US House Republicans unveil spending plan", "", "politics").fallback_topics   # Congress is not in Austin
    assert plan_subject("How two Democrats took Republican-controlled Arlington House seats", "", "politics").fallback_topics == ["capitol"]
    # 3. a tree lighting is a holiday light show, whatever the weather was that afternoon
    lighting = Story(id="t", source="Fort Worth Report", source_kind="rss", published=now - timedelta(hours=8),
                     title="Arlington residents ring in holiday spirit with tree lighting at Levitt Pavilion",
                     url="https://fortworthreport.org/2026/12/03/arlington-residents-ring-in-holiday-spirit-with-tree-lighting-at-levitt-pavilion/",
                     summary="As the afternoon rain dried up on the streets of Downtown Arlington, festive violin and saxophone sounds "
                             "poured onto the grassy lawn of Levitt Pavilion. Families lined up to visit Santa.")
    assert light_show(lighting.title) and infer_category(lighting) == "events"


def test_render_523_rules(settings, now):
    """Dec 4, render 523: IGN's "Denis Villeneuve Prays Dunesday Will Be a 'Celebration of Cinema' After Dune: Part 3's Release Date
    Was Crashed by Avengers: Doomsday" passed as a national moment on "avengers": a name, then a hope in their own quoted words, is
    an interview's color, not the moment."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, national_feature
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = ("Denis Villeneuve Prays Dunesday Will Be a 'Celebration of Cinema' After Dune: Part 3's Release Date Was Crashed by "
             "Avengers: Doomsday")
    url = ("https://www.ign.com/articles/denis-villeneuve-prays-dunesday-will-be-a-celebration-of-cinema-after-dune-part-3s-release-"
           "date-was-crashed-by-avengers-doomsday")
    assert national_feature(title, url)
    assert national_feature("Michael Fassbender Hopes Netflix’s ‘Kennedy’ Has Longevity Of ‘The Crown’")
    for news in ("Cowboys hope Lamb will return vs. Eagles", "Jerry Jones hopes Cowboys can make playoffs",
                 "Villeneuve Hopes Dune's Release Goes Well", "Dallas Cowboys Hope to Clinch NFC East Sunday",
                 "Avengers: Doomsday Breaks Box Office Record With $300 Million Opening"):
        assert not national_feature(news), news
    ign = Story(id="i", source="IGN", source_kind="rss", title=title, url=url, published=now - timedelta(hours=1),
                summary="Director Denis Villeneuve has made peace with Dune: Part 3 sharing a release date with Marvel's Avengers: "
                        "Doomsday, saying he's at least hoping that the \"weekend will be a celebration of cinema.\"",
                extra={"national": True})
    other = Story(id="v", source="Variety", source_kind="rss", published=now - timedelta(hours=2), extra={"national": True},
                  title="'Avengers: Doomsday' Tickets Go on Sale Nationwide",
                  url="https://variety.com/2026/film/news/avengers-doomsday-tickets-on-sale-1236965000/",
                  summary="Tickets for Avengers: Doomsday went on sale on Thursday.")
    kept, dropped = filter_stories([ign, other], settings, State(settings.state_path), now)
    assert ign not in kept
    assert any(s is ign and "feature" in why for s, why in dropped)


def test_render_524_rules():
    """Dec 4, render 524: Deadline's version of the Villeneuve interview waited for a picture with a quoted kicker before the name,
    which the render 523 rule missed."""
    from ftworthtv.filters import national_feature
    assert national_feature("‘Dunesday’: Denis Villeneuve Hopes ‘Dune: Part Three’ & ‘Avengers: Doomsday’ Releases “Will Be A "
                            "Celebration Of Cinema”",
                            "https://deadline.com/2026/12/dunesday-denis-villeneuve-dune-part-three-avengers-doomsday-releases-1237240958/")
    for news in ("‘Sinners’: Box Office Hopes Rise for Holiday Run", "'Dunesday': Avengers: Doomsday and Dune: Part Three Open Same Day"):
        assert not national_feature(news), news


def test_render_527_rules(now):
    """Dec 4, render 527: KVUE's "Corpus Christi man gets 24 years in prison for meth trafficking tied to Texas Mexican Mafia" was
    filed as traffic: a prison term and a trafficker are crime, whatever road the arrest was made on."""
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story

    def cat(title, summary=""):
        return infer_category(Story(id="x", source="KVUE Austin", source_kind="rss", title=title, published=now, summary=summary,
                                    url="https://www.kvue.com/article/news/local/x/503-1"))
    title = "Corpus Christi man gets 24 years in prison for meth trafficking tied to Texas Mexican Mafia"
    assert cat(title) == "crime"
    assert cat(title, "Troopers found the meth during a traffic stop on Interstate 37, northbound near the highway's frontage road.") == "crime"
    assert cat("Fentanyl trafficker from Fort Worth gets 15 years") == "crime"
    assert cat("South Dallas 'Dead End' drug market supplier gets 25 years in federal prison") == "crime"
    assert cat("Pastor who spent 20 years in prison opens Fort Worth bakery") != "crime"          # someone's past
    assert cat("Fort Worth woman who served 12 years in prison now mentors teens") != "crime"
    assert cat("Traffic backed up on I-35W after crash in north Fort Worth") == "traffic"


def test_render_528_rules(settings, now):
    """Dec 4, render 528: the City of Arlington's "Luces Navideñas de Interlochen 2026" (its Spanish version of the notice posted at
    3:18 pm) waited behind the community cap, and Texas Monthly's press-room "Texas Monthly Takes Home Prestigious Lone Star Emmys"
    behind the crime cap."""
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, outlet_press_room, spanish_title
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    for es in ("Luces Navideñas de Interlochen 2026", "Proteja a Mascotas, Plantas y Tuberías Durante las Bajas Temperaturas",
               "Six Flags Over Texas Ofrece Entrada Gratis a Personas de 65 Años o Más"):
        assert spanish_title(es), es
    for en in ("Noa Kirel, Agustín Bernasconi Release ‘Mírame Así, El Camino de Noa’ Album (EXCLUSIVE)",
               "Día de los Muertos celebration returns to Fort Worth", "José Fernández named Fort Worth ISD teacher of the year",
               "Know Before You Go: Interlochen Holiday Lights 2026"):
        assert not spanish_title(en), en
    url = "https://www.texasmonthly.com/press-room/texas-monthly-2026-lone-star-emmys/"
    assert outlet_press_room(url) and not outlet_press_room("https://www.fortworthtexas.gov/news/2026/12/City-Council-sets-final-2026-meeting")
    luces = Story(id="l", source="City of Arlington", source_kind="rss", title="Luces Navideñas de Interlochen 2026", official=True,
                  url="https://www.arlingtontx.gov/News-Articles/2026/December/Luces-Navideñas-de-Interlochen-2026",
                  published=now - timedelta(hours=4), summary="Las Luces Navideñas de Interlochen regresan para la temporada 2026.")
    tm = Story(id="t", source="Texas Monthly", source_kind="rss", title="Texas Monthly Takes Home Prestigious Lone Star Emmys", url=url,
               published=now - timedelta(hours=1), summary="Texas Monthly won Lone Star Emmys for its video work in Fort Worth and Dallas.")
    kept, dropped = filter_stories([luces, tm], settings, State(settings.state_path), now)
    assert not kept
    assert any(s is luces and "Spanish" in why for s, why in dropped)
    assert any(s is tm and "press room" in why for s, why in dropped)


def test_render_529_rules(settings):
    """Dec 4, render 529: ESPN's "Final Four previews, rivalry games, more to watch this December" and "Reid's 2027 NFL draft
    prospect rankings: Reports on the top 50 players in the class" reached the writer as national moments on "final four" and
    "nfl draft", months before either event: a big game is a moment from one wire only in its own months."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import filter_stories, sports_event_in_season
    from ftworthtv.models import Story
    from ftworthtv.state import State
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    dec = datetime(2026, 12, 4, 23, 13, tzinfo=timezone.utc)

    def espn(i, source, title, when, summary="Some summary text about it."):
        return Story(id=f"e{i}", source=source, source_kind="rss", title=title, summary=summary, url=f"https://www.espn.com/story/{i}",
                     published=when - timedelta(hours=1), extra={"national": True})

    roundup = espn(1, "ESPN College Basketball", "Final Four previews, rivalry games, more to watch this December", dec,
                   "A look at the biggest nonconference games on the December schedule.")
    board = espn(2, "ESPN NFL", "Reid's 2027 NFL draft prospect rankings: Reports on the top 50 players in the class", dec,
                 "Jordan Reid ranks the top 50 prospects for the 2027 NFL draft.")
    early_final = espn(3, "ESPN NFL", "Chiefs win Super Bowl LXI over the Eagles", dec)
    kept, dropped = filter_stories([roundup, board, early_final], settings, State(settings.state_path), dec)
    assert not kept
    why = {s.id: r for s, r in dropped}
    assert all("months from the event" in why[i] for i in ("e1", "e2", "e3")), why

    # in their own months one wire is enough, and the playoff is in season in December
    assert sports_event_in_season("final four", datetime(2027, 4, 5, tzinfo=timezone.utc))
    assert sports_event_in_season("nfl draft", datetime(2027, 4, 24, tzinfo=timezone.utc))
    assert sports_event_in_season("college football playoff", dec)
    assert sports_event_in_season("halftime show", datetime(2026, 11, 26, tzinfo=timezone.utc))   # the Thanksgiving game's show
    assert not sports_event_in_season("final four", dec) and not sports_event_in_season("nfl draft", dec)
    apr = datetime(2027, 4, 6, 3, 30, tzinfo=timezone.utc)
    title_game = espn(4, "ESPN College Basketball", "Florida beats Duke to win the national championship at the Final Four", apr)
    kept, dropped = filter_stories([title_game], settings, State(settings.state_path), apr)
    assert [s.id for s in kept] == ["e4"], dropped

    # out of season, a moment several national outlets carry still passes, as any watchlist subject does
    sep = datetime(2026, 9, 28, 23, 0, tzinfo=timezone.utc)
    a = espn(5, "ESPN NFL", "Bad Bunny to headline Super Bowl LXI halftime show", sep)
    b = Story(id="e6", source="Billboard", source_kind="rss", title="Bad Bunny Will Headline the Super Bowl LXI Halftime Show",
              summary="The NFL announced Bad Bunny as the halftime performer.", url="https://www.billboard.com/music/bad-bunny-halftime",
              published=sep - timedelta(hours=1), extra={"national": True})
    kept, dropped = filter_stories([a, b], settings, State(settings.state_path), sep)
    assert {s.id for s in kept} == {"e5", "e6"}, dropped


def test_render_530_rules(settings, monkeypatch):
    """Dec 4, render 530: the Fort Worth Report's Game Theory sentence was cut at ", located" to "Owners Patrick Lai and Erika Ramos
    said the 100-seat Arlington restaurant." (a clause with no verb), and NBC 5's Lone Star NYE fireworks story drew Commons'
    "The Dallas Convention Center seen from Reunion Tower, May 2024.jpg" as its picture of Reunion Tower."""
    from ftworthtv.images import providers
    from ftworthtv.writer import trim_trailing_phrase
    s = ("Owners Patrick Lai and Erika Ramos said the 100-seat Arlington restaurant, located at 200 E. Front St., Suite 150, has a "
         "library-inspired atmosphere and a new menu that differs from the Fort Worth establishment the married couple founded in 2019.")
    assert trim_trailing_phrase(s, 220) == ("Owners Patrick Lai and Erika Ramos said the 100-seat Arlington restaurant has a "
                                            "library-inspired atmosphere and a new menu that differs from the Fort Worth establishment "
                                            "the married couple founded in 2019.")
    longer = s[:-1] + " after years of hosting game nights for friends, neighbors and strangers in a small rented room downtown."
    assert not trim_trailing_phrase(longer, 220).endswith("Arlington restaurant.")     # too long lifted out: never the verbless head
    trailing = ("The Near Southside bakery opened its doors to customers for the first time on Saturday morning after two years of "
                "work, tucked inside the same building as a century-old print shop that served generations of Fort Worth families.")
    assert trim_trailing_phrase(trailing, 220) == ("The Near Southside bakery opened its doors to customers for the first time on "
                                                   "Saturday morning after two years of work.")     # a phrase that trails is still cut

    def cand(i, name):
        return providers.PhotoCandidate(id=f"commons-{i}", url=f"https://x/{i}.jpg", credit="c", license="wikimedia-cc",
                                        provider="wikimedia", title=name,
                                        source_url=f"https://commons.wikimedia.org/wiki/File:{name.replace(' ', '_')}.jpg")
    view = cand(1, "The Dallas Convention Center seen from Reunion Tower, May 2024")
    tower = cand(2, "Reunion Tower at night")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[view, tower]]))
    assert providers.find_photo([("Reunion Tower", (), ("reunion tower",))], settings, fallback=False) is tower
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[view]]))
    assert providers.find_photo([("Reunion Tower", (), ("reunion tower",))], settings, fallback=False) is None
    plain = lambda t: " " + t.lower() + " "
    assert providers.vantage_only(plain("dallas skyline from atop reunion tower jpg"), "reunion tower")
    assert providers.vantage_only(plain("view from reunion tower at dusk"), "reunion tower")
    for keep in ("reunion tower seen from the trinity river", "fireworks over reunion tower new year 2020", "reunion tower at night"):
        assert not providers.vantage_only(plain(keep), "reunion tower"), keep


def test_render_531_rules(settings, monkeypatch):
    """Dec 4, render 531: WFAA's "Now that the Mavericks have a new deal with the City of Dallas, what about the Stars?" drew Commons'
    "Dallas Stars and Seattle Kraken players on the ice 3-31-2025" (another night's game) and a caption that said "the team would
    build an arena" without ever naming the Mavericks or the Stars."""
    from ftworthtv.checks import caption_problems, unnamed_team
    from ftworthtv.images import providers
    from ftworthtv.models import PostCopy
    title = "Now that the Mavericks have a new deal with the City of Dallas, what about the Stars?"
    summary = ("The economic development deal paves the way for a new multi-billion dollar arena and entertainment complex. Under the "
               "deal, the team would build an arena in between a newly-renovated Kay Bailey Hutchison Convention Center and City Hall, "
               "which was saved as well.")
    story = Story(id="w", source="WFAA Sports", source_kind="rss", title=title, summary=summary, url="https://x/w")

    def cand(i, name):
        return providers.PhotoCandidate(id=f"commons-{i}", url=f"https://x/{i}.jpg", credit="c", license="wikimedia-cc",
                                        provider="wikimedia", title=f"File:{name}.jpg",
                                        source_url=f"https://commons.wikimedia.org/wiki/File:{name.replace(' ', '_')}.jpg")
    kraken = cand(1, "Dallas Stars and Seattle Kraken players on the ice 3-31-2025")
    arena = cand(2, "American Airlines Center Dallas Stars game night")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[kraken, arena]]))
    got = providers.find_photo([("Dallas Stars", (), ("dallas stars",))], settings, fallback=False, story_text=f"{title} {summary}",
                               headline=title)
    assert got is arena
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[kraken]]))
    assert providers.find_photo([("Dallas Stars", (), ("dallas stars",))], settings, fallback=False,
                                story_text=f"{title} {summary}", headline=title) is None
    assert providers.other_team_photo("Dallas Stars and Seattle Kraken players on the ice", title)
    assert not providers.other_team_photo("Dallas Stars and Seattle Kraken players on the ice",
                                          "Wyatt Johnston has a hat trick to lead the Stars to a 4-2 win over the Kraken")
    assert not providers.other_team_photo("Lightning storm over Dallas", "Storm brings hail to Fort Worth")   # not a game
    assert not providers.other_team_photo("Stars vs Kraken game", "Fort Worth council approves budget")      # story names no team
    assert providers.other_team_photo("TCU Horned Frogs vs Baylor Bears football game", "Frogs host SMU in the Iron Skillet")

    sports = lambda cap: PostCopy(headline="h", caption=cap, first_comment="Source", category="sports")
    assert any("never names the team" in p for p in caption_problems(sports(summary), story))
    assert unnamed_team(summary, title)
    named = summary.replace("the team would", "the Mavericks would")
    assert not unnamed_team(named, title)
    assert not any("never names the team" in p for p in caption_problems(sports(named), story))
    assert not unnamed_team("The team broke ground on the new practice field Monday.", "Fort Worth ISD opens new practice field")
    assert unnamed_team("This page will be updated throughout the offseason to reflect the team's latest transactions.",
                        "Latest Rangers injuries & transactions")
    assert not unnamed_team("Kyrie Irving scored 25 points and Cooper Flagg had 22 points.",
                            "Kyrie Irving scores 25, Cooper Flagg 22 as the Mavericks top the Clippers 110-100")
    assert not unnamed_team("Trailing by nine, TCU fought back before the Frogs fell to the team from Omaha, 95-87.",
                            "Horned Frogs Fall to Blue Jays, 95-87")      # "Frogs" names the Horned Frogs


def test_render_532_rules():
    """Dec 4, render 532: Deadline's "'Avengers: Doomsday' To Pay Tribute To Chadwick Boseman, 'Black Panther's Letitia Wright Says"
    was held back as crime: the article lead quotes the directors offering to "change the whole shot", and a camera's shot was read
    as a shooting."""
    from ftworthtv.filters import infer_category
    lead = ("Letitia Wright revealed that Avengers: Doomsday will pay homage to the late Black Panther star Chadwick Boseman. During a "
            "panel at CCXP, Wright shared a special moment during filming of the Russo Brothers-directed movie. “An emotional part for "
            "me was seeing the Russos stop filming and come up to me and say: ‘Hey, we see the Black Panther in you, and we wanna do "
            "something that will honor you and honor your brother, and we’re gonna change the whole shot to do that.’”")
    film = Story(id="d", source="Deadline", source_kind="rss", url="https://x/d", summary=lead,
                 title="‘Avengers: Doomsday’ To Pay Tribute To Chadwick Boseman, ‘Black Panther’s Letitia Wright Says")
    assert infer_category(film) != "crime"
    flu = Story(id="f", source="NBC 5 DFW", source_kind="rss", url="https://x/f", title="Tarrant County opens free clinics this weekend",
                summary="Residents can get free flu shots and booster shots at three county clinics on Saturday.")
    assert infer_category(flu) != "crime"
    for title, summary in (("Fort Worth man shot outside convenience store", "A man was shot in the leg Tuesday night, police said."),
                           ("Police: driver shot at officers during chase", "The driver shot at officers before crashing, police said."),
                           ("Man shot during argument in east Fort Worth", "He was shot once and taken to a hospital, police said.")):
        assert infer_category(Story(id="c", source="FOX 4", source_kind="rss", url="https://x/c", title=title, summary=summary)) == "crime", title


def test_render_536_rules(settings, monkeypatch):
    """Dec 4, render 536: WFAA's "North Texas sailor returns home nearly 85 years after attack on Pearl Harbor" searched "Pearl
    Harbor" and drew Commons' "Pearl Harbor Survivors Association Patch" (an embroidered emblem) for a sailor killed in the attack:
    a place named only in an "N years after ..." clause is history, not the story, and a patch or badge is not a photograph."""
    from ftworthtv.images import providers
    from ftworthtv.images.subject import history_only, plan_subject
    title = "North Texas sailor returns home nearly 85 years after attack on Pearl Harbor"
    plan = plan_subject(title, "Kenneth Lee Lynch was killed Dec. 7, 1941, in the attack on Pearl Harbor.", "other")
    assert "Pearl Harbor" not in plan.search_names and plan.primary != "Pearl Harbor"
    assert history_only("Pearl Harbor", title)
    assert history_only("Pearl Harbor", "Navy sailor Kenneth Lynch finally to be buried in Texas, 85 years after Pearl Harbor attack")
    assert not history_only("Pearl Harbor", "Survivors gather at Pearl Harbor 85 years after the attack")       # the story is there
    assert not history_only("JFK", "63 years since JFK assassination in Dallas")                             # the history is the story
    assert not history_only("Fort Worth Stockyards", "Months after fire, Fort Worth Stockyards building reopens")
    assert "Fort Worth Stockyards" in plan_subject("Fort Worth Stockyards reopen two years after fire", "", "other").entities

    def cand(i, name):
        return providers.PhotoCandidate(id=f"commons-{i}", url=f"https://x/{i}.jpg", credit="c", license="wikimedia-cc",
                                        provider="wikimedia", title=name,
                                        source_url=f"https://commons.wikimedia.org/wiki/File:{name.replace(' ', '_')}.jpg")
    patch = cand(1, "Pearl Harbor Survivors Association Patch")
    memorial = cand(2, "USS Arizona Memorial at Pearl Harbor")
    assert providers.not_a_photo(patch) and not providers.not_a_photo(memorial)
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[patch, memorial]]))
    assert providers.find_photo([("Pearl Harbor", (), ("pearl harbor",))], settings, fallback=False) is memorial
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[patch]]))
    assert providers.find_photo([("Pearl Harbor", (), ("pearl harbor",))], settings, fallback=False) is None
    for name in ("Fort Worth Police Department shoulder patch", "Shoulder sleeve insignia of the 36th Infantry Division",
                 "Coat of arms of Texas", "Emblem of the United States Navy", "Texas Rangers badge"):
        assert providers.emblem_file(name), name
    for name in ("Pumpkin patch at the Fort Worth Botanic Garden", "Cotton Patch Cafe in Burleson", "A patch of bluebonnets near Ennis",
                 "Fort Worth police badge pinning ceremony", "911 dispatch center in Fort Worth", "Oil patch near Midland"):
        assert not providers.emblem_file(name), name


ARLINGTON_SENTENCING = ("The driver responsible for a fatal crash in Arlington in 2024 was sentenced to eight years in prison this "
                        "week. ARLINGTON, Texas - The driver responsible for a fatal crash in Arlington in 2024 was sentenced to "
                        "eight years in prison this week. This week, 23-year-old Kenneth Polk was found guilty of intoxication "
                        "manslaughter with a deadly weapon and failure to report for his role in a 2024 fatal crash in Arlington. "
                        "Police say Polk was intoxicated when he ran a red light and hit 43-year-old motorcycle driver Julie "
                        "Maldonado. She later died at the hospital. Polk was sentenced to eight years in prison.")


def test_render_541_rules():
    """Dec 5, render 541: FOX 4's "Arlington man sentenced for 2024 crash that killed motorcycle driver" was captioned "... was
    sentenced to eight years in prison this week. This week, 23-year-old Kenneth Polk was found guilty ...": the dek and the
    lede said "this week" one after the other, so the second sentence drops its opener."""
    from ftworthtv.writer import _drop_repeated_time_opener
    got = _sentences(ARLINGTON_SENTENCING, title="Arlington man sentenced for 2024 crash that killed motorcycle driver")
    assert got[0].endswith("sentenced to eight years in prison this week.")
    assert got[1].startswith("23-year-old Kenneth Polk was found guilty of intoxication manslaughter")
    assert not any(s.startswith("This week,") for s in got)
    assert _drop_repeated_time_opener("The council met on Tuesday.", "On Tuesday, the council also approved the budget.") \
        == "The council also approved the budget."
    for prev, s in (("Police said the crash happened Tuesday.", "On Wednesday, the driver was charged with manslaughter."),
                    ("Storms are expected this week.", "This week's rain will be heaviest in Fort Worth."),
                    ("Crews worked through the night.", "Today, the road reopened to traffic."),
                    ("The vote was this week.", "This weekend, the council will hold a town hall.")):
        assert _drop_repeated_time_opener(prev, s) == s, s


SMUGGLING_LEAD = ("Two accomplices received 25- and 30-year prison terms. A New York man known as \"Ginger\" has been sentenced to "
                  "life in federal prison for leading a human smuggling enterprise that left three migrants dead in a 2024 crash in "
                  "the Texas border city of Del Rio , prosecutors said. Carlos Alberto Gonzalez, 34, pleaded guilty in June to "
                  "conspiracy to illegally transport migrants resulting in death, according to the U.S. Attorney's Office for the "
                  "Western District of Texas.")


def test_render_542_rules(settings, now):
    """Dec 5, render 542: the Texas Tribune's report of the House District 93 ruling ("North Texas House seat" in its headline,
    the district in its link) was drafted the morning after FOX 4's report of it went out, and CBS News Texas's sentence in a
    Del Rio smuggling crash passed as statewide crime on "human smuggling"."""
    from ftworthtv.filters import filter_stories, same_seat_decision, set_in_other_region, statewide
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    fox = "Democrat who won Texas House District 93 ruled ineligible to serve over past felony conviction"
    fox_url = "https://www.fox4news.com/news/texas-house-district-93-winner-ruled-ineligible-serve-over-past-felony-conviction"
    trib = Story(id="trib", source="The Texas Tribune", source_kind="rss",
                 title="Democrat who won North Texas House seat declared ineligible by secretary of state",
                 summary="Ericka Lomick suspended her campaign weeks before the election but stayed on the ballot and won. The "
                         "secretary of state said a past fraud conviction barred her from taking office.",
                 url="https://feeds.texastribune.org/link/16799/17557238/texas-house-district-93-ericka-lomick-felony-ineligible-"
                     "secretary-of-state", published=now - timedelta(hours=2), category_hint="politics", always_relevant=True)
    assert same_seat_decision(trib.title, trib.summary, fox, trib.url, fox_url)
    # another seat, another decision on the seat, or a post that reported no decision is not the same news
    assert not same_seat_decision(trib.title, trib.summary, fox, trib.url.replace("district-93", "district-94"), fox_url)
    for later in ("Court overturns ruling that Texas House District 93 winner is ineligible",
                  "Texas House District 93 winner sworn in", "Abbott calls special election for Texas House District 93"):
        assert not same_seat_decision(later, "", fox, "", fox_url), later
    assert not same_seat_decision(trib.title, trib.summary, "Texas House District 93 winner remains unknown amid eligibility dispute",
                                  trib.url, "")
    # end to end: the Tribune's story, after FOX 4's went out, is the same news
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["fox"] = {"at": (now - timedelta(hours=10)).isoformat(), "category": "politics", "scope": "texas",
                                   "kind": "rss", "source": "FOX 4 Dallas-Fort Worth", "title": fox, "url": fox_url}
    state.save()
    report = run(settings, now=now, stories=[trib], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "trib" and r.startswith("same news already posted: Democrat who won Texas House District 93")
               for s, r in report.skipped)

    cbs = Story(id="cbs", source="CBS News Texas", source_kind="rss",
                title="Human smuggling leader gets life in prison after Texas border crash killed 3, injured 3 others",
                summary=SMUGGLING_LEAD, published=now - timedelta(hours=3),
                url="https://www.cbsnews.com/texas/news/texas-del-rio-human-smuggling-deadly-crash-life-sentence-december-2026/")
    assert set_in_other_region(cbs.title, cbs.summary) and not statewide(cbs)
    kept, dropped = filter_stories([cbs], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "other-metro crime, not statewide"
    # a smuggling case set in our area, an Amber Alert or a flood on the border, and a surname are not the border's own news
    assert not set_in_other_region("Fort Worth man sentenced in Texas border smuggling case", "")
    assert not set_in_other_region("Flooding hits Texas border towns", "")
    assert not set_in_other_region("Officer Jose Del Rio honored for rescue", "")
    for title in ("Two dead in Eagle Pass shooting", "Migrant found dead in Del Rio rail yard",
                  "Cartel gunmen ambush troopers near Texas-Mexico border"):
        assert set_in_other_region(title, ""), title


def test_render_543_rules(settings, now, tmp_path, monkeypatch):
    """Dec 5, render 543: FOX 4's "Dallas man freed over 30 years after crime new DNA evidence says he did not commit" drew
    "Jail cells at the former police headquarters in San Diego": a man walking free is something that happened, and empty
    cells stand in for it. The jail is the picture of a story about the jail, never of a person's release, escape, death,
    sentence or booking, and a man cleared of a crime is no story for the police beat either."""
    import ftworthtv.images as images
    from ftworthtv.images.library import topics_for
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Dallas man freed over 30 years after crime new DNA evidence says he did not commit"
    lead = ("A Dallas man was released from jail on Friday and could be fully exonerated for a 1991 murder after new DNA testing "
            "found other individuals' DNA on the victim's body.")
    assert not {"jail", "police"} & set(topics_for(f"{title} {lead}".lower(), "crime", "dfw", title=title))
    for t in ("Inmate dies at Tarrant County jail", "Pregnant inmate with Houston-area ties back in custody after New Mexico escape",
              "Fort Worth police arrest man in deadly shooting"):
        assert "jail" not in topics_for(f"{t} booked into the jail".lower(), "crime", "local", title=t), t
    # a story about the jail itself keeps it; a police department named in the headline keeps its beat
    for t in ("Tarrant County jail population hits record high", "Texas agency recommends jail release for pregnant inmates charged "
              "with misdemeanors", "Tarrant County commissioners approve jail staffing contract"):
        assert "jail" in topics_for(f"{t} the jail".lower(), "politics", "local", title=t), t
    assert "police" in topics_for("fort worth police clear man wrongly accused in robbery", "crime", "local",
                                  title="Fort Worth police clear man wrongly accused in robbery")
    # end to end: no jail cells, no web search; the post is a text card
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append(a) or None)
    settings.offline = False
    story = Story(id="dna", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=lead,
                  url="https://www.fox4news.com/news/dallas-man-freed-33-years-after-crime-new-dna-evidence-says-he-did-not-commit",
                  published=now - timedelta(hours=9), category_hint="crime")
    story.category = "crime"
    copy, writer = write_copy(story, settings, now)
    copy = copy.model_copy(update={"category": "crime"})
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls == [] and asset.provider in ("card", "placeholder") and "jail" not in (asset.subject or "")


def test_render_545_rules(settings, now):
    """Dec 5, render 545: three drafts were skipped by hand. The City of Arlington's "A Season of Fun! Register Now for
    Arlington Parks' Winter Camps" (a call to register, after a slogan), its "The American Dream Story of Sam Mahrouq" (a
    city's profile of a businessman), and NBC 5's "Robots will soon roam Fort Worth sidewalks to assess accessibility" with
    the downtown skyline, the morning after the City of Fort Worth's own video of the same robot went out."""
    from ftworthtv.filters import call_to_apply, city_profile_feature, filter_stories, same_new_thing, same_story
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, topics_for
    from ftworthtv.state import State
    camps = "A Season of Fun! Register Now for Arlington Parks' Winter Camps"
    assert call_to_apply(camps)
    assert call_to_apply("Holiday break plans? Sign up for Fort Worth Library coding workshops")
    for t in ("Register now for free flu shots at Fort Worth libraries", "Fun! Register to vote before the runoff",
              "Winter camps fill up fast as parents scramble"):
        assert not call_to_apply(t), t
    profile = "The American Dream Story of Sam Mahrouq"
    assert city_profile_feature(profile, True)
    assert not city_profile_feature(profile, False)          # a newsroom's feature is judged as news
    for t in ("The story of Fort Worth's first library", "The Story of Christmas in the Stockyards"):
        assert not city_profile_feature(t, True), t
    # the robots: City Hall or no picture, never a city view; a headline that names downtown keeps it
    robots = "Robots will soon roam Fort Worth sidewalks to assess accessibility"
    lead = ("Fort Worth plans to deploy robots to assess parks, trails, intersections and sidewalks for accessibility concerns. "
            "During a special meeting of the Fort Worth City Council, councilmembers discussed the plan.")
    for cat in ("politics", "community", "other"):
        assert not GENERIC_CITY_TOPICS & set(topics_for(f"{robots} {lead}".lower(), cat, "local", title=robots)), cat
    t = "Fort Worth council approves downtown redevelopment plan"
    assert "downtown" in topics_for(t.lower(), "politics", "local", title=t)
    t = "City Council sets final 2026 meeting for Tuesday"
    assert not GENERIC_CITY_TOPICS & set(topics_for(t.lower(), "politics", "local", title=t))
    t = "Fort Worth economy keeps growing, report says"
    assert GENERIC_CITY_TOPICS & set(topics_for(t.lower(), "business", "local", title=t))   # a city-wide business story keeps it
    # the same robot, a day after the city's own video went out, is the same story
    daxbot = "Say Hello to Daxbot! Fort Worth's New Sidewalk Assessment Robot | City of Fort Worth"
    assert same_new_thing(robots, daxbot) and not same_story(robots, daxbot)
    assert same_new_thing("Fort Worth Police propose drones to reduce high-speed chases",
                          "Fort Worth police seek millions for drones to reduce dangerous vehicle chases")
    for a, b in (("Robots will soon roam Dallas sidewalks", daxbot),
                 ("The best robot vacuums we've tested are up to 60 percent off for Black Friday",
                  "Inside the Amazon warehouse where 4,000 robots are stress-testing your Eeros"),
                 ("Drone show lights up Panther Island in Fort Worth", "Fort Worth police use drone to find suspect")):
        assert not same_new_thing(a, b), a
    # end to end: the filter drops all three
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["dax"] = {"at": (now - timedelta(hours=24)).isoformat(), "category": "community", "scope": "local",
                                   "kind": "video", "source": "City of Fort Worth", "title": daxbot,
                                   "url": "https://www.youtube.com/watch?v=daxbot"}
    state.save()
    city = "https://www.arlingtontx.gov/News-Articles/2026/December/"
    stories = [
        Story(id="camps", source="City of Arlington", source_kind="rss", title=camps, official=True, always_relevant=True,
              summary="Looking for affordable, fun activities to keep the kids entertained during your school's winter break? "
                      "Arlington Parks, Recreation & Culture offers Winter Camps for children ages 5 to 12.",
              url=city + "A-Season-of-Fun-Register-Now-for-Arlington-Parks-Winter-Camps", published=now - timedelta(hours=3)),
        Story(id="sam", source="City of Arlington", source_kind="rss", title=profile, official=True, always_relevant=True,
              summary="Sam Mahrouq came to the U.S. from Jordan at 18 and built a successful business career in Arlington, "
                      "starting with buying and selling cars while attending UTA.",
              url=city + "The-American-Dream-Story-of-Sam-Mahrouq", published=now - timedelta(hours=3)),
        Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=robots, summary=lead, published=now - timedelta(hours=2),
              url="https://www.nbcdfw.com/news/local/sidewalk-assessing-robots-will-soon-take-to-fort-worth-streets-to-assess-"
                  "accessibility/4113457/"),
    ]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert not kept, [s.title for s in kept]
    assert reasons["camps"] == "a call to apply for a program: a notice, not news"
    assert reasons["sam"] == "a city's profile of a resident or business owner: its promotion, not news"
    assert reasons["nbc"].startswith("same story already posted (another outlet or format): Say Hello to Daxbot"), reasons["nbc"]


def test_render_548_rules(settings, now, monkeypatch):
    from datetime import timedelta
    from ftworthtv.filters import betting_promo, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    import ftworthtv.sources.article as article
    # a prediction market's prices are its own pitch, whatever team they are about
    assert betting_promo("Where Cowboys playoff chances stand entering NFL Week 13, according to Kalshi")
    assert betting_promo("Where Seahawks playoff chances stand entering NFL Week 13, according to Kalshi")
    assert betting_promo("Texas vs. Georgia", "Kalshi's trading prices list the Longhorns as underdogs in Atlanta.")
    assert betting_promo("Polymarket odds put the Mavericks behind the Thunder")
    # news about the markets themselves names no prices and stays news
    assert not betting_promo("Lakers latest in NBA to establish prediction market partnership")
    assert not betting_promo("Texas sues Kalshi over sports event contracts")
    assert not betting_promo("Where Cowboys playoff chances stand after the Thanksgiving loss to the Eagles")
    # a sports site's betting or prediction desk is a betting column, whatever its headline says
    parlays = "College football conference title bets: Miami, Texas Tech part of expert's parlays for favorites, underdogs"
    assert betting_promo(parlays, "", "https://www.cbssports.com/betting/news/college-football-conference-title-bets-miami-texas-tech/")
    assert betting_promo("Where Cowboys playoff chances stand entering NFL Week 13", "",
                         "https://www.cbssports.com/prediction/news/where-cowboys-playoff-chances-stand-entering-nfl-week-13/")
    assert not betting_promo("Where Cowboys playoff chances stand entering NFL Week 13", "",
                             "https://www.cbssports.com/nfl/news/where-cowboys-playoff-chances-stand-entering-nfl-week-13/")
    assert not betting_promo("Texas Tech's Behren Morton makes his case", "",
                             "https://www.espn.com/college-football/story/_/id/1/predictions-are-for-the-birds")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    # the draft as render 548 had it: the feed gave one sentence, the headline and the desk say what it is
    kalshi = Story(id="cbs", source="CBS Sports", source_kind="rss",
                   title="Where Cowboys playoff chances stand entering NFL Week 13, according to Kalshi",
                   summary="Kalshi's trading prices list the Dallas Cowboys as a long shot to reach the playoffs.",
                   url="https://www.cbssports.com/prediction/news/where-cowboys-playoff-chances-stand-entering-nfl-week-13-according-to-kalshi/",
                   published=now - timedelta(minutes=30), category_hint="sports", extra={"scope": "local"})
    kept, dropped = filter_stories([kalshi], settings, state, now)
    assert not kept and dropped[0][1] == "sports betting picks or promo, not news", dropped
    # a pitch only the article's own lead (read after the filter) shows is an ad too
    teaser = Story(id="cbs2", source="CBS Sports", source_kind="rss",
                   title="Where Cowboys playoff chances stand entering NFL Week 13",
                   summary="The Dallas Cowboys are clinging to playoff hopes by a thread.",
                   url="https://www.cbssports.com/nfl/news/where-cowboys-playoff-chances-stand-entering-nfl-week-13/",
                   published=now - timedelta(minutes=30), category_hint="sports", extra={"scope": "local"})
    assert filter_stories([teaser], settings, state, now)[0], "the teaser alone passes the filter"

    def lead(s, min_len=160):
        s.summary = ("The Dallas Cowboys are clinging to playoff hopes by a thread. Kalshi customers can trade on the game with "
                     "the best Kalshi promo code CBSSPORTS55, and receive a $55 bonus after $25 in trades.")
        return s
    monkeypatch.setattr(article, "enrich_summary", lead)

    def no_net(*a, **k):                # a draft that got past the check would search for photos: fail fast instead
        raise OSError("network blocked in this test")
    import socket
    monkeypatch.setattr(socket.socket, "connect", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)
    settings.offline = False
    report = run(settings, now=now, stories=[teaser], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "cbs2" and r == "sports betting picks or promo, not news" for s, r in report.skipped), report.skipped


def test_render_549_rules(settings, now, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import _final_scores, filter_stories, game_day, result_sentence, same_game, same_game_told
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    # a preview that "seeks" a win is the game still to come, "win over" or not: the night's result is its own post
    preview = "No. 3 Texas seeks first SEC title, elusive win over No. 1 Georgia"
    assert not same_game("No. 3 Texas tops No. 1 Georgia 27-24 for first SEC title", preview)
    assert not same_game("Georgia beats Texas 31-20 in SEC championship game", preview)
    assert same_game("No. 5 Texas avoids letdown, routs Arkansas 45-3 on Senior Day", "Arch Manning steps up as Longhorns blow out Arkansas")
    assert same_game("Real Madrid stumble in La Liga title chase with 2-1 loss to Alaves", "Alaves stun Real Madrid 2-1")   # a title chase is no preview
    # a record with a ranking after it is a record, not a score
    lead = ("No. 8 Texas Tech will have to forget about the collapse that cost the Red Raiders a second consecutive Big 12 "
            "championship. There’s probably at least one more meaningful game to play for a program determined to show it "
            "belongs on the College Football Playoff stage. The Red Raiders (11-2, No. 9 CFP) couldn't hold a 19-point lead "
            "over the final 17 minutes, falling to No. 2 Utah 34-33 when Devon Dampier threw a 5-yard touchdown pass to "
            "Wayshawn Parker with 3 seconds remaining in the Big 12 title game Friday night. “A lot of guys upset.")
    assert result_sentence(lead).startswith("The Red Raiders (11-2, No. 9 CFP) couldn't hold") and result_sentence(lead).endswith("Friday night.")
    assert _final_scores(result_sentence(lead)) == {(34, 33)}
    # a headline that names one team, a lead that gives the other and the score: the game already posted
    recap = "No. 8 Texas Tech's collapse prevents a 2nd straight Big 12 title, but playoff spot likely awaits"
    mcguire = "McGuire touts Texas Tech for top-8 CFP seed after taking Utah 'down to the wire'"
    assert not same_game(recap, mcguire) and same_game_told(recap, lead, mcguire)
    assert not same_game_told(recap, lead, "12-0 Utah, defending champ Texas Tech, go into Big 12 title")      # the preview
    assert not same_game_told(recap, lead, "Sources: Texas getting star pass rusher Simmons back for SEC title game")
    # news the lead ties to a score is its own story, and so is a preview that recalls the last meeting
    assert not same_game_told("TCU fires Sonny Dykes four years after making CFP championship game",
                              "TCU fired coach Sonny Dykes on Sunday, a day after a 31-14 loss to Utah in its home finale.",
                              "TCU Falls to Utah in Home Finale")
    assert not same_game_told("Cowboys' Jones backing Schottenheimer despite 'damning setbacks'",
                              "Jerry Jones said Friday he backs his coach after the Cowboys blew a 21-point lead in a 39-38 loss to the Eagles.",
                              "Cowboys blow 21-point lead in 39-38 Thanksgiving loss to Eagles")
    assert not same_game_told("Dallas Mavericks visit Phoenix Suns Friday in NBA Cup group stage",
                              "The Mavericks beat the Suns 120-110 in Dallas last month.",
                              "Cooper Flagg leads Mavericks' rally to beat Suns, finish 4-0 in NBA Cup group play")
    # the weekday in the score sentence dates the game: a post from before that day told another game of the series
    sat = datetime(2026, 12, 5, 22, 0)
    assert game_day(lead, sat) == datetime(2026, 12, 4).date()
    assert game_day("The Rangers beat the Houston Astros 4-2 on Saturday night to even the series.", sat) == sat.date()
    assert game_day("The Rangers beat the Astros 4-2.", sat) is None
    # end to end: the preview posted in the morning does not hold back the night's result
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    pre = Story(id="kxan", source="KXAN Austin", source_kind="rss", title=preview, summary="", url="https://x/kxan",
                published=now - timedelta(hours=11), category_hint="sports", extra={"scope": "texas"})
    state.record(PostDraft(story=pre, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), now - timedelta(hours=10), day)
    result = Story(id="wfaa", source="WFAA Sports", source_kind="rss", title="No. 3 Texas tops No. 1 Georgia 27-24 for first SEC title",
                   summary="Arch Manning threw two touchdown passes as No. 3 Texas beat No. 1 Georgia 27-24 in Atlanta.",
                   url="https://www.wfaa.com/article/sports/texas-georgia", published=now - timedelta(minutes=20),
                   category_hint="sports", extra={"scope": "texas"})
    kept, dropped = filter_stories([result], settings, state, now)
    assert [s.id for s in kept] == ["wfaa"], dropped
    # end to end: AP's recap, drafted 50 minutes after ESPN's story of the same game went out, is skipped as that game
    when = datetime(2026, 12, 5, 16, 12, tzinfo=timezone.utc)
    state2 = State(settings.state_path)
    espn = Story(id="espn", source="ESPN College Football", source_kind="rss", title=mcguire, summary="", url="https://x/espn",
                 published=when - timedelta(hours=1), category_hint="sports", extra={"scope": "texas"})
    state2.record(PostDraft(story=espn, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""), writer="template"),
                  PublishResult(ok=True, publisher="dryrun", post_id="2"), when - timedelta(minutes=1), when.astimezone(settings.tz).date().isoformat())
    state2.save()
    ap = Story(id="ap", source="WFAA Sports", source_kind="rss", title=recap, summary=lead,
               url="https://www.wfaa.com/article/syndication/associatedpress/no-8-texas-techs-collapse/616-20ff4e77",
               published=when - timedelta(minutes=18), category_hint="sports", extra={"scope": "dfw"})

    def no_net(*a, **k):                # a draft that got past the check would search for photos: fail fast instead
        raise OSError("network blocked in this test")
    import socket
    monkeypatch.setattr(socket.socket, "connect", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)
    report = run(settings, now=when, stories=[ap], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "ap" and r.startswith("same news already posted: McGuire touts Texas Tech") for s, r in report.skipped), report.skipped


def test_render_550_rules(settings, now, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import _final_scores, result_sentence, same_game, same_game_told
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    # a record with the conference record and its name is a record: AP's preview of the SEC title game has no score
    records = "No. 1 Georgia (11-1, 8-1 Southeastern Conference, No. 1 CFP) and No. 5 Texas (10-2, 7-2 SEC, No. 3 CFP)"
    assert _final_scores(records) == set()
    assert _final_scores("Texas (10-2, 7-2 in the SEC) beat Georgia 27-24") == {(27, 24)}
    assert _final_scores("Utah (12-1, 9-0 Big 12) won 34-33") == {(34, 33)}
    assert _final_scores("Horned Frogs beat Baylor (34-33, OT) in a thriller") == {(34, 33)}      # a score in brackets stays one
    title = "Georgia and Texas bring the curtain down on 35 years of SEC championship games"
    lead = ("ATLANTA(AP) — Before they scoop up the last piece of confetti in Atlanta on Saturday night, the winner of the SEC "
            "championship will already be moving on to bigger and better things. It's the reason that this game — a time-honored "
            "tradition that has headlined the first weekend in December for the past 35 years in college football — will be the "
            "last of its kind. The shifting stakes, the risk of injury, the idea of being penalized by a fickle College Football "
            "Playoff committee for playing an extra game — all play into the reason the winner between " + records +
            " will be the last to be showered with confetti and crowned SEC champion.")
    assert result_sentence(lead) == ""
    # "Texas" of Texas Tech and "CFP" are not two teams: the SEC game is not the Big 12 game ESPN's McGuire story told
    mcguire = "McGuire touts Texas Tech for top-8 CFP seed after taking Utah 'down to the wire'"
    assert not same_game_told(title, lead, mcguire)
    result = "No. 5 Texas beats No. 1 Georgia 27-24 for first SEC title"
    told = ("Arch Manning threw two touchdown passes and No. 5 Texas (11-2, 8-2 SEC, No. 3 CFP) beat No. 1 Georgia 27-24 in the "
            "last SEC championship game Saturday night.")
    assert not same_game_told(result, told, mcguire)
    assert not same_game("Texas rolls past Arkansas 45-3, climbs in CFP", "Texas Tech tops Baylor in CFP push")
    # the 549 case still holds: one team in the headline, the other and the score in the lead
    ap_lead = ("The Red Raiders (11-2, No. 9 CFP) couldn't hold a 19-point lead over the final 17 minutes, falling to No. 2 Utah "
               "34-33 when Devon Dampier threw a 5-yard touchdown pass to Wayshawn Parker with 3 seconds remaining in the Big 12 "
               "title game Friday night.")
    assert same_game_told("No. 8 Texas Tech's collapse prevents a 2nd straight Big 12 title, but playoff spot likely awaits",
                          ap_lead, mcguire)
    # end to end: the SEC preview, drafted half an hour after the McGuire story went out, is not skipped as that game
    when = datetime(2026, 12, 5, 16, 42, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    espn = Story(id="espn", source="ESPN College Football", source_kind="rss", title=mcguire, summary="", url="https://x/espn",
                 published=when - timedelta(hours=1), category_hint="sports", extra={"scope": "texas"})
    state.record(PostDraft(story=espn, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="2"), when - timedelta(minutes=31), when.astimezone(settings.tz).date().isoformat())
    state.save()
    sec = Story(id="sec", source="WFAA Sports", source_kind="rss", title=title, summary=lead,
                url="https://www.wfaa.com/article/syndication/associatedpress/georgia-and-texas-bring-the-curtain-down/616-327ed840",
                published=when - timedelta(minutes=49), category_hint="sports", extra={"scope": "dfw"})

    def no_net(*a, **k):                # the story goes on to the photo search: fail fast instead
        raise OSError("network blocked in this test")
    import socket
    monkeypatch.setattr(socket.socket, "connect", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)
    report = run(settings, now=when, stories=[sec], publisher_name="dryrun")
    assert not any(s.id == "sec" for s, _ in report.dropped), report.dropped
    assert not any(s.id == "sec" and r.startswith("same news already posted") for s, r in report.skipped), report.skipped


def test_render_551_rules(settings, now):
    from datetime import timedelta
    from ftworthtv.filters import filter_stories, infer_category, same_game, same_story
    from ftworthtv.models import PostCopy, PostDraft, PublishResult, Story
    from ftworthtv.state import State
    # a box-office report is about films: culture, whatever its films' plots say
    thr = Story(id="thr", source="The Hollywood Reporter", source_kind="rss",
                title="‘Violent Night 2’ Eyes Third Place at Box Office as ‘Spider-Man: Brand New Day’ Returns in Sleepy Weekend",
                summary="Universal released the action-comedy sequel, in which Santa takes on a gang of thieves, in 3,025 theaters "
                        "on Friday, with an opening of $3 million.", url="https://x/thr", published=now)
    assert infer_category(thr) == "culture"
    assert infer_category(Story(id="nbc", source="NBC 5 DFW", source_kind="rss", url="https://x/nbc", published=now,
                                title="‘The Hunger Games' dominates Thanksgiving box office while Disney's ‘Hexed' starts slow",
                                summary="")) == "culture"
    assert infer_category(Story(id="wfaa", source="WFAA", source_kind="rss", url="https://x/wfaa", published=now, summary="",
                                title="Man arrested after robbing movie theater box office in Arlington")) == "crime"
    # a result after its preview is news; a preview after its result is stale (one way: the newer headline first)
    preview = "No. 3 Texas seeks first SEC title, elusive win over No. 1 Georgia"
    result = "No. 3 Texas tops No. 1 Georgia 27-24 for first SEC title"
    assert not same_story(result, preview) and not same_game(result, preview)
    assert same_story(preview, result) and same_game(preview, result)
    # end to end: the morning after the result went out, the evening's preview is no post
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    day = now.astimezone(settings.tz).date().isoformat()
    res = Story(id="res", source="WFAA Sports", source_kind="rss", title=result, summary="", url="https://x/res",
                published=now - timedelta(hours=4), category_hint="sports", extra={"scope": "texas"})
    state.record(PostDraft(story=res, copy=PostCopy(category="sports", headline="h", caption="c", first_comment=""), writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="1"), now - timedelta(hours=3), day)
    late = Story(id="kxan", source="KXAN Austin", source_kind="rss", title=preview,
                 summary="Texas plays No. 1 Georgia in the SEC championship game in Atlanta.",
                 url="https://www.kxan.com/sports/texas-seeks-first-sec-title", published=now - timedelta(hours=10),
                 category_hint="sports", extra={"scope": "texas"})
    kept, dropped = filter_stories([late], settings, state, now)
    assert not kept and any(s.id == "kxan" and "Texas tops No. 1 Georgia" in r for s, r in dropped), dropped


def test_render_556_rules(settings, now):
    """Dec 5, render 556: Variety's "Taylor Swift, Lady Gaga, Phoebe Bridgers Boost Oscar's Original Song Category" (an
    awards-season forecast, "likely to make that list") went to a draft as a national moment: Billboard's "Gracie Abrams
    Credits Taylor Swift for 'Surprise Song' Idea" shared only "Song" with it, and that counted as two outlets carrying one
    moment."""
    from datetime import timedelta
    from ftworthtv.filters import awards_trade, filter_stories, shared_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State
    variety = "Taylor Swift, Lady Gaga, Phoebe Bridgers Boost Oscar’s Original Song Category"
    billboard = "Gracie Abrams Credits Taylor Swift for ‘Surprise Song’ Idea"
    # 1. every headline about a singer has a song in it: a song is no shared subject
    assert not shared_subject(variety, billboard, "taylor swift")
    assert not shared_subject("Lana Del Rey Drops First Holiday Song ‘Calico Christmas’",
                              "The 13 Best New Christmas Songs of 2026 (Staff Picks)", "christmas")
    # (two outlets on one album are still one moment)
    assert shared_subject("Taylor Swift Announces New Album ‘The Last Waltz’", "Taylor Swift’s New Album Arrives in April",
                          "taylor swift")
    # 2. who is in the running for an awards category is the trades' forecast; the nominations and the win are the moments
    assert awards_trade(variety)
    assert awards_trade("Golden Globes Category Chaos: When ‘The Drama’ Is a Comedy…")
    assert awards_trade("TV Academy Tweaks Emmy Rules For Variety Category (Again)")
    assert not awards_trade("Taylor Swift Wins Oscar for Best Original Song")
    assert not awards_trade("Oscar Nominations 2027: See the Full List")
    assert not awards_trade("Grammy Nominations: Taylor Swift Leads With Seven")
    # end to end: neither headline is a national moment on its own outlet's word
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    stories = [Story(id="var", source="Variety", source_kind="rss", title=variety,
                     summary=("Veteran observers of the film-music business say this year’s crop of original songs is "
                              "surprisingly thin. Oscar’s shortlist, to be announced Dec. 15, consists of 15 entries."),
                     url="https://variety.com/2026/artisans/news/taylor-swift-oscars-original-song-category-1236966263/",
                     published=now - timedelta(hours=1), extra={"national": True}),
               Story(id="bb", source="Billboard", source_kind="rss", title=billboard,
                     summary="Gracie Abrams says Taylor Swift gave her the idea for a surprise song in her set.",
                     url="https://www.billboard.com/music/pop/gracie-abrams-taylor-swift-surprise-song-idea-1236100000/",
                     published=now - timedelta(hours=1), extra={"national": True})]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    assert not kept, [(s.title, s.extra) for s in kept]
    assert {s.id for s, r in dropped if r == "national outlet, no watchlist or shared big-moment term"} == {"var", "bb"}, dropped
    # and when two outlets do carry the same forecast, it is still the trades' awards season, not the moment
    thr = Story(id="thr", source="The Hollywood Reporter", source_kind="rss",
                title="Taylor Swift Leads a Thin Oscar Original Song Category",
                summary="The Academy's music branch will name its 15-song shortlist on Dec. 15.",
                url="https://www.hollywoodreporter.com/movies/movie-news/oscar-original-song-taylor-swift-1236500000/",
                published=now - timedelta(hours=1), extra={"national": True})
    kept, dropped = filter_stories([stories[0], thr], settings, State(settings.state_path), now)
    assert not kept, [(s.title, s.extra) for s in kept]
    assert {s.id for s, r in dropped if r == "awards-season trade news about taylor swift, not the moment itself"} == {"var", "thr"}, dropped


def test_render_557_rules(settings, now):
    """Dec 5, render 557: the Fort Worth Report's "Flood mitigation and improvement slated for McCart-Berry corridor in Fort
    Worth" (published Dec. 5, a Documenters report on a Nov. 12 public meeting) was skipped as "the caption never names what
    the headline is about": its caption was the page's dek alone ("... the plan is currently valued at $80 million, according to
    the city."), the lede that names the project went as its repeat ("$80 million" twice), and the meeting's date, after the
    meeting, read as no meeting recap."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.writer import stale_meeting_recap, write_copy
    settings.writer = "template"
    title = "Flood mitigation and improvement slated for McCart-Berry corridor in Fort Worth"
    summary = ("As outlined by Fort Worth Transportation and Public Works Department the plan is currently valued at $80 million, "
               "according to the city. An $80 million flood mitigation and improvement project is currently being outlined for the "
               "McCart Avenue-Berry Street area. The plan was outlined by the Fort Worth Transportation and Public Works Department at "
               "a public meeting Nov. 12. Project manager Benjamin Thompson explained Phase I of the city’s plan to improve the "
               "flooding problems that historically plague the McCart-Berry corridor.")
    # 1. a dek that never names what the headline is about gives way to the lede that does, even when the lede repeats its figure
    sents = _sentences(summary, title=title)
    assert sents[0].startswith("An $80 million flood mitigation and improvement project"), sents
    assert not any("currently valued" in s for s in sents)
    # (a dek that names the subject keeps its place, and its figure said again is still the nut graf repeating itself)
    kept = _sentences("Fort Worth will spend $7 million on a new library in the Wedgwood neighborhood, the city said. "
                      "The $7 million library is scheduled to open in the fall of 2027, according to a city release.",
                      title="Fort Worth plans new Wedgwood library")
    assert len(kept) == 1 and kept[0].startswith("Fort Worth will spend $7 million on a new library"), kept
    # 2. a meeting whose date comes after it is a meeting too: more than a week before the story, a late recap
    pub = datetime(2026, 12, 5, 20, 0, tzinfo=timezone.utc)
    story = Story(id="fwr", source="Fort Worth Report", source_kind="rss", title=title, summary=summary, published=pub,
                  url="https://fortworthreport.org/2026/12/05/flood-mitigation-and-improvement-slated-for-mccart-berry-corridor-in-fort-worth/")
    assert stale_meeting_recap(story, pub)
    copy, _ = write_copy(story, settings, pub)
    assert copy.skip and copy.skip_reason == "a meeting recap more than a week old"
    soon = Story(id="soon", source="Fort Worth Report", source_kind="rss", title=title, url="https://x/soon", published=pub,
                 summary="The city will outline an $80 million flood mitigation project at a public meeting Dec. 15 at Southwest Library.")
    recent = Story(id="recent", source="Fort Worth Report", source_kind="rss", title=title, url="https://x/recent", published=pub,
                   summary="The city outlined an $80 million flood mitigation project at a public meeting Dec. 1 at Southwest Library.")
    assert not stale_meeting_recap(soon, pub) and not stale_meeting_recap(recent, pub)


def test_render_558_rules(settings, now):
    """Dec 5, render 558: the Fort Worth Report's "$1.2M in homebuyer assistance available to qualified citizens in Fort Worth"
    opened its caption on the dek "The funds were mentioned at the latest Community Development Council meeting. In the last
    four years, 144 clients have benefited.", and only the third sentence said which funds."""
    from datetime import datetime, timezone
    from ftworthtv.checks import caption_problems
    from ftworthtv.models import Story
    from ftworthtv.writer import write_copy
    settings.writer = "template"
    title = "$1.2M in homebuyer assistance available to qualified citizens in Fort Worth"
    summary = ("The funds were mentioned at the latest Community Development Council meeting. In the last four years, 144 clients "
               "have benefited. The city has $1.2 million in funding assistance available for first-time homebuyers that they’re "
               "looking to allocate in the next year. The money partially comes from the U.S. Department of Housing and Urban "
               "Development. The Homebuyer Assistance Program allows Fort Worthians to receive up to $25,000 in payment and "
               "interest-free assistance to cover down payment and closing costs.")
    # 1. "the funds" that the headline never names give way to the sentence that says which funds; the rest keep their order
    sents = _sentences(summary, title=title)
    assert sents[0].startswith("The city has $1.2 million in funding assistance"), sents
    assert sents[1].startswith("The funds were mentioned"), sents
    # 2. a dek that names its own subject keeps its place, and a sentence that leans on another never opens
    lomick = _sentences("Ericka Lomick suspended her campaign weeks before the election but stayed on the ballot and won. The "
                        "secretary of state said a past fraud conviction barred her from taking office.",
                        title="Democrat who won North Texas House seat declared ineligible by secretary of state")
    assert lomick[0].startswith("Ericka Lomick"), lomick
    leaning = _sentences("The funds were set aside at the latest council meeting after a long debate. It will pay for new "
                         "sidewalks along Hemphill Street near the elementary schools.", title="Hemphill Street gets new sidewalks")
    assert leaning[0].startswith("The funds were set aside"), leaning
    # end to end: the caption opens on the news and the source supports every sentence
    story = Story(id="hap", source="Fort Worth Report", source_kind="rss", title=title, summary=summary,
                  url="https://fortworthreport.org/2026/12/05/1-2m-in-homebuyer-assistance-available-to-qualified-citizens-in-fort-worth/",
                  published=datetime(2026, 12, 5, 20, 30, tzinfo=timezone.utc), always_relevant=True)
    copy, writer = write_copy(story, settings, datetime(2026, 12, 5, 20, 45, tzinfo=timezone.utc))
    assert not copy.skip and copy.caption.startswith("The city has $1.2 million in funding assistance"), copy.caption
    assert caption_problems(copy, story, writer=writer) == []


def test_render_560_rules(settings, monkeypatch, tmp_path):
    """Dec 5, render 560: the Fort Worth Report's "As Parker plans departure, candidates emerge" card blew the feed's 300-pixel
    WordPress copy ("mayors_BW-300x196.jpg") up to 875 pixels while the original upload is 2300x1500; and "WWII veterans travel to
    Hawaii to commemorate 85th anniversary of Pearl Harbor attack" searched "Pearl Harbor" and drew "Pearl Harbor Naval Shipyard
    Supports AUKUS Submarine Maintenance" (two shipyard workers coiling a hose on a pier)."""
    import ftworthtv.images as images
    from ftworthtv.images import providers
    from ftworthtv.images.fetch import wp_original
    from ftworthtv.images.subject import history_only, plan_subject

    # the original upload, never WordPress's size copy
    base = "https://fortworthreport.org/wp-content/uploads/2026/12/"
    assert wp_original(base + "mayors_BW-300x196.jpg") == base + "mayors_BW.jpg"
    assert wp_original(base + "Untitddddled-1-300x225.jpg") == base + "Untitddddled-1.jpg"
    assert wp_original(base + "0801-BenbrookLake-02-1024x683.jpg?w=640") == base + "0801-BenbrookLake-02.jpg"
    assert wp_original(base + "logo-150x150.png") == base + "logo.png"
    for url in (base + "mayors_BW.jpg", base + "1203-MC-MayorParker-03.jpg", "https://example.com/img/photo-300x196.jpg",
                "https://i0.wp.com/fortworthreport.org/wp-content/uploads/2026/12/camp-bowie-boulevard.png?fit=1140%2C955&ssl=1", ""):
        assert wp_original(url) is None, url
    tried: list[str] = []

    def fake_download(url, dest, headers=None):
        tried.append(url)
        if fail_original and url == base + "mayors_BW.jpg":
            raise OSError("404")
        return dest.with_suffix(".jpg")
    monkeypatch.setattr(images, "download_image", fake_download)
    fail_original = False
    assert images._download(base + "mayors_BW-300x196.jpg", tmp_path / "source") == tmp_path / "source.jpg"
    assert tried == [base + "mayors_BW.jpg"]                                   # the original, first and only
    tried.clear()
    fail_original = True
    assert images._download(base + "mayors_BW-300x196.jpg", tmp_path / "source") == tmp_path / "source.jpg"
    assert tried == [base + "mayors_BW.jpg", base + "mayors_BW-300x196.jpg"]   # the copy when the original will not come
    tried.clear()
    images._download("https://www.fortworthtexas.gov/files/assets/public/v/1/news/photo.jpg", tmp_path / "x")
    assert tried == ["https://www.fortworthtexas.gov/files/assets/public/v/1/news/photo.jpg"]

    # "the 85th anniversary of" names history the way "85 years after" does
    title = "WWII veterans travel to Hawaii to commemorate 85th anniversary of Pearl Harbor attack"
    body = ("American Airlines hosted 85 veterans and Rosie the Riveters on a flight from DFW Airport to Honolulu on Dec. 3. Dec. 7 "
            "marks the 85th anniversary of the 1941 Japanese surprise attack on Pearl Harbor.")
    assert history_only("Pearl Harbor", title)
    assert "Pearl Harbor" not in plan_subject(title, body, "culture").search_names
    assert history_only("Pearl Harbor", "American Airlines to bring more than 85 World War II veterans to Hawaii for 85th "
                                        "anniversary of the attack on Pearl Harbor")
    assert not history_only("Pearl Harbor", "The 85th anniversary of Pearl Harbor attack draws survivors to Hawaii")  # it is the story
    assert not history_only("Pearl Harbor", "Survivors gather at Pearl Harbor for 85th anniversary of the attack")    # the story is there
    assert not history_only("Fort Worth Zoo", "Fort Worth Zoo marks 100th anniversary of its opening")
    assert history_only("Pearl Harbor", "North Texas sailor returns home nearly 85 years after attack on Pearl Harbor")   # render 536

    # a file that names the subject only as the start of an institution's name is the institution's picture
    assert providers.institution_named_after(" pearl harbor naval shipyard supports aukus submarine maintenance 10058888 jpg ",
                                             "pearl harbor")
    assert providers.institution_named_after(" pearl harbor survivors association patch jpg ", "pearl harbor")
    assert providers.institution_named_after(" fort worth police department headquarters jpg ", "fort worth")
    assert not providers.institution_named_after(" uss arizona memorial at pearl harbor jpg ", "pearl harbor")
    assert not providers.institution_named_after(" pearl harbor naval shipyard and battleship row at pearl harbor ", "pearl harbor")
    assert not providers.institution_named_after(" pearl harbor naval shipyard drydock jpg ", "pearl harbor",
                                                 "Pearl Harbor Naval Shipyard workers finish the drydock")   # the story's own shipyard

    def cand(i, name):
        return providers.PhotoCandidate(id=f"commons-{i}", url=f"https://x/{i}.jpg", credit="c", license="wikimedia-cc",
                                        provider="wikimedia", title=name,
                                        source_url=f"https://commons.wikimedia.org/wiki/File:{name.replace(' ', '_')}.jpg")
    shipyard = cand(3, "Pearl Harbor Naval Shipyard Supports AUKUS Submarine Maintenance (10058888)")
    row = cand(2, "Aerial view of Pearl Harbor")
    query = [("Pearl Harbor", (), ("pearl harbor",))]
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[shipyard, row]]))
    assert providers.find_photo(query, settings, fallback=False, story_text=f"{title} {body}") is row
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[shipyard]]))
    assert providers.find_photo(query, settings, fallback=False, story_text=f"{title} {body}") is None
    assert providers.find_photo(query, settings, fallback=False,
                                story_text="Pearl Harbor Naval Shipyard sends a crew to Australia for AUKUS submarine work") is shipyard
    precinct = cand(4, "Dallas Police Department Northeast Patrol Division")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[precinct]]))
    assert providers.find_photo([("Dallas", (), ("dallas",))], settings, fallback=False) is precinct   # one-word names: unchanged


def test_render_562_rules():
    """Dec 5, render 562: FOX 4's "LIVE Dallas weather: Tornado watch issued for parts of North Texas as severe storms develop"
    went on the card whole: the live blog's marker in front and a lowercase "weather" let the section label through."""
    from ftworthtv.writer import strip_section_label
    assert strip_section_label("LIVE Dallas weather: Tornado watch issued for parts of North Texas as severe storms develop") == \
        "Tornado watch issued for parts of North Texas as severe storms develop"
    assert strip_section_label("Dallas weather: Tornado watch issued for parts of North Texas as severe storms develop") == \
        "Tornado watch issued for parts of North Texas as severe storms develop"
    assert strip_section_label("LIVE UPDATES: Tornado warning issued for northern Tarrant County") == \
        "Tornado warning issued for northern Tarrant County"
    assert strip_section_label("LIVE: Fort Worth Christmas parade rolls through downtown") == \
        "Fort Worth Christmas parade rolls through downtown"
    assert strip_section_label("DFW traffic: I-35W closed in both directions near Alliance") == "I-35W closed in both directions near Alliance"
    for kept in ("Live music returns to Sundance Square this weekend", "Fort Worth forecast: cold, high near 45",
                 "LIVE: Cowboys win",                                                          # too short to stand alone
                 "Weather service confirms EF-1 tornado touched down in Haltom City"):
        assert strip_section_label(kept) == kept, kept
    assert strip_section_label("Dallas Weather: First freeze warning of the season takes effect tonight across parts of North Texas") == \
        "First freeze warning of the season takes effect tonight across parts of North Texas"          # Nov 24, render 187


def test_render_565_rules():
    """Dec 5, render 565: WFAA's "Army veteran receives keys to new mortgage-free home in Weatherford" took the story's "Army
    Capt. Mark Little" for a first name and a surname, searched "Army Capt" and drew Capt. Sanchez briefing a fitness
    challenge in Germany. A service branch is no one's first name, a rank cut short is no surname, "Army veteran" is the
    veteran, and a key handover before 100 people is a ceremony: a picture of it, or none."""
    from ftworthtv.images.subject import describes_person, full_name, happened, plan_subject
    title = "Army veteran receives keys to new mortgage-free home in Weatherford"
    body = ("WEATHERFORD, Texas — An Army veteran who was severely injured while serving in Iraq received the keys to a new, "
            "specially adapted, mortgage-free home Saturday in Weatherford, just weeks before Christmas. About 100 people "
            "gathered for a ceremony to present Army Capt. Mark Little with the keys to his new home, according to the "
            "nonprofit organization Homes For Our Troops.")
    assert full_name("Army", body) == "Army"
    assert full_name("Navy", "Navy Lt. Jane Doe spoke at the dedication.") == "Navy"
    assert full_name("Little", "They gathered to present Sgt Little and his wife with the keys. Capt. Mark Little thanked them.") == \
        "Mark Little"                                                   # a rank before the surname is no first name
    assert full_name("Sandra", "the novel by author Sandra Brown sold out") == "Sandra Brown"       # Nov 25: unchanged
    assert full_name("Paxton", "Attorney General Ken Paxton said Tuesday") == "Ken Paxton"
    assert describes_person("Army", title)
    assert not describes_person("Army", "Army beats Navy in the 127th meeting")
    plan = plan_subject(title, body, "community")
    assert plan.primary is None and plan.mode == "beat" and "Army Capt" not in plan.entities
    assert happened(title)
    assert happened("Fort Worth family gets the keys to their new Habitat for Humanity home")
    assert not happened("Keys to a calmer holiday season, according to Fort Worth counselors")


def test_render_566_rules():
    """Dec 5, render 566: the Fort Worth Report's "Buffett leaves long, billion-dollar legacy of investment in Fort Worth" drew
    "Story of a Successful Investor Lessons from Warren Buffett.jpg", a brokerage's social-media graphic marked CC0 by the
    brokerage's own account; and the subject check held the post although the headline's "Buffett" is the story's Warren Buffett."""
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    from ftworthtv.images.subject import subject_fits

    def commons(name, alt=""):
        return PhotoCandidate(id="commons-1", url="https://upload.wikimedia.org/x.jpg", credit="Photo: A via Wikimedia Commons (CC0)",
                              license="wikimedia-cc", provider="wikimedia", alt=alt,
                              source_url="https://commons.wikimedia.org/wiki/File:" + name.replace(" ", "_"), title=name.rsplit(".", 1)[0])
    for graphic in ("Story of a Successful Investor Lessons from Warren Buffett.jpg", "5 Tips for Holiday Travel at DFW Airport.jpg",
                    "Top 10 Quotes by Warren Buffett.jpg", "Investment lessons from Charlie Munger.jpg",
                    "Warren Buffett Success Story.jpg", "Inspirational quotes for traders.jpg"):
        assert not_a_photo(commons(graphic)), graphic
    for photo in ("Warren Buffett at the 2015 SelectUSA Investment Summit.jpg", "Warren Buffett KU Visit.jpg",
                  "How to Train Your Dragon premiere in London.jpg", "Motivational speaker Les Brown at TEDxFortWorth.jpg",
                  "Acme Brick plant in Denton, Texas.jpg", "BNSF Railway headquarters in Fort Worth.jpg",
                  "Ten Mile Creek in Dallas County.jpg"):
        assert not not_a_photo(commons(photo)), photo
    title = "Buffett leaves long, billion-dollar legacy of investment in Fort Worth"
    body = ("Warren Buffett, the Oracle of Omaha, died last week after a career that began with Berkshire Hathaway, a small "
            "textile company. Along the way, Buffett became a major contributor to the North Texas economy, in particular Fort Worth.")
    assert subject_fits(title, body, "business", "entity:warren buffett")[0]
    assert not subject_fits(title, "Berkshire Hathaway's companies employ thousands in Fort Worth.", "business",
                            "entity:warren buffett")[0]                         # the story never gives the full name
    assert not subject_fits("Berkshire Hathaway names new chief executive", body, "business", "entity:warren buffett")[0]
    assert not subject_fits("Army veteran receives keys to new mortgage-free home in Weatherford",
                            "present Army Capt. Mark Little with the keys", "community", "entity:army capt")[0]   # render 565


def test_render_571_rules(monkeypatch):
    """Dec 5, render 571: the Fort Worth Report's "Buffett leaves long, billion-dollar legacy of investment in Fort Worth" drew
    "Billionaires Warren Buffett and Sandro Salsano lunch in Omaha", a blurred snapshot marked CC0 by an account named after
    Berkshire Hathaway: the file names a man beside Buffett whom the story never mentions, so it is that man's picture."""
    from types import SimpleNamespace
    from ftworthtv.images import providers
    from ftworthtv.images.providers import PhotoCandidate, companion_photo

    body = ("Buffett leaves long, billion-dollar legacy of investment in Fort Worth. Warren Buffett, the Oracle of Omaha, died "
            "last week after a career that began with Berkshire Hathaway. The list includes BNSF Railway, TTI, Mouser, Justin "
            "Brands and Acme Brick. It all began with one phone call, as the late John Roach recounted.")
    for title in ("Billionaires Warren Buffett and Sandro Salsano lunch in Omaha", "Warren Buffett with Sandro Salsano",
                  "Warren Buffett at lunch with Sandro Salsano", "Warren Buffett & Sandro Salsano, 2019",
                  "Sandro Salsano meets Warren Buffett", "Warren Buffett and Charlie Munger at the 2015 Berkshire meeting"):
        assert companion_photo(title, "Warren Buffett", body), title
    for title in ("Warren Buffett KU Visit", "Warren Buffett at the 2015 SelectUSA Investment Summit",
                  "Warren Buffett and John Roach at Acme Brick", "Sundance Square and Bass Hall at night",
                  "Texas Rangers and Houston Astros at Globe Life Field", "Fort Worth skyline and Trinity River",
                  "Acme Brick and Justin Brands offices", "Eagle Mountain Lake and Lake Worth",
                  "Dallas Cowboys Players and Cheerleaders Visit Fort Sill", "Davao City & Avengers Artwork",
                  "Thomas Edison and Connie Mack at a Fort Myers ballpark"):   # no one the story names: other rules' business
        assert not companion_photo(title, "Warren Buffett", body), title
    assert not companion_photo("Billionaires Warren Buffett and Sandro Salsano lunch in Omaha", "Warren Buffett", "")
    assert not companion_photo("Mattie Parker and Eddie Garcia at the State of the City", "Mattie Parker",
                               "Mayor Mattie Parker and Police Chief Eddie Garcia spoke at the State of the City.")
    assert companion_photo("Mattie Parker and Eric Johnson at the Dallas-Fort Worth summit", "Mattie Parker",
                           "Mayor Mattie Parker gave her State of the City address.")

    def commons(name, pid):
        return PhotoCandidate(id=pid, url="https://upload.wikimedia.org/x.jpg", credit="Photo: A via Wikimedia Commons (CC0)",
                              license="wikimedia-cc", provider="wikimedia",
                              source_url="https://commons.wikimedia.org/wiki/File:" + name.replace(" ", "_"), title=name.rsplit(".", 1)[0])
    lunch = commons("Billionaires Warren Buffett and Sandro Salsano lunch in Omaha.jpg", "commons-148056266")
    visit = commons("Warren Buffett KU Visit.jpg", "commons-2")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[lunch, visit]]))
    settings = SimpleNamespace(brand={"city": "Fort Worth"})
    got = providers.find_photo([("Warren Buffett", (), ("warren buffett",))], settings, fallback=False, story_text=body,
                               headline="Buffett leaves long, billion-dollar legacy of investment in Fort Worth")
    assert got is visit


def test_render_576_rules():
    """Dec 6, render 576: CBS News Texas's "Former Dallas mayors Laura Miller, Tom Leppert weigh in on the Mavericks arena
    development deal" went through as a sports text card ("mayor" never matched "mayors"); and NBC 5's "2 teens arrested,
    victims injured after Arlington attempted robbery and shooting" carried the article's slip "... an attempted robbery turned
    shooting in Dallas ..." into the caption, under a headline and a story that put it on Arlington's S. Cooper Street."""
    from ftworthtv.filters import another_dfw_citys_government
    from ftworthtv.writer import _sentences, misplaced_incident

    for title in ("Former Dallas mayors Laura Miller, Tom Leppert weigh in on the Mavericks arena development deal",
                  "Former Dallas mayors praise proposed $3.2 billion Mavericks deal",
                  "McKinney council members facing May recall election say they will not resign",
                  "Dallas police chiefs past and present gather for memorial"):
        assert another_dfw_citys_government(title), title
    for title in ("Fort Worth mayors past and present gather for tree lighting", "Arlington council members approve new budget",
                  "Mavericks beat the Lakers behind Flagg's 31 points", "Rantanen has 2 goals and an assist in the Stars' win over the Canucks"):
        assert not another_dfw_citys_government(title), title

    title = "2 teens arrested, victims injured after Arlington attempted robbery and shooting"
    slip = ("Two 17-year-olds in Dallas are facing charges related to an attempted robbery turned shooting in Dallas that left at "
            "least one person injured.")
    assert misplaced_incident(slip, title)
    assert not misplaced_incident("Arlington police officers responded to a business parking lot in the 5400 block of S. Cooper "
                                  "Street at around 9:30 p.m. on Dec. 4 following reports of shots fired near that location.", title)
    assert not misplaced_incident("He was wanted for a shooting in Dallas last month.",
                                  "Arlington police arrest man after crash on I-20")            # another incident than the headline's
    assert not misplaced_incident("The shooting in Dallas left one man dead.", "Fort Worth man charged in Dallas shooting")
    assert not misplaced_incident("The crash in North Richland Hills closed Loop 820.", "North Richland Hills crash closes Loop 820")
    assert misplaced_incident("The crash in Plano closed the tollway for hours.", "Grapevine crash closes SH 114 for hours")
    assert not misplaced_incident(slip, "Police: 2 teens arrested after attempted robbery and shooting")   # no city in the headline

    summary = ("Police say a designer clothing sale went wrong, ending with pistol whipping, gunfire and injuries. Drones helped "
               "track down two suspects. " + slip + " Arlington police officers responded to a business parking lot in the 5400 "
               "block of S. Cooper Street at around 9:30 p.m. on Dec. 4 following reports of shots fired near that location.")
    sents = _sentences(summary, title=title)
    assert not any("in Dallas" in s for s in sents)
    assert any("S. Cooper Street" in s for s in sents)


def test_render_578_rules(settings, now):
    """Dec 6, render 578: WFAA's video "DFW Weather: Some showers still expected overnight - areas under tornado watch",
    posted at 11:37 pm and saying only "under tornado watch till 5am", was queued as a link for 8:13 the next morning; and
    NBC 5's "Texas Rangers announce 2027 promotional schedule, including 4 all-fan giveaways" was drafted five days after
    CultureMap's "Texas Rangers' 2027 bobbleheads include Willie Nelson and Post Malone" went out."""
    from zoneinfo import ZoneInfo

    from ftworthtv.filters import filter_stories, same_season_promotions
    from ftworthtv.state import State
    from ftworthtv.writer import passed_window

    tz = ZoneInfo("America/Chicago")
    cap = ("WATCH: DFW Weather: Some showers still expected overnight - areas under tornado watch\n\n"
           "Some areas of North Texas under tornado watch till 5am.\n\nVideo: WFAA on YouTube")
    late = datetime(2026, 12, 5, 23, 37, tzinfo=tz)
    assert passed_window(cap, datetime(2026, 12, 6, 8, 13, tzinfo=tz), late).startswith("till 5am")
    assert passed_window(cap, datetime(2026, 12, 6, 4, 30, tzinfo=tz), late) == ""          # the watch still runs
    assert passed_window(cap, datetime(2026, 12, 6, 8, 13, tzinfo=tz)) == ""                # no publication time: no guess
    morning = datetime(2026, 12, 6, 7, 0, tzinfo=tz)                                         # written after 5 am: tomorrow's
    assert passed_window(cap, datetime(2026, 12, 6, 8, 13, tzinfo=tz), morning) == ""
    assert passed_window("A Wind Advisory is in effect until 6 p.m.", datetime(2026, 12, 6, 18, 30, tzinfo=tz),
                         datetime(2026, 12, 6, 9, 0, tzinfo=tz)) == "until 6 p.m."
    assert passed_window("A Freeze Warning runs until 9 a.m. Tuesday.", datetime(2026, 12, 6, 10, 0, tzinfo=tz),
                         datetime(2026, 12, 6, 9, 0, tzinfo=tz)) == ""                       # another day named
    assert passed_window("The market is open till 5 p.m.", datetime(2026, 12, 6, 18, 0, tzinfo=tz),
                         datetime(2026, 12, 6, 9, 0, tzinfo=tz)) == ""                       # no watch or warning: hours, not a window

    bobbleheads = "Texas Rangers' 2027 bobbleheads include Willie Nelson and Post Malone"
    schedule = "Texas Rangers announce 2027 promotional schedule, including 4 all-fan giveaways"
    assert same_season_promotions(schedule, bobbleheads)
    for a, b in (("Dallas Stars announce 2027 promotional schedule", bobbleheads),             # another team
                 ("Texas Rangers' 2026 bobbleheads include Adolis García", schedule),           # another season
                 ("Thousands of cars line up at AT&T Stadium for Thanksgiving food giveaway", bobbleheads),
                 ("Texas Rangers sign Shota Imanaga to a 2027 deal", bobbleheads),             # news about the team, not its giveaways
                 ("Cowboys host 2026 holiday food giveaway", "Cowboys 2026 bobblehead night set for Thanksgiving")):
        assert not same_season_promotions(a, b), a

    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["bobble"] = {"at": (now - timedelta(days=5)).isoformat(), "category": "sports", "scope": "local",
                                      "kind": "rss", "source": "CultureMap Fort Worth", "title": bobbleheads,
                                      "url": "https://fortworth.culturemap.com/news/entertainment/texas-rangers-2027-promotions-bobbleheads/"}
    state.save()
    story = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=schedule, published=now - timedelta(hours=1),
                  summary="The Texas Rangers announced a schedule of promotional dates for the 2027 regular season at Globe Life "
                          "Field in Arlington, including four all-fan giveaways.", category_hint="sports",
                  url="https://www.nbcdfw.com/news/sports/red-fever/the-texas-rangers-announce-their-2027-home-promotional-"
                      "schedule-including-4-all-fan-giveaways/4112489/")
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1].startswith("a team's season promotions already posted: Texas Rangers' 2027 bobbleheads"), dropped


def test_render_579_rules():
    """Dec 6, render 579: CBS Texas's video "North Texas elected leaders moving on and looking ahead" (a politics show's
    interviews, no town in its title or description) was drafted as a link post; and WFAA's "Teens charged in Arlington parking
    lot robbery, police say" (lead: "... shots were reportedly fired at about 9:30 p.m. Friday") was drafted an hour after NBC
    5's "2 teens arrested, victims injured after Arlington attempted robbery and shooting" went out."""
    import inspect
    from zoneinfo import ZoneInfo

    from ftworthtv import pipeline
    from ftworthtv.filters import incident_date, same_dated_incident
    from ftworthtv.sources.youtube import names_our_place, wanted_title

    title = "North Texas elected leaders moving on and looking ahead"
    desc = "Hear from North Texas' elected leaders about what's next in the wake of the 2026 midterm elections."
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title({"title_must_name_place": True}, title, desc=desc)
    assert names_our_place("north texas lawmakers react to new transit plan", "Fort Worth and Arlington lawmakers back the plan.")
    assert names_our_place("fort worth leaders look ahead to 2027", "")
    assert names_our_place("dfw weather: some showers still expected overnight", "")      # the region's weather stays ours
    # the corpus check: "DFW officials" in a headline are the airport's, and the airport is ours
    for airport in ("DFW Airport officials share tips ahead of busiest travel day for Thanksgiving",
                    "DFW officials take extra steps to prepare for busy holiday travel following nationwide ground stop",
                    "Dallas-Fort Worth International Airport officials expect record crowds"):
        assert names_our_place(airport.lower(), ""), airport

    posted = "2 teens arrested, victims injured after Arlington attempted robbery and shooting"
    wfaa = "Teens charged in Arlington parking lot robbery, police say"
    lead = ("After responding to a reported shooting in Arlington, police arrested two 17-year-olds on aggravated robbery charges. "
            "An Arlington Police Department official confirmed that two suspects were taken into custody after leaving a scene "
            "where shots were reportedly fired at about 9:30 p.m. Friday.")
    assert same_dated_incident(wfaa, lead, posted)
    for other in ("Teens charged in Dallas parking lot robbery, police say",          # another city
                  "Arlington teens hurt in crash on Interstate 20",                    # another kind of incident
                  "Arlington man charged in parking lot robbery, police say"):        # other people
        assert not same_dated_incident(other, "", posted), other
    # the corpus check: a death in one headline and only injuries in the other are two incidents
    for killed in ("Vigil held for 15-year-old Arlington boy killed in shooting", "Teenage boy found shot, killed in East Arlington"):
        assert not same_dated_incident(killed, "", posted), killed
        assert not same_dated_incident(posted, "", killed), killed
    pub = datetime(2026, 12, 5, 14, 43, tzinfo=ZoneInfo("America/Chicago"))            # a Saturday afternoon
    assert incident_date(lead, pub).isoformat() == "2026-12-04"                        # Friday: before our Sunday post
    assert "same_dated_incident" in inspect.getsource(pipeline)


def test_render_580_rules(settings, now):
    """Dec 6, render 580: TCU's "Sykes Three Lifts TCU over Notre Dame, 76-73" opened its caption with the road game's dateline
    "SOUTH BEND, Ind. –"; CBS News Texas's everyday forecast "North Texas gets a cooler, windy Sunday" was drafted 25 minutes
    after the NWS forecast for Fort Worth; and FOX 4's YouTube "Severe storms cause damage in North Texas, but some events go
    on" put its story in Denton."""
    from datetime import timedelta
    from ftworthtv import pipeline
    from ftworthtv.models import Story
    from ftworthtv.sources.youtube import names_our_place
    from ftworthtv.state import State
    from ftworthtv.writer import _DATELINE_RE

    lead = ("SOUTH BEND, Ind. – A 3-pointer by Gavin Sykes with 14 seconds remaining was the difference in a 76-73 win by TCU at "
            "Notre Dame on Saturday at Purcell Pavilion.")
    assert _DATELINE_RE.sub("", lead).startswith("A 3-pointer by Gavin Sykes")
    for line, rest in (("LAS VEGAS, NV — The Rangers", "The Rangers"), ("COLUMBUS, Ohio -- TCU", "TCU"),
                       ("FRISCO, Texas -- The Cowboys", "The Cowboys"), ("SEATTLE (AP) — The Mariners", "The Mariners")):
        assert _DATELINE_RE.sub("", line) == rest, line
    assert _DATELINE_RE.sub("", "Fort Worth, Ind. is not a place") == "Fort Worth, Ind. is not a place"   # no dash: a sentence

    title = "Severe storms cause damage in North Texas, but some events go on"
    desc = ("North Texas faced the risk of severe storms Saturday, leading to some events being postponed. But a holiday tradition "
            "in Denton went on.")
    assert not names_our_place(title.lower(), desc)
    assert names_our_place(title.lower(), desc + " In Fort Worth, crews cleared trees.")       # our side named: ours
    assert names_our_place(title.lower(), "Storm damage across North Texas.")                  # the region as a whole stays ours

    state = State(settings.state_path)
    state.data = {"posted": {"forecast-x": {"at": (now - timedelta(minutes=25)).isoformat(), "category": "weather",
                                            "kind": "nws_forecast", "title": "Fort Worth forecast for Thursday, November 19",
                                            "source": "National Weather Service Fort Worth", "scope": "local"}}}
    state.save()
    cbs = Story(id="cbs", source="CBS News Texas", source_kind="rss", url="https://www.cbsnews.com/texas/news/dfw-forecast-1/",
                title="North Texas gets a cooler, windy Thursday", category="weather", published=now - timedelta(hours=1),
                summary="Thursday is off to a cooler, windier start as North Texas heads into the weekend. Expect a few low rain "
                        "chances around the mid-week mark, but overall we're expecting a dry weather pattern. Afternoon highs will "
                        "stay in the mid-60s with north winds gusting over 20mph.", extra={"scope": "dfw"})
    report = pipeline.run(settings, now=now, stories=[cbs], publisher_name="dryrun")
    held = {s.id: r for s, r in report.skipped}
    assert held.get("cbs", "").startswith("the NWS forecast for Fort Worth went out at"), held
    storm = Story(id="storm", source="CBS News Texas", source_kind="rss", url="https://www.cbsnews.com/texas/news/storms-1/",
                  title="Severe storms possible Thursday night in North Texas", category="weather", published=now - timedelta(hours=1),
                  summary="A line of severe thunderstorms could bring damaging winds and large hail to North Texas Thursday night.",
                  extra={"scope": "dfw"})
    assert not pipeline._nws_forecast_near(state, storm, now)                                  # a storm threat is news of its own
    assert pipeline._nws_forecast_near(state, cbs, now)
    evening = Story(id="cbs-pm", source="CBS News Texas", source_kind="rss", url="https://www.cbsnews.com/texas/news/dfw-forecast-2/",
                    title="North Texas gets a cold, clear night", category="weather", published=now + timedelta(hours=7),
                    summary="Skies clear tonight with lows in the 30s.", extra={"scope": "dfw"})
    assert not pipeline._nws_forecast_near(state, evening, now + timedelta(hours=7))           # an evening forecast is a new one
    assert pipeline._nws_forecast_near(state, cbs, now + timedelta(hours=7))                   # the morning's, read late, is not (render 799)
    nbc = Story(id="nbc", source="NBC 5 DFW", source_kind="video", url="https://www.youtube.com/watch?v=x", category="weather",
                title="NBC 5 Storm Team forecast: sunny and mild", summary="Sunny and mild with highs in the 60s.", published=now)
    assert pipeline._nws_forecast_near(state, nbc, now)                                        # a station's brand is not a storm


def test_render_581_rules(settings, monkeypatch):
    """Dec 6, render 581: a venue's locker room is not the venue; a crime story never searches the web for the agency that
    responds; a viewing guide behind a label ("SEC Championship: How to watch ...") is a viewing guide."""
    from ftworthtv.filters import game_notes
    from ftworthtv.images import providers
    from ftworthtv.images.subject import plan_subject, provider_queries, responder_agency
    # 1. the ballpark, not its visitors' locker room
    title = "Tarrant Area Food Bank to host holiday food distribution at Globe Life Field"
    plan = plan_subject(title, "A large-scale holiday mobile food distribution is planned Dec. 15 from 10 a.m. to 1 p.m.", "community")
    venue_q = [q for q, label in provider_queries(plan, title, "community") if label == "entity:globe life field"]
    assert venue_q and all("locker room" in q[1] and "clubhouse" in q[1] for q in venue_q)
    locker = providers.PhotoCandidate(id="commons-1", url="https://x/a.jpg", credit="Photo: Chew", license="wikimedia-cc",
                                      provider="wikimedia", title="Globe Life Field Visitor Locker Room (2023)",
                                      source_url="https://commons.wikimedia.org/wiki/File:Globe_Life_Field_Visitor_Locker_Room_(2023).jpg")
    outside = providers.PhotoCandidate(id="commons-2", url="https://x/b.jpg", credit="Photo: B", license="wikimedia-cc",
                                       provider="wikimedia", title="Globe Life Field from the east lot",
                                       source_url="https://commons.wikimedia.org/wiki/File:Globe_Life_Field_from_the_east_lot.jpg")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[locker, outside]]))
    assert providers.find_photo([venue_q[0]], settings, fallback=False).id == "commons-2"
    room = "Rangers show off renovated clubhouse at Globe Life Field"           # a story about the room may show the room
    room_q = [q for q, label in provider_queries(plan_subject(room, "", "sports"), room, "sports") if label == "entity:globe life field"]
    assert room_q and all("clubhouse" not in q[1] and "locker room" in q[1] for q in room_q)
    # 2. the agency that responds is a crime story's beat, never a web search
    crime = "Dallas police investigating stabbing death of 65-year-old woman"
    crime_plan = plan_subject(crime, "Dallas police say they are investigating the stabbing death of a 65-year-old woman.", "crime")
    assert "Dallas police" in crime_plan.search_names
    assert not [label for _, label in provider_queries(crime_plan, crime, "crime")]
    assert not [label for _, label in provider_queries(crime_plan, crime, "breaking")]
    assert [label for _, label in provider_queries(crime_plan, crime, "community")] == ["entity:dallas police"] * 2
    for agency in ("Tarrant County Sheriff's Office", "FWPD", "Fort Worth Fire Department", "Texas DPS", "ICE", "MedStar"):
        assert responder_agency(agency), agency
    for other in ("Tarrant Area Food Bank", "Ice Cube", "Globe Life Field", "Chicago Fire", "Marshall"):
        assert not responder_agency(other), other
    # 3. a viewing guide is a viewing guide, label or not
    assert game_notes("SEC Championship: How to watch Texas vs. Georgia, ticket info")
    assert game_notes("How to watch the NFL's Thanksgiving Day games")
    assert not game_notes("Texas falls to Georgia: how the Longhorns lost the SEC title")
    assert not game_notes("How to help families facing hunger this holiday season")


def test_render_585_rules(settings):
    """Dec 6, render 585: NBC 5's (AP) "Indiana, Georgia, Wake Forest, Utah get CFP auto bids. Texas awaits word on bye or home
    game" was drafted for 10:26 that Sunday, with the bracket it waits on due the same morning."""
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import filter_stories, waits_on_todays_selection
    from ftworthtv.models import Story
    from ftworthtv.state import State

    tz = ZoneInfo("America/Chicago")
    sunday = datetime(2026, 12, 6, 10, 12, tzinfo=tz)
    title = "Indiana, Georgia, Wake Forest, Utah get CFP auto bids. Texas awaits word on bye or home game"
    lead = ("The Bulldogs and Utes will go into Selection Sunday set to receive first-round byes, the Demon Deacons might have "
            "done enough to get one, too. Indiana, Georgia and Wake Forest won their conference championship games Saturday to earn "
            "College Football Playoff automatic bids, just as Utah did a day earlier. Indiana's 31-21 victory over UCLA in "
            "Indianapolis wrapped up the final Championship Saturday before the playoff expands from 12 to 24 teams next year.")
    assert waits_on_todays_selection(title, lead, sunday)
    assert not waits_on_todays_selection(title, lead, datetime(2026, 12, 5, 23, 50, tzinfo=tz))    # Saturday night: tomorrow's
    assert not waits_on_todays_selection("Texas gets a first-round bye as the No. 4 seed in the College Football Playoff",
                                         "The committee revealed the bracket on Selection Sunday.", sunday)   # the bracket itself
    assert not waits_on_todays_selection("Texas awaits word on Arch Manning's ankle", "He is day to day.", sunday)
    assert waits_on_todays_selection("TCU sweats out Selection Sunday", "", datetime(2027, 3, 14, 9, 0, tzinfo=tz))  # March's too

    story = Story(id="cfp", source="NBC 5 DFW", source_kind="rss", category="sports", title=title, summary=lead,
                  url="https://www.nbcdfw.com/news/sports/ncaaf/indiana-georgia-wake-forest-utah-cfp-college-football-playoff/4114792/",
                  published=sunday - timedelta(hours=10))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), sunday.astimezone(timezone.utc))
    assert not kept and dropped[0][1] == "a wait on today's Selection Sunday: the bracket itself is the story", dropped


def test_render_587_rules(settings):
    """Dec 6, render 587: MLB.com's "The best native Texans to play for the Rangers" was drafted as a sports text card for 12:06,
    captioned with the article's windup and naming no one on the list."""
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import all_time_list, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State

    title = "The best native Texans to play for the Rangers"
    assert all_time_list(title)
    for same in ("Best Rangers of all time, by jersey number", "The 5 best trades in Astros history",
                 "The top 5 moments in Globe Life Park history", "Best Astros player to wear each uni number",
                 "The 10 greatest Cowboys of all time", "Top 5 TCU players to ever suit up for the Horned Frogs",
                 "Mavericks all-time starting five", "The Stars' Mount Rushmore"):
        assert all_time_list(same), same
    for news in ("TCU's best start in program history comes with a win over Notre Dame",       # a record set today
                 "Rantanen has 2 goals and an assist in the Stars' win over the Canucks",
                 "Top players to watch in the Big 12 title game", "Best bets for Panthers-Buccaneers on 'Monday Night Football'",
                 "Greatest comeback in Stars history: Dallas rallies from four down", "Dirk Nowitzki passes Kareem on the all-time list",
                 "The best way I can describe it is being on a roller coaster"):
        assert not all_time_list(news), news

    when = datetime(2026, 12, 6, 11, 12, tzinfo=ZoneInfo("America/Chicago"))
    lead = ("The state of Texas is well known for its wealth of athletic talent across all sports, but particularly football. But "
            "the Lone Star State has no lack of baseball talent coming out of it over the last 50 years. Since the Senators relocated "
            "to Arlington in 1972 and changed their name to the Rangers, several highly regarded Texans have appeared for the club. "
            "The lone Hall of Famer on this list, Ryan does not lead the list in WAR, but earns the top spot by being well ... Nolan "
            "Ryan. With the Rangers, Ryan collected his sixth and seventh no-hitters, as well as his 5,000th strikeout and 300th win.")
    story = Story(id="texans", source="Texas Rangers (MLB.com)", source_kind="rss", category="sports", title=title, summary=lead,
                  url="https://www.mlb.com/rangers/news/rangers-best-players-from-texas", published=when - timedelta(minutes=15))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), when.astimezone(timezone.utc))
    assert not kept and dropped[0][1] == "a team's all-time list (the best to play for it), a history feature, not news", dropped


def test_render_588_rules(settings):
    """Dec 6, render 588: the Fort Worth Report's "How does this Eagle Mountain-Saginaw ISD volunteer do it all? Even her friends
    don't know" drew Even Sapir, a village outside Jerusalem, under "entity:even"; and WFAA's (AP) "McCown, UTSA beat North Texas
    38-37 to win American Conference championship, keep CFP hopes alive" was drafted for 12:31 that Sunday, after the bracket
    was out."""
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import filter_stories, waits_on_todays_selection
    from ftworthtv.images.subject import entities, plan_subject
    from ftworthtv.models import Story
    from ftworthtv.state import State

    # a question ends a sentence: the word after it is capitalised for the next one, never a name of its own
    title = "How does this Eagle Mountain-Saginaw ISD volunteer do it all? Even her friends don’t know"
    body = ("This Fort Worth-area PTO president has a long list of volunteer roles. She knows exactly why she keeps going. Paula "
            "Harwell stopped listing her volunteer work and laughed. She serves on the Eagle Mountain-Saginaw ISD Education "
            "Foundation board.")
    assert "Even" not in entities(title, body)
    assert plan_subject(title, body, "community").primary != "Even"
    assert entities("Holiday stress adding up? North Texas experts share tips", "") == ["North Texas"]
    assert "Rantanen" in entities("Stars win! Rantanen scores twice in Vancouver",            # a name the text writes as one stays
                                  "Mikko Rantanen had two goals and an assist as the Stars beat the Canucks 5-2.")

    # once the College Football Playoff's field is out, "keep CFP hopes alive" is answered
    tz = ZoneInfo("America/Chicago")
    utsa = "McCown, UTSA beat North Texas 38-37 to win American Conference championship, keep CFP hopes alive"
    lead = ("Owen McCown had three touchdown passes, added a 67-yard TD reception and hit Mekhi Anderson for a 2-point conversion in "
            "overtime and UTSA beat North Texas 38-37 on Saturday night to win the American Conference championship. UTSA (11-2) has "
            "won four consecutive games since a 60-29 loss to Florida Atlantic, beginning with a 35-16 home win over the Mean Green "
            "on Nov. 14, to keep its hope for a berth in the College Football Playoff alive.")
    render = datetime(2026, 12, 6, 11, 42, tzinfo=tz)
    assert waits_on_todays_selection(utsa, lead, render)
    assert not waits_on_todays_selection(utsa, lead, datetime(2026, 12, 6, 6, 30, tzinfo=tz))     # before the reveal: the result
    assert not waits_on_todays_selection(utsa, lead, datetime(2026, 12, 5, 23, 50, tzinfo=tz))    # Saturday night
    assert not waits_on_todays_selection("TCU keeps CFP hopes alive with win over Baylor", "",
                                         datetime(2026, 11, 29, 12, 0, tzinfo=tz))                # a November Sunday
    assert not waits_on_todays_selection("Texas keeps CFP hopes alive in rivalry win", "",
                                         datetime(2024, 12, 1, 12, 0, tzinfo=tz))                 # rivalry weekend's Sunday
    assert waits_on_todays_selection("Texas keeps CFP hopes alive with SEC title", "", datetime(2024, 12, 8, 12, 0, tzinfo=tz))
    assert not waits_on_todays_selection("Cowboys keep playoff hopes alive with win over the Giants", "",
                                         datetime(2026, 12, 6, 15, 30, tzinfo=tz))                # the NFL's playoff
    assert waits_on_todays_selection("No. 8 Texas Tech's collapse prevents a 2nd straight Big 12 title, but CFP spot likely awaits",
                                     "", render)

    story = Story(id="utsa", source="WFAA Sports", source_kind="rss", category="sports", title=utsa, summary=lead,
                  url="https://www.wfaa.com/article/syndication/associatedpress/mccown-utsa-beat-north-texas-38-37-to-win-american-"
                      "conference-championship-keep-cfp-hopes-alive/616-844fed57-f3f5-4d5b-8090-befbaf1399b2",
                  published=render - timedelta(hours=12))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), render.astimezone(timezone.utc))
    assert not kept and dropped[0][1] == "a wait on today's Selection Sunday: the bracket itself is the story", dropped


def test_render_589_rules(settings):
    """Dec 6, render 589: IGN's "Power Rangers: Battle for the Grid Suddenly Delisting Across All Platforms" (a fighting game
    leaving the stores) passed as DFW news on "Rangers" and went to a sports text card; and ESPN's "Sarkisian urges Texas to
    'flush' frustrating SEC title loss, look ahead to CFP" was drafted at 12:12 for 12:50 that Sunday, after the bracket was out."""
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import filter_stories, infer_category, waits_on_todays_selection, without_other_rangers
    from ftworthtv.models import Story
    from ftworthtv.state import State

    tz = ZoneInfo("America/Chicago")
    render = datetime(2026, 12, 6, 12, 12, tzinfo=tz)

    # the Rangers are the ballclub, never the TV franchise, a park's or the Army's rangers, or another league's Rangers
    title = "Power Rangers: Battle for the Grid Suddenly Delisting Across All Platforms"
    game = Story(id="pr", source="IGN", source_kind="rss", title=title,
                 summary=("Developer nWay has announced its 2019 fighting game, Power Rangers: Battle for the Grid, will be "
                          "delisted across all platforms, with online support set to end later this month."),
                 url="https://www.ign.com/articles/power-rangers-battle-for-the-grid-suddenly-delisting-across-all-platforms",
                 published=render - timedelta(hours=1), extra={"national": True})
    assert infer_category(game) != "sports"
    kept, dropped = filter_stories([game], settings, State(settings.state_path), render.astimezone(timezone.utc))
    assert not kept, kept
    assert without_other_rangers("Park rangers rescue hikers; Rangers sign closer").strip() == "rescue hikers; Rangers sign closer"
    assert "Rangers" in without_other_rangers("Texas Rangers trade for All-Star closer")
    assert "rangers" not in without_other_rangers("Mighty Morphin Power Rangers reboot, New York Rangers win, Rangers FC").lower()
    ballclub = Story(id="tr", source="ESPN MLB", source_kind="rss", title="Rangers land All-Star closer in trade with Padres",
                     summary="The Texas Rangers acquired the closer for two prospects, the team announced Sunday.",
                     url="https://www.espn.com/mlb/story/_/id/1/rangers-closer", published=render - timedelta(hours=1),
                     extra={"national": True})
    assert infer_category(ballclub) == "sports"
    kept, dropped = filter_stories([ballclub], settings, State(settings.state_path), render.astimezone(timezone.utc))
    assert [s.extra.get("scope") for s in kept] == ["dfw"], dropped

    # once the College Football Playoff's field is out, "look ahead to CFP" is answered; a headline with the draw is the bracket
    sark = "Sarkisian urges Texas to 'flush' frustrating SEC title loss, look ahead to CFP"
    lead = ("Texas coach Steve Sarkisian said the negative feelings from Saturday's loss to Georgia can't linger, emphasizing that "
            "the Longhorns must shift their focus to the College Football Playoff.")
    assert waits_on_todays_selection(sark, lead, render)
    assert not waits_on_todays_selection(sark, lead, datetime(2026, 12, 6, 9, 30, tzinfo=tz))      # before the reveal
    assert not waits_on_todays_selection(sark, lead, datetime(2026, 12, 13, 12, 12, tzinfo=tz))    # a week later
    assert waits_on_todays_selection("TCU turns its focus to the College Football Playoff", "", render)
    assert not waits_on_todays_selection("Texas looks ahead to CFP rematch with Ohio State", "", render)
    assert not waits_on_todays_selection("Longhorns eye CFP after landing No. 7 seed", "", render)
    story = Story(id="sark", source="ESPN College Football", source_kind="rss", category="sports", title=sark, summary=lead,
                  url="https://www.espn.com/college-football/story/_/id/50698546/steve-sarkisian-urges-texas-flush-sec-title-loss-georgia",
                  published=render - timedelta(minutes=30))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), render.astimezone(timezone.utc))
    assert not kept and dropped[0][1] == "a wait on today's Selection Sunday: the bracket itself is the story", dropped


def test_render_590_rules(settings):
    """Dec 6, render 590: CBS News Texas's "Fort Worth Mayor Mattie Parker not seeking reelection, looks forward to family life
    after third term ends" was drafted for 12:55 that Sunday, 76 hours after "Fort Worth Mayor Mattie Parker won't seek
    reelection in 2027" went out, past the 48- and 72-hour repeat windows; and its caption read "And she further explained to Fink
    that ..." with the sentence naming CBS News Texas political reporter Jack Fink cut."""
    from zoneinfo import ZoneInfo
    from ftworthtv.filters import filter_stories, same_reelection_headline
    from ftworthtv.models import Story
    from ftworthtv.state import State
    from ftworthtv.writer import introduce_listeners

    tz = ZoneInfo("America/Chicago")
    render = datetime(2026, 12, 6, 12, 42, tzinfo=tz)
    posted = "Fort Worth Mayor Mattie Parker won’t seek reelection in 2027"
    title = ("Fort Worth Mayor Mattie Parker not seeking reelection, looks forward to family life after third term ends: "
             "\"It's just time\"")
    lead = ("Fort Worth Mayor Mattie Parker is looking forward to being a regular citizen, a more present parent, and a full-time "
            "employee in healthcare as she prepares to step away from her role after serving three terms, she shared in an "
            "interview with CBS News Texas political reporter Jack Fink. After 14 years at City Hall, Parker announced Thursday that "
            "she was not seeking reelection to serve a fourth term as mayor. The number one reason: her family. And she further "
            "explained to Fink that her father was diagnosed with dementia over a year ago.")

    # a decision not to run again is told once a term: a headline that says it again is that news, for weeks
    assert same_reelection_headline(title, posted)
    assert same_reelection_headline("Fort Worth Mayor Parker not seeking fourth term, former Dallas mayors talk Mavs development deal",
                                    posted)
    assert not same_reelection_headline("As Parker plans departure, candidates emerge for Fort Worth mayoral election", posted)
    assert not same_reelection_headline("Mayor Mattie Parker reflects on Fort Worth milestones as she prepares to leave office", posted)
    assert not same_reelection_headline("Tarrant County Judge Tim O'Hare won't seek reelection", posted)   # another office, another name

    def run(at):
        state = State(settings.state_path)
        state.data["posted"]["fwr"] = {"at": at.isoformat(), "title": posted}
        story = Story(id="cbs", source="CBS News Texas", source_kind="rss", title=title, summary=lead,
                      url="https://www.cbsnews.com/texas/news/fort-worth-mayor-mattie-parker-future-plans-2026/",
                      published=render - timedelta(minutes=42))
        return filter_stories([story], settings, state, render.astimezone(timezone.utc))
    kept, dropped = run(datetime(2026, 12, 3, 8, 26, tzinfo=tz))
    assert not kept and dropped[0][1].startswith("an office-holder's decision not to run again, already posted"), dropped
    kept, dropped = run(datetime(2026, 11, 2, 8, 26, tzinfo=tz))                     # a month and more: news again
    assert not any(r.startswith("an office-holder's decision") for _, r in dropped), dropped

    # the person a speaker talked to takes the article's first reference, like a speaker does
    cap = ("After 14 years at City Hall, Parker announced Thursday that she was not seeking reelection to serve a fourth term as "
           "mayor. The number one reason: her family.\n\nAnd she further explained to Fink that her father was diagnosed with "
           "dementia over a year ago.")
    assert introduce_listeners(cap, lead).endswith(
        "And she further explained to CBS News Texas political reporter Jack Fink that her father was diagnosed with dementia over "
        "a year ago.")
    assert introduce_listeners("She told Fort Worth police the car was stolen.", lead) == "She told Fort Worth police the car was stolen."
    assert introduce_listeners("Jack Fink asked first. She told Fink no.", lead) == "Jack Fink asked first. She told Fink no."
    assert introduce_listeners("He told Parker's staff.", lead) == "He told Parker's staff."
    assert introduce_listeners("She told Smith the plan.", "She spoke with Mayor Jane Smith.") == "She told Mayor Jane Smith the plan."
    assert introduce_listeners("She told Smith the plan.", "Nobody else is named.") == "She told Smith the plan."


def test_render_595_rules(settings, tmp_path):
    """Dec 6, render 595: WFAA's "UNT will face Buffalo in the 2026 Frisco Football Classic" (a bowl game) drew UNT's Avenue C
    dorms in Denton: the library has no UNT football photo, and the campus stayed behind the team topic as a fallback. A sports
    story takes its school's team or stadium, or a sports card; the campus is never the picture of a game."""
    from ftworthtv.images import plan_image
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.subject import plan_subject, subject_fits
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "UNT will face Buffalo in the 2026 Frisco Football Classic"
    body = "North Texas will open its 2026 season against Buffalo in the Frisco Football Classic at Toyota Stadium."
    plan = plan_subject(title, body, "sports")
    assert plan.mode == "entity" and plan.entity_topics == ["unt-football"]
    assert subject_fits(title, body, "sports", "topic:unt")[0] is False
    assert subject_fits(title, body, "sports", "topic:unt-football")[0] is True
    for t, campus in (("TCU fires Sonny Dykes four years after making CFP championship game", "tcu"),
                      ("Sykes Three Lifts TCU over Notre Dame, 76-73", "tcu"),
                      ("UTA Mavericks beat Abilene Christian in overtime", "uta")):
        assert campus not in plan_subject(t, "", "sports").entity_topics, t
        assert campus not in topics_for(t.lower(), "sports", "dfw", title=t), t
    # the campus is still the picture of the school itself
    assert plan_subject("UNT announces tuition freeze for in-state students", "", "community").entity_topics == ["unt"]
    assert topics_for("tcu opens a new nursing building on campus", "community", "local", title="TCU opens a new nursing building")[0] == "tcu"
    # the post itself: there is no UNT football photo in the library, so the card goes out without the dorms
    now = datetime(2026, 12, 6, 21, 0, tzinfo=timezone.utc)
    story = Story(id="wfaa", source="WFAA Sports", source_kind="rss", title=title, summary=body,
                  url="https://www.wfaa.com/article/sports/unt-buffalo-frisco-football-classic/", published=now - timedelta(hours=1),
                  category_hint="sports", extra={"scope": "dfw"})
    story.category = "sports"
    copy, writer = write_copy(story, settings, now)
    asset = plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset is None or (asset.subject != "topic:unt" and "crumley" not in str(asset.photo_id or "").lower()), asset


def test_render_597_rules(settings, now):
    """Dec 6, render 597: the Fort Worth Report's "Made in Tarrant" Q&A carried its "Editor’s note: Made in Tarrant is an
    occasional Q&A series ..." into the caption (the boilerplate list had a straight apostrophe, the outlet typed a curly one),
    and the Report's "Five noteworthy events through a Tarrant County lens", its look back at 2026, was drafted with a firefighter
    before a 9/11 quilt and "The Fort Worth Report was there to cover them with stories and visuals"."""
    from ftworthtv.filters import filter_stories, year_lookback
    from ftworthtv.state import State
    from ftworthtv.writer import is_boilerplate, write_copy
    # the outlet's notes about itself go, whatever apostrophe it types
    assert is_boilerplate("Editor’s note: Made in Tarrant is an occasional Q&A series on small businesses started in Tarrant County.")
    assert is_boilerplate("Editor's note: this story has been updated.")
    assert not is_boilerplate("Coffee was a family affair for Christina Nguyen long before it became a business.")
    summary = ("Christina Nguyen’s Mai Cà Phê joins Fort Worth’s porch coffee scene with bold Vietnamese brews, cookie butter and "
               "rotating flavors. Editor’s note: Made in Tarrant is an occasional Q&A series on small businesses started in Tarrant "
               "County. Submit your business here . Coffee was a family affair for Christina Nguyen long before it became a business. "
               "At 9, she made coffee for her dad and sneaked sips by the teaspoon. Now, she runs Mai Cà Phê — cà phê means coffee in "
               "Vietnamese — named after her youngest daughter, Mai.")
    story = Story(id="fwr", source="Fort Worth Report", source_kind="rss",
                  title="Made in Tarrant: Vietnamese coffee brings neighbors to a north Fort Worth front porch", summary=summary,
                  url="https://fortworthreport.org/2026/12/06/made-in-tarrant-vietnamese-coffee-brings-neighbors-to-a-north-fort-worth-front-porch/",
                  published=now - timedelta(hours=1), extra={"scope": "local"})
    copy, _ = write_copy(story, settings, now)
    assert "editor" not in copy.caption.lower() and "occasional q&a series" not in copy.caption.lower(), copy.caption
    assert copy.caption.startswith("Christina Nguyen’s Mai Cà Phê joins Fort Worth’s porch coffee scene"), copy.caption

    # an outlet's look back at its year is not news
    lead = ("Residents in Tarrant County saw many notable events in their own communities throughout 2026. Tarrant County was the "
            "stage for many notable events this year on a national and global scale. The Fort Worth Report was there to cover them "
            "with stories and visuals.")
    assert year_lookback("Five noteworthy events through a Tarrant County lens", lead)
    assert year_lookback("2026 in photos: the year in Fort Worth") and year_lookback("The top stories of the year in Tarrant County")
    assert year_lookback("Looking back at 2026: Fort Worth's biggest stories")
    assert not year_lookback("Five noteworthy events through a Tarrant County lens", "The events happen Saturday at the Stockyards.")
    assert not year_lookback("5 notable events this weekend in Fort Worth", "The biggest parade this year rolls Saturday.")
    assert not year_lookback("Five things to know about Fort Worth's bond election", lead)
    assert not year_lookback("TCU caps its best season in years with a bowl bid", lead)
    fwr = Story(id="fwr2", source="Fort Worth Report", source_kind="rss", title="Five noteworthy events through a Tarrant County lens",
                summary=lead, url="https://fortworthreport.org/2026/12/06/five-noteworthy-events-through-a-tarrant-county-lens/",
                published=now - timedelta(hours=1), extra={"scope": "local"})
    kept, dropped = filter_stories([fwr], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "an outlet's look back at the year, not news", dropped


def test_render_598_rules(settings, now):
    """Dec 6, render 598: NBC 5's "Arlington police is investigating a homicide that left a man dead near Stovall Park ..." went
    into the caption as written: "police" takes a plural verb, as agency_phrase writes it."""
    from ftworthtv.writer import police_agreement, write_copy
    assert police_agreement("Arlington police is investigating a homicide.") == "Arlington police are investigating a homicide."
    assert police_agreement("Police was called at 2 a.m.") == "Police were called at 2 a.m."
    assert police_agreement("Fort Worth police has not released his name.") == "Fort Worth police have not released his name."
    for same in ("The Fort Worth Police Department is investigating.", "The police chief is retiring.",
                 "Arlington police are looking for him.", "A police officer was hurt."):
        assert police_agreement(same) == same
    lead = ("Authorities have not made any arrests and said the investigation is still in its early stages. Arlington police is "
            "investigating a homicide that left a man dead near Stovall Park on Sunday afternoon. Officers responded to the 2800 "
            "block of Redstone Drive after receiving reports of multiple shots fired in the area around 2:30 p.m. Upon arrival, a man "
            "was found with apparent gunshot wounds. He was pronounced dead at the scene sometime later. The circumstances regarding "
            "the shooting are unknown. Authorities have not made any arrests and said the investigation is still in its early stages.")
    story = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title="Man found shot, killed near Stovall Park in Arlington",
                  summary=lead, url="https://www.nbcdfw.com/news/local/man-found-shot-killed-near-stovall-park-in-arlington/4114956/",
                  published=now - timedelta(hours=1), category_hint="crime", extra={"scope": "local"})
    copy, _ = write_copy(story, settings, now)
    assert "police is" not in copy.caption and "Arlington police are investigating a homicide" in copy.caption, copy.caption


def test_render_601_rules(settings, now):
    """Dec 6, render 601: NBC 5's "Arlington nursing graduate enters high-demand field as Texas faces shortage" searched
    "Arlington Texas downtown" for the word "Arlington" and found "Homecoming parade for Arlington State College", a 1950s
    parade under Confederate flags from the University of Texas at Arlington Photograph Collection. A person's story takes the
    person or no picture (a community story with no picture is dropped), and a library's photograph collection is an archive."""
    from ftworthtv.images.library import city_view_misfit, topics_for, GENERIC_CITY_TOPICS
    from ftworthtv.images.providers import PhotoCandidate, archive_photo
    from ftworthtv.writer import DEFAULT_IMAGE_QUERIES, topic_image_query, write_copy
    parade = PhotoCandidate(id="commons-89046529", url="https://upload.wikimedia.org/x.jpg",
                            credit="Photo: University of Texas at Arlington Photograph Collection via Wikimedia Commons (CC BY 4.0)",
                            license="wikimedia-cc", provider="wikimedia", title="Homecoming parade for Arlington State College",
                            source_url="https://commons.wikimedia.org/wiki/File:Homecoming_parade_for_Arlington_State_College_(10004675).jpg")
    assert archive_photo(parade)
    today = PhotoCandidate(id="commons-1", url="https://upload.wikimedia.org/y.jpg", credit="Photo: Jane Doe via Wikimedia Commons (CC BY-SA 4.0)",
                           license="wikimedia-cc", provider="wikimedia", title="Downtown Arlington, Texas, 2024",
                           source_url="https://commons.wikimedia.org/wiki/File:Downtown_Arlington_Texas_2024.jpg")
    assert not archive_photo(today)
    lead = ("Texas hospitals report a 16.4% RN vacancy rate. Meet a new nursing graduate stepping into a progressive care unit job. "
            "As college graduates across North Texas celebrate commencement ceremonies this weekend and next, one Arlington native "
            "is leaving school with more than a diploma. She already has a job waiting for her in a field facing a significant "
            "workforce shortage.")
    title = "Arlington nursing graduate enters high-demand field as Texas faces shortage"
    story = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead,
                  url="https://www.nbcdfw.com/news/local/arlington-nursing-graduate-high-demand-field-texas-nurse-shortage/4114979/",
                  published=now - timedelta(hours=1), category_hint="community", extra={"scope": "local"})
    story.category = "community"
    assert city_view_misfit(title, "community")
    assert topic_image_query(story, DEFAULT_IMAGE_QUERIES["community"]) == DEFAULT_IMAGE_QUERIES["community"]
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert copy.image_query == DEFAULT_IMAGE_QUERIES["community"], copy.image_query   # the pipeline makes no beat search for it
    fw = topics_for(f"fort worth nursing graduate enters high-demand field {lead}".lower(), "community", "local",
                    title="Fort Worth nursing graduate enters high-demand field as Texas faces shortage")
    assert not set(fw) & GENERIC_CITY_TOPICS, fw
    # a story about the place itself keeps its view
    place = Story(id="arl", source="NBC 5 DFW", source_kind="rss", title="Arlington ranks among the best places to live in Texas",
                  summary="Arlington landed in the top ten of a new ranking of Texas cities.", url="https://example.com/a",
                  published=now - timedelta(hours=1), category_hint="community", extra={"scope": "local"})
    place.category = "community"
    assert not city_view_misfit(place.title, "community")
    assert topic_image_query(place, DEFAULT_IMAGE_QUERIES["community"]) == "Arlington Texas downtown"
    # a crash, a city's government or a thing takes no city view; a headline naming downtown keeps it
    assert city_view_misfit("Two hurt in Arlington crash on Cooper Street", "traffic")
    assert city_view_misfit("Arlington council approves budget", "politics")
    assert not city_view_misfit("Fort Worth council approves downtown plan", "politics", ("downtown",))
    assert city_view_misfit("Keller teachers rally for raises", "community")


def test_render_603_rules(settings, now):
    """Dec 6, render 603: WFAA's "American Conference looking into incident following UNT-UTSA football championship game"
    lost its second sentence, "Conference officials are working with both universities and local authorities to learn more.",
    to the boilerplate list's "learn more": the words are a call to action only when they speak to the reader."""
    from ftworthtv.writer import is_boilerplate, write_copy
    for news in ("Conference officials are working with both universities and local authorities to learn more.",
                 "Investigators expect to release additional details as they learn more.",
                 "The investigation is ongoing and more information will be released as police learn more.",
                 "Police are still trying to learn more about what led to the shooting."):
        assert not is_boilerplate(news), news
    for cta in ("Learn more about the Kimbell Art Museum's holiday gift options in this sponsored article by Kimbell Art Museum.",
                "To learn more, visit fortworthtexas.gov.", "Residents can learn more at fortworthtexas.gov.",
                "Click the link to learn more.", "You can learn more about the program on the city's website.",
                "Learn more: fortworthtexas.gov/holiday", "Want to learn more? Visit the zoo's website."):
        assert is_boilerplate(cta), cta
    lead = ("Video of the postgame incident has circulated widely on social media. Conference officials are working with both "
            "universities and local authorities to learn more.")
    story = Story(id="wfaa", source="WFAA Sports", source_kind="rss",
                  title="American Conference looking into incident following UNT-UTSA football championship game", summary=lead,
                  url="https://www.wfaa.com/article/sports/ncaa/ncaaf/american-conference-incident-unt-utsa-football-championship-game/287-bc26d49c",
                  published=now - timedelta(hours=1), category_hint="sports", extra={"scope": "dfw"})
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert "local authorities to learn more" in copy.caption, copy.caption


def test_render_609_rules(settings, now):
    """Dec 6, render 609: CBS News Texas's "Pedestrian killed in street racing incident, Fort Worth police say" lost
    "Officials said the suspect driver, 19-year-old Riley Balli, left the scene." as a repeat of its dek and kept the next
    sentence, "He is not yet in custody.", right after "... a vehicle involved in a street race hit a male pedestrian.": the
    caption said the pedestrian was not in custody. A sentence that opens on a pronoun for someone named in the sentence
    before it goes when that sentence did not stay."""
    from ftworthtv.writer import _sentences, write_copy
    summary = ("Officials said the driver left the scene. Police said a pedestrian died after a street racing incident late "
               "Saturday night. Just before 1:30 a.m. Sunday, Fort Worth police were called to the 4700 block of Liberty Way for "
               "a major accident. According to the initial investigation, a vehicle involved in a street race hit a male "
               "pedestrian. Officials said the suspect driver, 19-year-old Riley Balli, left the scene. He is not yet in custody. "
               "The pedestrian was pronounced dead at the scene. He has not been identified yet. The Traffic Investigation Unit "
               "is investigating.")
    title = "Pedestrian killed in street racing incident, Fort Worth police say"
    picked = _sentences(summary, title=title)
    assert "He is not yet in custody." not in picked, picked
    # Dec 11, render 779: "Officials said the suspect driver, 19-year-old Riley Balli, left the scene." is the dek ("Officials
    # said the driver left the scene.") in fuller words, so it now takes the dek's place and the caption keeps that the driver
    # left. The pronoun rule is seen with a suspect's sentence that goes for its length
    assert "Officials said the suspect driver, 19-year-old Riley Balli, left the scene." in picked, picked
    long_suspect = ("Officials said the suspect driver, a 19-year-old man who police say had been racing another car at more than "
                    "100 miles per hour on Liberty Way, left the scene on foot before officers arrived and has not been seen since then.")
    picked = _sentences(summary.replace("Officials said the suspect driver, 19-year-old Riley Balli, left the scene.", long_suspect),
                        title=title)
    assert "He is not yet in custody." not in picked, picked
    assert "The pedestrian was pronounced dead at the scene." in picked, picked
    # a pronoun whose person stays in the sentence before it is kept
    kept = _sentences("Fort Worth Mayor Mattie Parker said Thursday she will not seek reelection next year. She plans to stay "
                      "on the job through the end of her term in June.", title="Mattie Parker won't seek reelection")
    assert any(s.startswith("She plans") for s in kept), kept
    # ... and so is one whose dropped sentence names the same person: "Parker, 43, ..." went as a repeat of the dek
    parker = _sentences("After taking office in 2021, Parker led Fort Worth during its rise to 10th largest U.S. city. Fort Worth "
                        "Mayor Mattie Parker won’t seek reelection next year, she announced Thursday morning. Parker, 43, has "
                        "served as mayor since June of 2021, leading Fort Worth during its rise from 12th to 10th largest city in "
                        "the country. She headed the city council through massive economic growth and development.",
                        title="Fort Worth Mayor Mattie Parker won’t seek reelection in 2027")
    assert "She headed the city council through massive economic growth and development." in parker, parker
    from ftworthtv.writer import _brings_in_someone
    lede = ["Officials said the driver left the scene.",
            "According to the initial investigation, a vehicle involved in a street race hit a male pedestrian."]
    assert _brings_in_someone(["Officials said the suspect driver, 19-year-old Riley Balli, left the scene."], lede)
    assert _brings_in_someone(["Officials identified him as 19-year-old Riley Balli."], ["A pedestrian died after a street race."])
    assert _brings_in_someone(["Smith's attorney, Jane Doe, said the charges are false."], ["John Smith was arrested Friday."])
    assert _brings_in_someone(["Coach Sonny Dykes said the team will recover."], ["TCU lost to Baylor on Saturday."])
    assert not _brings_in_someone(["Parker, 43, has served as mayor since June of 2021."],
                                  ["Fort Worth Mayor Mattie Parker won’t seek reelection next year, she announced Thursday."])
    assert not _brings_in_someone(["Between challenging classes, all-star cheerleading and a nonprofit she founded, finding extra "
                                   "hours in the day is something of an art form."],
                                  ["Averly Rose Johnson, a student at FWISD's Paschal High School, was named to the 18 Under 18 list."])
    story = Story(id="cbs-racing", source="CBS News Texas", source_kind="rss", title=title, summary=summary,
                  url="https://www.cbsnews.com/texas/news/pedestrian-killed-street-racing-fort-worth-police-12062026/",
                  published=now - timedelta(hours=1), category_hint="crime", extra={"scope": "local"})
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert "not yet in custody" not in copy.caption, copy.caption
    assert "hit a male pedestrian" in copy.caption, copy.caption


def test_render_611_rules(settings, now, tmp_path):
    """Dec 7, render 611: The Hollywood Reporter's "Watch the Golden Globes Nominations Livestream" (a page to bookmark and
    "livestream the announcement right here") was drafted as a culture post: a title that offers a live stream to watch is a
    viewing guide, and its point is a stream a card cannot play."""
    from ftworthtv.filters import filter_stories, stream_guide
    from ftworthtv.state import State
    for guide in ("Watch the Golden Globes Nominations Livestream",
                  "College Football Playoff selection show live stream: Watch online, TV channel, time, 2026 bowl games, picks",
                  "Grammy nominations live-stream: watch it live here"):
        assert stream_guide(guide), guide
    for news in ('Trump calls off plan to livestream Fort Hood shooter\'s execution, says people "would rather not watch him die"',
                 "Game Show Sets Have Found a Second Life on Interactive Live Streams",
                 "Watch Live: Fort Worth leaders host Panther Island groundbreaking ceremony",
                 "Watch live: GM Financial Parade of Lights to return to Fort Worth for the 2026 holiday season",
                 "Fort Worth ISD board to livestream budget hearings after complaints"):
        assert not stream_guide(news), news
    story = Story(id="thr-globes", source="The Hollywood Reporter", source_kind="rss",
                  title="Watch the Golden Globes Nominations Livestream",
                  summary=("The 2027 Golden Globe nominations are being announced early Monday morning. You can bookmark this "
                           "page and livestream the announcement right here when it starts Monday morning."),
                  url="https://www.hollywoodreporter.com/movies/movie-news/watch-2027-golden-globes-nominations-livestream-online-1236769197/",
                  published=now - timedelta(hours=1))
    _, dropped = filter_stories([story], settings, State(tmp_path / "s.json"), now)
    assert any("live stream" in reason for s, reason in dropped if s.id == "thr-globes"), dropped


def test_render_612_rules():
    """Dec 7, render 612: The Hollywood Reporter's "Golden Globes: Nominations List (Updating Live)" drew "João Brasio e Cela Lopes
    no Golden Globes 2026", two guests at a Rio tribute gala whom the story never names: the stranger's-portrait rule read names
    in [A-Z][a-z] only, so "João" went unread, and a file name's %-escapes ("Jo%C3%A3o", "John %22Doomsday%22 Howard") hid
    the name from it too."""
    from ftworthtv.images.providers import other_person_photo, unnamed_person_photo
    story = ("Golden Globes: Nominations List (Updating Live). Cara Delevingne and Mike Colter are announcing this year's nominees "
             "on Monday morning ahead of the Jan. 10, 2027 awards show, hosted for the third time by Nikki Glaser.")
    assert unnamed_person_photo("File:João Brasio e Cela Lopes no Golden Globes 2026.jpg", "golden globes", story)
    assert unnamed_person_photo("File:Jo%C3%A3o Brasio e Cela Lopes no Golden Globes 2026.jpg", "golden globes", story)
    assert not unnamed_person_photo("File:Cara Delevingne 2019.jpg", "golden globes", story)           # named in the story
    assert not unnamed_person_photo("File:Golden Globe Awards statuette.jpg", "golden globes", story)   # the awards themselves
    assert not unnamed_person_photo("File:José Ramírez 2024.jpg", "jose ramirez",
                                    "Guardians star José Ramírez signs an extension")                   # the story's own man
    assert unnamed_person_photo("File:John %22Doomsday%22 Howard in 2025.jpg", "avengers doomsday",
                                "New Avengers: Doomsday Teaser Shows Steve Rogers in Latveria")         # Nov 27's fighter, %-escaped
    assert other_person_photo("File:Evan%20Carter%2C%20Texas%20Rangers%209%2C%20Tampa%20Bay%20Rays%203.jpg",
                              "Texas Rangers finalize $3.75M, one-year deal with veteran CF Cedric Mullins")


def test_render_613_rules(settings, monkeypatch):
    """Dec 7, render 613: WFAA's video "Arlington ISD seeks feedback on proposed changes to its class size" was drafted half an
    hour before FOX 4's "Arlington ISD to review District of Innovation Plan ahead of board vote" (lead: "a plan that could bring
    major changes to class sizes, parent complaint deadlines, school calendars and hiring") was due out: one district's plan
    under review is one story, whichever of its changes a headline leads with."""
    from ftworthtv.filters import same_district_plan
    from ftworthtv.models import PostCopy, PostDraft, PublishResult
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    posted = "Arlington ISD to review District of Innovation Plan ahead of board vote"
    wfaa = "Arlington ISD seeks feedback on proposed changes to its class size"
    assert same_district_plan(wfaa, "as it tries to bridge a multi-million funding gap.", posted)
    assert same_district_plan("Parents Push Back As Arlington ISD Weighs Class Size Plan", "", posted)    # title case runs into the name
    assert same_district_plan("Arlington ISD board to vote on school calendar changes", "", posted)      # another exemption in the plan
    assert not same_district_plan("Fort Worth ISD seeks feedback on proposed changes to its class size", "", posted)  # another district
    assert not same_district_plan("Lake Worth ISD to review District of Innovation plan", "",
                                  "Fort Worth ISD to review District of Innovation plan")               # a name inside another
    assert not same_district_plan("Arlington ISD seeks input on proposed bell schedule changes", "", posted)  # not in the plan
    assert not same_district_plan("Arlington ISD names new principal at Martin High School", "", posted)   # no plan under review
    assert not same_district_plan("Fort Worth ISD board approves budget", "",
                                  "Fort Worth ISD seeks input on budget cuts")                           # a decision, not a plan
    # end to end: the video, drafted with FOX 4's post due out at 7:42, is skipped as that news
    when = datetime(2026, 12, 7, 13, 12, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    fox = Story(id="fox", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=posted,
                summary=("An Arlington ISD committee will meet tonight to review a plan that could bring major changes to class "
                         "sizes, parent complaint deadlines, school calendars and hiring."),
                url="https://www.fox4news.com/news/arlington-isd-review-district-innovation-plan-ahead-board-vote",
                published=when - timedelta(hours=2), category_hint="community", extra={"scope": "local"})
    state.record(PostDraft(story=fox, copy=PostCopy(category="community", headline="h", caption="c", first_comment=""),
                           writer="template"),
                 PublishResult(ok=True, publisher="dryrun", post_id="457678739"), when + timedelta(minutes=30),
                 when.astimezone(settings.tz).date().isoformat())
    state.save()
    video = Story(id="riGv6rqIh-o", source="WFAA", source_kind="video", title=wfaa,
                  summary="as it tries to bridge a multi-million funding gap.", url="https://www.youtube.com/watch?v=riGv6rqIh-o",
                  published=when - timedelta(minutes=43), category_hint="community", always_relevant=True,
                  extra={"video_id": "riGv6rqIh-o", "channel": "WFAA", "scope": "local"})

    def no_net(*a, **k):
        raise OSError("network blocked in this test")
    import socket
    monkeypatch.setattr(socket.socket, "connect", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)
    settings.max_posts = 1
    report = run(settings, now=when, stories=[video], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "riGv6rqIh-o" and r.startswith("same news already posted: Arlington ISD to review District")
               for s, r in report.skipped), report.skipped


def test_render_614_rules(settings, monkeypatch):
    """Dec 7, render 614: Billboard's "Taylor Swift Nominated for a Golden Globe: Will the 5th Time Be the Charm?" searched
    "Taylor Swift Nominated" (the "th" of "5th" kept the headline from reading as Title Case), found nothing, and "Golden Globe"
    found Commons' "Hanna of Cowes au départ du Golden Globe 2026": a yacht at the start of the Golden Globe Race."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import PhotoCandidate, homonym_photo
    from ftworthtv.images.subject import plan_subject
    title = "Taylor Swift Nominated for a Golden Globe: Will the 5th Time Be the Charm?"
    body = ("Taylor Swift was nominated for a Golden Globe for her \"Toy Story 5\" song \"I Knew It, I Knew You\". This is Swift's "
            "fifth Golden Globe nomination. She is widely expected to win not only the Globe, but also the Oscar.")
    story = f"{title} {body}"
    plan = plan_subject(title, body, "events")
    assert plan.search_names[0] == "Taylor Swift" and "Taylor Swift Nominated" not in plan.search_names, plan.search_names
    assert plan_subject(title, "", "events").search_names == ["Taylor Swift"]       # with no text, "Nominated" ends the name
    for name in ("Hanna of Cowes au départ du Golden Globe 2026.jpg", "file:hanna of cowes au d%c3%a9part du golden globe 2026.jpg",
                 "Golden Globe Race 2018 start Les Sables-d'Olonne.jpg", "Golden Globe yacht Suhaili.jpg"):
        assert homonym_photo(name, "Golden Globe", story), name
        assert homonym_photo(name, "Golden Globe", story + " Swift leads the race for best original song."), name
    for name in ("Golden Globe Awards statuette.jpg", "Taylor Swift at the 2020 Golden Globes.jpg", "Cowes harbour.jpg"):
        assert not homonym_photo(name, "Golden Globe", story), name
    race = "Kirsten Neuschäfer wins the Golden Globe Race, sailing alone around the world in her yacht Minnehaha."
    assert not homonym_photo("Minnehaha au départ du Golden Globe 2022.jpg", "Golden Globe Race", race)
    boat = PhotoCandidate(id="commons-199110263", url="https://x/a.jpg", credit="Photo: Jihel12 via Wikimedia Commons (CC BY-SA 4.0)",
                          license="wikimedia-cc", provider="wikimedia", alt="Hanna of Cowes",
                          source_url="https://commons.wikimedia.org/wiki/File:Hanna_of_Cowes_au_d%C3%A9part_du_Golden_Globe_2026.jpg",
                          title="File:Hanna of Cowes au départ du Golden Globe 2026.jpg")
    statuette = PhotoCandidate(id="commons-2", url="https://x/b.jpg", credit="Photo: B via Wikimedia Commons (CC BY 2.0)",
                               license="wikimedia-cc", provider="wikimedia", alt="Golden Globe statuette",
                               source_url="https://commons.wikimedia.org/wiki/File:Golden_Globe_Awards_statuette.jpg",
                               title="File:Golden Globe Awards statuette.jpg")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[boat, statuette]]))
    got = providers.find_photo("Golden Globe", settings, story_text=story, headline=title, fallback=False)
    assert got is not None and got.id == "commons-2", got


def test_render_615_rules(settings, now):
    """Dec 7, render 615: CBS Sports' Brandon Aubrey feature was captioned "It is undeniable that Dallas Cowboys kicker Brandon
    Aubrey is one of the NFL's best at what he does." (the column's voice in ours), and the Fort Worth Business Press's Q&A with
    a Merrill wealth management advisor on succession planning was drafted as local culture over the downtown skyline."""
    from ftworthtv.filters import adviser_qa
    from ftworthtv.pipeline import run
    title = "Has being the NFL's highest-paid kicker changed Cowboys' Brandon Aubrey? Why Dallas doesn't think so"
    summary = ("Aubrey's six missed field goals are one shy of his career high from 2024, but there's belief in Aubrey's mentality amid "
               "field goal team's struggles. FRISCO, Texas -- It is undeniable that Dallas Cowboys kicker Brandon Aubrey is one of the "
               "NFL's best at what he does. Aubrey earned three Pro Bowls and three All-Pro selections (a first-team nod in 2023 and "
               "second-team selections in 2024 and 2025) in his first three seasons from 2023 to 2025. Nobody has made more total field "
               "goals than Aubrey's 133 since he entered the league in 2023.")
    story = Story(id="aubrey", source="CBS Sports", source_kind="rss", title=title, summary=summary,
                  url="https://www.cbssports.com/nfl/news/has-being-nfls-highest-paid-kicker-changed-cowboys-brandon-aubrey/",
                  published=now - timedelta(hours=1), category_hint="sports", extra={"scope": "local"})
    story.category = "sports"
    caption = template_copy(story, settings, now).caption
    assert "undeniable" not in caption and "Nobody has made more total field goals" in caption, caption
    for lede in ("Make no mistake, the Rangers' rotation is the best in baseball this spring.",
                 "There's no denying the Mavericks have been the NBA's most disappointing team this season.",
                 "Without a doubt, this is the biggest game of the year for the Horned Frogs at Amon G. Carter Stadium."):
        assert lede not in _sentences(f"{lede} The Rangers signed Shota Imanaga to a three-year deal on Monday afternoon.")
    said = "It is undeniable that the drought hurt the harvest across Tarrant County, the county agent said."
    assert said in _sentences(f"{said} Farmers lost about a third of their wheat crop to the dry spring this year.")
    qa = ("A Q&A with Southlake Merrill Wealth Management Advisor Jeff Price on succession, liquidity and preparing for the next "
          "generation. Q: Why is the current wealth transfer described as historic, and what is the scope of it?")
    assert adviser_qa("From Business Success to Family Wealth: Planning the Next Chapter for DFW Owners", qa)
    assert adviser_qa("Ask the expert", "An interview with a Fort Worth financial planner on saving for retirement.")
    assert adviser_qa("Buying in 2027", "A conversation with Arlington realtor Jane Doe on what buyers should know.")
    for t, s in (("Q&A: Fort Worth's new police chief on his first 100 days", "A Q&A with Chief Eddie Garcia on staffing."),
                 ("TCU's Jason Eck sits down with us", "A conversation with TCU coach Jason Eck about his first recruiting class."),
                 ("Mayor's office adds an aide", "An interview with the mayor's new policy advisor on the city budget.")):
        assert not adviser_qa(t, s), t
    fwbp = Story(id="fwbp-qa", source="Fort Worth Business Press", source_kind="rss",
                 title="From Business Success to Family Wealth: Planning the Next Chapter for DFW Owners", summary=qa + " " + ("x " * 80),
                 url="https://fortworthbusiness.com/banking/from-business-success-to-family-wealth-planning-the-next-chapter-for-dfw-owners/",
                 published=now - timedelta(hours=1), category_hint="business", extra={"scope": "local"})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[fwbp], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "fwbp-qa" and r.startswith("an adviser's Q&A") for s, r in report.dropped + report.skipped), report.dropped


def test_render_616_rules(settings, now):
    """Dec 7, render 616: The Hollywood Reporter's feed glued its dek to the article's first sentence with no period, and the
    caption read "... for her song in 'Toy Story 5' Taylor Swift has earned yet another Golden Globe nomination." """
    from ftworthtv.writer import unglue_dek
    title = "Taylor Swift Earns Golden Globes Nomination for “I Knew It, I Knew You”"
    summary = ("The singer earns her sixth nomination and the fifth in the category for her song in 'Toy Story 5' Taylor Swift has "
               "earned yet another Golden Globe nomination. The pop star has earned a nod in the best original song, motion picture "
               "category for her song “I Knew It, I Knew You” from Toy Story 5 . The song, co-written and co-produced by Swift’s "
               "frequent collaborator and Bleacher’s frontman Jack Antonoff, is inspired by the film’s iconic character Jessie.")
    fixed = unglue_dek(summary, title)
    assert fixed.startswith("The singer earns her sixth nomination and the fifth in the category for her song in 'Toy Story 5'. "
                            "Taylor Swift has earned yet another Golden Globe nomination."), fixed
    story = Story(id="thr-swift", source="The Hollywood Reporter", source_kind="rss", title=title, summary=summary,
                  url="https://www.hollywoodreporter.com/music/film-tv-music-news/taylor-swift-golden-globes-nomination-toy-story-5-1236770616/",
                  published=now - timedelta(hours=1), category_hint="culture", extra={"scope": "national"})
    story.category = "culture"
    caption = template_copy(story, settings, now).caption
    assert "'Toy Story 5' Taylor Swift" not in caption and "'Toy Story 5'. Taylor Swift has earned" in caption, caption
    # left alone: a dek that already ends its sentence; a possessive (Rangers' Bruce Bochy); a quoted title followed by someone
    # else's name; a quote inside the opening words; a quote after a sentence has already ended
    for text, head in (
            ("The singer earns her sixth nomination for her song in 'Toy Story 5'. Taylor Swift has earned another nod.", title),
            ("The 2023 World Series champion Texas Rangers' Bruce Bochy was elected to the Hall of Fame on Sunday night.",
             "Bruce Bochy elected to National Baseball Hall of Fame"),
            ("The band closed its long set at Dickies Arena with 'Hey Jude' Paul McCartney said was his favorite.", title),
            ("In 'Toy Story 5' Taylor Swift has a song that takes her back to country pop.", title),
            ("Swift is nominated again this year. The album she called 'Midnights' Taylor Swift fans still love sold millions.",
             title),
            ('Harrison Ford remains tightlipped -- but jokey -- when asked if he makes an appearance in "Avengers: Doomsday." '
             "Harrison Ford is just one of the many MCU veterans who may or may not be in the film.",
             "Harrison Ford Plays Coy About Appearing in ‘Avengers: Doomsday’")):
        assert unglue_dek(text, head) == text, text


def test_render_617_rules(settings, now):
    """Dec 7, render 617: CBS Sports' "First college basketball NET rankings released by NCAA: Illinois debuts at No. 1 ahead of
    Houston, Vanderbilt" was drafted as Texas sports on "Houston": a national ranking with no local team in it."""
    from ftworthtv.filters import rankings_list
    from ftworthtv.pipeline import run
    title = "First college basketball NET rankings released by NCAA: Illinois debuts at No. 1 ahead of Houston, Vanderbilt"
    assert rankings_list(title)
    assert rankings_list("KenPom ratings: Houston stays on top after beating Alabama")
    assert rankings_list("SP+ rankings after Week 14: Texas and Ohio State lead the way")
    assert not rankings_list("NET rankings: TCU climbs into the top 30 after its win over Michigan")   # our team's news
    assert not rankings_list("Fort Worth net income rises as sales tax collections hold up")
    summary = ("The Fighting Illini and Cougars are at the top of the NCAA's metric for evaluating teams for the NCAA Tournament. The "
               "first official men's college basketball NET rankings debuted Monday with Illinois at No. 1 and Houston at No. 2. The "
               "NET replaced the RPI as an official selection committee criterion before the start of the 2018-19 season.")
    story = Story(id="net", source="CBS Sports", source_kind="rss", title=title, summary=summary,
                  url="https://www.cbssports.com/college-basketball/news/net-ncaa-tournament-rankings-illinois-houston/",
                  published=now - timedelta(hours=1), category_hint="sports",
                  extra={"feed_title": "CBS Sports Headlines", "national": True})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "net" and r == "a national rankings list with no local team in it"
               for s, r in report.dropped + report.skipped), report.dropped


def test_render_618_rules(settings):
    """Dec 7, render 618: the City of Arlington's police release "Homicide Investigation - Report #2026-03400289" was drafted the
    morning after NBC 5's "Man found shot, killed near Stovall Park in Arlington" went out (an official release met no same-news
    check, and its headline is a case number); WFAA's copy of the Dallas Business Journal's "Mavericks arena deal may bring
    downtown retail revival — as well as higher rents" was drafted as DFW sports, its caption carrying "Read the original article
    and more business content here." """
    from ftworthtv.filters import another_citys_downtown_business, filter_stories, same_released_incident
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    from ftworthtv.writer import is_boilerplate
    now = datetime(2026, 12, 7, 15, 45, tzinfo=timezone.utc)                     # Monday, 9:45 am Central
    lead = ("Stay informed with this twice-weekly e-newsletter sent right to your inbox. The Arlington Police Department is "
            "investigating a shooting that resulted in the death of a 30-year-old man. On Sunday, December 6, 2026, at 2:30 p.m., "
            "officers responded to the 2800 block of Redstone Drive, which backs up to Stovall Park, after receiving reports of a "
            "shooting in the area. When they arrived, they located the 30-year-old man lying unresponsive near a trail behind one of "
            "the homes there. He had multiple apparent gunshot wounds and was pronounced deceased at the scene. Homicide detectives "
            "are currently following up on leads in the case. At this time, no arrests have been made.")
    title = "Homicide Investigation - Report #2026-03400289"
    posted = "Man found shot, killed near Stovall Park in Arlington"
    assert same_released_incident(title, lead, posted)
    # an arrest is news; another city's or another kind of incident is another incident; a headline with its city is matched
    # by the outlet checks as it stands
    assert not same_released_incident(title, lead.replace("At this time, no arrests have been made.",
                                                          "A 24-year-old man was arrested Monday and charged with murder."), posted)
    assert not same_released_incident(title, lead, "Fort Worth police investigate deadly shooting on East Lancaster")
    assert not same_released_incident(title, lead, "Arlington man killed in crash on Interstate 20")
    assert not same_released_incident("Arlington homicide investigation", lead, posted)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["nbc"] = {"at": "2026-12-06T16:56:00-06:00", "category": "crime", "scope": "local", "kind": "rss",
                                   "source": "NBC 5 DFW", "title": posted,
                                   "url": "https://www.nbcdfw.com/news/local/man-found-shot-killed-near-stovall-park-in-arlington/4114956/"}
    state.save()
    settings.max_posts = 1

    def release(story_id: str, text: str) -> Story:
        return Story(id=story_id, source="City of Arlington", source_kind="rss", title=title, summary=text, official=True,
                     always_relevant=True, category_hint="crime", published=now - timedelta(minutes=30), extra={"scope": "local"},
                     url=f"https://www.arlingtontx.gov/News-Articles/2026/December/Homicide-Investigation-{story_id}")
    report = run(settings, now=now, stories=[release("apd", lead)], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "apd" and r.startswith("same news already posted: Man found shot") for s, r in report.skipped), report.skipped
    # an incident the release dates after our post is another one
    later = lead.replace("On Sunday, December 6, 2026, at 2:30 p.m.", "On Monday, December 7, 2026, at 6:30 a.m.")
    report = run(settings, now=now, stories=[release("apd2", later)], publisher_name="dryrun")
    assert [d.story.id for d in report.drafts] == ["apd2"], report.skipped

    dbj_title = "Mavericks arena deal may bring downtown retail revival — as well as higher rents"
    dbj_lead = ("Arena plan includes 145,000 square feet of new retail and restaurant space. DALLAS — This article was originally "
                "published in the Dallas Business Journal. Read the original article and more business content here . After a series "
                "of setbacks to downtown’s retail scene, a silver lining has emerged. When AT&T Inc. announced the planned departure of "
                "its headquarters from downtown Dallas at the start of the year, surrounding retailers worried about the loss of "
                "business from its thousands-strong workforce.")
    assert another_citys_downtown_business(dbj_title, dbj_lead)
    assert another_citys_downtown_business("Downtown Dallas office vacancy hits a record high", "")
    assert another_citys_downtown_business("New restaurants coming to downtown this spring", "PLANO, Texas — Downtown Plano adds three.")
    assert not another_citys_downtown_business("Dallas advances $3.2 billion Mavericks arena deal downtown", "DALLAS — The vote.")
    assert not another_citys_downtown_business("Downtown Fort Worth retail rebounds as new restaurants open", "")
    assert not another_citys_downtown_business("New restaurants coming to downtown this spring",
                                               "FORT WORTH, Texas — Sundance Square adds three.")
    assert is_boilerplate("Read the original article and more business content here .")
    assert is_boilerplate("This article was originally published in the Dallas Business Journal.")
    wfaa = Story(id="dbj", source="WFAA", source_kind="rss", title=dbj_title, summary=dbj_lead, published=now - timedelta(hours=1),
                 url="https://www.wfaa.com/article/news/local/mavericks-arena-deal-may-bring-downtown-retail-revival-as-well-as-"
                     "higher-rents/287-d726960f-a0c8-4e7f-8a13-38bc4d2dfed3")
    kept, dropped = filter_stories([wfaa], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "another city's downtown business story", dropped


def test_render_619_rules(settings):
    """Dec 7, render 619: KXAN's "Tesla, SpaceX call off merger plans after failing to reach deal" (kxan.com/news/national-news/)
    passed as Texas news on two Texas-based companies' names and went to an aerial of the Starbase launch site."""
    from ftworthtv.filters import filter_stories, national_section_url
    from ftworthtv.state import State
    now = datetime(2026, 12, 7, 16, 15, tzinfo=timezone.utc)
    url = "https://www.kxan.com/news/national-news/tesla-spacex-call-off-merger-plans-after-failing-to-reach-deal/"
    assert national_section_url(url)
    assert national_section_url("https://www.wfaa.com/article/news/nation-world/some-story/507-1a2b")
    assert national_section_url("https://www.nbcdfw.com/news/national-international/some-story/4114000/")
    for local in ("https://www.kxan.com/news/texas/some-story/", "https://www.cbsnews.com/texas/news/some-story/",
                  "https://www.fox4news.com/news/some-story", "https://www.example.com/worldwide/some-story/"):
        assert not national_section_url(local), local
    kxan = Story(id="kxan", source="KXAN Austin", source_kind="rss", title="Tesla, SpaceX call off merger plans after failing to reach deal",
                 summary=("Tesla is abandoning plans for a merger with SpaceX because the two companies could not agree on the deal "
                          "terms, including a valuation, according to a securities filing Monday."),
                 url=url, published=now - timedelta(minutes=10))
    kept, dropped = filter_stories([kxan], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1] == "a station's national-news story with no Texas place in its headline", dropped
    # a national-section story whose headline names Texas is still weighed as Texas news
    texas = Story(id="kxan-tx", source="KXAN Austin", source_kind="rss",
                  title="Tesla to build a second Texas factory near Austin, filing shows",
                  summary="Tesla plans a second factory in Texas, near its Austin headquarters, according to a filing Monday.",
                  url="https://www.kxan.com/news/national-news/tesla-second-texas-factory/", published=now - timedelta(minutes=10))
    kept, dropped = filter_stories([texas], settings, State(settings.state_path), now)
    assert not any(r == "a station's national-news story with no Texas place in its headline" for _, r in dropped), dropped


def test_render_621_rules(settings):
    """Dec 7, render 621: the City of Arlington's "$3.7 Million Asphalt Reclamation in Colonial Estates Neighborhood" was filed
    as sports for "Colonial"; WFAA's "First-ever burn unit to open in Fort Worth this month, officials say" drew the downtown
    skyline; KVUE's "USWNT returns to Austin's Q2 Stadium ahead of 2027 FIFA Women's World Cup" passed as Texas sports."""
    from ftworthtv.filters import filter_stories, infer_category, other_metro_game
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, city_view_misfit, topics_for
    from ftworthtv.state import State
    now = datetime(2026, 12, 7, 17, 15, tzinfo=timezone.utc)
    # a neighborhood named Colonial is no golf; the tournament still is
    arl = Story(id="arl", source="City of Arlington", source_kind="rss", official=True,
                title="$3.7 Million Asphalt Reclamation in Colonial Estates Neighborhood",
                summary=("Beginning in January 2027, the City of Arlington Public Works Department will initiate construction to "
                         "improve the streets in the Colonial Estates Neighborhood."),
                url="https://www.arlingtontx.gov/News-Articles/2026/December/3.7-Million-Asphalt-Reclamation-in-Colonial-Estates-Neighborhood",
                published=now - timedelta(minutes=20))
    assert infer_category(arl) != "sports"
    for golf in ("Scottie Scheffler wins at Colonial for the second time", "Colonial field set for the Charles Schwab Challenge"):
        assert infer_category(Story(id="g", source="WFAA", source_kind="rss", title=golf, summary="", url="https://x.test/g")) == "sports", golf
    # a hospital's unit takes the hospital or no picture, never a city view
    burn = "First-ever burn unit to open in Fort Worth this month, officials say"
    lead = ("Tarrant County will soon have access to its first-ever dedicated burn unit, according to a press release from Texas "
            "Health Resources. The county's first dedicated burn unit will open at Texas Health Harris Methodist Hospital Fort Worth.")
    assert city_view_misfit(burn, "business")
    topics = topics_for(f"{burn} {lead}", "business", "local", title=burn)
    assert topics and not set(topics) & GENERIC_CITY_TOPICS, topics
    for unit in ("New trauma center opens in north Fort Worth", "Cook Children's expands its NICU", "Urgent care clinic opens in Keller"):
        assert city_view_misfit(unit, "business"), unit
    assert not city_view_misfit("Downtown Fort Worth plan heads to the council", "business")
    # another metro's game with none of our teams in it is that city's calendar
    title = "USWNT returns to Austin's Q2 Stadium ahead of 2027 FIFA Women's World Cup"
    assert other_metro_game(title)
    assert other_metro_game("Houston to host USMNT friendly at NRG Stadium in March")
    for ours in ("TCU falls at Houston in Big 12 opener", "Longhorns top Aggies in Austin", "Cowboys at Houston: what to watch",
                 "USWNT qualifies for 2027 FIFA Women's World Cup with win in North Texas", "Texas beats Michigan in Austin"):
        assert not other_metro_game(ours), ours
    kvue = Story(id="kvue", source="KVUE Austin", source_kind="rss", title=title,
                 summary=("The U.S. women's national soccer team's ties to Austin go back to June 2021. AUSTIN, Texas — The U.S. "
                          "women's national soccer team (USWNT) has announced the first three matches of a five-game \"Road to "
                          "Brazil\" series ahead of the 2027 Women's World Cup, including a match in Austin."),
                 url="https://www.kvue.com/article/sports/soccer/us-womens-national-soccer-team-austin-fifa-womens-world-cup/269-7f7bb2b4",
                 published=now - timedelta(minutes=15))
    kept, dropped = filter_stories([kvue], settings, State(settings.state_path), now)
    assert not kept and dropped, (kept, dropped)
    assert dropped[0][1] in ("another metro's game: none of the teams we follow", "another metro's local story"), dropped


def test_render_622_rules(settings, now, tmp_path, monkeypatch):
    """Dec 7, render 622: the City of Fort Worth's "Fort Worth has a sleigh full of hearty holiday traditions" (Leonard's
    Toyland, the community Christmas tree in Burnett Park) was filed as community and drew the downtown skyline."""
    import ftworthtv.images as images
    from ftworthtv.images.subject import HOLIDAY_WORDS, holiday_season
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Fort Worth has a sleigh full of hearty holiday traditions"
    assert holiday_season(title, "community")
    for season in ("Christmas memories of downtown Fort Worth's Leonard's Toyland", "Holiday festivities fill Burnett Park",
                   "Traditions of the holidays in Tarrant County"):
        assert holiday_season(season, "community"), season
    for own in ("Fort Worth's holiday closures: what's open and closed", "North Texas nonprofits seek holiday donations",
                "Holiday travel: DFW Airport expects record crowds", "Toy drive collects 5,000 gifts for Christmas",
                "Frisco holiday celebration brings Christmas magic to families facing childhood cancer",
                "Garland community brings Christmas magic to couple during hospice care"):
        assert not holiday_season(own, "community"), own
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda queries, *a, **k: calls.append((queries, k)) or None)
    settings.offline = False
    story = Story(id="fwf", source="City of Fort Worth", source_kind="rss", official=True, title=title,
                  summary=("Holidays gone by meant Leonard’s Toyland, the community Christmas tree in Burnett Park and, if you "
                           "were extra good, a turkey from Amon."),
                  url="https://www.fortworthtexas.gov/news/2026/12/fwf-christmas-traditions", published=now)
    story.category = "community"
    copy, writer = write_copy(story, settings, now)
    copy = copy.model_copy(update={"category": "community"})
    draft = PostDraft(story=story, copy=copy, writer=writer)
    images.plan_image(draft, settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls, "the season is still looked for"
    assert all(k.get("fallback") is False for _, k in calls), calls              # no skyline standing in
    assert all(HOLIDAY_WORDS in str(q) for qs, _ in calls for q in qs), calls    # the file must name the season
    im = draft.image
    assert im is None or "skyline" not in str(im.subject or "") and "downtown" not in str(im.subject or ""), im


def test_render_623_rules():
    """Dec 7, render 623: "James L. West Center" was cut at its middle initial and drew a portrait of Judge James L. Noel; once
    whole, the text's "James L. West" made "West Fort Worth" a name to search; and a TCU dean went out as a sports text card."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import _is_place, _mid_capitals, entities, plan_subject
    title = "James L. West Center for Dementia Care Announces Preliminary Plans for Future Campus in West Fort Worth"
    body = ("James L. West Center for Dementia Care is taking a significant step toward the future of dementia care in Fort Worth, "
            "announcing plans for an innovative, state-of-the-art dementia care and senior living community on approximately 110 "
            "acres in west Fort Worth. The nonprofit organization has entered into an agreement for the land.")
    ents = entities(title, body)
    assert "James L West Center" in ents and "James L" not in ents, ents
    plan = plan_subject(title, body, "community")
    assert plan.primary == "James L West Center", plan
    assert plan.search_names == ["James L West Center"], plan.search_names      # the side of town is where, not who
    assert "west" in _mid_capitals("The CEO of James L. West Center said so.")
    assert "steel" in _mid_capitals("Shares of U.S. Steel rose on Monday.")
    assert "the" not in _mid_capitals("It rained. The game went on.")          # a new sentence's first word is still no name
    for side in ("West Fort Worth", "North Fort Worth", "Far North Dallas", "East Arlington", "South Austin"):
        assert _is_place(side), side
    for school in ("North Crowley", "South Grand Prairie", "North Garland", "Western Hills", "Southwest Airlines"):
        assert not _is_place(school), school
    dean = Story(id="d", source="Fort Worth Report", source_kind="rss",
                 title="Chambliss named dean of TCU’s Davis College of Science & Engineering",
                 summary=("Texas Christian University today announced C. Kevin Chambliss as the Louise Dilworth Davis Endowed Dean of "
                          "the Davis College of Science & Engineering, effective April 30, 2027."),
                 url="https://fortworthreport.org/2026/12/07/chambliss-named-dean/")
    assert infer_category(dean) != "sports"
    for t in ("TCU beats Baylor 31-17", "TCU's College Football Playoff hopes rest on Saturday",
              "TCU football coach Sonny Dykes signs extension", "Horned Frogs add a transfer quarterback from Baylor"):
        assert infer_category(Story(id="s", source="x", source_kind="rss", title=t, summary="", url="https://x")) == "sports", t


def test_render_624_rules(settings):
    """Dec 7, render 624: MLB.com's "Rangers' Top 5 catchers of all time" (a "for fun and debate" ranking, one of a series that
    ranks every position) went to a sports text card: a team's name ahead of a numbered all-time list is a history feature."""
    from ftworthtv.filters import all_time_list, filter_stories
    from ftworthtv.state import State
    for t in ("Rangers' Top 5 catchers of all time", "Rangers' Top 5 left-handed starters of all time",
              "Cowboys' 10 greatest players ever", "Stars' top 5 goals in franchise history",
              "Dallas Mavericks' Top 10 trades in team history", "TCU's top 5 quarterbacks of all time"):
        assert all_time_list(t), t
    for t in ("Rangers' best start in franchise history", "TCU's best start in program history",
              "Cowboys' top 3 takeaways from Sunday's win", "Mavericks' Top 10 plays of the season",
              "Rangers' top prospect named to All-Star Futures Game", "Rangers hire new hitting coach"):
        assert not all_time_list(t), t
    now = datetime(2026, 12, 7, 18, 45, tzinfo=timezone.utc)
    story = Story(id="c5", source="Texas Rangers (MLB.com)", source_kind="rss", title="Rangers' Top 5 catchers of all time",
                  summary=("No one loves a good debate quite like baseball fans, and with that in mind, we asked each of our beat "
                           "reporters to rank the top five players by position in the history of their franchise. These rankings "
                           "are for fun and debate purposes only."),
                  url="https://www.mlb.com/rangers/news/rangers-catchers-all-time-ranking", category_hint="sports",
                  extra={"scope": "dfw"}, published=now - timedelta(minutes=36))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept
    assert [r for _, r in dropped] == ["a team's all-time list (the best to play for it), a history feature, not news"], dropped


def test_render_625_rules():
    """Dec 7, render 625: WFAA's "City of Justin appoints ... as new police chief" waited behind the crime cap and could have gone
    out as a crime text card: a department's chief being named, hired, sworn in or retiring is the city's personnel news."""
    from ftworthtv.filters import chief_personnel, infer_category

    def cat(title, summary=""):
        return infer_category(Story(id="c", source="WFAA", source_kind="rss", title=title, summary=summary, url="https://x.test/c"))

    justin = "City of Justin appoints veteran law enforcement leader Mark Hamilton as new police chief"
    assert chief_personnel(justin)
    assert cat(justin, "The Justin Police Department will be led by Mark Hamilton, a veteran of the Denton County Sheriff's "
                       "Office, the city said. Police Chief Hamilton starts Jan. 5.") == "politics"
    for t in ("Georgetown Police Chief Cory Tchida announces retirement after 30 years",
              "San Marcos Police Chief Stan Standridge to retire after 6 years", "Frisco names next fire chief, set to start in January",
              "Fort Worth police chief finalists to meet the public Tuesday"):
        assert chief_personnel(t) and cat(t) == "politics", t
    for t in ("Former Uvalde School Police Chief's lawyers seek names of Border Patrol witnesses",
              "Police chief arrested on DWI charge in Parker County", "Former police chief named in lawsuit over 2024 shooting"):
        assert not chief_personnel(t), t
        assert cat(t) == "crime", t


LIBRARY_PAGE = """<html><head>
<meta property="og:title" content="Library seeks public input to help shape flagship library">
<meta property="og:description" content="The space will allow construction of a modern, destination library, anticipated to encompass between 20,000 and 30,000 square feet, depending on how much additional private funding is raised.">
</head><body><div class="article">
<h1>Library seeks public input to help shape flagship library</h1>
<p>Fort Worth residents are encouraged to share what they would like to see in a flagship public library.</p>
<p>About 1.38 acres in the 900 block of Summit Avenue were purchased this past June. The space will allow construction of a modern, destination library, anticipated to encompass between 20,000 and 30,000 square feet, depending on how much additional private funding is raised.</p>
<p>&#8220;This new flagship library will be designed to meet the needs of Fort Worth residents and be a point of pride for the community,&#8221; said Library Director Midori Clark. &#8220;I can&#8217;t wait to see what this collaborative process will create.&#8221;</p>
<p>Three public input sessions are scheduled in December:</p>
<ul><li>1-3 p.m. Saturday, Dec. 12, at the Southwest Regional Library, 4001 Library Lane.</li></ul>
</div></body></html>"""


def test_render_626_rules(settings, now, monkeypatch):
    """Dec 7, render 626: the city's flagship library release came with its third sentence as the feed summary ("The space will
    allow construction ..."), and the caption opened on a space it never named. A description from further down the page
    gives way to the page's own lead."""
    from ftworthtv.sources import article
    url = "https://www.fortworthtexas.gov/news/2026/12/Library-seeks-public-input-to-help-shape-flagship-library"
    third = ("The space will allow construction of a modern, destination library, anticipated to encompass between 20,000 and 30,000 "
             "square feet, depending on how much additional private funding is raised.")
    monkeypatch.setattr(article, "fetch_article", lambda u: article.parse_article(LIBRARY_PAGE, u))
    story = Story(id="lib", source="City of Fort Worth", source_kind="rss", title="Library seeks public input to help shape flagship library",
                  summary=third, url=url, official=True, category_hint="community", extra={"scope": "local"},
                  published=now - timedelta(minutes=30))
    article.enrich(story)
    assert story.summary.startswith("Fort Worth residents are encouraged to share"), story.summary
    copy = template_copy(story, settings, now)
    assert copy.caption.startswith("Fort Worth residents are encouraged to share"), copy.caption
    assert "900 block of Summit Avenue" in copy.caption
    body = article.parse_article(LIBRARY_PAGE, url)["summary"]
    assert article.later_excerpt(third, body)
    assert not article.later_excerpt("Fort Worth residents are encouraged to share what they would like to see in a flagship public "
                                     "library.", body)                         # the lead itself stays
    dated = "FORT WORTH, Texas (Dec. 7, 2026) — Fort Worth residents are encouraged to share what they would like to see in a library."
    assert not article.later_excerpt("Fort Worth residents are encouraged to share what they would like to see in a library.", dated)
    lead = Story(id="lead", source="City of Fort Worth", source_kind="rss", title="Library seeks public input to help shape flagship library",
                 summary="Fort Worth residents are encouraged to share what they would like to see in a flagship public library, the city "
                         "said Monday, as it plans three public input sessions in December.",
                 url=url, official=True, category_hint="community", extra={"scope": "local"}, published=now - timedelta(minutes=30))
    before = lead.summary
    article.enrich(lead)
    assert lead.summary == before                                              # a summary the page does not hold further down stays


def test_render_627_rules():
    """Dec 7, render 627: Tarrant County's "Tarrant County Commissioners Court: December 8th, 2026." waited for a video share.
    A public body's name and a date, and nothing else, is the meeting's recording, not news; a title that says what the body
    did still gets in."""
    from ftworthtv.sources.youtube import meeting_recording, wanted_title
    for title in ("Tarrant County Commissioners Court: December 8th, 2026.",
                  "Public Safety Committee | December 1, 2026",
                  "Fort Worth City Council - 12/9/2026",
                  "Arlington City Council: Dec. 9, 2025",
                  "Tarrant County Commissioners Court | Tuesday, December 8, 2026",
                  "Keller ISD Board of Trustees Special Called - Dec. 4"):
        assert meeting_recording(title), title
        assert not wanted_title({}, title), title
    for title in ("Tarrant County Commissioners Court approves $10M for jail health care",
                  "Commissioners Court votes on new map December 8",
                  "City Council approves budget Dec. 9",
                  "Fort Worth forecast for December 8",
                  "Texas Rangers sign closer Dec. 8, 2026",
                  "Leadership Fort Worth awarded $100,000 grant | NBCDFW"):
        assert not meeting_recording(title), title
    assert wanted_title({}, "Tarrant County Commissioners Court approves $10M for jail health care")


def test_render_628_rules(settings, now):
    """Dec 7, render 628: KXAN's "Cowboys' Dak Prescott promotes cancer screenings with 'My Cause My Cleats' campaign" ("Dallas
    Cowboys quarterback Dak Prescott teams up with Baylor Scott & White for My Cause My Cleats.") was turned down as a column
    for its "My". A phrase the headline quotes is a name wherever the caption repeats it; single quotation marks are quotes."""
    from ftworthtv.checks import caption_problems, first_person_voice
    title = "Cowboys' Dak Prescott promotes cancer screenings with 'My Cause My Cleats' campaign"
    story = Story(id="dak", source="KXAN Austin", source_kind="rss", title=title,
                  summary="Dallas Cowboys quarterback Dak Prescott teams up with Baylor Scott & White for My Cause My Cleats.",
                  url="https://www.kxan.com/in-depth-insight/cowboys-dak-prescott-promotes-cancer-screenings-with-my-cause-my-cleats-campaign/",
                  category_hint="sports", extra={"scope": "local"}, published=now - timedelta(minutes=20))
    copy = template_copy(story, settings, now)
    assert "My Cause My Cleats" in copy.caption, copy.caption
    assert not any("own voice" in p for p in caption_problems(copy, story)), caption_problems(copy, story)
    assert not first_person_voice("Prescott teams up with Baylor Scott & White for My Cause My Cleats.", title)
    assert not first_person_voice("Prescott teams up with Baylor Scott & White for My Cause, My Cleats.", title)
    assert not first_person_voice("He wore cleats for ‘My Cause My Cleats’ on Sunday.")
    assert not first_person_voice("He wore cleats for 'My Cause My Cleats' on Sunday.")
    # a name the headline does not quote, or first person outside the quoted name, is still the writer's voice
    assert first_person_voice("Prescott teams up with Baylor Scott & White for My Cause My Cleats.") == "My"
    assert first_person_voice("My family loved the cleats he wore for My Cause My Cleats.", title) == "My"
    assert first_person_voice("Nothing like the smell of turkey roasting to remind me: Happy Thanksgiving!", "'Weekend Worthy' picks") == "me"
    assert first_person_voice("Prescott's cleats remind me of my dad's.") == "me"          # a possessive opens no quotation


def test_render_628_national_night_out_is_community():
    """Dec 7, render 628: the City of Arlington's "Arlington Ranked #1 in 2026 National Night Out Awards" was filed as crime for the
    police department its summary named, and with room under the crime cap would have gone out on a crime text card."""
    from ftworthtv.filters import infer_category, police_community_event

    def story(title, summary):
        return Story(id="nno", source="City of Arlington", source_kind="rss", title=title, summary=summary,
                     url="https://www.arlingtontx.gov/News-Articles/2026/December/x", official=True,
                     category_hint="community", extra={"scope": "local"})
    nno = story("Arlington Ranked #1 in 2026 National Night Out Awards",
                "The City of Arlington has been ranked No. 1 in the nation in the 2026 National Night Out awards, the Arlington "
                "Police Department announced.")
    assert infer_category(nno) == "community"
    assert infer_category(story("Fort Worth officers take 200 kids on Shop with a Cop holiday spree",
                                "Fort Worth police officers helped children buy gifts.")) == "community"
    assert not police_community_event("Man arrested after fight at National Night Out party in Fort Worth")
    assert not police_community_event("Shooting near National Night Out block party leaves one hurt")
    assert infer_category(story("Man arrested after fight at National Night Out party in Fort Worth",
                                "Fort Worth police arrested a man after a fight at a block party.")) == "crime"


def test_render_629_rules(settings):
    """Dec 7, render 629: the Fort Worth Report's "A look back at the 1994 MLB work stoppage and its impact on Arlington" (a
    history feature told in the present tense) was drafted with the downtown Fort Worth skyline, which its summary let in by
    crediting footage to "the KXAS-TV/NBC station in Fort Worth"; Deadline's Netflix piece on "the 45-Day Window" passed as a
    national moment and was drafted with a TV remote."""
    from ftworthtv.filters import filter_stories, industry_trade, look_back_feature
    from ftworthtv.images.library import FORT_WORTH_ONLY, headline_elsewhere, topics_for
    from ftworthtv.state import State
    title = "A look back at the 1994 MLB work stoppage and its impact on Arlington"
    summary = ("The players’ strike occurred on the heels of the opening of the Ballpark in Arlington — in a much different city than "
               "today’s. Flash back to spring 1994, if you will. Grunge music is still playing on the radio. Video footage from the "
               "KXAS-TV/NBC station in Fort Worth, about the opening of the Ballpark in Arlington in 1994.")
    # a look back is a history feature
    assert look_back_feature(title)
    assert look_back_feature("Looking back on the 'Eighth Wonder of the World': The Astrodome")
    assert not look_back_feature("DFW Weather: Looking back at warm, dry fall; 7 day forecast")
    assert not look_back_feature("Looking back at Saturday's storms: EF-1 tornado confirmed in Keller")
    assert not look_back_feature("Rangers players look back at 1994 strike as lockout looms")       # not the opening words
    now = datetime(2026, 12, 7, 21, 15, tzinfo=timezone.utc)
    story = Story(id="lb", source="Fort Worth Report", source_kind="rss", title=title, summary=summary,
                  url="https://fortworthreport.org/2026/12/07/a-look-back-at-the-1994-mlb-work-stoppage-and-its-impact-on-arlington/",
                  extra={"scope": "local"}, published=now - timedelta(minutes=15))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept
    assert [r for _, r in dropped] == ["a look back (a history feature), not news"], dropped
    # a headline set in another city takes no Fort Worth landmark, whatever the body mentions in passing
    assert headline_elsewhere(title)
    assert not headline_elsewhere("Fort Worth police arrest Arlington man after chase")
    assert not headline_elsewhere("Tarrant County approves Arlington road funds")
    assert not any(t in FORT_WORTH_ONLY for t in topics_for(f"{title} {summary}", "sports", "local", title=title))
    body = "The council voted Tuesday, the second city after Fort Worth to do so."
    fw, arl = "Fort Worth City Council approves budget", "Arlington City Council approves budget"
    assert "city-hall" in topics_for(f"{fw} {body}", "politics", "local", title=fw)
    assert not any(t in FORT_WORTH_ONLY for t in topics_for(f"{arl} {body}", "politics", "local", title=arl))
    # how long a film plays in theaters before streaming is the trades' business beat
    assert industry_trade("Netflix’s Ted Sarandos On “Unfilled Demand” Of Cliff Booth & What Streamer Doesn’t Know About The "
                          "45-Day Window", "https://deadline.com/2026/12/netflix-ted-sarandos-cliff-booth-box-office-bomb-windows-1237243134/")
    assert industry_trade("Theater chains push studios to keep the theatrical window at 45 days")
    assert not industry_trade("Netflix raises subscription prices again")
    assert not industry_trade("AMC to reopen its Fort Worth theater after renovation")


def test_render_630_opinion_section_is_a_column(settings):
    """Dec 7, render 630: the Fort Worth Business Press's "The Strategic Importance of the Chinook Block II" waited in the pool as
    local business news for a picture. Its headline names no column, but the feed files it under "Opinion" (after "Featured")."""
    from ftworthtv.filters import filter_stories, opinion_section
    from ftworthtv.sources.rss import parse_feed
    from ftworthtv.state import State
    assert opinion_section(["Featured", "Opinion", "Transportation"])
    assert opinion_section(["Commentary"]) and opinion_section(["Letters to the Editor"]) and opinion_section([" op-ed "])
    assert not opinion_section(["Featured", "Government", "Mayor Mattie Parker"])
    assert not opinion_section(["Opinion poll", "Elections"])          # a tag that only starts with the word is not the section
    assert not opinion_section([]) and not opinion_section(None)
    now = datetime(2026, 12, 7, 21, 50, tzinfo=timezone.utc)
    feed = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Fort Worth Business Press</title><link>https://fortworthbusiness.com</link><description>x</description>
<item><title>The Strategic Importance of the Chinook Block II</title>
<link>https://fortworthbusiness.com/featured/the-strategic-importance-of-the-chinook-block-ii/</link>
<pubDate>Mon, 07 Dec 2026 18:20:26 +0000</pubDate>
<category><![CDATA[Featured]]></category><category><![CDATA[Opinion]]></category><category><![CDATA[Transportation]]></category>
<description>For more than six decades, the CH-47 Chinook has been one of the most trusted and recognizable aircraft in the U.S. military.
As the Army looks to extend the aircraft's service life, the Chinook Block II matters.</description></item>
<item><title>Mattie Parker will not seek a fourth term as Mayor.</title>
<link>https://fortworthbusiness.com/featured/mattie-parker-will-not-seek-a-fourth-term-as-mayor/</link>
<pubDate>Mon, 07 Dec 2026 18:00:00 +0000</pubDate>
<category><![CDATA[Featured]]></category><category><![CDATA[Government]]></category><category><![CDATA[Mayor Mattie Parker]]></category>
<description>Fort Worth Mayor Mattie Parker will not seek a fourth term as mayor, she said Monday at City Hall.</description></item>
</channel></rss>"""
    cfg = {"name": "Fort Worth Business Press", "url": "https://fortworthbusiness.com/feed/", "always_relevant": True,
           "category_hint": "business", "image_policy": "none"}
    stories = parse_feed(cfg, feed, now)
    assert [s.extra.get("feed_tags") for s in stories] == [["Featured", "Opinion", "Transportation"],
                                                         ["Featured", "Government", "Mayor Mattie Parker"]]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    reasons = {s.title: r for s, r in dropped}
    assert reasons.get("The Strategic Importance of the Chinook Block II") == "an opinion piece (the feed files it under Opinion), not news"
    assert "Mattie Parker will not seek a fourth term as Mayor." not in {s.title for s, r in dropped
                                                                         if r.startswith("an opinion piece")}


def test_render_632_rules(settings):
    """Dec 7, render 632: NBC 5's "Dallas County reports second pediatric flu death of 2026-2027 season" was dropped as an obituary
    (any two years with a dash between them read as life dates), and KXAN's "The New York Times plans to buy film review site
    Letterboxd for $330 million" as a column (its link's "film-review-site" read as a film review)."""
    from ftworthtv.filters import blocked, column_label, filter_stories, life_dates_title
    from ftworthtv.state import State
    # life dates: a birth year, a dash, then the death date or year
    for obit in ("Anna Gail Apke – Aug. 17, 1942 – Nov. 28, 2026", "Salvatore Matarese — June 20, 1941 — Sept. 7, 2026",
                 "Nolyn Maurice Tutson – July 31, 2024 – Nov. 21, 2026", "Clovis M. Watts – Sep 4, 1931 – Nov. 18, 2026",
                 "Pamela Rose Hiles – June 29, 1932 – November 8, 2026", "Jane Doe (1932-2026)"):
        assert life_dates_title(obit), obit
    # a season, a run, a school year, a budget, or a hyphenated word between two years is not
    for title in ("Dallas County reports second pediatric flu death of 2026-2027 season",
                  "MLS to replace conferences with five divisions, shrink playoff field in 2027-2028 season",
                  "Miami Heat to host 2028 NBA All-Star Weekend, first time since 1990",
                  "P!nk Live at Sphere 2027-2028: Here’s Where to Shop Affordable Tickets Online",
                  "Fort Worth ISD board approves 2026-2027 school calendar", "Tarrant County adopts 2026-2030 transportation plan"):
        assert not life_dates_title(title), title
    flu = Story(id="flu", source="NBC 5 DFW", source_kind="rss", title="Dallas County reports second pediatric flu death of 2026-2027 season",
                summary="Dallas County Health and Human Services reported the county's second pediatric flu death of the season.",
                url="https://www.nbcdfw.com/news/health/dallas-county-second-pediatric-flu-death/4012345/")
    assert blocked(flu, []) is None
    obit = Story(id="ob", source="Fort Worth Report", source_kind="rss", title="Anna Gail Apke – Aug. 17, 1942 – Nov. 28, 2026",
                 summary="Anna Gail Apke was born in Fort Worth.", url="https://fortworthreport.org/obituaries/anna-gail-apke/")
    assert blocked(obit, []) == "obituary (name + life dates)"
    now = datetime(2026, 12, 7, 22, 50, tzinfo=timezone.utc)
    cal = Story(id="cal", source="Fort Worth Report", source_kind="rss", title="Fort Worth ISD board approves 2026-2027 school calendar",
                summary="Fort Worth ISD trustees approved the 2026-2027 school calendar Tuesday, with classes starting Aug. 12.",
                url="https://fortworthreport.org/2026/12/07/fort-worth-isd-board-approves-2026-2027-school-calendar/",
                published=now - timedelta(minutes=20))
    _, dropped = filter_stories([cal], settings, State(settings.state_path), now)
    assert not any(r.startswith("blocklist: obituary") for _, r in dropped), dropped
    # a review site is a business; a review is still a column
    assert not column_label("The New York Times plans to buy film review site Letterboxd for $330 million",
                            "https://www.kxan.com/news/business/the-new-york-times-plans-to-buy-film-review-site-letterboxd-for-330-million/")
    assert column_label("‘Wicked: For Good’ is a spectacle", "https://www.dallasnews.com/arts-entertainment/movies/2026/12/05/wicked-for-good-movie-review/")
    assert column_label("Hexed: ‘Cause It’s Witchcraft", "https://fortworthweekly.com/film-reviews/hexed/")


def test_render_634_chamber_of_commerce_is_business():
    """Dec 7, render 634: the Fort Worth Report's "Collaborative business environment fueled Hispanic chamber's growth" was filed
    as politics for the mayor pro tem quoted at the chamber's luncheon."""
    from ftworthtv.filters import infer_category
    summary = ("The Fort Worth Hispanic Chamber of Commerce helped small businesses win $7.2 million in contracts in 2026. The theme "
               "for the day was clear: “You will never build alone.” That was the message city and business leaders emphasized "
               "during the Fort Worth Hispanic Chamber of Commerce’s 2026 year-end luncheon at Cullen Yards on Dec. 2. That "
               "collaborative business environment led to chamber members receiving $7.2 million in small business contracts in "
               "2026 — up from $1.9 million last year. In addition, about $70,000 grants were awarded to small businesses to aid in "
               "their growth. “Nothing in Fort Worth occurs in a silo,” Fort Worth Mayor Pro Tem Carlos Flores said.")
    story = Story(id="hcc", source="Fort Worth Report", source_kind="rss", title="Collaborative business environment fueled Hispanic "
                  "chamber’s growth", summary=summary,
                  url="https://fortworthreport.org/2026/12/07/collaborative-business-environment-fueled-hispanic-chambers-growth/")
    assert infer_category(story) == "business"
    council = Story(id="cc", source="Fort Worth Report", source_kind="rss", title="Fort Worth City Council approves 2027 budget",
                    summary="The council voted 8-1 Tuesday. Mayor Mattie Parker said the budget protects core services.",
                    url="https://fortworthreport.org/2026/12/07/budget/")
    assert infer_category(council) == "politics"


def test_render_635_the_stars_in_the_sky_are_not_the_dallas_stars():
    """Dec 7, render 635: The Verge's "Here are the first photos from NASA's new Roman Space Telescope" became sports once the
    article lead was read ("distant stars, galaxies, nebulas, and the center of the Milky Way") and waited behind the sports
    cap for a sports text card."""
    from ftworthtv.filters import infer_category
    lead = ("The Milky Way in 10 billion pixels. Science News Space Here are the first photos from NASA’s new Roman Space Telescope "
            "The telescope’s first batch of images show distant stars, galaxies, nebulas, and the center of the Milky Way. NASA "
            "released the first seven images from the Nancy Grace Roman Space Telescope that launched in August to study "
            "exoplanets, dark matter, and dark energy. They include a 10-gigapixel image of the center of the Milky Way, a "
            "“billion-pixel image” of the Carina Nebula Complex, and the “first-ever high-resolution, panoramic view” of the Fornax…")
    roman = Story(id="roman", source="The Verge", source_kind="rss", title="Here are the first photos from NASA’s new Roman Space "
                  "Telescope", summary=lead, url="https://www.theverge.com/science/1051726/nasa-roman-space-telescope-photos")
    roman.extra["scope"] = "national"
    assert infer_category(roman) != "sports"
    for title, summary in (
            ("Geminid meteor shower peaks tonight: where to see shooting stars around Fort Worth", "Look northeast after 10 p.m."),
            ("Webb telescope spots the most distant stars ever seen", "Astronomers counted billions of stars in the image."),
            ("Movies under the stars return to Sundance Square", "The free screenings start Friday at 7 p.m."),
            ("Fort Worth Museum of Science and History opens a new planetarium show",
             "Visitors can watch the stars across the night sky and planets, moons and stars of the solar system.")):
        story = Story(id=title[:8], source="NBC 5 DFW", source_kind="rss", title=title, summary=summary, url="https://example.test/a")
        assert infer_category(story) != "sports", title
    for title, summary in (
            ("Stars beat Blues 4-2 behind Robertson's two goals", "Jason Robertson scored twice as Dallas won its third straight."),
            ("Dallas Stars sign Wyatt Johnston to an eight-year extension", "The Stars locked up their young center through 2034.")):
        story = Story(id=title[:8], source="NBC 5 DFW", source_kind="rss", title=title, summary=summary, url="https://example.test/b")
        assert infer_category(story) == "sports", title


def test_render_635_an_svg_path_is_not_a_paragraph():
    """Dec 7, render 635: the article reader's "<p[^>]*>" opened on the byline icon's <path ...>, and The Verge's lead ran through
    the timestamp, the share buttons and the author card: "Stevie Bonifield Dec 7, 2026, 11:46 PM UTC Link Share Gift Stevie
    Bonifield is a news writer covering all things consumer tech. ..." (render 316's Yooka-Laylee draft carried the same)."""
    from ftworthtv.sources.article import parse_article
    dek = "The telescope’s first batch of images show distant stars, galaxies, nebulas, and the center of the Milky Way.﻿"
    html = ('<html><head><meta property="og:title" content="Here are the first photos from NASA’s new Roman Space Telescope">'
            '<meta property="og:description" content="The Milky Way in 10 billion pixels."></head><body><article>'
            '<h1>Here are the first photos from NASA’s new Roman Space Telescope</h1>'
            f'<p class="dek">{dek}</p><p class="dek dek-mobile">{dek}</p>'
            '<div class="byline"><span><svg width="9" height="9"><path d="M5 0H4V4H0V5H4V9H5V5H9V4H5V0Z"></path></svg></span>'
            '<span>Stevie Bonifield</span> <time dateTime="2026-12-07T23:46:01+00:00">Dec 7, 2026, 11:46 PM UTC</time>'
            '<ul><li><button aria-label="Copy link"><svg><title>Link</title><path d="M16.9 32.9"></path></svg></button></li>'
            '<li><button><svg><title>Share</title><path d="M1 1"></path></svg></button></li>'
            '<li><button><svg><title>Gift</title><path d="M2 2"></path></svg></button></li></ul>'
            '<div class="author-card"><span>Stevie Bonifield is a news writer covering all things consumer tech. Stevie started out '
            'at Laptop Mag writing news and reviews on hardware, gaming, and AI.</span></div></div>'
            '<p>NASA released the first seven images from the Nancy Grace Roman Space Telescope that launched in August to study '
            'exoplanets, dark matter, and dark energy.</p>'
            '<picture><source srcset="a.webp"><img src="https://example.test/carina.jpg"></picture>'
            '<p>They include a 10-gigapixel image of the center of the Milky Way and a “billion-pixel image” of the Carina Nebula '
            'Complex.</p></article></body></html>')
    summary = parse_article(html, "https://www.theverge.com/science/1051726/nasa-roman-space-telescope-photos")["summary"]
    for chrome in ("Bonifield", "Laptop Mag", "11:46 PM", "Link Share Gift", "﻿"):
        assert chrome not in summary, chrome
    assert summary.startswith("The telescope’s first batch of images")
    assert summary.count("The telescope’s first batch of images") == 1
    assert "NASA released the first seven images" in summary and "Carina Nebula Complex." in summary


def test_render_636_one_street_racing_death_is_one_story():
    """Dec 7, render 636: NBC 5's "Teen killed in suspected Fort Worth street racing crash days before 20th birthday" was drafted
    for 7:00 pm after FOX 4's (Dec 6, 12:25 pm) and CBS's (10:27 pm) write-ups of the same Liberty Way death had both gone out."""
    from ftworthtv.filters import same_rare_fatal_incident
    fox = "Spectator watching street race killed in North Fort Worth hit-and-run crash"
    cbs = "Pedestrian killed in street racing incident, Fort Worth police say"
    nbc = "Teen killed in suspected Fort Worth street racing crash days before 20th birthday"
    assert same_rare_fatal_incident(cbs, "", fox)              # Dec 6: the second post of the death
    assert same_rare_fatal_incident(nbc, "", cbs) and same_rare_fatal_incident(nbc, "", fox)
    assert same_rare_fatal_incident("Fort Worth family mourns teen killed in street racing incident", "", cbs)
    # an arrest, a charge or a name in the headline is news; another city, no death or another kind of incident is another story
    for title in ("Driver arrested in Fort Worth street racing crash that killed teen",
                  "Fort Worth street racer charged in death of 19-year-old pedestrian",
                  "Arlington street racing crash leaves 1 dead",
                  "Fort Worth police crack down on street racing after weekend takeover",
                  "Teen killed in Fort Worth crash days before 20th birthday",
                  "Wrong-way driver killed in Fort Worth crash"):
        assert not same_rare_fatal_incident(title, "", cbs), title
    assert same_rare_fatal_incident("2 dead in wrong-way crash on I-35W in Fort Worth",
                                    "", "Wrong-way driver causes deadly crash on Fort Worth highway")
    assert same_rare_fatal_incident("Fort Worth murder-suicide leaves 2 dead, police say", "",
                                    "Police: 2 found dead in apparent murder-suicide in Fort Worth home")


def test_render_637_a_headline_that_presents_pictures_takes_one_of_them(settings, now, tmp_path, monkeypatch):
    """Dec 7, render 637: The Verge's "Here are the first photos from NASA's new Roman Space Telescope" drew NASA's 2025 photo
    of the telescope standing in Goddard's clean room (entity:nasa). Under "Here are the first photos" the picture reads as one
    of them. A headline that presents pictures takes one of those pictures, taken in the days around the story, or none; a
    national story with none is not a text card, so it is not posted."""
    import ftworthtv.images as images
    from PIL import Image
    from ftworthtv.images.providers import PhotoCandidate
    from ftworthtv.images.subject import presents_pictures
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Here are the first photos from NASA’s new Roman Space Telescope"
    for t in (title, "Here are the first photos from NASA's new Roman Space Telescope",
              "First images from NASA's Roman Space Telescope capture the universe like never before",
              "2027 BRIT Awards Trophy Designed by ‘One of Britain’s Greatest Living Artists’: See Photos",
              "Olivia Rodrigo, RAYE, Hilary Duff Headline Jingle Ball 2026: See the Best Pics",
              "Photos: A deluge of rain triggers flooding and mudslides in Southern California",
              "PHOTOS: Thousands line Main Street for the Fort Worth Parade of Lights",
              "Photos show damage after storms tear through Haltom City",
              "New images from NASA's Juno show Jupiter's south pole", "Webb telescope's first images",
              "See the first-ever images of a black hole's shadow", "Drone footage shows flooding along the Trinity River"):
        assert presents_pictures(t), t
    for t in ("Apple’s Top Podcasts Of 2026: ‘Crime Junkie’ Topples Joe Rogan While Paige DeSorbo & Hannah Berner’s ‘Giggly Squad’ "
              "Takes Video Show Crown", "NASA's Roman Space Telescope launches to study dark energy",
              "Here's where to see Christmas lights in Fort Worth", "Here's how to see the Geminid meteor shower this week",
              "Fort Worth photographer opens a gallery in the Near Southside", "Police release photos of suspects in Arlington robbery",
              "Here's what to know about the Fort Worth bond election", "Amon Carter Museum opens photography exhibit",
              "First look at the new Dickies Arena concourse", "Here are the council members' views on the stadium deal"):
        assert not presents_pictures(t), t
    assert not presents_pictures(title, "video")          # a video link carries its own frame
    # the post itself: the planner is offered the clean-room file and must not take it, nor any older file
    still = tmp_path / "roman.jpg"
    Image.new("RGB", (1200, 800), (200, 200, 210)).save(still)
    roman = PhotoCandidate(id="commons:roman", url="https://upload.wikimedia.org/roman.jpg", credit="Photo: NASA/Jolearra Tshiteya",
                           license="wikimedia-cc", provider="wikimedia", title="File:Over the course of several hours, technicians "
                           "meticulously connected the inner and outer segments of NASA’s Nancy Grace Roman Space Telescope.jpg",
                           source_url="https://commons.wikimedia.org/wiki/File:Roman_Space_Telescope_completed.jpg", width=1200, height=800)
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda queries, *a, **k: calls.append((queries, k.get("taken_after"))) or roman)
    monkeypatch.setattr(images, "_download", lambda url, dest, headers=None: still)
    settings.offline = False
    body = ("The Milky Way in 10 billion pixels. The telescope’s first batch of images show distant stars, galaxies, nebulas, and "
            "the center of the Milky Way. NASA released the first seven images from the Nancy Grace Roman Space Telescope that "
            "launched in August to study exoplanets, dark matter, and dark energy.")
    story = Story(id="verge", source="The Verge", source_kind="rss", title=title, summary=body,
                  url="https://www.theverge.com/science/1051726/nasa-roman-space-telescope-photos", published=now - timedelta(minutes=30),
                  category_hint="other", extra={"scope": "national"})
    story.category = "other"
    copy, writer = write_copy(story, settings, now)
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset.provider in ("card", "placeholder") and asset.photo_id != "commons:roman", asset
    assert all(after for _, after in calls), calls       # only pictures taken in the days around the story were looked for


def test_render_639_a_state_bill_is_the_legislatures_news(settings, now):
    """Dec 7, render 639: KVUE's "Could Texas ban new toll roads? New bill aims to make existing toll roads free once paid off"
    was filed as traffic for its toll roads and dropped as "other-metro traffic, not statewide" (CBS's new Texas law on alcohol
    ID scans and KHOU's lottery and college-betting bills went the same way as traffic, events and food); KXAN's "Texas Blue
    Alert" stories were dropped as Austin's crime; KVUE's "Central Texas holiday gift drives ..." was dropped as a shopping
    guide."""
    from ftworthtv.filters import filter_stories, infer_category, shopping_guide, state_legislation, statewide
    from ftworthtv.state import State
    for t in ("Could Texas ban new toll roads? New bill aims to make existing toll roads free once paid off",
              "Mother of dead teen grateful for new Texas law requiring alcohol ID scans",
              "Powerball, Mega Millions and scratch-offs: What two Texas bills could change",
              "Texas bill could sideline college athletes who bet on their own games",
              "Texas Senate passes property tax bill in Austin", "New law Jan. 1 establishes 5-step booster seat test for kids 15 and under",
              "State lawmakers file bills to repeal Texas' bans on DEI in public schools, higher education"):
        assert state_legislation(t), t
    for t in ("Harris County Sheriff's Office prepares for ICE agreement under new Texas law",
              "Travis County sheriff signs ICE agreement ahead of Texas deadline, calls for law to change",
              "Woman shot, killed by brother-in-law on Texas highway amid impending divorce, docs say",
              "Paxton drops series of high-profile Texas lawsuits after election loss",
              "Texas A&M opens new law school building in downtown Fort Worth", "Texas law enforcement officers honored at ceremony",
              "Fort Worth water bills could rise next year", "Austin police enforce new Texas law on street takeovers",
              "Buffalo Bills beat the Cowboys in overtime"):
        assert not state_legislation(t), t
    toll = Story(id="kvue-toll", source="KVUE Austin", source_kind="rss",
                 title="Could Texas ban new toll roads? New bill aims to make existing toll roads free once paid off",
                 summary=("The bill would stop new toll projects on Texas highway corridors and make each tollway free once its "
                          "debt is paid off. Supporters say drivers stuck in traffic have paid enough."),
                 url="https://www.kvue.com/article/news/politics/texas-toll-roads-bill/269-0d5f1c8e", published=now - timedelta(hours=1))
    assert infer_category(toll) == "politics"            # the toll roads it regulates made it traffic
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    kept, dropped = filter_stories([toll], settings, State(settings.state_path), now)
    assert kept and not dropped, dropped                 # was "other-metro traffic, not statewide"
    # a Blue Alert goes to the whole state, like an Amber Alert
    blue = Story(id="kxan-blue", source="KXAN Austin", source_kind="rss",
                 title="Texas Blue Alert: Man sought after injuring law enforcement officer",
                 summary="DPS issued the Blue Alert after a suspect shot a deputy during a traffic stop, the sheriff's office said.",
                 url="https://www.kxan.com/news/texas/texas-blue-alert-man-sought/", published=now - timedelta(hours=1))
    assert infer_category(blue) == "crime" and statewide(blue)
    kept, dropped = filter_stories([blue], settings, State(settings.state_path), now)
    assert kept and not dropped, dropped                 # was "other-metro crime, not statewide"
    # a gift drive is a charity drive, not a shopping guide
    assert not shopping_guide("Central Texas holiday gift drives work to ensure teens aren't overlooked")
    assert shopping_guide("The Verge’s 2026 holiday gift guide") and shopping_guide("The Ultimate Hollywood Holiday Gift Guide")
    assert shopping_guide("This 62-Movie Disney Blu-ray Collection Is the Ultimate Holiday Gift for Disney Lovers")
    drive = Story(id="gift", source="Fort Worth Report", source_kind="rss",
                  title="Tarrant County holiday gift drives work to ensure teens aren't overlooked",
                  summary="Gift drives across Tarrant County are asking donors to remember teenagers.", url="https://x/gift", published=now)
    assert infer_category(drive) == "community"


def test_render_671_a_bill_that_seeks_is_the_legislatures_news(now):
    """Dec 8, render 671: the Fort Worth Report's "Bill seeks to shut off water projects 50 years in planning, including Marvin
    Nichols" (House Bill 1328) was filed as business for the Texas Water Development Board in its lead and held by the day's
    business cap, with politics at two of three."""
    from ftworthtv.filters import infer_category, state_legislation
    title = "Bill seeks to shut off water projects 50 years in planning, including Marvin Nichols"
    nichols = Story(id="fwr-nichols", source="Fort Worth Report", source_kind="rss", title=title,
                    summary=("An incoming East Texas legislator has filed a bill that would scrap proposed state reservoir projects "
                             "that have been part of water planning for five decades but have yet to see construction, potentially "
                             "removing the Marvin Nichols Reservoir as an option for North Texas. State Rep.-elect Chris Spencer, "
                             "R-District 1, filed House Bill 1328 on Dec. 2, with the goal of removing the Marvin Nichols Reservoir "
                             "from planning. If passed, the bill would require the Texas Water Development Board — the state "
                             "agency responsible for future water needs — to remove a site’s eligibility as a reservoir if "
                             "construction on a proposed water supply project has not begun 50 years after its initial inclusion "
                             "in planning."),
                    url=("https://fortworthreport.org/2026/12/08/"
                         "bill-seeks-to-shut-off-water-projects-50-years-in-planning-including-marvin-nichols/"),
                    published=now - timedelta(minutes=20))
    assert state_legislation(title)
    assert infer_category(nichols) == "politics"         # was business, for the Water Development Board
    for t in ("Bill aims to cap property appraisals for homesteads", "New legislation targets catalytic converter thefts",
              "Bill proposes later start times for Texas high schools"):
        assert state_legislation(t), t
    for t in ("Bills aim to clinch the AFC East against the Jets", "Bill Self targets a return to the bench this week",
              "Fort Worth water bill seekers line up at City Hall", "Your electric bill would rise under Oncor's rate request"):
        assert not state_legislation(t), t


TOLL_SUMMARY = ("The bill would also tighten rules to restrict toll projects on all or part of a nontolled highway. . AUSTIN, Texas — "
                "A new bill filed ahead of the upcoming Texas legislative session would ban new toll road projects across the state and "
                "require existing toll roads to become free once they are paid off. Senate Bill 437, filed by Republican State Sen. Bob "
                "Hall, would also tighten restrictions on converting existing free highway lanes into toll facilities. Under the "
                "proposal, all or part of a nontolled highway could not be converted into a toll road. That could affect projects like "
                "the MoPac Express Lane in Austin, which added a toll lane while keeping the highway's existing number of free lanes. "
                "The proposal comes as drivers across Central Texas have mixed opinions about toll roads and how they should be "
                "funded. Some drivers say toll roads provide a convenient way to avoid traffic and…")


def test_render_640_a_dek_ahead_of_the_dateline_that_the_article_repeats_goes(settings, now):
    """Dec 7, render 640: KVUE's dek sat ahead of the article's dateline and borrowed its words ("all or part of a nontolled
    highway"); the caption carried it as "... highway.." after the lede, and then said "would also tighten" a second time with
    the Senate Bill 437 sentence. The caption was fixed by hand: the lede and the bill's sentence, without the dek."""
    title = "Could Texas ban new toll roads? New bill aims to make existing toll roads free once paid off"
    story = Story(id="kvue-toll", source="KVUE Austin", source_kind="rss", title=title, summary=TOLL_SUMMARY,
                  url="https://www.kvue.com/article/news/politics/texas-legislature/texas-toll-road-ban-bill-proposal/269-288f6620",
                  published=now - timedelta(hours=1), extra={"scope": "texas"})
    caption = template_copy(story, settings, now).caption
    assert caption.startswith("A new bill filed ahead of the upcoming Texas legislative session would ban new toll road projects"), caption
    assert "Senate Bill 437, filed by Republican State Sen. Bob Hall" in caption
    assert "tighten rules to restrict toll projects" not in caption and ".." not in caption, caption
    # the same dek with no dateline after it is the article's own first sentence: it stays (and loses the stray full stop)
    plain = _sentences(TOLL_SUMMARY.replace("AUSTIN, Texas — ", ""), max_n=3, title=title)
    assert any(s.startswith("The bill would also tighten rules") and s.endswith("highway.") for s in plain), plain
    # a dek ahead of the dateline that the article never says again stays too
    fresh = ("Drivers on the Chisholm Trail Parkway would pay nothing once its bonds are retired. . AUSTIN, Texas — A new bill filed "
             "ahead of the upcoming Texas legislative session would ban new toll road projects across the state. Senate Bill 437 "
             "was filed by Republican State Sen. Bob Hall on Monday, his office said. Lawmakers meet in January.")
    kept = _sentences(fresh, max_n=3, title=title)
    assert kept and kept[0].startswith(("Drivers on the Chisholm Trail Parkway", "A new bill")), kept
    assert any(s.startswith("Drivers on the Chisholm Trail Parkway") for s in kept), kept
    # an ellipsis keeps its three dots
    assert _sentences("The mayor said the plan... would cost the city about $5 million over two years, officials said Monday.",
                      max_n=2) == ["The mayor said the plan... would cost the city about $5 million over two years, officials said Monday."]


def test_render_640_a_game_preview_from_the_betting_desk_is_not_news(settings, now):
    """Dec 7, render 640: CBS Sports' "Seahawks vs. Cowboys on 'MNF': Who will come out on top as Seattle, Dallas aim to bounce
    back" was drafted for 9:20 p.m., two hours after the kickoff it previewed, with a photo of the Seahawks' Super Bowl parade.
    Its headline asked the prediction desk's question and its address named the desk ("how-to-watch-odds-preview-prediction")."""
    from ftworthtv.filters import betting_promo, filter_stories
    from ftworthtv.state import State
    url = "https://www.cbssports.com/nfl/news/seahawks-vs-cowboys-how-to-watch-odds-preview-prediction/"
    title = "Seahawks vs. Cowboys on 'MNF': Who will come out on top as Seattle, Dallas aim to bounce back"
    summary = ("In the Week 13 edition of \"Monday Night Football,\" the defending Super Bowl champion Seattle Seahawks play host to "
               "the Dallas Cowboys.")
    assert betting_promo(title, summary, url)
    assert betting_promo("Seahawks vs. Cowboys on 'MNF'", summary, url)                      # the address alone
    assert betting_promo(title, summary, "https://www.cbssports.com/nfl/news/seahawks-cowboys-mnf/")   # the headline alone
    for t, u in (("Cowboys beat Seahawks 27-20 on 'Monday Night Football'", "https://www.cbssports.com/nfl/news/cowboys-beat-seahawks-mnf-takeaways/"),
                 ("Against all odds: Fort Worth teen finishes marathon", "https://www.nbcdfw.com/news/local/against-all-odds-fort-worth-teen/3999/"),
                 ("Cowboys trade two draft picks for edge rusher", "https://www.dallasnews.com/sports/cowboys/2026/12/07/cowboys-trade-draft-picks/"),
                 ("Who will be Fort Worth's next mayor? Candidates line up", "https://fortworthreport.org/2026/12/07/fort-worth-mayor-race/")):
        assert not betting_promo(t, "", u), t
    game = Story(id="cbs-mnf", source="CBS Sports", source_kind="rss", title=title, summary=summary, url=url,
                 published=now - timedelta(hours=1), category_hint="sports")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    kept, dropped = filter_stories([game], settings, State(settings.state_path), now)
    assert not kept and dropped and "betting" in dropped[0][1], (kept, dropped)


def test_render_641_a_movie_is_culture_whether_or_not_it_says_film(settings, now):
    """Dec 7, render 641: Deadline's "Chris Hemsworth Teases "Pivotal" Speech In 'Avengers: Doomsday' Was "Written The Day
    Before" It Was Filmed" was filed as other and drafted for 9:30 pm, past the day's culture cap of two, which had held IGN's
    Avengers story an hour earlier for its "... in the Film'". The session skipped it: a press-tour tease for a film."""
    from ftworthtv.filters import infer_category
    summary = ("Chris Hemsworth is teasing a \"pivotal\" speech his character, Thor, delivers in Avengers: Doomsday. In a new "
               "interview, the actor said the moment was inspired by a conversation he had with co-director Joe Russo and “was "
               "written the day before” it was filmed.")
    for title, text in (("Chris Hemsworth Teases “Pivotal” Speech In ‘Avengers: Doomsday’ Was “Written The Day Before” It Was Filmed", summary),
                        ("Marvel Releases Full Clip Showing Steve Rogers and Thor Reuniting in Avengers: Doomsday", ""),
                        ("Marvel Boss Kevin Feige Says AI Wasn't Used in Avengers: Doomsday, but It Could Be Used in the Future", ""),
                        ("Pedro Pascal joins the cast of the next Star Wars movie", ""),
                        ("Fort Worth actress lands lead role in Hollywood sequel", "")):
        story = Story(id="m", source="Deadline", source_kind="rss", title=title, summary=text, url="https://deadline.com/2026/12/x/",
                      published=now - timedelta(hours=1), extra={"scope": "national", "national": True})
        assert infer_category(story) == "culture", title
    # the words stay out of other beats' news
    for title, text, cat in (("Fort Worth police arrest man after downtown shooting", "Officers said the suspect fled on foot.", "crime"),
                             ("Fort Worth City Council approves budget for new library", "The council voted 8-1 on Tuesday.", "politics")):
        story = Story(id="n", source="NBC 5 DFW", source_kind="rss", title=title, summary=text, url="https://x/y",
                      published=now - timedelta(hours=1))
        assert infer_category(story) == cat, title


def test_render_645_a_school_named_as_where_a_crime_happened_is_not_the_picture(settings, now, tmp_path, monkeypatch):
    """Dec 8, render 645: CBS News Texas's "Dallas man freed after 30+ years in prison for wrongful murder conviction" was
    drafted with a Dell City ISD school bus: its body said the 1991 victim was stabbed "while walking near H. Grady Spruce
    High School in Dallas", and "high school" chose the school-bus topic once the jail and the police beat were ruled out.
    A school named as the place something happened is where, not what: a crime, a crash or a fire takes the school-bus or
    schools topic only when its headline is about a school, its students, its staff or its buses."""
    import ftworthtv.images as images
    from ftworthtv.images.library import topics_for
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Dallas man freed after 30+ years in prison for wrongful murder conviction"
    summary = ("A Dallas man who spent over 30 years in prison for a murder that prosecutors now admit he didn't commit is finally "
               "free. Jesse Eldridge always said he wasn't responsible for the 1991 murder he was convicted of. In 1991, 53-year-old "
               "Keow Gove was stabbed to death while walking near H. Grady Spruce High School in Dallas. Eldridge was convicted of "
               "her murder and sentenced to life in prison, mostly because of his brother's testimony.")
    for cat in ("crime", "breaking"):
        got = topics_for(f"{title} {summary}".lower(), cat, "dfw", title=title)
        assert not {"school-bus", "schools"} & set(got), (cat, got)
    t = "Fort Worth police investigate shooting near Polytechnic High School"
    assert "school-bus" in topics_for(f"{t} officers said".lower(), "crime", "local", title=t)   # the headline names the school
    t = "Wreck on Loop 820 sends two to hospital"
    body = "The crash happened near Haltom High School during the morning commute."
    assert not {"school-bus", "schools"} & set(topics_for(f"{t} {body}".lower(), "traffic", "local", title=t))
    t = "School bus carrying Keller ISD students crashes on I-35W"
    assert "school-bus" in topics_for(f"{t} no one was hurt".lower(), "traffic", "local", title=t)
    t = "Fort Worth ISD names new superintendent"
    assert "school-bus" in topics_for(f"{t} the school board voted".lower(), "community", "local", title=t)   # not a happening
    # end to end: no school bus; the post is a text card (crime takes one)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    settings.offline = False
    story = Story(id="eldridge", source="CBS News Texas", source_kind="rss", title=title, summary=summary,
                  url="https://www.cbsnews.com/texas/news/dallas-man-free-30-years-prison-wrongful-murder-conviction-12-07-26/",
                  published=now - timedelta(hours=5), category_hint="crime")
    story.category = "crime"
    copy, writer = write_copy(story, settings, now)
    copy = copy.model_copy(update={"category": "crime"})
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset.provider in ("card", "placeholder") and "school" not in (asset.subject or ""), (asset.provider, asset.subject)


MACHINEGUN_SUMMARY = (
    "Daylen Nixon is accused of possessing a Glock converted to fire automatically, found during an Oct. 30 stop at a Dallas "
    "apartment complex. DALLAS — A federal grand jury in Dallas has indicted an alleged gang member on federal 'machine gun' "
    "charges as part of Operation Deep Cover case. According to a release from the U.S. Attorney's Office for the Northern "
    "District of Texas, alleged member of 8block, a criminal street gang. Daylen Demond Nixon was charged with one count of "
    "possession of a machine gun following a criminal complaint in November. Officials say on October 30, Dallas Police "
    "surveilled Terrance at the Southern Oaks apartment complex, which they say the city of Dallas has designated as a "
    "high-crime area.")


def test_render_646_an_attribution_with_no_one_named_and_nothing_said_is_not_a_sentence(settings, now):
    """Dec 8, render 646: KENS 5's "Alleged gang member indicted on federal 'machinegun' charge in Dallas" was drafted with
    "According to a release from the U.S. Attorney's Office for the Northern District of Texas, alleged member of 8block, a
    criminal street gang." in its caption: the release's description of the man, whose name had gone on to the next sentence,
    with no verb. The draft was skipped. A sentence that says who said it and then only describes someone is no sentence."""
    title = "Alleged gang member indicted on federal 'machinegun' charge in Dallas"
    story = Story(id="kens-8block", source="KENS 5 San Antonio", source_kind="rss", title=title, summary=MACHINEGUN_SUMMARY,
                  url="https://www.kens5.com/article/news/local/texas/alleged-gang-member-indicted-federal-machinegun-charge-dallas/"
                      "287-789ee477-7b26-4d17-ba3f-aea7f3d64c1a",
                  published=now - timedelta(hours=3), extra={"scope": "dfw"})
    caption = template_copy(story, settings, now).caption
    assert "alleged member of 8block, a criminal street gang." not in caption, caption
    assert "Daylen Demond Nixon was charged with one count of possession of a machine gun" in caption, caption
    from ftworthtv.writer import _bare_attribution
    for fragment in ("According to a release from the U.S. Attorney's Office for the Northern District of Texas, alleged member "
                     "of 8block, a criminal street gang.", "Per police, a known associate of the Crips gang.",
                     "According to the sheriff's office, former owner of the Lake Worth bait shop."):
        assert _bare_attribution(fragment), fragment
    # an attribution followed by a clause keeps its sentence, a role named in it included
    for sentence in ("According to police, a member of the gang was arrested Friday.",
                     "According to the release, Nixon is an alleged member of 8block, a criminal street gang.",
                     "According to officials, members of the gang face federal charges.",
                     "According to police, the man ran from officers.",
                     "According to the city, residents of the Fairmount neighborhood packed the meeting.",
                     "According to the district, the head of security resigned.",
                     "Members of 8block, a criminal street gang, were indicted."):
        assert not _bare_attribution(sentence), sentence


def test_render_647_one_derailment_in_one_city_is_one_story():
    """Dec 8, render 647: two WFAA videos of one Saginaw derailment two hours apart share the city and the derailment and
    nothing else. A rare incident (a derailment, a sinkhole, a gas explosion, a chemical leak, a collapse) in one city is
    told once in 48 hours unless the newer headline reports something new."""
    from ftworthtv.filters import same_rare_incident
    posted = "Train derails in Saginaw overnight"
    assert same_rare_incident("Several train cars derailed in Saginaw along Business 287. Crews are working to upright the cars…",
                              "", posted)
    assert same_rare_incident("Crews clean up after Saginaw train derailment", "", posted)
    assert same_rare_incident("Sinkhole swallows part of Arlington street", "", "Large sinkhole opens on Arlington road")
    assert same_rare_incident("Gas explosion rocks Fort Worth neighborhood", "", "Fort Worth homes evacuated after gas explosion")
    # another city, another kind of incident, a new fact or a second incident is another story
    for title in ("Train derails in Haltom City overnight",
                  "Two hurt in Saginaw train derailment",
                  "Business 287 reopens in Saginaw after train derailment",
                  "Cause of Saginaw train derailment released",
                  "Another train derails in Saginaw",
                  "Saginaw police investigate string of car break-ins",
                  "Saginaw approves new rail quiet zone"):
        assert not same_rare_incident(title, "", posted), title
    assert not same_rare_incident("Cowboys collapse in fourth quarter in Seattle", "", "Parking garage collapses in Fort Worth")


STARS_SPREE_SUMMARY = (
    "Dallas Stars players traded their hockey sticks for shopping carts Monday, helping children facing life-threatening medical "
    "conditions pick out Christmas presents during a special shopping spree in Dallas. Christmas came a little early for several "
    "North Texas families Monday, thanks to some familiar faces from the ice. Dallas Stars players, including Wyatt Johnston, "
    "Jamie Benn, Tyler Seguin and Jake Oettinger, joined the Dallas Stars Foundation and nonprofit HopeKids for a holiday shopping "
    "spree at The Toy Maven in Dallas' Preston Hollow neighborhood.")


def test_render_648_a_teams_shopping_spree_for_sick_children_is_not_its_arena(settings, now, tmp_path, monkeypatch):
    """Dec 8, render 648: NBC 5's "Dallas Stars bring holiday cheer to North Texas children facing serious illnesses" (players
    at a HopeKids shopping spree in a Preston Hollow toy store) was drafted with the Stars' ice at the American Airlines Center
    on a game night (BullDawg2021, CC BY 4.0); skipped. The Stars' ice was not among the stadium topics that stand for games
    only, and a shopping spree, a nonprofit and children facing serious illnesses were not among the words that say a team
    is off the field. A team's visit, spree or hospital day takes a picture of it or none."""
    import ftworthtv.images as images
    from ftworthtv.images.library import STADIUM_TOPICS, drop_stadiums_off_the_field, off_the_field_title
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Dallas Stars bring holiday cheer to North Texas children facing serious illnesses"
    assert "stars-ice" in STADIUM_TOPICS
    assert drop_stadiums_off_the_field(["stars-ice", "aac"], f"{title} {STARS_SPREE_SUMMARY}") == []
    assert off_the_field_title(title)
    for t in ("Cowboys players visit patients at Cook Children's", "Rangers make hospital visits before Christmas",
              "Mavericks team up with nonprofit to rebuild a court in south Dallas", "Stars host shopping spree for HopeKids families"):
        assert off_the_field_title(t), t
    # the games keep their ice and their stadiums
    for t, body in (("Stars beat Flames 4-3 in overtime at American Airlines Center", "Wyatt Johnston scored the winner."),
                    ("Cowboys host Eagles at AT&T Stadium on Sunday night", "Kickoff is at 7:20 p.m."),
                    ("Rangers' foundation of young arms carries them past Houston", "The rotation held the Astros to two runs.")):
        assert drop_stadiums_off_the_field(["stars-ice", "att-stadium", "globe-life-field"], f"{t} {body}"), t
        assert not off_the_field_title(t), t
    # end to end: no arena; a community story with no picture of its happening is not posted (no text card for community)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    settings.offline = False
    story = Story(id="stars-spree", source="NBC 5 DFW", source_kind="rss", title=title, summary=STARS_SPREE_SUMMARY,
                  url="https://www.nbcdfw.com/news/sports/stars-central/dallas-stars-bring-holiday-cheer-to-north-texas-children-facing-serious-illnesses/4115402/",
                  published=now - timedelta(hours=14), category_hint="community", extra={"scope": "dfw"})
    story.category = "community"
    copy, writer = write_copy(story, settings, now)
    copy = copy.model_copy(update={"category": "community"})
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset.provider in ("card", "placeholder") and "stars" not in (asset.subject or ""), (asset.provider, asset.subject)


def test_render_658_a_ranks_number_sign_stays_on_the_card_as_no(settings):
    """Dec 8, render 658: the City of Arlington's "Arlington Ranked #1 in 2026 National Night Out Awards" was drafted for the
    card as "Arlington Ranked 1 in 2026 National Night Out Awards": the headline lost every "#"."""
    from ftworthtv.writer import write_copy
    st = Story(id="152bead8e85213b0", source="City of Arlington", source_kind="rss",
               url="https://www.arlingtontx.gov/News-Articles/2026/December/Arlington-Ranked-1-in-2026-National-Night-Out-Awards",
               published=datetime.now(timezone.utc), title="Arlington Ranked #1 in 2026 National Night Out Awards",
               summary="The National Association of Town Watch recently announced that Arlington earned first place in its 2026 "
                       "National Night Out Awards program, which recognizes communities for outstanding participation and "
                       "engagement during the annual event.")
    st.category = "community"
    copy, _ = write_copy(st, settings, datetime.now(timezone.utc), force_template=True)
    assert copy.headline == "Arlington Ranked No. 1 in 2026 National Night Out Awards"


def test_headline_marks_say_a_rank_and_drop_tags():
    from ftworthtv.writer import headline_marks
    assert headline_marks("#11 Texas Tech rolls past TCU") == "No. 11 Texas Tech rolls past TCU"
    assert headline_marks("No. 22 Arizona edges TCU") == "No. 22 Arizona edges TCU"
    assert headline_marks("#TCU fans pack @DickiesArena") == "TCU fans pack DickiesArena"


def _waymo_files():
    from ftworthtv.images.providers import PhotoCandidate
    munich = PhotoCandidate(id="commons-1", url="https://upload.wikimedia.org/a.jpg", credit="Photo: H-stt via Wikimedia Commons (CC BY-SA 4.0)",
                            license="wikimedia-cc", provider="wikimedia",
                            source_url="https://commons.wikimedia.org/wiki/File:Waymo_muc_20261030_152229.jpg", width=4000, height=3000,
                            alt="Waymo test and surveying car in Munich, Germany", title="Waymo muc 20261030 152229",
                            taken="2026-10-30T15:22:29", places="Self-published work|2026 in Munich|Jaguar I-Pace (Waymo)")
    phoenix = PhotoCandidate(id="commons-2", url="https://upload.wikimedia.org/b.jpg", credit="Photo: A. Driver via Wikimedia Commons (CC BY 4.0)",
                             license="wikimedia-cc", provider="wikimedia",
                             source_url="https://commons.wikimedia.org/wiki/File:Waymo_robotaxi_in_Phoenix_2026.jpg", width=4000,
                             height=3000, alt="A Waymo robotaxi in Phoenix, Arizona", title="Waymo robotaxi in Phoenix 2026",
                             taken="2026-06-01T10:00:00", places="Waymo|Jaguar I-Pace (Waymo)|Transport in Phoenix, Arizona")
    return munich, phoenix


def test_render_658_a_companys_car_abroad_is_not_the_picture_of_its_dallas_service(settings, monkeypatch):
    """Dec 8, render 658: WFAA's "Waymo expands service area in Dallas" was drafted with "Waymo muc 20261030 152229.jpg", "Waymo
    test and surveying car in Munich, Germany", German plates on the bumper."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import abroad_matters, find_photo
    munich, phoenix = _waymo_files()
    monkeypatch.setattr(providers, "_search_each", lambda q, s: [[munich, phoenix]])
    story = ("Waymo expands service area in Dallas The autonomous taxi company announced that 35 square miles are being added to "
             "the Waymo service area in Dallas.")
    got = find_photo(["fresh:Waymo"], settings, None, fallback=False, story_text=story, headline="Waymo expands service area in Dallas",
                     at_home=abroad_matters("entity:waymo", "dfw"))
    assert got is phoenix


def test_a_scene_abroad_counts_only_for_a_company_in_a_story_set_here():
    from ftworthtv.images.providers import abroad_matters, set_abroad
    munich, phoenix = _waymo_files()
    dallas = "Waymo expands service area in Dallas"
    assert set_abroad(munich, dallas) and not set_abroad(phoenix, dallas)
    assert not set_abroad(munich, "Waymo begins testing its robotaxis in Munich, Germany")     # the story is there
    assert abroad_matters("entity:waymo", "dfw") and abroad_matters("entity:american airlines", "local")
    assert not abroad_matters("entity:greg abbott", "texas")          # a person is the same person on a visit abroad
    assert not abroad_matters("entity:waymo", "national")             # a national story is not set here
    assert not abroad_matters("beat:capitol", "texas")                # stand-ins have their own check (placed_elsewhere)


def test_render_659_the_outlets_teaser_after_the_headline_is_cut_from_the_card(settings):
    """Dec 8, render 659: WFAA's "North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote." went on
    the card whole, with a teaser that points at WFAA's article, which the post does not carry."""
    from ftworthtv.writer import write_copy
    st = Story(id="07eea7ad25d9bee5", source="WFAA Sports", source_kind="rss",
               url="https://www.wfaa.com/article/sports/2026-mascot-awards-vote/287-a3ad8af9-c9e8-4b4b-8ebe-158db78b80c9",
               published=datetime.now(timezone.utc),
               title="North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote.",
               summary="North Texas mascots, including Biscuit the Bulldog and Buzzy the Hornet, vie for top honors in the 2026 "
                       "Mascot Awards. Fans can vote online through Dec. 20.")
    st.category = "sports"
    copy, _ = write_copy(st, settings, datetime.now(timezone.utc), force_template=True)
    assert copy.headline == "North Texas mascots up for multiple honors in 2026 Mascot Awards"


def test_drop_headline_teaser_keeps_a_headlines_own_news():
    from ftworthtv.writer import drop_headline_teaser
    assert drop_headline_teaser("Freeze warning issued for North Texas Tuesday through Wednesday. Here’s what to know") == (
        "Freeze warning issued for North Texas Tuesday through Wednesday")
    assert drop_headline_teaser("MLB officially enters lockout: What to know") == "MLB officially enters lockout"
    # a question keeps the teaser that answers it, a colon tail with more is the news, a short label keeps its tail
    assert drop_headline_teaser("Flying out of DFW for Thanksgiving? Here's what to know") == (
        "Flying out of DFW for Thanksgiving? Here's what to know")
    t = "2026 Concacaf W Championship: What to know, how to watch as USWNT aim to punch ticket to World Cup"
    assert drop_headline_teaser(t) == t
    assert drop_headline_teaser("Holiday trash schedule. Here's what to know") == "Holiday trash schedule. Here's what to know"
    assert drop_headline_teaser("Fort Worth council approves budget") == "Fort Worth council approves budget"


def _tarnok_files():
    from ftworthtv.images.providers import PhotoCandidate
    mural = PhotoCandidate(id="commons-190555941", url="https://upload.wikimedia.org/c.jpg",
                           credit="Photo: Globetrotter19 via Wikimedia Commons (CC BY-SA 4.0)", license="wikimedia-cc", provider="wikimedia",
                           source_url="https://commons.wikimedia.org/wiki/File:Bahnhof,_L%C3%A4rmschutzwand_SO,_Star_Wars,_2026_T%C3%A1rnok.jpg",
                           width=4000, height=3000,
                           alt="noise barrier with murals by the members of the TCH Art Association of Tárnok. Mural related to Star War film",
                           title="Bahnhof, Lärmschutzwand SO, Star Wars, 2026 Tárnok", taken="2026-04-12T10:00:00",
                           places="Street art of Star Wars|Noise barriers of Tárnok railway station - murals|April 2026 Hungary photographs")
    ride = PhotoCandidate(id="commons-2", url="https://upload.wikimedia.org/d.jpg", credit="Photo: A. Visitor via Wikimedia Commons (CC BY 4.0)",
                          license="wikimedia-cc", provider="wikimedia",
                          source_url="https://commons.wikimedia.org/wiki/File:Star_Wars_Galaxy%27s_Edge_Millennium_Falcon_2026.jpg",
                          width=4000, height=3000, alt="The Millennium Falcon at Star Wars: Galaxy's Edge, Disneyland",
                          title="Star Wars Galaxy's Edge Millennium Falcon 2026", taken="2026-05-01T12:00:00",
                          places="Star Wars: Galaxy's Edge (Disneyland)|Millennium Falcon")
    return mural, ride


def test_render_662_a_mural_of_a_subject_is_a_painted_wall_not_the_subject(settings, monkeypatch):
    """Dec 8, render 662: Variety's Star Wars and Magic: The Gathering story was drafted with "Bahnhof, Lärmschutzwand SO, Star
    Wars, 2026 Tárnok.jpg", a fan's mural on a railway noise barrier in Hungary; only its description ("noise barrier with
    murals") and its categories ("Street art of Star Wars") said so."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import find_photo, street_art_photo
    mural, ride = _tarnok_files()
    monkeypatch.setattr(providers, "_search_each", lambda q, s: [[mural, ride]])
    story = ("Star Wars, Magic: The Gathering Set Multiyear Partnership, First Crossover Set to Be Released in 2027 Magic: The "
             "Gathering is going to a galaxy far, far away.")
    got = find_photo(["fresh:Star Wars"], settings, None, fallback=False, story_text=story, headline="Star Wars and Magic: The Gathering")
    assert got is ride
    # a story about the wall takes the wall, and graffiti is a painted wall too
    assert not street_art_photo(mural, "Tárnok unveils a Star Wars mural on its railway noise barrier")
    assert street_art_photo(ride.__class__(**{**ride.__dict__, "places": "Graffiti in Fort Worth"}), "Fort Worth skyline at night")
    assert not street_art_photo(ride, story)


_CBS_FORECAST = ("The weather is right where it should be for this time of year! It's another cool and beautiful day across North "
                 "Texas! Expect mostly sunny skies for the rest of the day and calm winds this evening. Tuesday was cooler than "
                 "average; typically, the high is around 60 degrees this time of year. Wednesday morning will be cool once again, "
                 "with lows in the upper 30s and low 40s. Temperatures will climb in the afternoon into the low 60s.")


def test_render_664_a_forecast_card_that_says_clouds_over_a_caption_that_says_sun_is_held(settings):
    """Dec 8, render 664: CBS News Texas's "Expect more clouds than sunshine across North Texas before temperatures return to 60s
    midweek" was drafted for 3:55 pm as a weather card over its updated forecast, "Expect mostly sunny skies for the rest of the
    day and calm winds this evening.": the card said clouds and the caption said sun."""
    from ftworthtv.checks import caption_problems
    from ftworthtv.writer import write_copy
    st = Story(id="bb5d85c3f6fee1fd", source="CBS News Texas", source_kind="rss",
               url="https://www.cbsnews.com/texas/news/dallas-tx-weather-forecast-today-dec-8-fort-worth-clima-7-day/",
               published=datetime.now(timezone.utc),
               title="Expect more clouds than sunshine across North Texas before temperatures return to 60s midweek",
               summary=_CBS_FORECAST)
    st.category = "weather"
    copy, writer = write_copy(st, settings, datetime.now(timezone.utc), force_template=True)
    assert copy.caption.startswith("Expect mostly sunny skies for the rest of the day")
    assert "the card says clouds where the caption says sun" in caption_problems(copy, st, writer=writer)
    # the same words in a story that is not a forecast are not read as one
    st.category = "community"
    assert "the card says clouds where the caption says sun" not in caption_problems(copy, st, writer=writer)


def test_sky_clash_reads_one_day_and_lets_the_sky_change():
    from ftworthtv.checks import sky_clash
    assert sky_clash("Mostly sunny and mild across North Texas", "Expect mostly cloudy skies today with a few sprinkles.") == (
        "the card says sun where the caption says clouds")
    # a sky that turns, or another day's sky, is no contradiction
    assert not sky_clash("Clouds give way to sunshine across North Texas", "Expect mostly sunny skies this afternoon.")
    assert not sky_clash("Mostly cloudy today", "Clear skies tonight with lows in the 30s.")
    assert not sky_clash("Mostly cloudy Wednesday, warmer by Saturday", "Expect mostly sunny skies for the rest of the day.")
    assert not sky_clash("Overcast and cool across North Texas", "Expect overcast skies and a light breeze.")
    assert not sky_clash("Freeze warning issued for North Texas", "Expect clear skies and lows near 28 degrees.")


def test_render_683_a_search_trend_piece_is_not_news(settings):
    """Dec 9, render 683: WFAA's "How old is Jerry Jones now? Cowboys fans comment on age, health amid viral post-game video"
    went to a sports text card captioned "'Jerry Jones age' became a top Google Trend ...": a piece written for what people
    search reports no event, and the page would spread the health speculation it describes."""
    from ftworthtv.filters import filter_stories, search_trend_piece
    from ftworthtv.state import State
    title = "How old is Jerry Jones now? Cowboys fans comment on age, health amid viral post-game video"
    summary = ("\"Jerry Jones age\" became a top Google Trend in the hours after the Cowboys loss and when his post-game media "
               "gaggle video went viral.")
    assert search_trend_piece(title, summary)
    assert search_trend_piece("How much is Jerry Jones worth? The Cowboys owner's fortune, explained")
    assert search_trend_piece("Jerry Jones net worth: how rich is the Cowboys owner?")
    assert search_trend_piece("Fans react to Jerry Jones' health after viral post-game clip")
    assert search_trend_piece("Jerry Jones trends after post-game clip", "\"Jerry Jones age\" became a top Google Trend Sunday night.")
    # news that names an age, a fan crowd or a search trend after its event stays
    assert not search_trend_piece("Cowboys owner Jerry Jones, 84, says Schottenheimer will return next season")
    assert not search_trend_piece("Fans pack Dickies Arena for TCU's win over Baylor")
    assert not search_trend_piece("How the Rangers rebuilt their bullpen over the winter")
    assert not search_trend_piece("How old is too old to trick-or-treat? Fort Worth parents weigh in")
    assert not search_trend_piece("Tornado damages homes in north Fort Worth",
                                  "A tornado touched down in north Fort Worth early Tuesday. \"Fort Worth tornado\" became the top "
                                  "Google search trend in Texas within the hour.")
    now = datetime(2026, 12, 9, 14, 12, tzinfo=timezone.utc)
    story = Story(id="f6764ea5ed6e30ee", source="WFAA Sports", source_kind="rss", title=title, summary=summary,
                  url="https://www.wfaa.com/article/sports/nfl/cowboys/jerry-jones-age-dallas-cowboys/287-d2df6e99-e4f6-4689-aead-3106e33f6550",
                  extra={"scope": "local", "feed_tags": ["cowboys", "sports", "local-sports", "nfl"]},
                  published=now - timedelta(minutes=12))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept
    assert [r for _, r in dropped] == ["a search-trend piece (a person's age or fortune, fans' comments on their health), not news"], dropped


def test_render_684_a_citys_taxpayers_and_public_subsidies_are_its_government(settings):
    """Dec 9, render 684: NBC 5's "Dallas taxpayers could be on hook for nearly $2B under Mavs arena deal: economists" (what the
    City of Dallas's arena subsidy may cost its taxpayers) was drafted as a sports text card. A city's taxpayers and its public
    subsidies are its government's business; the deal itself, which names neither, stays."""
    from ftworthtv.filters import another_dfw_citys_government, filter_stories
    from ftworthtv.state import State
    title = "Dallas taxpayers could be on hook for nearly $2B under Mavs arena deal: economists"
    assert another_dfw_citys_government(title)
    assert another_dfw_citys_government("Plano weighs public subsidies for a new Stars arena")
    assert another_dfw_citys_government("Frisco taxpayer-funded PGA campus draws scrutiny")
    # the deal itself, our cities' taxpayers and the state's stay
    assert not another_dfw_citys_government("Dallas advances $3.2 billion Mavericks arena deal downtown")
    assert not another_dfw_citys_government("Fort Worth taxpayers could save $40M under new bond plan")
    assert not another_dfw_citys_government("Arlington taxpayers to cover Texas Live! expansion")
    assert not another_dfw_citys_government("Texas taxpayers footed $3 billion for border security, audit finds")
    summary = ("The city’s $885 million pledge could grow with interest, while a tax break and a future purchase option could cost "
               "taxpayers more and limit other downtown projects. Dallas officials say their deal with the Mavericks to let the team "
               "build an entertainment district near City Hall will cost $885 million in public subsidies, but sports economists say "
               "the plan could cost taxpayers nearly $2 billion.")
    now = datetime(2026, 12, 9, 14, 42, tzinfo=timezone.utc)
    story = Story(id="0fb60fc93b18e807", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary,
                  url="https://www.nbcdfw.com/news/sports/dallas-mavericks/dallas-taxpayers-could-be-on-the-hook-for-nearly-2b-under-"
                      "mavericks-arena-deal-economists-warn/4115969/",
                  extra={"feed_title": "NBC 5 Dallas-Fort Worth", "national": False, "feed_tags": ["post"]},
                  published=now - timedelta(minutes=35))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    assert not kept
    assert [r for _, r in dropped] == ["another city's government"], dropped


def test_render_685_an_emergency_landing_is_breaking_news_and_a_happening(settings):
    """Dec 9, render 685: FOX 4's "American Airlines flight lands safely at DFW Airport after midair issue" was filed as other
    and drew "American Airlines A320 landing at DCA", a file photo of another plane at another airport; its caption ended with
    the newsroom's own "FOX 4 is working to gather more details." """
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import happened
    from ftworthtv.writer import _sentences, is_boilerplate
    title = "American Airlines flight lands safely at DFW Airport after midair issue"
    summary = ("Emergency vehicles are surrounding an American Airlines plane at Dallas-Fort Worth International Airport following "
               "an emergency. FOX 4 is working to gather more details.")
    story = Story(id="aa685", source="FOX 4 News", source_kind="rss", title=title, summary=summary, url="https://example.com/aa")
    assert infer_category(story) == "breaking"
    assert happened(title)
    assert _sentences(summary, title=title) == [summary.split(" FOX 4")[0]]
    assert is_boilerplate("FOX 4 has reached out to American Airlines for comment.")
    # an airline's ordinary news stays what it is, and investigators or a quoted spokesman at work are the story
    other = Story(id="aa685b", source="FOX 4 News", source_kind="rss", title="American Airlines adds nonstop flights from DFW to Rome",
                  summary="The airline will fly daily between DFW Airport and Rome starting in May.", url="https://example.com/rome")
    assert infer_category(other) != "breaking" and not happened(other.title)
    assert not is_boilerplate("Police are working to gather more details about the crash.")
    assert not is_boilerplate('"We are working to restore power as quickly as possible," Oncor said.')


def test_render_685_childrens_place_is_the_name_and_place_alone_is_nothing(settings, monkeypatch):
    """Dec 9, render 685: CultureMap's "Children's Place to close all Fort Worth-area stores in nationwide exit" searched "Place"
    (the dropped "Children's" left its possessive behind) and drew a map of "The longest place names in Europe"; the caption
    opened with the writer's own "it seems America has outgrown The Children's Place." """
    from ftworthtv.images import providers
    from ftworthtv.images.subject import entities
    from ftworthtv.writer import _sentences
    title = "Children's Place to close all Fort Worth-area stores in nationwide exit"
    summary = ("After decades of wearing its rompers and pajamas, it seems America has outgrown The Children's Place. The kids' "
               "clothing retailer is closing all 495 of its stores in the U.S., Puerto Rico and Canada, including 15 Dallas-Fort "
               "Worth area locations.")
    found = entities(title, summary)
    assert "Children's Place" in found and "Place" not in found
    assert entities("Should Places That Serve Tacos Have Dress Codes?", "") == []
    assert "People's Choice Awards" in entities("People's Choice Awards nominees announced", "")
    # any other possessive that opens a headline is the sentence's, and takes its 's with it
    assert entities("Sunday's Cowboys game moved to Saturday night", "") == ["Cowboys"]
    assert entities("Family's Fort Worth home destroyed in fire", "") == ["Fort Worth"]
    assert entities("Children's hospital opens new wing in Fort Worth", "") == ["Fort Worth"]
    assert _sentences(summary, title=title)[0].startswith("The kids' clothing retailer is closing")
    assert _sentences("It appears the driver lost control, police said. The road reopened at noon.")[0].startswith("It appears")
    # the name is compared with the file title the way the title is read: the chain's store, never another "Place"
    store = providers.PhotoCandidate(id="commons-685", url="https://x/a.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                                     source_url="https://commons.wikimedia.org/wiki/File:The_Children's_Place_store.jpg",
                                     title="The Children's Place store")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[store]]))
    assert providers.find_photo([("Children's Place", (), ("children's place",))], settings, fallback=False) is store
    assert providers.find_photo([("Children's Place", (), ("children's museum",))], settings, fallback=False) is None


def test_render_686_a_county_budget_is_county_government_and_takes_the_courthouse(settings):
    """Dec 9, render 686: WFAA's "Tarrant County faces 'structural budget deficit' incoming County Judge says" was filed as
    other and drew the downtown Fort Worth skyline from the Trinity: county government takes the courthouse, never the skyline."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import plan_subject
    title = "Tarrant County faces 'structural budget deficit' incoming County Judge says"
    summary = ('Incoming Tarrant County Judge Alisa Simmons said years of setting a tax rate below the "no-new-revenue" rate '
               'have put the county in a difficult financial position.')
    story = Story(id="tc686", source="WFAA", source_kind="rss", title=title, summary=summary, url="https://example.com/tc")
    assert infer_category(story) == "politics"
    plan = plan_subject(title, summary, "politics")
    assert plan.mode == "institution" and plan.fallback_topics == ["courthouse"]
    commissioners = plan_subject("Tarrant County commissioners clash ahead of shift to Democratic majority", "", "politics")
    assert commissioners.mode == "institution" and commissioners.fallback_topics == ["courthouse"]
    # another county's government has no stand-in (the library's courthouse is Tarrant County's), and a county named as
    # the place something happened stays a place
    other = plan_subject("Parker County faces budget shortfall, commissioners say", "", "politics")
    assert other.mode == "institution" and other.fallback_topics == []
    assert plan_subject("Tarrant County man arrested after chase on Loop 820", "", "crime").mode != "institution"


def test_render_687_a_texas_team_named_only_as_the_opponent_is_not_texas_news(settings):
    """Dec 9, render 687: NBC 5's "Jalen Brunson named TIME's 2026 Athlete of the Year" (a New York Knicks story, an NBC network
    exclusive) passed as Texas sports news on its summary's "The Knicks beat the San Antonio Spurs": the two Texas hits were
    the other team's name."""
    from ftworthtv.filters import filter_stories, without_texas_opponents
    from ftworthtv.state import State
    now = datetime(2026, 12, 9, 16, 12, tzinfo=timezone.utc)
    summary = ("The point guard presided over one of the most dominant postseason runs in NBA history when the New York Knicks won "
               "13 consecutive games. Jalen Brunson cemented his place as a legend to generations of Knicks fans when he helped lead "
               "the team to its first NBA championship in 53 years. The Knicks beat the San Antonio Spurs to win their first title "
               "since 1973, and Brunson was named the Most Valuable Player of the NBA Finals.")
    brunson = Story(id="brunson", source="NBC 5 DFW", source_kind="rss", title="Jalen Brunson named TIME's 2026 Athlete of the Year",
                    summary=summary, url="https://www.nbcdfw.com/nba/jalen-brunson-time-athlete-of-the-year-2026/4116019/",
                    published=now - timedelta(minutes=10))
    kept, dropped = filter_stories([brunson], settings, State(settings.state_path), now)
    assert not kept and dropped[0][1].startswith("not local enough"), dropped
    assert without_texas_opponents("The Knicks beat the San Antonio Spurs to win") == "The Knicks beat the  to win"
    assert without_texas_opponents("a 5-3 win over the Dallas Stars") == "a 5-3 win over the "
    # the Spurs as the subject, or a headline that names them, are still Texas news
    for title, text in (("Wembanyama posts triple-double in win at Portland",
                         "Victor Wembanyama had 25 points, 12 rebounds and 10 blocks as the San Antonio Spurs beat the Trail Blazers."),
                        ("Knicks beat Spurs in Game 5 to win first NBA title since 1973",
                         "The Knicks beat the San Antonio Spurs 104-98 on Monday night.")):
        spurs = Story(id=title[:12], source="NBC 5 DFW", source_kind="rss", title=title, summary=text,
                      url="https://www.nbcdfw.com/nba/some-story/4116020/", published=now - timedelta(minutes=10))
        kept, dropped = filter_stories([spurs], settings, State(settings.state_path), now)
        assert not any(r.startswith("not local enough") for _, r in dropped), (title, dropped)


def test_render_691_rules(settings):
    """Dec 9, render 691: FOX 4's "Texas DPS trooper shoots, kills man during early morning traffic stop" was filed as traffic for
    "traffic stop" and drafted as a traffic text card after the day's crime posts were used up (CBS News Texas's version of the
    same McKinney shooting had been held by the crime cap an hour earlier), and WFAA's "Texas lawmaker files bill to consider
    jail time and vasectomies for fathers who owe child support" drew "Jail cells at the former police headquarters in San Diego"."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category
    from ftworthtv.images.library import topic_excluded, topics_for
    from ftworthtv.models import Story
    now = datetime(2026, 12, 9, 18, 12, tzinfo=timezone.utc)

    def cat(title, summary=""):
        return infer_category(Story(id="x", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=summary,
                                    url="https://www.fox4news.com/news/x", published=now))
    # someone shooting someone dead is crime, whatever "traffic stop" adds
    assert cat("Texas DPS trooper shoots, kills man during early morning traffic stop",
               "A Texas Department of Public Safety trooper shot and killed a passenger during a traffic stop early Wednesday.") == "crime"
    assert cat("Deputies shoot and kill armed man in Weatherford") == "crime"
    assert cat("Man fatally shot outside east Fort Worth convenience store") == "crime"
    # a crash that kills is still traffic, and a shooting percentage is still a game
    assert cat("Wrong-way crash kills man on I-35W in north Fort Worth") == "traffic"
    assert cat("Doncic shoots 50% as Mavericks beat Suns 120-110") == "sports"
    # a jail term in a bill is a penalty, not a jail: the bill takes the Capitol
    t = "Texas lawmaker files bill to consider jail time and vasectomies for fathers who owe child support"
    s = ("A proposed Texas bill by Rep. Jolanda Jones seeks to criminalize overdue child support from fathers of children born to "
         "mothers unable to access abortions.")
    topics = topics_for(f"{t} {s}".lower(), "politics", "texas", title=t)
    assert "jail" not in topics and topics[:1] == ["capitol"]
    assert topic_excluded("jail", "Man faces up to a year in jail for missed child support payments")
    # the jail itself, its staff and the people in it: the cells still stand for them
    assert not topic_excluded("jail", "Tarrant County jail inmate population hits a record")
    assert not topic_excluded("jail", "County commissioners approve jail staffing contract")


def test_render_691_a_city_is_not_what_an_explainer_is_about():
    """Dec 9, render 691: KHOU's "What happened to Richard W. Powell? Fort Worth teen missing since 1984" was skipped as the same
    news as the morning's "Fort Worth ISD reports projected academic gains across grade levels amid state takeover": the
    explainer check took "Fort Worth" for the subject. A place is where a story happens, never what an explainer is about."""
    from ftworthtv.filters import explainer_of_posted
    khou = "What happened to Richard W. Powell? Fort Worth teen missing since 1984"
    assert not explainer_of_posted(khou, "", "Fort Worth ISD reports projected academic gains across grade levels amid state takeover")
    assert not explainer_of_posted("What we know about the Tarrant County budget gap", "",
                                   "Tarrant County deputies arrest man in Haltom City chase")
    # the person or the thing the explainer names is still the story posted
    assert explainer_of_posted(khou, "", "Fort Worth police reopen Richard W. Powell disappearance case")
    assert explainer_of_posted("What is Weatherford Aerospace?", "", "Crews battle fire at Weatherford Aerospace on West 3rd Street")


def test_render_692_rules(settings):
    """Dec 9, render 692: FOX 4's "More than 36,000 apply or renew for Texas school vouchers on first day of enrollment" was
    drafted "On, 36,750 people submitted ..." ("until March 4" read as March 4 of this year, a Wednesday), ending on "Huffines
    said ..." (a surname nobody introduced), with children boarding a school bus for its picture; the City of Arlington's weekly
    "Free & Fun Events in Arlington: December 10 - 16, 2026" passed as news."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import roundup_column
    from ftworthtv.images.library import topics_for
    from ftworthtv.models import Story
    from ftworthtv.writer import drop_stale_weekdays, drop_unintroduced_speakers, write_copy
    tz = timezone(timedelta(hours=-6))
    now = datetime(2026, 12, 9, 12, 42, tzinfo=tz)
    title = "More than 36,000 apply or renew for Texas school vouchers on first day of enrollment"
    summary = ("More than 36,000 people applied for or renewed their applications for Texas Education Freedom Accounts on the "
               "first day of open enrollment. DALLAS - More than 36,000 people applied for or renewed their applications for "
               "Texas Education Freedom Accounts on the first day of open enrollment. The applications will remain open until "
               "March 4. On Wednesday, 36,750 people submitted new applications or renewed existing ones for the TEFA program. "
               "Huffines said the early response shows strong demand from parents across the state.")
    story = Story(id="a79fa4b8da25395d", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=summary,
                  url="https://www.fox4news.com/news/texas-school-vouchers-first-day", published=now - timedelta(minutes=40))
    settings.offline = True
    copy, _ = write_copy(story, settings, now.astimezone(timezone.utc), force_template=True)
    assert "On Wednesday, 36,750 people submitted" in copy.caption and "On," not in copy.caption
    assert "Huffines" not in copy.caption and copy.caption.endswith("for the TEFA program.")
    # the pipeline's stale-weekday pass leaves it as it is: March 4 is the deadline ahead, not a Wednesday 280 days back
    assert drop_stale_weekdays(copy.caption, now) == copy.caption
    # a date in a sentence about plans is ahead, and so is a date without a year that would be more than two months back
    assert drop_stale_weekdays("The market opens Dec. 15. On Monday, the council approved it.", now) == \
        "The market opens Dec. 15. On Monday, the council approved it."
    # a weekday that a date nine days back may mean still goes, with its "On"
    assert drop_stale_weekdays("It began after a Nov. 21 chase and shootout. On Saturday morning, police found the car.",
                               datetime(2026, 11, 30, 9, 0, tzinfo=tz)) == \
        "It began after a Nov. 21 chase and shootout. Police found the car."
    # a quote credited to a surname nothing introduces goes whole; groups of people and introduced names stay
    assert drop_unintroduced_speakers("The county approved the plan. “We are proud. This is huge,” Huffines said.", "", "") == \
        "The county approved the plan."
    assert drop_unintroduced_speakers("The road is closed. Officials said it will reopen Friday.", "", "") == \
        "The road is closed. Officials said it will reopen Friday."
    assert drop_unintroduced_speakers("The road is closed. Crews said it will reopen Friday.", "crews worked overnight", "") == \
        "The road is closed. Crews said it will reopen Friday."
    assert drop_unintroduced_speakers("The plan passed. Parker said it was overdue.", "",
                                      "Mayor Mattie Parker praises the plan") == "The plan passed. Parker said it was overdue."
    # a voucher is not a district's bus or a public school building; a headline about a district keeps them
    assert not set(topics_for(f"{title} {summary}", "community", "texas", title)) & {"school-bus", "schools"}
    isd = "Fort Worth ISD says enrollment fell as families used vouchers"
    assert set(topics_for(f"{isd}. The district lost 2,000 students.", "community", "local", isd)) & {"school-bus", "schools"}
    # a week's list of events is a listings page
    assert roundup_column("Free & Fun Events in Arlington: December 10 - 16, 2026")
    assert roundup_column("Things to do in Fort Worth: Dec. 12 - 14")
    assert not roundup_column("Arlington cancels holiday events after storm damage")
    assert not roundup_column("Fort Worth announces events for MLK Day: Jan. 19")


def test_render_695_rules(settings, monkeypatch):
    """Dec 9, render 695: FWPD's most-wanted charge "Sexual Abuse of a Child, Under 14" was drafted "wanted for sexual abuse of
    a child and under 14" on the card and in the caption; FOX 4's "White Castle sells 210,000 sliders in first week in Texas"
    drew "2025-07-11 White Castle top West window.jpg", the ruined White Castle in Monmouthshire, Wales."""
    from datetime import datetime, timezone
    from ftworthtv.images import providers
    from ftworthtv.images.subject import RESTAURANT_WORDS, plan_subject, provider_queries
    from ftworthtv.models import Story
    from ftworthtv.writer import charge_phrase, write_copy
    # an age after the comma qualifies the charge before it: it is never a second charge
    assert charge_phrase("Sexual Abuse of a Child, Under 14") == "for sexual abuse of a child under 14"
    assert charge_phrase("Aggravated Sexual Assault, Under 14") == "for aggravated sexual assault of a child under 14"
    assert charge_phrase("Indecency With a Child, Child Under 17") == "for indecency with a child under 17"
    assert charge_phrase("Agg Sexual Assault, Victim Younger Than 14") == "for agg sexual assault of a victim under 14"
    # two charges, and a charge with its weapon, read as before
    assert charge_phrase("Aggravated Assault, Parole Violation") == "for aggravated assault and parole violation"
    assert charge_phrase("Aggravated Assault, Deadly Weapon") == "for aggravated assault with a deadly weapon"
    now = datetime(2026, 12, 9, 20, 12, tzinfo=timezone.utc)
    extra = {"name": "Efren Hernandez-Montantes", "charge": "Sexual Abuse of a Child, Under 14",
             "agency": "Fort Worth Police Department", "reward": "$2,000", "tip_phone": "817-469-TIPS (8477)",
             "tip_url": "https://pdapps.fortworthtexas.gov/most-wanted?p=3d9d0872", "city": "Fort Worth", "scope": "local"}
    story = Story(id="fd6e323935258aec", source="Fort Worth Police Department", source_kind="wanted",
                  title="WANTED: Efren Hernandez-Montantes",
                  summary=("Efren Hernandez-Montantes is wanted by the Fort Worth Police Department for Sexual Abuse of a Child, "
                           "Under 14. Crime Stoppers will pay up to $2,000 for information leading to an arrest."),
                  url="https://police.fortworthtexas.gov/Crime-Public-Info/most-wanted", published=now, category_hint="crime",
                  official=True, extra=extra)
    settings.offline = True
    copy, _ = write_copy(story, settings, now, force_template=True)
    for text in (copy.headline, copy.caption):
        assert "wanted for sexual abuse of a child under 14" in text and "and under 14" not in text
    # a restaurant chain's picture is the restaurant: its file must say so, or the castle in Wales passes for the burger chain
    t = "White Castle sells 210,000 sliders in first week in Texas, setting all-time company sales record"
    lead = "White Castle sold an estimated 210,000 sliders during its opening week at Grandscape in The Colony."
    plan = plan_subject(t, lead, "business")
    pairs = [q for q, lab in provider_queries(plan, t, "business", people_allowed=True) if lab == "entity:white castle"]
    assert pairs and all(RESTAURANT_WORDS in q[2] for q in pairs)

    def cand(i, name):
        return providers.PhotoCandidate(id=f"commons-{i}", url=f"https://upload.wikimedia.org/x/{name}",
                                        credit="Photo: A via Wikimedia Commons (CC BY-SA 4.0)", license="wikimedia-cc",
                                        provider="wikimedia", source_url=f"https://commons.wikimedia.org/wiki/File:{name}",
                                        title=name.rsplit(".", 1)[0].replace("_", " "))
    castle, burger = cand(1, "2025-07-11_White_Castle_top_West_window.jpg"), cand(2, "White_Castle_restaurant_2019.jpg")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[castle, burger]]))
    found = providers.find_photo(pairs, settings, fallback=False, story_text=f"{t} {lead}")
    assert found is not None and found.id == "commons-2"


def test_render_698_rules(settings):
    """Dec 9, render 698: the Fort Worth Report's Symphony release (filed under "Arts & Culture" and "Press Release") was filed as
    politics for its fundraising campaign and held back by the politics cap, and its "(Dec. 9, 2026)" dateline escaped the
    press-release check that caught the Cliburn's "Dec. 8, 2026—" release the same day; the council's delayed Camp Bowie vote
    (filed under "Local Government") was filed as culture for the boulevard's history and the Cultural District."""
    from ftworthtv.filters import filter_stories, infer_category, release_section
    from ftworthtv.sources.rss import parse_feed
    from ftworthtv.state import State
    from ftworthtv.writer import press_release
    assert release_section(["Arts & Culture", "Press Release"]) and release_section([" Sponsored Content "])
    assert not release_section(["Business", "Local Government", "Economic development"])
    assert not release_section(["Press Release Archive"]) and not release_section([]) and not release_section(None)
    lead = ("FORT WORTH, Texas (Dec. 9, 2026) — The Fort Worth Symphony Orchestra (FWSO) has surpassed the original $4 million goal "
            "of its Artistic Excellence Campaign ahead of schedule and is raising the campaign goal to $6 million . A $750,000 "
            "commitment from John and Marsha Kleinheinz and the Kleinheinz Family Foundation, together with matching gifts from the "
            "Amon G. Carter Foundation and FWSO Executive Committee Chairman Paul Wehba, helped bring the campaign past its original "
            "target.")
    assert press_release(lead)
    assert press_release("ARLINGTON, Texas (Sept. 3, 2026) – Acme Corp. opened its new plant in Arlington on Thursday.")
    assert press_release("FORT WORTH, Texas (December 9, 2026) — The orchestra has passed its goal.")     # the long form still is
    assert not press_release("The Fort Worth Symphony Orchestra passed its goal on Tuesday (Dec. 9, 2026), the orchestra said.")
    now = datetime(2026, 12, 9, 21, 50, tzinfo=timezone.utc)
    feed = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Fort Worth Report</title><link>https://fortworthreport.org</link><description>x</description>
<item><title>Fort Worth Symphony Orchestra surpasses $4 million artistic excellence campaign goal</title>
<link>https://fortworthreport.org/2026/12/09/fort-worth-symphony-orchestra-surpasses-4-million-artistic-excellence-campaign-goal/</link>
<pubDate>Wed, 09 Dec 2026 20:18:42 +0000</pubDate>
<category><![CDATA[Arts & Culture]]></category><category><![CDATA[Press Release]]></category>
<description><![CDATA[""" + lead + """]]></description></item>
<item><title>Fort Worth council delays vote on Camp Bowie Boulevard form-based code changes</title>
<link>https://fortworthreport.org/2026/12/09/fort-worth-council-delays-vote-on-camp-bowie-boulevard-form-based-code-changes/</link>
<pubDate>Wed, 09 Dec 2026 19:27:34 +0000</pubDate>
<category><![CDATA[Business]]></category><category><![CDATA[Local Government]]></category>
<category><![CDATA[Economic development]]></category>
<description><![CDATA[The changes will provide a framework for future development on one of the city’s key economic thoroughfares. Plans for a
revision of the form-based codes along Camp Bowie Boulevard will wait until next year as the Fort Worth City Council delayed a vote
on the changes. The council was scheduled to consider the changes that could impact future business uses along one of its most
successful and historic business corridors — Camp Bowie Boulevard — at its Dec. 8 meeting, but voted to continue the zoning case to
its Jan. 12, 2027, meeting. The district runs for about 6 miles, from Montgomery Street in the Cultural District to Irene Street in
the Ridglea North neighborhood.]]></description></item>
</channel></rss>"""
    cfg = {"name": "Fort Worth Report", "url": "https://fortworthreport.org/feed/", "always_relevant": True,
           "image_policy": "source_image", "image_license": "cc-by-nd"}
    symphony, bowie = parse_feed(cfg, feed, now)
    assert symphony.extra.get("feed_tags") == ["Arts & Culture", "Press Release"]
    assert infer_category(symphony) == "culture"            # an orchestra is the arts, whatever its fundraising is called
    assert infer_category(bowie) == "politics"              # a council's vote, put off or taken, is city hall
    kept, dropped = filter_stories([symphony, bowie], settings, State(settings.state_path), now)
    reasons = {s.title: r for s, r in dropped}
    assert reasons.get(symphony.title) == "a press release (the feed files it under Press Release), not news"
    assert bowie.title in [s.title for s in kept] and [s.category for s in kept if s is bowie] == ["politics"]
    # a city's own feed files its announcements under Press Release too: those are its news
    city = parse_feed({**cfg, "name": "City of Fort Worth", "official": True}, feed, now)[0]
    kept, dropped = filter_stories([city], settings, State(settings.state_path), now)
    assert "a press release (the feed files it under Press Release), not news" not in [r for _, r in dropped]


def test_render_699_rules(settings):
    """Dec 9, render 699: ESPN's "Source: Heisman Trophy winner Weinke returning to FSU as QB coach" waited in the pool as a
    national moment on "heisman trophy" in Heisman month: the trophy is the man's title, not the event."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import event_epithet, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.state import State
    assert event_epithet("Source: Heisman Trophy winner Weinke returning to FSU as QB coach", "heisman trophy")
    assert event_epithet("Super Bowl MVP Patrick Mahomes signs extension", "super bowl")
    assert event_epithet("Super Bowl-winning coach Andy Reid weighs retirement", "super bowl")
    assert event_epithet("Former Heisman Trophy winner opens restaurant", "heisman trophy")
    assert event_epithet("Two-time World Series champion re-signs with Dodgers", "world series")
    assert not event_epithet("Heisman Trophy winner announced: Indiana's Fernando Mendoza", "heisman trophy")   # the event itself
    assert not event_epithet("Heisman Trophy Winner To Be Announced Saturday", "heisman trophy")             # Title Case: can't tell
    assert not event_epithet("Mendoza wins Heisman Trophy in landslide", "heisman trophy")
    assert not event_epithet("Heisman Trophy finalists announced", "heisman trophy")
    assert not event_epithet("", "heisman trophy") and not event_epithet("Heisman Trophy winner Weinke", "")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime(2026, 12, 9, 22, 12, tzinfo=timezone.utc)

    def espn(i, title, summary):
        return Story(id=f"e{i}", source="ESPN College Football", source_kind="rss", title=title, summary=summary,
                     url=f"https://www.espn.com/college-football/story/{i}", published=now - timedelta(hours=1),
                     extra={"national": True})

    weinke = espn(1, "Source: Heisman Trophy winner Weinke returning to FSU as QB coach",
                  "Chris Weinke, who won the Heisman Trophy at Florida State in 2000, is returning to the Seminoles as their "
                  "quarterbacks coach, a source told ESPN.")
    result = espn(2, "Mendoza wins Heisman Trophy in landslide",
                  "Indiana quarterback Fernando Mendoza won the Heisman Trophy in New York, the first Hoosier to win it.")
    kept, dropped = filter_stories([weinke, result], settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert "e1" in why and "e1" not in {s.id for s in kept}, why
    assert [s.id for s in kept] == ["e2"], why                # the trophy's own night is still the moment, from one wire


def test_render_700_rules(settings):
    """Dec 9, render 700: Fort Worth Weekly's Pentatonix cover story was filed under "Cover", "Holidays" and "Living Local" and
    drafted with a downtown skyline; NBC 5's UNT caption said its dek again in its next two sentences; CBS's morning forecast
    ("By this afternoon, highs will warm ...") was queued for 5:21 pm."""
    import inspect
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import yaml
    from ftworthtv import session
    from ftworthtv.sources.rss import parse_feed, skipped_section
    from ftworthtv.writer import passed_daypart
    # the Weekly's sections, wherever WordPress lists them among the item's categories
    weekly = next(c for c in yaml.safe_load((settings.root / "config" / "sources.yaml").read_text(encoding="utf-8"))["rss"]
                  if c["name"] == "Fort Worth Weekly")
    skip = weekly["skip_sections"]
    tags = lambda *names: [{"term": n} for n in names]
    assert skipped_section(tags("Cover", "Holidays", "Living Local", "817", "events", "Pentatonix"), skip)
    assert skipped_section(tags("Blotch", "Film Reviews", "Screen", "film"), skip)
    assert skipped_section(tags("film reviews"), skip)                       # the first term matches in any case, as before
    assert not skipped_section(tags("News", "art", "fort worth"), skip)      # a lowercase tag is not the "Art" section
    assert not skipped_section(tags("Cover", "Holidays", "events"), skip)
    assert not skipped_section([], skip) and not skipped_section(tags("Living Local"), [])

    def item(title, *cats):
        c = "".join(f"<category><![CDATA[{x}]]></category>" for x in cats)
        return (f"<item><title>{title}</title><link>https://www.fwweekly.com/{abs(hash(title))}/</link>{c}"
                f"<description>{title}: the story, in Fort Worth.</description></item>")
    feed = ("<rss><channel><title>Fort Worth Weekly</title>"
            + item("Happy Days Are Here Again", "Cover", "Holidays", "Living Local", "817", "live music", "Pentatonix")
            + item("Almost Vision-ary", "Blotch", "Film Reviews", "Screen", "film")
            + item("City council delays the vote on the Camp Bowie code", "News", "art", "fort worth", "Tarrant County")
            + "</channel></rss>")
    got = parse_feed(weekly, feed, datetime(2026, 12, 9, 22, 50, tzinfo=ZoneInfo("UTC")))
    assert [s.title for s in got] == ["City council delays the vote on the Camp Bowie code"]

    # a dek the next two sentences say again between them
    title = "UNT football to honor late assistant athletics director at Frisco Football Classic"
    text = ("UNT players will wear helmet decals to honor Quinn Arrington, a longtime athletics staff member, during the Frisco "
            "Football Classic. The University of North Texas football team will honor Quinn Arrington, the university’s late "
            "assistant director of facilities and athletic events, when the Mean Green take on Buffalo in the Frisco Football "
            "Classic. Players will wear helmet decals in memory of Arrington, who spent more than a decade at UNT in Denton, "
            "starting as a student before building a career within the athletics department. For his older brother, Zach "
            "Arrington, the tribute carries special meaning.")
    for kw in ({}, {"title": title}):
        sents = _sentences(text, **kw)
        assert sents[0].startswith("The University of North Texas football team will honor Quinn Arrington"), sents
        assert not any(s.startswith("UNT players will wear helmet decals") for s in sents)
        assert any(s.startswith("Players will wear helmet decals in memory of Arrington") for s in sents)
    # ... and one that adds what the rest does not say stays
    kept = _sentences("The Fort Worth City Council will hold a work session at 2 p.m. Tuesday, Dec. 1. The meeting will be held "
                      "at City Hall, 100 Fort Worth Trail. City Council will hold a special called meeting at noon Tuesday in the "
                      "Council Chamber at City Hall to discuss a flood grant.")
    assert kept[0].startswith("The Fort Worth City Council will hold a work session at 2 p.m.")

    # a look-ahead to this morning or this afternoon, read at the time the post goes out
    tz = ZoneInfo("America/Chicago")
    at = lambda h, m=0: datetime(2026, 12, 9, h, m, tzinfo=tz)
    cbs = ("By this afternoon, highs will warm into the mid-60s, and we'll stay in the 60s for a few days. A weak front moves "
           "through but doesn't do much to the temperatures.\n\nAny rain activity will stay south across Central Texas.")
    assert passed_daypart(cbs, at(17, 21)).startswith("By this afternoon, highs will warm")
    assert passed_daypart(cbs, at(16, 43)) == ""
    assert passed_daypart("Crews expect to reopen the road by this afternoon.", at(17, 30))
    assert passed_daypart("Rain moves out this morning. Later this morning, skies will clear.", at(12, 5))
    assert passed_daypart("Rain moves out this morning. Later this morning, skies will clear.", at(11, 55)) == ""
    assert passed_daypart("This morning, officials said the road will stay closed through Friday.", at(13)) == ""
    assert passed_daypart("A man was shot early this morning in east Fort Worth, police said.", at(18)) == ""
    assert "passed_daypart(draft.copy.caption" in inspect.getsource(session.build_manifest)


def test_render_702_rules(settings, now, tmp_path, monkeypatch):
    """Dec 9, render 702: CultureMap's "Best Fort Worth-area neighborhoods and homes for 2026 Christmas lights" drew the library's
    only Christmas file, a giant lit gift box in a square in Warsaw; NBC 5's "Walmart distribution center proposal raises concerns
    among Fort Worth neighbors" drew "Walmart Spill Station" (a cleanup cart in a store aisle) and was filed as traffic for
    "Residents worry about traffic"."""
    import ftworthtv.images as images
    from ftworthtv.filters import infer_category, land_use_traffic
    from ftworthtv.images.subject import (HOME_LIGHT_FILE_WORDS, HOME_LIGHT_WORDS, facility_words, home_lights, plan_subject,
                                          provider_queries)
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. holiday lights on homes take a house in lights, or no picture: never the library's gift box in a European square
    title = "Best Fort Worth-area neighborhoods and homes for 2026 Christmas lights"
    assert home_lights(title)
    assert home_lights("Fort Worth neighborhood's Christmas light display draws crowds")
    assert home_lights("Arlington homeowners' holiday lights")
    assert not home_lights("Holiday lights at the Fort Worth Botanic Garden")
    assert not home_lights("Christmas lights bring families to Texas Motor Speedway")
    assert not home_lights("White House Christmas decorations unveiled")
    assert not home_lights("Home Depot Christmas decorations sale starts")
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda queries, *a, **k: calls.append((queries, k)) or None)
    settings.offline = False
    story = Story(id="lights", source="CultureMap Fort Worth", source_kind="rss", title=title,
                  summary=("Fort Worth-area homeowners are making spirits bright in 2026, turning front yards, rooftops, and entire "
                           "neighborhoods into Christmas wonderlands that would make Clark Griswold proud."),
                  url="https://fortworth.culturemap.com/news/city-life/best-christmas-lights-2026/", published=now,
                  category_hint="culture")
    story.category = infer_category(story)
    copy, writer = write_copy(story, settings, now)
    copy.image_query = "Christmas lights downtown"
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset is None or "christmas-present" not in str(asset.photo_id or ""), asset
    assert calls, "a house in lights is still looked for"
    assert all(HOME_LIGHT_WORDS in str(q) and HOME_LIGHT_FILE_WORDS in str(q) for qs, _ in calls for q in qs), calls
    assert not any("downtown" in str(q).lower() for qs, _ in calls for q in qs), calls

    # 2. a company's distribution center is that kind of building: the file names the company and the facility
    walmart = Story(id="walmart", source="NBC 5 DFW", source_kind="rss",
                    title="Walmart distribution center proposal raises concerns among Fort Worth neighbors",
                    summary=("A plan to rezone 164 acres for a Walmart distribution center is moving forward. Residents worry about "
                             "traffic and whether infrastructure can keep up. As industrial development expands across North Texas, "
                             "some southwest Fort Worth residents are questioning whether their community's infrastructure can "
                             "keep up with the rapid growth. Residents worry the developments could increase traffic on an "
                             "already limited road network and change the character of their neighborhoods."),
                    url="https://www.nbcdfw.com/news/local/walmart-distribution-center-proposal/4116226/", published=now)
    plan = plan_subject(walmart.title, walmart.summary, "business")
    pairs = provider_queries(plan, walmart.title, "business")
    assert pairs and all("walmart" in words and any("distribution" in w and "warehouse" in w for w in words)
                         for (q, avoid, words), lab in pairs), pairs
    assert "data center" in facility_words("Google data center planned in Midlothian")
    assert "factory" in facility_words("Tesla factory expansion in Austin")
    assert facility_words("Walmart to raise prices on toys") == "" and facility_words("Fort Worth plant sale at the garden") == ""

    # 3. neighbors' worry that a project will bring traffic is the project's news, never a traffic story or a traffic card
    assert infer_category(walmart) != "traffic"
    assert "traffic" not in land_use_traffic(walmart.title, walmart.summary.lower())
    crash = Story(id="crash", source="NBC 5 DFW", source_kind="rss", title="Crash shuts down lanes on I-35W in north Fort Worth",
                  summary="A crash has traffic backed up for miles; drivers worry about traffic into the evening.",
                  url="https://www.nbcdfw.com/news/local/crash/1/", published=now)
    assert infer_category(crash) == "traffic"
    assert land_use_traffic(crash.title, crash.summary) == crash.summary          # not a land-use story: left alone


def test_render_707_rules():
    """Dec 9, render 707: NBC 5's "Walmart distribution center proposal raises concerns among Fort Worth neighbors" (a 164-acre
    rezoning in southwest Fort Worth) came back with "Walmart distribution center in Tomah", Walmart's center in Wisconsin:
    a planned facility is one site, like an opening, so a file titled with a place the story never names is another location
    of the brand. "distribution center" in both the file and the story is the kind of place, never the same place."""
    from ftworthtv.images.providers import other_event_photo, planned_facility

    story = ("Walmart distribution center proposal raises concerns among Fort Worth neighbors. A plan to rezone 164 acres for a "
             "Walmart distribution center is moving forward. Residents worry about traffic and whether infrastructure can keep "
             "up. As industrial development expands across North Texas, some southwest Fort Worth residents are questioning")
    assert planned_facility(story)
    tomah = "walmart distribution center in tomah.jpg Walmart distribution center in Tomah"
    assert other_event_photo(tomah, "Walmart", story)
    # a file that names no other place is a picture of the kind of building, as a plain storefront is for an opening
    assert not other_event_photo("walmart distribution center.jpg Walmart distribution center", "Walmart", story)
    # a file of the site the story names stays
    assert not other_event_photo("walmart distribution center fort worth.jpg Walmart distribution center Fort Worth", "Walmart",
                                 story)
    # a story about the company's workers, not a site, leaves the file to the other checks
    wages = "Walmart raises pay for distribution center drivers across Texas. Drivers will earn more starting next month."
    assert not planned_facility(wages)
    assert not other_event_photo(tomah, "Walmart", wages)
    # a data center or factory being built somewhere is one site too
    assert planned_facility("Google plans $1 billion data center in Midlothian. The company filed plans with the city.")
    assert other_event_photo("google data center in the dalles oregon.jpg Google data center in The Dalles, Oregon", "Google",
                             "Google plans $1 billion data center in Midlothian. The company filed plans with the city.")
    # the opening rule is unchanged: another city's store for a Fort Worth opening
    assert other_event_photo("toys r us department in macy's center city philadelphia.jpg", "Toys R Us",
                             "Iconic toy retailer Toys 'R' Us opens holiday pop-up store at Tanger Outlets Fort Worth")


def test_render_708_rules(settings, now):
    """Dec 9, render 708: FOX 4's "Arlington man receives 150 days in prison, 7 years' probation for causing fatal street racing
    crash" opened its caption on "... was given 150 days in jail and seven years probation after pleading guilty ..." and
    closed on "As part of his plea deal, Hamad was given seven years of probation.": a sentence term said a second time, in
    other words, is the article repeating itself, as a dollar amount is."""
    from ftworthtv.writer import sentence_terms, write_copy

    assert sentence_terms("An Arlington man was given 150 days in jail and seven years probation after pleading guilty.") == \
        {"150 day custody", "7 year probation"}
    assert sentence_terms("As part of his plea deal, Hamad was given seven years of probation.") == {"7 year probation"}
    assert sentence_terms("He got 7 years' probation.") == {"7 year probation"}
    assert sentence_terms("She faces a seven-year prison sentence.") == {"7 year custody"}
    assert sentence_terms("He must spend 150 days in county jail.") == {"150 day custody"}
    assert sentence_terms("The trial lasted seven days.") == set()          # a length of time that is no sentence
    assert sentence_terms("He was given 10 years in prison and two years of community supervision.") == \
        {"10 year custody", "2 year probation"}

    summary = ("An Arlington man was given 150 days in jail and seven years probation after pleading guilty to causing a fatal "
               "accident in March involving street racing. ARLINGTON, Texas - An Arlington man was given 150 days in jail and "
               "seven years probation after pleading guilty to causing a fatal accident in March involving street racing. This "
               "week, 18-year-old Adam Hamad pleaded guilty to manslaughter for a March 2026 fatal crash in Arlington. Hamad's "
               "original charge of racing on a highway causing death was dropped. As part of his plea deal, Hamad was given seven "
               "years of probation. As part of his probation, he is required to spend 150 days in jail beginning today, "
               "December 9.")
    story = Story(id="fea6f03188d04472", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                  title="Arlington man receives 150 days in prison, 7 years' probation for causing fatal street racing crash",
                  summary=summary, url="https://www.fox4news.com/news/arlington-man-receives-150-days-prison", published=now)
    copy, _ = write_copy(story, settings, now, force_template=True)
    assert "seven years probation" in copy.caption
    assert "Hamad's original charge of racing on a highway causing death was dropped." in copy.caption
    assert "seven years of probation" not in copy.caption                 # the repeat
    assert "beginning today" not in copy.caption                          # "150 days in jail" a second time


def test_render_713_rules():
    """Dec 10, render 713: KVUE's "White Castle in The Colony, Texas, breaks all-time sales record, even with a 60-Slider limit"
    dropped the "The" of The Colony, searched the bare "Colony" and drew a Mercury Colony Park station wagon. A place whose
    name starts with "The" keeps it and stays a place, and a word glued to a number ("60-Slider") is a count, not a name."""
    from ftworthtv.images.subject import entities, plan_subject, provider_queries

    title = "White Castle in The Colony, Texas, breaks all-time sales record, even with a 60-Slider limit"
    body = ("'Everything really is bigger in Texas,' White Castle's first Texas location feeds the craving with a massive "
            "amount of sliders.")
    names = entities(title, body)
    assert "The Colony" in names and "Colony" not in names
    assert "Slider" not in names
    plan = plan_subject(title, body, "other")
    assert plan.search_names == ["White Castle"]
    labels = {label for _, label in provider_queries(plan, title, "other", people_allowed=True)}
    assert labels == {"entity:white castle"}                            # never "entity:colony" or "entity:slider"

    # The Woodlands was already a place, but only with its "The": the bare "Woodlands" was a word to search
    assert plan_subject("Shooting at mall in The Woodlands leaves 2 hurt", "", "breaking").search_names == []
    assert plan_subject("Nebraska Furniture Mart in The Colony to host job fair", "", "business").search_names == \
        ["Nebraska Furniture Mart"]
    # a count glued to a number names nothing; a score or a record is untouched
    assert "Star" not in entities("Fort Worth hotel earns 5-Star rating")
    assert entities("Mavericks beat Clippers 120-110") == ["Mavericks", "Clippers"]
    # "The" is still dropped before a name that is no place, and a column's name before the colon is still no subject
    assert "The Dish" not in entities("The Dish: Acquolina brings Italian to Fort Worth")
    assert "Dish" not in entities("The Dish: Acquolina brings Italian to Fort Worth")


def test_render_715_rules(settings, now):
    """Dec 10, render 715: FOX 4's "Two men killed in shooting at Dallas sports bar" never split after "a.m.": "... at 1:38 a.m.
    Dallas Fire-Rescue arrived and found one man dead at the scene." went out glued to the dek's repeat, and the caption read
    "... The suspect has not been caught. Crews took a second man to the hospital, ..." with no first man. A clock time ends
    its sentence when a new one starts after it."""
    from ftworthtv.writer import _split_sentences, write_copy
    summary = ("Two men died after a shooting inside a Dallas sports bar at 1:38 a.m. The suspect has not been caught. DALLAS - Two "
               "men died after a shooting inside a Dallas sports bar at 1:38 a.m. Dallas police responded to La Onda Sports Bar at "
               "4200 Harry Hines Blvd. at 1:38 a.m. Dallas Fire-Rescue arrived and found one man dead at the scene. Crews took a "
               "second man to the hospital, where he died shortly after arriving. Police say an argument happened inside the bar "
               "before a man pulled a gun and started shooting. The suspect left before officers got there. Police have not "
               "released the names of the two victims or a description of the shooter. Officers have not shared what caused the "
               "argument inside the bar, and they have not arrested a suspect. The Source: The information in this article comes "
               "from the Dallas Police Department.")
    parts = _split_sentences(summary)
    assert parts[:2] == ["Two men died after a shooting inside a Dallas sports bar at 1:38 a.m.", "The suspect has not been caught."]
    assert "Dallas Fire-Rescue arrived and found one man dead at the scene." in parts, parts
    story = Story(id="4f67c5413da71dff", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                  title="Two men killed in shooting at Dallas sports bar", summary=summary,
                  url="https://www.fox4news.com/news/two-men-killed-shooting-dallas-sports-bar",
                  published=now - timedelta(hours=1), extra={"scope": "dfw"})
    caption = write_copy(story, settings, now)[0].caption
    assert caption.startswith("Two men died after a shooting inside a Dallas sports bar at 1:38 a.m. The suspect has not been "
                              "caught."), caption
    assert "Dallas Fire-Rescue arrived and found one man dead at the scene." in caption, caption
    if "a second man" in caption:                     # never a second man before the first
        assert caption.index("one man dead at the scene") < caption.index("a second man"), caption
    # a new sentence after the time splits; the time's own day, date, zone or holiday continues it, and so does a sentence
    # that opens on the time
    assert _split_sentences("Doors open at 6 p.m. Tickets are $20 at the door.") == \
        ["Doors open at 6 p.m.", "Tickets are $20 at the door."]
    assert _split_sentences("Police were called to the home at 2 a.m. Officers found a man shot.") == \
        ["Police were called to the home at 2 a.m.", "Officers found a man shot."]
    for one in ("The game starts at 7 p.m. Friday at Dickies Arena.", "Kickoff is set for 1 p.m. CT on Saturday.",
                "The parade steps off at 10 a.m. Christmas Eve downtown.", "Around 1:30 a.m. Fort Worth police responded to a call.",
                "Tuesday at 2 a.m. Arlington police found the car.", "The closure runs until 5 a.m. Dec. 12 on I-30.",
                "Doors open at 6 p.m. Central and the show starts at 8.", "Shoppers lined up at 5 a.m. Black Friday morning.",
                "Just before 1:30 a.m. Sunday, Fort Worth police were called to the block."):
        assert _split_sentences(one) == [one], one


def test_render_716_rules(settings):
    """Dec 10, render 716: all three drafts had the wrong picture. ESPN's "Is Cowboys' defense worse since Pettine replaced Parker
    as playcaller?" drew Fort Worth Mayor Mattie Parker for the defensive coordinator Christian Parker; WFAA's "The Rustic opening
    second North Texas location at Grandscape in The Colony" drew a moth's pupa ("Early stage of rustic pupa"); KXAN's "Texas
    State pushes to boost graduation rates, upgrade campuses" drew the Texas State Capitol, and passed as Texas news on the
    university's name alone."""
    import re
    from ftworthtv.filters import filter_stories, without_texas_state_university
    from ftworthtv.images.providers import institution_named_after
    from ftworthtv.images.subject import article_name, looks_like_person, plan_subject, provider_queries
    from ftworthtv.state import State
    # a surname alone never reaches a person's library topic; her whole name, her title or the story's full name still do
    espn = ("Dallas is still searching for answers on defense despite the playcaller change. FRISCO, Texas -- Whatever Dallas Cowboys "
            "coach Brian Schottenheimer thought would change when he took the playcalling duties away from defensive coordinator "
            "Christian Parker and gave them to senior defensive assistant Mike Pettine, it hasn't happened.")
    plan = plan_subject("Is Cowboys' defense worse since Pettine replaced Parker as playcaller?", espn, "sports")
    assert "mattie-parker" not in plan.entity_topics, plan
    for title, body in (("Fort Worth Mayor Mattie Parker won't run for reelection", "Mattie Parker said Tuesday."),
                        ("Parker to deliver her last State of the City address", "Fort Worth Mayor Mattie Parker will deliver it."),
                        ("Mayor Parker announces new housing plan", "Fort Worth Mayor Mattie Parker announced a plan.")):
        assert "mattie-parker" in plan_subject(title, body, "politics").entity_topics, title
    # "The Rustic" keeps its article in the search and in the file; a name with "The" is never a person
    title = "The Rustic opening second North Texas location at Grandscape in The Colony"
    rustic = plan_subject(title, "The 13,000-square-foot restaurant and live music venue will feature a wood-fired grill.", "food")
    pairs = [(q, label) for q, label in provider_queries(rustic, title, "food") if "rustic" in label]
    assert pairs and all(q[2][0] == "the rustic" and label == "entity:the rustic" for q, label in pairs), pairs
    plain = " early stage of rustic pupa jpg "
    assert not all(any(f" {alt} " in plain for alt in w.split("|")) for w in pairs[0][0][2])
    assert all(f" {w} " in " the rustic dallas jpg " for w in pairs[0][0][2])
    assert not looks_like_person("The Rustic") and looks_like_person("Christian Parker")
    assert article_name("Rustic", title) and not article_name("Rustic", "Rustic charm draws crowds to The Rustic")
    assert not article_name("Cowboys", "The Cowboys host the Eagles")             # a known subject keeps its own search
    # a building named after the subject is that building, unless the story is about it
    story = "Texas State pushes to boost graduation rates. For Texas State University, enrollment set a record."
    assert institution_named_after(" 2025 texas state capitol 03 jpg ", "texas state", story)
    assert not institution_named_after(" texas state university old main jpg ", "texas state", story)
    assert not institution_named_after(" texas state capitol jpg ", "texas state", "Lawmakers gather at the Texas State Capitol")
    # Texas State, the San Marcos university, is not Texas news on its name; the state's own offices keep theirs
    assert "Texas" not in without_texas_state_university("Texas State pushes to boost graduation rates", story)
    for kept in ("Texas State Capitol reopens after renovation", "Texas State Board of Education adopts new rules",
                 "Texas State Fair attendance tops 2 million"):
        assert without_texas_state_university(kept, kept) == kept
        assert without_texas_state_university(kept, f"{kept} near Texas State University") == kept
    now = datetime(2026, 12, 10, 13, 42, tzinfo=timezone.utc)
    kxan = Story(id="txstate", source="KXAN Austin", source_kind="rss",
                 title="'We almost can't help but grow': Texas State pushes to boost graduation rates, upgrade campuses",
                 summary=("For Texas State University, record-setting annual enrollment numbers are only part of the story. The "
                          "primary focus remains on boosting graduation rates and elevating the institution's prestige among the "
                          "nation's largest universities."),
                 url="https://www.kxan.com/news/education/we-almost-cant-help-but-grow-texas-state-pushes-to-boost-graduation-rates-upgrade-campuses/",
                 published=now - timedelta(minutes=30),
                 extra={"feed_title": "KXAN Austin", "national": False, "scope": "texas",
                        "feed_tags": ["Education", "Hays County", "Local", "News", "San Marcos", "Texas", "Top Stories"]})
    kept, dropped = filter_stories([kxan], settings, State(settings.state_path), now)
    assert not kept and dropped and re.match(r"not local enough", dropped[0][1]), dropped


def test_render_717_rules(settings):
    """Dec 10, render 717: CBS News Texas's "Explosion at Dallas apartment building under construction sends 3 people to the
    hospital, officials say" went to the caption with its dek ("Three people were hospitalized after an explosion ...") in
    place of the lede that says when ("... in Dallas on Wednesday evening, officials said."), and closed on "Three people have
    been taken to the hospital." a second time; FOX 4's "Dallas janitorial company owner accused of bribing city official for
    Love Field, $35M contracts" drew a Love Field concourse full of travelers."""
    from ftworthtv.images.subject import happened, plan_subject
    from ftworthtv.writer import _adds_nothing, _similar
    cbs = ("Three people were hospitalized after an explosion at a Dallas apartment building where crews were working. Three people "
           "have been hospitalized following an explosion at an apartment building in Dallas on Wednesday evening, officials said. "
           "Dallas Fire-Rescue crews were called to the 3900 block of Maple Avenue in the Oak Lawn neighborhood just before 5 p.m. "
           "Officials said there was an explosion while construction crews were welding in an apartment building under "
           "construction. Three people have been taken to the hospital. Their conditions are unknown at this stage, but officials "
           "said all three victims were reported as being awake, alert and able to communicate with the paramedics. DFR said crews "
           "did not get natural gas readings while on scene. CBS News Texas has reached out to Atmos Energy for comment.")
    title = "Explosion at Dallas apartment building under construction sends 3 people to the hospital, officials say"
    sents = _sentences(cbs, title=title)
    assert sents[0].startswith("Three people have been hospitalized following") and "on Wednesday evening" in sents[0], sents
    assert not any(s.startswith("Three people were hospitalized after") for s in sents), sents
    assert "Three people have been taken to the hospital." not in sents, sents
    assert any(s.startswith("Dallas Fire-Rescue crews were called") for s in sents), sents
    # "hospitalized" is "the hospital"; a light verb ("taken") adds nothing, a new fact ("died") does
    assert _similar("Three people were hospitalized after an explosion at a Dallas apartment building where crews were working.",
                    "Three people have been taken to the hospital.")
    assert _adds_nothing("Three people have been taken to the hospital.",
                         "Three people have been hospitalized following an explosion at an apartment building in Dallas.")
    assert not _adds_nothing("Fort Worth police said the man died.", "A man was shot in Fort Worth, police said.")
    # a dek that already names the day keeps its place; a weekday inside a name is not a day
    tues = ("A man was shot near a Fort Worth gas station on Tuesday night, police said. A man was shot near a gas station in "
            "Fort Worth on Tuesday night, according to police. Officers found him in the parking lot of the store on East "
            "Berry Street. He was taken to a hospital with injuries that are not life-threatening, police said.")
    assert _sentences(tues, title="Man shot near Fort Worth gas station")[0].startswith("A man was shot near a Fort Worth gas station")
    friday = ("Shoppers lined up early at Hulen Mall for the holiday sales this weekend. Shoppers lined up early for Black Friday "
              "deals at Hulen Mall in southwest Fort Worth this weekend, store managers said. The mall opened at 6 a.m. with "
              "doorbuster deals at several stores across the property.")
    assert _sentences(friday, title="Shoppers line up early at Hulen Mall")[0].startswith("Shoppers lined up early at Hulen Mall")
    # an accusation or a charge is a happening: a picture of it or none, never the airport it names
    fox4 = "Dallas janitorial company owner accused of bribing city official for Love Field, $35M contracts"
    assert happened(fox4)
    for t in ("Former Arlington coach charged in bribery scheme", "Fort Worth man facing charges after road rage crash",
              "Ex-council aide accused in kickback case"):
        assert happened(t), t
    for t in ("Dallas Love Field adds new nonstop flights for 2027", "Fort Worth approves janitorial contract for city hall"):
        assert not happened(t), t
    sp = plan_subject(fox4, "A Dallas business owner is charged with federal bribery for allegedly offering a city official over "
                            "$40,000 to win multi-million-dollar janitorial contracts, including one at Dallas Love Field.", "crime")
    assert "love-field" not in sp.entity_topics


def test_render_718_a_calendar_moment_without_its_picture_waits_two_hours(settings, tmp_path):
    """Dec 10, render 718: the calendar's "The Stockyards in December is a whole vibe" found no picture of the moment in renders
    716, 717 and 718 and was never remembered as tried, so every half-hourly render searched Commons and Openverse for it again."""
    import json
    from ftworthtv.session import record_posted, writer_failed
    from ftworthtv.state import State
    run_dir = tmp_path / "run718"
    run_dir.mkdir()
    (run_dir / "report.json").write_text(json.dumps({"skipped_by_writer": [
        {"id": "culture-stockyards-christmas-2026-1", "title": "The Stockyards in December is a whole vibe",
         "reason": "no picture of the moment that we may use"},
        {"id": "forecast-2026-12-10", "title": "Fort Worth forecast for Thursday, December 10",
         "reason": "a station's forecast already went out this morning"}]}), encoding="utf-8")
    assert [r[0] for r in writer_failed(run_dir)] == ["culture-stockyards-christmas-2026-1"]
    record_posted(run_dir, settings, {}, {})
    state = State(settings.state_path)
    assert state.tried("culture-stockyards-christmas-2026-1") and not state.tried("forecast-2026-12-10")


def test_render_719_rules(settings, now):
    """Dec 10, render 719: the Fort Worth Business Press's "Preneed Plan or Body Donation? A Consultant's Guide to Planning with
    Certainty", a consultant writing to "you" about "my clients" under a funeral pre-arrangement firm's tag, was drafted as
    business news over the downtown skyline, and its caption opened on the feed excerpt's cut-off "Both choices come from a
    good." (the article says "... from a good place.")."""
    from ftworthtv.filters import advice_column
    from ftworthtv.pipeline import run
    from ftworthtv.writer import _cut_short
    title = "Preneed Plan or Body Donation? A Consultant’s Guide to Planning with Certainty"
    summary = ("Purpose of this briefing You are weighing two paths: donating your body to science or putting a preneed funeral plan "
               "in place. Both choices come from a good. You are weighing two paths: donating your body to science or putting a "
               "preneed funeral plan in place. Both choices come from a good place. My job is to make sure the path you choose still "
               "protects your family if things do not go as planned. With body donation, the biggest risk is that the program may "
               "not accept your body when the time comes. When clients tell me they plan to donate, I ask one question: what "
               "happens if the program says no? Signing up as a donor shows what you intend. It does not guarantee anything.")
    assert advice_column(title, summary)
    assert advice_column("A Realtor's Guide to Buying in Fort Worth This Spring")
    assert advice_column("Planning for the unexpected", "When clients ask me about long-term care, I tell them the same thing: "
                                                        "your plan should start before you need it.")
    for t, s in (("Fort Worth lawyer sues city over towing fees", 'Attorney Jane Doe said "my clients were charged twice for the '
                  'same tow" and that you could see it on the receipts. You can read the filing on the court website.'),
                 ("A beginner's guide to the Fort Worth Stock Show and Rodeo", "The rodeo returns to Dickies Arena in January."),
                 ("Tarrant County approves consultant's contract for jail review", "Commissioners voted 4-1 on Tuesday."),
                 ("Fort Worth ISD adds counselors", "My job is to keep students safe, the superintendent told the board.")):
        assert not advice_column(t, s), t
    # the cut-off sentence goes; the sentence that finishes it is the one the article wrote
    sents = _sentences(summary, title=title)
    assert "Both choices come from a good." not in sents, sents
    assert _cut_short("Both choices come from a good.", ["Both choices come from a good.", "Both choices come from a good place."])
    assert not _cut_short("Police said.", ["Police said.", "Police said the man was taken to a hospital."])
    assert not _cut_short("A Tarrant County jury found the man not guilty of murder.",
                          ["A Tarrant County jury found the man not guilty of murder and not guilty of two counts of assault."])
    assert not _cut_short("Both choices are good ones for families.", ["Both choices come from a good place."])
    story = Story(id="preneed", source="Fort Worth Business Press", source_kind="rss", title=title, summary=summary,
                  url="https://fortworthbusiness.com/featured/preneed-plan-or-body-donation-a-consultants-guide-to-planning-with-certainty/",
                  published=now - timedelta(hours=1), category_hint="business", extra={"scope": "local"})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "preneed" and r.startswith("a professional's advice column") for s, r in report.dropped + report.skipped), \
        report.dropped


def test_render_720_a_dash_aside_that_points_at_this_goes():
    """Dec 10, render 720: the Fort Worth Report's "The gift of giving: Nonprofit provides Christmas cheer for children of
    incarcerated parents" opened its caption "Prison Fellowship sees 600 North Texas churches participate in its Christmas Angel
    Tree program — including this south Fort Worth parish.": the post never says which parish "this" one is."""
    from ftworthtv.writer import _POINTED_ASIDE_RE
    title = "The gift of giving: Nonprofit provides Christmas cheer for children of incarcerated parents"
    summary = ("Prison Fellowship sees 600 North Texas churches participate in its Christmas Angel Tree program — including this "
               "south Fort Worth parish. During the holidays, many children revel in gifts from loved ones. But for kids with "
               "incarcerated parents or caregivers, this time of year is often a reminder of the gaping hole in their lives. So when "
               "Lorena Costillo’s husband, who is serving time, got on the Prison Fellowship Angel Tree list two years ago, he was "
               "ecstatic. The national program allows for people in prison to give their children gifts despite their incarceration.")
    sents = _sentences(summary, title=title)
    assert sents[0] == "Prison Fellowship sees 600 North Texas churches participate in its Christmas Angel Tree program.", sents
    assert not any("this south Fort Worth parish" in s for s in sents), sents
    assert any("this time of year" in s for s in sents), sents          # "this time of year" is not a pointer
    assert (_POINTED_ASIDE_RE.sub("", "The program served 600 churches — including this south Fort Worth parish — and their "
                                      "families this month.") == "The program served 600 churches and their families this month.")
    for keep in ("The rodeo drew record crowds — including this year's biggest Saturday ever.",
                 "Stores opened early across Tarrant County — including this weekend, when malls open at 6 a.m.",
                 "Prison Fellowship works with 600 churches, including this south Fort Worth parish.",
                 "The district named three finalists — including Arlington ISD's Jane Doe."):
        assert _POINTED_ASIDE_RE.sub("", keep) == keep, keep


def test_render_721_a_show_down_the_street_from_bass_hall_gets_its_own_picture_or_none(settings, now):
    """Dec 10, render 721: the Fort Worth Business Press's "Experience the Nativity like never before 'Mystery of Magi's Gold' in
    FW this weekend" (a show at McDavid Studio, "located just down the street from Bass Performance Hall") was drafted for
    12:17 pm with the library's Bass Hall facade (topic:bass-hall). A place the story names only as a landmark near where it
    happens is not where it happens; "FW" (Fort Worth) had matched inside "D/FW airport"; the quote ended at "Magi's"; and
    with Bass Hall gone the culture story would have fallen back on the downtown skyline. A quoted show takes its own
    picture, its stage, or none."""
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, landmark_only, quoted_work, topics_for
    from ftworthtv.images.subject import _QUOTED_RE, entity_topics_for, plan_subject
    from ftworthtv.pipeline import run
    title = "Experience the Nativity like never before ‘Mystery of Magi’s Gold’ in FW this weekend"
    summary = ("Experience the Nativity like never before, from the same creative minds that brought North Texas multiple "
               "engagements of “Late Nite Catechism” and “‘Til Death Do Us Part.” “Sister’s Christmas Catechism: The Mystery of the "
               "Magi’s Gold,” powered by Broadway Direct, is at McDavid Studio in Fort Worth Dec. 10-13. The theater is located just "
               "down the street from Bass Performance Hall. The production is part of the 2026-2027 Irwin Steel Popular "
               "Entertainment Series lineup.")
    topics = topics_for(f"{title} {summary}".lower(), "culture", "local", title=title)
    assert "bass-hall" not in topics and not set(topics) & GENERIC_CITY_TOPICS, topics
    # the hall where the show is stays the hall; a hall named only as the way to find another place does not
    concert = "Fort Worth Symphony holiday concert at Bass Performance Hall"
    assert "bass-hall" in topics_for(f"{concert} the symphony plays friday at bass performance hall.".lower(), "culture", "local",
                                     title=concert)
    assert landmark_only(["bass performance hall"], " the theater is located just down the street from bass performance hall. ")
    assert landmark_only(["bass performance hall"], " a crash near bass performance hall closed commerce street. ")
    assert not landmark_only(["bass performance hall"], " the show is at bass performance hall, across from the garage. ")
    assert not landmark_only(["bass performance hall"], " a studio down the street from bass performance hall, and bass "
                                                        "performance hall itself hosts the opening night. ")
    # the quoted title runs to its closing quote, past the apostrophe in "Magi's"
    assert _QUOTED_RE.findall(title) == [("Mystery of Magi’s Gold", "")]
    assert quoted_work(title) and not quoted_work("Holiday happenings ‘yule’ look forward to across Fort Worth")
    # "FW" is Fort Worth, never a subject, and never the "FW" inside "D/FW"
    assert "dfw-airport" not in entity_topics_for(["FW"], "culture", title=title)
    assert "dfw-airport" in entity_topics_for(["DFW Airport"], "business", title="DFW Airport adds a new route to Tokyo")
    plan = plan_subject(title, summary, "culture")
    assert not {"FW", "Gold"} & set(plan.search_names) and "dfw-airport" not in plan.entity_topics, plan
    # a culture story with no quoted work still gets the city
    plain = "Holiday events fill downtown Fort Worth this weekend"
    assert set(topics_for(f"{plain} parades and markets downtown.".lower(), "culture", "local", title=plain)) & GENERIC_CITY_TOPICS
    story = Story(id="nativity", source="Fort Worth Business Press", source_kind="rss", title=title, summary=summary,
                  url="https://fortworthbusiness.com/entertainment/experience-the-nativity-like-never-before-mystery-of-magis-gold-in-fw-this-weekend/",
                  published=now - timedelta(hours=1), category_hint="culture",
                  extra={"scope": "local", "feed_tags": ["Entertainment & Sports", "Featured", "bass hall"]})
    settings.max_posts = 1
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.image.subject if d.image else None) for d in report.drafts]
    assert any(s.id == "nativity" and r == "no picture of the subject that we may use" for s, r in report.skipped), \
        (report.skipped, report.dropped)


def test_render_722_a_reaction_shares_the_news_not_the_county(settings):
    """Dec 10, render 722: CBS News Texas's "Family questions plea deal in fatal Arlington crash involving incoming Tarrant County
    DA" was skipped as a reaction to WFAA's "Tarrant County faces 'structural budget deficit' incoming County Judge says": the
    words the headlines shared were "incoming", "Tarrant" and "County". The family was reacting to the sentence FOX 4's post told
    the evening before; a reaction is matched on the news's own words, and two headlines naming different cities tell different
    news."""
    from ftworthtv.filters import same_reaction
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    title = "Family questions plea deal in fatal Arlington crash involving incoming Tarrant County DA"
    budget = "Tarrant County faces 'structural budget deficit' incoming County Judge says"
    sentence = "Arlington man receives 150 days in prison, 7 years' probation for causing fatal street racing crash"
    assert not same_reaction(title, "", budget)                          # the county and "incoming" are not the news
    assert same_reaction(title, "", sentence)                            # Arlington, fatal, crash
    # the reactions the rule was made for still match (render 469), and a plural possessive is its word ("Stars'")
    ice = "Dallas County Sheriff signs controversial agreement with ICE"
    assert same_reaction("Immigration advocates criticize Dallas County sheriff's agreement with ICE", "", ice)
    assert same_reaction("Immigration advocates raise concerns over Dallas County's ICE agreement", "", ice)
    assert same_reaction("Crews respond to fire at Weatherford Aerospace", "",
                         "Shelter in place order lifted after Weatherford Aerospace fire threatens chemical tanks")
    assert same_reaction("Mavs staying downtown raises questions about Dallas Stars' future", "",
                         "Plano weighs future Stars arena as exclusive talks end; Mavs choose downtown Dallas")
    # a city's name, "the", "amid" or "police" make no news in common, and another city's story is another story
    assert not same_reaction("2 pets die, 1 rescued as Fort Worth firefighters respond to multiple fires amid cold weather", "",
                             "Fort Worth ISD reports projected academic gains across grade levels amid state takeover")
    assert not same_reaction("Police, SWAT respond after woman found shot outside Arlington home; 1 in custody", "",
                             "Man found shot, killed near Stovall Park in Arlington")
    assert not same_reaction("APD SWAT responds to person barricaded inside southwest Austin home", "",
                             "Police, SWAT units responding after 1 shot by barricaded suspect in Arlington home")
    assert not same_reaction("Dallas ISD trustee criticizes district decision to close six schools amid $128M deficit", "",
                             "Which Arlington ISD schools could close? Committee discuss closures as enrollment declines")

    now = datetime(2026, 12, 10, 16, 42, tzinfo=timezone.utc)                    # Thursday, 10:42 am Central
    lead = ("A North Texas family is questioning whether justice was served after the driver accused of killing their mother in a "
            "high-speed crash accepted a plea deal Wednesday. Hamad was sentenced to 150 days in jail and seven years of probation "
            "for manslaughter.")
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["wfaa"] = {"at": "2026-12-09T12:55:00-06:00", "category": "politics", "scope": "local", "kind": "rss",
                                    "source": "WFAA", "title": budget,
                                    "url": "https://www.wfaa.com/article/news/politics/tarrant-county-judge-alisa-simmons-budget-deficit/"}
    state.save()
    settings.max_posts = 1

    def cbs(story_id: str) -> Story:
        return Story(id=story_id, source="CBS News Texas", source_kind="rss", title=title, summary=lead, category_hint="crime",
                     published=now - timedelta(hours=2), extra={"scope": "local"},
                     url=f"https://www.cbsnews.com/texas/news/arlington-deadly-crash-plea-deal-family-questions-{story_id}/")
    report = run(settings, now=now, stories=[cbs("a")], publisher_name="dryrun")
    assert not any(r.startswith("same news already posted") for _, r in report.skipped), report.skipped
    state = State(settings.state_path)
    state.data["posted"].pop("a", None)
    state.data["posted"]["fox4"] = {"at": "2026-12-09T20:55:00-06:00", "category": "crime", "scope": "local", "kind": "rss",
                                    "source": "FOX 4 Dallas-Fort Worth", "title": sentence,
                                    "url": "https://www.fox4news.com/news/arlington-man-receives-150-days-prison"}
    state.save()
    report = run(settings, now=now, stories=[cbs("b")], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "b" and r.startswith("same news already posted: Arlington man receives 150 days") for s, r in report.skipped), \
        report.skipped


def test_render_723_a_release_dated_by_the_calendar_is_the_incident_we_posted(settings):
    """Dec 10, render 723: the Fort Worth Police Department's "Homicide Investigation on 3900 Block of E. Belknap St." (lead: "On
    December 9, 2026, at approximately 2:10 a.m. ...") was drafted the day after FOX 4's "1 dead, 2 injured after stabbing inside
    Fort Worth bar restroom" (40's & Shorty's, 3918 E. Belknap St., 2:08 a.m.) went out: the release named no weekday, so its
    incident had no date and the check for releases about incidents we posted never ran."""
    from ftworthtv.filters import calendar_day
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    central = timezone(timedelta(hours=-6))
    published = datetime(2026, 12, 9, 12, 0, tzinfo=central)
    lead = ("FORT WORTH, TX - On December 9, 2026, at approximately 2:10 a.m., Central Division officers were dispatched to 3900 "
            "block of E. Belknap St. in reference to a reported stabbing.")
    assert calendar_day(lead, published).isoformat() == "2026-12-09"
    assert calendar_day("On Dec. 8 at about 11 p.m. officers responded", published).isoformat() == "2026-12-08"
    assert calendar_day("On Nov. 28th officers responded", published).isoformat() == "2026-11-28"
    assert calendar_day("A vigil is planned for Dec. 19 at the park", published) is None          # ahead of the release
    assert calendar_day("On Sept. 30, 2026, the city", published) is None                         # long before it
    assert calendar_day("In March 2025, the man was arrested", published) is None
    assert calendar_day("On December 31, officers responded", published) is None                  # last year's, long past
    assert calendar_day("On December 31, officers responded",
                        datetime(2027, 1, 2, 9, 0, tzinfo=central)).isoformat() == "2026-12-31"

    now = datetime(2026, 12, 10, 17, 12, tzinfo=timezone.utc)                    # Thursday, 11:12 am Central
    title = "Homicide Investigation on 3900 Block of E. Belknap St."
    posted = "1 dead, 2 injured after stabbing inside Fort Worth bar restroom"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["fox4"] = {"at": "2026-12-09T06:27:00-06:00", "category": "crime", "scope": "local", "kind": "rss",
                                    "source": "FOX 4 Dallas-Fort Worth", "title": posted,
                                    "url": "https://www.fox4news.com/news/1-dead-2-injured-after-stabbing-inside-fort-worth-bar-restroom"}
    state.save()
    settings.max_posts = 1

    def release(story_id: str, text: str, when: datetime = published) -> Story:
        return Story(id=story_id, source="Fort Worth Police Department", source_kind="rss", title=title, summary=text,
                     official=True, always_relevant=True, category_hint="crime", published=when, extra={"scope": "local"},
                     url=f"https://police.fortworthtexas.gov/news-articles/2026/Homicide_3900_block_E_Belknap_St_{story_id}")
    report = run(settings, now=now, stories=[release("fwpd", lead)], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "fwpd" and r.startswith("same news already posted: 1 dead, 2 injured after stabbing")
               for s, r in report.skipped), report.skipped
    # a stabbing the release dates after the day our post went out is another one
    later = lead.replace("On December 9, 2026, at approximately 2:10 a.m.", "On December 10, 2026, at approximately 1:30 a.m.")
    assert calendar_day(later, now - timedelta(hours=2)).isoformat() == "2026-12-10"
    report = run(settings, now=now, stories=[release("fwpd2", later, now - timedelta(hours=2))], publisher_name="dryrun")
    assert not any(s.id == "fwpd2" and r.startswith("same news already posted") for s, r in report.skipped), report.skipped


def test_render_728_a_sports_question_headline_is_the_writers_analysis(settings):
    """Dec 10, render 728: ESPN's "Is Cowboys' defense worse since Pettine replaced Parker as playcaller?" (FRISCO, Texas --
    "Whatever Dallas Cowboys coach Brian Schottenheimer thought would change ... it hasn't happened") was drafted as a sports
    text card: a beat writer's analysis, as ESPN's "To stay alive in NFC East, Cowboys need first back-to-back wins" was on
    Nov 24. A sports headline that ends by asking a yes-or-no question is analysis, picks or a column; news outside sports keeps
    its question."""
    from ftworthtv.filters import sports_question_column
    from ftworthtv.pipeline import run
    espn = "Is Cowboys' defense worse since Pettine replaced Parker as playcaller?"
    for t in (espn,
              "Will Joey Porter Jr. have to shadow Jaxon Smith-Njigba to keep Cowboys' playoff hopes alive?",
              "Cowboys fans celebrate big win, but is the defense ready for the Eagles?",
              "NFL coaches hot seat rankings: Is Mike McCarthy's job really safe? Are Cowboys looking for new HC?",
              "Is four-time World Series champ Bochy a HOF slam dunk?",
              "🤔 What's the matter with Kentucky? Is it a talent problem or a Mark Pope problem?",
              "Seven things Solak thinks: Do Chargers risk losing Justin Herbert? Should Dak Prescott request a trade?",
              "Early betting tips for NFL Week 13: Will Cowboys keep it competitive in Seattle?",
              "Can Matt Rhule end his ranked opponent win drought?"):
        assert sports_question_column(t), t
    for t in ("Cowboys' Joey Porter Jr. to shadow Seahawks' Jaxon Smith-Njigba on 'MNF?'",     # a report with a doubt in it
              "Who is Jason Eck? What to know about TCU's new head football coach",
              "TCU hires Jason Eck: Who is the Horned Frogs' new coach?",                       # who or what explains news
              "Is it over? Rangers' season ends with 5-2 loss in Houston",                       # the headline ends in news
              "Cowboys' defense allows 32.7 points a game since Pettine took over the playcalling",
              "Jake Oettinger has NHL-best 6th shutout in Stars' win over Maple Leafs"):
        assert not sports_question_column(t), t

    now = datetime(2026, 12, 10, 19, 42, tzinfo=timezone.utc)                    # Thursday, 1:42 pm Central
    summary = ("Dallas is still searching for answers on defense despite the playcaller change. FRISCO, Texas -- Whatever Dallas "
               "Cowboys coach Brian Schottenheimer thought would change when he took the playcalling duties away from defensive "
               "coordinator Christian Parker and gave them to senior defensive assistant Mike Pettine, it hasn't happened. In "
               "three games, against the Seattle Seahawks, Philadelphia Eagles and Tennessee Titans, the Cowboys' defense under "
               "Pettine has given up more points per game (32.7) than it had in the 10 games with Parker (26.6).")
    school = "Northwest ISD’s English learner population grew 154% in 5 years. Can schools keep up?"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    stories = [Story(id="espn", source="ESPN NFL", source_kind="rss", title=espn, summary=summary, category_hint="sports",
                     published=now - timedelta(hours=5), extra={"feed_title": "www.espn.com - NFL", "national": True},
                     url="https://www.espn.com/nfl/story/_/id/50733943/dallas-cowboys-pettine-christian-parker-playcaller"),
               Story(id="nisd", source="Fort Worth Report", source_kind="rss", title=school, category_hint="education",
                     summary=("Northwest ISD's population of students learning English grew 154% in five years, and the "
                              "district is hiring teachers certified in English as a second language to keep up."),
                     published=now - timedelta(hours=3),
                     url="https://fortworthreport.org/2026/12/10/northwest-isd-english-learner-population-grew/")]
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    assert not any(d.story.id == "espn" for d in report.drafts)
    assert any(s.id == "espn" and r.startswith("a sports analysis piece") for s, r in report.dropped), report.dropped
    assert not any(s.id == "nisd" and r.startswith("a sports analysis piece") for s, r in report.dropped + report.skipped)


def test_render_729_a_live_stream_page_is_not_a_story(settings):
    """Dec 10, render 729: NBC 5's "Coming Up: TCU to officially introduce Jason Eck as new head football coach" (lead: "The
    live press conference will appear in the player above when it begins.") was drafted for 2:26 pm, an hour after TCU's own
    "Tune In" post and NBC's stream of the introduction went out: a page that holds the outlet's player for a broadcast is not
    a story, and its "is set to" is stale by the time the post goes out."""
    from ftworthtv.filters import stream_page
    from ftworthtv.pipeline import run
    title = "Coming Up: TCU to officially introduce Jason Eck as new head football coach"
    lead = ("The live press conference will appear in the player above when it begins. TCU is set to officially introduce "
            "Jason Eck as its new head football coach on Thursday, Dec. 10. Eck joins the Horned Frogs after serving as head "
            "coach at the University of New Mexico, where he led the Lobos to a 10-2 record.")
    assert stream_page(title, lead)
    assert stream_page("TCU to officially introduce Jason Eck as new head football coach", lead)       # the lead alone
    assert stream_page(title)                                                                           # the label alone
    for t in ("Live: TCU holds presser after Sonny Dykes coach firing", "Tune In: Jason Eck Introductory Press Conference",
              "LIVE: Abbott to deliver remarks on border response amid wait for federal reimbursement",
              "Live now: Houston Mayor John Whitmire delivers 2026 State of the City address",
              "STREAMING NOW | Watch the 2026 Lombardi Award ceremony live from Houston"):
        assert stream_page(t), t
    assert stream_page("Fort Worth police update on officer shooting",
                       "The news conference is scheduled for 3 p.m. and will stream live in the player above.")
    for t, s in (("TCU introduces Jason Eck as its new head football coach",
                  "Watch the full press conference in the player above. Jason Eck said Thursday he wants ..."),   # news + clip
                 ("WATCH: Fan shoves Luka Doncic after wristband thrown following Spurs-Lakers game", ""),
                 ("LIVE COVERAGE | 4 deputies among 8 patients, suspect dead in Montgomery County shooting", ""),
                 ("Live-Action How to Train Your Dragon 2 Movie Gets First Trailer", ""),
                 ("Coming up roses: Fort Worth Botanic Garden's rose garden reopens", ""),
                 ("Upcoming: Fort Worth's Parade of Lights returns downtown Sunday", ""),
                 ("The trial will be closely watched when it begins in March", "")):
        assert not stream_page(t, s), t

    now = datetime(2026, 12, 10, 20, 12, tzinfo=timezone.utc)                    # Thursday, 2:12 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 1
    story = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead, category_hint="sports",
                  published=now - timedelta(hours=1, minutes=46), extra={"feed_title": "NBC 5 Dallas-Fort Worth"},
                  url="https://www.nbcdfw.com/news/sports/tcu-jason-eck-new-head-football-coach/4117047/")
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "nbc" and r.startswith("a live-stream page") for s, r in report.dropped), report.dropped


def test_render_730_a_history_of_the_ballparks_is_a_feature(settings):
    """Dec 10, render 730: MLB.com's "A history of the Rangers' home ballparks" ("Since the Senators became the Rangers and
    moved down to North Texas in 1972, the organization has cycled through three ballparks in Arlington") was drafted as DFW
    sports with the library's Globe Life Field photo: "The history of ..." already read as a feature, "A history of ..." did
    not."""
    from ftworthtv.filters import evergreen_explainer
    from ftworthtv.pipeline import run
    title = "A history of the Rangers' home ballparks"
    for t in (title, "A brief history of MLB strikes and lockouts amid the 10th work stoppage in modern league history",
              "An oral history of the Rangers' 2011 World Series", "A short history of Fort Worth's Christmas lights",
              "The history of Heisman hype, from billboards and bandages to popcorn and pancakes"):
        assert evergreen_explainer(t), t
    for t in ("A history of flooding has residents worried about new Fort Worth development",
              "A history of violence: Suspect in Fort Worth shooting had prior arrests",
              "'History Of Violence': First Look At German Adaptation Of Hit French Novel",
              "Rangers make history with new ballpark deal", "TCU's history-making season ends in Big 12 title game"):
        assert not evergreen_explainer(t), t

    now = datetime(2026, 12, 10, 20, 43, tzinfo=timezone.utc)                    # Thursday, 2:43 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 1
    story = Story(id="mlb", source="Texas Rangers (MLB.com)", source_kind="rss", title=title, category_hint="sports",
                  summary=("Since the Senators became the Rangers and moved down to North Texas in 1972, the organization "
                           "has cycled through three ballparks in Arlington."),
                  published=now - timedelta(hours=1, minutes=50), extra={"feed_title": "Rangers News"},
                  url="https://www.mlb.com/rangers/news/rangers-ballpark-history")
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "mlb" and r.startswith("an evergreen explainer") for s, r in report.dropped), report.dropped


def test_render_731_a_headline_that_keeps_back_which_stadium(settings):
    """Dec 10, render 731: WFAA's "This North Texas stadium was named a host venue for the 2027 Concacaf Gold Cup" came with
    only its dek ("The Gold Cup will serve as a qualifying entry into the 2028 Copa America tournament ...") and was drafted
    as a DFW sports text card that never said which stadium."""
    from ftworthtv.filters import unnamed_place
    from ftworthtv.pipeline import run
    title = "This North Texas stadium was named a host venue for the 2027 Concacaf Gold Cup"
    dek = ("The Gold Cup will serve as a qualifying entry into the 2028 Copa America tournament, which is set to be hosted in "
           "the U.S. again.")
    assert unnamed_place(title, dek) == "stadium"
    assert unnamed_place("This holiday light show raises money for a children's hospital in North Texas",
                         "The drive-thru display has more than a million lights, and the proceeds go to Cook Children's.") \
        == "light show"
    assert unnamed_place("This Fort Worth restaurant just made a national best-of list",
                         "The family-owned spot has served the same recipes since 1972.") == "restaurant"
    assert unnamed_place("These Tarrant County schools earned perfect scores", "The state released its ratings Thursday.") \
        == "school"
    assert unnamed_place("This North Texas Stadium Was Named A Host Venue For The 2027 Concacaf Gold Cup", dek) == "stadium"
    for t, s in ((title, "Texas Health Mansfield Stadium will host group-stage matches next summer."),
                 ("This Southwest Christian School senior explores Fort Worth through community service",
                  "She has volunteered at a dozen places across the city this year."),
                 (title, "The Mansfield stadium opened in 2025 and seats 6,000."),
                 ("This Fort Worth restaurant just made a national best-of list", "Joe T. Garcia's was the only one in town."),
                 ("This Fort Worth park is getting a $10 million makeover", "Gateway Park will get new trails and a dog park."),
                 ("These Tarrant County schools earned perfect scores", "Keller ISD had three of them."),
                 ("This Arlington teen started a new homecoming tradition for classmates without mums", ""),
                 ("These Fort Worth volunteers deliver food to students they'll never meet", ""),
                 ("This teen built a park for his neighborhood", ""),
                 ("This is the most-liked TikTok video of 2026 in the U.S.", ""),
                 ("'This is an emergency.' Cities brace for Medicaid cuts with disaster plans", ""),
                 ("This weekend's best events in Fort Worth", ""),
                 ("This Christmas, Fort Worth's oldest church opens its doors to everyone", "")):
        assert unnamed_place(t, s) == "", t

    now = datetime(2026, 12, 10, 21, 13, tzinfo=timezone.utc)                    # Thursday, 3:13 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 1
    story = Story(id="wfaa", source="WFAA Sports", source_kind="rss", title=title, category_hint="sports", summary=dek,
                  published=now - timedelta(hours=3, minutes=43), extra={"feed_title": "WFAA RSS Feed: sports"},
                  url="https://www.wfaa.com/article/sports/soccer/2027-concacaf-gold-cup/287-24b569dd")
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "wfaa" and r.startswith("a teaser headline that keeps back which stadium") for s, r in report.skipped), \
        (report.skipped, report.dropped)


def test_render_733_a_season_diagnosis_and_an_ap_celebrity_interview_are_not_news(settings):
    """Dec 10, render 733: NBC 5's (the AP's) "Cowboys can't seem to fix their defense as another season slips away" and the AP's
    interview "Grapevine's Mckenna Grace outgrows playing the younger version of other actors" were both drafted as sports text
    cards; the second for "stars" ("played the kid versions of other stars") alone."""
    from ftworthtv.filters import entertainment_interview, infer_category, sports_diagnosis_column
    from ftworthtv.pipeline import run
    cowboys = "Cowboys can't seem to fix their defense as another season slips away"
    for t in (cowboys, "Mavericks can't seem to find a closer", "Rangers' bullpen falters again as another season slips away"):
        assert sports_diagnosis_column(t), t
    for t in ("Rangers' playoff hopes slip away with 5-3 loss to Astros", "Cowboys fix their defense, beat Eagles 24-17",
              "TCU names Jason Eck head coach", "Seems like yesterday: Fort Worth marks 50 years of the Stockyards"):
        assert not sports_diagnosis_column(t), t

    grace_title = "Grapevine's Mckenna Grace outgrows playing the younger version of other actors"
    grace_summary = ("McKenna Grace once played the kid versions of other stars; now, she tells the AP what it took to step into "
                     "her own stardom. Mckenna Grace says she developed “a little bit of a complex” after spending chunks of her "
                     "early career in childhood flashback roles.")
    grace_url = ("https://www.nbcdfw.com/entertainment/entertainment-news/mckenna-grace-outgrows-playing-the-younger-version-of-"
                 "other-actors/4117001/")
    assert entertainment_interview(grace_title, grace_summary, grace_url)
    assert not entertainment_interview("Fort Worth police to add 50 officers next year",
                                       "Chief Eddie Garcia told The Associated Press the department's role will grow.",
                                       "https://www.nbcdfw.com/news/local/fort-worth-police-officers/4117002/")
    assert not entertainment_interview("Leon Bridges plays Dickies Arena Friday", "The Fort Worth singer's tour stops at home.",
                                       "https://www.nbcdfw.com/entertainment/the-scene/leon-bridges/4117003/")
    assert infer_category(Story(id="g", source="NBC 5 DFW", source_kind="rss", title=grace_title, summary=grace_summary,
                                url=grace_url)) != "sports"
    for t in ("Stars beat Blues 3-2 in overtime", "Robertson scores twice as the Stars top the Predators"):
        assert infer_category(Story(id="s", source="NBC 5 DFW", source_kind="rss", title=t, summary="",
                                    url="https://example.com/x")) == "sports", t

    now = datetime(2026, 12, 10, 22, 13, tzinfo=timezone.utc)                    # Thursday, 4:13 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    stories = [
        Story(id="ap-cowboys", source="NBC 5 DFW", source_kind="rss", title=cowboys,
              summary=("Dallas revamped the defense, changed play-calling and added new starters. The results still are not "
                       "there as the season slips away. Jerry Jones, who usually errs on the side of optimism with his Dallas "
                       "Cowboys during training camp, cautioned against expecting too much from the overhaul of one of the "
                       "NFL's worst defenses."),
              published=now - timedelta(minutes=51), extra={"feed_title": "NBC 5 Dallas-Fort Worth"},
              url="https://www.nbcdfw.com/news/sports/blue-star/cowboys-cant-seem-to-fix-their-defense/4117161/"),
        Story(id="ap-grace", source="NBC 5 DFW", source_kind="rss", title=grace_title, summary=grace_summary,
              published=now - timedelta(hours=4, minutes=59), extra={"feed_title": "NBC 5 Dallas-Fort Worth"}, url=grace_url),
    ]
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "ap-cowboys" and r.startswith("a sports analysis piece (the writer's diagnosis") for s, r in report.dropped), \
        report.dropped
    assert any(s.id == "ap-grace" and r.startswith("a celebrity's interview with the AP") for s, r in report.dropped), report.dropped


def test_render_735_a_school_acronym_photo_must_name_the_school(settings, monkeypatch):
    """Dec 10, render 735: WFAA's "SMU extends Nike deal, launches first-of-its-kind 'Nike 101' course" searched "SMU" and drew
    Flickr's "SMU Kwa Geok Choo law library" (Singapore Management University's law library, in Singapore): SMU is a known
    subject, so it skipped the bare-acronym context check, and the file only had to say "SMU"."""
    from ftworthtv.images import providers
    from ftworthtv.images.subject import SCHOOL_ACRONYM_WORDS, plan_subject, provider_queries
    t = "SMU extends Nike deal, launches first-of-its-kind 'Nike 101' course"
    lead = ("The five-year partnership renewal includes a unique class debuting in spring 2027 that will feature guest lectures "
            "from Nike executives.")
    for category in ("other", "business", "sports"):
        pairs = [q for q, lab in provider_queries(plan_subject(t, lead, category), t, category) if lab == "entity:smu"]
        assert pairs and all(SCHOOL_ACRONYM_WORDS["smu"] in q[2] for q in pairs), (category, pairs)
    # the other schools with the page's universities' initials: TCU, UNT, UTA
    for title, label, school in (("TCU announces new dean for its business school", "entity:tcu", "tcu"),
                                 ("UNT opens new engineering research building", "entity:unt", "unt"),
                                 ("UTA breaks ground on new residence hall", "entity:uta", "uta")):
        pairs = [q for q, lab in provider_queries(plan_subject(title, "", "community"), title, "community") if lab == label]
        assert pairs and all(SCHOOL_ACRONYM_WORDS[school] in q[2] for q in pairs), (title, pairs)
    # an acronym the library does not know keeps the headline-context check
    cma = "CMA Awards 2026: Lainey Wilson takes entertainer of the year"
    pairs = [q for q, lab in provider_queries(plan_subject(cma, "", "culture"), cma, "culture", people_allowed=True)
             if lab == "entity:cma"]
    assert all(not any(SCHOOL_ACRONYM_WORDS["smu"] == w for w in q[2]) for q in pairs)

    def cand(i, title, url):
        return providers.PhotoCandidate(id=f"openverse-{i}", url=f"https://live.staticflickr.com/x/{i}.jpg",
                                        credit="Photo: A (Public Domain) via Flickr", license="openverse-cc",
                                        provider="openverse", source_url=url, title=title, alt=title, width=1024, height=505)
    singapore = cand(1, "SMU Kwa Geok Choo law library", "https://www.flickr.com/photos/171425013@N02/49053391232")
    halifax = cand(2, "SMU campus", "https://www.flickr.com/photos/1/2")
    dallas = cand(3, "SMU Dallas Hall in the fall", "https://www.flickr.com/photos/1/3")
    pairs = [q for q, lab in provider_queries(plan_subject(t, lead, "other"), t, "other") if lab == "entity:smu"]
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[singapore, halifax]]))
    assert providers.find_photo(pairs, settings, fallback=False, story_text=f"{t} {lead}", headline=t) is None
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[singapore, halifax, dallas]]))
    found = providers.find_photo(pairs, settings, fallback=False, story_text=f"{t} {lead}", headline=t)
    assert found is not None and found.id == "openverse-3"
    # the school's full name, its team or its stadium say which school it is too
    for title in ("Southern Methodist University (SMU) 2019", "SMU Mustangs football", "SMU Gerald J. Ford Stadium"):
        good = cand(4, title, "https://www.flickr.com/photos/1/4")
        monkeypatch.setattr(providers, "_search_each", lambda q, s, good=good: iter([[singapore, good]]))
        found = providers.find_photo(pairs, settings, fallback=False, story_text=f"{t} {lead}", headline=t)
        assert found is not None and found.id == "openverse-4", title


def test_render_735_a_police_dog_nonprofit_is_not_crime():
    """Dec 10, render 735: NBC 5's "From shelter dogs to police K9s: North Texas nonprofit gives overlooked pups a second chance"
    was filed as crime for "police" alone and held back by the crime cap; a crime word still makes a police dog's story crime."""
    from datetime import datetime, timezone
    from ftworthtv.filters import infer_category
    from ftworthtv.models import Story

    def cat(title, summary=""):
        return infer_category(Story(id="k9", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary,
                                    url="https://www.nbcdfw.com/news/local/k9/1/", published=datetime(2026, 12, 10, 23, 5, tzinfo=timezone.utc)))
    assert cat("From shelter dogs to police K9s: North Texas nonprofit gives overlooked pups a second chance",
               "A North Texas nonprofit is rescuing shelter dogs and training them to become police K9s.") == "community"
    assert cat("Fort Worth police K-9 retires after eight years on the force") != "crime"
    assert cat("Arlington nonprofit donates bulletproof vests to police dogs") != "crime"
    # a crime word in the headline or the story still files it as crime
    assert cat("Police K9 helps arrest burglary suspect in north Fort Worth") == "crime"
    assert cat("Police dog shot during standoff in Arlington") == "crime"
    assert cat("Fort Worth police arrest man after chase") == "crime"


def test_render_736_another_citys_arts_institution_is_not_a_sports_card(settings):
    """Dec 10, render 736: NBC 5's "As Dallas plans a new Mavericks arena, what comes next for The Black Academy of Arts and
    Letters?" (the founder of a Dallas cultural institution on its future home) was filed as sports for "Mavericks" alone and
    drafted as a sports text card: it is the arts, and another city's arts institution is that city's story."""
    from ftworthtv.filters import another_citys_community_feature, infer_category
    from ftworthtv.pipeline import run
    title = "As Dallas plans a new Mavericks arena, what comes next for The Black Academy of Arts and Letters?"
    summary = ("Founder Curtis King is optimistic that downtown Dallas’ transformation will include a permanent home for the cultural "
               "institution. As downtown Dallas prepares for a transformation that could bring a new convention center and Mavericks "
               "arena, the founder of one of the city's longtime cultural institutions is looking toward a future where sports and "
               "the arts can thrive side by side. For four decades, The Black Academy of Arts and Letters called the area near "
               "Dallas' Memorial Auditorium home. The Black Academy of Arts and Letters relocated to the former Women's Museum "
               "building at Fair Park in 2025.")
    url = ("https://www.nbcdfw.com/news/local/as-dallas-plans-a-new-mavericks-arena-what-comes-next-for-the-black-academy-of-arts-"
           "and-letters/4117242/")
    assert infer_category(Story(id="b", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary, url=url)) == "culture"
    # a game is still sports, and the arena deal itself is not an arts story
    for t in ("Mavericks beat Nuggets 120-110 behind Flagg's 31", "Dallas advances $3.2 billion Mavericks arena deal downtown"):
        assert infer_category(Story(id="s", source="NBC 5 DFW", source_kind="rss", title=t, summary="",
                                    url="https://example.com/x")) == "sports", t
    assert infer_category(Story(id="p", source="Fort Worth Report", source_kind="rss",
                                title="Fort Worth's performing arts center plans a new season",
                                summary="The cultural institution announced its lineup.", url="https://example.com/y")) == "culture"
    # ours stays: a Fort Worth arts institution, or one the headline ties to the region
    assert another_citys_community_feature(title)
    assert not another_citys_community_feature("Fort Worth's Black Academy of Arts and Letters exhibit opens at the Modern")
    assert not another_citys_community_feature("North Texas arts groups brace for cuts")

    now = datetime(2026, 12, 10, 23, 42, tzinfo=timezone.utc)                    # Thursday, 5:42 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    stories = [Story(id="nbc-academy", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary, url=url,
                     published=now - timedelta(minutes=40), extra={"feed_title": "NBC 5 Dallas-Fort Worth"})]
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "nbc-academy" and r == "another city's arts or culture feature" for s, r in report.dropped), report.dropped


def test_render_738_a_generic_actor_and_verb_are_not_a_shared_topic(settings):
    """Dec 10, render 738: WFAA's YouTube "Fort Worth nonprofit provides free veterinary care to pets of unhoused people" was
    dropped as "a video of a story already posted" for the morning's Fort Worth Report post "The gift of giving: Nonprofit
    provides Christmas cheer for children of incarcerated parents": the two shared only "nonprofit provides", a generic actor
    and a generic verb, and are two different stories."""
    from ftworthtv.filters import filter_stories, same_topic_phrase
    from ftworthtv.state import State
    posted = "The gift of giving: Nonprofit provides Christmas cheer for children of incarcerated parents"
    vets = "Fort Worth nonprofit provides free veterinary care to pets of unhoused people"
    repeat = "Fort Worth nonprofit brings Christmas cheer to children of incarcerated parents"
    assert not same_topic_phrase(vets, posted)
    assert not same_topic_phrase("Arlington group hosts holiday toy drive", "Fort Worth group hosts job fair for veterans")
    # a video of the same story still shares its topic phrase, and the repeats of Dec 1-10 still match
    assert same_topic_phrase(repeat, posted)
    assert same_topic_phrase("Panther Island groundbreaking ceremony", "Fort Worth's Panther Island hosting groundbreaking today")
    assert same_topic_phrase("Fort Worth Mayor Mattie Parker gives State of the City address | NBCDFW",
                             "Fort Worth Mayor Mattie Parker will deliver her last state of the city speech")
    assert same_topic_phrase("Full interview: Fort Worth Police Chief Eddie Garcia discusses changes to FWPD's pursuit policy",
                             "Fort Worth police tighten pursuit policy to reduce risk without compromising crimefighting ability")

    tz = timezone(timedelta(hours=-6))
    now = datetime(2026, 12, 10, 18, 43, tzinfo=tz)                               # Thursday, 6:43 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data = {"posted": {"c6088b6658d80470": {"at": "2026-12-10T11:02:00-06:00", "title": posted, "category": "community",
                                                  "scope": "local", "kind": "rss", "source": "Fort Worth Report"}}}
    state.save()

    def video(sid, title):
        return Story(id=sid, source="WFAA", source_kind="video", title=title, summary="", url=f"https://www.youtube.com/watch?v={sid}",
                     published=now - timedelta(hours=1), image_policy="none", weight=0.7,
                     extra={"video_id": sid, "channel": "WFAA", "handle": "@WFAA8", "feed_title": "WFAA"})
    kept, dropped = filter_stories([video("vets", vets), video("repeat", repeat)], settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert not reasons.get("vets", "").startswith("a video of a story already posted"), reasons
    assert reasons.get("repeat", "").startswith("a video of a story already posted"), reasons


def test_render_740_animals_in_the_cold_are_not_a_weather_story(settings):
    """Dec 10, render 740: CBS Texas's "9 newborn puppies barely survive after being abandoned in cooler outside North Texas
    shelter" (The Colony) was filed as weather for its lead's "29-degree weather" and "freezing temperatures" and drafted with
    the downtown Fort Worth skyline, the weather beat's picture. The cold is what the puppies went through: the story is the
    animals', and their abandonment and rescue is a happening, which takes a picture of it or none."""
    from ftworthtv.filters import infer_category
    from ftworthtv.images.subject import happened
    from ftworthtv.pipeline import run
    title = "9 newborn puppies barely survive after being abandoned in cooler outside North Texas shelter"
    summary = ("The puppies, believed to be just hours old, spent nine hours inside a closed cooler in 29-degree weather before being "
               "rescued. Nine newborn puppies believed to be just hours old narrowly survived after someone abandoned them inside a "
               "closed cooler outside a North Texas animal shelter, leaving them in freezing temperatures for nine hours, according "
               "to Friends of The Colony Animal Services. In a Facebook post Wednesday , the group said someone left the puppies "
               "outside the shelter around 1 a.m. as temperatures dropped to 29 degrees. All nine puppies survived and are now doing "
               "well in the care of Dallas DogRRR , an animal rescue organization.")
    url = "https://www.cbsnews.com/texas/news/newborn-puppies-abandoned-cooler-freezing-temperatures-the-colony-texas/"
    assert infer_category(Story(id="p", source="CBS News Texas", source_kind="rss", title=title, summary=summary, url=url,
                                extra={"scope": "dfw"})) == "community"
    assert happened(title)
    # the weather stays weather: a headline that names it, or a people's shelter in the cold
    for t, s in (("Fort Worth prepared to provide emergency overflow shelter as cold settles in",
                  "Temperatures will drop below freezing tonight, and the city will open its overflow shelter."),
                 ("Warmer than average in North Texas to start meteorological winter",
                  "Temperatures will run above normal this week, with highs in the 70s and no rain in the forecast."),
                 ("Keep pets inside as freezing temperatures arrive tonight", "Temperatures will fall to 25 degrees by morning.")):
        assert infer_category(Story(id="w", source="NBC 5 DFW", source_kind="rss", title=t, summary=s,
                                    url="https://example.com/w")) == "weather", t
    # an adoption drive or an old rail line is no happening
    assert not happened("Fort Worth Animal Care and Control waives adoption fees this weekend")
    assert not happened("Abandoned rail line becomes a hike-and-bike trail in Haltom City")

    now = datetime(2026, 12, 11, 1, 43, tzinfo=timezone.utc)                     # Thursday, 7:43 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    stories = [Story(id="cbs-puppies", source="CBS News Texas", source_kind="rss", title=title, summary=summary, url=url,
                     published=now - timedelta(minutes=55), extra={"feed_title": "Home - CBS Texas", "scope": "dfw"})]
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.copy.category) for d in report.drafts]
    assert ("cbs-puppies", "no picture of the subject that we may use") in [(s.id, r) for s, r in report.skipped], \
        (report.skipped, report.dropped)


def test_render_865_the_cold_animals_were_left_in_is_their_circumstance(settings):
    """Dec 14, render 865: CBS Texas's follow-up "Left in a cooler in the freezing cold, 9 newborn North Texas puppies are now
    getting a second chance" named the cold in its headline, so the render 740 rule let it stay weather, and it was drafted for
    2:25 pm with the frost beat's picture (frosted trees over a pond in Hannover). What the animals were left in or lived through
    is their circumstance; advice for the cold, and the cold that is coming, stay the weather's."""
    from ftworthtv.filters import infer_category
    from ftworthtv.pipeline import run

    def category(title, summary):
        return infer_category(Story(id="c", source="CBS News Texas", source_kind="rss", title=title, summary=summary,
                                    url="https://example.com/c", extra={"scope": "dfw"}))
    title = "Left in a cooler in the freezing cold, 9 newborn North Texas puppies are now getting a second chance"
    summary = ("All nine newborn puppies that barely survived nine hours in freezing temperatures last week are now receiving "
               "round-the-clock care in foster homes. All nine newborn puppies that narrowly survived after being abandoned inside a "
               "cooler in freezing temperatures outside a North Texas animal shelter last week are now being bottle-fed and cared "
               "for in foster homes, a rescue organization told CBS News Texas on Monday. The puppies, five boys and four girls, "
               "have been placed with four experienced bottle-feeding foster homes through Dallas DogRRR.")
    url = "https://www.cbsnews.com/texas/news/newborn-puppies-abandoned-cooler-the-colony-texas-foster-care-update/"
    assert category(title, summary) == "community"
    # the same litter in the other outlets' words
    for t in ("9 puppies survive freezing temperatures in The Colony",
              "Nine newborn puppies rescued after being abandoned outside North Texas animal shelter in freezing temperatures"):
        assert category(t, "Someone left nine newborn puppies in a cooler outside the shelter as temperatures dropped to 29 "
                           "degrees.") == "community", t
    # advice for the cold, the cold that is coming and a storm that hurt animals stay the weather's; a fire in the cold, the fire's
    for t, s in (("Protect Your Pets, Plants and Pipes During Freezing Temperatures",
                  "Temperatures will drop below freezing tonight; bring pets inside and cover plants."),
                 ("Keep pets inside as freezing temperatures arrive tonight", "Temperatures will fall to 25 degrees by morning."),
                 ("Tornado destroys East Texas home, injures horses",
                  "A tornado tore through the county overnight, the weather service confirmed.")):
        assert category(t, s) == "weather", t
    assert category("2 pets die, 1 rescued as Fort Worth firefighters respond to multiple fires amid cold weather",
                    "Firefighters battled several house fires overnight as temperatures dropped below freezing.") == "breaking"

    now = datetime(2026, 12, 14, 20, 12, tzinfo=timezone.utc)                    # Monday, 2:12 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    stories = [Story(id="cbs-puppies-foster", source="CBS News Texas", source_kind="rss", title=title, summary=summary, url=url,
                     published=now - timedelta(minutes=13), extra={"feed_title": "Home - CBS Texas", "scope": "dfw"})]
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.copy.category) for d in report.drafts]
    assert ("cbs-puppies-foster", "no picture of the subject that we may use") in [(s.id, r) for s, r in report.skipped], \
        (report.skipped, report.dropped)


def test_render_866_a_forecast_that_opens_on_this_mornings_start_is_spent_from_noon(settings):
    """Dec 14, render 866: CBS's "Cool, breezy, cloudy Monday in store for North Texas" was republished at 2:23 pm with its
    morning text ("Monday in North Texas is off to a chilly, windy start, with lows dipping into the 30s. ... Monday,
    temperatures will climb into the mid-40s by lunchtime ...") and drafted for 2:57 pm. A forecast that opens on how today is
    starting was written for the morning: from noon the pipeline skips it and the queue flags it. From 5 pm, when the writer
    rebuilds the caption from tonight and the days ahead, the "However, winds ..." and "... throughout the day" that carried on
    the spent morning go with it."""
    import inspect
    from zoneinfo import ZoneInfo
    from ftworthtv import pipeline, session
    from ftworthtv.filters import infer_category
    from ftworthtv.pipeline import run
    from ftworthtv.writer import drop_spent_day, spent_morning_start, write_copy
    title = "Cool, breezy, cloudy Monday in store for North Texas"
    summary = ("Monday in North Texas is off to a chilly , windy start, with lows dipping into the 30s. However, winds from the "
               "northwest gusting up to 20 mph make it feel more like the 20s. Monday, temperatures will climb into the mid-40s by "
               "lunchtime and reach 50 degrees in the afternoon. Expect decreasing winds and cloud cover throughout the day. Tuesday "
               "morning will be freezing, quite literally. Be sure to protect your pets, pipes, plants and friends. There will be "
               "abundant sunshine, allowing temperatures to climb to average in the afternoon. Winds will be from the northwest "
               "around 5 to 10 mph. Wednesday will be warmer than average and windy due to compressional heating and a tight "
               "pressure gradient ahead of an approaching cold front. The cold front will bring dry weather, but it will be very "
               "windy. Winds could gust up to 40 mph at times. The next cold front is expected to arrive Friday into…")
    url = "https://www.cbsnews.com/texas/news/north-texas-dfw-forecast-weather-12-14-2026/"
    tz = ZoneInfo("America/Chicago")
    at = lambda h, m=0: datetime(2026, 12, 14, h, m, tzinfo=tz)                  # Dec 14 is a Monday

    def story(published):
        s = Story(id="cbs-monday-forecast", source="CBS News Texas", source_kind="rss", title=title, summary=summary, url=url,
                  published=published, extra={"feed_title": "Home - CBS Texas", "scope": "dfw"})
        s.category = infer_category(s)
        return s
    assert story(at(14, 23)).category == "weather"
    copy, _ = write_copy(story(at(14, 23)), settings, at(14, 43), force_template=True)
    assert copy.caption.startswith("Monday in North Texas is off to a chilly, windy start"), copy.caption
    assert spent_morning_start(copy.caption, at(14, 57)).startswith("Monday in North Texas is off to a chilly, windy start")
    assert spent_morning_start(copy.caption, at(11, 50)) == ""                 # still the morning it was written for
    assert spent_morning_start("North Texas is off to a cool and breezy start to Monday, but temperatures will climb.", at(13))
    assert spent_morning_start("We're off to a frosty start this morning with temperatures in the 20s.", at(12, 5))
    # another day's start, a coming start, a longer stretch's start, tonight in the same sentence: not this morning's
    for text in ("Tuesday is off to a frigid start, with lows in the teens.", "Tuesday will be off to a frigid start.",
                 "North Texas is off to a dry start to the year.", "Expect a wet start to Thursday.",
                 "It's off to a chilly start, and tonight will be colder.", "The Mavericks are off to a 10-3 start this season."):
        assert spent_morning_start(text, at(15)) == "", text
    assert "spent_morning_start(copy.caption" in inspect.getsource(pipeline)
    assert "spent_morning_start(draft.copy.caption" in inspect.getsource(session.build_manifest)

    # rendered at 2:43 pm it is skipped; at 11:43 am the same forecast is still the day's
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    report = run(settings, now=at(14, 43).astimezone(timezone.utc), stories=[story(at(14, 23))], publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.copy.caption) for d in report.drafts]
    assert any(s.id == "cbs-monday-forecast" and r.startswith("a forecast written for this morning, going out after noon")
               for s, r in report.skipped), (report.skipped, report.dropped)
    morning = run(settings, now=at(11, 43).astimezone(timezone.utc), stories=[story(at(5, 30))], publisher_name="dryrun")
    assert [d.story.id for d in morning.drafts] == ["cbs-monday-forecast"], (morning.skipped, morning.dropped)

    # from 5 pm the evening caption opens on tomorrow, without the sentences that carried on the spent morning
    evening, _ = write_copy(story(at(14, 23)), settings, at(17, 30), force_template=True)
    assert evening.caption.startswith("Tuesday morning will be freezing, quite literally."), evening.caption
    assert "However" not in evening.caption and "throughout the day" not in evening.caption, evening.caption
    assert drop_spent_day(["Today will be cloudy.", "However, winds gust to 20 mph.", "Tonight, lows fall to 25."], at(18)) == \
        ["Tonight, lows fall to 25."]
    assert drop_spent_day(["Today will be cloudy.", "But tonight will be colder."], at(18)) == ["But tonight will be colder."]
    assert drop_spent_day(["Today will be cloudy.", "Expect decreasing winds throughout the day.",
                           "Rain returns through the day Wednesday."], at(18)) == ["Rain returns through the day Wednesday."]
    assert drop_spent_day(["Today will be cloudy.", "However, winds gust to 20 mph."], at(16)) == \
        ["Today will be cloudy.", "However, winds gust to 20 mph."]


def test_render_874_the_group_keeps_the_sentence_that_names_it(settings):
    """Dec 14, render 874. The Fort Worth Report's "Unplanned air pollution events in the state decreased by half. How did North
    Texas fare?" dropped "A report from the Environment Texas Research & Policy Center shared Dec. 8 showed ..." for its length
    (232 characters) and kept "Advocates with the group attribute the decline to increased state enforcement for air quality
    violators.": on our page, which group was never said. "The group" points back at the sentence that named it, as "The
    request" does: that sentence may run 40 characters long to stay, and when it goes all the same, so does the sentence that
    points back at it."""
    from ftworthtv.writer import _GROUP_REF_RE, _ORG_NAME_RE, _names_dropped_group, write_copy
    title = "Unplanned air pollution events in the state decreased by half. How did North Texas fare?"
    dek = ("The decline in Texas’ unauthorized emissions occurred between 2015 and 2025. DFW sites contributed small portion of "
           "unplanned pollution last year.")
    north = ("North Texas accounted for a small portion — .2% — of the state’s unplanned emissions between 2024 and 2025, "
             "according to newly released data.")
    report = ("A report from the Environment Texas Research & Policy Center shared Dec. 8 showed the state’s industrial facilities "
              "released fewer unintentional emissions events between 2024 and 2025 — half the number of events — than a decade "
              "ago.")
    advocates = "Advocates with the group attribute the decline to increased state enforcement for air quality violators."
    assert len(report) > 220
    summary = " ".join([dek, north, report, advocates, "Industrial facilities across the state, including power plants, released "
                        "43 million pounds of air pollution between September 2024 and August 2025 during 1,759 emission events, "
                        "the report by Environment Texas showed. State law describes emission events as moments when…"])
    story = Story(id="e74d25a32fa210d2", source="Fort Worth Report", source_kind="rss", title=title, summary=summary,
                  url="https://fortworthreport.org/2026/12/14/unplanned-air-pollution-events-in-the-state-decrease-by-half-how-"
                  "did-north-texas-fare/", published=datetime(2026, 12, 15, 0, 3, 47, tzinfo=timezone.utc), category="other",
                  extra={"scope": "local", "social_tag": "@FortWorthReport", "feed_tags": ["Environment"]})
    copy, _ = write_copy(story, settings, datetime(2026, 12, 15, 0, 44, 53, tzinfo=timezone.utc), force_template=True)
    assert "the group" not in copy.caption, copy.caption
    assert "Environment Texas Research & Policy Center" in copy.caption, copy.caption
    assert copy.caption.startswith("The decline in Texas’ unauthorized emissions"), copy.caption

    for t in (advocates, "The nonprofit said it will appeal.", "That coalition plans to sue the state.",
              "The advocacy group's director spoke at the hearing.", "The groups filed comments in March."):
        assert _GROUP_REF_RE.search(t), t
    for t in ("A group of residents spoke at the meeting.", "The grouping of the two bills drew objections."):
        assert not _GROUP_REF_RE.search(t), t
    for t in (report, "The Texas Public Policy Foundation released the study.", "Texas Civil Rights Project lawyers filed suit."):
        assert _ORG_NAME_RE.search(t), t
    for t in (advocates, "Fort Worth police said the driver fled.", "State law describes emission events as moments when…"):
        assert not _ORG_NAME_RE.search(t), t

    assert _names_dropped_group(advocates, [report], [dek, north], title)
    # nothing went, or what went named no group: nothing to point back at
    assert not _names_dropped_group(advocates, [], [dek, north], title)
    assert not _names_dropped_group(advocates, ["Industrial facilities released 43 million pounds of air pollution."], [north], title)
    # a kept sentence, or the headline, names the group or says "group": the reader knows which one
    assert not _names_dropped_group(advocates, [report], ["The Environment Texas Research & Policy Center counted 1,759 events."],
                                    title)
    assert not _names_dropped_group("The group plans to return next month.",
                                    ["Members of the Westside Neighborhood Association spoke Tuesday."],
                                    ["A group of residents asked the council to slow traffic on Vickery Boulevard."])
    assert not _names_dropped_group(advocates, [report], [north], "Advocacy group says unplanned pollution events fell by half")
    # the sentence names the group itself
    assert not _names_dropped_group("The group, the Environment Texas Research & Policy Center, credits state enforcement.",
                                    [report], [north], title)


def test_render_873_a_store_takes_its_own_picture_or_none(settings, tmp_path, monkeypatch):
    """Dec 14, render 873. The Fort Worth Report's "Fort Worth's new customer service store expected to draw 63K toll customers
    annually" (the North Texas Tollway Authority's new TollTag store at 4987 S. Hulen St.; the page's pictures were a screenshot
    and an NTTA courtesy photo) was drafted with the library's "Downtown Fort Worth", miles from the store. A store, a shop, a
    mall or a customer service center is a building and the people in it, like a library: its own picture or none. "In store
    for" is a forecast's idiom, not a shop."""
    from ftworthtv import images
    from ftworthtv.images.library import GENERIC_CITY_TOPICS, _FACILITY_SUBJECT_RE, city_view_misfit, topics_for
    from ftworthtv.models import PostCopy, PostDraft
    from ftworthtv.state import State
    title = "Fort Worth’s new customer service store expected to draw 63K toll customers annually"
    for t in (title, "Kroger debuts new Marketplace store in booming Fort Worth neighborhood",
              "A fond farewell: East Fort Worth community print shop closes after 45 years",
              "Indie coffee shop-bakery Howdy Honey coming to Fort Worth's Northside",
              "Children's Place to close all Fort Worth-area stores in nationwide exit",
              "Famous See's Candies unwraps holiday pop-up shop in north Fort Worth",
              "Hulen Mall adds three new tenants", "Half Price Books opens new bookstore in west Fort Worth",
              "NTTA opens new customer service center in south Fort Worth", "Main store on Camp Bowie closes"):
        assert _FACILITY_SUBJECT_RE.search(t), t
    for t in ("Chilly, windy Sunday in store for North Texas", "Breezy, seasonally chilly Monday for North Texas in store",
              "Forecast: Warmer afternoons in store ahead of next cold front this weekend",
              "Fort Worth restores funding for after-school programs", "Holiday shopping season starts early in Fort Worth"):
        assert not _FACILITY_SUBJECT_RE.search(t), t
    assert city_view_misfit(title, "business")
    summary = ("North Texas Tollway Authority opened a new Fort Worth store at 4987 S. Hulen St. in Fort Worth. Fort Worth’s new "
               "North Texas Tollway Authority customer service store is staying busy. The store at 4987 S. Hulen St. opened in "
               "September to replace a smaller location a half mile away that attracted about 55,000 customers each year to buy "
               "TollTags and pay ZipCash bills.")
    story = Story(id="20e2cea9bcff75fb", source="Fort Worth Report", source_kind="rss", title=title, summary=summary,
                  url="https://fortworthreport.org/2026/12/14/fort-worths-new-customer-service-store-expected-to-draw-63k-toll-"
                  "customers-annually/", published=datetime(2026, 12, 14, 23, 43, 9, tzinfo=timezone.utc), category="business",
                  extra={"scope": "local", "social_tag": "@FortWorthReport",
                         "feed_tags": ["Business", "Fort Worth", "North Texas Tollway Authority"]})
    assert not set(topics_for(story.text(), "business", "local", title=title)) & GENERIC_CITY_TOPICS
    asked = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    monkeypatch.setattr("ftworthtv.images.library.pick", lambda root, topics, **k: asked.append(list(topics)) or None)
    copy = PostCopy(category="business", headline=title, caption=summary, image_query="Fort Worth skyline day")
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer="template"), settings, State(tmp_path / "s.json"),
                              tmp_path / "w")
    assert not any(set(ts) & GENERIC_CITY_TOPICS for ts in asked), asked
    from ftworthtv.pipeline import TEXT_CARD_CATEGORIES
    # no picture of the store: a business story takes no text card, so the pipeline drops it as "no picture of the subject"
    assert (asset is None or asset.provider == "card") and "business" not in TEXT_CARD_CATEGORIES, asset


def test_render_872_a_newsroom_s_sponsorship_disclaimer_is_not_a_caption_sentence(settings):
    """Dec 14, render 872. The Fort Worth Report's "Why Tarrant County could have clout in the new Democrat-led Texas House"
    drafted with "News decisions are made independently of our board members and financial supporters." as its caption's second
    sentence: the outlet's disclosure under "Editor's note: The Fort Worth Report's legislative coverage is sponsored by Kelly
    Hart." Posted by us, "our board members" reads as Fort Worth Daily's own board. A newsroom's independence and sponsor
    disclosures are boilerplate, like the sponsor line before them."""
    from ftworthtv.writer import is_boilerplate, write_copy
    for line in ("News decisions are made independently of our board members and financial supporters.",
                 "Read about our editorial independence policy here.",
                 "Our editorial independence policy is available here.",
                 "Disclosure: Texas Christian University is a financial supporter of the Fort Worth Report.",
                 "Editor’s note: The Fort Worth Report’s legislative coverage is sponsored by Kelly Hart ."):
        assert is_boilerplate(line), line
    for line in ("The board members voted 5-2 to approve the budget.",
                 "The district's financial supporters pledged $2 million to the new stadium.",
                 "Council members said the auditor works independently of the city manager.",
                 "Anchored by Fort Worth, now the nation’s 10th largest city, Tarrant County has traditionally been a force in the "
                 "Legislature."):
        assert not is_boilerplate(line), line
    dek = "Democrats will outnumber Republicans in Tarrant County’s Texas House delegation for the first time since 1985."
    summary = (dek + " Editor’s note: The Fort Worth Report’s legislative coverage is sponsored by Kelly Hart . News decisions are "
               "made independently of our board members and financial supporters. Read more about our editorial independence policy "
               "here . AUSTIN — For the first time in more than four decades, Democrats will outnumber Republicans in Tarrant "
               "County’s delegation to the incoming Texas House, reflecting the election-year upheaval that is launching Democrats "
               "into power from the governor’s office on down. Anchored by Fort Worth, now the nation’s 10th largest city, Tarrant "
               "County has traditionally been a force in the Legislature. The county’s incoming delegation is poised to extend and "
               "perhaps expand that trend with a cast of well-positioned senior members from both parties and a flock of…")
    story = Story(id="f4d58265dc9192ae", source="Fort Worth Report", source_kind="rss", title="Why Tarrant County could have "
                  "clout in the new Democrat-led Texas House", summary=summary, url="https://fortworthreport.org/2026/12/14/why-"
                  "tarrant-county-could-have-clout-in-the-new-democrat-led-texas-house/",
                  published=datetime(2026, 12, 14, 23, 23, 2, tzinfo=timezone.utc), category="politics",
                  extra={"scope": "local", "social_tag": "@FortWorthReport",
                         "feed_tags": ["Local Government", "#Lead", "Texas Legislature"]})
    copy, _ = write_copy(story, settings, datetime(2026, 12, 14, 23, 42, 33, tzinfo=timezone.utc), force_template=True)
    for words in ("independently", "board members", "financial supporters", "sponsored", "Kelly Hart", "editorial independence"):
        assert words not in copy.caption, (words, copy.caption)
    assert copy.caption.startswith(dek), copy.caption


def test_render_870_the_first_keeps_what_it_counts_and_a_shelter_takes_no_skyline(settings, tmp_path, monkeypatch):
    """Dec 14, render 870. The Fort Worth Report's H-E-B plat story lost "The tract, owned by San Antonio-based H-E-B Grocery Co.
    LP, is divided into two lots." as a repeat of the dek's "San Antonio-based H-E-B Grocery Co. LP", and the caption kept "The
    first is about 21.2 acres ...": the first of nothing. And the City of Fort Worth's "City prepared to provide emergency overflow
    shelter in cold weather", let through by the render 869 rule, drew the downtown skyline in 2015 spring light: its headline
    names no conditions, so the weather picture fell back to the city. A shelter opening takes a text card."""
    from ftworthtv import images
    from ftworthtv.images.subject import subject_fits, weather_response
    from ftworthtv.models import PostCopy, PostDraft
    from ftworthtv.pipeline import weather_response as pipeline_weather_response
    from ftworthtv.state import State
    from ftworthtv.writer import _ORDINAL_REF_RE, write_copy
    for opener in ("The first is about 21.2 acres.", "The second adjacent lot is 1.3 acres.", "The other will be a park.",
                   "The latter, a 1.3-acre lot, sits next door.", "The former was approved in May.", "The last one closed in 2019.",
                   "The remaining 40 acres will hold homes.", "The third includes a pool."):
        assert _ORDINAL_REF_RE.match(opener), opener
    for fresh in ("The former mayor said the plan was sound.", "The first phase opens in 2027.", "The first H-E-B in Fort Worth "
                  "opened in 2023.", "The third-largest district in Texas voted.", "The second-quarter numbers were strong.",
                  "The last day to vote is Tuesday.", "The otherwise quiet street was busy.", "Their first is due in May."):
        assert not _ORDINAL_REF_RE.match(fresh), fresh
    summary = ("San Antonio-based H-E-B Grocery Co. LP submitted a final plat for a retail site off Bonds Ranch Road. H-E-B is moving "
               "forward on developing a large retail store on land the company owns in far north Fort Worth. The project is planned "
               "at the corner of Bonds Ranch Road and U.S. Highway 287, according to a final plat filed with the city of Fort Worth on "
               "Dec. 7. The tract, owned by San Antonio-based H-E-B Grocery Co. LP, is divided into two lots. The first is about 21.2 "
               "acres with 926,327 square feet, a lot large enough to accommodate a retail store. The second adjacent lot is 1.3 "
               "acres with about 57,413 square feet, according to the final plat. An H-E-B spokesperson did not immediately respond "
               "to a request for comment.")
    story = Story(id="fe23a4a1703ae354", source="Fort Worth Report", source_kind="rss", title="Plans advance for large store on "
                  "H-E-B-owned land in far north Fort Worth", summary=summary, url="https://fortworthreport.org/2026/12/14/plans-"
                  "advance-for-large-store-on-h-e-b-owned-land-in-far-north-fort-worth/",
                  published=datetime(2026, 12, 14, 22, 18, 52, tzinfo=timezone.utc), category="business",
                  extra={"scope": "local", "social_tag": "@FortWorthReport"})
    copy, _ = write_copy(story, settings, datetime(2026, 12, 14, 22, 43, tzinfo=timezone.utc), force_template=True)
    assert "The first is" not in copy.caption and "The second adjacent" not in copy.caption, copy.caption
    assert copy.caption.rstrip().endswith("filed with the city of Fort Worth on Dec. 7."), copy.caption
    lots = ["The tract is divided into two lots.", "The first is about 21.2 acres with 926,327 square feet, a lot large enough "
            "to accommodate a retail store.", "The second adjacent lot is 1.3 acres with about 57,413 square feet."]
    assert _sentences(" ".join(lots), max_n=4) == lots              # with the sentence that names what it counts, it stays

    city = "City prepared to provide emergency overflow shelter in cold weather"
    assert weather_response(city) and pipeline_weather_response is weather_response
    body = ("The response program activates when temperatures reach certain thresholds and regular emergency shelters are at "
            "capacity.")
    ok, why = subject_fits(city, body, "weather", "beat:skyline")
    assert not ok and "cannot stand in for a shelter" in why
    assert subject_fits("Fort Worth forecast: sunny, high near 65", "Sunny, high near 65.", "weather", "beat:skyline",
                        kind="nws_forecast")[0]                     # an everyday sunny forecast keeps its skyline
    asked = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    monkeypatch.setattr("ftworthtv.images.library.pick", lambda root, topics, **k: asked.append(list(topics)) or None)
    shelter = Story(id="99fb86aa5f89717c", source="City of Fort Worth", source_kind="opencities", title=city, summary=body,
                    url="https://www.fortworthtexas.gov/news/2026/12/cold-weather-shelter", category="weather", official=True,
                    extra={"scope": "local"})
    scopy = PostCopy(category="weather", headline=city, caption=body, image_query="Fort Worth skyline")
    asset = images.plan_image(PostDraft(story=shelter, copy=scopy, writer="template"), settings, State(tmp_path / "s.json"),
                              tmp_path / "w")
    assert asked == [] and (asset is None or asset.provider == "card"), (asked, asset)


def test_render_869_a_shelter_opening_is_no_second_forecast(settings):
    """Dec 14, render 869: the City of Fort Worth's "City prepared to provide emergency overflow shelter in cold weather", listed
    for noon ahead of the season's hardest freeze that night, was held all afternoon as "a forecast made within six hours of the
    one posted": FOX 4's 6:55 am "Widespread freeze expected across North Texas tonight ...". A shelter opening, a closure, a
    cancellation, a postponement or an outage is what the weather made people do, not a forecast of it: the checks that keep one
    forecast from going out twice let it by, and the six hours between weather posts still hold it (Nov 26, NBC 5's
    overflow-shelter story four hours after FOX 4's forecast)."""
    from zoneinfo import ZoneInfo
    from ftworthtv.pipeline import (_nws_forecast_near, _same_forecast_cycle, _same_outlet_forecast, hazard_kinds, run,
                                    weather_response)
    from ftworthtv.state import State
    tz = ZoneInfo("America/Chicago")
    at = lambda h, m=0: datetime(2026, 12, 14, h, m, tzinfo=tz)
    city_title = "City prepared to provide emergency overflow shelter in cold weather"
    fox = "Dallas Weather: Widespread freeze expected across North Texas tonight after snow flurries near Red River"
    for title in (city_title, "Fort Worth prepared to provide emergency overflow shelter as cold settles in",     # NBC 5, Nov 26
                  "Holiday events postponed due to Saturday’s severe storms",
                  "North Texas Christmas events face cancellations, delays over weather concerns",
                  "Fort Worth opens warming centers as temperatures drop",
                  "Fort Worth ISD schools closed Tuesday due to icy roads",
                  "Thousands without power as outages climb across Tarrant County"):
        assert weather_response(title), title
    for title in (fox, "Freezing cold to start Tuesday morning in North Texas", "Arctic front closes in on North Texas",
                  "Cold front delayed until Friday, North Texas stays mild",
                  "Puppies rescued from the cold find warm beds at Fort Worth animal shelter",     # no response to the weather
                  "Cool, breezy, cloudy Monday in store for North Texas", ""):
        assert not weather_response(title), title

    state = State(settings.state_path)
    state.data.setdefault("posted", {})["6e14771674956e82"] = {
        "category": "weather", "kind": "rss", "source": "FOX 4 Dallas-Fort Worth", "scope": "dfw", "title": fox,
        "at": at(6, 55).isoformat()}

    def story(title, source="City of Fort Worth", published=None, summary=""):
        return Story(id="cof-overflow" if source == "City of Fort Worth" else f"x-{len(title)}", source=source,
                     source_kind="rss", title=title, url=f"https://example.org/{len(title)}", category="weather",
                     published=published or at(12), official=source == "City of Fort Worth", extra={"scope": "local"},
                     always_relevant=source == "City of Fort Worth", category_hint="community" if source == "City of Fort Worth"
                     else None, weight=0.8, image_policy="source_image", summary=summary or "The City of Fort Worth is working with shelter partners to provide emergency overflow "
                                        "shelter as temperatures drop tonight.")
    city = story(city_title)
    assert hazard_kinds(city_title) == set() and "freeze" in hazard_kinds(fox)      # names no weather: it read as an everyday forecast
    assert _same_forecast_cycle(state, city) == ""
    # a forecast made within six hours of FOX 4's is still FOX 4's forecast
    cbs = story("Freezing temperatures tonight across North Texas", source="CBS News Texas", published=at(11, 38))
    assert hazard_kinds(cbs.title) <= hazard_kinds(fox)
    assert _same_forecast_cycle(state, cbs) == fox
    # FOX 4's own school-delay story is no second FOX 4 forecast; FOX 4's next forecast is
    assert not _same_outlet_forecast(state, story("Several North Texas districts announce delayed start Tuesday",
                                                  source="FOX 4 Dallas-Fort Worth"), at(16, 12))
    assert _same_outlet_forecast(state, story("Dallas weather: Bitter cold Tuesday morning, sunshine and warmer Wednesday",
                                              source="FOX 4 Dallas-Fort Worth"), at(16, 12))
    # the NWS forecast near: a warming center is no station forecast; an everyday forecast still is
    nws = State(settings.state_path.parent / "nws.json")
    nws.data.setdefault("posted", {})["nws-fc"] = {"category": "weather", "kind": "nws_forecast", "at": at(15, 30).isoformat(),
                                                   "title": "Fort Worth forecast for Monday, December 14",
                                                   "source": "National Weather Service Fort Worth"}
    assert _nws_forecast_near(nws, story("Fort Worth opens warming centers as temperatures drop"), at(16, 12)) == ""
    assert _nws_forecast_near(nws, story("Cold and clear tonight across North Texas", source="CBS News Texas",
                                         summary="Skies clear tonight with lows in the 30s."), at(16, 12)) == "15:30"

    # rendered at 12:30 it waits for the six hours between weather posts; at 4:12 pm it is drafted
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state.save()
    noon = run(settings, now=at(12, 30).astimezone(timezone.utc), stories=[story(city_title)], publisher_name="dryrun")
    assert not noon.drafts, [(d.story.title, d.copy.caption) for d in noon.drafts]
    assert ("cof-overflow", "a weather story already went out in the last six hours") in [(s.id, r) for s, r in noon.skipped], \
        (noon.skipped, noon.dropped)
    state.save()
    afternoon = run(settings, now=at(16, 12).astimezone(timezone.utc), stories=[story(city_title)], publisher_name="dryrun")
    held = {s.id: r for s, r in afternoon.skipped}
    assert not held.get("cof-overflow", "").startswith(("a forecast made within six hours", "this outlet's forecast",
                                                         "the NWS forecast")), held
    assert [d.story.id for d in afternoon.drafts] == ["cof-overflow"], (afternoon.skipped, afternoon.dropped)


def test_render_741_a_forecast_whose_day_is_spent_leaves_the_evening_caption(settings):
    """Dec 10, render 741: CBS's "Coldest air of season? North Texas to stay warm ahead of rain, cold front that moves in after
    BMW Dallas Marathon" was rendered at 8:13 pm that Thursday with a caption that opened "On Thursday, North Texans can expect it
    to be sunny, breezy and nice. By the afternoon, temperatures climb into the mid-60s." and queued for 8:26. From 5 pm on, the
    forecast's day is spent: its sentences about today's daytime go, and tonight's and the next day's take their place."""
    import inspect
    from zoneinfo import ZoneInfo
    from ftworthtv import session
    from ftworthtv.filters import infer_category
    from ftworthtv.writer import dallas_caption, drop_spent_day, spent_day_sentence, write_copy
    title = ("Coldest air of season? North Texas to stay warm ahead of rain, cold front that moves in after BMW Dallas Marathon")
    summary = ("On Thursday, North Texans can expect it to be sunny, breezy and nice. By the afternoon, temperatures climb into the "
               "mid-60s. Skies stay clear, with lows in the upper 30s and lower 40s Thursday night. Northwest winds ease before "
               "turning southerly, with some gusts of 20 to 25 mph overnight. Patchy fog may briefly form in a few low-lying river "
               "valleys and should clear quickly after sunrise. Sunshine and a gusty south wind help temperatures climb into the "
               "upper 60s to 70 on Friday. Gusts of 20 to 25 mph combined with low humidity will make it easier for grass fires to "
               "spread. Clouds increase Friday evening, and a few isolated showers are possible into the overnight hours. Saturday "
               "will be breezy and warm with highs in the low to mid-70s. Most of Dallas–Fort Worth stays dry during the day. The "
               "cold front should reach the metroplex around 9 p.m., turning winds sharply to the north.…")
    url = "https://www.cbsnews.com/texas/news/dallas-weather-bmw-marathon-weekend-forecast-fort-worth-clima-tempeartures-dec-10/"
    story = Story(id="cbs-forecast", source="CBS News Texas", source_kind="rss", title=title, summary=summary, url=url,
                  extra={"feed_title": "Home - CBS Texas", "scope": "dfw"})
    story.category = infer_category(story)                                       # as the pipeline files it before writing
    assert story.category == "weather"
    evening = datetime(2026, 12, 11, 2, 13, tzinfo=timezone.utc)                 # Thursday, 8:13 pm Central
    copy, _ = write_copy(story, settings, evening, force_template=True)
    assert copy.category == "weather"
    assert copy.caption.startswith("Skies stay clear, with lows in the upper 30s and lower 40s Thursday night."), copy.caption
    assert "On Thursday" not in copy.caption and "By the afternoon" not in copy.caption, copy.caption
    # the next day's highs are no repeat of a spent day's "temperatures climb into the mid-60s"
    assert "Sunshine and a gusty south wind help temperatures climb into the upper 60s to 70 on Friday." in copy.caption, copy.caption
    # at 4:43 pm the day is not spent yet; a Wednesday evening's "On Thursday" is tomorrow; a story that is not a forecast is untouched
    afternoon, _ = write_copy(story, settings, datetime(2026, 12, 10, 22, 43, tzinfo=timezone.utc), force_template=True)
    assert afternoon.caption.startswith("On Thursday, North Texans can expect it to be sunny, breezy and nice."), afternoon.caption
    wednesday, _ = write_copy(story, settings, datetime(2026, 12, 10, 2, 13, tzinfo=timezone.utc), force_template=True)
    assert wednesday.caption.startswith("On Thursday, North Texans can expect it to be sunny, breezy and nice."), wednesday.caption
    assert dallas_caption(story, settings, evening, "community")[0].startswith("On Thursday, North Texans can expect")

    tz = ZoneInfo("America/Chicago")
    at = lambda d, h, m=0: datetime(2026, 12, d, h, m, tzinfo=tz)               # Dec 10 is a Thursday
    split = lambda text: [s for s in text.split("|")]
    assert drop_spent_day(split("Today will be sunny with highs near 70.|Tonight, lows fall to 40."), at(10, 18)) == \
        ["Tonight, lows fall to 40."]
    assert drop_spent_day(split("Today will be sunny with highs near 70.|Tonight, lows fall to 40."), at(10, 12)) == \
        ["Today will be sunny with highs near 70.", "Tonight, lows fall to 40."]
    assert drop_spent_day(split("Thursday will be sunny.|Highs reach the mid-60s.|Thursday night stays clear."), at(10, 19)) == \
        ["Thursday night stays clear."]
    assert drop_spent_day(split("On Thursday, expect sunshine.|By the afternoon on Friday, highs reach 70."), at(10, 19)) == \
        ["By the afternoon on Friday, highs reach 70."]
    assert drop_spent_day(split("Thursday's high reached 66 degrees at DFW Airport.|High pressure keeps skies clear."), at(10, 21)) == \
        ["Thursday's high reached 66 degrees at DFW Airport.", "High pressure keeps skies clear."]
    rendered = ("On Thursday, North Texans can expect it to be sunny, breezy and nice. By the afternoon, temperatures climb into the "
                "mid-60s.\n\nSkies stay clear, with lows in the upper 30s and lower 40s Thursday night. Northwest winds ease before "
                "turning southerly, with some gusts of 20 to 25 mph overnight.")
    assert spent_day_sentence(rendered, at(10, 20, 26)) == "On Thursday, North Texans can expect it to be sunny, breezy and nice."
    assert spent_day_sentence(rendered, at(10, 16, 43)) == ""
    assert spent_day_sentence(copy.caption, at(10, 20, 51)) == ""
    assert "spent_day_sentence(draft.copy.caption" in inspect.getsource(session.build_manifest)


def test_render_747_a_two_sentence_teaser_the_article_repeats_goes_whole():
    """Dec 11, render 747: CBS News Texas's summary of the Mavericks' win opened on a two-sentence teaser ("Flagg had his
    seventh double-double of the season. He secured it by halftime, ...") that the article said again, in a row, after its
    lede; only the first sentence went, and the caption opened "He secured it by halftime" with no one named."""
    from ftworthtv.writer import _story_start
    title = "Cooper Flagg, Daniel Gafford lead Dallas Mavericks to 129-95 win over Portland Trail Blazers"
    summary = ("Flagg had his seventh double-double of the season. He secured it by halftime, the first time in his two-year NBA "
               "career he has done that. Cooper Flagg had 25 points, 10 assists and eight rebounds, and Daniel Gafford had 22 "
               "points, nine rebounds and a season-high four blocks as the Dallas Mavericks beat the Portland Trail Blazers "
               "129-95 on Thursday night. Kyrie Irving added 18 points for the Mavericks, who snapped a three-game skid that "
               "matched their season worst. Flagg had his seventh double-double of the season. He secured it by halftime, the "
               "first time in his two-year NBA career he has done that. Gafford shot 8 for 8 in the first half with two "
               "3-pointers for an unlikely 7 for 7 from downtown this season. In his eighth NBA season, the 6-foot-10 center "
               "had never hit a 3 until Dallas' fifth game this season, with one previous \"attempt\" — a midcourt heave "
               "during the 2021-22 season while…")
    picked = _sentences(summary, title=title)
    assert picked[0].startswith("Cooper Flagg had 25 points"), picked
    assert not any(p.startswith("He ") and (k == 0 or not picked[k - 1].startswith("Flagg had his")) for k, p in enumerate(picked)), picked
    assert picked[2:4] == ["Flagg had his seventh double-double of the season.",
                           "He secured it by halftime, the first time in his two-year NBA career he has done that."], picked
    assert _story_start(summary).startswith("Cooper Flagg had 25 points")
    # a lone teaser still goes alone, and an excerpt followed by the whole text still starts at the whole text
    lone = ("Detectives learned the victim and suspect argued. Fort Worth police are investigating a homicide on the east side. "
            "Officers found a man shot in a parking lot. Detectives learned the victim and suspect argued. The suspect fled.")
    assert _story_start(lone).startswith("Fort Worth police are investigating")
    excerpt = ("The Cubs signed Shota Imanaga to a deal. The team has not confirmed it. The Cubs signed Shota Imanaga to a deal. "
               "The team has not confirmed it. He made the All-Star team in 2024.")
    assert _story_start(excerpt).startswith("The Cubs signed Shota Imanaga to a deal. The team has not confirmed it. He made")


def test_render_748_a_police_scene_that_began_hours_ago_has_ended(settings):
    """Dec 11, render 748: WFAA's "SWAT responds to Dallas apartments after assault suspect barricades himself, police say" (its
    lead "... responded to the scene of a White Rock apartment at 3:50 p.m.", the feed dated 3:04 a.m. by an update) waited
    overnight behind the crime cap and was drafted for 7:19 the next morning, reporting a standoff from the afternoon before."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.filters import filter_stories, stale_scene
    from ftworthtv.models import Story
    from ftworthtv.state import State
    title = "SWAT responds to Dallas apartments after assault suspect barricades himself, police say"
    lead = "Dallas Police Department officers responded to the scene of a White Rock apartment at 3:50 p.m."
    told = datetime(2026, 12, 11, 9, 4, 46, tzinfo=timezone.utc)        # 3:04 a.m. Friday: the 3:50 p.m. was Thursday's
    morning = datetime(2026, 12, 11, 12, 43, tzinfo=timezone.utc)      # the 6:43 a.m. render
    s = Story(id="c15d6b0d378a7d5e", source="WFAA", source_kind="rss", title=title, summary=lead, published=told,
              url="https://www.wfaa.com/article/news/crime/swat-responds/287-dac8d303", extra={"scope": "dfw"})
    assert stale_scene(s, morning, settings.tz) == "3:50 p.m. Thursday"
    kept, dropped = filter_stories([s], settings, State(settings.state_path), morning)
    assert not kept and any(sid is s and reason.startswith("a police scene under way since 3:50 p.m. Thursday")
                            for sid, reason in dropped)
    # the same lead an hour after the scene began is the news
    afternoon = datetime(2026, 12, 10, 22, 50, tzinfo=timezone.utc)    # 4:50 p.m. Thursday
    fresh = Story(id="swat2", source="WFAA", source_kind="rss", title=title, summary=lead, published=afternoon - timedelta(minutes=30),
                  url="https://www.wfaa.com/article/news/crime/swat-2/287-x", extra={"scope": "dfw"})
    assert stale_scene(fresh, afternoon, settings.tz) == ""
    # a scene the headline says is over is not under way; a lead without a clock time goes by the story's own time
    over = Story(id="o", source="WFAA", source_kind="rss", title="SWAT standoff ends with suspect in custody in east Fort Worth",
                 summary=lead, published=told, url="https://e.com/o")
    assert stale_scene(over, morning, settings.tz) == ""
    clockless = Story(id="n", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                      title="Police, SWAT units responding after 1 shot by barricaded suspect in Arlington home",
                      summary="Arlington police and SWAT units are responding to a home where a barricaded suspect shot one person.",
                      published=morning - timedelta(hours=2), url="https://e.com/n")
    assert stale_scene(clockless, morning, settings.tz) == ""
    clockless.published = morning - timedelta(hours=8)
    assert stale_scene(clockless, morning, settings.tz) == "10:43 p.m. Thursday"
    # a clock time in the future tense is when something will happen, not when the scene began
    lifted = Story(id="l", source="NBC 5 DFW", source_kind="rss", title="Shelter in place ordered near Hulen as SWAT searches for suspect",
                   summary="Police said the shelter-in-place order will be lifted at 3 p.m. Officers are searching the area.",
                   published=morning - timedelta(hours=1), url="https://e.com/l")
    assert stale_scene(lifted, morning, settings.tz) == ""


def test_render_749_a_suburbs_council_a_mood_line_and_one_murder_told_four_ways(settings):
    """Dec 11, render 749: FOX 4's "Irving leaders tables idea of letting residents decide on city-wide gambling ban" was drafted
    as Texas politics with the Texas Capitol for its picture; CBS's Denton Guyer semifinal preview was captioned with the
    feature's "It's an exciting time for the program and the community."; and WFAA's "Two teenage girls beat Dallas mother to
    death ..." went out while three other outlets' versions of the same killing waited behind the crime cap, joined to it by
    no repeat check."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_dfw_citys_government, filter_stories, same_killing
    from ftworthtv.images.library import topics_for
    from ftworthtv.models import Story
    from ftworthtv.state import State
    from ftworthtv.writer import _sentences
    now = datetime(2026, 12, 11, 13, 13, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    # another DFW city's leaders, council or voters are its government, whichever tier the Legislature in its lead scores
    irving = "Irving leaders tables idea of letting residents decide on city-wide gambling ban"
    lead = ("Irving City Council chose not to put a potential gambling ban in the city onto a ballot next year as the possibility "
            "of legal gambling in Texas looms in the next state legislature.")
    assert another_dfw_citys_government(irving) and another_dfw_citys_government(irving, metroplex_only=True)
    assert another_dfw_citys_government("Could Irving voters decide the future of casinos in the city?", metroplex_only=True)
    assert another_dfw_citys_government("Plano City Council approves new budget", metroplex_only=True)
    assert not another_dfw_citys_government("Austin City Council approves new budget", metroplex_only=True)   # their own check
    assert not another_dfw_citys_government("Early-morning AutoZone fire in Irving leaves partial fire and smoke damage")
    assert not another_dfw_citys_government("Kyrie Irving scores 25, Cooper Flagg 22 as the Mavericks top the Clippers 110-100")
    assert not another_dfw_citys_government("Fort Worth leaders table gambling ban vote")
    s = Story(id="6fb07164e68d0100", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=irving, summary=lead,
              published=datetime(2026, 12, 11, 3, 54, 23, tzinfo=timezone.utc),
              url="https://www.fox4news.com/news/irving-leaders-pass-letting-residents-vote-city-wide-gambling-ban")
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r == "another city's government" for x, r in dropped), dropped
    # ... and the Capitol is not the picture of a city council's decision; a headline about the lawmakers' work keeps it
    assert "capitol" not in topics_for(f"{irving} {lead}", "politics", "texas", title=irving)
    bill = "Texas lawmakers file bill to let cities ban casinos"
    assert "capitol" in topics_for(f"{bill} The bill would let a city council call an election on a ban.", "politics", "texas",
                                   title=bill)
    # a reporter's word for how a moment feels is a mood, not a fact; the facts around it stay
    guyer = ("Denton Guyer navigated through a rough playoff path to reach this semifinal moment. For the first time since 2022, the "
             "Denton Guyer Wildcats are back in the semifinals of the UIL football playoffs. It's an exciting time for the program "
             "and the community. \"Whether it's 7 a.m. in the weight room or 3 o'clock in the afternoon, you have to come in with "
             "energy,\" Guyer defensive lineman Khyren Haywood said.")
    picked = _sentences(guyer, title="Denton Guyer high school football team to face North Crowley in semifinal of UIL playoffs")
    assert not any("exciting time" in p for p in picked), picked
    assert picked[:2] == ["Denton Guyer navigated through a rough playoff path to reach this semifinal moment.",
                          "For the first time since 2022, the Denton Guyer Wildcats are back in the semifinals of the UIL football "
                          "playoffs."], picked
    # one killing told by four outlets is one story; another killing, a crash death or another city's is not
    wfaa = "Two teenage girls beat Dallas mother to death, dumped body before attempting to flee Texas, affidavit says"
    nbc = "Dallas teen accused of killing her mother, police searching for second suspect"
    for t in (nbc, "17-year-old arrested, another teen wanted in murder of missing Dallas woman",
              "17-year-old charged with murder after Dallas police find body of missing woman",
              "Sources: Dallas teen in custody, police investigating possible death of her mother"):
        assert same_killing(t, "", wfaa), t
    assert not same_killing("2 killed, including 17-year-old boy, after shooting in Dallas, police say", "", wfaa)
    assert not same_killing("Dallas woman killed in crash with teen driver, police say", "", wfaa)
    assert not same_killing("Dallas teen accused of killing his father", "", wfaa)
    assert not same_killing("Fort Worth teen accused of killing her mother", "", wfaa)
    state = State(settings.state_path)
    state.data["posted"]["c70049108efab38a"] = {"at": "2026-12-11T08:34:00-06:00", "category": "crime", "scope": "dfw",
                                                "kind": "rss", "source": "WFAA", "title": wfaa}
    state.save()
    waiting = Story(id="fa9b7b9380f64f39", source="NBC 5 DFW", source_kind="rss", title=nbc,
                    summary="A Dallas teenager is accused of killing her mother, and police are searching for a second suspect.",
                    published=datetime(2026, 12, 11, 15, 58, tzinfo=timezone.utc),
                    url="https://www.nbcdfw.com/news/local/dallas-teen-accused-of-killing-her-mother/4116000/", extra={"scope": "dfw"})
    kept, dropped = filter_stories([waiting], settings, State(settings.state_path), datetime(2026, 12, 11, 16, 11, tzinfo=timezone.utc))
    assert not kept and any(x is waiting and r.startswith("already posted from another outlet: Two teenage girls")
                            for x, r in dropped), dropped
    # two outlets' versions in one run are one draft
    from ftworthtv.pipeline import run
    state = State(settings.state_path)
    state.data["posted"] = {}
    state.save()
    settings.max_posts = 3
    fox = Story(id="f7c4278cbe0f2a0f", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
                title="17-year-old arrested, another teen wanted in murder of missing Dallas woman",
                summary="Dallas police arrested a 17-year-old and are looking for another teen in the death of a missing woman.",
                published=datetime(2026, 12, 11, 15, 50, tzinfo=timezone.utc),
                url="https://www.fox4news.com/news/17-year-old-arrested-teen-wanted-murder-missing-dallas-woman", extra={"scope": "dfw"})
    report = run(settings, now=datetime(2026, 12, 11, 16, 11, tzinfo=timezone.utc), stories=[waiting, fox], publisher_name="dryrun")
    assert len(report.drafts) == 1, [d.story.title for d in report.drafts]
    assert any(r == "same story as one already chosen this run" for _, r in report.skipped), report.skipped


def test_render_750_a_citys_ordinance_a_dallas_mans_houston_shooting_and_a_show_still_to_come(settings):
    """Dec 11, render 750: CBS News Texas's "Dallas Christmas display sparks First Amendment debate over new city permit
    ordinance" was drafted as DFW politics with a museum plate printed with the First Amendment; FOX 4's "Dallas man charged in
    Uptown Houston incident tied to police-involved shooting" as a DFW crime card; and WFAA's YouTube "Olympic skaters will put
    on a show in Grapevine this weekend" ("Here's how you can watch.") as a link post."""
    from datetime import datetime, timezone
    from ftworthtv.filters import another_dfw_citys_government, filter_stories, incident_in_far_metro
    from ftworthtv.images.subject import plan_subject
    from ftworthtv.models import Story
    from ftworthtv.sources.youtube import show_promo, wanted_title
    from ftworthtv.state import State
    now = datetime(2026, 12, 11, 13, 43, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    # another city's ordinance and permits are its government's business; ours, and a display's own news, stay
    cbs = "Dallas Christmas display sparks First Amendment debate over new city permit ordinance"
    body = ("The debate centers on an elaborate Christmas display at a home on DeLoache Avenue that has become a holiday "
            "destination. A Dallas homeowner is pushing back against the city after the city council approved a new ordinance "
            "requiring permits for certain outdoor displays that draw large crowds or cause traffic problems.")
    assert another_dfw_citys_government(cbs)
    assert not another_dfw_citys_government("Fort Worth council approves noise ordinance")
    assert not another_dfw_citys_government("Dallas Christmas display draws crowds")
    s = Story(id="cbs-deloache", source="CBS News Texas", source_kind="rss", title=cbs, summary=body,
              published=datetime(2026, 12, 11, 4, 13, 25, tzinfo=timezone.utc),
              url="https://www.cbsnews.com/texas/news/dallas-christmas-display-first-amendment-new-city-permit-ordinance/")
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r == "another city's government" for x, r in dropped), dropped
    # a right is what the dispute is about, and a city with a holiday describes the display: neither is searched
    plan = plan_subject(cbs, body, "politics")
    assert "First Amendment" not in plan.search_names and "Dallas Christmas" not in plan.search_names, plan.search_names
    for title in ("Fort Worth Christmas parade draws thousands downtown", "Arlington Thanksgiving food drive feeds 500 families",
                  "Second Amendment group sues over new Texas law", "Lawsuit says Texas Constitution bars the new fee"):
        names = plan_subject(title, "", "community").search_names
        assert not any(n in ("Fort Worth Christmas", "Arlington Thanksgiving", "Second Amendment", "Texas Constitution")
                       for n in names), (title, names)
    # an incident in another metro is that metro's news, whatever the hometown of the man in it; ours and our teams' stay
    fox = "Dallas man charged in Uptown Houston incident tied to police-involved shooting"
    lead = ("A Dallas man is now charged following an incident in Houston that included him being shot by police. HOUSTON - A "
            "Dallas man is facing charges following a shooting incident in Uptown Houston on Thursday morning.")
    assert incident_in_far_metro(fox, lead) and incident_in_far_metro(fox)
    assert incident_in_far_metro("Dallas man charged after police shooting", "Police said. HOUSTON - A Dallas man is charged.")
    assert not incident_in_far_metro("Fort Worth man charged in Houston shooting")
    assert not incident_in_far_metro("Cowboys linebacker arrested in Houston on DWI charge")
    assert not incident_in_far_metro("Two men killed in shooting at Dallas sports bar", "Dallas police responded to the bar.")
    assert not incident_in_far_metro("Dallas teen accused of killing her mother", "DALLAS - A Dallas teenager is accused.")
    s = Story(id="fox-uptown-houston", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=fox, summary=lead,
              published=datetime(2026, 12, 11, 2, 54, 17, tzinfo=timezone.utc),
              url="https://www.fox4news.com/news/houston-richmond-avenue")
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r.startswith("another metro's incident") for x, r in dropped), dropped
    # a show still to come and how to see it is a preview that sells it; the show's news and a civic preview stay
    skate = "Olympic skaters will put on a show in Grapevine this weekend"
    desc = "Olympic skaters will put on a show in Grapevine this weekend. Here's how you can watch."
    assert show_promo(skate, desc) and not wanted_title({"name": "WFAA"}, skate, {}, desc)
    assert wanted_title({"name": "WFAA"}, skate, {}, "")                    # no offer to watch: the gate's other checks decide
    assert not show_promo("Olympic skaters dazzle crowd in Grapevine", "The skaters performed Saturday night.")
    assert not show_promo("Fort Worth Mayor Mattie Parker will deliver her last state of the city speech",
                          "Fort Worth Mayor Mattie Parker will deliver her last state of the city speech today, before leaving office.")


def test_render_751_a_towns_holiday_fun_this_weekend_is_not_a_video_post():
    """Dec 11, render 751: WFAA's YouTube "Grapevine celebrates the holiday season with ice skating this weekend" ("..., and all
    December long.") was drafted as a link post, a day after its "Olympic skaters will put on a show in Grapevine this weekend"
    was skipped: a town's holiday fun on offer this weekend or all month long is a things-to-do feature that sells the outing,
    and a video goes out only when it is clearly news. A celebration that happened names no such window and still gets in."""
    from ftworthtv.sources.youtube import seasonal_outing, wanted_title
    wfaa = {"name": "WFAA", "title_must_name_place": True}
    title = "Grapevine celebrates the holiday season with ice skating this weekend"
    desc = "Grapevine celebrates the holiday season with ice skating this weekend, and all December long."
    assert seasonal_outing(title, desc) and not wanted_title(wfaa, title, {}, desc)
    assert not wanted_title(wfaa, title, {}, "")                            # the window is in the title itself
    assert seasonal_outing("Arlington rings in the holiday season with Christkindl Market",
                           "The German-style market runs through Dec. 24 at Texas Live!")
    assert seasonal_outing("Fort Worth Stockyards kicks off the Christmas season", "Events are planned all December long.")
    # celebrations that happened (titles the page has seen) name no window and still get in; so do the weather and crime
    for t, d in (("Klyde Warren park tree lighting kicks off holiday season in DFW", ""),
                 ("Fort Worth Stockyards kicks off Christmas season with cattle drive, Santa Claus", ""),
                 ("Fort Worth Parade of Lights returns for 44th year to kick off holiday season", ""),
                 ("Storms this weekend could dampen holiday plans in Fort Worth", "Rain arrives Saturday."),
                 ("Grapevine police arrest man after holiday season break-ins", "Police made the arrests this weekend.")):
        assert not seasonal_outing(t, d), t
    assert wanted_title(wfaa, "Fort Worth Stockyards kicks off Christmas season with cattle drive, Santa Claus", {}, "")


def test_render_752_a_races_countdown_and_a_north_texas_offender_from_collin_county(settings):
    """Dec 11, render 752: WFAA's "100 days until 2027 Java House Grand Prix of Arlington: Officials debut 'Driven to Give'
    initiative" was drafted as a sports text card with the race's title sponsor heading our card, and FOX 4's YouTube "North
    Texas sex trafficker sentenced for 2018 woman's death" ("A convicted sex offender from Collin County ...") as a link post."""
    from datetime import datetime, timezone
    from ftworthtv.filters import event_countdown, filter_stories
    from ftworthtv.models import Story
    from ftworthtv.sources.youtube import names_our_place, wanted_title
    from ftworthtv.state import State
    now = datetime(2026, 12, 11, 14, 45, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    # a countdown to an event is the milestone its organizers stage to sell it; the event's news and a deadline's clock stay
    gp = "100 days until 2027 Java House Grand Prix of Arlington: Officials debut 'Driven to Give' initiative"
    assert event_countdown(gp)
    assert event_countdown("Countdown to Super Bowl LXI: Top-10 lists, projections, rankings, more coverage")
    assert event_countdown("Fort Worth Stock Show: 30 days to go until the rodeo returns")
    for t in ("Countdown to 11:59 p.m. ET: Everything you need to know about MLB's looming lockout",
              "Palou wins the Grand Prix of Arlington before 60,000 fans",
              "Fort Worth water rates will rise in 30 days, council decides",
              "Arlington police: 2 dead after shooting near entertainment district"):
        assert not event_countdown(t), t
    s = Story(id="wfaa-gp-100-days", source="WFAA Sports", source_kind="rss", title=gp,
              summary="Ahead of the March 2027 street race, fans can help prep Mission Arlington’s Christmas Store for more than "
                      "30,000 children.",
              published=datetime(2026, 12, 11, 14, 28, 48, tzinfo=timezone.utc),
              url="https://www.wfaa.com/article/news/local/java-house-grand-prix-arlington-100-day-countdown-mission-arlington/"
                  "287-4b0a7606-c04c-4a20-a708-a6f8b1105365")
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r.startswith("an event's countdown") for x, r in dropped), dropped
    # a North Texas offender, suspect or victim is from anywhere in the region: the description has to put them on our side
    fox = "North Texas sex trafficker sentenced for 2018 woman's death"
    desc = ("A convicted sex offender from Collin County will likely spend the rest of his life in jail for the 2018 death of an "
            "18-year-old girl. FOX 4's Peyton Yager has more.")
    assert not names_our_place(fox.lower(), desc)
    assert not wanted_title({"name": "FOX 4 Dallas-Fort Worth", "title_must_name_place": True}, fox, {}, desc)
    assert names_our_place(fox.lower(), "A convicted sex offender from Fort Worth will spend the rest of his life in prison.")
    assert names_our_place("north texas suspect arrested in arlington shooting")      # the title names our side itself
    assert not names_our_place("north texas woman will return to the macy's thanksgiving day parade")


def _session_draft(run_dir, name: str, story: dict, copy: dict) -> None:
    """A rendered draft folder as the renders branch holds it: post.json beside its card."""
    import json as _json
    folder = run_dir / name
    folder.mkdir(parents=True)
    (folder / "post.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    meta = {"mode": "photo", "writer": "template", "link": None, "scheduled_at": None, "video": None, "story_image": None,
            "image": {"path": "post.jpg", "credit": "Card: FWD", "license": "", "provider": "card", "source_url": None,
                      "photo_id": None, "subject": None},
            "copy": {"skip": False, "skip_reason": "", "first_comment": "Source: " + story["source"], "hashtags": [], **copy},
            "story": {"source_kind": "rss", "extra": {"scope": "local"}, **story}}
    (folder / "post.json").write_text(_json.dumps(meta), encoding="utf-8")


def test_render_754_one_camp_bowie_shooting_twice_a_spent_today_and_a_developing_incident_first(settings, tmp_path):
    """Dec 11, render 754: NBC 5's and CBS News Texas's reports of one officer-involved shooting on the 6700 block of Camp Bowie
    Boulevard were drafted in one run; the NBC 5 post, still unfolding (injuries unknown, a briefing "later this morning"), was
    queued for 11:54 behind three posts though 10:14 was free; NBC 5's Arlington ISD story opened "Trustees are expected to vote
    today" a day after the vote; and CBS's lead ended with its update promise and copyright line."""
    import inspect

    from ftworthtv import pipeline
    from ftworthtv.filters import incident_blocks, same_block_incident
    from ftworthtv.queue import load_draft
    from ftworthtv.session import build_manifest, free_slot, fresh_hard_news
    from ftworthtv.state import State
    from ftworthtv.writer import drop_spent_today, is_boilerplate

    nbc_t = "Police responding to officer-involved shooting in Fort Worth"
    nbc_s = ("Fort Worth police are responding to a shooting involving an officer near the 6700 block of Camp Bowie Boulevard "
             "shortly after 9 a.m. on Friday. It is unclear if anyone was injured during the incident. The circumstances surrounding "
             "the shooting have not been released at this time. Fort Worth police are expected to hold a press conference with "
             "additional details about the shooting later this morning. Check back and refresh this page for the latest updates.")
    cbs_t = "Law enforcement investigates shooting involving officers in Fort Worth, officials say"
    cbs_s = ("The shooting happened near the 6700 block of Camp Bowie Boulevard. The Fort Worth Police Department says an "
             "investigation is underway after a shooting involving its officers on Friday morning. There's no word yet on any "
             "injuries or what led up to the shooting. We'll update as more information becomes available. "
             "© 2026 CBS Broadcasting Inc. All Rights Reserved.")
    # one shooting on one block, told by two outlets in one run, is one story
    assert incident_blocks(nbc_s) == {("6700", "camp bowie")}
    assert incident_blocks("a crash near the 1200 block of E. Lancaster Ave. on Tuesday") == {("1200", "lancaster")}
    assert same_block_incident(cbs_t, cbs_s, nbc_t, nbc_s) and same_block_incident(nbc_t, nbc_s, cbs_t, cbs_s)
    assert not same_block_incident(cbs_t, cbs_s.replace("6700", "3500"), nbc_t, nbc_s)                 # another block
    assert not same_block_incident(cbs_t.replace("Fort Worth", "Dallas"), cbs_s, nbc_t, nbc_s)           # another city
    assert not same_block_incident("Crash closes lanes on Camp Bowie in Fort Worth", cbs_s, nbc_t, nbc_s)   # another kind
    assert "same_block_incident(story.title" in inspect.getsource(pipeline)        # the run's own duplicate check uses it
    # the outlet's promise and its copyright are not the story
    for line in ("We'll update as more information becomes available.", "© 2026 CBS Broadcasting Inc.", "All Rights Reserved."):
        assert is_boilerplate(line), line
    assert not is_boilerplate("There's no word yet on any injuries or what led up to the shooting.")

    # a sentence that looks ahead to the day the story was written is spent on a later day's post
    tz = settings.tz
    written = datetime(2026, 12, 10, 19, 17, 52, tzinfo=timezone.utc).astimezone(tz)
    friday = datetime(2026, 12, 11, 12, 19, tzinfo=tz)
    isd = ("Trustees are expected to vote today after 550 people weighed in. The revised plan drops class size and planning time "
           "proposals.\n\nThe Arlington ISD Board of Trustees passed a revised innovation plan after a committee addressed concerns "
           "raised by hundreds of people during public comment.")
    fresh = ("The revised plan drops class size and planning time proposals.\n\nThe Arlington ISD Board of Trustees passed a revised "
             "innovation plan after a committee addressed concerns raised by hundreds of people during public comment.")
    assert drop_spent_today(isd, written, friday) == fresh
    assert drop_spent_today(isd, written, datetime(2026, 12, 10, 18, 0, tzinfo=tz)) == isd             # the day it was written
    assert drop_spent_today("Police said today the road will reopen Monday.", written, friday) == \
        "Police said today the road will reopen Monday."                                                 # a report of that day
    assert drop_spent_today("The council will vote tonight.", written, friday) == ""

    # the queue: posts are scheduled at 9:49, 10:39, 11:04 and 11:29; at 9:59 the shooting, still unfolding, takes 10:14
    # between them, and the Arlington ISD story queues behind 11:29 without its spent sentence
    state = State(settings.state_path)
    for i, (h, m) in enumerate(((9, 49), (10, 39), (11, 4), (11, 29))):
        state.data.setdefault("posted", {})[f"p{i}"] = {"at": datetime(2026, 12, 11, h, m, tzinfo=tz).isoformat(), "title": f"Post {i}"}
    state.save()
    run_dir = tmp_path / "out" / "runs" / "20261211-094241"
    nbc_caption = nbc_s.rsplit(" Check back", 1)[0]
    _session_draft(run_dir, "01-police-responding", {"id": "2fdd4ddc4cee7058", "source": "NBC 5 DFW", "title": nbc_t, "summary": nbc_s,
                   "url": "https://www.nbcdfw.com/news/local/police-responding-to-officer-involved-shooting-in-fort-worth/4117475/",
                   "published": "2026-12-11T15:09:52+00:00", "category": "crime"},
                   {"category": "crime", "headline": nbc_t, "caption": nbc_caption})
    _session_draft(run_dir, "02-arlington-isd", {"id": "69917ac2507b898d", "source": "NBC 5 DFW",
                   "title": "Arlington ISD revised innovation plan passed after public feedback", "summary": isd.replace("\n\n", " "),
                   "url": "https://www.nbcdfw.com/news/local/arlington-isd-to-vote-on-revised-innovation-plan-after-public-feedback/4117075/",
                   "published": "2026-12-10T19:17:52+00:00", "category": "community"},
                   {"category": "community", "headline": "Arlington ISD revised innovation plan passed after public feedback",
                    "caption": isd})
    start = datetime(2026, 12, 11, 15, 59, tzinfo=timezone.utc)
    rows = {r["story_id"]: r for r in build_manifest(run_dir, settings, branch="renders/t", repo="me/repo", start=start)}
    assert rows["2fdd4ddc4cee7058"]["at"] == "2026-12-11T10:14:00-06:00"
    assert rows["69917ac2507b898d"]["at"] == "2026-12-11T11:54:00-06:00"
    assert rows["69917ac2507b898d"]["caption"] == fresh
    # four hours on, or with no room left between the posts, the shooting waits its turn
    draft = load_draft(run_dir / "01-police-responding")
    assert fresh_hard_news(draft, start) and not fresh_hard_news(draft, start + timedelta(hours=4))
    assert not fresh_hard_news(load_draft(run_dir / "02-arlington-isd"), start)
    taken = [datetime.fromisoformat(r["at"]) for r in state.data["posted"].values()] + [datetime(2026, 12, 11, 10, 14, tzinfo=tz)]
    assert free_slot(taken, start.astimezone(tz), datetime(2026, 12, 11, 11, 54, tzinfo=tz), 25, {}) is None


def test_render_756_a_studio_plug_for_a_show_and_fresh_hard_news_in_the_first_free_slot(settings, tmp_path):
    """Dec 11, render 756: FOX 4's YouTube "'Celtic Christmas' brings holiday spirit to North Texas" (two dancers in the studio
    ahead of Saturday's show) was drafted as a link post; FOX 4's "Fort Worth police fatally shoot suspect armed with knife"
    (out at 10:07 am: the Camp Bowie shooting, the man now dead) was queued for 1:09 pm behind a city call for artists, though
    11:54 was free, because its lead no longer read as still unfolding."""
    from ftworthtv.queue import load_draft
    from ftworthtv.session import build_manifest, fresh_hard_news
    from ftworthtv.sources.youtube import studio_promo, wanted_title
    from ftworthtv.state import State

    title = "'Celtic Christmas' brings holiday spirit to North Texas"
    desc = ("Irish lead dancers Ella Giammichele and Gavin Shelvin are in the studio to perform an Irish dance ahead of this "
            "Saturday's Celtic Christmas holiday show.")
    station = {"title_must_name_place": True}
    assert studio_promo(title, desc) and not wanted_title(station, title, {}, desc)
    assert studio_promo("Fort Worth Symphony gets ready for the holidays",
                        "Musicians stop by the studio to play a piece they will perform next weekend at Bass Hall.")
    # a studio interview with no show to come, a show's own news, and a fire at a studio still get in
    assert not studio_promo("Fort Worth mayor talks budget", "Mayor Mattie Parker joins us in the studio to talk about the budget.")
    assert not studio_promo("Celtic Christmas show draws a crowd in Fort Worth", "Hundreds turned out for the show on Saturday.")
    assert not studio_promo("Fire damages recording studio in Fort Worth", "Crews were called to a recording studio ahead of a concert.")
    assert wanted_title(station, "Fort Worth police investigate deadly shooting on Camp Bowie", {}, "Officers were called to the area.")

    # posts are scheduled at 10:14, 10:39, 11:04, 11:29 and 12:19; at 10:45 the shooting report, out 38 minutes, takes 11:54
    # between 11:29 and 12:19, and the call for artists queues behind 12:19
    tz = settings.tz
    state = State(settings.state_path)
    for i, (h, m) in enumerate(((10, 14), (10, 39), (11, 4), (11, 29), (12, 19))):
        state.data.setdefault("posted", {})[f"p{i}"] = {"at": datetime(2026, 12, 11, h, m, tzinfo=tz).isoformat(), "title": f"Post {i}"}
    state.save()
    run_dir = tmp_path / "out" / "runs" / "20261211-104223"
    art = "Fort Worth Convention Center seeks artists for Public Art Program"
    art_lead = ("The Fort Worth Convention Center is calling for artists and artist teams to submit their qualifications for the "
                "Public Art Program that is part of its $701 million expansion and modernization project.")
    _session_draft(run_dir, "01-fort-worth-convention-center", {"id": "39cb46e37b78ba8f", "source": "City of Fort Worth",
                   "title": art, "summary": art_lead, "category": "culture", "published": "2026-12-11T18:00:00+00:00",
                   "url": "https://www.fortworthtexas.gov/news/2026/12/Fort-Worth-Convention-Center-seeks-artists-for-Public-Art-Program"},
                   {"category": "culture", "headline": art, "caption": art_lead})
    shot = "Fort Worth police fatally shoot suspect armed with knife"
    shot_lead = ("Fort Worth police are investigating a Friday morning officer-involved shooting that killed a man who was armed "
                 "with a knife outside a substance abuse and mental health facility.")
    _session_draft(run_dir, "02-fort-worth-police-fatally-shoot", {"id": "ed400a365e2a1b5e", "source": "FOX 4 Dallas-Fort Worth",
                   "title": shot, "summary": shot_lead, "category": "crime", "published": "2026-12-11T16:07:29+00:00",
                   "url": "https://www.fox4news.com/news/fort-worth-police-fatally-shoot-suspect-armed-knife"},
                   {"category": "crime", "headline": shot, "caption": shot_lead})
    start = datetime(2026, 12, 11, 16, 45, tzinfo=timezone.utc)
    rows = {r["story_id"]: r for r in build_manifest(run_dir, settings, branch="renders/t", repo="me/repo", start=start)}
    assert rows["ed400a365e2a1b5e"]["at"] == "2026-12-11T11:54:00-06:00"
    assert rows["39cb46e37b78ba8f"]["at"] == "2026-12-11T12:44:00-06:00"
    shooting = load_draft(run_dir / "02-fort-worth-police-fatally-shoot")
    assert fresh_hard_news(shooting, start) and not fresh_hard_news(shooting, start + timedelta(hours=3))
    assert not fresh_hard_news(load_draft(run_dir / "01-fort-worth-convention-center"), start)


def test_render_758_men_charged_over_a_kill_list_are_a_crime_and_congress_is_never_searched():
    """Dec 11, render 758: CBS News Texas's "4 North Texas men charged over alleged "kill list" targeting federal judges,
    members of Congress" (four Tarrant County men charged with conspiracy) was filed as politics for "Congress", went past the
    day's spent crime posts, and searched the web for "Congress": the picture was Tucson's Hotel Congress ("Hotel Congress
    2026" on Commons). A charge "over", "after" or "following" something is a crime story and a happening (a picture of it or
    none), and the bare word Congress is never searched."""
    from ftworthtv.filters import charged, infer_category
    from ftworthtv.images.library import topic_excluded
    from ftworthtv.images.subject import happened, plan_subject, provider_queries
    title = '4 North Texas men charged over alleged "kill list" targeting federal judges, members of Congress'
    body = ("Four Tarrant County men are facing federal charges in connection with an alleged \"kill list\" targeting federal "
            "judges, law enforcement officials and members of Congress, according to an arrest affidavit.")
    story = Story(id="cd2c01f893a7fe08", source="CBS News Texas", source_kind="rss", title=title, summary=body,
                  url="https://www.cbsnews.com/texas/news/kill-list/")
    assert infer_category(story) == "crime"                # the crime cap holds it, as it held FOX 4's police-shooting videos
    assert happened(title)                                 # a picture of the case itself, or none: never a file photo
    plan = plan_subject(title, body, "politics")
    assert plan.mode == "institution" and "Congress" not in plan.search_names and not plan.fallback_topics
    assert provider_queries(plan, title, "politics", people_allowed=True) == []
    assert topic_excluded("capitol", f"{title} {body}")    # and the Texas Capitol never stands in for Congress
    # the same charge in other words (all from saved drafts but the last two)
    for t in ("Driver charged after pedestrian killed in South Austin crash",
              "North Texas teen faces federal charges after police find weapon with 'machine-gun conversion device'",
              "Fort Worth narcotics officer facing drug charges, officials say", "Teen charged following school threat",
              "Man faces new murder charges"):
        assert charged(t) and happened(t), t
        assert infer_category(Story(id=t, source="t", source_kind="rss", title=t, summary="", url="https://x/" + t)) == "crime", t
    # a bill is not a charge
    for t in ("Fort Worth residents charged over $500 in water fees", "Drivers face new charges for toll roads",
              "Fort Worth faces higher water charges", "Customers overcharged for parking"):
        assert not charged(t), t
    # whoever else the headline names is searched as before; Congress itself never is
    faa = plan_subject("FAA head to testify before Congress for first time since nationwide ground stop", "", "politics")
    assert "FAA" in faa.search_names and "Congress" not in faa.search_names
    for t in ("Americans need help affording homes. Can Congress deliver?", "U.S. Congress approves defense bill"):
        p = plan_subject(t, "", "politics")
        assert p.mode == "institution" and not p.search_names, (t, p)
    # other things named Congress keep their own full names
    assert "Library of Congress" in plan_subject("Library of Congress adds Texas song to National Recording Registry", "",
                                                 "culture").search_names
    assert "Austin Congress Avenue" in plan_subject("Austin's Congress Avenue to close for parade", "", "events").search_names


def test_render_759_one_coach_introduced_twice_and_a_series_wrapping_its_filming(settings, now):
    """Dec 11, render 759: NBC 5's "Eck starts at TCU from much different point after major turnarounds at lower levels" (the AP's
    story of Jason Eck's introduction, "Eck said Thursday") was drafted the morning after ESPN's "Eck embraces high expectations at
    TCU, sees 'reload' rather than rebuild" (the same introduction) went out on Thursday night; and Deadline's "'From' Wraps
    Filming For Fifth & Final Season" (an MGM+ series shot in Nova Scotia) passed as a national moment on "final season" and was
    drafted with the movie beat's 4DX theater seats, "film " having matched "Filming". `now` is a Thursday, 5:30 pm Central."""
    from ftworthtv.filters import filter_stories, industry_trade, same_introduction
    from ftworthtv.images.library import phrase_in, topics_for
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    nbc = "Eck starts at TCU from much different point after major turnarounds at lower levels"
    lead = ("TCU officially introduced Eck as its new head coach to revive the football team after struggling in recent seasons "
            "under Sonny Dykes. Jason Eck is starting from a much different point in his new job at TCU, a Big 12 school with plenty "
            "of resources and recent sustained success, after overseeing quick turnarounds at New Mexico and Idaho. \"I think it's "
            "exciting because I had higher standards than probably the fan base did,\" Eck said Thursday.")
    espn = "Eck embraces high expectations at TCU, sees 'reload' rather than rebuild"
    assert same_introduction(nbc, lead, espn)
    # the hire itself, reported before he was introduced, is other news; his introduction is news once
    assert not same_introduction(nbc, lead, "TCU targets Jason Eck as next coach: New Mexico boss emerges as leading candidate")
    assert same_introduction("TCU officially introduces Jason Eck as new head football coach", "", espn)
    # the coach is one of the two names: two teams are not his introduction
    assert not same_introduction("TCU video Andy Avalos introduced as interim coach before Tech | NBC DFW", "",
                                 "TCU Defeated by No. 11 Texas Tech")
    assert same_introduction("TCU video Andy Avalos introduced as interim coach before Tech | NBC DFW", "",
                             "TCU interim HC Andy Avalos introduced ahead of regular-season finale against TTU")
    # a story that introduces nobody is weighed by the other rules
    assert not same_introduction("Eck hires Hoover as TCU defensive coordinator", "Jason Eck hired Hoover on Friday.", espn)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["espn"] = {"at": (now - timedelta(hours=3)).isoformat(), "category": "sports", "scope": "local",
                                    "kind": "rss", "source": "ESPN College Football", "title": espn}
    state.save()
    story = Story(id="nbc", source="NBC 5 DFW", source_kind="rss", title=nbc, summary=lead,
                  url="https://www.nbcdfw.com/news/sports/ncaaf/jason-eck-starts-at-tcu/4117512/", published=now - timedelta(hours=1),
                  category_hint="sports", always_relevant=True)
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    why = {s.id: r for s, r in report.skipped}
    assert not report.drafts
    assert why["nbc"].startswith("same news already posted: Eck embraces high expectations"), why
    # a production starting, wrapping or under way is the trades' production beat
    for t in ("‘From’ Wraps Filming For Fifth & Final Season", "‘From’ Wraps Production on Fifth and Final Season",
              "Jack Champion Cast In ‘Letting Go’, Filming Underway", "Rosalind Chao & Manny Jacinto Wrap Filming On ‘Certain, Vermont’",
              "‘Birdwatchers’: Production Wraps On CBC’s Canadian Dramedy", "Cameras roll on ‘Landman’ season 3"):
        assert industry_trade(t), t
    for t in ("‘From’ final season premieres in April", "Stranger Things series finale breaks Netflix record",
              "Tesla begins production of Cybercab at Giga Texas", "Gunman begins shooting at mall, police say",
              "Taylor Sheridan's 'Landman' films in Fort Worth this week"):
        assert not industry_trade(t), t
    deadline = Story(id="deadline", source="Deadline", source_kind="rss", title="‘From’ Wraps Filming For Fifth & Final Season",
                     summary="The cast of From has wrapped filming for their fifth and final season. From is filmed in Halifax, "
                             "Nova Scotia, and is expected to premiere in 2027.",
                     url="https://deadline.com/2026/12/from-season-5-filming-ends-1237248366/", published=now - timedelta(minutes=40),
                     extra={"national": True})
    variety = Story(id="variety", source="Variety", source_kind="rss", title="‘From’ Wraps Production on Fifth and Final Season",
                    summary="The MGM+ series From has wrapped production on its fifth and final season.",
                    url="https://variety.com/2026/tv/news/from-final-season-5-production-wrap-1236972577/",
                    published=now - timedelta(hours=1), extra={"national": True})
    kept, dropped = filter_stories([deadline, variety], settings, State(settings.state_path), now)
    assert not kept
    assert {s.id: r for s, r in dropped} == {"deadline": "industry trade news about final season, not the moment itself",
                                             "variety": "industry trade news about final season, not the moment itself"}
    # "film " with its space is the noun: the theater seats stand for going to the movies, never for filming something
    title = "‘From’ Wraps Filming For Fifth & Final Season"
    assert "movies" not in topics_for(f"{title} {deadline.summary}", "other", "national", title=title)
    assert not phrase_in("film ", " the batman 2 was filmed in chronological order ")
    assert phrase_in("film ", " a new film opens friday ") and phrase_in("film ", " three films top the box office ")
    assert "movies" in topics_for("Wicked: For Good film tops box office", "culture", "national",
                                  title="Wicked: For Good film tops box office")
    assert phrase_in("shot ", " two shots fired ") and phrase_in("mayor ", " mayors meet ")
    assert phrase_in("snow", " snowing again ")                # a phrase without its space keeps its -ed and -ing endings


def test_render_761_an_event_that_comes_to_north_texas_needs_our_side_named():
    """Dec 11, render 761: WFAA's YouTube "World Robotics Championship comes to North Texas" ("..., inspiring kids to learn in
    new ways."; a 13-second clip of an arena floor, no city named) was drafted as a link post."""
    from ftworthtv.sources.youtube import names_our_place, wanted_title
    wfaa = {"name": "WFAA", "title_must_name_place": True, "id": "UCBu0KdNokE4MqdkacvH37_A", "handle": "@WFAA8"}
    title = "World Robotics Championship comes to North Texas"
    desc = "World Robotics Championship comes to North Texas, inspiring kids to learn in new ways."
    assert not names_our_place(title.lower(), desc)
    assert not wanted_title(wfaa, title, {}, desc)
    # a championship, festival or show is held at one venue in a 13-county region: ours only when our side is named
    assert not names_our_place("holiday light shows return to north texas", "Displays opened this weekend.")
    assert not names_our_place("nonprofit brings national spelling bee finals to dfw", "")
    assert names_our_place(title.lower(), desc + " Teams compete through Sunday at Will Rogers Memorial Center in Fort Worth.")
    assert wanted_title(wfaa, "Robotics championship comes to Fort Worth", {}, "")
    # what comes to all of the region stays the region's
    assert names_our_place("arctic blast comes to north texas", "Temperatures drop into the 20s tonight.")
    assert names_our_place("flu season arrives in north texas", "Doctors say cases are rising.")
    assert names_our_place("north texas storms knock out power overnight | nbc dfw")


def test_render_761_a_price_cut_is_a_deal_post_and_stealing_the_spotlight_is_no_theft(settings):
    """Dec 11, render 761: The Verge's "Marvel’s Wolverine for PS5 is half off for the next several hours" (an Amazon deal for
    Prime members) passed the filter as news, was filed as crime for its page's "didn't exactly steal the spotlight", and was
    saved for the next day's render because only the day's crime cap held it back."""
    from datetime import datetime, timezone
    from ftworthtv.filters import filter_stories, infer_category, shopping_guide
    from ftworthtv.models import Story
    from ftworthtv.state import State
    now = datetime(2026, 12, 11, 19, 15, tzinfo=timezone.utc)
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Marvel’s Wolverine for PS5 is half off for the next several hours"
    url = "https://www.theverge.com/gadgets/1054737/marvel-wolverine-playstation-5-deal-sale"
    feed = ("Amazon is offering a limited time deal for Prime members looking to score the best price yet on Marvel’s Wolverine, "
            "the third-person slash-em-up by Insomniac Games. Originally $69.99, but recently knocked down to $49.99 during Black "
            "Friday, another $15 off that sale price is a nice holiday deal. The price will go back up at […]")
    s = Story(id="verge-wolverine", source="The Verge", source_kind="rss", title=title, summary=feed,
              published=datetime(2026, 12, 11, 15, 3, 52, tzinfo=timezone.utc), url=url, extra={"national": True})
    # IGN's deals roundup named the same game, which made it a two-outlet moment, so the national tier let the deal through
    ign = Story(id="ign-deals", source="IGN", source_kind="rss",
                title="Today’s Best Deals: GTA 6 for Xbox, Nex Playground, and Marvel’s Wolverine", summary="",
                published=datetime(2026, 12, 11, 14, 0, tzinfo=timezone.utc), url="https://www.ign.com/articles/deals-today",
                extra={"national": True})
    kept, dropped = filter_stories([s, ign], settings, State(settings.state_path), now)
    assert s not in kept and any(x is s and r == "shopping guide, not news" for x, r in dropped), dropped
    # a headline announcing a price cut on a product is a deal post
    for t in ("This big and bold Bose Bluetooth speaker is $120 off right now",
              "The Cosmere RPG Core Rulebook for The Stormlight Archive Is 50% Off Today",
              "Harman Kardon’s classic, see-through SoundSticks 4 are half off"):
        assert shopping_guide(t), t
    for t in ("Tesla stock is 30% off its record high after earnings",
              "Fort Worth water rates go up 5% in January",
              "Fort Worth Stock Show tickets go on sale Friday",
              "Half of Tarrant County voters skipped the runoff"):
        assert not shopping_guide(t), t
    # stealing the spotlight or the show is no theft; a stolen truck still is
    page = ("$34.99 is the best deal we’ve seen yet. It beats the previous lowest price by $15. Amazon is offering a limited time "
            "deal for Prime members. The price will go back up at 8:00PM ET / 5:00PM PT. Wolverine kicked off a busy season of game "
            "releases in September, and it didn’t exactly steal the spotlight for all that long.")
    s.summary = page
    assert infer_category(s) != "crime"
    for t, lead in (("Man stole a truck from a Fort Worth dealership, police say", "Police said the man drove off with it."),
                    ("Thieves steal catalytic converters from church vans", "Arlington police are looking for two people.")):
        assert infer_category(Story(id="t", source="FOX 4", source_kind="rss", title=t, summary=lead, published=now,
                                    url="https://example.com/t")) == "crime", t


def test_render_762_a_reel_of_an_address_already_posted_is_that_story_again(settings):
    """Dec 11, render 762: the City of Fort Worth's YouTube Short "The Future of Fort Worth is Bright! | 2026 State of the City
    Address", a highlight reel of the Dec 10 speech, was drafted as a link post the day after "Fort Worth Mayor Mattie Parker will
    deliver her last state of the city speech" went out: the address's own name never made a topic phrase."""
    from ftworthtv.filters import filter_stories
    from ftworthtv.state import State
    posted = "Fort Worth Mayor Mattie Parker will deliver her last state of the city speech"
    reel = "The Future of Fort Worth is Bright! | 2026 State of the City Address"
    tz = timezone(timedelta(hours=-6))
    now = datetime(2026, 12, 11, 13, 43, tzinfo=tz)                               # Friday, 1:43 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data = {"posted": {"60c11e89a01bf42b": {"at": "2026-12-10T06:27:00-06:00", "title": posted, "category": "politics",
                                                  "scope": "local", "kind": "video", "source": "WFAA"}}}
    state.save()
    s = Story(id="48a8f27c8a27047a", source="City of Fort Worth", source_kind="video", title=reel, summary="",
              url="https://www.youtube.com/watch?v=RvKVdIemZoo", published=datetime(2026, 12, 11, 19, 29, 59, tzinfo=timezone.utc),
              category_hint="community", image_policy="none", official=True, always_relevant=True, weight=0.9,
              extra={"video_id": "RvKVdIemZoo", "channel": "City of Fort Worth", "handle": "@CityofFortWorth", "views": 1,
                     "feed_title": "City of Fort Worth", "scope": "local"})
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r.startswith("a video of a story already posted") for x, r in dropped), dropped

    from ftworthtv.filters import same_annual_address, same_topic_phrase
    assert same_annual_address(reel, posted) and same_topic_phrase(reel, posted)
    assert same_annual_address("Tarrant County Judge gives State of the County address",
                               "Tarrant County judge to deliver State of the County speech Friday")
    # another place's address, another kind of address, or the same city's other news is not that story
    assert not same_annual_address("Arlington Mayor Jim Ross delivers State of the City address", posted)
    assert not same_annual_address("Live now: Houston Mayor John Whitmire delivers 2026 State of the City address", posted)
    assert not same_annual_address("Fort Worth ISD superintendent gives State of the District address", posted)
    assert not same_topic_phrase("Fort Worth City Council approves 2027 budget", posted)
    assert not same_topic_phrase(reel, "Fort Worth City Council approves new budget for parks")


def test_render_765_a_school_lockdown_is_a_happening_never_another_districts_bus(settings):
    """Dec 11, render 765: WFAA's "Chisholm Trail High School returns to class after Friday lockdown" (a report of a student
    with a gun had locked down the Eagle Mountain-Saginaw ISD campus in north Fort Worth) was drafted with the library's "Dell
    City ISD school bus", a West Texas district's bus more than 400 miles away, through the school's fallback topic school-bus.
    A lockdown, a shelter-in-place order, a bomb threat or an evacuation order is something that happened at that place: it
    takes a picture of it or none, and no bus, campus or skyline stands in for it."""
    from ftworthtv.images.subject import happened
    from ftworthtv.pipeline import run
    title = "Chisholm Trail High School returns to class after Friday lockdown"
    assert happened(title)
    # the same kind of order (all from saved drafts and reviews but the last, the story's own first headline)
    for t in ("Lockdown lifted at Liberty Hill High School; person of interest detained by police",
              "Conroe ISD lifts lockdowns after threatening call is determined to be a hoax",
              "Lockdown lifted at Houston-area hospital",
              "Classes continued at Anderson High School amid reported bomb threat",
              "Fire at Weatherford Aerospace prompts shelter-in-place order",
              "Shelter-in-place issued as Hood County Sheriff's Office searches for \"dangerous\" suspect amid Blue Alert",
              "Evacuation order lifted after gas leak stopped in northwest Dallas, officials say",
              "Student with a gun report leads to lockdown at Chisholm Trail High School"):
        assert happened(t), t
    # a pandemic's lockdowns, a cornerback, a defense that locks a team down and a labor lockout happen nowhere we can show
    for t in ("U.K. charity honoring WWII veteran who raised millions walking laps during COVID-19 lockdowns to be disbanded",
              "Cowboys sign lockdown corner to one-year deal",
              "St. John's locks down No. 6 Arizona for elusive nonconference win",
              "Everything you need to know about the MLB lockout",
              "Keller ISD approves new school calendar"):
        assert not happened(t), t

    now = datetime(2026, 12, 11, 21, 12, tzinfo=timezone.utc)                     # Friday, 3:12 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    story = Story(id="60ea3cb29d75449b", source="WFAA", source_kind="rss", title=title,
                  summary="The school has since returned to 'normal operating status' and will finish out the day, according to "
                          "school officials.",
                  url="https://www.wfaa.com/article/news/local/student-with-a-gun-report-leads-to-lockdown-chisholm-trail-high-school/"
                      "287-810f7320-4e15-409c-86b0-f037ef0ee182",
                  published=datetime(2026, 12, 11, 20, 48, 53, tzinfo=timezone.utc), weight=0.8,
                  extra={"feed_title": "WFAA RSS Feed: local", "national": False, "feed_tags": ["local", "news", "education", "home"],
                         "scope": "local"})
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.image and d.image.photo_id) for d in report.drafts]
    assert ("60ea3cb29d75449b", "no picture of the subject that we may use") in [(s.id, r) for s, r in report.skipped], \
        (report.skipped, report.dropped)


def test_render_767_another_city_setting_up_a_team_of_its_own_is_its_government(settings):
    """Dec 11, render 767: WFAA's "Dallas launches executive team to spearhead downtown sports district with Mavericks" (lead:
    "City Manager Tolbert announced the creation of Dallas' NEXT Executive Delivery Team, ..."), from the station's sports feed,
    was drafted as a DFW sports text card. Another DFW city launching, forming or naming a team, task force, office or committee
    of its own staff is that city's government, whatever the unit is for."""
    from ftworthtv.filters import another_dfw_citys_government, filter_stories
    from ftworthtv.state import State
    now = datetime(2026, 12, 11, 22, 12, tzinfo=timezone.utc)                     # Friday, 4:12 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Dallas launches executive team to spearhead downtown sports district with Mavericks"
    lead = ("City Manager Tolbert announced the creation of Dallas' NEXT Executive Delivery Team, who'll lead development of the "
            "downtown sports and entertainment district.")
    s = Story(id="1acedac3de4baca6", source="WFAA Sports", source_kind="rss", title=title, summary=lead,
              published=datetime(2026, 12, 11, 21, 58, 27, tzinfo=timezone.utc),
              url="https://www.wfaa.com/article/money/business/dallas-launches-executive-team-spearhead-downtown-sports-district-"
                  "with-mavericks/287-04e9ed99-e6b6-4d6f-a1b5-771a0d64c67e",
              extra={"feed_title": "WFAA RSS Feed: sports", "national": False,
                     "feed_tags": ["business", "money", "local", "news", "mavericks", "sports", "nba", "home"], "scope": "dfw"})
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r == "another city's government" for x, r in dropped), (kept, dropped)
    assert another_dfw_citys_government(title, metroplex_only=True)
    for t in ("Plano forms task force on homelessness", "Frisco creates new Office of Economic Development",
              "Irving names 9-member advisory board for its entertainment district", "Dallas sets up steering committee for fair park"):
        assert another_dfw_citys_government(t), t
    # the arena deal itself sets up nothing; a team's special-teams coach, front office or superteam is sports; ours is ours
    for t in ("Dallas advances $3.2 billion Mavericks arena deal downtown",
              "Dallas names new special teams coordinator after loss to Eagles", "Dallas names new front office chief",
              "Dallas forms superteam with trade for star guard", "Fort Worth launches executive team for convention center plan",
              "Dallas Cowboys name new defensive coordinator"):
        assert not another_dfw_citys_government(t), t


def test_render_768_an_election_never_takes_another_citys_skyline(settings, tmp_path, monkeypatch):
    """Dec 11, render 768: NBC 5's "North Texas voters head back to the polls Saturday for five midterm runoff races" (three
    council seats and two appraisal district board seats in Tarrant and Denton counties) was drafted for 4:56 pm with the
    library's "Dallas Skyline at Dusk": the library has no voting photo, City Hall's one photo is a June view kept out of
    December, and the DFW scope's default came next. A government or an election takes the voting beat, City Hall, the
    courthouse or the Capitol, or no picture: never a city view, ours or another city's, and the web is not searched for one."""
    import ftworthtv.images as images
    from ftworthtv.images import library
    from ftworthtv.images.library import topics_for
    from ftworthtv.models import PostDraft
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    season = library.in_season
    monkeypatch.setattr(library, "in_season", lambda entry, month: season(entry, 12))   # the library as it stands in December
    title = "North Texas voters head back to the polls Saturday for five midterm runoff races"
    summary = ("Voters in Denton and Tarrant counties head back to the polls Saturday, Dec. 12. See the five runoff races and where "
               "to vote. Voters in Denton and Tarrant counties will return to the polls Saturday, Dec. 12, to decide five nonpartisan "
               "races left undecided in the November midterm election. Voters will make their final decisions for three city "
               "council seats and two appraisal district board seats.")
    chain = topics_for(f"{title} {summary}".lower(), "politics", "dfw", title=title)
    assert chain[:1] == ["voting"] and not {"dallas-skyline", "skyline", "downtown"} & set(chain), chain
    named = "Dallas skyline to glow blue for election night"                        # a headline that names the view keeps it
    assert "dallas-skyline" in topics_for(named.lower(), "politics", "dfw", title=named)
    now = datetime(2026, 12, 11, 22, 43, tzinfo=timezone.utc)                     # Friday, 4:43 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    settings.max_posts = 2
    story = Story(id="1e8f33888890adf3", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary,
                  url="https://www.nbcdfw.com/news/politics/lone-star-politics/north-texas-voters-head-back-to-the-polls-saturday-"
                      "for-five-midterm-runoff-races/4117692/",
                  published=datetime(2026, 12, 11, 21, 59, 40, tzinfo=timezone.utc),
                  extra={"feed_title": "NBC 5 Dallas-Fort Worth", "national": False, "feed_tags": ["post"], "scope": "dfw"})
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.image and d.image.photo_id) for d in report.drafts]
    assert ("1e8f33888890adf3", "no picture of the subject that we may use") in [(s.id, r) for s, r in report.skipped], \
        (report.skipped, report.dropped)
    # online, the beat search would come next with the writer's default for politics ("Fort Worth skyline"): it is not made
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append(a) or None)
    settings.offline = False
    story.category = "politics"
    copy, writer = write_copy(story, settings, now)
    copy = copy.model_copy(update={"category": "politics"})
    assert "skyline" in (copy.image_query or "").lower(), copy.image_query
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls == [] and asset.provider in ("card", "placeholder"), (calls, asset)


def test_render_769_a_story_told_from_a_day_decades_ago_is_a_history_feature(settings):
    """Dec 11, render 769: MLB.com's "Rangers' first franchise no-hitter earned rookie pitcher a 33% raise on the spot" (the
    team site's Rangers News feed; lead: "On July 30, 1973 -- in the midst of the Rangers' second season -- Bibby tossed the
    first no-hitter in franchise history ...") was drafted as a DFW sports text card for 5:26 pm. Its headline opens on no look
    back, but the story is told from a dated day 53 years ago with nothing of today in its own words: a history feature."""
    from ftworthtv.filters import filter_stories, history_feature
    from ftworthtv.state import State
    now = datetime(2026, 12, 11, 23, 12, tzinfo=timezone.utc)                     # Friday, 5:12 pm Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Rangers' first franchise no-hitter earned rookie pitcher a 33% raise on the spot"
    summary = ("When Rangers owner Bob Short handed rookie pitcher Jim Bibby a $5,000 raise deep in the bowels of the Oakland "
               "Coliseum on a hot summer night, Bibby felt it. On July 30, 1973 -- in the midst of the Rangers’ second season -- "
               "Bibby tossed the first no-hitter in franchise history against the defending and eventual World Series champion "
               "Athletics. Bibby, whose salary was initially $15,000 that year, earned a $5,000 raise from Short after the game. "
               "“This is my biggest thrill in sports,” Short said that night. “I guess I’ll just have to pitch a no-hitter next "
               "time and keep getting richer,” Bibby said. But there was something else also on Bibby’s mind: “I bet I lost 10 "
               "pounds by the time it was over. But I’m gonna get it all back in the clubhouse with some of that good cold beer "
               "and I’m ready for it right now.” Deemed a \"failure\" earlier in the 1973 season with the Cardinals, Bibby was…")
    s = Story(id="394dcba5aa96cd00", source="Texas Rangers (MLB.com)", source_kind="rss", title=title, summary=summary,
              published=datetime(2026, 12, 11, 23, 6, 35, tzinfo=timezone.utc),
              url="https://www.mlb.com/rangers/news/jim-bibby-first-rangers-no-hitter",
              extra={"feed_title": "Rangers News", "national": False, "feed_tags": [], "scope": "dfw"})
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r == "a history feature (a story told from a day decades ago), not news"
                            for x, r in dropped), (kept, dropped)
    assert history_feature(title, summary, now)
    assert history_feature("The night Nolan Ryan threw his seventh no-hitter",
                           "In 1991, Nolan Ryan, 44, struck out 16 Blue Jays at Arlington Stadium.", now)
    assert history_feature("How the Stockyards became Cowtown", "On Oct. 5, 1887, the first cattle pens opened north of the Trinity.",
                           now)
    # a quote is the past speaking ("right now" in 1973); the story's own "now", a recent year or day, a death, an arrest, a
    # number retired, a reunion, a homecoming "85 years after", a postgame streak since 1991 or a reopening keep their news
    for t, lead in (
            ("Postgame Notes - vs. Utah", "TCU has now scored in 432 consecutive games. The Frogs were last shutout on Nov. 16, 1991."),
            ("Former Rangers pitcher Jim Bibby dies at 65", "Bibby, who threw the first no-hitter on July 30, 1973, died at home."),
            ("Police arrest suspect in 1999 killing of Fort Worth teen", "On July 4, 1999, 12-year-old Jane Doe vanished from her home."),
            ("Rangers to retire Jim Bibby's number", "On July 30, 1973, Bibby threw the first no-hitter in franchise history."),
            ("TCU's 2010 Rose Bowl team reunites in Fort Worth", "On Jan. 1, 2011, TCU beat Wisconsin 21-19 in the Rose Bowl."),
            ("North Texas sailor returns home nearly 85 years after attack on Pearl Harbor",
             "Kenneth Lee Lynch was killed Dec. 7, 1941, in the attack on Pearl Harbor."),
            ("Cowboys clinch playoff spot", "The Cowboys beat the Giants 31-10 on Sunday, their first win in New York since Nov. 4, 2012."),
            ("Historic Fort Worth Public Market reopens after 30 years",
             "For the first time in 30 years, the doors of Fort Worth's historic Public Market building are open to the public again."),
            ("Rangers recall the 2011 World Series in new documentary", "On Oct. 27, 2011, the Rangers were one strike away. It airs in 2026."),
            ("Fort Worth's oldest bar marks its 100th year", "In 1926, the saloon opened on Exchange Avenue; the party is this weekend.")):
        assert not history_feature(t, lead, now), t


_NWS_DEC_11 = [("This Afternoon", "2026-12-11T17:00:00-06:00", True, 72, "Sunny"),
               ("Tonight", "2026-12-11T18:00:00-06:00", False, 54, "Partly Cloudy"),
               ("Saturday", "2026-12-12T06:00:00-06:00", True, 74, "Sunny"),
               ("Saturday Night", "2026-12-12T18:00:00-06:00", False, 42, "Clear"),
               ("Sunday", "2026-12-13T06:00:00-06:00", True, 55, "Mostly Sunny then Chance Rain Showers"),
               ("Sunday Night", "2026-12-13T18:00:00-06:00", False, 33, "Chance Rain Showers then Chance Rain And Snow Showers"),
               ("Monday", "2026-12-14T06:00:00-06:00", True, 52, "Sunny"),
               ("Monday Night", "2026-12-14T18:00:00-06:00", False, 32, "Mostly Clear")]


def test_render_770_a_forecast_headline_the_weather_service_contradicts_is_dropped(settings, monkeypatch):
    """Dec 11, render 770: WFAA's YouTube "DFW Weather: Chilly and breezy start to the weekend is ahead" was drafted as a
    link post for 6:41 pm while its own 7-day graphic (Saturday 73 and sunny) and the National Weather Service (tonight 54,
    Saturday 74 and sunny, the front Saturday night) said otherwise. A forecast headline that promises cold for days the
    forecast puts warm (or warmth for cold ones) is held to the weather service's periods and dropped."""
    from zoneinfo import ZoneInfo
    import ftworthtv.sources.nws as nws
    from ftworthtv.filters import forecast_claim, forecast_contradiction
    from ftworthtv.pipeline import drop_contradicted_forecasts, run
    periods = [{"name": n, "startTime": s, "isDaytime": d, "temperature": t, "shortForecast": f} for n, s, d, t, f in _NWS_DEC_11]
    now = datetime(2026, 12, 11, 23, 42, tzinfo=timezone.utc)                     # Friday, 5:42 pm Central
    local = now.astimezone(ZoneInfo("America/Chicago"))
    title = "DFW Weather: Chilly and breezy start to the weekend is ahead"
    why = forecast_contradiction(title, periods, local)
    assert "Tonight at 54°F" in why and "Saturday at 74°F" in why, why
    # cold for a warm night or day is wrong; a claim the forecast bears out, two claims, two days or no day are not judged
    assert forecast_contradiction("Freezing temps tonight", periods, local)
    assert forecast_contradiction("Chilly tomorrow", periods, local)
    for t in ("Dallas Weather: DFW swings from near 70 to windy chill, rain chances and freezing mornings",
              "Coldest air of season? North Texas to stay warm ahead of rain, cold front",
              "DFW Weather: Heading into a warm-up before another major cool-down", "Cold front arrives Saturday night",
              "Chilly Sunday ahead", "Cold weekend ahead", "Warm weekend ahead", "Warm and sunny Saturday", "Mild tonight",
              "Sunday night: rain and snow showers, freezing", "Bitter cold Monday", "Chilly Saturday, cold Sunday",
              # each would read as cold for a warm tomorrow or Saturday or tonight without the word that keeps it out:
              # a front's hour, part of a day, a second clause, another weekend, a negation, a comparison, a freeze by
              # day, another place
              "Cold front arrives Saturday", "Chilly Saturday morning", "Chilly tomorrow, but sunny",
              "Chilly next weekend", "Not as cold Saturday", "Colder Saturday", "Freezing temps possible Saturday",
              "Clear and cold tonight in the Hill Country", "Cold weather west of DFW tomorrow"):
        assert not forecast_contradiction(t, periods, local), t
    assert not forecast_contradiction(title, [], local)
    # warmth for cold days is wrong the same way; a warm-up, a comparison and a 'before' are not judged
    cold = [dict(p, temperature=p["temperature"] - 30) for p in periods]          # Saturday 44, Sunday night 3
    assert "Saturday at 44°F" in forecast_contradiction("Warm and sunny Saturday", cold, local)
    for t in ("Temperatures warm up Saturday", "Warmer Saturday", "Not as warm Saturday",
              "Sunny, mild weather before Monday storm chances"):
        assert not forecast_contradiction(t, cold, local), t
    # the station headlines of the last three weeks that are held to the forecast, and some that are not
    for t in ("Windy and chilly Sunday for North Texas", "Freeze warning in North Texas Tuesday night",
              "Warm temperatures, rain chances this weekend", "LIVE RADAR: Sunny and Cool afternoon, clear and cold tonight"):
        assert forecast_claim(t), t
    for t in ("Chilly Monday morning for North Texas", "Weekend cold front brings wind, spotty rain, colder temps",
              "Sunny, mild weather before Thursday storm chances", "Cooler temperatures tonight, warming by mid-week",
              "Forecast: Warming trend continues; quick shower chance on Thursday",
              "DFW Weather: Freeze warning issued for Wednesday in 7 day forecast",
              "Forecast: Light freeze over parts of the Hill Country tonight",
              "DFW Weather: Cold temperatures remain tonight but sun comes out for Thanksgiving",
              "Austin cold weather shelters opening Wednesday evening"):
        assert not forecast_claim(t), t
    # the pipeline asks the weather service only for a weather headline with a claim, and drops the one it contradicts
    calls = []
    monkeypatch.setattr(nws, "fetch_periods", lambda s: calls.append(1) or periods)
    story = Story(id="47840fa67cc9155c", source="WFAA", source_kind="video", title=title,
                  summary="Plus, some rain chances in the forecast.", url="https://www.youtube.com/watch?v=qWYYnzQ4u6c",
                  published=datetime(2026, 12, 11, 22, 35, 9, tzinfo=timezone.utc), weight=0.595,
                  image_url="https://i2.ytimg.com/vi/qWYYnzQ4u6c/hqdefault.jpg",
                  extra={"video_id": "qWYYnzQ4u6c", "channel": "WFAA", "handle": "@WFAA8", "views": 158, "feed_title": "WFAA",
                         "scope": "dfw"})
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts and calls == [1]
    assert [r for s, r in report.dropped if s is story] == [
        "a forecast the weather service contradicts: the headline says cold for the start of the weekend, but the National "
        "Weather Service has Tonight at 54°F (Partly Cloudy) and Saturday at 74°F (Sunny)"], report.dropped
    # a weather headline that makes no claim to hold is kept without asking the weather service
    front = Story(id="front-saturday", source="WFAA", source_kind="video", title="DFW Weather: Cold front arrives Saturday",
                  summary="", url="https://www.youtube.com/watch?v=front", published=now, category="weather")
    assert drop_contradicted_forecasts([front], settings, now) == ([front], []) and calls == [1]


def test_render_771_an_attribution_that_closes_a_sentence_takes_no_and(settings):
    """Dec 11, render 771: WFAA's YouTube description "The list, found in a Bedford home, included both Republican and
    Democratic parties, and the Department of Justice said in a press release." went into the link post's caption as it was.
    An attribution that closes a sentence never takes "and", in a video's caption or an article's; one that goes on to say
    something ("said in a statement that ...", "said she was pleased") keeps it."""
    from ftworthtv.writer import _mend_attribution, write_copy
    now = datetime(2026, 12, 12, 0, 12, tzinfo=timezone.utc)
    st = Story(id="60172dbf5a0bf6e9", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=N-wPbUpNYT0",
               published=datetime(2026, 12, 11, 23, 55, 44, tzinfo=timezone.utc),
               title="4 North Texas men authored 'KILL' list filled with federal officials, DOJ says",
               summary="The list, found in a Bedford home, included both Republican and Democratic parties, and the Department of "
                       "Justice said in a press release.",
               extra={"video_id": "N-wPbUpNYT0", "channel": "WFAA", "handle": "@WFAA8", "feed_title": "WFAA", "scope": "dfw"})
    st.category = "politics"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption.startswith(
        "WATCH: 4 North Texas men authored 'KILL' list filled with federal officials, DOJ says\n\nThe list, found in a Bedford "
        "home, included both Republican and Democratic parties, the Department of Justice said in a press release.\n"), copy.caption
    rss = Story(id="r771", source="FOX 4 Dallas-Fort Worth", source_kind="rss", url="https://www.fox4news.com/news/x",
                published=datetime(2026, 12, 11, 23, 30, tzinfo=timezone.utc), title="Man found dead inside burning Fort Worth home",
                summary="Firefighters found a man dead inside a burning home in east Fort Worth on Thursday night, and Fort Worth "
                        "Fire said in a statement. The cause of the fire is under investigation.")
    rss.category = "breaking"
    copy, _ = write_copy(rss, settings, now, force_template=True)
    assert "in east Fort Worth on Thursday night, Fort Worth Fire said in a statement." in copy.caption, copy.caption
    for s, want in (("The man was taken to a hospital, and police said.", "The man was taken to a hospital, police said."),
                    ("Two people were hurt, and Fort Worth police said Thursday.", "Two people were hurt, Fort Worth police said Thursday."),
                    ("The road reopened, and TxDOT said on X.", "The road reopened, TxDOT said on X.")):
        assert _mend_attribution(s) == want, s
    for s in ("Police arrested the man, and the department said in a statement that more arrests could follow.",
              "The council approved the plan, and Mayor Mattie Parker said she was pleased.",
              "The store closed, police said.", "He pleaded guilty, and his lawyer said nothing.",
              "The Rangers won, and Bruce Bochy said after the game that the team is ready."):
        assert _mend_attribution(s) == s, s


def test_render_772_a_reopening_years_after_an_explosion_is_not_breaking_news(settings):
    """Dec 11, render 772: WFAA's "Fort Worth hotel reopens nearly three years after massive explosion" (the Sandman Hotel,
    January 2024) was filed as breaking news for "explosion" and drafted as a text card for 7:06 pm. An incident a year or
    years back is the story's history: a reopening, a rebuild or an anniversary after it is not breaking news, and with no
    picture of the hotel there is no post. A new incident in the headline's own clause still is breaking news."""
    from ftworthtv.filters import aftermath_story, infer_category
    from ftworthtv.pipeline import run
    now = datetime(2026, 12, 12, 0, 42, tzinfo=timezone.utc)
    story = Story(id="73a995216a627ca0", source="WFAA", source_kind="rss",
                  title="Fort Worth hotel reopens nearly three years after massive explosion",
                  summary="The blast at the Sandman Hotel in Fort Worth injured nearly two dozen people in January 2024.",
                  url="https://www.wfaa.com/article/money/business/fort-worth-hotel-reopens-nearly-three-years-after-massive-"
                      "explosion/287-3626684c-53ee-43c5-9016-92152029c7f7",
                  published=datetime(2026, 12, 12, 0, 29, 40, tzinfo=timezone.utc),
                  extra={"feed_title": "WFAA RSS Feed: local", "national": False,
                         "feed_tags": ["business", "money", "tarrant-county", "news", "local"], "scope": "local"})
    assert infer_category(story) != "breaking"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.copy.category) for d in report.drafts]
    for t in ("Family rebuilds a year after tornado destroyed their Haltom City home",
              "Musume restaurant reopens 3 years after hotel blast in downtown Fort Worth",
              "Two years after the explosion, Sandman Signature Hotel reopens"):
        assert aftermath_story(t), t
    for t in ("Fire breaks out at hotel that reopened after 2024 explosion", "Explosion at Fort Worth plant injures 3 workers",
              "Woman recovering after explosion at Fort Worth plant", "House fire displaces family two days after Christmas"):
        assert not aftermath_story(t), t
    fire = Story(id="f772", source="WFAA", source_kind="rss", title="Fire breaks out at hotel that reopened after 2024 explosion",
                 summary="", url="https://www.wfaa.com/x", published=now)
    assert infer_category(fire) == "breaking"


def test_render_774_a_sentence_on_the_request_keeps_the_sentence_that_made_it(settings):
    """Dec 11, render 774: the Fort Worth Report's "Federal air quality standards could loosen for North Texas despite no
    improvement" lost its lede, "State regulators requesting the Environmental Protection Agency to reconsider ...", for its
    length (222 characters), and the caption kept "The request comes after regional planners saw no year-to-year improvement
    ...": what the request was went with the sentence that made it. The sentence the next one points back at ("The request",
    "The vote", "The changes") may run 40 characters long; one longer still takes the sentence that points back at it along.
    A request the headline or a kept sentence names stays, and so do "The state" and "The city", which point at no act."""
    from ftworthtv.writer import _names_dropped_act, write_copy
    now = datetime(2026, 12, 12, 1, 43, tzinfo=timezone.utc)
    first = ("The EPA is set to review proposals on regional ozone rankings, stating federal requirements are harmful to state "
             "and local economies.")
    lede = ("State regulators requesting the Environmental Protection Agency to reconsider the region’s air quality "
            "classifications could potentially relieve the state and North Texas of federal regulatory requirements on ozone levels.")
    back = "The request comes after regional planners saw no year-to-year improvement in North Texas’ smog levels."
    st = Story(id="959b4355f2a9fb78", source="Fort Worth Report", source_kind="rss",
               url="https://fortworthreport.org/2026/12/11/federal-air-quality-standards-could-loosen-for-north-texas-despite-no-improvement/",
               published=datetime(2026, 12, 12, 1, 15, 56, tzinfo=timezone.utc),
               title="Federal air quality standards could loosen for North Texas despite no improvement",
               summary=f"{first} {lede} {back} Under the 2008 and 2015 standards, North Texas is classified as a region in severe "
                       "nonattainment and serious nonattainment, respectively. Per the EPA’s 2008 standards, major polluters or "
                       "sources of volatile organic compounds and nitrogen oxides could face $45 million in annual fines if the region "
                       "does not bring levels down to 75 parts per billion or under by next year, according to the North Central "
                       "Texas Council of Governments. Ozone…")
    st.category = "other"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert len(lede) == 222
    assert lede in copy.caption and back in copy.caption and copy.caption.index(lede) < copy.caption.index(back), copy.caption
    # a long sentence nothing points back at still goes
    plain = "Regional planners saw no year-to-year improvement in North Texas’ smog levels, the council of governments said."
    assert lede not in _sentences(" ".join([first, lede, plain]), title=st.title)
    # too long even so: the sentence that points back at it goes with it
    lead = "Fort Worth ISD will keep its five turnaround campuses open through the spring semester, the district said Thursday."
    long = ("Fort Worth Independent School District trustees requested that the Texas Education Agency extend the deadline for "
            "the district's campus turnaround plans at Forest Oak Middle School, Leadership Academy at Mitchell Boulevard and "
            "three other long-struggling campuses on the east and south sides.")
    after = "The request comes after the state rated all five campuses failing for a fifth straight year in August."
    last = "Trustees will vote on the final plans at their Jan. 13 meeting at the district's central office."
    got = _sentences(" ".join([lead, long, after, last]), title="Fort Worth ISD keeps five struggling campuses open through spring")
    assert after not in got and lead in got and last in got, got
    # the headline, or a sentence we keep, names the request: the reader knows what it was
    assert after in _sentences(" ".join([lead, long, after, last]), title="Fort Worth ISD requests more time for struggling campuses")
    named = "Fort Worth ISD filed a request with the state on Thursday to keep its five turnaround campuses open through spring."
    assert after in _sentences(" ".join([named, long, after, last]), title="Fort Worth ISD keeps five struggling campuses open")
    assert _names_dropped_act("The vote followed hours of public comment.", ["Council members voted 7-2 to approve the plan."], [])
    assert _names_dropped_act("The changes take effect Jan. 1.", ["The city changed its trash pickup days for 40,000 homes."], [])
    for part, dropped, kept in (("The state rated the campuses failing.", ["Trustees stated that they asked for more time."], []),
                                ("The city will pay for the repairs.", ["Citywide, crews have repaired 40 streets this year."], []),
                                ("The plant will open in 2028.", ["The company planned to build it in Alliance."], []),
                                ("The vote is set for Jan. 13.", ["Council members voted to delay it."], ["Council members will vote again."]),
                                ("The request comes after a dry summer.", [], [])):
        assert not _names_dropped_act(part, dropped, kept), part


def test_render_778_an_innovation_plan_is_the_district_of_innovation_plan():
    """Dec 11, render 778: the Fort Worth Report's "Arlington ISD renewed a district of innovation plan. What does that mean for
    schools?" was drafted for 9:56 pm, nine and a half hours after NBC 5's "Arlington ISD revised innovation plan passed after
    public feedback" went out: one board vote on one plan, and the posted headline's "innovation plan" never made the District of
    Innovation topic. A district's "innovation plan" is its District of Innovation plan."""
    from ftworthtv.filters import same_district_plan
    posted = "Arlington ISD revised innovation plan passed after public feedback"
    title = "Arlington ISD renewed a district of innovation plan. What does that mean for schools?"
    lead = ("Proposals on class size and planning periods led to scrutiny of the plan. Trustees and AISD officials said their "
            "purposes were misinterpreted.")
    assert same_district_plan(title, lead, posted)
    assert same_district_plan("Arlington ISD trustees approve District of Innovation plan without class size waiver", "", posted)
    assert same_district_plan("Arlington ISD board weighs changes to its innovation plan", "",
                              "Arlington ISD to review District of Innovation Plan ahead of board vote")
    # another district's plan, or the same district's other news, is not that story
    assert not same_district_plan("Fort Worth ISD renews its district of innovation plan", "", posted)
    assert not same_district_plan("Arlington ISD trustees approve bond election for May", "", posted)
    assert not same_district_plan("Arlington ISD seeks input on proposed bell schedule changes", "", posted)


def test_render_778_that_item_goes_with_the_sentence_that_named_it(settings):
    """Dec 11, render 778: the Fort Worth Report's "Arlington ISD renewed a district of innovation plan" lost its lede
    ("... but without an exemption to a state law requiring it to file a waiver to increase some class sizes ...") for its
    length and kept "That item, and another dealing with teacher planning periods, were dropped ...": which item went with the
    sentence before it. "That <thing>" right after a sentence that went goes too, unless the headline or a kept sentence names
    the thing; right after a sentence we keep it stays, and "That night", "This year", "Those who" point at no sentence."""
    from ftworthtv.writer import _points_into_dropped, write_copy
    now = datetime(2026, 12, 12, 3, 42, tzinfo=timezone.utc)
    dangling = ("That item, and another dealing with teacher planning periods, were dropped from AISD’s plan for exemptions after "
                "they sparked a community backlash ahead of the Dec. 10 meeting.")
    st = Story(id="bbdfe9a1bcf0a0be", source="Fort Worth Report", source_kind="rss",
               url="https://fortworthreport.org/2026/12/11/arlington-isd-renewed-a-district-of-innovation-plan-what-does-that-mean-for-schools/",
               published=datetime(2026, 12, 12, 3, 30, tzinfo=timezone.utc),
               title="Arlington ISD renewed a district of innovation plan. What does that mean for schools?",
               summary="Proposals on class size and planning periods led to scrutiny of the plan. Trustees and AISD officials said "
                       "their purposes were misinterpreted. Arlington school trustees have approved a new version of the districtwide "
                       "plan that gives AISD exemptions from some statewide rules — but without an exemption to a state law requiring "
                       "it to file a waiver to increase some class sizes above the Texas standard district officials proposed. "
                       f"{dangling} AISD earned the right to give itself flexibility from some state rules by meeting criteria on "
                       "things like academic performance through a district of innovation designation. School boards in those "
                       "“districts of innovation” approve the list of proposed exemptions. The AISD board updated its…")
    st.category = "community"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert "That item" not in copy.caption, copy.caption
    assert "Trustees and AISD officials said their purposes were misinterpreted." in copy.caption, copy.caption
    # right after a sentence we keep, "that vote" is the vote that sentence told of
    kept = ("Trustees approved the plan on Thursday night after a long debate. That vote came after weeks of public comment from "
            "parents and teachers.")
    assert "That vote came after weeks of public comment from parents and teachers." in _sentences(kept, title="Arlington ISD renews plan")
    assert _points_into_dropped(dangling, ["Trustees and AISD officials said their purposes were misinterpreted."], st.title)
    # the headline, or a sentence we keep, names the thing: the reader knows which it was
    assert not _points_into_dropped(dangling, ["The class size item drew the most objections."], st.title)
    assert not _points_into_dropped(dangling, [], "Arlington ISD drops class size item from its innovation plan")
    assert not _points_into_dropped("These exemptions take effect next fall for every campus.", [], "District weighs new exemptions")
    # a time, or "those who", points at no sentence; "That is" is the older demonstrative rule's
    for part in ("That night, police found a second victim in the parking lot.", "This year, the district added two campuses.",
                 "Those who attended the meeting were split on the plan.", "That same day, the council approved the budget.",
                 "That is the third such vote this year for the board."):
        assert not _points_into_dropped(part, [], "Arlington ISD renews plan"), part


def test_render_779_the_dek_in_fuller_words_takes_its_place(settings):
    """Dec 11, render 779: CBS News Texas's dek "The shooting was reported in the 500 block of Joy Drive." opened the caption
    of "Adult, teen hospitalized after White Settlement shooting, authorities say" ahead of the lede, and the article's own
    "The shooting was reported around 7:15 p.m. in the 500 block of Joy Drive." went as its repeat: the caption said "the
    shooting" before it said what happened, and lost the time. A sentence that says every word of the dek, in order, and more
    takes the dek's place after the lede; a cut page glued to the dek ("The Astros announced last A longtime fixture ...")
    does not."""
    import re
    from ftworthtv.writer import _says_dek_fuller, write_copy
    now = datetime(2026, 12, 12, 4, 12, tzinfo=timezone.utc)
    st = Story(id="e2ea0c9fd267fad1", source="CBS News Texas", source_kind="rss",
               url="https://www.cbsnews.com/texas/news/white-settlement-shooting-joy-drive-two-hospitalized-december-2026/",
               published=datetime(2026, 12, 12, 3, 29, 12, tzinfo=timezone.utc),
               title="Adult, teen hospitalized after White Settlement shooting, authorities say",
               summary="The shooting was reported in the 500 block of Joy Drive. An adult and a teenager were hospitalized in serious "
                       "but stable condition after a shooting Friday evening in White Settlement , officials said. The shooting was "
                       "reported around 7:15 p.m. in the 500 block of Joy Drive. The Fort Worth Fire Department said crews "
                       "transported both victims to local trauma centers. Authorities said both are expected to survive. CBS News "
                       "Texas will provide updates as more information becomes available.")
    st.category = "crime"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == ("An adult and a teenager were hospitalized in serious but stable condition after a shooting Friday "
                            "evening in White Settlement, officials said. The shooting was reported around 7:15 p.m. in the 500 "
                            "block of Joy Drive.\n\nThe Fort Worth Fire Department said crews transported both victims to local "
                            "trauma centers. Authorities said both are expected to survive."), copy.caption

    def first(s):
        return re.sub(r"\W+", " ", s).strip().lower()
    dek = "A longtime fixture on the Astros’ coaching staff will not be back next season under new manager Brad Ausmus."
    lede = "A source told MLB.com’s Brian McTaggart on Monday that Josh Miller will not return as Houston’s pitching coach next season."
    assert _says_dek_fuller([dek, lede], "A longtime fixture on the Astros’ coaching staff will not be back next season under new "
                                         "manager Brad Ausmus, a source said Monday.", first(dek))
    # a cut page glued to the dek, or a sentence cut short, is not the dek in fuller words
    assert not _says_dek_fuller([dek, lede], "The Astros announced last A longtime fixture on the Astros’ coaching staff will not be "
                                             "back next season under new manager Brad Ausmus.", first(dek))
    assert not _says_dek_fuller([dek, lede], "A longtime fixture… on the Astros’ coaching staff will not be back next season under "
                                             "new manager Brad Ausmus.", first(dek))
    # only the dek gives way, and never to a sentence that repeats the lede too
    assert not _says_dek_fuller([lede, dek], dek[:-1] + ", a source said.", first(lede))
    assert not _says_dek_fuller([dek, lede], dek[:-1] + ", " + lede[0].lower() + lede[1:], first(dek))


def test_render_782_the_lede_that_names_more_of_the_headline_takes_the_deks_place(settings):
    """Dec 12, render 782: FOX 4's dek "Police were called to Chisholm Trail High School in Fort Worth on Friday afternoon because
    of a report about a gun on campus." opened the caption of "Student arrested for bringing gun to Chisholm Trail High School",
    and the lede, "A student was arrested after police found a gun on the Chisholm Trail High School campus ...", went as its
    repeat: the caption never said anyone was arrested. Of two sentences that say the same thing, the one that names every word
    of the headline the dek names, and more of them, takes the dek's place; never one that drops the dek's day, and never the
    page's chrome glued to the dek."""
    import re
    from ftworthtv.writer import _names_more_of_headline, _sentences, write_copy
    now = datetime(2026, 12, 12, 12, 43, tzinfo=timezone.utc)
    st = Story(id="cd169bf8046eef20", source="FOX 4 Dallas-Fort Worth", source_kind="rss",
               url="https://www.fox4news.com/news/lockdown-chisholm-trail-hs-lifted-following-gun-scare",
               published=datetime(2026, 12, 11, 23, 3, 58, tzinfo=timezone.utc),
               title="Student arrested for bringing gun to Chisholm Trail High School",
               summary="Police were called to Chisholm Trail High School in Fort Worth on Friday afternoon because of a report about "
                       "a gun on campus. FORT WORTH, Texas - A student was arrested after police found a gun on the Chisholm Trail "
                       "High School campus in Fort Worth on Friday afternoon. Eagle Mountain-Saginaw ISD officials initially said no "
                       "weapon was found. The firearm was later located behind a cabinet in a room. According to the school "
                       "district, someone reported to a campus administrator that a student was at school with a gun. The school "
                       "was placed on lockdown because that student was not in class as expected.")
    st.category = "crime"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == ("A student was arrested after police found a gun on the Chisholm Trail High School campus in Fort Worth "
                            "on Friday afternoon. Eagle Mountain-Saginaw ISD officials initially said no weapon was found.\n\nThe "
                            "firearm was later located behind a cabinet in a room. According to the school district, someone "
                            "reported to a campus administrator that a student was at school with a gun."), copy.caption

    def first(s):
        return re.sub(r"\W+", " ", s).strip().lower()
    dek = "Police were called to Chisholm Trail High School in Fort Worth on Friday afternoon because of a report about a gun on campus."
    lede = "A student was arrested after police found a gun on the Chisholm Trail High School campus in Fort Worth on Friday afternoon."
    assert _names_more_of_headline([dek], lede, st.title, first(dek))
    # the same headline words, or fewer, keep the dek; so does a caption that already holds more than the dek
    assert not _names_more_of_headline([dek], "Officers searched Chisholm Trail High School in Fort Worth on Friday afternoon.",
                                       st.title, first(dek))
    assert not _names_more_of_headline([dek, "Eagle Mountain-Saginaw ISD officials initially said no weapon was found."], lede,
                                       st.title, first(dek))
    assert not _names_more_of_headline([lede], dek, st.title, first(lede))
    # a dek that names no word of the headline is the older rule's (render 557), and a cut lede never takes the dek's place
    assert not _names_more_of_headline(["The plan is valued at $80 million, according to the city."],
                                       "An $80 million flood project is being outlined for the McCart Avenue area.",
                                       "Flood project outlined for McCart Avenue", first("The plan is valued at $80 million, according "
                                                                                         "to the city."))
    assert not _names_more_of_headline([dek], "A student was arrested after police found a gun on the Chisholm Trail… campus.",
                                       st.title, first(dek))
    # Nov 22, render 121: the dek's "Nov. 23" is the story's when, and the lede that leaves it out keeps its place
    nbc = ("AT&T Stadium will glow red Nov. 23 as the Dallas Cowboys celebrate 30 years with The Salvation Army Red Kettle "
           "campaign. The Dallas Cowboys will bathe AT&T Stadium in Arlington in red light to celebrate the 30th anniversary of the "
           "team's partnership with The Salvation Army's Red Kettle campaign. The team announced plans for a first-of-its-kind "
           "lighting ceremony on Monday, Nov. 23, just three days before the Cowboys' annual Thanksgiving Day game.")
    title = "Dallas Cowboys to light AT&T Stadium red for Salvation Army Red Kettle milestone"
    assert _sentences(nbc, title=title)[0].startswith("AT&T Stadium will glow red Nov. 23")
    # Nov 27, render 316: the page's chrome glued to the dek is no lede
    verge = "Yooka-Laylee’s Definitive Edition won’t come to Xbox because of ‘technological challenges and costs.’"
    assert not _names_more_of_headline([verge], "Gaming News Tech Yooka-Laylee’s free upgrade is skipping Xbox Playtronic Games "
                                                "says " + verge, "Yooka-Laylee’s free upgrade is skipping Xbox", first(verge))
    # Dec 1, render 447: TEGNA's statewide dateline ("TEXAS, USA — ") goes like any other
    heb = ("The grocery giant warned of the online scam in a social media post on Tuesday. TEXAS, USA — Texas grocery store chain "
           "H-E-B warned customers of a current scam promising customers a shopping spree or large gift card that has spread online "
           "in a social media post on Tuesday, Dec. 1. The scam promises rewards for those who click a link or share it on various "
           "social media platforms such as Facebook, Instagram and TikTok.")
    out = _sentences(heb, title="H-E-B warns of online scam promising shopping spree")
    assert out[0].startswith("Texas grocery store chain H-E-B warned customers"), out
    assert not any("USA —" in s for s in out), out


def test_render_792_an_arrest_the_headline_puts_after_the_scene_ended_it(settings):
    """Dec 12, render 792: FOX 4's "Dallas SWAT standoff suspect fired 40 shots at officers before arrest" was dropped as "a
    police scene under way since 5:59 p.m. Friday ... the post would report it as going on": the headline reports the
    standoff over, ended by the arrest."""
    from datetime import datetime, timezone
    from ftworthtv.filters import active_scene, stale_scene
    from ftworthtv.models import Story
    title = "Dallas SWAT standoff suspect fired 40 shots at officers before arrest"
    assert not active_scene(title)
    for over in ("Man arrested after SWAT standoff in east Fort Worth", "SWAT standoff ends with suspect in custody in east Fort Worth",
                 "Arlington SWAT standoff leads to arrest of wanted man", "Hostage situation in Haltom City: arrest made, police say",
                 "Suspect shot at officers during SWAT standoff following his arrest, police say"):
        assert not active_scene(over), over
    for going in ("SWAT standoff in Fort Worth after man resists arrest", "SWAT team serving an arrest warrant in a standoff in Arlington",
                  "Standoff in Fort Worth after an arrest attempt goes wrong", "Police, SWAT units responding after 1 shot by barricaded suspect in Arlington home"):
        assert active_scene(going), going
    lead = "Dallas police said the standoff began at 5:59 p.m. Friday after the suspect fired at officers."
    s = Story(id="sw792", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=lead,
              published=datetime(2026, 12, 12, 13, 5, tzinfo=timezone.utc), url="https://www.fox4news.com/news/dallas-swat-standoff")
    assert stale_scene(s, datetime(2026, 12, 12, 17, 42, tzinfo=timezone.utc), settings.tz) == ""


def test_render_793_one_shooting_in_a_small_tarrant_city_told_by_two_outlets(settings):
    """Dec 12, render 793: WFAA's "Two people shot Friday in White Settlement, officials say" waited behind the crime cap with no
    repeat check joining it to CBS's "Adult, teen hospitalized after White Settlement shooting, authorities say", posted at
    10:26 pm Friday: nobody died, "Adult, teen" is no count and the headlines share no name. A quiet afternoon's cap fill would
    have let it go out as a second post of the Joy Drive shooting."""
    from datetime import datetime, timezone
    from ftworthtv.filters import same_small_city_incident
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    posted = "Adult, teen hospitalized after White Settlement shooting, authorities say"
    wfaa = "Two people shot Friday in White Settlement, officials say"
    assert same_small_city_incident(wfaa, "Police said that there is currently no suspect in custody.", posted)
    assert same_small_city_incident("2 hospitalized in serious but stable condition after White Settlement shooting, authorities say",
                                    "", posted)
    assert same_small_city_incident("Man stabbed outside Benbrook gas station", "", "Benbrook police investigate stabbing at gas station")
    # an arrest, a name, another shooting or a death the first did not report is news; so is another city, or a big one
    for later in ("Suspect arrested in White Settlement shooting that hurt 2", "Police identify man shot in White Settlement",
                  "Another shooting in White Settlement leaves man hurt", "Teen dies days after White Settlement shooting",
                  "Two people shot Friday in Benbrook, officials say"):
        assert not same_small_city_incident(later, "", posted), later
    assert not same_small_city_incident("Two people shot Friday in Fort Worth, officials say", "",
                                        "Adult, teen hospitalized after Fort Worth shooting, authorities say")
    assert not same_small_city_incident("Two people shot in North Richland Hills", "", "Man shot in Richland Hills, police say")
    assert not same_small_city_incident("1 killed in White Settlement shooting", "", posted)         # a death and none: two incidents
    assert not same_small_city_incident("Crash in White Settlement sends 2 to hospital", "", posted)
    # end to end: the WFAA story the afternoon after CBS's went out is the same news
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["e2ea0c9fd267fad1"] = {"at": "2026-12-11T22:26:00-06:00", "category": "crime", "scope": "local", "kind": "rss",
                                                "source": "CBS News Texas", "title": posted,
                                                "url": "https://www.cbsnews.com/texas/news/white-settlement-shooting-joy-drive-two-hospitalized-december-2026/"}
    state.save()
    story = Story(id="82b2db337068b918", source="WFAA", source_kind="rss", title=wfaa,
                  summary="Police said that there is currently no suspect in custody.",
                  url="https://www.wfaa.com/article/news/local/tarrant-county/two-people-shot-friday-white-settlement/287-0a4399a8",
                  published=datetime(2026, 12, 12, 4, 24, 25, tzinfo=timezone.utc))
    report = run(settings, now=datetime(2026, 12, 12, 19, 43, tzinfo=timezone.utc), stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "82b2db337068b918" and r.startswith("same news already posted: Adult, teen hospitalized after White Settlement")
               for s, r in report.skipped), report.skipped


def test_render_795_a_dek_the_next_two_sentences_say_in_other_word_forms_goes(settings):
    """Dec 12, render 795: ESPN's dek "Kyrie Irving is considered day-to-day with a fracture in his left thumb, Mavericks coach
    Dusty May announced." opened the caption of "Mavericks' Irving has thumb fracture, but considered day-to-day", ahead of the
    lede "... Kyrie Irving has a fractured left thumb but will be day-to-day with a plan to play with a splint." and "Mavericks
    coach Dusty May announced the news Saturday, ...": the caption said the fracture and the announcement twice. The dek's
    first clause, by stem, is in the two sentences after it, so the dek goes; one with a fact of its own ("after an MRI on
    Friday night") that no sentence says again keeps its place."""
    from ftworthtv.writer import _restates_clause_by_stem, _sentences, write_copy
    now = datetime(2026, 12, 12, 19, 13, tzinfo=timezone.utc)
    summary = ("Kyrie Irving is considered day-to-day with a fracture in his left thumb, Mavericks coach Dusty May announced. "
               "Dallas Mavericks point guard Kyrie Irving has a fractured left thumb but will be day-to-day with a plan to play "
               "with a splint. Mavericks coach Dusty May announced the news Saturday, noting that the injury occurred in "
               "Thursday's game against the Portland Trail Blazers and that Irving won't need surgery. Irving has played in 19 "
               "of Dallas' 23 games this season. He is averaging 20.2 points, 5.0 assists and 3.7 rebounds. The Mavericks' next "
               "game is Monday night at home against the Milwaukee Bucks , though it's unclear if Irving will play.")
    st = Story(id="fc7cca6df714f132", source="ESPN Top Headlines", source_kind="rss",
               url="https://www.espn.com/nba/story/_/id/50761975/mavs-kyrie-irving-thumb-fracture-need-surgery",
               published=datetime(2026, 12, 12, 18, 40, tzinfo=timezone.utc),
               title="Mavericks' Irving has thumb fracture, but considered day-to-day", summary=summary)
    st.category = "sports"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption.startswith("Dallas Mavericks point guard Kyrie Irving has a fractured left thumb but will be day-to-day "
                                   "with a plan to play with a splint. Mavericks coach Dusty May announced the news Saturday,"), copy.caption
    assert copy.caption.count("Dusty May announced") == 1 and "considered day-to-day" not in copy.caption, copy.caption
    # a dek with a fact of its own that nothing after it says again keeps its place
    own = summary.replace(", Mavericks coach Dusty May announced.", " after an MRI on Friday night.")
    assert _sentences(own, title=st.title)[0] == ("Kyrie Irving is considered day-to-day with a fracture in his left thumb after "
                                                  "an MRI on Friday night."), _sentences(own, title=st.title)
    # by stem: "fracture" is "fractured"; a clause with two of its words missing, or too short to judge, is not said again
    dek = "Kyrie Irving is considered day-to-day with a fracture in his left thumb, Mavericks coach Dusty May announced."
    assert _restates_clause_by_stem(dek, "Kyrie Irving has a fractured left thumb but will be day-to-day.")
    assert not _restates_clause_by_stem(dek, "Kyrie Irving has a sprained left wrist but will be day-to-day.")
    assert not _restates_clause_by_stem("Irving is out, May said.", "Irving is out for the season, May said.")


def test_render_795_the_feds_rate_decision_told_through_a_dallas_realtor_is_not_a_fort_worth_video():
    """Dec 12, render 795: WFAA's YouTube "Federal Reserve raises interest rate’s impact on North Texas housing market" ("The
    Federal Reserve's rate hike affects homebuyers, but Dallas realtor Kevin McDonald advises ...") was drafted as a link post on
    "North Texas": a video goes out only when it is clearly Fort Worth news, and the Fed's decision is the nation's. A title whose
    subject, ahead of the region's name, is the national economy is that national story, unless our side is named."""
    from ftworthtv.sources.youtube import national_economy_angle, wanted_title
    title = "Federal Reserve raises interest rate’s impact on North Texas housing market"
    desc = "The Federal Reserve's rate hike affects homebuyers, but Dallas realtor Kevin McDonald advises focusing on deals over timing."
    station = {"title_must_name_place": True}
    assert national_economy_angle(title, desc) and not wanted_title(station, title, {}, desc)
    assert national_economy_angle("What the Fed's rate cut means for North Texas homebuyers")
    assert national_economy_angle("Mortgage rates drop: what it means for DFW buyers")
    # our side named in the title or the description, the economy as a regional story's backdrop, "the feds", and the region's
    # own news still get in
    assert not national_economy_angle("Federal Reserve rate cut: what it means for Fort Worth homebuyers")
    assert not national_economy_angle("Fed's rate cut and North Texas housing", "A Fort Worth realtor says buyers are back.")
    assert not national_economy_angle("North Texas food banks see more need amid inflation")
    assert not national_economy_angle("Feds charge North Texas man in fraud scheme")
    assert not national_economy_angle("Severe storms cause damage in North Texas")
    assert wanted_title(station, "North Texas food banks see more need amid inflation", {}, "Volunteers in Fort Worth packed boxes.")


def test_render_796_one_players_one_injury_told_twice_is_the_same_news(settings):
    """Dec 12, render 796: WFAA's (AP) "Mavs star Kyrie Irving plans to play through fractured thumb on his non-shooting hand,
    coach says" was drafted half an hour after ESPN's "Mavericks' Irving has thumb fracture, but considered day-to-day" went out
    at 1:26 pm: one player's one injury, from one coach's update, told twice. The same injury to the same part of the body (a
    thumb is part of the hand), the same team and the player's name make it the same news, unless the later headline brings a
    development the first did not: surgery, ruled out, a timeline, a return, an exit, an MRI, a diagnosis, another injury."""
    from datetime import datetime, timezone
    from ftworthtv.filters import same_injury
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    posted = "Mavericks' Irving has thumb fracture, but considered day-to-day"
    wfaa = "Mavs star Kyrie Irving plans to play through fractured thumb on his non-shooting hand, coach says"
    assert same_injury(wfaa, "", posted) and same_injury(posted, "", wfaa)
    assert same_injury("Curry back at Warriors practice; nears return from oblique injury", "",
                       "Curry back at Warriors practice, nears return from oblique injury")
    assert same_injury("Seahawks put QB Lock on IR due to lingering elbow injury", "",
                       "Drew Lock placed on IR with elbow injury after pushing Sam Darnold for Seahawks QB1 job")
    assert same_injury("Michael Penix Jr. to miss Week 14 with shoulder injury as Falcons' quarterback woes intensify", "",
                       "Falcons rule out Penix for Week 14 due to shoulder injury")        # "Week 14" is a game, not a timeline
    # a development the first headline did not report is news
    for later in ("Mavericks' Irving to have surgery on fractured thumb", "Mavericks rule Irving out vs. Lakers with fractured thumb",
                  "Kyrie Irving ruled out for Mavericks' game with thumb fracture", "Mavericks' Irving out 4-6 weeks with thumb fracture",
                  "Mavericks' Irving returns from thumb fracture", "Mavericks' Irving leaves game with thumb injury",
                  "Mavericks' Irving to undergo MRI on fractured thumb", "Mavericks' Irving placed on injured list with thumb fracture"):
        assert not same_injury(later, "", posted), later
    assert not same_injury("Mavericks' Irving has thumb fracture", "", "Mavericks' Irving leaves game with thumb injury")   # a diagnosis
    assert not same_injury("Mavericks' Irving returns vs. Lakers despite thumb fracture", "",
                           "Mavericks' Irving leaves game with thumb fracture, did not return")
    assert not same_injury("Falcons rule out Penix for Week 14 due to shoulder injury", "",
                           "Penix in line for MRI after exiting Falcons' loss with shoulder injury")
    assert not same_injury("Chargers to start Uiagalelei at QB with Herbert in concussion protocol", "",
                           "Chargers QB Herbert lands in concussion protocol")
    # another player, another team, another injury, or no injury at all is not the same news
    assert not same_injury("Mavericks' Davis has thumb fracture, considered day-to-day", "", posted)
    assert not same_injury("Celtics' Irving has thumb fracture, considered day-to-day", "", posted)
    assert not same_injury("Mavericks' Irving has knee sprain, considered day-to-day", "", posted)
    assert not same_injury("Lions All-Pro OT Sewell suffers MCL sprain, but RB Gibbs (ankle) might be OK", "",
                           "Lions RB Jahmyr Gibbs leaves game with ankle injury")
    assert not same_injury("Kyrie Irving dazzles in Mavericks win", "", posted)
    # end to end: the WFAA story half an hour after ESPN's went out is the same news
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["fc7cca6df714f132"] = {"at": "2026-12-12T13:26:00-06:00", "category": "sports", "scope": "dfw", "kind": "rss",
                                                "source": "ESPN Top Headlines", "title": posted,
                                                "url": "https://www.espn.com/nba/story/_/id/50761975/mavs-kyrie-irving-thumb-fracture-need-surgery"}
    state.save()
    story = Story(id="c0b74c244fd05144", source="WFAA Sports", source_kind="rss", title=wfaa,
                  summary="Dallas Mavericks coach Dusty May says Kyrie Irving has a fractured thumb on his non-shooting hand, but the "
                          "star guard plans to play through the injury. May says...",
                  url="https://www.wfaa.com/article/syndication/associatedpress/mavs-star-kyrie-irving-plans-to-play-through-fractured-"
                      "thumb-on-his-non-shooting-hand-coach-says/616-f97558e7-b0ea-4d5b-8732-79dc131206f6",
                  published=datetime(2026, 12, 12, 19, 16, 59, tzinfo=timezone.utc))
    report = run(settings, now=datetime(2026, 12, 12, 19, 43, tzinfo=timezone.utc), stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "c0b74c244fd05144" and r.startswith("same news already posted: Mavericks' Irving has thumb fracture")
               for s, r in report.skipped), report.skipped


def test_render_797_a_schools_picture_is_never_the_shop_on_its_grounds(settings, monkeypatch):
    """Dec 12, render 797: NBC 5's "SMU extends Nike partnership, bringing the business of sports into the classroom" searched
    "SMU" and drew Commons' "Southern Methodist University July 2016 024 (La Madeleine and SMU Bookstore)": a café's sign, the
    campus bookstore and a parking lot. The file names the school, so the render 735 check let it through. A school's, a
    team's or a public body's picture is never a shop, a restaurant or a parking garage on its grounds unless the story is
    about one; the library's UTA "(Bookstore)" file waits for such a story too."""
    import random
    from ftworthtv.images import providers
    from ftworthtv.images.library import pick
    from ftworthtv.images.subject import plan_subject, provider_queries
    t = "SMU extends Nike partnership, bringing the business of sports into the classroom"
    lead = ("The partnership runs through 2031 and introduces Nike 101, an undergraduate course giving students an inside look at "
            "the global sportswear company.")
    text = f"{t} {lead}"
    shop = "file:southern methodist university july 2016 024 (la madeleine and smu bookstore).jpg"
    assert providers.shop_for_institution(shop, "SMU", text) and providers.shop_for_institution(shop, "fresh:SMU", text)
    assert providers.shop_for_institution("Dallas Cowboys Pro Shop at The Star in Frisco", "Dallas Cowboys",
                                          "Cowboys sign veteran kicker after Aubrey injury")
    assert providers.shop_for_institution("Fort Worth Zoo gift shop entrance", "Fort Worth Zoo",
                                          "Fort Worth Zoo welcomes a baby elephant")
    assert providers.shop_for_institution("Texas Christian University campus store", "Texas Christian University",
                                          "TCU names a new provost")
    # the school's own buildings, a story about the shop, or a company whose picture is its store
    assert not providers.shop_for_institution("SMU Dallas Hall in the fall", "SMU", text)
    assert not providers.shop_for_institution(shop, "SMU", "SMU's bookstore moves into the new Hughes-Trigg student center")
    assert not providers.shop_for_institution(shop, "SMU", "SMU adds parking garage on Mockingbird Lane")
    assert not providers.shop_for_institution("Walmart store in Fort Worth, Texas", "Walmart", "Walmart raises pay for store managers")
    assert not providers.shop_for_institution("Walmart Supercenter in Arlington", "Walmart", "Walmart to close two pharmacies")

    def cand(i, title):
        url = "https://commons.wikimedia.org/wiki/File:" + title.replace(" ", "_") + ".jpg"
        return providers.PhotoCandidate(id=f"commons-{i}", url=f"https://upload.wikimedia.org/x/{i}.jpg",
                                        credit="Photo: Michael Barera via Wikimedia Commons (CC BY-SA 4.0)", license="wikimedia-cc",
                                        provider="wikimedia", source_url=url, title=f"File:{title}.jpg", alt=title,
                                        width=1280, height=853)
    bookstore = cand(1, "Southern Methodist University July 2016 024 (La Madeleine and SMU Bookstore)")
    dallas_hall = cand(2, "SMU Dallas Hall, Southern Methodist University, in the fall")
    pairs = [q for q, lab in provider_queries(plan_subject(t, lead, "community"), t, "community") if lab == "entity:smu"]
    assert pairs
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[bookstore]]))
    assert providers.find_photo(pairs, settings, fallback=False, story_text=text, headline=t) is None
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[bookstore, dallas_hall]]))
    found = providers.find_photo(pairs, settings, fallback=False, story_text=text, headline=t)
    assert found is not None and found.id == "commons-2"
    # the library's UTA topic: its bookstore file only for a story about shops, food or parking
    uta = "UT Arlington may regain much-debated polling site after Democrats take over county government"
    picks = {pick(settings.root, ["uta"], used=set(), text=uta, rng=random.Random(seed)).id for seed in range(40)}
    assert picks and not any("bookstore" in p for p in picks), picks
    shop_picks = {pick(settings.root, ["uta"], used=set(), text="UT Arlington bookstore moves to the University Center",
                       rng=random.Random(seed)).id for seed in range(40)}
    assert any("bookstore" in p for p in shop_picks), shop_picks


def test_render_799_rules(settings, tmp_path, monkeypatch):
    """Dec 12, render 799: NBC 5's "Amber Alert issued for missing teen from Pilot Point" was drafted with Commons' "St. Thomas
    Aquinas Catholic Church, Pilot Point, Texas"; the Fort Worth Report's "North Texas leads state in awarded funds, sites for
    electric vehicle charging" with the library's "Downtown Fort Worth in 2015"; and WFAA's YouTube "Cooler temperatures and rain
    expected for DFW this weekend" (made at 12:59, held at 14:42) was drafted at 15:12, six hours and six minutes after the 09:06
    NWS forecast went out."""
    import ftworthtv.images as images
    from ftworthtv import pipeline
    from ftworthtv.images import EV_CHARGER_FILE_WORDS
    from ftworthtv.images.library import topics_for
    from ftworthtv.images.subject import happened, missing_person
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import EV_CHARGING_QUERY, write_copy
    # a missing person, or the alert sent for one, is a happening: the person's own picture from the police, or a text card
    for t in ("Amber Alert issued for missing teen from Pilot Point",
              "AMBER Alert issued for missing 14-year-old Plano girl with autoimmune condition",
              "Silver Alert issued for 81-year-old man last seen in Pflugerville",
              "BCSO looking for 66-year-old woman last seen in Converse",
              "Dallas Police say missing teen found safe",
              "Search ongoing for reported missing teen in Denton County",
              "Blue Alert issued in Granbury for man wanted for reportedly injuring North Texas deputy",
              "Dallas police seek public's help to find missing 13-year-old boy Jace Crenshaw"):
        assert missing_person(t) and happened(t), t
    for t in ("Cowboys missing two starters vs. Lions", "Stars' Robertson missing third straight game",
              "Rangers last seen in the playoffs in 2023", "Fort Worth ISD students missing school on Fridays",
              "TCU missing its top two receivers for bowl game", "Pilot Point celebrates its new town square"):
        assert not missing_person(t), t
    assert not happened("Amber Alert issued for missing teen from Pilot Point", "police")   # an official source brings its own
    now = datetime(2026, 12, 12, 21, 12, tzinfo=timezone.utc)                     # Saturday, 3:12 pm Central
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append((a, k)) or None)
    settings.offline = False
    amber = Story(id="18b81cfc760f13cc", source="NBC 5 DFW", source_kind="rss",
                  title="Amber Alert issued for missing teen from Pilot Point",
                  summary=("The Texas Department of Public Safety has issued an Amber Alert for a North Texas teen last seen on "
                           "Wednesday. Police said 16-year-old Chloe Aviles was last seen wearing a light gray zip-up sweatshirt "
                           "and gray pants."),
                  url="https://www.nbcdfw.com/news/local/amber-alert-issued-for-a-teen-from-pilot-point/4117909/",
                  published=datetime(2026, 12, 12, 20, 51, 29, tzinfo=timezone.utc), extra={"scope": "texas"})
    amber.category = "breaking"
    copy, writer = write_copy(amber, settings, now)
    asset = images.plan_image(PostDraft(story=amber, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls == [] and asset.provider in ("card", "placeholder"), (calls, asset)
    # an electric-vehicle charging story is a thing: never a city view, and its search asks for a charger by name
    title = "North Texas leads state in awarded funds, sites for electric vehicle charging"
    summary = ("Regional officials said $63 million and 97 sites were awarded to North Texas locations through federal funding. "
               "As part of the state's electric vehicle infrastructure plan, North Texas was awarded the most electric vehicle "
               "fast-charging sites. The Fort Worth Report Documenters program empowers people like you to help fill the gaps "
               "in reporting on Tarrant County.")
    chain = topics_for(f"{title} {summary}".lower(), "other", "local", title=title)
    assert not {"skyline", "skyline-night", "downtown", "sundance-square"} & set(chain), chain
    ev = Story(id="e03c7b27d7d94ac6", source="Fort Worth Report", source_kind="rss", title=title, summary=summary,
               url="https://fortworthreport.org/2026/12/12/north-texas-leads-state-in-awarded-funds-sites-for-electric-vehicle-charging-sites/",
               published=datetime(2026, 12, 12, 20, 50, tzinfo=timezone.utc), extra={"scope": "local"})
    ev.category = "other"
    copy, writer = write_copy(ev, settings, now)
    assert copy.image_query == EV_CHARGING_QUERY, copy.image_query
    calls.clear()
    asset = images.plan_image(PostDraft(story=ev, copy=copy, writer=writer), settings, State(tmp_path / "s2.json"), tmp_path / "w2")
    assert calls and all(k.get("fallback") is False for _, k in calls), calls          # no skyline after the charger search
    query = calls[0][0][0][0]
    assert isinstance(query, tuple) and EV_CHARGER_FILE_WORDS in query[2], query
    assert asset.provider in ("card", "placeholder"), asset                              # no charger found here: no picture
    # a station's everyday forecast made within six hours of the NWS forecast is that forecast, however late a render reads it
    state = State(settings.state_path)
    state.data = {"posted": {"forecast-2026-12-12": {"at": "2026-12-12T09:06:00-06:00", "category": "weather", "kind": "nws_forecast",
                                                     "title": "Fort Worth forecast for Saturday, December 12", "scope": "local",
                                                     "source": "National Weather Service Fort Worth"}}}
    wfaa = Story(id="92f8b68b7faababe", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=3e6H0U_d-sg",
                 title="Cooler temperatures and rain expected for DFW this weekend", category="weather",
                 summary=("DFW will experience a warm day with mid-70s highs before a front arrives by afternoon. Temperatures drop "
                          "into the 50s tonight, with cooler weather and possible light rain."),
                 published=datetime(2026, 12, 12, 18, 59, 16, tzinfo=timezone.utc), extra={"scope": "dfw"})
    assert pipeline._nws_forecast_near(state, wfaa, datetime(2026, 12, 12, 20, 42, tzinfo=timezone.utc)) == "09:06"   # 14:42
    assert pipeline._nws_forecast_near(state, wfaa, now) == "09:06"                                                 # 15:12
    later = Story(id="late", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=y", category="weather",
                  title="Rain moves in tonight for DFW", summary="Showers arrive after dark with temperatures in the 50s.",
                  published=datetime(2026, 12, 12, 22, 30, tzinfo=timezone.utc), extra={"scope": "dfw"})
    assert pipeline._nws_forecast_near(state, later, datetime(2026, 12, 12, 23, 12, tzinfo=timezone.utc)) == ""   # 4:30 pm: new


def test_render_803_a_setup_never_ends_the_caption_without_its_answer(settings):
    """Dec 12, render 803: NBC 5's "Dallas Marathon runners enjoy warm weather Saturday before cold front" closed its caption
    on "For some, though, the best part of race day wasn't the weather or crossing the finish line.": the four-sentence cap
    left out the answer the article gives next ("It was the people cheering them on."), and the post ended on a tease. A
    setup and its answer go together as one item; a setup whose answer cannot come along goes; a plain negation stays."""
    from ftworthtv.writer import _PAYOFF_RE, _SETUP_RE, write_copy
    now = datetime(2026, 12, 12, 23, 12, tzinfo=timezone.utc)
    summary = ("Saturday runners got sunshine during the BMW Dallas Marathon Festival, but a cold front could make Sunday’s "
               "marathon start much colder. Thousands of runners are preparing to hit the streets of Dallas on Sunday for Texas' "
               "oldest running marathon. But when it comes to the weather, Saturday's runners may have already won the race. With "
               "a cold front expected to bring a sharp drop in temperatures Sunday, participants in Saturday's BMW Dallas Marathon "
               "Festival events enjoyed a sunny start to the weekend. For some, though, the best part of race day wasn't the "
               "weather or crossing the finish line. It was the people cheering them on. \"I'm so surprised with this weather "
               "today,\" said runner Ester Martins. \"It's a blessing to have the sun coming to us.\" Martins and her friend "
               "Luciana De Almeida, both originally from Brazil, had already completed their own 5K and 10K races Saturday. But "
               "instead of…")
    st = Story(id="68976dfaa971e3db", source="NBC 5 DFW", source_kind="rss",
               url="https://www.nbcdfw.com/news/local/dallas-marathon-runners-warm-weather-before-cold-front/4117918/",
               published=datetime(2026, 12, 12, 22, 24, 23, tzinfo=timezone.utc),
               title="Dallas Marathon runners enjoy warm weather Saturday before cold front", summary=summary, extra={"scope": "dfw"})
    st.category = "weather"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption.endswith("For some, though, the best part of race day wasn't the weather or crossing the finish line. "
                                 "It was the people cheering them on."), copy.caption
    assert copy.caption.split("\n\n")[1].startswith("With a cold front expected"), copy.caption    # the answer stays with its setup
    # the setup is the last sentence the cap keeps: its answer comes along as part of it
    text = ("Hundreds of families lined Main Street in downtown Fort Worth for the holiday parade on Saturday morning. The biggest "
            "surprise of the morning wasn't the floats or the marching bands. It was the snow that started falling halfway through "
            "the route. Organizers said the parade will return next December with more floats.")
    out = _sentences(text, max_n=2)
    assert out[-1] == ("The biggest surprise of the morning wasn't the floats or the marching bands. It was the snow that started "
                       "falling halfway through the route."), out
    # an answer too long to come along takes its setup with it: the caption never ends on the tease
    long_answer = text.replace("halfway through the route.", "halfway through the route, " + "and " * 60 + "more.")
    assert not any("biggest surprise" in s for s in _sentences(long_answer, max_n=2)), _sentences(long_answer, max_n=2)
    # a negation that sets nothing up stays as it was, and "It is unclear ..." answers nothing
    plain = ("Police said a driver crashed into a utility pole on East Lancaster Avenue in Fort Worth early Saturday. The driver "
             "was not injured in the crash, police said. It is unclear what caused the crash on the wet road.")
    assert _sentences(plain, max_n=2) == ["Police said a driver crashed into a utility pole on East Lancaster Avenue in Fort Worth "
                                          "early Saturday.", "The driver was not injured in the crash, police said."]
    assert _SETUP_RE.search("For some, though, the best part of race day wasn't the weather or crossing the finish line.")
    assert _SETUP_RE.search("What made the night special wasn't the music.")
    assert not _SETUP_RE.search("The driver was not injured in the crash, police said.")
    assert _PAYOFF_RE.match("It was the people cheering them on.") and _PAYOFF_RE.match("It’s the fans who stayed.")
    assert not _PAYOFF_RE.match("It is unclear what caused the crash.") and not _PAYOFF_RE.match("It was not immediately known.")


def test_render_804_a_missing_persons_caption_keeps_the_alerts_tip_line(settings):
    """Dec 12, render 804: NBC 5's "Amber Alert issued for missing teen from Pilot Point" ended its caption on where Chloe
    Aviles was last seen: the four-sentence cap left out the alert's own ask ("People are urged to call 911 if they see the
    teen or know of her whereabouts."), and her height went out as "5’0′". A missing person's tip line comes along past the
    cap, never once the person is found and never for another story's "anyone with information"; a height goes in primes."""
    from ftworthtv.writer import feet_inches, tip_line, write_copy
    now = datetime(2026, 12, 12, 23, 42, tzinfo=timezone.utc)
    summary = ("The Texas Department of Public Safety has issued an Amber Alert for a North Texas teen last seen on Wednesday. "
               "Police said 16-year-old Chloe Aviles was last seen wearing a light gray zip-up sweatshirt and gray pants. "
               "Authorities said the teen, who has dark brown eyes and hair, is 5’0′ and 90 lbs and has a shaved slit in her left "
               "eyebrow. According to the alert, Aviles was last seen in the 300 block of West Main St. in Pilot Point on Dec. 9 "
               "around 8:40 p.m. People are urged to call 911 if they see the teen or know of her whereabouts.")

    def story(title: str, text: str, category: str = "breaking") -> Story:
        st = Story(id="18b81cfc760f13cc", source="NBC 5 DFW", source_kind="rss",
                   url="https://www.nbcdfw.com/news/local/amber-alert-issued-for-a-teen-from-pilot-point/4117909/",
                   published=datetime(2026, 12, 12, 20, 51, 29, tzinfo=timezone.utc), title=title, summary=text,
                   extra={"scope": "texas"})
        st.category = category
        return st

    copy, _ = write_copy(story("Amber Alert issued for missing teen from Pilot Point", summary), settings, now, force_template=True)
    assert copy.caption.endswith("in Pilot Point on Dec. 9 around 8:40 p.m. People are urged to call 911 if they see the teen or "
                                 "know of her whereabouts."), copy.caption
    assert "is 5′0″ and 90 lbs" in copy.caption and "’0′" not in copy.caption, copy.caption
    assert copy.caption.count("\n\n") == 1, copy.caption        # still two paragraphs: the tip line closes the second
    # found safe: a leftover "call 911 if you see her" would be wrong, so the cap stands
    found = summary.replace("People are urged", "Police said Saturday night that she had been found safe. People were urged")
    copy, _ = write_copy(story("Missing Pilot Point teen found safe after Amber Alert", found), settings, now, force_template=True)
    assert "call 911" not in copy.caption, copy.caption
    # a shooting's "anyone with information" past the cap stays out: the rule is for a missing person
    shooting = ("Fort Worth police are investigating a shooting that left one man injured on the city's east side Saturday. "
                "Officers were called to the 5000 block of East Lancaster Avenue around 2 p.m. The man was taken to a hospital "
                "with injuries that were not life-threatening, police said. Police said the man was shot during an argument "
                "outside a convenience store. Anyone with information is asked to call Fort Worth police at 817-392-4222.")
    assert tip_line(_sentences(shooting, max_n=8)[-1])
    copy, _ = write_copy(story("Man injured in east Fort Worth shooting", shooting, "crime"), settings, now, force_template=True)
    assert "817-392-4222" not in copy.caption, copy.caption
    # a height in any mix of quotes and primes goes in primes; the '90s, a 6' fence and Rock 'n' roll stay
    assert feet_inches("He is 6'2\" and 180 pounds.") == "He is 6′2″ and 180 pounds."
    assert feet_inches("standing 5’ 10” tall") == "standing 5′10″ tall"
    assert feet_inches("5’11’’ tall") == "5′11″ tall"
    for same in ("the ’90s", "Rock ’n’ roll", "the class of ’26", "a 6' fence", "‘Top 5’ list", "the 2025’26 season", "1.5’ deep"):
        assert feet_inches(same) == same, same


def test_render_808_a_quote_mark_left_alone_between_sentences_goes(settings):
    """Dec 12, render 808: CBS Sports's Heisman story had a quote mark left alone between two sentences ("... for the honor. '
    The Heisman win was one-sided ..."). The splitter never split there, the two sentences went out as one too long to keep,
    and the caption's "Lopez and Mensah finished third and fourth, respectively." named two men it never introduced. A quote
    mark standing alone between sentences goes; one that closes a quote left open joins the sentence it closes."""
    from ftworthtv.writer import stray_quotes, write_copy
    now = datetime(2026, 12, 13, 1, 42, 19, tzinfo=timezone.utc)
    summary = ("Smith becomes the fourth full-time wide receiver to ever win the Heisman. Ohio State wide receiver Jeremiah Smith "
               "won the 2026 Heisman Trophy as the most outstanding player in college football. He beat out Utah quarterback "
               "Devon Dampier, Wake Forest quarterback Gio Lopez and Miami quarterback Darian Mensah for the honor. ' The Heisman "
               "win was one-sided as Smith collected 618 first-place votes, compared to the runner-up, Dampier, who had 253. "
               "Lopez and Mensah finished third and fourth, respectively. Smith was identified as a generational wide receiver "
               "prospect early, receiving national attention after his sophomore season at Chaminade-Madonna in South Florida. "
               "He was the No. 1 player in the country by his senior season and the No. 1 receiver recruit of the modern era, "
               "per 247Sports. After arriving at Ohio State, Smith defined himself as the LeBron James of football, defying every…")
    st = Story(id="affde6ed3e580996", source="CBS Sports", source_kind="rss",
               url="https://www.cbssports.com/college-football/news/jeremiah-smith-heisman-trophy-2026-winner/",
               published=datetime(2026, 12, 13, 1, 16, 7, tzinfo=timezone.utc),
               title="Jeremiah Smith wins 2026 Heisman Trophy: Ohio State star claims award after historic season for Buckeyes",
               summary=summary, extra={"scope": "national", "national": True, "national_term": "heisman trophy"})
    st.category = "sports"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == (
        "Ohio State wide receiver Jeremiah Smith won the 2026 Heisman Trophy as the most outstanding player in college football. "
        "Smith becomes the fourth full-time wide receiver to ever win the Heisman.\n\nHe beat out Utah quarterback Devon Dampier, "
        "Wake Forest quarterback Gio Lopez and Miami quarterback Darian Mensah for the honor. The Heisman win was one-sided as "
        "Smith collected 618 first-place votes, compared to the runner-up, Dampier, who had 253."), copy.caption
    assert stray_quotes("for the honor. ' The Heisman win") == "for the honor. The Heisman win"
    assert stray_quotes("for the honor. ” Smith won.") == "for the honor. Smith won."
    assert stray_quotes('He went 9-3. " "We are proud," he said.') == 'He went 9-3. "We are proud," he said.'
    # a mark that closes an open quote joins its sentence instead of leaving the quote open
    assert stray_quotes("He said, “We won the honor. ” The team left.") == "He said, “We won the honor.” The team left."
    assert stray_quotes('He said, "We won. " Then he left.') == 'He said, "We won." Then he left.'
    assert stray_quotes("He called it ‘a big win. ’ The team left.") == "He called it ‘a big win.’ The team left."
    for same in ("He said, “We won.” The team left.", "The ’90s were good. 'Tis the season.", "Rock ’n’ roll. The end.",
                 "He is 6′2″ tall. The team left.", "Texas’ best. ‘Top 5’ list."):
        assert stray_quotes(same) == same, same


def test_render_815_background_ahead_of_the_news_goes_after_it(settings):
    """Dec 13, render 815: CBS News Texas's dek ("Don Huffines was appointed by Governor Greg Abbott over the summer and was
    sworn in on August 1. He lost to Sarah Eckhardt during the November election.") opened the caption of "Eckhardt, Huffines
    butt heads over rule changes ...", ahead of the lede that says what the headline says: the post opened on months-old
    background. Background that shares only the headline's names goes after the news; a dek that says part of the headline,
    and a quote told over two sentences, keep their places."""
    from ftworthtv.writer import write_copy
    now = datetime(2026, 12, 13, 12, 14, 27, tzinfo=timezone.utc)
    summary = ("Don Huffines was appointed by Governor Greg Abbott over the summer and was sworn in on August 1. He lost to Sarah "
               "Eckhardt during the November election. Comptroller-elect Sarah Eckhardt , D-Texas, has criticized the outgoing "
               "Comptroller, Don Huffines , R-Texas, for adopting new rules that revenue estimates show will cost the state billions "
               "of dollars in general revenues. In an interview with CBS News Texas , Eckhardt said, \"It is unprecedented for an "
               "appointed and now lame duck Comptroller to issue rule changes with an impact on the state budget in excess of $7 "
               "billion.\" \"That's seven with a 'B, ' y'all. If a Comptroller can reinterpret rules to reduce tax liability by more "
               "than $7 billion, that also means that a Comptroller can issue rules at the 11th hour to increase tax liability by $7 "
               "billion. I don't think that's what the Texas Constitution ever envisioned for a Texas…")
    st = Story(id="400f3cd639599cbd", source="CBS News Texas", source_kind="rss",
               url=("https://www.cbsnews.com/texas/news/eckhardt-huffines-butt-heads-rule-changes-save-texans-money-cost-billions-"
                    "state-revenues/"),
               published=datetime(2026, 12, 13, 12, 0, 10, tzinfo=timezone.utc),
               title="Eckhardt, Huffines butt heads over rule changes that save Texans money, but cost billions in state revenues",
               summary=summary, extra={"feed_title": "Home - CBS Texas", "national": False, "scope": "texas",
                                       "feed_tags": ["Local", "Eye on Politics", "Politics", "Local News"]})
    st.category = "politics"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == (
        "Comptroller-elect Sarah Eckhardt, D-Texas, has criticized the outgoing Comptroller, Don Huffines, R-Texas, for adopting "
        "new rules that revenue estimates show will cost the state billions of dollars in general revenues. In an interview with "
        "CBS News Texas, Eckhardt said, \"It is unprecedented for an appointed and now lame duck Comptroller to issue rule changes "
        "with an impact on the state budget in excess of $7 billion.\"\n\nDon Huffines was appointed by Governor Greg Abbott over "
        "the summer and was sworn in on August 1. He lost to Sarah Eckhardt during the November election."), copy.caption
    # a dek that says part of the headline ("have been dropped" under "drops") is the news: it stays first
    paxton = Story(id="p208", source="KERA News", source_kind="rss", url="https://www.keranews.org/politics/paxton-drops-lawsuits",
                   published=datetime(2026, 11, 24, 14, 0, tzinfo=timezone.utc),
                   title="Paxton drops series of high-profile Texas lawsuits after election loss",
                   summary=("Cases involving gender-transition care, CAIR, ActBlue and other contentious issues have been dropped as "
                            "a new Texas AG prepares to take office. After losing the election and preparing to hand the Texas "
                            "Attorney General’s Office to an incoming Democrat, Attorney General Ken Paxton and his office have "
                            "dropped a series of high-profile lawsuits. The cases span some of the most politically charged issues "
                            "Paxton’s office has pursued, including gender-transition care, transgender athletes, political "
                            "fundraising, immigration advocacy and the Council on American-Islamic Relations. Among them is a "
                            "February lawsuit asking a Collin County judge to declare CAIR a foreign terrorist organization."),
                   extra={"scope": "texas", "national": False})
    paxton.category = "politics"
    copy, _ = write_copy(paxton, settings, now, force_template=True)
    assert copy.caption.startswith("Cases involving gender-transition care, CAIR, ActBlue"), copy.caption
    # the news followed by a quote told over two sentences: moving it would cut the quote in two, so the order stands
    eck = Story(id="e759", source="AP", source_kind="rss", url="https://apnews.com/article/tcu-eck",
                published=datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc),
                title="Eck starts at TCU from much different point after major turnarounds at lower levels",
                summary=("TCU officially introduced Eck as its new head coach to revive the football team after struggling in recent "
                         "seasons under Sonny Dykes. Jason Eck is starting from a much different point in his new job at TCU, a Big "
                         "12 school with plenty of resources and recent sustained success, after overseeing quick turnarounds at New "
                         "Mexico and Idaho. “I think it’s exciting because I had higher standards than probably the fan base did, "
                         "and I feel like now I have a fan base who’s going to have expectations that match mine,” Eck said "
                         "Thursday. “And I’m going to have the resources to do that.” Eck was introduced as TCU’s coach nine days "
                         "after being named as Sonny Dykes’ replacement."),
                extra={"scope": "local", "national": False})
    eck.category = "sports"
    copy, _ = write_copy(eck, settings, now, force_template=True)
    assert copy.caption.startswith("TCU officially introduced Eck as its new head coach"), copy.caption


def test_render_829_a_pages_menu_split_by_pipes_is_never_a_caption_sentence(settings):
    """Dec 13, render 829: NBC 5's "Six DFW teams headed to high school football state championships this week in Arlington"
    kept the page's playoff menu, "2026 Playoffs Schedules and Results 6A | 5A | 4A | 3A | 2A | 1A.", as the caption's second
    sentence. Words split by pipes are the page's menu or a list of links, never a sentence of the story: it goes, and the
    lede that says the headline more fully takes the dek's place, as it would have with no menu between them. One pipe, a
    photo credit's "(Name | Outlet)", is not a menu."""
    from ftworthtv.writer import is_boilerplate, write_copy
    now = datetime(2026, 12, 13, 19, 13, tzinfo=timezone.utc)
    summary = ("Six DFW teams are playing for Texas high school football titles. See the full Class 1A-6A schedule, matchups, "
               "times and ticket info. 2026 Playoffs Schedules and Results 6A | 5A | 4A | 3A | 2A | 1A. The stage is set for the "
               "2026 Texas high school football state championships, with six North Texas teams competing for state titles this "
               "week. North Crowley, Allen, Frisco Lone Star, Brock and Stephenville are all returning to the state championship "
               "game, while Mansfield Timberview makes its first appearance. State champions will be crowned in Classes 1A through "
               "6A, and all games are played at AT&T Stadium in Arlington. North Crowley returns to the championship game after "
               "winning a state title in 2024. The North Crowley Panthers will face Houston's Sheldon King Panthers in the "
               "Division II title game on Friday. On Saturday, the Allen Eagles will make their sixth state championship appearance…")
    st = Story(id="0d9f97b133b4998a", source="NBC 5 DFW", source_kind="rss",
               url=("https://www.nbcdfw.com/news/sports/hs-sports/six-dfw-teams-headed-to-2026-texas-hs-football-state-"
                    "championships-this-week-in-arlington/4118025/"),
               published=datetime(2026, 12, 13, 18, 32, 58, tzinfo=timezone.utc),
               title="Six DFW teams headed to high school football state championships this week in Arlington",
               summary=summary, extra={"feed_title": "NBC 5 Dallas-Fort Worth", "national": False, "feed_tags": ["post"],
                                       "scope": "local"})
    st.category = "sports"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == (
        "The stage is set for the 2026 Texas high school football state championships, with six North Texas teams competing "
        "for state titles this week. North Crowley, Allen, Frisco Lone Star, Brock and Stephenville are all returning to the "
        "state championship game, while Mansfield Timberview makes its first appearance.\n\nState champions will be crowned in "
        "Classes 1A through 6A, and all games are played at AT&T Stadium in Arlington."), copy.caption
    for menu in ("2026 Playoffs Schedules and Results 6A | 5A | 4A | 3A | 2A | 1A.", "Home | News | Weather | Sports | Traffic",
                 "Scores and schedules: Football | Volleyball | Basketball."):
        assert is_boilerplate(menu), menu
    for keep in ("North Crowley beat Duncanville 35-28 to reach the Class 6A Division II state championship game.",
                 "Students painted the mural over the summer (Cristian ArguetaSoto | Fort Worth Report)."):
        assert not is_boilerplate(keep), keep


def test_render_831_the_dek_said_again_with_its_day_takes_the_deks_place(settings):
    """Dec 13, render 831: the Fort Worth Report's dek "The college revisited a software contract after a legal review found
    the November tally fell short of the required votes." opened the caption of "Tarrant County College trustees redo $30M
    contract vote to fix error", and the sentence that says what the trustees did ("Trustees took a new vote and approved the
    contract 6-0 on Dec. 10, ...") came fifth, the spare a caption of four lets go: the post ended "But they were one vote
    short." and never said the contract passed. A later sentence that says seven of the dek's own words in a row again ("the
    Nov. 19 tally" is "the November tally"), gives every name the dek gives and the day, and can open takes the dek's place.
    A run of names is not the dek's words, a sentence that drops the dek's people is not the dek, "She ..." cannot open, and
    the dek goes only once the sentence that takes its place is kept."""
    from ftworthtv.writer import write_copy

    def caption(id_: str, title: str, summary: str, published: datetime, category: str) -> str:
        st = Story(id=id_, source="Fort Worth Report", source_kind="rss", url=f"https://fortworthreport.org/{id_}/",
                   published=published, title=title, summary=summary,
                   extra={"feed_title": "Fort Worth Report", "national": False, "scope": "local"})
        st.category = category
        return write_copy(st, settings, published + timedelta(minutes=13), force_template=True)[0].caption

    tcc = caption(
        "c3fd871d6fe8464a", "Tarrant County College trustees redo $30M contract vote to fix error",
        "The college revisited a software contract after a legal review found the November tally fell short of the required "
        "votes. Last month, Tarrant County College trustees spent more than an hour debating a $30 million software contract "
        "and then took a vote. Three voted yes. One voted no. Two abstained. Trustee Teresa Ayala was absent. Board members "
        "thought they’d approved it. But they were one vote short. Trustees took a new vote and approved the contract 6-0 on "
        "Dec. 10, with trustee Veronica Chavez Law abstaining, after a legal review found the Nov. 19 tally did not meet "
        "approval requirements . The agreement with software company Ellucian would give TCC a new online system, Banner, at "
        "the center of its technology overhaul. The system would help the college register students, process financial aid, "
        "pay employees and buy supplies. Texas law and board policy ordinarily requires four yes votes…",
        datetime(2026, 12, 13, 20, 0, tzinfo=timezone.utc), "politics")
    assert tcc == (
        "Trustees took a new vote and approved the contract 6-0 on Dec. 10, with trustee Veronica Chavez Law abstaining, after "
        "a legal review found the Nov. 19 tally did not meet approval requirements. Last month, Tarrant County College "
        "trustees spent more than an hour debating a $30 million software contract and then took a vote.\n\nBoard members "
        "thought they’d approved it. But they were one vote short."), tcc
    # "Tuesday marked the last commissioners court meeting under a Republican majority ..." drops the two commissioners
    court = caption(
        "1c6eb9ae5d070b77", "Tarrant Democratic commissioners break quorum amid vote to honor outgoing Republican leaders",
        "Alisa Simmons and Roderick Miles Jr. exited the dais before the vote at the last commissioners court meeting under a "
        "Republican majority. Tarrant County won’t honor the exiting Republican county leaders after the two Democrats on the "
        "commissioners court broke quorum during Tuesday’s meeting. Tuesday marked the last commissioners court meeting under "
        "a Republican majority and under County Judge Tim O’Hare’s leadership. Commissioner Matt Krause, the sole Republican "
        "left on the five-member court after the midterm election, proposed resolutions to honor the Republicans who lost "
        "their bids in November. That included O’Hare, Commissioner Manny Ramirez, County Clerk Mary Louise Nicholson, District A…",
        datetime(2026, 12, 8, 22, 8, 34, tzinfo=timezone.utc), "politics")
    assert court.startswith("Alisa Simmons and Roderick Miles Jr. exited the dais before the vote"), court
    # "She was part of about 100 volunteers packing food bags Wednesday at ..." shares only a name with the dek, and cannot open
    meals = caption(
        "b59c6c4910f6cbe7", "‘It just thrills my heart’: Fort Worth volunteers pack winter break meals for 600 kids",
        "Communities In Schools of Greater Tarrant County will distribute the food bags to 12 area school districts. Fort Worth "
        "resident Bessie Reece helped make sure 600 kids won’t go hungry over their upcoming winter break. She was part of "
        "about 100 volunteers packing food bags Wednesday at Communities In Schools of Greater Tarrant County. The nonprofit "
        "donates the bags to 12 area school districts for students who rely on free and reduced breakfast and lunch. Reece was "
        "stationed at a table where volunteers picked up two bags of spaghetti and a can of tuna. “It just thrills my heart to "
        "know that these children and their families are going to have food,” Reece said as she grabbed two bags of pasta. A…",
        datetime(2026, 12, 10, 21, 11, 18, tzinfo=timezone.utc), "community")
    assert not meals.startswith("She "), meals
    # "That was the message ... on Dec. 2." would take the dek's place but goes as a "that" with nothing before it: the dek stays
    chamber = caption(
        "c1388db7d6fa5239", "Collaborative business environment fueled Hispanic chamber’s growth",
        "The Fort Worth Hispanic Chamber of Commerce helped small businesses win $7.2 million in contracts in 2026. The theme "
        "for the day was clear: “You will never build alone.” That was the message city and business leaders emphasized during "
        "the Fort Worth Hispanic Chamber of Commerce’s 2026 year-end luncheon at Cullen Yards on Dec. 2. That collaborative "
        "business environment led to chamber members receiving $7.2 million in small business contracts in 2026 — up from $1.9 "
        "million last year. In addition, about $70,000 grants were awarded to small businesses to aid in their growth. “Nothing "
        "in Fort Worth occurs in a silo,” Fort Worth Mayor Pro Tem Carlos Flores said. “We are a collaborative city. That’s how "
        "we roll. And that’s how we should (be) in business and relationships. It only makes us stronger when we do so.” The "
        "Hispanic chamber had robust growth in 2026 with its 865 active members and…",
        datetime(2026, 12, 7, 23, 21, 21, tzinfo=timezone.utc), "politics")
    assert chamber.startswith("The Fort Worth Hispanic Chamber of Commerce helped small businesses win $7.2 million"), chamber
    assert "That collaborative" not in chamber, chamber


def test_render_834_a_scenes_dialogue_never_closes_a_caption(settings):
    """Dec 13, render 834: the Fort Worth Report's "West siders anticipate restaurant’s opening" (Duong DeVille's soft
    opening in White Settlement) closed its caption on a scene's back-and-forth, "“Your hair,” Tran’s public relations agent
    said. “It’s the best I can do,” Tran said.", and the sentence that says why the west side waited for the restaurant
    never made it in. A quoted line that answers, or is answered by, another speaker's quoted line right beside it is
    dialogue: both go. One speaker's quotes in a row are not an exchange, and a quote with more after its attribution is not
    a bare line."""
    from ftworthtv.writer import write_copy

    summary = (
        "Hao Tran’s Duong DeVille celebrated its soft opening Thursday. Hao Tran didn’t get much sleep the night before the soft "
        "opening of her Duong DeVille Vietnamese restaurant in White Settlement. Up at 2 a.m. to cook up a pot of rich wagyu pho, "
        "she scrambled to her full-time job as a culinary arts teacher at Trimble Tech High School, then back to the restaurant, "
        "which opened at 5 p.m. Thursday. “Your hair,” Tran’s public relations agent said. “It’s the best I can do,” Tran said. "
        "“I’m sorry.” The restaurant, on Interstate 820 south of White Settlement Road, has been one of the area’s most awaited "
        "openings of the year. And even though it’s just a 4,000-square-foot single tenant, Duong DeVille also has been eagerly "
        "anticipated by leaders in White Settlement. Restaurants around the city, mostly along Jim Wright Freeway and off of "
        "Interstate 30, lean heavily toward fast food and fast casual.…")
    published = datetime(2026, 12, 13, 21, 16, 36, tzinfo=timezone.utc)
    st = Story(id="115a90ad0de69620", source="Fort Worth Report", source_kind="rss",
               url="https://fortworthreport.org/2026/12/13/west-siders-anticipate-restaurants-opening/", published=published,
               title="West siders anticipate restaurant’s opening", summary=summary,
               extra={"feed_title": "Fort Worth Report", "national": False, "scope": "local"})
    st.category = "food"
    caption = write_copy(st, settings, published + timedelta(minutes=13), force_template=True)[0].caption
    assert caption == (
        "Hao Tran’s Duong DeVille celebrated its soft opening Thursday. Up at 2 a.m. to cook up a pot of rich wagyu pho, she "
        "scrambled to her full-time job as a culinary arts teacher at Trimble Tech High School, then back to the restaurant, "
        "which opened at 5 p.m. Thursday.\n\nThe restaurant, on Interstate 820 south of White Settlement Road, has been one of "
        "the area’s most awaited openings of the year."), caption
    # one speaker's quotes in a row stay: the mayor's two lines are what she said about the news
    one_voice = _sentences(
        "The Fort Worth Stock Show will add a second arena next year, Mayor Mattie Parker announced Tuesday at City Hall. "
        "“We’re thrilled to see the show keep growing here,” Parker said. “This is a big day for the whole north side,” she said. "
        "Construction begins in March.", title="Stock Show will add a second arena")
    assert "“We’re thrilled to see the show keep growing here,” Parker said." in one_voice, one_voice
    assert "“This is a big day for the whole north side,” she said." in one_voice, one_voice
    # a quote with more after its attribution is not a bare line of dialogue, even beside another speaker's quote
    debate = _sentences(
        "The Fort Worth City Council delayed a vote on the new police budget Tuesday after a long debate over overtime pay. "
        "“We need more officers on the street,” council member Chris Nettles said during the meeting Tuesday. "
        "“The budget can’t carry that,” Mayor Mattie Parker said. The vote is now set for Jan. 13.",
        title="Fort Worth council delays police budget vote")
    assert "“We need more officers on the street,” council member Chris Nettles said during the meeting Tuesday." in debate, debate


def test_render_837_a_teams_deal_in_court_filed_under_business_is_business(settings):
    """Dec 13, render 837: KENS 5's "North Texas restaurant chain’s Texas Rangers deal tangled in court with owners of oil
    company under FBI investigation" (Blue Mint Thai's lawsuit over a deal with the Rangers) was filed as sports for "Rangers",
    tied with "restaurant" and "company", and drafted as a sports text card for 5:51 pm. The outlet filed it under money and
    business and never under sports: a team named only as a party to a deal or a lawsuit is business news, which takes a
    picture or no post. A story with a sports word, or one the outlet also filed under sports, stays sports."""
    from ftworthtv.filters import infer_category, outlet_sections
    from ftworthtv.pipeline import run
    now = datetime(2026, 12, 13, 23, 12, tzinfo=timezone.utc)
    story = Story(id="05d6f167ead8bbc3", source="KENS 5 San Antonio", source_kind="rss",
                  title="North Texas restaurant chain’s Texas Rangers deal tangled in court with owners of oil company under FBI "
                        "investigation",
                  summary="A lawsuit alleges that only $175,000 of the $540,000 promised was paid to fund a deal between the Texas "
                          "Rangers and Blue Mint Thai.",
                  url="https://www.kens5.com/article/money/business/blue-mint-thai-oil-company-failed-texas-rangers-west-texas-"
                      "crude-energy/287-af6991e2-19ba-4b6a-ac0f-24d5bfcd42a4",
                  published=datetime(2026, 12, 13, 22, 43, 31, tzinfo=timezone.utc),
                  extra={"feed_title": "KENS RSS Feed: local", "national": False,
                         "feed_tags": ["business", "money", "texas", "news", "local"], "scope": "local"})
    assert {"money", "business"} <= outlet_sections(story)
    assert infer_category(story) == "business"
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts, [(d.story.title, d.copy.category) for d in report.drafts]
    # the outlet's sports feed filed this one under sports too: the Mavericks' district stays sports
    district = Story(id="d837", source="WFAA Sports", source_kind="rss",
                     title="Dallas launches executive team to spearhead downtown sports district with Mavericks", summary="",
                     url="https://www.wfaa.com/article/money/business/dallas-launches-executive-team-spearhead-downtown-sports-"
                         "district-with-mavericks/287-04e9ed99-e6b6-4d6f-a1b5-771a0d64c67e", published=now,
                     extra={"feed_title": "WFAA RSS Feed: sports", "feed_tags": ["business", "money", "local", "news",
                                                                                 "mavericks", "sports", "nba", "home"]})
    assert infer_category(district) == "sports"
    # a sports word is a sports story, whatever the section
    signing = Story(id="s837", source="KENS 5 San Antonio", source_kind="rss",
                    title="Texas Rangers sign left-hander to $60 million deal", summary="",
                    url="https://www.kens5.com/article/money/business/rangers-sign/287-1", published=now,
                    extra={"feed_tags": ["business", "money"]})
    assert infer_category(signing) == "sports"
    # without the outlet's business section, the team's name still reads as sports
    bare = Story(id="b837", source="KENS 5 San Antonio", source_kind="rss", title=story.title, summary=story.summary,
                 url="https://www.kens5.com/article/news/local/blue-mint-thai/287-2", published=now, extra={})
    assert infer_category(bare) == "sports"


def test_render_839_a_part_of_town_or_an_aircraft_is_never_a_downtown_view(settings, tmp_path, monkeypatch):
    """Dec 13, render 839: the Fort Worth Report's "9-acre far north Fort Worth site to be developed into multifamily housing"
    (an Alliance-area apartment complex near Bonds Ranch Road and U.S. Highway 281) was drafted with the library's "Downtown
    Fort Worth" skyline, and its "Fort Worth defense contractor developing unmanned aircraft for military" (Otto Aerospace's
    Invictus prototype) with "Downtown Fort Worth in 2015". A part of town, a piece of land or an aircraft takes its own
    picture or none; a highway named as an address is where, not what."""
    import ftworthtv.images as images
    from ftworthtv.images.library import _THING_SUBJECT_RE, city_view_misfit, part_of_town, topics_for
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    views = {"skyline", "skyline-night", "downtown", "sundance-square"}
    for t in ("9-acre far north Fort Worth site to be developed into multifamily housing",
              "Mexican-Korean fusion bakery opens in Near Southside",
              "Three churches, one roof: congregations share home in east Fort Worth",
              "Made in Tarrant: Vietnamese coffee brings neighbors to a north Fort Worth front porch",
              "How private investors are transforming Fort Worth’s Historic Southside",
              "HILLWOOD EXPANDS ALLIANCETEXAS INDUSTRIAL PIPELINE WITH TWO NEW SPECULATIVE BUILDINGS",
              "West siders anticipate restaurant’s opening", "Stop Six residents push for a grocery store",
              "Developer plans 1,200-acre community in northwest Tarrant County", "Fort Worth's far north side keeps growing"):
        assert part_of_town(t), t
    for t in ("Downtown Fort Worth's newest tower tops out", "Fort Worth named one of the fastest-growing cities in the U.S.",
              "Ex-Sony Exec's Producers365 Forges U.K. Alliance With Manchester's Home", "North Texas leads state in awarded funds",
              "Southwest Airlines adds flights at Love Field", "East Texas town opens a new library", "Northwestern beats TCU"):
        assert not part_of_town(t), t
    for t in ("Fort Worth defense contractor developing unmanned aircraft for military",
              "Bell unveils a new helicopter at its Fort Worth plant",
              "Dallas-bound American Airlines flight clips wings with another plane at Reagan National",
              "Lockheed Martin to deliver more fighter jets from Fort Worth", "FAA clears UAS testing at Alliance",
              "Air taxis could carry riders from DFW by 2028"):
        assert _THING_SUBJECT_RE.search(t), t
    for t in ("Jets beat Cowboys in overtime", "Plano council approves budget", "Fort Worth plans new park in Stop Six",
              "Planet Fitness opens a third Fort Worth gym", "Air quality alert issued for Tarrant County"):
        assert not _THING_SUBJECT_RE.search(t), t
    # the downtown view is kept when the headline names it
    assert "downtown" in topics_for("downtown fort worth's 9-acre site sells", "business", "local",
                                    title="Downtown Fort Worth's 9-acre site sells")
    housing = Story(id="410e74175018dcc6", source="Fort Worth Report", source_kind="rss",
                    title="9-acre far north Fort Worth site to be developed into multifamily housing",
                    summary=("A 302-unit apartment complex near Bonds Ranch Road is expected to be complete by the end of 2028. A "
                             "new 9-acre multifamily housing complex is coming to a booming part of far north Fort Worth. Alexan "
                             "Copper Ranch, an Alliance-area luxury apartment property, will be developed by Waterton. That project "
                             "will be located on Hillshire Drive near the northeast corner of Bonds Ranch Road and U.S. Highway "
                             "281, according to a preliminary construction filing."),
                    url="https://fortworthreport.org/2026/12/13/9-acre-far-north-fort-worth-site-to-be-developed-into-multifamily-housing/",
                    published=datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc), extra={"scope": "local"})
    housing.category = "business"
    aircraft = Story(id="7705ccca3daf9b20", source="Fort Worth Report", source_kind="rss",
                     title="Fort Worth defense contractor developing unmanned aircraft for military",
                     summary=("Otto Aerospace is developing its defense-capable Invictus prototype for mass production. Swarms of "
                              "affordable, long-range unmanned aircraft could someday be used in battle to overwhelm opponents. "
                              "That's the goal of Otto Aerospace, a Fort Worth-based defense contractor developing the Otto "
                              "Invictus plane prototype with the U.S. Air Force and the Pentagon."),
                     url="https://fortworthreport.org/2026/12/13/fort-worth-defense-contractor-developing-unmanned-aircraft-for-military/",
                     published=datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc), extra={"scope": "local"})
    aircraft.category = "other"
    for story in (housing, aircraft):
        chain = topics_for(f"{story.title} {story.summary}".lower(), story.category, "local", title=story.title)
        assert not (views | {"highway"}) & set(chain), (story.title, chain)
        assert city_view_misfit(story.title, story.category, ("skyline", "downtown")), story.title
    assert "highway" in topics_for(f"crash closes lanes in far north fort worth. {housing.summary}".lower(), "traffic", "local",
                                   title="Crash closes lanes in far north Fort Worth")       # a crash keeps the road from its body
    now = datetime(2026, 12, 14, 0, 12, tzinfo=timezone.utc)                       # Sunday's 6:12 pm Central render
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append((a, k)) or None)
    settings.offline = False
    for i, story in enumerate((housing, aircraft)):
        copy, writer = write_copy(story, settings, now)
        calls.clear()
        asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / f"s{i}.json"),
                                  tmp_path / f"w{i}")
        assert all(k.get("fallback") is False for _, k in calls), (story.title, calls)    # no skyline after any search
        assert asset.provider in ("card", "placeholder"), (story.title, asset)            # no picture of the place: none


def test_render_842_a_forecast_that_now_names_snow_is_the_next_forecast(settings):
    """Dec 13, render 842: FOX 4's "Rain, thunderstorms Sunday ahead of freezing temperatures in North Texas" went out at 12:55
    ("... before even colder temperatures settle into the region to start the workweek"), and the evening's snow and sleet
    forecasts from WFAA and CBS, made between 5 and 6:20 pm, were held as the same forecast."""
    from ftworthtv.pipeline import _same_forecast_cycle, hazard_kinds
    from ftworthtv.state import State
    central = timezone(timedelta(hours=-6))
    fox = "Dallas weather: Rain, thunderstorms Sunday ahead of freezing temperatures in North Texas"
    state = State(settings.state_path)
    state.data.setdefault("posted", {})["5308c7338823947b"] = {
        "category": "weather", "kind": "rss", "at": datetime(2026, 12, 13, 12, 55, tzinfo=central).isoformat(), "title": fox}
    assert hazard_kinds(fox) == {"storm", "freeze"}

    def story(title, kind, h, m):
        return Story(id=f"s{h}{m}", source="WFAA", source_kind=kind, title=title, summary="", url=f"https://x/{h}{m}",
                     published=datetime(2026, 12, 13, h, m, tzinfo=central))

    for title, kind, h, m in (
            ("DFW Weather: Who could see wintry precipitation Monday morning? Plus, the forecast for the week ahead", "rss", 17, 3),
            ("Snow flurries in North Texas?", "video", 17, 59),
            ("Snow flurries possible for North Texas overnight as temperatures drop into the 30s", "rss", 18, 17),
            ("DFW Weather: Light sleet, snow possible for parts of North Texas overnight Sunday, Monday morning", "video", 18, 20),
            ("Freeze warning issued for Tarrant County overnight", "rss", 16, 30)):          # a warning is news too
        assert hazard_kinds(title) - hazard_kinds(fox), title
        assert not _same_forecast_cycle(state, story(title, kind, h, m)), title
    # the same weather told again within six hours is still the same forecast
    for title, kind, h, m in (
            ("LIVE RADAR: Tracking weather across North Texas", "video", 15, 43),
            ("Storms move out tonight as freezing temperatures arrive Monday", "rss", 16, 0),
            ("WATCH: Thunderstorms roll through Fort Worth", "video", 15, 10)):              # "watch" the verb is no alert
        assert _same_forecast_cycle(state, story(title, kind, h, m)) == fox, title
    # once the snow forecast has gone out, another snow forecast made within six hours is that forecast
    snow = "Snow flurries possible for North Texas overnight as temperatures drop into the 30s"
    state.data["posted"]["c62fa054902415d9"] = {
        "category": "weather", "kind": "rss", "at": datetime(2026, 12, 13, 20, 26, tzinfo=central).isoformat(), "title": snow}
    later = story("DFW Weather: Light sleet, snow possible for parts of North Texas overnight Sunday, Monday morning", "video", 18, 20)
    assert _same_forecast_cycle(state, later) == snow
    # the kinds, one by one
    assert hazard_kinds("Winter storm watch issued for North Texas") == {"winter", "alert"}      # a winter storm is no thunderstorm
    assert hazard_kinds("Freezing rain possible Monday morning") == {"freeze", "winter"}
    assert hazard_kinds("Fire weather watch for western North Texas") == {"fire", "alert"}
    assert hazard_kinds("First Alert Weather Day: strong storms Thursday") == {"alert", "storm"}
    assert hazard_kinds("Record highs possible before a cold front") == {"record"}
    assert not hazard_kinds("DFW Weather: Sunny and warmer to start the weekend, but a cold front brings cooler, windy Sunday")
    assert not hazard_kinds("Forecast video shows warmer temps and strong winds in North Texas")


def test_render_844_a_rail_plan_filed_under_transportation_is_not_sports(settings):
    """Dec 13, render 844: WFAA's "DART underground rail gains fresh traction because of downtown Mavericks arena plan" (a
    proposed subway through Dallas's urban core) was filed as sports for "Mavericks" alone: a sports story may take a team's
    picture or a sports text card. The outlet filed it under transportation (its link's /news/community/transportation/, its
    feed's tags) and never under sports: a team named only as the reason for a rail plan makes it transportation news, which
    takes its next desk ("other" here) and a picture of the trains or no post. The old sports-section test, "sport" anywhere
    in a section, read "transportation" itself as sports."""
    from ftworthtv.filters import infer_category, outlet_sections, team_named_in_business, team_named_in_transit
    now = datetime(2026, 12, 14, 2, 42, tzinfo=timezone.utc)
    tags = ["transportation", "news", "community", "local"]
    story = Story(id="134baac012415441", source="WFAA", source_kind="rss",
                  title="DART underground rail gains fresh traction because of downtown Mavericks arena plan",
                  summary="Proposed subway linking key parts of urban core has been discussed for decades.",
                  url="https://www.wfaa.com/article/news/community/transportation/dart-underground-rail-gains-fresh-traction-"
                      "because-of-downtown-mavericks-arena-plan/287-8ae984f5-ae0a-4e27-8dd1-041d71273686",
                  published=datetime(2026, 12, 13, 17, 19, 44, tzinfo=timezone.utc),
                  extra={"feed_title": "WFAA RSS Feed: local", "feed_tags": tags})
    assert "transportation" in outlet_sections(story)
    assert team_named_in_transit(story, story.text())
    assert infer_category(story) == "other"
    # the same plan without the team's name was "other" already: the name alone made it sports
    plain = Story(id="p844", source="WFAA", source_kind="rss", title=story.title.replace("Mavericks ", ""),
                  summary=story.summary, url=story.url, published=now, extra={"feed_tags": tags})
    assert infer_category(plain) == "other"
    # a transit story with a word of another desk takes that desk: "investment" tied "Mavericks", and sports came first
    money = Story(id="m844", source="WFAA", source_kind="rss",
                  title="DART weighs $1 billion investment in subway for Mavericks arena", summary="",
                  url="https://www.wfaa.com/article/news/community/transportation/dart-subway-investment/287-1", published=now,
                  extra={"feed_tags": tags})
    assert infer_category(money) == "business"
    # a sports word is a sports story, whatever the section, and so is one the outlet also filed under sports
    game = Story(id="g844", source="WFAA", source_kind="rss", title="DART adds trains for Mavericks playoff game", summary="",
                 url="https://www.wfaa.com/article/news/community/transportation/dart-trains/287-2", published=now,
                 extra={"feed_tags": tags})
    assert infer_category(game) == "sports"
    filed = Story(id="f844", source="WFAA Sports", source_kind="rss", title=story.title, summary=story.summary, url=story.url,
                  published=now, extra={"feed_title": "WFAA RSS Feed: sports", "feed_tags": tags + ["sports", "nba"]})
    assert infer_category(filed) == "sports"
    # without the outlet's transportation section, the team's name still reads as sports
    bare = Story(id="b844", source="WFAA", source_kind="rss", title=story.title, summary=story.summary,
                 url="https://www.wfaa.com/article/news/local/dart-underground-rail/287-3", published=now, extra={})
    assert infer_category(bare) == "sports"
    # "transportation" (or a passport) is no sports section: a team's deal filed under business and transportation is business
    deal = Story(id="d844", source="KENS 5 San Antonio", source_kind="rss",
                 title="North Texas restaurant chain’s Texas Rangers deal tangled in court with owners of oil company under FBI "
                       "investigation",
                 summary="A lawsuit alleges that only $175,000 of the $540,000 promised was paid to fund a deal between the Texas "
                         "Rangers and Blue Mint Thai.",
                 url="https://www.kens5.com/article/money/business/transportation/blue-mint-thai/287-4", published=now,
                 extra={"feed_tags": ["business", "money", "transportation"]})
    assert team_named_in_business(deal, deal.text())
    assert infer_category(deal) == "business"


def test_render_846_a_break_in_at_a_bar_is_crime_and_takes_its_own_picture_or_none(settings):
    """Dec 13, render 846: NBC 5's "Dallas bar owner speaks out after break-in, says other businesses were targeted" (a man on
    Ten Bells' surveillance video taking bottles of alcohol in Bishop Arts) was filed as food for "bar", a title word that counts
    double against the one crime word "suspect", and drew the library's barbecue plate (beat:Texas barbecue plate). A break-in
    is a crime wherever it happened, and a happening: the picture is of it or there is none. Only the hyphenated noun is a
    break-in ("a break in the rain" is weather, "TCU breaks into the AP Top 25" is sports), a bar's opening stays food, and a
    series called 'The Break-In' is television."""
    from ftworthtv.filters import break_in, infer_category
    from ftworthtv.images.subject import happened
    now = datetime(2026, 12, 14, 3, 42, tzinfo=timezone.utc)
    summary = ("A break-in at Ten Bells led the owner to ask for help identifying the suspect seen taking bottles of alcohol on "
               "surveillance video. The owner of a bar in Dallas’ Bishop Arts District is asking for help identifying a man caught "
               "on surveillance video stealing bottles of alcohol during a break-in Friday morning.")
    story = Story(id="66df001a146a1edc", source="NBC 5 DFW", source_kind="rss",
                  title="Dallas bar owner speaks out after break-in, says other businesses were targeted", summary=summary,
                  url="https://www.nbcdfw.com/news/local/dallas-bar-owner-speaks-break-in-other-businesses-targeted/4118094/",
                  published=datetime(2026, 12, 14, 2, 35, 18, tzinfo=timezone.utc),
                  extra={"feed_title": "NBC 5 Dallas-Fort Worth", "feed_tags": ["post"], "scope": "dfw"})
    assert infer_category(story) == "crime"
    assert happened(story.title, story.source_kind)

    def filed(title: str, text: str = "") -> str:
        return infer_category(Story(id="t846", source="NBC 5 DFW", source_kind="rss", title=title, summary=text,
                                    url="https://www.nbcdfw.com/news/local/t846/1/", published=now, extra={"feed_tags": ["post"]}))
    assert break_in(story.title) and break_in("Police say the break-in’s suspect left a trail of glass")
    assert filed("String of break-ins hits Near Southside restaurants") == "crime"
    assert happened("String of break-ins hits Near Southside restaurants")
    assert filed("Fort Worth church burglarized twice in one week") == "crime"
    assert happened("Fort Worth church burglarized twice in one week")
    # no break-in: a pause in the rain, a team breaking into a ranking, a bar's opening or its permit
    assert filed("A break in the rain before more storms move into North Texas Sunday") == "weather"
    assert not happened("A break in the rain before more storms move into North Texas Sunday")
    assert filed("TCU breaks into AP Top 25 after win over Baylor") == "sports"
    assert not happened("TCU breaks into AP Top 25")
    assert filed("New cocktail bar opens on Magnolia Avenue in Fort Worth") == "food"
    assert not happened("New cocktail bar opens on Magnolia Avenue in Fort Worth")
    assert filed("Fort Worth bar owner speaks out after city denies late-night permit") == "food"
    # a work's title in quotes is no break-in: Peacock's series 'The Break-In' is a casting story, never crime or a happening
    for casting in ("Elisabeth Moss Set for Lead Role in Peacock Limited Series ‘The Break-In’",
                    "Elisabeth Moss Set For Peacock Home Invasion Drama Series 'The Break-In'",
                    'Elisabeth Moss to Lead "The Break-In" Limited Series at Peacock'):
        assert not break_in(casting), casting
        assert filed(casting) != "crime", casting
        assert not happened(casting), casting


def test_render_847_police_investigating_a_crash_the_outlet_filed_under_traffic_is_traffic(settings):
    """Dec 13, render 847: WFAA's "North Texas police investigating fatal accident in Ellis County, authorities say" (a
    67-year-old woman from Temple killed in a Saturday evening crash) was filed as crime for "police", twice in its headline,
    against the one "crash" of its lead, and waited all evening behind the day's spent crime posts while no traffic post was
    made. WFAA filed it under traffic and incidents: the police named only as the ones investigating a crash make a traffic
    story. A crime word beyond the police themselves keeps it crime, and so does an outlet that also filed it under crime."""
    from ftworthtv.filters import infer_category, police_named_in_traffic
    now = datetime(2026, 12, 14, 4, 30, tzinfo=timezone.utc)
    url = ("https://www.wfaa.com/article/traffic/incidents/north-texas-police-investigating-fatal-accident-in-ellis-county-"
           "authorities-say/287-427efae2-c59f-4f7f-9c49-8ce8ad2cb1bf")
    tags = ["incidents", "traffic", "local", "news"]

    def story_of(title: str, summary: str = "", link: str = url, feed_tags: list[str] = tags) -> Story:
        return Story(id="c28d9f9572be045c", source="WFAA", source_kind="rss", title=title, summary=summary, url=link,
                     published=now, extra={"feed_title": "WFAA RSS Feed: local", "feed_tags": feed_tags})
    story = story_of("North Texas police investigating fatal accident in Ellis County, authorities say",
                     "A 67-year-old woman from Temple died in the Saturday evening crash, according to police.")
    assert police_named_in_traffic(story, story.text())
    assert infer_category(story) == "traffic"
    assert infer_category(story_of(story.title)) == "traffic"           # the headline alone, as a feed may give it
    # a crime word beyond the police keeps a traffic desk's story crime
    assert infer_category(story_of("Police investigating road rage shooting on I-35W in Fort Worth", "A driver was shot.")) == "crime"
    assert infer_category(story_of("Driver arrested after crash that killed pedestrian", "Police said.")) == "crime"
    # without the outlet's traffic section, or with its crime section too, the police still make it crime
    assert infer_category(story_of(story.title, story.summary, "https://www.wfaa.com/article/news/local/ellis-crash/287-1",
                                   ["local", "news"])) == "crime"
    assert infer_category(story_of(story.title, story.summary, "https://www.wfaa.com/article/news/crime/ellis-crash/287-2",
                                   ["crime", "traffic", "news"])) == "crime"


def test_render_848_at_one_points_in_a_video_description_is_mended(settings):
    """Dec 13, render 848: WFAA's YouTube video on two ground stops at DFW Airport came with the description "At one points,
    arriving flights were delayed by up to 45 minutes.", and the caption was drafted with the slip word for word. "At one
    point" is an idiom whose noun is never plural; "this one points to" (a pronoun and a verb) stays."""
    from ftworthtv.writer import at_one_point, write_copy
    now = datetime(2026, 12, 14, 4, 43, 38, tzinfo=timezone.utc)
    st = Story(id="a4f5f4658c8b6764", source="WFAA", source_kind="video", url="https://www.youtube.com/watch?v=kzOG6NZ4_dQ",
               published=datetime(2026, 12, 14, 4, 13, 56, tzinfo=timezone.utc),
               title="2 ground stops issued Sunday at DFW Airport due to air traffic control staffing issues",
               summary="At one points, arriving flights were delayed by up to 45 minutes.")
    st.category = "traffic"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == ("WATCH: 2 ground stops issued Sunday at DFW Airport due to air traffic control staffing issues\n\n"
                            "At one point, arriving flights were delayed by up to 45 minutes.\n\nVideo: WFAA on YouTube"), copy.caption
    assert at_one_point("Traffic backed up for miles, and at one points the highway was closed.") == \
        "Traffic backed up for miles, and at one point the highway was closed."
    for same in ("At one point, arriving flights were delayed.", "This one points to a bigger problem at the airport.",
                 "The district moved to a points-based system; at one points-based school, grades rose.",
                 "Each of them scored at least one point.", "Only one point separated them at one time.",
                 "Fifty-one points. Six different players scored.", "The Frogs sat at fifty-one points all season."):
        assert at_one_point(same) == same, same


def test_check_in_1214_an_early_morning_the_source_puts_at_10_10_am_is_no_early_one(settings):
    """Dec 14 morning check-in: NBC 5's "Search for suspect underway after Dallas shooting injures 1" (render 850) said a
    shooting "injured a person early Sunday morning" and, a sentence on, that officers answered the call "at approximately
    10:10 a.m."; the 8:10 am caption carried both and was mended by hand before it went out. A morning the source itself
    puts at 9 to 11 a.m. is no early one: the "early" goes, the stated time stays, and "Sunday morning" is true either way."""
    from ftworthtv.writer import late_morning_not_early, write_copy
    now = datetime(2026, 12, 14, 12, 42, 25, tzinfo=timezone.utc)
    st = Story(id="73717666a3f23276", source="NBC 5 DFW", source_kind="rss",
               url="https://www.nbcdfw.com/news/local/search-for-suspect-underway-after-dallas-shooting-injures-1/4118099/",
               published=datetime(2026, 12, 14, 4, 4, 44, tzinfo=timezone.utc),
               title="Search for suspect underway after Dallas shooting injures 1",
               summary="Dallas police are searching for an outstanding suspect after a shooting injured a person early Sunday "
                       "morning. Officers responded to a shooting call in the 500 block of Staretta Lane at approximately "
                       "10:10 a.m. A person was found to have been shot by an unknown suspect there. That person was taken to "
                       "a local hospital in stable condition.")
    st.category = "crime"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert "early Sunday morning" not in copy.caption, copy.caption
    assert "injured a person Sunday morning." in copy.caption and "at approximately 10:10 a.m." in copy.caption, copy.caption
    # a sentence that opens on it keeps its capital, and "early this morning" goes the same way
    assert late_morning_not_early("Early Saturday morning, deputies were called to the 1200 block. The call came in at 9:45 a.m.") \
        == "Saturday morning, deputies were called to the 1200 block. The call came in at 9:45 a.m."
    assert late_morning_not_early("Early this morning, crews closed the ramp. It reopened about 11 AM.") == \
        "This morning, crews closed the ramp. It reopened about 11 AM."
    assert late_morning_not_early("A crash early this morning shut I-35W until 10am.") == "A crash this morning shut I-35W until 10am."
    # with no late-morning time beside it, or with only an early hour, the source's "early" stays
    for same in ("A shooting early Sunday morning left one man dead.",
                 "Police said the shooting happened early Sunday morning, at about 2:15 a.m.",
                 "The crash happened early Monday morning around 5 a.m. near Hulen Street.",
                 "Early voting starts Monday at 9 a.m. at 50 sites across Tarrant County.",
                 "The fire broke out early Tuesday evening; crews left at 10 p.m.",
                 "Early Sunday morning storms knocked out power; the 10 amp breaker tripped.",
                 "The early morning crash closed lanes for hours."):
        assert late_morning_not_early(same) == same, same


def test_render_856_another_countrys_supreme_court_is_not_the_us_supreme_court(settings, monkeypatch):
    """Dec 14, render 856: CBS Texas's "Supreme Court turns away cases over Texas, Louisiana laws requiring Ten Commandments in
    public schools" was drafted with Openverse's "Supreme court of Canada in summer" (the Supreme Court of Canada, Ottawa):
    Canada was never on the list of countries a file's title can set it in."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import foreign_place_photo, set_abroad
    title = "Supreme Court turns away cases over Texas, Louisiana laws requiring Ten Commandments in public schools"
    text = (f"{title} Washington — The Supreme Court on Monday turned away a pair of cases challenging laws from Texas and "
            "Louisiana that require the Ten Commandments to be displayed in every public school classroom.")
    ottawa = providers.PhotoCandidate(id="openverse-ottawa", url="https://upload.wikimedia.org/ottawa.jpg",
                                      credit="Photo: Dig deeper (CC BY 4.0) via Wikimedia", license="wikimedia-cc",
                                      provider="openverse", source_url="https://commons.wikimedia.org/w/index.php?curid=61252053",
                                      title="Supreme court of Canada in summer")
    scotus = providers.PhotoCandidate(id="commons-scotus", url="https://upload.wikimedia.org/scotus.jpg",
                                      credit="Photo: Joe Ravi (CC BY-SA 3.0) via Wikimedia Commons", license="wikimedia-cc",
                                      provider="wikimedia",
                                      source_url="https://commons.wikimedia.org/wiki/File:Supreme_Court_of_the_United_States.jpg",
                                      title="File:Supreme Court of the United States.jpg")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[ottawa, scotus]]))
    assert providers.find_photo(["Supreme Court"], settings, story_text=text, headline=title, fallback=False).id == "commons-scotus"
    assert foreign_place_photo("Supreme court of Canada in summer", text)
    assert foreign_place_photo("Parliament Hill, Ottawa, Canada.jpg", "Texas lawmakers return to Austin")
    assert not foreign_place_photo("Supreme court of Canada in summer", "Canada's top court strikes down a gun law")   # it is there
    assert not foreign_place_photo("Supreme Court of the United States.jpg", text)
    # a species named for a country lives here too
    geese = "Fort Worth Nature Center counts its geese and ducks on Lake Worth"
    assert not foreign_place_photo("Canada geese on Lake Worth, Texas.jpg", geese)
    assert not foreign_place_photo("Canada goose (Branta canadensis) in flight.jpg", geese)
    bird = providers.PhotoCandidate(id="c", url="u", credit="c", license="wikimedia-cc", provider="wikimedia", source_url="s",
                                    alt="A Canada goose on a pond", places="Branta canadensis in Texas")
    assert not set_abroad(bird, geese)


def test_render_859_a_note_that_someone_is_not_identified_never_leads_a_caption(settings):
    """Dec 14, render 859: CBS News Texas's "Third DWI-related arrest leads to murder charge in Fort Worth after deadly head-on
    crash" came with its page's closing line first ("As of publication, the driver has not been identified. A man is facing a
    murder charge ..."), and the caption opened on it: which driver? The 11:30 caption was mended by hand. A note that someone
    has not been identified, named or released goes when it would lead; later in a caption it stays."""
    from ftworthtv.writer import write_copy
    now = datetime(2026, 12, 14, 17, 12, 27, tzinfo=timezone.utc)
    st = Story(id="eb75477643eed2c8", source="CBS News Texas", source_kind="rss",
               url="https://www.cbsnews.com/texas/news/fort-worth-dwi-murder-arrest-12-14-2026/",
               published=datetime(2026, 12, 14, 16, 46, tzinfo=timezone.utc),
               title="Third DWI-related arrest leads to murder charge in Fort Worth after deadly head-on crash",
               summary="As of publication, the driver has not been identified. A man is facing a murder charge after a deadly "
                       "head-on crash in Fort Worth Sunday morning. Fort Worth Police said the crash occurred in the 4900 block "
                       "of Blue Mound Road around 6:30 a.m. Officers said a Land Rover driven by a man veered into the opposite "
                       "lane, slamming into a Nissan. The driver of the Nissan, who has not yet been identified, was declared "
                       "dead at the scene. The Land Rover driver has also not yet been identified. Officers said he was taken to "
                       "a hospital for treatment of an injured leg.")
    st.category = "crime"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == (
        "A man is facing a murder charge after a deadly head-on crash in Fort Worth Sunday morning. Fort Worth Police said the "
        "crash occurred in the 4900 block of Blue Mound Road around 6:30 a.m.\n\nOfficers said a Land Rover driven by a man "
        "veered into the opposite lane, slamming into a Nissan. The driver of the Nissan, who has not yet been identified, was "
        "declared dead at the scene."), copy.caption
    # other leads of the kind go the same way
    assert _sentences("The victim's name has not been released. Police said the shooting happened near Hemphill Street.") == \
        ["Police said the shooting happened near Hemphill Street."]
    assert _sentences("As of press time, the victims have not been named. Two people were hurt in a shooting in east Fort Worth.") \
        == ["Two people were hurt in a shooting in east Fort Worth."]
    # after the news, the note stays; and a lead that tells something else stays
    assert _sentences("A woman died in a crash on I-30 on Sunday, police said. She has not been identified as of publication.") \
        == ["A woman died in a crash on I-30 on Sunday, police said.", "She has not been identified as of publication."]
    assert _sentences("The suspect has not been arrested. Police are looking for a gray sedan seen leaving the scene.") == \
        ["The suspect has not been arrested.", "Police are looking for a gray sedan seen leaving the scene."]


ICE_HUNGER_STRIKES = (
    "Immigrants at Texas detention centers have reported hunger strikes over poor medical care, unsanitary conditions and "
    "food. ICE denies the protests. Immigrants in detention centers across Texas are on a hunger strike, protesting what they "
    "say are inhumane conditions that include poor medical care , unsanitary dorms, rotting food and dirty water, according "
    "to advocates and letters written by the detainees. People at the South Texas ICE Processing Center in Pearsall wrote "
    "letters to news outlets and Democratic elected officials describing worms in the food and mold in the showers. Advocates "
    "say other detainees at the El Paso Processing Center , the Montgomery Processing Center in Conroe and the T. Don Hutto "
    "Detention Center in Taylor have also participated in hunger strikes.")


def test_render_883_a_shower_stall_is_not_weather_and_a_short_denial_stays_with_its_claim(settings):
    """Dec 15, render 883: the Texas Tribune's "Detainees report hunger strikes at four Texas ICE facilities over living
    conditions" was filed as weather for "mold in the showers", its only keyword, and its caption dropped the dek's second
    sentence, "ICE denies the protests.", under the six-word floor: it told the detainees' side alone. The 7:18 post went out
    as politics with the denial, mended by hand."""
    from ftworthtv.filters import _NOT_WEATHER_RE, infer_category
    from ftworthtv.writer import write_copy
    now = datetime(2026, 12, 15, 12, 15, tzinfo=timezone.utc)
    st = Story(id="e0d7c51d9269ff33", source="The Texas Tribune", source_kind="rss",
               url="https://feeds.texastribune.org/link/16799/17570264/hunger-strikes-texas-ice-facilities-immigrants-detainee",
               published=datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc),
               title="Detainees report hunger strikes at four Texas ICE facilities over living conditions",
               summary=ICE_HUNGER_STRIKES, extra={"scope": "texas"})
    assert infer_category(st) == "politics"
    st.category = "politics"
    copy, _ = write_copy(st, settings, now, force_template=True)
    assert copy.caption == (
        "Immigrants at Texas detention centers have reported hunger strikes over poor medical care, unsanitary conditions and "
        "food. ICE denies the protests.\n\nPeople at the South Texas ICE Processing Center in Pearsall wrote letters to news "
        "outlets and Democratic elected officials describing worms in the food and mold in the showers."), copy.caption
    # a bathroom's shower is not a rain shower; a forecast's showers still are
    for text in ("mold in the showers", "inmates were locked inside the shower", "a broken shower stall",
                 "a baby shower at the library"):
        assert _NOT_WEATHER_RE.search(text), text
    for text in ("scattered showers and storms Tuesday", "a break in the showers by noon", "showers head east this afternoon",
                 "a lull in the showers"):
        assert not _NOT_WEATHER_RE.search(text), text
    rain = Story(id="w1", source="NBC 5 Dallas-Fort Worth", source_kind="rss", url="https://example.com/w", published=now,
                 title="Scattered showers and storms move through North Texas Tuesday",
                 summary="Showers and a few storms are expected in Fort Worth through the afternoon.")
    assert infer_category(rain) == "weather"
    # the denial goes with the claim it answers; a short line that denies nothing still goes
    assert _sentences("Parents say the district ignored repeated complaints about the bus route. The district denies the claims.") \
        == ["Parents say the district ignored repeated complaints about the bus route.", "The district denies the claims."]
    assert _sentences("Parents say the district ignored repeated complaints about the bus route. It was raining.") \
        == ["Parents say the district ignored repeated complaints about the bus route."]
    # a denial with nothing kept before it never opens a caption
    assert _sentences("The district denies the claims. Buses will run on the usual routes after the winter break.") \
        == ["Buses will run on the usual routes after the winter break."]


def test_render_887_a_story_with_no_search_phrase_gets_no_beat_search(settings, now, tmp_path, monkeypatch):
    """Dec 15, render 887: WFAA's "As Texas defies federal hemp-THC ban, another North Texas city is working to regulate the
    shops that sell the products" was drafted with no search phrase (the writer gives a shop or building story none rather
    than the skyline), and the beat search ran "commons:" with nothing after it: Commons answered with a young dragonfly in
    Mannheim. No phrase is no search: the library or no picture."""
    import ftworthtv.images as images
    from PIL import Image
    from ftworthtv.images.providers import PhotoCandidate
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    still = tmp_path / "dragonfly.jpg"
    Image.new("RGB", (1200, 800), (90, 120, 60)).save(still)
    dragonfly = PhotoCandidate(id="commons-49859205", url="https://upload.wikimedia.org/dragonfly.jpg",
                               credit="Photo: Andreas Eichler via Wikimedia Commons (CC BY-SA 4.0)", license="wikimedia-cc",
                               provider="wikimedia", title="File:2016.06.10.-04-Kirschgartshaeuser Schlaege Mannheim--Plattbauch-junges Maennchen.jpg",
                               source_url="https://commons.wikimedia.org/wiki/File:2016.06.10.-04-Kirschgartshaeuser_Schlaege_Mannheim--Plattbauch-junges_Maennchen.jpg",
                               width=1200, height=800)
    calls = []

    def fake_find(queries, *a, **k):
        calls.append(list(queries) if not isinstance(queries, str) else [queries])
        return dragonfly
    monkeypatch.setattr(images, "find_photo", fake_find)
    monkeypatch.setattr(images, "_download", lambda url, dest, headers=None: still)
    settings.offline = False
    title = ("As Texas defies federal hemp-THC ban, another North Texas city is working to regulate the shops that sell the "
             "products")
    story = Story(id="wfaa-hemp", source="WFAA", source_kind="rss", title=title,
                  summary='One McKinney City Council member told WFAA he thinks shops that sell THC "detract from our quality of life."',
                  url="https://www.wfaa.com/article/news/local/collin-county/as-texas-defies-federal-hemp-thc-ban/287-1d5c5313",
                  published=now - timedelta(minutes=30), category_hint="politics", extra={"scope": "dfw"})
    story.category = "politics"
    copy, writer = write_copy(story, settings, now)
    copy.image_query = ""                       # what the writer gave it (writer.topic_image_query: a shop story, no skyline)
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    searched = [q if isinstance(q, str) else q[0] for qs in calls for q in qs]
    assert not any(str(q).strip().lower() in ("commons:", "fresh:", "category:", "") for q in searched), searched
    assert asset.photo_id != "commons-49859205" and asset.subject != "beat:", asset


def test_render_888_a_small_citys_arrest_told_again_two_days_later_is_the_arrest_we_posted(settings):
    """Dec 15, render 888: WFAA's Monday "Suspect arrested after 2 people shot Friday in White Settlement", held a day by the
    crime cap, was drafted for 11:53 am Tuesday as a crime text card. NBC 5's "Man arrested for assault in connection to White
    Settlement double shooting" ("Police arrested a 19-year-old the next morning") went out Sunday at 8:35 am, 48 hours and 7
    minutes before the run: the same-news window had just closed, and the small-city match reads any arrest as news."""
    from datetime import datetime, timezone
    from ftworthtv.filters import same_small_city_arrest
    from ftworthtv.models import Story
    from ftworthtv.pipeline import run
    from ftworthtv.state import State
    posted = "Man arrested for assault in connection to White Settlement double shooting"
    wfaa = "Suspect arrested after 2 people shot Friday in White Settlement"
    lead = "Police said a third victim was shot at, but did not sustain injuries."
    assert same_small_city_arrest(wfaa, lead, posted)
    assert same_small_city_arrest("Teen in custody after Benbrook stabbing, police say", "", "Benbrook police arrest teen in stabbing")
    # a second suspect, a court date, a death, other victims, another city or no arrest at all is other news
    for later in ("Second suspect arrested in White Settlement double shooting",
                  "Man indicted in White Settlement double shooting",
                  "Man charged with murder after White Settlement shooting victim dies",
                  "Suspect arrested after 3 people shot in White Settlement",
                  "Suspect arrested after 2 people shot Friday in Benbrook",
                  "Two people shot Friday in White Settlement, officials say"):
        assert not same_small_city_arrest(later, "", posted), later
    assert not same_small_city_arrest("Suspect arrested after 2 people shot in Fort Worth", "",
                                      "Man arrested in connection to Fort Worth double shooting")      # a big city: many shootings
    # end to end: the run 48 hours and 7 minutes after NBC 5's post skips WFAA's story as the arrest already posted
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["93b3b8fc18e3fc1f"] = {"at": "2026-12-13T08:35:00-06:00", "category": "crime", "scope": "local",
                                                "kind": "rss", "source": "NBC 5 DFW", "title": posted,
                                                "url": "https://www.nbcdfw.com/news/local/man-arrested-assault-white-settlement-double-shooting/4117953/"}
    state.save()
    now = datetime(2026, 12, 15, 14, 42, tzinfo=timezone.utc)
    story = Story(id="82b2db337068b918", source="WFAA", source_kind="rss", title=wfaa, summary=lead,
                  url="https://www.wfaa.com/article/news/local/tarrant-county/two-people-shot-friday-white-settlement/287-0a4399a8",
                  published=datetime(2026, 12, 15, 12, 44, tzinfo=timezone.utc))
    report = run(settings, now=now, stories=[story], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "82b2db337068b918" and r.startswith("same news already posted: Man arrested for assault")
               for s, r in report.skipped), report.skipped


def test_render_889_another_dfw_districts_school_closures_are_its_government(settings):
    """Dec 15, render 889: NBC 5's "Cedar Hill ISD to close three schools amid declining enrollment, budget shortfall" (the board's
    vote to merge Coleman Middle School, Highlands Elementary and Lake Ridge Elementary into other campuses in 2027-28) was
    drafted for 11:28 am as Texas community news with a school bus: "the latest North Texas school district" in its lead scored it
    as Texas news, and the headline named the district, not its board. Another DFW city's school district closing or merging its
    schools, balancing its budget or choosing a superintendent is that district's government; ours and the region's stay."""
    from ftworthtv.filters import another_dfw_citys_government, filter_stories
    from ftworthtv.state import State
    now = datetime(2026, 12, 15, 15, 12, tzinfo=timezone.utc)                     # Tuesday, 9:12 am Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    title = "Cedar Hill ISD to close three schools amid declining enrollment, budget shortfall"
    lead = ("The board approved consolidating one middle school and two elementaries starting in 2027-28 as the district faces a "
            "budget shortfall. Cedar Hill ISD is the latest North Texas school district to approve school closures as it grapples "
            "with declining enrollment and budget challenges. The Cedar Hill ISD Board of Trustees voted to consolidate one middle "
            "school and two elementary schools beginning with the 2027-28 school year. Coleman Middle School, Highlands Elementary "
            "School and Lake Ridge Elementary School will merge with other campuses.")
    s = Story(id="d76ce449dbbff241", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead,
              published=datetime(2026, 12, 15, 14, 35, 47, tzinfo=timezone.utc),
              url="https://www.nbcdfw.com/news/local/cedar-hill-isd-to-close-three-schools-amid-declining-enrollment-budget-"
                  "shortfall/4118524/",
              extra={"feed_title": "NBC 5 Dallas-Fort Worth", "national": False, "feed_tags": ["post"], "scope": "texas"})
    kept, dropped = filter_stories([s], settings, State(settings.state_path), now)
    assert not kept and any(x is s and r == "another city's government" for x, r in dropped), (kept, dropped)
    for t in (title, "Dallas ISD votes to close six campuses next school year", "Three Cedar Hill ISD schools to close next year",
              "DeSoto ISD names Elna Davis as superintendent amid projected $21M budget deficit",
              "Irving ISD eyes 10 school closures amid enrollment decline, funding losses"):
        assert another_dfw_citys_government(t) and another_dfw_citys_government(t, metroplex_only=True), t
    # our districts, the region's story, and another district's crime or classroom news are not its board's business
    for t in ("Fort Worth ISD to close 18 schools amid declining enrollment",
              "Arlington ISD committee to decide on final recommendations for closing campuses",
              "Irving ISD and Arlington ISD considering major changes", "Grand Prairie ISD to close two elementary schools",
              "North Texas districts including Dallas ISD weigh school closures",
              "Dallas ISD officer uninjured after shooting, police investigating, officials say",
              "McKinney ISD substitute teacher arrested on child endangerment, drug charges",
              "Dallas ISD student killed in close-range shooting near campus"):
        assert not another_dfw_citys_government(t, metroplex_only=True), t


def test_render_890_a_file_naming_the_subject_inside_a_place_name_is_the_place(settings, monkeypatch):
    """Dec 15, render 890: CultureMap's "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth" searched "Frida
    Kahlo" and drew Commons' "Cáctus en Museo Casa Estudio Diego Rivera y Frida Kahlo.jpg" (two cacti dressed in a hat, a
    bandana and a flower crown at the Mexico City museum): the file named her only at the end of the museum's name."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import named_for_place
    title = "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth"
    story = (f"{title} Iconic Mexican artist Frida Kahlo has been the subject of movies, opera, and now, a full-scale ballet. "
             "Texas Ballet Theater will present the Texas premiere of Frida in spring 2028.")
    cactus_name = "C%C3%A1ctus_en_Museo_Casa_Estudio_Diego_Rivera_y_Frida_Kahlo.jpg"
    cactus_titled = cactus_name.lower().replace("_", " ") + " cáctus en museo casa estudio diego rivera y frida kahlo"
    assert named_for_place(cactus_titled, "frida kahlo", story)
    for place in ("museo frida kahlo coyoacán jpg", "calle frida kahlo, ciudad de méxico", "rue frida kahlo à paris",
                  "parque frida kahlo 2019", "aeropuerto internacional de dallas-fort worth"):
        subject = "fort worth" if "dallas" in place else "frida kahlo"
        assert named_for_place(place, subject, story), place
    # a picture of her, or one that names her before or apart from the place, keeps its subject
    for keep in ("frida kahlo, by guillermo kahlo 1932", "frida kahlo y diego rivera en la casa azul",
                 "frida kahlo en el museo de arte moderno", "teatro de la ciudad - frida kahlo", "frida kahlo museum",
                 "cáctus en museo casa estudio diego rivera y frida kahlo (frida kahlo portrait)", "centro de fort worth, texas"):
        subject = "fort worth" if "fort worth" in keep else "frida kahlo"
        assert not named_for_place(keep, subject, story), keep
    # the place the story is about keeps its picture
    assert not named_for_place(cactus_titled, "frida kahlo",
                               "The Museo Casa Estudio Diego Rivera y Frida Kahlo lends its garden to a Fort Worth exhibit")

    def cand(i, name):
        return providers.PhotoCandidate(id=f"commons-{i}", url=f"https://x/{i}.jpg", credit="c", license="wikimedia-cc",
                                        provider="wikimedia", title=name.replace("_", " ").rsplit(".", 1)[0],
                                        source_url=f"https://commons.wikimedia.org/wiki/File:{name}")
    cactus = cand(203959380, "Cáctus_en_Museo_Casa_Estudio_Diego_Rivera_y_Frida_Kahlo.jpg")
    portrait = cand(2, "Frida_Kahlo,_by_Guillermo_Kahlo.jpg")
    query = [("Frida Kahlo", (), ("frida kahlo",))]
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[cactus, portrait]]))
    assert providers.find_photo(query, settings, fallback=False, story_text=story, headline=title) is portrait
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[cactus]]))
    assert providers.find_photo(query, settings, fallback=False, story_text=story, headline=title) is None


def test_render_891_a_picture_the_source_names_a_rendering_is_credited_as_one(settings, now, tmp_path, monkeypatch):
    """Dec 15, render 891: the City of Arlington's "City to Dedicate 'Touched by Time' Sculpture Downtown on Dec. 18, 2026"
    carried the city's April design image, "articles-touched-by-time-rendering.jpg" (the plaza photographed with the glass
    column drawn in, its sundial lettering garbled), and the first comment credited it "Photo: City of Arlington". It went out
    credited by hand as "Rendering: City of Arlington"."""
    from PIL import Image
    from ftworthtv import images
    from ftworthtv.images import quote_footer, rendering_credit
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    base = "https://www.arlingtontx.gov/files/assets/city/v/1/news/2026/"
    story = Story(id="d81a6ef7a93a246f", source="City of Arlington", source_kind="rss",
                  title="City to Dedicate 'Touched by Time' Sculpture Downtown on Dec. 18, 2026",
                  summary="A community ribbon-cutting ceremony for glass sculpture is set for 10 a.m. on the lawn of Levitt Pavilion "
                          "Arlington, 100 W. Abram St.",
                  url="https://www.arlingtontx.gov/News-Articles/2026/December/City-to-Dedicate-Touched-by-Time-Sculpture-Downtown-on-"
                      "Dec.-18-2026",
                  published=now, image_url=base + "april/articles-touched-by-time-rendering.jpg", image_credit="Photo: City of Arlington",
                  image_license="official", image_policy="source_image", official=True, always_relevant=True,
                  category_hint="community", extra={"scope": "local"})
    picture = tmp_path / "rendering.jpg"
    Image.new("RGB", (1187, 791), (120, 150, 170)).save(picture)
    downloads = []
    monkeypatch.setattr(images, "_download", lambda url, dest, headers=None: downloads.append(url) or picture)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    settings.offline = False
    copy, writer = write_copy(story, settings, now)
    draft = PostDraft(story=story, copy=copy, writer=writer)
    draft.image = images.plan_image(draft, settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert draft.image.provider == "source" and downloads == [story.image_url], (draft.image, downloads)
    assert draft.image.credit == "Rendering: City of Arlington"
    comment = draft.first_comment_text()
    assert "\nRendering: City of Arlington" in comment and "Photo:" not in comment, comment
    assert quote_footer(story, draft.image.credit) is None       # the source's own rendering, like its photos, has no card footer
    # the file names that say a design ...
    for name in ("articles-touched-by-time-rendering.jpg", "PlazaRendering_2.png", "new-library-renderings.jpg",
                 "Artist%20Rendering%20-%20Rec%20Center.jpg", "stadium_render_final.jpg", "ARTISTS-IMPRESSION-bridge.jpg",
                 "artist-conception-park.png", "hall-rendered-view.jpg"):
        story.image_url = base + name
        assert rendering_credit(story, "Photo: City of Arlington") == "Rendering: City of Arlington", name
    # ... and the ones that are photographs keep their credit
    for name in ("articles-touched-by-time-dedication.jpg", "surrender-ceremony.jpg", "rendezvous-at-the-plaza.jpg",
                 "lawn-at-levitt-pavilion.jpg", None):
        story.image_url = base + name if name else None
        assert rendering_credit(story, "Photo: City of Arlington") == "Photo: City of Arlington", name
    # a credit that is no photo's is left alone, and a stock photo still gets its footer
    story.image_url = base + "articles-touched-by-time-rendering.jpg"
    assert rendering_credit(story, "Radar: NWS Fort Worth (public domain)") == "Radar: NWS Fort Worth (public domain)"
    assert quote_footer(story, "Photo: Jane Doe via Pexels") == "Photo: Jane Doe via Pexels"


def _render_895_files():
    from ftworthtv.images.providers import PhotoCandidate

    def cand(i, name, alt="", places="", where=None, taken=""):
        return PhotoCandidate(id=f"commons-{i}", url=f"https://x/{i}.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                              title=name.replace("_", " ").rsplit(".", 1)[0], source_url=f"https://commons.wikimedia.org/wiki/File:{name}",
                              alt=alt, places=places, where=where, taken=taken)
    # the two files' own Commons records, as the search read them
    waterton = cand(175205897, "Lockheed_Martin_Waterton_Campus.jpg",
                    alt="Lockheed Martin Waterton Campus outside of Denver, Colorado, U.S.",
                    places="Buildings in Jefferson County, Colorado|Self-published work|Files with coordinates missing SDC location of "
                           "creation|Images taken by Sdkb|September 2025 in Colorado|Lockheed Martin - Waterton Canyon Campus",
                    where=(39.486458, -105.090236), taken="2025-09-15")
    calavera = cand(154191096, "Calavera_of_Frida_Kahlo.jpg", alt="Calavera of Frida Kahlo, Day of the Dead in Mexico",
                    places="Day of the Dead|Alfeñiques|Self-published work|Information field template with formatting",
                    taken="2024-10-22")
    return waterton, calavera, cand


def test_render_895_a_companys_campus_in_another_state_is_not_its_building_here(settings, monkeypatch):
    """Dec 15, render 895: NBC 5's "Lockheed Martin signs one of largest office leases in US at former American Airlines HQ" (a
    730,000-square-foot building at 4333 Amon Carter Blvd. in Fort Worth) was drafted with Commons' "Lockheed Martin Waterton
    Campus", the company's campus outside Denver, Colorado. It was skipped by hand."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import abroad_matters, facility_elsewhere, find_photo
    waterton, _, cand = _render_895_files()
    title = "Lockheed Martin signs one of largest office leases in US at former American Airlines HQ"
    story = (f"{title} Lockheed Martin signed a more-than-eight-year lease for a 730,000-square-foot building at the former "
             "American Airlines headquarters at 4333 Amon Carter Blvd. in Fort Worth. The building will serve as additional office "
             "space as part of Lockheed's efforts to expand munition production in Grand Prairie.")
    assert facility_elsewhere(waterton, story)
    # the company's buildings here, its planes anywhere, a chain's store elsewhere and a plant elsewhere in Texas keep their pictures
    plant = cand(1, "Lockheed_Martin_Aeronautics_plant_Fort_Worth.jpg", alt="Air Force Plant 4, Fort Worth, Texas, U.S.",
                 places="Air Force Plant 4|Buildings in Fort Worth, Texas|Lockheed Martin")
    jet = cand(2, "F-35A_Lightning_II_Lockheed_Martin_at_Luke_AFB.jpg", alt="An F-35A over Luke Air Force Base, Arizona",
               places="Lockheed Martin F-35A Lightning II|Luke Air Force Base|Aircraft in Arizona")
    store = cand(3, "Trader_Joe's_store_Hollywood_Boulevard.jpg", alt="Trader Joe's in Los Angeles, California",
                 places="Trader Joe's stores in California")
    austin = cand(4, "Samsung_Austin_Semiconductor_plant.jpg", alt="Samsung's chip plant in Austin, Texas",
                  places="Buildings in Austin, Texas")
    for keep in (plant, jet, store, austin):
        assert not facility_elsewhere(keep, story), keep.title
    # a story that names the other state keeps that state's campus
    assert not facility_elsewhere(waterton, "Lockheed Martin moves 300 jobs from its Colorado campus to Fort Worth")
    # "Lockheed Martin" reads like a person's name, so the scene-abroad check never ran: the building check holds for any search
    query = [("Lockheed Martin", (), ("lockheed martin",))]
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[waterton, plant]]))
    assert find_photo(query, settings, fallback=False, story_text=story, headline=title,
                      at_home=abroad_matters("entity:lockheed martin", "local"), home_story=True) is plant
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[waterton]]))
    assert find_photo(query, settings, fallback=False, story_text=story, headline=title, home_story=True) is None
    # a national story is not set here
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[waterton]]))
    assert find_photo(query, settings, fallback=False, story_text=story, headline=title) is waterton


def test_render_895_a_calavera_dressed_as_frida_kahlo_is_not_kahlo(settings, monkeypatch):
    """Dec 15, render 895: CultureMap's "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth" was drafted with
    Commons' "Calavera of Frida Kahlo", a Day of the Dead skeleton figure dressed as her, filed among the "Alfeñiques" (sugar
    figures). It was skipped by hand."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import find_photo, likeness_photo
    _, calavera, cand = _render_895_files()
    title = "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth"
    story = (f"{title} Iconic Mexican artist Frida Kahlo has been the subject of movies, opera, and now, a full-scale ballet. "
             "Texas Ballet Theater will present the Texas premiere of Frida in spring 2028.")
    assert likeness_photo(calavera, "Frida Kahlo", story) and likeness_photo(calavera, "fresh:Frida Kahlo", story)
    # a likeness that only its description or its categories name counts too
    sugar = cand(5, "Frida_Kahlo_Toluca_2019.jpg", alt="Frida Kahlo de azúcar en la Feria del Alfeñique, Toluca",
                 places="Feria del Alfeñique|Sugar skulls")
    wax = cand(6, "Frida_Kahlo_at_Madame_Tussauds.jpg", alt="Wax figure of Frida Kahlo", places="Wax figures in Madame Tussauds")
    look = cand(7, "Elvis_on_Main_Street.jpg", alt="An Elvis impersonator on Main Street", places="Elvis impersonators")
    for other, who in ((sugar, "Frida Kahlo"), (wax, "Frida Kahlo"), (look, "Elvis Presley")):
        assert likeness_photo(other, who, f"{who} documentary premieres in Fort Worth"), other.title
    # her photographs keep their place, and so does a story about a likeness
    portrait = cand(8, "Frida_Kahlo,_by_Guillermo_Kahlo.jpg", alt="Frida Kahlo, photographed by her father",
                    places="Frida Kahlo|Photographs by Guillermo Kahlo")
    assert not likeness_photo(portrait, "Frida Kahlo", story)
    assert not likeness_photo(calavera, "Frida Kahlo", "Fort Worth bakery's sugar skulls of Frida Kahlo sell out for Día de Muertos")
    # a search for a thing is not asked (a parade's catrinas are the parade), and a doll store's story keeps its dolls
    parade = cand(9, "Catrinas_at_the_Dia_de_los_Muertos_parade.jpg", alt="Catrinas at the Día de los Muertos parade",
                  places="Day of the Dead in Texas")
    assert not likeness_photo(parade, "Día de los Muertos parade", "Día de los Muertos parade returns to Fort Worth")
    assert not likeness_photo(cand(10, "American_Girl_dolls.jpg"), "American Girl", "American Girl's doll store opens at NorthPark")
    # an award's statuette is the award (a statuette of a person is the entity search's "statue" avoid word, render 614)
    trophy = cand(12, "Golden_Globe_Awards_statuette.jpg", alt="Golden Globe statuette")
    assert not likeness_photo(trophy, "Golden Globe", "Taylor Swift Nominated for a Golden Globe")
    query = [("Frida Kahlo", (), ("frida kahlo",))]
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[calavera, portrait]]))
    assert find_photo(query, settings, fallback=False, story_text=story, headline=title) is portrait
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[calavera]]))
    assert find_photo(query, settings, fallback=False, story_text=story, headline=title) is None
    # a beat search stands in for the story, and a Día de Muertos altar's calaveras are that beat
    altar = cand(11, "Calaveras_on_a_Dia_de_Muertos_altar.jpg", alt="Sugar calaveras on an altar", places="Day of the Dead altars")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[altar]]))
    assert find_photo(["Dia de Muertos"], settings, fallback=False, story_text="Dia de Muertos festival returns to Fort Worth",
                      headline="Dia de Muertos festival returns to Fort Worth", stand_in=True) is altar
    # and the holiday's own name, which reads like a person's, is not a person
    assert not likeness_photo(altar, "Dia de Muertos", "Dia de Muertos festival returns to Fort Worth")
    assert find_photo(["Dia de Muertos"], settings, fallback=False, story_text="Dia de Muertos festival returns to Fort Worth",
                      headline="Dia de Muertos festival returns to Fort Worth") is altar


def test_render_896_an_airliner_seen_from_a_highway_is_a_speck_not_the_airline(settings, monkeypatch):
    """Dec 15, render 896: WFAA's "Southwest ranks last for on-time arrivals, American Airlines tops October complaint list in DOT
    report" was drafted with Commons' "American Airlines A320 landing at DCA", described "seen from I-395 in Washington, DC" and
    filed under "14th Street bridges": a speck of a plane in the sky over a highway bridge. It was skipped by hand (render 685
    had drafted the same file for an American Airlines landing at DFW)."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import PhotoCandidate, aircraft_from_road, find_photo

    def cand(n, name, alt="", places=""):
        return PhotoCandidate(id=f"commons-{n}", url=f"https://x/{n}.jpg", credit="Photo: A via Wikimedia Commons (CC BY-SA 4.0)",
                              license="wikimedia-cc", provider="wikimedia", alt=alt, places=places,
                              source_url=f"https://commons.wikimedia.org/wiki/File:{name}", title="File:" + name.replace("_", " "))

    title = "Southwest ranks last for on-time arrivals, American Airlines tops October complaint list in DOT report"
    story = (f"{title} Planning holiday travel? October's report highlights delays, baggage problems and customer complaints "
             "involving two major North Texas carriers and local airports.")
    dca = cand(1, "American_Airlines_A320_landing_at_DCA.jpg",
               alt="American Airlines A320 landing at DCA seen from I-395 in Washington, DC.",
               places="American Airlines|14th Street bridges|Self-published work|Airbus A320 in the United States|Uploads by DiscoA340")
    assert aircraft_from_road(dca, story)
    # its description alone, or its categories alone, are enough ("carriers" in the story is not a car)
    assert aircraft_from_road(cand(2, "AA_A321_approach.jpg", alt="An American Airlines A321 on approach, photographed from a car window"),
                              story)
    assert aircraft_from_road(cand(3, "Southwest_737_over_Dallas.jpg", alt="Southwest Airlines Boeing 737",
                                   places="Southwest Airlines|Interstate 35E in Texas"), story)
    # a spotter's photo, a plane at its gate's jet bridge and a view from a spotters' park keep their place
    spotter = cand(4, "American_Airlines_N101NN_landing_at_DFW.jpg", alt="American Airlines Airbus A321 N101NN landing at DFW",
                   places="American Airlines|Aircraft landing at Dallas/Fort Worth International Airport")
    gate = cand(5, "AA_777_at_gate_D30.jpg", alt="American Airlines 777 at gate D30",
                places="Jet bridges at Dallas/Fort Worth International Airport")
    park = cand(6, "AA_A320_from_Gravelly_Point.jpg", alt="An American Airlines A320 seen from Gravelly Point")
    for ok in (spotter, gate, park):
        assert not aircraft_from_road(ok, story), ok.title
    # a story about the road keeps the road's picture, and a skyline seen from a highway is no airliner
    assert not aircraft_from_road(dca, "I-395 lanes close near the 14th Street bridges as I-395 traffic backs up")
    assert not aircraft_from_road(cand(7, "Fort_Worth_skyline_from_I-30.jpg", alt="Fort Worth skyline seen from I-30"), story)
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[dca, spotter]]))
    assert find_photo("American Airlines", settings, fallback=False, story_text=story, headline=title) is spotter
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[dca]]))
    assert find_photo("American Airlines", settings, fallback=False, story_text=story, headline=title) is None


def test_render_899_a_country_in_an_awards_race_is_its_film_not_its_memorials(settings, monkeypatch):
    """Dec 15, render 899: The Hollywood Reporter's "Oscars 2027: Rwanda, Philippines Earn First-Ever International Feature
    Shortlist Spots" (national, culture) was drafted for 3:13 pm with Commons' "Stèle à la mémoire des victimes du génocide des
    Tutsi au Rwanda" (Rémih, CC BY-SA 4.0), found by searching "Rwanda": a stone plaque in Paris's Père-Lachaise cemetery. It
    was skipped by hand. In an awards race a country is its film (Ben'Imana), and a memorial titled in French is a memorial."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import PhotoCandidate, find_photo
    from ftworthtv.images.subject import awards_entry, plan_subject, provider_queries

    title = "Oscars 2027: Rwanda, Philippines Earn First-Ever International Feature Shortlist Spots"
    body = ("The pool of contenders has been narrowed from 104 to 15, including some countries' debuts on the shortlist. The list "
            "of best international feature film Oscar contenders for the 99th Academy Awards has been narrowed from 104 to 15, and "
            "there are countries that can celebrate their first-ever inclusion in the shortlist , unveiled on Tuesday. Among them "
            "is one country that submitted an entry for the international feature category for the first time, namely Rwanda, "
            "which is represented by Ben’Imana , Marie-Clementine Dusabejambo’s debut feature.")
    plan = plan_subject(title, body, "culture")
    assert "Rwanda" not in plan.entities and not plan.search_names and plan.mode == "institution", plan
    assert provider_queries(plan, title, "culture", people_allowed=True) == []
    # other races: the country is its film, its show or its contestant
    assert awards_entry("Brazil", "Golden Globes: Brazil's 'The Secret Agent' nominated for best foreign-language film")
    assert awards_entry("Sweden", "Eurovision 2027: Sweden wins again")
    assert awards_entry("the Philippines", "Miss Universe 2026: the Philippines finishes runner-up")
    assert awards_entry("Rwanda", title) and awards_entry("Philippines", title)
    # whoever else the race names is still searched, and outside a race a country is still a country
    assert not awards_entry("Fátima Bosch", "Miss Universe 2026: Philippines finishes runner-up as Fátima Bosch wins")
    assert not awards_entry("Golden Globes", "Golden Globes: Nominations List (Updating Live)")
    visit = "Rwanda's president to visit Texas next month"
    assert not awards_entry("Rwanda", visit)
    assert plan_subject(visit, "", "politics").search_names == ["Rwanda"]

    # the stele itself, for a search that is about Rwanda but not about a memorial
    def cand(n, name, alt=""):
        return PhotoCandidate(id=f"commons-{n}", url=f"https://x/{n}.jpg", credit="Photo: A via Wikimedia Commons (CC BY-SA 4.0)",
                              license="wikimedia-cc", provider="wikimedia", alt=alt,
                              source_url=f"https://commons.wikimedia.org/wiki/File:{name}", title="File:" + name.replace("_", " "))

    stele = cand(204660356, "Stèle_à_la_mémoire_des_victimes_du_génocide_des_Tutsi_au_Rwanda.jpg",
                 alt="La stèle à la mémoire des victimes du génocide des Tutsi au Rwanda, Paris, France")
    hills = cand(2, "Rwanda_hills_near_Musanze.jpg", alt="Terraced hills in Rwanda")
    pairs = provider_queries(plan_subject(visit, "", "politics"), visit, "politics")
    queries = [q for q, _ in pairs]
    assert all({"stèle", "stele", "mémorial"} <= set(q[1]) for q in queries)
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[stele, hills]]))
    assert find_photo(queries, settings, fallback=False, story_text=visit, headline=visit) is hills
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[stele]]))
    assert find_photo(queries, settings, fallback=False, story_text=visit, headline=visit) is None
    # the other languages' words, and a headline about a memorial still lets its picture through in any spelling
    for name in ("Denkmal_für_die_ermordeten_Juden_Europas.jpg", "Gedenkstein_Rwanda.jpg", "Mahnmal_Rwanda.jpg",
                 "Mémorial_du_génocide_Rwanda.jpg", "Statua_di_Rwanda.jpg", "Rwanda_stela.jpg"):
        low = name.lower().replace("_", " ")
        assert any(w in low for w in queries[0][1]), name
    stele_story = "Rwanda unveils memorial stele for genocide victims"
    sp = plan_subject(stele_story, "", "community")
    for q, _ in provider_queries(sp, stele_story, "community"):
        assert not {"stèle", "stele", "memorial", "mémorial"} & set(q[1]), q


def test_render_900_put_a_freeze_on_is_not_the_weather():
    """Dec 15, render 900: the City of Arlington's "Put a Freeze on Winter Fire Risks" (home fire safety: space heaters,
    cooking, candles) was filed as weather for "freeze" and drafted under the weather cap. A freeze put on something, and a
    tax, hiring, rent or rate freeze, is a halt; a freeze on a night is still the cold."""
    from ftworthtv.filters import infer_category
    notice = Story(id="6957d4a8c349a80e", source="City of Arlington", source_kind="rss", title="Put a Freeze on Winter Fire Risks",
                   summary="Stay informed with this twice-weekly e-newsletter sent right to your inbox. Home fires occur more in the "
                           "winter than during any other season. As you stay cozy and warm this winter, be fire smart in The American "
                           "Dream City! For more information on how to prevent winter fires, visit the U.S. Fire Administration website .",
                   url="https://www.arlingtontx.gov/News-Articles/2026/December/Put-a-Freeze-on-Winter-Fire-Risks",
                   category_hint="community", official=True)
    assert infer_category(notice) == "community"

    def cat(title, summary=""):
        return infer_category(Story(id=title[:12], source="t", source_kind="rss", title=title, summary=summary, url="u"))
    for halt in ("Tarrant County approves tax freeze for seniors", "Fort Worth ISD puts hiring freeze in place",
                 "Arlington places a freeze on new permits along Cooper Street", "Council lifts the rent freeze for city-owned units"):
        assert cat(halt) != "weather", halt
    for cold in ("Hard freeze warning issued for Tarrant County", "Freeze warning tonight for North Texas",
                 "Forecasters expect a freeze on Tuesday night in Fort Worth", "First freeze of the season arrives",
                 "Protect pipes before hard freeze"):
        assert cat(cold) == "weather", cold


def test_render_900_an_office_lease_is_a_building_not_the_companys_jets(settings, monkeypatch):
    """Dec 15, render 900: NBC 5's "Lockheed Martin signs one of largest office leases in US at former American Airlines HQ",
    retried after render 895, was drafted with Commons' "Kraków 2026 Lockheed Martin F-35 Lightning II (1)" (Januszk57, CC BY-SA
    4.0): three F-35s, specks over an air show on the Vistula. The name says Kraków, which the place check read as no city it
    knows ("kraków" is not "krakow"), and the search for "Lockheed Martin" asked for no building. Skipped, to be retried."""
    from ftworthtv.images import providers
    from ftworthtv.images.providers import find_photo, foreign_place_photo
    from ftworthtv.images.subject import facility_words, plan_subject, provider_queries
    waterton, _, cand = _render_895_files()
    title = "Lockheed Martin signs one of largest office leases in US at former American Airlines HQ"
    story = (f"{title} Lockheed Martin signed a more-than-eight-year lease for a 730,000-square-foot building at the former "
             "American Airlines headquarters at 4333 Amon Carter Blvd. in Fort Worth. The building will serve as additional office "
             "space as part of Lockheed's efforts to expand munition production in Grand Prairie.")
    krakow = cand(193747505, "Kraków_2026_Lockheed_Martin_F-35_Lightning_II_(1).jpg", alt="Kraków 2026 Przelot Lockheed Martin F-35",
                  places="F-35 Lightning II in Poland|Air shows in Kraków|2026 in Kraków", taken="2026-06-21")
    # the place check folds accents on both sides
    name = "kraków 2026 lockheed martin f-35 lightning ii (1).jpg " + krakow.title
    assert foreign_place_photo(name, story)
    assert not foreign_place_photo(name, "Fort Worth's sister city Krakow sends a delegation to the Lockheed Martin plant")
    assert not foreign_place_photo("Krakow Main Square", "A Fort Worth delegation visits Kraków")
    plain_query = [("Lockheed Martin", (), ("lockheed martin",))]
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[krakow]]))
    assert find_photo(plain_query, settings, fallback=False, story_text=story, headline=title, home_story=True) is None

    # an office lease or a headquarters move is a building of the company's
    office = facility_words(title)
    assert office == "headquarters|hq|offices|office building|corporate office|campus|facility|facilities|plant"
    assert facility_words("Lockheed Martin to move into the former American Airlines HQ") == office
    assert facility_words("Charles Schwab moves headquarters to Westlake") == office
    assert facility_words("Walmart distribution center proposal raises concerns among Fort Worth neighbors").startswith("distribution")
    for other in ("Lockheed Martin F-35 makes emergency landing at NAS Fort Worth", "Fort Worth police headquarters evacuated after "
                  "bomb threat", "Man arrested after crash at former Radio Shack HQ"):
        assert facility_words(other) == "", other
    plan = plan_subject(title, story, "business")
    pairs = provider_queries(plan, title, "business", people_allowed=True, city="Fort Worth")
    lockheed = [q for q, label in pairs if label == "entity:lockheed martin"]
    assert lockheed and all(office in q[2] for q in lockheed)
    assert all(office not in q[2] for q, label in pairs if label == "entity:american airlines hq")   # it names the building
    queries = [q for q, _ in pairs]
    jet_here = cand(5, "F-35A_Lightning_II_Lockheed_Martin_at_NAS_Fort_Worth_JRB.jpg", alt="An F-35A at NAS Fort Worth JRB, Texas",
                    places="Lockheed Martin F-35A Lightning II|Naval Air Station Fort Worth Joint Reserve Base")
    plant = cand(1, "Lockheed_Martin_Aeronautics_plant_Fort_Worth.jpg", alt="Air Force Plant 4, Fort Worth, Texas, U.S.",
                 places="Air Force Plant 4|Buildings in Fort Worth, Texas|Lockheed Martin")
    offices = cand(6, "Lockheed_Martin_offices_CentrePort_Fort_Worth.jpg", alt="Lockheed Martin offices at CentrePort, Fort Worth",
                   places="Buildings in Fort Worth, Texas|Lockheed Martin")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[krakow, jet_here, waterton]]))
    assert find_photo(queries, settings, fallback=False, story_text=story, headline=title, home_story=True) is None
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[krakow, jet_here, waterton, offices]]))
    assert find_photo(queries, settings, fallback=False, story_text=story, headline=title, home_story=True) is offices
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[jet_here, plant]]))
    assert find_photo(queries, settings, fallback=False, story_text=story, headline=title, home_story=True) is plant


FRIDA = ("Texas Ballet Theater will honor the iconic Mexican artist with performances at Bass Performance Hall and Winspear Opera "
         "House. Frida Kahlo’s life jumps off the canvases of paintings she created as reflections on her identity. Now, her story "
         "will leap across the stage in an elaborate ballet coming to North Texas. In spring 2028, Texas Ballet Theater will present "
         "“ Frida ,” a dance production inspired by the artistic legacy of the internationally acclaimed Mexican painter. "
         "Choreographed by Colombian dancer Annabelle Lopez Ochoa, the contemporary ballet explores Kahlo’s early years, complex "
         "relationship with artist Diego Rivera and how emotional and painful physical challenges inspired her 20th-century work. "
         "Kahlo, who died in 1954 at age 47, is best known for vibrant self-portraits that explored that pain and also themes of "
         "postcolonalism, gender, class and race in Mexico. She continues…")


def test_render_903_a_curly_quote_takes_no_space_inside(settings, now):
    """Dec 15, render 903: the Fort Worth Report's summary carried the ballet's title as a link, "“ Frida ,”", and the caption
    was drafted "Texas Ballet Theater will present “ Frida,” a dance production"; the session closed it up by hand."""
    from ftworthtv.writer import close_quote_spaces, finalize
    story = Story(id="15e5ee546c9008f2", source="Fort Worth Report", source_kind="rss",
                  title="Frida Kahlo ballet leaps into North Texas in spring 2028", summary=FRIDA,
                  url="https://fortworthreport.org/2026/12/15/frida-kahlo-ballet-leaps-into-north-texas-in-spring-2028/",
                  published=now - timedelta(hours=1), extra={"scope": "local", "social_tag": "@FortWorthReport"})
    copy = finalize(template_copy(story, settings, now), story, settings)
    assert "will present “Frida,” a dance production" in copy.caption
    assert "“ " not in copy.caption and " ”" not in copy.caption
    # render 863 and render 519: a film's title spaced inside its quotes
    assert close_quote_spaces("The cast of “ Avengers: Doomsday ” shared") == "The cast of “Avengers: Doomsday” shared"
    assert close_quote_spaces("may or may not be in “ Avengers: Doomsday.”") == "may or may not be in “Avengers: Doomsday.”"
    # the single quote is left alone: spaced, the feeds use it for a mangled apostrophe, and rock ’n’ roll keeps its spaces
    assert close_quote_spaces("Marvel Studios ‘ Avengers: Doomsday is tracking") == "Marvel Studios ‘ Avengers: Doomsday is tracking"
    assert close_quote_spaces("rock ’n’ roll in the ’90s") == "rock ’n’ roll in the ’90s"
    # quotes already closed up, and a new line after a closing quote, are untouched
    assert close_quote_spaces("He said “no.”\n“Yes,” she said.") == "He said “no.”\n“Yes,” she said."


def test_render_905_one_production_named_twice_is_one_story(settings, now):
    """Dec 15, render 905: the Fort Worth Report's "Frida Kahlo ballet leaps into North Texas in spring 2028" went out at 4:26 pm,
    and CultureMap's "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth" (the same announcement) came back to
    the queue at 5:15 pm: the headlines share only "Frida", "Kahlo" and "ballet", under every other repeat check."""
    from ftworthtv.filters import filter_stories, same_production, same_story
    from ftworthtv.state import State
    fwr = "Frida Kahlo ballet leaps into North Texas in spring 2028"
    cm = "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth"
    assert same_production(cm, fwr) and same_production(fwr, cm)
    assert not same_story(cm, fwr)
    for a, b in (
            # two productions by one company, or one company's season, are two stories
            ("Texas Ballet Theater brings The Nutcracker back to Bass Hall", cm),
            ("Fort Worth Opera announces its 2027 season", "Fort Worth Opera opens Carmen at Bass Hall"),
            # one person in two art forms is two stories
            ("Frida Kahlo exhibit opens at the Kimbell Art Museum", fwr),
            # headlines in title case capitalize every word, so their shared words are no name
            ("Kimbell Exhibit Showcases Impressionist Paintings", "New Exhibit Of Impressionist Paintings Opens At Amon Carter"),
            # one name is not enough
            ("Elvis musical opens in Fort Worth", "Elvis musical extends its Dallas run")):
        assert not same_production(a, b), a
    # end to end: the filter drops CultureMap's version as a repeat of the post that went out
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["15e5ee546c9008f2"] = {"at": (now - timedelta(hours=1)).isoformat(), "category": "culture",
                                                "scope": "local", "kind": "rss", "source": "Fort Worth Report", "title": fwr,
                                                "url": "https://fortworthreport.org/2026/12/15/frida-kahlo-ballet/"}
    state.save()
    story = Story(id="8a7aa154d8b5b24b", source="CultureMap Fort Worth", source_kind="rss", title=cm,
                  summary="Texas Ballet Theater will premiere a new ballet about the life of the painter Frida Kahlo in spring 2028.",
                  url="https://fortworth.culturemap.com/news/arts/texas-ballet-theater-frida-2028/",
                  published=now - timedelta(hours=2))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert not kept, [s.title for s in kept]
    assert reasons["8a7aa154d8b5b24b"].startswith("same story already posted (another outlet or format): Frida Kahlo ballet"), reasons


def test_render_910_a_teen_golfers_death_never_takes_a_football_stadium(settings, now, tmp_path, monkeypatch):
    """Dec 15, render 910: NBC 5's "Golf community mourns sudden loss of gifted teen; 'He was going to be something special
    for sure'" (Ryan Lee, 17, of Plano) names no one in its headline, so its picture was a beat, and the template writer's
    sports beat, "football stadium Texas", found an aerial of Texas Stadium in Irving. The sports beat stands in for nothing
    (like the culture, community, business, events and other beats); a death takes a picture of the one who died or none,
    never a beat or library stand-in; and the outlet's "Hear from coaches and friends ..." points at a clip a card cannot play."""
    import ftworthtv.images as images
    import ftworthtv.images.library as library
    from PIL import Image
    from ftworthtv.images.library import LibraryPhoto
    from ftworthtv.images.providers import PhotoCandidate
    from ftworthtv.images.subject import death_story
    from ftworthtv.models import PostDraft
    from ftworthtv.state import State
    from ftworthtv.writer import DEFAULT_IMAGE_QUERIES, write_copy
    still = tmp_path / "stadium.jpg"
    Image.new("RGB", (1200, 800), (120, 120, 110)).save(still)
    stadium = PhotoCandidate(id="commons-5143900", url="https://upload.wikimedia.org/Texas_Stadium.jpeg",
                             credit="Photo: Allspamme via Wikimedia Commons (CC BY-SA 4.0)", license="wikimedia-cc",
                             provider="wikimedia", title="File:Texas Stadium.jpeg",
                             source_url="https://commons.wikimedia.org/wiki/File:Texas_Stadium.jpeg", width=1200, height=800)
    calls, picked = [], []

    def fake_find(queries, *a, **k):
        calls.append(list(queries) if not isinstance(queries, str) else [queries])
        return stadium

    def fake_pick(root, topics, **k):
        picked.append(list(topics))
        return LibraryPhoto(id="lib-christmas-1", path=still, credit="Photo: library", license="cc-by", source_url="s",
                            topic=topics[0]) if topics else None
    monkeypatch.setattr(images, "find_photo", fake_find)
    monkeypatch.setattr(images, "_download", lambda url, dest, headers=None: still)
    monkeypatch.setattr(library, "pick", fake_pick)
    settings.offline = False
    title = "Golf community mourns sudden loss of gifted teen; “He was going to be something special for sure”"
    summary = ("Ryan Lee, 17, died at his home in Plano. Hear from coaches and friends honoring his kindness, focus, and work "
               "ethic. The Texas junior golf community is mourning the sudden passing of a rising star in the sport. Ryan Lee, 17, "
               "died last week at his home in Plano. The Plano teen is being honored for his skills on the green, and more "
               "importantly, as the kind of friend anyone would want.")
    story = Story(id="39baf5e3e90dcac9", source="NBC 5 DFW", source_kind="rss", title=title, summary=summary,
                  url="https://www.nbcdfw.com/news/local/golf-community-mourns-sudden-loss-of-gifted-teen/4118743/",
                  published=now - timedelta(minutes=50), extra={"scope": "dfw"})
    story.category = "sports"
    copy, writer = write_copy(story, settings, now)
    assert not copy.skip, copy.skip_reason
    assert "Hear from" not in copy.caption and "Ryan Lee, 17" in copy.caption, copy.caption
    assert copy.image_query == DEFAULT_IMAGE_QUERIES["sports"]
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    searched = [q if isinstance(q, str) else q[0] for qs in calls for q in qs]
    assert not any("football stadium" in str(q) for q in searched), searched
    assert asset.photo_id != "commons-5143900" and not str(asset.subject or "").startswith("beat:"), asset

    # a sports story with no subject of its own: the stadium does not stand in either
    calls.clear()
    round_ = Story(id="golf-round", source="NBC 5 DFW", source_kind="rss", title="High school golfer shoots state-record round",
                   summary="The junior shot a 61 at the state championship on Tuesday.", url="https://example.com/golf",
                   published=now - timedelta(minutes=50), extra={"scope": "dfw"})
    round_.category = "sports"
    copy2, writer2 = write_copy(round_, settings, now)
    copy2.image_query = DEFAULT_IMAGE_QUERIES["sports"]
    images.plan_image(PostDraft(story=round_, copy=copy2, writer=writer2), settings, State(tmp_path / "s2.json"), tmp_path / "w2")
    assert not any("football stadium" in str(q if isinstance(q, str) else q[0]) for qs in calls for q in qs), calls

    # a death in another beat takes no beat search and no library stand-in (the holiday lights are not the crossing guard)
    calls.clear()
    picked.clear()
    guard = Story(id="guard", source="NBC 5 DFW", source_kind="rss",
                  title="Fort Worth neighbors mourn beloved crossing guard days before Christmas",
                  summary="Neighbors left flowers and cards at the corner where she worked for 20 years.", url="https://example.com/guard",
                  published=now - timedelta(minutes=50), extra={"scope": "local"})
    guard.category = "community"
    copy3, writer3 = write_copy(guard, settings, now)
    copy3.image_query = "Christmas lights downtown"
    asset3 = images.plan_image(PostDraft(story=guard, copy=copy3, writer=writer3), settings, State(tmp_path / "s3.json"), tmp_path / "w3")
    assert not calls, calls
    assert not any(picked), picked
    assert asset3.photo_id not in ("commons-5143900", "lib-christmas-1"), asset3
    assert death_story(guard.title) and death_story(title) and death_story("Former Fort Worth mayor dies at 98")
    assert not death_story("Fort Worth golfer wins state title") and not death_story("Dry, windy days lead to increased fire danger")


def test_render_911_one_topping_out_told_twice_is_one_story(settings, now):
    """Dec 15, render 911: the Fort Worth Report's "Beaming with pride: UTA West signs final structural piece at new Fort Worth
    campus" went out at 8:26 pm, while CBS News Texas's "UT Arlington celebrates construction milestone at new UTA West campus"
    (the same topping-out ceremony, held back by the community cap) was kept for a second day: the headlines share only "UTA",
    "West" and "campus", and the ceremony check knew neither a topping out nor a name written with an acronym."""
    from ftworthtv.filters import filter_stories, same_ceremony, same_event, same_story
    from ftworthtv.state import State
    fwr = "Beaming with pride: UTA West signs final structural piece at new Fort Worth campus"
    cbs = "UT Arlington celebrates construction milestone at new UTA West campus"
    assert same_ceremony(cbs, fwr) and same_ceremony(fwr, cbs)
    assert not same_story(cbs, fwr) and not same_event(cbs, "", fwr)
    for a, b in (
            # another school's topping out is another ceremony
            ("Tarleton State celebrates topping-out ceremony at its Fort Worth campus", fwr),
            # a campus milestone that is no ceremony
            ("UTA West campus set to open for classes in fall 2028", fwr),
            # temperatures that top out are weather, never a ceremony
            ("Highs topping out near 80 at DFW Airport on Tuesday", "Highs topping out in the 60s at DFW Airport Wednesday"),
            # the ceremonies the check already knew still need one named place
            ("Fort Worth breaks ground on new Northside library", "Fort Worth's Panther Island hosting groundbreaking today")):
        assert not same_ceremony(a, b), a
    # end to end: the next morning, the filter drops CBS's cap-held version as a repeat of the post that went out
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["78ae7f68e0951e73"] = {
        "at": (now - timedelta(hours=10)).isoformat(), "category": "community", "scope": "local", "kind": "rss",
        "source": "Fort Worth Report", "title": fwr,
        "url": "https://fortworthreport.org/2026/12/15/beaming-with-pride-uta-west-signs-final-structural-piece-at-new-fort-worth-campus/"}
    state.defer("12933f3ea4ea80c8", cbs, "daily cap for community reached", now - timedelta(hours=13))
    state.save()
    story = Story(id="12933f3ea4ea80c8", source="CBS News Texas", source_kind="rss", title=cbs,
                  summary="University leaders signed the final beam for the first building at UTA West, the university's new campus "
                          "in far west Fort Worth.",
                  url="https://www.cbsnews.com/texas/news/ut-arlington-uta-west-campus-ceremony-12-15-2026/",
                  published=now - timedelta(hours=15))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert not kept, [s.title for s in kept]
    assert reasons["12933f3ea4ea80c8"].startswith("same story already posted (another outlet or format): Beaming with pride: UTA"), \
        reasons


def test_render_917_a_first_person_headline_is_no_news_and_flock_is_the_camera(settings, now):
    """Dec 16, render 917: The Texas Tribune's "I requested Flock photos of my car to see how closely the cameras are watching.
    Here's what I learned." was drafted as Texas crime news with Commons' "Mixed Flock Longspur Lark Bunting", birds feeding in
    the snow: on the page's card the reporter's "I" and "my car" read as the page's own, and "Flock" (the plate-camera company)
    searched alone found a flock of birds."""
    import re
    from ftworthtv.filters import filter_stories, first_person_headline
    from ftworthtv.images.subject import POLICE_TECH_NAMES, plan_subject, provider_queries
    from ftworthtv.state import State
    title = "I requested Flock photos of my car to see how closely the cameras are watching. Here’s what I learned."
    body = ("The exercise found police agencies differ in their approach to access. It also found some identification errors, "
            "including a black sedan described as a white semi-truck. Flock cameras — an estimated 15,000 of them along roads "
            "across Texas — snap detailed photos of every passing vehicle.")
    assert first_person_headline(title)
    for t in ("I tried Apple’s new indoor security camera", "My favorite albums of 2026",
              "I’m a High School Junior. Today’s Teen Shows Are Terrible",
              "Reporter's test: Here's what I found when I asked for my own records"):
        assert first_person_headline(t), t
    for t in ("I-35W crash closes lanes in north Fort Worth", "I-20 reopens after wreck near Weatherford",
              "'I just want justice': mother of slain Fort Worth teen speaks", "I was terrified, Fort Worth mother says",
              "My Chemical Romance announces Arlington stop", "Fort Worth police set new policies for Flock cameras"):
        assert not first_person_headline(t), t
    # the picture: "Flock" alone must be the company's camera
    plan = plan_subject(title, body, "crime")
    queries = [q for q, label in provider_queries(plan, title, "crime") if label == "entity:flock"]
    assert queries and all(POLICE_TECH_NAMES["flock"] in words for _, _, words in queries), queries

    def found(file_title: str) -> bool:                # read as find_photo reads a file title against the words it requires
        plain = " " + re.sub(r"[\s_\-,.:;()'’\"]+", " ", file_title.lower()).strip() + " "
        _, _, words = queries[0]
        return all(any(f" {alt} " in plain for alt in w.split("|")) for w in words)

    assert not found("Mixed Flock Longspur Lark Bunting.jpg")
    assert not found("Mixed_Flock_Longspur_Lark_Bunting.jpg")
    assert not found("Flock of sheep near Weatherford, Texas.jpg")
    assert found("Flock Safety camera on a pole in Atlanta.jpg")
    assert found("Flock license plate reader, Fort Worth, Texas.jpg")
    # a council story names the company mid-headline too
    council = "Fort Worth City Council votes to end Flock contract"
    cq = [q for q, label in provider_queries(plan_subject(council, "", "politics"), council, "politics") if label == "entity:flock"]
    assert cq and all(POLICE_TECH_NAMES["flock"] in words for _, _, words in cq), cq
    # end to end: the filter drops the reporter's diary before a draft is made
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    story = Story(id="8d9408106b886c2e", source="The Texas Tribune", source_kind="rss", title=title, summary=body,
                  url="https://feeds.texastribune.org/link/16799/17571077/texas-flock-cameras-reporter-requests-images",
                  published=now - timedelta(hours=1))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert not kept and reasons["8d9408106b886c2e"].startswith("a first-person piece"), reasons


def test_render_918_a_critics_roundup_is_the_critics_opinion(settings, now):
    """Dec 16, render 918: Deadline's "‘Avengers: Doomsday’: What The Critics Are Saying About Marvel’s Multiverse Return" was
    drafted as national culture news with a photo of replica Marvel props on a fan-convention table in Bari, Italy, its caption
    the critics' verdict ("they’ll make tough reading for Marvel execs, with multiple outlets panning the comic book flick"). A
    roundup of reviews is the critics' opinion, as one review is, and is dropped with the columns."""
    from ftworthtv.filters import column_label, critics_roundup, filter_stories
    from ftworthtv.state import State
    title = "‘Avengers: Doomsday’: What The Critics Are Saying About Marvel’s Multiverse Return"
    for t in (title, "‘Avengers: Doomsday’ Reviews: Here’s What Critics Are Saying", "The reviews are in for ‘Wicked: For Good’",
              "‘Wicked: For Good’ First Reviews: Critics Call It a Triumph", "Reviews are in for Fort Worth Opera’s new season",
              "What critics are saying about the new ‘Avatar’ movie", "The Hollywood Reporter Critics Pick the Best Films of 2026",
              "‘Avengers: Doomsday’ review roundup", "‘Avengers: Doomsday’ Rotten Tomatoes score revealed"):
        assert critics_roundup(t) and column_label(t), t
    for t in ("New York Film Critics Circle Picks ‘You Can See Everything’ as Best Film of 2026",
              "Critics Choice Awards 2027 Nominations: (Updating Live)",
              "Trump wants to fund his arch with TikTok settlement money. Critics call it illegal",
              "What critics say about Fort Worth's new budget", "What critics say about Fort Worth Stock Show changes",
              "What critics are saying about the DOJ review of Fort Worth police",
              "Arlington ISD performance reviews are in: 3 campuses improve", "Fort Worth ISD campus reviews are in progress",
              "Two killed, two critically injured in late-night two-vehicle crash in south Fort Worth"):
        assert not critics_roundup(t) and not column_label(t), t
    # end to end: the filter drops the roundup before a draft is made
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    body = ("'Avengers: Doomsday' is in U.K cinemas now and from December 18 in the United States. The first Avengers: Doomsday "
            "reviews are in, and they’ll make tough reading for Marvel execs, with multiple outlets panning the comic book flick.")
    story = Story(id="34f37eb4108e5620", source="Deadline", source_kind="rss", title=title, summary=body,
                  url="https://deadline.com/2026/12/avengers-doomsday-what-the-critics-are-saying-marvel-1237251886/",
                  published=now - timedelta(hours=1))
    kept, dropped = filter_stories([story], settings, State(settings.state_path), now)
    reasons = {s.id: r for s, r in dropped}
    assert not kept and reasons["34f37eb4108e5620"] == "a column", reasons


def test_render_919_an_immigration_detention_center_is_not_a_jail():
    """Dec 16, render 919: WFAA's "Formerly detained families sue over alleged bottled water markup at Texas detention center"
    ("the detention center for immigrant families in Texas") was drafted with "Jail cells at the former police headquarters in
    San Diego": an immigration detention center is not a jail, and another city's empty cells stand in for the place the story
    names. It takes a picture of that center or none; a county jail stays the jail, ICE or not."""
    from ftworthtv.images.library import topic_excluded, topics_for
    t = "Formerly detained families sue over alleged bottled water markup at Texas detention center"
    s = ("A new lawsuit alleges that the detention center for immigrant families in Texas charged detainees as much as 2,000% "
         "more than local market prices for water bottles.")
    for text in (f"{t} {s}", f"{t} {s}".lower()):
        assert "jail" not in topics_for(text, "politics", "texas", title=t)
        assert "jail" not in topics_for(text, "politics", "local", title=t)
    for x in ("ICE detention center in Dilley holds families for months",
              "Migrants describe conditions at Prairieland Detention Center in Alvarado",
              "Asylum seekers moved from Texas detention center before hearings"):
        assert topic_excluded("jail", x), x
    # the county jail, its inmates and its staff keep the jail's picture, an ICE agreement or an ice storm included
    for x in ("Tarrant County jail to hold inmates for ICE under new agreement", "Tarrant County jail inmate population hits a record",
              "County commissioners approve jail staffing contract", "Ice storm leaves inmates at county jail without heat",
              "Juvenile detention center in Fort Worth gets new director"):
        assert not topic_excluded("jail", x), x
    jail = "Tarrant County jail inmate population hits a record as county weighs expansion"
    assert "jail" in topics_for(jail.lower(), "politics", "local", title=jail)


def test_dec16_one_new_burn_unit_opening_is_one_story():
    """Dec 16, morning check-in: five headlines over ten days told one Texas Health burn unit opening; the two that met
    within two days share "burn", "unit" and an opening, a word under same_story's four."""
    from ftworthtv.filters import same_new_facility, same_story
    report = "Texas Health expands capacity for burn care with opening of dedicated unit"
    for later in ("First burn unit opens in Tarrant County",
                  "Only burn unit in Tarrant County opens this week",
                  "First-ever burn unit to open in Fort Worth this month, officials say",
                  "Texas Health Fort Worth to Open Tarrant County’s First Dedicated Burn Unit Specialized program will expand "
                  "access to advanced burn care across Fort Worth, Tarrant County and beyond"):
        assert same_new_facility(later, report), later
        assert same_new_facility(report, later), later
    assert not same_story("First burn unit opens in Tarrant County", report)      # the miss the rule covers
    for a, b in (
            ("Cook Children's opens urgent care clinic in Keller", "Cook Children's opens urgent care clinic in Prosper"),
            ("New library opens in Keller", "New library opens in Saginaw"),                  # two cities, two openings
            ("Texas Health opens new hospital in Fort Worth", "Medical City opens new hospital in Fort Worth"),
            ("Dog park opens in Arlington", "Skate park opens in Arlington"),                  # two kinds of park
            ("First burn unit opens in Tarrant County", "Burn ban lifted in Tarrant County"),  # no opening of a unit
            ("First burn unit opens in Tarrant County", "Texas Health opens new behavioral health unit"),
            ("Fort Worth opens new animal shelter", "Fort Worth opens new police station in far north"),
            ("Burn unit nurses honored at Texas Health", "Texas Health expands capacity for burn care with opening of dedicated unit")):
        assert not same_new_facility(a, b), (a, b)


def test_render_920_a_player_home_from_prison_abroad_is_not_sports():
    """Dec 16, render 920: KHOU's "Texas basketball player returns to mother's embrace after 19 months in Indonesian prison"
    (Jarred Shaw, a former player, home in Dallas after a drug-possession term abroad) was filed as sports for "basketball"
    alone and drafted as a sports text card: someone held in, or home from, a prison or a detention is the story, and the
    sport only says who. It takes its next desk, "other" here, and a picture of the person or no post."""
    from ftworthtv.filters import infer_category, prison_story
    title = "Texas basketball player returns to mother's embrace after 19 months in Indonesian prison"
    story = Story(id="e560efe1", source="KHOU 11 Houston", source_kind="rss", title=title,
                  summary="Jarred Shaw, a former basketball player, reunited with his family in Dallas after serving 19 months in "
                          "an Indonesian prison for drug possession.",
                  url="https://www.khou.com/article/news/local/dallas-basketball-player-returns-mother-embrace-after-19-months-"
                      "indonesian-prison/287-e560efe1-bf9d-4305-bbfc-d7ea45a4deee",
                  published=datetime(2026, 12, 16, 13, 9, 5, tzinfo=timezone.utc), extra={"scope": "texas"})
    assert prison_story(title)
    assert infer_category(story) == "other"
    for t in ("Former TCU linebacker home after 3 years behind bars",
              "Ex-Mavericks player detained in Venezuela, family says",
              "Former Cowboys receiver returns home from Mexican jail",
              "Former Rangers pitcher freed from Russian detention"):
        assert prison_story(t), t
        s = Story(id="p920", source="X", source_kind="rss", title=t, summary="", url="https://example.com/p920")
        assert infer_category(s) != "sports", t
    # a player's comeback, a trip home, a sentence and a custody fight keep their desks
    for t, cat in (("Rangers ace returns after 19 months on the injured list", "sports"),
                   ("Stars return home after six-game road trip", "sports"),
                   ("TCU basketball returns home after a week in the Bahamas", "sports"),
                   ("Former Cowboys player sentenced to 10 years in prison for fraud", "crime")):
        assert not prison_story(t) or cat == "crime", t
        s = Story(id="k920", source="X", source_kind="rss", title=t, summary="", url="https://example.com/k920")
        assert infer_category(s) == cat, (t, infer_category(s))


def test_render_921_a_homecoming_after_detention_and_a_hedged_sports_lede_are_not_sports_posts(settings):
    """Dec 16, render 921: NBC 5's "Emotional reunion as Dallas basketball player returns after detention in Indonesia" (the
    Jarred Shaw homecoming KHOU told at 7:41) was filed as sports again, since "after detention" had no "in"/"of" before the
    noun, and the summary's "arrested" would have made it the crime desk's. KXAN's "Texas embraces fresh start after grueling SEC
    stretch ahead of College Football Playoff" was a sports text card captioned with the writer's take: "perhaps the most
    valuable thing Texas gained heading into the College Football Playoff was a weekend without football"."""
    from ftworthtv.filters import infer_category, prison_story, sports_musing_lede
    from ftworthtv.pipeline import run
    shaw_title = "Emotional reunion as Dallas basketball player returns after detention in Indonesia"
    shaw = Story(id="1a58d452682fdc91", source="NBC 5 DFW", source_kind="rss", title=shaw_title,
                 summary=("After 19 months detained in Indonesia over cannabis gummies, Jarred Shaw is back in Dallas. See the "
                          "emotional moment he reunited with his family. Dallas professional basketball player Jarred Shaw is back "
                          "home after spending 19 months detained in Indonesia, where he faced drug-related charges punishable by "
                          "life in prison or death. Shaw was arrested after cannabis gummies were mailed to him while he was "
                          "playing professional basketball in Indonesia."),
                 url=("https://www.nbcdfw.com/news/local/emotional-reunion-as-dallas-basketball-player-returns-after-detention-"
                      "in-indonesia/4118856/"),
                 published=datetime(2026, 12, 16, 3, 57, 15, tzinfo=timezone.utc), extra={"scope": "dfw"})
    assert prison_story(shaw_title)
    assert infer_category(shaw) == "other"                  # not sports, and the arrest abroad is not the crime desk's
    for t in ("Ex-TCU star back home after imprisonment in Russia",
              "Former Mavericks guard home after detention in Venezuela",
              "Former Rangers pitcher home after incarceration abroad"):
        assert prison_story(t), t
        s = Story(id="p921", source="X", source_kind="rss", title=t, summary="He was arrested at the airport in 2024.",
                  url="https://example.com/p921")
        assert infer_category(s) not in ("sports", "crime"), (t, infer_category(s))
    for t, cat in (("Mavericks guard returns after 10-game suspension", "sports"),
                   ("Cowboys rookie back after missing practice", "sports"),
                   ("TCU wins after a slow start in Fort Worth", "sports")):
        assert not prison_story(t), t
        s = Story(id="k921", source="X", source_kind="rss", title=t, summary="", url="https://example.com/k921")
        assert infer_category(s) == cat, (t, infer_category(s))

    kxan_title = "Texas embraces fresh start after grueling SEC stretch ahead of College Football Playoff"
    kxan_summary = ("After nine consecutive games against Southeastern Conference opponents, perhaps the most valuable thing Texas "
                    "gained heading into the College Football Playoff was a weekend without football.")
    for s in (kxan_summary, "Perhaps the biggest change is that the Rangers now have a closer.",
              "Arguably the best moment of the night was Robertson's third goal."):
        assert sports_musing_lede(s), s
    # a hedge about a person, a hedge after the lead, a preview of a game and plain news keep their stories
    for s in ("The Rangers' new ace, maybe the best pitcher in baseball, signed a five-year deal Tuesday.",
              "Maybe the best pitcher in baseball is joining the Rangers.",
              "TCU beat Baylor 31-24 on Saturday. Perhaps the biggest play was a fourth-down stop.",
              "Possibly the most important game of the season is Saturday at Amon G. Carter Stadium.",
              "Fort Worth ISD approved $9.3 million in spending.", ""):
        assert not sports_musing_lede(s), s

    now = datetime(2026, 12, 16, 14, 12, tzinfo=timezone.utc)                    # Wednesday, 8:12 am Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    stories = [Story(id="95de345d5c088be5", source="KXAN Austin", source_kind="rss", title=kxan_title, summary=kxan_summary,
                     url=("https://www.kxan.com/sports-general/horns-report/texas-embraces-fresh-start-after-grueling-sec-stretch-"
                          "ahead-of-college-football-playoff/"),
                     published=datetime(2026, 12, 16, 3, 22, 7, tzinfo=timezone.utc), extra={"scope": "texas"})]
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "95de345d5c088be5" and r.startswith("a sports feature whose lead is the writer's take")
               for s, r in report.dropped), report.dropped


def test_render_922_a_timeline_of_the_story_so_far_is_not_news(settings):
    """Dec 16, render 922: CBS Sports's "Texas Tech's wild QB saga: A timeline of how multiple eligibility battles led to chaos
    ahead of CFP" was a sports text card captioned "A timeline of the lawsuits, roster turnover and bizarre twists ...", a day
    after the page posted the news in it ("Court ruling could sideline Texas Tech QB Thomas Castellanos for CFP game at
    Miami"). A timeline retells a story; a storm's timeline is a forecast's timing and stays."""
    from ftworthtv.filters import timeline_recap
    from ftworthtv.pipeline import run
    title = "Texas Tech's wild QB saga: A timeline of how multiple eligibility battles led to chaos ahead of CFP"
    for t in (title, "Timeline: How the Fort Worth Zoo's elephant expansion came together", "The Paxton impeachment: the full timeline",
              "A timeline of the Panther Island project", "Timeline of events leading up to the Saginaw standoff",
              "Castellanos saga | The timeline"):
        assert timeline_recap(t), t
    for t in ("Timeline: When storms arrive in North Texas Tuesday",
              "North Texas ice timeline: freezing rain arrives after midnight",
              "MLB CBA negotiations timeline: MLBPA rejects league's proposal to shorten regular season",
              "Fort Worth sets timeline for City Hall move", "TCU's Josh Hoover recovery timeline uncertain after injury",
              "Texas Tech gives timeline of Castellanos decision", ""):
        assert not timeline_recap(t), t

    now = datetime(2026, 12, 16, 14, 43, tzinfo=timezone.utc)                    # Wednesday, 8:43 am Central
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    stories = [Story(id="tt922", source="CBS Sports", source_kind="rss", title=title, category_hint="sports",
                     summary=("A timeline of the lawsuits, roster turnover and bizarre twists that left the Red Raiders in "
                              "quarterback turmoil four days before their first-round clash with Miami. On Tuesday, Texas Tech "
                              "quarterback Thomas Castellanos was suddenly ruled ineligible only four days before the College "
                              "Football Playoff."),
                     url=("https://www.cbssports.com/college-football/news/texas-tech-qb-timeline-thomas-castellanos-cfp-chaos-"
                          "brendan-sorsby/"),
                     published=datetime(2026, 12, 16, 14, 14, 21, tzinfo=timezone.utc), extra={"scope": "texas"})]
    report = run(settings, now=now, stories=stories, publisher_name="dryrun")
    assert not report.drafts, [d.story.title for d in report.drafts]
    assert any(s.id == "tt922" and r == "a timeline (the story so far), not news" for s, r in report.dropped), report.dropped


def test_render_925_billboards_artist_box_is_not_a_sentence_of_the_story(settings):
    """Dec 16, render 925: Billboard's artist box, "Explore Riley Green See latest videos, charts and news", went into the
    Riley Green caption as a sentence of the story."""
    from ftworthtv.writer import is_boilerplate
    assert is_boilerplate("Explore Riley Green See latest videos, charts and news.")
    assert is_boilerplate("Explore Lainey Wilson See latest videos, charts and news")
    assert not is_boilerplate("Green will perform during the first intermission of the Feb. 20 game at AT&T Stadium in Arlington, Texas.")
    summary = ("Riley Green is set to headline the NHL Stadium Series Outdoor Game in Texas in February. Riley Green just celebrated "
               "his first win as a coach on NBC’s The Voice , thanks to his team’s champion contestant Joe Henley. Now, Green is set "
               "to bring his own winning hits to the stage when he headlines the 2027 Navy Federal Credit Union NHL Stadium Series "
               "Outdoor Game next year. Explore Riley Green See latest videos, charts and news. Green will perform during the first "
               "intermission of the Feb. 20 game at AT&T Stadium in Arlington, Texas. There, the Dallas Stars will take on the Vegas "
               "Golden Knights. Live coverage of the game will begin at 8 p.m. ET, airing on ABC, SN1 and TVAS2. Related Superdrag "
               "Parts Ways With Founding Drummer Don Coffey Jr.: 'It's Not Something Any of Us Wanted' OFFICIAL HIGE DANDISM Talk "
               "Creative Process of Pokémon 30th Collab 'Evergreen,' Depicting Growth and 'Updating the…")
    now = datetime(2026, 12, 16, 16, 20, tzinfo=timezone.utc)
    story = Story(id="rg925", source="Billboard", source_kind="rss", title="Riley Green to Headline NHL Stadium Series Outdoor Game in Texas",
                  summary=summary, published=datetime(2026, 12, 16, 16, 0, tzinfo=timezone.utc),
                  url="https://www.billboard.com/music/country/riley-green-headline-nhl-stadium-series-outdoor-game-texas-1236407760/",
                  extra={"national": True, "scope": "local", "feed_tags": ["Country", "Music", "genre country", "sports", "TV / Film"]})
    caption = template_copy(story, settings, now).caption
    assert "latest videos" not in caption.lower() and "explore riley green" not in caption.lower(), caption
    assert "first intermission of the Feb. 20 game at AT&T Stadium" in caption, caption


def test_render_930_a_dwi_murder_told_again_and_crews_getting_ready_take_no_storm(settings, tmp_path, monkeypatch):
    """Dec 16, render 930. NBC 5's YouTube "Fort Worth driver killed in suspected drunk driving crash" ("Luis Lopez Jimenez was
    on his way to work when Victor Medellin hit him. Medellin is charged with murder.") was drafted for 1:46 pm, 49 hours after
    CBS's "Third DWI-related arrest leads to murder charge in Fort Worth after deadly head-on crash" went out on the same Blue
    Mound Road crash: the deadly-incident match holds 18 hours, the same-news window 48, and the lead put no weekday on the
    crash. And the City of Fort Worth's "Plan and prepare: How Fort Worth readies streets for winter weather" (crews readying
    trucks, equipment and roadway treatment, in a dry week) drew the February 2021 snowstorm through "winter weather"."""
    from ftworthtv import images
    from ftworthtv.filters import same_dwi_murder
    from ftworthtv.images.subject import subject_fits, weather_response
    from ftworthtv.models import PostCopy, PostDraft
    from ftworthtv.pipeline import DWI_MURDER_HOURS, run
    from ftworthtv.state import State
    posted = "Third DWI-related arrest leads to murder charge in Fort Worth after deadly head-on crash"
    nbc = "Fort Worth driver killed in suspected drunk driving crash"
    lead = "Luis Lopez Jimenez was on his way to work when Victor Medellin hit him. Medellin is charged with murder."
    assert same_dwi_murder(nbc, lead, posted)
    assert same_dwi_murder("Driver charged with murder after deadly Fort Worth DWI crash", "", posted)   # the charge we posted
    assert DWI_MURDER_HOURS >= 72
    # no murder in the lead, another city, the charge first reported, or something newer is other news
    assert not same_dwi_murder(nbc, "Police said the driver was hospitalized.", posted)
    assert not same_dwi_murder("Dallas driver killed in suspected drunk driving crash", lead, posted)
    assert not same_dwi_murder("Fort Worth driver charged with murder after deadly DWI crash", "",
                               "Driver killed in head-on crash on Blue Mound Road in Fort Worth")
    for later in ("Driver charged with murder in deadly Fort Worth DWI crash indicted",
                  "Bond set for driver charged with murder in deadly Fort Worth DWI crash",
                  "Fort Worth man sentenced for murder in drunk driving crash that killed father",
                  "Second deadly DWI crash in Fort Worth this week leads to murder charge",
                  "Witness to deadly Fort Worth crash says accused driver was his childhood friend"):
        assert not same_dwi_murder(later, "", posted), later
    # end to end: the run 49 hours after CBS's post skips NBC 5's video as the crash already posted
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["eb75477643eed2c8"] = {"at": "2026-12-14T11:30:00-06:00", "category": "crime", "scope": "local",
                                                "kind": "rss", "source": "CBS News Texas", "title": posted,
                                                "url": "https://www.cbsnews.com/texas/news/fort-worth-dwi-murder-arrest-12-14-2026/"}
    state.save()
    now = datetime(2026, 12, 16, 18, 42, tzinfo=timezone.utc)
    video = Story(id="5715c138780aa01c", source="NBC 5 DFW", source_kind="video", title=nbc, summary=lead,
                  url="https://www.youtube.com/watch?v=kND6JV8zDQU", published=datetime(2026, 12, 16, 18, 28, 58, tzinfo=timezone.utc),
                  extra={"video_id": "kND6JV8zDQU", "channel": "NBC 5 DFW", "handle": "@NBCDFW", "views": 2,
                         "feed_title": "NBC 5 DFW", "scope": "local"})
    report = run(settings, now=now, stories=[video], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "5715c138780aa01c" and r.startswith("same news already posted: Third DWI-related arrest")
               for s, r in report.skipped), report.skipped

    city = "Plan and prepare: How Fort Worth readies streets for winter weather"
    body = ("Transportation & Public Works crews are preparing vehicles, equipment and roadway treatment materials as they do "
            "each winter in case freezing temperatures hit our region.")
    assert weather_response(city)
    for title in ("TxDOT crews pretreat North Texas highways ahead of winter storm", "Fort Worth gets ready for the hard freeze",
                  "City crews preparing brine for icy roads", "How North Texas is preparing for the arctic blast"):
        assert weather_response(title), title
    assert weather_response("Plan and prepare: How Fort Worth gets ready for winter weather")         # the City's first title
    assert weather_response("North Texas residents, businesses prepare for freezing temperatures before Thanksgiving")
    # a forecast telling readers to get ready is still a forecast, with its picture and its holds
    for title in ("Dry weather sticks for North Texas for the rest of the week", "Winter storm watch issued for North Texas",
                  "Snow flurries possible overnight", "Freezing cold to start Tuesday morning in North Texas",
                  "Are you ready for the freeze? Temperatures fall into the 20s tonight",
                  "DFW Weather: Prepare for a rainy start to your weekend", "North Texas, get ready for freezing temps",
                  "DFW Weather: Prepare for a chilly Thanksgiving morning, temps warm up a bit this weekend",
                  "DFW Weather: A warmer day, but get ready for the cooldown!",
                  "How to prepare your home for cold weather and reduce fire risk"):
        assert not weather_response(title), title
    ok, why = subject_fits(city, body, "weather", "beat:ice")
    assert not ok and "crews getting ready" in why
    asked = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    monkeypatch.setattr("ftworthtv.images.library.pick", lambda root, topics, **k: asked.append(list(topics)) or None)
    streets = Story(id="b8b28c20f3a948a3", source="City of Fort Worth", source_kind="opencities", title=city, summary=body,
                    url="https://www.fortworthtexas.gov/news/2026/12/plan-and-prepare-winter-weather", category="weather",
                    official=True, extra={"scope": "local"})
    scopy = PostCopy(category="weather", headline=city, caption=body, image_query="Fort Worth winter weather")
    asset = images.plan_image(PostDraft(story=streets, copy=scopy, writer="template"), settings, State(tmp_path / "s.json"),
                              tmp_path / "w")
    assert asked == [] and (asset is None or asset.provider == "card"), (asked, asset)


def test_render_931_todays_forecast_told_again_in_the_afternoon_is_held(settings, tmp_path):
    """Dec 16, render 931. CBS News Texas's "A sunny, windy Wednesday for North Texas is in store" went out at 6:29 ("abundant
    sunshine and compressional heating ahead of an approaching cold front"), and WFAA's YouTube "DFW Weather: Windy conditions
    today, with a cold front heading into town", made at 12:35, was drafted for 13:46 as a link: the six-hour forecast hold
    counts from when a forecast was made, and the morning's was six hours and six minutes older. A forecast for today alone,
    once today's forecast has gone out, is that forecast again; one that looks ahead or names new weather is the next one."""
    from zoneinfo import ZoneInfo
    from ftworthtv.pipeline import _same_day_forecast, forecast_for_today_only, run
    from ftworthtv.state import State
    tz = ZoneInfo("America/Chicago")
    wed = datetime(2026, 12, 16, 12, 35, tzinfo=tz)
    wfaa = "DFW Weather: Windy conditions today, with a cold front heading into town"
    cbs = "A sunny, windy Wednesday for North Texas is in store"
    for title in (wfaa, cbs, "Cool, breezy, cloudy Wednesday in store for North Texas",
                  "Dallas Weather: Sunshine returns today, 'Cedar Fever' flares up", "Forecast: mild and breezy this afternoon"):
        assert forecast_for_today_only(title, wed), title
    # a forecast that looks ahead, a feature on the weather, a closure, or one for another day is not today's forecast again
    for title in ("Dry weather sticks for North Texas for the rest of the week",
                  "DFW Weather: Windy today, cold front arrives tonight",
                  "Cool and sunny Wednesday for North Texas ahead of a gusty Thursday", "DFW Weather: Chilly weekend ahead",
                  "Dallas Marathon runners enjoy warm weather Wednesday before cold front",
                  "Fort Worth ISD closes schools today as ice coats roads", "A sunny, windy Tuesday for North Texas is in store",
                  "Strong winds, dry conditions raise wildfire danger today"):
        assert not forecast_for_today_only(title, wed), title

    def story(title, published, summary=""):
        return Story(id="x", source="WFAA", source_kind="video", title=title, summary=summary, url="https://example.com/x",
                     published=published, extra={"scope": "dfw"})

    def day_state(*rows):
        st = State(tmp_path / f"d{len(rows)}{rows[0][2][:3]}.json")
        for i, (at, kind, title) in enumerate(rows):
            st.data["posted"][f"p{i}"] = {"at": at, "kind": kind, "category": "weather", "source": "CBS News Texas",
                                          "title": title}
        return st

    made = datetime(2026, 12, 16, 18, 35, 47, tzinfo=timezone.utc)
    morning = day_state(("2026-12-16T06:29:00-06:00", "rss", cbs))
    assert _same_day_forecast(morning, story(wfaa, made), tz) == cbs
    assert _same_day_forecast(day_state(("2026-12-16T08:12:00-06:00", "nws_forecast",
                                         "Fort Worth forecast for Wednesday, December 16")), story(wfaa, made), tz)
    # rain the morning did not name, a storm day's update, the next day's forecast, or no forecast that morning
    assert not _same_day_forecast(morning, story("DFW Weather: Rain moves in this afternoon", made), tz)
    assert not _same_day_forecast(morning, story("Dallas weather: Severe storms likely this afternoon", made), tz)
    assert not _same_day_forecast(morning, story("DFW Weather: Windy conditions today", made + timedelta(days=1)), tz)
    assert not _same_day_forecast(day_state(("2026-12-16T06:29:00-06:00", "rss",
                                             "Study finds North Texas could see billions in flood damages")),
                                  story(wfaa, made), tz)
    assert not _same_day_forecast(day_state(("2026-12-16T06:29:00-06:00", "rss",
                                             "Fort Worth opens warming centers as temperatures drop")), story(wfaa, made), tz)

    # end to end: the 1:13 pm run skips WFAA's video as today's forecast
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    state = State(settings.state_path)
    state.data["posted"]["bf1ca9616f95b019"] = {"at": "2026-12-16T06:29:00-06:00", "category": "weather", "scope": "dfw",
                                                "kind": "rss", "mode": "photo", "source": "CBS News Texas", "title": cbs,
                                                "url": "https://www.cbsnews.com/texas/news/dfw-weather-forecast-texas-12-16-2026/"}
    state.save()
    video = Story(id="b68af4f7057a4a2b", source="WFAA", source_kind="video", title=wfaa, summary=wfaa,
                  url="https://www.youtube.com/watch?v=MMiOQ7fPDnw", published=made,
                  extra={"video_id": "MMiOQ7fPDnw", "channel": "WFAA", "handle": "@WFAA8", "views": 182,
                         "feed_title": "WFAA", "scope": "dfw"})
    report = run(settings, now=datetime(2026, 12, 16, 19, 13, tzinfo=timezone.utc), stories=[video], publisher_name="dryrun")
    assert not report.drafts
    assert any(s.id == "b68af4f7057a4a2b" and r == f"today's forecast already went out: {cbs}" for s, r in report.skipped), \
        report.skipped


def test_render_932_a_ticket_sale_a_columnists_taunt_and_an_outlets_podcast_pitch(settings, now):
    """Dec 16, render 932: three drafts, none news we can post. CBS Texas's "Tickets on sale for the Grand Prix of Arlington 2027"
    was a link post selling the race; Texas Monthly's "Texas’s Right-Wing Billionaire Bully Now Wants to Play Nice With Dems"
    searched "Now" (the text opens sentences with "Now, ..." and "“Let’s ...") and found a harbour tender named ONLY NOW at
    Rhodes, its caption the writer's taunt ("even Tim Dunn has become a RINO"); CBS News Texas's "Texas politics is entering a
    new era" opened on the station's pitch for its own new video podcast."""
    from ftworthtv.filters import filter_stories, own_show_promotion, partisan_voice
    from ftworthtv.images.subject import entities, plan_subject
    from ftworthtv.sources.youtube import ticket_sale_promo, wanted_title
    from ftworthtv.state import State
    # 1. a ticket sale announced is the event's promotion; tickets as a story are news
    race = "Tickets on sale for the Grand Prix of Arlington 2027"
    desc = "You’re about to find out just how fast those Arlington Grand Prix cars really are! 🏎️💨"
    assert ticket_sale_promo(race) and not wanted_title({"name": "CBS Texas"}, race, {}, desc)
    for t in ("Rodeo tickets go on sale Friday for the Fort Worth Stock Show", "Tickets now available for Texas Rangers opening day",
              "How to get tickets to the Stars' outdoor game at AT&T Stadium", "Grand Prix of Arlington tickets on sale now"):
        assert ticket_sale_promo(t), t
    for t in ("Fans furious as World Cup tickets go on sale at AT&T Stadium", "Ticket scam targets Cowboys fans in Arlington",
              "Grand Prix of Arlington cars hit 180 mph on the new street course", "Fort Worth Stock Show sells record 1.3 million tickets",
              "Tickets sold out in minutes for the Grand Prix of Arlington"):
        assert not ticket_sale_promo(t), t
    # 2. the writer's name-calling is a column's rhetoric; a slur somebody said, quoted, is news
    dunn = "Texas’s Right-Wing Billionaire Bully Now Wants to Play Nice With Dems"
    lead = ("The election was so bad for the GOP, even Tim Dunn has become a RINO. No person has been more responsible for Texas’s "
            "rightward swing over the past fifteen years than Tim Dunn. The West Texas oil tycoon has pumped a fortune into far-right "
            "causes in the state. Now, in the wake of the blue midterm tsunami, Dunn has indicated he could take a softer, more "
            "collaborative approach to politics. “Let’s see them deliver,” Dunn told Scorecard leader Michael Quinn Sullivan.")
    assert partisan_voice(dunn, lead)
    assert partisan_voice("Tim Dunn wants to play nice with Democrats", "Even Tim Dunn has become a RINO, it seems.")
    assert partisan_voice("Abbott's Billionaire Donor Bullies Look for a New Target", "")
    assert not partisan_voice("After midterm rout, Texas GOP leaders tell party to drop the “RINO” attacks it spent years waging",
                              "Party leaders said “RINO” attacks on fellow Republicans had cost them suburban seats.")
    assert not partisan_voice("Tim Dunn says Republicans should work with Democrats on affordability",
                              "The Midland billionaire told a podcast that Republicans should not obstruct Democrats on some issues.")
    assert not partisan_voice("Fort Worth ISD adds anti-bullying program after school bully video spreads", "")
    assert not partisan_voice("Rino Gattuso named coach of Italy", "Rino Gattuso will lead the national team.")
    # 3. an outlet's lead pitching its own new show is its promotion; another outlet's podcast in the news is not
    pitch = ("A new CBS News Texas video podcast explores the major issues facing a politically divided Texas Legislature following "
             "the historic 2026 midterm elections. The 2026 midterm elections brought a seismic shift in Texas politics.")
    assert own_show_promotion("CBS News Texas", pitch)
    assert own_show_promotion("FOX 4 Dallas-Fort Worth", "FOX 4 launches a new weekly podcast on North Texas high school football.")
    assert own_show_promotion("Fort Worth Report", "Our new newsletter brings you the week's education news every Friday.")
    assert not own_show_promotion("CBS News Texas", "The 2026 midterm elections brought a seismic shift in Texas politics. "
                                                    "A new CBS News Texas video podcast explores what comes next.")   # not its lead
    assert not own_show_promotion("WFAA", "A new Netflix series filmed in Fort Worth premieres Friday.")
    assert not own_show_promotion("KERA News", "The host of a popular Dallas podcast was sued Tuesday by a former co-host.")
    assert not own_show_promotion("", pitch)
    # 4. the picture: a word the text capitalises only to open a sentence ("Now, ...", "“Let’s ...") is no name to search
    assert entities(dunn, lead) == ["Texas"]
    plan = plan_subject(dunn, lead, "politics")
    assert "Now" not in plan.search_names and "Now" not in plan.entities, (plan.search_names, plan.entities)
    assert entities("Mavericks Now Lead the West", "Now the Mavericks lead the conference. The Mavericks won again on Sunday "
                                                   "night against the Lakers.") == ["Mavericks"]
    # 5. end to end: the column and the podcast pitch are dropped before a draft is made
    settings.state_path.parent.mkdir(parents=True, exist_ok=True)
    stories = [Story(id="77eea437d2f81ec9", source="Texas Monthly", source_kind="rss", title=dunn, summary=lead,
                     url="https://www.texasmonthly.com/news-politics/tim-dunn-playing-nice-with-dems/",
                     published=now - timedelta(hours=1)),
               Story(id="abf1a63764e04aa8", source="CBS News Texas", source_kind="rss",
                     title="Texas politics is entering a new era. Here's what's at stake for lawmakers and Texans in 2027.",
                     summary=pitch, url="https://www.cbsnews.com/texas/news/texas-politics-2027-legislative-session-issues-podcast/",
                     published=now - timedelta(hours=1))]
    kept, dropped = filter_stories(stories, settings, State(settings.state_path), now)
    why = {s.id: r for s, r in dropped}
    assert why.get("77eea437d2f81ec9", "").startswith("a column's rhetoric"), why
    assert why.get("abf1a63764e04aa8", "").startswith("an outlet's pitch for its own new podcast"), why
    assert not kept
