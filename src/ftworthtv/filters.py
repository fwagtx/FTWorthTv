"""Is this story about Fort Worth, fresh, brand-safe, and what kind of story is it?"""
from __future__ import annotations

import functools
import logging
import re
import unicodedata
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from .config import Settings
from .models import CATEGORIES, Story
from .state import State

log = logging.getLogger(__name__)

# keyword heuristics used before Claude refines the category (and as the only signal in template mode)
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "weather": ["storm", "tornado", "thunder", "hail", "flood", "freeze", "ice storm", "icy", "sleet", "freezing rain", "snow", "heat advisory", "weather",
                "forecast", "rain", "wind advisory", "cold front", "cold fronts", "warning for", "temps", "temperatures", "wind chill",
                "wind chills", "frost", "first freeze", "chilly", "highs in", "lows in", "drizzle", "showers",
                # Nov 26: CBS News Texas's "North Texas faces freezing Thanksgiving morning before weekend warmup" was filed as
                # community (its "Thanksgiving" outscored a forecast that named no listed weather word) and drew a smoked turkey
                "freezing", "warmup", "warm-up", "warming trend", "cool-down", "gusty winds",
                # Nov 28, render 337: CBS News Texas's "Windy weekend for North Texas in store" was filed as business for "store"
                "windy", "breezy", "gusts", "wind gusts"],
    "traffic": ["crash", "crashes", "wreck", "wrecks", "i-35w", "35w", "i-30", "i-20", "loop 820", "highway", "interstate", "interstates",
                "lanes closed", "road closure",
                # Nov 27, render 295: "Northbound I-35 closed in Denton due to 'hazard' damaging tires, police say" was crime
                "i-35", "i-35e", "i-45", "i-820", "northbound", "southbound", "eastbound", "westbound", "tollway", "frontage road",
                "traffic", "pileup", "18-wheeler", "trinity metro", "texrail", "dfw airport delays",
                # Dec 28, render 1394: CBS News Texas' "Semi-truck driver transported to hospital after vehicle struck by train car
                # in Cleburne, fire department says" was filed as "other" (no "crash" in it) while NBC 5's "18-wheeler driver
                # airlifted after crash with train in Cleburne" was traffic: a semi and a vehicle struck by a train are a crash
                "semi-truck", "semi truck", "tractor-trailer", "struck by train", "struck by a train", "hit by train",
                "hit by a train"],
    "crime": ["police", "shooting", "shot", "arrested", "arrest", "stabbing", "robbery", "homicide", "murder", "suspect", "steal", "stole",
              # Dec 9, render 680: CBS Texas's "Deadly fight with "cutting instrument" reported at Fort Worth bar" was filed as
              # food for "bar": a deadly fight and the weapon police name are the story, the bar is where
              "stabbed", "cutting instrument", "sharp weapon", "deadly fight", "fatal fight",
              # Dec 28, render 1374: WFAA's "Food order dispute turned violent says owner Fort Worth restaurant, Sabor Venezolano"
              # ("allegedly turned into a violent attack at a family-owned Venezuelan restaurant") was filed as food for
              # "restaurant": an attack is the story, the restaurant is where
              "turned violent", "turns violent", "violent attack", "violently attacked",
              "stolen", "theft", "thieves", "bandit", "burglar", "carjack", "wanted", "sentenced", "indicted",
              # Dec 13, render 846: a place burglarized is crime like a burglary ("break-in" is decided on the headline by
              # break_in(), since a series called 'The Break-In' is television)
              "burglarized",
              "fwpd", "deputies", "sheriff", "charged with", "manhunt", "burglary", "carjack",
              # Nov 27, render 311: CBS Texas's "Pregnant prisoner escapes in corrections vehicle ..." was filed as "other"
              "inmate", "inmates", "prisoner", "escaped prisoner", "escapee", "jailbreak", "on the run"],
    "sports": ["tcu", "horned frogs", "frogs", "cowboys", "rangers", "mavericks", "stars", "fc dallas", "texas motor speedway",
               "longhorns", "aggies", "razorbacks", "sooners", "senior day", "sec championship", "big 12 championship", "touchdown",
               "quarterback", "halftime", "kickoff", "playoff", "head coach",
               "nascar", "indycar", "rodeo", "stock show", "panther city", "pga", "colonial", "golf", "football", "basketball", "baseball",
               # Nov 23: "Miller won't return as Astros' pitching coach in '27" read as "other", so the other-metro team rule
               # (sports only) let it through with the Astros' ballpark as its picture
               "astros", "mlb", "nfl", "nba", "nhl", "pitching coach", "pitcher", "bullpen", "inning", "home run",
               "offensive coordinator", "defensive coordinator",
               # Nov 28, render 339: WFAA's "USWNT qualifies for 2027 FIFA Women's World Cup with win in North Texas" was "other"
               "soccer", "world cup", "uswnt", "usmnt", "fifa", "concacaf", "nwsl", "mls", "qualifier",
               # (Dec 1, render 446: NBC 5's "Who qualifies for the Amazon returns settlement?" read as sports on "qualifies for")
               "qualifies for the playoffs", "qualifies for playoffs", "qualifies for state", "qualifies for the state",
               "qualifies for nationals", "qualifies for the ncaa", "qualifies for the olympics", "qualifies for the final",
               # Nov 28, render 352: KENS 5's "Fan shoves Luka Doncic ... following Spurs-Lakers game" was "other", so the
               # other-metro team rule (sports only) let it through; only nicknames no weather or business story uses
               "lakers", "spurs", "celtics", "knicks", "clippers", "nuggets", "grizzlies", "timberwolves", "pelicans", "suns",
               "trail blazers", "raptors", "cavaliers", "76ers", "doncic", "wembanyama", "lebron",
               # Dec 1, render 454: CBS News Texas's "Sheriff Shota: Left-hander Imanaga begins his Texas Rangers introduction
               # with 'Howdy, y'all'" tied "sheriff" with "rangers" and was held back by the crime cap: a pitcher's handedness
               # is only ever baseball
               "left-hander", "right-hander", "left-handed pitcher", "right-handed pitcher", "southpaw",
               # Dec 30, render 1463: NBC 5's (the AP's) "Texas would love to get ground game going; CFP quarterfinal looms
               # against Deacs" was "other" all morning and weather once the feed gave it a teaser on the rain at the Rose
               # Bowl, and "Manning shakes off the scrutiny and has Texas in the CFP quarterfinals vs. Deacs" was "other" too:
               # NBC 5's feed carries no desk tag, and the College Football Playoff is "CFP" in every headline that names it
               "cfp"],
    "food": ["restaurant", "barbecue", "bbq", "brisket", "taco", "brewery", "bar ", "cafe", "coffee", "bakery", "food hall",
             "menu", "chef", "opens its", "grand opening", "margarita", "tex-mex", "burger", "pizza"],
    "events": ["concert", "festival", "tour", "live at", "dickies arena", "billy bob", "bass hall", "will rogers", "fair",
               "parade", "fireworks", "mayfest", "oktoberfest", "arts festival", "tickets", "show at",
               # Dec 17, render 961: Deadline's "Glen Powell's 'Chad Powers' Renewed For Third & Final Season At Hulu" was
               # filed as events for "the Glen Powell-starring comedy" in its lead, the one desk word it had: a comedy is a
               # work, like a film (culture, below), and only a comedy show, a club or a stand-up night is an event
               "comedy show", "comedy shows", "comedy club", "comedy clubs", "comedy nightclub", "stand-up comedy",
               "standup comedy", "comedy night"],
    "culture": ["museum", "kimbell", "amon carter", "modern art", "stockyards", "cattle drive", "sundance square", "cultural district",
                "band", "album", "single", "song", "singer", "residency", "music", "mural", "artist",
                "zoo", "botanic", "theater", "theatre", "gallery", "mural", "historic", "film", "cinema", "documentary", "film festival",
                # Dec 7, render 641: Deadline's "Chris Hemsworth Teases "Pivotal" Speech In 'Avengers: Doomsday' Was "Written The
                # Day Before" It Was Filmed" was filed as other and drafted past the day's culture cap, which had held IGN's
                # Avengers story ("... Only Victor Von Doom in the Film") an hour earlier: a movie is culture, said "film" or not
                "movie", "movies", "actor", "actress", "co-star", "co-director", "sequel", "screenplay", "hollywood",
                "avengers", "star wars", "pixar", "marvel studios", "mcu", "superhero",
                # Dec 9, render 698: the Fort Worth Report's "Fort Worth Symphony Orchestra surpasses $4 million artistic
                # excellence campaign goal" (the feed files it under Arts & Culture) was filed as politics for its fundraising
                # "campaign" and held back by the politics cap: an orchestra, an opera or a ballet company is the arts
                "symphony", "orchestra", "philharmonic", "opera", "ballet",
                # Dec 10, render 736: NBC 5's "As Dallas plans a new Mavericks arena, what comes next for The Black Academy of Arts
                # and Letters?" (the founder of "the cultural institution" on its future home) was filed as sports for "Mavericks"
                # alone and drafted as a sports text card: an arts institution is the arts, whatever arena is planned near it
                "arts and letters", "cultural institution", "cultural institutions", "performing arts", "arts center",
                "arts organization", "arts organizations",
                # Dec 16, render 938: the Fort Worth Report's "Antique accordion brings Fort Worth musician closer to his roots"
                # (its teaser: "... to preserve its distinctive Tex-Mex sound alongside the city's Mexican American musical
                # heritage") was filed as food for "Tex-Mex" alone, with "Texas barbecue plate" as its picture search: "music"
                # never matched "musician" or "musical", so a musician's story had no culture word at all
                "musician", "musicians", "musical", "accordion", "accordions", "conjunto", "tejano",
                # Dec 17, render 961: a comedy series or film is the arts' (see events above)
                "comedy"],
    "business": ["headquarters", "development", "jobs", "layoffs", "opening", "expansion", "investment", "real estate",
                 "apartments", "retail", "store", "company", "startup", "acquisition",
                 # Dec 7, render 634: the Fort Worth Report's "Collaborative business environment fueled Hispanic chamber's growth"
                 # was filed as politics for the mayor pro tem quoted at the luncheon: a chamber of commerce and the contracts its
                 # small businesses won are business news
                 "chamber of commerce", "small business", "small businesses",
                 # Dec 20, render 1089: the Fort Worth Report's "JPMorgan CEO bullish on Fort Worth, Texas with growing presence"
                 # (the bank's Texas headcount and its new Fort Worth offices) named no business word in its first 900
                 # characters and was filed as culture for the "Cultural District" its offices will be in: a company's chief
                 # executive and a bank are the business desk's words (a food bank's, a blood bank's and a riverbank are not:
                 # _NOT_BANK_RE reads them away for this desk alone)
                 "ceo", "ceos", "chief executive", "bank", "banks", "banking", "banker", "bankers",
                 # Dec 28, render 1401: CultureMap's "DFW boasts one of the 10 best job markets in Texas right now" (a SmartAsset
                 # ranking of the state's metros) named no business word ("jobs" is not "job market") and kept the feed's culture
                 # tag: a city's job market, its jobs numbers and its unemployment rate are the business desk's
                 "job market", "job markets", "labor market", "labor markets", "job growth", "unemployment rate",
                 "jobless rate", "jobs report"],
    "politics": ["city council", "council vote", "mayor", "election", "ballot", "campaign", "legislature", "governor", "senate",
                 "governor-elect", "gov.-elect", "gov-elect", "lieutenant governor", "lt. gov.",
                 "congress", "republican", "democrat", "isd board", "school board", "trustees", "bond election", "ordinance",
                 # Dec 27, render 1358: WFAA's "Former Texas congressman Martin Frost dies at 84" named no politics word but
                 # "congressman", which "congress" does not match as a word: a member of Congress is the politics desk's
                 "congressman", "congresswoman", "congressmember", "congressmen", "congresswomen",
                 # Dec 29, render 1442: CBS News Texas's "Here's when James Talarico will be sworn in as a U.S. Senator" named no
                 # politics word ("senate" does not match "senator") and was filed as other. A senator, the state's or the
                 # country's, is the politics desk's; the plural stays out, for the Ottawa Senators are the Stars' opponent
                 "senator", "senator-elect", "sen.-elect",
                 # Dec 3, render 479: KHOU's "Supreme Court weighs AR-15 bans. Here's how a Texas group is responding" was filed as
                 # crime for "gun violence" in its lead: a case before the justices is the law being made, not a crime
                 "supreme court", "justices", "second amendment", "constitutionality", "oral arguments", "heard arguments",
                 # Dec 9, render 686: WFAA's "Tarrant County faces 'structural budget deficit' incoming County Judge says" was
                 # filed as other and drew the downtown skyline: a county's budget and its judge are county government
                 "county judge", "commissioners court", "county commissioners", "budget deficit", "structural deficit",
                 "no-new-revenue", "county budget",
                 # Dec 9, render 698: the Fort Worth Report's "Fort Worth council delays vote on Camp Bowie Boulevard form-based
                 # code changes" (the feed files it under Local Government) was filed as culture for the "historic" boulevard and
                 # the "cultural district" in its lead: a council's vote, taken or put off, and a city's zoning code are city hall
                 "council delays", "council delayed", "council votes", "council voted", "council approves", "council approved",
                 "council rejects", "council rejected", "council postpones", "council postponed", "council tables",
                 "council tabled", "delays vote", "delayed a vote", "delayed the vote", "form-based code", "form-based codes",
                 # Dec 15, render 883: the Texas Tribune's "Detainees report hunger strikes at four Texas ICE facilities over
                 # living conditions" named no politics word and fell to weather: immigration enforcement and the detention
                 # centers it runs are government policy (never "ice" alone, which is weather: only the phrases)
                 "immigration and customs enforcement", "ice detention", "ice facility", "ice facilities", "ice agents",
                 "ice raids", "immigration raids", "immigration enforcement", "immigration detention", "detention center",
                 "detention centers", "detainees", "deportation", "deportations",
                 # Dec 15, render 888: CBS News Texas's "Tarrant County property taxes: what homeowners can expect in 2027" (the
                 # Tarrant Appraisal District board's runoff winners and the 2027 reappraisal) was filed as community for its
                 # teaser's "school districts" and drew the downtown skyline as the community beat: what a county or a city
                 # taxes and how its appraisal district values homes is government, and a county's taxes take its courthouse
                 "property tax", "property taxes", "appraisal district", "appraisal districts", "appraisal review board",
                 "tax rate", "tax rates", "homestead exemption", "homestead exemptions",
                 # Dec 18, render 985: a district map drawn by lawmakers is politics, whatever else the story names
                 "redistricting", "gerrymander", "gerrymandered", "gerrymandering", "congressional map", "congressional maps",
                 "fair maps", "fair districts",
                 "congressional district", "congressional districts",
                 # Dec 19, render 1039: Texas Monthly's "How Texas's Environmental Regulator Pushed Greg Abbott's Political
                 # Crusade Against a Muslim Community" (the TCEQ and the governor against the EPIC City development) was
                 # filed as community for "Muslim Community" alone and waited behind the day's spent community cap, and
                 # KHOU's "Houston could be focus of ICE enforcement surge ahead of Christmas, Reuters reports" went the
                 # same way. The community a headline names is whose story it is; the governor's crusade, a candidate,
                 # a political landscape and an ICE enforcement surge are politics. The state's leaders count by full
                 # name only (never "Abbott" alone, which is also a school, a lab and a TV show). Of 3,472 past headlines
                 # these words refile seven, all from other or community to politics
                 "political", "politically", "politician", "politicians", "greg abbott", "gov. abbott", "governor abbott",
                 "dan patrick", "ken paxton", "ice enforcement"],
    "community": ["volunteer", "nonprofit", "fundraiser", "community", "neighborhood", "school", "schools", "students", "library", "park",
                  # Dec 9, render 680: FOX 4's "North Texas family launches website to find kidney donor for 'Uncle Mike'" was
                  # filed as politics for its "campaign" (the family's, for donors): a family's search for a donor is community
                  "kidney donor", "organ donor", "living donor", "transplant", "bone marrow",
                  "church", "celebration", "enrollment", "isd", "superintendent", "teachers",
                  "teacher", "classroom", "campus", "families", "foster", "adoption",
                  # Dec 3, render 476: WFAA's "Arlington mother said her son's life has improved thanks to a local youth program"
                  # was filed as crime for the "police officer" who started the program
                  "youth program", "youth programs", "mentor", "mentors", "mentoring", "mentorship", "after-school program",
                  # Dec 15, render 916: CBS News Texas's "Salvation Army's Red Kettle Campaign faces volunteer shortage in North
                  # Texas" ("Fundraising is down about 30% from a year ago.") tied politics with community, "campaign" against
                  # "volunteer", and CBS Texas's "Salvation Army of North Texas struggles to recruit holiday bell ringers" ("...
                  # with just over a week remaining in its Red Kettle Campaign") had no other word: both were filed as politics
                  # and held back by its cap. A charity's holiday drive is community, whatever the drive is called
                  "salvation army", "red kettle", "red kettles", "bell ringer", "bell ringers", "angel tree", "angel trees"],
    "breaking": ["breaking:", "breaking news", "developing:", "developing story", "evacuat", "explosion", "massive fire", "amber alert",
                 "active shooter", "lockdown", "shelter in place",   # "breaking records" is not breaking news
                 "house fire", "apartment fire", "structure fire", "home fire", "grass fire", "brush fire", "wildfire", "blaze",
                 "firefighters", "gas leak", "hazmat",                 # Nov 22: a 2-story house fire was filed "other" and got a parked fire truck
                 # Nov 27, render 319: FOX 4's "Dallas-bound American Airlines flight clips wings with another plane at Reagan
                 # National" was filed as business: an aviation incident is breaking news
                 "clips wings", "clipped wings", "clip wings", "wingtips", "wingtip", "emergency landing", "runway incursion",
                 "near miss", "near-miss", "planes collide", "plane crash", "aircraft collided", "collided on the taxiway",
                 # Dec 9, render 685: FOX 4's "American Airlines flight lands safely at DFW Airport after midair issue" ("Emergency
                 # vehicles are surrounding an American Airlines plane ...") was filed as other and drew an A320 landing at DCA
                 "lands safely", "landed safely", "midair issue", "mid-air issue", "midair collision", "mid-air collision",
                 "in-flight emergency", "inflight emergency", "emergency vehicles surround"],
}


PLACE_WORDS = ("texas", "fort worth", "dallas", "arlington", "dfw", "north texas", "houston", "austin", "san antonio", "el paso", "lubbock",
               "waco", "cowboys", "rangers", "mavericks", "mavs", "dallas stars", "spurs", "astros", "rockets", "texans", "longhorns", "aggies",
               "tcu", "horned frogs", "smu", "baylor", "texas tech", "at&t stadium", "globe life", "ercot", "h-e-b", "buc-ee", "whataburger")
# Dec 6, render 589: IGN's "Power Rangers: Battle for the Grid Suddenly Delisting Across All Platforms" (a fighting game leaving
# the stores) passed as DFW news on "Rangers" and went to a sports text card: the Rangers here are the ballclub, never the TV
# franchise, a park's, a forest's or the Army's rangers, or another league's Rangers
_OTHER_RANGERS_RE = re.compile(r"\b(?:mighty morphin(?: power)?|power|park|state park|forest|army|new york|ny|queens park|glasgow) rangers?\b|"
                               r"\brangers f\.?c\b\.?", re.I)


# Dec 18, render 995: KENS 5's "One win from a three-peat: Smithson Valley fans invited to give their Rangers a state-sized
# sendoff" (a Spring Branch high school's fans gathering at its field house before a title rematch with the Frisco Lone Star
# Rangers) passed as DFW news on "Rangers" and "Frisco" and went to a sports text card: in a high school story the Rangers are
# a school's team (Smithson Valley's, Frisco Lone Star's), never the ballclub, unless the story names the ballclub (a draft
# pick, a clinic at Globe Life Field)
_SCHOOL_SPORTS_RE = re.compile(r"\bhigh[- ]?schools?\b|\bhs[- ](?:football|sports|basketball|baseball|softball|soccer|volleyball)\b|"
                               r"\b(?-i:UIL)\b|\bisds?\b|\bvarsity\b|\bbooster[- ]clubs?\b|\bfield[- ]?houses?\b|"
                               r"\bstate (?:championships?|titles?|semifinals?|finals?)\b", re.I)
_BALLCLUB_RE = re.compile(r"\btexas rangers\b|\bmlb\b|\bmajor leagues?\b|\bglobe life\b|\bspring training\b|\bworld series\b|"
                          r"\bal west\b|\bminor leagues?\b|\bfarm system\b|\bbochy\b", re.I)
_ANY_RANGERS_RE = re.compile(r"\brangers?\b", re.I)


def without_other_rangers(text: str, context: str = "") -> str:
    """The text with every Rangers that is not the Texas Rangers taken out, for the place and team checks. `context` (the
    rest of the story: its headline, summary and link) tells a high school's Rangers from the ballclub."""
    from .images.subject import lawmen_rangers
    out = _OTHER_RANGERS_RE.sub(" ", text or "")
    ctx = f"{text or ''} {context or ''}"
    if _SCHOOL_SPORTS_RE.search(ctx) and not _BALLCLUB_RE.search(ctx):
        out = _ANY_RANGERS_RE.sub(" ", out)
    elif lawmen_rangers(ctx):
        out = _ANY_RANGERS_RE.sub(" ", out)     # "requested a Texas Rangers review" of a jail death: DPS's investigators (render 1227)
    return out


# Dec 10, render 716: KXAN's "'We almost can't help but grow': Texas State pushes to boost graduation rates, upgrade campuses"
# (filed under Hays County and San Marcos) passed as Texas news on "Texas State" alone and went to a picture of the Capitol:
# Texas State is the university in San Marcos, and its enrollment and campuses are San Marcos news. The state's own offices
# keep their names (the Texas State Capitol, Board of Education, Fair, Parks, troopers): only the university is taken out, and
# only when the story says it is the university
_TEXAS_STATE_UNIVERSITY_RE = re.compile(r"\btexas state university\b|\bbobcats\b|\bsan marcos\b", re.I)
_TEXAS_STATE_NAME_RE = re.compile(
    r"\bTexas State(?:\s+University(?:\s+System)?)?\b(?!\s+(?:capitol|capital|fair|parks?|board|troopers?|guard|library|cemetery|"
    r"senat\w*|house|representatives?|rep\b|comptroller|railroad|aquarium|highway|police|health|agenc\w*|department|bar|"
    r"teachers?|employees?|prisons?|penitentiary|historical|legislat\w*|lottery|technical|government|officials?|lawmakers|"
    r"budget|demographer|climatologist|auditor|treasurer|securities|insurance|water|energy|office|archives|museum|veterans?))",
    re.I)


def without_texas_state_university(text: str, context: str = "") -> str:
    """The text with Texas State (the university in San Marcos) taken out, when the story says it means the university."""
    if not _TEXAS_STATE_UNIVERSITY_RE.search(f"{text or ''} {context or ''}"):
        return text or ""
    return _TEXAS_STATE_NAME_RE.sub(" ", text or "")


# Dec 9, render 687: NBC 5's "Jalen Brunson named TIME's 2026 Athlete of the Year" (a New York Knicks story, an NBC network
# exclusive) passed as Texas sports news on its summary's "The Knicks beat the San Antonio Spurs to win their first title":
# "san antonio" and "spurs" were the two Texas hits, and both were the other team. A Texas team the summary names only as
# someone else's opponent is not what the story is about; a headline that names the team still counts
_TEXAS_TEAM = (r"(?:(?:san antonio|houston|austin|dallas|texas|north texas|texas a&m|texas tech|texas state|el paso)\s+)?"
               r"(?:spurs|rockets|astros|texans|dynamo|dash|cougars|longhorns|aggies|red raiders|bobcats|mean green|roadrunners|"
               r"mavericks|mavs|cowboys|stars|wings|mustangs|bears|fc)")
_OPPONENT_RE = re.compile(r"\b(?:beat|beats|beating|defeat(?:s|ed|ing)?|swept|sweeps?|sweeping|topped|tops|edged|edges|routed|routs|"
                          r"eliminat(?:e|es|ed|ing)|knock(?:s|ed|ing)? off|outlast(?:s|ed|ing)?|over|against|vs\.?|versus|"
                          r"lost to|loses to|fell to|falls to)\s+(?:the\s+)?(" + _TEXAS_TEAM + r")\b", re.I)


def without_texas_opponents(text: str) -> str:
    """The text with each Texas team named only as another team's opponent ("the Knicks beat the San Antonio Spurs") taken out."""
    return _OPPONENT_RE.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)], text or "")


OTHER_METROS = ("austin", "san antonio", "houston", "el paso", "waco", "lubbock", "amarillo", "corpus christi", "dallas", "denton", "plano",
                "frisco", "mckinney", "tyler", "laredo", "midland", "odessa", "abilene", "killeen", "temple", "bryan", "college station",
                "beaumont", "galveston", "the woodlands", "round rock", "new braunfels", "san marcos", "oklahoma city", "tulsa", "shreveport",
                # Dec 3, render 474: KVUE's "A couple searches for Port Arthur, Texas, family after finding 1967 message in a bottle
                # in Florida" passed as Texas news
                "port arthur", "brownsville", "mcallen", "harlingen", "edinburg", "nacogdoches", "lufkin", "longview", "texarkana",
                "san angelo", "kerrville", "sugar land", "pearland", "league city", "conroe", "baytown", "cedar park", "pflugerville")
_ROUNDUP_RE = re.compile(r"\b(weekend|things to do|this week|events this|what's happening|what to do)\b", re.I)


DFW_COUNTIES = {"tarrant", "dallas", "denton", "collin", "johnson", "parker", "wise", "ellis", "kaufman", "rockwall", "hood",
                "somervell", "hunt", "erath", "palo-pinto", "navarro", "cooke", "grayson", "jack"}


OTHER_REGIONS = ("south central texas", "central texas", "hill country", "coastal bend", "rio grande valley", "east texas", "west texas",
                 "south texas", "southeast texas", "panhandle", "gulf coast", "big bend", "permian basin", "brazos valley", "deep east texas",
                 "golden triangle", "concho valley", "the valley")


DISASTER_WORDS = ("flood", "tornado", "wildfire", "hurricane", "explosion", "evacuat", "killed", "dead", "dies", "die ", "death", "shooting",
                  "crash", "derail", "outage", "emergency", "rescue", "missing", "amber alert")


def other_region(title: str) -> bool:
    """A story told for another part of the state ('Why fall foliage looks different across South Central Texas'); North
    Texas and statewide stories are not touched."""
    low = (title or "").lower()
    if "north texas" in low or "north central texas" in low or "fort worth" in low or "dfw" in low:
        return False
    if any(w in low for w in DISASTER_WORDS):          # a Hill Country flood is statewide news
        return False
    return any(re.search(r"\b" + re.escape(r) + r"\b", low) for r in OTHER_REGIONS)


_CIVIC_RE = re.compile(r"\b(mayor|mayor pro tem|city council|council ?(?:member|man|woman)|city manager|police chief|fire chief|isd|school board|"
                       r"county judge|commissioners?|city hall|town hall|trustees?|voters?|residents|prop\.? ?[a-z0-9]{1,3}|proposition|"
                       r"bond election|zoning|city budget|tax rate)\b", re.I)


# Dec 7, render 639: KVUE's "Central Texas holiday gift drives work to ensure teens aren't overlooked" was dropped as a
# shopping guide for "holiday gift": a gift drive collects presents for children in need, a charity drive like a toy drive
# Dec 16, render 926: CBS Texas's YouTube "How to find gifts that give back in North Texas" ("The Communities Foundation of
# Texas and Dallas Pets Alive share how you can do some good with your holiday shopping!") was drafted as a link post, and NBC
# DFW's "Holiday gifts that give back to North Texas nonprofits" and "Shop local in North Texas for one-of-a-kind gifts" had
# been held back only by the day's video cap: a station's holiday-shopping segment is a shopping guide, whoever it features.
# A gift drive, a toy drive or "a gift that gives back" (one person's kidney) is not
# (Dec 25, render 1287: WFAA's "Dallas deal for downtown Mavs arena will include millions in money sent from DART" was dropped as
# a shopping guide for its "deal for". In news a deal is an agreement (an arena, a film, a trade), and the plural is still news in
# "Such Deals on 'Case-by-Case Basis'", "Four potential deals for reigning champions" or "shoppers looking for deals on Facebook
# Marketplace" (a police warning): deals are a shopping post only when a sale word comes before them or they open the headline)
_SHOPPING_RE = re.compile(r"\b(gift guide|gifts? of 20\d\d|best gifts|holiday gift(?!s? drives?\b)|black friday deals|"
                          r"(?:best|early|hottest|holiday|christmas|after-christmas|post-christmas|black friday|cyber monday|prime day|"
                          r"today['’]s)\s+(?:[\w'’-]+\s+){0,2}?deals (?:on|for)|^deals (?:on|for)|where to buy|shopping guide|"
                          r"top \d+ (?:gifts|products)|stocking stuffers|gifts that give back|gift ideas|one-of-a-kind gifts?|"
                          r"last[- ]minute gift(?:s|ing)?(?!\s+drives?\b)|gifts? for (?:him|her|mom|dad|everyone)|"
                          r"how to (?:find|choose|pick|buy|shop for) (?:the )?(?:perfect |best |right |unique )?gifts?|"
                          r"shop(?:ping)? (?:local|small)\b[^.:;!?|]{0,40}?\bgifts?)\b", re.I)


_MOVE_RE = re.compile(r"\b(names? [A-Z][\w.'-]+ (?:[A-Z][\w.'-]+ )?(?:to|as)\b|joins? .{0,40}\bas (?:chief|vice president|director|officer|partner)|"
                      r"appoint(?:s|ed)\b|promot(?:es|ed) .{0,40}\bto\b|hires? .{0,40}\bas\b|tapped as|named (?:chief|vice president|director|officer|partner)\b|"
                      r"executive leadership team|board of directors)", re.I)
_PUBLIC_ROLES = ("police chief", "fire chief", "superintendent", "city manager", "head coach", "athletic director", "mayor", "sheriff",
                 "judge", "chancellor", "university president", "county administrator", "district attorney", "commissioner", "general manager",
                 "ceo of", "tcu", "texas rangers", "cowboys", "mavericks", "stars")


def personnel_move(title: str) -> bool:
    """'Unbound Now names Andrea Sparks to executive leadership team': a press release about a hire. The page posts the
    public roles people would notice (a police chief, a superintendent, a head coach), not corporate and nonprofit staffing."""
    low = (title or "").lower()
    if any(r in low for r in _PUBLIC_ROLES):
        return False
    return bool(_MOVE_RE.search(title or ""))


_SALES_RE = re.compile(r"\b(black friday|cyber monday|prime day)\b", re.I)
_DEALS_RE = re.compile(r"\bdeals\b.*\b(guide|best|shop|save|prices?|plans?)\b|\b(guide|best)\b.*\bdeals\b", re.I)   # "A Guide to the Best ... Deals"
# Dec 11, render 761: The Verge's "Marvel’s Wolverine for PS5 is half off for the next several hours" (an Amazon deal for Prime
# members; its page: "If you buy something from a link, The Verge may earn a commission") passed as news: a headline announcing
# a price cut on a product is a deal post, which sells the product and reads like an ad. A stock "30% off its high" is a market
_PRICE_CUT_RE = re.compile(r"\b(?:is|are|now|just|gets?|drops?|dropped|falls?|fell|goes|go|went)\s+(?:down\s+)?(?:\$\d[\d,.]*|"
                           r"\d{1,2}(?:\.\d+)?%|half)[- ]off\b(?!\s+(?:its|their|the|a|an)\s+(?:[\w-]+\s+)?(?:highs?|peaks?|"
                           r"records?|lows?|pace|mark|target|value)\b)", re.I)
# Dec 14, render 860: IGN's "How to Get a Switch 2 Console + Nintendo Switch Sports Resort Bundle for as Little as $400" (a deals
# post) passed the shopping check and reached the writer, which held it only for want of a picture; IGN's earlier "... for as Low
# as $4.99" and "... for As Little as £32" were caught only because they named Black Friday. A headline that leads with the least
# a reader can pay for something is a deal post: it sells the product. A price for a home or a rent is a market story and stays
_PRICE_LED_RE = re.compile(r"\bfor as (?:little|low) as [$£€]\s?\d", re.I)
_HOUSING_PRICE_RE = re.compile(r"\b(?:homes?|houses?|housing|rents?|rental|apartments?|condos?|acres?|real estate|"
                               r"propert(?:y|ies))\b", re.I)


# Nov 26, render 277: Billboard's "Goo Goo Dolls' Halftime Show at the Chiefs vs. Bills Thanksgiving Game: Watch Online for Free"
# (a /product-recommendations/ page) is a streaming-trial pitch, not news: it reads like an ad
_AFFILIATE_RE = re.compile(r"\bwatch (?:[\w'’.-]+ ){0,4}(?:online |live )?(?:for )?free\b|\bstream (?:[\w'’.-]+ ){0,4}(?:online |live )?for free\b|"
                           r"\bwithout cable\b|\bfree (?:live ?)?stream(?:ing)?\b|\bfree trial\b", re.I)
_AFFILIATE_PATHS = ("/gift-guide", "/style/", "/product-recommendations/", "/shopping/", "/deals/", "/commerce/")


def shopping_guide(title: str, url: str = "") -> bool:
    """'The Top Texas Gifts of 2026', 'A Guide to the Best Black Friday Streaming Deals', '... Watch Online for Free':
    a shopping guide or an affiliate pitch, not news."""
    t = title or ""
    if _SHOPPING_RE.search(t) or _SALES_RE.search(t) or _DEALS_RE.search(t) or _AFFILIATE_RE.search(t) or _PRICE_CUT_RE.search(t):
        return True                     # ... or "X is half off for the next several hours": a deal post (render 761)
    if _PRICE_LED_RE.search(t) and not _HOUSING_PRICE_RE.search(t):
        return True                     # "... Bundle for as Little as $400": a deal post (render 860)
    if not any(seg in (url or "").lower() for seg in _AFFILIATE_PATHS):
        return False
    return not store_news_headline(t)   # a station's shopping section files its store news too (render 1470)


# Dec 30, render 1470: WFAA's "Viral video shows bird inside seafood case in North Texas H-E-B store" (the Frisco H-E-B, its
# feed says) was dropped as a shopping guide for its link alone: TEGNA's stations file their store news under
# /article/life/shopping/, beside their deal posts. A link's shopping section marks a guide only when the headline could be
# one: a headline that puts what happened in a place of ours (North Texas, a city, H-E-B) and names no gift, deal, sale or buy
# is the store's news, and is judged as news
_GUIDE_WORDS_RE = re.compile(r"\b(?:gifts?|deals?|sales?|discounts?|coupons?|promo|shop|shopping|shoppers|buy|buying|best|"
                             r"top \d+|where to|how to|here['’]s|picks|must[- ]haves?|essentials|wishlist|under \$\d+|"
                             r"\d+% off)\b", re.I)


def store_news_headline(title: str) -> bool:
    """'Viral video shows bird inside seafood case in North Texas H-E-B store': a place of ours and no shopping word."""
    return any(w in _plain(title or "") for w in PLACE_WORDS) and not _GUIDE_WORDS_RE.search(title or "")


_BETTING_RE = re.compile(r"\b(best bets?|best picks|odds,? (?:and )?(?:picks?|predictions?|lines?|spreads?)|(?:picks?|predictions?),? (?:picks?,? )?(?:and )?odds|"
                         r"betting (?:odds|picks|apps?|promos?|lines?|tips|guide)|"
                         r"sportsbooks?|promo codes?|bonus codes?|bonus bets?|player props?|(?:same-game )?parlay picks|same-game parlays?|"
                         r"expert picks|computer picks|model picks|against the spread|upset alerts?|upset picks|locks? of the week|"
                         r"(?:week \d+ )?(?:nfl|nba|mlb|nhl|college football|college basketball|cfb|bowl)(?: week \d+)? picks|"
                         # Nov 25, CBS Sports: "Cowboys vs. Eagles Thanksgiving prediction: ..." and "One bold prediction for each NFL
                         # Thanksgiving game ...": a pundit's guess with a menu of food puns is not news
                         r"bold predictions?|predictions? for (?:each|every|all)|(?:game|thanksgiving|week \d+|matchup|bowl|playoff) predictions?|"
                         # Nov 26, render 269: CBS Sports' "NFL DFS, Thanksgiving Day: Top daily Fantasy picks, lineups for ..." as a
                         # sports text card: daily-fantasy advice is a betting column
                         r"dfs|daily fantasy|fantasy (?:picks|lineups?|rankings|sleepers|start|advice)|start[,']?\s*(?:'em|em),? sit|"
                         r"waiver wire|"
                         # Dec 29, render 1440: CBS Sports' "Fantasy football Week 17 wide receiver preview: Malik Nabers could
                         # break the slate vs. Dallas with Jameis" waited on the day's sports cap, and was kept for the next
                         # day, as Cowboys news: a fantasy league's preview, rankings or projections are advice for its players,
                         # as daily-fantasy picks are, whatever position or week they name
                         r"fantasy (?:football|basketball|baseball|hockey)(?:\s+week \d+)?(?:\s+(?:wide receivers?|wrs?|running backs?|"
                         r"rbs?|quarterbacks?|qbs?|tight ends?|tes?|kickers?|defenses?|d/st|idp|flex|position(?:al)?))?\s*"
                         r"(?:previews?|rankings?|projections?|picks|sleepers|busts?|breakouts?|start|sit|advice|lineups?|outlook|"
                         r"cheat sheets?|draft kits?|mock drafts?|waiver|streamers?|targets?|matchups?|tiers?|trade (?:values?|chart))\b|"
                         r"^fantasy (?:football|basketball|baseball|hockey) week \d+\b|"
                         # Nov 29, render 367: CBS Sports' "College football conference championship odds: Georgia favored over Texas,
                         # Indiana a two-touchdown favorite" drafted as a sports text card: a betting line is the sportsbooks' story
                         r"(?:championship|title game|bowl|playoff|super bowl|week \d+|game|opening|futures) odds|"
                         r"(?:point|two-touchdown|touchdown|\d+(?:\.\d)?-point) (?:favou?rites?|underdogs?)|odds:|"
                         # Dec 5, render 548: CBS Sports' "Where Cowboys playoff chances stand entering NFL Week 13, according
                         # to Kalshi" (its prediction desk: "Kalshi's trading prices list the Dallas Cowboys as a long shot",
                         # then a promo code and a $55 bonus) was drafted as a Cowboys story: a prediction market's prices are
                         # its own pitch. News about the market itself ("Texas sues Kalshi") names no prices and stays
                         r"according to (?:kalshi|polymarket|prediction markets?)|"
                         r"(?:kalshi|polymarket)(?:[’']s)? (?:odds|prices|trading prices|traders|customers|promo)|"
                         r"prediction[- ]markets?[’']? (?:odds|prices)|"
                         # Dec 7, render 640: CBS Sports' "Seahawks vs. Cowboys on 'MNF': Who will come out on top as Seattle,
                         # Dallas aim to bounce back": a guess at a game's winner is the prediction desk's question, not news
                         r"who(?: will|['’]ll) come out on top|"
                         # Dec 19, render 1046: CBS Sports' "Texas vs. Wake Forest: Rose Bowl preview, odds as Longhorns advance
                         # to College Football Playoff quarterfinals" (its lead: Wake Forest's interim coach) was drafted as a
                         # sports text card: a game's "preview, odds" is the betting desk's preview, as "odds, picks" is, and the
                         # result it names ("Texas winning in the College Football Playoff First Round") is the game story's
                         r"previews?,? (?:and |& )?odds|odds,? (?:and |& )?previews?|"
                         # Dec 20, render 1092: ESPN's "Lower-seeded Texas, Miami favored in CFP quarterfinal games" ("Georgia and
                         # Notre Dame opened as double-digit chalk, while oddsmakers made Texas and Miami small favorites") was
                         # drafted as a sports text card: the opening lines are the sportsbooks' story. Oddsmakers who set a line
                         # ("made", "installed") and "double-digit chalk" are the betting desk's words; a recap "defying the
                         # oddsmakers" stays
                         r"odds-?makers? (?:have |had )?(?:made|make|makes|installed|install|installs|set|sets|list|lists|listed|"
                         r"favou?r|favou?rs|favou?red|opened|open|opens|pegged|peg|pegs)|"
                         r"(?:double-digit|heavy|big|slight|small) chalk)\b",
                         re.I)
# a sports site's betting or prediction-market desk: CBS Sports files its Kalshi pieces under /prediction/
_BETTING_PATHS = ("/prediction/", "/predictions/", "/betting/", "/sportsbook/", "/sportsbooks/",
                  # render 1440: a sports site's fantasy desk ("cbssports.com/fantasy/football/news/...") writes for its players
                  "/fantasy/football/", "/fantasy/basketball/", "/fantasy/baseball/", "/fantasy/hockey/")
# Dec 7, render 640: the same Seahawks-Cowboys piece named no odds in its headline; its address did ("/nfl/news/
# seahawks-vs-cowboys-how-to-watch-odds-preview-prediction/"), and it was drafted for 9:20 p.m., two hours after the kickoff
# it previewed. An address that names two of the betting desk's words is the betting desk's preview
_BETTING_SLUG_WORDS = {"odds", "prediction", "predictions", "picks", "spread", "props", "parlay", "parlays", "sportsbook", "bets",
                       "preview"}       # render 1046: ".../texas-wake-forest-rose-bowl-2027-preview-odds-college-football-playoff/"


def _betting_slug(path: str) -> bool:
    slug = next((seg for seg in reversed(path.split("/")) if seg), "")
    return len(set(re.split(r"[-_]+", slug)) & _BETTING_SLUG_WORDS) >= 2


# Nov 23, Fort Worth Weekly: "Game Show Sets Have Found a Second Life on Interactive Live Streams" ("Some streams let adults
# wager on the action") is a paid gambling post on a local site: it names no place, so it is no one's local news
_GAMBLING_RE = re.compile(r"\b(wager(?:s|ed|ing)?|gambl(?:e|ing|ers?)|casinos?|slots?(?: machines?| games?)|sweepstakes|"
                          r"real[- ]money|live dealers?|roulette|blackjack|poker sites?|crash games?|plinko|igaming)\b", re.I)


def gambling_advertorial(title: str, summary: str = "") -> bool:
    """A gambling pitch that never names a Texas place. 'Texas lawmakers weigh casino gambling' names Texas and stays news, and
    so does "Irving residents petitioning to give voters a say in whether to allow gambling in their city" (render 1257)."""
    text = f"{title or ''} {summary or ''}"
    if not _GAMBLING_RE.search(text):
        return False
    plain = _plain(text)
    if any(w in plain for w in PLACE_WORDS + ("tarrant", "metroplex")):
        return False
    # Dec 25, render 1257: WFAA's Irving casino-ban petition ("Don't Vegas my Irving") was dropped as a gambling pitch that
    # names no Texas place: a DFW city is a Texas place too, whole words only ("allen" is in "challenge")
    return not any(re.search(r"\b" + re.escape(w) + r"\b", plain) for w in _TARRANT_PLACES + _NON_TARRANT_PLACES)


# a magazine feature is not a national moment, even about a watchlist subject (Nov 23: Billboard's "'It's Not Just a Song on
# the Radio': How Music Became A Main Character In 'Grand Theft Auto VI'", a cover story four days after the launch)
# Nov 24, ESPN: "From a camcorder to a Super Bowl mantra, inside Mike Macdonald's love for game film": "inside" after a comma
_FEATURE_TITLE_RE = re.compile(r"(?:^|[:—–]\s*|,\s+)(?:how(?! to\b)|why|inside|behind the|the making of|the story of|meet the|"
                               r"in conversation)\b|\b(?:q&a|cover story|oral history|interview)\b|"
                               r"\bI (?:wish|think|played|love|loved|hate|tried|spent|can't|don't|need|want)\b|"
                               r"\b(?:goes|went|going) viral\b|"   # Nov 23: a streamer's viral GTA 6 clip is not a moment
                               # Nov 30, render 420: IGN's "Star Wars: Starfighter May Be Resurrecting a Canceled Rise of Skywalker
                               # Character" ("burning questions from the new trailer"): speculation about a trailer is a fan feature
                               r"\b(?:may|might|could) be (?:resurrecting|reviving|bringing back|teasing|setting up|hinting at)\b|"
                               # (Nov 30, render 421: Billboard's "'Avengers: Doomsday' Appears to Have an MF DOOM Easter Egg")
                               r"\bburning questions\b|\beaster[- ]eggs?\b|\beverything we know\b|\bfan theor(?:y|ies)\b|"
                               # Dec 19, render 1027: IGN's "What Exactly Is Going on With Spider-Man in Avengers: Doomsday?"
                               # (fan theories about a scene, "Full spoilers follow"): a question about what is going on with
                               # something is the explainer's headline
                               r"\bwhat(?:'s|’s|\s+is)?\s+(?:exactly\s+)?(?:is\s+)?(?:going on|happening)\s+with\b|"
                               r"\bappears? to (?:have|show|tease|hint at|confirm|reference)\b|"
                               # Nov 24: CBS Sports' "One year after 11-0 start, Texas A&M enters rivalry week as a cautionary tale"
                               r"\bcautionary tale\b|\bwhat went wrong\b|\bpost-?mortem\b|"
                               # Dec 18, render 992: ESPN's "Nobody has dealt with tough opponents more than Arch Manning and
                               # Texas" ("Has their tough path to the CFP prepared them well?"), an analysis piece, was drafted
                               # as a sports text card: a headline that argues a superlative (nobody, no one, no team has ...
                               # more than, better than, quite like) is a column's case. A count is not an argument: "No one
                               # hurt after car plunges more than 30 feet" names no such verb, and "more than 30" is a number
                               r"^(?:nobody|no one|no-one|no team|no player|no program|no school|no coach|no quarterback|no club|"
                               r"no franchise|no other \w+)\s+(?:has|have|had|does|did|can|could)\b[^.:?!]{0,90}?\b"
                               r"(?:more than|better than|quite like|harder than|tougher than|longer than)\s+"
                               r"(?!(?:\d|\$|an?\b|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|eight\b|nine\b|ten\b|dozens?\b|"
                               r"half\b|hundreds?\b|thousands?\b|millions?\b))|"
                               # Nov 24: Variety's "'To Me, My X-Men': James Marsden Says It Was 'Important' for Cyclops ...": a
                               # quote, a colon and someone saying something is an interview
                               r"^[‘'\"“][^’'\"”]{3,80}[’'\"”]\s*:\s.*\bsays\b|"
                               # Dec 14, render 855: IGN's "Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars, but Plays
                               # Coy on Tom Holland's Spider-Man Turning Up" (and Dec 4, render 519: Variety's "Harrison Ford Plays Coy
                               # About Appearing in 'Avengers: Doomsday'", caught then only by its /columns/ URL): playing coy is an
                               # interview's dodge, never the moment
                               r"\b(?:plays?|played|playing)\s+coy\b|"
                               # Nov 23: IGN's "GTA 6 Players Are Upset Its New Train Can Actually Be Stopped": a fan reaction
                               r"\b(?:players|fans|gamers|viewers|users|subscribers|swifties)\s+(?:are|were|seem|get|got)?\s*"
                               r"(?:upset|angry|furious|livid|mad|divided|split|losing it|freaking out|obsessed|baffled|confused|"
                               r"think|thought|discover(?:ed)?|found|notice[ds]?|spot(?:ted)?|realize[ds]?|convinced|debating|"
                               r"can't stop|cannot stop|have (?:found|discovered|noticed|spotted))\b|"
                               # Nov 27, render 306: IGN's "Denis Villeneuve Was 'Deeply Disappointed' by Disney's Decision to
                               # Release Avengers: Doomsday on the Same Day as Dune: Part Three" (from a Time interview): someone's
                               # feelings about a decision are an interview's color, not the moment
                               r"\b(?:was|is|were|are|felt|feels|got|admits(?: being)?|says (?:he|she|they) (?:was|is|were))\s+"
                               r"[‘'\"“]?(?:deeply |very |really |so |extremely |a bit |a little |left )?(?:disappointed|upset|"
                               r"frustrated|angry|furious|hurt|heartbroken|devastated|annoyed|irritated|livid|baffled|gutted)"
                               r"[’'\"”]?\s+(?:by|at|with|over|about|that)\b", re.I)
# Dec 4, render 519: Variety's "Harrison Ford Plays Coy About Appearing in 'Avengers: Doomsday'" sat under /film/columns/
_FEATURE_URL_RE = re.compile(r"/(?:features?|lists?|galler(?:y|ies)|longform|long-reads?|interviews?|cover-stor(?:y|ies)|in-depth|"
                             r"columns?)/|-cover-\d|"
                             # Nov 25, The Hollywood Reporter: /music/music-features/gta-vi-carly-rae-jepsen-...-interview-1236763127/
                             r"/[a-z]+-features?/|-interview-\d", re.I)


# an awards campaign is the trade press's beat, not a moment (Nov 23: Variety's "Marvel's 'Avengers: Doomsday' Won't Screen for
# BAFTA, Golden Globes and Other Early Awards Groups" took the national slot on "marvel" and "avengers")
_AWARDS_TRADE_RE = re.compile(r"\b(?:won't|will not|wont|to|doesn't|skips?|skipping|skipped)\s+screen\b|"
                              r"\bawards?[- ](?:groups?|bodies|voters?|voting|season|campaigns?|push|strategy|screenings?|"
                              r"contenders?|race|circuit|consideration|chances|hopefuls?|predictions?|calendar|qualifying)\b|"
                              r"\bfor your consideration\b|\bfyc\b|\boscars? (?:race|campaign|buzz|contenders?|hopefuls?|predictions?|"
                              r"chances|push|eligib\w*|shortlist\w*)\b|"
                              # Dec 5, render 556: Variety's "Taylor Swift, Lady Gaga, Phoebe Bridgers Boost Oscar's Original Song
                              # Category" ("likely to make that list", a shortlist ten days off): who is in the running for a
                              # category is the trades' forecast; the nominations and the win are the moments
                              r"\b(?:oscar|academy award|golden globe|grammy|emmy)(?:'s|s'|s)? (?:[a-z-]+ ){0,3}"
                              r"(?:categor(?:y|ies)|shortlist\w*|frontrunners?|front-runners?)\b|"
                              # Dec 16, render 927: Variety's "Taylor Swift, Guitarricadelafuente and Ludwig Göransson Lead
                              # Society of Composers & Lyricists Awards Nominations" passed as a moment on "taylor swift" and was
                              # drafted with her Golden Globes photo. A guild's or a craft society's awards (film composers,
                              # producers, writers, art directors, visual effects artists honoring their own) are the trades'
                              # awards season; the 11 others on record were dropped only for naming no watchlist subject. The
                              # Oscars, Grammys, Emmys, Golden Globes and the CMA and ACM Awards are the moments. ("The Humane
                              # Society awards $50,000 in grants" is a gift, not an awards show)
                              r"\b(?:guild|society)\b[^.:;!?|]{0,50}?\bawards?\b(?!\s+(?:\$|grants?|scholarships?|funds?|funding|"
                              r"money|\d))|\b(?:scl|ves|adg|cdg|mpse|icg|cas)\s+awards?\b", re.I)


def awards_trade(title: str) -> bool:
    return bool(_AWARDS_TRADE_RE.search(_plain(title)))


# the business of making entertainment is the trades' beat, not a national moment: Nov 24, Variety's "Netflix Closes $380
# Million Acquisition of Radford Studio Center" (a Studio City soundstage lot) went to a draft with a TV remote control
_INDUSTRY_TRADE_RE = re.compile(r"\b(?:closes?|completes?|finalizes?|seals?)\b.{0,40}\b(?:acquisition|purchase|sale|buyout)\b|"
                                # Dec 22, render 1138: Deadline's "UK Cinema Chain Vue Mulls $2B Sale After 2026 Box Office
                                # Bounce" (Europe's biggest cinema operator weighing bids; Variety's "... Vue Considers $1.92
                                # Billion Bid as Box Office Surges" made two outlets) passed as a moment on "box office" and
                                # drew a Swiss basilica: a company weighing, exploring or courting its own sale, a bid, a
                                # takeover or a float is the trades' business beat, as a closed acquisition is
                                r"\b(?:mulls?|mulling|weighs?|weighing|explores?|exploring|considers?|considering|courting|"
                                r"fielding|entertains?|entertaining|puts? itself up for)\b.{0,40}?"
                                r"\b(?:sale|bids?|buyers?|takeover|buyout|acquisition offers?|float(?:ation)?|ipo|listing|merger)\b|"
                                r"\bstudio (?:center|lot|campus|complex)\b|\bsoundstages?\b|\b(?:first-look|overall|production|"
                                r"distribution|licensing|rights|output|carriage) (?:deal|pact|agreement)\b|\bbox office (?:preview|tracking)\b|"
                                # Nov 24, Deadline: "'Inter Alia' Starring Rosamund Pike Sells Out; ... – Broadway Box Office"
                                r"\bbroadway (?:box office|grosses)\b|"
                                # Nov 25, The Hollywood Reporter: "'Avengers: Doomsday' Eyes $270M Opening as 'Dune: Part Three' Also
                                # Heads for Big Start" (tracking services' projections, a month before release)
                                r"\beyes \$[\d.]+\s?[mb](?:illion)?\b.{0,25}\bopening\b|\btracking (?:for|services?|ahead)\b|"
                                r"\bopening(?:-| )weekend (?:projections?|tracking|forecasts?)\b|box-office-tracking|"
                                # Nov 28, render 338: Deadline's "'Sunrise On The Reaping' Warming Up $83M+ 5-Day As Thanksgiving
                                # Stretch Box Office Sees $220M+ - Update" went to a draft with 4DX theater seats and a caption in
                                # trade shorthand ("Pic had ...", "SATURDAY AM:"): a weekend's grosses are the trades' numbers
                                # (a running estimate: "$83M+", a multi-day stretch, a "Box Office:" column, an "– Update"); the
                                # result itself ("tops box office with $150 million opening", "breaks box office record") is the moment
                                r"^\W*box office:|\bbox office\b.{0,80}[-–—]\s*update\b|\$[\d.]+\s?[mb]\+|"
                                r"\b(?:\d|five|four|three)-day\b.{0,60}\bbox office\b|\bbox office\b.{0,60}\b(?:\d|five|four|three)-day\b|"
                                r"\bthanksgiving (?:stretch|frame|corridor)\b|"
                                # Dec 1, render 438: The Hollywood Reporter's "Disney+ Adds Hulu + Live TV and Premium Add-Ons as Streaming
                                # Platforms Keep Bundling" passed as a moment on "Disney+" (two trades carried it): a streaming service's
                                # bundles, add-ons, prices and app changes are the trades' business beat
                                r"\b(?:disney\+|netflix|hulu|hbo max|peacock|paramount\+|prime video|apple tv\+|starz|espn\+|youtube tv|"
                                # (a price hike stays a moment: it is what every subscriber pays, Nov 23)
                                r"fubo|sling tv)\W.{0,60}\b(?:adds?|bundl\w*|add-ons?|integrat\w*|merg\w*|"
                                r"app (?:update|expansion|redesign)|live tv)\b|"
                                r"\bstreaming (?:platforms?|services?) (?:keep )?bundl\w*\b|"
                                # Dec 7, render 629: Deadline's "Netflix's Ted Sarandos On "Unfilled Demand" Of Cliff Booth & What
                                # Streamer Doesn't Know About The 45-Day Window" (a co-CEO's remarks at an investment bank's media
                                # conference) passed as a moment on "netflix" and was drafted with a TV remote: how long a film plays
                                # in theaters before streaming is the trades' business beat
                                r"\b(?:\d{2}|forty-five|thirty|ninety|seventeen)-day (?:theatrical |exclusive |release )?windows?\b|"
                                # Dec 11, render 759: Deadline's "'From' Wraps Filming For Fifth & Final Season" (an MGM+ series shot
                                # in Halifax, Nova Scotia) passed as a moment on "final season" (Variety's "... Wraps Production on
                                # Fifth and Final Season" made two outlets) and was drafted with 4DX theater seats: filming or
                                # production starting, wrapping, halting or under way is the trades' production beat; the season,
                                # when it airs, is the moment
                                r"\b(?:wrap(?:s|ped|ping)?|begins?|began|beginning|starts?|started|starting|kicks? off|resumes?|"
                                r"resumed|halts?|halted|completes?|completed)\s+(?:filming|principal photography)\b|"
                                r"\b(?:filming|principal photography)\s+(?:has\s+|is\s+|officially\s+)?(?:wraps?|wrapped|ends?|ended|"
                                r"begins?|began|starts?|started|underway|under way|kicks? off|resumes?|resumed|halts?|halted|"
                                r"complete[sd]?)\b|"
                                r"\bwrap(?:s|ped|ping)?\s+(?:production|shooting)\b|\b(?:production|shooting)\s+(?:has\s+)?wrap(?:s|ped)?\b|"
                                r"\bcameras (?:roll|rolling|start rolling|began rolling|begin rolling)\b|"
                                r"\btheatrical (?:release )?windows?\b|\bexclusive theatrical (?:run|window)s?\b|"
                                # Dec 18, render 988: Variety's "Global Box Office to Slip to $34.9 Billion in 2027 as China
                                # Rebounds, Gower Street Predicts" (an analytics firm's early estimate for a year of ticket sales
                                # worldwide) passed as a moment two trades shared and drew a German map of China's inland ports:
                                # a box-office forecast, a market's box office and an analyst's projection are the trades'
                                # numbers; a film's own record ("crosses $1 billion at the global box office") stays the moment
                                r"\bgower[- ]street\b|"
                                r"^\W*(?:the\s+)?(?:global|worldwide|international|domestic|north american|annual|yearly|full-year|"
                                r"year-end|china'?s?|chinese)\s+box[- ]office\b|"
                                r"\bbox[- ]office\b.{0,60}\b(?:forecasts?|projections?|predictions?|outlook)\b|"
                                r"\b(?:forecasts?|projections?|predictions?|outlook)\b.{0,40}\bbox[- ]office\b|"
                                r"\bbox[- ]office (?:to|will|could|should|is expected to) (?:slip|dip|fall|drop|decline|shrink|rise|grow|"
                                r"climb|reach|hit|top|exceed|surpass|rebound|recover)\b|"
                                # Dec 24, render 1225: Variety's "'Avengers: Doomsday' and 'Dune: Part Three' Push India's Record Box
                                # Office Year Even Higher as Multiplex Execs Bet on Hollywood Growth" (PVR Inox's and Cinepolis
                                # India's executives on admissions, premium formats and discount Tuesdays) passed as a moment on
                                # "avengers" and drew a street corner on Hollywood Road in Hong Kong: a foreign market's box office
                                # (its year, its record, a film's gross there) is the trades' numbers wherever the headline names
                                # it, not only at its start ("Korea Box Office: ...", "... Shatters U.K., Ireland Box Office
                                # Records"); the U.S. and global box office stay the moment
                                r"\b(?:china|chinese|india|indian|japan|japanese|south korea|korea|korean|u\.k\.|uk|britain|british|"
                                r"ireland|irish|france|french|germany|german|italy|italian|spain|spanish|mexico|mexican|brazil|"
                                r"brazilian|australia|australian|russia|russian|hong kong|taiwan|european|asian|latin american|"
                                r"overseas|foreign)(?:['’]s)?\s+(?:(?:record(?:-breaking)?|biggest|best|annual|yearly|full-year|"
                                r"year-end|opening|\d{4})\s+){0,2}box[- ]office\b|"
                                # Dec 27, render 1351: The Hollywood Reporter's "Disney Becomes First Studio to Cross $6B at 2026
                                # Global Box Office" (Deadline's "... First Studio In 2026 To Cross $6 Billion At Global Box
                                # Office" made two outlets) passed as a moment on "box office" and reached the writer, held only
                                # for want of a picture: a studio's tally for the year (its films' grosses added up) and a year's
                                # global or domestic total are the trades' numbers, as a market's year is; a film's own record
                                # ("crosses $1 billion at the global box office") stays the moment
                                r"\b(?:first|only|second|third|fourth|fifth|another)\s+(?:hollywood\s+|major\s+)?studios?\b.{0,60}"
                                r"(?:\bbox[- ]office\b|\$[\d.]+\s?(?:b|bn|billion)\b)|"
                                r"\b(?:19|20)\d{2}(?:['’]s)?\s+(?:global|worldwide|domestic|international|north american)\s+"
                                r"box[- ]office\b",
                                re.I)
# Dec 8, render 662: Variety's "Star Wars, Magic: The Gathering Set Multiyear Partnership, First Crossover Set to Be Released in
# 2027" (Wizards of the Coast's licensing deal with Lucasfilm for a run of Star Wars card sets) passed as a moment on "star wars"
# (IGN carried it too) and was drafted with a fan's Star Wars mural on a Hungarian railway noise wall: two brands' partnership and
# the products it makes are the trades' business beat, and on the page they read as an ad. The lead says it when the headline
# does not ("... in a new multiyear collaboration deal between the Wizards of the Coast tabletop trading card game and Star Wars")
_BRAND_DEAL_RE = re.compile(r"\b(?:multi[- ]?year|long-term|strategic|licensing|brand|global|exclusive)[\s-]+"
                            r"(?:partnerships?|collaborations?|collabs?|alliances?)\b|"
                            r"\b(?:partnership|collaboration|collab)[\s-]+(?:deals?|agreements?|pacts?)\b|"
                            r"\bcrossover[\s-]+(?:sets?(?![\s-](?:to|for)\b)|lines?|collections?|cards?|products?|merch\w*)\b|"
                            r"\b(?:fast-food|food|restaurant|brand|merch(?:andise)?|toy|fashion|sneaker|apparel)[\s-]+collab(?:oration)?s?\b",
                            re.I)


# Dec 1, render 438: the City of Arlington's "Reciclaje de Árboles de Navidad en Arlington del 26 Dic al 14 Ene" (its Spanish
# version of the tree-recycling notice) was drafted with a Spanish caption: the page posts in English, and the city's
# English notice is the post. A headline with three or more Spanish function words and no English ones is Spanish;
# "Día de los Muertos celebration returns to Fort Worth" is English.
# Dec 28, render 1390: KENS 5's "A sweet tradition returns: La Panadería opens Rosca de Reyes preorders Dec. 30" was dropped as a
# Spanish-language notice: its only Spanish words are the bakery's name and the bread's, and it has no English word of the list
# below. A headline in sentence case (two or more of its own words in lower case) whose Spanish words are all capitalized names,
# or a "de" between two of them ("Rosca de Reyes"), is English; a Spanish one has its "de", "la" or "para" in the sentence itself
_NAME_TOKEN_RE = re.compile(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+")


def english_with_spanish_names(title: str) -> bool:
    toks = _NAME_TOKEN_RE.findall(unquote_titles(title or ""))
    lower = [i for i, t in enumerate(toks) if t[0].islower()]
    content = [i for i in lower if toks[i].lower() not in _ES_WORDS and len(toks[i]) >= 3]
    free = [i for i in lower if toks[i].lower() in _ES_WORDS
            and not (0 < i < len(toks) - 1 and toks[i - 1][0].isupper() and toks[i + 1][0].isupper())]
    return len(content) >= 2 and not free


_ES_WORDS = {"de", "del", "la", "las", "el", "los", "en", "para", "con", "por", "una", "un", "y", "que", "se", "al", "su", "sus",
             "es", "son", "como", "más", "sobre", "hasta", "desde"}
_EN_WORDS = {"the", "and", "of", "to", "in", "for", "with", "at", "on", "from", "is", "are", "a", "an", "after", "as", "by",
             "this", "will", "its", "his", "her", "their", "new", "how", "what"}


def spanish_title(title: str) -> bool:
    words = re.findall(r"[a-záéíóúñü]+", (title or "").lower())
    if any(w in _EN_WORDS and w != "a" for w in words):      # "a" is a Spanish word too ("Mañanitas a la Virgen")
        return False
    if english_with_spanish_names(title):
        return False
    if sum(w in _ES_WORDS for w in words) >= 3:
        return True
    # Dec 4, render 528: the City of Arlington's "Luces Navideñas de Interlochen 2026" (its Spanish version of the Interlochen
    # Holiday Lights notice the page had posted at 3:18 pm) has one function word; a Spanish one next to a word spelled the
    # Spanish way (ñ, an accented vowel) is Spanish too, outside the titles a headline quotes (Variety's "Noa Kirel, Agustín
    # Bernasconi Release 'Mírame Así, El Camino de Noa' Album" is English)
    bare = re.findall(r"[a-záéíóúñü]+", unquote_titles(title).lower())
    return any(re.search(r"[ñáéíóú]", w) for w in bare) and any(w in _ES_WORDS for w in bare)


# Dec 4, render 528: Texas Monthly's "Texas Monthly Takes Home Prestigious Lone Star Emmys" (texasmonthly.com/press-room/, filed as
# crime and held back only by the crime cap) and, before it, "Texas Monthly Welcomes Back Hannah Smothers as New Culture Writer":
# an outlet's press room is its news about itself (awards, hires), not news
_PRESS_ROOM_RE = re.compile(r"/press-?room/|/pressroom/|/newsroom/(?:awards|announcements|staff)/", re.I)


def outlet_press_room(url: str) -> bool:
    return bool(_PRESS_ROOM_RE.search(url or ""))


# Dec 16, render 924: Variety's "'Lincoln Lawyer' Sets Fifth and Final Season Release Date at Netflix" (Deadline carried it too:
# "'The Lincoln Lawyer' Sets Premiere Date For Fifth & Final Season As First-Look Images Drop") passed as a moment on "final
# season" and was drafted with a stock TV remote. A series' season or a streaming release getting its date is the trades'
# scheduling beat; the premiere, when it airs, is the moment (render 515's "'Practical Magic 2' Sets HBO Max Streaming Release
# Date" was skipped the same way). Only television and streaming: a console's or a game's release date can be a watchlist moment
_SCREEN_RE = re.compile(r"\b(?:seasons?|(?<!world )series|miniseries|docuseries|episodes?|netflix|hbo max|disney\+|hulu|peacock|"
                        r"paramount\+|prime video|apple tv\+|streaming|streamer)(?!\w)", re.I)
_DATE_SET_RE = re.compile(r"\b(?:sets?|setting|announces?|announced|reveals?|revealed|unveils?|unveiled|gets?|got|lands?|landed|"
                          r"confirms?|confirmed|locks?|locked)\b[^.:;!?|]{0,60}?\b(?:premiere|release|launch|debut|streaming|"
                          r"return) dates?\b|"
                          r"\b(?:premiere|release|launch|debut|streaming|return) dates?\b[^.:;!?|]{0,30}?\b(?:set|revealed|"
                          r"announced|confirmed|unveiled|locked)\b", re.I)


def screen_date_set(title: str) -> bool:
    """A series' season or a streaming release getting its premiere or release date: the trades' scheduling news."""
    t = title or ""
    return bool(_DATE_SET_RE.search(t) and _SCREEN_RE.search(t))


def industry_trade(title: str, url: str = "", summary: str = "") -> bool:
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip())[0][:400]
    return bool(_INDUSTRY_TRADE_RE.search(title or "") or _INDUSTRY_TRADE_RE.search(url or "")
                or any(_BRAND_DEAL_RE.search(x) for x in (title or "", url or "", lead)) or screen_date_set(title))


# Dec 9, render 688: The Hollywood Reporter's "Disney+ to Stream Telenovela 'Family Secrets' Episodes Early in Portugal Under
# Deal With TVI" (hollywoodreporter.com/business/business-news/) passed as a national moment on "disney+" and was drafted with a
# Walt Disney World souvenir hairbrush. A trade paper's business desk covers the business of making entertainment (deals,
# carriage, bundles, foreign markets, venues), and every draft that came from it was skipped by hand: Netflix's Las Vegas venue,
# YouTube's Oscars deal, Disney+'s Hulu + Live TV bundle and this one. Only the story itself is held back: another outlet's
# version of the same news is weighed on its own
_TRADE_BUSINESS_DESK_RE = re.compile(r"\bhollywoodreporter\.com/business/|\bvariety\.com/\d{4}/biz/", re.I)


def trade_business_desk(url: str) -> bool:
    """A story from a trade paper's business desk: The Hollywood Reporter's /business/ or Variety's /biz/ section."""
    return bool(_TRADE_BUSINESS_DESK_RE.search(url or ""))


# Dec 3, render 477: Variety's "Netflix to Open Las Vegas Entertainment Venue in Summer 2027, Including Wonka's Chocolate
# Factory Tour" passed as a national moment on "netflix" (The Hollywood Reporter carried it too): a company opening a venue,
# store or attraction in a far city is that city's news
_FAR_CITIES = ("las vegas", "new york", "los angeles", "chicago", "orlando", "miami", "atlanta", "nashville", "philadelphia",
               "king of prussia", "boston", "seattle", "san francisco", "denver", "phoenix", "new orleans", "anaheim", "san diego",
               "detroit", "minneapolis", "charlotte", "london", "paris", "tokyo", "toronto")
_OPENING_RE = re.compile(r"\b(?:to open|opens(?! up)|opening|will open|to debut|debuts|unveils|to unveil|coming to|expands to|"
                         r"to build|breaks ground)\b", re.I)
_HOME_PLACES_RE = re.compile(r"\b(?:texas|dallas|fort worth|arlington|dfw|tarrant|grapevine|frisco|plano|houston|austin|san antonio)\b", re.I)


# Dec 3, render 478: The Hollywood Reporter's "Netflix Is Recreating Willy Wonka's Chocolate Factory for Its Latest Experiential
# Push" was the same Las Vegas venue the session skipped an hour before, with the city only in its lead ("The streamer's upcoming
# Netflix House in Las Vegas will include ..."): the lead's first sentence is read when the headline names no place
_LEAD_OPENING_RE = re.compile(r"\b(?:upcoming|will (?:include|feature|house|debut|open)|set to open|slated to open|under construction)\b",
                              re.I)
_VENUE_RE = re.compile(r"\b(?:venue|house|store|shop|location|restaurant|park|attraction|experience|hotel|resort|museum|flagship|"
                       r"arena|stadium|campus|headquarters|plant|factory|studio|bar|immersive)\b", re.I)


def elsewhere_opening(title: str, summary: str = "") -> str:
    """The far city a national headline opens something in ("Netflix to Open Las Vegas Entertainment Venue ..." gives
    "las vegas"), or "". A Texas place in the headline keeps it ("... opens in Dallas"). A headline that names no place is
    read with its lead's first sentence ("The streamer's upcoming Netflix House in Las Vegas will include ...")."""
    low = (title or "").lower()
    if _HOME_PLACES_RE.search(low):
        return ""
    if _OPENING_RE.search(low):
        city = next((c for c in _FAR_CITIES if re.search(r"\b" + re.escape(c) + r"\b", low)), "")
        if city:
            return city
    first = re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=1)[0][:300].lower()
    if not first or _HOME_PLACES_RE.search(first) or not (_OPENING_RE.search(first) or _LEAD_OPENING_RE.search(first)) \
            or not _VENUE_RE.search(first):
        return ""                          # "will debut the album at her upcoming show in Los Angeles" opens no venue
    return next((c for c in _FAR_CITIES if re.search(r"\b" + re.escape(c) + r"\b", first)), "")


# a statewide magazine's culture, food and travel sections are features, not news: Nov 24, Texas Monthly's "Shana Feste's Road
# to 'Heartland' Began and Ended in Texas" (texasmonthly.com/culture/) drafted as a Texas story
_MAGAZINE_SECTION_RE = re.compile(r"texasmonthly\.com/(?:culture|arts-entertainment|food|travel|being-texan|the-culture|"
                                  r"style|music|books|television|movies|interactive)/", re.I)
# (Dec 2, render 464: texasmonthly.com/interactive/ is the magazine's packaged features, "The Best Things in Texas" among them)


# Nov 30, render 416: Billboard's "Ella Langley Makes Hot Country Songs History as 'Choosin' Texas' Breaks All-Time No. 1 Weeks
# Record" became Texas news through the song's title: a place inside a quoted title (a song, a film, a show) is not where the
# story happens. The match runs to the last closing quote before the next word, so "Choosin'" keeps its apostrophe.
_QUOTED_TITLE_RE = re.compile(r"‘[^‘“”\"]{1,60}’(?=\s+[A-Z0-9]|\s*$|[,.:;!?)])|“[^“”]{1,80}”|\"[^\"]{1,80}\"|"
                              r"(?<![\w])'[^'‘“”\"]{1,60}'(?=\s+[A-Z0-9]|\s*$|[,.:;!?)])")


def unquote_titles(title: str) -> str:
    """The headline without the titles it quotes (songs, films, shows)."""
    return _QUOTED_TITLE_RE.sub(" ", title or "")


# (Dec 24, render 1242: WFAA's "Forney fire sends 3 children to hospitals" read as "no one hurt": people sent or taken to a
# hospital were hurt)
_CASUALTY_RE = re.compile(r"\b(?:killed|kills|dead|dies|died|death|deaths|deadly|fatal(?:ly)?|injur\w*|hurt|hospitali[sz]ed|"
                          r"critical condition|critically|life-threatening|(?:severely |badly )burned|airlifted|wounded|shot|"
                          r"stabbed|missing|trapped|rescued|to (?:a |the |an )?(?:area |local |nearby )?hospitals?)\b", re.I)


# words any state's story carries: they count toward the Texas tier only next to a Texas word (Texas, a Texas city, team or company)
_GENERIC_STATE_WORDS = {"lawmakers", "legislature", "governor", "state rep", "state sen", "bill filed"}
_TEXAS_STOP_RE = re.compile(r"\b(?:texas|arlington|dallas|fort worth|houston|austin|san antonio|el paso|frisco|irving|grand prairie|"
                            r"at&t stadium|dickies arena|american airlines center|globe life|toyota music factory)\b", re.I)


# a station's video page in its article feed is a clip the page cannot show, usually a segment of a story already covered:
# Nov 24, CBS Texas's "AT&T Stadium lights up kettle red" (cbsnews.com/texas/video/) came the morning after the lighting post
_VIDEO_PAGE_RE = re.compile(r"https?://(?:www\.)?(?:cbsnews\.com/[a-z-]+/video/|fox4news\.com/video/|nbcdfw\.com/(?:video|watch)/|"
                            r"wfaa\.com/video/|kxan\.com/video/|khou\.com/video/|kvue\.com/video/|kens5\.com/video/)", re.I)


def station_video_page(url: str) -> bool:
    return bool(_VIDEO_PAGE_RE.search(url or ""))


def magazine_section(url: str) -> bool:
    return bool(_MAGAZINE_SECTION_RE.search(url or ""))


# Dec 28, render 1399: Deadline's "Daniel Lillford Dies: Character Actor Played Private/Colonel Leslie Dancer On 'Trailer Park
# Boys'" was dropped as "a studio's teaser or trailer" on the show's name: a trailer park is a place, not a studio's trailer
# (Dec 28, render 1403: CBS Sports' "Use DraftKings promo code to get $150 in bonus bets for Giants vs. Lions" was labelled a
# studio's teaser: a promo code is a sportsbook's or a store's pitch, and the betting rule names it)
_TEASER_RE = re.compile(r"\b(?:teasers?|trailers?(?!\s+(?:parks?|homes?|courts?)\b)|first look|sneak peek|sneak preview|"
                        r"promo(?!\s+codes?\b)|"
                        r"clip shows|footage shows)\b", re.I)


# Dec 4, render 510: Billboard's "Taylor Swift Hit the Road and Took in a Chiefs Away Game With MGK and Dakota Johnson" (the
# Chiefs at the Rams in Los Angeles) passed as a national moment on the watchlist's "taylor swift" and drew a 2024 Eras Tour
# concert in Warsaw: a star watching someone else's game is a celebrity sighting, not a moment of hers
_SPECTATOR_RE = re.compile(r"\b(?:took in|takes in|taking in|attend(?:s|ed|ing)|cheer(?:s|ed|ing) on|spotted (?:at|in|courtside|with)|"
                           r"sits? courtside|sat courtside|courtside (?:at|for)|in the stands|from (?:a|her|his|their) suite|"
                           r"watch(?:es|ed|ing) (?:the |a |an )?(?:[\w'’-]+ ){0,3}(?:game|match))\b", re.I)
_SPECTATED_RE = re.compile(r"\b(?:game|games|match|matchup|showdown|bowl|playoffs?|series|race|fight|tournament|courtside|stands|suite)\b",
                           re.I)


def celebrity_outing(title: str) -> bool:
    """'Taylor Swift ... Took in a Chiefs Away Game', 'Beyoncé spotted courtside at the Lakers game': the star is a spectator."""
    t = title or ""
    return bool(_SPECTATOR_RE.search(t) and _SPECTATED_RE.search(t))


# Dec 4, render 518: Variety's "Shawn Levy on Breaking 'Star Wars' 'Rules' With 'Starfighter' and How Ryan Gosling's On-Set
# Improv Shaped His 'Audacious' Character" went out as a national moment: a name, then "on" and what they talk about, is the
# trades' interview headline ("Hans Zimmer on Scoring 'Dune: Part Three'", "Peter Berg on the 'Two Truths' of War"). A name of
# two or three words, so "Elf on the run?" and "Sunrise on the Reaping" stay out, and never an idiom ("on the brink")
_INTERVIEW_TITLE_RE = re.compile(r"^(?:[A-Z][\w.'’-]+\s+){1,2}[A-Z][\w.'’-]+\s+on\s+(?:[A-Z][a-z]+ing\b|[Hh]ow\b|[Ww]hy\b|[Ww]hat\b|"
                                 r"[Tt]he\s+(?!(?:brink|verge|road|rise|move|mend|hot seat|bubble|run|way|clock|board|ballot|line|"
                                 r"map|market|record|list|air|scene|ground|field|court|ice|mound|bench|cover|radar|horizon|table|"
                                 r"rebound|loose|lam|block|hook|mat|menu|docket|agenda)\b))")


# Dec 4, render 523: IGN's "Denis Villeneuve Prays Dunesday Will Be a 'Celebration of Cinema' After Dune: Part 3's Release Date Was
# Crashed by Avengers: Doomsday" passed as a national moment on "avengers": a name, then what they pray, hope or wish for in their
# own quoted words, is an interview's color, like their feelings about it (Nov 27, render 306). The quote opens a word ("Dune's"
# is no quote), and a team's hope with no quote ("Cowboys hope Lamb will return") stays news. (Render 524: Deadline's
# "‘Dunesday’: Denis Villeneuve Hopes ‘Dune: Part Three’ & ‘Avengers: Doomsday’ Releases ..." puts a quoted kicker and a colon
# before the name)
_HOPE_QUOTE_RE = re.compile(r"^(?:[‘'\"“][^‘’'\"“”]{1,40}[’'\"”]\s*:\s*)?"
                            r"(?:[A-Z][\w.'’-]+\s+){1,2}[A-Z][\w.'’-]+\s+(?:[Pp]ray(?:s|ing)?|[Hh]op(?:es|ing)|[Ww]ish(?:es|ing)|"
                            r"[Ii]s [Hh]oping|[Ii]s [Pp]raying)\b.{0,80}?(?<![\w])[‘'\"“]\w")


# Dec 19, render 1027: IGN's "What Exactly Is Going on With Spider-Man in Avengers: Doomsday?" took the national slot on
# "avengers" and was drafted for 10:26 with its lead as the caption: "New fan theories suggest a different way to interpret a
# key sequence ... Full spoilers follow for Avengers: Doomsday." A lead that warns of spoilers, or that trades in fan theories,
# opens a fan feature whatever its headline says; read in the first 400 characters, where the outlet puts its warning
_FEATURE_LEAD_RE = re.compile(r"\b(?:(?:full|major|minor|mild|heavy|light|big|some)\s+)?spoilers?\s+(?:follow|ahead|below|abound)\b|"
                              r"\bspoiler (?:warning|alert)\b|\bwarning:\s*(?:(?:full|major|heavy)\s+)?spoilers\b|"
                              r"\b(?:contains?|containing)\s+(?:(?:full|major|minor|heavy)\s+)?spoilers\b|"
                              r"\bfan theor(?:y|ies)\b|\btheories (?:suggest|claim|point)\b", re.I)


# Dec 19, render 1032: ESPN's "Poll: NFL scouts split on Manning as first-rounder if Texas QB opts to go pro" was drafted as a
# sports text card: anonymous scouts' or executives' opinions on what a player would be if he went pro are a feature's survey
# of a hypothetical, not news. A poll of voters or fans, or the coaches' and AP rankings, is news and stays
_INSIDERS = (r"(?:nfl |nba |mlb |nhl |college |league |front[- ]office )?"
             r"(?:scouts?|execs?|executives|gms|general managers|talent evaluators|evaluators|insiders|agents)")
_INSIDER_POLL_RE = re.compile(rf"^(?:poll|survey):\s+{_INSIDERS}\b|\b{_INSIDERS}\s+(?:poll|survey)\b|"
                              rf"\bwe (?:asked|polled|surveyed)\s+(?:\d+\s+|dozens of\s+|several\s+)?{_INSIDERS}\b|"
                              rf"\b{_INSIDERS}\s+(?:split|divided|torn|disagree|weigh in|debate)\s+(?:on|over|about)\b|"
                              r"\bif\s+(?:[\w.'’-]+\s+){1,4}(?:opts|decides|chooses|elects)\s+to\s+(?:go pro|turn pro|declare|"
                              r"enter the (?:nfl |nba )?draft)\b", re.I)


def national_feature(title: str, url: str = "", summary: str = "") -> bool:
    t = title or ""
    return bool(_FEATURE_TITLE_RE.search(t) or _INTERVIEW_TITLE_RE.search(t) or _HOPE_QUOTE_RE.search(t) or _FEATURE_URL_RE.search(url or "")
                or _INSIDER_POLL_RE.search(t) or _FEATURE_LEAD_RE.search((summary or "")[:400]))


# Dec 14, render 855: IGN's "Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars, but Plays Coy on Tom Holland's
# Spider-Man Turning Up" took the national slot on "avengers" (other outlets carried Avengers stories that run) and was drafted
# for 10:15 with Gage Skidmore's Comic-Con portrait of Feige. The session skipped it, as it had IGN's Villeneuve and Starfighter
# pieces: someone's word on who is or isn't in the watched film is casting talk from an interview, not the moment. The watched
# subject must follow the "in" or "for" ("... Says Miles Morales Isn't in Avengers"), so "Musk says Starship will be in orbit"
# and a star saying where she is stay out, and a studio's own announcement ("Marvel confirms ...") is no one's say-so. Only the
# national gate asks it: "Jerry Jones says Dak Prescott is in the Cowboys' plans" is Cowboys news and never reaches it
_CASTING_SAY = r"(?:says?|said|claims?|hints?|suggests?|teases?|insists?|admits?)"
_CASTING_BE = (r"(?:is|isn't|is not|was|wasn't|was not|will be|won't be|will not be|would be|wouldn't be|could be|might be|may be|"
               r"is going to be|isn't going to be|will appear|won't appear|will not appear|appears|will return|won't return|"
               r"will not return|returns|is returning|isn't returning)")


def casting_talk(title: str, term: str) -> bool:
    """'Kevin Feige Says Miles Morales Isn't in Avengers: Secret Wars': someone's word on who is or isn't in the watched film
    (the term, folded like the watchlist: 'GTA VI' reads as 'GTA 6')."""
    if not term:
        return False
    pat = (r"\b" + _CASTING_SAY + r"(?:\s+that)?(?:\s+[\w.'-]+){1,5}?\s+" + _CASTING_BE + r"\s+(?:in|for)\s+(?:the\s+)?"
           r"(?:new\s+|next\s+|upcoming\s+)?[\"']?" + re.escape(watch_term(term)) + r"(?![a-z0-9])")
    return bool(re.search(pat, watch_title(title)))


# Dec 14, render 863: Variety's "‘Avengers: Doomsday’ Cast React to Kai Cenat’s Livestream: Sebastian Stan Says It Felt Like a
# ‘Party or a Funeral’ as Anthony Mackie Admits He ‘Didn’t Know What the Hell Was Going On’" took the national slot on
# "avengers" and was drafted for 1:28 pm with a 2023 podcast portrait of Kai Cenat. The session skipped it, as it had The
# Hollywood Reporter's "‘Dune’ Stars Weigh in on Going Up Against ‘Avengers: Doomsday’" (Dec 3): someone reacting to a thing,
# weighing in on it or opening up about it is the press tour's chatter, never the moment (the national outlets' others:
# "Taylor Swift Reacts to Golden Globes Nod", "Celebs React to 5.0-Magnitude Earthquake in L.A."). Only the national gate asks
# it, so "TCU fans react to firing of Sonny Dykes" and "Texas Supreme Court weighs in on Tarrant County election dispute" stay
# local news
_PRESS_REACTION_RE = re.compile(r"\breact(?:s|ed|ing)?\s+to\b|\bweigh(?:s|ed|ing)?\s+in\s+on\b|\bopen(?:s|ed|ing)?\s+up\s+about\b",
                                re.I)


def reaction_talk(title: str) -> bool:
    """'Avengers: Doomsday Cast React to Kai Cenat's Livestream', 'Dune Stars Weigh in on ...': a reaction, not the moment."""
    return bool(_PRESS_REACTION_RE.search(title or ""))


# teams that share our teams' nicknames: Nov 25, CBS Sports' "Oklahoma State rewards Eric Morris with contract extension after
# Cowboys' dramatic turnaround" counted as local news (and drew a Dallas Cowboys photo)
_OTHER_NICKNAME_TEAMS = {"cowboys": ("oklahoma state", "okla. state", "stillwater", "pokes", "wyoming cowboys", "mcneese"),
                         "rangers": ("new york rangers", "ny rangers", "madison square garden", "glasgow rangers", "rangers fc"),
                         "mavericks": ("omaha mavericks", "minnesota state", "colorado mesa")}
_OUR_TEAM_MARKERS = {"cowboys": ("dallas cowboys", "dallas", "at&t stadium", "arlington", "frisco", "jerry jones", "prescott"),
                     "rangers": ("texas rangers", "globe life", "arlington"),
                     "mavericks": ("dallas mavericks", "dallas", "american airlines center", "uta", "arlington")}


# Nov 25: Fort Worth Weekly's "Ate Days of Thanksgiving Leftovers" was a salsa brand's recipes ("Mrs. Renfro's, the worldwide salsa
# sensation with local ties, says ...")
_RECIPE_RE = re.compile(r"\b(?:recipes?|leftovers|how to make|make-ahead|meal prep)\b", re.I)


# Dec 4, render 512: ESPN NHL's "Rangers explode for first 10-goal game since 1998 in blowout of Sharks" (the New York Rangers,
# 10-3 over San Jose) became a DFW sports card: the story never says "New York", but its feed and its URL are the NHL's. In a
# league where another team carries our team's nickname, the nickname is that team unless the story names one of ours.
_LEAGUE_TWINS = {"rangers": {"nhl": "the New York Rangers", "soccer": "Rangers FC"},
                 "cowboys": {"college football": "Oklahoma State or Wyoming", "college basketball": "Oklahoma State or Wyoming"}}
_HOCKEY_RE = re.compile(r"\b(?:nhl|hockey|goalie|goaltender|stanley cup|power[- ]play goals?|\d+-goal)\b", re.I)


def story_league(source: str = "", url: str = "", text: str = "") -> str:
    """The league a sports story comes from: the feed's name ("ESPN NHL"), the URL's section (espn.com/nhl/...), or hockey's
    own words; '' when nothing says."""
    from urllib.parse import urlsplit
    src = (source or "").lower()
    parts = urlsplit(url or "")
    path, host = parts.path.lower(), parts.netloc.lower()
    for key in ("wnba", "nba", "nhl", "mlb", "nfl"):
        if re.search(rf"\b{key}\b", src) or f"/{key}/" in path or host == f"{key}.com" or host.endswith(f".{key}.com"):
            return key
    if "college football" in src or re.search(r"/(?:college-football|ncf|ncaaf)/", path):
        return "college football"
    if "college basketball" in src or re.search(r"/(?:mens-college-basketball|college-basketball|ncb|ncaab)/", path):
        return "college basketball"
    if re.search(r"\bsoccer\b", src) or "/soccer/" in path:
        return "soccer"
    return "nhl" if _HOCKEY_RE.search(text or "") else ""


# Dec 29, render 1450: NBC 5's "Wyatt Johnston scores twice as Dallas Stars fall to Ottawa Senators" (the AP recap) ended "Up
# next Stars: Host New York Rangers on Thursday night" and was dropped as the New York Rangers' story. A story that names
# another of our teams in full is that team's, whoever it plays next; so is TCU's game against the Oklahoma State Cowboys
_OUR_FULL_TEAM_RE = re.compile(r"\b(?:dallas (?:stars|mavericks|mavs|cowboys|wings)|texas rangers|fc dallas|tcu|horned frogs|"
                               r"smu mustangs|north texas mean green|uta mavericks)\b", re.I)


def other_teams_nickname(text: str, source: str = "", url: str = "") -> str:
    """Another team named like one of ours, with nothing in the story about ours: the other team's marker, or ''."""
    low = f" {(text or '').lower()} "
    for nick, others in _OTHER_NICKNAME_TEAMS.items():
        if not re.search(rf"\b{nick}\b", low):
            continue
        hit = next((o for o in others if o in low), "")
        if hit and not any(re.search(rf"\b{re.escape(m)}\b", low) for m in _OUR_TEAM_MARKERS[nick]) and \
                not _OUR_FULL_TEAM_RE.search(low):
            return hit
    league = story_league(source, url, low)
    for nick, twins in _LEAGUE_TWINS.items():
        if league not in twins or not re.search(rf"\b{nick}\b", low):
            continue
        if any(re.search(rf"\b{re.escape(m)}\b", low) for m in _OUR_TEAM_MARKERS[nick]):
            continue
        if any(m.group(0).lower() != nick for m in _DFW_TEAM_RE.finditer(low)):
            continue                                  # the Stars against the Rangers, TCU against the Cowboys: ours is in it
        return twins[league]
    return ""


# Dec 25, render 1260: ESPN's "DraftKings sued by California for offering daily fantasy sports contests" was dropped as a
# betting promo on "daily fantasy". A lawsuit, a bill, a ban or a charge about betting is news about the business, as "Texas
# sues Kalshi" is, and a Texas one ("Texas lawmakers file bill to legalize sports betting", its lead naming the sportsbooks it
# would allow) has to reach the news rules. A headline that also names picks or odds, or a lead with a promo code or a bonus,
# is still the betting desk's pitch
_BETTING_NEWS_RE = re.compile(r"\b(?:sues|sued|suing|lawsuits?|indict(?:s|ed|ment)|charged (?:with|in|over|after|for)|"
                              r"arrest(?:s|ed)|bans?|banned|banning|legali[sz](?:e|es|ed|ing|ation)|illegal|unlawful|"
                              r"lawmakers|legislat(?:ure|ors?|ion|ive)|bills? (?:to|that|would)|files? (?:a )?bill|filed (?:a )?bill|"
                              r"regulators?|attorneys? general|judge|ruling|fined|settle(?:s|d|ment)|cease[- ]and[- ]desist)\b", re.I)
# Dec 30, render 1469: The Verge's "Trump signs ban on prediction market gambling involving war and death" was dropped as
# "sports betting picks or promo": "prediction" in "prediction market" read as a pundit's pick, so the ban was not news
# about betting. A prediction market is the betting venue (Kalshi, Polymarket), as a sportsbook is, and a ban, suit or bill
# about one is news; "Cowboys vs. Eagles prediction" is still the pundit's pick
_BETTING_PICKS_RE = re.compile(r"\b(?:best bets?|picks?|odds|parlays?|player props?|predictions?(?![- ]markets?\b)|"
                               r"against the spread)\b", re.I)
_BETTING_PITCH_RE = re.compile(r"\b(?:promo codes?|bonus codes?|bonus bets?|sign[- ]?up bonus(?:es)?|in bonus(?:es)?|"
                               r"bonus of \$|\$\d[\d,]* (?:in )?bonus)", re.I)


def betting_news(title: str, summary: str = "") -> bool:
    """'DraftKings sued by California for offering daily fantasy sports contests', 'Texas lawmakers file bill to legalize
    sports betting': a lawsuit, bill, ban or charge about betting, with no picks or odds in the headline and no promo code
    or bonus in the lead."""
    t = title or ""
    return bool(_BETTING_NEWS_RE.search(t)) and not _BETTING_PICKS_RE.search(t) and \
        not _BETTING_PITCH_RE.search(f"{t} {(summary or '')[:300]}")


def betting_promo(title: str, summary: str = "", url: str = "") -> bool:
    """'Cowboys vs. Eagles odds, picks, best bets', 'Get almost $4,000 in bonuses from betting apps': a sportsbook pitch
    carries a team name, so the DFW tier would keep it; it is an ad, not news. So is anything filed under a sports site's
    betting or prediction-market desk. News about betting itself (a lawsuit, a bill, a ban) is not (render 1260)."""
    path = urlsplit(url or "").path.lower()
    if any(seg in path for seg in _BETTING_PATHS) or _betting_slug(path):
        return True
    if betting_news(title, summary):
        return False
    return bool(_BETTING_RE.search(title or "") or _BETTING_RE.search((summary or "")[:300]))


_GAME_NOTES_RE = re.compile(r"^(?:(?:post|pre)-?game|game|weekly|match|series|week \d+)\s+(?:notes|quotes|notebook|stats)\b|"
                           r"^(?:notes|quotes)\s*(?:&|and)\s*(?:notes|quotes)\b|^box score\b|\bpostgame (?:notes|quotes)\b|"
                           r"^(?:game|match) (?:info|central|day central)\b|\bdepth chart\b|\bweekly release\b|"
                           r"^stats?\s*:|^by the numbers\b|"   # Nov 22: KXAN's stats explainer
                           # Nov 24: WFAA's "Texas high school football: Playoff matchups, schedule" is a listing
                           r":\s*(?:playoff\s+|bowl\s+|game\s+)?(?:matchups?|pairings|brackets?)(?:,?\s*(?:and\s+)?(?:schedules?|times|tv))?\s*$|"
                           # Nov 24: WFAA's "How to watch the NFL's Thanksgiving Day games", a day after the schedule post;
                           # Dec 6, render 581: WFAA's "SEC Championship: How to watch Texas vs. Georgia, ticket info" was
                           # drafted the morning after the game, once its result had gone out: a label before the colon
                           r"(?:^|:\s*)how to (?:watch|stream|listen)\b|\bwhere to (?:watch|stream)\b|\bwhat channel\b|\btv schedule\b|"
                           # Dec 22, render 1141: NBC 5's "Who is playing in NFL Week 16? Here's the full schedule" (the league's
                           # five days of games, "a Christmas Day tripleheader") was drafted as a sports text card: a week's
                           # slate is a listing to look things up in, like the TV schedule
                           r"^who(?:'s|’s| is| are) playing in (?:the )?(?:nfl|nba|mlb|nhl|mls|wnba|ncaa|college|bowl|week)\b|"
                           r"\b(?:nfl|nba|mlb|nhl|mls|wnba|ncaa|bowl|playoffs?|week \d+)\b.*\bhere(?:'s|’s| is) the "
                           r"(?:full |complete |entire )?(?:tv )?schedule\b|"
                           r"\bweek \d+ (?:schedule|slate)\b", re.I)
# Dec 7, render 611: The Hollywood Reporter's "Watch the Golden Globes Nominations Livestream" (a page to bookmark and
# "livestream the announcement right here") was drafted as a culture post with a photo of two guests at last year's
# ceremony: a title that offers a live stream to watch is a viewing guide, like "how to watch", and its point is a stream
# a card cannot play. News about a stream ("Trump calls off plan to livestream ...") offers nothing to watch and stays
_STREAM_GUIDE_RE = re.compile(r"\blive[- ]?stream", re.I)
_WATCH_OFFER_RE = re.compile(r"(?:^|[:|—–-]\s*)[\"'‘“]?watch\b|\bwatch (?:it )?(?:online|live|free|here|now)\b", re.I)


def stream_guide(title: str) -> bool:
    """'Watch the Golden Globes Nominations Livestream', 'College Football Playoff selection show live stream: Watch online,
    TV channel, time': a page that offers a live stream to watch (Dec 7, render 611). "... says people 'would rather not
    watch him die'" is news about a stream and offers nothing"""
    t = title or ""
    return bool(_STREAM_GUIDE_RE.search(t) and _WATCH_OFFER_RE.search(t))


# Dec 23, render 1181: WFAA's YouTube "A live look at the Dallas-Fort Worth airport on one of the busiest days of the year"
# ("So far, travel is running smoothly.") was drafted as a link post for 9:21 am: a live camera's look at a place is a shot to
# watch, not a report, and by the time it posts it is a recording of a quiet morning (FOX 4's article on the same crowds
# carries the news as an original post). A live look at something happening (a fire, a crash, storm damage) is the event's
# own picture and stays
_LIVE_LOOK_RE = re.compile(r"^[\"'‘“]?(?:(?:a|an)\s+)?live\s+(?:look|shot|view|cam(?:era)?|picture)s?\b"
                           r"(?:\s*[:|—–-]|\s+(?:at|of|inside|from|over)\b)", re.I)
_LIVE_LOOK_EVENT_RE = re.compile(r"\b(?:storms?|tornado(?:es)?|flood(?:s|ing|ed)?|hail|damage[ds]?|snow|ice|icy|wildfires?|"
                                 r"rescue[ds]?|standoff|chase|protests?|parade|launch(?:es)?)\b", re.I)


def live_look(title: str) -> bool:
    """'A live look at the Dallas-Fort Worth airport on one of the busiest days of the year' (render 1181): a live camera's
    shot of a place. 'A live look at the fire burning in downtown Fort Worth' and 'Live look: storm damage in Arlington'
    show something happening and stay"""
    from .images.subject import happened
    t = title or ""
    return bool(_LIVE_LOOK_RE.search(t)) and not happened(t) and not _LIVE_LOOK_EVENT_RE.search(t)


# Dec 10, render 729: NBC 5's "Coming Up: TCU to officially introduce Jason Eck as new head football coach" (lead: "The live
# press conference will appear in the player above when it begins. TCU is set to officially introduce ...") was drafted for
# 2:26 pm as a sports text card, an hour after TCU's own "Tune In" post (1:17 pm) and NBC's stream of the introduction (1:42
# pm) had gone out: a page that holds the outlet's player for a broadcast about to begin points to a stream a card cannot show,
# and its "is set to" is stale by the time the post goes out. The event's own story follows it, as it does the "Watch live:"
# pages the blocklist keeps out. A story whose video sits in the player ("Watch the full press conference in the player
# above") is news with a clip and stays
_STREAM_LABEL_RE = re.compile(r"^(?:coming up|up next|live|live now|streaming now|tune in|watch live|watch now)\s*[:|—–-]\s", re.I)
_STREAM_LEAD_RE = re.compile(
    r"\bwill (?:appear|stream|play|be (?:streamed|shown|carried|available))(?: live)?(?: here)? (?:in|on) the (?:video |live )?"
    r"player\b|"
    r"\b(?:watch|stream)(?: it)? live (?:in|on) the (?:video |live )?player\b|"
    r"\bplayer (?:above|below) (?:when|once|as soon as) (?:it|the [\w ]{1,30}) (?:begins|starts|gets underway)\b", re.I)


def stream_page(title: str, summary: str = "") -> bool:
    """'Coming Up: TCU to officially introduce Jason Eck ...' ("The live press conference will appear in the player above when
    it begins"), 'Live: TCU holds presser ...', 'Tune In: Jason Eck Introductory Press Conference': a page that holds the
    outlet's player for a broadcast, not a story (Dec 10, render 729)."""
    return bool(_STREAM_LABEL_RE.search((title or "").strip()) or _STREAM_LEAD_RE.search((summary or "")[:400]))


# Dec 10, render 731: WFAA's "This North Texas stadium was named a host venue for the 2027 Concacaf Gold Cup" came with only its
# feed's dek ("The Gold Cup will serve as a qualifying entry into the 2028 Copa America tournament, which is set to be hosted in
# the U.S. again.") and WFAA's page does not open to us: drafted as a DFW sports text card, the post would never have said which
# stadium. A headline that keeps back which place it means ("This North Texas stadium", "This Fort Worth restaurant", "These
# Tarrant County schools") makes a post only when the story's text names it: a name in front of the noun ("the Mansfield
# stadium"), a place's proper name ("Texas Health Mansfield Stadium", "Dickies Arena", "Fort Worth ISD") or a business's ("Joe
# T. Garcia's"). A person ("This Arlington teen ...", "These Fort Worth volunteers ...") is the story whatever their name, and
# "This is ..." or "This weekend ..." keeps nothing back
_WHICH_PLACE_NOUNS = (r"light show|stadium|arena|ballpark|venue|restaurant|bar|cafe|café|bakery|brewery|eatery|diner|food truck|"
                      r"store|shop|mall|business|company|school|campus|park|airport|hospital|church|museum|zoo|show|festival")
_WHICH_PLACE_MODIFIERS = (r"new|old|local|popular|beloved|historic|iconic|little|small|tiny|famous|hidden|longtime|family-owned|"
                          r"area|downtown|suburban|rural|holiday|drive-thru|drive-through|outdoor|indoor|public|private|charter|"
                          r"high|elementary|middle|award-winning")
_WHICH_PLACE_RE = re.compile(r"^\W*(?:[Tt]his|[Tt]hese|THIS|THESE)\s+(?!(?i:is|are|was|were|has|have|week|weekend|year|season|"
                             r"morning|afternoon|evening|time)\b)(?:(?:[A-Z][\w'’&.-]*|" + _WHICH_PLACE_MODIFIERS + r")\s+){0,4}?"
                             r"(?i:(" + _WHICH_PLACE_NOUNS + r"))(?:e?s)?\b")
_PLACE_NAME_RE = re.compile(r"\b(?:[A-Z][\w'’&.-]*\s+){1,5}(?:Stadium|Field|Park|Arena|Center|Centre|Coliseum|Bowl|Dome|Pavilion|"
                            r"Hall|Theater|Theatre|Gardens?|Ranch|Club|Market|Lake|Airport|Hospital|School|ISD|College|University|"
                            r"Church|Museum|Zoo|Lights|Show|Festival|Fest|Mall|Plaza|Square|Brewing|Brewery|Bakery|Cafe|Café|"
                            r"Kitchen|Grill|BBQ|Barbecue|Tavern|Saloon)\b")
_NAME_POSSESSIVE_RE = re.compile(r"\b([A-Z][\w.&-]*)['’]s\b")
_NOT_A_NAME = {"the", "a", "an", "this", "that", "these", "those", "its", "their", "our", "his", "her", "new", "each", "every",
               "another", "one", "which", "what", "texas", "north", "dfw", "u.s"}


def unnamed_place(title: str, summary: str = "") -> str:
    """'This North Texas stadium was named a host venue for the 2027 Concacaf Gold Cup' with a text that never says which
    stadium -> 'stadium'; '' when the headline keeps nothing back or the text names the place (Dec 10, render 731)."""
    m = _WHICH_PLACE_RE.match(title or "")
    if not m:
        return ""
    long_words = [w for w in re.findall(r"[A-Za-z][\w'’-]*", title) if len(w) > 3]
    if m.group(1)[0].isupper() and sum(w[0].isupper() for w in long_words) <= 0.7 * len(long_words):
        return ""          # "This Southwest Christian School senior explores Fort Worth ...": the headline names the place
    text = summary or ""
    shown = {w.lower() for w in re.findall(r"[\w&]+", title)} | _NOT_A_NAME
    noun = m.group(1).lower()
    for n in re.finditer(r"\b([A-Z][\w'’&.-]*)\s+(?i:" + re.escape(noun) + r")", text):
        if n.group(1).strip("'’.").lower() not in shown:
            return ""                                          # "the Mansfield stadium"
    for p in _PLACE_NAME_RE.finditer(text):
        if not {w.lower() for w in re.findall(r"[\w&]+", p.group(0))} <= shown:
            return ""                                          # "Texas Health Mansfield Stadium", "Dickies Arena"
    if any(p.group(1).strip(".").lower() not in shown for p in _NAME_POSSESSIVE_RE.finditer(text)):
        return ""                                              # "Joe T. Garcia's"
    return noun


_GRADES_RE = re.compile(r"\bgrades\s*:|\breport cards?\b", re.I)          # CBS's grades column, but only for a game: a school's
                                                                          # A-F grades or report card are education news


# Dec 22, render 1142: the City of Arlington's feed dated "Make a Long-Lasting Impact This Holiday Season by Recycling" noon
# Tuesday, Dec 22, 2026, but the page's address files it under News-Articles/2025/December, where the city's articles of last
# December live (this season's are under 2026/November and 2026/December): a feed can re-date an old page, and the address
# keeps the month it was written
_ADDRESS_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
                   "november", "december")
_ADDRESS_MONTH_RE = re.compile(r"/(20\d\d)/(0?[1-9]|1[0-2]|" + "|".join(_ADDRESS_MONTHS) + r")(?=/)", re.I)
ADDRESS_GRACE_DAYS = 62


def old_address(url: str, dated: datetime | None) -> str:
    """'December 2025' when a page's address files it under a month that ended more than two months before the date its
    feed gives it; '' otherwise (no month in the address, or a page that is as new as its feed says)."""
    m = _ADDRESS_MONTH_RE.search(urlsplit(url or "").path)
    if not m or dated is None:
        return ""
    year, month = int(m.group(1)), m.group(2).lower()
    month = int(month) if month.isdigit() else _ADDRESS_MONTHS.index(month) + 1
    month_end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=dated.tzinfo)
    if (dated - month_end).days <= ADDRESS_GRACE_DAYS:
        return ""
    return f"{_ADDRESS_MONTHS[month - 1].capitalize()} {year}"


# Dec 28, render 1393: CBS Sports' "College Football Playoff schedule: 12-team bracket, scores, games, kickoff times, locations
# for 2026-27 CFP" and "2026 College Football Playoff bracket: Full schedule, scores for 12-team field with dates, times,
# locations" waited for a picture and a summary to retry as sports news: a headline that lists what a page holds to look up
# (a bracket or a schedule with its scores, dates, times, places and channels) is a reference page, kept up to date all
# season, not a story. A bracket or a schedule that is released, revealed or announced is news and stays
_LISTING_WORD_RE = re.compile(r"\b(?:brackets?|schedules?|scores|results|kickoff times|(?:start|game|tip-?off) times|times|dates|"
                              r"locations|venues|sites|tv channels?|channels|how to watch|matchups|seeds|seedings)\b", re.I)
_LISTING_NEWS_RE = re.compile(r"\b(?:released?|revealed?|reveals|announced?|announces|unveil(?:s|ed)?|set for|finalized|"
                              r"changes?|changed|moved?|postponed|delayed|canceled|cancelled)\b", re.I)


def reference_listing(title: str) -> bool:
    """'College Football Playoff schedule: 12-team bracket, scores, games, kickoff times, locations for 2026-27 CFP': four or
    more kinds of things to look up, a bracket or a schedule among them, and no news of the schedule itself (render 1393)."""
    t = title or ""
    kinds = {re.sub(r"s$", "", m.group(0).lower()) for m in _LISTING_WORD_RE.finditer(t)}
    return len(kinds) >= 4 and bool(kinds & {"bracket", "schedule"}) and not _LISTING_NEWS_RE.search(t)


def game_notes(title: str) -> bool:
    """'Postgame Notes - vs. Utah', 'Notes & Quotes', 'Box Score', 'Weekly Release': a team's stat sheet for a game the page
    has already posted (Nov 22: TCU's postgame notes came an hour after the recap and opened "TEAM NOTES TCU has now scored
    in 432 consecutive games")."""
    t = (title or "").strip()
    if _GAME_NOTES_RE.search(t):
        return True
    sports = re.search(r"\bvs\.?\s|\b(?:college football|football|basketball|baseball|hockey|soccer|nfl|nba|mlb|nhl|mls|ncaa|"
                       r"week \d+|win|loss|game|season)\b", t, re.I)
    if reference_listing(t) and (sports or re.search(r"\b(?:cfp|playoffs?|bowls?|tournament|march madness)\b", t, re.I)):
        return True                       # a city's holiday trash-pickup schedule is a notice, not a team's listing
    return bool(_GRADES_RE.search(t)) and (_sports_result(t) or bool(sports))


# Dec 28, render 1380: Texas Monthly's "The Texanist: Is Texas Still Texas if Liberals Are in Charge?" (the magazine's advice
# column, a reader's question and the columnist's answer) waited as Texas politics news: the column's name opens the headline
_COLUMN_RE = re.compile(r"^(?:[A-Z][a-z]+ on [A-Z][a-z]+|Opinion|Column|Commentary|Editorial|Letters?(?: to the [Ee]ditor)?|Analysis|Perspective|"
                        r"Guest column|Op-Ed|Essay|Review|Where I Live|My Fort Worth|Diary|Notebook|Letter from [A-Z][a-z]+|First Person|Voices|"
                        r"(?:The |Ask the )?Texanist)\s*[:|—–-]\s")
# Dec 28, render 1380: Texas Monthly's "Greg Abbott, Dan Patrick, and Ken Paxton Are Our Bum Steers of the Year!" (the magazine's
# annual satirical awards) waited as Texas politics news, where the governor's library portrait would have gone over its jokes:
# the Bum Steer Awards are the magazine's satire, whoever they name
_SATIRE_AWARDS_RE = re.compile(r"\bbum steers?\b", re.I)
# Dec 8, render 659: CBS Sports' "Trotter's Trends: Unpacking the eight remaining undefeated teams from Texas and LSU to Houston and
# High Point" was drafted as a Texas sports text card, its caption in the writer's voice ("Travis Steele's boys", "crystal ball").
# A writer's named feature ("Trotter's Trends", "Snyder's Soapbox", "Karabell's notebook", "Kiper's Big Board", "An Agent's Take",
# "Tom Fornelli's CFP Vibe Check", "Reid's midseason NFL mock draft") is a column. "Fort Worth's housing trends: ..." stays news.
_NAMED_COLUMN_RE = re.compile(
    r"^(?:An?\s+)?(?:[A-Z][\w.'’-]*\s+){0,2}[A-Z][\w-]*['’]s\s+(?:"
    r"(?:Trends|Take|Takes|Soapbox|Musings|Ramblings|Thoughts|Observations|Corner|Column|Mailbag|Notebook)"
    r"|(?i:(?:[\w-]+\s+){0,3}?(?:vibe check|big board|mock draft|power ratings|notebook|mailbag|soapbox|report card)))"
    r"\s*[:|—–]\s")


_EXPERT_RE = re.compile(r"\b(?:experts?|ethicists?|analysts?|professors?|economists?|attorneys?|lawyers?|historians?|psychologists?|"
                        r"doctors?|scientists?|strategists?|insiders?)\s+(?:weighs?|weighed)\s+in\b", re.I)


_ARCHIVE_RE = re.compile(r"^(?:watch|replay|rewind)\b[^.]{0,160}?\b(?:as it happened|archived? (?:footage|coverage|video|broadcast)|"
                         r"original (?:broadcast|coverage)|full (?:broadcast|newscast))\b|^(?:from the archives?|flashback|throwback)\b", re.I)


_RANKINGS_RE = re.compile(r"\b(?:top 25|top-25|power rankings?|coaches poll|ap poll|cfp rankings?|playoff rankings?|"
                          r"college (?:football|basketball) rankings?|bracketology|"
                          # Dec 7, render 617: CBS Sports' "First college basketball NET rankings released by NCAA: Illinois debuts
                          # at No. 1 ahead of Houston, Vanderbilt" was drafted as Texas sports on "Houston"; the selection
                          # committee's metrics and the computer ratings are national lists too
                          r"college (?:football|basketball) (?:net|kenpom|bpi|fpi|sp\+|rpi) (?:rankings?|ratings?)|"
                          r"net (?:rankings?|ratings?)|kenpom (?:rankings?|ratings?)|(?:bpi|fpi|sp\+|rpi) (?:rankings?|ratings?)|"
                          # Nov 26, render 274: CBS Sports' "Week 13 College Football Playoff impact games: USC-UCLA, Alabama-Auburn
                          # hold major implications", a national slate with a 2018 media-day photo
                          r"(?:playoff )?impact games|games to watch|must-watch games|games with (?:playoff |major |bowl )?implications)\b", re.I)
_LOCAL_TEAMS_RE = re.compile(r"\b(?:tcu|horned frogs|frogs|cowboys|mavericks|mavs|rangers|stars|fc dallas|wings|smu|mean green|unt|"
                             r"ut arlington|uta|mavericks)\b", re.I)


_COLUMN_ROUNDUP_RE = re.compile(
                         # Nov 25, ESPN: "Rams and Cowboys top Week 12 uniforms" ("what each NFL team is wearing"), a league roundup
                         r"\bweek \d+ uniforms\b|\buniforms? (?:tracker|roundup|rankings?|power rankings)\b|"
                         # Nov 27, render 310: ESPN's "Houston's all-black threads top best uniforms of college football Week 13"
                         r"\b(?:best|worst|coolest|ugliest|sharpest|favorite)\s+(?:[\w'-]+\s+){0,2}uniforms\b|\btop\s+(?:\d+\s+)?uniforms\b|"
                         r"\buniforms of (?:college football |the nfl |the nba |the )?week\b|"
                         r"\bwhat each (?:nfl |nba |college )?team is wearing\b|"
                         # Dec 24, render 1227: CBS Sports' "College Football Playoff Christmas wish list: What all eight teams
                         # need most to win a national title", retried every two hours for a picture: a league's or a field's wish
                         # lists are a writer's list of what each team should want, as every "wish list" headline on file is
                         # (power rankings, picks columns). A hospital's patients' Christmas wish lists name no league or team
                         r"\b(?:nfl|nba|mlb|nhl|nwsl|mls|wnba|college football|cfp|playoffs?|league|teams)\b[^.]{0,60}?\bwish ?lists?\b|"
                         r"\bwish ?lists?\b[^.]{0,40}?\b(?:nfl|nba|mlb|nhl|nwsl|mls|wnba|teams|league)\b|"
                         # Dec 31, render 1480: CBS Sports' "2027 New Year's resolutions for every NFL team: Super Bowl or bust for
                         # 49ers, Cowboys need overhaul" ("Here is one New Year's resolution for every NFL team") reached the writer
                         # as Cowboys news: a league's or its teams' New Year's resolutions are a writer's list of what each team
                         # should want, as their wish lists are. A gym's resolution crowds and league owners' resolutions stay
                         r"\b(?:nfl|nba|mlb|nhl|nwsl|mls|wnba|college football|cfp|league|teams?|franchises?)\b[^.]{0,60}?"
                         r"\bnew\s+year(?:'|’)?s?(?:'|’)?\s+resolutions?\b|"
                         r"\bnew\s+year(?:'|’)?s?(?:'|’)?\s+resolutions?\b[^.]{0,40}?\b(?:nfl|nba|mlb|nhl|nwsl|mls|wnba|teams?|"
                         r"franchises?|league)\b|"
                         # Nov 26, render 264: the Arlington Report's weekly "Out and About in Arlington: ..." events column
                         r"^out and about\b|^weekend worthy\b|"
                         # Dec 9, render 692: the City of Arlington's weekly "Free & Fun Events in Arlington: December 10 - 16,
                         # 2026" (its newsletter's list, captioned "Enjoy these free and fun events scheduled across The
                         # American Dream City ...") named no event: a week's list of events is a listings page, as "Out and
                         # About" is
                         r"\b(?:events|things to do)\b[^:]{0,40}:\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+"
                         r"\d{1,2}\s*(?:-|–|—|to|through)\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?\d{1,2}\b|"
                         # Nov 26, render 268: ESPN's "With World Cup qualification at stake, the USWNT has no excuses"
                         r"\b(?:has|have) no excuses?\b|\bno more excuses\b|"
                         # Nov 25, render 257: CBS Sports' "NFL on Thanksgiving halftime shows: Ranking the 10 most memorable
                         # performances", a writer's list of past shows (drafted with the downtown skyline)
                         r"(?:^|[:;—–]\s*)ranking (?:the|every|all|each)\b|"
                         # Nov 27, render 304: CBS Sports' "A premature, unauthorized, tiered ranking of every possible Dallas
                         # Cowboys coach -- should Jerry Jones need it"
                         r"\branking of (?:every|all|each|the)\b|\btiered ranking\b|\btier list\b|\bshould [\w .'’-]{2,30} need it\b|"
                         r"\b\d+\s+(?:most\s+)?(?:memorable|iconic|greatest|unforgettable|legendary|underrated|overrated)\b|"
                         # Nov 25: CultureMap's "Get holly jolly at these 2026 holiday pop-up bars around Fort Worth": a guide's list
                         r"\b(?:at|to|try|visit|check out|hit|from) these\b(?:\s+[\w'’-]+){0,5}?\s+(?:bars|restaurants|spots|places|patios|"
                         r"brunches|shops|cafes|breweries|displays|markets|events)\b|"
                         # Nov 25: Fort Worth Weekly's "Film Shorts // November 25 – December 1, 2026" (capsule reviews of the week's
                         # movies) drew the Stockyards' cattle pens; a weekly listings page is a column, not news
                         r"^(?:film shorts|night & day|night and day|music listings|film listings|stage listings|art listings)\b|"
                         r"\s//\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d|"
                         # Nov 26, render 290: "'Happy Thanksgiving America': Jason Kelce leads reactions to Eagles' win over
                         # Cowboys": other people's posts about a game the page already reported
                         r"\b(?:leads?|tops) reactions\b|\b(?:social media|twitter|the internet|nfl world|fans|x) reacts?\b|"
                         # Nov 28, render 328: WFAA's "'It's just pitiful. It's ridiculous.' | Dallas Cowboys superfans share their
                         # frustration and angst": fans' feelings about a season are a feature, not news
                         r"\b(?:super ?)?fans (?:share|sound off|vent|voice|air|express|weigh in|speak out|unload|lament)\b|"
                         r"\breactions? to (?:the )?[\w'’ .-]{0,40}?(?:win|loss|victory|defeat|collapse|comeback|meltdown|upset)\b|"
                         # Dec 21, render 1106: CBS Sports' "Reseeding the College Football Playoff bracket: Miami unseats Texas as
                         # No. 5 seed entering quarterfinals", a writer's own reseeding of the field that reads as a real change of
                         # seeds. A headline that opens on the writer's reseeding or re-ranking is that exercise; news of a format
                         # that reseeds teams ("CFP to adopt reseeding after the first round") stays
                         r"^\s*re-?(?:seeding|ranking)\b|\b(?:we|i) re-?(?:seeded|ranked)\b|"
                         r"\b(?:winners and losers|takeaways|overreactions|what we learned|things we learned|observations from|"
                         r"instant analysis|hot takes?|mailbag|studs and duds|stock up,? stock down|"
                         r"grades for (?:every|each|all) (?:team|player|game)|week \d+ grades)\b|"   # Nov 22: CBS's "NFL Week 11 grades for every team"
                         # Nov 24: NBC 5's "Perfect offense, tolerable defense give Cowboys something to build on; will they?"
                         r"[;:,]\s*(?:but\s+)?(?:will|can|could|should|would|do|does|did|is|are)\s+(?:they|he|she|it|we|you)\b[^?]{0,30}\?\s*$|"
                         # Nov 24: CBS Sports' "Arch Manning may be ready to leave Texas. Is he ready to start in the NFL?"
                         r"[.!]\s+(?:is|are|will|can|could|should|would|does|do)\s+(?:he|she|they|it|this|that)\b[^?]{0,60}\?\s*$", re.I)


_GAME_PRESSER_RE = re.compile(r"\b(?:post-?game|pre-?game)\b", re.I)
_PRESSER_RE = re.compile(r"\b(?:press conference|presser|media availability|media session)\b", re.I)


_HIGHLIGHT_REEL_RE = re.compile(r"\b(?:best plays|top plays|week \d+ highlights|full highlights|game highlights|every (?:catch|touchdown|td|snap|sack)|"
                                r"mic'?d up|all-22|film room|condensed game|"
                                # Nov 28, render 329: CBS Texas's "North Texas high school football teams battle in regionals":
                                # a station's round of many games is a highlights roundup, not one story
                                r"teams (?:battle|face off|square off|clash|compete)|playoff (?:roundup|scores|highlights)|"
                                r"friday night (?:highlights|scores|roundup)|scores and highlights|highlights and scores|scoreboard)\b",
                                re.I)


_CIVIC_NAMING_RE = re.compile(r"\b(?:streets?|roads?|avenues?|parks?|schools?|plazas?|library|libraries|buildings?|bridges?)\b[^.]{0,40}"
                              r"\b(?:dedicated|renamed|named after|named for)\b|\b(?:dedicat\w+|renam\w+)\b[^.]{0,40}"
                              r"\b(?:streets?|roads?|parks?|schools?|plazas?|library|bridges?)\b", re.I)
_NON_TARRANT_PLACES = ("dallas", "fair park", "plano", "frisco", "garland", "irving", "mckinney", "denton", "richardson", "mesquite",
                       "carrollton", "lewisville", "allen", "rowlett", "desoto", "duncanville", "cedar hill", "lancaster", "addison",
                       # the suburbs the DFW tier scores since render 1236: their councils and features are theirs too
                       "coppell", "flower mound", "rockwall", "little elm", "sachse", "farmers branch", "balch springs", "waxahachie",
                       # and since render 1242, the suburbs south and east of Dallas and in Collin County
                       "forney", "glenn heights", "seagoville", "midlothian", "wylie", "royse city", "celina",
                       # and since render 1315, Decatur, the Wise County seat in Fort Worth's metro division, since render
                       # 1394 Cleburne, the Johnson County seat, and since render 1473 Aubrey, in Denton County
                       "decatur", "cleburne", "aubrey")
# Dec 20, render 1077: NBC 5's "West Oak Cliff community left shaken after young parents killed days apart" (two parents, both
# 21, shot dead days apart at a west Oak Cliff apartment complex; "Dallas police haven't announced any arrests") was dropped as
# "not local enough (relevance 0 < 2)": the DFW tier read "Dallas" in a headline but not the city's neighborhoods, so the Dallas
# crime story the page posts most weeks ("Two men killed in shooting at Dallas sports bar") went missing whenever the station
# named the neighborhood instead (WFAA's "Significant damage to southeast Oak Cliff grocery store after overnight fire", Dec 17).
# A Dallas neighborhood is Dallas: it scores as the keyword "dallas" does, once, never as a second place (PLACE_ALIASES), and a
# neighborhood's church food drive is another city's community feature, as Dallas's would be. Only names that mean Dallas
# wherever they appear (no "Uptown", "Lakewood" or "Highland Park"; Pleasant Grove, Utah is read away as a namesake).
DALLAS_NEIGHBORHOODS = ("oak cliff", "deep ellum", "bishop arts", "lake highlands", "preston hollow", "pleasant grove",
                        "lower greenville", "kessler park", "vickery meadow", "trinity groves", "love field", "white rock lake",
                        "fair park", "klyde warren park", "dealey plaza", "bachman lake")
_TARRANT_PLACES = ("fort worth", "tarrant", "arlington", "grand prairie", "mansfield", "keller", "southlake", "grapevine", "colleyville",
                   "euless", "bedford", "hurst", "north richland hills", "haltom city", "benbrook", "crowley", "saginaw", "azle",
                   "white settlement", "watauga", "richland hills", "forest hill", "kennedale", "burleson", "weatherford")


def other_city_civic(title: str) -> bool:
    """'Fair Park streets dedicated in honor of 2 leaders from African American Museum in Dallas': another city's street
    names, park names and dedications are that city's civic news, not Fort Worth's (Nov 23, CBS News Texas)."""
    low = (title or "").lower()
    return bool(_CIVIC_NAMING_RE.search(title or "")) and any(p in low for p in _NON_TARRANT_PLACES + DALLAS_NEIGHBORHOODS) \
        and not any(p in low for p in _TARRANT_PLACES)


# Dec 12, render 781: WFAA's "Popular Irving-based Dominican restaurant to close its doors" (food, dfw) waited in the queue the
# morning its video, "Doña Maria's final chapter in North Texas", was skipped: one restaurant, shop or business opening, closing
# or moving in another city is that city's news, not Fort Worth or regional news. A chain's news across the region ("... closes
# 10 DFW stores") names no one other city, and a business that comes to our side names our side.
_OTHER_CITY_BUSINESS_RE = re.compile(
    r"\b(?:dallas|plano|frisco|garland|irving|mckinney|denton|richardson|mesquite|carrollton|lewisville|allen|rowlett|desoto|"
    r"duncanville|cedar hill|lancaster|addison|las colinas|deep ellum|bishop arts|lower greenville|oak cliff|houston|austin|"
    r"san antonio|el paso|waco)(?:-based|-area|'s|’s)?\s+(?:[\w'’&-]+\s+){0,3}?"
    r"(?:restaurant|caf[eé]|bakery|food truck|diner|taqueria|eatery|bistro|brewery|winery|distillery|coffee shop|donut shop|"
    r"barbershop|salon|boutique|bookstore|bar|store|shop|business|steakhouse|pizzeria|cantina|grocery|grocer)\b[^.:|]{0,40}?"
    r"\b(?:to close|clos(?:es|ed|ing)|shut(?:s|ting)? down|shutters?|shuttered|to shut|reopen(?:s|ed|ing)?|opens?|opening|to open|"
    r"moves?|moving|relocat(?:es|ed|ing)|says goodbye|bids farewell|last day)\b", re.I)


# Dec 20, render 1057: WFAA's YouTube "Stores pulling AI toys off shelves — including one made by North Texas company"
# (researchers found some of the toys can discuss how to light matches or find knives) was drafted as a link share: stores
# pulling toys is national news, and its only North Texas tie is the maker of one of them. A video can only be shared as a
# link, so it has to be Fort Worth news: a headline whose only local words name a company that makes, sells or owns something
# ("made by North Texas company", "a Dallas-based startup") is a national story with a local hook. "Dallas-based company to
# open plant in Fort Worth" and a Fort Worth company keep their place
_COMPANY_HOOK_PLACES = (r"(?:north texas|dfw|dallas|dallas-fort worth|dallas-area|texas|frisco|plano|irving|richardson|mckinney|"
                        r"allen|addison|carrollton|denton|lewisville|coppell|austin|houston|san antonio)")
_COMPANY_HOOK_RE = re.compile(
    r"\b(?:made|built|developed|created|designed|sold|owned|founded|run|manufactured|produced|distributed) by (?:a |an |the )?"
    + _COMPANY_HOOK_PLACES + r"(?:[- ]based|[- ]area)? (?:company|business|firm|startup|start-up|maker|manufacturer|brand|"
    r"retailer)\b|\b" + _COMPANY_HOOK_PLACES + r"[- ]based (?:company|business|firm|startup|start-up|maker|manufacturer|brand)\b",
    re.I)
_COMPANY_HOOK_LOCAL_RE = re.compile(r"\b(?:north texas|dfw|metroplex|tarrant|fort worth|dallas|texas|texans?)\b", re.I)


def company_hook_only(title: str) -> bool:
    """'Stores pulling AI toys off shelves — including one made by North Texas company': the headline's only local words name
    a company; the rest of it happens anywhere."""
    t = title or ""
    m = _COMPANY_HOOK_RE.search(t)
    if not m:
        return False
    rest = f"{t[:m.start()]} {t[m.end():]}"
    return not _COMPANY_HOOK_LOCAL_RE.search(rest) and not _title_places(rest)


# Dec 21, render 1105: the City of Fort Worth's YouTube short "Stop Illegal Gunfire & Fireworks in Fort Worth" (no description;
# "DO NOT CALL 911" over a drone shot of rooftops) was drafted as a link post for 9:46 am, and Trinity Metro's "Grapevine Christmas
# Capital of Texas" ("Grapevine is magical any time of day, but the Christmas Capital of Texas truly comes to life after dark.")
# as a text card for 10:11. A video is shared as a link, and only news is worth one: an agency's public-service message (a
# safety slogan told to the viewer) and a place's promotion are no news. A police channel asking for help to find someone is
# news, and stays.
_PSA_TITLE_RE = re.compile(r"^\s*(?:stop|don['’]?t|do not|never(?=\s)|remember to|be (?:safe|smart|aware|careful|prepared|ready)|"
                           r"keep (?:your|you|kids|children|pets|yourself|safe|warm)|celebrate (?:safely|responsibly)|say no|please|"
                           r"avoid|slow down|buckle up|drive (?:sober|safe|safely)|lock (?:your|up)|protect (?:your|yourself)|"
                           r"watch out|look out|stay (?:safe|alert|warm|cool|off|home)|plan ahead|make sure)\b"
                           r"(?!\s+(?:signs?|lights?|arms?|cameras?)\b)", re.I)
_PSA_WORD_RE = re.compile(r"\b(?:PSA|public service announcement|safety tips?)\b", re.I)
_HELP_FIND_RE = re.compile(r"\b(?:identify|locate|find|missing|wanted|suspects?|tips?)\b", re.I)


def psa_video(title: str, summary: str = "") -> bool:
    """An agency's public-service message: a safety slogan told to the viewer ("Stop Illegal Gunfire & Fireworks in Fort
    Worth", "Don't drink and drive this holiday", "PSA: ...") rather than news of something that happened or will."""
    t = title or ""
    if _HELP_FIND_RE.search(t):
        return False
    return bool(_PSA_TITLE_RE.search(t) or _PSA_WORD_RE.search(t))


# a visit's selling words: one is a lively lead ("the parade comes to life"), two or more are a promotion
_PROMO_COPY_RE = re.compile(r"\b(?:is magical|so magical|truly magical|comes? to life|come alive|don['’]?t miss|"
                            r"plan your(?: \w+)? (?:visit|day|trip|ride|journey)|"
                            r"hop (?:on|aboard)|all aboard|ride with us|make (?:memories|a day of it)|"
                            r"perfect (?:day|outing|getaway|gift|date)|bucket list|must-see|you won['’]t want to miss|"
                            r"get in the (?:holiday|christmas) spirit|festive fun|holiday magic|christmas capital of texas|"
                            # Dec 21, render 1115: Trinity Metro's "Ride TEXRail to and from DFW Airport" ("Flying out of DFW
                            # Airport? Skip the traffic and airport parking ... this step-by-step guide ... Let's Ride!")
                            r"skip the (?:traffic|parking|hassle|lines?|stress)|let['’]s ride|step-by-step guide|"
                            r"easier than you think|from train to plane)\b", re.I)
# a transit agency's own "ride it to ..." video ("Ride TEXRail to and from DFW Airport", "Ride TEXRail to the Grapevine Parade of
# Lights") sells the ride by its title alone
_RIDE_PROMO_TITLE_RE = re.compile(r"^\W*(?:ride|take|hop on|catch)\s+(?:the\s+)?(?:TEXRail|TRE|Trinity Railway Express|Trinity Metro|"
                                  r"DART|the bus|the train|ZIPZONE|the Molly|Molly the Trolley|TEXRail and TRE)\b", re.I)
# Dec 23, render 1200: Visit Fort Worth's "January in Fort Worth Things to Do" (the tourism bureau's monthly guide video, posted
# with no description) was drafted as a link post. A guide to things to do is a calendar of picks that sells a visit by its title
# alone, as "Ride TEXRail to ..." sells the ride; the channel's "December", "November", "October" and "September in Fort Worth -
# Things to Do" are the same video, and a station's weekend picks segment is a listing too
_GUIDE_TITLE_RE = re.compile(r"\bthings to do\b", re.I)
# Dec 23, render 1205: Trinity Metro's "Enjoy the Holiday Lights with Trinity Metro" ("The stars at night aren't the only thing
# big and bright this time of year", 87 views) was drafted as a link post: a video whose title invites the viewer to enjoy,
# experience, discover or explore something is the channel's advertisement, as "Ride TEXRail to ..." is. A news video says
# what happened ("See the damage ..." shows it, and stays)
_INVITATION_TITLE_RE = re.compile(r"^\W*(?:enjoy|experience|discover|explore)\b", re.I)
# Dec 28, render 1399: Trinity Metro's YouTube "Know Your Route: Route 2" (no description) was held only by the day's traffic cap,
# which would have carried it into tomorrow's render: an episode of the agency's route-explainer series teaches a rider the route,
# as "Ride TEXRail to ..." sells the ride (render 1115), and reports nothing. A change to a route ("Route 2 detour", "New Route 2
# schedule starts Jan. 5") is news, and the news words above keep it
_RIDER_GUIDE_TITLE_RE = re.compile(r"^\W*(?:know your (?:route|ride|stop|bus|line|train|station|fares?|transit)|"
                                   r"how to (?:ride|use|pay for|board|catch|plan) (?:the\s+)?(?:TEXRail|TRE|Trinity Railway Express|"
                                   r"Trinity Metro|DART|ZIPZONE|bus|train|a bus|transit|your (?:trip|ride))|"
                                   r"rider(?:s|['’]s)? (?:tips?|guide)|riding tips)\b", re.I)
# Dec 23, render 1207: WFAA's YouTube "A look inside the new expansion at the National Cowgirl Museum and Hall of Fame in Fort
# Worth" ("The National Cowgirl Museum and Hall of Fame had a $19 million expansion bringing new exhibits and experiences for
# everyone") was drafted as a link post six weeks after the expansion opened (the museum's own news is dated Nov. 11): the
# station's holiday-outing segment, which its article calls "This holiday, enjoy the history of Cowgirls at the National Cowgirl
# Museum". A tour of a place reports nothing unless its title or its first sentence says what makes it news today; "First look
# inside Fort Worth's Sandman Signature Hotel ahead of reopening after explosion" (Nov 25) does
_TOUR_TITLE_RE = re.compile(r"\blook\s+inside\b|\binside\s+look\b|\bpeek\s+inside\b|\bstep\s+inside\b|\bsneak\s+peek\b", re.I)
_TOUR_NEWS_RE = re.compile(r"\b(?:re)?open(?:s|ed|ing)?\b|\bunveil(?:s|ed|ing)?\b|\bdebut(?:s|ed)?\b|\bahead of\b|"
                           r"\b(?:today|tonight|this morning|this week)\b", re.I)
_PROMO_NEWS_RE = re.compile(r"\b(?:opens?|opening|closes?|closing|closed|closure|cancel(?:s|ed|led)?|delays?|delayed|detours?|"
                            r"crash|fire|killed|dies|died|dead|arrest(?:s|ed)?|announces?|approves?|approved|votes?|"
                            r"new (?:route|line|service|station|schedule|fares?)|service (?:change|alert|update)s?|schedules?|"
                            r"record|first|returns?|after \d+)\b", re.I)


def promo_video(title: str, summary: str = "") -> bool:
    """A place's or a service's promotion ("Grapevine Christmas Capital of Texas": "Grapevine is magical any time of day ...
    truly comes to life after dark"): its words sell a visit, and its headline reports nothing."""
    if _PROMO_NEWS_RE.search(title or ""):
        return False
    if _RIDE_PROMO_TITLE_RE.search(title or ""):
        return True                         # "Ride TEXRail to and from DFW Airport" (render 1115)
    if _GUIDE_TITLE_RE.search(title or ""):
        return True                         # "January in Fort Worth Things to Do" (render 1200)
    if _INVITATION_TITLE_RE.search(title or ""):
        return True                         # "Enjoy the Holiday Lights with Trinity Metro" (render 1205)
    if _RIDER_GUIDE_TITLE_RE.search(title or ""):
        return True                         # "Know Your Route: Route 2" (render 1399)
    if _TOUR_TITLE_RE.search(title or ""):
        first = re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=1)[0][:300]
        if not (_PROMO_NEWS_RE.search(first) or _TOUR_NEWS_RE.search(f"{title} {first}")):
            return True                     # "A look inside the new expansion at the National Cowgirl Museum" (render 1207)
    text = f"{title or ''} {(summary or '')[:400]}"
    sold = {m.group(0).lower() for m in _PROMO_COPY_RE.finditer(text)}
    return len(sold) >= 2


def other_city_business(title: str) -> bool:
    """'Popular Irving-based Dominican restaurant to close its doors': one business opening, closing or moving in another
    city is that city's news (Dec 12, render 781)."""
    low = (title or "").lower()
    return bool(_OTHER_CITY_BUSINESS_RE.search(title or "")) and not any(p in low for p in _TARRANT_PLACES)


_NAME_RUN_RE =re.compile(r"\b([A-Z][\w&.'’-]+(?:\s+(?:of\s+)?[A-Z][\w&.'’-]+)+)\b")


def _subject_names(text: str) -> set[str]:
    from .images.subject import TEAM_WORDS
    names = set()
    for m in _NAME_RUN_RE.findall(text or ""):
        n = re.sub(r"^(?:the|dallas|fort worth|texas)\s+", "", m.lower())    # "Dallas Cowboys" is the Cowboys
        if len(n) > 3:
            names.add(n)
    low = f" {(text or '').lower()} "
    names.update(t for t in TEAM_WORDS if f" {t} " in low or f" {t}." in low or f" {t}," in low)
    return names


def same_subjects(text: str, posted_title: str) -> bool:
    """WFAA's 'Salvation Army kicks off Thanksgiving campaign at AT&T Stadium ... partnership with the Cowboys' came the
    morning after 'Dallas Cowboys mark 30 years of giving back with Salvation Army' went out (Nov 23): a video naming the
    same two subjects as a recent post is that post again."""
    return len(_subject_names(text) & _subject_names(posted_title)) >= 2


# Nov 28, render 327: WFAA's YouTube "Full interview: Fort Worth Police Chief Eddie Garcia discusses changes to FWPD's pursuit
# policy" came the morning after "Fort Worth police tighten pursuit policy ..." went out, and the two named no subject in
# common (a chief's name against a department): a video sharing the posted story's own topic phrase is that story again
_GENERIC_PHRASE_WORDS = {"fort", "worth", "north", "texas", "county", "tarrant", "dallas", "city", "police", "department", "chief",
                         "council", "school", "news", "live", "video", "full", "interview", "update", "today", "tonight",
                         "weekend", "week", "says", "said", "after", "before", "with", "from", "this", "that", "their", "about",
                         "over", "into", "what", "when", "where", "will", "would", "could", "people", "officials", "residents",
                         # Dec 10, render 738: WFAA's "Fort Worth nonprofit provides free veterinary care to pets of unhoused
                         # people" was dropped as a video of the morning's "The gift of giving: Nonprofit provides Christmas
                         # cheer for children of incarcerated parents": a generic actor and a generic verb are no topic
                         "nonprofit", "nonprofits", "organization", "organizations", "group", "groups", "local", "area",
                         "community", "provides", "provide", "providing", "provided", "offers", "offer", "offering", "offered",
                         "gives", "give", "giving", "helps", "helping", "helped", "brings", "bring", "bringing", "hosts",
                         "hosting", "hosted", "holds", "hold", "holding", "gets", "getting", "makes", "making", "takes", "taking",
                         "shares", "sharing", "talks", "announces", "announced", "launches", "launched", "receives", "received",
                         "plans", "planned"}


def _topic_phrases(text: str) -> set[str]:
    words = re.findall(r"[a-z][a-z'-]{3,}", (text or "").lower())
    words = [w.removesuffix("'s").removesuffix("’s") for w in words]
    return {f"{a} {b}" for a, b in zip(words, words[1:])
            if a not in _GENERIC_PHRASE_WORDS and b not in _GENERIC_PHRASE_WORDS}


# Dec 11, render 762: the City of Fort Worth's YouTube Short "The Future of Fort Worth is Bright! | 2026 State of the City
# Address", a highlight reel of the mayor's Dec 10 speech, was drafted as a link post the day after "Fort Worth Mayor Mattie Parker
# will deliver her last state of the city speech" went out: "of the" is too short to be a topic word and "city" is a generic one,
# so the address's own name never made a topic phrase. A place's annual address is one event: the same address of the same place
# within two days is that story again, however the title words it
_ANNUAL_ADDRESS_RE = re.compile(r"\bstate of (?:the |our )?(city|county|district|schools?|town|region)\b", re.I)


def same_annual_address(text: str, posted_title: str) -> bool:
    """Both titles name the same kind of annual address ("State of the City") and a place in common ("Fort Worth")."""
    a, b = _ANNUAL_ADDRESS_RE.search(text or ""), _ANNUAL_ADDRESS_RE.search(posted_title or "")
    if not a or not b or a.group(1).lower().rstrip("s") != b.group(1).lower().rstrip("s"):
        return False
    low_a, low_b = (text or "").lower(), (posted_title or "").lower()
    return any(re.search(rf"\b{re.escape(p)}\b", low_a) and re.search(rf"\b{re.escape(p)}\b", low_b)
               for p in _TARRANT_PLACES + _NON_TARRANT_PLACES)


# Dec 21, render 1110: the City of Fort Worth's YouTube upload "Fort Worth Forward - 311 Call Center FINAL" (no description, one
# view, put up a minute before "State of the City 2026", eleven days after the mayor's address) was drafted as a link post: its
# title is its editing file's name, a series name and a department, and reports nothing. An official channel's video whose title
# ends on an editing tag (FINAL, EXPORT, MASTER, _final_v2, .mp4) is an upload of a file, not a headline. A title that only
# opens on "FINAL:" (a score) or says "the Final Four" stays
_FILE_NAME_TITLE_RE = re.compile(r"(?:\s|[_-])(?:FINAL|EXPORT|MASTER|RENDER|DRAFT)(?:[ _-]?(?:[vV]?\d+|CUT|EDIT))?\s*$|"
                                 r"[_-](?i:final|export|master|draft)(?:[_-]?(?i:v)?\d+)?\s*$|"
                                 r"[ _-][vV]\d+(?:\.\d+)?\s*$|\.(?i:mp4|mov|m4v|avi|wmv)\s*$")


def file_name_title(title: str) -> bool:
    """'Fort Worth Forward - 311 Call Center FINAL': a video titled with its editing file's name (render 1110)."""
    return bool(_FILE_NAME_TITLE_RE.search(title or ""))


# Dec 21, render 1111: WFAA's YouTube Short "You may have seen the commercials. Casa Manana in Fort Worth is performing "A
# Christmas Carol: A…" ("And there's one performer who stuck out to us."; its thumbnail asks "Is this Matt Howerton's
# doppelgänger?", a WFAA reporter beside a Casa Mañana actor) was drafted as a link post: a station's joke about its own people
# is no news. A video that talks about the station itself ("stuck out to us", "our own reporter") or a look-alike is a novelty
# short. A department mourning "one of our own" is news and stays
_STATION_NOVELTY_RE = re.compile(r"\b(?:stuck out to us|caught our eyes?|we had to share|we couldn['’]t resist|"
                                 r"our (?:very )?own (?:anchors?|reporters?|meteorologists?|photographers?|producers?|crew)|"
                                 r"doppelg[aä]ngers?|look-?alikes?)\b", re.I)


def station_novelty_video(title: str, summary: str = "") -> bool:
    """A station's short about itself or a look-alike ("Is this Matt Howerton's doppelgänger?"), render 1111."""
    return bool(_STATION_NOVELTY_RE.search(f"{title or ''} {(summary or '')[:400]}"))


# Dec 25, render 1263: CBS Texas's video "North Texas Santa spreads holiday cheer after lifesaving transplant" ("Two years ago,
# Ray Lewis received the gift of life when his son donated a kidney to him.") was drafted as a link post. A feature that names no
# place nearer than "North Texas" may be anyone's, from Denton to Waxahachie, and a video goes out only as a link, so only one
# that is clearly Fort Worth's is shared. A feature naming a DFW city or a venue stays, and a forecast, a crash, a storm or an
# arrest is regional news, not a feature
_REGION_ONLY_RE = re.compile(r"\b(?:north texas|north texans?|dfw|d-fw|dallas[- ]fort worth|the metroplex|metroplex)\b", re.I)
_REGION_VENUES = ("dfw airport", "dfw international", "at&t stadium", "globe life", "six flags", "dickies arena", "stockyards",
                  "texas motor speedway", "tcu", "texas live", "sundance square", "panther island", "alliance")
_FEATURE_BEATS = ("community", "culture", "food", "events")


def region_only_feature_video(title: str, summary: str = "", category: str = "") -> bool:
    """A feature (community, culture, food, events) that names 'North Texas' or 'DFW' and no city, county or venue in it."""
    if category not in _FEATURE_BEATS:
        return False
    text = f"{title or ''} {(summary or '')[:400]}"
    if not _REGION_ONLY_RE.search(text):
        return False
    low = re.sub(r"dallas[- ]fort worth", " ", text.lower())
    return not any(p in low for p in _TARRANT_PLACES + _NON_TARRANT_PLACES + DALLAS_NEIGHBORHOODS + _REGION_VENUES)


# Dec 31, render 1476: CBS Texas's YouTube "North Texas law enforcement prepares to increase patrols as revelers ring in the new
# year" was drafted as a link post for 6:52. Its title names only the region, and its description is one city's plan ("A map
# provided by DPD shows that most, if not all, roads leading downtown will close on Thursday in preparation for fireworks"):
# Dallas's, whose own announcements (WFAA's and CBS's "Dallas police announce New Year's Eve ...") were dropped as another
# city's government. A video is shared as a link, and only clear Fort Worth news is: a video titled for North Texas whose
# description is another Metroplex city's police or fire department (DPD, Dallas PD, Dallas Fire-Rescue, Plano police) and
# names none of our places is that city's news. A forecast or a game is the region's, whatever city the description names
_OTHER_CITY_AGENCY_RE = re.compile(
    r"\b(?:(?P<abbr>DPD|DFR)|(?P<city>" + "|".join(r"\s+".join(map(re.escape, p.split())) for p in _NON_TARRANT_PLACES) +
    r")(?:['’]s)?\s+(?:PD|police(?:\s+department)?|fire(?:[- ]rescue|\s+department)?|officers|firefighters)|"
    r"(?P<down>downtown\s+dallas))\b", re.I)
_OUR_AGENCY_RE = re.compile(r"\bFW(?:PD|FD)\b|\bTCSO\b")


def region_video_of_another_city(title: str, summary: str = "", category: str = "") -> str:
    """The Metroplex city a North Texas-titled video is about when its description is that city's police or fire department
    ('A map provided by DPD shows that most, if not all, roads leading downtown will close') and names none of our places; ''
    otherwise. A title that names a place, or a forecast or a game, is not this (render 1476)."""
    if category in ("weather", "sports"):
        return ""
    t = title or ""
    if not _REGION_ONLY_RE.search(t):
        return ""
    low_t = re.sub(r"dallas[- ]fort worth", " ", t.lower())
    if any(p in low_t for p in _TARRANT_PLACES + _NON_TARRANT_PLACES + DALLAS_NEIGHBORHOODS + _REGION_VENUES):
        return ""
    s = (summary or "")[:500]
    low_s = re.sub(r"dallas[- ]fort worth", " ", s.lower())
    if any(p in low_s for p in _TARRANT_PLACES) or _OUR_AGENCY_RE.search(s):
        return ""
    m = _OTHER_CITY_AGENCY_RE.search(s)
    if not m:
        return ""
    if m.group("abbr") or m.group("down"):
        return "Dallas"
    return " ".join(w.capitalize() for w in m.group("city").split())


def same_topic_phrase(text: str, posted_title: str) -> bool:
    """A video whose title shares a two-word topic phrase ("pursuit policy") with a story posted in the last two days, or
    names the same place's annual address ("State of the City") as that story (render 762)."""
    return bool(_topic_phrases(text) & _topic_phrases(posted_title)) or same_annual_address(text, posted_title)


# Dec 20, render 1059: CBS Texas's YouTube "Democratic State Rep. Ramon Romero Jr. is one of the leaders of a new caucus in North
# Texas" was drafted as a link share 90 minutes after CBS News Texas's "Behind the new "ONE DFW" Legislative Caucus working across
# the aisle for North Texas" went out: the channel cuts its titles mid-sentence and the description goes on ("that pledges to
# work across the aisle in the upcoming legislative session"), so the title alone shared no topic phrase with the post. A
# description that opens in lower case finishes the title's sentence, and the video twin check reads the whole sentence
_SENTENCE_END_RE = re.compile(r"(.+?[.!?])(?=\s|$)", re.S)


def title_sentence(title: str, summary: str) -> str:
    """A video's title, with the rest of its sentence when the description goes on from it in lower case ("... a new caucus in
    North Texas" + "that pledges to work across the aisle ..."). Any other description is not the title's sentence."""
    t, s = (title or "").strip(), (summary or "").strip()
    if not t or not s[:1].islower() or t[-1:] in ".!?":
        return t
    m = _SENTENCE_END_RE.match(s)
    return f"{t} {(m.group(1) if m else s)[:240]}"


# Dec 21, render 1114: WFAA's YouTube "Na'Colby Roland - South Grand Prairie High School" (no description; the thumbnail a
# student in the studio under a sponsor's logo) was drafted as a link post: a series segment (an athlete or student of the
# week) titled only with who and where says nothing happened, and the page cannot show the clip
_NAME_WORD = r"(?:[A-Z][a-z]*(?:['’][A-Z]?[a-z]+)?|[A-Z]\.|Mc[A-Z][a-z]+|O['’][A-Z][a-z]+)(?:-[A-Z][a-z]+)?"
_SCHOOL_TAIL = (r"(?:High School|HS|H\.S\.|Middle School|Junior High|Elementary(?: School)?|Academy|Preparatory|Prep|"
                r"Collegiate|ISD|Early College High School)")
_NAME_AND_SCHOOL_RE = re.compile(rf"^\s*{_NAME_WORD}(?:\s+{_NAME_WORD}){{1,3}}(?:,?\s+(?:Jr\.?|Sr\.?|II|III|IV))?\s*"
                                 rf"[-–—|:,]\s*(?:[A-Z][\w.'’&-]*\s+){{0,5}}{_SCHOOL_TAIL}\s*$")


def name_and_school_title(title: str) -> bool:
    """'Na'Colby Roland - South Grand Prairie High School': a segment titled only with a student's name and school (render 1114)."""
    return bool(_NAME_AND_SCHOOL_RE.search(title or ""))


def highlight_reel(title: str) -> bool:
    """'George Pickens' Best Plays from 102-yard game | Week 11 Highlights': a team channel's highlight reel is a link
    to a clip, not Fort Worth news, and the sports cap carried two of them to the next morning (Nov 22)."""
    return bool(_HIGHLIGHT_REEL_RE.search(title or ""))


def routine_presser(title: str) -> bool:
    """'Jerry Jones: Postgame #TENvsDAL', 'Dak Prescott: Postgame Week 11': a team channel's press conference after a game
    the page has already reported is not news, and a cap would carry it to the next morning (Nov 22). A police chief's
    press conference about a shooting is news: only a sports presser is routine."""
    t = title or ""
    if _GAME_PRESSER_RE.search(t):
        return True
    if not _PRESSER_RE.search(t):
        return False
    from .images.subject import TEAM_WORDS, _PLAIN_TEAM_WORDS, _SPORTS_CUE_RE
    low = f" {_PRESSER_RE.sub(' ', t).lower()} "            # "press conference" is not a sports "conference"
    return bool(_SPORTS_CUE_RE.search(low)) or any(f" {w} " in low for w in TEAM_WORDS if w not in _PLAIN_TEAM_WORDS)


_SCENARIO_RE = re.compile(r"\b(?:scenarios?|what needs to happen|how [\w .'&-]{1,30} can (?:reach|make|join|clinch|get|win)|path to|"
                          # Dec 26, render 1328: ESPN's "Iowa OL Pieper, a projected 1st-round pick, DB Lutmer to return next
                          # season" was dropped as a what-if piece. "A projected first-round pick" describes a player, and a TCU
                          # player's return or draft declaration is news; "projected to land No. 18 pick" is still a projection
                          r"playoff picture|bowl projections?|projected(?![ -]+(?:(?:first|1st|second|2nd|third|3rd|fourth|4th|"
                          r"fifth|5th|sixth|6th|seventh|7th|early|late|mid)[- ]+round(?:ers?)?|(?:top|no\.?)[- ]?\d+(?:\s+overall)?"
                          r"\s+(?:picks?|selections?)|(?:lottery|first[- ]overall)\s+picks?)\b)|projections?|bracketology|"
                          r"mock draft)\b|"
                          # Nov 24, ESPN: "To stay alive in NFC East, Cowboys need first back-to-back wins in a year"
                          r"^to (?:stay alive|stay in|keep pace|keep up|make the playoffs|reach the playoffs|win the|clinch|catch)\b|"
                          r"\bneeds? (?:first|to win|to beat|to string|a win|wins|help|a run|a miracle)\b|"
                          # Nov 27, render 298: the Cowboys channel's "Predicting the Cowboys' Tough Final Stretch | Special Edition"
                          r"\bpredict(?:ing|ions?)\b|\bremaining schedule\b|\bschedule breakdown\b|"
                          # Nov 27, render 300: CBS Sports' "2027 NFL Draft: Remaining games that will determine the draft order"
                          r"\bremaining games\b|\bdraft order\b|\bdraft position\b|"
                          # Dec 3, render 484: CBS Sports' "Who has the edge in Texas vs. Georgia? Position-by-position breakdown for
                          # SEC Championship Game", whose caption opened "The tale of the tape for this heavyweight title bout"
                          r"\bwho has the edge\b|\bposition[- ]by[- ]position\b|\btale of the tape\b|"
                          r"\bkeys to (?:the game|victory|a win|winning|beating)\b", re.I)


_OTHER_METRO_TEAM_RE = re.compile(r"\b(?:rockets|spurs|astros|texans|dynamo|houston dash|austin fc|san antonio fc)\b", re.I)
# Nov 29, render 364: ESPN's "Lakers taught important playoff lesson by Spurs: Co-stars matter" read "Co-stars" as the Stars
_DFW_TEAM_RE = re.compile(r"(?<![\w-])(?:cowboys|mavericks|mavs|rangers|stars|fc dallas|wings|tcu|horned frogs|frogs|smu|mustangs|unt|"
                          r"mean green|uta|baylor|texas tech|longhorns|aggies|dallas)\b", re.I)


def other_metro_team(title: str) -> bool:
    """'How a season without their admiral showed the Rockets what they were missing': another metro's team feature is
    that city's sports news (Nov 23, ESPN). A game against a DFW team stays."""
    return bool(_OTHER_METRO_TEAM_RE.search(title or "")) and not _DFW_TEAM_RE.search(title or "")


# Dec 7, render 621: KVUE's "USWNT returns to Austin's Q2 Stadium ahead of 2027 FIFA Women's World Cup" (an April friendly in
# Austin) passed as Texas sports and was drafted as a sports text card: Texas teams are followed like local news, but a game
# another metro hosts, with none of the teams we follow in it, is that city's sports calendar
def other_metro_game(title: str) -> bool:
    """A sports headline set in another Texas metro ("Austin's Q2 Stadium") that names none of the teams we follow."""
    return other_metro_title(title) and not _DFW_TEAM_RE.search(title or "")


# Nov 29, render 374: CBS Sports' "Joe Milton resisted leaving Cowboys after being signed by Eagles but may have found a home in
# Philly", a feature on the Eagles' quarterback three days after his Thanksgiving comeback: a DFW team named only as a player's
# old team, in a story about the team he plays for now, is that city's sports feature
_FORMER_TEAM_RE = re.compile(r"\b(?:former|ex-|old)\s*(?:dallas\s+)?(?:cowboys?|mavericks?|mavs|rangers?|stars?)\b|"
                             r"\b(?:resisted|resists|after|since|before) leaving (?:the\s+)?(?:dallas\s+)?(?:cowboys|mavericks|mavs|rangers|stars)\b|"
                             r"\bfound a (?:new )?home\b|\bthriving (?:with|in)\b", re.I)
_TRANSACTION_NOW_RE = re.compile(r"\b(?:trades?|traded to|trading|agrees?|agreed|signs|signing|deal|waives?|waived|releases?|released|"
                                 r"cuts?|claims?|claimed|acquires?|acquired)\b", re.I)
_DFW_NAMES = {"cowboys", "mavericks", "rangers", "stars", "wings", "tcu", "smu", "unt", "baylor", "texas tech", "texas", "texas a&m"}


def former_player_elsewhere(title: str) -> bool:
    """A story about where a former DFW player plays now ("... may have found a home in Philly"), not a move the DFW team made."""
    t = title or ""
    if not _FORMER_TEAM_RE.search(t) or _TRANSACTION_NOW_RE.search(t):
        return False
    return bool(_named_teams(t) - _DFW_NAMES)


# Nov 27, render 299: NBC 5 carried AP's automated "Dallas Mavericks visit Phoenix Suns Friday in NBA Cup group stage" ("BOTTOM
# LINE: The Dallas Mavericks travel to play the Dallas Mavericks ...", records against winning teams): a stats sheet, not news
_AUTO_PREVIEW_RE = re.compile(r"\bBOTTOM LINE:|\bLAST TIME OUT:|\bTOP PERFORMERS:|\bINJURIES:|"
                              r"\bLINE:\s*[^;]{2,60}?[+-]\d{3}\b|\bover/under is\b", re.I)


def automated_preview(summary: str) -> bool:
    return bool(_AUTO_PREVIEW_RE.search(summary or ""))


def hypothetical_sports(title: str) -> bool:
    """'SEC Championship Game scenarios: How Texas can join Georgia in Atlanta': what might happen is not news, and the
    sports cap carried it into the next morning (Nov 23, KXAN)."""
    return bool(_SCENARIO_RE.search(title or ""))


# Dec 10, render 728: ESPN's "Is Cowboys' defense worse since Pettine replaced Parker as playcaller?" (FRISCO dateline, "Whatever
# Dallas Cowboys coach Brian Schottenheimer thought would change ... it hasn't happened") was drafted as a sports text card: the
# beat writer's analysis, as "To stay alive in NFC East, Cowboys need first back-to-back wins" was on Nov 24. A sports headline
# that ends by asking a yes-or-no question ("Is ...?", "... but is the defense ready for the Eagles?", "Hot seat rankings: Is
# Mike McCarthy's job really safe?") puts the writer's question to the reader: analysis, picks or a column, not news. A
# question that asks who or what ("Who is Jason Eck?") can explain real news, and news outside sports keeps its question
# ("Northwest ISD's English learner population grew 154% in 5 years. Can schools keep up?")
_YES_NO_AUX = (r"(?:is|are|was|were|has|have|had|can|could|should|would|will|do|does|did|isn['’]t|aren['’]t|wasn['’]t|won['’]t|"
               r"can['’]t|couldn['’]t|shouldn['’]t|wouldn['’]t|didn['’]t|doesn['’]t|don['’]t)")
_SPORTS_QUESTION_RE = re.compile(r"(?:^|[:;,.!?—–]\s*(?:but\s+|and\s+|or\s+|so\s+)?|\bbut\s+)" + _YES_NO_AUX + r"\s+[^?]{3,140}\?$",
                                 re.I)


def sports_question_column(title: str) -> bool:
    """A sports headline that ends by asking a yes-or-no question: the writer's analysis, picks or column, not news."""
    t = re.sub(r"^[^\w'‘“\"]+", "", (title or "").strip())          # a leading emoji ("🤔 What's the matter with Kentucky? ...")
    t = t.rstrip(" '\"’”")
    return t.endswith("?") and bool(_SPORTS_QUESTION_RE.search(t))


# Dec 10, render 733: NBC 5's (the AP's) "Cowboys can't seem to fix their defense as another season slips away" ("Dallas
# revamped the defense, changed play-calling and added new starters. The results still are not there ...") was drafted as a
# sports text card: the writer's diagnosis of a season, as ESPN's question about the same defense was that afternoon (render
# 728). A sports headline that says a team "can't seem to" do something, or watches the season slip away, is analysis; the
# game, the firing or the injury it reflects on is the post. "Rangers' playoff hopes slip away with 5-3 loss to Astros" is the
# game and stays
_SPORTS_DIAGNOSIS_RE = re.compile(r"\b(?:can['’]t|cannot|can not|couldn['’]t) seem to\b|"
                                  r"\bas (?:another|the|their|its|a|this) (?:[\w'’-]+ )?season (?:slips|is slipping|slipped) away\b",
                                  re.I)


def sports_diagnosis_column(title: str) -> bool:
    """'Cowboys can't seem to fix their defense as another season slips away': the writer's diagnosis of a season."""
    return bool(_SPORTS_DIAGNOSIS_RE.search(title or ""))


# Dec 20, render 1057: CBS Sports' "What's next for Texas Tech after heartbreaking loss? QB pursuit, defensive upgrades headline
# offseason needs" was drafted as a Texas sports text card whose caption told the 35-33 loss "with some questionable
# decision-making" and the team's "next tier of Playoff contenders": the writer's look ahead at a team's future, as ESPN's "CFP
# first round: What's next for each eliminated team?" and CBS's "What's next for Indiana after devastating CFP loss to BYU?"
# were. A sports headline that opens by asking what's next for a team or player (alone or after a round's label), or names
# its offseason needs, questions or priorities, is analysis; the loss, the hire or the injury itself is the post. "Ajay
# Mitchell suffers season-ending knee injury: What's next for Thunder ..." leads with the injury, and "Ravens place top
# offseason acquisition Hendrickson on IR" is a move
_SPORTS_OUTLOOK_RE = re.compile(
    r"^\W*what['’]s next for\b|"
    r"^[^:?|]{0,60}\b(?:first|second|opening|wild[- ]card|divisional|conference|quarterfinal|semifinal|championship) round\s*:\s*"
    r"what['’]s next for\b|"
    r"\boffseason (?:needs|questions|priorities|outlook|to-?do list|checklist|storylines|wish ?list|blueprint|primer)\b|"
    r"\bbiggest (?:offseason )?(?:needs|questions)\b|\bneeds? (?:this|entering|heading into) (?:the )?offseason\b", re.I)


def sports_outlook_column(title: str) -> bool:
    """'What's next for Texas Tech after heartbreaking loss? QB pursuit, defensive upgrades headline offseason needs': the
    writer's look ahead at a team's future, not news."""
    return bool(_SPORTS_OUTLOOK_RE.search((title or "").strip()))


# Dec 16, render 921: KXAN's "Texas embraces fresh start after grueling SEC stretch ahead of College Football Playoff" (an
# Austin team's mood between games) was drafted as a sports text card captioned with its lead: "After nine consecutive games
# against Southeastern Conference opponents, perhaps the most valuable thing Texas gained heading into the College Football
# Playoff was a weekend without football." A lead that hedges a superlative about a thing, a change or a moment ("perhaps the
# most valuable thing ... was", "arguably the best moment of the night was") is the writer's take, and the piece has no news
# in it. A hedge about a person or a game ("maybe the best pitcher in baseball, signed ...") is not this, nor a hedge after
# the lead sentence, and a game result in the headline keeps the story
_MUSING_LEDE_RE = re.compile(
    r"\b(?:perhaps|arguably|maybe|possibly)\s+(?:even\s+)?the\s+(?:single\s+)?"
    r"(?:most|biggest|best|greatest|only|largest|clearest|strangest|toughest|hardest)\s+(?:[\w’'-]+\s+){0,3}?"
    r"(?:thing|part|change|moment|question|storyline|takeaway|lesson|development|sign|difference|surprise|concern|reason|"
    r"factor|challenge|benefit|improvement|issue|problem|revelation|silver lining)s?\b[^.!?]{0,120}?"
    r"\b(?:was|is|will be|has been|might be|may be|could be)\b", re.I)


def sports_musing_lede(summary: str) -> bool:
    """A lead sentence that hedges a superlative ('perhaps the most valuable thing Texas gained ... was'): a column's take."""
    first = re.split(r"(?<=[.!?])\s+(?=[\"“‘'A-Z])", (summary or "").strip(), maxsplit=1)[0]
    return bool(_MUSING_LEDE_RE.search(first))


# Dec 10, render 733: NBC 5's "Grapevine's Mckenna Grace outgrows playing the younger version of other actors" was the AP's
# interview with the actress ("now, she tells the AP what it took to step into her own stardom"), localized by her hometown in
# the headline, and was drafted as a sports text card. A celebrity's interview about a career is an entertainment feature,
# not Fort Worth news. News that quotes what someone told the AP ("the police chief told The Associated Press") is not on an
# entertainment page and stays
_AP_INTERVIEW_RE = re.compile(r"\b(?:tells?|told|telling|says to|said to)\s+(?:the AP|The Associated Press)\b|"
                              r"\bin an? (?:recent |exclusive )?interview with (?:the AP|The Associated Press)\b", re.I)
_ENTERTAINMENT_RE = re.compile(r"/(?:entertainment|movies?|music|tv|television|celebrit(?:y|ies))(?:-news)?/|"
                               r"\b(?:actor|actress|acting career|stardom|starring|film|movie|album|singer|songwriter|rapper|"
                               r"Hollywood|Broadway|sitcom)\b", re.I)


def entertainment_interview(title: str, summary: str = "", url: str = "") -> bool:
    """An entertainer's interview with the AP about a career: an entertainment feature, not news."""
    lead = (summary or "")[:400]
    return bool(_AP_INTERVIEW_RE.search(lead)) and bool(_ENTERTAINMENT_RE.search(f"{url or ''} {title or ''} {lead}"))


# Dec 6, render 597: the Fort Worth Report's "Five noteworthy events through a Tarrant County lens" (the Report's look back at
# its 2026: the Buddhist monks' Walk for Peace, the 250th ...) was drafted for 4:50 with a firefighter before a 9/11 victims'
# quilt and a caption that said "The Fort Worth Report was there to cover them with stories and visuals": an outlet's look back
# at its year retells stories already told, and its picture is one of several of them. December brings many of these
# Dec 29, render 1448: the City of Arlington's YouTube upload "City of Arlington's Top Videos of 2026" waited on the day's
# video shares as Arlington community news: the year's top videos are the channel's look back, as its top stories or photos are
_YEAR_LOOKBACK_TITLE_RE = re.compile(
    r"\byear in (?:review|photos|pictures|videos?)\b|\b20\d\d in (?:review|photos|pictures|images|videos?)\b|"
    r"\b(?:best|top|biggest|most[- ](?:read|watched|viewed)|defining|memorable|notable|noteworthy|unforgettable)\s+(?:local\s+)?"
    r"(?:stories|photos|pictures|images|videos|clips|moments|events|headlines)\s+of\s+(?:the\s+year|20\d\d)\b|"
    r"\blook(?:ing|s)? back (?:at|on) (?:the year|20\d\d)\b", re.I)
# Dec 31, render 1476: Trinity Metro's YouTube "Trinity Metro 2026 Recap" ("What a whirlwind year it's been for Trinity
# Metro!") was drafted as a traffic text card for 7:42: an agency's recap of its year is its look back, as its top videos are,
# and so are its "2026 Rewind" and "2026 Wrapped". A recap of a game, a bowl, a meeting or a night ("Cotton Bowl 2026 recap",
# "Recap of tonight's council meeting") is that event's news, and a lead that only says what a year it was needs a headline
# that names the year or a recap
_YEAR_RECAP_RE = re.compile(
    r"\b20\d\d\s+(?:year[- ]end\s+|year[- ]in[- ]review\s+)?(?:recap|rewind|wrap[- ]?up|wrapped)\b|"
    r"\byear[- ](?:end\s+|in[- ]review\s+)?(?:recap|rewind|wrap[- ]?up)\b|\bend[- ]of[- ](?:the[- ])?year\s+(?:recap|rewind)\b|"
    r"\brecap(?:ping|s)?\s+(?:of\s+)?(?:the\s+year|our\s+year|20\d\d)(?=\s*(?:$|[:|!.,—–-]|(?:at|in|for|with|on)\b))", re.I)
_RECAP_EVENT_RE = re.compile(r"\b(?:vs\.?|v\.|versus|games?|match(?:es|up)?|bowl|week\s+\d+|championships?|playoffs?|"
                             r"semifinals?|finals?|round|meetings?|session|tonight|night)\b", re.I)
_YEAR_EXCLAIM_RE = re.compile(r"\bwhat\s+an?\s+(?:[\w-]+\s+){0,2}?year\s+(?:it['’]s\s+been|it\s+has\s+been|it\s+was|"
                              r"20\d\d\s+(?:has\s+been|was)|we['’]ve\s+had|we\s+had)\b", re.I)
_RECAP_WORD_RE = re.compile(r"\b(?:recap|rewind|wrap[- ]?up|wrapped|highlights|20\d\d)\b", re.I)


def year_recap(title: str, summary: str = "") -> bool:
    """'Trinity Metro 2026 Recap' ('What a whirlwind year it's been for Trinity Metro!'): an outlet's or agency's recap of its
    year is a look back (render 1476). 'Cotton Bowl 2026 recap' and 'Recap of tonight's council meeting' are an event's news."""
    t = title or ""
    if _YEAR_RECAP_RE.search(t) and not _RECAP_EVENT_RE.search(t):
        return True
    return bool(_YEAR_EXCLAIM_RE.search((summary or "")[:200]) and _RECAP_WORD_RE.search(t) and not _RECAP_EVENT_RE.search(t))


_COUNTED_EVENTS_RE = re.compile(
    r"^\W*(?:the\s+)?(?:\d+|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty)\s+"
    r"(?:noteworthy|notable|memorable|biggest|defining|unforgettable|remarkable|historic|top)\s+"
    r"(?:events|moments|stories|photos|pictures|images|videos|headlines)\b", re.I)
_YEAR_SCOPE_RE = re.compile(r"\b(?:this year|throughout (?:the year|20\d\d)|(?:this |the )?past year|over the (?:past|last) (?:year|12 months))\b",
                            re.I)
_COMING_UP_RE = re.compile(r"\b(?:this weekend|next week|to attend|happening|upcoming|coming up|to see|to catch|tonight)\b", re.I)
# Dec 23, render 1193: CultureMap's "The 10 top Fort Worth arts stories that took center stage in 2026" ("Editor's note: As we
# look back at the most-read arts stories of 2026, we see Fort Worth readers tuned in to everything from larger-than-life LEGO
# sculptures to long-lost literary treasures ...") passed this rule and the writer's year-end roundup (render 1003), which wanted
# the rank right before its noun ("top stories of 2026") or a verb like "defined" right after it, and reached the writer every
# run, whose caption check skipped it each time. A headline that opens on a ranked list of the year's stories and names their
# beat or city between the rank and the noun ("top Fort Worth arts stories", "biggest North Texas sports moments") is the same
# look back, and so is a lead that looks back at the year's most-read or top stories. A list of what is to come is not
# Dec 31, render 1483: CultureMap's "The 15 most delectable dining stories Fort Worth savored in 2026" passed this rule, which
# knew a rank word ("top", "best", "most-read") before the year's stories but not a counted superlative, and reached the
# writer, whose caption check skipped it: "The 15 most delectable", "10 most memorable" rank the year's stories too. "The 10
# most anticipated events of 2027" looks ahead and is not
_YEAR_LIST_COUNT = r"\d{1,2}|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|twenty-five|fifty"
_RANKED_YEAR_LIST_RE = re.compile(
    rf"^\W*(?:the\s+)?(?:(?:(?:{_YEAR_LIST_COUNT})\s+)?"
    r"(?:top|best|biggest|most[- ](?:read|popular|viewed)|defining|memorable|notable|noteworthy|unforgettable)|"
    rf"(?:{_YEAR_LIST_COUNT})\s+most[\s-]+(?!(?:anticipated|awaited|expected|likely|wanted)\b)[a-z]+(?:-[a-z]+){{0,2}})\s+"
    r"(?:\d{1,2}\s+)?(?:[\w'’&.-]+\s+){0,4}?(?:stories|photos|pictures|images|videos|moments|events|headlines)\b"
    r"[^.:;!?]{0,60}?\b(?:of|in|from|during)\s+(?:the\s+year\b|20\d\d\b)", re.I)
_FORWARD_LIST_RE = re.compile(r"\b(?:to watch|to expect|ahead|upcoming|coming|next year|preview|predictions?|will)\b", re.I)
_LOOKBACK_LEAD_RE = re.compile(
    r"\blook(?:ing|s|ed)?\s+back\s+(?:at|on)\s+(?:the\s+|our\s+)?(?:\d{1,2}\s+)?"
    r"(?:top|best|biggest|most[- ](?:read|popular|viewed)|defining|memorable|notable|noteworthy)\s+"
    r"(?:[\w'’&.-]+\s+){0,3}?(?:stories|photos|pictures|images|moments|events|headlines)\s+(?:of|in|from)\s+(?:the\s+year|20\d\d)\b",
    re.I)
# Dec 24, render 1231: CultureMap's "Taylor Sheridan & Ella Langley lead Fort Worth's 2026 entertainment stories" ("Editor's
# note: Fort Worth had a starring role in 2026 ... guides to Mayfest, Main St. Arts Festival, and the Stock Show & Rodeo helped
# readers plan their fun") passed this rule, which wanted a rank word before the noun or a lead that looks back, and was
# drafted for 11:56 as a sports text card. A headline that names the year's stories ("Fort Worth's 2026 entertainment
# stories", "the year's biggest stories", "2026's top headlines") is the same look back. A list of what is to come is not,
# nor is a series or an event named "<year> Stories of ...", nor "2026 awards for stories on housing", whose stories are
# the awards' subject, nor "last year's stories of survival", nor "official says 2026 budget stories were overblown": the
# year's stories end the headline or lead into where they are from or what they did ("in Tarrant County", "that
# defined"); "headlines" counts only after a rank word, since "Swift's 2026 tour headlines AT&T Stadium" is a verb
_YEAR_STORIES_RE = re.compile(
    r"\b(?:20\d\d(?:['’]s)?|(?:the|this)\s+year['’]s)\s+"
    r"(?:(?!(?:for|of|on|about|in|with|from|to|and|by|at)\b)[\w&'’.-]+\s+){0,2}?"
    r"(?:stories\b(?!\s+of\s+(?-i:[A-Z]))|(?:top|biggest|best|most[- ](?:read|popular|viewed))\s+headlines\b)"
    r"(?=\s*(?:$|[:;,.!?—–-]|(?:in|from|of|at|across|around|on|that|we|you)\b))", re.I)
# Dec 27, render 1335: KXAN's "World records broken in Texas during 2026" ("Talk about a New Year's resolution. As 2026 comes
# to a close, here's a look at Guinness World Records made in Texas throughout the year.") passed this rule, which knew the
# year-end words of a headline and a lead that looks back at the year's top stories, and was drafted for 7:56 with a framed
# Guinness certificate for a building in Vancouver. A lead that closes the year ("As 2026 comes to a close", "as the year winds
# down", "as we close out 2026") and offers a look at what the year held ("here's a look at ... throughout the year", "a look
# back at") is the same look back. A look at what is coming ("the new laws that take effect Jan. 1", "what to expect in 2027",
# "New Year's Eve events happening tonight") is not
_YEAR_CLOSE_RE = re.compile(
    r"\b(?:as|with)\s+(?:(?:the|this)\s+year|20\d\d)\s+(?:comes?|came|draws?|drew|winds?|wound|nears?|neared)\s+"
    r"(?:to\s+(?:a\s+)?(?:close|an?\s+end)|down|its\s+(?:close|end))\b|"
    r"\bas\s+we\s+(?:close|wrap|ring)\s+out\s+(?:the\s+year|20\d\d)\b", re.I)
_YEAR_LOOK_RE = re.compile(r"\b(?:a\s+(?:closer\s+|quick\s+|brief\s+)?look\s+(back\s+)?(?:at|on)|"
                           r"(?:look(?:ing|s|ed)?|glance[sd]?)\s+(back)\s+(?:at|on))\b([^.!?]{0,160})", re.I)
_PAST_YEAR_RE = re.compile(r"\b(?:throughout|during|over)\s+(?:the\s+(?:past\s+)?year|20\d\d)\b|\b(?:of|from)\s+(?:the\s+year|20\d\d)\b",
                           re.I)   # the year's whole span: "a closer look at the jobs report ... this year" is the report
_TAKES_EFFECT_RE = re.compile(r"\b(?:tak(?:e|es|ing)|go(?:es|ing)?\s+into|went\s+into)\s+effect\b|\bkick(?:s|ing)?\s+in\b|"
                              r"\bnew\s+laws?\b|\bresolutions?\b", re.I)
# Dec 28, render 1376: The Texas Tribune's "A look at some of The Texas Tribune’s best reads of 2026" ("It was another
# history-making year in Texas. Here’s some of the best stories we reported along the way.") passed this rule, which wanted a
# rank word to open the headline and stories, photos or moments after it, and was drafted for 9:00 with the Tribune's Austin
# skyline and a caption in the Tribune's own voice ("the best stories we reported"). A headline that offers a look at the
# year's best, top or most-read reads, stories, articles or pieces ("A look at some of the Tribune's best reads of 2026", "A
# look back at our top stories of the year") is the same look back, and so is a lead in a year's setting in which an outlet
# offers the best stories it reported. A look at the best places to see the fireworks, the top stories to watch in 2027 and
# a novel named among the best reads of 2026 are not
_YEAR_BEST_LOOK_RE = re.compile(
    r"^\W*(?:a\s+|our\s+)?(?:(?:closer|quick|brief|final)\s+)?(?:look|glance)\s+(?:back\s+)?(?:at|on)\s+"
    r"(?:(?:some|a\s+few|many|\d{1,2}|five|ten)\s+of\s+)?(?:the\s+|our\s+|[^,:;!?]{1,40}?['’]s?\s+)?(?:\d{1,2}\s+)?"
    r"(?:best|top|favorite|favourite|biggest|most[- ](?:read|popular|viewed|shared))\s+(?:[\w'’&.-]+\s+){0,2}?"
    r"(?:reads|stories|articles|pieces|reporting|journalism|photos|moments|headlines)\s+(?:of|in|from)\s+(?:the\s+year\b|20\d\d\b)",
    re.I)
_OWN_BEST_STORIES_RE = re.compile(
    r"\b(?:best|top|favorite|favourite|most[- ](?:read|popular|important))\s+(?:[\w'’-]+\s+){0,2}?"
    r"(?:stories|reads|articles|pieces|reporting|journalism)\s+(?:that\s+)?"
    r"(?:we(?:['’]ve)?|our\s+(?:staff|reporters|newsroom|journalists))\s+(?:have\s+)?"
    r"(?:reported|published|wrote|written|told|produced|ran|run|did|done|covered|brought\s+you)\b", re.I)
_YEAR_WORD_RE = re.compile(r"\b(?:year|20\d\d)\b", re.I)
# Dec 29, render 1423: CultureMap's "Alice Walton, H Mart, and Convention Center top 2026 Fort Worth city news" ("Editor's note:
# Billionaires, buzzy developments, and cost of living all made headlines in Fort Worth in 2026. Readers followed news about
# everything from the long-awaited H Mart in Haltom City to the demolition of the Fort Worth Convention Center arena ...") passed
# this rule, whose headline nouns were the year's stories and headlines, and was drafted for 10:36 with the convention center
# arena. What tops, leads or dominates the year's news ("top 2026 Fort Worth city news", "lead the year's sports stories") is
# the same look back, and so is a lead that tells what readers followed "everything from" in a year's setting. A team that
# tops the 2026 standings, a district that shares 2026 bond news and a list of what is to come are not
_YEAR_NEWS_TOPPED_RE = re.compile(
    r"\b(?:top(?:s|ped)?|lead(?:s)?|led|dominate[sd]?|headline[sd]?)\s+"
    r"(?:(?:the|this)\s+year['’]s\s+|(?:[\w'’.-]+['’]s\s+)?20\d\d(?:['’]s)?\s+)"
    r"(?:[\w&'’.-]+\s+){0,3}?(?:news|stories|headlines)\s*$", re.I)
_READERS_EVERYTHING_RE = re.compile(
    r"\breaders\s+(?:[\w'’-]+\s+){0,2}?(?:followed|tuned\s+in(?:\s+to)?|read|clicked(?:\s+on)?|flocked\s+to|devoured|"
    r"couldn['’]t\s+get\s+enough\s+of|kept\s+up\s+with)\b[^.!?]{0,40}?\beverything\s+from\b", re.I)

# Dec 30, render 1457: The Texas Tribune's "See the stories that mattered the most to Texas Tribune readers in 2026" ("Historic
# elections, immigration crackdown, education politics and cannabis captured the interest of Texas Tribune readers.") passed
# these rules and went to the writer as Texas culture news, retried every two hours for a picture: the stories that mattered
# most to an outlet's readers in a year are its most-read list, and so is a lead that tells what captured its readers' interest
# in a year's setting. Books young readers loved and a library's readers are not an outlet's year
_READERS_MOST_RE = re.compile(
    r"\b(?:stories|articles|reads|reporting|headlines|pieces|coverage)\s+(?:(?:that|which)\s+)?"
    r"(?:mattered|resonated|meant|stood\s+out|connected|landed)\s+(?:the\s+)?most\s+(?:to|with)\s+"
    r"(?:[\w'’.&-]+\s+){0,4}?readers\b", re.I)
_READERS_INTEREST_RE = re.compile(
    r"\b(?:captured|caught|grabbed|held|drew|piqued|commanded)\s+(?:the\s+)?(?:interest|attention|imagination)\s+of\s+"
    r"(?:[\w'’.&-]+\s+){0,4}?readers\b|"
    r"\b(?:captured|caught|grabbed|held|drew|piqued|commanded)\s+(?:[\w'’.&-]+\s+){0,3}?readers['’]\s+"
    r"(?:interest|attention|imagination)\b", re.I)


# Dec 30, render 1469: CultureMap's "Royalty and caviar bump Fort Worth's society scene over the top in 2026" ("Editor's note:
# From glittering black-tie galas and foodie fetes to royal visitors and Hollywood stars, Fort Worth's 2026 social scene
# delivered Instagram accounts full of memorable moments.") passed these rules, whose headline words never name the year's
# stories, and reached the writer every run, whose caption check held it each time. Its address did name them
# ("/news/society/most-popular-stories-2026-galas/"): an address that files a piece as a year's most popular, most read or
# top stories is the outlet's year-end list, as the same words in a headline are. An address for the stories to watch in 2027
# looks ahead and is not
# (Dec 31, render 1483: or with the beat between, "/news/restaurants-bars/most-popular-restaurant-stories-2026/")
_YEAR_LIST_SLUG_RE = re.compile(r"(?:^|[-_])(?:most[-_](?:popular|read|viewed|shared|clicked)|top|best|biggest)[-_]"
                                r"(?:[a-z]+[-_]){0,2}?(?:stories|articles|reads|headlines|posts|news)(?:[-_]|$)")
_SLUG_YEAR_RE = re.compile(r"(?:^|[-_])20\d\d(?:[-_]|$)")


def year_list_address(url: str) -> bool:
    """'https://fortworth.culturemap.com/news/society/most-popular-stories-2026-galas/': an address that names a year's most
    popular or top stories (render 1469). '.../top-stories-to-watch-in-2027/' looks ahead and is not."""
    path = urlsplit(url or "").path.lower()
    slug = next((seg for seg in reversed(path.split("/")) if seg), "")
    if not (_YEAR_LIST_SLUG_RE.search(slug) and _SLUG_YEAR_RE.search(slug)):
        return False
    words = re.sub(r"[-_]+", " ", slug)
    return not (_FORWARD_LIST_RE.search(words) or _COMING_UP_RE.search(words))


def year_close_look(title: str, summary: str = "") -> bool:
    """'As 2026 comes to a close, here's a look at Guinness World Records made in Texas throughout the year': a lead that
    closes the year and looks at what it held is a look back (render 1335). 'As 2026 winds down, here's a look at the new
    laws that take effect Jan. 1' looks ahead and is news."""
    lead = (summary or "")[:400]
    if not _YEAR_CLOSE_RE.search(lead):
        return False
    look = _YEAR_LOOK_RE.search(lead)
    if not look:
        return False
    back, clause = look.group(1) or look.group(2), look.group(3)   # "here's a look at ...", "we look back at ..."
    if _FORWARD_LIST_RE.search(clause) or _COMING_UP_RE.search(clause) or _TAKES_EFFECT_RE.search(clause):
        return False
    return bool(back) or bool(_PAST_YEAR_RE.search(f"{clause} {title or ''}"))   # "a look back at" is the year gone by


def year_lookback(title: str, summary: str = "", url: str = "") -> bool:
    """'Five noteworthy events through a Tarrant County lens', '2026 in photos', 'The top stories of the year': an outlet's look
    back at its year is a retrospective, not news. A counted list ('Five noteworthy events') counts when its lead speaks of the
    year gone by ('throughout 2026', 'this year'); a guide to what is coming ('5 notable events this weekend') and 'Five things
    to know about the bond' do not. 'The 10 top Fort Worth arts stories that took center stage in 2026', a lead that says "as we
    look back at the most-read arts stories of 2026", and the writer's year-end roundups ('Five Stories That Defined Arlington in
    2026') count too, and are dropped before they take a writer's slot (render 1193), as does a headline that names the
    year's stories ('Taylor Sheridan & Ella Langley lead Fort Worth's 2026 entertainment stories', render 1231), and an
    outlet's look at its best reads of the year ('A look at some of The Texas Tribune's best reads of 2026', or a lead that
    offers 'the best stories we reported', render 1376). So does an address that files the piece as the year's most popular
    stories ('.../most-popular-stories-2026-galas/', render 1469)."""
    t = title or ""
    if year_list_address(url):
        return True                         # "Royalty and caviar bump Fort Worth's society scene over the top in 2026" (1469)
    if _YEAR_LOOKBACK_TITLE_RE.search(t):
        return True
    if year_recap(t, summary):
        return True                         # "Trinity Metro 2026 Recap" (render 1476)
    if _RANKED_YEAR_LIST_RE.search(t) and not _COMING_UP_RE.search(t) and not _FORWARD_LIST_RE.search(t):
        return True
    if _YEAR_STORIES_RE.search(t) and not _COMING_UP_RE.search(t) and not _FORWARD_LIST_RE.search(t):
        return True                         # "Fort Worth's 2026 entertainment stories" (render 1231)
    if _LOOKBACK_LEAD_RE.search((summary or "")[:300]):
        return True
    if year_close_look(t, summary):
        return True                         # "As 2026 comes to a close, here's a look at ..." (render 1335)
    if _YEAR_BEST_LOOK_RE.search(t):
        return True                         # "A look at some of The Texas Tribune's best reads of 2026" (render 1376)
    lead = (summary or "")[:300]
    if _OWN_BEST_STORIES_RE.search(lead) and _YEAR_WORD_RE.search(f"{t} {lead}"):
        return True                         # "Here's some of the best stories we reported along the way" (render 1376)
    if _YEAR_NEWS_TOPPED_RE.search(t) and not _COMING_UP_RE.search(t) and not _FORWARD_LIST_RE.search(t):
        return True                         # "Alice Walton, H Mart, and Convention Center top 2026 Fort Worth city news" (1423)
    if _READERS_EVERYTHING_RE.search(lead) and _YEAR_WORD_RE.search(f"{t} {lead}"):
        return True                         # "Readers followed news about everything from the long-awaited H Mart ..." (1423)
    if (_READERS_MOST_RE.search(t) or _READERS_INTEREST_RE.search(lead)) and _YEAR_WORD_RE.search(f"{t} {lead}"):
        return True                         # "See the stories that mattered the most to Texas Tribune readers in 2026" (1457)
    from .writer import year_roundup
    if year_roundup(t):
        return True
    return bool(_COUNTED_EVENTS_RE.search(t) and not _COMING_UP_RE.search(t)
                and _YEAR_SCOPE_RE.search(f"{t} {(summary or '')[:300]}"))


# Dec 7, render 629: the Fort Worth Report's "A look back at the 1994 MLB work stoppage and its impact on Arlington" (a history
# feature: "Flash back to spring 1994, if you will. Grunge music is still playing on the radio ...") was drafted as sports for
# 3:26 with the downtown Fort Worth skyline and a caption that told 1994 in the present tense
_LOOK_BACK_RE = re.compile(r"^\W*(?:a\s+)?(?:look|looking|glance)\s+back\s+(?:at|on|to)\b|^\W*(?:flashback|throwback)\b|"
                           r"^\W*(?:on this day|this day in (?:history|fort worth|texas))\b", re.I)
_RECENT_DAY_RE = re.compile(r"\b(?:today|tonight|yesterday|this (?:week|weekend|morning)|last (?:week|night|weekend)|"
                            r"(?:mon|tues|wednes|thurs|fri|satur|sun)day(?:['’]s)?|storms?|forecast)\b", re.I)


# Dec 28, render 1393: Visit Fort Worth's YouTube "Christmas in Fort Worth: Then and Now | Vintage Holiday Footage" ("Every
# generation has its own Fort Worth Christmas.") was drafted as a culture video share three days after Christmas: a then-and-now
# piece or a reel of vintage or archival footage is a look back wherever it says so, not only when the headline opens on it.
# A place that opens, closes or returns, a death or a first keeps its news
_NOSTALGIA_RE = re.compile(r"\bthen\s*(?:and|&)\s*now\b|\b(?:vintage|archival|archive|old|historic)\s+(?:[\w-]+\s+){0,2}?"
                           r"(?:footage|film reels?|newsreels?|home movies)\b", re.I)


def look_back_feature(title: str) -> bool:
    """'A look back at the 1994 MLB work stoppage ...', 'Looking back on the Astrodome': a headline that opens on a look back
    is a history feature, not news. 'Looking back at Saturday's storms' recaps the week's news and stays (render 629).
    'Christmas in Fort Worth: Then and Now | Vintage Holiday Footage' is one too (render 1393)."""
    t = title or ""
    if _RECENT_DAY_RE.search(t):
        return False
    return bool(_LOOK_BACK_RE.search(t)) or bool(_NOSTALGIA_RE.search(t)) and not _PROMO_NEWS_RE.search(t)


# Dec 16, render 922: CBS Sports's "Texas Tech's wild QB saga: A timeline of how multiple eligibility battles led to chaos ahead
# of CFP" was drafted as a sports text card, its caption opening "A timeline of the lawsuits, roster turnover and bizarre twists
# ...". The news in it (Thomas Castellanos ruled ineligible) went out the day before ("Court ruling could sideline Texas Tech QB
# Thomas Castellanos for CFP game at Miami", render 901); a timeline retells the story so far, and a post cannot carry it.
# A storm's timeline (when the rain arrives) is a forecast and stays
_TIMELINE_RECAP_RE = re.compile(r"(?:^|[:|—–]\s*|\s-\s+)(?:a\s+|the\s+)?(?:full\s+|complete\s+|brief\s+|quick\s+)?"
                                r"timeline(?:\s+of\b|\s*:|\s*$)", re.I)
_TIMELINE_WEATHER_RE = re.compile(r"\b(?:storms?|rain|snow|sleet|ice|icy|freez\w*|cold front|front|weather|tornado\w*|hail|"
                                  r"flood\w*|winds?|forecast|arriv\w*|eclipse)\b", re.I)


def timeline_recap(title: str) -> bool:
    """'Texas Tech's wild QB saga: A timeline of how ...', 'Timeline: How the deal came together', 'The Paxton impeachment:
    the full timeline': the story so far, not news. 'Timeline: When storms arrive in North Texas' is a forecast's timing and
    stays, as do 'Fort Worth sets timeline for City Hall move' and 'Hoover's recovery timeline' (render 922)."""
    t = title or ""
    return bool(_TIMELINE_RECAP_RE.search(t)) and not _TIMELINE_WEATHER_RE.search(t)


# Dec 19, render 1037: WFAA's AP story "A long, strange week for Texas Tech QB Thomas Castellanos leads him to Miami for CFP game"
# ("What a week it was for Texas Tech quarterback Thomas Castellanos. He needed a temporary restraining order to play in the
# College Football Playoff.") was drafted as a sports text card for 4:25 pm after five Castellanos posts that week, the last the
# NCAA's appeal denied (5:26 pm Dec 18): a headline that sums up someone's week ("A long, strange week for ...", "What a week",
# "the week that was", "Castellanos' wild week") retells the story so far, as a timeline does. A week of weather stays, as do
# "Week 15 picks" and "a long list of fixes"
_RECAP_ADJ = (r"long|strange|wild|whirlwind|crazy|chaotic|tumultuous|eventful|bizarre|turbulent|dramatic|weird|surreal|hectic|"
              r"roller-?coaster|emotional|unforgettable|remarkable|incredible|wacky|stressful|head-spinning|dizzying|busy|rough|"
              r"tough|memorable|difficult|trying|nightmare")
_RECAP_ADJS = rf"(?:(?:{_RECAP_ADJ})(?:,?\s+(?:and\s+)?|\s+))+"
_WEEK_RECAP_RE = re.compile(rf"^(?:(?:a|an|one)\s+)?{_RECAP_ADJS}(?:week|month|few days|few weeks)\s+(?:for|of|in|at)\b"
                            rf"|^what an?\s+(?:(?:{_RECAP_ADJ})\s+)?(?:week|month|few days)\b"
                            rf"|\b(?:the\s+)?week that was\b"
                            rf"|[’']s?\s+{_RECAP_ADJS}(?:week|month)\b", re.I)


def week_recap(title: str) -> bool:
    """'A long, strange week for Texas Tech QB Thomas Castellanos leads him to Miami', 'What a week for the Rangers', 'TCU's
    wild week': a recap of someone's week, the story so far, not news. A week of storms stays (render 1037)."""
    t = title or ""
    return bool(_WEEK_RECAP_RE.search(t)) and not _TIMELINE_WEATHER_RE.search(t)


# Dec 11, render 769: MLB.com's "Rangers' first franchise no-hitter earned rookie pitcher a 33% raise on the spot" (the team
# site's Rangers News feed: "On July 30, 1973 -- in the midst of the Rangers' second season -- Bibby tossed the first no-hitter in
# franchise history ...") was drafted as a DFW sports text card for 5:26 pm. Its headline opens on no look back, but its story
# is told from a dated day 53 years ago with nothing of today in it: a history feature, not news
_MONTH_DAY = (r"(?:jan(?:uary|\.)?|feb(?:ruary|\.)?|mar(?:ch|\.)?|apr(?:il|\.)?|may|june?|july?|aug(?:ust|\.)?|"
              r"sept?(?:ember|\.)?|oct(?:ober|\.)?|nov(?:ember|\.)?|dec(?:ember|\.)?)\s+\d{1,2}(?:st|nd|rd|th)?")
_OLD_DAY_RE = re.compile(r"\b" + _MONTH_DAY + r",?\s+((?:1[89]|20)\d\d)\b|(?:^|[.!?]\s+)in\s+(?:the\s+(?:spring|summer|fall|"
                         r"autumn|winter)\s+of\s+)?((?:1[89]|20)\d\d),", re.I)
_YEAR_RE = re.compile(r"\b((?:1[89]|20)\d\d)\b")
_HISTORY_QUOTE_RE = re.compile(r"“[^”]{0,600}”|\"[^\"]{0,600}\"")
_TODAY_HOOK_RE = re.compile(
    r"\b(?:today|tonight|yesterday|tomorrow|this (?:week|weekend|morning|afternoon|evening|month|season|year|spring|summer|"
    r"fall|winter)|last (?:week|night|weekend|month)|next (?:week|month|season|year)|(?:mon|tues|wednes|thurs|fri|satur|sun)"
    r"day(?:['’]s)?|now|will|again|recently|currently|anniversary|(?:years?|decades?) (?:ago|later|after|since)|"
    r"post-?game|pre-?game|died|dies|passed away|death|funeral|obituary|memorial|laid to rest|buried|burial|identified|"
    r"returns? home|reunit(?:e|es|ed|ing)|reunion|honou?r(?:s|ed|ing)?|induct(?:s|ed|ion|ee)|statue|unveil(?:s|ed)?|"
    r"retir(?:e|es|ed|ing)\b[^.]{0,40}?\b(?:number|jersey)|arrest(?:s|ed)?|charged|cold case|police|sheriff)\b", re.I)
# Dec 20, render 1066: KXAN's "What to know about the automatic draft" ("Almost all male U.S. citizens and immigrants who are
# born on or after Dec. 18, 2000, are included in automatic registration ...") was dropped as a history feature: a birth-date
# cutoff, a deadline ("on or before Dec. 31, 2015") or the far end of such a range names who or what a rule covers, not a day
# the story is told from
_CUTOFF_LEAD_RE = re.compile(r"(?:\bborn(?:\s+(?:on|or|before|after|between|since|in|from))*|\bon or (?:before|after)|"
                             r"\bprior to|\bno later than|\b(?:between|from)\s+" + _MONTH_DAY +
                             r",?\s+(?:1[89]|20)\d\d,?\s+(?:and|to|through))\s*$", re.I)


def _story_years(text: str) -> list[int]:
    """The years of the dated days a story is told from ('On July 30, 1973', 'In 1991, ...'), leaving out birth-date cutoffs,
    deadlines and their ranges ('born on or after Dec. 18, 2000', 'on or before Dec. 31, 2015') (render 1066)."""
    years = []
    for m in _OLD_DAY_RE.finditer(text):
        if m.group(1) and _CUTOFF_LEAD_RE.search(text[max(0, m.start() - 60):m.start()]):
            continue
        years.append(int(m.group(1) or m.group(2)))
    return years


def history_feature(title: str, summary: str = "", now: datetime | None = None) -> bool:
    """'Rangers' first franchise no-hitter earned rookie pitcher a 33% raise on the spot' (lead: 'On July 30, 1973 -- ... --
    Bibby tossed the first no-hitter in franchise history'): a story told from a dated day ten or more years ago ('On July 30,
    1973', 'In 1973, ...') with nothing of today in its own words (quotes are the past speaking: no recent year, no day of
    the week, no 'now', 'this season', 'will' or 'again', no postgame, anniversary, death, honor or arrest) is a history
    feature, not news (render 769). A building that reopens, a cold case solved, a streak a team 'has now' kept since 1991,
    a death or a number retired keep their news."""
    t, s = title or "", summary or ""
    year_now = (now or datetime.now()).year
    old = _story_years(f"{t}. {s[:400]}")
    if not old or min(old) > year_now - 10:
        return False
    text = f"{t} {s}"
    if any(int(y) >= year_now - 1 for y in _YEAR_RE.findall(text)):
        return False
    return not _TODAY_HOOK_RE.search(_HISTORY_QUOTE_RE.sub(" ", text))


# Dec 21, render 1132: KXAN's "The 2006 Rose Bowl through the eyes of current Longhorns" (Horns Report: today's players remember
# watching Texas beat USC as children; the summary, "With another impressive campaign under head coach Steve Sarkisian, the
# Longhorns are back in the Rose Bowl.") was drafted as a Texas sports text card for 10:27 pm. The history rule (render 769)
# reads a story's dated day ("On July 30, 1973", "In 1973, ..."), and this headline names its game by its year instead: a
# headline that opens on a game, a season, a team or an event of ten or more years ago ("The 2006 Rose Bowl", "the 1994 strike",
# "2011 Rangers") and tells it as memories (through someone's eyes, remembered, relived, an oral history) is a history feature
# however the outlet ties it to this season. A new finding, a question, or today in the headline (an anniversary, a reunion,
# an honor, a death) keeps it, and so does a year that only names a program ("2018 bond projects finally done")
_OLD_YEAR_SUBJECT_RE = re.compile(r"^\W*(?:the\s+)?((?:19|20)\d\d)(?:-\d\d)?\s+(?:(?-i:[A-Z][\w.'’&-]*)|"
                                  r"(?-i:[a-z][\w'’-]*)(?:\s+(?-i:[a-z][\w'’-]*))?\s*:)", re.I)   # "1994 strike: ..." too
_MEMORY_FRAME_RE = re.compile(r"\b(?:through (?:the|their|his|her|our|my) eyes(?: of)?|remember(?:s|ed|ing)?|memories|"
                              r"recall(?:s|ed|ing)?|reliv(?:e|es|ed|ing)|revisit(?:s|ed|ing)?|look(?:s|ing)? back|"
                              r"oral history|where are they now|as told by|nostalgi[ac]\w*)\b", re.I)


def old_year_memories(title: str, now: datetime | None = None) -> bool:
    """'The 2006 Rose Bowl through the eyes of current Longhorns': a headline that opens on a game, season or event ten or
    more years old, told as memories, with no question, new finding or today in it (render 1132)."""
    t = title or ""
    m = _OLD_YEAR_SUBJECT_RE.search(t)
    if not m or int(m.group(1)) > (now or datetime.now()).year - 10:
        return False
    if "?" in t or _NEW_FINDING_RE.search(t) or not _MEMORY_FRAME_RE.search(t):
        return False
    return not _TODAY_HOOK_RE.search(_HISTORY_QUOTE_RE.sub(" ", t))


# Dec 19, render 1040: MLB.com's "When the great Ted Williams managed Rangers in their inaugural season" (the team site's Rangers
# News feed: "Ted Williams is practically synonymous with baseball in America in the middle of the 20th century. He was a 19-year
# MLB veteran whose Hall of Fame career was interrupted by military service in World War II ...") was drafted as a DFW sports
# text card for 5:21 pm. It names no dated day, so the history rule (render 769) never saw it, but its headline tells a story
# that is over: "When <someone> <did something>" (a statement, not a question) and an old franchise's "inaugural season" (the
# Rangers' was 1972) are history features, not news. Questions ("When is winter break for Fort Worth-area students?"), advice
# ("When the power goes out, ..."), a new study about an old day and a story with today in it (an anniversary, a death, an
# honor) stay
_EPITHET = r"(?:great|legendary|late|young|mighty|iconic)"
_NAME_TOKEN = r"(?-i:[A-Z][\w.'’&-]*|\d[\w.'’-]*)"
_NAME_LINK = rf"\s+(?:{_NAME_TOKEN}|of|the|de|la)"
_PAST_VERB = (r"(?:\w{3,}ed|won|beat|threw|took|came|became|made|ran|led|hit|built|broke|wore|went|got|held|met|sang|fought|"
              r"flew|drove|left|brought|wrote|stood|struck|swept|lost|was|were|had|saw|gave|began|rode|stole|caught|shot|chose)")
_WHEN_THEN_RE = re.compile(rf"^\W*when\s+(?:the\s+(?:{_EPITHET}\s+)?{_NAME_TOKEN}(?:{_NAME_LINK}){{0,4}}|"
                           rf"(?:{_EPITHET}\s+)?{_NAME_TOKEN}(?:{_NAME_LINK}){{1,4}})\s+{_PAST_VERB}\b", re.I)
_OLD_FIRST_SEASON_RE = re.compile(r"(?-i:\b(?:Rangers|Cowboys|Mavericks|Mavs)\b)[^.?!]{0,40}?\binaugural (?:season|year|campaign)\b|"
                                  r"\binaugural (?:season|year|campaign)\b[^.?!]{0,20}?(?-i:\b(?:Rangers|Cowboys|Mavericks|Mavs)\b)",
                                  re.I)
_NEW_FINDING_RE = re.compile(r"\b(?:study|studies|survey|poll|finds|report(?:s|ed)?|according to|announc\w*|lawsuit|sues?|court)\b",
                             re.I)


def then_story(title: str, summary: str = "") -> bool:
    """'When the great Ted Williams managed Rangers in their inaugural season': a headline that tells a finished story ('When
    <someone> <did something>', never a question) or an old franchise's first season is a history feature, not news, unless the
    story has today in it (an anniversary, a death, an honor, a day of the week) or a new finding (render 1040)."""
    t = title or ""
    if "?" in t or _NEW_FINDING_RE.search(t):
        return False
    if not (_WHEN_THEN_RE.search(t) or _OLD_FIRST_SEASON_RE.search(t)):
        return False
    return not _TODAY_HOOK_RE.search(_HISTORY_QUOTE_RE.sub(" ", f"{t} {summary or ''}"))


# Dec 11, render 770: WFAA's YouTube "DFW Weather: Chilly and breezy start to the weekend is ahead" was drafted as a link post
# for 6:41 pm while its own 7-day graphic and the National Weather Service had Friday night at 54 and Saturday at 73-74 and
# sunny (the front comes Saturday night): a forecast headline that promises cold for days forecast warm, or warmth for days
# forecast cold, tells the reader the wrong weather
# Only a plain word for the weather is a claim: 'colder', 'warmer', 'milder', 'coldest morning of the season' and 'warming up'
# compare two days, and a freeze or frost is the night's low, not the day's high.
_COLD_CLAIM_RE = re.compile(r"\b(?:chilly|cold|freez(?:e|es|ing)|frigid|frost(?:y)?|wintry|arctic)\b", re.I)
_WARM_CLAIM_RE = re.compile(r"\b(?:warm(?![\s-]*up\b)|warmth|mild|balmy|spring-?like|summer-?like|toasty)\b", re.I)
_FREEZE_CLAIM_RE = re.compile(r"\b(?:freez(?:e|es|ing)|frost(?:y)?)\b", re.I)
# What keeps a headline from being held to one forecast period: a front (the change, whose hour the periods do not give), part
# of a day (morning, evening), a second clause in time ('before Thursday's storms', 'then cold', '; showers Thursday'), another
# span (the week, next weekend, a holiday, the 7-day), a negation ('not as cold'), a question, and another place ('west of
# DFW', 'the Hill Country').
_FORECAST_HEDGE_RE = re.compile(
    r"\?|;|\bfronts?\b|\b(?:mornings?|evenings?|sunrise|sunset|dawn|daybreak|midday|noon|a\.m\.|p\.m\.)|"
    r"\b(?:but|then|before|after|until|till|behind|later|followed by|ahead of|gives? way|turns?|turning)\b|"
    r"\b(?:next|last|weeks?|weekdays?|mid-?week|holidays?|thanksgiving|christmas|new year'?s?|easter|halloween|"
    r"(?:7|seven|10|ten)[- ]day|extended)\b|"
    r"\b(?:not|no|less|least|without|won'?t|isn'?t|aren'?t|ends?|ending|break|relief|escape|goodbye|bye|farewell)\b|"
    r"\b(?:parts? of|areas? of|outside|(?:north|south)?(?:east|west)?(?:ern)? of|hill country|panhandle|"
    r"(?:central|east|west|south) texas|gulf coast|austin|houston|san antonio)\b", re.I)
_WEEKEND_START_RE = re.compile(r"\b(?:start (?:to|of) the weekend|to start (?:off )?the weekend|weekend start)\b", re.I)
_WEEKEND_RE = re.compile(r"\bweekend\b", re.I)
_TONIGHT_RE = re.compile(r"\b(?:tonight|overnight)\b", re.I)
_TOMORROW_RE = re.compile(r"\btomorrow\b", re.I)
_TODAY_RE = re.compile(r"\b(?:today|this afternoon)\b", re.I)
_WEEKDAY_NIGHT_RE = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)(\s+night)?\b", re.I)
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def forecast_claim(title: str) -> bool:
    """Whether a weather headline makes one plain claim of cold or warmth for one time that a forecast can settle: 'Chilly
    and breezy start to the weekend is ahead', 'Windy and chilly Sunday for North Texas', 'Freeze warning in North Texas
    Tuesday night'; not 'Chilly Monday morning', 'Weekend cold front brings colder temps', 'Sunny, mild weather before
    Thursday storm chances' or 'Not as cold Saturday' (render 770)."""
    t = title or ""
    if bool(_COLD_CLAIM_RE.search(t)) == bool(_WARM_CLAIM_RE.search(t)) or _FORECAST_HEDGE_RE.search(t):
        return False
    weekdays = _WEEKDAY_NIGHT_RE.findall(t)
    return sum(bool(x) for x in (_WEEKEND_RE.search(t), _TONIGHT_RE.search(t), _TOMORROW_RE.search(t), _TODAY_RE.search(t),
                                 weekdays)) == 1 and len(weekdays) <= 1


def forecast_contradiction(title: str, periods: list[dict], now_local: datetime) -> str:
    """Why a forecast headline is wrong by the National Weather Service's periods ('' when it is not, or cannot be told).
    'Chilly and breezy start to the weekend' with Friday night at 54 and Saturday at 74: a cold claim is wrong for a day at
    68 or warmer or a night at 50 or warmer; a warm claim for a day at 50 or colder or a night at 30 or colder. Only a
    headline with one kind of claim and one time ('the start of the weekend', 'the weekend' (both days), 'tonight',
    'tomorrow', 'today', a weekday or its night) is held to the forecast; 'warm today, colder tomorrow', 'cold front
    Saturday', 'chilly Monday morning' and 'mild before Thursday's storms' are not, and a freeze only for a night (render 770)."""
    t = title or ""
    if not forecast_claim(t) or not periods:
        return ""
    cold = bool(_COLD_CLAIM_RE.search(t))
    weekdays = _WEEKDAY_NIGHT_RE.findall(t)
    rows = []
    for p in periods:
        try:
            rows.append((datetime.fromisoformat(str(p.get("startTime"))).astimezone(now_local.tzinfo), bool(p.get("isDaytime")),
                         int(p.get("temperature")), p))
        except (TypeError, ValueError):
            continue
    today = now_local.date()

    def day(d):
        return next((r for r in rows if r[1] and r[0].date() == d), None)

    def night(d):
        return next((r for r in rows if not r[1] and r[0].date() == d), None)

    def coming(weekday: int):
        return today + timedelta(days=(weekday - today.weekday()) % 7)

    if _WEEKEND_START_RE.search(t):
        saturday = coming(5)
        targets, label = [night(saturday - timedelta(days=1)), day(saturday)], "the start of the weekend"
    elif _WEEKEND_RE.search(t):
        saturday = coming(5)
        targets, label = [day(saturday), day(saturday + timedelta(days=1))], "the weekend"
    elif _TONIGHT_RE.search(t):
        targets, label = [night(today)], "tonight"
    elif _TOMORROW_RE.search(t):
        targets, label = [day(today + timedelta(days=1))], "tomorrow"
    elif _TODAY_RE.search(t):
        targets, label = [day(today)], "today"
    else:
        name, at_night = weekdays[0]
        d = coming(_WEEKDAYS.index(name.lower()))
        targets, label = [night(d) if at_night else day(d)], f"{name.title()}{' night' if at_night else ''}"
    if not targets or any(r is None for r in targets) or (_FREEZE_CLAIM_RE.search(t) and any(r[1] for r in targets)):
        return ""
    wrong = (lambda r: r[2] >= (68 if r[1] else 50)) if cold else (lambda r: r[2] <= (50 if r[1] else 30))
    if not all(wrong(r) for r in targets):
        return ""
    shown = " and ".join(f"{r[3].get('name')} at {r[2]}°F ({r[3].get('shortForecast')})" for r in targets)
    return f"the headline says {'cold' if cold else 'warm'} for {label}, but the National Weather Service has {shown}"


# Dec 20, render 1061: CBS Sports' "Two of the worst coaching blunders in CFP history? Texas Tech, Tennessee have entered the
# conversation" reached the writer as Texas sports news, held only because its feed gave no summary yet: its link says what it is,
# ".../college-football-playoff-overreactions-texas-tech-tennessee-coaching/", the outlet's weekly overreactions column. An outlet's
# own name for a roundup column in the last part of the link counts as it would in the headline
_COLUMN_ROUNDUP_SLUG_RE = re.compile(r"(?:^|-)(?:overreactions|winners-and-losers|takeaways|what-we-learned|things-we-learned|"
                                     r"instant-analysis|hot-takes?|mailbag|studs-and-duds|stock-up-stock-down|observations-from)(?:-|$)",
                                     re.I)


def roundup_column_link(url: str) -> bool:
    """The outlet's link names a roundup column the headline does not name
    ('.../college-football-playoff-overreactions-texas-tech-tennessee-coaching/', render 1061)."""
    slug = urlsplit(url or "").path.rstrip("/").rsplit("/", 1)[-1]
    return bool(_COLUMN_ROUNDUP_SLUG_RE.search(slug))


# Dec 31, render 1478: CBS News Texas's "Notre Dame and Iowa fans share special team bonds" ("For two families traveling to
# support the Fighting Irish and Hawkeyes, Friday's College Football Playoff matchup means much more than what's happening on the
# field.") was dropped as "a roundup column (winners and losers, takeaways)": the roundup rule carries the fans' feelings
# pattern of render 328 (Cowboys superfans sharing their frustration), and the report named the wrong kind of piece. Fans sharing
# or sounding off is a fan feature, and the drop says so
_FANS_FEELINGS_RE = re.compile(r"\b(?:super ?)?fans (?:reacts?|share|sound off|vent|voice|air|express|weigh in|speak out|unload|"
                               r"lament)\b", re.I)


def fans_feelings(title: str) -> bool:
    """'Notre Dame and Iowa fans share special team bonds', 'Dallas Cowboys superfans share their frustration and angst',
    'Rangers fans sound off on the offseason': fans' feelings, a fan feature (renders 328, 1478)."""
    return bool(_FANS_FEELINGS_RE.search(title or ""))


def roundup_column(title: str, url: str = "") -> bool:
    """'NFL Week 11 winners and losers: Cowboys offense makes history ...', '3 takeaways from ...': a writer's verdict on
    games the page has already reported, not news (Nov 22, CBS Sports), in the headline or, when given, the link's own words."""
    return bool(_COLUMN_ROUNDUP_RE.search(title or "")) or events_listing(title) or (bool(url) and roundup_column_link(url))


# Dec 30, render 1471: the City of Arlington's "Free & Fun Events in Arlington: December 31, 2026 - January 6, 2027" and its
# YouTube edition "Free & Fun in Arlington | December 31, 2026 - January 6, 2027" were kept as Arlington community news once the
# obituary check stopped reading the week as life dates: the listings rule (render 692) knew "December 10 - 16", not a week
# that runs into the new year with both years written, nor the video's bar. A week's list of free events, on the city's site or
# its channel, is a listings page whatever separates its name from its dates; one event on one date ("Fort Worth announces
# events for MLK Day: Jan. 19") is not a list
_LISTING_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_EVENTS_LISTING_RE = re.compile(r"\b(?:events|things to do|free (?:&|and) fun)\b[^:|]{0,40}[:|]\s*" + _LISTING_MONTH +
                                r"\s+\d{1,2}(?:,?\s+(?:19|20)\d{2})?\s*(?:-|–|—|to|through)\s*(?:" + _LISTING_MONTH +
                                r"\s+)?\d{1,2}\b", re.I)


def events_listing(title: str) -> bool:
    """'Free & Fun Events in Arlington: December 31, 2026 - January 6, 2027' or 'Free & Fun in Arlington | December 31, 2026 -
    January 6, 2027': a week's list of events, a listings page (renders 692, 1471)."""
    return bool(_EVENTS_LISTING_RE.search(title or ""))


# Dec 21, render 1118: CultureMap's "Fort Worth restaurant news brims over with cheery breakfast bounty" ("This Christmas-week
# roundup of Fort Worth restaurant news is a cheerful chapter with new openings, relocations, and oodles of breakfast news to start
# your day. There's also news of pizza, burgers, and bubble tea.") was held only for a picture retry. The weekly restaurant-news
# roundup is a column of a dozen items with no one subject a picture could show, and its copy is the column's cheer. One
# restaurant's news under its own headline ("Joe T. Garcia's opens a second location") stays
_RESTAURANT_NEWS = r"(?:restaurant|dining)(?:\s+(?:and|&)\s+bar)? news\b"
_RESTAURANT_ROUNDUP_TITLE_RE = re.compile(r"^(?:(?:this|last) week['’]s\s+|the latest\s+)?(?:fort worth|dallas|dfw|dallas-fort worth|"
                                          r"north texas|tarrant county|arlington|denton|frisco|plano|mckinney|houston|austin|"
                                          r"san antonio|texas)\s+" + _RESTAURANT_NEWS, re.I)
_RESTAURANT_ROUNDUP_SUMMARY_RE = re.compile(r"\b(?:roundup|round-up|rundown) of (?:[\w.'’&-]+\s+){0,4}?" + _RESTAURANT_NEWS, re.I)
_RESTAURANT_ROUNDUP_SLUG_RE = re.compile(r"(?:^|/)restaurant-news-(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*-\d{1,2}"
                                         r"(?:[-/]|$)", re.I)


def restaurant_news_roundup(title: str, summary: str = "", url: str = "") -> bool:
    """CultureMap's weekly 'Fort Worth restaurant news brims over with ...' ('This Christmas-week roundup of Fort Worth restaurant
    news ...', '.../restaurant-news-december-21/'): a column of many restaurants' items, not one story (render 1118)."""
    if _RESTAURANT_ROUNDUP_TITLE_RE.search(title or "") or _RESTAURANT_ROUNDUP_SUMMARY_RE.search(summary or ""):
        return True
    return bool(_RESTAURANT_ROUNDUP_SLUG_RE.search(urlsplit(url or "").path))


# Dec 8, render 659: WFAA's "North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote." was drafted
# as a sports text card whose caption ended "Fans can vote online through Dec. 20." and could not say whose mascots Biscuit the
# Bulldog and Buzzy the Hornet are: a call to vote in an awards contest or a station's poll is the contest's promotion, not
# news. How to vote in an election is news and stays.
_CONTEST_VOTE_RE = re.compile(r"\b(?:how to vote|vote (?:now|today|here|online|daily)|cast (?:your|a) vote|fans? can vote|"
                              r"vote for (?:your|our|their|the best|the top|him|her|them)\b|voting (?:is )?(?:now )?open\b)", re.I)
_ELECTION_RE = re.compile(r"\b(?:elections?|electoral|runoffs?|ballots?|early voting|voters?|polling (?:places?|locations?)|"
                          r"precincts?|primar(?:y|ies)|referendums?|bonds?|propositions?|constitutional amendments?|candidates?|"
                          r"voter registration|appraisal district|city council|mayor|commissioners?|trustees?|school board|"
                          r"legislature|lawmakers)\b", re.I)


def contest_vote_call(title: str, summary: str = "") -> bool:
    """'North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote.' is a contest's call to vote;
    'Early voting opens Nov. 30 for Tarrant Appraisal District runoff election' and 'Tarrant County runoff: Here's how to
    vote' are elections."""
    t = title or ""
    return bool(_CONTEST_VOTE_RE.search(t)) and not _ELECTION_RE.search(f"{t} {summary or ''}")


# Dec 9, render 679: the Fort Worth Business Press's "2027 Business Press Advocates for Healthcare" (its own awards event: "Join
# us as we celebrate their impact ... Tickets available https://fortworthbusiness.com/shop/individual-ticket-advocates-for-
# healthcare/") was drafted as events news with Wikimedia volunteers at a summit in Manila for a picture (a search for
# "Advocates"): an outlet selling tickets to its own event, through its own shop or as its host ("join us"), is promoting it
_JOIN_US_RE = re.compile(r"\bjoin us\b", re.I)
_TICKET_SALE_RE = re.compile(r"\b(?:tickets?|tables?|seats?|sponsorships?)(?: are| is)?(?: now)? (?:available|on sale)\b|"
                             r"\b(?:buy|get|purchase|reserve|grab) (?:your |a )?(?:tickets?|tables?|seats?)\b", re.I)


def own_event_promotion(summary: str, url: str) -> bool:
    """An outlet's item selling tickets to its own event: a link into its own shop, or "join us" with tickets for sale."""
    text = summary or ""
    host = (urlsplit(url or "").hostname or "").lower().removeprefix("www.")
    if host and re.search(rf"https?://(?:www\.)?{re.escape(host)}/(?:shop|store|product|tickets?|checkout|cart)/", text, re.I):
        return True
    return bool(_JOIN_US_RE.search(text) and _TICKET_SALE_RE.search(text))


# Dec 14, render 861: CBS News Texas's "11 Days of Giving: How LifeLine for Families makes a difference in Grand Prairie" was
# drafted with the station's campaign pitch for a caption ("CBS News Texas has partnered with Tom Thumb Albertsons to provide a
# $1,000 donation to a non-profit ... CBS News Texas is joining forces with Tom Thumb Albertsons to spotlight 11 local
# non-profits"): an outlet's own giving campaign with a sponsor is its promotion, as its ticketed events are (render 679). An
# outlet that partners with another newsroom to investigate something is reporting, and stays news
_PARTNERS_WITH = (r"(?:(?:has|have|had|is|are|was|were)\s+)?(?:partner(?:s|ed|ing)?|join(?:s|ed|ing)?\s+forces|"
                  r"team(?:s|ed|ing)?\s+up)\s+with\b")
_GIVING_RE = re.compile(r"\b(?:donat\w*|giving|give\s*aways?|non-?profits?|charit(?:y|ies|able)|fundrais\w*|"
                        r"(?:toy|food|coat|blood|clothing|book|supply) drives?|rais(?:e|es|ed|ing) (?:money|funds)|"
                        r"spotlight\w*|surpris(?:e|es|ed|ing) (?:a |local |deserving )?(?:non-?profits?|families|teachers?|"
                        r"students?|neighbors?))\b", re.I)
_OUTLET_PLACE_RE = re.compile(r"\s+(?:dallas[-\s]fort worth|dfw|north texas|texas|fort worth|austin|san antonio|houston)$", re.I)


def own_campaign_promotion(source: str, summary: str) -> bool:
    """'CBS News Texas has partnered with Tom Thumb Albertsons to provide a $1,000 donation to a non-profit': the outlet
    names itself as a sponsor's partner in giving. 'WFAA partnered with the Texas Tribune to review the records' is news."""
    name = (source or "").strip()
    names = {name, _OUTLET_PLACE_RE.sub("", name)}
    names = sorted((n for n in names if len(n) >= 3), key=len, reverse=True)
    if not names:
        return False
    outlet = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in names) + r")\b(?:\s+[A-Z][\w.'’-]*){0,2}\s+" + _PARTNERS_WITH)
    for sentence in re.split(r"(?<=[.!?])\s+", summary or ""):
        if outlet.search(sentence) and _GIVING_RE.search(sentence):
            return True
    return False


# Dec 16, render 932: CBS News Texas's "Texas politics is entering a new era. Here's what's at stake for lawmakers and Texans in
# 2027." was drafted as Texas politics news, its caption the station's pitch for its own show ("A new CBS News Texas video podcast
# explores the major issues facing a politically divided Texas Legislature ...", then a recap of last month's results): an
# outlet's item that opens on its own new podcast, series or show is its promotion, as its ticketed events (render 679) and its
# giving campaigns (render 861) are. Another outlet's podcast in the news (a host sued, a show cancelled) is not its own pitch
_OWN_SHOW_KINDS = (r"(?:video\s+|weekly\s+|daily\s+|streaming\s+|digital\s+)?(?:podcast(?:\s+series)?|docu-?series|documentary(?:\s+series)?|"
                   r"series|show|newsletter|newscast)\b")


# Dec 22, render 1152: The Texas Tribune's "TribCast: Assessing Gov. Greg Abbott's legacy" ("the TribCast crew looks back at the
# key moments that defined Abbott's run leading the state") waited on the day's Texas share as politics news: an episode of an
# outlet's podcast is its reporters talking the news over, as a column is (this one a look back at the legacy the page posted the
# day before). A story about a podcast (a host sued, a show cancelled, a guest's remarks) is news, and names no crew or episode
_PODCAST_SHOW = r"(?:TribCast|(?:[A-Z][\w.'’&-]*\s+){0,3}[Pp]odcast)"
_PODCAST_TITLE_RE = re.compile(r"^\s*" + _PODCAST_SHOW + r"\s*[:|]\s|[|(]\s*" + _PODCAST_SHOW +
                               r"(?:\s+(?:episode|ep\.?)\s*\d*)?\s*\)?\s*$")
_PODCAST_DEK_RE = re.compile(r"\b[Tt]he\s+(?:TribCast|[A-Z][\w.'’&-]*(?:\s+[A-Z][\w.'’&-]*){0,2}\s+[Pp]odcast)\s+"
                             r"(?:crew|team|hosts?|panel)\b|"
                             # Dec 23, render 1212: the Dallas Cowboys' YouTube "As the Season Hits the Final Stretch... | Media
                             # Mash" ("The Media Mash crew breaks down the latest news & notes of the Dallas Cowboys & more.") was
                             # drafted as a sports link post: a named show whose crew, hosts or panel talk the news over is a
                             # talk show's episode, a podcast on video (a fire crew that stopped to help talks no news over)
                             r"\b[Tt]he\s+[A-Z][\w.'’&-]*(?:\s+[A-Z][\w.'’&-]*){0,3}\s+(?:crew|hosts?|panel|gang)\s+"
                             r"(?:breaks?\s+down\s+(?:the\s+(?:latest|week|news|game|matchup|loss|win)|everything|what|how|why|it\s+all)|"
                             r"discuss(?:es)?|debates?|reacts?\s+to|recaps?|weighs?\s+in|talks?\s+(?:about|through|over)|chats?|"
                             r"looks?\s+(?:back|ahead)|previews?|dives?\s+into|goes?\s+over|gives?\s+(?:their|its)\s+takes?)\b|"
                             r"\b(?:[Oo]n|[Ii]n)\s+(?:this|today['’]s|this\s+week['’]s|the\s+latest)\s+episode\s+of\b|"
                             r"\b[Ll]isten\s+to\s+(?:the|this|our)\s+(?:full\s+)?(?:episode|podcast)\b")


def podcast_episode(title: str, summary: str) -> bool:
    """'TribCast: Assessing Gov. Greg Abbott's legacy' ('the TribCast crew looks back ...'): an episode of an outlet's podcast,
    its reporters talking the news over (render 1152), or of a named talk show ('The Media Mash crew breaks down the latest news
    & notes', render 1212)."""
    return bool(_PODCAST_TITLE_RE.search(title or "") or _PODCAST_DEK_RE.search(summary or ""))


# Dec 26, render 1329: KXAN's "State of Texas: 'Dysfunctional' Congress leaves defense bill stalled" waited on a picture as Texas
# politics news. The feed files it under "Full Episodes" of the station's weekly politics show, and its only text is the show's
# airtime ("New episodes of State of Texas are on KXAN or the KXAN+ app every Sunday at 8:30 a.m."): a full episode's listing has
# no story to tell, and its one sentence is the station's promotion. A story the show broke is posted on its own, under news
_FULL_EPISODE_TAGS = {"full episodes", "full episode", "full shows", "full show", "full broadcasts", "full broadcast",
                      "full newscasts", "full newscast"}
_AIRTIME_LEAD_RE = re.compile(r"\bepisodes?\b[^.!?]{0,80}?\b(?:every|each)\s+(?:mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|"
                              r"saturdays?|sundays?|weekdays?|weekends?)\b", re.I)


def full_episode_listing(tags, summary: str) -> bool:
    """KXAN's 'State of Texas: ...' filed under Full Episodes, its only line the show's airtime (render 1329): a program's
    listing, not a story."""
    if any(str(t or "").strip().lower() in _FULL_EPISODE_TAGS for t in (tags or ())):
        return True
    lead = re.split(r"(?<=[.!?])\s+(?=[A-Z])", (summary or "").strip())[0]
    return bool(_AIRTIME_LEAD_RE.search(lead))


def own_show_promotion(source: str, summary: str) -> bool:
    """'A new CBS News Texas video podcast explores ...': the outlet's lead is the pitch for its own new show (render 932)."""
    name = (source or "").strip()
    names = {name, _OUTLET_PLACE_RE.sub("", name)}
    names = sorted((n for n in names if len(n) >= 3), key=len, reverse=True)
    if not names:
        return False
    brand = r"(?:" + "|".join(re.escape(n) for n in names) + r")(?:\s+[A-Z][\w.'’-]*){0,2}"
    own = re.compile(r"\b(?:[Aa]|[Tt]he|[Oo]ur|[Ii]ts)\s+new\s+" + brand + r"\s+" + _OWN_SHOW_KINDS + r"|\b[Oo]ur\s+new\s+" +
                     _OWN_SHOW_KINDS + r"|\b" + brand + r"\s+(?:launches|debuts|premieres|unveils|introduces)\s+(?:a\s+|its\s+)?new\s+" +
                     r"(?:[\w’'-]+\s+){0,2}" + _OWN_SHOW_KINDS)
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip())[0]
    return bool(own.search(lead))


# Dec 12, render 782: Fort Worth Weekly's "The Music Awards Ballot for 2026 is Now Live!" ("Complete your online ballot by New
# Year's Eve. Here at the Weekly, winter means Music Awards season! ... now it's time to make your final selections by Thu, Dec
# 31 at midnight. Without further ado, here are the #FWWMA26 nominees: ...") was drafted as culture news: an outlet's call to
# vote in its own awards or readers' poll is its promotion, as its ticket sales are (render 679). The winners, once named, are
# news; an election's ballot names no awards or favorites and stays news
_AWARDS_POLL_RE = re.compile(r"\b(?:music awards|readers['’]? (?:choice|poll|picks)|best of (?:fort worth|tarrant|dfw|the fort|"
                             r"arlington|the metroplex|north texas)|people['’]?s choice|fan favorites?|favorite (?:band|bar|"
                             r"restaurant|brunch|burger|taco|barbecue|bbq|patio|coffee shop|brewery)s?)\b", re.I)   # never "nominees": a party has them
_CALL_TO_VOTE_RE = re.compile(r"\b(?:ballot|voting|polls?)\b[^.!?]{0,30}\b(?:is|are) (?:now )?(?:live|open)\b|"
                              r"\b(?:complete|fill out|cast|submit) your (?:online |final )?(?:ballots?|votes?|picks|selections)\b|"
                              r"\bvote (?:for|on) your (?:favorites?|picks?)\b|\bnominate your favorites?\b|"
                              r"\bmake your (?:final )?(?:selections|picks)\b|\bvote now\b|\bvoting (?:ends|closes)\b", re.I)
_AWARDS_RESULT_RE = re.compile(r"\b(?:here are (?:the|this year's|this year’s) winners|winners? (?:are|is|announced|named|revealed|"
                               r"crowned)|(?:announces?|announced|names?|named|reveals?|revealed|crowns?|crowned) (?:the |its |"
                               r"their )?(?:\d{4} )?winners?|won|wins|named best|results?)\b", re.I)   # never "pick the winner"


def own_awards_ballot(title: str, summary: str = "") -> bool:
    """'The Music Awards Ballot for 2026 is Now Live!' + "Complete your online ballot ...": an outlet's call to vote in its own
    awards or readers' poll is its promotion, not news (Dec 12, render 782). The winners' story is news."""
    text = f"{title or ''} {summary or ''}"
    if _AWARDS_RESULT_RE.search(title or ""):
        return False
    return bool(_AWARDS_POLL_RE.search(text) and _CALL_TO_VOTE_RE.search(text))


# Nov 26, render 263: CBS News Texas's "Why do the Detroit Lions and Dallas Cowboys play every year on Thanksgiving? The history"
# (CBS Detroit's 1934 Portsmouth Spartans story) as a sports text card: the history of a tradition is a feature, not news
_EVERGREEN_RE = re.compile(r"[?:.]\s*(?:the|its|a brief|a short) history\b|^(?:the )?history of\b|"
                           r"\bwhy do(?:es)?\b[^?]{3,80}\bevery (?:year|thanksgiving|christmas|holiday|season)\b|"
                           # Nov 28, render 331: NBC 5's "Holiday stress adding up? North Texas experts share tips to protect
                           # your mental health" drafted as community news with the skyline: advice is a service piece
                           r"\b(?:experts?|doctors?|therapists?|counselors?|pros?) (?:share|offer|give)s? (?:\w+ )?(?:tips|advice|ways)\b|"
                           r"\btips (?:to|for) (?:protect|manage|cope|beat|handle|avoid|stay|keep|save|survive)\b|"
                           # Dec 24, render 1228: KXAN's "Did you know about these different 'Capitals' of Texas?" (the towns that
                           # call themselves a capital of something), retried every two hours for a summary: a list of things to
                           # know about is trivia, not news. A question about one thing ("Did you know the rates went up?") stays
                           r"^\W*(?:did|do) you know (?:about )?these\b", re.I)


# Dec 10, render 730: MLB.com's "A history of the Rangers' home ballparks" ("Since the Senators became the Rangers and moved down
# to North Texas in 1972, the organization has cycled through three ballparks in Arlington") was drafted as DFW sports for 2:56
# with the library's Globe Life Field photo: "The history of ..." already read as a feature, "A history of ..." did not. A
# headline built on "a history of" that goes on to say something happened ("A history of flooding has residents worried") is
# news and stays
_HISTORY_OF_RE = re.compile(r"^\W*an?\s+(?:(?:brief|short|quick|complete|full|visual|oral|illustrated|little|long)\s+)?history of\b",
                            re.I)
_HISTORY_NEWS_VERB_RE = re.compile(r"\b(?:has|have|had|is|are|was|were|leads?|led|prompts?|prompted|haunts?|haunted|raises?|"
                                   r"raised|sparks?|sparked|fuels?|fueled|puts?|drives?|drove|follows?|followed)\b", re.I)


# Dec 30, render 1457: the Business Press's "Casa Cabarets are a trip into magical times" ("Casa Manana has a sterling
# reputation over many years of presenting some of the best shows to be found in the world of theatre. But did you know there's
# a more cozy venue right next to the renowned dome ... It's the Reid [...]") went to the writer as local culture news and was
# retried for a picture: a lead that asks its reader whether they know a place is there introduces it, as a feature does, and
# tells no news. "Did you know the rates went up?" asks about something that happened, and stays
_DID_YOU_KNOW_THERE_RE = re.compile(r"\bdid\s+you\s+know\s+(?:that\s+)?there(?:['’]s|\s+is|\s+are|\s+was|\s+were)\b", re.I)


def introduces_a_place(summary: str) -> bool:
    """'But did you know there's a more cozy venue right next to the renowned dome ...': a lead that asks its reader whether
    they know a place is there is a feature's introduction, not news (render 1457)."""
    return bool(_DID_YOU_KNOW_THERE_RE.search((summary or "")[:400]))


def evergreen_explainer(title: str) -> bool:
    t = title or ""
    if _HISTORY_OF_RE.search(t) and not _HISTORY_NEWS_VERB_RE.search(t):
        return True
    return bool(_EVERGREEN_RE.search(t))


# Dec 29, render 1434: the City of Arlington's "Bring Back the Pollinators Series. Help Pollinators Survive the Winter" ("A
# well-kept native plant garden offers nesting sites, pollen, and nectar for pollinators all year ... Plan your garden to
# include host plants ... Keep it natural.") was drafted as community news for 3:36 pm with the city's photo of a frosted
# garden. An installment of an advice series is a how-to column: it tells the reader what to do, and nothing in it happened
# or is going to. A series installment whose title opens with advice ("Help ...", "Keep ...", "Plant ...", "Tips for ...") is
# dropped; one that names a day, a date or a sign-up (a lecture series' talk on Saturday, a workshop) is an event and stays,
# and a game series ("World Series: Rangers ...", "series opener") never opens with advice
_SERIES_INSTALLMENT_RE = re.compile(r"^\W*(?P<name>\S.{2,80}?)\s+series\s*[.:|–—-]+\s*(?P<rest>\S.*)$", re.I)
_ADVICE_OPEN_RE = re.compile(
    r"^\W*(?:help|keep|protect|prepare|plan|plant|prune|water|grow|create|build|make|attract|feed|welcome|support|choose|"
    r"learn|leave|give|bring|save|start|try|use|reduce|recycle|compost|conserve|avoid|add|turn|check|clean|store|stay|get|"
    r"eat|cook|tips?|how to|ways to|\d+ (?:ways|tips|things|steps))\b", re.I)
_SERIES_EVENT_RE = re.compile(r"\b(?:workshops?|class(?:es)?|register|registration|sign up|join us|seminars?|webinars?|"
                              r"tickets?|admission|a\.m\.|p\.m\.|tonight|tomorrow|this (?:week|weekend))\b", re.I)


def advice_series(title: str, summary: str = "") -> bool:
    """An installment of an advice series ("Bring Back the Pollinators Series. Help Pollinators Survive the Winter", "Water
    Wise Series: Tips for Winter Watering"): it tells the reader what to do and reports nothing that happened or is
    scheduled. An installment that names a day, a date or a sign-up is an event and stays."""
    m = _SERIES_INSTALLMENT_RE.search(title or "")
    if not m or not _ADVICE_OPEN_RE.search(m.group("rest")):
        return False
    text = f"{title} {(summary or '')[:300]}"
    return not (_MONTH_DAY_RE.search(text) or _WEEKDAY_NIGHT_RE.search(text) or _SERIES_EVENT_RE.search(text))


# Dec 9, render 683: WFAA's "How old is Jerry Jones now? Cowboys fans comment on age, health amid viral post-game video" went to a
# sports text card captioned with its lead: "'Jerry Jones age' became a top Google Trend in the hours after the Cowboys loss ...".
# A piece written for what people are searching (a person's age or fortune, fans' comments on their health or looks) reports no
# event, and on the page it would spread the speculation it describes. A news story that mentions a search trend leads with its
# event, so the lead is read in its first sentence only
_SEARCH_TREND_TITLE_RE = re.compile(
    r"^\W*how (?:old|tall|rich|much is \w+(?: \w+)? worth)\b(?! is too)|"
    r"\b(?:what|how much) is [A-Z][\w'’.-]+(?: [A-Z][\w'’.-]+){0,3}['’]s? net worth\b|\bnet worth\b.{0,40}\?|"
    r"\b(?:fans|social media|internet|viewers|people|users)\s+(?:comment|react|weigh in|speculate|chime in|sound off|buzz(?:ing)?|"
    r"talk(?:ing)?)\w*\s+(?:on|to|about|over)\s+(?:[\w'’.-]+\s+){0,4}?(?:age|health|weight|looks|appearance|hair|outfit|face|"
    r"voice)\b", re.I)
_SEARCH_TREND_LEAD_RE = re.compile(r"\b(?:became|becomes|was|is|were|are) (?:a |the )?(?:top |trending |hot )?(?:google|search) "
                                   r"trends?\b|\btrend(?:ed|ing) on google\b|\b(?:top|most) (?:google )?search(?:ed)? "
                                   r"(?:term|query|trend)\b", re.I)


def search_trend_piece(title: str, summary: str = "") -> bool:
    """'How old is Jerry Jones now? Cowboys fans comment on age, health amid viral post-game video' (render 683)."""
    if _SEARCH_TREND_TITLE_RE.search(title or ""):
        return True
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=1)[0]
    return bool(_SEARCH_TREND_LEAD_RE.search(lead))


# Dec 6, render 587: MLB.com's "The best native Texans to play for the Rangers" (Nolan Ryan first, "the lone Hall of Famer on this
# list") was drafted as a sports text card captioned with the article's windup ("The state of Texas is well known for its wealth
# of athletic talent ..."), naming no one: a team's all-time list is a history feature, not news. The saved headlines hold four
# more of the same feature: "Best Rangers of all time, by jersey number", "The 5 best trades in Astros history", "The top 5
# moments in Globe Life Park history" and "Best Astros player to wear each uni number"
_ALL_TIME_TEAMS = (r"rangers|cowboys|mavericks|mavs|stars|horned frogs|frogs|longhorns|aggies|red raiders|mustangs|wings|texans|"
                   r"astros|rockets|spurs")
_ALL_TIME_LIST_RE = re.compile(
    r"^\W*(?:the\s+)?(?:\d+\s+)?(?:best|greatest|top(?:\s+\d+)?)\s+(?:[\w'’.-]+\s+){0,3}?"
    r"(?:players|natives|pitchers|hitters|sluggers|quarterbacks|qbs|receivers|running backs|linebackers|coaches|managers|"
    r"draft picks|trades|signings|free agents|seasons|teams|rosters|games|moments|home runs|homers|goals|dunks|"
    + _ALL_TIME_TEAMS + r")\s+"
    r"(?:to (?:ever )?(?:play|pitch|suit up|wear|coach|manage)\b|in (?:[\w'’ .&-]{0,30}\s)?history\b|of all[- ]time\b|ever\b)|"
    r"^\W*(?:the\s+)?best\s+[\w'’ .-]{0,30}?\bto wear (?:each|every) (?:uni(?:form)?|jersey) number\b|"
    # Dec 7, render 624: MLB.com's "Rangers' Top 5 catchers of all time" ("These rankings are for fun and debate purposes
    # only"; one of a series that ranks every position) went to a sports text card: the team's name ahead of a numbered list
    # is the same feature. A record set today ("Rangers' best start in franchise history") numbers nothing and stays
    r"^\W*(?:the\s+)?(?:(?:texas|dallas|houston|san antonio|north texas)\s+)?(?:" + _ALL_TIME_TEAMS + r"|tcu)['’]s?\s+"
    r"(?:all[- ]time\s+)?(?:top\s+\d+|\d+\s+(?:best|greatest))\s+[\w'’ .&-]{2,40}?\s+"
    r"(?:of all[- ]time|in (?:[\w'’ .&-]{0,30}\s)?history|ever)\b|"
    r",\s*by (?:jersey|uniform|uni) number\s*$|"
    # Dec 31, render 1482: MLB.com's "The Rangers' all-time single-season team" (its lead: "MLB.com has been compiling each
    # club's best position player and pitching seasons") went to a sports text card: a word or two between "all-time" and
    # "team" ("all-time single-season team", "all-time homegrown roster") is the same feature
    r"\ball[- ]time (?:[\w'’-]+\s+){0,2}?(?:team|roster|lineup|starting (?:five|lineup|rotation))\b"
    r"(?!\s+(?:records?|marks?|highs?|lows?|bests?)\b)|"     # "Stars set all-time team record for wins" is news
    r"\b[\w.]+['’]s?\s+mount rushmore\b|\bmount rushmore of\b",
    re.I)


# Dec 21, render 1108: MLB.com's "Rangers' Top 5 second basemen" (the same "for fun and debate" series as render 624, its
# headline with no "of all time") went to a sports text card whose caption opened mid-list ("Ian Kinsler, 2006-13 Key stat:
# ..."). A team's name ahead of a numbered list of a position, ending the headline, is that feature, and the series says so in
# its lead. A list of current players ("Rangers' top 30 prospects") or one that goes on ("... available in free agency") stays
_POSITION_LIST_RE = re.compile(
    r"^\W*(?:the\s+)?(?:(?:texas|dallas|houston|san antonio|north texas)\s+)?(?:" + _ALL_TIME_TEAMS + r"|tcu)['’]s?\s+"
    r"(?:all[- ]time\s+)?(?:top\s+\d+|\d+\s+(?:best|greatest))\s+(?:[\w'’-]+\s+){0,2}?"
    r"(?:basemen|catchers|shortstops|outfielders|fielders|infielders|pitchers|starters|relievers|closers|hitters|"
    r"designated hitters|dhs|managers|quarterbacks|qbs|receivers|running backs|tight ends|linebackers|cornerbacks|safeties|"
    r"linemen|guards|forwards|centers|goalies|goaltenders|defensemen|coaches)\s*$", re.I)
_FUN_RANKING_RE = re.compile(r"\b(?:these rankings are for fun|for fun and debate purposes|rank the top (?:five|\d+) players by "
                             r"position in the history|compiling each (?:club|team)['’]s best (?:position player|seasons?|"
                             r"players?)|all[- ]time team based on)\b", re.I)


# Dec 21, render 1112: KXAN's "Q&A: How KXAN investigations could shape Texas' 2027 legislative session" waited on a picture
# retry: an outlet's piece about its own reporting (what its investigations found this year, how they could shape a session)
# sells the outlet, and the news is in the stories it points to. A result of one ("Agency changes rule after KXAN
# investigation") names what changed and stays
_OWN_REPORTING_RE = r"(?:{o})(?:['’]s)?\s+(?:investigations|investigative (?:team|reporting|work)|reporting|coverage|i-team)"


def own_reporting_story(title: str, source: str = "") -> bool:
    """A headline whose subject is the outlet's own reporting ("Q&A: How KXAN investigations could shape ..."), render 1112."""
    t = title or ""
    # the numbered station first: "FOX 4" read as "FOX" left "FOX 4 investigations" unmatched (render 1478)
    names = [re.escape(w) for w in re.findall(r"\b(?:NBC|FOX|CBS|ABC) ?\d+\b|\b[A-Z]{3,5}\b", source or "")] + ["our"]
    pat = _OWN_REPORTING_RE.format(o="|".join(names))
    # Dec 31, render 1478: KXAN's "From Camp Mystic to crime victims' compensation: The KXAN investigations facing Texas
    # lawmakers in 2027" was drafted as Texas politics with the Capitol, captioned with its intro ("When Texas lawmakers return to
    # Austin in January 2027, they will face a political landscape dramatically different ..."): the outlet's investigations as
    # the session's agenda are the same piece as "How KXAN investigations could shape Texas' 2027 legislative session"
    return bool(re.search(rf"^\W*(?:q\s*&\s*a|q and a|explainer)\b.*\b{pat}\b", t, re.I) or
                re.search(rf"\bhow\s+{pat}\s+(?:could|will|may|might|can|would|helped|shaped|changed)\b", t, re.I) or
                re.search(rf"\b{pat}\s+(?:could|will|may|might|can|would)\s+(?:shape|change|influence|drive|steer)\b", t, re.I) or
                re.search(rf"\b(?:year|best|top \d+) (?:in|of) {pat}\b", t, re.I) or
                re.search(rf"\bthe\s+{pat}\s+(?:facing|before|awaiting|ahead\s+of|heading\s+(?:into|to)|going\s+into|"
                          rf"lawmakers|legislators|that\s+(?:could|will|may|might|can|would|shaped|changed|led|prompted|sparked))\b",
                          t, re.I))


# Dec 23, render 1178: the Texas Tribune's "New college, career prep data has been added to our Texas Public Schools Explorer"
# was drafted with a school bus: an outlet's note that its own data explorer, database, tracker, newsletter or app has
# something new sells the product, and "our" on our page would claim it as ours. A story that says what the data shows
# ("Fort Worth ISD's readiness scores fell, state data shows") names what it found and stays
_OWN_PRODUCT_RE = re.compile(
    r"\bour\s+(?:[\w'’&.-]+\s+){0,5}?(?:explorers?|databases?|data\s?tools?|trackers?|dashboards?|calculators?|look-?ups?|"
    r"newsletters?|podcasts?|apps?|quiz(?:zes)?|interactive\s+(?:maps?|tools?|guides?))\b", re.I)


def own_product_story(title: str) -> bool:
    """'New college, career prep data has been added to our Texas Public Schools Explorer': an outlet's note about its own data
    tool, newsletter or app (render 1178). 'Our' inside a quote is somebody speaking and stays."""
    t = title or ""
    for m in _OWN_PRODUCT_RE.finditer(t):
        before = t[:m.start()]
        if before.count('"') % 2 == 0 and before.count("“") <= before.count("”"):
            return True
    return False


# Dec 28, render 1380: the Texas Tribune's "After a historic year for Texas and the Tribune, we're grateful for your support"
# ("Support from readers helped us keep that work free and independent", its link ".../texas-tribune-end-of-year-letter") waited
# on a picture retry as Texas culture news: an outlet's letter to its readers thanks them and asks for more, which is its appeal,
# not news. A family's quoted thanks ("'We're grateful for your support,' family says") is somebody speaking and stays
_READER_APPEAL_TITLE_RE = re.compile(r"\b(?:we['’]re|we are|we['’]ve been|we remain)\s+(?:\w+\s+){0,2}?(?:grateful|thankful)\s+"
                                     r"(?:for|to)\s+(?:your|you|our readers|our members|our donors)\b|"
                                     r"\bthank(?:s| you),?\s+(?:to )?our (?:readers|members|donors|supporters)\b", re.I)
_READER_APPEAL_TEXT_RE = re.compile(r"\bsupport from (?:our )?readers\b|\breaders like you\b|\breader[- ](?:supported|funded)\b", re.I)
_READER_APPEAL_SLUG_RE = re.compile(r"(?:^|-)(?:end-of-year|year-end)-(?:letter|appeal)(?:-|$)|"
                                    r"(?:^|-)(?:letter|note)-to-(?:our-)?readers(?:-|$)", re.I)


def reader_appeal(title: str, summary: str = "", url: str = "") -> bool:
    """'After a historic year for Texas and the Tribune, we're grateful for your support': an outlet's letter to its readers
    (render 1380), by its headline, or by its link and its lead together (a story about a paper that "relied on support from
    readers" is news). A quoted thanks in somebody's words stays."""
    t = title or ""
    quoted_open = t.lstrip()[:1] in ("'", "‘", '"', "“")
    for m in _READER_APPEAL_TITLE_RE.finditer(t):
        before = t[:m.start()]
        if not quoted_open and before.count('"') % 2 == 0 and before.count("“") <= before.count("”"):
            return True
    slug = urlsplit(url or "").path.rstrip("/").rsplit("/", 1)[-1]
    return bool(_READER_APPEAL_SLUG_RE.search(slug) and _READER_APPEAL_TEXT_RE.search((summary or "")[:400]))


# Dec 28, render 1380: KXAN's "A comprehensive map of how Texans voted in the 2026 Senate election" and its gubernatorial twin
# ("KXAN has mapped precinct-level results in counties across the state", re-dated eight weeks after the Nov. 3 election) waited
# as Texas politics news: a results map is a page to explore, not a story we can caption, whenever it is dated
_RESULTS_MAP_TITLE_RE = re.compile(
    r"^\W*(?:(?:an?|the|our)\s+)?(?:(?:comprehensive|interactive|full|complete|detailed|searchable|precinct[- ]level|county[- ]level|"
    r"precinct[- ]by[- ]precinct|county[- ]by[- ]county|live)\s+)+(?:results?\s+)?maps?(?:\s*:|\s+(?:of|showing|shows)\b)"
    r"(?=.*\b(?:voted|votes|results|elections?|precincts?|primary|runoff|ballots?)\b)|"
    r"\bmaps?\s+(?:of|showing|shows)\s+how\s+(?:[\w'’.-]+\s+){1,4}?voted\b", re.I)
_RESULTS_MAP_SLUG_RE = re.compile(r"(?:^|-)(?:precinct-)?results-maps?(?:-|$)", re.I)


def results_map(title: str, url: str = "") -> bool:
    """'A comprehensive map of how Texans voted in the 2026 Senate election': an outlet's results map (render 1380)."""
    slug = urlsplit(url or "").path.rstrip("/").rsplit("/", 1)[-1]
    return bool(_RESULTS_MAP_TITLE_RE.search(title or "") or _RESULTS_MAP_SLUG_RE.search(slug))


def all_time_list(title: str, summary: str = "") -> bool:
    """'The best native Texans to play for the Rangers', 'The 5 best trades in Astros history', 'Rangers' Top 5 second
    basemen': a ranked list of a team's past is a history feature. A record set today ('TCU's best start in program history')
    does not open the headline and stays."""
    t = title or ""
    return bool(_ALL_TIME_LIST_RE.search(t) or _POSITION_LIST_RE.search(t) or _FUN_RANKING_RE.search((summary or "")[:600]))


def rankings_list(title: str) -> bool:
    """'Coaches Poll top 25: Texas, Tennessee climb; UCLA, Indiana tumble': a national ranking is a list, and two sentences
    from the middle of it ('Previously slotted at No. 13, Iowa remained there...') are not a post (Nov 22, render 123).
    A ranking that names a local team is that team's news and stays."""
    t = title or ""
    return bool(_RANKINGS_RE.search(t)) and not _LOCAL_TEAMS_RE.search(t)


_PRESS_RELEASE_RE = re.compile(r"\b(?:is|are|was|were) (?:pleased|proud|thrilled|excited|delighted|honored|happy) to "
                               r"(?:announce|share|welcome|introduce|unveil)\b", re.I)


# Nov 26, render 266: KENS 5's "Here, everything's better: H-E-B offers holiday savings to help fill the family table" (H-E-B's
# own slogan over its coupons and a $35 feast) was drafted as community news: a store's promotion reads like an ad
_RETAIL_PROMO_RE = re.compile(r"\bhere,? everything[’']?s better\b|"
                              r"\b(?:h-e-b|heb|walmart|target|kroger|costco|tom thumb|albertsons|aldi|sprouts|whataburger|buc-ee[’']?s|"
                              r"amazon|best buy|home depot|lowe[’']?s)\b[^.]{0,40}\b(?:offers?|announces?|rolls? out|launches?|unveils?)\b"
                              r"[^.]{0,30}\b(?:savings|deals|discounts?|coupons?|sales?|freebies|bundles?|meal deals?)\b", re.I)


def retail_promotion(title: str) -> bool:
    return bool(_RETAIL_PROMO_RE.search(title or ""))


# Dec 1, render 454: the City of Arlington's "Christmas To-Go Meals from Texas Rangers Golf Club" (the city-owned course's holiday
# meal orders) was filed as sports for "Rangers" and "golf" and waited behind the sports cap for the next morning: a venue's meal
# offer is its advertisement, whoever posts it. Free meals for neighbors in need are community news and stay.
_MEAL_OFFER_RE = re.compile(r"\b(?:to-?go|take-?out|carry-?out|curbside|pre-?order(?:ed)?)\s+(?:holiday\s+|christmas\s+|thanksgiving\s+|"
                            r"easter\s+)?(?:meals?|dinners?|feasts?|brunch(?:es)?|menus?|packages?|bundles?)\b|"
                            r"\b(?:order|reserve|book) your (?:holiday|christmas|thanksgiving|easter|new year[’']?s) "
                            r"(?:meals?|dinners?|feasts?|brunch|table)\b|"
                            r"\b(?:holiday|christmas|thanksgiving|easter|new year[’']?s(?: eve)?|valentine[’']?s(?: day)?|mother[’']?s day|"
                            r"father[’']?s day) (?:meals?|dinners?|feasts?|brunch(?:es)?) (?:packages?|specials?|bundles?|deals?)\b",
                            re.I)
_MEAL_CHARITY_RE = re.compile(r"\b(?:free|donat\w*|in need|needy|homeless|unhoused|food banks?|pantr(?:y|ies)|volunteers?|"
                              r"giveaways?|seniors|veterans|families)\b", re.I)


def meal_offer(title: str) -> bool:
    """'Christmas To-Go Meals from Texas Rangers Golf Club': a venue selling its holiday meals reads like an ad."""
    t = title or ""
    return bool(_MEAL_OFFER_RE.search(t)) and not _MEAL_CHARITY_RE.search(t)


# Dec 11, render 752: WFAA's "100 days until 2027 Java House Grand Prix of Arlington: Officials debut 'Driven to Give' initiative"
# ("Ahead of the March 2027 street race, fans can help prep Mission Arlington's Christmas Store ...") was drafted as a sports text
# card with the race's title sponsor heading our card: a countdown to an event is the milestone its organizers stage to sell it,
# not news. The event's news, once it happens, still gets in. A countdown to a clock time is a deadline and is left alone.
_COUNTDOWN_RE = re.compile(r"(?:^|:\s*)\d+\s+(?:more\s+)?days?\s+(?:until|till|’til|'til|to go(?: until)?|out from|away from)\b|"
                           r"\bcountdown (?:to (?!\d)|begins\b|is on\b)|\b\d+[- ]days?[- ](?:out|countdown)\b", re.I)


def event_countdown(title: str) -> bool:
    """'100 days until 2027 Java House Grand Prix of Arlington: ...': an event's countdown milestone is its marketing (render 752)."""
    return bool(_COUNTDOWN_RE.search(title or ""))


# Dec 28, render 1409: the Business Press's "Fort Worth’s First Fully Sober Private Club Opens 2027 With Broadway Singer Heather
# Petersen’s Debut" was the club's own release ("The 3 Point reopens January 5 with two nights of live music ... all open to the
# public FORT WORTH, Texas, December 28, 2026. The 3 Point Club, Fort Worth’s first fully sober private members club, reopens
# ..."): a dateline that carries the full date is the sender's, since a newsroom's names only the place. The writer knew the form
# when it opened the text and a dash followed the date; after the sender's own dek, or closed by a period, it went to the writer
# as news, as Hillwood's "... totaling 8.9 million square feet FORT WORTH, Texas (November 19, 2026) — Responding ..." did. A
# newsroom's dated note ("UPDATE, Dec. 28, 2026: ...") is not a dateline
_DATED_DATELINE_RE = re.compile(r"(?:^|[\s.!?])(?!(?:UPDATE|UPDATED|EDITOR|CORRECTION|CLARIFICATION|POSTED|PUBLISHED|NOTE)\b)"
                                r"[A-Z][A-Z.'’-]+(?:\s+[A-Z][A-Z.'’-]+){0,3},\s+(?:[A-Z][A-Za-z.]+(?:\s+[A-Z][A-Za-z.]+)?,?\s+"
                                r"(?:[—–-]\s*)?)?\(?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+"
                                r"\d{4}\s*\)?\s*(?:[—–:-]|\.\s+[A-Z“\"])")
# Dec 28, render 1409: the Business Press's "Midtex Services and Aguilar Concrete Services announce Dallas–Fort Worth partnership"
# ("The family-owned contractors bring more than 70 years of combined experience to concrete, excavation and demolition projects
# across DFW. DALLAS, Texas — Midtex Services and Aguilar Concrete Services, LLC have formed a partnership to help homeowners and
# businesses ... get quality concrete work done on schedule. Both companies are family-owned and operated.") went to the writer as
# local business news and waited only for a picture: two companies announcing their partnership in their own praise of
# themselves (their combined years of experience, family-owned and operated) is their release, and it reads like an ad. A
# newsroom's story of a partnership ("Alcon and Texas Health announce partnership to expand eye care") says what the partners
# will do, and stays
_PARTNERSHIP_TITLE_RE = re.compile(r"^[A-Z][\w&'’.-]*(?:\s+[A-Z][\w&'’.-]*){0,5}\s+(?:and|&)\s+[A-Z][\w&'’.-]*(?:\s+[A-Z][\w&'’.-]*){0,5}"
                                   r"\s+(?i:announces?|forms?|launch(?:es)?|unveils?|enters?|joins?|teams?)\b"
                                   r"(?i:.{0,60}?\b(?:partnership|alliance|collaboration|joint venture|forces)\b)")
_SELF_PRAISE_RE = re.compile(r"\b(?:\d+\+?|decades|a century)\s+(?:years\s+)?of\s+combined\s+experience\b|"
                             r"\bfamily[- ]owned and[- ]operated\b", re.I)


def press_release(title: str, summary: str = "") -> bool:
    """'The Tarrant County Young Lawyers Association (TCYLA) is pleased to announce that it has been awarded a grant ...':
    an organization's own announcement, reprinted by a business paper, speaks in its voice ('our community') and reads
    like an ad on the page (Nov 22, Fort Worth Business Press)."""
    return bool(_PRESS_RELEASE_RE.search(f"{title or ''} {(summary or '')[:600]}"))


def dated_release(summary: str) -> bool:
    """'... all open to the public FORT WORTH, Texas, December 28, 2026. The 3 Point Club ...': a lead whose dateline carries the
    full date is the sender's release (render 1409)."""
    return bool(_DATED_DATELINE_RE.search((summary or "")[:600]))


def partnership_release(title: str, summary: str = "") -> bool:
    """'Midtex Services and Aguilar Concrete Services announce Dallas–Fort Worth partnership', whose text praises the partners
    ('70 years of combined experience', 'family-owned and operated'): the companies' own release (render 1409)."""
    return bool(_PARTNERSHIP_TITLE_RE.match((title or "").strip()) and _SELF_PRAISE_RE.search((summary or "")[:900]))


# Dec 31, render 1479: the Business Press's "First Command Named a Military Times Best for Vets: Employer for 10th Consecutive
# Year" ("Only company recognized in the Financial Planning category; also earns a place among the Top 100 employers overall
# FORT WORTH, Texas–For the 10th consecutive year, First Command Financial Services, Inc. has been recognized as a Military Times
# Best for Vets: Employer, continuing a decade-long record of recognition for its commitment to the military community.") waited
# only for a picture as local business news: a company telling of its own award, with its tally of years and its commitment, is
# its release, and it reads like an ad. A newsroom's story of a ranking or a prize ("H-E-B named best company in Texas,
# according to report") says it in its own voice, and stays
_AWARD_TITLE_RE = re.compile(r"\b(?:named|recognized|honored|ranked|earns?|wins?|receives?|awarded|selected)\b.{0,60}?\b(?:best|"
                             r"top \d+|awards?|employers?|workplaces?|places to work|honorees?)\b", re.I)
_SELF_RECOGNITION_RE = re.compile(r"\b(?:has|have) been (?:recognized|named|honored|selected|ranked) (?:as|among|by|one of)\b",
                                  re.I)
_SELF_TALLY_RE = re.compile(r"\bfor the (?:\d+(?:st|nd|rd|th)|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
                            r"eleventh|twelfth|\w+teenth|twentieth) (?:consecutive|straight) year\b|"
                            r"\b(?:continuing|extending) (?:a|an|its|our) [^.]{0,40}?\brecord of (?:recognition|excellence)\b|"
                            r"\b(?:its|our) (?:ongoing |longstanding |long-standing |continued )?commitment to\b", re.I)


def award_release(title: str, summary: str = "") -> bool:
    """'First Command Named a Military Times Best for Vets: Employer for 10th Consecutive Year', whose text says the company
    'has been recognized as' one 'for the 10th consecutive year, continuing a decade-long record of recognition for its
    commitment': the company's own release of its award (render 1479)."""
    text = (summary or "")[:900]
    return bool(_AWARD_TITLE_RE.search(title or "") and _SELF_RECOGNITION_RE.search(text) and _SELF_TALLY_RE.search(text))


# Dec 8, render 652: the Fort Worth Business Press's "Vision Commercial Completes Significant Office Sale in Flower Mound" was the
# brokerage's own release ("FLOWER MOUND, TX – December 2026 – Vision Commercial Real Estate has completed the sale of a
# 14,785-square-foot office property ... The property offers excellent accessibility ... Vision Commercial's Founder and
# Principal, Roger Smeltzer, and Associate, Isaac Blandford, represented the seller ... About Vision Commercial Founded in"):
# a firm announcing the deal it brokered is its advertisement, whoever prints it. A news story about a sale ("Netflix closes
# $380 million acquisition of Radford Studio Center") leads with the buyer or the property, and credits no broker of its own
_DEAL_TITLE_RE = re.compile(r"^(?P<firm>[A-Z][\w&'’.-]*(?:\s+[A-Z][\w&'’.-]*){0,4}?)\s+(?i:completes|closes|brokers|arranges|"
                            r"negotiates|finalizes|facilitates|represents|secures)\b(?i:.{0,60}?\b(?:sales?|leases?|leasing|"
                            r"acquisitions?|purchases?|dispositions?|financing|transactions?|loans?))\b")
# Dec 14, render 849: the Business Press's "LanCarte Commercial Completes 105-Acre Land Sale in Cleburne Amid Growing Industrial
# Investment" was LanCarte's own release too ("Cleburne, TEXAS –December 2026 – LanCarte Commercial has completed the sale ...
# Sarah LanCarte, Finn Wilson and Riley Dean, represented both the buyer and seller in the transaction"): a firm that represented
# both sides of its deal credits itself twice, and the release is no less its own
_BROKER_CREDIT_RE = re.compile(r"\b(?:represented|advised) (?:both (?:the )?|the )(?:seller|buyer|landlord|tenant|owner|purchaser|lessor|"
                               r"lessee|borrower|lender)s?\b|\b(?:represented|advised) both (?:parties|sides)\b|"
                               r"\b(?:brokered|arranged|negotiated) the (?:sale|lease|transaction|deal|financing|loan)\b", re.I)


# Dec 11, render 748: the Fort Worth Business Press's "Howdy, Fort Worth! Howdy Honey Brings Its Coffee and Bakery Concept to
# North Main" opened "Fort Worth, TEXAS – LanCarte Commercial's Laurie Carter and Brittany Doyle, CCIM, have facilitated a
# 1,143-square-foot seven-year lease for Howdy Honey at 1500 N. Main St." and quoted a broker: a release that leads with the
# brokers who arranged the deal is theirs, whatever its headline says about the tenant. A city or a company that "has
# negotiated a sale" is its own news: the brokers' mark (a CCIM or SIOR credential, a realty firm's possessive) tells them apart
_BROKER_LEAD_RE = re.compile(r"\b(?:have|has|had)\s+(?:facilitated|brokered|negotiated|arranged)\s+(?:a|an|the)\b[^.]{0,80}?"
                             r"\b(?:leases?|sales?|transactions?)\b", re.I)
_BROKER_MARK_RE = re.compile(r"\b(?:CCIM|SIOR)\b|\b(?:Commercial|Realty|Real Estate|Properties|Advisors)['’]s\s")


def brokerage_release(title: str, summary: str = "") -> bool:
    """'Vision Commercial Completes Significant Office Sale in Flower Mound', whose text says Vision Commercial's people
    'represented the seller' or closes with 'About Vision Commercial': a broker's release about its own deal. A release
    whose lead credits the brokers with the lease ('... CCIM, have facilitated a ... lease for Howdy Honey') is one too."""
    lead = re.split(r"(?<=[.!?])\s+(?=[A-Z“\"])", (summary or "").strip(), maxsplit=1)[0]
    if _BROKER_LEAD_RE.search(lead) and _BROKER_MARK_RE.search(summary or ""):
        return True
    m = _DEAL_TITLE_RE.match((title or "").strip())
    if not m:
        return False
    words = [w for w in m.group("firm").split() if w.lower() not in ("the", "a", "an")]
    if not words:
        return False
    firm, text = words[0], summary or ""
    if re.search(r"\bAbout (?:the )?" + re.escape(firm) + r"\b", text):
        return True                  # the release's own boilerplate: "About Vision Commercial Founded in ..."
    return any(_BROKER_CREDIT_RE.search(s) and re.search(r"\b" + re.escape(firm.lower()) + r"\b", s.lower())
               for s in re.split(r"(?<=[.!?])\s+", text))


# Dec 15, render 893: the City of Arlington's "Local Business Leverages Arlington EDC Programs for Continued Growth" was drafted
# for 1:08 with the owners' photo and the company's catalog for a caption ("Beyond providing quality products and services ...
# providing a wide range of rental products for industrial and construction use. Their offerings include dumpsters, portable
# restrooms, temporary and sound fencing, jobsite trailers ..."), its client list next ("serves a range of clientele, including
# the Texas Rangers, City of Arlington, DFW Airport"): a profile made of what a company sells and whom it sells to is the
# company's advertisement, whoever publishes it, a city's economic-development office included. News about a company (a plant
# that opens, a contract it won, a layoff) describes its line of work once at most, so it takes two of these marks
_PITCH_MARKS = (
    re.compile(r"\b(?:their|its|our)\s+(?:offerings|products|product line|services)\s+(?:include|includes|range from)\b", re.I),
    re.compile(r"\b(?:offer(?:s|ing)?|provid(?:es?|ing)|sell(?:s|ing)?|carr(?:y|ies|ying))\s+an?\s+(?:wide|full|broad|complete|"
               r"diverse|vast|extensive)\s+(?:range|variety|array|selection|line|assortment)\s+of\b", re.I),
    re.compile(r"\b(?:clientele|clients|customers)\s*,?\s+(?:include|includes|including|such as)\b|"
               r"\b(?:range|roster|list|variety) of (?:clientele|clients|customers)\b", re.I),
    re.compile(r"\b(?:quality|high-quality|top-quality|premium|top-notch)\s+(?:products and services|products|services)\b", re.I),
)


def company_pitch(title: str, summary: str = "") -> bool:
    """'... providing a wide range of rental products ... Their offerings include dumpsters, portable restrooms ... serves a
    range of clientele, including the Texas Rangers': a company profile made of its catalog and its clients reads like an ad
    (render 893). It takes two of the marks: one is a news story's passing description of a company's line of work."""
    text = f"{title or ''} {(summary or '')[:1500]}"
    return sum(1 for mark in _PITCH_MARKS if mark.search(text)) >= 2


_IN_GAME_RE = re.compile(r"\b(?:at halftime|at the half|at the break|halftime (?:lead|score|deficit|update)|lead[s]? .{0,40} at halftime|"
                         r"after (?:the )?(?:first|second|third|1st|2nd|3rd) (?:quarter|period|half|inning)|through \d+ innings|"
                         r"live updates?|live score|live blog|live coverage|in progress|"
                         # Dec 19, render 1047: ESPN's "Follow live: Miami hosts Texas Tech in Round 1 of College Football Playoff"
                         # (".../cfp-live-highlights-takeaways", its lead the day before's BYU-Indiana score) was drafted as a
                         # sports text card while the game was on: a game blog to follow is the game still in progress
                         r"follow(?: along)? live)\b", re.I)


# Dec 8, render 654: WFAA's "Pack it up. The Cowboys are getting destroyed in Seattle." ("It's been an embarrassing first half
# for the Dallas Cowboys on Monday Night Football"), filed at 9 p.m. during the game, was drafted the next morning as a sports
# text card, three and a half hours after the final ("Seahawks dominate Cowboys 36-10") went out: a team "getting destroyed"
# and "an embarrassing first half" are the game while it is still on. A season's first half is no game's
_IN_GAME_PROGRESS_RE = re.compile(r"\b(?:are|is) getting (?:destroyed|crushed|blown out|routed|smoked|hammered|pummeled|embarrassed|"
                                  r"dominated|torched|shredded|run over|beat up|beaten up)\b", re.I)
_IN_GAME_LEAD_RE = re.compile(r"\b(?:it[’']s|it has|has|have) been (?:a|an) (?:[\w-]+ ){0,2}(?:first|second) half\b(?!\s+of\b)", re.I)


def in_game_update(title: str, summary: str = "") -> bool:
    """'Dominant Cowboys offense shines as they lead Titans 27-9 at halftime': a score while the game is still on is stale
    the moment it ends, and the final is the post (Nov 22: a daily cap deferred it to the next morning). A halftime show
    is an event, not a score. So is a team 'getting destroyed' and a lead that says 'It's been an embarrassing first half'."""
    t = title or ""
    if re.search(r"\bhalftime (?:show|performance|performer|act)\b", t, re.I):
        return False
    if _IN_GAME_RE.search(t):
        return True
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip())[0]
    if _IN_GAME_PROGRESS_RE.search(t) and _LOCAL_TEAMS_RE.search(t):
        return True
    return bool(_IN_GAME_LEAD_RE.search(lead))


_REMARKS_GIVEN_RE = re.compile(r"\b(?:delivers|gives|makes|offers) (?:[\w-]+ ){0,2}remarks\b|\bspeaks (?:on|about|at|to)\b", re.I)
_REMARKS_AHEAD_RE = re.compile(r"\b(?:will|(?:is|are) (?:set|scheduled|expected|slated) to) (?:deliver|give|make|offer) "
                               r"(?:[\w-]+ ){0,2}remarks\b|\b(?:will|(?:is|are) (?:set|scheduled|expected|slated) to) speak\b", re.I)
# Dec 8, render 661: two hours later the same KXAN page came back as "LIVE: Abbott to deliver remarks on border response amid
# wait for federal reimbursement", over the same "will deliver remarks" lead: a headline that has the speech still to come
# ("to deliver remarks", "to speak on") is the schedule as much as one that has it given
_HEADLINE_REMARKS_AHEAD_RE = re.compile(r"\b(?:to|will) (?:deliver|give|make|offer) (?:[\w-]+ ){0,2}remarks\b|"
                                        r"\b(?:to|will) speak (?:on|about|at|to)\b", re.I)


def remarks_not_yet_given(title: str, summary: str = "") -> bool:
    """Dec 8, render 656: KXAN's "Abbott delivers remarks on border response amid wait for federal reimbursement" opened
    "Greg Abbott, in one of his last public appearances as governor of Texas, will deliver remarks at an Operation Lone Star
    (OLS) task force meeting east of San Antonio": filed ahead of the speech, its caption could only say that he was going to
    talk, and nothing of what he said or of the reimbursement. A headline that has the remarks given over a lead that says
    they will be is the schedule, not the news; the outlet's update, with what was said, can still come through. So is a
    headline that has them still to come ("LIVE: Abbott to deliver remarks on ...", render 661) over the same lead."""
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip())[0]
    t = title or ""
    return bool((_REMARKS_GIVEN_RE.search(t) or _HEADLINE_REMARKS_AHEAD_RE.search(t)) and _REMARKS_AHEAD_RE.search(lead))


# Dec 15, render 884: WFAA's YouTube "Today: Fort Worth police to provide an update on police shooting" (up at 6:21 am, five
# views, "Today: Fort Worth police to provide an update on the police shooting that killed a man in a mental health facility.")
# was drafted as a link for 8:08, four days after NBC 5's post on the Dec 11 shooting at the Camp Bowie Boulevard clinic: a
# morning-show line that officials will give an update says nothing new, and the update itself is the story when it comes.
# A headline with an update, briefing or news conference still to come, over a lead that has it still to come too, is the
# schedule, not the news; a lead with news in it ("Police on Monday identified the man ...") keeps the story
_UPDATE_AHEAD_RE = re.compile(
    r"\b(?:to|will|(?:is|are) (?:set|scheduled|expected|slated|planning) to|plans? to) "
    r"(?:provide|give|share|offer|release|deliver|hold) (?:(?:an?|the|new|more|latest|further) )*"
    r"(?:updates?|briefings?|press conferences?|news conferences?|media briefings?)\b", re.I)


def update_not_yet_given(title: str, summary: str = "") -> bool:
    """'Today: Fort Worth police to provide an update on police shooting' over 'Today: Fort Worth police to provide an update on
    the police shooting that killed a man in a mental health facility.' (Dec 15, render 884): the update is still to come, and
    nothing else is in it. With no lead, the headline is all there is."""
    text = (summary or "").strip()
    lead = re.split(r"(?<=[.!?])\s+", text)[0] if text else (title or "")
    return bool(_UPDATE_AHEAD_RE.search(title or "") and _UPDATE_AHEAD_RE.search(lead))


def archive_replay(title: str) -> bool:
    """'Watch the breaking news, coverage of President JFK's assassination in Dallas as it happened in 1963': a station's
    archive broadcast to watch on its site is history, not today's news, and has nothing to post but a link (Nov 22, KVUE)."""
    return bool(_ARCHIVE_RE.search((title or "").strip()))


_HOLIDAYS = r"thanksgiving|christmas|new year'?s|fourth of july|july 4(?:th)?|independence day|halloween|labor day|memorial day"
# the event is dated to a holiday's eve, or to the holiday itself or after it; "days before Thanksgiving" is true today
_HOLIDAY_EVE_RE = re.compile(rf"\b(?:the night before|the eve of)\s+({_HOLIDAYS})\b|\b({_HOLIDAYS})\s+eve\b", re.I)
# Dec 24, render 1249: NBC 5's "Two children died after firefighters rescued three minors from a burning home in Forney on
# Christmas Eve", dated that afternoon, was dropped as an old story: "on Christmas" was read without the "Eve" after it, as a
# death on a Christmas Day that had not come yet. "On Christmas Eve" and "after New Year's Eve" are dated to the eve
_HOLIDAY_ON_RE = re.compile(rf"\b(?:on|after|during|over|the day after)\s+({_HOLIDAYS})\b(?!\s+eve\b)|"
                            rf"\b({_HOLIDAYS})\s+(?:day|morning|night|weekend)\b", re.I)
_PAST_HARM_RE = re.compile(r"\b(?:were|was) (?:killed|shot|found|hurt|injured)\b|\b(?:killed|died|dies|stabbed|murdered|drowned|crashed)\b|"
                           r"\b(?:fatally shot|shot and killed|(?:man|woman|teen|boy|girl|person|people|officer|deputy|\d+) shot)\b", re.I)
_DATED_PAST_RE = re.compile(r"\b(?:years? (?:ago|after|later|since)|anniversary|last year|a year after|since 20\d\d|in 20\d\d)\b", re.I)


def _holiday_date(name: str, year: int) -> datetime | None:
    from datetime import date, timedelta
    n = name.lower().replace("’", "'")
    if n == "thanksgiving":
        first = date(year, 11, 1)
        d = first + timedelta(days=(3 - first.weekday()) % 7 + 21)          # fourth Thursday of November
    elif n == "christmas":
        d = date(year, 12, 25)
    elif n.startswith("new year"):
        d = date(year + 1, 1, 1)
    elif n in ("fourth of july", "july 4", "july 4th", "independence day"):
        d = date(year, 7, 4)
    elif n == "halloween":
        d = date(year, 10, 31)
    elif n == "labor day":
        first = date(year, 9, 1)
        d = first + timedelta(days=(0 - first.weekday()) % 7)               # first Monday of September
    elif n == "memorial day":
        last = date(year, 5, 31)
        d = last - timedelta(days=last.weekday())                           # last Monday of May
    else:
        return None
    return datetime(d.year, d.month, d.day)


def holiday_not_yet(title: str, summary: str, published: datetime | None) -> bool:
    """'Crash report details how Fort Worth CEO, two children were killed the night before Thanksgiving', dated Nov 23 2026
    (Thanksgiving is Nov 26): a death dated to a holiday that has not come yet this year happened in an earlier year. KENS 5's
    feed brought back its Nov 2023 story with a new date (Nov 23). Dated follow-ups ("a year after ...") are news."""
    from datetime import timedelta
    if published is None:
        return False
    text = f"{title or ''}. {summary or ''}"
    if _DATED_PAST_RE.search(text):
        return False
    now = published.replace(tzinfo=None)
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if not _PAST_HARM_RE.search(sentence):
            continue
        for regex, offset in ((_HOLIDAY_EVE_RE, 1), (_HOLIDAY_ON_RE, 0)):
            for m in regex.finditer(sentence):
                day = _holiday_date(m.group(1) or m.group(2), now.year)
                if day is None:
                    continue
                event = day - timedelta(days=offset)
                if now < event and (event - now).days <= 45:
                    return True
    return False


# Nov 23, Fort Worth Weekly: "Simple Ways To Enjoy The End Of A North Texas Summer" ("several weeks of triple digits to
# negotiate") dated the week of Thanksgiving: a piece about the season we are not in is evergreen filler or an old story
_SUMMER_NOW_RE = re.compile(r"\b(?:end of (?:a |the |this )?(?:\w+ ){0,2}summer|last (?:days|weeks) of summer|beat the(?: \w+)? heat|"
                            r"summer heat|survive (?:the )?(?:\w+ )?summer|weeks of triple digits)\b", re.I)
_WINTER_NOW_RE = re.compile(r"\b(?:end of (?:a |the |this )?(?:\w+ ){0,2}winter|survive (?:the )?(?:\w+ )?winter|"
                            r"stay warm this winter|winter weather tips)\b", re.I)


def out_of_season(title: str, summary: str, published: datetime | None) -> bool:
    """A summer-is-here piece from November to March, or a winter-is-here piece from June to August."""
    if published is None:
        return False
    text = f"{title or ''} {(summary or '')[:400]}"
    month = published.month
    return bool(month in (11, 12, 1, 2, 3) and _SUMMER_NOW_RE.search(text) or month in (6, 7, 8) and _WINTER_NOW_RE.search(text))


_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_RESULT_WORD = r"(?:win|won|wins|beat|beats|victory|loss|lost|defeat|defeated|fell|rout|routed|edged|upset|blowout)"
_RESULT_DAY_RE = re.compile(rf"\b{_RESULT_WORD}\b[^.!?]{{0,80}}?\b(?:on |last )?({'|'.join(_WEEKDAYS)})\b|"
                            rf"\b({'|'.join(_WEEKDAYS)})(?: night| afternoon)?(?:'s|’s)\s+[^.!?]{{0,30}}?\b{_RESULT_WORD}\b", re.I)


# Dec 23, render 1184: the AP's "Cooper Flagg has 29 points to lead Mavericks past Warriors without Curry" dated its game "on
# Tuesday night" and went on: "Flagg, coming off his 48-point masterpiece in a 128-107 win against Chicago on Saturday, shot 9
# for 17 ...". The Saturday win is the game before, and the recap of last night's game was dropped as four days old, from NBC
# 5's feed and from WFAA's page. The first dated result is the game the headline reports; one a team or player is coming off
# is the game before
_PREVIOUS_GAME_RE = re.compile(r"\b(?:coming off|coming out of|fresh off|on the heels of)\b[^.!?;]{0,80}$", re.I)


def stale_result(title: str, summary: str, now_local) -> bool:
    """A game result dated two or more days back: Nov 23 (a Monday), NBC 5's "No. 11 Texas Tech moves closer to another Big 12
    title game with win at Baylor" said "after Tech's 20-10 win over Baylor on Saturday". The next game's day ("visits Texas
    Tech on Thursday") has no result word beside it and does not count, and only the first dated result dates the game: a
    lead that puts the win "on Tuesday night" and recalls Saturday's game further on reports Tuesday's (render 1184)."""
    text = f"{title or ''}. {summary or ''}"
    for m in _RESULT_DAY_RE.finditer(text):
        if _PREVIOUS_GAME_RE.search(text[max(0, m.start() - 100):m.start()]):
            continue                              # "coming off his 48-point masterpiece in a 128-107 win ... on Saturday"
        at = m.start(1) if m.group(1) else m.start(2)
        before = text[max(0, at - 40):at]
        if m.group(1) and _FUTURE_DAY_RE.search(before) and not re.search(r"\b(?:past|last)\s+$", before):
            continue                              # "won the opener and will play again on Saturday" dates the next game
        day = (m.group(1) or m.group(2)).lower()
        return (now_local.weekday() - _WEEKDAYS.index(day)) % 7 >= 2
    # the headline reports the result and the lead dates the game with no result word beside the day (Nov 30, render 396)
    return old_game_recap(title, summary, now_local, now_local, days=2)


# Dec 6, render 585: NBC 5's (AP) "Indiana, Georgia, Wake Forest, Utah get CFP auto bids. Texas awaits word on bye or home
# game" ("... will go into Selection Sunday set to receive first-round byes") was drafted for 10:26 that Sunday, with the
# bracket it waits on due the same morning: a team waiting on Selection Sunday, read on that Sunday, is overtaken by the
# bracket itself, which is the story to post
_AWAITS_RE = re.compile(r"\b(?:awaits?|awaiting|waits? (?:on|for)|waiting (?:on|for)|sweats? out|sweating out|"
                        r"(?:learns?|learn|find out) (?:its|their) fate)\b", re.I)
_SELECTION_RE = re.compile(r"\bselection (?:sunday|day|show)\b", re.I)


# Dec 6, render 588: WFAA's (AP) "McCown, UTSA beat North Texas 38-37 to win American Conference championship, keep CFP hopes
# alive" (the lead: "to keep its hope for a berth in the College Football Playoff alive") was drafted at 11:42 for 12:31 that
# Sunday, when the same feeds already carried CBS Sports' "College Football Playoff bracket: Georgia, Utah, Notre Dame, Wake
# Forest earn byes ...": once the field is out, a hope kept alive for it is answered. Before the reveal it is still the night's
# result, and an NFL team's playoff hopes are not the College Football Playoff's
_HOPES_ALIVE_RE = re.compile(r"\b(?:keeps?|kept|keeping)\s+(?:[\w'’.&-]+\s+){0,3}?hopes?\s+alive\b|\bhopes?\s+(?:still\s+)?alive\b", re.I)
_CFP_RE = re.compile(r"\b(?:cfp|college football playoff)\b", re.I)
CFP_REVEAL_HOUR = 11       # the selection show starts at noon Eastern
# Dec 6, render 589: ESPN's "Sarkisian urges Texas to 'flush' frustrating SEC title loss, look ahead to CFP" (the coach's words
# after Saturday's loss) was drafted at 12:12 for 12:50 that Sunday, an hour after the field was out: a team looking ahead to the
# playoff, read once the bracket is out, is overtaken by the bracket, which says whom it plays. A headline that names the draw
# ("lands No. 6 seed", "will face Ohio State") is the bracket's own news
_LOOKS_AHEAD_RE = re.compile(r"\b(?:look(?:s|ing)? ahead|turns? (?:its |their |the )?(?:focus|attention|page)|"
                             r"shifts? (?:its |their |the )?focus|sets? (?:its |their )?sights|eyes|eyeing)\s+"
                             r"(?:to(?:ward)?s?\s+|on\s+)?(?:the\s+)?(?:cfp|college football playoff)\b", re.I)
_DRAW_RE = re.compile(r"\b(?:seed(?:s|ed)?|matchup|rematch|vs\.?|versus|bye|draws?|lands?|earns?|(?:will|to) (?:face|play|host|visit|meet))\b",
                      re.I)


def cfp_selection_day(now_local) -> bool:
    """The College Football Playoff's field is picked the Sunday after the first Saturday of December, the conference
    championship games (Dec 3 2023, Dec 8 2024, Dec 7 2025, Dec 6 2026); Sunday Dec 1 is still rivalry weekend."""
    return now_local.month == 12 and now_local.weekday() == 6 and 2 <= now_local.day <= 8


def waits_on_todays_selection(title: str, summary: str, now_local) -> bool:
    """'Texas awaits word on bye or home game' with a lead that names Selection Sunday, read on a Sunday: the selection is
    today, and the bracket answers the wait within hours. Saturday night it is still tomorrow's question. On the College
    Football Playoff's selection day, once the field is out, 'keep CFP hopes alive' and 'look ahead to CFP' are answered too."""
    if now_local.weekday() != 6:
        return False
    text = f"{title or ''} {(summary or '')[:700]}"
    if _AWAITS_RE.search(title or "") and _SELECTION_RE.search(text):
        return True
    return bool(cfp_selection_day(now_local) and now_local.hour >= CFP_REVEAL_HOUR and _CFP_RE.search(text)
                and (_HOPES_ALIVE_RE.search(title or "") or _AWAITS_RE.search(title or "")
                     or (_LOOKS_AHEAD_RE.search(title or "") and not _DRAW_RE.search(title or ""))))


def expert_commentary(title: str) -> bool:
    """'Medical ethicist weighs in on North Texas transplant case': an outside expert's opinion of a story, not the story
    (Nov 22: two outlets' versions reached review an hour apart)."""
    return bool(_EXPERT_RE.search(title or ""))


# Nov 26, render 284: the Fort Worth Report's "'Club Kid' Review: From dance beats to heartbeats, Jordan Firstman's vibrant and
# touching debut feature" reached the photo step: a critic's review of a named work is the critic's opinion, not news
_WORK_REVIEW_RE = re.compile(r"^(?:[‘'\"“][^’'\"”]{1,80}[’'\"”]\s+|(?:Movie|Film|Album|Book|Theater|Theatre|Concert|Restaurant|TV|"
                             r"Show|Stage|Music|Dining)\s+)[Rr]eview\s*[:|—–-]\s")


# Dec 4, render 521: CultureMap Fort Worth's "John Travolta stars in twisty new film about JFK assassination in Dallas" named no
# review in its headline; its link did ("/news/entertainment/november-1963-jfk-movie-review/")
# Dec 7, render 632: KXAN's "The New York Times plans to buy film review site Letterboxd for $330 million" (.../the-new-york-times-
# plans-to-buy-film-review-site-letterboxd-...) was dropped as a column: a review site, app or platform is a business, not a review
_REVIEW_URL_RE = re.compile(r"[/_-](?:movie|film|album|book|theater|theatre|concert|restaurant|tv|show|stage|music|dining|play|"
                            r"musical|series|record)[_-]reviews?(?:[/_.]|-(?!(?:sites?|apps?|platforms?|aggregators?|websites?|"
                            r"company|startup|service)(?:[/_.-]|$))|$)", re.I)


# Dec 7, render 630: the Fort Worth Business Press's "The Strategic Importance of the Chinook Block II" (a contributor's case for an
# Army helicopter program) waited in the pool as local business news for a picture; the headline names no column, but the feed
# files the item under "Opinion" (after "Featured"), and an opinion piece is a column whatever its headline says
_OPINION_TAGS = {"opinion", "opinions", "op-ed", "op-eds", "oped", "commentary", "commentaries", "editorial", "editorials", "column",
                 "columns", "columnist", "columnists", "guest column", "guest columns", "letters to the editor", "letter to the editor",
                 "viewpoint", "viewpoints"}


def opinion_section(tags) -> bool:
    """The feed itself files the item under Opinion, Commentary, Editorial or a column (any of its tags, not only the first)."""
    return any(str(t or "").strip().lower() in _OPINION_TAGS for t in (tags or ()))


# Dec 22, render 1160: Fort Worth Weekly's "When Ya Gotta Go" ("It's night out on the town ... not all bathrooms are created
# equal": a night out's women's restrooms) was drafted as local culture news with the library's downtown skyline. The Weekly
# files it under "Last Call", its nightlife column, as it files its food column under "Ate Day8 a Week": an outlet's named
# column is a column whatever its headline says. The names are the outlet's own (another outlet's "last call" tag may be a
# story about bar hours)
# Dec 24, render 1227: the Weekly's "Sports Rush: A Role For Bowls" ("I say that because it has historically been the case"), its
# sports column, filed under "Blotch", "sports" and "Sports Rush", reached the writer, which skipped its caption
_OUTLET_COLUMNS = {"fort worth weekly": {"last call", "ate day8 a week", "sports rush"}}


def outlet_column(source: str, tags) -> bool:
    """The feed files the item under one of the outlet's own named columns (the Weekly's "Last Call")."""
    columns = _OUTLET_COLUMNS.get((source or "").strip().lower())
    return bool(columns) and any(str(t or "").strip().lower() in columns for t in (tags or ()))


# Dec 9, render 698: the Fort Worth Report runs organizations' announcements word for word and files them under "Press Release"
# after the section ("Arts & Culture", "Press Release"): the Fort Worth Symphony Orchestra's "surpasses $4 million artistic
# excellence campaign goal" ("FORT WORTH, Texas (Dec. 9, 2026) — The Fort Worth Symphony Orchestra (FWSO) has surpassed ...") is
# the orchestra's own word, as the Cliburn's release the same day was. Sponsored content is an ad by its own label
_RELEASE_TAGS = {"press release", "press releases", "news release", "news releases", "sponsored", "sponsored content", "paid content",
                 "paid post", "partner content", "advertorial"}


def release_section(tags) -> bool:
    """The feed itself files the item under Press Release or as sponsored content (any of its tags, not only the first)."""
    return any(str(t or "").strip().lower() in _RELEASE_TAGS for t in (tags or ()))


# Dec 16, render 917: The Texas Tribune's "I requested Flock photos of my car to see how closely the cameras are watching. Here's
# what I learned." was drafted as Texas crime news: on the page's card the reporter's "I" and "my car" read as the page's own. A
# headline in the first person singular is a reporter's diary, a review, a deal or an essay ("I tried Apple's new indoor security
# camera", "My favorite albums of 2026", "I'm a High School Junior. ..."), never news we can post as ours. A quote somebody said
# ("'I just want justice': ...", "I was terrified, mother says") is news, and "I-35W", "I-20" are highways
_FIRST_PERSON_HEADLINE_RE = re.compile(r"^(?:I(?:'m|’m|'ve|’ve|'d|’d|'ll|’ll)?\s+[a-z]|My\s+[a-z])|"
                                       r"\b(?:[Hh]ere(?:'s|’s) what I|what I (?:learned|found|saw|discovered))\b")
_QUOTE_ATTRIBUTED_RE = re.compile(r",\s*(?:\w+\s+){0,4}(?:says|said|tells|told|recalls)\b", re.I)


# Dec 21, render 1128: NBC 5's "Jerry's next move will be subject of rife speculation; Cowboys miss playoffs again" (whether
# Jerry Jones fires his coach, and whether Bill Belichick is next: "any talk of the next move is nothing more than speculation")
# was drafted as sports news on a text card. A headline that announces speculation, rumors or chatter is about what people will
# guess, not what happened, and on the page it would spread the guessing; the news it trails (the playoffs missed) went out the
# day it happened
_SPECULATION_HEADLINE_RE = re.compile(r"\b(?:(?:subject|object|source|center|centre|focus) of (?:\w+ ){0,2}?(?:speculation|rumou?rs?|"
                                      r"conjecture)|speculation (?:surrounds|surrounding|swirls|swirling|mounts|mounting|grows|"
                                      r"growing|builds|abounds|intensifies|heats up|runs (?:wild|rampant)|is rampant|is rife)|"
                                      r"rumou?rs? (?:swirl|swirling|fly|flying|mount|mounting|abound|persist)|"
                                      r"(?:rampant|rife|wild|endless|idle) speculation)\b", re.I)


def speculation_headline(title: str) -> bool:
    """'Jerry's next move will be subject of rife speculation': the headline is about people guessing (render 1128)."""
    return bool(_SPECULATION_HEADLINE_RE.search(title or ""))


# Dec 22, render 1146: CBS Sports' "Jerry Jones drops telling hint about Brian Schottenheimer's future as Cowboys coach" was
# drafted as a sports text card whose caption said Jones' comments "raise questions about Brian Schottenheimer's Cowboys future
# and hint at Dallas' potential plans for its next head coach" and never said what Jones said: the piece reads his Tuesday radio
# interview as a decision already made ("it appears that he may have already made the decision") and argues with him ("Jones
# is, naturally, somewhat off base here"). A headline that says somebody dropped a hint, or calls a hint telling, cryptic or
# subtle, is the writer's reading of somebody's words: the words are the news, and a station's report of them stays. A straight
# "hints at" ("Jones hints at a coaching change"), "a hint of winter" and the clues police find are not this
_HINT_READING_RE = re.compile(
    r"\b(?:drops?|dropped|dropping)\s+(?:(?:a|an|another|some|more|the|his|her|their|its)\s+)?(?:[\w’'-]+\s+){0,2}?hints?\b"
    r"(?!\s+of\b)|"
    r"\b(?:telling|cryptic|subtle|not-so-subtle|ominous|revealing|intriguing|major|big|huge|massive|strong|clear)\s+hints?\b"
    r"(?!\s+of\b)", re.I)


def hint_reading(title: str) -> bool:
    """'Jerry Jones drops telling hint about Brian Schottenheimer's future as Cowboys coach': the writer's reading of somebody's
    words, not the words (render 1146)."""
    return bool(_HINT_READING_RE.search(title or ""))


# Dec 28, render 1398: NBC 5's copy of the AP's "Brian Schottenheimer's fate with Cowboys sounds sealed, but Jerry Jones isn't
# being specific" was drafted as a sports text card captioned "Jerry Jones won't get specific about Brian Schottenheimer after
# another Cowboys loss, but his comments only add to the speculation. Before the also-ran Dallas Cowboys played in primetime yet
# again, pregame commentary was rooted in the assumption that Brian Schottenheimer won't return as coach.": nobody had decided
# anything, the headline says the owner said nothing specific, and the card would have told the page's readers the coach's fate
# "sounds sealed". A sports headline that hedges somebody's fate or future as sealed or decided ("sounds", "seems", "appears",
# "looks") is the writer's reading of the signs, as a dropped hint is (render 1146); a firing, a decision or an owner's own words
# ("..., Jones says") are news, and so is a building's fate after a council vote, which is no sports story
_FATE_READING_RE = re.compile(r"\b(?:fate|future)\b[^.;:!?]{0,40}?\b(?:sounds?|seems?|appears?|looks?)\s+(?:to\s+be\s+)?"
                              r"(?:all\s+but\s+)?(?:sealed|settled|decided|doomed|determined)\b", re.I)


def fate_reading(title: str) -> bool:
    """'Brian Schottenheimer's fate with Cowboys sounds sealed, but Jerry Jones isn't being specific': the writer hedges
    somebody's fate as decided; a headline attributed to somebody (", Jones says") is that person's words (render 1398)."""
    t = title or ""
    return bool(_FATE_READING_RE.search(t)) and not _QUOTE_ATTRIBUTED_RE.search(t)


# Dec 29, render 1445: ESPN's "Bears' Johnson 'not happy with what I saw' on Franklin play that injured Monangai" was dropped as
# the writer's first person: the "I" is the coach's, inside his quoted words. A quoted span (curly or straight quotes; an
# apostrophe inside a word, as in "didn't" or "Bears'", is not a quote mark) is somebody else's voice
_QUOTED_WORDS_RE = re.compile(r"“[^”]{1,200}”|\"[^\"]{1,200}\"|‘(?:[^’]|(?<=\w)’(?=\w)){1,160}’(?!\w)|"
                              r"(?:(?<=\s)|^|(?<=[(\[]))'(?=\w)(?:[^'\n]|(?<=\w)'(?=\w)){1,160}?(?<=[\w.!?,])'(?=[\s,.:;!?)\]]|$)")


def first_person_headline(title: str) -> bool:
    """'I requested Flock photos of my car ...', 'My favorite albums of 2026': the writer's own first person, which the page's
    card would make the page's. An attributed quote ('I was terrified,' mother says) is somebody's words, not the writer's,
    and so is a quoted span inside the headline (Bears' Johnson 'not happy with what I saw')."""
    t = (title or "").strip()
    if _QUOTE_ATTRIBUTED_RE.search(t):
        return False
    return bool(_FIRST_PERSON_HEADLINE_RE.search(_QUOTED_WORDS_RE.sub(" ", t).strip()))


# Dec 16, render 932: Texas Monthly's "Texas’s Right-Wing Billionaire Bully Now Wants to Play Nice With Dems" was drafted as Texas
# politics news, its caption the writer's taunt ("The election was so bad for the GOP, even Tim Dunn has become a RINO", "the blue
# midterm tsunami"): a headline that calls a public figure a name ("Billionaire Bully") or a lead that uses a partisan slur in
# the writer's own voice (RINO, libtard, wingnut) is a column's rhetoric, never news we can post as ours. The same word quoted
# from somebody ("Texas GOP leaders tell party to drop the “RINO” attacks") is news, and so is a school's bully
_EPITHET_HEAD_RE = re.compile(r"\b(?:billionaire|tycoon|mogul|megadonor|donor|governor|senator|lawmaker|politician|mayor|president|"
                              r"speaker|commissioner|congress(?:man|woman)|candidate|official)s?\s+(?:bull(?:y|ies)|crooks?|clowns?|"
                              r"grifters?|hucksters?|demagogues?|thugs?|stooges?|puppets?|puppet ?masters?|bigots?)\b", re.I)
_PARTISAN_SLUR_RE = re.compile(r"\bRINOs?\b|\b(?i:libtards?|leftards?|wingnuts?|moonbats?|MAGA cult(?:ists?)?|commies)\b")
_QUOTED_SPAN_RE = re.compile(r"“[^”]{0,200}”|\"[^\"]{0,200}\"|‘[^’]{0,80}’(?!\w)")


def partisan_voice(title: str, summary: str = "") -> bool:
    """'Texas’s Right-Wing Billionaire Bully ...', '... even Tim Dunn has become a RINO': the writer's own name-calling, which
    is a column's rhetoric. A slur somebody else said, in quotation marks, is news (Dec 16, render 932)."""
    head = _QUOTED_SPAN_RE.sub(" ", title or "")
    lead = " ".join(re.split(r"(?<=[.!?])\s+", (summary or "").strip())[:2])
    return bool(_EPITHET_HEAD_RE.search(head) or _PARTISAN_SLUR_RE.search(f"{head} {_QUOTED_SPAN_RE.sub(' ', lead)}"))


# Dec 16, render 918: Deadline's "‘Avengers: Doomsday’: What The Critics Are Saying About Marvel’s Multiverse Return" was drafted
# as national culture news, its caption the critics' verdict ("tough reading for Marvel execs", "the comic book flick") over a
# photo of replica Marvel props on a fan-convention table in Bari, Italy. A roundup of critics' reviews is their opinion, as one
# review is: "‘Avengers: Doomsday’ Reviews: Here’s What Critics Are Saying", "The reviews are in for ...", "review roundup", a
# "Rotten Tomatoes score", "Critics Pick the Best Films of 2026". A critics' group's awards ("New York Film Critics Circle Picks
# ...", "Critics Choice Awards nominations") are news, and so are a school's "performance reviews are in" and the critically
# injured. "What critics say" about a budget or a bill means its opponents, which is news: a roundup needs a work named with it
# (a quoted title leading the headline, a film, an album, an episode)
_CRITICS_ROUNDUP_RE = re.compile(
    r"\bwhat (?:the )?reviewers (?:are saying|say|think)\b|(?:^|\bthe |[’'\"”]\s+)(?:first |early )?reviews are in"
    r"(?:\s*[:,.!—–-]|\s+for\b|\s*$)|\breviews? round-?ups?\b|\brotten tomatoes score\b|"
    r"\bcritics (?:pick|picks|choose|rank) the (?:best|top|worst)\b|^[‘'\"“][^’'\"”]{1,80}[’'\"”]\s+(?:first |early )?reviews\s*[:|—–-]\s",
    re.I)
_WHAT_CRITICS_SAY_RE = re.compile(r"\bwhat (?:the )?critics (?:are saying|say|think)\b", re.I)
_NAMED_WORK_RE = re.compile(r"^[‘“\"'][^’”\"']{2,80}[’”\"']|\b(?:film|movie|album|sequel|episode|musical|novel|miniseries|tv series|"
                            r"video game|premiere)s?\b", re.I)


def critics_roundup(title: str) -> bool:
    """'‘Avengers: Doomsday’: What The Critics Are Saying ...', 'The reviews are in for ...': the critics' verdict on a work,
    which is their opinion, not news."""
    t = (title or "").strip()
    return bool(_CRITICS_ROUNDUP_RE.search(t) or (_WHAT_CRITICS_SAY_RE.search(t) and _NAMED_WORK_RE.search(t)))


def column_label(title: str, url: str = "") -> bool:
    """"Bob on Business: Biz in the front, party in the back ...", "Opinion: ...": a column speaks in its writer's voice, which is
    not a caption we can post as news. So does a critic's review of a film, a show or a restaurant, in its headline or its link,
    a roundup of what the critics are saying, and a writer's named feature ("Trotter's Trends: ...", "Snyder's Soapbox: ...")."""
    t = (title or "").strip()
    return bool(_COLUMN_RE.match(t) or _NAMED_COLUMN_RE.match(t) or _WORK_REVIEW_RE.match(t) or critics_roundup(t)
                or _SATIRE_AWARDS_RE.search(t) or _REVIEW_URL_RE.search(url or ""))


# Dec 16, render 938: the Fort Worth Report's "Antique accordion brings Fort Worth musician closer to his roots" carried no
# column label in its headline, its link or its feed's tags ("Arts & Culture", "music", "The Soundcheck"), but its page opens
# "Welcome to The Soundcheck, a biweekly music column keeping you in the loop on what's happening across the Tarrant music
# scene." The writer cut that line as boilerplate and kept the columnist's voice ("The accordion has a sound that is hard to
# mistake — bright, expressive and impossible to ignore. ... But traditions don't survive on nostalgia alone."), and the draft
# went to the session for 4:56 pm. A piece that introduces itself as a column is one, whatever its headline says. Only the
# piece's own words count ("Welcome to ..., a biweekly music column", "In this week's column", "X is a monthly column"): a
# news story that mentions someone's column ("the mayor wrote in her weekly column") is still news
_COLUMN_FREQ = r"(?:bi-?weekly|weekly|bi-?monthly|semi-?monthly|twice-monthly|monthly|regular|recurring|occasional|new|newest)"
_COLUMN_INTRO_RE = re.compile(
    r"\bwelcome (?:back )?to\b[^.!?]{0,80}?,\s*(?:a|an|our|the)\s+(?:[\w&’'-]+\s+){0,3}column\b|"
    r"\b(?:in |for )?this (?:" + _COLUMN_FREQ + r"\s+(?:[\w&’'-]+\s+){0,2}|week[’']s |month[’']s )column\b|"
    r"\bis (?:a|an|our) " + _COLUMN_FREQ + r"\s+(?:[\w&’'-]+\s+){0,2}column\b", re.I)


def column_intro(summary: str) -> bool:
    """'Welcome to The Soundcheck, a biweekly music column ...', 'In this week's column, ...', 'Bob on Business is a weekly
    column ...': the piece's lead introduces it as a column (Dec 16, render 938)."""
    return bool(_COLUMN_INTRO_RE.search((summary or "")[:700]))


# Dec 20, render 1056: CBS Sports' "Miami overcomes controversial calls to beat Texas Tech in wild College Football Playoff
# finish" was drafted as a Texas sports text card whose caption said, in the page's voice, "Full disclosure: We had a story
# prepared about Miami losing to Texas Tech on a controversial fumble ruling" and called the win "a testament to the resilience
# of the entire Miami program". A writer who talks about the writer's own newsroom ("full disclosure", "we had a story
# prepared") is writing a column, and on our page that "we" would be ours. Only the lead counts, outside quotation marks: a
# coach's quoted "we", "Here's what we know" and a sponsor's "Disclosure:" line at a story's end are news
_NEWSROOM_VOICE_RE = re.compile(
    r"\bfull disclosure\b|\bwe(?:['’]d| had)(?: already)?(?: had)? (?:a |the |our )?(?:story|stories|column|piece|article|"
    r"obituary|headline|take|recap)s? (?:prepared|written|drafted|ready|lined up|filed)\b", re.I)
# Dec 21, render 1124: ESPN's running "Bowl MVPs: Texas State's Torrance Burgess Jr. mashes WMU for 4 TDs in Potato Bowl" opened
# "Our college football experts will pick MVPs from all 37 non-playoff bowl games. ... We'll pick MVPs from each of the 37 bowl
# games ...", and the caption carried both lines: the outlet's own panel making its picks is a picks column, and on our page
# that "our" and "we" would be ours. A station's "our crews" or "our meteorologists" covering the news stay news
_PANEL_VOICE_RE = re.compile(
    r"\bour (?:[\w-]+ ){0,3}(?:experts|analysts|insiders|panel|panelists|columnists|editors)\b|"
    r"\bwe['’]ll (?:pick|predict|rank|grade|name|select|choose)\b", re.I)


def newsroom_voice(summary: str) -> bool:
    """'Full disclosure: We had a story prepared about Miami losing ...': the writer's own newsroom in the lead's first three
    sentences, outside quotation marks, which is a column's voice (Dec 20, render 1056); so is the outlet's own panel making its
    picks: 'Our college football experts will pick MVPs ...', "We'll pick MVPs from each of the 37 bowl games" (render 1124)."""
    lead = _QUOTED_SPAN_RE.sub(" ", " ".join(re.split(r"(?<=[.!?])\s+", (summary or "").strip())[:3]))
    return bool(_NEWSROOM_VOICE_RE.search(lead) or _PANEL_VOICE_RE.search(lead))


# Dec 28, render 1378: NBC 5's copy of the AP's "Manning shakes off the scrutiny and has Texas in the CFP quarterfinals vs.
# Deacs" was drafted as a Texas sports text card captioned "Arch Manning has brilliantly led comebacks, mindlessly thrown
# interceptions, and sometimes held the ball longer than advisable. Among the things that can’t be questioned are his toughness
# and resolve.": a writer's verdict on a player in the writer's own voice, which on our page would be ours, and the matchup it
# previews (Texas and Wake Forest at the Rose Bowl on Jan. 1) had been set since Dec 19. A lead that grades someone in the
# writer's voice is a column's rhetoric; a coach's quoted verdict, or a quarterback who "led" a comeback, is news
_VERDICT_VOICE_RE = re.compile(
    r"\b(?:brilliantly|mindlessly|masterfully|bafflingly|maddeningly)\s+(?:led|thrown|threw|throws|played|plays|handled|managed|"
    r"coached|called|executed|squandered|blown|blew)\b|"
    r"\b(?:can[’']?t|cannot|can not) be questioned\b|\bthere(?:['’]s| is) no (?:denying|doubting)\b|\bmake no mistake\b|"
    r"\blove (?:him|her|them) or hate (?:him|her|them)\b|"
    # Dec 29, render 1416: Texas Monthly's "Texas Republicans Are Spending Their Last Weeks in Office Doling Out Favors to Big
    # Corporations" was drafted as a Texas politics card under the governor's portrait, captioned "Corruption was a major issue
    # in the midterm elections. Greg Abbott and others are doing their best to prove their anti-corruption critics right.": a
    # writer saying someone proves the critics right is the writer's verdict, and on our page it would be ours
    r"\bprov(?:e|es|ed|ing) (?:their|his|her|its|the) (?:[\w-]+ ){0,2}critics right\b", re.I)


def verdict_voice(summary: str) -> bool:
    """'Arch Manning has brilliantly led comebacks, mindlessly thrown interceptions ...', 'Among the things that can’t be
    questioned are his toughness and resolve.': the lead's first three sentences, outside quotation marks, grade someone in the
    writer's own voice (Dec 28, render 1378)."""
    lead = _QUOTED_SPAN_RE.sub(" ", " ".join(re.split(r"(?<=[.!?])\s+", (summary or "").strip())[:3]))
    return bool(_VERDICT_VOICE_RE.search(lead))


OTHER_METRO_STATIONS = ("kvue", "kxan", "keye", "khou", "ktrk", "kprc", "kens", "ksat", "woai", "kiii", "kris", "kcen", "kwtx", "kxxv",
                        "kbtx", "kfdx", "kltv", "ktxs", "kgns", "kfox", "ktsm", "kvia", "kcbd", "klbk", "kamr", "kfda", "kavu", "kwes")


# Dec 28, render 1404: KXAN's "Sarkisian emphasizes ball security with heavy rain in Rose Bowl forecast" (kxan.com/sports-general/
# horns-report/...-in-rose-bowl-forecast/: the Longhorns' coach before Friday's game) was dropped as another metro's forecast for
# the slug's last word: a page in the station's sports section is a game story, whatever weather it mentions
_SPORTS_PAGE_RE = re.compile(r"/(?:sports?|sports-[a-z-]+|horns-report|high-school-sports)(?=/)", re.I)


def other_metro_forecast(source: str, title: str, url: str) -> bool:
    """A station's rolling forecast page ("Forecast: What to expect across Texas as Thanksgiving travel gets underway" on
    kvue.com/.../austin-weather-central-texas-forecast) is that metro's weather however the headline is worded; ours comes
    from the NWS Fort Worth office and the DFW stations."""
    src = (source or "").lower()
    if not any(s in src for s in OTHER_METRO_STATIONS):
        return False
    t = (title or "").lower().strip()
    u = (url or "").lower()
    if _SPORTS_PAGE_RE.search(urlsplit(u).path) and "/weather/" not in u:
        return False                    # the sports desk's game story (render 1404)
    return t.startswith("forecast") or "/forecast" in u or "-forecast" in u or "/weather/" in u


# Dec 29, render 1413: WFAA Sports' "What kind of weather should the traveling Longhorns fans expect at the 2027 Rose Bowl?"
# (wfaa.com/article/sports/ncaa/weather-forecast-texas-longhorns-2027-rose-bowl/: "Rain is possible on New Year's Eve in
# Pasadena, but it's expected to clear up for the big game") was filed as a Texas sports story under the render 1404 rule and
# drafted as a text card: a headline that is the weather for a game played far from here is that city's forecast, whichever
# team is playing. A coach or a betting line talking about the weather ("Sarkisian emphasizes ball security with heavy rain in
# Rose Bowl forecast") is still the game's story, and a forecast for a game at home is our weather
_GAME_WORDS = r"(?:bowl|games?|kickoff|kick-off|tailgat\w*|playoffs?|quarterfinals?|semifinals?|title game|championship game)"
# Dec 30, render 1462: KXAN's "Rain or shine: Texas Longhorn fans prepare for rainy Rose Bowl 2027" ("Longhorns headed to
# Southern California will need to pack more than just their burnt orange for the Rose Bowl") neither asked about the weather
# nor named a forecast, so it passed as a Texas sports story and was drafted as a text card: fans getting ready, packing or
# bracing for the weather at a game played far from here is that city's weather too. The team getting ready for it ("Texas
# prepares for rainy Rose Bowl") is still the game's story, as a coach on the weather is
_GAME_WEATHER_WORDS = (r"(?:rain(?:y|-soaked|-drenched)?|soggy|wet|stormy|storms?|snowy?|icy|windy|wintry|frigid|freezing|"
                       r"chilly|cold|drizzl(?:e|y))")
_GAME_FORECAST_RES = (
    re.compile(r"^(?:what|which)(?:'s| is)? (?:the )?(?:kind of |type of |sort of )?weather\b.*\b" + _GAME_WORDS + r"\b", re.I),
    re.compile(r"^(?:an? |the )?(?:early |updated |latest |first |final |extended |game[- ]?day )?(?:weather )?(?:forecast|outlook)s? "
               r"(?:for|at|in|ahead of)\b.*\b" + _GAME_WORDS + r"\b", re.I),
    re.compile(r"^(?:\S+\s+){0,4}?" + _GAME_WORDS + r"\s+(?:weather\s+)?(?:forecast|weather|outlook)\b", re.I),
    re.compile(r"^(?:will it|will the weather|how (?:cold|hot|wet|warm|rainy) will it)\b.*\b" + _GAME_WORDS + r"\b", re.I),
    re.compile(r"\bfans?\b(?:\s+\S+){0,3}?\s+(?:prepar\w*|brac\w*|pack\w*|gear(?:s|ing)?\s+up|get(?:s|ting)?\s+ready)"
               r"(?:\s+\S+){0,3}?\s+for\s+(?:an?\s+|the\s+)?(?:possibly\s+|potentially\s+|likely\s+|very\s+)?"
               + _GAME_WEATHER_WORDS + r"\b[^.?!:;]{0,40}?\b" + _GAME_WORDS + r"\b", re.I),             # render 1462
)
# where the game is: a bowl played away from the Metroplex (not the Cotton, First Responder, Armed Forces or Frisco Bowl), fans
# travelling to it, or "in <a place>"
_AWAY_GAME_RE = re.compile(r"\b(?:travel(?:l)?ing|travels? to|road (?:game|trip)|away game)\b", re.I)
_BOWL_RE = re.compile(r"\b([a-z][\w'’.&-]*)\s+bowl\b", re.I)
_HOME_BOWLS = ("cotton", "responder", "forces", "frisco")
_IN_PLACE_RE = re.compile(r"\b(?:in|at) (?!(?:January|February|March|April|May|June|July|August|September|October|November|"
                          r"December|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|New Year|Christmas)\b)[A-Z][a-z]+")
_HOME_GAME_PLACES = ("dallas", "frisco", "irving", "plano", "denton", "mckinney", "garland", "grand prairie", "at&t stadium",
                     "globe life", "cotton bowl", "amon carter", "dickies arena", "fair park", "texas motor speedway",
                     "toyota stadium", "american airlines center")


def away_game_forecast(title: str, summary: str = "") -> bool:
    """'What kind of weather should the traveling Longhorns fans expect at the 2027 Rose Bowl?', 'Early forecast for the 2026
    Rose Bowl game', 'Texas Longhorn fans prepare for rainy Rose Bowl 2027': the headline is the weather for a game, the game
    is played somewhere else, and neither the headline nor its teaser names a place of ours (renders 1413, 1462)."""
    t = (title or "").strip()
    if not any(rx.search(t) for rx in _GAME_FORECAST_RES):
        return False
    text = f"{t} {summary or ''}"
    low = text.lower()
    if any(re.search(r"\b" + re.escape(p) + r"\b", low) for p in _OUR_TITLE_PLACES + TARRANT_SIDE_WORDS + _HOME_GAME_PLACES):
        return False
    return bool(_AWAY_GAME_RE.search(text) or _IN_PLACE_RE.search(text)
                or any(m.group(1).lower() not in _HOME_BOWLS for m in _BOWL_RE.finditer(text)))


# Dec 31, render 1477: ESPN's "Rose Parade postponed in historic first; Wake-Texas CFP quarterfinal remains on" was drafted as a
# Texas sports text card, and KXAN's "Rose Parade postponed due to severe weather; Texas-Wake Forest game still on schedule"
# waited behind it, while CBS Sports' "2027 Rose Bowl Game weather update: Parade postponed amid severe storm threat, CFP game
# still on" was dropped as another region's weather (render 1413 rule): a parade in Pasadena called off by a California storm is
# Pasadena's news, and a game that "remains on" is no news of the game. An event far from here postponed or called off while the
# game is still on is that city's news. The game itself postponed, moved or delayed is the game's story, and an event of ours
# called off is ours
_PARADE_RE = re.compile(r"\b([a-z][\w'’.&-]*)\s+parade\b", re.I)
# the parades of our own calendar, named without a city: a Christmas or holiday parade, the Stock Show's, Juneteenth's, MLK's,
# Pride's, the Veterans Day parade
_HOME_PARADES = ("christmas", "holiday", "show", "stockyards", "juneteenth", "mlk", "pride", "veterans", "a", "the")
_CALLED_OFF_RE = re.compile(r"\b(?:postpone[sd]?|postponing|postponements?|cancel(?:l)?(?:ed|s)?|cancel(?:l)?ations?|called\s+off|"
                            r"calls?\s+off|rained\s+out|scrapped|scraps)\b", re.I)
_GAME_STILL_ON_RE = re.compile(r"\b(?:games?|bowl(?:\s+game)?|quarterfinals?|semifinals?|matchup|kickoff|showdown)\s+"
                               r"(?:(?:is|will\s+be|will)\s+)?(?:still\s+on\b|remains?\s+on\b|still\s+a\s+go\b|(?:still\s+)?on\s+schedule\b|"
                               r"still\s+(?:set|scheduled|planned|happening)\b|(?:goes|will\s+go)\s+on\b|unaffected\b|not\s+affected\b|"
                               r"(?:played\s+)?as\s+(?:scheduled|planned)\b|proceeds?\b|to\s+proceed\b)", re.I)


def event_called_off_elsewhere(title: str, summary: str = "") -> bool:
    """'Rose Parade postponed in historic first; Wake-Texas CFP quarterfinal remains on', 'Rose Parade postponed due to severe
    weather; Texas-Wake Forest game still on schedule': something called off in the headline, the game still on, and the
    event far from here, as a forecast for a game played elsewhere is (render 1477)."""
    t = title or ""
    on = _GAME_STILL_ON_RE.search(t)
    off = _CALLED_OFF_RE.search(t)
    if not on or not off or on.start() <= off.start() < on.end():
        return False
    text = f"{t} {summary or ''}"
    low = text.lower()
    if any(re.search(r"\b" + re.escape(p) + r"\b", low) for p in _OUR_TITLE_PLACES + TARRANT_SIDE_WORDS + _HOME_GAME_PLACES):
        return False
    return bool(_AWAY_GAME_RE.search(text) or _IN_PLACE_RE.search(text)
                or any(m.group(1).lower() not in _HOME_BOWLS for m in _BOWL_RE.finditer(text))
                or any(m.group(1).lower() not in _HOME_PARADES for m in _PARADE_RE.finditer(text)))


# Nov 26, render 264: FOX 4's "Top Dallas Police spokesperson reinstated after public integrity investigation" (a crime text
# card): another DFW city's officials, hires, leaves and votes are that city's news. A crime there is still a crime story.
# Dec 6, render 576: CBS News Texas's "Former Dallas mayors Laura Miller, Tom Leppert weigh in on the Mavericks arena development
# deal" (their views on the city's $3.2 billion arena-and-City-Hall deal, from a politics show) was drafted as a sports text
# card: "mayor" never matched "mayors". The plural is the same office.
# Dec 9, render 684: NBC 5's "Dallas taxpayers could be on hook for nearly $2B under Mavs arena deal: economists" (what the City of
# Dallas's arena subsidy may cost its taxpayers) was drafted as a sports text card: a city's taxpayers and its public subsidies are
# its government's business. The deal itself ("Dallas advances $3.2 billion Mavericks arena deal downtown") names neither and stays
_DFW_CIVIC_RE = re.compile(r"\b(?:mayors?|mayor pro tem|city council|council ?(?:members?|man|men|woman|women)|city managers?|"
                           r"police chiefs?|fire chiefs?|spokes(?:persons?|people|man|men|woman|women)|public integrity|reinstated|"
                           r"placed on (?:administrative )?leave|isd board|school board|trustees|county judges?|commissioners court|"
                           r"city hall|zoning|city budget|tax rate|bond election|taxpayers?|taxpayer[- ](?:funded|money|dollars)|"
                           r"public (?:subsid(?:y|ies)|financing|funding|money|dollars)|"
                           # Dec 11, render 750: CBS News Texas's "Dallas Christmas display sparks First Amendment debate over
                           # new city permit ordinance" (the Dallas City Council's 9-5 vote on permits for displays that draw
                           # crowds) was drafted as DFW politics: a city's ordinances and permits are its government's business
                           r"ordinances?|city permits?)\b", re.I)


# Dec 11, render 749: FOX 4's "Irving leaders tables idea of letting residents decide on city-wide gambling ban" (lead: "Irving City
# Council chose not to put a potential gambling ban in the city onto a ballot next year as the possibility of legal gambling in
# Texas looms in the next state legislature") was drafted as Texas politics with the Capitol: "Texas" and "legislature" in the
# lead made it statewide, and a city's leaders, council or voters as the headline's subject named no office the civic words
# knew. Another DFW city's leaders deciding its ballot are that city's government, whichever tier its backdrop scores
_CITY_BODY_SUBJECT_FMT = r"\b(?:{places})(?:'s|’s)?\s+(?:city\s+|town\s+)?(?:leaders|council|councilmembers|voters)\b"
# Dec 25, render 1257: WFAA's "Irving residents petitioning to give voters a say in whether to allow gambling in their city" (a
# petition to put a casino ban on Irving's May ballot) is Irving's ballot as much as its council's vote on one (render 749):
# another DFW city's residents petitioning, or gathering signatures, are asking their own city hall or its voters
_CITY_PETITION_FMT = (r"\b(?:{places})(?:'s|’s)?\s+(?:residents|neighbors|citizens|homeowners|voters)\s+(?:are\s+|launch\s+(?:an?\s+)?)?"
                      r"(?:petition(?:s|ed|ing)?|gather(?:s|ed|ing)?\s+signatures|collect(?:s|ed|ing)?\s+signatures|"
                      r"sign(?:s|ed|ing)?\s+(?:an?\s+)?petition)\b")

# Dec 11, render 767: WFAA's "Dallas launches executive team to spearhead downtown sports district with Mavericks" (lead: "City
# Manager Tolbert announced the creation of Dallas' NEXT Executive Delivery Team, who'll lead development of the downtown sports and
# entertainment district"), from the station's sports feed, was drafted as a DFW sports text card: the team's name made it sports,
# and the headline's subject is the City of Dallas setting up a team of its own staff. Another DFW city launching, forming or
# naming a team, task force, office or committee of its own is that city's government, whatever the unit is for. The arena deal
# itself ("Dallas advances $3.2 billion Mavericks arena deal downtown") sets up nothing and stays; so does a team's "special teams"
# coach or "front office"
_CITY_UNIT_KIND = (r"(?:executive|delivery|leadership|management|response|project|transition|steering|oversight|advisory|planning|"
                   r"review|citizens?(?:'|’)?|blue[- ]ribbon)\s+")
_CITY_UNIT = (r"(?:" + _CITY_UNIT_KIND + r")+(?:teams?|panels?|boards?|councils?)|"
              r"(?:" + _CITY_UNIT_KIND + r")*(?:task ?forces?|offices?|departments?|divisions?|committees?|commissions?|"
              r"working groups?|cabinets?)")
_CITY_SETS_UP_FMT = (r"\b(?:{places})\s+(?:launch(?:es|ed)?|creat(?:es|ed)|forms?|formed|establish(?:es|ed)|sets? up|unveils?|"
                     r"unveiled|names?|named|appoints?|appointed|assembles?|assembled|stands? up)\s+"
                     r"(?:(?:an?|the|its|new|own|city|\d+-member)\s+)*(?:" + _CITY_UNIT + r")\b")

# Dec 17, render 971: FOX 4's "Dallas could sell undeveloped Red Bird property meant for homeless housing for millions in losses"
# (land the City of Dallas bought for permanent housing that was never built) was drafted as DFW business, with a photo of birds:
# the headline's subject is the City of Dallas as a landowner, and no civic word matched. Another DFW city buying, selling or
# leasing its own land or buildings is that city's government. A company, a team or a family there buying land ("Dallas developer
# buys ...", "Jerry Jones' firm buys ...") is not the city, and the city's name must be the one doing it
_CITY_LAND_FMT = (r"\b(?:{places})(?:'s|’s)?\s+(?:(?:could|may|might|will|would|to|plans? to|wants? to|votes? to|moves? to|"
                  r"looks? to|agrees? to|set to|poised to|considers?|considering)\s+)?"
                  r"(?:sells?|sold|selling|buys?|bought|buying|purchases?|purchased|purchasing|leases?|leased|leasing|"
                  r"acquires?|acquired|acquiring|offloads?|unloads?)\s+(?:[\w'’$.,-]+\s+){{0,4}}?"
                  r"(?:property|properties|land|acres?|acreage|lots?|sites?|parcels?|buildings?|hotels?|motels?)\b")

# Dec 15, render 889: NBC 5's "Cedar Hill ISD to close three schools amid declining enrollment, budget shortfall" (the board's vote
# to merge Coleman Middle School, Highlands Elementary and Lake Ridge Elementary into other campuses in 2027-28) was drafted for
# 11:28 am as Texas community news with a school bus: "the latest North Texas school district" in its lead scored it as Texas
# news, past the checks for another DFW city's community feature, and the headline named the district, not its board. Another
# DFW city's school district closing, merging or rezoning its schools, balancing its budget, cutting staff or choosing a
# superintendent is that district's government, as its board's vote is (Irving ISD's ten closures and Dallas ISD's six never
# went out); a headline that names one of our cities or districts, or the region, stays
_OTHER_DISTRICT_FMT = r"\b(?:{places})\s+(?:isd|independent school district|school district|public schools)\b"
_DISTRICT_ACTION_RE = re.compile(
    r"\b(?:clos(?:e|es|ed|ing)\s+(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|a third of|half of|several|more|"
    r"its|the|some)\s+)?(?:\w+\s+)?(?:schools?|campus(?:es)?|elementar(?:y|ies))|to close|closing|closures?|consolidat\w*|"
    r"merg(?:e|es|ed|ing|ers?)|realign\w*|rezon\w*|redistrict\w*|boundar(?:y|ies)|attendance zones?|budgets?|shortfalls?|"
    r"deficits?|layoffs?|lay(?:s|ing)? off|reductions? in force|staff (?:cuts|reductions)|"
    r"bond (?:elections?|packages?|proposals?|programs?)|superintendents?|start times?|enrollment)\b", re.I)


# Dec 24, render 1238: WFAA's "City of Dallas opens inclement weather shelter Christmas Eve as temperatures fall" was drafted as a
# DFW weather text card for 3:25 pm: where and when Dallas takes people in from the cold is a service for Dallas's residents, as
# its park's new splash pad is. Another DFW city or county opening, activating, adding or closing a shelter, a warming or cooling
# center, a library, a rec center or a pool is that city's government. Fort Worth's own shelter ("City prepared to provide
# emergency overflow shelter in cold weather", Dec 23) and "North Texas cities open warming centers" stay
_CITY_SERVICE = (r"(?:(?:inclement[- ]weather|cold[- ]weather|severe[- ]weather|extreme[- ]weather|emergency|overflow|overnight|"
                 r"temporary|warming|cooling|homeless|winter|additional|extra|new|more|two|three|four|\d+)\s+)*"
                 r"(?:shelters?|warming (?:centers?|stations?|sites?)|cooling (?:centers?|stations?|sites?)|"
                 r"rec(?:reation)? centers?|(?:branch )?librar(?:y|ies)|pools?|aquatic centers?|splash pads?)")
_CITY_OPENS_SERVICE_FMT = (r"\b(?:city of\s+)?(?:{places})(?:'s|’s)?\s+(?:(?:city|county)\s+)?(?:(?:to|will|plans? to)\s+)?"
                           r"(?:opens?|opened|opening|activates?|activated|activating|reopens?|reopened|closes?|closed|closing|"
                           r"adds?|added|adding)\s+(?:(?:an?|the|its|their)\s+)?" + _CITY_SERVICE + r"\b")

# Dec 30, render 1471: CBS News Texas's "Dallas Police discuss New Year's Eve safety efforts, guidance for citizens" waited as DFW
# crime, one gap fill from a text card, while NBC 5's "Dallas officials discuss New Year's Eve safety plan: What to know" (the
# city manager's press conference on crowds and traffic around the Trinity River bridges) was dropped as another city's traffic:
# one city hall's plan for its own holiday crowds, read two ways. Where another DFW city's police, firefighters or leaders will
# be, which of its streets close and what it asks of its residents on a holiday or at a big event is that city's government, as
# its cold-weather shelter is (render 1238). Fort Worth's own appeal ("Fort Worth police urge New Year's revelers to avoid
# celebratory gunfire", posted at 12:41 pm) and the region's ("North Texas police ...") stay, and so does a crime on the night
_CITY_SAFETY_BODY = (r"(?:city\s+)?(?:police(?:\s+department)?|pd|police chief|officials|city officials|leaders|city leaders|"
                     r"fire(?:\s+department)?|fire[- ]rescue|firefighters|city manager|emergency management|marshals?)")
_CITY_SAFETY_VERB = (r"(?:discuss(?:es|ed|ing)?|outlin(?:e|es|ed|ing)|unveil(?:s|ed|ing)?|announc(?:e|es|ed|ing)|detail(?:s|ed|ing)?|"
                     r"lay(?:s|ing)? out|laid out|shar(?:e|es|ed|ing)|talk(?:s|ed|ing)?|prepar(?:e|es|ed|ing)|plan(?:s|ned|ning)?|"
                     r"gear(?:s|ed|ing)? up|ready(?:ing)?|read(?:ies|ied)|boost(?:s|ed|ing)?|ramp(?:s|ed|ing)? up|"
                     r"step(?:s|ped|ping)? up|increas(?:e|es|ed|ing)|bolster(?:s|ed|ing)?|urg(?:e|es|ed|ing)|warn(?:s|ed|ing)?|"
                     r"remind(?:s|ed|ing)?)")
_CITY_SAFETY_PLAN_FMT = (r"\b(?:city of\s+)?(?:{places})(?:'s|’s)?\s+" + _CITY_SAFETY_BODY +
                         r"\s+(?:(?:to|will|are|is|says?)\s+)?" + _CITY_SAFETY_VERB + r"\b")
_SAFETY_OCCASION_RE = re.compile(r"\b(?:new year(?:'|’)?s(?: eve| day)?|nye|fourth of july|july (?:4|4th|fourth)|independence day|"
                                 r"halloween|christmas|thanksgiving|memorial day|labor day|super bowl|state fair|parades?|"
                                 r"festivals?|fireworks|celebrations?|holidays?|marathons?|concerts?|game days?)\b", re.I)
_SAFETY_PLAN_RE = re.compile(r"\b(?:safety|security|patrols?|staffing|traffic|closures?|guidance|plans?|measures|efforts|"
                             r"precautions|warnings?|tips|gunfire)\b", re.I)


def another_citys_safety_plan(title: str, places) -> bool:
    """'Dallas Police discuss New Year's Eve safety efforts, guidance for citizens': another DFW city's police or leaders and
    their plan for a holiday's or an event's crowds (render 1471)."""
    low = (title or "").lower()
    if not (_SAFETY_OCCASION_RE.search(low) and _SAFETY_PLAN_RE.search(low)):
        return False
    return bool(re.search(_CITY_SAFETY_PLAN_FMT.format(places="|".join(re.escape(p) for p in sorted(places))), low))


def another_dfw_citys_government(title: str, metroplex_only: bool = False) -> bool:
    """A headline about another DFW city's officials, votes or ballot. `metroplex_only` limits it to the Metroplex cities, for
    a story scored as Texas news: the other metros' governments have their own check there, which spares statewide news."""
    low = (title or "").lower()
    if any(w in low for w in ("fort worth", "tarrant", "dfw", "north texas", "arlington", "keller", "southlake", "mansfield")):
        return False
    places = set(_NON_TARRANT_PLACES) if metroplex_only else set(OTHER_METROS) | set(_NON_TARRANT_PLACES)
    if re.search(_CITY_BODY_SUBJECT_FMT.format(places="|".join(re.escape(p) for p in sorted(places))), low):
        return True
    if re.search(_CITY_PETITION_FMT.format(places="|".join(re.escape(p) for p in sorted(places))), low):
        return True                       # "Irving residents petitioning to give voters a say ..." (render 1257)
    if re.search(_CITY_SETS_UP_FMT.format(places="|".join(re.escape(p) for p in sorted(places))), low):
        return True                       # "Dallas launches executive team ..." is City Hall staffing (render 767)
    if re.search(_CITY_LAND_FMT.format(places="|".join(re.escape(p) for p in sorted(places))), low):
        return True                       # "Dallas could sell undeveloped Red Bird property" is the city as a landowner (render 971)
    if re.search(_CITY_OPENS_SERVICE_FMT.format(places="|".join(re.escape(p) for p in sorted(places))), low):
        return True                       # "City of Dallas opens inclement weather shelter" is Dallas's service (render 1238)
    if another_citys_safety_plan(low, places):
        return True                       # "Dallas Police discuss New Year's Eve safety efforts" is Dallas's plan (render 1471)
    if re.search(_OTHER_DISTRICT_FMT.format(places="|".join(re.escape(p) for p in sorted(places))), low) \
            and _DISTRICT_ACTION_RE.search(low) \
            and not any(re.search(r"\b" + re.escape(w) + r"\b", low) for w in _TARRANT_PLACES):
        return True                       # "Cedar Hill ISD to close three schools" is Cedar Hill ISD's board (render 889)
    return bool(_DFW_CIVIC_RE.search(low)) and any(re.search(r"\b" + re.escape(m) + r"\b", low) for m in places)


# Dec 15, render 887: WFAA's "As Texas defies federal hemp-THC ban, another North Texas city is working to regulate the shops that
# sell the products" (lead: "One McKinney City Council member told WFAA he thinks shops that sell THC 'detract from our quality of
# life'", filed under /local/collin-county/) was drafted as DFW politics: "North Texas" in the headline spared it, and the city the
# headline leaves unnamed is McKinney, whose council is McKinney's news. "Another North Texas city" is the city the lead names, or
# the county the link is filed under; a lead that names one of ours keeps it ours
_UNNAMED_CITY_RE = re.compile(r"\b(?:another|one|a|this)\s+(?:(?:north texas|dfw|d-fw|metroplex|dallas[- ]area|suburban)\s+)?"
                              r"(?:city|cities|town|suburb)\b")
_CITY_ACTION_RE = re.compile(r"\b(?:regulat\w*|ban(?:s|ned|ning)?|ordinances?|council|vot(?:e|es|ed|ing)|approv\w*|zoning|permits?|"
                             r"moratorium|rules?|restrict\w*|tax(?:es)?|budget|ballot)\b")
_OTHER_COUNTY_PATH_RE = re.compile(r"/(?:collin|dallas|rockwall|kaufman|ellis|hunt|grayson|navarro|van-zandt)-county/")


def unnamed_citys_government(title: str, summary: str = "", url: str = "") -> bool:
    """A headline about "another North Texas city" regulating, banning or voting, whose lead names another DFW city and none
    of ours (or whose link is filed under a county none of our cities is in): that city's government."""
    t = _plain(title)
    if not _UNNAMED_CITY_RE.search(t):
        return False
    lead = _plain((summary or "")[:600])
    if any(re.search(r"\b" + re.escape(w) + r"\b", f"{t} {lead}") for w in _TARRANT_PLACES):
        return False
    if not (_CITY_ACTION_RE.search(t) or _DFW_CIVIC_RE.search(t) or _DFW_CIVIC_RE.search(lead)):
        return False
    if any(re.search(r"\b" + re.escape(m) + r"\b", lead) for m in _NON_TARRANT_PLACES):
        return True
    return bool(_OTHER_COUNTY_PATH_RE.search((url or "").lower()))


def another_citys_community_feature(title: str) -> bool:
    """Nov 27, render 309: WFAA's "Forced to flee their countries, Dallas gave them a place at the table this Thanksgiving" (a
    Dallas couple's ministry dinner, from the station's life/heartwarming section) was drafted as regional news with a stock
    Thanksgiving plate. Another DFW city's community feature (its nonprofit's dinner, its shelter's feast, its neighbor's good
    deed) is that city's story; a story the whole region shares names the region or one of our cities."""
    low = (title or "").lower()
    if any(w in low for w in _OUR_TITLE_PLACES) or any(re.search(r"\b" + re.escape(w) + r"\b", low) for w in _TARRANT_PLACES):
        return False
    # a Dallas neighborhood's church food drive is Dallas's too (render 1077), and a San Antonio family's, which only a DFW
    # school's band member ties to the region, is San Antonio's (render 1255)
    return any(re.search(r"\b" + re.escape(m) + r"\b", low)
               for m in _NON_TARRANT_PLACES + DALLAS_NEIGHBORHOODS + _OTHER_METRO_FEATURE_PLACES)


# Dec 25, render 1255: WFAA's "Viral video helps San Antonio family find SMU tuba player who played for their son" passed as
# a DFW community story for its "SMU". Another Texas metro the headline names makes the feature that city's, as a Dallas
# suburb does; the metros that are also first names or common words ("Austin", "Tyler", "Bryan", "Temple", "Midland") stay
# out, since "Austin, 9, gets his wish" names a boy
_OTHER_METRO_FEATURE_PLACES = tuple(m for m in OTHER_METROS if m not in ("austin", "tyler", "bryan", "temple", "midland"))


# Dec 21, render 1128: WFAA's "Korean restaurant frequented by UNT students closes" (lead: "The Taste in Denton announced its
# closure ...", filed under /local/denton-county/) was drafted as DFW food news: the headline names no city, and the place is
# a Denton restaurant. One restaurant's opening or closing in another DFW city is that city's food news; the headline names the
# city, or the lead sets the place there ("The Taste in Denton") and never names one of ours
_EATERY_RE = re.compile(r"\b(?:restaurants?|eater(?:y|ies)|caf(?:e|é)s?|bakery|bakeries|diners?|bars?|pubs?|breweries|brewery|"
                        r"taquerias?|pizzerias?|steakhouses?|bistros?|coffee shops?|food trucks?|food halls?|barbecue joints?|"
                        r"bbq joints?|burger joints?|donut shops?|doughnut shops?)\b")
_OPENS_CLOSES_RE = re.compile(r"\b(?:clos(?:e|es|ed|ing|ure|ures)|shutter(?:s|ed|ing)?|shuts? (?:down|its doors)|(?:re)?open(?:s|ed|ing)?|"
                              r"relocat(?:e|es|ed|ing)|debut(?:s|ed)?|calls? it quits|last day|final day)\b")


def another_citys_restaurant(title: str, summary: str = "") -> bool:
    """A DFW outlet's story about one restaurant (a bar, a bakery, a cafe) opening or closing in another DFW city: the
    headline names that city, or the lead sets the place there ("The Taste in Denton") and names none of ours."""
    t = _plain(title)
    if not (_EATERY_RE.search(t) and _OPENS_CLOSES_RE.search(t)):
        return False
    if any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in _OUR_TITLE_PLACES + _TARRANT_PLACES):
        return False
    lead = _plain((summary or "")[:600])
    if any(re.search(r"\b" + re.escape(w) + r"\b", lead) for w in _TARRANT_PLACES):
        return False                                    # a Dallas taqueria's new location in Fort Worth is ours
    elsewhere = tuple(dict.fromkeys(_NON_TARRANT_PLACES + DALLAS_NEIGHBORHOODS))
    if any(re.search(r"\b" + re.escape(m) + r"\b", t) for m in elsewhere):
        return True
    return bool(re.search(r"\b(?:in|on|at) (?:downtown |uptown |old town |north |south |east |west )?(?:" +
                          "|".join(re.escape(m) for m in elsewhere) + r")\b", lead))


# Dec 7, render 618: WFAA's copy of the Dallas Business Journal's "Mavericks arena deal may bring downtown retail revival — as well
# as higher rents" (lead: "DALLAS — ... the planned departure of its headquarters from downtown Dallas") was drafted as DFW sports
# on a text card: the team's name made it sports, and the story is downtown Dallas's shops, restaurants and rents.
_DOWNTOWN_TRADE = (r"retail\w*|rents?|rental rates?|leas(?:e|es|ing)|office (?:space|market|vacancy|towers?)|offices|storefronts?|"
                   r"shops|restaurants|vacanc(?:y|ies)|real estate|landlords?|tenants?|merchants|businesses")
_DOWNTOWN_BUSINESS_RE = re.compile(rf"\bdowntown\b[^.?!]{{0,60}}\b(?:{_DOWNTOWN_TRADE})\b|"
                                   rf"\b(?:{_DOWNTOWN_TRADE})\b[^.?!]{{0,60}}\bdowntown\b", re.I)
_DATELINE_RE = re.compile(r"(?:^|[.!?]\s+)([a-z][a-z .'-]{2,30}?)(?:,\s*(?:texas|tx))?\s*(?:—|–|--)\s")


def another_citys_downtown_business(title: str, summary: str = "") -> bool:
    """A DFW outlet's story about another city's downtown shops, offices and rents is that city's business news. Whose
    downtown it is: the city the headline names, else the lead's dateline or its "downtown <city>". Ours stays, and so does
    the news itself ("Dallas advances $3.2 billion Mavericks arena deal downtown" names no shops or rents)."""
    t = _plain(title)
    if not _DOWNTOWN_BUSINESS_RE.search(t):
        return False
    if any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in _OUR_TITLE_PLACES + _TARRANT_PLACES):
        return False
    elsewhere = tuple(dict.fromkeys(_NON_TARRANT_PLACES + OTHER_METROS))
    if any(re.search(r"\b" + re.escape(m) + r"\b", t) for m in elsewhere):
        return True
    lead = _plain((summary or "")[:600])
    if re.search(r"\bdowntown (?:" + "|".join(re.escape(w) for w in _TARRANT_PLACES) + r")\b", lead):
        return False
    m = _DATELINE_RE.search(lead)
    if m and m.group(1).strip() in elsewhere:
        return True
    return bool(re.search(r"\bdowntown (?:" + "|".join(re.escape(w) for w in elsewhere) + r")\b", lead))


# Dec 11, render 750: FOX 4's "Dallas man charged in Uptown Houston incident tied to police-involved shooting" (lead: "HOUSTON -
# A Dallas man is facing charges following a shooting incident in Uptown Houston") was drafted as DFW crime on a text card: the
# man's hometown scored it as our region's, and the call, the shooting, the police and the charges are all Houston's. Where an
# incident happens decides whose news it is: a Dallas-area resident's crime, crash or fire in another metro is that metro's
# story, told by the headline ("in Uptown Houston") or by the lead's dateline. Ours stay ours ("Fort Worth man charged in
# Houston shooting"), and so do our teams' people
_FAR_METROS = tuple(m for m in OTHER_METROS if m not in _NON_TARRANT_PLACES and m not in _TARRANT_PLACES)
_IN_FAR_METRO_RE = re.compile(r"\bin (?:the )?(?:(?:downtown|uptown|midtown|north|south|east|west|northwest|northeast|southwest|"
                              r"southeast|central|greater) )?(?:" + "|".join(re.escape(m) for m in _FAR_METROS) + r")\b")
_DASH_DATELINE_RE = re.compile(r"(?:^|[.!?]\s+)([a-z][a-z '-]{2,30}?)(?:,\s*(?:texas|tx))?\s+(?:—|–|--|-)\s")   # one sentence's start


def incident_in_far_metro(title: str, summary: str = "") -> bool:
    """'Dallas man charged in Uptown Houston incident tied to police-involved shooting': an incident the headline or the lead's
    dateline sets in a metro outside DFW, with none of our places or teams in the headline (Dec 11, render 750)."""
    t = _plain(title)
    if any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in _OUR_TITLE_PLACES + _TARRANT_PLACES) or _LOCAL_TEAMS_RE.search(t):
        return False
    if _IN_FAR_METRO_RE.search(t):
        return True
    m = _DASH_DATELINE_RE.search(_plain((summary or "")[:400]))
    return bool(m and m.group(1).strip() in _FAR_METROS)


# Dec 21, render 1120: KHOU's "Houston considers new regulations for data centers, including noise and water protections"
# ("Houston City Council is considering new regulations for large data centers that would address noise, water consumption and
# transparency.") was held only by the day's politics cap, and the cap's deferral would have drafted it the next morning. The
# headline makes the city its actor and names no office, so the civic words were only in the lead: a lead that opens on the
# headline's city's council, mayor or city leaders is that city's government too
_METRO_LEAD_GOVERNMENT_RE = re.compile(
    r"^(?:[a-z .'-]{2,40}(?:,\s*(?:texas|tx))?\s*(?:—|–|--|-)\s*)?(?:the\s+)?(" + "|".join(re.escape(m) for m in OTHER_METROS) + r")"
    r"(?:['’]s)?\s+(?:city council|city hall|mayor|city leaders|city officials|city manager|council members?|city commission|"
    r"city staff)\b", re.I)


def other_metro_local(title: str, summary: str = "") -> bool:
    """'Austin Mayor Pro Tem announces resignation, run for Texas Senate': another city's government is that city's news. So is
    'Houston considers new regulations for data centers' when its lead opens on 'Houston City Council' (render 1120)."""
    low = (title or "").lower()
    if any(w in low for w in ("fort worth", "tarrant", "dfw", "north texas", "arlington", "keller", "southlake", "mansfield")):
        return False
    named = [m for m in OTHER_METROS if re.search(r"\b" + re.escape(m) + r"\b", low)]
    if not named:
        return False
    if _CIVIC_RE.search(low):
        return True
    lead = _METRO_LEAD_GOVERNMENT_RE.search((summary or "").strip()[:300])
    return bool(lead and lead.group(1).lower() in named)


_DIGEST_RE = re.compile(r"(?:\band more top stories\b|\btop stories\b|\bhottest headlines\b|\bnews roundup\b|\bweekly roundup\b|\bmorning briefing\b|"
                        # Dec 19, render 1044: CultureMap's "Top-notch taqueria and bar comes to Arlington and more popular
                        # stories" (its weekly digest worded another way, a headline only, retried every two hours for a summary
                        # the feed never gives): "and more <popular, big, ...> stories, headlines or news" and a list of the most
                        # read stories are a digest, as "and more top stories" is; a tower "and more than 40 stories" is not
                        r"\band more (?!than\b)(?:[\w'’-]+\s+){0,3}(?:stories|headlines)\b|"
                        r"\band more (?!than\b)(?:[\w'’-]+\s+){0,2}news(?:\s+(?:from|of|out of|this)\b|\s*$)|"
                        r"\b(?:most[- ](?:popular|read|viewed)|popular|trending|top-read) (?:stories|headlines|articles)\b|"
                        # Dec 24, render 1227: Texas Monthly's "11 Stories Texas Monthly Readers Loved in 2026" (the magazine's
                        # own list of its most-read stories, retried every two hours for a picture) passed: the stories its
                        # readers loved, read or shared most are its digest too, however the list is worded
                        r"\b(?:stories|articles|reads|pieces|headlines)\s+(?:that\s+)?(?:[\w'’&.-]+\s+){0,3}?(?:readers|you|subscribers)\s+"
                        r"(?:most\s+)?(?:loved|read|liked|clicked(?: on)?|shared|devoured|enjoyed|couldn['’]t (?:stop reading|put down))\b|"
                        r"\breaders['’]?\s+(?:favorite|top)\s+(?:stories|articles|reads)\b|\breader favorites\b|"
                        # Nov 30, render 409: CBS Sports' "TCU football coaching search 2026: Candidates, hot board, names to watch
                        # from Horned Frogs experts", after the page posted the search's real news at 9:40 and 12:50: a list of
                        # who might be hired is a board, not news
                        r"\bhot ?board\b|\bnames to (?:watch|know)\b|\bcandidates to watch\b|\b(?:potential|possible) (?:candidates|replacements)\b|"
                        r"\bwho could (?:replace|be next|succeed)\b|"
                        # Dec 28, render 1380: CBS Sports' "Jerry Jones says Bill Parcells-like hire may be 'great idea:' 7 coaches
                        # Cowboys should consider" was drafted as a text card captioned with the column's own stat line: a numbered
                        # list of the coaches, players or targets a team "should consider", "could target" or "might hire" is the
                        # same board under another name ("Cowboys interview 3 candidates", "3 candidates file for council" are news)
                        r"\b\d+\s+(?:[\w'’.-]+\s+){0,2}?(?:coaches|candidates|replacements|options|targets|names|hires|fits|quarterbacks|"
                        r"players|free agents)\s+(?:(?:the|that|who)\s+)?(?:[\w'’.&-]+\s+){0,3}?(?:should|could|might|must|need to|"
                        r"ought to)\s+(?:consider|target|pursue|hire|call|interview|look at|eye|chase|sign|trade for|draft)\b|"
                        # Dec 1, render 440: MLB.com's "Latest Rangers injuries & transactions", a page "updated throughout the
                        # offseason" whose newest entry was Sept. 27: a tracker is not a story
                        r"\blatest [\w&'’ ]{0,30}?injur(?:y|ies)\b|\binjur(?:y|ies) (?:&|and) (?:transactions|roster moves)\b|"
                        r"\b(?:injury|transactions?|roster moves?) tracker\b|"
                        # Dec 1, render 439: CBS Sports' "Underwhelming and overpaid: Texas A&M, Michigan among biggest
                        # disappointments of 2026 college football season" (ten teams ranked, "we're going to take a look at"):
                        # a season's ranked letdowns or surprises is a column's list, not news
                        r"\b(?:biggest|most|top|\d+)\s+(?:[\w-]+\s+){0,2}(?:disappointments?|letdowns?|busts?|surprises?|overachievers?|"
                        r"underachievers?|flops?|duds?)\b|"
                        # Nov 30, render 410: CultureMap's "Festive classes top 7 best food and drink events in Fort Worth this
                        # week" (a weekly list of ticketed classes, captioned in its promotional copy): a ranked list of events
                        r"\btop \d+ (?:best )?[\w&'’ -]{0,40}?\bevents?\b|\bbest [\w&'’ -]{0,30}?\bevents? (?:in [\w ]+ )?this (?:week|weekend)\b|"
                        r"\bdaily digest\b|\bthings to know\b|\bwhat you need to know this week\b|\bheadlines of the week\b|\bin case you missed it\b|"
                        # Nov 28, render 335: NBC 5's "Texas High School Football Playoffs: Regional round scores" was a living
                        # schedule-and-scores page ("Scores will be updated throughout the playoffs"), not a story
                        r":\s*[\w -]{0,30}?\b(?:scores|schedules?|results|brackets?|scoreboard)\s*$|\bscores will be updated\b|"
                        # Dec 12, render 800: WFAA's "Dallas Marathon results: Who won the 10K, 5K?" ("With the marathon, half
                        # marathon and ultra marathon still to come, already a number of other races have gotten the weekend
                        # going") was drafted as a text card whose caption named no winner: a results page that asks who won is
                        # a list filled in as the races finish, and our post would ask the question without the answer
                        r"\bresults?\s*:\s*(?:see |find out |here[’']?s |here is )?(?:who|which [\w-]+) (?:won|wins|took|finished|placed)\b|"
                        # Nov 28, render 336: CBS Sports' "WWE Survivor Series 2026 card: Complete list of matches and participants
                        # for WarGames in Houston": a card listing, not a story
                        r"\bcomplete list of\b|\bfull (?:match )?card\b|\bmatch card\b|"
                        # Nov 28, render 352: ESPN's "Women's Feast Week guide: Silva leads TCU to 10-0 start" (a tournament
                        # schedule page) drafted after TCU's own 10-0 result went out: a guide is a roundup
                        r"^[^:]{0,40}\bguide\s*:|"
                        # Dec 2, render 464: Texas Monthly's "The Best Things in Texas" ("Our annual celebration of uplifting,
                        # impressive, amusing ... moments") drafted with a poster reading "The best things in life aren't
                        # free": a magazine's annual best-of roundup is a list, not news
                        r"^\W*(?:the\s+)?best\s+(?:things|of|people|places|moments)\s+(?:in|of)\s+(?:texas|fort worth|dfw|"
                        r"north texas|dallas(?:-fort worth)?|tarrant county)\b)", re.I)


# Nov 28, render 336: CBS Sports' "USC vs. Texas Tech to open 2027 season: Trojans, Red Raiders set for Las Vegas meeting":
# a game scheduled for a season that has not started (August 2027) is a schedule announcement, not news for this page
_FUTURE_SEASON_RE = re.compile(r"\b(?:to )?(?:open|opens|kick off|kicks off|start|starts)\s+(?:the\s+)?(20\d\d)\s+season\b|"
                               r"\b(20\d\d)\s+season[- ]opener\b", re.I)


def future_season_schedule(title: str, now_year: int) -> bool:
    m = _FUTURE_SEASON_RE.search(title or "")
    return bool(m) and int(m.group(1) or m.group(2)) > now_year


# a living page says so in its lead ("This page will be updated throughout the offseason"); a developing story's "This story
# will be updated" is news and stays
_LIVING_PAGE_RE = re.compile(r"\bthis page (?:will be|is) updated\b|\bwill be updated throughout the (?:off)?season\b|"
                             r"\bupdated throughout the (?:off)?season\b", re.I)


def living_page(summary: str) -> bool:
    return bool(_LIVING_PAGE_RE.search((summary or "")[:400]))


# Dec 1, render 441: the Fort Worth Report's "A Very Fort Worth Gift Idea: Shop the Kimbell" opened "Learn more about the Kimbell
# Art Museum's holiday gift options in this sponsored article by Kimbell Art Museum" and was captioned with its pitch ("A Kimbell
# membership, starting at $75 ..."): an outlet's sponsored article is an ad, whoever publishes it
_SPONSORED_RE = re.compile(r"\bsponsored (?:article|content|post|story|feature)\b|\bpaid (?:post|content|partnership|feature)\b|"
                           r"\bpartner content\b|\b(?:this|the following) (?:article|story|content|post) (?:is|was) sponsored\b|"
                           r"\bin partnership with\b.{0,40}\b(?:sponsored|paid)\b|\bsponsor content\b", re.I)


def sponsored(title: str, summary: str = "") -> bool:
    return bool(_SPONSORED_RE.search(f"{title or ''} {(summary or '')[:400]}"))


# Dec 7, render 615: the Fort Worth Business Press's "From Business Success to Family Wealth: Planning the Next Chapter for DFW
# Owners" ("A Q&A with Southlake Merrill Wealth Management Advisor Jeff Price on succession, liquidity and preparing for the
# next generation") was drafted as local culture over the downtown skyline: an adviser answering questions about the planning
# his firm sells is the firm's advertisement, whoever prints it. A Q&A with an official, a coach or a newsmaker is not this.
_ADVISER_QA_RE = re.compile(r"\b(?:Q ?& ?A|Q and A|interview|conversation|chat|sit-down) with\b[^.?!]{0,80}?\b(?:"
                            r"(?:wealth|financial|investment|retirement|tax|estate|insurance|mortgage)(?: management| planning)? "
                            r"(?:advis[eo]rs?|planners?|managers?|consultants?|specialists?|strateg(?:ist|ists))|"
                            r"wealth management|financial planners?|certified financial|CFP|realtors?|real estate agents?|"
                            r"mortgage (?:lenders?|brokers?|bankers?|loan officers?)|loan officers?|insurance agents?|"
                            r"estate(?: planning)? (?:attorneys?|lawyers?))\b", re.I)


def adviser_qa(title: str, summary: str = "") -> bool:
    return bool(_ADVISER_QA_RE.search(f"{title or ''} {(summary or '')[:400]}"))


# Dec 10, render 719: the Fort Worth Business Press's "Preneed Plan or Body Donation? A Consultant's Guide to Planning with
# Certainty" (filed under a funeral pre-arrangement firm's tag) was drafted as business news over a downtown skyline: a consultant
# writing to "you" about "my clients" ("My job is to make sure the path you choose ...", "When clients tell me they plan to
# donate, I ask ..."). A professional's guide or advice column on what the firm sells is its ad, whoever runs it; a news story
# quotes such a person, so a quote's "my clients" is not the article's own voice
_ADVICE_GUIDE_TITLE_RE = re.compile(r"\b(?:consultant|advis[eo]r|planner|attorney|lawyer|realtor|broker|agent|accountant|CPA|banker|"
                                    r"lender|insurer|expert|pro)['’]s (?:guide|tips|advice|checklist|playbook|primer)\b", re.I)
_ADVICE_VOICE_RE = re.compile(r"\bmy (?:job|role|clients?|practice|firm)\b|\bclients (?:tell|ask|come to) me\b|"
                              r"\bI (?:tell|advise|ask|remind|counsel|help|walk) (?:my |our |the )?clients\b", re.I)
_QUOTED_RE = re.compile(r"\"[^\"]{0,400}\"|“[^”]{0,400}”")


def advice_column(title: str, summary: str = "") -> bool:
    if _ADVICE_GUIDE_TITLE_RE.search(title or ""):
        return True
    text = _QUOTED_RE.sub(" ", (summary or "")[:900])
    return bool(_ADVICE_VOICE_RE.search(text)) and len(re.findall(r"\byou(?:r|rs|rself)?\b", text, re.I)) >= 2


# Dec 28, render 1409: the Business Press's "Banana-Ize Your Business in 2027" (a column's lessons from a ball club: "When the
# Savannah Bananas began operations in 2016, the team sold four season tickets at its inaugural event. Yes, FOUR.") went to the
# writer as local business news, and only its caption check held it: a headline that tells the reader what to do with "your
# business" ("Grow Your Business in 2027", "5 ways to protect your business") is a column's advice, not news. A headline that
# asks ("Is your business ready ...?") or tells critics to mind theirs is not this one
_YOUR_BUSINESS_RE = re.compile(r"^\W*(?:(?:how|ways|\d+ (?:ways|tips|steps|lessons|things|rules|habits|secrets))\s+to\s+)?"
                               r"(?!(?:is|are|was|were|do|does|did|can|could|will|would|should|has|have|why|what|when|where|who|"
                               r"which|how|mind)\b)[a-z][\w’'-]*(?:\s+(?:up|out|back|down|off))?\s+your\s+(?:small\s+)?(?:business|"
                               r"company|brand|startup|bottom line|sales|marketing|workforce|workplace|nonprofit)\b", re.I)


def business_advice(title: str) -> bool:
    """'Banana-Ize Your Business in 2027': a headline that tells the reader what to do with 'your business' (render 1409)."""
    return bool(_YOUR_BUSINESS_RE.search(title or ""))


# Dec 28, render 1380: the Fort Worth Business Press's "Evans Consulting & Construction: Building Trust, Moving Forward" ("For
# Evans Consulting & Construction, moving forward has meant more than starting a company ... Founded in 2020 by ...", filed under
# the company's own name) waited as local business news: a headline that is a company's name and a slogan, filed under that
# name, is the company's profile, which reads as its ad. News about a company says what happened ("Evans Construction wins city
# contract") and stays
_PROFILE_TITLE_RE = re.compile(r"^\s*([^:]{3,70}?)\s*:\s+([^:]{3,80})$")
_SLOGAN_RE = re.compile(r"^(?:[A-Za-z'’-]+ing(?:\s+[A-Za-z'’&-]+){0,2}\s*(?:,|and|&)?\s*){1,3}[.!]?$")
_NAME_WORD_RE = re.compile(r"[a-z0-9]+")
_NAME_STOP_WORDS = {"and", "the", "of", "a", "an", "co", "inc", "llc"}
_COMPANY_WORD_RE = re.compile(r"&|\b(?:consulting|construction|contractors?|builders?|group|company|co|corp(?:oration)?|inc|llc|lp|"
                              r"partners|services|solutions|enterprises|industries|holdings|homes|realty|properties|associates|"
                              r"agency|firm|studios?|design|capital|ventures|technologies|systems|logistics|roofing|plumbing|"
                              r"electric|landscaping|insurance|law)\b", re.I)


def company_profile(title: str, tags=()) -> bool:
    """'Evans Consulting & Construction: Building Trust, Moving Forward', filed under 'Evans Construction & Consulting': a
    company's name and a slogan under its own tag is its profile (render 1380)."""
    m = _PROFILE_TITLE_RE.match(title or "")
    if not m or not _SLOGAN_RE.match(m.group(2).strip()):
        return False
    name = set(_NAME_WORD_RE.findall(m.group(1).lower())) - _NAME_STOP_WORDS
    if len(name) < 2 or not _COMPANY_WORD_RE.search(m.group(1)):       # "Fort Worth: Growing Fast, ..." is a place, not a firm
        return False
    return any(set(_NAME_WORD_RE.findall(str(t or "").lower())) - _NAME_STOP_WORDS == name for t in (tags or ()))


# Dec 1, render 445: the City of Arlington's "Apply Now for Spring 2027 Arlington Water Utilities University" (a resident class that
# meets March to May) was drafted captioned with its class hours: a call to apply for a program is a notice, not news
# Dec 5, render 545: the City of Arlington's "A Season of Fun! Register Now for Arlington Parks' Winter Camps" (sign-ups for
# kids' winter-break camps) was drafted as community news: the call came after a slogan, and "Camps" was plural
_CALL_TO_APPLY_RE = re.compile(r"(?:^|[!?.:;]\s+|\s[-–—|]\s+)\W*(?:apply|register|sign up|enroll|nominate)\b(?:\s+(?:now|today|by \w+ \d+))?\s+"
                               r"(?:for|to)\b.{0,70}\b(?:universit(?:y|ies)|academ(?:y|ies)|class(?:es)?|courses?|programs?|cohorts?|"
                               r"sessions?|workshops?|institutes?|camps?|fellowships?|internships?|leadership)\b", re.I)


def call_to_apply(title: str) -> bool:
    return bool(_CALL_TO_APPLY_RE.search(title or ""))


# Dec 5, render 545: the City of Arlington's "The American Dream Story of Sam Mahrouq" (a city feature on a businessman who
# "continues to give back to the city that helped him achieve his American Dream") was drafted as community news: a city
# press room's profile of a resident or a business owner is the city's own promotion, not news
_STORY_OF_PERSON_RE = re.compile(r"(?i:\bstory of)\s+(?!(?:Fort|North|South|East|West|Lake|Texas|Tarrant|Arlington|Dallas|Downtown)\b)"
                                 r"[A-Z][a-z’'.-]+(?:\s+[A-Z][a-z’'.-]+){0,2}\s+[A-Z][\w’'-]+")


def city_profile_feature(title: str, official: bool) -> bool:
    return bool(official and _STORY_OF_PERSON_RE.search(title or ""))


# Dec 14, render 859: the City of Arlington's "Handley Hill Cemetery Preserves Generations of Arlington History" (its press
# room's feature; the feed's whole summary was "Today, the cemetery contains nearly 260 gravesites, a small pavilion and a
# wrought-iron fence surrounding the grounds.") was drafted as community news for 11:55 with the city's photo of a flag set at
# an 1884-1932 grave: a city's piece on a place that keeps its history is its heritage promotion, not news. A dedication, a
# restoration, a grant, a vote, a new exhibit, an anniversary ceremony or a vandalized grave is news and stays
_HERITAGE_FEATURE_RE = re.compile(
    r"\b(?:preserv(?:es|ing)|keeps?|keeping|safeguards?|safeguarding|chronicl(?:es|ing)|tells?|telling|holds?|holding|"
    r"carr(?:ies|ying) on)\s+(?:(?:the|its|their|a)\s+)?(?:(?:generations|decades|centur(?:y|ies)|(?:\d+|hundreds of)\s+years)\s+"
    r"of\s+)?(?:[\w'’.-]+\s+){0,3}?(?:history|heritage|past|legacy|memories)\b", re.I)
_HERITAGE_NEWS_RE = re.compile(
    r"\b(?:new|opens?|opening|reopen\w*|unveil\w*|dedicat\w*|restor\w*|renovat\w*|grants?|fund\w*|awards?|awarded|votes?|voted|"
    r"approv\w*|plans?|planned|will|vandal\w*|damag\w*|threat\w*|demoli\w*|sale|sells?|sold|clos(?:e|es|ed|ing|ure)|"
    r"mov(?:e|es|ed|ing)|relocat\w*|lawsuit|sues?|sued|fire|theft|stolen|arrest\w*|donat\w*|anniversary|ceremony|celebrat\w*|"
    r"exhibit\w*|festival|tours?|event|honou?r\w*|memorial|dies|died)\b", re.I)


def city_heritage_feature(title: str, summary: str, official: bool) -> bool:
    """'Handley Hill Cemetery Preserves Generations of Arlington History', 'Library Archive Keeps 150 Years of City History':
    an official source's piece on a place that preserves, keeps or tells its history, with nothing happening in its title or
    lead, is not news (render 859). 'Cemetery restoration preserves ...', 'City will dedicate a marker that keeps ...', a new
    exhibit and a vandalized grave keep their news; an outlet's feature is judged by the other rules."""
    t = title or ""
    return bool(official and _HERITAGE_FEATURE_RE.search(t)
                and not _HERITAGE_NEWS_RE.search(f"{t} {(summary or '')[:300]}"))


_TIE_IN_RE = re.compile(r"\blimited[- ]edition\b|\btie-?in (?:menu|product|collection|merch\w*)\b|\bcollab(?:oration)? (?:drop|collection)\b|"
                        r"\bmerch(?:andise)? (?:drop|collection|line)\b|\bcelebrates? ['‘\"“][^'’\"”]{3,60}['’\"”] with\b", re.I)


def tie_in_product(title: str, summary: str = "") -> bool:
    """A brand's product made for a film or a show (a limited-edition coffee for "Avengers: Doomsday") is its advertisement."""
    return bool(_TIE_IN_RE.search(title or "") or _TIE_IN_RE.search((summary or "")[:500]))


# Dec 24, render 1223: Billboard's "Watch Travis Scott & 'Grand Theft Auto VI' Star Manni L. Perez Take Over Vice City for the
# Heist of a Lifetime in 'Burn This Sh– Down' Video" passed as a national moment on the watchlist's "grand theft auto vi" (two
# outlets carried the game that night) and was drafted for 10:36 am with Scott's photo from the 2025 college football final: a
# song's video is the label's release, as a trailer is the studio's (`_TEASER_RE`), and this one's title carried a dashed-out
# expletive. A video that made news (pulled, banned, sued over, a views record) is still news, and an artist from Tarrant
# County keeps the local tiers
_MUSIC_VIDEO_RE = re.compile(
    r"\b(?:music|lyric) videos?\b|\bvisuali[sz]ers?\b|"
    r"['‘\"“][^'’\"”]{1,80}['’\"”]\s+(?:music\s+)?videos?\b|"
    r"\bvideos?\s+(?:for|to)\s+['‘\"“]", re.I)
_MUSIC_CONTEXT_RE = re.compile(r"\b(?:music|songs?|singles?|albums?|rappers?|singers?|soundtracks?|hip-hop|r&b|lyrics?|"
                               r"pop stars?|country stars?|feat\.|ft\.)", re.I)
_VIDEO_NEWS_RE = re.compile(r"\b(?:pulled|banned|bans|removed|taken down|sued|sues|suing|lawsuits?|backlash|controvers\w*|"
                            r"record[- ]breaking|(?:breaks?|broke|sets?|shatters?|shattered) (?:\w+ ){0,2}records?|"
                            r"most[- ]viewed|(?:million|billion) views|arrest\w*|charged|dies|died|death|killed)\b", re.I)


def music_video_premiere(title: str, summary: str = "") -> bool:
    """'Watch X ... in "Song" Video', 'X shares video for "Song"', 'X drops music video': a song's video, the label's release,
    unless the headline says the video made news; an artist or a place from Tarrant County in the headline keeps the story."""
    t = title or ""
    if not _MUSIC_VIDEO_RE.search(t) or _VIDEO_NEWS_RE.search(t):
        return False
    if not _MUSIC_CONTEXT_RE.search(f"{t} {(summary or '')[:400]}"):
        return False
    low = t.lower()
    return not any(p in low for p in _TARRANT_PLACES)


# Dec 2, render 466: the Texas Tribune's feed carried "Texas Democrats want to rewrite school rules, but some may not come soon
# enough for Austin" from its partner newsroom ("Austin Current is a nonprofit local news organization supported by The Texas
# Tribune, reporting on Austin government, education and community"): a partner newsroom's story is that city's local news
_PARTNER_NEWSROOM_RE = re.compile(r"\b([A-Z][\w.&' -]{2,40}?) is a nonprofit local news organization supported by The Texas Tribune\b")


def partner_newsroom_city_story(title: str, summary: str = "") -> bool:
    m = _PARTNER_NEWSROOM_RE.search((summary or "")[:600])
    if not m:
        return False
    low = (title or "").lower()
    return not any(p in low for p in TARRANT_SIDE_WORDS)


# Dec 2, render 465: FOX 4's "Two Dallas police officers on leave after misdemeanor indictments" (a day old) drafted as a crime
# text card: another city's police personnel matter (officers on leave, indicted, fired, suspended) is that city's government
# news. An officer's arrest or a shooting in Tarrant County stays: the rule needs no Tarrant place in the headline.
_OTHER_CITY_POLICE_RE = re.compile(
    r"\b(?:dallas|plano|frisco|garland|irving|mesquite|richardson|denton|mckinney|carrollton|lewisville|allen|rowlett|desoto|"
    r"duncanville|lancaster|cedar hill|houston|austin|san antonio|el paso|corpus christi|lubbock)\b"
    r"(?:\s+(?:police|pd)(?:\s+department)?|\s+county(?:\s+sheriff['’]?s?(?:\s+office)?)?)?\s+"
    r"(?:police\s+)?(?:officers?|sergeants?|sgt\.?|detectives?|deputies|deputy|lieutenants?|lt\.?|chief|commanders?|cops?)\b"
    r"[^.]{0,80}?\b(?:on (?:administrative )?leave|indict(?:ed|ment|ments)|fired|terminated|suspended|disciplined|demoted|"
    r"resigns?|resigned|placed on)\b", re.I)


# Dec 2, render 467: NBC 5's (Dallas Morning News) "$7M Dallas mansion caught in fight between government and convicted
# physician" (a restitution fight over one house, told as a feature) drafted as a crime text card: one family's property fight
# in another city is that city's story
_PROPERTY_FIGHT_RE = re.compile(
    r"\b(?:dallas|plano|frisco|garland|irving|mesquite|richardson|denton|mckinney|carrollton|lewisville|allen|rowlett|"
    r"highland park|university park|preston hollow|houston|austin|san antonio)\b[^.]{0,30}?"
    r"\b(?:mansion|estate|home|house|property|ranch)\b[^.]{0,60}?\b(?:fight|battle|dispute|feud|lawsuit|court|seiz\w*|"
    r"forfeit\w*|foreclos\w*|divorce)\b", re.I)


def other_city_property_fight(title: str) -> bool:
    t = title or ""
    if any(p in t.lower() for p in TARRANT_SIDE_WORDS) or _GRAVE_RE.search(t):
        return False
    return bool(_PROPERTY_FIGHT_RE.search(t))


_GRAVE_RE = re.compile(r"\b(?:death|deaths|died|dies|dead|killed|killing|fatal|shooting|shot|murder|manslaughter|homicide)\b", re.I)


def other_city_police_personnel(title: str) -> bool:
    """Another city's officers on leave, indicted, fired: that city's government news. A death or a shooting (deputies
    indicted in a jail death) is a news event of its own and stays."""
    t = title or ""
    if any(p in t.lower() for p in TARRANT_SIDE_WORDS) or _GRAVE_RE.search(t):
        return False
    return bool(_OTHER_CITY_POLICE_RE.search(t))


def digest_title(title: str) -> bool:
    """'Hot dog chain Portillo\'s closes 2 DFW restaurants and more top stories': an outlet\'s weekly digest is not one story to caption."""
    return bool(_DIGEST_RE.search(title or ""))


_BLOTTER_RE = re.compile(r"\b(?:stable condition|no injuries|minor injuries|non-life-threatening|non life-threatening|expected to survive|no arrests?|"
                         # Dec 29, render 1417: WFAA's "'A sad icky feeling' | Another Dallas business burglary caught on
                         # camera" (a Bishop Arts break-in, no one hurt) was drafted for 9:21 am: "burglar" never read "burglary"
                         r"one person (?:shot|injured|hurt)|1 (?:shot|injured|hurt)|burglar(?:s|y|ies|ized|izes|ize)?|"
                         r"car break-ins?|shoplift|"
                         # Nov 27, render 297: WFAA's "Man attempts to set fire to Dallas Family Dollar, DFR says" (put out quickly,
                         # no one hurt) was drafted a day later: an attempted arson at another city's store is that city's blotter
                         r"attempts? to set (?:a )?fire|set(?:s|ting)? (?:a )?fires? (?:to|at|in|inside)|arson\w*|vandal\w*|graffiti|"
                         r"smash-and-grab|break-ins?|broke into|catalytic converters?|porch pirates?|package thie(?:f|ves)|"
                         # Dec 25, render 1279: FOX 4's "Off-duty police officer uses stun gun to break up Christmas Eve fight at
                         # Dallas mall" (a brawl inside a NorthPark store, one man tased and detained, no charges filed) was held
                         # only by the day's crime cap, to be drafted the next day: a fight in another city's store, no one
                         # killed, is that city's blotter
                         r"brawls?|fist ?fights?|fights? (?:breaks?|broke) out|"
                         r"(?:break(?:s|ing)?|broke) up (?:an? |the )?(?:[\w'’-]+ ){0,3}?(?:fight|brawl)s?)\b", re.I)


# Nov 25 (a Wednesday): WFAA's "North Texas man dead following shooting Sunday, Garland police say": another DFW city's shooting
# from three days back is that city's news, not this page's
_DAY_IN_TITLE_RE = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


# Nov 26, render 263: FOX 4's "Trackdown: Help find Dallas rapper BFG Baandz's killer" (a shooting "earlier this year") was
# drafted for a Fort Worth page; a cold case in another DFW city is that city's appeal, not this page's news
_OLD_CRIME_RE = re.compile(r"\b(?:earlier this year|last year|last month|months ago|years ago|cold case|unsolved|"
                           # Nov 28, render 331: NBC 5's "'Fighting for her remains': Family seeks to bring Dallas shooting victim
                           # home" ("killed ... on Halloween night ... nearly a month after her death"): a month-old Dallas crime
                           r"(?:nearly|almost|about|more than) a month (?:after|since|ago)|weeks after (?:her|his|their|the) (?:death|killing|shooting)|"
                           r"on halloween night)\b|^trackdown\b", re.I)
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_IN_MONTH_RE = re.compile(r"\bin (" + "|".join(_MONTHS) + r")\b", re.I)
# Dec 31, render 1479: WFAA's "Dallas Police seeking public help identifying hit-and-run suspect who struck a juvenile" came
# through the feed on Wednesday night and was drafted on Thursday morning. Its only sentence, "The incident happened just after
# 6 p.m. Friday near Belmont Avenue and Skillman Street when a juvenile was struck", put it on Christmas evening, six days
# back: the headline names no day, and the lead's day was never read. The weekday the lead gives the happening dates another
# city's crime as the headline's does. A headline with new news of it (a charge, an arrest, a name, a death) is that news
_LEAD_INCIDENT_WORDS = (r"(?:happened|occurred|took place|unfolded|struck|run over|hit-and-run|shooting|shot|stabbing|stabbed|"
                        r"killed|robbed|robbery|carjack\w*|assault(?:ed)?|attack(?:ed)?|kidnapp\w*|abduct(?:ed|ion))")
_LEAD_INCIDENT_DAY_RE = re.compile(
    rf"\b{_LEAD_INCIDENT_WORDS}\b[^.!?]{{0,80}}?\b(?:on |last |early |late )?(monday|tuesday|wednesday|thursday|friday|saturday|"
    rf"sunday)\b|\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?: morning| night| afternoon| evening)?"
    rf"(?:'s|’s)?\s+[^.!?]{{0,40}}?\b{_LEAD_INCIDENT_WORDS}\b", re.I)
_CRIME_NEWS_TITLE_RE = re.compile(r"\b(?:charged?|charges|arrests?|arrested|indicted|sentenced|convicted|pleads?|pleaded|guilty|"
                                  r"identified|named|names|in custody|captured|booked|jailed|dies|died|succumbs?|surrender(?:s|ed)?|"
                                  r"turns? (?:himself|herself|themselves) in)\b", re.I)
# Dec 31, render 1481: KHOU's cold-case feature on a 2-year-old who "disappeared from Dallas the day after Christmas in 1983.
# Forty-three years later, she's still missing" waited in the queue as DFW news: a year long gone in the headline dates another
# city's case as "years ago" does, and so do ten years or more since it ("Forty-three years later"; a five-year anniversary
# with a mother's appeal went out on Dec 27), unless the headline brings news of it (a charge, an arrest, a name, remains
# found, the case solved or reopened, a new search or video, a lawsuit, a trial)
_CASE_YEAR_RE = re.compile(r"\b(?:in|since|from) ((?:19|20)\d\d)\b")
_YEARS_LATER_RE = re.compile(r"\bdecades (?:later|after|ago)\b", re.I)
_COLD_CASE_NEWS_RE = re.compile(r"\b(?:solved?|solves|reopen\w*|exhum\w*|dna|breakthrough|lawsuits?|sues|sued|trial|verdict|"
                                r"hearing|parole|exonerat\w*|freed|pardon\w*|video shows|releases? (?:new )?video|"
                                r"new (?:search|lead|leads|clue|clues|evidence|details?|information|tips?|video|photos?)|"
                                r"found (?:alive|safe|dead)|(?:body|bones|skeleton) (?:found|located|recovered))\b|"
                                r"\bremains\b(?!\s+(?:missing|unsolved|unknown|open|a mystery))", re.I)
# "6 p.m.", "U.S. 75", "Belmont Ave.": a period inside a time, a highway or a street is no sentence's end
_LEAD_ABBREVIATION_RE = re.compile(r"\b(?:[ap]\.\s?m|u\.s|st|ave|blvd|dr|rd|hwy|ln|mr|mrs|ms|jr|sr|lt|sgt|det|ofc|no)\.", re.I)


def lead_incident_day(summary: str) -> str:
    """The weekday the lead's first two sentences give the happening ("The incident happened just after 6 p.m. Friday"), but
    not a day still to come ("a vigil will be held Friday"). '' when it gives none."""
    text = _LEAD_ABBREVIATION_RE.sub(lambda m: m.group(0)[:-1].replace(".", ""), summary or "")
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip())[:2]:
        if _FUTURE_RE.search(sentence):
            continue
        m = _LEAD_INCIDENT_DAY_RE.search(sentence)
        if m:
            return (m.group(1) or m.group(2)).lower()
    return ""


def another_citys_old_crime(title: str, now_local, summary: str = "") -> str:
    """When another DFW city's crime happened, if that was two or more days ago: the weekday in the headline or the one its
    lead gives the happening (render 1479), or the time the story gives ("earlier this year", "in June", a Trackdown cold
    case). '' otherwise."""
    low = (title or "").lower()
    if any(w in low for w in TARRANT_SIDE_WORDS):
        return ""
    m = _DAY_IN_TITLE_RE.search(title or "")
    if m and (now_local.weekday() - _WEEKDAYS.index(m.group(1).lower())) % 7 >= 2:
        return m.group(1).capitalize()
    day = "" if m or _CRIME_NEWS_TITLE_RE.search(title or "") else lead_incident_day(summary)
    if day and (now_local.weekday() - _WEEKDAYS.index(day)) % 7 >= 2:
        return day.capitalize()
    text = f"{title or ''} {summary or ''}"
    old = _OLD_CRIME_RE.search(text)
    if old:
        return "a Trackdown cold case" if old.group(0).lower() == "trackdown" else old.group(0).lower()
    if not (_CRIME_NEWS_TITLE_RE.search(title or "") or _COLD_CASE_NEWS_RE.search(title or "")):
        year = _CASE_YEAR_RE.search(title or "")
        if year and int(year.group(1)) < now_local.year:
            return year.group(1)                    # "... disappeared from Dallas ... in 1983" (render 1481)
        years = _anniversary_years(title or "")
        if years >= 10:
            return f"{years} years ago"             # "Forty-three years later, she's still missing"
        if _YEARS_LATER_RE.search(title or ""):
            return "decades ago"
    month = _IN_MONTH_RE.search(text)
    if month and _MONTHS.index(month.group(1).lower()) + 1 != now_local.month:
        return f"in {month.group(1).capitalize()}"
    return ""


# Dec 31, render 1481: that KHOU cold case was filed as business, for "outside a Dallas grocery store" in its lead, where the
# child was last seen. A person who vanished is the crime desk's case, as the Plano police's missing-man appeals are, whatever
# the place they were last seen; a missing pet is the animals desk's
_DISAPPEARANCE_RE = re.compile(r"\b(?:disappeared|vanished|went missing|gone missing|reported missing|still missing|"
                               r"remains? missing|missing since)\b|\bdisappearance\b", re.I)
_MISSING_PERSON_WORD_RE = re.compile(r"\b(?:she|he|her|his|girl|boy|woman|man|teen(?:ager)?|child|toddler|baby|infant|mother|"
                                     r"mom|father|dad|daughter|son|sister|brother|wife|husband|student|grandmother|grandfather|"
                                     r"girls|boys|women|men|teens|children|\d{1,3}-year-old)\b", re.I)
_MISSING_NAME_RE = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z]\.)?\s+[A-Z][a-z]+\s+(?:disappeared|vanished|went missing)\b")
_MISSING_LEAD_RE = re.compile(r"\b(?:she|he|they)\s+(?:disappeared|vanished|went missing)\b|\blast seen\b", re.I)


def disappearance_title(title: str, summary: str = "") -> bool:
    """A headline about a person who vanished ('... disappeared from Dallas in 1983', 'Fort Worth teen missing since 1984'),
    by a person's word or name in it or by its lead ('she disappeared from a pickup truck'); never a pet's."""
    if not _DISAPPEARANCE_RE.search(title or "") or _ANIMAL_TITLE_RE.search(title or ""):
        return False
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=1)[0]
    return bool(_MISSING_PERSON_WORD_RE.search(title or "") or _MISSING_NAME_RE.search(title or "")
                or _MISSING_LEAD_RE.search(lead))


# Nov 27, render 311: NBC 5's "'Everything is under control' after fire at Aerospace facility: Weatherford fire chief" came
# through the feed on Friday; its lead said the city "lifted a shelter-in-place order on Wednesday morning after a two alarm
# fire". A fire, a crash or a shooting two days gone is not breaking news; a follow-up (a name, a charge, a cause) is new news.
# Dec 28, render 1393: FOX 4's "Car crashes through Fort Worth home the day after Christmas; driver injured" (lead: "A driver
# was hospitalized after crashing into a southwest Fort Worth home on Ramble Wood Trail Saturday ...") came through the feed on
# Monday and waited behind the traffic cap, to be taken by a cap fill or tomorrow's render: "crashes" and "crashing" were not
# read as a happening, and a holiday dates a happening as a weekday does ("the day after Christmas" is Dec 26)
_HAPPEN_WORD = (r"(?:fires?|blaze|alarm|explosion|crash(?:es|ed|ing)?|wreck(?:ed|s)?|collision|shooting|shot|stabbing|stabbed|"
                r"killed|died|dead|arrested|escaped|evacuat\w*|shelter-in-place|lifted|broke out|burned|collapsed|flooded|rescued)")
_HAPPEN_WORD_RE = re.compile(rf"\b{_HAPPEN_WORD}\b", re.I)
# Dec 29, render 1443: NBC 5's YouTube "Car crashes into Fort Worth home day after Christmas" waited behind the traffic cap for
# the next day: the headline says "day after Christmas" with no "the", and a station's video of an old crash was never read
# for its date at all. "The day after", "a day after" and a bare "day after" are one date; "every day after" is no date
_HAPPEN_HOLIDAY_RE = re.compile(rf"\b(?:((?<!every )(?<!each )(?:the |a )?day after|on|over|during)\s+)({_HOLIDAYS})(\s+eve)?\b|"
                                rf"\b({_HOLIDAYS})(\s+eve)?\s+(?:day|morning|afternoon|evening|night)\b", re.I)
_HAPPEN_DAY_RE = re.compile(rf"\b{_HAPPEN_WORD}\b[^.!?]{{0,80}}?\b(?:on |last |early |late )?({'|'.join(_WEEKDAYS)})\b|"
                            rf"\b({'|'.join(_WEEKDAYS)})(?: morning| night| afternoon| evening)?(?:'s|’s)?\s+[^.!?]{{0,40}}?\b{_HAPPEN_WORD}\b",
                            re.I)
_FUTURE_RE = re.compile(r"\b(?:will|set to|scheduled|slated|planned|plans? to|expected to|upcoming|next)\b", re.I)
_HAPPEN_FOLLOW_UP_RE = re.compile(r"\b(?:identif\w+|names?|named|charged?|charges|arrests?|arrested|sentenced|indicted|cause|update[sd]?|"
                           r"new details|lawsuit|sues|investigation (?:finds|reveals)|memorial|vigil|funeral|reopens?|reopened)\b", re.I)


def stale_happening(title: str, summary: str, now_local) -> str:
    """The weekday a fire, crash or shooting happened, when the headline and the lead put it two or more days back and the
    headline reports no follow-up. '' otherwise."""
    if _HAPPEN_FOLLOW_UP_RE.search(title or ""):
        return ""
    lead = " ".join(re.split(r"(?<=[.!?])\s+", (summary or "").strip())[:2])
    for sentence in re.split(r"(?<=[.!?])\s+", f"{title or ''}. {lead}"):
        if _FUTURE_RE.search(sentence):
            continue
        for m in _HAPPEN_DAY_RE.finditer(sentence):
            day = (m.group(1) or m.group(2)).lower()
            if (now_local.weekday() - _WEEKDAYS.index(day)) % 7 >= 2:
                return day.capitalize()
        if _HAPPEN_WORD_RE.search(sentence):
            for m in _HAPPEN_HOLIDAY_RE.finditer(sentence):
                held = _happening_holiday(m, now_local)
                if held:
                    return held
    return ""


# a holiday this many days ahead or fewer is this year's, still to come: on Dec 29, "Fort Worth police warn against shooting
# guns on New Year's Eve" was read as last year's eve and its warning as a shooting a year gone (render 1443)
UPCOMING_HOLIDAY_DAYS = 7


def _happening_holiday(m: re.Match, now_local) -> str:
    """'the day after Christmas' -> 'the day after Christmas' when that day (Dec 26) is two or more days back; '' otherwise.
    A holiday that has not come yet this year is last year's, unless it is a week away or less: a warning, a plan, a forecast
    for this week's holiday is no happening. "A day after Christmas" and "day after Christmas" read as "the day after"."""
    from datetime import timedelta
    name = m.group(2) or m.group(4)
    eve = bool(m.group(3) or m.group(5))
    after = (m.group(1) or "").lower().endswith("day after")
    shift = (1 if after else 0) - (1 if eve else 0)
    today = now_local.replace(tzinfo=None)
    for year in (today.year, today.year - 1):
        day = _holiday_date(name, year)
        if day is None:
            return ""
        day += timedelta(days=shift)
        if day.date() <= today.date():
            break
        if (day.date() - today.date()).days <= UPCOMING_HOLIDAY_DAYS:
            return ""                       # this week's holiday, still ahead
    else:
        return ""
    if (today.date() - day.date()).days < 2:
        return ""
    phrase = m.group(0).strip()
    return re.sub(r"^(?:the |a )?day after\b", "the day after", phrase, flags=re.I) if after else phrase


# Nov 27, render 311: CBS Texas's "Pregnant prisoner escapes in corrections vehicle after officers stop at Whataburger in New
# Mexico" passed as Texas news on "Whataburger": a story the headline sets in another state is that state's news
OTHER_STATES = ("new mexico", "oklahoma", "louisiana", "arkansas", "arizona", "colorado", "kansas", "missouri", "nebraska", "nevada",
                "utah", "california", "florida", "georgia", "tennessee", "alabama", "mississippi", "kentucky", "ohio", "michigan",
                "illinois", "indiana", "wisconsin", "minnesota", "iowa", "new york", "new jersey", "pennsylvania", "virginia",
                "north carolina", "south carolina", "oregon", "idaho", "montana", "wyoming", "south dakota", "north dakota", "maryland",
                "massachusetts", "connecticut", "maine", "vermont", "new hampshire", "rhode island", "delaware", "west virginia",
                "alaska", "hawaii", "mexico")
_IN_OTHER_STATE_RE = re.compile(r"\b(?:in|near|outside|across) (?:the state of |rural |southern |northern |eastern |western |central )?"
                                r"(?:" + "|".join(re.escape(st) for st in OTHER_STATES) + r")\b(?! city)", re.I)


_TEXAS_BRANDS = ("h-e-b", "buc-ee", "whataburger")      # a Texas brand's store in another state is still that state's story


# Dec 3, render 479: KHOU's "Supreme Court weighs AR-15 bans. Here's how a Texas group is responding" (a Cook County, Illinois,
# ordinance and a Connecticut law; a Houston gun-safety group's worries) passed as Texas news: a national story told through a
# Texas group's reaction is the national outlets' story, and it is not Fort Worth's
_NATIONAL_SUBJECT_RE = re.compile(r"(?<!texas )\b(?:(?:u\.s\. |us )?supreme court|scotus|congress|white house|"
                                  r"(?:trump|biden) administration|pentagon|federal government|u\.s\. (?:senate|house))\b", re.I)
_TEXAS_REACTION_RE = re.compile(r"\b(?:here'?s how|how) (?:a |the |one |some )?(?:north )?texas\w* [\w' -]{0,40}?(?:is |are )?"
                                r"(?:respond|react|weigh|push)\w*|\btexans? (?:react|respond|weigh in)\w*|"
                                r"\btexas (?:groups?|leaders?|advocates?|lawmakers?|officials?|residents?) (?:react|respond|weigh in)\w*", re.I)


def texas_reaction_to_national(title: str) -> bool:
    """'Supreme Court weighs AR-15 bans. Here's how a Texas group is responding': a national institution's news, with a Texas
    group's reaction as the only Texas in it. The Texas Supreme Court is the state's own."""
    t = (title or "").replace("’", "'")
    return bool(_NATIONAL_SUBJECT_RE.search(t) and _TEXAS_REACTION_RE.search(t))


def another_states_story(title: str) -> bool:
    low = (title or "").lower()
    if any(re.search(r"\b" + re.escape(w) + r"\b", low) for w in PLACE_WORDS if w not in _TEXAS_BRANDS):
        return False
    return bool(_IN_OTHER_STATE_RE.search(low))


TARRANT_SIDE_WORDS = ("fort worth", "tarrant", "arlington", "keller", "southlake", "mansfield", "haltom", "hurst", "euless", "bedford",
                      "grapevine", "north richland", "benbrook", "burleson", "crowley", "white settlement", "saginaw", "watauga",
                      "azle", "weatherford")


_BIG_FIRE_RE = re.compile(r"\b(?:\d-alarm|two-alarm|three-alarm|four-alarm|five-alarm|massive|apartment complex|dozens|"
                          r"evacuat\w*|wildfire|grass fire|brush fire|acres)\b", re.I)


# Dec 24, render 1243: CBS News Texas' "3 children hospitalized after Christmas Eve house fire in Kaufman County, officials say"
# reached the session an hour after the rule held NBC 5's and WFAA's tellings of the same Forney fire: the counties the DFW tier
# scores (render 1242) are other cities' ground, as their towns are: every DFW county but Tarrant
_OTHER_DFW_COUNTY_NAMES = tuple(sorted(f"{c.replace('-', ' ')} county" for c in DFW_COUNTIES if c != "tarrant"))


# Dec 24, render 1249: two of the three children the Forney fire sent to hospitals died, and NBC 5's "Two children die after
# Christmas Eve house fire in Forney" still read as a fire with no one killed ("die" was not a death word). Three hours after the
# session skipped CBS News Texas' "3 children hospitalized ..." as another city's house fire, WFAA's "2 children dead after
# Christmas Eve house fire in Forney" was dropped as another outlet's version of the skipped story. A death the skipped telling
# did not carry is the development that makes it regional news, not the same story again
_DEATH_WORD_RE = re.compile(r"\b(?:dead|die|dies|died|dying|killed|kills|deadly|death|deaths|fatal|fatally|fatalities)\b", re.I)


def death_since(title: str | None, earlier: str | None) -> bool:
    """The headline reports a death that the earlier headline did not."""
    return bool(_DEATH_WORD_RE.search(title or "")) and not _DEATH_WORD_RE.search(earlier or "")


def another_citys_house_fire(title: str) -> bool:
    """'Dallas family escapes devastating Thanksgiving Day fire': one home's fire in another DFW city, with no one killed, is that
    city's news (Nov 27, render 301; the Forney fires of Nov 30 and Dec 24 with people airlifted too, renders 419 and 1242); a
    death, a multi-alarm or a wildfire stays regional news."""
    low = (title or "").lower()
    if any(w in low for w in TARRANT_SIDE_WORDS) or not fire_incident(title):
        return False
    places = set(OTHER_METROS) | set(_NON_TARRANT_PLACES) | set(_OTHER_DFW_COUNTY_NAMES)
    if not any(re.search(r"\b" + re.escape(m) + r"\b", low) for m in places):
        return False
    if _BIG_FIRE_RE.search(title or ""):
        return False
    return not (any(w in low for w in ("dead", "dies", "died", "killed", "kills", "deadly", "death", "fatal"))
                or _DEATH_WORD_RE.search(low))


def another_citys_blotter(title: str) -> bool:
    """'Juvenile shot in vehicle in stable condition, Dallas police say no arrests made yet': a single shooting with no death
    and no arrest in another DFW city is that city's police blotter, not Fort Worth news."""
    low = (title or "").lower()
    if any(w in low for w in ("fort worth", "tarrant", "arlington", "keller", "southlake", "mansfield", "haltom", "hurst", "euless", "bedford",
                              "grapevine", "north richland", "benbrook", "burleson", "crowley", "white settlement", "saginaw", "watauga", "azle", "weatherford")):
        return False
    return bool(_BLOTTER_RE.search(low)) and not any(w in low for w in ("dead", "dies", "died", "killed", "kills", "deadly", "death", "fatal",
                                                                        "murder", "homicide", "manhunt", "amber alert"))


# roads and places a Fort Worth driver uses: a closure on one of them is this page's traffic news
FORT_WORTH_SIDE_TRAFFIC = ("fort worth", "tarrant", "arlington", "grand prairie", "keller", "southlake", "mansfield", "haltom", "hurst",
                           "euless", "bedford", "grapevine", "north richland", "benbrook", "burleson", "crowley", "white settlement",
                           "saginaw", "watauga", "azle", "weatherford", "colleyville", "i-30", "interstate 30", "i-20", "interstate 20",
                           "i-35w", "35w", "i-820", "loop 820", "sh 360", "highway 360", "state highway 360", "sh 183", "highway 183",
                           "airport freeway", "sh 121", "highway 121", "sh 114", "highway 114", "chisholm trail", "dfw airport",
                           "trinity railway express", "trinity metro", "tex rail", "texrail")


# Dec 25, render 1272: WFAA's "1 dead, 3 hospitalized after Christmas Eve crash in Collin County" (a Blue Ridge wreck DPS worked)
# was dropped as another city's traffic, the rule for a closure on another city's roads. A crash that kills someone is regional
# news, like a deadly house fire (the Forney fire, render 1249) or a killing in another city's blotter, and WFAA's "3 killed, 2
# seriously injured in early morning North Texas crash" (render 1079) was Arlington's. A tribute to people a crash killed is still
# the town's own story ("Frisco triathletes honor two cyclists killed in crash")
_TRIBUTE_RE = re.compile(r"\b(?:honou?rs?|honou?red|honou?ring|remembers?|remembered|remembering|memorials?|vigils?|mourns?|"
                         r"mourned|mourning|tributes?|anniversary)\b", re.I)


def another_citys_traffic(title: str) -> bool:
    """'Northbound Dallas North Tollway to close overnight at Northwest Highway' (Nov 23): a closure on Dallas's own roads is
    Dallas's traffic; a Fort Worth-side road or a road between the two cities (I-30, I-20, SH 360, SH 183, DFW Airport) stays,
    and so does a crash that killed someone, unless the headline is a tribute (render 1272)."""
    low = (title or "").lower()
    if _DEATH_WORD_RE.search(low) and not _TRIBUTE_RE.search(low):
        return False
    return not any(w in low for w in FORT_WORTH_SIDE_TRAFFIC)


OTHER_METRO_AGENCIES = ("hpd", "apd", "sapd", "harris county", "travis county", "bexar county", "el paso county", "houston isd", "austin isd")


_STATEWIDE_SECTIONS = {"texas", "state", "statewide", "politics", "education", "weather", "health", "business", "sports", "crime",
                       "traffic", "national", "nation-world", "world", "investigations", "verify", "elections", "border",
                       "studentnewsnow", "student-news-now"}   # and any "texas-..." series ("texas-missing": a Fort Worth cold case)


# Dec 7, render 619: KXAN's "Tesla, SpaceX call off merger plans after failing to reach deal" (kxan.com/news/national-news/...)
# passed as Texas news on "Tesla" and "SpaceX", two Texas-based companies on the Texas keyword list, and went to an aerial of the
# Starbase launch site. A station's national section carries the wire's national stories: one whose headline names no Texas
# place or team is not Texas news for the companies in it.
_NATIONAL_SECTION_RE = re.compile(r"/(?:national-news|national-international|national|nation-world|nation-now|nation|us-news|us-world|"
                                  r"world-news|world)/", re.I)


def national_section_url(url: str) -> bool:
    path = re.sub(r"^[a-z]+://[^/]+", "", (url or "").lower())
    return bool(_NATIONAL_SECTION_RE.search(path))


def other_metro_url(url: str) -> bool:
    """A station that files a story under its own city ("kxan.com/news/local/austin/...") calls it that city's local news:
    Nov 24, KXAN's "Save Muny deal sparks concerns about future of Austin research lab" (a golf course deal) passed as Texas
    sports, the one beat the other-metro headline check leaves alone."""
    low = (url or "").lower()
    if any(f"/local/{m.replace(' ', '-')}/" in low for m in OTHER_METROS):
        return True
    # Dec 1, render 442: KVUE's "Wimberley residents voice concerns over proposed Aqua Texas wastewater expansion plan"
    # (kvue.com/article/news/local/hays-county/...) passed as Texas business: a station files its own metro's stories
    # by county too, and a county outside the Metroplex is another region's local news
    m = re.search(r"/local/([a-z-]+)-county/", low)
    if m and m.group(1) not in DFW_COUNTIES:
        return True
    # Dec 3, render 491: KXAN's "'OG' beauty YouTuber to be in Kyle for a meet-and-greet this Saturday" (kxan.com/news/local/
    # hays/kyle/...) passed as Texas news on "a Central Texas H-E-B": an out-of-market station's local section named for an
    # area ("hays", "williamson") is that area's news; its statewide stories sit under /local/texas/ or straight under /local/
    m = re.search(r"/local/([a-z]+(?:-[a-z]+){0,2})/[a-z]", low)    # a short slug is followed by its id ("/x/285-1"), an area by more words
    if m and any(st in low for st in OTHER_METRO_STATIONS) and m.group(1) not in _STATEWIDE_SECTIONS \
            and not m.group(1).startswith("texas") and m.group(1).removesuffix("-county") not in DFW_COUNTIES:
        return True
    # Nov 27, render 304: KXAN's "State Theatre to host free Texas vs. Texas A&M rivalry watch party" (kxan.com/things-to-do/):
    # another metro station's things-to-do section lists that city's events
    return any(st in low for st in OTHER_METRO_STATIONS) and bool(re.search(r"/(?:things-to-do|events|entertainment/events)/", low))


# Dec 21, render 1099: KVUE's "Fire causes closure of Whataburger near SH 130 in Hutto" (kvue.com/article/news/local/<slug>/...)
# passed as Texas news: the station's links no longer carry the county folder the URL check reads (render 442), but its feed
# still tags the item with the county ("williamson-county"), and a county outside the Metroplex is another region's local news
_COUNTY_TAG_RE = re.compile(r"([a-z]+(?:-[a-z]+)?)-county")


def other_metro_tags(story) -> bool:
    """An out-of-market station's feed item tagged only with counties outside the Metroplex ("williamson-county",
    "hays-county") is that county's local story; one that also names a Metroplex county is not."""
    src = f"{story.source or ''} {story.url or ''}".lower()
    if not any(st in src for st in OTHER_METRO_STATIONS):
        return False
    counties = set()
    for t in (story.extra or {}).get("feed_tags") or []:
        m = _COUNTY_TAG_RE.fullmatch(re.sub(r"\s+", "-", str(t).strip().lower()))
        if m:
            counties.add(m.group(1))
    return bool(counties) and not counties & DFW_COUNTIES


# Nov 26, render 283: KXAN's "Rabid dog found in San Marcos as Texas rabies cases top 2025 totals" passed for "Texas" in its
# second clause: the headline's own story (its first clause) is set in another metro, and the state's count is the context
_CLAUSE_SPLIT_RE = re.compile(r"\s+(?:as|while|amid|after|but|with)\s+|[;:—–]\s*|,\s+")
_OUR_TITLE_PLACES = ("fort worth", "tarrant", "dfw", "north texas", "arlington", "keller", "southlake", "mansfield")


def other_metro_title(title: str) -> bool:
    """'HPD: Teens find man\'s body in elevator shaft of abandoned downtown Houston building': a headline set in another metro,
    with none of our places in it, is that metro's local story whatever its beat."""
    low = (title or "").lower()
    # "Port Arthur, Texas, family": the state after another city's name places the story there; it does not make it statewide
    low = re.sub(r"\b(" + "|".join(re.escape(m) for m in OTHER_METROS) + r"),\s+(?:texas|tx)\b,?", r"\1", low)
    first = _CLAUSE_SPLIT_RE.split(low, maxsplit=1)[0]
    if (not any(w in first for w in _OUR_TITLE_PLACES + ("texas",))
            and re.search(r"\bin (?:downtown |north |south |east |west |northwest |northeast |southwest |southeast )?(?:"
                          + "|".join(re.escape(m) for m in OTHER_METROS) + r")\b", first)):
        return True                         # "Rabid dog found in San Marcos as Texas rabies cases top 2025 totals"
    if any(w in low for w in _OUR_TITLE_PLACES + ("texas",)):
        return False
    return any(re.search(r"\b" + re.escape(m) + r"\b", low) for m in OTHER_METROS + OTHER_METRO_AGENCIES)


# Dec 21, render 1118: KVUE's "Pregnant woman from Austin previously detained at Dilley Detention Center released from ICE
# custody" ("The attorney for 29-year-old Carolina Ortega Tovar says she was released from ICE custody on Monday.") was held only
# by the day's politics cap, and so would have come back the next morning. A politics headline may name another metro (Austin
# is the Capitol's city), but a person from another metro ("woman from Austin", "Houston man", "San Antonio family") is that
# metro's local story whatever its beat: one person's immigration case is not the Legislature's
_PERSON_NOUN = (r"(?:man|men|woman|women|teens?|teenagers?|girls?|boys?|mothers?|fathers?|moms?|dads?|famil(?:y|ies)|couples?|"
                r"students?|residents?|veterans?|child|children|bab(?:y|ies)|toddlers?|grandmothers?|grandfathers?|pastors?|"
                r"nurses?|doctors?|teachers?|workers?|immigrants?|migrants?|asylum seekers?|dreamers?)")
_METRO_ALT = "|".join(re.escape(m) for m in OTHER_METROS)
_OTHER_METRO_PERSON_RE = re.compile(
    r"\b" + _PERSON_NOUN + r"\s+(?:from|of)\s+(?:" + _METRO_ALT + r")\b|"
    r"\b(?:" + _METRO_ALT + r")(?:-area| area)?\s+(?:[a-z'-]+\s+)?" + _PERSON_NOUN + r"\b", re.I)


def other_metro_person(title: str) -> bool:
    """'Pregnant woman from Austin ... released from ICE custody', 'Houston man deported': one person from another metro is
    that metro's local story, whatever its beat (render 1118). Not when our places or the whole state are in the headline."""
    low = (title or "").lower()
    if any(w in low for w in _OUR_TITLE_PLACES + ("texas",)):
        return False
    return bool(_OTHER_METRO_PERSON_RE.search(low))


# Dec 30, render 1452: the Texas Tribune's "Exiting Chip Roy wants GOP to be the party of more than just tax cuts and business
# interests" ("WASHINGTON — In December of 2025, Rep. Chip Roy, R-Austin, offered an amendment to a bill ...": an exit interview
# about an Austin-area congressman's record in the House, opening on another state's member's federal bill) passed as Texas
# politics and was drafted with his portrait: the Texas tier read the outlet and the lead, and the headline names the member
# alone. A story filed from Washington about one House member whose party tag puts his home outside our metro ("R-Austin",
# "D-Houston", "R-Georgia") is that district's news, and his record in Congress is national politics, which the page leaves to
# others. Ours stay ours (Veasey, D-Fort Worth; any member from the Metroplex), and so do a statewide race or office the
# headline names (a Senate bid, an attorney general primary), the state's delegation as a whole ("Texas Republicans ...") and a
# tag that names no district ("R-Texas"). A state legislator's tag ("Rep. Joe Moody, D-El Paso") comes in a story filed from
# Austin, never from Washington
_WASHINGTON_DATELINE_RE = re.compile(r"^\s*WASHINGTON(?:,?\s+D\.\s?C\.)?(?:\s*\((?:AP|Reuters|AFP)\))?\s*[—–-]{1,2}\s")
_HOUSE_MEMBER_TAG_RE = re.compile(
    r"\b(?:U\.\s?S\.\s+)?(?:Rep\.|Representative|Congressman|Congresswoman)\s+((?:[A-Z][\w'’.-]*\s+){0,3}[A-Z][\w'’-]+)\s*,\s*"
    r"[RDI]-([A-Z][A-Za-z.'’ -]*?[a-z.])(?=\s*[,;)]|\s+(?:and|who|said|says|has|had|is|was)\b)")
_STATEWIDE_RACE_RE = re.compile(r"\b(?:senate|senators?|sen\.|governor'?s?|gubernatorial|lt\. gov\.?|lieutenant governor|"
                                r"attorney general|comptroller|land commissioner|agriculture commissioner|"
                                r"railroad commission(?:er)?|statewide|primary|primaries|runoff|campaign|candidacy|race|"
                                r"election|ballot|delegation|abbott|paxton|patrick|cornyn|cruz|talarico)\b", re.I)
# members' home towns in the Metroplex that the incident and civic lists leave out (Gooden, R-Terrell; Fallon, R-Sherman)
_METROPLEX_MEMBER_HOMES = ("terrell", "sherman", "denison", "anna", "lancaster", "addison", "wylie", "rockwall", "heath",
                           "prosper", "melissa", "frisco", "plano", "dfw", "north texas")
_NAME_SUFFIXES = ("Jr", "Sr", "II", "III", "IV")


def other_regions_house_member(title: str, summary: str) -> str:
    """'Exiting Chip Roy wants GOP to be ...' (WASHINGTON — 'Rep. Chip Roy, R-Austin, ...'): the member of the House from
    outside our metro whom a story filed from Washington is about (the headline names them), or ''. Never one of ours, a tag
    that names no district, or a headline with our places, the state or a statewide race or office in it (render 1452)."""
    lead = (summary or "")[:600]
    if not _WASHINGTON_DATELINE_RE.match(lead):
        return ""
    low = (title or "").lower()
    if any(w in low for w in _OUR_TITLE_PLACES + ("texas", "texan")) or _STATEWIDE_RACE_RE.search(title or ""):
        return ""
    ours = set(_TARRANT_PLACES + _NON_TARRANT_PLACES + _INCIDENT_CITIES + _METROPLEX_MEMBER_HOMES)
    subject = ""
    for m in _HOUSE_MEMBER_TAG_RE.finditer(lead):
        home = m.group(2).strip().lower()
        if home in ours or home in ("texas", "tex.", "tx"):
            return ""                       # one of ours is in it, or a tag that places no one
        names = [t for t in m.group(1).split() if t.rstrip(".") not in _NAME_SUFFIXES]
        if names and not subject and re.search(r"\b" + re.escape(names[-1]) + r"\b", title or ""):
            subject = " ".join(names)
    return subject


_METRO_EVENT_RE = re.compile(r"\b(?:rodeo|livestock show|stock show|state fair|county fair|festival|parade|concert series|"
                             r"lineup|line-up|performers|headliners?)\b", re.I)


def other_metro_event(title: str) -> bool:
    """'Parker McCollum, Lyle Lovett revealed as final performers announced for 2027 San Antonio Rodeo' (Nov 24, KENS 5): another
    metro's rodeo or festival is that city's calendar, whatever beat its keywords file it under (rodeo read as sports)."""
    return other_metro_title(title) and bool(_METRO_EVENT_RE.search(title or ""))


def other_metro_roundup(title: str) -> bool:
    """'Austin weekend: Theater performances, Bastrop B-day', 'Things to do in Houston this weekend': another city's events
    calendar, however good the weekend is there."""
    low = (title or "").lower()
    return bool(_ROUNDUP_RE.search(low)) and any(re.search(r"\b" + re.escape(m) + r"\b", low) for m in OTHER_METROS) and "fort worth" not in low and "tarrant" not in low


STATEWIDE_WORDS = ("amber alert", "manhunt", "statewide", "across texas", "texas dps", "border patrol", "cartel", "human smuggling",
                   "ercot", "texas rangers investigat")      # a highway's name alone is not statewide news: a crash on San Antonio's I-35 is San Antonio's

# Nov 27, render 305: KENS 5's "Suspect arrested after alleged shooting, pursuit involving DPS trooper in downtown San Antonio"
# passed as statewide news for "A Texas DPS trooper" in its summary. An agency's name says who answered the call, not how far
# the news reaches: DPS troopers, Border Patrol agents and the Texas Rangers work every city in the state, so a story its
# headline or first line sets in another metro stays that metro's news. Only a word about the story's reach carries it.
# (Dec 7, render 639: KXAN's "Texas Blue Alert: Man sought after injuring law enforcement officer" was dropped as Austin's
# crime: DPS sends a Blue Alert to the whole state, like an Amber Alert)
_STATEWIDE_REACH = ("amber alert", "blue alert", "manhunt", "statewide", "across texas", "ercot")
_IN_OTHER_METRO_RE = re.compile(r"\bin (?:downtown |north |south |east |west |northwest |northeast |southwest |southeast )?(?:"
                                + "|".join(re.escape(m) for m in OTHER_METROS) + r")\b")


def set_in_other_metro(title: str, summary: str = "") -> bool:
    """The headline, or the summary's first sentence, puts the story in another Texas metro and never in ours."""
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=1)[0]
    text = f"{title or ''} {lead}".lower()
    if any(w in text for w in _OUR_TITLE_PLACES):
        return False
    return other_metro_title(title) or bool(_IN_OTHER_METRO_RE.search(text))


# Dec 4, render 510: CBS News Texas's "Family questions Texas DPS efforts to notify them after veteran's fatal West Texas crash"
# (a single-vehicle crash on I-10 near Van Horn, an Oklahoma family) passed as statewide traffic on "Texas DPS": the agency
# works every highway, and a crash, a death or a shooting set in another part of the state is that region's news. A flood,
# a tornado, a wildfire or a hurricane there is still everyone's.
_BIG_DISASTER_WORDS = ("flood", "tornado", "wildfire", "hurricane", "explosion", "evacuat", "derail", "outage", "amber alert",
                       "blue alert")

# Dec 5, render 542: CBS News Texas's "Human smuggling leader gets life in prison after Texas border crash killed 3, injured 3
# others" (a 2024 rollover in Del Rio, a Western District of Texas case) passed as statewide crime on "human smuggling" and was
# drafted as a text card: the border is a region of its own, and a case set there is the border's news, however the state
# follows smuggling. Border towns that are also surnames (Zapata, Reynosa, Matamoros, Juárez) count only after "in" or "near";
# "Del Rio" only as a place
_BORDER_PLACE_RE = re.compile(
    r"\b(?:texas border|(?:texas|u\.?s\.?)[- ]mexico border|border (?:city|cities|town|towns|county|counties|community|"
    r"communities|crossings?|bridge|checkpoint|sector)|ports? of entry|eagle pass|rio grande city|piedras negras|"
    r"ciudad acu[ñn]a|nuevo laredo|ciudad ju[áa]rez|brackettville|"
    r"(?:in|near|outside|from|to) (?:del rio|zapata|reynosa|matamoros|ju[áa]rez)|del rio(?:,? (?:texas|tx)| sector| police))\b")


def set_in_other_region(title: str, summary: str = "") -> bool:
    """The headline, or the summary's first sentence, sets the story in another region of Texas ('a West Texas crash', 'a
    Texas border crash') and never in ours, and it is not a disaster the whole state follows."""
    lead = re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=1)[0]
    text = f"{title or ''} {lead}".lower()
    if any(w in text for w in _OUR_TITLE_PLACES) or "north central texas" in text:
        return False
    if any(w in text for w in _BIG_DISASTER_WORDS):
        return False
    if _BORDER_PLACE_RE.search(text):
        return True
    return any(re.search(r"\b" + re.escape(r) + r"\b", text) for r in OTHER_REGIONS if r != "the valley")


# Dec 4, render 509: KXAN's "Restaurant Crashes: Could safety barriers prevent injuries and deaths in Texas?" ("A KXAN
# investigation found 276 crashes involving restaurants across Texas since 2016, including at least 15 in Austin") passed as
# statewide traffic on "across Texas" and was drafted as a text card: an out-of-market station's own investigation counts
# the state to tell its series' story, and a tally since 2016 is no event the whole state follows today
_STATION_INVESTIGATION_RE = re.compile(r"\b(?:" + "|".join(OTHER_METRO_STATIONS) + r")(?:[ -]?\d{1,2})?(?: news| defenders)? "
                                       r"(?:investigat\w*|analysis|data analysis|review of)\b|"
                                       r"\b(?:investigation|analysis) (?:by|from) (?:" + "|".join(OTHER_METRO_STATIONS) + r")\b")


def station_investigation(story) -> bool:
    """'A KXAN investigation found ...', 'KHOU 11 Investigates', 'a KENS 5 analysis of state data': another metro's station
    telling its own enterprise story, which no "across Texas" in it turns into statewide news."""
    src = f"{story.source or ''} {story.url or ''}".lower()
    if not any(st in src for st in OTHER_METRO_STATIONS):
        return False
    return bool(_STATION_INVESTIGATION_RE.search(story.text()))


# Dec 7, render 639: KVUE's "Could Texas ban new toll roads? New bill aims to make existing toll roads free once paid off" was
# filed as traffic for its toll roads and dropped as "other-metro traffic, not statewide"; CBS News Texas's "Mother of dead teen
# grateful for new Texas law requiring alcohol ID scans", KHOU's "Powerball, Mega Millions and scratch-offs: What two Texas bills
# could change" and "Texas bill could sideline college athletes who bet on their own games" went the same way as traffic, events
# and food. A bill or a new state law is the Legislature's news for the whole state, whatever it regulates: politics. A headline
# that sets it in another metro ("Harris County Sheriff's Office prepares for ICE agreement under new Texas law") stays that
# metro's story; "in Austin" is the Capitol.
# Dec 8, render 671: the Fort Worth Report's "Bill seeks to shut off water projects 50 years in planning, including Marvin
# Nichols" (HB 1328, which would drop the reservoir from state water planning) was filed as business for the Texas Water
# Development Board in its lead and held by the day's business cap: a bill that seeks, aims, targets or proposes is the
# Legislature's news too. Only the singular "bill" opens the phrase, so "Bills aim to clinch the AFC East" stays sports.
# Dec 17, render 960: KXAN's "1 anti-trans bill pre-filed for 2027 Texas legislative session; 200+ anti-LGBTQ bills filed in
# 2025" was filed as other and went out as politics by hand: a bill that is pre-filed, and the Texas legislative session, are
# the Legislature's news like a bill that is filed. Over the 19,880 past headlines, only that one uses either phrase.
# Dec 29, render 1439: the Fort Worth Report's "Lawmakers file slew of data center bills. Two could drive fines, increase water
# usage transparency" matched no category's words and was filed as other, held by the day's spent other cap with two politics
# posts left: lawmakers or legislators who file, introduce or propose bills are the Legislature's news, "Texas" before them or not
_LAW_NOUN = (r"(?:bills?|laws?|legislation)\b(?! (?:firms?|schools?|offices?|enforcement|clinics?|centers?|library|degrees?|students?|"
             r"graduates?|practice|partners?|professors?|deans?|review|journal|payments?|pay|due|collectors?)\b)")
_STATE_LAW_RE = re.compile(r"\btexas " + _LAW_NOUN + r"|\b(?:new|proposed) (?:state |texas )?" + _LAW_NOUN +
                           r"|\b(?:house|senate) bills?\b|\b(?:hb|sb) ?\d+\b|\btexas (?:house|senate)\b|"
                           r"\b(?:bill|legislation) (?:passes|passed|filed|signed|advances|clears|heads to|"
                           r"seeks|aims|targets|proposes)\b|"
                           r"\b(?:texas|state) (?:lawmakers?|legislators?|legislature)\b|"
                           r"\b(?:lawmakers?|legislators?) (?:files?|filed|filing|introduc(?:es?|ed|ing)|propos(?:es?|ed|ing)|"
                           r"unveil(?:s|ed|ing)?|draft(?:s|ed|ing)?) (?:[\w'’-]+ ){0,5}?" + _LAW_NOUN + r"|"
                           r"\bpre-?fil(?:es?|ed|ing)\b|\btexas legislative sessions?\b", re.I)


# Dec 21, render 1122: the Fort Worth Report's "Could bill put high-speed rail back on track? One proposal excludes Fort Worth,
# Arlington" (House Bill 270, filed for the 90th Legislature) was filed as traffic and drafted past the day's three politics
# posts. A headline's bare "bill" after a modal or a question word is the Legislature's ("Could bill put ...", "Would a bill
# ban ..."); read as written, so "Could Bill Belichick ..." stays a man, and "bill collectors" stay debt
_HEADLINE_BILL_RE = re.compile(r"\b(?:[Cc]ould|[Ww]ould|[Cc]an|[Ww]ill|[Mm]ight|[Ss]hould|[Hh]ow|[Ww]hy|[Ww]hat) (?:a |the |new |this |one )?"
                               r"bills?\b(?! (?:collectors?|collection|payments?|pay|paying|due|of (?:rights|sale|lading))\b)")


def state_legislation(title: str) -> bool:
    """A Texas bill or a new state law in the headline, set in no other metro: the Legislature's news, for the whole state."""
    low = (title or "").lower()
    if not (_STATE_LAW_RE.search(low) or _HEADLINE_BILL_RE.search(title or "")):
        return False
    low = re.sub(r"\b(?:in|to|from|at) austin\b", " ", low)       # the Capitol, not the city's own news
    return not any(re.search(r"\b" + re.escape(m) + r"\b", low) for m in OTHER_METROS + OTHER_METRO_AGENCIES)


# Dec 25, render 1283: NBC 5's "Future of Flock cameras in North Texas could become clearer in 2027" (proposed legislation, the
# state funding the governor halted in August, the privacy and oversight of the plate readers police use) was filed as crime
# for "police" alone, one keyword against politics' one (Greg Abbott) and business's one (Flock's CEO), and dropped as
# "another city's crime from in August" for Dallas's cameras and the month the money stopped. A headline about license plate
# cameras whose headline or lead tells their funding, rules, contracts or oversight, and no crime in the headline (checked
# before this), is the cities' and the state's policy: politics, never a crime card. "Flock" counts only as the company's
# name, capitalized and with its cameras, so fans who flock to a game stay sports (images.subject.PLATE_CAMERA_RE)
_CAMERA_POLICY_RE = re.compile(r"\b(?:legislat\w*|lawmakers?|bills?|laws?|fund(?:s|ed|ing)?|grants?|contracts?|councils?|"
                               r"commissioners?|privacy|oversight|regulat\w*|polic(?:y|ies)|audits?|bans?|paused?|halt\w*|"
                               r"votes?|voted|approv\w*|budgets?|misuse|civil liberties|ACLU|data)\b", re.I)


def plate_camera_policy(title: str, summary: str) -> bool:
    """License plate cameras' funding, rules or oversight ("Future of Flock cameras in North Texas could become clearer in
    2027": proposed legislation, halted state funding), told in the headline or the lead: policy news (render 1283)."""
    from .images.subject import PLATE_CAMERA_RE
    if not PLATE_CAMERA_RE.search(title or ""):
        return False
    return bool(_CAMERA_POLICY_RE.search(f"{title or ''} {(summary or '')[:400]}"))


def statewide(story) -> bool:
    """News the whole state follows: an Amber Alert, a manhunt, the grid. An agency's name counts only for a story no other
    metro claims, and a station's own investigation is that station's series."""
    text = story.text()
    if any(w in text for w in _STATEWIDE_REACH if w not in ("across texas", "statewide")):
        return True
    if station_investigation(story):
        return False
    if any(w in text for w in _STATEWIDE_REACH):
        return True
    return any(w in text for w in STATEWIDE_WORDS) and not set_in_other_metro(story.title, story.summary or "") \
        and not set_in_other_region(story.title, story.summary or "") and not other_metro_slug(story)


# Dec 27, render 1355: KENS 5's "Texas Rangers investigating a shooting between police, man with pickaxe in Fair Oaks Ranch"
# (kens5.com/article/news/crime/texas-crime-san-antonio-shooting-police-man-pickaxe-fair-oaks-ranch/273-...) passed as statewide
# crime on "Texas Rangers investigating": the headline names a suburb no list of ours knows, but the station's own link files it
# under San Antonio, and an agency's name does not carry a story the station itself calls another metro's (render 305)
def other_metro_slug(story) -> bool:
    """An out-of-market station's link whose slug names another metro ('texas-crime-san-antonio-shooting-...') is that metro's
    story, unless the headline or its first line names one of our places."""
    return bool(slug_metro(story))


# Dec 31, render 1481: KENS 5's "H-E-B Cinema on Will's Plaza returns with 12 free outdoor movies in 2027: See the lineup" waited
# in the queue as Texas culture news: neither the headline nor the lead names a city, and the link (.../heb-cinema-wills-plaza-
# returns-free-outdoor-movies-2027-lineup-san-antonio-downtown-...) files it under San Antonio, as the station's link does a crime
# (render 1355)
def slug_metro(story) -> str:
    """The other metro an out-of-market station's link files a story under ('san antonio'), when its headline and first line
    name none of our places; '' otherwise."""
    src = f"{story.source or ''} {story.url or ''}".lower()
    if not any(st in src for st in OTHER_METRO_STATIONS):
        return ""
    lead = re.split(r"(?<=[.!?])\s+", (story.summary or "").strip(), maxsplit=1)[0]
    if any(w in f"{story.title or ''} {lead}".lower() for w in _OUR_TITLE_PLACES):
        return ""
    segments = [s for s in urlsplit(story.url or "").path.lower().split("/") if s.count("-") >= 3 and re.search(r"[a-z]{3}", s)]
    if not segments:
        return ""
    slug = f"-{max(segments, key=len)}-"
    return next((m for m in OTHER_METROS if m not in ("dallas", "denton", "plano", "frisco", "mckinney")
                 and f"-{m.replace(' ', '-')}-" in slug), "")


_STOP = {"the", "a", "an", "of", "in", "on", "at", "to", "for", "and", "or", "with", "after", "as", "by", "is", "are", "was", "be",
         "from", "its", "it", "this", "that", "new", "fort", "worth", "texas", "tx", "says", "say", "said", "will", "over", "into", "up"}


def title_key(title: str) -> frozenset[str]:
    words = re.findall(r"[a-z0-9']+", (title or "").lower())
    return frozenset(w for w in words if len(w) > 2 and w not in _STOP)


TEAM_ALIASES = {"longhorns": "texas", "horns": "texas", "razorbacks": "arkansas", "hogs": "arkansas", "horned frogs": "tcu", "frogs": "tcu",
                "utes": "utah", "mavs": "mavericks", "aggies": "texas a&m", "red raiders": "texas tech", "mustangs": "smu",
                "mean green": "unt", "north texas": "unt", "sooners": "oklahoma", "bears": "baylor", "cougars": "houston",
                "fighting irish": "notre dame", "wildcats": "kansas state", "cyclones": "iowa state", "jayhawks": "kansas"}
_TEAM_STOP = {"no", "the", "a", "on", "in", "at", "senior", "day", "night", "week", "game", "series", "season", "home", "finale",
              "big", "sec", "nfl", "nba", "mlb", "nhl", "mls", "college", "football", "playoff", "playoffs", "title", "after", "as",
              # Dec 5, render 550: AP's SEC title game preview and ESPN's Texas Tech story shared "Texas" (of Texas Tech) and
              # "CFP", two "teams": the playoff, a conference and a weekday are no team
              "cfp", "conference", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
              # places and people are not teams (Nov 22: "Fort" + "Worth" made a van crash and a house fire "the same game"
              # as a shooting, and both were dropped)
              "fort", "worth", "tarrant", "county", "city", "police", "north", "south", "east", "west", "downtown", "man", "woman",
              "minors", "teen", "officials", "firefighters", "residents", "family"}
_SCORE_RE = re.compile(r"\b\d{1,3}-\d{1,3}\b")
# Dec 28, render 1389: ESPN's "Jaguars send Cowboys to fourth straight loss, remain in play for AFC's No. 2 seed" read as no
# result ("loss to" was one, "send ... to fourth straight loss" was not), so it was not the game NBC 5's "Cowboys show heart, but
# late rally fails in loss to Jacksonville" (out at 7:20 am) told, and its picture was AT&T Stadium, a stand-in for the game. A
# team that sends, hands or deals a named side its Nth straight loss, or a loss by a score, won. A market's run is no game ("Tech
# selloff sends Nasdaq to third straight loss"), and "worst loss since April" is no run. Not in _RESULT_RE: "Court hands Texas
# third straight loss" names no team, so the form counts only through handed_loss, which wants one
_HANDED_LOSS = (r"(?:sends?|sent|sending|hands?|handed|handing|deals?|dealt|dealing|saddles?|saddled) (?:the )?"
                r"(?!(?:Dow|Nasdaq|S&P|Wall Street|stocks?|markets?|shares|bitcoin|crypto|oil|treasur\w*|bonds?|the)\b)"
                r"(?-i:(?:No\. \d+ |#\d+ )?[A-Z][\w'’.&-]*(?: [A-Z][\w'’.&-]*){0,3}) (?:to |with )?(?:a |an |its |their |the )?"
                r"(?:(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\d{1,2}(?:st|nd|rd|th))"
                r"(?:[ -](?:straight|consecutive|successive|road|home|overtime|OT|conference|division(?:al)?|league))*"
                r"|\d{1,3}-\d{1,3}(?: (?:road|home|overtime|OT))?) (?:loss(?:es)?|defeats?|setbacks?)")
# Dec 30, render 1454: NBC 5 DFW's "Toolson's 14 points, Harding's double-double push TCU past Oral Roberts" (out at 6:26) read
# as no result, so TCU Athletics' "Win Streak hits Seven with 78-67 win over Oral Roberts" was drafted as news of its own two hours
# later. Players, a run or a shot that push, lift, carry, power, propel, lead or send a named team past or over a named opponent
# tell its win; a bill that pushes the state "over the limit" names no opponent. Render 1455: WFAA Sports' "Pinto and Giroux lead
# the Senators past the Stars, 5-2" put "the" before the opponent, and the form read no result
_PUSHED_PAST = (r"(?:push(?:es|ed)?|lift(?:s|ed)?|propel(?:s|led)?|carr(?:y|ies|ied)|power(?:s|ed)?|leads?|led|"
                r"sends?|sent)\s+(?:the\s+)?(?-i:(?:No\. \d+ |#\d+ )?[A-Z])[\w'’.&-]*(?:\s+(?-i:[A-Z])[\w'’.&-]*){0,3}"
                r"\s+(?:past|over)\s+(?:the\s+)?(?-i:(?:No\. \d+ |#\d+ )?[A-Z])\w*")
PUSHED_PAST_RE = re.compile(r"\b" + _PUSHED_PAST, re.I)
_RESULT_RE = re.compile(r"\b(?:falls? to|fell to|tops?|topped|beats?|edges?|edged|routs?|routed|blows? out|blew out|wins? over|"
                        r"loss to|loses to|lost to|comes? up short|came up short|seals?|sealed|holds? on|held on|knocks? off|"
                        r"outduels?|takes? down|dominates?|dominated|crush(?:es|ed)?|cruises? past|rolls? past|rall(?:y|ies|ied) past|"
                        + _PUSHED_PAST + r"|"
                        # Dec 19, render 1052: ESPN's "Texas rolls over Boise State, setting up quarterfinal date vs. Wake in Rose
                        # Bowl" went out at 7:51 as no result ("rolls past" was one, "rolls over" was not), so NBC 5 DFW's "Manning
                        # and Wingo power No. 5 Texas over No. 12 Boise State 44-18 in CFP first round" was another game and waited
                        # for the morning's Texas share. A team that rolls over a named opponent won; a truck rolls over on a road,
                        # or over the road it names ("rolls over I-35W railing")
                        r"roll(?:s|ed)? over (?!(?:I-|Interstate|Highway|Hwy|U\.?S\.? |SH |State Highway|Loop|Spur|FM |Farm)\b)"
                        r"(?-i:(?:No\. \d+ |#\d+ )?[A-Z])\w*|rolled past|"
                        # Dec 21, render 1103: TCU Athletics' "TCU Holds off Cincinnati Behind Double-Double from Silva" read as no
                        # result, so it was not the game NBC 5's "Silva has double-double, key buckets for No. 12 TCU women in win
                        # over Cincinnati" (out at 7:26) told, and it waited for a retry as news of its own. A team that holds off a
                        # named opponent, or a late rally, won; a council holds off on a vote
                        r"(?:holds?|held|holding) off (?!(?:on|until|till|for|from|making|deciding|voting|a|an|the)\b)"
                        r"(?-i:(?:No\. \d+ |#\d+ )?[A-Z])\w*|"
                        r"(?:holds?|held|holding) off (?:a |an |the )?(?:[\w'’-]+ ){0,2}(?:rally|charge|comeback|surge)\b|"
                        r"stuns?|stunned|upsets?|shuts? out|blanks?|outlasts?|ends? in|ended in|scorigami|final score|"
                        # Nov 27, render 298: ESPN's "Joe Milton has huge game as Eagles shock Cowboys on Thanksgiving"
                        r"shocks?|shocked|stuns?|rallies past|rally past|comes? back to beat|came back to beat|survives?|survived|"
                        r"escapes?|escaped|outlasts?|outscores?|outscored|downs|downed|"
                        # Nov 28, render 337: WFAA's "No. 9 Texas Tech beats TCU 48-27 ..." waited a day as a fresh story after TCU
                        # Athletics' "TCU Defeated by No. 11 Texas Tech" had gone out: "defeated by" was not read as a result
                        r"defeats?|defeated|falls? at|fell at|loses? at|lost at|"
                        # Nov 28, render 339: WFAA's video "USWNT qualifies for 2027 FIFA Women's World Cup with win in North
                        # Texas" went out, and WFAA Sports' "Sanchez hat trick sends USWNT to the World Cup with 8-0 qualifying
                        # victory over El Salvador" was not read as the same game: qualifying with a win is a result
                        r"qualif(?:y|ies|ied) for|clinch(?:es|ed)?|(?:with|in) (?:a |an |the )?(?:\d{1,3}-\d{1,3} )?(?:win|victory)|"
                        r"qualifying victory|victory over|win over)\b", re.I)
_HANDED_LOSS_RE = re.compile(r"\b" + _HANDED_LOSS + r"\b", re.I)


def handed_loss(title: str) -> bool:
    """'Jaguars send Cowboys to fourth straight loss', 'Stars hand Jets 4-1 defeat': a team that sends, hands or deals a named
    side a loss in a run, or by a score, won a game (render 1389). Only when the headline names a team: 'Court hands Texas third
    straight loss' and 'Tech selloff sends Nasdaq to third straight loss' tell no game."""
    return bool(_HANDED_LOSS_RE.search(title or "")) and bool(_named_teams(title))


def _sports_result(title: str) -> bool:
    """A game result carries a score, a team nickname or a result verb; a crash, a fire or a shooting carries none."""
    from .images.subject import TEAM_WORDS
    low = f" {(title or '').lower()} "
    sporty = re.sub(r"\b(?:ends? in|ended in|final score)\b", " ", title or "", flags=re.I)   # a standoff "ends in" an arrest too
    return bool(_SCORE_RE.search(title or "") or _RESULT_RE.search(sporty)) or \
        any(f" {w} " in low or f" {w}'" in low or f" {w}," in low for w in TEAM_WORDS) or \
        any(re.search(r"(?<![\w])" + re.escape(a) + r"(?![\w])", low) for a in TEAM_ALIASES if a not in _PLAIN_ALIASES) or \
        handed_loss(title)


_PLAIN_ALIASES = {"north texas", "bears", "cougars", "wildcats", "horns", "hogs", "mustangs"}   # place names and plain words first


# Nov 28, render 337: a Title Case headline makes every word a capital ("Stout Defense Keys No. 15 TCU in Blowout Win Over Utah
# State"), so a result word shared with another game ("... after 88-69 Win over Baylor") read as a second team
_HEADLINE_WORDS = {"win", "wins", "won", "over", "past", "fall", "falls", "fell", "rally", "rallies", "rallied", "beat", "beats",
                   "top", "tops", "topped", "rout", "routs", "loss", "losses", "victory", "defeat", "defeats", "defeated", "edge",
                   "edges", "blowout", "finish", "finishes", "finished", "first", "second", "third", "fourth", "fifth", "overtime",
                   "leads", "lead", "keys", "half", "opener", "dish", "out", "assists", "points", "rebounds", "score", "scores",
                   "defense", "offense", "stout", "late", "comeback", "rallying", "come", "comes", "short", "falls", "takes",
                   "holds", "hold", "off", "up", "for", "with", "and", "against", "to", "of", "by", "vs", "from"}

# the nicknames of the teams the feeds cover: two headlines that each name two teams name one game only when the teams match
# (Nov 28, render 337: "Kyrie Irving scores 25, Cooper Flagg 22 as the Mavericks top the Clippers 110-100" read as the same game
# as "Cooper Flagg leads Mavericks' rally to beat Suns" on the player's two names and the Mavericks)
TEAM_NICKNAMES = {
    # NBA
    "hawks", "celtics", "nets", "hornets", "bulls", "cavaliers", "cavs", "pistons", "pacers", "heat", "bucks", "knicks", "magic",
    "76ers", "sixers", "raptors", "wizards", "mavericks", "nuggets", "warriors", "rockets", "clippers", "lakers", "grizzlies",
    "timberwolves", "pelicans", "thunder", "suns", "trail blazers", "blazers", "kings", "spurs", "jazz",
    # NFL
    "cardinals", "falcons", "ravens", "bills", "panthers", "bengals", "browns", "cowboys", "broncos", "lions", "packers", "texans",
    "colts", "jaguars", "chiefs", "raiders", "chargers", "rams", "dolphins", "vikings", "patriots", "saints", "giants", "jets",
    "eagles", "steelers", "49ers", "niners", "seahawks", "buccaneers", "bucs", "titans", "commanders",
    # NHL
    "ducks", "bruins", "sabres", "flames", "hurricanes", "blackhawks", "avalanche", "blue jackets", "stars", "red wings", "oilers",
    "wild", "canadiens", "predators", "devils", "islanders", "rangers", "senators", "flyers", "penguins", "sharks", "kraken",
    "blues", "lightning", "maple leafs", "canucks", "golden knights", "capitals", "mammoth",
    # MLB
    "diamondbacks", "braves", "orioles", "red sox", "cubs", "white sox", "reds", "guardians", "rockies", "tigers", "astros",
    "royals", "angels", "dodgers", "marlins", "brewers", "twins", "mets", "yankees", "athletics", "phillies", "pirates", "padres",
    "mariners", "rays", "blue jays", "nationals",
    # WNBA, MLS
    "wings", "fever", "aces", "liberty", "sky", "storm", "dream", "mercury", "lynx", "sparks", "mystics", "valkyries", "timbers",
    "sounders", "galaxy", "dynamo",
    # college
    "buffaloes", "sun devils", "bearcats", "knights", "mountaineers", "yellow jackets", "seminoles", "gators", "bulldogs",
    "crimson tide", "volunteers", "rebels", "gamecocks", "commodores", "buckeyes", "wolverines", "spartans", "nittany lions",
    "hawkeyes", "badgers", "cornhuskers", "boilermakers", "hoosiers", "illini", "gophers", "terrapins", "scarlet knights",
    "beavers", "huskies", "trojans", "bruins", "golden bears", "demon deacons", "tar heels", "blue devils", "wolfpack", "hokies",
    "roadrunners", "miners", "owls", "green wave", "golden hurricane", "aztecs", "lobos", "rainbow warriors", "broncos"}

# Dec 28, render 1389: NBC 5's "Cowboys show heart, but late rally fails in loss to Jacksonville" names the opponent by its city
# and ESPN's "Jaguars send Cowboys to fourth straight loss ..." by its nickname: one game, read as one team in common. The pro
# teams of each city, league by league, "|" between one team's names
_LEAGUE_CITIES = {
    "nfl": {"Arizona": ("Cardinals",), "Atlanta": ("Falcons",), "Baltimore": ("Ravens",), "Buffalo": ("Bills",),
            "Carolina": ("Panthers",), "Chicago": ("Bears",), "Cincinnati": ("Bengals",), "Cleveland": ("Browns",),
            "Dallas": ("Cowboys",), "Denver": ("Broncos",), "Detroit": ("Lions",), "Green Bay": ("Packers",),
            "Houston": ("Texans",), "Indianapolis": ("Colts",), "Jacksonville": ("Jaguars",), "Kansas City": ("Chiefs",),
            "Las Vegas": ("Raiders",), "Los Angeles": ("Rams", "Chargers"), "Miami": ("Dolphins",), "Minnesota": ("Vikings",),
            "New England": ("Patriots",), "New Orleans": ("Saints",), "New York": ("Giants", "Jets"),
            "Philadelphia": ("Eagles",), "Pittsburgh": ("Steelers",), "San Francisco": ("49ers|Niners",),
            "Seattle": ("Seahawks",), "Tampa Bay": ("Buccaneers|Bucs",), "Tennessee": ("Titans",), "Washington": ("Commanders",)},
    "nba": {"Atlanta": ("Hawks",), "Boston": ("Celtics",), "Brooklyn": ("Nets",), "Charlotte": ("Hornets",), "Chicago": ("Bulls",),
            "Cleveland": ("Cavaliers|Cavs",), "Dallas": ("Mavericks|Mavs",), "Denver": ("Nuggets",), "Detroit": ("Pistons",),
            "Golden State": ("Warriors",), "Houston": ("Rockets",), "Indiana": ("Pacers",), "Los Angeles": ("Lakers", "Clippers"),
            "Memphis": ("Grizzlies",), "Miami": ("Heat",), "Milwaukee": ("Bucks",), "Minnesota": ("Timberwolves|Wolves",),
            "New Orleans": ("Pelicans",), "New York": ("Knicks",), "Oklahoma City": ("Thunder",), "Orlando": ("Magic",),
            "Philadelphia": ("76ers|Sixers",), "Phoenix": ("Suns",), "Portland": ("Trail Blazers|Blazers",),
            "Sacramento": ("Kings",), "San Antonio": ("Spurs",), "Toronto": ("Raptors",), "Utah": ("Jazz",),
            "Washington": ("Wizards",)},
    "nhl": {"Anaheim": ("Ducks",), "Boston": ("Bruins",), "Buffalo": ("Sabres",), "Calgary": ("Flames",),
            "Carolina": ("Hurricanes",), "Chicago": ("Blackhawks",), "Colorado": ("Avalanche",), "Columbus": ("Blue Jackets",),
            "Dallas": ("Stars",), "Detroit": ("Red Wings",), "Edmonton": ("Oilers",), "Florida": ("Panthers",),
            "Los Angeles": ("Kings",), "Minnesota": ("Wild",), "Montreal": ("Canadiens|Habs",), "Montréal": ("Canadiens|Habs",),
            "Nashville": ("Predators|Preds",), "New Jersey": ("Devils",), "New York": ("Islanders", "Rangers"), "Ottawa": ("Senators",),
            "Philadelphia": ("Flyers",), "Pittsburgh": ("Penguins",), "San Jose": ("Sharks",), "Seattle": ("Kraken",),
            "St. Louis": ("Blues",), "Tampa Bay": ("Lightning",), "Toronto": ("Maple Leafs",), "Utah": ("Mammoth",),
            "Vancouver": ("Canucks",), "Vegas": ("Golden Knights",), "Washington": ("Capitals",), "Winnipeg": ("Jets",)},
    "mlb": {"Arizona": ("Diamondbacks|D-backs",), "Atlanta": ("Braves",), "Baltimore": ("Orioles",), "Boston": ("Red Sox",),
            "Chicago": ("Cubs", "White Sox"), "Cincinnati": ("Reds",), "Cleveland": ("Guardians",), "Colorado": ("Rockies",),
            "Detroit": ("Tigers",), "Houston": ("Astros",), "Kansas City": ("Royals",), "Los Angeles": ("Dodgers", "Angels"),
            "Miami": ("Marlins",), "Milwaukee": ("Brewers",), "Minnesota": ("Twins",), "New York": ("Mets", "Yankees"),
            "Philadelphia": ("Phillies",), "Pittsburgh": ("Pirates",), "San Diego": ("Padres",), "San Francisco": ("Giants",),
            "Seattle": ("Mariners",), "St. Louis": ("Cardinals",), "Tampa Bay": ("Rays",), "Texas": ("Rangers",),
            "Toronto": ("Blue Jays",), "Washington": ("Nationals",)},
    "wnba": {"Atlanta": ("Dream",), "Chicago": ("Sky",), "Connecticut": ("Sun",), "Dallas": ("Wings",), "Golden State": ("Valkyries",),
             "Indiana": ("Fever",), "Las Vegas": ("Aces",), "Los Angeles": ("Sparks",), "Minnesota": ("Lynx",),
             "New York": ("Liberty",), "Phoenix": ("Mercury",), "Seattle": ("Storm",), "Washington": ("Mystics",)},
}
_CITY_RE = re.compile(r"(?<![\w.])(" + "|".join(sorted({re.escape(c) for cities in _LEAGUE_CITIES.values() for c in cities},
                                                       key=len, reverse=True)) + r")(?![\w])")


# A place that is also a state's or a college's team ("Texas beats Houston" is the Longhorns and the Cougars): it names its pro
# team beside a team of that league both headlines name, never as one of two pairs
_SHARED_PLACES = {"Arizona", "Boston", "Buffalo", "Carolina", "Charlotte", "Cincinnati", "Colorado", "Connecticut", "Florida",
                  "Houston", "Indiana", "Memphis", "Miami", "Minnesota", "Pittsburgh", "San Diego", "Tennessee", "Texas", "Utah",
                  "Washington"}


def _team_leagues() -> dict[str, set[str]]:
    """Each nickname's leagues: the Giants, the Jets, the Kings and the Cardinals are two leagues' teams."""
    out: dict[str, set[str]] = {}
    for league, cities in _LEAGUE_CITIES.items():
        for team in (t for teams in cities.values() for t in teams):
            for name in team.lower().split("|"):
                out.setdefault(name, set()).add(league)
    return out


_TEAM_LEAGUES = _team_leagues()


@functools.lru_cache(maxsize=None)
def _word_re(name: str, any_case: bool) -> re.Pattern:
    return re.compile(r"(?<![\w])" + re.escape(name) + r"(?![\w])", re.I if any_case else 0)


def _says(text: str, name: str, any_case: bool = False) -> bool:
    return bool(_word_re(name, any_case).search(text or ""))


def city_teams(a: str, b: str, ta: set[str], tb: set[str]) -> set[str]:
    """The teams one headline names by their city and the other by nickname ('loss to Jacksonville' and 'Jaguars send Cowboys
    ...'): the city's team of that league whose nickname the other headline gives (render 1389). A pair counts beside a team
    of the same league both headlines name, or beside another such pair ('Montreal beats Dallas' and 'Canadiens edge Stars');
    never across leagues ('Mavericks fall to Los Angeles' is not 'Kings beat Mavericks'), and never for a city two teams of a
    daily league share: a road trip plays the Yankees and the Mets in two days, an NFL team one game a week."""
    found: dict[str, set[tuple[str, str]]] = {}
    for x, y in ((a or "", b or ""), (b or "", a or "")):
        for city in {m.group(1) for m in _CITY_RE.finditer(x)}:
            if _says(y, city):
                continue
            for league, cities in _LEAGUE_CITIES.items():
                teams = cities.get(city, ())
                if len(teams) > 1 and league != "nfl":
                    continue
                hits = [t for t in teams if any(_says(y, n) for n in t.split("|"))
                        and not any(_says(x, n, any_case=True) for n in t.split("|"))]
                if len(hits) == 1:
                    found.setdefault(league, set()).add((hits[0].split("|")[0].lower(), city))
    both = set().union(*(_TEAM_LEAGUES.get(t, set()) for t in ta & tb))
    out: set[str] = set()
    for league, pairs in found.items():
        if league in both:
            out |= {n for n, _ in pairs}
        elif len(clear := {n for n, c in pairs if c not in _SHARED_PLACES}) >= 2:
            out |= clear
    return out


def _blank(text: str, phrase: str) -> str:
    return re.sub(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", " ", text, flags=re.I)


def _game_keys(title: str) -> set[str]:
    t = " " + (title or "").lower().replace("’", "'") + " "
    rest = (title or "").replace("’", "'")
    keys: set[str] = set()
    for alias in sorted(TEAM_ALIASES, key=len, reverse=True):
        if re.search(r"(?<![\w])" + re.escape(alias) + r"(?![\w])", t):
            keys.add(TEAM_ALIASES[alias])
            t = re.sub(r"(?<![\w])" + re.escape(alias) + r"(?![\w])", " ", t)
            rest = _blank(rest, alias)          # "Horned Frogs" is one team, not "horned" and "tcu"
    for word in re.findall(r"\b[A-Z][\w&]+(?:\s+[A-Z][\w&]+)?", rest):
        for w in word.lower().split():
            if w not in _TEAM_STOP and w not in _HEADLINE_WORDS and len(w) > 2:
                keys.add(TEAM_ALIASES.get(w, w))
    return keys


def _named_teams(title: str) -> set[str]:
    """The teams a headline names by nickname, alias or canonical name ("Horned Frogs", "TCU", "Mavs", "Suns")."""
    t = " " + _plain(title or "").replace("’", "'") + " "
    teams: set[str] = set()
    names = {**{a: c for a, c in TEAM_ALIASES.items() if a not in _PLAIN_ALIASES},
             **{c: c for c in TEAM_ALIASES.values() if c not in ("texas", "houston", "utah", "kansas", "arkansas", "oklahoma")},
             **{n: n for n in TEAM_NICKNAMES}}
    for name in sorted(names, key=len, reverse=True):
        if re.search(r"(?<![\w])" + re.escape(name) + r"(?![\w])", t):
            teams.add(names[name])
            t = re.sub(r"(?<![\w])" + re.escape(name) + r"(?![\w])", " ", t)
    return teams


# a team's record is not a final score: "finish 4-0 in NBA Cup group play", "improve to 5-2", "(9-3)", "a 4-0 start". A
# score the headline calls a win or a loss is the final score, whatever comes before it (Dec 15 check-in: "Cooper Flagg, Daniel
# Gafford lead Mavericks to 129-95 rout of Trail Blazers" read "to 129-95" as the Mavericks' record)
_RECORD_RE = re.compile(r"\b(?:finish(?:es|ed)?|improves?|improved|moves?|moved|goes|go|went|stays?|stayed|falls?|fell|drops?|"
                        r"dropped|climbs?|climbed|remains?|remained|now|at|to)\s+(?:to\s+)?\d{1,3}-\d{1,3}\b"
                        r"(?!\s+(?:win|wins|victory|rout|romp|blowout|shutout|triumph|loss|defeat|comeback|upset)\b)|"
                        # Dec 5, render 549: AP's "The Red Raiders (11-2, No. 9 CFP) couldn't hold a 19-point lead": a record
                        # with a ranking after it is still a record. Render 550: and so is one with the conference record and
                        # its name, "No. 1 Georgia (11-1, 8-1 Southeastern Conference, No. 1 CFP) and No. 5 Texas (10-2, 7-2 SEC,
                        # No. 3 CFP)" in AP's preview of the SEC title game ("(34-33, OT)" stays a score)
                        r"\(\d{1,3}-\d{1,3}(?:,\s*\d{1,3}-\d{1,3}(?:\s+[a-z][\w&.-]*(?:\s+[a-z0-9][\w&.-]*){0,2})?)?"
                        r"(?:,\s*No\.\s*\d{1,2}\b[^)]{0,20})?\)|"
                        r"\b\d{1,3}-\d{1,3}\s+(?:start|record|mark|season)\b", re.I)


# Dec 3, render 488: "12-0 Utah, defending champ Texas Tech, go into Big 12 title" leads with a team's record, not a score
_LEAD_RECORD_RE = re.compile(r"(?:^\s*(?:No\.\s*\d{1,2}\s+)?|\b(?:[Uu]nbeaten|[Uu]ndefeated|[Oo]nce-beaten|[Dd]efending)\s+)"
                             r"\d{1,2}-\d{1,2}(?=\s+[A-Z])")


def _final_scores(title: str) -> set[tuple[int, int]]:
    t = _RECORD_RE.sub(" ", _LEAD_RECORD_RE.sub(" ", title or ""))
    out = set()
    for m in _SCORE_RE.finditer(t):
        a, b = (int(x) for x in m.group(0).split("-"))
        out.add((max(a, b), min(a, b)))
    return out


# one subject, several spellings: two outlets carry the same moment whichever spelling each uses
WATCHLIST_ALIASES = {"grand theft auto vi": "gta 6", "grand theft auto 6": "gta 6", "gta vi": "gta 6",
                     "the oscars": "oscars", "oscar winners": "oscars", "academy awards": "oscars",
                     "grammy winners": "grammys", "macy's parade": "thanksgiving day parade"}


def watch_term(term: str) -> str:
    return WATCHLIST_ALIASES.get(term, term)


def watch_title(title: str) -> str:
    """The plain headline with every watchlist spelling folded to one ("Grand Theft Auto VI" and "GTA 6" read alike)."""
    t = _plain(title)
    for alias in sorted(WATCHLIST_ALIASES, key=len, reverse=True):
        t = re.sub(r"\b" + re.escape(alias) + r"\b", WATCHLIST_ALIASES[alias], t)
    return t


def watchlist_hit(watchlist: list[str], title: str) -> str | None:
    """The watchlist subject a headline names, as a whole phrase: "GTA Vice City" is not "GTA VI"."""
    t = _plain(title)
    return next((w for w in watchlist if re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", t)), None)


# a game or a device on the watchlist is one moment, its launch: Nov 30, render 399, IGN's "GTA 6 Soundtrack the First Video
# Game Album Ever to Hit Official Billboard Number 1" eleven days after the page posted "Grand Theft Auto VI is out today"
# (and before it, Nov 23 and 25: players upset about a train, a streamer's viral clip, a soundtrack interview). After the launch
# post, the product's sales, charts, patches and fans are the gaming and tech press's beat for a month
LAUNCH_TERMS = {"gta 6", "playstation 6", "switch 2", "iphone 18", "iphone 19"}
SPORTS_EVENT_TERMS = {"super bowl", "world series", "nba finals", "stanley cup final", "world cup final", "college football playoff",
                      "march madness", "final four", "halftime show", "heisman trophy", "nfl draft", "nba draft"}
# the months each one happens in. In its season one wire's story about it is the moment (the Super Bowl result, the World Series
# clincher); out of season a story that names it is a preview, a ranking or a column, and like any watchlist subject it needs
# several national outlets carrying the same story. Dec 4, render 529: ESPN's "Final Four previews, rivalry games, more to watch
# this December" and "Reid's 2027 NFL draft prospect rankings: Reports on the top 50 players in the class" reached the writer as
# national moments, four and five months before either event (and on Nov 24, ESPN's "From a camcorder to a Super Bowl mantra,
# inside Mike Macdonald's love for game film" reached review on "super bowl" in November). The halftime shows are the
# Thanksgiving and Christmas games' as well as the Super Bowl's
SPORTS_EVENT_MONTHS = {"super bowl": (1, 2), "halftime show": (11, 12, 1, 2), "world series": (10, 11), "nba finals": (5, 6),
                       "stanley cup final": (5, 6), "world cup final": (6, 7), "college football playoff": (11, 12, 1),
                       "march madness": (3, 4), "final four": (3, 4), "heisman trophy": (11, 12), "nfl draft": (4, 5),
                       "nba draft": (5, 6)}


def sports_event_in_season(term: str, when: datetime) -> bool:
    """Whether a big sports event happens in this month: the Final Four in March and April, the NFL draft in April."""
    months = SPORTS_EVENT_MONTHS.get(term)
    return months is None or when.month in months
_HYPOTHETICAL_RE = re.compile(r"\?|\b(contenders?|hopes?|hopeful|chances|odds|could|would|might|favou?rites?|dark horse|path to|"
                              r"projections?|predictions?|picks?|bubble|scenarios?|race)\b", re.I)

# a streaming service is a national moment when it is the story (a price hike, an outage, a password crackdown), never because
# a story airs there: Nov 23, "Tyson Fury Reveals Schizophrenia Diagnosis in Netflix Documentary" (Variety and Deadline) took
# the day's national slot, and "Netflix" in two unrelated headlines counted as two outlets carrying one moment
# Nov 27, render 316: The Verge's and IGN's "Yooka-Laylee's free upgrade is skipping Xbox" took the national slot on "xbox": a
# console or a phone is the moment only when the headline is about it (a price hike, an outage, a launch), not a game's port
PLATFORM_TERMS = ("netflix", "disney+", "hbo max", "hulu", "peacock", "paramount+", "prime video", "apple tv",
                  "xbox", "playstation", "nintendo", "iphone")


_MOMENT_GENERIC = {"season", "series", "official", "final", "first", "trailer", "teaser", "show", "film", "movie", "release",
                   "date", "episode", "premiere", "finale", "watch", "review", "update", "announces", "reveals", "revealed", "gets",
                   "more", "after", "with", "from", "into", "about", "this", "that", "what", "when", "year", "years", "their",
                   "will", "have", "been", "just", "over", "here", "says", "back", "big", "news", "week", "today", "night",
                   # Dec 4, render 515: Variety's "'Practical Magical 2' Sets HBO Max Streaming Release Date" and IGN's "Upcoming
                   # LEGO Sets: Release Dates for 2027" shared only "Sets", a verb in one and LEGO boxes in the other, and the
                   # film's streaming date went out as a national moment: the words a headline does things with are no subject
                   "sets", "land", "lands", "landed", "drop", "drops", "dropped", "hits", "make", "makes", "take", "takes",
                   "name", "names", "named", "confirm", "confirms", "confirmed", "unveil", "unveils", "unveiled", "debut",
                   "debuts", "debuted", "stream", "streams", "streaming", "upcoming", "upcom", "coming", "dates", "launch",
                   "launche", "launches", "launched", "available", "everything", "know", "full", "list", "detail", "details",
                   "where",
                   # Dec 4, render 518: Variety's Shawn Levy interview ("... Shaped His 'Audacious' Character") and Funko's
                   # "Star Wars 50th Anniversary Pop! Figures Featuring Classic Characters" were one moment on "Character"
                   "character", "characters",
                   # Dec 5, render 556: Variety's "Taylor Swift, Lady Gaga, Phoebe Bridgers Boost Oscar's Original Song
                   # Category" (an awards-season forecast) and a second outlet's "Gracie Abrams Credits Taylor Swift for
                   # 'Surprise Song' Idea" were one moment on "Song": every headline about a singer has a song in it
                   "song", "songs"}


# Dec 29, render 1420: Billboard's "Frankie Valli's Brother ... Recalls Final Moments With Four Seasons Singer" and THR's
# "Oscars' YouTube Future Recalls Wild West Past" were one "recall" moment: with its ending off, each headline's "Recalls" was
# the term itself, and the only word the two shared. The term is never the subject besides the term, in any of its forms
def _moment_words(title: str, term: str) -> set[str]:
    def bare(w: str) -> str:
        for end in ("ing", "ed", "s"):
            if len(w) > len(end) + 3 and w.endswith(end):
                return w[:-len(end)]
        return w
    own = set(term.split()) | {bare(w) for w in term.split()}
    out = set()
    for w in re.findall(r"[a-z0-9+]+", _plain(title).replace("'s", "")):
        if len(w) < 4 or w in own or w in _MOMENT_GENERIC:
            continue
        w = bare(w)
        if w in _MOMENT_GENERIC or w in own:
            continue                       # "Dates" is "date", and "Recalls" the term "recall", once the ending is off
        out.add(w)
    return out


def shared_subject(a: str, b: str, term: str) -> bool:
    """Two headlines that carry a big-moment term are one moment only when they share a subject besides the term:
    "Netflix raises prices again" and "Netflix's price hike hits subscribers" share "price"; a 'Lil Kev' trailer and an
    Avengers trailer share nothing but "trailer"."""
    return bool(_moment_words(a, term) & _moment_words(b, term))


# Dec 9, render 699: ESPN's "Source: Heisman Trophy winner Weinke returning to FSU as QB coach" (a coaching hire at Florida
# State) waited in the pool as a national moment on "heisman trophy" in Heisman month: the trophy is the man's title there, won
# in 2000. An event's name before "winner", "champion", "MVP" or "finalist" and then a name ("Heisman Trophy winner Weinke",
# "Super Bowl MVP Patrick Mahomes", "Super Bowl-winning coach Andy Reid"), or after "former" or "two-time", says who someone
# is, not what happened. "Heisman Trophy winner announced" still is the event, and so is a Title Case "Heisman Trophy Winner ..."
_EPITHET_BEFORE = r"(?i:\b(?:former|ex-|onetime|one-time|two-time|three-time|four-time|five-time|\d+-time)\s+)"
_EPITHET_AFTER = r"(?:-winning(?:\s+[a-z]+){0,2}|\s+(?:winner|winners|champion|champions|champ|MVP|finalist|finalists))\s+[A-Z]"


def event_epithet(title: str, term: str) -> bool:
    """The headline names the event only as someone's title: "Heisman Trophy winner Weinke returning to FSU as QB coach"."""
    if not term:
        return False
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", title or "")).replace("’", "'")
    name = r"(?i:\b" + r"[\s-]+".join(re.escape(w) for w in term.split()) + r")"
    return bool(re.search(_EPITHET_BEFORE + name, t) or re.search(name + _EPITHET_AFTER, t))


# Dec 29, render 1445: CBS Sports' "Darian Mensah calls NFL Draft vs. Miami decision 'added stress' as Hurricanes push for QB's
# return" waited in the pool for the morning as a national moment on "nfl draft", four months before the draft, because ESPN's
# "Miami QB Mensah, a projected top-10 pick, weighing a 5th season vs. NFL draft" made a second outlet. A college player choosing
# between the draft and another season (declaring, entering, turning pro, returning, withdrawing) is the school's news; dozens
# do it every winter. The draft itself is the picks: "Titans take QB No. 1 overall", "Cowboys select Ohio State WR". A local
# player's choice ("TCU QB declares for NFL draft") reaches the page through the local tier, never through this one
DRAFT_TERMS = {"nfl draft", "nba draft"}
_DRAFT_LEAGUE = r"(?:nfl|nba|wnba)\s+draft"
_DRAFT_DECISION_RE = re.compile(
    rf"\bdeclar(?:e|es|ed|ing)\s+(?:early\s+)?for\s+(?:the\s+)?(?:(?:19|20)\d\d\s+)?{_DRAFT_LEAGUE}|"
    rf"\b(?:enter(?:s|ed|ing)?|withdraw(?:s|n|ing)?\s+from|stay(?:s|ed|ing)?\s+in|skip(?:s|ped|ping)?|bypass(?:es|ed|ing)?|"
    rf"forgo(?:es|ing|ne)?)\s+(?:the\s+|next\s+year'?s\s+|this\s+year'?s\s+|(?:19|20)\d\d\s+)?{_DRAFT_LEAGUE}|"
    rf"\b{_DRAFT_LEAGUE}\s+(?:decision|vs\.?|or)(?![a-z])|\bvs\.?\s+(?:the\s+)?{_DRAFT_LEAGUE}|"
    r"\b(?:return(?:s|ed|ing)?\s+for|weigh(?:s|ed|ing)?|mull(?:s|ed|ing)?|decid(?:es|ed|ing)\s+on)\s+(?:a\s+|his\s+|her\s+|another\s+)?"
    r"(?:\d(?:st|nd|rd|th)|fourth|fifth|sixth|senior|final|last|extra)\s+(?:season|year)\b|"
    r"\bturn(?:s|ed|ing)?\s+pro\b|\bstay(?:s|ed|ing)?\s+in\s+school\b|\breturn(?:s|ed|ing)?\s+to\s+school\b", re.I)


def draft_decision(title: str) -> bool:
    """A player's choice about the draft, months before it: "Tennessee DT Gilliam ... to declare for NFL draft", "RB Parker
    leaving Utah to enter next year's NFL draft", "... weighing a 5th season vs. NFL draft". The picks are the draft."""
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", title or "")).replace("’", "'")
    return bool(_DRAFT_DECISION_RE.search(t))


# Dec 29, render 1420: "recall" is the consumer-alert term (a product off the shelves or the road), and Billboard's "Frankie
# Valli's Brother ... Recalls Final Moments With Four Seasons Singer: 'He Was Really Suffering'" (a podcast interview nine
# days after the singer's death) took the national slot on it. In the national outlets' headlines the verb is nearly always
# someone remembering (Joe Burrow, Josh Brolin, Kat Dennings, King Charles, Tom Holland, Rihanna since November); a product
# recall says so with the recall as a noun, a count, a hazard or where it reaches: "FDA announces recall of frozen berries",
# "Ford recalls 1.2 million vehicles", "Biscuits recalled for listeria concerns", "Pharmacy recalls medications nationwide"
_RECALL_NOUN_RE = re.compile(
    r"\brecall\s+(?:of|on|notices?|alerts?|affects?|affecting|expan(?:ds?|ded|sion)|issued|includes?|list)\b|"
    r"\b(?:issues?|issued|announces?|announced|expands?|expanded|voluntary|nationwide|massive|major|safety|vehicle|car|auto|"
    r"food|product|toy|drug|medication|meat|beef|pork|chicken|egg|cheese|fda|usda|cpsc|nhtsa)\s+recalls?\b|"
    r"\brecall(?:s|ed|ing)?\s+(?:more than |nearly |about |over |almost |some |roughly |another )?"
    r"(?:(?!(?:19|20)\d\d\b)\d+(?:[.,]\d+)*(?![/\w])|thousands|millions|hundreds|dozens)|"
    r"\brecalled\s+(?:for|over|due|because|after|from|nationwide)\b|\brecall(?:s|ed)\b[^.:;!?]{0,40}\bnationwide\b", re.I)
_RECALL_HAZARD_RE = re.compile(
    r"\b(?:listeria|salmonella|e\.?\s?coli|botulism|hepatitis|contaminat\w*|undeclared|allergens?|may contain|"
    r"(?:fire|burn|choking|crash|injury|fall|shock|laceration|strangulation|suffocation|tip-over) (?:risks?|hazards?)|"
    r"overheat\w*|carbon monoxide|airbags?|(?:brake|steering|engine|fuel|battery|seat ?belt)s? (?:problems?|issues?|defects?|"
    r"failures?|fires?|leaks?|malfunctions?)|defect(?:s|ive)?|rollaway|metal (?:fragments|pieces|shavings)|"
    r"foreign (?:material|objects?)|plastic (?:pieces|fragments)|glass (?:pieces|fragments))\b", re.I)


def product_recall(title: str) -> bool:
    """'Ford recalls 1.2 million vehicles', 'FDA announces recall of frozen berries', 'Biscuits recalled for listeria
    concerns': a product recall. 'Frankie Valli's Brother ... Recalls Final Moments ...' is someone remembering, and
    'Oscars' YouTube Future Recalls Wild West Past' one thing calling another to mind (render 1420)."""
    t = title or ""
    return bool(re.search(r"\brecall", t, re.I) and (_RECALL_NOUN_RE.search(t) or _RECALL_HAZARD_RE.search(t)))


def term_is_subject(term: str, title: str) -> bool:
    """A big-moment term counts for a headline unless it is a platform the headline only mentions in passing, or an event the
    headline names only as someone's title ("Heisman Trophy winner Weinke"), or "recall" for someone remembering."""
    if event_epithet(title, term):
        return False
    if term == "recall" and not product_recall(title):
        return False                       # "Brother ... Recalls Final Moments ...": a memory, not a product (render 1420)
    if term not in PLATFORM_TERMS:
        return True
    lead = re.sub(r"^[\s'\"‘’“”]+", "", _plain(title))
    return lead.startswith(term)


# Dec 5, render 549: KXAN's "No. 3 Texas seeks first SEC title, elusive win over No. 1 Georgia", a preview that went out at
# 8:31, read as a result on "win over": the result of that game, that night, would have been dropped as its repeat
_PREVIEW_INTENT_RE = re.compile(r"\b(?:seeks?|seeking|eyes|eyeing|aims? (?:for|to)|aiming (?:for|to)|looks? to|looking to|chases|"
                                r"chasing|to chase|hopes? to|hoping to|bids? for|ready to|prepares? for|preparing for|previews?|"
                                r"how to watch|what to watch|keys to|to face|will face|elusive|in search of|tries to|trying to)\b",
                                re.I)


def same_game(a: str, b: str) -> bool:
    """'Arch Manning steps up as Longhorns blow out Arkansas' and 'No. 5 Texas avoids letdown, routs Arkansas 45-3' are one
    game (Nov 22: the second was drafted the morning after the first went out): two results that name the same two teams."""
    from .images.subject import happened
    def _result(t: str) -> bool:
        return happened(t) or bool(_SCORE_RE.search(_LEAD_RECORD_RE.sub(" ", t or "")) or _RESULT_RE.search(t or ""))
    if _PREVIEW_INTENT_RE.search(b or "") and not _PREVIEW_INTENT_RE.search(a or ""):
        return False                                      # "seeks ... elusive win over No. 1 Georgia" was a game still to come:
                                                          # its result, a (the newer headline), is news of its own. Dec 5, render
                                                          # 551: one-way, since a preview that comes after the result is stale
    if not (_result(a) and _result(b)):
        return False                                      # a preview and a result are two stories
    if venue_project(a) or venue_project(b):
        return False                                      # Dec 3, render 488: "Dallas advances $3.2 billion Mavericks arena deal" is no game
    if not (_sports_result(a) and _sports_result(b)):
        return False                                      # only games are games
    sa, sb = _final_scores(a), _final_scores(b)
    if sa and sb and not (sa & sb):
        return False                                      # Nov 28: "Horned Frogs Fall in Overtime to Aggies, 97-92" is not the 95-87 game
    ta, tb = _named_teams(a), _named_teams(b)
    if len(ta) >= 2 and len(tb) >= 2 and len(ta & tb) < 2:
        return False                                      # Mavericks-Clippers is not Mavericks-Suns
    # Dec 28, render 1389: "loss to Jacksonville" and "Jaguars send Cowboys ..." name one opponent, by its city and its nickname
    shared = (_game_keys(a) & _game_keys(b)) | city_teams(a, b, ta, tb)
    if sa & sb and shared:
        return True                                       # "Creighton beats TCU 95-87" and "Horned Frogs Fall to Blue Jays, 95-87"
    # Dec 3, render 488: "Texas" and "Tech" are one team, Texas Tech; two shared words of one team's name are one team
    teams = ta | tb
    units = {k if k in teams else next((t for t in sorted(teams) if k in t.split()), k) for k in shared}
    return len(units) >= 2


_GAME_WEEKDAY_RE = re.compile(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b")


def result_sentence(summary: str) -> str:
    """The first sentence of a lead that gives a game's final score ("... falling to No. 2 Utah 34-33 when Devon Dampier threw
    a 5-yard touchdown pass ... in the Big 12 title game Friday night"); a record ("(11-2, No. 9 CFP)") is no score."""
    from .writer import _split_sentences
    for sent in _split_sentences(re.sub(r"\s+", " ", (summary or "")[:1500])):
        if _final_scores(sent):
            return sent.strip()
    return ""


# news of its own that a game's score sits under: a firing, a hire, a signing, an owner backing his coach, an injury, a column
_OFF_FIELD_RE = re.compile(r"\b(?:fires?|fired|firing|hires?|hired|names?|named|resigns?|resigned|steps? down|stepped down|"
                           r"retires?|retired|extensions?|contracts?|signs?|signed|trades?|traded|waived?|released?|suspend(?:s|ed)?|"
                           r"suspensions?|back(?:s|ing)|stands? by|supports?|commits?|transfers?|portal|injur(?:y|ies|ed)|surgery|"
                           r"ruled out|out for|arrest(?:s|ed)?|charged|lawsuits?|sues?|sued|fined?|ejected|ejections?|grades?|"
                           r"power rankings?|rankings?|polls?|top 25|mock drafts?|awards?|heisman|"
                           # Dec 20, render 1092: ESPN's "Source: Cowboys' Pickens benched for 1st series for disciplinary
                           # reasons" (its lead: "... the first series of Sunday's 30-23 loss to the Los Angeles Rams") was
                           # dropped as the loss already posted: a player benched or disciplined is news of its own, as a
                           # suspension or an ejection is
                           r"benched|benching|disciplin(?:e|ed|es|ary|ing)|"
                           # Dec 28, render 1390: ESPN's "Jerry says changes coming for Cowboys in 2027, declines to reveal
                           # specifics" (its lead: "... after his team's 30-24 loss to the Jaguars on Sunday night") was held as
                           # the loss already posted. An owner or a coach saying changes are coming, a shake-up or an overhaul,
                           # a job on the line: the club's news of its own, as a firing or a vote of support is
                           r"changes? (?:is |are |will be )?(?:coming|ahead|in store)|"
                           r"(?:promis|vow|expect|hint|plan|want|teas|warn|pledg)\w* (?:at |of )?"
                           r"(?:big |major |sweeping |wholesale |significant |roster |staff |coaching )?changes|"
                           r"shake-?ups?|overhaul(?:s|ed|ing)?|hot seat|job security|"
                           r"(?:declines?|declined|refuses?|refused) to reveal|(?:won['’]t|would not|will not) reveal)\b", re.I)
# Dec 25, render 1296: ESPN's "New Mexico DC Nowinsky to follow ex-Lobos coach Eck to TCU" was held as a game result two days
# old: the fourth sentence of its lead gives the Frisco Bowl score ("Nowinsky was the interim coach who led the Lobos to a
# 34-20 victory over Liberty in the Frisco Bowl on Wednesday"). A coach or coordinator following his head coach to a new school,
# or joining a staff, is a hire: news of its own, whatever game the lead recalls
_STAFF_MOVE_RE = re.compile(r"\b(?:to follow|follows|to join|joins|joining|will join)\b", re.I)
_STAFF_ROLE_RE = re.compile(r"\b(?:DC|OC|AD|(?i:coach(?:es)?|coordinators?|assistants?|staff(?:ers?)?|athletic director))\b")


def staff_move(title: str) -> bool:
    """A coach or a staff member following someone to a program, or joining its staff ("New Mexico DC Nowinsky to follow
    ex-Lobos coach Eck to TCU"): a hire, not a game's result. "Seager joins elite club with 3-homer game" names no staff."""
    return bool(_STAFF_MOVE_RE.search(title or "") and _STAFF_ROLE_RE.search(title or ""))


def _reads_as_result(t: str) -> bool:
    from .images.subject import happened
    return happened(t) or bool(_SCORE_RE.search(_LEAD_RECORD_RE.sub(" ", t or "")) or _RESULT_RE.search(t or ""))


def same_game_told(title: str, summary: str, posted_title: str) -> bool:
    """Dec 5, render 549: AP's "No. 8 Texas Tech's collapse prevents a 2nd straight Big 12 title, but playoff spot likely
    awaits" names one team; its lead names the other and the score. Read with that sentence, it is the game ESPN's "McGuire
    touts Texas Tech for top-8 CFP seed after taking Utah 'down to the wire'" told 50 minutes earlier: one game, one post.
    A firing or a signing the lead ties to a score is news of its own ("TCU fires Sonny Dykes ..."), and so is a preview
    whose lead recalls the last meeting ("Dallas Mavericks visit Phoenix Suns Friday in NBA Cup group stage")."""
    if _OFF_FIELD_RE.search(title or "") or _PREVIEW_INTENT_RE.search(title or "") or staff_move(title):
        return False
    if _GAME_PREVIEW_RE.search(title or "") and not _reads_as_result(title):
        return False
    sent = result_sentence(summary)
    return bool(sent) and same_game(f"{title} {sent}", posted_title)


# Dec 20, render 1092: ESPN's "'Bronco busters': Texas trolls Boise State after College Football Playoff win" (its lead: "...
# after a 44-18 win") was drafted 25 hours after ESPN's "Texas rolls over Boise State, setting up quarterfinal date vs. Wake
# in Rose Bowl" went out: the check that reads a lead's score against the posted results looked back one day, as teams that
# meet on consecutive nights need (a baseball series, a hockey back-to-back). A football team plays once a week: when both
# stories are football, the lead's game is the posted one for six days
GAME_TOLD_HOURS = 24
FOOTBALL_GAME_TOLD_HOURS = 6 * 24
_FOOTBALL_RE = re.compile(r"\b(?:[Ff]ootball|CFP|NFL|[Tt]ouchdowns?|[Qq]uarterbacks?|QBs?|[Ff]ield goals?|[Kk]ickoffs?|"
                          r"(?:[A-Z][\w'’.-]*\s)+Bowl)\b")
_FOOTBALL_PATHS = ("/college-football/", "/nfl/", "/ncaaf/", "/football/", "/ncaa-football/")


# Dec 20, render 1096: ESPN's "Miami rallies from brink, stuns Texas Tech in 2OT to reach CFP quarterfinals" (Saturday night's
# game: the feed carried it from 1:23 am Sunday and re-dated it 12:27 pm) waited all Sunday behind the day's DFW/Texas share, and
# the 10:13 pm render queued it for 6:30 Monday morning, 33 hours after the final whistle. Its lead names no day, so the check
# for a result dated two days back (stale_result) had nothing to read: a game's result is the night's and the next morning's
# news, and one going out more than sixteen hours after the feed carried it is a day late
RESULT_FRESH_HOURS = 16


def game_result(title: str, summary: str) -> bool:
    """The story is a game's result: its headline or its lead gives the final score, and its headline is no news of its own (a
    firing, a benching, a preview, a coach following his boss to a new school)."""
    if _OFF_FIELD_RE.search(title or "") or _PREVIEW_INTENT_RE.search(title or "") or staff_move(title):
        return False
    if _GAME_PREVIEW_RE.search(title or "") and not _reads_as_result(title):
        return False
    return bool(_final_scores(title) or result_sentence(summary))


def late_result(title: str, summary: str, published: datetime | None, at: datetime) -> bool:
    """A game's result going out more than RESULT_FRESH_HOURS after the feed carried it (render 1096)."""
    return published is not None and published.tzinfo is not None and game_result(title, summary) and \
        (at - published).total_seconds() > RESULT_FRESH_HOURS * 3600


def football_story(text: str, url: str = "") -> bool:
    """A football story: its words ("College Football Playoff", "Rose Bowl", "touchdown") or its address ("/college-football/",
    "/nfl/", "/ncaaf/") say so."""
    path = urlsplit(url or "").path.lower()
    return any(seg in path for seg in _FOOTBALL_PATHS) or bool(_FOOTBALL_RE.search(text or ""))


def game_told_hours(title: str, summary: str, url: str, posted_title: str, posted_url: str = "") -> int:
    """How long a posted result tells the game a new story's lead scores: a day, or six days when both are football."""
    if football_story(f"{title} {(summary or '')[:600]}", url) and football_story(posted_title, posted_url):
        return FOOTBALL_GAME_TOLD_HOURS
    return GAME_TOLD_HOURS


def game_weekday(summary: str) -> str:
    """The weekday the lead's score sentence puts the game on ("... Friday night"), in lower case, or ""."""
    m = _GAME_WEEKDAY_RE.search(result_sentence(summary))
    return m.group(1).lower() if m else ""


_WEEKDAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def game_day(summary: str, local_now: datetime):
    """The date of the game the lead's score sentence names a weekday for: the latest such day on or before today. A post
    that went out before that day told an earlier game (a series plays on consecutive nights). None when no day is named."""
    weekday = game_weekday(summary)
    if not weekday:
        return None
    from datetime import timedelta
    back = (local_now.weekday() - _WEEKDAY_NAMES.index(weekday)) % 7
    return (local_now - timedelta(days=back)).date()


# Dec 15 check-in: WFAA Sports' "Cooper Flagg, Daniel Gafford lead Mavericks to 129-95 rout of Trail Blazers" went out Dec 14
# at 9:50, three days after CBS News Texas' "Cooper Flagg, Daniel Gafford lead Dallas Mavericks to 129-95 win over Portland
# Trail Blazers" (Dec 11, 6:54): the station's feed dated the wire recap of Thursday's game Monday morning, and the 48-hour twin
# check had let the first post go. A final score and the teams that played it are that game for ten days; a lead that puts
# the game on a later day than the post went out tells another game (two teams can play the same score twice in a series)
GAME_REPEAT_HOURS = 10 * 24


def posted_game(state: State, title: str, summary: str, now: datetime, tz) -> str | None:
    """The title of a game result posted in the last ten days that this headline gives the same final score and the same
    teams for ("... lead Mavericks to 129-95 rout of Trail Blazers" after "... lead Dallas Mavericks to 129-95 win over
    Portland Trail Blazers"), else None."""
    scores = _final_scores(title)
    if not scores:
        return None
    day = game_day(summary, now.astimezone(tz))
    for info in (state.data.get("posted", {}) or {}).values():
        if not isinstance(info, dict) or not info.get("title"):
            continue
        try:
            at = datetime.fromisoformat(info.get("at", ""))
        except (TypeError, ValueError):
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=now.tzinfo)
        if abs((now - at).total_seconds()) > GAME_REPEAT_HOURS * 3600:
            continue
        if day and at.astimezone(tz).date() < day:
            continue                                      # the lead's game came after this post: another game
        if scores & _final_scores(info["title"]) and same_game(title, info["title"]):
            return info["title"]
    return None


# Dec 15, render 886: WFAA Sports' "Kyrie Irving out for Mavericks in first game since fracturing thumb on non-shooting hand"
# (the wire's note before Monday night's game) came dated 7:14 Tuesday morning, eight minutes after the same feed's "Cooper
# Flagg has 35 points, 11 assists and 7 rebounds as the Mavericks beat the Bucks 119-104"; CBS News Texas' recap had Irving
# sitting that game out. The station files the wire's stories under its teams each morning, which dates the night's note and
# its recap minutes apart. A player's status for a game is news until the game is played: a final score for his team dated
# from an hour before the note (the same morning's filing) on is that game, or a later one
_ONE_GAME_STATUS_RE = re.compile(r"\b(?:rul(?:e|es|ed|ing)\s+(?:[\w'’.-]+\s+){0,3}?out|won't play|will not play|"
                                 r"(?:to|will) miss|sits? out|sitting out|game-time decision|inactives?|"
                                 r"(?:questionable|doubtful) (?:for|against|vs\.?|versus|tonight|to play))\b", re.I)
# "Kyrie Irving out for Mavericks ...", "Lively II (ankle) out vs. Lakers": a name, then "out"; not "music store speaks out
# against tariffs" or "send Texas seniors out in style against Arkansas" (two posts the first draft of this rule read as notes)
_NAME_OUT_RE = re.compile(r"\b([\w'’.-]+)(?:\s*\([^)]{1,20}\))?\s+(?:is\s+|will be\s+|remains?\s+)?out\s+"
                          r"(?:for|against|vs\.?|versus|tonight|in\s+(?:first|his|tonight|game))\b", re.I)
_OUT_VERBS = {"speaks", "spoke", "speak", "sends", "send", "sent", "calls", "called", "call", "lashes", "lashed", "reaches",
              "reached", "stands", "stood", "sells", "sold", "checks", "checked", "works", "worked", "breaks", "broke", "pulls",
              "pulled", "walks", "walked", "comes", "came", "turns", "turned", "plays", "played", "holds", "held", "knocks",
              "knocked", "strikes", "struck", "maps", "mapped", "points", "pointed", "figures", "figured", "carries", "carried",
              "hands", "handed", "wipes", "wiped", "kicks", "kicked", "rolls", "rolled", "freaks", "branches", "cries", "cried"}
_ONE_GAME_RE = re.compile(r"\b(?:game|opener|matchup|against|vs\.?|versus|tonight|monday|tuesday|wednesday|thursday|friday|"
                          r"saturday|sunday)\b", re.I)
_LONG_ABSENCE_RE = re.compile(r"\b(?:season|year|weeks?|months?|indefinitely|rest of|remainder|playoffs|postseason)\b", re.I)
STATUS_NOTE_FILING_HOURS = 1.0


def player_status_note(title: str) -> bool:
    """'Kyrie Irving out for Mavericks in first game since fracturing thumb', 'Lively questionable vs. Lakers': a player's
    status for one game. 'Out for the season' and 'out four to six weeks' are injury news, and 'Irving sits out as Mavericks
    beat Bucks 119-104' is the game's result."""
    t = title or ""
    if _final_scores(t) or _RESULT_RE.search(t) or _LONG_ABSENCE_RE.search(t) or not _ONE_GAME_RE.search(t):
        return False
    if _ONE_GAME_STATUS_RE.search(t):
        return True
    m = _NAME_OUT_RE.search(t)
    return bool(m) and m.group(1)[:1].isupper() and m.group(1).lower() not in _OUT_VERBS


def status_game_played(story: Story, stories: list[Story]) -> str | None:
    """The headline, among the stories in hand, of a final score for the team a player-status note names, dated from an hour
    before the note on: the game the note looks ahead to has been played. Else None."""
    from datetime import timezone

    def aware(dt: datetime) -> datetime:
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    if not story.published or not player_status_note(story.title):
        return None
    teams = _named_teams(story.title)
    if not teams:
        return None
    since = aware(story.published) - timedelta(hours=STATUS_NOTE_FILING_HOURS)
    for other in stories:
        if other is story or not other.published or aware(other.published) < since:
            continue
        if _final_scores(other.title) and teams & _named_teams(other.title):
            return other.title
    return None


_GAME_PREVIEW_RE = re.compile(r"\b(?:vs\.?|versus|plays?|playing|face|faces|facing|hosts?|hosting|visits?|visiting|meets?|"
                              r"takes? on|preview|matchup|kickoff|tip-off|game day|gameday|tonight|square off|clash)\b", re.I)


def previewed_local_game(state: State, story: Story, now: datetime, hours: float = 36.0) -> str | None:
    """The result of a game this page previewed as local news follows the preview's place (Nov 28, render 338: "Sanchez hat
    trick sends USWNT to the World Cup with 8-0 qualifying victory over El Salvador" was 'not local enough' the night after
    "USWNT plays El Salvador in Texas Health Mansfield Stadium" went out). Returns the preview's title."""
    from .images.subject import happened
    title = story.title or ""
    if story.source_kind != "rss" or not (_SCORE_RE.search(title) or _RESULT_RE.search(title) or handed_loss(title)):
        return None
    if (story.category_hint or "") != "sports" and infer_category(story) != "sports":
        # Nov 30, render 409: KHOU's "Pregnant inmate with Houston-area ties back in custody after New Mexico escape" ("escape"
        # reads as a result) became local news through "TCU targets Jason Eck as next coach: New Mexico boss emerges ...":
        # only a game's result follows its preview
        return None
    keys = _game_keys(title)
    for info in state.data.get("posted", {}).values():
        if not isinstance(info, dict) or info.get("category") != "sports" or info.get("scope", "local") != "local":
            continue
        posted = info.get("title", "")
        if happened(posted) or _SCORE_RE.search(posted) or _RESULT_RE.search(posted):
            continue                                      # a result is not a preview: its next game is another story
        if not _GAME_PREVIEW_RE.search(posted):
            continue                                      # a coaching search, a signing or a ranking previews no game
        try:
            at = datetime.fromisoformat(info.get("at", ""))
        except Exception:
            continue
        if at.tzinfo is None:
            continue
        if 0 <= (now - at).total_seconds() <= hours * 3600 and len(keys & _game_keys(posted)) >= 2:
            return posted
    return None


# Nov 30, render 396: FOX 4's "Fort Worth breaks ground on Panther Island canals and three-acre park" came an hour after WFAA's
# "Fort Worth's Panther Island hosting groundbreaking today" went out: one ceremony, told before and after
# Dec 15, render 911: the Fort Worth Report's "Beaming with pride: UTA West signs final structural piece at new Fort Worth
# campus" went out at 8:26 pm while CBS News Texas's "UT Arlington celebrates construction milestone at new UTA West campus",
# the same topping-out ceremony, waited on the community cap for a second day: a topping out (the final beam signed and set)
# is a ceremony too, and a place named with an acronym ("UTA West", "DFW Airport") is a named place
_CEREMONY_RE = re.compile(r"\b(?:groundbreaking|ground-breaking|breaks? ground|broke ground|breaking ground|ribbon[- ]cutting|"
                          r"grand opening|dedicat(?:es|ed|ion)|unveil(?:s|ed|ing)?|"
                          r"topping[- ]out (?:ceremony|celebration)|celebrat\w* (?:the |a |its )?topping[- ]out|"
                          r"construction milestone|beam[- ]signing|final (?:structural |steel )?beam|"
                          r"(?:signs?|signed|signing) (?:the |its )?final (?:structural |steel )?(?:beam|piece))\b", re.I)
_PROPER_RUN2_RE = re.compile(r"\b((?:[A-Z][a-z]+|[A-Z]{2,})(?:\s+(?:[A-Z][a-z]+|[A-Z]{2,}))+)\b")
_CITY_NAMES = {"fort worth", "north texas", "tarrant county", "dallas fort", "east fort", "west fort"}


def same_ceremony(title: str, posted_title: str) -> bool:
    """Two headlines that report one groundbreaking, ribbon cutting, opening, dedication or topping out at the same named
    place."""
    if not (_CEREMONY_RE.search(title or "") and _CEREMONY_RE.search(posted_title or "")):
        return False

    def names(text: str) -> set[str]:
        return {n.lower() for n in _PROPER_RUN2_RE.findall((text or "").replace("’", "'"))} - _CITY_NAMES
    return bool(names(title) & names(posted_title))


# Dec 22, render 1155: the Fort Worth Report's (Arlington Report's) "Time is up for Arlington 150th observances as sculpture
# marks new era for city", a write-up of the city's Dec. 18 dedication ("On Dec. 18, the city held a dedication ceremony for
# 'Touched by Time,' an art sculpture honoring its 150th anniversary"), was drafted four days after the city's own "City
# Dedicates Public Art, 'Touched by Time,' in Downtown Arlington" went out (Dec 18, 4:20 pm): its headline names no ceremony,
# and the 48-hour twin check had passed. A posted ceremony headline that names its work in quotes is the same ceremony when a
# later story's headline or lead names that work and a ceremony; a later headline with news of its own (the work vandalized,
# moved, removed, a lawsuit over it) is not a repeat
_QUOTED_NAME_RE = re.compile(r"[\"“‘']([A-Z][^\"“”‘’']{3,60}?)[,.]?[\"”’'](?=[\s,.;:!?)]|$)")
_CEREMONY_NEWS_RE = re.compile(r"\b(?:vandal\w*|damag\w*|stolen|theft|remov\w*|relocat\w*|mov(?:e|es|ed|ing)|demoli\w*|"
                               r"lawsuit|sues?|sued|fires?|burn\w*|crash\w*|collaps\w*|arrest\w*|clos(?:e|es|ed|ing|ure)|"
                               r"protest\w*|complain\w*|petition\w*|controvers\w*|costs?|delay\w*|broken|repair\w*)\b", re.I)
CEREMONY_RETOLD_HOURS = 7 * 24


def _flat_words(text: str) -> str:
    return " ".join(re.sub(r"[\"“”‘’',.:;!?()]", " ", text or "").lower().split())


_NAME_SMALL_WORDS = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with", "from", "into"}


def _work_name(text: str) -> bool:
    """'Touched by Time' is a work's name; '‘We are going to make this happen’' is a quotation: two words or more, every
    word but the small ones capitalized."""
    words = re.findall(r"[A-Za-z0-9][\w'’-]*", text or "")
    big = [w for w in words if w.lower() not in _NAME_SMALL_WORDS]
    return len(words) >= 2 and bool(big) and all(w[0].isupper() or w[0].isdigit() for w in big)


def ceremony_told_again(title: str, summary: str, posted_title: str) -> bool:
    """A later write-up of a posted ceremony: the posted headline reports a dedication, unveiling, groundbreaking or opening
    and names its work in quotes ('Touched by Time'), and the new story's headline or lead names that work and a ceremony
    (render 1155). A later headline with news of its own (vandalized, moved, a lawsuit) is not a repeat."""
    if not _CEREMONY_RE.search(posted_title or "") or _CEREMONY_NEWS_RE.search(title or ""):
        return False
    names = [_flat_words(n) for n in _QUOTED_NAME_RE.findall(posted_title or "") if _work_name(n)]
    if not names:
        return False
    lead = f"{title or ''} {(summary or '')[:700]}"
    flat = f" {_flat_words(lead)} "
    return bool(_CEREMONY_RE.search(lead)) and any(f" {n} " in flat for n in names)


# Dec 18, render 1018: CBS News Texas's "Unruly Delta passenger indicted after urinating in galley on flight diverted to DFW,
# feds say" was held for the next day's crime cap after WFAA's "Man accused of forcing flight diversion to DFW Airport by
# urinating in plane indicted on federal charges" went out at 8:27 pm, and same_story did not call them one story: one outlet's
# noun was the other's verb ("diversion", "diverted") and "feds" is "federal", so the two shared five words of ten. These word
# families meet in same_story only (the stemmer also serves the caption checks). A conviction and its sentence stay apart:
# a verdict and the sentencing that follows are two stories (a Baytown officer's, in the headline corpus)
_STORY_WORD_FAMILIES = {
    "diversion": "divert", "diversions": "divert", "feds": "federal", "federally": "federal",
    "indictment": "indict", "indictments": "indict", "explosion": "explod", "explosions": "explod", "explode": "explod",
    "collision": "collid", "collisions": "collid", "collide": "collid",
    "evacuation": "evacuat", "evacuations": "evacuat", "evacuate": "evacuat",
    "investigation": "investigat", "investigations": "investigat", "investigate": "investigat",
    "closure": "clos", "closures": "clos", "expansion": "expand", "expansions": "expand",
    "acquisition": "acquir", "acquisitions": "acquir", "acquire": "acquir",
    "resignation": "resign", "resignations": "resign", "retirement": "retir", "retirements": "retir", "retire": "retir",
    "announcement": "announc", "announcements": "announc", "announce": "announc",
    "rescue": "rescu", "charge": "charg", "sentence": "sentenc",
}


def _story_stem(word: str) -> str:
    """_stem, with a noun and its verb in one family ("diversion" and "diverted", "indictment" and "indicted")."""
    return _STORY_WORD_FAMILIES.get(word) or _stem(word)


def _without_channel_tag(title: str) -> str:
    """'North Texas estate sales boom ... | NBCDFW' without its channel's tag; a tag in lower-case words is kept."""
    title = title or ""
    m = _TITLE_TAG_RE.search(title)
    if m and all(w[:1].isupper() or w[:1].isdigit() or w == "&" for w in m.group(0).strip(" |").split()):
        return title[:m.start()]
    return title


def same_story(a: str, b: str, threshold: float = 0.6) -> bool:
    """Two headlines about the same event (an outlet's and a station's): the shorter one's content words are mostly
    contained in the other's, and at least four of them match. A game's preview and its result are two stories.
    A channel's tag after a video's title ("... | NBCDFW") is no word of the story (render 1277)."""
    a0, b0 = a, b
    # Dec 25, render 1277: NBC 5's article "From downsizing to deal hunting: North Texas estate sales attract shoppers and
    # resellers" reached the writer a day after the session skipped NBC 5's video of the same trend feature, "North Texas
    # estate sales boom as shoppers hunt for bargains and profits | NBCDFW": the channel's tag counted as a ninth word of the
    # video's title, and five shared words of nine fell short of the share. The same-headline rule already cut the tag. Only a
    # tag that reads as a name is cut ("| NBCDFW", "| Billboard News"): a station's add-on ("| Here's what we know", "| 1
    # person detained") is the headline's own words
    a, b = _without_channel_tag(a), _without_channel_tag(b)
    a, b = _digits_to_words(a), _digits_to_words(b)          # "3 years" and "three years" are the same words
    ka, kb = {_story_stem(w) for w in title_key(a)}, {_story_stem(w) for w in title_key(b)}
    if len(ka) < 3 or len(kb) < 3:
        return False
    shared = len(ka & kb)
    if not (shared >= 4 and shared / min(len(ka), len(kb)) >= threshold):
        return False
    if two_cities(a0, b0) or different_ages(a0, b0) or different_sums(a0, b0):
        return False
    return not preview_and_result(a0, b0)


# Dec 21, render 1116: NBC 5's YouTube "DPS trooper who survived crash inspires future healthcare workers in Grand Prairie"
# went up three days after the session skipped NBC 5's article "State trooper who survived horrific crash inspires future
# healthcare workers in Grand Prairie" (Dec 18), and was drafted an hour after the three-day twin window had closed. A station
# uploads its segment days after its article ran, and a partner re-runs a story days later: a headline that is the same
# headline in other words as one the page posted or skipped in the past week is that story again. Both headlines must be
# mostly the same words: one that adds news to the old one ("..., found safe", "... dies") is a development, not a re-run
RERUN_TWIN_HOURS = 168
_TITLE_TAG_RE = re.compile(r"\s+\|\s+[\w .&'’-]{2,24}$")         # "... | NBCDFW": the channel's tag is no word of the story


@functools.lru_cache(maxsize=8192)
def _headline_stems(title: str) -> frozenset[str]:
    return frozenset(_story_stem(w) for w in title_key(_digits_to_words(_TITLE_TAG_RE.sub("", title or ""))))


def same_headline(a: str, b: str, share: float = 0.8) -> bool:
    """'DPS trooper who survived crash inspires future healthcare workers in Grand Prairie | NBCDFW' and 'State trooper who
    survived horrific crash inspires future healthcare workers in Grand Prairie': at least four content words in common, and
    `share` of each headline's words in the other (render 1116)."""
    ka, kb = _headline_stems(a), _headline_stems(b)
    shared = len(ka & kb)
    if shared < 4 or shared / max(len(ka), len(kb)) < share:
        return False
    return same_story(a, b)


# Dec 21, render 1104: WFAA's "Lancaster woman shot and killed by 20-year-old man, police say" was dropped as the story of
# "18-year-old man shot, killed in Dallas, police say", posted at 8:56 am: the two shared only a crime headline's stock words
# (shot, killed, man, police, say, year-old), and Lancaster is no city the place list knows, so the two-cities check had one
# city to read. Two headlines that each give a person's age, and no age in common, are about different people
_AGE_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
              "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
              "eighteen": 18, "nineteen": 19, "twenty": 20}
_AGE_RE = re.compile(r"\b(\d{1,3}|" + "|".join(_AGE_WORDS) + r")[- ](?:years?|yrs?)[- ]old\b", re.I)


def headline_ages(title: str) -> set[int]:
    """The ages a headline gives ("18-year-old man", "a three-year-old"); months, weeks and days are no age here."""
    out = set()
    for m in _AGE_RE.finditer(title or ""):
        w = m.group(1).lower()
        out.add(int(w) if w.isdigit() else _AGE_WORDS[w])
    return out


def different_ages(a: str, b: str) -> bool:
    """Do two headlines each give an age, and none in common (an 18-year-old killed in Dallas, a woman killed by a 20-year-old
    in Lancaster)? A follow-up that names the victim's age beside the suspect's still meets the first story."""
    aa, ab = headline_ages(a), headline_ages(b)
    return bool(aa and ab and not (aa & ab))


# Dec 23, render 1179: KXAN's "Austin resident claims $1M scratch ticket prize" was dropped as another outlet's version of
# WFAA's "North Texas resident claims $2.5 million Texas Lottery scratch ticket prize", skipped an hour before: the same
# stock words for two winners. Two headlines that each name a sum, and no sum within a tenth of one in the other (outlets
# round: "$1.2 billion" and "$1.19 billion" are one budget), are two stories: two prizes, two deals, two fines
_SUM_RE = re.compile(r"\$\s?(\d+(?:[.,]\d+)*)\s*(thousand|million|billion|trillion|k|m|b)?\b", re.I)
_SUM_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9, "trillion": 1e12}


def headline_sums(title: str) -> list[float]:
    """The sums a headline names, in dollars: '$1M' is 1,000,000, '$2.5 million' 2,500,000, '$1,500' 1,500."""
    out = []
    for m in _SUM_RE.finditer(title or ""):
        try:
            value = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        out.append(value * _SUM_SCALE.get((m.group(2) or "").lower(), 1))
    return out


def different_sums(a: str, b: str) -> bool:
    """Do two headlines each name a sum, and none close to one in the other ($1M against $2.5 million), render 1179?"""
    sa, sb = headline_sums(a), headline_sums(b)
    return bool(sa and sb) and not any(abs(x - y) <= 0.1 * max(x, y) for x in sa for y in sb)


# Dec 8, render 676: WFAA's "Juvenile arrested, charged in November fatal shooting of 29-year-old woman in South Dallas, police
# say" was dropped as the story of "Arlington police arrest 19-year-old suspect in fatal parking lot shooting", posted at 7:21
# pm: the two shared only a crime headline's stock words (arrest, fatal, police, shooting, year-old). Headlines that name two
# different cities, and no name or other proper word in common, are two stories. Counties, regions, states and countries
# hold or span cities ("Tarrant County" is Fort Worth's too), and a team's city is the team's ("Dallas Cowboys" in Arlington)
_NOT_CITY_PLACES = frozenset({
    "alabama", "alaska", "america", "arizona", "arkansas", "big bend", "brazos valley", "california", "canada", "carolina",
    "central texas", "coastal bend", "colorado", "connecticut", "dakota", "deep east texas", "delaware", "east texas", "florida",
    "georgia", "gulf coast", "hawaii", "hill country", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana",
    "maine", "maryland", "massachusetts", "mexico", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska",
    "nevada", "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north central texas", "north dakota",
    "ohio", "oklahoma", "oregon", "panhandle", "pennsylvania", "permian basin", "rhode island", "rio grande valley",
    "south carolina", "south central texas", "south dakota", "south texas", "southeast texas", "tarrant", "tennessee",
    "texas panhandle", "the valley", "utah", "vermont", "virginia", "washington", "west texas", "west virginia", "wisconsin",
    "wyoming"})


# "Dallas-area", "near Arlington", "outside Fort Worth": a headline that only places the story near a city
_NEAR_A_CITY_RE = re.compile(r"(?:\b|-)area\b|\bnear\b|\boutside\b|\bsuburbs?\b|\bmetro\b", re.I)
_TEAM_WITH_CITY: list[re.Pattern] = []


def _headline_cities(title: str) -> set[str]:
    if not _TEAM_WITH_CITY:
        from .images.subject import PLACES
        places = "|".join(re.escape(p) for p in sorted(PLACES, key=len, reverse=True))
        teams = "|".join(re.escape(t) for t in _ALL_TEAM_NAMES)
        _TEAM_WITH_CITY.append(re.compile(rf"(?<![\w])(?:(?:{places})\s+)?(?:{teams})(?![\w])|"
                                          rf"(?<![\w])(?:{places})(?:-(?:{places}))?\s+(?:ISD|independent school district|"
                                          rf"school district|schools)(?![\w])", re.I))
    # "Dallas Cowboys" is a team, wherever it plays; "Keller ISD" spans Keller, north Fort Worth and five more cities (Dec 8: a
    # "Fort Worth police say" phone theft was the "Keller ISD middle school student" story from another outlet)
    text = _TEAM_WITH_CITY[0].sub(" ", title or "")
    return {p for p in _title_places(text) if "county" not in p and p not in _NOT_CITY_PLACES}


def two_cities(a: str, b: str) -> bool:
    """Do two headlines name different cities and no city, name or other proper word in common?"""
    if _NEAR_A_CITY_RE.search(a or "") or _NEAR_A_CITY_RE.search(b or ""):
        return False
    ca, cb = _headline_cities(a), _headline_cities(b)
    if not ca or not cb or ca & cb:
        return False
    return not (_brand_tokens(a) & _brand_tokens(b))


def preview_and_result(a: str, b: str) -> bool:
    """Dec 5, render 549: KXAN's preview "No. 3 Texas seeks first SEC title, elusive win over No. 1 Georgia" went out at 8:31,
    and the night's result ("No. 3 Texas tops No. 1 Georgia 27-24 for first SEC title") shares "first", "SEC", "title" and
    "Georgia" with it: one headline looks ahead to a game, the other gives its result, and that is two stories. One way only
    (render 551): `a` is the newer headline, `b` the one already posted; a preview that comes after the result is stale, and
    same_story still calls it the story the result told."""
    def preview(t: str) -> bool:
        return bool(_PREVIEW_INTENT_RE.search(t or ""))

    def result(t: str) -> bool:          # a final score or a result verb, in a game headline that is no betting column
        return (not preview(t) and _sports_result(t) and not betting_promo(t)
                and bool(_final_scores(t) or _RESULT_RE.search(t or "") or handed_loss(t)))
    return preview(b) and result(a)


# Dec 19, render 1020: ESPN's "Court denies NCAA emergency request; Texas Tech QB Castellanos can play in CFP" was drafted the
# morning after CBS Sports' "Texas court denies NCAA's appeal in Thomas Castellanos College Football Playoff eligibility case"
# went out at 5:26 pm: one ruling (the Seventh Court of Appeals turning down the NCAA's emergency motion) told in other words
# ("request" and "appeal", "CFP" and "College Football Playoff"), three shared words of ten. Two headlines report one ruling
# when both name a court and the same kind of ruling (denies, grants, blocks, upholds, overturns) and two names of one of them
# (the parties, the people) are in the other; a ruling "again", or by a court of another level (a judge, an appeals court, the
# Supreme Court), is a new one. Two rulings of one kind for the same people within two days stay a risk the check accepts
_COURT_RE = re.compile(r"\b(?:courts?|judges?|justices?|appeals|appellate)\b", re.I)
_RULING_FAMILIES = (
    re.compile(r"\b(?:den(?:y|ies|ied|ying)|reject(?:s|ed|ing)?|turn(?:s|ed|ing)? down|refus(?:es|ed|ing))\b", re.I),
    re.compile(r"\b(?:grant(?:s|ed|ing)?|clear(?:s|ed|ing)?|allow(?:s|ed|ing)?|approv(?:es|ed|ing))\b", re.I),
    re.compile(r"\b(?:block(?:s|ed|ing)?|halt(?:s|ed|ing)?|paus(?:es|ed|ing))\b", re.I),
    re.compile(r"\b(?:uph(?:olds?|eld|olding)|affirm(?:s|ed|ing)?)\b", re.I),
    re.compile(r"\b(?:overturn(?:s|ed|ing)?|revers(?:es|ed|ing)|vacat(?:es|ed|ing)|str(?:ikes|uck|iking) down)\b", re.I),
)
_NEW_RULING_RE = re.compile(r"\b(?:again|another|once more|second time|third time)\b", re.I)
_RULING_NAME_STOP = frozenset({"court", "courts", "judge", "judges", "justice", "justices", "appeal", "appeals", "appellate",
                               "supreme", "state", "federal", "district", "county", "qb"})
_RULING_WORD_RE = re.compile(r"[A-Za-z][\w'’.&-]*")


def _court_level(title: str) -> int:
    """3 the Supreme Court, 2 an appeals court (or an appeal), 1 a judge or a trial court, 0 a court left unnamed."""
    if re.search(r"\bsupreme\b", title, re.I):
        return 3
    if re.search(r"\b(?:appeals?|appellate|circuit)\b", title, re.I):
        return 2
    if re.search(r"\b(?:judges?|district court|trial court)\b", title, re.I):
        return 1
    return 0


def _ruling_word(word: str) -> str:
    return re.sub(r"(?:'s|’s|'|’)$", "", word).strip(".").lower()


def _ruling_names(title: str) -> set[str]:
    """The capitalized words after the first (possessives dropped) that are no court word: the parties and the people."""
    return {n for w in _RULING_WORD_RE.findall(title or "")[1:]
            if w[0].isupper() and len(n := _ruling_word(w)) > 1 and n not in _RULING_NAME_STOP and n not in _STOP}


def _title_cased(title: str) -> bool:
    words = [w for w in _RULING_WORD_RE.findall(title or "") if len(w) > 3]
    return bool(words) and sum(w[0].isupper() for w in words) / len(words) >= 0.8


# Dec 22, render 1162: the Fort Worth Report's "Fort Worth Texas House election set for Feb. 2 after Democratic winner ruled
# ineligible" (Gov. Abbott's Monday proclamation, with the two candidates so far) was drafted the next afternoon, though FOX 4's
# "Gov. Abbott sets special election for Texas House District 93 after winner ruled ineligible" had gone out at 6:21 pm Monday:
# the headlines share few words, and the Report's names no district. An election called for a seat is one piece of news, however
# it is told: the same chamber, and the posted headline's district in the new story's headline or lead (or, when the posted
# headline names none, the same reason for the vacancy)
_ELECTION_CALL_RE = re.compile(r"\b(?:sets?|setting|calls?|called|calling|schedules?|scheduled|orders?|ordered)\b[^.;:]{0,40}?"
                               r"\belections?\b|\belections?\b[^.;:]{0,40}?\b(?:set|called|scheduled|ordered)\s+for\b", re.I)
_CHAMBER_RE = re.compile(r"\b(house|senate|congress(?:ional)?|council|school board|commissioners? court)\b", re.I)
_DISTRICT_NO_RE = re.compile(r"\b(?:district|HD|SD|CD|place)\s*(\d{1,3})\b", re.I)
_VACANCY_RE = re.compile(r"\b(ineligib\w*|resign\w*|di(?:es|ed)|death|dead|vacan\w*|recall\w*|expel\w*|removed)\b", re.I)


def _vacancy_reasons(text: str) -> set[str]:
    """'ruled ineligible' -> {'ineligible'}, 'dies' and 'death of' -> {'death'}."""
    out = set()
    for m in _VACANCY_RE.findall(text or ""):
        m = m.lower()
        out.add("death" if m in ("dies", "died", "death", "dead") else m[:6])
    return out


def same_election_call(title: str, summary: str, posted_title: str) -> bool:
    """'Fort Worth Texas House election set for Feb. 2 after Democratic winner ruled ineligible' after 'Gov. Abbott sets special
    election for Texas House District 93 after winner ruled ineligible': the same election called for the same seat (render
    1162)."""
    if not (_ELECTION_CALL_RE.search(title or "") and _ELECTION_CALL_RE.search(posted_title or "")):
        return False
    def chambers(text: str) -> set[str]:
        return {"congress" if m.lower().startswith("congress") else "commissioners court" if m.lower().startswith("commissioner")
                else m.lower() for m in _CHAMBER_RE.findall(text or "")}
    mine = chambers(title)
    if not mine or not mine & chambers(posted_title):
        return False
    posted_districts = set(_DISTRICT_NO_RE.findall(posted_title or ""))
    if posted_districts:
        return bool(posted_districts & set(_DISTRICT_NO_RE.findall(f"{title or ''} {(summary or '')[:900]}")))
    return bool(_vacancy_reasons(title) & _vacancy_reasons(posted_title)) and not set(_DISTRICT_NO_RE.findall(title or ""))


# Dec 24, render 1240: KXAN's "Texas House race decided by 5 votes, but Democrat disputes recount results" was drafted for 4:26
# pm, though the Texas Tribune's "Hand recount of Texas House race finds Republican won by five votes" had gone out at 8:31 am,
# its caption already saying the Democrat's challenge loomed: the headlines share five of nine content words, under same_story's
# share, and neither names the district. A race won by a handful of votes is one result, however it is told: two headlines about
# a race in the same chamber (or both naming none, with three words in common) that give the same margin are one story. A new
# step in the fight (a suit or contest filed, a court's ruling, the loser conceding, the winner sworn in) is new news
_VOTE_COUNT = r"(\d{1,6}|" + "|".join(_AGE_WORDS) + r")"
_VOTE_MARGIN_RE = re.compile(r"\b(?:by|of)\s+(?:just\s+|only\s+|a\s+mere\s+)?" + _VOTE_COUNT + r"\s+votes?\b|"
                             r"\b" + _VOTE_COUNT + r"[- ]votes?\s+(?:margin|lead|edge|win|victory|difference)\b", re.I)
_RACE_WORD_RE = re.compile(r"\b(?:races?|recounts?|runoffs?|elections?|seats?|contests?)\b", re.I)
_RACE_STEP_RE = re.compile(r"\b(?:files?|filed|filing|sues?|sued|suing|lawsuits?|(?<!commissioners )court|judges?|"
                           r"rul(?:es|ed|ing)|overturn\w*|conced(?:e|es|ed|ing)|sworn|swears?|new election|redo|appeal\w*)\b", re.I)


def vote_margins(text: str) -> set[int]:
    """'won by five votes' and 'decided by 5 votes' -> {5}; 'a 12-vote margin' -> {12}."""
    out = set()
    for m in _VOTE_MARGIN_RE.finditer(text or ""):
        w = (m.group(1) or m.group(2)).lower()
        out.add(int(w) if w.isdigit() else _AGE_WORDS[w])
    return out


def same_vote_margin(title: str, summary: str, posted_title: str) -> bool:
    """'Texas House race decided by 5 votes, but Democrat disputes recount results' after 'Hand recount of Texas House race finds
    Republican won by five votes': one race in one chamber, decided by one margin (render 1240)."""
    if not (_RACE_WORD_RE.search(title or "") and _RACE_WORD_RE.search(posted_title or "")):
        return False
    if _RACE_STEP_RE.search(title or "") and not _RACE_STEP_RE.search(posted_title or ""):
        return False
    posted = vote_margins(posted_title)
    if not posted or not posted & vote_margins(f"{title or ''} {(summary or '')[:600]}"):
        return False
    mine_d, theirs_d = set(_DISTRICT_NO_RE.findall(title or "")), set(_DISTRICT_NO_RE.findall(posted_title or ""))
    if (mine_d and theirs_d and not mine_d & theirs_d) or two_cities(title or "", posted_title or ""):
        return False

    def chambers(text: str) -> set[str]:
        return {"congress" if m.lower().startswith("congress") else "commissioners court" if m.lower().startswith("commissioner")
                else m.lower() for m in _CHAMBER_RE.findall(text or "")}
    mine, theirs = chambers(title), chambers(posted_title)
    if mine or theirs:
        return bool(mine & theirs)
    return len(_headline_stems(title) & _headline_stems(posted_title)) >= 3

def same_ruling(title: str, posted_title: str) -> bool:
    """Two headlines that report one court ruling: both name a court and the same kind of ruling, and two names of one in
    sentence case are in the other. A ruling "again" is a new one, and so is one by a court of another level."""
    a, b = title or "", posted_title or ""
    if not (_COURT_RE.search(a) and _COURT_RE.search(b)):
        return False
    if not any(rx.search(a) and rx.search(b) for rx in _RULING_FAMILIES):
        return False
    if _NEW_RULING_RE.search(a) or _NEW_RULING_RE.search(b):
        return False
    la, lb = _court_level(a), _court_level(b)
    if (la and lb and la != lb) or ((la == 3) != (lb == 3)):
        return False
    wa = {_ruling_word(w) for w in _RULING_WORD_RE.findall(a)}
    wb = {_ruling_word(w) for w in _RULING_WORD_RE.findall(b)}
    return any(len(_ruling_names(h) & other) >= 2 for h, other in ((a, wb), (b, wa)) if not _title_cased(h))


# Dec 5, render 545: NBC 5's "Robots will soon roam Fort Worth sidewalks to assess accessibility" was drafted the morning
# after the City of Fort Worth's video "Say Hello to Daxbot! Fort Worth's New Sidewalk Assessment Robot" went out: the
# headlines share only "robot" and "sidewalk", under same_story's four words. A new kind of machine in town (a robot, a
# drone, a scooter) is rare news, so two headlines that name the same one and the same North Texas place and share another
# content word are one story (a robot vacuum sale or the UN's "killer robots" names no place of ours)
_NOVEL_THING_WORDS = ("robot", "robots", "robotic", "drone", "drones", "scooter", "scooters", "e-bike", "e-bikes", "ebike",
                      "ebikes", "robotaxi", "robotaxis", "driverless", "self-driving", "autonomous")


def same_new_thing(title: str, posted_title: str) -> bool:
    ka = {_stem(w) for w in title_key(_digits_to_words(title))}
    kb = {_stem(w) for w in title_key(_digits_to_words(posted_title))}
    shared = ka & kb
    if len(shared) < 2 or not shared & {_stem(w) for w in _NOVEL_THING_WORDS}:
        return False

    def places(text: str) -> set[str]:
        low = (text or "").lower()
        return {p for p in _TARRANT_PLACES + _NON_TARRANT_PLACES if re.search(r"\b" + re.escape(p) + r"\b", low)}
    return bool(places(title) & places(posted_title))        # a Dallas drone and a Fort Worth drone are two stories


# Dec 20, render 1062: WFAA's "North Texas SWAT team spent hours getting barricaded person out of Mansfield home" reached the
# writer the morning after CBS News Texas's "Wanted man taken into custody after SWAT standoff at Mansfield home, authorities say"
# went out at 8:16 pm, held only for want of a picture, so its retry could have posted the standoff again: the headlines share
# "SWAT", "Mansfield" and "home", under same_story's four words, and one says "standoff" where the other says "barricaded". A
# standoff is rare news in a city: two headlines that both tell one (SWAT, a standoff, a barricaded person, a hostage), name the
# same city and share another content word are one story. A police force's stock words and a part of town are no such word, so
# two Fort Worth standoffs, at a home and at an apartment, stay two stories
_STANDOFF_WORDS = ("swat", "standoff", "standoffs", "barricaded", "barricade", "barricades", "hostage", "hostages")
_STANDOFF_WORD_RE = re.compile(r"\b(?:" + "|".join(_STANDOFF_WORDS) + r")\b", re.I)
_STANDOFF_STOCK_WORDS = ("police", "officer", "officers", "authorities", "officials", "say", "says", "said", "man", "woman",
                         "person", "people", "suspect", "suspects", "team", "unit", "units", "county", "sheriff", "deputies",
                         "hour", "hours", "long", "after", "end", "ends", "ended", "situation", "scene", "incident", "call",
                         "called", "respond", "responds", "responded", "responding", "response", "near", "north", "south", "east",
                         "west", "northeast", "northwest", "southeast", "southwest", "downtown", "texas")


def same_standoff(title: str, posted_title: str) -> bool:
    """Two headlines that tell one standoff: both name SWAT, a standoff, a barricaded person or a hostage, the same city, and
    another content word beyond the police's stock words ("home")."""
    if not (_STANDOFF_WORD_RE.search(title or "") and _STANDOFF_WORD_RE.search(posted_title or "")):
        return False
    ca, cb = _headline_cities(title), _headline_cities(posted_title)
    if not ca & cb:
        return False
    drop = ({_stem(w) for w in _STANDOFF_WORDS + _STANDOFF_STOCK_WORDS}
            | {_stem(w) for c in ca | cb for w in re.findall(r"[a-z0-9']+", c.lower())})
    ka = {_stem(w) for w in title_key(_digits_to_words(title))} - drop
    kb = {_stem(w) for w in title_key(_digits_to_words(posted_title))} - drop
    return bool(ka & kb)


# Dec 15, render 905: the Fort Worth Report's "Frida Kahlo ballet leaps into North Texas in spring 2028" went out at 4:26 pm, and
# CultureMap's "Texas Ballet Theater to premiere Frida Kahlo ballet in Fort Worth" (the same announcement) came back to the queue
# an hour later: the headlines share only "Frida", "Kahlo" and "ballet", under every other repeat check. A work named for a
# person (a ballet, an opera, a musical, an exhibit, a documentary) is one production: two headlines that name the same art form
# and share two more words written as a name are one story. A word is a name when both headlines capitalize it and one of them,
# written in sentence case, capitalizes it mid-headline; places, the company or the hall putting it on, and the art form are no
# name, so two Texas Ballet Theater productions stay two stories
_PRODUCTION_WORDS = ("ballet", "ballets", "opera", "operas", "musical", "musicals", "exhibit", "exhibits", "exhibition",
                     "exhibitions", "documentary", "documentaries", "docuseries", "biopic", "biopics")
_PRODUCTION_HOUSE_WORDS = {"theater", "theatre", "theaters", "theatres", "company", "symphony", "orchestra", "chorus", "choir",
                           "society", "museum", "hall", "center", "centre", "studio", "studios", "festival", "academy", "school",
                           "university", "college", "gallery", "foundation", "art", "arts", "performing", "presents"}
_HEADLINE_SMALL_WORDS = {"about", "amid", "near", "onto", "upon", "than", "when", "while", "before", "during", "through", "against",
                         "between", "under", "without", "across", "around", "into", "from", "with", "over", "after", "this",
                         "that", "will", "says", "said", "their", "they", "your", "what", "where", "here", "there"}


def same_production(title: str, posted_title: str) -> bool:
    arts = {_stem(w) for w in _PRODUCTION_WORDS}
    ka = {_stem(w) for w in title_key(title)}
    kb = {_stem(w) for w in title_key(posted_title)}
    if not ka & kb & arts:
        return False

    def tokens(t: str) -> list[str]:
        return [re.sub(r"['’]s$", "", w) for w in re.findall(r"[A-Za-z][A-Za-z'’-]*", t or "")]

    def sentence_case(toks: list[str]) -> bool:    # a headline that leaves a content word in lower case capitalizes names only
        return any(w[0].islower() and len(w) >= 4 and w.lower() not in _STOP | _HEADLINE_SMALL_WORDS for w in toks)

    ta, tb = tokens(title), tokens(posted_title)
    caps_a = {w.lower() for w in ta if w[0].isupper()}
    caps_b = {w.lower() for w in tb if w[0].isupper()}
    mid = set()                                    # capitalized past the first word of a sentence-case headline
    for toks in (ta, tb):
        if sentence_case(toks):
            mid |= {w.lower() for w in toks[1:] if w[0].isupper()}
    places = {w for p in _TARRANT_PLACES + _NON_TARRANT_PLACES for w in p.split()} | {"texas", "north", "dfw", "metroplex"}
    names = {w for w in caps_a & caps_b & mid
             if len(w) > 2 and w not in places and w not in _PRODUCTION_HOUSE_WORDS and w not in _NOT_NAMES
             and _stem(w) not in arts and w not in _STOP}
    return len(names) >= 2


_NOT_NAMES = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march", "april",
              "may", "june", "july", "august", "september", "october", "november", "december", "thanksgiving", "christmas",
              "halloween", "easter", "texas", "north", "the", "a", "an", "new", "breaking", "update", "watch", "video", "photos"}


def same_event(title: str, summary: str, posted_title: str) -> bool:
    """Nov 23: FOX 4's "Dallas Cowboys raffle off Thanksgiving game tickets for blood drive donors" five hours after "Dallas
    Cowboys partner with Carter BloodCare to host blood drive ahead of Thanksgiving": the headlines share five words, just
    under same_story's bar, and the new story's lead names the partner the first headline named. Headlines that share four
    content words are one event when every name the earlier headline carried beyond them is in the new headline or lead."""
    ka = {_stem(w) for w in title_key(_digits_to_words(title))}
    kb = {_stem(w) for w in title_key(_digits_to_words(posted_title))}
    shared = ka & kb
    if len(shared) < 4 or different_ages(title, posted_title):
        return False                       # render 1104: a woman killed by a 20-year-old is not the 18-year-old's killing
    names = []
    for n in re.findall(r"\b[A-Z][A-Za-z&'’.-]*(?:\s+[A-Z][A-Za-z&'’.-]*)*", posted_title or ""):
        words = [w for w in re.findall(r"[a-z0-9']+", n.lower()) if w not in _NOT_NAMES and len(w) > 2]
        if words and not all(_stem(w) in shared for w in words):
            names.append(" ".join(words))
    if not names:
        return False                       # nothing but the shared words: "Fort Worth forecast for Tuesday" is another day's forecast
    lead = " ".join(re.findall(r"[a-z0-9']+", f"{title or ''} {(summary or '')[:700]}".lower()))
    return all(f" {n} " in f" {lead} " for n in names)


# Dec 25, render 1264: FOX 4's "Fort Worth shooting on Christmas Eve leaves man dead" ("Fort Worth police are investigating a
# fatal Christmas Eve shooting in the 200 block of Heights Lane ...") is the killing WFAA's "Fort Worth police investigating
# fatal shooting, authorities say" told at 9:17 ("A meeting between two men Thursday afternoon turned violent"); the two
# headlines share one content word, under same_story's four, and only the Irving match (above) kept it off the page. Two
# headlines from the same day that each tell one person killed in a shooting or a stabbing in the same city are one killing
# when nothing tells them apart: no ages that differ, no second death, no other side of town, not the police as the shooters
# in one only, not a stabbing against a shooting. An arrest, a charge, a name, a vigil or a family's words is news of its own
SAME_KILLING_HOURS = 24
_SHOOT_OR_STAB = r"(?:shoot(?:s|ing|ings)?|shot|stab(?:s|bing|bings|bed)?)"
_KILLING_RE = re.compile(
    rf"\b(?:fatal(?:ly)?|deadly)\s+(?:[\w'’-]+\s+){{0,2}}?{_SHOOT_OR_STAB}\b|"
    rf"\b(?:shot|stabbed)\s+(?:and\s+)?(?:killed|dead|to death)\b|"
    rf"\b(?:shooting|stabbing)\s+(?:[\w'’-]+\s+){{0,5}}?(?:leaves?|left|leaving)\s+(?:[\w-]+\s+){{0,2}}?dead\b|"
    rf"\b(?:killed|dies|died|dead)\s+(?:[\w'’-]+\s+){{0,4}}?(?:in|after)\s+(?:an?\s+|the\s+)?(?:[\w-]+\s+){{0,3}}?"
    rf"(?:shooting|stabbing)\b", re.I)
_KILLING_NEWS_RE = re.compile(r"\b(?:arrest\w*|charg\w*|indict\w*|identif\w*|named?|names|sentenc\w*|convict\w*|guilty|plea\w*|"
                              r"trial|verdict|vigils?|funerals?|memorials?|mourn\w*|honou?r\w*|remember\w*|rewards?|surrender\w*|"
                              r"custody|booked|jail\w*|bond|bail|manhunt|wanted|sought|search\w*|famil(?:y|ies)|mother|father|"
                              r"wife|husband|son|daughter|brother|sister|friends?|community|neighbors?|update)\b", re.I)
_POLICE_SHOOTERS_RE = re.compile(r"\b(?:police|officers?|cops?|deput(?:y|ies)|troopers?|marshals?|agents?)\s+(?:fatally\s+)?"
                                 r"(?:shoot\w*|shot)\b|\bofficer-involved\b|\bshot (?:and killed )?by (?:police|an? officer|"
                                 r"officers|deput(?:y|ies)|a trooper)\b", re.I)
_MORE_DEAD_RE = re.compile(r"\b(?:two|three|four|five|six|2|3|4|5|6|several|multiple)\s+(?:[\w-]+\s+){0,2}?(?:dead|killed|die|died|"
                           r"people|men|women|victims|teens|children|kids|brothers|sisters)\b|\b(?:double|triple|mass)\b|"
                           r"\bmurder-suicide\b", re.I)
_TOWN_SIDES = ("north", "south", "east", "west", "northeast", "northwest", "southeast", "southwest", "central", "downtown")


def _town_sides(title: str, cities: set[str]) -> set[str]:
    """'east Fort Worth', 'southeast Dallas': the side of a named city a headline puts its story on."""
    low = (title or "").lower()
    sides = "|".join(_TOWN_SIDES)
    return {m.group(1) for c in cities for m in re.finditer(rf"\b({sides})\s+{re.escape(c)}\b", low)}


def same_city_killing(title: str, summary: str, posted_title: str) -> bool:
    """One fatal shooting or stabbing in one city, told by two outlets in other words (render 1264): both headlines (the new
    one, or its first sentences) tell one person killed, they name the same city and only it, and nothing tells them apart."""
    t, p = title or "", posted_title or ""
    if not re.search(rf"\b(?:{_SHOOT_OR_STAB}|killed|dead|dies|died|homicide|murder\w*)\b", t, re.I):
        return False
    if not (_KILLING_RE.search(t) or _KILLING_RE.search(f"{t} {(summary or '')[:300]}")) or not _KILLING_RE.search(p):
        return False
    if _KILLING_NEWS_RE.search(t) or _KILLING_NEWS_RE.search(p):
        return False                       # an arrest, a name, a vigil: the next story about the killing
    ct, cp = _headline_cities(t), _headline_cities(p)
    if not ct or ct != cp:
        return False
    if different_ages(t, p) or bool(_MORE_DEAD_RE.search(t)) != bool(_MORE_DEAD_RE.search(p)):
        return False
    if bool(_POLICE_SHOOTERS_RE.search(t)) != bool(_POLICE_SHOOTERS_RE.search(p)):
        return False
    if bool(re.search(r"\bstab", t, re.I)) != bool(re.search(r"\bstab", p, re.I)):
        return False
    st, sp = _town_sides(t, ct), _town_sides(p, cp)
    return not (st and sp and not st & sp)


# Dec 26, render 1326: FOX 4's "North Texas police officer shoots Fort Worth woman, claims she came at him with knife" went out
# at 8:39 pm while three accounts of the same Decatur traffic-stop shooting waited: CBS News Texas's "Decatur police shoot,
# wound woman who reportedly wielded knife, department says" and NBC 5's "Woman shot after threatening police during Decatur
# traffic stop, police say" (both held by the day's crime cap, so due the next morning) and WFAA's "Fort Worth woman shot by
# Decatur police officer during traffic stop, department says" (held for a condition the police had since revised). The
# headlines share two or three content words, under same_story's four, and FOX 4's never names Decatur. Two accounts within
# two days of the police shooting someone are one shooting when they tell the same kind of person (a woman, a man, a teen),
# the same outcome (wounded, or killed), no follow-up (a name, a charge, a family, a video, a lawsuit) and no two different
# cities it happened in, and they share a detail: a city (where it happened or where she lived), an uncommon weapon (a knife,
# a machete, a bat; not a gun, which most police shootings have) or the scene (a traffic stop, a mental health call, a
# chase). The new account's first sentences may supply the city and the detail; the posted side is its headline
SAME_POLICE_SHOOTING_HOURS = 48
_POLICE_SHOT_RE = re.compile(
    r"\bshot\s+(?:and\s+(?:killed|wounded)\s+)?by\s+(?:an?\s+|the\s+)?(?:[\w'’-]+\s+){0,3}?(?:police|officers?|cops?|deput(?:y|ies)|"
    r"troopers?)\b|"
    r"\bshot\s+(?:after|while|when|as)\s+(?:(?:she|he|they)\s+)?(?:[\w'’-]+\s+){0,2}?(?:threaten\w*|attack\w*|confront\w*|lung\w*|"
    r"advanc\w*|charg(?:ed|ing)\s+(?:at|toward)|point\w*|swing\w*|assault\w*|fight\w*|struggl\w*|(?:shoot\w*|fir\w*)\s+at)\s+"
    r"(?:[\w'’-]+\s+){0,3}?(?:police|officers?|cops?|deput(?:y|ies)|troopers?)\b", re.I)
_SHOT_PERSON_RE = re.compile(r"\b(wom[ae]n|m[ae]n|teen(?:ager)?s?|boys?|girls?)\b", re.I)
_SHOT_FATAL_RE = re.compile(r"\b(?:kill\w*|fatal\w*|dies|died|dead|deadly|death)\b", re.I)
_SHOT_FOLLOWUP_RE = re.compile(r"\b(?:arrest\w*|charged|charges|indict\w*|identif\w*|named|names|sentenc\w*|convict\w*|guilty|"
                               r"trial|verdict|vigils?|funerals?|memorials?|mourn\w*|famil(?:y|ies)|mother|father|wife|husband|"
                               r"son|daughter|brother|sister|body[- ]?cam\w*|dash[- ]?cam\w*|footage|video|released?|leave|"
                               r"cleared|grand jury|no[- ]bill\w*|lawsuit|sues?|sued|settle\w*|protest\w*|updated?)\b", re.I)
_SHOT_WEAPON_RE = re.compile(r"\b(knife|knives|machete|sword|axe|ax|hatchet|hammer|(?:baseball\s+)?bat|crowbar|screwdriver|"
                             r"scissors|box\s+cutter|razor|tire\s+iron|(?:bb|pellet|airsoft|replica|toy|fake)\s+(?:gun|rifle|pistol))\b",
                             re.I)
_SHOT_SCENE_RE = re.compile(r"\b(traffic stop|mental[- ]health (?:call|crisis)|welfare check|domestic (?:call|disturbance)|chase|"
                            r"pursuit|standoff|carjacking|robbery|burglary)\b", re.I)
_HOMETOWN_AFTER_RE = re.compile(r"\s*(?:-area\s+)?(?:wom[ae]n|m[ae]n|teen(?:ager)?s?|boys?|girls?|residents?|native|famil(?:y|ies)|"
                                r"couple|mother|father|mom|dad)\b", re.I)
_HOMETOWN_BEFORE_RE = re.compile(r"\b(?:of|from)\s+$", re.I)
_REGION_POLICE_RE = re.compile(r"\b(?:north texas|north central texas|dfw|d-fw|metroplex|area|suburban|nearby)\s+"
                               r"(?:police|officers?|cops?|deput(?:y|ies)|troopers?|sheriff'?s?)\b", re.I)
_SHOT_NORMAL = {"women": "woman", "men": "man", "teens": "teen", "teenager": "teen", "teenagers": "teen", "boys": "boy",
                "girls": "girl", "knives": "knife", "ax": "axe", "baseball bat": "bat", "pursuit": "chase",
                "mental-health call": "mental health call", "mental-health crisis": "mental health call",
                "mental health crisis": "mental health call"}


def _shot_words(rx: re.Pattern, text: str) -> set[str]:
    return {_SHOT_NORMAL.get(w, w) for w in (re.sub(r"\s+", " ", m.group(1).lower()) for m in rx.finditer(text or ""))}


def police_shot(text: str) -> bool:
    """'Decatur police shoot, wound woman', 'Fort Worth woman shot by Decatur police officer', 'Woman shot after threatening
    police': a headline that tells the police shooting someone."""
    return bool(_POLICE_SHOOTERS_RE.search(text or "") or _POLICE_SHOT_RE.search(text or ""))


def _shot_city_roles(text: str) -> tuple[set[str], set[str]]:
    """(where it happened, home towns) among the cities a police-shooting headline or lead names: "Fort Worth woman", "a driver
    of Fort Worth" and "a man from Arlington" are home towns; "Decatur police", "in Decatur", "Decatur traffic stop" the scene."""
    low = (text or "").lower()
    scene, home = set(), set()
    for c in _headline_cities(text):
        for m in re.finditer(rf"\b{re.escape(c)}\b", low):
            if _HOMETOWN_AFTER_RE.match(low[m.end():]) or _HOMETOWN_BEFORE_RE.search(low[max(0, m.start() - 8):m.start()]):
                home.add(c)
            else:
                scene.add(c)
    return scene, home


def same_police_shooting(title: str, summary: str, posted_title: str) -> bool:
    """One police shooting, two outlets (render 1326): both headlines tell the police shooting the same kind of person with
    the same outcome and no follow-up, they put it in no two different cities, and they share where it happened, a home town,
    an uncommon weapon or the scene (the new account's first sentences may supply those). "North Texas police officer shoots
    Fort Worth woman" withholds the officer's city, so it is not "Fort Worth police shoot woman"."""
    t, p = title or "", posted_title or ""
    if not (police_shot(t) and police_shot(p)) or _SHOT_FOLLOWUP_RE.search(t) or _SHOT_FOLLOWUP_RE.search(p):
        return False
    who = _shot_words(_SHOT_PERSON_RE, t)
    if not who or who != _shot_words(_SHOT_PERSON_RE, p):
        return False
    if bool(_SHOT_FATAL_RE.search(t)) != bool(_SHOT_FATAL_RE.search(p)):
        return False
    st, ht = _shot_city_roles(t)
    sp, hp = _shot_city_roles(p)
    if st and sp and not st & sp:
        return False
    if (st & hp and not sp and _REGION_POLICE_RE.search(p)) or (sp & ht and not st and _REGION_POLICE_RE.search(t)):
        return False
    lead = (summary or "")[:700]
    sl, hl = _shot_city_roles(lead)
    told = f"{t} {lead}"
    return bool((st | sl) & sp or (ht | hl) & hp
                or _shot_words(_SHOT_WEAPON_RE, told) & _shot_words(_SHOT_WEAPON_RE, p)
                or _shot_words(_SHOT_SCENE_RE, told) & _shot_words(_SHOT_SCENE_RE, p))


# Dec 29, render 1451: CBS News Texas's '"I'm hit multiple times": 2 teens face charges for ambush shooting of Dallas officer'
# was held by the day's crime cap for the next morning next to WFAA's "Arrests made after Dallas police officer shot early
# Tuesday" and NBC 5's "Suspects arrested after Dallas officer shot in 'ambush'", held the same way: one pair of arrests,
# three outlets. same_story joined WFAA's and NBC 5's headlines but not CBS's, which shares three content words with each, so
# the arrests would have gone out twice and taken both of the day's crime posts. Two headlines that each report arrests or
# charges in the same kind of attack (shot, stabbed, struck) on the same kind of officer (police, deputy, trooper) in the same
# city, within two days, are one story: the arrests are the news. A death on one side only, or a follow-up (a bond, a court
# date, names, an indictment, a video), is a development of its own
SAME_OFFICER_ARRESTS_HOURS = 48
_OFFICER_ROLE = r"(?:police\s+|sheriff'?s?\s+|state\s+|patrol\s+)?(officers?|cops?|deput(?:y|ies)|troopers?|constables?)"
_OFFICER_HARM_RES = (
    re.compile(rf"\b{_OFFICER_ROLE}\s+(?:was\s+|were\s+|is\s+|are\s+|gets?\s+|got\s+|being\s+)?(shot(?:\s+at)?|ambushed|wounded|"
               r"stabbed|run\s+over|struck|hit|dragged|rammed|attacked|assaulted|injured|hurt|killed|slain|gunned\s+down)\b", re.I),
    re.compile(r"\b(shooting|ambush(?:ing)?|stabbing|killing|murder|slaying|attack|assault|wounding|death|dragging)\s+(?:of|on)\s+"
               rf"(?:an?\s+|the\s+|two\s+|2\s+)?(?:[\w'’-]+\s+){{0,3}}?{_OFFICER_ROLE}\b", re.I),
    re.compile(rf"\b(ambush(?:ed)?)\s+(?:on\s+)?(?:an?\s+|the\s+)?(?:[\w'’-]+\s+){{0,2}}?{_OFFICER_ROLE}\b", re.I),
)
_OFFICER_HARM_NORMAL = {"shot at": "shot", "shooting": "shot", "ambushed": "shot", "ambush": "shot", "ambushing": "shot",
                        "gunned down": "killed", "stabbing": "stabbed", "run over": "struck", "hit": "struck", "dragged": "struck",
                        "dragging": "struck", "rammed": "struck", "assaulted": "attacked", "assault": "attacked",
                        "attack": "attacked", "wounding": "wounded", "injured": "hurt", "killing": "killed", "murder": "killed",
                        "slaying": "killed", "slain": "killed", "death": "killed"}
_OFFICER_ROLE_NORMAL = {"officers": "officer", "cop": "officer", "cops": "officer", "deputies": "deputy", "troopers": "trooper",
                        "constables": "constable"}
_ARREST_NEWS_RE = re.compile(r"\b(?:arrests?|arrested|charged|charges?|in custody|detained|apprehended|captured|booked|"
                             r"surrender(?:s|ed)?|turn(?:s|ed)\s+(?:himself|herself|themselves)\s+in)\b", re.I)
_ARREST_FOLLOWUP_RE = re.compile(r"\b(?:bonds?|bail|court|judge|arraign\w*|indict\w*|pleads?|plea|trial|sentenc\w*|convict\w*|"
                                 r"guilty|verdict|identified|names?|named|mugshots?|booking photos?|video|body[- ]?cam\w*|"
                                 r"footage|funerals?|vigils?|memorials?|honou?r\w*|returns?\s+home|released\s+from|"
                                 r"discharged|upgraded)\b", re.I)
_OFFICER_FATAL_RE = re.compile(r"\b(?:killed|dies|died|dead|death|slain|fatal\w*|murder\w*|gunned\s+down)\b", re.I)
_ATTEMPTED_MURDER_RE = re.compile(r"\battempted\s+(?:capital\s+)?murder(?:ing)?\b", re.I)


def _officer_harms(text: str) -> set[tuple[str, str]]:
    """('officer', 'shot') for "Dallas police officer shot", "ambush shooting of Dallas officer", "officer shot in 'ambush'".
    An attempted murder of an officer is an attack on him, not a killing."""
    found = set()
    text = _ATTEMPTED_MURDER_RE.sub("attack", text or "")
    for rx in _OFFICER_HARM_RES:
        for m in rx.finditer(text):
            a, b = (x.lower() for x in m.groups())
            role, harm = (a, b) if rx is _OFFICER_HARM_RES[0] else (b, a)
            harm = re.sub(r"\s+", " ", harm)
            found.add((_OFFICER_ROLE_NORMAL.get(role, role), _OFFICER_HARM_NORMAL.get(harm, harm)))
    return found


def same_officer_arrests(title: str, summary: str, posted_title: str) -> bool:
    """One set of arrests in an attack on an officer, two outlets (render 1451): both headlines report arrests or charges, in
    the same kind of attack on the same kind of officer, with a death on both sides or neither and no follow-up, and they share
    the city (the new account's first sentences may supply it)."""
    t, p = title or "", posted_title or ""
    if not (_ARREST_NEWS_RE.search(t) and _ARREST_NEWS_RE.search(p)):
        return False
    if _ARREST_FOLLOWUP_RE.search(t) or _ARREST_FOLLOWUP_RE.search(p):
        return False
    if not _officer_harms(t) & _officer_harms(p):
        return False
    if bool(_OFFICER_FATAL_RE.search(_ATTEMPTED_MURDER_RE.sub(" ", t))) != \
            bool(_OFFICER_FATAL_RE.search(_ATTEMPTED_MURDER_RE.sub(" ", p))):
        return False
    posted_cities, cities = _headline_cities(p), _headline_cities(t)
    return bool(posted_cities and (cities & posted_cities if cities else _headline_cities((summary or "")[:400]) & posted_cities))


# Dec 26, render 1331: NBC 5's "Five years after deadly Garland shooting, a mother still waits for justice" and WFAA's "Five
# years later, Garland triple homicide suspect still at large" (both held by the day's crime cap, so due the next morning) are
# one story: the fifth anniversary of a Garland store killing whose suspect is still sought. They share two content words,
# under same_story's four, and same_city_killing rightly reads a mother's words or a manhunt as news of its own. Two headlines
# that mark the same anniversary ("five years after", "5 years later", "fifth anniversary") of a killing, a death or a case in
# the same city, within two days, are one story: the anniversary is the news, and the outlets tell it on the same day
SAME_ANNIVERSARY_HOURS = 48
_YEARS_UNITS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
_YEARS_TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
                "seventeen": 17, "eighteen": 18, "nineteen": 19}
_YEARS_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_YEARS_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
                   "ninth": 9, "tenth": 10, "twentieth": 20, "fiftieth": 50}
# "Twenty-seven years later" is 27, not the "seven years later" inside it
_YEARS_NUM = (rf"(?:{'|'.join(_YEARS_TENS)})(?:-(?:{'|'.join(_YEARS_UNITS)}))?|{'|'.join(_YEARS_TEENS)}|{'|'.join(_YEARS_UNITS)}|"
              rf"an?|\d{{1,3}}")
_ANNIVERSARY_RE = re.compile(
    rf"\b({_YEARS_NUM})[- ]years?\s+(?:after|later|since|on|ago)\b|"
    rf"\b({_YEARS_NUM})[- ]years?[- ]anniversary\b|"
    rf"\b({'|'.join(_YEARS_ORDINALS)}|\d{{1,3}}(?:st|nd|rd|th))\s+anniversary\b", re.I)
_ANNIVERSARY_CASE_RE = re.compile(r"\b(?:shoot\w*|shot|homicides?|murder\w*|kill\w*|slay\w*|slain|stabb\w*|deadly|deaths?|dead|"
                                  r"died|missing|disappear\w*|cold case|unsolved|suspects?)\b", re.I)
# what happened, when a headline says: a shooting's anniversary is not a crash's, whatever the city and the years
_ANNIVERSARY_KINDS = (("violence", re.compile(r"\b(?:shoot\w*|shot|gunfire|gunman|homicides?|murder\w*|slay\w*|slain|stabb\w*|"
                                              r"massacre|ambush\w*)\b", re.I)),
                      ("crash", re.compile(r"\b(?:crash\w*|wreck\w*|collisions?|hit-and-run|pileups?)\b", re.I)),
                      ("fire", re.compile(r"\b(?:fires?|blaze|explosions?|blast)\b", re.I)),
                      ("missing", re.compile(r"\b(?:missing|disappear\w*|vanish\w*|abduct\w*|kidnap\w*)\b", re.I)),
                      ("storm", re.compile(r"\b(?:tornado\w*|storms?|floods?|flooding)\b", re.I)))


def _anniversary_years(text: str) -> int:
    """5 for "Five years after ...", "5 years later", "five-year anniversary" or "fifth anniversary"; 0 when none is marked."""
    m = _ANNIVERSARY_RE.search(text or "")
    if not m:
        return 0
    word = (m.group(1) or m.group(2) or m.group(3) or "").lower()
    if word.isdigit():
        return int(word)
    if word[:-2].isdigit():
        return int(word[:-2])                                  # "5th anniversary"
    if word in ("a", "an"):
        return 1
    tens, _, unit = word.partition("-")
    if tens in _YEARS_TENS:
        return _YEARS_TENS[tens] + _YEARS_UNITS.get(unit, 0)
    return _YEARS_TEENS.get(word) or _YEARS_UNITS.get(word) or _YEARS_ORDINALS.get(word, 0)


def same_anniversary(title: str, summary: str, posted_title: str) -> bool:
    """Two outlets marking the same anniversary of one city's killing or case (render 1331): the same number of years in both
    headlines, a killing, a death or a case in both, and the same city (the new story's first sentence may name it)."""
    years = _anniversary_years(title)
    if not years or years != _anniversary_years(posted_title):
        return False
    if not (_ANNIVERSARY_CASE_RE.search(title or "") and _ANNIVERSARY_CASE_RE.search(posted_title or "")):
        return False
    kt = {k for k, rx in _ANNIVERSARY_KINDS if rx.search(title or "")}
    kp = {k for k, rx in _ANNIVERSARY_KINDS if rx.search(posted_title or "")}
    if kt and kp and not kt & kp:
        return False                       # five years after a shooting, five years after a crash: two cases
    cp = _headline_cities(posted_title)
    ct = _headline_cities(title) or _headline_cities(re.split(r"(?<=[.!?])\s+(?=[\"“A-Z])", (summary or "").strip(), maxsplit=1)[0])
    return bool(ct and cp and ct & cp)


# Dec 30, render 1465: FOX 4's "Mother of drowned Rowlett teen says justice system 'failed' her family, renews calls for
# homicide charges" reached the writer that afternoon, held only by the day's crime cap and so deferred to the next morning,
# five hours after CBS News Texas's "Family files wrongful death lawsuit against city of Rowlett, Dallas, police detectives
# and DART in drowning of ..." went out. Both tell one news conference: the family's federal lawsuit over the teen's April
# drowning (FOX 4's first sentence has the mother speaking "after filing a federal lawsuit"). The headlines share only the
# city and the drowning, under same_story's bar, and no other matcher reads a lawsuit. A family's lawsuit over a death, told
# again within two days, is one story: a lawsuit on both sides (the new account's first sentences may tell it), a death in
# both headlines, the same kind of death where both say, and the same person named in full or the same city. A ruling, a
# settlement, a trial or a charge in the case on one side only is news of its own
SAME_LAWSUIT_HOURS = 48
_LAWSUIT_RE = re.compile(r"\b(?:law\s?suits?|sues|sued|suing|wrongful[- ]death|(?:civil|federal|class[- ]action)\s+suits?|"
                         r"file[sd]?\s+(?:a\s+)?suit)\b", re.I)
_LAWSUIT_DEATH_RE = re.compile(r"\b(?:deaths?|died|dies|dead|killed|killing|drown\w*|fatal\w*|slain|homicides?)\b", re.I)
_LAWSUIT_KINDS = (("drowning", re.compile(r"\b(?:drown\w*|found\s+dead\s+in\s+(?:a\s+|the\s+)?(?:lake|river|creek|pond|pool))\b",
                                          re.I)),
                  ("custody", re.compile(r"\b(?:in[- ]custody|jails?|inmates?|detention)\b", re.I)),
                  *_ANNIVERSARY_KINDS)
_LAWSUIT_FOLLOWUP_RE = re.compile(r"\b(?:settle\w*|dismiss\w*|rul(?:es|ed|ing)|judge|jury|jurors?|verdict|trial|appeal\w*|"
                                  r"awarded|charged|indicted|arrested)\b", re.I)


def _lawsuit_kinds(text: str) -> set[str]:
    return {k for k, rx in _LAWSUIT_KINDS if rx.search(text or "")}


def same_lawsuit_news(title: str, summary: str, posted_title: str, posted_lead: str = "") -> bool:
    """One family's lawsuit over one death, told again (render 1465): a lawsuit in the posted headline (or its kept lead) and
    in the new headline (or its first sentences), a death in both headlines, the same kind of death where both say, no city
    apart, and the same person named in full, or the same city and the same kind of death. A ruling, a settlement, a trial or
    a charge on one side only is news of its own."""
    t, p, lead = title or "", posted_title or "", (summary or "")[:400]
    if not ((_LAWSUIT_RE.search(p) or _LAWSUIT_RE.search(posted_lead or "")) and _LAWSUIT_DEATH_RE.search(p)):
        return False
    if not ((_LAWSUIT_RE.search(t) or _LAWSUIT_RE.search(lead)) and _LAWSUIT_DEATH_RE.search(t)):
        return False
    if bool(_LAWSUIT_FOLLOWUP_RE.search(t)) != bool(_LAWSUIT_FOLLOWUP_RE.search(p)):
        return False                          # the case's ruling, settlement or charge is news of its own
    kt, kp = _lawsuit_kinds(t) or _lawsuit_kinds(lead), _lawsuit_kinds(p) or _lawsuit_kinds(posted_lead)
    if kt and kp and not kt & kp:
        return False                          # a drowning's lawsuit, a crash's lawsuit: two cases
    ct, cp = _headline_cities(t) or _headline_cities(lead), _headline_cities(p) or _headline_cities(posted_lead or "")
    if ct and cp and not ct & cp:
        return False
    if full_names(f"{t} {lead}") & full_names(f"{p} {posted_lead or ''}"):
        return True
    return bool(ct & cp and kt & kp)


# Dec 30, render 1466: KENS 5's "Semi-truck hauling Pepsi overturns on I-30 near downtown Dallas" (11:11 am) waited behind the
# day's DFW/Texas share, one quiet evening (a gap fill, then the traffic cap's deferral) from going out the next morning, three
# hours after FOX 4's "18-wheeler hauling Pepsi strikes bridge on I-30 in downtown Dallas, injuring driver and slowing traffic"
# went out at 8:31: one wreck, but the headlines share no multi-word name (same_incident), no death (same_fatal_incident) and
# too few words for same_story ("semi-truck ... overturns" against "18-wheeler ... strikes bridge"). Two crash headlines that
# name the same highway, no two cities, and the same load or the same company's truck are one wreck within two days. A
# death, an arrest or a charge, a name, a cause or the road's reopening on the newer side only is news of its own
SAME_WRECK_HOURS = 48
_WRECK_RE = re.compile(r"\b(?:crash(?:es|ed)?|wreck(?:s|ed)?|collision|collides?|head-on|roll(?:s|ed)? over|rollover|"
                       r"overturn(?:s|ed)?|flip(?:s|ped)?|jackknif(?:es|ed)|pile-?up)\b", re.I)
_INTERSTATE_RE = re.compile(r"\b(?:I-\s?|IH[- ]?|Interstate\s+)(\d{1,3})([EW])?\b")
_HIGHWAY_RE = re.compile(r"\b(?:(?:U\.?S\.?|State|Texas)\s+)?(?:Highway|Hwy\.?)\s*(\d{1,3})\b|\b(?:US|U\.S\.|SH|TX)[- ]?(\d{1,3})\b")
_LOOP_RE = re.compile(r"\b(Loop|Spur|FM)[- ]?(\d{2,4})\b")
_ROAD_NAMES = {"lbj freeway": "i-635", "stemmons freeway": "i-35e", "tom landry freeway": "i-30", "central expressway": "hwy-75",
               "dallas north tollway": "dnt", "george bush turnpike": "pgbt", "bush turnpike": "pgbt",
               "chisholm trail parkway": "ctp", "airport freeway": "hwy-183"}
_LOAD_RE = re.compile(r"\b(?:hauling|carrying|loaded with|full of|filled with|transporting|packed with)\s+(?:an?\s+|the\s+|some\s+)?"
                      r"(?:[\d,]+\s+(?:pounds|lbs\.?|tons|gallons)\s+of\s+)?([A-Za-z][\w'’&-]+)", re.I)
_WRECK_VEHICLE_WORDS = frozenset({"semi", "semis", "semi-truck", "semi-trucks", "semi-trailer", "18-wheeler", "18-wheelers",
                                  "tractor-trailer", "tractor-trailers", "big-rig", "rig", "truck", "trucks", "tanker", "pickup",
                                  "suv", "car", "cars", "vehicle", "vehicles", "driver", "drivers", "crash", "wreck"})
_WRECK_FACTS = (("death", re.compile(r"\b(?:killed|kills|dead|dies|died|death|deadly|fatal(?:ly)?)\b", re.I)),
                ("charge", re.compile(r"\b(?:arrest(?:s|ed)?|charged|charges|DWI|DUI|intoxicat\w*|indicted)\b", re.I)),
                ("name", re.compile(r"\b(?:identif(?:y|ies|ied)|named)\b", re.I)),
                ("cause", re.compile(r"\b(?:cause[sd]?|blamed?)\b", re.I)),
                ("reopen", re.compile(r"\b(?:reopen(?:s|ed|ing)?|lanes? (?:back )?open|cleared)\b", re.I)))


def road_names(text: str) -> set[str]:
    """The highways a headline names, one key a road however it is written: "I-30", "IH 30" and "Interstate 30" are "i-30";
    "US 287", "Highway 287" and "Hwy. 287" are "hwy-287"; "Loop 820" is "loop-820" (render 1466)."""
    text = text or ""
    out = {f"i-{m.group(1)}{(m.group(2) or '').lower()}" for m in _INTERSTATE_RE.finditer(text)}
    out |= {f"hwy-{m.group(1) or m.group(2)}" for m in _HIGHWAY_RE.finditer(text)}
    out |= {f"{m.group(1).lower()}-{m.group(2)}" for m in _LOOP_RE.finditer(text)}
    low = text.lower()
    return out | {key for name, key in _ROAD_NAMES.items() if name in low}


def _same_road(a: set[str], b: set[str]) -> bool:
    """One highway in both: "i-35" is either of "i-35e" and "i-35w", which are two roads."""
    if a & b:
        return True
    return any(x != y and x.startswith("i-") and y.startswith("i-") and x.rstrip("ew") == y.rstrip("ew")
               and (x[-1].isdigit() or y[-1].isdigit()) for x in a for y in b)


def _wreck_marks(text: str) -> set[str]:
    """What tells one wreck from another on the same road: the load ("hauling Pepsi") and the names that are no place, no
    road and no kind of vehicle ("Amazon", "Pepsi")."""
    loads = {m.group(1).lower() for m in _LOAD_RE.finditer(text or "")}
    names = {t for t in _brand_tokens(text) if not re.search(r"\d", t) and t not in _WRECK_VEHICLE_WORDS
             and t not in ("interstate", "highway", "hwy", "loop", "spur", "freeway", "tollway", "expressway", "turnpike",
                           "parkway", "txdot", "police", "officials", "downtown", "north", "south", "east", "west",
                           "northbound", "southbound", "eastbound", "westbound")}
    return {w for w in loads | names if w not in _WRECK_VEHICLE_WORDS and len(w) > 2}


def same_wreck(title: str, summary: str, posted_title: str, posted_lead: str = "") -> bool:
    """One wreck told twice (render 1466): a crash in both headlines, the same highway (the first sentence may name it), no
    two cities, and the same load or company's name in both; a death, a charge, a name, a cause or the reopening on the newer
    side only is news of its own."""
    t, p = title or "", posted_title or ""
    if not ((_WRECK_RE.search(t) or vehicle_strike(t)) and (_WRECK_RE.search(p) or vehicle_strike(p))):
        return False
    first = re.split(r"(?<=[.!?])\s+(?=[\"“A-Z])", (summary or "").strip(), maxsplit=1)[0]
    posted_first = re.split(r"(?<=[.!?])\s+(?=[\"“A-Z])", (posted_lead or "").strip(), maxsplit=1)[0]
    if not _same_road(road_names(t) or road_names(first), road_names(p) or road_names(posted_first)):
        return False
    ct, cp = _headline_cities(t), _headline_cities(p)
    if ct and cp and not ct & cp:
        return False
    if any(rx.search(t) and not rx.search(p) for _, rx in _WRECK_FACTS):
        return False
    mt, mp = _wreck_marks(t) | _wreck_marks(first), _wreck_marks(p) | _wreck_marks(posted_first)
    if mt & mp:
        return True
    # a load one side names that the other's headline carries ("Cattle truck rolls over on I-20" / "hauling cattle")
    loads_t = {m.group(1).lower() for m in _LOAD_RE.finditer(f"{t} {first}")}
    loads_p = {m.group(1).lower() for m in _LOAD_RE.finditer(f"{p} {posted_first}")}
    return (any(re.search(rf"\b{re.escape(w)}\b", p, re.I) for w in loads_t - _WRECK_VEHICLE_WORDS)
            or any(re.search(rf"\b{re.escape(w)}\b", t, re.I) for w in loads_p - _WRECK_VEHICLE_WORDS))


_PERSONNEL_RE = re.compile(r"\b(?:fires|fired|firing|relieved of|dismiss(?:es|ed|al)?|part(?:s|ed)? ways|parting ways|"
                           r"change in leadership|leadership change|coaching change|out as|ousts?|ousted|let go|"
                           r"resign(?:s|ed|ation)?|steps? down|stepping down)\b", re.I)
_GUNFIRE_RE = re.compile(r"\b(?:shots? (?:were |was |being )?fired|fired (?:shots?|rounds?|at|into|upon|on|a gun|a weapon)|"
                         r"gunfire|opened fire|fire[sd]? (?:upon|on) )", re.I)
_PERSONNEL_ROLE_RE = re.compile(r"\b(?:coach|coordinator|manager|president|chief|director|ceo|superintendent|chancellor|principal|commissioner|"
                                r"chair(?:man|woman)?|pastor|executive|officer|athletic director|ad|gm|head coach|staff|employee)\b", re.I)
_HIRE_RE = re.compile(r"\b(?:names?|named|hires?|hired|tabs?|promotes?|promoted|picks?|selects?|introduces?|interim|replacement|successor)\b", re.I)
_FULL_NAME_RE = re.compile(r"\b([A-Z][a-z]+(?:\s[A-Z][a-z]+){1,2})\b")


# Dec 6, render 578: NBC 5's "Texas Rangers announce 2027 promotional schedule, including 4 all-fan giveaways" was drafted five
# days after CultureMap's "Texas Rangers' 2027 bobbleheads include Willie Nelson and Post Malone" went out: a team announces its
# season's giveaways once, whoever writes it up and whichever item they lead with, so a later write-up is a repeat for weeks
_SEASON_PROMO_RE = re.compile(r"\b(?:promotional (?:schedule|calendar|dates|nights?|giveaways?|lineup)|promotions? (?:schedule|calendar|lineup)|"
                              r"(?:all-fan|fan|stadium|ballpark) giveaways?|giveaway (?:schedule|dates|calendar|nights?|lineup)|"
                              r"bobbleheads?|theme nights?|20\d\d (?:home )?promotions)\b", re.I)
_SEASON_RE = re.compile(r"\b(20\d\d)\b")
SEASON_PROMO_REPEAT_HOURS = 30 * 24


def same_season_promotions(title: str, posted_title: str) -> bool:
    """Two headlines about the same local team's giveaways or promotional schedule for the same season."""
    def key(text: str):
        if not _SEASON_PROMO_RE.search(text or ""):
            return None
        teams = {m.group(0).lower() for m in _LOCAL_TEAMS_RE.finditer(text or "")}
        seasons = set(_SEASON_RE.findall(text or ""))
        return (teams, seasons) if teams and seasons else None
    a, b = key(title), key(posted_title)
    return bool(a and b and a[0] & b[0] and a[1] & b[1])


def same_personnel_news(title: str, summary: str, posted_title: str) -> bool:
    """'TCU Football Announces Change in Leadership' after 'TCU fires Sonny Dykes ...' is the same firing in the school's
    own words (Nov 22): when a post in the last two days reported a person's firing or resignation, a story whose title or
    lead reports a departure and names that person is the same news. A hire ('TCU names X interim coach') is new news."""
    posted = _GUNFIRE_RE.sub(" ", posted_title or "")
    if not _PERSONNEL_RE.search(posted):
        return False
    if _HIRE_RE.search(title or "") and not _HIRE_RE.search(posted_title or ""):
        return False
    text = _GUNFIRE_RE.sub(" ", f"{title or ''} {(summary or '')[:500]}")
    if not _PERSONNEL_RE.search(text) or not (_PERSONNEL_ROLE_RE.search(text) or _PERSONNEL_ROLE_RE.search(posted)):
        return False                     # Nov 22: "catches fire in Fort Worth" was read as the firing of a "Fort Worth"
    from .images.subject import _is_place, looks_like_person
    names = [n for n in _FULL_NAME_RE.findall(posted) if looks_like_person(n) and not _is_place(n)]
    return any(n in text for n in names)


# Dec 3, render 485: CultureMap's "Fort Worth Mayor Mattie Parker will not run for another term in office" was drafted four hours
# after "Fort Worth Mayor Mattie Parker won't seek reelection in 2027" went out: an office-holder's decision not to run again is
# one piece of news, however each outlet words it
# Dec 4, render 508: WFAA's "Mayor Mattie Parker reflects on Fort Worth milestones as she prepares to leave office" ("her
# decision not to seek re-election in 2027") came a day after "Fort Worth Mayor Mattie Parker won't seek reelection in 2027"
# went out: "a decision not to seek", "plans not to run" say it too
_NOT_RUNNING_RE = re.compile(
    r"\b(?:won['’]?t|will not|wouldn['’]?t|isn['’]?t|is not|not|declines? to|declined to|decided not to|chooses? not to|"
    r"chose not to|opts? not to|opted not to)\s+(?:to\s+)?(?:be\s+)?(?:seek(?:ing)?|run(?:ning)?)\s+(?:for\s+)?"
    r"(?:re-?election|another term|(?:a )?(?:second|third|fourth|fifth|new|full) term|again)\b", re.I)
_OFFICE_RE = re.compile(r"\b((?:[A-Z][a-z]+\s){1,2})((?i:mayor|county judge|sheriff|superintendent|district attorney|"
                        r"commissioner|council ?member|councilman|councilwoman|state senator|state representative|"
                        r"congress(?:man|woman)))\b")


def _office_keys(text: str) -> set[tuple[str, str]]:
    """("fort worth", "mayor") for "Fort Worth Mayor", ("tarrant", "county judge") for "Tarrant County Judge"."""
    return {(place.strip().lower(), office.lower()) for place, office in _OFFICE_RE.findall(text or "")}


def same_reelection_news(title: str, summary: str, posted_title: str) -> bool:
    """A post said an office-holder will not run again: a story whose title or lead says the same of that person (by name)
    or of that office ("Fort Worth Mayor announces she will not run for re-election") is that news again."""
    if not _NOT_RUNNING_RE.search(posted_title or ""):
        return False
    text = f"{title or ''} {(summary or '')[:500]}"
    if not _NOT_RUNNING_RE.search(text):
        return False
    from .images.subject import _is_place, looks_like_person
    names = [n for n in _FULL_NAME_RE.findall(posted_title or "") if looks_like_person(n) and not _is_place(n)]
    return any(n in text for n in names) or bool(_office_keys(posted_title) & _office_keys(text))


# Dec 6, render 590: CBS News Texas's "Fort Worth Mayor Mattie Parker not seeking reelection, looks forward to family life after
# third term ends: 'It's just time'" (an interview about her reasons, the one the page had shared as a video at 10:51) was drafted
# for 12:55 that Sunday, 76 hours after "Fort Worth Mayor Mattie Parker won't seek reelection in 2027" went out (Thursday, 8:26),
# past the 48- and 72-hour repeat windows. A decision not to run again is told once a term: a later headline that says it again
# of the same person or office is that news, for weeks. A headline that only names the race ("As Parker plans departure,
# candidates emerge for Fort Worth mayoral election") is news of its own
REELECTION_REPEAT_HOURS = 30 * 24


def same_reelection_headline(title: str, posted_title: str) -> bool:
    """The headline itself says again that an office-holder a post already told about will not run again."""
    return bool(_NOT_RUNNING_RE.search(title or "")) and same_reelection_news(title, "", posted_title)


# Dec 27, render 1371: NBC 5's "Brad Sham in elite company, calls 1,000th Dallas Cowboys game" (its lead the Dallas Morning
# News's preview: he "will call his 1,000th NFL game Sunday") was drafted as that game was ending, five days after WFAA
# Sports' "The voice behind it: Brad Sham's 1,000-game journey" went out on Dec 22, and every repeat check looked back two
# days. A person's milestone is one piece of news, told in the days before it and on the day: the same person and the same
# number (an ordinal of 100 or more, or a count of games, wins and the like) is a repeat for two weeks
_MILESTONE_RE = re.compile(r"\b(\d{1,2},\d{3}|\d{3,4})(?:st\b|nd\b|rd\b|th\b|-(?:game|win|goal|point|hit|start|appearance|"
                           r"broadcast|call|yard|strikeout|save|homer|touchdown)s?\b| (?:career |nfl |nba |nhl |mlb |"
                           r"regular-season |straight |consecutive )?(?:games|wins|victories|goals|points|hits|starts|"
                           r"appearances|broadcasts|strikeouts|saves|home runs|touchdowns|yards)\b)", re.I)
MILESTONE_REPEAT_HOURS = 14 * 24


def _milestones(text: str) -> set[int]:
    """The milestone numbers a headline counts: "1,000th", "1,000-game", "500 career wins" (100 and up, never a year)."""
    out = set()
    for m in _MILESTONE_RE.finditer(text or ""):
        n = int(m.group(1).replace(",", ""))
        if n >= 100 and not ("," not in m.group(1) and 1900 <= n <= 2099):
            out.add(n)
    return out


def same_milestone(title: str, summary: str, posted_title: str) -> bool:
    """The same person's same milestone told again (render 1371): both headlines count the same milestone number, and a
    person the posted headline names in full is named in full in the new headline or its lead."""
    if not _milestones(title) & _milestones(posted_title):
        return False
    posted = full_names(posted_title)
    return bool(posted and posted & full_names(f"{title or ''}. {(summary or '')[:300]}"))


# Dec 3, render 487: NBC 5's "H-E-B confirms expansion plans include North Arlington" went out at 1:20 pm while FOX 4's "H-E-B
# to open its first store in Arlington" waited to be tried again: one business's new store in one city is one piece of news,
# however each outlet words it
_STORE_NEWS_RE = re.compile(r"\b(?:to open|opens?|opening|will open|plans? (?:to open|a|an|its|new)|coming to|"
                            r"expan(?:d|ds|ded|ding|sion|sions)|new (?:store|location|restaurant|shop|branch|plant|campus|"
                            r"headquarters|hq)|first (?:store|location|restaurant|shop|branch))\b", re.I)
_STORE_WORDS = {"store", "stores", "location", "locations", "expansion", "expansions", "plans", "plan", "new", "first", "open",
                "opens", "opening", "grocery", "grocer", "restaurant", "coming", "confirms", "confirmed", "announces", "announced",
                "will", "north", "south", "east", "west", "downtown", "include", "includes"}
_BROAD_PLACES = {"texas", "north texas", "dfw", "dallas-fort worth", "metroplex", "the metroplex", "u.s.", "america", "united states"}


# Dec 25, render 1264: FOX 4's "Fort Worth shooting on Christmas Eve leaves man dead" was dropped as the story of "Irving police
# fatally shoot man with a knife during mental health call on Christmas Eve, department says", posted at 7:16: the two-cities
# check read "Eve" as a name both headlines carry, so Fort Worth and Irving were one place's news. A holiday is a date: no
# business and no proper word two headlines share ("New Year's Eve" gave "year" and "eve", "Memorial Day" "memorial" and "day")
_HOLIDAY_RE = re.compile(
    r"\b(?:Christmas(?:\s+(?:Eve|Day))?|New\s+Year['’]?s(?:\s+(?:Eve|Day))?|Thanksgiving(?:\s+Day)?|Easter(?:\s+Sunday)?|"
    r"Fourth\s+of\s+July|Independence\s+Day|Memorial\s+Day|Labor\s+Day|Veterans['’]?\s+Day|Juneteenth|Halloween|"
    r"Valentine['’]?s\s+Day|Mother['’]?s\s+Day|Father['’]?s\s+Day|Black\s+Friday|Cyber\s+Monday|Small\s+Business\s+Saturday|"
    r"Giving\s+Tuesday|(?:Martin\s+Luther\s+King(?:\s+Jr\.?)?|MLK)\s+Day|Presidents['’]?\s+Day|Columbus\s+Day|"
    r"Indigenous\s+Peoples['’]?\s+Day|Cinco\s+de\s+Mayo)(?![\w'’])", re.I)


def _brand_tokens(title: str) -> set[str]:
    """The capitalised words of a headline that are neither places nor headline verbs: the business it names ("h-e-b")."""
    from .images.subject import HEADLINE_VERBS, PLACES, STOP, _is_place
    text = _HOLIDAY_RE.sub(" ", title or "")                # "Christmas Eve" is a date, not a name (render 1264)
    for place in sorted(PLACES, key=len, reverse=True):  # "Fort Worth", "North Richland Hills": a place, not a business
        text = re.sub(r"(?<![\w])" + re.escape(place) + r"(?![\w])", " ", text, flags=re.I)
    out = set()
    for tok in re.findall(r"[A-Z][\w&'’.-]*", text):
        low = re.sub(r"['’]s$", "", tok.lower().strip(".'’"))
        if len(low) < 2 or low in STOP or low in HEADLINE_VERBS or low in _STORE_WORDS or _is_place(low):
            continue
        out.add(low)
    return out


def _title_places(title: str) -> set[str]:
    from .images.subject import PLACES
    low = f" {(title or '').lower()} "
    return {p for p in PLACES if p not in _BROAD_PLACES and re.search(r"(?<![\w])" + re.escape(p) + r"(?![\w])", low)}


def same_store_news(title: str, summary: str, posted_title: str) -> bool:
    """Two headlines about a business opening or expanding, naming the same business and the same city. The business is
    the subject, named before the opening word ("H-E-B to open ..."), so a singer "coming to the American Airlines
    Center" never matches a "Cultural Center" that hosts an open studio."""
    m, n = _STORE_NEWS_RE.search(title or ""), _STORE_NEWS_RE.search(posted_title or "")
    if not (m and n):
        return False
    return (bool(_brand_tokens(title[:m.start()]) & _brand_tokens(posted_title[:n.start()]))
            and bool(_title_places(title) & _title_places(posted_title)))


# Dec 29, render 1425: FOX 4's YouTube "A Burleson woman is stranded in Havana after a U.S. strike." was scheduled for 1:06
# pm, and FOX 4's own article on her, "North Texas woman stuck in Cuba after FAA halts flights following U.S. strike", waited
# for a picture retry with nothing to hold it back: the two headlines share only "woman", "U.S." and "strike". A traveler
# stranded in the same foreign country (a city there is its country: Havana is Cuba), the same kind of person (a woman, a
# couple, a family, students), from home places that agree (Burleson is in North Texas; two different cities are two
# people), is one story told again. Home from Cuba, or North Texans reacting to the strike, is no one stranded
_STRANDED_RE = re.compile(r"\b(?:stranded|stuck|trapped|marooned|unable to (?:leave|get home|return home|fly home|get out)|"
                          r"can'?t (?:leave|get home|fly home|get out)|cannot (?:leave|get home|fly home)|"
                          r"(?:waiting|scrambling|struggling|trying) to (?:get|fly|come) (?:back )?home)\b", re.I)
_STRANDED_KINDS = {
    "woman": r"woman|women|mother|mom|grandmother|grandma|wife|daughter|girl|sister|aunt",
    "man": r"man|men|father|dad|grandfather|grandpa|husband|son|boy|brother|uncle",
    "couple": r"couple|newlyweds|honeymooners",
    "family": r"family|families",
    "group": r"students|group|church group|team|choir|band|travelers|travellers|tourists|passengers|missionaries|vacationers",
}
_STRANDED_KIND_RES = {k: re.compile(rf"\b(?:{v})\b", re.I) for k, v in _STRANDED_KINDS.items()}
# a city abroad is its country, for the places travelers are stranded
_STRANDED_CITY_COUNTRY = {
    "havana": "cuba", "varadero": "cuba", "cancun": "mexico", "cancún": "mexico", "mexico city": "mexico", "tijuana": "mexico",
    "cabo san lucas": "mexico", "cabo": "mexico", "puerto vallarta": "mexico", "guadalajara": "mexico", "monterrey": "mexico",
    "caracas": "venezuela", "port-au-prince": "haiti", "montego bay": "jamaica", "punta cana": "dominican republic",
    "santo domingo": "dominican republic", "tel aviv": "israel", "jerusalem": "israel", "beirut": "lebanon", "cairo": "egypt",
    "dubai": "united arab emirates", "abu dhabi": "united arab emirates", "doha": "qatar", "london": "united kingdom",
    "paris": "france", "rome": "italy", "madrid": "spain", "lisbon": "portugal", "tokyo": "japan", "seoul": "south korea",
    "bangkok": "thailand", "bali": "indonesia", "manila": "philippines", "lima": "peru", "cusco": "peru", "bogota": "colombia",
    "medellin": "colombia", "cartagena": "colombia", "kyiv": "ukraine", "moscow": "russia", "istanbul": "turkey",
}
# the image-search country list leaves some out on purpose (China, Mexico, Cuba); a first name is no country
_STRANDED_EXTRA_COUNTRIES = ("cuba", "mexico", "china", "japan", "haiti", "jamaica", "dominican republic", "venezuela", "israel",
                             "lebanon", "puerto rico", "bahamas", "aruba", "united kingdom", "england", "scotland", "ireland",
                             "peru", "colombia", "ecuador", "brazil", "argentina", "ukraine", "russia", "egypt", "morocco",
                             "thailand", "vietnam", "philippines", "indonesia", "india", "nepal", "united arab emirates", "qatar",
                             "turkey", "greece", "italy", "spain", "portugal", "france", "germany", "canada", "costa rica",
                             "honduras", "guatemala", "el salvador", "nicaragua", "panama", "belize", "iceland", "new zealand",
                             "australia")
_NOT_A_STRANDED_COUNTRY = frozenset({"chad", "jordan", "georgia"})
_STRANDED_ABROAD_RE: re.Pattern | None = None


def _stranded_abroad(text: str) -> set[str]:
    """The foreign countries a headline names, a city abroad folded into its country ("Havana" -> "cuba")."""
    global _STRANDED_ABROAD_RE
    if _STRANDED_ABROAD_RE is None:
        from .images.providers import _COUNTRIES
        names = (set(_COUNTRIES) | set(_STRANDED_EXTRA_COUNTRIES) | set(_STRANDED_CITY_COUNTRY)) - _NOT_A_STRANDED_COUNTRY
        _STRANDED_ABROAD_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
                                         + r")(?![a-z])")
    return {_STRANDED_CITY_COUNTRY.get(m, m) for m in _STRANDED_ABROAD_RE.findall((text or "").lower())}


def _stranded_homes(title: str) -> set[str]:
    """The DFW cities a headline names as home; a region or a county ("North Texas", "Tarrant County") holds them all."""
    low = re.sub(r"\b(?:north|northeast|northwest|east|west|south|central) texas\b|\bdallas[-\u2013/ ]fort worth\b|\bdfw\b|"
                 r"\bmetroplex\b|\b[a-z]+ county\b", " ", (title or "").lower())
    return {p for p in _TARRANT_PLACES + _NON_TARRANT_PLACES if re.search(rf"(?<![a-z]){re.escape(p)}(?![a-z])", low)}


def same_stranded_traveler(title: str, summary: str, posted_title: str) -> bool:
    """Two headlines about a traveler stranded abroad: the same country, the same kind of person, home places that agree."""
    if not (_STRANDED_RE.search(title or "") and _STRANDED_RE.search(posted_title or "")):
        return False
    full = f"{title} {summary or ''}"
    kinds = {k for k, rx in _STRANDED_KIND_RES.items() if rx.search(title or "")} or \
        {k for k, rx in _STRANDED_KIND_RES.items() if rx.search(full)}
    if not kinds & {k for k, rx in _STRANDED_KIND_RES.items() if rx.search(posted_title or "")}:
        return False
    if not (_stranded_abroad(title) or _stranded_abroad(full)) & _stranded_abroad(posted_title):
        return False
    homes, posted_homes = _stranded_homes(title), _stranded_homes(posted_title)
    return not (homes and posted_homes and not homes & posted_homes)


# Dec 16, morning check-in: CBS Texas's YouTube "First burn unit opens in Tarrant County" (Texas Health Harris Methodist
# Hospital, in its description) was scheduled for 8:34 am, fourteen hours after the Fort Worth Report's "Texas Health expands
# capacity for burn care with opening of dedicated unit" went out, and was pulled back to a draft: the two share "burn",
# "unit" and an opening, a word under same_story's four, and the video's headline names no business for same_store_news. A
# new unit, center, clinic or branch opening, told twice with the same kind of place for the same specialty, is one story
_FACILITY_OPENING_RE = re.compile(r"\b(?:opens?|opened|opening|to open|will open|debuts?|debuted)\b", re.I)
_FACILITY_NOUNS = ("unit", "units", "center", "centers", "centre", "clinic", "clinics", "ward", "wing", "library", "branch",
                   "museum", "shelter", "lab", "laboratory", "terminal", "trauma center", "emergency room", "er", "pool",
                   "playground", "skate park", "dog park", "rec center", "recreation center", "fire station", "police station")
_FACILITY_NOUN_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(n) for n in _FACILITY_NOUNS), key=len, reverse=True)) + r")\b",
                               re.I)
_GENERIC_FACILITY_WORDS = frozenset({
    "new", "first", "dedicated", "largest", "biggest", "newest", "only", "second", "third", "its", "the", "a", "an", "their",
    "his", "her", "our", "this", "that", "city", "county", "local", "area", "regional", "state", "public", "main", "free",
    "temporary", "permanent", "mobile", "pop-up", "popup", "expanded", "renovated", "modern", "own", "full", "additional",
    "another", "two", "three", "one", "north", "south", "east", "west", "northeast", "northwest", "southeast", "southwest",
    "downtown", "opens", "open", "opening", "will", "to", "of", "in", "at", "for", "with", "and", "or", "care"})


def _facility_kinds(title: str) -> dict[str, set[str]]:
    """{facility noun: the specialty words just before it} for every facility named in a headline: "First burn unit
    opens" -> {"unit": {"burn"}}; "urgent care clinic" -> {"clinic": {"urgent"}}."""
    out: dict[str, set[str]] = {}
    for m in _FACILITY_NOUN_RE.finditer(title or ""):
        noun = _stem(m.group(1).lower())
        before = re.findall(r"[A-Za-z][A-Za-z'-]*", (title or "")[:m.start()])[-2:]
        out.setdefault(noun, set()).update(_stem(w.lower()) for w in before if w.lower() not in _GENERIC_FACILITY_WORDS)
    return out


# the place an opening is "in" or "at" ("in Keller", "in Prosper"): a county, a region, an institution named for the state
# or a date is no place that tells two openings apart
_OPENING_PLACE_RE = re.compile(r"\b(?:in|at)\s+([A-Z][A-Za-z'’.-]+(?:\s+[A-Z][A-Za-z'’.-]+){0,2})")
_NOT_AN_OPENING_PLACE_RE = re.compile(r"\b(?:county|counties|north texas|dfw|metroplex|tarrant|texas|january|february|march|april|"
                                      r"may|june|july|august|september|october|november|december|jan|feb|aug|sept?|oct|nov|"
                                      r"dec|monday|tuesday|wednesday|thursday|friday|saturday|sunday|spring|summer|fall|"
                                      r"winter|time)\b", re.I)


def _opening_places(title: str) -> set[str]:
    return {m.group(1).lower() for m in _OPENING_PLACE_RE.finditer(title or "")
            if not _NOT_AN_OPENING_PLACE_RE.search(m.group(1))}


def same_new_facility(title: str, posted_title: str) -> bool:
    """Two headlines about the opening of the same kind of place for the same specialty (a burn unit, a dog park, an urgent
    care clinic): an opening word in both, the same facility noun in both, and a specialty word before it in one headline
    that the other headline also has. Two cities, or two places it opens "in", named apart are two openings."""
    if not (_FACILITY_OPENING_RE.search(title or "") and _FACILITY_OPENING_RE.search(posted_title or "")):
        return False
    pa, pb = _opening_places(title), _opening_places(posted_title)
    if pa and pb and not (pa & pb):
        return False
    ka, kb = _facility_kinds(title), _facility_kinds(posted_title)
    words_a = {_stem(w) for w in re.findall(r"[a-z][a-z'-]*", (title or "").lower())}
    words_b = {_stem(w) for w in re.findall(r"[a-z][a-z'-]*", (posted_title or "").lower())}
    for noun in set(ka) & set(kb):
        if (ka[noun] & words_b) or (kb[noun] & words_a):
            return not two_cities(title, posted_title)
    return False


# Nov 27, render 309: WFAA's "Jerry Jones says he still believes in Brian Schottenheimer despite mounting meltdowns by Cowboys"
# was drafted six hours after ESPN's "Cowboys' Jones backing Schottenheimer despite 'damning setbacks'" went out: an owner's vote
# of confidence in his coach is one piece of news, whoever reports it and however they word the backing
_CONFIDENCE_RE = re.compile(r"\b(?:backs|backing|backed|believes? in|still believes|supports?|supporting|stands? by|standing by|"
                            r"sticks? with|sticking with|confidence in|vote of confidence|committed to|commits to|"
                            r"not (?:firing|going to fire|making a change)|job (?:is )?safe|right (?:coach|man|guy|person) for|"
                            # Dec 3, render 478: CBS Sports' "Cowboys' Jerry Jones says Brian Schottenheimer will finish season,
                            # won't guarantee 2027 return" is the same backing as ESPN's "Jones commits to Schottenheimer for rest
                            # of season, not beyond" the next morning
                            r"will (?:finish|coach (?:out|through)) (?:the |this )?season|finish(?:es)? (?:out )?(?:the |this )?season|"
                            r"(?:for|through) (?:the )?rest of (?:the |this )?season|(?:won'?t|will not|wouldn'?t|not) guarantee)\b", re.I)
_CAP_WORD_RE = re.compile(r"\b([A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?)\b")
_NOT_SURNAMES = {"cowboys", "rangers", "mavericks", "mavs", "stars", "texans", "frogs", "horned", "longhorns", "aggies", "texas",
                 "dallas", "fort", "worth", "arlington", "says", "said", "still", "despite", "after", "amid", "with", "backing",
                 "backs", "believes", "supports", "stands", "sticks", "coach", "owner", "head", "general", "manager", "jerry's"}


def same_vote_of_confidence(title: str, summary: str, posted_title: str) -> bool:
    """A post in the last two days said someone backs someone (an owner his coach); a story that says the same about the
    same two people is the same news."""
    if not _CONFIDENCE_RE.search(posted_title or "") or not _CONFIDENCE_RE.search(f"{title or ''} {(summary or '')[:300]}"):
        return False

    def names(text: str) -> set[str]:
        return {w.lower().removesuffix("'s") for w in _CAP_WORD_RE.findall(text or "") if len(w) >= 4} - _NOT_SURNAMES
    return len(names(title) & names(posted_title)) >= 2


# a headline that says the coach is out: never the backing it ends ("not firing" is the backing, so only the deed counts)
_COACH_OUT_RE = re.compile(r"\b(?:fires|fired|dismiss(?:es|ed)|part(?:s|ed)? ways|relieved of|out as|resign(?:s|ed)|steps? down|"
                           r"stepped down|ousts?|ousted|interim (?:head )?coach)\b", re.I)


def same_backing(title: str, posted_title: str) -> bool:
    """Dec 8, render 675: NBC 5's "Jerry Jones insists that Brian Schottenheimer will finish the season for the fading Cowboys"
    came six days after "Cowboys' Jerry Jones says Brian Schottenheimer will finish season, won't guarantee 2027 return" went
    out: the same owner saying again, within the week, that the same coach stays is the backing we posted. Headlines only (a
    firing's lead recalls the backing it ends), and never a headline that says the coach is out."""
    if _COACH_OUT_RE.search(title or ""):
        return False
    return same_vote_of_confidence(title, "", posted_title)


# Dec 3, render 478: ESPN's "Cowboys' Jones commits to Schottenheimer for rest of season, not beyond" (lead: "Jones said on 105.3
# The Fan in Dallas on Wednesday morning") was drafted the morning after CBS Sports' "Cowboys' Jerry Jones says Brian
# Schottenheimer will finish season, won't guarantee 2027 return" went out on Wednesday: what the same two people said or did on
# the day of our post (or before it), as the new story's lead dates it, is the news we posted, however the headline words it
_GIVEN_SURNAME_RE = re.compile(r"\b([A-Z][a-z]+)\s+((?:Mc|Mac|O'|D')?[A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b")
_NOT_GIVEN_NAME = frozenset("""the a an and of for at in on by to from with as new north south east west fort worth dallas texas arlington
    tarrant county city state san los las el saint st university college high school police fire department district court
    mayor coach judge governor senator president chief officer sheriff commissioner pastor detective deputy trooper owner general
    head manager cowboys rangers mavericks stars texans horned frogs longhorns aggies nfl nba mlb nhl ncaa espn cbs fox nbc abc
    monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october
    november december christmas thanksgiving again but after before when while this that these those there here watch""".split())


def named_people(text: str) -> set[str]:
    """Surnames of the people a text names in full ("Jerry Jones" gives "jones"; "Dallas Cowboys" names nobody)."""
    out = set()
    for m in _GIVEN_SURNAME_RE.finditer((text or "").replace("’", "'")):
        given, surname = m.group(1), m.group(2)
        if given.lower() in _NOT_GIVEN_NAME or surname.lower() in _NOT_GIVEN_NAME or surname.lower() in TEAM_NICKNAMES \
                or len(surname) < 3:
            continue                       # "Detroit Lions" names a team
        out.add(surname.lower())
    return out


def same_people(title: str, summary: str, posted_title: str) -> bool:
    """Both headlines name the same two people (by the surnames of the people the new story or the posted headline names in
    full). Whether it is the same news is for the caller to settle by the day the new story's lead gives."""
    people = named_people(f"{title or ''} {(summary or '')[:600]}") | named_people(posted_title)

    def words(text: str) -> set[str]:
        return {w.lower().removesuffix("'s") for w in re.findall(r"[A-Za-z][A-Za-z'-]+", (text or "").replace("’", "'"))}
    return len(people & words(title) & words(posted_title)) >= 2


# Dec 22, render 1175: NBC 5's YouTube "Fort Worth woman renews search for justice in brother's 1992 murder" ("Shon Battles hopes
# newly discovered information and advances in forensic technology will help solve her brother's decades-old murder. NBC 5's
# Shannon Miller spoke to her about the cold case.") came two hours after NBC 5's "ChatGPT search gives Fort Worth woman new hope
# in brother's cold case" was scheduled, its lead "Shon Battles says a ChatGPT search revealed a Crime Stoppers report ...". The
# two titles share no subject and no topic phrase, but the outlet's video names in full the person its own article's lead named
_BYLINE_NAME_RE = re.compile(r"\b(?:NBC\s*5|NBC\s*DFW|WFAA|FOX\s*4|CBS(?:\s+News)?(?:\s+Texas)?|KERA|Telemundo(?:\s*\d+)?|KXAS|"
                             r"KDFW|KTVT|KXAN|KVUE|KHOU|KENS)['’]s?\s+(?:own\s+)?(?:(?:reporter|anchor|meteorologist|"
                             r"correspondent)\s+)?[A-Z][a-z]+\s+[A-Z][a-z'’-]+")
_NOT_A_NAME_WORD = frozenset("""crime stoppers cold case unit news channel live breaking first alert weather storm team center health
    medical hospital airport street road avenue lane drive boulevard park lake river creek trail""".split())


def full_names(text: str) -> set[str]:
    """The people a text names in full, given name and surname ("Shon Battles" gives "shon battles"), leaving out a station's
    own reporter ("NBC 5's Shannon Miller spoke to her") and what only looks like a name ("Crime Stoppers", "Garden Lane")."""
    clean = _BYLINE_NAME_RE.sub(" ", text or "").replace("’", "'")
    out = set()
    for m in re.finditer(rf"(?={_GIVEN_SURNAME_RE.pattern})", clean):     # overlapping: "Mayor Mattie Parker" names Mattie Parker
        given, surname = m.group(1).lower(), m.group(2).lower()
        if given in _NOT_GIVEN_NAME or surname in _NOT_GIVEN_NAME or surname in TEAM_NICKNAMES or len(surname) < 3 \
                or given in _NOT_A_NAME_WORD or surname in _NOT_A_NAME_WORD:
            continue
        out.add(f"{given} {surname}")
    return out


# Dec 28, render 1400: CBS Texas's YouTube "Dry cold front moving through North Texas" was drafted nine hours after CBS News
# Texas's "Chilly start to the workweek across North Texas" forecast went out: the station's website feed and its YouTube
# channel go by different names, and the twelve-hour hold on an outlet's second forecast compared them letter for letter. A
# station is one outlet under each of its names ("CBS News Texas" and "CBS Texas", "KERA News" and "KERA", "WFAA Sports" and
# "WFAA"); a network's national desk keeps its own ("CBS Sports" is not CBS News Texas, "NBC News" is not NBC 5 DFW)
_CALL_SIGN_DESK_RE = re.compile(r"^([kw][a-z]{2,3}(?: \d{1,2})?) (?:sports|weather)$")


def outlet_key(name: str) -> str:
    """'CBS News Texas' and 'CBS Texas' -> 'cbs texas'; 'KERA News' -> 'kera'; 'WFAA Sports' -> 'wfaa' (render 1400)."""
    n = " ".join(re.sub(r"\bnews\b", " ", (name or "").replace("-", " ").lower()).split())
    m = _CALL_SIGN_DESK_RE.match(n)
    return m.group(1) if m else n


def same_outlet(a: str, b: str) -> bool:
    """One outlet under its website feed's and its YouTube channel's names (render 1400)."""
    return bool(a and b) and outlet_key(a) == outlet_key(b)


def own_video_of_post(story, info: dict) -> bool:
    """`story` is an outlet's video naming in full a person whom the posted entry `info` (that outlet's own article: its title
    and kept lead) named: the outlet's video of the story we posted (render 1175). Or it names the same official, in full and
    by the same office, on the same subject as the outlet's post, read with the post's kept summary line (render 1213)."""
    if story.source_kind != "video" or not same_outlet(info.get("source") or "", story.source):
        return False
    text = f"{story.title}. {(story.summary or '')[:300]}"
    posted = full_names(f"{info.get('title') or ''}. {info.get('lead') or ''}")
    if posted and full_names(text) & posted:
        return True
    posted_text = f"{info.get('title') or ''}. {info.get('summary') or info.get('lead') or ''}"
    return same_official_subject(text, posted_text, story.source) or same_place_trend(text, posted_text, story.source)


# Dec 23, render 1213: WFAA's YouTube "Dallas Texas News Now: Fort Worth Police Chief Eddie Garcia outlines 2027 crime plan" came
# two hours after its "Fort Worth police chief said work is far from over" ("Despite drops in violent crime, Fort Worth police
# chief Eddie Garcia said there's still work to be done in 2027.") went out at 5:55 pm: a third cut of the one interview, which
# only the day's crime cap held, for the next morning's render to take fresh. It is no longer cut than the post (render 1210's
# rule), the post's headline names nobody (render 1175's) and the headlines share no topic phrase. The outlet's video naming
# the same official in full and by the same office of the same place, on the same subject (two words in common besides the
# name, the place, the office and the outlet: "crime", "2027", one of them other than the beat's own words, which any two of the
# chief's stories share: "violent crime" alone is no subject), within two days, is the story we posted
_BEAT_WORDS = {"crime", "crimes", "criminal", "violent", "violence", "officer", "officers", "arrest", "arrests", "arrested",
               "shooting", "shootings", "shot", "safety", "public", "investigation", "investigators", "case", "cases", "deputy",
               "deputies", "jail", "homicide", "homicides", "murder", "murders", "suspect", "suspects", "patrol", "calls"}
_SUBJECT_STOP = {"there", "here", "still", "done", "despite", "been", "being", "were", "they", "than", "then", "also", "more",
                 "most", "some", "such", "much", "many", "very", "even", "only", "told", "tells", "according", "which", "while",
                 "during", "since", "until", "under", "those", "these", "each", "every", "other", "another", "says", "said",
                 "talks", "talk", "speaks", "spoke", "sits", "down", "outlines", "discusses", "explains", "shares", "watch"}


def _subject_words(text: str) -> set[str]:
    low = (text or "").lower().replace("’", "'")
    words = {w.removesuffix("'s") for w in re.findall(r"[a-z][a-z'-]{3,}|(?<![\d$])(?:19|20)\d\d(?!\d)", low)}
    return words - _GENERIC_PHRASE_WORDS - _LEAD_STOP - _SUBJECT_STOP


def _word_stem(word: str) -> str:
    """A subject word without its plural "s": "drops" is "drop", "crimes" "crime" ("access", "news" stay)."""
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")) else word


# Dec 24, render 1221: WFAA's YouTube "Fort Worth police report a drop in violent crime, the city's chief says there is more to
# do" came the morning after its "Fort Worth police chief said work is far from over" ("Despite drops in violent crime, Fort
# Worth police chief Eddie Garcia said there's still work to be done in 2027.") went out at 5:55 pm, a fourth cut of the one
# interview, drafted for 8:06 am. It names the chief by the department its headline named ("the city's chief") and not by
# name, and says "a drop" where the post said "drops". One of the two naming the official only by the office (the other naming
# nobody else) is the same official, and a word and its plural are one subject word
def same_official_subject(text: str, posted_text: str, outlet: str = "") -> bool:
    """Both texts name the same official by the same office of the same place ("Fort Worth police chief", "the city's chief"
    after "Fort Worth police"), in full ("Eddie Garcia") or, in one of the two, by the office alone, and share two subject
    words besides the name, the place, the office and the outlet's own, one of them other than the beat's words (renders 1213,
    1221)."""
    mine, theirs = _persons(text), _persons(posted_text)
    people = mine & theirs
    offices = _place_offices(text) & _place_offices(posted_text)
    if not offices or not (people or bool(mine) != bool(theirs)):
        return False
    skip = {w for n in mine | theirs for w in n.split()} | {w for place, office in offices for w in f"{place} {office}".split()} \
        | set(re.findall(r"[a-z]+", (outlet or "").lower()))
    stems = lambda words: {_word_stem(w) for w in words}                                     # noqa: E731
    shared = (stems(_subject_words(text)) & stems(_subject_words(posted_text))) - stems(skip)
    return len(shared) >= 2 and bool(shared - stems(_BEAT_WORDS))


# Dec 24, render 1232: WFAA's YouTube "Violent crime down in Fort Worth: A look at the latest stats" ("Fort Worth officials
# looking ahead to 2027 and how to continue to fight crime in the community.") was drafted for 1:11 pm, the sixth telling of the
# year-end crime story whose "Fort Worth police chief said work is far from over" ("Despite drops in violent crime, Fort Worth
# police chief Eddie Garcia said there's still work to be done in 2027.") went out at 5:55 pm the day before. It names nobody,
# not even by office, so the rules that tie one cut to another by the person they name (renders 1175, 1213, 1221) had nothing
# to go on. The outlet's video that names the same place and reports the same measure moving the same way (a two-word topic
# besides the place's name, "violent crime", and "down" where the post said "drops"), within two days, is the story we posted.
# The weather's measures are left out: a forecast's "temperatures drop" is a new story each day
_TREND_DOWN_RE = re.compile(r"\b(?:down|drops?|dropp(?:ed|ing)|falls?|fell|falling|declin(?:es?|ed|ing)|decreas(?:es?|ed|ing)|"
                            r"lower|dips?|dipped|plung(?:es?|ed)|plummet(?:s|ed)?|lowest)\b", re.I)
_TREND_UP_RE = re.compile(r"\b(?:up|rises?|rising|rose|risen|increas(?:es?|ed|ing)|jumps?|jumped|climbs?|climbed|surg(?:es?|ed)|"
                          r"spik(?:es?|ed)|soar(?:s|ed)?|highest|record high)\b", re.I)
_WEATHER_TOPIC_WORDS = {"temperature", "temperatures", "forecast", "weather", "rain", "rainfall", "storm", "storms", "cold", "freeze",
                        "freezing", "wind", "winds", "snow", "heat", "highs", "lows", "degrees", "humidity", "chill"}


def _named_places(text: str) -> set[str]:
    """The places a text names ("fort worth", "north richland hills"), a place inside a longer one left out."""
    low = (text or "").lower().replace("’", "'")
    found = {p for p in _TARRANT_PLACES + _NON_TARRANT_PLACES if re.search(rf"\b{re.escape(p)}\b", low)}
    return {p for p in found if not any(q != p and p in q for q in found)}


def _trends(text: str) -> set[str]:
    return ({"down"} if _TREND_DOWN_RE.search(text or "") else set()) | ({"up"} if _TREND_UP_RE.search(text or "") else set())


def same_place_trend(text: str, posted_text: str, outlet: str = "") -> bool:
    """Both texts name the same place and report the same measure moving the same way: a two-word topic phrase they share
    that is not the place's name, the outlet's or the weather's ("violent crime"), and a word for the same direction ("down",
    "drops"), render 1232."""
    places = _named_places(text) & _named_places(posted_text)
    if not places or not _trends(text) & _trends(posted_text):
        return False
    skip = {w for p in places for w in p.split()} | set(re.findall(r"[a-z]+", (outlet or "").lower())) | _WEATHER_TOPIC_WORDS
    return any(not set(p.split()) & skip and not _TREND_DOWN_RE.search(p) and not _TREND_UP_RE.search(p)
               for p in _topic_phrases(text) & _topic_phrases(posted_text))


# Dec 23, render 1210: WFAA's YouTube "Extended interview | Fort Worth Police Chief talks 2026 crime stats and his plan for
# 2027" ("Police Chief Eddie Garcia outlines crime trends and his priorities for 2027 ...") came an hour after its "Fort Worth
# police chief said work is far from over" went out at 5:55 pm, and only the day's crime cap held it, for the next morning's
# render to take fresh. The titles share no topic phrase ("police chief" is generic) and a link post keeps no lead naming Eddie
# Garcia. A longer cut of an interview, news conference or speech ("Extended interview", "Full interview", "Raw video of the news
# conference") and a story posted in the last two days are one interview when they name the same person: the same full name, or
# the same office of the same place ("Fort Worth police chief", "Tarrant County sheriff")
_LONG_CUT_RE = re.compile(r"\b(?:extended|full|raw|uncut|unedited|complete|entire)\s+(?:video\s+(?:of\s+)?(?:the\s+|his\s+|her\s+)?)?"
                          r"(?:interview|conversation|sit-?down|q ?& ?a|news conference|press conference|briefing|remarks|speech)\b",
                          re.I)
_INTERVIEW_OFFICE_RE = re.compile(r"\b(police chief|chief of police|fire chief|sheriff|mayor|city manager|county judge|"
                                  r"district attorney|superintendent)\b", re.I)


def _place_offices(text: str) -> set[tuple[str, str]]:
    """('fort worth', 'police chief') for "Fort Worth Police Chief", "Fort Worth's police chief" or "Fort Worth chief of police"."""
    low = (text or "").lower().replace("’", "'")
    out = set()
    for m in _INTERVIEW_OFFICE_RE.finditer(low):
        before = low[max(0, m.start() - 40):m.start()]
        office = "police chief" if m.group(1) == "chief of police" else m.group(1)
        places = {place for place in _TARRANT_PLACES + _NON_TARRANT_PLACES
                  if re.search(rf"\b{re.escape(place)}(?:'s)?(?:\s+(?:county|co\.|isd))?\s*$", before)}   # "Tarrant Co. Sheriff"
        places -= {p for p in places if any(q != p and q.endswith(f" {p}") for q in places)}   # North Richland Hills, not Richland Hills
        out |= {(place, office) for place in places}
    for m in _CHIEF_BACKREF_RE.finditer(low):        # "Fort Worth police report ..., the city's chief says" (render 1221)
        last = None
        for place in _TARRANT_PLACES + _NON_TARRANT_PLACES:
            for p in re.finditer(rf"\b{re.escape(place)}(?:'s)?\s+police\b", low[:m.start()]):
                if last is None or p.end() > last[1] or (p.end() == last[1] and len(place) > len(last[0])):
                    last = (place, p.end())       # the nearest department named, the longest name (North Richland Hills)
        if last:
            out.add((last[0], "police chief"))
    return out


# the chief named by the department the text named before ("Fort Worth police report ..., the city's chief says")
_CHIEF_BACKREF_RE = re.compile(r"\b(?:the\s+(?:city|town|department|agency)'s|its)\s+(?:police\s+)?chief\b")


def interview_again(title: str, summary: str, posted_title: str) -> bool:
    """One of the two is a longer cut of an interview ("Extended interview | Fort Worth Police Chief talks ...") and both name
    the same person, by full name or by the same office of the same place (render 1210)."""
    if not (_LONG_CUT_RE.search(title or "") or _LONG_CUT_RE.search(posted_title or "")):
        return False
    text = f"{title or ''}. {(summary or '')[:300]}"
    return bool(_persons(text) & _persons(posted_title or "")) or bool(_place_offices(text) & _place_offices(posted_title or ""))


def _persons(text: str) -> set[str]:
    """The full names a text gives ("eddie garcia"), places that read as names left out ("Richland Hills", "Grand Prairie")."""
    return {n for n in full_names(text) if not any(n in p for p in _TARRANT_PLACES + _NON_TARRANT_PLACES)}


# Dec 23, render 1211: WFAA's article "Violent crime falls in Fort Worth as police shift focus to human trafficking" ("“One victim
# is too many; one life is too many,” Police Chief Eddie Garcia said.") came an hour after WFAA's video of the same interview,
# "Fort Worth police chief said work is far from over" ("Despite drops in violent crime, Fort Worth police chief Eddie Garcia said
# there's still work to be done in 2027."), went out at 5:55 pm, and only the day's crime cap held it for the next morning: the
# two headlines share one word, and the post kept no line naming Garcia. One outlet's article and video that name the same person
# and share a topic phrase besides that name ("violent crime") are one report
def same_outlet_report(title: str, summary: str, posted_title: str, posted_summary: str) -> bool:
    """A story's headline and lead and the outlet's posted headline and summary name the same person in full and share a
    two-word topic phrase other than the name (the caller checks the outlet and the kinds), render 1211."""
    new = f"{title or ''}. {(summary or '')[:300]}"
    old = f"{posted_title or ''}. {(posted_summary or '')[:300]}"
    people = _persons(new) & _persons(old)
    if not people:
        return False
    name_words = {w for n in people for w in n.split()}
    return any(not set(p.split()) & name_words for p in _topic_phrases(new) & _topic_phrases(old))


# Dec 3, render 478: WFAA's article "North Texas mother shares how an officer's mentorship program helps troubled teens turn their
# lives around" was drafted while WFAA's video of the same interview, "Arlington mother said her son's life has improved thanks to
# a local youth program", waited for its 10:06 slot: an outlet's article and its video of one story share few headline words, but
# the one's headline is in the other's headline and lead
_LEAD_STOP = _STOP | {"has", "have", "had", "her", "his", "him", "she", "they", "their", "them", "our", "your", "how", "what", "who",
                      "why", "when", "where", "local", "thanks", "help", "helps", "more", "than", "about", "out", "all", "but", "not",
                      "can", "get", "gets", "one", "two", "now", "here", "just", "area", "north", "people",
                      # Nov 22: NBC 5's AT&T Stadium lighting ("kick off the charity's holiday fundraising campaign ... 30 years")
                      # met its Parade of Lights video ("returns for 44th year to kick off holiday season") on these alone
                      "off", "year", "years", "day", "days", "week", "weeks", "time", "times", "last", "first", "back"}


def _lead_words(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9']+", _digits_to_words((text or "").replace("’", "'")).lower())
    return {_stem(w.removesuffix("'s")) for w in words if len(w.removesuffix("'s")) > 2 and w.removesuffix("'s") not in _LEAD_STOP}


def same_outlet_story(title: str, summary: str, posted_title: str) -> bool:
    """One outlet's article and video of the same story (the caller checks the outlet and the kinds): at least four of the
    posted headline's content words, and at least half of them, are in the new headline and lead, and the two headlines
    themselves share two (Nov 23: NBC 5's "Christmas in the Garden returns to Fort Worth Botanic Garden" and its "Fort Worth
    Parade of Lights returns for 44th year to kick off holiday season" share only the season's words)."""
    posted = _lead_words(posted_title)
    if len(posted) < 4 or len(posted & _lead_words(title)) < 2:
        return False
    shared = posted & _lead_words(f"{title or ''} {(summary or '')[:600]}")
    return len(shared) >= 4 and len(shared) / len(posted) >= 0.5


# Dec 26, render 1309: NBC 5's noon "Flock allows TX law enforcement agencies to use cams for free into '27" (its lead: "Flock
# Safety says it will keep them running into 2027 ... The company announced Tuesday ...") was drafted fifteen hours after NBC 5's
# "Future of Flock cameras in North Texas could become clearer in 2027" went out, whose own lead was that extension. The two
# headlines share the company's name and two words of the news (cams are cameras, '27 is 2027), and the new lead dates its news
# on or before our post: one outlet's story of one company's news, told again, is the news we posted
_NAME_NOT_SUBJECT = frozenset("""texas tx north south east west central dfw metroplex county city state isd police sheriff fire
    council board school schools university college airport district department court house senate legislature governor gov
    mayor chief president january february march april may june july august september october november december monday tuesday
    wednesday thursday friday saturday sunday christmas thanksgiving easter halloween new year eve day week weekend
    nfl nfc afc nba mlb nhl mls wnba nwsl ncaa cfp""".split())
_SHORT_NEWS_WORDS = {"cams": "camera", "cam": "camera", "cops": "police", "feds": "federal"}


# Dec 29, render 1422: CBS Sports' "Giants' J.J. McCarthy suffers thumb injury vs. Lions, status uncertain for Week 17 showdown
# with Cowboys" (its lead dating the injury Monday night) was held as the outlet's Monday "CeeDee Lamb in concussion protocol: What
# Cowboys injury means for Week 17, NFC East race" told again: the two shared "Week", read as a company both named, and "injury" and
# "Cowboys". A schedule's week, a league and the word that opens a sentence after a colon or a dash are no company's name
_SENTENCE_BREAK_RE = re.compile(r"(?:[:|?!]|\s[-–—]+)$")


def _company_names(title: str) -> set[str]:
    """The words a sentence-case headline capitalizes after its first ("Future of Flock cameras in North Texas ..." gives
    flock), less places, teams, leagues, offices, dates, holidays and a schedule's weeks, and less the first word after a
    colon or a spaced dash, which opens a sentence of its own (render 1422). A headline in Title Case names nothing this way."""
    text = (title or "").replace("’", "'")
    found = [(m.group(0), _SENTENCE_BREAK_RE.search(text[:m.start()].rstrip(" '\"“‘(")) is not None)
             for m in re.finditer(r"[A-Za-z][A-Za-z'&-]*", text)]
    words = [w for w, _ in found]
    if sum(1 for w in words[1:] if w[0].islower() and len(w) > 3) < 2:
        return set()
    places = set(_TARRANT_PLACES + _NON_TARRANT_PLACES)
    from .images.subject import TEAM_WORDS
    out = set()
    for w, opens_sentence in found[1:]:
        if opens_sentence:
            continue
        low = w.lower().removesuffix("'s")
        if w[0].isupper() and len(low) > 2 and low not in _NAME_NOT_SUBJECT and low not in places \
                and low not in TEAM_NICKNAMES and low not in TEAM_WORDS:
            out.add(low)
    return out


def same_outlet_subject(title: str, summary: str, posted_title: str) -> bool:
    """Two headlines name the same company or body (a word one of them capitalizes inside a sentence-case headline that is not a
    person's, a place's, a team's or an office's) and share two more words of the news ("cams" for cameras, "'27" for 2027).
    Whether it is the same news is for the caller to settle by the outlet and the day the new story's lead gives (render 1309)."""
    def news_words(text: str) -> set[str]:
        text = re.sub(r"(?<![\w'’])['’](\d\d)\b", r"20\1", text or "")
        return {_SHORT_NEWS_WORDS.get(w, w) for w in _lead_words(text)}

    def plain(text: str) -> set[str]:
        return {w.lower().removesuffix("'s") for w in re.findall(r"[A-Za-z][A-Za-z'&-]*", (text or "").replace("’", "'"))}
    people = named_people(f"{title or ''} {(summary or '')[:600]}") | named_people(posted_title or "")
    names = {n for n in (_company_names(title) | _company_names(posted_title)) - people
             if n in plain(title) and n in plain(posted_title)}
    if not names:
        return False
    return len(news_words(title) & news_words(posted_title) - names - {_stem(n) for n in names}) >= 2


# Nov 28, render 330: CBS Sports' "Baylor set to hire UTSA coach Jeff Traylor after leading Roadrunners to new heights" came
# twenty-five minutes after WFAA's "Baylor football expected to hire UTSA head coach" was scheduled: one hire, two wordings
_HIRING_RE = re.compile(r"\b(?:to hire|hires|hired|hiring|names|named|tabs|tabbed|lands|landed|taps|tapped|set to hire|"
                        r"expected to hire|finalizing (?:a )?deal|agree(?:s|d)? to terms|new head coach|next head coach|"
                        # Dec 1, render 429: NBC 5's "TCU turns to New Mexico's Jason Eck to revive Horned Frogs football" ("TCU
                        # is finalizing a deal") was drafted eighteen hours after CBS Sports' "TCU targets Jason Eck as next
                        # coach: New Mexico boss emerges as leading candidate" went out, with nothing announced in between: a
                        # candidate reported as the target and then as the pick is one pending hire
                        r"next coach|targets?|targeting|turns? to|leading candidate|top candidate|front-?runner|"
                        r"near(?:s|ing)? (?:a )?deal|closing in on|zero(?:es|ing) in on|in talks with|"
                        # Dec 24, render 1232: NBC 5's (AP) "Benedict leaving UConn to become Texas A&M AD, pending the Board of
                        # Regents OK" is ESPN's "Texas A&M hiring UConn athletic director Benedict as new AD" told from the
                        # person's side: leaving one post to become another's AD, coach or president is the hire
                        r"to become (?:the )?(?:[\w&.'’-]+\s+){0,4}?(?:ad|athletic director|(?:head )?coach|president|chancellor|"
                        r"superintendent|city manager|general manager|ceo))\b", re.I)
# the program's own announcement after the reports is news of its own for a home team (TCU naming its coach), not for another
# city's program (Nov 30, render 399: Baylor's "Jeff Traylor named Baylor's coach" stayed out after its expected-hire report)
# Dec 24, render 1241: TCU Athletics' own "Eck Tabs Grubb, Nowinsky to Lead Offense and Defense" went out at 12:21 pm, and CBS
# News Texas' "TCU hires former Alabama offensive coordinator Ryan Grubb, picks Spence Nowinsky to run defense" was drafted for
# 4:56: "tabs" was no word of an announcement, so the CBS story read as the announcement after the post's report. A team that
# tabs or taps someone, with no source or report words, has made the hire
_HIRE_OFFICIAL_RE = re.compile(r"\b(?:officially|it'?s official|formally|announc(?:es|ed|ing)|introduc(?:es|ed|ing)|introductory|"
                               r"unveil(?:s|ed|ing)|names|named|hires|hired|tabs|tabbed|taps|tapped)\b", re.I)
_HIRE_REPORTED_RE = re.compile(r"\b(?:sources?|reports?|reported|reportedly|expected to|set to|to hire|hiring|finaliz\w+|near(?:s|ing)?|"
                               r"targets?|targeting|turns? to|candidates?|front-?runner|closing in|zero(?:es|ing) in|in talks|could|"
                               r"would|may|might|likely)\b", re.I)


def official_hire(title: str) -> bool:
    """'TCU names Jason Eck head football coach' is the school's announcement; 'TCU hiring Jason Eck', 'TCU set to hire ...'
    and 'Sources: TCU hires ...' are reports of a hire not yet made."""
    return bool(_HIRE_OFFICIAL_RE.search(title or "")) and not _HIRE_REPORTED_RE.search(title or "")


def same_hire(title: str, summary: str, posted_title: str) -> bool:
    """A post in the last week reported a team hiring someone; a story reporting a hire that names the same two
    organizations (the team and the coach's school) is the same hire. A home team's own announcement after the reports is
    the one exception: the reports said who it would be, the announcement says it is done."""
    if not _HIRING_RE.search(posted_title or "") or not _HIRING_RE.search(title or ""):
        return False
    if official_hire(title) and not official_hire(posted_title) and _LOCAL_TEAMS_RE.search(title or ""):
        return False
    return len(_hire_orgs(title) & _hire_orgs(posted_title)) >= 2


def _hire_orgs(text: str) -> set[str]:
    """The capitalized names in a hire headline: the team, the coach's school, the coach ("Baylor", "UTSA", "Traylor")."""
    return {w.lower() for w in re.findall(r"\b(?:[A-Z]{2,5}|[A-Z][a-z]{3,})\b", text or "")} - _NOT_SURNAMES - \
        {"football", "basketball", "coach", "head", "after", "leading", "expected", "hire", "hires", "names", "with", "from",
         "tabs", "taps", "tabbed", "tapped"}


# Dec 8, render 650: WFAA's "New Baylor coach Jeff Traylor believes timing and situation were right after 7 years at UTSA" (his
# introduction on Monday, Dec 7) was drafted ten days after "Baylor football expected to hire UTSA head coach" went out (Nov 28),
# with CBS Sports' and NBC 5's versions of that hire skipped in between. A coach's introduction or first words, for another
# city's program, is the hire already posted for two weeks (pipeline: INTRODUCED_HIRE_HOURS); a home team's is news of its own
_INTRODUCED_COACH_RE = re.compile(r"\b(?:[Nn]ew\s+(?:[A-Z][\w&.'-]*\s+){1,3}(?:[Hh]ead\s+)?[Cc]oach(?:es)?|[Ii]ntroduc(?:es|ed|ing)|"
                                  r"[Ii]ntroductory|first (?:news |press )?conference|first words)\b")


def same_introduced_hire(title: str, summary: str, posted_title: str) -> bool:
    """A new coach's introduction or first words ("New Baylor coach Jeff Traylor believes ...") after a post reported the hire:
    the team and the coach's old school (or his name) in both headlines. Not for a home team's coach."""
    if not _INTRODUCED_COACH_RE.search(title or "") or _LOCAL_TEAMS_RE.search(title or ""):
        return False
    if not _HIRING_RE.search(posted_title or ""):
        return False
    return len(_hire_orgs(title) & _hire_orgs(posted_title)) >= 2


# Dec 11, render 759: NBC 5's "Eck starts at TCU from much different point after major turnarounds at lower levels" (the AP's
# story of his introduction: "TCU officially introduced Eck as its new head coach ...", "... Eck said Thursday") was drafted at
# noon on Friday, the morning after ESPN's "Eck embraces high expectations at TCU, sees 'reload' rather than rebuild" (the same
# introduction) went out at 8:26 pm Thursday. A home team's new coach is news of his own when he is introduced, once, not once
# per outlet: a story whose headline or lead says someone was introduced as coach (or speaks of the introductory news
# conference), dated by its lead on or before the day of our post (pipeline), is that post again when both headlines name the
# same two things (the coach and the team). A post that reported the hire, and not the introduction, is other news
_INTRODUCED_AS_RE = re.compile(r"\bintroduc(?:ed|es|ing)\b[^.;:!?]{0,60}?\bas\b[^.;:!?]{0,40}?\b(?:coach|manager|coordinator|"
                               r"director|president|chancellor|chief|superintendent|ceo)\b|"
                               r"\bintroductory (?:news |press |media )?(?:conference|presser|availability)\b", re.I)
_INTRO_NAME_STOP = frozenset("""after before over from into with about amid says said sees ready vows wants introduce introduces
    introduced introducing introductory officially formally press conference news era job""".split())


def _headline_names(title: str) -> set[str]:
    """The capitalized words of a headline that can name someone or something ("Eck", "TCU"; never "The", "New" or a weekday)."""
    out = set()
    for w in re.findall(r"[A-Za-z][A-Za-z'’-]*", (title or "").replace("’", "'")):
        w = re.sub(r"'s?$", "", w)
        low = w.lower()
        if len(w) < 2 or not w[0].isupper() or low in _NOT_GIVEN_NAME or low in _INTRO_NAME_STOP or low in _STOP:
            continue
        out.add(low)
    return out


def same_introduction(title: str, summary: str, posted_title: str) -> bool:
    """A coach's introduction told again: the new story's headline or lead says he was introduced, and both headlines name the
    same two things (the coach and the team). The caller dates it (on or before the day of our post). A posted headline that
    reports the hire and not the introduction is not the introduction."""
    if not _INTRODUCED_AS_RE.search(f"{title or ''} {(summary or '')[:600]}"):
        return False
    if _HIRING_RE.search(posted_title or "") and not _INTRODUCED_COACH_RE.search(posted_title or ""):
        return False
    # the coach is one of the two: "TCU" and "Tech" are two teams, and an interim coach's introduction before the Texas Tech
    # game is not "TCU Defeated by No. 11 Texas Tech"
    shared = _headline_names(title) & _headline_names(posted_title)
    people = named_people(f"{title or ''} {(summary or '')[:600]}") | named_people(posted_title)
    return len(shared) >= 2 and bool(shared & people)


# Dec 8, render 653: NBC 5's "Texas school voucher applications open Tuesday as lawmakers prepare to debate program's future" was
# drafted for 10:25 on Tuesday, Dec 8, four days after the page posted NBC 5's "Applications for Texas' school voucher program
# open Dec. 8 for 2027 school year" (the same school-bus photo, the same uncertain future under the governor-elect): a window
# for applications, enrollment, registration or tickets is news once, when its date is announced, and the day it opens is that
# news again. Both headlines name the window, the same day ("Dec. 8"; "Tuesday" or "today" on Dec. 8) and the same thing. A
# place that opens (a library, a store) is an event of its own on its day and stays
_WINDOW_OPENS_RE = re.compile(r"\b(?:applications?|enrollment|registration|sign-?ups?|tickets?|pre-?sales?|portal|wait ?lists?)\b"
                              r"[^.;:!?]{0,60}?\b(?:opens?|opening|begins?|starts?|launch(?:es)?|go(?:es)? on sale|on sale|"
                              r"available|now open)\b|"
                              r"\b(?:opens?|begins?|starts?|launch(?:es)?)\s+(?:\w+\s+){0,3}?(?:applications?|enrollment|"
                              r"registration|sign-?ups?)\b", re.I)
_MONTH_DAY_RE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
_OPEN_DAY_RE = re.compile(r"\b(today|tonight|this morning|now open|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
                          re.I)
# Dec 9, render 682: CBS News Texas's "Texas school choice program opens applications with new priorities for families seeking
# funding" (10:25 pm on Tuesday, Dec 8, the day the window opened) named no day, and came back the next morning after the
# community cap held it overnight: a headline that says a window opens or opened, with nothing ahead of it ("next week", "will",
# "soon", "in January"), tells of the day its story was published
_OPENS_NOW_RE = re.compile(r"\b(?:opens|opened|reopens|reopened|launches|launched|begins|began|starts|started)\b", re.I)
_OPENS_LATER_RE = re.compile(r"\b(?:will|to (?:open|reopen|begin|start|launch)|set to|soon|next|upcoming|later|coming|"
                             r"in (?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*)\b", re.I)
_WINDOW_STOP = {"application", "applications", "enrollment", "registration", "signup", "signups", "sign-up", "sign-ups", "ticket",
                "tickets", "presale", "presales", "pre-sale", "pre-sales", "portal", "waitlist", "open", "opens", "opening", "begin",
                "begins", "start", "starts", "launch", "launches", "available", "sale", "today", "tonight", "morning", "this",
                "that", "with", "from", "into", "will", "after", "ahead", "before", "about", "their", "they", "your", "what",
                "when", "where", "texas", "north", "fort", "worth", "dallas", "year", "years", "week", "weeks", "news", "says",
                "said", "here", "how", "now"} | set(_MONTHS) | set(_WEEKDAYS)


def _window_words(title: str) -> set[str]:
    words = {re.sub(r"(?:'s|’s|'|’)$", "", w) for w in re.findall(r"[a-z][a-z'’-]{3,}", (title or "").lower())}
    return {w for w in words if len(w) >= 4 and w not in _WINDOW_STOP}


def _window_day(title: str, day):
    """The calendar day a headline names for its window, as (month, day): 'Dec. 8', or 'Tuesday' / 'today' counted from `day`."""
    m = _MONTH_DAY_RE.search(title or "")
    if m:
        return ("jan feb mar apr may jun jul aug sep oct nov dec".split().index(m.group(1).lower()[:3]) + 1, int(m.group(2)))
    m = _OPEN_DAY_RE.search(title or "")
    if day is None:
        return None
    if not m:
        # a window that "opens" or "opened", with nothing ahead of it, opened the day its story was published (render 682)
        if _OPENS_NOW_RE.search(title or "") and not _OPENS_LATER_RE.search(title or ""):
            return (day.month, day.day)
        return None
    word = m.group(1).lower()
    if word in _WEEKDAYS:
        from datetime import timedelta
        day = day + timedelta(days=(_WEEKDAYS.index(word) - day.weekday()) % 7)
    return (day.month, day.day)


def same_window_opening(title: str, posted_title: str, day) -> bool:
    """'Texas school voucher applications open Tuesday ...' on Tuesday, Dec. 8, after 'Applications for Texas' school voucher
    program open Dec. 8 ...' went out: one window, one day, told when it was announced and again when it opened. `day` is the
    local date of the new story, from which its 'Tuesday' or 'today' is counted; the posted headline must name its date."""
    if not (_WINDOW_OPENS_RE.search(title or "") and _WINDOW_OPENS_RE.search(posted_title or "")):
        return False
    if not _MONTH_DAY_RE.search(posted_title or ""):
        return False
    ours, theirs = _window_day(title, day), _window_day(posted_title, day)
    if not ours or ours != theirs:
        return False
    return len(_window_words(title) & _window_words(posted_title)) >= 2


# Nov 29, render 368: MLB.com's "Rangers adding Imanaga to rotation (source)" and ESPN's "Sources: Left-hander Imanaga, Rangers
# agree to 3-year contract" were drafted in one run: one free-agent signing from two outlets, the headlines sharing two words
# Dec 1, render 433: WFAA's "Texas Rangers finalize deals with LHP Shota Imanaga and OFs Cedric Mullins and Luke Raley" came after
# each of the three signings had gone out (Nov 29 and 30): "deals" and "finalize" report signings too
_SIGNING_RE = re.compile(r"\b(?:sign(?:s|ed|ing)?|re-sign(?:s|ed|ing)?|agree(?:s|d|ing)?|agreement|deals?|finaliz(?:e|es|ed|ing)|"
                         r"contract|extension|"
                         r"adding|adds|acquir(?:e|es|ed|ing)|trades? for|traded for|reunit(?:e|es|ed|ing)|brings? back|"
                         r"free agen(?:t|cy)|(?:one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})-year)\b", re.I)
_SIGNING_STOP = {"sources", "source", "report", "reports", "reportedly", "breaking", "official", "officially", "left-hander",
                 "lhp", "rhp", "ofs", "of",
                 "right-hander", "lefty", "righty", "reliever", "pitcher", "starter", "closer", "catcher", "infielder", "outfielder",
                 "shortstop", "slugger", "ace", "veteran", "star", "rotation", "bullpen", "lineup", "roster", "free", "agent",
                 "million", "year", "years", "mlb", "nfl", "nba", "nhl", "mls", "wnba", "the", "with", "for", "and"}
_ALL_TEAM_NAMES = sorted(TEAM_NICKNAMES | set(TEAM_ALIASES) | set(TEAM_ALIASES.values()), key=len, reverse=True)


# Dec 2, render 469: CBS News Texas's "Immigration advocates criticize Dallas County sheriff's agreement with ICE" came the morning
# after "Dallas County Sheriff signs controversial agreement with ICE" went out (Dec 1, 9:50 am): people reacting to the news a
# post already told is the same news.
# Dec 26, render 1303: CBS Sports's "Cowboys' game plan vs. Jaguars compromised? Brian Schottenheimer explains what really
# happened" came 12 hours after ESPN's "Schottenheimer: Cowboys' scout team cards found, not game plan" went out (Dec 25,
# 9:10 pm). The headlines share four words of the news's own, but only half of the shorter one's, so it was no twin; it was held
# only because CBS Sports's feed gave a headline alone, and with the article's lead it would have gone out. Someone explaining,
# clarifying or addressing what a post already reported is that post's news again
_REACTION_RE = re.compile(r"\b(?:criticiz(?:e|es|ed|ing)|slam(?:s|med)?|blast(?:s|ed)?|decr(?:y|ies|ied)|condemn(?:s|ed)?|"
                          r"prais(?:e|es|ed)|applaud(?:s|ed)?|react(?:s|ed|ion|ions)?|respond(?:s|ed)?|push(?:es|ed)? back|"
                          r"weigh(?:s|ed)? in|rais(?:e|es|ed) concerns?|question(?:s|ed)?|sound(?:s|ed)? off|"
                          r"explain(?:s|ed)|clarif(?:y|ies|ied)|address(?:es|ed)|clear(?:s|ed)? the air|"
                          r"set(?:s|ting)? the record straight)\b", re.I)
_REACTION_STOP = {"with", "after", "over", "about", "from", "into", "their", "this", "that", "says", "said", "advocates", "leaders",
                  "residents", "critics", "officials", "parents", "community", "group", "groups"}


# Dec 10, render 722: CBS News Texas's "Family questions plea deal in fatal Arlington crash involving incoming Tarrant County DA"
# was skipped as a reaction to WFAA's "Tarrant County faces 'structural budget deficit' incoming County Judge says": the three
# words the headlines shared were the county's name and "incoming". Where the news happened, a title's "incoming" or "former",
# and words such as "the", "for" or "year-old" say nothing of what the news is: two of the shared words must be the news's own,
# and two headlines naming different cities tell different news. (The family was reacting to the sentence FOX 4's "Arlington
# man receives 150 days in prison, 7 years' probation for causing fatal street racing crash" told: Arlington, fatal, crash.)
_REACTION_GENERIC = {"the", "and", "for", "its", "his", "her", "who", "what", "when", "where", "why", "how", "which", "was",
                     "were", "are", "has", "have", "had", "not", "but", "out", "off", "all", "can", "will", "now", "new", "next",
                     "one", "two", "three", "first", "last", "more", "most", "amid", "than", "they", "them", "you", "your", "our",
                     "just", "also", "still", "way", "year", "years", "old", "day", "days", "week", "weeks", "here", "there",
                     "some", "many", "could", "would", "should", "may", "might", "future", "incoming", "outgoing", "former",
                     "interim", "elect", "acting", "longtime", "nbc", "fox", "cbs", "wfaa", "kera", "news",
                     # who found whom: "Man found shot, killed near Stovall Park in Arlington" is not the woman found shot outside
                     # an Arlington home, nor is "Dallas man arrested ... after Prosper police" the Oak Cliff Kroger shooting
                     "police", "man", "men", "woman", "women", "found"}
_REACTION_OTHER_CITIES = ("houston", "austin", "san antonio", "el paso", "lubbock", "waco", "amarillo", "corpus christi",
                          "oklahoma city", "tulsa")
_REACTION_PLACES: tuple[frozenset[str], re.Pattern[str]] | None = None


def _reaction_places() -> tuple[frozenset[str], re.Pattern[str]]:
    """The words that only say where (cities, the county, the state, 'downtown') and a pattern for the cities a headline names."""
    global _REACTION_PLACES
    if _REACTION_PLACES is None:
        cities = sorted({c for c in _TARRANT_PLACES + _INCIDENT_CITIES + _REACTION_OTHER_CITIES if c != "tarrant"},
                        key=len, reverse=True)
        words = {w for c in cities for w in c.split()} | {"tarrant", "county", "counties", "city", "texas", "north", "south",
                                                          "east", "west", "northwest", "northeast", "southwest", "southeast",
                                                          "downtown", "dfw", "metroplex", "area", "fort", "worth"}
        _REACTION_PLACES = (frozenset(words),
                            re.compile(r"(?<![a-z])(?:" + "|".join(re.escape(c) for c in cities) + r")(?![a-z])"))
    return _REACTION_PLACES


# Dec 26, render 1317: WFAA's "Dallas Cowboys game plan vs. Jaguars not left behind at The Star, Schottenheimer says" came 19
# hours after ESPN's "Schottenheimer: Cowboys' scout team cards found, not game plan" went out (Dec 25, 9:10 pm). Its headline
# names no reaction, only who said it; its lead does ("Brian Schottenheimer cleared the air about what was left behind"). A
# headline that gives a named person's word, over a lead saying that person cleared something up, is the news of a post that
# named the same person. A lead that only says what the person said ("said Wednesday that ...") clears nothing up: an update
# is new news, and so is anything "police say"
_CLEAR_UP_RE = re.compile(r"\b(?:clear(?:s|ed|ing)? the air|set(?:s|ting)? the record straight|clarif(?:y|ies|ied|ying)|"
                          r"explain(?:s|ed|ing)? what (?:really )?happened|(?:address(?:es|ed|ing)|respond(?:s|ed|ing) to) "
                          r"(?:the |a |those |these )?(?:reports?|rumou?rs?|confusion|controversy|speculation|claims?))\b", re.I)
_NAME = r"(?:[A-Z][\w'’.-]*\s+){0,2}[A-Z][\w'’-]+"
_QUOTED_SPEAKER_RES = (re.compile(r",\s+(" + _NAME + r")\s+(?:says|said)\s*[.!?]?\s*$"),     # "..., Schottenheimer says"
                       re.compile(r"^(" + _NAME + r")\s*:"),                                 # "Schottenheimer: ..."
                       re.compile(r"^(" + _NAME + r")\s+(?:says|said)\b"))                  # "Schottenheimer says ..."
_NOT_SPEAKERS = {"police", "officials", "official", "sources", "source", "report", "reports", "authorities", "deputies",
                 "officers", "family", "families", "witnesses", "witness", "coach", "city", "county", "state", "records",
                 "documents", "court", "prosecutors", "experts", "residents", "neighbors", "fans", "players", "team", "study",
                 "data", "survey", "poll", "lawsuit", "affidavit", "fire", "department", "district"}


def _quoted_speaker(title: str) -> str:
    """The surname of the person a headline quotes ("..., Schottenheimer says" -> "schottenheimer"), else ''."""
    t = (title or "").replace("’", "'").strip()
    for rx in _QUOTED_SPEAKER_RES:
        m = rx.search(t)
        if m:
            last = re.sub(r"'s?$", "", m.group(1).split()[-1]).lower()
            if len(last) > 2 and last not in _NOT_SPEAKERS:
                return last
    return ""


def _clears_up_quoted(title: str, summary: str, posted_title: str) -> bool:
    """The headline gives a named person's word, the lead says that person cleared something up, and the post named them."""
    if not _CLEAR_UP_RE.search((summary or "")[:400]):
        return False
    who = _quoted_speaker(title)
    return bool(who) and re.search(r"\b" + re.escape(who) + r"\b", (posted_title or "").replace("’", "'").lower()) is not None


def same_reaction(title: str, summary: str, posted_title: str) -> bool:
    """A reaction story ("advocates criticize ...") to news a post already told: three words of the posted headline are in
    the new one, two of them the news's own rather than where it happened, and the two do not name different cities. A
    headline giving a named person's word whose lead says they cleared something up reacts too (render 1317)."""
    if _REACTION_RE.search(posted_title or ""):
        return False
    if not (_REACTION_RE.search(title or "") or _clears_up_quoted(title, summary, posted_title)):
        return False
    places, cities = _reaction_places()

    def words(text: str) -> set[str]:
        ws = re.findall(r"[a-z][a-z'’]{2,}", (text or "").lower())
        return {re.sub(r"['’]s?$", "", w) for w in ws                 # "Stars'" is the Stars
                if w not in _REACTION_STOP and not _REACTION_RE.fullmatch(w)} - _REACTION_GENERIC
    shared = words(title) & words(posted_title)
    if len(shared) < 3 or len(shared - places) < 2:
        return False
    here, there = set(cities.findall((title or "").lower())), set(cities.findall((posted_title or "").lower()))
    return not (here and there and not here & there)


def same_signing(title: str, summary: str, posted_title: str) -> bool:
    """One player joining one team, reported twice: both headlines report a signing (agree, deal, contract, adding, signs),
    name the same team, and share the player's name."""
    if not (_SIGNING_RE.search(title or "") and _SIGNING_RE.search(posted_title or "")):
        return False
    if not _named_teams(title) & _named_teams(posted_title):
        return False

    def names(text: str) -> set[str]:
        t = _SIGNING_RE.sub(" ", (text or "").replace("’", "'"))
        for team in _ALL_TEAM_NAMES:
            t = _blank(t, team)
        words = {w.lower() for w in re.findall(r"\b[A-Z][a-z][\w'-]*", t)}
        return words - _SIGNING_STOP - _NOT_SURNAMES - _HEADLINE_WORDS - _TEAM_STOP - _NOT_NAMES
    return bool(names(title) & names(posted_title))


# Dec 2, render 464: ESPN's "Cowboys waive pass rusher Von Miller, NFL's active sacks leader" was drafted the morning after NBC 5's
# "Von Miller waived by Dallas Cowboys after recording one sack in 12 games" went out (Dec 1, 4:34 pm): one player let go by one
# team, reported again, is the same news ("waive", "release", "cut" and "part ways" all report it)
_RELEASE_RE = re.compile(r"\b(?:waiv(?:e|es|ed|ing)|releas(?:e|es|ed|ing)|cut(?:s|ting)?|parts? ways|parted ways|parting ways)\b", re.I)


def same_release(title: str, summary: str, posted_title: str) -> bool:
    """One player released by one team, reported twice: both headlines report the release, name the same team, and share the
    player's name."""
    if not (_RELEASE_RE.search(title or "") and _RELEASE_RE.search(posted_title or "")):
        return False
    if not _named_teams(title) & _named_teams(posted_title):
        return False

    def names(text: str) -> set[str]:
        t = _RELEASE_RE.sub(" ", (text or "").replace("’", "'"))
        for team in _ALL_TEAM_NAMES:
            t = _blank(t, team)
        words = {w.lower() for w in re.findall(r"\b[A-Z][a-z][\w'-]*", t)}
        return words - _SIGNING_STOP - _NOT_SURNAMES - _HEADLINE_WORDS - _TEAM_STOP - _NOT_NAMES
    return bool(names(title) & names(posted_title))


# Dec 12, render 796: WFAA's (AP) "Mavs star Kyrie Irving plans to play through fractured thumb on his non-shooting hand, coach
# says" was drafted half an hour after ESPN's "Mavericks' Irving has thumb fracture, but considered day-to-day" went out (1:26
# pm): one player's one injury, reported twice. Both headlines name the injury and the same part of the body (a thumb is part of
# the hand), the same team, and share the player's name. A headline that brings a development the first did not is news: surgery,
# the season over, a timeline, ruled out, the injured list, concussion protocol, a return, an exit, an MRI, a diagnosis where the
# first said only "injury", or another injury ("Sewell suffers MCL sprain, but RB Gibbs (ankle) might be OK" after a Gibbs story).
_INJURY_RE = re.compile(r"\b(?:fractur\w*|broken|breaks?|broke|torn|tears?|sprain\w*|strain\w*|injur\w*|bruis\w*|"
                        r"dislocat\w*|concussion|hurt)\b", re.I)
_BODY_PART_RE = re.compile(r"\b(thumbs?|fingers?|pinky|hands?|wrists?|forearms?|elbows?|shoulders?|necks?|ribs?|obliques?|"
                           r"hips?|groins?|hamstrings?|quads?|quadriceps|knees?|acl|mcl|meniscus|calf|calves|achilles|ankles?|feet|"
                           r"foot|toes?|concussion|back(?= (?:spasms?|injury|tightness|soreness|strain|surgery)))\b", re.I)
_BODY_REGION = {"thumb": "hand", "finger": "hand", "pinky": "hand", "toe": "foot", "feet": "foot", "acl": "knee", "mcl": "knee",
                "meniscu": "knee", "calve": "calf", "quadricep": "quad", "achille": "achilles"}
_DAYS = r"(?:sunday|monday|tuesday|wednesday|thursday|friday|saturday|tonight|today|tomorrow)"
_INJURY_NEWS_RE = {kind: re.compile(r"\b(?:" + rx + r")\b", re.I) for kind, rx in {
    "surgery": r"surger(?:y|ies)|surgical|procedure|operation",
    "season": r"season-ending|(?:out|done) for (?:the )?(?:season|year)|(?:rest|remainder) of (?:the )?season",
    "timeline": r"out (?:\d+|one|two|three|four|five|six|eight|several|multiple|a few) (?:to \w+ )?(?:weeks?|months?|games?)|"
                r"\d+(?:-|–| to )\d+ (?:weeks?|months?)|indefinitely|week-to-week|month-to-month|"
                r"(?:extended|long-term|significant) (?:time|period|absence)|miss (?:\w+ ){0,2}(?:weeks?|months?|time)(?! \d)",
    "out": r"rul(?:e|es|ed|ing)\s+(?:[\w'.-]+\s+){0,3}?out|will miss|to miss|misses|missing|won't play|will not play|"
           r"not playing|inactive|scratched|sidelined|sits?(?: out)?|to sit|will sit|out (?:for|vs\.?|against|week \d+|game \d+|"
           + _DAYS + r")",
    "list": r"injured (?:reserve|list)|ir|il",
    "protocol": r"protocol",
    "lineup": r"(?:to|will) start \w+(?:[ -]\w+)? (?:at (?:qb|quarterback)|in place of|over)|(?:in|takes?) (?:his |the )?place",
    "return": r"(?<!not )(?<!n't )(?:returns?|returned|returning)|back from|cleared|activated|back at practice|"
              r"back in (?:the )?lineup|full practice|practic(?:es|ed) (?:fully|in full)",
    "exit": r"(?:leaves?|left|exits?|exited|leaving|exiting) (?:the |\w+'s |\w+s' )?(?:game|practice|win|loss|contest|matchup|victory|"
            r"defeat)|carted off|helped off|(?:did not|didn't|won't|will not) return",
    "exam": r"mri|x-rays?|ct scan|evaluat(?:ed|ion)|second opinion|specialist|more tests|further tests",
    "status": r"day-to-day|questionable|probable|doubtful|game-time decision|play(?:s|ing)? through|will play|"
              r"(?:plans?|aims?|hopes?|intends?|wants?|on track|set|in line|likely|expected) to play|no (?:\w+ )?damage|"
              r"expect(?:s|ed)? (?:\w+ ){0,3}to play|not expected to miss|avoid(?:s|ed)? (?:a |an )?(?:serious|major|"
              r"significant|structural|long-term)",
    "diagnosis": r"fractur\w*|broken|breaks?|broke|torn|tears?|sprain\w*|strain\w*|bruis\w*|dislocat\w*|contusion|concussion",
}.items()}


def _injury_news(text: str) -> set[str]:
    """The kinds of development an injury headline reports ("ruled out", "surgery", "day-to-day", "fracture")."""
    return {kind for kind, rx in _INJURY_NEWS_RE.items() if rx.search(text or "")}


def _body_regions(text: str) -> set[str]:
    regions = set()
    for m in _BODY_PART_RE.findall(text or ""):
        w = re.sub(r"s$", "", m.lower())
        regions.add(_BODY_REGION.get(w, w))
    return regions


def same_injury(title: str, summary: str, posted_title: str) -> bool:
    """One player's one injury, reported twice: both headlines name an injury to the same part of the body, the same team, and
    share the player's name, and the new one brings no development the first did not (surgery, ruled out, a return)."""
    if not (_INJURY_RE.search(title or "") and _INJURY_RE.search(posted_title or "")):
        return False
    regions = _body_regions(title)
    if not regions or not regions <= _body_regions(posted_title):
        return False                         # another injury ("Sewell suffers MCL sprain, but RB Gibbs (ankle) might be OK")
    if not _named_teams(title) & _named_teams(posted_title):
        return False
    if _injury_news(title) - _injury_news(posted_title):
        return False                         # "Irving to have surgery on fractured thumb" after "Irving has thumb fracture"

    def names(text: str) -> set[str]:
        t = _INJURY_RE.sub(" ", (text or "").replace("’", "'"))
        for team in _ALL_TEAM_NAMES:
            t = _blank(t, team)
        words = {re.sub(r"'s?$", "", w.lower()) for w in re.findall(r"\b[A-Z][a-z][\w'-]*", t)}
        return words - _SIGNING_STOP - _NOT_SURNAMES - _HEADLINE_WORDS - _TEAM_STOP - _NOT_NAMES
    return bool(names(title) & names(posted_title))


# Dec 8, render 672: MLB.com's "Bochy's return to manage Rangers helped him earn unanimous HOF election" was drafted 33 hours
# after "Former Texas Rangers manager Bruce Bochy elected to National Baseball Hall of Fame" went out (Dec 7, 10:12 am): one person
# voted into a hall of fame, told again as a feature, is the same news ("HOF" is the hall, "election" the vote). A finalist who
# advances in the voting has not been voted in yet.
_HALL_RE = re.compile(r"\b(?:hall[ -]of[ -]fam(?:e|ers?)|hof)\b", re.I)
_HONOR_VOTE_RE = re.compile(r"\b(?:elect(?:s|ed|ion)?|voted (?:in|into|to)|induct(?:s|ed|ion|ee|ees)?|enshrine(?:s|d|ment)?|"
                            r"named to)\b", re.I)
_HONOR_STOP = {"national", "baseball", "football", "basketball", "college", "pro", "hockey", "soccer", "softball", "sports",
               "athletics", "class", "former", "legend", "legendary", "longtime", "unanimous", "unanimously", "first-ballot",
               "ballot", "committee", "era", "ceremony", "speech", "plaque", "museum", "cooperstown", "canton", "return", "returns",
               "to", "of", "his", "her", "him", "its", "their", "into", "from", "how", "why", "what", "who", "helped", "helps",
               "help", "earn", "earns", "earned", "gets", "joins", "honor", "honored", "honors", "becomes", "will", "manage",
               "managed", "manager", "coach", "player", "star"}


# Dec 29, render 1438: WFAA Sports' "Cowboys legends Jason Witten, Darren Woodson named 2027 Pro Football Hall of Fame finalists"
# waited on the day's spent sports cap, to be carried to the next morning, ninety minutes after CBS News Texas's "Cowboys legends
# Witten, Woodson advance in voting process for NFL Hall of Fame's 2027 class" went out (2:46 pm): one step of the voting, told by
# two outlets. The check read only a vote or an induction. A step on the way to the vote (semifinalists, finalists, "advance in
# voting", nominees) is news once too, and the same news only as that step: a finalist's story is not the vote that follows it.
# Two headlines that put the person in two different halls (the Pro Football and the Texas Sports Hall of Fame) are two honors
_HONOR_STEP_RE = re.compile(r"\b(?:(semi-?finalists?)|(finalists?)|(nominees?|nominated|nominations?)|advanc(?:e|es|ed|ing)|"
                            r"moves? on|moved on|in contention)\b", re.I)
# a person voted in, whatever else the headline says ("elected ... in his third year as a finalist" is the vote)
_HONOR_VOTED_RE = re.compile(r"\b(?:elect(?:s|ed)|voted (?:in|into|to)|induct(?:s|ed)|enshrine(?:s|d)|named to)\b", re.I)
_HALL_KINDS = (("college football", re.compile(r"\bcollege football\b", re.I)),
               ("pro football", re.compile(r"\b(?:pro football|nfl)\b", re.I)),
               ("high school", re.compile(r"\bhigh school\b", re.I)),
               ("texas sports", re.compile(r"\btexas sports\b", re.I)),
               ("baseball", re.compile(r"\b(?:baseball|mlb|cooperstown)\b", re.I)),
               ("basketball", re.compile(r"\b(?:basketball|naismith|nba|wnba)\b", re.I)),
               ("hockey", re.compile(r"\b(?:hockey|nhl)\b", re.I)))


def _honor_stage(text: str) -> str | None:
    """"vote" for a headline that names a hall of fame and its vote or induction; for one that names a step on the way to
    it, which step ("semifinal", "final", "nominee", or "step" for advancing in the voting, which may be any of them); None
    for any other headline."""
    if not _HALL_RE.search(text or ""):
        return None
    if _HONOR_VOTED_RE.search(text or ""):
        return "vote"
    m = _HONOR_STEP_RE.search(text or "")
    if m:
        return "semifinal" if m.group(1) else "final" if m.group(2) else "nominee" if m.group(3) else "step"
    return "vote" if _HONOR_VOTE_RE.search(text or "") else None


def _same_honor_stage(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    return "vote" not in (a, b) and "step" in (a, b)     # "advance in voting" is whichever step the other one names


def _hall_kinds(text: str) -> set[str]:
    """Which halls a headline names, read from the few words before each "Hall of Fame" ("NFL" and "Pro Football" are one)."""
    kinds = set()
    for m in _HALL_RE.finditer(text or ""):
        before = " ".join(re.findall(r"[A-Za-z0-9&.'-]+", (text or "")[:m.start()])[-4:])
        kind = next((k for k, pat in _HALL_KINDS if pat.search(before)), None)
        if kind:
            kinds.add(kind)
    return kinds


def same_honor(title: str, summary: str, posted_title: str) -> bool:
    """One person's hall of fame news, reported twice: both headlines name a hall of fame and the same moment of its voting
    (its vote or induction, or a step on the way to it: finalists, semifinalists), the same hall where both say which, and
    share the person's name."""
    if not _same_honor_stage(_honor_stage(title), _honor_stage(posted_title)):
        return False
    kinds, posted_kinds = _hall_kinds(title), _hall_kinds(posted_title)
    if kinds and posted_kinds and not kinds & posted_kinds:
        return False                                  # the Texas Sports Hall of Fame is not the Pro Football one

    def names(text: str) -> set[str]:
        t = _HONOR_STEP_RE.sub(" ", _HONOR_VOTE_RE.sub(" ", _HALL_RE.sub(" ", (text or "").replace("’", "'"))))
        for team in _ALL_TEAM_NAMES:
            t = _blank(t, team)
        words = {re.sub(r"'s$", "", w.lower()) for w in re.findall(r"\b[A-Z][a-z][\w'-]*", t)}
        return {w for w in words if len(w) > 2} - _HONOR_STOP - _SIGNING_STOP - _NOT_SURNAMES - _HEADLINE_WORDS \
            - _TEAM_STOP - _NOT_NAMES
    return bool(names(title) & names(posted_title))


# a numbered seat is one race: Nov 25, the Fort Worth Report's "Texas Supreme Court mulls candidate's eligibility in House 93 race"
# came the morning after FOX 4's "Texas House District 93 winner remains unknown amid eligibility dispute" went out. Until there
# is a decision (a ruling, a winner certified or sworn in, a concession), it is the same news.
_SEAT_RE = re.compile(r"\b(?:(?:texas\s+)?(?:house|senate)\s+(?:district\s+)?|(?:hd|sd)\s*-?\s*|district\s+|precinct\s+|place\s+|"
                      r"ward\s+|seat\s+)(\d{1,3})\b", re.I)
_CONTEST_RE = re.compile(r"\b(?:eligib\w*|recount|runoff|race|election|results?|winner|dispute|challenged?|challenges|contest(?:ed|s)?|"
                         r"ballots?|votes?|candidates?)\b", re.I)
_DECISION_RE = re.compile(r"\b(?:rules?|ruled|ruling|decides?|decided|decision|orders?|ordered|declares?|declared|certif\w*|sworn|"
                          r"swears|concedes?|conceded|wins|won|dismiss\w*|rejects?|rejected|upholds?|upheld|overturns?|overturned|"
                          r"disqualif\w*|ineligible|eligible to serve)\b", re.I)


def _seat_keys(text: str) -> set[tuple[str, str]]:
    keys = set()
    for m in _SEAT_RE.finditer(text or ""):
        word = m.group(0).lower()
        kind = "senate" if ("senate" in word or word.startswith("sd")) else "house" if ("house" in word or word.startswith("hd")) else "seat"
        keys.add((kind, m.group(1)))
    return keys


# Nov 25: WFAA's "What is Weatherford Aerospace?" came an hour after "Residents told to shelter in place as crews respond to a fire
# at Weatherford Aerospace" went out, and its lead only restated the fire
_EXPLAINER_RE = re.compile(r"^[\"'“‘]?(?:what is|what are|who is|who are|what we know|what to know|here's what|here’s what|"
                           r"everything (?:we know|to know)|what happened)\b", re.I)
_PROPER_RUN_RE = re.compile(r"\b([A-Z][A-Za-z&'’.-]+(?:\s+[A-Z][A-Za-z&'’.-]+)+)\b")


# Nov 25: WFAA's YouTube "A fire was reported at Weatherford Aerospace on West 3rd Street in Weatherford, officials said" came two
# hours after "Residents told to shelter in place as crews respond to a fire at Weatherford Aerospace" went out
_INCIDENT_RE = re.compile(r"\b(fire|fires|blaze|explosion|blast|shooting|stabbing|crash|wreck|standoff|flood|flooding|collapse|"
                          r"chemical leak|gas leak|hazmat|evacuation|shelter in place|shelter-in-place)\b", re.I)


_FOLLOW_UP_RE = re.compile(r"\b(cause|caused|rebuild|rebuilds|reopen|reopens|reopened|killed|dead|dies|died|death|injured|hurt|"
                           r"arrest|arrested|charged|identified|lawsuit|sues|sued|investigation finds|fined|cited|layoffs?|"
                           r"lifted|all clear|contained|under control|extinguished)\b", re.I)


def same_incident(title: str, summary: str, posted_title: str) -> bool:
    """Two headlines about one incident at one named place: they share a multi-word proper name and an incident word, and
    the newer one reports nothing the first did not (a cause, a death, an arrest, the all-clear is news)."""
    a, b = _INCIDENT_RE.findall(title or ""), _INCIDENT_RE.findall(posted_title or "")
    if not a or not b:
        return False
    new_facts = {w.lower() for w in _FOLLOW_UP_RE.findall(title or "")} - {w.lower() for w in _FOLLOW_UP_RE.findall(posted_title or "")}
    if new_facts:
        return False
    names = [n.lower() for n in _PROPER_RUN_RE.findall(title or "") if n.split()[0].lower() not in ("a", "an", "the", "what", "who")]
    # Nov 28, render 345: "Chris Bosh's Texas home burns in massive fire" ran "Chris Bosh's Texas" together, so it missed
    # "Fire burns at mansion linked to NBA star Chris Bosh" (posted 10:18 am): a possessive ends a name
    names = [part.strip() for n in names for part in re.split(r"['’]s\b", n)]
    names = [n for n in names if len(n.split()) >= 2 and n not in ("fort worth", "north texas", "tarrant county", "dallas county")]
    return any(n in (posted_title or "").lower() for n in names)


# Nov 28, render 342: CBS News Texas's "Arlington shooting leaves teen dead, police report" (1:16 p.m.) came seven hours after
# WFAA's "Arlington police investigating fatal apartment complex shooting, officials say" went out: one city, one kind of
# incident, a death in both, and the newer headline reports no arrest, no charge and no name
_DEATH_RE = re.compile(r"\b(?:dead|killed|kills|fatal|fatally|deadly|dies|died|death|homicide|murder(?:ed)?|slain)\b", re.I)
_NEWER_FACT_RE = re.compile(r"\b(?:arrest(?:ed|s)?|charged|charges|identif(?:y|ies|ied)|names?d?|in custody|surrender(?:s|ed)?|indicted|"
                            r"suspect (?:sought|wanted)|second|another|2nd|again)\b", re.I)
# Dec 12, render 791: CBS's "Teen killed, another wounded after shooting in Fort Worth, police say" (7:26 am) waited behind the
# crime cap after WFAA's "17-year-old killed in Fort Worth in shooting following an argument. Police searching for suspect" went
# out at 11:25: both are the Hardy Street shooting, but "another" read as a newer fact. A second victim hurt in the same shooting
# ("one killed, another wounded") is the incident itself; another death, another shooting or another arrest is still news
_CO_VICTIM_RE = re.compile(r"\b(?:another|(?:a\s+)?second|2nd)\s+(?:(?:person|man|woman|teen|teenager|boy|girl|child|juvenile|minor|"
                           r"victim|driver|passenger|officer|student)\s+)?(?:was\s+|is\s+)?(?:wounded|injured|hurt|hospitalized|shot)\b",
                           re.I)


def _newer_fact(title: str) -> bool:
    """An arrest, a charge, a name, a second incident: the headline tells something a first report did not."""
    return bool(_NEWER_FACT_RE.search(_CO_VICTIM_RE.sub(" ", title or "")))
_INCIDENT_CITIES = ("fort worth", "arlington", "grand prairie", "mansfield", "burleson", "keller", "hurst", "euless", "bedford",
                    "haltom city", "north richland hills", "richland hills", "watauga", "saginaw", "lake worth", "white settlement",
                    "benbrook", "crowley", "kennedale", "forest hill", "everman", "azle", "southlake", "grapevine", "colleyville",
                    "weatherford", "cleburne", "denton", "dallas", "irving", "garland", "mesquite", "plano", "frisco", "mckinney",
                    # the rest of the Metroplex the stations cover (Nov 30: "Dallas man arrested ... in Prosper" read as Dallas);
                    # suburbs named like first names or common surnames (Justin, Anna, Joshua, Addison, Lancaster, Wylie) stay out
                    "prosper", "allen", "richardson", "carrollton", "lewisville", "flower mound", "coppell", "rowlett", "rockwall",
                    "little elm", "the colony", "sachse", "farmers branch", "balch springs", "duncanville", "desoto", "cedar hill",
                    "midlothian", "waxahachie", "red oak", "glenn heights", "roanoke", "trophy club", "haslet", "aledo",
                    "willow park", "granbury", "springtown", "decatur", "celina", "forney", "university park", "highland park")
# Dec 29, renders 1416-1417: a person on foot hit or killed by a vehicle is a crash, however the headline puts it: FOX 4's
# "Mansfield pedestrian killed after being hit by multiple cars on US 287", and CBS News Texas's "3 cars fatally hit man on North
# Texas highway, police say", drafted for 8:56 am under the library's Dallas skyline two hours after the 6:51 post of the same
# death. Never a bullet, a storm or lightning: a vehicle does the hitting
_VEHICLE_WORDS = (r"(?:cars?|vehicles?|trucks?|pickups?|pickup trucks?|SUVs?|vans?|bus(?:es)?|trains?|18-wheelers?|semis?|"
                  r"semi-trucks?|tractor-trailers?|drivers?|motorists?)")
VEHICLE_HIT_RE = re.compile(
    r"\bpedestrians?\s+(?:(?:was|were|is|are)\s+)?(?:killed|dies|died|dead|struck|hit|run over)\b|"
    r"\b(?:hit|struck|run over|mowed down)\s+(?:and killed\s+)?by\s+(?:(?:an?|the|multiple|several|two|three|\d+)\s+)?"
    r"(?:[\w-]+\s+)?" + _VEHICLE_WORDS + r"\b|"
    r"\b" + _VEHICLE_WORDS + r"\s+(?:\w+ly\s+)?(?:hits?|struck|strikes?|kill(?:s|ed)?|runs? over|ran over|mow(?:s|ed)? down)\s+"
    r"(?:an?\s+|the\s+)?(?:[\w-]+\s+)?(?:m[ae]n|wom[ae]n|pedestrians?|person|people|child(?:ren)?|boys?|girls?|teens?|"
    r"teenagers?|cyclists?|bicyclists?|joggers?|walkers?|toddlers?)\b", re.I)
# a disabled, broken-down or stalled car, or one being pushed: a death there is a road death (render 1427)
DISABLED_VEHICLE_RE = re.compile(r"\b(?:disabled|broken[- ]down|stalled|stranded)\s+(?:car|vehicle|truck|pickup|suv|van|semi|"
                                 r"18-wheeler)s?\b|"
                                 r"\bpush(?:es|ed|ing)?\s+(?:(?:his|her|their|a|an|the)\s+)?(?:own\s+)?"
                                 r"(?:car|vehicle|truck|pickup|suv|van)s?\b", re.I)


def vehicle_hit(title: str) -> bool:
    """'3 cars fatally hit man on North Texas highway': a person on foot or on a bike hit or killed by a vehicle, which is a
    crash (and a happening, whose picture is of it or none) however the headline puts it (renders 1416-1417)."""
    return bool(VEHICLE_HIT_RE.search(title or ""))


# Dec 30, render 1455: FOX 4's "18-wheeler hauling Pepsi strikes bridge on I-30 in downtown Dallas, injuring driver and slowing
# traffic" was no happening ("crash" is not in it, and vehicle_hit wants a person struck), so it was drafted with Commons'
# Pepsi-Cola sign in Long Island City, New York, for the truck's load. A vehicle that strikes, hits or rams a bridge, a pole, a
# building or another vehicle, or that slams, plows, careens or barrels into something, is a crash however the headline puts it.
# "Drivers hit the road", "truck maker strikes a deal" and "trucks hit the stores' shelves" strike nothing a crash does
_STRUCK_THINGS = (r"(?:bridges?|overpass(?:es)?|underpass(?:es)?|(?:utility |power |light |telephone |traffic )?poles?|trees?|"
                  r"walls?|barriers?|guardrails?|railings?|medians?|signs?|overhead signs?|buildings?|homes?|houses?|"
                  r"apartments?|fences?|(?:fire )?hydrants?|gas pumps?|cars?|vehicles?|trucks?|pickups?|SUVs?|buses|bus|trains?|"
                  r"semis?|18-wheelers?|tractor-trailers?|(?:patrol|squad|police) cars?|cruisers?|ambulances?|fire trucks?|"
                  r"motorcycles?|bicycles?|cyclists?)")
_STRIKING_VEHICLES = (r"(?:cars?|vehicles?|trucks?|pickups?|pickup trucks?|SUVs?|vans?|bus(?:es)?|trains?|18-wheelers?|semis?|"
                      r"semi-trucks?|semi-trailers?|tractor-trailers?|big rigs?|tankers?|(?:dump|box|garbage|delivery|tow|cement|"
                      r"fuel|tanker|moving|work|utility) trucks?)")
VEHICLE_STRIKE_RE = re.compile(
    r"\b" + _STRIKING_VEHICLES + r"\b(?:\s+(?!(?:convictions?|rulings?|verdicts?|sentences?|bans?|rules?|laws?|orders?|"
    r"decisions?|cases?|charges?|licen[cs]es?|permits?|contracts?|sales|prices|ridership|thefts?)\b)[\w'’&.-]+){0,4}?\s+"
    r"(?:(?:hits?|strikes?|struck|rams?|rammed|clips?|clipped|sideswipes?|sideswiped)\s+(?:an?\s+|the\s+)?"
    r"(?:[\w'’-]+\s+){0,2}?" + _STRUCK_THINGS + r"|"
    r"(?:slam(?:s|med)?|plow(?:s|ed)?|smash(?:es|ed)?|careen(?:s|ed)?|barrel(?:s|ed|led)?|plunge[sd]?|tumble[sd]?|"
    r"crash(?:es|ed)?|veer(?:s|ed)?)\s+(?:into|through|off)|overturn(?:s|ed)?|flip(?:s|ped)? over|jackknif(?:es|ed))\b",
    re.I)


def vehicle_strike(title: str) -> bool:
    """'18-wheeler hauling Pepsi strikes bridge on I-30': a vehicle that strikes or slams into something is a crash, a happening
    whose picture is of it or none (render 1455)."""
    return bool(VEHICLE_STRIKE_RE.search(title or ""))


# Dec 13, render 815: FOX 4's "Teen charged with murder of 17-year-old girl after opening fire on vehicle in Fort Worth" was a
# fire to the incident kinds and no shooting: opening or returning fire is a shooting, and a fire only when nobody did
# Dec 20, render 1087: NBC 5's "Argument between two men ends in fatal Fort Worth shooting" was drafted 40 minutes after FOX 4's
# "Man dead after two men pull guns during east Fort Worth altercation, police say" went out: one Avenue H shooting, and "pull
# guns" was no kind of incident, so the deadly-incident match never joined them. Guns pulled are a shooting; and NBC 5's "3 dead
# after pickup truck crashes into tree ..." was no crash ("crashes"): a kind is read in its other forms too
_INCIDENT_KINDS = (("shooting", re.compile(r"\b(?:shooting|shot|gunfire|gunman|(?:open|return)(?:s|ed|ing)? fire|"
                                           r"pull(?:s|ed|ing)? (?:out )?(?:a |their |his |her )?guns?|guns? drawn)\b", re.I)),
                   # Dec 9, render 680: CBS Texas's YouTube "Deadly fight with "cutting instrument" reported at Fort Worth bar"
                   # was drafted for 7:17 am after FOX 4's "1 dead, 2 injured after stabbing inside Fort Worth bar restroom"
                   # went out at 6:27: police words for a blade are a stabbing too
                   # Dec 29, render 1423: FOX 4's "Woman pretending to be DoorDash driver stabs Fort Worth employee in the
                   # forehead, police say" was no stabbing ("stabs"): the verb is the kind too, but "takes a stab at" is not
                   ("stabbing", re.compile(r"\b(?:stabbings?|stabbed|stabs(?!\s+at\b)|stab wounds?|cutting instrument|"
                                           r"sharp(?:-edged)? weapon|knife attack)\b", re.I)),
                   # Dec 29, render 1416: FOX 4's "Mansfield pedestrian killed after being hit by multiple cars on US 287" was
                   # drafted for 8:56 am, two hours after NBC 5's "Pedestrian killed on Mansfield Highway Monday night" went out
                   # (6:51; "an adult man was hit and killed on southbound U.S. 287"): neither headline says "crash", and the
                   # deadly-incident match found no kind of incident in either. A pedestrian hit or killed by a vehicle is a crash
                   # Dec 29, render 1427: FOX 4's "Driver killed while trying to push broken-down car off Sam Rayburn Tollway in
                   # Allen" says no "crash" either; a death at a broken-down car, or while pushing one, is a crash
                   ("crash", re.compile(r"\b(?:crash(?:es|ed)?|wrecks?|wrecked|collisions?|hit-and-run)\b|" + VEHICLE_HIT_RE.pattern +
                                        "|" + DISABLED_VEHICLE_RE.pattern, re.I)),
                   ("fire", re.compile(r"\b(?<!open )(?<!opens )(?<!opened )(?<!opening )(?<!return )(?<!returns )(?<!returned )"
                                       r"(?<!returning )(?:fire|blaze)\b", re.I)))


def _incident_city(title: str) -> str | None:
    low = _plain(title or "")
    return next((c for c in sorted(_INCIDENT_CITIES, key=len, reverse=True)
                 if re.search(r"(?<![\w])" + re.escape(c) + r"(?![\w])", low)), None)


# Dec 26, render 1311: WFAA's "Fort Worth woman shot by Decatur police officer during traffic stop, department says" was drafted
# for 1:25 pm with its feed's only sentence, "A 36-year-old Fort Worth woman, allegedly armed with a knife, is in critical
# condition after being shot by a Decatur police officer on Highway 81." CBS News Texas's account of the same shooting, in the
# same render, read "Police say she is now in stable condition with non-life-threatening injuries.": a hurt person's condition
# is the hour a story was written, and the station's sentence was the morning's. A caption that tells a condition which another
# account of the same incident says has since changed (now stable, later died) waits until the accounts agree. A death the
# caption tells is not undone by another account's condition
_CONDITION_RE = re.compile(r"\b(?:(critical|serious|grave|stable|fair|good)\s+condition|(non-?\s?life-threatening|life-threatening)\b)",
                           re.I)
_DIED_RE = re.compile(r"\b(?:(?:later|since|has|have|had|then)\s+died|died\s+(?:at|in)\s+(?:a|an|the)\s+(?:local\s+)?hospital|"
                      r"succumbed|(?:was|were)\s+pronounced\s+dead)\b", re.I)
_UPDATE_RE = re.compile(r"\b(?:now|later|since|updated?|upgraded|downgraded)\b", re.I)
_HURT_PERSON_RE = re.compile(r"\b(?:wom[ae]n|m[ae]n|teens?|teenagers?|boys?|girls?|child(?:ren)?|toddlers?|infants?|bab(?:y|ies)|"
                             r"officers?|deput(?:y|ies)|troopers?|drivers?|passengers?|pedestrians?|cyclists?|motorcyclists?|"
                             r"students?|suspects?|victims?|firefighters?|residents?)\b", re.I)
_PERSON_SINGULAR = {"women": "woman", "men": "man", "children": "child", "babies": "baby", "deputies": "deputy"}
_SHOOT_RE = re.compile(r"\bshoots?\b", re.I)          # "Decatur police shoot, wound woman ...": the verb is a shooting too


def _condition_class(text: str) -> str | None:
    """'dead', 'grave' (critical, serious, life-threatening) or 'mild' (stable, fair, good, not life-threatening)."""
    if _DIED_RE.search(text or ""):
        return "dead"
    m = _CONDITION_RE.search(text or "")
    if not m:
        return None
    word = (m.group(1) or m.group(2) or "").lower()
    if word.startswith("non"):
        return "mild"
    return "grave" if word in ("critical", "serious", "grave", "life-threatening") else "mild"


def _later_condition(text: str) -> tuple[str, str] | None:
    """(class, sentence) for a sentence that tells a condition as news since ("is now in stable condition", "later died")."""
    for sentence in re.split(r"(?<=[.!?])\s+", text or ""):
        if _UPDATE_RE.search(sentence) or _DIED_RE.search(sentence):
            cls = _condition_class(sentence)
            if cls:
                return cls, sentence.strip()
    return None


def _hurt_incident(text: str) -> tuple[set[str], set[str], set[str]]:
    """The places, incident kinds and people a text names."""
    low = _plain(text)
    places = {c for c in _INCIDENT_CITIES if re.search(r"(?<![\w])" + re.escape(c) + r"(?![\w])", low)}
    kinds = {kind for kind, rx in _INCIDENT_KINDS if rx.search(text or "")} | ({"shooting"} if _SHOOT_RE.search(text or "") else set())
    people = set()
    for w in _HURT_PERSON_RE.findall(text or ""):
        w = w.lower()
        people.add(_PERSON_SINGULAR.get(w, w[:-1] if w.endswith("s") else w))
    return places, kinds, people


def changed_condition(caption: str, story: Story, others) -> str:
    """'<outlet>: <sentence>' when another account of the same incident in the run says the hurt person's condition has since
    changed from the one the caption tells (render 1311); '' when the accounts agree, the caption tells no condition or a
    death, or the other story is another incident (another place, another kind of incident, other people)."""
    told = _condition_class(caption)
    if told in (None, "dead"):
        return ""
    places, kinds, people = _hurt_incident(f"{story.title}. {story.summary or ''} {caption}")
    if not (places and kinds and people):
        return ""
    for other in others or ():
        if other is story or other.id == story.id:
            continue
        later = _later_condition(other.summary or "") or _later_condition(other.title or "")
        if not later or later[0] == told:
            continue
        o_places, o_kinds, o_people = _hurt_incident(f"{other.title}. {other.summary or ''}")
        if places & o_places and kinds & o_kinds and people & o_people:
            return f"{other.source}: {later[1]}"
    return ""


# Dec 3, render 480: WFAA's "TJPW is bringing Japanese women's pro wrestling action back to North Texas" played two nights in
# Houston and one in Forney: "North Texas" in the headline is not Fort Worth. A show whose lead puts it in other cities and
# never in Tarrant County is those cities' calendar.
_TARRANT_SIDE = ("fort worth", "tarrant", "arlington", "grand prairie", "mansfield", "burleson", "keller", "hurst", "euless",
                 "bedford", "haltom city", "north richland hills", "richland hills", "watauga", "saginaw", "lake worth",
                 "white settlement", "benbrook", "crowley", "kennedale", "forest hill", "everman", "azle", "southlake", "grapevine",
                 "colleyville", "weatherford", "cleburne", "roanoke", "trophy club", "haslet", "aledo", "willow park", "granbury",
                 "springtown", "westlake", "stockyards", "dickies arena", "will rogers", "texas motor speedway", "at&t stadium",
                 "globe life", "choctaw stadium")
_ELSEWHERE_CITIES = tuple(dict.fromkeys(c for c in _INCIDENT_CITIES + OTHER_METROS if c not in _TARRANT_SIDE))
_IN_ELSEWHERE_RE = re.compile(r"\bin (?:downtown |north |south |east |west )?(?:"
                              + "|".join(re.escape(c) for c in sorted(_ELSEWHERE_CITIES, key=len, reverse=True)) + r")\b")
# Dec 15, render 886: KENS 5's "800-year-old St. Francis relic makes only Texas stop at Mission San José" ("The relic's first
# journey outside Italy brings it to San Antonio Dec. 16–20") passed as Texas news: a visit that comes to another city is
# that city's calendar, said with "to" as often as "in"
_COMES_TO_ELSEWHERE_RE = re.compile(r"\b(?:brings? (?:[\w'’-]+ ){0,3}to|comes? to|coming to|stops? in|on display in|"
                                    r"makes? (?:[\w'’-]+ ){0,3}stops? in) (?:downtown )?(?:"
                                    + "|".join(re.escape(c) for c in sorted(_ELSEWHERE_CITIES, key=len, reverse=True)) + r")\b")


# Dec 24, render 1245: NBC 5's "North Texans replace more than 1,000 stolen gifts in just one day" ("Dallas International Street
# Church has enough gifts for up to 2,500 children after North Texans rallied ...") passed as Texas news: its lead puts it at a
# Dallas church by the church's own name, never "in Dallas". A church, a ministry, a shelter, a zoo or a district named for
# another city is that city's (proper names only: "Dallas Cowboys star visits church" names no Dallas church)
_INSTITUTION_ELSEWHERE_RE = re.compile(r"\b(?i:" + "|".join(re.escape(c) for c in sorted(_ELSEWHERE_CITIES, key=len, reverse=True))
                                       + r")\s+(?:[A-Z][\w'’.&-]*\s+){0,3}?(?:Church|Ministry|Ministries|Mosque|Temple|Synagogue|"
                                       r"Cathedral|Parish|Mission|Food Bank|Food Pantry|Shelter|Zoo|Museum|Library|ISD)\b")


# Dec 25, render 1278: NBC 5's "North Texas estate sale draws hundreds, revealing a story of love, loss and healing" ("A Cedar Hill
# couple is sharing the heartbreaking reason behind their decision to part with years of belongings ... Videos showing items for
# sale inside a sprawling Cedar Hill home ...") passed as DFW news: its lead puts the sale at a Cedar Hill couple's home, never "in
# Cedar Hill". The household a story is about, named by its town ("a Cedar Hill couple", "a Rowlett family's home"), sets the story
# in that town. A town that is also a surname or a word ("the Allen family", "an Irving home") is no place here
@functools.lru_cache(maxsize=1)
def _household_elsewhere_re() -> re.Pattern:
    towns = sorted((c for c in _ELSEWHERE_CITIES if c not in AMBIGUOUS_PLACES), key=len, reverse=True)
    return re.compile(r"(?<![\w])(?:" + "|".join(re.escape(c) for c in towns) + r")(?:-area)? "
                      r"(?:couples?|famil(?:y|ies)|homes?|homeowners?|households?|residents?)\b")


def event_held_elsewhere(title: str, summary: str = "") -> bool:
    """The headline and lead set the show in other cities and never in Tarrant County."""
    raw = unicodedata.normalize("NFKC", f"{title or ''} {(summary or '')[:700]}")
    text = _plain(raw)
    if any(re.search(r"(?<![\w])" + re.escape(p) + r"(?![\w])", text) for p in _TARRANT_SIDE):
        return False
    return bool(_IN_ELSEWHERE_RE.search(text) or _COMES_TO_ELSEWHERE_RE.search(text) or _INSTITUTION_ELSEWHERE_RE.search(raw)
                or _household_elsewhere_re().search(text))


# Nov 30, render 397: CBS Texas's "Search ongoing for deadly Arlington shooting suspect" ("police continue to look for who killed
# a 15-year-old boy") came two days after "Arlington police investigating fatal apartment complex shooting" went out: a story
# that says the search goes on is about an earlier incident, however long ago, and adds nothing until there is an arrest
ONGOING_RE = re.compile(r"\b(?:search(?:es)? (?:is |are )?(?:ongoing|continues?)|search ongoing|continu(?:e|es|ing) to (?:look|search|"
                        r"investigate|hunt)|still (?:searching|looking|investigating|at large)|remains? (?:at large|on the run)|"
                        r"no arrests?(?: (?:have|has) been)? (?:made|yet)|investigation (?:is )?ongoing|investigation continues)\b", re.I)


# Nov 30, render 398: CBS News Texas's "Fort Worth narcotics officer facing drug charges in Parker County, department reports" came
# the day after WFAA's "Fort Worth narcotics officer arrested for possession of controlled substance, officials say" went out: the
# officer is named only in the leads, so a name match never saw them as one arrest
_CHARGED_RE = re.compile(r"\b(?:arrested|arrest|charged|charges|indicted|booked|accused|jailed)\b", re.I)
_ROLE_RE = re.compile(r"\b([a-z’'-]+)\s+(officer|deputy|trooper|detective|sergeant|teacher|coach|principal|firefighter|pastor|nurse|"
                      r"councilman|councilwoman|judge|constable|jailer|guard|employee|official|player|athlete|quarterback|"
                      r"receiver|lineman|linebacker|pitcher)\b", re.I)
_GENERIC_ROLE_WORDS = {"police", "a", "an", "the", "former", "off-duty", "fort", "worth", "city", "county", "school", "isd", "local",
                       "another", "second", "veteran", "longtime", "texas", "dallas", "arlington"}


def same_charged_person(title: str, summary: str, posted_title: str) -> bool:
    """Two headlines that report the arrest or charges of the same person, described by the same specific role in the same
    city ("Fort Worth narcotics officer"): one arrest, told twice."""
    if not (_CHARGED_RE.search(title or "") and _CHARGED_RE.search(posted_title or "")):
        return False
    city = _incident_city(title)
    if not city or city != _incident_city(posted_title):
        # Nov 30, render 422: WFAA's "Grand jury indicts former TCU player accused of aggravated assault against teammate" came
        # eight hours after NBC 5's "Fmr. TCU player indicted for allegedly hitting teammate in head after practice": a team
        # names the place when no city does
        if city or _incident_city(posted_title) or not (_named_teams(title) & _named_teams(posted_title)):
            return False
    visitor = _visitor(title)
    if visitor and visitor == _visitor(posted_title):
        return True

    def roles(text: str) -> set[str]:
        return {f"{m.group(1).lower()} {m.group(2).lower()}" for m in _ROLE_RE.finditer(text or "")
                if m.group(1).lower() not in _GENERIC_ROLE_WORDS}
    return bool(roles(title) & roles(posted_title))


# Nov 30, render 403: "Dallas man arrested after allegedly arranging to meet 15-year-old in Prosper" was held by the crime cap for
# the next day, after "Dallas man arrested on felony online solicitation charge after Prosper police track vehicle with drone"
# went out that morning: someone from one city arrested in another, the same two cities in both headlines, is one arrest. A
# "Fort Worth man" arrested in Fort Worth names one city only, and two of those in two days are often two people.
_RESIDENT_RE = re.compile(r"(?<![\w])(" + "|".join(re.escape(c) for c in sorted(_INCIDENT_CITIES, key=len, reverse=True)) +
                          r")\s+(?:man|woman|teen|teenager|boy|girl|couple|mother|father|mom|dad|resident|men|women|teens)\b")


def _visitor(title: str) -> tuple[str, str] | None:
    """(home city, other city) for a headline about someone from one city in another ("Dallas man ... in Prosper")."""
    low = _plain(title or "")
    m = _RESIDENT_RE.search(low)
    if not m:
        return None
    home = m.group(1)
    rest = low[:m.start()] + " " + low[m.end():]
    other = next((c for c in sorted(_INCIDENT_CITIES, key=len, reverse=True)
                  if c != home and c not in home and re.search(r"(?<![\w])" + re.escape(c) + r"(?![\w])", rest)), None)
    return (home, other) if other else None


_INCIDENT_REGION_RE = re.compile(r"\b(?:north texas|north central texas|dfw|d-fw|metroplex|tarrant county)\b", re.I)


def _region_headline(title: str) -> bool:
    """A headline that names no city but the region ("on North Texas highway")."""
    return not _incident_city(title) and bool(_INCIDENT_REGION_RE.search(title or ""))


def _link_slug_words(url: str) -> str:
    """The words of a link's article slug: the path segment with the most words of letters ("/article/traffic/allen-121-crash-
    texas/287-323c33e6-..." gives "allen 121 crash texas"), never the host or a section above it ("/dallas-county/")."""
    path = urlsplit(url or "").path
    segments = [s for s in path.split("/") if s]
    if not segments:
        return ""
    best = max(segments, key=lambda s: sum(1 for w in re.split(r"[-_.]+", s) if w.isalpha()))
    return " ".join(w for w in re.split(r"[-_.]+", best) if w)


def _story_city(title: str, summary: str = "", url: str = "") -> str | None:
    """The city a story's headline names. A headline that names no city but the region takes the city its story's opening
    names, or else the city its link's slug names."""
    city = _incident_city(title)
    if city or not _region_headline(title):
        return city
    # Dec 29, render 1417: CBS News Texas's "3 cars fatally hit man on North Texas highway, police say" named the region only,
    # and its lead the city ("The Mansfield Police Department is investigating ...")
    # Dec 29, render 1427: WFAA's "1 killed, 4 injured in crash on North Texas highway, officials say" came with one sentence,
    # "A man was attempting to push his disabled car to the shoulder when he was hit by another vehicle.", and the link
    # ".../article/traffic/allen-121-crash-texas/...": the station's slug names the city its headline leaves out
    return _incident_city((summary or "")[:400]) or _incident_city(_link_slug_words(url))


def same_fatal_incident(title: str, summary: str, posted_title: str, url: str = "") -> bool:
    """One deadly incident told twice: the same city and the same kind of incident, a death in both headlines, and nothing
    newer in the second (an arrest, a charge, a name, a second incident). The pipeline checks it over 18 hours only, since
    a city can have two such incidents in two days."""
    city = _story_city(title, summary, url)
    if not city or city != _incident_city(posted_title):
        return False
    kinds = [k for k, rx in _INCIDENT_KINDS if rx.search(title or "")]
    if not kinds or not any(_INCIDENT_KINDS[[k for k, _ in _INCIDENT_KINDS].index(k)][1].search(posted_title or "") for k in kinds):
        return False
    if not (_DEATH_RE.search(title or "") and _DEATH_RE.search(posted_title or "")):
        return False
    # (a second victim hurt in the same shooting is not newer: render 791; nor the arrest the post already reported: render 815)
    return not _newer_fact(title) or _same_arrest(title, posted_title)


# Dec 13, render 815: WFAA's YouTube "Juvenile arrested in connection to deadly shooting in Fort Worth" was drafted for 6:55 am,
# twenty-five minutes after FOX 4's "Teen charged with murder of 17-year-old girl after opening fire on vehicle in Fort Worth,
# police say" went out on the same Hardy Street shooting: the arrest read as a newer fact. An arrest or a charge is news only
# when the post did not report one; the same kind of person arrested or charged in both headlines, and nothing else new, is
# the arrest we posted
_ACCUSED_WHO = (("man", re.compile(r"\bm[ae]n\b", re.I)), ("woman", re.compile(r"\bwom[ae]n\b", re.I)))
_ACCUSED_SKIP = {"is", "was", "are", "were", "been", "be", "being", "has", "have", "had", "now", "later", "also", "formally",
                 "officially", "then"}
_ARRESTING_RE = re.compile(r"^(?:police|officers?|deputies|authorities|officials|investigators|detectives|troopers|marshals|"
                           r"sheriff|pd|fwpd|feds|fbi|agents)$", re.I)


def _accused_groups(title: str) -> set[str]:
    """The kinds of people a headline says were arrested or charged: the word ahead of the arrest ("Teen charged ...",
    "Juvenile arrested ..."), or the words after it when the police made it ("Police arrest teen ...")."""
    m = _CHARGED_RE.search(title or "")
    if not m:
        return set()
    groups = _WHO_GROUPS + _ACCUSED_WHO
    before = [w for w in re.findall(r"[\w’'-]+", title[:m.start()]) if w.lower() not in _ACCUSED_SKIP]
    # Dec 13, render 818: NBC 5's "Teen suspect arrested in fatal Fort Worth shooting that killed teen girl" waited on the crime
    # cap, one pace fill away from going out after FOX 4's "Teen charged with murder of 17-year-old girl ..." (6:30 am): the
    # suspect is the kind of person the word ahead of it says. Two suspects ("Teen suspects arrested") stay news
    if len(before) > 1 and before[-1].lower() == "suspect":
        before = before[:-1]
    if before and not _ARRESTING_RE.match(before[-1]):
        # "Teen's mother charged" accuses the mother, never the teen
        return {g for g, rx in groups if rx.search(before[-1]) and not re.search(r"['’]s$", before[-1])}
    after = re.findall(r"[\w’'-]+", title[m.end():])[:2]
    return {g for g, rx in groups if any(rx.search(w) for w in after)}


def _same_arrest(title: str, posted_title: str) -> bool:
    """The newer headline's arrest or charge is the one the posted headline reported: the same kind of person arrested or
    charged in both, and nothing else new (a second arrest, a name, another incident)."""
    accused = _accused_groups(title)
    if not accused or not accused & _accused_groups(posted_title):
        return False
    rest = _CHARGED_RE.sub(" ", _CO_VICTIM_RE.sub(" ", title or ""))
    return not _NEWER_FACT_RE.search(rest)


# Dec 7, render 636: NBC 5's "Teen killed in suspected Fort Worth street racing crash days before 20th birthday" was drafted for
# 7:00 pm after the same Liberty Way death had gone out twice: FOX 4's "Spectator watching street race killed in North Fort Worth
# hit-and-run crash" (Dec 6, 12:25 pm) and CBS's "Pedestrian killed in street racing incident, Fort Worth police say" (10:27 pm).
# A "street racing incident" was no crash to the deadly-incident match, and its 18 hours had passed by the third write-up. A
# street-racing death, a wrong-way crash, a murder-suicide or a plane crash is rare enough that two in one city inside the
# 48-hour window are one, unless the newer headline reports an arrest, a charge or a name
_RARE_FATAL_KINDS = (("street racing", re.compile(r"\b(?:street|drag)[- ]?rac(?:e|es|ing|ers?)\b", re.I)),
                     ("wrong-way", re.compile(r"\bwrong[- ]way\b", re.I)),
                     ("murder-suicide", re.compile(r"\bmurder[- ]suicide\b", re.I)),
                     ("plane crash", re.compile(r"\b(?:plane|aircraft|helicopter|jet)\s+(?:crash(?:es|ed)?|went down)\b", re.I)),
                     # Dec 28, render 1388: FOX 4's "Man dies after barricading himself inside burning Dallas motel room,
                     # officials say" came 13 hours after WFAA's "1 man killed in Dallas motel fire, officials say" went out
                     # (9:04 pm): one Sunday fire, and the fire match wants three of the posted headline's own words, which so
                     # short a headline does not have. A deadly fire at a motel or a hotel is rare enough that two in one city
                     # inside the 48-hour window are one
                     ("lodging fire", re.compile(r"\b(?:motels?|hotels?)(?:\s+rooms?)?\s+fires?\b|"
                                                 r"\bfires?\s+(?:at|in|inside)\s+(?:an?\s+|the\s+)?(?:[\w'&.-]+\s+){0,3}?(?:motels?|hotels?)\b|"
                                                 r"(?<![\w-])burning\s+(?:[\w'&.-]+\s+){0,3}?(?:motels?|hotels?)\b", re.I)),
                     # Dec 29, render 1427: WFAA's "1 killed, 4 injured in crash on North Texas highway, officials say" ("A man
                     # was attempting to push his disabled car to the shoulder when he was hit by another vehicle.") waited only
                     # on the day's DFW share, four hours after FOX 4's "Driver killed while trying to push broken-down car off
                     # Sam Rayburn Tollway in Allen" went out (1:56 pm): one SH 121 crash, and no repeat check joined them (the
                     # headline names the region, its sentence no city, and the posted headline says no "crash"). A death at a
                     # disabled, broken-down or stalled car, or while pushing one, is rare enough that two in one city inside the
                     # 48-hour window are one
                     ("disabled vehicle", DISABLED_VEHICLE_RE))


def same_rare_fatal_incident(title: str, summary: str, posted_title: str, url: str = "") -> bool:
    """One rare deadly incident (a street race, a wrong-way crash, a murder-suicide, a plane crash, a death at a disabled car) in
    one city, told again with nothing newer in the headline. A headline that names only the region takes its city from the
    story's opening or its link, and its kind of incident from its opening too: such a headline leaves both to the story."""
    city = _story_city(title, summary, url)
    if not city or city != _incident_city(posted_title):
        return False
    told = f"{title or ''} {(summary or '')[:400]}" if _region_headline(title) else (title or "")
    if not any(rx.search(told) and rx.search(posted_title or "") for _, rx in _RARE_FATAL_KINDS):
        return False
    if not (_DEATH_RE.search(title or "") and _DEATH_RE.search(posted_title or "")):
        return False
    return not _newer_fact(title)


# Dec 31, render 1475: NBC 5's "Third girl, 11, dies days after Forney Christmas Eve house fire" and CBS News Texas's
# "11-year-old dies days after Christmas Eve fire killed her two older sisters in Kaufman County" were drafted in one render for
# 6:52 and 7:17 am: one girl's death, told by two outlets. No repeat check joined them: the fire match wants a city both
# headlines name (CBS names the county, NBC the town in it), the deadly-incident match a city in each, and the two share too
# few words for the same-story match. A later death in a fire, a crash or a shooting (one who "dies days after", a "third"
# victim who dies, one who "dies from injuries"), the same age in both headlines and a place one headline names in the other
# story's headline or opening are one death told twice; another victim, of another age, is news of its own
_LATER_DEATH_RE = re.compile(
    r"\b(?:dies|died|dead)\s+(?:\w+\s+){0,2}?(?:days?|weeks?|months?)\s+after\b|"
    r"\b(?:dies|died)\s+(?:of|from)\s+(?:(?:her|his|their|the)\s+)?(?:injuries|wounds|burns)\b|"
    r"\bsuccumb(?:s|ed)?\b|\bdeath toll\b|"
    r"\b(?:second|third|fourth|fifth|2nd|3rd|4th|5th)\s+(?:[\w-]+,?\s+){0,3}?(?:dies|died|dead)\b", re.I)
_LATER_DEATH_KINDS = (re.compile(r"\b(?:fires?|blaze|burn(?:s|ed)?)\b", re.I),
                      re.compile(r"\b(?:crash(?:es|ed)?|wreck|collision)\b", re.I),
                      re.compile(r"\b(?:shooting|shot)\b", re.I))
_VICTIM_AGE_RE = re.compile(r"\b(?:girl|boy|man|woman|teen|teenager|child|toddler|baby|infant|son|daughter|student|victim)s?,\s+"
                            r"(\d{1,2}),", re.I)
_HEADLINE_COUNTY_RE = re.compile(r"\b[A-Z][a-z]+ County\b")


def _victim_ages(title: str) -> set[int]:
    """The ages a headline gives, with 'Third girl, 11, dies' read as an 11-year-old."""
    return headline_ages(title) | {int(a) for a in _VICTIM_AGE_RE.findall(title or "")}


def same_later_death(title: str, summary: str, posted_title: str) -> bool:
    """One victim's later death in a fire, a crash or a shooting, told by two outlets (render 1475): both headlines report a
    later death of someone the same age in the same kind of incident, and a place the posted headline names (a town, or a
    county) is in the new story's headline or opening."""
    if not (_LATER_DEATH_RE.search(title or "") and _LATER_DEATH_RE.search(posted_title or "")):
        return False
    if not _victim_ages(title) & _victim_ages(posted_title):
        return False
    if not any(rx.search(title or "") and rx.search(posted_title or "") for rx in _LATER_DEATH_KINDS):
        return False
    places = set(_title_places(posted_title)) | {c.lower() for c in _HEADLINE_COUNTY_RE.findall(posted_title or "")}
    told = f"{title or ''} {(summary or '')[:600]}".lower()
    return any(re.search(r"\b" + re.escape(p) + r"\b", told) for p in places)


# Dec 16, render 930: NBC 5's YouTube "Fort Worth driver killed in suspected drunk driving crash" (its lead: "Luis Lopez Jimenez
# was on his way to work when Victor Medellin hit him. Medellin is charged with murder.") was drafted 49 hours after CBS's "Third
# DWI-related arrest leads to murder charge in Fort Worth after deadly head-on crash" went out on the same Blue Mound Road crash:
# the deadly-incident match holds 18 hours, the same-news window 48, and the video's lead put no weekday on the crash. A drunk
# driver charged with murder over a crash death is rare enough that two in one city inside four days are one. The charge the
# post reported is no newer fact; an indictment, a bond, a plea, a sentence or a second crash is
_DRUNK_DRIVING_RE = re.compile(r"\b(?:dwi|dui|drunk(?:en)?[- ]driv(?:er|ers|ing)|intoxicat(?:ed|ion)|impaired driv(?:er|ing)|"
                               r"under the influence)\b", re.I)
_CRASH_MURDER_RE = re.compile(r"\bmurder\b", re.I)
_CRASH_WORD_RE = re.compile(r"\b(?:crash(?:es|ed)?|wreck|collision|head-on)\b", re.I)
_CRASH_CASE_NEWER_RE = re.compile(r"\b(?:identif(?:y|ies|ied)|named|indict(?:ed|ment)|bond|bail|pleads?|pleaded|guilty|"
                                  r"sentenc(?:e|ed|ing)|convicted|trial|jury|second|another|2nd|again)\b", re.I)


def same_dwi_murder(title: str, summary: str, posted_title: str) -> bool:
    """One drunk-driving crash death charged as murder in one city, told again: drunk driving, a crash, a death and murder in
    the newer headline and lead and in the posted headline, and nothing newer in the newer headline."""
    city = _incident_city(title)
    if not city or city != _incident_city(posted_title):
        return False
    for text in (f"{title or ''} {summary or ''}", posted_title or ""):
        if not (_DRUNK_DRIVING_RE.search(text) and _CRASH_MURDER_RE.search(text) and _CRASH_WORD_RE.search(text)
                and _DEATH_RE.search(text)):
            return False
    return not _CRASH_CASE_NEWER_RE.search(_CO_VICTIM_RE.sub(" ", title or ""))


# Dec 11, render 749: WFAA's "Two teenage girls beat Dallas mother to death, dumped body before attempting to flee Texas, affidavit
# says" went out at 8:34 am while NBC 5's "Dallas teen accused of killing her mother, police searching for second suspect", FOX 4's
# "17-year-old arrested, another teen wanted in murder of missing Dallas woman" and CBS's "17-year-old charged with murder after
# Dallas police find body of missing woman" waited out the crime cap for another day: one killing told four ways, and no repeat
# check joined them (a beating is none of the incident kinds, "mother" is not "woman", and their arrests are older than the post).
# One city, a murder in both headlines, teenagers accused in both and a victim of the same sex is one story while the page
# remembers it; a crash death is not a murder
_MURDER_RE = re.compile(r"\b(?:murder(?:ed|s)?|killing|beat(?:en|s)?\b[^.,;:]{0,40}?\bto death|homicide|slay(?:ing|s)?|slain|"
                        r"(?:death|body) of)\b", re.I)
_TEEN_ACCUSED_RE = re.compile(r"\b(?:teen(?:s|age|aged|ager|agers)?|juveniles?|1[3-9]-year-olds?)\b", re.I)
_CRASH_DEATH_RE = re.compile(r"\b(?:crash(?:es|ed)?|wreck|collision|hit-and-run|driver|dwi|dui|intoxication manslaughter)\b", re.I)
_VICTIM_SEXES = (re.compile(r"\b(?:mother|mom|woman|wife|girlfriend|grandmother|daughter|sister)\b", re.I),
                 re.compile(r"\b(?:father|dad|man|husband|boyfriend|grandfather|son|brother)\b", re.I))


def same_killing(title: str, summary: str, posted_title: str) -> bool:
    """One murder in one city, told by another outlet: a murder in both headlines, teenagers accused in both, and a victim of
    the same sex. The facts each outlet leads with differ (an arrest, an affidavit, a second suspect), and the newer headline's
    arrest is often older news than the post."""
    city = _incident_city(title)
    if not city or city != _incident_city(posted_title):
        return False
    a, b = title or "", posted_title or ""
    if _CRASH_DEATH_RE.search(a) or _CRASH_DEATH_RE.search(b):
        return False
    if not (_MURDER_RE.search(a) and _MURDER_RE.search(b) and _TEEN_ACCUSED_RE.search(a) and _TEEN_ACCUSED_RE.search(b)):
        return False
    return any(rx.search(a) and rx.search(b) for rx in _VICTIM_SEXES)


# Dec 8, render 647: WFAA's YouTube "Several train cars derailed in Saginaw along Business 287. Crews are working to upright the
# cars…" was drafted for 8:57 am, two hours after the station's "Train derails in Saginaw overnight" went out at 6:52: the
# headlines share a city and a derailment and nothing else. A derailment, a sinkhole, a gas explosion, a chemical leak or a
# building collapse is rare enough that two in one city inside the 48-hour window are one, unless the newer headline reports
# something the first did not (a death, an injury, a cause, an arrest, a reopening, the all-clear) or another one
_RARE_INCIDENT_KINDS = (("derailment", re.compile(r"\bderail(?:s|ed|ing|ments?)?\b", re.I)),
                        ("sinkhole", re.compile(r"\bsinkholes?\b", re.I)),
                        ("gas explosion", re.compile(r"\bgas (?:leaks?|explosions?|line (?:break|rupture)s?)\b", re.I)),
                        ("chemical leak", re.compile(r"\b(?:chemical (?:leaks?|spills?|releases?)|hazmat (?:situations?|incidents?|spills?))\b",
                                                     re.I)),
                        ("collapse", re.compile(r"\b(?:building|roof|structure|parking garage|bridge|crane|balcony)\s+collaps(?:e|es|ed|ing)\b|"
                                                r"\bcollaps(?:e|es|ed|ing)\s+(?:of\s+)?(?:an?\s+|the\s+)?(?:building|roof|structure|"
                                                r"parking garage|bridge|crane|balcony)\b", re.I)))


def same_rare_incident(title: str, summary: str, posted_title: str) -> bool:
    """One rare incident (a derailment, a sinkhole, a gas explosion, a chemical leak, a collapse) in one city, told again with
    nothing newer in the headline."""
    city = _incident_city(title)
    if not city or city != _incident_city(posted_title):
        return False
    if not any(rx.search(title or "") and rx.search(posted_title or "") for _, rx in _RARE_INCIDENT_KINDS):
        return False
    new_facts = ({w.lower() for w in _FOLLOW_UP_RE.findall(title or "")}
                 - {w.lower() for w in _FOLLOW_UP_RE.findall(posted_title or "")})
    return not new_facts and not _NEWER_FACT_RE.search(title or "")


# Dec 31, render 1477: FOX 4's "'I felt a sharp pain': Teen arrested after dozens of drivers hit by BB gun fire in North Fort
# Worth" was scheduled for 8:07 am while WFAA's "Juvenile arrested for firing BB gun at vehicles on Fort Worth roadway, police
# say" waited on its headline-only feed: one teenager's BB-gun shots at passing cars, an arrest in both, and the headlines share
# only "arrested" and "gun" (a juvenile is the teen, the vehicles are the drivers' cars). Shots from a BB, pellet or airsoft gun
# are rare enough that two in one city inside the 48-hour window are one, unless the newer headline reports something the first
# did not (a charge, a name, an injury, a second shooter or another spree). The rare-incident match reads any arrest as news;
# here the arrest is in both
_BB_GUN_RE = re.compile(r"\b(?:BB|pellet|airsoft|paintball|gel[- ]?ball|orbeez)\s*[- ]?\s*(?:guns?|rifles?|pistols?|blasters?)\b", re.I)
_BB_FACT_RE = re.compile(r"\b(?:arrest(?:s|ed)?|charged?|charges|indicted|identif(?:y|ies|ied)|named|names|surrender(?:s|ed)?|"
                         r"injur(?:y|ies|ed)|hurt|hospitali[sz]ed|blinded|killed|kills|dies|died|dead|death|second|another|again|"
                         r"more|other|sentenced|pleads?|guilty)\b", re.I)
_BB_FACT_ROOTS = {"arrests": "arrest", "arrested": "arrest", "charge": "charged", "charges": "charged", "identify": "identified",
                  "identifies": "identified", "names": "named", "surrenders": "surrender", "surrendered": "surrender",
                  "injury": "injured", "injuries": "injured", "hospitalised": "hospitalized", "kills": "killed", "died": "dies",
                  "dead": "dies", "death": "dies", "plead": "pleads"}


def _bb_facts(text: str) -> set[str]:
    return {_BB_FACT_ROOTS.get(w.lower(), w.lower()) for w in _BB_FACT_RE.findall(text or "")}


def same_bb_gun_incident(title: str, summary: str, posted_title: str) -> bool:
    """'Juvenile arrested for firing BB gun at vehicles on Fort Worth roadway, police say' and "'I felt a sharp pain': Teen
    arrested after dozens of drivers hit by BB gun fire in North Fort Worth": one city, a BB (pellet, airsoft) gun in both, and
    nothing in the newer headline that the posted one did not have (render 1477)."""
    city = _incident_city(title)
    if not city or city != _incident_city(posted_title):
        return False
    if not (_BB_GUN_RE.search(title or "") and _BB_GUN_RE.search(posted_title or "")):
        return False
    return not (_bb_facts(title) - _bb_facts(posted_title))


# Dec 31, render 1477: WFAA's video "North Texas band scheduled to perform in Rose Parade waits after event's first-ever
# postponement" (the Keller Timber Creek Marching Band) was scheduled for 8:32 am while CBS News Texas's "North Texas high school
# marching band in limbo as extreme weather postpones Rose Parade" waited for a picture, and NBC 5's "Timber Creek High School
# band's Rose Parade performance up in the air" was in the same render: one band's trip to one parade told three ways, four
# shared words of eleven. A band (a drill team, a choir, an orchestra) and the same named parade or bowl in both headlines are
# one story, unless the two name different schools or towns, or the newer one tells what happened next
_PERFORMERS_RE = re.compile(r"\b(?:(?:marching\s+)?bands?(?:['’]s?)?|drill\s+teams?|dance\s+teams?|choirs?|orchestras?|"
                            r"color\s+guards?|mariachis?|cheer\s+(?:squads?|teams?)|cheerleaders)\b", re.I)
_NAMED_EVENT_RE = re.compile(r"\b([A-Z][\w'’.&-]*)\s+(Parade|Bowl|Festival|Inauguration)\b")
_EVENT_FILLER = {"the", "a", "an", "in", "at", "of", "to", "for", "and", "on", "its", "this", "year's", "years"}
_BAND_SCHOOL_RE = re.compile(r"\b([A-Z][\w'’.-]*(?:\s+[A-Z][\w'’.-]*){0,2})\s+(?:High\s+School|High|HS|Middle\s+School|ISD|"
                        r"University|College)\b")


_REGION_NAMES = {"north texas", "texas", "dfw", "metroplex", "local", "area", "the", "a", "one", "this"}


def _named_events(title: str) -> set[str]:
    return {f"{m.group(1).lower()} {m.group(2).lower()}" for m in _NAMED_EVENT_RE.finditer(title or "")
            if m.group(1).lower() not in _EVENT_FILLER}


def _band_places(text: str) -> set[str]:
    low = _plain(text or "")
    places = {p for p in _TARRANT_PLACES + _NON_TARRANT_PLACES + DALLAS_NEIGHBORHOODS
              if re.search(r"(?<![\w])" + re.escape(p) + r"(?![\w])", low)}
    schools = {m.group(1).lower() for m in _BAND_SCHOOL_RE.finditer(text or "")}
    return places | {n for n in schools if n not in _REGION_NAMES}


# what a later headline can add to the trip: the band marched (or played), came home, pulled out, or the parade has a new date
_BAND_NEWS = (("performed", r"march(?:es|ed)|perform(?:s|ed)|play(?:s|ed)|shine[sd]|wow(?:s|ed)|dazzle[sd]|steals?\s+the\s+show"),
              ("home", r"return(?:s|ed)?\s+home|back\s+home|wraps?\s+up|wrapped\s+up"),
              ("off", r"cancel(?:s|ed|led)|called\s+off|pull(?:s|ed)?\s+out|withdr(?:aws?|ew|awn)"),
              ("new date", r"rescheduled|new\s+date|moved\s+to"))


def _band_news(text: str) -> set[str]:
    return {k for k, rx in _BAND_NEWS if re.search(r"\b(?:" + rx + r")\b", text or "", re.I)}


def same_band_trip(title: str, summary: str, posted_title: str) -> bool:
    """'North Texas high school marching band in limbo as extreme weather postpones Rose Parade' after 'North Texas band
    scheduled to perform in Rose Parade waits after event's first-ever postponement': a band in both headlines, the same named
    parade or bowl, no two different schools or towns named, and nothing the posted headline did not have (the band marched,
    came home, pulled out, or the parade has a new date) (render 1477)."""
    a, b = title or "", posted_title or ""
    if not (_PERFORMERS_RE.search(a) and _PERFORMERS_RE.search(b)):
        return False
    if not (_named_events(a) & _named_events(b)):
        return False
    if _band_news(a) - _band_news(b):
        return False
    pa, pb = _band_places(a), _band_places(b)
    return not (pa and pb and not (pa & pb))


# Dec 12, render 793: WFAA's "Two people shot Friday in White Settlement, officials say" waited behind the crime cap, the
# repeat check never looking at it, after CBS's "Adult, teen hospitalized after White Settlement shooting, authorities say" went
# out at 10:26 pm Friday: one Joy Drive shooting, two outlets, and no match joined them (nobody died, "Adult, teen" is no count,
# and the headlines share no name). A shooting or a stabbing is rare enough in a small Tarrant County city that two inside the
# 48-hour window are one, unless the newer headline reports an arrest, a charge, a name or another one, or a death the first
# did not (or no death where the first had one: two incidents)
_SMALL_INCIDENT_CITIES = ("white settlement", "forest hill", "everman", "kennedale", "richland hills", "watauga", "saginaw",
                          "lake worth", "benbrook", "crowley", "azle", "sansom park", "river oaks", "blue mound", "haslet",
                          "pantego", "westworth village", "dalworthington gardens", "edgecliff village", "southlake", "colleyville",
                          "trophy club", "roanoke", "aledo", "willow park", "springtown")
_SMALL_INCIDENT_KINDS = tuple((k, rx) for k, rx in _INCIDENT_KINDS if k in ("shooting", "stabbing"))


def _small_city(title: str) -> str | None:
    low = _plain(title or "")
    low = re.sub(r"\bnorth richland hills\b", " ", low)          # NRH is a city of 70,000, not Richland Hills
    return next((c for c in sorted(_SMALL_INCIDENT_CITIES, key=len, reverse=True)
                 if re.search(r"(?<![\w])" + re.escape(c) + r"(?![\w])", low)), None)


def same_small_city_incident(title: str, summary: str, posted_title: str) -> bool:
    """One shooting or stabbing in a small Tarrant County city told twice: both headlines name the same small city and the
    same kind of incident, both or neither report a death, and the newer one reports no arrest, charge, name or second incident."""
    city = _small_city(title)
    if not city or city != _small_city(posted_title):
        return False
    if not any(rx.search(title or "") and rx.search(posted_title or "") for _, rx in _SMALL_INCIDENT_KINDS):
        return False
    if bool(_DEATH_RE.search(title or "")) != bool(_DEATH_RE.search(posted_title or "")):
        return False
    return not _newer_fact(title)


# Dec 15, render 888: WFAA's "Suspect arrested after 2 people shot Friday in White Settlement" (Monday's story, held a day by the
# crime cap) was drafted for 11:53 am Tuesday; NBC 5's "Man arrested for assault in connection to White Settlement double
# shooting" ("Police arrested a 19-year-old the next morning") went out Sunday at 8:35 am, 48 hours and 7 minutes before the run,
# just past the same-news window. An arrest is news once: a later headline that reports an arrest for the shooting or stabbing
# whose arrest we posted, in the same small city, is that arrest told again for a few days, unless it says what came after
# (a second suspect, a charge for a death, a court date) or counts other victims
_ARREST_RE = re.compile(r"\b(?:arrest(?:s|ed)?|in custody|taken into custody|booked|jailed|apprehended|charged)\b", re.I)
_FURTHER_ARREST_RE = re.compile(r"\b(?:second|2nd|third|3rd|another|other|more|additional|new)\s+(?:\w+\s+)?"
                                r"(?:suspects?|arrests?|m[ae]n|wom[ae]n|teens?|teenagers?|juveniles?|people|persons?)\b", re.I)
_COURT_STAGE_RE = re.compile(r"\b(?:indict(?:s|ed|ment)?|convict(?:s|ed|ion)?|sentenc(?:e|ed|es|ing)|pleads?|pleaded|guilty|"
                             r"trial|verdict|jury)\b", re.I)
_VICTIM_NUMBER_RE = re.compile(r"(?<![\d,])\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+(?:people|persons|men|women|teens|"
                               r"teenagers|victims|adults|children|kids|students|others)\b", re.I)
_VICTIM_NUMBER_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _victim_count(title: str) -> int | None:
    """'2 people shot' and 'double shooting' are two; a headline that gives no count has none."""
    if re.search(r"\bdouble\b", title or "", re.I):
        return 2
    if re.search(r"\btriple\b", title or "", re.I):
        return 3
    # "3 injured", "1 dead", "Two killed" (same_count_incident's reading), else "2 students", "three others"; a number either way
    m = _VICTIM_COUNT_RE.search(title or "") or _VICTIM_NUMBER_RE.search(title or "")
    if not m:
        return None
    word = m.group(1).lower()
    return int(word) if word.isdigit() else _VICTIM_NUMBER_WORDS.get(word)


def same_small_city_arrest(title: str, summary: str, posted_title: str) -> bool:
    """An arrest for one shooting or stabbing in a small Tarrant County city, posted, then reported again: both headlines name
    the same small city, the same kind of incident and an arrest, both or neither report a death, and their victim counts,
    where both give one, agree."""
    city = _small_city(title)
    if not city or city != _small_city(posted_title):
        return False
    if not any(rx.search(title or "") and rx.search(posted_title or "") for _, rx in _SMALL_INCIDENT_KINDS):
        return False
    if bool(_DEATH_RE.search(title or "")) != bool(_DEATH_RE.search(posted_title or "")):
        return False
    if not (_ARREST_RE.search(title or "") and _ARREST_RE.search(posted_title or "")):
        return False
    if _FURTHER_ARREST_RE.search(title or "") or _COURT_STAGE_RE.search(title or ""):
        return False
    a, b = _victim_count(title), _victim_count(posted_title)
    return a is None or b is None or a == b


# Dec 6, render 579: WFAA's "Teens charged in Arlington parking lot robbery, police say" (lead: "... shots were reportedly fired
# at about 9:30 p.m. Friday") was drafted an hour after NBC 5's "2 teens arrested, victims injured after Arlington attempted
# robbery and shooting" went out: nobody died, so the deadly-incident match never looked, and the headlines share three words.
# An incident the new lead dates on or before our post's day (the pipeline checks the day), in the same city, of the same kind,
# done by or to the same kind of people (teens, children, students, officers), is the incident we posted, whatever followed.
_DATED_KINDS = _INCIDENT_KINDS + (("robbery", re.compile(r"\b(?:robbery|robberies|robbed|robbing|carjack(?:ing|ed)|hold-?up)\b", re.I)),)
_WHO_GROUPS = (("teen", re.compile(r"\b(?:teens?|teenagers?|teenage|juveniles?|minors?|1[3-9]-year-olds?)\b", re.I)),
               ("child", re.compile(r"\b(?:child|children|kids?|boys?|girls?|toddlers?|infants?|bab(?:y|ies))\b", re.I)),
               ("student", re.compile(r"\b(?:students?)\b", re.I)),
               ("officer", re.compile(r"\b(?:officers?|deput(?:y|ies)|troopers?|cops?|police officers?)\b", re.I)))


# a death in one headline and only injuries in the other are two incidents: the corpus check of render 579 found eleven
# headlines on an Arlington 15-year-old's killing ("Vigil held for 15-year-old Arlington boy killed in shooting") that would
# have matched "2 teens arrested, victims injured after Arlington attempted robbery and shooting"
_INJURED_RE = re.compile(r"\b(?:injured|injuries|injuring|wounded|wounding|hurt|hospitali[sz]ed|survives?|survived)\b", re.I)


def same_dated_incident(title: str, summary: str, posted_title: str) -> bool:
    city = _incident_city(title)
    if not city or city != _incident_city(posted_title):
        return False
    if not any(rx.search(title or "") and rx.search(posted_title or "") for _, rx in _DATED_KINDS):
        return False
    a, b = title or "", posted_title or ""
    for x, y in ((a, b), (b, a)):
        if _DEATH_RE.search(x) and _INJURED_RE.search(y) and not _DEATH_RE.search(y):
            return False
    return any(rx.search(a) and rx.search(b) for _, rx in _WHO_GROUPS)


# Dec 29, render 1423: FOX 4's "Woman pretending to be DoorDash driver stabs Fort Worth employee in the forehead, police say"
# (lead: it "happened Saturday" on Camp Bowie West Boulevard) was drafted for 11:01 am, 61 hours after WFAA's "Woman stabbed in
# forehead by another woman over DoorDash order, police say" went out (Dec 26, 9:04 pm): past the 48-hour repeat window, and the
# dated-incident match wanted a city in both headlines (WFAA's names none) and a teen, a child, a student or an officer in both.
# An incident the new lead dates on or before our post's day (the pipeline checks the day), of the same kind, at or about the
# same named business or brand (DoorDash, a store, a restaurant chain), in no other city, is the incident we posted. A city, an
# agency or a police department named in both is where or who investigated, never the incident's own name
_NAMED_INCIDENT_NOT_NAMES = frozenset({"fbi", "ice", "dps", "atf", "dea", "cbp", "txdot", "dart", "nws", "faa", "ntsb", "osha",
                                       "cdc", "fema", "swat", "police", "sheriff", "sheriff's", "county", "texas", "north",
                                       "dfw", "isd"})


def same_named_incident(title: str, summary: str, posted_title: str) -> bool:
    """'Woman pretending to be DoorDash driver stabs Fort Worth employee in the forehead' and 'Woman stabbed in forehead by
    another woman over DoorDash order': a stabbing about DoorDash, one with a city and one without, is one incident (render
    1423). 'Man shot at Arlington Walmart' and 'Teen shot outside Dallas Walmart' are two: their cities differ."""
    a, b = title or "", posted_title or ""
    if not any(rx.search(a) and rx.search(b) for _, rx in _DATED_KINDS):
        return False
    ca, cb = _incident_city(a), _incident_city(b)
    if ca and cb and ca != cb:
        return False
    for x, y in ((a, b), (b, a)):
        if _DEATH_RE.search(x) and _INJURED_RE.search(y) and not _DEATH_RE.search(y):
            return False
    places = set(f"{ca or ''} {cb or ''}".split())
    return bool((_company_names(a) & _company_names(b)) - places - _NAMED_INCIDENT_NOT_NAMES)


# Dec 31, render 1478: CBS News Texas's "Fort Worth restaurant employee stabbed in the head over food pickup, police say; suspect
# charged" (Dec 30, 7:22 pm; its page dates the stabbing "on Saturday" and the arrest the same day) was next in line to be
# drafted, four days after WFAA's "Woman stabbed in forehead by another woman over DoorDash order, police say" went out (Dec 26,
# 9:04 pm) and two after the session skipped FOX 4's "Woman pretending to be DoorDash driver stabs Fort Worth employee in the
# forehead, police say" as that post told again. Its headline names no DoorDash and its feed sentence no day, so neither the
# named-incident match nor the dated one could see it. A stabbing of a worker in the same job, wounded in the same place, in the
# same city (or a headline with none) is one incident; a death one headline tells and the other does not is news of its own
_STABBING_KIND = next(rx for kind, rx in _INCIDENT_KINDS if kind == "stabbing")
_WORKER_ROLE_RE = re.compile(r"\b(employee|worker|staffer|clerk|cashier|manager|server|waiter|waitress|bartender|cook|"
                             r"security guard|guard|nurse|teacher|bus driver|delivery driver|rideshare driver|cab driver)s?\b", re.I)
_WORKER_ROLE_GROUP = {"employee": "worker", "staffer": "worker", "security guard": "guard", "waiter": "server", "waitress": "server"}
_WOUND_SITE_RE = re.compile(r"\b(?:in|to)\s+(?:the\s+|her\s+|his\s+|their\s+)?(forehead|head|face|eye|neck|throat|chest|back|"
                            r"stomach|abdomen|torso|arm|hand|leg|thigh)\b", re.I)
_WOUND_SITE_GROUP = {"forehead": "head", "face": "head", "eye": "head", "throat": "neck", "stomach": "torso", "abdomen": "torso",
                     "hand": "arm", "thigh": "leg"}


def same_wounded_worker(title: str, posted_title: str) -> bool:
    """'Fort Worth restaurant employee stabbed in the head over food pickup' and 'Woman pretending to be DoorDash driver stabs
    Fort Worth employee in the forehead': a worker stabbed in the head in Fort Worth, told twice (render 1478). 'Arlington clerk
    stabbed in the neck' and 'Fort Worth clerk stabbed in the neck' are two: their cities differ."""
    a, b = title or "", posted_title or ""
    if not (_STABBING_KIND.search(a) and _STABBING_KIND.search(b)):
        return False
    ca, cb = _incident_city(a), _incident_city(b)
    if ca and cb and ca != cb:
        return False
    if bool(_DEATH_RE.search(a)) != bool(_DEATH_RE.search(b)):
        return False

    def roles(t: str) -> set[str]:
        return {_WORKER_ROLE_GROUP.get(m.group(1).lower(), m.group(1).lower()) for m in _WORKER_ROLE_RE.finditer(t)}

    def sites(t: str) -> set[str]:
        return {_WOUND_SITE_GROUP.get(m.group(1).lower(), m.group(1).lower()) for m in _WOUND_SITE_RE.finditer(t)}

    return bool(roles(a) & roles(b)) and bool(sites(a) & sites(b))


# Dec 11, render 754: NBC 5's "Police responding to officer-involved shooting in Fort Worth" and CBS News Texas's "Law enforcement
# investigates shooting involving officers in Fort Worth, officials say" were drafted in one run for 11:54 and 12:19: one shooting,
# both leads putting it "near the 6700 block of Camp Bowie Boulevard", and the headlines share only the city and the shooting
# (the same-story match needs more words, and the dated-incident match is kept for posts). Two stories whose leads put an
# incident of the same kind on the same block of the same street are one story
_HUNDRED_BLOCK_RE = re.compile(r"\b(\d{2,6})\s+block\s+of\s+([A-Za-z0-9][A-Za-z0-9.'’ -]{1,60})", re.I)
_STREET_TYPES = {"street", "st", "road", "rd", "boulevard", "blvd", "avenue", "ave", "drive", "dr", "lane", "ln", "parkway", "pkwy",
                 "highway", "hwy", "freeway", "fwy", "court", "ct", "circle", "cir", "trail", "trl", "way", "place", "pl", "loop",
                 "expressway", "expy", "terrace", "ter"}
_DIRECTIONS = {"n", "s", "e", "w", "ne", "nw", "se", "sw", "north", "south", "east", "west", "northeast", "northwest", "southeast",
               "southwest"}
_AFTER_STREET = {"in", "near", "on", "at", "around", "and", "of", "the", "a", "an", "shortly", "just", "early", "late", "about",
                 "after", "before", "where", "when", "while", "between", "by", "for", "from", "to", "with", "was", "were", "is",
                 "are", "has", "had", "said", "says", "according", "police", "officers", "officials", "around", "this", "that",
                 "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "morning", "afternoon", "evening",
                 "night", "tonight", "today", "overnight", "am", "pm"}


def incident_blocks(text: str) -> set[tuple[str, str]]:
    """(hundred block, street) pairs a lead places something on: "near the 6700 block of Camp Bowie Boulevard" is
    ("6700", "camp bowie"); a direction before the street and its type after it are left out."""
    out = set()
    for m in _HUNDRED_BLOCK_RE.finditer(text or ""):
        name: list[str] = []
        for w in re.findall(r"[a-z0-9]+", m.group(2).lower()):
            if not name and w in _DIRECTIONS:
                continue
            if w in _STREET_TYPES or w in _AFTER_STREET:
                break
            name.append(w)
            if len(name) == 3:
                break
        if name:
            out.add((m.group(1), " ".join(name)))
    return out


def same_block_incident(title: str, summary: str, other_title: str, other_summary: str) -> bool:
    """One incident told by two outlets: both leads put it on the same block of the same street, both headlines name the same
    kind of incident, and they name no two different cities."""
    a, b = _incident_city(title), _incident_city(other_title)
    if a and b and a != b:
        return False
    if not any(rx.search(title or "") and rx.search(other_title or "") for _, rx in _DATED_KINDS):
        return False
    lead = lambda t, s: f"{t or ''} {(s or '')[:400]}"
    return bool(incident_blocks(lead(title, summary)) & incident_blocks(lead(other_title, other_summary)))


# Dec 7, render 618: the City of Arlington's police release "Homicide Investigation - Report #2026-03400289" (lead: "The Arlington
# Police Department is investigating a shooting that resulted in the death of a 30-year-old man. On Sunday, December 6, 2026, at
# 2:30 p.m., officers responded to the 2800 block of Redstone Drive, which backs up to Stovall Park ...") was drafted the morning
# after NBC 5's "Man found shot, killed near Stovall Park in Arlington" went out. An official release never met the same-news
# checks, and its headline is a case number: the city, the kind of incident and the death are in its lead.
_LEAD_NEWER_RE = re.compile(r"\b(?:arrested|charged with|in custody|identified (?:as|him|her)|has been identified|was identified|"
                            r"surrender(?:ed|s)|indicted|booked into|turned (?:himself|herself) in)\b", re.I)
_NEGATION_RE = re.compile(r"\b(?:no|not|never|yet to|unknown)\b|n['’]t\b", re.I)


def same_released_incident(title: str, summary: str, posted_title: str) -> bool:
    """An official release whose headline names no city, read through its lead: the same city and kind of incident as a
    posted headline, a death in both (or, with no death, the same kind of people), and nothing newer in the lead (an arrest,
    a charge, a name; "no arrests have been made" is not one). The pipeline checks only posts made on or after the day the
    lead gives the incident."""
    if _incident_city(title):
        return False                        # a headline that names its city is matched as it stands
    lead = (summary or "")[:600]
    head = f"{title or ''}. {lead}"
    city = _incident_city(lead)
    if not city or city != _incident_city(posted_title):
        return False
    if not any(rx.search(head) and rx.search(posted_title or "") for _, rx in _DATED_KINDS):
        return False
    if bool(_DEATH_RE.search(head)) != bool(_DEATH_RE.search(posted_title or "")):
        return False
    if not _DEATH_RE.search(head) and not any(rx.search(head) and rx.search(posted_title or "") for _, rx in _WHO_GROUPS):
        return False
    # an arrest or a name can come late in a release: read further for those than for the city
    facts = [part for part in re.split(r"(?<=[.!?])\s+", (summary or "")[:1500]) if not _NEGATION_RE.search(part)]
    return not any(_LEAD_NEWER_RE.search(part) for part in facts)


# Nov 26, render 265: FOX 4's "Fort Worth country singer found not guilty after murder trial" a day after CBS's "Fort Worth
# recording artist acquitted of murder in 2025 shooting death of man": one verdict, told twice
_VERDICT_CLASSES = (("acquittal", re.compile(r"\b(?:acquitted|acquittal|found not guilty|not guilty)\b", re.I)),
                    ("conviction", re.compile(r"\b(?:convicted|found guilty|guilty verdict|pleads? guilty|pleaded guilty)\b", re.I)),
                    # Dec 8, render 649: "gets 200 months in prison" is a sentence as much as "sentenced to over 16 years" is
                    # (not "freed after 30 years in prison": time served is no sentence)
                    ("sentence", re.compile(r"\b(?:sentenced|(?:gets|got|receives|received|given|handed|draws)\s+(?:(?:more than|over|"
                                            r"nearly|almost|about)\s+)?(?:\d{1,3}\s+(?:years?|months?)|life)\s+(?:in|behind)\s+"
                                            r"(?:federal\s+|state\s+)?(?:prison|bars))\b", re.I)),
                    ("mistrial", re.compile(r"\bmistrial\b", re.I)))
_VERDICT_CRIME_RE = re.compile(r"\b(?:capital murder|murder|manslaughter|assault|robbery|shooting|killing|death|sexual assault|kidnapping)\b", re.I)
# meth on one outlet's headline is methamphetamine on another's: one kind of crime
_VERDICT_DRUG_RE = re.compile(r"\b(?:meth|methamphetamine|fentanyl|cocaine|heroin|drugs?|narcotics|opioids?|adderall)\b", re.I)
_VERDICT_PLACES = ("fort worth", "arlington", "tarrant", "keller", "mansfield", "grapevine", "dallas", "denton", "plano", "parker county",
                   "johnson county", "weatherford", "burleson")
_VERDICT_PEOPLE = (("singer", "artist", "rapper", "musician"), ("officer", "deputy", "cop", "trooper"), ("teacher", "coach", "principal"),
                   ("pastor", "priest", "minister"), ("doctor", "nurse"), ("mayor", "councilman", "councilwoman", "council member"))
# Dec 8, render 649: FOX 4's "Fort Worth woman sentenced to over 16 years for selling meth disguised as Adderall on dark web"
# came 25 minutes before WFAA's "Fort Worth woman convicted of running dark web methamphetamine operation gets 200 months in
# prison" went out: 200 months is 16 years and 8 months. A plain "woman" or "man" is the same person when both headlines give
# the same prison term
_VERDICT_GENDERS = (re.compile(r"\b(?:woman|mother|mom|wife|girlfriend|grandmother|daughter)\b", re.I),
                    re.compile(r"\b(?:man|father|dad|husband|boyfriend|grandfather|son)\b", re.I))
_VERDICT_TERM_RE = re.compile(r"\b(?:(more than|over|nearly|almost|about|roughly)\s+)?(\d{1,3})\s+(years?|months?)\b", re.I)


def sentence_months(title: str) -> tuple[float, float] | None:
    """The prison term a headline gives, in months, as a range: "200 months" is (200, 200), "over 16 years" (192, 204)."""
    m = _VERDICT_TERM_RE.search(title or "")
    if not m:
        return None
    qualifier, number, unit = (m.group(1) or "").lower(), int(m.group(2)), m.group(3).lower()
    step = 12 if unit.startswith("year") else 1
    months = number * step
    if qualifier in ("more than", "over"):
        return (months, months + step)
    if qualifier in ("nearly", "almost"):
        return (months - step, months)
    if qualifier in ("about", "roughly"):
        return (months - step, months + step)
    return (months, months)


def _verdict_crimes(text: str) -> set[str]:
    found = {m.lower() for m in _VERDICT_CRIME_RE.findall(text)}
    return found | ({"drugs"} if _VERDICT_DRUG_RE.search(text) else set())


def same_verdict(title: str, summary: str, posted_title: str) -> bool:
    """Two headlines about one verdict: the same outcome for the same crime in the same place, about the same kind of person
    (or an acquittal or mistrial, which are rare enough that two in two days are one)."""
    def classes(t: str) -> set[str]:
        return {name for name, rx in _VERDICT_CLASSES if rx.search(t or "")}
    a, b = classes(title), classes(posted_title)
    shared = a & b
    if not shared:
        return False
    la, lb = (title or "").lower(), (posted_title or "").lower()
    if not _verdict_crimes(la) & _verdict_crimes(lb):
        return False
    if not {p for p in _VERDICT_PLACES if p in la} & {p for p in _VERDICT_PLACES if p in lb}:
        return False
    if shared & {"acquittal", "mistrial"}:
        return True
    if any(any(w in la for w in group) and any(w in lb for w in group) for group in _VERDICT_PEOPLE):
        return True
    if "sentence" in shared:
        ta, tb = sentence_months(la), sentence_months(lb)
        if ta and tb and ta[0] <= tb[1] + 1 and tb[0] <= ta[1] + 1:
            return any(rx.search(la) and rx.search(lb) for rx in _VERDICT_GENDERS)
    return False


# Nov 26, render 266: FOX 4's "Fort Worth shooting leaves three men hospitalized after fight" after NBC 5's "Investigation
# underway after 3 injured in Fort Worth shooting" went out: one shooting, the same three victims, told twice
_COUNT_WORDS = {"two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10"}
_VICTIM_COUNT_RE = re.compile(r"\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+(?:people\s+|men\s+|women\s+|teens?\s+|"
                              r"children\s+|kids\s+|victims\s+|adults\s+)?(?:injured|hurt|dead|killed|wounded|hospitalized|shot|stabbed|"
                              r"people|men|women|teens|victims)\b", re.I)
# Dec 20, render 1087: NBC 5's "3 dead after pickup truck crashes into tree, catches fire in Arlington" was drafted ten hours after
# CBS's "Arlington crash kills 3 people, injures 2 others, police say" went out (9:59 am): one Timberlake Drive crash, the same
# three dead, but "crashes" was not "crash", so the two headlines shared no kind of incident. A kind is read in any of its forms
_COUNT_INCIDENT_RE = re.compile(r"\b(shootings?|shot|stabbings?|stabbed|crash(?:es|ed)?|wrecks?|wrecked|collisions?|fires?)\b", re.I)
_COUNT_CITIES = ("fort worth", "arlington", "keller", "mansfield", "grapevine", "euless", "bedford", "hurst", "haltom city", "north richland hills",
                 "burleson", "weatherford", "dallas", "denton", "irving", "garland", "plano")


def same_count_incident(title: str, summary: str, posted_title: str) -> bool:
    def facts(t: str):
        low = (t or "").lower()
        counts = {_COUNT_WORDS.get(m.lower(), m) for m in _VICTIM_COUNT_RE.findall(low)}
        kinds = {"shooting" if k == "shot" or k.startswith("shooting") else "stabbing" if k.startswith("stab")
                 else "crash" if k.startswith(("crash", "wreck", "collision")) else "fire" if k.startswith("fire")
                 else k for k in (m.lower() for m in _COUNT_INCIDENT_RE.findall(low))}
        return counts, kinds, {c for c in _COUNT_CITIES if c in low}
    ca, ka, pa = facts(title)
    cb, kb, pb = facts(posted_title)
    return bool(ca & cb and ka & kb and pa & pb)


# Dec 28, render 1410: FOX 4's "Feds indict 21 in $300M+ North Texas bank fraud, Spectra Bank bribery case" (its first case "a
# 33-count superseding indictment charging 18 people across seven states") and NBC 5's "18 people charged in Dallas-based bank
# takeover scheme" ("The potential losses identified in this spreadsheet are well over 300 million") were both held by the crime
# cap for the next morning, and nothing read them as one prosecutor's announcement: the counts in the two headlines differ (21
# in two cases, 18 in one). A charges story whose text gives the posted charges headline's number of people charged (five or
# more) or its sum ($10 million or more), with the same kind of crime, is that case told again
_CHARGE_WORD_RE = re.compile(r"\b(?:indict(?:s|ed|ment|ments)?|charg(?:e|es|ed|ing)|accused|arrest(?:s|ed)?)\b", re.I)
_CHARGED_COUNT_RES = (
    re.compile(r"\b(?:indict(?:s|ed)?|charg(?:e|es|ed|ing)|arrest(?:s|ed)?)\s+(\d{1,3})\b(?!\s*(?:-|\s)?(?:counts?|years?|months?|%))",
               re.I),                                                    # "Feds indict 21", "charging 18 people"
    re.compile(r"\b(\d{1,3})\s+(?:people|men|women|defendants|suspects|members|individuals|others|employees|officers|persons)\s+"
               r"(?:have\s+been\s+|had\s+been\s+|were\s+|are\s+|now\s+|being\s+)?(?:charged|indicted|accused|arrested)\b", re.I),
)
_CHARGED_SUM_RE = re.compile(r"(?<![\d.,])\$?(\d{1,4}(?:\.\d+)?)\s?(m|million|b|billion)\b", re.I)    # "$300M+", "300 million"
_CHARGE_CRIME_RE = re.compile(r"\b(bank|fraud|brib|kickback|embezzl|launder|identity theft|ponzi|medicare|medicaid|health care|"
                              r"mortgage|loan|tax|insurance|cartel|traffick|smuggl|fentanyl|cocaine|meth|gang|firearm|gun)"
                              r"(?:s|es|ed|ing|ery|ers?|e?ment|amphetamine|ulent)?\b", re.I)    # whole words: not "something"


def same_charges_case(title: str, summary: str, posted_title: str) -> bool:
    """'18 people charged in Dallas-based bank takeover scheme' under 'Feds indict 21 in $300M+ North Texas bank fraud, Spectra
    Bank bribery case' (its text charging the same 18, or naming the same $300 million): one case (render 1410)."""
    post, text = posted_title or "", f"{title or ''} {summary or ''}"
    if not (_CHARGE_WORD_RE.search(post) and _CHARGE_WORD_RE.search(text)):
        return False
    if not ({m.lower() for m in _CHARGE_CRIME_RE.findall(post)} & {m.lower() for m in _CHARGE_CRIME_RE.findall(text)}):
        return False
    counts_p = {int(n) for rx in _CHARGED_COUNT_RES for n in rx.findall(post) if int(n) >= 5}
    if counts_p & {int(n) for rx in _CHARGED_COUNT_RES for n in rx.findall(text)}:
        return True

    def sums(t: str) -> set[float]:
        return {float(v) * (1000 if u.lower().startswith("b") else 1) for v, u in _CHARGED_SUM_RE.findall(t)}
    return bool({x for x in sums(post) if x >= 10} & sums(text))                    # a sum as big as $10 million, not "$1 million"


# Nov 26, render 282: WFAA's 5 p.m. "Neighbors kick in door to rescue elderly couple as Thanksgiving fire burns North Texas homes"
# ("A fire that started at a home business in the back of a house spread to a neighboring home early Thanksgiving morning in
# Fort Worth") was the 7:33 a.m. post's "Home workshop sparks early morning fire on Thanksgiving in Fort Worth" told again
_FIRE_GENERIC = {"fire", "fires", "blaze", "spark", "sparks", "sparked", "crew", "crews", "firefighter", "firefighters", "respond",
                 "responds", "responded", "responding", "department", "officials", "said", "says", "after", "amid", "with", "from",
                 "into", "near", "their", "this", "that", "fort", "worth", "north", "texas", "county", "tarrant"}
_FIRE_PLACES = ("fort worth", "arlington", "north richland hills", "richland hills", "haltom city", "hurst", "euless", "bedford",
                "keller", "southlake", "grapevine", "mansfield", "burleson", "crowley", "benbrook", "white settlement", "saginaw",
                "lake worth", "azle", "watauga", "colleyville", "grand prairie", "weatherford", "cleburne", "denton", "dallas")


# Nov 27, render 293: NBC 5's "Fort Worth firefighters battle 27 fires in just over 24 hours" (the family that lost two pets)
# was the run of fires our Nov 26 1:10 p.m. post had covered ("2 pets die, 1 rescued as Fort Worth firefighters respond to
# multiple fires amid cold weather"): two roundups of a city's fires within the duplicate window are one story
_FIRE_ROUNDUP_RE = re.compile(r"\b(?:multiple|several|numerous|many|dozens of|a string of|a series of|a rash of|a spate of|"
                              r"\d+)\s+(?:house\s+|structure\s+|grass\s+)?fires\b", re.I)


# Dec 1, render 430: WFAA's video "Fort Worth ISD relocates students from South Hi Mount Elementary" ("The school was closed
# last month for repairs") came ten hours after WFAA's "Fort Worth elementary school students face move after safety
# concerns force campus closure" went out: one campus's students moved, told twice
# (Dec 1, render 443: WFAA's video "Students arrive at temporary campus while their Fort Worth school undergoes emergency
# repairs" told the South Hi Mount move a third time: arriving at a temporary campus is the move)
_SCHOOL_MOVE_RE = re.compile(r"\b(?:relocat\w+|mov(?:e|es|ed|ing)|transferr?(?:s|ed|ing)?|displac\w+|clos(?:es|ed|ing|ure)|"
                             r"shut(?:s|tered|ting)?|arriv\w+ at (?:a |their |the )?(?:new |temporary |interim )?(?:campus|school)|"
                             r"temporary (?:campus|school|building|location))\b", re.I)
_SCHOOL_WORD_RE = re.compile(r"\b(?:elementary|middle school|high school|campus(?:es)?|isd|schools?)\b", re.I)


def same_school_move(title: str, summary: str, posted_title: str) -> bool:
    """A post in the last two days said a school's students are moving (or their campus closing); a story that says students
    in the same city are moved is the same news."""
    def moving(text: str) -> bool:
        return bool(_SCHOOL_MOVE_RE.search(text or "") and _SCHOOL_WORD_RE.search(text or "")
                    and re.search(r"\bstudents?\b", text or "", re.I))
    if not (moving(title) and moving(posted_title)):
        return False
    low, posted = (title or "").lower(), (posted_title or "").lower()
    return any(re.search(r"\b" + re.escape(c) + r"\b", low) and re.search(r"\b" + re.escape(c) + r"\b", posted)
               for c in _INCIDENT_CITIES)


# Dec 7, render 613: WFAA's video "Arlington ISD seeks feedback on proposed changes to its class size" was drafted half an hour
# after FOX 4's "Arlington ISD to review District of Innovation Plan ahead of board vote" (lead: "a plan that could bring major
# changes to class sizes, parent complaint deadlines, school calendars and hiring") was scheduled: one district's plan under
# review is one story, whichever of its changes a headline leads with. A District of Innovation plan is the list of state rules
# a district exempts itself from (class sizes, the calendar, teacher certification and hiring, attendance for credit), so a
# headline about one of those changes is about that plan
_DISTRICT_NAME_RE = re.compile(r"\b([A-Z][\w'’.]*(?:[ -][A-Z][\w'’.]*){0,3})\s+(?:C?ISD|Independent School District|"
                               r"[Ss]chool [Dd]istrict|[Pp]ublic [Ss]chools)\b")
_PENDING_PLAN_RE = re.compile(r"\b(?:plans?|proposals?|propos(?:e|es|ed|ing)|(?:changes?|overhaul|revisions?) (?:to|in|for)|"
                              r"consider(?:s|ing)?|review(?:s|ing)?|weigh(?:s|ing)?|feedback|input|surveys?|public hearings?|"
                              r"town halls?|ahead of (?:a |the |its )?(?:board )?vote|(?:to|will) vote|votes? on)\b", re.I)
# Dec 11, render 778: the Fort Worth Report's "Arlington ISD renewed a district of innovation plan. What does that mean for
# schools?" was drafted for 9:56 pm, nine and a half hours after NBC 5's "Arlington ISD revised innovation plan passed after
# public feedback" went out: one vote on one plan. A district's "innovation plan" is its District of Innovation plan
_PLAN_TOPICS = (("district of innovation", r"district of innovation|innovation plans?"),
                ("class size", r"class[- ]sizes?|class[- ]size ratios?"),
                ("calendar", r"(?:school )?calendars?|(?:first|start) (?:day|date)s? of school|school start dates?"),
                ("certification", r"teacher certification|certif\w+ requirements?|uncertified teachers?"),
                ("hiring", r"hiring|probationary contracts?"), ("attendance", r"attendance (?:rules?|requirements?|for credit)"),
                ("complaints", r"(?:parent )?complaint (?:deadlines?|process)|grievances?"),
                ("closures", r"(?:school |campus )?closures?|consolidat\w+|"
                              r"clos(?:e|ing) (?:(?:\d+|two|three|four|five|six|several|some|more) )?"
                              r"(?:(?:elementary|middle|high|junior high) )?(?:schools|campuses)|"
                              r"(?:schools?|campuses) (?:will|to) (?:close|be closed|shut down|consolidate|merge)"),
                ("boundaries", r"(?:attendance )?boundar(?:y|ies)|rezoning"), ("bell schedule", r"bell schedules?|start times?"),
                ("budget", r"budget(?: cuts?| deficit| shortfall)?|funding gap|deficit"), ("bond", r"bond (?:election|package|proposal)"),
                ("tax rate", r"tax rate"), ("dress code", r"uniforms?|dress code"), ("phones", r"cell ?phones?|phone ban"),
                ("four-day week", r"four-day (?:school )?weeks?"), ("grading", r"grading (?:polic\w+|scale)"))
_DOI_EXEMPTIONS = {"class size", "calendar", "certification", "hiring", "attendance", "complaints"}


def _plan_topics(text: str) -> set[str]:
    found = {key for key, pattern in _PLAN_TOPICS if re.search(rf"\b(?:{pattern})\b", text or "", re.I)}
    return found | _DOI_EXEMPTIONS if "district of innovation" in found else found


def _districts(text: str) -> list[str]:
    return [m.group(1).lower() for m in _DISTRICT_NAME_RE.finditer(text or "")]


# Dec 17, render 956: the Fort Worth Report's "2 schools will close as Mansfield ISD addresses budget, enrollment issues" (dek:
# "The school closures will be the first step in a larger plan to rightsize MISD"; lead: "Trustees unanimously made the decision
# Tuesday night") was held as the same news as WFAA's Monday-morning "Mansfield ISD to discuss proposed school closures tonight":
# the board's vote is news after a post that said the plan would be discussed. A decision told again stays one story (render 778)
_PLAN_DECIDED_RE = re.compile(r"\b(?:approv(?:e|es|ed)|pass(?:es|ed)|adopt(?:s|ed)|"
                              r"vot(?:e|es|ed)\s+(?:\d+-\d+\s+|unanimously\s+)?(?:to|for|against|in favor)\b|"
                              r"voted unanimously|unanimously (?:voted|approved|decided)|decided|made the decision|"
                              r"renew(?:s|ed)|reject(?:s|ed)|scrap(?:s|ped)|green-?light(?:s|ed)|finaliz(?:es|ed)|OKs|OK['’]?d|"
                              r"will (?:close|be closed|shut(?: down)?|consolidate|merge))\b", re.I)
_PLAN_OPEN_RE = re.compile(r"\?|n['’]t\b|\b(?:(?-i:may)|could|might|would|whether|if|not|yet to|"
                           r"(?:to|will) (?:vote|review|consider|discuss|weigh|decide)|votes? on|"
                           r"vote (?:is )?(?:set|scheduled|expected)|ahead of|discuss(?:es|ing)?|consider(?:s|ing)?|"
                           r"weigh(?:s|ing)?|propos(?:es|ing))\b", re.I)


def plan_decided(title: str, summary: str = "") -> bool:
    """The headline says the board decided (a vote, an approval, a closing that is settled: "will close"), in a sentence with
    no vote still ahead, no question and no "could"; a headline with none of that either way goes by the lead's first sentence."""
    heads = [s for s in re.split(r"(?<=[.!?])\s+", title or "") if s.strip()]
    if any(_PLAN_DECIDED_RE.search(s) and not _PLAN_OPEN_RE.search(s) for s in heads):
        return True
    if any(_PLAN_OPEN_RE.search(s) for s in heads):       # "to discuss", "to vote", "weighs": the decision is still ahead
        return False
    first = re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=1)[0]
    return bool(_PLAN_DECIDED_RE.search(first) and not _PLAN_OPEN_RE.search(first))


# Dec 17, render 958: FOX 4's "Mansfield ISD approves plan to consolidate campuses amid $20M shortfall" (the board's Tuesday vote)
# was drafted while the Fort Worth Report's "2 schools will close as Mansfield ISD addresses budget, enrollment issues" (the same
# vote, with the district's own photo of its buses) waited to be drafted again. Had the Report's gone out first, FOX 4's would
# have come back as news of its own: that headline tells the decision without the word "plan", so it never counted as a district
# plan. A closing for a weather day, a threat or a holiday is no plan, and a budget named beside a decision is its reason
_TEMPORARY_CLOSURE_RE = re.compile(r"\b(?:weather|ic[ey]|snow\w*|sleet|storms?|freez\w*|power (?:outages?|loss)|outages?|"
                                   r"boil[- ]water|water main|threats?|gas leak|flood\w*|holidays?|"
                                   r"early (?:release|dismissal)|tomorrow)\b", re.I)
_CONTEXT_TOPICS = {"budget"}


def _district_plan_story(text: str, decided: bool) -> bool:
    """A story about a district plan: one still being weighed (a plan, a proposal, a vote ahead), or the decision on one of a
    plan's subjects (closures, boundaries, a calendar ...) told without the word, unless it closes schools for the weather, a
    threat or a holiday."""
    if _PENDING_PLAN_RE.search(text or ""):
        return True
    return decided and bool(_plan_topics(text) - _CONTEXT_TOPICS) and not _TEMPORARY_CLOSURE_RE.search(text or "")


def same_district_plan(title: str, summary: str, posted_title: str) -> bool:
    """A post in the last two days said a school district is weighing a plan; a story that says the same district is weighing a
    plan on the same thing (a District of Innovation plan covers its exemptions) is the same news. Only the headlines name the
    district: a lead's mention of another district is background. The board's decision after a post that only said the plan
    was coming up is news of its own. A headline that tells the decision on a plan's subject without the word ("2 schools will
    close as Mansfield ISD ...") is that plan, decided (render 958)."""
    mine = f"{title or ''} {(summary or '')[:300]}"
    decided, posted_decided = plan_decided(title, summary), plan_decided(posted_title)
    if not (_district_plan_story(mine, decided) and _district_plan_story(posted_title or "", posted_decided)):
        return False
    if decided and not posted_decided:
        return False
    # a headline in title case can run words into the name ("Parents Push Back As Arlington ISD ..."): one name ending the other
    if not any(a == b or a.endswith(" " + b) or b.endswith(" " + a)
               for a in _districts(title) for b in _districts(posted_title)):
        return False
    shared = _plan_topics(mine) & _plan_topics(posted_title)
    if not (_PENDING_PLAN_RE.search(mine) and _PENDING_PLAN_RE.search(posted_title or "")):
        shared -= _CONTEXT_TOPICS
    return bool(shared)


# Dec 1, render 433: WFAA's "North Texas grandmother speaks out after grandson robbed of phone near Fort Worth middle school" came
# thirteen hours after FOX 4's "Man arrested after stealing Keller ISD middle school student's phone" went out (Fossil Hill
# Middle School is a Keller ISD campus in north Fort Worth): one theft, the family's reaction is not news of its own
_THEFT_RE = re.compile(r"\b(?:stole|steal(?:s|ing)?|stolen|robbed|robs?|robber(?:y|ies)|(?<!grand )thefts?(?! auto)|thie(?:f|ves)|snatch(?:es|ed|ing)?|"
                       r"carjack\w*|burglar\w*|shoplift\w*)\b", re.I)
_STOLEN_ITEM_RE = re.compile(r"\b(?:(?:cell ?)?phones?|iphones?|cars?|trucks?|vehicles?|wallets?|purses?|bikes?|bicycles?|"
                             r"catalytic converters?|packages?|guns?|firearms?|laptops?|cash|jewelry|trailers?|dogs?|puppies)\b", re.I)
_THEFT_SETTING_RE = re.compile(r"\b(?:elementary|middle school|high school|campus|store|mall|gas station|church|bus stop|"
                               r"parking lot|apartments?|park|school)\b", re.I)


def same_theft(title: str, summary: str, posted_title: str) -> bool:
    """A post in the last two days reported a theft; a story about the theft of the same thing at the same kind of place, with
    no arrest, charge or death the first did not have, is the same theft."""
    if not (_THEFT_RE.search(title or "") and _THEFT_RE.search(posted_title or "")):
        return False
    new_facts = {w.lower() for w in _FOLLOW_UP_RE.findall(title or "")} - {w.lower() for w in _FOLLOW_UP_RE.findall(posted_title or "")}
    if new_facts:
        return False

    def items(text: str) -> set[str]:
        return {re.sub(r"(?:ies|s)$", "", w.lower().replace("cell ", "").replace(" ", "")) for w in _STOLEN_ITEM_RE.findall(text or "")}

    def places(text: str) -> set[str]:
        return {w.lower() for w in _THEFT_SETTING_RE.findall(text or "")}
    # Dec 2, render 466: CBS Texas's "Child escapes Fort Worth man who used 'bear hug' to rob him near school, police say" named
    # the phone only in its lead ("... a middle school student who was walking to campus, stealing the boy's phone"), two days
    # after FOX 4's "Man arrested after stealing Keller ISD middle school student's phone" went out: the new story's lead counts
    mine = f"{title or ''} {(summary or '')[:300]}"
    return bool(items(mine) & items(posted_title)) and bool(places(mine) & places(posted_title))


def same_fire(title: str, summary: str, posted_title: str) -> bool:
    """A later story about the fire a post already covered: both are fires in the same city, and most of the posted headline's
    own words (the home, the workshop, the hour) are in the new story. A death, a cause or an arrest is news (_FOLLOW_UP_RE)."""
    if not fire_incident(posted_title) or not (fire_incident(title) or re.search(r"\bfires?\b", title or "", re.I)):
        return False
    if _FIRE_NOT_INCIDENT_RE.search(title or ""):
        return False
    new_facts = {w.lower() for w in _FOLLOW_UP_RE.findall(title or "")} - {w.lower() for w in _FOLLOW_UP_RE.findall(posted_title or "")}
    if new_facts:
        return False
    text = f"{title or ''} {summary or ''}".lower()
    posted = (posted_title or "").lower()
    places = [c for c in _FIRE_PLACES if re.search(r"\b" + re.escape(c) + r"\b", posted)]
    if not places or not any(re.search(r"\b" + re.escape(c) + r"\b", text) for c in places):
        return False
    if _FIRE_ROUNDUP_RE.search(title or "") and _FIRE_ROUNDUP_RE.search(posted_title or ""):
        return True                         # one city's run of fires, counted again: "multiple fires", then "27 fires"
    words = {w for w in re.findall(r"[a-z]{4,}", posted) if w not in _FIRE_GENERIC}
    for c in places:
        words -= set(c.split())
    if len(words) < 3:
        return False
    shared = {w for w in words if re.search(r"\b" + re.escape(w) + r"(?:s|es)?\b", text)}
    return len(shared) >= 3 and len(shared) >= 0.75 * len(words)


# Nov 27, render 296: FOX 4's 7:34 a.m. video "Fort Worth police searching for hit-and-run suspect" ("asking for the public's
# help identifying a driver") was its 9:22 p.m. story the page had posted ("Fort Worth motorcyclist recovering after
# hit-and-run", police footage of the driver) told again
_HIT_AND_RUN_RE = re.compile(r"\bhit[- ]and[- ]run\b", re.I)


def same_hit_and_run(title: str, summary: str, posted_title: str) -> bool:
    """Two hit-and-run headlines in the same city within the duplicate window are one incident, unless the new one reports
    what the first did not: an arrest, a charge, an identification, a death."""
    if not (_HIT_AND_RUN_RE.search(title or "") and _HIT_AND_RUN_RE.search(posted_title or "")):
        return False
    new_facts = {w.lower() for w in _FOLLOW_UP_RE.findall(title or "")} - {w.lower() for w in _FOLLOW_UP_RE.findall(posted_title or "")}
    if new_facts:
        return False
    low, posted = (title or "").lower(), (posted_title or "").lower()
    return any(re.search(r"\b" + re.escape(c) + r"\b", low) and re.search(r"\b" + re.escape(c) + r"\b", posted) for c in _FIRE_PLACES)


# Dec 9, render 691: KHOU's "What happened to Richard W. Powell? Fort Worth teen missing since 1984" (a 1984 missing-person case)
# was skipped as the same news as the morning's "Fort Worth ISD reports projected academic gains across grade levels amid state
# takeover": "Fort Worth" was taken for the explainer's subject. A city, a county or the region is where a story happens, never
# what an explainer is about
_EXPLAINER_PLACES = frozenset(_TARRANT_PLACES + _NON_TARRANT_PLACES + _INCIDENT_CITIES + OTHER_METROS) | _BROAD_PLACES | {
    "tarrant county", "dallas county", "denton county", "collin county", "parker county", "johnson county", "north texas",
    "south texas", "east texas", "west texas", "central texas"}


def explainer_of_posted(title: str, summary: str, posted_title: str) -> bool:
    """A 'What is X?' or 'What we know about X' piece about a subject a post already covered is that story again."""
    if not _EXPLAINER_RE.search((title or "").strip()):
        return False
    names = [n.lower() for n in _PROPER_RUN_RE.findall(title or "") if n.split()[0].lower() not in ("what", "who", "here's", "here’s")]
    names = [n for n in names if n not in _EXPLAINER_PLACES]
    return any(n in (posted_title or "").lower() for n in names)


def same_seat_news(title: str, summary: str, posted_title: str) -> bool:
    """Two headlines about the same numbered seat's contest, the newer one reporting no decision."""
    a, b = _seat_keys(title), _seat_keys(posted_title)
    if not any(x[1] == y[1] and (x[0] == y[0] or "seat" in (x[0], y[0])) for x in a for y in b):
        return False
    if not (_CONTEST_RE.search(title or "") and _CONTEST_RE.search(posted_title or "")):
        return False
    return not _DECISION_RE.search(title or "")


# Dec 5, render 542: the Texas Tribune's "Democrat who won North Texas House seat declared ineligible by secretary of state"
# was drafted the morning after FOX 4's "Democrat who won Texas House District 93 ruled ineligible to serve over past felony
# conviction" went out. A decision on a numbered seat is news once: a second outlet's report of the same decision is that news
# again, and the seat can be in the link alone ("North Texas House seat" in the headline, texas-house-district-93 in the link).
# A different decision on the seat (the ruling overturned, a winner sworn in, a special election called) is new news.
_SEAT_OUTCOMES = {
    "ineligible": re.compile(r"\b(?:ineligible|disqualif\w*|not eligible|barred from (?:taking office|serving|office|the ballot)|"
                             r"removed from (?:the )?ballot|kicked off (?:the )?ballot)\b"),
    "certified": re.compile(r"\b(?:certif(?:y|ies|ied|ication)|declared (?:the )?winner)\b"),
    "sworn in": re.compile(r"\b(?:sworn|swears|swearing)[- ]in\b|\btakes? (?:the )?oath\b"),
    "concedes": re.compile(r"\bconced(?:e|es|ed|ing)\b"),
    "overturned": re.compile(r"\b(?:overturn\w*|revers\w*|reinstat\w*|blocks? the ruling|appeal\w*)\b"),
    "upheld": re.compile(r"\b(?:upholds?|upheld|affirm\w*)\b"),
    "special election": re.compile(r"\bspecial election\b"),
    "vacant": re.compile(r"\b(?:vacant|vacancy|left empty|stays? empty)\b"),
}


def _slug_text(url: str) -> str:
    """The words of a link's last path part: '.../texas-house-district-93-ericka-lomick-felony-ineligible' ->
    'texas house district 93 ericka lomick felony ineligible'."""
    path = re.sub(r"[?#].*$", "", url or "").rstrip("/")
    return re.sub(r"[-_]+", " ", path.rsplit("/", 1)[-1]) if "/" in path else ""


def _seat_outcomes(text: str) -> set[str]:
    low = (text or "").lower()
    return {name for name, rx in _SEAT_OUTCOMES.items() if rx.search(low)}


def same_seat_decision(title: str, summary: str, posted_title: str, url: str = "", posted_url: str = "") -> bool:
    """A post reported a decision on a numbered seat (a winner ruled ineligible, certified, sworn in): a story about the same
    seat (its number in the headline, the lead or the link) reporting that decision and no other is that news again."""
    lead = " ".join(re.split(r"(?<=[.!?])\s+", (summary or "").strip(), maxsplit=2)[:2])
    headline = f"{title or ''} {_slug_text(url)}"
    posted = f"{posted_title or ''} {_slug_text(posted_url)}"
    a, b = _seat_keys(f"{headline} {lead}"), _seat_keys(posted)
    if not any(x[1] == y[1] and (x[0] == y[0] or "seat" in (x[0], y[0])) for x in a for y in b):
        return False
    done, now_said = _seat_outcomes(posted), _seat_outcomes(headline)     # what each headline (and link) reports
    return bool(done) and bool(now_said) and now_said <= done


# Dec 3, render 484: WFAA's "Most expensive NBA arena? New proposed Mavericks home ranks among priciest in the league" came
# after three posts on the Mavericks' downtown arena deal in 30 hours (the deal, the Wings' reaction, Plano's Stars arena), and
# its caption told the deal and the Wings' land again; three more takes on the deal waited in the pool. A team's arena or
# stadium project is one running story, and three posts in two days have covered it
_VENUE_PROJECT_RE = re.compile(
    r"\b(?:new|proposed|planned|future|downtown)\s+(?:[\w'’.&-]+\s+)?(?:arena|stadium|ballpark)s?\b|"
    # "New proposed Mavericks home"; a player who "finds new home" has moved teams, and a "new home run record" is a stat
    r"\b(?:new|proposed|planned|future|downtown)\s+[\w'’.&-]+\s+home\b"
    r"(?![\s-]+(?:runs?|games?|openers?|wins?|loss(?:es)?|stands?|crowds?|finale|record|court|ice|field|team|debut|schedule))|"
    r"\b(?:arena|stadium|ballpark)\s+(?:deal|plans?|proposal|project|talks|vote|funding|financing|site|reversal|move|district|"
    r"agreement|negotiations)\b|"
    r"\bmov(?:e|es|ed|ing)\s+(?:to\s+)?downtown\b|\brelocat(?:e|es|ed|ing|ion)\b", re.I)
VENUE_SAGA_POSTS = 3       # posts on one team's arena or stadium project in two days; a further take is dropped


def venue_project(title: str) -> bool:
    """A headline about a team's arena or stadium project ("Mavericks arena deal", "New proposed Mavericks home")."""
    return bool(_VENUE_PROJECT_RE.search(title or ""))


def venue_saga_covered(title: str, posted_titles: list[str], limit: int = VENUE_SAGA_POSTS) -> str | None:
    """The last of `limit` or more recent posts on the arena or stadium project of a team this headline names, else None.
    Headlines only: a game recap's summary can mention the arena talks in passing."""
    if not venue_project(title):
        return None
    teams = _named_teams(title)
    if not teams:
        return None
    hits = [t for t in posted_titles if venue_project(t) and _named_teams(t) & teams]
    return hits[-1] if len(hits) >= limit else None


_WORDS = {"1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine", "10": "ten"}


def _digits_to_words(text: str) -> str:
    return re.sub(r"\b(10|[1-9])\b", lambda m: _WORDS[m.group(1)], text or "")


def _stem(word: str) -> str:
    """reopens/reopen, years/year, explosions/explosion: enough for two headlines about one event to meet."""
    for end in ("ies", "es", "s", "ed", "ing"):
        if len(word) > len(end) + 3 and word.endswith(end):
            return word[:-len(end)] + ("y" if end == "ies" else "")
    return word


# Texas places that are also people's names: Nov 24, ESPN's "Cardinals fire DC Rallis; Austin takes over on interim basis" (a
# coach named Austin) counted as a Texas story. These need a place's context to count.
AMBIGUOUS_PLACES = ("austin", "tyler", "irving", "allen", "sherman", "temple", "marshall", "denton", "kyle", "victoria",
                    # DFW suburbs that are surnames or words: Merrick Garland, Christmas garland, mesquite smoke, Anthony
                    # Richardson, the McKinney-Vento Act (render 1236)
                    "garland", "mesquite", "mckinney", "richardson",
                    # Burt Lancaster and Lancaster, Pa.; Hernando de Soto and DeSoto County, Miss.; Addison Rae and Addison, Ill.;
                    # the singer Celina and Celina, Ohio (render 1242)
                    "lancaster", "desoto", "addison", "celina",
                    # Stephen Decatur's name on streets (Fort Worth's North Side has a Decatur Avenue) and the Decaturs of
                    # Georgia, Illinois and Alabama (render 1315); Aubrey, a first name (render 1473)
                    "decatur", "aubrey")
# Dec 24, render 1242: "20-year-old Lancaster woman shot, killed by 20-year-old man" and "Lancaster man charged with murder after
# girlfriend killed" named the town only as where the people live, and a high school by its town ("Allen HS football coach"):
# "<town> man", "<town> woman" and "<town> HS" are the town (a home, a family or a student may be a surname's or a university's)
_PLACE_CONTEXT_FMT = (r"(?:\b(?:in|at|near|from|of|to|outside|around|across)\s+{p}\b|\b{p}(?:'s|’s)?\s+(?:police|fire|isd|city|area|"
                      r"council|mayor|energy|fc|metro|market|airport|county|residents|school|schools|police department|-based|"
                      r"high school|hs)\b|\b{p}\s+(?:man|woman|men|women|teen|teenager|boy|girl|mother|father|mom|dad|resident|"
                      r"homeowner|homeowners)\b|"
                      r"\b{p},?\s+(?:texas|tx)\b|\b{p}-area\b|\b{p}-based\b)")
# Dec 26, render 1318: FOX 4's "Affidavit details claims that Garland boxing coach exploited teens' trust to sexually abuse them"
# (NBC 5's telling: "... sexual assault investigation of Garland youth boxing coach") scored "not local enough": a coach, a teacher
# or a pastor named by the suburb he works in is that suburb, as a man or a woman from it is. Only the DFW suburbs among the
# names above: "Temple basketball coach" is Temple University's and "Marshall football coach" Marshall University's, not the
# Texas towns', and Merrick Garland or a Christmas garland is never a coach or a teacher (nor, after their first names, are
# Anthony Richardson, Josh or Grayson Allen and Kyrie Irving)
_TOWN_ROLE_TOWNS = ("garland", "mesquite", "mckinney", "richardson", "lancaster", "desoto", "addison", "celina", "decatur",
                    "irving", "allen", "denton")
_TOWN_ROLE_FMT = (r"(?<!anthony )(?<!merrick )(?<!judy )(?<!josh )(?<!grayson )(?<!kyrie )\b{p}\s+(?:(?:youth|high|middle|elementary|school|boxing|football|basketball|baseball|softball|soccer|"
                  r"volleyball|wrestling|track|swim|swimming|gym|dance|karate|cheer|church|daycare|day-care|former|ex-|"
                  r"assistant|head|music|band|choir|private|charter|substitute|special)\s+){{0,2}}"
                  r"(?:coach|coaches|teacher|teachers|pastor|priest|officer|officers|firefighter|firefighters|nurse|doctor|"
                  r"dentist|employee|employees|student|students|landlord|daycare worker|bus driver|business owner)\b")
# Dec 26, render 1319: NBC 5's "Woman shot after threatening police during Decatur traffic stop, police say" scored "not local
# enough" (relevance 1: "in Decatur" in the lead only) while CBS News Texas' account of the same shooting was DFW crime: a
# traffic stop named by the suburb it happened in is that suburb's, as its police are. The same towns and first names as above
_TOWN_EVENT_FMT = (r"(?<!anthony )(?<!merrick )(?<!judy )(?<!josh )(?<!grayson )(?<!kyrie )\b{p}\s+traffic\s+stops?\b")
# Dec 26, render 1330: NBC 5's "Five years after deadly Garland shooting, a mother still waits for justice" ("... three teenage
# boys were shot and killed inside a Garland convenience store") was dropped as "not local enough (relevance 0 < 2)" while
# WFAA's account of the same killings was DFW crime: a shooting, a crash or a robbery named by the suburb it happened in is
# that suburb's, and so is "a Garland convenience store", "an Irving apartment". Only where the town opens the headline or
# follows an article, "deadly" or "after", none of which comes between a first name and its surname ("Darius Garland shooting
# slump" and "Ray Allen shooting record" are a guard's jump shot), and no plural that is also a verb ("Allen fires 4 TD
# passes" is the Bills quarterback); a store or a home only after "a" or "an", since "the Richardson home" may be a family's
_TOWN_INCIDENT_FMT = (r"(?:^|\b(?:a|an|the|deadly|fatal|after|following|since|before|during|amid)\s+){p}\s+"
                      r"(?:(?:triple|double|quadruple|mass|deadly|fatal|drive-by|road[- ]rage|hit-and-run|officer-involved|"
                      r"murder-suicide|mall|outlets?|school|home|house|apartment|church|nightclub|bar|restaurant|store|"
                      r"convenience\s+store|gas\s+station|freeway|highway|multi-vehicle|car|motorcycle|pedestrian)\s+){{0,2}}"
                      r"(?:shootings?|stabbings?|homicides?|killings?|murders?|slayings?|murder-suicides?|crash|wreck|"
                      r"collisions?|pileups?|standoffs?|robber(?:y|ies)|carjackings?|kidnappings?|abductions?|explosions?|"
                      r"fire|blaze|rampage|chase|manhunts?)\b|"
                      r"\ban?\s+{p}\s+(?:convenience\s+stores?|gas\s+stations?|stores?|homes?(?!\s+(?:d[eé]cor|runs?)\b)|residences?|"
                      r"apartments?|apartment\s+complex(?:es)?|neighborhoods?|businesses|business|restaurants?|bars?|"
                      r"nightclubs?|motels?|hotels?|churches|church|warehouses?|parking\s+lots?|intersections?|"
                      r"shopping\s+centers?|daycares?)\b")


# Dec 4, render 522: Variety's "Ex-Sony, Amazon Production Exec Glenn Gainor's Producers365 Forges U.K. Alliance With
# Manchester's House of Dogstar" passed as local news for "alliance", the keyword for north Fort Worth's AllianceTexas: the
# word is a partnership far more often than the place, which a story names as AllianceTexas, Alliance Airport, the Alliance
# area or corridor, or "in"/"at"/"near" Alliance (never "in alliance with")
_ALLIANCE_PLACE_RE = re.compile(r"\balliancetexas\b|\balliance(?:-area|\s+(?:airport|town center|texas|corridor|area|gateway|"
                                r"westport|global logistics hub|crossing|fort worth))\b|"
                                r"\b(?:in|at|near|around|across|to|from|outside)\s+(?:the\s+)?alliance\b(?!\s+with\b)")


# Dec 12, render 790: WFAA's "Forest Hill Police arrest fugitive wanted for attempted murder in California" (and FOX 4's "No
# injuries after house fire spreads to two sheds in Forest Hill") were dropped as "not local enough": the keywords named Tarrant
# County's bigger cities and left out the small ones around Fort Worth (Forest Hill, Everman, Kennedale, Lake Worth, Watauga,
# Richland Hills, Haslet, Pantego, ...). They are keywords now (config/sources.yaml). The ones that share a name with a place in
# another state count only where the headline does not name that other place (Lake Worth Beach in Florida, Watauga County in
# North Carolina, Forest Hill in Maryland), and Richland Hills does not count a second time inside North Richland Hills.
# (Westlake stays out: the Westlake that makes the news is the Austin school, KXAN's "Westlake's season ends in state semifinals")
_PLACE_NAMESAKES = {
    "lake worth": re.compile(r"\blake worth(?:\s+(?:beach|lagoon|inlet)\b|,?\s+(?:fla\b\.?|florida\b|fl\b))", re.I),
    "watauga": re.compile(r"\bwatauga(?:\s+(?:county|river|lake|medical)\b|,?\s+(?:n\.\s?c\.|nc\b|north carolina\b|tenn\b\.?|tennessee\b))", re.I),
    "forest hill": re.compile(r"\bforest hill,?\s+(?:md\b\.?|maryland\b|la\.|louisiana\b|ontario\b|toronto\b|london\b)", re.I),
    "richland hills": re.compile(r"\bnorth richland hills\b", re.I),
    "pleasant grove": re.compile(r"\bpleasant grove,?\s+(?:utah\b|ut\b|ala\b\.?|alabama\b)", re.I),
    # (render 1236) the Carrollton in Georgia and Kentucky, the Lewisville in North Carolina and Arkansas
    "carrollton": re.compile(r"\bcarrollton,?\s+(?:ga\b\.?|georgia\b|ky\b\.?|kentucky\b|mo\b\.?|missouri\b|ohio\b|"
                             r"va\b\.?|virginia\b|ill\b\.?|illinois\b|ala\b\.?|alabama\b|miss\b\.?|mississippi\b)", re.I),
    "lewisville": re.compile(r"\blewisville,?\s+(?:n\.\s?c\.|nc\b|north carolina\b|ark\b\.?|arkansas\b)", re.I),
    # (render 1242) the other states' Lancaster, DeSoto, Allen, Addison, Midlothian and Ellis County: Texas has no Lancaster,
    # DeSoto or Allen County
    "lancaster": re.compile(r"\blancaster(?:\s+county\b|,?\s+(?:pa\b\.?|penn\w*\b|calif\w*\b|ca\b|ohio\b|s\.\s?c\.|"
                            r"south carolina\b|neb\w*\b|n\.\s?h\.|new hampshire\b|england\b|uk\b))", re.I),
    "desoto": re.compile(r"\bdesoto(?:\s+(?:county|parish)\b|,?\s+(?:miss\w*\b|ms\b|fla\w*\b|la\.|louisiana\b|mo\b\.?|kan\w*\b))", re.I),
    "allen": re.compile(r"\ballen(?:\s+county\b|,?\s+(?:okla\w*\b|ok\b|ky\b\.?|kentucky\b|kan\w*\b|ind\w*\b|ohio\b))", re.I),
    "addison": re.compile(r"\baddison(?:\s+rae\b|,?\s+(?:ill\w*\b|il\b|vt\b\.?|vermont\b|ala\w*\b|mich\w*\b))", re.I),
    "midlothian": re.compile(r"\bmidlothian,?\s+(?:va\b\.?|virginia\b|ill\w*\b|il\b|scotland\b|edinburgh\b)", re.I),
    "ellis county": re.compile(r"\bellis county,?\s+(?:kan\w*\b|ks\b|okla\w*\b|ok\b)", re.I),
    "celina": re.compile(r"\bcelina,?\s+(?:ohio\b|oh\b|tenn\w*\b|tn\b)", re.I),
    # (render 1315) the Decaturs of other states, their Decatur Counties (Texas has none) and the streets named Decatur; the
    # Wise County of Virginia
    "decatur": re.compile(r"\bdecatur(?:\s+(?:county|street|st|avenue|ave|road|rd|boulevard|blvd|drive|dr)\b\.?|,?\s+(?:ga\b\.?|"
                          r"georgia\b|ill\.|il\b|illinois\b|ala\.|alabama\b|ind\.|indiana\b|tenn\.|tn\b|tennessee\b|iowa\b|"
                          r"kan\.|kansas\b|neb\.|nebraska\b|miss\.|mississippi\b|mich\.|michigan\b|ark\.|arkansas\b))", re.I),
    "wise county": re.compile(r"\bwise county,?\s+(?:va\b\.?|virginia\b)", re.I),
    # (render 1394) the Cleburne Counties of Alabama and Arkansas (Texas has none), Gen. Patrick Cleburne, the town's namesake,
    # and the roads named for the town (Old Cleburne Crowley Road is in Fort Worth and Crowley);
    # the Johnson Counties of Kansas, Iowa, Indiana, Missouri and the other states (Texas has its own, Cleburne's): one with its
    # state after it, or a sentence that names one of those states with it ("Johnson County judge blocks Kansas abortion law")
    "cleburne": re.compile(r"\bcleburne\s+county\b|\b(?:patrick|pat)\s+(?:r\.\s+)?cleburne\b|"
                           r"\bcleburne,?\s+(?:ala\.|al\b|alabama\b|ark\.|ar\b|arkansas\b)|"
                           r"\bcleburne[-\s]+crowley\b|\bcleburne\s+(?:road|rd|street|st)\b\.?", re.I),
    # (render 1421) the Six Flags parks that are not Arlington's: The Hollywood Reporter's "Six Flags Magic Mountain to Demolish
    # X2 Coaster After Brain Injury Claims Forced Its Closure" (a park in Valencia, California) scored local on "six flags" and
    # waited for a picture as Fort Worth community news. The keyword is for Six Flags Over Texas and Hurricane Harbor Arlington;
    # a headline naming another park is that park's town's news, and one naming no park (the company's) stays as it was
    "six flags": re.compile(r"\bsix flags['’]?\s+(?:magic mountain|great adventure|great america|great escape|over georgia|"
                            r"fiesta texas|st\.?\s+louis|new england|darien lake|discovery kingdom|frontier city|la ronde|"
                            r"m[eé]xico|america|white water|qiddiya|wild safari|kentucky kingdom|dubai|"
                            r"hurricane harbor\s+(?:splashtown|los angeles|concord|phoenix|oklahoma city|chicago|rockford|"
                            r"jackson|new jersey|oaxtepec|san antonio))\b", re.I),
    # (render 1473) the Aubreys whose first name is the Denton County town's: the actress, the singer and Drake, born Aubrey
    # Graham ("the return of Aubrey O'Day" is no town's news)
    "aubrey": re.compile(r"\baubrey\s+(?:plaza|o['’]day|graham|drake)\b", re.I),
    "johnson county": re.compile(r"\bjohnson county(?:\s+community college\b|,?\s+(?:kan\.|ks\b|ia\b|ind\.|mo\.|wyo\.|tenn\.|ky\.|"
                                 r"ga\.|ark\.|ill\.|neb\.|n\.\s?c\.))|"
                                 r"\bjohnson county\b[^.;!?]*?\b(?:kansas|iowa|indiana|missouri|wyoming|tennessee|kentucky|georgia|"
                                 r"arkansas|illinois|nebraska|north carolina)\b|"
                                 r"\b(?:kansas|iowa|indiana|missouri|wyoming|tennessee|kentucky|georgia|arkansas|illinois|nebraska|"
                                 r"north carolina)\b[^.;!?]*?\bjohnson county\b", re.I),
}

# A Dallas neighborhood is Dallas, for the DFW tier's keywords and for "another city's" community news (render 1077, at
# DALLAS_NEIGHBORHOODS); the Fort Worth keywords have no aliases.
# Dec 21, render 1121: FOX 4's "Gov. Abbott sets special election for Texas House District 93 after winner ruled ineligible"
# (lead: "Texas House District 93 is entirely within Tarrant County and includes parts of Fort Worth, Saginaw, and Haslet") was
# filed as Texas news and held by the day's politics cap, where a local story may go one past its cap on a slow day; the page's
# Nov 24 and Dec 4 posts on the same seat were filed as Texas news too. A legislative district that lies in Tarrant County is
# Tarrant County: the Texas House districts 90 to 99 and 101, and Senate District 9, under the 2021 maps
TARRANT_DISTRICTS = tuple(f"house district {n}" for n in (90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 101)) + ("senate district 9",)
PLACE_ALIASES = {"dallas": DALLAS_NEIGHBORHOODS, "tarrant": TARRANT_DISTRICTS}
# another state's legislature has its own District 93 ("Georgia House District 93 recount")
_OTHER_STATE_DISTRICT_RE = re.compile(r"\b(?:" + "|".join(re.escape(s) for s in OTHER_STATES if s != "mexico") + r")(?:['’]s)?\s+"
                                      r"(?:state\s+)?(?:house|senate)(?:\s+of\s+representatives)?\s+district\s+\d+\b", re.I)
_PLACE_NAMESAKES.update({d: _OTHER_STATE_DISTRICT_RE for d in TARRANT_DISTRICTS})


def _place_hit(kw: str, text: str) -> bool:
    if kw in _PLACE_NAMESAKES:
        text = _PLACE_NAMESAKES[kw].sub(" ", text)
    if kw == "alliance":
        return bool(_ALLIANCE_PLACE_RE.search(text))
    if kw not in AMBIGUOUS_PLACES:
        return _has_word(kw, text)
    if re.search(_PLACE_CONTEXT_FMT.format(p=re.escape(kw)), text):
        return True
    if kw not in _TOWN_ROLE_TOWNS:
        return False
    return bool(re.search(_TOWN_ROLE_FMT.format(p=re.escape(kw)), text)                 # render 1318
                or re.search(_TOWN_EVENT_FMT.format(p=re.escape(kw)), text)             # render 1319
                or re.search(_TOWN_INCIDENT_FMT.format(p=re.escape(kw)), text))         # render 1330


# Dec 26, render 1325: WFAA's "Woman stabbed in forehead by another woman over DoorDash order, police say" ("Police say the the
# victim asked the suspect for proof to pick up a DoorDash order, after which the suspect reportedly stabbed her ...") was
# dropped as "not local enough (relevance 0 < 2)": neither the headline nor the feed's one sentence names a place, but the
# station filed the item under Tarrant County (its feed tags it "tarrant-county"). An outlet's own county tag places the story
# as surely as its headline would: Tarrant County is this page's beat, a Dallas, Collin or Kaufman County tag the DFW tier's
# (where the other-city rules still read the headline), and a county outside the Metroplex is no keyword's at all
# (other_metro_tags files an out-of-market station's as that county's news)
def tagged_counties(story) -> str:
    """'tarrant county' for a feed item tagged "tarrant-county" or "Tarrant County" (several joined by '; '), else ''."""
    names = []
    for t in (getattr(story, "extra", None) or {}).get("feed_tags") or []:
        m = _COUNTY_TAG_RE.fullmatch(re.sub(r"\s+", "-", str(t).strip().lower()))
        if m:
            names.append(f"{m.group(1).replace('-', ' ')} county")
    return "; ".join(names)


# Dec 29, render 1447: NBC 5's "Six Flags to demolish X2 coaster amid reports of injuries and deaths" (filed under
# national-international; its lead: "Six Flags Magic Mountain in California will scrap its notorious X2 roller coaster ...", a
# story that "originally appeared on NBCLosAngeles.com") waited as Arlington community news for "Six Flags" in its headline:
# the rule for another park (render 1421) reads a headline that names the park, and this one names only the company. A
# headline that names the company is about the park its lead names: when the lead names another park and the story never names
# Arlington's, the headline's "Six Flags" is that other park
_COMPANY_KEYWORDS = ("six flags",)
_ARLINGTON_PARK_RE = re.compile(r"\bsix flags['’]?\s+(?:over texas|hurricane harbor\s+arlington)\b|\barlington\b", re.I)


def headline_company_is_another_park(kw: str, title: str, summary: str) -> bool:
    """Is the company a headline names ("Six Flags to demolish X2 coaster ...") the other park its lead names ("Six Flags Magic
    Mountain in California will scrap ...") in a story that never names Arlington's park (render 1447)?"""
    if kw not in _COMPANY_KEYWORDS or not summary:
        return False
    other = _PLACE_NAMESAKES[kw]
    return not other.search(title) and bool(other.search(summary[:400])) \
        and not _ARLINGTON_PARK_RE.search(title) and not _ARLINGTON_PARK_RE.search(summary)


def relevance_score(story: Story, keywords: list[str]) -> int:
    title = story.title.lower()
    summary = story.summary.lower()
    tagged = tagged_counties(story)                          # the outlet's own county filing counts as its headline's (render 1325)
    # and so does its page's dateline (render 1424): a place by construction, so "garland" needs no "Garland police" around it
    dateline = str((getattr(story, "extra", None) or {}).get("dateline") or "").lower()
    score = 0
    for kw in keywords:
        kw = kw.lower()
        names = (kw,) + PLACE_ALIASES.get(kw, ())          # a Dallas neighborhood counts as "dallas" (render 1077)
        if headline_company_is_another_park(kw, title, summary):
            continue                                        # another park's story names its owner, not Arlington (render 1447)
        if any(_place_hit(n, title) for n in names) or (tagged and any(_place_hit(n, tagged) for n in names)) \
                or (dateline and dateline in names):
            score += 2
        elif any(_place_hit(n, summary) for n in names):
            score += 1
    return score


def names_no_place(story: Story, rel: dict) -> bool:
    """Do neither the headline nor the teaser name a place or a team of any tier (local, DFW, Texas), and the outlet file the
    item under no county? Such an item's page is read for its dateline (render 1424: FOX 4's Arlington confession story)."""
    keys = [*(rel.get("keywords") or []), *(rel.get("dfw_keywords") or []), *(rel.get("texas_keywords") or [])]
    if relevance_score(story, keys):
        return False
    text = _plain(f"{story.title} {story.summary or ''}")
    return not any(w in text for w in PLACE_WORDS)


# Dec 29, render 1428: NBC 5's "Jerry: 'There will be some changes', but Schotty's 'passing those tests' despite lost season"
# (its lead: "Dallas Cowboys Owner and General Manager Jerry Jones joined 105.3 The Fan ...") scored 1 locally, for the
# Cowboys in its lead, and waited on the day's spent DFW share as Dallas news: the headline calls the owner and the coach by
# their nicknames and names no team. Its link does: ".../cowboys-owner-gm-jerry-there-will-be-some-changes-...". A station's
# slug is its own second headline; when the headline names no place or team of any tier, the slug is read with it.
def headline_names_no_place(story: Story, rel: dict) -> bool:
    """Does the headline alone name no place or team of any tier (local, DFW, Texas), with no county filing or dateline?"""
    import dataclasses as _dc
    keys = [*(rel.get("keywords") or []), *(rel.get("dfw_keywords") or []), *(rel.get("texas_keywords") or [])]
    if relevance_score(_dc.replace(story, summary=""), keys):
        return False
    return not any(w in _plain(story.title) for w in PLACE_WORDS)


# Dec 30, render 1457: KENS 5's "Man reports machete injury, is taken into custody after vehicle hits fire hydrant" (a San
# Antonio-area arrest for violating a protective order) came with the link of the station's Fair Oaks Ranch police-shooting
# story (".../fair-oaks-ranch-officer-shoots-man-advanced-pickaxe-sapd-...-texas-rangers-investigation/273-..."), and the slug's
# "texas rangers" scored it local: it went to the writer as Fort Worth news and was retried for a picture. A slug is the
# headline's second headline only when it tells the same story, two words of it in common past the small ones ("man", "the");
# the station that reuses a link files another story under it. And a slug's "texas rangers investigation" is the state police's
# investigators, as the story's own sentences say it (render 1355), unless the story is about baseball
_SLUG_SMALL_WORDS = frozenset("""the and for with from that this into after over about are was were has have had its his her but
not who what when where will would can could new man woman men women boy girl says said""".split())
_SLUG_LAWMEN_RE = re.compile(r"\btexas\s+rangers?(?=\s+(?:investigat\w*|reviews?|reviewing|reviewed|probes?|probing|division)\b)",
                             re.I)


def _slug_content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]{3,}", re.sub(r"['’]", "", (text or "").lower())) if w not in _SLUG_SMALL_WORDS}


def slug_tells_headline(title: str, slug: str) -> bool:
    """Does the link's slug tell the headline's story: two words in common, past the small ones (render 1457)?"""
    return len(_slug_content_words(title) & _slug_content_words(slug)) >= 2


def slug_local_relevance(story: Story, keywords: list[str]) -> int:
    """The local score with the link's article slug read as a second headline (render 1428), when the slug tells the
    headline's story and without the Rangers who investigate (render 1457)."""
    slug = _link_slug_words(story.url or "")
    if not slug or not slug_tells_headline(story.title, slug):
        return 0
    from .images.subject import _BASEBALL_RE
    if not _BASEBALL_RE.search(f"{story.title} {story.summary or ''} {slug}"):
        slug = _SLUG_LAWMEN_RE.sub(" ", slug)
    import dataclasses as _dc
    return local_relevance(_dc.replace(story, title=f"{story.title} {slug}"), keywords)


# Dec 30, render 1470: the Dallas Cowboys' own "Brian Schottenheimer: 'Not a Lot of Love Lost Between the Teams' | Press
# Conference" scored 1 (the team named in its description only) and was dropped as not local enough, as render 1402's press
# conference would have been once the blocklist let it by. A team's channel names its team in none of its titles: the
# channel's own filter keeps only its press conferences, highlights and moves, and its name is the headline's team
def channel_local_relevance(story: Story, keywords: list[str]) -> int:
    """The local score with a team channel's name read before its title: "Dallas Cowboys: Brian Schottenheimer: ..."."""
    import dataclasses as _dc
    channel = str((story.extra or {}).get("channel") or story.source or "").strip()
    if not channel:
        return 0
    return local_relevance(_dc.replace(story, title=f"{channel}: {story.title}"), keywords)


# Dec 29, render 1446: WFAA's "North Texas man arrested in connection with arson investigation following police chase, officials
# say" (its one sentence: "According to the Haltom City Police Department, officers recognized the suspect as a resident of the
# home on fire in a car, and tried to pull them over.") scored 1 locally, for Haltom City in its lead, and was dropped as another
# city's police blotter, the rule for a Dallas break-in. A headline that names the region where its city would go ("North Texas
# man arrested", "crash on North Texas highway") leaves the city to its story's opening, as the repeat check reads it (render
# 1417), and a Tarrant city or county there makes the story this page's own. The metro's name ("Dallas-Fort Worth", the airport's
# full name) is the region, never Fort Worth; a Dallas, Collin or Denton County opening keeps the story in the DFW tier
_METRO_NAME_RE = re.compile(r"\b(?:dallas\s*(?:[-–—/]|\band\b)?\s*(?:fort|ft\.?)\s*worth|(?:fort|ft\.?)\s*worth\s*[-–—/]\s*dallas)\b"
                            r"(?:\s+international\s+airport)?", re.I)


def lead_city_local_relevance(story: Story, keywords: list[str]) -> int:
    """The local score of a headline that names the region where its city would go ("North Texas man arrested ..."), with the
    Tarrant city or county its story's opening names read as the headline's (render 1446). 0 for any other headline."""
    if not _region_headline(story.title):
        return 0
    lead = _METRO_NAME_RE.sub(" ", (story.summary or "")[:400]).lower()
    places = {kw.lower() for kw in keywords
              if any(kw.lower() == p or kw.lower().startswith(p + " ") for p in _TARRANT_PLACES) and _place_hit(kw.lower(), lead)}
    if not places:
        return 0
    return local_relevance(story, keywords) + len(places)       # each place the lead names counts as the headline's (1 point more)


# Dec 14, render 867: Deadline's "Meg Cabot’s ‘Kissing Cowboys’ Series Adaptation In Works At Hulu With Erin & Sara Foster
# Producing" reached the session as local sports news: the "cowboys" that scored it local was the book's title in quotes, so
# the national gate never saw a Hulu development deal. A national outlet's headline is local for what it says, not for the
# names of the books, shows and songs it quotes (the Texas tier already reads it that way). A station's or a city's headline
# keeps its quotes: there they are mostly people's words ("Win or lose, we’re Cowboys") and its own city's things.
def local_relevance(story: Story, keywords: list[str]) -> int:
    """The local keyword score, with a national outlet's headline read without the titles it quotes, and every story read
    without the Rangers that are not the ballclub."""
    import dataclasses as _dc
    title = unquote_titles(story.title) if story.extra.get("national") else story.title
    # Dec 27, render 1355: KENS 5's "Texas Rangers investigating a shooting between police, man with pickaxe in Fair Oaks Ranch"
    # (a San Antonio suburb) scored local on "texas rangers" and went to a Fort Worth crime text card: the Rangers who investigate
    # a police shooting are the state police's investigators. Render 1227 took them out of the DFW and Texas checks only; the
    # local score reads the story the same way now (the lawmen, a park's, a high school's and the Power Rangers taken out), so a
    # police shooting elsewhere in Texas is that city's crime and the ballclub's own stories stay local
    linked = f"{story.title} {story.summary or ''} {story.url or ''}"
    title = without_examiners_county(without_other_rangers(title, linked))
    summary = without_other_rangers(story.summary or "", linked)
    if title != story.title or summary != (story.summary or ""):
        return relevance_score(_dc.replace(story, title=title, summary=summary), keywords)
    return relevance_score(story, keywords)


# Dec 30, render 1471: FOX 4's "Tarrant County medical examiner identifies 29-year-old killed in Midlothian crash" (a Waxahachie
# man whose pickup struck an 18-wheeler on U.S. 67 in Midlothian, in Ellis County) scored local on "Tarrant County" and was
# carried to tomorrow as Fort Worth traffic: the county in the headline is the office that named the dead, and the crash is
# where the headline puts it. A medical examiner's county before a death the headline places in another DFW city or metro
# scores nothing; the city scores as itself (a fatal Midlothian crash is regional news). A death the headline places in one
# of ours ("... pedestrian killed in Mansfield crash") or nowhere keeps the county
_EXAMINER_COUNTY_RE = re.compile(r"\btarrant county(?:'s|’s)?\s+(?=(?:chief\s+)?medical examiner|m\.?e\.?(?:'s|’s)?\s+office\b)",
                                 re.I)


def without_examiners_county(title: str) -> str:
    """The headline without "Tarrant County" before "medical examiner" when the death it reports is placed in another DFW city
    or metro and in none of ours (render 1471)."""
    m = _EXAMINER_COUNTY_RE.search(title or "")
    if not m:
        return title
    rest = _plain(title[:m.start()] + " " + title[m.end():])
    if any(re.search(r"\b" + re.escape(w) + r"\b", rest) for w in _TARRANT_PLACES):
        return title                      # "... killed in Mansfield crash": the death is ours
    others = sorted(set(_NON_TARRANT_PLACES) | set(OTHER_METROS), key=len, reverse=True)
    if not re.search(r"\b(?:in|near|outside)\s+(?:" + "|".join(re.escape(p) for p in others) + r")\b", rest):
        return title                      # the headline places the death nowhere else
    return title[:m.start()] + title[m.end():]


# Dec 7, render 632: NBC 5's "Dallas County reports second pediatric flu death of 2026-2027 season" was dropped as an obituary:
# any two years with a dash anywhere between them read as life dates, and so did a season ("shrink playoff field in 2027-2028
# season"), a show's run ("P!nk Live at Sphere 2027-2028") and a hyphenated word between two years ("2028 NBA All-Star Weekend,
# first time since 1990"); a school calendar ("2026-2027") would have gone the same way. Life dates are a birth year, a dash and
# the death date ("Aug. 17, 1942 – Nov. 28, 2026"), or a bare lifetime ("1932-2026"); a span of a few years is a season, a school
# year, a budget or a plan.
_LIFE_DATES_RE = re.compile(r"\b((?:19|20)\d{2})\s*[–—-]\s*((?:[A-Z][a-z]{2,8}\.?\s+\d{1,2},?\s+)?)((?:19|20)\d{2})\b")
# Dec 30, render 1471: the City of Arlington's "Free & Fun Events in Arlington: December 31, 2026 - January 6, 2027" (its weekly
# list of free events, on its site and its YouTube channel) was dropped as an obituary: a week's two dates, each with a month and
# a day, read as a birth and a death. A life ends on or before the day it is written about, and lasts longer than a season: a
# span whose last day comes after the story was published, or two full dates less than three months apart, is a schedule (a
# week of events, a run of shows, an exhibit). The Arlington list meets the roundup rule again, as its Dec 16-23 edition did
_SPAN_START_RE = re.compile(r"\b([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+$")
_SPAN_END_RE = re.compile(r"([A-Z][a-z]{2,8})\.?\s+(\d{1,2})")
_MONTH_ABBRS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _span_day(month: str, day: str, year: str):
    """The date a headline's "Nov. 28, 2026" names, or None when the word is no month."""
    from datetime import date as _date
    abbr = (month or "")[:3].lower()
    if abbr not in _MONTH_ABBRS:
        return None
    try:
        return _date(int(year), _MONTH_ABBRS.index(abbr) + 1, int(day))
    except ValueError:
        return None


def life_dates_title(title: str, published: datetime | None = None) -> bool:
    """"Jane Doe – June 29, 1932 – Nov. 8, 2026" or "Jane Doe (1932-2026)": a birth year, a dash, then the death date or year.
    A span that ends after `published`, or whose two full dates are under three months apart, is a schedule (render 1471)."""
    text = title or ""
    for m in _LIFE_DATES_RE.finditer(text):
        born, died = int(m.group(1)), int(m.group(3))
        if not (died >= born and (m.group(2) or died - born >= 10)):
            continue
        if m.group(2):
            em = _SPAN_END_RE.match(m.group(2))
            end = _span_day(em.group(1), em.group(2), m.group(3)) if em else None
            sm = _SPAN_START_RE.search(text[:m.start(1)])
            start = _span_day(sm.group(1), sm.group(2), m.group(1)) if sm else None
            if end and published and end > (published + timedelta(days=1)).date():
                continue                  # a last day still to come: a week of events, not a death
            if end and start and 0 <= (end - start).days < 92:
                continue                  # "December 31, 2026 - January 6, 2027" is a week's calendar
        return True
    return False


# Dec 9, render 679: the blocklist matched letters, not words: "rape" fired inside "skyscraper" (NPR's Houthi strike on
# Riyadh) and inside "Grapevine", a Tarrant County city, so every Grapevine story since late November was dropped (the
# Christmas Capital of Texas kickoff, Carol of Lights, Small Business Saturday, a Grapevine High coach on leave, GameStop's
# hometown news); "trump" fired inside "trumpet" and "puzzle" inside "puzzler". A term is a whole word now, its plural
# included ("executions", "podcasts"); the longer forms the old match caught on purpose are listed in the config
# ("child sexual", "child pornography", "raped", "rapist", "trumpian"); a term with punctuation ("photos:", "wfaa+") stays
# as written. A replay of every blocklist drop since Nov 22: 12 headlines pass now, 8 of them Grapevine stories
_BLOCK_RE: dict[str, "re.Pattern[str]"] = {}


def blocklist_hit(term: str, text: str) -> bool:
    """Does the text carry the blocklist term as a word (or its plural), not as letters inside another word?"""
    t = (term or "").lower().strip()
    if not t:
        return False
    pat = _BLOCK_RE.get(t)
    if pat is None:
        left = r"(?<![a-z0-9])" if t[0].isalnum() else ""
        right = r"(?:e?s)?(?![a-z0-9])" if t[-1].isalnum() else ""
        pat = _BLOCK_RE[t] = re.compile(left + re.escape(t) + right)
    return bool(pat.search((text or "").lower()))


# Dec 24, renders 1232-1233: the Fort Worth Report's "Commissioners court attendees hope to see criminal charges dismissed under
# new Tarrant County DA" (two men charged with disrupting a commissioners court meeting, and the DA-elect's plan to appoint an
# independent prosecutor) was dropped as a podcast: its lead names "Podcast host and activist EJ Carrion", one of the two men. A
# person known by a podcast is no episode of one: "podcast" before host, creator, personality or producer is someone's line of
# work. The episodes themselves stay the episode rule's (`podcast_episode`: a show's name before a colon, "the ... podcast hosts"
# in the dek, "on this week's episode of")
_PODCAST_ROLE_RE = re.compile(r"\bpodcasts?\s+(?:co-?)?(?:hosts?|creators?|personalit(?:y|ies)|producers?)\b", re.I)

# Dec 28, render 1404: NBC 5's "Ohio mom whose 16 kids were removed from squalid home gives birth to 17th child" (a national
# story, filed under national-international) was dropped as a podcast: its teaser, long as the article, says her lawyer "first
# revealed the news on last week's episode of Oxygen's ... podcast", then "said on the podcast" and "On the podcast, Stolly
# floated". A podcast named as the place someone said something is a source, as a newspaper is; 11 of the 15 podcast drops on
# disk fired on such a teaser (an actor's remarks, a lawyer's). The term asks the headline and the teaser's opening sentence,
# less "said on the ... podcast"; the episodes themselves are the episode rule's, which reads the whole teaser
_PODCAST_SAID_RE = re.compile(r"\b(?:said|says|say|told|tells|revealed|reveals|announced|announces|confirmed|confirms|admitted|"
                              r"admits|explained|explains|shared|shares|recalled|recalls|joked|jokes|claimed|claims|discussed|"
                              r"discusses|spoke|speaks|speaking|appeared|appears|appearing|appearance|interview(?:ed|s)?)\b"
                              r"[^.;!?]{0,40}?\b(?:on|to|in|during)\b[^.;!?]{0,90}?\bpodcasts?\b", re.I)


def _podcast_text(story: Story) -> str:
    """What the "podcast" term is asked of: the headline and the teaser's opening sentence, less a podcast named as where
    someone said something (render 1404) and a podcast host's line of work (render 1233)."""
    lead = re.split(r"(?<=[.!?])\s+", (story.summary or "").strip())[0]
    return _PODCAST_SAID_RE.sub(" ", _PODCAST_ROLE_RE.sub(" ", f"{story.title} {lead}"))


# Dec 28, render 1402: the Dallas Cowboys' YouTube "Brian Schottenheimer: 'A Bunch of Self-Inflicted Wounds' | Press Conference"
# ("pointing to costly penalties, offensive execution and continued struggles against the run") was dropped as "blocklist:
# execution": the term is there for the death penalty, and a team's execution is how it ran its plays. A qualifier of play
# (offensive, defensive, red-zone, sloppy ...) reads the word away, and on a sports feed the word counts only beside the death
# penalty's own words (death row, an inmate, a lethal injection, a stay or date of execution)
_PLAY_EXECUTION_RE = re.compile(r"\b(?:offensive|defensive|special[- ]teams|poor|sloppy|better|flawless|crisp|precise|lack of|"
                                r"red[- ]zone|situational|third[- ]down|fourth[- ]down|late[- ]game|in[- ]game|on[- ]field|"
                                r"game[- ]plan|play)\s+executions?\b|"
                                r"\bexecutions?\s+(?:on (?:offense|defense)|in the red zone|on (?:third|fourth) down|"
                                r"of the game plan|of (?:the |their |our )?plays)\b", re.I)
_DEATH_PENALTY_RE = re.compile(r"\b(?:death row|death penalty|death sentences?|sentenced to death|lethal injections?|inmates?|"
                               r"prisoners?|condemned|executed|put to death|clemency|stay of execution|execution dates?|"
                               r"scheduled execution)\b", re.I)


def blocked(story: Story, blocklist: list[str]) -> str | None:
    text = story.text()
    for term in blocklist or []:
        low = (term or "").strip().lower()
        seen = _podcast_text(story) if low == "podcast" else text
        if low == "execution":
            if story.category_hint == "sports" and not _DEATH_PENALTY_RE.search(text):
                continue                # a team's execution on a sports feed is how it played (render 1402)
            seen = _PLAY_EXECUTION_RE.sub(" ", text)
        if blocklist_hit(term, seen):
            return term
    if life_dates_title(story.title, story.published) and len(story.title) < 90:
        return "obituary (name + life dates)"
    if re.search(r"/obit", story.url or "", re.I) or re.search(r"\b(passed away|in loving memory|funeral services?)\b", text):
        return "obituary"
    return None


# Dec 27, render 1333: the blocklist is asked of the feed's headline and teaser, and the article's lead, read later when the
# teaser is short, was never asked: CBS News Texas's Dec 18 sentencing story (render 999) passed on its teaser ("State records
# list two previous child indecency offenses.") and its lead said "aggravated sexual assault of a child". The brand-safety
# subjects (relevance.lead_blocklist: sexual violence, child abuse, suicide) are asked of the lead too; the filler and
# national-politics terms are not, a lead that quotes a podcast or mentions the president is no reason to drop a local story
def lead_blocked(story: Story, terms: list[str]) -> str | None:
    """The brand-safety term the story's text carries once the article's lead has been read, if any."""
    text = story.text()
    return next((t for t in terms or [] if blocklist_hit(t, text)), None)


_WORD_RE: dict[str, "re.Pattern[str]"] = {}


# Nov 26, render 281: "holiday", "christmas" and "thanksgiving" were community words, and a title hit counts double, so on
# Thanksgiving a Fort Worth house fire with a rescue, a holiday-crash study and a restaurant story were all filed as community
# and held by its daily cap: the occasion says when, not what the story is; it decides only when nothing else does
OCCASION_WORDS = ("holiday", "holidays", "christmas", "thanksgiving")


def _has_word(word: str, text: str) -> bool:
    """Whole-word match so 'rain' does not fire on 'drainage' or 'art' on 'party'."""
    pat = _WORD_RE.get(word)
    if pat is None:
        pat = _WORD_RE[word] = re.compile(r"(?<![a-z0-9])" + re.escape(word.strip()) + r"(?![a-z0-9])", re.I)
    return bool(pat.search(text))


def _plain(title: str) -> str:
    """Feeds use non-breaking spaces, curly quotes and emoji: match on plain text."""
    t = unicodedata.normalize("NFKC", title or "").lower().replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", t)


_TITLE_CRIME_RE = re.compile(r"\b(?:convicted|sentenced|arrested|(?<!cardiac )arrests?|charged with|accused of|indicted|pleads? guilty|found guilty|"
                             r"charged in(?=.{0,60}\b(?:scam|fraud|scheme|murder|killing|death|shooting|stabbing|robbery|attack|case|theft|"
                             r"heist|assault|kidnapping|crash|ring|smuggling|trafficking|conspiracy)\b)|"
                             r"wanted|murder|homicide|shooting|stabbing|robbery|burglar\w*|ponzi|fraud|assault|kidnapp\w*|manhunt|suspect|"
                             # Dec 1, render 433: WFAA's "North Texas grandmother speaks out after grandson robbed of phone near Fort
                             # Worth middle school" was filed as community and drew the downtown skyline
                             r"robbed|stolen|stole(?! the show)|stealing(?! the show)|(?<!grand )thefts?(?! auto)|carjack\w*|shoplift\w*|"
                             # Dec 23, render 1211: FOX 4's YouTube "Trackdown: Thief nabs pricey Christmas tree from Fort Worth
                             # Home Depot in broad daylight" (no description) was filed as community for its Christmas tree, while
                             # FOX 4's article of the same theft was crime: a thief, or a porch pirate, is a theft ("The Book
                             # Thief" and a work's title in quotes stay)
                             r"(?<!book )(?<![\"“'‘])thie(?:f|ves)(?![\"”]|['’](?!s\b))|porch[- ]pirat\w*|"
                             r"solicit\w* (?:a |an )?(?:minor|child|teen|\d{1,2}-year-old|sex|prostitution)|solicitation of a minor|"
                             r"set(?:s|ting)? (?:a )?fires? (?:to|at|in|inside)|arson\w*|"
                             # Dec 4, render 527: KVUE's "Corpus Christi man gets 24 years in prison for meth trafficking tied to Texas
                             # Mexican Mafia" was filed as traffic: a prison term and a trafficker are crime ("spent 20 years in prison"
                             # is someone's past, and "traffic" itself stays traffic)
                             r"traffickers?|(?:for|in|of) (?:[\w-]+ ){0,2}trafficking|trafficking (?:charges?|ring|case|conviction|sting|"
                             r"operation|bust|investigation|scheme|conspiracy|network)|"
                             # Dec 22, render 1170: FOX 4's "Dallas man charged in human smuggling ring that transported migrants in car
                             # trunks" was filed as other and dropped as "another city's community feature": smuggling people, drugs or
                             # guns is crime, as trafficking is (a film called "Smugglers" is neither: the word needs its cargo or its ring)
                             r"(?:human|people|migrant|immigrant|alien|drug|gun|weapons?|firearms?|cash|cigarette)[- ]smuggl\w*|"
                             r"smuggl(?:e|es|ed|ing)\s+(?:\w+\s+){0,2}?(?:migrants|immigrants|people|drugs|guns|weapons|firearms|fentanyl|"
                             r"meth|cocaine|marijuana|narcotics)|smuggling (?:charges?|ring|case|conviction|sting|operation|bust|scheme|"
                             r"conspiracy|network)|"
                             r"(?<!spent )(?<!served )(?<!spending )(?<!serving )(?:\d+|life) (?:years? )?(?:in (?:federal |state )?prison|"
                             r"behind bars)|"
                             # Dec 9, render 682: FOX 4's "Texas man gets 20 years for 2025 Fort Worth crash that killed two
                             # 19-year-olds" (a Tarrant County jury's manslaughter verdict) was filed as traffic for "crash" and
                             # spent no crime post: a prison term handed down for a crash is a court story, and so is manslaughter
                             # ("I Got 26 Months for Under £200" is a Game Pass deal: years or life, and never "got")
                             r"(?:gets|given|handed|receives?|received|draws?|drew)\s+(?:\d+|life)(?:\s+years?)?\s+"
                             r"(?:for|after|in|behind)\b|(?:intoxication\s+)?manslaughter|"
                             # Dec 9, render 691: FOX 4's "Texas DPS trooper shoots, kills man during early morning traffic stop" (a
                             # passenger shot dead in McKinney) was filed as traffic for "traffic stop" and drafted as a traffic text
                             # card after the day's crime posts were used up: someone shooting someone dead is crime, wherever it was
                             r"(?:shoots?|shot)(?:,|\s+and)\s+kill(?:s|ed)?|fatally (?:shoots?|shot|stabs?|stabbed)|"
                             r"shot (?:dead|to death))\b", re.I)
# Dec 11, render 758: CBS News Texas's "4 North Texas men charged over alleged "kill list" targeting federal judges, members of
# Congress" (four Tarrant County men facing federal conspiracy charges) was filed as politics for "Congress", went past the day's
# spent crime posts, and drew Tucson's Hotel Congress from a web search for "Congress". Men charged "over", "after" or "following"
# something, or facing federal or murder charges, are charged with a crime as surely as "charged with": a crime story, and a
# happening that takes a picture of itself or none. A bill is not a charge: "charged over $500 in fees", "faces higher charges"
_CHARGED_OVER_RE = re.compile(r"\bcharged (?:over|after|following)\b(?!\s*\$)|"
                              r"\b(?:face|faces|faced|facing) (?:charges\b|(?:(?:new|additional|more|multiple|several|two|three|four|five) )?"
                              r"(?:(?:federal|state|criminal|felony|misdemeanor|capital|murder|assault|drug|weapons?|terrorism|conspiracy|"
                              r"fraud|theft|dwi|manslaughter|sex|abuse|kidnapping|robbery|burglary|arson) ){1,2}charges?\b)", re.I)


def charged(title: str | None) -> bool:
    """'4 North Texas men charged over alleged "kill list"', 'Driver charged after deadly crash', 'Officer faces assault charges':
    someone charged with a crime, however the headline puts it (render 758)."""
    return bool(_CHARGED_OVER_RE.search(title or ""))


# Dec 13, render 846: NBC 5's "Dallas bar owner speaks out after break-in, says other businesses were targeted" (a man on video
# taking bottles from a Bishop Arts bar) was filed as food for "bar", a title word that counts double, and drew the library's
# barbecue plate: a break-in, or a place burglarized, is a crime wherever it happened, and a happening that takes a picture of
# itself or none. Only the hyphenated noun is one ("a break in the rain" is weather, "TCU breaks into the Top 25" sports), and
# never a work's title in quotes (Peacock's series 'The Break-In' is television)
_BREAK_IN_RE = re.compile(r"\bbreak-ins?\b(?![\"”]|['’](?!s\b))|\bburglarized\b", re.I)


def break_in(title: str | None) -> bool:
    """'Dallas bar owner speaks out after break-in', 'String of break-ins hits Near Southside', 'Fort Worth church
    burglarized twice': a break-in, never a series called 'The Break-In' (render 846)."""
    return bool(_BREAK_IN_RE.search(title or ""))


# Dec 20, render 1077: NBC 5's "West Oak Cliff community left shaken after young parents killed days apart" (lead: two parents,
# both 21, "were shot and killed last week" at an apartment complex; "Dallas police haven't announced any arrests or said whether
# the shootings are connected") was filed as community for its headline's "community", which counts double: the community's fear
# is the angle, and the killings are the news. "Killed" alone is no crime word (crashes, fires and storms kill too), so a
# headline's killing is crime when the lead says the victims were shot or stabbed, and the headline names no crash, fire, storm
# or accident; a bill "killed" in committee is the Legislature's, whatever its lead says about a shooting.
_KILLED_TITLE_RE = re.compile(r"\b(?:killed|slain|gunned down)\b", re.I)
_OTHER_DEATH_TITLE_RE = re.compile(r"\b(?:crash\w*|collision|wreck\w*|fires?|blaze|burn\w*|storms?|tornado\w*|flood\w*|accident\w*|"
                                   r"drown\w*|explosion|blast|overdose\w*|bills?|measures?|amendments?|proposals?|deals?|plans?|"
                                   r"projects?|ideas?|feature|show|season|war|airstrike|strike|bombing|attack|film|movie|"
                                   r"documentary|docuseries|series|book|novel|podcast|play|musical|episode)\b", re.I)
_SHOT_LEAD_RE = re.compile(r"\b(?:shot and killed|fatally (?:shot|stabbed|wounded)|shot (?:to death|dead)|stabbed to death|"
                           r"gunfire|gunshots?|gunman|shootings?|homicides?|murder(?:s|ed)?)\b", re.I)


def violent_death(title: str | None, summary: str | None) -> bool:
    """'West Oak Cliff community left shaken after young parents killed days apart' over a lead where they 'were shot and
    killed': people killed by gunfire or a knife, however the headline puts them, is crime (render 1077)."""
    t = title or ""
    return bool(_KILLED_TITLE_RE.search(t)) and not _OTHER_DEATH_TITLE_RE.search(t) and bool(_SHOT_LEAD_RE.search(summary or ""))


# Nov 22: "North Texas traffic stop leads to arrest of armed man accused of soliciting 15-year-old on Snapchat" was filed as traffic
# Nov 24: "Georgia prison inmates charged in $1 million jury duty scam targeting North Texans" was filed as "other"
# Nov 26, render 278: "Man attempts to set fire to Dallas Family Dollar, DFR says" was filed as "other": someone setting a fire is crime
# a final score with its result is a game: "Mavrik Bourque ... scores his first goal for Nashville in 3-1 win" read as "other"
_GAME_RESULT_RE = re.compile(r"\b\d{1,3}-\d{1,3} (?:win|wins|loss|losses|victory|defeat|rout|shutout|comeback|upset)\b|"
                             r"\b(?:beat|beats|edges?|routs?|blanks?|downs|tops|outlast|outlasts|stun|stuns)\s+(?:the\s+)?(?-i:[A-Z])[\w.'’-]*"
                             r".{0,30}?\b\d{1,3}-\d{1,3}\b(?!\s*%)|"
                             r"\bscores? (?:his|her|their|a|the) (?:first |second |third |\d+(?:st|nd|rd|th) |game-winning |go-ahead |overtime )?"
                             r"(?:goal|touchdown|hat trick|run)\b|\bhat trick\b", re.I)
# Dec 12, render 784: NBC 5's "Big Game Friday: Mansfield Timberview vs. Argyle highlights" ("Check out our Big Game Friday
# highlights from Mansfield Timberview vs. Argyle") was filed as "other": neither line names a sport, so the day's sports count
# would have missed a playoff game. A game's highlights between two named sides, or NBC 5's high school football show, is a game;
# a debate, a forum, a hearing or a trial between two sides has highlights too, and stays what it is
_GAME_HIGHLIGHTS_RE = re.compile(r"\bbig game friday\b|\b(?:vs\.?|versus)\s[^.]{1,60}?\bhighlights?\b|"
                                 r"\bhighlights?\b[^.]{0,40}?\b(?:vs\.?|versus)\s", re.I)
_NOT_GAME_HIGHLIGHTS_RE = re.compile(r"\b(?:debates?|forums?|hearings?|trials?|court|lawsuits?|elections?|runoffs?|races? for)\b", re.I)


def game_highlights(title: str) -> bool:
    """'Big Game Friday: Mansfield Timberview vs. Argyle highlights', 'Highlights: Cowboys vs. Lions': a game, whatever sport
    the words leave out (render 784). A debate's or a trial's highlights between two sides are not."""
    return bool(_GAME_HIGHLIGHTS_RE.search(title or "")) and not _NOT_GAME_HIGHLIGHTS_RE.search(title or "")


def _game(title: str) -> bool:
    """A final score, a scoring play or a game's highlights: the story is a game."""
    return bool(_GAME_RESULT_RE.search(title or "")) or game_highlights(title)


_NOT_BREAKING_RE = re.compile(r"\b(?:active shooter|evacuation|lockdown|shelter in place|hazmat|explosion)\b(?=[^.]{0,40}\b(?:training|"
                              r"drills?|exercises?|course|program|preparedness|simulation|grant|funding)\b)|"
                              r"\b(?:training|drills?|exercises?|course|program|preparedness|simulation|grant|funding)\b[^.]{0,40}"
                              r"\b(?:active shooter|evacuation|lockdown|shelter in place|hazmat|explosion)\b", re.I)
# a flood-control project is public works, not weather: Nov 25, the City of Fort Worth's "Work session, special called meeting
# scheduled Dec. 1" (a Texas Water Development Board grant for "Lebow Flood Mitigation") was filed as weather and held by its cap
# Dec 3, render 482: The Hollywood Reporter's "'Dune' Stars Weigh in on Going Up Against 'Avengers: Doomsday'" was filed as sports
# for "Stars" and drawn with a college practice rink: a film's, a show's or a genre's stars are its cast, not the Dallas Stars
_NOT_SPORTS_RE = re.compile(r"\b(?:mighty morphin(?: power)?|power|park|state park|forest|army) rangers?\b|"   # Dec 6, render 589
                            # Dec 7, render 621: the City of Arlington's "$3.7 Million Asphalt Reclamation in Colonial Estates
                            # Neighborhood" was filed as sports for "Colonial" (the PGA Tour stop at Colonial Country Club): a
                            # neighborhood, a street, a school or a church named Colonial, or the colonial era, is no golf
                            r"\bcolonial[- ](?:estates|hills|heights|park|village|acres|gardens|place|manor|terrace|oaks|woods|"
                            r"parkway|pkwy|drive|street|avenue|road|lane|court|circle|apartments|homes|neighborhoods?|elementary|"
                            r"middle|high|school|church|baptist|era|style|styled|revival|times|williamsburg)\b|"
                            # Dec 7, render 623: the Fort Worth Report's "Chambliss named dean of TCU's Davis College of Science
                            # & Engineering" was filed as sports for "TCU" and drafted as a sports text card: TCU's colleges,
                            # deans, faculty and trustees are the university, never the Horned Frogs
                            r"\b(?:tcu|texas christian university)(?:['’]s)?\s+(?:(?!football|basketball|baseball|softball|soccer|"
                            r"volleyball|athletic|golf|tennis|track|swim|rifle|equestrian|beach)[\w&.’'-]+\s+){0,3}?"
                            r"(?:(?:college|school|institute|department) of|divinity school|honors college|deans?|provost|"
                            r"chancellor|professors?|faculty|researchers?|scientists?|trustees|regents|library)\b|"
                            r"\b(?:deans?|provost|chancellor|professors?|faculty|researchers?|scientists?) (?:at|of|for|from) "
                            r"(?:tcu|texas christian university)\b|"
                            # Dec 15, render 893: the City of Arlington's "Local Business Leverages Arlington EDC Programs for
                            # Continued Growth" was filed as sports for the team on the company's client list ("serves a range of
                            # clientele, including the Texas Rangers, City of Arlington, DFW Airport"): a team that buys from a
                            # company is the company's customer, never the story
                            r"\b(?:clientele|clients|customers)\s*,?\s+(?:include|includes|included|including|such as)\b[^.;]{0,160}|"
                            r"[’'”\"]\s*stars?\b|\b(?:movie|film|tv|television|hollywood|reality|pop|country(?: music)?|music|broadway|"
                            r"a-list|netflix|cast|rock|rap|k-pop|youtube|tiktok|soap|child|guest|co-|celebrity) ?stars?\b|"
                            r"\bstar-studded\b|\bstars? (?:in|of) (?:the )?(?:new |upcoming |hit )?(?:film|movie|series|show|sequel|musical)\b|"
                            # Dec 4, render 521: CultureMap's "John Travolta stars in twisty new film about JFK assassination in
                            # Dallas" (a review) was filed as sports for "stars" and became a sports text card
                            r"\bstars? (?:in|of) (?:the |a |an )?(?:[\w’'-]+ ){0,3}(?:film|movie|biopic|documentary|sequel|musical|"
                            r"thriller|remake|reboot|miniseries|sitcom)\b|"
                            # Dec 7, render 635: The Verge's "Here are the first photos from NASA's new Roman Space Telescope" became
                            # sports once its lead was read ("distant stars, galaxies, nebulas, and the center of the Milky Way") and
                            # waited behind the sports cap for a sports text card: the stars in the sky are astronomy, not the Stars
                            r"\b(?:distant|dying|newborn|neutron|binary|dwarf|exploding|shooting|falling|variable|sun-like|massive|"
                            r"ancient|faraway|far-off|(?:billions|millions|trillions|thousands|hundreds) of|clusters? of) stars\b|"
                            r"\bstars,? (?:and |or )?(?:galaxies|planets|nebulas|nebulae|black holes|exoplanets|comets|moons|asteroids|"
                            r"supernovae|supernovas)\b|"
                            r"\b(?:galaxies|planets|nebulas|nebulae|black holes|exoplanets|comets|moons|asteroids|supernovae|"
                            r"supernovas),? (?:and |or )(?:[\w-]+ ){0,2}stars\b|"
                            r"\bstars (?:in|across|over|of|filling|light(?:ing)? up) the (?:[\w-]+ )?sky\b|\bunder the stars\b|"
                            # a CFP who plans people's money is no playoff (render 1463)
                            r"\bcertified financial planners?\b(?:\s*\(\s*cfps?\s*®?\s*\))?|\bcfps?\s*®|"
                            r"\bcfp (?:board|professionals?|certifications?|certificants?|designations?|exams?|marks?)\b", re.I)
_NOT_WEATHER_RE = re.compile(r"\bflood(?:plain|way)s?\b|\bflood (?:mitigation|control|insurance|plains?|prevention|protection|"
                             r"risk reduction|infrastructure|bonds?|stud(?:y|ies)|maps?|projects?|channels?)\b"
                             # Nov 26, render 261: the Fort Worth Report's state-bird story ("Others hail the mockingbird") was
                             # drafted with a supercell: to hail someone, or to hail from somewhere, is not weather
                             r"|\ball hail\b|\bhail(?:s|ed|ing)? (?:the|as|from|a|an|it|its|their|his|her|our|this|that|him|them)\b"
                             # Dec 15, render 883: the Texas Tribune's "Detainees report hunger strikes at four Texas ICE facilities
                             # over living conditions" was filed as weather for "mold in the showers" in its lead, its only keyword: a
                             # shower stall, a shower room or a baby shower is not a rain shower ("a break in the showers" still is)
                             r"|(?<!\bbreak )(?<!\blull )(?<!\bpause )(?<!\bletup )\b(?:in|inside) the showers?\b"
                             r"|\bshowers? (?:stalls?|rooms?|curtains?|floors?|drains?|facilities)\b|\b(?:bridal|baby|wedding) showers?\b"
                             # Dec 15, render 900: the City of Arlington's "Put a Freeze on Winter Fire Risks" (home fire safety) was
                             # filed as weather for "freeze", and so was "Tarrant County approves tax freeze for seniors": to put a
                             # freeze on something, or a tax, hiring, rent or rate freeze, is a halt, not the cold ("a freeze on
                             # Tuesday night" still is)
                             r"|\b(?:put|puts|putting|place|placed|places|placing|impose|imposed|imposes|imposing|lift|lifted|lifts|"
                             r"lifting) (?:a|an|the) (?:[\w-]+ ){0,2}freeze on\b"
                             r"|\b(?:tax|taxes|hiring|rent|rate|price|wage|pay|salary|budget|spending|enrollment|admissions?|funding|grant|"
                             r"tuition|asset|credit|account|homestead) freezes?\b",
                             re.I)
# a council's meeting notice is local government, whatever its agenda lists (cold-weather preparations, a flood grant, a museum)
_MEETING_TITLE_RE = re.compile(r"\b(?:work sessions?|council meetings?|special[- ]called meetings?|city council|commissioners(?:'|’)? court)\b",
                               re.I)


def meeting_notice(title: str | None) -> bool:
    return bool(_MEETING_TITLE_RE.search(title or ""))


# Dec 14, render 856: the City of Arlington's "Arlington City Council Meets Tuesday, December 15, 2026" was drafted for 10:15
# with the city's "COUNCIL UPDATE" title graphic and captioned with the hours and the rooms ("The 3 p.m. afternoon work session
# will be held in the City Council Briefing Room ..."): another city's council meeting, when and where and nothing it will take
# up, is that city's government and no news here. Fort Worth's own notices stay (render 526's "City Council sets final 2026
# meeting for Tuesday" went out), and so does another city's notice that names what its council will decide.
_COUNCIL_NOTICE_TITLE_RE = re.compile(
    r"^(?:the\s+)?(?:(?P<city>[a-z][a-z .'’-]{1,40}?)\s+)?(?:city\s+council|council|commissioners(?:'|’)?\s+court)"
    r"(?:\s+(?:work\s+session|meeting|meetings))?\s+"
    r"(?:meets|meeting|meetings|to\s+meet|will\s+meet|set\s+to\s+meet|"
    r"sets\s+(?:its\s+)?(?:next\s+|final\s+)?(?:\d{4}\s+)?meetings?|schedules?\s+(?:its\s+)?(?:next\s+)?meetings?)\b", re.I)
_COUNCIL_BUSINESS_RE = re.compile(r"\b(?:consider(?:s|ing)?|vot(?:e|es|ing)|discuss(?:es|ing)?|approv(?:e|es|al)|public hearings?|"
                                  r"hears?|presentations?|briefings?(?! room)|ordinances?|resolutions?|contracts?|budgets?|"
                                  r"(?:re)?zoning|grants?|proposals?|appoint\w*|agenda (?:includes|items?)|items? (?:include|on the agenda))\b",
                                  re.I)


def other_city_council_notice(title: str, summary: str = "", source: str = "") -> bool:
    """'Arlington City Council Meets Tuesday, December 15, 2026', captioned with the hours and the rooms: another city's
    council meeting notice that names nothing the council will take up (render 856). The city is the headline's, or, when
    the headline says only "City Council", the publishing city's ("City of Arlington")."""
    m = _COUNCIL_NOTICE_TITLE_RE.search((title or "").strip())
    if not m:
        return False
    city = (m.group("city") or "").strip().lower()
    if city in ("", "city", "the city"):
        src = re.match(r"\s*city of\s+(.+)", source or "", re.I)
        city = src.group(1).strip().lower() if src else ""
    if not city or "fort worth" in city or "tarrant" in city:   # our own city's notices, and our own county's court, stay
        return False
    return not _COUNCIL_BUSINESS_RE.search(summary or "")


# Dec 7, render 625: WFAA's "City of Justin appoints veteran law enforcement leader Mark Hamilton as new police chief" waited
# behind the crime cap, and with room under it would have gone out as a crime text card: a department's chief being named,
# hired, sworn in or retiring is the city's personnel news, never a crime story. "Former Uvalde School Police Chief's lawyers
# seek names of Border Patrol witnesses" (a trial) and "Police chief arrested ..." stay crime
_CHIEF_PERSONNEL_RE = re.compile(
    r"\b(?:police|fire) chief\b[^.!?]{0,60}?\b(?:retire[sd]?|retiring|retirement|steps? down|stepping down)\b|"
    r"\b(?:appoints?|appointed|names?|named|selects?|selected|hires?|hired|picks?|picked|taps?|tapped|swears? in|sworn in|"
    r"welcomes?|introduces?)\b[^.!?]{0,80}?\b(?:police|fire) chief\b|"
    r"\b(?:new|next|interim) (?:police|fire) chief\b|\b(?:police|fire) chief (?:finalists?|search|candidates?)\b", re.I)


def chief_personnel(title: str | None) -> bool:
    """'Frisco names next fire chief', 'Georgetown police chief announces retirement': who runs a department, not a crime."""
    return bool(_CHIEF_PERSONNEL_RE.search(title or ""))


# Dec 17, render 973: NBC 5's "Tarrant County sheriff signals fresh start with judge-elect Alisa Simmons" (Sheriff Waybourn and the
# county judge-elect who will oversee county business, his office included, setting aside years of public clashes over the jail)
# was the evening's best-scored local story and waited behind the day's spent crime cap for "sheriff". A sheriff, a police chief or
# a district attorney dealing with the county's or the city's elected leaders (a fresh start, a clash, a meeting, oversight, a
# budget, an endorsement) is county or city politics, as a chief's appointment is (render 625). An arrest, a charge, a shooting or
# an investigation in the headline keeps it crime
_LAW_CHIEF = r"(?:sheriffs?|sheriff['’]s office|police chiefs?|district attorneys?|(?-i:DA))"
_ELECTED_LEADER = (r"(?:county judges?(?:[- ]elect)?|judge[- ]elect|commissioners?(?: court)?|commissioner[- ]elect|"
                   r"mayors?(?:[- ]elect)?|city council|council ?members?|councilm[ae]n|councilwom[ae]n|county leaders|"
                   r"county officials|(?:county|city|texas|state|new) leadership|governor|lawmakers?|legislators?)")
_OFFICIALS_RE = re.compile(rf"\b{_LAW_CHIEF}\b[^.!?]{{0,80}}?\b{_ELECTED_LEADER}\b|"
                           rf"\b{_ELECTED_LEADER}\b[^.!?]{{0,80}}?\b{_LAW_CHIEF}\b", re.I)
_OFFICIALS_CRIME_RE = re.compile(r"\b(?:arrest\w*|charged|charges|indict\w*|shoot\w*|shot|kill\w*|murder\w*|stabb\w*|"
                                 r"investigat\w*|suspects?|warrants?|raids?|convicted|sentenced|pleads?|bodycam|chase)\b", re.I)


def officials_politics(title: str | None) -> bool:
    """'Tarrant County sheriff signals fresh start with judge-elect Alisa Simmons': the county's officials and its elected
    leaders, not a crime (render 973)."""
    t = title or ""
    return bool(_OFFICIALS_RE.search(t)) and not _OFFICIALS_CRIME_RE.search(t)


# Dec 7, render 628: the City of Arlington's "Arlington Ranked #1 in 2026 National Night Out Awards" was filed as crime for the
# police department its summary named and waited behind the day's crime cap; with room under it, it would have gone out on a
# crime text card. National Night Out, Shop with a Cop and the like are neighborhoods meeting their officers: community news,
# with a picture of the event or none. A shooting or an arrest at one is still crime.
_POLICE_COMMUNITY_RE = re.compile(r"\bnational night out\b|\b(?:coffee|shop|shopping) with (?:a |the )?cops?\b|\bblue santa\b|"
                                  r"\bcitizens?(?:'|’)? police academy\b|\bpolice athletic league\b", re.I)
_INCIDENT_WORDS_RE = re.compile(r"\b(?:shot|shoot(?:ing|ings)?|stabb(?:ed|ing)|kill(?:ed|ing|s)?|dead|death|died|arrest(?:ed|s)?|"
                                r"crash(?:ed|es)?|robb(?:ed|ery|eries)|assault(?:ed|s)?|charged|suspects?|stolen|theft)\b", re.I)


def police_community_event(title: str | None) -> bool:
    """'Arlington Ranked #1 in 2026 National Night Out Awards': the neighborhoods' night with their officers, not a crime
    (Dec 7, render 628). 'Man arrested after fight at National Night Out party' is still one."""
    t = title or ""
    return bool(_POLICE_COMMUNITY_RE.search(t)) and not _INCIDENT_WORDS_RE.search(t)


# Dec 13, render 816: FOX 4's "North Texas mosque hosts interfaith gathering in response to recent attacks" (an Allen mosque
# opening its doors the day after the Milwaukee mosque shooting) was filed as crime for "shooting" in its lead, a fact from
# Wisconsin, and drafted as a crime text card. A house of worship or a faith group hosting a gathering, a vigil, a prayer service
# or an open house is its community's story, with a picture or none; a shooting, an arrest or a theft at one is still crime
_FAITH_PLACE_RE = re.compile(r"\b(?:mosques?|churche?s?|synagogues?|temples?|congregations?|parish(?:es)?|cathedrals?|gurdwaras?|"
                             r"chapels?|interfaith|faith (?:leaders?|communit(?:y|ies)|groups?))\b", re.I)
_FAITH_GATHERING_RE = re.compile(r"\b(?:hosts?|hosted|hosting|holds? (?:an? |its |their )?(?:vigil|prayer|service|gathering|open house)|"
                                 r"opens? (?:its |their )?doors|gatherings?|vigils?|prayer (?:services?|vigils?|walks?)|open house|"
                                 r"interfaith)\b", re.I)


def faith_gathering(title: str | None) -> bool:
    """'North Texas mosque hosts interfaith gathering in response to recent attacks': a congregation's gathering, community news
    (render 816). 'Man arrested after shooting outside church vigil' is still crime."""
    t = title or ""
    return bool(_FAITH_PLACE_RE.search(t) and _FAITH_GATHERING_RE.search(t)) and not _INCIDENT_WORDS_RE.search(t)


# a headline about a fire that happened is a fire story, whatever day it fell on: Nov 26, render 260, WFAA's "Home workshop
# sparks early morning fire on Thanksgiving in Fort Worth" was filed as community (its "Thanksgiving" outscored the fire).
# Dec 27, render 1367: WFAA's "1 man killed in Dallas motel fire, officials say" was breaking news only on a lead that said
# "firefighters"; a lead that said "A man died ..." filed it as "other" and dropped it as another city's community feature: a
# motel, a hotel, a trailer or a barn that burns is a fire that happened
_FIRE_TITLE_RE = re.compile(
    r"(?<!\bon )\b(?:house|home|apartment|duplex|condo|workshop|garage|warehouse|business|building|plant|vehicle|car|truck|grass|brush|"
    r"motel|hotel|inn|trailer|RV|camper|barn|shed|townhome|townhouse|dorm|"
    r"structure|commercial|church|school|restaurant|early[- ]morning|overnight|deadly|fatal|massive|major|large|\d-alarm|two-alarm|"
    r"three-alarm|four-alarm|thanksgiving|christmas|holiday|devastating|destructive|raging|intense|huge|"
    # Nov 27, render 301: "Dallas family escapes devastating Thanksgiving Day fire" was filed as community with a courthouse
    r"(?:thanksgiving|christmas|new year'?s|holiday) (?:day|eve|night|morning))\s+fires?\b"
    r"|(?<!\bon )\bfires?\s+(?:destroys?|destroyed|damages?|damaged|displaces?|displaced|guts?|gutted|engulfs?|engulfed|kills?|killed|"
    r"injures?|injured|breaks? out|broke out|spreads?|rips? through|tears? through|burns?|burned|burning|scorches?|scorched|"
    # Dec 21, render 1099: KVUE's "Fire causes closure of Whataburger near SH 130 in Hutto" was filed as "other" (and drew a
    # library photo of a Whataburger meal): a fire that closes, forces, leaves or threatens something is a fire that happened
    r"causes?|caused|closes?|closed|shuts? down|forces?|forced|leaves?|sends?|sent|claims?|claimed|consumes?|consumed|razes?|razed|"
    r"ravages?|ravaged|threatens?|threatened|erupts?|erupted|reignites?|reignited|chars?|charred|smolders?|smoldered)\b"
    r"|\b(?:sparks?|sparked|ignites?|ignited|battle|battles|battling|respond(?:s|ed|ing)? to|extinguish(?:es|ed)?|put out|douse[sd]?)\b"
    r"(?:\s+[\w'-]+){0,3}?\s+fires?\b"
    # Nov 27, render 308: NBC 5's "'Everything is under control' after fire at Aerospace facility: Weatherford fire chief"
    # was filed as "other": a fire at a named place is a fire
    r"|(?<!\bon )\bfires?\s+at\s+(?:a\s+|an\s+|the\s+)?(?:[\w'&.-]+\s+){0,3}?(?:facility|plant|home|house|apartment|apartments|"
    r"complex|building|business|warehouse|school|church|restaurant|store|shop|hotel|motel|factory|refinery|site|center|"
    r"yard|mill|barn|garage|depot|hangar|airport|mall|campus|stadium|arena|park)\b"
    # Dec 28, render 1388: FOX 4's "Man dies after barricading himself inside burning Dallas motel room, officials say" never
    # said "fire", so it was filed as "other" and dropped as another city's community feature: a burning home, motel, car or
    # building is a fire that happened. A place's name may stand between ("burning Dallas motel room", "burning North Richland
    # Hills home"); "fat-burning", "burning questions" and "Burning Man" are no fire
    r"|(?<![\w-])burning\s+(?:(?!(?:questions?|issues?|desires?|man|love)\b)(?-i:[A-Z])[\w'.-]*\s+){0,3}?"
    r"(?:houses?|homes?|mobile homes?|apartments?|duplex(?:es)?|condos?|townhomes?|townhouses?|motels?|hotels?|rooms?|"
    r"bedrooms?|buildings?|structures?|business(?:es)?|warehouses?|garages?|barns?|sheds?|trailers?|RVs?|campers?|cars?|"
    r"vehicles?|trucks?|SUVs?|vans?|bus(?:es)?|planes?|church(?:es)?|schools?|restaurants?)\b", re.I)
_FIRE_NOT_INCIDENT_RE = re.compile(r"\b(?:training|drills?|exercises?|prevention|safety tips?|awareness|grants?|academy|recruits?)\b", re.I)


def fire_incident(title: str | None) -> bool:
    t = title or ""
    return bool(_FIRE_TITLE_RE.search(t)) and not _FIRE_NOT_INCIDENT_RE.search(t)


# Dec 24, render 1226: CBS News Texas's (AP) "3 killed, 3 injured in Texas after warehouse under construction collapses" (a
# warehouse near Laredo, on the Mexican border) was "other" on its feed line and crime on its lead ("killing three people", "the
# Webb County Sheriff's Office said"), so the day's crime cap held it. A building, a roof, a crane or a trench that collapses is
# an accident that happened: breaking news, as a fire is, and in another metro it meets the other-metro rule as a fire there
# does. Talks, a deal, a market, a team or a player that collapses is not (no structure is named); "home", "house", "stage" and
# "floor" stay out ("home team collapses", "late-stage collapse", "House floor"), and so does Wall Street
_STRUCTURE = (r"(?:buildings?|warehouses?|roofs?|ceilings?|parking garages?|garages?|bridges?|overpass(?:es)?|cranes?|"
              r"scaffold(?:ing|s)?|(?:retaining )?walls?(?!\s+street)|balcon(?:y|ies)|structures?|trench(?:es)?|towers?|"
              r"apartments?|bleachers|decks?|tunnels?|mines?|grain bins?|silos?|billboards?|carports?|awnings?|dams?|levees?)")
_COLLAPSE_VERB = r"(?:collapses?|collapsed|collapsing|caves? in|caved in|cave-ins?|gives? way|gave way)"
_COLLAPSE_TITLE_RE = re.compile(
    r"\b" + _STRUCTURE + r"(?:\s+(?:under construction|under renovation|being built|being demolished))?\s+" + _COLLAPSE_VERB + r"\b"
    r"|\b(?:collapses?|collapsed|cave-ins?)\s+(?:at|of|on)\s+(?:an?\s+|the\s+)?"
    r"(?:(?!(?:deal|talks|plans?|bids?|negotiations|sale|merger|project|proposal|agreement)\b)[\w'.-]+\s+){0,3}?"
    r"(?:construction sites?|job ?sites?|work ?sites?|" + _STRUCTURE + r")\b", re.I)


def structural_collapse(title: str | None) -> bool:
    """A structure that collapsed: "warehouse under construction collapses", "trench collapse", "collapse at a Fort Worth
    construction site". Not a collapse of talks, a market or a team."""
    return bool(_COLLAPSE_TITLE_RE.search(title or ""))


# Dec 11, render 772: WFAA's "Fort Worth hotel reopens nearly three years after massive explosion" (the Sandman Hotel, January
# 2024) was filed as breaking news for "explosion" and drafted as a text card: an incident a year or years back is the story's
# history, and a reopening, a rebuild or an anniversary "after" it is today's news, never breaking news (or a text
# card). A new incident in the headline's own clause ("Fire breaks out at hotel that reopened after 2024 explosion") still is
_AFTER_CLAUSE_RE = re.compile(
    r"\b(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|several|many|a few|"
    r"(?:nearly|almost|more than|over|about|roughly) \w+)\s+(?:years?|months?)|(?:a|one)\s+(?:year|month))\s+(?:after|since)\b|"
    r"\b(?:reopen(?:s|ed|ing)?|re-open(?:s|ed|ing)?|rebuil(?:d|ds|ding|t)|anniversary)\b[^.]{0,40}?"
    r"\b(?:after|since)\b", re.I)


def aftermath_story(title: str | None) -> bool:
    """'Fort Worth hotel reopens nearly three years after massive explosion', 'Family rebuilds a year after tornado': the
    incident is the history of a story about today. Not when the clause before 'after' has an incident of its own (render 772)."""
    t = title or ""
    m = _AFTER_CLAUSE_RE.search(t)
    if not m:
        return False
    head = t[:m.start()]
    return not (fire_incident(head) or any(_has_word(w, head.lower()) for w in CATEGORY_KEYWORDS["breaking"]))


# Dec 18, render 1000: NBC 5's "State trooper who survived horrific crash inspires future healthcare workers in Grand Prairie"
# (Trooper Curtis Putz, struck at a crash scene in 2023, meeting ninth graders at Uplift Grand who had studied his medical
# case) was filed as traffic for "crash" and drafted as a traffic text card: a person who survived a crash, a shooting or a
# fire is the subject of a story about today, and the incident is their history. Their story is the community's, with their
# picture or none, unless the rest of the headline is news of its own ("Man who survived crash charged with DWI", "Shooting
# survivor testifies at trial", "Teen who survived crash that killed 3 friends ...")
_SURVIVOR_RE = re.compile(r"\b(?:who|that)\s+(?:(?:barely|narrowly|miraculously)\s+)?(?:survived|lived through|walked away from)\s+"
                          r"(?:[\w'’-]+\s+){0,4}?(?:crash(?:es)?|wrecks?|collisions?|shootings?|fires?|blaze|tornado(?:es)?|"
                          r"explosions?|attacks?|stabbings?|accidents?)\b|"
                          r"\b(?:crash|wreck|collision|shooting|fire|tornado|explosion|attack|stabbing) survivors?\b", re.I)
_SURVIVOR_NEWS_RE = re.compile(r"\b(?:dies|died|dead|death|killed|kills|charged|arrested|indicted|sentenced|convicted|pleads?|"
                               r"sues|sued|lawsuit|testif(?:y|ies|ied)|trial|verdict|jury|crash(?:es|ed)?|wrecks?|collisions?|shot|"
                               r"shootings?|stabbed|injured|hospitali[sz]ed|missing|fires?|blaze|explosion)\b", re.I)


# Dec 22, render 1160: NBC 5's "Five years after a fiery North Texas crash, survivor opens up about his invisible wounds" (Steven
# Hayes, burned in a December 2021 tanker crash on Loop 820 in North Richland Hills) was filed as traffic for "crash" and
# drafted as a traffic text card: the survivor came after a comma ("crash, survivor opens up"), which the survivor rule did not
# read. After a years-after clause, an incident, a comma and "survivor" are a survivor's story too
_AFTER_SURVIVOR_RE = re.compile(r"\b(?:crash(?:es)?|wrecks?|collisions?|shootings?|fires?|blaze|tornado(?:es)?|explosions?|"
                                r"attacks?|stabbings?)\s*,\s*(?:a\s+|the\s+|one\s+)?survivors?\b", re.I)


def survivor_story(title: str | None) -> bool:
    """'State trooper who survived horrific crash inspires future healthcare workers': the person is the story and the
    crash their history (render 1000); 'Five years after a fiery crash, survivor opens up' too (render 1160). Not when the
    rest of the headline is news of its own."""
    t = title or ""
    m = _SURVIVOR_RE.search(t) or (_AFTER_SURVIVOR_RE.search(t) if aftermath_story(t) else None)
    if not m:
        return False
    return not _SURVIVOR_NEWS_RE.search(f"{t[:m.start()]} {t[m.end():]}")
# "a windy weekend in store", "what's in store for ...": the idiom is not a shop (Nov 28, render 337)
_NOT_BUSINESS_RE = re.compile(r"\bin store\b(?![- ](?:pickup|only|shopping|purchases?|sales?|credit|deals?|prices?))", re.I)
# Dec 16, render 938: "its distinctive Tex-Mex sound" is the Northside's conjunto music, not a plate of enchiladas: "Tex-Mex"
# before a word for music or its players names a sound, and only the food keeps the food desk's word
_NOT_FOOD_RE = re.compile(r"\btex-mex\s+(?:sounds?|music|musicians?|bands?|conjunto|accordions?|polkas?|rhythms?|songs?|"
                          r"singers?|roots|style of music|beats?|tunes?)\b", re.I)
# Dec 18, render 985: the Texas Tribune's "Drawn out of his seat, Fort Worth's Marc Veasey leaves Congress calling for fair maps
# in all 50 states" (an exit interview with the congressman) was filed as events: "fair" tied "Congress", and the events desk
# comes first. "Fair" before what it qualifies (fair maps, fair prices, a fair trial, a fair share, free and fair elections,
# "it's not fair", "Is it fair?") is an adjective: only the fair itself (the State Fair, a job fair, Fair Park) is the events
# desk's word. The adjective is read away for the events desk alone, so "fair maps" stays the politics desk's
_NOT_EVENTS_RE = re.compile(r"\bfair(?=\s+(?:maps?|districts?|redistricting|lines|representation|elections?|voting|votes?|"
                            r"share|shares|trials?|hearings?|housing|pay|wages?|prices?|pricing|rates?|rents?|chance|shot|"
                            r"play|game|deal|treatment|use|market|value|lending|competition|labor|trade|warning|process|"
                            r"questions?|enough|weather|skies|oaks|and (?:square|balanced|impartial|equitable|transparent|"
                            r"just|honest|accurate|reasonable))\b)|\bfair(?=\s*\?)|"
                            r"\b(?:free and|not|isn't|wasn't|be|unfair and|it's|that's|is it|was it|it is|that is|is that) fair\b|"
                            # Dec 28, render 1403: NBC 5's "Starting Friday, a major change will impact Texas Lottery sales" (a state
                            # law: retailers must scan an ID for every lottery ticket from Jan. 1) was filed as events for "tickets" and
                            # dropped as another metro's event: a lottery ticket, a scratch-off and a parking or traffic ticket are no
                            # show's tickets
                            r"\b(?:lottery|lotto|scratch[- ]?off|scratchers?|powerball|mega millions|parking|speeding|traffic|"
                            r"red[- ]light|toll|citation)\s+tickets?\b",
                            re.I)
# Dec 30, render 1470: KXAN's "Lottery buyers in Texas will need IDs starting Jan. 1" (its feed: "... and will be limited to
# 100 tickets per transaction") was filed as events for "tickets" and dropped as another metro's event: render 1403 read away
# the tickets a story calls lottery tickets, and this one says only "tickets". In a story about the state's lottery games every
# ticket is a lottery ticket; a concert's ticket lottery ("a lottery for World Cup tickets") is not one of those games
_LOTTERY_GAME_RE = re.compile(r"\b(?:texas lottery|lottery (?:players?|buyers?|retailers?|sales|winners?|jackpots?|prizes?|"
                              r"commission|games?|drawings?|terminals?|purchases?|ids?)|lotto|powerball|mega millions|"
                              r"scratch[- ]?offs?|scratchers?)\b", re.I)
_TICKETS_RE = re.compile(r"\btickets?\b", re.I)
# Dec 31, render 1480: WFAA's "For one North Texas ad writer, the best scripts still start on a typewriter" (its feed: "...,
# an advertising writer and political consultant, cherishes vintage typewriters for their stories and tactile creativity")
# was filed as politics for "political" alone and would have taken a politics slot and a politics picture. A person's trade
# (a political consultant, strategist, scientist, analyst or reporter) says who someone is, not what the story is about:
# read away for the politics desk alone, so a story about an election, a council or a bill keeps its own words
_POLITICAL_TRADE_RE = re.compile(r"\bpolitical\s+(?:consultants?|strategists?|scientists?|science|analysts?|commentators?|"
                                 r"cartoonists?|reporters?|correspondents?|editors?|columnists?|advisers?|advisors?|"
                                 r"pundits?|operatives?|insiders?|experts?|observers?|historians?|writers?)\b", re.I)
# Dec 24, render 1231: CultureMap's lead "Ella Langley's Fort Worth-shot music video made headlines" scored a crime word: a
# place or a word joined to "shot" by a hyphen ("Fort Worth-shot", "locally-shot", "a flu-shot clinic", "a long-shot bid")
# says where something was filmed or what kind of shot it was, and nobody was shot: read away for the crime desk alone
_HYPHEN_SHOT_RE = re.compile(r"(?<=[a-z0-9])-shot\b", re.I)
# Dec 20, render 1089 (see CATEGORY_KEYWORDS["business"]): a food bank, a blood bank, a diaper bank and a riverbank are no bank,
# and the West Bank is a place: read away for the business desk alone, so "Tarrant Area Food Bank" stays the community's
_NOT_BANK_RE = re.compile(r"\b(?:(?:food|blood|diaper|milk|clothing|clothes|toy|book|seed|sperm|tissue|eye|cord blood|river|"
                          r"creek|west|left|right|east|south|north|outer|piggy|memory|data|power) banks?|riverbanks?|"
                          r"banks? of (?:the |a |an )?(?:[A-Z]\w+ )*(?:river|creek|lake|trinity|brazos|pond|canal|bayou)\b)",
                          re.I)
# Dec 9, render 702: NBC 5's "Walmart distribution center proposal raises concerns among Fort Worth neighbors" (a 164-acre
# rezoning) was filed as traffic for "Residents worry about traffic": in a land-use story, neighbors' worry that a project
# will bring traffic is the project's news, never a crash or a closure (and never a traffic text card)
_LAND_USE_RE = re.compile(r"\b(?:propos(?:al|als|ed|es)|rezon\w*|zoning|annex\w*|developments?|subdivisions?|"
                          r"(?:distribution|fulfil?lment|data) cent(?:er|re)s?|warehouses?|apartments?|townhomes?|acres?)\b", re.I)
_TRAFFIC_WORRY_RE = re.compile(r"\b(?:worr(?:y|ies|ied)|concerns?|concerned|fears?|feared|complain\w*|questions?|questioning)\b"
                               r"[^.]{0,60}?\btraffic\b|"
                               r"\btraffic\b(?=[^.]{0,30}?\b(?:concerns?|worries|fears|impacts?|stud(?:y|ies)|and noise)\b)|"
                               r"\b(?:increase|increases|increased|increasing|more|added|additional|extra|bring|brings|bringing|"
                               r"generate|generates|draw|draws)\s+(?:\w+\s+){0,2}traffic\b", re.I)


def land_use_traffic(title: str, text: str) -> str:
    """`text` with "traffic" taken out wherever a land-use story's neighbors worry a project will bring it."""
    if not _LAND_USE_RE.search(title or ""):
        return text
    return _TRAFFIC_WORRY_RE.sub(lambda m: re.sub(r"\btraffic\b", " ", m.group(0), flags=re.I), text)
_NOT_CRIME_RE = re.compile(r"\bcardiac arrests?\b|\bheart attacks?\b"
                           r"|\b(?:texas |state )?bar (?:foundation|association|exam|of texas)\b|\bstate bar\b"
                           r"|\bgrand theft auto\b"
                           r"|\b(?:a |the )?new sheriff in town\b"
                           # Dec 4, render 532: Deadline's "'Avengers: Doomsday' To Pay Tribute To Chadwick Boseman" was held back as
                           # crime for its lead's "we're gonna change the whole shot": a camera's shot, a flu shot and a jump shot are
                           # no shooting
                           r"|\b(?:whole|entire|camera|drone|aerial|tracking|establishing|close-up|opening|closing) shots?\b"
                           r"|\bshot(?:-for-shot| lists?\b| on (?:film|location)\b)"
                           r"|\b(?:flu|booster|covid(?:-19)?|vaccine|measles|rsv|allergy|tetanus|shingles) shots?\b|\bshot in the arm\b"
                           r"|\bshot clock\b|\b(?:jump|slap|wrist|tee|(?:three|3)-point|game-(?:winning|tying)|buzzer-beating) shots?\b"
                           r"|\b(?:blocked shots?|shots? on (?:goal|target)|shooting (?:guard|percentage|slump))\b"
                           r"|\b(?:a long shot|big shots|call(?:s|ed|ing)? the shots|parting shot)\b"
                           # Dec 11, render 761: The Verge's "Marvel’s Wolverine for PS5 is half off for the next several hours" was
                           # held back as crime for its page's "didn't exactly steal the spotlight": stealing the show is no theft
                           r"|\b(?:steal(?:s|ing)?|stole|stolen)\s+(?:the |a |their |his |her |its )?(?:show|spotlight|limelight|"
                           r"scene|headlines?|thunder|hearts?)\b"
                           # Dec 10, render 735: NBC 5's "From shelter dogs to police K9s: North Texas nonprofit gives overlooked
                           # pups a second chance" was filed as crime for "police" alone (a tie with "nonprofit", which crime wins)
                           # and held back by the crime cap: a police dog or horse is an animal and its handlers' story (its
                           # training, adoption or retirement), crime only when a crime word says so
                           r"|\bpolice (?:k-?9s?|dogs?|horses?|canines?)\b"
                           # Dec 21, render 1101: NBC 5's "Southlake cousins finish as fastest American men at Antarctic Ice
                           # Marathon, tied for 7th" was filed as crime for a runner's "we all wanted to do the most extreme
                           # marathon": wanting something is no "wanted" poster (wanted for, in, on or by a crime still is)
                           r"|\bwanted\s+(?:to|it|this|that|them|him|her|me|us|you|everyone|everything|something|nothing|more|"
                           r"a|an|the|some|our|their|his|my|your|its|out|back)\b", re.I)
# ("Texas Bar Foundation" is lawyers, not a bar: Nov 22 a young lawyers' grant was filed as food; "Grand Theft Auto VI" is a
# game, and its "theft" filed The Verge's GTA headlines as crime, which no national moment may be; "there's a new sheriff in
# town" is an idiom: Dec 1, render 454, MLB.com's Rangers introduction of Shota Imanaga)


# a police scene still under way is breaking news, not the day's crime roundup: Nov 23, FOX 4's "Police, SWAT units responding
# after 1 shot by barricaded suspect in Arlington home" waited behind the crime cap while the standoff went on
_ACTIVE_SCENE_RE = re.compile(r"\b(?:swat|standoff|barricaded|barricade situation|active shooter|shelter[- ]in[- ]place|lockdown|"
                              r"hostage|manhunt)\b", re.I)
_SCENE_OVER_RE = re.compile(r"\b(?:ends?|ended|over|arrested|in custody|surrender(?:s|ed)?|apprehended|captured|charged|identified|"
                            r"lifted|resolved|peacefully)\b|"
                            # Dec 12, render 792: FOX 4's "Dallas SWAT standoff suspect fired 40 shots at officers before arrest"
                            # was dropped as a scene still under way: an arrest the headline puts after the scene ended it
                            # ("resists arrest", "an arrest warrant" and "after an arrest attempt" do not)
                            r"\b(?:before|after|following|leads?\s+to|led\s+to)\s+(?:an?\s+|his\s+|her\s+|their\s+|the\s+)?"
                            r"arrests?\b(?!\s+(?:warrants?|attempts?))|\barrests?\s+made\b|"
                            # Dec 28, render 1403: CBS News Texas's "Irving DWI suspect shot, killed by officers after police chase,
                            # standoff and exchange of gunfire in Dallas, officials say" was dropped as a police scene under way since
                            # the story's own time: a standoff the headline puts after "after" is over, and so is one whose suspect
                            # officers shot or killed ("after the standoff began" and "SWAT standoff after a shooting" are not)
                            r"\b(?:after|following)\b[^.;:!?]{0,40}?\b(?:standoffs?|manhunts?|lockdowns?|hostage situations?)\b"
                            r"(?!\s+(?:began|begins|started|starts|continues|continued|drags|enters|entered|stretches|grows))|"
                            r"\b(?:shot|killed)(?:,?\s+(?:and\s+)?killed)?\s+by\s+(?:police|officers?|deputies|deputy|troopers?|swat|"
                            r"authorities|law enforcement)\b|"
                            r"\bsuspect\s+(?:is\s+)?(?:dead|dies|died|killed)\b|\b(?:dies|dead)\s+after\s+(?:an?\s+|the\s+)?"
                            r"(?:\S+\s+){0,2}?standoff\b", re.I)


def active_scene(title: str) -> bool:
    return bool(_ACTIVE_SCENE_RE.search(title or "")) and not _SCENE_OVER_RE.search(title or "")


# Dec 11, render 748: WFAA's "SWAT responds to Dallas apartments after assault suspect barricades himself, police say" (its lead
# "Dallas Police Department officers responded to the scene of a White Rock apartment at 3:50 p.m.", the feed dated 3:04 a.m.
# by an update) waited overnight behind the crime cap and was drafted for 7:19 the next morning: a scene still under way in
# the headline is news while it lasts. One that began hours ago, by the clock time its lead gives or by the story's own time,
# has ended by the post's slot, and the post would report it as going on.
SCENE_MAX_AGE_HOURS = 6.0
_SCENE_CLOCK_RE = re.compile(r"\b(?:at|around|about|near|shortly (?:before|after)|just (?:before|after))\s+(\d{1,2})(?::(\d{2}))?"
                             r"\s*([ap])\.?\s?m\b", re.I)


def stale_scene(story: Story, now: datetime, tz) -> str:
    """When a police scene the headline reports as under way began ('3:50 p.m. Thursday'), if that is over SCENE_MAX_AGE_HOURS
    before `now`; '' otherwise. The lead's clock time is read as the latest such time at or before the story's own time."""
    if not active_scene(story.title):
        return ""
    now_local = now.astimezone(tz)
    told = story.published.astimezone(tz) if story.published else now_local
    began = None
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", (story.summary or "").strip())[:2]:
        if _FUTURE_RE.search(sentence):
            continue                       # "the order will be lifted at 3 p.m." is not when the scene began
        m = _SCENE_CLOCK_RE.search(sentence)
        if m:
            hour = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
            if hour < 24 and int(m.group(2) or 0) < 60:
                began = told.replace(hour=hour, minute=int(m.group(2) or 0), second=0, microsecond=0)
                if began > told:
                    began -= timedelta(days=1)       # 3:50 p.m. in a story told at 3:04 a.m. was the afternoon before
            break
    if began is None:
        if story.published is None:
            return ""
        began = told
    if (now_local - began).total_seconds() / 3600 <= SCENE_MAX_AGE_HOURS:
        return ""
    clock = began.strftime("%I:%M").lstrip("0") + (" a.m." if began.hour < 12 else " p.m.")
    return f"{clock} {began.strftime('%A')}"


_CHARITY_DRIVE_RE = re.compile(r"\b(?:food (?:bank|pantry|distribution|drive|giveaway)|(?:toy|coat|blood|canned food|school supply|gift) drives?|"
                               r"(?:turkey|meal|backpack|toy) (?:giveaway|distribution)|"
                               # Dec 14, render 851: WFAA's "Fort Worth bar owner gives away hundreds of presents to families" tied
                               # "bar" with "families" and was filed as food & drink: presents, coats or turkeys handed out are
                               # the community's, whoever hands them out
                               r"(?:present|gift|bike|bicycle|coat|jacket|blanket|grocery) giveaways?|"
                               r"(?:gives?|giving|gave|hands?|handing|handed) (?:out|away) (?:\w+ ){0,3}?(?:presents|gifts|toys|coats|"
                               r"jackets|blankets|bikes|bicycles|backpacks|turkeys|groceries|school supplies|shoes)|"
                               # Dec 21, render 1128: FOX 4's "Mission Arlington runs free toy store for families ahead of
                               # Christmas" was filed as business for "store": a charity's free store gives the toys away
                               r"free (?:\w+ ){0,2}?(?:toy|christmas|holiday|gift|clothing|coat) (?:store|shop|closet)s?)\b", re.I)


# Dec 24, render 1244: FOX 4's "Christmas Miracle: Hundreds of toys stolen from South Dallas church replaced" (Toys for Tots
# trucked in donations) was held all afternoon as crime for "stolen", to be carried into Christmas Day as a crime text card: the
# theft was told the day before (CBS, Dec 23), and gifts that donors replaced are the community's answer to it. Stolen goods
# replaced, or donors, neighbors or a community giving after a theft, are the community's story, unless the headline also
# carries the case's own news (an arrest, a charge, a suspect)
_THEFT_WORD_RE = re.compile(r"\b(?:stolen|stole|steals?|stealing|theft|thefts|thie(?:f|ves)|burglar(?:s|ized|y|ies)?|grinch(?:es)?)\b", re.I)
_THEFT_ANSWER_RE = re.compile(r"\bstolen\b.{0,80}?\b(?:replaced|replenished|restocked)\b|"
                              r"\b(?:replac(?:e|es|ing)|replenish(?:es|ing)?|restock(?:s|ing)?)\s+(?:\w+\s+){0,5}?(?:stolen|taken)\b|"
                              # Dec 24, render 1246: CBS Texas' "North Texas comes together to save Christmas after
                              # donated toys stolen": the region, as its people, answers a theft
                              r"\b(?:communit(?:y|ies)|neighbors|neighbours|donors|strangers|residents|north texans|"
                              r"north texas|dfw|the metroplex|fort worth|tarrant county|"
                              r"church(?:es)?|toys for tots)\s+(?:\w+\s+){0,2}?(?:donat(?:e|es|ed|ing)|rall(?:y|ies|ied)|"
                              r"steps? up|stepped up|comes? together|came together|replac(?:e|es|ed))\b", re.I)
_THEFT_CASE_NEWS_RE = re.compile(r"\b(?:arrest\w*|charged|charges|accused|suspects?|indicted|sentenced|police (?:seek|search|"
                                 r"look|ask))\b", re.I)


def theft_answered(title: str | None) -> bool:
    """'Hundreds of toys stolen from South Dallas church replaced', 'Community donates nearly 3 times the toys stolen from
    church': the theft is the history and the donors' answer the news (render 1244), never a crime card. A headline that
    carries the case itself ('Suspect arrested after toys stolen ... replaced') stays the crime desk's."""
    t = title or ""
    return bool(_THEFT_WORD_RE.search(t) and _THEFT_ANSWER_RE.search(t) and not _THEFT_CASE_NEWS_RE.search(t))


def theft_answered_elsewhere(title: str | None, summary: str = "") -> bool:
    """Dec 24, render 1246: CBS Texas' "North Texas comes together to save Christmas after donated toys stolen" ("North Texas
    came together to overcome the disappointment that burglars left behind earlier this week when they stole toys meant for
    1,700 children") never names the South Dallas church whose toys they were, so no place rule saw it as Dallas's, while FOX 4's,
    NBC 5's and WFAA's tellings of the same gifts dropped as another city's community feature. A region's answer to a theft
    that the headline and lead never put on our side is the theft's city's story: on our side, it is ours."""
    if not theft_answered(title):
        return False
    text = _plain(f"{title or ''} {(summary or '')[:700]}")
    return not any(re.search(r"(?<![\w])" + re.escape(p) + r"(?![\w])", text) for p in _TARRANT_SIDE)


_SHOW_RE = re.compile(r"\b(?:pro wrestling|professional wrestling|wrestling (?:show|event|card)s?|lucha libre|wrestlemania|"
                      r"survivor series|royal rumble|summerslam|smackdown|monday night raw|aew dynamite|monster jam|monster trucks?|"
                      r"globetrotters)\b", re.I)


# Dec 4, render 521: CultureMap's "John Travolta stars in twisty new film about JFK assassination in Dallas" scored as crime
# for "assassination" and "murder" in the review: a film, a book or an exhibit about a crime is a work, not a crime story
# ("on" only after a film, a book or an exhibit: the Cowboys and Lions "always play on Thanksgiving Day")
_WORK_ABOUT_RE = re.compile(r"\b(?:film|movie|documentary|docuseries|biopic|miniseries|book|novel|memoir|podcast|exhibit|exhibition)s?\s+"
                            r"(?:about|on|chronicling|exploring|revisiting|retelling|based on)\b|"
                            r"\b(?:play|musical|opera|ballet)s?\s+(?:about|chronicling|exploring|revisiting|retelling|based on)\b", re.I)


# Dec 5, render 551: The Hollywood Reporter's "'Violent Night 2' Eyes Third Place at Box Office as 'Spider-Man: Brand New Day'
# Returns in Sleepy Weekend" was held back as crime: the film's plot ("thieves") tied "comedy" and "opening", and crime comes
# first. Past box-office reports landed in community (a Thanksgiving weekend), business, events or other: they are about films
_BOX_OFFICE_RE = re.compile(r"\bbox[- ]office\b", re.I)

# a headline about animals (a shelter's puppies, a rescued horse): a lead's cold or heat is what the animals went through,
# never a weather story unless the headline itself names the weather (render 740). A shelter alone may be a people's shelter
# ("emergency overflow shelter as cold settles in" stays weather)
_ANIMAL_TITLE_RE = re.compile(r"\b(?:pupp(?:y|ies)|kittens?|dogs?|cats?|pets?|animals?|horses?|ponies|cattle|calves|livestock|"
                              r"wildlife|animal (?:shelters?|services|control|rescues?))\b", re.I)
# Dec 19, render 1028: the Fort Worth Report's "How did Tarrant-tapped reservoirs hold up after a drought-stricken year?" (filed
# under Environment) was held for six hours as weather, behind the morning's forecast: its one-sentence summary's "lack of rain"
# was its only category word. A headline about the water supply (reservoirs, lake levels, water restrictions, the water
# district) is the water supply's story; the rain or the drought is why, and it stays weather only when its headline names
# the weather
_WATER_SUPPLY_TITLE_RE = re.compile(r"\b(?:reservoirs?|lake levels?|water levels?|water suppl(?:y|ies)|water restrictions?|"
                                    r"watering restrictions?|water conservation|drought restrictions?|water district|"
                                    r"water planning|water utilit(?:y|ies)|aquifers?)\b", re.I)
# Dec 21, render 1112: CBS News Texas's "Fuel leak halts launch countdown for SpaceX's super-sized Starship" ("Better weather is
# expected.") and NBC 5's "SpaceX preparing to launch super-sized Starship; fuel leak halted Sunday's attempt" ("Overcast skies
# may have prompted a delay anyway", "questionable weather") were filed as weather and held behind the morning's forecast as a
# second one: a launch's weather is its circumstance, and the story is the rocket's, whatever its headline says of the sky. The
# Houston Rockets are a team, written with a capital
_SPACE_LAUNCH_TITLE_RE = re.compile(r"\b(?:rocket|(?-i:rockets)|starship|spacex|falcon (?:9|heavy)|blue origin|new glenn|starbase|"
                                    r"spacecraft|spaceflight|space station|astronauts?|lift-?off|"
                                    r"launch (?:pad|window|countdown|attempt|tower|site))\b", re.I)


def space_launch_title(title: str) -> bool:
    """A headline about a rocket, a spacecraft or a launch (SpaceX, Starship, a launch countdown), render 1112."""
    return bool(_SPACE_LAUNCH_TITLE_RE.search(title or ""))


# Dec 23, render 1187: FOX 4's "DFW Airport sees 261,000 passengers on busiest holiday travel day as storms threaten flights"
# ("... as a North Texas Wind Advisory and U.S. storms threaten flight delays") was filed as weather for the advisory and the
# storms, and held behind FOX 4's 7:41 freeze forecast as the outlet's second forecast of the morning. The crowds are the story;
# the weather is what may slow them, in the clause after "as". The page's travel stories (Thanksgiving's 3.1 million travelers,
# the smooth start to the rush) went out as community; a headline whose own clause names the weather ("Holiday travel and weather
# impacts as storms head for North Texas", "Storms delay holiday travelers at DFW Airport") stays weather
_TRAVEL_CROWD_RE = re.compile(r"\b(?:passengers|travel(?:l)?ers|holiday travel|travel (?:day|rush|season|period|crowds?)|"
                              r"busiest (?:travel )?days?|security lines?|tsa)\b", re.I)
_TRAILING_CLAUSE_RE = re.compile(r"\s(?:as|amid|while|despite|with)\s.*$", re.I)


def travel_title(title: str) -> bool:
    """A headline about the crowds travelling (passengers, travelers, the busiest travel day) whose main clause names no
    weather: the storms that may slow them are its circumstance (render 1187)."""
    head = _TRAILING_CLAUSE_RE.sub("", title or "")
    names_weather = any(_has_word(w, head) or _has_word(w + "s", head) or _has_word(w + "es", head)
                        for w in CATEGORY_KEYWORDS["weather"])     # "Storms delay holiday travelers" names it
    return bool(_TRAVEL_CROWD_RE.search(head)) and not names_weather


# Dec 30, render 1455: CBS Texas's YouTube "DFW Airport to see thousands of travelers as holiday season wraps" (the airport
# "expects over 259,000 passengers to fly for New Year's weekend") was drafted for 9:21 am, a day after WFAA's "The busy travel
# season continues, with hundreds of thousands traveling through DFW" went out (8:31 am Dec 29), the page's fourth story on the
# airport's holiday crowds in eleven days: the crowds told again, by another outlet, with another day's count. Two headlines about
# the crowds through DFW Airport within two days are one story, unless one of them tells what slowed them (delays, cancellations,
# a ground stop, an outage, storms): those are news of their own ("Over 500 delays, 21 cancellations hit DFW Airport")
_DFW_AIRPORT_RE = re.compile(r"\bdfw (?:international )?airport\b|\bdallas[- ]fort worth international\b|"
                             r"\b(?:through|at|into|out of|from|via) dfw\b(?![- ](?:area|region|metro|metroplex|cities|suburbs?))",
                             re.I)
_TRAVEL_SLOWED_RE = re.compile(r"\b(?:delay(?:s|ed)?|cancel(?:s|led|ed|lations?)|ground stops?|outages?|shortages?|storms?|"
                               r"weather|ice|icy|snow|fog|diver(?:t|ted|sions?)|stranded|meltdown|glitch(?:es)?|shutdown|"
                               r"strikes?|closures?|closed|evacuat\w*|scare|lost luggage|long lines|chaos)\b", re.I)


def same_travel_crowd(title: str, posted_title: str) -> bool:
    """Two headlines about the crowds travelling through DFW Airport, neither telling what slowed them (render 1455)."""
    def crowd(t: str) -> bool:
        return bool(_DFW_AIRPORT_RE.search(t or "")) and travel_title(t) and not _TRAVEL_SLOWED_RE.search(t or "")
    return crowd(title) and crowd(posted_title)


# Dec 14, render 865: CBS Texas's follow-up "Left in a cooler in the freezing cold, 9 newborn North Texas puppies are now getting
# a second chance" named the cold in its headline, so it stayed weather and was drafted for 2:25 pm with the frost beat's picture
# (frosted trees over a pond in Hannover). What the animals were left in or lived through ("in the freezing cold", "survive
# freezing temperatures", "amid cold weather") is their circumstance, not the headline naming the weather. Advice is the
# weather's ("Keep pets inside as freezing temperatures arrive tonight", "Protect Your Pets, Plants and Pipes During Freezing
# Temperatures")
_WEATHER_CIRCUMSTANCE_RE = re.compile(r"\b(?:in|from|amid|during|despite|through|brav(?:e|ed|es|ing)|surviv(?:e|ed|es|ing)|"
                                      r"endur(?:e|ed|es|ing))\s+(?:the\s+|a\s+)?(?:[\w-]+\s+){0,2}?"
                                      r"(?:cold|heat|temperatures|temps|weather|freeze|chill)(?:\s+(?:weather|temperatures|temps|snap|spell))?\b",
                                      re.I)
_WEATHER_ADVICE_RE = re.compile(r"^\W*(?:help\s+)?(?:protect|keep|bring|prepare|prep|winterize|check on)\b|\bhow to\b|\btips\b", re.I)

# Dec 13, render 837: KENS 5's "North Texas restaurant chain’s Texas Rangers deal tangled in court with owners of oil company
# under FBI investigation" (Blue Mint Thai's lawsuit: only $175,000 of a promised $540,000 was paid to fund its deal with the
# Rangers) was filed as sports for "Rangers", tied with "restaurant" and "company", and drafted as a sports text card. The
# outlet filed it under money and business (its link's /article/money/business/, its feed's tags) and never under sports. A
# team's, league's or school's name alone makes no sports story when the outlet's own sections say business and never sports:
# the team is a party to a deal, a lawsuit or a sale. A story with a sports word (a game, a coach, football) stays sports, and
# so does one the outlet also filed under sports (WFAA's "Dallas launches executive team to spearhead downtown sports district
# with Mavericks", from its sports feed)
_BUSINESS_SECTIONS = {"business", "money", "economy"}
# Dec 13, render 844: WFAA's "DART underground rail gains fresh traction because of downtown Mavericks arena plan" (its link's
# /article/news/community/transportation/, its feed's tags: transportation, news, community, local) was filed as sports for
# "Mavericks" alone, and a sports story may take a team's picture or a sports text card. A subway plan is the region's
# transportation news, whatever arena it would serve: the outlet filed it under transportation and never under sports. The
# test for a sports section was "sport" anywhere in it, which read "transportation" (and "passport") as sports: a section is
# sports when a word in it starts with "sport" ("sports", "high-school-sports", "sportsday")
_TRANSIT_SECTIONS = {"transportation", "transit"}
_SPORTS_SECTION_RE = re.compile(r"(?<![a-z])sport")
_SPORTS_NAMES = {"tcu", "horned frogs", "frogs", "cowboys", "rangers", "mavericks", "stars", "fc dallas", "texas motor speedway",
                 "longhorns", "aggies", "razorbacks", "sooners", "panther city", "astros", "mlb", "nfl", "nba", "nhl", "mls",
                 "nwsl", "fifa", "concacaf", "lakers", "spurs", "celtics", "knicks", "clippers", "nuggets", "grizzlies",
                 "timberwolves", "pelicans", "suns", "trail blazers", "raptors", "cavaliers", "76ers"}


def outlet_sections(story: Story) -> set[str]:
    """The sections an outlet filed a story under: its feed's tags, the folders of its link and its feed's own name."""
    extra = story.extra or {}
    found = {str(t).strip().lower() for t in extra.get("feed_tags") or [] if str(t).strip()}
    try:
        path = urlsplit(story.url or "").path
    except ValueError:
        path = ""
    found |= {seg.lower() for seg in path.strip("/").split("/")[:-1] if seg}
    if re.search(r"\bsports?\b", str(extra.get("feed_title") or ""), re.I):
        found.add("sports")
    return found


def sports_desk(story: Story) -> bool:
    """The outlet filed the story under sports: a feed tag or a folder of its link ("Sports", /sports-general/horns-report/).
    Dec 28, render 1404: KXAN's "Sarkisian emphasizes ball security with heavy rain in Rose Bowl forecast" scored weather for
    "forecast" and "rain" over sports' "head coach": the coach's words before Friday's game are the sports desk's."""
    return any(re.fullmatch(r"sports?(?:-[a-z-]+)?", s) or s in ("horns-report", "high-school-sports")
               for s in outlet_sections(story))


def _team_named_on_desk(story: Story, text: str, desks: set[str]) -> bool:
    """A story the outlet filed under one of these desks and never under sports, whose only sports words are names."""
    sections = outlet_sections(story)
    if not sections & desks or any(_SPORTS_SECTION_RE.search(s) for s in sections):
        return False
    hits = [w for w in CATEGORY_KEYWORDS["sports"] if _has_word(w, text)]
    return bool(hits) and all(w in _SPORTS_NAMES for w in hits)


def team_named_in_business(story: Story, text: str) -> bool:
    """A story the outlet filed under business, never sports, whose only sports words are names (render 837)."""
    return _team_named_on_desk(story, text, _BUSINESS_SECTIONS)


def team_named_in_transit(story: Story, text: str) -> bool:
    """A story the outlet filed under transportation, never sports, whose only sports words are names (render 844)."""
    return _team_named_on_desk(story, text, _TRANSIT_SECTIONS)


# Dec 16, render 920: KHOU's "Texas basketball player returns to mother's embrace after 19 months in Indonesian prison" (Jarred
# Shaw, a former player, home in Dallas after a drug-possession term abroad) was filed as sports for "basketball" alone and
# drafted as a sports text card. Someone held in, or home from, a prison, a jail or a detention is the story, and the sport only
# says who: it takes the next desk its words name, or "other", and a picture of the person or no post. A sentence handed down
# is the crime title rule's, which runs first; a game is decided before the keywords are counted.
# Dec 16, render 921: NBC 5's "Emotional reunion as Dallas basketball player returns after detention in Indonesia" (the same
# Jarred Shaw homecoming) was filed as sports again: "after detention" had no "in"/"of" before the noun. The noun may follow
# "after" or "from" directly, and imprisonment and incarceration are such nouns too. The arrest abroad the summary recalls
# does not make the homecoming the crime desk's either, so the next desk is any but sports and crime
_PRISON_WORDS = "prison|jail|detention|captivity|imprisonment|incarceration"
_PRISON_STORY_RE = re.compile(
    r"\b(?:after|from)\s+(?:[\w’'-]+\s+){0,4}?(?:(?:(?:in|of)\s+(?:an?\s+|the\s+)?(?:[\w’'-]+\s+){0,2}?)?"
    r"(?:" + _PRISON_WORDS + r")|behind\s+bars)\b|"
    r"\b(?:freed|released|home|returns?|returned|returning)\s+from\s+(?:an?\s+|the\s+)?(?:[\w’'-]+\s+){0,2}?"
    r"(?:custody|" + _PRISON_WORDS + r")\b|"
    r"\b(?:wrongfully\s+)?(?:detained|imprisoned|jailed)\s+(?:in|abroad|overseas)\b", re.I)


def prison_story(title: str) -> bool:
    """A headline about someone held in, or home from, a prison, a jail or a detention (renders 920, 921)."""
    return bool(_PRISON_STORY_RE.search(title or ""))


# Dec 16, render 947: CultureMap Fort Worth's "TCU tennis star Cam Norrie weds at William and Kate's palace in London" (a
# former TCU player's Dec 5 wedding at Kensington Palace, filed under society) was filed as sports for "TCU" alone and drafted
# as a sports text card. A wedding is the story, and the team or the sport only says who: it takes the next desk its words
# name, or the feed's own, and as a ceremony it takes a picture of the wedding or none. "Wedded to", "Wed." for Wednesday, a
# wedding venue and a married couple are not weddings
_WEDDING_RE = re.compile(
    r"\b(?:weds|marries|ties the knot|tied the knot|tie the knot|tying the knot|(?:to|will) wed|"
    r"(?:gets?|got|getting|just) married|married (?:his|her|their|longtime|long-time|fianc[eé]e?|girlfriend|boyfriend|partner)|"
    r"exchanged? vows|says? ['‘’\"]?I do\b|"
    r"\w+(?:['’]s|s['’])\s+(?:[\w-]+\s+){0,2}?wedding|wedding (?:at|in|ceremony|day|vows))\b", re.I)


def wedding(title: str) -> bool:
    """A headline about someone's wedding (render 947): never a sports story, and a ceremony with a picture of it or none."""
    return bool(_WEDDING_RE.search(title or ""))


# Dec 13, render 847: WFAA's "North Texas police investigating fatal accident in Ellis County, authorities say" (a 67-year-old
# woman from Temple killed in a Saturday evening crash) was filed as crime for "police", twice in the headline, against the one
# "crash" of its lead, and waited all evening behind the day's spent crime posts with no traffic post made. WFAA filed it under
# traffic and incidents: police named only as the ones investigating a crash make a traffic story, which may take a traffic
# text card. A crime word beyond the police themselves (a shooting, an arrest, a chase's suspect) keeps it crime
_TRAFFIC_SECTIONS = {"traffic"}
_CRIME_SECTIONS = {"crime", "crimes", "courts", "police", "public-safety"}
_POLICE_NAMES = {"police", "fwpd", "deputies", "sheriff"}


def _police_named_on_desk(story: Story, text: str, desks: set[str]) -> bool:
    """A story the outlet filed under one of these desks and never under crime, whose only crime words name the police."""
    sections = outlet_sections(story)
    if not sections & desks or sections & _CRIME_SECTIONS:
        return False
    hits = [w for w in CATEGORY_KEYWORDS["crime"] if _has_word(w, text)]
    return bool(hits) and all(w in _POLICE_NAMES for w in hits)


def police_named_in_traffic(story: Story, text: str) -> bool:
    """A story the outlet filed under traffic and never under crime, whose only crime words name the police (render 847)."""
    return _police_named_on_desk(story, text, _TRAFFIC_SECTIONS)


# Dec 30, render 1453: WFAA's "Man killed Tuesday evening after being hit by moving car, Fort Worth police said" (filed under
# local news, never under crime) was drafted as a crime text card for the "police" of its headline: no traffic word names a car
# that hits someone, so every pedestrian's death was the crime desk's and spent a crime slot of the day ("Pedestrian killed after
# being struck by vehicle", "Man hit and killed by car"), while "Pedestrian killed on Mansfield Highway" was traffic for its
# highway. A person a car, a truck or a bus hit is a crash's victim: traffic. A crime the headline or lead names (a hit-and-run,
# a driver who fled or was arrested, drunk driving, a chase, street racing, a shooting, a car aimed at someone) or a crime desk
# keeps it crime
_STRIKING_VEHICLE = (r"(?:cars?|vehicles?|trucks?|pickups?(?:\s+trucks?)?|suvs?|vans?|buses|bus|semi-trucks?|semis?|18-wheelers?|"
                     r"tractor-trailers?|motorcycles?|drivers?|motorists?)")
_STRUCK_BY_VEHICLE_RE = re.compile(
    r"\b(?:hit|struck|run over|ran over|mowed down|pinned)\s+(?:and\s+killed\s+)?by\s+(?:a\s+|an\s+|the\s+)?"
    r"(?:(?:moving|passing|speeding|oncoming|rolling|runaway|reversing|backing|turning)\s+)?" + _STRIKING_VEHICLE + r"\b|"
    r"\bpedestrians?\s+(?:(?:is|was|were|are|has been|have been)\s+)?(?:hit|struck|killed|dies|died|dead|injured|hurt)\b", re.I)
_VEHICLE_CRIME_RE = re.compile(r"\b(?:hit[- ]and[- ]run|fled|flee(?:s|ing)?|left the scene|leaving the scene|arrest(?:s|ed)?|"
                               r"charged|charges?|suspects?|intoxicat\w*|dwi|dui|drunk(?:en)?|impaired|manslaughter|murder\w*|"
                               r"homicides?|stolen|steal\w*|chases?|pursuits?|shot|shooting|gunfire|road rage|intentional(?:ly)?|"
                               r"deliberate(?:ly)?|on purpose|street rac\w*|racing|carjack\w*|wanted|warrants?|assault\w*|"
                               r"attack\w*|weapon)\b", re.I)


def struck_by_vehicle(story: Story) -> bool:
    """A headline about someone a vehicle hit, which names no crime in it or in its lead, from an outlet that did not file it
    under crime (render 1453)."""
    if outlet_sections(story) & _CRIME_SECTIONS or not _STRUCK_BY_VEHICLE_RE.search(story.title or ""):
        return False
    return not _VEHICLE_CRIME_RE.search(f"{story.title or ''} {story.summary or ''}")


# Dec 17, render 951: WFAA's "'I don't know how to talk to horses.' Bodycam video shows Plano police safely corralling horse at
# busy intersection" ("Plano police officers helped corral a loose horse at an intersection to prevent it from being injured";
# filed under life/animals) was filed as crime for "police" alone and drafted as a crime text card for 6:28 am. Officers
# helping an animal the outlet filed under its animals desk make the animal's story, the community's, with a picture of it or
# none (render 740). A crime word beyond the police themselves (an arrest, a theft, a suspect), a harm or a search its headline
# or lead names (shot, killed, abandoned, cruelty, "seek help to identify") or a crime desk keeps it crime
_ANIMAL_SECTIONS = {"animals", "animal", "pets", "pet", "wildlife"}
_ANIMAL_HARM_RE = re.compile(r"\b(?:cruelty|abus(?:e|ed|ing)|neglect(?:ed|ing)?|abandon(?:ed|ing|s)?|dump(?:ed|ing)|starv(?:ed|ing)|"
                             r"hoard(?:er|ers|ing)|poach(?:ed|er|ers|ing)|slash(?:ed|es|ing)?|attack(?:ed|s)?|maul(?:ed|ing|s)?|"
                             r"bit(?:e|es|ten)|shoots|seek(?:s|ing)?|search(?:es|ing)? for|identify|investigat\w*|"
                             r"dog ?fight\w*|cock ?fight\w*)\b", re.I)


def police_named_with_animals(story: Story, text: str) -> bool:
    """A story the outlet filed under its animals desk and never under crime, whose only crime words name the police and
    whose headline and lead name no harm and no search (render 951)."""
    words = f"{story.title or ''} {story.summary or ''}"
    return _police_named_on_desk(story, text, _ANIMAL_SECTIONS) and not _INCIDENT_WORDS_RE.search(words) and \
        not _ANIMAL_HARM_RE.search(words)


# Dec 17, morning check-in: the Fort Worth Report's "'It wrote itself': How a Fort Worth dog and a child found a home in each
# other" (Jake, the dog of Fort Worth Fire Station 8, and the 3-year-old son of the fire department's communications
# specialist; filed under Arts & Culture) was filed as breaking news in every render from 944 to 953 for the "firefighters" of
# its lead, the only category word it names. Firefighters named in a story the outlet filed under a feature desk say who the
# story is about, not that something is burning: the next desk its words name, or the community's. A fire, a rescue, an
# injury or a crime word in its headline or lead ("a house fire", "rescued", "no one was hurt", "died"), or an emergency
# desk (crime, breaking news, weather, traffic), keeps it breaking news. A TEGNA "community" or CultureMap "city-life"
# section holds hard news too, so neither counts as a feature desk
_FEATURE_SECTIONS = {"arts & culture", "arts", "culture", "entertainment", "music", "film", "movies", "movie-news", "tv", "life",
                     "features", "feature", "heartwarming", "society", "religion", "home-design", "animals", "animal", "pets",
                     "pet", "wildlife", "food", "dining", "restaurants-bars", "events", "awards", "holidays"}
_EMERGENCY_SECTIONS = _CRIME_SECTIONS | {"breaking", "breaking-news", "breaking news", "weather", "local-weather", "forecast",
                                         "traffic"}
_RESPONDER_NAMES = {"firefighters"}
_RESPONSE_RE = re.compile(r"\b(?:fires?(?![\s-]+(?:stations?|departments?|dept|chiefs?|captains?|safety|prevention|trucks?|"
                          r"engines?|halls?|marshals?|academy|explorers?)\b)|blaze|flames?|ablaze|burn(?:ed|ing|s|t)?|smoke|"
                          r"engulf\w*|rescu(?:e|ed|es|ing)|evacuat\w*|trapped|injur\w*|hurt|hospitali[sz]ed|collaps\w*|"
                          r"explo(?:sion|sions|ded|des)|gas leak|hazmat|drown\w*)\b", re.I)


def responders_named_on_feature_desk(story: Story, text: str) -> bool:
    """A story the outlet filed under a feature desk and never under an emergency desk, whose only breaking-news words name
    the firefighters, and whose headline and lead name no fire, rescue, injury or crime (morning check-in, Dec 17)."""
    sections = outlet_sections(story)
    if not sections & _FEATURE_SECTIONS or sections & _EMERGENCY_SECTIONS:
        return False
    hits = [w for w in CATEGORY_KEYWORDS["breaking"] if _has_word(w, text)]
    words = f"{story.title or ''} {story.summary or ''}"
    return bool(hits) and all(w in _RESPONDER_NAMES for w in hits) and not _RESPONSE_RE.search(words) and \
        not _INCIDENT_WORDS_RE.search(words)


# Dec 24, render 1231: CultureMap's "Taylor Sheridan & Ella Langley lead Fort Worth's 2026 entertainment stories" (filed under
# Entertainment; its lead: "guides to Mayfest, Main St. Arts Festival, and the Stock Show & Rodeo helped readers plan their fun.
# World Cup news added a global spectacle") was filed as sports for the rodeo, the Stock Show and the World Cup of its lead,
# and drafted as a sports text card, which only the hard-news desks and sports may take. A story the outlet filed under a
# feature desk and never under sports, whose headline names no sport, team or game, is the feature desk's: the sports words
# of its lead name what else went on. The next desk its words name takes it, or "other"
def sports_named_on_feature_desk(story: Story) -> bool:
    """A story the outlet filed under a feature desk (entertainment, arts, culture, life ...) and never under sports, whose
    headline names no sport, team or game (render 1231)."""
    sections = outlet_sections(story)
    if not sections & _FEATURE_SECTIONS or any(_SPORTS_SECTION_RE.search(s) for s in sections):
        return False
    title = (story.title or "").lower()
    return not any(_has_word(w, title) for w in CATEGORY_KEYWORDS["sports"])


# Dec 25, render 1255: WFAA's "Viral video helps San Antonio family find SMU tuba player who played for their son" (an SMU
# band member who played a 'VeggieTales' request for a 9-year-old with autism) came through the station's sports feed, tagged
# "sports" and "ncaa" for the school, and was drafted as a DFW sports text card; its own link files it under
# /article/life/heartwarming/. The desk an outlet's own link names is the story's: a feature its sports feed carries for a
# school's or a team's tag, whose headline names no sport, team or game, is not the sports desk's
def feature_link_in_sports_feed(story: Story) -> bool:
    """A story whose own link files it under a feature desk (WFAA's /article/life/heartwarming/) and never under sports, and
    whose headline names no sport, team or game, whatever the feed carrying it tags it (render 1255)."""
    try:
        path = urlsplit(story.url or "").path.lower()
    except ValueError:
        return False
    desks = {seg for seg in path.strip("/").split("/")[:-1] if seg}
    if not desks & _FEATURE_SECTIONS or any(_SPORTS_SECTION_RE.search(s) for s in desks):
        return False
    title = (story.title or "").lower()
    return not any(_has_word(w, title) for w in CATEGORY_KEYWORDS["sports"])


# Dec 16, render 948: WFAA's "'It's senseless': Mother seeks justice after son killed outside Amazon warehouse near DFW Airport"
# (a 23-year-old who had just started full-time at Amazon; filed under news/crime, tagged "crime" in the feed) was filed as
# "other": "killed" is no crime word, since a crash or a storm kills too, and the writer looked for a picture of the subject
# instead of making the crime text card. A death the outlet itself filed under its crime desk is the crime desk's, unless its
# words make it a crash, a fire or the weather's
_DESK_DEATH_RE = re.compile(r"\b(?:killed|killing|slain|slaying|dies|died|death|dead|bodies|body (?:was |is )?found)\b", re.I)


def death_on_crime_desk(story: Story) -> bool:
    """A headline about someone's death that the outlet filed under its crime desk (render 948)."""
    return bool(outlet_sections(story) & _CRIME_SECTIONS) and bool(_DESK_DEATH_RE.search(story.title or ""))


# Dec 21, render 1101: NBC 5's "Southlake cousins finish as fastest American men at Antarctic Ice Marathon, tied for 7th" was
# filed as crime for a quote's "wanted to", and its video, "Southlake cousins conquer Antarctic marathon after just 3 years of
# running", as weather for "the icy challenge": a marathon, a triathlon or a fun run that someone runs, finishes or wins is a
# race, and races are sports ("a marathon meeting", "a movie marathon" or a charity's dance marathon are not)
_RACE_TITLE_RE = re.compile(r"(?<!dance )(?<!movie )(?<!tv )(?<!netflix )(?<!binge )(?<!film )\b(?:(?:half[- ]|ultra[- ]?)?marathons?|"
                            r"triathlons?|ironman|fun runs?|turkey trots?)\b", re.I)
_RACE_DEED_RE = re.compile(r"\b(?:runs?|running|ran|runners?|finish(?:es|ed|ing)?|finishers?|conquers?|conquered|completes?|"
                           r"completed|wins?|won|winners?|places?|placed|tied|ties|tying|fastest|qualif(?:y|ies|ied|ying)|races?|"
                           r"raced|racing|medals?|record)\b", re.I)


# Dec 29, render 1449: WFAA's "At 79, Plano's 'Marathon Man' has run more than 800 marathons — and isn't slowing down" (a
# profile of a Plano runner: "has since completed marathons in all 50 states") was filed as sports for its marathons and held
# by the day's sports cap for the next morning, where it would have gone out as a sports text card. The count of races someone
# has run over the years is a profile of the runner, not a race anyone ran today: it is a community feature, and another
# city's feature is that city's
_RACE_TALLY_RE = re.compile(r"\b(?:has|have|had|['’]s)\s+(?:now\s+)?(?:run|completed|finished|raced)\s+(?:more than |over |nearly |"
                            r"almost |about |some |at least |close to )?[\d,]+\+?\s+(?:(?:half[- ]|ultra[- ]?)?marathons?|"
                            r"triathlons?|ironmans?|races)\b|"
                            r"\b[\d,]+\+?\s+(?:(?:half[- ]|ultra[- ]?)?marathons?|triathlons?|races)\s+(?:and counting|later)\b", re.I)


def race_title(title: str | None) -> bool:
    """A race someone runs, finishes or wins: "cousins finish Antarctic Ice Marathon", "runners fill the Cowtown Marathon".
    A runner's tally of races over the years ("has run more than 800 marathons") is the runner's profile (render 1449)."""
    return bool(title and _RACE_TITLE_RE.search(title) and _RACE_DEED_RE.search(_RACE_TITLE_RE.sub(" ", title))
                and not _RACE_TALLY_RE.search(title))


# Dec 21, render 1126: CBS Texas's "North Texas Muslim leaders call for action over threats, vandalism, anti-Muslim rhetoric"
# (the North Texas Islamic Council's news conference on threats to mosques in Fort Worth and West Dallas) was filed as breaking
# news for its lead's "after an active shooter targeted a mosque in Milwaukee, Wisconsin", a fact from another state, and was
# drafted for 8:26 pm as a breaking-news text card. An emergency the text sets only in another state, when the headline names
# none, is what the story recalls, not what it reports
_SET_IN_OTHER_STATE_RE = re.compile(r"\b(?i:in|near|outside|across|at)\s+(?:[\w.'’&-]+\s+){0,4}?(?:[A-Z][\w.'’-]*,\s+)?(?:" +
                                    "|".join(re.escape(st.title()) for st in OTHER_STATES) + r")\b(?! City)")


def breaking_elsewhere(story: Story) -> bool:
    """Every emergency word the text names sits in a sentence set in another state ("after an active shooter targeted a mosque
    in Milwaukee, Wisconsin"), and the headline names none: a background fact, not breaking news here (render 1126)."""
    words = CATEGORY_KEYWORDS["breaking"]
    if any(_has_word(w, story.title or "") for w in words) or fire_incident(story.title):
        return False
    hit = [s for s in re.split(r"(?<=[.!?])\s+", story.summary or "") if any(_has_word(w, s) for w in words)]
    return bool(hit) and all(_SET_IN_OTHER_STATE_RE.search(s) for s in hit)


# Dec 25, render 1278: NBC 5's "North Texas estate sale draws hundreds, revealing a story of love, loss and healing" was filed as
# traffic for its page's dek ("After losing their only daughter in a 2022 car crash, Brad and Pamela Morris are learning to let go
# of their belongings ...") and drafted with a traffic beat's skyline: a crash dated to an earlier year is the family's past, not
# a road's news. Only the lead's words are read away; a headline that names the crash still counts
_DATED_CRASH_RE = re.compile(r"\b((?:19|20)\d\d) (?:(?:car|vehicle|traffic|motorcycle|highway|head-on|fatal|deadly|drunk[- ]driving|"
                             r"wrong-way) ){0,2}(?:crash(?:es)?|wrecks?|collisions?|accidents?)\b", re.I)


_HEADLINE_CRASH_RE = re.compile(r"\b(?:crash(?:es|ed)?|wrecks?|collisions?|accidents?)\b", re.I)


def past_crashes_away(text: str, year: int) -> str:
    """'... their only daughter in a 2022 car crash, ...' read in 2026 -> the crash is read away; 'a 2026 crash' stays."""
    return _DATED_CRASH_RE.sub(lambda m: " " if int(m.group(1)) < year else m.group(0), text or "")


# Dec 26, render 1304: CBS News Texas's "Sunshine, high clouds for the day after Christmas in North Texas" (its link
# .../dallas-fort-worth-north-texas-weather-forecast-12-26-2026/, its feed tags "Local News" and "Weather") was filed as
# community: the sky's conditions are no category word, the feed's text that render named no weather either, and "Christmas"
# made it the holiday's story. As community it slipped past the six-hour hold on a second forecast and went looking for a
# picture of the day after Christmas. A story whose words name no desk is the desk the outlet filed it under, when that is
# the weather desk, before a holiday it names
_WEATHER_SECTIONS = frozenset({"weather", "local-weather", "forecast"})

# Dec 29, render 1419: CBS Texas's YouTube "Very cold morning ahead for North Texas" ("Tuesday will be partly cloudy and the
# coldest day for the rest of the year, with highs topping out in the upper 50s"), made at 10:25 pm, was filed as "other" and
# drafted as a link post for 10:11 the next morning, after the 6:26 freeze card and the 8:06 NWS forecast: "cold" is no category
# word (a cold case is not the sky), and neither are "partly cloudy" or "highs topping out", so neither the weather cap nor the
# hold on a station's everyday forecast saw it. A headline whose words name no desk and that tells how the air or the sky will
# be for a part of the day or the week ("Very cold morning ahead", "Warmer weekend for North Texas", "Sunny and mild Tuesday"),
# as what is coming or with a lead that gives the sky or the day's highs, is the forecast
_SKY_STATE = (r"(?:(?:very|bitterly|much|even|unseasonably|seasonably|slightly|mostly|partly)\s+)?"
              r"(?:cold|colder|coldest|cool|cooler|coolest|warm|warmer|warmest|mild|milder|hot|hotter|hottest|wet|wetter|dry|"
              r"drier|sunny|sunnier|cloudy|cloudier|clear|damp|muggy|humid|frigid|crisp|foggy|hazy|soggy|frosty|overcast|nippy|"
              r"balmy|brisk)")
_SKY_SPAN = (r"(?:mornings?|nights?|evenings?|afternoons?|days?|starts?|weekends?|week|workweek|stretch|overnights?|air|skies|"
             r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?|new year['’]?s(?:\s+(?:eve|day))?|christmas(?:\s+(?:eve|day))?|"
             r"thanksgiving)")
# what the day is good for is a feature ("Cool weekend events in Fort Worth", "Hot Sunday deals"), not the sky
_SKY_NOT_FORECAST = (r"(?!\s+(?:events?|plans?|things|activities|ideas|trips?|getaways?|deals?|sales?|specials?|gifts?|"
                     r"movies?|shows?|lights|markets?|menus?|drinks?|recipes?|part(?:y|ies)|festivals?|concerts?|games?|"
                     r"guides?|picks|out|outings?|dates?|spots?)\b)")
_SKY_FORECAST_TITLE_RE = re.compile(rf"\b{_SKY_STATE}(?:\s*(?:,|and|then|but|&|to)\s*{_SKY_STATE})*\s+{_SKY_SPAN}\b"
                                    rf"{_SKY_NOT_FORECAST}", re.I)
_FORECAST_CUE_RE = re.compile(r"\b(?:ahead|on the way|in store|expected|coming|returns?|arriv(?:e|es|ing)|settl(?:e|es|ing) in|"
                              r"today|tonight|tomorrow|this (?:week|weekend|morning|afternoon|evening)|"
                              r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?|north texas|dfw|dallas-fort worth|the metroplex|"
                              r"fort worth|tarrant county)\b", re.I)
_SKY_LEAD_RE = re.compile(r"\b(?:partly|mostly) (?:cloudy|sunny|clear)\b|\b(?:highs?|lows?)\b(?:\s+[\w-]+){0,3}?\s+"
                          r"(?:in|into|near|around|at)\s+(?:the\s+)?(?:(?:upper|lower|low|mid|middle|high)[- ]?)?\d0s\b", re.I)


def sky_forecast(title: str, lead: str = "") -> bool:
    """Does a headline tell how the air or the sky will be for a part of the day or the week, as what is coming ("Very cold
    morning ahead for North Texas") or with a lead that gives the sky or the day's highs ("partly cloudy ... with highs topping
    out in the upper 50s")? A cold case, a hot start or a warm welcome is no forecast (render 1419)."""
    if not _SKY_FORECAST_TITLE_RE.search(title or ""):
        return False
    return bool(_FORECAST_CUE_RE.search(title or "") or _SKY_LEAD_RE.search(lead or ""))


# Dec 27, render 1358: WFAA's "Former Texas congressman Martin Frost dies at 84, reports say" ("Current congressman Marc Veasey,
# who once worked under Frost, announced his passing on social media Sunday") was filed as weather for "Frost", its only weather
# word, and drafted as a weather text card. A weather word that names a person is the person: it follows an office or a title
# with the person's given name ("congressman Martin Frost", "Rep. Frost"), or a given name with a person's verb or age after it
# ("Martin Frost dies", "Jon Snow says", "Martin Frost, 84,"). A headline in title case ("First Frost Expected Tuesday") names
# no one: its verb is capitalized and no office comes before it
_WEATHER_NAME_WORDS = ("Frost", "Snow", "Storm", "Rain", "Hail", "Showers", "Winters", "Gale", "Breeze", "Sleet", "Thunder", "Freeze")
_NAME_OFFICE = (r"(?:[Cc]ongress(?:wo)?man|[Cc]ongressmember|[Rr]ep\.|[Rr]epresentative|[Ss]en\.|[Ss]enator|[Mm]ayor|[Jj]udge|"
                r"[Gg]ov\.|[Gg]overnor|[Cc]ommissioner|[Cc]ouncil(?:wo)?man|[Cc]ouncilmember|[Cc]oach|[Pp]astor|[Ss]heriff|"
                r"[Pp]resident|[Ss]uperintendent|[Tt]rustee|[Pp]rofessor|[Ll]awmaker|[Ll]egislator|[Aa]uthor|[Aa]ctor|[Aa]ctress|"
                r"[Ss]inger|[Pp]oet|Dr\.|Mr\.|Mrs\.|Ms\.)")
_NAME_VERB = r"(?:dies|died|dead at|has died|passes away|passed away|says|said|announces|announced|is remembered|remembered)"
_WEATHER_NAME_ALT = "|".join(_WEATHER_NAME_WORDS)
_WEATHER_NAME_RE = re.compile(
    rf"\b{_NAME_OFFICE}\s+(?:[A-Z][a-z]+\s+)?(?:[A-Z]\.\s+)?({_WEATHER_NAME_ALT})\b|"
    rf"\b[A-Z][a-z]+\s+(?:[A-Z]\.\s+)?({_WEATHER_NAME_ALT})(?:['’]s)?(?:\s+{_NAME_VERB}\b|,\s+\d{{1,3}},)")


def weather_word_names(text: str) -> set[str]:
    """The weather words a text uses as a person's name ('congressman Martin Frost dies' gives {'frost'})."""
    return {(m.group(1) or m.group(2)).lower() for m in _WEATHER_NAME_RE.finditer(text or "")}


def infer_category(story: Story) -> str:
    if survivor_story(story.title) and story.category_hint != "sports":
        return "community"                  # a trooper "who survived" a crash, meeting students, is his story, not traffic, and
                                            # a shooting's survivor meeting the officers who saved her is not a crime (render 1000)
    if theft_answered(story.title) and story.category_hint != "sports":
        return "community"                  # stolen church toys that donors replaced are the community's answer (render 1244)
    if (_TITLE_CRIME_RE.search(story.title or "") or charged(story.title) or break_in(story.title)) and \
            story.category_hint != "sports":
        return "crime"                      # "Arlington pastor convicted for Ponzi scheme" is crime, whatever a channel's boilerplate says
                                            # ("4 North Texas men charged over alleged 'kill list'" too, Congress or not: render 758)
                                            # (and a bar's break-in, never food for "bar": render 846)
    if state_legislation(story.title):
        return "politics"                   # Dec 7, render 639: "Could Texas ban new toll roads? New bill aims ..." was traffic
    if plate_camera_policy(story.title, story.summary or "") and story.category_hint != "sports":
        return "politics"                   # Flock cameras' funding and oversight, never a crime card (render 1283)
    if _WORK_ABOUT_RE.search(story.title or "") or _BOX_OFFICE_RE.search(story.title or ""):
        return "culture"                    # a film about the JFK assassination takes its star's picture or none, never a crime card
    if violent_death(story.title, story.summary) and story.category_hint != "sports":
        return "crime"                      # parents "killed days apart" whose lead says they were shot (render 1077)
    if re.search(r"\bmenus?\b", story.title or "", re.I):
        return "food"                       # Nov 25: NBC 5's "Annual Dallas Cowboys Thanksgiving Day game menu revealed" is food, not
                                            # sports: a menu takes a picture of the food, never a text card
    aftermath = aftermath_story(story.title)    # "reopens nearly three years after massive explosion" (render 772)
    if fire_incident(story.title) and story.category_hint != "sports" and not aftermath:
        return "breaking"                   # "Home workshop sparks early morning fire on Thanksgiving in Fort Worth"
    if structural_collapse(story.title) and story.category_hint != "sports" and not aftermath:
        return "breaking"                   # "3 killed, 3 injured in Texas after warehouse under construction collapses" (render 1226)
    from .images.subject import light_show
    if light_show(story.title):
        return "events"                     # Nov 26, render 288: "Christmas lights bring families to Texas Motor Speedway" was
                                            # filed as sports for the speedway and went to a sports text card: a light show takes
                                            # a picture of the lights, or none
    if _CHARITY_DRIVE_RE.search(story.title or "") and not _GAME_RESULT_RE.search(story.title or ""):
        return "community"                  # Dec 3, render 473: "Tarrant Area Food Bank to partner with Texas Rangers Baseball
                                            # Foundation & American Airlines to host holiday food distribution at Globe Life Field"
                                            # was filed as sports for the team and its ballpark: a food giveaway is the community's
    if _SHOW_RE.search(story.title or "") and not _GAME_RESULT_RE.search(story.title or ""):
        return "events"                     # Dec 3, render 480: "TJPW is bringing Japanese women's pro wrestling action back to
                                            # North Texas" went to a sports text card: a wrestling show is a show, with a picture
    if _game(story.title) or race_title(story.title):
        return "sports"                     # a final score is a game, whichever sport the keywords miss (and so are a game's
                                            # highlights, render 784; a wrestling show's "X vs. Y highlights" stayed a show above)
    if meeting_notice(story.title) and story.category_hint != "sports":
        return "politics"                   # "Work session, special called meeting scheduled Dec. 1" is the council's business
    if chief_personnel(story.title) and story.category_hint != "sports":
        return "politics"                   # a city's new police chief is its personnel news (render 625)
    if officials_politics(story.title) and story.category_hint != "sports":
        return "politics"                   # the sheriff and the county judge-elect are county politics (render 973)
    if police_community_event(story.title) and story.category_hint != "sports":
        return "community"                  # National Night Out is the neighborhoods' night with their officers (render 628)
    if faith_gathering(story.title) and story.category_hint != "sports":
        return "community"                  # a mosque's interfaith gathering is its community's, never a crime card (render 816)
    text = _NOT_WEATHER_RE.sub(" ", _NOT_CRIME_RE.sub(" ", story.text()))   # "Runner in cardiac arrest saved by nurses" is not a crime story
    title = _NOT_WEATHER_RE.sub(" ", _NOT_CRIME_RE.sub(" ", story.title.lower()))
    # training for an emergency is not the emergency: Nov 25, KVUE's "Texas State's ALERRT Center receives $10M to expand active
    # shooter response training" was filed as breaking news and drafted as a text card
    text, title = _NOT_BREAKING_RE.sub(" ", text), _NOT_BREAKING_RE.sub(" ", title)
    text, title = _NOT_SPORTS_RE.sub(" ", text), _NOT_SPORTS_RE.sub(" ", title)
    text, title = _NOT_BUSINESS_RE.sub(" in ", text), _NOT_BUSINESS_RE.sub(" in ", title)
    text, title = _NOT_FOOD_RE.sub(" ", text), _NOT_FOOD_RE.sub(" ", title)   # a Tex-Mex sound is music (render 938)
    text = land_use_traffic(story.title, text)                 # neighbors' worry about a project's traffic (render 702)
    if not _HEADLINE_CRASH_RE.search(story.title or ""):
        text = past_crashes_away(text, (story.published or datetime.now()).year)   # a family's 2022 crash (render 1278)
    # Dec 10, render 733: NBC 5's (the AP's) "Grapevine's Mckenna Grace outgrows playing the younger version of other actors"
    # ("played the kid versions of other stars") was filed as sports for "stars" alone and became a sports text card. The Stars
    # are always written with a capital: a text that never capitalizes the word means celebrities or the sky
    if not re.search(r"\bStars\b", f"{story.title or ''} {story.summary or ''}"):
        text, title = re.sub(r"\bstars\b", " ", text, flags=re.I), re.sub(r"\bstars\b", " ", title, flags=re.I)
    for word in weather_word_names(f"{story.title or ''}. {story.summary or ''}"):
        # "congressman Martin Frost dies at 84" (render 1358): the person, not the sky
        text, title = re.sub(rf"\b{word}\b", " ", text, flags=re.I), re.sub(rf"\b{word}\b", " ", title, flags=re.I)
    # another region's story is breaking news only when its headline says so: Nov 23, KVUE's "Mexico demands SpaceX clean up
    # suspected rocket debris washing ashore near Texas" was filed as breaking for "explosion" in its lead, a background fact
    title_only_breaking = (story.extra or {}).get("scope") in ("texas", "national") or bool((story.extra or {}).get("national"))
    elsewhere = breaking_elsewhere(story)       # "after an active shooter targeted a mosque in Milwaukee, Wisconsin" (render 1126)
    best, best_hits = None, 0
    scores: dict[str, int] = {}
    for cat, words in CATEGORY_KEYWORDS.items():
        if cat == "breaking" and (aftermath or elsewhere or (title_only_breaking and not any(_has_word(w, title) for w in words))):
            continue
        # fair maps are no fair (render 985): the adjective is read away for the events desk alone
        t, tt = (_NOT_EVENTS_RE.sub(" ", text), _NOT_EVENTS_RE.sub(" ", title)) if cat == "events" else (text, title)
        if cat == "politics":                  # a political consultant's typewriters are his hobby (render 1480)
            t, tt = _POLITICAL_TRADE_RE.sub(" ", t), _POLITICAL_TRADE_RE.sub(" ", tt)
        if cat == "events" and _LOTTERY_GAME_RE.search(text):     # a lottery story's tickets are lottery tickets (render 1470)
            t, tt = _TICKETS_RE.sub(" ", t), _TICKETS_RE.sub(" ", tt)
        if cat == "business":                  # a food bank is no bank (render 1089)
            t, tt = _NOT_BANK_RE.sub(" ", t), _NOT_BANK_RE.sub(" ", tt)
        if cat == "crime":                     # a Fort Worth-shot music video was filmed here (render 1231)
            t, tt = _HYPHEN_SHOT_RE.sub(" ", t), _HYPHEN_SHOT_RE.sub(" ", tt)
        hits = sum(1 for w in words if _has_word(w, t))
        # title hits count double
        hits += sum(1 for w in words if _has_word(w, tt))
        scores[cat] = hits
        if hits > best_hits:
            best, best_hits = cat, hits
    named = title if _WEATHER_ADVICE_RE.search(story.title or "") else _WEATHER_CIRCUMSTANCE_RE.sub(" ", title)
    if best == "weather" and _ANIMAL_TITLE_RE.search(story.title or "") and \
            not any(_has_word(w, named) for w in CATEGORY_KEYWORDS["weather"]):
        # Dec 10, render 740: CBS Texas's "9 newborn puppies barely survive after being abandoned in cooler outside North
        # Texas shelter" was filed as weather for its lead's "29-degree weather" and "freezing temperatures" and went out
        # with the downtown skyline: the cold is what the animals went through, and the story is theirs
        best = "community"
    if best == "weather" and _WATER_SUPPLY_TITLE_RE.search(story.title or "") and \
            not any(_has_word(w, named) for w in CATEGORY_KEYWORDS["weather"]):
        best = "other"                      # the reservoirs' story, not the forecast's (render 1028)
    if best == "weather" and _SPACE_LAUNCH_TITLE_RE.search(story.title or ""):
        best = "other"                      # a launch the weather may hold up is the rocket's story (render 1112)
    if best == "weather" and travel_title(story.title):
        best = "community"                  # the airport's crowds, whatever may slow them (render 1187)
    if best == "weather" and sports_desk(story) and \
            (scores.get("sports") or not any(_has_word(w, title) for w in CATEGORY_KEYWORDS["weather"])):
        best = "sports"                     # a coach's game-week story the rain only frames (render 1404), and a game
                                            # preview whose teaser alone names the rain at the stadium (render 1463)
    if best == "sports" and team_named_in_business(story, text):
        best = "business"                   # a team that is only a party to a deal or a lawsuit the outlet filed under business (render 837)
    elif best == "sports" and team_named_in_transit(story, text):
        # a rail plan that names the arena it would serve is transportation news (render 844): the next desk its words
        # name, or "other"
        rest = [(cat, hits) for cat, hits in scores.items() if cat != "sports" and hits]
        best, best_hits = max(rest, key=lambda ch: ch[1]) if rest else (None, 0)
    elif best == "sports" and prison_story(story.title):
        # an athlete home from a prison abroad is a homecoming, and the sport only says who (render 920): the next desk
        # its words name, or "other"; the arrest abroad the summary recalls is not the crime desk's either (render 921)
        rest = [(cat, hits) for cat, hits in scores.items() if cat not in ("sports", "crime") and hits]
        best, best_hits = max(rest, key=lambda ch: ch[1]) if rest else (None, 0)
    elif best == "sports" and wedding(story.title):
        # a former player's wedding is a society item, and the team only says who (render 947): the next desk its words
        # name, or the feed's own, or "other"
        rest = [(cat, hits) for cat, hits in scores.items() if cat != "sports" and hits]
        best, best_hits = max(rest, key=lambda ch: ch[1]) if rest else (None, 0)
    elif best == "sports" and sports_named_on_feature_desk(story):
        # an entertainment story whose lead names the Stock Show and the World Cup among the year's doings (render
        # 1231): the next feature desk its words name, or "other"; a lead's words make no hard-news text card of it
        rest = [(cat, hits) for cat, hits in scores.items()
                if cat not in ("sports", "crime", "breaking", "traffic", "weather") and hits]
        best, best_hits = max(rest, key=lambda ch: ch[1]) if rest else (None, 0)
    elif best == "crime" and police_named_in_traffic(story, text):
        best = "traffic"                    # the police investigating a crash the outlet filed under traffic (render 847)
    elif best == "crime" and struck_by_vehicle(story):
        best = "traffic"                    # someone a car hit, with no crime named: a crash's victim (render 1453)
    elif best == "crime" and police_named_with_animals(story, text):
        best = "community"                  # officers corralling a loose horse, filed under the animals desk (render 951)
    elif best == "breaking" and responders_named_on_feature_desk(story, text):
        # a fire station's dog in an arts and culture feature (morning check-in, Dec 17): the next desk its words name, never
        # the crime desk's, or the community's (or the feed's own, which wins over a desk no word names)
        rest = [(cat, hits) for cat, hits in scores.items() if cat not in ("breaking", "crime") and hits]
        best, best_hits = max(rest, key=lambda ch: ch[1]) if rest else ("community", 0)
    if best not in ("crime", "traffic", "breaking", "weather") and death_on_crime_desk(story):
        best, best_hits = "crime", max(best_hits, 1)    # a killing the outlet filed under crime is the crime desk's (render 948)
    if best in (None, "business", "other", "community", "food", "culture", "events") and story.category_hint != "sports" and \
            disappearance_title(story.title, story.summary or ""):
        best, best_hits = "crime", max(best_hits, 1)    # a girl who vanished outside a grocery store, never business (render 1481)
    if story.category_hint == "sports" and feature_link_in_sports_feed(story):
        # a heartwarming feature the sports feed carries for a school's tag (render 1255): the next feature desk its words
        # name, or the community's; neither the feed's hint nor a word in its lead makes a hard-news text card of it
        rest = [(cat, hits) for cat, hits in scores.items()
                if cat not in ("sports", "crime", "breaking", "traffic", "weather") and hits]
        return max(rest, key=lambda ch: ch[1])[0] if rest else "community"
    if story.category_hint and (best_hits == 0 or story.category_hint in ("weather", "events", "sports", "crime")):
        return story.category_hint if story.category_hint in CATEGORIES else (best or "other")
    if not best and outlet_sections(story) & _WEATHER_SECTIONS:
        return "weather"                    # a forecast whose headline names only the sky, on the outlet's weather desk (render 1304)
    if not best and sky_forecast(story.title, story.summary or ""):
        return "weather"                    # "Very cold morning ahead for North Texas": the forecast, before a holiday it names (render 1419)
    if not best and any(_has_word(w, title) for w in OCCASION_WORDS):
        return "community"                  # "Happy Thanksgiving, Fort Worth": the holiday itself
    return best or story.category_hint or "other"


DEFERRED_MAX_AGE_HOURS = 36.0    # a story a daily cap held back may still run the next day while it is this fresh

# Nov 27, render 295: WFAA's 8:55 p.m. "Northbound I-35 closed in Denton due to 'hazard' damaging tires" ("drivers will have to
# exit at Fort Worth Drive as crews clean the roadway") was drafted for 8:02 the next morning: a road closed right now is news
# for a few hours; by the next post slot it has reopened, and a planned closure says when ("this weekend", "until Monday")
CLOSURE_MAX_AGE_HOURS = 4.0
_LIVE_CLOSURE_RE = re.compile(r"\b(?:closed|shut down|blocked|backed up|lanes? (?:closed|blocked)|traffic (?:stopped|backed up))\b", re.I)
_PLANNED_CLOSURE_RE = re.compile(r"\b(?:will (?:be )?clos\w*|to close|closing|for (?:days|weeks|months)|through (?:the weekend|\w+day)|"
                                 r"until (?:further notice|\w+day)|this weekend|next week|construction|long-term|indefinitely|"
                                 r"overnight closures?|nightly)\b", re.I)


# Dec 23, render 1203: WFAA's "Christmas 2026: What's open and closed in Dallas-Fort Worth on Christmas Eve and Dec. 25?" (held
# for the next day by the community cap) and CBS News Texas's "What's open and closed in North Texas" were dropped as a road
# closed four hours ago that "has likely reopened", and the Texas Tribune's "... previously blocked Texas immigration law" before
# them (render 985): any "closed" or "blocked" in a headline read as a road's. A closure that reopens is a road's (a named
# highway, street, lane, ramp or bridge, or a traffic feed's item); a guide to what is open on a holiday, a store, a school or a
# law is no road, and its hours are news all day
_ROAD_DESIGNATION_RE = re.compile(r"\bI-?\s?\d{2,3}[A-Z]?\b|\b(?:US|U\.S\.|SH|FM|RM|Highway|Hwy\.?|Loop|Spur|State Highway)\s?-?\s?"
                                  r"\d{1,4}[A-Z]?\b|\b\d{2,3}[A-Z]? (?:ramp|exit|tollway|toll road)\b|"
                                  r"\b[A-Z][\w'’.-]+ (?:Drive|Dr\.|Rd\.|St\.|Ave\.|Blvd\.|Pkwy\.|Ln\.|Fwy\.|Hwy\.)(?=\W|$)")
_ROAD_WORD_RE = re.compile(r"\b(?:highways?|freeways?|tollway|toll road|turnpike|expressway|interchange|overpass|underpass|"
                           r"bridges?|(?:exit|entrance|on|off)[- ]ramps?|ramps?|lanes?|mainlanes|roads?|roadway|streets?|"
                           r"avenue|boulevard|parkway|intersections?|frontage road|service road|access road|traffic|"
                           r"railroad crossing)\b", re.I)
# a charity's "drive" is no road ("Toy Drive closed early after record donations")
_DRIVE_NOT_ROAD_RE = re.compile(r"\b(?:food|toy|blood|coat|book|clothing|donation|fundraising|supply|diaper|sock|blanket|gift|"
                                r"charity|membership|registration) drives?\b", re.I)
_HOURS_GUIDE_RE = re.compile(r"\bopen (?:and|or|&|/) closed\b|\bclosed (?:and|or|&|/) open\b|\bwhat['’]?s (?:open|closed)\b|"
                             r"\b(?:open|closed) (?:on|for|over|during|this) (?:christmas|xmas|thanksgiving|new year['’]?s|"
                             r"easter|memorial day|labor day|july 4(?:th)?|the fourth|independence day|juneteenth|mlk day|"
                             r"martin luther king|presidents['’]? day|veterans day|the holidays?|holiday)\b|"
                             r"\bholiday hours\b", re.I)


def names_road(title: str, category_hint: str | None = None) -> bool:
    """The headline is a road's: a highway by its number, a named street, a lane, ramp or bridge, or a traffic feed's item."""
    if category_hint == "traffic":
        return True
    t = _DRIVE_NOT_ROAD_RE.sub(" ", title or "")
    return bool(_ROAD_DESIGNATION_RE.search(t) or _ROAD_WORD_RE.search(t))


def stale_closure(story: Story, now: datetime) -> bool:
    """A road reported closed or blocked hours ago, with no planned duration: by the time the post goes out it has reopened."""
    if story.source_kind not in ("rss", "video") or story.published is None:
        return False
    title = story.title or ""
    if not _LIVE_CLOSURE_RE.search(title) or _PLANNED_CLOSURE_RE.search(story.text()):
        return False
    if _HOURS_GUIDE_RE.search(title) or not names_road(title, story.category_hint):
        return False                    # what is open on Christmas Eve, a store, a school, a law: no road (render 1203)
    return story.age_hours(now) > CLOSURE_MAX_AGE_HOURS


# Dec 23, render 1204: WFAA's "Christmas 2026: What's open and closed in Dallas-Fort Worth on Christmas Eve and Dec. 25?" and CBS
# News Texas's "Need to handle last-minute Christmas shopping? What's open and closed in North Texas." were both held for
# Christmas Eve by the community cap: two outlets' lists of the same stores and offices, and no repeat check knew them for one
# story, so the page would have posted the second after the first. Two guides to what is open over the same holiday are one
# story; a guide that names no holiday is any holiday's. A city's own closings notice ("2026 Christmas Closings and Service
# Schedules in Arlington") is its services' schedule, not a guide, and stays its own post
_OPEN_GUIDE_RE = re.compile(r"\bopen (?:and|or|&|/) closed\b|\bclosed (?:and|or|&|/) open\b|\bwhat['’]?s (?:open|closed)\b|"
                            r"\bholiday hours\b", re.I)
_HOLIDAY_KEYS = (("christmas", re.compile(r"\bchristmas|\bxmas\b|\bdec(?:ember|\.)? 2[45]\b", re.I)),
                 ("new year", re.compile(r"\bnew year['’]?s?\b|\bjan(?:uary|\.)? 1(?:st)?\b(?![\d,])", re.I)),
                 ("thanksgiving", re.compile(r"\bthanksgiving\b", re.I)),
                 ("easter", re.compile(r"\beaster\b", re.I)),
                 ("memorial day", re.compile(r"\bmemorial day\b", re.I)),
                 ("labor day", re.compile(r"\blabor day\b", re.I)),
                 ("july 4", re.compile(r"\bjuly 4(?:th)?\b|\bfourth of july\b|\bindependence day\b", re.I)),
                 ("juneteenth", re.compile(r"\bjuneteenth\b", re.I)),
                 ("mlk day", re.compile(r"\bmlk\b|\bmartin luther king\b", re.I)),
                 ("presidents day", re.compile(r"\bpresidents['’]? day\b", re.I)),
                 ("veterans day", re.compile(r"\bveterans['’]? day\b", re.I)))


def holidays_named(text: str) -> set[str]:
    """The holidays a headline names: {"christmas"} for "Christmas Eve and Dec. 25"."""
    return {key for key, rx in _HOLIDAY_KEYS if rx.search(text or "")}


def same_hours_guide(title: str, other_title: str) -> bool:
    """Two guides to what is open and closed over the same holiday, from two outlets (render 1204)."""
    if not (_OPEN_GUIDE_RE.search(title or "") and _OPEN_GUIDE_RE.search(other_title or "")):
        return False
    mine, theirs = holidays_named(title), holidays_named(other_title)
    return not mine or not theirs or bool(mine & theirs)


# Dec 29, render 1441: WFAA's article "Fort Worth police urge New Year's revelers to avoid celebratory gunfire amid safety
# warnings" and WFAA's video of the same warning, "Fort Worth police asking people to enjoy New Year's without gunfire", were both
# held for the next day by the crime cap, and no repeat check knew them for one story: they share "police" and "gunfire" and
# nothing else, so the page would have posted the warning twice. One city's police, firefighters or sheriff asking the public to
# keep clear of the same danger (celebratory gunfire, fireworks, drunk driving) over the same holiday is one story, however the
# outlets word it. Another city's, another danger or another holiday is another story. So is a call for tips about something
# that happened
_APPEAL_RE = re.compile(r"\b(?:urg(?:e|es|ed|ing)|ask(?:s|ed|ing)?|warn(?:s|ed|ing)?|remind(?:s|ed|ing)?|plead(?:s|ed|ing)?|"
                        r"pled|beg(?:s|ged|ging)?|encourag(?:e|es|ed|ing)|implor(?:e|es|ed|ing)|caution(?:s|ed|ing)?|"
                        r"call(?:s|ed|ing)? on)\b", re.I)
_APPEAL_AGENCY_RE = re.compile(r"\bpolice\b|\bPD\b|\bofficers\b|\bfire (?:department|officials|marshals?|chief)\b|"
                               r"\bfirefighters\b|\bsheriff", re.I)
_APPEAL_DANGERS = (("gunfire", re.compile(r"\bgunfire\b|\bgunshots\b|\bfir(?:e|es|ed|ing) (?:guns?|firearms?|weapons?)\b|"
                                          r"\bshoot(?:s|ing)? (?:guns? |firearms? )?(?:in|into) the (?:air|sky)\b|"
                                          r"\bguns? (?:in|into) the (?:air|sky)\b|\bstray bullets?\b", re.I)),
                   ("fireworks", re.compile(r"\bfireworks?\b", re.I)),
                   ("drunk driving", re.compile(r"\bdrunk\b|\bdrink(?:ing)? and driv(?:e|ing)\b|\bDWI\b|\bDUI\b|\bimpaired\b|"
                                                r"\bsober (?:ride|driver)s?\b|\bdesignated drivers?\b", re.I)))
# "police ask for help after gunfire hits home": a call for tips about what happened, not a warning
_TIP_CALL_RE = re.compile(r"\bfor (?:the public['’]s )?(?:help|tips|information)\b|\bhelp (?:find|locate|identify)\w*|"
                          r"\b(?:identify|locate|find)\w* (?:a |an |the )?(?:suspects?|shooters?|gunm[ae]n|person|people|man|"
                          r"woman|teens?|those|whoever)\b|"
                          r"\bhits?\b|\bstruck\b|\bkill(?:s|ed)?\b|\binjur(?:es|ed)\b|\bwounded\b|\bdie[sd]\b|\bdead\b", re.I)


def appeal_dangers(title: str) -> set[str]:
    """The dangers a safety appeal warns of: {"gunfire"} for "urge revelers to avoid celebratory gunfire"."""
    return {key for key, rx in _APPEAL_DANGERS if rx.search(title or "")}


def same_safety_appeal(title: str, other_title: str) -> bool:
    """One city's police (firefighters, sheriff) asking the public to keep clear of the same danger over the same holiday, told
    twice: "Fort Worth police urge New Year's revelers to avoid celebratory gunfire amid safety warnings" and "Fort Worth police
    asking people to enjoy New Year's without gunfire" (render 1441)."""
    for t in (title or "", other_title or ""):
        if not (_APPEAL_RE.search(t) and _APPEAL_AGENCY_RE.search(t)) or _TIP_CALL_RE.search(t):
            return False
    if not (appeal_dangers(title) & appeal_dangers(other_title)):
        return False
    if not (_headline_cities(title) & _headline_cities(other_title)):
        return False
    mine, theirs = holidays_named(title), holidays_named(other_title)
    return not mine or not theirs or bool(mine & theirs)


def is_fresh(story: Story, now: datetime, max_age_hours: float) -> bool:
    if story.source_kind in ("nws_alert", "nws_forecast", "event", "event_roundup", "wanted", "arrest_log", "culture", "submission"):
        return True
    if story.published is None:
        return True  # feeds without dates: trust the feed order / dedupe state
    return story.age_hours(now) <= max_age_hours


# Dec 17, render 954: KXAN Austin's copy of the Texas Tribune's "County officials want Texas lawmakers to fix voter registration
# problems" carried KXAN's own date (Dec 17, 00:43 UTC) and went to the queue as fresh news, while the Tribune's copy of Dec 15
# (19:02 UTC) in the same run was dropped as older than 14h: a partner's re-run of another outlet's headline is as old as the
# first copy of it. Only another outlet's copy counts (one outlet's daily headline is a new story each day), and only a
# headline of six words or more (two outlets' "Weather forecast" are two stories)
REPUBLISHED_MIN_WORDS = 6


def _headline_key(title: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", _plain(title))).strip()


def first_copies(stories: list[Story]) -> dict[str, Story]:
    """The earliest dated copy of each headline among the candidates."""
    first: dict[str, Story] = {}
    for s in stories:
        if s.source_kind not in ("rss", "video") or s.published is None:
            continue
        key = _headline_key(s.title)
        if len(key.split()) >= REPUBLISHED_MIN_WORDS and (key not in first or s.published < first[key].published):
            first[key] = s
    return first


def first_copy_of(story: Story, first: dict[str, Story]) -> Story:
    """Another outlet's earlier copy of the story's headline, or the story itself."""
    if story.source_kind not in ("rss", "video") or story.published is None:
        return story
    other = first.get(_headline_key(story.title))
    if other is None or other.source == story.source or other.published >= story.published:
        return story
    return other


def filter_stories(stories: list[Story], settings: Settings, state: State, now: datetime) -> tuple[list[Story], list[tuple[Story, str]]]:
    """Returns (kept, [(story, reason)]) and annotates kept stories with category + relevance."""
    from .sources.article import wire_redated
    rel = settings.relevance
    keywords = rel.get("keywords", ["fort worth"])
    blocklist = rel.get("blocklist", [])
    excluded = set(rel.get("exclude_categories", []) or [])
    min_rel = int(rel.get("min_relevance", 2))
    max_age = float(settings.since_hours or rel.get("max_age_hours", 36))

    kept: list[Story] = []
    dropped: list[tuple[Story, str]] = []
    recent_titles = state.recent_titles(now, hours=72)
    venue_titles = state.recent_titles(now, hours=48)
    launch_titles = state.recent_titles(now, hours=24 * 30)
    skipped_titles = state.recent_skipped_titles(now, hours=72) if hasattr(state, "recent_skipped_titles") else []
    stale_copies = state.stale_copies() if hasattr(state, "stale_copies") else []    # held as too old by its page (render 1232)
    rerun_titles = state.recent_titles(now, hours=RERUN_TWIN_HOURS) + (                  # a week of headlines (render 1116)
        state.recent_skipped_titles(now, hours=RERUN_TWIN_HOURS) if hasattr(state, "recent_skipped_titles") else [])
    watchlist = [w.lower() for w in (rel.get("watchlist", []) or [])]
    national_terms = [w.lower() for w in (rel.get("national_keywords", []) or [])]
    min_outlets = int(rel.get("national_min_outlets", 2))
    # which national headlines carry each big-moment term right now: one outlet is a story, several carrying the same
    # story is a moment (Nov 23: "trailer" in Deadline's 'Lil Kev' headline counted Variety's Avengers trailer as a second outlet)
    term_titles: dict[str, list[tuple[str, str]]] = {}
    for s in stories:
        if s.extra.get("national"):
            t = _plain(s.title)
            for term in national_terms:
                if term in t and term_is_subject(term, s.title):
                    term_titles.setdefault(term, []).append((s.source, s.title))

    # the same count for watchlist subjects: an outlet's own beat writes about its subject all day (Nov 23: IGN's "GTA 6 Players
    # Are Upset Its New Train Can Actually Be Stopped" took the national slot as a "GTA 6" story); the moment is the story
    # several national outlets carry at once
    watch_titles: dict[str, list[tuple[str, str]]] = {}
    for s in stories:
        if s.extra.get("national"):
            w = watchlist_hit(watchlist, s.title)
            if w:
                watch_titles.setdefault(watch_term(w), []).append((s.source, watch_title(s.title)))

    def outlets_carrying(term: str, story: Story) -> set[str]:
        return {src for src, title in term_titles.get(term, [])
                if src == story.source and title == story.title or shared_subject(title, story.title, term)}

    def outlets_watching(term: str, story: Story) -> set[str]:
        key, mine = watch_term(term), watch_title(story.title)
        return {src for src, title in watch_titles.get(key, [])
                if src == story.source and title == mine or shared_subject(title, mine, key)}

    # Dec 8, render 662: IGN's "Magic the Gathering Is Getting Multiple Star Wars Sets, Starting in 2027" waited behind Variety's
    # "... Set Multiyear Partnership ..." (trade news): another outlet's version of a deal is the same deal, in this run (a
    # national headline that is trade news marks its moment) and after the session skipped it
    trade_titles = [s.title for s in stories if s.extra.get("national") and industry_trade(s.title, s.url, s.summary or "")]
    first_copy = first_copies(stories)

    def same_moment_as(term: str, story: Story, titles: list[str]) -> str | None:
        key, mine = watch_term(term), watch_title(story.title)
        return next((t for t in titles if t != story.title and key in watch_title(t) and shared_subject(watch_title(t), mine, key)),
                    None)
    for story in stories:
        if state.skipped(story.id, story.title):         # a preview rewritten into its result is another story (render 1085)
            dropped.append((story, "skipped by the reviewing session"))
            continue
        if shopping_guide(story.title, story.url):
            dropped.append((story, "shopping guide, not news"))
            continue
        if sponsored(story.title, story.summary or ""):
            dropped.append((story, "a sponsored article: an ad, not news"))
            continue
        if adviser_qa(story.title, story.summary or ""):
            dropped.append((story, "an adviser's Q&A on what the firm sells: an ad, not news"))
            continue
        if advice_column(story.title, story.summary or ""):
            dropped.append((story, "a professional's advice column to the reader: an ad, not news"))   # render 719
            continue
        if not story.official and business_advice(story.title):
            dropped.append((story, "a column's advice to the reader (the headline tells \"your business\" what to do), not news"))
            continue                                                                                       # render 1409
        if story.source_kind == "rss" and company_profile(story.title, story.extra.get("feed_tags")):
            dropped.append((story, "a company's profile (its name and a slogan, filed under its own name): its ad, not news"))
            continue                                                                                       # render 1380
        if story.source_kind == "rss" and not story.official and own_event_promotion(story.summary or "", story.url or ""):
            dropped.append((story, "an outlet selling tickets to its own event: its promotion, not news"))   # render 679
            continue
        if not story.official and own_campaign_promotion(story.source, story.summary or ""):
            dropped.append((story, "an outlet's own giving campaign with a sponsor: its promotion, not news"))   # render 861
            continue
        if story.source_kind == "rss" and not story.official and own_show_promotion(story.source, story.summary or ""):
            dropped.append((story, "an outlet's pitch for its own new podcast or show: its promotion, not news"))   # render 932
            continue
        if podcast_episode(story.title, story.summary or ""):
            dropped.append((story, "an episode of an outlet's podcast or talk show: its hosts talking the news over, as a column "
                                   "is"))   # renders 1152, 1212
            continue
        if story.source_kind in ("rss", "video") and not story.official and full_episode_listing(story.extra.get("feed_tags"),
                                                                                                 story.summary or ""):
            dropped.append((story, "a TV show's full episode, listed with its airtime: the program's listing, not a story"))
            continue                                                                                     # render 1329
        if story.source_kind in ("rss", "html") and not story.official and own_awards_ballot(story.title, story.summary or ""):
            dropped.append((story, "an outlet's call to vote in its own awards or readers' poll: its promotion, not news"))   # render 782
            continue
        if call_to_apply(story.title):
            dropped.append((story, "a call to apply for a program: a notice, not news"))
            continue
        if city_profile_feature(story.title, story.official):
            dropped.append((story, "a city's profile of a resident or business owner: its promotion, not news"))
            continue
        if city_heritage_feature(story.title, story.summary or "", story.official):
            dropped.append((story, "a city's heritage feature on a place that keeps its history: not news"))   # render 859
            continue
        if meal_offer(story.title):
            dropped.append((story, "a venue's holiday meal offer (reads like an ad)"))
            continue
        if event_countdown(story.title):
            dropped.append((story, "an event's countdown milestone: its marketing, not news"))   # render 752
            continue
        if story.source_kind == "rss" and partner_newsroom_city_story(story.title, story.summary or ""):
            dropped.append((story, "a Texas Tribune partner newsroom's local story for another city"))
            continue
        if story.source_kind in ("rss", "video") and other_city_property_fight(story.title):
            dropped.append((story, "one family's property fight in another city, not Fort Worth or regional news"))
            continue
        if story.source_kind in ("rss", "video") and other_city_police_personnel(story.title):
            dropped.append((story, "another city's police personnel matter, not Fort Worth or regional news"))
            continue
        if spanish_title(story.title):
            dropped.append((story, "a Spanish-language notice: the page posts in English"))
            continue
        if not story.official and outlet_press_room(story.url):
            dropped.append((story, "an outlet's press room: its news about itself, not news"))
            continue
        if story.source_kind == "rss" and station_video_page(story.url):
            dropped.append((story, "a station's video page: a clip the page cannot show"))
            continue
        if magazine_section(story.url):
            dropped.append((story, "a magazine's culture, food or travel feature, not news"))
            continue
        if story.extra.get("national") and tie_in_product(story.title, story.summary or ""):
            # Dec 2, render 469: Variety's "Robert Downey Jr.'s Coffee Company Celebrates 'Avengers: Doomsday' With Independent
            # Theaters" ("a limited-edition coffee collection")
            dropped.append((story, "a brand's tie-in product for a film or show: promotion, not news"))
            continue
        if story.extra.get("national") and _TEASER_RE.search(story.title or ""):
            # Nov 27, render 302: IGN's "New Avengers: Doomsday Teaser Shows Steve Rogers in Latveria ..."
            dropped.append((story, "a studio's teaser or trailer: promotion, not news"))
            continue
        if story.extra.get("national") and music_video_premiere(story.title, story.summary or ""):
            # Dec 24, render 1223: Billboard's Travis Scott video for GTA VI's "Burn This Sh– Down"
            dropped.append((story, "a song's music video: the label's release, not news"))
            continue
        if story.extra.get("national") and national_feature(story.title, story.url, story.summary or ""):
            # Nov 24: CBS Sports' "Why the Cowboys and Lions always play on Thanksgiving Day" passed on the Cowboys' name
            dropped.append((story, "a national outlet's magazine feature or explainer, not news"))
            continue
        if betting_promo(story.title, story.summary or "", story.url or ""):
            dropped.append((story, "sports betting picks or promo, not news"))
            continue
        if not story.official and _RECIPE_RE.search(story.title or ""):
            dropped.append((story, "a recipe feature, not news"))          # Fort Worth Weekly's salsa brand's leftovers recipes
            continue
        twin_team = other_teams_nickname(story.text(), story.source, story.url)
        if twin_team:
            dropped.append((story, f"another team with our team's nickname ({twin_team})"))   # the Oklahoma State Cowboys
            continue
        if not story.official and gambling_advertorial(story.title, story.summary or "") and \
                not (story.extra.get("national") and betting_news(story.title, story.summary or "")):
            # Dec 25, render 1267: ESPN's "DraftKings sued by California ..." passed betting_promo as news about betting
            # (render 1260) and was dropped here as a pitch on its lead's "gambling related activities", the lawsuit's own
            # words. A national outlet's lawsuit, bill or ban goes on to the national rules; a local site's paid post that
            # names no place is still a pitch, news word or not
            dropped.append((story, "a gambling pitch that names no Texas place, not news"))
            continue
        if game_notes(story.title):
            dropped.append((story, "a team's game notes, quotes sheet or schedule listing, not a story"))
            continue
        if story.source_kind == "rss" and stream_guide(story.title):
            dropped.append((story, "a page that offers a live stream to watch: its point is a stream we cannot show"))
            continue
        if story.source_kind in ("rss", "video") and live_look(story.title):
            dropped.append((story, "a live camera's look at a place: a shot to watch, not a report"))   # render 1181
            continue
        if story.source_kind in ("rss", "video") and retail_promotion(story.title):
            dropped.append((story, "a store's promotion (reads like an ad)"))
            continue
        if story.source_kind == "rss" and not story.official and press_release(story.title, story.summary or ""):
            dropped.append((story, "an organization's press release, not news"))
            continue
        if story.source_kind == "rss" and not story.official and brokerage_release(story.title, story.summary or ""):
            dropped.append((story, "a broker's release about a deal it brokered (reads like an ad)"))   # Dec 8, render 652
            continue
        if story.source_kind == "rss" and company_pitch(story.title, story.summary or ""):
            dropped.append((story, "a company profile that lists what it sells and to whom (reads like an ad)"))   # render 893
            continue
        if story.source_kind == "rss" and other_city_civic(story.title):
            dropped.append((story, "another city's street or park dedication"))
            continue
        if story.source_kind in ("rss", "video") and other_city_council_notice(story.title, story.summary or "", story.source):
            dropped.append((story, "another city's council meeting notice: when and where, nothing it will take up"))   # render 856
            continue
        if story.source_kind in ("rss", "video") and other_city_business(story.title):
            dropped.append((story, "one business opening or closing in another city, not Fort Worth or regional news"))
            continue
        if story.source_kind == "video" and story.official and psa_video(story.title, story.summary or ""):
            dropped.append((story, "an agency's public-service message video: a video is shared as a link, and this is not "
                                   "news"))   # render 1105
            continue
        if story.source_kind == "video" and promo_video(story.title, story.summary or ""):
            dropped.append((story, "a promotion video (it sells a visit or a ride): a video is shared as a link, and this is "
                                   "not news"))   # render 1105
            continue
        if story.source_kind == "video" and company_hook_only(story.title):
            dropped.append((story, "a national story whose only North Texas tie is a company: a video is shared as a link, and "
                                   "this is not Fort Worth news"))   # render 1057
            continue
        if story.source_kind == "video":
            sentence = title_sentence(story.title, story.summary or "")      # a title cut mid-sentence (render 1059)
            vtwin = state.recent_title_like(story.title, now, hours=48,
                                            match=lambda x, y: same_subjects(f"{x}. {(story.summary or '')[:300]}", y)
                                            or same_topic_phrase(sentence, y)
                                            or interview_again(x, story.summary or "", y))   # an extended cut (render 1210)
            if vtwin:
                dropped.append((story, f"a video of a story already posted: {vtwin[:60]}"))
                continue
            own = state.recent_post(now, hours=48, match=lambda info: own_video_of_post(story, info))
            if own:                    # Dec 22, render 1175: NBC 5's video of its own cold-case story, naming Shon Battles
                dropped.append((story, f"a video of a story already posted: {own[:60]} (the outlet's own, naming the same person)"))
                continue
            # Dec 21, render 1110: the City put up "State of the City 2026" eleven days after WFAA's "Fort Worth Mayor Mattie
            # Parker will deliver her last state of the city speech" went out. A place's annual address is one event a year: a
            # video of it within a month of a post on it is that story again, the channel's own name giving the place
            atwin = state.recent_title_like(f"{story.title} ({story.source})", now, hours=24 * 30, match=same_annual_address)
            if atwin:
                dropped.append((story, f"a video of an annual address already posted: {atwin[:60]}"))
                continue
        if story.source_kind == "video" and name_and_school_title(story.title):
            dropped.append((story, "a segment titled only with a student's name and school (an athlete or student of the "
                                   "week): a video is shared as a link, and its title says nothing happened"))   # render 1114
            continue
        if story.source_kind == "video" and station_novelty_video(story.title, story.summary or ""):
            dropped.append((story, "a station's novelty short (about itself or a look-alike): a video is shared as a link, and "
                                   "this is not news"))   # render 1111
            continue
        if story.source_kind == "video" and story.official and file_name_title(story.title):
            dropped.append((story, "a video titled with its editing file's name (\"FINAL\"): an upload, not a headline"))  # render 1110
            continue
        if story.source_kind == "video" and highlight_reel(story.title):
            dropped.append((story, "a team's highlight reel video"))
            continue
        if story.source_kind == "video" and routine_presser(story.title):
            dropped.append((story, "a team's routine press conference video"))
            continue
        if story.source_kind == "rss" and other_program_recruiting(story.title):
            dropped.append((story, "another program's recruiting news"))
            continue
        if story.source_kind == "rss" and opponents_player_status(story.title):
            dropped.append((story, "another team's player news: ours is only the opponent"))
            continue
        if story.source_kind == "rss" and other_metro_team(story.title) and (story.category_hint == "sports" or
                                                                             infer_category(story) == "sports"):
            dropped.append((story, "another metro's team feature"))
            continue
        if story.source_kind == "rss" and former_player_elsewhere(story.title) and (story.category_hint == "sports" or
                                                                                    infer_category(story) == "sports"):
            dropped.append((story, "a former player's story with another team"))
            continue
        if story.source_kind == "rss" and automated_preview(story.summary or ""):
            dropped.append((story, "an automated stats preview (BOTTOM LINE), not news"))
            continue
        if story.source_kind in ("rss", "video") and hypothetical_sports(story.title) and (story.category_hint == "sports" or
                                                                                            infer_category(story) == "sports"):
            dropped.append((story, "a what-if sports piece (scenarios, projections), not news"))
            continue
        if story.source_kind in ("rss", "video") and sports_question_column(story.title) and (story.category_hint == "sports" or
                                                                                               infer_category(story) == "sports"):
            dropped.append((story, "a sports analysis piece (its headline asks a yes-or-no question), not news"))   # render 728
            continue
        if story.source_kind in ("rss", "video") and sports_diagnosis_column(story.title) \
                and not _GAME_RESULT_RE.search(story.title or "") \
                and (story.category_hint == "sports" or infer_category(story) == "sports"):
            dropped.append((story, "a sports analysis piece (the writer's diagnosis of a season), not news"))   # render 733
            continue
        if story.source_kind in ("rss", "video") and sports_outlook_column(story.title) \
                and (story.category_hint == "sports" or infer_category(story) == "sports"):
            dropped.append((story, "a sports analysis piece (what's next for a team, its offseason needs), not news"))   # render 1057
            continue
        if story.source_kind in ("rss", "video") and sports_musing_lede(story.summary or "") \
                and not _GAME_RESULT_RE.search(story.title or "") \
                and (story.category_hint == "sports" or infer_category(story) == "sports"):
            dropped.append((story, "a sports feature whose lead is the writer's take (\"perhaps the most ...\"), not news"))  # render 921
            continue
        if story.source_kind == "rss" and entertainment_interview(story.title, story.summary or "", story.url or ""):
            dropped.append((story, "a celebrity's interview with the AP (an entertainment feature), not news"))   # render 733
            continue
        if story.source_kind in ("rss", "video") and events_listing(story.title):
            dropped.append((story, "a week's list of events (a listings page), not news"))   # renders 692, 1471
            continue
        if story.source_kind == "rss" and roundup_column(story.title):
            dropped.append((story, "fans' feelings about a team or a game (a fan feature), not news" if fans_feelings(story.title)
                            else "a roundup column (winners and losers, takeaways), not news"))   # render 1478
            continue
        if story.source_kind in ("rss", "video") and restaurant_news_roundup(story.title, story.summary or "", story.url or ""):
            dropped.append((story, "a weekly roundup of restaurant news (a column of many items), not one story"))   # render 1118
            continue
        if story.source_kind in ("rss", "video") and contest_vote_call(story.title, story.summary or ""):
            dropped.append((story, "a call to vote in a contest, not news"))   # render 659
            continue
        if story.source_kind in ("rss", "video") and year_lookback(story.title, story.summary or "", story.url or ""):
            dropped.append((story, "an outlet's look back at the year, not news"))   # render 597
            continue
        if story.source_kind in ("rss", "video") and look_back_feature(story.title):
            dropped.append((story, "a look back (a history feature), not news"))   # render 629
            continue
        if story.source_kind in ("rss", "video") and timeline_recap(story.title):
            dropped.append((story, "a timeline (the story so far), not news"))   # render 922
            continue
        if story.source_kind in ("rss", "video") and week_recap(story.title):
            dropped.append((story, "a recap of someone's week (the story so far), not news"))   # render 1037
            continue
        if story.source_kind in ("rss", "video") and history_feature(story.title, story.summary or "", now):
            dropped.append((story, "a history feature (a story told from a day decades ago), not news"))   # render 769
            continue
        if story.source_kind in ("rss", "video") and old_year_memories(story.title, now):
            dropped.append((story, "a history feature (a game from years ago told as memories), not news"))   # render 1132
            continue
        if story.source_kind in ("rss", "video") and then_story(story.title, story.summary or ""):
            dropped.append((story, "a history feature (a headline that tells a finished story), not news"))   # render 1040
            continue
        if story.source_kind in ("rss", "video") and evergreen_explainer(story.title):
            dropped.append((story, "an evergreen explainer (the history of a tradition), not news"))
            continue
        if story.source_kind in ("rss", "video") and not story.official and introduces_a_place(story.summary or ""):
            dropped.append((story, "a feature that introduces its reader to a place (\"did you know there's ...\"), "
                                   "not news"))                                                            # render 1457
            continue
        if story.source_kind in ("rss", "video") and advice_series(story.title, story.summary or ""):
            dropped.append((story, "an installment of an advice series (a how-to column: what to do, nothing that happened), "
                                   "not news"))   # render 1434
            continue
        if story.source_kind in ("rss", "video") and search_trend_piece(story.title, story.summary or ""):
            dropped.append((story, "a search-trend piece (a person's age or fortune, fans' comments on their health), not news"))
            continue                                                                                       # render 683
        if story.source_kind in ("rss", "video") and own_reporting_story(story.title, story.source):
            dropped.append((story, "an outlet's piece about its own reporting (it sells the outlet; the news is in the stories it "
                                   "points to)"))   # render 1112
            continue
        if story.source_kind in ("rss", "video") and own_product_story(story.title):
            dropped.append((story, "an outlet's note about its own data tool, newsletter or app (it sells the product, and "
                                   "'our' on our page would claim it as ours), not news"))   # render 1178
            continue
        if story.source_kind in ("rss", "video") and reader_appeal(story.title, story.summary or "", story.url or ""):
            dropped.append((story, "an outlet's letter to its readers (it thanks them and asks for their support), not news"))
            continue                                                                                       # render 1380
        if story.source_kind == "rss" and results_map(story.title, story.url or ""):
            dropped.append((story, "an outlet's results map (a page to explore), not a story"))   # render 1380
            continue
        if story.source_kind in ("rss", "video") and all_time_list(story.title, story.summary or ""):
            dropped.append((story, "a team's all-time list (the best to play for it), a history feature, not news"))   # render 587
            continue
        if story.source_kind == "rss" and rankings_list(story.title):
            dropped.append((story, "a national rankings list with no local team in it"))
            continue
        if story.source_kind in ("rss", "video") and in_game_update(story.title, story.summary or ""):
            dropped.append((story, "an in-game score update: the final is the post"))
            continue
        if story.source_kind == "rss" and roundup_column_link(story.url or ""):
            dropped.append((story, "a roundup column (its link names it: overreactions, takeaways), not news"))   # render 1061
            continue
        if story.source_kind == "rss" and remarks_not_yet_given(story.title, story.summary or ""):
            dropped.append((story, "a speech filed before it was given: the news is what is said"))
            continue
        if story.source_kind in ("rss", "video") and update_not_yet_given(story.title, story.summary or ""):
            dropped.append((story, "an update still to come: the update itself is the news"))   # render 884
            continue
        if story.source_kind == "rss" and stream_page(story.title, story.summary or ""):
            dropped.append((story, "a live-stream page for a broadcast: the event's own story follows"))   # render 729
            continue
        if story.source_kind == "rss" and archive_replay(story.title):
            dropped.append((story, "an archive broadcast to watch on the station's site, not news"))
            continue
        if story.source_kind == "rss" and out_of_season(story.title, story.summary or "", story.published):
            dropped.append((story, "a piece about a season we are not in"))
            continue
        if story.source_kind == "rss" and holiday_not_yet(story.title, story.summary or "", story.published):
            dropped.append((story, "an old story: it dates a death to a holiday that has not come yet this year"))
            continue
        if story.source_kind == "rss" and personnel_move(story.title):
            dropped.append((story, "a hire announcement, not news"))
            continue
        twin = state.recent_title_like(story.title, now, hours=48, match=lambda x, y: same_story(x, y) or same_game(x, y) or same_ceremony(x, y)
                                       or same_new_thing(x, y) or same_production(x, y)
                                       or same_standoff(x, y)                # one standoff, two outlets (render 1062)
                                       or same_personnel_news(x, story.summary or "", y)
                                       or same_reelection_news(x, story.summary or "", y)
                                       or same_store_news(x, story.summary or "", y)
                                       or same_stranded_traveler(x, story.summary or "", y)   # render 1425
                                       or same_ruling(x, y)                  # one court ruling, two outlets (render 1020)
                                       or same_hours_guide(x, y)             # two outlets' Christmas Eve guides (render 1204)
                                       or same_safety_appeal(x, y)           # one police warning, article and video (render 1441)
                                       or same_travel_crowd(x, y)            # the airport's crowds, another day's count (render 1455)
                                       or same_band_trip(x, story.summary or "", y))   # one band's parade trip, three outlets (render 1477)
        if twin:
            dropped.append((story, f"same story already posted (another outlet or format): {twin[:60]}"))   # WFAA's article after WFAA's video of the same reopening
            continue
        twin = state.recent_title_like(story.title, now, hours=SAME_KILLING_HOURS,
                                       match=lambda x, y: same_city_killing(x, story.summary or "", y))   # render 1264
        if twin:
            dropped.append((story, f"same story already posted (another outlet or format): {twin[:60]}"))
            continue
        twin = state.recent_title_like(story.title, now, hours=SAME_POLICE_SHOOTING_HOURS,
                                       match=lambda x, y: same_police_shooting(x, story.summary or "", y))   # render 1326
        if twin:
            dropped.append((story, f"same story already posted (another outlet or format): {twin[:60]}"))
            continue
        twin = state.recent_title_like(story.title, now, hours=SAME_OFFICER_ARRESTS_HOURS,
                                       match=lambda x, y: same_officer_arrests(x, story.summary or "", y))   # render 1451
        if twin:
            dropped.append((story, f"same story already posted (another outlet or format): {twin[:60]}"))
            continue
        twin = state.recent_title_like(story.title, now, hours=SAME_ANNIVERSARY_HOURS,
                                       match=lambda x, y: same_anniversary(x, story.summary or "", y))   # render 1331
        if twin:
            dropped.append((story, f"same story already posted (another outlet or format): {twin[:60]}"))
            continue
        twin = state.recent_post(now, hours=SAME_LAWSUIT_HOURS, match=lambda info: same_lawsuit_news(
            story.title, story.summary or "", info.get("title", ""), info.get("lead", "") or info.get("summary", "")))  # 1465
        if twin:
            dropped.append((story, f"same story already posted (another outlet or format): {twin[:60]}"))
            continue
        twin = state.recent_post(now, hours=SAME_WRECK_HOURS, match=lambda info: same_wreck(
            story.title, story.summary or "", info.get("title", ""), info.get("lead", "") or info.get("summary", "")))  # 1466
        if twin:
            dropped.append((story, f"same story already posted (another outlet or format): {twin[:60]}"))
            continue
        twin = state.recent_title_like(story.title, now, hours=CEREMONY_RETOLD_HOURS,
                                       match=lambda x, y: ceremony_told_again(x, story.summary or "", y))
        if twin:
            dropped.append((story, f"a ceremony already posted, written up again later: {twin[:60]}"))   # render 1155
            continue
        led = state.recent_lead_like(story.title, now, hours=48, match=same_story)
        if led:                                   # render 1056: a post's caption led with this headline's news
            dropped.append((story, f"same story already posted (another post's caption led with it): {led[:60]}"))
            continue
        twin = posted_game(state, story.title, story.summary or "", now, settings.tz)
        if twin:
            dropped.append((story, f"a game already posted: {twin[:60]}"))   # check-in Dec 15: a recap re-dated three days on
            continue
        played = status_game_played(story, stories) if story.source_kind in ("rss", "video") else None
        if played:
            dropped.append((story, f"a player's status for a game already played: {played[:60]}"))   # render 886
            continue
        twin = state.recent_title_like(story.title, now, hours=REELECTION_REPEAT_HOURS, match=same_reelection_headline)
        if twin:
            dropped.append((story, f"an office-holder's decision not to run again, already posted: {twin[:60]}"))   # render 590
            continue
        twin = state.recent_title_like(story.title, now, hours=SEASON_PROMO_REPEAT_HOURS, match=same_season_promotions)
        if twin:
            dropped.append((story, f"a team's season promotions already posted: {twin[:60]}"))   # render 578
            continue
        if state.has(story.id):
            dropped.append((story, "already posted"))
            continue
        twin = state.recent_title_like(story.title, now, hours=MILESTONE_REPEAT_HOURS,
                                       match=lambda x, y: same_milestone(x, story.summary or "", y))
        if twin:
            dropped.append((story, f"a person's milestone already posted: {twin[:60]}"))   # render 1371
            continue
        twin = next((t for t in recent_titles if same_story(story.title, t) or same_event(story.title, story.summary or "", t)
                     or same_killing(story.title, story.summary or "", t)          # one Dallas murder, four outlets (render 749)
                     or same_wounded_worker(story.title, t)), None)                # one stabbed worker, three outlets (render 1478)
        if twin:
            dropped.append((story, f"already posted from another outlet: {twin[:60]}"))
            continue
        saga = venue_saga_covered(story.title, venue_titles) if story.source_kind in ("rss", "video") else None
        if saga:
            dropped.append((story, f"a team's arena project the page has posted {VENUE_SAGA_POSTS} times in two days: {saga[:60]}"))
            continue
        # Nov 24: WFAA's "Texas A&M names Dr. John Thornton as Interim Athletic Director", a day after the session skipped ESPN's
        stwin = next((t for t in skipped_titles if (same_story(story.title, t) or same_event(story.title, story.summary or "", t)
                                                    or same_hours_guide(story.title, t) or same_safety_appeal(story.title, t)
                                                    or same_wounded_worker(story.title, t))
                                                   and not death_since(story.title, t)), None)
        if stwin:
            dropped.append((story, f"another outlet's version of a story the session skipped: {stwin[:60]}"))
            continue
        rerun = next((t for t in rerun_titles if same_headline(story.title, t)), None) \
            if story.source_kind in ("rss", "video") else None
        if rerun:                                     # a station's upload days after its article (render 1116)
            dropped.append((story, f"the same headline as one the page posted or skipped this week: {rerun[:60]}"))
            continue
        stale = next((t for sid, t in stale_copies if sid != story.id and (same_story(story.title, t)
                      or same_hire(story.title, story.summary or "", t))), None) if story.source_kind == "rss" else None
        if stale:                                          # the news is as old as its first report (render 1232)
            dropped.append((story, f"older than the window: another outlet's copy of this story is, by its own page's date "
                                   f"({stale[:60]})"))
            continue
        origin = first_copy_of(story, first_copy)          # a partner's re-run is as old as the first copy (render 954)
        if not is_fresh(origin, now, max_age) and not (state.deferred(story.id) and is_fresh(origin, now, DEFERRED_MAX_AGE_HOURS)):
            dropped.append((story, f"older than {max_age:.0f}h"         # a cap-held story gets a second day (State.defer)
                            + ("" if origin is story else f" ({origin.source} ran this headline first)")))
            continue
        if stale_closure(story, now):
            dropped.append((story, f"a road closure reported over {CLOSURE_MAX_AGE_HOURS:.0f} hours ago: the road has likely reopened"))
            continue
        filed = old_address(story.url, story.published or now)
        if filed:
            dropped.append((story, f"an old page the feed re-dated: its address files it under {filed}"))
            continue
        came_in = wire_redated(story)                      # render 1414: the AP's photo keeps the time the story came in
        if came_in is not None:
            hours = (now - came_in).total_seconds() / 3600
            if hours > max_age and not (state.deferred(story.id) and hours <= DEFERRED_MAX_AGE_HOURS):
                local = came_in.astimezone(settings.tz)
                clock = local.strftime("%I:%M").lstrip("0") + (" a.m." if local.hour < 12 else " p.m.")
                dropped.append((story, f"older than {max_age:.0f}h: the feed re-dated a wire story (the AP's photo for it came "
                                       f"in at {clock} {local.strftime('%A, %b')} {local.day})"))
                continue
        term = blocked(story, blocklist)
        if term:
            dropped.append((story, f"blocklist: {term}"))
            continue
        if story.source_kind in ("rss", "video") and not story.official and len(story.title.split()) < 4:
            dropped.append((story, "title too short to be a story"))         # "Notes and News", column stubs
            continue
        if stale_dated_title(story.title, now.astimezone(settings.tz)):
            dropped.append((story, "dated for a day that has passed"))       # Tuesday's forecast must not sit in the pool all week
            continue
        if past_forecast_page(story.url, story.title, now.astimezone(settings.tz)):
            dropped.append((story, "a forecast page dated for a day that has passed"))   # CBS's Dec 2 page, read on Dec 3
            continue
        gone = "" if story.source_kind == "event" else passed_announced_day(story.title, story.published, now.astimezone(settings.tz),
                                                                            story.summary or "")
        if gone:
            dropped.append((story, f"announces what happens on {gone}, and that {gone} has passed since it was published"))   # render 1080
            continue
        if story.source_kind == "event" and not story.image_url:
            dropped.append((story, "event listing without its own picture"))  # an original post needs the listing's own picture
            continue
        if story.source_kind == "rss" and column_label(story.title, story.url):
            dropped.append((story, "a column"))
            continue
        if story.source_kind == "rss" and not story.official and column_intro(story.summary or ""):
            dropped.append((story, "a column: its lead introduces itself as one"))   # render 938
            continue
        if story.source_kind == "rss" and not story.official and newsroom_voice(story.summary or ""):
            dropped.append((story, "a column: the writer speaks of the writer's own newsroom (\"full disclosure\", \"we had a story "
                                   "prepared\", \"our experts will pick\"), which would read as the page's own"))   # renders 1056, 1124
            continue
        if story.source_kind == "rss" and not story.official and verdict_voice(story.summary or ""):
            dropped.append((story, "a column's rhetoric: the lead grades someone in the writer's own voice (\"mindlessly thrown "
                                   "interceptions\", \"can't be questioned\"), which would read as the page's own"))   # render 1378
            continue
        if not story.official and speculation_headline(story.title):
            dropped.append((story, "speculation, not news: the headline is about what people will guess"))   # render 1128
            continue
        if not story.official and hint_reading(story.title):
            dropped.append((story, "a writer's reading of somebody's words (\"drops telling hint\"), not news: what was said is the "
                                   "story"))   # render 1146
            continue
        if not story.official and fate_reading(story.title) and infer_category(story) == "sports":
            dropped.append((story, "speculation, not news: the headline hedges somebody's fate as decided (\"fate ... sounds "
                                   "sealed\") when nobody has decided it"))   # render 1398
            continue
        if not story.official and first_person_headline(story.title):
            dropped.append((story, "a first-person piece: the writer's \"I\" would read as the page's own, not news"))   # render 917
            continue
        if story.source_kind == "rss" and not story.official and partisan_voice(story.title, story.summary or ""):
            dropped.append((story, "a column's rhetoric: the writer calls people names in the page's voice, not news"))   # render 932
            continue
        if story.source_kind == "rss" and opinion_section(story.extra.get("feed_tags")):
            dropped.append((story, "an opinion piece (the feed files it under Opinion), not news"))
            continue
        if story.source_kind == "rss" and outlet_column(story.source, story.extra.get("feed_tags")):
            dropped.append((story, "an outlet's column (the feed files it under the column's name), not news"))   # render 1160
            continue
        if story.source_kind == "rss" and not story.official and release_section(story.extra.get("feed_tags")):
            dropped.append((story, "a press release (the feed files it under Press Release), not news"))
            continue
        if story.source_kind == "rss" and not story.official and dated_release(story.summary or ""):
            dropped.append((story, "a press release (its dateline carries the sender's full date, as a newsroom's does not), "
                                   "not news"))                                                            # render 1409
            continue
        if story.source_kind == "rss" and not story.official and partnership_release(story.title, story.summary or ""):
            dropped.append((story, "two companies' release on their partnership, in their own praise of themselves (reads "
                                   "like an ad), not news"))                                               # render 1409
            continue
        if story.source_kind == "rss" and not story.official and award_release(story.title, story.summary or ""):
            dropped.append((story, "a company's release on its own award, with its tally of years and its commitment (reads "
                                   "like an ad), not news"))                                               # render 1479
            continue
        if expert_commentary(story.title):
            dropped.append((story, "an expert's commentary, not news"))
            continue
        if story.source_kind == "rss" and (digest_title(story.title) or living_page(story.summary or "")):
            dropped.append((story, "a digest, not a story"))
            continue
        if story.source_kind == "rss" and future_season_schedule(story.title, now.year):
            dropped.append((story, "a schedule announcement for a season that has not started"))
            continue
        if story.source_kind == "rss" and other_metro_forecast(story.source, story.title, story.url):
            dropped.append((story, "another metro's forecast"))
            continue
        if story.source_kind == "rss" and away_game_forecast(story.title, story.summary or ""):
            dropped.append((story, "another region's weather: the forecast for a game played elsewhere"))   # render 1413
            continue
        if story.source_kind in ("rss", "video") and event_called_off_elsewhere(story.title, story.summary or ""):
            dropped.append((story, "another region's news: an event there called off, the game still on as planned"))   # 1477
            continue
        story.relevance = local_relevance(story, keywords)
        story.extra.setdefault("scope", "local")
        if not story.always_relevant and story.relevance < min_rel and story.source_kind == "rss" and \
                not story.extra.get("national") and headline_names_no_place(story, rel):
            # a station's headline that names no place or team is read with its link's slug, its second headline: NBC 5's
            # "Jerry: 'There will be some changes' ..." is filed under ".../cowboys-owner-gm-jerry-..." (render 1428)
            story.relevance = max(story.relevance, slug_local_relevance(story, keywords))
        if not story.always_relevant and story.relevance < min_rel and story.source_kind == "video" and \
                story.category_hint == "sports" and headline_names_no_place(story, rel):
            # a team's own channel names the team in none of its titles: the Cowboys' "Brian Schottenheimer: ... | Press
            # Conference" is the Cowboys' news, and the channel's name is its headline's team (render 1470)
            story.relevance = max(story.relevance, channel_local_relevance(story, keywords))
        if not story.always_relevant and story.relevance < min_rel and story.source_kind == "rss" and \
                not story.extra.get("national"):
            # a headline that names the region where its city would go takes the Tarrant city its story opens with: WFAA's
            # "North Texas man arrested ... following police chase" is Haltom City's, its lead says (render 1446)
            story.relevance = max(story.relevance, lead_city_local_relevance(story, keywords))
        if not story.always_relevant and story.relevance < min_rel:
            preview = previewed_local_game(state, story, now)
            if preview:
                story.relevance = min_rel             # the result of a local game this page previewed is local news too
                story.extra["follows_preview"] = preview
        if not story.always_relevant and story.relevance < min_rel:
            # the Dallas page is Dallas-first but posts DFW and Texas-wide stories every day (new Texas bills, H-E-B,
            # gas prices, outages). Keep those at a lower weight and a lower share; drop the rest.
            tier = None
            # a national outlet is only "Texas news" when its headline names the place or the team, never on words
            # like "lawmakers" or "governor" that any state's story carries
            both = f"{story.title} {story.summary or ''}"              # Texas State, the San Marcos university, is not Texas
            linked = f"{both} {story.url or ''}"                        # a high school's Rangers are not the ballclub (render 995)
            place_in_title = any(w in _plain(without_other_rangers(unquote_titles(story.title), linked)) for w in PLACE_WORDS)
            import dataclasses as _dc
            scored = _dc.replace(story, title=without_texas_state_university(without_other_rangers(unquote_titles(story.title), linked), both),
                                 summary=without_texas_state_university(without_other_rangers(story.summary or "", linked), both))
            # (a song called "Choosin' Texas" is not Texas, nor Power Rangers)
            wire_national = not story.extra.get("national") and national_section_url(story.url)
            for name, mult in (("dfw", 0.85), ("texas", 0.7)):
                tier_keys = rel.get(f"{name}_keywords", []) or []
                if (story.extra.get("national") or wire_national) and not place_in_title:
                    continue
                if name == "texas":        # the Spurs as the Knicks' Finals opponent are not the story (render 687)
                    scored = _dc.replace(scored, summary=without_texas_opponents(scored.summary))
                if tier_keys and relevance_score(scored, tier_keys) >= 2:
                    if name == "texas" and relevance_score(scored, [k for k in tier_keys if str(k).lower() not in _GENERIC_STATE_WORDS]) == 0:
                        # Nov 30, render 411: CBS News Texas's national wire story "Nvidia expands chip export controls and
                        # tracking as Jensen Huang faces lawmakers this week" counted as Texas news on "lawmakers" alone
                        continue
                    tier = (name, mult)
                    break
            if tier is None and story.extra.get("national"):
                title = _plain(story.title)
                hit = watchlist_hit(watchlist, story.title)
                if hit and hit in SPORTS_EVENT_TERMS and _HYPOTHETICAL_RE.search(title):
                    hit = None                    # "building a World Series contender?": a feature that names the event, not the event
                if hit and event_epithet(story.title, hit):
                    hit = None                    # "Heisman Trophy winner Weinke returning to FSU": the man's title (render 699)
                if hit in DRAFT_TERMS and draft_decision(story.title):
                    dropped.append((story, "a player's draft decision: the school's news, not the draft itself"))   # render 1445
                    continue
                lone = None
                # a big game is a moment from one wire only in its own months; out of season it is any other watchlist subject
                off_season = bool(hit) and hit in SPORTS_EVENT_TERMS and not sports_event_in_season(hit, now.astimezone(settings.tz))
                if hit and (hit not in SPORTS_EVENT_TERMS or off_season) and len(outlets_watching(hit, story)) < min_outlets:
                    lone, hit = hit, None         # one outlet's story about a watchlist subject is that outlet's beat
                if hit is None:
                    hit = next((t for t in national_terms if t in title and term_is_subject(t, story.title)
                                and len(outlets_carrying(t, story)) >= min_outlets), None)
                if hit and infer_category(story) in ("crime", "traffic"):
                    hit = None
                if hit in ("announces tour", "tour dates", "stadium tour") and not _TEXAS_STOP_RE.search(f"{story.title} {story.summary or ''}"):
                    dropped.append((story, "a tour with no Texas stop"))   # Nov 24: U2's 2027 stadium tour, Miami and two LA shows
                    continue
                seen = hit or lone
                if seen and national_feature(story.title, story.url, story.summary or ""):
                    dropped.append((story, f"a magazine feature about {seen}, not the moment itself"))
                    continue
                if seen and casting_talk(story.title, seen):
                    # Dec 14, render 855: Kevin Feige on who isn't in Avengers: Secret Wars
                    dropped.append((story, f"casting talk from an interview about {seen}, not the moment itself"))
                    continue
                if seen and reaction_talk(story.title):
                    # Dec 14, render 863: the Avengers: Doomsday cast on Kai Cenat's livestream
                    dropped.append((story, f"a reaction about {seen} (press-tour chatter), not the moment itself"))
                    continue
                if seen and celebrity_outing(story.title):
                    dropped.append((story, f"{seen} in the stands at someone else's game, not a moment of theirs"))
                    continue
                if seen and awards_trade(story.title):
                    dropped.append((story, f"awards-season trade news about {seen}, not the moment itself"))
                    continue
                if seen and (industry_trade(story.title, story.url, story.summary or "") or trade_business_desk(story.url)
                             or same_moment_as(seen, story, trade_titles)):
                    dropped.append((story, f"industry trade news about {seen}, not the moment itself"))
                    continue
                far = elsewhere_opening(story.title, story.summary or "") if seen else ""
                if far:
                    dropped.append((story, f"{seen} opening something in {far.title()}: that city's news"))
                    continue
                if seen and any(watch_term(seen) in watch_title(t) for t in recent_titles):
                    dropped.append((story, f"national moment already covered: {seen}"))
                    continue
                skipped_twin = same_moment_as(seen, story, skipped_titles) if seen else None
                if skipped_twin:
                    dropped.append((story, f"another outlet's version of a {seen} story the session skipped: {skipped_twin[:60]}"))
                    continue
                if seen and watch_term(seen) in LAUNCH_TERMS and any(watch_term(seen) in watch_title(t) for t in launch_titles):
                    dropped.append((story, f"{seen} after the page covered its launch: the gaming and tech press's beat, not a new moment"))
                    continue
                if lone and hit is None:
                    if off_season:
                        dropped.append((story, f"one outlet's {lone} story months from the event: a preview, a ranking or a column, "
                                               "not the moment"))
                    else:
                        dropped.append((story, f"one outlet's {lone} story: a national moment is one several national outlets carry"))
                    continue
                if hit:
                    tier = ("national", 0.6)
                    story.extra["national_term"] = hit
            if tier is None and wire_national and not place_in_title:
                dropped.append((story, "a station's national-news story with no Texas place in its headline"))   # render 619
                continue
            if tier is None and wire_national and other_metro_title(story.title):
                # Dec 28, render 1411: KVUE's "Austin protesters react to US airstrikes in Cuba as others celebrate military
                # action" (Austinites at the Capitol, filed under nation-world) was dropped as having no Texas place in its
                # headline: Austin is one. A station's national-section story set in another metro is that metro's news
                dropped.append((story, "another metro's local story"))
                continue
            if tier is None:
                why = "national outlet, no watchlist or shared big-moment term" if story.extra.get("national") else f"not local enough (relevance {story.relevance} < {min_rel})"
                dropped.append((story, why))
                continue
            cat = infer_category(story)
            if tier[0] == "texas" and cat in ("crime", "traffic", "food", "events", "breaking") and not statewide(story):
                # (Nov 30, render 419: NBC 5's "Woman airlifted, firefighter hospitalized after Forney house fire", a Saturday fire
                # east of Dallas told as a family's story two days later, passed as Texas "breaking")
                dropped.append((story, f"other-metro {cat}, not statewide"))   # a San Antonio DWI verdict or food truck is not Fort Worth news
                continue
            if tier[0] == "dfw" and cat == "breaking" and not _CASUALTY_RE.search(f"{story.title} {story.summary or ''}"):
                # Nov 30, render 419: WFAA's "Several northwest Dallas homes evacuated, road closed due to gas leak" (10 homes, a
                # struck 2-inch line): another city's gas leak, water main or small fire with no one hurt is that city's news
                dropped.append((story, "another city's minor incident: no one hurt"))
                continue
            if tier[0] == "texas" and (other_metro_url(story.url) or other_metro_tags(story)) and not statewide(story):
                dropped.append((story, "another metro's local story"))         # the outlet filed or tagged it under its own area
                continue
            if tier[0] == "texas" and cat not in ("sports", "politics", "business") and other_metro_title(story.title) \
                    and not statewide(story):
                dropped.append((story, "another metro's local story"))         # a body found in a downtown Houston elevator shaft is Houston's news
                continue
            if tier[0] == "texas" and cat == "politics" and other_metro_person(story.title) and not statewide(story):
                dropped.append((story, "another metro's local story: one person from there, whatever the beat"))   # render 1118
                continue
            if tier[0] == "texas" and other_regions_house_member(story.title, story.summary or "") and not statewide(story):
                dropped.append((story, "another region's member of Congress: a Washington story about their record is "
                                       "national politics, not Fort Worth or regional news"))   # render 1452
                continue
            if tier[0] == "texas" and cat == "sports" and other_metro_game(story.title) and not statewide(story):
                dropped.append((story, "another metro's game: none of the teams we follow"))   # the USWNT in Austin (render 621)
                continue
            if tier[0] in ("texas", "dfw") and another_states_story(story.title):
                dropped.append((story, "another state's story"))                # a New Mexico prison escape is New Mexico's news
                continue
            if tier[0] == "texas" and texas_reaction_to_national(story.title):
                dropped.append((story, "a national story told through a Texas group's reaction"))   # the Supreme Court's AR-15 case
                continue
            if tier[0] == "texas" and other_region(story.title) and not statewide(story):
                dropped.append((story, "another region's story"))              # fall foliage in South Central Texas is KENS 5's weather blog
                continue
            if tier[0] == "texas" and other_metro_local(story.title, story.summary or "") and not statewide(story):
                dropped.append((story, "another city's government"))             # Austin's mayor pro tem is Austin's news
                continue
            if (tier[0] == "dfw" and another_dfw_citys_government(story.title)) or \
                    (tier[0] == "texas" and another_dfw_citys_government(story.title, metroplex_only=True)):
                # a Dallas spokesperson's leave is Dallas's news; so is Irving's council keeping a gambling ban off its
                # ballot, scored as Texas news for the Legislature in its lead (render 749)
                dropped.append((story, "another city's government"))
                continue
            if tier[0] in ("dfw", "texas") and unnamed_citys_government(story.title, story.summary or "", story.url or ""):
                # render 887: "another North Texas city is working to regulate the shops ..." is McKinney's council (its lead)
                dropped.append((story, "another city's government"))
                continue
            if tier[0] == "dfw" and cat in ("community", "other", "culture") and \
                    (another_citys_community_feature(story.title) or event_held_elsewhere(story.title, story.summary or "")
                     or theft_answered_elsewhere(story.title, story.summary or "")):
                # a Dallas ministry's Thanksgiving dinner is Dallas's; so is a Dallas arts academy's search for a home (render 736),
                # and a "North Texas mosque" whose lead puts it in Allen and never on our side is Allen's (render 816)
                dropped.append((story, "another city's arts or culture feature" if cat == "culture" else "another city's community feature"))
                continue
            if tier[0] in ("dfw", "texas") and story.source_kind == "video" and \
                    region_only_feature_video(story.title, story.summary or "", cat):
                dropped.append((story, "a feature video that names no place nearer than North Texas: a video is shared as a link, "
                                       "and only clear Fort Worth news is"))   # render 1263
                continue
            if tier[0] in ("dfw", "texas") and story.source_kind == "video":
                city = region_video_of_another_city(story.title, story.summary or "", cat)
                if city:
                    # render 1476: "North Texas law enforcement prepares to increase patrols ..." was DPD's downtown closures
                    dropped.append((story, f"a North Texas video about {city}'s police or fire department: a video is shared as "
                                           "a link, and only clear Fort Worth news is"))
                    continue
            if tier[0] == "texas" and cat in ("community", "other", "culture") and \
                    event_held_elsewhere(story.title, story.summary or "") and not statewide(story):
                # render 886: a relic's "only Texas stop", at a San Antonio mission, is San Antonio's calendar
                dropped.append((story, "another city's event, not Fort Worth or regional news"))
                continue
            if tier[0] == "texas" and cat in ("community", "other", "culture", "events") and slug_metro(story) and \
                    not statewide(story):
                # render 1481: a free movie series the station's link files under San Antonio is San Antonio's calendar
                metro = " ".join(w.capitalize() for w in slug_metro(story).split())
                dropped.append((story, f"another city's event or feature: the station's link files it under {metro}, "
                                       "not Fort Worth or regional news"))
                continue
            if tier[0] == "dfw" and another_citys_house_fire(story.title):
                dropped.append((story, "another city's house fire"))         # a Dallas family's house fire, everyone out, is Dallas news
                continue
            if tier[0] == "dfw" and cat == "crime" and another_citys_blotter(story.title):
                dropped.append((story, "another city's police blotter"))     # a Dallas shooting with no death and no arrest is Dallas's blotter
                continue
            if tier[0] == "dfw" and cat == "crime":
                day = another_citys_old_crime(story.title, now.astimezone(settings.tz), story.summary or "")
                if day:
                    when = f"{day}, days ago" if day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday") else day
                    dropped.append((story, f"another city's crime from {when}"))   # a Garland shooting on Sunday, read on Wednesday
                    continue
            if tier[0] == "dfw" and cat == "traffic" and another_citys_traffic(story.title):
                dropped.append((story, "another city's traffic"))            # a Dallas North Tollway closure is Dallas's traffic
                continue
            if tier[0] == "dfw" and cat in ("crime", "breaking", "traffic") and incident_in_far_metro(story.title, story.summary or "") \
                    and not statewide(story):
                # a Dallas man shot by Houston police and charged in Houston is Houston's news (render 750)
                dropped.append((story, "another metro's incident: a Dallas-area resident in it does not make it ours"))
                continue
            if tier[0] in ("texas", "dfw") and other_metro_event(story.title):
                dropped.append((story, "another metro's rodeo, festival or lineup"))
                continue
            if tier[0] in ("texas", "dfw") and cat == "events" and event_held_elsewhere(story.title, story.summary or ""):
                dropped.append((story, "another city's show"))                  # TJPW in Houston and Forney
                continue
            if tier[0] in ("texas", "dfw") and other_metro_roundup(story.title):
                dropped.append((story, "another city's weekend roundup"))      # "Austin weekend: theater, Bastrop B-day" is KXAN's calendar
                continue
            if tier[0] in ("texas", "dfw") and another_citys_downtown_business(story.title, story.summary or ""):
                dropped.append((story, "another city's downtown business story"))   # downtown Dallas's shops and rents (render 618)
                continue
            if tier[0] == "dfw" and cat in ("food", "business", "community", "other") and \
                    another_citys_restaurant(story.title, story.summary or ""):
                dropped.append((story, "another city's restaurant news"))   # a Denton restaurant's closing (render 1128)
                continue
            story.extra["scope"] = tier[0]
            story.weight *= tier[1]
            if cat == "sports":        # Texas teams are followed like local news
                story.weight = min(story.weight / tier[1] * 0.9, story.weight * 1.3)
            story.relevance = min_rel
        story.category = infer_category(story)
        if story.category == "crime" and story.extra.get("scope", "local") == "local" and active_scene(story.title):
            story.category = "breaking"
        if story.category == "sports" and story.source_kind == "rss" and \
                stale_result(story.title, story.summary or "", now.astimezone(settings.tz)):
            dropped.append((story, "a game result two or more days old"))
            continue
        if story.category == "sports" and waits_on_todays_selection(story.title, story.summary or "", now.astimezone(settings.tz)):
            dropped.append((story, "a wait on today's Selection Sunday: the bracket itself is the story"))   # render 585
            continue
        if story.category == "sports" and story.source_kind in ("rss", "video"):
            begun = preview_game_begun(story.title, story.summary or "", story.published, now.astimezone(settings.tz))
            if begun:
                dropped.append((story, f"a preview of {begun}'s game, which has begun or been played by the time it would go "
                                       f"out: the result is the story"))   # render 1081
                continue
        if story.category in ("breaking", "crime", "traffic") and story.source_kind in ("rss", "video"):
            # a station's video of an old crash is as old as its article (render 1443)
            gone = stale_happening(story.title, story.summary or "", now.astimezone(settings.tz))
            if gone:
                dropped.append((story, f"a {story.category} story from {gone}, days ago"))   # a Wednesday fire read on Friday
                continue
        if story.category in ("breaking", "crime") and story.source_kind in ("rss", "video"):
            began = stale_scene(story, now, settings.tz)
            if began:
                dropped.append((story, f"a police scene under way since {began}, over {SCENE_MAX_AGE_HOURS:.0f} hours ago: "
                                       f"it has ended, and the post would report it as going on"))   # render 748
                continue
        if story.category in excluded:
            dropped.append((story, f"excluded category: {story.category}"))
            continue
        kept.append(story)
    return kept, dropped


_DATED_TITLE = re.compile(r"\b(?:for|on)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday),?\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})\b", re.I)


_AHEAD_OF_HOLIDAY_RE = re.compile(r"\b(?:ahead of|before|leading up to|in the lead-up to|days before)\s+(?:the\s+)?(thanksgiving|christmas|new year'?s)\b",
                                  re.I)


# Nov 29, render 362: NBC 5's video "North Texas shops hope personal touch wins over shoppers on Small Business Saturday"
# (uploaded late Saturday) was drafted for Sunday morning: a shopping day that has passed is yesterday's story
_SHOPPING_DAYS = (("black friday", 1), ("small business saturday", 2), ("cyber monday", 4), ("giving tuesday", 5))


def passed_shopping_day(title: str, now_local) -> bool:
    from datetime import timedelta
    low = (title or "").lower()
    for name, offset in _SHOPPING_DAYS:
        if name in low:
            thanksgiving = _holiday_date("thanksgiving", now_local.year)
            if thanksgiving is None:
                return False
            day = (thanksgiving + timedelta(days=offset)).date()
            return now_local.date() > day and (now_local.date() - day).days <= 30
    return False


# Nov 29, render 362: CBS Sports' "Texas lands No. 1 overall prospect Beckham Black as Longhorns continue recruiting momentum"
# (a Duncanville native at a Florida prep school): another program's recruiting news is that program's beat
_RECRUIT_RE = re.compile(r"\b(?:lands?|landed|commits?|committed|commitment|pledges?|pledged|flips?|flipped|signs?|signed)\b.{0,60}?"
                         r"\b(?:prospect|recruit|five-star|four-star|5-star|4-star|class of 20\d\d)\b|"
                         r"\b(?:prospect|recruit|five-star|four-star)\b.{0,50}?\b(?:commits?|committed|pledges?|flips?)\b|"
                         # Nov 30, render 407: ESPN's "Men's 2027 commit fits: No. 1 Beckham Black gives Texas a massive win", the
                         # day after the CBS story was skipped: a class's commitments are recruiting news however they are worded
                         r"\b20\d\d\s+(?:commits?|commitments?|recruits?|recruiting class|signees?|prospects?)\b|\bcommit fits?\b|"
                         r"\bsc next\b|\btop (?:commits|recruits|prospects)\b", re.I)
_LOCAL_PROGRAMS_RE = re.compile(r"\b(?:tcu|horned frogs|smu|mustangs|north texas|mean green|unt|uta|ut arlington|texas wesleyan|tarleton)\b", re.I)


def other_program_recruiting(title: str) -> bool:
    return bool(_RECRUIT_RE.search(title or "")) and not _LOCAL_PROGRAMS_RE.search(title or "")


# Nov 30, render 407: ESPN's "UGA RB Frazier will try to practice on injured ankle ahead of SEC clash vs. Texas": a player's
# injury or practice status is his team's news; a headline that names ours only as the opponent ("vs. Texas") is not ours
_OUR_SIDE_RE = re.compile(r"\b(?:texas|longhorns|tcu|horned frogs|smu|mustangs|baylor|bears|texas tech|red raiders|texas a&m|aggies|"
                          r"north texas|mean green|uta|utsa|utep|texas state|houston|cougars|cowboys|rangers|mavericks|mavs|stars|"
                          r"fc dallas|wings)\b", re.I)
_AS_OPPONENT_RE = re.compile(r"\b(?:vs\.?|versus|against|at|face|faces|facing|meet|meets|host|hosts|visit|visits|before)\s+"
                             r"(?:no\.\s*\d+\s+|#\d+\s+)?(?:the\s+)?$", re.I)
_PLAYER_STATUS_RE = re.compile(r"\b(?:injur\w*|ankle|knee|hamstring|shoulder|concussion|questionable|doubtful|day-to-day|ruled out|"
                               r"out for|try to practice|practices?d?|status|availability|game-time decision|suspend\w*|"
                               r"illness|surgery)\b", re.I)


def opponents_player_status(title: str) -> bool:
    """A player's injury or practice status where every team of ours in the headline is the opponent."""
    t = title or ""
    if not _PLAYER_STATUS_RE.search(t) or _RESULT_RE.search(t) or _SCORE_RE.search(t):
        return False
    ours = list(_OUR_SIDE_RE.finditer(t))
    return bool(ours) and all(_AS_OPPONENT_RE.search(t[max(0, m.start() - 24):m.start()]) for m in ours)


# Nov 29, render 362: FOX 4's "Memorial grows as Arlington police work to find out who killed 15-year-old in shooting" (its
# lead: "a shooting that killed a 15-year-old boy Friday night") drafted a day after the Friday-night shooting went out: the
# weekday a story gives its incident dates it, and an incident dated before our post on it is the one we posted
_WEEKDAY_RE = re.compile(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b", re.I)


def incident_date(text: str, published_local):
    """The date of the weekday a story's lead names, counted back from its publication (None when it names none)."""
    from datetime import timedelta
    m = _WEEKDAY_RE.search(text or "")
    if not m or published_local is None:
        return None
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    want, d = days.index(m.group(1).lower()), published_local.date()
    while d.weekday() != want:
        d -= timedelta(days=1)
    return d


# Dec 10, render 723: the Fort Worth Police Department's "Homicide Investigation on 3900 Block of E. Belknap St." (lead: "On
# December 9, 2026, at approximately 2:10 a.m., Central Division officers were dispatched to 3900 block of E. Belknap St. in
# reference to a reported stabbing") was drafted the day after FOX 4's "1 dead, 2 injured after stabbing inside Fort Worth bar
# restroom" (the 2:08 a.m. stabbing at 40's & Shorty's, 3918 E. Belknap St.) went out: the release named no weekday, so its
# incident had no date and the check for releases about incidents we posted never ran. A release's calendar date dates it too
_CALENDAR_DAY_RE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?:uary|ruary|ch|il|e|y|ust|t|tember|"
                              r"ober|ember)?\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4})\b)?", re.I)


def calendar_day(text: str, published_local, days: int = 14):
    """The first calendar date a lead gives ("On December 9, 2026, at approximately 2:10 a.m.") that falls on or before its
    publication and no more than `days` before it: a date ahead ("the vigil on Dec. 19") or long past dates no incident.
    A date without its year takes publication's year, or the year before when that puts it ahead of publication."""
    from datetime import date, timedelta
    if published_local is None:
        return None
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    pub = published_local.date()
    for m in _CALENDAR_DAY_RE.finditer((text or "")[:600]):
        month, day = months.index(m.group(1).lower()) + 1, int(m.group(2))
        year = int(m.group(3)) if m.group(3) else pub.year - (1 if (month, day) > (pub.month, pub.day) else 0)
        try:
            when = date(year, month, day)
        except ValueError:
            continue
        if pub - timedelta(days=days) <= when <= pub:
            return when
    return None


def lead_day(text: str, published_local):
    """The date of the first weekday a lead names that dates something done ("said on Wednesday morning"), counted back from
    publication; a weekday the lead looks ahead to ("will coach Sunday") dates nothing. None when it names none."""
    for m in _WEEKDAY_RE.finditer((text or "")[:600]):
        if _FUTURE_DAY_RE.search(text[max(0, m.start() - 40):m.start()]):
            continue
        return incident_date(text[m.start():], published_local)
    return None


# Nov 30, render 396: NBC 5's "Milton 'super composed' while leading Philly to Thanksgiving victory over Dallas" (lead: "... in
# Dallas on Thursday") was drafted on Monday, four days after "Cowboys blow 21-point lead in 39-38 Thanksgiving loss to Eagles" went
# out: a recap of a game three or more days old is old news, whoever it is about
_FUTURE_DAY_RE = re.compile(r"\b(?:will|next|play|plays|face|faces|host|hosts|visit|visits|travel|travels|this|coming|upcoming|"
                            r"until)\s+(?:[\w'’.-]+\s+){0,4}$", re.I)


def old_game_recap(title: str, summary: str, published_local, now_local, days: int = 3) -> bool:
    """A game result told three or more days after the game the lead dates ("on Thursday"); a weekday the lead looks ahead to
    ("will face the Lions on Thursday") dates nothing."""
    if not (_RESULT_RE.search(title or "") or _SCORE_RE.search(title or "") or handed_loss(title)) or published_local is None:
        return False
    text = summary or ""
    for m in _WEEKDAY_RE.finditer(text[:600]):
        if _FUTURE_DAY_RE.search(text[max(0, m.start() - 40):m.start()]):
            continue
        if _PREVIOUS_GAME_RE.search(text[max(0, m.start() - 100):m.start()]):
            continue                            # the game it is "coming off" is the one before (render 1184)
        when = incident_date(text[m.start():], published_local)
        return when is not None and (now_local.date() - when).days >= days
    return False


# Dec 3, render 474: CBS Texas's forecast page for Dec 2 (".../north-texas-dfw-temperatures-forecast-12-2-2026/", updated at
# 10:35 pm but still opening "North Texas is off to a cool and breezy start to Wednesday") was drafted for Thursday morning
_URL_MDY_RE = re.compile(r"(?<!\d)(\d{1,2})-(\d{1,2})-(20\d\d)(?!\d)")
_URL_YMD_RE = re.compile(r"(?<!\d)(20\d\d)[/-](\d{1,2})[/-](\d{1,2})(?!\d)")


def past_forecast_page(url: str, title: str, now_local) -> bool:
    """A forecast page whose address is dated before today is that day's forecast, whenever it was last touched."""
    from datetime import date
    low = (url or "").lower()
    if "forecast" not in low and "forecast" not in (title or "").lower():
        return False
    path = re.sub(r"^https?://[^/]+", "", low)
    for rx, order in ((_URL_MDY_RE, "mdy"), (_URL_YMD_RE, "ymd")):
        for m in rx.finditer(path):
            a, b, c = (int(g) for g in m.groups())
            y, mo, d = (c, a, b) if order == "mdy" else (a, b, c)
            try:
                when = date(y, mo, d)
            except ValueError:
                continue
            return when < now_local.date()
    return False


_START_TO_DAY_RE = re.compile(r"\b(?:start|beginning) to (?:the |your |our )?(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b")
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def past_forecast_day(caption: str, now_local) -> str:
    """The weekday a forecast caption opens on ("off to a cool and breezy start to Wednesday"), when that day was one to three
    days ago: the forecast was written for it. A start to a coming day ("a wet start to Thursday", written the night before)
    is not touched."""
    m = _START_TO_DAY_RE.search(caption or "")
    if not m:
        return ""
    back = (now_local.weekday() - _WEEKDAYS.index(m.group(1).lower())) % 7
    return m.group(1) if 1 <= back <= 3 else ""


# Dec 25, render 1257: WFAA's "Little Elm victims want vandal identified after tires slashed days before Christmas" (cars
# vandalized in the early hours of Dec. 22, published on Christmas Eve) was dropped on Christmas morning as "dated for a day
# that has passed". There the holiday dates a deed already done, which stays news once the holiday has come; only a story set
# ahead of the holiday (a pantry's need, a toy drive, the travel rush) goes stale with it. A crime, a death, a crash, a fire or
# an injury the headline tells of is such a deed; a warning about one ("Police warn of package thefts ahead of Christmas") is
# still set ahead of the day
_HOLIDAY_DEED_RE = re.compile(r"\b(?:slash(?:ed|es|ing)?|vandal(?:s|ized|ised|ism)?|dies|injur(?:ed|ies|y)|destroy(?:ed|s)|"
                              r"burn(?:ed|t)|hospitali[sz]ed)\b|"
                              r"\b(?:to|in|after|by|from)\s+(?:an?\s+|the\s+)?(?:[\w-]+\s+)?fire\b", re.I)   # "loses home to fire"
_HOLIDAY_WARNING_RE = re.compile(r"\b(?:warn(?:s|ed|ing|ings)?|tips?|how to|safety|prevent(?:s|ing)?|protect(?:s|ing)?|avoid|"
                                 r"prepar(?:e|es|ing)|watch out|beware|remind(?:s|er|ers)?)\b", re.I)


# Dec 28, render 1411: KHOU's "Houston Heights families warn of keyless car thefts after SUVs stolen days before Christmas" (two
# SUVs stolen within a day, the owners warning other drivers after) was dropped as "dated for a day that has passed": its
# "warn" read as a warning set ahead of the holiday. The holiday there follows the deed ("stolen days before Christmas") and
# dates it; the warning came after. A deed told just before the holiday phrase is dated by it, whatever else the headline says
_DEED_BEFORE_HOLIDAY_RE = re.compile(r"\b(?:stolen|slashed|vandali[sz]ed|killed|shot|stabbed|robbed|burglari[sz]ed|broken into|"
                                     r"struck|crashed|died|burned|torched|destroyed|injured|arrested|attacked|swiped|snatched|"
                                     r"looted|damaged|wrecked)\s+(?:[\w-]+\s+){0,2}$", re.I)       # "stolen two days before"


def holiday_dates_a_deed(title: str) -> bool:
    """'... after tires slashed days before Christmas': the holiday says when a crime, a death, a crash, a fire or an injury
    happened, and the story stays news once the holiday has come (render 1257); a warning about one does not, unless the
    holiday follows the deed itself ("warn of car thefts after SUVs stolen days before Christmas", render 1411)."""
    t = title or ""
    h = _AHEAD_OF_HOLIDAY_RE.search(t)
    if h and _DEED_BEFORE_HOLIDAY_RE.search(t[:h.start()]):
        return True
    return bool(_INCIDENT_WORDS_RE.search(t) or _HOLIDAY_DEED_RE.search(t) or fire_incident(t)) and \
        not _HOLIDAY_WARNING_RE.search(t)


def stale_dated_title(title: str, now_local) -> bool:
    """'Fort Worth forecast for Tuesday, November 17' on a Thursday is not news; a title dated before today is dropped.
    So is a headline set "ahead of" a holiday that has come: Nov 26, render 265, "Dallas food pantry sees increased need ahead
    of Thanksgiving" was drafted for Thanksgiving morning."""
    h = _AHEAD_OF_HOLIDAY_RE.search(title or "")
    if h and not holiday_dates_a_deed(title):          # "tires slashed days before Christmas" dates the crime (render 1257)
        name, today = h.group(1).lower(), now_local.date()
        # the shared holiday table puts New Year's in the coming January; in January itself the holiday has just come
        when = today.replace(month=1, day=1) if name.startswith("new year") and today.month == 1 else _holiday_date(name, today.year)
        if when is not None and today >= (when.date() if hasattr(when, "date") and callable(when.date) else when):
            return True
    if passed_shopping_day(title, now_local):
        return True
    m = _DATED_TITLE.search(title or "")
    if not m:
        return False
    from datetime import date
    months = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
    try:
        when = date(now_local.year, months.index(m.group(1).lower()) + 1, int(m.group(2)))
    except ValueError:
        return False
    if when - now_local.date() > __import__("datetime").timedelta(days=200):   # a January date seen in December belongs to next year
        when = when.replace(year=when.year - 1)
    return when < now_local.date()


# Dec 20, render 1080: NBC 5's "Volunteers to lay more than 61,000 wreaths at DFW National Cemetery Saturday", published that
# Saturday morning, was still waiting for a picture on Sunday evening: a headline that sets what it announces on a weekday,
# counted from the day the story was published, tells of something that has already happened once that day is gone
_ANNOUNCE_VERBS = (r"lay|place|host|hold|open|reopen|close|celebrate|honou?r|mark|gather|march|rally|hand out|give away|distribute|"
                   r"light|begin|start|launch|unveil|dedicate|kick off|present|perform|vote|decide|consider|meet|debate|discuss|"
                   r"offer|serve|collect|deliver|clean up|plant|walk|ride|parade|raise|remember|commemorate|welcome|showcase|"
                   r"debut|premiere|break ground|resume|wrap up|take place|visit|face|play|take on|"
                   # Dec 31, render 1483: "Dallas police to release body camera video, provide update on officer shot"
                   r"release|provide|give|announce|reveal|share|show|sign|speak|address|testify|update")
_DAY_ALT = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_ANNOUNCED_DAY_RE = re.compile(
    rf"(?:(?<![\w'’])(?:to|will)\s+(?:{_ANNOUNCE_VERBS})\b|\b(?:set|scheduled|slated|planned|expected)\s+(?:to|for)\b|\bplans?\s+to\b)"
    rf"[^.!?:;|]{{0,90}}?\b(?:on\s+|this\s+)?({_DAY_ALT})\b", re.I)
# "taken to hospital Saturday", "went to vote Tuesday": a "to" after a verb is no announcement
_NOT_ANNOUNCING_TO_RE = re.compile(r"\b(?:\w+ed|went|came|began|had|has|have|got|was|were|is|are|used|taken|sent|flown|"
                                   r"returns?|heads?|comes?|goes?|due|back)\s+$", re.I)
# Dec 31, render 1483: NBC 5's "Dallas police to release body camera video, provide update on officer shot in 'ambush'"
# ("Dallas police will hold a news conference Thursday morning to provide an update on the shooting ...") and FOX 4's "Dallas
# police to release body camera video from ambush shooting that wounded officer" ("Dallas police leaders will hold a news
# conference Thursday at 10 a.m. ..."), both held by that day's crime cap for the next morning, would have announced
# Thursday's news conference on Friday: this rule read a weekday in the headline only. A headline that announces what is to
# come and names no day of its own takes the day its lead's first sentence sets the announced thing on ("will hold a news
# conference Thursday", "this morning"), counted from the day the story was published the same way
_HEADLINE_ANNOUNCES_RE = re.compile(
    rf"(?<![\w'’])(?:to|will)\s+(?:{_ANNOUNCE_VERBS})\b|\b(?:set|scheduled|slated|planned)\s+(?:to|for)\b|\bplans?\s+to\b", re.I)
_LEAD_ANNOUNCED_DAY_RE = re.compile(
    rf"(?:(?<![\w'’])(?:to|will)\s+(?:{_ANNOUNCE_VERBS})\b|\b(?:set|scheduled|slated|planned)\s+(?:to|for)\b|\bplans?\s+to\b)"
    rf"[^.!?:;|]{{0,90}}?\b(?:on\s+|this\s+)?({_DAY_ALT}|today|tonight|this\s+(?:morning|afternoon|evening))\b", re.I)
_LEAD_FIRST_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“])")


def passed_announced_day(title: str, published, now_local, summary: str = "") -> str:
    """The weekday a headline sets what it announces on ("Volunteers to lay ... wreaths ... Saturday", "set for Tuesday"),
    counted from the day the story was published, when that day is gone. '' otherwise. A headline that says "next Saturday"
    is left alone: which Saturday it means depends on the writer. A headline that announces with no day of its own ("Dallas
    police to release body camera video") takes the day its lead's first sentence sets ("will hold a news conference Thursday
    morning", render 1483); a lead's "today" or "this morning" is the day the story came out."""
    t = title or ""
    if published is None or re.search(rf"\bnext\s+(?:{_DAY_ALT})\b", t, re.I):
        return ""
    from datetime import timedelta, timezone as _tz
    pub = published if published.tzinfo else published.replace(tzinfo=_tz.utc)
    day = pub.astimezone(now_local.tzinfo).date()
    headline_day = False
    for m in _ANNOUNCED_DAY_RE.finditer(t):
        if m.group(0)[:2].lower() in ("to", "wi") and _NOT_ANNOUNCING_TO_RE.search(t[:m.start()]):
            continue
        headline_day = True
        name = m.group(1).lower()
        when = day + timedelta(days=(_WEEKDAYS.index(name) - day.weekday()) % 7)
        if now_local.date() > when:
            return name.capitalize()
    if headline_day or not summary:
        return ""
    if not any(not (m.group(0)[:2].lower() in ("to", "wi") and _NOT_ANNOUNCING_TO_RE.search(t[:m.start()]))
               for m in _HEADLINE_ANNOUNCES_RE.finditer(t)):
        return ""                           # a headline that reports what happened is no announcement
    lead = _LEAD_FIRST_SENTENCE_RE.split((summary or "").strip(), 1)[0][:300]
    if re.search(rf"\bnext\s+(?:{_DAY_ALT})\b", lead, re.I):
        return ""
    for m in _LEAD_ANNOUNCED_DAY_RE.finditer(lead):
        if m.group(0)[:2].lower() in ("to", "wi") and _NOT_ANNOUNCING_TO_RE.search(lead[:m.start()]):
            continue
        name = m.group(1).lower()
        if name in _WEEKDAYS:
            when = day + timedelta(days=(_WEEKDAYS.index(name) - day.weekday()) % 7)
        else:
            when = day                      # "this morning", "today", "tonight": the day it came out
        if now_local.date() > when:
            return when.strftime("%A")
        return ""
    return ""


# Dec 20, render 1081: NBC 5's (AP) "Cowboys, Rams seek skid-snapping win late in seasons rife with disappointment" ("When the
# Cowboys (5-8) visit SoFi Stadium on Sunday, they realize they'll need a win ... if the New York Giants beat Cleveland earlier
# in the day") came through the station's feed at 4:35 pm that Sunday and was drafted for 5:51, with the 3:25 kickoff gone two
# and a half hours: a preview read once its game has begun is overtaken by the game, and the result is the story to post
_GAME_SENTENCE_RE = re.compile(r"\b(?:visits?|visiting|hosts?|hosting|faces?|facing|plays?|playing|meets?|meeting|"
                               r"takes? on|taking on|travels? to|kicks? off|kickoff|tip-?off|square off|clash|game|matchup|"
                               r"opener|finale|showdown|rematch)\b", re.I)
# "played the Eagles on Sunday", "after facing ..." read on Sunday night: the game the day belongs to is over
_PAST_GAME_RE = re.compile(r"\b(?:played|faced|hosted|visited|met|took on|traveled to|travelled to|kicked off|squared off|clashed|"
                           r"after (?:facing|playing|hosting|visiting|meeting))\b", re.I)
_LAST_DAY_RE = re.compile(rf"\b(?:last|this past|previous)\s+(?:{_DAY_ALT})\b|\b(?:{_DAY_ALT})(?:'s|’s)\b", re.I)
_KICKOFF_TIME_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?:\s*\(?\s*(ET|EST|EDT|Eastern|CT|CST|CDT|Central|"
                              r"MT|MST|MDT|Mountain|PT|PST|PDT|Pacific)\b)?", re.I)
_NIGHT_GAME_RE = re.compile(rf"\btonight\b|\b(?:{_DAY_ALT})\s+night\b|\bnight game\b|\bprime[- ]?time\b", re.I)
_ZONE_TO_CENTRAL = {"e": -1, "c": 0, "m": 1, "p": 2}
# a result the lead only supposes ("if the New York Giants beat Cleveland earlier in the day", "need to beat") tells no game
_IF_RESULT_RE = re.compile(r"\b(?:if|unless|to|would|could|can|must|will|should|might)\s+(?:[\w.'’-]+\s+){0,5}$", re.I)
PREVIEW_DAY_GAME_HOUR = 12        # a game-day preview that names no time goes out before noon
PREVIEW_NIGHT_GAME_HOUR = 18      # one that names a night game, before 6 pm
PREVIEW_LEAD_MINUTES = 30         # a draft goes out up to half an hour after the render that wrote it


def preview_game_begun(title: str, summary: str, published, now_local) -> str:
    """A game preview ("seek skid-snapping win", "visit", "face") whose lead sets the game on a weekday, counted from the day
    the story was published, when that game was played before today or has begun by the time the post would go out: the
    weekday, else ''. The kickoff is the clock time the lead names (an ET time is an hour earlier here); with none, a night
    game ("tonight", "Sunday night") counts from 6 pm and any other game from noon. A result, a score or off-field news is no
    preview, and "next Sunday" is left alone."""
    from datetime import timedelta, timezone as _tz
    t = title or ""
    if published is None or not t or _final_scores(t) or _reads_as_result(t) or _OFF_FIELD_RE.search(t):
        return ""
    if not (_PREVIEW_INTENT_RE.search(t) or _GAME_PREVIEW_RE.search(t)):
        return ""
    from .writer import _split_sentences
    lead = _split_sentences(re.sub(r"\s+", " ", (summary or "")[:900]))[:5]
    pub = published if published.tzinfo else published.replace(tzinfo=_tz.utc)
    day = pub.astimezone(now_local.tzinfo).date()
    for sent in [t] + lead:
        told = [r for r in _RESULT_RE.finditer(sent) if not _IF_RESULT_RE.search(sent[:r.start()])]
        if _final_scores(sent) or told or not _GAME_SENTENCE_RE.search(sent):
            continue
        if re.search(rf"\bnext\s+(?:{_DAY_ALT})\b", sent, re.I):
            return ""
        for m in re.finditer(rf"\b({_DAY_ALT})\b", sent, re.I):
            if any(x.start() <= m.start() < x.end() for x in _LAST_DAY_RE.finditer(sent)):
                continue                       # "after Sunday's loss", "last Sunday": a game already told
            window = sent[max(0, m.start() - 60):m.start()]
            near = sorted(list(_GAME_SENTENCE_RE.finditer(window)) + list(_PAST_GAME_RE.finditer(window)), key=lambda x: x.end())
            if not near:
                continue                       # "a judge on Thursday night cleared the way ... to play": the day is the ruling's
            if _PAST_GAME_RE.search(near[-1].group(0)) or near[-1].group(0).lower().startswith("after"):
                continue                       # "played the Eagles on Sunday": the day of a game already told
            if sent[m.end():m.end() + 1] == ":" or re.search(r"(?-i:[A-Z][a-z]+)\s+$", sent[max(0, m.start() - 12):m.start()]) \
                    and re.search(r"(?-i:Game|Football|Feature|Friday Night|Night)\s+$", sent[max(0, m.start() - 16):m.start()]):
                continue                       # NBC 5's show "Big Game Friday: North Crowley hopes to win ..." names no game day
            name = m.group(1).lower()
            when = day + timedelta(days=(_WEEKDAYS.index(name) - day.weekday()) % 7)
            today = now_local.date()
            if when > today:
                return ""
            if when < today:
                return name.capitalize()
            clock = _KICKOFF_TIME_RE.search(sent) or _KICKOFF_TIME_RE.search(" ".join(lead))
            if clock:
                hour = int(clock.group(1)) % 12 + (12 if clock.group(3).lower().startswith("p") else 0)
                hour += _ZONE_TO_CENTRAL.get((clock.group(4) or "c")[0].lower(), 0)
                kickoff = now_local.replace(hour=max(0, min(23, hour)), minute=int(clock.group(2) or 0), second=0, microsecond=0)
            else:
                night = _NIGHT_GAME_RE.search(sent) or _NIGHT_GAME_RE.search(t)
                kickoff = now_local.replace(hour=PREVIEW_NIGHT_GAME_HOUR if night else PREVIEW_DAY_GAME_HOUR, minute=0,
                                            second=0, microsecond=0)
            return name.capitalize() if now_local + timedelta(minutes=PREVIEW_LEAD_MINUTES) >= kickoff else ""
    return ""


def skip_outgrown(skipped_title: str, title: str) -> bool:
    """Dec 20, render 1085: NBC 5 ran AP's preview "Cowboys, Rams seek skid-snapping win late in seasons rife with
    disappointment" at 4:35 pm; the session skipped it at 5:22 (the 3:25 kickoff had passed, render 1081 rule), and after
    the game the station rewrote the same page (the same address, so the same story id) into AP's game story, "Dallas Cowboys
    eliminated from playoff race after loss to Los Angeles Rams": the skip of the preview held back the result, the one story
    that skip had said to wait for. A skip is of the story as it read then: when the headline it was skipped under was a
    game preview and the headline the page carries now reads as the result, it is another story at the same address, and
    the skip does not hold it. Any other change of headline (a column retitled, a crash story updated) keeps the skip."""
    old, new = (skipped_title or "").strip(), (title or "").strip()
    if not old or not new or old == new:
        return False
    was_preview = bool(_PREVIEW_INTENT_RE.search(old) or _GAME_PREVIEW_RE.search(old)) and not _reads_as_result(old)
    return was_preview and _reads_as_result(new)
