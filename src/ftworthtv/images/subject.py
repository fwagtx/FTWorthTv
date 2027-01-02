"""The photo must show what the post is about.

A photo that merely rhymes with the story (an exchange building for a company's IPO, a downtown street for a list of
festivals, a chapel for a football game) is wrong, and readers notice at once. This module decides, from the headline,
what a photo would have to depict, and the pipeline obeys it three times: when the photo is chosen, when the card is
written to disk (the subject is saved next to the image), and right before publishing, when the saved subject is checked
against the headline again and the post is held if it does not fit.

The rule: if the headline names a specific subject (a team, a company, a school district, a person, a venue), the photo
must be of that subject or of its home ground; a generic beat photo (a skyline, a school bus, an exchange) is allowed only
for an institution it genuinely depicts (buses for a school district) or for a story with no named subject at all. When
nothing verified exists, the card goes out with no photo rather than the wrong one.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .library import (FORT_WORTH_ONLY, OTHER_CITIES, SCHOOL_TOPICS, SPORTS_VARIANTS, TOPIC_RULES, gathering_title, names_school,
                      phrase_in, topic_excluded, venue_fits)

# topics that depict one specific subject; everything else in TOPIC_RULES is a beat (police, storm, highway, skyline ...)
ENTITY_TOPICS = {
    "dickies-arena", "will-rogers", "att-stadium", "globe-life-field", "stars-ice", "aac", "toyota-stadium", "texas-motor-speedway",
    "tcu-football", "tcu", "uta", "nrg-stadium", "daikin-park", "toyota-center", "frost-bank-center", "ut-austin", "texas-am",
    "texas-tech", "baylor", "smu", "unt", "keller-isd", "northwest-isd", "transit", "courthouse", "sundance-square", "stockyards",
    "kimbell", "modern", "bass-hall", "zoo", "botanic-garden", "water-gardens", "convention-center", "dfw-airport", "alliance",
    "trinity-river", "heb", "bucees", "whataburger", "capitol", "city-hall", "anthropic", "lottery", "mattie-parker",
    "greg-abbott", "gina-hinojosa",
}
# an institution named in the headline may be shown by the beat photo that depicts it
INSTITUTION_FALLBACK = {
    "isd": ["school-bus", "schools"], "school": ["school-bus", "schools"], "schools": ["school-bus", "schools"],
    "police": ["police"], "sheriff": ["police"], "fire": ["fire"], "council": ["city-hall"], "county": ["courthouse"],
    "court": ["courthouse"], "hospital": ["hospital"], "health": ["hospital"], "metro": ["transit"], "txdot": ["highway"],
    "ercot": ["power"], "oncor": ["power"],
    # consumer products: the category photo depicts the subject matter (a controller for a game, a phone for a handset)
    "xbox": ["gaming"], "playstation": ["gaming"], "ps5": ["gaming"], "nintendo": ["gaming"], "switch": ["gaming"], "steam": ["gaming"],
    "iphone": ["smartphone"], "galaxy": ["smartphone"], "pixel": ["smartphone"],
    "house": ["capitol"], "senate": ["capitol"], "legislature": ["capitol"], "lawmakers": ["capitol"],
    "netflix": ["streaming"], "hbo": ["streaming"], "disney+": ["streaming"], "hulu": ["streaming"],
}
ATTRIBUTION = ("says", "said", "tells", "told", "warns", "warned", "announces", "announced", "reports", "reported", "confirms",
               # Dec 18, render 988: "..., Gower Street Predicts" searched the analytics firm's name, a London street
               "predicts", "predicted", "forecasts", "estimates", "finds")
# "FW" and "FTW" are Fort Worth in a headline ("... in FW this weekend", render 721), never a subject to search for
PLACES = ("fort worth", "fw", "ftw", "tarrant county", "tarrant", "texas", "north texas", "dfw", "dallas-fort worth", "metroplex", "arlington",
          "keller", "southlake", "mansfield", "grand prairie", "burleson", "haslet", "north richland hills", "hurst", "euless",
          "bedford", "grapevine", "weatherford", "benbrook", "white settlement", "saginaw", "crowley", "azle", "colleyville",
          "watauga", "forest hill", "river oaks", "lake worth", "aledo", "roanoke", "trophy club", "westlake", "the colony", "denton county",
          # Dec 14, render 849 ("Cleburne" searched as a land sale's subject): Tarrant County's other towns are places too
          "haltom city", "richland hills", "kennedale", "everman", "pantego", "dalworthington gardens", "blue mound", "sansom park",
          "westworth village", "edgecliff village",
          # Dec 30, render 1458: CBS News Texas's "Family files wrongful death lawsuit against city of Rowlett, Dallas, police
          # detectives and DART ..." searched "Rowlett" as the lawsuit's subject and took a Commons portrait of a man of that
          # surname: the Dallas-side suburbs the filters already know (filters._NON_TARRANT_PLACES) are places too
          "rowlett", "allen", "mesquite", "richardson", "carrollton", "lewisville", "rockwall", "desoto", "duncanville",
          "cedar hill", "lancaster", "addison", "coppell", "flower mound", "little elm", "sachse", "farmers branch",
          "balch springs", "waxahachie", "forney", "glenn heights", "seagoville", "midlothian", "wylie", "royse city", "celina",
          "prosper", "murphy", "university park", "highland park", "decatur", "cleburne",
          # Dec 17, render 971: FOX 4's "Dallas could sell undeveloped Red Bird property meant for homeless housing" searched "Red
          # Bird" (the area of southern Dallas around the old Red Bird Mall) as its subject and found red birds-of-paradise: a
          # neighborhood is where a story happens, like a town, never what its photo shows
          "red bird", "redbird", "oak cliff", "pleasant grove", "deep ellum", "bishop arts", "lake highlands", "preston hollow",
          "west dallas", "south dallas", "southern dallas", "east dallas", "north dallas", "far north dallas", "northwest dallas",
          "lower greenville", "the cedars", "kessler park", "uptown dallas",
          "parker county", "johnson county", "dallas county", "u.s.", "america", "united states",
          "south central texas", "central texas", "north central texas", "hill country", "coastal bend", "rio grande valley", "east texas",
          "west texas", "south texas", "southeast texas", "panhandle", "texas panhandle", "gulf coast", "big bend", "permian basin",
          "brazos valley", "deep east texas", "the valley", "the metroplex",
          "arkansas", "oklahoma", "louisiana", "new mexico", "kansas", "missouri", "california", "florida", "georgia", "alabama",
          "tennessee", "mississippi", "colorado", "arizona", "nevada", "new york", "ohio", "michigan", "illinois", "utah", "oregon",
          "washington", "nebraska", "iowa", "kentucky", "carolina", "south carolina", "north carolina", "virginia", "indiana",
          "wisconsin", "minnesota", "pennsylvania", "maryland", "massachusetts", "hawaii", "alaska", "idaho", "montana", "wyoming",
          "dakota", "north dakota", "south dakota", "vermont", "maine", "connecticut", "delaware", "new jersey", "rhode island",
          "west virginia", "new hampshire", "mexico", "canada") + OTHER_CITIES
# capitalised words that start headlines without naming anything
STOP = {"out and about",   # Nov 26: the Arlington Report's "Out and About in Arlington:" column found "Alice out and about in Nairobi"
        # Dec 23, render 1205: the Fort Worth Report's "Former Fort Worth councilman Cary Moon arrested on second DWI charge"
        # planned its photo around "Former Fort Worth": the headline's capital opened the name. "Former" says what the subject
        # was; the subject is Cary Moon
        "former",
        # Dec 3, render 485: the Title Case "Be the Host with the Most this Holiday Season" searched "Holiday Season" and found a
        # U.S. Navy safety stand-down: a season is never a photo subject
        "holiday", "holidays", "holiday season", "the holiday season", "holiday seasons", "season", "festive season",
        "christmas season", "christmastime", "christmas time", "season of giving", "giving season", "winter season",
        # Dec 3, render 491: KXAN's "'OG' beauty YouTuber to be in Kyle" searched "YouTuber" and found a stranger holding his
        # Silver Play Button: a trade is never a photo subject, however its brand capitalises it
        "youtuber", "youtubers", "tiktoker", "tiktokers", "instagrammer", "instagrammers", "influencer", "influencers",
        "streamer", "streamers", "vlogger", "vloggers", "blogger", "bloggers", "podcaster", "podcasters", "creator", "creators",
        "content creator", "content creators",
        "defense", "energy", "health", "education", "technology", "security", "industry", "government", "business", "economy",
        "housing", "transportation", "infrastructure", "manufacturing", "innovation", "workforce",   # Nov 24: "national Defense industry"
        "no", "the", "a", "an", "in", "on", "at", "for", "with", "after", "before", "as", "and", "but", "or", "to", "from", "by",
        "of", "over", "under", "near", "amid", "despite", "here", "what", "when", "how", "why", "who", "this", "these", "those",
        "it", "its", "breaking", "developing", "update", "live", "watch", "video", "photos", "new", "one", "two", "three", "four",
        "five", "six", "ten", "several", "thousands", "hundreds", "dozens", "police", "city", "county", "state", "man", "woman",
        "teen", "boy", "girl", "family", "judge", "jury", "voters", "report", "study", "officials", "residents", "drivers",
        "cold", "warming", "heavy", "rain", "snow", "ice", "largest", "biggest", "first", "last", "local", "national", "week",
        "weekend", "today", "tonight", "tomorrow", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
        "january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
        "thanksgiving", "christmas", "nativity", "halloween", "good",   # Dec 10, render 721: "Experience the Nativity" names no file to find
        "morning", "happy", "big", "major", "massive", "more", "most", "less",
        "another", "some", "many", "our", "your", "their", "his", "her", "we", "you", "they", "is", "are", "was", "were", "will",
        "can", "could", "should", "would", "has", "have", "had", "not", "downtown", "weather", "traffic", "crime", "sports", "business", "news", "things", "best", "worst", "free", "crash",
        "fire", "shooting", "storm", "storms", "tornado", "hail", "flood", "freeze", "heat", "power", "outage", "gas", "home",
        "homes", "house", "school", "schools", "students", "teachers", "parents", "kids", "children", "people", "person",
        "suspect", "wanted", "arrest", "arrested", "deadly", "fatal", "injured", "dead", "killed", "democrats", "democrat",
        "republicans", "republican", "texans", "fort worthians", "residents", "voters", "lawmakers",
        "mon", "tue", "tues", "wed", "thu", "thur", "thurs", "fri", "sat", "sun", "jan", "feb", "mar", "apr", "jun", "jul", "aug",
        "sep", "sept", "oct", "nov", "dec", "pm", "am", "live"}
ACRONYM_STOP = {"og", "ipo", "ceo", "cfo", "gop", "tv", "us", "usa", "am", "pm", "ai", "isd", "nws", "dps", "fbi", "nfl", "nba", "mlb",
                "nhl", "mls", "ncaa", "pd", "id", "dna", "gta", "ps5", "hq", "atm", "gps", "tx", "i-30", "i-20", "i-35w", "i-820"}

_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9.&'’-]*")
# Dec 10, render 713: "... even with a 60-Slider limit" kept "Slider" as a name to search (after "Colony"), and a bare
# "Slider" finds red-eared slider turtles and camera rails. A word glued to a number ("60-Slider", "3-Pointer", "5-Star")
# counts things; it never names a subject
_COUNT_NOUN_RE = re.compile(r"(\b\d+[-–])([A-Z][a-z]+)\b")


@dataclass
class SubjectPlan:
    primary: str | None                     # the first named subject in the headline, if any
    entities: list[str] = field(default_factory=list)
    entity_topics: list[str] = field(default_factory=list)   # library topics that depict a named subject
    fallback_topics: list[str] = field(default_factory=list) # beat topics acceptable for an institution in the headline
    mode: str = "beat"                      # entity | institution | search | beat
    private: bool = False                   # the subject is a private person ('Uncle Mike'): no photo exists that we may use

    @property
    def search_names(self) -> list[str]:
        return [e for e in self.entities if not _is_place(e)]


def _clean(tok: str) -> str:
    return re.sub(r"(?:'s|’s|'|’)$", "", tok).strip(".,:;!?\"'’“”()")


# Dec 7, render 623: "... Plans for Future Campus in West Fort Worth" kept "West Fort Worth" as a name to search once the
# text's "James L. West" counted as a capital: a side of a big city is still the city, a place and never the subject. Only
# the big cities: "North Crowley", "South Grand Prairie" and "North Garland" are high schools (their teams are subjects)
_CITY_SIDE_RE = re.compile(r"^(?:far\s+)?(?:north|south|east|west|northeast|northwest|southeast|southwest)\s+"
                           r"(?:fort worth|dallas|arlington|austin|houston|san antonio|el paso)$")


def _is_place(entity: str) -> bool:
    low = re.sub(r"[-\s]+area$", "", entity.lower())       # "Fort Worth-area" is Fort Worth (Nov 30, render 395)
    return low in PLACES or low.endswith(" county") or bool(_CITY_SIDE_RE.match(low))


def _elsewhere(entity: str) -> bool:
    low = entity.lower()
    return any(c in low for c in OTHER_CITIES) and "fort worth" not in low


_KNOWN: set[str] = {p for phrases, topic in TOPIC_RULES if topic in ENTITY_TOPICS for p in phrases if p.strip()}
# Dec 10, render 716: ESPN's "Is Cowboys' defense worse since Pettine replaced Parker as playcaller?" drew Fort Worth Mayor Mattie
# Parker for the Cowboys' defensive coordinator, Christian Parker: "Parker" sat inside the library's "mattie parker", so it
# counted as a known subject, never took the full name the story gives (full_name) and reached her topic. A person's library
# topic is hers only by her whole name; a surname alone is anyone's
PERSON_TOPICS = {"mattie-parker", "greg-abbott", "gina-hinojosa"}
_KNOWN_PEOPLE: set[str] = {p.strip() for phrases, topic in TOPIC_RULES if topic in PERSON_TOPICS for p in phrases if p.strip()}


def _known_subject(low: str) -> bool:
    """'Cowboys ...' at the start of a headline names the team even when nothing else repeats it."""
    if low in GENERIC_PLACE_WORDS:
        return False                     # "Hall" alone is a surname, not Bass Hall or City Hall (Dec 1, render 444)
    return any(low == p.strip() or (len(low) > 3 and (p in low or (low in p and p.strip() not in _KNOWN_PEOPLE))) for p in _KNOWN)


def _capitalised(tok: str) -> bool:
    return bool(tok) and tok[0].isupper()


# capitalised adjectives of politics and place are never a photo subject: "some Congressional seats" found an unnamed
# congressman's official portrait for a story about Ted Cruz (Nov 22, render 108)
ADJECTIVES = {"congressional", "republican", "republicans", "democrat", "democrats", "democratic", "gop", "federal", "statewide",
              "legislative", "presidential", "gubernatorial", "conservative", "liberal", "progressive", "bipartisan", "partisan",
              "american", "midterm", "midterms", "election", "elections", "primary", "runoff", "senate", "senators", "lawmakers",
              # nationalities describe a subject, they never are one ("Molly Meldrum, Australian Music Broadcaster")
              "australian", "british", "canadian", "mexican", "english", "irish", "scottish", "welsh", "french", "german", "italian",
              "spanish", "japanese", "korean", "chinese", "indian", "russian", "ukrainian", "israeli", "brazilian", "european",
              # Nov 24: "U2 Sets North American Stops" searched "North American" and found a T-6 Texan airplane
              "north american", "south american", "latin american", "central american", "north", "south",
              # Nov 25: "... a growing wave of Hispanic wealth builders" searched "Hispanic" and found a map of Hispanic ancestry
              # in Florida: a community is described by these words, never pictured by them
              "hispanic", "hispanics", "latino", "latina", "latinos", "latinas", "latinx", "african american", "asian american",
              "mexican american", "native american", "indigenous", "immigrant", "immigrants",
              # Nov 25: "... blasts Northwest ISD over Islam lesson" searched "Islam" and drew a calligraphy ambigram of a man's
              # name; a faith is never pictured by a search for its name
              "islam", "islamic", "muslim", "muslims", "christianity", "christian", "christians", "judaism", "jewish", "jews",
              "catholic", "catholics", "catholicism", "hindu", "hinduism", "buddhist", "buddhism", "sikh", "religion", "faith"}
NATIONALITIES = {"hispanic", "latino", "latina", "australian", "british", "canadian", "mexican", "english", "irish", "scottish", "welsh", "french", "german", "italian",
                 "spanish", "japanese", "korean", "chinese", "indian", "russian", "ukrainian", "israeli", "brazilian", "european",
                 "american", "asian", "african", "swedish", "dutch", "greek", "polish", "cuban", "venezuelan", "colombian"}
# an agency's field is not a picture: Nov 25, the Texas Tribune's "Lavish European travel by Texas' ex-Juvenile Justice chief ..."
# searched "Juvenile Justice" (the Texas Juvenile Justice Department, shortened) and found a South Carolina lawyer's portrait, then
# a Chicago youth meeting on Flickr. A name made only of such words is a department's field, and a search finds strangers.
AGENCY_FIELD_WORDS = {"juvenile", "justice", "criminal", "public", "safety", "health", "human", "services", "mental", "family",
                      "families", "protective", "child", "children", "education", "transportation", "motor", "vehicles", "parks",
                      "wildlife", "emergency", "management", "housing", "workforce", "insurance", "agriculture", "environmental",
                      "quality", "water", "development", "licensing", "regulation", "corrections", "veterans", "affairs", "aging",
                      "disability", "youth", "labor", "commerce", "energy", "resources", "natural", "land", "homeland", "security",
                      "revenue", "finance", "works", "planning", "code", "compliance", "animal", "care", "control", "solid", "waste",
                      "neighborhood", "economic", "community", "information", "technology", "communications", "budget", "audit",
                      "ethics", "consumer", "protection", "behavioral", "welfare", "adult", "probation", "parole", "pardons",
                      "student", "special", "early", "childhood", "foster", "elder", "victim", "victims", "civil", "rights"}


# Dec 11, render 750: CBS News Texas's "Dallas Christmas display sparks First Amendment debate over new city permit ordinance"
# searched "First Amendment" and drew a museum's blue-and-white plate printed with the amendment's text (Commons, public domain)
# for a homeowner's Christmas lights: a right, a clause or the Constitution is what a dispute is about, never its picture. Its
# other name, "Dallas Christmas", was a city and a holiday describing the display, and would have found any Dallas tree
_LEGAL_CONCEPT_RE = re.compile(r"^(?:(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|"
                               r"thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|nineteenth|twentieth|"
                               r"twenty-?\w+|\d+(?:st|nd|rd|th))\s+amendment(?:\s+rights?)?|(?:u\.?s\.?\s+|texas\s+|state\s+)?constitution|"
                               r"bill of rights|due process|free speech|freedom of (?:speech|religion|the press|assembly)|"
                               r"equal protection|establishment clause|free exercise clause|miranda rights?|"
                               r"(?:civil|voting) rights act)$")
HOLIDAY_NAMES = {"christmas", "xmas", "thanksgiving", "halloween", "easter", "hanukkah", "chanukah", "kwanzaa", "holiday",
                 "holidays", "new year's", "new year’s"}


def agency_field(name: str) -> bool:
    """'Juvenile Justice', 'Public Safety', 'Health and Human Services': a department's field, never a picture subject."""
    words = re.findall(r"[a-z]+", (name or "").lower())
    content = [w for w in words if w not in ("and", "of", "the")]
    return bool(content) and all(w in AGENCY_FIELD_WORDS for w in content)


COMMON_NOUNS = {"theater", "theatre", "theaters", "performances", "performance", "market", "markets", "festival", "festivals", "concert",
                "concerts", "weekend", "holiday", "holidays", "parade", "show", "shows", "game", "games", "lights", "music", "food", "restaurant",
                "restaurants", "school", "schools", "police", "fire", "weather", "storm", "storms", "traffic", "shooting", "crash", "council",
                "city", "county", "court", "judge", "zoo", "park", "parks", "lake", "river", "airport", "stadium", "arena", "museum", "library",
                "church", "hospital", "bridge", "road", "highway", "street", "mall", "hotel", "bar", "club", "band", "team", "coach", "player",
                # Dec 9, render 685: "Children's Place to close all Fort Worth-area stores" searched "Place" and drew a map of "The
                # longest place names in Europe": a lone "Place" names nothing
                "place", "places",
                # Dec 20, render 1081: the Fort Worth Report's "More seating, new dishes: Piattello finds new home at The Shops at
                # Clearfork" searched "Shops" (the shopping center's name cut at "at") and drew "The Shops at Chestnut Hill October
                # 2026", a mall in Massachusetts: a lone "Shops" or "Stores" names no place
                "shop", "shops", "shoppes", "store", "stores", "outlets",
                "fans", "kids", "students", "teachers", "voters", "residents", "families", "workers", "update", "updates", "video", "photos",
                "watch", "live", "breaking", "exclusive", "report", "news", "forecast", "birthday", "b-day", "christmas", "thanksgiving",
                "college", "football", "basketball", "baseball", "softball", "soccer", "hockey", "volleyball", "grades", "week", "stats",
                "notes", "season", "playoffs", "conference", "championship", "box office", "franchise", "sequel", "trailer",
                # apps are where a crime happened, not what a photo can show (Nov 22: "...soliciting 15-year-old on Snapchat" drew Snap Spectacles)
                "snapchat", "instagram", "tiktok", "facebook", "youtube", "discord", "roblox", "whatsapp", "telegram", "reddit",
                "twitter", "kik", "grindr", "tinder", "app", "apps",
                # a record's words are not a picture: Nov 30, render 399, IGN's "GTA 6 Soundtrack the First Video Game Album Ever to
                # Hit Official Billboard Number 1" searched "Album" (the body's "GTA 6: The Album") and found mistletoe, Viscum album;
                # "Billboard" alone finds a roadside sign, never the chart
                "album", "albums", "soundtrack", "soundtracks", "billboard", "chart", "charts", "song", "songs", "single", "singles",
                "playlist",
                # the words an award or a cause uses for people are not a name: Dec 9, render 679, the Business Press's "2027
                # Business Press Advocates for Healthcare" searched "Advocates" and found Wikimedia volunteers in Manila
                "advocate", "advocates", "honoree", "honorees", "nominee", "nominees", "finalist", "finalists",
                # a court's words are not a name: Dec 19, render 1031, the Texas Tribune's "Lawsuit blaming Texas' abortion ban for
                # San Antonio woman's death can continue, judge rules" took its first word, "Lawsuit", as its named subject, and the
                # library's "lawsuit" reached the Tarrant County Courthouse for a Bexar County judge's ruling
                "lawsuit", "lawsuits", "verdict", "verdicts", "ruling", "rulings", "trial", "trials", "indictment", "indictments"}


# Dec 9, render 680: FOX 4's "North Texas family launches website to find kidney donor for 'Uncle Mike'" drew a Dallas skyline:
# the quoted name was cut from the headline like a work's title, nothing was left to name, and the beat filled in. A family's
# name for one of its own ('Uncle Mike', 'Grandma Rose', 'Baby Liam') is a private person: the story is about them, no picture
# of them exists that we may use (a namesake on Commons is somebody else), and no beat stands in for them
KINSHIP_WORDS = {"uncle", "aunt", "auntie", "grandma", "grandpa", "granny", "grandmother", "grandfather", "nana", "papa",
                 "mama", "baby", "cousin"}


_FAMILY_RE = re.compile(r"\b(?:family|families|nephew|niece|grandson|granddaughter|grandchildren|grandkids|relatives)\b", re.I)


def kin_name(phrase: str) -> bool:
    """'Uncle Mike', 'Grandma Rose', 'Baby Liam': a family's name for one of its own (never a chain: "Papa John's",
    "Uncle Julio's" are possessive)."""
    words = (phrase or "").strip().split()
    return (2 <= len(words) <= 3 and words[0].lower() in KINSHIP_WORDS and all(w[:1].isupper() for w in words)
            and not any(w.endswith(("'s", "’s", "'", "’")) for w in words))


def private_person(name: str, title: str) -> bool:
    """A family's name for one of its own, quoted in the headline or in a story about a family: a private person."""
    if not kin_name(name):
        return False
    quoted = {(a or b).strip() for a, b in _QUOTED_RE.findall(title or "")}
    return name in quoted or bool(_FAMILY_RE.search(title or ""))


ROLE_NOUNS = {"advocate", "advocates", "honoree", "honorees", "nominee", "nominees", "finalist", "finalists"}


# Dec 27, render 1335: KXAN's "World records broken in Texas during 2026" searched "Guinness World" (the lead's "Guinness World
# Records") and drew a framed Guinness certificate for a building in Vancouver: the record book's name is an honor, as a hall
# of fame is, and its pictures are other holders' certificates; the holder or the record's attempt is the picture
HONORS = ("hall of fame", "ring of fame", "walk of fame", "hall of honor", "ring of honor", "honor roll", "guinness world")
_DEATH_RE = re.compile(r"\b(dies|died|dead at|passes away|passed away|obituary|remembered|mourns?|funeral|memorial service)\b", re.I)
# a box-office story is a film's takings (render 1370): the film it names first is its subject, never a rival it beats or trails
_BOX_OFFICE_RE = re.compile(r"\bbox[- ]office\b", re.I)


def death_story(title: str) -> bool:
    """'Golf community mourns sudden loss of gifted teen': a death is about the one who died. Its picture is that person,
    found by the plan's own search for a name, or none: a beat or library stand-in (a stadium, a skyline, holiday lights)
    says nothing about who died (Dec 15, render 910: an aerial of Texas Stadium for a 17-year-old golfer from Plano)."""
    return bool(_DEATH_RE.search(title or ""))

# Dec 10, render 721: "'Mystery of Magi's Gold'" ended at "Magi's" (a curly apostrophe is the curly closing quote), and "Gold"
# was left to search: a ’ with a letter right after it is an apostrophe inside the title, never its end
_QUOTED_RE = re.compile(r"[‘“\"]((?:[^’”\"]|’(?=[^\W\d_])){3,80})[’”\"]|(?<![\w])'([^']{3,80})'(?![\w])")

# Dec 24, render 1234: The Hollywood Reporter's "‘Emily in Paris’ Stars Tease “Serious Closure” in Final Season" searched
# "Stars" (the feed's dek also listed "'Maxton Hall' Stars Break Down the Finale") and drew Commons' "Stars of the Year 2026,
# Hanover", two men holding a trailer-industry award. The word right after a work's quoted title that says who plays in it or
# made it ("'Maxton Hall' Stars", "'Yellowstone' Cast", "'Severance' Creator") is the work's people, never a name of its own;
# a name after it ("'Yellowstone' Star Kevin Costner") is still read. A hockey story keeps its team ("'Embarrassing' Stars")
_CAST_AFTER_WORK_RE = re.compile(r"([’”\"'])\s+(?:co-?)?(?:stars?|cast(?:mates)?|creators?|showrunners?)\b", re.I)
_HOCKEY_RE = re.compile(r"\b(?:nhl|hockey|goalie|goaltender|puck|power[- ]play|penalty kill|stanley cup)\b", re.I)


# names that begin with a number word, which the run builder would otherwise strip as "Two Fort Worth men" (Nov 22:
# "'Holiday in the Park' kicks off at Six Flags Over Texas" searched for "Flags Over Texas")
# adjectives and numbers that open names when they sit mid-headline ("at Big Bear's Smokehouse", "at First Baptist")
NAME_POSSESSIVES = {"children", "people"}     # "Children's Place", "People's Choice Awards" (render 685)
NAME_LEADERS = {"big", "six", "five", "four", "three", "two", "one", "ten", "first", "good", "happy", "new", "major", "best",
                "free", "last", "local", "national", "little", "grand", "great", "old"}
NUMBER_NAMES = ("six flags", "five guys", "four seasons", "three rivers", "one world", "two rivers", "seven seas", "ten mile",
                "one main", "first baptist", "first united", "first presbyterian", "first methodist")

# Title Case headlines (Variety, Deadline, IGN, team and city releases) capitalise every word, so a run of capitals is no
# longer a name: Nov 23, "Tyson Fury Reveals Schizophrenia Diagnosis in Netflix Documentary" read as one name, and the
# "Netflix" in it put a TV remote on a story about a boxer. The story text, written in sentence case, says which words are names.
_MINOR = {"a", "an", "the", "and", "or", "but", "nor", "of", "in", "on", "at", "to", "for", "by", "with", "from", "as", "vs",
          "vs.", "via", "per", "into", "onto", "off", "up", "out", "over", "is", "are", "be"}
# without story text, these words end a name in a Title Case headline
HEADLINE_VERBS = {
    # plural subjects' verbs (a team is plural): Nov 24, "Cardinals fire DC Rallis" read "Cardinals fire" as a fire department
    "fire", "hire", "name", "beat", "win", "lose", "trade", "waive", "promote", "acquire", "extend", "agree", "claim", "release",
    "reveals", "revealed", "confirms", "confirmed", "announces", "announced", "says", "said", "talks", "joins", "joined", "sign",
    "signs", "signed", "wins", "won", "dies", "died", "drops", "dropped", "releases", "released", "shares", "shared", "opens",
    "opened", "teases", "teased", "sets", "gets", "got", "lands", "landed", "makes", "takes", "leaves", "exits", "returns",
    "returned", "launches", "launched", "debuts", "debuted", "slams", "slammed", "responds", "addresses", "denies", "denied",
    "files", "filed", "sues", "sued", "settles", "settled", "celebrates", "honors", "honored", "unveils", "unveiled", "books",
    "booked", "cancels", "canceled", "cancelled", "renews", "renewed", "hires", "hired", "fires", "fired", "names", "named",
    "nominates", "nominated", "snubbed",
    "taps", "tapped", "picks", "picked", "plays", "played", "performs", "performed", "tops", "topped", "hits", "breaks",
    "explains", "details", "recalls", "remembers", "admits", "apologizes", "calls", "called", "criticizes", "defends", "praises",
    "thanks", "welcomes", "mourns", "pays", "gives", "wants", "plans", "hosts", "hosted", "headlines", "leads", "nabs", "scores",
    "scored", "earns", "earned", "receives", "received", "accepts", "rejects", "rejected", "splits", "marries", "weds", "falls",
    "fell", "beats", "defeats", "defeated", "loses", "lost", "edges", "routs", "clinches", "clinched", "advances", "approves",
    "approved", "votes", "voted", "passes", "passed", "delays", "delayed", "postpones", "postponed", "expands", "closes",
    "closed", "reopens", "reopened", "arrested", "charged", "sentenced", "indicted", "accused", "killed", "injured",
    "hospitalized", "plows", "slays", "soars", "surges", "sinks", "tumbles", "rises", "jumps", "climbs", "nears", "reaches",
    "eyes", "mulls", "weighs", "seeks", "faces", "inks", "extends", "agrees", "trades", "traded", "waives", "waived", "cuts",
    "activates", "promotes", "brings", "adds", "added", "enters", "retires", "retired", "resigns", "resigned", "sparks", "draws",
    "raises", "raised", "hikes", "hiked", "lowers", "lowered", "increases", "increased", "slashes", "slashed", "ends", "ended",
    "begins", "starts", "started", "unveil", "reveal", "announce", "confirm", "set", "gets", "goes", "comes", "becomes",
    "has", "have", "had", "was", "were", "will", "could", "would", "may", "might", "can", "should", "his", "her", "their", "its",
    "our", "your", "my", "he", "she", "they", "we", "you", "it", "this", "that", "these", "those", "after", "before", "amid",
    "despite", "during", "about", "against", "without", "than", "when", "why", "how", "what", "who"}


def _title_case(tokens: list[str]) -> bool:
    # the "th" left of "5th" is no word: Dec 7, render 614, Billboard's "Taylor Swift Nominated for a Golden Globe: Will the 5th
    # Time Be the Charm?" counted it as a lowercase word, so the headline was not read as Title Case, "Taylor Swift Nominated"
    # stayed one name, found nothing, and the search fell to "Golden Globe" and a yacht in the Golden Globe Race
    words = [t for t in tokens if t != "|" and len(_clean(t)) >= 2 and _clean(t).lower() not in _MINOR
             and not _ORDINAL_RE.match(_clean(t))]
    return len(words) >= 4 and sum(1 for t in words if _capitalised(t)) >= 0.9 * len(words)


def _known_spans(tokens: list[str]) -> set[int]:
    """Positions of tokens that spell a known place or library subject ("Utah", "Wichita Falls", "Dickies Arena"): those are
    names however the story text writes them."""
    lows = [_clean(t).lower() for t in tokens]
    known = set(PLACES) | {p.strip() for p in _KNOWN}
    keep: set[int] = set()
    for start in range(len(tokens)):
        for size in (4, 3, 2, 1):
            span = lows[start:start + size]
            if len(span) == size and "|" not in span and " ".join(span) in known:
                keep.update(range(start, start + size))
                break
    return keep


# Dec 7, render 623: the Fort Worth Business Press's "James L. West Center for Dementia Care Announces Preliminary Plans for
# Future Campus in West Fort Worth" searched "James L" and drew a portrait of Judge James L. Noel: the text's "James L. West
# Center" was read as a sentence ending at the initial, "West" opening the next one, so the lead's "in west Fort Worth" lowered
# "West" in the headline and cut the name in two. A capital after a middle initial (or "U.S.") is mid-sentence: the name runs on
_CAPITAL_WORD_RE = re.compile(r"\b([A-Z][A-Za-z0-9&'’.-]+)")
_INITIALS_END_RE = re.compile(r"(?:^|[\s(])(?:[A-Z]\.){1,3}\s$")


def _mid_capitals(text: str) -> set[str]:
    """The words the text capitalises mid-sentence (a name, not a sentence's first word), lowercased."""
    out: set[str] = set()
    for m in _CAPITAL_WORD_RE.finditer(text or ""):
        start = m.start(1)
        if start == 0:
            continue
        before = text[max(0, start - 10):start]
        if re.search(r"[.!?]\s$", before) and not _INITIALS_END_RE.search(before):
            continue                                   # a new sentence's first word says nothing about names
        out.add(_clean(m.group(1)).lower())
    return out


# Dec 16, render 932: Texas Monthly's "Texas’s Right-Wing Billionaire Bully Now Wants to Play Nice With Dems" searched "Now" and
# found a harbour tender named ONLY NOW at Rhodes: the text opens sentences with "Now, in the wake of ...", "No person ..." and
# "“Let’s see them deliver,”" and never writes those words in lowercase, so they counted as names. A word the text capitalises
# only to open a sentence is a name only when it could be one: an adverb, a conjunction, a pronoun or "let" never is (names
# that are also words, "Will", "May", "Hope", "Rich", stay out of this list)
_OPENERS = frozenset({
    "now", "then", "so", "yet", "still", "even", "also", "instead", "meanwhile", "however", "once", "soon", "later", "again",
    "already", "just", "only", "perhaps", "maybe", "indeed", "thus", "hence", "therefore", "otherwise", "nonetheless",
    "nevertheless", "furthermore", "moreover", "besides", "finally", "eventually", "ultimately", "currently", "recently",
    "previously", "earlier", "there", "too", "almost", "nearly", "rather", "really", "actually", "certainly", "clearly",
    "obviously", "apparently", "fortunately", "unfortunately", "sadly", "luckily", "hopefully", "overall", "together",
    "elsewhere", "afterward", "afterwards", "anyway", "likewise", "similarly", "specifically", "notably", "importantly",
    "additionally", "alternatively", "accordingly", "consequently", "subsequently", "initially", "originally", "typically",
    "usually", "generally", "often", "sometimes", "always", "never", "ever", "nor", "while", "since", "if", "though",
    "although", "because", "unless", "until", "whether", "whereas", "where", "which", "whose", "whom", "i", "me", "my",
    "mine", "us", "he", "him", "she", "them", "that", "someone", "everyone", "anyone", "nobody", "everybody", "somebody",
    "nothing", "everything", "something", "anything", "each", "every", "all", "both", "either", "neither", "none", "few",
    "much", "such", "other", "others", "any", "let", "yes", "oh", "please", "do", "does", "did", "might", "must", "yesterday",
    "no", "not", "the", "a", "an", "it", "its", "this", "these", "those", "here", "what", "when", "how", "why", "who", "we",
    "you", "they", "our", "your", "their", "his", "her"})


# the personal pronouns STOP leaves out: a sentence that opens with one names nobody (render 1495)
_OPENING_PRONOUNS = frozenset({"he", "she", "i", "him", "me"})
# lowercase abbreviations whose period ends no sentence
_LOWER_ABBREVIATIONS = frozenset({"vs", "etc", "approx", "est", "ft", "mi", "lb", "lbs", "oz", "no", "nos", "pt", "pts"})


def _ends_sentence(token: str) -> bool:
    """A headline word that ends a sentence with its period: a lowercase word, not an abbreviation ("vs.", "a.m.")."""
    word = token[:-1]
    return (token.endswith(".") and token[:1].islower() and len(word) >= 2 and "." not in word
            and word.lower() not in _LOWER_ABBREVIATIONS)


def _sentence_case(tokens: list[str], title: str, body: str) -> tuple[list[str], set[str]]:
    """A Title Case headline rewritten the way the story text writes it: words the text never capitalises are lowered, so
    they end a run. Acronyms, places and library subjects stay ("TCU Falls to Utah" -> "TCU", "Utah"). With no text to go
    by, a headline verb ends the name and what follows it is dropped: the object of a Title Case headline is more often
    "Schizophrenia Diagnosis" than a name. Returns the tokens and the words the text writes as names."""
    text = (body or "").replace(title or "", " ")           # a summary that repeats the headline proves nothing
    words = _TOKEN.findall(text)
    shouting = sum(1 for t in tokens if t != "|" and _clean(t).isupper()) >= 0.8 * max(1, sum(1 for t in tokens if t != "|"))
    known = _known_spans(tokens)
    out: list[str] = []
    if len(words) >= 8 and any(ch.isupper() for ch in text):    # a lowercased text says nothing about capitals
        caps, lower = set(), set()
        for w in words:
            (caps if w[0].isupper() else lower).add(_clean(w).lower())
        mid = _mid_capitals(text)
        proper = mid | {w for w in caps - lower if w not in _OPENERS}    # "Now, in the wake of ..." names nothing (render 932)
        for k, tok in enumerate(tokens):
            word = _clean(tok)
            keep = tok == "|" or not _capitalised(tok) or k in known or word.lower() in proper or (
                not shouting and len(word) >= 2 and word.isupper())
            out.append(tok if keep else tok.lower())
        return out, proper
    after_verb = False
    for k, tok in enumerate(tokens):
        low = _clean(tok).lower()
        if tok == "|":
            after_verb = False
            out.append(tok)
            continue
        verb = (low in HEADLINE_VERBS or low in _MINOR) and k not in known and k > 0 and tokens[k - 1] != "|"
        after_verb = after_verb or verb
        out.append(tok.lower() if (verb or after_verb) and k not in known else tok)
    return out, set()


# Residents, not a subject: Nov 24, "... jury duty scam targeting North Texans" searched for photos of "North Texans"
DEMONYM_RE = re.compile(r"^(?:(?:north|south|east|west|central|north central|northeast|northwest|southeast|southwest)\s+texans|"
                        r"fort worthians|dallasites|tarrant countians|arlingtonians|texas residents|north texas residents)$")


# a network a game or show airs on is not what the story is about (Nov 24: "Mavs enter NBA Cup matchup on NBC ..." searched "NBC")
BROADCASTERS = {"nbc", "espn", "espn2", "abc", "cbs", "fox", "fs1", "tnt", "tbs", "prime video", "amazon prime", "prime", "peacock",
                "netflix", "max", "hbo max", "bally sports", "nbc 5", "fox 4", "cbs 11", "cbs news texas", "wfaa", "kera", "nfl network",
                "nba tv", "mlb network", "big ten network", "sec network", "acc network", "youtube", "youtube tv", "apple tv",
                "paramount+", "the cw", "cw", "telemundo", "univision", "kxas", "kdfw", "ktvt", "nbcsn", "truTV".lower()}


# an ordinal inside a name ("Macy's 100th Thanksgiving Day Parade", "the 80th annual ...") keeps the run going: Nov 25, Billboard's
# parade postponement searched "Macy" and found the Herald Square store
_ORDINAL_RE = re.compile(r"^(?:\d{1,4}(?:st|nd|rd|th)|st|nd|rd|th)$")      # the tokenizer keeps only "th" of "100th"


# Nov 30, render 395: the Fort Worth Report's "Made in Tarrant: Fort Worth-area roofing company looks to build trust with clients"
# searched "Made" (the body's "Editor's note: Made in Tarrant is an occasional Q&A series ..." writes it capitalized mid-sentence)
# and found a hockey-player sculpture in Windsor, Ontario: a series' label names the column, never the story's subject
_SERIES_WORDS = r"(?:series|column|feature|segment|newsletter|podcast|q&a)"


def series_label(title: str, body: str) -> str | None:
    """The headline's leading "Label:" when the body says the label is a series or a column."""
    m = re.match(r"\s*([^:|]{3,40}):\s+\S", title or "")
    if not m:
        return None
    label = m.group(1).strip()
    said = re.search(re.escape(label) + r"\s+(?:is|are)\s+(?:an?\s+|the\s+|our\s+)?(?:[\w&'’-]+\s+){0,3}" + _SERIES_WORDS + r"\b",
                     body or "", re.I)
    return label if said else None


# Dec 14, render 861: CBS News Texas's "11 Days of Giving: How LifeLine for Families makes a difference in Grand Prairie" cut
# the nonprofit's name at "for", searched "LifeLine" alone and drew "Lifeline of human", a gnarled roadside tree in India. A
# name that runs on across "for" ("LifeLine for Families", "Habitat for Humanity", "Center for Transforming Lives") is one
# name when the story writes it the same way, capitals and all, and the photo search needs all of it
_DATE_WORDS = frozenset("""monday tuesday wednesday thursday friday saturday sunday today tonight tomorrow weekend january february
    march april may june july august september october november december""".split())


# Dec 14, render 862: Variety's "Andy Cohen and Anderson Cooper Officially Returning to CNN for 10th New Year’s Eve Special
# Together" searched "New Year Eve" (the holiday, its "’s" dropped) and drew "New year eve and foods for celebrations", a 2024
# home party table, held only because the cut name no longer matched the headline. A holiday's day ("New Year's Eve",
# "Christmas Eve", "Thanksgiving Day") says when something happens, never what to picture, and the pieces it leaves once its
# first word goes ("Year Eve", "Eve", "Day") are no names at all. Inside a longer name ("Macy's Thanksgiving Day Parade") it
# stays part of that name
_HOLIDAY_DAYS = sorted((tuple(p.split()) for p in (
    "new year's eve", "new year's day", "new years eve", "new years day", "new year's", "christmas eve", "christmas day",
    "xmas eve", "thanksgiving day", "thanksgiving eve", "valentine's day", "mother's day", "father's day", "memorial day",
    "labor day", "veterans day", "veterans' day", "independence day", "fourth of july", "black friday", "cyber monday",
    "giving tuesday", "small business saturday", "easter sunday", "good friday", "palm sunday", "st patrick's day",
    "saint patrick's day", "presidents day", "presidents' day", "president's day", "lunar new year", "chinese new year",
    "day of the dead", "election day")), key=len, reverse=True)


def _holiday_token(tok: str) -> str:
    return tok.lower().replace("’", "'").strip(".,:;!?\"“”()")


def _owned_day(tokens: list[str], i: int) -> bool:
    """True when the holiday's day at tokens[i] follows a possessive name, with or without an ordinal between ("Macy’s
    100th Thanksgiving Day parade"): that name's own event, searched whole as it was before (Nov 25). A place's day
    ("Fort Worth’s Fourth of July") is still only when."""
    j = i - 1
    if j >= 0 and _ORDINAL_RE.match(tokens[j]):
        j -= 1
    if j < 0 or tokens[j] == "|" or not _capitalised(tokens[j]) or not tokens[j].endswith(("'s", "’s")):
        return False
    k = j
    while k > 0 and tokens[k - 1] != "|" and _capitalised(tokens[k - 1]):
        k -= 1
    return not _is_place(" ".join(_clean(w) for w in tokens[k:j + 1]))


def _mask_holiday_days(tokens: list[str]) -> list[str]:
    """The headline's tokens with each holiday's day ("New Year's Eve", "Christmas Eve") made a break, unless a capitalised
    word runs on after it ("Veterans Day Parade": the parade's own name) or a possessive name owns it."""
    low = [_holiday_token(t) for t in tokens]
    out = list(tokens)
    i = 0
    while i < len(tokens):
        for days in _HOLIDAY_DAYS:
            n = len(days)
            if tuple(low[i:i + n]) == days and (i + n >= len(tokens) or tokens[i + n] == "|" or not _capitalised(tokens[i + n])) \
                    and not _owned_day(tokens, i):
                out[i:i + n] = ["|"] * n
                i += n
                break
        else:
            i += 1
    return out


def _for_name(run: list[str], tokens: list[str], j: int, body: str) -> bool:
    """True when tokens[j] is the "for" inside a name the story's text writes whole: "LifeLine for Families". A place before it
    ("Lubbock for Thanksgiving") is where something goes, a holiday or a day after it is when, a generic word left alone once
    the headline's capitalised common words go ("Health Center for Women": "Center for Women") is any town's center, and the
    word an award uses for its people ("Advocates for Healthcare") stays who they are (render 679)."""
    if not body or tokens[j].lower() != "for" or j + 1 >= len(tokens) or not _capitalised(tokens[j + 1]):
        return False
    after = _clean(tokens[j + 1]).lower()
    core = [_clean(w).lower() for w in run if _clean(w).lower() not in STOP]
    if (after in HOLIDAY_NAMES or after in _DATE_WORDS or _is_place(" ".join(_clean(w) for w in run))
            or not core or len(core) == 1 and core[0] in GENERIC_PLACE_WORDS or core[-1] in ROLE_NOUNS):
        return False
    phrase = " ".join([_clean(w) for w in run] + ["for", _clean(tokens[j + 1])])
    return bool(re.search(r"(?<![\w'’])" + re.escape(phrase) + r"(?![\w'’])", body))


def entities(title: str, body: str = "") -> list[str]:
    """Named subjects in a headline: runs of capitalised words, kept when they are more than one word, possessive, an
    acronym, or appear capitalised again mid-sentence in the body (so 'Largest enrollment drop' names nothing, while
    'Anthropic's IPO' and 'Northwest ISD' do). Places are returned too; callers decide what to do with them."""
    tokens: list[str] = []
    label = series_label(title, body)
    if label:
        title = (title or "").split(":", 1)[1]          # "Made in Tarrant: ..." is the column's name, not the subject
    headline = title or ""
    if not _HOCKEY_RE.search(f"{title or ''} {body or ''}"):
        title = _CAST_AFTER_WORK_RE.sub(r"\1 |", title or "")   # "'Emily in Paris' Stars": the show's cast (render 1234)
    quoted = [(a or b).strip() for a, b in _QUOTED_RE.findall(title or "") if len((a or b).strip().split()) >= 2]
    if quoted:                       # "'Hunger Games: Sunrise on the Reaping' Slays $120M": the work's title is one subject,
        title = _QUOTED_RE.sub(" | ", title or "")     # never its words (Nov 22: "Sunrise" found a sunrise over a mosque)
    title = _COUNT_NOUN_RE.sub(lambda m: m.group(1) + m.group(2).lower(), title or "")   # "60-Slider limit" names nothing
    # Dec 6, render 588: the Fort Worth Report's "How does this Eagle Mountain-Saginaw ISD volunteer do it all? Even her friends
    # don't know" searched "Even" and found Even Sapir, a village outside Jerusalem. A question or exclamation ends a sentence:
    # the word after it is capitalised for the new sentence, and a name never runs on across it ("Skubal to Mets? MLB ...").
    # The break is not a new segment, so a Title Case headline still reads as one (its verbs end names the same way)
    sentence_starts: set[int] = set()
    for segment in re.split(r"[,;:|()\[\]\u2013\u2014]|\s-\s", title or ""):   # "Dickies Arena, Sun, Nov 22" is three segments
        seg: list[str] = []
        for n, sentence in enumerate(re.split(r"[?!](?=\s)", segment)):
            words_in = _TOKEN.findall(sentence)
            if n and words_in and seg:
                sentence_starts.add(len(tokens) + len(seg))
            # Dec 31, render 1495: NBC 5's "Arlington mayor fined $1k by ethics commission. He says it's part of campaign
            # 'nastiness'" searched "He" and found a Commons portrait of a stranger whose name contains it: a period after a
            # lowercase word ends a sentence as a question mark does ("No. 3", "St. Louis", "Gov. Abbott", "7 p.m." and "vs."
            # keep theirs), and the next sentence's first word opens it
            sentence_starts.update(len(tokens) + len(seg) + k for k in range(1, len(words_in))
                                   if _ends_sentence(words_in[k - 1]) and words_in[k][:1].isupper())
            seg += words_in
        if seg:
            tokens += seg + ["|"]
    body_mid = _mid_capitals(body or "")
    # Dec 3, render 480: the Fort Worth Business Press's "2027 Advocates for Healthcare: Champions Making a Difference" searched
    # "Advocates" (the body's "Class of Advocates for Healthcare") and found Wikimania 2026 by Wiki Advocates Philippines. A
    # lone word the text also writes in lowercase ("the advocates who believe", "improving healthcare") is a common word in
    # a longer name, never a name of its own
    # (a text that is lowercased throughout says nothing about capitals: Story.text() lowercases the summary)
    cased = any(ch.isupper() for ch in (body or ""))
    body_lower = {_clean(w).lower() for w in _TOKEN.findall(body or "") if w[:1].islower()} if cased else set()
    if _title_case(tokens):
        tokens, proper = _sentence_case(tokens, headline, body)
        body_mid |= proper                    # "Netflix Raises Prices": a name the text writes as one may open the headline
    tokens = _mask_holiday_days(tokens)       # "New Year's Eve" is when, never a picture (render 862)
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # Dec 31, render 1480: "... in Super Bowl history? Let's rank the top 10" searched "Let" once the Super Bowl was no
        # subject: a sentence's "Let's" or "That's" is a contraction, never a name's possessive (names that are words stay
        # out of _OPENERS)
        if tok == "|" or not _capitalised(tok) or (i == 0 or tokens[i - 1] == "|" or i in sentence_starts) and (
                _clean(tok).lower() in STOP and not tok.endswith(("'s", "’s"))
                or tok.endswith(("'s", "’s")) and _clean(tok).lower() in _OPENERS
                or _clean(tok).lower() in _OPENING_PRONOUNS):     # "... commission. He says": nobody's name (render 1495)
            i += 1
            continue
        run = [tok]
        j = i + 1
        while j < len(tokens) and tokens[j] != "|" and j not in sentence_starts and (
                _capitalised(tokens[j]) or (tokens[j].lower() in ("of", "&", "and") or _ORDINAL_RE.match(tokens[j]))
                and j + 1 < len(tokens) and _capitalised(tokens[j + 1])
                or _for_name(run, tokens, j, body)):
            run.append(tokens[j])
            j += 1
        while run and run[-1].lower() in ("of", "&", "and", "for"):
            run.pop()
        if j < len(tokens) and j not in sentence_starts and tokens[j].lower() in INSTITUTION_FALLBACK:    # "Fort Worth police", "Tarrant County jail"
            run.append(tokens[j])
            j += 1
        if (j < len(tokens) and _clean(tokens[j]).lower() in ATTRIBUTION
                and (j + 1 >= len(tokens) or tokens[j + 1] == "|")):            # "..., Morath says": a source, not the subject;
            i = max(j, i + 1)                                                 # "Hailee Steinfeld confirms she's in" is the subject
            continue
        words = [_clean(w) for w in run]
        words = [w for w in words if w]
        seg_start = i == 0 or tokens[i - 1] == "|" or i in sentence_starts
        # Dec 9, render 685: CultureMap's "Children's Place to close all Fort Worth-area stores in nationwide exit" dropped
        # "Children's" as a common word and kept "Place" for the possessive it had lost, and the search found a map of "The
        # longest place names in Europe". "Children's" and "People's" before a capitalised word open the name itself
        # ("Children's Place", "Children's Health", "People's Choice Awards"), written as it is so the file title matches;
        # any other dropped possessive ("Sunday's Cowboys game", "Family's Fort Worth home") takes its 's with it
        owner = (len(run) > 1 and run[0].endswith(("'s", "’s")) and _clean(run[0]).lower() in NAME_POSSESSIVES
                 and _capitalised(run[1]) and _clean(run[0]) == (words[0] if words else ""))
        dropped_first = False
        if owner:
            words[0] = run[0].strip(".,:;!?\"“”()")
        elif (words and words[0].lower() in STOP and len(words) > 1 and not " ".join(words).lower().startswith(NUMBER_NAMES)
                and (seg_start or words[0].lower() not in NAME_LEADERS) and " ".join(words).lower() not in PLACES):
            # Dec 10, render 713: KVUE's "White Castle in The Colony, Texas, breaks all-time sales record" dropped the "The" of
            # The Colony, searched the bare "Colony" and drew a Mercury Colony Park station wagon. A place whose name starts
            # with "The" (The Colony, The Woodlands) keeps it, and stays a place: never a word to search on its own
            words = words[1:]                              # "Big crash on I-35W" -> no "Big"; "at Big Bear's Smokehouse" keeps it
            dropped_first = True
        words = [w for w in words if not _ORDINAL_RE.match(w)]    # "Macy's 100th Thanksgiving Day Parade" -> the parade, not "Macy"
        # Dec 16, render 940: the Fort Worth Business Press's "Worthington Bank to Relocate Downtown Fort Worth Headquarters to
        # City Center" dropped "City" as a common word, kept "Center" because the text writes "City Center Tower One", and the
        # search for any "center" drew a concrete hall with a glass front beside a red-and-white lattice tower, nowhere in Fort
        # Worth, for the bank's new downtown home. A building's generic word left alone once the capitalised common word before
        # it goes ("City Center", "City Hall closes early", "New Park") is any town's center, hall or park: no subject on its own
        after_common = dropped_first or (i > 0 and tokens[i - 1] != "|" and _capitalised(tokens[i - 1])
                                         and _clean(tokens[i - 1]).lower() in STOP)
        if after_common and len(words) == 1 and words[0].lower() in GENERIC_PLACE_WORDS:
            i = max(j, i + 1)
            continue
        if len(words) == 1 and words[0].islower() and words[0] in INSTITUTION_FALLBACK:
            # Dec 2, render 472: "No. 2 metro" left "metro" once the number went, and the photo search found Stockholm's Stadion
            # metro station for CultureMap's DFW apartments story: an institution word with no name before it is not a subject
            i = max(j, i + 1)
            continue
        phrase = " ".join(words)
        low = phrase.lower()
        possessive = any(w.endswith(("'s", "’s")) for w in (run[1:] if dropped_first else run))
        # an acronym is short (TCU, NASA, ERCOT): Nov 25, "RAINWATER" (a novel's title in capitals) was searched and would find rain
        acronym = len(words) == 1 and words[0].isupper() and 2 <= len(words[0]) <= 5 and low not in ACRONYM_STOP
        if re.match(r"^(prop|proposition|measure|amendment|item|district|precinct|zone|lot|phase|section)\b\.? ?[a-z0-9]{0,4}$", low):
            i = max(j, i + 1)                              # "Prop J", "District 61", "Phase 2": a label, never a picture subject
            continue
        if _LEGAL_CONCEPT_RE.match(low):
            i = max(j, i + 1)                              # "First Amendment debate": what the dispute is about (render 750)
            continue
        if len(words) > 1 and words[-1].lower() in HOLIDAY_NAMES and _is_place(" ".join(words[:-1])) and not _known_subject(low):
            i = max(j, i + 1)                              # "Dallas Christmas display": a place and a holiday describe the
            continue                                       # display; neither is its picture (render 750)
        if len(low.replace(" ", "")) < 2:
            i = max(j, i + 1)                              # "Indiana gets 'D'": a letter grade is never a subject
            continue
        if any(h in low for h in HONORS):
            i = max(j, i + 1)                              # "Hall of Fame broadcaster Tom Jackson": an honor, not a subject (Nov 22:
            continue                                       # "Hall of Fame" found another man at a hall of fame induction)
        if ("|" not in tokens[:i] and len(words) == 1 and not acronym and j < len(tokens) and tokens[j] == "|"
                and ":" in (headline or "") and phrase.lower() in (headline or "").split(":", 1)[0].lower()
                and len((headline or "").split(":", 1)[0].split()) <= 3):
            i = max(j, i + 1)                              # "The Dish: Acquolina brings ...": a column's name before the colon
            continue                                       # (Nov 25: "Dish" found a British Museum enamel dish)
        if seg_start and len(words) == 2 and words[1].lower() in NATIONALITIES:
            i = max(j, i + 1)                              # "Lavish European travel by ...": capitalized for the sentence, then
            continue                                       # a nationality describing the travel; neither names anything
        if len(words) == 1 and words[0].isupper() and len(words[0]) > 5:
            i = max(j, i + 1)                              # "RAINWATER": a work's title in capitals, never a picture search
            continue
        if len(words) > 1 and words[-1].lower() in ROLE_NOUNS:
            i = max(j, i + 1)                              # "Press Advocates", "Healthcare Honorees": who a group is, not a name
            continue                                       # (Dec 9, render 679)
        if low in BROADCASTERS and i > 0 and tokens[i - 1].lower() in ("on", "via"):
            i = max(j, i + 1)                              # "Mavs enter NBA Cup matchup on NBC": where it airs, never the picture
            continue
        keep = bool(words) and low not in STOP and low not in ACRONYM_STOP and low not in COMMON_NOUNS and low not in ADJECTIVES and not DEMONYM_RE.match(low) and (
            len(words) > 1 or possessive or acronym or low in body_mid or _known_subject(low) or not seg_start and low not in STOP) and not (
            len(words) == 1 and not possessive and not acronym and low in body_lower and not _known_subject(low)) and not (
            # Dec 3, render 482: the Business Press's all-caps "... HEADLINED BY COUNTRY MUSIC STAR GAVIN ADCOCK" searched "country
            # music" (the release's Title Case dek says "Country Music Lineup") and found a Minnesota theatre: a phrase the text
            # also writes in lowercase ("a blend of country music") is a common phrase, not a name
            cased and len(words) > 1 and not possessive and not _known_subject(low)
            and re.search(r"(?<![A-Za-z])" + re.escape(low) + r"(?![A-Za-z])", body or ""))
        # a lone capitalised word that opens a segment ("Made in Tarrant: Gobble up barbecue ...") is capitalised for the
        # colon, not because it names anything (Nov 22: "Gobble" was searched for a barbecue restaurant story)
        if keep and phrase not in out:
            out.append(phrase)
        i = max(j, i + 1)
    out += [q for q in quoted if kin_name(q) and q not in out]   # 'Uncle Mike' in quotes is a person, not a title (render 680)
    return out


# the generic word in a building's name ("Bass Performance Hall", "Dickies Arena") is no subject on its own: a surname "Hall"
# or "Park" in a headline is a person
GENERIC_PLACE_WORDS = {"hall", "center", "centre", "arena", "stadium", "park", "field", "theater", "theatre", "museum", "garden",
                       "gardens", "square", "tower", "plaza", "house", "club", "church", "school", "college", "university",
                       "library", "gallery", "zoo", "coliseum", "pavilion", "ballpark", "dome", "court", "street", "avenue", "lake",
                       "metro"}   # Dec 2, render 471: "No. 2 metro" (a metropolitan area) drew Trinity Metro's TEXRail station


def entity_topics_for(names: list[str], category: str, title: str | None = None, body: str = "") -> list[str]:
    """Library topics that depict the named subjects, specific sports grounds first for sports stories.
    A team's name reaches its stadium only for a game there (library.venue_fits): Nov 21, "Dallas Cowboys mark 30 years
    of giving back with Salvation Army" (meals served in Dallas and Fort Worth) drew AT&T Stadium during a Wisconsin bowl game."""
    out: list[str] = []
    for name in names:
        low = " " + name.lower() + " "
        nickname = low.strip() in TEAM_FULL_NAMES      # "Mavericks" alone is not "uta mavericks": only a phrase inside the name counts
        # Dec 10, render 721: "FW" (Fort Worth, in "'Mystery of Magi's Gold' in FW this weekend") sat inside "d/fw airport":
        # a slash joins letters into one word, so "D/FW" is no place for "FW"
        whole = re.compile(r"(?<![\w&/])" + re.escape(low.strip()) + r"(?![\w&/])") if low.strip() else None
        generic = low.strip() in GENERIC_PLACE_WORDS     # Dec 1, render 444: "Hall" (a TCU freshman) drew Bass Performance Hall
        for phrases, topic in TOPIC_RULES:
            # a name inside a longer phrase counts only as whole words: "D" (a letter grade) sits inside "dickies arena"
            # and a phrase inside the name counts only as words too: Dec 4, render 509, CBS News Texas's "Texas Education
            # Freedom Account program opens applications ..." drew UNT's Crumley Hall in Denton, because "unt " sits inside
            # "account " (and inside "Hunt County" or "Mount Vernon")
            # a person's topic needs the person's whole name inside the name: "Parker" alone is not Mattie Parker (render 716)
            if topic not in ENTITY_TOPICS or not any(p.strip() and (phrase_in(p, low) or (not nickname and not generic and topic not in PERSON_TOPICS
                                                                                      and whole and whole.search(p)))
                                                     for p in phrases):
                continue
            if _elsewhere(name) and topic in FORT_WORTH_ONLY:        # Dallas City Hall is not Fort Worth City Hall
                continue
            if title is not None and not venue_fits(topic, f"{title} {body}", title):
                continue
            if topic_excluded(topic, f"{name} {title or ''} {body}"):
                continue                                   # "Baylor University Medical Center" is a Dallas hospital, not the Waco campus
            if topic in SCHOOL_TOPICS and gathering_title(title):
                continue                                   # Dec 8, render 652: a district's school is no picture of its conference
            variant = SPORTS_VARIANTS.get(topic) if category == "sports" else None
            if variant and variant not in out and (title is None or venue_fits(variant, f"{title} {body}", title)):
                out.append(variant)        # Nov 24: "A wave of emotions for TCU after Dykes firing" drew an empty 2017 stadium
            if topic not in out and not variant:
                out.append(topic)          # Dec 6, render 595: a sports story never falls back to the campus (UNT's Avenue C
                                           # dorms for "UNT will face Buffalo in the 2026 Frisco Football Classic")
    return out


# (Dec 25, render 1285: the headline's "Gov. Abbott" and "Sen. Cruz" reach here as "Gov Abbott" and "Sen Cruz", the entity
# reader having dropped their periods, so the period is optional; "Dr" without one stays a brand, Dr Pepper)
_TITLED_RE = re.compile(r"^(?:U\.?S\.? |Texas )?(?:Sen\.?|Senator|Rep\.?|Representative|Lt\.? Gov\.?|Gov\.?|Governor|Mayor|President|Judge|"
                        r"Commissioner|Councilmember|Councilwoman|Councilman|Chief|Coach|Dr\.|Sheriff|Superintendent|Pastor|Officer)\s+"
                        r"([A-Z][\w'’-]+)$")


# Dec 25, render 1285: NBC 5's "Gov. Greg Abbott grants Christmas pardons to four Texans" searched "Gov Greg Abbott" (and
# "commons:Gov Greg Abbott 2025") all evening, and a file must carry the searched name: Commons names its files "Greg Abbott
# 2023", never "Gov Greg Abbott", so the governor's story waited for a picture that no search could verify. The same held for
# "Fort Worth Mayor Mattie Parker", "Tarrant County Judge Tim O'Hare", "Attorney General Ken Paxton" and "Police Chief Eddie
# Garcia". An office before a full name is the job, never part of the name: the person is searched by name. Only when what
# comes before the office is a place or another word of the office ("Texas", "Lt.", "Former", "Police") and what follows is a
# first name and a surname; "Dr" stays (Dr Pepper), and "Cowboys Coach ..." keeps its team
_OFFICE_RE = re.compile(r"\b(?:Lt Gov|Lt\. Gov|Lieutenant Governor|Attorney General|District Attorney|Secretary of State|"
                        r"Mayor Pro Tem|Council Member|Chief Justice|Gov|Governor|Sen|Senator|Rep|Representative|Mayor|"
                        r"President|Judge|Commissioner|Councilmember|Councilwoman|Councilman|Chief|Coach|Sheriff|Superintendent|"
                        r"Pastor|Officer|Speaker|Comptroller|Trustee|Constable)\.?\s+")
_OFFICE_MODIFIERS = {"u.s", "u.s.", "us", "texas", "state", "former", "acting", "interim", "lt", "lt.", "lieutenant", "police",
                     "fire", "head", "county", "house", "land", "agriculture", "criminal", "city", "deputy", "assistant", "vice",
                     "chief", "then", "outgoing", "incoming", "newly", "elected"}


_NOT_NAME_WORDS = {"turnpike", "tollway", "parkway", "freeway", "highway", "expressway", "boulevard", "road", "street", "avenue",
                   "drive", "lane", "bridge", "trail", "outlet", "outlets", "award", "awards", "act", "bill", "law", "fund", "program",
                   "day", "week", "month", "cup", "bowl", "trophy", "classic", "series", "prize", "plan", "report", "rule", "rules"}


def drop_office(name: str) -> str:
    """'Texas Gov Greg Abbott' -> 'Greg Abbott'; 'Fort Worth Mayor Mattie Parker' -> 'Mattie Parker'; 'Dr Pepper', 'Chief Keef'
    and 'Cowboys Coach Brian Schottenheimer' as they are (render 1285)."""
    for m in reversed(list(_OFFICE_RE.finditer(name or ""))):
        rest = name[m.end():].strip()
        if not rest or not rest[:1].isupper() or not looks_like_person(rest) or _is_place(rest) or \
                any(w in COMMON_NOUNS or w in _NOT_NAME_WORDS for w in rest.lower().split()):
            continue                     # "Coach Outlet Store" is a shop, "President George Bush Turnpike" a road
        before = name[:m.start()].split()
        while before and before[-1].lower() in _OFFICE_MODIFIERS:
            before.pop()
        if not before or _is_place(" ".join(before)) or all(w.lower() in _OFFICE_MODIFIERS for w in before):
            return rest
        return name
    return name


def resolve_titled(name: str, body: str) -> str | None:
    """'Senator Cruz' -> 'Ted Cruz' from the story's own text; None when the text never gives the first name (a bare
    surname finds strangers, and no file is named 'Senator Cruz')."""
    m = _TITLED_RE.match(name.strip())
    if not m:
        return name
    surname = m.group(1)
    for first in re.findall(r"\b([A-Z][a-z]+(?: [A-Z]\.)?) " + re.escape(surname) + r"\b", body or ""):
        if not _TITLED_RE.match(f"{first} {surname}") and first.lower() not in STOP and first.lower() not in ADJECTIVES:
            return f"{first} {surname}"
    return None


# Dec 4, render 522: the Fort Worth Report's "Arlington residents ring in holiday spirit with tree lighting at Levitt Pavilion" was
# filed as weather for the "afternoon rain" that had dried up before the ceremony: a tree lighting is a light show
_LIGHT_SHOW_RE = re.compile(r"\b(?:christmas in the garden|light trail|lights? (?:show|display|festival|trail|walk|drive)|holiday lights|"
                            r"(?:christmas |holiday )?tree[- ]lightings?|lighting of the (?:christmas |holiday |city(?:'s|’s)? )?tree|"
                            r"christmas lights|light installations?|luminarias?|illuminat\w+|lantern festival|winter wonderland|"
                            r"parade of lights|trail of lights|festival of lights|zoo lights|gift of lights|enchant)\b", re.I)
LIGHT_WORDS = "light|lights|christmas|holiday|lantern|lanterns|luminaria|illumination|illuminations|night"


# Dec 2, render 471: the Fort Worth Report's "84-foot Christmas tree arrives in Sundance Square for Fort Worth festivities" (and its
# lighting with thousands in attendance) drew the plaza on a green spring day with no tree: a holiday tree's story takes a
# picture of a holiday tree, or none
_HOLIDAY_TREE_RE = re.compile(r"\b(?:christmas|holiday|community|xmas) tree\b|\btree[- ]lighting\b|\bmenorah lighting\b|"
                              r"\bnorway spruce\b", re.I)
HOLIDAY_TREE_WORDS = "christmas|xmas|tree|trees|holiday|holidays|lighting|ornament|ornaments|spruce|menorah|lights"


def holiday_tree(title: str) -> bool:
    return bool(_HOLIDAY_TREE_RE.search(title or ""))


# Dec 4, render 512: the Fort Worth Report's "Holiday happenings 'yule' look forward to across Fort Worth" (the Stockyards'
# Christmas parade, a Polar Express pajama party, markets, ice skating, light displays) found no holiday file on Commons and
# fell back to the downtown skyline in June green: a culture or events story about the season takes a picture of the season,
# or none. Holiday travel, shopping, closures or a toy drive keep the picture of their own subject.
_HOLIDAY_SEASON_RE = re.compile(r"\b(?:holiday|holidays|christmas|xmas|yule|yuletide|hanukkah|chanukah|kwanzaa)\b", re.I)
HOLIDAY_WORDS = ("christmas|xmas|holiday|holidays|santa|wreath|wreaths|ornament|ornaments|hanukkah|menorah|kwanzaa|yule|"
                 "carol|carols|nativity|reindeer|gingerbread|poinsettia|poinsettias")


# Dec 7, render 622: the City of Fort Worth's "Fort Worth has a sleigh full of hearty holiday traditions" (Leonard's Toyland,
# the community Christmas tree in Burnett Park, a turkey from Amon) was filed as community and drew the downtown skyline: a
# community story whose subject is the season itself (its traditions, festivities, celebrations) takes the season's picture or
# none. Christmas magic brought to a couple or to families is about those people, and a season's picture would stand in for them
_SEASON_SUBJECT_RE = re.compile(r"\b(?:holiday|holidays|christmas|xmas|yule|yuletide|hanukkah|chanukah|kwanzaa)\s+(?:traditions?|"
                                r"festivities|celebrations?|happenings|memories|nostalgia|history)\b|"
                                r"\b(?:traditions?|festivities|celebrations?|memories)\s+of\s+(?:the\s+)?(?:holidays?|christmas|"
                                r"hanukkah|kwanzaa|yuletide)\b", re.I)
_SEASON_PEOPLE_RE = re.compile(r"\b(?:couples?|patients?|famil(?:y|ies)|kids|children|students|veterans|seniors|residents|"
                               r"neighbors|troops|soldiers|foster|orphans?|survivors?|victims?|homeless)\b", re.I)


def holiday_season(title: str, category: str = "") -> bool:
    if category in ("culture", "events"):
        return bool(_HOLIDAY_SEASON_RE.search(title or ""))
    return (category in ("community", "other") and bool(_SEASON_SUBJECT_RE.search(title or ""))
            and not _SEASON_PEOPLE_RE.search(title or ""))


def light_show(title: str) -> bool:
    """'Christmas in the Garden returns to Fort Worth Botanic Garden': a holiday light show is seen at night; a daytime
    photo of the venue is a stand-in (Nov 23)."""
    return bool(_LIGHT_SHOW_RE.search(title or ""))


# Dec 9, render 702: CultureMap's "Best Fort Worth-area neighborhoods and homes for 2026 Christmas lights" (front yards and
# rooftops) drew the library's only Christmas file, a giant lit gift box in a square in Warsaw: lights on homes take a
# picture of a house or a street of houses in lights, or none
_HOME_WORDS = (r"(?:homes?|homeowners?|houses?|neighborhoods?|neighbourhoods?|yards?|porch(?:es)?|rooftops?|subdivisions?|"
               r"residential|residences?|cul-de-sacs?)")
_HOLIDAY_LIGHTS = r"(?:christmas|holiday|xmas|festive)\s+(?:lights?|light displays?|lighting|displays?|decorations?)"
_HOME_LIGHTS_RE = re.compile(rf"\b{_HOLIDAY_LIGHTS}\b[^.]{{0,60}}?\b{_HOME_WORDS}\b|\b{_HOME_WORDS}\b[^.]{{0,60}}?\b{_HOLIDAY_LIGHTS}\b",
                             re.I)
_NOT_HOMES_RE = re.compile(r"\b(?:white|opera|state|texas|u\.s\.|haunted|open) house\b|\bhouse of\b|\bstatehouse\b|"
                           r"\bhome ?(?:depot|goods)\b", re.I)
HOME_LIGHT_WORDS = ("house|houses|home|homes|yard|yards|front yard|porch|lawn|neighborhood|neighborhoods|neighbourhood|"
                    "residential|residence|suburban|rooftop|roof|cul de sac")
HOME_LIGHT_FILE_WORDS = "christmas|xmas|holiday|holidays|lights|lighting|lit|decorations|decorated|illuminated|illumination"
HOME_LIGHT_AVOID = ("white house", "opera house", "state house", "statehouse", "house of", "palace", "castle", "cathedral",
                    "church", "square", "plaza", "market", "mall", "store", "hotel", "museum", "zoo", "botanic")


def home_lights(title: str) -> bool:
    """'Best Fort Worth-area neighborhoods and homes for 2026 Christmas lights': holiday lights on houses, not a light show."""
    return bool(_HOME_LIGHTS_RE.search(_NOT_HOMES_RE.sub(" ", title or "")))


# Dec 9, render 702: NBC 5's "Walmart distribution center proposal raises concerns among Fort Worth neighbors" (a 164-acre
# rezoning in southwest Fort Worth) searched "Walmart" and drew "Walmart Spill Station", a cleanup cart in a store aisle: a
# company's distribution center, warehouse, data center or plant is that kind of building, never one of its stores
_FACILITY_KINDS = (
    (re.compile(r"\b(?:distribution|fulfil?lment|logistics|sortation|shipping) (?:centers?|centres?|hubs?|facilit(?:y|ies)|"
                r"warehouses?)\b|\bwarehouses?\b", re.I),
     "distribution|fulfillment|fulfilment|warehouse|warehouses|logistics|depot|dc"),
    (re.compile(r"\bdata cent(?:er|re)s?\b", re.I), "data center|data centre|datacenter|data centers|server|servers"),
    (re.compile(r"\b(?:manufacturing|assembly|production) (?:plants?|facilit(?:y|ies))\b|\bfactor(?:y|ies)\b|"
                r"\b(?:car|truck|chip|battery|steel) plants?\b", re.I),
     "plant|factory|factories|assembly|manufacturing|works"),
    # Dec 15, render 900: NBC 5's "Lockheed Martin signs one of largest office leases in US at former American Airlines HQ"
    # searched "Lockheed Martin" with nothing to say which picture, and drew three F-35s over an air show in Kraków: a company's
    # office lease or headquarters move is a building of the company's, never its products. Only words providers._FACILITY_RE
    # knows, so a campus in another state (Lockheed's Waterton campus in Colorado, render 895) is still caught there.
    (re.compile(r"\boffice (?:leases?|space|buildings?|towers?|parks?|campus(?:es)?)\b|\bcorporate (?:offices?|campus(?:es)?|"
                r"headquarters)\b|\b(?:headquarters|hq) (?:leases?|moves?|relocation|campus|building|tower)\b|"
                r"\b(?:new|future|relocat(?:es?|ed|ing)|moves?|moved|moving|lands?|landed|landing|opens?|opened|opening|builds?|"
                r"built|leases?|leased|leasing|buys?|bought|acquires?|acquired|purchases?|purchased) (?:[\w'’.&-]+ ){0,5}"
                r"(?:headquarters|hq)\b", re.I),
     "headquarters|hq|offices|office building|corporate office|campus|facility|facilities|plant"),
)


def facility_words(title: str) -> str:
    """The words a company's file must name when the headline is about one of its facilities, or ""."""
    for pat, words in _FACILITY_KINDS:
        if pat.search(title or ""):
            return words
    return ""


# Dec 17, render 974: the Business Press's "New Era Companies Announces Academy Sports + Outdoors Lease at Cleburne Station" (a store
# at Cleburne Station, a 52-acre mixed-use development) searched "Cleburne Station" and drew "Cleburne_Station.jpg", the town's Amtrak
# depot: a shopping center or a development named like a station, a depot or a junction is a retail site, and its file must show
# shops, a store or the site. A story about trains, a depot or a rail line keeps the station
_STATION_NAME_RE = re.compile(r"(?<!fire )(?<!police )(?<!radio )(?<!space )(?<!gas )(?<!power )(?<!service )(?<!weather )"
                              r"\b(?:station|depot|junction|crossing|yards?)$", re.I)   # a fire or police station is its own picture
_RETAIL_SITE_TITLE_RE = re.compile(r"\b(?:leases?|leased|leasing|tenants?|anchors?|stores?|retail\w*|shopping|shops|mixed-use|"
                                   r"developments?|developers?|outlets?|restaurants?)\b", re.I)
_RAIL_TITLE_RE = re.compile(r"\b(?:amtrak|trains?|rail\w*|railroad\w*|depot|commuter|passengers?|texrail|tre|platforms?|locomotives?|"
                            r"transit)\b", re.I)
RETAIL_SITE_WORDS = "shopping|shops|store|stores|retail|mall|plaza|development|construction|storefront|storefronts"


def retail_site_named_station(name: str, title: str) -> bool:
    """'... Lease at Cleburne Station': the shopping center, never the Amtrak depot it is named like (render 974)."""
    return bool(_STATION_NAME_RE.search((name or "").strip())) and bool(_RETAIL_SITE_TITLE_RE.search(title or "")) \
        and not _RAIL_TITLE_RE.search(title or "")


_HIGHER_COURT_RE = re.compile(r"\b(?:supreme|appeals?|appellate|federal|circuit|u\.s\.|criminal appeals)\b", re.I)


def _institution_words(name: str, title: str = "") -> list[str]:
    """The agency words in a name ("Fort Worth police", "Fort Worth Fire"). A lowercase "fire" is the verb: Nov 24, "Cardinals
    fire DC Rallis" read as a fire department and drew a Fort Worth Fire rescue truck."""
    words = name.replace("-", " ").split()
    # Dec 2, render 471: CultureMap's "DFW booms as No. 2 metro for most new apartments built in 2026" drew a TEXRail station
    # for "metro": a lowercase "metro" is a metropolitan area; only "Metro" in a name ("Trinity Metro") is the transit agency
    # Dec 4, render 522: Variety's "... Forges U.K. Alliance With Manchester's House of Dogstar" drew the Texas Capitol's rotunda
    # for "House": a house or a senate is the Legislature only as one ("Texas House", "the Senate", "House Speaker ...")
    return [w.lower() for w in words if w.lower() in INSTITUTION_FALLBACK and not (w in ("fire", "fires") and any(ch.isupper() for ch in name))
            and not (w == "metro") and not (w.lower() in ("house", "senate") and not legislative_chamber(name, title))]


def legislative_chamber(name: str, title: str = "") -> bool:
    """"Texas House", "the Senate", "House Speaker Dustin Burrows", "Republican-controlled Arlington House seats": the Legislature;
    "Manchester's House of Dogstar", "Benbrook house fire", "White House": not."""
    return bool(_LEGISLATIVE_CHAMBER_RE.match(name.strip()) or _CHAMBER_SEAT_RE.search(f"{name} {title}"))


_LEGISLATIVE_CHAMBER_RE = re.compile(r"^(?:(?:the|texas|state)\s+)?(?:house|senate)(?:\s+of\s+representatives)?(?:$|\s+(?:speaker|"
                                     r"committee|republicans|democrats|gop|district|bills?|leaders?|members?|majority|minority|"
                                     r"caucus|panel|votes?|passes|approves|lawmakers)\b)", re.I)
_CHAMBER_SEAT_RE = re.compile(r"\b(?:house|senate)\s+(?:seats?|districts?)\b", re.I)


def _strip_trailing_verb(name: str) -> str:
    words = name.split()
    while len(words) > 1 and words[-1].islower() and words[-1] in HEADLINE_VERBS:
        words = words[:-1]                       # "Cardinals fire" (DC Rallis) is the Cardinals
    return " ".join(words)


# Dec 5, render 565: WFAA's "Army veteran receives keys to new mortgage-free home in Weatherford" took the story's "Army Capt.
# Mark Little" for a first name and a surname, searched "Army Capt" and found Capt. Sanchez briefing a fitness challenge in
# Germany: a service branch is never a first name, and a rank or title cut short with a period is never a surname
SERVICE_BRANCHES = frozenset({"army", "navy", "marine", "marines", "airman", "guard", "military", "veteran", "veterans"})
RANK_ABBREVIATIONS = frozenset({"capt", "cpt", "sgt", "ssgt", "msgt", "sfc", "lt", "col", "gen", "maj", "pvt", "pfc", "cpl", "spc",
                                "adm", "cmdr", "cdr", "ens", "det", "ofc", "dr", "mr", "mrs", "ms", "st", "rev", "hon", "gov", "sen",
                                "rep", "jr", "sr"})


def full_name(name: str, body: str) -> str:
    """A bare surname in a headline ("Paxton") takes the full name the story itself gives ("Ken Paxton"): a surname alone
    finds relatives and namesakes (Angela Paxton, Bill Paxton)."""
    if len(name.split()) != 1 or not name[:1].isupper() or name.isupper() or _known_subject(name.lower()):
        return name
    if name.lower() in SERVICE_BRANCHES:
        return name                                   # "Army Capt. Mark Little": the Army is no one's first name (render 565)
    # (Dec 1, render 444: "Jessie-May Hall announced herself ..." gave "Hall" no first name: a hyphenated first name is one name)
    found = re.findall(r"\b([A-Z][a-z]+(?:-[A-Z][a-z]+)?(?: [A-Z]\.)?) " + re.escape(name) + r"\b", body or "")
    firsts = [f for f in found if f.lower() not in STOP and f.lower() not in ADJECTIVES and not _TITLED_RE.match(f"{f} {name}")
              and f.lower() not in RANK_ABBREVIATIONS and f.lower() not in SERVICE_BRANCHES
              and f.lower() not in ("attorney", "general", "gov", "governor", "sen", "senator", "rep", "mayor", "president", "judge",
                                    "coach", "chief", "commissioner", "sheriff", "officer", "deputy", "lt", "former", "acting")]
    if firsts:
        return f"{max(set(firsts), key=firsts.count)} {name}"
    # a bare first name takes the surname the story gives: Nov 25, "Sandra brown’s novel ..." searched "Sandra" and found two
    # strangers at Wikimania; the story says "author Sandra Brown"
    lasts = [l for l in re.findall(r"\b" + re.escape(name) + r" ([A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b", body or "")
             if looks_like_person(f"{name} {l}") and not _is_place(f"{name} {l}") and l.lower() not in RANK_ABBREVIATIONS]
    return f"{name} {max(set(lasts), key=lasts.count)}" if lasts and not _is_place(name) else name


# Dec 1, render 431: the Fort Worth Report's "Fort Worth ISD teen starts nonprofit collecting used shoes for people in need"
# drew a school bus at an Army post's school from the district's institution fallback: "Fort Worth ISD teen" is the teen,
# and the district is only where she studies
_PERSON_ROLES = (r"teens?|teenagers?|students?|seniors?|juniors?|sophomores?|freshm[ae]n|grads?|graduates?|"
                 r"alum(?:na|nae|nus|ni)?|valedictorian|teachers?|principals?|employees?|staffers?|volunteers?|nurses?|"
                 r"veterans?|"       # "Army veteran receives keys ...": the veteran, never the Army (render 565)
                 # Dec 27, render 1347: the Fort Worth Report's "Fort Worth ISD mom advocates for students, public education
                 # amid state takeover" (a 52 Faces of Community profile of a parent) took the district for its subject and
                 # drew the library's Dell City ISD school bus: a district's mom, dad or parent is a person, never the district
                 r"moms?|mothers?|dads?|fathers?|parents?|grandparents?|grandmothers?|grandfathers?")
_DESCRIBES_PERSON = r"(?:'s|’s)?\s+(?:" + _PERSON_ROLES + r")\b"
# Dec 28, render 1412: WFAA's "Historian from UT Arlington returned from Cuba days before strike" (a historian who has studied
# Cuba for 25 years, home from the island days before the U.S. airstrikes) took UT Arlington for its subject and drew the
# library's Trimble Hall: a historian, a professor or an expert named by the school they work at is the person, and the school
# only says who they are, as a district says who its teen is; "Historian from UT Arlington" and "teen from Fort Worth ISD" name
# their person the other way round. A scholar's own work there (a grant, a study, an award) is still the school's news: render
# 1191's "UT Arlington researcher awarded $1.05M to study childhood brain cancer" kept the campus
_SCHOLAR_ROLES = (r"historians?|professors?|scholars?|experts?|economists?|(?:political |social )?scientists?|researchers?|"
                  r"lecturers?|instructors?|faculty members?|anthropologists?|sociologists?|archaeologists?|psychologists?|"
                  r"linguists?")
_SCHOOL_WORK_RE = re.compile(r"\b(?:award(?:s|ed)?|grants?|funding|funded|fellowships?|stud(?:y|ies|ying)|research(?:es|ed|ing)?|"
                             r"labs?|laborator(?:y|ies)|develop(?:s|ed|ing)?|discover(?:s|ed|y|ies)?|invent(?:s|ed)?|patents?|"
                             r"publish(?:es|ed)?|wins?|won|honou?red|named|receiv(?:es|ed)|earn(?:s|ed)|recogni[sz]ed)\b", re.I)


# Jan 1, render 1514: NBC 5's "American Airlines to waive flight change fees for Timber Creek band after Rose Parade
# postponement" took Timber Creek for a subject and drew the library's Keller ISD photo, the front of Fossil Ridge High
# School: a school's band, choir, orchestra, drumline, drill team or cheer squad is its students, as a district's teen is a
# teen. Their own picture or none: neither a building of their district nor their city stands in for them
_SCHOOL_GROUPS = (r"(?:(?:high|middle)\s+school\s+)?(?:(?-i:[A-Z][a-z]+)\s+)?(?:marching\s+|jazz\s+|symphonic\s+|concert\s+|show\s+)?"
                  r"(?:bands?|band\s+(?:members?|students?|directors?)|choirs?|orchestras?|drum\s?lines?|drill\s+teams?|"
                  r"dance\s+teams?|color\s+guards?|cheerleaders?|cheer\s+(?:squads?|teams?)|mariachis?|robotics\s+teams?|"
                  r"debate\s+teams?|theat(?:er|re)\s+(?:troupes?|students?|departments?))")


def describes_person(name: str, title: str) -> bool:
    """'Fort Worth ISD teen', 'TCU student', 'JPS nurse', 'Historian from UT Arlington', 'Timber Creek band': the organization
    names who a person (or a school's group of students) is, not the subject. A scholar's grant, study or award at the school
    stays the school's news (render 1412)."""
    if not name:
        return False
    t, n = title or "", re.escape(name)
    if re.search(n + _DESCRIBES_PERSON, t, re.I) or re.search(r"\b(?:" + _PERSON_ROLES + r")\s+from\s+(?:the\s+)?" + n + r"\b", t, re.I):
        return True
    if re.search(n + r"(?:'s|’s)?\s+" + _SCHOOL_GROUPS + r"\b", t, re.I) and names_school(name):
        return True                                           # render 1514: a school's band is its students
    if _SCHOOL_WORK_RE.search(t):
        return False
    return bool(re.search(n + r"(?:'s|’s)?\s+(?:" + _SCHOLAR_ROLES + r")\b", t, re.I)
                or re.search(r"\b(?:" + _SCHOLAR_ROLES + r")\s+(?:from|at|with)\s+(?:the\s+)?" + n + r"\b", t, re.I))


_COUNTY_GOVERNMENT_RE = re.compile(r"\b(?:budget|deficits?|shortfall|tax rates?|property tax(?:es)?|commissioners?(?: court)?|"
                                   r"county judge|county administrator|redistricting|bond (?:election|package|proposal))\b", re.I)


def county_government(names: list[str], title: str) -> str | None:
    """'Tarrant County faces structural budget deficit': the county named as a government (its budget, judge or
    commissioners), not as the place something happened. Returns the county's name."""
    if not _COUNTY_GOVERNMENT_RE.search(title or ""):
        return None
    return next((n for n in names if re.search(r"\bcounty$", n, re.I)), None)


# Dec 16, render 922: KENS 5's "Bexar County screwworm cases put ranchers, pet owners on alert as Texas lawmakers call for urgent
# federal action" drew the Texas Capitol for "lawmakers": the news is the screwworm cases (the latest in a dog), and lawmakers who
# call for, urge, weigh or ask in a trailing "as ..." clause are the reaction to it (their letter went to Washington; the Capitol
# had no part in it). An institution named only in that clause is not what the picture must show; one that acts there
# ("as the City Council approves a rate hike") is the news and keeps its picture
_REACTION_VERBS = (r"call(?:s|ed|ing)?\s+(?:for|on)|urg(?:e|es|ed|ing)|weigh(?:s|ing)?|consider(?:s|ing)?|debat(?:e|es|ing)|"
                   r"push(?:es|ing)?\s+for|demand(?:s|ing)?|ask(?:s|ing)?|seek(?:s|ing)?|mull(?:s|ing)?|react(?:s|ing)?|"
                   r"respond(?:s|ing)?|press(?:es|ing)?|plead(?:s|ing)?|warn(?:s|ing)?|sound(?:s|ing)?\s+(?:the\s+)?alarm|"
                   r"rais(?:e|es|ing)\s+concerns?|scrambl(?:e|es|ing)|look(?:s|ing)?\s+for\s+answers")
_REACTION_CLAUSE_RE = re.compile(r"(?:,\s*|\s+)[Aa]s\s+(?:the\s+)?(?:[A-Z][\w.’'&-]*\s+){1,4}(?:[a-z][\w’'-]*\s+){0,2}?"
                                 r"(?:" + _REACTION_VERBS + r")\b")
_HEAD_WORD_RE = re.compile(r"\b[a-z][a-z’'-]{2,}\b")


def reaction_clause(title: str) -> str:
    """The trailing "as Texas lawmakers call for ..." of a headline whose own clause carries the news ("Bexar County
    screwworm cases put ranchers, pet owners on alert"), or "" (a headline in Title Case, or one with no news of its own
    before "as", keeps every name)."""
    m = _REACTION_CLAUSE_RE.search(title or "")
    if not m or len(_HEAD_WORD_RE.findall(title[:m.start()])) < 2:      # "Fort Worth ISD to close schools" has news of its own
        return ""
    return title[m.start():]


# Dec 16, render 925: Billboard's "Riley Green to Headline NHL Stadium Series Outdoor Game in Texas" (the country singer's set
# in the first intermission of the Stars' outdoor game at AT&T Stadium) drew the Stars' ice inside the American Airlines Center
# from "NHL": a performer booked for a game, a festival or a stage is the subject, and the event's league, team or venue is where
# the performer plays, not who. The performer's own topic or a search for the performer, never the event's picture. (A player
# is another matter: the team's arena at a home game stands in for Cooper Flagg's 33 points.)
_PERFORMER_BOOKED_RE = re.compile(r"^\s*(?:(?:is|was|will|to|set to|tapped to|picked to|chosen to|named to|announced to|confirmed to)\s+)?"
                                  r"(?:headline[sd]?|headlining|perform(?:s|ed|ing)?|sing(?:s|ing)?|sang|"
                                  r"(?:play(?:s|ed|ing)?|rock(?:s|ed|ing)?)\s+(?:the\s+)?(?:halftime|intermission|pregame|"
                                  r"post-?game|anthem)|"
                                  r"(?:to\s+)?(?:sing|perform)\s+(?:the\s+)?(?:national\s+)?anthem)\b", re.I)


def performer_booked(name: str, title: str) -> bool:
    """'Riley Green to Headline NHL Stadium Series Outdoor Game in Texas': the headline's first name is a performer booked
    for an event (to headline, perform, sing, play the halftime show)."""
    if not name or not title:
        return False
    i = title.find(name)
    if i < 0:                                      # a surname the story completed ("Green" -> "Riley Green")
        last = name.split()[-1]
        m = re.search(r"\b" + re.escape(last) + r"\b", title)
        if not m:
            return False
        i, name = m.start(), last
    return bool(_PERFORMER_BOOKED_RE.match(title[i + len(name):]))


def only_where(name: str, title: str, names: list[str]) -> bool:
    """Dec 20, render 1075: NBC 5's "Arlington's National Medal of Honor Museum accepts world's most beautiful museum award in
    Paris" found no picture of the museum, and the search went on to the next name: "Paris" drew the Grand Palais during the
    2024 Olympics. A name the headline gives only after "in", once it has named another subject or one of our places, is where
    something happened, never the picture ("... award in Paris", "Fort Worth company wins award in Las Vegas", "Stars fall to
    the Blues in St. Louis"). A subject the library knows ("Christmas in the Stockyards") or a venue keeps its place."""
    spelled = r"\.?\s+".join(re.escape(w) for w in name.split())      # the name drops the headline's periods ("St. Louis")
    hits = list(re.finditer(r"(?<![\w'’])" + spelled + r"(?![\w'’])", title or "", re.I))
    if not hits or _known_subject(name.lower()) or is_venue(name):
        return False
    if not all(re.search(r"\bin\s+(?:the\s+)?$", title[:m.start()], re.I) for m in hits):
        return False
    low = (title or "").lower()
    for other in names:
        if other == name or not other.split():
            continue
        m = re.search(r"(?<![\w'’])" + re.escape(other.split()[0].lower()) + r"(?![\w])", low)
        if m and m.start() < hits[0].start():
            return True
    return False


# Dec 23, render 1184: CBS News Texas's "After receiving a kidney from his son, North Texas man becomes Santa to give back the
# gift of joy" searched "Santa Claus" (the body's "dressing up as Santa Claus") and drew a store's saxophone-playing Santa
# figure from Commons: the story is the man in the suit, and a picture of any other Santa does not show him. A character
# a person plays (Santa, Mrs. Claus, the Grinch, the Easter Bunny) is never the picture: the person's own picture or none,
# as for a private person, and no beat either (the hospital he visits is not him). "Santa visits the Fort Worth Zoo" and
# "Photos with Santa return" keep their Santa
ROLE_NAMES = ("santa", "santa claus", "mrs. claus", "mrs claus", "st. nick", "saint nick", "father christmas", "grinch",
              "the grinch", "easter bunny", "the easter bunny", "krampus")
_ROLE_VERB_RE = (r"\b(?:becom(?:e|es|ing)|became|turn(?:s|ed|ing)?\s+into|transform(?:s|ed|ing)?\s+into|"
                 r"dress(?:es|ed|ing)?(?:\s+up)?\s+as|suit(?:s|ed|ing)?\s+up\s+as|play(?:s|ed|ing)?|portray(?:s|ed|ing)?|"
                 r"pos(?:e|es|ed|ing)\s+as|serv(?:e|es|ed|ing)\s+as|work(?:s|ed|ing)?\s+as|volunteer(?:s|ed|ing)?\s+as|"
                 r"appear(?:s|ed|ing)?\s+as)\s+(?:a\s+|the\s+)?")


def played_role(name: str, title: str, body: str = "") -> bool:
    """'North Texas man becomes Santa' (render 1184), 'dressing up as Santa Claus', 'plays the Grinch', 'a Santa impersonator':
    a character a person plays, never the story's picture."""
    low = re.sub(r"^the\s+", "", (name or "").lower().strip())
    if low not in ROLE_NAMES and f"the {low}" not in ROLE_NAMES:
        return False
    spelled = r"\.?\s+".join(re.escape(w.rstrip(".")) for w in low.split())
    text = f"{title or ''} {body or ''}"
    return bool(re.search(_ROLE_VERB_RE + spelled + r"\b", text, re.I)
                or re.search(r"\b" + spelled + r"\s+(?:impersonator|actor|performer|portrayer)s?\b", text, re.I))


def _plan_subject(title: str, body: str, category: str) -> SubjectPlan:
    found = entities(title, body)
    roles = [n for n in found if played_role(n, title, body)]
    if roles:
        found = [n for n in found if n not in roles]          # the man in the Santa suit, never Santa (render 1184)
        if not any(not _is_place(n) for n in found):
            return SubjectPlan(primary=None, entities=[], mode="search", private=True)   # his own picture or none
    kin = [n for n in found if private_person(n, title)]
    if kin and not any(n not in kin and not _is_place(n) for n in found):
        return SubjectPlan(primary=kin[0], entities=kin, mode="search", private=True)   # no beat, no search (render 680)
    names = [n for n in (resolve_titled(x, body) for x in found if x not in kin) if n]
    names = [full_name(drop_office(_strip_trailing_verb(n)), body) for n in names]   # "Gov Greg Abbott" is Greg Abbott (render 1285)
    names = [n for n in names if not any(h in n.lower() for h in HONORS)]   # "World" read in full is "Guinness World" (render 1335)
    subjects = [n for n in names if not _is_place(n)]
    if category != "sports":
        subjects = [n for n in subjects if not describes_person(n, title)]
        # Dec 28, render 1412: nor searched once the headline names something else: "Historian from UT Arlington returned from
        # Cuba" would have searched the campus after Cuba. A place stays, as places do (never searched: search_names)
        names = [n for n in names if _is_place(n) or not describes_person(n, title)]
    from .library import district_name, district_stands_in
    if district_stands_in(title):
        # Dec 22, render 1151: "Fort Worth Stockyards hotel adds new bar and patios in $10M renovation" took the district for
        # its subject and drew the library's Stockyards rider: a hotel, a store or a restaurant there is the story, and the
        # district only says where it stands (library.DISTRICT_TOPICS). Its own picture or none
        subjects = [n for n in subjects if not district_name(n)]
    reaction = reaction_clause(title)
    if reaction:
        head = title[: len(title) - len(reaction)].lower()
        subjects = [n for n in subjects if n.lower() in head or not _institution_words(n, title)]   # render 922
    if _DEATH_RE.search(title or "") and any(looks_like_person(n) for n in subjects):
        subjects = [n for n in subjects if looks_like_person(n)]   # a death is about the person: no team, venue or honor photo
    if subjects and looks_like_person(subjects[0]) and performer_booked(subjects[0], title):
        subjects = subjects[:1]                    # the performer, never the event's team, league or venue (render 925)
        # Dec 16, render 928: WFAA's "Riley Green to headline entertainment at 2027 NHL Stadium Series game at AT&T Stadium"
        # planned a search for Riley Green, found no picture of him, and the search went on to the next name: "NHL Stadium
        # Series" drew the 2019 Flyers-Penguins game in Philadelphia. The event and the venue are not searched either: the
        # performer's picture or none
        names = [n for n in names if n == subjects[0] or _is_place(n)]
    if subjects and _BOX_OFFICE_RE.search(title or ""):
        # Dec 27, render 1370: IGN's "Avengers: Doomsday Keeps Top Spot in Theaters at $1.5 Billion Total but Falls Behind
        # Spider-Man in Weekend 2 at the Box Office" found no picture of Doomsday and went on to "Spider-Man", the film it
        # trails, which drew a man in a Spider-Man suit at a protest scuffle outside Minneapolis City Hall. A box-office
        # story is the takings of the film it names first: a film it beats or trails is another film, never searched
        subjects = subjects[:1]
        names = [n for n in names if n == subjects[0] or _is_place(n)]
    topics = entity_topics_for(subjects, category, title, body)
    if light_show(title):
        topics = []                  # the garden by day is not the light trail (Nov 23: Christmas in the Garden, Oct 2019 arbors)
    plan = SubjectPlan(primary=subjects[0] if subjects else None, entities=names, entity_topics=topics)
    if topics:
        plan.mode = "entity"
        return plan
    if not subjects:
        county = county_government(names, title) if category == "politics" else None
        if county:
            # Dec 9, render 686: WFAA's "Tarrant County faces 'structural budget deficit' incoming County Judge says" drew
            # the downtown skyline from the Trinity as the beat: a county acting as a government (its budget, judge or
            # commissioners) is the institution, and its picture is the courthouse. The library's courthouse is Tarrant
            # County's, so another county's government has no stand-in at all
            plan.fallback_topics = list(INSTITUTION_FALLBACK["county"]) if county.lower().startswith("tarrant") else []
            plan.mode = "institution"
            return plan
        plan.mode = "beat"
        return plan
    fallback: list[str] = []
    pool = subjects
    if looks_like_person(subjects[0]) and not _institution_words(subjects[0], title):
        # a person's story: a platform or agency named later is where it happened, not who it is about (Nov 23: "Tyson Fury
        # reveals schizophrenia diagnosis in Netflix documentary" went out with a TV remote from the streaming topic)
        pool = []
    for name in pool:
        for word in _institution_words(name, title):
            if word == "court" and _HIGHER_COURT_RE.search(name):
                continue                   # Dec 3, render 479: the U.S. Supreme Court is not the Tarrant County Courthouse
            # Dec 1, render 430: KVUE's "Dallas County Sheriff signs controversial agreement with ICE" drew the Tarrant County
            # Courthouse: the library's courthouse, police cars and fire trucks are Fort Worth's, never another county's agency
            # Dec 8, render 652: "Arlington ISD welcoming educational leaders ... to educational leadership conference" drew a
            # school bus as the district's picture: the district's bus stands for the district, never for a gathering it hosts
            fallback += [t for t in INSTITUTION_FALLBACK[word] if t not in fallback and not (_elsewhere(name) and t in FORT_WORTH_ONLY)
                         and not (t in SCHOOL_TOPICS and gathering_title(title))]
    plan.fallback_topics = fallback
    plan.mode = "institution" if fallback else "search"
    return plan


WEATHER_KINDS = ("nws_alert", "nws_forecast")


def subject_fits(title: str, body: str, category: str, subject: str | None, kind: str = "",
                 moment_query: str = "") -> tuple[bool, str]:
    """The pre-publish check: the subject a photo was chosen for must still be what the headline is about. A calendar moment
    with photo words (moment_query: its own search phrase) is read the way the planner reads it (images.plan_image)."""
    if not subject:
        return False, "no subject was recorded for the photo"
    plan = plan_subject(title, body, category)
    moment_topics: list[str] = []
    if kind == "culture" and moment_query and plan.mode == "search":
        # Dec 31, render 1484: the calendar's "Happy New Year Fort Worth 🎆", planned since render 1482 as its own beat (the
        # library's fireworks, held to its photo words), was held at the queue by this check, which still read the greeting's
        # capitals as a named subject, "New Year Fort Worth": "a beat photo (fireworks) cannot stand in for 'New Year Fort
        # Worth'". The check reads the moment as the planner does: a beat that its own search phrase ("Fort Worth skyline
        # fireworks") or its text calls for, and no other
        from .library import topics_for
        for scope in ("local", "texas"):
            for text, head in ((moment_query, moment_query), (f"{title} {body}", title)):
                moment_topics += [t for t in topics_for(text.lower(), category, scope, title=head) if t not in moment_topics]
    if kind in WEATHER_KINDS or category == "weather" and plan.mode == "beat":
        plan.mode = "beat"                       # weather pictures follow the conditions (images/subject.py: weather_topics)
        low = subject.lower()
        _, _, topic = low.partition(":")
        named = {t for _, topics in WEATHER_TOPICS for t in topics}
        text = f"{title} {body}"
        if kind == "nws_forecast":
            text = period_weather(text)          # a day that turns to likely rain is shown as one (render 817)
        if low.startswith("beat:") and topic in named and weather_response(title):
            return False, (f"a {topic} photo cannot stand in for a shelter, a closure, a cancellation or crews getting "
                           "ready")                                                       # renders 870 and 930
        if low.startswith("beat:") and topic in named and topic not in weather_topics(text):
            return False, f"a {topic} photo does not show these conditions"   # Nov 23: a freeze drew the 2021 snowstorm
    low = subject.lower()
    kind, _, value = low.partition(":")
    if kind == "entity":
        def bare(text: str) -> str:              # Nov 24: "toys r us" against "Toys 'R' Us" held the post
            return re.sub(r"\s+", " ", re.sub(r"[\"'‘’“”]", "", text.lower())).strip()
        if not value:
            return False, "empty entity"
        # Nov 26: "Cowboys vs. Eagles: Thanksgiving game info ..." was held because the search had named the team in full
        # ("Dallas Cowboys"); the team's short name in the headline names the same team
        shorts = [k for k, full in TEAM_FULL_NAMES.items() if full.lower() == value]
        named = bare(value) in bare(title) or any(re.search(r"\b" + re.escape(k) + r"\b", bare(title)) for k in shorts)
        if not named and not shorts and looks_like_person(value) and bare(value) in bare(body):
            # Dec 5, render 566: "Buffett leaves long, billion-dollar legacy ..." was held although the search had named the man
            # the story names ("Warren Buffett, the Oracle of Omaha, died last week"): a surname in the headline names the
            # person whose full name the story itself gives (full_name), as a team's short name names the team
            named = bool(re.search(r"\b" + re.escape(bare(value).split()[-1]) + r"\b", bare(title)))
        return named, f"headline no longer names {value!r}"
    if kind == "topic":
        ok = value in plan.entity_topics or value in plan.fallback_topics
        if not ok and category in ("events", "culture"):
            from .library import STAGE_TOPICS, topics_for
            ok = value in STAGE_TOPICS and value in topics_for(f"{title} {body}".lower(), category, "local", title=title)
        return ok, "" if ok else f"topic {value!r} does not depict {plan.primary!r}"
    if kind == "beat" and moment_topics:
        ok = value in moment_topics
        return ok, "" if ok else f"a beat photo ({value}) is not one the moment calls for ({moment_query!r})"
    if kind == "beat":
        ok = plan.mode == "beat" or value in plan.fallback_topics
        if ok and value != "capitol":
            # Jan 1, render 1515: KXAN's "Texas bill could allow year-round fireworks sales" passed here with the library's
            # fireworks display: a Texas bill with no named person takes the Capitol (library.texas_bill_headline), never a
            # picture of what it would allow or ban
            from .library import texas_bill_headline
            if texas_bill_headline(title, body, category, "texas"):
                return False, f"a Texas bill takes the Capitol, never a picture of what it would allow or ban ({value})"
        if ok and value == "stock-market":
            # Jan 1, render 1525: WFAA's "DFW's best — and worst — stock market performances of 2026 revealed" passed here with
            # the Nasdaq tower in Times Square: New York's exchange tower stands for the market, never for a region's companies
            from .library import regional_stocks
            if regional_stocks(title):
                return False, "the Nasdaq tower in Times Square cannot stand in for a region's companies"
        if ok and value in ("school-bus", "schools"):
            # Dec 24, render 1230: NBC 5's car-surfing survivor home for Christmas passed here with the Dell City ISD school bus,
            # because any beat photo passed a story with no named subject. A school beat must be one the story still calls for
            # (library.topics_for: a headline about schools or education); either reading of its scope will do, as the picker
            # used one of them
            from .library import topics_for
            text = f"{title} {body}".lower()
            ok = any(value in topics_for(text, category, scope, title=title) for scope in ("local", "texas"))
            return ok, "" if ok else f"a school photo ({value}) needs a headline about schools or education"
        return ok, "" if ok else f"a beat photo ({value}) cannot stand in for {plan.primary!r}"
    if kind == "own":
        return True, ""
    return False, f"unknown subject record {subject!r}"


WEATHER_TOPICS = (
    # snow and ice come before storms ("Ice Storm Warning" is not a thunderstorm) and before a dry freeze
    (("ice storm", "sleet", "freezing rain", "freezing drizzle", "winter storm", "winter weather", "snow", "wintry"), ["ice", "skyline"]),
    (("tornado", "severe", "thunderstorm", "hail", "storms", "storm", "lightning", "flash flood", "flood"), ["storm"]),
    # Nov 23: a Freeze Warning (frost, lows near 27) drew the February 2021 snowstorm: a dry freeze is not snow
    (("freeze", "freezing", "frost", "wind chill", "sub-freezing"), ["frost", "clouds", "skyline"]),
    (("heat advisory", "excessive heat", "triple digit", "100 degrees", "hot ", "heat"), ["heat", "skyline"]),
    # Dec 27, render 1337: FOX 4's "Dallas weather: Worsening drought grips DFW ahead of brief freezes and warm start to 2027"
    # drew frosted ferns on a wet German forest floor through "freezes": the drought the headline names first is the story,
    # and the library has no picture of one (a cracked lakebed, a dry pasture): a text card, never green ferns or a blue sky.
    # It comes before rain, so that a "rainfall deficit" is a dry spell and not a rainy day
    (("drought", "burn ban", "rainfall deficit"), []),
    # Nov 24: "chance rain showers, high near 49" drew a supercell: showers are not a thunderstorm, and the library has no rain
    (("rain", "showers", "drizzle", "wet"), ["rain", "clouds", "skyline"]),
    # Nov 28, render 327: a Wind Advisory drew raindrops on an umbrella; wind has no picture in the library: a text card
    # Nov 28, render 329: "gusts" took a sunny forecast ("Sunny, high near 74 ... gusts as high as 35 mph") off its blue sky:
    # only an alert's wording makes a wind day; an ordinary breezy forecast keeps its sky
    # Nov 29, render 364: CBS News Texas's "Chilly, windy Sunday in store for North Texas" (a wind advisory, gusts to 45 mph)
    # drew the calm blue-sky skyline: "windy" in the headline or the short forecast is a wind day ("breezy" is not)
    (("wind advisory", "high wind", "wind warning", "blowing dust", "windy", "blustery", "wind gusts", "mph wind"), []),
    (("partly cloudy", "partly sunny", "mostly sunny"), ["sunshine", "skyline"]),
    # Nov 22: "mostly cloudy, high near 61" drew a blue-sky skyline; the gray courthouse photo was filed under sunshine
    # Nov 26: the library's skylines are blue-sky pictures, so a gray day out of the clouds photos' season gets a text card
    (("fog", "cloudy", "overcast", "gray", "clouds"), ["clouds"]),
    (("sunny", "clear", "pleasant", "mild", "warm", "nice"), ["sunshine", "skyline", "sundance-square", "downtown"]),
)


def names_conditions(text: str) -> bool:
    """Does the text name any weather WEATHER_TOPICS knows (sun, clouds, rain, a freeze, storms, wind, heat, a drought)?"""
    low = (text or "").lower()
    return any(w in low for words, _ in WEATHER_TOPICS for w in words)


# Dec 28, render 1374: CBS News Texas's "Chilly start to the workweek across North Texas; plan for temperatures in the 50s and
# 60s" (a sunny, dry afternoon in its lead: "sunglasses for the afternoon", "Highs warm into the lower 60s") named no conditions
# in its headline, so the picture planner fell back to the skyline topic and drew "Downtown_Fort_Worth_in_2015.jpg", a skyline
# under a flat overcast sky (the comments here and in docs/IMAGE_RULES.md had called it "a spring skyline under a blue sky").
# A forecast's picture shows the sky its weather calls for: the library's skyline, sunshine and clouds files carry the sky they
# show ("sky": "blue" or "gray", measured and checked by eye), sun and heat take a blue sky, clouds and rain a gray one, and a
# forecast that names no conditions at all keeps the fair-weather skyline it has always had (a gray sky would say "gray day");
# a headline that names none is read with its lead (images.plan_image), as subject_fits reads it
_SKY_OF_TOPIC = {"sunshine": "blue", "heat": "blue", "skyline": "blue", "clouds": "gray", "rain": "gray"}


def weather_sky(topics: list[str]) -> str | None:
    """The sky a forecast's library topics call for ("blue", "gray"), or None when its photos show their own weather (ice,
    storms, frost) or it has none."""
    return _SKY_OF_TOPIC.get(topics[0]) if topics else None


RADAR_EVENTS = ("tornado", "thunderstorm", "flood", "winter storm", "winter weather", "ice storm", "snow", "sleet", "freezing rain",
                "blizzard", "hail", "rain", "storm", "tropical", "hurricane", "squall")


def radar_fits(event: str) -> bool:
    """A radar map shows rain, storms and snow. A freeze, heat, wind or fog alert has nothing on it: Nov 23, a Freeze Warning
    for Tarrant and 20 other counties drafted with an empty radar map under a tornado and thunderstorm legend."""
    low = (event or "").lower()
    return any(w in low for w in RADAR_EVENTS)


# Dec 14, render 869: the City of Fort Worth's "City prepared to provide emergency overflow shelter in cold weather" (listed for
# noon, ahead of the season's hardest freeze that night) was held all afternoon as "a forecast made within six hours" of FOX 4's
# 6:55 am freeze forecast: a headline that names no kind of weather read as an everyday forecast. A shelter opening, a closure,
# a delayed start, a cancellation, a postponement or an outage is what the weather made people do, not a forecast of it, so the
# checks that keep one forecast from going out twice let it by. The six hours between weather posts still hold it (Nov 26:
# NBC 5's overflow-shelter story, four hours after FOX 4's forecast). An animal shelter is no response to the weather.
# Dec 14, render 870: the same city notice, let through, drew "Downtown_Fort_Worth_in_2015.jpg" (a skyline under an overcast
# sky, render 1374) because its headline names no conditions and weather_topics falls back to the skyline. A shelter opening, a
# closure or a cancellation is about the people the weather moved, and a picture of the city or the sky stands in for
# neither the shelter nor them (Nov 26 flagged NBC 5's overflow shelter for the same skyline): the picture planner gives a
# weather response no weather topics and subject_fits holds a sky or city picture on one, so it goes out as a text card.
_WEATHER_RESPONSE_RE = re.compile(
    r"\b(?:(?:emergency|overflow|warming|cold[- ]weather|inclement[- ]weather|winter|homeless|severe[- ]weather|storm)\s+shelters?|"
    r"warming (?:cent(?:er|re)s?|stations?)|cooling (?:cent(?:er|re)s?|stations?)|overflow|closures?|closings?|closed|"
    r"delayed (?:start|opening)s?|(?:school|flight|travel) delays?|cancel(?:s|ed|led|lations?)|postpone[sd]?|outages?)\b", re.I)
# Dec 16, render 930: the City of Fort Worth's "Plan and prepare: How Fort Worth readies streets for winter weather" (crews
# readying trucks, equipment and roadway treatment, in a dry week) drew "Snowstorm_Dallas-Fort_Worth_week_of_14_February_2021"
# through "winter weather": getting ready for the weather is what people do before it comes, and a past storm shows neither the
# crews nor this week's sky. A city, its crews or its residents readying, preparing, pretreating or brining go out as a text
# card, like the shelter. A forecast telling readers to get ready ("DFW Weather: Prepare for a rainy start to your weekend",
# "North Texas, get ready for freezing temps") is still a forecast, with its picture and its holds
_WEATHER_PREP_RE = re.compile(
    r"\b(?:readies|readied|readying|prepares|preparing|preparations?|gets ready|getting ready|pre-?treat(?:s|ed|ing|ments?)?|"
    r"brin(?:e|ing))\b|"
    r"\b(?:residents|businesses|crews|cities|counties|officials|families|neighbors|schools|districts|utilities|workers|"
    r"volunteers|farmers|ranchers|texans|shelters|hospitals|airports|stores|drivers)\s+(?:[\w’'-]+\s+){0,2}"
    r"(?:prepare|get ready)\b", re.I)


def weather_response(title: str) -> bool:
    """Whether a weather headline tells what the weather made people do (a shelter or warming center opening, a closure, a
    delayed start, a cancellation, a postponement, an outage) or what they do to get ready for it (crews readying streets,
    pretreating roads) rather than what the weather will do."""
    return bool(_WEATHER_RESPONSE_RE.search(title or "") or _WEATHER_PREP_RE.search(title or ""))


def weather_topics(text: str) -> list[str]:
    """Library topics for a forecast or weather story, by the conditions it describes: a sunny 65-degree day is shown
    with a bright skyline, never with a supercell."""
    low = (text or "").lower()
    # Nov 29, render 365: FOX 4's "Dallas weather: 40 to 60 mph wind gusts before midweek warmup and widespread storms" drew a
    # May 2019 supercell: today's weather is the one the headline names first, not Thursday's storms at its end
    best, best_at = None, None
    for words, topics in WEATHER_TOPICS:
        hits = [low.find(w) for w in words if w in low]
        if hits and (best_at is None or min(hits) < best_at):
            best, best_at = topics, min(hits)
    return best if best is not None else ["skyline", "downtown"]


# Dec 13, render 817: the NWS forecast "Partly Sunny then Rain Showers, high near 57" (rain chance 87%, "rain showers after noon")
# drew the downtown skyline under a cloudless blue sky: the picture followed the sky the forecast names first. In the NWS's short
# forecast for one period, "then" joins what the sky does first and what comes later the same day, and rain, showers, storms or
# snow that come later with no "chance", "slight chance", "isolated" or "scattered" before them are likely or near certain by the
# NWS's own wording: they are the day's weather, and the picture shows them. A later chance of rain keeps the sky named first;
# only today's period is read (tonight's rain never changes today's picture), and a station's headline keeps the order it names
_PERIOD_PRECIP_RE = re.compile(
    r"\b(?:sunny|clear|cloudy|fog)\s+then\s+"
    r"(?!(?:a\s+)?(?:slight\s+)?chance\b|isolated\b|scattered\b|patchy\b|areas\b|widely\b)"
    r"(?P<precip>[a-z ]*?\b(?:rain|showers|drizzle|thunderstorms?|snow|sleet|freezing rain|wintry mix)\b[^.,;]*)", re.I)


def period_weather(text: str) -> str:
    """An NWS forecast's conditions with the period's likely rain named first, for weather_topics: 'Partly Sunny then Rain
    Showers' is a day of rain; 'Sunny then Slight Chance Rain Showers' is still a sunny one. Only the first sentence (today's
    period, as the forecast story writes it) is read."""
    t = text or ""
    m = _PERIOD_PRECIP_RE.search(t.split(". ", 1)[0])
    return f"{m.group('precip').strip()} {t}" if m else t


VENUE_WORDS = ("arena", "stadium", "field", "center", "centre", "hall", "theater", "theatre", "coliseum", "ballpark", "speedway",
               "amphitheater", "amphitheatre", "pavilion", "convention", "museum", "zoo", "garden", "park", "plaza", "square")
PERFORMANCE_WORDS = ("concert", "live", "performing", "performs", "tour", "festival", "show", "gig", "on stage", "onstage", "k-pop",
                     "kpop", "band", "singer", "rapper", "dj ", "fans", "crowd", "halftime", "vs", "game", "match")

# Dec 6, render 581: NBC 5's "Tarrant Area Food Bank to host holiday food distribution at Globe Life Field" (in the lots south
# of the ballpark) drew "Globe Life Field Visitor Locker Room (2023).jpg" from the venue's Commons category: a room inside a
# venue is not the venue, unless the headline is about that room ("Rangers unveil a new clubhouse")
VENUE_INTERIOR_WORDS = ("locker room", "locker-room", "lockerroom", "clubhouse", "dugout", "bullpen", "press box", "pressbox",
                        "suite", "tunnel", "weight room", "training room", "interview room", "media room", "press room",
                        "restroom", "bathroom", "kitchen", "elevator", "stairwell", "boardroom", "conference room")


def venue_interior_avoid(title: str) -> tuple[str, ...]:
    """The rooms inside a venue that a picture of the venue must not be, minus any the headline names."""
    low = (title or "").lower()
    return tuple(w for w in VENUE_INTERIOR_WORDS if w not in low)


# Dec 6, render 581: WFAA's "Dallas police investigating stabbing death of 65-year-old woman" searched "Dallas police" as the
# headline's named subject and drew a Flickr photo of a Dallas police SUV parked by a 7-Eleven. In a crime or breaking story
# the agency that responds is the beat, and a crime never searches the web for its beat (Dec 1, renders 433-434): a picture
# of the crime itself, the library's police beat checked for the agency, or a text card
_RESPONDER_RE = re.compile(r"\b(?:police|[a-z]{0,4}pd|sheriff(?:'s|’s|s)?|constables?|marshals?|troopers?|dps|highway patrol|"
                           r"fire (?:department|dept\.?|rescue|marshal)|fire-rescue|firefighters?|ems|medstar|fbi|atf|dea|"
                           r"border patrol|homeland security|department of public safety|crime stoppers|swat)\b", re.I)


def responder_agency(name: str) -> bool:
    """'Dallas police', 'Tarrant County Sheriff's Office', 'Fort Worth Fire Department', 'ICE': the agency that responds."""
    return bool(_RESPONDER_RE.search(name or "") or re.search(r"\bICE\b", name or ""))


# Dec 22, render 1173: NBC 5's "ChatGPT search gives Fort Worth woman new hope in brother's cold case" (a 1992 murder that Fort
# Worth's cold case unit is looking at again) searched "ChatGPT" and drew "Strawberries denoised by ChatGPT", a bowl of
# strawberries; a picture of ChatGPT would have been no better. An app, a chatbot or a website in a crime or breaking story is how
# someone found, sold, posted or did something, never the happening: the story is planned as if its headline did not name it
# (the happening's own picture, the library's police beat checked for the agency, or a text card). A business story about the
# company itself ("OpenAI opens a Fort Worth office") still searches for it.
ONLINE_TOOL_NAMES = frozenset("""chatgpt|chat gpt|openai|gpt|gpt-4|gpt-5|google gemini|gemini ai|copilot|microsoft copilot|grok|alexa|
    siri|google|google maps|google search|google earth|facebook|facebook marketplace|facebook live|marketplace|instagram|
    instagram live|tiktok|tiktok live|snapchat|youtube|twitter|reddit|nextdoor|craigslist|offerup|zelle|venmo|cash app|cashapp|
    paypal|whatsapp|telegram|discord|roblox|fortnite|minecraft|uber|uber eats|lyft|doordash|grubhub|airbnb|vrbo|life360|find my|
    find my iphone|airtag|airtags|apple airtag|ring doorbell|ring camera|zillow|linkedin|tinder|bumble|hinge|grindr|onlyfans|
    twitch|kick|threads|bluesky|signal|amazon alexa""".replace("\n", "|").split("|"))
ONLINE_TOOL_NAMES = frozenset(" ".join(n.split()).lower() for n in ONLINE_TOOL_NAMES if n.strip())


def online_tool(name: str) -> bool:
    """'ChatGPT', 'Facebook Marketplace', 'TikTok', 'Zelle': an app, a chatbot or a website (render 1173)."""
    return " ".join((name or "").lower().split()) in ONLINE_TOOL_NAMES


# Nov 24: "board of education", "Texas Dems" and "Texas Cyber Command" read as people (a three-year photo bar and no other-city
# check), and a Georgia county's board of education building went on a Texas State Board of Education story
ORG_WORDS = ("isd", "inc", "llc", "corp", "company", "university", "college", "school", "district", "department", "police", "county",
             "city", "council", "foundation", "church", "hospital", "bank", "airlines", "group", "association", "club", "team", "fc",
             "board", "education", "commission", "commissioners", "command", "agency", "office", "authority", "court", "committee",
             "party", "dems", "democrats", "republicans", "gop", "legislature", "senate", "coalition", "alliance", "institute",
             "justice",
             "cowboys", "rangers", "mavericks", "stars", "frogs", "mavs", "wings", "texans", "astros", "rockets", "spurs", "tcu", "uta",
             "smu", "unt", "baylor", "tech", "aggies", "longhorns") + VENUE_WORDS


TEAM_WORDS = ("cowboys", "rangers", "mavericks", "stars", "frogs", "mavs", "wings", "texans", "astros", "rockets", "spurs", "aggies",
              "longhorns", "mustangs", "mean green", "red raiders", "bears", "cougars", "clippers", "timbers", "fc", "team")

# a nickname alone names many things (OS X Mavericks, hair clippers, the UTA Mavericks): sports searches use the full name
TEAM_FULL_NAMES = {"mavericks": "Dallas Mavericks", "mavs": "Dallas Mavericks", "cowboys": "Dallas Cowboys", "stars": "Dallas Stars",
                   "rangers": "Texas Rangers", "wings": "Dallas Wings", "texans": "Houston Texans", "astros": "Houston Astros",
                   "rockets": "Houston Rockets", "spurs": "San Antonio Spurs", "horned frogs": "TCU Horned Frogs", "frogs": "TCU Horned Frogs",
                   "longhorns": "Texas Longhorns", "aggies": "Texas A&M Aggies", "mean green": "North Texas Mean Green",
                   "mustangs": "SMU Mustangs", "red raiders": "Texas Tech Red Raiders"}


def photo_age_bar(label: str, stamp, years: int = 3) -> str:
    """A team or a person changes: a photo older than `years` (or undated) is not a picture of them today. Buildings, venues
    and institutions keep their file photos. Returns the earliest acceptable 'taken' date (ISO) or '' for no bar.
    Team names used to count as institutions (they sit in ORG_WORDS so "Dallas Cowboys" is not read as a person): a 2010
    Tony Romo wallpaper passed for a 2026 Cowboys story."""
    if not label.startswith("entity:"):
        return ""
    name = label.split(":", 1)[1]
    low = f" {name.lower()} "
    team = any(f" {w} " in low for w in TEAM_WORDS)
    if is_venue(name) or (not team and any(w in name.lower().split() for w in ORG_WORDS)):
        return ""
    from datetime import timedelta
    return (stamp - timedelta(days=365 * years)).date().isoformat()


def sports_photo_bar(label: str, category: str, stamp, years: int = 3) -> str:
    """In a sports story a school is its team: Nov 28, render 345, TCU women's basketball's "No. 15 TCU Handles Mississippi
    State, Off to 10-0 Start" drew a 2009 Flickr photo of a TCU football line of scrimmage under "entity:tcu", which the
    age bar let through as an institution. A venue keeps its file photos."""
    bar = photo_age_bar(label, stamp, years)
    if bar or category != "sports" or not label.startswith("entity:") or is_venue(label.split(":", 1)[1]):
        return bar
    from datetime import timedelta
    return (stamp - timedelta(days=365 * years)).date().isoformat()


_SPORT_SLUGS = (("women's basketball", ("womens-basketball", "women's basketball", "wbb")),
                ("men's basketball", ("mens-basketball", "men's basketball", "mbb")),
                ("basketball", ("basketball",)), ("volleyball", ("volleyball",)), ("baseball", ("baseball",)),
                ("softball", ("softball",)), ("soccer", ("soccer",)), ("football", ("football",)),
                ("golf", ("golf",)), ("tennis", ("tennis",)), ("track and field", ("track-and-field", "track and field")))


_SPORT_SLUG_RES = tuple((name, re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(s) for s in slugs) + r")(?![a-z0-9])"))
                        for name, slugs in _SPORT_SLUGS)
# a YouTube video's id is eleven random letters, digits, dashes and underscores: no slug of a sport
_VIDEO_ID_RE = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)[\w-]+", re.I)


def story_sport(source: str, url: str) -> str:
    """The sport a team's own feed names in its title or its URL ("TCU Athletics (women's basketball)",
    gofrogs.com/news/.../womens-basketball-...): the story's text may never say it. Dec 30, render 1454: CBS Texas's YouTube
    video W4DyUGwBb-k read as women's basketball ("wBb" inside the video's id) and its caption credited "CBS Texas women's
    basketball on YouTube": a slug is a whole word of the feed's title or its URL, and a video's id is no slug."""
    blob = f"{source or ''} {_VIDEO_ID_RE.sub(' ', url or '')}".lower()
    return next((name for name, rx in _SPORT_SLUG_RES if rx.search(blob)), "")


def with_recent_years(pairs: list[tuple[tuple, str]], stamp) -> list[tuple[tuple, str]]:
    """After each plain search for a subject with an age bar (a person, a band, a team), the same search on Commons with
    this year and the two before it. Nov 24: U2's photos dated inside the three-year bar ("U2 performing at Sphere in Las
    Vegas on Feb 15 2024") ranked below 2017-2019 tour photos and a Berlin subway map, so a plain "U2" search never
    reached them."""
    out: list[tuple[tuple, str]] = []
    for q, lab in pairs:
        out.append((q, lab))
        query = q[0] if isinstance(q, tuple) else q
        if not isinstance(query, str) or ":" in query.split(" ", 1)[0] or not photo_age_bar(lab, stamp):
            continue
        rest = tuple(q[1:]) if isinstance(q, tuple) else ()
        for year in (stamp.year, stamp.year - 1, stamp.year - 2):
            out.append(((f"commons:{query} {year}",) + rest, lab))
    return out


def looks_like_person(name: str) -> bool:
    """Two or three capitalised words with no organisation or venue word: Ty Myers, Cooper Flagg, Bo French."""
    words = name.split()
    low = name.lower()
    if words and words[0].lower() == "the":
        return False                     # "The Rustic", "The Colony": a name with its article is a place or a business (render 716)
    return 2 <= len(words) <= 3 and not any(w in low.split() or low.endswith(" " + w) for w in ORG_WORDS) and not any(ch.isdigit() for ch in name)


def is_venue(name: str) -> bool:
    low = name.lower()
    return any(w in low.split() or low.endswith(" " + w) for w in VENUE_WORDS)


HAPPENED_WORDS = ("carted off", "carted", "injured", "injury", " injuring ", " injures ", "hurt in", "scores ", "scored", " beat ",
                  " beats ", " wins ", " won ", " loses ",
                  " lost ", "defeats", "defeated", "rallies", "rallied", "clinches", "clinched", "stuns", "stunned", "upsets", "suffers", "tears ",
                  " tore ", "ruled out", "ejected", "hospitalized", "sets record", "snaps ", " rout", "blowout", "comeback", "walk-off",
                  "overtime", "final:", "recap", "takeaways", "highlights", "crash", "collision", "wreck", " shot ", "shooting", "stabbed",
                  "stabbing",            # Dec 29, render 1423 (and "stabs", _STABS_RE)
                  "collapsed", "caught fire", "burned", "burns ", "house fire", "apartment fire", "structure fire", "home fire",
                  "grass fire", "brush fire", "wildfire", "blaze", "flames", "fire breaks out", "fire destroys", "fire damages",
                  "battle fire", "battle large", "battling", "explosion", "flooded", "flooding", "tornado", "hail ", "evacuated",
                  # Nov 23: KVUE's "Mexico demands SpaceX clean up suspected rocket debris washing ashore near Texas" drew a
                  # SpaceX hangar at Kennedy Space Center
                  " debris", "washing ashore", "washed ashore", "washes ashore", "washing up", "washed up", "washes up",
                  # Nov 24: "AT&T Stadium lights up kettle red" drew a daytime aerial of the stadium
                  "lights up", "lit up", "illuminated", "illuminates",
                  # Nov 27, render 309: WFAA's "Forced to flee their countries, Dallas gave them a place at the table this
                  # Thanksgiving" drew a stock turkey drumstick on a paper plate: a dinner that took place is a happening
                  # Nov 28, render 335: NBC 5's "North Texas family says Israeli soldiers occupied their West Bank home" drew
                  # water pipes in a museum display: a home occupied, raided or torn down is a happening
                  " occupied ", "raided", "stormed", "seized", "demolished", "bulldozed", "evicted",
                  # Nov 28, render 352: KENS 5's "WATCH: Fan shoves Luka Doncic after wristband thrown following Spurs-Lakers
                  # game" drew the Spurs' arena: a shove, a brawl or a scuffle is a happening
                  " shoves ", " shoved ", " shoving ", "brawl", "scuffle", "altercation", " punched ", " punches ",
                  # Nov 27, render 319: two American Airlines jets that clipped wings at Reagan National drew a chart
                  "clips wings", "clipped wings", "wingtip", "emergency landing", "runway incursion", "near miss", "near-miss",
                  # Dec 9, render 685: FOX 4's "American Airlines flight lands safely at DFW Airport after midair issue" drew
                  # "American Airlines A320 landing at DCA", a file photo of another plane at another airport
                  "lands safely", "landed safely", "midair", "mid-air", "in-flight emergency", "inflight emergency",
                  "emergency vehicles surround",
                  "place at the table", " gather in ", " gather for ", " gathered ", "served thanksgiving", "served hundreds",
                  "served thousands", "fed hundreds", "fed thousands", "welcomed hundreds", "welcomed thousands",
                  "rescued", "pulled from", " dies ", " died ", "killed", " dead ", "arrested", "charged with", "indicted", "sentenced",
                  # Dec 10, render 740: CBS Texas's "9 newborn puppies barely survive after being abandoned in cooler outside
                  # North Texas shelter" would have searched "dogs at animal shelter": animals left somewhere and found alive
                  # are a happening, and grown dogs in a kennel are a stand-in for nine newborns in a cooler
                  "abandoned in", "abandoned outside", "abandoned at", "abandoned near", "abandoned on", " dumped ",
                  "barely survive", "barely survived", "survive after", "survived after",
                  # Nov 30, render 422: WFAA's "Grand jury indicts former TCU player ..." drew a 2009 TCU game photo
                  " indicts ", "indictment",
                  # Dec 10, render 717: FOX 4's "Dallas janitorial company owner accused of bribing city official for Love
                  # Field, $35M contracts" drew a Love Field concourse full of travelers (entity:love field): an accusation or
                  # a charge is a happening like the arrest, and the airport it names is where it happened, never its picture
                  " accused of ", " accused in ", "charged in ", "faces charges", "facing charges", " bribing ", " bribery",
                  # Nov 26, render 288: FOX 4's "Fort Worth motorcyclist recovering after hit-and-run" drew the downtown skyline
                  "hit-and-run", "hit and run", "struck by", "run over", "rear-ended", "t-boned", "rollover",
                  # Nov 26, render 290: "Eagles DB DeJean (concussion) exits win early at Cowboys" drew the stands at a 2017 bowl game
                  "concussion", "exits early", "exits game", "exits win", "exits loss", "leaves game", "left the game",
                  "won't return", "will not return", "did not return",
                  # Nov 26, render 265: "Fort Worth country singer found not guilty after murder trial" drew the Tarrant County
                  # Courthouse: a verdict is a happening, and the courthouse is the building, never the picture of it
                  "acquitted", "not guilty", "found guilty", "convicted", "verdict", "mistrial", "pleads guilty", "pleaded guilty",
                  # Nov 24: "Affidavit: Dallas mother ambushed on her birthday by brother-in-law, nephew" drew the Dallas skyline
                  " ambushed", " ambush ", "gunned down",
                  " fired", "resigns", "resigned", "steps down", "walks out", "protest", "ceremony", "ribbon", "reopens", "debut",
                  # Dec 5, render 565: "Army veteran receives keys to new mortgage-free home in Weatherford" was a ceremony of
                  # 100 people, and the search found Capt. Sanchez briefing a fitness test in Germany: a key handover is a happening
                  "receives keys", "receive keys", "received keys", "receives the keys", "received the keys", "gets keys",
                  "gets the keys", "handed the keys", "hands the keys", "hands over the keys", "keys to new home", "keys to a new home",
                  "keys to his new home", "keys to her new home", "keys to their new home", "key ceremony",
                  "convicted", "found guilty", "pleads guilty", "pleaded guilty", "acquitted", "verdict", "sentenced to", "raided",
                  # game results (Nov 22: "TCU Falls to Utah in Home Finale" went out with an empty Amon G. Carter Stadium from 2017)
                  " falls to ", " fall to ", " falls in ", " fell to ", " drops ", " dropped ", " edges ", " edged ", " tops ", " topped ",
                  " routs ", " routed ", " blanks ", " blanked ", "shut out", "shuts out", "came up short", "comes up short", "holds off",
                  "held off", "survives", "outlasts", "outlasted", "upended", "upends", "pushes past", "pulls away", "eliminated",
                  " sweeps ", " swept ", " advance", "falls short", "fell short",
                  # a plural team takes the base verb: "Mavericks top the Clippers", "Stars edge Blues", "Rangers drop series finale"
                  " top the ", " edge ", " drop ", "come up short", " blank ", " sweep ", " outlast ", "blow out", "blows out", "blew out",
                  " roll past", " rolls past", " cruise past", " cruises past", " win over ", " victory over ", " seals ", " sealed ",
                  " beating ", " clinching ", " loss to ", " loss at ", " losses to ", "muscles past", "slips past", "pulls past",
                  "holds on", "hangs on", "knocks off", "outduels", "takes down", "falls at ", " fall at ",
                  # personnel moves (Nov 22: "TCU fires Sonny Dykes" drew an empty Amon G. Carter Stadium)
                  " fires ", "part ways", "parts ways", " dismiss ", "dismisses", "dismissed", " let go", "relieved of", "ousts", "ousted",
                  # Nov 23: "Texas Tech moves closer ... with win at Baylor" drew Jones AT&T Stadium (2013), and "TCU interim HC
                  # Andy Avalos introduced ahead of regular-season finale" drew an empty Amon G. Carter Stadium
                  " win at ", " win against ", "with win", "with a win", " loss at ", " loss against ", " road win", " home win",
                  " introduced", " introduces", "named interim", "names interim", " hires ", " hired ", "promoted to", "takes over as")

# Dec 11, render 765: WFAA's "Chisholm Trail High School returns to class after Friday lockdown" (a report of a student with a
# gun had locked down the Eagle Mountain-Saginaw ISD campus in north Fort Worth) was drafted with the library's "Dell City ISD
# school bus", a West Texas district's bus more than 400 miles away (fallback topic school-bus). A lockdown, a shelter-in-place
# order, a bomb threat or an evacuation order is something that happened at that place: it takes a picture of it or none, and
# a bus, the campus or the skyline never stands in for it. A pandemic's lockdowns and a "lockdown corner" are neither
_SAFETY_ORDER_RE = re.compile(r"\b(?:lockdowns?|lock-downs?|shelter(?:s|ed|ing)?[- ]in[- ]place|bomb threats?|evacuation orders?|"
                              r"(?:guns?|weapons?) (?:on|at) (?:campus|school)|"
                              r"(?:student|teen|man|woman|person|suspect|someone|boy|girl)s? with (?:a )?(?:gun|rifle|weapon)s?)\b",
                              re.I)
_NOT_SAFETY_ORDER_RE = re.compile(r"\b(?:covid(?:-19)?|pandemic|coronavirus)\b|"
                                  r"\block-?down (?:corner(?:back)?s?|cbs?|dbs?|defen[cs]e|defenders?)\b", re.I)

# Dec 12, render 799: NBC 5's "Amber Alert issued for missing teen from Pilot Point" (a 16-year-old last seen on West Main Street
# three days before) was drafted with Commons' "St. Thomas Aquinas Catholic Church, Pilot Point, Texas" (entity:pilot point):
# the town a missing person was last seen in is where, never the picture, and a church there reads as part of the story. An
# Amber, Silver, Blue, CLEAR or Camo Alert, or a missing person, takes the person's own picture as the police release it (an
# official source brings it) or a text card: never the town, the street, a building there, or a stranger with the same name
_PERSON_NOUNS = (r"teens?|teenagers?|girls?|boys?|child(?:ren)?|kids?|toddlers?|bab(?:y|ies)|infants?|newborns?|m[ae]n|wom[ae]n|"
                 r"persons?|people|mothers?|fathers?|moms?|dads?|students?|seniors?|veterans?|hikers?|swimmers?|boaters?|"
                 r"kayakers?|fisherm[ae]n|siblings?|brothers?|sisters?|sons?|daughters?|grand(?:mother|father|ma|pa)s?|"
                 r"husbands?|wi(?:fe|ves)|couples?|famil(?:y|ies)|residents?|soldiers?|sailors?|airm[ae]n|nurses?|youths?|"
                 r"juveniles?|minors?")
_MISSING_PERSON_RE = re.compile(
    r"\b(?:amber|silver|blue|clear|camo|ashanti|endangered missing(?: persons?)?)\s+alerts?\b|"
    r"\bmissing\s+(?:(?:\d{1,3}|[a-z]+)-year-old\s+)?(?:[\w.'’-]+\s+){0,3}?(?:" + _PERSON_NOUNS + r")\b|"
    r"\b(?:reported|gone|went|goes) missing\b|"
    r"\b(?:\d{1,3}-year-old|" + _PERSON_NOUNS + r")\s+last seen\b|"          # "66-year-old woman last seen in Converse", never
                                                                               # "Rangers last seen in the playoffs"
    r"\b(?:found|located) (?:safe(?:ly)?|alive)\b|\bsafely located\b", re.I)


def missing_person(title: str) -> bool:
    """A missing person, or the alert sent for one (render 799): the picture is the person's own, from the police, or none."""
    return bool(_MISSING_PERSON_RE.search(title or ""))


# Dec 19 (morning review), render 999: CBS News Texas's "Fort Worth sex offender gets life in prison for sexually assaulting
# girl, prosecutors say" (a Tarrant County jury's life sentence for Dennis Craff Jr.) went out on Dec 18 at 1:50 pm with the
# library's Tarrant County Courthouse (beat:courthouse). "Sentenced" was a happening word, but a sentence told as "gets life",
# "receives a life sentence", "handed a 20-year prison sentence", "given 10 years probation", "to spend 30 years behind bars"
# or "jury gives man 99 years" was not, so the building stood in for what the court did. A sentence handed down is a
# happening like the verdict: a picture of it or a text card, never the courthouse. A term of years needs a custody or crime
# word after it, so "gets 5-year extension" and "gets two years to fix" stay out; "gets new life" never matches.
_SENTENCE_NUMBER = (r"(?:\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
                    r"sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|"
                    r"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)-(?:one|two|three|four|five|six|seven|eight|nine))")
_SENTENCE_VERBS = (r"(?:gets?|got|receives?|received|given|handed|draws?|drew|to\s+serve|will\s+serve|must\s+serve|"
                   r"ordered\s+to\s+serve|to\s+spend|will\s+spend|serving)")
# what makes a term of years a sentence: a custody word or a crime after it ("gets 45 years in prison", "15 years for deadly DWI crash")
_SENTENCE_CONTEXT = (r"(?=[^.!?]{0,60}?\b(?:prison|jail|behind\s+bars|probation|sentences?|parole|murder|killings?|killed|death|"
                     r"manslaughter|homicide|assault(?:ing)?|abus(?:e|ing)|robber(?:y|ies)|stabbing|crash|dwi|dui|intoxication|fraud|"
                     r"theft|trafficking|sexual(?:ly)?|rape|kidnapping|burglar(?:y|ies)|arson|smuggling|exploitation|bribery|"
                     r"embezzl\w*)\b)")
_SENTENCE_GIVEN_RE = re.compile(
    # "gets life in prison", "receives a life sentence", "handed life without parole", "gets life, prosecutors say"
    r"\b" + _SENTENCE_VERBS + r"\s+(?:a\s+)?life(?=\s+(?:in\s+(?:federal\s+|state\s+)?prison|sentences?|terms?|without\b|"
    r"behind\s+bars|for\b|after\b|in\b)|\s*(?:$|[,.;:!?—–]))|"
    # "receives two life sentences", "given consecutive life terms"
    r"\b" + _SENTENCE_VERBS + r"\s+(?:[\w'’-]+\s+){0,2}?(?:" + _SENTENCE_NUMBER + r"\s+)?(?:consecutive\s+|concurrent\s+)?"
    r"life\s+(?:sentences?|terms?)\b|"
    # "given the death penalty", "gets probation", "receives deferred adjudication probation"
    r"\b" + _SENTENCE_VERBS + r"\s+(?:the\s+|a\s+)?(?:death\s+(?:penalty|sentence)|(?:deferred\s+adjudication\s+)?probation)\b|"
    # "gets 45 years in prison", "handed 20-year prison sentence", "given 10 years probation", "to spend 30 years behind bars"
    r"\b" + _SENTENCE_VERBS + r"\s+(?:[\w'’-]+\s+){0,2}?" + _SENTENCE_NUMBER +
    r"(?:[- ]and[- ]a[- ]half)?[- ](?:years?|months?|decades?|days?|weeks?)\b" + _SENTENCE_CONTEXT + r"|"
    # "jury gives man 99 years for Fort Worth murder", "judge hands ex-officer 6 months", "jury recommends death";
    # "Retiring judge gives 40 years of service" is a career
    r"\b(?:jury|jurors|judge)\s+(?:gives?|gave|hands?|handed|assess(?:es|ed)?)\s+(?:[\w'’-]+\s+){0,3}?(?:life\b|"
    + _SENTENCE_NUMBER + r"(?:[- ]and[- ]a[- ]half)?[- ](?:years?|months?|decades?)\b)(?:" + _SENTENCE_CONTEXT +
    r"|(?=\s*(?:$|[,;:!?—–])))|"
    r"\b(?:jury|jurors)\s+(?:recommends?|recommended|chooses|chose|votes?\s+for|voted\s+for)\s+(?:the\s+)?death\b|"
    # "Judge sentences Fort Worth man to life", "sentences him to 40 years"
    r"\bsentences\s+(?:[\w'’-]+\s+){0,4}?to\s+(?:life|death|prison|probation|jail|" + _SENTENCE_NUMBER + r")\b|"
    # Dec 31, render 1504: WFAA's "Woman in Tarrant County gets lighter sentence for elder abuse versus stealing from
    # elderly" drew the library's Tarrant County Courthouse: a sentence named by its weight or its kind rather than its term
    # ("gets lighter sentence", "receives reduced sentence", "given maximum sentence", "handed prison sentence") is a sentence
    # handed down all the same ("judge gives woman maximum sentence", "jury imposes harsher sentence" too); sentencing law
    # ("sentence reform", "sentence guidelines", "an update on sentence options") is no sentence
    r"\b" + _SENTENCE_VERBS + r"\s+(?:a\s+|an\s+|the\s+)?(?:(?!(?:on|about|of|update)\b)[\w'’-]+\s+){0,2}?sentences?\b"
    r"(?!\s+(?:reform|guidelines?|options?|laws?|rules?|review|reduction\s+(?:bill|law)|structure)\b)|"
    r"\b(?:jury|jurors|judge)\s+(?:gives?|gave|hands?|handed|imposes?|imposed)\s+"
    r"(?:(?!(?:on|about|of|update)\b)[\w'’-]+\s+){0,4}?sentences?\b"
    r"(?!\s+(?:reform|guidelines?|options?|laws?|rules?|review|reduction\s+(?:bill|law)|structure)\b)",
    re.I)


# what a rocket does on a given day, in a headline that names a rocket, a spacecraft or a launch (filters.space_launch_title)
_LAUNCH_EVENT_RE = re.compile(r"\b(?:countdowns?|scrub(?:s|bed|bing)?|lift(?:s|ed)? off|lift-?off|blast(?:s|ed)? off|"
                              r"fuel leaks?|leak(?:s|ed)?|launch(?:es|ed|ing)?|launch attempts?|attempts?|test flights?|"
                              r"flight tests?|splash(?:es|ed)? down|splashdown|explod(?:es|ed|ing)|blew up|blows up|"
                              r"abort(?:s|ed)?|delay(?:s|ed)?|halt(?:s|ed)?|catch(?:es)?|caught|land(?:s|ed|ing)?|"
                              r"docks?|docked|reaches orbit|reached orbit)\b", re.I)


_STABS_RE = re.compile(r"\bstabs\b(?!\s+at\b)", re.I)     # "stabs Fort Worth employee", never "takes stabs at the budget"


# Jan 2, render 1559: The Texas Tribune's "Texas Democrats usher in 2027 with New Year's Day swearing-in ceremonies — and a plunge
# at Barton Springs" searched "Barton Springs" and drew Commons' aerial of the pool crowded with summer swimmers, for an oath the
# comptroller took there on New Year's Day: "ceremony" was a happening but its plural was not, and neither was the oath. A
# swearing-in reported as done (sworn in, swears in, took the oath) is a ceremony, a picture of it or none, never the pool, the
# courthouse or the Capitol it took place in. One still to come is not ("to be sworn in", "will take the oath", "ahead of the
# swearing-in": filters._SWORN_PREVIEW_RE), nor an official described by it ("newly sworn-in DA names ..."), whose picture is
# the official
_OATH_TAKEN_RE = re.compile(r"(?<!\bnewly )(?<!\brecently )\bsworn[- ]in(?:to)?\b(?![- ](?:DA|judges?|sheriffs?|mayors?|"
                            r"officials?|members?|commissioners?|clerks?|trustees?|chiefs?|governors?|comptrollers?|senators?|"
                            r"representatives?|lawmakers?|leaders?)\b)|"
                            r"\b(?:swears?|swore|swearing)[- ]in(?:to)?\b|"
                            r"\b(?:takes|took|taking) (?:the |(?:his|her|their) )?oaths?\b", re.I)


# Jan 2, render 1559: "ceremony" was a happening but its plural was not ("swearing-in ceremonies"); a master of ceremonies is a
# person's role at an event, whose picture is that person
_CEREMONIES_RE = re.compile(r"(?<!\bmaster of )(?<!\bmasters of )\bceremonies\b", re.I)


def oath_taken(title: str) -> bool:
    """A swearing-in reported as done ("Alisa Simmons sworn in as county judge", "Tarrant County swears in its clerks", "took
    the oath at Barton Springs"): a ceremony, a picture of it or none (render 1559). One to come ("will be sworn in Monday",
    "to take the oath", "ahead of the swearing-in") and an official it describes ("newly sworn-in DA names ...") are not."""
    from ..filters import _SWORN_PREVIEW_RE
    t = (title or "").replace("’", "'")
    return bool(_OATH_TAKEN_RE.search(t)) and not _SWORN_PREVIEW_RE.search(t)


def happened(title: str, kind: str = "rss") -> bool:
    """A story about something that already happened and was seen (a play, a crash, a fire, a ceremony, an arrest):
    its picture must be of that happening, or the outlet's own photo in a link preview; a file photo of the stadium or
    the highway is a stand-in, and the page's owner does not want stand-ins. Official sources (police bulletins, weather,
    events, the calendar, viewer clips) bring their own pictures and are not affected."""
    if kind not in ("rss", "video"):
        return False
    from ..filters import (PUSHED_PAST_RE, _RESULT_RE, _final_scores, _named_teams, animal_attack, break_in, charged,
                           fire_incident, handed_loss, space_launch_title, vehicle_hit, vehicle_strike, wedding)
    if vehicle_strike(title):
        return True                       # Dec 30, render 1455: "18-wheeler hauling Pepsi strikes bridge on I-30" drew Commons'
                                          # Pepsi-Cola sign in New York: a vehicle that strikes or slams into something is a
                                          # crash, a picture of it or none, never the brand it hauls
    teams = _named_teams(title) if title else set()
    if teams and PUSHED_PAST_RE.search(title or "") or len(teams) >= 2 and _final_scores(title):
        return True                       # Dec 30, render 1455: "Pinto and Giroux lead the Senators past the Stars, 5-2" drew a
                                          # Stars warmup at American Airlines Center from another night: players who lead a
                                          # team past another, or two teams and a score, are a game's result, a picture of that
                                          # game or none
    if len(teams) >= 2 and _RESULT_RE.search(title or ""):
        return True                       # Jan 1, render 1517: NBC 5 DFW's "Tye Kartye and Alexis Lafreniere each score twice as
                                          # Rangers rally past Stars" drew the same Stars warmup from another night: it named
                                          # two teams and a result word but no score, and no player led a team past the other.
                                          # Two named teams and a result word ("rally past", "top", "edge", "stun") are a game's
                                          # result, a picture of that game or none
    if _STABS_RE.search(title or ""):
        return True                       # Dec 29, render 1423: FOX 4's "Woman pretending to be DoorDash driver stabs Fort Worth
                                          # employee in the forehead, police say" drew "Jail cells at the former police
                                          # headquarters in San Diego" from its lead's arrest: a stabbing is a happening in any
                                          # voice, a picture of it or none, never the cells its suspect went to
    if vehicle_hit(title):
        return True                       # Dec 29, render 1417: "3 cars fatally hit man on North Texas highway" drew the
                                          # library's Dallas skyline: a person hit by a vehicle is a crash, a picture of it or none
    if handed_loss(title):
        return True                       # Dec 28, render 1389: "Jaguars send Cowboys to fourth straight loss" drew AT&T
                                          # Stadium: a team sent to a loss is a game's result, a picture of the game or none
    if wedding(title):
        return True                       # Dec 16, render 947: a former TCU player's wedding in London is a ceremony: a
                                          # picture of the wedding or none, never a file photo of him on a tennis court
    if fire_incident(title):
        return True                       # Nov 27, render 301: a "Thanksgiving Day fire" drew the courthouse: a fire is a happening
    if animal_attack(title):
        return True                       # Jan 2, render 1568: "2 dogs kill and injure livestock at McKinney ISD agriculture barn"
                                          # was planned with the library's school bus for the district it names: an animal's
                                          # attack is a happening, a picture of it or none, never the school district's bus
    if charged(title):
        return True                       # Dec 11, render 758: men "charged over" a kill list drew Tucson's Hotel Congress
    if break_in(title):
        return True                       # Dec 13, render 846: a Dallas bar's break-in, on its own surveillance video, drew the
                                          # library's barbecue plate: a picture of the break-in or none, never the bar's food
    if _SAFETY_ORDER_RE.search(title or "") and not _NOT_SAFETY_ORDER_RE.search(title or ""):
        return True                       # Dec 11, render 765: a school's lockdown drew another district's bus
    if missing_person(title):
        return True                       # Dec 12, render 799: an Amber Alert drew a church in the town the teen was last seen in
    if space_launch_title(title) and _LAUNCH_EVENT_RE.search(title or ""):
        return True                       # Dec 21, render 1113: a fuel leak that halted Starship's countdown drew retired
                                          # prototypes in Starbase's Rocket Garden: a launch, a scrub or a test flight is a
                                          # happening, a picture of that rocket on that day or none, never another rocket
    if _SENTENCE_GIVEN_RE.search(title or ""):
        return True                       # Dec 19 review, render 999: "gets life in prison" drew the courthouse: a sentence
                                          # handed down is a happening like the verdict, a picture of it or a text card
    if oath_taken(title) or _CEREMONIES_RE.search(title or ""):
        return True                       # Jan 2, render 1559: an oath taken on New Year's Day drew a summer aerial of the pool
                                          # it was taken at: a swearing-in is a ceremony, a picture of it or none
    low = f" {(title or '').lower()} "
    hits = [w for w in HAPPENED_WORDS if w in low]
    if not hits:
        return bool(_NAMED_TO_ROLE_RE.search(low))   # "Texas A&M names Thornton interim athletic director" drew Kyle Field (Nov 23)
    if all(w in PERSONNEL_WORDS for w in hits) and not _ROLE_RE.search(low):
        return False                  # "Fort Worth introduces new recycling carts" is a program, not a person taking a job
    hits = [w for w in hits if w not in PERSONNEL_WORDS] or hits
    if all(w in SPORTS_ONLY_RESULT_WORDS for w in hits) and not _SPORTS_CUE_RE.search(low) and \
            not any(f" {t} " in low or f" {t}'" in low for t in TEAM_WORDS if t not in _PLAIN_TEAM_WORDS):
        return False                  # "Gas prices drop ahead of Thanksgiving": a price is not a play (Nov 22)
    return True



# Dec 27, render 1359: WFAA's "Former Texas congressman Martin Frost dies at 84, reports say" was read as a happening for "dies"
# (a death in a crash, a shooting or a fire is one) and so took only a picture taken that day, of which there is none: the search
# for him never ran and the story waited with "no picture of the subject that we may use". The death of age or of an illness of a
# person the headline names in full is an obituary, and its picture is that person (death_story), a portrait found by the search
# for the name. A headline that tells another happening ("dies in crash", "killed", "shot") stays one, as does an unnamed death
_DEATH_HAPPENED_WORDS = (" dies ", " died ", " dead ")
_OBITUARY_RE = re.compile(
    r"\b(?:dies|died|dead|has died|passes away|passed away)\s+at\s+(?:age\s+)?\d{1,3}\b|"
    r",\s*\d{1,3},\s*(?:dies|died|has died|passes away|passed away)\b|"
    r"\b(?:dies|died|passes away|passed away)\s+(?:after|following)\s+(?:a\s+)?(?:long\s+|brief\s+|lengthy\s+|years-long\s+)?"
    r"(?:battle|fight|illness|bout)\b", re.I)


def obituary_of(title: str, name: str) -> bool:
    """'Former Texas congressman Martin Frost dies at 84': the death, of age or of an illness, of the person the headline names
    in full (`name`, the plan's search), with no other happening in the headline. Its picture is that person, never a picture
    of the death itself, which there is none of (render 1359)."""
    name = (name or "").strip()
    if len(name.split()) < 2 or name.lower() not in (title or "").lower():
        return False
    low = f" {(title or '').lower()} "
    hits = [w for w in HAPPENED_WORDS if w in low]
    if any(w not in _DEATH_HAPPENED_WORDS for w in hits):
        return False
    return bool(_OBITUARY_RE.search(title or ""))


# Dec 27, render 1361: with the age bar lifted for the obituary, the search for "Martin Frost" took a CC BY-SA portrait of a young
# man of the same name: a stranger's portrait, the worst mistake a page can make. A name alone does not say who a file shows. An
# obituary's portrait of any age is a file that also names who the headline says the person was (the office, the bench, the
# sideline); an obituary that says nothing of who the person was keeps the age bar
_OFFICIAL = "official portrait|official photo"
_OBITUARY_ROLES = (
    (re.compile(r"\b(?:congress(?:wo)?man|congressmember|congressional|u\.?\s?s\.?\s+rep(?:resentative)?\b|rep\.|representative)", re.I),
     f"congress|congressman|congresswoman|congressional|representative|house of representatives|{_OFFICIAL}"),
    (re.compile(r"\b(?:senator|sen\.)", re.I), f"senator|senate|{_OFFICIAL}"),
    (re.compile(r"\b(?:governor|gov\.)", re.I), f"governor|{_OFFICIAL}"),
    (re.compile(r"\bmayor\b", re.I), f"mayor|{_OFFICIAL}"),
    (re.compile(r"\b(?:council(?:wo)?man|councilmember|council member)\b", re.I),
     f"council|councilman|councilwoman|councilmember|council member|{_OFFICIAL}"),
    (re.compile(r"\b(?:lawmaker|legislator)\b", re.I), f"representative|senator|legislator|{_OFFICIAL}"),
    (re.compile(r"\b(?:judge|justice)\b", re.I), "judge|justice|court"),
    (re.compile(r"\bsheriff\b", re.I), "sheriff"),
    (re.compile(r"\bcoach\b", re.I), "coach"),
)


def obituary_role(title: str, name: str) -> str:
    """The words one of which a file must carry to be the person an obituary names: the headline's own word for who they were
    ('Former Texas congressman Martin Frost dies at 84' gives the House's words), or '' when it says none (render 1361)."""
    text = re.sub(re.escape(name), " ", title or "", flags=re.I) if name else (title or "")
    alts = [a for rx, words in _OBITUARY_ROLES if rx.search(text) for a in words.split("|")]
    return "|".join(dict.fromkeys(alts))

# Dec 7, render 637: The Verge's "Here are the first photos from NASA's new Roman Space Telescope" drew NASA's 2025 photo of
# the telescope standing in Goddard's clean room (entity:nasa). On the card, "Here are the first photos" sits over the picture
# and says the picture is one of them. A headline that presents pictures takes one of those pictures, taken in the days around
# the story, or none: a file photo of the subject is a stand-in, like the stadium for a play.
_PICTURE_NOUNS = r"(?:photos?|photographs?|images?|pictures?|pics|footage|snapshots?)"
_PRESENTS_PICTURES_RE = re.compile(
    r"\b(?:here(?:'s|’s| are| is)|see|look at|take a look at|check out)\s+(?:[\w’'-]+\s+){0,4}?" + _PICTURE_NOUNS + r"\b|"
    r"\bfirst(?:-ever)?\s+(?:[\w’'-]+\s+){0,2}?" + _PICTURE_NOUNS +
    r"(?=\s+(?:from|of|by|taken|captured|shot|inside|show|shows|reveal|reveals)\b|\s*$|\s*[:,;.!?—–])|"
    r"\b(?:new|latest|stunning|striking|incredible|rare|never-before-seen|dramatic)\s+(?:[\w’'-]+\s+)?" + _PICTURE_NOUNS +
    r"\s+(?:from|of|show|shows|showed|reveal|reveals|revealed|capture|captures|captured)\b|"
    r"\b(?:photo|photograph|image|picture|video|footage|snapshot)\s+(?:shows|showed|reveals|revealed|captures|captured)\b|"
    r"\b(?:photos|photographs|images|pictures|videos|snapshots)\s+(?:show|showed|reveal|revealed|capture|captured)\b|"
    r"^\s*(?:photos?|pictures|in (?:photos|pictures)|photo gallery|gallery)\s*[:|–—-]", re.I)


def presents_pictures(title: str, kind: str = "rss") -> bool:
    """A headline that presents pictures ("Here are the first photos from NASA's new Roman Space Telescope", "Photos show
    the damage", "PHOTOS: ..."): the picture under it reads as one of them, so a file photo of the subject will not do.
    Only an outlet's article is affected; a video link carries its own frame."""
    return kind == "rss" and bool(_PRESENTS_PICTURES_RE.search(title or ""))


_NAMED_TO_ROLE_RE = re.compile(r"\b(?:names?|named|appoints?|appointed|taps|tapped|tabs|tabbed)\b(?:[^.]|\b(?:dr|jr|sr|st|mr|mrs|ms|lt|sgt|gen|col|rev)\.){0,50}?\b(?:interim |acting |new )?"
                               r"(?:head coach|coach|athletic director|coordinator|police chief|fire chief|chief|superintendent|"
                               r"president|ceo|director|manager|chancellor|provost|dean|principal|commissioner)\b|"
                               # Dec 1, render 446: the City of Fort Worth's "McNamara returns to Fort Worth Convention Center as general
                               # manager" drew the convention center (June 2016): a person arriving "as" a role is a job changing hands
                               r"\b(?:returns?|returning|joins?|joining|arrives?|steps in|comes back)\b.{0,60}\bas (?:its |the |new |interim |acting |assistant |associate |deputy )*"
                               r"(?:general manager|gm|head coach|coach|athletic director|coordinator|police chief|fire chief|chief|"
                               r"superintendent|president|ceo|executive director|director|manager|chancellor|provost|dean|principal|"
                               r"commissioner)\b")
# a job changing hands is a happening only for a person in a role: "TCU interim HC Andy Avalos introduced", "Fort Worth hires
# new police chief"; "Fort Worth introduces new recycling carts" is a program
PERSONNEL_WORDS = {" introduced", " introduces", "named interim", "names interim", " hires ", " hired ", "promoted to", "takes over as"}
_ROLE_RE = re.compile(r"\b(?:coach|hc|coordinator|chief|superintendent|manager|ceo|president|director|athletic director|ad|"
                      r"quarterback|qb|pastor|principal|commissioner|chancellor|provost|dean)\b")


# result verbs that mean a game only when the headline is about sports: "Gas prices drop", "Fort Worth wins grant",
# "Texas tops list" are not things that happened in front of a camera
SPORTS_ONLY_RESULT_WORDS = {" beat ", " beats ", " wins ", " won ", " loses ", " lost ", " falls to ", " fall to ", " falls in ",
                            " fell to ", " drops ", " dropped ", " edges ", " edged ", " tops ", " topped ", " top the ", " edge ",
                            " drop ", " blank ", " sweep ", " outlast ", " win at ", " win against ", "with win", "with a win",
                            " loss at ", " loss against ", " road win", " home win"}
_PLAIN_TEAM_WORDS = {"texans", "stars", "bears", "cougars", "mustangs", "wings", "team", "fc"}   # "fewer Texans are hitting the road"
# "series of" is a quantity, not a playoff series: Nov 24, "Paxton drops series of high-profile Texas lawsuits after election
# loss" read as a game result and wanted a picture of the "game"
_SPORTS_CUE_RE = re.compile(r"\b(?:tcu|smu|unt|uta|baylor|texas tech|texas a&m|byu|ucf|lsu|usc|ucla|notre dame|ohio state|penn state|"
                            r"home finale|senior day|shootout|power play|hat trick|home runs?|homers?|series(?! of\b)|"
                            r"game|games|season|playoffs?|coach|quarterback|qb|touchdowns?|tds?|innings?|overtime|halftime|"
                            r"match|tournament|title|championship|bowl|league|conference|nfl|nba|mlb|nhl|mls|ncaa|big 12|sec|"
                            r"no\. \d+|\d{1,3}-\d{1,3}|vs\.?|football|basketball|baseball|soccer|hockey|volleyball|softball)\b")


# Dec 12, render 782: Fort Worth Weekly's "The Music Awards Ballot for 2026 is Now Live!" searched "Music Awards" and drew
# Commons' "2024 Aotearoa Music Awards" (New Zealand's awards show, its "AMA" letters on the stage) for the Weekly's own Fort
# Worth Weekly Music Awards: every town and every country has its music awards, so an awards name is a generic event's too
GENERIC_EVENT_WORDS = ("parade", "festival", "market", "fair", "show", "lights", "run", "race", "marathon", "gala", "expo", "fest",
                       "jubilee", "carnival", "rodeo", "powwow", "pow-wow", "tour", "walk", "ride", "awards", "award")


def is_generic_event(name: str) -> bool:
    """'Parade of Lights', 'Christmas Market', 'Turkey Trot', 'Music Awards': names that many towns use, so a file carrying the
    name alone may show another town's event (Lake Mead has a Parade of Lights too; New Zealand has its Music Awards)."""
    return any(w in name.lower().split() for w in GENERIC_EVENT_WORDS)


# Dec 11, render 748: the Fort Worth Business Press's "Howdy, Fort Worth! Howdy Honey Brings Its Coffee and Bakery Concept to
# North Main" searched "North Main" and drew "100 North Main Street, Winston-Salem" (a North Carolina office tower): a street's
# name is every town's street, so its file must name the story's city too, as a generic event's must, and with no city to
# check it against (a story set elsewhere) a street is no picture
_STREET_SUFFIX_RE = re.compile(r"\s(?:street|st|avenue|ave|boulevard|blvd|road|rd|drive|lane|parkway|pkwy|freeway|fwy)\.?$", re.I)
_MAIN_STREET_RE = re.compile(r"^(?:(?:north|south|east|west|n|s|e|w)\.?\s+)?main$", re.I)


def is_street(name: str) -> bool:
    """'North Main', 'Main Street', 'University Drive', 'W. Magnolia Ave.': a street's name, which many towns share."""
    low = " ".join((name or "").split())
    return bool(_MAIN_STREET_RE.match(low) or _STREET_SUFFIX_RE.search(low))


ANIMAL_WORDS = {"hippo": "hippo|hippopotamus|hippos", "giraffe": "giraffe|giraffes", "elephant": "elephant|elephants", "gorilla": "gorilla|gorillas",
                "tiger": "tiger|tigers", "lion": "lion|lions", "panda": "panda|pandas", "rhino": "rhino|rhinoceros|rhinos", "otter": "otter|otters",
                "penguin": "penguin|penguins", "zebra": "zebra|zebras", "flamingo": "flamingo|flamingos", "koala": "koala|koalas",
                "cheetah": "cheetah|cheetahs", "jaguar": "jaguar|jaguars", "bear": "bear|bears", "wolf": "wolf|wolves", "sloth": "sloth|sloths",
                "okapi": "okapi", "lemur": "lemur|lemurs", "alligator": "alligator|alligators", "longhorn": "longhorn|longhorns", "bison": "bison"}


def animal_in(title: str) -> str:
    """'San Antonio Zoo mourns Fiona, Timothy the hippo's sweetheart' -> 'hippo|hippopotamus|hippos': a zoo story's picture
    must show the animal the headline is about, not an inspection of an ocelot in the same zoo."""
    words = re.findall(r"[a-z]+", (title or "").lower())
    for w in words:
        if w in ANIMAL_WORDS:
            return ANIMAL_WORDS[w]
        if w.endswith("s") and w[:-1] in ANIMAL_WORDS:
            return ANIMAL_WORDS[w[:-1]]
    return ""


BRAND_POSSESSIVE_VERBS = {"closes", "opens", "announces", "says", "plans", "brings", "adds", "cuts", "debuts", "expands", "launches", "files", "sues",
                          "names", "hires", "is", "are", "will", "has", "to", "set", "sets", "shuts", "shutters", "comes", "coming", "opening", "closing",
                          "recalls", "offers", "drops", "raises", "lays", "eyes", "unveils", "wants", "gets", "returns", "arrives", "lands"}


# a school or a place named in a sports headline is the team: "Notre Dame" found the Paris cathedral (Nov 21, render 107)
SPORT_CONTEXT = ("football|basketball|baseball|softball|soccer|hockey|volleyball|athletics|stadium|arena|ballpark|field|court|team|"
                 "players|player|quarterback|coach|fighting irish|mustangs|horned frogs|longhorns|aggies|bears|cougars|mean green|"
                 "red raiders|mavericks|cowboys|rangers|wings|texans|astros|rockets|spurs|stars")
# a sculpture, a plaque or a mural of an organisation is not its news: a Salvation Army memorial relief for a meal service
ART_WORDS = ("sculpture", "statue", "relief", "plaque", "memorial", "monument", "bust", "mural", "painting", "drawing", "engraving",
             "stained glass", "headstone", "grave",
             # Dec 15, render 899: Commons titles its files in the language of the place, and "Stèle à la mémoire des victimes du
             # génocide des Tutsi au Rwanda" (a stone in Paris's Père-Lachaise) passed every English word above
             "stèle", "stele", "stela", "mémorial", "statua", "denkmal", "gedenk", "mahnmal")


_GENERIC_CONTEXT = {"winners", "winner", "after", "before", "about", "their", "there", "these", "those", "where", "which", "while",
                    "years", "first", "since", "under", "other", "today", "night", "season", "video", "photos", "watch", "update",
                    "report", "could", "would", "should", "still", "again", "every", "never", "always", "people",
                    # Dec 30, render 1458: "Family files wrongful death lawsuit against city of Rowlett, ..., DART ..." asked a
                    # DART file for "file" or "against", and every Commons file's address ends in "File:...": a lawsuit's verb
                    # and its preposition say nothing about what a photo shows
                    "files", "filed", "filing", "against"}


_SHORT_CONTEXT = {"tour", "band", "show", "song", "film"}
# a band's tour headline takes a photo of the band on stage: Nov 24, "U2 will bring 'Greatest Show' to Arlington on 2027 world
# tour" needed "bring", "greatest" or "world" in the file name, and "U2 performing in Paris ... on Experience and Innocence
# Tour" had none of them
_STAGE_CONTEXT = ("tour", "tours", "concert", "concerts", "performing", "performs", "perform", "live", "stage", "show")


def _context_words(title: str, name: str) -> list[str]:
    """The headline's other distinctive words ("awards", "artist", "jelly"), singular and plural, that a photo of a bare
    acronym must also carry: CMA is the Country Music Association and a Volvo car platform."""
    out: list[str] = []
    words = re.findall(r"[a-z]+", (title or "").lower())
    for w in words:
        if (len(w) < 5 and w not in _SHORT_CONTEXT) or w == name.lower() or w in STOP or w in _GENERIC_CONTEXT or w in PLACES:
            continue
        for form in (w, w[:-1] if w.endswith("s") else f"{w}s"):
            if form not in out:
                out.append(form)
    if any(w in ("tour", "concert", "concerts") for w in words):
        out += [w for w in _STAGE_CONTEXT if w not in out]
    return out


# Dec 10, render 735: WFAA's "SMU extends Nike deal, launches first-of-its-kind 'Nike 101' course" searched "SMU" and drew
# Flickr's "SMU Kwa Geok Choo law library", the glass dome of Singapore Management University's law library: a school's
# initials are other schools' initials too (Singapore Management University and Saint Mary's University are SMU, Tokyo City
# University is TCU, the Utah Transit Authority is UTA). A known acronym skips the headline-context check above, so the file
# must say which school it is another way: by its full name, its teams, its city or its stadium
SCHOOL_ACRONYM_WORDS = {
    "smu": "southern methodist|mustang|mustangs|peruna|dallas|university park|ford stadium|moody coliseum",
    "tcu": "texas christian|horned frog|horned frogs|frogs|fort worth|amon carter|amon g carter|schollmaier",
    "unt": "north texas|mean green|denton",
    "uta": "ut arlington|texas arlington|texas at arlington|arlington|mavericks|mavs",
}


AIRLINE_NAMES = {"american airlines", "southwest airlines", "southwest", "delta air lines", "delta", "united airlines", "spirit airlines",
                 "frontier airlines", "alaska airlines", "jetblue", "envoy air", "american eagle"}
AIRCRAFT_WORDS = "aircraft|airplane|plane|jet|jetliner|airliner|boeing|airbus|embraer|737|757|767|777|787|a319|a320|a321|a330|livery|terminal"

# Dec 16, render 917: The Texas Tribune's "I requested Flock photos of my car to see how closely the cameras are watching" searched
# "Flock" and drew Commons' "Mixed Flock Longspur Lark Bunting", birds feeding in the snow. A police technology company named with
# an ordinary word is that word too (Flock Safety's plate cameras and a flock of birds or sheep, Ring's doorbells and a ring, Axon's
# body cameras and a nerve cell's axon): the file must show the company's camera or device
# Dec 25, renders 1283-1284: a headline about license plate cameras themselves ("Future of Flock cameras in North Texas could
# become clearer in 2027": their state funding, rules and oversight) planned a search for "Future of Flock" and found nothing,
# though the library holds Flock Safety's camera on its pole (topic plate-camera). The company's name counts only capitalized
# and with its cameras, so fans who flock to a game and a flock of geese stay what they are (filters.plate_camera_policy too)
PLATE_CAMERA_RE = re.compile(r"\bFlock(?:\s+Safety)?\s+(?i:cameras?|license[\s-]plate|plate[\s-]readers?|readers?|systems?|"
                             r"network)\b|\bFlock\s+Safety\b|(?i:\b(?:automated\s+)?license[\s-]plate\s+(?:readers?|cameras?|"
                             r"scanners?|recognition)\b|\bplate[\s-]readers?\b|\bALPRs?\b)")


def plate_camera_headline(title: str, category: str) -> bool:
    """The headline is about license plate cameras themselves, and the camera is its picture: never for a crime, a crash,
    breaking news or a game, and never for something that happened ("Man arrested for smashing Flock camera"): the Edina
    camera is not that camera, and a happening takes its own picture or none (render 1284)."""
    if category in ("crime", "breaking", "traffic", "sports") or not PLATE_CAMERA_RE.search(title or ""):
        return False
    return not happened(title)


POLICE_TECH_NAMES = {
    "flock": "safety|camera|cameras|license plate|license plates|plate reader|plate readers|alpr|lpr",
    "ring": "doorbell|doorbells|video doorbell|security camera|security cameras|camera|cameras|neighbors app",
    "axon": "taser|tasers|body camera|body cameras|bodycam|bodycams|body cam|body worn|dash camera|dashcam",
}

# Dec 13, render 823: Variety's "Universal Crosses $2 Billion at the Domestic Box Office, Becoming First Studio to Reach
# Milestone in 2026" searched "Universal" and drew Commons' "Universal Store Booragoon, 2026 (01).jpg": a shop of the
# Australian clothing chain Universal Store in a Perth shopping centre, a SALE banner across its window. A film studio's name
# is a clothing chain's, a record label's, a theme park's or a merchandise store's too, so in a headline about films the file
# must say it is the studio or its films: its pictures, its studios and backlot, a premiere
FILM_STUDIO_NAMES = {"universal", "universal pictures", "paramount", "paramount pictures", "warner bros", "warner brothers",
                     "warner bros pictures", "disney", "walt disney", "walt disney studios", "sony pictures", "lionsgate", "mgm",
                     "amazon mgm", "amazon mgm studios", "a24", "neon", "focus features", "searchlight", "searchlight pictures",
                     "columbia pictures", "20th century studios", "pixar", "dreamworks", "dreamworks animation", "illumination",
                     "legendary", "legendary pictures", "blumhouse", "angel studios"}
STUDIO_WORDS = "pictures|studio|studios|film|films|movie|movies|backlot|soundstage|sound stage|premiere|water tower"
_FILM_HEADLINE_RE = re.compile(r"\b(?:box[- ]office|opening weekend|ticket sales|studios?|films?|movies?|motion pictures?|"
                               r"theatrical(?:ly)?|blockbusters?|sequels?)\b", re.I)


def film_studio(name: str, title: str) -> bool:
    """A film studio named in a headline about films ("Universal Crosses $2 Billion at the Domestic Box Office"): its picture
    is the studio or its films, never a shop or another company that shares the name."""
    low = " ".join((name or "").lower().replace(".", " ").split())
    return low in FILM_STUDIO_NAMES and bool(_FILM_HEADLINE_RE.search(title or ""))

# Dec 9, render 695: FOX 4's "White Castle sells 210,000 sliders in first week in Texas" searched "White Castle" and drew
# "2025-07-11 White Castle top West window.jpg", the ruined White Castle in Monmouthshire, Wales: a stone window and two
# jackdaws. A restaurant chain's picture is its restaurant, its sign or its food, and a chain's name is a castle, a hut, a
# garden, a queen, a king or a cartoon sailor as often as it is the chain: the file must say it is the restaurant
RESTAURANT_CHAIN_NAMES = {"white castle", "waffle house", "pizza hut", "pizza inn", "olive garden", "shake shack", "taco bell",
                          "dairy queen", "burger king", "jack in the box", "golden corral", "golden chick", "red lobster",
                          "cracker barrel", "texas roadhouse", "sonic", "sonic drive-in", "subway", "wendy's", "popeyes", "chili's",
                          "denny's", "arby's", "twin peaks", "hooters", "bahama buck's", "babe's"}
RESTAURANT_WORDS = ("restaurant|restaurants|burger|burgers|hamburger|hamburgers|slider|sliders|fast food|drive thru|drive through|"
                    "drive in|diner|menu|storefront|store|location|sign|signage|franchise|eatery|food|meal|meals|pizza|taco|tacos|"
                    "fries|chicken|coffee|cafe|kitchen|grill")
_RESTAURANT_TITLE_RE = re.compile(r"\b(?:restaurants?|burgers?|hamburgers?|sliders?|fast[- ]food|drive[- ]thrus?|drive[- ]ins?|"
                                  r"menus?|diners?|eatery|eateries|franchisees?)\b", re.I)


def restaurant_chain(name: str, title: str, category: str) -> bool:
    """A restaurant chain named in a headline: one whose name means something else too ("White Castle", "Olive Garden"), or
    any company a food or business headline calls a restaurant ("... sells 210,000 sliders"). Its photo must say restaurant."""
    low = " ".join((name or "").lower().split())
    if low in RESTAURANT_CHAIN_NAMES:
        return True
    return category in ("food", "business") and bool(_RESTAURANT_TITLE_RE.search(title or "")) and not is_venue(name)


# Dec 10, render 716: WFAA's "The Rustic opening second North Texas location at Grandscape in The Colony" searched "Rustic" and
# drew Commons' "Early stage of rustic pupa" (a moth's pupa on a leaf): a one-word name that the headline writes only after
# "The" is the name with its article (The Rustic, a restaurant and music venue), and the bare word is an ordinary adjective.
# The search and the file keep the article
def article_name(name: str, title: str) -> bool:
    """'The Rustic': a one-word name that the headline only ever writes after "The" is searched with its article."""
    if len(name.split()) != 1 or name.isupper() or _known_subject(name.lower()) or _is_place(name):
        return False
    hits = list(re.finditer(r"\b" + re.escape(name) + r"\b", title or ""))
    return bool(hits) and all(re.search(r"\bthe\s+$", (title or "")[:h.start()], re.I) for h in hits)


def provider_queries(plan: SubjectPlan, title: str, category: str, *, people_allowed: bool = False, city: str = "") -> list[tuple[tuple, str]]:
    """(query tuple, subject label) pairs for the search providers, one named subject at a time.

    A venue is searched for as a building (its Commons category, then "exterior"/"building"), never as somebody else's
    show inside it: a K-pop night at Dickies Arena is not a picture of Sunday's basketball showcase. Any other subject
    (a company, a team, a person) must appear in the file name or title, newest uploads first, and photos of concerts or
    games are skipped unless the story itself is that concert or game."""
    low_title = (title or "").lower()
    performer_story = category in ("events", "culture") or any(w in low_title for w in ("concert", "tour", "live", "festival", "show"))
    out: list[tuple[tuple, str]] = []
    if plan.private:
        return []                                      # 'Uncle Mike': a private person, whose namesakes are strangers (render 680)
    for name in plan.search_names[:3]:
        if category in ("crime", "breaking") and responder_agency(name):
            continue                                   # the police SUV is the beat, not the stabbing (render 581)
        if category == "sports" and len(name.split()) <= 2 and name.lower() in TEAM_FULL_NAMES:
            from ..filters import other_teams_nickname
            if other_teams_nickname(title or ""):
                continue                               # "Oklahoma State ... Cowboys'": not the Dallas Cowboys (Nov 25)
            name = TEAM_FULL_NAMES[name.lower()]        # "Mavericks" -> "Dallas Mavericks", never OS X Mavericks
        elif category == "sports" and len(name.split()) == 1 and not name.isupper():
            continue                                   # "Clippers", "Timbers": a bare nickname finds hair clippers and lumber
        elif len(name.split()) == 1 and name.lower() in ("stars", "wings", "texans"):
            continue                                 # outside sports a bare "Stars", "Wings" or "Texans" is a show's cast,
                                                       # chicken wings or the state's people: render 1234's "Stars" drew
                                                       # "Stars of the Year 2026, Hanover", a trailer-industry award
        words = (" ".join(name.lower().split()),)      # the whole name, in order: "Ty Myers" is not "Ty Cobb at Fort Myers"
        brand_spelled = False
        if len(name.split()) == 1:
            m = re.search(re.escape(name) + r"(?:'s|’s)\s+(\w+)", title or "", re.I)
            if m and m.group(1).lower() in BRAND_POSSESSIVE_VERBS:
                words = (f"{name.lower()}'s|{name.lower()}’s|{name.lower()}s",)   # "Portillo's closes": the chain, never a Coronel Pedro Portillo
                brand_spelled = True
        if not brand_spelled and article_name(name, title or ""):
            name = f"The {name}"                       # "The Rustic", never a rustic moth's pupa (render 716)
            words = (name.lower(),)
        if city and is_generic_event(name) and city.lower() not in name.lower():
            words = words + (city.lower(),)             # a generic event name needs the city too: Lake Mead has a Parade of Lights
        if is_street(name):
            if not city:
                continue                               # a street with no city to check it against is any town's street
            if city.lower() not in name.lower():
                words = words + (city.lower(),)         # North Main is Winston-Salem's too (render 748)
        animal = animal_in(title)
        if animal:
            words = words + (animal,)                   # a zoo story's picture shows the animal, not an inspection of another one
        if light_show(title):
            words = words + (LIGHT_WORDS,)              # a holiday light show takes a picture of the lights, never the venue by day
        if name.lower() in ("santa", "santa claus", "st. nick", "saint nick"):
            # Dec 1, render 449: "visit from Santa" found "Schenna (IT), Chiesa di Santa Maria Assunta" (a church in Italy at
            # night): Santa the person comes with Christmas in the file's title, never a Santa Maria, Santa Fe or Santa Clara
            words = words + ("claus|christmas|xmas|holiday|holidays|sleigh|reindeer|elf|elves|north pole",)
        if len(name.split()) == 1 and name.isupper() and len(name) <= 5 and not _known_subject(name.lower()):
            context = _context_words(title, name)
            if not context:
                continue                               # a bare acronym with nothing to check it against
            words = words + ("|".join(context),)       # Nov 23: "CMA" (the awards) found a Volvo XC40 built on Volvo's CMA platform
        elif len(name.split()) == 1 and name.lower() in SCHOOL_ACRONYM_WORDS:
            words = words + (SCHOOL_ACRONYM_WORDS[name.lower()],)   # Southern Methodist, never Singapore Management (render 735)
        if len(name.split()) == 1 and re.search(r"[‘'\"“]" + re.escape(name) + r"[’'\"”]", title or ""):
            # a one-word title in quotes is a work (a film, a show, an album): Nov 24, Texas Monthly's "Road to 'Heartland'"
            # searched "Heartland" and found a Flanders art-history chart. The file must also name the medium.
            words = words + ("film|movie|netflix|series|musical|album|premiere|cast|trailer|poster",)
        if name.lower() in AIRLINE_NAMES:
            # Nov 30, render 422: "American Airlines to bring more than 85 World War II veterans to Hawaii" drew a Flickr
            # snapshot of a flight attendant and a passenger in a 1970s cabin: an airline's picture is its aircraft
            words = words + (AIRCRAFT_WORDS,)
        if name.lower() in POLICE_TECH_NAMES:
            words = words + (POLICE_TECH_NAMES[name.lower()],)   # Flock Safety's camera, never a flock of birds (render 917)
        if film_studio(name, title or ""):
            words = words + (STUDIO_WORDS,)             # Universal the studio, never the Universal Store clothing chain (render 823)
        if restaurant_chain(name, title or "", category) and not brand_spelled:
            words = words + (RESTAURANT_WORDS,)         # White Castle the burger chain, never the castle in Wales (render 695);
                                                        # "Portillo's" spelled as the brand already is the chain
        facility = facility_words(title or "")
        if facility and not is_venue(name):
            from .library import names_any
            if not names_any(name, facility):
                words = words + (facility,)             # Walmart's distribution center, never a Walmart store aisle (render 702)
        if retail_site_named_station(name, title or ""):
            words = words + (RETAIL_SITE_WORDS,)        # Cleburne Station the shopping center, never the Amtrak depot (render 974)
        label = f"entity:{name.lower()}"
        if looks_like_person(name) and not people_allowed:
            continue                                   # a stranger with the same name is the worst mistake a page can make
        if is_venue(name) and not animal:              # a zoo with an animal in the headline is searched for the animal, not the gate
            venue_avoid = PERFORMANCE_WORDS + venue_interior_avoid(title)   # the building, not its locker room (render 581)
            out += [((f"category:{name}", venue_avoid, words), label),
                    ((f"{name} exterior", venue_avoid, words), label),
                    ((f"{name} building", venue_avoid, words), label),
                    ((f"fresh:{name}", venue_avoid, words), label),
                    ((name, venue_avoid, words), label)]
        else:
            avoid = () if performer_story else PERFORMANCE_WORDS
            # a headline about a memorial may show it, in any spelling ("stele" lets "Stèle ..." through)
            avoid = avoid + tuple(w for w in ART_WORDS if _fold(w) not in _fold(low_title))
            if not animal:
                avoid = avoid + ("inaturalist",)      # a species record: a "Texas Two-step Flasher" firefly for a lottery game (Nov 23)
            if category == "sports" and name not in TEAM_FULL_NAMES.values():
                words = words + (SPORT_CONTEXT,)          # "Notre Dame football", never Notre-Dame de Paris
            if category == "sports" and not re.search(r"\bvisit", low_title):
                # Nov 26: "Dallas Cowboys Players and Cheerleaders Visit Fort Sill" (a base visit) was drawn twice for Thanksgiving
                # game stories: a team's visit somewhere is another event, never the game
                avoid = avoid + ("visit", "visits", "visiting", "visited")
            out += [((f"fresh:{name}", avoid, words), label), ((name, avoid, words), label)]
    return out


EVENT_WORDS = ("game", "concert", "tour", "festival", "parade", "ceremony", "opening", "ribbon", "rally", "protest", "march", "vigil",
               "funeral", "graduation", "fair", "rodeo", "race", "marathon", "tournament", "playoff", "championship", "showdown",
               "showcase", "bell", "ipo", "launch", "storm", "tornado", "flood", "fire", "crash", "wreck", "shooting")


def wants_recent_picture(title: str, category: str, kind: str = "") -> bool:
    """A story about something that happened wants a picture from that happening, not a file photo of the place: a
    swearing-in too (render 1559), so the search asks first for a picture taken at the ceremony."""
    low = (title or "").lower()
    return kind in ("event", "event_roundup", "nws_alert") or category in ("events", "sports", "breaking") or \
        any(w in low for w in EVENT_WORDS) or bool(_CEREMONIES_RE.search(title or "")) or oath_taken(title)


_WEEKDAY_TAIL_RE = re.compile(r"(?:\s+(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Tonight|Today))+$")
_COMPETITION_RE = re.compile(r"\b(?:cup|championship(?: game)?|tournament|playoffs?|cfp|college football playoff|final four|"
                             r"group stage|knockout|title game|conference title|bowl game)\b", re.I)
# Dec 31, render 1480: the Super Bowl without its number (or year) is every year's game, in another city with other teams;
# "Super Bowl-winning" is that game too
_BARE_SUPER_BOWL_RE = re.compile(r"\s*\bsuper\s+bowl\b(?!\s+(?:[lxvi]+|\d{1,3}|(?:19|20)\d\d)\b)(?:-[a-z]+)?\s*", re.I)
_LOCAL_LEAD_RE = re.compile(r"(?:the\s+)?(?:dallas\s+|texas\s+|fort worth\s+)?(?:cowboys|mavericks|mavs|stars|rangers|wings|fc dallas|"
                            r"tcu|horned frogs|frogs)\b", re.I)
_VISIT_RE = re.compile(r"\b(?:visit|visits|visiting|travel to|travels to|head to|heads to)\s+(?:the\s+)?"
                       r"([A-Z][\w&.'’-]*(?:\s+[A-Z][\w&.'’-]*){0,3})")
_VENUE_NAME_RE = re.compile(r"\b(?:arena|stadium|field|center|centre|park|coliseum|hall|speedway|ballpark|dome|gardens?|club|"
                            r"bowl|course|pavilion|amphitheater|amphitheatre|theater|theatre)\b", re.I)
# Dec 4, render 536: "North Texas sailor returns home nearly 85 years after attack on Pearl Harbor" searched "Pearl Harbor" and
# drew the Pearl Harbor Survivors Association's embroidered patch: a place named only after "years after" is where something
# happened long ago, not this story's subject (a homecoming in North Texas), so it is no picture
# Dec 5, render 560: "WWII veterans travel to Hawaii to commemorate 85th anniversary of Pearl Harbor attack" searched "Pearl
# Harbor" and drew a shipyard crew coiling a hose: "the 85th anniversary of" names history the same way "85 years after" does
_HISTORY_CLAUSE_RE = re.compile(r"(?:\b(?:years?|decades?|centur(?:y|ies)|generations?)\s+(?:after|since|following)|"
                                r"(?:\b[\w-]+(?:st|nd|rd|th)\s+)?\banniversary\s+of)\b([^,:;—–]*)", re.I)


_COUNT_WORDS = frozenset("""a an the one two three four five six seven eight nine ten eleven twelve fifteen twenty thirty forty fifty
    sixty seventy eighty ninety hundred dozen few several many some nearly almost about over more than just only""".split())


def history_only(entity: str, title: str) -> bool:
    """True when the headline names `entity` only inside an "N years after ..." clause: history, not the story. A headline
    that opens with the clause ("63 years since JFK assassination in Dallas") is about that history, so it keeps it."""
    low, name = (title or "").lower(), (entity or "").lower()
    m = _HISTORY_CLAUSE_RE.search(low)
    if not m or not name or name not in m.group(1) or name in low[:m.start()] or name in low[m.end():]:
        return False
    return any(w not in _COUNT_WORDS for w in re.findall(r"[a-z]+", low[:m.start()]))


_OPPONENT_RE = re.compile(r"\b(?:ahead of|before|against|vs\.?|versus|facing|to face|at)\s+(?:the\s+)?(?:No\.\s*\d+\s+)?"
                          r"([A-Z][\w&.'’-]*(?:\s+[A-Z][\w&.'’-]*){0,3})")


# the U.S. Congress itself ("Congress", "the U.S. Congress"): the Library of Congress, Congress Avenue and Hotel Congress are
# other things, each searched under its own full name (render 758)
_CONGRESS_RE = re.compile(r"^(?:(?:the|u\.?\s?s\.?|united states)\s+)?congress$", re.I)

# Dec 15, render 899: The Hollywood Reporter's "Oscars 2027: Rwanda, Philippines Earn First-Ever International Feature Shortlist
# Spots" searched "Rwanda" and drew the stele to the victims of the genocide against the Tutsi in Paris's Père-Lachaise cemetery.
# In an awards race a country is its entry (Rwanda is Marie-Clementine Dusabejambo's "Ben'Imana"), never its landscape, its
# flag or its memorials
_AWARDS_RACE_RE = re.compile(r"\b(?:oscars?|academy awards?|golden globes?|emmys?|baftas?|palme d'or|cannes|international feature|"
                             r"foreign[- ]language (?:film|feature)|best picture|eurovision|miss (?:universe|world|international|earth))\b",
                             re.I)


from ..textutil import fold as _fold     # "Stèle à la mémoire" -> "stele a la memoire"


# Dec 18, render 988: Variety's "Global Box Office to Slip to $34.9 Billion in 2027 as China Rebounds, Gower Street Predicts"
# searched "China" and drew a German map of the country's inland ports and waterways. In a headline about a market's numbers
# (box office, sales, prices, demand, an economy, a forecast, a sum of money or a percentage) a country is that market, never
# a place to photograph
_MARKET_HEADLINE_RE = re.compile(r"\b(?:box[- ]office|ticket sales|sales|revenues?|earnings|profits?|prices?|demand|markets?|"
                                 r"econom(?:y|ies|ic)|gdp|exports?|imports?|tariffs?|inflation|recession|forecasts?|projections?|"
                                 r"predicts?|estimates?|rebound(?:s|ed|ing)?|slump(?:s|ed|ing)?|percent)\b|"
                                 r"\$\s?[\d.,]+\s?(?:[mbt]\b|million\b|billion\b|trillion\b)|\d\s?%",
                                 re.I)
# the file-name country list leaves out China (porcelain), Mexico (New Mexico) and the U.S.; in a market headline they are markets
_MARKET_PLACES = frozenset({"china", "mexico", "united states", "u.s.", "us", "usa", "america", "south korea", "north korea",
                            "hong kong", "britain", "great britain", "uk", "u.k.", "europe", "european union", "eu", "asia",
                            "africa", "latin america", "cuba"})


def is_country(entity: str) -> bool:
    """A country (or a continent or union of them), by the providers' file-name list and the names it leaves out."""
    from .providers import _COUNTRIES
    name = re.sub(r"^the\s+", "", (entity or "").strip().lower())
    return name in _COUNTRIES or name in _MARKET_PLACES


# Dec 28, render 1412: with UT Arlington read as who its historian is, WFAA's "Historian from UT Arlington returned from Cuba
# days before strike" took "Cuba" for its subject and planned a search for a picture of Cuba: a stranger's street in Havana for
# a historian. A country is where a story happens or what a person studies, never what its picture shows, whatever word comes
# before it (the market, setting and awards rules are its first cases). The countries is_country knows and the few it does not,
# without the names a headline also gives a person, a team or a food: Wales, Chile, "21-year-old Britain, once accepted to
# Texas A&M", "UK" (Kentucky's Wildcats) and "US"
_PLANNER_COUNTRIES = frozenset({"congo", "south sudan", "gaza", "west bank", "northern ireland", "uae", "puerto rico",
                                "middle east"})
_NOT_PLANNER_COUNTRIES = frozenset({"wales", "chile", "britain", "uk", "us"})


def named_country(entity: str) -> bool:
    """A country (or a continent or union of them) by its name alone, never what a story's picture shows (render 1412)."""
    name = re.sub(r"^the\s+", "", (entity or "").strip().lower())
    return name not in _NOT_PLANNER_COUNTRIES and (name in _PLANNER_COUNTRIES or is_country(name))


def market_country(entity: str, title: str) -> bool:
    """A country named in a headline about a market's numbers stands for that market, not for a place to photograph."""
    return bool(_MARKET_HEADLINE_RE.search(title or "")) and is_country(entity)


# Dec 18, render 989: NBC 5's "$67,000 hospital bill keeps man in China after emergency surgery" (a North Texas man held in a
# Shenzhen hospital until his bill is paid) searched "China" and drew a booth model at a camera expo. A country the headline
# names only as where things happen ("detention in Indonesia", "hippo meat in Kenya", "data centers boom in Brazil") is the
# story's setting: its picture shows none of what happened there
_SETTING_PREP_RE = re.compile(r"\b(?:in|inside)\s+(?:the\s+)?$", re.I)


# a vehicle's load: "18-wheeler hauling Pepsi", "train carrying Toyota pickups", "truck loaded with Shiner Bock" (render 1455)
_CARGO_RE = re.compile(r"\b(?:cars?|vehicles?|trucks?|pickups?|vans?|trailers?|18-wheelers?|semis?|semi-trucks?|tractor-trailers?|"
                       r"big rigs?|tankers?|trains?|freight trains?|planes?|jets?|cargo planes?|ships?|barges?|boats?|flights?)\b"
                       r"(?:\s+[\w'’-]+){0,2}?\s+"
                       r"(?:haul(?:s|ed|ing)?|carr(?:y|ies|ied|ying)|loaded with|transport(?:s|ed|ing)|full of|filled with|"
                       r"packed with|stacked with|delivering|with a load of)\s+(?:an?\s+|the\s+|its\s+)?"
                       r"(?:(?:loads?|cases|pallets|cans|bottles|boxes|shipments?|crates|cargo|tons)\s+of\s+)?$", re.I)


def cargo_name(entity: str, title: str) -> bool:
    """A name the headline gives only as what a vehicle hauls or carries ("18-wheeler hauling Pepsi strikes bridge"): the
    load, not the subject (render 1455)."""
    t = title or ""
    found = list(re.finditer(r"(?<![\w'’])" + re.escape((entity or "").strip()) + r"(?!\w)", t, re.I))
    return bool(found) and all(_CARGO_RE.search(t[:m.start()]) for m in found)


def setting_country(entity: str, title: str) -> bool:
    """A country the headline names only after "in" is where the story happens, not what it is about."""
    if not is_country(entity):
        return False
    t = title or ""
    found = list(re.finditer(r"(?<![\w'’])" + re.escape((entity or "").strip()) + r"(?!\w)", t, re.I))
    return bool(found) and all(_SETTING_PREP_RE.search(t[:m.start()]) for m in found)


def awards_entry(entity: str, title: str) -> bool:
    """A country named in an awards-race headline stands for its film, show or contestant, not for a place to photograph."""
    if not _AWARDS_RACE_RE.search(title or ""):
        return False
    from .providers import _COUNTRIES
    return re.sub(r"^the\s+", "", (entity or "").strip().lower()) in _COUNTRIES


# Dec 24, render 1227: KHOU's "25-year-old woman dies after medical emergency at Polk County Jail" ("Polk County Sheriff Lyons
# has requested a Texas Rangers review after Madison Danielle Berry died following a medical emergency at the county jail", in
# Polk County, northeast of Houston) passed as DFW crime news on "Texas Rangers", held only by the day's crime cap, and the
# subject plan of "Texas Rangers investigating Fort Worth police shooting" put the ballclub first. The Rangers who review a death
# in a jail, investigate a shooting by officers or take over a case are the state police's investigators (the Texas Ranger
# Division of DPS), never the ballclub, unless the story is about baseball
_LAWMEN_RANGERS_RE = re.compile(
    r"\btexas rangers?\s+(?:reviews?|investigations?|probes?|division|unit|investigators?|special agents?|agents?|lieutenant|"
    r"sergeant|captain|company|cold case unit|public integrity unit)\s+(?:of|into|in|found|determined|showed|concluded|said|"
    r"says|is|was|will|after|on|for|and|are|were|has|have|had)\b"
    r"|\b(?:a|an)\s+texas rangers?\s+(?:reviews?|investigations?|probes?|investigators?|special agents?|agents?)\b"
    r"|\btexas ranger division\b"
    r"|\b(?:requested|requests?|requesting|asked|asks|asking|called in|calls in|calling in|notified|notify|contacted|invited|"
    r"brought in|bring in)\s+(?:in\s+)?(?:a\s+|an\s+|the\s+)?texas rangers?\b"
    r"|\btexas rangers?\s+(?:(?:are|is|were|was|will|would|have|has|had)\s+(?:also\s+)?(?:been\s+)?(?:now\s+)?)?(?:to\s+)?"
    r"(?:investigat(?:e|es|ed|ing)|review(?:s|ed|ing)?|called|asked|lead(?:s|ing)?|led|handl(?:e|es|ed|ing)|"
    r"tak(?:e|es|ing) over|took over|looking into|look into|assist(?:s|ed|ing)?|interview(?:s|ed|ing)?)\b"
    r"|\b(?:dps|department of public safety)(?:['’]s)?\s+(?:texas\s+)?rangers?\b"
    r"|\btexas rangers?,?\s+(?:a|the)\s+(?:division|arm|unit|branch)\s+of\b", re.I)
_BASEBALL_RE = re.compile(
    r"\b(?:mlb|baseball|globe life|spring training|world series|al west|american league|minor leagues?|farm system|bochy|"
    r"pitchers?|pitching|outfielders?|infielders?|catchers?|shortstops?|relievers?|bullpen|innings?|home runs?|homers?|rbis?|"
    r"ballpark|ballclub|opening day|postseason|left-hander|right-hander|lhp|rhp|free agents?|batting|hitters?|slugger|"
    r"offseason|roster)\b", re.I)


def lawmen_rangers(text: str | None) -> bool:
    """'requested a Texas Rangers review', 'the Texas Rangers are investigating', 'the Texas Ranger Division': the state police's
    investigators, when nothing in the story is about baseball."""
    t = text or ""
    return bool(_LAWMEN_RANGERS_RE.search(t)) and not _BASEBALL_RE.search(t)


_RANGERS_NAME_RE = re.compile(r"(?:the\s+)?(?:texas\s+)?rangers?", re.I)


def plan_subject(title: str, body: str = "", category: str = "") -> "SubjectPlan":
    """The subject plan, without a team's stadium for a story that is not a game (a blood drive, a toy drive, a job fair held
    there): Nov 23, the Cowboys and Carter BloodCare blood drive went out with an empty June 2020 AT&T Stadium."""
    plan = _plan_subject(title, body, category)
    if lawmen_rangers(f"{title} {body}"):
        lawmen = [e for e in plan.entities if _RANGERS_NAME_RE.fullmatch(e.strip())]
        if lawmen or plan.primary and _RANGERS_NAME_RE.fullmatch(plan.primary.strip()):
            # the Texas Rangers reviewing a death in custody: the state police's investigators, never the ballclub (render 1227)
            plan.entities = [e for e in plan.entities if e not in lawmen]
            plan.entity_topics = [t for t in plan.entity_topics if t not in ("globe-life-field", "texas-rangers", "rangers")]
            if plan.primary and _RANGERS_NAME_RE.fullmatch(plan.primary.strip()):
                plan.primary = plan.entities[0] if plan.entities else None
            if plan.mode in ("search", "entity") and not plan.search_names:
                plan.mode = "institution" if plan.entities else "beat"
    fields = [e for e in plan.entities if agency_field(e)]
    if fields:                                         # "Juvenile Justice": a department's field finds strangers, never the story
        plan.entities = [e for e in plan.entities if e not in fields]
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "beat"
    history = [e for e in plan.entities if not _is_place(e) and history_only(e, title)]
    if history:                                        # "85 years after attack on Pearl Harbor": then, not now (render 536)
        plan.entities = [e for e in plan.entities if e not in history]
        if plan.primary in history:
            plan.primary = plan.entities[0] if plan.entities else None
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "beat"
    congress = [e for e in plan.entities if _CONGRESS_RE.match(e.strip())]
    if congress:
        # Dec 11, render 758: CBS News Texas's "4 North Texas men charged over alleged "kill list" targeting federal judges,
        # members of Congress" searched the web for "Congress" and drew Tucson's Hotel Congress; the word alone also finds
        # Austin's Congress Avenue and India's National Congress party. Congress itself is never searched: whoever else the
        # headline names (the FAA head, Jensen Huang, Pelosi) is, and a story about Congress alone is an institution with no
        # picture of its own (the library's capitol is the Texas Capitol), so it takes a picture of its happening or none
        plan.entities = [e for e in plan.entities if e not in congress]
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "institution"
    entries = [e for e in plan.entities if awards_entry(e, title)]
    if entries:
        # Dec 15, render 899: "Oscars 2027: Rwanda, Philippines Earn First-Ever International Feature Shortlist Spots" searched
        # "Rwanda" and drew a genocide memorial in Paris. The films and people the headline names are searched as before; a race
        # of countries alone has no picture of its own (its films' stills are the studios'), so it takes none
        plan.entities = [e for e in plan.entities if e not in entries]
        if plan.primary in entries:
            plan.primary = plan.entities[0] if plan.entities else None
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "institution"
    markets = [e for e in plan.entities if market_country(e, title)]
    if markets:
        # Dec 18, render 988: "Global Box Office to Slip ... as China Rebounds" searched "China" and drew a map of its inland
        # ports: a country in a market's numbers is the market, and a market has no picture of its own
        plan.entities = [e for e in plan.entities if e not in markets]
        if plan.primary in markets:
            plan.primary = plan.entities[0] if plan.entities else None
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "institution"
    settings_ = [e for e in plan.entities if setting_country(e, title)]
    if settings_:
        # Dec 18, render 989: "$67,000 hospital bill keeps man in China after emergency surgery" searched "China" and drew a
        # camera expo's booth model: the man and his bill are the story, China is where he is, and neither has a picture
        plan.entities = [e for e in plan.entities if e not in settings_]
        if plan.primary in settings_:
            plan.primary = plan.entities[0] if plan.entities else None
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "institution"
    countries = [e for e in plan.entities if named_country(e)]
    if countries:
        # Dec 28, render 1412: "Historian from UT Arlington returned from Cuba days before strike" planned a search for Cuba:
        # the historian is the story and Cuba is where he had been. A country is never what the picture shows
        plan.entities = [e for e in plan.entities if e not in countries]
        if plan.primary in countries:
            plan.primary = next((e for e in plan.entities if not _is_place(e)), None)    # never "Mexico" or "North Texas"
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "institution"
    cargo = [e for e in plan.entities if not _is_place(e) and cargo_name(e, title)]
    if cargo:
        # Dec 30, render 1455: FOX 4's "18-wheeler hauling Pepsi strikes bridge on I-30 in downtown Dallas, injuring driver and
        # slowing traffic" searched "Pepsi" and drew Commons' Pepsi-Cola sign in Long Island City, New York: what a truck, a
        # train or a plane carries is its load, never the picture of what happened to it
        lows = {c.lower() for c in cargo}
        plan.entities = [e for e in plan.entities if e not in cargo]
        plan.entity_topics = [t for t in plan.entity_topics if t.replace("-", " ") not in lows]
        if plan.primary in cargo:
            plan.primary = next((e for e in plan.entities if not _is_place(e)), None)
        if plan.mode in ("search", "entity") and not plan.search_names and not plan.entity_topics:
            plan.mode = "beat"
    if category in ("crime", "breaking"):
        tools = [e for e in plan.entities if online_tool(e)]
        if tools:
            # Dec 22, render 1173: "ChatGPT search gives Fort Worth woman new hope in brother's cold case" drew a bowl of
            # strawberries through "ChatGPT": the app is how she found an old report, and the story is the cold case
            plan.entities = [e for e in plan.entities if e not in tools]
            plan.entity_topics = [t for t in plan.entity_topics if not online_tool(t.replace("-", " "))]
            if plan.primary in tools:
                plan.primary = plan.entities[0] if plan.entities else None
            if plan.mode in ("search", "entity") and not plan.search_names and not plan.entity_topics:
                plan.mode = "institution" if plan.fallback_topics else "beat"
    bowls = [e for e in plan.entities if _BARE_SUPER_BOWL_RE.search(e)]
    if bowls:
        # Dec 31, render 1480: CBS Sports' "2027 New Year's resolutions for every NFL team: Super Bowl or bust for 49ers, Cowboys
        # need overhaul" searched "Super Bowl" and drew Commons' Allegiant Stadium in Las Vegas dressed for Super Bowl LVIII
        # (2024). The Super Bowl without its number is every year's game, played in another city by other teams, and a headline
        # that names it as a goal ("or bust", "favorites", "hopes", "road to the") is about a team: it is never searched. A
        # numbered game ("Super Bowl LXI") is that one game and stays. A team or person the name swallowed ("Cowboys Super Bowl",
        # "Jay-Z Super Bowl Halftime Performance") is the subject and what follows only describes the game; with nothing before
        # it, what follows stays ("Super Bowl MVP Patrick Mahomes"), and the day of the game ("Super Bowl Sunday") is no subject
        def _unbowled(name: str) -> str:
            if name not in bowls:
                return name
            before, after = _BARE_SUPER_BOWL_RE.split(name, maxsplit=1)     # the name matched: always two parts
            rest = before.strip(" -–—'’,:;") or after.strip(" -–—'’,:;")
            return _WEEKDAY_TAIL_RE.sub("", " " + rest).strip() if rest[:1].isalnum() else ""
        kept: list[str] = []
        for e in plan.entities:
            rest = _unbowled(e)
            if rest and rest not in kept:
                kept.append(rest)
        plan.entities = kept
        if plan.primary in bowls:
            rest = _unbowled(plan.primary)
            plan.primary = rest if rest in kept else next((e for e in kept if not _is_place(e)), None)
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "beat"
    where = [e for e in plan.entities if not _is_place(e) and only_where(e, title, plan.entities)]
    if where:
        # Dec 20, render 1075: "... museum award in Paris" searched "Paris" once the museum had no picture (only_where)
        plan.entities = [e for e in plan.entities if e not in where]
        if plan.primary in where:
            plan.primary = plan.entities[0] if plan.entities else None
        if plan.mode == "search" and not plan.search_names:
            plan.mode = "institution"
    from .library import drop_stadiums_off_the_field, off_the_field_title, venue_or_team
    text = f"{title} {body}"
    plan.entity_topics = drop_stadiums_off_the_field(list(plan.entity_topics), text)
    plan.fallback_topics = drop_stadiums_off_the_field(list(plan.fallback_topics), text)
    if category == "sports":
        # Nov 27, render 299: "... in NBA Cup group stage" searched "NBA Cup" and found the Lakers' court in Los Angeles, and
        # "Big 12 Championship Game ... CFP" searched "Championship Game" and "CFP": a competition's photos show whoever
        # played in it; "Phoenix Suns Friday" carried the day into the name
        plan.entities = [_WEEKDAY_TAIL_RE.sub("", e).strip() for e in plan.entities]
        plan.entities = [e for e in plan.entities if e and not _COMPETITION_RE.search(e)]
        # Nov 26, render 286: "Texas football grateful ahead of Texas A&M game" searched the opponent and found the A&M
        # volleyball team: a team named after "ahead of", "vs.", "against", "facing" or "at" is the other side, never the picture
        opponents = {m.group(1).strip().lower() for m in _OPPONENT_RE.finditer(title or "")}
        if _LOCAL_LEAD_RE.match((title or "").strip()):
            # "Dallas Mavericks visit Phoenix Suns": the team our team visits is the other side too
            opponents |= {_WEEKDAY_TAIL_RE.sub("", m.group(1)).strip().lower() for m in _VISIT_RE.finditer(title or "")}
        opponents = {o for o in opponents if not _VENUE_NAME_RE.search(o) and o not in PLACES}   # "at Dickies Arena" is where
        if opponents:
            head = (title or "").strip().lower()
            plan.entities = [e for e in plan.entities if e.lower() not in opponents or head.startswith(e.lower())]
    if off_the_field_title(title):
        # Nov 26, render 282: "At AT&T Stadium, a Cowboys game-day job can open doors for people with disabilities": a search
        # for "AT&T Stadium" or "Cowboys" finds the field and the players, never the 50 people at the condiment stations
        plan.entities = [e for e in plan.entities if not venue_or_team(e)]   # the people named are left, or nothing: no photo
    if plate_camera_headline(title, category):
        # the cameras are the subject: the library's Flock Safety camera first, a search for its name after (render 1284)
        plan.entity_topics = ["plate-camera"] + [t for t in plan.entity_topics if t != "plate-camera"]
        plan.mode = "entity"
    return plan
