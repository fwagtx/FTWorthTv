from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ftworthtv.textutil import clean_hashtag, fmt_time, relative_day, slugify, strip_html, truncate


def test_strip_html_and_entities():
    assert strip_html("<p>Hello&nbsp;<b>Fort</b> Worth &amp; friends<br/>!</p>") == "Hello Fort Worth & friends !"


def test_truncate_on_word_boundary():
    out = truncate("The quick brown fox jumps over the lazy dog", 20)
    assert out.endswith("…") and len(out) <= 20


def test_slugify():
    assert slugify("Crash shuts down I-35W near downtown!") == "crash-shuts-down-i-35w-near-downtown"


def test_relative_day_and_time():
    tz = ZoneInfo("America/Chicago")
    now = datetime(2026, 11, 19, 20, 0, tzinfo=timezone.utc)      # 2pm Thu Central
    tonight = datetime(2026, 11, 20, 1, 30, tzinfo=timezone.utc)  # 7:30pm Thu Central
    assert relative_day(tonight, now, tz) == "Tonight"
    assert relative_day(tonight + timedelta(days=1), now, tz) == "Tomorrow"
    assert relative_day(tonight + timedelta(days=2), now, tz) == "This Saturday"
    assert fmt_time(tonight, tz) == "7:30 PM"


def test_clean_hashtag():
    assert clean_hashtag(" fort worth! ") == "#fortworth"
    assert clean_hashtag("#FortWorth") == "#FortWorth"


def test_render_1142_a_card_headline_never_stops_on_a_stub():
    """Dec 22, render 1142: KHOU's "Pet raccoons, vasectomies and criminalizing balloon releases: Some of the unusual bills
    Texas lawmakers are proposing for 2027" went on the card as "Pet raccoons, vasectomies and criminalizing balloon releases:
    Some". A list of examples before the colon gives way to the clause after it, and a cut never ends on a word that needs
    what follows it or leaves a stub after a colon."""
    from ftworthtv.textutil import smart_headline
    assert smart_headline("Pet raccoons, vasectomies and criminalizing balloon releases: Some of the unusual bills Texas "
                          "lawmakers are proposing for 2027", 110) == "Some of the unusual bills Texas lawmakers are proposing for 2027"
    assert smart_headline("Late-night calls, crash courses and care packages: How MLB teams planned for not being able to talk "
                          "to players during lockout", 110) == "How MLB teams planned for not being able to talk to players during lockout"
    assert smart_headline("'It could have been so much worse': Mother, four children escape house fire on far south side days "
                          "before Christmas", 110) == "'It could have been so much worse'"
    assert smart_headline("Kevin Jonas Serenaded Wife Danielle on Their Anniversary During Jonas Brothers Gig: ‘Seventeen Years "
                          "and an Eternity Together’", 110) == "Kevin Jonas Serenaded Wife Danielle on Their Anniversary During Jonas Brothers Gig"
    # a sentence that holds a list keeps its subject: the quote after its colon is not the headline
    assert smart_headline("‘The Voice’ Finalist Kyle Davis Talks Tears for Fears, Jackson Browne and Coach Kelly Clarkson: ‘I "
                          "Can’t Say Enough Good Things About Her’", 110) \
        == "‘The Voice’ Finalist Kyle Davis Talks Tears for Fears, Jackson Browne and Coach Kelly Clarkson"
    for title in ("Fort Worth opens new park", "Texas bill could rollback campus speech rules challenged by students"):
        assert smart_headline(title, 110) == title
