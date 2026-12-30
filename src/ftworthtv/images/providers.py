"""Licensed, real photos we are allowed to post natively: Pexels (free commercial license) and Wikimedia Commons (CC)."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import unquote

from .. import http
from ..state import State
from ..textutil import fold, strip_html

log = logging.getLogger(__name__)

PEXELS_API = "https://api.pexels.com/v1/search"
UNSPLASH_API = "https://api.unsplash.com/search/photos"
PIXABAY_API = "https://pixabay.com/api/"
OPENVERSE_API = "https://api.openverse.org/v1/images/"
OPENVERSE_TOKEN_API = "https://api.openverse.org/v1/auth_tokens/token/"
FLICKR_API = "https://www.flickr.com/services/rest/"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
FLICKR_LICENSES = {"4": "CC BY 2.0", "5": "CC BY-SA 2.0", "7": "No known copyright restrictions", "9": "CC0", "10": "Public Domain Mark"}
OPENVERSE_OK = ("cc0", "pdm", "by", "by-sa")
DEFAULT_PROVIDER_ORDER = ["pexels", "unsplash", "flickr", "pixabay", "openverse", "wikimedia"]
OK_LICENSES = ("cc by", "cc0", "public domain", "pd", "cc-by", "no restrictions")


@dataclass
class PhotoCandidate:
    id: str
    url: str            # direct image URL to download
    credit: str         # human credit line
    license: str
    provider: str
    source_url: str     # page to link in the credit
    width: int = 0
    height: int = 0
    alt: str = ""
    title: str = ""     # the file's own title (what the uploader called it); descriptions are never trusted for the subject
    taken: str = ""     # when the picture was taken, if the file says (Commons DateTimeOriginal), "YYYY-MM-DD..."
    download_hook: str | None = None   # Unsplash: URL to ping when the photo is used
    places: str = ""    # the file's Commons categories ("Christmas 2021 in Natchitoches, Louisiana|..."): where the file is set
    where: tuple[float, float] | None = None   # where the camera stood (Commons GPSLatitude/GPSLongitude), when the file says

    @property
    def family(self) -> str:
        """Same photo in another crop/size ("Foo.jpg" vs "Foo (cropped).jpg") should count as the same photo."""
        name = self.source_url.rsplit("/", 1)[-1].lower()
        name = re.sub(r"\.(jpe?g|png|webp|tiff?)$", "", name)
        name = re.sub(r"[_(\s-]*(cropped|crop|edit(ed)?|retouched|\d+px)[_)\s-]*", "", name)
        return re.sub(r"[^a-z0-9]", "", name) or self.id


def search_pexels(query: str, api_key: str, *, per_page: int = 15, orientation: str = "portrait") -> list[PhotoCandidate]:
    payload = http.get_json(PEXELS_API, params={"query": query, "per_page": per_page, "orientation": orientation},
                            headers={"Authorization": api_key})
    out: list[PhotoCandidate] = []
    for p in payload.get("photos", []) or []:
        src = p.get("src", {}) or {}
        url = src.get("large2x") or src.get("original")
        if not url:
            continue
        out.append(PhotoCandidate(
            id=f"pexels-{p.get('id')}", url=url,
            credit=f"Photo: {p.get('photographer', 'Pexels photographer')} via Pexels",
            license="pexels", provider="pexels", source_url=p.get("url", "https://www.pexels.com"),
            width=int(p.get("width", 0)), height=int(p.get("height", 0)), alt=p.get("alt", "") or "", title=p.get("alt", "") or "",
        ))
    return out


def _clean_artist(raw: str) -> str:
    a = strip_html(raw or "")
    a = re.sub(r"No machine-readable author provided\.?", "", a, flags=re.I)
    a = re.sub(r"\s*assumed\s*\(based on copyright(?: claims\)\.?| ?\w*)", "", a, flags=re.I)      # also the form a 60-char cut leaves behind
    a = re.sub(r"^User:", "", a.strip())
    a = re.sub(r"^(?:photos?|photograph(?:ed)?|foto|image|picture)\s*(?:by|:)\s*", "", a, flags=re.I)   # "Photo: Andreas Praefcke" (Nov 23)
    a = re.sub(r"^original uploader was\s+", "", a, flags=re.I)                    # "Original uploader was Hequalstohenry of
    a = re.sub(r"\s+(?:of|at)\s+[a-z]{2,3}\.wikipedia\b.*$", "", a, flags=re.I)  #  en.wikipedia" (Nov 23)
    a = re.sub(r"\s*\(talk\)", "", a)
    a = re.sub(r"\S+@\S+\.\w+", "", a)                       # e-mail addresses some uploaders put in the author field
    a = re.sub(r"\s+from\s+[A-Z][\w.]*(?:[ ,]+[A-Z][\w.]*)*\s*$", "", a)   # "Jane Doe from Austin, Texas. USA"
    a = re.sub(r"\s+from\s+[A-Z][\w.]*(?:[ ,]+[A-Z][\w.]*)*(?=\s|$)", "", a)
    a = re.sub(r"\s{2,}", " ", a).strip(" .,-")
    return a[:60] or NO_AUTHOR


# what _clean_artist gives when a Commons file names nobody (an empty Artist field, or Commons' own "No machine-readable
# author provided." with no name after it): not a person, so unknown_author() treats it as no author
NO_AUTHOR = "Wikimedia Commons contributor"


_UNKNOWN_AUTHOR_RE = re.compile(r"^(?:(?:unknown|anonymous|unidentified|not known)(?: (?:author|photographer|creator|artist))?[\s,;.]*)+$|"
                                r"^author unknown$", re.I)


def unknown_author(artist: str) -> bool:
    """'Unknown author', 'Unknown author Unknown author', 'Anonymous', or no author at all: nobody stands behind the licence."""
    a = (artist or "").strip()
    return not a or a == NO_AUTHOR or bool(_UNKNOWN_AUTHOR_RE.match(a))


def _candidates_from_pages(payload: dict) -> list[PhotoCandidate]:
    out: list[PhotoCandidate] = []
    for page in (payload.get("query", {}) or {}).get("pages", []) or []:
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {}) or {}
        lic = strip_html((meta.get("LicenseShortName", {}) or {}).get("value", "")).strip()
        if not lic or not lic.lower().startswith(OK_LICENSES) or "nc" in lic.lower() or "nd" in lic.lower():
            continue
        artist = _clean_artist((meta.get("Artist", {}) or {}).get("value", ""))
        url = info.get("thumburl") or info.get("url")
        title = str(page.get("title", "")).lower()
        if not url or int(info.get("width", 0)) < 1000:
            continue
        if any(bad in title for bad in ("map", "logo", "flag", "diagram", "seal", "icon", "chart", "plan", ".svg", ".gif", ".png", "poster", "graphic",
                                        "infographic", "flyer", "banner", "awareness")):
            continue
        if re.search(r"\b(graphic|illustration|infographic|poster)\b", artist, re.I):     # "U.S. Navy graphic by ...": a poster, not a picture
            continue
        if unknown_author(artist):
            # Dec 2, render 470: "File:Bad bunny red.jpg", a studio press portrait marked CC0 by "Unknown author", was drafted
            # for Deadline's Spotify Wrapped story: a licence no named author gave cannot be checked.
            # Dec 19, render 1024: "File:Cable-suspended footbridge at DFW terminal D.JPG", marked public domain with an
            # empty author field, was drafted for CBS's holiday-travel story credited "Wikimedia Commons contributor": the
            # same gap, so a file that names no author at all is left out too
            continue
        out.append(PhotoCandidate(
            id=f"commons-{page.get('pageid')}", url=url,
            credit=f"Photo: {artist} via Wikimedia Commons ({lic})",
            license="wikimedia-cc", provider="wikimedia", source_url=info.get("descriptionurl", "https://commons.wikimedia.org"),
            width=int(info.get("width", 0)), height=int(info.get("height", 0)),
            alt=strip_html((meta.get("ImageDescription", {}) or {}).get("value", ""))[:200],
            title=re.sub(r"\.(jpe?g|png|webp|tiff?)$", "", str(page.get("title", "")).replace("File:", "")).replace("_", " ")[:200],
            taken=iso_date(strip_html((meta.get("DateTimeOriginal", {}) or {}).get("value", ""))),
            places=strip_html((meta.get("Categories", {}) or {}).get("value", ""))[:2000],
            where=_camera_location(meta),
        ))
    return out


def _camera_location(meta: dict) -> tuple[float, float] | None:
    """The camera's latitude and longitude from a Commons file's metadata, or None when the file does not say."""
    try:
        lat = float(strip_html(str((meta.get("GPSLatitude", {}) or {}).get("value", ""))).strip())
        lon = float(strip_html(str((meta.get("GPSLongitude", {}) or {}).get("value", ""))).strip())
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat, lon) == (0.0, 0.0):
        return None
    return lat, lon


_ISO_DATE_RE = re.compile(r"\b((?:19|20)\d{2})[-:/.](\d{1,2})[-:/.](\d{1,2})\b")
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")


def iso_date(raw: str) -> str:
    """Commons writes DateTimeOriginal as '2016-07-11 14:22', '2016:07:11', 'July 11, 2016' or 'circa 2016'. Only an ISO
    date compares with a date bar: Nov 22, 'July 11, 2016' sorted after '2026-11-08' (letters sort after digits) and a
    2016 photo of Sonny Dykes in a Cal polo passed as a picture from the week TCU fired him. Returns 'YYYY-MM-DD' or ''."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    m = _ISO_DATE_RE.search(raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    if not _YEAR_RE.search(raw):
        return ""
    from datetime import datetime as _dt
    from dateutil import parser as _p
    try:
        when = _p.parse(raw, fuzzy=True, default=_dt(1900, 1, 1))
    except (ValueError, OverflowError):
        years = _YEAR_RE.findall(raw)
        return f"{years[-1]}-01-01" if years else ""
    return when.date().isoformat() if when.year >= 1900 else ""


# ---- Unsplash (free key: unsplash.com/developers; license: free commercial use, credit requested) ----
def parse_unsplash(payload: dict) -> list[PhotoCandidate]:
    out = []
    for r in payload.get("results", []) or []:
        urls = r.get("urls", {}) or {}
        url = urls.get("regular") or urls.get("full")
        if not url:
            continue
        user = r.get("user", {}) or {}
        out.append(PhotoCandidate(
            id=f"unsplash-{r.get('id')}", url=url, credit=f"Photo: {user.get('name', 'Unsplash photographer')} on Unsplash",
            license="unsplash", provider="unsplash", source_url=(r.get("links", {}) or {}).get("html", "https://unsplash.com"),
            width=int(r.get("width", 0)), height=int(r.get("height", 0)), alt=(r.get("alt_description") or "")[:200],
            title=(r.get("description") or r.get("alt_description") or "")[:200],
        ))
        out[-1].download_hook = (r.get("links", {}) or {}).get("download_location")  # Unsplash asks apps to ping this on use
    return out


def search_unsplash(query: str, access_key: str, *, per_page: int = 15, orientation: str = "portrait") -> list[PhotoCandidate]:
    payload = http.get_json(UNSPLASH_API, params={"query": query, "per_page": per_page, "orientation": orientation, "content_filter": "high"},
                            headers={"Authorization": f"Client-ID {access_key}", "Accept-Version": "v1"})
    return parse_unsplash(payload)


# ---- Pixabay (free key: pixabay.com/api/docs; Pixabay Content License: free commercial use) ----
def parse_pixabay(payload: dict) -> list[PhotoCandidate]:
    out = []
    for h in payload.get("hits", []) or []:
        url = h.get("largeImageURL") or h.get("webformatURL")
        if not url:
            continue
        out.append(PhotoCandidate(
            id=f"pixabay-{h.get('id')}", url=url, credit=f"Photo: {h.get('user', 'Pixabay contributor')} via Pixabay",
            license="pixabay", provider="pixabay", source_url=h.get("pageURL", "https://pixabay.com"),
            width=int(h.get("imageWidth", 0)), height=int(h.get("imageHeight", 0)), alt=(h.get("tags") or "")[:200],
        ))
    return out


def search_pixabay(query: str, api_key: str, *, per_page: int = 20, orientation: str = "vertical") -> list[PhotoCandidate]:
    payload = http.get_json(PIXABAY_API, params={"key": api_key, "q": query, "image_type": "photo", "orientation": orientation,
                                                 "per_page": per_page, "safesearch": "true"})
    return parse_pixabay(payload)


# ---- Openverse (no key needed; aggregates Flickr/Wikimedia/etc. Creative Commons photos) ----
_openverse_token: dict = {}


def _openverse_headers(settings) -> dict:
    cid, secret = getattr(settings, "openverse_client_id", None), getattr(settings, "openverse_client_secret", None)
    if not (cid and secret):
        return {}
    import time
    if _openverse_token.get("exp", 0) > time.time() + 60:
        return {"Authorization": f"Bearer {_openverse_token['token']}"}
    try:
        resp = http.session().post(OPENVERSE_TOKEN_API, data={"client_id": cid, "client_secret": secret, "grant_type": "client_credentials"}, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        _openverse_token.update(token=data["access_token"], exp=time.time() + int(data.get("expires_in", 3600)))
        return {"Authorization": f"Bearer {data['access_token']}"}
    except Exception as exc:
        log.info("openverse token failed (continuing anonymously): %s", exc)
        return {}


def parse_openverse(payload: dict) -> list[PhotoCandidate]:
    out = []
    for r in payload.get("results", []) or []:
        lic = str(r.get("license", "")).lower()
        if lic not in OPENVERSE_OK or not r.get("url"):
            continue
        if unknown_author(str(r.get("creator") or "")):
            continue                 # Dec 19, render 1024: no creator named, nobody stands behind the licence (as on Commons)
        if int(r.get("width") or 0) and int(r.get("width") or 0) < 900:
            continue
        lic_label = {"cc0": "CC0", "pdm": "Public Domain", "by": "CC BY", "by-sa": "CC BY-SA"}[lic] + (f" {r.get('license_version')}" if r.get("license_version") and lic in ("by", "by-sa") else "")
        src = (r.get("source") or "openverse").replace("_", " ").title()
        out.append(PhotoCandidate(
            id=f"openverse-{r.get('id')}", url=r["url"], credit=f"Photo: {r.get('creator') or 'unknown'} ({lic_label}) via {src}",
            license="openverse-cc", provider="openverse", source_url=r.get("foreign_landing_url") or "https://openverse.org",
            width=int(r.get("width") or 0), height=int(r.get("height") or 0), alt=(r.get("title") or "")[:200],
            title=(r.get("title") or "")[:200],
        ))
    return out


def search_openverse(query: str, settings=None, *, page_size: int = 20) -> list[PhotoCandidate]:
    headers = _openverse_headers(settings) if settings is not None else {}
    payload = http.get_json(OPENVERSE_API, params={"q": query, "license_type": "commercial", "page_size": page_size, "mature": "false"}, headers=headers,
                            timeout=PROVIDER_TIMEOUT, quick=True)
    return parse_openverse(payload)


# ---- Flickr (free key: flickr.com/services/apps/create; CC-licensed photos only) ----
def parse_flickr(payload: dict) -> list[PhotoCandidate]:
    out = []
    for ph in (payload.get("photos", {}) or {}).get("photo", []) or []:
        url = ph.get("url_l") or ph.get("url_c")
        lic = FLICKR_LICENSES.get(str(ph.get("license")))
        if not url or not lic:
            continue
        out.append(PhotoCandidate(
            id=f"flickr-{ph.get('id')}", url=url, credit=f"Photo: {ph.get('ownername', 'Flickr user')} ({lic}) via Flickr",
            license="flickr-cc", provider="flickr", source_url=f"https://www.flickr.com/photos/{ph.get('owner')}/{ph.get('id')}",
            width=int(ph.get("width_l") or ph.get("width_c") or 0), height=int(ph.get("height_l") or ph.get("height_c") or 0), alt=(ph.get("title") or "")[:200],
            title=(ph.get("title") or "")[:200], taken=str(ph.get("datetaken") or ""),
        ))
    return out


def search_flickr(query: str, api_key: str, *, per_page: int = 20) -> list[PhotoCandidate]:
    payload = http.get_json(FLICKR_API, params={
        "method": "flickr.photos.search", "api_key": api_key, "text": query, "license": "4,5,7,9,10", "sort": "relevance",
        "content_type": 1, "safe_search": 1, "media": "photos", "extras": "url_l,url_c,owner_name,license,date_taken", "per_page": per_page,
        "format": "json", "nojsoncallback": 1})
    return parse_flickr(payload)


def search_wikimedia(query: str, *, limit: int = 15, fresh: bool = False) -> list[PhotoCandidate]:
    """Full-text search of Commons files; `fresh` asks for the newest uploads first, which is how a photo taken at
    yesterday's game or this morning's ceremony beats a ten-year-old file of the same building."""
    params = {
        "action": "query", "format": "json", "formatversion": 2,
        "generator": "search", "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": limit,
        "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1800,
    }
    if fresh:
        params["gsrsort"] = "create_timestamp_desc"
    return _candidates_from_pages(http.get_json(COMMONS_API, params=params, timeout=PROVIDER_TIMEOUT, quick=True))


def search_wikimedia_category(category: str, *, limit: int = 25) -> list[PhotoCandidate]:
    """Files in a Commons category, e.g. 'Dickies Arena': the building itself, not a full-text match on a description."""
    params = {
        "action": "query", "format": "json", "formatversion": 2,
        "generator": "categorymembers", "gcmtitle": f"Category:{category}", "gcmtype": "file", "gcmlimit": limit,
        "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1800,
    }
    return _candidates_from_pages(http.get_json(COMMONS_API, params=params, timeout=PROVIDER_TIMEOUT, quick=True))


PERFORMANCE_WORDS = ("concert", "live", "performing", "performs", "tour", "festival", "show", "gig", "on stage", "onstage")
UNSAFE_PHOTO_WORDS = ("lingerie", "bikini", "nude", "naked", "sexy", "underwear", "playboy", "strip", "topless", "swimsuit", "lfl",
                      "porn", "erotic", "fetish", "lap dance", "hooters", "burlesque", "corpse", "dead body", "gore", "nazi", "kkk")


_NOT_A_PHOTO_RE = re.compile(r"\b(screenshot|screen shot|screencap|screen capture|wallpaper|desktop background|desktop|schedule|launchpad|"
                             r"os x|mac ?os|windows \d+|ios \d+|user interface|gui|app icon|icons?|logo|wordmark|clip ?art|clipart|vector|"
                             r"mock-?up|meme|collage|poster|flyer|graphic|infographic|illustration|rendering|render|banner|jersey number|"
                             r"caricature|cartoon|satire|satirical|parody|political art|editorial cartoon|donkeyhotey|"
                             r"photoshop|photoshopped|manipulated|digital art|painting|drawing|"
                             # Nov 23: "Marvel" found a Scarlet Witch cosplayer at a fair in Bari for an Avengers: Doomsday story
                             r"cosplay|cosplayer|cosplayers|cosplaying|fan art|fanart|"
                             # Dec 18, render 989: "China" found "Viltrox booth model at 2026 China P&E.jpg", a trade show's
                             # promotional model at a camera maker's stand, for a North Texas man held in a hospital in China
                             r"booth (?:models?|babes?|girls?|hostess(?:es)?)|promotional models?|promo models?|race queens?|"
                             r"campaign girls?|showgirls? at|"
                             # Dec 4, render 520: "Avengers" found "The First Family from Davao City & Avengers Artwork.jpg", a museum
                             # wall in Manila with the Dutertes' portrait and a meme of them as Avengers, for an Avengers: Doomsday story
                             r"artworks?|"
                             # Nov 24: "Toys R Us Backrooms Level.jpg", a liminal-space image, for a store opening in Fort Worth
                             r"backrooms|liminal|ai[- ]generated|generated by ai|midjourney|stable diffusion|dall-?e|creepypasta|"
                             # Nov 25: "Hispanic ancestry in Florida.jpg" was a county map for a story about Mesquite entrepreneurs
                             r"maps?|ancestry|demographics?|census|population density|by county|by state|choropleth|"
                             # Nov 27, render 319: "Average daily wind speed reagan national.png" (a NOAA plot) for two jets
                             # that clipped wings at Reagan National
                             r"average (?:daily|monthly|annual|yearly)|wind speeds?|precipitation|rainfall|climatolog\w*|"
                             r"climate data|histogram|plot|time series|trend line|data set|dataset|"
                             r"chart|graph|diagram|statistics|ambigram|calligraphy|typography|lettering|wordart|word art|"
                             # Dec 1, render 433: "police car lights" found "Model cars of police cars in Saraba Abunai Deka.JPG" (two
                             # model cars in a display case under a Japanese film poster) for a Dallas gas station attack
                             r"model cars?|scale models?|die-?cast|miniature (?:cars?|models?|figures?|trains?)|toy cars?|tomica|"
                             r"hot wheels|matchbox cars?|lego|dioramas?|plastic models?|figurines?|action figures?|model kits?|"
                             # Dec 3, render 474: "Port Arthur" found a gray synthetic-aperture-radar scene of the city ("Port Arthur,
                             # Jefferson County, Texas, United States (2026-11-11-18-21-15 UMBRA-09).tiff") for a message in a bottle
                             r"umbra-\d+|synthetic aperture radar|sar (?:image|imagery|scene)|sentinel-[12][a-z]?|landsat|"
                             r"satellite (?:image|imagery|scene|view|photo)|radar (?:image|imagery|scene)|orthophoto|orthoimagery|"
                             # Dec 18, render 988: a map named in German ("Karte"), French ("carte"), Spanish or Portuguese
                             # ("mapa"), Italian ("mappa", "cartina") or Dutch ("kaart", "plattegrond") is a map too
                             r"karte|landkarte|kartographie|kartografie|carte|cartes|mapa|mapas|mappa|cartina|kaart|plattegrond|"
                             r"cartograph\w*)\b", re.I)
# Dec 18, render 988: "China" found "VR-China-Binnenhäfen-2023.jpg", a German map of the country's major inland ports and
# waterways by the Commons account "China in Zahlen und Graphiken" ("China in numbers and graphics"), for Variety's global
# box-office forecast; nothing in the file's name says map. A maker whose name says maps, charts, graphics or statistics makes
# maps, charts, graphics and statistics
_CHART_MAKER_RE = re.compile(r"\b(?:graphi[ck]s?|graphiken|grafiken?|grafik|infografi[ck]\w*|charts?|maps?|mapping|kartographie|"
                             r"kartografie|cartograph\w*|statisti[ck]\w*|zahlen)\b", re.I)
# Nov 22, render 128: "Medicare" found DonkeyHotey's "Dr. Oz Is In Charge of Your Medicare and Medicaid. You Better Watch
# Out!", a caricature captioned "Medicare for All Sucks, Go Trumpcare!", for a Medicare counseling story
_OPINION_TITLE_RE = re.compile(r"[!?]|\byou better\b|\byour\b.{0,40}\b(?:watch out|beware)\b", re.I)
# Dec 5, render 566: the Fort Worth Report's "Buffett leaves long, billion-dollar legacy of investment in Fort Worth" drew "Story
# of a Successful Investor Lessons from Warren Buffett.jpg", a brokerage's social-media graphic (its logo, a headline, four bullet
# points and a cut-out portrait) marked CC0 by the brokerage's own account: a file named like a post ("lessons from", "tips for",
# "5 ways to", "quotes by", "success story") is a graphic made to sell something, never a photograph of anyone
_PROMO_TITLE_RE = re.compile(r"\b(?:lessons? (?:from|of|learned|learnt)|tips? (?:for|from|to|on)|"
                             r"(?:\d+|three|four|five|six|seven|eight|nine|ten|top)\s+(?:best\s+)?(?:ways|tips|lessons|rules|habits|secrets|"
                             r"quotes|facts|reasons|steps|mistakes)|quotes? (?:by|from|of|about)|(?:motivational|inspirational) quotes?|"
                             r"success(?:ful)? (?:stor(?:y|ies)|investors?|mindset|habits|tips|formula)|"
                             r"(?:investing|investment|trading|stock market|money|wealth) (?:tips|lessons|secrets|rules|mantras?))\b", re.I)

# Dec 18, render 1003: "Kendrick Lamar" found "Ag cur leathanach ar Vicipéid in eagar Kendrick Lamar Campa Samhraidh Vicipéid
# 2025.jpg" (Irish: "editing a page on Wikipedia, Kendrick Lamar, Wikipedia Summer Camp 2025"), a desk monitor showing his
# Irish Wikipedia article being edited, for Variety's story of him leaving a film: a file named for Wikipedia in any language,
# its editors, its editing or its gatherings (Wikimania, WikiCon, an edit-a-thon, a Wikipedia camp or club) shows a screen, a
# workshop or a meetup, never the person or the place it names. "Wiki Loves Monuments" entries and portrait projects are named
# for their subjects, and the credit's "via Wikimedia Commons" is never read
_WIKI_FILE_RE = re.compile(r"\b(?:wikip[eé]d\w*|wicipedia\w*|vicip[eé]id\w*|vicipaedia|uicipeid\w*|vikip(?:e|ē|ee)d\w*|"
                           r"wikimedia\w*|wikimania|wikicon\w*|wikiconference|wikidata|wikiprojects?|wiki ?camps?|wiki ?clubs?|"
                           r"wiki ?meet-?ups?|edit-?a-?thons?|editathons?|editat[oó]n\w*)\b|"
                           r"википеди|вікіпеді|уикипеди|википедиј|βικιπαίδεια|ويكيبيديا|ویکی‌پدیا|ויקיפדיה|维基百科|維基百科|ウィキペディア|위키백과",
                           re.I)


# Dec 4, render 536: "Pearl Harbor" found "Pearl Harbor Survivors Association Patch.jpg", an embroidered emblem, for WFAA's story
# of a sailor killed in the attack coming home to North Texas: a patch, badge, insignia or coat of arms is an organisation's mark,
# not a picture of the place, the people or anything that happened. A pumpkin, cotton or oil patch is a field, and "a patch of"
# bluebonnets is a field too; a badge-pinning ceremony is an event.
_EMBLEM_RE = re.compile(r"\b(?:emblems?|insignias?|coats? of arms|lapel pins?|challenge coins?|badges?(?!\s+(?:pinning|ceremony))|"
                        r"(?:([a-z]+)\s+)?patch(?:es)?(?!\s+of\b))\b", re.I)
_FIELD_PATCH_WORDS = frozenset({"pumpkin", "cotton", "oil", "berry", "strawberry", "blueberry", "blackberry", "raspberry", "melon",
                                "watermelon", "cabbage", "garden", "vegetable", "veggie", "flower", "sunflower", "bluebonnet",
                                "wildflower", "corn", "potato", "squash", "pepper", "tomato", "pea", "bean", "ice", "snow", "grass",
                                "dirt", "briar", "bramble", "weed", "clover", "cactus", "sun", "bald", "pecan", "peach"})


# Dec 22, render 1173: "ChatGPT" (for NBC 5's Fort Worth cold case) found "Strawberries denoised by ChatGPT, lightened with
# GIMP.jpg", a bowl of strawberries: a file an AI made, cleaned up or reworked is a work of that tool, never a photograph of it or
# of anything in the news, whatever the file is called
_AI_MADE_RE = re.compile(r"\b(?:generated|created|made|denoised|de-noised|upscaled|up-scaled|enhanced|edited|processed|drawn|painted|"
                         r"rendered|illustrated|restored|colou?ri[sz]ed|retouched|imagined|designed|synthesi[sz]ed|inpainted|"
                         r"outpainted|expanded|animated|recreated|reimagined)\s+(?:by|with|using|via|in|through)\s+(?:an?\s+)?"
                         r"(?:ai\b|a\.i\.|artificial intelligence|chat ?gpt|gpt\b|gpt-?\d|openai|dall[- ·]?e|midjourney|"
                         r"stable ?diffusion|sdxl|adobe firefly|firefly|gemini|copilot|bing image creator|image creator|imagen|"
                         r"sora|flux|leonardo|ideogram|grok|nano banana|neural network|machine learning|deep learning)|"
                         r"\bai[- ](?:generated|created|made|enhanced|upscaled|edited|art|artwork|image|images|picture|"
                         r"illustration|rendering|render|photo|portrait)\b|\bgenerative ai\b|\bstable ?diffusion\b|"
                         r"\bmidjourney\b|\bdall[- ·]?e\b", re.I)


def ai_made(title: str) -> bool:
    """'Strawberries denoised by ChatGPT', 'AI-generated portrait', 'made with Midjourney': an AI's work (render 1173)."""
    return bool(_AI_MADE_RE.search(title or ""))


def emblem_file(title: str) -> bool:
    """A file whose name says it is a patch, badge, insignia or coat of arms."""
    for m in _EMBLEM_RE.finditer(title or ""):
        if m.group(1) is None or m.group(1).lower() not in _FIELD_PATCH_WORDS:
            return True
    return False


def not_a_photo(cand: "PhotoCandidate") -> bool:
    """A screenshot, a wallpaper or a schedule graphic is not a photograph of anything: Nov 21, "Mavericks" found an OS X
    Mavericks Launchpad screenshot, and "Dallas Cowboys" a 2010 schedule wallpaper stamped "photo property of the NFL"."""
    name = (cand.source_url or "").rsplit("/", 1)[-1].replace("_", " ").replace("%27", "'")
    blob = " ".join([name, cand.title or "", cand.alt or ""])
    title = cand.title or name
    if re.search(r"\bdonkeyhotey\b", cand.credit or "", re.I):
        return True                                           # a caricaturist's work, whatever its file is called
    if re.search(r"\bumbra lab\b", cand.credit or "", re.I):
        return True                                           # a radar satellite company's scenes are not photographs
    if _CHART_MAKER_RE.search(cand.credit or ""):
        return True                                           # "China in Zahlen und Graphiken": a maker of maps and charts (render 988)
    if emblem_file(f"{name} {cand.title or ''}"):
        return True                                           # an organisation's patch or badge (render 536)
    if ai_made(f"{unquote(name)} {cand.title or ''} {cand.alt or ''}"):
        return True                                           # an AI's work: "Strawberries denoised by ChatGPT" (render 1173)
    if _PROMO_TITLE_RE.search(f"{name} {cand.title or ''}"):
        return True                                           # a post's graphic: "Lessons from Warren Buffett" (render 566)
    if _WIKI_FILE_RE.search(f"{unquote(name)} {cand.title or ''}"):
        return True                                           # a Wikipedia article on a screen, an edit-a-thon (render 1003)
    return bool(_NOT_A_PHOTO_RE.search(blob)) or "property of" in blob.lower() or bool(_OPINION_TITLE_RE.search(title))


# an archive's account holds history, not today: Nov 24, "gasoline pump nozzle fueling car" found Orange County Archives'
# 1970s pump priced at 51.8 cents a gallon for FOX 4's "DFW gas prices drop below $3 ahead of Thanksgiving travel rush"
# Dec 6, render 601: "Arlington Texas downtown" found "Homecoming parade for Arlington State College (10004675).jpg", credited to
# the "University of Texas at Arlington Photograph Collection" (a 1950s parade under Confederate flags, uploaded to Commons in
# 2020 with no date taken), for NBC 5's Arlington nursing graduate: a library's photograph collection is an archive too
_ARCHIVE_RE = re.compile(r"\b(?:archives?|historical society|history center|history museum|heritage (?:society|center|collection)|"
                         r"library of congress|state library|digital collections?|special collections|vintage|retro|circa|"
                         r"photo(?:graph(?:ic)?)? collections?|(?:18|19)\d0s)\b", re.I)


STALE_PHOTO_YEARS = 10


# Nov 30, renders 422 and 423: Openverse gives no date taken for Flickr photos, and an American Airlines 737 in the livery retired
# in 2013 (Flickr id 7417125618), a 1970s cabin snapshot (7108302943) and a 2009 TCU game (3921988338) all passed as current.
# Flickr photo ids are issued in order, so an id says when the file was uploaded at the latest: the first id of each year.
_FLICKR_YEAR_STARTS = ((2025, 54_200_000_000), (2024, 53_400_000_000), (2023, 52_600_000_000), (2022, 51_800_000_000),
                       (2021, 50_800_000_000), (2020, 49_400_000_000), (2019, 46_000_000_000), (2018, 39_000_000_000),
                       (2017, 32_000_000_000), (2016, 23_700_000_000), (2015, 16_000_000_000), (2014, 11_700_000_000),
                       (2013, 8_350_000_000), (2012, 6_650_000_000), (2011, 5_300_000_000), (2010, 4_250_000_000),
                       (2009, 3_200_000_000), (2008, 2_150_000_000))
_FLICKR_PHOTO_RE = re.compile(r"flickr\.com/photos/[^/]+/(\d{6,})")


# Nov 30, render 424: Openverse's Wikimedia copy of an American Airlines 757 in the same retired livery came as
# "commons.wikimedia.org/w/index.php?curid=123500" (uploaded about 2005): Commons page ids are issued in order too.
_COMMONS_YEAR_STARTS = ((2025, 155_000_000), (2024, 140_000_000), (2023, 126_000_000), (2022, 113_000_000), (2021, 100_000_000),
                        (2020, 86_000_000), (2019, 75_000_000), (2018, 65_000_000), (2017, 55_000_000), (2016, 45_000_000),
                        (2015, 37_000_000), (2014, 30_000_000), (2013, 24_000_000), (2012, 17_000_000), (2011, 12_000_000),
                        (2010, 8_000_000), (2009, 5_500_000), (2008, 3_000_000), (2007, 1_500_000))
_COMMONS_CURID_RE = re.compile(r"commons\.wikimedia\.org/w/index\.php\?curid=(\d+)")


def flickr_upload_year(url: str) -> int | None:
    """The year a Flickr photo (or a Commons page given by its curid) was uploaded, from its id; None for any other URL."""
    m = _FLICKR_PHOTO_RE.search(url or "")
    if m:
        pid = int(m.group(1))
        return next((y for y, start in _FLICKR_YEAR_STARTS if pid >= start), 2007)
    m = _COMMONS_CURID_RE.search(url or "")
    if m:
        cid = int(m.group(1))
        return next((y for y, start in _COMMONS_YEAR_STARTS if cid >= start), 2006)
    return None


def stale_photo(cand: "PhotoCandidate", year: int | None = None) -> bool:
    """A search photo more than ten years old is not today's picture: Nov 24, the gas-prices story drew a Flickr pump with
    "09/06/2010" burned into the frame. The taken date when the file has one, else a year in its title or file name."""
    from datetime import datetime
    bar = (year or datetime.now().year) - STALE_PHOTO_YEARS
    taken = iso_date(cand.taken)
    if taken:
        return int(taken[:4]) < bar
    uploaded = flickr_upload_year(cand.source_url or cand.url or "")
    if uploaded is not None and uploaded < bar:
        return True                     # uploaded before the bar, so taken before it too
    name = (cand.source_url or "").rsplit("/", 1)[-1].replace("_", " ")
    years = [int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", f"{cand.title or ''} {name}")]
    return bool(years) and max(years) < bar


_OTHER_PRODUCTION_RE = re.compile(r"\b(?:production of|school production|high school (?:musical|production|theat(?:re|er))|"
                                  r"community theat(?:re|er)|dinner theat(?:re|er)|summer stock|student production)\b", re.I)


def other_production(cand: "PhotoCandidate") -> bool:
    """A staging by another company (a school, a community theater) is not the tour coming to town."""
    name = (cand.source_url or "").rsplit("/", 1)[-1].replace("_", " ")
    return bool(_OTHER_PRODUCTION_RE.search(" ".join([cand.title or "", cand.alt or "", name])))


# Dec 19, render 1027: IGN's Avengers: Doomsday fan-theory piece searched "Spider-Man" and drew "Movie set of Spider-Man Brand
# New Day (2025) (1).jpg": onlookers behind barriers on a Glasgow street dressed up for another film, with no Spider-Man in it.
# A file titled as a film or TV set, a shoot or the filming of something shows the street, the crew and the crowd, never the
# character or the star; it is a story's picture only when the story is about filming
_FILM_SET_RE = re.compile(r"\b(?:movie|film|tv|television)\s+sets?\b|\bon\s+(?:the\s+)?set\s+of\b|\bset\s+of\s+(?:the\s+)?(?:movie|film)\b|"
                          r"\bfilming\s+(?:of|for|at|in|on|location)\b|\b(?:film|movie|location|video)\s+shoots?\b", re.I)
_FILMING_STORY_RE = re.compile(r"\b(?:filming|filmed|film shoot|movie shoot|location shoot|on set|on the set|movie set|film set|set photos?|"
                               r"principal photography|shooting (?:scenes|in|at|on)|shot (?:in|at|on location)|"
                               r"production (?:begins|began|starts|started|wraps|wrapped|underway|crews?|company))\b", re.I)


def film_set_photo(file_title: str, story_text: str) -> bool:
    """'Movie set of Spider-Man Brand New Day (2025)' for a story that is not about the filming: the set, not the subject."""
    return bool(_FILM_SET_RE.search(file_title or "") and not _FILMING_STORY_RE.search(story_text or ""))


# Dec 27, render 1370: IGN's "Avengers: Doomsday Keeps Top Spot in Theaters at $1.5 Billion Total but Falls Behind Spider-Man
# in Weekend 2 at the Box Office" searched "Spider-Man" and drew a Commons file titled as Spider-Man grabbing a sign amid a
# scuffle at Minneapolis City Hall: a man in a Spider-Man suit at a political protest. A file titled as a protest, a scuffle,
# a riot or a demonstration is a picture of that day's happening, whoever is in it: it is a story's picture only when the
# story is about a protest. (A plain "march" is the month and a plain "rally" a comeback, so neither is read alone.)
_PROTEST_FILE_RE = re.compile(r"\b(?:protests?|protesters?|protestors?|protesting|protested|counter-?protest\w*|demonstrators?|"
                              r"scuffles?|scuffled|riots?|rioters?|rioting|brawls?|melees?|clash(?:es)? (?:with|between|outside)|"
                              r"picketers|picketing|picket lines?|sit-ins?|marchers|"
                              r"(?:political|campaign|protest|pro-[a-z]+|anti-[a-z]+) rall(?:y|ies)|"
                              r"rall(?:y|ies) (?:against|in support of))\b", re.I)
_PROTEST_STORY_RE = re.compile(r"\b(?:protest\w*|counter-?protest\w*|demonstrat(?:ion|ions|ors?)|scuffle\w*|riot\w*|brawl\w*|"
                               r"melees?|clash\w*|picket\w*|sit-ins?|marche[ds]|marchers|rall(?:y|ies|ied|ying))\b", re.I)


def protest_photo(file_title: str, story_text: str) -> bool:
    """A file titled as a protest or a scuffle ("Spider-Man Grabs Sign Amid ... Scuffle, Minneapolis City Hall") for a story
    that is about no protest: that day's happening, not the story's subject."""
    return bool(_PROTEST_FILE_RE.search(unquote(file_title or "").replace("_", " "))
                and not _PROTEST_STORY_RE.search(story_text or ""))


# Dec 19, render 1029: CBS's holiday-getaways story (DFW Airport's 4.8 million holiday travelers) searched "DFW Airport terminal"
# and drew "TEXRail DFW Airport Terminal B Nov 2019 2.jpg": a commuter train at the airport's rail station. The file names the
# terminal, but the picture is the transit beat's, not air travel. For an airport search, a file that names a train, a rail
# line or a people mover is a story's picture only when the story is about the rail
_AIR_QUERY_RE = re.compile(r"\b(?:airports?|terminals?|airlines?|airliners?|flights?|air travel|airfield|love field|concourses?)\b", re.I)
_RAIL_WORDS = (r"texrail|trinity railway express|light rail|commuter rail|rail(?:way|road)s?|rail (?:station|line|service|yard)s?|"
               r"rail ?cars?|trains?|train station|locomotives?|trams?|streetcars?|monorails?|skylink|people ?movers?|"
               r"amtrak|(?:orange|silver|red|blue|green) line")
_RAIL_FILE_RE = re.compile(rf"\b(?:{_RAIL_WORDS})\b", re.I)
_RAIL_STORY_RE = re.compile(rf"\b(?:{_RAIL_WORDS}|rail)\b", re.I)
_RAIL_ACRONYM_RE = re.compile(r"\b(?:DART|TRE)\b")        # Dallas Area Rapid Transit, the Trinity Railway Express: capitals only


def rail_for_air_travel(file_title: str, query: str, story_text: str) -> bool:
    """'TEXRail DFW Airport Terminal B' for an airport story that never mentions the rail: the train, not the air travel."""
    if not _AIR_QUERY_RE.search(query or "") or _RAIL_STORY_RE.search(query or "") or _RAIL_ACRONYM_RE.search(query or ""):
        return False
    if not (_RAIL_FILE_RE.search(file_title or "") or _RAIL_ACRONYM_RE.search(file_title or "")):
        return False
    return not (_RAIL_STORY_RE.search(story_text or "") or _RAIL_ACRONYM_RE.search(story_text or ""))


def archive_photo(cand: "PhotoCandidate") -> bool:
    name = (cand.source_url or "").rsplit("/", 1)[-1].replace("_", " ")
    return bool(_ARCHIVE_RE.search(" ".join([cand.credit or "", cand.title or "", cand.alt or "", name])))


def unsafe_photo(cand: "PhotoCandidate") -> bool:
    blob = " ".join([cand.alt or "", cand.credit or "", cand.source_url or "", cand.url or ""]).lower()
    return any(w in blob for w in UNSAFE_PHOTO_WORDS)


def provider_order(settings) -> list[str]:
    cfg = (settings.brand.get("photos", {}) or {}).get("providers") if hasattr(settings, "brand") else None
    return list(cfg or DEFAULT_PROVIDER_ORDER)


PROVIDER_TIMEOUT = (8, 15)           # connect, read: a photo search waits at most ~25 s, once
_PROVIDERS_DOWN: set[str] = set()    # providers that timed out this run (a render is one process)


SEARCH_BUDGET_S = 420                 # all photo searches of one render together: the workflow stops the job at 15 minutes
_search_started: list[float] = []


def _over_budget() -> bool:
    import time
    if not _search_started:
        _search_started.append(time.monotonic())
        return False
    if time.monotonic() - _search_started[0] > SEARCH_BUDGET_S:
        if "budget" not in _PROVIDERS_DOWN:
            _PROVIDERS_DOWN.add("budget")
            log.warning("photo searches used their %d s budget: the rest of this run uses the library or a text card", SEARCH_BUDGET_S)
        return True
    return False


def _is_timeout(exc: Exception) -> bool:
    import requests
    return isinstance(exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)) or "timed out" in str(exc).lower()


def _is_rate_limited(exc: Exception) -> bool:
    """A 429, or a wait the server asks for that http.PoliteRetry will not sit out: the provider's quota is spent for now.
    Dec 17, render 970: Openverse's anonymous searches (10 a day) were used up and every search answered 429 with a
    16-hour Retry-After; asking again for each query of the run only spends requests."""
    import requests
    if isinstance(exc, requests.exceptions.RetryError):
        return True
    return getattr(getattr(exc, "response", None), "status_code", None) == 429


def _search(query: str, settings) -> list[PhotoCandidate]:
    """The first provider's results for the query."""
    return next(_search_each(query, settings), [])


def _search_each(query: str, settings):
    """Each provider's results in turn, so find_photo can move on when none of one provider's files will do: Nov 24,
    Openverse's 15 results for "U2" were Dublin graffiti walls, a spy plane and 2005-2009 concerts, while Commons had
    U2 on tour in 2018 and at the Sphere in 2023."""
    if query.lower().startswith(("category:", "fresh:", "commons:")) and "wikimedia" in _PROVIDERS_DOWN:
        return
    term = query.split(":", 1)[1] if query.lower().startswith(("category:", "fresh:", "commons:")) else query
    if not re.search(r"[^\W\d_]", term):
        # Dec 15, render 887: "commons:" with no words after it (an empty search phrase) asked Commons for any file at all and
        # got a dragonfly in Mannheim for a city's hemp-shop rules; a bare year ("commons: 2026") is no subject either
        return
    if _over_budget():
        return
    if query.lower().startswith("commons:"):    # Commons only: "commons:U2 2024" (a subject's recent files, see plan_image)
        try:
            found = search_wikimedia(query.split(":", 1)[1].strip())
        except Exception as exc:
            log.warning("wikimedia search failed for %r: %s", query, exc)
            if _is_timeout(exc) or _is_rate_limited(exc):
                _PROVIDERS_DOWN.add("wikimedia")
            return
        if found:
            log.info("photo: wikimedia gave %d result(s) for %r", len(found), query)
            yield found
        return
    if query.lower().startswith("category:"):   # Commons category lookup (venues, landmarks)
        try:
            found = search_wikimedia_category(query.split(":", 1)[1].strip())
        except Exception as exc:
            log.warning("wikimedia category failed for %r: %s", query, exc)
            if _is_timeout(exc) or _is_rate_limited(exc):
                _PROVIDERS_DOWN.add("wikimedia")
            return
        if found:
            yield found
        return
    if query.lower().startswith("fresh:"):      # newest Commons uploads about the subject first (events, games, ceremonies)
        try:
            found = search_wikimedia(query.split(":", 1)[1].strip(), fresh=True)
        except Exception as exc:
            log.warning("wikimedia fresh search failed for %r: %s", query, exc)
            if _is_timeout(exc) or _is_rate_limited(exc):
                _PROVIDERS_DOWN.add("wikimedia")
            return
        if found:
            yield found
        return
    keyed = {
        "pexels": lambda: search_pexels(query, settings.pexels_api_key) if settings.pexels_api_key else [],
        "unsplash": lambda: search_unsplash(query, settings.unsplash_access_key) if getattr(settings, "unsplash_access_key", None) else [],
        "flickr": lambda: search_flickr(query, settings.flickr_api_key) if getattr(settings, "flickr_api_key", None) else [],
        "pixabay": lambda: search_pixabay(query, settings.pixabay_api_key) if getattr(settings, "pixabay_api_key", None) else [],
        "openverse": lambda: search_openverse(query, settings),
        "wikimedia": lambda: search_wikimedia(query),
    }
    for name in provider_order(settings):
        fn = keyed.get(name)
        if not fn or name in _PROVIDERS_DOWN or _over_budget():
            continue
        try:
            found = fn()
        except Exception as exc:
            log.warning("%s search failed for %r: %s", name, query, exc)
            if _is_timeout(exc) or _is_rate_limited(exc):
                _PROVIDERS_DOWN.add(name)     # Nov 22: Openverse answering in minutes ran a render past its 15-minute limit
                log.warning("%s is %s: no more %s searches this run", name,
                            "not answering" if _is_timeout(exc) else "turning searches away", name)
            continue
        if found:
            log.info("photo: %s gave %d result(s) for %r", name, len(found), query)
            yield found


# iNaturalist imports on Commons are named "Genus species 123456789.jpg": a species record, never a person or a character
_SPECIES_FILE_RE = re.compile(r"^(?:file:)?[a-z]+ [a-z]+(?: [a-z]+)? \(?\d{5,}\)?\.(?:jpe?g|png|webp)$")


# a picture of one event is that event: Nov 24, "NEX Atsugi Toys R Us Grand Opening" (Navy officers at a Navy Exchange shop in
# Japan) for a Toys "R" Us opening at Tanger Outlets Fort Worth
_EVENT_PHOTO_RE = re.compile(r"\b(?:grand opening|ribbon[- ]cutting|groundbreaking|ground breaking|ceremony|dedication|opening day|"
                             r"unveiling|parade|festival)\b", re.I)
_PLACE_STOP = {"the", "a", "an", "of", "at", "in", "on", "and", "for", "with", "by", "to", "from", "jpg", "jpeg", "png", "file",
               "photo", "grand", "opening", "ribbon", "cutting", "groundbreaking", "ground", "breaking", "ceremony", "dedication",
               "day", "unveiling", "parade", "festival", "new", "store", "shop", "celebrates", "celebration", "held", "hosts",
               # what a picture of a store shows, not where it is: "Toys R Us storefront" names no other place
               "storefront", "exterior", "interior", "entrance", "front", "facade", "sign", "signage", "building", "inside",
               "outside", "aisle", "aisles", "display", "displays", "shelves", "department", "location", "outlet",
               # nor what a picture of a facility shows (render 707): "distribution center" in a file is the kind of place,
               # and the story saying "distribution center" too never made Tomah, Wisconsin part of it
               "distribution", "fulfillment", "fulfilment", "logistics", "sortation", "center", "centre", "centers", "hub",
               "warehouse", "warehouses", "facility", "facilities", "data", "plant", "factory", "aerial", "view", "drone"}


# a file that opens with a person's name is a portrait of that person: Nov 25, "Annie E. Andrews, Esquire American Lawyer and
# Juvenile Justice Advocate" (a South Carolina lawyer) came back for "Juvenile Justice" on a story about Texas's former juvenile
# justice director, a different woman. A venue named for a person ("Amon G. Carter Stadium") is not a portrait.
# Nov 27, render 302: 'John "Doomsday" Howard in 2025' (a fighter) went out for IGN's Avengers: Doomsday teaser: a nickname in
# quotes between the names is still a person's portrait
# Dec 7, render 612: The Hollywood Reporter's "Golden Globes: Nominations List (Updating Live)" drew "João Brasio e Cela Lopes no
# Golden Globes 2026", two guests at a Rio tribute gala whom the story never names: "João" fell outside [a-z], so the name went
# unread. A name is read in any Latin letters (José, Zoë, Ñúñez), and a file name's %-escapes are decoded first
_UPPER, _LOWER = "A-ZÀ-ÖØ-Þ", "a-zß-öø-ÿ"
_PERSON_START_RE = re.compile(rf"^(?:File:)?\s*([{_UPPER}][{_LOWER}]+)(?: ([A-Z])\.?)?(?: [\"“'‘][^\"”'’]{{1,24}}[\"”'’])? "
                              rf"([{_UPPER}][{_LOWER}]+(?:-[{_UPPER}][{_LOWER}]+)?)\b(?!['’]s)"
                              r"(?!\s+(?:Stadium|Center|Centre|Hall|Park|Building|Museum|School|University|College|Field|Arena|"
                              r"Library|Bridge|Street|Avenue|Boulevard|Road|Tower|House|Church|Plaza|Theater|Theatre|Airport|Lake|"
                              r"River|County|Elementary|High|Middle|Memorial|Hospital|Courthouse|Gardens?|Zoo|Station|Square)\b)")
_NOT_A_FIRST_NAME = {"fort", "san", "new", "las", "los", "el", "north", "south", "east", "west", "lake", "mount", "saint", "st",
                     "downtown", "texas", "dallas", "houston", "austin", "the", "big", "old", "grand", "royal", "white", "red"}
_NOT_A_SURNAME = {"skyline", "downtown", "street", "night", "sunset", "sunrise", "aerial", "view", "panorama", "exterior",
                  "interior", "building", "stadium", "entrance", "sign", "logo", "map", "flag", "seal", "store", "shop", "mall"}


# Dec 4, render 519: Variety's "Harrison Ford Plays Coy About Appearing in 'Avengers: Doomsday'" drew "N6GU Citation Sovereign,
# Harrison Ford, Sedona 02-12-26", his business jet on a ramp: a file of someone's aircraft names them, but it is their picture
# only when the story is about the aircraft
_AIRCRAFT_FILE_RE = re.compile(r"\b(?:aircraft|airplane|airliner|jetliner|cessna|citation (?:sovereign|latitude|longitude|excel|"
                               r"mustang|encore|bravo|cj\d?|x)|gulfstream|learjet|bombardier (?:global|challenger)|beechcraft|"
                               r"king air|helicopter|cockpit|private jet|business jet)\b", re.I)
_AIRCRAFT_STORY_RE = re.compile(r"\b(?:planes?|jets?|aircraft|airplanes?|helicopters?|pilots?|flights?|flying|flew|landing|landed|"
                                r"runways?|airports?|aviation|crash(?:ed|es)?)\b", re.I)


def person_aircraft_photo(title: str, query: str, story_text: str) -> bool:
    """The search is for a person and the file is their aircraft, for a story that is not about one."""
    from .subject import looks_like_person
    name = re.sub(r"^fresh:", "", query or "").strip()
    return bool(looks_like_person(name) and _AIRCRAFT_FILE_RE.search(title or "") and not _AIRCRAFT_STORY_RE.search(story_text or ""))


# Dec 15, render 895: CultureMap's "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth" searched "Frida Kahlo"
# and drew Commons' "Calavera of Frida Kahlo" (its description "Calavera of Frida Kahlo, Day of the Dead in Mexico", filed among
# the "Alfeñiques"): a Day of the Dead skeleton figure dressed as her, on a shelf of other calaveras. A likeness made of something
# (a calavera, a sugar figure, a doll, a puppet, a wax figure, a bobblehead, a piñata) or played by someone (an impersonator, a
# lookalike) is not the person, unless the story is about one. The file name may only say "calavera"; its categories say what it
# is made of. (Statues, busts and paintings are the entity search's ART_WORDS; figurines and cosplay are never photographs.)
_LIKENESS_RE = re.compile(r"\b(?:calaveras?|catrinas?|alfe[ñn]iques?|sugar skulls?|dolls?|puppets?|marionettes?|"
                          r"wax (?:figures?|statues?|models?|works?)|waxworks?|bobble-?heads?|pi[ñn]atas?|effig(?:y|ies)|"
                          r"mannequins?|impersonators?|look-?alikes?|doppelg[äa]ngers?|tribute (?:acts?|artists?|bands?|shows?)|"
                          r"cardboard cut-?outs?)(?![a-z])", re.I)


def likeness_photo(cand: "PhotoCandidate", query: str, story_text: str) -> bool:
    """The search is for a person and the file (its name, title, description or Commons categories) is a likeness of them made
    of something or played by someone, for a story about no likeness: "Calavera of Frida Kahlo", among the "Alfeñiques", for a
    ballet about her."""
    from .subject import looks_like_person
    name = re.sub(r"^(?:fresh|category):", "", (query or "").strip(), flags=re.I).strip()
    if not looks_like_person(name) or _LIKENESS_RE.search(story_text or ""):
        return False
    if re.search(r"\b(?:muertos|halloween)\b", name, re.I):
        return False                  # "Dia de Muertos" reads as a name, but its calaveras are its picture
    blob = unquote(" ".join([cand.source_url.rsplit("/", 1)[-1], cand.title or "", cand.alt or "", cand.places or ""]))
    return bool(_LIKENESS_RE.search(blob.replace("_", " ")))


def _place_surname(first: str, last: str, text: str) -> bool:
    """The file's surname is a place the text names, and the text never names this person in full: Dec 30, render 1458, CBS
    News Texas's lawsuit "against the city of Rowlett" searched "Rowlett" and took a Commons portrait of a man of that
    surname. "Rowlett" was the city in the story, never a name, as "Houston" is in a Houston story and "Allen" in an Allen one."""
    from .subject import _is_place
    if not _is_place(last):
        return False
    return not re.search(rf"\b{re.escape(first.lower())}\s+(?:[a-z]\.\s+)?{re.escape(last.lower())}\b", text.lower())


def unnamed_person_photo(title: str, query: str, story_text: str) -> bool:
    """The file is a portrait of a person whom neither the story nor the search names."""
    m = _PERSON_START_RE.match(unquote(title or "").strip())
    if not m or not story_text:
        return False
    first, last = m.group(1), m.group(3)
    if first.lower() in _NOT_A_FIRST_NAME or last.lower() in _NOT_A_SURNAME:
        return False
    low = f"{story_text} {query or ''}".lower()
    return last.lower() not in low or _place_surname(first, last, low)


# Nov 30, render 410: NBC 5's "Texas Rangers finalize $3.75M, one-year deal with veteran CF Cedric Mullins" drew "Evan Carter, Texas
# Rangers 9, Tampa Bay Rays 3" (Carter is in the story, as the injured player Mullins covers for): when the headline names a
# person, a file titled with someone else is someone else, however often the story mentions them
_HEADLINE_NAME_RE = re.compile(r"\b([A-Z][a-z]+) ([A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b(?!['’]s)")
_NOT_A_PERSON_WORD = {"rangers", "cowboys", "mavericks", "stars", "horned", "frogs", "texans", "astros", "spurs", "rockets",
                      "longhorns", "aggies", "county", "city", "police", "fire", "worth", "park", "center", "street", "school",
                      "district", "council", "university", "college", "stadium", "arena", "field", "day", "week", "news", "deal",
                      "coach", "state", "airport", "lake", "river", "museum", "zoo", "hall", "christmas", "thanksgiving", "black",
                      "friday", "monday", "tuesday", "wednesday", "thursday", "saturday", "sunday", "november", "december"}


def other_person_photo(title: str, headline: str) -> bool:
    """The file is titled with a person, the headline names a person, and they are not the same person."""
    m = _PERSON_START_RE.match(unquote(title or "").strip())
    if not m or not headline:
        return False
    first, last = m.group(1), m.group(3)
    if first.lower() in _NOT_A_FIRST_NAME or last.lower() in _NOT_A_SURNAME:
        return False
    named = [(a, b) for a, b in _HEADLINE_NAME_RE.findall(headline)
             if a.lower() not in _NOT_A_FIRST_NAME and a.lower() not in _NOT_A_PERSON_WORD
             and b.lower() not in _NOT_A_SURNAME and b.lower() not in _NOT_A_PERSON_WORD]
    if not named:
        return False
    if last.lower() not in headline.lower():
        return True
    # Dec 30, render 1458: a headline that names "<First> Erving" names no one else of that surname, and "city of Rowlett"
    # names a city: a file of another first name with the same surname is someone else, and a surname that is the
    # headline's place is no one in it
    if any(b.lower() == last.lower() and a.lower() != first.lower() for a, b in named):
        return True
    return _place_surname(first, last, headline)


# Dec 5, render 571: the Fort Worth Report's "Buffett leaves long, billion-dollar legacy of investment in Fort Worth" drew
# "Billionaires Warren Buffett and Sandro Salsano lunch in Omaha", a blurred snapshot marked CC0 by an account named after
# Berkshire Hathaway: a file that names someone beside the subject whom neither the story nor the search names is that
# person's picture with a famous man, never the story's, and whoever uploads it seldom took it
_COMPANION_NAME = r"[A-Z][a-z]+(?:-[A-Z][a-z]+)?(?: [A-Z]\.)? [A-Z][a-z]+(?:-[A-Z][a-z]+)?"
_COMPANION_RE = re.compile(rf"\b({_COMPANION_NAME}),? (?:and|&|with|meets|meeting|alongside|joined by|(?:at )?(?:lunch|dinner|"
                           rf"breakfast) with) ({_COMPANION_NAME})\b")
_PLACE_WORDS = {"stadium", "center", "centre", "hall", "park", "building", "museum", "school", "university", "college", "field",
                "arena", "library", "bridge", "street", "avenue", "boulevard", "road", "tower", "house", "church", "plaza", "theater",
                "theatre", "airport", "lake", "river", "county", "elementary", "high", "middle", "memorial", "hospital",
                "courthouse", "garden", "gardens", "zoo", "station", "square", "mountain", "mountains", "creek", "island", "beach",
                "hill", "hills", "valley", "canyon", "falls", "trail", "highway", "freeway", "parkway", "drive", "lane", "railway",
                "railroad", "hotel", "restaurant", "steakhouse", "grill", "cafe", "market", "mall", "ranch", "farm", "stockyards"}


_GROUP_WORDS = {"players", "player", "fans", "cheerleaders", "visit", "visits", "members", "staff", "family", "friends", "students",
                "kids", "children", "teammates", "officials", "officers", "artwork", "crew", "guests", "volunteers", "employees",
                "workers", "supporters", "lawyer", "advocate", "people", "residents", "leaders", "first", "prime", "minister"}


# Dec 28, render 1377: The Texas Tribune's "Gina Hinojosa keeping Texas' longtime disaster chief ..." drew "Rep. Gonzalez, Rep.
# Ana Maria Rodriguez Ramos (far left), Rep. Gina Hinojosa (left), and Rep. Christina Morales (right) while in Chicago for the 2024
# Democratic National Convention": four lawmakers at the convention, three of whom the story never names, with nothing on the
# card to say which one is the governor-elect. The rule read two names side by side only; offices before the names ("Rep.",
# "Gov.", "Mayor") and the frame's notes after them ("(far left)") hid the list. Without them, a list of names that ends in
# "and" ("A, B and C") and puts someone the story never names beside its subject is the same picture of someone else; a comma
# alone does not make a list of people ("N6GU Citation Sovereign, Harrison Ford, Sedona" is an aircraft, an owner and a place)
_FRAME_NOTE_RE = re.compile(r"\s*\((?:(?:far|second|third|fourth|from|at|on the|in the|seated|standing)\s+)*(?:left|right|center|"
                            r"centre|middle|front|back|rear|top|bottom|l|r|c|l-r|r-l|l to r|left to right|right to left)"
                            r"(?:\s+(?:to|of)\s+[a-z ]{1,20})?\)", re.I)
_OFFICE_BEFORE_NAME_RE = re.compile(r"\b(?:(?:U\.S\.|US|State|Texas|Former|former|then-)\s+)?(?:Reps?|Sens?|Gov|Lt\. Gov|Dr|Mr|Mrs|"
                                    r"Ms|Rev|Hon|Gen|Col|Capt|Sgt|Lt|Del)\.\s+(?=[A-Z])|\b(?:Mayor|Councilman|Councilwoman|"
                                    r"Councilmember|Commissioner|Judge|Justice|Sheriff|Speaker|Representative|Senator|Governor|"
                                    r"Congressman|Congresswoman)\s+(?=[A-Z][a-z]+ [A-Z])")
_NAME_SERIES_RE = re.compile(rf"\b{_COMPANION_NAME}(?:, {_COMPANION_NAME})+,? (?:and|&) {_COMPANION_NAME}\b")


def companion_photo(title: str, query: str, story_text: str) -> bool:
    """The file names a person the story names beside one it never names ("Warren Buffett and Sandro Salsano", "Rep. Gina
    Hinojosa (left), and Rep. Christina Morales (right)")."""
    from .subject import looks_like_person
    if not story_text:
        return False
    title = _OFFICE_BEFORE_NAME_RE.sub("", _FRAME_NOTE_RE.sub("", unquote(title or "")))
    low = f"{story_text} {query or ''}".lower()

    def person(name: str) -> bool:               # "Sundance Square", "Texas Rangers", "Cheerleaders Visit": no one's name
        first, last = name.split()[0].lower(), name.split()[-1].lower()
        return not ({first, last} & (_GROUP_WORDS | _NOT_A_PERSON_WORD) or first in _NOT_A_FIRST_NAME or
                    last in _NOT_A_SURNAME or last in _PLACE_WORDS) and looks_like_person(name)

    def named(name: str) -> bool:
        return bool(re.search(r"\b" + re.escape(name.split()[-1].lower()) + r"\b", low))

    pairs = [(m.group(1), m.group(2)) for m in _COMPANION_RE.finditer(title)]
    for m in _NAME_SERIES_RE.finditer(title):
        names = re.findall(_COMPANION_NAME, m.group(0))
        pairs += [(a, b) for i, a in enumerate(names) for b in names[i + 1:]]
    return any(person(a) and person(b) and named(a) != named(b) for a, b in pairs)


# an opening is one place: Nov 24, "Toys R Us department in Macy's Center City Philadelphia" went out for the Toys "R" Us pop-up
# that opened at Tanger Outlets Fort Worth. For a story about a store, restaurant or branch opening, a file titled with somewhere
# the story never names is another location of the brand.
_OPENING_STORY_RE = re.compile(r"\b(?:opens?|opened|opening|debuts?|debuted|reopens?|reopened|unveils?|unveiled|launch(?:es|ed)?)\b"
                               r"[^.]{0,60}?\b(?:store|shop|pop-?up|location|restaurant|branch|outlet|bar|cafe|café|eatery|taproom|"
                               r"brewery|gym|clinic|dealership|showroom|market|grocery|supermarket|boutique|bakery|diner|salon|"
                               r"headquarters|hq|office|campus|warehouse|plant|factory|center)\b|\bpop-?up (?:store|shop)\b|"
                               r"\bnew location\b|\bnow open\b|"
                               # Dec 20, render 1081: a business that moves is one place too, the new one ("Piattello finds new
                               # home at The Shops at Clearfork", "relocated its popular Italian concept"), and the Massachusetts
                               # mall's file named a place the story never names
                               r"\brelocat(?:es?|ed|ing|ions?)\b|\bfinds? (?:a )?new home\b|\bnew (?:home|digs) (?:at|in|on)\b|"
                               r"\bmov(?:es?|ed|ing) (?:in)?to (?:a |its |their )?new\b", re.I)


# a closing is one place too: Dec 29, render 1433, CultureMap's "Mellow Mushroom pizzeria to close after 15 groovy years in
# Arlington" (the restaurant at 200 N. Center St.) drew Commons' "Mellow Mushroom Sign, Broadway, Nashville, TN", the chain's
# neon sign among the honky-tonks of Nashville's Broadway, as the Arlington restaurant: the rule above only ever read openings.
# For a story about a store, restaurant or branch closing, a file titled with somewhere the story never names is another
# location of the brand, one that is still open. The place word can come before the verb ("pizzeria to close", "bakery
# closes") or after it ("will close its location"); a trial's closing arguments, a closing bell or ceremony, a game "close to"
# a title and "behind closed doors" are no closing
_CLOSING_PLACE = (r"(?:stores?|shops?|locations?|restaurants?|branch(?:es)?|outlets?|bars?|caf[eé]s?|eatery|eateries|taprooms?|"
                  r"brewery|breweries|gyms?|clinics?|dealerships?|showrooms?|grocery|groceries|supermarkets?|boutiques?|bakery|"
                  r"bakeries|diners?|salons?|pizzerias?|taquerias?|steakhouses?|bistros?|pubs?|taverns?)")
_CLOSING_VERB = (r"(?:(?:to|will|would|set to|plans? to|expected to|about to|going to)\s+(?:permanently\s+)?close|clos(?:es|ed)|"
                 r"closing(?!\s+(?:arguments?|statements?|remarks|bell|ceremon(?:y|ies)|dates?|costs?|time|credits?))|"
                 r"shutter(?:s|ed|ing)?|shut(?:s|ting)?\s+down)")
_CLOSING_ROAD = (r"(?![^.]{0,40}\b(?:street|st|road|rd|avenue|ave|boulevard|blvd|lanes?|highway|hwy|freeway|tollway|"
                 r"interstate|bridge|ramp|exit|i-\d+)\b)")             # "a shooting outside a bar closes Hemphill Street"
_CLOSING_STORY_RE = re.compile(rf"\b{_CLOSING_PLACE}\b[^.]{{0,40}}?\b{_CLOSING_VERB}\b{_CLOSING_ROAD}|"
                               rf"\b{_CLOSING_VERB}\b[^.]{{0,60}}?\b{_CLOSING_PLACE}\b|"
                               r"\bclos(?:e|es|ed|ing) (?:its|their) doors\b|\bout of business\b|"
                               r"\b(?:last|final) day of (?:business|service)\b", re.I)


# a planned facility is one place too: Dec 9, render 707, NBC 5's "Walmart distribution center proposal raises concerns among
# Fort Worth neighbors" (a 164-acre rezoning in southwest Fort Worth) drew "Walmart distribution center in Tomah", Walmart's
# center in Wisconsin, which the card would have shown as the site. A story whose lead proposes, plans or rezones for a
# distribution center, warehouse, data center or factory is about one site, like an opening.
_PLANNED_FACILITY_RE = re.compile(r"\b(?:distribution|fulfil?lment|logistics|sortation|shipping) (?:centers?|centres?|hubs?|"
                                  r"facilit(?:y|ies))\b|\bwarehouses?\b|\bdata cent(?:er|re)s?\b|"
                                  r"\b(?:manufacturing|assembly|production) (?:plants?|facilit(?:y|ies))\b|\bfactor(?:y|ies)\b", re.I)
_PLAN_RE = re.compile(r"\b(?:propos(?:al|als|ed|es|ing)|plans?|planned|planning|rezon(?:e|es|ed|ing)|zoning|to build|would build|"
                      r"wants to build|construction|break(?:s|ing)? ground|coming to|approv(?:e|es|ed|al))\b", re.I)


def planned_facility(story_text: str) -> bool:
    """The story's lead is about a facility being proposed, planned, rezoned for or built somewhere."""
    head = (story_text or "")[:300]
    return bool(_PLANNED_FACILITY_RE.search(head) and _PLAN_RE.search(head))


# a company's building is not its news: Nov 25, "SpaceX hangar at LC39A, Kennedy Space Center" (Florida) for CBS News Texas's
# "SpaceX gets FCC approval for 1 million satellites to build data centers in space" (and on Nov 24 for SpaceX debris in Mexico)
_FACILITY_RE = re.compile(r"\b(?:hangar|hangars|headquarters|hq|office building|offices|facility|facilities|plant|warehouse|factory|"
                          r"campus|distribution center|fulfillment center|corporate office)\b", re.I)


def facility_for_other_news(title: str, story_text: str) -> bool:
    """The file is a company's building, and the story's headline is not about a building."""
    if not story_text or not _FACILITY_RE.search(title or ""):
        return False
    head = story_text[:200]
    return not _FACILITY_RE.search(head) and not re.search(r"\b(?:building|site|location|opens?|opening|expan\w+|construction|"
                                                           r"moves?|relocat\w+|closes?|closing)\b", head, re.I)


# Dec 12, render 797 (see library.shop_file): "SMU" drew "Southern Methodist University July 2016 024 (La Madeleine and SMU
# Bookstore)" for SMU's Nike deal. A school's, a team's or a public body's picture is never a shop, a restaurant or a parking
# garage on its grounds, unless the story is about shops, food or parking
_INSTITUTION_QUERY_RE = re.compile(r"\b(?:university|college|isd|school district|schools?|academy|seminary|hospital|"
                                   r"medical center|church|cathedral|museum|zoo|city of|county|police|sheriff|fire department)\b", re.I)


def shop_for_institution(file_title: str, query: str, story_text: str) -> bool:
    """The file shows a shop, a restaurant or a parking garage; the subject searched for is a school, a team or a public body;
    and the story is not about shops, food or parking."""
    from .library import shop_file, shop_story
    if not shop_file(file_title):
        return False
    from .subject import SCHOOL_ACRONYM_WORDS, TEAM_FULL_NAMES
    subject = re.sub(r"^(?:fresh|category):", "", (query or "").strip(), flags=re.I).strip()
    low = subject.lower()
    if not (low in SCHOOL_ACRONYM_WORDS or low in TEAM_FULL_NAMES or low in {t.lower() for t in TEAM_FULL_NAMES.values()}
            or _INSTITUTION_QUERY_RE.search(subject)):
        return False
    return not shop_story((story_text or "")[:300])


# a file titled "X v. Y" shows that match: Nov 26, render 268, "Levi's Stadium 2026 FIFA World Cup Australia v. Paraguay" for
# ESPN's USWNT qualifier story (the USWNT plays El Salvador in Mansfield)
_MATCH_TITLE_RE = re.compile(r"\b([A-Za-z][\w.'’-]+) (?:v|vs)\.? ([A-Z][\w.'’-]+)")


def other_event_photo(titled: str, query: str, story_text: str) -> bool:
    """The file shows a named event ("grand opening") somewhere the story never mentions, or, for a story about something
    opening or closing, another location of the same brand, or a match between two teams the story never names."""
    m = _MATCH_TITLE_RE.search(titled or "")
    if m and story_text:
        low = story_text.lower()
        if not any(team.lower().strip(".") in low for team in (m.group(1), m.group(2))):
            return True
    if not story_text or not (_EVENT_PHOTO_RE.search(titled) or _OPENING_STORY_RE.search(story_text[:300])
                              or _CLOSING_STORY_RE.search(story_text[:300]) or planned_facility(story_text)):
        return False
    subject = set(re.findall(r"[a-z0-9]+", (query or "").lower()))
    words = {w for w in re.findall(r"[a-z]{3,}", titled.lower()) if w not in _PLACE_STOP and w not in subject}
    story = set(re.findall(r"[a-z]{3,}", story_text.lower()))
    return bool(words) and not (words & story)


# Dec 7, render 614: Billboard's "Taylor Swift Nominated for a Golden Globe: Will the 5th Time Be the Charm?" drew Commons'
# "Hanna of Cowes au départ du Golden Globe 2026": a yacht at the start of the Golden Globe Race, the solo sailing race around
# the world, for a story about the film awards. A name with two meanings: the file's other words name the meaning the story
# is not about. name -> (that other meaning's words in a file title, the same meaning's words in a story). A story says
# "awards race" too, so "race" alone never puts a story on the water.
_HOMONYMS = {
    r"golden globes?": (r"race|racing|sail\w*|yacht\w*|voiliers?|bateaux?|boats?|skippers?|regattas?|ketch|sloop|d[ée]part|"
                        r"ggr|sables|cowes|circumnavigat\w*|round[- ]the[- ]world|tour du monde",
                        r"sail\w*|yacht\w*|voiliers?|skippers?|boats?|regattas?|circumnavigat\w*|round[- ]the[- ]world|"
                        r"golden globe race"),
}


def homonym_photo(titled: str, query: str, story_text: str) -> bool:
    """The story and the file share a name that means two things (the Golden Globe awards, the Golden Globe yacht race) and
    the file's other words say it is the meaning the story is not about."""
    t = unquote(titled or "").replace("_", " ")
    mine = f"{query or ''} {story_text or ''}"
    for name, (file_sense, story_sense) in _HOMONYMS.items():
        if not (re.search(rf"\b{name}\b", t, re.I) and re.search(rf"\b{name}\b", mine, re.I)):
            continue
        if re.search(rf"\b(?:{file_sense})\b", t, re.I) and not re.search(rf"\b(?:{story_sense})\b", story_text or "", re.I):
            return True
    return False


# Dec 22, render 1138: Deadline's "UK Cinema Chain Vue Mulls $2B Sale After 2026 Box Office Bounce" searched the chain's name and
# drew Commons' "Lausanne, Basilique Notre-Dame du Valentin (vue ouest).jpg", a Swiss basilica: the file's "vue" is French for
# "view", in lower case in a title that capitalizes its names. A one-word name the story spells with a capital is not in a file
# whose title has that word only in lower case among capitalized names ("apple" on a fruit tree is not Apple)
def lower_case_word(raw_title: str, word: str, story_text: str) -> bool:
    """The file has the one-word name `word` only as a lower-case word while its title capitalizes other words, and the story
    spells `word` as a name, with a capital (render 1138)."""
    w = (word or "").strip()
    raw = unquote(raw_title or "").replace("_", " ")
    if not w or " " in w or not re.search(r"[A-Z]", raw):
        return False
    hits = re.findall(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", raw, re.I)
    if not hits or any(h != h.lower() for h in hits):
        return False
    return bool(re.search(rf"(?<![A-Za-z])(?:{re.escape(w[:1].upper() + w[1:].lower())}|{re.escape(w.upper())})(?![A-Za-z])",
                          story_text or ""))


def common_word_only(raw_title: str, alts: str, plain: str, story_text: str) -> bool:
    """Every spelling of a required name ("vue", "hippo|hippopotamus") that the file has is only a lower-case word there."""
    present = [a for a in (alts or "").split("|") if a and f" {a} " in plain]
    return bool(present) and all(lower_case_word(raw_title, a, story_text) for a in present)


# Nov 26, render 286: KXAN's "Texas football grateful ahead of Texas A&M game" drew "Texas A&M Women's Volleyball at White House
# 2026": another sport, the opponent, and a visit to the White House the story never mentions
_SPORT_NAMES = ("football", "basketball", "baseball", "softball", "volleyball", "soccer", "hockey", "golf", "tennis", "swimming",
                "wrestling", "gymnastics", "lacrosse", "rowing", "rodeo", "track and field", "cross country")


# Nov 29, render 367: MLB.com's "Rangers adding Imanaga to rotation" drew "Biden-Texas-Rangers.jpg" (the president holding a
# Rangers jersey at the 2024 White House visit, uploaded by a state representative): a politician in the picture who is not in
# the story is never a picture of a game, a team or a signing
_POLITICIAN_RE = re.compile(r"\b(?:biden|trump|obama|abbott|cornyn|paxton|white house|president|governor|senator|"
                            r"congress(?:man|woman)?|state representative|oval office)\b", re.I)


def politician_photo(titled: str, credit: str, story_text: str) -> bool:
    found = {m.group(0).lower() for m in _POLITICIAN_RE.finditer(f"{titled} {credit}")}
    story = (story_text or "").lower()
    return bool(found) and not any(w in story for w in found)


def other_sport_photo(titled: str, story_text: str) -> bool:
    """The file shows a sport the story is not about (volleyball for a football story), or a team's White House visit that the
    story never mentions."""
    t, s = (titled or "").lower(), (story_text or "").lower()
    if not s:
        return False
    in_file = {x for x in _SPORT_NAMES if re.search(r"\b" + re.escape(x) + r"\b", t)}
    in_story = {x for x in _SPORT_NAMES if re.search(r"\b" + re.escape(x) + r"\b", s)}
    if in_file and in_story and not (in_file & in_story):
        return True
    return bool(re.search(r"\bwhite house\b", t)) and "white house" not in s


# Dec 4, render 531: WFAA's "Now that the Mavericks have a new deal with the City of Dallas, what about the Stars?" drew Commons'
# "Dallas Stars and Seattle Kraken players on the ice 3-31-2025": a game photo that names a team the story never names is some
# other night's game. Only files that show play count, so "Lightning storm over Dallas" is never read as two teams.
_GAME_FILE_RE = re.compile(r"\b(?:vs\.?|v\.|versus|game|games|match|matchup|players?|on the ice|face-?off|playing|played|tip-?off|"
                           r"kick-?off|scrimmage|at bat|pitch(?:es|ing)?|goal(?:ie|tender)?|batting|dunk|layup|touchdown|"
                           r"quarterback)\b", re.I)


def other_team_photo(titled: str, story_text: str) -> bool:
    """A game photo whose file names a team (nickname, alias or school) the story, which names teams of its own, never names."""
    if not story_text or not _GAME_FILE_RE.search(titled or ""):
        return False
    from ..filters import _named_teams
    story = _named_teams(story_text)
    return bool(story) and bool(_named_teams(titled) - story)


# Dec 3, render 480: "Wikimania 2026 Celebration by Wiki Advocates Philippines" illustrated the Fort Worth Business Press's
# healthcare honorees: a file its title sets in another country belongs to that country's story. Words that are also common
# English words or names (Turkey, Chad, Jordan, China, Guinea, Georgia) stay out.
_COUNTRIES = ("afghanistan", "albania", "algeria", "angola", "argentina", "armenia", "australia", "austria", "azerbaijan",
              "bahamas", "bahrain", "bangladesh", "barbados", "belarus", "belgium", "belize", "bolivia", "bosnia", "botswana",
              # Dec 14, render 856: Openverse's "Supreme court of Canada in summer" (the Supreme Court of Canada in Ottawa)
              # stood in for the U.S. Supreme Court on CBS Texas's Ten Commandments story: Canada was never on this list
              "brazil", "bulgaria", "burkina faso", "burundi", "cambodia", "cameroon", "canada", "chile", "colombia", "costa rica",
              "croatia", "cyprus", "czech republic", "czechia", "denmark", "dominican republic", "ecuador", "egypt",
              "el salvador", "england", "eritrea", "estonia", "ethiopia", "fiji", "finland", "france", "gabon", "gambia",
              "germany", "ghana", "greece", "guatemala", "haiti", "honduras", "hungary", "iceland", "india", "indonesia",
              "iran", "iraq", "ireland", "israel", "italy", "ivory coast", "jamaica", "japan", "kazakhstan", "kenya", "korea",
              "kosovo", "kuwait", "kyrgyzstan", "laos", "latvia", "lebanon", "liberia", "libya", "lithuania", "luxembourg",
              "madagascar", "malawi", "malaysia", "maldives", "malta", "mauritania", "mauritius", "moldova", "mongolia",
              "montenegro", "morocco", "mozambique", "myanmar", "namibia", "nepal", "netherlands", "new zealand", "nicaragua",
              "nigeria", "norway", "oman", "pakistan", "palestine", "panama", "paraguay", "peru", "philippines", "poland",
              "portugal", "qatar", "romania", "russia", "rwanda", "saudi arabia", "scotland", "senegal", "serbia",
              "sierra leone", "singapore", "slovakia", "slovenia", "somalia", "south africa", "spain", "sri lanka", "sudan",
              "sweden", "switzerland", "syria", "taiwan", "tajikistan", "tanzania", "thailand", "tunisia", "turkmenistan",
              "uganda", "ukraine", "united arab emirates", "united kingdom", "uruguay", "uzbekistan", "venezuela", "vietnam",
              "wales", "yemen", "zambia", "zimbabwe")
# Dec 3, render 482: "Midwest Country Music Theater, Sandstone, Minnesota" for a Fort Worth Stockyards festival: another state's
# file is another state's place. States that are also names or streets (Washington, Georgia, Virginia, Carolina, Indiana,
# Montana, Dakota) stay out.
_US_STATES = ("alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida", "hawaii",
              "idaho", "illinois", "iowa", "kansas", "kentucky", "louisiana", "maryland", "massachusetts", "michigan", "minnesota",
              "mississippi", "missouri", "nebraska", "nevada", "new hampshire", "new jersey", "new mexico", "new york",
              "north carolina", "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina",
              "south dakota", "tennessee", "utah", "vermont", "west virginia", "wisconsin", "wyoming")
# Dec 3, render 489: "Annual-event-2025-mermaid-film-academy-kolkata.jpg" (a dance recital at an Indian film school) for The
# Hollywood Reporter's "Film Academy", the Oscars' academy: a world city in a file name sets it there as surely as a country.
# Canadian cities whose names are North American teams' (Toronto Blue Jays, Vancouver Whitecaps) stay out: a story names the
# nickname, not the city.
_WORLD_CITIES = ("kolkata", "calcutta", "mumbai", "bombay", "new delhi", "delhi", "bangalore", "bengaluru", "chennai", "hyderabad",
                 "pune", "ahmedabad", "jaipur", "lucknow", "dhaka", "karachi", "lahore", "islamabad", "kathmandu", "colombo",
                 "beijing", "shanghai", "shenzhen", "guangzhou", "hong kong", "taipei", "seoul", "busan", "tokyo", "osaka", "kyoto",
                 "yokohama", "manila", "jakarta", "bangkok", "hanoi", "ho chi minh city", "saigon", "kuala lumpur", "phnom penh",
                 "dubai", "abu dhabi", "doha", "riyadh", "jeddah", "tehran", "baghdad", "jerusalem", "tel aviv", "beirut", "amman",
                 "istanbul", "ankara", "cairo", "lagos", "abuja", "nairobi", "addis ababa", "johannesburg", "cape town", "casablanca",
                 "marrakesh", "marrakech", "accra", "kampala", "dakar", "london", "manchester", "liverpool", "edinburgh", "glasgow",
                 "dublin", "paris", "marseille", "lyon", "berlin", "munich", "hamburg", "frankfurt", "cologne", "madrid",
                 "barcelona", "seville", "lisbon", "porto", "rome", "milan", "naples", "venice", "florence", "turin", "amsterdam",
                 "rotterdam", "brussels", "vienna", "prague", "budapest", "warsaw", "krakow", "stockholm", "oslo", "copenhagen",
                 "helsinki", "zurich", "geneva", "athens", "moscow", "saint petersburg", "kyiv", "kiev", "bucharest", "belgrade",
                 "mexico city", "guadalajara", "monterrey", "tijuana", "cancun", "havana", "bogota", "medellin", "lima",
                 "buenos aires", "sao paulo", "são paulo", "rio de janeiro", "caracas", "quito", "montevideo", "sydney", "melbourne",
                 "brisbane", "perth", "auckland", "wellington")
_COUNTRY_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(c) for c in sorted(_COUNTRIES + _US_STATES + _WORLD_CITIES, key=len,
                                                                                 reverse=True)) + r")(?![a-z])")


# a species named for a country lives here too: the Canada geese on Lake Worth are no picture of Canada
_SPECIES_NAMED_FOR_A_COUNTRY_RE = re.compile(r"(?<![a-z])canada (?:goose|geese)(?![a-z])")


def foreign_place_photo(titled: str, story_text: str) -> bool:
    """A web file whose name or title sets it in a country, or another US state, the story never names. Both are read with
    their accents folded: Dec 15, render 900, "Kraków 2026 Lockheed Martin F-35 Lightning II (1)" (three F-35s over an air
    show on the Vistula) went to NBC 5's story on Lockheed's office lease in Fort Worth, because "kraków" is not "krakow"."""
    low = _HK_RE.sub("hong kong", _SPECIES_NAMED_FOR_A_COUNTRY_RE.sub(" ", re.sub(r"[_\s]+", " ", fold(titled))))
    story = _HK_RE.sub("hong kong", fold(story_text))
    return any(m.group(1) not in story for m in _COUNTRY_RE.finditer(low))


# Dec 24, render 1225: "HK SW Sheung Wan 荷李活道 190 Hollywood Road Hollywood Building n Possession Street May 2025 R12S 01.jpg"
# (a street corner in Hong Kong's Sheung Wan) went to Variety's story on India's box office as its picture of "Hollywood": Hong
# Kong's own uploads name it "HK", never "Hong Kong", and a file set in Hong Kong is Hong Kong's. A model number ("HK416") is not
_HK_RE = re.compile(r"(?<![a-z0-9])hk(?![a-z0-9])")


# Dec 4, render 507: the beat search "Christmas lights downtown" found "Natchitoches Christmas Lights of 2021 01.jpg" (the
# Cane River riverbank in Natchitoches, Louisiana, 410 km away) for CultureMap's guide to Fort Worth's Christmas lights. The
# file name names only the town; the file's own Commons record says where it is: "Christmas 2021 in Natchitoches, Louisiana"
# among its categories, and a camera location at 31.76 N, 93.09 W.
FORT_WORTH = (32.7555, -97.3308)   # downtown Fort Worth (config/sources.yaml's forecast point)
HOME_RADIUS_KM = 120               # Dallas, Denton, McKinney, Weatherford, Granbury, Cleburne, Waxahachie; not Waco or Tyler


# Dec 4, render 530: NBC 5's "Behind the scenes of Dallas' Lone Star NYE fireworks at Reunion Tower" drew Commons' "The Dallas
# Convention Center seen from Reunion Tower, May 2024.jpg" as its picture of Reunion Tower: a file that names the subject only as
# the place the picture was taken from ("seen from", "view from", "from atop") shows what the subject looks out on
_VANTAGE_BEFORE_RE = re.compile(r"(?:\b(?:seen|viewed|photographed|taken|shot|looking(?: (?:north|south|east|west|northeast|northwest|"
                                r"southeast|southwest|down|out|over))?|views?|vistas?|panoramas?|sunset|sunrise) from|"
                                r"\bfrom (?:atop|inside|the top of|the roof of|the deck of|the observation deck of))"
                                r"(?: the)?(?: (?:top|roof|deck|observation deck) of)?(?: the)? $")


def vantage_only(plain: str, subject: str) -> bool:
    """The file names `subject` only as where it was taken from: "The Dallas Convention Center seen from Reunion Tower".
    `plain` is the lowercased file name and title with punctuation as spaces."""
    hits = [m.start() for m in re.finditer(r"(?<![a-z0-9])" + re.escape(subject) + r"(?![a-z0-9])", plain)]
    return bool(hits) and all(_VANTAGE_BEFORE_RE.search(plain[max(0, h - 60):h]) for h in hits)


# Dec 15, render 896: WFAA's "Southwest ranks last for on-time arrivals, American Airlines tops October complaint list in DOT
# report" drew Commons' "American Airlines A320 landing at DCA", described "seen from I-395 in Washington, DC" and filed under
# "14th Street bridges": a speck of a plane in the sky over a highway bridge and Rosslyn's towers. An airliner photographed from
# a road, a bridge or a car is too far off to be anyone's airline
_AIRCRAFT_RE = re.compile(r"(?<![a-z0-9])(?:a3[0-9]{2}(?:neo)?|a220|7[0-9]7(?:-[0-9]+)?|boeing|airbus|embraer|e-?1[79]5|crj-?[0-9]{3}|"
                          r"md-?[0-9]{2}|airliners?|aircraft|aeroplanes?|airplanes?|planes?|jetliners?)(?![a-z0-9])", re.I)
_ROADS = (r"(?:i-? ?[0-9]{1,3}|interstates?(?: [0-9]{1,3})?|highways?(?: [0-9]{1,3})?|hwy\.?(?: [0-9]{1,3})?|freeways?|expressways?|"
          r"parkways?|turnpikes?|tollways?|toll roads?|beltways?|overpass(?:es)?|(?<!jet )(?<!air )(?<!boarding )bridges?|roads?|"
          r"streets?|avenues?|boulevards?)")       # a jet bridge holds the plane at the gate, close up
_ROAD_VANTAGE_RE = re.compile(r"\b(?:seen|viewed|photographed|taken|shot|spotted) from ((?:[^.,;|]{0,40}? )?(?:" + _ROADS[3:-1] +
                              r"|cars?|car windows?|a moving car|taxis?|buses|a bus))(?![a-z])", re.I)
_ROAD_RE = re.compile(r"(?<![a-z0-9])" + _ROADS + r"(?![a-z0-9])", re.I)


def aircraft_from_road(cand: "PhotoCandidate", story_text: str = "") -> bool:
    """An airliner the file's description says was seen from a road, a bridge or a car, or that its Commons categories file under
    one ("seen from I-395", "14th Street bridges"): the road is the picture and the plane a speck above it, unless the story is
    about that road."""
    name = unquote(cand.source_url.rsplit("/", 1)[-1]).replace("_", " ")
    if not _AIRCRAFT_RE.search(f"{name} {cand.title or ''} {cand.alt or ''}"):
        return False
    story = (story_text or "").lower()

    def named(words: str) -> bool:
        return bool(words) and re.search(r"(?<![a-z0-9])" + re.escape(words) + r"(?![a-z0-9])", story) is not None

    seen = _ROAD_VANTAGE_RE.search(cand.alt or "")
    if seen:
        return not named(re.sub(r"^(?:the|a|an) ", "", seen.group(1).strip().lower()))
    return any(_ROAD_RE.search(cat) and not named(cat.strip().lower()) for cat in (cand.places or "").split("|"))


# Dec 5, render 560: "Pearl Harbor" found "Pearl Harbor Naval Shipyard Supports AUKUS Submarine Maintenance" (two shipyard
# workers coiling a hose on a pier) for WWII veterans flying to Hawaii for the attack's 85th anniversary, as render 536's search
# had found the "Pearl Harbor Survivors Association Patch": the subject's name was only the first half of an institution's
# name. Of all past Commons picks for a named subject, those two are the only files whose name reads so.
# Dec 10, render 716: KXAN's "Texas State pushes to boost graduation rates, upgrade campuses" (Texas State University) searched
# "Texas State" and drew "2025 Texas State Capitol 03": the Capitol, a state fair, a railroad or a museum named after the
# subject is that building, not the subject
_INSTITUTION_TAIL_RE = re.compile(r"(?:naval (?:shipyard|station|base|air station)|shipyard|navy yard|joint base|air force base|"
                                  r"survivors association|association|foundation|society|high school|middle school|elementary|"
                                  r"independent school district|isd|university|college|hospital|medical center|airport|"
                                  r"police department|fire department|chamber of commerce|national cemetery|cemetery|"
                                  r"capitol|capital building|fair|fairgrounds|railroad|railway|museum|library|prison|penitentiary)"
                                  r"(?![a-z0-9])")


def institution_named_after(plain: str, subject: str, story_text: str = "") -> bool:
    """The file names `subject` only as the start of an institution's name ("Pearl Harbor Naval Shipyard", "Pearl Harbor
    Survivors Association") that the story does not name: that institution's picture, not the subject's. `plain` is the
    lowercased file name and title with punctuation as spaces."""
    hits = list(re.finditer(r"(?<![a-z0-9])" + re.escape(subject) + r" ", plain))
    if not hits:
        return False
    story = " " + re.sub(r"[\s_\-,.:;()'’\"]+", " ", (story_text or "").lower()) + " "
    for h in hits:
        m = _INSTITUTION_TAIL_RE.match(plain, h.end())
        if not m or f" {subject} {m.group(0)} " in story:
            return False                     # the subject itself, or the institution the story is about
    return True


# Dec 15, render 890: CultureMap's "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth" searched "Frida Kahlo"
# and drew Commons' "Cáctus en Museo Casa Estudio Diego Rivera y Frida Kahlo.jpg": two cacti dressed in a hat, a bandana and a
# flower crown before a red wall at the Mexico City museum. The file named her only at the end of the museum's name. A Spanish,
# Portuguese, Italian or French place name starts with what the place is ("Museo ...", "Casa ...", "Calle ...", "Rue ..."), and a
# subject named after that word, within the same name, is whom the place is named for: the picture is the place's.
# (`institution_named_after` reads the English order, "Pearl Harbor Naval Shipyard".) Words that also start English names
# ("Centro" is downtown, "Plaza", "Hospital Corpsman", "Metro", "Via", "Avenue", "Place") are left out.
_PLACE_HEADS = frozenset("""museo museu musée musee casa calle avenida paseo parque jardín jardin colegio escuela instituto
    universidad biblioteca teatro estadio aeropuerto estación estacion puente fundación fundacion galería galeria mercado
    panteón panteon rue lycée lycee école ecole gare piazza stazione scuola liceo ospedale praça praca rua escola""".split())
# a word that ends the place's name and starts the rest of the file name: "Cáctus en Museo ...", "Frida Kahlo en la Casa Azul"
_PLACE_NAME_ENDS = frozenset("""en in at with con por by from near during durante para for visiting visits visita frente dentro
    inside outside dans chez nel nella presso em""".split())
_NAME_PART_BREAK_RE = re.compile(r"[,;:()\[\]/|]|\s[-–—]+\s|\.\s")


def named_for_place(titled: str, subject: str, story_text: str = "") -> bool:
    """The file names `subject` only inside a place's name that starts with what the place is, the Spanish, Portuguese,
    Italian or French way ("Museo Casa Estudio Diego Rivera y Frida Kahlo", "Calle Frida Kahlo", "Rue Frida Kahlo"), and the
    story does not name that place: the place's picture, not the subject's. `titled` is the lowercased file name and title;
    `subject` is written the way the file title is read (punctuation as spaces)."""
    from urllib.parse import unquote
    words = subject.split()
    if not words:
        return False
    story = " " + re.sub(r"[\s_\-,.:;()'’\"]+", " ", (story_text or "").lower()) + " "
    hits = 0
    for part in _NAME_PART_BREAK_RE.split(unquote(titled or "").lower().replace("_", " ")):
        toks = re.sub(r"[\s\-.'’\"]+", " ", part).split()
        for i in range(len(toks) - len(words) + 1):
            if toks[i:i + len(words)] != words:
                continue
            hits += 1
            head = None
            for j in range(i - 1, max(-1, i - 7), -1):       # the six words before it, within this part of the name
                if toks[j] in _PLACE_NAME_ENDS:
                    break
                if toks[j] in _PLACE_HEADS:
                    head = j
                    break
            if head is None:
                return False                                  # the subject itself
            if f" {' '.join(toks[head:i + len(words)])} " in story:
                return False                                  # the place the story is about
    return hits > 0


def km_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (latitude, longitude) points, in kilometres."""
    import math
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def placed_elsewhere(cand: "PhotoCandidate", story_text: str, home: tuple[float, float] | None = None,
                     radius_km: float = HOME_RADIUS_KM) -> bool:
    """A picture standing in for the story (a beat search) whose own Commons record sets it somewhere the story is not: a
    category naming a country, another US state or a world city the story never names, or (for a local story, `home` given)
    a camera more than `radius_km` from home. Only stand-ins are asked: a named subject (a person, a team, a building, a
    plant) is the same wherever its picture was taken, and Commons files nature and objects by country. (A company's picture
    taken abroad, for a story set here, is `set_abroad`'s; one of its buildings in another state, `facility_elsewhere`'s.)"""
    if cand.places and story_text and foreign_place_photo(cand.places, story_text):
        return True
    return bool(home and cand.where and km_between(home, cand.where) > radius_km)


# Dec 8, render 658: WFAA's "Waymo expands service area in Dallas" drew "Waymo muc 20261030 152229.jpg", "Waymo test and
# surveying car in Munich, Germany" ("2026 in Munich" among its categories), German plates and German lettering on the tailgate.
# A company's car, store or plane is the company wherever it was photographed, but a story set here shown with a scene abroad
# reads as another country's news. People stay out: a person is the same person on a visit to Munich. (A company's campus, plant
# or offices in another state are one place too: `facility_elsewhere`.)
_ABROAD_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(c) for c in sorted(_COUNTRIES + _WORLD_CITIES, key=len, reverse=True))
                        + r")(?![a-z])")
HOME_SCOPES = ("local", "dfw", "texas")


def set_abroad(cand: "PhotoCandidate", story_text: str) -> bool:
    """The file's own record (its description or its Commons categories) sets it in another country, or a world city, that the
    story never names: "Waymo test and surveying car in Munich, Germany" for Waymo's Dallas service area."""
    blob = _SPECIES_NAMED_FOR_A_COUNTRY_RE.sub(" ", re.sub(r"[_\s]+", " ", f"{cand.alt or ''} {cand.places or ''}".lower()))
    story = (story_text or "").lower()
    return any(m.group(1) not in story for m in _ABROAD_RE.finditer(blob))


# Dec 15, render 895: NBC 5's "Lockheed Martin signs one of largest office leases in US at former American Airlines HQ" (a
# 730,000-square-foot building at 4333 Amon Carter Blvd. in Fort Worth) drew Commons' "Lockheed Martin Waterton Campus", its
# description "Lockheed Martin Waterton Campus outside of Denver, Colorado, U.S." and "Buildings in Jefferson County, Colorado"
# among its categories: the company's campus in the Colorado foothills. A company's car, plane or store is the company wherever it
# was photographed, but a campus, a plant, offices or a headquarters is one place: for a story set here, a building the file's own
# record sets in another state, a country or a world city the story never names is that place's building, and reads as its news.
# The file name seldom says where; its description and categories do. It holds whatever the search was for: "Lockheed Martin"
# reads like a person's name, so `set_abroad` never asked.
def facility_elsewhere(cand: "PhotoCandidate", story_text: str) -> bool:
    """The file is a company's building (its name or title says campus, headquarters, plant, offices, a factory, a warehouse or
    a hangar) and its description or Commons categories set it in another US state, a country or a world city the story never
    names: "Lockheed Martin Waterton Campus", "outside of Denver, Colorado", for an office lease in Fort Worth."""
    name = unquote(cand.source_url.rsplit("/", 1)[-1]).replace("_", " ")
    if not story_text or not _FACILITY_RE.search(f"{name} {cand.title or ''}"):
        return False
    return foreign_place_photo(f"{cand.alt or ''} {cand.places or ''}", story_text)


# Dec 30, render 1453: KXAN's "Texas State Parks to host over 180 First Day Hike events" drew Commons' "First Day Hike 2026
# Grayson Highlands", a ranger leading hikers over frosted balds in the Virginia mountains, credited "Virginia State Parks": the
# name of an event held in every state matched, and nothing in the file's name said where. A state's parks, roads, wildlife,
# natural resources or tourism office photographs its own state's land: for a story set here, a file such an office of another
# state made (its credit, title or description says so) is that state's picture, unless the story names that state. Offices
# that photograph people (a governor's, the state police, the guard) stay out: a person is the same person in another state.
_AGENCY_STATES = tuple(sorted(_US_STATES + ("virginia", "georgia", "washington", "indiana", "maine", "montana"), key=len, reverse=True))
_LAND_AGENCY_RE = re.compile(
    r"(?<![a-z])(" + "|".join(re.escape(s) for s in _AGENCY_STATES) + r")(?:\s+state)?\s+(?:"
    r"parks?(?:\s+(?:and|&)\s+(?:recreation|wildlife|tourism))?(?:\s+(?:department|division|service|commission|system))?|"
    r"(?:department|dept\.?|division|office|bureau)\s+of\s+(?:transportation|natural\s+resources|conservation|parks|forestry|"
    r"tourism|wildlife|fish\s+(?:and|&)\s+(?:wildlife|game)|environmental\s+(?:quality|protection)|travel)|"
    r"dot|(?:fish|game)\s+(?:and|&)\s+(?:wildlife|game|fish|parks)|wildlife\s+resources|natural\s+resources|forest\s+service|"
    r"tourism)(?![a-z])", re.I)
_LAND_AGENCY_SHORT = {"wsdot": "washington", "ncdot": "north carolina", "vdot": "virginia", "mndot": "minnesota",
                      "penndot": "pennsylvania", "massdot": "massachusetts", "njdot": "new jersey", "nysdot": "new york",
                      "caltrans": "california", "modot": "missouri", "indot": "indiana", "wisdot": "wisconsin", "wydot": "wyoming",
                      "ladotd": "louisiana", "kytc": "kentucky", "nc state parks": "north carolina", "ny state parks": "new york"}
_LAND_AGENCY_SHORT_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(k) for k in _LAND_AGENCY_SHORT) + r")(?![a-z])", re.I)


def other_state_land_photo(cand: "PhotoCandidate", story_text: str) -> str:
    """The state whose parks, roads, wildlife, natural resources or tourism office made the file (its credit, title or
    description says so), when that state is not Texas and the story never names it: "Virginia State Parks" for Texas State
    Parks' First Day Hikes. Empty when the file is no such office's, or the story names that state."""
    blob = re.sub(r"[_\s]+", " ", " ".join([cand.credit or "", cand.title or "", cand.alt or ""]))
    states = [m.group(1).lower() for m in _LAND_AGENCY_RE.finditer(blob)]
    states += [_LAND_AGENCY_SHORT[m.group(1).lower()] for m in _LAND_AGENCY_SHORT_RE.finditer(blob)]
    story = re.sub(r"\s+", " ", fold(story_text or "")).lower()
    for state in states:
        if state == "virginia" and re.search(r"(?<![a-z])(?<!west )virginia(?![a-z])", story):
            continue
        if state != "virginia" and re.search(rf"(?<![a-z]){re.escape(state)}(?![a-z])", story):
            continue
        return state
    return ""


# Dec 8, render 662: "Bahnhof, Lärmschutzwand SO, Star Wars, 2026 Tárnok.jpg" (its description "noise barrier with murals by the
# members of the TCH Art Association of Tárnok", its categories "Street art of Star Wars") went to Variety's story on Star Wars
# Magic: The Gathering sets: a mural, graffiti or street art of a subject is a wall someone painted, not the subject, unless the
# story is about the wall. The file name rarely says so; its description and categories do.
_STREET_ART_RE = re.compile(r"\b(?:murals?|graffiti|graffito|street[- ]art)\b", re.I)


def street_art_photo(cand: "PhotoCandidate", story_text: str) -> bool:
    blob = re.sub(r"[_\s]+", " ", " ".join([cand.source_url.rsplit("/", 1)[-1], cand.title or "", cand.alt or "", cand.places or ""]))
    return bool(_STREET_ART_RE.search(blob)) and not _STREET_ART_RE.search(story_text or "")


def abroad_matters(label: str, scope: str) -> bool:
    """A named subject other than a person (a company, its cars, stores or planes, a product) in a story set here (local, DFW
    or Texas): its picture must not be a scene abroad."""
    if not (label or "").startswith("entity:") or (scope or "local") not in HOME_SCOPES:
        return False
    from .subject import looks_like_person
    return not looks_like_person(label.split(":", 1)[1])


def find_photo(query: "str | list[str]", settings, state: State | None = None, exclude: set[str] | None = None,
               avoid_words: tuple[str, ...] = (), fallback: bool = True, taken_after: str = "",
               story_text: str = "", headline: str = "", stand_in: bool = False,
               home: tuple[float, float] | None = None, at_home: bool = False, home_story: bool = False,
               any_age: bool = False) -> PhotoCandidate | None:
    """Pexels first (best quality, simplest license), Wikimedia Commons as the fallback.

    Tries the given query/queries in order, then generic city queries, and skips photos used earlier in this run or recently
    posted. `avoid_words` are place names the photo must not be labelled with (a "Texas skyline" hit that is really Houston).
    `stand_in` marks a beat search (a picture standing in for the story, not of its subject): its file must not be set
    somewhere the story is not, and for a local story (`home` given) must have been taken near home when it says where.
    `at_home` marks a named subject other than a person in a story set here: its file must not be a scene abroad.
    `home_story` marks any story set here (local, DFW or Texas): a company's building the file sets in another state is not its
    picture. `any_age` takes a file of any age (an obituary's portrait, render 1360): no ten-year bar.
    """
    city = settings.brand.get("city", "Fort Worth")
    base = [query] if isinstance(query, str) else list(query or [])
    queries = [q or "" for q in base] + ([f"{city} skyline", f"{city} Texas downtown"] if fallback else [])
    tried: set[str] = set()
    for item in queries:
        avoid: tuple[str, ...] = ()
        require: tuple[str, ...] = ()
        if isinstance(item, tuple):  # (query, words that disqualify a file name[, words the file name must contain])
            # Dec 9, render 685: the name is read the way the file title is ("Children's Place" -> "children s place"), or a
            # possessive or an initial in it ("Portillo's", "St. Nick") could never match the title it names
            require = tuple("|".join(a for a in (re.sub(r"[\s_\-,.:;()'’\"]+", " ", alt.lower()).strip() for alt in w.split("|")) if a)
                            for w in item[2]) if len(item) > 2 else ()
            item, avoid = item[0], tuple(item[1])
        q = re.sub(r"\s+", " ", item or "").strip()
        if not q or q.lower() in tried:
            continue
        tried.add(q.lower())
        for cand in (c for found in _search_each(q, settings) for c in found):
            if unsafe_photo(cand) or not_a_photo(cand) or archive_photo(cand) or (stale_photo(cand) and not any_age) or \
                    other_production(cand):
                continue
            if exclude and (cand.id in exclude or cand.family in exclude):
                continue
            name = cand.source_url.rsplit("/", 1)[-1].lower().replace("_", " ")
            titled = name + " " + (cand.title or "").lower()
            if "inaturalist" in avoid and _SPECIES_FILE_RE.match(name):
                continue                  # Nov 24: "Acacia cyclops 452574694.jpg" (seed pods) for the X-Men's Cyclops
            if other_event_photo(name + " " + (cand.title or ""), q, story_text):
                continue                  # another place's grand opening is not this one
            if homonym_photo(name + " " + (cand.title or ""), q, story_text):
                continue                  # a yacht in the Golden Globe Race is not the Golden Globe awards (render 614)
            if other_sport_photo(name + " " + (cand.title or ""), story_text):
                continue                  # a volleyball team at the White House is not a football story
            if other_team_photo(name + " " + (cand.title or ""), story_text):
                continue                  # the Stars against the Kraken last March is not the Stars' arena question
            if politician_photo(name + " " + (cand.title or ""), cand.credit or "", story_text):
                continue                  # a president holding the jersey is not the team's new pitcher
            if unnamed_person_photo(cand.title or cand.source_url.rsplit("/", 1)[-1].replace("_", " "), q, story_text):
                continue                  # a stranger's portrait: the worst mistake a page can make
            if other_person_photo(cand.title or cand.source_url.rsplit("/", 1)[-1].replace("_", " "), headline):
                continue                  # the injured teammate is not the new signing
            if companion_photo(cand.title or cand.source_url.rsplit("/", 1)[-1].replace("_", " "), q, story_text):
                continue                  # Buffett at lunch with a man the story never names (render 571)
            if person_aircraft_photo(cand.title or cand.source_url.rsplit("/", 1)[-1].replace("_", " "), q, story_text):
                continue                  # Harrison Ford's jet is not Harrison Ford
            if not stand_in and likeness_photo(cand, q, story_text):
                continue                  # Dec 15, render 895: a Day of the Dead calavera dressed as Frida Kahlo is not Kahlo
            if facility_for_other_news(cand.title or cand.source_url.rsplit("/", 1)[-1].replace("_", " "), story_text):
                continue                  # a company's hangar is not its satellite approval
            if film_set_photo(name + " " + (cand.title or ""), story_text):
                continue                  # a film set's street and crowd are not the character (render 1027)
            if protest_photo(name + " " + (cand.title or ""), story_text):
                continue                  # a man in a Spider-Man suit at a protest scuffle is not the film (render 1370)
            if rail_for_air_travel(cand.source_url.rsplit("/", 1)[-1].replace("_", " ") + " " + (cand.title or ""), q, story_text):
                continue                  # a TEXRail train at the airport's station is not holiday air travel (render 1029)
            if shop_for_institution(name + " " + (cand.title or ""), q, story_text):
                continue                  # the campus bookstore and a café's sign are not SMU's Nike deal (render 797)
            if story_text and foreign_place_photo(name + " " + (cand.title or ""), story_text):
                continue                  # Wiki Advocates Philippines are not Fort Worth's healthcare honorees
            if street_art_photo(cand, story_text):
                continue                  # Dec 8, render 662: a fan's Star Wars mural on a railway noise wall in Hungary
            if avoid and (any(w in titled for w in avoid) or " - " in titled):   # "Artist - Venue, 2022.jpg" is a performance photo
                continue
            plain = " " + re.sub(r"[\s_\-,.:;()'’\"]+", " ", titled).strip() + " "    # "Ty_Myers_2025.jpg" -> " ty myers 2025 jpg "
            if avoid_words:
                blob = " ".join([name, cand.alt or "", cand.credit or "", cand.url or ""]).lower()
                if any(w in blob for w in avoid_words):
                    continue
            if at_home and set_abroad(cand, story_text):
                continue                  # Dec 8, render 658: a Waymo test car in Munich for Waymo's Dallas service area
            if home_story and facility_elsewhere(cand, story_text):
                continue                  # Dec 15, render 895: Lockheed Martin's Colorado campus for its Fort Worth office lease
            if home_story and other_state_land_photo(cand, story_text):
                continue                  # Dec 30, render 1453: Virginia State Parks' First Day Hike for Texas State Parks'
            if aircraft_from_road(cand, story_text):
                continue                  # Dec 15, render 896: an American Airlines A320 "seen from I-395", a speck over a bridge
            if stand_in and placed_elsewhere(cand, story_text, home):
                continue                  # Dec 4, render 507: Natchitoches, Louisiana's riverbank lights for Fort Worth's
            if require and not all(any(f" {alt} " in plain for alt in w.split("|")) for w in require):
                continue                                      # the subject, whole and in order, in the file name or its title ("hippo|hippopotamus")
            if require and story_text and any(common_word_only(cand.source_url.rsplit("/", 1)[-1] + " " + (cand.title or ""), w,
                                                               plain, story_text) for w in require):
                continue                                      # "(vue ouest)", French for "west view", is not Vue the cinema chain (render 1138)
            if require and any(all(vantage_only(plain, alt) for alt in w.split("|") if f" {alt} " in plain) for w in require):
                continue                                      # "... seen from Reunion Tower": the view from the subject, not the subject
            if require and len(require[0].split()) > 1 and \
                    all(institution_named_after(plain, alt, story_text) for alt in require[0].split("|") if f" {alt} " in plain):
                continue                                      # "Pearl Harbor Naval Shipyard ...": the shipyard, not Pearl Harbor (render 560)
            if require and all(named_for_place(titled, alt, story_text) for alt in require[0].split("|") if f" {alt} " in plain):
                continue                                      # "Museo Casa Estudio Diego Rivera y Frida Kahlo": the museum's cacti (render 890)
            if taken_after:                                   # an event wants a picture from the event, not from years ago
                taken = iso_date(cand.taken)
                if not taken or taken < taken_after:
                    continue
                if any(int(y) < int(taken_after[:4]) for y in _YEAR_RE.findall(titled)):
                    continue                                  # "Sonny Dykes at 2016 Bay Area College Football Media Day.jpg"
            if state and state.photo_recently_used(cand.id):
                continue
            return cand
    return None
