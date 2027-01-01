"""A curated library of verified, openly licensed photos of Fort Worth (and the Texas places the page covers).

Search engines return "Texas" photos that locals recognise as Houston or Dallas in a second. The library is the opposite:
every file in assets/photos/library.json was looked at and filed under a subject, so a Trinity Metro story gets Central
Station, a court story gets the Tarrant County Courthouse and a statewide bill gets the Capitol. The pipeline tries the
library first for the subjects it knows; search providers remain the fallback for everything else (food, concerts ...).
"""
from __future__ import annotations

import html
import json
import logging
import random
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# (phrases in the story text, library topic) - first match wins; specific places before generic beats
TOPIC_RULES: list[tuple[tuple[str, ...], str]] = [
    # a person the session has looked at and filed under her name: Dec 3, render 474, every outlet's "Fort Worth Mayor Mattie
    # Parker won't run for reelection" went without a picture (no one is searched for unseen), and City Hall is not the mayor
    (("mattie parker",), "mattie-parker"),
    # Dec 25, render 1291: "Gov. Greg Abbott grants Christmas pardons to four Texans" went without a picture twice: the search
    # for him found no file that passed that night, while on Dec 21 it had found his NASA portrait. The governor is in the
    # news every week; his portrait, looked at and filed under his name, is his picture (by his whole name, as the mayor's)
    (("greg abbott",), "greg-abbott"),
    # Dec 28, renders 1377-1378: the Tribune's "Gina Hinojosa keeping Texas' longtime disaster chief ..." found only a group
    # photo of her with three other lawmakers, then no picture at all; the governor-elect's portrait, looked at and filed
    # under her whole name, is her picture
    (("gina hinojosa",), "gina-hinojosa"),
    (("dickies arena",), "dickies-arena"),
    (("will rogers", "stock show"), "will-rogers"),
    (("at&t stadium", "cowboys"), "att-stadium"),
    (("globe life", "rangers"), "globe-life-field"),
    (("dallas stars", "stars goalie", "stars win", "stars lose", "stars beat", "nhl"), "stars-ice"),
    (("american airlines center", "mavericks", "mavs"), "aac"),
    (("fc dallas", "toyota stadium"), "toyota-stadium"),
    (("texas motor speedway", "nascar", "indycar"), "texas-motor-speedway"),
    (("horned frogs", "amon g. carter", "amon carter stadium", "tcu football", "sonny dykes", "tcu quarterback", "tcu vs", "vs. tcu",
      "at tcu", "tcu game", "tcu wins", "tcu loses", "tcu beat", "frogs "), "tcu-football"),
    (("tcu",), "tcu"),
    (("ut arlington", "uta ", "uta mavericks", "texas-arlington"), "uta"),
    (("nrg stadium", "houston texans", "texans "), "nrg-stadium"),
    (("daikin park", "minute maid", "astros"), "daikin-park"),
    (("toyota center", "rockets"), "toyota-center"),
    (("frost bank center", "spurs"), "frost-bank-center"),
    (("longhorns", "ut austin", "university of texas at austin", "darrell k royal"), "ut-austin"),
    (("texas a&m", "aggies", "kyle field"), "texas-am"),
    (("texas tech", "red raiders"), "texas-tech"),
    (("baylor", "mclane stadium"), "baylor"),
    (("smu", "mustangs", "southern methodist"), "smu"),
    (("university of north texas", "unt ", "unt's", "mean green"), "unt"),      # "North Texas" alone is the region, never the campus
    (("trinity metro", "texrail", "tex rail", "bus route", "bus rider", "transit", "central station", "microtransit"), "transit"),
    (("tarrant county courthouse", "adoption day", "jury", "verdict", "sentenced", "guilty", "lawsuit", "indicted", "district judge", "courtroom", "courthouse"), "courthouse"),
    (("sundance square",), "sundance-square"),
    (("stockyards", "rodeo", "cattle drive"), "stockyards"),
    (("kimbell",), "kimbell"),
    (("modern art museum", "the modern"), "modern"),
    (("bass hall", "bass performance hall"), "bass-hall"),
    (("fort worth zoo", "zoo "), "zoo"),
    (("botanic garden", "botanical garden"), "botanic-garden"),
    (("water gardens",), "water-gardens"),
    (("convention center",), "convention-center"),
    (("dfw airport", "dfw international", "d/fw airport"), "dfw-airport"),
    (("alliance airport",), "alliance"),
    (("trinity river", "panther island", "trinity trails", "river trail"), "trinity-river"),
    (("h-e-b", "heb "), "heb"),
    (("buc-ee",), "bucees"),
    (("whataburger",), "whataburger"),
    (("ercot", "power grid", "power outage", "outages", "blackout"), "power"),
    (("gas prices", "gasoline", "price of gas", "pump prices"), "gas"),
    # Nov 26, render 265: "Dallas food pantry sees increased need" drew a supermarket aisle: a food bank or pantry is a charity's
    # line, never a grocery store's shelves
    (("snap benefits", "snap ", "food stamps", "grocery", "groceries"), "grocery"),
    (("property tax", "tax rate", "budget", "salary", "salaries", "wages", "raise", "cost of living", "paycheck"), "money"),
    (("election", "ballot", "early voting", "polls open", "runoff", "voters"), "voting"),
    (("keller isd", "keller high", "fossil ridge", "timber creek", "keller central"), "keller-isd"),
    (("northwest isd", "byron nelson high", "eaton high", "northwest high school"), "northwest-isd"),
    (("isd", "school district", "school board", "enrollment", "students", "teachers", "superintendent", "classroom", "high school", "elementary"), "school-bus"),
    (("isd", "school district", "school board", "enrollment", "students", "teachers", "superintendent", "classroom", "high school", "elementary"), "schools"),
    (("city council", "city hall", "council members", "councilmember", "ordinance", "city manager", "mayor "), "city-hall"),
    (("hospital", "medical center", "jps health", "texas health", "cook children", "baylor scott", "er visits", "patients"), "hospital"),
    (("fire department", "firefighters", "house fire", "apartment fire", "fire crews", "blaze"), "fire"),
    (("jail", "inmate", "detention center", "booked into"), "jail"),
    (("i-35w", "i-30", "i-20", "i-820", "loop 820", "highway", "freeway", "lanes", "crash", "wreck", "pileup", "road closure", "txdot", "interstate"), "highway"),
    (("police", "fwpd", "officers", "shooting", "shot ", "stabbing", "robbery", "homicide", "murder", "arrested", "suspect", "wanted", "carjack", "burglar", "theft"), "police"),
    (("tornado", "thunderstorm", "severe storm", "hail", "lightning", "storms", "flash flood", "wind advisory"), "storm"),
    (("ice storm", "sleet", "freezing rain", "winter storm", "snow", "hard freeze", "freeze warning", "wind chill"), "ice"),
    (("heat advisory", "excessive heat", "triple digit", "heat wave", "100 degrees"), "heat"),
    (("barbecue", "bbq", "brisket"), "bbq"),
    (("taco", "tacos", "taqueria"), "tacos"),
    # "development" alone is any development (Nov 25: a novel "in development as new stage musical" drew the apartments topic)
    (("apartments", "apartment complex", "mixed-use", "housing development", "residential development", "apartment development",
      "real estate development", "construction", "developer", "rezoning", "multifamily", "multi-family"), "apartments"),
    (("home prices", "housing", "homebuyers", "mortgage", "homeowners", "neighborhood"), "housing"),
    # a person named in the headline is searched for, never stood in for by the Capitol: Nov 24, "Paxton drops series of
    # high-profile Texas lawsuits after election loss" drew the Capitol building
    (("legislature", "lawmakers", "texas house", "texas senate", "state rep", "state sen", "bill filed", "signed into law", "capitol"), "capitol"),
    # the national beat
    (("anthropic", "claude ai", "dario amodei"), "anthropic"),
    (("ipo", "initial public offering", "nasdaq", "nyse", "wall street", "stock market", "dow jones", "s&p 500", "shares soar", "shares fall", "market cap"), "stock-market"),
    (("gta vi", "gta 6", "grand theft auto", "playstation", "xbox", "nintendo", "switch 2", "video game", "rockstar games", "steam"), "gaming"),
    # Nov 23: "$850,000 Texas Two Step jackpot set to expire" searched the game's name and found a firefly (the Texas Two-step Flasher)
    (("powerball", "mega millions", "jackpot", "lottery", "texas two step", "lotto texas", "cash five", "pick 3", "daily 4",
      "all or nothing", "scratch-off", "scratch ticket", "texas lottery", "unclaimed prize"), "lottery"),
    (("thanksgiving day parade", "macy's parade"), "parade"),
    (("black friday", "cyber monday", "holiday shopping"), "shopping"),
    (("thanksgiving",), "thanksgiving"),
    (("christmas", "holiday lights"), "christmas"),
    (("new year's eve", "fireworks", "fourth of july", "july 4"), "fireworks"),
    (("iphone", "apple ", "samsung galaxy", "android"), "smartphone"),
    (("super bowl", "nfl ", "halftime show"), "nfl"),
    (("spacex", "starship", "nasa", "rocket launch", "astronaut"), "space"),
    (("eclipse",), "eclipse"),
    (("tour dates", "announces tour", "stadium tour", "eras tour", "concert", "grammys", "grammy", "halftime"), "concert"),
    (("album", "single", "billboard", "spotify", "vinyl"), "music"),
    (("box office", "trailer", "movie", "film ", "theaters", "in theaters", "oscars", "oscar"), "movies"),
    (("netflix", "disney+", "hbo", "hulu", "paramount+", "prime video", "finale", "season premiere", "streaming", "series"), "streaming"),
    (("arlington",), "arlington"),
    (("san antonio",), "san-antonio-skyline"),
    (("houston",), "houston-skyline"),
    (("austin",), "austin-skyline"),
    (("dallas",), "dallas-skyline"),
]
OTHER_CITY_SKYLINES = {"dallas-skyline", "houston-skyline", "austin-skyline", "san-antonio-skyline"}
# Nov 29, render 381: KHOU's "Another Republican leader has a message for Texans following Democrats' election victories" (an
# incoming governor of another state courting Texans, "days after Louisiana launched billboards targeting Houston residents")
# drew the Houston skyline: a city outside the metroplex is never the picture of a story on this page, in any category
NON_DFW_SKYLINES = {"houston-skyline", "austin-skyline", "san-antonio-skyline"}
GENERIC_CITY_TOPICS = {"skyline", "skyline-night", "downtown", "sundance-square"}
# when nothing above matches: by category, then by scope
CATEGORY_DEFAULTS = {"traffic": ["highway"], "crime": ["police"], "politics": ["city-hall"], "weather": ["storm", "skyline"],
                     "business": ["downtown", "skyline"], "community": ["downtown", "sundance-square", "skyline"],
                     "breaking": ["skyline-night", "skyline"], "sports": ["skyline"], "other": ["skyline", "downtown"]}
SCOPE_DEFAULTS = {"local": ["skyline", "downtown", "sundance-square", "skyline-night"], "dfw": ["dallas-skyline", "skyline"],
                  "texas": ["capitol", "skyline"], "national": ["skyline-night", "skyline"]}
PROVIDER_FIRST = {"food", "events", "culture"}     # subjects the library cannot carry well; search engines go first
# a sports story about a school wants its stadium or team, never a lecture hall: the sports variant of a campus topic goes first
SPORTS_VARIANTS = {"tcu": "tcu-football", "uta": "uta-sports", "unt": "unt-football", "ut-austin": "ut-football", "smu": "smu-football"}

_cache: dict[str, list[dict]] = {}


@dataclass
class LibraryPhoto:
    id: str
    path: Path
    topic: str
    credit: str
    license: str
    source_url: str | None


def load_library(root: Path) -> list[dict]:
    key = str(root)
    if key not in _cache:
        p = root / "assets" / "photos" / "library.json"
        try:
            _cache[key] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        except Exception as exc:
            log.warning("photo library unreadable: %s", exc)
            _cache[key] = []
    return _cache[key]


FORT_WORTH_ONLY = {"skyline", "skyline-night", "downtown", "sundance-square", "courthouse", "city-hall", "transit", "stockyards", "police", "fire",
                   "trinity-river", "highway", "police", "fire", "hospital", "water-gardens", "convention-center", "kimbell", "modern",
                   "bass-hall", "zoo", "botanic-garden", "will-rogers", "dickies-arena"}
# Dec 19, render 1034: the Fort Worth Report's Board of Adjustment story (a backyard greenhouse in Arlington Heights) asked the
# library for Arlington's picture and the writer searched "Arlington Texas downtown": Arlington Heights is a Fort Worth
# neighborhood (and its high school), and Arlington National Cemetery or Arlington, Virginia is no part of the city of Arlington
# either. Read on lowercased text, before any place name is looked for
# Dec 28, render 1401: CultureMap's "DFW boasts one of the 10 best job markets in Texas right now" ("A new SmartAsset study has
# declared Dallas-Fort Worth-Arlington the No. 7 best job market in Texas") searched "Arlington Texas downtown" and was placed in
# Arlington: the census name of the metro ("Dallas-Fort Worth-Arlington", the "Fort Worth-Arlington-Grapevine" division) names
# the whole Metroplex, not the city of Arlington
NOT_ARLINGTON_TX_RE = re.compile(r"\barlington,? (?:heights|national cemetery|county|va|virginia|mass(?:achusetts)?)\b|"
                                 r"(?<=worth[-\u2013/])arlington\b", re.I)
OTHER_CITIES = ("dallas", "houston", "austin", "san antonio", "arlington", "denton", "plano", "frisco", "carrollton", "irving",
                "garland", "mckinney", "el paso", "lubbock", "waco", "galveston", "corpus christi", "college station", "amarillo",
                # Nov 26, render 283: "Rabid dog found in San Marcos ..." searched "San Marcos" as its subject and found the
                # Plaza San Marcos shopping centre's signs: a city is where a story happens, never the photo's subject
                "san marcos", "new braunfels", "round rock", "the woodlands", "killeen", "laredo", "midland", "odessa", "abilene",
                "beaumont", "kerrville", "georgetown", "pflugerville", "cedar park", "san angelo", "wichita falls", "brownsville",
                "mcallen", "harlingen", "nacogdoches", "lufkin", "texarkana", "longview", "conroe", "sugar land", "pearland",
                "league city", "baytown", "seguin", "boerne", "san marcos, texas",
                # Dec 8, render 652: the Fort Worth Business Press's "Vision Commercial Completes Significant Office Sale in
                # Flower Mound" searched "Flower Mound" as its subject and found "Nicole's Fairy Tree Chalkbox in Flower Mound
                # TX": a Denton County town is where a story happens, like the cities above, never what its photo shows
                "flower mound", "lewisville", "highland village", "little elm", "coppell",
                # Dec 14, render 849: the Business Press's "LanCarte Commercial Completes 105-Acre Land Sale in Cleburne ..."
                # searched "Cleburne" as its subject and found a felt banner of Cleburne's Business and Professional Women's
                # Club: the towns of the counties around Tarrant (Johnson, Hood, Parker, Wise, Ellis, Palo Pinto, Erath,
                # Somervell) are where a story happens, like Flower Mound, never what its photo shows; and Fort Worth's police
                # cars, fire trucks and city hall never stand in for theirs
                "cleburne", "granbury", "mineral wells", "decatur", "waxahachie", "midlothian", "stephenville", "glen rose",
                "springtown", "willow park")
# Dec 17, render 952: WFAA's "Grapevine education program sues city over zoning restrictions, citing Texas learning pod law" (a
# program for 13 children forced out of its downtown Grapevine location) was drafted with the library's "Downtown Fort Worth in
# 2015", the skyline over a parking lot: Tarrant County's other cities are where their own stories happen, as Arlington is, and
# a headline that names one of them and neither Fort Worth nor Tarrant County is set there, so Fort Worth's skyline, downtown,
# police cars, fire trucks and city hall never stand in for theirs. Only the headline counts (a body naming Keller or Hurst in
# passing moves no story out of Fort Worth); Lake Worth stays out, the lake being Fort Worth's own
TARRANT_TOWNS = ("grapevine", "keller", "southlake", "colleyville", "mansfield", "euless", "bedford", "hurst",
                 "north richland hills", "richland hills", "haltom city", "watauga", "saginaw", "haslet", "azle", "benbrook",
                 "white settlement", "crowley", "burleson", "kennedale", "everman", "forest hill", "grand prairie", "roanoke",
                 "trophy club", "westlake", "pantego", "dalworthington gardens", "blue mound", "sansom park", "westworth village",
                 "edgecliff village", "river oaks")


VENUE_NAMES = {"att-stadium": ("at&t stadium",), "globe-life-field": ("globe life",), "aac": ("american airlines center",),
               "toyota-stadium": ("toyota stadium",), "dickies-arena": ("dickies arena",), "nrg-stadium": ("nrg stadium",),
               "texas-motor-speedway": ("texas motor speedway",), "tcu-football": ("amon g. carter", "amon carter stadium"),
               # the "texas-am" photos are all Kyle Field: Nov 24, an A&M season analysis went out with the stadium at dusk
               "texas-am": ("kyle field",),
               # Nov 27, render 299: the "texas-tech" photos are all Jones AT&T Stadium in Lubbock, and CBS's Big 12 title game
               # preview (at AT&T Stadium in Arlington) drew its north end zone; Baylor's are McLane Stadium, SMU's Ford Stadium
               "texas-tech": ("jones at&t stadium", "jones stadium"), "baylor": ("mclane stadium",),
               "smu": ("gerald j. ford stadium", "ford stadium")}
_VENUE_RE = re.compile(r"\b((?:[A-Z][\w&.'’-]*\s+){1,3}(?:Stadium|Arena|Field|Ballpark|Coliseum|Speedway))\b")
_AWAY_RE = re.compile(r"\b(?:visit|visits|visiting|travel to|travels to|traveling to|head to|heads to|road game|road trip|on the road|away game)\b", re.I)
# what says a game is at the team's own venue: a story that only names the opponent says nothing about where it is played (Nov 24,
# NBC 5's "Mavs enter NBA Cup matchup on NBC ..." went out with the American Airlines Center; the game was in Denver)
_HOME_RE = re.compile(r"\b(?:host|hosts|hosted|hosting|home game|home games|home opener|home finale|at home|return home|returns home|"
                      r"back home|home crowd|home fans|home stand|homestand|senior night|senior day)\b", re.I)
# a wire recap's dateline is where the game was: "DENVER (AP) — ..."
_DATELINE_CITY_RE = re.compile(r"\b([A-Z][A-Z .'’-]{2,30}?)\s*\((?:AP|AFP|Reuters)\)\s*[—–-]")
HOME_CITIES = {"att-stadium": ("arlington",), "globe-life-field": ("arlington",), "aac": ("dallas",), "tcu-football": ("fort worth",),
               "texas-am": ("college station",), "toyota-stadium": ("frisco",), "nrg-stadium": ("houston",),
               "dickies-arena": ("fort worth",), "texas-motor-speedway": ("fort worth",), "texas-tech": ("lubbock",),
               "baylor": ("waco",), "smu": ("dallas", "university park")}


def clean_credit(credit: str) -> str:
    """A stored credit line with Commons boilerplate ("Billy Hathorn assumed (based on copyright c via Wikimedia Commons") loses it.
    Dec 29, render 1425: "Photo: Texas A&amp;M University-Commerce Marketing Communications Photography": Commons' Artist field
    is HTML, and its entities are read as the characters they stand for (Texas A&M), never printed under a picture."""
    c = html.unescape(credit or "")
    c = re.sub(r"\s*assumed\s*\(based on copyright(?: claims\)\.?| ?\w*)", "", c, flags=re.I)   # whole, or cut short
    c = re.sub(r"\s*No machine-readable author provided\.?", "", c, flags=re.I)
    return re.sub(r"\s{2,}", " ", c).strip()


_GAME_RE = re.compile(r"\b(?:vs\.?|versus|beat|beats|defeat|defeats|win|wins|won|loss|lose|loses|lost|host|hosts|game|kickoff|opener|playoff|playoffs|"
                      r"final|finals|matchup|rematch|tip-?off|first pitch|series|bowl|championship|overtime|shutout|comeback|rally|rallies|score|scores|"
                      r"scored|lead|leads|upset|sweep|swept|clinch|clinches|preview|face|faces|home)\b", re.I)


_HEAD_HOST_RE = re.compile(r"^(.{3,60}?)\s+(?:host|hosts|hosted|hosting|welcome|welcomes)\s+(.{3,80})", re.I)


def _other_team_hosts(head: str, teams) -> bool:
    """Nov 27, render 307: NBC 5's "Portland Timbers host FC Dallas in Western Conference semifinals" drew Toyota Stadium in
    Frisco: "host" read as a home game, but the team before the verb is the host, and it was Portland."""
    m = _HEAD_HOST_RE.search(head or "")
    if not m or not teams:
        return False
    before, after = m.group(1).lower(), m.group(2).lower()
    return not any(re.search(r"\b" + re.escape(w) + r"\b", before) for w in teams) and \
        any(re.search(r"\b" + re.escape(w) + r"\b", after) for w in teams)


def venue_fits(topic: str, text: str, title: str | None = None) -> bool:
    """A team name brings its home venue only for a game there: never for a coaching, roster or contract story ("Parker
    disappointed Cowboys pulled play-calling duties"), never when the text names another stadium or says the team is on
    the road, and only when the text says the game is at home (it names the venue, the team hosts, "X visits/at <team>",
    or a wire dateline from the home city). The venue named in the headline is always its own picture."""
    names = VENUE_NAMES.get(topic)
    if not names:
        return True
    low = (text or "").lower()
    head = (title if title is not None else text or "")
    if any(n in head.lower() for n in names):
        return True                                              # the venue itself is in the headline: it is the picture
    if not _GAME_RE.search(head):
        return False                                             # a person or a decision is the subject, not the building
    if _other_team_hosts(head, HOME_TEAMS.get(topic, ())):
        return False                                             # "Portland Timbers host FC Dallas": the game is in Portland
    if any(n in low for n in names):
        return True
    others = [v for v in _VENUE_RE.findall(text or "") if not any(n in v.lower() for n in names)]
    away = bool(_AWAY_RE.search(text or ""))
    home = bool(_HOME_RE.search(text or ""))
    teams = HOME_TEAMS.get(topic, ())
    for m in _AWAY_RE.finditer(text or ""):
        if any(w in low[m.end():m.end() + 40] for w in teams):
            away, home = False, True                             # "Utah visits TCU": the visitor is the other team
    if any(re.search(r"\bat (?:the )?" + re.escape(w) + r"\b", low) for w in teams):
        home = True                                              # "Nuggets at Mavericks"
    dateline = _DATELINE_CITY_RE.search(text or "")
    if dateline:
        if dateline.group(1).strip().lower() in HOME_CITIES.get(topic, ()):
            home = True
        else:
            away = True                                          # "DENVER (AP) —": the game was there
    if any(re.search(r"\bin " + re.escape(c) + r"\b", low) for c in HOME_CITIES.get(topic, ())):
        home = True                                              # "Baylor beat TCU 31-24 in Waco"
    return not others and not away and home


# the team that plays at each venue topic, so "Utah visits TCU" reads as a home game
HOME_TEAMS = {"tcu-football": ("tcu", "horned frogs"), "texas-am": ("texas a&m", "aggies"), "att-stadium": ("cowboys",),
              "texas-tech": ("texas tech", "red raiders"), "baylor": ("baylor", "bears"), "smu": ("smu", "mustangs"),
              "globe-life-field": ("rangers",), "aac": ("mavericks", "mavs", "stars"), "toyota-stadium": ("fc dallas",),
              "nrg-stadium": ("texans",)}


TITLE_ONLY = {"heb", "stock-market", "gaming", "lottery", "parade", "shopping", "thanksgiving", "christmas", "fireworks", "smartphone", "nfl", "space", "eclipse",
              "concert", "music", "movies", "streaming", "att-stadium", "globe-life", "aac", "dickies-arena", "texas-motor-speedway", "amon-carter", "tcu-football", "dallas-skyline"}   # a venue mentioned in passing in the body is never the picture   # a passing mention in the body must not turn a local story into a turkey photo
# a road is the subject of a crash, a crime, breaking news or the weather from the body too; any other story's from its headline
ROAD_BODY_CATEGORIES = ("traffic", "breaking", "crime", "weather")


# a phrase that names something else carrying the same word: Baylor University Medical Center and Baylor Scott & White are
# Dallas hospitals, not the Waco campus (Nov 22: a transplant lawsuit against the hospital drew McLane Stadium)
CAMPUS_SPEECH = ("campus speech", "campus free speech", "free speech on campus", "speech on campus", "campus protest",
                 "protests on campus", "campus expression", "expressive activit", "traditional public forum")
TOPIC_EXCLUDE = {"baylor": ("medical center", "scott & white", "scott and white", "baylor health", "baylor hospital", "baylor all saints",
                            "baylor medical", "baylor college of medicine", "baylor scott"),
                 "texas-am": ("texas a&m-commerce", "texas a&m university-commerce", "a&m-commerce", "a&m commerce"),
                 "ut-austin": ("ut southwestern", "ut health", "ut arlington", "ut dallas", "ut tyler", "ut permian"),
                 # Nov 30, render 417: the Fort Worth Report's "UNT Health Fort Worth food pantry helps future caregivers" drew
                 # the UNT campus in Denton (Avenue C dorms): the health science campus in Fort Worth is another place
                 "unt": ("unt health", "health science center", "unthsc", "hsc fort worth", "texas college of osteopathic medicine",
                         "unt system college of law", "unt dallas"),
                 # and a K-12 school bus is no picture of a university, college or medical school; nor of a fight over speech on
                 # campus (Dec 22, render 1141: KXAN's "Texas bill could rollback campus speech rules challenged by students",
                 # about the public universities' outdoor areas, drew Dell City ISD's bus)
                 "school-bus": ("university", "college", "health science", "medical school", "graduate students", "unt health")
                 + CAMPUS_SPEECH,
                 "schools": ("university", "college", "health science", "medical school", "graduate students", "unt health")
                 + CAMPUS_SPEECH}


_HOLIDAY_AS_TIME_RE = re.compile(r"\b(?:ahead of|before|after|over|during|for) (?:the )?(?:thanksgiving|christmas)\b|"
                                 r"\b(?:thanksgiving|christmas) (?:week|weekend|travel|holiday travel|rush|break)\b")
_HOLIDAY_SUBJECT_RE = re.compile(r"\b(?:turkey|turkeys|dinner|feast|meal|meals|pie|pies|tree|trees|lights|parade|gifts?|santa|food drive|giveaway)\b")
# topics that are the subject itself: no skyline or Capitol stands in when the library has no photo of the subject
SUBJECT_ONLY = {"gas", "lottery", "stock-market", "power", "smartphone", "streaming", "gaming", "space", "eclipse"}


# Nov 25: KENS 5's "Proposed federal fee could drive up registration costs for Texas electric vehicle owners" (a fee Congress
# is considering) was drafted with the Texas Capitol's rotunda
_FEDERAL_RE = re.compile(r"\b(?:congress|congressional|federal|u\.s\. house|u\.s\. senate|white house|washington)\b")
# ... and another state's governor courting Texans is not the Texas Capitol either (Nov 29, render 381)
# Nov 30, render 398: "Florida Gov. Ron DeSantis is urging them to stay" drew the Capitol: no word boundary follows "Gov."
_OTHER_STATE_GOV_RE = re.compile(r"\b(?:another|other) states?(?:'s|’s)?\b|\b(?:louisiana|oklahoma|alabama|arkansas|new mexico|florida|"
                                 r"tennessee|mississippi|georgia|california|colorado|arizona|kansas|missouri)(?:'s|’s)?\s+"
                                 r"(?:incoming\s+|new\s+)?(?:republican\s+|democratic\s+)?(?:(?:governor|legislature|lawmakers|senators?)\b|gov\.)")
_TEXAS_GOV_RE = re.compile(r"\b(?:texas (?:legislature|house|senate|governor|lawmakers)|state rep|state sen|abbott|paxton|comptroller|"
                           r"hinojosa|special session|state lawmakers)\b")
_STATE_GOV_RE = re.compile(r"\b(?:legislature|texas house|texas senate|state rep|state sen|governor|abbott|state lawmakers|"
                           r"special session|comptroller|attorney general|paxton)\b")


_PHRASE_CACHE: dict[str, "re.Pattern[str]"] = {}


def phrase_in(phrase: str, hay: str) -> bool:
    """A topic phrase as words, not letters inside other words: Nov 25, "snow" matched inside "Amanda Yesnowitz" and a musical
    adaptation of a novel was drafted with a 2021 snowstorm map. A plural or -ed/-ing ending still counts."""
    pat = _PHRASE_CACHE.get(phrase)
    if pat is None:
        core = phrase.strip()
        if not core or not core[0].isalnum() or not core[-1].isalnum():
            pat = re.compile(re.escape(phrase))                    # a phrase with its own punctuation or spaces matches as given
        elif phrase != phrase.rstrip():
            # Dec 11, render 759: Deadline's "'From' Wraps Filming For Fifth & Final Season" (a TV series) drew the movie beat's
            # 4DX theater seats for "film ", written with its space to mean the noun: a phrase that ends in a space is the word
            # or its plural ("film", "films"), never the word with -ed or -ing ("filmed", "filming")
            pat = re.compile(r"(?<![a-z0-9])" + re.escape(core) + r"s?(?![a-z0-9])")
        else:
            pat = re.compile(r"(?<![a-z0-9])" + re.escape(core) + r"(?:s|es|ed|ing)?(?![a-z0-9])")
        _PHRASE_CACHE[phrase] = pat
    return bool(pat.search(hay))


# Nov 26, render 267: NBC 5's "North Texas volunteers prepare 7,000 Thanksgiving meals for neighbors in need" drew a family
# carving a turkey at home: the holiday table is the greeting's picture, never a stand-in for people doing something that day
# Dec 21, render 1098: CBS News Texas's "Fort Worth nonprofit fills 1,000 Christmas stockings in honor of founder's late
# brother" (the Thomas Effect's stockings for people experiencing homelessness) drew the library's lit gift-box decoration on
# a square in Warsaw: a nonprofit or a charity at work, people in need or without a home, and stockings, gift bags or care
# packages being filled are a deed too, and a holiday decoration is no picture of it
_HOLIDAY_DEED_RE = re.compile(r"\b(?:volunteers?|meals?|dinners?|serve[sd]?|serving|deliver\w*|donat\w*|giveaways?|food drives?|"
                              r"food banks?|food pantr(?:y|ies)|hands? out|handed out|handing out|feed(?:s|ing)?|turkey trot|race|runners|"
                              r"parade|shelters?|toy drive|coat drive|"
                              r"nonprofits?|non-profits?|charit(?:y|ies|able)|homeless\w*|in need|less fortunate|care packages?|"
                              r"gift bags?|blessing bags?|angel trees?|adopt-a-family|toys for tots|"
                              r"(?:gift|sock|blanket|stocking|clothing|book) drives?|"
                              r"(?:fill|fills|filled|filling|stuff|stuffs|stuffed|stuffing|pack|packs|packed|packing) "
                              r"(?:[\w,]+ ){0,3}stockings?)\b", re.I)


# Nov 26, render 277: "Goo Goo Dolls' Halftime Show at the Chiefs vs. Bills Thanksgiving Game" drew a plate of turkey and
# stuffing: a game, a halftime show or a concert on the holiday is a happening with its own picture, never the holiday table
_HOLIDAY_SHOW_RE = re.compile(r"\b(?:halftime|kickoff|game|games|matchup|showdown|concerts?|perform(?:s|ed|ing|ance|ances)?|vs|v)\b", re.I)


# Nov 28, render 348: the Fort Worth Report's "This Southwest Christian School senior explores Fort Worth through community
# service" (a 52 Faces of Community profile) drew a Dell City ISD school bus for "high school": a profile of a student or a
# teacher is about the person, and a private school has no district bus
_PERSON_PROFILE_RE = re.compile(r"\b(?:this|a|an|meet)\s+(?:[\w&'’.-]+\s+){0,4}(?:senior|junior|sophomore|freshman|student|"
                                r"teacher|coach|principal|graduate|alumn[ai]|alum|valedictorian|volunteer|nurse|teen)\b|"
                                r"\b52 faces\b|\bfaces of community\b|\bunsung heroe?s?\b|"
                                # Dec 1, render 431: "Fort Worth ISD teen starts nonprofit collecting used shoes ..."
                                r"\b(?:teens?|teenagers?|students?|girl|boy|kids?|grads?|graduates?|scouts?|residents?|veterans?|"
                                r"moms?|dads?|mothers?|fathers?|parents?|grandm\w+|grandf\w+|woman|man)\s+(?:starts?|started|founds?|"
                                r"founded|creates?|created|launch(?:es|ed)?|builds?|built|organiz(?:es|ed)|raises?|raised|collects?|"
                                r"collected|donates?|donated|"
                                # Dec 27, render 1347: "Fort Worth ISD mom advocates for students, public education amid state
                                # takeover" (a parent's profile) drew a West Texas district's school bus
                                r"advocat(?:es|ed|ing)|champions?|championed)\b",
                                re.I)
# Dec 17, render 975: the Business Press's "The Discipline Nobody Built: Keller Founder Assembles Business Development Whole" (a
# Keller founder's pitch for his own business-development platform) searched "Keller Texas" for the town's name and drew the
# Keller Recreation Center: a founder, an entrepreneur, a business owner or an inventor named in a headline is a person, and a
# view of the town stands in for them no more than for a student. Founders Day and a founders' plaza, park or award are no people
_PERSON_ROLE_RE = re.compile(r"\b(?:co-?)?founders?\b(?!['’]?s?\s+(?:day|days|plaza|park|square|hall|cup|club|field|trail|week|"
                             r"festival|circle|street|tower|bank|room|awards?|gala|dinner|lunch|luncheon)\b)|\bentrepreneurs?\b|"
                             r"\b(?:small[- ])?business ?owners?\b|\bbusiness(?:m[ae]n|wom[ae]n|people|person)\b|\binventors?\b", re.I)
# Dec 6, render 601: NBC 5's "Arlington nursing graduate enters high-demand field as Texas faces shortage" searched "Arlington
# Texas downtown": a graduate, a nurse or a teacher is a person, and a city view stands in for them as it does for students
# Dec 15, render 904: the Fort Worth Report's "Tarrant-area charitable food system feels the pressure of increased need" (food
# pantries and nonprofits paying more as need rises) drew the downtown skyline over the Trinity: "charitable", and the food
# banks, pantries, drives and soup kitchens it means, are the nonprofits of render 450 under other words
_PEOPLE_SUBJECT_RE = re.compile(r"\b(?:nonprofits?|non-profits?|charit(?:y|ies|able)|foundations?|scholarships?|students?|volunteers?|"
                                r"families|teens?|kids|children|veterans?|graduates?|grads?|nurses?|nursing|teachers?|doctors?|"
                                r"physicians?|caregivers?|food banks?|food pantr(?:y|ies)|pantr(?:y|ies)|food drives?|"
                                r"food insecur\w*|soup kitchens?)\b", re.I)
# Dec 31, render 1479: CBS News Texas's "Toddler who couldn't swallow water finds cure thanks to groundbreaking North Texas
# technology" (a Tarrant County toddler's treatment) was drafted with the library's "Downtown Fort Worth in 2015", the skyline
# over a parking lot: a child or a patient is a person, and a cure, a treatment or a surgery is the medicine and the people it
# helps. Their own picture or none, never a city view
_PATIENT_SUBJECT_RE = re.compile(r"\b(?:toddlers?|bab(?:y|ies)|infants?|newborns?|preemies?|child|boy|girl|patients?|cures?|cured|"
                                 r"treatments?|therap(?:y|ies)|surger(?:y|ies)|transplants?|diagnos[ei]s|diagnosed|disorders?|"
                                 r"diseases?|clinical trials?|medical (?:breakthroughs?|devices?|technology|conditions?))\b", re.I)
_HARM_RE = re.compile(r"\b(?:domestic violence|family violence|dating violence|intimate partner|child abuse|elder abuse|abuse[ds]?|"
                      r"abusive|human trafficking|sex trafficking|trafficking|suicides?|overdoses?|self-harm|sexual assault)\b", re.I)
_FACILITY_SUBJECT_RE = re.compile(r"\b(?:librar(?:y|ies)|museums?|hospitals?|(?:animal )?shelters?|rec(?:reation)? centers?|"
                                  r"community centers?|senior centers?|fire stations?|aquatic centers?|(?:swimming )?pools?|"
                                  r"clinics?|nature center|botanic(?:al)? garden|"
                                  # Dec 7, render 621: WFAA's "First-ever burn unit to open in Fort Worth this month, officials
                                  # say" (a new unit at Texas Health Harris Methodist Hospital Fort Worth) drew the downtown
                                  # skyline: a hospital's unit, ward or center is a building and the people in it, as the
                                  # hospital is
                                  r"burn (?:units?|centers?|wards?)|trauma (?:centers?|units?)|emergency (?:rooms?|departments?)|"
                                  r"intensive care(?: units?)?|icus?|nicus?|picus?|maternity (?:wards?|units?)|labor and delivery|"
                                  r"cancer (?:centers?|institutes?)|medical (?:centers?|campus(?:es)?)|urgent care|"
                                  r"surgical (?:centers?|units?)|psychiatric (?:hospitals?|units?)|"
                                  r"behavioral health (?:centers?|hospitals?|units?)|hospices?|nursing homes?|"
                                  r"dialysis (?:centers?|clinics?)|"
                                  # Nov 30, render 413: the Fort Worth Report's "Where to help Tarrant area pets this holiday
                                  # season" (shelter donation drives) drew the downtown skyline: animals take animals or nothing
                                  r"pets?|dogs?|cats?|pupp(?:y|ies)|kittens?|animals?|adopt(?:ion|ions|able)?|rescues?|"
                                  r"(?:food )?pantr(?:y|ies)|food banks?|"
                                  # Dec 14, render 873: the Fort Worth Report's "Fort Worth's new customer service store expected
                                  # to draw 63K toll customers annually" (the North Texas Tollway Authority's new TollTag store on
                                  # South Hulen Street; the page's pictures were a screenshot and an NTTA courtesy photo) was
                                  # drafted with the library's "Downtown Fort Worth": a store, a shop, a mall or a customer service
                                  # center is a building and the people in it, as a library is, and takes its own picture or none.
                                  # "In store for" is a forecast's idiom, not a shop
                                  r"(?<!\bin )stores?|(?:book|drug|super)stores?|storefronts?|shops?|malls?|"
                                  r"customer service (?:centers?|locations?|offices?)|"
                                  # Dec 22, render 1151: CultureMap's "Fort Worth Stockyards hotel adds new bar and patios in
                                  # $10M renovation" (the Hyatt Place on East Exchange Avenue) drew the library's Stockyards
                                  # rider: a hotel or a motel is a building and its guests, as a store is, and takes its own
                                  # picture or none. A hotel named for what happened there ("3 years after hotel blast", "hotel
                                  # fire", "hotel bust") is the happening's, not the building's (render 999's Musume reopening)
                                  r"hotels?(?!\s+(?:blasts?|explosions?|fires?|shootings?|stabbings?|busts?|raids?|standoffs?|"
                                  r"attacks?|collapses?|robber(?:y|ies)))|motels?)\b", re.I)
# Dec 18, render 993: the City of Fort Worth's "Fort Worth 311 now offers customer service in Spanish via text" (residents
# texting 817311 in Spanish to reach the 311 contact center's Customer Care team) was drafted with the library's "Downtown Fort
# Worth in 2015", the skyline over a parking lot: a city service (311, a hotline, a contact or call center, a text line, a city
# app) is the people who answer it and the thing residents reach it with, and a city view stands in for it as it does for a
# customer service store (render 873). Its own picture or none. A count ("311 people", "311 homes") is no service
_SERVICE_SUBJECT_RE = re.compile(r"(?<![\d$.,-])\b311\b(?![\d.,%-]|\s+(?:people|persons|residents|homes|houses|cases|deaths|"
                                 r"students|votes|acres|miles|units|jobs|percent|million|billion|days|years)\b)|"
                                 r"\b(?:customer (?:service|care)|contact cent(?:er|re)s?|call cent(?:er|re)s?|"
                                 r"(?:hot|help|tip|crisis) ?lines?|text(?:ing)? (?:lines?|services?)|(?:via|by) text(?: messages?)?|"
                                 r"service requests?|(?:mobile|smartphone|phone|city|county|311) apps?)\b", re.I)
# Dec 18, render 999: CultureMap's "Best Fort Worth restaurants to dine out on Christmas Day 2026" drew the library's only
# Christmas file, a giant lit gift box in a square in Warsaw, under beat:christmas: a restaurant, a bakery, a menu or a meal
# out is a place and its food, like a building and the people in it, and takes that place or its food or no picture; a
# holiday decoration or a city view only stands in for it. The Thanksgiving files are the holiday's own dinner and still fit
# a dining story ("Christmas dinner" and meals given away were kept off the Christmas file already). A bar is a bar for
# drinks only beside a word that says so: color bars, gold bars and "behind bars" are not
_DINING_SUBJECT_RE = re.compile(r"\b(?:restaurants?|eater(?:y|ies)|diners?|dine|dining|brunch(?:es)?|buffets?|menus?|caf(?:e|é)s?|"
                                r"bakery|bakeries|steakhouses?|bistros?|takeout|take-out|food trucks?|chefs?|"
                                r"(?:pop-up|cocktail|wine|sports|dive|rooftop|piano|tiki|holiday|christmas) bars?|bar crawls?|"
                                r"(?:eat|eats|eating) out|where to (?:eat|dine|drink))\b", re.I)
# Dec 22, render 1151: CultureMap's "Fort Worth Stockyards hotel adds new bar and patios in $10M renovation" (the Hyatt Place
# Fort Worth Historic Stockyards, 132 E. Exchange Ave.) was drafted with the library's "Cowboy - Fort Worth Stockyards", a rider
# crossing North Main Street at Exchange Avenue with another business's valet stand behind him: the planner took "Fort Worth
# Stockyards" for the headline's subject. A hotel, a store, a shop, a museum or a restaurant there is the story, and the
# district is where it stands. The library's Stockyards files are the district's street life and other businesses (the rider,
# the Stock Yards arch, River Ranch, Giddy Up Glamour's and Rios Interiors' storefronts), which stand in for it as a city view
# does: its own picture or none, whichever way the district was reached (a named subject or a word of the story)
DISTRICT_TOPICS = {"stockyards"}
_DISTRICT_NAME_RE = re.compile(r"\bstock ?yards\b", re.I)


def building_story(title: str | None) -> bool:
    """'Fort Worth Stockyards hotel adds new bar ...', '... bookstore opens in the Stockyards': a headline about a building or a
    business and the people in it (a hotel, a store, a museum, a restaurant)."""
    t = title or ""
    return bool(_FACILITY_SUBJECT_RE.search(t) or _DINING_SUBJECT_RE.search(t))


def district_name(name: str | None) -> bool:
    """'Fort Worth Stockyards', 'Stockyards Station', 'Stockyards Hotel': a name that places its building in the district."""
    return bool(_DISTRICT_NAME_RE.search(name or ""))


def district_stands_in(title: str | None) -> bool:
    """The district's pictures would stand in for the building or business the headline is about. A city board's case about
    a building there ("Landmark Commission approves 9 waivers for new Stockyards boutique hotel") is the district's own
    business: its design standards are what the board rules on, and the hotel does not stand yet (render 1034 keeps it)."""
    return building_story(title) and not _CITY_BOARD_RE.search(title or "")


# Dec 21, render 1128: WFAA's "Korean restaurant frequented by UNT students closes" (The Taste, in Denton) was drafted with UNT's
# Crumley Hall: a campus, a team or a town named only as who goes somewhere ("frequented by UNT students", "popular with TCU
# fans", "a favorite of Fort Worth families") is the place's customers, and its picture is not the place
_PATRONS_RE = re.compile(r"\b(?:frequented|visited|loved|beloved|adored|favou?red|patronized|popular|(?:a )?(?:favou?rite|hit|staple|"
                         r"hangout|go-to))\s+(?:by|with|among|of)\s+(?:(?:many|local|hungry|loyal|generations of|thousands of|the)\s+)*"
                         r"(?:[\w.&'’-]+\s+){0,3}?(?:students|fans|families|locals|residents|alumni|alums|faculty|staff|workers|"
                         r"employees|patrons|customers|diners|regulars|crowds|kids|athletes|players|neighbors|commuters|visitors|"
                         r"tourists)\b", re.I)
# ... and a restaurant, a bar or a meal out takes a campus or a school only when its headline, past who eats there, names it
# ("UNT opens new dining hall"): the campus is where the customers study, not where the restaurant is
CUSTOMER_CAMPUS_TOPICS = {"tcu", "tcu-football", "uta", "uta-sports", "unt", "unt-football", "smu", "smu-football", "baylor", "texas-tech",
                          "ut-austin", "ut-football", "texas-am", "schools", "school-bus", "keller-isd", "northwest-isd"}
# a school, a college or a district by its name: "UT Arlington", "Fort Worth ISD", "South Hi Mount Elementary" (person_by_school)
_SCHOOL_NAME_RE = re.compile(r"\b(?:ISD|CISD|independent school district|school district|universit(?:y|ies)|college|academy|"
                             r"elementary|middle school|high school|seminary|institute)\b|"
                             r"\b(?:UTA|UT Arlington|UT Austin|UT Dallas|UT Southwestern|UNT|TCU|SMU|TCC|TWU|Texas Tech|"
                             r"Texas A&M|Texas Wesleyan|Tarleton)\b", re.I)


def person_by_school(title: str | None, category: str = "") -> list[str]:
    """Dec 28, render 1412: WFAA's "Historian from UT Arlington returned from Cuba days before strike" drew the library's
    Trimble Hall for "UT Arlington": a person the headline names by their school or district ("Historian from UT Arlington",
    "UTA professor", "Fort Worth ISD teen", "teen from Fort Worth ISD") takes their own picture or none, and the campus, like
    a city view, stands in for them (subject.describes_person; a scholar's grant or study there stays the school's news).
    The school names that say who the person is; [] when none. Sports aside: a team's player is the team's news."""
    if not title or category == "sports":
        return []
    from .subject import describes_person, entities
    head = " " + title.lower() + " "
    names = [p.strip() for ps, tp in TOPIC_RULES if tp in CUSTOMER_CAMPUS_TOPICS for p in ps if p.strip() and phrase_in(p, head)]
    names += [n for n in entities(title, "") if _SCHOOL_NAME_RE.search(n) and n not in names]
    return [n for n in dict.fromkeys(names) if describes_person(n, title)]


def names_school(name: str | None) -> bool:
    """'Timber Creek', 'Fort Worth ISD', 'UT Arlington', 'Texas A&M': a school, a college or a district, by a name one of the
    library's campus or district topics knows, or by its own words ("... High School", "... ISD")."""
    low = f" {(name or '').lower()} "
    return bool(_SCHOOL_NAME_RE.search(name or "")) or any(
        p.strip() and phrase_in(p, low) for ps, tp in TOPIC_RULES if tp in CUSTOMER_CAMPUS_TOPICS - {"schools", "school-bus"}
        for p in ps)
# Dec 5, render 545: a thing the headline is about (robots, drones, sidewalks, crosswalks, scooters, accessibility) takes a
# picture of that thing or none; a city view is a stand-in for it
# Dec 12, render 799: the Fort Worth Report's "North Texas leads state in awarded funds, sites for electric vehicle charging"
# (federal money for 97 fast-charging sites) was drafted with the library's "Downtown Fort Worth in 2015", a parking lot under
# the skyline: an electric vehicle, its chargers or a charging network is a thing like a robot or a scooter, and a city view
# stands in for it
# Dec 13, render 839: the Fort Worth Report's "Fort Worth defense contractor developing unmanned aircraft for military" (Otto
# Aerospace's Invictus prototype, built with the Air Force) was drafted with the library's "Downtown Fort Worth in 2015": an
# aircraft, a plane, a jet or a helicopter is a thing like a drone, and a city view stands in for it. The aircraft or none
_THING_SUBJECT_RE = re.compile(r"\b(?:robots?|robotic|drones?|driverless|self-driving|autonomous|scooters?|e-?bikes?|sensors?|"
                               r"sidewalks?|crosswalks?|curb ramps?|bike lanes?|accessib(?:le|ility)|"
                               r"electric (?:vehicles?|cars?|trucks?|buses|school buses)|evs?|ev chargers?|superchargers?|"
                               r"(?:fast[- ])?charging (?:stations?|sites?|ports?|network|infrastructure|hubs?|plazas?)|"
                               r"fast[- ]charg(?:ers?|ing)|"
                               r"unmanned (?:aircraft|aerial (?:vehicles?|systems?))|uavs?|(?-i:UAS)|aircraft|(?:air|war)?planes?|"
                               r"(?:fighter|business|private|passenger|cargo|military|stealth) jets?|jetliners?|helicopters?|"
                               r"air taxis?|evtols?|flying cars?|airships?)\b", re.I)
# Dec 19, render 1034: the Fort Worth Report's "Fort Worth adjustments board considers unique backyard greenhouse proposal" (the
# Board of Adjustment's docket: a backyard greenhouse in Arlington Heights, a tire shop near Haslet, a Chick-fil-A) was drafted
# with the library's "Downtown Fort Worth in 2015", the skyline over a parking lot, because the story was filed under "other":
# a city board or commission (adjustment, zoning, planning, landmarks, appeals) and its zoning cases are a city's government
# as the council is, whatever the category, and a city view stands in for them. City Hall, the site itself or none; a headline
# that names downtown, Sundance Square or the skyline keeps that view
_CITY_BOARD_RE = re.compile(r"\b(?:boards? of (?:zoning )?adjustments?|adjustments? boards?|"
                            r"(?:planning|zoning|plan|landmarks?|historic (?:preservation|district|(?:and|&) cultural landmarks)|"
                            r"building standards) (?:(?:and|&) (?:zoning|planning) )?(?:commissions?|boards?)|"
                            r"boards? of appeals?|appeals boards?|zoning|rezon(?:e|es|ed|ing)|variances?)\b", re.I)
# Dec 16, render 949: NBC 5's "Forget reindeer. Fort Worth has bison for the holidays" (the bison feeding hayrides at the Fort
# Worth Nature Center and Refuge) was drafted with the library's "Downtown Fort Worth in 2015", the skyline over a parking lot:
# an animal the headline names (bison, deer, owls, a herd of longhorns) is its subject as surely as "pets" or "animals" are
# (render 413), and takes a picture of that animal or none; a city view stands in for it. Words that name a team, a place, a
# thing or a figure of speech more often than an animal stay out ("Panther Island", "Eagle Mountain", the Horned Frogs, FOX 4,
# "lame duck", "dark horse", "bull market", "Falcon 9"), and the writer's shelter search stays with pets (_FACILITY_SUBJECT_RE)
_ANIMAL_SUBJECT_RE = re.compile(r"\b(?:bison|reindeer|deer(?! park| creek)|elk|moose|longhorns?|cattle|cows|calves|livestock|herds?|"
                                r"(?<!trojan )(?<!dark )horses?|ponies|donkeys?|goats?|sheep|lambs|pigs?|piglets?|"
                                r"(?:feral|wild) hogs?|chickens|hens|roosters?|birds|birding|birders?|"
                                r"bird (?:flu|migration|watching|watchers?|sanctuary)|(?<!night )owls?|hawks|red-tailed hawks?|"
                                r"(?:bald |golden )eagles?|eagles|eaglets?|falcons|peregrine falcons?|ducks|ducklings?|geese|"
                                r"swans|pelicans?|herons?|egrets?|hummingbirds?|(?<!spelling )bees|honey ?bees?|beehives?|"
                                r"butterflies|monarch butterfl(?:y|ies)|bats|mosquito(?:e?s)?|(?:rattle)?snakes?|copperheads?|"
                                r"alligators?|crocodiles?|turtles?|tortoises?|coyotes?|bobcats?|mountain lions?|black bears?|"
                                r"grizzl(?:y|ies)|polar bears?|bear cubs?|wolves|raccoons?|squirrels?|armadillos?|o?possums?|"
                                r"skunks?|rabbits?|(?<!bad )bunn(?:y|ies)|giraffes?|elephants?(?! in the room)|lions|tigers|"
                                r"gorillas?|chimpanzees?|chimps?|monkeys?|orangutans?|penguins?|flamingos?|rhinos?|"
                                r"rhinoceros(?:es)?|hippos?|zebras?|cheetahs?|leopards?|kangaroos?|koalas?|sloths?|otters?|"
                                r"meerkats?|lemurs?|camels?|alpacas?|llamas?|wildlife)\b", re.I)
# Dec 17, render 971: CultureMap's "Hottest design trends for Fort Worth homes hitting the market in 2027" (Zillow's design trends
# for homes put up for sale) was drafted with Nicolas Henderson's view of downtown over a parking lot: the library has no photo
# of homes, and the housing beat fell through to the skyline. Homes (their design, sale, prices, listings, buyers and sellers)
# are the subject as an animal or a thing is, and take a picture of homes or none; a city view stands in for them. "Home" alone
# stays out (a home game, Home Depot, home for the holidays)
_HOMES_SUBJECT_RE = re.compile(r"\b(?:homes|houses|housing market|home (?:prices?|values?|sales?|design|d[eé]cor|buyers?|sellers?|"
                               r"builders?|listings?|inventory|market|staging|trends?|renovations?|remodel\w*)|"
                               r"homebuy\w*|homeowners?|homebuilders?|home ?sellers?|real estate (?:market|listings?|agents?)|"
                               r"listings|mortgages?|mortgage rates?)\b", re.I)
# the words with which a headline names a city view itself ("Downtown Fort Worth plan", "Sundance Square")
_CITY_VIEW_WORDS = {"downtown": ("downtown",), "sundance-square": ("sundance square",), "skyline": ("skyline",),
                    "skyline-night": ("skyline",), "dallas-skyline": ("skyline",)}
# Dec 13, render 839: the Fort Worth Report's "9-acre far north Fort Worth site to be developed into multifamily housing" (302
# apartments near Bonds Ranch Road and U.S. Highway 281, in the Alliance area) was drafted with the library's downtown
# skyline: a headline that sets its story in a part of the city other than downtown (far north Fort Worth, east Fort Worth,
# the Near Southside, the Northside, Stop Six, Alliance) or on a piece of land (a 9-acre site) is about that place, and a view
# of downtown, miles away, stands in for it. That place or none; a headline that names downtown or the skyline keeps the view
_PART_OF_TOWN_RE = re.compile(r"\b(?:far |near |deep )?(?:north|south|east|west|northeast|northwest|southeast|southwest|"
                              r"north[- ]central|south[- ]central)(?:ern)? (?:fort worth|tarrant(?: county)?)\b|"
                              r"\b(?:fort worth|tarrant county)['’]s (?:far )?(?:north|south|east|west|northeast|northwest|"
                              r"southeast|southwest)(?:ern)? (?:side|edge|end|suburbs?|neighborhoods?)\b|"
                              r"\b(?:north|south|east|west) ?sid(?:e|ers?)\b|\bstop six\b|\bpolytechnic\b|"
                              r"\balliance(?:texas| airport| area| corridor| town center)\b|\b\d[\d,.]*[- ]acres?\b", re.I)


def part_of_town(title: str | None) -> bool:
    """'9-acre far north Fort Worth site ...', 'Mexican-Korean fusion bakery opens in Near Southside': the headline sets its
    story in a part of town (or on a piece of land) that a downtown view does not show."""
    return bool(_PART_OF_TOWN_RE.search(title or ""))


def city_view_misfit(title: str, category: str, view_words: tuple[str, ...] = ()) -> bool:
    """A city view (a skyline, a downtown street, a suburb's streets) stands in only for a story about the place: never for
    a person, the people a group serves, harm at home, a building and the people in it, a crime, a crash or breaking news;
    nor for a city's government or a thing unless the headline names the view (`view_words`: "Downtown Fort Worth plan").
    The reading topics_for gives the library's city views, for the writer's beat searches (Dec 6, render 601: an Arlington
    nursing graduate searched "Arlington Texas downtown")."""
    t = title or ""
    cat = category or "other"
    if _PERSON_PROFILE_RE.search(t) or _PERSON_ROLE_RE.search(t) or _PEOPLE_SUBJECT_RE.search(t) or _HARM_RE.search(t) or \
            _PATIENT_SUBJECT_RE.search(t) or _FACILITY_SUBJECT_RE.search(t) or _SERVICE_SUBJECT_RE.search(t) or \
            bool(person_by_school(t, cat)):   # renders 1412, 1479
        return True
    if cat in ("crime", "breaking", "traffic"):
        return True
    if cat == "politics" or _CITY_BOARD_RE.search(t) or _THING_SUBJECT_RE.search(t) or _ANIMAL_SUBJECT_RE.search(t) or \
            part_of_town(t) or _DINING_SUBJECT_RE.search(t):
        return not any(w in t.lower() for w in view_words)
    return False
_PRIVATE_SCHOOL_RE = re.compile(r"\b(?:christian|catholic|episcopal|lutheran|baptist|jewish|islamic|montessori|preparatory|prep|"
                                r"private)\s+(?:school|academy)\b|\bacademy\b", re.I)
_BUS_RE = re.compile(r"\b(?:bus|buses|busing|bussing|bus drivers?|school transportation)\b", re.I)
# a headline about a school, its people or its buses; "district" alone stays out ("district attorney", "district judge")
_SCHOOL_TITLE_RE = re.compile(r"\b(?:schools?|isds?|school districts?|students?|teachers?|educators?|principals?|superintendents?|"
                              r"campus(?:es)?|classrooms?|pupils?|kindergarten\w*|pre-?k|elementary|bus|buses|busing|bussing)\b", re.I)
# Dec 24, render 1230: a headline about education in words _SCHOOL_TITLE_RE leaves out: a district by its initials (FWISD,
# AISD), its trustees, enrollment, graduation, the state's tests and ratings, the education commissioner ("Largest enrollment
# drop in Texas history, Morath says"). "Graduated" stays out: it tells of a person, not of a school
_EDUCATION_TITLE_RE = re.compile(r"\b(?:[a-z]{1,5}isds?|trustees?|enrol(?:l)?(?:ment|ments|led|ling|s)?|graduation|diplomas?|staar|"
                                 r"a-f|(?-i:TEA)|texas education agency|morath|test scores?|"
                                 r"(?:\d+(?:st|nd|rd|th)|first|second|third|fourth|fifth|sixth|seventh|eighth)[- ]grad(?:e|ers?)s?)\b", re.I)
# Dec 8, render 652: WFAA's "Arlington ISD welcoming educational leaders from dozens of districts to educational leadership
# conference" (three days of sessions for educators) drew a Dell City ISD school bus: a conference, a summit or a convention
# is people gathered for it, and a district's bus or a school building is no picture of them. A headline about such a
# gathering takes a photo of it or none ("convention center" names a building; a news conference only carries the news)
_GATHERING_RE = re.compile(r"\b(?<!news )(?<!press )(?:conferences?|summits?|conventions?(?!\s+cent(?:er|re))|symposi(?:um|ums|a)|"
                           r"workshops?|expos?)\b", re.I)
SCHOOL_TOPICS = ("school-bus", "schools", "keller-isd", "northwest-isd")
# Dec 9, render 692: FOX 4's "More than 36,000 apply or renew for Texas school vouchers on first day of enrollment" (Texas
# Education Freedom Accounts) drew a U.S. Army photo of children boarding a school bus: a voucher pays for private school or
# homeschooling, and a district's bus or a public school building is no picture of it. A headline about a district (an ISD
# losing students to vouchers) or its buses keeps them
_VOUCHER_RE = re.compile(r"\b(?:(?:school )?vouchers?|education savings accounts?|education freedom accounts?|tefa|(?-i:ESAs?)|"
                         r"school choice|home-?school\w*|private schools?)\b", re.I)
_DISTRICT_TITLE_RE = re.compile(r"\b(?:isds?|school districts?|public schools?|bus|buses|busing|bussing)\b", re.I)


def voucher_story(title: str | None, lead: str = "") -> bool:
    """A headline (or the lead's first sentence) about vouchers or education accounts, not about a district or its buses."""
    first = re.split(r"(?<=[.!?])\s+", (lead or "").strip(), maxsplit=1)[0]
    return bool(_VOUCHER_RE.search(title or "") or _VOUCHER_RE.search(first)) and not _DISTRICT_TITLE_RE.search(title or "")


def gathering_title(title: str | None) -> bool:
    """'... to educational leadership conference': the headline is about people gathered somewhere, not about a school; a
    headline about buses keeps its bus."""
    return bool(_GATHERING_RE.search(title or "")) and not _BUS_RE.search(title or "")


# Dec 4, render 511: WFAA's "Texas environmental agency, employee retirement system confirm "cyber incidents" but few details"
# (IT outages at TCEQ and ERS) drew the Capitol rotunda as the Texas politics default: the Capitol is the picture of the
# Legislature and its lawmakers (Nov 24), never a stand-in for a state agency, an elected commission or "Texas" itself
_LEGISLATURE_RE = re.compile(r"\b(?:legislat\w*|lawmakers?|texas (?:house|senate)|state (?:house|senate|rep\w*|sen\w*)|"
                             r"bills?|(?:special |legislative )?session|capitol|vetoe?[sd]?|signed into law|redistrict\w*|"
                             r"constitutional amendments?)\b", re.I)


# something that happened to a person in custody or on the way there, as a headline tells it; and a person cleared of a crime
_CUSTODY_EVENT_RE = re.compile(r"\b(?:freed|frees|walks? free|released|exonerat\w*|acquitt\w*|cleared|wrongful(?:ly)?|"
                               r"overturn\w*|vacated|innocen\w*|escap(?:e|es|ed|ing|ee|ees)|booked|jailed|arrest(?:s|ed)?|dies|died|death|"
                               r"found dead|killed|sentenced|convicted|pleads?|pleaded|charged|indicted|accused|attacked|"
                               r"assaulted|stabbed|shot|shooting|transferred|extradited)\b", re.I)
_CLEARED_RE = re.compile(r"\b(?:freed|walks? free|exonerat\w*|acquitt\w*|cleared of|wrongful(?:ly)?|"
                         r"convictions? (?:overturned|tossed|vacated|reversed|thrown out)|did not commit|innocen\w*)\b", re.I)
# Dec 9, render 691: WFAA's "Texas lawmaker files bill to consider jail time and vasectomies for fathers who owe child support"
# drew "Jail cells at the former police headquarters in San Diego": a jail term is a penalty someone may face, as a bill, a plea
# deal or a verdict tells it, never a jail. The cells are the picture of a story about a jail or the people in it; a bill
# takes the Capitol
_JAIL_PENALTY_RE = re.compile(r"\bjail (?:time|terms?|sentences?|stints?)\b|"
                              r"\b(?:\d+|a|one|two|three|several|few) (?:days?|nights?|weeks?|months?|years?) (?:in|of) jail\b|"
                              r"\b(?:face|faces|facing|faced|risk|risks|risking|avoid|avoids|avoided|avoiding|spared|"
                              r"punishable by|up to) (?:possible |potential |a |more )?jail\b", re.I)
_JAIL_WORDS_RE = re.compile(r"\bjail|\binmates?\b|\bdetention center|\bbooked into\b", re.I)
# Dec 16, render 919: WFAA's "Formerly detained families sue over alleged bottled water markup at Texas detention center" ("the
# detention center for immigrant families in Texas") was drafted with "Jail cells at the former police headquarters in San
# Diego": an immigration detention center (ICE's, a family or asylum center, Dilley's, Prairieland's in Alvarado) is not a jail,
# and another city's empty cells stand in for a place the story names. It takes a picture of that center or none. A county
# jail that holds people for ICE is still the jail
_IMMIGRATION_DETENTION_RE = re.compile(r"\b(?:immigra\w*|migrants?|asylum|deport\w*|(?-i:ICE)|border patrol|dilley|karnes|"
                                       r"prairieland|hutto|bluebonnet detention|family residential center)\b", re.I)
_COUNTY_JAIL_RE = re.compile(r"\b(?:county|city|municipal) jails?\b|\bjail (?:inmates?|staff|deaths?|population)\b", re.I)
# the jail itself is the subject: "Texas agency recommends jail release for pregnant inmates charged with misdemeanors"
_JAIL_AS_SUBJECT_RE = re.compile(r"\b(?:recommend\w*|polic(?:y|ies)|proposals?|proposed|bills?|laws?|budgets?|contracts?|"
                                 r"staffing|population|overcrowd\w*|crowding|audits?|stud(?:y|ies)|plans?|votes?|approv\w*|"
                                 r"funding|expansion|conditions|standards|inspections?|reforms?)\b", re.I)


# Dec 16, render 925: Billboard's "Riley Green to Headline NHL Stadium Series Outdoor Game in Texas" (the Stars and the Golden
# Knights at AT&T Stadium on Feb. 20) drew the Stars' ice inside the American Airlines Center from "NHL": an outdoor game (the
# NHL's Stadium Series, the Winter Classic) is played in a football or baseball stadium, never in the team's arena
_OUTDOOR_GAME_RE = re.compile(r"\b(?:stadium series|winter classic|heritage classic|outdoor (?:hockey )?games?|"
                              r"outdoor (?:nhl|hockey) (?:game|matchup|showdown)s?)\b", re.I)


# Dec 21 (review): a Sundance probe found "Fort Worth film premieres at Sundance" planned as Sundance Square, with the downtown
# skyline and the night skyline after it: "Sundance" without "Square" or "Plaza", beside a film, a festival, a premiere or the
# Institute, is the film festival in Park City, Utah, not the plaza downtown (a story that names Sundance Square is downtown's)
_SUNDANCE_ALONE_RE = re.compile(r"\bsundance\b(?!\s+(?:square|plaza))")
_SUNDANCE_PLAZA_RE = re.compile(r"\bsundance (?:square|plaza)\b")
_FILM_CONTEXT_RE = re.compile(r"\b(?:films?|filmmakers?|filmmaking|festival|premieres?|premiered|premiering|documentar(?:y|ies)|"
                              r"directors?|directorial|institute|redford|park city|screenings?|screened|lineup|movies?)\b")


# Dec 21, render 1101: NBC 5's (the Dallas Morning News's) "Texans losing millions annually from prize & lottery scams, analysis
# shows" was drafted with the library's "Filling lottery ticket" (a hand marking a Finnish Lotto slip): a scam that promises a
# prize, a sweepstakes win or a jackpot is fraud, and a real ticket being played is no picture of it
_SCAM_RE = re.compile(r"\b(?:scams?|scammers?|scammed|fraud\w*|swindl\w*|con artists?|phishing|impostors?|imposters?)\b")
# Dec 23, render 1178: WFAA's "North Texas resident claims $2.5 million Texas Lottery scratch ticket prize" was drafted with the
# same picture, the library's only lottery one: a scratch-off is an instant ticket scratched at the counter, and a draw game's
# play slip being marked (another country's, its Finnish print readable on the card) is no picture of it
_SCRATCH_RE = re.compile(r"\bscratch(?:-?offs?|ers?|\s+(?:tickets?|games?|cards?|offs?))\b|\binstant[- ](?:tickets?|games?)\b")
# Dec 28, render 1379: KVUE's "Big Texas Lottery change goes into effect on Jan. 1, 2027" (age checks on every ticket sold) was
# drafted with the same slip: whatever the game, a Finnish Lotto slip is Finland's lottery, never the Texas Lottery, so the
# file now carries only_when phrases for Finland's (library.json), and a Texas Lottery story searches for its own picture


def sundance_festival(text: str) -> bool:
    """The Sundance Film Festival (or its Institute), never Sundance Square."""
    low = (text or "").lower()
    return bool(_SUNDANCE_ALONE_RE.search(low) and not _SUNDANCE_PLAZA_RE.search(low) and _FILM_CONTEXT_RE.search(low))


def topic_excluded(topic: str, text: str) -> bool:
    low = (text or "").lower()
    if topic == "sundance-square" and sundance_festival(low):
        return True                  # the Sundance Film Festival is not Sundance Square (Dec 21 review)
    if topic == "lottery" and _SCAM_RE.search(low):
        return True                  # a scam that promises a prize is fraud, not a ticket being played (render 1101)
    if topic == "lottery" and _SCRATCH_RE.search(low):
        return True                  # a scratch-off is no draw game's play slip being marked (render 1178)
    if topic in ("stars-ice", "aac") and _OUTDOOR_GAME_RE.search(text or ""):
        return True                  # an outdoor game is not the arena (render 925)
    if topic in ("school-bus", "schools") and _PERSON_PROFILE_RE.search(text or "") and not _BUS_RE.search(text or ""):
        return True                  # a student's or a teacher's profile is about the person
    if topic == "school-bus" and _PRIVATE_SCHOOL_RE.search(text or "") and not _BUS_RE.search(text or ""):
        return True                  # a private school has no district bus
    if topic in ("thanksgiving", "christmas") and (_HOLIDAY_DEED_RE.search(low) or _HOLIDAY_SHOW_RE.search(low)):
        return True
    if topic == "capitol" and _FEDERAL_RE.search(low) and not _STATE_GOV_RE.search(low):
        return True                  # Congress is not the Texas Capitol
    if topic == "capitol" and _OTHER_STATE_GOV_RE.search(low) and not _TEXAS_GOV_RE.search(low):
        return True                  # nor is another state's governor
    if topic in ("thanksgiving", "christmas") and _HOLIDAY_AS_TIME_RE.search(low) and not _HOLIDAY_SUBJECT_RE.search(low):
        return True                  # "Gas prices drop ahead of Thanksgiving": the holiday is when, not what (Nov 22)
    if topic == "jail" and not _JAIL_WORDS_RE.search(_JAIL_PENALTY_RE.sub(" ", low)):
        return True                  # "jail time" is a penalty, not a jail (render 691)
    if topic == "jail" and _IMMIGRATION_DETENTION_RE.search(text or "") and not _COUNTY_JAIL_RE.search(text or ""):
        return True                  # an immigration detention center is not a jail (render 919)
    return any(p in low for p in TOPIC_EXCLUDE.get(topic, ()))


# Dec 10, render 721: the Fort Worth Business Press's "Experience the Nativity like never before 'Mystery of Magi's Gold' in FW
# this weekend" (a show at McDavid Studio, "located just down the street from Bass Performance Hall") was drafted with Bass
# Hall's facade as its stage: a place the story names only as a landmark near where it happens is not where it happens
_LANDMARK_BEFORE_RE = re.compile(r"(?:(?:down|up|across) the (?:street|road|block) from|across from|around the corner from|"
                                 r"next door to|next to|near|nearby|close to|adjacent to|steps (?:away )?from|"
                                 r"(?:a|one|two|three|four|five|\d+) blocks? (?:away )?from|a short walk from|walking distance (?:of|from)|"
                                 r"minutes (?:away )?from|a stone['’]s throw from|in the shadow of|"
                                 r"(?:just )?(?:south|north|east|west|southeast|southwest|northeast|northwest) of)\s+(?:the\s+)?$")


def landmark_only(phrases, hay: str) -> bool:
    """Every mention of the topic's place names it as a landmark near the story's place ("down the street from Bass
    Performance Hall"), never as the place itself."""
    spots = []
    for p in phrases:
        core = p.strip()
        if core:
            spots += [m.start() for m in re.finditer(r"(?<![a-z0-9])" + re.escape(core), hay)]
    return bool(spots) and all(_LANDMARK_BEFORE_RE.search(hay[max(0, s - 60):s]) for s in spots)


def quoted_work(title: str | None) -> bool:
    """The headline quotes a title of two words or more: a show, a film, an album, an exhibit ("'Mystery of Magi's Gold'")."""
    from .subject import _QUOTED_RE
    return any(len((a or b).split()) >= 2 for a, b in _QUOTED_RE.findall(title or ""))


# Dec 20, render 1096: Deadline's "'Avengers: Doomsday': All The Box Office Records Broken & Milestones" was drafted with the
# movie beat's one file, 4DX motion seats in a cinema in Tønsberg, Norway (Wolfmann, CC BY-SA 4.0), the fourth time those seats
# stood in for a named film or series (Nov 23 "'Lil Kev'", Nov 28 "'Sunrise On The Reaping'", Dec 11 "'From'"): each time one
# trigger word was fixed, and the next title came through another. The library's screen and music beats (theater seats, a TV
# remote, records on a turntable, a festival crowd) show no film, series, album or show: a headline that names a work takes
# the work's own picture, its stage, or none
WORK_STAND_INS = {"movies", "streaming", "music", "concert"}
_TITLE_WORD_RE = re.compile(r"[^\W_][\w'’&+.-]*")


def names_a_work(title: str | None) -> bool:
    """The headline quotes a work's title, written as a title: "'Avengers: Doomsday'", "'From'", "'Mystery of Magi's Gold'".
    A quoted remark is written in lower case ("'Bronco busters'", "'Coach's decision'", "'It wrote itself'")."""
    from .subject import _QUOTED_RE
    for a, b in _QUOTED_RE.findall(title or ""):
        words = _TITLE_WORD_RE.findall(a or b)
        if words and (words[0][:1].isupper() or words[0][:1].isdigit()) and \
                all(w[:1].isupper() or w[:1].isdigit() or len(w) <= 3 for w in words):
            return True
    return False


def headline_elsewhere(title: str | None) -> bool:
    """'... its impact on Arlington': the headline names another city and neither Fort Worth nor Tarrant County (render 629),
    one of Tarrant County's other cities included ('Grapevine education program sues city ...', render 952)."""
    head = NOT_ARLINGTON_TX_RE.sub(" ", (title or "").lower()).strip()
    return (bool(head) and "fort worth" not in head and "tarrant" not in head
            and any(phrase_in(c, head) for c in OTHER_CITIES + TARRANT_TOWNS))


# Dec 11, render 749: FOX 4's "Irving leaders tables idea of letting residents decide on city-wide gambling ban" drew the Texas
# Capitol for "legislature" in its lead ("Irving City Council chose not to put a potential gambling ban ... onto a ballot next year
# as the possibility of legal gambling in Texas looms in the next state legislature"): a city council decides at its city hall, and
# the Legislature named as the backdrop does not make the Capitol the picture. A story whose government is a city's takes the
# Capitol only when its headline names a lawmaker's work (a bill, a session, the Legislature)
_CITY_BODY_RE = re.compile(r"\b(?:city|town) (?:council|leaders|officials|manager|hall)\b|\bcouncil ?members?\b", re.I)


# the library's pictures of what every city has (its courthouse, city hall, police, fire trucks, hospital, trains, highways and
# skyline) are Fort Worth's: they stand in for no other city's (render 479, render 1031)
CITY_STAND_INS = {"skyline", "skyline-night", "downtown", "courthouse", "city-hall", "transit", "police", "fire", "highway", "hospital"}


def story_elsewhere(title: str | None, summary: str, scope: str) -> bool:
    """A story set somewhere other than Fort Worth: its headline names another city (render 629), or it never names Fort Worth
    or Tarrant County and is a statewide or national story or names another city (render 479)."""
    low = NOT_ARLINGTON_TX_RE.sub(" ", f"{title or ''} {summary or ''}".lower())
    return headline_elsewhere(title) or "fort worth" not in low and "tarrant" not in low and \
        (scope in ("texas", "national") or any(c in low for c in OTHER_CITIES))


# Dec 22, render 1137: WFAA's "Child exploitation lawsuit filed against Roblox, Snapchat" (a Cooke County girl's suit, "filed in
# California ... in the Northern District of California where both companies are headquartered") was drafted for 9:50 am with
# the library's Tarrant County Courthouse: the story names neither Fort Worth nor another Texas city, so story_elsewhere let the
# courthouse through. A case filed or heard in another state, before a federal district court other than Fort Worth's, another
# county's court or an appeals court is that court's story, and Tarrant County's courthouse never stands in for it.
_US_STATES = ("Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|"
              "Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|"
              "Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|"
              "Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Utah|Vermont|Virginia|Washington|West Virginia|"
              "Wisconsin|Wyoming")
_COURT_WORDS = r"(?:court|courthouse|judge|jury|grand jury)"
_COURT_ELSEWHERE_RES = (
    # a federal district other than Fort Worth's: "the Northern District of California", "the Eastern District of Texas"
    re.compile(rf"\b(?P<district>(?:(?:Northern|Southern|Eastern|Western|Middle|Central)\s+)?District\s+of\s+(?:{_US_STATES}|Columbia)"
               r"|(?:Southern|Eastern|Western)\s+District\s+of\s+Texas)\b"),
    # a suit filed or a case heard in another state: "filed in California", "sued Friday in a Florida federal court"
    re.compile(rf"\b(?:filed|sued|heard|brought|pending|tried|sentenced|convicted|indicted|charged)\b[^.;:]{{0,40}}?\bin\s+"
               rf"(?:(?:a|an|the)\s+)?(?P<state>{_US_STATES})\b"),
    # another state's court, judge or jury: "a California judge", "a New York federal jury"
    re.compile(rf"\b(?P<court>(?:{_US_STATES})\s+(?:(?:federal|state|superior|district|circuit|supreme|appeals)\s+)?{_COURT_WORDS})\b"),
    # another county's court: "a Cooke County judge", "the Bexar County jury" (Tarrant County's own, never)
    re.compile(rf"\b(?P<county>(?!(?:Tarrant|The|A|An|And|But|In|At|By|On|Of|For|From|To|With|That|This|Former|Then)\b)"
               rf"[A-Z][a-z]+(?:\s[A-Z][a-z]+)?\s+County)\s+"
               rf"(?:(?:district|criminal|civil|probate|family|juvenile)\s+)?{_COURT_WORDS}\b"),
    # an appeals court that sits elsewhere: the U.S. or Texas Supreme Court, the Fifth Circuit, the Court of Criminal Appeals
    re.compile(r"\b(?P<appeals>Supreme\s+Court|(?:Fifth|5th)\s+(?:U\.S\.\s+)?Circuit|Court\s+of\s+Criminal\s+Appeals)\b"),
)
_HOME_COURT_RE = re.compile(rf"\bTarrant\s+County\s+(?:(?:district|criminal|civil|probate|family|juvenile)\s+)?{_COURT_WORDS}\b"
                            r"|\bNorthern\s+District\s+of\s+Texas\b|\bcourt(?:house)?\s+in\s+Fort\s+Worth\b", re.I)


def court_elsewhere(text: str) -> str:
    """The court a story's case is in when it is not Tarrant County's ("Northern District of California", "California",
    "Cooke County", "Supreme Court"), unless the story names a Tarrant County or Fort Worth court too; else "" (render 1137)."""
    text = " ".join((text or "").split())
    if not text or _HOME_COURT_RE.search(text):
        return ""
    for rx in _COURT_ELSEWHERE_RES:
        m = rx.search(text)
        if m:
            return next(g for g in m.groups() if g)
    return ""


def capitol_for_city_body(title: str | None, text: str) -> bool:
    """True when the Capitol would stand in for a city's government (render 749)."""
    return title is not None and bool(_CITY_BODY_RE.search(text or "")) and not _LEGISLATURE_RE.search(title)


# Jan 1, render 1515: KXAN's "Texas bill could allow year-round fireworks sales" was drafted with the library's collage of
# fireworks bursts, picked through the headline's "fireworks", and the Capitol came second. A bill is the Legislature's work:
# what it would allow or ban (fireworks sales, lottery payouts, balloon releases) has not happened, and a picture of it shows
# something the bill has not done. A Texas bill with no named person takes the Capitol, as render 1141's campus speech bill
# did, and nothing the bill is about stands in. The headline must name the bill as one ("Texas bill", "proposed bill", "House
# Bill 410", "HB 1625", "lawmaker files bill"): a utility bill, "foot the bill" or the Buffalo Bills are not bills of the
# Legislature, and a bill in Congress or another state's legislature is not the Texas Capitol (`topic_excluded`)
_TEXAS_BILL_RE = re.compile(
    r"\b(?:texas|state|proposed|legislative)\s+(?:house\s+|senate\s+)?bills?\b"
    r"|\b(?:house|senate)\s+bills?\s+\d+|\b[hs]b\s?\d+\b"
    r"|\b(?:lawmakers?|legislators?|reps?\.?|representatives?|senators?|sen\.|democrats?|republicans?|gop)\s+"
    r"(?:[\w.'’-]+\s+){0,3}?(?:files?|filed|filing|introduces?|introduced|proposes?|proposed)\s+(?:a\s+|the\s+|new\s+)?bills?\b"
    r"|\blawmakers?(?:['’]s?)?\s+(?:new\s+)?bills?\b|\bbills?\s+(?:filed|proposed)\b", re.I)


def texas_bill_headline(title: str | None, text: str, category: str, scope: str) -> bool:
    """A politics headline about a bill in the Texas Legislature ("Texas bill could allow year-round fireworks sales"): not a
    bill in Congress or another state, not a national story's bill (render 1515)."""
    return (category == "politics" and scope != "national" and bool(_TEXAS_BILL_RE.search(title or ""))
            and not topic_excluded("capitol", f"{title or ''} {text or ''}"))


# Jan 1, render 1525: WFAA's "DFW's best — and worst — stock market performances of 2026 revealed" (Addison-based Concentra the
# top performer among DFW companies) was drafted with the library's Nasdaq tower in Times Square, its screen filled with a TV
# upfronts billboard naming Disney, Fox, NBCU, Netflix and Warner Bros. Discovery, and sewer trucks below. The stock-market beat
# is New York's exchange tower. It can stand for the market itself (the Nasdaq, the NYSE, Wall Street, the Dow), never for a
# region's companies: a headline that puts the stocks in the Metroplex, North Texas, Texas or one of its cities, or calls them
# local, is about those companies, which take their own picture or none, and another city's landmark never stands in
_REGIONAL_STOCKS_RE = re.compile(r"\b(?:dfw|d-fw|dallas-fort worth|north texas|texas|texans?|fort worth|dallas|tarrant|metroplex|"
                                 r"arlington|irving|plano|frisco|addison|local|area|hometown|north texans?)(?:['’]s?)?(?!\w)", re.I)


def regional_stocks(title: str | None) -> bool:
    """A headline about a region's companies in the stock market ("DFW's best — and worst — stock market performances of 2026
    revealed"), not about the market itself (render 1525)."""
    return bool(_REGIONAL_STOCKS_RE.search(title or ""))


def topics_for(text: str, category: str, scope: str, title: str | None = None) -> list[str]:
    """Ordered library topics worth trying for a story: specific subject first, then category and scope defaults.
    A story set in another city never gets a Fort Worth landmark (its own city's skyline, a generic subject, or nothing)."""
    from ..filters import _NOT_WEATHER_RE        # "Others hail the mockingbird" is no hailstorm, a flood-control grant no flood
    low = " " + _NOT_WEATHER_RE.sub(" ", (text or "").lower()) + " "
    head = " " + _NOT_WEATHER_RE.sub(" ", (title if title is not None else text or "").lower()) + " "
    low, head = NOT_ARLINGTON_TX_RE.sub(" ", low), NOT_ARLINGTON_TX_RE.sub(" ", head)   # Arlington Heights is Fort Worth's (render 1034)
    low, head = _PATRONS_RE.sub(" ", low), _PATRONS_RE.sub(" ", head)   # "frequented by UNT students" (render 1128)
    # Nov 25: KHOU's "Texas pharmacy recalls medications nationwide" (a Tomball pharmacy) was drafted with the downtown Fort Worth
    # skyline. A statewide or national story that never names Fort Worth or Tarrant County gets no Fort Worth landmark either.
    # Dec 7, render 629: the Fort Worth Report's "A look back at the 1994 MLB work stoppage and its impact on Arlington" drew the
    # downtown Fort Worth skyline because its summary credited footage to "the KXAS-TV/NBC station in Fort Worth": a headline
    # that names another city and neither Fort Worth nor Tarrant County is set there, whatever the body mentions in passing
    ours = ("fort worth" in low or "tarrant" in low) and not headline_elsewhere(title)
    elsewhere = not ours and (any(c in low for c in OTHER_CITIES) or scope in ("texas", "national") or headline_elsewhere(title))
    whole = f"{title or ''} {text or ''}"                      # original case: another venue's name is read from capitals
    work = names_a_work(title)                                 # a named film, series or album takes no screen or music stand-in
    screen_work = False                                        # ... and the headline is about one (render 1096)
    out: list[str] = []
    for phrases, topic in TOPIC_RULES:
        # Dec 13, render 839: "near the northeast corner of Bonds Ranch Road and U.S. Highway 281" is the address of a housing
        # site, not what the story is about: outside a crash, a crime, breaking news or the weather, a road is the subject
        # only when the headline names it
        hay = head if topic in TITLE_ONLY or (topic == "highway" and category not in ROAD_BODY_CATEGORIES) else low
        if work and topic in WORK_STAND_INS:
            screen_work = screen_work or any(phrase_in(p, hay) for p in phrases)
            continue
        if (any(phrase_in(p, hay) for p in phrases) and topic not in out and not (elsewhere and topic in FORT_WORTH_ONLY) and venue_fits(topic, whole, title)
                and not topic_excluded(topic, whole) and not landmark_only(phrases, hay)
                and not (topic == "capitol" and capitol_for_city_body(title, whole))):
            out.append(topic)
            if len(out) >= 2:
                break
    if title is not None and texas_bill_headline(title, text, category, scope):
        return ["capitol"]           # a Texas bill takes the Capitol, never what it would allow or ban (render 1515)
    if "stock-market" in out and regional_stocks(title):
        if out[0] == "stock-market":
            return []                # a region's companies are never New York's exchange tower (render 1525)
        out = [t for t in out if t != "stock-market"]
    if out and out[0] in SUBJECT_ONLY:
        return out[:1]               # a gas-price story gets a gas pump or nothing, never the skyline or the Capitol
    for t in CATEGORY_DEFAULTS.get(category, []) + SCOPE_DEFAULTS.get(scope, SCOPE_DEFAULTS["local"]):
        if t == "capitol" and (category != "politics" or topic_excluded(t, whole)
                               or not _LEGISLATURE_RE.search(title if title is not None else whole)):
            continue                                   # the Capitol stands for the Legislature, not for "Texas" (a recall, a feature, an agency)
        if t not in out and not (elsewhere and t in FORT_WORTH_ONLY) and venue_fits(t, whole, title):
            out.append(t)
    if category in ("community", "culture", "business", "events", "other", "food", "sports", "crime", "breaking"):
        # Nov 26, render 270: NBC 5's "Private social clubs: Dallas' new 'third place for the wealthy'" drew the Dallas skyline
        # from Reunion Tower: another city's skyline is not a picture of a feature about a club, a shop or a trend there
        # Nov 27, render 297: NBC 5's "A groundbreaking new chapter for girls' flag football arrives in Frisco" drew it too:
        # a game, a team, a crime or a fire is never a skyline
        # Nov 27, render 310: ESPN's "Houston's all-black threads top best uniforms of college football Week 13" drew the
        # Houston skyline: any other city's skyline, not only Dallas's
        out = [t for t in out if t not in OTHER_CITY_SKYLINES]
    if category in ("community", "culture", "business", "other", "food") and scope != "local" and \
            not any(w in (whole or "").lower() for w in ("fort worth", "tarrant", "sundance square", "downtown fort worth")):
        # Nov 28, renders 331 and 332: NBC 5's "Holiday stress adding up? North Texas experts share tips ..." and "The hidden
        # costs North Texas homeowners are weighing before deciding to move" drew the downtown Fort Worth skyline: our skyline
        # stands in only for a story about our city, never for a feature about people anywhere in the region
        out = [t for t in out if t not in GENERIC_CITY_TOPICS]
    if screen_work:
        # Dec 20, render 1096: with the theater seats gone, a film the headline names would fall to the category's city view. A
        # film, a series, an album or a show takes its stage (Bass Hall, Dickies Arena, a stadium) or no library picture: no
        # city view unless the headline names it (a screening in Sundance Square), and no holiday decoration, police car,
        # football game or highway that a word of its headline reached
        stages = STAGE_TOPICS | STADIUM_TOPICS | set(VENUE_NAMES)
        out = [t for t in out if t in stages or any(w in head for w in _CITY_VIEW_WORDS.get(t, ()))]
    if category in ("culture", "events") and quoted_work(title):
        # Dec 10, render 721: the Business Press's "Experience the Nativity like never before 'Mystery of Magi's Gold' in FW this
        # weekend" (a show at McDavid Studio) was drafted with Bass Hall, and without it would have had the downtown skyline: a
        # headline that quotes a work's title is about the work, which takes its own picture, its stage, or none
        out = [t for t in out if t not in GENERIC_CITY_TOPICS]
    if title and (_PERSON_PROFILE_RE.search(title) or _PERSON_ROLE_RE.search(title)):
        # a profile of a person (a student, a volunteer; a founder or a business owner: render 975) takes the person or no picture
        out = [t for t in out if t not in GENERIC_CITY_TOPICS]
    schools = person_by_school(title, category)
    if schools:
        # Dec 28, render 1412: nor the campus of the school that names who they are, nor its city (Trimble Hall and "Arlington"
        # for a UT Arlington historian home from Cuba days before the U.S. strikes). A topic the rest of the headline names
        # stays: "School bus carrying Keller ISD students crashes on I-35W" is still a district's bus (render 645)
        rest = f" {title.lower()} "
        for n in sorted(schools, key=len, reverse=True):
            rest = re.sub(r"(?<![\w'’])" + re.escape(n.lower()) + r"(?![\w'’])", " ", rest)
        named = {tp for ps, tp in TOPIC_RULES
                 if any(p.strip() and any(phrase_in(p, f" {n.lower()} ") for n in schools) for p in ps)
                 and not any(p.strip() and phrase_in(p, rest) for p in ps)}
        out = [t for t in out if t not in GENERIC_CITY_TOPICS and t not in named]
    if title and _PEOPLE_SUBJECT_RE.search(title):
        # Dec 1, render 450: the Fort Worth Report's "Nonprofit gives Fort Worth college students resources, support needed
        # for studies abroad" drew the downtown skyline: a nonprofit, its students or its volunteers are the subject, and
        # a city view is a stand-in for them
        out = [t for t in out if t not in GENERIC_CITY_TOPICS]
    if title and _HARM_RE.search(title):
        # Dec 1, render 435: the City of Fort Worth's "Love shouldn't hurt: Help stop family violence" drew the downtown
        # skyline: a story about violence or abuse at home takes the agency's own picture or none, never a city view
        out = [t for t in out if t not in GENERIC_CITY_TOPICS]
    if title and _PATIENT_SUBJECT_RE.search(title):
        # Dec 31, render 1479: CBS News Texas's "Toddler who couldn't swallow water finds cure thanks to groundbreaking North
        # Texas technology" drew the downtown skyline over a parking lot: a child, a patient or their cure takes their own
        # picture (or the hospital's) or none, and no city's view
        out = [t for t in out if t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES]
    if title and _FACILITY_SUBJECT_RE.search(title):
        # Nov 30, render 407: the City of Fort Worth's "Library nets award for boosting accessibility" drew the downtown skyline:
        # a story about a building and the people in it (a library, a museum, a shelter) takes that place or no picture
        out = [t for t in out if t not in GENERIC_CITY_TOPICS]
    if district_stands_in(title):
        # Dec 22, render 1151: nor a district's street life: a hotel, a store or a restaurant in the Stockyards is not the rider
        # at Main and Exchange, the arch or another shop's storefront (DISTRICT_TOPICS)
        out = [t for t in out if t not in DISTRICT_TOPICS]
    if title and _SERVICE_SUBJECT_RE.search(title):
        # Dec 18, render 993: the City of Fort Worth's "Fort Worth 311 now offers customer service in Spanish via text" drew the
        # downtown skyline over a parking lot: a city service (311, a hotline, a contact center, a city app) takes its own
        # picture or none, and no city's view
        out = [t for t in out if t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES]
    if title and _DINING_SUBJECT_RE.search(title):
        # Dec 18, render 999: "Best Fort Worth restaurants to dine out on Christmas Day 2026" drew the Warsaw gift box: a
        # restaurant or a meal out takes the place or its food or no picture, never a holiday decoration nor a city view (a
        # headline that names downtown, Sundance Square or the skyline keeps that view, as for an animal)
        out = [t for t in out if t != "christmas" and (t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES
                                                       or any(w in head for w in _CITY_VIEW_WORDS.get(t, ())))]
        # Dec 21, render 1128: nor its customers' campus ("frequented by UNT students" drew UNT's Crumley Hall)
        out = [t for t in out if t not in CUSTOMER_CAMPUS_TOPICS or any(phrase_in(p, head) for ps, tp in TOPIC_RULES if tp == t for p in ps)]
    if title and _ANIMAL_SUBJECT_RE.search(title):
        # Dec 16, render 949: NBC 5's "Forget reindeer. Fort Worth has bison for the holidays" drew the downtown skyline over a
        # parking lot: an animal the headline names takes that animal or no picture; a headline that names downtown, Sundance
        # Square or the skyline keeps that view (the Easter Bunny in Sundance Square)
        out = [t for t in out if t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES or any(w in head for w in _CITY_VIEW_WORDS.get(t, ()))]
    if category == "politics" or (title and (_THING_SUBJECT_RE.search(title) or _CITY_BOARD_RE.search(title))):
        # Dec 5, render 545: NBC 5's "Robots will soon roam Fort Worth sidewalks to assess accessibility" (a city plan the
        # council discussed) drew the downtown skyline when City Hall's one photo had just been used: a city's government is
        # an institution like a district or a department, and a city view stands in for it, as it does for the robots and the
        # sidewalks the story is about. City Hall, the courthouse, the Capitol or the thing itself, or no picture; a headline
        # that names downtown, Sundance Square or the skyline keeps that view
        # Dec 11, render 768: NBC 5's "North Texas voters head back to the polls Saturday for five midterm runoff races" (three
        # council seats and two appraisal district board seats in Tarrant and Denton counties) drew the Dallas skyline at dusk:
        # the library has no voting photo, City Hall's one photo is a June view kept out of December, and the DFW scope's
        # default came next. Another city's skyline stands in for a government or an election no less than ours does
        # Dec 19, render 1034: a city board's case filed under "other" (the Board of Adjustment's greenhouse) is a city's
        # government all the same (_CITY_BOARD_RE)
        out = [t for t in out if t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES or any(w in head for w in _CITY_VIEW_WORDS.get(t, ()))]
    if part_of_town(title):
        # Dec 13, render 839: "9-acre far north Fort Worth site to be developed into multifamily housing" drew the downtown
        # skyline: a part of town, or a piece of land, takes a picture of that place or none
        out = [t for t in out if t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES or any(w in head for w in _CITY_VIEW_WORDS.get(t, ()))]
    if title and _HOMES_SUBJECT_RE.search(title):
        # Dec 17, render 971: CultureMap's "Hottest design trends for Fort Worth homes hitting the market in 2027" drew the
        # downtown skyline over a parking lot: homes take a picture of homes or none; a headline that names downtown, Sundance
        # Square or the skyline keeps that view
        out = [t for t in out if t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES or any(w in head for w in _CITY_VIEW_WORDS.get(t, ()))]
    if sundance_festival(whole):
        # Dec 21 (review): a film at the Sundance Film Festival takes its own picture or none: not Sundance Square, and no city
        # view unless the headline names it (the category's skyline and downtown came after the plaza)
        out = [t for t in out if t != "sundance-square" and (t not in GENERIC_CITY_TOPICS | OTHER_CITY_SKYLINES
                                                              or any(w in head for w in _CITY_VIEW_WORDS.get(t, ())))]
    out = [t for t in out if t not in NON_DFW_SKYLINES]
    if category in ("crime", "breaking", "traffic"):
        # Nov 30, render 398: CBS News Texas's "Fort Worth narcotics officer facing drug charges in Parker County" drew the downtown
        # skyline when no police photo fit: a crime, a crash or a fire takes a picture of it, the police beat, or a text card
        out = [t for t in out if t not in GENERIC_CITY_TOPICS]
    if title and _CUSTODY_EVENT_RE.search(title) and not _JAIL_AS_SUBJECT_RE.search(title):
        # Dec 5, render 543: FOX 4's "Dallas man freed over 30 years after crime new DNA evidence says he did not commit" drew
        # "Jail cells at the former police headquarters in San Diego": a man walking free is something that happened, and
        # empty cells (in another city, at that) stand in for it. The jail is the picture of a story about the jail (its
        # budget, its staff, its crowding), never of a person's release, escape, death, sentence or booking
        out = [t for t in out if t != "jail"]
    if title and _CLEARED_RE.search(title) and "police" not in title.lower():
        out = [t for t in out if t != "police"]        # nor is a man cleared of a crime a story for the police beat
    if category in ("crime", "breaking", "traffic") and title and not _SCHOOL_TITLE_RE.search(title):
        # Dec 8, render 645: CBS News Texas's "Dallas man freed after 30+ years in prison for wrongful murder conviction" drew
        # a Dell City ISD school bus because its body said the 1991 victim was stabbed "while walking near H. Grady Spruce High
        # School": a school named as the place something happened is where, not what. A crime, a crash or a fire takes the
        # school-bus or schools topic only when its headline is about a school, its students, its staff or its buses
        out = [t for t in out if t not in ("school-bus", "schools")]
    elif title and not (_SCHOOL_TITLE_RE.search(title) or _EDUCATION_TITLE_RE.search(title)):
        # Dec 24, render 1230: NBC 5's "North Texas teen home for Christmas after surviving car surfing stunt" (a family's
        # Christmas after their son's injury and 17 months of rehab) drew the Dell City ISD school bus, because its body said
        # Ayden "had recently graduated from high school" when he was hurt. A school named as a stage of someone's life is
        # when, not what, as a school named as the place of a crime is where. Any story takes the school-bus or schools topic
        # only when its headline is about schools or education; one that never says so takes its own subject or no picture
        out = [t for t in out if t not in ("school-bus", "schools")]
    if gathering_title(title):
        out = [t for t in out if t not in SCHOOL_TOPICS]     # Dec 8, render 652: a conference of educators is not a school bus
    if title is not None and voucher_story(title, text):
        out = [t for t in out if t not in SCHOOL_TOPICS]     # Dec 9, render 692: a voucher is not a district's bus or building
    if category == "sports":
        # Nov 24: WFAA's "Texas high school football: Playoff matchups, schedule" drew a Dell City ISD school bus
        out = [t for t in out if t not in ("school-bus", "schools", "courthouse", "courtroom", "jail", "police")]   # Nov 24: a
        # Thanksgiving "record" drew the Tarrant County Courthouse for CBS Sports' Cowboys-and-Lions explainer
        # Dec 6, render 595: WFAA's "UNT will face Buffalo in the 2026 Frisco Football Classic" (a bowl game) went out with UNT's
        # Avenue C dorms: the library has no UNT football photo, and the campus stayed behind its sports variant as a fallback.
        # A sports story takes its school's team or stadium, or a sports card; the campus is never the picture of a game
        # Dec 31, render 1494: and the stadium only for a game there, as every other venue (venue_fits): TCU Athletics' "Preview:
        # at No. 3 Houston" (a basketball game in Houston) reached Amon G. Carter Stadium through the school's name alone
        out = list(dict.fromkeys(SPORTS_VARIANTS.get(t, t) for t in out
                                 if t not in SPORTS_VARIANTS or venue_fits(SPORTS_VARIANTS[t], whole, title)))
    return out


# Dec 31, render 1494: TCU Athletics' "Preview: at No. 3 Houston" (men's basketball: TCU opens Big 12 play at No. 3 Houston on
# Saturday) was drafted with an empty Amon G. Carter Stadium, TCU's football stadium. The library's school stadiums are all
# football grounds (Amon G. Carter, Kyle Field, Jones AT&T, McLane, Ford), and a story of another sport never takes one, whichever
# way it was reached: the sport is named in the story's text or by the team's own feed ("TCU Athletics (men's basketball)",
# gofrogs.com/news/.../mens-basketball-...), which a preview's text may never name. A headline that names the stadium keeps it
FOOTBALL_STADIUM_TOPICS = {"tcu-football", "unt-football", "ut-football", "smu-football", "texas-am", "texas-tech", "baylor", "smu"}
_OTHER_SPORT_RE = re.compile(r"\b(?:basketball|hoops|baseball|softball|volleyball|soccer|golf|tennis|track and field|cross country|"
                             r"swimming|swim and dive|wrestling|gymnastics|rowing|equestrian|bowling|rifle|lacrosse|hockey|"
                             r"(?-i:MBB|WBB))\b", re.I)
_FOOTBALL_RE = re.compile(r"\bfootball\b", re.I)


def another_sport(text: str, sport: str = "") -> bool:
    """The story is about a sport other than football: the feed's own sport when it names one, else the text's."""
    if sport:
        return not _FOOTBALL_RE.search(sport)
    return bool(_OTHER_SPORT_RE.search(text or "")) and not _FOOTBALL_RE.search(text or "")


def drop_stadiums_of_another_sport(topics: list[str], text: str, sport: str = "", title: str | None = None) -> list[str]:
    """No football stadium for a basketball, baseball or volleyball story (render 1494), unless its headline names the stadium."""
    if not another_sport(text, sport):
        return topics
    head = (title or "").lower()
    return [t for t in topics if t not in FOOTBALL_STADIUM_TOPICS or any(n in head for n in VENUE_NAMES.get(t, ()))]


# a team's stadium stands for its games, never for a blood drive, a toy drive or a job fair held there: Nov 23, "Dallas Cowboys
# partner with Carter BloodCare to host blood drive ahead of Thanksgiving" went out with an empty June 2020 AT&T Stadium
# Dec 8, render 648: the Stars' ice under the American Airlines Center's lights is the arena on a game night like the others
STADIUM_TOPICS = {"att-stadium", "globe-life-field", "aac", "stars-ice", "toyota-stadium", "daikin-park", "nrg-stadium",
                  "frost-bank-center", "toyota-center", "texas-motor-speedway", "tcu-football", "texas-am", "texas-tech", "baylor", "smu"}
# Nov 26, render 282: WFAA's "At AT&T Stadium, a Cowboys game-day job can open doors for people with disabilities" (50 people
# at the condiment stations) drew the stands at a Wisconsin bowl game: the people at work there are the story, not the field
# Dec 8, render 648: NBC 5's "Dallas Stars bring holiday cheer to North Texas children facing serious illnesses" (players at a
# HopeKids shopping spree at a Preston Hollow toy store) drew the Stars' ice at the American Airlines Center on a game night
_OFF_FIELD_WORDS = (r"shopping spree|nonprofits?|holiday cheer|serious(?:ly)? ill(?:ness(?:es)?)?|life-threatening|"
                    r"hospital visits?|visit(?:s|ed|ing)? (?:sick |young )?(?:kids|children|patients)")
# Dec 18, render 987: CBS News Texas's (AP) "Judge clears Texas Tech QB Thomas Castellanos to play in College Football
# Playoff at Miami" (a Lubbock County judge's restraining order against the NCAA) drew an empty Jones AT&T Stadium
# (topic:texas-tech): a court case is argued and decided in a courtroom, never on the field. Aaron Judge, a basketball
# court and a team's bowl eligibility are still the game, and a stadium the story names is what its case is about (Nov 24:
# "Judge rejects lawsuit to stop deal extending Dallas Cowboys lease of AT&T Stadium without election")
_COURT_CASE_WORDS = (r"lawsuits?|sues|sued|suing|litigation|restraining orders?|(?-i:TROs?)|injunctions?|courtroom|court of appeals|"
                     r"court (?:orders?|rulings?|hearings?|cases?|filings?|dates?|battles?|fights?|records|documents)|"
                     r"(?:district|appeals|appellate|supreme|federal|county|state|bankruptcy|circuit|civil|criminal) court|"
                     r"judge (?:clears?|cleared|rules?|ruled|grants?|granted|denies|denied|blocks?|blocked|orders?|ordered|"
                     r"rejects?|rejected|issues?|issued|sides? with|sided with)|"
                     r"eligibility (?:fights?|battles?|disputes?|saga|case|lawsuit|hearing|ruling)|"
                     r"(?:regain|regains|regained|restore|restores|restored|lose|loses|lost|losing) (?:his |her |their )?eligibility|"
                     r"(?:ruled|declared|deemed) ineligible|ineligible (?:qb|quarterback|players?)|forum shopping")
_NOT_A_GAME_RE = re.compile(r"\b(?:blood drive|toy drive|food drive|coat drive|clothing drive|donors?|donat\w*|volunteers?|charity|"
                            r"fundraiser|job fair|hiring event|vaccin\w*|clinic|graduation|commencement|lighting ceremony|"
                            r"partnership|giveaway|turkey|jobs?|employ\w*|workers?|staffers?|disabilit\w*|condiments?|"
                            r"concessions?|vendors?|watch (?:party|parties)|viewing (?:party|parties)|" + _OFF_FIELD_WORDS + r")\b", re.I)
_COURT_CASE_RE = re.compile(r"\b(?:" + _COURT_CASE_WORDS + r")\b", re.I)


# the headline itself says the story is people off the field (a drive, a job, workers), so the venue and the team are where
# it happens, not whom it is about; "turkey", "partnership" and "giveaway" stay out: a Thanksgiving game recap may use them
_OFF_FIELD_TITLE_RE = re.compile(r"\b(?:blood drive|toy drive|food drive|coat drive|clothing drive|donors?|volunteers?|charity|"
                                 r"fundraiser|job fair|hiring event|jobs?|employ\w*|workers?|staffers?|disabilit\w*|condiments?|"
                                 r"concessions?|vendors?|watch (?:party|parties)|viewing (?:party|parties)|" + _OFF_FIELD_WORDS + r")\b",
                                 re.I)


def off_the_field_title(title: str) -> bool:
    return bool(_OFF_FIELD_TITLE_RE.search(title or ""))


def venue_or_team(name: str) -> bool:
    """'AT&T Stadium', 'Cowboys', 'Texas Rangers': a home venue or a home team, not a person or a group of people."""
    low = (name or "").lower()
    if any(v in low for names in VENUE_NAMES.values() for v in names):
        return True
    return any(re.search(r"(?<![\w&])" + re.escape(t) + r"(?![\w&])", low) for teams in HOME_TEAMS.values() for t in teams)


def drop_stadiums_off_the_field(topics: list[str], text: str) -> list[str]:
    if _NOT_A_GAME_RE.search(text or ""):
        return [t for t in topics if t not in STADIUM_TOPICS]
    if _COURT_CASE_RE.search(text or ""):           # render 987: a judge's order is not the team's empty stadium
        low = (text or "").lower()
        return [t for t in topics if t not in STADIUM_TOPICS or any(v in low for v in VENUE_NAMES.get(t, ()))]
    return topics


# a show coming to a local stage takes the stage, not a photo of another company's production: Nov 24, "Mamma Mia! coming
# back to town" (Bass Performance Hall, Dec. 1-6) drew a 2017 community-theater staging with its photographer's watermark
STAGE_TOPICS = {"bass-hall", "will-rogers", "convention-center", "kimbell", "modern", "botanic-garden", "zoo", "stockyards"}


# a library photo marked with the season it shows stays out of the opposite season: Nov 24, the forecast for a 49-degree day
# with a freeze that night drew the courthouse under May's green trees; Nov 23, a June 2020 AT&T Stadium with summer lawns
_OFF_SEASON = {"summer": (11, 12, 1, 2), "winter": (5, 6, 7, 8, 9)}


# an untagged file whose title names a summer or winter month shows that season: Nov 25, "Fort Worth June 2016 09 (Main Street)"
# (green trees, summer banners) went on a holiday pop-up bars story
_SUMMER_TITLE_RE = re.compile(r"\b(?:june|july|august|summer)\b", re.I)
_WINTER_TITLE_RE = re.compile(r"\b(?:december|january|february|winter|snow|snowstorm|ice storm)\b", re.I)


def season_of(entry: dict) -> str:
    tagged = str(entry.get("season") or "")
    if tagged:
        return tagged
    title = str(entry.get("title") or "")
    if _SUMMER_TITLE_RE.search(title):
        return "summer"
    if _WINTER_TITLE_RE.search(title):
        return "winter"
    return ""


def in_season(entry: dict, month: int) -> bool:
    return month not in _OFF_SEASON.get(season_of(entry), ())


# Dec 23, render 1185: the Fort Worth Business Press's (Texas Tribune) "How many data centers will actually be built in Texas?
# Grid officials are still trying to find out" drew "Transmission towers and lines with snow in East Texas" from the power
# topic, the morning the page had posted a hard-freeze forecast: towers under snow tell of a winter storm on the grid (the
# February 2021 blackout), which the story does not. A file whose title shows the weather (snow and ice, a storm or a flood,
# frost) stands only for a story that names that weather; a weather topic's own files (ice, storm, frost ...) were chosen by
# the story's weather words
_FILE_WEATHER = (
    (re.compile(r"\b(?:snow\w*|sleet|blizzards?|ice[- ]storms?|icy|iced|icicles?|freezing rain|wintry|winter storms?)\b", re.I),
     re.compile(r"\b(?:snow\w*|sleet|blizzards?|ice[- ]storms?|icy|freezing (?:rain|drizzle)|wintry|winter (?:storms?|weather|blast)|"
                r"arctic)\b", re.I)),
    (re.compile(r"\b(?:storms?|stormy|thunderstorms?|supercells?|tornado(?:es|s)?|hail(?:storms?)?|floods?|flooded|flooding|"
                r"floodwaters?|hurricanes?)\b", re.I),
     re.compile(r"\b(?:storms?|stormy|thunderstorms?|supercells?|tornado(?:es|s)?|hail(?:storms?|stones?)?(?!\s+mary)|floods?|flooded|"
                r"flooding|floodwaters?|hurricanes?|severe weather)\b", re.I)),
    (re.compile(r"\bfrost(?:ed|y)?\b(?!\s+bank)", re.I),
     re.compile(r"\b(?:frost(?:ed|y)?\b(?!\s+bank)|freeze\b|freezing\b|wind chills?\b|sub-freezing\b)", re.I)),
)
WEATHER_LIBRARY_TOPICS = {"ice", "storm", "frost", "rain", "clouds", "heat", "sunshine"}


def weather_mismatch(title: str, text: str) -> bool:
    """Does a file's title show weather (snow, a storm, frost) that the story does not name? 'Transmission towers and lines
    with snow in East Texas' for a story on data centers' demand for power: yes. A floodplain is a place, not a flood."""
    shown = re.sub(r"[_]+", " ", title or "")
    return any(file_rx.search(shown) and not story_rx.search(text or "") for file_rx, story_rx in _FILE_WEATHER)


def pick(root: Path, topics: list[str], *, used: set[str] | None = None, recently_used=None, rng: random.Random | None = None,
         text: str | None = None, month: int | None = None, title_words: str | None = None,
         last_seen=None, sky: str | None = None) -> LibraryPhoto | None:
    """The first topic with a photo not used in this run or recently; a random one among its files for variety. When
    every right photo ran lately, `last_seen` (where a photo last ran, larger is more recent) sends the one seen longest
    ago: Dec 16, two school-bus pictures had both run in the last 80 posts, and the random draw gave Dell City ISD's bus
    seven ISD stories in a row (8 of the last 80 photos) while the Army's "Back to school" buses, last seen Dec 4, waited.
    A photo that shows one agency or one owner (a "DFW Airport Police" SUV) carries `only_when` phrases and is used only
    when the story names one of them: a reader takes the badge on the door for the subject of the post.
    `title_words` ("christmas|wreaths|...") keeps only files whose title names one of them: a culture moment's picture
    shows the moment (Dec 1, render 429: the Stockyards arch under June trees for "Christmas in the Stockyards").
    `sky` ("blue" or "gray", images.subject.weather_sky) is the sky a forecast's weather calls for: a file whose own `sky`
    differs waits for another day (Dec 28, render 1374: the overcast 2015 skyline for a sunny, dry afternoon)."""
    lib = load_library(root)
    if not lib:
        return None
    rng = rng or random.Random()
    from ..state import photo_key
    used = {photo_key(u) for u in (used or set())}          # the same file under another topic is the same photo
    if month is None:
        from datetime import datetime
        month = datetime.now().month
    for topic in topics:
        low = (text or "").lower()
        have = [e for e in lib if e.get("topic") == topic and photo_key(e.get("id") or "") not in used and (root / e["file"]).exists()
                and (not e.get("only_when") or any(p in low for p in e["only_when"])) and in_season(e, month)
                and not brand_mismatch(f"{e.get('title', '')} {e.get('file', '')}", low)
                and not (topic in STADIUM_TOPICS and event_file_mismatch(e.get("title", ""), low))   # render 1371
                and not (topic not in STADIUM_TOPICS | CAMPUS_TOPICS | TEAM_TOPICS
                         and game_file_mismatch(e.get("title", ""), low))                            # render 1425
                and not (topic not in OTHER_CITY_SKYLINES | STADIUM_TOPICS | CAMPUS_TOPICS
                         and scene_city_mismatch(e.get("title", ""), low))                           # render 1425
                and not (closing_file(e.get("title", "")) and not _CLOSING_TEXT_RE.search(low))
                and not (topic not in WEATHER_LIBRARY_TOPICS and weather_mismatch(e.get("title", ""), low))
                and not (topic in CAMPUS_TOPICS and shop_file(e.get("title", "")) and not shop_story(low))
                and not school_file_mismatch(topic, e.get("title", ""), low)                        # render 1514
                and not (sky and e.get("sky") and e["sky"] != sky)                                   # render 1374
                and (not title_words or names_any(f"{e.get('title', '')} {e.get('file', '')}", title_words))]
        fresh = [e for e in have if not (recently_used and recently_used(e.get("id")))]
        pool = fresh or have      # a correct photo seen a few days ago beats a wrong one
        if not fresh and have and last_seen:
            oldest = min(last_seen(e.get("id")) for e in have)        # and the one seen longest ago beats one seen yesterday
            pool = [e for e in have if last_seen(e.get("id")) == oldest]
        if pool:
            e = rng.choice(pool)
            return LibraryPhoto(id=e["id"], path=root / e["file"], topic=topic, credit=clean_credit(e.get("credit", "Photo: Wikimedia Commons")),
                                license=e.get("license", "wikimedia-cc"), source_url=e.get("source_url"))
    return None


# Dec 12, render 797: NBC 5's "SMU extends Nike partnership, bringing the business of sports into the classroom" searched "SMU"
# and drew "Southern Methodist University July 2016 024 (La Madeleine and SMU Bookstore)": a café's sign, the campus bookstore
# and a parking lot. A school's picture is its campus, its people or its game, never a shop, a restaurant or a parking garage
# on its grounds, unless the story is about shops, food or parking: the search skips such a file for a school, a team or a
# public body (providers.shop_for_institution), and a campus topic's file (UTA's "(Bookstore)") waits for such a story
_SHOP_FILE_RE = re.compile(r"\b(?:book ?stores?|stores?|storefronts?|shops?|restaurants?|cafes?|caf[ée]s?|coffee (?:shops?|houses?)|"
                           r"starbucks|la madeleine|food courts?|food halls?|diners?|eatery|eateries|bar and grill|"
                           r"parking (?:garages?|lots?|decks?|structures?|centers?|areas?)|gas stations?|strip malls?|"
                           r"shopping (?:centers?|centres?|malls?|plazas?)|retail)\b", re.I)
_SHOP_STORY_RE = re.compile(r"\b(?:book ?stores?|stores?|shops?|shopping|restaurants?|cafes?|caf[ée]s?|coffee|dining|food|lunch|"
                            r"meals?|eatery|menu|retail|retailers?|merchandise|merch|concessions?|parking|garages?|malls?|"
                            r"tenants?|vendors?)\b", re.I)
CAMPUS_TOPICS = set(SPORTS_VARIANTS) | set(SPORTS_VARIANTS.values())


def shop_file(title: str) -> bool:
    """A file whose name or title shows a shop, a restaurant or a parking garage ("... (Bookstore)", "La Madeleine")."""
    return bool(_SHOP_FILE_RE.search(re.sub(r"[_]+", " ", title or "")))


def shop_story(text: str) -> bool:
    """A story about shops, food or parking, whose picture may be one."""
    return bool(_SHOP_STORY_RE.search(text or ""))


# Dec 3, render 483: Variety's "Xbox Acquires Methodical Games to Develop New 'Halo' Game" drew a PlayStation DualSense from the
# gaming topic, whose four files are all Sony controllers: a maker's product is the maker's, and a rival's controller is the
# wrong subject. A file whose title names a brand is used only when the story names that brand.
_BRAND_FILES = ((("playstation", "ps5", "ps4", "dualsense", "dualshock"), ("playstation", "ps5", "ps4", "ps6", "sony", "dualsense")),
                (("xbox",), ("xbox",)),
                (("nintendo", "joy-con", "joycon"), ("nintendo", "switch")))


# Dec 3, render 486: FOX 4's "H-E-B to open its first store in Arlington" drew the Bellaire H-E-B under its red "CLOSES
# 03.12.17" banner: a picture of a store closing says the opposite of an opening. That file now carries `only_when` closing
# phrases; a file whose title says the place is closed, closing or abandoned is held to the same rule
_CLOSING_FILE_RE = re.compile(r"\b(?:closed|closing|closes|going out of business|abandoned|demolished|demolition|vacant|derelict|"
                              r"boarded[- ]up)\b", re.I)
_CLOSING_TEXT_RE = re.compile(r"\b(?:clos(?:e|es|ed|ing|ure|ures)|shut(?:s|ting)? down|shutter(?:s|ed|ing)?|going out of business|"
                              r"abandon\w*|demoli\w+|vacant|derelict)\b", re.I)


def closing_file(title: str) -> bool:
    """A library file whose title shows a closed, closing or abandoned place: only for a story about a closing."""
    return bool(_CLOSING_FILE_RE.search(re.sub(r"[_]+", " ", title or "")))


# Dec 27, render 1371: NBC 5's "Brad Sham in elite company, calls 1,000th Dallas Cowboys game" (the Jaguars visit AT&T
# Stadium, so the stadium may stand in) drew "2017 Cotton Bowl Classic AT&T Stadium": WISCONSIN painted in the end zone and
# a college crowd in red. A stadium file taken at another event (a bowl game, a cup match, an outdoor hockey game) shows that
# event, not the team's game night: it stands in only for a story that names the event, and the year in its title when it
# has one (a 2017 bowl game is not this year's)
_EVENT_FILE_RE = re.compile(r"\b((?:cotton|super|rose|orange|sugar|fiesta|peach|frisco|armed forces|first responder|lendingtree|"
                            r"new mexico|independence|holiday|alamo|citrus|gator|sun|texas) bowl|bowl classic|leagues cup|"
                            r"gold cup|world cup|club world cup|stadium series|winter classic|wrestlemania|final four|"
                            r"all-star game|championship game|big 12 championship|sec championship)\b", re.I)
_YEAR_RE = re.compile(r"\b(?:19|20)\d\d\b")


def event_file_mismatch(title: str, text: str) -> bool:
    """A stadium file taken at an event the story does not name, or at another year's edition of it (render 1371)."""
    t = re.sub(r"[_\s]+", " ", (title or "").lower())
    m = _EVENT_FILE_RE.search(t)
    if not m:
        return False
    low = (text or "").lower()
    if m.group(1) not in low:
        return True                                    # the 2017 Cotton Bowl for a Cowboys home game
    years = set(_YEAR_RE.findall(t))
    return bool(years) and not years & set(_YEAR_RE.findall(low))


# Dec 29, render 1425: CultureMap's "Fort Worth cheers as a top-10 Texas destination for New Year's Eve" drew the fireworks
# topic's "14497-Homecoming Football vs McMurray-0189": a homecoming football game in Commerce, players on the field under a
# "HOME OF THE LIONS" press box, the fireworks in one corner. Outside a stadium's, a school's or a team's own topic, a file
# taken at a game shows that game: it stands in only for a story that names the sport (or, with no sport in the title, a game)
TEAM_TOPICS = {"dallas-stars", "nfl"}
_FILE_SPORT_RE = re.compile(r"\b(football|baseball|softball|basketball|soccer|hockey|volleyball|lacrosse|rugby)\b")
_FILE_MATCHUP_RE = re.compile(r"\b(?:homecoming|vs\.?|versus)(?=\s|$)")
_STORY_GAME_RE = re.compile(r"\b(?:games?|vs\.?|versus|match(?:up)?|homecoming|playoffs?|tournament|kickoff|tip-?off)(?=\W|$)")


def game_file_mismatch(title: str, text: str) -> bool:
    """A file taken at a game (its title names a sport, a homecoming or a "vs" matchup) for a story that names no such game
    (render 1425)."""
    t = re.sub(r"[_\s]+", " ", (title or "").lower())
    sports = set(_FILE_SPORT_RE.findall(t))
    if not sports and not _FILE_MATCHUP_RE.search(t):
        return False
    low = (text or "").lower()
    if sports:
        return not any(re.search(rf"\b{s}\b", low) for s in sports)
    return not _STORY_GAME_RE.search(low)


# Dec 29, render 1425: the same story's other December fireworks were "Fireworks over Houston, Texas (LOC)", Houston's
# skyline lit up. A file whose title makes another city its scene ("over Houston", "the Houston skyline", "downtown Houston")
# shows that city, which a reader here knows in a second: it stands in only for a story that names that city. A city's own
# skyline topic, a stadium's and a school's are chosen for their city already; the scene of a generic topic's file is not
def _scene_city_re() -> re.Pattern:
    cities = sorted({c for c in OTHER_PLACES + OTHER_CITIES if "," not in c and "fort worth" not in c}, key=len, reverse=True)
    alt = "|".join(re.escape(c) for c in cities)
    city = rf"({alt})(?![-\u2013/ ]+fort worth)\b"            # "over Dallas-Fort Worth" is the whole Metroplex
    return re.compile(rf"\b(?:over|above|across)\s+(?:downtown\s+|the\s+)?{city}|\b(?:downtown\s+)?{city}(?:'s)?\s+(?:downtown\s+)?"
                      rf"skyline\b|\bskyline\s+(?:of|over)\s+(?:downtown\s+)?{city}|\bdowntown\s+{city}")


_SCENE_CITY_RE: re.Pattern | None = None


def scene_city_mismatch(title: str, text: str) -> bool:
    """A file whose title makes another city its scene, for a story that never names that city (render 1425)."""
    global _SCENE_CITY_RE
    if _SCENE_CITY_RE is None:
        _SCENE_CITY_RE = _scene_city_re()
    t = re.sub(r"[_\s]+", " ", (title or "").lower())
    low = (text or "").lower()
    for m in _SCENE_CITY_RE.finditer(t):
        city = next(g for g in m.groups() if g)
        if not phrase_in(city, low):
            return True
    return False


# Jan 1, render 1514: NBC 5's "American Airlines to waive flight change fees for Timber Creek band after Rose Parade
# postponement" was drafted with the library's Keller ISD photo, the front of Fossil Ridge High School: the topic's files each
# show one of the district's schools, and "Timber Creek" reached the topic. A file that shows one school goes to a story that
# names that school, or the district and none of its other schools; a story about another school takes that school's picture
def school_file_mismatch(topic: str, file_title: str, text: str) -> bool:
    """A school topic's file that shows one school ("File:Fossil Ridge High School Main.png") for a story that names another
    school of the topic ("Timber Creek") and not that one. A district's topic names its schools; the "schools" and "school-bus"
    beats name only what a school story is about ("students", "high school")."""
    if topic not in SCHOOL_TOPICS or topic in ("schools", "school-bus"):
        return False
    shows = " " + re.sub(r"[_\s]+", " ", (file_title or "").lower()) + " "
    low = " " + (text or "").lower() + " "
    schools = [p.strip() for ps, tp in TOPIC_RULES if tp == topic for p in ps
               if p.strip() and not re.search(r"\b(?:c?isd|district)\b", p)]
    shown = [n for n in schools if phrase_in(n, shows)]
    return bool(shown) and not any(phrase_in(n, low) for n in shown) and any(phrase_in(n, low) for n in schools if n not in shown)


def brand_mismatch(title: str, text: str) -> bool:
    """A library file named for a brand the story never names."""
    t = re.sub(r"[_\s]+", " ", (title or "").lower())
    s = (text or "").lower()
    return any(any(m in t for m in marks) and not any(n in s for n in names) for marks, names in _BRAND_FILES)


def names_any(title: str, words: str) -> bool:
    """Whether a file title names one of the "|"-separated words, whole ("Stock Yards Entrance" names no "christmas")."""
    plain = " " + re.sub(r"[\s_\-,.:;()'’\"/]+", " ", (title or "").lower()).strip() + " "
    return any(f" {w.strip().lower()} " in plain for w in (words or "").split("|") if w.strip())


OTHER_PLACES = ("houston", "dallas", "austin", "san antonio", "el paso", "lubbock", "waco", "odessa", "midland", "galveston",
                "corpus christi", "amarillo", "plano", "frisco", "mckinney", "denton", "oklahoma", "new york", "chicago",
                "los angeles", "toronto", "london", "seattle", "atlanta", "phoenix", "denver", "miami", "boston", "kansas city",
                # Nov 24: "McAdams" found the McAfee Swimming Pool at McAdams Park in Wichita, Kansas: another state is not here
                "kansas", "wichita", "missouri", "louisiana", "arkansas", "colorado", "california", "florida", "tennessee", "georgia",
                "ohio", "illinois", "michigan", "arizona", "nevada", "new mexico", "alabama", "mississippi", "kentucky", "virginia",
                "carolina", "pennsylvania", "minnesota", "wisconsin", "iowa", "nebraska", "utah", "oregon", "washington state",
                # Nov 30, render 410: "Christmas lights downtown" found "Williamson County Courthouse Christmas lights at Night"
                # (Georgetown, near Austin) for CultureMap's Fort Worth food events: Texas's other county seats and Hill Country
                # towns fill Commons' holiday and courthouse photos (towns named like people, Tyler, Bryan, Victoria, stay out)
                "williamson county", "travis county", "harris county", "bexar county", "hays county", "comal county",
                "gillespie county", "bell county", "mclennan county", "brazos county", "galveston county", "fort bend county",
                "montgomery county", "smith county", "lubbock county", "el paso county", "nueces county", "jefferson county",
                "georgetown", "round rock", "san marcos", "new braunfels", "fredericksburg", "kerrville", "bastrop",
                "college station", "beaumont", "laredo", "brownsville", "mcallen", "abilene", "san angelo", "wichita falls",
                "killeen", "gruene", "boerne", "lockhart", "salado", "marfa", "port aransas", "south padre")


def avoid_words_for(text: str) -> tuple[str, ...]:
    """Place names a search-engine photo must not carry for this story (every city the story itself does not mention)."""
    low = (text or "").lower()
    return tuple(p for p in OTHER_PLACES if p not in low)
