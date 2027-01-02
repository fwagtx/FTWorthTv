"""Pre-publish checks: nothing goes out that its source does not support.

Two passes. After the caption is written (phase 1): every caption sentence, number and quotation must be found in the
story's own text (title, summary, article lead, structured fields); a Claude caption that fails is replaced by the
template caption, which is composed from the source's sentences, and a story that still fails is skipped.
Right before publishing (phase 2): the source link must still answer (a pulled article is never promoted), and a wanted
bulletin's agency page is read again so a captured fugitive is never posted.
"""
from __future__ import annotations

from pathlib import Path

import logging
import re
from urllib.parse import urlparse

from .models import PostCopy, PostDraft, Story
from .textutil import derived_root

log = logging.getLogger(__name__)

_STOP = {"the", "a", "an", "of", "in", "on", "at", "to", "for", "and", "or", "with", "after", "as", "by", "is", "are", "was",
         "were", "be", "been", "from", "its", "it", "this", "that", "these", "those", "new", "says", "say", "said", "will",
         "over", "into", "up", "out", "than", "then", "when", "who", "what", "which", "has", "have", "had", "not", "but",
         "his", "her", "their", "they", "them", "she", "he", "we", "you", "our", "also", "about", "more", "most", "now",
         "one", "two", "three", "first", "last", "next", "year", "years", "week", "day", "days", "today", "tonight",
         "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "fort", "worth", "texas", "tx",
         "told", "according", "officials", "police", "city", "county", "there", "here", "where", "still", "just", "some",
         "would", "could", "should", "may", "might", "because", "while", "since", "until", "before", "being", "well",
         "even", "much", "many", "each", "both", "all", "any", "own", "same", "other", "such", "only", "very", "can",
         "does", "did", "do", "if", "so", "no", "yes", "per", "like", "get", "got", "goes", "going", "went", "comes",
         "came", "come", "between", "through", "during", "against", "under", "around", "across", "off", "down", "back",
         "every", "within", "without", "least", "another", "again", "far", "away", "ahead", "near", "stay", "stays"}
# an opening quote mark is never followed by a space: Nov 24, CultureMap's Toys "R" Us story was dropped for the "quotation"
# ' Us, the chain that sells toys, games, electronics...' read between the mark after "R" and a later one
_QUOTE_RE = re.compile(r'"(?!\s)([^"]{12,}?)"|“(?!\s)([^”]{12,}?)”|(?:^|(?<=[\s(]))\'(?!\s)([^\']{12,}?)\'(?=[\s.,;:!?)]|$)|'
                       r'(?:^|(?<=[\s(]))‘(?!\s)([^’]{12,}?)’(?=[\s.,;:!?)]|$)')
_NUMBER_RE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")


def _norm(text: str) -> str:
    text = (text or "").lower()
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    return re.sub(r"\s+", " ", text).strip()


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z'-]{3,}", _norm(text)) if w.strip("'-") not in _STOP]


def _stem(w: str) -> str:
    w = w.strip("'-")
    for suf in ("'s", "ies", "ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'“‘(])", (text or "").replace("\n", " "))
    return [p.strip() for p in parts if len(p.strip()) > 20]


def source_text(story: Story) -> str:
    """Everything the writer was allowed to know: title, summary, article lead and the structured fields."""
    parts = [story.title or "", story.summary or ""]
    for k, v in (story.extra or {}).items():
        if isinstance(v, (str, int, float)) and k not in ("scope", "feed_title", "image_query"):
            parts.append(str(v))
        elif isinstance(v, list):
            parts.extend(str(x) for x in v if isinstance(x, (str, int, float)))
        elif isinstance(v, dict):
            parts.extend(str(x) for x in v.values() if isinstance(x, (str, int, float)))
    return _norm(" ".join(parts))


# fixed wording the template writer adds around the facts (tip lines, ticket lines, sign-offs): not claims about the story
TEMPLATE_PHRASES = ("crime stoppers", "submit a tip", "you stay anonymous", "tickets in the comments", "stay safe out there",
                    "national weather service", "good morning, fort worth", "this weekend in fort worth", "dm us", "follow ",
                    "share this post", "presumed innocent", "charges are accusations", "we'll share updates")
STRUCTURED_KINDS = ("nws_alert", "nws_forecast", "event", "event_roundup", "wanted", "arrest_log", "culture", "video", "submission")
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\b")


def _digits(text: str) -> set[str]:
    return {d.lstrip("0") or "0" for d in re.findall(r"\d[\d,]*(?:\.\d+)?", text.replace(",", ""))}


# Nov 26, render 271: the Fort Worth Report's "Weekend Worthy" column was captioned "Nothing like the delicious smell of turkey
# roasting in the oven to remind me: Happy Thanksgiving!": a writer's own voice outside quotation marks is a column's, not ours
_QUOTED_SPAN_RE = re.compile(r"“[^”]*”|\"[^\"]*\"")
_FIRST_PERSON_RE = re.compile(r"(?<![\w’'-])(?:I|[Mm]e|[Mm]y|[Mm]ine|I’m|I'm|I’ve|I've)(?![\w’'-])")


# Nov 30, render 420: IGN's Star Wars trailer piece was captioned "We break down this and other burning questions from the new
# trailer.": an outlet speaking as "we" about its own work is its voice, not our news
_OUTLET_VOICE_RE = re.compile(r"(?<![\w’'-])[Ww]e(?:’ve|'ve)?\s+(?:break(?:s)? down|broke down|look(?:ed)? at|rank(?:ed)?|explain(?:ed)?|"
                              r"explore[ds]?|answer(?:ed)?|tried|tested|asked|spoke|talked|reviewed|picked|rounded up|compiled|"
                              r"dig into|dug into|went hands-on|played|watched|know so far)\b|"
                              r"\b[Hh]ere(?:’s|'s| is) what we\b|\b[Oo]ur (?:picks|list|ranking|rankings|review|guide|take|predictions)\b|"
                              # Dec 1, render 439: CBS Sports' "Unfortunately, we aren't talking about any of those today. Instead,
                              # we're going to take a look at the teams who fell short of expectations."
                              r"(?<![\w’'-])[Ww]e(?:’re|'re| are)\s+(?:going to |gonna )?(?:take a (?:look|closer look|deep dive)|look(?:ing)? at|"
                              r"break(?:ing)? down|rank(?:ing)?|diving into|dive into)\b|"
                              r"(?<![\w’'-])[Ww]e (?:aren’t|aren't|are not|’re not|'re not) (?:talking|looking)\b")


# Dec 7, render 628: KXAN's "Cowboys' Dak Prescott promotes cancer screenings with 'My Cause My Cleats' campaign" ("Dallas
# Cowboys quarterback Dak Prescott teams up with Baylor Scott & White for My Cause My Cleats.") was turned down as a column
# for its "My": a name the headline puts in quotation marks (the NFL's My Cause My Cleats, a show called 'My Fair Lady') is the
# subject's name wherever the caption repeats it, not the writer's voice. Single quotation marks count as quotes too.
_HEADLINE_QUOTED_RE = re.compile(r"[\"“‘]([^\"“”‘’]{6,80})[\"”’]|(?:^|(?<=[\s(]))'(?!\s)([^']{6,80}?)(?<!\s)'(?=[\s.,;:!?)]|$)")
_SINGLE_QUOTED_SPAN_RE = re.compile(r"‘[^‘’]{2,120}’(?![\w])|(?:^|(?<=[\s(]))'(?!\s)[^']{2,120}?(?<!\s)'(?=[\s.,;:!?)]|$)")


def _headline_names(title: str) -> list[re.Pattern]:
    """Patterns for the phrases a headline quotes (two words or more), spaced and punctuated as the caption may have them."""
    out = []
    for a, b in _HEADLINE_QUOTED_RE.findall(title or ""):
        words = re.findall(r"[\w’'&]+", a or b)
        if len(words) >= 2:
            out.append(re.compile(r"(?<![\w’'-])" + r"[\W_]{1,3}".join(re.escape(w) for w in words) + r"(?![\w’'-])"))
    return out


def first_person_voice(caption: str, title: str = "") -> str:
    """The first-person word a caption uses outside quotation marks ('' when none), or an outlet's "we break down".
    A phrase the headline quotes ("'My Cause My Cleats' campaign") is a name wherever the caption repeats it."""
    text = _QUOTED_SPAN_RE.sub(" ", caption or "")
    for name in _headline_names(title):
        text = name.sub(" ", text)
    text = _SINGLE_QUOTED_SPAN_RE.sub(" ", text)
    m = _FIRST_PERSON_RE.search(text) or _OUTLET_VOICE_RE.search(text)
    return m.group(0) if m else ""


def caption_problems(copy: PostCopy, story: Story, *, min_ratio: float = 0.6, writer: str | None = None) -> list[str]:
    """Why a caption cannot go out: a sentence, number or quotation the source does not contain.
    Template captions for structured sources (alerts, forecasts, events, wanted bulletins) are built from the fields
    themselves, so only their numbers and quotations are checked."""
    src = source_text(story)
    src_stems = {_stem(w) for w in _words(src)}
    src_digits = _digits(src)
    problems: list[str] = []
    caption = copy.caption or ""
    voice = first_person_voice(caption, story.title) if story.source_kind in ("rss", "video") else ""
    if voice:
        problems.append(f"the caption speaks in a writer's own voice ({voice!r}): a column, not our news")
    check_sentences = not (writer == "template" and story.source_kind in STRUCTURED_KINDS)
    for sent in _sentences(caption) if check_sentences else []:
        low = _norm(sent)
        if any(p in low for p in TEMPLATE_PHRASES):
            continue
        words = [_stem(w) for w in _words(sent)]
        if len(words) >= 3:
            hit = sum(1 for w in words if w in src_stems)
            if hit / len(words) < min_ratio:
                problems.append(f"sentence not supported by the source: {sent[:80]!r}")
    for num in _NUMBER_RE.findall(_TIME_RE.sub(" ", caption)):     # clock times are formatted by us, not quoted
        bare = (num.strip("$%").replace(",", "")).lstrip("0") or "0"
        if bare not in src_digits and bare.rstrip("0").rstrip(".") not in src_digits:
            problems.append(f"number not in the source: {num}")
    for groups in _QUOTE_RE.findall(caption):
        quote = next((g for g in groups if g), "")
        q = _norm(quote).strip(" .,")
        if len(q.split()) >= 3 and q not in src:
            problems.append(f"quotation not in the source: {quote[:60]!r}")
    if story.source_kind == "rss":
        off = off_subject(caption, story.title or "")
        if off:
            problems.append(off)
    if story.source_kind in ("rss", "video"):
        unnamed = unnamed_team(caption, story.title or "")
        if unnamed:
            problems.append(unnamed)
        teaser = schedule_teaser(caption, story.title or "")
        if teaser:
            problems.append(teaser)
    problems += weekday_mismatches(caption, story.published)
    problems += name_spellings(caption)
    clash = status_clash(story.title or "", caption)
    if clash:
        problems.append(clash)
    if "weather" in (story.category or "", story.category_hint or ""):
        sky = sky_clash(copy.headline or story.title or "", caption)
        if sky:
            problems.append(sky)
    return problems


# Dec 22, render 1161: the Fort Worth Report's "Ready to soar: F-35 flyover at Armed Forces Bowl game in Fort Worth" was skipped
# as off its subject, with a caption that named both ("Four Fort Worth-assembled F-35 Lightning II fighter jets will fly over the
# TCU campus. The roar of F-35 Lightning II fighter jets will fill the sky over Fort Worth Wednesday afternoon."): a name with a
# number in it ("F-35", "I-35W", "B-52") was no word to the check, and "fly over" is the headline's "flyover" in two words
_MARK_RE = re.compile(r"\b[a-z]{1,4}-?\d{1,4}[a-z]?\b")


def _marks(text: str) -> set[str]:
    """Names with a number in them: 'f-35', 'i-35w', 'b-52'."""
    return {m.replace("-", "") for m in _MARK_RE.findall(_norm(text))}


# Dec 25, render 1261: "Police said a man was fatally shot Thursday afternoon ..." tells the "fatal shooting" of its headline, but
# the stems the check compares are cut by suffix, so "shot" and "fatally" were other words to it. A word's irregular forms and its
# adverb are the same word here.
# Jan 1, render 1547: the Fort Worth Report's "Tarrant County swears in first Democratic county and district clerks in decades",
# captioned with its own dek (the two new clerks "take the oaths to their respective offices"), was held as off its subject:
# taking the oath is being sworn in, but the check had no word of the headline's in it. An oath is the swearing-in
_LEMMAS = {"shot": "shoot", "fatally": "fatal", "stole": "steal", "stolen": "steal", "fled": "flee",
           "oath": "swear", "sworn": "swear", "swore": "swear"}


def _lemma(w: str) -> str:
    s = _stem(w)
    s = _LEMMAS.get(s, s)
    # Dec 25, render 1269: "legislation" and "legislative", "investigation" and "investigators" (textutil.derived_root)
    return derived_root(s)


# Dec 26, render 1310: the Fort Worth Report's "Walk for Peace got the nation's attention. This Buddhist nun saw it every step of
# the way", captioned with its own dek ("Nun Ñāņikā Mi helped the monks with driving the bus, coordinating stays, food and
# more."), was held as off its subject: the words compared are four letters or more, and the nun the headline is about has three.
# A person the headline names in three letters, named in the caption too, is the headline's subject
_PERSON_WORDS_3 = frozenset({"nun", "man", "men", "boy", "mom", "dad", "kid", "son", "cop", "vet"})

# Dec 29, render 1440: the Fort Worth Report's "Will amendments to a 2025 law close concerning loopholes to gas well closures?",
# captioned with its own dek and lead ("The costs of plugging inactive wells increases every year. A 2025 law looked to ease the
# process. ..."), was held as off its subject: "law" and "gas" have three letters, "well" is the adverb to the check, and a year
# is no word. A thing the headline names by its year ("a 2025 law", "the 2026-27 season"), named so in the caption too, is the
# headline's subject
_YEAR_THING_RE = re.compile(r"\b((?:19|20)\d\d(?:-\d{2,4})?) ([a-z][a-z'-]{2,})")


def _year_things(text: str) -> set[tuple[str, str]]:
    """('2025', 'law') for "a 2025 law": a year and the word it names."""
    return {(y, _lemma(w)) for y, w in _YEAR_THING_RE.findall(_norm(text)) if w.strip("'-") not in _STOP}


def off_subject(caption: str, headline: str) -> str:
    """Dec 2, render 465: the caption of WFAA's "Wyatt Johnston has a hat trick to lead the Stars to a 4-2 win over the Kraken"
    was only "Brandon Montour and Jordan Eberle scored for Seattle (12-11-2).": a caption that shares no word with its headline
    tells some other part of the story, and the reader never learns what happened. A name with a number in it ("F-35") is a
    word, and two words that make one of the headline's ("fly over", "flyover") name it too (render 1161)."""
    title = {_lemma(w) for w in _words(headline)}
    body = {_lemma(w) for w in _words(caption)}
    if len(title) >= 2 and body and not (title & body):
        if _marks(headline) & _marks(caption):
            return ""
        if _acronyms(headline) & _acronyms(caption):
            return ""
        if _year_things(headline) & _year_things(caption):
            return ""                                   # "a 2025 law" in both (render 1440)
        raw = re.findall(r"[a-z]+", _norm(caption))
        if _PERSON_WORDS_3 & set(re.findall(r"[a-z]+", _norm(headline))) & set(raw):
            return ""                                   # "This Buddhist nun ..." / "Nun Ñāņikā Mi helped ..." (render 1310)
        if title & {_lemma(a + b) for a, b in zip(raw, raw[1:])}:
            return ""
        if title & _compounds(raw):
            return ""                                   # "fire guns" / "gunfire" (render 1463)
        return "the caption never names what the headline is about"
    return ""


# Dec 30, render 1463: WFAA's "Fort Worth police urge New Year's revelers to avoid celebratory gunfire amid safety warnings",
# captioned with its own dek ("Fort Worth police chief Eddie Garcia said people who fire guns irresponsibly will be held
# accountable."), was held as off its subject all morning: the two words that make "gunfire" come the other way round, and
# "guns" keeps its plural to a stemmer that cuts no word below four letters. Two neighboring words that make one of the
# headline's, either way round and in their base forms ("fire guns", "guns fired", "firing guns"), name it
def _bases(w: str) -> set[str]:
    """A word and its base forms for a compound: 'guns' -> 'gun', 'fired' and 'firing' -> 'fire'."""
    forms = {w}
    if w.endswith("s") and len(w) > 3:
        forms.add(w[:-1])
    if w.endswith("ed") and len(w) > 4:
        forms |= {w[:-2], w[:-1]}
    if w.endswith("ing") and len(w) > 5:
        forms |= {w[:-3], w[:-3] + "e"}
    return forms


def _compounds(raw: list[str]) -> set[str]:
    """The words two neighbors make, either way round, in their base forms ('fire guns' -> 'gunfire')."""
    out: set[str] = set()
    for a, b in zip(raw, raw[1:]):
        if len(a) < 3 or len(b) < 3:
            continue
        for x in _bases(a):
            for y in _bases(b):
                out |= {_lemma(x + y), _lemma(y + x)}
    return out


# Dec 24, render 1234: the Fort Worth Report's "Commissioners court attendees hope to see criminal charges dismissed under new
# Tarrant County DA" was skipped as off its subject with the Report's own dek for a caption ("Newly elected Democratic DA said she
# will appoint an independent prosecutor to handle two meeting-disruption cases."): a word is four letters to the check, so the
# "DA" both name was no word. A short name in capitals ("DA", "ISD", "TCU", "ICE") that both write is the subject named
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,5}\b")


def _acronyms(text: str) -> set[str]:
    """Short names in capitals: 'DA', 'ISD', 'TCU' (never a stop word a headline set in capitals happens to have)."""
    return {a for a in _ACRONYM_RE.findall(text or "") if a.lower() not in _STOP}


_THE_TEAM_RE = re.compile(r"\bthe (?:team|club|franchise)\b", re.I)


def unnamed_team(caption: str, headline: str) -> str:
    """Dec 4, render 531: WFAA's "Now that the Mavericks have a new deal with the City of Dallas, what about the Stars?" came with
    "The economic development deal paves the way for a new multi-billion dollar arena ... Under the deal, the team would build an
    arena ...": it shares "deal" with its headline, so off_subject let it through, but the headline names two teams and the caption
    says "the team" without naming either, and the reader never learns which team it means."""
    if not _THE_TEAM_RE.search(caption or ""):
        return ""
    from .filters import _named_teams
    teams = _named_teams(headline)
    if not teams or _named_teams(caption) & teams:
        return ""
    return 'the caption says "the team" but never names the team the headline is about'


# Dec 17, render 955: KXAN's "Full 2027 Texas football schedule released" (from its Austin Horns Report desk) came with the one
# line "The full 2027 regular season schedule has now been unveiled for teams in the Southeastern Conference.": the post said a
# schedule was out and gave none of it, so the news was only in the outlet's article. A schedule story's caption carries some of
# the schedule: TCU's "TCU will host Big Ten-member Oregon on Sept. 18, 2027" and the Wings' "There will be 50 regular season
# games this season, with 25 set to be played at American Airlines Center" do
_SCHEDULE_OUT_RE = re.compile(r"\bschedules?\b[^.:;!?]{0,40}?\b(?:released|unveiled|announced|revealed|out|set)\b|"
                              r"\b(?:releases?|unveils?|announces?|reveals?|sets?)\b[^.:;!?]{0,40}?\bschedules?\b", re.I)
_SCHEDULE_FACT_RE = re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|"
                               r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b|"
                               r"\b(?!(?:19|20)\d\d\b)\d+\b|"
                               r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen)\b|"
                               r"\b(?:vs\.?|versus|against|hosts?|hosting|visits?|opens?|opener|faces?|travels?\s+to)\b", re.I)


def schedule_teaser(caption: str, headline: str) -> str:
    """The headline says a schedule is out and the caption gives none of it: no game, date, day or count."""
    if not _SCHEDULE_OUT_RE.search(headline or "") or _SCHEDULE_FACT_RE.search(caption or ""):
        return ""
    return "the headline says a schedule is out and the caption gives none of it (no game, date or count)"


# Nov 25: Billboard's "Macy's 100th Thanksgiving Day Parade Has Been Postponed: Here's the New Date" came with the dek "The
# Macy's 100th Thanksgiving Day Parade 2026 has officially been canceled.", which the caption kept
_POSTPONED_RE = re.compile(r"\b(?:postponed|postpones|delayed|delays|rescheduled|reschedules|moved to|pushed back)\b", re.I)
_CANCELED_RE = re.compile(r"\b(?<!not )(?:canceled|cancelled|cancels|scrapped|called off)\b", re.I)


def status_clash(headline: str, caption: str) -> str:
    """The caption says an event was canceled where the headline says postponed, or the other way round."""
    if _POSTPONED_RE.search(headline) and _CANCELED_RE.search(caption) and not _CANCELED_RE.search(headline):
        return "caption says canceled where the headline says postponed"
    if _CANCELED_RE.search(headline) and _POSTPONED_RE.search(caption) and not _POSTPONED_RE.search(headline):
        return "caption says postponed where the headline says canceled"
    return ""


# Dec 8, render 664: CBS News Texas's "Expect more clouds than sunshine across North Texas before temperatures return to 60s
# midweek" came over its updated forecast, "Expect mostly sunny skies for the rest of the day and calm winds this evening.": the
# card said clouds and the caption said sun. An outlet's daily forecast page keeps its morning headline over a rewritten body.
_CLOUDY_RE = re.compile(r"\bmore clouds than sun(?:shine)?\b|\bmostly cloudy\b|\bcloudy (?:skies|day|afternoon|today)\b|\bovercast\b|"
                        r"\bgr[ae]y skies\b|\bclouds (?:hang|stick|linger)\w*\b", re.I)
_SUNNY_RE = re.compile(r"\bmore sun(?:shine)? than clouds\b|\bmostly sunny\b|\bsunny skies\b|\bplenty of sun(?:shine)?\b|\bclear skies\b|"
                       r"\babundant sunshine\b|\bsunshine (?:returns|is back)\b", re.I)
# a sky that changes, or another day's sky, is no contradiction
_SKY_TURN_RE = re.compile(r"\b(?:give way|giving way|gives way|clearing|clear out|decreasing clouds|increasing clouds|then|turning|"
                          r"becoming|by (?:the )?(?:afternoon|evening)|later)\b", re.I)
_LATER_RE = re.compile(r"\b(?:tomorrow|tonight|overnight|weekend|midweek|later this week|next week|monday|tuesday|wednesday|thursday|"
                       r"friday|saturday|sunday)\b", re.I)


def sky_clash(headline: str, caption: str) -> str:
    """A weather card that says clouds over a caption that says sun for the same day, or the other way round."""
    clause = re.split(r"\s+(?:before|ahead of|as|but|while|until|with)\s+|[,;:–—]", headline or "")[0]
    first = re.split(r"(?<=[.!?])\s+", (caption or "").strip())[0]
    if any(r.search(t) for r in (_SKY_TURN_RE, _LATER_RE) for t in (clause, first)):
        return ""
    if _CLOUDY_RE.search(clause) and not _SUNNY_RE.search(clause) and _SUNNY_RE.search(first) and not _CLOUDY_RE.search(first):
        return "the card says clouds where the caption says sun"
    if _SUNNY_RE.search(clause) and not _CLOUDY_RE.search(clause) and _CLOUDY_RE.search(first) and not _SUNNY_RE.search(first):
        return "the card says sun where the caption says clouds"
    return ""


# one person spelled two ways is a typo in the source: Nov 24, FOX 4's House District 93 caption went out with "Erick Lomick" and
# "Erika Lomick" in one paragraph (her name is Ericka). Two first names that share their first three letters and one surname
# are one person whose name we cannot be sure of.
_FULL_NAME_RE = re.compile(r"(?=\b([A-Z][a-z]{2,})\s+(?:[A-Z]\.\s+)?([A-Z][a-z]{2,}(?:-[A-Z][a-z]+)?)\b)")   # overlapping:
_NOT_FIRST = {"democrat", "democratic", "democrats", "republican", "republicans", "former", "state", "texas", "north", "south",  # "Democrat
              "east", "west", "the", "fort", "city", "county", "mayor", "judge", "sen", "rep", "gov", "coach", "officer", "chief",  # Erika
              "police", "sheriff", "president", "senator", "representative", "commissioner", "trustee", "dr", "superintendent"}  # Lomick"


def name_spellings(text: str) -> list[str]:
    seen: dict[str, set[str]] = {}
    for m in _FULL_NAME_RE.finditer(text or ""):
        first, last = m.group(1), m.group(2)
        if first.lower() not in _NOT_FIRST:
            seen.setdefault(last, set()).add(first)
    out = []
    for last, firsts in seen.items():
        names = sorted(firsts)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if a[:3].lower() == b[:3].lower():
                    out.append(f"one person spelled two ways: {a} {last} / {b} {last}")
    return out


_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_WEEKDAY_DATE_RE = re.compile(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
                              r"[a-z]*\.?\s+(\d{1,2})\b")
_YEAR_CUE_RE = re.compile(r"\b(20\d{2})\b|['’](\d{2})\b")
_SENTENCE_END_RE = re.compile(r"[.!?]\s+(?=[A-Z\"“])")


def _sentence_years(text: str, start: int, end: int) -> set[int]:
    """The years named in the sentence around text[start:end] ("the 2027 tour", "Sept. 9, 2027", "the '27 tour")."""
    begin = max((m.end() for m in _SENTENCE_END_RE.finditer(text, 0, start + 1)), default=0)
    stop = next((m.start() for m in _SENTENCE_END_RE.finditer(text, end)), len(text))
    return {int(a) if a else 2000 + int(b) for a, b in _YEAR_CUE_RE.findall(text[begin:stop])}


def weekday_mismatches(text: str, published=None) -> list[str]:
    """'until 6 a.m. Monday, Nov. 26' in a story published Nov 22, 2026 (a Sunday): Nov. 26 is a Thursday. A weekday that
    disagrees with its date means one of them is wrong (often a recycled article), and the page must not repeat it.
    A sentence that names the year settles it: Dec 8, render 655, CultureMap's "the 2027 co-headlining Double Trouble Double
    Vision Tour, which will include a stop at Ariat Arena in Fort Worth on Thursday, September 9" was held back as "Thursday,
    Sep 9 is a Wednesday in 2026"; Sep 9, 2027 is a Thursday."""
    from datetime import date, datetime, timezone
    ref = (published or datetime.now(timezone.utc)).date() if hasattr(published or datetime.now(timezone.utc), "date") else date.today()
    out = []
    for match in _WEEKDAY_DATE_RE.finditer(text or ""):
        wd, mon, day = match.groups()
        m, d = _MONTHS[mon.lower()[:3]], int(day)
        named = []
        for year in _sentence_years(text, match.start(), match.end()):
            try:
                named.append(_WEEKDAYS[date(year, m, d).weekday()])
            except ValueError:
                continue
        if wd.lower() in named:
            continue
        for year in (ref.year, ref.year + 1, ref.year - 1):
            try:
                when = date(year, m, d)
            except ValueError:
                continue
            if abs((when - ref).days) <= 200:
                if _WEEKDAYS[when.weekday()] != wd.lower():
                    out.append(f"weekday and date disagree: {wd}, {mon} {d} is a {_WEEKDAYS[when.weekday()].title()} in {year}")
                break
    return out


def source_alive(url: str, *, timeout: int = 20) -> str | None:
    """A pulled article (404/410) or a link that now lands on a homepage must not be promoted; bot walls (403) are not
    evidence of anything, and a network error is reported, not treated as a dead link."""
    if not url:
        return None
    try:
        from . import http
        resp = http.session().get(url, timeout=timeout, allow_redirects=True)
    except Exception as exc:
        log.warning("source check could not reach %s: %s", url, exc)
        return None
    if resp.status_code in (404, 410):
        return f"source link returns {resp.status_code}"
    final = urlparse(resp.url or url)
    if urlparse(url).path.strip("/") and not final.path.strip("/"):
        return "source link now redirects to the homepage"
    return None


def wanted_still_listed(story: Story, *, timeout: int = 20) -> str | None:
    """Read the agency's page again: a fugitive who was caught since the run began is never posted."""
    name = str((story.extra or {}).get("name") or "").strip()
    if story.source_kind != "wanted" or not name or not story.url:
        return None
    try:
        from . import http
        page = _norm(http.session().get(story.url, timeout=timeout).text)
    except Exception as exc:
        log.warning("wanted check could not read %s: %s", story.url, exc)
        return None
    page = re.sub(r"<[^>]+>", " ", page)
    tokens = [t for t in _norm(name).split() if len(t) > 1]
    if not all(t in page for t in tokens):
        return f"{name} is no longer listed on the agency's page"
    return None


OWN_PHOTO_PROVIDERS = ("source", "nws", "ticketmaster", "camera", "placeholder", "card", "quote")


def photo_subject_problem(draft: PostDraft) -> str | None:
    """A library or stock photo must still show what the headline is about (checked again at publish time)."""
    if draft.mode != "photo" or not draft.image or draft.image.provider in OWN_PHOTO_PROVIDERS:
        return None
    from .images.subject import subject_fits
    extra = draft.story.extra or {}
    # a calendar moment with photo words is planned as its beat (render 1482) and checked the same way (render 1484)
    moment_query = str(extra.get("image_query") or "") if draft.story.source_kind == "culture" and extra.get("photo_words") else ""
    ok, why = subject_fits(draft.story.title, draft.story.summary or "", draft.copy.category, draft.image.subject,
                           kind=draft.story.source_kind, moment_query=moment_query)   # as written: names come from capitals
    return None if ok else f"photo does not show the subject: {why}"


def preflight(draft: PostDraft, *, network: bool = True) -> list[str]:
    """Everything that must hold right before a post is handed to the publisher."""
    problems = caption_problems(draft.copy, draft.story, writer=draft.writer)
    if network:
        dead = source_alive(draft.story.url)
        if dead:
            problems.append(dead)
        gone = wanted_still_listed(draft.story)
        if gone:
            problems.append(gone)
    if draft.mode == "photo" and draft.image is None:
        problems.append("photo post without an image")
    wrong = photo_subject_problem(draft)
    if wrong:
        problems.append(wrong)
    if draft.mode == "video" and not draft.video_url and not (draft.video_path and Path(draft.video_path).exists()):
        problems.append("video post without a clip")
    return problems
