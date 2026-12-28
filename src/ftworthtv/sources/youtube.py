"""New videos from public YouTube channels (the city, the police, the stations, the teams), read from each channel's
public Atom feed. Nothing is downloaded: the post carries the YouTube link, which Facebook renders as a playable embed
credited to the channel. Instagram gets no link posts, so these go to Facebook only.

config/sources.yaml:
    youtube:
      enabled: true
      max_per_day: 4
      channels:
        - {name: City of Fort Worth, id: UC..., always_relevant: true, category_hint: community, weight: 0.9}
        - {name: FOX 4 Dallas-Fort Worth, id: UC..., weight: 0.7}      # kept only when the title names Fort Worth / the tiers match
"""
from __future__ import annotations

import re

import logging
import xml.etree.ElementTree as ET
from datetime import datetime

from dateutil import parser as dtparse

from .. import http
from ..config import Settings
from ..models import Story
from ..textutil import collapse_ws, stable_id, truncate

log = logging.getLogger(__name__)

FEED = "https://www.youtube.com/feeds/videos.xml?channel_id={id}"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "media": "http://search.yahoo.com/mrss/"}
SKIP_TITLE = ("live stream", "livestream", "#live", "live:", "watch live", "full game", "full episode", "full show")
# Dec 16, render 934: WFAA's "LIVE DFW FORECAST: Multiple Cold Fronts On The Way" (a meteorologist's live forecast stream at 2:13
# pm, under the channel's stock line "Meteorologist Drew Davis gives you of the latest forecast data for Dallas - Fort Worth") was
# drafted as a 2:56 pm link post. SKIP_TITLE keeps "LIVE: ..." streams out, but a label between LIVE and the colon ("LIVE DFW
# FORECAST:", "LIVE RADAR:", "LIVE DFW Weather:", "LIVE COVERAGE |") let the station's live stream through. A stream is a
# broadcast, not a story: by the time the post goes out it has ended or is a replay that still says LIVE, and what it covers (the
# fronts, the freeze warning) reaches the page as the forecast story or the alert. "Live music returns to Sundance Square" and
# "Live oak trees: ..." carry no label
_LIVE_WORDS = (r"dfw|north texas|dallas|fort worth|tarrant|texas|weather|forecast|radar|doppler|coverage|now|updates?|stream|"
               r"streaming|news|report|look|chopper|sky\w*|cam(?:era)?|storms?|severe|tracker|alert")
_LIVE_LABEL_RE = re.compile(r"^\W*(?:LIVE(?:\s+(?:[A-Z][\w/&.'’-]*|(?i:" + _LIVE_WORDS + r"))){0,3}"
                            r"|(?i:live)(?:\s+(?i:" + _LIVE_WORDS + r")){1,3})\s*[:|]\s|"
                            r"🔴\s*(?i:live)\b|[(\[](?i:live)[)\]]")


def live_stream_label(title: str) -> bool:
    """'LIVE DFW FORECAST: ...', 'LIVE RADAR: ...', 'Live Radar: ...', 'LIVE COVERAGE | ...', '🔴 LIVE ...', '... (LIVE)': a
    station's live stream, not a story (Dec 16, render 934)."""
    return bool(_LIVE_LABEL_RE.search(title or ""))


# Dec 23, render 1213: WFAA's YouTube "Dallas Texas News Now: Fort Worth Police Chief Eddie Garcia outlines 2027 crime plan" led
# its headline with a search label naming a city the story is not about; a link post would have read "WATCH: Dallas Texas News
# Now: ...". A "<place> News Now:" label is the channel's, and the headline is what follows it
_SEARCH_LABEL_RE = re.compile(r"^(?:[A-Z][A-Za-z.'’&-]*\s+){1,3}News\s+Now\s*[:|–—-]\s+")


def strip_search_label(title: str) -> str:
    """'Dallas Texas News Now: Fort Worth Police Chief ...' gives 'Fort Worth Police Chief ...' (render 1213); a title that
    would be left with too little stays whole."""
    m = _SEARCH_LABEL_RE.match(title or "")
    return title[m.end():] if m and len(title[m.end():].split()) >= 4 else (title or "")


PLACE_WORDS = ("fort worth", "ft. worth", "ft worth", "tarrant", "tcu", "arlington", "keller", "southlake", "mansfield", "grand prairie",
               "burleson", "haslet", "north richland hills", "hurst", "euless", "bedford", "grapevine", "weatherford", "benbrook",
               "white settlement", "saginaw", "crowley", "azle", "colleyville", "watauga", "forest hill", "river oaks", "lake worth",
               "aledo", "roanoke", "trophy club", "westlake", "dfw", "dallas-fort worth", "dallas/fort worth", "north texas",
               "metroplex", "cowtown", "panther island", "stockyards", "alliance airport", "dickies arena", "globe life", "at&t stadium")
EDGE_PLACES = ("grand prairie",)   # a city on the county line, most of it in Dallas County (render 1139)
# a station's video must name our side of the Metroplex or the region as a whole: "Dallas", "Denton" or "Texas" alone is
# not enough (a crash into a Dallas home or a Dallas ISD vote is not Fort Worth news, however good the video)
_CHANNEL_SUFFIX = re.compile(r"\s*[|–-]\s*(?:[^|–-]*\b(?:nbc|nbcdfw|nbc5|fox|fox4|wfaa|cbs|cbstexas|cbsnewstexas|kera|news|dfw|weather update)\b[^|–-]*)$", re.I)


def place_text(title: str) -> str:
    """The title without a trailing station tag: 'Car crashes into Dallas home | NBC DFW' must not pass on 'DFW'."""
    return _CHANNEL_SUFFIX.sub("", title or "").strip()


REGIONAL_WORDS = ("dfw", "dallas-fort worth", "dallas/fort worth", "north texas", "metroplex")
# a person "from North Texas" is from anywhere in a 13-county region: Nov 25, WFAA's "North Texas woman will return to the Macy's
# Thanksgiving Day Parade years after participating" named no town in its title or description. The region's name as where a
# person is from does not make a station's video Fort Worth news; the description has to name our side.
_REGIONAL_PERSON_RE = re.compile(
    r"\b(?:north texas|dfw|metroplex|dallas-fort worth|dallas/fort worth)(?:-area| area)?\s+(?:[a-z0-9'-]+\s+){0,2}?"
    r"(?:wom[ae]n|m[ae]n|teens?|teenagers?|girls?|boys?|famil(?:y|ies)|couples?|students?|moms?|mothers?|dads?|fathers?|veterans?|"
    r"natives?|grand(?:mother|ma|father|pa|parents?)s?|child(?:ren)?|kids?|toddlers?|bab(?:y|ies)|nurses?|teachers?|doctors?|"
    r"artists?|athletes?|chefs?|residents?|singers?|musicians?|dancers?|players?|coach(?:es)?|bands?|choirs?|pastors?|officers?|"
    r"firefighters?|owners?|entrepreneurs?|siblings|brothers?|sisters?|twins|high schoolers?|retirees?|volunteers?|survivors?|"
    r"patients?|graduates?|grads?|sons?|daughters?|husbands?|wi(?:fe|ves)|neighbors?|friends?|"
    # Nov 27, render 294: WFAA's "Macy's parade delay leaves North Texas performers scrambling to stay" (dance teams stuck
    # in New York, no town named) was drafted as a link post
    r"performers?|dance teams?|teams?|fans?|travel(?:l)?ers?|shoppers?|workers?|employees?|drivers?|riders?|customers?|"
    r"commuters?|homeowners?|renters?|voters?|taxpayers?|parents?|workers?|"
    # Dec 11, render 752: FOX 4's "North Texas sex trafficker sentenced for 2018 woman's death" ("A convicted sex offender from
    # Collin County ...") was drafted as a link post: a North Texas offender, suspect or victim is from anywhere in the region
    r"traffickers?|offenders?|suspects?|killers?|murderers?|gunm[ae]n|shooters?|robbers?|burglars?|thie(?:f|ves)|inmates?|"
    r"convicts?|fugitives?|predators?|abusers?|scammers?|fraudsters?|attackers?|victims?|defendants?|felons?|"
    # Dec 12, render 783: NBC 5's "North Texas Muslim community reacts after deadly Milwaukee mosque attack" ("... drawing a
    # response from Muslim community leaders in North Texas ... the violence in Wisconsin"; no town named) was drafted as a link
    # post. A North Texas community, congregation or faith group is people anywhere in a 13-county region, and their reaction to
    # news from elsewhere is ours only when the description puts them on our side. "Communities" across the region (bracing for
    # a storm) stay the region's, and the North Texas Community Foundation is a Fort Worth grant-maker, not a group of people.
    r"community(?!\s+foundation)|congregations?|worshipp?ers?|parishioners?|faith communities|"
    # Dec 14, render 850: WFAA's "Loved ones gather to honor North Texas golfer who died unexpectedly" ("He is remembered for
    # much more than his golf game"; no name, no town) was drafted as a link post: an athlete named by the sport they play is
    # someone from anywhere in the region, like a North Texas player or coach
    r"golfers?|runners?|swimmers?|wrestlers?|boxers?|cyclists?|gymnasts?|skaters?|bowlers?|jockeys?|rodeo riders?|"
    r"bull riders?|racers?|ballplayers?|cheerleaders?|softball players?|pitchers?|quarterbacks?|linemen|lineman)\b", re.I)

# Dec 6, render 579: CBS Texas's "North Texas elected leaders moving on and looking ahead" (a politics show's interviews on
# what comes after the midterms; no town in its title or description) was drafted as a link post. The region's leaders and
# lawmakers are any of 13 counties'. "DFW officials" in a headline are the airport's ("DFW officials take extra steps to prepare
# for busy holiday travel"), so bare "DFW" and the airport's name do not count here.
_REGIONAL_OFFICIALS_RE = re.compile(
    r"\b(?:north texas|metroplex|dallas-fort worth|dallas/fort worth)(?!\s+(?:international\s+)?airports?\b)(?:-area| area)?\s+"
    r"(?:[a-z0-9'-]+\s+){0,2}?"
    r"(?:leaders?|lawmakers?|legislators?|officials?|politicians?|representatives?|delegations?|candidates?|mayors?|"
    r"council ?members?|congress(?:m[ae]n|wom[ae]n|members?)|senators?)\b", re.I)


# Dec 1, render 432: CBS Texas's "Sikh community calls for hate crime investigation into attack at North Texas 7-Eleven" passed on
# "North Texas": the store was in Dallas, and the description named no town. A "North Texas" store, home, school or road is
# somewhere in a 13-county region; like a "North Texas woman", it is ours only when the description says it is on our side.
_REGIONAL_PLACE_RE = re.compile(
    r"\b(?:north texas|dfw|metroplex|dallas-fort worth|dallas/fort worth)(?:-area| area)?\s+(?:[a-z0-9'-]+\s+){0,1}?"
    r"(?:7-eleven|gas stations?|convenience stores?|stores?|shops?|restaurants?|bars?|homes?|houses?|apartments?|churche?s?|"
    r"temples?|mosques?|synagogues?|schools?|campus(?:es)?|hospitals?|parks?|neighborhoods?|streets?|roads?|highways?|"
    r"interstates?|businesses?|malls?|hotels?|motels?|banks?|daycares?|nursing homes?|warehouses?|parking lots?|"
    r"intersections?|pools?|lakes?|zoos?|clinics?|gyms?)\b", re.I)


# Dec 11, render 761: WFAA's "World Robotics Championship comes to North Texas" ("..., inspiring kids to learn in new ways.";
# a 13-second clip of an arena floor) was drafted as a link post. A championship, festival or show that comes to North Texas is
# held at one venue somewhere in a 13-county region; like a North Texas store, it is ours only when the title or description puts
# it on our side. What comes to all of the region (a cold front, flu season) stays the region's.
_EVENT_NOUN = (r"(?:championships?|tournaments?|competitions?|contests?|festivals?|fests?|shows?|concerts?|tours?|expos?|"
               r"conventions?|conferences?|summits?|fairs?|games|races?|marathons?|rodeos?|circus(?:es)?|exhibits?|exhibitions?|"
               r"musicals?|markets?|galas?|cup|finals|bowl|classic|invitational|olympiad)")
_REGION = r"(?:north texas|dfw|the metroplex|metroplex|dallas-fort worth|dallas/fort worth)"
_REGIONAL_EVENT_RE = re.compile(
    r"\b" + _EVENT_NOUN + r"\b[^.:;!?|]{0,30}?\b(?:comes?|coming|came|returns?|returning|returned|heads?|heading|headed|"
    r"arrives?|arriving|arrived|lands?|landing|landed|descends?|descending|is back|are back|kicks? off|kicking off|"
    r"(?:gets? )?under ?way|begins?|beginning|starts?|starting|opens?|opening|rolls?|rolling)\b[^.:;!?|]{0,12}?"
    r"\b(?:to|in|into|on)\s+" + _REGION + r"\b|"
    r"\bbring(?:s|ing)?\b[^.:;!?|]{0,50}?\b" + _EVENT_NOUN + r"\b[^.:;!?|]{0,20}?\bto\s+" + _REGION + r"\b", re.I)


# Dec 16, render 923: CBS Texas's "Salvation Army of North Texas struggles to recruit holiday bell ringers" ("The Salvation
# Army of North Texas is facing challenges recruiting volunteers with just over a week remaining in its Red Kettle Campaign.")
# was drafted as a link post. "North Texas" there is part of a charity's name (a Dallas-based command that serves the whole
# region), not where anything happened. Make-A-Wish North Texas, the North Texas Commission, Ballet North Texas and a "North
# Texas medical center" had passed the gate the same way (a "North Texas food bank" already needed our side, as a bank, since
# render 432). An organization named for the region is ours only when the description puts the story on our side, like a
# North Texas store.
_ORG_NOUN = (r"(?:salvation army|army|society|food banks?|banks?|university|college|foundation|alliance|associations?|council|"
             r"coalition|clubs?|league|chapter|network|cent(?:er|re)|institute|authority|commission|ministr(?:y|ies)|missions?|"
             r"charities|services|partnership|fund|trust|united way|humanity|red cross|make-a-wish|goodwill|scouts|big sisters|"
             r"ymca|ywca|spca|special olympics|orchestra|symphony|opera|ballet|chorus|chorale|theat(?:er|re)|museum|tollway|"
             r"water district|"
             # Dec 20, render 1091: NBC 5's "North Texas nonprofit supports domestic violence survivors during the holidays"
             # ("Hope's Door New Beginning Center, a nonprofit that has served Dallas and Collin counties for about 40 years")
             # was drafted as a link post: a North Texas nonprofit, organization, agency or shelter is one organization
             # somewhere in a 13-county region, like the region's food bank
             r"non-?profits?(?: organizations?)?|organi[sz]ations?|charity|agenc(?:y|ies)|shelters?)")
_REGIONAL_ORG_RE = re.compile(
    r"\b" + _ORG_NOUN + r"\s+(?:of\s+(?:greater\s+)?)?" + _REGION + r"\b|"
    r"\b" + _REGION + r"(?:'s|’s)?\s+(?:[a-z'’-]+\s+){0,2}?" + _ORG_NOUN + r"\b", re.I)
# Fort Worth's own organizations that carry the region's name: naming one names our side, as a town does (the North Texas
# Community Foundation, the Humane Society of North Texas, North Texas Area Community Health Centers and UNT's Health Science
# Center are all in Fort Worth)
_OUR_REGIONAL_ORG_RE = re.compile(
    r"\b(?:north texas community foundation|community foundation of north texas|humane society of north texas|"
    r"north texas area community health cent(?:er|re)s?|(?:university of north texas|unt) health science cent(?:er|re))\b", re.I)


# Nov 28, render 328: WFAA's "3 strangers, 1 rental car: An unlikely road trip from DFW to Tucson" passed on "DFW": a trip that
# leaves DFW for somewhere else is about where it goes; the airport as a starting line is not our place
_TRIP_FROM_RE = re.compile(r"\b(?:from|out of|leaving|left)\s+(?:dfw|dallas-fort worth|north texas)(?:\s+airport)?\s+(?:to|for|bound for)\b",
                           re.I)


# Dec 12, render 781: WFAA's "Doña Maria's final chapter in North Texas" ("A mother & daughter opened a restaurant with a simple
# goal, to share a tasted of their Dominican culture. But now, they tell WFAA why it's time for a new chapter.") was drafted as a
# link post; the restaurant was in Irving (WFAA's article that night: "Popular Irving-based Dominican restaurant to close its
# doors"). A title that names only the region over a description about one restaurant, shop or business someone opened, runs or
# is closing is that one place's story, somewhere in a 13-county region; like a "North Texas" store in the title (render 432),
# it is ours only when the description puts it on our side. Shoppers who "ran to the store" before a freeze run no business.
# One business, never many: "small businesses are closing their doors" across the region is the region's trend, and a store
# that closes early for the ice is the weather's story.
_BUSINESS_NOUN = (r"(?:restaurant|caf[eé]|bakery|food truck|diner|taqueria|eatery|bistro|brewery|winery|distillery|(?:coffee|tea|"
                  r"donut|doughnut|pastry|barber|flower|thrift|record|antique|vintage|gift|bike|pawn|repair|tattoo) ?shop|barbershop|"
                  r"salon|boutique|bookstore|store|shop|food hall|(?:small |family |family-owned |black-owned |minority-owned |"
                  r"women-owned )?business)\b(?!\s+(?:owners?|community|district|association|leaders?|chambers?|groups?|days?|"
                  r"hours|news|travel(?:ers)?|trips?|class(?:es)?|school|card|cards|plan|model)\b)")
_NOT_BETWEEN = r"(?!(?:to|at|in|on|by|for|from|into|near|outside|inside|behind|past|of|with|and|or)\b)"
_RUNS_A_BUSINESS_RE = re.compile(
    r"\b(?:open(?:s|ed|ing)?|reopen(?:s|ed|ing)?|own(?:s|ed|ing)?|run(?:s|ning)?|ran|start(?:s|ed|ing)?|launch(?:es|ed|ing)?|"
    r"found(?:s|ed|ing)?|sell(?:s|ing)?|sold|took over|tak(?:es|ing) over|inherit(?:s|ed|ing)?)\s+(?:up\s+)?"
    r"(?:(?:a|an|the|their|his|her|its|our|this|that)\s+)?(?:" + _NOT_BETWEEN + r"[\w'’&-]+\s+){0,3}?" + _BUSINESS_NOUN + "|"
    # closing it: "closing their restaurant" is the owners'; "closing the store early" for the ice is not one business's story
    r"\b(?:clos(?:e|es|ed|ing)|shut(?:s|ting)? down)\s+(?:their|his|her|its|our)\s+(?:" + _NOT_BETWEEN + r"[\w'’&-]+\s+){0,3}?" +
    _BUSINESS_NOUN + "|"
    r"\b" + _BUSINESS_NOUN + r"[^.]{0,30}?\b(?:(?:is|are|was|will be|will) )?(?:(?:clos(?:e|es|ed|ing)|to close|shut(?:s|ting)? down|"
    r"to shut down)\s+(?:(?:its|their) doors|for good|permanently|after \d+ years)|permanently clos(?:es|ed|ing))\b", re.I)


def names_one_business(text: str) -> bool:
    """'A mother & daughter opened a restaurant ...', '... the bakery is closing its doors': the story is one business
    someone opened, runs or is closing (Dec 12, render 781)."""
    return bool(_RUNS_A_BUSINESS_RE.search(text or ""))


def names_our_place(title: str, desc: str = "") -> bool:
    """A Tarrant-side place, or the region as a whole; but a title whose subject is Dallas ("The Dallas Foundation awards
    ... to North Texas nonprofits") does not become ours because it also says North Texas, and "a North Texas woman" is
    ours only when the description says she is from our side."""
    text = place_text(title).lower()
    ours = [p for p in PLACE_WORDS if p not in REGIONAL_WORDS and p in text]
    if ours and all(p in EDGE_PLACES for p in ours):
        # Dec 22, render 1139: CBS Texas's "Grand Prairie church praying for a Christmas miracle" (Fairview Baptist Church's
        # building, where Comforter Christian Center International worships, put up for sale) was drafted as a link post.
        # Grand Prairie spans Dallas, Tarrant and Ellis counties, most of it in Dallas County: a video set there alone is
        # ours only when its description puts the story on our side
        low_desc = (desc or "").lower()
        return any(p in low_desc for p in PLACE_WORDS if p not in REGIONAL_WORDS and p not in EDGE_PLACES)
    if ours or _OUR_REGIONAL_ORG_RE.search(text):
        return True
    if not any(p in text for p in REGIONAL_WORDS):
        return False
    if _TRIP_FROM_RE.search(text):
        return False
    low_desc = (desc or "").lower()
    if _REGIONAL_PERSON_RE.search(text) or _REGIONAL_PLACE_RE.search(text) or _REGIONAL_OFFICIALS_RE.search(text) or \
            _REGIONAL_EVENT_RE.search(text) or _REGIONAL_ORG_RE.search(text) or names_one_business(text) or \
            names_one_business(low_desc):
        return any(p in low_desc for p in PLACE_WORDS if p not in REGIONAL_WORDS)
    # Dec 21, render 1100: WFAA's "Mosque threats spark security concerns in North Texas" ("The North Texas Islamic Council
    # says it will call on the community to encourage safety and religious freedom.") was drafted as a link post: the council
    # was answering the Milwaukee mosque shooting and the vandalism of a Plano mosque. A description whose speaker is an
    # organization named for the region is that organization's story, somewhere in a 13-county region; like a North Texas
    # nonprofit in the title (render 1091), it is ours only when the description puts it on our side
    if _REGIONAL_ORG_RE.search(low_desc) and not _OUR_REGIONAL_ORG_RE.search(low_desc) \
            and not any(p in low_desc for p in PLACE_WORDS if p not in REGIONAL_WORDS):
        return False
    # Dec 6, render 580: FOX 4's "Severe storms cause damage in North Texas, but some events go on" ("... some events being
    # postponed. But a holiday tradition in Denton went on."): a regional title whose description sets the story in other
    # cities and never on our side is those cities' news
    from ..filters import _IN_ELSEWHERE_RE
    if low_desc and _IN_ELSEWHERE_RE.search(low_desc) and not any(p in low_desc for p in PLACE_WORDS if p not in REGIONAL_WORDS):
        return False
    stripped = text
    for p in REGIONAL_WORDS:
        stripped = stripped.replace(p, " ")
    return re.search(r"\bdallas\b", stripped) is None


def names_tarrant(title: str) -> bool:
    """A Tarrant-side place in the title (Fort Worth, Arlington, Tarrant County, ...), never the region as a whole."""
    text = place_text(title).lower()
    return any(p in text for p in PLACE_WORDS if p not in REGIONAL_WORDS)


# Dec 1, render 452: CBS Texas's "Arlington's Airways Hamburgers leaves lasting impression on loyal customers" (a family-owned
# burger restaurant's profile) was drafted as a link post: a video goes out only as news, and a business profile is a feature
_BUSINESS_PROFILE_RE = re.compile(r"\b(?:loyal (?:customers|following|fans|patrons)|hidden gem|fan[- ]favou?rite|lasting impression|"
                                  r"must[- ]try|serving up|mouth-?watering|foodies?|best (?:burgers?|tacos|bbq|barbecue|pizza|"
                                  r"brunch|donuts?|coffee)|where to (?:eat|get|find))\b", re.I)

# Dec 28, render 1389: the City of Arlington's "Meet the Artist Behind Arlington’s New ‘Touched by Time’ Sculpture | Justin
# Ginsberg" was drafted as a link post (the sculpture's dedication went out Dec 18): a video about the maker behind a thing, or
# the people behind it, is a profile, a feature, and a video only goes out as news. "Meet the new owners of ..." is not one
_MAKERS = (r"artists?|designers?|creators?|makers?|founders?|co-?founders?|chefs?|bakers?|brewers?|builders?|painters?|"
           r"sculptors?|muralists?|musicians?|photographers?|minds?|faces?")
_MAKER_PROFILE_RE = re.compile(
    r"\bmeet (?:the |a |an |this |these |our )?(?:[\w'’.-]+ ){0,3}?(?:" + _MAKERS +
    r"|people|team|crew|family|volunteers?|woman|women|man|men|couple|duo) (?:behind|who|that|making|bringing)\b|"
    r"(?:^|[|:–—-] ?)(?:the )?(?:" + _MAKERS + r") behind\b", re.I)


def maker_profile(title: str) -> bool:
    """'Meet the artist behind ...', 'The makers behind ...', 'Meet the family who ...': a profile of the people behind a thing."""
    return bool(_MAKER_PROFILE_RE.search(title or ""))


# Dec 2, render 467: FOX 4's "Mansfield ISD presents check donations to Toys for Tots" (no description) was drafted as a link
# post: a check presentation is a ceremony staged for the cameras, and a video goes out only when it is clearly news
_CEREMONY_RE = re.compile(r"\bpresents? (?:a |the )?(?:big |giant |\$[\d,.]+(?:k| million)? )?(?:checks?|check donations?)\b|"
                          r"\bcheck presentations?\b|\bpresents? donations? to\b", re.I)


# Dec 7, render 627: Tarrant County's "Tarrant County Commissioners Court: December 8th, 2026." waited for a video share: a
# public body's name and a date, and nothing else, is the meeting's hours-long recording (the "meeting" and "session" titles
# are skipped already), not news. A station's "Commissioners Court approves ..." names what happened and still gets in.
_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|"
          r"nov(?:ember)?|dec(?:ember)?)")
_MEETING_RECORDING_RE = re.compile(
    r"^[\w.'’&\s-]{0,40}?\b(?:commissioners(?:'|’)? court|(?:city|town) council|council|school board|(?:isd )?board of "
    r"(?:trustees|directors|education|adjustment)|planning (?:and|&) zoning(?: commission)?|zoning commission|commission|"
    r"committee|board)\b[\s:|–—,.-]+(?:(?:regular|special|called)[\s-]+)*(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?"
    r"(?:" + _MONTH + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})\.?\s*$", re.I)


# Dec 11, render 747: the City of Arlington's "Arlington Archives Episode 12: “Across the Atlantic: The Story of Arlington's
# Sister City”" (its local-history series) was drafted as a link post: a numbered episode of a channel's series is a program,
# not news, and a video goes out only when it is clearly news
_EPISODE_RE = re.compile(r"\b(?:episode|ep\.?)\s*#?\d+\b", re.I)


# Dec 11, render 766: the City of Arlington's "MyArlingtonTV News | December 13, 2026" (its weekly city news show, dated for the
# Sunday it airs; the thumbnail was the show's segment on its Arlington Archives Ep. 12 podcast) was drafted as a link post that
# said only "WATCH: MyArlingtonTV News": a show's name and a date, and nothing else, is that program's episode, not a story, as a
# body's name and a date is its meeting's recording (render 627). A story's own title names what happened
_PROGRAM_EPISODE_RE = re.compile(
    r"^[\w.'’&\s-]{0,40}?\b(?:news|newscast|update|weekly|report|today|tonight|this week|minute|digest|round-?up|briefing|"
    r"bulletin|show|podcast|headlines)\s*(?:[:|–—]|\s-|//)+\s*(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?"
    r"(?:" + _MONTH + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})\.?\s*$", re.I)


def program_episode(title: str) -> bool:
    """'MyArlingtonTV News | December 13, 2026': a show's name and a date is that program's episode (Dec 11, render 766)."""
    return bool(_PROGRAM_EPISODE_RE.match(collapse_ws(title or "")))


# Dec 11, render 750: WFAA's "Olympic skaters will put on a show in Grapevine this weekend" ("Here's how you can watch.") was
# drafted as a link post: a show still to come, with how to watch it or get tickets, is a preview that sells the show, not news,
# and a video goes out only when it is clearly news. The show's own news, once it happens, still gets in
_SHOW_AHEAD_RE = re.compile(r"\b(?:will|to|set to|getting ready to)\s+(?:put on|perform|take the (?:ice|stage)|headline|play)\b|"
                            r"\b(?:show|concert|performance|performances|exhibition|tour stop)s?\b[^.]{0,40}\b(?:this|next)\s+"
                            r"(?:weekend|week|friday|saturday|sunday)\b|\bthis weekend\b", re.I)
_HOW_TO_SEE_RE = re.compile(r"\bhow (?:you can|to) (?:watch|stream|see (?:it|them|the show)|get tickets|buy tickets|attend)\b|"
                            r"\btickets? (?:are )?(?:on sale|still available)\b|\bwhere to (?:get|buy) tickets\b", re.I)


def show_promo(title: str, desc: str = "") -> bool:
    """'Olympic skaters will put on a show in Grapevine this weekend' + "Here's how you can watch.": a coming show and how to
    see it is a preview that sells it (Dec 11, render 750)."""
    return bool(_SHOW_AHEAD_RE.search(title or "") and _HOW_TO_SEE_RE.search(f"{title or ''} {desc or ''}"))


# Dec 16, render 932: CBS Texas's "Tickets on sale for the Grand Prix of Arlington 2027" ("You’re about to find out just how fast
# those Arlington Grand Prix cars really are! 🏎️💨") was drafted as a link post: a title that announces tickets going on sale
# ("Tickets on sale for ...", "... tickets go on sale Friday", "How to get tickets to ...") is the event's promotion, and a
# video goes out only when it is clearly news. Tickets as a story (a scam, an outage, a lawsuit, prices that soared, angry
# fans) still get in
_TICKET_SALE_TITLE_RE = re.compile(r"\btickets?\s+(?:(?:are|is|now|go|goes|went|going|officially)\s+){0,2}(?:on sale|available)\b|"
                                   r"\bon sale now\b|\b(?:how|where) to (?:get|buy|score|snag) tickets\b", re.I)
_TICKET_STORY_RE = re.compile(r"\b(?:scams?|fraud\w*|lawsuits?|sue[sd]?|suing|outages?|glitch\w*|crash\w*|refunds?|gouging|"
                              r"investigat\w*|complain\w*|frustrat\w*|angry|furious|backlash|soar\w*|skyrocket\w*|spike[sd]?|"
                              r"sold out|sell out|sells out|resale|scalp\w*)\b", re.I)


def ticket_sale_promo(title: str) -> bool:
    """'Tickets on sale for the Grand Prix of Arlington 2027': a ticket sale announced is the event's promotion, not news
    (Dec 16, render 932). 'Fans furious as World Cup tickets go on sale' is a story."""
    t = title or ""
    return bool(_TICKET_SALE_TITLE_RE.search(t)) and not _TICKET_STORY_RE.search(t)


# Dec 11, render 751: WFAA's "Grapevine celebrates the holiday season with ice skating this weekend" ("..., and all December
# long.") was drafted as a link post, a day after its "Olympic skaters will put on a show in Grapevine this weekend" was skipped:
# a town celebrating the season with something to do this weekend or all month long is a things-to-do feature that sells the
# outing, not news, and a video goes out only when it is clearly news. A celebration that happened (a parade, a tree lighting)
# names no such window and still gets in
_SEASON_CELEBRATES_RE = re.compile(r"\b(?:celebrat(?:es?|ing)|rings? in|ringing in|kicks? off|kicking off|welcom(?:es?|ing)|"
                                   r"gets? into|getting into)\s+(?:the\s+)?(?:holiday|christmas|festive|winter|yuletide)\s+"
                                   r"(?:season|spirit)\b|\bcelebrat(?:es?|ing) the holidays\b", re.I)
_ON_OFFER_RE = re.compile(r"\bthis (?:weekend|holiday season|season)\b|\ball (?:december|month|season|winter) long\b|"
                          r"\bthrough(?:out)? (?:december|the (?:holiday )?season|the holidays|new year(?:'|’)?s(?: day| eve)?|"
                          r"january)\b|\bruns? through\b|\b(?:now|still) open\b", re.I)


def seasonal_outing(title: str, desc: str = "") -> bool:
    """'Grapevine celebrates the holiday season with ice skating this weekend' (+ 'and all December long'): a town's holiday
    fun on offer now is a things-to-do feature, not news (Dec 11, render 751)."""
    return bool(_SEASON_CELEBRATES_RE.search(title or "") and _ON_OFFER_RE.search(f"{title or ''} {desc or ''}"))


# Dec 11, render 756: FOX 4's "'Celtic Christmas' brings holiday spirit to North Texas" ("Irish lead dancers Ella Giammichele and
# Gavin Shelvin are in the studio to perform an Irish dance ahead of this Saturday's Celtic Christmas holiday show.") was drafted
# as a link post: guests in a station's studio performing or talking up a show or event still to come is its promotion, not
# news, and a video goes out only when it is clearly news
_IN_STUDIO_RE = re.compile(r"\b(?:in|into|to|at|by|visits?|visited|visiting) (?:the |our )?studios?\b|\bin[- ]studio\b", re.I)
_EVENT_AHEAD_RE = re.compile(r"\bahead of\b[^.]{0,60}?\b(?:shows?|concerts?|performances?|productions?|recitals?|musicals?|"
                             r"festivals?|galas?|premieres?|tours?|exhibits?|exhibitions?|parades?|events?)\b|"
                             r"\b(?:to|will) (?:perform|sing|dance|play)\b[^.]{0,60}?\b(?:this|next) (?:weekend|week|month|"
                             r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


def studio_promo(title: str, desc: str = "") -> bool:
    """'Celtic Christmas' + "... are in the studio to perform an Irish dance ahead of this Saturday's Celtic Christmas holiday
    show": guests in the studio ahead of a show or event still to come are its promotion (Dec 11, render 756)."""
    text = f"{title or ''} {desc or ''}"
    return bool(_IN_STUDIO_RE.search(text) and _EVENT_AHEAD_RE.search(text))


# Dec 12, render 782: NBC 5's "NBC 5 Exclusive: Kirk Franklin talks holiday concert with Arlington students" ("... will share the
# stage with Arlington high school students this weekend for a special holiday concert. NBC 5's Jala Washington went inside a
# high school choir rehearsal ... to discuss what the performance means to him and what audiences can expect.") was drafted as
# a link post: a show still to come and what its audience can expect is a preview that sells it, as how to watch it or get
# tickets is (render 750), and a video goes out only when it is clearly news. News about the show (it is called off, moved, or
# someone is hurt) names that and still gets in
_PERFORMANCE = r"(?:shows?|concerts?|performances?|recitals?|productions?|musicals?|plays|gigs?|tours?|tour stops?)"
_PERFORMANCE_AHEAD_RE = re.compile(
    r"\b(?:will|to|set to|getting ready to|preparing to|prepares to|gearing up to)\s+(?:share the stage|perform|sing|take the stage|"
    r"headline|put on)\b|"
    r"\b(?:upcoming|coming|this weekend(?:'|’)s|next week(?:'|’)s|(?:friday|saturday|sunday)(?:'|’)s)\s+(?:\w+\s+){0,2}?" +
    _PERFORMANCE + r"\b|"
    r"\b" + _PERFORMANCE + r"\b[^.]{0,40}?\b(?:this|next)\s+(?:weekend|week|friday|saturday|sunday)\b|"
    r"\b(?:this|next)\s+(?:weekend|week|friday|saturday|sunday)\b[^.]{0,40}?\b" + _PERFORMANCE + r"\b", re.I)
_WHAT_TO_EXPECT_RE = re.compile(
    r"\bwhat (?:the )?(?:audiences?|fans|viewers|guests|visitors|concertgoers|attendees|crowds?|you|people|families) (?:can|should|"
    r"will|could|might) expect\b|\bwhat to expect\b|\bsneak peek\b|\btalks?\s+(?:about\s+)?(?:(?:the|his|her|their|an?|upcoming|"
    r"holiday|christmas|big|new)\s+){0,2}" + _PERFORMANCE + r"\b|\b(?:went inside|goes inside|go inside|inside)\s+(?:\w+\s+){0,4}?"
    r"rehearsals?\b|\brehears(?:es|ed|ing|al|als) (?:for|ahead of)\b", re.I)
_SHOW_NEWS_RE = re.compile(r"\b(?:cancel(?:s|ed|led|ing|lation)?|postpon(?:es?|ed|ing|ement)|called off|moved indoors|"
                           r"rescheduled|evacuat\w*|shooting|stabbing|crash|fire|injur\w*|hurt|killed|dies|died|arrest\w*|lawsuit|"
                           r"sued|refund\w*)\b", re.I)


def performance_preview(title: str, desc: str = "") -> bool:
    """'Kirk Franklin talks holiday concert with Arlington students' + "... will share the stage ... this weekend ... what
    audiences can expect": a show still to come and what to expect of it is a preview that sells it (Dec 12, render 782)."""
    text = f"{title or ''} {desc or ''}"
    return bool(_PERFORMANCE_AHEAD_RE.search(text) and _WHAT_TO_EXPECT_RE.search(text) and not _SHOW_NEWS_RE.search(text))


# Dec 12, render 795: WFAA's "Federal Reserve raises interest rate’s impact on North Texas housing market" ("The Federal
# Reserve's rate hike affects homebuyers, but Dallas realtor Kevin McDonald advises ...") was drafted as a link post on "North
# Texas": the Fed's decision is the nation's news, and a Dallas realtor's advice does not make it Fort Worth's. A title whose
# subject, ahead of the region's name, is the national economy (the Fed, interest or mortgage rates, inflation, the jobs report,
# the stock market, tariffs) is that national story, unless the title or the description names our side
_NATIONAL_ECONOMY_RE = re.compile(
    r"\b(?:federal reserve|the fed\b|fed(?:['’]s)? (?:rate|rates|chair|decision|meeting|cut|cuts|hike|hikes|pause)\b|"
    r"fed (?:cuts?|raises?|hikes?|holds?|keeps?|lowers?|pauses?)\b|(?:interest|mortgage) rates?|rate (?:cut|hike|increase|"
    r"decrease)s?\b|inflation|consumer price index|jobs report|unemployment rate|stock market|wall street|tariffs?\b|"
    r"recession\b)", re.I)


def national_economy_angle(title: str, desc: str = "") -> bool:
    """'Federal Reserve raises interest rate’s impact on North Texas housing market': the national economy's news, with the
    region's name as its only place (a Dallas realtor in the description is not our side)."""
    text = place_text(title).lower()
    region = min((text.find(w) for w in REGIONAL_WORDS if w in text), default=-1)
    m = _NATIONAL_ECONOMY_RE.search(text)
    if region < 0 or not m or m.start() > region:
        return False                    # "North Texas food banks see more need amid inflation" is the food banks' story
    low_desc = (desc or "").lower()
    return not names_tarrant(text) and not any(p in low_desc for p in PLACE_WORDS if p not in REGIONAL_WORDS)


# Dec 24, render 1222: NBC 5's "North Texas estate sales boom as shoppers hunt for bargains and profits" ("While homes are
# sitting on the market longer, demand for what's inside is growing. Downsizing baby boomers are fueling the estate sale
# business, creating opportunities for bargain hunters and resellers ...") was drafted as a link post on "North Texas": a trade
# booming across the region, told through its shoppers, is a trend feature, as a business profile is (render 452), and a video
# goes out only when it is clearly news. A trend the title or description puts on our side still gets in, and so does news
# about the trade (a scam, an arrest, a closing), a game, the weather or a loud boom
_TREND_RE = re.compile(
    r"\b(?:sales?|business(?:es)?|market|industry|trade|demand|resale|thrift(?:ing)?|shopping|rentals?|tourism)\s+(?:is\s+|are\s+)?"
    r"boom(?:s|ing|ed)?\b|"
    r"\b(?:shoppers|buyers|customers|consumers|bargain hunters|resellers|collectors)\s+(?:hunt|hunting|look|looking|search|"
    r"searching|scramble|scrambling|flock|flocking)\s+(?:for|to)\b", re.I)
_NOT_TREND_RE = re.compile(
    r"\b(?:scams?|fraud\w*|arrest\w*|charged|police|lawsuits?|sued|recalls?|clos(?:e|es|ed|ing|ings|ure|ures)|shut(?:s|ting)? down|"
    r"bankrupt\w*|layoffs?|killed|dies|died|crash\w*|fires?|shooting|stolen|thefts?|warn(?:s|ing|ings)?|wins?|won|beats?|"
    r"victory|game|season|storms?|thunder|hail|tornado\w*|sonic|explosions?|heard|rattl\w*)\b", re.I)


def regional_trend_feature(title: str, desc: str = "") -> bool:
    """'North Texas estate sales boom as shoppers hunt for bargains and profits': a trade booming across the region, told
    through its shoppers, is a trend feature, not news (Dec 24, render 1222)."""
    low = place_text(title).lower()
    if not _TREND_RE.search(low) or names_tarrant(low):
        return False
    low_desc = (desc or "").lower()
    if any(p in low_desc for p in PLACE_WORDS if p not in REGIONAL_WORDS):
        return False                    # "... estate sale companies in Fort Worth are busier than ever" is ours
    return not _NOT_TREND_RE.search(f"{low} {low_desc}")


def meeting_recording(title: str) -> bool:
    """'Tarrant County Commissioners Court: December 8th, 2026.', 'Fort Worth City Council - 12/9/2026': a body's name and a
    date is the recording of its meeting (Dec 7, render 627)."""
    return bool(_MEETING_RECORDING_RE.match(collapse_ws(title or "")))


def wanted_title(cfg: dict, title: str, global_cfg: dict | None = None, desc: str = "") -> bool:
    """The per-channel caution: a station's video must name the place in its own title; a team's video must be a result,
    highlights or a move; hours-long recordings and filler never qualify."""
    low = title.lower()
    skip = list((global_cfg or {}).get("skip_in_title", []) or []) + list(cfg.get("skip_in_title", []) or [])
    if any(s in low for s in SKIP_TITLE) or any(str(s).lower() in low for s in skip):
        return False
    if live_stream_label(title):
        return False                    # "LIVE DFW FORECAST: ..." is the station's live stream, not a story (render 934)
    if _BUSINESS_PROFILE_RE.search(low):
        return False                    # a business profile is a feature, and a video only goes out as news
    if maker_profile(title):
        return False                    # the artist behind a sculpture is a profile, a feature (render 1389)
    if _CEREMONY_RE.search(low):
        return False                    # a check presentation is a ceremony for the cameras, not news
    if meeting_recording(title):
        return False                    # a body's name and a date is its meeting's recording (render 627)
    if _EPISODE_RE.search(title):
        return False                    # a series' numbered episode is a program, not news (render 747)
    if program_episode(title):
        return False                    # a show's name and a date is its episode, not a story (render 766)
    if show_promo(title, desc):
        return False                    # a show still to come and how to see it is a preview that sells it (render 750)
    if ticket_sale_promo(title):
        return False                    # "Tickets on sale for the Grand Prix of Arlington" sells the race (render 932)
    if seasonal_outing(title, desc):
        return False                    # the season's fun on offer this weekend is a things-to-do feature (render 751)
    if studio_promo(title, desc):
        return False                    # guests in the studio ahead of a show still to come promote it (render 756)
    if performance_preview(title, desc):
        return False                    # a show still to come and what to expect of it is its preview (render 782)
    if national_economy_angle(title, desc):
        return False                    # the Fed's rate decision told through a Dallas realtor is the nation's news (render 795)
    if regional_trend_feature(title, desc):
        return False                    # a trade booming across the region, told through its shoppers (render 1222)
    if cfg.get("title_must_name_place") and not names_our_place(low, desc):
        return False
    if cfg.get("title_must_name_tarrant") and not names_tarrant(low):
        # Nov 29, render 363: FC Dallas's "FC Dallas at Portland Timbers Highlights" (a playoff shootout win in Portland) was
        # drafted as a link post: a video goes out only when it is clearly Fort Worth news, and a team that plays outside
        # Tarrant County is the region's, not ours, unless its title names our side
        return False
    need = cfg.get("require_any_in_title")
    if need and not any(str(w).lower() in low for w in need):
        return False
    if cfg.get("require_watchlist_in_title"):      # wires and exchanges: only a video about a subject on the video watchlist
        terms = [str(t).lower() for t in (global_cfg or {}).get("video_watchlist", [])]
        if not any(t in low for t in terms):
            return False
    return True


_DESC_CUT_RE = re.compile(r"\s*(?:Dallas news, weather, sports and traffic|Subscribe to\b|Download the\b|Follow (?:FOX|NBC|WFAA|CBS|KXAS|KDFW|us)\b|"
                          r"For more\b|Watch (?:FOX|NBC|WFAA|CBS|more)\b|Stay up to date\b|Sign up for\b|Read more\b|More:|https?://|#\w+).*$", re.I | re.S)


def description_lead(raw: str) -> str:
    """The first paragraph of a video description, cut before the channel's boilerplate ("Dallas news, weather, sports and
    traffic from KDFW FOX 4 ... Subscribe to FOX 4: ..."), which otherwise tells the category rules a fraud conviction is weather."""
    first = next((p for p in (raw or "").split("\n") if p.strip()), "")
    return collapse_ws(_DESC_CUT_RE.sub("", first)).strip()


def parse_feed(cfg: dict, content: bytes | str, now: datetime, global_cfg: dict | None = None) -> list[Story]:
    root = ET.fromstring(content)
    name = cfg["name"]
    max_age = float((global_cfg or {}).get("max_age_hours", 12))
    stories: list[Story] = []
    for entry in root.findall("a:entry", NS):
        vid = (entry.findtext("yt:videoId", default="", namespaces=NS) or "").strip()
        title = strip_search_label(collapse_ws(entry.findtext("a:title", default="", namespaces=NS) or ""))   # render 1213
        group = entry.find("media:group", NS)
        desc = description_lead(group.findtext("media:description", default="", namespaces=NS) or "") if group is not None else ""
        if not vid or not title or not wanted_title(cfg, title, global_cfg, desc):
            continue
        thumb = None
        if group is not None:
            t = group.find("media:thumbnail", NS)
            thumb = t.get("url") if t is not None else None
        views = None
        if group is not None:
            st = group.find("media:community/media:statistics", NS)
            views = int(st.get("views")) if st is not None and st.get("views", "").isdigit() else None
        published = None
        raw = entry.findtext("a:published", default="", namespaces=NS)
        if raw:
            try:
                published = dtparse.isoparse(raw)
            except ValueError:
                published = None
        if published is None or (now - published).total_seconds() > max_age * 3600:
            continue                                   # undated or older than the window: not today's video
        stories.append(Story(
            id=stable_id("youtube", vid),
            source=name,
            source_kind="video",
            title=truncate(title, 200),
            summary=truncate(desc, 600),
            url=f"https://www.youtube.com/watch?v={vid}",
            published=published,
            category_hint=cfg.get("category_hint"),
            image_url=thumb,
            image_credit=f"Video: {name}",
            image_license="source-owned",
            image_policy="none",                 # their thumbnail is theirs; Facebook fetches its own preview for the link
            official=bool(cfg.get("official", False)),
            always_relevant=bool(cfg.get("always_relevant", False)),
            weight=float(cfg.get("weight", 0.8)),
            extra={"video_id": vid, "channel": name, "handle": cfg.get("handle", ""), "views": views, "feed_title": name,
                   **({"national": True} if cfg.get("national") else {})},
        ))
    return stories


def fetch(settings: Settings, now: datetime) -> list[Story]:
    cfg = settings.sources.get("youtube", {}) or {}
    if settings.offline or not cfg.get("enabled", False):
        return []
    stories: list[Story] = []
    for ch in cfg.get("channels", []) or []:
        if not ch.get("id") or not ch.get("enabled", True):
            continue
        try:
            resp = http.get(FEED.format(id=ch["id"]), headers={"Accept": "application/atom+xml, application/xml;q=0.9, */*;q=0.8"})
            found = parse_feed(ch, resp.content, now, cfg)
            log.info("youtube %-28s %3d videos", ch["name"], len(found))
            stories.extend(found)
        except Exception as exc:
            log.warning("youtube %s failed: %s", ch.get("name"), exc)
    return stories
