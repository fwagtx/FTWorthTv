from PIL import Image

from ftworthtv.images.card import placeholder_background, render_card


def test_render_card_with_placeholder(settings, tmp_path):
    out = render_card(background=None, headline="Crash shuts down northbound I-35W near downtown Fort Worth",
                      category_label="TRAFFIC", brand=settings.brand, out_path=tmp_path / "card.jpg", fonts_dir=settings.fonts_dir,
                      source_line="Source: Fort Worth Report", photo_credit=None, subline="Morning rush")
    with Image.open(out) as im:
        assert im.size == (1080, 1350) and im.format == "JPEG"


def test_render_card_contain_mode_with_photo(settings, tmp_path):
    photo = tmp_path / "radar.png"
    Image.new("RGB", (600, 550), (30, 120, 60)).save(photo)
    out = render_card(background=photo, headline="Severe Thunderstorm Warning until 7:30 PM", category_label="WEATHER ALERT",
                      brand=settings.brand, out_path=tmp_path / "radar-card.jpg", fonts_dir=settings.fonts_dir, fit="contain",
                      photo_credit="Radar: NWS Fort Worth (public domain)", size=(1080, 1080))
    with Image.open(out) as im:
        assert im.size == (1080, 1080)


def test_placeholder_is_deterministic(settings):
    a = placeholder_background((200, 250), settings.brand["colors"], seed="x")
    b = placeholder_background((200, 250), settings.brand["colors"], seed="x")
    assert a.tobytes() == b.tobytes()


def test_photo_family_treats_crops_as_the_same_photo():
    from ftworthtv.images.providers import PhotoCandidate
    a = PhotoCandidate(id="commons-1", url="", credit="", license="", provider="wikimedia",
                       source_url="https://commons.wikimedia.org/wiki/File:Twice_-_Dickies_Arena,_2022.jpg")
    b = PhotoCandidate(id="commons-2", url="", credit="", license="", provider="wikimedia",
                       source_url="https://commons.wikimedia.org/wiki/File:Twice_-_Dickies_Arena,_2022_(cropped).jpg")
    assert a.family == b.family



def test_render_plain_keeps_aspect_and_adds_watermark(settings, tmp_path):
    from ftworthtv.images.card import render_plain
    photo = tmp_path / "mug.png"
    Image.new("RGB", (288, 432), (120, 160, 200)).save(photo)
    out = render_plain(photo, tmp_path / "plain.jpg", brand=settings.brand, fonts_dir=settings.fonts_dir, watermark="@FortWorthTexasTV")
    with Image.open(out) as im:
        assert im.format == "JPEG" and min(im.size) >= 720 and abs(im.width / im.height - 288 / 432) < 0.01


def test_commons_author_cleanup_and_category_parsing():
    from ftworthtv.images.providers import _candidates_from_pages, _clean_artist
    assert _clean_artist("No machine-readable author provided. Tokoroten assumed (based on copyright claims).") == "Tokoroten"
    assert _clean_artist("<a href='x'>Jane Doe</a>") == "Jane Doe"
    payload = {"query": {"pages": [{"pageid": 1, "title": "File:Dickies Arena exterior.jpg", "imageinfo": [{
        "thumburl": "https://upload.wikimedia.org/x.jpg", "width": 2000, "height": 1300, "descriptionurl": "https://commons.wikimedia.org/wiki/File:Dickies_Arena_exterior.jpg",
        "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": "Someone"}}}]},
        {"pageid": 2, "title": "File:Venue map.svg", "imageinfo": [{"thumburl": "https://upload.wikimedia.org/m.png", "width": 2000, "height": 2000,
        "extmetadata": {"LicenseShortName": {"value": "CC0"}}}]}]}}
    cands = _candidates_from_pages(payload)
    assert len(cands) == 1 and cands[0].credit == "Photo: Someone via Wikimedia Commons (CC BY-SA 4.0)"


def test_alternative_photo_providers_parse_their_payloads():
    from ftworthtv.images.providers import parse_flickr, parse_openverse, parse_pixabay, parse_unsplash
    u = parse_unsplash({"results": [{"id": "abc", "width": 4000, "height": 6000, "alt_description": "Fort Worth skyline",
                                      "urls": {"regular": "https://images.unsplash.com/x?w=1080"}, "user": {"name": "Jane"},
                                      "links": {"html": "https://unsplash.com/photos/abc", "download_location": "https://api.unsplash.com/photos/abc/download"}}]})
    assert u[0].credit == "Photo: Jane on Unsplash" and u[0].download_hook.endswith("/download") and u[0].provider == "unsplash"
    px = parse_pixabay({"hits": [{"id": 7, "largeImageURL": "https://pixabay.com/get/x.jpg", "user": "bob", "pageURL": "https://pixabay.com/photos/7", "imageWidth": 1920, "imageHeight": 1280, "tags": "fort worth, texas"}]})
    assert px[0].id == "pixabay-7" and "via Pixabay" in px[0].credit
    ov = parse_openverse({"results": [
        {"id": "1", "url": "https://live.staticflickr.com/a.jpg", "license": "by", "license_version": "2.0", "creator": "Ann", "source": "flickr", "width": 2048, "height": 1365, "foreign_landing_url": "https://flickr.com/p/1", "title": "Stockyards"},
        {"id": "2", "url": "https://x/b.jpg", "license": "by-nc", "creator": "Nope", "source": "flickr", "width": 2048, "height": 1365}]})
    assert len(ov) == 1 and ov[0].credit == "Photo: Ann (CC BY 2.0) via Flickr" and ov[0].license == "openverse-cc"
    fl = parse_flickr({"photos": {"photo": [
        {"id": "9", "owner": "o1", "ownername": "Cal", "license": "4", "url_l": "https://live.staticflickr.com/9_b.jpg", "width_l": 1024, "height_l": 768, "title": "TCU"},
        {"id": "10", "owner": "o2", "ownername": "Dee", "license": "0", "url_l": "https://live.staticflickr.com/10_b.jpg"}]}})
    assert len(fl) == 1 and fl[0].credit == "Photo: Cal (CC BY 2.0) via Flickr" and fl[0].source_url == "https://www.flickr.com/photos/o1/9"


def test_provider_chain_falls_through_to_keyless_providers(settings, monkeypatch):
    from ftworthtv.images import providers
    calls = []
    monkeypatch.setattr(providers, "search_openverse", lambda q, s=None, **k: (calls.append("openverse"), [])[1])
    monkeypatch.setattr(providers, "search_wikimedia", lambda q, **k: (calls.append("wikimedia"), [providers.PhotoCandidate(id="commons-1", url="u", credit="c", license="wikimedia-cc", provider="wikimedia", source_url="s")])[1])
    settings.pexels_api_key = settings.unsplash_access_key = settings.flickr_api_key = settings.pixabay_api_key = None
    found = providers._search("Fort Worth skyline", settings)
    assert calls == ["openverse", "wikimedia"] and found[0].provider == "wikimedia"


def test_unsafe_photos_are_filtered(settings, monkeypatch):
    from ftworthtv.images import providers
    bad = providers.PhotoCandidate(id="openverse-1", url="https://x/a.jpg", credit="Photo: A", license="openverse-cc", provider="openverse",
                                   source_url="https://flickr.com/p/1", alt="Lingerie Football League game")
    good = providers.PhotoCandidate(id="openverse-2", url="https://x/b.jpg", credit="Photo: B", license="openverse-cc", provider="openverse",
                                    source_url="https://flickr.com/p/2", alt="AT&T Stadium exterior")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[bad, good]]))
    assert providers.find_photo("football stadium Texas", settings).id == "openverse-2"


def test_quote_card_renders_with_and_without_photo(settings, tmp_path):
    from ftworthtv.images.card import render_quote_card
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (1200, 800), (90, 120, 160)).save(photo)
    out = render_quote_card(author="Fort Worth Police Department", handle="@fortworthpd", when="2h", text="WANTED: Sample Person\nWanted for aggravated robbery.",
                            photo=photo, out_path=tmp_path / "q.jpg", brand=settings.brand, fonts_dir=settings.fonts_dir, watermark="@FortWorthTexasTV",
                            footer="Source: police.fortworthtexas.gov")
    with Image.open(out) as im:   # width is fixed, height follows the card between square and 4:5
        assert im.width == 1080 and 1080 <= im.height <= 1350
    out2 = render_quote_card(author="Fort Worth Report", handle="@FortWorthReport", when="Nov 18", text="A headline with no photo at all " * 4,
                             photo=None, out_path=tmp_path / "q2.jpg", brand=settings.brand, fonts_dir=settings.fonts_dir)
    assert out2.exists()


def test_quoted_style_is_used_by_the_planner(settings, now, tmp_path):
    from ftworthtv.examples import example_stories
    from ftworthtv.pipeline import run
    settings.brand["card"]["style"] = "quoted"
    settings.max_posts = 3
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    assert all(d.image and d.image.path.name == "quote.jpg" for d in report.drafts if d.story.source_kind != "culture")


def test_tweet_card_matches_the_reference_layout(settings, tmp_path):
    from ftworthtv.images.card import render_tweet_card
    photo = tmp_path / "p.jpg"
    Image.new("RGB", (1500, 1000), (60, 110, 60)).save(photo)
    out = render_tweet_card(name="Fort Worth Texas TV", handle="@FortWorthTexasTV", headline="New Texas leaders say THC rules are a top priority for 2027",
                            photo=photo, logo=settings.root / "assets" / "logo.png", out_path=tmp_path / "post.jpg", fonts_dir=settings.fonts_dir)
    with Image.open(out) as im:
        assert im.width == 1200 and 1.2 < im.width / im.height < 1.45     # landscape, like their screenshots (about 1.3:1)
        assert im.getpixel((5, 5)) == (255, 255, 255)                      # white card edge to edge
    tall = tmp_path / "tall.jpg"
    Image.new("RGB", (600, 900), (120, 60, 60)).save(tall)
    out2 = render_tweet_card(name="Fort Worth Texas TV", handle="@FortWorthTexasTV", headline="Fort Worth police searching for a sample person",
                             photo=tall, logo=None, out_path=tmp_path / "post2.jpg", fonts_dir=settings.fonts_dir, verified=True, credit="Photo: x")
    with Image.open(out2) as im:
        assert im.height <= int(1200 * 0.73 * 1.1) + 400                   # tall photo is contained, not stretched down the page
    out3 = render_tweet_card(name="Fort Worth Texas TV", handle="@FortWorthTexasTV", headline="Text-only post", photo=None, logo=None,
                             out_path=tmp_path / "post3.jpg", fonts_dir=settings.fonts_dir)
    assert out3.exists()


def test_default_style_is_our_post_card(settings, now, tmp_path):
    from ftworthtv.examples import example_stories
    from ftworthtv.pipeline import run
    settings.max_posts = 3
    report = run(settings, now=now, stories=example_stories(settings, now), publisher_name="dryrun")
    assert all(d.image and d.image.path.name == "post.jpg" for d in report.drafts)


def test_required_phrase_alternatives(settings):
    from ftworthtv.images.providers import PhotoCandidate, find_photo
    import ftworthtv.images.providers as prov
    cands = [PhotoCandidate(id="a", provider="wikimedia", url="u", source_url="https://commons.wikimedia.org/wiki/File:APHIS_inspection_San_Antonio_Zoo.jpg", credit="c", license="cc0", title="APHIS inspection at San Antonio Zoo"),
             PhotoCandidate(id="b", provider="wikimedia", url="u", source_url="https://commons.wikimedia.org/wiki/File:Hippopotamus_at_San_Antonio_Zoo.jpg", credit="c", license="cc0", title="Hippopotamus at San Antonio Zoo")]
    orig = prov._search_each
    try:
        prov._search_each = lambda *a, **k: iter([list(cands)])
        got = find_photo([("san antonio zoo", (), ("san antonio zoo", "hippo|hippopotamus"))], settings, fallback=False)
    finally:
        prov._search_each = orig
    assert got is not None and got.id == "b"


def test_commons_boilerplate_is_removed_from_credits_even_when_cut_short():
    from ftworthtv.images.library import clean_credit
    from ftworthtv.images.providers import _clean_artist
    assert _clean_artist("Billy Hathorn assumed (based on copyright c") == "Billy Hathorn"
    assert clean_credit("Photo: Billy Hathorn assumed (based on copyright c via Wikimedia Commons (CC BY-SA 3.0)") == "Photo: Billy Hathorn via Wikimedia Commons (CC BY-SA 3.0)"


def test_a_commons_graphic_or_poster_is_not_a_photo_of_the_subject():
    from ftworthtv.images.providers import _candidates_from_pages
    def page(pid, title, artist):
        return {"pageid": pid, "title": title, "imageinfo": [{"thumburl": f"https://upload.wikimedia.org/{pid}.jpg", "width": 2000, "height": 1300,
                "descriptionurl": "https://commons.wikimedia.org/x", "extmetadata": {"LicenseShortName": {"value": "CC BY-SA 4.0"}, "Artist": {"value": artist}}}]}
    payload = {"query": {"pages": [page(1, "File:260611-SDB-Graphic-_PTSD_Awareness_Month_(9744800).jpg", "Someone"),
                                   page(2, "File:Fort Worth VA clinic entrance.jpg", "U.S. Navy graphic by Petty Officer Emma Burgess"),
                                   page(3, "File:Fort Worth VA clinic entrance.jpg", "Jane Doe")]}}
    assert [c.id for c in _candidates_from_pages(payload)] == ["commons-3"]


def test_a_courtesy_rendering_on_the_outlets_page_is_not_its_own_photo(monkeypatch):
    from ftworthtv.images import third_party_photo
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    calls = []
    def fake_fetch(url):
        calls.append(url)
        return {"caption": "A rendering of One University Place in Fort Worth. (Courtesy image | Goldenrod Cos.)", "credit": "image"}
    monkeypatch.setattr(article, "fetch_article", fake_fetch)
    s = Story(id="a", source="Fort Worth Report", source_kind="rss", title="One University Place breaks ground", summary="", url="https://fortworthreport.org/x",
              image_url="https://fortworthreport.org/r.jpg", image_policy="source_image")
    assert third_party_photo(s) and third_party_photo(s) and calls == ["https://fortworthreport.org/x"]   # read once, kept on the story
    monkeypatch.setattr(article, "fetch_article", lambda url: {"caption": "Volunteers sort cans at the Tarrant Area Food Bank. (Cristian ArguetaSoto | Fort Worth Report)", "credit": "Cristian ArguetaSoto"})
    own = Story(id="b", source="Fort Worth Report", source_kind="rss", title="Volunteers", summary="", url="https://fortworthreport.org/y",
                image_url="https://fortworthreport.org/v.jpg", image_policy="source_image")
    assert not third_party_photo(own)


def test_an_ap_archive_photo_on_the_outlets_page_is_a_wire_photo(monkeypatch):
    from ftworthtv.images import third_party_photo
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    monkeypatch.setattr(article, "fetch_article", lambda url: {"caption": "A person pushes past a row of electric scooters on March 25, 2025. (Damian Dovarganes | AP archives)",
                                                                "credit": "Damian Dovarganes | AP archives"})
    s = Story(id="e", source="Fort Worth Report", source_kind="rss", title="Fort Worth eyes e-bike and electric scooter regulations", summary="",
              url="https://fortworthreport.org/e", image_url="https://fortworthreport.org/e.jpg", image_policy="source_image")
    assert third_party_photo(s)


def test_a_store_named_in_a_sponsor_line_is_never_the_picture():
    from ftworthtv.images.library import topics_for
    title = "Arlington teacher goes above and beyond to help students succeed after high school"
    body = (f"{title}. 52 Faces of Community is a Fort Worth Report weekly series spotlighting local unsung heroes. "
            "It is sponsored by Central Market, H-E-B and JPS Health Network.")
    assert "heb" not in topics_for(body, "community", "local", title=title)
    assert topics_for("H-E-B opens its first Fort Worth store downtown", "business", "local", title="H-E-B opens its first Fort Worth store downtown")[0] == "heb"


def test_a_screenshot_or_a_schedule_wallpaper_is_not_a_photo():
    """Render 106, Nov 21: 'Mavericks' found an OS X Mavericks Launchpad screenshot on Commons and 'Dallas Cowboys' a 2010
    Tony Romo schedule wallpaper on Flickr stamped 'photo property of the NFL'."""
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    def cand(url, title=""):
        return PhotoCandidate(id="x", url=url, credit="", license="", provider="", source_url=url, width=2000, height=1200, alt=title, title=title)
    assert not_a_photo(cand("https://commons.wikimedia.org/wiki/File:OS_X_Mavericks%27_Launchpad.png", "OS X Mavericks' Launchpad"))
    assert not_a_photo(cand("https://www.flickr.com/photos/24887901@N04/4585039010", "Tony Romo 2010 Cowboys Schedule Wallpaper"))
    assert not_a_photo(cand("https://www.flickr.com/photos/1/2", "Dallas Cowboys logo"))
    assert not not_a_photo(cand("https://commons.wikimedia.org/wiki/File:Luka_Doncic_Dallas_Mavericks_2024.jpg", "Luka Doncic Dallas Mavericks 2024"))
    assert not not_a_photo(cand("https://commons.wikimedia.org/wiki/File:Fort_Worth_skyline_photographic_survey.jpg", "Fort Worth skyline"))


def test_an_i35w_photo_with_its_exit_signs_is_only_for_an_i35w_story(settings):
    """Render 115, Nov 22: an I-30 closure drew I-35W at the Ponder exit (FM 2449), signs readable."""
    from ftworthtv.images.library import pick
    i30 = pick(settings.root, ["highway"], used=set(), text="Eastbound I-30 will be closed from I-20 to Chapel Creek Boulevard.")
    assert i30 is None
    i35w = pick(settings.root, ["highway"], used=set(), text="Northbound I-35W lanes close at Basswood for construction.")
    assert i35w is not None and "i-35w" in i35w.id


def test_a_provider_that_times_out_is_not_asked_again_this_run(monkeypatch, settings):
    """Render 117, Nov 22: Openverse answered in minutes (four tries of 25 s per query) and the render hit its 15-minute
    limit with nothing pushed. A provider that times out once is skipped for the rest of the run."""
    import requests
    from ftworthtv.images import providers
    monkeypatch.setattr(providers, "_PROVIDERS_DOWN", set())
    monkeypatch.setattr(providers, "_search_started", [])
    calls = {"openverse": 0, "wikimedia": 0}
    def slow(query, settings=None, **kw):
        calls["openverse"] += 1
        raise requests.exceptions.ReadTimeout("Read timed out. (read timeout=15)")
    def commons(query, fresh=False):
        calls["wikimedia"] += 1
        return []
    monkeypatch.setattr(providers, "search_openverse", slow)
    monkeypatch.setattr(providers, "search_wikimedia", commons)
    monkeypatch.setattr(providers, "provider_order", lambda s: ["openverse", "wikimedia"])
    providers._search("Parade of Lights", settings)
    providers._search("Fall Family Day", settings)
    assert calls["openverse"] == 1 and calls["wikimedia"] == 2


def test_render_970_a_provider_that_turns_searches_away_is_not_asked_again_this_run(monkeypatch, settings):
    """Dec 17, render 970: Openverse's anonymous searches (10 a day) were used up and it answered every search with 429 and
    a 16-hour Retry-After. Once it turns a search away (http.PoliteRetry gives up: requests raises RetryError, or a bare 429),
    the rest of the run asks the next provider."""
    import requests
    from ftworthtv.images import providers
    for refusal in (requests.exceptions.RetryError("429 asks to retry after 57636 s"),
                    requests.exceptions.HTTPError("429 Client Error: Too Many Requests",
                                                  response=type("R", (), {"status_code": 429})())):
        monkeypatch.setattr(providers, "_PROVIDERS_DOWN", set())
        monkeypatch.setattr(providers, "_search_started", [])
        calls = {"openverse": 0, "wikimedia": 0}
        def refused(query, settings=None, _exc=refusal, **kw):
            calls["openverse"] += 1
            raise _exc
        def commons(query, fresh=False):
            calls["wikimedia"] += 1
            return []
        monkeypatch.setattr(providers, "search_openverse", refused)
        monkeypatch.setattr(providers, "search_wikimedia", commons)
        monkeypatch.setattr(providers, "provider_order", lambda s: ["openverse", "wikimedia"])
        providers._search("Red Bird", settings)
        providers._search("Red Bird Dallas", settings)
        assert calls == {"openverse": 1, "wikimedia": 2}
    # a provider that answers with an ordinary error (a 500 once) is asked again on the next query, as before
    monkeypatch.setattr(providers, "_PROVIDERS_DOWN", set())
    calls = {"openverse": 0}
    def broken(query, settings=None, **kw):
        calls["openverse"] += 1
        raise requests.exceptions.HTTPError("500 Server Error", response=type("R", (), {"status_code": 500})())
    monkeypatch.setattr(providers, "search_openverse", broken)
    providers._search("Red Bird", settings)
    providers._search("Red Bird Dallas", settings)
    assert calls["openverse"] == 2


def test_photo_searches_stop_when_the_run_budget_is_spent(monkeypatch, settings):
    import time
    from ftworthtv.images import providers
    monkeypatch.setattr(providers, "_PROVIDERS_DOWN", set())
    monkeypatch.setattr(providers, "_search_started", [time.monotonic() - providers.SEARCH_BUDGET_S - 1])
    monkeypatch.setattr(providers, "search_wikimedia", lambda q, fresh=False: (_ for _ in ()).throw(AssertionError("searched after the budget")))
    assert providers._search("fresh:Parade of Lights", settings) == []


def test_find_photo_moves_to_the_next_provider_when_none_will_do(settings, monkeypatch):
    """Nov 24, render 201: Openverse's 15 results for "U2" were graffiti walls, a spy plane and 2005-2009 concerts; the search
    stopped there while Commons had U2 on tour in 2018."""
    from ftworthtv.images import providers
    wall = providers.PhotoCandidate(id="openverse-1", url="https://x/a.jpg", credit="Photo: A", license="openverse-cc", provider="openverse",
                                    source_url="https://flickr.com/p/1", title="U2 360 Tour Barcelona 2009", taken="2009-07-02")
    tour = providers.PhotoCandidate(id="commons-1", url="https://x/b.jpg", credit="Photo: B", license="wikimedia-cc", provider="wikimedia",
                                    source_url="https://commons.wikimedia.org/wiki/File:U2_Paris_2018.jpg",
                                    title="U2 performing in Paris on Sept 8 2018 on Experience and Innocence Tour", taken="2018-09-08")
    calls = []
    monkeypatch.setattr(providers, "search_openverse", lambda q, s=None, **k: (calls.append("openverse"), [wall])[1])
    monkeypatch.setattr(providers, "search_wikimedia", lambda q, **k: (calls.append("wikimedia"), [tour])[1])
    monkeypatch.setattr(providers, "provider_order", lambda s: ["openverse", "wikimedia"])
    monkeypatch.setattr(providers, "_PROVIDERS_DOWN", set())
    monkeypatch.setattr(providers, "_search_started", [])
    got = providers.find_photo([("U2", (), ("u2",))], settings, fallback=False)
    assert got is not None and got.id == "commons-1" and calls == ["openverse", "wikimedia"]
    assert providers._search("U2", settings) == [wall]               # the first provider's results, as before


def test_a_species_record_is_not_a_character(settings, monkeypatch):
    """Nov 24, render 209: "Acacia cyclops 452574694.jpg" (seed pods) went on a story about the X-Men's Cyclops."""
    from ftworthtv.images import providers
    pods = providers.PhotoCandidate(id="commons-9", url="https://x/a.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                                    source_url="https://commons.wikimedia.org/wiki/File:Acacia_cyclops_452574694.jpg", title="Acacia cyclops 452574694")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[pods]]))
    assert providers.find_photo([("Cyclops", ("statue", "inaturalist"), ("cyclops",))], settings, fallback=False) is None
    assert providers.find_photo([("Cyclops", ("statue",), ("cyclops",))], settings, fallback=False) is pods   # a nature story keeps it


def test_liminal_space_and_ai_images_are_not_photos():
    """Nov 24, render 210: "Toys R Us Backrooms Level.jpg" for a Toys "R" Us opening in Fort Worth."""
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    for name in ("Toys_R_Us_Backrooms_Level.jpg", "Liminal_mall_corridor.jpg", "AI-generated_storefront.png"):
        c = PhotoCandidate(id=name, url="u", credit="c", license="wikimedia-cc", provider="wikimedia",
                           source_url=f"https://commons.wikimedia.org/wiki/File:{name}", title=name.rsplit(".", 1)[0].replace("_", " "))
        assert not_a_photo(c), name


def test_another_places_grand_opening_is_not_this_one(settings, monkeypatch):
    """Nov 24, render 211: "NEX Atsugi Toys R Us Grand Opening" (Navy officers in Japan) for a Toys "R" Us opening in Fort Worth."""
    from ftworthtv.images import providers
    navy = providers.PhotoCandidate(id="commons-7", url="https://x/a.jpg", credit="c", license="wikimedia-pd", provider="wikimedia",
                                    source_url="https://commons.wikimedia.org/wiki/File:NEX_Atsugi_Toys_R_Us_Grand_Opening_(10104222).jpg",
                                    title="NEX Atsugi Toys R Us Grand Opening")
    store = providers.PhotoCandidate(id="commons-8", url="https://x/b.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                                     source_url="https://commons.wikimedia.org/wiki/File:Toys_R_Us_storefront.jpg", title="Toys R Us storefront")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[navy, store]]))
    story = "Iconic toy retailer Toys 'R' Us opens only standalone store in Fort Worth, at Tanger Outlets Fort Worth."
    assert providers.find_photo([("Toys R Us", (), ("toys r us",))], settings, fallback=False, story_text=story) is store
    assert providers.find_photo([("Toys R Us", (), ("toys r us",))], settings, fallback=False) is navy   # no story text: unchanged
    # Nov 24 (review Nov 25): the next file, "Toys R Us department in Macy's Center City Philadelphia", went out; an opening is
    # one place, and another location of the brand is not it
    macys = providers.PhotoCandidate(id="commons-9", url="https://x/c.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                                     source_url="https://commons.wikimedia.org/wiki/File:Toys_R_Us_department_in_Macy%27s_Center_City_Philadelphia.jpg",
                                     title="Toys R Us department in Macy's Center City Philadelphia")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[navy, macys, store]]))
    assert providers.find_photo([("Toys R Us", (), ("toys r us",))], settings, fallback=False, story_text=story) is store


def test_a_newsroom_photo_needs_a_named_photographer():
    """Nov 25, render 226: a former agency head's headshot in a Texas Tribune graphic came with no credit line."""
    from datetime import datetime, timezone
    from ftworthtv.models import Story
    from ftworthtv.images import named_credit
    st = Story(id="t", source="The Texas Tribune", source_kind="rss", title="x", summary="", url="https://x", published=datetime.now(timezone.utc))
    st.extra["page_credit"] = ""
    assert not named_credit(st)
    st.extra["page_credit"] = "The Texas Tribune"
    assert not named_credit(st)
    st.extra["page_credit"] = "Michael Cavazos for The Texas Tribune"
    assert named_credit(st)
    st2 = Story(id="r", source="Fort Worth Report", source_kind="rss", title="x", summary="", url="https://x", published=datetime.now(timezone.utc))
    st2.extra["page_credit"] = "Maria Crane | Fort Worth Report"
    assert named_credit(st2)


def test_a_strangers_portrait_is_never_the_picture(settings, monkeypatch):
    """Nov 25, render 227: "Annie E. Andrews, Esquire American Lawyer and Juvenile Justice Advocate" came back for "Juvenile
    Justice" on a story about Texas's former juvenile justice director, Shandra Carter."""
    from ftworthtv.images import providers
    stranger = providers.PhotoCandidate(id="commons-5", url="https://x/a.jpg", credit="c", license="wikimedia-cc", provider="wikimedia",
                                        source_url="https://commons.wikimedia.org/wiki/File:Annie_E._Andrews.jpg",
                                        title="Annie E. Andrews, Esquire American Lawyer and Juvenile Justice Advocate")
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[stranger]]))
    story = "Lavish European travel by Texas' ex-Juvenile Justice chief contributed to her exit. Shandra Carter led the agency."
    assert providers.find_photo([("Juvenile Justice", (), ("juvenile justice",))], settings, fallback=False, story_text=story) is None
    assert not providers.unnamed_person_photo("Amon G. Carter Stadium, 2017", "TCU", "TCU hosts Baylor")
    assert not providers.unnamed_person_photo("Ken Paxton by Gage Skidmore", "Ken Paxton", "Paxton drops lawsuits")


def test_a_community_is_never_searched_and_a_map_is_never_a_photo():
    """Nov 25: CBS News Texas's "From hustle to heritage: North Texas entrepreneurs hope to cash in on growing wave of Hispanic
    wealth builders" searched "Hispanic" and drew "Hispanic ancestry in Florida", a county map."""
    from ftworthtv.images.providers import _NOT_A_PHOTO_RE
    from ftworthtv.images.subject import plan_subject
    t = "From hustle to heritage: North Texas entrepreneurs hope to cash in on growing wave of Hispanic wealth builders"
    plan = plan_subject(t, "What's happening in Mesquite reflects a national trend in Hispanic wealth building.", "other")
    assert "Hispanic" not in plan.search_names
    assert _NOT_A_PHOTO_RE.search("Hispanic ancestry in Florida")
    assert _NOT_A_PHOTO_RE.search("Census 2020 population by county")
    assert not _NOT_A_PHOTO_RE.search("Amazon distribution center in Haslet")
    assert not _NOT_A_PHOTO_RE.search("Fort Worth Stockyards cattle drive")


def test_a_faith_is_never_searched_and_calligraphy_is_not_a_photo():
    """Nov 25: FOX 4's "North Texas politician blasts Northwest ISD over Islam lesson ..." searched "Islam" and drew "Arafatul
    Islam Ambigram", a calligraphy of a man's name."""
    from ftworthtv.images.providers import _NOT_A_PHOTO_RE
    from ftworthtv.images.subject import plan_subject
    t = "North Texas politician blasts Northwest ISD over Islam lesson; district reminds him he set the curriculum"
    plan = plan_subject(t, "State Board of Education member Brandon Hall criticized a World Geography lesson on Islam.", "community")
    assert "Islam" not in plan.search_names
    assert _NOT_A_PHOTO_RE.search("Arafatul Islam Ambigram")


def test_a_companys_building_is_not_its_news_and_a_bare_surname_gets_its_name():
    """Nov 25: CBS News Texas's "SpaceX gets FCC approval for 1 million satellites to build data centers in space" drew "SpaceX
    hangar at LC39A, Kennedy Space Center", and its caption kept "Musk responded by saying ..." without the first reference."""
    from ftworthtv.images.providers import facility_for_other_news
    from ftworthtv.writer import introduce_speakers
    story = "SpaceX gets FCC approval for 1 million satellites to build data centers in space, Brendan Carr says. The FCC ..."
    assert facility_for_other_news("SpaceX hangar at LC39A, Kennedy Space Center", story)
    assert not facility_for_other_news("Lockheed Martin Fort Worth plant", "Lockheed Martin to expand Fort Worth plant, adding 500 jobs")
    cap = "The FCC greenlit SpaceX's request to put 1 million satellites in space. Musk responded by saying, \"Much appreciated.\""
    text = "The FCC greenlit SpaceX's request, bringing CEO Elon Musk closer to his goal. Musk responded by saying, \"Much appreciated.\""
    assert "Elon Musk responded" in introduce_speakers(cap, text)


def test_a_series_label_is_not_the_subject_and_an_area_is_a_place():
    """Nov 30, render 395: the Fort Worth Report's "Made in Tarrant: Fort Worth-area roofing company looks to build trust with
    clients" searched "Made" (the body's "Made in Tarrant is an occasional Q&A series") and found a hockey-player sculpture in
    Windsor, Ontario; "Fort Worth-area" was searched as a name."""
    from ftworthtv.images.subject import entities, plan_subject, series_label
    title = "Made in Tarrant: Fort Worth-area roofing company looks to build trust with clients"
    body = ("Aaron Salter started Salter Exteriors Roofing & Remodeling 12 years ago. Editor’s note: Made in Tarrant is an "
            "occasional Q&A series on small businesses started in Tarrant County.")
    assert series_label(title, body) == "Made in Tarrant"
    assert "Made" not in entities(title, body)
    assert plan_subject(title, body, "business").search_names == []
    # a label the body does not call a series stays: it may be the subject
    assert series_label("TCU: Horned Frogs land top recruit", "TCU announced the commitment on Sunday.") is None
    assert "TCU" in entities("TCU: Horned Frogs land top recruit", "TCU announced the commitment on Sunday.")


def test_one_library_file_under_two_topics_is_one_photo(tmp_path):
    """Nov 30: the Sunday and Monday forecasts both went out with Downtown_Fort_Worth.jpg, filed once under "sunshine" and once
    under "skyline": the recently-used check compared the topic-prefixed ids and never saw the repeat."""
    from ftworthtv.state import State, photo_key
    assert photo_key("sunshine-lib-downtown-fort-worth-jpg") == photo_key("lib-downtown-fort-worth-jpg")
    assert photo_key("wikimedia-12345") == "wikimedia-12345"
    st = State(tmp_path / "s.json")
    st.data["used_photos"] = ["sunshine-lib-downtown-fort-worth-jpg"]
    assert st.photo_recently_used("lib-downtown-fort-worth-jpg")
    assert not st.photo_recently_used("lib-fort-worth-tx-skyline-from-i-35-w-img-7078-jpg")


def test_a_photo_of_someone_else_or_somewhere_else_is_refused():
    """Nov 30, render 410: NBC 5's Cedric Mullins signing drew "Evan Carter, Texas Rangers 9, Tampa Bay Rays 3" (Carter is the
    injured player the story mentions), and CultureMap's Fort Worth food events drew the Williamson County Courthouse lit for
    Christmas (Georgetown)."""
    from ftworthtv.images.library import avoid_words_for
    from ftworthtv.images.providers import other_person_photo
    h = "Texas Rangers finalize $3.75M, one-year deal with veteran CF Cedric Mullins"
    assert other_person_photo("Evan Carter, Texas Rangers 9, Tampa Bay Rays 3, Tropicana Field, St. Petersburg, Florida (53626731523).jpg", h)
    assert not other_person_photo("Cedric Mullins (52841234).jpg", h)
    assert not other_person_photo("Evan Carter at bat.jpg", "Rangers ace signs extension")         # the headline names no one
    assert not other_person_photo("Josh Jung 2024.jpg", "Texas Rangers beat Astros 5-3")
    avoid = avoid_words_for("Festive classes top 7 best food and drink events in Fort Worth this week")
    assert "williamson county" in avoid and "georgetown" in avoid
    assert "williamson county" not in avoid_words_for("Williamson County approves new jail in Georgetown")


def test_an_old_flickr_upload_is_not_a_current_picture():
    """Nov 30, renders 422 and 423: an American Airlines 737 in the livery retired in 2013 (Flickr id 7417125618), a 1970s cabin
    snapshot and a 2009 TCU game came through Openverse with no date taken."""
    from ftworthtv.images.providers import PhotoCandidate, flickr_upload_year, stale_photo
    def cand(url):
        return PhotoCandidate(id="x", url="https://live.staticflickr.com/x.jpg", credit="c", license="cc", provider="openverse", source_url=url)
    assert flickr_upload_year("https://www.flickr.com/photos/52457073@N08/7417125618") == 2012
    assert stale_photo(cand("https://www.flickr.com/photos/52457073@N08/7417125618"), year=2026)
    assert stale_photo(cand("https://www.flickr.com/photos/14549450@N03/3921988338"), year=2026)
    assert not stale_photo(cand("https://www.flickr.com/photos/someone/53700000000"), year=2026)       # a 2024 upload
    assert flickr_upload_year("https://commons.wikimedia.org/wiki/File:X.jpg") is None


def test_an_old_commons_page_by_curid_is_not_a_current_picture():
    """Nov 30, render 424: Openverse's copy of an American Airlines 757 in the livery retired in 2013, linked as
    commons.wikimedia.org/w/index.php?curid=123500 (uploaded about 2005)."""
    from ftworthtv.images.providers import PhotoCandidate, flickr_upload_year, stale_photo
    old = PhotoCandidate(id="x", url="https://upload.wikimedia.org/x.jpg", credit="c", license="cc", provider="openverse",
                         source_url="https://commons.wikimedia.org/w/index.php?curid=123500")
    new = PhotoCandidate(id="y", url="https://upload.wikimedia.org/y.jpg", credit="c", license="cc", provider="openverse",
                         source_url="https://commons.wikimedia.org/w/index.php?curid=148000000")
    assert flickr_upload_year(old.source_url) < 2010 and stale_photo(old, year=2026)
    assert not stale_photo(new, year=2026)


def test_a_culture_moment_takes_a_picture_of_the_moment_or_none(tmp_path):
    """Dec 1, render 429: the culture calendar's "The Stockyards in December is a whole vibe" (its moment: Christmas in the
    Stockyards) drew the Stock Yards arch under June-green trees, a file tagged with no season."""
    from datetime import date, datetime, timezone
    from pathlib import Path
    from ftworthtv.images import requiring
    from ftworthtv.images.library import names_any, pick
    from ftworthtv.sources.calendar import load_moments, moment_story
    root = Path(__file__).resolve().parents[1]
    words = "christmas|xmas|holiday|holidays|santa|wreath|wreaths|garland|garlands|ornament|ornaments|decorations|decorated|nativity"
    for _ in range(20):
        assert pick(root, ["stockyards"], month=12, title_words=words) is None       # no library file shows the Stockyards at Christmas
        december = pick(root, ["stockyards"], month=12)
        assert december is None or "entrance" not in december.id                       # the arch under summer trees stays out in winter
    assert names_any("File:Fort Worth Stockyards Christmas lights 2024.jpg", words)
    assert not names_any("File:Fort Worth Stock Yards Entrance Wiki (1 of 1).jpg", words)
    assert not names_any("File:Holidayinn Fort Worth.jpg", words)                       # whole words only
    assert requiring("Fort Worth Stockyards Christmas", words) == ("Fort Worth Stockyards Christmas", (), (words,))
    assert requiring(("Stockyards", ("rodeo",), ("stockyards",)), words) == ("Stockyards", ("rodeo",), ("stockyards", words))
    moment = next(m for m in load_moments(type("S", (), {"root": root})()) if m["slug"] == "stockyards-christmas")
    story = moment_story(moment, date(2026, 12, 1), 0, datetime(2026, 12, 1, 12, tzinfo=timezone.utc), "Fort Worth")
    assert story.source_kind == "culture" and "christmas" in story.extra["photo_words"]


def test_render_1482_a_greetings_capitals_name_no_one_its_moment_takes_its_beat(settings, tmp_path):
    """Dec 31, render 1482: the calendar's "Happy New Year Fort Worth 🎆" (New Year's Eve; photo words "fireworks|new year
    ...") was read as a named subject, "New Year Fort Worth", and the library, whose fireworks topic holds fireworks over North
    Texas, was never asked: the moment went without a picture all day. A greeting's moment takes the library topics of its own
    search phrase, held to its photo words; a place the library knows (the Stockyards at Christmas) stays the place."""
    from datetime import datetime, timezone
    import ftworthtv.images as images
    from ftworthtv.images.subject import plan_subject
    from ftworthtv.models import PostDraft
    from ftworthtv.sources.calendar import load_moments, moment_story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy

    now = datetime(2026, 12, 31, 16, 13, tzinfo=timezone.utc)
    moments = {m["slug"]: m for m in load_moments(settings)}

    def planned(slug):
        story = moment_story(moments[slug], now.date(), 0, now, "Fort Worth")
        story.category = moments[slug].get("category")
        copy, writer = write_copy(story, settings, now)
        return story, images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings,
                                        State(tmp_path / f"{slug}.json"), tmp_path / slug)

    story, nye = planned("nye")
    assert story.title == "Happy New Year Fort Worth 🎆" and plan_subject(story.title, story.summary, "events").mode == "search"
    assert nye is not None and nye.provider == "library" and nye.subject == "beat:fireworks", nye
    assert "fireworks" in str(nye.photo_id) and not any(w in str(nye.photo_id) for w in ("homecoming", "houston")), nye.photo_id
    for _ in range(10):                                 # every pick is a file of fireworks, never the game or Houston's skyline
        _, again = planned("nye")
        assert again.subject == "beat:fireworks" and not any(w in str(again.photo_id) for w in ("homecoming", "houston"))
    _, stockyards = planned("stockyards-christmas")      # no library file shows the Stockyards at Christmas (render 429)
    assert stockyards is None or stockyards.provider in ("card", "placeholder"), stockyards


def test_render_1484_the_pre_publish_check_reads_a_greetings_moment_as_the_planner_does(settings):
    """Dec 31, render 1484: the New Year moment came out of the render with the library's fireworks (render 1482's rule), and
    the queue held it: "photo does not show the subject: a beat photo (fireworks) cannot stand in for 'New Year Fort Worth'".
    The pre-publish check still read the greeting's capitals as a named subject. A moment with photo words is checked against
    the beats its own search phrase calls for, and only those; a news story with the same words is still held."""
    from datetime import datetime, timezone
    from pathlib import Path
    from ftworthtv.checks import photo_subject_problem
    from ftworthtv.models import ImageAsset, PostCopy, PostDraft, Story
    from ftworthtv.sources.calendar import load_moments, moment_story

    now = datetime(2026, 12, 31, 16, 13, tzinfo=timezone.utc)
    moments = {m["slug"]: m for m in load_moments(settings)}
    story = moment_story(moments["nye"], now.date(), 0, now, "Fort Worth")
    assert story.source_kind == "culture" and story.extra.get("photo_words") and story.extra.get("image_query")

    def draft(story, subject, category="events"):
        return PostDraft(story=story, copy=PostCopy(headline=story.title, caption=story.title, category=category),
                         writer="template", image=ImageAsset(path=Path("post.jpg"), credit="Photo: x via Wikimedia Commons "
                                                             "(CC BY 4.0)", license="cc-by-4.0", provider="library",
                                                             subject=subject))

    assert photo_subject_problem(draft(story, "beat:fireworks")) is None
    assert photo_subject_problem(draft(story, "beat:skyline")) is None          # its search phrase names the skyline too
    held = photo_subject_problem(draft(story, "beat:rodeo"))
    assert held and "moment calls for" in held, held                         # a beat the moment never asks for is held
    news = Story(id="nye-news", source="Example News", source_kind="rss", title=story.title, summary=story.summary,
                 url="https://example.com/nye")
    assert photo_subject_problem(draft(news, "beat:fireworks"))              # outside the calendar the old reading stands
    plain = Story(id="m", source=story.source, source_kind="culture", title=story.title, summary=story.summary,
                  url=story.url, extra={k: v for k, v in story.extra.items() if k != "photo_words"})
    assert photo_subject_problem(draft(plain, "beat:fireworks"))             # a moment without photo words is unchanged


def test_an_immigration_story_takes_no_web_photo(settings, now, tmp_path, monkeypatch):
    """Dec 1, render 431: KVUE's "Dallas County Sheriff signs controversial agreement with ICE" drew a Flickr photo of deputies
    at a traffic stop beside a man and a towed car."""
    import ftworthtv.images as images
    from ftworthtv.images import immigration_enforcement
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    assert immigration_enforcement("Dallas County Sheriff signs controversial agreement with ICE")
    assert immigration_enforcement("Tarrant County deportations rise under 287(g) program")
    assert not immigration_enforcement("Ice storm warning for North Texas") and not immigration_enforcement("Ice rink opens downtown")
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append(a) or None)
    settings.offline = False
    story = Story(id="ice", source="KVUE Austin", source_kind="rss", title="Dallas County Sheriff signs controversial agreement with ICE",
                  summary="Sheriff Marian Brown signed the agreement with little fanfare, documents published Monday show.",
                  url="https://www.kvue.com/article/x", published=now, category_hint="crime")
    story.category = "crime"
    copy, writer = write_copy(story, settings, now)
    images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls == []


def test_model_cars_and_dioramas_are_not_photographs():
    """Dec 1, render 433: the beat search "police car lights" found "Model cars of police cars in Saraba Abunai Deka.JPG" (two
    model cars in a display case under a Japanese film poster) for a Dallas gas station attack."""
    from ftworthtv.images.providers import PhotoCandidate, not_a_photo
    def cand(title):
        return PhotoCandidate(id="x", url="u", credit="c", license="cc", provider="wikimedia",
                              source_url="https://commons.wikimedia.org/wiki/" + title.replace(" ", "_"), title=title)
    assert not_a_photo(cand("File:Model cars of police cars in Saraba Abunai Deka.JPG"))
    assert not_a_photo(cand("File:Diecast Dallas police cruiser.jpg"))
    assert not_a_photo(cand("File:Lego police station diorama.jpg"))
    assert not not_a_photo(cand("File:Fort Worth Police car.jpg"))
    assert not not_a_photo(cand("File:Toys for Tots donation boxes.jpg"))            # a toy drive's toys are a picture of the drive


def test_a_crime_beat_never_searches_the_web(settings, now, tmp_path, monkeypatch):
    """Dec 1, renders 433 and 434: the crime beat's web search "police car lights night" found two model cars in a display
    case, then a crowd of strangers marching at night ("Police_car_lights.jpg"), for CBS's Dallas gas station attack."""
    import ftworthtv.images as images
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append(a) or None)
    settings.offline = False
    story = Story(id="gas", source="CBS News Texas", source_kind="rss",
                  title="Brutal attack on Dallas gas station worker caught on video sparks hate crime concerns",
                  summary="Dallas police arrested 29-year-old Roman Sanchez in connection with the attack.",
                  url="https://www.cbsnews.com/texas/news/x/", published=now, category_hint="crime")
    story.category = "crime"
    copy, writer = write_copy(story, settings, now)
    copy = copy.model_copy(update={"category": "crime"})
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls == [] and asset.provider in ("card", "placeholder")


def test_a_commons_file_with_no_named_author_is_not_used():
    """Dec 2, render 470: "File:Bad bunny red.jpg", a studio press portrait marked CC0 by "Unknown author Unknown author", was
    drafted for Deadline's "Spotify Wrapped 2026: Bad Bunny Top Global Artist For Record Fifth Year"."""
    from ftworthtv.images.providers import _candidates_from_pages, unknown_author
    assert unknown_author("Unknown author Unknown author") and unknown_author("Anonymous") and unknown_author("unknown photographer")
    assert not unknown_author("U.S. Navy") and not unknown_author("DerekAyala27") and not unknown_author("Unknown Mortal Orchestra fan")

    def page(artist):
        return {"query": {"pages": [{"pageid": 1, "title": "File:Bad bunny red.jpg", "imageinfo": [{
            "url": "https://upload.wikimedia.org/a.jpg", "width": 1200, "height": 1500,
            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Bad_bunny_red.jpg",
            "extmetadata": {"LicenseShortName": {"value": "CC0"}, "Artist": {"value": artist}}}]}]}}
    assert _candidates_from_pages(page("Unknown author Unknown author")) == []
    assert len(_candidates_from_pages(page("Jane Photographer"))) == 1


def test_a_holiday_trees_story_takes_a_picture_of_the_tree_or_none():
    """Dec 2, render 471: the Fort Worth Report's "84-foot Christmas tree arrives in Sundance Square for Fort Worth festivities"
    drew Sundance Square Plaza on a green spring day with no tree, and CultureMap's "DFW booms as No. 2 metro for most new
    apartments built in 2026" drew Trinity Metro's TEXRail station for "metro"."""
    import random
    from pathlib import Path
    from ftworthtv.images import requiring
    from ftworthtv.images.library import pick
    from ftworthtv.images.subject import HOLIDAY_TREE_WORDS, holiday_tree, plan_subject
    assert holiday_tree("84-foot Christmas tree arrives in Sundance Square for Fort Worth festivities")
    assert holiday_tree("Fort Worth's community tree lighting draws thousands")
    assert not holiday_tree("Sundance Square adds new restaurant")
    root = Path(__file__).resolve().parents[1]
    for seed in range(20):
        got = pick(root, ["sundance-square"], title_words=HOLIDAY_TREE_WORDS, rng=random.Random(seed))
        assert got is None or any(w in str(got.path).lower() for w in ("christmas", "tree", "holiday", "lights"))
    assert "christmas" in str(requiring("Sundance Square", HOLIDAY_TREE_WORDS)).lower()      # a provider file must name the tree
    apartments = plan_subject("DFW booms as No. 2 metro for most new apartments built in 2026",
                              "The Dallas-Fort Worth Metroplex leads as the No. 2 metro with the most new apartments.", "business")
    assert "transit" not in apartments.entity_topics
    assert "transit" in plan_subject("Trinity Metro adds new bus route in east Fort Worth", "Trinity Metro will add a route.",
                                     "community").entity_topics


def test_a_bare_institution_word_is_not_a_search_subject():
    """Dec 2, render 472: once "No. 2" was dropped, "metro" alone went to the photo search, which found Stockholm's Stadion
    metro station (a subway platform) for CultureMap's DFW apartments story."""
    from ftworthtv.images.subject import entities, plan_subject
    title = "DFW booms as No. 2 metro for most new apartments built in 2026"
    body = "The Dallas-Fort Worth Metroplex leads as the No. 2 metro with the most new apartments."
    assert "metro" not in entities(title, body)
    plan = plan_subject(title, body, "business")
    assert "metro" not in plan.search_names and plan.mode == "beat"
    # a named institution keeps its name
    assert plan_subject("Trinity Metro adds new bus route in east Fort Worth", "Trinity Metro will add a route.",
                        "community").primary == "Trinity Metro"


def test_a_downloaded_photo_is_turned_the_way_its_camera_says(tmp_path):
    """Dec 3, render 473: a phone photo of Globe Life Field stored on its side with an EXIF "rotate 90" tag came out sideways
    on the card, because the download saved the pixels as they lay and dropped the tag."""
    import base64
    import io
    from PIL import Image
    from ftworthtv.images.fetch import download_image
    im = Image.new("RGB", (40, 20), (200, 30, 30))
    exif = Image.Exif()
    exif[0x0112] = 6                                   # "rotate 90 clockwise to display"
    buf = io.BytesIO()
    im.save(buf, "JPEG", exif=exif.tobytes())
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    out = download_image(url, tmp_path / "photo")
    with Image.open(out) as got:
        assert got.size == (20, 40)                    # upright: portrait, as the camera held it


def test_another_citys_or_the_nations_institution_takes_no_fort_worth_stand_in(settings, now, tmp_path, monkeypatch):
    """Dec 3, render 479: KHOU's (HOUSTON) "Supreme Court weighs AR-15 bans. Here's how a Texas group is responding" drew the
    Tarrant County Courthouse through the word "court"."""
    import ftworthtv.images as images
    import ftworthtv.images.library as library
    from ftworthtv.images.subject import plan_subject
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Supreme Court weighs AR-15 bans. Here’s how a Texas group is responding"
    lead = ("The U.S. Supreme Court is weighing the constitutionality of semiautomatic rifle bans. HOUSTON — The U.S. Supreme Court "
            "heard arguments Wednesday over whether bans on AR-15s and similar semiautomatic rifles violate the Second Amendment.")
    assert "courthouse" not in plan_subject(title, lead, "politics").fallback_topics
    assert "courthouse" in plan_subject("Tarrant County court sentences Fort Worth man", "A Tarrant County jury ...", "crime").fallback_topics
    asked = []
    real = library.pick
    monkeypatch.setattr(library, "pick", lambda root, topics, **k: asked.append(list(topics)) or real(root, topics, **k))
    # an agency named with no city ("Sheriff") in a story told from Austin: the Fort Worth police car is not its picture
    for t, summary, cat in ((title, lead, "politics"),
                            ("Sheriff's office deputies arrest 3 after chase", "AUSTIN — Deputies arrested three people after a chase.", "crime")):
        story = Story(id=t[:8], source="KVUE Austin", source_kind="rss", title=t, summary=summary, url="https://www.kvue.com/x",
                      published=now, category=cat, extra={"scope": "texas"})
        copy, writer = write_copy(story, settings, now, force_template=True)
        draft = PostDraft(story=story, copy=copy, writer=writer)
        images.plan_image(draft, settings, State(tmp_path / "s.json"), tmp_path / "w")
        assert not (draft.image and draft.image.subject in ("topic:courthouse", "topic:police", "topic:city-hall"))
    assert not any(t in library.FORT_WORTH_ONLY for topics in asked for t in topics)


def test_render_649_a_universitys_photo_on_the_outlets_page_is_not_its_own(monkeypatch):
    """Dec 8, render 649: the Fort Worth Report's "UTA launches innovative AI-driven architecture research lab" came with the
    university's photo of its lab ("Credit: UT Arlington - Herschel Heath", CAPPA-AI-Lab-10082026_004.jpg), credited on our card
    as "Photo: UT Arlington - Herschel Heath / Fort Worth Report (CC BY-ND)"."""
    from ftworthtv.images import institution_credit, third_party_photo
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    monkeypatch.setattr(article, "fetch_article", lambda url: {"caption": "Credit: UT Arlington - Herschel Heath",
                                                                "credit": "UT Arlington - Herschel Heath"})
    s = Story(id="98684a6c290f7c38", source="Fort Worth Report", source_kind="rss",
              title="UTA launches innovative AI-driven architecture research lab", summary="",
              url="https://fortworthreport.org/2026/12/07/uta-launches-innovative-ai-driven-architecture-research-lab/",
              image_url="https://fortworthreport.org/wp-content/uploads/2026/12/CAPPA-AI-Lab-10082026_004.jpg", image_policy="source_image")
    assert third_party_photo(s)

    def credited(credit, source="Fort Worth Report"):
        story = Story(id="x", source=source, source_kind="rss", title="x", summary="", url="")
        story.extra["page_credit"] = credit
        return institution_credit(story)
    for theirs in ("UT Arlington - Herschel Heath", "Fort Worth ISD", "City of Fort Worth", "TCU Athletics",
                   "Cook Children's Health Care System", "University of Texas at Arlington", "Tarrant County College", "Kimbell Art Museum"):
        assert credited(theirs), theirs
    # the newsroom's own photographers (as the Fort Worth Report and the Texas Tribune credit them) are untouched
    for ours in ("Nicole Lopez", "Maria Crane | Fort Worth Report", "Mica Magday | Arlington Report", "Elvis Martinez-Cartagena",
                 "Patrick Banis | Fort Worth Report Documenters", "Uta Schmidt", ""):
        assert not credited(ours), ours
    assert not credited("Bob Daemmrich for The Texas Tribune", source="The Texas Tribune")


def test_render_652_a_districts_conference_takes_no_school_bus():
    """Dec 8, render 652: WFAA's "Arlington ISD welcoming educational leaders from dozens of districts to educational leadership
    conference" (three days of sessions for educators) was drafted with a Dell City ISD school bus as the district's picture."""
    from ftworthtv.images.library import SCHOOL_TOPICS, gathering_title, topics_for
    from ftworthtv.images.subject import plan_subject, subject_fits
    title = "Arlington ISD welcoming educational leaders from dozens of districts to educational leadership conference"
    body = "The three-day conference is centered around continuous learning as well as safety, wellness and belonging."
    assert gathering_title(title)
    plan = plan_subject(title, body, "community")
    assert not set(SCHOOL_TOPICS) & set(plan.fallback_topics + plan.entity_topics)
    assert not subject_fits(title, body, "community", "topic:school-bus")[0]
    assert not set(SCHOOL_TOPICS) & set(topics_for(f"{title} {body}", "community", "local", title=title))
    for other in ("Keller ISD hosts STEM summit for students", "Fort Worth ISD teachers gather for annual convention",
                  "Northwest ISD workshop trains new principals", "Arlington ISD hosts college and career expo"):
        p = plan_subject(other, "", "community")
        assert not set(SCHOOL_TOPICS) & set(p.fallback_topics + p.entity_topics), other
        assert not set(SCHOOL_TOPICS) & set(topics_for(other, "community", "local", title=other)), other
    # a district's own news keeps its bus, and so does a gathering about buses; a building's name and a news conference
    # (where the news is told) are no gatherings
    for keep in ("Fort Worth ISD board votes to close 18 schools", "Arlington ISD bus drivers attend safety conference"):
        assert "school-bus" in plan_subject(keep, "", "community").fallback_topics, keep
        assert "school-bus" in topics_for(keep, "community", "local", title=keep), keep
    assert not gathering_title("Fort Worth ISD superintendent holds news conference on test scores")
    assert not gathering_title("Fort Worth Convention Center expansion gets council approval")


def test_render_665_a_partner_stations_photo_on_the_outlets_page_is_not_its_own(monkeypatch):
    """Dec 8, render 665: the Fort Worth Report carried KERA News' "Tarrant Democratic commissioners break quorum amid vote to
    honor outgoing Republican leaders" (by Penelope Rivera | KERA News) with KERA's file photo of the commissioners from a
    meeting last year, credited on the page "(Yfat Yossifor | KERA)" and on our card "Photo: Yfat Yossifor | KERA / Fort Worth
    Report (CC BY-ND)"; skipped: the Report's CC terms cover its own photographers, and a station's photo is never ours."""
    from ftworthtv.images import newsroom_credit, third_party_photo
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    caption = ("Commissioners Roderick Miles Jr. and Alisa Simmons, and County Judge Tim O'Hare during a meeting last year. "
               "(Yfat Yossifor | KERA)")
    monkeypatch.setattr(article, "fetch_article", lambda url: {"caption": caption, "credit": "Yfat Yossifor | KERA"})
    s = Story(id="1c6eb9ae5d070b77", source="Fort Worth Report", source_kind="rss",
              title="Tarrant Democratic commissioners break quorum amid vote to honor outgoing Republican leaders", summary="",
              url="https://fortworthreport.org/2026/12/08/tarrant-democratic-commissioners-break-quorum-amid-vote-to-honor-"
                  "outgoing-republican-leaders/",
              image_url="https://fortworthreport.org/wp-content/uploads/2026/12/hu7a3063-2048x1366-1.jpg", image_policy="source_image")
    assert third_party_photo(s) and newsroom_credit(s) == "KERA"

    def credited(credit, source="Fort Worth Report", caption=""):
        story = Story(id="x", source=source, source_kind="rss", title="x", summary="", url="")
        story.extra["page_credit"], story.extra["page_caption"] = credit, caption
        return newsroom_credit(story)
    for theirs in ("Fort Worth Star-Telegram Collection", "Juan Figueroa | The Dallas Morning News", "NBC 5", "Jane Doe | WFAA",
                   "Smiley N. Pool/Dallas Morning News", "Jason Garza for The Texas Tribune", "Keren Carrión | KERA News"):
        assert credited(theirs), theirs
    assert credited("Jane Doe | Fort Worth Report", source="The Texas Tribune")          # the Report's photo is not the Tribune's
    assert credited("", caption="The commissioners at the dais. (Keren Carrión | KERA)")  # the caption's closing credit
    # the newsroom's own photographers, its sister site and its Documenters stay; so do names that merely look like a station's
    for ours in ("Maria Crane | Fort Worth Report", "Mica Magday | Arlington Report", "Patrick Banis | Fort Worth Report Documenters",
                 "Nicole Lopez", "Michael Fox", "Kera Smith", "Christine Vo", ""):
        assert not credited(ours), ours
    for ours in ("Shelby Tauber for The Texas Tribune", "Bob Daemmrich for The Texas Tribune", "Eddie Gaspar/The Texas Tribune"):
        assert not credited(ours, source="The Texas Tribune"), ours
    # a newsroom named in what the caption says is not who took the photo
    assert not credited("Nicole Lopez", caption="Simmons told KERA News she hopes meetings will be calmer. (Nicole Lopez | Fort Worth Report)")


def test_render_672_a_closing_credit_line_is_read_whole(monkeypatch):
    """Dec 8, render 672: the Fort Worth Report's "Bill seeks to shut off water projects 50 years in planning, including Marvin
    Nichols" led with KERA's 2021 photo of a Northeast Texas timber farm; the page's credit line gave "Keren Carrión" (the "|"
    ends a credit), the caption closed "(Keren Carrión | KERA News) Credit: Keren Carrión | KERA News", and our card said "Photo:
    Keren Carrión / Fort Worth Report (CC BY-ND)". Skipped by hand: a station's photo is never ours."""
    from ftworthtv.images import newsroom_credit, third_party_photo
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    caption = ("Timber farms, such as this one pictured in June 2021, are found throughout Northeast Texas, where harvesting and "
               "selling hardwood and pine trees is the livelihood of many. (Keren Carrión | KERA News) Credit: Keren Carrión | KERA News")
    monkeypatch.setattr(article, "fetch_article", lambda url: {"caption": caption, "credit": "Keren Carrión"})
    s = Story(id="e65da197d009a31d", source="Fort Worth Report", source_kind="rss",
              title="Bill seeks to shut off water projects 50 years in planning, including Marvin Nichols", summary="",
              url="https://fortworthreport.org/2026/12/08/bill-seeks-to-shut-off-water-projects-50-years-in-planning-including-"
                  "marvin-nichols/", image_policy="source_image")
    assert third_party_photo(s) and newsroom_credit(s) == "KERA"   # read through the page, as the render does

    def credited(credit, caption, source="Fort Worth Report"):
        story = Story(id="x", source=source, source_kind="rss", title="x", summary="", url="")
        story.extra["page_credit"], story.extra["page_caption"] = credit, caption
        return newsroom_credit(story)
    assert credited("Keren Carrión", "Pine trees in Titus County. Credit: Keren Carrión | KERA News")     # the line alone
    assert credited("Jane Doe", "The dais. (Jane Doe | The Dallas Morning News) Photo credit: Jane Doe | The Dallas Morning News")
    # the Report's own photographers stay, whatever the caption says about a station
    for ours in ("Council members listen. (Cristian ArguetaSoto | Fort Worth Report) Credit: Cristian ArguetaSoto | Fort Worth Report",
                 "Simmons told KERA News she hopes meetings will be calmer. (Nicole Lopez | Fort Worth Report) Credit: Nicole Lopez | "
                 "Fort Worth Report",
                 "A Documenters volunteer takes notes. Credit: Patrick Banis | Fort Worth Report Documenters",
                 "The crowd at the KERA studio open house. Credit: Maria Crane | Fort Worth Report"):
        assert not credited("x", ours), ours


def test_render_680_a_family_name_in_quotes_is_a_private_person_never_a_beat(settings, now, tmp_path, monkeypatch):
    """Dec 9, render 680: FOX 4's "North Texas family launches website to find kidney donor for 'Uncle Mike'" drew a Dallas
    skyline: the quoted name was cut like a work's title and the beat filled in."""
    from ftworthtv import images
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "North Texas family launches website to find kidney donor for 'Uncle Mike'"
    body = ("The family of a North Texas man is turning to social media and a new website in hopes of finding a kidney donor. "
            "Mike McAuliffe has had diabetes since he was a child, which led to kidney failure.")
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append(a) or None)
    settings.offline = False
    story = Story(id="kidney", source="FOX 4 Dallas-Fort Worth", source_kind="rss", title=title, summary=body,
                  url="https://www.fox4news.com/news/north-texas-family-launches-website-find-kidney-donor-uncle-mike", published=now)
    story.category = "politics"                                 # as render 680 filed it: the politics beat is the skyline
    story.extra["scope"] = "dfw"
    copy, writer = write_copy(story, settings, now)
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset is None or asset.provider == "card", asset.subject   # no skyline, no namesake: the writer skips it
    assert calls == []
    from ftworthtv.images.subject import entities, kin_name, plan_subject, private_person, provider_queries
    assert "Uncle Mike" in entities(title, body)
    plan = plan_subject(title, body, "community")
    assert plan.private and plan.entity_topics == [] and provider_queries(plan, title, "community", people_allowed=True) == []
    assert private_person("Grandma Rose", "Fort Worth family asks for help finding 'Grandma Rose'")
    assert private_person("Baby Liam", "Arlington family raises money for 'Baby Liam' surgery")
    # a chain's name is possessive: "Papa John's" and "Uncle Julio's" are businesses, searched as before
    assert not kin_name("Papa John's") and not kin_name("Uncle Julio's")
    assert not plan_subject("Papa John's opens its first Fort Worth store in a decade", "", "business").private


def test_render_773_a_captions_closing_credit_names_the_reports_photographer(settings, now, tmp_path, monkeypatch):
    """Dec 11, render 773: the Fort Worth Report's "Arlington ISD renewed a district of innovation plan. What does that mean for
    schools?" led with its own photo of the district's boardroom sign, the caption closing "(Maria Crane | Fort Worth
    Report/CatchLight Local/Report for America)" and the page giving no credit line. The photo was taken for an uncredited one
    and the card fell back to a library school bus at an Army post's school. Held back by hand for a re-render."""
    import ftworthtv.images as images
    from PIL import Image
    from ftworthtv.images import caption_credit, named_credit, photo_credit_line
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    caption = ("Arlington ISD trustees voted to approve a slew of state law exemptions on Dec. 10, 2026. (Maria Crane | Fort Worth "
               "Report/CatchLight Local/Report for America)")
    story = Story(id="bbdfe9a1bcf0a0be", source="Fort Worth Report", source_kind="rss",
                  title="Arlington ISD renewed a district of innovation plan. What does that mean for schools?",
                  summary="Proposals on class size and planning periods led to scrutiny of the plan. Trustees and AISD officials said "
                          "their purposes were misinterpreted.",
                  url="https://fortworthreport.org/2026/12/11/arlington-isd-renewed-a-district-of-innovation-plan-what-does-that-"
                      "mean-for-schools/",
                  published=now, image_url="https://fortworthreport.org/wp-content/uploads/2026/12/0120-AISDMeetingFile-MC-02-2-"
                                           "scaled-1-300x200.jpg",
                  image_credit="Photo: Fort Worth Report", image_license="cc-by-nd", image_policy="source_image",
                  extra={"feed_title": "Fort Worth Report", "scope": "local", "social_tag": "@FortWorthReport",
                         "page_caption": caption, "page_credit": ""})
    assert named_credit(story)
    assert photo_credit_line(story) == "Maria Crane | Fort Worth Report/CatchLight Local/Report for America"
    photo = tmp_path / "aisd.jpg"
    Image.new("RGB", (900, 600), (200, 200, 200)).save(photo)
    downloads, searches = [], []
    monkeypatch.setattr(images, "_download", lambda url, dest, headers=None: downloads.append(url) or photo)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: searches.append(a) or None)
    settings.offline = False
    copy, writer = write_copy(story, settings, now)
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset.provider == "source" and downloads and not searches
    assert asset.credit == "Photo: Maria Crane | Fort Worth Report/CatchLight Local/Report for America (CC BY-ND)"

    def closing(caption, source="Fort Worth Report", line=""):
        s = Story(id="x", source=source, source_kind="rss", title="x", summary="", url="", published=now)
        s.extra["page_caption"], s.extra["page_credit"] = caption, line
        return s
    for ours in ("Council members listen. (Cristian ArguetaSoto | Fort Worth Report)",
                 "The Ryanwood home. (David Moreno | Fort Worth Report)",
                 "Lights at the parade. Credit: (Maria Crane | Fort Worth Report/CatchLight Local/Report for America)",
                 "The trustees at the dais. Credit: Mica Magday | Arlington Report"):
        assert named_credit(closing(ours)), ours
    assert named_credit(closing("Graduates cheer. (Jason Garza for The Texas Tribune)", source="The Texas Tribune"))
    # no name, or not the outlet's: no proof the photo is the outlet's own
    for theirs in ("The dais. (Fort Worth Report/CatchLight Local/Report for America)", "The new campus. (Courtesy of Arlington ISD)",
                   "The board room. (File)", "The commissioners at the dais. (Keren Carrión | KERA)",
                   "Maria Crane of the Fort Worth Report took this picture at the dais.", ""):
        assert not named_credit(closing(theirs)), theirs
        assert not caption_credit(closing(theirs)) or "Fort Worth Report/CatchLight" in theirs, theirs
    # a credit line on the page still comes first
    assert photo_credit_line(closing("The dais. (Maria Crane | Fort Worth Report)", line="Nicole Lopez")) == "Nicole Lopez"


def test_render_959_a_file_photo_of_a_town_the_story_never_names_is_not_its_picture(settings, now, tmp_path, monkeypatch):
    """Dec 17, render 959: the Texas Tribune's "Texas saw slowest population growth since 1988 amid immigration crackdown" led
    with the file photo from its October story on Sabinal's mayor, captioned "Sabinal is a small town near Uvalde, about 60
    miles west of San Antonio.": the town's main street, "Welcome to SABINAL" painted on a wall. The article never names
    Sabinal, and on the card the statewide census story read as that town's. Held back by hand for a re-render (`retry:`)."""
    import ftworthtv.images as images
    from PIL import Image
    from ftworthtv.images import other_place_photo
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    caption = "Sabinal is a small town near Uvalde, about 60 miles west of San Antonio. Brenda Bazán for The Texas Tribune"
    story = Story(id="1d43213ac5266169", source="The Texas Tribune", source_kind="rss",
                  title="Texas saw slowest population growth since 1988 amid immigration crackdown",
                  summary="Texas gained more residents than any other state, despite more people leaving the state than moving here. "
                          "Nationally, population growth also slowed. Texas added 188,429 residents between July 1, 2025 and July 1, "
                          "2026, the most of any state, according to census figures released Thursday.",
                  url="https://feeds.texastribune.org/link/16799/17571801/texas-population-growth-slowed-2026", published=now,
                  image_url="https://i0.wp.com/www.texastribune.org/wp-content/uploads/2026/10/20261006-Sabinal-Mayor-BB-01.jpg",
                  image_credit="Photo: Brenda Bazán for The Texas Tribune", image_license="republish-ok",
                  image_policy="source_image",
                  extra={"feed_title": "The Texas Tribune", "scope": "texas", "social_tag": "@TexasTribune",
                         "page_caption": caption, "page_credit": "Brenda Bazán for The Texas Tribune"})
    assert other_place_photo(story) == "Sabinal"
    photo = tmp_path / "sabinal.jpg"
    Image.new("RGB", (900, 600), (200, 200, 200)).save(photo)
    downloads = []
    monkeypatch.setattr(images, "_download", lambda url, dest, headers=None: downloads.append(url) or photo)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    settings.offline = False
    copy, writer = write_copy(story, settings, now)
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset is None or asset.provider != "source"
    assert not any("Sabinal" in u for u in downloads)

    def told(title, cap, summary=""):
        s = Story(id="x", source="Fort Worth Report", source_kind="rss", title=title, summary=summary, url="", published=now)
        s.extra["page_caption"] = cap
        return s
    # the town's own story keeps the photo, whether the headline or the summary names it
    assert not other_place_photo(told("Sabinal's mayor steps down after six years", caption))
    assert not other_place_photo(told("A small town's mayor steps down", caption, summary="Sabinal's mayor said Monday ..."))
    # a "Welcome to" sign makes the place the subject too
    assert other_place_photo(told("Rural Texas keeps losing residents", "A mural reads Welcome to Sabinal on the town's main street."))
    assert not other_place_photo(told("Colleyville City Council considering pet resort permit",
                                      "A mural on the side of a commercial building in Colleyville, photographed Feb. 13, 2026, "
                                      "welcomes visitors. (Scott Nishimura | Fort Worth Report)"))
    # a photo of homes, a street or a campus that merely says where it was taken is the beat, as before
    for cap in ("Streetlights begin to turn on as evening descends on a Round Rock neighborhood on Dec. 13, 2023.",
                "Construction at a data center site in Milam County on May 4, 2026. Leila Saidane for The Texas Tribune",
                "The city of Fort Worth originally purchased the property at 512 W. 4th St., pictured Dec. 7, 2026.",
                "This is a small town in West Texas.", ""):
        assert not other_place_photo(told("Texas Republicans spent billions lowering property taxes", cap)), cap


def test_render_1024_a_photo_that_names_no_author_is_not_used():
    """Dec 19, render 1024: CBS News Texas's "North Texas families trade Christmas traditions for holiday getaways" drew
    "File:Cable-suspended footbridge at DFW terminal D.JPG", marked public domain on Commons with an empty author field, so
    the card's credit read "Photo: Wikimedia Commons contributor via Wikimedia Commons (Public domain)"."""
    from ftworthtv.images.providers import NO_AUTHOR, _candidates_from_pages, _clean_artist, parse_openverse, unknown_author
    assert _clean_artist("") == NO_AUTHOR and _clean_artist("No machine-readable author provided.") == NO_AUTHOR
    assert unknown_author("") and unknown_author(NO_AUTHOR) and unknown_author("Unknown author")
    assert not unknown_author("Michael Barera") and not unknown_author("DerekAyala27")
    assert not unknown_author(_clean_artist("No machine-readable author provided. Tokoroten assumed (based on copyright claims)."))

    def page(meta):
        return {"query": {"pages": [{"pageid": 202375, "title": "File:Cable-suspended footbridge at DFW terminal D.JPG", "imageinfo": [{
            "url": "https://upload.wikimedia.org/a.jpg", "width": 2048, "height": 1536,
            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Cable-suspended_footbridge_at_DFW_terminal_D.JPG",
            "extmetadata": {"LicenseShortName": {"value": "Public domain"}, **meta}}]}]}}
    assert _candidates_from_pages(page({})) == []
    assert _candidates_from_pages(page({"Artist": {"value": ""}})) == []
    assert _candidates_from_pages(page({"Artist": {"value": "No machine-readable author provided."}})) == []
    kept = _candidates_from_pages(page({"Artist": {"value": "<a href='//commons.wikimedia.org/wiki/User:Jane_Doe'>Jane Doe</a>"}}))
    assert len(kept) == 1 and kept[0].credit == "Photo: Jane Doe via Wikimedia Commons (Public domain)"

    def result(creator):
        return {"results": [{"id": "x1", "license": "cc0", "url": "https://live.staticflickr.com/a.jpg", "width": 2000, "height": 1500,
                             "creator": creator, "source": "flickr", "foreign_landing_url": "https://www.flickr.com/photos/x/1",
                             "title": "DFW Airport Terminal D"}]}
    assert parse_openverse(result(None)) == [] and parse_openverse(result("")) == [] and parse_openverse(result("unknown")) == []
    assert [c.credit for c in parse_openverse(result("Jane Doe"))] == ["Photo: Jane Doe (CC0) via Flickr"]


def test_render_1027_a_film_sets_street_is_not_the_character(settings, monkeypatch):
    """Dec 19, render 1027: IGN's Avengers: Doomsday fan-theory piece searched "Spider-Man" and drew "Movie set of Spider-Man
    Brand New Day (2025) (1).jpg", a crowd behind barriers on a Glasgow street, with no Spider-Man in it."""
    from ftworthtv.images import providers
    story = ("What Exactly Is Going on With Spider-Man in Avengers: Doomsday? New fan theories suggest a different way to interpret "
             "a key sequence that happens early in Marvel Studios' latest release, Avengers: Doomsday.")
    assert providers.film_set_photo("movie set of spider-man brand new day (2025) (1).jpg", story)
    for f in ("Filming of Dallas (2012 TV series) at Southfork.jpg", "On the set of Walker in Austin.jpg",
              "Location shoot for Landman, Fort Worth.jpg", "Spider-Man film set, Glasgow 2025.jpg"):
        assert providers.film_set_photo(f, "Landman's second season premieres on Paramount+"), f
    filming = ("Landman crews filming in downtown Fort Worth this week",
               "The Taylor Sheridan series is shooting scenes on Main Street through Friday, the city said.")
    assert not providers.film_set_photo("Location shoot for Landman, Fort Worth.jpg", " ".join(filming))
    for f in ("Sundance Square Plaza at night.jpg", "TV tower in Cedar Hill.jpg", "Set of drums at Billy Bob's.jpg"):
        assert not providers.film_set_photo(f, story), f

    set_photo = providers.PhotoCandidate(
        id="commons-172300173", url="https://upload.wikimedia.org/a.jpg", credit="Photo: S. Perquin via Wikimedia Commons (CC BY-SA 4.0)",
        license="wikimedia-cc", provider="wikimedia",
        source_url="https://commons.wikimedia.org/wiki/File:Movie_set_of_Spider-Man_Brand_New_Day_(2025)_(1).jpg",
        title="Movie set of Spider-Man Brand New Day (2025) (1)", width=2400, height=3600)
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[set_photo]]))
    assert providers.find_photo("Spider-Man", settings, story_text=story, fallback=False) is None


def test_render_1371_a_stadium_file_taken_at_another_event_stands_in_only_for_that_event():
    """Dec 27, render 1371: NBC 5's Brad Sham milestone story (the Jaguars visit AT&T Stadium, so the stadium may stand in) drew
    the library's "2017 Cotton Bowl Classic AT&T Stadium", WISCONSIN painted in the end zone. A stadium file whose title names
    an event shows that event: only a story that names it, and the year in the file's title, takes it."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import event_file_mismatch, pick
    root = Path(__file__).resolve().parents[1]
    cotton = "File:2017 Cotton Bowl Classic AT&T Stadium.jpg"
    sham = ("Brad Sham in elite company, calls 1,000th Dallas Cowboys game. Sham, at 77 the voice of the Cowboys for 48 years, "
            "will call his 1,000th NFL game when the Jaguars visit AT&T Stadium.")
    assert event_file_mismatch(cotton, sham)
    assert event_file_mismatch(cotton, "Texas and Ohio State meet in the 2027 Cotton Bowl Classic at AT&T Stadium")  # another year
    assert not event_file_mismatch(cotton, "A look back at Wisconsin's win in the 2017 Cotton Bowl Classic")
    assert not event_file_mismatch("File:Arlington June 2020 2 (AT&T Stadium).jpg", sham)          # the building itself
    assert not event_file_mismatch("File:AT&T Stadium Inside (Dec 2025).jpg", sham)
    assert event_file_mismatch("File:NRG Stadium, LEAGUES CUP 2024 TIGRES INTER MIAMI.jnp.jpg", "Texans host the Colts at NRG Stadium")
    for seed in range(40):                                  # the stadium's own files still stand in for its home games
        got = pick(root, ["att-stadium"], text=sham, month=12, rng=random.Random(seed))
        assert got is not None and "cotton-bowl" not in str(got.path), got



def test_render_1425_a_generic_topics_game_or_city_file_stands_in_only_for_that_game_or_city():
    """Dec 29, render 1425: CultureMap's "Fort Worth cheers as a top-10 Texas destination for New Year's Eve" drew the fireworks
    topic's "14497-Homecoming Football vs McMurray-0189" (a homecoming football game in Commerce, fireworks in one corner), its
    credit printed as "Texas A&amp;M"; the topic's other December file was "Fireworks over Houston, Texas (LOC)", Houston's
    skyline. Outside a stadium's, a school's or a team's topic a game's file takes only a story that names the sport, and a
    file whose scene is another city only a story that names the city."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import clean_credit, game_file_mismatch, pick, scene_city_mismatch
    root = Path(__file__).resolve().parents[1]
    nye = ("Fort Worth cheers as a top-10 Texas destination for New Year's Eve. Fort Worth is rocking as Texas' No. 4 city to "
           "ring in the new year.")
    commerce = "File:14497-Homecoming Football vs McMurray-0189 (15541823907).jpg"
    houston = "File:Fireworks over Houston, Texas (LOC).jpg"
    assert game_file_mismatch(commerce, nye)
    assert not game_file_mismatch(commerce, "Fireworks cap the homecoming football game")
    assert not game_file_mismatch("File:TCTX Fireworks Condensed.png", nye)
    assert game_file_mismatch("File:Knicks vs. Spurs watch party.jpg", "A downtown watch party for New Year's Eve")
    assert not game_file_mismatch("File:Knicks vs. Spurs watch party.jpg", "Fans pack a watch party for Game 1")
    assert scene_city_mismatch(houston, nye)
    assert not scene_city_mismatch(houston, "Houston rings in 2027 with fireworks downtown")
    assert scene_city_mismatch("File:Fireworks above downtown Austin.jpg", nye)
    assert scene_city_mismatch("File:The Dallas skyline at night.jpg", nye)
    for f in ("File:Downtown Fort Worth Skyline.jpg", "File:Fireworks over Dallas-Fort Worth.jpg",
              "File:July 4, 2026 fireworks in Flower Mound.jpg", "File:Fuel pumps at a gas station in Cleveland, Tennessee.jpg"):
        assert not scene_city_mismatch(f, nye), f
    for seed in range(40):                                  # December leaves the fireworks collage, a place no reader knows
        got = pick(root, ["fireworks"], text=nye, month=12, rng=random.Random(seed))
        assert got is not None and "tctx" in got.path.name, got
    assert clean_credit("Photo: Texas A&amp;M University-Commerce Marketing Communications Photography via Wikimedia Commons "
                        "(CC BY 2.0)") == ("Photo: Texas A&M University-Commerce Marketing Communications Photography via "
                                           "Wikimedia Commons (CC BY 2.0)")

def test_render_1370_a_protest_photo_is_not_the_film_and_a_box_office_story_searches_its_own_film(settings, monkeypatch):
    """Dec 27, render 1370: IGN's "Avengers: Doomsday Keeps Top Spot in Theaters at $1.5 Billion Total but Falls Behind
    Spider-Man in Weekend 2 at the Box Office" found no picture of Doomsday, went on to search "Spider-Man" (the film it
    trails) and drew a Commons file of a man in a Spider-Man suit grabbing a sign amid a scuffle at Minneapolis City Hall."""
    from ftworthtv.images import providers
    from ftworthtv.images.subject import plan_subject
    title = ("Avengers: Doomsday Keeps Top Spot in Theaters at $1.5 Billion Total but Falls Behind Spider-Man in Weekend 2 "
             "at the Box Office")
    lead = ("Avengers: Doomsday kept its top spot in theaters after reaching an estimated $1.5 billion worldwide in its second "
            "weekend, but has fallen behind the pace set by Spider-Man: Brand New Day earlier this year.")
    story = f"{title} {lead}"
    scuffle = "file:spider-man grabs sign amid scuffle, minneapolis city hall.jpg Spider-Man Grabs Sign Amid Scuffle, Minneapolis City Hall"
    assert providers.protest_photo(scuffle, story)
    for f in ("Protesters outside the Tarrant County Courthouse, 2020.jpg", "Counter-protesters at the Texas Capitol.jpg",
              "Anti-war rally in Dallas.jpg", "Riot police in Minneapolis.jpg", "Demonstrators march downtown.jpg"):
        assert providers.protest_photo(f, story), f
    # a story about a protest takes a protest's picture; other files are not protests
    rally = "Protesters rally outside Tarrant County Courthouse over jail deaths. Dozens gathered Saturday."
    assert not providers.protest_photo("Protesters outside the Tarrant County Courthouse, 2020.jpg", rally)
    for f in ("Fort Worth Stockyards in March 2024.jpg", "Rally car at Texas Motor Speedway.jpg",
              "White picket fence in Fort Worth.jpg", "Spider-Man balloon, Macy's Thanksgiving Day Parade 2025.jpg",
              "Rangers rally in the ninth at Globe Life Field.jpg"):
        assert not providers.protest_photo(f, story), f
    assert not providers.protest_photo("Riot Games headquarters.jpg", "Riot Games opens a Dallas office")

    found = providers.PhotoCandidate(
        id="commons-198069504", url="https://upload.wikimedia.org/a.jpg",
        credit="Photo: a Commons uploader via Wikimedia Commons (CC BY-SA 4.0)", license="wikimedia-cc", provider="wikimedia",
        source_url="https://commons.wikimedia.org/wiki/File:Spider-Man_Grabs_Sign_Amid_Scuffle,_Minneapolis_City_Hall.jpg",
        title="Spider-Man Grabs Sign Amid Scuffle, Minneapolis City Hall", width=3000, height=2000)
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[found]]))
    assert providers.find_photo("Spider-Man", settings, story_text=story, fallback=False) is None

    # the box-office story searches the film it names first, never the film it trails
    plan = plan_subject(title, lead, "culture")
    assert plan.primary == "Doomsday" and "Spider-Man" not in plan.entities, plan
    # (only a box-office headline: the same names without the takings are both searched, as before)
    assert "Spider-Man" in plan_subject("Avengers: Doomsday Keeps Top Spot in Theaters but Falls Behind Spider-Man in Weekend 2",
                                        lead, "culture").entities


def test_render_1029_an_airport_search_does_not_take_the_commuter_train(settings, monkeypatch):
    """Dec 19, render 1029: CBS's holiday-getaways story searched "DFW Airport terminal" and drew "TEXRail DFW Airport Terminal
    B Nov 2019 2.jpg", a commuter train at the airport's rail station: the transit beat's picture, not air travel."""
    from ftworthtv.images import providers
    story = ("North Texas families trade Christmas traditions for holiday getaways DFW Airport expects 4.8 million holiday "
             "travelers. With Christmas a week away, the holiday travel season is already underway in North Texas.")
    assert providers.rail_for_air_travel("TEXRail DFW Airport Terminal B Nov 2019 2.jpg", "DFW Airport terminal", story)
    for f in ("DART Orange Line at DFW Airport Station.jpg", "Skylink train at DFW Terminal D.jpg",
              "Trinity Railway Express at CentrePort station.jpg", "Love Field people mover, 2023.jpg"):
        assert providers.rail_for_air_travel(f, "DFW Airport", story), f
    for f in ("Cable-suspended footbridge at DFW terminal D.JPG", "Luggage trolleys at DFW Terminal E.jpg",
              "American Airlines 777 at DFW.jpg", "Dartmouth Street terminal.jpg", "Tre Cime from the airport.jpg"):
        assert not providers.rail_for_air_travel(f, "DFW Airport terminal", story), f
    # a story about the rail, or a search for it, keeps the train
    assert not providers.rail_for_air_travel("TEXRail DFW Airport Terminal B Nov 2019 2.jpg", "DFW Airport terminal",
                                             "TEXRail adds late trips to DFW Airport for holiday travelers")
    assert not providers.rail_for_air_travel("DART Silver Line at DFW Terminal B.jpg", "DFW Airport terminal",
                                             "DART's Silver Line opens with service to DFW Airport's Terminal B")
    assert not providers.rail_for_air_travel("TEXRail DFW Airport Terminal B Nov 2019 2.jpg", "TEXRail train", story)
    assert not providers.rail_for_air_travel("TEXRail at T&P Station.jpg", "Fort Worth Central Station", story)

    train = providers.PhotoCandidate(
        id="commons-83838948", url="https://upload.wikimedia.org/b.jpg", credit="Photo: Danazar via Wikimedia Commons (CC BY-SA 4.0)",
        license="wikimedia-cc", provider="wikimedia",
        source_url="https://commons.wikimedia.org/wiki/File:TEXRail_DFW_Airport_Terminal_B_Nov_2019_2.jpg",
        title="TEXRail DFW Airport Terminal B Nov 2019 2", width=4000, height=2667)
    monkeypatch.setattr(providers, "_search_each", lambda q, s: iter([[train]]))
    assert providers.find_photo("DFW Airport terminal", settings, story_text=story, fallback=False) is None


_DIMON_PAGE = (
    '<html><head><meta property="og:image" content="https://i0.wp.com/fortworthreport.org/u/Dimon-MP-scaled.jpg?fit=2560%2C1697&amp;ssl=1">'
    '</head><body><article>'
    '<figure class="post-thumbnail"><img src="https://i0.wp.com/fortworthreport.org/u/Dimon-MP-scaled.jpg?fit=1200%2C795&amp;ssl=1" '
    'data-orig-file="https://i0.wp.com/fortworthreport.org/u/Dimon-MP-scaled.jpg?fit=2560%2C1697&amp;ssl=1">'
    '<figcaption><span>Jamie Dimon, CEO of JPMorganChase, center, and James Litinsky, CEO of MP Materials, right, tour MP Materials '
    'magnet production at its Independence facility in Fort Worth on Dec. 17, 2026. (Courtesy | MP Materials) </span></figcaption></figure>'
    '<p>Jamie Dimon, the longtime CEO of New York-based JPMorganChase, is bullish on North Texas, and the bank is continuing to commit '
    'resources to growing its presence here.</p>'
    '<figure class="wp-block-image"><a href="https://fortworthreport.org/?form=NewsMatch2026">'
    '<img src="https://i0.wp.com/fortworthreport.org/u/FW-Report-6.png?resize=1200%2C400&#038;ssl=1"></a></figure>'
    '<figure class="alignleft size-large"><img data-orig-file="https://i0.wp.com/fortworthreport.org/u/20261217_115227-1-scaled.jpg?fit=2560%2C1920&amp;ssl=1" '
    'src="https://i0.wp.com/fortworthreport.org/u/20261217_115227-1.jpg?resize=1024%2C768&#038;ssl=1">'
    '<figcaption>Jamie Dimon, CEO of JPMorganChase, speaks to reporters during a visit to North Texas on Dec. 17, 2026. '
    '(Bob Francis | Fort Worth Report)</figcaption></figure></article></body></html>')


def test_render_1089_the_pages_own_later_photo_of_the_subject_stands_in_for_a_courtesy_lead(monkeypatch):
    """Dec 20, render 1089: the Fort Worth Report's "JPMorgan CEO bullish on Fort Worth, Texas with growing presence" led with
    MP Materials' photo, "(Courtesy | MP Materials)", and showed its own photo of Jamie Dimon speaking to reporters further
    down the page, "(Bob Francis | Fort Worth Report)": the story waited for a picture its page already had, and the lead's
    credit line was read from the later photo's caption."""
    from ftworthtv.images import named_credit, take_later_photo, third_party_photo
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    figs = article.page_figures(_DIMON_PAGE, "https://fortworthreport.org/x/")
    assert [f["image"] for f in figs] == [          # every captioned photo, full size; the donation banner has no caption
        "https://i0.wp.com/fortworthreport.org/u/Dimon-MP-scaled.jpg?fit=2560%2C1697&ssl=1",
        "https://i0.wp.com/fortworthreport.org/u/20261217_115227-1-scaled.jpg?fit=2560%2C1920&ssl=1"]
    info = article.parse_article(_DIMON_PAGE, "https://fortworthreport.org/x/")
    assert info["credit"] == "MP Materials"         # the lead's own credit, never the next caption's photographer
    assert info["figures"] == figs
    monkeypatch.setattr(article, "fetch_article", lambda url: info)
    s = Story(id="0bb6e734fb7a0c3c", source="Fort Worth Report", source_kind="rss",
              title="JPMorgan CEO bullish on Fort Worth, Texas with growing presence",
              summary="Jamie Dimon, the longtime CEO of New York-based JPMorganChase, is bullish on North Texas.",
              url="https://fortworthreport.org/x/", image_url="https://i0.wp.com/fortworthreport.org/u/Dimon-MP-scaled.jpg",
              image_policy="source_image", image_license="cc-by-nd")
    assert take_later_photo(s, "business")
    assert s.image_url == "https://i0.wp.com/fortworthreport.org/u/20261217_115227-1-scaled.jpg?fit=2560%2C1920&ssl=1"
    assert s.extra["page_credit"] == "Bob Francis | Fort Worth Report" and s.image_credit == "Photo: Bob Francis | Fort Worth Report"
    assert not third_party_photo(s) and named_credit(s)
    assert not take_later_photo(s, "business")      # the photo taken is the outlet's own: nothing more to swap


def test_render_1089_a_later_photo_must_be_the_outlets_own_and_show_the_headlines_subject():
    from ftworthtv.images import own_later_photo, take_later_photo
    from ftworthtv.models import Story
    lead = ("Jamie Dimon, CEO of JPMorganChase, center, and James Litinsky, CEO of MP Materials, right, tour MP Materials magnet "
            "production at its Independence facility in Fort Worth on Dec. 17, 2026. (Courtesy | MP Materials)")

    def story(*captions):
        s = Story(id="j", source="Fort Worth Report", source_kind="rss", title="JPMorgan CEO bullish on Fort Worth, Texas with growing presence",
                  summary="", url="https://fortworthreport.org/j/", image_url="https://fortworthreport.org/lead.jpg", image_policy="source_image")
        s.extra.update(page_caption=lead[:240], page_credit="MP Materials",
                       page_figures=[{"image": "https://fortworthreport.org/lead.jpg", "caption": lead}] +
                                    [{"image": f"https://fortworthreport.org/{i}.jpg", "caption": c} for i, c in enumerate(captions)])
        return s

    assert own_later_photo(story("Jamie Dimon, CEO of JPMorganChase, speaks to reporters. (Bob Francis | Fort Worth Report)"),
                           "JPMorgan CEO")["image"] == "https://fortworthreport.org/0.jpg"
    for caption in ("Crescent Offices West rises in the Cultural District. (Bob Francis | Fort Worth Report)",   # not the subject
                    "Jamie Dimon, CEO of JPMorganChase, speaks in Dallas. (Courtesy | JPMorganChase)",          # not the outlet's
                    "Jamie Dimon, CEO of JPMorganChase, speaks in Dallas. (Yfat Yossifor | KERA)",             # another newsroom's
                    "Jamie Dimon, CEO of JPMorganChase, speaks in Dallas. (Fort Worth Report)",               # no photographer named
                    "Jamie Dimon, CEO of JPMorganChase, at the bank's 2024 meeting. (AP | Fort Worth Report)"):  # a wire photo
        assert own_later_photo(story(caption), "JPMorgan CEO") is None, caption
    assert own_later_photo(story("Jamie Dimon, CEO of JPMorganChase. (Bob Francis | Fort Worth Report)"), "") is None   # no subject
    # the lead itself is never its own stand-in, and a lead the outlet can share is kept
    assert own_later_photo(story(), "JPMorgan CEO") is None
    own = story("Jamie Dimon, CEO of JPMorganChase, speaks to reporters. (Bob Francis | Fort Worth Report)")
    own.extra.update(page_caption="Jamie Dimon tours the plant. (Bob Francis | Fort Worth Report)", page_credit="Bob Francis | Fort Worth Report")
    assert not take_later_photo(own, "business") and own.image_url == "https://fortworthreport.org/lead.jpg"


def test_render_1096_a_named_work_takes_its_own_picture_its_stage_or_none(settings, tmp_path, monkeypatch):
    """Dec 20, render 1096: Deadline's "'Avengers: Doomsday': All The Box Office Records Broken & Milestones" was drafted with
    the movie beat's one file, 4DX motion seats in a cinema in Tønsberg, Norway, the fourth time those seats stood in for a
    named film or series (Nov 23 "'Lil Kev'", Nov 28 "'Sunrise On The Reaping'", Dec 11 "'From'"). A headline that names a
    work takes the work's own picture, its stage, or none: never the theater seats, the TV remote, the turntable or the
    festival crowd, and never the city view or holiday decoration that comes next."""
    from datetime import datetime, timezone

    import ftworthtv.images as images
    from ftworthtv.images.library import WORK_STAND_INS, names_a_work, topics_for
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    avengers = "‘Avengers: Doomsday’: All The Box Office Records Broken & Milestones"
    for work in (avengers, "‘From’ Wraps Filming For Fifth & Final Season",
                 "'Lil Kev' Ends Up Behind Bars In Season 2 Trailer For Kevin Hart Animated Series",
                 "Experience the Nativity like never before ‘Mystery of Magi’s Gold’ in FW this weekend",
                 "Netflix’s ‘Saturn Return’ to close Sundance", "How ‘A Charlie Brown Christmas’ Became the Best-Selling Jazz Album of All Time"):
        assert names_a_work(work), work
    for remark in ("'Bronco busters': Texas trolls Boise State after College Football Playoff win",
                   "'Coach's decision': Cowboys WR Pickens benched for opening series of loss",
                   "‘It wrote itself’: How a Fort Worth dog and a child found a home in each other",
                   "Avengers sequel breaks box office records", "Fort Worth's 'reload' rather than rebuild"):
        assert not names_a_work(remark), remark
    lead = "A list of all the records Disney/Marvel's 'Avengers: Doomsday' broke at the box office and other milestones."
    for category, scope in (("culture", "national"), ("other", "national"), ("other", "local"), ("events", "local")):
        assert topics_for(f"{avengers} {lead}", category, scope, title=avengers) == [], (category, scope)
    for title in ("Netflix’s ‘Saturn Return’ to close Sundance", "‘Chad Powers’ Renewed for Third and Final Season by Hulu",
                  "Alan Jackson’s ‘Last Show’ Live Album Makes Top 10 Debut",
                  "Chase Infiniti, Denée Benton to Lead ‘Natasha, Pierre & The Great Comet’ Benefit Concert (Exclusive)",
                  "How ‘A Charlie Brown Christmas’ Became the Best-Selling Jazz Album of All Time",
                  "'Crazy In Love' at Super Bowl LXI? Beyoncé could join Jay-Z at halftime"):
        got = topics_for(title, "other", "local", title=title)
        assert not set(got) & (WORK_STAND_INS | {"skyline", "downtown", "sundance-square", "skyline-night", "christmas", "nfl"}), (title, got)
    # its stage stays, and a view the headline names
    assert "bass-hall" in topics_for("'The Nutcracker' returns to Bass Hall", "events", "local", title="'The Nutcracker' returns to Bass Hall")
    elf = "Sundance Square hosts free 'Elf' movie night on the plaza"
    got = topics_for(elf, "events", "local", title=elf)
    assert "sundance-square" in got and "movies" not in got, got
    # with no work named, the beats are what they were: a theater story takes the theater, a Netflix story the TV
    assert "movies" in topics_for("Movie theaters see record holiday crowds", "other", "national", title="Movie theaters see record holiday crowds")
    assert "streaming" in topics_for("Netflix raises prices again", "business", "national", title="Netflix raises prices again")

    # the draft itself: no library stand-in and no web search, so no picture (culture takes no text card)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    settings.offline = False
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False
    # (Netflix's headline plans as an institution, whose fallback is the library's TV remote: dropped in plan_image too)
    saturn = "Netflix’s ‘Saturn Return,’ Starring Rachel Brosnahan, Charles Melton and Will Poulter, Lands Sundance Closing Night Slot"
    for i, (title, summary) in enumerate(((avengers, lead), (saturn, "The Netflix film will close the festival."))):
        story = Story(id=f"w{i}", source="Deadline", source_kind="rss", title=title, summary=summary,
                      url=f"https://deadline.com/2026/12/w{i}/", published=datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc),
                      category_hint="culture", extra={"scope": "national"})
        story.category = "culture"
        copy, writer = write_copy(story, settings, datetime(2026, 12, 21, 4, 13, tzinfo=timezone.utc))
        copy = copy.model_copy(update={"category": "culture"})
        asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / f"s{i}.json"), tmp_path / f"w{i}")
        assert asset is None or asset.provider != "library", (title, asset.provider, asset.subject, asset.photo_id)


def test_render_1098_a_charitys_holiday_deed_takes_no_holiday_decoration(settings, tmp_path, monkeypatch):
    """Dec 21, render 1098: CBS News Texas's "Fort Worth nonprofit fills 1,000 Christmas stockings in honor of founder's late
    brother" (the Thomas Effect's stockings for people experiencing homelessness) was drafted for 7:16 am with the library's
    only Christmas file, a lit gift-box decoration on a square in Warsaw: the third Fort Worth story it stood in for (Dec 9,
    homes in lights; Dec 18, restaurants open on Christmas Day). A nonprofit or a charity at work, people in need or without a
    home, and stockings, gift bags or care packages being filled are a deed, and a holiday decoration is no picture of it."""
    from datetime import datetime, timezone

    import ftworthtv.images as images
    from ftworthtv.images.library import topic_excluded, topics_for
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Fort Worth nonprofit fills 1,000 Christmas stockings in honor of founder's late brother"
    lead = ("In honor of her late brother, Rachel Phillips and the Thomas Effect are spreading holiday cheer across Fort Worth. "
            "Over the weekend, they filled 1,000 Christmas stockings with snacks, hygiene products, and pet essentials.")
    for deed in (title, "Church volunteers stuff 500 Christmas stockings for foster kids",
                 "Fort Worth mission helps families in need make Christmas special",
                 "Operation Care helps Dallas homeless neighbors, families in need in the spirit of Christmas",
                 "Arlington charity packs 300 care packages before Christmas",
                 "Angel Tree gifts reach children of incarcerated parents by Christmas"):
        assert topic_excluded("christmas", deed), deed
        assert "christmas" not in topics_for(deed, "community", "local", title=deed), deed
    assert topics_for(f"{title} {lead}", "community", "local", title=title) == []
    # Christmas itself, and a story with no deed in it, keep the holiday's picture
    for holiday in ("Fort Worth lights its Christmas tree in Sundance Square", "Could AI ruin Santa for kids this Christmas?",
                    "Hang your Christmas stockings early this year", "Christmas lights display returns to Fort Worth Botanic Garden"):
        assert not topic_excluded("christmas", holiday), holiday
    assert "christmas" in topics_for("Could AI ruin Santa for kids this Christmas?", "other", "national",
                                     title="Could AI ruin Santa for kids this Christmas?")

    # the draft itself: no library decoration (a community story takes no text card, so it waits for a picture)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    settings.offline = False
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False
    story = Story(id="stockings", source="CBS News Texas", source_kind="rss", title=title, summary=lead,
                  url="https://www.cbsnews.com/texas/news/fort-worth-nonprofit-fills-1000-christmas-stockings/",
                  published=datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc), category_hint="community", extra={"scope": "local"})
    story.category = "community"
    copy, writer = write_copy(story, settings, datetime(2026, 12, 21, 12, 12, tzinfo=timezone.utc))
    copy = copy.model_copy(update={"category": "community"})
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset is None or asset.provider != "library", (asset.provider, asset.subject, asset.photo_id)


def test_dec21_review_sundance_alone_is_the_film_festival_and_the_warsaw_gift_box_shows_gifts():
    """Dec 21 (morning review), two probes of the library. "Fort Worth film premieres at Sundance" planned Sundance Square, the
    downtown skyline and the night skyline: "Sundance" without "Square" or "Plaza", beside a film, a festival, a premiere or
    the Institute, is the film festival in Park City, Utah, and a film there takes its own picture or none. The library's only
    Christmas file, a lit gift-box decoration on a square in Warsaw in front of a palace, was drafted for three Fort Worth
    stories and right for none (Dec 9 homes in lights, Dec 18 restaurants open on Christmas Day, Dec 21 a charity's
    stockings): it goes only with a story about gifts."""
    from pathlib import Path

    from ftworthtv.images.library import load_library, pick, sundance_festival, topic_excluded, topics_for
    from ftworthtv.images.subject import plan_subject
    root = Path(__file__).resolve().parents[1]
    views = {"sundance-square", "skyline", "downtown", "skyline-night"}
    for title, body in (("Fort Worth film premieres at Sundance",
                         "A film made in Fort Worth will premiere at the Sundance Film Festival in January."),
                        ("Fort Worth filmmaker's documentary selected for Sundance",
                         "The documentary was one of 12 picked for the festival's lineup."),
                        ("Robert Redford's Sundance Institute names Fort Worth native to film lab", "")):
        assert sundance_festival(f"{title} {body}") and topic_excluded("sundance-square", f"{title} {body}"), title
        got = topics_for(f"{title} {body}", "culture", "local", title=title)
        assert not set(got) & views, (title, got)
        assert "sundance-square" not in plan_subject(title, body, "culture").entity_topics, title
    # the plaza downtown keeps its picture, and so does a festival story whose headline names a city view
    for title in ("Sundance Square hosts free 'Elf' movie night on the plaza", "Sundance Square to host New Year's Eve celebration",
                  "84-foot Christmas tree arrives in Sundance Square for Fort Worth festivities"):
        assert not sundance_festival(title), title
        assert "sundance-square" in topics_for(title, "events", "local", title=title), title
        assert "sundance-square" in plan_subject(title, "", "events").entity_topics, title
    skyline = "Sundance film shot against the Fort Worth skyline premieres in Park City"
    assert "skyline" in topics_for(skyline, "culture", "local", title=skyline)
    assert not sundance_festival("Fort Worth's Christmas tree lighting in Sundance draws thousands")   # no film, no festival

    warsaw = "lib-big-christmas-present-21881450133-jpg"
    box = next(e for e in load_library(root) if e["id"] == warsaw)
    assert box["only_when"] and "warsaw" in box["note"].lower()
    for text in ("Best Fort Worth-area neighborhoods and homes for 2026 Christmas lights",
                 "Could AI ruin Santa for kids this Christmas?", "Christmas lights display returns to Fort Worth Botanic Garden",
                 "Best Fort Worth restaurants to dine out on Christmas Day 2026 Leaving the cooking to someone else on Christmas Day "
                 "can be a true gift."):
        got = pick(root, ["christmas"], text=text, month=12)
        assert got is None or got.id != warsaw, text
    for text in ("Texans plan to spend more on Christmas gifts this year, survey finds",
                 "Last-minute holiday gift ideas as Christmas nears"):
        got = pick(root, ["christmas"], text=text, month=12)
        assert got is not None, text                 # a story about gifts still has a picture of one


def test_render_1101_a_prize_scam_takes_no_lottery_ticket():
    """Dec 21, render 1101: NBC 5's (the Dallas Morning News's) "Texans losing millions annually from prize & lottery scams,
    analysis shows" was drafted with the library's "Filling lottery ticket" (a hand marking a Finnish Lotto slip): a scam that
    promises a prize is fraud, and a real ticket being played is no picture of it. A jackpot or a winner keeps the ticket."""
    from ftworthtv.images.library import topic_excluded, topics_for
    title = "Texans losing millions annually from prize & lottery scams, analysis shows"
    lead = "Since 2022, Texans have reported over $100M in losses, FTC data shows, as AI-fueled fraud grows more sophisticated."
    assert topic_excluded("lottery", f"{title} {lead}")
    assert topics_for(f"{title} {lead}", "business", "texas", title=title) == []
    for scam in ("Fake lottery winners scammed out of $40K, Arlington police say", "Sweepstakes fraud ring targets Tarrant seniors"):
        assert "lottery" not in topics_for(scam, "business", "local", title=scam), scam
    for game in ("Powerball jackpot climbs to $1.2 billion", "Fort Worth woman wins $1 million Lotto Texas jackpot"):
        assert "lottery" in topics_for(game, "business", "texas", title=game), game


def test_render_1178_a_scratch_off_takes_no_draw_games_play_slip():
    """Dec 23, render 1178: WFAA's "North Texas resident claims $2.5 million Texas Lottery scratch ticket prize" was drafted
    with the library's only lottery picture, a hand marking a Finnish Lotto play slip: a scratch-off is an instant ticket
    scratched at the counter, and a draw game's slip (another country's, its Finnish print readable on the card) is no
    picture of it. The story searches for the Texas Lottery instead; a draw game's jackpot or winner keeps the lottery topic
    (render 1379: never the Finnish slip, which now goes only with Finland's lottery)."""
    from ftworthtv.images.library import topic_excluded, topics_for
    from ftworthtv.images.subject import plan_subject
    title = "North Texas resident claims $2.5 million Texas Lottery scratch ticket prize"
    lead = ("The anonymous winner from Trinidad claimed the second of four available top prizes in the Lucky 7 Multiplier "
            "game. A Trinidad, Texas, resident has claimed a $2.5 million top prize from a Texas Lottery scratch ticket.")
    assert topic_excluded("lottery", f"{title} {lead}")
    assert "lottery" not in topics_for(f"{title} {lead}", "other", "dfw", title=title)
    plan = plan_subject(title, lead, "other")
    assert "lottery" not in plan.entity_topics and "lottery" not in plan.fallback_topics, plan
    for scratch in ("Fort Worth woman wins $1 million Texas Lottery scratch-off prize", "Arlington man's $5 scratcher pays $3 million",
                    "Keller couple claims top prize in instant game", "Scratch off ticket bought in Hurst wins $1 million"):
        assert "lottery" not in topics_for(scratch, "other", "local", title=scratch), scratch
    for game in ("Powerball jackpot climbs to $1.2 billion", "Mega Millions winning ticket sold in Arlington",
                 "Lotto Texas jackpot hits $50 million", "Fort Worth woman wins $1 million Lotto Texas jackpot"):
        assert "lottery" in topics_for(game, "other", "texas", title=game), game


def test_render_1379_a_finnish_lotto_slip_is_never_the_texas_lottery():
    """Dec 28, render 1379: KVUE's "Big Texas Lottery change goes into effect on Jan. 1, 2027" (age checks on every ticket sold
    from Jan. 1) was drafted with the library's only lottery picture, "Filling lottery ticket 20180215.jpg": a hand marking a
    Finnish Lotto play slip, its Finnish and Swedish print readable on the card. Render 1178 kept the slip for a draw game's
    jackpot, but it is Finland's lottery whatever the game: it now goes only with a story about Finland's, and a Texas
    Lottery story searches for its own picture or goes without."""
    import random
    from pathlib import Path
    from ftworthtv.images.library import pick, topics_for
    root = Path(__file__).resolve().parents[1]
    title = "Big Texas Lottery change goes into effect on Jan. 1, 2027"
    text = f"{title} A new rule mandates age verification when someone buys a lottery ticket."
    assert "lottery" in topics_for(text, "other", "texas", title=title)        # still the lottery's story ...
    for story in (text, "Powerball jackpot climbs to $1.2 billion", "Mega Millions winning ticket sold in Arlington",
                  "Fort Worth woman wins $1 million Lotto Texas jackpot"):
        for seed in range(10):
            got = pick(root, ["lottery"], text=story, month=12, rng=random.Random(seed))
            assert got is None or "filling-lottery-ticket" not in str(got.path), (story, got.path)   # ... never Finland's slip
    got = pick(root, ["lottery"], text="Finland's Veikkaus Lotto jackpot rolls over to 10 million euros", month=12,
               rng=random.Random(0))
    assert got is not None and "filling-lottery-ticket" in str(got.path)

def test_render_1102_a_bakery_takes_no_barbecue_plate(settings, tmp_path, monkeypatch):
    """Dec 21, render 1102: the Fort Worth Report's "Made in Tarrant: Colleyville bakery rises to the occasion making bread,
    creating community" (GrainRoot Sourdough Breads and Pastry; the Report's photos were the bakery's courtesy photos) was
    drafted for 8:06 am with "Barbecue from Terry Black's", a brisket tray at another restaurant, found by the food desk's default
    search ("Texas barbecue plate"). A bakery, a restaurant or a dish takes its own picture or none: the barbecue plate stands only
    for a story that names barbecue."""
    from datetime import datetime, timezone

    import ftworthtv.images as images
    from ftworthtv.images import _BARBECUE_RE
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import DEFAULT_IMAGE_QUERIES, write_copy
    for bbq in ("Fort Worth barbecue joint lands on Texas Monthly's top 50", "Goldee's BBQ brisket", "a new smokehouse opens",
                "Arlington pitmaster wins", "burnt ends and smoked meats"):
        assert _BARBECUE_RE.search(bbq), bbq
    for other in ("Colleyville bakery rises to the occasion making bread", "Tex-Mex restaurant opens in Keller",
                  "Fort Worth taco truck", "a new coffee shop on Magnolia"):
        assert not _BARBECUE_RE.search(other), other

    searches = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: searches.append(a) or None)
    settings.offline = False
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False
    now = datetime(2026, 12, 21, 13, 52, tzinfo=timezone.utc)

    def plan(title, summary):
        story = Story(id="food", source="Fort Worth Report", source_kind="rss", title=title, summary=summary,
                      url="https://fortworthreport.org/2026/12/21/x/", published=datetime(2026, 12, 21, 13, 30, tzinfo=timezone.utc),
                      category_hint="food", extra={"scope": "local", "feed_title": "Fort Worth Report"})
        story.category = "food"
        copy, writer = write_copy(story, settings, now)
        copy = copy.model_copy(update={"category": "food", "image_query": DEFAULT_IMAGE_QUERIES["food"]})
        searches.clear()
        images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
        return [str(q) for call in searches for q in (call[0] if isinstance(call[0], list) else [call[0]])]

    bakery = plan("Made in Tarrant: Colleyville bakery rises to the occasion making bread, creating community",
                  "GrainRoot began operating at local farmers markets in 2023. Radu Cornea previously baked bread for friends and "
                  "family. The hobby garnered attention — and demand. So the native of Romania decided to start GrainRoot Sourdough "
                  "Breads and Pastry, a bakery based in Colleyville.")
    assert not any("barbecue" in q.lower() for q in bakery), bakery
    # a barbecue story keeps the food desk's default search
    brisket = plan("New barbecue spot opens in north Fort Worth", "The smokehouse serves brisket, ribs and sausage six days a week.")
    assert any("barbecue plate" in q.lower() for q in brisket), brisket


def test_render_1137_a_long_captions_closing_credit_is_read_from_its_figure(settings, now, tmp_path, monkeypatch):
    """Dec 22, render 1137: the Fort Worth Report's "Benbrook High School drill team leader makes 'space for everyone' on and off
    the field" led with its own photo of Laila Marie Myles at her dance studio, the 287-character caption closing "(Brian Hayes
    for the Fort Worth Report)". The page reader keeps the lead caption's first 240 characters, so the credit was cut off, the
    photo counted as uncredited, and the card fell back to the library's Dell City ISD school bus. Held back by hand for a
    re-render. The lead caption's credit is read from the page figure that carries the caption whole."""
    import ftworthtv.images as images
    from PIL import Image
    from ftworthtv.images import (caption_credit, closing_credit, full_caption, named_credit, newsroom_credit, photo_credit_line,
                                  third_party_photo)
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    whole = ("Laila Marie Myles, photographed at Artistry Elite Dance on Nov. 3, 2026, in Fort Worth, is a senior at Benbrook High "
             "School. She serves as senior lieutenant for the Emerald Line Drill Team while competing in high-level dance programs "
             "and balancing dual credit coursework. (Brian Hayes for the Fort Worth Report)")
    lead = "https://i0.wp.com/fortworthreport.org/wp-content/uploads/2026/12/26113_BH_18u18_Laila8.jpg?fit=2560%2C1699&ssl=1"
    story = Story(id="b9a07cfa4dc2b5fe", source="Fort Worth Report", source_kind="rss",
                  title="Benbrook High School drill team leader makes ‘space for everyone’ on and off the field",
                  summary="Laila Marie Myles, a senior at Benbrook High School, was named to the Junior Achievement of the Chisholm "
                          "Trail’s 18 Under 18. Laila Marie Myles has performed more dances than she can remember, but one from her "
                          "sophomore year stays with her. The routine, set to “Let Me Think About It,” mixed pom, hip-hop and jazz "
                          "on the field with her Benbrook High School drill team.",
                  url="https://fortworthreport.org/2026/12/22/benbrook-high-school-drill-team-leader-makes-space-for-everyone-on-"
                      "and-off-the-field/",
                  published=now, image_url="https://fortworthreport.org/wp-content/uploads/2026/12/26113_BH_18u18_Laila8-300x199.jpg",
                  image_credit="Photo: Fort Worth Report", image_license="cc-by-nd", image_policy="source_image",
                  extra={"feed_title": "Fort Worth Report", "scope": "local", "social_tag": "@FortWorthReport",
                         "page_caption": whole[:240], "page_credit": "", "page_figures": [{"image": lead, "caption": whole}]})
    assert full_caption(story) == whole and closing_credit(story) == "Brian Hayes for the Fort Worth Report"
    assert named_credit(story) and not third_party_photo(story)
    assert photo_credit_line(story) == caption_credit(story) == "Brian Hayes for the Fort Worth Report"
    photo = tmp_path / "laila.jpg"
    Image.new("RGB", (900, 600), (200, 200, 200)).save(photo)
    downloads, searches = [], []
    monkeypatch.setattr(images, "_download", lambda url, dest, headers=None: downloads.append(url) or photo)
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: searches.append(a) or None)
    settings.offline = False
    copy, writer = write_copy(story, settings, now)
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset.provider == "source" and downloads and not searches
    assert asset.credit == "Photo: Brian Hayes for the Fort Worth Report (CC BY-ND)"

    def cut(closing, figure=None):
        text = whole.rsplit(" (", 1)[0] + f" ({closing})"
        s = Story(id="x", source="Fort Worth Report", source_kind="rss", title="x", summary="", url="", published=now)
        s.extra.update(page_caption=text[:240], page_credit="", page_figures=[{"image": lead, "caption": figure or text}])
        return s
    # a long caption's closing courtesy or partner credit counts the same as a short one's
    assert third_party_photo(cut("Courtesy of Artistry Elite Dance")) and not named_credit(cut("Courtesy of Artistry Elite Dance"))
    assert newsroom_credit(cut("Yfat Yossifor | KERA")) == "KERA" and third_party_photo(cut("Yfat Yossifor | KERA"))
    # another figure's caption is another photo's credit
    other = cut("Brian Hayes for the Fort Worth Report", figure="A crowd at the plaza. (Brian Hayes for the Fort Worth Report)")
    assert full_caption(other) == other.extra["page_caption"] and not named_credit(other)


def test_render_1138_a_lower_case_word_in_a_file_title_is_not_the_name(settings):
    """Dec 22, render 1138: Deadline's "UK Cinema Chain Vue Mulls $2B Sale ..." searched the chain's name and drew Commons'
    "Lausanne, Basilique Notre-Dame du Valentin (vue ouest).jpg", a Swiss basilica: the file's "vue" is French for "view", in
    lower case in a title that capitalizes its names. The name the story spells with a capital must be a name in the file too."""
    from ftworthtv.images.providers import PhotoCandidate, common_word_only, find_photo, lower_case_word
    import ftworthtv.images.providers as prov
    story = "Vue, Europe's biggest cinema operator, is courting sale interest after a box office bounce."
    basilica = PhotoCandidate(id="a", provider="wikimedia", url="u", credit="c", license="cc-by-4.0",
                              source_url="https://commons.wikimedia.org/wiki/File:Lausanne,_Basilique_Notre-Dame_du_Valentin_(vue_ouest).jpg",
                              title="Lausanne, Basilique Notre-Dame du Valentin (vue ouest)")
    cinema = PhotoCandidate(id="b", provider="wikimedia", url="u", credit="c", license="cc-by-sa-4.0",
                            source_url="https://commons.wikimedia.org/wiki/File:Vue_cinema,_Leicester_Square.jpg",
                            title="Vue cinema, Leicester Square")
    orig = prov._search_each
    try:
        prov._search_each = lambda *a, **k: iter([[basilica, cinema]])
        got = find_photo([("Vue", (), ("vue",))], settings, fallback=False, story_text=story)
    finally:
        prov._search_each = orig
    assert got is not None and got.id == "b"
    assert lower_case_word("Lausanne,_Basilique_Notre-Dame_du_Valentin_(vue_ouest).jpg", "vue", story)
    assert not lower_case_word("Vue_cinema,_Leicester_Square.jpg", "vue", story)
    assert not lower_case_word("vue cinema leicester square.jpg", "vue", story)          # a title with no capitals says nothing
    assert not lower_case_word("Lausanne (vue ouest).jpg", "vue", "The view from the hill over Lausanne.")   # no name in the story
    assert lower_case_word("Fresh apple on a tree, Fort Worth.jpg", "apple", "Apple opens its first Fort Worth store.")
    assert not common_word_only("Hippopotamus at San Antonio Zoo.jpg", "hippo|hippopotamus", " hippopotamus at san antonio zoo jpg ",
                                "A hippopotamus was born at the zoo.")


def test_render_1173_an_alert_that_ends_before_its_slot_is_not_queued():
    """Dec 22, render 1173: the Weather Service's Special Weather Statement for a line of storms "until 9:15 PM" was rendered at
    9:12 pm and queued for 9:25 pm behind the spacing: an alert goes out with a quarter hour left to run, or not at all."""
    from datetime import datetime, timedelta, timezone
    from ftworthtv.models import Story
    from ftworthtv.session import alert_over
    tz = timezone(timedelta(hours=-6))
    st = Story(id="a", source="National Weather Service Fort Worth", source_kind="nws_alert", url="https://example.com/a",
               title="Special Weather Statement: Denton; Collin; Tarrant; Dallas", summary="",
               published=datetime(2026, 12, 23, 2, 43, tzinfo=timezone.utc), extra={"ends": "2026-12-22T21:15:00-06:00"})
    assert "21:15" in (alert_over(st, datetime(2026, 12, 22, 21, 25, tzinfo=tz)) or "")     # over before it goes out
    assert alert_over(st, datetime(2026, 12, 22, 21, 5, tzinfo=tz))                         # ten minutes left: too close
    assert alert_over(st, datetime(2026, 12, 22, 20, 55, tzinfo=tz)) is None                # twenty minutes left
    rss = Story(id="b", source="NBC 5 DFW", source_kind="rss", url="https://example.com/b", title="Storms tonight", summary="",
                published=datetime(2026, 12, 23, 2, 43, tzinfo=timezone.utc), extra={"ends": "2026-12-22T21:15:00-06:00"})
    assert alert_over(rss, datetime(2026, 12, 22, 21, 25, tzinfo=tz)) is None               # only the Weather Service's alerts



def test_render_1219_a_photographer_shooting_for_another_newsroom_makes_its_photo(monkeypatch):
    """Dec 24, render 1219: the Texas Tribune's "A Texas teen's heart stopped after years of drinking Monster. The company fought
    his lawsuit with research it sponsored." (an investigation by The Examination, co-published by the Tribune) was drafted for
    6:51 am with the lead portrait of Cody Bledsoe, credited on the page "Johnathan Johnson for The Examination" and on our card
    "Photo: Johnathan Johnson for The Examination / The Texas Tribune"; held back for a redraw. The Tribune's terms cover the
    photos its own staff and freelancers make for it, and the list of newsrooms did not know The Examination."""
    from ftworthtv.images import newsroom_credit, other_org_byline, third_party_photo
    from ftworthtv.models import Story
    import ftworthtv.sources.article as article
    caption = ("Cody Bledsoe suffered a cardiac arrest at 18, leaving him with a brain injury that changed his life. "
               "Johnathan Johnson for The Examination")
    monkeypatch.setattr(article, "fetch_article",
                        lambda url: {"caption": caption, "credit": "Johnathan Johnson for The Examination", "figures": []})
    s = Story(id="7b8dce1af2f44420", source="The Texas Tribune", source_kind="rss",
              title="A Texas teen’s heart stopped after years of drinking Monster. The company fought his lawsuit with research it "
                    "sponsored.", summary="",
              url="https://feeds.texastribune.org/link/16799/17576397/texas-monster-energy-drink-2018-lawsuit-ruling",
              image_url="https://i0.wp.com/www.texastribune.org/wp-content/uploads/2026/12/20261222-ENERGY-DRINKS-Examimation-"
                        "REPUB-01-scaled.jpg", image_policy="source_image")
    assert third_party_photo(s) and newsroom_credit(s) == "The Examination"

    def credited(credit, source="The Texas Tribune", caption=""):
        story = Story(id="x", source=source, source_kind="rss", title="x", summary="", url="")
        story.extra["page_credit"], story.extra["page_caption"] = credit, caption
        return newsroom_credit(story)
    assert credited("Jane Doe for Inside Climate News") == "Inside Climate News"
    assert credited("Jane Doe for The Texas Tribune and The Examination") == "The Examination"     # shared: the other's too
    assert credited("Jane Doe, for The 19th") == "The 19th"
    assert credited("", caption="Bledsoe at home in Arlington. (Johnathan Johnson for The Examination)") == "The Examination"
    assert credited("Sergio Flores for The Texas Tribune", source="Fort Worth Report") == "Texas Tribune"   # the list, as before
    # the outlet's own photographers and freelancers, its sister site, its Documenters and the fellowships that place them stay
    for ours, source in (("Shelby Tauber for The Texas Tribune", "The Texas Tribune"),
                         ("Camilo Diaz Jr. for The Texas Tribune", "The Texas Tribune"),
                         ("Bob Daemmrich for The Texas Tribune/Report for America", "The Texas Tribune"),
                         ("Brian Hayes for the Fort Worth Report", "Fort Worth Report"),
                         ("Jane Doe for Fort Worth Report Documenters", "Fort Worth Report"),
                         ("Mica Magday for the Arlington Report", "Fort Worth Report"),
                         ("Maria Crane | Fort Worth Report/CatchLight Local/Report for America", "Fort Worth Report"),
                         ("Nicole Lopez", "Fort Worth Report"), ("", "The Texas Tribune")):
        assert not credited(ours, source=source), ours
    # what a caption says someone did "for" a group is not who took the photo
    assert not credited("", source="Fort Worth Report",
                        caption="Dancers rehearse for the Emerald Line Drill Team show. (Brian Hayes for the Fort Worth Report)")
    assert other_org_byline(["photo for illustration purposes"], ("Texas Tribune",)) == ""


def test_render_1284_a_story_about_plate_cameras_takes_the_librarys_flock_camera(settings, tmp_path, monkeypatch):
    """Dec 25, renders 1283-1284: NBC 5's "Future of Flock cameras in North Texas could become clearer in 2027" (proposed
    legislation, the state funding the governor halted, the cameras' privacy and oversight) planned a search for "Future of
    Flock", found nothing it could use (the station's own photos are not ours) and waited for a picture. Tony Webster's
    Flock Safety camera on its pole in Edina, Minnesota (CC BY 4.0) is now the library's plate-camera topic. A headline
    about the cameras themselves takes it; a crime, a game, fans who flock somewhere, or something that happened (an arrest
    for smashing a camera, a girl found with one's help) does not."""
    from datetime import datetime, timezone

    import ftworthtv.images as images
    from ftworthtv.images.library import pick
    from ftworthtv.images.subject import plan_subject, plate_camera_headline
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    title = "Future of Flock cameras in North Texas could become clearer in 2027"
    lead = ("Proposed legislation could reshape how law enforcement agencies use automated license plate readers, months after "
            "the governor halted state funding for the cameras amid privacy and oversight concerns.")
    plan = plan_subject(title, lead, "politics")
    assert plan.mode == "entity" and plan.entity_topics[:1] == ["plate-camera"], plan
    for other in ("Fort Worth council approves 100 more license plate readers",
                  "Texas lawmakers push to restrict or ban Flock cameras amid growing privacy concerns",
                  "Denton ends its contract with Flock Safety"):
        assert plate_camera_headline(other, "politics"), other
        assert plan_subject(other, "", "politics").entity_topics[:1] == ["plate-camera"], other
    for title_, category in (("Flock camera helps Arlington police find missing girl", "community"),
                             ("Man arrested for smashing Flock camera", "other"),
                             ("Flock cameras lead police to stolen truck in Keller", "crime"),
                             ("Fans flock to AT&T Stadium for Cowboys' Christmas game", "sports"),
                             ("Birds flock to Lake Worth as cold front arrives", "weather")):
        assert not plate_camera_headline(title_, category), title_
        assert "plate-camera" not in plan_subject(title_, "", category).entity_topics, title_
    root = settings.root
    got = pick(root, ["plate-camera"], text=f"{title} {lead}".lower(), month=12)
    assert got is not None and "flock-safety-license-plate-reader" in got.path.name, got
    assert got.credit == "Photo: Tony Webster via Wikimedia Commons (CC BY 4.0)", got.credit

    # the draft itself: no provider search needed, the card carries the library's camera and its credit
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: None)
    settings.offline = False
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False
    story = Story(id="2a8eadddbd4ba7a5", source="NBC 5 DFW", source_kind="rss", title=title, summary=lead,
                  url="https://www.nbcdfw.com/news/local/future-of-flock-cameras-in-north-texas-could-become-clearer-in-2027/",
                  published=datetime(2026, 12, 25, 23, 0, tzinfo=timezone.utc), extra={"scope": "dfw"})
    story.category = "politics"
    copy, writer = write_copy(story, settings, datetime(2026, 12, 26, 0, 22, tzinfo=timezone.utc))
    copy = copy.model_copy(update={"category": "politics"})
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert asset is not None and asset.provider == "library", asset
    assert "flock-safety-license-plate-reader" in str(asset.photo_id), asset.photo_id
    assert "Tony Webster" in (asset.credit or ""), asset.credit


def test_render_1559_a_swearing_in_searches_only_for_pictures_of_the_day(settings, tmp_path, monkeypatch):
    """Jan 2, render 1559: The Texas Tribune's "Texas Democrats usher in 2027 with New Year's Day swearing-in ceremonies — and a
    plunge at Barton Springs" searched "Texas Democrats", then "Barton Springs" with no more than a three-year bar, and drew
    Commons' aerial of the pool crowded with summer swimmers. An oath taken is a ceremony: the searches ask only for pictures
    taken in the two weeks around it, and no file photo of the pool, the courthouse or the Capitol stands in for it."""
    from datetime import datetime, timezone

    import ftworthtv.images as images
    from ftworthtv.models import PostDraft, Story
    from ftworthtv.state import State
    from ftworthtv.writer import write_copy
    calls = []
    monkeypatch.setattr(images, "find_photo", lambda *a, **k: calls.append((a[0], k.get("taken_after"))) or None)
    monkeypatch.setenv("FTWTV_PHOTO_REVIEW", "session")      # as in the session renders: a person looks at every card
    settings.offline = False
    settings.brand.setdefault("card", {})["placeholder_when_no_photo"] = False
    now = datetime(2027, 1, 2, 15, 12, tzinfo=timezone.utc)
    story = Story(id="tribune", source="The Texas Tribune", source_kind="rss",
                  title="Texas Democrats usher in 2027 with New Year’s Day swearing-in ceremonies — and a plunge at Barton Springs",
                  summary="The comptroller took her oath at Barton Springs as Texas Democrats began assuming office on New Year’s "
                          "Day after their midterm election wins.",
                  url="https://www.texastribune.org/2027/01/01/texas-democrats-swearing-in/",
                  published=datetime(2027, 1, 2, 15, 0, tzinfo=timezone.utc), category_hint="politics",
                  extra={"scope": "texas", "feed_title": "The Texas Tribune"})
    story.category = "politics"
    copy, writer = write_copy(story, settings, now)
    copy = copy.model_copy(update={"category": "politics"})
    asset = images.plan_image(PostDraft(story=story, copy=copy, writer=writer), settings, State(tmp_path / "s.json"), tmp_path / "w")
    assert calls, "the search for a picture of the day never ran"
    searched = [(str(q[0]), bar) for arg, bar in calls for q in (arg if isinstance(arg, list) else [arg])]
    assert any("Barton Springs" in q for q, _ in searched), searched
    for q, bar in searched:
        assert bar and bar >= "2026-12-19", (q, bar)   # only pictures taken in the two weeks around the ceremony
    assert asset is None or asset.provider not in ("library", "wikimedia", "openverse"), asset
