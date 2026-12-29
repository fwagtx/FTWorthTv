"""Pull candidate photos for a curated, verified photo library from Wikimedia Commons: landmarks, venues, institutions
and generic beats, by Commons category (exact subject) with a full-text search as the fallback.

Only public-domain, CC0, CC BY and CC BY-SA files are kept, with the credit line of each in candidates.json. A person
then looks at the contact sheets and keeps the ones that really show the subject (scripts/build_photo_library.py).

    python scripts/fetch_photo_library.py out/library            # all topics
    python scripts/fetch_photo_library.py out/library skyline tcu # some topics
    python scripts/fetch_photo_library.py out/library sunshine --months=11,12,1,2   # only files taken in those months

Dec 16 check-in: from November to February the sunshine beat had one picture in season (Downtown_Fort_Worth.jpg), which
went out with the Dec 15 and Dec 16 morning forecasts and was 11 of the last 80 photos. The Dec 7 fetch searched winter
words and found summer bridges, a shopping mall and churches: a title rarely names its month, but the camera's date does.
`--months` keeps only files whose capture date (DateTimeOriginal) falls in those months, and scans more of each category.
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
from pathlib import Path

import requests

API = "https://commons.wikimedia.org/w/api.php"
UA = "FTWorthTv-photo-library/0.1 (open-licence local photos for a community news page; github.com/fwagtx/FTWorthTv)"
OK_LICENSES = ("public domain", "cc0", "cc by", "cc-by", "pd")
SKIP_WORDS = ("map", "logo", "flag", "seal", "diagram", "chart", "poster", "screenshot", "plan", "scan", "postcard",
              "drawing", "painting", "sketch", "1900", "1910", "1920", "1930", "1940", "1950", "1960", "1970", "1980")
PER_TOPIC = 6
MIN_WIDTH = 1100
PACE = 1.2          # seconds between requests to Commons

# topic -> (Commons categories to try, search queries to try)
TOPICS: dict[str, tuple[list[str], list[str]]] = {
    # Dec 16: Commons names these "Fort Worth, Texas skylines", "Downtown Fort Worth, Texas" and "Sundance Square (Fort
    # Worth, Texas)"; the old names held no file and no subcategory, so these topics only ever came from the searches
    "skyline": (["Fort Worth, Texas skylines"], ["Fort Worth skyline"]),
    # Dec 3: the mayor's two biggest stories of the week (weighing a fourth term; not running) went unposted for want of
    # a verified photo of her
    "mattie-parker": (["Mattie Parker"], ["Mattie Parker", "Mayor Mattie Parker Fort Worth"]),
    # Dec 25, render 1291: "Gov. Greg Abbott grants Christmas pardons to four Texans" went without a picture twice: the planner
    # searched for him and none of the day's Commons or Openverse results passed, while Dec 21's search had found his NASA
    # portrait among Commons' newest uploads. The governor is in the news every week; his portrait is filed once, by eye
    "greg-abbott": (["File:Greg Abbott at NASA 2024 (3x4 cropped).jpg", "Greg Abbott"], ["Greg Abbott", "Governor Greg Abbott"]),
    # Dec 27, render 1361: the obituary of former congressman Martin Frost (D-Fort Worth/Arlington) searched his name and drew a
    # stranger's portrait (a young man of the same name); Commons' "Category:Martin Frost" is a German WWI illustrator's 55 battle
    # paintings, so his own portrait is looked for by name and office only, and checked by eye.
    # Dec 28: both fetches (photolib/26 and /29) were told "Search is currently too busy" for every query naming his office, and
    # the one search that ran found only the illustrator: his own Wikipedia article's lead image is asked for first, with no search.
    # photolib/30 found it, "File:Martin Frost-Congressional Portrait.jpg", at 271x349: Commons holds no copy of him large enough
    # for a card (the searches, once answered, gave the illustrator's six paintings again), so his stories go without a picture
    "martin-frost": (["wikipedia:Martin Frost", "wikipedia:Martin Frost (politician)"],
                     ["Martin Frost congressman", "Martin Frost official portrait", "Martin Frost Texas", "Martin Frost"]),
    # Dec 28, render 1377: The Texas Tribune's "Gina Hinojosa keeping Texas’ longtime disaster chief ..." searched the
    # governor-elect and found only a 2024 convention photo of four lawmakers, three of whom the story never names; refused
    # (companion rule), the story waits with no picture. She takes office in January and will lead statewide news every
    # week, so her own portrait is looked for once and checked by eye
    "gina-hinojosa": (["Gina Hinojosa"], ["Gina Hinojosa", "Gina Hinojosa Texas House", "Gina Hinojosa governor",
                                          "Gina Hinojosa portrait"]),
    "skyline-night": ([], ["Fort Worth skyline night"]),
    "downtown": (["Downtown Fort Worth, Texas"], ["Downtown Fort Worth street"]),
    "sundance-square": (["Sundance Square (Fort Worth, Texas)"], ["Sundance Square Fort Worth"]),
    "courthouse": (["Tarrant County Courthouse"], ["Tarrant County Courthouse"]),
    "city-hall": (["Fort Worth City Hall"], ["Fort Worth City Hall Texas"]),
    "transit": (["Trinity Metro", "Fort Worth Central Station", "Fort Worth Intermodal Transportation Center"], ["Trinity Metro bus Fort Worth", "TEXRail train"]),
    "stockyards": (["Fort Worth Stockyards"], ["Fort Worth Stockyards cattle drive"]),
    "tcu": (["Texas Christian University"], ["TCU campus Fort Worth"]),
    "tcu-football": (["Amon G. Carter Stadium", "TCU Horned Frogs football"], ["Amon G. Carter Stadium", "TCU Horned Frogs football game", "TCU football Fort Worth"]),
    "northwest-isd": (["Northwest Independent School District"], ["Byron Nelson High School Trophy Club", "Northwest High School Justin Texas", "V. R. Eaton High School Haslet", "Northwest ISD"]),
    "keller-isd": (["Keller Independent School District"], ["Keller High School Texas", "Keller ISD"]),
    "fwisd": (["Fort Worth Independent School District"], ["Paschal High School Fort Worth", "Arlington Heights High School Fort Worth", "Fort Worth ISD school"]),
    "school-bus": (["School buses in Texas"], ["yellow school bus Texas", "school bus Texas"]),
    "stock-market": (["Nasdaq MarketSite", "New York Stock Exchange building"], ["Nasdaq MarketSite Times Square", "New York Stock Exchange facade", "Wall Street bull statue"]),
    "anthropic": (["Anthropic (company)", "Dario Amodei", "Claude (language model)"], ["Dario Amodei", "Anthropic logo", "Anthropic AI company", "Claude Anthropic"]),
    "classroom": (["Classrooms in Texas", "Empty classrooms"], ["empty classroom desks", "school hallway lockers"]),
    "uta": (["University of Texas at Arlington"], ["University of Texas at Arlington campus"]),
    "dickies-arena": (["Dickies Arena"], ["Dickies Arena Fort Worth"]),
    "will-rogers": (["Will Rogers Memorial Center"], ["Will Rogers Memorial Center Fort Worth"]),
    "att-stadium": (["AT&T Stadium"], ["AT&T Stadium Arlington"]),
    "globe-life-field": (["Globe Life Field"], ["Globe Life Field Arlington"]),
    "aac": (["American Airlines Center"], ["American Airlines Center Dallas"]),
    "toyota-stadium": (["Toyota Stadium (Texas)"], ["Toyota Stadium Frisco"]),
    "water-gardens": (["Fort Worth Water Gardens"], ["Fort Worth Water Gardens"]),
    "kimbell": (["Kimbell Art Museum"], ["Kimbell Art Museum"]),
    "modern": (["Modern Art Museum of Fort Worth"], ["Modern Art Museum of Fort Worth"]),
    "bass-hall": (["Bass Performance Hall"], ["Bass Performance Hall Fort Worth"]),
    "zoo": (["Fort Worth Zoo"], ["Fort Worth Zoo"]),
    "botanic-garden": (["Fort Worth Botanic Garden"], ["Fort Worth Botanic Garden"]),
    "trinity-river": (["Trinity River in Fort Worth, Texas", "Trinity Park (Fort Worth, Texas)"], ["Trinity River Fort Worth trail"]),
    "highway": (["Interstate 35W (Texas)", "Interstate 30 in Texas"], ["Fort Worth freeway", "Interstate 35W Fort Worth"]),
    "police": (["Fort Worth Police Department"], ["Fort Worth police car", "Fort Worth Police Department"]),
    "fire": (["Fort Worth Fire Department"], ["Fort Worth Fire Department truck"]),
    "schools": (["Fort Worth Independent School District", "High schools in Fort Worth, Texas"], ["Fort Worth high school building", "Fort Worth ISD school"]),
    "hospital": (["Hospitals in Fort Worth, Texas"], ["Fort Worth hospital", "JPS Health Network"]),
    "arlington": (["Arlington, Texas", "Downtown Arlington, Texas"], ["Arlington Texas downtown", "Arlington Texas city hall"]),
    # Nov 25: the airport's own category gave three rail-station photos (TEXRail at Terminal B), which went on an air-travel story
    "dfw-airport": (["Terminals of Dallas/Fort Worth International Airport", "Aircraft at Dallas/Fort Worth International Airport"],
                    ["DFW Airport terminal gate", "DFW Airport American Airlines planes"]),
    "alliance": (["Fort Worth Alliance Airport"], ["Alliance Airport Fort Worth"]),
    "convention-center": (["Fort Worth Convention Center"], ["Fort Worth Convention Center"]),
    "texas-motor-speedway": (["Texas Motor Speedway"], ["Texas Motor Speedway"]),
    "dallas-skyline": (["Skylines of Dallas"], ["Dallas skyline"]),
    "houston-skyline": (["Skylines of Houston"], ["Houston skyline"]),
    "austin-skyline": (["Skylines of Austin, Texas"], ["Austin Texas skyline"]),
    "san-antonio-skyline": (["Skylines of San Antonio"], ["San Antonio skyline"]),
    "capitol": (["Texas State Capitol"], ["Texas State Capitol building"]),
    "heb": (["H-E-B"], ["H-E-B store Texas"]),
    "bucees": (["Buc-ee's"], ["Buc-ee's store"]),
    "whataburger": (["Whataburger"], ["Whataburger restaurant"]),
    "ut-austin": (["Darrell K Royal–Texas Memorial Stadium", "University of Texas at Austin"], ["Texas Longhorns stadium"]),
    "texas-am": (["Kyle Field"], ["Kyle Field Texas A&M"]),
    "texas-tech": (["Jones AT&T Stadium"], ["Texas Tech Jones Stadium"]),
    "baylor": (["McLane Stadium"], ["McLane Stadium Baylor"]),
    "smu": (["Gerald J. Ford Stadium", "Southern Methodist University"], ["SMU campus Dallas Hall"]),
    "unt": (["University of North Texas"], ["University of North Texas campus"]),
    "nrg-stadium": (["NRG Stadium"], ["NRG Stadium Houston"]),
    "daikin-park": (["Minute Maid Park", "Daikin Park"], ["Astros ballpark Houston"]),
    "toyota-center": (["Toyota Center"], ["Toyota Center Houston"]),
    "frost-bank-center": (["Frost Bank Center", "AT&T Center"], ["Spurs arena San Antonio"]),
    "storm": ([], ["Texas thunderstorm clouds", "supercell Texas"]),
    "ice": ([], ["ice storm Texas road", "snow Dallas Fort Worth"]),
    "frost": (["Frost"], ["frost on grass", "frost covered leaves", "hoarfrost plants"]),   # a dry freeze (Nov 23)
    "heat": ([], ["Texas summer sun heat"]),
    # Dec 7: from November to February one file of the sunshine beat is in season ("Downtown Fort Worth", bare trees), so every
    # sunny forecast drew it: six of the last 61 photos, the Dec 6 and Dec 7 forecasts back to back. Clear days over the city
    # (the first fetch found summer bridges and a rainy Dallas tour: a file named for a winter month is a winter picture)
    "sunshine": (["Fort Worth, Texas skylines", "Downtown Fort Worth, Texas", "Sundance Square (Fort Worth, Texas)",
                  "Fort Worth Water Gardens", "Trinity Park (Fort Worth, Texas)"],
                 ["Fort Worth December", "Fort Worth January", "Fort Worth February",
                  "Fort Worth skyline winter", "Fort Worth skyline blue sky", "Downtown Fort Worth skyline"]),
    "bbq": (["Barbecue in Texas"], ["Texas barbecue brisket plate"]),
    "tacos": ([], ["tacos plate Texas"]),
    "power": ([], ["transmission lines Texas", "ERCOT"]),
    # Nov 24: the gas-prices story drew a 1970s pump from an archive account, then a Flickr pump stamped 2010: a nozzle or a
    # modern dispenser with no price showing; recent uploads only
    "gas": (["Fuel nozzles", "Fuel dispensers in the United States"], ["gas pump nozzle refueling car", "fuel nozzle car tank",
                                                                       "gas station fuel pump", "refueling car gas station"]),
    "rain": ([], ["rain umbrella street", "rainy day city street", "raindrops window"]),   # Nov 24: showers had no rain photo
    "courtroom": ([], ["courtroom gavel"]),
    "voting": ([], ["polling place Texas vote here sign"]),
    "money": ([], ["US dollars cash"]),
    "classroom": ([], ["empty classroom desks"]),
    "grocery": ([], ["grocery store aisle"]),
    "apartments": ([], ["apartment construction Texas"]),
    "housing": ([], ["suburban houses Texas"]),
    "jail": (["Tarrant County Jail"], ["jail cell bars"]),
    # Dec 25, render 1284: NBC 5's "Future of Flock cameras in North Texas could become clearer in 2027" (the cameras' state
    # funding and oversight) had no picture: the station's own photos are not ours, and the library held no plate camera.
    # The company's camera on its pole, or a US plate reader; never a UK ANPR gantry for a Texas story
    "plate-camera": (["Flock Safety", "Automatic number-plate recognition in the United States",
                      "Automatic number-plate recognition cameras"],
                     ["Flock Safety camera", "Flock camera pole", "license plate reader camera", "automated license plate reader"]),
    # the national "big moments" beat: launches, finales, tours, holidays, jackpots
    "gaming": (["Gamepads", "DualSense", "DualShock 4", "Xbox Wireless Controller", "Nintendo Switch Pro Controller", "PlayStation 5 consoles",
                "Xbox Series X and Series S"], ["gamepad controller hands", "DualSense controller", "Xbox controller"]),
    "concert": (["Concert audiences", "Concert crowds"], ["concert crowd stage lights"]),
    "movies": (["Movie theaters in Texas", "Cinema auditoriums"], ["movie theater auditorium seats"]),
    "streaming": (["Television remote controls"], ["television remote couch"]),
    "lottery": (["Texas Lottery", "Powerball", "Lottery tickets"], ["Texas Lottery", "Texas Lottery ticket", "lottery ticket"]),
    "thanksgiving": (["Thanksgiving dinners"], ["Thanksgiving turkey dinner"]),
    "christmas": (["Christmas lights in Texas", "Christmas lights"], ["Christmas lights house night"]),
    "fireworks": (["Fireworks in Texas"], ["fireworks display night"]),
    "parade": (["Macy's Thanksgiving Day Parade"], ["Thanksgiving Day Parade balloon"]),
    "shopping": (["Black Friday"], ["Black Friday shopping crowd"]),
    "smartphone": (["IPhone 17", "IPhone 16"], ["smartphone in hand"]),
    "nfl": (["Super Bowl LIX", "Vince Lombardi Trophy"], ["NFL football field"]),
    "space": (["SpaceX Starship", "Starbase"], ["SpaceX Starship launch"]),
    "eclipse": (["Solar eclipse of April 8, 2024 in Texas"], ["total solar eclipse corona"]),
    "music": (["Vinyl records"], ["vinyl record turntable"]),
}


_TAKEN_RE = re.compile(r"\b(?:19|20)\d\d[-:](0[1-9]|1[0-2])(?:[-:](?:0[1-9]|[12]\d|3[01]))?\b")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
           "december")
_MONTH_NAME_RE = re.compile(r"\b(" + "|".join(_MONTHS) + r")\b(?:\s+\d{1,2},?)?\s+(?:19|20)\d\d\b", re.I)


def taken_month(meta: dict) -> int | None:
    """The month a Commons file was taken, from its camera date (DateTimeOriginal: "2019-12-14 13:45:00", or
    `<time datetime="2021-01-30">30 January 2021</time>`), or None when it has none."""
    raw = str((meta.get("DateTimeOriginal", {}) or {}).get("value", ""))
    m = _TAKEN_RE.search(raw)
    if m:
        return int(m.group(1))
    m = _MONTH_NAME_RE.search(re.sub(r"<[^>]+>", " ", raw))
    return _MONTHS.index(m.group(1).lower()) + 1 if m else None


def main() -> None:
    args = sys.argv[1:]
    months = next((tuple(int(x) for x in a.split("=", 1)[1].split(",") if x.strip())
                   for a in args if a.startswith("--months=")), ())
    args = [a for a in args if not a.startswith("--months=")]
    out = Path(args[0]) if args else Path("out/library")
    wanted = args[1:] or list(TOPICS)
    out.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    s.headers["User-Agent"] = UA
    cands: list[dict] = []
    seen: set[str] = set()

    def get(url: str, **kw) -> requests.Response:
        """Commons rate-limits bursts (HTTP 429): wait and retry, and pace every call."""
        for attempt in range(6):
            r = s.get(url, timeout=60, **kw)
            if r.status_code != 429:
                time.sleep(PACE)
                return r
            wait = float(r.headers.get("Retry-After") or 0) or (10 * (attempt + 1))
            print(f"429 from Commons, waiting {wait:.0f}s")
            time.sleep(wait)
        r.raise_for_status()
        return r

    def pages_for(params: dict, want: int = 0) -> list[dict]:
        """The generator's pages with their image info, following the API's continuation: a batch can hold more files
        than one answer describes, and `want` asks for more files than one batch."""
        base = {"action": "query", "format": "json", "formatversion": 2, "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1400}
        merged: dict = {}
        cont: dict = {}
        busy = 0
        for _ in range(24):
            r = get(API, params={**base, **params, **cont})
            r.raise_for_status()
            j = r.json()
            if j.get("error"):
                info = str((j["error"] or {}).get("info") or "")
                # Dec 28: "Search is currently too busy" answered every query of the Dec 27 and Dec 28 Martin Frost fetches,
                # and the topic came back empty or with the namesake's paintings: wait and ask again, as for a 429
                if "too busy" in info.lower() and busy < 4:
                    busy += 1
                    print(f"Commons search too busy, waiting {20 * busy}s")
                    time.sleep(20 * busy)
                    continue
                print("api error", info)
                break
            for p in (j.get("query", {}) or {}).get("pages", []) or []:
                key = p.get("pageid") or p.get("title")
                if key in merged:
                    if p.get("imageinfo") and not merged[key].get("imageinfo"):
                        merged[key]["imageinfo"] = p["imageinfo"]
                else:
                    merged[key] = p
            cont = j.get("continue") or {}
            described = any(k.startswith("ii") for k in cont)
            if not cont or (not described and len(merged) >= want):
                break
        return list(merged.values())

    def wikipedia_image(article: str) -> str:
        """The lead image of an English Wikipedia article as a Commons "File:" title, or '' when it has none."""
        r = get("https://en.wikipedia.org/w/api.php", params={"action": "query", "format": "json", "formatversion": 2,
                                                              "prop": "pageimages", "piprop": "name", "titles": article,
                                                              "redirects": 1})
        r.raise_for_status()
        pages = (r.json().get("query") or {}).get("pages") or []
        name = (pages[0] if pages else {}).get("pageimage") or ""
        return f"File:{name}" if name else ""

    def category_pages(cat: str, depth: int) -> list[dict]:
        """A category's files and, `depth` levels down, its subcategories' files: Dec 16, "Skylines of Fort Worth, Texas"
        and "Downtown Fort Worth" hold subcategories and no file of their own, and the --months fetch found nothing."""
        pages = pages_for({"generator": "categorymembers", "gcmtitle": f"Category:{cat}", "gcmtype": "file|subcat",
                           "gcmlimit": 50}, want=250 if months else 60)
        files = [p for p in pages if p.get("ns") == 6]
        # a night skyline is never a day's weather, and the skyline-night topic names no category
        subs = [p["title"].split(":", 1)[1] for p in pages if p.get("ns") == 14
                and not re.search(r"\bnight\b", p["title"], re.I)][:10]
        # a category with no file of its own is walked one level down: Dec 25, "Greg Abbott" holds five subcategories
        # and no file, and the fetch found nothing while Commons' search was "too busy"
        if depth > 0 or (depth == 0 and not files):
            for sub in subs:
                try:
                    files += category_pages(sub, depth - 1)
                except Exception as exc:
                    print("subcategory failed", sub, exc)
        dated = [taken_month((((p.get("imageinfo") or [{}])[0]).get("extmetadata") or {})) for p in files]
        print(f"  {cat}: {len(files)} file(s), {sum(1 for p in files if p.get('imageinfo'))} described, "
              f"{len(subs)} subcategories, taken in months {sorted({m for m in dated if m})}, "
              f"{sum(1 for m in dated if months and m in months)} in season")
        return files

    def keep(topic: str, page: dict, how: str) -> bool:
        info = (page.get("imageinfo") or [{}])[0]
        title = page.get("title", "")
        if how.startswith("search:"):
            words = [w for w in re.findall(r"[a-z0-9']+", how[7:].lower()) if w not in ("texas", "the", "of", "at", "in", "and", "store", "building")]
            if sum(1 for w in words if w in title.lower()) < min(2, len(words)):
                return False
        meta = info.get("extmetadata", {}) or {}
        lic = re.sub(r"<[^>]+>", "", (meta.get("LicenseShortName", {}) or {}).get("value", "")).strip()
        mime, w, h = info.get("mime", ""), int(info.get("width") or 0), int(info.get("height") or 0)
        low = title.lower()
        if title in seen or not info.get("url") or mime not in ("image/jpeg", "image/png", "image/svg+xml"):
            return False
        if mime == "image/svg+xml":
            if not info.get("thumburl"):
                return False
            mime, w, h = "image/png", max(w, 1400), max(h, 600)   # the API renders a 1400 px PNG of the vector
        if any(x in low for x in SKIP_WORDS) or not lic or not any(k in lic.lower() for k in OK_LICENSES) or "nc" in lic.lower() or "nd" in lic.lower():
            return False
        if w < MIN_WIDTH or h < 600 or w / max(h, 1) > 3.2 or h / max(w, 1) > 1.6:
            return False
        if months and taken_month(meta) not in months:
            return False
        url = info.get("thumburl") or info["url"]
        try:
            r = get(url)
            if not r.ok or len(r.content) < 30_000:
                return False
        except Exception as exc:
            print("download failed", title, exc)
            return False
        name = f"{topic}--" + re.sub(r"[^a-zA-Z0-9]+", "_", title.replace("File:", "")).strip("_")[:70] + (".png" if mime == "image/png" else ".jpg")
        (out / name).write_bytes(r.content)
        # Commons' fields are HTML: entities become their characters ("Texas A&amp;M" was printed as is, render 1425)
        artist = html.unescape(re.sub(r"<[^>]+>", "", (meta.get("Artist", {}) or {}).get("value", ""))).strip()
        artist = re.sub(r"\s{2,}", " ", artist)[:80] or "Wikimedia Commons contributor"
        desc = html.unescape(re.sub(r"<[^>]+>", "", (meta.get("ImageDescription", {}) or {}).get("value", ""))).strip()[:240]
        cands.append({"file": name, "topic": topic, "title": title, "how": how, "license": lic, "artist": artist,
                      "credit": f"Photo: {artist} via Wikimedia Commons ({lic})", "description": desc,
                      "source_url": info.get("descriptionurl"), "width": w, "height": h, "taken_month": taken_month(meta)})
        seen.add(title)
        return True

    per_topic = PER_TOPIC * 2 if months else PER_TOPIC
    for topic in wanted:
        cats, queries = TOPICS[topic]
        kept = 0
        for cat in cats:
            if kept >= per_topic:
                break
            try:
                if cat.startswith("wikipedia:"):
                    # "wikipedia:<article>": the lead image of the person's own article, with no search and no namesake
                    # (Dec 28: every Commons search for former congressman Martin Frost was "too busy")
                    file_title = wikipedia_image(cat.split(":", 1)[1])
                    print(f"  {cat}: {file_title or 'no lead image'}")
                    pages = pages_for({"titles": file_title}) if file_title else []
                elif cat.startswith("File:"):
                    # "File:<title>" names one file the session has already looked at: no search, no category walk
                    pages = pages_for({"titles": cat})
                else:
                    pages = category_pages(cat, depth=1 if months else 0)
            except Exception as exc:
                print("category failed", cat, exc)
                continue
            pages.sort(key=lambda p: -int(((p.get("imageinfo") or [{}])[0].get("width") or 0)))
            for page in pages:
                if kept >= per_topic:
                    break
                if keep(topic, page, f"category:{cat}"):
                    kept += 1
                elif cat.startswith(("wikipedia:", "File:")):
                    info = (page.get("imageinfo") or [{}])[0]
                    print(f"  not kept: {page.get('title')} ({info.get('width')}x{info.get('height')}, {info.get('mime')})")
        for q in queries:
            if kept >= per_topic:
                break
            try:
                pages = pages_for({"generator": "search", "gsrsearch": f"{q} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 40})
            except Exception as exc:
                print("search failed", q, exc)
                continue
            pages.sort(key=lambda p: -int(((p.get("imageinfo") or [{}])[0].get("width") or 0)))
            for page in pages:
                if kept >= per_topic:
                    break
                if keep(topic, page, f"search:{q}"):
                    kept += 1
        print(f"{topic}: {kept} file(s)")
    (out / "candidates.json").write_text(json.dumps(cands, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(cands)} candidates in {out}")


if __name__ == "__main__":
    main()
