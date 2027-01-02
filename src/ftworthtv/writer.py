"""Caption writer: Claude (structured output, Dallas-Texas-TV voice) with a deterministic template fallback."""
from __future__ import annotations

import difflib
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone

from dateutil import parser as dtparse

from .config import Settings
from .models import CATEGORIES, PostCopy, Story
from .textutil import clean_hashtag, collapse_ws, fmt_time, relative_day, smart_headline, truncate

log = logging.getLogger(__name__)

CATEGORY_EMOJI = {"breaking": "🚨", "crime": "🚔", "traffic": "🚧", "weather": "⛈️", "events": "🎟️", "food": "🌮",
                  "sports": "🏈", "culture": "🤠", "community": "💜", "business": "🏗️", "politics": "🏛️", "other": "📍"}
PLACES = ["Arlington", "Keller", "Southlake", "Grapevine", "Colleyville", "Mansfield", "Burleson", "Crowley", "Benbrook",
          "Haltom City", "North Richland Hills", "Hurst", "Euless", "Bedford", "Saginaw", "White Settlement", "Azle", "Weatherford"]
TOPIC_HASHTAGS = {
    "tcu": ["#TCU", "#GoFrogs"], "horned frogs": ["#TCU", "#GoFrogs"], "rodeo": ["#Rodeo", "#Cowtown"], "stock show": ["#FWSSR", "#Cowtown"],
    "stockyards": ["#Stockyards"], "dickies arena": ["#DickiesArena"], "billy bob": ["#BillyBobsTexas"], "sundance square": ["#SundanceSquare"],
    "cowboys": ["#DallasCowboys"], "rangers": ["#TexasRangers"], "mavericks": ["#Mavs"], "stars": ["#TexasHockey"],
    "texas motor speedway": ["#TexasMotorSpeedway"], "i-35w": ["#I35W"], "35w": ["#I35W"], "arlington": ["#Arlington"],
    "near southside": ["#NearSouthside"], "magnolia": ["#MagnoliaAve"], "west 7th": ["#West7th"], "cultural district": ["#CulturalDistrict"],
}
EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
_EMOJI_RUN = r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]+"
_EMOJI_BEFORE_CAPITAL_RE = re.compile(r"(?<=[^\W_])" + _EMOJI_RUN + r"(?=[A-Z])")
_EMOJI_BETWEEN_WORDS_RE = re.compile(r"(?<=[\w.!?,;:)\"'’”])" + _EMOJI_RUN + r"(?=[\w(\"'‘“])")
URL_RE = re.compile(r"https?://\S+")
HASHTAG_RE = re.compile(r"(?<!\w)#(?!\d{1,2}\b)\w+")   # "#11 Texas Tech" is a ranking, not a hashtag (Nov 25)
# Dec 8, render 658: the City of Arlington's "Arlington Ranked #1 in 2026 National Night Out Awards" went on the card as
# "Arlington Ranked 1 in 2026 National Night Out Awards": the headline lost every "#". A rank's number sign is said "No."
RANK_SIGN_RE = re.compile(r"(?<![\w&])#(?=\d)")


def headline_marks(headline: str) -> str:
    """'Arlington Ranked #1 in ...' -> 'Arlington Ranked No. 1 in ...'; a hashtag's or a handle's mark is dropped."""
    return re.sub(r"[#@]", "", RANK_SIGN_RE.sub("No. ", headline or ""))


# --------------------------------------------------------------------------- prompt
DALLAS_CAPTION_RULES = """    Write it EXACTLY like the Dallas Texas TV page (120 of their posts studied, Nov 2026): a plain news brief in one to
    three short paragraphs, median 250 characters, never over 400. The caption NEVER repeats the card headline; it tells
    the story in fuller form. Two house shapes, pick whichever fits:
      (a) wire style: a lead sentence with the news, then one line of context.
          "Waymo has temporarily suspended driverless freeway rides in Austin and other U.S. markets following safety
           concerns after several of its vehicles entered active crash scenes.\n\nThe company says surface-street rides continue."
      (b) plain local style: short sentences, then a closing "what happens next" line with a date when there is one.
          "Rep. Eddie Morales Jr. of Eagle Pass filed House Bill 410. It would make it illegal for ICE agents in Texas to
           cover their faces.\n\nLawmakers take it up when the session starts Jan. 12."
    Attribute inline, the way they do ("according to ESPN", "a WalletHub study found", "the city says"); never a "via"
    line, never a URL. No emoji at all in the caption (their captions have none). No hashtags, no hook line, no bullets,
    no "📍" line, no follow line, no questions to the audience. Facts only from the source text; never invent a quote.
    For WANTED posts: "<City> police are looking for <name>, wanted for <charge>. Crime Stoppers is offering up to
    <reward> for information leading to an arrest." then a second paragraph with the tip phone.
    The headline (printed on the card) may start with "BREAKING:" for genuinely breaking news, otherwise plain."""
DETAILED_CAPTION_RULES = """    Line 1 = the hook, under 90 characters (this is what shows before "See more").
    Then 1-3 short lines with the key facts (who / what / where / when) taken ONLY from the source text.
    Then a "📍 <City>, TX" line (or the neighborhood: Stockyards, Near Southside, West 7th, Arlington...).
    End with a follow call to action such as "Follow {handle} for more 📲" (vary the wording).
    1-3 emojis total, no hashtags, no URLs, under 500 characters."""


def reference_examples(settings: Settings, limit: int = 12) -> str:
    """Real captions from the reference page (config/caption_examples.json, written by scripts/ingest_reference_posts.py)."""
    path = settings.root / "config" / "caption_examples.json"
    if not path.exists():
        return ""
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    lines = []
    for r in rows[:limit]:
        cap = str(r.get("caption", "")).strip().replace("\n\n", " / ").replace("\n", " / ")
        if cap:
            lines.append(f"- [{r.get('category', 'other')}] {cap[:300]}" + (f"  (card: {r['headline']})" if r.get("headline") else ""))
    if not lines:
        return ""
    return "\nREAL CAPTIONS FROM THE REFERENCE PAGE (match this voice and length; never copy them):\n" + "\n".join(lines) + "\n"


def build_system_prompt(settings: Settings) -> str:
    b = settings.brand
    style = (b.get("caption", {}) or {}).get("style", "dallas")
    caption_rules = DALLAS_CAPTION_RULES if style == "dallas" else DETAILED_CAPTION_RULES.replace("{handle}", str(b.get("handle")))
    examples = reference_examples(settings)
    return f"""You write social media posts for "{b.get('page_name')}" ({b.get('handle')}), a Fort Worth, Texas Facebook/Instagram page
built in the style of the big local-entertainment pages (Dallas Texas TV: "The home of DTX entertainment", 600K+ followers).
Tagline: {b.get('tagline')}

VOICE
{b.get('voice', '').strip()}

OUTPUT FIELDS
- skip / skip_reason: skip=true if the story is a bad fit for an upbeat local entertainment & news page: obituaries, graphic harm to
  children, sexual assault, suicide, pure national politics, press-release spam, a paywalled teaser with no facts, or (when scope is
  "local") not actually
  about Fort Worth / Tarrant County / the nearby suburbs. Otherwise skip=false and skip_reason="".
- category: one of {", ".join(CATEGORIES)}.
- headline: the one-line news headline printed on our post card under the page name, <= 110 characters, the way a news tweet
  reads: "New Texas bill filed would ban ICE agents from wearing masks/face coverings", "New Texas leaders say THC rules are a
  top priority for 2027". Sentence case, plain words, no emoji, no hashtags, no trailing period.
- caption: the Facebook caption.
{caption_rules}
- first_comment: exactly this shape:
    Source: <outlet name> <url>
    {{photo_credit}}
    DM us your videos & photos 📲
  (keep the literal placeholder {{photo_credit}}; we fill it in.) For events use "🎟️ Tickets: <url>" as the first line instead.
- hashtags: 5-8 tags mixing #FortWorth #FTW #DFW with topic tags. No spaces inside a tag.
- image_query: 2-5 words describing a concrete, generic, safe scene for a licensed stock photo (no identifiable people, no logos),
  e.g. "Fort Worth skyline night", "Texas highway rain", "concert crowd lights", "barbecue brisket plate", "police lights street night".
  Prefer Fort Worth landmarks when the story is about the city itself.
- location: "City, TX" best guess from the story, default "Fort Worth, TX".

{examples}SCOPE: "local" stories are Fort Worth / Tarrant County / Arlington. "dfw" and "texas" stories are the wider beat the Dallas
page also covers every day: Texas teams (Cowboys, Rangers, Mavericks, Stars, Texans, Astros, Spurs, Longhorns, Aggies, Texas
Tech, TCU, SMU), new Texas bills and the governor, H-E-B, Buc-ee's, Whataburger, gas prices, outages, statewide weather. Keep
them, and write them for a Fort Worth reader (say what it means here when that is natural; never pretend it happened here).
"national" stories are the few moments the whole country talks about (a game launch, a finale, a tour announcement, a jackpot,
the Super Bowl): write them straight and short, with a Fort Worth angle only when the source gives one.

WHAT THIS PAGE POSTS (copied from what the Dallas page does; keep this mix in mind when writing)
- "right now" moments: wrecks and closures on I-35W/I-30/820, storms, lightning, snow, flooding, fights at games, concerts
  ("Kid Cudi joins Kanye at AT&T"), fans taking over the city, funny street scenes ("how does this happen 😂")
- one-liner local news: rankings ("Fort Worth was ranked..."), openings ("Nine new stores are coming to..."), closings,
  big decisions (arenas, taxes), consumer alerts (outages, recalls, free sandbags), statewide bills everyone feels
- sports fan culture: Cowboys/Rangers (Arlington), TCU, Mavs, Stars; the fans and the moments more than the box score
- concerts & nightlife: who played last night, who showed up, Dickies Arena / Billy Bob's / Bass Hall
- weather drama and PSAs; seasonal & cultural beats: Stock Show, Juneteenth, State Fair, Halloween houses, holiday lights
- crime only when the police published it: WANTED bulletins, arrests, homicide investigations

KIND-SPECIFIC RULES
- culture: the title IS the caption (evergreen seasonal/cultural beat); do not add facts.
- nws_alert: hook starts with ⚠️ and names the alert + area; give the end time in Central time; include 1-2 safety lines from the official
  instruction; category weather; no jokes.
- nws_forecast: a "Good morning, Fort Worth" style post with today's high, conditions and tonight's low; category weather.
- event: say when (Tonight / Tomorrow / This Saturday + time) and where; end the facts with "Tickets in the comments 🎟️"; category events (or sports).
- event_roundup: hook "This weekend in Fort Worth 🎟️" then one "• day – event @ venue" line per event (max 6).
- reddit: credit "r/FortWorth" in the hook ("Trending on r/FortWorth 👀").
Never invent facts, names, numbers or quotes. If the source is thin, write less."""


def story_payload(story: Story, settings: Settings, now: datetime) -> dict:
    payload = {
        "kind": story.source_kind,
        "source": story.source,
        "title": story.title,
        "summary": story.summary,
        "url": story.url,
        "published_central": fmt_time(story.published, settings.tz) if story.published else None,
        "category_hint": story.category or story.category_hint,
        "scope": story.extra.get("scope", "local"),       # local | dfw | texas | national
        "now_central": now.astimezone(settings.tz).strftime("%A %Y-%m-%d %I:%M %p"),
    }
    extra = {k: v for k, v in story.extra.items() if k in ("severity", "event", "area", "ends", "instruction", "venue", "when",
                                                            "genre", "price_min", "ticket_url", "events", "high", "low", "short",
                                                            "pop", "wind", "score", "author")}
    if extra.get("ends"):
        try:
            extra["ends_central"] = fmt_time(dtparse.isoparse(extra["ends"]), settings.tz)
        except (ValueError, TypeError):
            pass
    payload["details"] = extra
    return payload


# --------------------------------------------------------------------------- claude
def claude_copy(story: Story, settings: Settings, now: datetime) -> PostCopy | None:
    if not settings.anthropic_api_key or settings.writer not in ("auto", "claude_api"):
        return None
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        log.warning("anthropic SDK not installed; using template writer")
        return None
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=2, timeout=90.0)
    payload = story_payload(story, settings, now)
    try:
        response = client.beta.messages.parse(
            model=settings.model,
            max_tokens=2048,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=[{"type": "text", "text": build_system_prompt(settings), "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": "Write the post for this story:\n\n" + json.dumps(payload, ensure_ascii=False, indent=2)}],
            output_format=PostCopy,
            output_config={"effort": settings.effort},
        )
    except anthropic.RateLimitError as exc:
        log.warning("claude rate limited (%s); using template writer", exc.message)
        return None
    except anthropic.APIStatusError as exc:
        log.warning("claude API error %s: %s; using template writer", exc.status_code, exc.message)
        return None
    except anthropic.APIConnectionError as exc:
        log.warning("claude connection error: %s; using template writer", exc)
        return None
    except Exception as exc:  # pydantic validation, unexpected shapes
        log.warning("claude writer failed: %s; using template writer", exc)
        return None
    if response.stop_reason == "refusal" or response.parsed_output is None:
        log.warning("claude declined to write this one (%s); using template writer", response.stop_reason)
        return None
    return response.parsed_output


# --------------------------------------------------------------------------- claude code (subscription, no API bill)
JSON_FIELDS = "skip (boolean), skip_reason (string), category (string), headline (string), caption (string), first_comment (string), hashtags (array of strings), image_query (string), location (string)"


def _extract_json(text: str) -> dict | None:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None


def claude_code_copy(story: Story, settings: Settings, now: datetime) -> PostCopy | None:
    """Write the caption with headless Claude Code (`claude -p`) authenticated by a Pro/Max subscription token.

    Needs the `claude` CLI on the runner and CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`. No pay-as-you-go API key.
    """
    import os
    import shutil
    import subprocess
    if settings.writer not in ("auto", "claude_code"):
        return None
    token = settings.claude_code_oauth_token or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    binary = shutil.which("claude")
    if not token or not binary:
        return None
    prompt = (build_system_prompt(settings) + "\n\nWrite the post for this story. Reply with ONLY one JSON object (no prose, no code fence) "
              f"with exactly these keys: {JSON_FIELDS}.\n\nSTORY:\n" + json.dumps(story_payload(story, settings, now), ensure_ascii=False, indent=2))
    env = {**os.environ, "CLAUDE_CODE_OAUTH_TOKEN": token}
    env.pop("ANTHROPIC_API_KEY", None)  # make sure the subscription token is what gets used
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as scratch:  # empty cwd: no repo files or CLAUDE.md get pulled into the context
            proc = subprocess.run([binary, "-p", prompt, "--output-format", "json", "--max-turns", "1"],
                                  capture_output=True, text=True, timeout=180, env=env, cwd=scratch)
    except (subprocess.TimeoutExpired, OSError) as exc:
        log.warning("claude code writer failed to run: %s", exc)
        return None
    if proc.returncode != 0:
        log.warning("claude code exited %s: %s", proc.returncode, (proc.stderr or proc.stdout)[-300:])
        return None
    outer = _extract_json(proc.stdout) or {}
    result = outer.get("result") if isinstance(outer, dict) and "result" in outer else proc.stdout
    data = _extract_json(result if isinstance(result, str) else json.dumps(result))
    if not data:
        log.warning("claude code returned no JSON; using template writer")
        return None
    try:
        return PostCopy(**{k: v for k, v in data.items() if k in PostCopy.model_fields})
    except Exception as exc:  # pydantic validation
        log.warning("claude code JSON did not validate (%s); using template writer", exc)
        return None


# --------------------------------------------------------------------------- template
SOMBER_WORDS = ("killed", "dies", "died", "dead", "fatal", "death", "shot", "shooting", "homicide", "murder", "drown", "stabbed")


def is_somber(story: Story) -> bool:
    text = story.text()
    return any(w in text for w in SOMBER_WORDS)


ROAD_RE = re.compile(r"\b(I-35W|I-35|I-30|I-20|I-820|Loop 820|SH 121|US 287|Chisholm Trail Parkway|Camp Bowie|Highway 377)\b", re.I)


def hook_for(story: Story, category: str) -> str:
    """First line of a template caption: short, local, Dallas-Texas-TV flavored. The title follows on the next line."""
    text = story.text()
    title = story.title.lower()
    if category == "traffic":
        m = ROAD_RE.search(story.title) or ROAD_RE.search(story.summary)
        return f"{m.group(1)} right now 🚨" if m else "Heads up, Fort Worth drivers 🚧"
    if category == "weather":
        return "Fort Worth weather check 🌤️"
    if category == "food":
        return "New spot alert, Fort Worth 🌮" if ("open" in text or "new" in text) else "Fort Worth foodies 👀"
    if category == "sports":
        if any(w in text for w in ("tcu", "horned frogs", "frogs")):
            return "Dub for the Frogs 🐸" if ("win" in title or "beat" in title) else "Frogs update 🐸"
        return "Fort Worth sports 🏆"
    if category == "crime":
        return "FWPD update 🚔"
    if category == "business":
        return "Big news for Fort Worth 🏗️"
    if category == "culture":
        return "Only in Fort Worth 🤠"
    if category == "community":
        return "Fort Worth, this one's for you 💜"
    if category == "breaking":
        return "🚨 BREAKING"
    return "Fort Worth 📍"


def guess_location(story: Story, settings: Settings) -> str:
    from .images.library import NOT_ARLINGTON_TX_RE
    # Arlington Heights is Fort Worth's (render 1034), and "Dallas-Fort Worth-Arlington" is the whole metro (render 1401)
    text = NOT_ARLINGTON_TX_RE.sub(" ", story.text())
    for place in PLACES:
        if place.lower() in text:
            return f"{place}, TX"
    return f"{settings.brand.get('city', 'Fort Worth')}, {settings.brand.get('state', 'TX')}"


def _join(first: str, second: str) -> str:
    """Two sentences, one space apart; no stray period after a title that already ends with ! or ?"""
    sep = " " if first.endswith(("!", "?", "…", ".", '."', "!\"", "?\"")) else ". "
    return f"{first}{sep}{second}"


# words a feed's ALL-CAPS title glues to its neighbour: Nov 25, the Fort Worth Business Press's "SANDRA BROWN’S NOVEL RAINWATERIN
# DEVELOPMENT AS NEW STAGEMUSICAL"
_GLUE_WORDS = {"in", "as", "of", "to", "at", "on", "for", "and", "the", "by", "with", "from", "into", "new", "stage", "show",
               "film", "book", "novel", "play", "musical", "city", "art", "arts", "home", "music"}


def _unglue(text: str, ref_words: set[str]) -> str:
    """'RAINWATERIN' -> 'RAINWATER IN', 'STAGEMUSICAL' -> 'STAGE MUSICAL': a long word the article never uses that splits into
    two words it does use (or common short words) lost a space."""
    out = []
    for w in text.split():
        core = re.sub(r"[^A-Za-z]", "", w)
        low = core.lower()
        if len(low) >= 7 and low not in ref_words and core.isupper():
            known = ref_words | _GLUE_WORDS
            split = next((k for k in range(2, len(low) - 1) if low[:k] in known and low[k:] in known), None)
            if split:
                at = w.find(core) + split
                w = f"{w[:at]} {w[at:]}"
        out.append(w)
    return " ".join(out)


def _name_runs(toks: list[str], reference: str, plain: set[str]) -> dict[int, str]:
    """Positions in an ALL-CAPS title covered by a multi-word name the article spells out ("Tarrant Area Food Bank"), with
    each word's casing from the article. Dec 3, render 473: word by word, "FOOD" went lower case because the release also
    says "mobile food distribution", and the card read "Tarrant Area food Bank"."""
    cores = [t.strip(",.;:!?\"'()").lower() for t in toks]
    runs = re.findall(r"[A-Z][A-Za-z&'’.-]*(?:\s+(?:of|the|and|&|for|at|de|la)?\s*[A-Z][A-Za-z&'’.-]*)+", reference or "")
    names: list[list[str]] = []
    for run in runs:
        parts = [p.rstrip(".'’-") for p in run.split()]
        for a in range(len(parts)):
            if parts[a].lower() in plain or not parts[a][:1].isupper():
                continue                              # "The Texas ...": a sentence's first word does not open a name
            for b in range(len(parts), a + 1, -1):
                if parts[b - 1][:1].isupper():
                    names.append(parts[a:b])
    forced: dict[int, str] = {}
    for name in sorted(names, key=len, reverse=True):
        low = [p.lower() for p in name]
        for i in range(len(cores) - len(low) + 1):
            if cores[i:i + len(low)] == low and not any(j in forced for j in range(i, i + len(low))):
                forced.update({i + k: name[k] for k in range(len(name))})
    return forced


def _tidy(sentence: str, reference: str = "") -> str:
    """An ALL-CAPS press-release title becomes a sentence: 'HILLWOOD EXPANDS ALLIANCETEXAS ... WITH TWO NEW BUILDINGS' ->
    'Hillwood expands AllianceTexas ... with two new buildings', with every name's casing taken from the article text
    (`reference`, usually the summary); without a reference, each word is capitalised as before."""
    text = collapse_ws(sentence).rstrip(" .")
    letters = [c for c in text if c.isalpha()]
    if len(letters) > 12 and sum(c.isupper() for c in letters) / len(letters) > 0.85:   # ALL-CAPS press-release title
        if reference:
            cased: dict[str, str] = {}
            for tok in re.findall(r"[A-Za-z][A-Za-z&'’.-]*", reference):
                tok = tok.rstrip(".'’-&")
                if tok and any(c.isupper() for c in tok) and tok.lower() not in cased:
                    cased[tok.lower()] = tok
            ref_words = {w.lower() for w in re.findall(r"[A-Za-z]+", reference)}
            plain = {w for w in re.findall(r"\b[a-z][a-z]+\b", reference)}     # "a new musical": "new" stays lower case mid-title
            toks = _unglue(text, ref_words).split()
            forced = _name_runs(toks, reference, plain)
            words = []
            for i, w in enumerate(toks):
                core = w.strip(",.;:!?\"'()")
                tail = w[len(core):] if core else ""
                poss = re.search(r"['’][sS]$", core)
                if i in forced and core:
                    words.append(w[:len(w) - len(w.lstrip(",.;:!?\"'()"))] + forced[i] + tail)
                elif poss and core[:poss.start()].lower() in cased:   # "BROWN’S" -> "Brown’s" (Nov 25: "Sandra brown’s novel")
                    words.append(cased[core[:poss.start()].lower()] + core[poss.start():].lower() + tail)
                elif core.lower() in cased and not (i > 0 and core.lower() in plain):
                    words.append(cased[core.lower()] + tail)
                elif i == 0:
                    words.append(core.capitalize() + tail)
                else:
                    words.append(core.lower() + tail)
            text = " ".join(words)
        else:
            text = " ".join(w if (len(w) <= 3 and w.isupper() and w not in ("NEW", "AND", "THE", "FOR")) else w.capitalize() for w in text.split())
    return text


_CHARGE_QUALIFIERS = {"deadly weapon": "with a deadly weapon", "a deadly weapon": "with a deadly weapon", "family violence": "involving family violence",
                      "serious bodily injury": "causing serious bodily injury", "bodily injury": "causing bodily injury",
                      "public servant": "against a public servant", "elderly": "against an elderly person", "child": "against a child",
                      "habitual": "(habitual offender)", "repeat offender": "(repeat offender)"}


# Dec 9, render 695: FWPD's most-wanted charge "Sexual Abuse of a Child, Under 14" was drafted "wanted for sexual abuse of a
# child and under 14", on the card and in the caption: the victim's age after the comma qualifies the charge before it, it is
# never a second charge ("Under 14", "Child Under 17", "Victim Younger Than 14", "Under the Age of 14")
_AGE_QUALIFIER_RE = re.compile(r"^(?:(?:an?\s+)?(child|children|victim|minor|juvenile)\s+)?(?:under|younger than|less than)\s+"
                               r"(?:the\s+)?(?:age\s+(?:of\s+)?)?(\d{1,2})(?:\s+years?(?:\s+of\s+age|\s+old)?)?$")


def charge_phrase(charge: str) -> str:
    """'Aggravated Robbery' -> 'for aggravated robbery'; 'Failure to Comply, Sex Offender' (the registration offence, as the
    agencies abbreviate it) -> 'on a sex offender failure-to-comply charge'; a comma list of charges -> 'for aggravated assault and parole violation'."""
    c = collapse_ws(charge or "").strip(" .").lower()
    c = re.sub(r"\bw/\s*(?:a\s+)?deadly weapon\b", ", deadly weapon", c)    # "Agg Assault W/Deadly Weapon" is the same qualifier
    c = re.sub(r"\bw/\s*", "with ", c)
    if "sex offender" in c and "comply" in c:
        return "on a sex offender failure-to-comply charge"
    parts = [x.strip() for x in c.split(",") if x.strip()]
    merged: list[str] = []
    for part in parts:                                        # "Aggravated Assault, Deadly Weapon" is one charge with its qualifier
        age = _AGE_QUALIFIER_RE.match(part)
        if age and merged:                                    # "Sexual Abuse of a Child, Under 14": the child's age, not a charge
            who = {"children": "child", None: "child"}.get(age.group(1), age.group(1))
            named = re.search(r"\b(?:child|children|minor|minors|juvenile|victim)\b", merged[-1])
            merged[-1] = f"{merged[-1]} under {age.group(2)}" if named else f"{merged[-1]} of a {who} under {age.group(2)}"
            continue
        q = _CHARGE_QUALIFIERS.get(re.sub(r"^(?:w/|with|w)\s*", "", part).strip())
        if q and merged:
            merged[-1] = f"{merged[-1]} {q}"
        else:
            merged.append(part)
    parts = merged
    if len(parts) == 1:
        return f"for {parts[0]}"
    if len(parts) > 1:                                        # "Aggravated Assault, Parole Violation": two charges
        return "for " + ", ".join(parts[:-1]) + f" and {parts[-1]}"
    return f"for {c}" if c else "on a warrant"


BOILERPLATE = ("newsletter", "subscribe", "sign up", "inbox", "click here", "read more", "stay informed", "follow us", "check back",
               "enjoy reading the news again", "welcome to the", "pick something out of this list", "this article", "photo by", "courtesy of",
               "biweekly", "weekly column", "in this week", "scroll down", "latest updates from the", "weather impact team",
               "editor's note", "read on for", "hottest headlines", "top stories", "weekly series", "is sponsored by",
               "sponsored", "advertis", "click to", "watch the video", "see the full", "continue reading", "appeared first on",
               "the post ", "related:", "more:", "also read", "photograph by", "photo by", "has more.", "has more on", "joins nbc",
               "joins fox", "to break down", "is a senior writer", "is a staff writer", "is a reporter", "is a freelance", "contact him",
               "contact her", "contributed to this report", "in the video", "player above", "video above", "watch above", "download the",
               "our app", "tap here", "this story will be updated", "check back for updates",
               "help us pursue the truth", "every gift makes a difference", "officials accountable is just beginning",
               "the election is over, but the work", "your donation", "donate today", "become a member",
               "accommodations are available", "accessibility requirements", "accessibility accommodations", "request accommodations",
               # Dec 2, render 466: the Texas Tribune's partner line "Austin Current is a nonprofit local news organization supported
               # by The Texas Tribune, reporting on Austin government, education and community." opened a caption's second sentence
               "nonprofit local news organization", "news organization supported by", "is a nonprofit newsroom",
               # Dec 7, render 618: WFAA's copy of a Dallas Business Journal story kept "Read the original article and more business
               # content here." in its caption (the line before it, "This article was originally published in ...", was dropped)
               "read the original article", "originally published in", "originally appeared in", "more business content",
               # Dec 11, render 754: CBS News Texas's lead ended "We'll update as more information becomes available. © 2026 CBS
               # Broadcasting Inc. All Rights Reserved." and both went into the caption: the outlet's promise and its copyright
               "we'll update", "we will update", "all rights reserved", "broadcasting inc", "©",
               # Dec 14, render 872: the Fort Worth Report's "Why Tarrant County could have clout in the new Democrat-led Texas
               # House" drafted with "News decisions are made independently of our board members and financial supporters." as its
               # caption's second sentence: the outlet's sponsorship disclosure (after "Editor's note: ... is sponsored by Kelly
               # Hart."), which on our page reads as our own board and supporters
               "news decisions are made independently", "independently of our board", "our editorial independence",
               "editorial independence policy", "financial supporter of the fort worth report",
               "financial supporters of the fort worth report",
               # Dec 16, render 925: Billboard's artist box, "Explore Riley Green See latest videos, charts and news", went
               # into the Riley Green caption as a sentence of the story
               "latest videos, charts and news",
               # Dec 27, render 1347: the Fort Worth Report's 52 Faces of Community note ends "At the end of the year, these
               # rarely recognized heroes will gather for a luncheon.": its first two sentences went ("weekly series", "is
               # sponsored by") and the third closed the caption of a parent's profile
               "rarely recognized heroes", "52 faces of community is")


def is_boilerplate(text: str) -> bool:
    """A sentence that is the outlet talking about itself or its page, not the story. Dec 6, render 597: the Fort Worth
    Report's "Editor’s note: Made in Tarrant is an occasional Q&A series on small businesses started in Tarrant County." went
    into a caption: the list says "editor's note" with a straight apostrophe and the outlet typed a curly one."""
    low = (text or "").lower().replace("\u2019", "'").replace("\u2018", "'")
    return (any(w in low for w in BOILERPLATE) or bool(_LEARN_MORE_CTA_RE.search(low)) or bool(_NEWSROOM_AT_WORK_RE.search(low))
            or bool(_MENU_RUN_RE.search(low)) or bool(_BYLINE_SENTENCE_RE.match(text or ""))
            or bool(_MORE_TO_COME_RE.search((text or "").strip()))
            or bool(_COVERAGE_NOTE_RE.search(low)) or bool(_SPONSOR_LINE_RE.search(low)))


# Dec 23, render 1195: the Fort Worth Report's "Amid property appraisal freeze, Tarrant County seeks guidance from Texas
# Legislature" came with its series note unlabeled (no "Editor's note:" ahead of it, as render 1134's had), and the caption
# opened "As Tarrant County lawmakers prepare to kick off the Texas legislative session Jan. 12, Fort Worth Report journalists
# are breaking down the topics and bills that could impact Tarrant County. The Fort Worth Report's Texas legislative coverage
# is supported by Kelly Hart.": the newsroom telling what its journalists are doing, and its sponsor, which on our page reads
# as our own underwriting. Only a sentence that names the outlet's (or "our") journalists, reporters or newsroom at that work,
# or the outlet's coverage and who pays for it: a city's "staff are examining the data", a bill "supported by Democrats" and
# "Medicaid coverage is funded by the state" are the news
_COVERAGE_NOTE_RE = re.compile(
    r"\b(?:(?:the\s+)?(?:fort worth|arlington)\s+report|(?:the\s+)?texas\s+tribune|kera(?:\s+news)?|(?:the\s+)?star-telegram|"
    r"our)(?:'s)?\s+(?:journalists|reporters|newsroom|reporting team|news team|staff writers|writers|editors)\s+"
    r"(?:are|is|will be|have been|has been|will)\s+(?:breaking down|examining|exploring|covering|tracking|looking (?:at|into)|"
    r"digging into|explaining|answering|following|reporting on|highlighting|profiling|unpacking|diving into|taking a (?:closer )?look)\b")
_SPONSOR_LINE_RE = re.compile(
    r"^\W*(?:(?:the\s+)?(?:fort worth report|arlington report|texas tribune|kera(?:\s+news)?|star-telegram)'s\s+[^.!?]{0,60}?\b"
    r"(?:coverage|reporting|journalism|series|desk|newsletter)(?:\s+(?:of|on|about)\s+[^.!?]{1,40}?)?"
    r"|this\s+(?:story|coverage|reporting|series|article))\s+"
    r"(?:is|are|was)\s+(?:(?:generously|partially|partly)\s+)?(?:supported|funded|underwritten|made possible)\s+(?:in part\s+)?by\b")


# Dec 20, render 1063: CBS News Texas's dek "Investigators have promised to share more information." opened the Arlington crash
# caption ahead of its lead ("Arlington Police are investigating a deadly single-car crash that unfolded early Sunday morning."):
# a sentence that only says more information is to come, or is not there yet, tells nothing ("Further details were not
# immediately available.", "Arlington Police have promised to share an update as more details become available."). A sentence
# that says what is still missing ("Police have not released the names of the three people killed.") or brings something with
# the promise ("... at a meeting Tuesday") stays
_MORE_TO_COME_RE = re.compile(
    r"^[^.!?]{0,60}?\b(?:(?:have|has|had)\s+)?"
    r"(?:promised|pledged|vowed|planned|plans?|expects?|expected|said (?:they|it|he|she) (?:will|would)|will|would)\s+"
    r"(?:to\s+)?(?:share|release|provide|give|post|offer)\s+"
    r"(?:(?:more|further|additional|new)\s+(?:information|details|info)|an?\s+updates?)"
    r"(?:\s+(?:as|when|once)\s+(?:more\s+|further\s+|new\s+)?(?:details|information|it|they)\s+(?:become|becomes|is|are)\s+available"
    r"|\s+(?:soon|as soon as possible|in the coming (?:hours|days)|later(?:\s+(?:today|tonight|this (?:morning|afternoon|evening|week)))?))?"
    r"\s*[.!?]?\s*$|"
    r"^(?:further|more|additional|other|no (?:further|more|additional|other))\s+(?:details|information|info)\s+"
    r"(?:(?:were|was|are|is|have been|has been)\s+(?:not\s+)?(?:immediately\s+|yet\s+)?(?:available|released)"
    r"|(?:will|would|are expected to|is expected to)\s+be\s+(?:released|shared|provided|available))"
    r"(?:\s+(?:soon|later|at this time|at that time|yet))?\s*[.!?]?\s*$", re.I)


# Dec 13, render 829: NBC 5's "Six DFW teams headed to high school football state championships this week in Arlington" kept
# the page's playoff menu, "2026 Playoffs Schedules and Results 6A | 5A | 4A | 3A | 2A | 1A.", as the caption's second
# sentence. Words split by pipes are the page's menu or a list of links, never a sentence of the story. One pipe can be a
# photo credit's "(Name | Outlet)", which the byline rules handle; two within a few words are a menu
_MENU_RUN_RE = re.compile(r"\|[^|.!?]{1,40}\|")
# Dec 18, render 1003: the City of Arlington's "A Year to Remember: Five Stories That Defined Arlington in 2026" drafted with
# "By Cynthia Lemus, Office of Communication." as its caption's first sentence: a sentence that is only a byline (a name, or
# two joined by "and", and the writer's office or outlet in title case) is the page's credit line, never the story. "By
# Christmas Day, crews expect to finish the work." and "By Friday, the road reopens." go on to say something and stay
_BYLINE_SENTENCE_RE = re.compile(r"^\s*By\s+[A-Z][\w.'’-]+(?:\s+[A-Z][\w.'’-]+){1,3}"
                                 r"(?:\s+(?:and|&)\s+[A-Z][\w.'’-]+(?:\s+[A-Z][\w.'’-]+){1,3})?"
                                 r"(?:\s*,\s*(?:[A-Z][\w.'’&-]*|of|and|the|for|&)(?:\s+(?:[A-Z][\w.'’&-]*|of|and|the|for|&)){0,6})?\s*\.?\s*$")


# Dec 9, render 685: FOX 4's "FOX 4 is working to gather more details." closed the American Airlines caption: the newsroom's
# own reporting, never the story. Investigators "working to gather more details" are the story, and so is a spokesman's
# quoted "We are working to restore power": only a sentence the outlet opens with its own name
_NEWSROOM_AT_WORK_RE = re.compile(
    r"^\s*(?:fox ?4(?: news)?|nbc ?5|nbc dfw|wfaa|kera(?: news)?|cbs news texas|cbs texas|kdfw|kxas|ktvt|"
    r"(?:the )?(?:fort worth )?star-telegram|(?:the )?fort worth report)\b"
    r"[^.!?]{0,40}?\b(?:is|are|has|have|has been|have been)\s+(?:working|trying|attempting|reaching out|reached out|"
    r"asking|waiting)\b")


# Dec 6, render 603: WFAA's "Conference officials are working with both universities and local authorities to learn more." was
# cut from the UNT-UTSA postgame incident caption as a call to action, leaving one sentence. "Learn more" is the outlet's only
# when it speaks to the reader ("Learn more about ... in this sponsored article", "To learn more, visit", "learn more at");
# investigators and officials who work "to learn more" or release details "as they learn more" are the story
_LEARN_MORE_CTA_RE = re.compile(
    r"^\W*(?:to |you can |want to )?learn more\b|"
    r"\blearn more\s*(?::|at\b|here\b|online\b|by (?:visiting|clicking|calling|going)\b|on (?:our|the|their|its) (?:web)?(?:site|page)\b|via\b)|"
    r"\b(?:click|tap|visit|go to|head to|check out|you can|want to|would like to|wish to)\b[^.]{0,60}?\blearn more\b", re.I)


# Dec 2, render 468: WFAA's YouTube "Wienerschnitzel plans new Fort Worth location" came with the description ", adding to its
# 40 other Texas locations." (its opening clause was cut), and the link post's caption carried the fragment: a sentence that
# opens with punctuation or a lowercase word is the tail of one we do not have
_FRAGMENT_START_RE = re.compile(r"^(?:[,;:.)\]…–—-]|[a-z])")
# a lowercase opening word that is not a brand written that way ("iPhone", "eBay")
_MID_SENTENCE_RE = re.compile(r"^[a-z](?![a-z]*[A-Z])")

# Dec 26, render 1325: WFAA's only sentence on the DoorDash stabbing read "Police say the the victim asked the suspect for proof
# to pick up a DoorDash order, ..." (the station's slip), and the caption would have carried it. A short function word typed
# twice is one word; "had had", "that that" and "is is" can be English ("what it is is a scam") and stay, and so does a pair whose
# second word is a name's capitals ("at AT&T Stadium") or a run of three or more (a list's or a quote's)
_DOUBLED_WORD_RE = re.compile(r"\b(the|a|an|of|and|to|for|with|from|at)((?:\s+\1\b)+)(?![&'’.-])", re.I)


def _undouble(m: re.Match) -> str:
    """'the the' -> 'the', 'The the' -> 'The'; 'at AT&T' and 'and and and' are left as they are."""
    run = m.group(2).split()
    return m.group(1) if len(run) == 1 and run[0].islower() else m.group(0)

# Dec 11, render 771: WFAA's YouTube description "The list, found in a Bedford home, included both Republican and Democratic
# parties, and the Department of Justice said in a press release." went into the caption as it was: the attribution that
# closes a sentence never takes "and" ("..., the Department of Justice said in a press release.")
_SAYER = (r"(?:(?:the\s+)?[A-Z][\w.'’&-]*(?:\s+(?:(?:of|the|and|&|for)\s+)?[A-Z][\w.'’&-]*){0,6}"
          r"(?:\s+(?:police|officials|authorities|investigators|prosecutors|deputies|officers|firefighters|troopers|spokesperson))?|"
          r"police|officials|authorities|investigators|prosecutors|deputies|firefighters|troopers)")
_SAID_WHEN = (r"(?:\s+(?:in\s+an?\s+(?:(?:press|news)\s+release|(?:written\s+)?statement)|on\s+[A-Z][\w-]*(?:\s+[A-Z][\w-]*)?|"
              r"(?i:monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tonight|yesterday)))*")
_DANGLING_SAID_RE = re.compile(rf",\s+and\s+(?:{_SAYER})\s+(?:said|says|reported|announced|confirmed){_SAID_WHEN}\s*[.!]?\s*$")


def _mend_attribution(sentence: str) -> str:
    """'..., and the Department of Justice said in a press release.' -> '..., the Department of Justice said in a press
    release.'; 'Police said in a statement that more arrests could follow' and '..., and Mayor Parker said she was pleased'
    say something after 'said' and stay (render 771)."""
    m = _DANGLING_SAID_RE.search(sentence or "")
    return sentence[:m.start()] + re.sub(r"^,\s+and\s+", ", ", m.group(0)) if m else sentence


def _first_sentence(text: str, limit: int = 170) -> str:
    text = collapse_ws(text)
    parts = _split_sentences(text)                                # abbreviation-aware: "Primrose School of N.E. Fort Worth" is one sentence
    first = _mend_attribution((parts[0] if parts else text).strip())
    if is_boilerplate(first) or len(first) < 25 or looks_like_photo_caption(first):
        return ""
    if _FRAGMENT_START_RE.match(first) and not re.match(r"^i[A-Z]", first):     # "iPhone" opens a real sentence
        return ""
    return first if len(first) <= limit else ""


_ABBREVIATIONS = {"rep", "sen", "gov", "lt", "jr", "sr", "mr", "mrs", "ms", "dr", "st", "ave", "blvd", "rd", "hwy", "no", "vs", "inc", "co",
                  "corp", "ltd", "mt", "ft", "capt", "sgt", "det", "cmdr", "col", "gen", "pvt", "u.s", "a.m", "p.m", "jan", "feb", "mar",
                  "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "e.g", "i.e", "etc", "tx", "dept",
                  "ste", "fwy", "pkwy", "ln", "dr"}   # Nov 24: "Tanger Outlets Fort Worth, 15853 N Fwy., Ste. 1140" split at "Ste."


# Dec 10, render 715: FOX 4's "Two men died after a shooting inside a Dallas sports bar at 1:38 a.m. The suspect has not been
# caught. DALLAS - ... Dallas police responded to La Onda Sports Bar at 4200 Harry Hines Blvd. at 1:38 a.m. Dallas Fire-Rescue
# arrived and found one man dead at the scene." never split after "a.m.": the sentence that found the first man went out glued
# to the dek's repeat, and the caption's "Crews took a second man to the hospital" had no first man. A clock time ends its
# sentence when a new one starts after it: a capitalized word that is not the time's own day, date, zone or holiday ("7 p.m.
# Friday", "1 p.m. CT", "10 a.m. Christmas Eve"), after a clause that stands on its own ("Around 1:30 a.m. Fort Worth police
# responded" and "Tuesday at 2 a.m. Arlington police ..." open on the time and are one sentence)
_CLOCK_END_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\s*[ap]\.m$", re.I)
_CLOCK_CONTINUES = frozenset("""monday tuesday wednesday thursday friday saturday sunday mon tue tues wed thu thur thurs fri sat
    sun january february march april may june july august september october november december jan feb mar apr jun jul aug sep
    sept oct nov dec ct cst cdt et est edt pt pst pdt mt mst mdt utc gmt central eastern pacific mountain local standard
    daylight thanksgiving christmas new easter halloween memorial labor independence veterans juneteenth election black cyber
    mother's father's valentine's""".split())
_CLOCK_OPENERS = frozenset("""at around about approximately shortly just early late on by before after until till since between
    from starting beginning near nearly roughly overnight sometime then monday tuesday wednesday thursday friday saturday sunday
    today tonight yesterday""".split())


def _clock_ends_sentence(before: str, after: str) -> bool:
    """'... at 1:38 a.m.' + ' The suspect has not been caught.' is two sentences; '... at 7 p.m.' + ' Friday at Dickies Arena.'
    and 'Around 1:30 a.m.' + ' Fort Worth police responded ...' are one."""
    if not _CLOCK_END_RE.search(before):
        return False
    nxt = re.match(r"\s+[\"“(]?([A-Z][\w'’]*)", after)
    if not nxt or nxt.group(1).lower() in _CLOCK_CONTINUES:
        return False
    words = before.split()
    return len(words) >= 4 and words[0].lower().strip("\"“(,") not in _CLOCK_OPENERS


def _split_sentences(text: str) -> list[str]:
    """Sentence split that survives 'Rep. Eddie Morales Jr.', 'Lt. Gov.-elect', 'U.S.' and quotes after the period."""
    out, start = [], 0
    # a bullet after a period starts the page's next item (Nov 29, render 368: MLB.com's "... according to a report from The
    # Athletic. • MLB Shop: Cyber Monday Starts Now ...")
    for m in re.finditer(r"[.!?][\"”’)]*(?=\s+[A-Z0-9\"“(•])", text):
        before = text[start:m.start()]
        last = re.findall(r"[A-Za-z.]+$", before)
        tok = (last[0] if last else "").lower().strip(".")
        word = re.findall(r"[\w.'’-]+$", before)
        # a word with digits in it is never an initial: Nov 30, render 396, CBS News Texas's "... a high in the low 70s. Monday
        # will start off chilly ..." read "s." as an initial, and the forecast's teaser about Tuesday opened the caption
        numeric = bool(word) and any(c.isdigit() for c in word[0]) and "." not in word[0].strip(".")
        if not numeric and ((len(tok) == 1 and tok.isalpha()) or tok in _ABBREVIATIONS or "." in tok):   # "I.M." Pei, "U.S.", "a.m."
            if not _clock_ends_sentence(before, text[m.end():]):
                continue
        out.append(text[start:m.end()].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


# "Here's what their plans could mean for taxpayers.": a teaser for the article, not a sentence of news (Nov 23, Texas Tribune)
_TEASER_RE = re.compile(r"\s*(?:here[’']s|here is|here are|this is|find out|learn|read on|keep reading|see)\s+(?:what|how|why|who|where|when|the|a)\b", re.I)
# Dec 21, render 1123: the Fort Worth Report's dek "SGS Supper Club purchased the historic Fort Worth Stockyards venue in
# December 2025. Filings indicate what the investment company envisions." promised what the filings show and never said it;
# the lede that does ("Taylor Sheridan’s investment company is planning $5 million in renovations ... according to
# preliminary project filings.") then went as its repeat, and the caption told the purchase twice and never the plan. A
# sentence whose whole news is that something shows what, how or why is a teaser: the sentence that says it carries the caption
_PROMISE_RE = re.compile(r"[A-Z][\w'’-]*(?: [\w'’-]+){0,3} (?:indicate[sd]?|show(?:s|ed)?|reveal(?:s|ed)?|detail(?:s|ed)?|"
                         r"outline[sd]?|explain(?:s|ed)?|hint(?:s|ed)? at|shed(?:s)? light on) (?:what|how|why|where|who|whom|which)\b"
                         r"[^,;:\"“”()]{0,80}\.$")
# "Watch Titans rookie Carnell Tate score ...", "Check out the play here": a sentence that points at a clip
# Dec 15, render 910: NBC 5's "Hear from coaches and friends honoring his kindness, focus, and work ethic." opened the caption
# of a photo card: the coaches and friends speak in the station's video, which the card does not carry
_CLIP_LEAD_RE = re.compile(r"\s*(?:watch|check out|see|listen to|take a look at|hear from)\b(?! (?:out|for)\b)", re.I)
# "That involves the West Fork and Parker County public utility agencies." after a sentence that was dropped for length
# (Nov 22, Fort Worth Report's water story): a demonstrative opener needs the sentence right before it
_DEMONSTRATIVE_RE = re.compile(r"^(?:That|This|These|Those|Such)\s+(?:is|are|was|were|involves?|included?|includes|means?|meant|"
                               r"comes?|came|would|will|could|can|has|have|had|led|leads?|follows?|marks?|marked|makes?|made)\b")
# Dec 14, render 870: the Fort Worth Report's "Plans advance for large store on H-E-B-owned land in far north Fort Worth" lost
# "The tract, owned by San Antonio-based H-E-B Grocery Co. LP, is divided into two lots." as a repeat of the dek's "San
# Antonio-based H-E-B Grocery Co. LP", and the caption kept the next sentence, "The first is about 21.2 acres with 926,327
# square feet, ...": the first of what went with the sentence that named the two lots. A sentence that opens on an ordinal
# standing for something named before it ("The first is", "The second adjacent lot", "The other will", "The latter, ...")
# needs the sentence right before it, like a demonstrative. "The first" and "the last" stand alone only before a verb, a
# comma or "one" ("The first phase opens in 2027" names its own), and "the former" only so ("the former mayor" is no
# back-reference); "The third-largest district" is a rank, not a back-reference.
_ORDINAL_REF_RE = re.compile(
    r"^The\s+(?:(?:first|last|former)(?=\s*(?:,|(?:ones?|is|was|are|were|has|had|have|will|would|can|could|includes?|"
    r"included|measures?|measured|spans?|spanned|covers?|covered|sits?|sat|holds?|held|went|goes|became|becomes)\b))|"
    r"(?:second|third|fourth|fifth|other|latter|remaining)\b(?!-))", re.I)
# Dec 11, render 774: the Fort Worth Report's "Federal air quality standards could loosen for North Texas despite no
# improvement" lost "State regulators requesting the Environmental Protection Agency to reconsider the region's air quality
# classifications could potentially relieve ..." for its length (222 characters) and kept the next sentence, "The request
# comes after regional planners saw no year-to-year improvement in North Texas' smog levels.": what "the request" was went
# with the sentence that made it. A sentence that opens on "The <act>" (a request, a vote, a proposal: never "The state" or
# "The city", which need no one) points back at the sentence that named the act ("requesting", "voted", "a proposal"). The
# sentence that names it may run 40 characters long to stay; when it went all the same and nothing we keep, nor the
# headline, names the act, the sentence that points back at it goes too
_ACT_FORMS = {
    "request": r"request(?:s|ed|ing)?", "proposal": r"propos(?:al|als|e|ed|es|ing)", "plan": r"plan(?:s|ned|ning)?",
    "decision": r"deci(?:sion|sions|de|ded|des|ding)", "vote": r"vot(?:e|es|ed|ing)", "move": r"mov(?:e|es|ed|ing)",
    "approval": r"approv(?:al|als|e|ed|es|ing)", "announcement": r"announc(?:ement|ements|e|ed|es|ing)",
    "ruling": r"rul(?:ing|ings|ed)", "agreement": r"agree(?:ment|ments|d|s|ing)?", "change": r"chang(?:e|es|ed|ing)",
    "closure": r"clos(?:ure|ures|e|ed|es|ing)", "expansion": r"expan(?:sion|sions|d|ded|ds|ding)",
    "purchase": r"purchas(?:e|es|ed|ing)", "investment": r"invest(?:ment|ments|s|ed|ing)?",
    "settlement": r"settl(?:ement|ements|e|ed|es|ing)", "recommendation": r"recommend(?:ation|ations|s|ed|ing)?",
    "appointment": r"appoint(?:ment|ments|s|ed|ing)?", "resignation": r"resign(?:ation|ations|s|ed|ing)?",
    "nomination": r"nominat(?:ion|ions|e|ed|es|ing)", "petition": r"petition(?:s|ed|ing)?",
    "application": r"appl(?:ication|ications|y|ied|ies|ying)", "donation": r"donat(?:ion|ions|e|ed|es|ing)",
    "delay": r"delay(?:s|ed|ing)?", "cancellation": r"cancel(?:lation|lations|s|ed|led|ing|ling)?",
    "increase": r"increas(?:e|es|ed|ing)", "extension": r"exten(?:sion|sions|d|ds|ded|ding)",
    "ban": r"ban(?:s|ned|ning)?", "lawsuit": r"(?:lawsuits?|sue|sues|sued|suing)", "arrest": r"arrest(?:s|ed|ing)?",
    "investigation": r"investigat(?:ion|ions|e|es|ed|ing)", "offer": r"offer(?:s|ed|ing)?", "award": r"award(?:s|ed|ing)?",
}
_ACT_OPENER_RE = re.compile(r"^The ([a-z]+)\b")
# Dec 30, render 1458: CBS News Texas's "Family files wrongful death lawsuit against city of Rowlett, ..." lost its lede ("The
# family of an 18-year-old who drowned in Lake Ray Hubbard earlier this year is filing a wrongful death lawsuit against ...",
# 237 characters) for its length and opened on "The announcement is being made at a planned news conference on Wednesday
# ...": what was announced went with the sentence before it, whose verb was "is filing", never "announce". An announcement
# is whatever the sentence right before it said: at the head of a caption, it points back at that sentence whatever its verb
_WHOLE_SENTENCE_ACTS = {"announcement"}


def _act_forms(part: str) -> re.Pattern | None:
    """The forms of the act a sentence opens on ("The request comes after ..." -> request, requested, requesting), or None."""
    m = _ACT_OPENER_RE.match(part or "")
    if not m:
        return None
    noun = m.group(1)
    key = noun if noun in _ACT_FORMS else noun[:-1] if noun.endswith("s") and noun[:-1] in _ACT_FORMS else None
    return re.compile(rf"\b{_ACT_FORMS[key]}\b", re.I) if key else None


def _names_dropped_act(part: str, dropped: list[str], kept: list[str], title: str = "") -> bool:
    """"The request comes after ..." right after a dropped "State regulators requesting the EPA to reconsider ...": the act
    was named only in the sentences that went, and no kept sentence or the headline says it."""
    forms = _act_forms(part)
    if not forms or not dropped or forms.search(" ".join(kept)) or forms.search(title or ""):
        return False
    noun = _ACT_OPENER_RE.match(part).group(1)
    if not kept and (noun in _WHOLE_SENTENCE_ACTS or noun[:-1] in _WHOLE_SENTENCE_ACTS):
        return True                           # "The announcement is being made ..." with the filing it announces gone (render 1458)
    return bool(forms.search(" ".join(dropped)))


# Dec 11, render 778: the Fort Worth Report's "Arlington ISD renewed a district of innovation plan" lost its lede ("... but
# without an exemption to a state law requiring it to file a waiver to increase some class sizes ...") for its length and kept
# "That item, and another dealing with teacher planning periods, were dropped from AISD's plan ...": which item went with the
# sentence before it. "That <thing>" right after a sentence that went points into it, unless a kept sentence or the headline
# names the thing; "This year", "That night", "Those who" point at no sentence
_DEMONSTRATIVE_THING_RE = re.compile(r"^(?:That|This|These|Those) ([a-z]+)\b")
_NOT_A_THING = {"year", "years", "week", "weeks", "weekend", "weekends", "month", "months", "day", "days", "night", "nights",
                "morning", "mornings", "afternoon", "evening", "evenings", "summer", "fall", "autumn", "winter", "spring",
                "season", "seasons", "semester", "time", "times", "past", "same", "who", "whom", "holiday", "holidays",
                "quarter", "decade", "century", "term", "session", "afternoons", "one", "ones"}


def _points_into_dropped(part: str, kept: list[str], title: str = "") -> bool:
    """"That item, and another ..., were dropped" right after a sentence that went: the item was named there and nowhere we keep."""
    m = _DEMONSTRATIVE_THING_RE.match(part or "")
    if not m or m.group(1) in _NOT_A_THING or _DEMONSTRATIVE_RE.match(part):
        return False
    noun = m.group(1)
    stem = noun[:-1] if noun.endswith("s") and len(noun) > 4 else noun
    named = re.compile(rf"\b{re.escape(stem)}", re.I)
    return not (named.search(" ".join(kept)) or named.search(title or ""))


# Dec 14, render 874: the Fort Worth Report's "Unplanned air pollution events in the state decreased by half. How did North
# Texas fare?" lost "A report from the Environment Texas Research & Policy Center shared Dec. 8 showed ..." for its length (232
# characters) and kept "Advocates with the group attribute the decline to increased state enforcement for air quality
# violators.": which group went with the sentence before it. "The group" (the organization, the nonprofit, the coalition)
# points back at the sentence that named it, as "The request" does: that sentence may run 40 characters long to stay, and
# when it went all the same and nothing we keep, nor the headline, names a group, the sentence that points back goes too
_GROUP_REF_RE = re.compile(r"\b(?:the|that) (?:(?:advocacy|nonprofit|environmental|research|watchdog|activist|civic|community|"
                           r"policy) )?(group|organization|nonprofit|coalition|association|foundation|institute|"
                           r"think tank|watchdog)s?\b", re.I)
_ORG_NAME_RE = re.compile(r"(?:\b[A-Z][\w&'’.-]*\s+(?:&\s+)?){1,6}(?:Center|Centre|Institute|Foundation|Association|Coalition|"
                          r"Council|Society|Alliance|Fund|Project|Network|Group|League|Federation|Partnership|Collaborative|"
                          r"Initiative|Committee|Commission|Organization|Union|Club)\b")
# Dec 20, render 1070: the Fort Worth Report's "Fort Worth zeros in on location for new animal control center" lost "On Dec. 8,
# members of the city council’s Community Development Committee identified a potential site at 6797 Brentwood Stair Road." as
# a repeat of the dek's "A site on Brentwood Stair Road ..." and kept "..., Assistant City Manager Dana Burghdoff told the
# committee.": which committee went with the sentence before it. "The committee" (the commission, the panel, the task force)
# points back at the sentence that named it as "the group" does, and another kind of body the caption names (the Silcox
# center) is not it
_BODY_REF_RE = re.compile(r"\b(?:the|that) (sub-?committee|committee|commission|panel|task force)s?\b", re.I)


def _names_dropped_body(part: str, dropped: list[str], kept: list[str], title: str = "") -> bool:
    """"..., Assistant City Manager Dana Burghdoff told the committee." right after a dropped "On Dec. 8, members of the city
    council’s Community Development Committee identified ...": the committee was named only in the sentences that went, and no
    kept sentence, the headline or the sentence itself names one (render 1070)."""
    m = _BODY_REF_RE.search(part or "")
    if not m or not dropped:
        return False
    noun = re.compile(rf"\b{re.escape(m.group(1))}s?\b", re.I)
    if len(noun.findall(part)) > 1 or noun.search(f"{' '.join(kept)} {title or ''}"):
        return False
    return bool(noun.search(" ".join(dropped)))


def _names_dropped_group(part: str, dropped: list[str], kept: list[str], title: str = "") -> bool:
    """"Advocates with the group attribute ..." right after a dropped "A report from the Environment Texas Research & Policy
    Center ...": the group was named only in the sentences that went, and no kept sentence or the headline names one. A
    committee, a commission, a panel or a task force named only in what went counts the same way (render 1070)."""
    if _names_dropped_body(part, dropped, kept, title):
        return True
    m = _GROUP_REF_RE.search(part or "")
    if not m or not dropped or _ORG_NAME_RE.search(part):
        return False
    noun = re.compile(rf"\b{re.escape(m.group(1))}s?\b", re.I)
    have = f"{' '.join(kept)} {title or ''}"
    if _ORG_NAME_RE.search(have) or noun.search(have):
        return False
    gone = " ".join(dropped)
    return bool(_ORG_NAME_RE.search(gone) or noun.search(gone))


def _named_by_next(part: str, following: str, kept: list[str], title: str = "") -> bool:
    """The sentence the next one points back at ("State regulators requesting ..." before "The request comes after ...", "A
    report from the Environment Texas Research & Policy Center ..." before "Advocates with the group ...", "..., Matthew
    Stafford threw scoring passes ..." before "Stafford passed for 180 yards ...")."""
    return (_names_dropped_act(following, [part], kept, title) or _names_dropped_group(following, [part], kept, title)
            or _named_by_surname(following, part, kept, title))


# Dec 20, render 1086: NBC 5's AP story "Dallas Cowboys eliminated from playoff race after loss to Los Angeles Rams" lost its
# lede ("Blake Corum rushed for 150 yards and a touchdown, Matthew Stafford threw scoring passes to Kyren Williams and Konata
# Mumpfield in the second half, and the Los Angeles Rams eliminated the Dallas Cowboys from playoff contention with a 30-23
# victory Sunday.", 254 characters) for its length, and the caption went on "Stafford passed for 180 yards ...": a quarterback
# by his surname alone, introduced nowhere, and no final score. The sentence that gives the full name of someone the next one
# opens on by surname alone is the sentence that one points back at: it may run 40 characters long to stay. "North Texas" and
# "Fort Worth" are places, not a first name and a surname
_FULL_NAME_RE = re.compile(r"\b([A-Z][a-z]+(?:[-'’][A-Z]?[a-z]+)?) (?:[A-Z]\. )?([A-Z][a-z]+(?:[-'’][A-Z]?[a-z]+)?)\b")
_PLACE_FIRST = frozenset("""North South East West Northeast Northwest Southeast Southwest Central Fort New San Santa Los Las El
    La Grand Lake Mount Port Saint St Upper Lower Greater Downtown United Texas Dallas Tarrant Arlington Denton Collin""".split())


def _named_by_surname(following: str, part: str, kept: list[str], title: str = "") -> bool:
    """`following` opens on someone's surname alone ("Stafford passed for 180 yards ...") whom `part` names in full ("Matthew
    Stafford threw ...") and no kept sentence nor the headline names (render 1086)."""
    have = f"{' '.join(kept)} {title or ''}"
    for m in _FULL_NAME_RE.finditer(part or ""):
        first, last = m.group(1), m.group(2)
        if first in _NOT_A_NAME or first in _PLACE_FIRST or last in _NOT_A_NAME:
            continue
        if re.search(rf"\b{re.escape(last)}\b", have):
            continue                                  # the caption or the headline already says who that is
        if re.match(rf"{re.escape(last)}(?:['’]s)?\s+[a-z]", following or ""):
            return True
        # Dec 21, render 1134: "“High-speed rail will transform Texas for the better,” Bucy, who represents parts of Austin
        # ..., said": the speaker of an opening quote, by surname alone, is that same person
        if re.match(rf"[“\"][^”\"]{{3,400}}[”\"],?\s+{re.escape(last)}\b(?:,|\s+(?:said|says|told|wrote|added))", following or ""):
            return True
    return False


# Dec 6, render 609: CBS News Texas's "Pedestrian killed in street racing incident, Fort Worth police say" kept "He is not
# yet in custody." after "Officials said the suspect driver, 19-year-old Riley Balli, left the scene." went as a repeat of the
# dek, and the caption read "... a vehicle involved in a street race hit a male pedestrian. He is not yet in custody.": a
# sentence that opens on a pronoun goes when a sentence we dropped since the last one we kept brings in someone the caption
# does not name (a role, "19-year-old Riley Balli", or a subject by name): the pronoun may be theirs. One whose dropped
# sentences name no one new ("Between challenging classes ... is something of an art form.") or the same person ("Parker,
# 43, has served as mayor ...") still points at the person the caption names, and stays
_PRONOUN_OPENER_RE = re.compile(r"^(?:He|She|His|Her|Him|They|Their|Them)\b")
_ROLE_NOUN_RE = re.compile(r"\b(suspects?|drivers?|shooters?|gunm[ae]n|victims?|officers?|deput(?:y|ies)|troopers?|detectives?|"
                           r"m[ae]n|wom[ae]n|boys?|girls?|teens?|teenagers?|child(?:ren)?|toddlers?|infants?|pedestrians?|"
                           r"passengers?|motorists?|cyclists?|witness(?:es)?|attorneys?|lawyers?|judges?|prosecutors?|"
                           r"defendants?|inmates?)\b", re.I)
_AGE_NAME_RE = re.compile(r"\b\d{1,3}-year-old\s+(?:[a-z]+\s+){0,2}?([A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+)*)")
_LEAD_NAME_RE = re.compile(r"^([A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]+){0,2})(?=[\s,])")
_NOT_A_NAME = frozenset("""The A An But And Or So Yet Still However In On At After Before During When While Between Since Until For
    From With Without As If Though Although Because According This That These Those It Its There Here He She They His Her Their
    We Our I My You Your Some Many Most Several Both Each Every All No One Two Three Last Next Earlier Later Then Now Today
    Tonight Yesterday Monday Tuesday Wednesday Thursday Friday Saturday Sunday Just Also About More Other Another Officials
    Police Authorities Investigators""".split())


def _role_set(text: str) -> set[str]:
    irregular = {"men": "man", "women": "woman", "gunmen": "gunman", "children": "child", "deputies": "deputy",
                 "witnesses": "witness"}
    out = set()
    for m in _ROLE_NOUN_RE.finditer(text):
        w = m.group(1).lower()
        out.add(irregular.get(w, w[:-1] if w.endswith("s") and not w.endswith("ss") else w))
    return out


def _brings_in_someone(dropped: list[str], kept: list[str]) -> bool:
    """a sentence we dropped names someone the kept ones do not (render 609's "the suspect driver, 19-year-old Riley Balli")"""
    have = " ".join(kept)

    def known(word: str) -> bool:
        return re.search(rf"\b{re.escape(word)}\b", have, re.I) is not None
    if _role_set(" ".join(dropped)) - _role_set(have):
        return True
    for s in dropped:
        if any(not known(m.group(1).split()[-1]) for m in _AGE_NAME_RE.finditer(s)):
            return True
        lead = _LEAD_NAME_RE.match(s)
        if lead and lead.group(1).split()[0] not in _NOT_A_NAME and not known(lead.group(1).split()[-1]):
            return True
    return False
# "The Frogs' five losses before that ...": a sentence that points back at one we did not keep cannot open the caption
_DANGLING_RE = re.compile(r"\b(?:before that|after that|since then|at that point|that loss|that win|that game|that decision)\b", re.I)
# Dec 4, render 513: WFAA's dek "Alongside federal drug distribution counts, one suspect faces an additional illegal firearm
# possession charge following searches by DEA Dallas agents." was the whole caption: "alongside" points at counts the reader has
# not been told about. A sentence that adds to one before it never opens; the lede that says who is charged with what goes first.
_ADDITIVE_OPENER_RE = re.compile(r"^(?:Alongside|In addition to|On top of|Besides|Additionally|Also|Moreover|Furthermore)\b")
# ... and that lede ("Five people are facing federal charges in connection with a North Texas methamphetamine trafficking ring
# after investigators seized more than 160 pounds of the drug across several vehicles and residences, federal prosecutors
# announced.") ran 235 characters and was dropped whole. A sentence whose overflow is only its attribution keeps it, up to 40
# characters over: who says so never goes, least of all in a crime story.
_ATTRIBUTION_TAIL_RE = re.compile(r",\s+(?:[\w.'’-]+\s+){1,5}(?:said|says|announced|reported|confirmed|stated)\.$|"
                                  r",\s+according to [^,.;]{3,60}\.$")
# ... but never to a run-on: CBS Sports' dek ran into its lede without a full stop ("... after Dave Aranda was fired in October
# Baylor is set to hire UTSA coach Jeff Traylor to the same position, according to CBS Sports' Matt Zenitz."), and a long
# sentence that reads as two gets no extra room
_RUN_ON_SEAM_RE = re.compile(r"\b(?:[a-z]+|\d+) (?:[A-Z][\w'’.-]+ )+(?:is|are|was|were|has|have|had|will|would|can|could|says|said)\b")
# "CBS Sports Texas has independently confirmed that TCU fired ...": the outlet is credited in the first comment, the fact leads
_CONFIRMED_RE = re.compile(r"^(?:[A-Z][\w&.'’-]*\s){1,4}(?:has|have) (?:independently |exclusively )?(?:confirmed|learned) that ")
# a scraped page's image labels and ad slots that run into the text: "Logo text Justin Timberlake is the subject of ..." (Nov 23,
# The Hollywood Reporter), "blogherads.adq.push(function () { ..."
_PAGE_LABEL_RE = re.compile(r"\b(?:Logo text|Logo image|Image credit|Advertisement|ADVERTISEMENT|Skip Ad|Story continues below advertisement)\s+(?=[A-Z])")
_SCRIPT_RE = re.compile(r"\b(?:blogherads|googletag|adq\.push|window\.\w+|function\s*\(\))", re.I)
# "Below are the best ways to spend your free time this weekend.", "If you want more options, check out the calendar for an
# even longer list ...": the outlet's page pointing to its own list, calendar or gallery
# Dec 4, render 520: IGN's "We have a better, longer look at how this fight players out in the clip, below." pointed to the
# clip embedded in its article, which the post does not carry
_POINTER_RE = re.compile(r"^(?:below|above)\b|\b(?:below|above) (?:are|is|you['’]ll find)\b|"
                         r"\b(?:clip|video|footage|trailer|teaser|photo|picture|gallery|slideshow|tweet|embed|player|livestream)s?,?\s+"
                         r"(?:below|above)(?=\s*[.,:;!?)]|\s*$)|"     # "the clip, below." but not "a travel trailer above the creek"
                         r"\b(?:check out|see|browse|scroll through) (?:the|our) (?:calendar|list|guide|gallery|slideshow|photos below)\b|"
                         r"\bscroll (?:down|below)\b", re.I)
_SCRIPT_CUT_RE = re.compile(r"\b(?:blogherads|googletag)\b.*?(?:\}\s*\)\s*;|$)", re.S)   # an ad script runs to its "});" or the end
# Dec 2, render 465: WFAA's (TEGNA) pages carry their video player's placeholder, "Example video title will go here for this
# video", twice before the AP lead; it glued itself to "SEATTLE(AP) — Wyatt Johnston had a hat trick ...", the lead was thrown
# out with it, and the caption of "Wyatt Johnston has a hat trick to lead the Stars to a 4-2 win" was only "Brandon Montour and
# Jordan Eberle scored for Seattle (12-11-2)."
PLAYER_PLACEHOLDER_RE = re.compile(r"(?:\bExample video title will go here for this video\b\s*)+", re.I)
# a page's photo caption scraped into the lead: Nov 24, FOX 4's "Erick Lomick (left) and Alan Blaylock (right) Democrat Erika
# Lomick narrowly beat Republican Alan Blaylock ...": the people "(left)" and "(right)" are in a picture we do not show
_POSITION_CAPTION_RE = re.compile(r"\b(?:[A-Z][\w'’.-]+(?: [A-Z][\w'’.-]+){0,3} \((?:left|right|center|centre|top|bottom|l|r|c|"
                                  r"from left|second from left|second from right)\)(?:,? (?:and|&) |, | )){2,4}(?=[A-Z])")
# two or more people placed in a picture and then a new sentence; "Mayor Mattie Parker (center) cut the ribbon" is the sentence
# CBS pages: "Updated on: November 22, 2026 / 12:51 PM CST / CBS/AP" glued to the front of the lead sentence
# the full outlet name is tried first: "Updated on: November 23, 2026 / 11:23 AM CST / CBS Texas It's the season ..." left
# "Texas It's the season" when "CBS" alone matched (Nov 23)
_UPDATED_RE = re.compile(r"(?:(?:(?:Updated|Published) on:\s*)?(?:January|February|March|April|May|June|July|August|September|October|"
                         r"November|December) \d{1,2}, \d{4} / \d{1,2}:\d{2} [AP]M [A-Z]{2,4} / "
                         r"(?:CBS News Texas|CBS Texas|CBS News|CBS/AP|AP|CBS)\s+"
                         r"|(?:Updated|Published) on:[^/]{5,40}/[^/]{3,20}/\s*[A-Z]{2,}(?:/[A-Z]{2,})*(?:\s+(?:News\s+)?Texas\b)?\s+)")

# Dec 6, render 580: TCU's "Sykes Three Lifts TCU over Notre Dame, 76-73" opened its caption "SOUTH BEND, Ind. – A 3-pointer
# by Gavin Sykes ...": a road game's dateline names another state, so any state's AP abbreviation, name or postal code counts
# (and TEGNA's statewide "TEXAS, USA — ", Dec 1, render 447's H-E-B scam warning on WFAA)
_DATELINE_STATES = (r"Texas|TX|Ala\.|Ariz\.|Ark\.|Calif\.|Colo\.|Conn\.|Del\.|Fla\.|Ga\.|Ill\.|Ind\.|Kan\.|Ky\.|La\.|Md\.|"
                    r"Mass\.|Mich\.|Minn\.|Miss\.|Mo\.|Mont\.|Neb\.|Nev\.|N\.H\.|N\.J\.|N\.M\.|N\.Y\.|N\.C\.|N\.D\.|Okla\.|"
                    r"Ore\.|Pa\.|R\.I\.|S\.C\.|S\.D\.|Tenn\.|Vt\.|Va\.|Wash\.|W\.Va\.|Wis\.|Wyo\.|Alaska|Hawaii|Idaho|Iowa|"
                    r"Maine|Ohio|Utah|Oklahoma|Louisiana|New Mexico|Arkansas|California|Florida|Georgia|Indiana|USA|[A-Z]{2}")
_DATELINE_RE = re.compile(r"^(?:[A-Z][A-Z .'’-]{2,40}, (?:" + _DATELINE_STATES + r")|[A-Z][A-Z .'’-]{2,40}"
                          r"|[A-Z][a-z]+(?: [A-Z][a-z]+){0,2}, (?:Texas|TEXAS|TX)) ?(?:\((?:AP|Reuters|[A-Z][A-Za-z.&'’ -]{1,30})\) ?)?"
                          r"(?:--|[-–—]) ")   # ESPN: "FRISCO, Texas -- "; AP on WFAA (Dec 2): "SEATTLE(AP) — ", "ARLINGTON, Texas(AP) — "; a release's "Arlington, Texas — " (Dec 3); KXAN (Dec 8, render 656): "HALLETTSVILLE, Texas (Nexstar) -- "
_CAPTION_RE = re.compile(r"\b(?:on )?(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}\.$")
_PHOTO_CAPTION_RE = re.compile(
    r"\(\d{1,2}\) [a-z]"                                                                                         # "Dak Prescott (4) looks to pass": a jersey number
    r"|\b(?:AP Photo|Getty Images|USA TODAY Sports|Imagn Images|Mandatory Credit)\b"
    r"|^(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? \d{1,2}, (?:19|20)\d{2}; ")           # "Nov 15, 2026; Arlington, Texas, USA; ..."
_CAPTION_WEEKDAY = r"(?:Sunday|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday)"
_CAPTION_MONTH = r"(?:Jan|Feb|March|April|May|June|July|Aug|Sept?|Oct|Nov|Dec)"
_WEEKDAY_DATE_RE = re.compile(r"\b" + _CAPTION_WEEKDAY + r",? " + _CAPTION_MONTH + r"\.? \d{1,2}, (?:19|20)\d{2}\b")   # "Thursday, Dec. 29, 2022"
# Dec 18, render 989: the City of Arlington's "City of Arlington municipal offices and facilities will be closed on Thursday,
# Dec. 24 and Friday, Dec. 25, 2026, in observance of the Christmas holiday." was read as a figure caption's date, and the
# release's only sentence went: the caption was the headline again. A photo shows what was; a sentence that says what will
# be (will, won't, is scheduled/set/planned to) or lists its days ("Thursday, Dec. 24 and Friday, Dec. 25, 2026") is a notice
_NOTICE_RE = re.compile(r"\b(?:will|won['’]t|(?:is|are) (?:scheduled|set|slated|planned|expected) (?:to|for))\b", re.I)
_DAY_LIST_RE = re.compile(r"\b" + _CAPTION_WEEKDAY + r",? " + _CAPTION_MONTH + r"\.? \d{1,2},? (?:and|or|through|to|until|&|-|–) "
                          r"(?:" + _CAPTION_WEEKDAY + r"|" + _CAPTION_MONTH + r")\b")


# Dec 30, render 1466: CultureMap's "William Shatner boldly goes to Arlington on heavy metal tour" went to the writer with two
# sentences, and the caption kept the first alone ("... William Shatner is kicking off a metal tour."): the second, "And it's
# boldly going to Arlington Music Hall — an historic Art Deco auditorium at 224 N. Center St. in downtown Arlington — on March
# 11, 2027.", ends on a date as a figure caption does, and "it's going to" is no notice word. A photo shows a day that has been;
# a sentence that dates a day still to come (more than a day after the story was published) is the news of that day
_FULL_DATE_RE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? (\d{1,2}), ((?:19|20)\d{2})\b")
_CAPTION_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
                                              start=1)}


def _caption_dates(sentence: str) -> list[date]:
    """The calendar dates a sentence names ("March 11, 2027", "Thursday, Dec. 29, 2022")."""
    out = []
    for m in _FULL_DATE_RE.finditer(sentence or ""):
        try:
            out.append(date(int(m.group(3)), _CAPTION_MONTHS[m.group(1).lower()], int(m.group(2))))
        except ValueError:
            continue
    return out


def looks_like_photo_caption(sentence: str, after: date | datetime | None = None) -> bool:
    """A page's figure caption scraped as the lead ("... at Nissan Stadium Thursday, Dec. 29, 2022, in Nashville, Tenn.") is not
    news; a notice that dates the days to come so ("... will be closed on Thursday, Dec. 24 and Friday, Dec. 25, 2026") is, and
    so is any sentence that dates a day still to come after `after` (the story's publication; today when unknown: render
    1466)."""
    if _PHOTO_CAPTION_RE.search(sentence):
        return True
    if _CAPTION_RE.search(sentence) or _WEEKDAY_DATE_RE.search(sentence):
        if _NOTICE_RE.search(sentence) or _DAY_LIST_RE.search(sentence):
            return False
        ref = after.date() if isinstance(after, datetime) else (after or datetime.now().date())
        return not any(d > ref + timedelta(days=1) for d in _caption_dates(sentence))
    return False


_QUESTION_REF_RE = re.compile(r"\b(?:that|this|the|those|these) questions?\b", re.I)
_BACKREF_OPENER_RE = re.compile(r"^(?:At|During|In|After|Before) (?:the|that|this) (?:meeting|hearing|session|vote|event|ceremony|briefing|news conference|press conference)\b")
_ITEMS_OPENER_RE = re.compile(r"^The (?:\w+ )?(?:programs?|plans?|projects?|proposals?|changes?|measures?|initiatives?|strategies|options|items) "
                              r"(?:highlighted|mentioned|discussed|described|outlined|presented|listed)\b")   # "The city programs highlighted use..."
_MONEY_RE = re.compile(r"\$\s?\d[\d,.]*(?:\s?(?:million|billion|thousand))?", re.I)
# Dec 9, render 708: FOX 4's caption opened "An Arlington man was given 150 days in jail and seven years probation after
# pleading guilty ..." and closed on "As part of his plea deal, Hamad was given seven years of probation.": a sentence term
# (so many years, months, weeks or days of probation, jail or prison) said a second time is the article repeating itself,
# as a dollar amount is
_TERM_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                 "eleven": 11, "twelve": 12, "fifteen": 15, "eighteen": 18, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
                 "sixty": 60, "ninety": 90}
_TERM_RE = re.compile(r"\b(\d+|" + "|".join(_TERM_NUMBERS) + r")[- ](year|month|week|day)s?['’]?(?: of)? (?:deferred adjudication )?"
                      r"(probation|community supervision|(?:in )?(?:state |county |federal )?(?:prison|jail)|behind bars)\b", re.I)


def sentence_terms(text: str) -> set[str]:
    """The sentence terms a sentence states, as "7 year probation" or "150 day custody" (jail, prison and behind bars are one
    kind, as probation and community supervision are)."""
    out: set[str] = set()
    for num, unit, kind in _TERM_RE.findall(text or ""):
        n = int(num) if num.isdigit() else _TERM_NUMBERS[num.lower()]
        out.add(f"{n} {unit.lower()} {'probation' if re.search(r'probation|supervision', kind, re.I) else 'custody'}")
    return out



# Dec 21, render 1101: NBC 5's dek "Kaleb Bryan and Giovanni Ganzalez trained for months and finished the Antarctic Ice Marathon
# in 4:17, tying for seventh place." opened the caption of "Southlake cousins finish as fastest American men at Antarctic Ice
# Marathon, tied for 7th", and its lede, "Two cousins from South Lake are among the fastest American men to finish ... in 4
# hours, 17 minutes and tying for seventh place.", went second: a race's finishing time or placing said a second time is the
# article repeating itself, as a sentence term is, and the sentence that names more of the headline takes the dek's place
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
             "tenth": 10}
_PLACING_RE = re.compile(r"(?<!in the )\b(?:(\d{1,3})(?:st|nd|rd|th)|(" + "|".join(_ORDINALS) + r"))\s+place\b", re.I)
_RACE_CLOCK_RE = re.compile(r"\b(?:in|of|clocked|time of)\s+(\d{1,2}):(\d{2})(?::\d{2})?\b(?!\s*[ap]\.?\s?m\b)", re.I)
_RACE_HOURS_RE = re.compile(r"\b(\d{1,2}) hours?,? (?:and )?(\d{1,2}) minutes?\b", re.I)


def race_result_terms(text: str) -> set[str]:
    """A race's placings and finishing times, as "place 7" or "time 4:17" ("in 4:17" and "in 4 hours, 17 minutes" are one)."""
    out: set[str] = set()
    for num, word in _PLACING_RE.findall(text or ""):
        out.add(f"place {int(num) if num else _ORDINALS[word.lower()]}")
    for h, m in _RACE_CLOCK_RE.findall(text or "") + _RACE_HOURS_RE.findall(text or ""):
        out.add(f"time {int(h)}:{int(m):02d}")
    return out

# a sentence about "the funds" or "the plan" that never says which (Dec 5, render 558), and one that leans on the sentence
# before it: a pronoun for someone named earlier, or a conjunction carrying on from it
_VAGUE_THING_OPENER_RE = re.compile(r"^(?:The|These|Those|This|That) (?:[a-z]+ )?(?:funds?|money|funding|dollars|grants?|plans?|"
                                    r"programs?|projects?|proposals?|efforts?|initiatives?|measures?|changes?|decisions?|deals?|"
                                    r"polic(?:y|ies)|ordinances?|cuts?|increases?|fees?|rates?|improvements?|upgrades?)\b")
_LEANING_OPENER_RE = re.compile(r"^(?:But|And|So|Yet|Or|Still|However|It|Its|They|Their|Them|He|His|She|Her|This|That|These|Those)\b")
_MEETING_DATE_RE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? (\d{1,2})(?:,? (\d{4}))?\b[^.]{0,80}?"
                              r"\b(?:meeting|hearing|session)\b", re.I)
# Dec 5, render 557: the Fort Worth Report's "Flood mitigation and improvement slated for McCart-Berry corridor in Fort Worth"
# (published Dec. 5, a Documenters report: "The plan was outlined by the Fort Worth Transportation and Public Works Department
# at a public meeting Nov. 12.") put the date after the meeting
_MEETING_THEN_DATE_RE = re.compile(r"\b(?:at|during|in) (?:an?|the|its|their) (?:[\w-]+ ){0,3}(?:meeting|hearing)\s+(?:on\s+)?"
                                   r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? (\d{1,2})(?:,? (\d{4}))?\b", re.I)


# Nov 28, render 340: the Fort Worth Report's "Landmark Commission approves 9 waivers for new Stockyards boutique hotel"
# (published Nov. 28: "The Fort Worth Historic and Cultural Landmark Commission on Nov. 9 approved nine requested waivers")
# named no "meeting": a public body's vote on a date more than a week back is the same late recap
_BODY_ACTED_RE = re.compile(r"\b(?:commission|council|board|commissioners|trustees|committee|court|panel|authority)\b[^.]{0,40}?"
                            r"\bon (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? (\d{1,2})(?:,? (\d{4}))?,?\s+"
                            r"(?:unanimously\s+)?(?:approved|voted|denied|rejected|agreed|passed|adopted|granted|tabled|postponed|"
                            r"delayed|authorized|awarded|signed off|okayed|ok'd|gave)\b", re.I)
# Nov 28, render 341: "... the Downtown Tax Increment Reinvestment Zone board heard on Nov. 4" (published Nov. 28): the verb first
_BODY_HEARD_RE = re.compile(r"\b(?:commission|council|board|commissioners|trustees|committee|court|panel|authority)\s+"
                            r"(?:heard|approved|voted|denied|rejected|agreed|passed|adopted|granted|tabled|postponed|delayed|"
                            r"authorized|awarded|discussed|reviewed|received|learned|was told|were told|got)\b[^.]{0,60}?"
                            r"\bon (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? (\d{1,2})(?:,? (\d{4}))?\b", re.I)


def stale_meeting_recap(story: Story, now: datetime) -> bool:
    """'A proposed pet resort dominated the Nov. 4 Colleyville City Council meeting' published on Nov. 21: a meeting recap
    more than a week old is not news for a daily page. A meeting still to come is never stale."""
    from datetime import date as _date
    lead = " ".join(_split_sentences(collapse_ws(story.summary or ""))[:3])
    m = (_MEETING_DATE_RE.search(lead) or _MEETING_THEN_DATE_RE.search(lead) or _BODY_ACTED_RE.search(lead)
         or _BODY_HEARD_RE.search(lead))
    if not m:
        return False
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    ref = story.published or now
    year = int(m.group(3)) if m.group(3) else ref.year
    try:
        when = _date(year, months.index(m.group(1)[:3].lower()) + 1, int(m.group(2)))
    except ValueError:
        return False
    if not m.group(3) and (when - ref.date()).days > 200:
        when = when.replace(year=year - 1)                    # a December meeting named in January
    return (ref.date() - when).days > 7


_FIRST_PERSON_RE = re.compile(r"^(?:I|I'm|I’m|I've|I’ve|I'd|I’d|My)\b")
# Dec 28, render 1383: the City of Arlington's fireworks release speaks as the city: "As the New Year's holiday approaches, we are
# reminding our residents and visitors that it is illegal to use fireworks ...", "We recognize that neighborhoods across the city
# will still be filled with bangs ...", "Let's work together ...". On our page "we" and "our" are ours. A sentence whose writer
# speaks as "we", "our" or "us" is the release's (or the newsroom's) own voice, never a line of our caption; words inside
# quotation marks are someone else's and stay. "Our Lady of Guadalupe" and the other churches named "Our ..." are names, and so
# is a capitalized "We" or "Our" inside a sentence (a fund or a show's title); "US" is the country
_ISSUER_VOICE_RE = re.compile(r"\b(?:we|our|ours|ourselves|us|let['’]s)\b|^\W*(?:We|Let['’]s)\b|"
                              r"^\W*Our\b(?! (?:Lady|Mother|Savior|Saviour|Redeemer|Father|Town)\b)")
_QUOTED_RE = re.compile(r"“[^”]*”|\"[^\"]*\"")


def issuer_voice(sentence: str) -> bool:
    """Does the sentence's writer speak as "we", "our" or "us", outside quotation marks? (render 1383) A sentence whose
    quotation opens or closes in another sentence is someone else's words in part, and is left alone."""
    sentence = sentence or ""
    if sentence.count('"') % 2 or sentence.count("“") != sentence.count("”"):
        return False
    return bool(_ISSUER_VOICE_RE.search(_QUOTED_RE.sub(" ", sentence).strip()))
# Dec 9, render 685: CultureMap's "After decades of wearing its rompers and pajamas, it seems America has outgrown The Children's
# Place." opened a store-closing caption: "it seems" is the writer's guess, never a fact, unless somebody is quoted saying it
_WRITER_GUESS_RE = re.compile(r"\bit (?:seems|would seem|appears|looks like|sounds like)\b", re.I)
_DEFINITE_OPENER_RE = re.compile(r"^The (?:effort|plan|program|initiative|project|move|deal|change|decision|measure|proposal|event|ordinance|"
                                 r"policy|agreement|lawsuit|case|funding|money|vote|ruling|order|bill|law|ban|closure|expansion|partnership|"
                                 r"contract) (?:is|was|will|would|has|had|comes|came|includes|aims|calls)\b")


def _story_start(text: str, limit: int = 220) -> str:
    """Where the story itself begins. A feed that opens with a sentence the story repeats further down has put a teaser
    first: NBC 5's "Detectives learned that the shooting victim and suspect were involved in a verbal and physical
    altercation ..." came before "Fort Worth police are investigating a homicide ..." and again four sentences later
    (Nov 23). An excerpt followed by the full text (the same sentences twice) starts at the full text; a lone teaser
    sentence is dropped."""
    parts = _split_sentences(text)
    norm = [re.sub(r"\W+", " ", p).strip().lower() for p in parts]
    if len(parts) < 3 or len(norm[0]) < 25:
        return text
    # the teaser can also be the start of a longer sentence further down: CBS News Texas's "On Friday, Nov. 20, a Tarrant County
    # Jury found Christopher Jerome Blanton Jr., 30, ... not guilty of murder." ahead of "A country hip-hop artist has been
    # acquitted of murder ..." and then "On Friday, Nov. 20, ... not guilty of murder and not guilty of two counts ..." (Nov 25)
    j = next((k for k in range(1, len(parts)) if norm[k] == norm[0] or (k > 1 and norm[k].startswith(norm[0] + " "))), None)
    if j is None or j == 1:
        return text                                   # never repeated, or the lead itself twice in a row
    if norm[j] != norm[0]:                            # the teaser is the editor's own short form of that sentence: where the
        if len(parts[j]) > limit:                     # full one is too long to post, the teaser stands in for it, in its place
            parts[j] = parts[0]
        return " ".join(parts[1:])
    # the full text's copy of a sentence can run on into the page's next item (Nov 29, render 368: MLB.com's excerpt and full
    # text of the Imanaga signing; the caption opened on its second sentence, "The team has not confirmed the deal, ...")
    if all(k + j < len(parts) and (norm[k + j] == norm[k] or norm[k + j].startswith(norm[k] + " ")) for k in range(1, j)):
        return " ".join(parts[j:])
    # Dec 11, render 747: CBS News Texas's teaser ran two sentences, "Flagg had his seventh double-double of the season. He
    # secured it by halftime, ...", and the article said both again, in a row, after its lede; only the first went, and the
    # caption opened "He secured it by halftime" with no one named. A teaser goes whole: every sentence of it that the
    # article repeats in the same order after the first one's copy
    m = 0
    while m + 1 < j and j + m + 1 < len(parts) and (norm[j + m + 1] == norm[m + 1] or norm[j + m + 1].startswith(norm[m + 1] + " ")):
        m += 1
    return " ".join(parts[m + 1:])


# a long sentence's trailing participle phrase is detail: ", kicking off Thanksgiving week and celebrating the annual ..."
# Dec 28, render 1383: the City of Arlington's "The City of Arlington has an online form, available at
# www.arlingtontx.gov/reportfireworks, where residents can provide information about fireworks activity to the Arlington Fire
# Department's 9-1-1 Dispatch Center while keeping phone lines open for emergencies." (262 characters) was the release's news
# and went whole for its length. What a sentence's "while keeping ..." (or "while allowing ...") adds is the benefit of the
# main clause, and it trails it with or without a comma
_TRAILING_PHRASE_RE = re.compile(r",\s+(?!according\b)(?:[a-z]{3,}ing|which|while|as well as|along with|tucked|located|nestled|"
                                  r"housed|situated|perched|known for|famous for|who)\b|"
                                  r"\s+while (?:keeping|allowing|freeing|maintaining|ensuring|preserving)\b")
# Dec 28, render 1377: The Texas Tribune's "Gina Hinojosa keeping Texas' longtime disaster chief as she confronts risks from
# climate change" led with "Texas Division of Emergency Management Chief Nim Kidd has agreed to remain in his role under
# Gov.-elect Gina Hinojosa, who has made disaster preparedness a priority as she prepares to assume office and confront the
# risks of climate change." (240 characters). No trailing phrase was known to cut, so the lede went whole and the caption
# opened on "Kidd's tenure in the position began under Gov. Rick Perry in 2010.", never saying who Kidd is or what the news was.
# A ", who" clause after a named person describes them and trails the clause; after "a man" or "the driver" it can be the news
# ("a man, who is accused of ...") and stays, as it does after a place ("a 25-year-old man from Arlington, who is accused of ...")
_NAMED_END_RE = re.compile(r"\b[A-Z][\w’'.-]*[a-z][\w’'-]*$")
_PLACE_NAME_END_RE = re.compile(r"\b(?:from|in|near|outside|of|at|across)\s+(?:the\s+)?(?:[A-Z][\w’'.-]*\s+){0,3}[A-Z][\w’'.-]*$")
# Nov 25, Texas Tribune: "... stayed at an ABBA-themed luxury boutique hotel in Stockholm, tucked inside the same building as a
# museum dedicated to the Swedish pop band." ran five characters over the limit and the lede was dropped
_REPORTING_END_RE = re.compile(r"\b(?:said|says|told|announced|reported|added|explained|wrote)(?:\s+\w+){0,2}$", re.I)
# Nov 24, NBC 5: "As North Texans hit the roads for Thanksgiving meals, Black Friday shopping and weekend outings, avoiding the
# region's busiest routes may be inevitable; ..." was cut to its "As ..." clause. A head that opens with a subordinating word
# is not a main clause, and an "-ing" word followed by its own verb ("avoiding ... may be") is the subject, not a trailing phrase.
_SUBORDINATE_START_RE = re.compile(r"^(?:as|when|whenever|while|if|because|although|though|since|after|before|until|once|unless|"
                                   r"whether|even as|even though|now that|so that)\b", re.I)
_FINITE_VERB_RE = re.compile(r"\b(?:may|might|will|would|could|can|should|must|is|are|was|were|has|have|had|does|do|did|remains?|"
                             r"seems?|appears?|becomes?)\b")
# Dec 4, render 530: the Fort Worth Report's "Owners Patrick Lai and Erika Ramos said the 100-seat Arlington restaurant, located
# at 200 E. Front St., Suite 150, has a library-inspired atmosphere and a new menu ..." was cut at ", located" to "... said the
# 100-seat Arlington restaurant.", a clause with no verb. A phrase that a comma closes ahead of the clause's own verb (", has",
# ", opens") interrupts the clause instead of trailing it
_INTERRUPTER_CLOSE_RE = re.compile(r",\s+(?=(?:may|might|will|would|could|can|should|must|is|are|was|were|has|have|had|does|did|"
                                   r"remains|seems|appears|becomes|became|opens|opened|offers|offered|serves|served|features|"
                                   r"featured|includes|included|sits|sat|hosts|hosted|holds|held)\b)")


_CONGRATS_RE = re.compile(r"^Congratulations to (?:the )?([A-Z][^,]{2,80}?),\s+(?:which|who)\s+(was|were|is|are|has|have|earned|won)\s+")
# a company's announcement of a hire, in press-release form: Nov 24, "LEWISVILLE, TEXAS (November 23, 2026) – McAdams ...
# announced today the appointment of Marilyn Ramirez as vice president of Energy + Power"
# (Dec 9, render 698: the month is abbreviated as often as not: "FORT WORTH, Texas (Dec. 9, 2026) — The Fort Worth Symphony
# Orchestra (FWSO) has surpassed ...")
_PRESS_RELEASE_RE = re.compile(r"^[A-Z][A-Z .'’-]+,\s+[A-Z][A-Za-z .]+\s*\((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
                               r"[a-z]*\.? \d{1,2}, \d{4}\)\s*[–—-]|\b(?:FOR IMMEDIATE RELEASE|"
                               r"PRNewswire|Business Wire|GLOBE NEWSWIRE)\b")
# "announced today" is a release's phrase only beside a company's description of itself: Dec 3, render 474, WFAA's "Fort
# Worth Mayor Mattie Parker will not seek reelection in May 2027" was dropped as "a company press release"
_ANNOUNCED_TODAY_RE = re.compile(r"\b(?:announced today|today announced)\b")
_COMPANY_MARK_RE = re.compile(r"\b(?:Inc|LLC|Corp|Ltd|L\.P)\b\.?|\b(?:company|firm|corporation|manufacturer|retailer|franchisor|"
                              r"subsidiary|provider of|leader in|leading provider)\b|[®™]|\((?:NYSE|NASDAQ|Nasdaq|OTC)\b")
# the dateline-with-date form without parentheses: "MINERAL WELLS, Texas Nov. 23, 2026 — XMX Defense, an American ..." (Nov 24)
# Dec 17, render 974: the Business Press's "New Era Companies Announces Academy Sports + Outdoors Lease at Cleburne Station" was the
# developer's own release ("CLEBURNE, Texas — December 15, 2026 — New Era Companies has signed a lease ...") and was drafted with
# its date for the caption's first words: a dash between the place and the date is the same release dateline
_PRESS_DATELINE_RE = re.compile(r"(?:^|\s)[A-Z][A-Z .'’-]{2,},\s+[A-Z][A-Za-z.]+\.?,?\s+(?:[—–-]\s*)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
                                r"[a-z]*\.?\s+\d{1,2},\s+\d{4}\s*[—–-]")
# Dec 17, render 975: the Business Press's "The Discipline Nobody Built: Keller Founder Assembles Business Development Whole"
# opened "KELLER, Texas. For decades, business owners have been sold one-eighth of business development ...", a founder's
# pitch for his own platform sent in as a release, and M2G's gala release that day opened "FORT WORTH, TX – Soar: ...". A
# newsroom's dateline spells the state out and follows it with a dash ("ALLEN, Texas - One day after ..."); a dateline that
# opens the text with the postal "TX", or ends on a period, is the sender's own. The police department's releases open that
# way too ("FORT WORTH, TX - The Fort Worth Police Department is investigating ..."): an official source's release is its
# news, and the check runs for outlets only
_RELEASE_DATELINE_RE = re.compile(r"^\s*[A-Z][A-Z .'’-]{2,},\s+(?:TX\.?,?\s*(?:[—–:-]|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|"
                                  r"Nov|Dec)[a-z]*\.?\s+\d)|T(?:exas|EXAS)\.\s+[A-Z])")


def press_release(summary: str) -> bool:
    """A company's announcement in press-release form is its advertising, not news. A mayor or a police department that
    "announced today" is news."""
    text = summary or ""
    if _PRESS_RELEASE_RE.search(text) or _PRESS_DATELINE_RE.search(text) or _RELEASE_DATELINE_RE.search(text):
        return True
    said = _ANNOUNCED_TODAY_RE.search(text)
    return bool(said) and bool(_COMPANY_MARK_RE.search(text[:said.end() + 200]))


_PERSONNEL_PR_RE = re.compile(r"\b(?:appointment of|has (?:named|appointed|hired|promoted)|announced (?:the )?(?:hiring|promotion) of|"
                              r"joins? (?:the firm|the company|as)|welcomes .{3,60} as)\b", re.I)


def personnel_press_release(summary: str) -> bool:
    text = summary or ""
    return press_release(text) and bool(_PERSONNEL_PR_RE.search(text))


# a sponsor credit or a superlative is the promoter's copy, not news
_PROMO_SENTENCE_RE = re.compile(r"\b(?:presented by|sponsored by|brought to you by|the ultimate|feel-good|must-see|must see|"
                                r"unforgettable|don't miss|don’t miss|once-in-a-lifetime|world-class experience)\b", re.I)


# Dec 3, render 480: the Fort Worth Business Press's "... a shared commitment to improving healthcare, expanding access, supporting
# families and strengthening the well-being of the greater Fort Worth community." was cut to "... improving healthcare, expanding
# access." A gerund that follows a gerund item and is followed by more of them ("and strengthening") is the list going on, not
# a trailing phrase: the cut would end the sentence in the middle of the list
_ING_NOUNS = {"building", "buildings", "morning", "evening", "meeting", "funding", "housing", "parking", "wedding", "clothing",
              "training", "spring", "thing", "things", "king", "ring", "wing", "something", "nothing", "everything", "anything",
              "ceiling", "offering", "opening", "hearing", "filing", "ruling", "listing", "setting", "painting", "drawing",
              "earnings", "during", "including", "according", "lightning", "string", "swing", "sibling", "siblings", "landing",
              "shooting", "spending", "lending", "rating", "ratings", "standing", "standings", "booking", "outing", "evening"}
_GERUND_RE = re.compile(r"\b([a-z]{3,}ing)\b")


def _series_item(head: str, rest: str) -> bool:
    tail = head.split(",")[-1].split()[-4:]
    if not any(_GERUND_RE.fullmatch(w.lower().strip(".,;:")) and w.lower().strip(".,;:") not in _ING_NOUNS for w in tail):
        return False
    return any(g not in _ING_NOUNS for g in re.findall(r"(?:,|\band|\bor)\s+([a-z]{3,}ing)\b", rest))


# Dec 3, render 480: WFAA's dek "\"The Big Kaiju\" Shoko Nakajima spoke with about TJPW's third tour of Texas ..." lost the
# station's name in the feed: a sentence whose "spoke with" or "talked to" has no one after it reads as a typo of ours
_MISSING_OBJECT_RE = re.compile(r"\b(?:spoke|speaks|speaking|talked|talks|talking|chatted|chats|chatting|sat down|sits down|"
                                r"caught up|catches up|visited)\s+(?:with|to)\s+(?:about|ahead of|before|after|during|on|for)\b"
                                r"(?!\s+(?:\d|(?:a (?:dozen|hundred|thousand|half)|one|two|three|four|five|six|seven|eight|nine|ten|"
                                r"twenty|thirty|forty|fifty|sixty|hundreds|thousands|dozens|half)\b))", re.I)

# Dec 8, render 646: KENS 5's "According to a release from the U.S. Attorney's Office for the Northern District of Texas,
# alleged member of 8block, a criminal street gang." (the man's name had gone to the next sentence, "Daylen Demond Nixon was
# charged ...") reached the caption: an attribution followed by a description of someone, with no one named and nothing said
_ATTRIBUTION_HEAD_RE = re.compile(r"^(?:according to|per)\s+[^,]{3,200},\s+", re.I)
_ROLE_PHRASE_RE = re.compile(r"^(?:(?:an?|the)\s+)?(?:[\w’'-]+\s+){0,3}(?:members?|leaders?|associates?|affiliates?|founders?|"
                             r"co-founders?|heads?|boss(?:es)?|presidents?|chiefs?|owners?|operators?|managers?|directors?|"
                             r"employees?|residents?|veterans?|officers?|deput(?:y|ies)|spokes(?:man|woman|person))\s+(?:of|at|for|with)\b",
                             re.I)
_DESCRIPTIVE_PARTICIPLE_RE = re.compile(r"\b(?:alleged|reputed|suspected|accused|documented|validated|admitted|self-described|"
                                        r"purported|convicted|armed|unidentified|unnamed|retired|elected|appointed|licensed)\b", re.I)
_CLAUSE_VERB_RE = re.compile(r"\b(?:may|might|will|would|could|can|should|must|is|are|was|were|be|been|has|have|had|does|do|did|"
                             r"faces?|faced|says?|said|told|took|got|went|led|ran|fled|shot|hit|stole|sold|left|made|held|"
                             r"found|kept|gave|became|remains?|seems?|appears?|\w+ed)\b", re.I)


def _bare_attribution(sentence: str) -> bool:
    """'According to a release ..., alleged member of 8block, a criminal street gang.': who said it, and a description of
    someone, but no one named and no verb."""
    head = _ATTRIBUTION_HEAD_RE.match(sentence or "")
    if not head:
        return False
    rest = sentence[head.end():]
    if not _ROLE_PHRASE_RE.match(rest):
        return False
    return not _CLAUSE_VERB_RE.search(_DESCRIPTIVE_PARTICIPLE_RE.sub(" ", rest))


# Dec 3, render 481: the AP's Big 12 title preview on NBC 5 has a game line with no period ("No. 2 Utah (12-0, CFP No. 2) vs.
# No. 8 Texas Tech (11-1, CFP No. 9), Friday, 7 p.m. CT (ABC)"), and the feed ran it into the next paragraph, so the caption
# read "... 7 p.m. CT (ABC) Utah is a lock to make the College Football Playoff": a kickoff time and its network end the line
_GAME_LINE_END_RE = re.compile(r"(\b\d{1,2}(?::\d{2})?\s*[ap]\.m\.\s+(?:[ECMP][SD]?T)\s*\([A-Za-z0-9+&.' ]{2,24}\))\s+(?=[A-Z])")


# Dec 3, render 482: the Fort Worth Business Press ran the Smokedown release as written: "Fort Worth's Premier Music Festival & BBQ
# Competition Returns Saturday, April 17; Featuring New Star-Studded Country Music Lineup FORT WORTH, TEXAS: Fire up the pits
# ...". A Title Case subhead with no full stop, before an all-caps dateline, is the release's banner, not a sentence
_RELEASE_HEAD_RE = re.compile(r"^[^.!?]{0,240}?\s*\b[A-Z][A-Z.'’ -]{2,30}, (?:TEXAS|Texas|TX)\s*(?:[:—–]|--?)\s+")


def trim_trailing_phrase(sentence: str, limit: int) -> str:
    """A sentence over the length limit keeps its main clause when the rest is a trailing phrase. Nov 23, CBS Texas: "The
    Dallas Cowboys and The Salvation Army will mark a major milestone ... at AT&T Stadium on Monday, kicking off Thanksgiving
    week and celebrating the annual Red Kettle Campaign." and the sentence after it both ran past the limit and were dropped
    whole, so the caption kept only the dek about money raised, without the lighting ceremony the headline announced."""
    if not sentence.endswith((".", "!")) or sentence.count('"') % 2 or sentence.count("“") != sentence.count("”"):
        return ""
    best = ""
    if _SUBORDINATE_START_RE.match(sentence):
        return ""                                   # "As North Texans hit the roads, ...": the main clause comes later
    inside_until = -1
    for m in _TRAILING_PHRASE_RE.finditer(sentence):
        if m.start() < inside_until:
            continue                                # a phrase inside an interrupting one: its head has no verb either
        head = sentence[:m.start()].rstrip(" ,;:")
        if len(head) > limit:
            break
        if m.group(0).rstrip().endswith("who") and (not _NAMED_END_RE.search(head) or _PLACE_NAME_END_RE.search(head)):
            continue                                # "a man, who is accused of ...": who he is is the news (render 1377)
        rest = re.split(r"[;:]", sentence[m.end():], maxsplit=1)[0]
        close = _INTERRUPTER_CLOSE_RE.search(rest)
        if close:
            # the phrase sits between the clause's subject and its verb: lift it out whole, or leave the sentence alone
            lifted = f"{head} {sentence[m.end() + close.end():]}"
            if (len(lifted) <= limit and len(head.split()) >= 3 and lifted.count('"') % 2 == 0
                    and lifted.count("“") == lifted.count("”")):
                return lifted
            inside_until = m.end() + close.start()
            continue
        if m.group(0).rstrip().endswith("ing") and _series_item(head, rest):
            continue                                # "to improving healthcare, expanding access, supporting families and ...": a list's item
        verb = _FINITE_VERB_RE.search(rest) if m.group(0).rstrip().endswith("ing") else None
        if verb and not re.search(r"\b(?:what|that|which|who|whom|whose|where|when|if|as)\b", rest[:verb.start()]):
            continue                                # ", avoiding the busiest routes may be inevitable": a gerund subject
        if (len(head.split()) >= 8 and head.count('"') % 2 == 0 and head.count("“") == head.count("”")
                and not _REPORTING_END_RE.search(head)):
            best = head + "."
    return best


# Nov 29, render 386: the Fort Worth Report's "Mexican-Korean fusion bakery opens in Near Southside" was captioned "Follow the
# aromas into the bakery, and sunlight pours over the flowers and persimmons lining the window sills ..." where the owners and
# the menu should have been: a feature's invitation to the reader is scene-setting, not news
_SCENE_IMPERATIVE_RE = re.compile(r"^(?:Follow the (?:aromas?|smells?|scents?|sounds?|music|crowds?|line|path|signs?)|Step (?:inside|into|through)|"
                                  r"Walk (?:into|inside|through|in)\b|Head (?:inside|upstairs|downstairs)|Picture (?:this|a|an|the)\b|"
                                  r"Wander (?:in|into|through)|Peek (?:inside|in)|Close your eyes|"
                                  r"Take a (?:seat|bite|sip|look around|walk|stroll)|"
                                  # Nov 30, render 397: the Fort Worth Report's college-cost story opened "Search by school to
                                  # compare average costs at TCU, UT Arlington and other Texas colleges ...": the article's
                                  # interactive tool is not in the post
                                  r"Search (?:by|for|the|our)|Use (?:the|our|this) (?:tool|map|search|database|calculator|lookup)|"
                                  r"Look up (?:your|a|any)|Enter (?:your|a)|Click|Tap|Scroll (?:down|through)|"
                                  r"Explore (?:the|our) (?:map|data|tool|database))\b")


# Nov 30, render 408: CBS Sports' "TCU targets Jason Eck as next coach" was captioned "Eck has been the hottest coaching candidate
# this cycle and is a big coup for TCU": a sports writer's verdict on a hire, a signing or a trade, in our voice, reads as the
# page's own opinion. The facts around it (the record, the title game, the interview) stay.
_VERDICT_RE = re.compile(r"\b(?:is|was|would be|will be|could be|'s|’s)\s+(?:also\s+)?(?:a|an)\s+(?:big|huge|massive|major|monster|"
                         r"significant|real|great|tremendous|definite)\s+(?:coup|win|get|score|steal|splash|upgrade|blow|loss|hit)\b|"
                         r"\bhome[- ]run (?:hire|pick|signing|move|choice)\b|\bslam[- ]dunk (?:hire|pick|choice|move)\b|\bno-brainer\b|"
                         r"\b(?:grand slam|knockout) hire\b", re.I)


# Dec 7, render 615: CBS Sports' "Has being the NFL's highest-paid kicker changed Cowboys' Brandon Aubrey?" was captioned "It is
# undeniable that Dallas Cowboys kicker Brandon Aubrey is one of the NFL's best at what he does.": a writer's certainty about a
# judgment ("it is undeniable", "make no mistake", "there's no denying") is the column's voice, never a fact in ours
_CERTAINTY_RE = re.compile(r"(?:it is|it's|it’s) (?:undeniable|unquestionable|indisputable|beyond (?:doubt|dispute)|no secret)\b|"
                           r"there(?: is|'s|’s) no (?:denying|doubt(?:ing)?|question|disputing)\b|make no mistake\b|"
                           r"(?:no doubt about it|without (?:a|any) doubt|undeniably|unquestionably|indisputably|"
                           r"it goes without saying|let(?:'s|’s| us) be (?:clear|honest|real))\b", re.I)


# Dec 1, render 431: the Fort Worth Report's "Fort Worth ISD teen starts nonprofit collecting used shoes for people in need"
# was captioned with the profile's own prose ("finding extra hours in the day is something of an art form", "the effort is
# worth it, especially when it means making a difference in someone else's life") and never said what the nonprofit does
# Dec 11, render 749: CBS News Texas's "Denton Guyer high school football team to face North Crowley in semifinal of UIL playoffs"
# was captioned with the feature's "It's an exciting time for the program and the community.": a reporter's word for how a
# moment feels, told in our voice, is a mood, not a fact; the facts around it (the semifinal, the first since 2022) stay
_FEATURE_PROSE_RE = re.compile(r"\bsomething of an art form\b|\b(?:the|all the|that) (?:effort|work|hard work|sacrifice) (?:is|was) "
                               r"(?:well )?worth it\b|\bmak(?:e|es|ing) a difference in (?:someone|somebody|others|other people)(?:'s|’s)? "
                               r"(?:else(?:'s|’s) )?li(?:fe|ves)\b|\bhas a full (?:schedule|plate)\b|\bwears many hats\b|"
                               r"\bno stranger to\b|\bnever (?:one|the type) to\b|"
                               r"^(?:it(?:'s|’s| is| was)|this is|what) an? (?:(?:very|truly|really|incredibly) )?(?:exciting|special|thrilling|"
                               r"great|wonderful|emotional|surreal) (?:time|moment|day|week|season|night|stretch)\b", re.I)


# Dec 1, render 447: NBC 5's AMBER Alert for a missing Plano girl lost "If you see her or have info, call 911 and reference
# 26-240517." to the second-person rule: police asking readers to call is the point of a missing-person or wanted post
_TIP_LINE_RE = re.compile(r"\b(?:call|contact|text|report|reach|notify)\b.{0,50}?(?:\b911\b|\bpolice\b|\bcrime stoppers\b|\btip ?line\b|"
                          r"\bsheriff\b|\bdetectives?\b|\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4})", re.I)
_TIP_ASK_RE = re.compile(r"\b(?:see|seen|sees|spot|spots|know|knows|have (?:any )?info(?:rmation)?|information|whereabouts|"
                         r"recogni[sz]e)\b", re.I)


def tip_line(sentence: str) -> bool:
    """'If you see her or have info, call 911': a tip line for a missing or wanted person, the one second-person sentence news keeps."""
    return bool(_TIP_LINE_RE.search(sentence or "") and _TIP_ASK_RE.search(sentence or ""))


# Dec 12, render 804: NBC 5's "Amber Alert issued for missing teen from Pilot Point" ended its caption on where Chloe Aviles
# was last seen: the four-sentence cap left out the alert's own ask, "People are urged to call 911 if they see the teen or
# know of her whereabouts.", the line a missing-person post exists for. A missing person's tip line comes along past the
# cap; never once the person is found or the alert is called off, when a leftover "call 911 if you see her" is wrong
_ALERT_OVER_RE = re.compile(r"\b(?:found|located)\b(?:\s+[\w'’-]+){0,3}?\s+(?:safe(?:ly)?|alive|dead|deceased|unharmed)\b|"
                            r"\b(?:safely|been) (?:found|located)\b|\bfound (?:her|him|them|the (?:teen|girl|boy|child|man|woman))\b|"
                            r"\b(?:alert|search)\s+(?:has been|had been|was|is)\s+(?:canceled|cancelled|discontinued|called off|"
                            r"lifted|deactivated|suspended)\b|"
                            r"\b(?:canceled|cancelled|discontinued|deactivated|called off)\s+the\s+(?:\w+\s+)?alert\b|"
                            r"\b(?:remains|body) (?:were|was) (?:found|recovered|identified)\b", re.I)


def _missing_person_tip(story: Story, pool: list[str]) -> str:
    """The tip line of a missing person's story that the caption's cap left out ('People are urged to call 911 if they see
    the teen ...'), or '' (render 804)."""
    from .images.subject import missing_person
    if (any(tip_line(s) for s in pool) or not missing_person(story.title or "")
            or _ALERT_OVER_RE.search(f"{story.title or ''} {story.summary or ''}")):
        return ""
    return next((s for s in _sentences(story.summary or "", max_n=8, title=story.title or "") if tip_line(s) and s not in pool), "")


# Nov 30, render 417: the Fort Worth Report's Sikh parade story came with lines read at the temple, unquoted in the page text:
# "The Lord listened to the cries of humanity and sent Guru Nanak to this world. With his teachings, Guru Nanak established
# righteousness upon four pillars ...": in our caption a faith's words read as the page's own claims
_FAITH_CLAIM_RE = re.compile(r"\b(?:the Lord|God|Allah|the Almighty|Waheguru|Jesus|Christ)\s+(?:\w+\s+){0,3}?(?:listened|sent|created|"
                             r"blessed|chose|willed|spoke|commanded|heard|gave|made|loves|wants|forgives|saved)\b|"
                             r"\brighteousness\b|\beternal life\b|\bsalvation\b(?!\s+army)|\bthe cries of humanity\b", re.I)   # not The Salvation Army


_RELEASE_TODAY_RE = re.compile(r"\btoday announced\b|\bannounced today\b(?!['’])")


# the day a thing happened, by its weekday or its date ("on Wednesday evening", "Dec. 9"); never "Black Friday" or "Cyber
# Monday", which are names
_DAY_NAMED_RE = re.compile(r"(?<!Black )(?<!Cyber )(?<!Good )(?<!Super )\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|"
                           r"Sunday)\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? \d{1,2}\b")


def _fuller_than_dek(out: list[str], part: str, title: str, raw_first: str) -> bool:
    """Is `part`, about to go as a repeat of the caption's only sentence, the lede that names what a vague dek did not? Only
    a dek alone in the caption (the summary's first sentence) that shares no word with the headline gives way, and only to
    a sentence that does (the words `checks.off_subject` reads: never "Fort Worth" or "city" alone)."""
    if not title or len(out) != 1 or re.sub(r"\W+", " ", out[0]).strip().lower() != raw_first:
        return False
    # Dec 10, render 717: CBS News Texas's dek "Three people were hospitalized after an explosion at a Dallas apartment
    # building where crews were working." kept the caption and its lede, "... at an apartment building in Dallas on Wednesday
    # evening, officials said.", went as its repeat: the post went out the next morning with only "just before 5 p.m." to say
    # when. The lede that names the day takes the place of a dek that does not
    if _DAY_NAMED_RE.search(part) and not _DAY_NAMED_RE.search(out[0]):
        return True
    from .checks import off_subject
    return bool(off_subject(out[0], title)) and not off_subject(part, title)


# Dec 11, render 779: CBS News Texas's dek "The shooting was reported in the 500 block of Joy Drive." opened the caption of
# "Adult, teen hospitalized after White Settlement shooting, authorities say", ahead of the lede ("An adult and a teenager were
# hospitalized ..."), and the article's own "The shooting was reported around 7:15 p.m. in the 500 block of Joy Drive." went as
# its repeat: the caption said "the shooting" before it said what happened, and lost the time. The sentence that says every
# word of the dek, in order, and more is the dek in fuller words: it takes the dek's place, after the lede
def _says_dek_fuller(out: list[str], part: str, raw_first: str) -> bool:
    """`part` holds every word of the caption's dek, in order, and more, and repeats nothing else we keep."""
    if not out or re.sub(r"\W+", " ", out[0]).strip().lower() != raw_first:
        return False
    dek, words = re.findall(r"\w+", out[0].lower()), re.findall(r"\w+", part.lower())
    rest = iter(words)
    if len(words) <= len(dek) or words[:2] != dek[:2] or "…" in part or "..." in part or not all(w in rest for w in dek):
        return False                     # "The Astros announced last A longtime fixture ..." is a cut page glued to the dek
    return not any(_similar(part, prev) or shared_run(prev, part) or _adds_nothing(part, prev) for prev in out[1:])


# Dec 12, render 782: FOX 4's dek "Police were called to Chisholm Trail High School in Fort Worth on Friday afternoon because of a
# report about a gun on campus." opened the caption of "Student arrested for bringing gun to Chisholm Trail High School", and the
# lede, "A student was arrested after police found a gun on the Chisholm Trail High School campus in Fort Worth on Friday
# afternoon.", went as its repeat: the caption never said anyone was arrested. Of two sentences that say the same thing, the one
# that names every word of the headline the dek names, and more of them, says what happened: it takes the dek's place
def _names_more_of_headline(out: list[str], part: str, title: str, raw_first: str) -> bool:
    """`part`, about to go as a repeat of the caption's only sentence (the feed's dek), names the headline's words the dek
    names and more of them (the words `checks.off_subject` reads, by stem: "arrested" is the headline's "arrested")."""
    if not title or len(out) != 1 or re.sub(r"\W+", " ", out[0]).strip().lower() != raw_first or "…" in part or "..." in part:
        return False
    if _DAY_NAMED_RE.search(out[0]) and not _DAY_NAMED_RE.search(part):
        return False             # the dek's "Nov. 23" or "Wednesday" is the story's when, and the lede leaves it out
    if raw_first in re.sub(r"\W+", " ", part).strip().lower():
        return False             # "Gaming News Tech ... says <the dek>": the page's chrome glued to the dek, not a lede
    from .checks import _stem, _words
    head = {_stem(w) for w in _words(title)}
    dek, lede = head & {_stem(w) for w in _words(out[0])}, head & {_stem(w) for w in _words(part)}
    return bool(dek) and dek < lede


# Dec 13, render 831: the Fort Worth Report's dek "The college revisited a software contract after a legal review found the
# November tally fell short of the required votes." opened the caption of "Tarrant County College trustees redo $30M contract
# vote to fix error", and the sentence that says what the trustees did, "Trustees took a new vote and approved the contract 6-0
# on Dec. 10, ... after a legal review found the Nov. 19 tally did not meet approval requirements.", came fifth, the spare a
# caption of four lets go: the post ended "But they were one vote short." and never said the contract passed. A later sentence
# that says seven of the dek's own words in a row again ("the Nov. 19 tally" is "the November tally"; a run of names such as
# "Communities In Schools of Greater Tarrant County" is not the dek's words), gives every name the dek gives and the day,
# which the dek does not, and can open a caption is the dek in fuller words, wherever it comes: it takes the dek's place.
# "Tuesday marked the last commissioners court meeting under a Republican majority ..." is not "Alisa Simmons and Roderick
# Miles Jr. exited the dais before the vote at the last commissioners court meeting under a Republican majority.", and "She
# was part of about 100 volunteers packing food bags Wednesday at ..." cannot open
_MONTH_DAY_RE = re.compile(r"\b(January|February|March|April|May|June|July|August|September|October|November|December|"
                           r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\b\.?(?:\s+\d{1,2}(?:st|nd|rd|th)?\b)?")
_MONTH_NAMES = {m[:3].lower(): m.lower() for m in ("January", "February", "March", "April", "May", "June", "July", "August",
                                                   "September", "October", "November", "December")}


def _month_words(s: str) -> str:
    """"the Nov. 19 tally" reads "the November tally": a date is its month when two sentences are compared word for word."""
    return _MONTH_DAY_RE.sub(lambda m: _MONTH_NAMES[m.group(1)[:3].lower()], s or "")


def _plain_words(s: str) -> str:
    """A sentence's own words, lowercased: its names left out ("Veronica Chavez Law"), a date read as its month."""
    words = re.findall(r"[A-Za-z0-9’'-]+", _month_words(s))
    return " ".join(w.lower() for i, w in enumerate(words) if not i or not w[:1].isupper())


def _word_set(s: str, names_only: bool = False) -> set[str]:
    """A sentence's words, lowercased and without a possessive's "'s" ("O'Hare's" is "o'hare"); with `names_only`, only
    its capitalized words past the first, a month not among them."""
    words = re.findall(r"[A-Za-z0-9’'-]+", _month_words(s))
    return {re.sub(r"[’']s$", "", w.lower()) for i, w in enumerate(words) if not names_only or (i and w[:1].isupper())}


# Dec 20, render 1086: ESPN's dek "Cowboys wide receiver George Pickens was disciplined for off-field issues as he was kept off
# the field for the first series Sunday against the Rams." opened the caption of "Source: Cowboys' Pickens benched for 1st
# series for disciplinary reasons", and the lede that says it with its source ("For the second time in as many seasons, ...
# was disciplined for off-field issues, according to a source, as he was kept off the field ...", 231 characters) went for its
# length: the caption told a reported claim as fact, then "The source said recently ..." with no source before it. The dek's
# claim said again with the attribution the dek left out may run 40 characters long, and it takes the dek's place
_ATTRIBUTED_RE = re.compile(r"\baccording to\b|\b(?:a|one|two|three|several|multiple|league|team) sources?\b|"
                            r"\bsources? (?:said|say|says|told|confirmed)\b|\b(?:said|says|told)\b", re.I)


def _attributes_dek(out: list[str], part: str, raw_first: str) -> bool:
    """`part` says the caption's only sentence, the feed's dek, again (nine in ten of its words) with an attribution the dek
    does not give ("according to a source", "police said") (render 1086). A sentence that only opens on the dek's words ("The
    former Texas high school coaching legend ... takes over in Waco ...") says something else."""
    if len(out) != 1 or re.sub(r"\W+", " ", out[0]).strip().lower() != raw_first or "…" in part or "..." in part:
        return False
    if _ATTRIBUTED_RE.search(out[0]) or not _ATTRIBUTED_RE.search(part):
        return False
    dek = _content_stems(out[0])
    return len(dek) >= 4 and len(dek & _content_stems(part)) >= 0.9 * len(dek)


def _dek_with_its_day(out: list[str], part: str, raw_first: str) -> bool:
    """`part` says seven of the caption's dek's own words in a row again (names left out, a date read as its month), names
    the day the dek does not and every name it gives, can open a caption, and repeats none of the other sentences kept."""
    if not out or re.sub(r"\W+", " ", out[0]).strip().lower() != raw_first or "…" in part or "..." in part:
        return False
    if not _DAY_NAMED_RE.search(part) or _DAY_NAMED_RE.search(out[0]) or not shared_run(_plain_words(out[0]), _plain_words(part)):
        return False
    if not _word_set(out[0], names_only=True) <= _word_set(part):
        return False                     # "Tuesday marked the last commissioners court meeting ..." drops Simmons and Miles
    if (_LEANING_OPENER_RE.match(part) or _PRONOUN_OPENER_RE.match(part) or _DEFINITE_OPENER_RE.match(part)
            or _BACKREF_OPENER_RE.match(part) or _ITEMS_OPENER_RE.match(part) or _ADDITIVE_OPENER_RE.match(part)
            or _DANGLING_RE.search(part)):
        return False                     # it opens the caption: "She was part of about 100 volunteers ..." cannot
    money = {m.lower().replace(" ", "") for m in _MONEY_RE.findall(part)}
    terms = sentence_terms(part)
    return not any(_similar(part, prev) or shared_run(prev, part) or _adds_nothing(part, prev)
                   or money & {m.lower().replace(" ", "") for m in _MONEY_RE.findall(prev)} or terms & sentence_terms(prev)
                   for prev in out[1:])


# Dec 23, render 1181: WFAA's dek "Dallas Stars scoring leader Jason Robertson left Tuesday night’s game against Calgary late in
# the first period with a lower-body injury." opened the caption of "Stars scoring leader Jason Robertson leaves game vs.
# Calgary with lower-body injury", and the AP lede that says it again with the result ("... left Tuesday night's 5-2 win over
# Calgary late in the first period ...") went as its repeat: the post never said the Stars won. The dek again, with the score
# it leaves out, takes the dek's place, as the dek with its day does (render 831)
def _dek_with_its_score(out: list[str], part: str, raw_first: str) -> bool:
    """`part` says seven of the dek's own words in a row again, gives a score ("5-2") the dek does not, names everyone the
    dek names, can open a caption, and repeats none of the other sentences kept."""
    from .filters import _SCORE_RE
    if not out or re.sub(r"\W+", " ", out[0]).strip().lower() != raw_first or "…" in part or "..." in part:
        return False
    if not _SCORE_RE.search(part) or _SCORE_RE.search(out[0]) or not shared_run(_plain_words(out[0]), _plain_words(part)):
        return False
    if not _word_set(out[0], names_only=True) <= _word_set(part):
        return False
    if (_LEANING_OPENER_RE.match(part) or _PRONOUN_OPENER_RE.match(part) or _DEFINITE_OPENER_RE.match(part)
            or _BACKREF_OPENER_RE.match(part) or _ITEMS_OPENER_RE.match(part) or _ADDITIVE_OPENER_RE.match(part)
            or _DANGLING_RE.search(part)):
        return False
    return not any(_similar(part, prev) or shared_run(prev, part) or _adds_nothing(part, prev) for prev in out[1:])


# Dec 13, render 815: CBS News Texas's dek "Don Huffines was appointed by Governor Greg Abbott over the summer and was sworn in
# on August 1. He lost to Sarah Eckhardt during the November election." opened the caption of "Eckhardt, Huffines butt heads
# over rule changes that save Texans money, but cost billions in state revenues", ahead of the lede that says what the headline
# says ("Comptroller-elect Sarah Eckhardt, D-Texas, has criticized the outgoing Comptroller, Don Huffines, R-Texas, for adopting
# new rules that ... will cost the state billions of dollars in general revenues."): the post opened on months-old background.
# Sentences that share nothing with the headline but its names, ahead of one that gives those names as fully as they do and
# says what the headline says (three of its other words), are background: the news opens, what came after it follows, and the
# background goes last
def _news_after_background(out: list[str], title: str) -> int | None:
    """The place of the first sentence that says what the headline says, when every sentence ahead of it shares only the
    headline's names with it ("He lost to Sarah Eckhardt ...") and it names each of those people as fully as they do."""
    if not title or len(out) < 2 or _title_case(title):
        return None
    words = re.findall(r"[A-Za-z][\w’'-]*", title)

    def is_name(w: str) -> bool:                  # "Eckhardt", capitalized inside a sentence; never "Shooting" or "Police"
        return w[:1].isupper() and any(re.search(r"\S\s+" + re.escape(w) + r"\b", s) for s in out)
    names = {w for w in words if len(w) > 2 and is_name(w)}
    common = {re.sub(r"([b-df-hj-np-tv-z])\1$", r"\1", w) for w in _content_stems(" ".join(w for w in words if w not in names))}
    if not names or len(common) < 3:
        return None

    def shared_words(s: str) -> set[str]:     # "dropped" is the headline's "drops", "revenue" its "revenues"
        own = {re.sub(r"([b-df-hj-np-tv-z])\1$", r"\1", w) for w in _content_stems(s)}
        return {h for h in common if any(len(min(h, w, key=len)) >= 4 and (w.startswith(h) or h.startswith(w)) or w == h
                                         for w in own)}
    for k, s in enumerate(out):
        shared = shared_words(s)
        if not k:
            if shared or not any(re.search(r"\b" + re.escape(n) + r"\b", s) for n in names):
                return None                       # the first sentence says part of the headline, or names none of its people
            continue
        if len(shared) >= 3:
            for n in names:                       # "Sarah Eckhardt" ahead goes as "Sarah Eckhardt" in the lede, never "Eckhardt"
                for m in re.finditer(r"(?:\b([A-Z][a-z]+)\s+)?\b" + re.escape(n) + r"\b", " ".join(out[:k])):
                    if not re.search(r"\b" + re.escape(f"{m.group(1)} {n}" if m.group(1) else n) + r"\b", s):
                        return None
            return k
        if shared:
            return None                           # a sentence in between says part of the headline: the order stands
    return None


# Dec 6, render 576: NBC 5's "2 teens arrested, victims injured after Arlington attempted robbery and shooting" opened "Two
# 17-year-olds in Dallas are facing charges related to an attempted robbery turned shooting in Dallas that left at least one
# person injured." and then sent Arlington officers to a parking lot on S. Cooper Street: a sentence that puts the headline's
# incident in another of the region's cities than the one the headline names is the article's slip, never a fact we post
_INCIDENT_STEMS = ("shooting", "stabbing", "robbery", "homicide", "murder", "crash", "wreck", "collision", "fire", "blaze",
                   "explosion", "carjacking", "burglary", "assault", "standoff", "chase", "pursuit", "attack", "rollover")
_INCIDENT_IN_RE = re.compile(r"\b(" + "|".join(_INCIDENT_STEMS) + r")s?\s+(?:(?:that|which)\s+(?:occurred|happened|took place)\s+)?"
                             r"(?:in|near)\s+((?:[A-Z][a-z]+)(?:\s+[A-Z][a-z]+){0,2})\b")
# Jan 1, render 1519: WFAA's "<suburb> man charged with murder after deadly crash, police say" lost the feed's only sentence,
# which put the crash after a police chase in a neighboring city, and the text card went out with its caption repeating the
# card word for word. A city named as a person's home ("<city> man", "<city> woman") says where the person lives, never
# where the incident was: only a city the headline sets the incident in ("Arlington shooting", "crash in Plano") is its place
_HOMETOWN_NOUN = (r"(?:man|men|woman|women|teens?|teenagers?|boys?|girls?|couple|residents?|mother|mom|father|dad|family|"
                  r"students?|natives?|grandmother|grandfather|toddler|child|children|kids?|brothers|sisters|pastor|coach|"
                  r"teacher|officer|firefighter|veteran|driver)")


def misplaced_incident(sentence: str, title: str) -> bool:
    """The headline sets its incident in one of the region's cities and the sentence puts that incident in another."""
    from .filters import _NON_TARRANT_PLACES, _TARRANT_PLACES
    region = tuple(p for p in _TARRANT_PLACES + _NON_TARRANT_PLACES if p not in ("tarrant", "fair park"))
    low_title = (title or "").lower()
    home = {p for p in region if re.search(r"\b" + re.escape(p) + r"\b(?!\s+" + _HOMETOWN_NOUN + r"\b)", low_title)}
    if not home:
        return False
    for m in _INCIDENT_IN_RE.finditer(sentence or ""):
        if not re.search(r"\b" + m.group(1) + r"s?\b", low_title):
            continue                                  # another incident than the headline's: "wanted for a shooting in Dallas"
        place = m.group(2).lower()
        named = next((p for p in region if place == p or place.startswith(p + " ")), None)
        if named and named not in home and not any(named in h or h in named for h in home):
            return True
    return False


# Dec 7, render 616: The Hollywood Reporter's feed glued its dek to the article's first sentence with no period ("The singer earns
# her sixth nomination and the fifth in the category for her song in 'Toy Story 5' Taylor Swift has earned yet another Golden
# Globe nomination."), and the caption was that run-on. Where a quoted title ('Toy Story 5', not a possessive such as Rangers')
# is followed by the headline's own lead name opening a clause ("... 'Toy Story 5' Taylor Swift has ..."), with no sentence
# ended before it, the dek ended at the quote.
_DEK_QUOTE = r"(?:^|\s)[‘'“\"][^‘'“\"’”\n]{1,80}[’'”\"]"


def unglue_dek(text: str, title: str) -> str:
    lead: list[str] = []
    for tok in (title or "").split()[:4]:
        tok = tok.strip("‘’'\"“”:,")
        if not tok or not tok[0].isupper():
            break
        lead.append(re.sub(r"(?:'s|’s)$", "", tok))
    head = (text or "")[:600]
    for k in (3, 2):
        if len(lead) < k:
            continue
        m = re.search(_DEK_QUOTE + r"(?=\s+" + re.escape(" ".join(lead[:k])) + r"\s+[a-z])", head)
        if m and m.end() > 30 and not re.search(r"[.!?][’'”\"]?\s", head[:m.end() + 1]):    # "Doomsday." already ended it
            return f"{text[:m.end()]}.{text[m.end():]}"
    return text


# Dec 12, render 803: NBC 5's "Dallas Marathon runners enjoy warm weather Saturday before cold front" closed its caption on
# "For some, though, the best part of race day wasn't the weather or crossing the finish line.": the four-sentence cap left
# out the answer the article gives next ("It was the people cheering them on."), and the post ended on a tease. A sentence
# that says what the best part, the real story or the biggest surprise was not sets up the sentence after it
_SETUP_RE = re.compile(r"\bthe\s+(?:[\w’'-]+\s+){0,2}?(?:best|biggest|greatest|real|true|highlight|favou?rite|hardest|toughest|"
                       r"secret|surprise)\b[^.!?]*?\b(?:was|is|were|are)(?:n[’']t|\s+not)\b"
                       r"|^what\b[^.!?]*?\b(?:was|is)(?:n[’']t|\s+not)\b", re.I)
# ... and the answer opens on "It was", "It's" or "They were" ("It is unclear ..." answers nothing)
_PAYOFF_RE = re.compile(r"(?:(?:instead|rather)\s*,?\s+)?(?:it|they)\s*(?:was|is|were|are|[’']s|[’']re)\b"
                        r"(?!\s+(?:not|unclear|unknown|still|also|too)\b)", re.I)
# Dec 20, render 1084: FOX 4's "Man dead after two men pull guns during east Fort Worth altercation, police say" closed its
# caption on "At some point, one man produced a gun.": the four-sentence cap left out the next sentence ("The other man also
# pulled out a gun and shot the first man at least once, police said."), and the post read as if the man who drew first had
# fired, when he was the one shot. A sentence that opens on a step of a scene ("At some point", "At one point", "That's when",
# "Moments later") is half of what happened when the sentence after it goes on with the same scene (the other man, he, she,
# they, then, also): the two go together, or the step goes, and the caption never stops halfway through what happened
_STEP_RE = re.compile(r"^(?:at\s+(?:some|one|that)\s+point|that[’']s\s+when|suddenly|(?:moments|seconds)\s+later)\b", re.I)
_NEXT_BEAT_RE = re.compile(r"^(?:the\s+(?:other|second|first)\b|another\b|(?:he|she|they)\b|then\b|in\s+response\b|"
                           r"(?:[\w’'-]+\s+){1,3}(?:also|then)\b)", re.I)


# Dec 13, render 834: the Fort Worth Report's "West siders anticipate restaurant’s opening" (Duong DeVille's soft opening in
# White Settlement) closed its caption on a scene's back-and-forth, "“Your hair,” Tran’s public relations agent said. “It’s
# the best I can do,” Tran said.", and the sentence that says why the west side waited ("The restaurant, on Interstate 820
# south of White Settlement Road, has been one of the area’s most awaited openings of the year.") never made it in. A quoted
# line that answers, or is answered by, another speaker's quoted line right beside it is dialogue from a scene: each line
# needs the other and the scene to be understood, and neither says the news. Both go. One speaker's quotes in a row ("“We’re
# thrilled,” Parker said. “This is a big day,” she said.") are not an exchange, and a quote with more after its attribution
# ("..., Parker said during a news conference Friday.") is not a bare line
# Dec 23, render 1181: WFAA's (the AP's) Robertson story ended its caption on "“We just have to see what the extent is.”": the
# sentence before it in the article, "“There's something there,” Gulutzan said.", was too short to keep, and the quote went on
# without anyone saying it, after a sentence about Robertson's last shift. A sentence that is one quotation and nothing else
# is kept only right after the sentence before it in the article, the one that says who speaks
_BARE_QUOTE_RE = re.compile(r"^[“\"][^“”\"]{3,}[”\"]$")
_SAID_VERB = r"(?:said|says|asked|asks|replied|replies|answered|added|shouted|joked|quipped|told reporters)"
_QUOTED_LINE_RE = re.compile(r"^[“\"][^“”\"]{1,200}[”\"]\s+(?:" + _SAID_VERB + r"\s+(?P<who1>[^.!?“”\"]{2,80})"
                             r"|(?P<who2>[^.!?“”\"]{2,80}?)\s+" + _SAID_VERB + r")\.$")
_SPEAKER_PRONOUNS = {"he", "she", "they", "i", "we"}


def _quoted_line_speaker(part: str) -> str:
    """Who speaks a sentence that is one quotation and its bare attribution ("“Your hair,” Tran’s public relations agent
    said." is "tran’s public relations agent"), lowercased; "" for any other sentence."""
    m = _QUOTED_LINE_RE.match(part or "")
    return (m.group("who1") or m.group("who2")).strip().lower() if m else ""


def _same_speaker(a: str, b: str) -> bool:
    """"Tran" is "Hao Tran", and "she" may be either; "Tran’s public relations agent" is someone else."""
    return a == b or a in _SPEAKER_PRONOUNS or b in _SPEAKER_PRONOUNS or a.split()[-1] == b.split()[-1]


def _in_exchange(merged: list[str], k: int) -> bool:
    """`merged[k]` is a quoted line, and the sentence right before or after it is another speaker's quoted line."""
    who = _quoted_line_speaker(merged[k])
    return bool(who) and any(0 <= j < len(merged) and (other := _quoted_line_speaker(merged[j])) and not _same_speaker(who, other)
                             for j in (k - 1, k + 1))


# Dec 14, render 859: CBS News Texas's "Third DWI-related arrest leads to murder charge in Fort Worth after deadly head-on crash"
# came with its page's closing line as the dek ("As of publication, the driver has not been identified. A man is facing a murder
# charge ..."), and the caption opened on it: which driver? A note that someone has not been identified, named or released (as of
# publication) closes a story; it never leads one. Later in a caption it stays
_UNIDENTIFIED_NOTE_RE = re.compile(
    r"^(?:As of (?:publication|press time|this (?:writing|report)),?\s+)?(?:[\w'’-]+\s+){1,4}?(?:has|have|had) (?:still )?not "
    r"(?:yet )?been (?:publicly )?(?:identified|named|released)(?:\s+as of (?:publication|press time|this (?:writing|report)))?\.$")
# the other side's short denial ("ICE denies the protests.", "The district disputes those claims."): under the six-word floor,
# but it answers the claim just before it and goes with it (render 883)
_SHORT_DENIAL_RE = re.compile(
    r"^[A-Z][\w.&'’-]*(?:\s+[\w.&'’-]+){0,4}?\s+(?:denies|deny|denied|disputes|dispute|disputed|rejects|reject|rejected)\s+"
    r"(?:the\s+|those\s+|these\s+|any\s+|all\s+|such\s+)?(?:claims?|allegations?|accusations?|protests?|reports?|charges?|"
    r"wrongdoing|it|them)\.$")


# a light verb and its particle ("got out", "made it back") say how, not what: the dek's nouns and the rest carry it
_LIGHT_STEMS = {"got", "get", "gett", "out", "made", "make", "took", "take", "went", "came", "come", "put", "back", "off", "away"}


# Dec 25, render 1288: ESPN's dek "Cowboys coach Brian Schottenheimer said the team left a packet of scout team cards inside
# Ford Field, not their game plan, ..." came ahead of the article's "FRISCO, Texas -- No, the Dallas Cowboys did not leave their
# game plan inside Ford Center after practice Wednesday.", and the article says Ford Center twice (the Cowboys' indoor practice
# home, where the Frisco Bowl was played) and Ford Field (the Lions' stadium in Detroit) never: the caption named the place both
# ways. The outlet's dek is a producer's summary and the article is the reporter's own: a dek that names a place the article
# names otherwise ("Ford Field" against "Ford Center", "Globe Life Park" against "Globe Life Field") goes, and the article's
# sentences carry the caption
_PLACE_NAME_RE = re.compile(r"\b((?:[A-Z][\w&'’.-]*\s+){0,2}[A-Z][\w&'’.-]*)\s+(Stadium|Field|Center|Centre|Arena|Park|Ballpark|"
                            r"Coliseum|Dome|Speedway|Pavilion|Amphitheater|Amphitheatre|Theater|Theatre|Hall|Complex|Fieldhouse)\b")


def dek_misnames_place(dek: str, article: str) -> bool:
    """The dek names a place ("Ford Field") that the article never names, while the article names the same place's other
    kind ("Ford Center") (render 1288)."""
    for m in _PLACE_NAME_RE.finditer(dek or ""):
        head, kind = m.group(1).split()[-1], m.group(2)
        if re.search(rf"\b{re.escape(head)}\s+{kind}\b", article or ""):
            continue                                  # the article names it the same way
        if any(o.group(1).split()[-1] == head and o.group(2) != kind for o in _PLACE_NAME_RE.finditer(article or "")):
            return True
    return False


def _dek_said_again(out: list[str], raw_first: str) -> bool:
    """The caption's dek (the feed's first sentence) ahead of two or more sentences that between them say every content word
    of it again (a light verb such as "got out" aside), one of them two or more of its words: "The man's wife got out of the
    home safely." ahead of "A 55-year-old man ... at a Mansfield home" and "... his wife, who managed to leave safely"."""
    if len(out) < 3 or re.sub(r"\W+", " ", out[0]).strip().lower() != raw_first:
        return False
    dek = _act_stems(out[0]) - _LIGHT_STEMS
    later = [_act_stems(s) for s in out[1:]]
    return len(dek) >= 2 and dek <= set().union(*later) and any(len(dek & s) >= 2 for s in later)


# Dec 21, render 1123: the Fort Worth Report's dek "SGS Supper Club purchased the historic Fort Worth Stockyards venue in
# December 2025." came ahead of "SGS Supper Club — owned by Sheridan, David Glasser and Dan Schryer — bought the 113-year-old
# theater in December 2025 with plans of ...": the same sale in another verb, and the caption told it twice. A purchase is
# one act whichever word tells it
_SAME_ACT_STEMS = {"bought": "purchas", "buy": "purchas", "buys": "purchas", "buying": "purchas", "purchase": "purchas",
                   "acquir": "purchas", "acquire": "purchas", "acquisition": "purchas"}


def _act_stems(text: str) -> set[str]:
    return {_SAME_ACT_STEMS.get(s, s) for s in _content_stems(text)}


# Dec 21, render 1133: WFAA's "The voice behind it: Brad Sham’s 1,000-game journey" was captioned "As Brad Sham approaches his
# 1,000th game as the voice of the Dallas Cowboys, he reflects on a storied career filled with iconic calls. In Super Bowl
# XXVII, Troy Aikman connected with Michael Irvin not once but twice for touchdowns in the second quarter. On that picture-
# perfect day in Pasadena, California, Irvin’s routes and Aikman’s ball placement made it look easy. So did the voice
# describing it.": after the news, the feature's flashback (a game in January 1993, told as a scene) took the caption. Once
# the caption has its news, a sentence that opens on a day ten or more years ago ("In Super Bowl XXVII", "In 1993", "Back in
# 2006", "On that picture-perfect day") ends it: what follows is the feature's scene, not the news
_FLASHBACK_OPEN_RE = re.compile(
    r"^(?:Back in|In|On|During|Throughout)\s+(?:(?:the\s+)?(?:spring|summer|fall|autumn|winter|early|late|mid-?)\s*(?:of\s+)?)?"
    r"(?P<year>(?:19|20)\d\d)\b(?!\s*(?:percent|%|-\d))|"
    r"^(?:In|During|At|After|Before)\s+Super Bowl\s+(?P<sb>[IVXL]+)\b|"
    r"^(?:On|In|During)\s+that\s+(?:[\w-]+\s+){0,2}?(?:day|night|afternoon|evening|morning|Sunday|Saturday|game|season)\b")
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50}


def _roman(numeral: str) -> int:
    values = [_ROMAN[c] for c in numeral.upper()]
    return sum(-v if i + 1 < len(values) and v < values[i + 1] else v for i, v in enumerate(values))


def flashback_opener(sentence: str, year_now: int | None = None) -> bool:
    """'In Super Bowl XXVII, Troy Aikman connected with Michael Irvin ...', 'In 1993, ...', 'Back in 2006, ...', 'On that
    picture-perfect day in Pasadena, ...': a sentence that opens a scene ten or more years old (render 1133). A recent year
    ('In 2025, voters approved ...') and a day still to come ('On that day, roads will close') are not."""
    m = _FLASHBACK_OPEN_RE.match(sentence or "")
    if not m:
        return False
    year_now = year_now or datetime.now().year
    if m.group("year"):
        return int(m.group("year")) <= year_now - 10
    if m.group("sb"):
        return _roman(m.group("sb")) <= (year_now - 1966) - 10     # Super Bowl LX was played in February 2026
    return not re.search(r"\b(?:will|would|is|are|plans?|set to)\b", sentence)



# Jan 2, render 1553: CBS Sports's "CJ Carr shakes off adversity to lead Notre Dame past Iowa in College Football Playoff" was
# captioned with its dek and then the article's narrative lede, "There was a moment at the beginning of the second half that
# could have broken Notre Dame.", and the scene it set up (the pass, "an ill-advised decision", the interception returned for a
# touchdown): the caption ended on the other team's score, in the writer's voice. A sentence that announces a moment that could
# have turned the story ("There was a moment ... that could have ...", "There came a point when it might have ...") is the
# writer's suspense: the story turns into a scene there, and the caption ends before it (a person the headline names is not
# fetched from the scene either, `headline_person_sentence`)
_SUSPENSE_LEDE_RE = re.compile(
    r"^(?:(?:And|Then|But) )?there (?:was|were|came) (?:a|an|one|that|this) (?:[\w'’-]+ ){0,2}?"
    r"(?:moment|point|stretch|instant|minute|second|sequence|play|time|juncture|span|snap)s?\b[^.!?]*?\b(?:that|when|where|in which)\b"
    r"[^.!?]*?\b(?:could|might|would|should) (?:easily |well )?(?:have|'ve|’ve)\b", re.I)


def suspense_lede(sentence: str) -> bool:
    """'There was a moment at the beginning of the second half that could have broken Notre Dame.': the writer's suspense,
    where a feature's scene begins (render 1553). 'There was a moment of silence for the victims.', 'There was a time
    limit on the vote.' and 'There was a point of order, and the council could have tabled it.' are not."""
    return bool(_SUSPENSE_LEDE_RE.match(_DATELINE_RE.sub("", (sentence or "").strip()).lstrip(" -–—")))

# Dec 21, render 1134: the Fort Worth Report's "Could bill put high-speed rail back on track? One proposal excludes Fort Worth,
# Arlington" was captioned "A proposed law filed for the 90th Texas Legislature could use state money to advance high-speed rail
# projects. High-speed rail projects in Texas may speed up under a new bill intended to help revitalize the push for fast
# passenger trains across the state.": the dek, then the article's lede saying it again in vaguer words, while the sentence
# that says which bill and where its route runs ("House Bill 270, filed in November by state Rep. John H. Bucy III, D-Austin,
# seeks to connect Dallas, Waco, Austin and San Antonio ...") never came: the editor's note between dek and lede (two
# sentences, 245 characters) had used up the lead window. An editor's note, and the link line after it, take no room in the
# lead; and a lede that shares a run of the dek's words ("high-speed rail projects") and names nothing the dek does not (no
# name, no number) is the dek said again: it goes, and the next sentence follows the dek
_EDITORS_NOTE_RE = re.compile(r"^Editor[’']s note\s*:", re.I)


def _drop_editors_note(text: str) -> str:
    """The editor's note and the outlet's lines right after it (its link line, its sponsor) take no room in the lead; so does
    a series note that comes without its label (render 1195)."""
    parts = _split_sentences(text)
    for i, p in enumerate(parts):
        if _EDITORS_NOTE_RE.match(p) or _COVERAGE_NOTE_RE.search(p.lower().replace("\u2019", "'")):
            gone = [p]
            for q in parts[i + 1:i + 4]:
                if not is_boilerplate(q):
                    break
                gone.append(q)
            for g in gone:
                text = text.replace(g, " ", 1)
            return collapse_ws(text)
    return text


def _shared_content_run(a: str, b: str, n: int = 4, content: int = 3) -> bool:
    """b repeats a run of n words of a, `content` of them content words: "high-speed rail projects"."""
    wa, wb = re.findall(r"[a-z0-9']+", (a or "").lower()), re.findall(r"[a-z0-9']+", (b or "").lower())
    grams = {tuple(wa[i:i + n]) for i in range(len(wa) - n + 1)}
    return any(g in grams and sum(1 for w in g if len(w) > 2 and w not in _SIM_STOP) >= content
               for g in (tuple(wb[i:i + n]) for i in range(len(wb) - n + 1)))


def lede_restates_dek(dek: str, lede: str) -> bool:
    """'High-speed rail projects in Texas may speed up under a new bill ...' after 'A proposed law filed for the 90th Texas
    Legislature could use state money to advance high-speed rail projects.': a run of the dek's words, and no name or number
    the dek does not have (render 1134)."""
    if not _shared_content_run(dek, lede):
        return False
    known = set(re.findall(r"[a-z0-9]+", (dek or "").lower()))
    marks = re.findall(r"\b[A-Z][\w’'-]*|\d[\d,.]*", lede or "")[1:]         # its own first word is capitalized anyway
    return not any(set(re.findall(r"[a-z0-9]+", m.lower())) - known for m in marks)


# Dec 22, render 1160: NBC 5's dek "Steven Hayes survived a deadly tanker crash in North Richland Hills and is now advocating
# for greater emotional support for trauma survivors." opened the caption of "Five years after a fiery North Texas crash,
# survivor opens up about his invisible wounds", and the article's lede came right after it on the same four words ("Steven
# Hayes survived a fiery North Texas crash that left him with permanent burn scars, ..."): two sentences in a row that open the
# same way read as a stutter, and each said something of its own, so neither restatement rule saw it. The lede is the
# article's own sentence and the story carries on from it: the dek goes
def same_opening(dek: str, lede: str, n: int = 4) -> bool:
    """'Steven Hayes survived a deadly tanker crash ...' then 'Steven Hayes survived a fiery North Texas crash ...': the two
    sentences open on the same n words (render 1160)."""
    a = re.findall(r"[a-z0-9’']+", (dek or "").lower())[:n]
    b = re.findall(r"[a-z0-9’']+", (lede or "").lower())[:n]
    return len(a) == n and a == b


# Dec 23, render 1179: FOX 4's dek "DFW Airport expects 261,000 passengers on its busiest holiday travel day Wednesday as a
# North Texas Wind Advisory and U.S. storms threaten flight delays." came ahead of its lede "Dallas Fort Worth International
# Airport is seeing massive crowds on Wednesday for what officials expect to be the single busiest travel day of the holiday
# season.": the airport's full name got past the restatement rules, and the caption called Wednesday the busiest travel day
# twice. A lede that gives the dek's day (night, week, season) the same superlative again, with no number the dek lacks, goes
_SUPERLATIVE_SPAN_RE = re.compile(
    r"\b(busiest|biggest|largest|heaviest|highest|lowest|coldest|hottest|warmest|wettest|driest|snowiest|windiest|deadliest|"
    r"worst)\s+(?:[\w'’-]+\s+){0,3}?(day|night|weekend|week|month|season|year)\b", re.I)


def lede_repeats_superlative(dek: str, lede: str) -> bool:
    """'... its busiest holiday travel day Wednesday ...' then '... the single busiest travel day of the holiday season.'
    (render 1179): the same superlative for the same span, and no number the dek does not have."""
    spans = lambda s: {(m.group(1).lower(), m.group(2).lower()) for m in _SUPERLATIVE_SPAN_RE.finditer(s or "")}
    if not spans(dek) & spans(lede):
        return False
    return not set(re.findall(r"\d[\d,.]*\d|\d", lede or "")) - set(re.findall(r"\d[\d,.]*\d|\d", dek or ""))


# Dec 23, render 1179: NBC 5's (the AP's) "Jason Robertson injured as Dallas Stars beat Flames ahead of Christmas break" lost
# its lede to the length limit ("Jason Robertson scored his team-high 19th goal for Dallas but left late in the first period
# with a lower-body injury before the Stars beat the Calgary Flames 5-2 on Tuesday night in the final game for both teams
# before the NHL’s Christmas break.", 245 characters and no clause to cut), and the caption told the goals and the saves
# without the score, the opponent or the night. A result's sentence that carries the score no kept sentence has yet runs long
def _result_lede_with_score(part: str, out: list[str], title: str) -> bool:
    from .filters import _RESULT_RE, _SCORE_RE
    return bool(title and _RESULT_RE.search(title) and _SCORE_RE.search(part) and not any(_SCORE_RE.search(s) for s in out))


# Dec 23, render 1195: the Fort Worth Report's lede "As the Tarrant Appraisal District prepares to reappraise homes next year
# for the first time since 2024, officials across the county are hopeful that Texas lawmakers will clarify and codify how
# frequently appraisals should be conducted." (235 characters, no clause to cut) went to the length limit, and the caption
# went on "But in 2024, TAD broke ranks ...": initials that nothing in the post spells out. The lede that names in full what
# the sentences after it call by its initials runs long
_INITIALS_RE = re.compile(r"\b[A-Z]{2,6}\b")
_NAME_RUN_RE = re.compile(r"\b[A-Z][\w’'-]*(?:\s+(?:(?:of|and|for|the|at|on|&)\s+)?[A-Z][\w’'-]*)+")


def spells_out_initials(part: str, later: list[str], title: str = "") -> str:
    """The initials a later sentence uses that `part` spells out in full ("Tarrant Appraisal District" for "TAD"), when
    neither the headline nor `part` gives them."""
    have = set(_INITIALS_RE.findall(f"{title} {part}"))
    wanted = {a for s in later for a in _INITIALS_RE.findall(s or "")} - have
    if not wanted:
        return ""
    for m in _NAME_RUN_RE.finditer(part or ""):
        words = [w for w in m.group(0).split() if w[:1].isupper()]
        for i in range(len(words)):
            for j in range(i + 2, len(words) + 1):
                initials = "".join(w[0] for w in words[i:j]).upper()
                if initials in wanted:
                    return initials
    return ""


# Dec 23, render 1185: WFAA's feed gave the AP's lede cut before its closing clause, its semicolon turned into a comma:
# "Cooper Flagg had 29 points, seven rebounds and seven assists a day after celebrating his 20th birthday, Zaccharie Risacher
# scored 20." (the AP: "... his 20th birthday; Zaccharie Risacher scored 20, and the Dallas Mavericks beat the undermanned
# Golden State Warriors missing Stephen Curry 128-118 on Tuesday night."). The caption carried the splice, which runs a
# second player's line into the first and never says whom he scored for. A sentence that ends on a second player's stat line
# after a comma ends before it; a list that goes on ("..., Risacher scored 20 and the Mavericks beat ...") is whole
_STAT_VERB = r"(?:had|scored|added|threw|ran|rushed|caught|made|kicked|hit|stopped|saved|finished with|chipped in|totaled)"
_SPLICED_STAT_RE = re.compile(
    rf"^(?P<head>(?:[A-Z][\w'’.-]*\s+){{1,4}}{_STAT_VERB}\s+\d+\b[^;]*?),\s+(?:[A-Z][\w'’.-]*\s+){{1,3}}{_STAT_VERB}\s+\d+"
    r"(?:\s+(?:points?|rebounds?|assists?|yards?|goals?|saves?|touchdowns?|strikeouts?|hits?|runs?|tackles?|sacks?))?\s*[.!]?\s*$")


def cut_spliced_stat_line(sentence: str) -> str:
    """'Cooper Flagg had 29 points, seven rebounds and seven assists a day after celebrating his 20th birthday, Zaccharie
    Risacher scored 20.' -> 'Cooper Flagg had 29 points, seven rebounds and seven assists a day after celebrating his 20th
    birthday.'"""
    m = _SPLICED_STAT_RE.match(sentence or "")
    return m.group("head").rstrip(" ,") + "." if m else sentence


def _sentences(text: str, max_n: int = 4, limit: int = 220, lead: int = 650, title: str = "",
               published: datetime | None = None) -> list[str]:
    """Complete, boilerplate-free sentences from the lead of an article summary, in order (later paragraphs of a scraped
    page can belong to another item, so only the first `lead` characters are considered). `published` dates the story, so
    that a sentence dating a day still to come is never read as a photo's caption (render 1466)."""
    out: list[str] = []
    text = PLAYER_PLACEHOLDER_RE.sub(" ", collapse_ws(text or ""))     # a video player's placeholder is not the article
    if title:
        text = unglue_dek(text, title)                                 # "... in 'Toy Story 5' Taylor Swift has earned ..." (render 616)
    # Dec 4, render 520: IGN's text opened "as its official release date nears." ahead of the sentence it was cut from ("More
    # previously unseen clips of Avengers: Doomsday are hitting the internet as its official release date nears."); the
    # fragment became the caption's opener, capitalized, and pushed the full sentence out as its repeat. Text that opens on a
    # lowercase word opens mid-sentence: that piece is the tail of a sentence we do not have, never one of ours
    opening = (_split_sentences(text) or [""])[0]
    if _MID_SENTENCE_RE.match(opening) and text.startswith(opening):
        text = text[len(opening):].lstrip()
    text = _DATELINE_RE.sub("", _UPDATED_RE.sub("", collapse_ws(text)))   # datelines and "Updated on: ..." stamps are not sentences
    text = _GAME_LINE_END_RE.sub(r"\1. ", text)    # "... Friday, 7 p.m. CT (ABC) Utah is a lock": the wire's game line ends there
    text = _RELEASE_HEAD_RE.sub("", text, count=1)  # a release's subhead and its "FORT WORTH, TEXAS:" dateline
    whole = _split_sentences(text)                                       # every sentence, past the lead too
    want = max_n + 1 if title else max_n                                 # one spare, in case the dek goes
    raw_first = re.sub(r"\W+", " ", (_split_sentences(text) or [""])[0]).strip().lower()    # the feed's dek, when it has one
    text = _story_start(_SCRIPT_CUT_RE.sub(" ", text), limit)
    text = _POSITION_CAPTION_RE.sub("", text)
    text = _drop_editors_note(text)                    # the note is the outlet's, not the story's (render 1134)
    whole_text: list[str] = []
    for p in _split_sentences(text):                   # a quotation that runs over two sentences is one ("We are aware ... our ...")
        if whole_text and (whole_text[-1].count('"') % 2 == 1 or whole_text[-1].count("“") != whole_text[-1].count("”")):
            whole_text[-1] = f"{whole_text[-1]} {p}"
        else:
            whole_text.append(p)
    if any(issuer_voice(p) for p in whole_text):
        # the release's own "we" goes before the lead is measured, or it takes the room of the sentences after it: Arlington's
        # "we are reminding our residents ..." and "We recognize ..." filled the 650 characters before the webpage (render 1383)
        text = " ".join(p for p in whole_text if not issuer_voice(p))
    cut_short = len(text) > lead
    if cut_short:
        text = text[:lead]
    parts = _split_sentences(text)
    if cut_short and parts:
        parts = parts[:-1]                    # the lead limit cut the last sentence: drop it whole, never at "Judge Mark T." (Nov 22)
    parts = [p for p in parts if not _cut_short(p, whole)]   # "Both choices come from a good." (render 719)
    merged: list[str] = []
    # "the Tennessee Titans , stripping" closes up; "a .723 OPS" keeps its space (Nov 29, render 370: "a.723 OPS")
    parts = [_mend_attribution(re.sub(r"\s+([,.;:!?])(?!\d)", r"\1", _CONFIRMED_RE.sub("", _PAGE_LABEL_RE.sub("", p)))) for p in parts]
    # Dec 7, render 640: KVUE's dek ended "... a nontolled highway. . AUSTIN, Texas — ...", and the caption carried "highway.."
    # (an ellipsis keeps its three dots)
    parts = [re.sub(r"(?<![.\s])\.\.(?!\.)", ".", p) for p in parts]
    # Dec 22, render 1147: CBS Sports' "Craver's representatives confirmed his plans to transfer to CBS Sports' Matt Zenitz and
    # Chris Hummer,." (the page's own slip) came into the caption as "Hummer,.": a comma before the sentence's end goes
    parts = [re.sub(r",+\s*([.!?])(?![.\d])", r"\1", p) for p in parts]
    parts = [cut_spliced_stat_line(p) for p in parts]        # "... his 20th birthday, Zaccharie Risacher scored 20." (render 1185)
    parts = [_POINTED_ASIDE_RE.sub("", p) for p in parts]    # "— including this south Fort Worth parish" (render 720)
    parts = [_PARTY_LABEL_RE.sub(r"\1-", p) for p in parts]  # "Joe Moody, D- El Paso," -> "D-El Paso" (render 1137)
    parts = [_DOUBLED_WORD_RE.sub(_undouble, p) for p in parts]  # "Police say the the victim asked ..." (render 1325)
    # the first sentence is the outlet's dek when the article's own dateline comes right after it, unless the article opens
    # with the same sentence: FOX 4's "The driver responsible for a fatal crash in Arlington ... this week. ARLINGTON, Texas -
    # The driver responsible for a fatal crash ..." (Dec 5, render 541) is the lede, said twice
    dek_dated = (len(parts) > 1 and bool(_DATELINE_RE.match(parts[1]))
                 and re.sub(r"\W+", " ", parts[0]).strip().lower() == raw_first
                 and not _similar(parts[0], _DATELINE_RE.sub("", parts[1])))
    if dek_dated and dek_misnames_place(parts[0], " ".join(whole[1:])):
        parts, dek_dated = parts[1:], False           # "inside Ford Field" in the dek, Ford Center in the article (render 1288)
    # a dateline after the dek opens the article's own first sentence: FOX 4's "... Tarrant counties. DALLAS - North Texas
    # faces a gloomy, chilly Tuesday ..." (Nov 24)
    parts = [_DATELINE_RE.sub("", p) for p in parts]
    # the city's voice, not ours: "Congratulations to Tarrant County College, which was listed among ..." (Nov 24)
    parts = [_CONGRATS_RE.sub(lambda m: f"{m.group(1)} {m.group(2)} ", p) for p in parts]
    # a release's "today" is the day it was issued, not the day we post: Dec 3, render 474, the food bank's release of the
    # night before ("... and American Airlines today announced plans to host ...") was posted the next morning
    parts = [_RELEASE_TODAY_RE.sub("announced", p) for p in parts]
    parts = [re.sub(r"(\w)s ' (?=\S)", r"\1s' ", p) for p in parts]          # ESPN's "the Dallas Cowboys ' 51-30 win" (Nov 24)
    parts = [p for p in parts if not _SCRIPT_RE.search(p)]          # an ad script is not a sentence
    # Dec 3, render 477: CultureMap's "Below are the best ways to spend your free time this weekend." pointed to a list the
    # post does not carry: a sentence that points below, above or to the outlet's calendar or gallery is the page's, not ours
    parts = [p for p in parts if not _POINTER_RE.search(p)]
    parts = [p for p in parts if not _MISSING_OBJECT_RE.search(p)]   # "Shoko Nakajima spoke with about TJPW's third tour"
    parts = [p for p in parts if not _bare_attribution(p)]          # "According to a release ..., alleged member of 8block, ..."
    parts = [p for p in parts if not re.match(r"[•·▪]\s*[^.!?]{0,60}\b(?:shop|store|sale|deals?|savings|% off|subscribe|"
                                              r"newsletter|tickets)\b", p, re.I)]   # "• MLB Shop: Cyber Monday Starts Now ..."
    parts = [re.sub(r"^[•·▪]\s*", "", p) for p in parts]
    parts = [p for p in parts if not _CLIP_LEAD_RE.match(p) and not _TEASER_RE.match(p) and not _PROMISE_RE.fullmatch(p)]
    parts = [p[0].upper() + p[1:] if _MID_SENTENCE_RE.match(p) else p for p in parts]    # never "IPhone" or "EBay"
    for part in parts:                                        # a sentence that opens a quote keeps going until it closes it
        if merged and (merged[-1].count('"') % 2 == 1 or merged[-1].count("“") != merged[-1].count("”")):
            merged[-1] = f"{merged[-1]} {part}"
        else:
            merged.append(part)
    pending_q = None                                          # a lede's question, kept only when the next sentence refers back to it
    last_kept = -2
    origin: dict[str, int] = {}                               # each kept sentence's place in the text, for the one after it
    denied: dict[str, str] = {}                               # a kept short denial -> the claim it answers (render 883)
    for k, part in enumerate(merged):
        prev_q, pending_q = pending_q, None
        if part.count('"') % 2 == 1 or part.count("“") != part.count("”"):
            continue                                          # still unbalanced: a cut-off quote is not a sentence we can post
        if part.endswith("?") and not re.search(r"\b[Yy]ou\b", part) and not part.lower().startswith(("it would be", "imagine", "let's", "let us")):
            pending_q = part                                  # "As more data centers come, who gets a say?" ... "made that question part of his campaign"
            continue
        if (part.endswith("?") or re.search(r"\b[Yy]ou\b", part) or part.lower().startswith(("it would be", "imagine", "let's", "let us"))) \
                and not tip_line(part):
            continue                                          # a columnist's rhetorical question or second person is not a news sentence
        if part.endswith("!") and not tip_line(part):
            # Dec 3, render 482: the Smokedown release's "Fire up the pits and turn up the music!"; NBC 5's "Fort Worth is shining
            # bright for the holidays!": an exclamation is a release's cheer or a feature's flourish, never a fact. One tacked
            # onto a fact goes alone: "... through Thursday morning at 9 a.m. It's cold!"
            head = re.match(r"^(.{25,}?[.])\s+[A-Z][^.!?]{0,40}!$", part)
            if not head:
                continue
            part = head.group(1)
        if out and flashback_opener(part):
            break                                             # "In Super Bowl XXVII, Troy Aikman connected ...": the feature's flashback (render 1133)
        if suspense_lede(part):
            if out:
                break                                         # "There was a moment ... that could have broken Notre Dame": the scene starts (render 1553)
            continue
        if _SCENE_IMPERATIVE_RE.match(part):
            continue                                          # "Follow the aromas into the bakery, and sunlight pours over ...": a feature's scene-setting
        if not out and _UNIDENTIFIED_NOTE_RE.match(part):
            continue                                          # "As of publication, the driver has not been identified." (render 859)
        if title and misplaced_incident(part, title):
            continue                                          # "... turned shooting in Dallas" under an Arlington headline (render 576)
        if _FIRST_PERSON_RE.match(part):
            continue                                          # "I typically start my mornings walking my dogs": a resident's essay, not news
        if issuer_voice(part):
            continue                                          # "we are reminding our residents ...": the city's own voice (render 1383)
        if _in_exchange(merged, k):
            continue                                          # "“Your hair,” Tran’s public relations agent said.": a scene's dialogue (render 834)
        if _WRITER_GUESS_RE.search(part) and not re.search(r"\b(?:said|says|according to|told|wrote|stated)\b", part):
            continue                                          # "it seems America has outgrown ...": the writer's guess (render 685)
        if _VERDICT_RE.search(part) and not re.search(r"\b(?:said|says|according to|told|wrote|tweeted)\b", part):
            continue                                          # "Eck ... is a big coup for TCU": the outlet's verdict, not a fact we can post
        if _CERTAINTY_RE.match(part) and not re.search(r"\b(?:said|says|according to|told|wrote|tweeted)\b", part):
            continue                                          # "It is undeniable that Aubrey is one of the NFL's best" (render 615)
        if _FAITH_CLAIM_RE.search(part) and not re.search(r"\b(?:said|says|according to|told|believe|believes|teach|teaches|taught)\b", part):
            continue                                          # "The Lord listened ... and sent Guru Nanak": a hymn's words, not our news
        if _FEATURE_PROSE_RE.search(part) and not re.search(r"\b(?:said|says|according to|told)\b", part):
            continue                                          # "... is something of an art form": a profile's prose, not a fact
        if (not out and k + 1 < len(merged) and _IMPERATIVE_START_RE.match(part)
                and not _WHEN_RE.search(part) and not _WHERE_RE.search(part)):
            # Nov 30, render 418: the Fort Worth Report's Arlington holiday guide opened "Celebrate the season with parades,
            # festivals and seasonal performances across the city.": a guide's invitation with no time or place leads with
            # an ad's voice; the news after it (what, when, where) goes first
            continue
        part = re.sub(r"(?<=\w)\s+([,;])", r"\1", part)        # "World Tour 2027 , which": the feed's stray space
        part = re.sub(r"(?<=\w)\s+(?=[.!?]$)", "", part)       # "... did not meet approval requirements ." (render 831)
        cap = limit
        if len(part) > limit:
            trimmed = trim_trailing_phrase(part, limit)
            if trimmed and len(part) <= limit + 100 and only_tail_places(trimmed, part[len(trimmed) - 1:]):
                cap = limit + 100     # Nov 24: ", which will include a stop at AT&T Stadium in Arlington on Monday, September 27" was
            elif not out and len(part) <= limit + 40 and _DATE_OR_CLOCK_RE.search(part) and not trimmed:
                # Dec 3, render 473: the release's 245-character lead ("... to host a large-scale holiday mobile food
                # distribution at Globe Life Field from 10:00 a.m. to 1:00 p.m. CT on Tuesday, December 15.") had no clause
                # to cut, so the caption lost what and when and kept only the parking lots: a lead that says when runs long
                cap = limit + 40
            elif (len(part) <= limit + 40 and not trimmed and (tail := _ATTRIBUTION_TAIL_RE.search(part))
                  and tail.start() <= limit and not _RUN_ON_SEAM_RE.search(part[:tail.start()])):
                cap = limit + 40      # Dec 4, render 513: "..., federal prosecutors announced." over by its attribution alone
            elif (len(part) <= limit + 40 and not trimmed and k + 1 < len(merged)
                  and _named_by_next(part, merged[k + 1], out, title)):
                cap = limit + 40      # Dec 11, render 774: "State regulators requesting ..." before "The request comes after ..."
            elif len(part) <= limit + 40 and not trimmed and _attributes_dek(out, part, raw_first):
                cap = limit + 40      # Dec 20, render 1086: the dek's claim again, "according to a source"
            elif len(part) <= limit + 40 and not trimmed and _result_lede_with_score(part, out, title):
                cap = limit + 40      # Dec 23, render 1179: the result's lede, with the 5-2 score, the opponent and the night
            elif not out and len(part) <= limit + 40 and not trimmed and spells_out_initials(part, merged[k + 1:k + 4], title):
                cap = limit + 40      # Dec 23, render 1195: "the Tarrant Appraisal District", which the caption then calls TAD
            else:                     # the story's only where and when, and the cut kept the tour's name without them
                part = trimmed or part
        if out and last_kept == k - 1 and _SHORT_DENIAL_RE.match(part):
            # Dec 15, render 883: the Texas Tribune's dek "Immigrants at Texas detention centers have reported hunger strikes
            # over poor medical care, unsanitary conditions and food. ICE denies the protests." lost its second sentence to
            # the six-word floor, and the caption told the detainees' side alone: a short denial right after the claim it
            # answers stays with it
            denied[part] = out[-1]
            out.append(part)
            origin[part] = k
            last_kept = k
            if len(out) >= want:
                break
            continue
        if len(part) < 25 or len(part) > cap or not part.endswith((".", "!", "?", '"', "”", "’", ")")) or len(part.split()) < 6:
            continue
        if _BARE_QUOTE_RE.match(part) and last_kept != k - 1:
            continue                                          # "“We just have to see ...”" with its speaker gone (render 1181)
        if _PROMO_SENTENCE_RE.search(part):
            continue                                          # "The ultimate feel-good show ... presented by PNC Bank" (Nov 24)
        if is_boilerplate(part) or part.endswith(("…", "...")) or looks_like_photo_caption(part, after=published):
            continue                                          # photo captions end with a date: "...at the Capitol, on November 16, 2026."
        if last_years_tally(part, published):
            continue                                          # "This year, 20 families participated ..." on Jan. 2 (render 1570)
        money = {m.lower().replace(" ", "") for m in _MONEY_RE.findall(part)}
        terms = sentence_terms(part) | race_result_terms(part)
        day_dek = _dek_with_its_day(out, part, raw_first) or _dek_with_its_score(out, part, raw_first)   # the dek again, with
        # its day (render 831) or its score (render 1181): it takes the dek's place
        if not day_dek and (any(_similar(part, prev) or shared_run(prev, part) or _adds_nothing(part, prev) for prev in out)   # og:description often repeats the first paragraph
                or money and any(money & {x.lower().replace(" ", "") for x in _MONEY_RE.findall(prev)} for prev in out)
                or terms and any(terms & (sentence_terms(prev) | race_result_terms(prev)) for prev in out)):    # "seven years of probation" again (render 708)
            # ("$7 million" a second time is the nut graf repeating itself) ... unless what repeats is a dek that never names
            # what the headline is about: Dec 5, render 557, the Fort Worth Report's dek "... the plan is currently valued at
            # $80 million, according to the city." kept the caption and its lede, "An $80 million flood mitigation and
            # improvement project is currently being outlined for the McCart Avenue-Berry Street area.", went as its repeat;
            # the caption never said what the plan was. The sentence that names it takes the dek's place
            if not (_fuller_than_dek(out, part, title, raw_first) or _says_dek_fuller(out, part, raw_first)
                    or _names_more_of_headline(out, part, title, raw_first) or _attributes_dek(out, part, raw_first)):
                continue
            swap = True
        else:
            swap = False
        # the dek goes once the sentence that takes its place is kept, never before: Dec 13, render 831, the Fort Worth
        # Report's "That was the message city and business leaders emphasized during the Fort Worth Hispanic Chamber of
        # Commerce’s 2026 year-end luncheon at Cullen Yards on Dec. 2." took the dek's place and then went as a "that" with
        # nothing before it, and the caption opened "That collaborative business environment led to ..." with no dek at all
        kept = out[1:] if swap or day_dek else out
        if _DEMONSTRATIVE_RE.match(part) and last_kept != k - 1:
            continue                                          # "That involves the West Fork ...": what "that" was got dropped
        if _ORDINAL_REF_RE.match(part) and last_kept != k - 1:
            continue                                          # "The first is about 21.2 acres ...": the two lots went (render 870)
        if k and last_kept != k - 1 and _points_into_dropped(part, kept, title):
            continue                                          # "That item, and another ...": the item went with its sentence (render 778)
        if last_kept != k - 1 and _names_dropped_act(part, merged[max(last_kept + 1, 0):k], kept, title):
            continue                                          # "The request comes after ...": the request went with its sentence
        if last_kept != k - 1 and _names_dropped_group(part, merged[max(last_kept + 1, 0):k], kept, title):
            continue                                          # "Advocates with the group ...": the group went with its sentence (render 874)
        if _PRONOUN_OPENER_RE.match(part) and last_kept != k - 1 and _brings_in_someone(merged[max(last_kept + 1, 0):k], kept):
            continue                                          # "He is not yet in custody." with the suspect's sentence gone (render 609)
        if swap:
            gone = out.pop(0)
            denied.update({d: part for d, c in denied.items() if c == gone})    # it answers what takes the dek's place
        if day_dek:
            denied.update({d: part for d, c in denied.items() if c == out[0]})
            out[0] = part                                    # "Trustees took a new vote and approved the contract 6-0 on Dec. 10, ..."
            origin[part] = k
            if len(out) == 1:
                last_kept = k
            continue
        if _QUESTION_REF_RE.search(part):
            if not prev_q or len(out) + 2 > max_n:
                continue                                      # "that question" with no question before it reads as a cut
            out.append(prev_q)
        out.append(part)
        origin[part] = k
        last_kept = k
        if len(out) >= want:
            break
    # a dek that a later sentence says again in fuller words goes: Nov 25, the Texas Tribune's "Atmos Energy accrued seven
    # violations during a routine inspection ..." ahead of "Atmos Energy ... accrued seven alleged violations during a routine
    # inspection, triggering a monthslong probe ..." (the dek also dropped "alleged")
    # ... but only when that sentence holds the dek's whole first clause: Nov 25, the City of Fort Worth's lead "The Fort Worth
    # City Council will hold a work session at 2 p.m. Tuesday, Dec. 1." shares "City Council will hold a" with the next
    # meeting's sentence, and the caption opened "The meeting will be held at City Hall" with no meeting named
    # Dec 9, render 700: NBC 5's dek "UNT players will wear helmet decals to honor Quinn Arrington, a longtime athletics staff
    # member, during the Frisco Football Classic." opened the caption ahead of the lede "The University of North Texas football
    # team will honor Quinn Arrington, ... in the Frisco Football Classic." and "Players will wear helmet decals in memory of
    # Arrington, ...": no one sentence holds the dek's first clause, the two after it do between them
    if (len(out) >= 3 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first
            and (any(shared_run(out[0], s, n=5) and _restates_clause(out[0], s) for s in out[1:])
                 or (any(shared_run(out[0], s, n=5) for s in out[1:3])
                     and (_restates_clause(out[0], " ".join(out[1:3]))
                          or _restates_clause_by_stem(out[0], " ".join(out[1:3])))))):    # "fractured", "will be" (render 795)
        out.pop(0)
    # Nov 29, render 373: the Fort Worth Report's dek "College-readiness results fell below spring benchmarks, with 5.3% meeting
    # math standards ..." opened the caption of "Lake Worth ISD superintendent plans to stay amid uncertainty over state
    # takeover", ahead of the lede that names her; the article says it again further down ("the district's latest
    # college-readiness results that fell well below benchmarks"). A dek that names nothing in the headline, ahead of a
    # sentence that does, and that a later sentence restates, is a teaser: the lede opens.
    elif (title and len(out) >= 2 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first
            and not (_content_stems(out[0]) & _content_stems(title)) and (_content_stems(out[1]) & _content_stems(title))
            and any(_restates_clause(out[0], s) for s in whole[1:] if re.sub(r"\W+", " ", s).strip().lower() != raw_first)):
        out.pop(0)
    # Dec 7, render 640: KVUE's "The bill would also tighten rules to restrict toll projects on all or part of a nontolled
    # highway. AUSTIN, Texas — A new bill filed ahead of the upcoming Texas legislative session would ban ..." put the web
    # producer's dek ahead of the article's dateline. The dek borrowed the article's own words ("Under the proposal, all or
    # part of a nontolled highway could not be converted ...", which then went as its repeat), and once the lede moved ahead
    # of it the caption said "would also tighten" twice with the Senate Bill 437 sentence. A dek ahead of the dateline that
    # the article says again further down is a teaser: the article's own sentences carry the caption
    elif (dek_dated and len(out) >= 3 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first
            and any(shared_run(out[0], s) for s in whole[1:] if re.sub(r"\W+", " ", s).strip().lower() != raw_first)):
        out.pop(0)
    # Dec 17, render 954: NBC 5's dek "A content creator caused a referee to fall, raising new questions about credentials and
    # how to keep high school football sidelines safe." and its lede "A content creator in an off-limits area caused a referee to
    # fall during the game, putting a spotlight on how schools and officials manage sideline access ..." were the whole caption
    # of "More cameras, more congestion: High school football sidelines face new challenges" (the sentence between them ran past
    # the limit, and the lead ended before the next one): the caption told the fall twice. A dek that the only other sentence
    # says again in fuller words goes, as it does ahead of two
    elif (len(out) == 2 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first
            and shared_run(out[0], out[1], n=5) and _restates_clause(out[0], out[1])):
        out.pop(0)
    # Dec 19, render 1048: CBS News Texas's dek "The man's wife got out of the home safely." opened the caption of "Wanted man
    # taken into custody after SWAT standoff at Mansfield home, authorities say", ahead of the lede that introduces the man
    # ("A 55-year-old man wanted on multiple warrants was taken into custody ...") and of the sentence that tells the wife's
    # escape again in other words ("... with his wife, who managed to leave safely"): no five-word run, so the rules above
    # never saw it. A dek every content word of which the sentences kept after it say again adds nothing: it goes
    elif _dek_said_again(out, raw_first):
        out.pop(0)
    elif len(out) >= 2 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first and lede_restates_dek(out[0], out[1]):
        out.pop(1)                                    # "High-speed rail projects in Texas may speed up ..." (render 1134)
    elif len(out) >= 3 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first and same_opening(out[0], out[1]):
        out.pop(0)                                    # "Steven Hayes survived a ..." twice in a row (render 1160)
    elif len(out) >= 2 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first and lede_repeats_superlative(out[0], out[1]):
        out.pop(1)                                    # "the single busiest travel day" after "its busiest ... day" (render 1179)
    out = out[:max_n]

    def _backref(s: str) -> bool:
        return bool(_DEFINITE_OPENER_RE.match(s) or _BACKREF_OPENER_RE.match(s) or _ITEMS_OPENER_RE.match(s) or _DANGLING_RE.search(s)
                    or _ADDITIVE_OPENER_RE.match(s))
    # Dec 5, render 558: the Fort Worth Report's dek "The funds were mentioned at the latest Community Development Council
    # meeting. In the last four years, 144 clients have benefited." opened the caption of "$1.2M in homebuyer assistance
    # available to qualified citizens in Fort Worth", and only its third sentence said which funds ("The city has $1.2 million
    # in funding assistance available for first-time homebuyers ..."): a summary that opens on "the funds" (the plan, the
    # program) without saying which, in words the headline never uses (`checks.off_subject`), lets the first sentence that
    # names the headline's subject open, and the rest follow in order. A dek that names its own subject ("Ericka Lomick
    # suspended her campaign ...") keeps its place, and a sentence that leans on another ("... barred her", "But ...") never opens
    if title and len(out) > 1 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first and _VAGUE_THING_OPENER_RE.match(out[0]):
        from .checks import off_subject
        if off_subject(out[0], title):
            named = next((k for k, s in enumerate(out) if k and not off_subject(s, title) and not _backref(s)
                          and not _LEANING_OPENER_RE.match(s) and not _VAGUE_THING_OPENER_RE.match(s)), None)
            if named:
                out.insert(0, out.pop(named))
    if len(out) > 1 and _backref(out[0]) and not out[0].endswith("?"):
        lead = next((k for k, s in enumerate(out) if not _backref(s)), None)
        if lead:                              # a nut graf, "At the meeting, ..." or "losses before that" does not open:
            out.insert(0, out.pop(lead))      # the sentence that names the subject goes first (Nov 22: TCU fires Dykes)
    # "The department said an officer saw ..." ahead of "The Azle Police Department is investigating ...": the sentence that
    # says which department goes first (render 1568)
    if len(out) > 1:
        at = origin.get(out[0])
        k = _agency_named_later(out[0], out[1:], {i for i, s in enumerate(out[1:])
                                                  if at is not None and origin.get(s, at) < at})
        if k is not None and not _backref(out[k + 1]):
            out.insert(0, out.pop(k + 1))
    # Dec 3, render 475: the Fort Worth Report's dek "After taking office in 2021, Parker led Fort Worth during its rise to 10th
    # largest U.S. city." opened the caption ahead of the lede that names her and carries the news ("Fort Worth Mayor Mattie
    # Parker won't seek reelection next year, she announced Thursday morning."): a dek that calls the headline's person by
    # surname alone was written for readers who saw the headline; the sentence that names them in full goes first
    if title and len(out) > 1:
        k = _full_name_later(out[0], out[1:], title)
        if k is not None and not _backref(out[k + 1]):
            out.insert(0, out.pop(k + 1))
    # a period's count ahead of the news goes after it: "This year, 20 families participated ..." follows "Fort Worth Housing
    # Solutions appointed a new commissioner ..." (render 1570)
    if title and len(out) > 1 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first:
        k = _count_dek_gives_way(out, title)
        if k and not (_backref(out[k]) or _PRONOUN_OPENER_RE.match(out[k]) or _LEANING_OPENER_RE.match(out[k])):
            out = out[k:] + out[:k]
    # background ahead of the news goes after it: "Don Huffines was appointed ... He lost to Sarah Eckhardt ..." follows
    # "Comptroller-elect Sarah Eckhardt ... has criticized ... Don Huffines ..." (render 815)
    if title and len(out) > 1 and re.sub(r"\W+", " ", out[0]).strip().lower() == raw_first:
        k = _news_after_background(out, title)
        if k and not (_backref(out[k]) or _PRONOUN_OPENER_RE.match(out[k]) or _LEANING_OPENER_RE.match(out[k])) \
                and not any(re.match(r"[\"“‘']", s) for s in out[k:]):    # a quote told over two sentences stays whole
            out = out[k:] + out[:k]
    # Dec 3, render 476: NBC 5's caption opened "Bibb, the Dallas Wings’ CEO and managing partner, spoke about ..." and no
    # sentence gave the first name the headline gives ("... CEO Greg Bibb"): a caption that opens on a bare surname names
    # the person in full
    if title and out:
        opener = _bare_surname_opener(out[0], title, out)
        if opener:
            out[0] = opener[1] + out[0][len(opener[0]):]
    # Dec 12, render 803: a setup ("the best part of race day wasn't the weather or crossing the finish line.") and the answer
    # the text gives right after it ("It was the people cheering them on.") go together as one item, so no cap splits them; a
    # setup whose answer cannot come along (too long, cut off) goes, and the caption never ends on a tease
    i = 0
    while i < len(out):
        k = origin.get(out[i])
        if k is not None and k + 1 < len(merged) and _SETUP_RE.search(out[i]) and _PAYOFF_RE.match(merged[k + 1]):
            answer = re.sub(r"(?<=\w)\s+([,;])", r"\1", merged[k + 1]).strip()
            if i + 1 < len(out) and out[i + 1] == answer:
                out[i] = f"{out[i]} {out.pop(i + 1)}"
            elif (len(answer) <= limit and answer.endswith((".", "!", '"', "”", "’")) and not is_boilerplate(answer)
                  and answer.count('"') % 2 == 0 and answer.count("“") == answer.count("”")):
                out[i] = f"{out[i]} {answer}"
            else:
                out.pop(i)
                continue
        i += 1
    # a step of a scene and the beat that goes on with it go together as one item, so no cap splits them; a step whose next
    # beat cannot come along (too long, cut off, a tip line) goes, and the caption never stops halfway through (render 1084)
    i = 0
    while i < len(out):
        k = origin.get(out[i])
        if k is not None and k + 1 < len(merged) and _STEP_RE.match(out[i]) and _NEXT_BEAT_RE.match(merged[k + 1]):
            beat = re.sub(r"(?<=\w)\s+([,;])", r"\1", merged[k + 1]).strip()
            if beat in out:
                j = out.index(beat)
                if j > i:                     # kept further down: it comes up to the step it goes on from
                    out.pop(j)
                    out[i] = f"{out[i]} {beat}"
            elif (len(beat) <= limit and beat.endswith((".", "!", '"', "”", "’")) and not is_boilerplate(beat)
                  and not tip_line(beat) and beat.count('"') % 2 == 0 and beat.count("“") == beat.count("”")):
                out[i] = f"{out[i]} {beat}"
            else:
                out.pop(i)
                continue
        i += 1
    # a short denial follows the claim it answers wherever the moves above put that claim, and goes when the claim went:
    # "ICE denies the protests." never opens a caption or answers another sentence (render 883)
    for d in [s for s in out if s in denied]:
        out.remove(d)
        claim = denied[d]
        j = next((i for i, s in enumerate(out) if s == claim or claim[-40:] in s), None)
        if j is not None:
            out.insert(j + 1, d)
    for i in range(1, len(out)):
        out[i] = _drop_repeated_time_opener(out[i - 1], out[i])
    return out


# Dec 5, render 541: FOX 4's dek "The driver responsible for a fatal crash in Arlington in 2024 was sentenced to eight years
# in prison this week." ran into the lede "This week, 23-year-old Kenneth Polk was found guilty ...": a sentence that opens on
# the time the sentence before it closed on says it twice ("this week. This week,"), so the second one drops it
_TIME_OPENER_RE = re.compile(r"((?:on\s+)?(?:this (?:week|morning|afternoon|evening|month|year)|today|tonight|yesterday|"
                             r"last (?:week|night|month)|monday|tuesday|wednesday|thursday|friday|saturday|sunday)),\s+(?=\S)", re.I)


def _drop_repeated_time_opener(prev: str, s: str) -> str:
    """"This week, 23-year-old Kenneth Polk ..." after "... was sentenced to eight years in prison this week." loses its
    "This week,"; an opener that names another time ("On Wednesday," after "... Tuesday.") stays."""
    m = _TIME_OPENER_RE.match(s or "")
    if not m:
        return s
    when = re.sub(r"^on\s+", "", m.group(1).lower())
    if not re.search(rf"\b{re.escape(when)}[.!]?[\"”’)]*$", (prev or "").strip().lower()):
        return s
    rest = s[m.end():]
    return rest[:1].upper() + rest[1:]


# after a sentence-opening surname, what marks it as a person: "Bibb, the Dallas Wings' CEO", "Mullins, 32,", "Parker said"
_OPENER_PERSON_RE = re.compile(r"(?:,\s+(?:the|a|an|who|\d{1,3},)\s|\s+(?:said|says|told|added|announced|spoke|wrote)\b)")


def _title_case(title: str) -> bool:
    """Most of the headline's longer words capitalized ("Heavy Rain Expected Across North Texas"): its capitals name nobody."""
    words = [w for w in re.findall(r"[A-Za-z][\w’'-]*", title or "") if len(w) > 3]
    return bool(words) and sum(w[0].isupper() for w in words) >= 0.8 * len(words)


def _bare_surname_opener(first: str, title: str, out: list[str]) -> tuple[str, str] | None:
    """(surname, full name) when `first` opens on a person's bare surname that the headline gives in full and no sentence
    does: "Bibb, the Dallas Wings’ CEO ..." under "... Wings want solutions from Dallas: CEO Greg Bibb"."""
    m = re.match(r"[A-Z][a-z]+(?:-[A-Z][a-z]+)*", first or "")
    if not m or _title_case(title) or not _OPENER_PERSON_RE.match(first[m.end():]):
        return None
    w = m.group(0)
    for t in re.finditer(rf"\b([A-Z][a-z]+) {re.escape(w)}\b", title or ""):
        full = t.group(0)
        if t.group(1).lower() in _NOT_A_GIVEN_NAME or any(full in s for s in out):
            continue
        return w, full
    return None


# words that come before a surname without being a first name: titles and the places in team and agency names
# Dec 18, render 995: WFAA's "Travel rush impacts DFW Airport Whataburger, causing brief bun shortage" had the summary
# "Whataburger said a bun delivery to Terminal D was delayed ..." and the caption opened "Airport Whataburger said ...": a
# company that "said" read as a person's bare surname, and "Airport" as the first name the headline gave it. A place or an
# institution (an airport, a terminal, a stadium, a school, a park, a street) is never a first name
_NOT_A_GIVEN_NAME = frozenset("""mayor coach judge gov governor sen senator rep president chief officer officers sheriff dr mr mrs
    ms miss commissioner councilmember councilman councilwoman superintendent pastor rev detective deputy trooper sgt lt capt
    texas dallas fort worth north south east west arlington tarrant county city state the new san los las el
    airport airports terminal terminals stadium arena center centre park lake river creek university college school academy
    hospital church street avenue road highway freeway parkway bridge district mall market plaza square station field hall
    library museum zoo club company store restaurant downtown uptown midtown mission ministries ministry foundation""".split())
_NAME_WORD_RE = re.compile(r"[A-Z][a-z]+(?:-[A-Z][a-z]+)*")
# Dec 21, render 1128: FOX 4's dek "A North Texas charity is offering free toys to families in Arlington and Grand Prairie ..."
# went second, behind "Mission Arlington has been operating its free Christmas Store since December 12.", as if "Arlington"
# were the surname of a "Mission Arlington" the headline names in full; the caption introduced the charity after naming it,
# like a second one. A word after "in", "near", "across" or "throughout" is where something is, never who
_PLACE_PREPOSITIONS = frozenset({"in", "near", "across", "throughout", "around", "outside"})


def _full_name_later(first: str, rest: list[str], title: str) -> int | None:
    """Index in `rest` of the sentence that names in full a person whom `first` calls by surname alone, when the headline
    names that person in full: "After taking office in 2021, Parker led ..." ahead of "Fort Worth Mayor Mattie Parker won't
    seek reelection ...". A word next to another capitalized word ("Fort Worth", "Mattie Parker") is not a bare surname."""
    toks = re.findall(r"[A-Za-z][\w’'-]*|\S", first or "")
    toks = [re.sub(r"[’']s$", "", t) for t in toks]                   # "Parker's" is Parker
    for i, w in enumerate(toks):
        if not _NAME_WORD_RE.fullmatch(w):
            continue
        if (i > 0 and _NAME_WORD_RE.fullmatch(toks[i - 1])) or (i + 1 < len(toks) and _NAME_WORD_RE.fullmatch(toks[i + 1])):
            continue
        if i > 0 and toks[i - 1].lower() in _PLACE_PREPOSITIONS:
            continue                                                    # "families in Arlington" (render 1128)
        for m in re.finditer(rf"\b([A-Z][a-z]+) {re.escape(w)}\b", title or ""):
            full = m.group(0)
            if m.group(1).lower() in _NOT_A_GIVEN_NAME or full in first:
                continue
            k = next((k for k, s in enumerate(rest) if full in s), None)
            if k is not None:
                return k
    return None


# Jan 2, render 1568: CBS News Texas's "High-speed crash in Azle kills woman, sends teens to hospital on New Year's Day, police
# say" opened its caption "The department said an officer saw a tan Chevrolet pickup truck traveling at a high rate of speed
# around 6:30 p.m. Friday, ..." (the article's fuller account of the dek took the dek's place) ahead of the sentence the article
# puts first, the one that says which department: "The Azle Police Department is investigating a deadly crash ...". "The
# department said" (the office, the district) points back at a name the caption had not given yet
_AGENCY_REF_RE = re.compile(r"^The (?:(police|fire|sheriff['’]s|school) )?(department|office|district)(?:['’]s\b|\s+(?:said|says|"
                            r"stated|confirmed|reported|added|noted|told|announced|released|shared|posted|wrote|identified|"
                            r"responded|received|issued|asked|is|was|has|had|will|would|did|does)\b)")


def _agency_named_later(first: str, rest: list[str], earlier: frozenset[int] | set[int] = frozenset()) -> int | None:
    """Index in `rest` of the sentence that names in full the department (the office, the district) that `first` opens on
    without naming it: "The Azle Police Department is investigating ..." for "The department said an officer saw ..."
    (render 1568). The sentence opens on that name, or came before `first` in the text (its index is in `earlier`): a
    department named further down in passing ("Officers from the Arlington Police Department assisted.") may be another one."""
    m = _AGENCY_REF_RE.match(first or "")
    if not m:
        return None
    kind, noun = (m.group(1) or "").replace("’", "'").lower(), m.group(2).capitalize()
    pat = re.compile(rf"\b(?:[A-Z][\w'’.&-]*\s+){{1,6}}{noun}\b"
                     + (r"|\b(?:[A-Z][\w'’.&-]*\s+){1,6}ISD\b" if noun == "District" else ""))

    def named(s: str) -> re.Match | None:
        return next((x for x in pat.finditer(s) if kind in x.group(0).replace("’", "'").lower()), None)

    if named(first):
        return None
    for k, s in enumerate(rest):
        x = named(s)
        if x and (x.start() == 0 or k in earlier) and not (_AGENCY_REF_RE.match(s) or _PRONOUN_OPENER_RE.match(s)
                                                            or _LEANING_OPENER_RE.match(s)):
            return k
    return None


_SIM_STOP = {"the", "and", "for", "with", "that", "this", "will", "are", "was", "were", "has", "have", "had", "its", "from", "into",
             "their", "they", "them", "his", "her", "been", "being", "not", "but", "who", "which", "what", "when", "where", "about",
             "after", "before", "over", "than", "then", "also", "said", "says", "say", "team", "team's"}


def _content_stems(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9&]+", (text or "").lower().replace("’", "'").replace("'s", "")):
        if len(w) <= 2 or w in _SIM_STOP:
            continue
        w = re.sub(r"(?<=\d)(st|nd|rd|th)$", "", w)            # "30th anniversary" and "30 years" share the 30
        for end in ("ing", "ed", "es", "s"):
            if len(w) > len(end) + 3 and w.endswith(end):
                w = w[:-len(end)]
                break
        # Dec 10, render 717: CBS News Texas's "Three people were hospitalized after an explosion ..." and, three sentences
        # on, "Three people have been taken to the hospital." both went into the caption: "hospitalized" is "the hospital"
        w = re.sub(r"^([a-z]{6,})iz(?:e|ation)?$", r"\1", w)
        out.add(w)
    return out


# Dec 10, render 717: CBS News Texas's "Three people have been taken to the hospital." came three sentences after "Three
# people have been hospitalized following an explosion ...", and both went out: a sentence whose every word but a light verb
# is already in one the caption carries says nothing new ("Fort Worth police said the man died." adds "died" and stays)
_LIGHT_VERB_STEMS = {"taken", "take", "sent", "brought", "rush", "transport", "went", "gone", "got", "get", "made", "make"}


def _adds_nothing(part: str, prev: str) -> bool:
    sa, sb = _content_stems(part), _content_stems(prev)
    return len(sa) >= 3 and len(sa & sb) >= 3 and not (sa - sb - _LIGHT_VERB_STEMS)


# Dec 10, render 719: the Fort Worth Business Press's feed excerpt ended "Both choices come from a good." ahead of the article,
# which says "Both choices come from a good place.", and the caption opened on the cut-off one: a sentence whose words, all of
# them, open a longer sentence of the same text, which goes on mid-phrase ("place."), is that sentence cut short by the
# excerpt, never one of ours. One the longer sentence goes on from with a new phrase is whole: CBS News Texas's teaser "...
# found Christopher Jerome Blanton Jr., 30, ... not guilty of murder." ahead of "... not guilty of murder and not guilty of two
# counts of aggravated assault ..." (Nov 25) is the editor's short form, and stays
# Dec 10, render 720: the Fort Worth Report's dek "Prison Fellowship sees 600 North Texas churches participate in its Christmas
# Angel Tree program — including this south Fort Worth parish." opened the caption: "this parish" is the article's, which our
# post never names. A dash aside that points at "this" or "these" (never "this year" or "this season") goes, and the sentence
# ends where the aside began
_POINTED_ASIDE_RE = re.compile(r"\s+[—–]\s+(?:including|like|such as|among them|along with)\s+(?:this|these)\b"
                               r"(?!\s+(?:year|years|week|weekend|month|season|morning|afternoon|evening|night|fall|spring|summer|"
                               r"winter|time|past|coming|holiday)\b)(?!['’]s)[^.!?—–]*?(?:\s+[—–](?=\s)|(?=[.!?][\"”’)]*$))")
# Dec 22, render 1137: WFAA's "New Texas bill would expand state medical marijuana program to allow cannabis flower" named
# "State Rep. Joe Moody, D- El Paso," and the caption carried the slip, fixed by hand before it went out. A party label after
# a lawmaker's name closes up: ", D- El Paso," -> ", D-El Paso,"
_PARTY_LABEL_RE = re.compile(r"(?<=, )([DRI])-\s+(?=[A-Z][a-z])")
_PHRASE_OPENER_RE = re.compile(r"(?:and|but|or|nor|so|yet|in|on|at|after|before|for|with|without|to|from|of|by|during|near|since|"
                               r"until|over|under|as|amid|against|about|following|including|into|onto|through|across|who|whom|"
                               r"whose|which|that|where|when|while|because|although|though|if|unless|whether|than|according|"
                               r"[a-z]+ing|[a-z]+ed)\b", re.I)


def _cut_short(part: str, sentences: list[str]) -> bool:
    stem = re.sub(r"[\s.]+$", "", part)
    return len(stem.split()) >= 5 and any(len(s) > len(part) and s.startswith(stem + " ")
                                          and not _PHRASE_OPENER_RE.match(s[len(stem) + 1:]) for s in sentences)


def _restates_clause(dek: str, s: str, share: float = 0.8) -> bool:
    """Does s carry (nearly) every word of the dek's first clause? "Atmos Energy accrued seven violations during a routine
    inspection" is all in "Atmos Energy, which serves ..., accrued seven alleged violations during a routine inspection"."""
    clause = re.split(r"[,;:—–]|\s-\s", dek or "", maxsplit=1)[0]
    wa = re.findall(r"[a-z0-9']+", clause.lower())
    wb = set(re.findall(r"[a-z0-9']+", (s or "").lower()))
    return len(wa) >= 4 and sum(1 for w in wa if w in wb) >= share * len(wa)


# Dec 12, render 795: ESPN's dek "Kyrie Irving is considered day-to-day with a fracture in his left thumb, Mavericks coach Dusty
# May announced." opened the caption of "Mavericks' Irving has thumb fracture, but considered day-to-day", ahead of the lede
# "Dallas Mavericks point guard Kyrie Irving has a fractured left thumb but will be day-to-day with a plan to play with a
# splint." and "Mavericks coach Dusty May announced the news Saturday, ...": the caption said the fracture twice and the
# coach's announcement twice. The two sentences after the dek said all of it, in other forms of its words ("fractured", "will
# be"), and the word-for-word test missed them: the dek's first clause is said again when its content words, by stem, are
# (nearly) all in what follows
def _restates_clause_by_stem(dek: str, s: str, share: float = 0.8) -> bool:
    """Does s carry (nearly) every content word of the dek's first clause, by stem? "Kyrie Irving is considered day-to-day
    with a fracture in his left thumb" is in "... Kyrie Irving has a fractured left thumb but will be day-to-day ..." but for
    "considered"."""
    clause = re.split(r"[,;:—–]|\s-\s", dek or "", maxsplit=1)[0]
    wa, wb = _e_trimmed(_content_stems(clause)), _e_trimmed(_content_stems(s))
    return len(wa) >= 5 and len(wa & wb) >= share * len(wa)


def shared_run(a: str, b: str, n: int = 7) -> bool:
    """b repeats a run of n words from a: the lede restating the dek. Nov 24, FOX 4: "The first freeze warning of the season
    takes effect Tuesday night for parts of North Texas ..." then "North Texas faces a gloomy, chilly Tuesday with scattered
    showers before the first freeze warning of the season takes effect tonight"."""
    wa, wb = re.findall(r"[a-z0-9']+", (a or "").lower()), re.findall(r"[a-z0-9']+", (b or "").lower())
    grams = {tuple(wa[i:i + n]) for i in range(len(wa) - n + 1)}
    return any(tuple(wb[i:i + n]) in grams for i in range(len(wb) - n + 1))


# Jan 1, render 1522: FOX 4's dek "A 9-year-old is in critical condition after being struck by what police believe may have
# been celebratory gunfire on New Year's Day." opened the caption of "Arlington boy injured by possible celebratory gunfire on
# New Year's Day", and the article's lede came right after it: "The Arlington Police Department believes a 9-year-old was
# injured by celebratory gunfire shortly after midnight on New Year's Day." The caption said the same shooting twice. The
# stems missed it by one word: "believe" kept its e and "believes" lost its "es", so the two stemmed apart ("believe",
# "believ") and the sentences shared seven stems where eight make a restatement. A final e after a consonant goes, so each
# word's forms meet ("believe"/"believes"/"believed", "fracture"/"fractured", "home"/"homes")
def _e_trimmed(stems: set[str]) -> set[str]:
    """{'believe', 'fracture', 'home'} -> {'believ', 'fractur', 'hom'}: the stems 'believes', 'fractured' and 'homes' take."""
    return {re.sub(r"(?<=[^aeiou])e$", "", w) for w in stems}


def _similar(a: str, b: str) -> bool:
    """Does sentence b just restate a (the title, or an earlier sentence)? RSS summaries often open with the title, and a
    subhead and a lede often say the same thing in other words: Nov 22, "AT&T Stadium will glow red ... celebrate 30 years
    with The Salvation Army Red Kettle campaign" then "The Dallas Cowboys will bathe AT&T Stadium ... in red light to
    celebrate the 30th anniversary of the team's partnership with The Salvation Army's Red Kettle campaign"."""
    wa = {w for w in re.findall(r"[a-z0-9']+", a.lower()) if len(w) > 2}
    wb = {w for w in re.findall(r"[a-z0-9']+", b.lower()) if len(w) > 2}
    if not wa or not wb:
        return False
    if a.lower()[:30] == b.lower()[:30] or len(wa & wb) / len(wa | wb) >= 0.5:
        return True
    sa, sb = _e_trimmed(_content_stems(a)), _e_trimmed(_content_stems(b))      # "believe" meets "believes" (render 1522)
    if not sa or not sb:
        return False
    shared = len(sa & sb)
    if len(sb - sa) >= max(5, len(sa)):
        return False      # Nov 25: "Nearly three years after an explosion injured 21 people, ... preparing to reopen at the end of
                          # December with a renovated lobby" under "First look inside ... Sandman Signature Hotel": it adds, not restates
    return shared >= max(3, 0.6 * min(len(sa), len(sb)))


# Dec 6, render 598: NBC 5's "Arlington police is investigating a homicide that left a man dead near Stovall Park ..." went into a
# caption as written: "police" takes a plural verb, as agency_phrase writes it ("Arlington police are"); "the police department
# is" and "the police chief is" are left alone
_POLICE_VERB = {"is": "are", "was": "were", "has": "have"}
_POLICE_SINGULAR_RE = re.compile(r"\b([Pp]olice) (is|was|has)\b")


def police_agreement(text: str) -> str:
    return _POLICE_SINGULAR_RE.sub(lambda m: f"{m.group(1)} {_POLICE_VERB[m.group(2)]}", text or "")


def agency_phrase(agency: str) -> str:
    """'Fort Worth Police Department' -> 'Fort Worth police are', 'Texas DPS' -> 'Texas DPS is'."""
    a = agency.replace("Police Department", "police").strip()
    return f"{a} are" if a.lower().endswith("police") else f"{a} is"


# Nov 29, render 371: the Fort Worth Report's "When is winter break for Fort Worth-area students? Here are the dates" was drafted
# with a caption that ended "But when they go back depends on where they're enrolled." and no dates: the list items
# ("Dec. 21-Jan. 4 : BASIS Benbrook , Burleson ISD , ... Fort Worth ISD , ...") are not sentences, so none was kept
_LIST_PROMISE_RE = re.compile(r"\bhere(?:['’]s| is| are)\s+(?:the\s+)?(?:dates|when|schedule|list|hours|times|calendar)\b", re.I)
_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_WHEN = _MON + r"\s+\d{1,2}(?:\s*[-–]\s*(?:" + _MON + r"\s+)?\d{1,2})?"
_DATE_ITEM_RE = re.compile(r"(" + _WHEN + r")\s*:\s*(.+?)(?=\s+" + _WHEN + r"\s*:|$)", re.S)
_SPLIT_WORD_RE = re.compile(r"\b(\w+?)((?: [a-z]){2,})(?=[\s,.;:]|$)")      # a scraped tag inside a word: "Leadersh i p"


# a numbered roundup of picks: "These are the 19 best things to do in Fort Worth this weekend", "5 tasty new restaurants to try"
# Dec 3, render 481: CultureMap's "Top 10 holiday travel ideas for a Texas getaway in December" came with its one-line intro and
# a downtown skyline: ideas, getaways, trips and destinations are picks too
_NUMBERED_ROUNDUP_RE = re.compile(r"\b\d{1,3}\s+(?:[\w'’-]+\s+){0,3}?(?:things to do|ways to (?:spend|celebrate|enjoy|ring in)|"
                                  r"(?:holiday )?events (?:this|to|happening)|places to (?:eat|see|visit|go|shop)|restaurants to try|"
                                  r"new restaurants|spots to|light displays|things to try|(?:travel|gift|date|getaway|trip|vacation|weekend) ideas|getaways|"
                                  r"day trips|road trips|destinations|small towns|holiday markets)\b|\bbest things to do\b", re.I)
# Dec 18, render 999: CultureMap's "Best Fort Worth restaurants to dine out on Christmas Day 2026" came with its intro alone
# ("Leaving the cooking to someone else on Christmas Day can be a true gift, and this year, lots of Fort Worth-area restaurants
# are here to help ..."), naming none of its restaurants: a guide to the best restaurants, bars, brunches or patios, where to
# eat, or which restaurants are open on a holiday is a roundup of picks too, numbered or not
_GUIDE_ROUNDUP_RE = re.compile(r"^(?:the\s+)?(?:[\w.&-]+(?:\s+[\w.&-]+){0,2}(?:'s|’s)\s+)?(?:best|top)\s+(?:[\w'’&+.-]+\s+){0,4}?"
                               r"(?:restaurants|bars|brunch(?:es)?|patios|eateries|cafes|coffee shops|bakeries|breweries|food trucks|"
                               r"happy hours|buffets|steakhouses|(?:places|spots) to (?:eat|dine|drink|brunch))\b|"
                               r"\bwhere to (?:eat|dine|drink|brunch)\b|"
                               r"\brestaurants (?:open|serving|offering)\s+(?:on|for|this|over|during|christmas|thanksgiving|new year)", re.I)

# Dec 18, render 1003: the City of Arlington's "A Year to Remember: Five Stories That Defined Arlington in 2026" drafted with its
# intro alone ("... here are five stories that defined Arlington in 2026") under the city's "Top Stories 2026" title graphic,
# naming none of the five: the roundup rules knew numbered and guide roundups and never read an official release. A year's top
# stories ("five stories that defined", "the biggest stories of 2026", "2026 in review", "year in pictures") are stories
# already told, from any source; "five stories of apartments" and "the best photos from the parade" are not
_YEAR_ROUNDUP_RE = re.compile(r"\b(?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|twenty|"
                              r"top|biggest)\s+(?:[\w'’-]+\s+){0,2}?(?:stories|moments|headlines|highlights|memories|milestones|photos|"
                              r"images|pictures)\s+(?:that\s+|which\s+)?(?:defined|shaped|made|marked|mattered|changed|captured|dominated|"
                              r"rocked|stood out|summed up)\b|"
                              r"\b(?:top|biggest|best|most[- ](?:read|popular|viewed|clicked|shared))\s+(?:\d{1,2}\s+)?(?:[\w'’-]+\s+){0,2}?"
                              r"(?:stories|headlines|moments)\s+(?:of|from|in)\s+(?:the\s+)?(?:year|decade|20\d\d)\b|"
                              r"\b(?:year|decade|20\d\d)[- ]in[- ](?:review|pictures|photos)\b", re.I)


def year_roundup(title: str) -> bool:
    """A year-end roundup of stories already told: "Five Stories That Defined Arlington in 2026", "Our top global health
    stories of 2026", "Fort Worth's 2026 in review"."""
    return bool(_YEAR_ROUNDUP_RE.search(title or ""))


def roundup_without_picks(title: str, summary: str) -> bool:
    """A roundup headline promising its picks, when the caption cannot carry them: the writer lists only dated items
    ("Dec. 21–Jan. 4: Burleson ISD"), so a roundup of things to do or places to eat would post its intro alone, a teaser
    that names none of the picks."""
    if not (_NUMBERED_ROUNDUP_RE.search(title or "") or _GUIDE_ROUNDUP_RE.search(title or "")):
        return False
    return not promised_list(title, summary)[0]


def promised_list(title: str, summary: str, max_items: int = 8) -> tuple[list[str], bool]:
    """The dated items of a list the headline promises ("Here are the dates"), one line each ("Dec. 21–Jan. 4: Burleson ISD,
    Fort Worth ISD"), and whether the feed cut the list short. A name the cut may have shortened is left out."""
    if not _LIST_PROMISE_RE.search(title or ""):
        return [], False
    text = collapse_ws(summary or "")
    items = _DATE_ITEM_RE.findall(text)
    lines: list[str] = []
    cut = len(items) > max_items
    first = _DATE_ITEM_RE.search(text)
    if items and first:                   # the source's own line that says what the dates are: "Here's when ... are off:"
        intro = re.split(r"(?<=[.!?])\s+", text[:first.start()].strip())[-1]
        if intro.endswith(":") and 15 <= len(intro) <= 140:
            lines.append(intro)
    for when, names in items[:max_items]:
        names = re.split(r"\.\s+(?=[A-Z][a-z]+\s+[a-z])", names, maxsplit=1)[0]      # the prose after the list's last item
        names = re.sub(r"\s+([,;])", r"\1", names).strip()
        names = _SPLIT_WORD_RE.sub(lambda m: m.group(1) + m.group(2).replace(" ", ""), names)
        if names.endswith(("…", "...")):
            cut = True
            names = names.rsplit(",", 1)[0] if "," in names else ""
        names = names.strip().rstrip(",;.… ")
        if names:
            lines.append(re.sub(r"\s*[-–]\s*", "–", when) + ": " + names)
    return lines, cut


# the longest sentence a caption takes in to name the headline's people: the AP's list of the 13 who advanced, Witten and
# Woodson among them, ran 275 characters (render 1431)
PERSON_SENTENCE_MAX = 320


def headline_person_sentence(kept: list[str], text: str, title: str) -> str:
    """The first sentence of `text` that names in full a person the headline names, when no sentence in `kept` names any of
    them; "" otherwise. "... tight end Jason Witten, defensive back Darren Woodson ... were also selected ..." under "Cowboys
    legends Witten, Woodson advance ..." (render 1431). A person is one the text names in full and the headline by surname at
    least (`images.subject` reads the names; a place, a team or an agency is no one), and the sentence comes in whole, as
    the caption's own sentences are kept (`_sentences`), or not at all."""
    if not kept or not title or not text:
        return ""
    words = set(re.findall(r"[A-Z][a-z]+(?:-[A-Z][a-z]+)*", title))
    if not words or not any(re.search(rf"\b[A-Z][a-z]+ {re.escape(w)}\b", text) for w in words):
        return ""                                     # no full name in the text that ends in a word of the headline
    from .images.subject import _is_place, entities, full_name, looks_like_person
    people = []
    for name in entities(title, text):
        name = full_name(name, text)                  # "Witten" in the headline is the text's "Jason Witten"
        parts = name.split()
        if (len(parts) < 2 or not looks_like_person(name) or _is_place(name) or parts[-1] not in words
                or any(p.lower() in _NOT_A_GIVEN_NAME for p in parts) or not _NAME_WORD_RE.fullmatch(parts[0])):
            continue
        people.append(name)
    if not people:
        return ""
    surnames = {name.split()[-1] for name in people}
    if any(re.search(rf"\b{re.escape(w)}\b", s) for s in kept for w in surnames):
        return ""                                     # the caption already names one of them
    for raw in _split_sentences(collapse_ws(text)):
        if suspense_lede(raw):
            return ""                                 # the story turns into a scene here; its sentences are not the caption's (render 1553)
        if not any(name in raw for name in people):
            continue
        got = _sentences(raw, max_n=1, limit=PERSON_SENTENCE_MAX)
        s = got[0] if got else ""
        if s and any(name in s for name in people) and s.endswith(".") and s not in kept and not tip_line(s):
            return s
        return ""                                     # the first sentence that names them is no sentence we can post
    return ""


# Dec 30, render 1457: CBS Texas's "Newly elected North Texas officials to be sworn in to kick off 2027" ("County leaders and
# judges will hold a midnight swearing-in ceremony. The new Tarrant County judge, Alisa Simmons, is among those being sworn
# in.") was drafted as a link post whose caption took the first sentence alone: nothing in it said the county was ours, and the
# video is on the page for Tarrant County's new judge. When neither the headline nor the caption's lead names a Tarrant city or
# the county, the first of the next few sentences that names one follows the lead, whole, as the lead is kept
LOCAL_SENTENCE_READ = 4
_NOT_OUR_ARLINGTON_RE = re.compile(r"\barlington\s+(?:national|cemetery|heights|county)\b|\barlington,?\s+(?:va|virginia|mass)\b",
                                   re.I)


def _names_tarrant_place(text: str) -> bool:
    from .filters import _METRO_NAME_RE, _TARRANT_PLACES
    low = _NOT_OUR_ARLINGTON_RE.sub(" ", _METRO_NAME_RE.sub(" ", text or "")).lower()   # "Dallas-Fort Worth" is the region
    return any(re.search(rf"\b{re.escape(p)}\b", low) for p in _TARRANT_PLACES)


def local_place_sentence(kept: list[str], text: str, title: str, limit: int = 200) -> str:
    """The first of the description's next few sentences that names a Tarrant city or the county, when neither the headline
    nor a sentence in `kept` does; "" otherwise. "The new Tarrant County judge, Alisa Simmons, is among those being sworn in."
    after "County leaders and judges will hold a midnight swearing-in ceremony." (render 1457). The metro's name ("Dallas-Fort
    Worth") is no Tarrant place, nor is Arlington, Virginia; the sentence comes in whole, as the caption's own are kept
    (`_sentences`), or not at all."""
    if not kept or not text or _names_tarrant_place(title) or any(_names_tarrant_place(k) for k in kept):
        return ""
    for raw in _split_sentences(collapse_ws(text))[:LOCAL_SENTENCE_READ]:
        if not _names_tarrant_place(raw):
            continue
        got = _sentences(raw, max_n=1, limit=limit)
        s = got[0] if got else ""
        if (s and _names_tarrant_place(s) and s.endswith(".") and s not in kept and not tip_line(s) and not _similar(title, s)
                and "http" not in s.lower() and not is_boilerplate(s)):
            return s
        return ""                                     # the first sentence that names the place is no sentence we can post
    return ""


# Dec 22, render 1135: WFAA's "Plano man faces attempted capital murder charge after allegedly beating, choking, and tackling
# a neighbor" (published that morning) said in its third sentence that "Tony Imedi Dila, 52, was arrested Sept. 29, 2026"; the
# 350-character lede ahead of it filled the lead window, and the caption, the dek alone, told a twelve-week-old arrest as if it
# were the night's. A caption about an arrest made more than ARREST_DATE_DAYS before the story carries the sentence that dates it
ARREST_DATE_DAYS = 7
_ARREST_DATED_RE = re.compile(r"\b(?:was|were|had been)\s+(?:arrested|booked|jailed|taken into custody|charged|indicted)\s+"
                              r"(?:on\s+)?(?P<mon>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(?P<day>\d{1,2})"
                              r"(?:st|nd|rd|th)?\b(?:,?\s+(?P<year>(?:19|20)\d\d)\b)?")


def arrest_date_sentence(text: str, published: datetime | None, kept: list[str]) -> str:
    """The source sentence that dates an arrest made more than ARREST_DATE_DAYS before the story was published, when the
    caption's sentences (`kept`) do not already date it; "" otherwise. Only the first six sentences are read, and only a
    sentence that opens on a name (never "He was arrested ...") can join a caption."""
    if isinstance(published, str):
        try:
            published = dtparse.isoparse(published)
        except ValueError:
            return ""
    if not published or not text:
        return ""
    for s in _split_sentences(_DATELINE_RE.sub("", collapse_ws(text)))[:6]:
        m = _ARREST_DATED_RE.search(s)
        if not m:
            continue
        month = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(m.group("mon").lower()[:3]) + 1
        year = int(m.group("year") or published.year)
        try:
            day = datetime(year, month, int(m.group("day"))).date()
        except ValueError:
            return ""
        if not m.group("year") and day > published.date():
            day = day.replace(year=year - 1)                  # "arrested Dec. 30" in a Jan. 5 story is last year's
        if (published.date() - day).days <= ARREST_DATE_DAYS:
            return ""
        if any(_ARREST_DATED_RE.search(k) or re.search(rf"\b{m.group('mon')}[a-z]*\.?\s+{m.group('day')}\b", k) for k in kept):
            return ""
        s = s.strip()
        if (s in kept or len(s) < 25 or len(s) > 260 or _PRONOUN_OPENER_RE.match(s) or not s[:1].isupper()
                or not s.endswith((".", '"', "”"))):
            return ""
        return s
    return ""


# Dec 25, render 1255: WFAA's YouTube video "Celebrating Christmas in the Stockyards" came with the description "One of our
# crews went straight to the Fort Worth Stockyards on Christmas Eve to see how its many visitors celebrate the holiday with a
# Western flair.", and the link post's caption carried it word for word: on our page, "our crews" would be ours. The station's
# own people in its description are the station's, by name: "One of WFAA's crews went straight to the Fort Worth Stockyards".
# A bare "our team" stays (a fan's team as often as the newsroom), and so does anything inside quotation marks, which someone
# else said
_STATION_STAFF_RE = re.compile(r"\b[Oo]ur ((?i:crews?|reporters?|photographers?|photojournalists?|meteorologists?|"
                               r"journalists?|newsroom|cameras?|anchors?|storm chasers?|(?:weather|news|first alert) team))\b")
_QUOTE_SPLIT_RE = re.compile(r"(“[^”]*”|\"[^\"]*\")")


def station_voice(text: str, outlet: str) -> str:
    """'One of our crews went to the Stockyards' -> "One of WFAA's crews went to the Stockyards"; 'Our meteorologists are
    tracking ...' -> "WFAA's meteorologists are tracking ..." (render 1255); quoted words are left as said."""
    if not text or not outlet:
        return text or ""
    return "".join(part if _QUOTE_SPLIT_RE.fullmatch(part) else
                   _STATION_STAFF_RE.sub(lambda m: f"{outlet}'s {m.group(1)}", part)
                   for part in _QUOTE_SPLIT_RE.split(text))


# Jan 1, render 1515: KXAN Austin's "Texas bill could allow year-round fireworks sales" came with one sentence, "Local fireworks
# retailer <name> said the proposal would give businesses and customers more flexibility ...", and the caption carried it as
# written: on a Fort Worth page, "local" is Fort Worth, and the retailer is the Austin station's. In the text of another
# region's station (filters.OTHER_METRO_STATIONS), "local" before a person, a business or an agency ("Local fireworks
# retailer", "a local business owner", "local police") is that station's town, and the word goes; "local governments", "local
# control" and "local elections" are no one town's and stay, and so does anything inside quotation marks, which someone said
_LOCAL_ROLES = (r"retailers?|sellers?|vendors?|merchants?|shops?|stores?|stands?|restaurants?|bars?|bakery|bakeries|brewery|"
                r"breweries|business(?:es)?|owners?|compan(?:y|ies)|firms?|residents?|neighbors?|parents?|famil(?:y|ies)|"
                r"m[ae]n|wom[ae]n|teens?|students?|leaders?|officials?|experts?|advocates?|organizers?|pastors?|doctors?|"
                r"nurses?|farmers?|ranchers?|homeowners?|landlords?|tenants?|drivers?|fans?|shoppers?|customers?|workers?|"
                r"employees?|teachers?|veterans?|artists?|musicians?|chefs?|police|firefighters?|deputies|authorities")
_OUTLET_LOCAL_RE = re.compile(r"\b(?P<art>[Aa]n?\s+)?(?P<local>[Ll]ocal)\s+(?=(?:[\w'’-]+\s+){0,2}?(?:" + _LOCAL_ROLES + r")\b)")


def outlet_local(text: str, source: str) -> str:
    """In another region's station's text, 'Local fireworks retailer X said' -> 'Fireworks retailer X said' and 'a local
    owner said' -> 'an owner said' (render 1515); any other outlet's text, and quoted words, are left as they are."""
    from .filters import OTHER_METRO_STATIONS
    src = (source or "").lower()
    if not text or not any(re.search(r"\b" + s + r"\b", src) for s in OTHER_METRO_STATIONS):
        return text or ""

    def fix(part: str) -> str:
        def repl(m: re.Match) -> str:
            nxt = part[m.end():m.end() + 1].lower()
            art = (m.group("art") or "").strip()
            if art:
                an = bool(nxt) and nxt in "aeiou"
                return ("An" if an else "A") + " " if art[0] == "A" else ("an" if an else "a") + " "
            return "\x00" if m.group("local")[0] == "L" else ""    # "Local fireworks retailer" opens "Fireworks retailer"
        return re.sub("\x00(.)", lambda c: c.group(1).upper(), _OUTLET_LOCAL_RE.sub(repl, part))
    return "".join(part if _QUOTE_SPLIT_RE.fullmatch(part) else fix(part) for part in _QUOTE_SPLIT_RE.split(text))


# Dec 25, render 1261: WFAA's "Fort Worth police investigating fatal shooting, authorities say" came with one sentence, "A meeting
# between two men Thursday afternoon turned violent, according to police, who believe it was an isolated incident.", which never
# says anyone was shot: every run from Christmas Eve on held its caption as off its subject (`checks.off_subject`), and the page
# is closed to us. A headline that says who is investigating what is the news in a sentence of its own ("Fort Worth police are
# investigating a fatal shooting."), and it opens a caption whose sentences never name it; any other headline adds nothing
_INVESTIGATING_RE = re.compile(
    r"^(?P<who>(?:[A-Z][\w.'’-]*\s+){0,4}(?i:police|sheriff['’]s office|deputies|firefighters|fire officials|officials|"
    r"authorities|troopers|investigators))\s+(?:are\s+|is\s+)?investigat(?:ing|es?)\s+"
    r"(?P<what>(?:(?:a|an|the)\s+)?(?:(?:fatal|deadly|overnight|early-morning|possible|suspicious|apparent|weekend)\s+){0,2}"
    r"(?:shooting|stabbing|crash|fire|homicide|death|murder|hit-and-run|robbery|explosion|collision))"
    r"(?P<where>\s+(?:in|on|at|near|outside|along)\s+[^,]{3,60}?)?"
    r"(?:,\s*(?:authorities|police|officials)\s+say)?\s*$")


def investigation_sentence(title: str) -> str:
    """'Fort Worth police investigating fatal shooting, authorities say' -> 'Fort Worth police are investigating a fatal
    shooting.'; '' for a headline of any other shape."""
    m = _INVESTIGATING_RE.match(collapse_ws(title or ""))
    if not m:
        return ""
    who, what, where = m.group("who"), m.group("what"), m.group("where") or ""
    verb = "is" if re.search(r"office$", who, re.I) else "are"
    if not re.match(r"(?:a|an|the)\s", what, re.I):
        what = ("an " if what[0].lower() in "aeiou" else "a ") + what
    return f"{who[0].upper()}{who[1:]} {verb} investigating {what}{where}."


# Dec 25, render 1272: WFAA's "1 dead, 3 hospitalized after Christmas Eve crash in Collin County" came with one plain sentence,
# "A Ford F-250 failed to slow down and struck a Toyota Corolla stopped at a stop sign late Thursday.", which never says that
# anyone died or where, and the page is closed to us. A headline that counts the dead (and the hurt) after a crash, a fire or a
# shooting is the news in a sentence of its own, in the headline's words ("One person is dead and three others were hospitalized
# after a Christmas Eve crash in Collin County."), and it opens a caption whose sentences never name it, like an investigation's
# headline (render 1261)
_COUNT_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_COUNT = r"(?:\d{1,2}|" + "|".join(_COUNT_WORDS) + r")"
# Dec 27, render 1367: WFAA's "1 man killed in Dallas motel fire, officials say" names who died, which the count alone did not
# read; its one sentence ("According to Dallas Fire-Rescue, firefighters were able to contain the fire damage to the room of
# origin.") tells the fire, so it is on its subject, but never says that anyone died
_CASUALTY_NOUNS = {"man": "men", "woman": "women", "child": "children", "teen": "teens", "teenager": "teenagers", "boy": "boys",
                   "girl": "girls", "adult": "adults", "resident": "residents", "driver": "drivers", "passenger": "passengers",
                   "pedestrian": "pedestrians", "motorcyclist": "motorcyclists", "worker": "workers", "firefighter": "firefighters"}
_CASUALTY_NOUN = r"(?:people|persons?|" + "|".join(sorted(set(_CASUALTY_NOUNS) | set(_CASUALTY_NOUNS.values()),
                                                          key=len, reverse=True)) + r")"
_CASUALTY_RE = re.compile(
    r"^(?P<dead>" + _COUNT + r")\s+(?:(?P<noun>" + _CASUALTY_NOUN + r")\s+)?(?P<died>dead|killed)"
    r"(?:,?\s+(?:and\s+)?(?P<hurt>" + _COUNT + r")\s+(?:others?\s+|people\s+)?"
    r"(?P<how>(?:seriously\s+|critically\s+|badly\s+)?(?:injured|hurt|hospitalized)))?"
    r"\s+(?P<prep>after|in)\s+(?P<what>[^,]{4,80}?)"
    r"(?:,\s*(?:police|officials|authorities|deputies|troopers|DPS|firefighters|fire officials)\s+says?)?\s*$", re.I)
_CASUALTY_INCIDENT_RE = re.compile(r"\b(?:crash(?:es)?|wrecks?|collisions?|rollover|fires?|blaze|shootings?|stabbings?|"
                                   r"explosions?|hit-and-run)\b", re.I)
_PLACE_PREP_RE = re.compile(r"\s(?:in|on|at|near|along|outside|off)\s")


def _count(word: str) -> tuple[int, str]:
    n = int(word) if word.isdigit() else _COUNT_WORDS.index(word.lower()) + 1
    return n, (_COUNT_WORDS[n - 1] if 1 <= n <= len(_COUNT_WORDS) else str(n))


def casualty_sentence(title: str) -> str:
    """'1 dead, 3 hospitalized after Christmas Eve crash in Collin County' -> 'One person is dead and three others were
    hospitalized after a Christmas Eve crash in Collin County.'; '' for a headline of any other shape."""
    m = _CASUALTY_RE.match(collapse_ws(title or ""))
    if not m or not _CASUALTY_INCIDENT_RE.search(m.group("what")):
        return ""
    n, dead = _count(m.group("dead"))
    if n == 0:
        return ""
    noun = (m.group("noun") or "").lower()
    if noun and noun not in ("people", "person", "persons"):
        plural = {v: k for k, v in _CASUALTY_NOUNS.items()}
        who = (plural.get(noun, noun) if n == 1 else _CASUALTY_NOUNS.get(noun, noun))   # "1 man", "2 men"
    else:
        who = "person" if n == 1 else "people"
    if m.group("died").lower() == "killed":
        out = f"{dead.capitalize()} {who} {'was' if n == 1 else 'were'} killed"
    else:
        out = f"{dead.capitalize()} {who} {'is' if n == 1 else 'are'} dead"
    if m.group("hurt"):
        h, hurt = _count(m.group("hurt"))
        out += f" and {'one other person was' if h == 1 else hurt + ' others were'} {collapse_ws(m.group('how').lower())}"
    what = m.group("what").strip()
    head = _PLACE_PREP_RE.split(f" {what} ", maxsplit=1)[0].split()
    if not (re.match(r"(?:a|an|the)\s", what, re.I) or "'s" in what or "’s" in what
            or (head and head[-1].lower().endswith("s") and not head[-1].lower().endswith("ss"))):
        what = ("an " if what[0].lower() in "aeiou" else "a ") + what
    return f"{out} {m.group('prep').lower()} {what}."


# Jan 1, render 1515: KXAN's "Texas bill could allow year-round fireworks sales" came with one sentence, a retailer's reaction
# ("... said the proposal would give businesses and customers more flexibility without necessarily requiring stores to remain
# open every day."), which never says there is a bill, nor what it would do. A headline that says what a bill would do is the
# news in a sentence of its own, in the headline's words ("A Texas bill could allow year-round fireworks sales."), and it opens
# a caption whose sentences never name a bill, like an investigation's (render 1261)
_BILL_HEADLINE_RE = re.compile(
    r"^(?P<who>(?:(?:a|the)\s+)?(?:(?:new|proposed)\s+)?(?:Texas|state|proposed|new)\s+(?:House\s+|Senate\s+)?bills?|"
    r"(?:House|Senate)\s+Bill\s+\d+|[HS]B\s?\d+)\s+"
    r"(?P<verb>would|could|may|might|aims?\s+to|seeks?\s+to|wants?\s+to|to)\s+(?P<what>[^:;?!]{6,140}?)\s*\.?$", re.I)
_BILL_TOLD_RE = re.compile(r"\b(?:bills?|legislation|measures?|[HS]B\s?\d+)\b", re.I)


def bill_sentence(title: str) -> str:
    """'Texas bill could allow year-round fireworks sales' -> 'A Texas bill could allow year-round fireworks sales.';
    'Texas bill to ban THC sales' -> 'A Texas bill would ban THC sales.'; '' for a headline of any other shape."""
    m = _BILL_HEADLINE_RE.match(collapse_ws(title or ""))
    if not m or m.group("verb")[0].isupper():                    # a Title Case headline is no sentence to copy
        return ""
    who, verb, what = m.group("who"), m.group("verb").lower(), m.group("what").strip()
    verb = "would" if verb == "to" else verb
    if re.match(r"(?:a|the)\s", who, re.I):
        who = who[0].upper() + who[1:]
    elif not re.search(r"bills$|\d$", who, re.I):                    # "Texas bill" -> "A Texas bill", never "A HB 1625"
        first, _, rest = who.partition(" ")
        if first.lower() in ("state", "proposed", "new"):
            first = first.lower()
        who = f"A {first} {rest}"
    return f"{who} {verb} {what}."


# Dec 28, render 1374: WFAA's "Second person arrested in connection to fatal Dallas shooting, police say" came with one sentence,
# "Officers found one man dead after a shooting near the intersection of Masters Drive and Bruton Road on June 9.", which tells
# the shooting and never the arrest the headline is about, and the page is closed to us. A headline that says who was arrested
# for what is the news in a sentence of its own ("A second person has been arrested in connection to a fatal Dallas shooting,
# police say."), and it opens a caption whose sentences never name an arrest, like an investigation's (render 1261) or a
# casualty count's (render 1272)
_ARREST_ORDINALS = {"second": "second", "2nd": "second", "third": "third", "3rd": "third", "fourth": "fourth", "4th": "fourth",
                    "another": "another", "fifth": "fifth", "5th": "fifth"}
_ARREST_NOUNS = {"person": "people", "man": "men", "woman": "women", "teen": "teens", "teenager": "teenagers", "suspect": "suspects",
                 "boy": "boys", "girl": "girls", "juvenile": "juveniles", "driver": "drivers", "student": "students"}
_ARREST_NOUN = r"(?:" + "|".join(sorted(set(_ARREST_NOUNS) | set(_ARREST_NOUNS.values()), key=len, reverse=True)) + r")"
_ARREST_RE = re.compile(
    r"^(?P<ord>(?:a\s+)?(?:" + "|".join(_ARREST_ORDINALS) + r")\s+)?(?P<count>" + _COUNT + r"\s+)?"
    r"(?P<who>" + _ARREST_NOUN + r")\s+(?:(?:has|have)\s+been\s+|(?:is|are|was|were)\s+)?(?P<verb>arrested|in custody|detained)\s+"
    r"(?P<prep>in connection (?:to|with)|after|in|for|over)\s+(?P<what>[^,]{4,80}?)"
    r"(?P<says>,\s*(?:police|officials|authorities|deputies|troopers|investigators)\s+says?)?\s*$", re.I)
_ARREST_TOLD_RE = re.compile(r"\b(?:arrest(?:s|ed|ing)?|in custody|custody|booked|jailed|detained|charged|charges|"
                             r"turned (?:himself|herself|themselves) in|surrendered|apprehended|taken into)\b", re.I)
# Dec 29, render 1446: WFAA's "North Texas man arrested in connection with arson investigation following police chase, officials
# say" came with one sentence, "According to the Haltom City Police Department, officers recognized the suspect as a resident of
# the home on fire in a car, and tried to pull them over.", which never says that anyone was arrested, nor for what, and the
# caption was held as off its subject. A headline's arrest is read with the place that opens it ("North Texas man", "Fort Worth
# woman", "Dallas County teen"), an arson or a chase is what an arrest can follow too, and a chase the headline tells bare
# ("following police chase") takes its article
_ARREST_PLACE_RE = re.compile(r"(?P<place>(?:(?:North|South|East|West|Central)(?:\s+Central)?\s+)?Texas|DFW|"
                              r"(?:[A-Z][a-z]+\s+){1,2}County|(?:[A-Z][a-z]+\s+){0,2}[A-Z][a-z]+)\s+")
_ARREST_REGIONS = ("texas", "north texas", "north central texas", "south texas", "east texas", "west texas", "central texas",
                   "dfw")
_BARE_EVENT_RE = re.compile(r"\b(following|after|during)\s+(?!(?:a|an|the|his|her|their|its)\s)"
                            r"((?:police\s+|high-speed\s+)?(?:chase|pursuit|standoff|traffic stop)\b)", re.I)


def _arrest_place(title: str) -> tuple[str, str]:
    """('North Texas', 'man arrested ...') for 'North Texas man arrested ...': the place a headline's arrest opens with, and
    the rest of it; ('', the headline) when it opens with no place."""
    from .filters import _INCIDENT_CITIES
    m = _ARREST_PLACE_RE.match(title)
    if m:
        low = m.group("place").lower()
        if low in _ARREST_REGIONS or low.endswith(" county") or low in _INCIDENT_CITIES:
            return m.group("place"), title[m.end():]
    return "", title


def arrest_sentence(title: str) -> str:
    """'Second person arrested in connection to fatal Dallas shooting, police say' -> 'A second person has been arrested in
    connection to a fatal Dallas shooting, police say.'; '' for a headline of any other shape."""
    text = collapse_ws(title or "")
    place, rest = _arrest_place(text)
    counted = re.match(_COUNT + r"\s+", text, re.I) if not place else None
    if counted:                                              # "2 Arlington men arrested ..." (render 1446)
        place, after = _arrest_place(text[counted.end():])
        rest = f"{counted.group(0)}{after}" if place else text
    m = _ARREST_RE.match(rest)
    if not m or not (_CASUALTY_INCIDENT_RE.search(m.group("what"))
                     or re.search(r"\b(?:killings?|deaths?|murders?|homicides?|robber(?:y|ies)|assaults?|attacks?|"
                                  r"thefts?|burglar(?:y|ies)|carjackings?|case|arsons?|chases?|pursuits?)\b",
                                  m.group("what"), re.I)):
        return ""
    who = m.group("who").lower()
    ordinal = _ARREST_ORDINALS.get((m.group("ord") or "").lower().replace("a ", "").strip(), "")
    many = who in _ARREST_NOUNS.values()
    if m.group("count"):
        n, word = _count(m.group("count").strip())
        if n == 0:
            return ""
        many = n > 1
        singular = {v: k for k, v in _ARREST_NOUNS.items()}
        who = (_ARREST_NOUNS.get(who, who) if many else singular.get(who, who))
        named = f"{place} {who}" if place else who            # "two Fort Worth men" (render 1446)
        lead = f"{word.capitalize()} {named}" if not ordinal else f"A {ordinal} {named}"
    else:
        named = f"{place} {who}" if place else who            # "a North Texas man" (render 1446)
        if ordinal == "another":
            lead = f"Another {named}"
        elif ordinal:
            lead = f"A {ordinal} {named}"
        elif many:
            lead = named[0].upper() + named[1:]
        else:
            vowel = named[0].lower() in "aeiou" and not named.lower().startswith(("eu", "u"))   # a Euless man, a University Park teen
            lead = f"{'An' if vowel else 'A'} {named}"
    verb = m.group("verb").lower()
    out = f"{lead} {'have' if many else 'has'} been {verb}" if verb != "in custody" else f"{lead} {'are' if many else 'is'} in custody"
    what = _BARE_EVENT_RE.sub(r"\1 a \2", m.group("what").strip())     # "following a police chase" (render 1446)
    head = re.split(r"\s(?:in|on|at|near|along|outside|off|of|involving|following|after|during)\s", f" {what} ",
                    maxsplit=1)[0].split()                                    # "killings of", "investigation following"
    if not (re.match(r"(?:a|an|the|his|her|their)\s", what, re.I) or "'s" in what or "’s" in what
            or (head and head[-1].lower().endswith("s") and not head[-1].lower().endswith("ss"))):
        what = ("an " if what[0].lower() in "aeiou" else "a ") + what
    says = collapse_ws(m.group("says") or "")
    return f"{out} {m.group('prep').lower()} {what}{says}."


# a sentence that says someone died: a casualty headline's count opens a caption without one (render 1367)
_DEATH_RE = re.compile(r"\b(?:killed|kill(?:s|ing)?|dead|died|dies|dying|deaths?|deadly|fatal(?:ly)?|fatalit(?:y|ies)|"
                       r"bod(?:y|ies)|remains|homicides?|murder(?:ed|s)?|lost (?:his|her|their) li(?:fe|ves))\b", re.I)


def dallas_caption(story: Story, settings: Settings, now: datetime, category: str) -> list[str]:
    """One or two plain sentences, the way the Dallas Texas TV page writes: 'Kid Cudi joins Kanye at AT&T',
    'Things got heated between Cowboys and 49ers fans at Texas Live during the game. Arlington police responded to the scene. 🚨'"""
    kind = story.source_kind
    x = story.extra
    city = settings.brand.get("city", "Fort Worth")
    if kind == "submission":                 # a viewer's clip: their words, where, and the credit
        credit = x.get("credit") or "a viewer"
        text = _tidy(story.summary or story.title)
        return [truncate(text, 400, "…"), f"📍 {x.get('where') or city}", f"🎥 {'Photo' if x.get('photo') else 'Video'}: {credit}"]
    if kind == "video":                      # a YouTube link post: WATCH line, the channel's own first sentence, the credit
        channel = x.get("channel") or story.source
        from .filters import broadcast_slug_only
        # "REPORTED AT 4 P.M. | DEC. 31, 2026", the newscast's time stamp, is no description (render 1499)
        described = "" if broadcast_slug_only(story.summary or "") else (story.summary or "")
        lead = station_voice(_first_sentence(described, 200), channel)               # "our crews" are WFAA's (render 1255)
        title = video_title(full_video_title(story.title, described))                # a title the feed cut (render 1111)
        title = whole_video_title(title, story.title) or title                        # one YouTube cut at 100 (render 1528)
        # a lead that never says the county is ours takes the next sentence that does (render 1457)
        local = station_voice(local_place_sentence([lead] if lead else [], described, title), channel)
        if x.get("text_card"):
            # a video whose link share is spent goes out as a text card (render 1041): the card carries the headline and
            # there is nothing to watch, so no WATCH line and no "Video:" credit; the station is credited in the first comment
            return [" ".join([lead, local]) if lead and local else lead or _tidy(title)]
        parts = [f"WATCH: {truncate(title, 140, '')}"]
        if lead and not _similar(title, lead):
            parts.append(" ".join([lead, local]) if local else lead)
        parts.append(f"Video: {channel} on YouTube")
        return parts
    if kind == "nws_alert":
        # Dec 22, render 1153: the Wind Advisory for 42 counties read out all 42 (Tarrant 17th) and then the Service's stock
        # definition ("A Wind Advisory means that sustained winds of at least 20 to 30 mph are expected."), not the forecast it
        # carries ("Northwest winds 20 to 25 mph with gusts up to 40 mph expected."): a long list leads with Tarrant as the
        # headline does, and the alert's own WHAT and IMPACTS come before its stock instruction (alert_what). The count the
        # headline gives ("41 other counties") is ours, not the alert's, and the source check holds it (render 1154): the
        # caption names the alert's own WHERE ("Tarrant County and most of North and Central Texas", alert_caption_area)
        until = alert_when(story.summary or "", x.get("ends"), now, settings.tz)
        lead = (f"The National Weather Service has issued a {x.get('event', 'weather alert')} for "
                f"{alert_caption_area(x.get('area', ''), story.summary or '')}{until}.")
        what = alert_what(story.summary or "")
        if what:
            return [lead, " ".join(what)]
        instr = _first_sentence(x.get("instruction", "")) if x.get("instruction") else ""
        return [lead, instr]
    if kind == "culture":
        return [_tidy(story.title) if not story.title.rstrip().endswith(("🐂", "🏃", "🇲🇽", "⛳", "✊🏾", "🎆", "🥵", "🐸", "🎡", "💀🌼", "🎃", "🎬", "🎄", "🦃", "🥶")) else story.title.strip()]
    if kind == "nws_forecast":
        high, low, short = x.get("high"), x.get("low"), (x.get("short") or "").lower()
        try:
            if high is not None and int(high) >= 100:
                return [f"{int(high)} degrees in {city} today 🥵"]
            if low is not None and int(low) <= 32:
                return [f"Freezing tonight in {city}, low of {int(low)} 🥶"]
        except (TypeError, ValueError):
            pass
        tonight = re.search(r"Tonight: ([^.]+)\.", story.summary or "")
        night = f" {tonight.group(1)[0] + tonight.group(1)[1:].lower()} tonight." if tonight else ""
        return [f"{short.capitalize()} and a high of {high} in {city} today.{night}" if high and short else _tidy(story.title)]
    if kind == "event":
        start = x.get("start")
        rd = relative_day(dtparse.isoparse(start), now, settings.tz) if start else (x.get("when") or "")
        when = (rd[0].lower() + rd[1:]) if rd else ""          # "this Saturday", "tonight", "tomorrow"
        artist = story.title.split(" at ")[0].split(":")[0].strip()   # drop tour names: "Ty Myers: The Legal Tour" -> "Ty Myers"
        return [f"{artist} at {x.get('venue', city)} {when}. Tickets in the comments 🎟️"]
    if kind == "event_roundup":
        return [f"This weekend in {city}:"] + [f"{e.get('when', '')} – {e.get('title', '')}" for e in x.get("events", [])[:6]]
    if kind == "wanted":
        return [f"{agency_phrase(x.get('agency', 'Police'))} looking for {x.get('name')}, wanted {charge_phrase(str(x.get('charge', '')))}. "
                f"Crime Stoppers is offering up to {x.get('reward')} for information leading to an arrest.",
                f"Call {x.get('tip_phone')} or submit a tip at 469tips.com. You stay anonymous."]
    if kind == "arrest_log":
        entries = x.get("entries", [])
        return [f"Felony arrests in {city} over the last 24 hours:"] + \
               [f"{e.get('name')}{', ' + str(e['age']) if e.get('age') else ''} – {e.get('charge') or 'charges pending'}" for e in entries[:8]] + \
               [settings.brand.get("crime", {}).get("disclaimer", "")]
    if kind == "reddit":
        return [f"{_tidy(story.title)} (via r/FortWorth)"]
    # regular stories: a 2-4 sentence factual summary in two short paragraphs, like
    # "Rep. Eddie Morales Jr. of Eagle Pass filed House Bill 410. It would make it illegal for ICE agents in Texas to cover
    #  their faces." / "Supporters say agents should be identifiable. ICE says masks protect agents from being targeted."
    first = _tidy(story.title, story.summary or "")
    sents = _sentences(story.summary, title=story.title, published=story.published) if story.summary else []
    if sents and category == "weather":   # Dec 10, render 741: an evening post of a forecast whose day is spent
        local = now.astimezone(settings.tz) if now.tzinfo else now
        if len(drop_spent_day(sents, local)) < len(sents):
            # out of the text before the sentences are picked: Friday's "temperatures climb into the upper 60s to 70" is no
            # repeat of a Thursday "temperatures climb into the mid-60s" that is no longer there
            rest = " ".join(drop_spent_day(_split_sentences(collapse_ws(story.summary or "")), local))
            sents = _sentences(rest, title=story.title, published=story.published) if rest.strip() else []
    dated = arrest_date_sentence(story.summary or "", story.published, sents) if sents else ""
    if dated:                             # a months-old arrest is dated, never told as the night's (render 1135)
        sents = sents[:3] + [dated]
    elif sents and story.source_kind in ("rss", "video"):
        # Dec 29, render 1431: CBS News Texas's "Cowboys legends Witten, Woodson advance in voting process for NFL Hall of
        # Fame's 2027 class" (the AP's story under a local headline) was captioned with the four sentences its lead holds,
        # which name Roethlisberger, Anderson, Manning, Gronkowski, Peterson and Sherman and never the two Cowboys: the
        # sentence that names them came fifth, past the lead and longer than a lead sentence may be. When no sentence we keep
        # names a person the headline names, the first sentence of the text that names them follows the caption's first two
        named = headline_person_sentence(sents, story.summary or "", story.title or "")
        if named:
            sents = sents[:2] + [named]
    told = sents and story.source_kind in ("rss", "video")
    investigated = investigation_sentence(story.title or "") if told else ""
    casualty = casualty_sentence(story.title or "") if told and not investigated else ""
    opener = investigated or casualty
    if opener:                            # the lead never says what is investigated (render 1261) or who died (render 1272):
                                          # the headline's statement opens
        from .checks import off_subject
        if off_subject(" ".join(sents), story.title or "") or (casualty and not _DEATH_RE.search(" ".join(sents))):
            # Dec 27, render 1367: or the lead tells the fire and never the death the headline counts
            sents = [opener] + sents[:3]
    arrest = arrest_sentence(story.title or "") if told and not opener else ""
    if arrest and not _ARREST_TOLD_RE.search(" ".join(sents)):
        sents = [arrest] + sents[:3]      # the lead tells the shooting and never the arrest the headline is about (render 1374)
    bill = bill_sentence(story.title or "") if told and not opener and not arrest else ""
    if bill and not _BILL_TOLD_RE.search(" ".join(sents)):
        sents = [bill] + sents[:3]        # the lead is a reaction and never says there is a bill, nor what it does (render 1515)
    if sents:
        pool = sents                      # the article lead tells the story; the headline is already on the card
    else:
        pool = [first]                    # nothing but a title: one plain line, no trailing period ("Kid Cudi joins Kanye at AT&T")
    pool = pool[:4]
    tip = _missing_person_tip(story, pool) if sents else ""
    if tip:
        pool.append(tip)
    pool = [outlet_local(s, story.source) for s in pool]   # another region's "local retailer" is not ours (render 1515)
    p1, p2 = " ".join(pool[:2]), " ".join(pool[2:])
    listed, cut = promised_list(story.title, story.summary or "")
    if listed:                            # the headline promised the dates: the caption carries them
        more = [f"The full list is in the {story.source} story linked in the comments."] if cut else []
        return [p for p in (p1, p2) if p] + ["\n".join(listed)] + more
    return [p for p in (p1, p2) if p]


EV_CHARGING_QUERY = "electric vehicle charging station"
TOPIC_IMAGE_QUERIES = [  # first match wins; specific landmarks before generic beats
    ("parade of lights", "Fort Worth Parade of Lights"), ("parade", "holiday parade downtown night"), ("stockyards", "Fort Worth Stockyards"),
    ("dickies arena", "category:Dickies Arena"), ("at&t stadium", "category:AT&T Stadium"), ("cowboys", "category:AT&T Stadium"),
    ("globe life", "category:Globe Life Field"), ("rangers", "category:Globe Life Field"), ("tcu", "category:Amon G. Carter Stadium"),
    ("horned frogs", "category:Amon G. Carter Stadium"), ("mavericks", "category:American Airlines Center"), ("stars", "hockey arena ice"),
    ("texas motor speedway", "category:Texas Motor Speedway"), ("sundance square", "Sundance Square Fort Worth"),
    ("cultural district", "Fort Worth Cultural District"), ("kimbell", "Kimbell Art Museum"), ("botanic garden", "Fort Worth Botanic Garden"),
    ("zoo", "Fort Worth Zoo"), ("trinity river", "Trinity River Fort Worth"), ("panther island", "Trinity River Fort Worth"),
    ("west 7th", "Fort Worth West 7th"), ("magnolia", "Fort Worth Near Southside"), ("near southside", "Fort Worth Near Southside"),
    ("downtown", "Fort Worth downtown"), ("dfw airport", "DFW Airport terminal"), ("i-35w", "Fort Worth highway I-35W"),
    ("35w", "Fort Worth highway I-35W"), ("loop 820", "Texas highway traffic"), ("goodwill", "thrift store"), ("h-e-b", "H-E-B grocery store"),
    # a food story searches for the dish its headline names, never the food beat's barbecue plate (Dec 4, render 515: Za Zoom
    # Drive-Thru Pizza); see DISH_KEYS
    ("pizza", "pizza"), ("hamburger", "hamburger"), ("burger", "hamburger"), ("whataburger", "hamburger"), ("donut", "donuts"),
    ("doughnut", "donuts"),
    ("barbecue", "Texas barbecue brisket"), ("bbq", "Texas barbecue brisket"), ("taco", "street tacos"), ("brewery", "craft beer taproom"),
    # Dec 12, render 799: an electric-vehicle charging story searches for a charger, never the skyline (images.EV_CHARGER_FILE_WORDS)
    # (a phone's "charging station" is not one)
    ("electric vehicle charging", EV_CHARGING_QUERY), ("electric vehicle charger", EV_CHARGING_QUERY),
    ("ev charging", EV_CHARGING_QUERY), ("ev charger", EV_CHARGING_QUERY), ("ev fast-charging", EV_CHARGING_QUERY),
    ("tesla supercharger", EV_CHARGING_QUERY),
    ("gas prices", "gasoline pump nozzle fueling car"), ("gasoline", "gasoline pump nozzle fueling car"), ("price of gas", "gasoline pump nozzle fueling car"),
    ("pump prices", "gasoline pump nozzle fueling car"),
    ("thanksgiving", "roast turkey Thanksgiving food"), ("christmas", "Christmas lights downtown"), ("halloween", "Halloween decorations"),
    ("police", "police car lights"), ("arlington", "Arlington Texas downtown"), ("haslet", "Fort Worth suburb"), ("keller", "Keller Texas"),
]


# the beat searches that are a view of a place (a downtown street, a suburb), not of anything the story is about
CITY_VIEW_KEYS = {"downtown", "arlington", "haslet", "keller"}

# Dec 31, render 1495: TCU Athletics' "Preview: at No. 3 Houston" (men's basketball, at Houston) searched "category:Amon G.
# Carter Stadium" for the school's name, and Commons answered with a view of downtown Fort Worth filed in that category. In
# a sports story a team's name brings its venue's search only as it brings the library's photos of it (library.venue_fits):
# for a game there, and a football stadium never for another sport (library.another_sport). A venue the headline names is
# its own search (the "at&t stadium" and "globe life" keys); an arena deal filed as business keeps its arena's
TEAM_VENUE_KEYS = {"tcu": "tcu-football", "horned frogs": "tcu-football", "cowboys": "att-stadium",
                   "rangers": "globe-life-field", "mavericks": "aac"}

# a dish is the picture only for a food or business story whose headline names it: "officers stop at Whataburger in New Mexico"
# is a prisoner's escape, and an Italian restaurant whose menu lists pizza is not a pizza story
DISH_KEYS = {"pizza", "hamburger", "burger", "whataburger", "donut", "doughnut"}
DISH_CATEGORIES = ("food", "business")


def beat_key_in(key: str, text: str) -> bool:
    """A beat keyword counts as a whole word, plural included. Dec 4, render 515: CultureMap's "Speedy new drive-thru pizza
    concept zooms toward north Fort Worth" (Za Zoom Drive-Thru Pizza) found "zoo" inside "zooms" and "Zoom" and went out
    with a Fort Worth Zoo turtle."""
    return re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?:s|es)?(?![a-z0-9])", text) is not None


# Dec 23, render 1199: the City of Fort Worth's "City prepared to provide emergency overflow shelter in cold weather" (beds for
# people on the night of a hard freeze) searched "dogs at animal shelter": render 414's rule for pets read every shelter in a
# headline as a kennel, and every rescue as an animal's (the saved drafts had Dallas firefighters pulling a woman from a manhole
# and a Bedford trench rescue searching for dogs too). An emergency, overflow, warming, homeless, night, family or women's
# shelter houses people, a charity that runs one (the Red Cross, Union Gospel Mission) says so, and "shelter in place" is an
# order, not a building: such a story searches for nothing, since neither a kennel nor the skyline (render 870) stands in for
# the people in it. A rescue is an animal's only beside an animal word; a shelter nothing marks as one for people is still an
# animal shelter.
PEOPLE_SHELTER_RE = re.compile(
    r"\b(?:emergency|overflow|warming|cold[- ]weather|inclement[- ]weather|winter|freeze|homeless|night|life|family|families|"
    r"women[’']?s|men[’']?s|domestic[- ]violence|youth|teen|veterans?[’']?|storm|tornado|severe[- ]weather|hurricane|evacuation)"
    r"\s+shelters?\b|\bshelter(?:ing|s|ed)?[- ]in[- ]place\b|\bshelter beds?\b|\bhomeless(?:ness)?\b|\bunhoused\b|"
    r"\b(?:red cross|salvation army|union gospel mission|warming cent(?:er|re)s?)\b", re.I)


def topic_image_query(story: Story, default: str) -> str:
    """A search phrase for the story's beat. A holiday named as a date ('Gas prices drop ahead of Thanksgiving') is not
    the subject (Nov 22: the gas story searched 'Thanksgiving dinner table' and found strangers at a family table), and a
    beat search asks for things, not people."""
    from .images.library import (_DINING_SUBJECT_RE, _FACILITY_SUBJECT_RE, FOOTBALL_STADIUM_TOPICS, NOT_ARLINGTON_TX_RE,
                                  another_sport, city_view_misfit, headline_elsewhere, topic_excluded, venue_fits)
    from .images.subject import story_sport
    # Dec 27, render 1347: the 52 Faces note's "It is sponsored by Central Market and H-E-B ." gave a parent's profile the
    # search "H-E-B grocery store": the outlet's sponsor line and series note are not the story, and name no beat
    kept = [s for s in re.split(r"(?<=[.!?])\s+", story.summary or "") if s and not is_boilerplate(s)]
    whole = f"{story.title} {' '.join(kept)}"
    text = whole.lower()
    if _FACILITY_SUBJECT_RE.search(story.title or ""):
        # Nov 30, render 414: "Where to help Tarrant area pets this holiday season" searched "Arlington Texas downtown" (for
        # "Arlington Animal Services" in the lead) and found the Arlington Public Library: a story about animals or a building
        # searches for them, never for the city it is in
        if PEOPLE_SHELTER_RE.search(story.title or ""):
            return ""                     # Dec 23, render 1199: beds for people are no kennel, and no skyline stands in
        if re.search(r"\b(?:pets?|dogs?|cats?|pupp(?:y|ies)|kittens?|animals?|adopt\w*|shelters?)\b", story.title or "", re.I):
            return "dogs at animal shelter"
        return default if default not in ("Fort Worth skyline",) else ""
    category = story.category or story.category_hint or "other"
    title = (story.title or "").lower()
    elsewhere = headline_elsewhere(story.title)
    for key, query in TOPIC_IMAGE_QUERIES:
        if not beat_key_in(key, text):
            continue
        if key == "arlington" and not beat_key_in(key, NOT_ARLINGTON_TX_RE.sub(" ", text)):
            continue                  # Dec 19, render 1034: Arlington Heights is in Fort Worth (library.NOT_ARLINGTON_TX_RE)
        if elsewhere and "fort worth" in query.lower() and not (key in CITY_VIEW_KEYS - {"downtown"} and beat_key_in(key, title)):
            # Dec 17, render 952: WFAA's "Grapevine education program sues city over zoning restrictions ..." searched "Fort
            # Worth downtown" for its summary's "forcing it out of its downtown location" (downtown Grapevine): a headline set
            # in another city searches for no Fort Worth place, as the library takes none (library.headline_elsewhere); a
            # town's own view stays with city_view_misfit (the Haslet search, for a headline that names Haslet)
            continue
        if key in DISH_KEYS and (category not in DISH_CATEGORIES or not beat_key_in(key, title)):
            continue
        if key == "stars" and category != "sports":
            continue                  # Dec 4, render 521: a film's star is not the Dallas Stars' rink
        venue = TEAM_VENUE_KEYS.get(key)
        if venue and category == "sports" and (not venue_fits(venue, whole, story.title) or venue in FOOTBALL_STADIUM_TOPICS
                                               and another_sport(whole, story_sport(story.source, story.url))):
            # Dec 31, render 1495: a road game, or another sport, is not the team's stadium; and the team is the story's
            # subject, so no later beat stands in for it either ("Cowboys star CeeDee Lamb" is no hockey rink, and a
            # Thanksgiving game no roast turkey)
            return default
        if key in CITY_VIEW_KEYS and city_view_misfit(story.title or "", category, ("downtown",) if key == "downtown" else ()):
            # Dec 6, render 601: NBC 5's "Arlington nursing graduate enters high-demand field as Texas faces shortage" searched
            # "Arlington Texas downtown" for the word "Arlington" and found a 1950s Arlington State College homecoming parade:
            # a place's name says where the story is, and a view of the place stands in only for a story about the place
            continue
        if key == "police" and category not in POLICE_BEAT_CATEGORIES:
            # Dec 3, render 478: WFAA's story about an Arlington police sergeant's youth mentorship program (community) searched
            # "police car lights" for the word "police" in its lead and found blue police lights over marchers on a night street:
            # the police beat's picture is for a crime, a crash or breaking news, and nothing stands in for the story's own subject
            return default
        if key == "christmas" and _DINING_SUBJECT_RE.search(story.title or ""):
            continue                  # Dec 18, render 999: a meal out on Christmas Day is not the season's lights downtown
        if not (key in ("thanksgiving", "christmas") and topic_excluded(key, text)):
            return query
    return default


POLICE_BEAT_CATEGORIES = ("crime", "traffic", "breaking")
_POLICE_BEAT_RE = re.compile(r"\bpolice (?:car )?lights\b", re.I)


def police_beat_misfit(image_query: str, category: str) -> bool:
    """A police-lights beat picture for a story that is not a crime, a crash or breaking news."""
    return bool(_POLICE_BEAT_RE.search(image_query or "")) and (category or "other") not in POLICE_BEAT_CATEGORIES


def template_copy(story: Story, settings: Settings, now: datetime) -> PostCopy:
    b = settings.brand
    handle = b.get("handle", "@FortWorthTexasTV")
    category = story.category or story.category_hint or "other"
    emoji = CATEGORY_EMOJI.get(category, "📍")
    cta = f"Follow {handle} for more 📲"
    location = guess_location(story, settings)
    kind = story.source_kind
    first_comment = f"Source: {story.source} {story.url}\n{{photo_credit}}\nDM us your videos & photos 📲"
    image_query = DEFAULT_IMAGE_QUERIES.get(category, "Fort Worth skyline")
    headline = escalated_alarm(team_headline(_tidy(smart_headline(story.title, 110), story.summary or ""), story), story.summary or "")

    if kind == "nws_alert":
        until = alert_when(story.summary or "", story.extra.get("ends"), now, settings.tz)
        lines = [f"⚠️ {story.extra.get('event', 'Weather Alert')} for {alert_area(story.extra.get('area', ''))}{until}"]
        if story.extra.get("instruction"):
            lines.append(truncate(story.extra["instruction"], 220))
        lines += ["Stay safe out there, Fort Worth 💜", cta]
        # render 1155: the card's "Tarrant and 41 other North Texas counties" took in Waco, Temple and Killeen: the card names
        # the alert's own WHERE as its caption does, else counts the counties without naming a region
        event, area = story.extra.get('event', 'Weather alert'), story.extra.get('area', '')
        headline = f"{event} for {alert_caption_area(area, story.summary or '', count=True)}{until}"
        if len(headline) > 110:
            headline = f"{event} for {alert_area(area, short=True)}{until}"
        headline = truncate(headline, 110, "")
        first_comment = f"Source: National Weather Service {story.url}\n{{photo_credit}}"
        image_query = alert_image_query(story.extra.get("event", ""))
    elif kind == "nws_forecast":
        high, low, short = story.extra.get("high"), story.extra.get("low"), story.extra.get("short")
        lines = ["Good morning, Fort Worth ☀️", f"Today: {short}, high near {high}°" if high else truncate(story.summary, 160)]
        if low:
            lines.append(f"Tonight: low near {low}°")
        lines += [f"📍 {location}", cta]
        headline = truncate(f"Fort Worth forecast: {str(short).lower()}, high near {high}" if high and short else "Today's Fort Worth forecast", 110, "")
        first_comment = f"Source: National Weather Service {story.url}\n{{photo_credit}}"
        image_query = "Fort Worth skyline sunrise"
    elif kind == "event":
        start = story.extra.get("start")
        when_word = relative_day(dtparse.isoparse(start), now, settings.tz) if start else story.extra.get("when", "Soon")
        lines = [f"{when_word} at {story.extra.get('venue', 'Fort Worth')} 🎟️", story.title.split(" at ")[0],
                 story.extra.get("when", ""), "Tickets in the comments 👇", f"📍 {story.extra.get('city', 'Fort Worth')}, TX", cta]
        first_comment = f"🎟️ Tickets: {story.url}\n{{photo_credit}}\nDM us your videos & photos 📲"
        headline = truncate(f"{story.title.split(' at ')[0].split(':')[0].strip()} at {story.extra.get('venue', 'Fort Worth')}, {story.extra.get('when', when_word)}", 110, "")
        genre = str(story.extra.get("genre", "")).lower()
        image_query = {"country": "country music concert stage", "basketball": "basketball arena game", "rodeo": "rodeo arena bull riding",
                       "comedy": "comedy show stage microphone", "hockey": "hockey arena", "football": "football stadium crowd",
                       "hip-hop/rap": "hip hop concert crowd", "pop": "pop concert lights", "rock": "rock concert crowd"}.get(genre, "concert crowd lights")
    elif kind == "event_roundup":
        lines = ["This weekend in Fort Worth 🎟️"] + [f"• {e.get('when', '')} – {e.get('title', '')}" for e in story.extra.get("events", [])[:6]]
        lines += ["Tickets in the comments 👇", cta]
        headline = "This weekend in Fort Worth"
        first_comment = "🎟️ Tickets:\n" + "\n".join(f"{e.get('title', '')}: {e.get('url', '')}" for e in story.extra.get("events", [])[:6]) + "\n{photo_credit}"
    elif kind == "wanted":
        x = story.extra
        city_name = x.get("city") or settings.brand.get("city", "Fort Worth")
        lines = [f"🚨 WANTED in {city_name}: {x.get('name')}",
                 f"Wanted by the {x.get('agency')} {charge_phrase(str(x.get('charge', '')))}.",
                 f"Crime Stoppers will pay up to {x.get('reward')} for information leading to an arrest. Call {x.get('tip_phone')} or submit a tip at 469tips.com. You stay anonymous.",
                 f"📍 {city_name}, TX", "Share this post 🔁"]
        headline = truncate(f"{agency_phrase(x.get('agency', 'Police')).replace(' are', '').replace(' is', '')} searching for {x.get('name')}, wanted {charge_phrase(str(x.get('charge', '')))}", 110, "")
        first_comment = f"Source: {x.get('agency')} most wanted {story.url}\n{{photo_credit}}\nTips: {x.get('tip_url')}"
        location = f"{city_name}, TX"
    elif kind == "arrest_log":
        entries = story.extra.get("entries", [])
        lines = [f"Fort Worth arrest log 🚔 Felony bookings, last {story.title.split('last ')[-1] if 'last ' in story.title else '24 hours'}"]
        lines += [f"• {e.get('name')}{', ' + str(e['age']) if e.get('age') else ''} — {e.get('charge') or 'charges pending'}" for e in entries[:8]]
        lines += [settings.brand.get("crime", {}).get("disclaimer", "All suspects are presumed innocent until proven guilty."), cta]
        headline = f"{len(entries)} felony arrests in Fort Worth over the last 24 hours"
        first_comment = f"Source: Fort Worth Police Department public arrest records {story.url}\n{{photo_credit}}"
        image_query = "police car lights night"
    elif kind == "culture":
        lines = [story.title.strip(), f"📍 {location}", cta]
        headline = truncate(re.sub(r"[^\w\s,.'&:/()-]", "", story.title).strip(), 110, "") or truncate(story.extra.get("name") or story.title, 110, "")
        first_comment = (f"More: {story.url}\n" if story.url else "") + "{photo_credit}\nDM us your videos & photos 📲"
        image_query = story.extra.get("image_query", image_query)
    elif kind == "submission":
        credit = story.extra.get("credit") or "a viewer"
        where = story.extra.get("where") or location
        kind_word = "Photo" if story.extra.get("photo") else "Video"
        lines = [truncate(_tidy(story.summary or story.title), 400, "…"), f"📍 {where}", f"🎥 {kind_word}: {credit}", cta]
        headline = truncate(story.title, 110, "")
        first_comment = f"🎥 {credit}\n{{photo_credit}}\nDM us your videos & photos 📲"
    elif kind == "video":
        channel = story.extra.get("channel") or story.source
        from .filters import broadcast_slug_only
        described = "" if broadcast_slug_only(story.summary or "") else (story.summary or "")   # a time stamp (render 1499)
        lead = station_voice(_first_sentence(described, 200), channel)               # "our crews" are WFAA's (render 1255)
        title = video_title(full_video_title(story.title, described))                # a title the feed cut (render 1111)
        title = whole_video_title(title, story.title) or title                        # one YouTube cut at 100 (render 1528)
        said = [lead] if lead and not _similar(title, lead) else []
        local = station_voice(local_place_sentence(said, described, title), channel)   # Tarrant County's (render 1457)
        said = [" ".join([*said, local])] if said and local else said
        lines = [f"WATCH: {truncate(title, 140, '')}"] + said + [f"Video: {channel} on YouTube"]
        if story.extra.get("text_card"):
            lines = [" ".join([lead, local]) if lead and local else lead or _tidy(title)]   # nothing to watch (render 1041)
        headline = truncate(title, 110, "")
        first_comment = f"Source: {channel} on YouTube {story.url}"
    elif kind == "reddit":
        lines = ["Trending on r/FortWorth 👀", truncate(story.title, 140), f"📍 {location}", cta]
    else:
        title_line = truncate(story.title, 120, "")
        if is_somber(story):
            lines = [f"🚨 {title_line}"]
            cta = f"We'll share updates as police release them. Follow {handle} 📲"
        else:
            lines = [hook_for(story, category), title_line]
        if story.summary and story.summary.lower()[:40] != story.title.lower()[:40]:
            lines.append(truncate(story.summary, 230))
        lines += [f"📍 {location}", cta]

    hashtags = settings.hashtags_for(category)
    if kind == "wanted":
        hashtags = ["#Wanted", "#CrimeStoppers"] + hashtags
    if kind in ("rss", "reddit"):
        image_query = topic_image_query(story, image_query)
    if (settings.brand.get("caption", {}) or {}).get("style", "dallas") == "dallas":
        lines = dallas_caption(story, settings, now, category)
    return PostCopy(
        skip=False, skip_reason="", category=category if category in CATEGORIES else "other",
        headline=headline, caption="\n\n".join(l for l in lines if l), first_comment=first_comment,
        hashtags=hashtags, image_query=image_query, location=location,
    )


# --------------------------------------------------------------------------- finalize
def strip_emoji(text: str) -> str:
    """Dec 8, render 655: FOX 4's YouTube title "The TCU School of Business has a new resident🤖A robot named Benji." lost its
    emoji and the caption read "has a new residentA robot named Benji." An emoji set between two words is their separator:
    after a word and before a capital it opens the next phrase (": "); between any other two words, or after a sentence's
    end ("Game day!🏈The Frogs"), it is a space."""
    text = _EMOJI_BEFORE_CAPITAL_RE.sub(": ", text or "")
    text = _EMOJI_BETWEEN_WORDS_RE.sub(" ", text)
    return EMOJI_RE.sub("", text)


def name_the_womens_team(caption: str, headline: str, source: str, url: str) -> str:
    """Nov 28, render 346: TCU women's basketball's "No. 15 TCU led by as many as 21 points ... 89-74 victory over Mississippi
    State" never said which TCU team played; the men's team was playing the same week. When a team's own feed is a women's
    sport and neither the caption nor the headline says "women", the school's first mention names the team. Only a team's own
    feed ("TCU Athletics (women's basketball)") names a team: Dec 30, render 1454, CBS Texas's video of county officials'
    swearing-in was credited "Video: CBS Texas women's basketball on YouTube"."""
    from .images.subject import story_sport
    if not re.search(r"\bAthletics\b", source or ""):
        return caption
    sport = story_sport(source, url)
    if not sport.startswith("women's") or re.search(r"\bwom[ae]n|\blady\b", f"{caption} {headline}", re.I):
        return caption
    school = re.split(r"\s+(?:Athletics|Sports)\b|\s*\(", source or "", maxsplit=1)[0].strip()
    if school and re.search(r"\b" + re.escape(school) + r"\b(?!['’]s)", caption):
        return re.sub(r"\b" + re.escape(school) + r"\b(?!['’]s)", f"{school} {sport}", caption, count=1)
    return f"{school} {sport}: {caption}" if school else caption


# Dec 15, render 903: the Fort Worth Report's summary carried the ballet's title as a link, "will present “ Frida ,” a dance
# production", and the caption was drafted "present “ Frida,” a dance production"; render 863 had "The cast of “ Avengers:
# Doomsday ” shared". A curly double quote never takes a space on its inside. The single ‘ is left alone: the feeds also
# use it, spaced, for a mangled apostrophe ("Marvel Studios ‘ Avengers"), and closing that up would open a quote
_OPEN_QUOTE_SPACE_RE = re.compile(r"“[ \t]+(?=\S)")
_CLOSE_QUOTE_SPACE_RE = re.compile(r"(?<=\S)[ \t]+”")


# Dec 21, render 1133: NBC 5's headline "‘The backbone to our family': Loved ones remember victims of Arlington crash" went on
# the card as typed, a curly quote closed by a straight one. A quote the outlet opened with a curly ‘ closes with ’: the
# first straight mark after it that ends a word (never one inside a word, "can't") is its close. A headline typed straight
# throughout keeps its straight marks
_CURLY_OPEN_RE = re.compile(r"(?:^|(?<=[\s(\[—–-]))‘(?=\S)")
_SINGLE_CLOSE_RE = re.compile(r"’|(?<=\S)'(?!\w)")


def pair_single_quotes(text: str) -> str:
    """'‘The backbone to our family': Loved ones ...' -> '‘The backbone to our family’: Loved ones ...' (render 1133)."""
    text = text or ""
    for m in list(_CURLY_OPEN_RE.finditer(text)):
        close = _SINGLE_CLOSE_RE.search(text, m.end())
        if close and close.group(0) == "'":
            text = text[:close.start()] + "’" + text[close.end():]
    return text


# Dec 23, render 1181: CBS News Texas's summary typed "Dallas police​ are asking for help ..." with a zero-width space after
# "police", and the caption carried it: unseen on the page, it splits the word for search and shows as a box in some apps.
# Zero-width spaces, word joiners, byte-order marks and soft hyphens go from the caption and the headline (a zero-width
# joiner stays: it holds an emoji together)
_INVISIBLE_RE = re.compile("[\u200b\u2060\ufeff\u00ad]")


def strip_invisible(text: str) -> str:
    """'Dallas police\u200b are' -> 'Dallas police are' (render 1181)."""
    return _INVISIBLE_RE.sub("", text or "")


def close_quote_spaces(text: str) -> str:
    """'present “ Frida ,” a' -> 'present “Frida ,” a' (the comma's own space goes elsewhere); '“ Avengers ”' -> '“Avengers”'."""
    return _CLOSE_QUOTE_SPACE_RE.sub("”", _OPEN_QUOTE_SPACE_RE.sub("“", text))


def finalize(copy: PostCopy, story: Story, settings: Settings) -> PostCopy:
    cap_cfg = settings.brand.get("caption", {}) or {}
    caption = close_quote_spaces(URL_RE.sub("", strip_invisible(copy.caption)))
    caption = name_the_womens_team(caption, copy.headline or story.title, story.source, story.url)
    caption = HASHTAG_RE.sub("", caption)
    caption = re.sub(r"[ \t]+\n", "\n", caption)
    caption = re.sub(r"\n{3,}", "\n\n", caption).strip()
    if len(caption) > 900:
        caption = truncate(caption, 900)
    if not cap_cfg.get("emoji", True):
        caption = strip_emoji(caption)
        caption = re.sub(r"[ \t]+\n", "\n", caption)
        caption = re.sub(r"\n[ \t]+", "\n", caption)          # "📍 Keller" -> "Keller", not " Keller"
        caption = re.sub(r"[ \t]{2,}", " ", caption).strip()
    if cap_cfg.get("style", "dallas") == "dallas":
        handle = settings.brand.get("instagram_handle") or settings.brand.get("handle", "")
        cta = str(cap_cfg.get("cta") or "").format(instagram_handle=handle, handle=settings.brand.get("handle", handle)).strip()
        if cta and handle and handle.lower() not in caption.lower():
            caption = f"{caption}\n\n{cta}".strip()
    tags = [clean_hashtag(t) for t in copy.hashtags] if cap_cfg.get("hashtags", False) else []
    tags = [t for t in tags if t]
    text = story.text()
    if cap_cfg.get("hashtags", False):
        for topic, topic_tags in TOPIC_HASHTAGS.items():
            if topic in text:
                tags.extend(t for t in topic_tags if t not in tags)
        for t in settings.hashtags_for(copy.category):
            if t not in tags:
                tags.append(t)
    seen: set[str] = set()
    tags = [t for t in tags if not (t.lower() in seen or seen.add(t.lower()))][:8]
    first_comment = copy.first_comment.strip()
    if story.extra.get("credit") and story.extra["credit"] not in first_comment:
        first_comment = f"🎥 {story.extra['credit']}\n" + first_comment       # submitted clips are credited here, not in the caption
    if story.url and story.url not in first_comment and story.source_kind != "culture":
        first_comment = f"Source: {story.source} {story.url}\n" + first_comment
    tag = story.extra.get("social_tag")
    if tag and tag not in first_comment:
        first_comment = first_comment.replace(f"Source: {story.source} ", f"Source: {story.source} {tag} ", 1) if f"Source: {story.source} " in first_comment else f"{tag}\n" + first_comment
    if "{photo_credit}" not in first_comment:
        first_comment += "\n{photo_credit}"
    headline = pair_single_quotes(close_quote_spaces(headline_marks(strip_invisible(copy.headline)))).strip().rstrip(".")
    if story.source_kind in ("rss", "video") and not story.official:
        headline = strip_section_label(headline)
    headline = compound_verbs(drop_headline_teaser(clean_headline_tags(headline)))
    headline = escalated_alarm(smart_headline(headline, 120) if len(headline) > 120 else headline, story.summary or "")
    return copy.model_copy(update={"caption": caption, "hashtags": tags, "first_comment": first_comment,
                                   "headline": headline or pair_single_quotes(smart_headline(story.title, 110))})


# Nov 27, render 303: MLB.com's "RHP Jiménez continues comeback story, agrees to Minors deal with Rangers (source)" went on the
# card as written: an outlet's sourcing tag is not part of a headline, and a scout's abbreviation is not how a reader says it
_HEADLINE_TAG_RE = re.compile(r"\s*\((?:source|sources|report|reports|per report|per source|per sources|official|video|photos?|"
                              r"watch|update|updated|developing)\)\s*$", re.I)
_POSITION_ABBR = {"RHP": "Right-hander", "LHP": "Left-hander"}


# Dec 23, render 1185: KXAN's "Texas bill could rollback campus speech rules challenged by students" went on the card with the
# noun where the verb goes: after "could", "would", "will" ..., "rollback" is "roll back" (and "shutdown", "setup", "pickup")
_COMPOUND_VERBS = {"rollback": "roll back", "shutdown": "shut down", "setup": "set up", "pickup": "pick up", "breakup": "break up",
                   "backup": "back up", "workout": "work out", "layoff": "lay off", "lockdown": "lock down", "cleanup": "clean up",
                   "payback": "pay back", "takeover": "take over", "handout": "hand out", "sellout": "sell out", "shutoff": "shut off",
                   "buyout": "buy out", "pullback": "pull back", "crackdown": "crack down", "lookup": "look up", "login": "log in"}
_COMPOUND_VERB_RE = re.compile(r"\b((?:could|would|will|should|may|might|must|can|cannot|can't|won't|wouldn't|couldn't|"
                               r"shouldn't|didn't|doesn't|don't)\s+)(" + "|".join(_COMPOUND_VERBS) + r")\b", re.I)


def compound_verbs(headline: str) -> str:
    """'Texas bill could rollback campus speech rules' -> 'Texas bill could roll back campus speech rules'; the noun stays a
    noun elsewhere ('Rollback of campus speech rules')."""
    def fix(m: re.Match) -> str:
        verb = _COMPOUND_VERBS[m.group(2).lower()]
        return m.group(1) + (verb.title() if m.group(2)[0].isupper() else verb)    # "Will Shutdown" -> "Will Shut Down"
    return _COMPOUND_VERB_RE.sub(fix, headline or "")


def clean_headline_tags(headline: str) -> str:
    """'RHP Jiménez ... deal with Rangers (source)' -> 'Right-hander Jiménez ... deal with Rangers'."""
    h = _HEADLINE_TAG_RE.sub("", headline or "").strip()
    first = h.split(" ", 1)
    if first and first[0] in _POSITION_ABBR:
        h = _POSITION_ABBR[first[0]] + (" " + first[1] if len(first) > 1 else "")
    return h


# Dec 8, render 659: WFAA's "North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote." went on the
# card whole: the outlet's teaser points at its own article, which our post does not carry (the caption already drops teaser
# sentences, `_TEASER_RE`). A teaser sentence after a whole first sentence, or a bare ": What to know" / ": How to watch" tail,
# is cut from the card. A question before it stays with its teaser ("Flying out of DFW? Here's what to know"), and a colon tail
# that carries more ("What to know, how to watch as USWNT aim to ...") is the headline's own news.
_HEADLINE_TEASER_RE = re.compile(
    r"(?<=[.!])\s+(?:here[’']s|here is|here are|find out|learn|see|this is|what (?:to|we) know|what you need to know|"
    r"how to (?:watch|vote|stream|listen|apply|help))\b[^.!?]*[.!?]?\s*$|"
    r":\s+(?:what (?:to|we) know|what you need to know|how to (?:watch|vote|stream|listen))\s*[.!]?\s*$", re.I)


def drop_headline_teaser(headline: str) -> str:
    """'North Texas mascots up for multiple honors in 2026 Mascot Awards. Here's how to vote' -> 'North Texas mascots up for
    multiple honors in 2026 Mascot Awards'; 'MLB officially enters lockout: What to know' -> 'MLB officially enters lockout'.
    What is left must still be a headline (four words or more)."""
    h = headline or ""
    m = _HEADLINE_TEASER_RE.search(h)
    if not m:
        return h
    head = h[:m.start()].rstrip(" .:;,–—-")
    return head if len(head.split()) >= 4 else h


# an outlet's section label is not part of the headline: FOX 4's "Dallas Weather: First freeze warning of the season takes
# effect tonight across parts of North Texas" went on a Fort Worth card with "Dallas Weather:" in front (Nov 24)
# Dec 5, render 562: FOX 4's "LIVE Dallas weather: Tornado watch issued for parts of North Texas as severe storms develop" went
# on the card whole: the live blog's marker in front and a lowercase "weather" let the label through. A live blog's marker
# ("LIVE:", "LIVE UPDATES:") is the outlet's page furniture too; "Live music returns ..." is a headline.
_LIVE_MARKER = r"(?:LIVE(?: UPDATES| BLOG| COVERAGE)?|Live (?:updates|blog|coverage))"
_SECTION_LABEL_RE = re.compile(r"^(?:" + _LIVE_MARKER + r"\s*[:|–-]?\s+)?"
                               r"(?:(?:Dallas|DFW|Dallas-Fort Worth|North Texas|Fort Worth|Texas|FOX 4|NBC 5|NBC DFW|WFAA|CBS Texas|"
                               r"CBS News Texas|KERA|KXAN|KHOU|KVUE|KENS)\s+)?(?:[Ww]eather|[Tt]raffic|First Alert|Weather Alert|Weather Live|"
                               r"Weather Update)\s*(?:[Ll]ive|[Uu]pdates?|[Aa]lert)?\s*:\s+(?=[A-Z0-9\"“‘'])")
_LIVE_LABEL_RE = re.compile(r"^" + _LIVE_MARKER + r"\s*[:|–-]\s+(?=[A-Z0-9\"“‘'])")


# a team's own site writes for its fans: Nov 25, TCU Athletics' "Preview: Fort Myers Tip-Off" named neither TCU nor the sport
_TEAM_SITE_RE = re.compile(r"^TCU Athletics(?: \(([^)]+)\))?$")
_TEAM_LABEL_RE = re.compile(r"^(Preview|Recap|Notebook|Notes|Postgame|Pregame|Gameday|Game Day|Quotes|Highlights)\s*[:|–-]\s*", re.I)


def team_headline(headline: str, story: Story) -> str:
    m = _TEAM_SITE_RE.match(story.source or "")
    if not m or re.search(r"\b(?:tcu|frogs)\b", headline or "", re.I):
        return headline
    lead = f"TCU {m.group(1) or ''}".strip()
    label = _TEAM_LABEL_RE.match(headline)
    if label:
        return truncate(f"{lead} {label.group(1).lower()}: {headline[label.end():]}", 110, "")
    return truncate(f"{lead}: {headline}", 110, "")


# Dec 24, render 1219: FOX 4's "Trackdown: Thief nabs pricey Christmas tree from Fort Worth Home Depot in broad daylight" was
# drafted with the station's crime-appeal segment in front of the headline. A station's franchise label ("Trackdown:") or its
# claim to the story ("EXCLUSIVE:") is the outlet's page furniture: on our card it reads as our segment or our scoop
_SEGMENT_LABEL_RE = re.compile(r"^(?:FOX 4(?:['’]s)?\s+)?(?:Trackdown|TRACKDOWN|EXCLUSIVE|Exclusive)\s*[:|–-]\s+(?=[A-Z0-9\"“‘'])")


def strip_section_label(headline: str) -> str:
    out = _SEGMENT_LABEL_RE.sub("", _LIVE_LABEL_RE.sub("", _SECTION_LABEL_RE.sub("", headline or "")))
    return out if len(out.split()) >= 4 else headline


def cut_off(text: str) -> bool:
    """A feed teaser that stops mid-sentence: 'Kyrie Irving scored 25 points ... to beat the Los Angeles...'."""
    t = collapse_ws(text or "").rstrip()
    return bool(t) and (t.endswith(("...", "…", "[…]")) or not t.endswith((".", "!", "?", '"', "”", "’", ")")))


def salvage_lead(text: str, min_words: int = 8) -> str:
    """The complete opening clause of a wire lead the feed cut off, ended with a period: 'Joaquín Valiente scored two
    second-half goals in a 2-minute span, Samuel Sarver added ... beat the Portland Timbers 3-0 in Game 1...' ->
    'Joaquín Valiente scored two second-half goals in a 2-minute span.' Only for game recaps (the score is on the card);
    a news lead cut at a comma can drop the part that matters ('The fire was contained, but two firefighters ...')."""
    t = re.sub(r"\s*(\.\.\.|…|\[…\])\s*$", "", collapse_ws(text or ""))
    t = _DATELINE_RE.sub("", t)
    whole = salvage_day_cut(t, min_words)
    if whole:
        return whole
    cut = t.rfind(", ")
    while cut > 0:
        head = t[:cut].rstrip(" ,;:")
        if (len(head.split()) >= min_words and head.count('"') % 2 == 0 and head.count("“") == head.count("”")
                and not _APPOSITIVE_RE.search(head) and _GAME_VERB_RE.search(head)):
            return head + "."
        cut = t.rfind(", ", 0, cut)
    return ""


# Nov 26, render 279: AP's "... as the Predators beat Dallas 3-1 on..." lost only the day: the sentence before " on" is whole
_DAY_CUT_RE = re.compile(r"(?<=\d)\s+on\s*$|\s+on\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
                         r"(?:\s+(?:night|afternoon|morning|evening))?\s*$", re.I)


def salvage_day_cut(text: str, min_words: int = 8) -> str:
    """A wire recap sentence the feed cut right after its score ('... beat Dallas 3-1 on...'), ended where the day would start."""
    t = re.sub(r"\s*(\.\.\.|…|\[…\])\s*$", "", collapse_ws(text or ""))
    day = _DAY_CUT_RE.search(t)
    if not day:
        return ""
    head = t[:day.start()].rstrip(" ,;:")
    if (len(head.split()) >= min_words and head.count('"') % 2 == 0 and head.count("“") == head.count("”")
            and _GAME_VERB_RE.search(head)):
        return head + "."
    return ""


# Nov 26, render 279: AP's lead spelled "Mavrick Bourque" under WFAA's headline "Mavrik Bourque", and the caption took the
# lead's spelling: a person the headline names keeps the headline's spelling
_NAME_PAIR_RE = re.compile(r"\b([A-Z][a-z]{3,}(?:[-'’][A-Z]?[a-z]+)?)\s+([A-Z][a-z]+(?:[-'’][A-Z]?[a-z]+)?)\b")
_PLACE_FIRST_WORDS = {"north", "south", "east", "west", "fort", "lake", "grand", "saint", "port", "new", "upper", "lower", "great",
                      "texas", "dallas", "tarrant", "county", "city", "state", "police", "fire", "the", "this", "that", "with", "from"}


def _near_spelling(a: str, b: str) -> bool:
    if a == b or a[0].lower() != b[0].lower() or abs(len(a) - len(b)) > 2 or min(len(a), len(b)) < 4:
        return False
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio() >= 0.8


def headline_spelling(text: str, title: str) -> str:
    """'Mavrick Bourque scored his first goal' under 'Mavrik Bourque returns to Dallas ...' -> 'Mavrik Bourque scored ...':
    a first name spelled a near way next to the headline's surname takes the headline's spelling."""
    text = office_spelling(address_spelling(text))
    if not text or not title:
        return text
    for first, last in _NAME_PAIR_RE.findall(title):
        if first.lower() in _PLACE_FIRST_WORDS:
            continue

        def fix(m: re.Match, first: str = first, last: str = last) -> str:
            seen = m.group(1)
            if seen != first and seen not in title and _near_spelling(seen, first):
                return f"{first} {last}"
            return m.group(0)
        text = re.sub(r"\b([A-Z][a-z]+)\s+" + re.escape(last) + r"\b", fix, text)
    return joined_place(text, title)


# Dec 21, render 1101: NBC 5's "Southlake cousins finish as fastest American men at Antarctic Ice Marathon, tied for 7th" had
# "Two cousins from South Lake are among the fastest American men ..." in its lead: a place the headline writes as one word
# (Southlake, Westlake, Northlake) that the lead splits in two keeps the headline's spelling
def joined_place(text: str, title: str) -> str:
    for word in set(re.findall(r"\b[A-Z][a-z]{6,}\b", title or "")):
        for i in range(3, len(word) - 2):
            split = re.compile(r"\b" + re.escape(word[:i]) + r"\s+" + re.escape(word[i:].capitalize()) + r"\b(?!\s+[A-Z])")
            if split.search(text or "") and not split.search(title):
                text = split.sub(word, text)
    return text


# Dec 29, render 1435: the City of Arlington's "Volunteers Needed for Annual Fish Creek Cleanup Jan. 23, 2027" set the cleanup
# "at Craven Parks, 400 Cravens Park Drive", and the caption kept the release's misspelling of Cravens Park (the city's own
# park page and the street sign agree). A park, center, field or plaza the text names right before a street address named for
# it takes the street's spelling when the two differ only by a trailing "s" or an apostrophe; a venue whose street has another
# name ("River Legacy Parks, 701 NW Green Oaks Blvd.") keeps its own
_VENUE_WORD = r"Park|Center|Centre|Field|Plaza|Stadium|Arena|Pavilion|Library|Square"
_STREET_WORD = (r"Drive|Dr\.|Road|Rd\.|Street|St\.|Avenue|Ave\.|Boulevard|Blvd\.|Lane|Ln\.|Way|Parkway|Pkwy\.|Circle|Court|Ct\.|"
                r"Trail|Place|Pl\.")
_VENUE_ADDRESS_RE = re.compile(
    r"\b(?P<venue>(?P<name>(?:[A-Z][\w'’]*\s+){0,2}[A-Z][\w'’]*)\s+(?P<word>" + _VENUE_WORD + r")(?:s|'s|’s)?)"
    r"(?P<mid>,\s+\d{1,6}\s+(?:[NSEW]\.?\s+|(?:North|South|East|West)\s+)?)"
    r"(?P<street>(?:[A-Z][\w'’]*\s+){0,2}[A-Z][\w'’]*)\s+(?P=word)\s+(?:" + _STREET_WORD + r")(?![\w])")


def _base_spelling(name: str) -> str:
    return " ".join(re.sub(r"(?:'s|’s|s|'|’)$", "", w.lower()) for w in name.split())


def address_spelling(text: str) -> str:
    """'at Craven Parks, 400 Cravens Park Drive' -> 'at Cravens Park, 400 Cravens Park Drive': a venue named right before a
    street address named for it takes the street's spelling."""
    def fix(m: re.Match) -> str:
        words, street = m.group("name").split(), m.group("street")
        n = len(street.split())
        if len(words) < n or _base_spelling(" ".join(words[-n:])) != _base_spelling(street):
            return m.group(0)
        fixed = " ".join(words[:-n] + [street, m.group("word")])
        if fixed == m.group("venue"):
            return m.group(0)
        return fixed + m.group(0)[m.end("venue") - m.start():]
    return _VENUE_ADDRESS_RE.sub(fix, text) if text else text


# Dec 31, render 1475: CBS News Texas's lead on the third girl's death after the Forney house fire quoted "Kaufman County Fire
# Marshall Mike Taylor", and the caption kept the misspelling: the office is a fire marshal, with one "l", whoever holds it
# ("the Fire Marshal's Office", "Deputy Fire Marshal")
_FIRE_MARSHALL_RE = re.compile(r"\b(Fire|fire|FIRE)\s+(Marshall|marshall|MARSHALL)(s?)\b")


def office_spelling(text: str) -> str:
    """'Kaufman County Fire Marshall Mike Taylor' -> 'Kaufman County Fire Marshal Mike Taylor' (render 1475)."""
    return _FIRE_MARSHALL_RE.sub(lambda m: f"{m.group(1)} {m.group(2)[:-1]}{m.group(3)}", text) if text else text


# "Dak Prescott, who threw for 300 yards" is a subject without its verb; a recap's first clause always has a game verb
_APPOSITIVE_RE = re.compile(r",\s+(?:who|whom|whose|which|a|an|the|one of|including|along with|coming off)\b", re.I)
_GAME_VERB_RE = re.compile(r"\b(scored|had|beat|beats|led|won|lost|threw|ran|rushed|caught|added|made|hit|homered|pitched|struck out|finished|"
                           r"rallied|defeated|topped|edged|routed|held|blanked|shut out|outlasted|stunned|upset|clinched|knocked|kicked|"
                           r"sank|drained|tallied|posted|recorded|picked off|intercepted|blocked|saved|stopped)\b", re.I)


_ALERT_WHEN_RE = re.compile(r"\*\s*WHEN\.\.\.\s*(.+?)(?=\s*\*|\.\s|$)", re.S)


def alert_when(summary: str, ends: str | None, now: datetime, tz) -> str:
    """When an alert is in force, with its day: NWS's own "WHEN...From 11 PM Tuesday to 9 AM CST Wednesday" when the text
    has it, else "until 9:00 AM Wednesday". A bare "until 9:00 AM" on a Monday read as tomorrow morning for a freeze that
    starts Tuesday night (Nov 23)."""
    m = _ALERT_WHEN_RE.search(summary or "")
    if m:
        when = re.sub(r"\s+(?:CST|CDT|CT)\b", "", m.group(1).strip().rstrip("."))
        return " " + when[0].lower() + when[1:]
    if not ends:
        return ""
    end = dtparse.isoparse(ends)
    day = relative_day(end, now, tz)
    day = "" if day in ("Today", "Tonight") else (" tomorrow" if day == "Tomorrow" else " " + day.replace("This ", ""))
    return f" until {fmt_time(end, tz)}{day}"


def alert_image_query(event: str) -> str:
    """A stock-photo search for the alert's weather: a Freeze Warning searched "storm clouds Texas" (Nov 23)."""
    low = (event or "").lower()
    if any(w in low for w in ("snow", "ice", "sleet", "winter", "blizzard")):
        return "snow ice road Texas"
    if any(w in low for w in ("freeze", "frost", "wind chill", "cold")):
        return "frost on grass"
    if "heat" in low:
        return "Texas summer sun heat"
    if "fog" in low:
        return "fog morning road"
    if "wind" in low:
        return "wind trees blowing"
    if any(w in low for w in ("fire", "red flag")):
        return "dry grass field Texas"
    return "storm clouds Texas"


_ALERT_BULLET_END = r"(?=\n\s*\n|\n?\s*\*\s*[A-Z][A-Z ]+\.\.\.|$)"
_ALERT_WHAT_RE = re.compile(r"\*\s*WHAT\.\.\.(.+?)" + _ALERT_BULLET_END, re.S)
_ALERT_IMPACTS_RE = re.compile(r"\*\s*IMPACTS?\.\.\.(.+?)" + _ALERT_BULLET_END, re.S)


_ALERT_WHERE_RE = re.compile(r"\*\s*WHERE\.\.\.(.+?)" + _ALERT_BULLET_END, re.S)
_WHERE_LOWER_FIRST = {"Most", "Much", "Portions", "Parts", "All", "Areas", "Large", "Several", "Many", "Some"}


def alert_caption_area(area: str, summary: str, count: bool = False) -> str:
    """Where a caption says the alert is: a short list read out ("Tarrant, Parker and Johnson counties"); a long one as Tarrant
    and the alert's own WHERE ("Tarrant County and most of North and Central Texas"), or "Tarrant and other counties"
    without one (a long list can reach Central Texas, render 1155). No count of ours in a caption: the source check holds a
    number the alert does not print (render 1154); the card's headline (`count`) may say "Tarrant and 41 other counties"."""
    parts = [a.strip() for a in (area or "").split(";") if a.strip()]
    if len(parts) <= 4:
        return alert_area(area)
    lead = "Tarrant" if "Tarrant" in parts else parts[0]
    m = _ALERT_WHERE_RE.search(summary or "")
    where = collapse_ws(m.group(1)).rstrip(" .") if m else ""
    if where and not where.isupper() and len(where) <= 90 and not re.search(rf"\b{re.escape(lead)}\b", where):
        first, _, rest = where.partition(" ")
        if first in _WHERE_LOWER_FIRST:
            where = f"{first.lower()} {rest}".strip()
        return f"{lead} County and {where}"
    return f"{lead} and {len(parts) - 1} other counties" if count else f"{lead} and other counties"


def alert_what(summary: str) -> list[str]:
    """The alert's own forecast and its first impact, from its "* WHAT..." and "* IMPACTS..." bullets ("Northwest winds 20 to
    25 mph with gusts up to 40 mph expected.", "Unsecured outdoor items may be blown around in the wind."); [] for a product
    without them (a warning's "HAZARD..." text) or one in capitals, which keeps its instruction (render 1153)."""
    out = []
    for rx in (_ALERT_WHAT_RE, _ALERT_IMPACTS_RE):
        m = rx.search(summary or "")
        text = collapse_ws(m.group(1)) if m else ""
        if not text or text.isupper():
            continue
        first = (_split_sentences(text) or [text])[0].strip()
        if len(first) > 200:
            continue
        out.append(first if first.endswith((".", "!", "?")) else first + ".")
    return out if out and _ALERT_WHAT_RE.search(summary or "") else []


def alert_area(area: str, short: bool = False) -> str:
    """"Montague; Cooke; ...; Coryell" as a reader says it; the short form leads with Tarrant County."""
    parts = [a.strip() for a in (area or "").split(";") if a.strip()]
    if not parts:
        return "Tarrant County"
    if short and len(parts) > 4:
        lead = "Tarrant" if "Tarrant" in parts else parts[0]
        return f"{lead} and {len(parts) - 1} other counties"   # render 1155: a list can reach Central Texas
    if len(parts) == 1:
        one = parts[0]
        return one if "," in one or one.lower().endswith(("county", "counties")) else f"{one} County"
    return ", ".join(parts[:-1]) + f" and {parts[-1]} counties"


_TODAY_RE_FMT = r"\b(?:{wd},?\s+)?(?:{mon}\.?|{month})\s+{day}\b"


def restate_relative_day(caption: str, text: str, now: datetime, tz) -> str:
    """A story written last week says the event is "next week" and names its date. When that date is today, "next week" is
    stale: Nov 23, CBS Texas's Cowboys blood drive "at AT&T Stadium in Arlington next week ... scheduled for Monday, Nov. 23"."""
    if "next week" not in (caption or "").lower():
        return caption
    local = now.astimezone(tz)
    pattern = _TODAY_RE_FMT.format(wd=local.strftime("%A"), mon=local.strftime("%b"), month=local.strftime("%B"), day=local.day)
    if not re.search(pattern, f"{caption} {text}", re.I):
        return caption
    return re.sub(r"\bnext week\b", "today", caption, flags=re.I)


# a quote's attribution: the closing quote, then a bare capitalized surname and the verb ('...that work," Wilson said.'). Dec 21,
# render 1122: the Fort Worth Report's high-speed rail caption kept '“High-speed rail will transform Texas for the better,” Bucy,
# who represents parts of Austin and Williamson County, said in a statement posted online.' after the sentence naming "state
# Rep. John H. Bucy III, D-Austin" was too long to keep: a clause about the speaker may stand between the surname and the verb
_SPEAKER_CLAUSE = r"(?:, (?:who|whose|a|an|the) [^,.;\"“”]{2,90},)?"
_BARE_SAID_RE = re.compile(r"(?:[,.!?…]\s?[\"”’]\s+|(?:^|[.!?]\s+))([A-Z][a-z]+(?:-[A-Z][a-z]+)?)" + _SPEAKER_CLAUSE +
                           r" (?:said|says|told|added|noted|explained|responded|replied|wrote|posted)\b")
# Nov 25: CBS News Texas's SpaceX caption kept "Musk responded by saying, ..." after the sentence naming "CEO Elon Musk" was cut
_ROLE_TITLE = r"(?:Superintendent|Mayor|Police Chief|Fire Chief|Chief|Coach|Trustee|Commissioner|Councilmember|Council member|" \
              r"President|Sen\.|Senator|Rep\.|Representative|Gov\.|Governor|Judge|Sheriff|Officer|Sgt\.|Lt\.|Dr\.|Pastor|Principal)"
# capitalized words that sit before a name-like word without being a first name ("Fort Worth Police said")
_NOT_FIRST_NAMES = {"Fort", "Worth", "North", "South", "East", "West", "Texas", "Tarrant", "Dallas", "Arlington", "County", "City",
                    "Police", "Fire", "Department", "District", "School", "State", "University", "The", "A", "An", "In", "On", "At",
                    "And", "But", "For", "With", "From", "After", "Before", "When", "While", "New", "Old", "Lake", "River"}


def introduce_speakers(caption: str, text: str) -> str:
    """A quote credited to a bare surname whose first reference was left out: Nov 23, the Fort Worth Report's Keller ISD bond
    story ended "... a bond is critical to that work," Wilson said, after the sentence naming Superintendent Cory Wilson was
    too long to keep. The surname takes its full first reference from the article ("Superintendent Cory Wilson said")."""
    out = caption or ""
    for m in list(_BARE_SAID_RE.finditer(out)):
        surname = m.group(1)
        if any(f.group(1) not in _NOT_FIRST_NAMES
               for f in re.finditer(r"\b([A-Z][a-z]+)(?: [A-Z]\.)? " + re.escape(surname) + r"\b", out[:m.start(1)])):
            continue                                            # already introduced earlier in the caption
        # the first reference whole: "state Rep. John H. Bucy III", not "Rep. John H. Bucy" (render 1122)
        for f in re.finditer(r"\b((?:(?:(?:state|former) )?" + _ROLE_TITLE + r"\s+)?([A-Z][a-z]+)(?: [A-Z]\.)? " + re.escape(surname)
                             + r"\b(?: (?:Jr\.|Sr\.|II|III|IV)(?!\w))?)", text or ""):
            if f.group(2) in _NOT_FIRST_NAMES:
                continue
            full = f.group(1)
            if full[:1].islower() and re.search(r"(?:^|[.!?]\s+)$", out[:m.start(1)]):
                full = full[:1].upper() + full[1:]              # "State Rep. ..." when it opens a sentence
            out = out[:m.start(1)] + full + out[m.end(1):]
            break
        break                                                   # one speaker per caption: the offsets above moved
    return out


# Dec 22, render 1138: the Fort Worth Report's Benbrook drill team story opened its caption with the photo's line ("Laila Marie
# Myles, a senior at Benbrook High School, was named to ... 18 Under 18.") and went on with the article's lead ("Laila Marie Myles
# has performed more dances than she can remember, ..."): the full name twice in two sentences. A sentence that opens with the
# full name the sentence before it opened with takes the short name the article itself gives the person when quoting them
# ("Laila said"); with no such short name in the article the full name stays
_OPENING_NAME_RE = re.compile(r"(?:[A-Z][a-z]+|[A-Z]\.)(?: (?:[A-Z][a-z]+(?:-[A-Z][a-z]+)?|[A-Z]\.)){1,3}(?=[ ,’'])")
_SENTENCE_START_RE = re.compile(r"(?:^|(?<=[.!?])[”\"’)]?\s+)(?=[A-Z])")
_SPEAKS = r"(?:said|says|told|added|explained|recalled|wrote|noted)"


def second_reference(caption: str, text: str) -> str:
    """'Laila Marie Myles, a senior ... was named ... Laila Marie Myles has performed ...' -> '... Laila has performed ...': a
    person's full name opening two sentences in a row becomes, the second time, the short name the article quotes them by."""
    out = caption or ""
    previous = ""
    for start in [m.end() for m in _SENTENCE_START_RE.finditer(out)]:
        m = _OPENING_NAME_RE.match(out, start)
        name = m.group(0) if m else ""
        if name and name == previous and not any(w in _NOT_FIRST_NAMES for w in name.split()):
            short = quoted_short_name(name, text)
            if short:
                return out[:start] + short + out[start + len(name):]     # one name per caption: the offsets moved
        previous = name
    return out


def quoted_short_name(name: str, text: str) -> str:
    """The part of a full name the article quotes the person by on its own ("Laila said", "said Myles"): the surname first,
    then the given name; "" when the article only ever gives the whole name."""
    words = name.split()
    for i in reversed(range(len(words))):
        part = words[i]
        if part.endswith(".") or len(part) < 2:
            continue
        before = rf"(?<!{re.escape(words[i - 1])} )" if i > 0 else ""
        after = rf"(?! {re.escape(words[i + 1])})" if i + 1 < len(words) else ""
        if re.search(rf"{before}\b{re.escape(part)} {_SPEAKS}\b|\b{_SPEAKS} {re.escape(part)}\b{after}(?![ -][A-Z])", text or ""):
            return part
    return ""


# Dec 21, render 1122: FOX 4's lead "Texas Gov. Greg Abbott on announced a Feb. 2 special election ..." lost its weekday at the
# station (its next paragraph: "Abbott issued a proclamation on Monday"), and the caption kept the stray "on". An "on" between
# a name and an announcing verb that goes straight on to its object is a dropped day; "on set a day early", "on approved
# budgets" and "on named storms" are not
_STRAY_ON_RE = re.compile(r"(?<=[A-Za-z.]) on (?=(?:announced|said|issued|signed|filed|confirmed|unveiled|declared|ordered|released|"
                          r"launched|revealed|reported|named|approved|told|shared|posted|sent|ruled|denied|rejected|granted|"
                          r"dismissed|sentenced|charged|arrested|identified|canceled|cancelled|postponed|awarded|appointed|"
                          r"nominated|endorsed|introduced|vetoed|proclaimed|scheduled) (?:a|an|the|that|his|her|their|its|plans?|"
                          r"new)\b)")


def drop_stray_on(caption: str) -> str:
    """"Abbott on announced a special election" -> "Abbott announced a special election": the day the source dropped."""
    return _STRAY_ON_RE.sub(" ", caption or "")


# Dec 27, render 1372: NBC 5's recap "Cowboys show heart, but late rally fails in loss to Jacksonville" went into the caption
# with "... an aggressive defensive front that put heavy pressure on Trevor Lawrence on Sunday Night Football on NBC 5.": the
# station telling its own viewers where the game aired. On our page a station's channel ("on NBC 5", "on FOX 4 and Tubi") is
# that station's plug for its broadcast, and reads as an ad for another outlet; the broadcast's own name ("on Sunday Night
# Football", "on NBC") is part of the story and stays. A sentence that only sends the reader to the station ("Watch the game
# live on FOX 4.") or says nothing once the channel goes ("The interview aired on WFAA.") goes whole. Inside a quote, nothing
# is cut: a speaker's words stay theirs
_STATION_CHANNEL = (r"(?:NBC ?5(?: DFW)?|NBC DFW|FOX ?4(?: News)?|WFAA(?: Channel 8)?|CBS News Texas|CBS Texas|CBS ?11|KXAS|"
                    r"KDFW|KTVT|TXA ?21|(?:the )?CW ?33|Telemundo ?39|KXAN|KHOU(?: ?11)?|KVUE|KENS ?5)")
_ALSO_STREAMING = (r"(?:\s*(?:,|and|&|or)\s+(?:on\s+)?(?:Peacock|Telemundo ?39|Paramount\+|Fox One|Tubi|YouTube TV|NBC ?5\+|"
                   r"the (?:NBC 5|FOX 4|WFAA|CBS News Texas) app))*")
_STATION_PLUG_RE = re.compile(r"\s+(?:(?:live|tonight)\s+)?on\s+" + _STATION_CHANNEL + _ALSO_STREAMING +
                              r"(?=\s*(?:[.,;:!?)\"”]|$))")
_TUNE_IN_RE = re.compile(r"^\s*(?:watch|tune in|catch|stream|join us)\b", re.I)
_AIRED_ONLY_RE = re.compile(r"\b(?:airs?|aired|airing|broadcasts?|streamed|streams?|streaming|premiered|premieres|televised)"
                            r"\s*[.!?]?[\"”]?\s*$", re.I)


def _inside_quote(sentence: str, pos: int) -> bool:
    before = sentence[:pos]
    return before.count("“") > before.count("”") or before.count('"') % 2 == 1


def drop_station_plug(caption: str) -> str:
    """"... pressure on Trevor Lawrence on Sunday Night Football on NBC 5." -> "... on Sunday Night Football.": a station's
    channel is the station's own plug (render 1372); a sentence that only tells the reader where to watch goes whole."""
    if not caption or not _STATION_PLUG_RE.search(caption):
        return caption or ""
    paras = []
    for para in caption.split("\n\n"):
        if not _STATION_PLUG_RE.search(para):
            paras.append(para)
            continue
        kept = []
        for s in _split_sentences(para):
            if not any(not _inside_quote(s, m.start()) for m in _STATION_PLUG_RE.finditer(s)):
                kept.append(s)
            elif _TUNE_IN_RE.match(s):
                continue                                              # "Watch the game live on FOX 4."
            else:
                cut = _STATION_PLUG_RE.sub(lambda m: m.group(0) if _inside_quote(s, m.start()) else "", s)
                if not _AIRED_ONLY_RE.search(cut):                    # "The interview aired on WFAA." says nothing without it
                    kept.append(cut)
        if kept:
            paras.append(" ".join(kept))
    return "\n\n".join(paras) or caption


# the person a speaker talked to, by surname alone: Dec 6, render 590, CBS News Texas's Mattie Parker interview was captioned
# "And she further explained to Fink that her father was diagnosed with dementia over a year ago." after the sentence naming
# "CBS News Texas political reporter Jack Fink" was left out
_BARE_LISTENER_RE = re.compile(r"\b(?:told|tells|telling|asked|asks|(?:explained|explains|said|says|described|admitted|confided|"
                               r"revealed|shared|spoke|speaks|speaking|talked|talks|talking|opened up) (?:to|with))\s+"
                               r"([A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b(?![ \t]+[A-Z])(?!['’])")
_JOURNALIST_ROLE = r"(?:(?:[A-Z][\w.&'’-]*\s+){0,4}(?:[a-z]+\s+){0,2}(?:reporter|anchor|correspondent|host|journalist|editor|columnist)\s+)"


def introduce_listeners(caption: str, text: str) -> str:
    """A reporter or anyone else a speaker talked to, named by surname alone after the sentence that introduced them was cut,
    takes the article's first reference ("CBS News Texas political reporter Jack Fink"), the way introduce_speakers does."""
    out = caption or ""
    for m in list(_BARE_LISTENER_RE.finditer(out)):
        surname = m.group(1)
        if surname in _NOT_FIRST_NAMES or any(f.group(1) not in _NOT_FIRST_NAMES for f in
                                              re.finditer(r"\b([A-Z][a-z]+)(?: [A-Z]\.)? " + re.escape(surname) + r"\b", out[:m.start(1)])):
            continue                                            # a place, or already introduced earlier in the caption
        for f in re.finditer(r"\b((?:" + _JOURNALIST_ROLE + r"|" + _ROLE_TITLE + r"\s+)?([A-Z][a-z]+)(?: [A-Z]\.)? "
                             + re.escape(surname) + r")\b", text or ""):
            if f.group(2) in _NOT_FIRST_NAMES:
                continue
            out = out[:m.start(1)] + f.group(1) + out[m.end(1):]
            break
        break                                                   # one listener per caption: the offsets above moved
    return out


# Dec 9, render 692: FOX 4's "More than 36,000 apply or renew for Texas school vouchers on first day of enrollment" ended
# "Huffines said the early response shows strong demand from parents across the state.": the feed's text never gave his first
# name or his office, so introduce_speakers had nothing to restore, and a reader met a surname nobody introduced. A sentence
# credited to a surname that the caption, the headline and the source never give in full is left out. Words for groups of
# people ("Officials said", "Crews said") are no surnames, nor is a word the source also writes in lower case
_GROUP_SPEAKERS = frozenset("""officials authorities police investigators detectives deputies officers troopers firefighters
    organizers organisers residents witnesses neighbors neighbours parents students teachers doctors researchers experts analysts
    leaders lawmakers legislators prosecutors attorneys lawyers relatives friends crews staff employees workers volunteers members
    voters fans players coaches scientists forecasters meteorologists others some many both several few most all they we he she
    it this that these those family families spokespeople critics supporters opponents advocates economists historians
    administrators trustees commissioners councilmembers managers owners customers shoppers drivers riders passengers paramedics
    medics nurses physicians survivors victims donors sponsors""".split())


def drop_unintroduced_speakers(caption: str, text: str, title: str = "") -> str:
    """The caption without a sentence credited to a bare surname that nothing introduces ('Huffines said ...')."""
    out = caption or ""
    dropped = False
    for m in reversed(list(_BARE_SAID_RE.finditer(out))):
        surname = m.group(1)
        if surname in _NOT_FIRST_NAMES or surname.lower() in _GROUP_SPEAKERS:
            continue
        if re.search(rf"\b{re.escape(surname.lower())}\b", f"{text or ''} {title or ''} {out}"):
            continue                                            # a common word ("Crews said"), not a surname
        full = re.compile(r"\b([A-Z][a-z]+)(?: [A-Z]\.)? " + re.escape(surname) + r"\b")
        if any(f.group(1) not in _NOT_FIRST_NAMES for src in (out[:m.start(1)], title or "", text or "")
               for f in full.finditer(src)):
            continue                                            # the caption, the headline or the source names them in full
        ends = [0] + [e.end() for e in _SENT_END_RE.finditer(out)] + [len(out)]
        start = max(e for e in ends if e <= m.start(1))
        stop = min(e for e in ends if e > m.start(1))
        seg = out[start:m.start(1)]
        if seg.count("”") > seg.count("“") or seg.count('"') % 2:
            q = max(out.rfind("“", 0, start), out.rfind('"', 0, start))
            if q >= 0:                                          # the quote it closes began a sentence or more back
                start = max(e for e in ends if e <= q)
        while stop > start and out[stop - 1] == "\n":
            stop -= 1                                           # keep the paragraph break after it
        out = out[:start] + out[stop:]
        dropped = True
    if not dropped:
        return caption or ""
    out = re.sub(r"[ \t]+\n", "\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


# an announcement that only tells the reader to do something, with no time and no place, is the organizer's ad copy: Nov 24,
# the City of Arlington's "Discover Unique Stories at the 'People Library' on Dec. 5" captioned only "“Borrow” time with
# community members ... Ask questions, share conversations and discover new perspectives."
_IMPERATIVE_START_RE = re.compile(r"^[“\"‘']?(?:Borrow|Ask|Join|Discover|Come|Enjoy|Celebrate|Learn|Bring|Visit|Explore|Get|Register|"
                                  r"Sign up|Grab|Don't miss|Don’t miss|Mark your calendars?|Experience|Shop|Try|Find|Meet|Take|"
                                  r"Stop by|Head (?:out|over|to)|Check out|Listen|Watch|Share|Connect|Hear|Spend|Treat|Gather|Savor|"
                                  r"Unwind|Escape|Make|Start|Kick off|Ring in|Support|Volunteer|Donate|Reserve|RSVP)\b", re.I)
_WHEN_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\s?(?:a\.?m\.?|p\.?m\.?)|\bnoon\b|\bmidnight\b|"
                      r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b|"
                      r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? \d{1,2}\b", re.I)
_WHERE_RE = re.compile(r"\b(?:at|in|on)\s+(?:the\s+)?[A-Z][A-Za-z.'’&-]+")
# a calendar date or a clock time, not a weekday inside a name ("Black Friday shopping", Nov 24)
_DATE_OR_CLOCK_RE = re.compile(r"\b\d{1,2}(?::\d{2})?\s?(?:a\.m\.|p\.m\.|am\b|pm\b)|"
                               r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? \d{1,2}\b")


_WINDOW_RE = re.compile(r"\bbetween (\d{1,2})(?::(\d{2}))?\s*(?:(?:a\.?m\.?|p\.?m\.?)\s*)?and (\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)"
                        r"(?:\s+(today|monday|tuesday|wednesday|thursday|friday|saturday|sunday))?", re.I)


_UNTIL_RE = re.compile(r"\b(?:until|till|through)\s+(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)", re.I)


# Nov 30, render 402: FOX 4's "Dallas teen federally charged with having illegal machine gun after shootout with police" said
# "after a Nov. 21 chase and shootout" and then "It all started around 3:30 a.m. on Saturday morning": a line written the day
# after, kept nine days later, where "Saturday" reads as two days ago. A weekday that falls on a date the caption gives six or
# more days back is dropped: it may mean that date or the latest such day (a follow-up's "arrested Saturday"), and on the page
# it reads as the latest. A weekday in a sentence about plans ("will", "scheduled") is left alone.
# Dec 9, render 692: FOX 4's voucher story said "The applications will remain open until March 4." and "On Wednesday, 36,750
# people submitted ...", posted that Wednesday; March 4 of this year was a Wednesday too, so the caption went out "On, 36,750
# people submitted": a date in a sentence about plans is ahead, and a date more than two months back (as a date without a year
# ahead of us reads) is history the story mentions, not the day it is about. A sentence-opening "On Wednesday," goes whole.
_CAPTION_DATE_RE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})\b(?!:)")
_BARE_WEEKDAY_RE = re.compile(r"\b(?:(?:[Oo]n|[Ee]arly|[Ll]ate|[Ll]ast)\s+)?(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
                              r"(?:\s+(?:morning|afternoon|evening|night))?\b(?![’']s)"
                              r"(?!,?\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d)")
_PLAN_SENT_RE = re.compile(r"\b(?:will|planned|plans?|scheduled|set to|upcoming|next|coming|expected to)\b", re.I)
_SENT_END_RE = re.compile(r"[.!?][\"”’]?\s+(?=[A-Z“\"])|\n")
_MONTH_NUM = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


# Dec 23, render 1183: WFAA's "Dallas police arrest man who allegedly slashed dog's face with machete" was first published on
# Dec. 16 and updated with the arrest on Dec. 22; its older lines kept "said Roy Espinoza of the injuries to his dog Scooby on
# Saturday", which meant Dec. 12 and, posted on Dec. 23, reads as Dec. 19. When the article page was first published six or
# more days back, a bare weekday may belong to its first week: every one goes ("Tuesday, Dec. 22" keeps its date)
def drop_stale_weekdays(caption: str, now_local: datetime, first_published: datetime | None = None) -> str:
    """The caption without a past weekday that its own date shows may be six or more days back, and without any bare weekday
    when the article page itself was first published six or more days back (render 1183)."""
    from datetime import date
    text = caption or ""
    stale = set()
    if first_published is not None:
        first = first_published if first_published.tzinfo else first_published.replace(tzinfo=now_local.tzinfo)
        if (now_local.date() - first.astimezone(now_local.tzinfo).date()).days >= 6:
            stale.update(_DAY_NAMES)
    ends = [0] + [m.end() for m in _SENT_END_RE.finditer(text)] + [len(text)]
    for m in _CAPTION_DATE_RE.finditer(text):
        sent = text[max(e for e in ends if e <= m.start()):min(e for e in ends if e > m.start())]
        if _PLAN_SENT_RE.search(sent):
            continue                                # "will remain open until March 4": a date ahead
        for year in (now_local.year, now_local.year - 1):
            try:
                when = date(year, _MONTH_NUM[m.group(1).lower()[:3]], int(m.group(2)))
            except ValueError:
                break
            if when <= now_local.date():
                if 6 <= (now_local.date() - when).days <= 62:
                    stale.add(_DAY_NAMES[when.weekday()])
                break
    if not stale:
        return text
    out, last = [], 0
    for m in _BARE_WEEKDAY_RE.finditer(text):
        if m.group(1).lower() not in stale:
            continue
        start = max(e for e in ends if e <= m.start())
        stop = min(e for e in ends if e > m.start())
        if _PLAN_SENT_RE.search(text[start:stop]):
            continue
        cut_end = m.end()
        lead = not text[start:m.start()].strip()
        if lead:                                    # "Saturday morning, police found ..." -> "Police found ..."
            comma = re.match(r"\s*,\s*", text[cut_end:])
            if comma:
                cut_end += comma.end()
        out.append(text[last:m.start()])
        if lead and cut_end < len(text):
            out.append(text[cut_end].upper())
            cut_end += 1
        last = cut_end
    out.append(text[last:])
    fixed = "".join(out)
    fixed = re.sub(r"[ \t]{2,}", " ", fixed)
    return re.sub(r"\s+([,.;:!?])", r"\1", fixed)


# Dec 1, render 430: KVUE's "Dallas County Sheriff signs controversial agreement with ICE", fed at 4:36 am on Dec. 1 and
# written the day before, said the sheriff "signed the agreement earlier this month": on the first of a month nothing is
# earlier this month, and text written last month means last month
_EARLIER_THIS_MONTH_RE = re.compile(r"\b(earlier|early) this month\b", re.I)


def shift_stale_month(caption: str, now_local: datetime, published_local: datetime | None = None) -> str:
    """'Earlier this month' in text written in an earlier month, or dated the first of this one, is last month."""
    ref = published_local or now_local
    if not caption or not (ref.day == 1 or (ref.year, ref.month) < (now_local.year, now_local.month)):
        return caption

    def last(m: re.Match) -> str:
        out = "last month" if m.group(1).lower() == "earlier" else "early last month"
        return out[:1].upper() + out[1:] if m.group(0)[:1].isupper() else out
    return _EARLIER_THIS_MONTH_RE.sub(last, caption)


_COMMUTE_RE = re.compile(r"\b(morning|afternoon|evening) (?:commute|drive|rush(?: hour)?)\b|\b(drive home|drive (?:in )?to work)\b", re.I)
_AHEAD_RE = re.compile(r"\b(?:will|could|may|might|should|expect|expected|going to|ahead of|in time for)\b", re.I)


def drop_passed_commute(caption: str, at_local: datetime) -> str:
    """Dec 3, render 476: CBS's "Rain is quickly moving in from the west and will become widespread during the morning
    commute." was queued for 9:41 am, after the commute it looks ahead to. A sentence that looks ahead to the morning commute
    goes once the post goes out at 9 am or later, one about the afternoon or evening commute at 7 pm or later; a sentence
    about how a commute went stays. Returns "" when nothing would be left."""
    paras, changed = [], False
    for para in (caption or "").split("\n\n"):
        keep, dropped = [], False
        for s in _split_sentences(para):
            m = _COMMUTE_RE.search(s)
            if m and _AHEAD_RE.search(s):
                part = (m.group(1) or ("evening" if "home" in m.group(2).lower() else "morning")).lower()
                if at_local.hour >= (9 if part == "morning" else 19):
                    dropped = True
                    continue
            keep.append(s)
        changed = changed or dropped
        if keep:
            paras.append(" ".join(keep) if dropped else para)
    return "\n\n".join(paras) if changed else (caption or "")


# Dec 9, render 700: CBS's morning forecast "By this afternoon, highs will warm into the mid-60s, and we'll stay in the 60s for
# a few days." was drafted at 4:43 pm and queued for 5:21: a sentence that looks ahead to this morning or this afternoon is
# over once the post goes out at noon or at 5 pm
_DAYPART_RE = re.compile(r"(?:^(?:by |later |early |late )?|\b(?:by|until|through|into) )this (morning|afternoon)\b", re.I)
_REPORTED_RE = re.compile(r"\b(?:said|says|announced|reported|told|confirmed)\b", re.I)


def passed_daypart(caption: str, at_local: datetime) -> str:
    """The first sentence that looks ahead to this morning (from noon on) or this afternoon (from 5 pm on), or "". "This
    morning, officials said the road will stay closed through Friday" reports this morning; it does not look ahead to it."""
    for s in _split_sentences(collapse_ws(caption or "")):
        m = _DAYPART_RE.search(s)
        if not m or at_local.hour < (12 if m.group(1).lower() == "morning" else 17):
            continue
        after = s[m.end():m.end() + 60]
        ahead = _AHEAD_RE.search(after)
        if ahead and not _REPORTED_RE.search(after[:ahead.start()]):
            return s                                  # "By this afternoon, highs will warm into the mid-60s"
        if m.start() > 0 and _AHEAD_RE.search(s[max(0, m.start() - 80):m.start()]):
            return s                                  # "Crews expect to reopen the road by this afternoon."
    return ""


# Dec 14, render 866: CBS's "Cool, breezy, cloudy Monday in store for North Texas" was republished at 2:23 pm with its morning
# text ("Monday in North Texas is off to a chilly, windy start, with lows dipping into the 30s. ... Monday, temperatures will
# climb into the mid-40s by lunchtime ...") and drafted for 2:57 pm: a forecast that opens on how today is starting was written
# for the morning, and from noon the day it forecasts is mostly over
_TODAY_START_RE = re.compile(r"\b(?:is|are|'s|’s|'re|’re)\s+off\s+to\s+an?\s+(?:[\w,’'-]+\s+){0,5}?start\b"
                             r"(?:\s+(?:(?:to|on|for)\s+(?:the\s+|your\s+|our\s+|this\s+)?|this\s+)([\w-]+))?", re.I)
_DAY_WORD_RE = re.compile(r"\b(?:today|tonight|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)


def spent_morning_start(caption: str, at_local: datetime) -> str:
    """The sentence a forecast opens today on ("Monday in North Texas is off to a chilly, windy start") when the post goes out
    at noon or later, or "". The start of another day ("Tuesday is off to a frigid start" read on a Monday, or a past day's,
    which past_forecast_day handles), a coming start ("will be off to a wet start") and the start of a longer stretch ("off to a
    dry start to the year") are not this morning's."""
    if at_local.hour < 12:
        return ""
    today = at_local.strftime("%A").lower()
    for s in _split_sentences(collapse_ws(caption or "")):
        m = _TODAY_START_RE.search(s)
        if not m:
            continue
        to = (m.group(1) or "").lower()
        if to and to not in (today, "today", "day", "morning"):
            continue                                  # "a dry start to the year", "a wet start to Thursday"
        if {w.lower() for w in _DAY_WORD_RE.findall(s)} - {today, "today"}:
            continue                                  # another day or tonight in the same sentence
        return s
    return ""


# Dec 11, render 754: NBC 5's "Arlington ISD revised innovation plan passed after public feedback" (published Thursday at 1:17 pm,
# the vote that evening) opened "Trustees are expected to vote today after 550 people weighed in." and was queued for Friday at
# 12:44 pm, where "today" is Friday and the vote it looks ahead to is over. A sentence that looks ahead to the day its story was
# written on ("today", "tonight", "this afternoon", "this evening") is spent once the post goes out on a later day
_TODAY_RE = re.compile(r"\b(?:today|tonight|this (?:morning|afternoon|evening))\b", re.I)


def drop_spent_today(caption: str, published_local: datetime | None, at_local: datetime) -> str:
    """The caption without the sentences that look ahead to the day its story was published, when the post goes out on a
    later day. "Police said today the road will reopen" reports that day and stays. Returns "" when nothing would be left."""
    text = caption or ""
    if published_local is None or at_local.date() <= published_local.astimezone(at_local.tzinfo).date():
        return text
    paras, changed = [], False
    for para in text.split("\n\n"):
        keep, dropped = [], False
        for s in _split_sentences(para):
            m = _TODAY_RE.search(s)
            if m and not _REPORTED_RE.search(s[:m.start()]) and \
                    (_AHEAD_RE.search(s[max(0, m.start() - 80):m.start()]) or _AHEAD_RE.search(s[m.end():m.end() + 60])):
                dropped = True
                continue
            keep.append(s)
        changed = changed or dropped
        if keep:
            paras.append(" ".join(x.strip() for x in keep) if dropped else para)
    return "\n\n".join(paras) if changed else text


# Dec 17, render 955: CBS Sports' "CFP to forfeit Texas Tech, send Miami to quarterfinals if ineligible QB Thomas Castellanos
# plays" (published Wednesday at 5:03 pm) opened "After a meeting today, the College Football Playoff is siding with the NCAA on
# Castellanos' eligibility case." and was drafted for Thursday at 11:28 am, where "today" is the day after the meeting. The
# article itself says "announced Thursday" further down, so the weekday is not ours to name either: once the post goes out on a
# later day, a "today" that dates something that already happened goes and the news stays ("After a meeting, the College
# Football Playoff is siding ..."). Only where the words show a past event: after a past verb ("said today"), before one ("today
# announced"), in an opening "After a meeting today," and in an opening "Today, police said". Anything else ("Today, the cemetery
# contains", "expires at 10:59 tonight"), a condition ("If the regular season ended today") and a quotation stay as they are
_DAY_PHRASE = r"(?:(?:earlier|early|late|later)\s+)?(?:today|tonight|this (?:morning|afternoon|evening))(?!['’]s)\b"
_NOT_PAST = (r"expected|scheduled|planned|slated|intended|hoped|needed|need|required|proposed|anticipated|feed|seed|speed|breed|"
             r"proceed|succeed|exceed|bed|red|shed|wed|led")
_PAST_VERB = (r"(?:said|told|met|held|won|lost|beat|fell|hit|took|made|gave|got|went|came|saw|left|found|shot|struck|"
              rf"(?!(?:{_NOT_PAST})\b)[a-z]{{2,}}ed)\b")
_SENTENCE_START = r"(?:^|(?<=[.!?] )|(?<=[.!?][\"”’)] ))"
_PAST_THEN_DAY_RE = re.compile(rf"\b({_PAST_VERB})\s+{_DAY_PHRASE}", re.I)
_DAY_THEN_PAST_RE = re.compile(rf"\b{_DAY_PHRASE}\s+(?={_PAST_VERB})", re.I)
_EVENT_DAY_RE = re.compile(rf"{_SENTENCE_START}((?:After|Following|During|At|In)\s+(?:a|an|the|his|her|their|its)\s+"
                           rf"[^,.;:!?\"“”\n]{{1,50}}?)\s+{_DAY_PHRASE}(?=,)", re.M)
_CONDITIONAL_RE = re.compile(r"\b(?:if|unless|whether)\b", re.I)
_DAY_OPENER_RE = re.compile(rf"{_SENTENCE_START}(?:Earlier (?:today|tonight|this (?:morning|afternoon|evening))|Today|Tonight|"
                            rf"This (?:morning|afternoon|evening)),\s+"
                            rf"(?=(?:[^\s.!?]+\s+){{0,5}}?{_PAST_VERB})", re.M)


def drop_reported_today(caption: str, published_local: datetime | None, at_local: datetime) -> str:
    """The caption without the "today" ("tonight", "this morning", ...) that dates a past event of the day its story was
    written, when the post goes out on a later day: "After a meeting today, the CFP is siding ..." -> "After a meeting, the CFP
    is siding ...", "Police said today that ..." -> "Police said that ...", "Today, police said ..." -> "Police said ..."."""
    text = caption or ""
    if published_local is None or at_local.date() <= published_local.astimezone(at_local.tzinfo).date():
        return text

    def outside_quotes(s: str, i: int) -> bool:
        return not any(q.start() <= i < q.end() for q in re.finditer(r'"[^"\n]*"|“[^”\n]*”', s))

    def reported(s: str, i: int) -> bool:               # "If the regular season ended today, ..." is no report of the day
        return outside_quotes(s, i) and not _CONDITIONAL_RE.search(re.split(r"[.!?]\s+|\n", s[:i])[-1])

    def apply(rx: re.Pattern, s: str, repl) -> str:
        out, last = [], 0
        for m in rx.finditer(s):
            if reported(s, m.start()):
                out.append(s[last:m.start()] + repl(m))
                last = m.end()
        return "".join(out) + s[last:] if out else s

    text = apply(_PAST_THEN_DAY_RE, text, lambda m: m.group(1))
    text = apply(_DAY_THEN_PAST_RE, text, lambda m: "")
    text = apply(_EVENT_DAY_RE, text, lambda m: m.group(1))
    out, last = [], 0
    for m in _DAY_OPENER_RE.finditer(text):               # "Today, police said" -> "Police said"
        if reported(text, m.start()) and m.end() < len(text):
            out.append(text[last:m.start()] + text[m.end()].upper())
            last = m.end() + 1
    return "".join(out) + text[last:] if out else text


# Jan 2, render 1570: the Fort Worth Report's "Graduate of Fort Worth Housing Solutions program to serve on nonprofit’s
# board", published the afternoon of Jan. 2, opened its caption on the page's description, "This year, 20 families
# participated in the Family Self Sufficiency program.": a count of the year just ended, written before it ended, that would
# have gone out two days into the next one, where "this year" reads as the new year. In the first two weeks of January, a
# sentence that opens "This year," and counts what already happened ("participated", "has served") is last year's: it goes.
# "This year's parade", "So far this year" and a plan ("This year, the city will ...") stay
_COUNTED = r"(?:\d[\d,]*|" + "|".join(_COUNT_WORDS) + r"|dozens|hundreds|thousands|millions)"
_THIS_YEAR_TALLY_RE = re.compile(
    rf"^This year,\s+(?=[^.!?]*\b{_COUNTED}\b)"
    rf"(?=[^.!?]*(?:\b{_PAST_VERB}|\b(?:has|have)\s+(?:\w+\s+)?[a-z]+(?:ed|en|wn)\b))"
    r"(?![^.!?]*\b(?:will|would|plans?|planned|expects?|expected|aims?|hopes?|(?:is|are) set to)\b)", re.I)
LAST_YEARS_TALLY_DAYS = 14                            # the first two weeks of January
_JANUARY_CENTRAL = timezone(timedelta(hours=-6))      # Central Standard Time: January keeps no daylight saving


def last_years_tally(sentence: str, published: datetime | None) -> bool:
    """"This year, 20 families participated in ..." in a story published in the first two weeks of January."""
    if published is None or not _THIS_YEAR_TALLY_RE.match(sentence or ""):
        return False
    local = published.astimezone(_JANUARY_CENTRAL) if published.tzinfo else published
    return local.month == 1 and local.day <= LAST_YEARS_TALLY_DAYS


# Any time of year, the same description ahead of the lede ("Fort Worth Housing Solutions appointed a new commissioner — an
# individual who went through one of its own programs.") opens the caption on the page's fact line: a dek that opens on a
# period's count ("This year, 20 families ...", "In the last four years, 144 clients have benefited.") and never names the
# organization the headline names gives way to the first sentence that does, and the count follows the news
_PERIOD_COUNT_OPENER_RE = re.compile(
    r"^(?:(?:This|Last|Each|Every)\s+(?:past\s+)?(?:school\s+|fiscal\s+|calendar\s+)?(?:year|month|week|season|semester|quarter)|"
    r"(?:In|Over|During)\s+the\s+(?:last|past|previous|first)\s+(?:[\w-]+\s+)?(?:years?|months?|weeks?|decades?)|"
    r"Since\s+(?:\d{4}|its\s+(?:founding|launch|start|opening)))\s*,\s+"
    rf"(?=[^.!?]*\b{_COUNTED}\b)", re.I)
_PLACE_NAME_WORDS = {"Fort", "Worth", "Texas", "North", "Tarrant", "County", "City", "Dallas", "DFW", "Arlington", "The"}


def _headline_org_runs(title: str) -> list[str]:
    """"Fort Worth Housing Solutions" in "Graduate of Fort Worth Housing Solutions program to serve on nonprofit’s board": the
    runs of two or more capitalized words the headline names that say more than a place ("Tarrant County" names a place)."""
    words = [re.sub(r"[’']s$", "", w) for w in re.findall(r"[\w’'&.-]+", title or "")]
    runs: list[list[str]] = []
    cur: list[str] = []
    for i, w in enumerate(words):
        opener_only = i == 0 and not (len(words) > 1 and words[1][:1].isupper())   # "Graduate of ..." capitalized by place
        if w[:1].isupper() and not opener_only:
            cur.append(w)
            continue
        if cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [" ".join(r) for r in runs if len(r) >= 2 and any(x not in _PLACE_NAME_WORDS for x in r)]


def _count_dek_gives_way(out: list[str], title: str) -> int | None:
    """The place of the first sentence that names the headline's organization ("Fort Worth Housing Solutions appointed ..."),
    when the caption opens on a period's count that names it nowhere ("This year, 20 families participated ...")."""
    if len(out) < 2 or not title or _title_case(title) or not _PERIOD_COUNT_OPENER_RE.match(out[0]):
        return None
    runs = _headline_org_runs(title)
    own = {w for r in runs for w in r.split() if w not in _PLACE_NAME_WORDS}
    if not runs or any(re.search(rf"\b{re.escape(w)}\b", out[0]) for w in own):
        return None
    return next((k for k, s in enumerate(out) if k and any(r in s for r in runs)), None)


# Dec 10, render 741: CBS's "Coldest air of season? North Texas to stay warm ahead of rain, cold front ..." opened "On Thursday,
# North Texans can expect it to be sunny, breezy and nice. By the afternoon, temperatures climb into the mid-60s." and was
# rendered at 8:13 pm that Thursday for 8:26: from 5 pm on, the day a forecast opens on is spent. Its sentences about today's
# daytime go, with the ones that carry on that day ("By the afternoon, ..."), and tonight's ("lows ... Thursday night") and the
# days ahead take their place
_DAY_LEAD_RE = re.compile(r"^(?:on\s+|for\s+)?(today|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
                          r"(?!\s+(?:night|evening|overnight))", re.I)
_DAYTIME_ON_RE = re.compile(r"^(?:(?:by|in|during|through|into|later in)\s+(?:the\s+)?(?:morning|afternoon|midday|day|lunchtime)\b|"
                            r"(?:by\s+)?this\s+(?:morning|afternoon)\b|(?:afternoon\s+|daytime\s+)?highs\b)", re.I)
_OTHER_TIME_RE = re.compile(r"\b(?:tonight|overnight|night|evening|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|"
                            r"sunday|weekend)\b", re.I)
_REPORTED_DAY_RE = re.compile(r"\b(?:was|were|had|reached|hit|topped|peaked|recorded|set)\b", re.I)
# Dec 14, render 866: after "Monday in North Texas is off to a chilly, windy start ..." went, "However, winds from the northwest
# gusting up to 20 mph make it feel more like the 20s." would have opened the evening caption, and "Expect decreasing winds and
# cloud cover throughout the day." stayed in it: a sentence that carries on a spent one, or covers the rest of the day, goes too
_CARRY_ON_RE = re.compile(r"^(?:however|but|still|plus|also)\b", re.I)
_DAYLONG_RE = re.compile(r"\b(?:throughout|through|during|for|into) the (?:rest of the )?day\b|\ball day\b", re.I)


def drop_spent_day(sentences: list[str], at_local: datetime) -> list[str]:
    """A forecast's sentences without the ones about today's daytime when the post goes out at 5 pm or later: "On Thursday,
    North Texans can expect it to be sunny" and the "By the afternoon, temperatures climb ...", "However, winds ..." or
    "... throughout the day" that carries on that day. "Thursday night", "tonight" and a report of how the day went
    ("Thursday's high reached 66") stay."""
    if at_local.hour < 17:
        return list(sentences)
    today = at_local.strftime("%A").lower()
    out, spent = [], False
    for s in sentences:
        text = s.strip()
        lead = _DAY_LEAD_RE.match(text)
        if lead and lead.group(1).lower() in ("today", today) and not _REPORTED_DAY_RE.search(text):
            spent = True
            continue
        if spent and (_DAYTIME_ON_RE.match(text) or _CARRY_ON_RE.match(text) or _DAYLONG_RE.search(text)) \
                and not _OTHER_TIME_RE.search(text):
            continue
        spent = False
        out.append(s)
    return out


def spent_day_sentence(caption: str, at_local: datetime) -> str:
    """The first sentence of a forecast caption that is about today's daytime when it goes out at `at_local`, or ""."""
    sents = _split_sentences(collapse_ws(caption or ""))
    kept = drop_spent_day(sents, at_local)
    return next((s for s in sents if s not in kept), "")


# Dec 22, render 1174: CBS's "Hail, damaging winds, storms possible in North Texas Tuesday for First Alert Weather Day" was
# rendered at 9:21 pm that Tuesday and queued for 9:35, after the line of storms had crossed Tarrant County (the Weather
# Service's statement for it ran until 9:15). The card shows the headline, and from 9 pm on a headline that forecasts the day
# it goes out on is spent, whatever the caption kept about tonight
SPENT_HEADLINE_HOUR = 21
_FORECAST_HEADLINE_RE = re.compile(r"\b(?:possible|expected|likely|chances?|threats?|risks?|forecast|could|may|will|weather day|"
                                   r"on the way|ahead|coming|returns?|arrives?|moves? in|in store|outlook|to bring|brings?)\b", re.I)
_LATER_THAN_TODAY_RE = re.compile(r"\b(?:tonight|overnight|evening|night|tomorrow|weekend|this week|next week|holiday)\b|"
                                  r"\blate\s+(?:today|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def spent_day_headline(title: str, at_local: datetime) -> str:
    """The day a forecast headline names ("... storms possible in North Texas Tuesday ...") when that is the day the post
    goes out and it goes out at 9 pm or later, or "". A headline that looks to tonight, late in the day or another day
    ("Tuesday night", "late Tuesday", "freeze arrives Wednesday after Tuesday's storms") stays, and so does a report of the
    day ("Tuesday's storms leave ...", no forecast word)."""
    if at_local.hour < SPENT_HEADLINE_HOUR:
        return ""
    text = collapse_ws(title or "")
    if _LATER_THAN_TODAY_RE.search(text) or not _FORECAST_HEADLINE_RE.search(text):
        return ""
    today = at_local.strftime("%A").lower()
    if any(re.search(rf"\b{d}\b", text, re.I) for d in _WEEKDAYS if d != today):
        return ""
    m = re.search(rf"\b(today|{today})\b", text, re.I)
    return m.group(1) if m else ""


_WEATHER_PRODUCT_RE =re.compile(r"\b(?:watch|warning|advisory|alert|weather day)\b", re.I)


def passed_window(caption: str, now_local: datetime, published_local: datetime | None = None) -> str:
    """A time window the caption announces in the future tense that has already closed today: "will escort the remains ...
    between 6 and 7 a.m. Tuesday" drafted Tuesday afternoon. Returns the window, or "" when none has passed.

    Dec 6, render 578: WFAA's "Some showers still expected overnight - areas under tornado watch" (posted at 11:37 pm) said
    only "under tornado watch till 5am", no day, and was queued for 8:13 the next morning. A watch, warning or advisory runs
    to the first such hour after the story was published (`published_local`), so it is over once that hour has passed."""
    weekday = now_local.strftime("%A").lower()
    text = caption or ""
    for m in _WINDOW_RE.finditer(text):
        if not re.search(r"\bwill\b", text[max(0, m.start() - 250):m.start()], re.I):
            continue                              # "between 6 and 7 a.m." in the past tense is what happened, not a plan
        day = (m.group(6) or "").lower()
        if day not in ("today", weekday):
            continue                              # no day, or another day: not today's window
        hour = int(m.group(3)) % 12 + (12 if m.group(5).lower().startswith("p") else 0)
        if now_local > now_local.replace(hour=hour, minute=int(m.group(4) or 0), second=0, microsecond=0):
            return m.group(0)
    # Nov 26, render 273: CBS's "A First Alert Weather Day is in effect this morning until 9 a.m." drafted for 1:35 p.m.: an
    # alert or closure "until" a time today is over once that time has passed
    for m in _UNTIL_RE.finditer(text):
        around = f"{text[max(0, m.start() - 80):m.start()]} {text[m.end():m.end() + 24]}".lower()
        hour = int(m.group(1)) % 12 + (12 if m.group(3).lower().startswith("p") else 0)
        minute = int(m.group(2) or 0)
        if not re.search(r"\b(?:this morning|today|this afternoon|this evening|tonight|" + weekday + r")\b", around):
            if published_local is None or not _WEATHER_PRODUCT_RE.search(text[max(0, m.start() - 60):m.start()]):
                continue
            if re.search(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow)\b", around):
                continue                          # another day named: not a bare hour
            end = published_local.astimezone(now_local.tzinfo).replace(hour=hour, minute=minute, second=0, microsecond=0)
            if end <= published_local:
                end += timedelta(days=1)          # "till 5am" written at 11:37 pm is the next morning's 5 am
            if now_local > end:
                return m.group(0)
            continue
        if now_local > now_local.replace(hour=hour, minute=minute, second=0, microsecond=0):
            return m.group(0)
    return ""


# Dec 30, render 1459: CBS News Texas's "Family files wrongful death lawsuit against city of Rowlett, Dallas, police detectives
# and DART ..." (out at 8:22 am: "The announcement is being made at a planned news conference on Wednesday, Dec. 30 at 10
# a.m.") was queued for 11:01, behind the fireworks explainer, though 9:46 was free. A sentence that looks ahead to a clock
# time on the day the post goes out is spent once that time has passed: the queue takes a free slot before it when there is
# one (session.build_manifest), and drops the sentence when there is none
_AT_CLOCK_RE = re.compile(r"\b(?:at|for|by|from)\s+(?:(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)|(noon))", re.I)
_PLANNED_RE = re.compile(r"\b(?:will|planned|plans?\s+to|scheduled|set\s+to|expected\s+to|is\s+to|are\s+to|upcoming|"
                         r"later\s+today|is\s+being\s+(?:made|held)|are\s+being\s+held)\b", re.I)
_REPORTED_PAST_RE = re.compile(r"\b(?:was|were|had|canceled|cancelled|postponed|called off)\b", re.I)
_OTHER_DAY_RE = re.compile(r"\b(?:tomorrow|yesterday|next\s+week|last\s+week|last\s+night)\b", re.I)
_CLOCK_DATE_RE = re.compile(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
                           r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(\d{1,2})\b", re.I)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _names_day(sentence: str, day: datetime) -> bool | None:
    """True when the sentence names `day` (today, this morning, tonight, its weekday or its date), False when it names
    another day, None when it names none."""
    low = sentence.lower()
    weekday = day.strftime("%A").lower()
    if _OTHER_DAY_RE.search(low) or any(re.search(rf"\b{d}\b", low) for d in _WEEKDAYS if d != weekday):
        return False
    dated = _CLOCK_DATE_RE.findall(low)
    if any(m[:3] != _MONTHS[day.month - 1] or int(d) != day.day for m, d in dated):
        return False
    if dated or re.search(rf"\b(?:today|this\s+(?:morning|afternoon|evening)|tonight|{weekday})\b", low):
        return True
    return None


def clock_ahead(caption: str, day_local: datetime, published_local: datetime | None = None) -> list[tuple[str, datetime]]:
    """(sentence, time) for each sentence of the caption that looks ahead to a clock time on `day_local`'s day: "The
    announcement is being made at a planned news conference on Wednesday, Dec. 30 at 10 a.m.", or "Police will hold a news
    conference at 2 p.m." in a story out that morning (a sentence that names no day means the day it was written). A sentence
    that names another day, or tells what was planned and what became of it ("The rally, planned for 6 p.m., was canceled"),
    looks ahead to nothing."""
    out = []
    for para in (caption or "").split("\n\n"):
        for s in _split_sentences(para):
            m = _AT_CLOCK_RE.search(s)
            if not m or not _PLANNED_RE.search(s[:m.start()]) or _REPORTED_PAST_RE.search(s):
                continue
            named = _names_day(s, day_local)
            if named is False:
                continue
            if named is None and (published_local is None
                                  or published_local.astimezone(day_local.tzinfo).date() != day_local.date()):
                continue
            hour, minute = (12, 0) if m.group(4) else \
                (int(m.group(1)) % 12 + (12 if m.group(3).lower().startswith("p") else 0), int(m.group(2) or 0))
            if hour > 23 or minute > 59:
                continue
            t = day_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if named is None and t <= published_local:
                continue                          # "at 2 p.m." written at 3 pm is not today's 2 pm
            out.append((s, t))
    return out


def first_clock_ahead(caption: str, day_local: datetime, published_local: datetime | None = None) -> datetime | None:
    """The earliest clock time on `day_local`'s day that the caption looks ahead to (clock_ahead), or None."""
    times = [t for _, t in clock_ahead(caption, day_local, published_local)]
    return min(times) if times else None


def drop_passed_clock(caption: str, at_local: datetime, published_local: datetime | None = None) -> str:
    """The caption without its sentences that look ahead to a clock time that has passed by `at_local` (clock_ahead): "The
    announcement is being made at a planned news conference on Wednesday, Dec. 30 at 10 a.m." going out at 11:01. Returns ""
    when nothing would be left."""
    spent = {s for s, t in clock_ahead(caption, at_local, published_local) if t <= at_local}
    if not spent:
        return caption or ""
    paras = []
    for para in (caption or "").split("\n\n"):
        sentences = _split_sentences(para)
        keep = [s for s in sentences if s not in spent]
        if keep:
            paras.append(para if len(keep) == len(sentences) else " ".join(keep))
    return "\n\n".join(paras)


def video_title(title: str) -> str:
    """A station's video title ends with its channel tag or show name: Nov 25, "First look inside Fort Worth's Sandman
    Signature Hotel ahead of reopening after explosion | NBC DFW". The caption names the channel on its own line."""
    head, sep, tail = (title or "").rpartition(" | ")
    return head.strip() if sep and head.strip() and len(tail.split()) <= 4 else (title or "")


_CUT_TITLE_RE = re.compile(r"(?:…|\.\.\.)\s*$")


def full_video_title(title: str, summary: str, limit: int = 200) -> str:
    """A title the feed cut with an ellipsis ('Casa Manana in Fort Worth is performing "A Christmas Carol: A…') whose
    description opens with it is finished from the description, to the end of the sentence it was cut in (Dec 21, render
    1111: the link post read "WATCH: ... "A Christmas Carol: A…"). Any other title, or a finish over `limit`, stays."""
    t = collapse_ws(title or "")
    m = _CUT_TITLE_RE.search(t)
    if not m:
        return title or ""
    stem = t[:m.start()].rstrip()
    text = collapse_ws(summary or "")
    if len(stem) < 20 or not text.startswith(stem):
        return title or ""
    out = ""
    for sentence in _split_sentences(text):
        out = f"{out} {sentence.strip()}".strip()
        if len(out) >= len(stem):
            break
    return out if len(stem) < len(out) <= limit else (title or "")


# Jan 1, render 1528: WFAA's YouTube title "New Tarrant County Judge raises alarms over county's budget situation, says revenue
# has been 'cut to" is 100 characters, the most YouTube takes: the channel's own title ran past the limit and was cut inside a
# quote, and the link post read "WATCH: ... says revenue has been 'cut to". A title at the limit that stops mid-phrase (a quote
# left open, or a last word that needs what follows it) keeps its last whole clause; one with none is not shared (write_copy)
YOUTUBE_TITLE_LIMIT = 100
CUT_VIDEO_TITLE = "the video's title stops mid-phrase: YouTube cut it at its 100-character limit, with no whole clause before the cut"
# an apostrophe that stands for dropped letters ("Start 'Em", "rock 'n' roll", "the '90s") opens no quote
_QUOTE_OPEN_RE = re.compile(r"(?:^|(?<=[\s(\[]))(?:[\"“]|['‘](?!(?:em|n|til|cause|bout|round|tis|twas|\d\ds?)\b))(?=\w)", re.I)
# a quote closes before a space, punctuation, a dash ("a 'Ne Zha 2'-sized hit") or a possessive ("'RHOBH's"), after any
# mark ("may be 'great idea:'", "score 'A-'")
_QUOTE_CLOSE_RE = re.compile(r"(?<=\S)[\"'”’](?=$|[\s,.;:!?)\]\-–—]|s\b)")
_TITLE_CLAUSE_BREAKS = (", ", " — ", " – ", "; ", ": ")
# words no whole headline ends on: "what happened to her", "what fans have been begging for" and "here's why" end whole
_CUT_LAST_WORDS = frozenset(("a", "an", "the", "and", "or", "but", "nor", "of", "to", "its", "their", "our", "your", "my"))


def open_quote(text: str) -> bool:
    """A quotation the text opens and never closes: "... says revenue has been 'cut to". An apostrophe inside a word
    ("county's") opens nothing."""
    marks = sorted([(m.start(), 1) for m in _QUOTE_OPEN_RE.finditer(text or "")]
                   + [(m.start(), -1) for m in _QUOTE_CLOSE_RE.finditer(text or "")])
    depth = 0
    for _, step in marks:
        depth = max(0, depth + step)
    return depth > 0


def cut_video_title(title: str) -> bool:
    """A YouTube title at the platform's 100-character limit that stops mid-phrase: the channel's own title ran past it. A
    title the feed cut with an ellipsis is full_video_title's."""
    t = collapse_ws(title or "")
    if not YOUTUBE_TITLE_LIMIT - 5 <= len(t) <= YOUTUBE_TITLE_LIMIT or t.endswith(
            (".", "!", "?", "…", "...", '"', "”", "’", "'", ")")):
        return False
    return open_quote(t) or t.split()[-1].lower() in _CUT_LAST_WORDS


def whole_video_title(title: str, raw: str | None = None) -> str:
    """The title as it is, or for one YouTube cut at its limit (`raw`: the title as the feed gave it, when `title` has been
    tidied) its last whole clause: "New Tarrant County Judge raises alarms over county's budget situation". "" when nothing
    before the cut reads whole."""
    from .textutil import _dangles
    if not cut_video_title(raw if raw is not None else title):
        return title or ""
    t = collapse_ws(title or "")
    best = ""
    for sep in _TITLE_CLAUSE_BREAKS:
        idx = t.rfind(sep)
        while idx > 0:
            head = t[:idx].rstrip(" ,;:–—")
            if len(head.split()) >= 5 and not open_quote(head) and not _dangles(head):
                best = head if len(head) > len(best) else best
                break
            idx = t.rfind(sep, 0, idx)
    return best


# Dec 31, render 1496: CBS's "Fort Worth firefighters are battling a two-alarm fire at a pool supply company, officials say" led
# "Fort Worth firefighters are battling a three-alarm fire at a pool supply company ...": the fire had grown since the headline
# was written, and the card would have said two alarms over a caption that says three. A lead that restates the headline's fire
# with more alarms is the later count, and the card takes it; a lead with fewer is left alone (it may be another fire)
_ALARM_COUNT_RE = re.compile(r"\b(two|three|four|five|six|2|3|4|5|6)([- ])alarm\b", re.I)
_ALARM_WORDS = ("two", "three", "four", "five", "six")


def _alarm_number(word: str) -> int:
    w = word.lower()
    return int(w) if w.isdigit() else _ALARM_WORDS.index(w) + 2


def escalated_alarm(headline: str, summary: str) -> str:
    """'... battling a two-alarm fire ...' over a lead that says 'a three-alarm fire': the headline takes the lead's count."""
    m = _ALARM_COUNT_RE.search(headline or "")
    lead = _split_sentences(collapse_ws(summary or ""))[:1]
    n = _ALARM_COUNT_RE.search(lead[0]) if m and lead else None
    if not n or _alarm_number(n.group(1)) <= _alarm_number(m.group(1)):
        return headline
    count = _alarm_number(n.group(1))
    word = str(count) if m.group(1).isdigit() else _ALARM_WORDS[count - 2]
    if m.group(1)[:1].isupper():
        word = word.capitalize()
    return f"{headline[:m.start(1)]}{word}{headline[m.end(1):]}"


def only_tail_places(head: str, tail: str) -> bool:
    """The part a length cut would drop says where or when, and the part it keeps says neither."""
    return bool((_WHEN_RE.search(tail) or _WHERE_RE.search(tail)) and not (_WHEN_RE.search(head) or _WHERE_RE.search(head)))


def promo_blurb(caption: str) -> bool:
    sentences = [x.strip() for x in _split_sentences(collapse_ws(caption or "")) if x.strip()]
    return (bool(sentences) and all(_IMPERATIVE_START_RE.match(x) for x in sentences)
            and not _WHEN_RE.search(caption or "") and not _WHERE_RE.search(caption or ""))


# the template's beat search per category; plan_image never runs the culture/community/business/events/other ones, which name a
# Fort Worth landmark rather than the story's subject
DEFAULT_IMAGE_QUERIES = {"weather": "Fort Worth skyline storm clouds", "traffic": "Texas highway traffic night",
                         "crime": "police lights street night", "events": "concert crowd lights", "food": "Texas barbecue plate",
                         "sports": "football stadium Texas", "culture": "Fort Worth Stockyards", "community": "Fort Worth downtown street",
                         "business": "Fort Worth skyline day", "breaking": "Fort Worth downtown night", "other": "Fort Worth skyline"}


def strip_page_header(text: str, title: str) -> str:
    """A scraped page that opens with its site name and headline before the story: Nov 25, TCU Athletics' "TCU Athletics Frogs
    Head to Lubbock for Thanksgiving Showdown TCU heads to Lubbock for a Thanksgiving night showdown ..." went into the caption
    as one run-on sentence."""
    if not text or not title:
        return text
    at = text.lower().find(title.lower().strip(" ."), 0, len(title) + 60)
    if at < 0 or at > 50:
        return text
    rest = text[at + len(title.strip(" .")):].lstrip(" :|-–—.")
    return rest if len(rest) > 40 else text


# Dec 12, render 804: NBC 5's AMBER Alert for Chloe Aviles gave her height as "5’0′" (a closing quote for the feet, a
# prime for the inches), and the caption said she "is 5’0′ and 90 lbs". A height written with any mix of quotes and primes
# goes as feet and inches in primes ("5′0″"), which no quote count takes for an open quote; a lone "6'" fence or the '90s stay
_FEET_INCHES_RE = re.compile(r"(?<![\w.,’'′])(\d{1,2})\s?[’'′]\s?(\d|1[01])\s?(?:[’'′]{2}|[”\"″]|[′’'])(?![\w’'′”\"″])")


def feet_inches(text: str) -> str:
    """'is 5’0′ and 90 lbs' -> 'is 5′0″ and 90 lbs': a height in feet and inches, written in primes (render 804)."""
    return _FEET_INCHES_RE.sub(lambda m: f"{m.group(1)}′{m.group(2)}″", text or "")


# Dec 12, render 808: CBS Sports's "Jeremiah Smith wins 2026 Heisman Trophy" read "... Miami quarterback Darian Mensah for the
# honor. ' The Heisman win was one-sided as Smith collected 618 first-place votes ...": a quote mark left alone between two
# sentences kept the splitter from splitting there, the two went out as one sentence too long to keep, and the caption's
# "Lopez and Mensah finished third and fourth, respectively." named two men it never introduced. A quote mark that stands
# alone between two sentences, a space on each side, is litter and goes; when it closes a quote left open before it, it
# joins the sentence it closes instead
_STRAY_QUOTE_RE = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"”’)]))\s+(['\"‘’“”])\s+(?=[A-Z0-9\"“‘(])")


def _quote_open(before: str, mark: str) -> bool:
    if mark in "\"“”":
        return before.count('"') % 2 == 1 or before.count("“") > before.count("”")
    opened = max([before.rfind("‘")] + [m.start() for m in re.finditer(r"(?:^|(?<=\s))'(?=\w)", before)])
    return opened >= 0 and not re.search(r"[\w.,!?][’'](?!\w)", before[opened + 1:])


def stray_quotes(text: str) -> str:
    """'for the honor. ' The Heisman win was one-sided' -> 'for the honor. The Heisman win was one-sided' (render 808)."""
    text = text or ""
    return _STRAY_QUOTE_RE.sub(lambda m: f"{m.group(1)} " if _quote_open(text[:m.start()], m.group(1)) else " ", text)


# Dec 13, render 848: WFAA's YouTube video "2 ground stops issued Sunday at DFW Airport due to air traffic control staffing
# issues" came with the description "At one points, arriving flights were delayed by up to 45 minutes.", and the caption
# carried the slip word for word. "At one point" is an idiom whose noun is never plural: the source's slip is mended. "This
# one points to ..." (the pronoun and a verb) has no "at" before it and stays, and so does a "points-based" compound
_AT_ONE_POINTS_RE = re.compile(r"\b([Aa]t) one points\b(?![-\w’'])")


def at_one_point(text: str) -> str:
    """'At one points, arriving flights were delayed' -> 'At one point, arriving flights were delayed' (render 848)."""
    return _AT_ONE_POINTS_RE.sub(r"\1 one point", text or "")


# Dec 14 morning check-in: NBC 5's "Search for suspect underway after Dallas shooting injures 1" (render 850) said a shooting
# "injured a person early Sunday morning" and, a sentence on, that officers answered the call "at approximately 10:10 a.m.";
# the 8:10 am caption carried both and was mended by hand before it went out. A morning the source itself puts at 9 to 11
# a.m. is no early one: the "early" goes and the stated time stays. "Sunday morning" is true either way, so the mend never
# makes a sentence false; an "early" with no such time beside it stays
_EARLY_DAY_MORNING_RE = re.compile(r"\b([Ee])arly ((?:Sunday|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|this) morning)\b")
_LATE_MORNING_TIME_RE = re.compile(r"\b(?:9|10|11)(?::[0-5]\d)? ?[Aa]\.? ?[Mm]\b\.?")


def late_morning_not_early(text: str) -> str:
    """'a shooting injured a person early Sunday morning. Officers responded ... at approximately 10:10 a.m.' -> 'a shooting
    injured a person Sunday morning. ...' (Dec 14 morning check-in, render 850)."""
    text = text or ""
    if not _LATE_MORNING_TIME_RE.search(text):
        return text
    return _EARLY_DAY_MORNING_RE.sub(lambda m: m.group(2)[:1].upper() + m.group(2)[1:] if m.group(1) == "E" else m.group(2), text)


# Dec 31, render 1478: WFAA's "On this Iowa off day, Hawkeyes arrive for CFP quarterfinal at Cotton Bowl against Notre Dame"
# came with a feed sentence that put the same game in another round ("The No. 11 Iowa Hawkeyes have arrived in North Texas for
# their College Football Playoff semifinal against third-ranked Notre Dame."): NBC 5 and ESPN called it the quarterfinal, and
# the caption would have carried the slip. A sentence that puts the headline's game (the headline's opponent) in another round
# than the headline's contradicts it, and the story waits for the feed's next edit. A sentence about another game ("the winner
# advances to the semifinal against Utah or Miami") or about both rounds ("beat Ole Miss in the first round and faces Notre Dame
# in the quarterfinal") stays
_ROUND_WORD_RE = re.compile(r"\b(first[- ]round|second[- ]round|quarter-?finals?|semi-?finals?|national championship(?: game)?|"
                            r"(?:championship|title) game)\b", re.I)
_ROUND_GAME_OPPONENT_RE = re.compile(r"\s+(?:(?:game|matchup|showdown|clash|meeting|contest|tilt|rematch)\s+)?"
                                     r"(?:against|vs\.?|versus|with|over|facing)\s+([^.;:!?]{0,48})")
_ROUND_NOT_TEAM = {"cfp", "college", "football", "playoff", "playoffs", "bowl", "the", "no", "ncaa", "fbs", "game", "big",
                   "texas"}
ROUND_CONTRADICTED = "a sentence puts the headline's game in another round: the source contradicts itself"
# Jan 1, render 1519: every sentence the feed gave was set aside by the caption's own reading; the caption would only repeat the
# headline, so the story waits for the feed's next edit (session.WRITER_RETRY_REASONS)
HEADLINE_ONLY_CAPTION = "no sentence to post under the headline: the caption would only repeat it"


def _round_name(word: str) -> str:
    w = word.lower()
    for key in ("quarter", "semi", "first", "second"):
        if w.startswith(key):
            return {"quarter": "quarterfinal", "semi": "semifinal", "first": "first round", "second": "second round"}[key]
    return "championship"


def round_contradicted(title: str, summary: str) -> str:
    """The round a summary sentence gives the headline's game when the headline names another one ('semifinal' under '...
    arrive for CFP quarterfinal at Cotton Bowl against Notre Dame', render 1478), or ''."""
    heads = {_round_name(m.group(1)) for m in _ROUND_WORD_RE.finditer(title or "")}
    if len(heads) != 1:
        return ""
    teams = {w.lower() for w in re.findall(r"\b[A-Z][\w'’.&-]{2,}", title or "")} - _ROUND_NOT_TEAM
    for sentence in re.split(r"(?<=[.!?])\s+", collapse_ws(summary or "")):
        found = list(_ROUND_WORD_RE.finditer(sentence))
        if not found or {_round_name(m.group(1)) for m in found} & heads:
            continue
        for m in found:
            o = _ROUND_GAME_OPPONENT_RE.match(sentence, m.end())
            names = {w.lower() for w in re.findall(r"\b[A-Z][\w'’.&-]{2,}", o.group(1))} if o else set()
            if names & teams:
                return _round_name(m.group(1))
    return ""


def write_copy(story: Story, settings: Settings, now: datetime, *, force_template: bool = False) -> tuple[PostCopy, str]:
    story.summary = strip_page_header(story.summary or "", story.title or "")
    story.summary = headline_spelling(story.summary or "", story.title or "")
    story.summary = feet_inches(story.summary or "")
    story.summary = stray_quotes(story.summary or "")
    story.summary = at_one_point(story.summary or "")
    story.summary = late_morning_not_early(story.summary or "")
    if (story.source_kind == "rss" and not story.official and (story.category or "") == "sports"
            and _sentences(story.summary or "") and cut_off(story.summary or "")):
        whole = collapse_ws(story.summary or "")
        ends = list(re.finditer(r"[.!?][\"”’]?\s+(?=[A-Z“\"])", whole))
        if ends:
            tail = salvage_day_cut(whole[ends[-1].end():])
            if tail:
                story.summary = whole[:ends[-1].end()] + tail     # Nov 26: "... as the Predators beat Dallas 3-1 on..."
    if (story.source_kind == "rss" and not story.official and (story.category or "") == "sports"
            and not _sentences(story.summary or "") and cut_off(story.summary or "")):
        lead = salvage_lead(story.summary or "")
        if lead and _sentences(lead):
            story.summary = lead                  # the wire recap's first clause; the score itself is the card's headline
    if story.source_kind == "rss" and not story.official and _CLIP_LEAD_RE.match(story.summary or ""):
        # "Watch Titans rookie Carnell Tate score a wild 59-yard touchdown ...": the page is a highlight clip, and a card
        # cannot play it (Nov 22, CBS Sports, render 127)
        return PostCopy(skip=True, skip_reason="a video highlight page: its point is a clip we cannot show", category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    if story.source_kind == "rss" and not story.official and (personnel_press_release(story.summary or "") or
                                                              press_release(story.summary or "")):
        return PostCopy(skip=True, skip_reason="a company press release", category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    if story.source_kind == "rss" and not story.official and stale_meeting_recap(story, now):
        return PostCopy(skip=True, skip_reason="a meeting recap more than a week old", category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    from .filters import automated_preview
    if story.source_kind == "rss" and not story.official and automated_preview(story.summary or ""):
        # Nov 27, render 307: NBC 5's "Portland Timbers host FC Dallas in Western Conference semifinals" passed the filter on
        # the feed's one-line teaser; the article it read was the wire's machine-written preview (LINE: Portland +108 ...
        # BOTTOM LINE: ... TOP PERFORMERS:), checked only before the article was read
        return PostCopy(skip=True, skip_reason="an automated stats preview (LINE / BOTTOM LINE), not news", category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    from .filters import column_intro
    if story.source_kind == "rss" and not story.official and column_intro(story.summary or ""):
        # Dec 16, render 938: the Fort Worth Report's "Antique accordion brings Fort Worth musician closer to his roots" passed
        # the filter on the feed's teaser; the article it read opens "Welcome to The Soundcheck, a biweekly music column", and
        # the caption kept the columnist's voice once that line was cut as boilerplate
        return PostCopy(skip=True, skip_reason="a column: the page introduces itself as one", category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    from .filters import verdict_voice
    if story.source_kind == "rss" and not story.official and verdict_voice(story.summary or ""):
        # Dec 29, render 1416: a dek that passes judgment ("... doing their best to prove their anti-corruption critics right")
        # may come with the page, after the filter read the feed's teaser
        return PostCopy(skip=True, skip_reason="a column's rhetoric: the lead grades someone in the writer's own voice",
                        category=story.category or "other", headline=truncate(story.title, 110, ""), caption="",
                        first_comment="", hashtags=[], image_query="", location=""), "template"
    if story.source_kind == "rss" and not story.official and roundup_without_picks(story.title, story.summary or ""):
        # Dec 3, render 477: CultureMap's "These are the 19 best things to do in Fort Worth this weekend" came with its intro
        # only ("... Below are the best ways to spend your free time this weekend. ... City of Grapevine…"): the caption would
        # have named none of the 19 picks
        return PostCopy(skip=True, skip_reason="a roundup whose picks the caption cannot carry", category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    if story.source_kind in ("rss", "video") and year_roundup(story.title):
        # Dec 18, render 1003: the City of Arlington's "A Year to Remember: Five Stories That Defined Arlington in 2026", an
        # official release, drafted with its intro alone and the city's "Top Stories 2026" title graphic
        return PostCopy(skip=True, skip_reason="a year-in-review roundup: stories already told, which the caption cannot carry",
                        category=story.category or "other", headline=truncate(story.title, 110, ""), caption="", first_comment="",
                        hashtags=[], image_query="", location=""), "template"
    if story.source_kind in ("rss", "video") and round_contradicted(story.title or "", story.summary or ""):
        # Dec 31, render 1478: "... arrived in North Texas for their College Football Playoff semifinal against third-ranked
        # Notre Dame." under a quarterfinal headline; the feed's next edit is tried again, like a headline-only feed
        return PostCopy(skip=True, skip_reason=ROUND_CONTRADICTED, category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    if story.source_kind == "video" and cut_video_title(story.title or "") and not whole_video_title(story.title or ""):
        # Jan 1, render 1528: a title YouTube cut at its 100-character limit, with nothing whole before the cut, would go out as
        # "WATCH: ... 'cut to"; the channel may fix its title, and the video is tried again next run
        return PostCopy(skip=True, skip_reason=CUT_VIDEO_TITLE, category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    if story.source_kind == "rss" and not story.official and not _sentences(story.summary or ""):
        # the feed gave a headline and nothing to say under it: a post that is its own headline is not a post
        return PostCopy(skip=True, skip_reason="no summary to post: the feed gave only a headline", category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    if story.source_kind == "rss" and not story.official \
            and not _sentences(story.summary or "", title=story.title or "", published=story.published):
        # Jan 1, render 1519: the feed had a sentence, and the caption's own reading (which weighs each sentence against the
        # headline) set it aside, so the text card went out with a caption that repeated the card word for word. What the
        # caption will say is read the way the caption reads it; with nothing left, the story waits for the feed's next edit
        return PostCopy(skip=True, skip_reason=HEADLINE_ONLY_CAPTION, category=story.category or "other",
                        headline=truncate(story.title, 110, ""), caption="", first_comment="", hashtags=[], image_query="", location=""), "template"
    copy, writer = None, "template"
    if settings.writer != "template" and not force_template:
        copy = claude_code_copy(story, settings, now)
        writer = "claude-code"
        if copy is None:
            copy, writer = claude_copy(story, settings, now), "claude-api"
    if copy is None:
        copy, writer = template_copy(story, settings, now), "template"
    if copy.skip:
        return copy, writer
    out = finalize(copy, story, settings)
    out.caption = headline_spelling(out.caption, story.title or "")
    out.caption = restate_relative_day(out.caption, story.summary or "", now, settings.tz)
    out.caption = drop_stray_on(out.caption)
    out.caption = drop_station_plug(out.caption)                          # render 1372
    out.caption = introduce_speakers(out.caption, story.summary or "")
    out.caption = second_reference(out.caption, story.summary or "")     # render 1138
    out.caption = introduce_listeners(out.caption, story.summary or "")
    kept = drop_unintroduced_speakers(out.caption, story.summary or "", story.title or "")
    if kept != (out.caption or ""):
        if not kept:
            return out.model_copy(update={"skip": True, "skip_reason": "its only sentence quotes a surname the source never "
                                                                         "introduces"}), writer
        out.caption = kept
    out.caption = police_agreement(out.caption)
    if story.source_kind == "rss" and promo_blurb(out.caption):
        return out.model_copy(update={"skip": True, "skip_reason": "a promotional blurb: it only tells the reader to do something, "
                                                                     "with no time and no place"}), writer
    return out, writer
