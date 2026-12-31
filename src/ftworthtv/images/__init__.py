"""Decide which real photo illustrates a post, fetch it legally, and render the branded card."""
from __future__ import annotations

import logging
import re
from pathlib import Path

from PIL import Image

from ..config import Settings
from ..models import CATEGORY_LABELS, ImageAsset, PostDraft, Story
from ..sources import cameras
from ..state import State
from ..textutil import fmt_time, to_local
from .card import render_card, render_plain, render_quote_card, render_tweet_card
from .fetch import download_image
from .providers import FORT_WORTH, HOME_SCOPES, abroad_matters, find_photo

log = logging.getLogger(__name__)


def quote_fields(story, settings) -> tuple[str, str | None, str, str, bool]:
    """(author, source line, quoted text, when, bold_first_line) for the post-inside-a-post card.

    The card quotes the source's own public text (headline + first sentence, or the bulletin fields) under the source's name.
    The grey line shows where that text comes from: the real @handle when the story *is* a social post (extra.post_url),
    otherwise the website domain. No platform logos, no invented engagement numbers. Paragraphs are separated by a blank
    line; the renderer shows later paragraphs only when they fit whole."""
    import re
    from urllib.parse import urlparse
    from ..textutil import fmt_time, to_local, smart_headline
    from ..writer import _first_sentence, _tidy
    brand = settings.brand
    handles = (brand.get("card", {}) or {}).get("quoted_handles", {}) or {}
    x = story.extra
    kind = story.source_kind
    bold = False
    when = ""
    if story.published:
        local = to_local(story.published, settings.tz)
        when = fmt_time(story.published, settings.tz) if kind in ("nws_alert", "nws_forecast") else local.strftime("%b %d").replace(" 0", " ")
    if kind == "wanted":
        author = x.get("agency", story.source)
        bold = True
        text = (f"WANTED: {x.get('name')}\nWanted for {str(x.get('charge', '')).lower()}.\n"
                f"Crime Stoppers will pay up to {x.get('reward')} for information leading to an arrest. Call {x.get('tip_phone')}.")
    elif kind == "nws_alert":
        author = "NWS Fort Worth"
        bold = True
        text = f"{x.get('event', 'Weather alert')} for {x.get('area', 'Tarrant County')}" + (f" until {x.get('ends_text')}" if x.get("ends_text") else "") + "."
        instr = _first_sentence(x.get("instruction", "")) if x.get("instruction") else ""
        if instr:
            text += f"\n\n{instr}"
    elif kind == "nws_forecast":
        author = "NWS Fort Worth"
        text = f"Today: {x.get('short', '')}, high near {x.get('high', '')}°." + (f" Wind {x['wind']}." if x.get("wind") else "")
        m = re.search(r"Tonight: ([^.]+)\.", story.summary or "")
        if m:
            tonight = m.group(1)
            text += f"\nTonight: {tonight[0] + tonight[1:].lower() if tonight else ''}."
    elif kind in ("event", "event_roundup"):
        author = x.get("venue") or story.source
        bold = True
        text = f"{story.title.split(' at ')[0]}\n{x.get('when', '')}" + (f" · {x.get('venue')}" if x.get("venue") else "")
    elif kind == "arrest_log":
        author = story.source
        bold = True
        text = story.title + "\n" + "\n".join(f"• {e.get('name')} – {_tidy(str(e.get('charge', '')))}" for e in x.get("entries", [])[:6])
    else:
        author = story.source
        first = _first_sentence(story.summary) if story.summary else ""
        head = _tidy(smart_headline(story.title, 110))
        text = head + (f"\n\n{first}" if first and first.lower()[:30] != head.lower()[:30] else "")
    if x.get("post_url"):
        line = handles.get(author) or handles.get(story.source) or urlparse(x["post_url"]).netloc.replace("www.", "")
    else:
        line = urlparse(story.url).netloc.replace("www.", "") if story.url else None
    return author, line, text.strip(), when, bold


def quote_footer(story, credit: str | None) -> str | None:
    """Only a photo credit, and only when the photo is not the source's own (stock / Creative Commons). The source's own
    rendering (render 891) is its own too."""
    src = story.source.lower()
    if not credit or credit.lower().startswith(("photo: " + src, "rendering: " + src, "radar:", "image: ticketmaster")):
        return None
    if story.image_policy == "source_image" and credit in (story.image_credit or "", rendering_credit(story, story.image_credit or "")):
        return None
    return credit


def short_agency(name: str) -> str:
    """'Fort Worth Police Department' -> 'FWPD', 'Texas DPS' stays."""
    words = [w for w in name.replace("-", " ").split() if w[0].isupper()]
    if len(words) >= 3 and "Police" in words:
        return "".join(w[0] for w in words)
    return name


def place_words(label: str, stamp, avoid: tuple[str, ...]) -> tuple[str, ...]:
    """The other-city words a photo for this subject must not carry. A person, band or team is the same wherever the picture
    was taken: Nov 24, "U2 performing at Sphere in Las Vegas" (Nevada) was refused for a story about U2 in Arlington. Places,
    buildings and beats keep the check (a "Texas skyline" that is really Houston)."""
    from .subject import photo_age_bar
    return () if photo_age_bar(label, stamp) else avoid


# the words a charger's file names (render 799): "Electrify America charging station", "Tesla Supercharger in Waco"
EV_CHARGER_FILE_WORDS = "charging|charger|chargers|supercharger|superchargers|chargepoint|charge point"


def requiring(query, words: str):
    """A provider query (a string, or (query, avoid[, require])) that also requires one of `words` in the file's title."""
    if isinstance(query, tuple):
        q, avoid = query[0], tuple(query[1])
        require = tuple(query[2]) if len(query) > 2 else ()
    else:
        q, avoid, require = query, (), ()
    return (q, avoid, require + (words,))


_IMMIGRATION_RE = re.compile(r"\b287\(g\)|\b(?:immigration|deportations?|deport(?:s|ed|ing)?|detainers?|border patrol|"
                             r"undocumented|asylum)\b", re.I)


def immigration_enforcement(text: str) -> bool:
    """A story about immigration enforcement (ICE, 287(g), deportation). "ICE" counts only in capitals: an ice storm is weather."""
    return bool(re.search(r"\bICE\b", text or "")) or bool(_IMMIGRATION_RE.search(text or ""))


def _download(url: str, dest: Path, headers: dict | None = None) -> Path | None:
    from .fetch import wp_original, wp_scaled
    # Dec 17, render 957: the Fort Worth Report's "2 schools will close as Mansfield ISD addresses budget, enrollment issues" came
    # with the feed's "Mansfield-ISD-5-300x200.jpg"; the original upload is a 22.8 MB camera file, past the download limit, so
    # the card fell back to the 300-pixel copy and came out soft. A WordPress upload over 2560 pixels also has a 2560-pixel copy
    # ("Mansfield-ISD-5-scaled.jpg", the page's own og:image): that copy first, the original next (render 560), the size copy last
    for attempt in (wp_scaled(url), wp_original(url), url):
        if not attempt:
            continue
        try:
            return download_image(attempt, dest, headers=headers)
        except Exception as exc:
            log.warning("image download failed %s: %s", attempt, exc)
    return None


_THIRD_PARTY_RE = re.compile(r"\b(courtesy|rendering|renderings|getty|ap photo|associated press|reuters|afp|handout|screenshot|screen grab|file photo|"
                             r"via [A-Z]|(?:campaigns?|provided|submitted|contributed|used with permission|special to|family photo)\b)", re.I)
# Nov 25: the Fort Worth Report's House 93 story carried the candidates' own headshots, credited "Ericka Lomick and Alan Blaylock
# campaigns": a campaign's, a family's or a company's photo on a newsroom's page is theirs, not the newsroom's to license
_WIRE_TAG_RE = re.compile(r"\b(?:AP|AFP|UPI|EPA)\b")          # case-sensitive: "(Damian Dovarganes | AP archives)" is a wire photo
# Dec 15, render 891: the City of Arlington's "City to Dedicate 'Touched by Time' Sculpture Downtown on Dec. 18, 2026" carried
# the city's April design image, "articles-touched-by-time-rendering.jpg" (the plaza photographed with the glass column drawn
# in), and the first comment credited it "Photo: City of Arlington". A picture the source's own file names a rendering is
# credited as one: a design is not a photograph of what was built.
_RENDERING_NAME_RE = re.compile(r"(?<![a-z])(?:renderings?|renders?|rendered|artists? (?:conception|impression))(?![a-z])")


def rendering_credit(story: Story, credit: str) -> str:
    """'Photo: City of Arlington' -> 'Rendering: City of Arlington' when the source's image file is named a rendering
    ("articles-touched-by-time-rendering.jpg", "PlazaRendering_2.png"); any other credit is kept as it is."""
    from urllib.parse import unquote, urlparse
    if not credit.startswith("Photo: "):
        return credit
    name = unquote(urlparse(story.image_url or "").path.rsplit("/", 1)[-1])
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)            # camelCase: "TouchedByTimeRendering"
    name = re.sub(r"[\W_]+", " ", name).lower()
    return "Rendering: " + credit[len("Photo: "):] if _RENDERING_NAME_RE.search(name) else credit
# Dec 8, render 649: the Fort Worth Report's "UTA launches innovative AI-driven architecture research lab" carried the university's
# own photo, credited "UT Arlington - Herschel Heath" with no "courtesy": a credit that names a university, a school district, a
# city or county office, a hospital, a museum, a team's athletics office or a company, and not the outlet, is that
# institution's photo, and the outlet's CC terms do not cover it (case-sensitive, so "Uta" the first name is not UTA)
_INSTITUTION_CREDIT_RE = re.compile(
    r"\b(?:UT[ -](?:Arlington|Austin|Dallas|Tyler|Southwestern|Health)|UTA|UNT|UTSW|TCU|SMU|TWU|TCC|Texas Wesleyan|"
    r"Universit(?:y|ies)|College|ISD|School District|Schools|City of|County|Police|Sheriff|Fire Department|Fire Rescue|"
    r"Department|Hospital|Health|Medical|Museum|Zoo|Foundation|Chamber|Athletics|Inc|LLC|Corp|Company)\b")


def institution_credit(story: Story) -> bool:
    """The page credits an institution, not the outlet or its photographer ("UT Arlington - Herschel Heath", "Fort Worth ISD")."""
    credit = (story.extra.get("page_credit") or "").strip()
    if not credit or (story.source or "").lower() in credit.lower():
        return False
    return bool(_INSTITUTION_CREDIT_RE.search(credit))


# Dec 8, render 665: the Fort Worth Report carried KERA News' "Tarrant Democratic commissioners break quorum amid vote to honor
# outgoing Republican leaders" with KERA's own file photo of the commissioners, credited "Yfat Yossifor | KERA": a partner
# station's or another newsroom's photo on the outlet's page is that newsroom's, and the outlet's CC terms cover only its own
# photographers (call letters are case-sensitive, so "Kera" the first name and "Fox" the surname are names)
_NEWSROOM_CREDIT_RE = re.compile(
    r"\b(?:KERA|KXAS|KDFW|KTVT|KTXA|WFAA|KXAN|KVUE|KUT|KRLD|NBC|NBCDFW|FOX|CBS|ABC|CNN|NPR|PBS|Fox (?:4|News|Sports)|"
    r"Telemundo|Univision|Spectrum News|Star-Telegram|Dallas Morning News|Houston Chronicle|Express-News|American-Statesman|"
    r"Dallas Observer|D Magazine|Texas Monthly|Fort Worth Weekly|Fort Worth Business Press|Fort Worth Magazine|Dallas Express|"
    r"Houston Public Media|Texas Standard|Texas Tribune|Fort Worth Report|New York Times|Washington Post|USA Today|Bloomberg|"
    r"ProPublica)\b")
_OWN_NEWSROOMS = {"fort worth report": ("Fort Worth Report", "Arlington Report"), "the texas tribune": ("Texas Tribune",)}
# Dec 8, render 672: the Report's "Bill seeks to shut off water projects 50 years in planning, including Marvin Nichols" led with
# KERA's 2021 photo of a Northeast Texas timber farm, its caption closing "(Keren Carrión | KERA News) Credit: Keren Carrión |
# KERA News". The credit line kept only "Keren Carrión" (a "|" ends a credit) and the (credit) was no longer the caption's last
# word, so the card said "Photo: Keren Carrión / Fort Worth Report (CC BY-ND)". A closing "Credit:" line is read whole, and the
# (credit) just before it too.
_CLOSING_CREDIT_RE = re.compile(r"\b(?:photo\s+)?credit:\s*([^()\n]{3,80})$", re.I)
# Dec 18, render 986: the Texas Tribune's Dan Patrick story (co-published with the Houston Chronicle and ProPublica) led with a
# collage captioned "Emily Scherer for The Texas Tribune and ProPublica. Source images: The Texas Tribune and documents obtained
# by the Houston Chronicle.", and the card went out as the Tribune's own photo. ProPublica keeps its photos and illustrations,
# and a collage made from another newsroom's material is that newsroom's too: the caption's "Source images:" list is read
# like a credit
_SOURCE_LIST_RE = re.compile(r"\bsource (?:images?|photos?|photographs?|material|footage)\s*:\s*([^\n]{3,160}?)\.?\s*$", re.I)


def newsroom_credit(story: Story) -> str:
    """The page credits another newsroom or a station ("Yfat Yossifor | KERA", "Fort Worth Star-Telegram Collection"): its
    name, else "". The credit line and the caption's closing (credit) and "Credit:" line are read, never the caption's own
    words."""
    caption = full_caption(story)                      # a long caption's closing credit too (render 1137)
    credits = [story.extra.get("page_credit") or ""]
    source_list = _SOURCE_LIST_RE.search(caption)
    if source_list:                                    # what a collage was made from (render 986)
        credits.append(source_list.group(1))
        caption = caption[:source_list.start()].rstrip()
    closing = _CLOSING_CREDIT_RE.search(caption)
    if closing:
        credits.append(closing.group(1))
        caption = caption[:closing.start()].rstrip()
    tail = re.search(r"\(([^()]{3,80})\)\s*$", caption)
    if tail:
        credits.append(tail.group(1))
    text = " ".join(credits)
    owns = _OWN_NEWSROOMS.get((story.source or "").lower(), (story.source or "",))
    for own in owns:
        if own:
            text = re.sub(re.escape(own), " ", text, flags=re.I)
    m = _NEWSROOM_CREDIT_RE.search(text)
    return m.group(0) if m else other_org_byline(credits, owns)


# Dec 24, render 1219: the Texas Tribune's "A Texas teen's heart stopped after years of drinking Monster. The company fought his
# lawsuit with research it sponsored." (an investigation by The Examination, co-published by the Tribune) led with The
# Examination's portrait of Cody Bledsoe, credited on the page "Johnathan Johnson for The Examination", and the card said "Photo:
# Johnathan Johnson for The Examination / The Texas Tribune": the list of newsrooms did not know The Examination. A photographer
# "for" an organization made the photo for it: a byline credit "Name for <Org>" that names neither the outlet nor a fellowship
# (Report for America) is that organization's photo, whichever newsroom it is; a credit shared with another one ("for The Texas
# Tribune and ProPublica") is the other's too
_ORG_NAME = r"(?:[Tt]he\s+[A-Z0-9][\w&.'’-]*|[A-Z][\w&.'’-]*)(?:\s+(?:[A-Z0-9][\w&.'’-]*|of|and|&))*"
_FOR_ORG_RE = re.compile(r"\b[A-Z][\w.'’-]*,?\s+for\s+(" + _ORG_NAME + r"(?:\s*/\s*" + _ORG_NAME + r")*)")


def other_org_byline(credits: list, owns: tuple = ()) -> str:
    """The organization a byline credit says the photo was made for, when it is not the outlet: "Johnathan Johnson for The
    Examination" -> "The Examination"; "Shelby Tauber for The Texas Tribune" on the Tribune, "Brian Hayes for the Fort Worth
    Report" on the Report and the fellowships that place photographers (Report for America) -> ""."""
    mine = [o.lower() for o in owns if o]
    for credit in credits:
        for m in _FOR_ORG_RE.finditer(_FELLOWSHIP_RE.sub(" ", credit or "")):
            for part in re.split(r"\s+(?:and|&)\s+|\s*/\s*", m.group(1)):
                org = part.strip(" .,;:|")
                name = re.sub(r"^the\s+", "", org, flags=re.I).lower()
                if len(name) >= 3 and name != "the" and not any(name.startswith(o) or o in name for o in mine):
                    return org
    return ""


# Dec 11, render 773: the Report's "Arlington ISD renewed a district of innovation plan. What does that mean for schools?" led
# with its own photo of the district's boardroom, the caption closing "(Maria Crane | Fort Worth Report/CatchLight Local/Report
# for America)" and the page giving no credit line. With no line to read, the photo was taken for an uncredited one, and the
# card fell back to a library school bus at an Army post's school. A caption's closing credit that names the outlet itself is
# the photo's credit line; the fellowships that place a newsroom's photographers (CatchLight Local, Report for America) are
# programs, not names.
_FELLOWSHIP_RE = re.compile(r"\b(?:CatchLight(?:\s+Local)?|Report\s+for\s+America)\b", re.I)


# Dec 22, render 1137: the Fort Worth Report's "Benbrook High School drill team leader makes 'space for everyone' on and off
# the field" led with its own photo of Laila Marie Myles at her dance studio, the 287-character caption closing "(Brian Hayes
# for the Fort Worth Report)". The page reader keeps the lead caption's first 240 characters (page_caption), so the credit was
# cut off, the photo counted as uncredited, and the card fell back to the library's Dell City ISD school bus. The page's
# figures keep each caption whole (1,200 characters): the lead caption's credit is read from its figure.
def full_caption(story: Story) -> str:
    """The page's lead caption whole: the page figure whose caption is page_caption at full length, else page_caption."""
    caption = " ".join((story.extra.get("page_caption") or "").split())
    if not caption:
        return ""
    for fig in story.extra.get("page_figures") or []:
        text = " ".join(str(fig.get("caption") or "").split()) if isinstance(fig, dict) else ""
        if len(text) > len(caption) and text.startswith(caption[:200]):
            return text
    return caption


def closing_credit(story: Story) -> str:
    """The credit the lead caption closes with, read from the whole caption ("Brian Hayes for the Fort Worth Report", or a
    closing "Credit: ..." line), whoever it names; else ""."""
    caption = full_caption(story)
    closing = _CLOSING_CREDIT_RE.search(caption) or re.search(r"\(([^()]{3,80})\)\s*$", caption)
    return closing.group(1).strip() if closing else ""


def caption_credit(story: Story) -> str:
    """The credit a page closes its caption with ("(Maria Crane | Fort Worth Report/CatchLight Local/Report for America)", or
    a closing "Credit: ..." line), when it names the outlet itself; else ""."""
    credit = closing_credit(story)
    own = _OWN_NEWSROOMS.get((story.source or "").lower(), (story.source or "",))
    return credit if credit and any(o and o.lower() in credit.lower() for o in own) else ""


def photo_credit_line(story: Story) -> str:
    """The page's credit line, or else the caption's closing credit when it names the outlet (render 773)."""
    return (story.extra.get("page_credit") or "").strip() or caption_credit(story)


def named_credit(story: Story) -> bool:
    """A newsroom's photo credit names the photographer ("Maria Crane | Fort Worth Report", "Michael Cavazos for The Texas
    Tribune"). Nov 25: a former agency head's official headshot in a Texas Tribune graphic came with no credit line at all,
    and the Tribune's terms cover only its own staff's photos."""
    rest = re.sub(re.escape(story.source), " ", photo_credit_line(story), flags=re.I)
    for own in _OWN_NEWSROOMS.get((story.source or "").lower(), ()):
        rest = re.sub(re.escape(own), " ", rest, flags=re.I)
    rest = _FELLOWSHIP_RE.sub(" ", rest)
    rest = re.sub(r"\b(?:photo|photos|by|for|the|staff|credit|via)\b|[|/,:()\-–—]", " ", rest, flags=re.I)
    return bool(re.search(r"\b[A-Z][a-z]+\b", rest))


# Dec 17, render 959: the Texas Tribune's "Texas saw slowest population growth since 1988 amid immigration crackdown" led with
# the file photo from its October story on Sabinal's mayor, captioned "Sabinal is a small town near Uvalde, about 60 miles west
# of San Antonio.": the town's main street, "Welcome to SABINAL" painted on a wall. The article never names Sabinal, and on
# the card the census story read as that town's. A caption that introduces a place ("Sabinal is a small town near Uvalde",
# "Welcome to Sabinal") makes the place the photo's subject: the photo fits a story that names the place, and no other.
_PLACE_NAME = r"(?!(?:This|That|It|There|Here|What|Which|The|A|An)\b)(?P<place>[A-Z][\w.'’-]+(?:\s+[A-Z][\w.'’-]+){0,3})"
_PLACE_INTRO_RES = (
    re.compile(r"^\s*" + _PLACE_NAME + r"(?:,\s*Texas)?,?\s+is\s+an?\s+(?:[\w-]+\s+){0,3}?"
               r"(?:town|city|village|community|suburb)\b"),
    re.compile(r"\b(?:Welcome to|welcomes visitors to)\s+" + _PLACE_NAME),
)


def other_place_photo(story: Story) -> str:
    """The page's caption introduces a place as the photo's subject ("Sabinal is a small town near Uvalde ...") and the
    headline and summary never name it: that place, else "" (render 959)."""
    caption = (story.extra.get("page_caption") or "").strip()
    if not caption:
        return ""
    text = f"{story.title or ''} {story.summary or ''}".lower()
    for rx in _PLACE_INTRO_RES:
        m = rx.search(caption)
        if m and m.group("place").strip().lower() not in text:
            return m.group("place").strip()
    return ""


def third_party_photo(story: Story) -> bool:
    """An outlet's CC terms cover its own photographs: a courtesy rendering, a handout or a wire photo on its page is not ours
    to take. The page's first figure caption and credit are read once and kept on the story."""
    if "page_caption" not in story.extra:
        caption = credit = ""
        figures: list = []
        if story.url:
            try:
                from ..sources.article import fetch_article
                info = fetch_article(story.url) or {}
                caption, credit = info.get("caption", "") or "", info.get("credit", "") or ""
                figures = list(info.get("figures") or [])
            except Exception as exc:                                     # the page is unreachable: judge by what we have
                log.info("could not read the page credit for %s: %s", story.url, exc)
        story.extra["page_caption"], story.extra["page_credit"] = caption, credit
        story.extra["page_figures"] = figures
    # the caption's first 240 characters, the credit line, and the closing credit of a longer caption (render 1137)
    text = f"{story.extra.get('page_caption') or ''} {story.extra.get('page_credit') or ''} {closing_credit(story)}"
    return bool(_THIRD_PARTY_RE.search(text) or _WIRE_TAG_RE.search(text) or institution_credit(story) or newsroom_credit(story))


# Dec 20, render 1089: the Fort Worth Report's "JPMorgan CEO bullish on Fort Worth, Texas with growing presence" led with
# MP Materials' photo of Jamie Dimon touring its magnet plant, "(Courtesy | MP Materials)", not the Report's to share, and the
# story waited two hours for a picture while its page showed, further down, the Report's own photo of him speaking to
# reporters, "(Bob Francis | Fort Worth Report)". When the lead photo cannot be used, a later photo on the same page that the
# outlet's own photographer took, credited by name, and whose caption names the headline's subject is the story's picture.
_PAREN_CREDIT_RE = re.compile(r"\(([^()]{3,80})\)\s*\.?\s*$")
_SUBJECT_FILLER = frozenset("a an the of and or in on at to for with by from new".split())


def caption_names(caption: str, subject: str) -> bool:
    """Every word of the subject ("JPMorgan CEO") opens a word of the caption ("Jamie Dimon, CEO of JPMorganChase")."""
    words = [w for w in re.findall(r"[A-Za-z0-9][\w'’-]*", subject or "") if w.lower() not in _SUBJECT_FILLER]
    return bool(words) and all(re.search(rf"(?<![\w'’-]){re.escape(w)}", caption or "", re.I) for w in words)


# Dec 27, render 1347: the Report's own photo of the parent its 52 Faces profile was about came captioned "... at City Hall.
# (Drew Shaw | Fort Worth Report) Credit: Drew Shaw": the page's credit field repeats the photographer after the caption's own
# credit, and the closing "Credit: Drew Shaw" read as the whole credit hid whose photo it was
_REPEATED_CREDIT_RE = re.compile(r"(\([^()]{3,80}\))\s*\.?\s*(?:photo\s+)?credit:\s*([^()\n]{3,80})$", re.I)


def drop_repeated_credit(caption: str) -> str:
    """'... (Drew Shaw | Fort Worth Report) Credit: Drew Shaw' -> '... (Drew Shaw | Fort Worth Report)'; else unchanged."""
    m = _REPEATED_CREDIT_RE.search(caption or "")
    if m and m.group(2).strip().rstrip(".").lower() in m.group(1).lower():
        return caption[:m.end(1)]
    return caption


def own_later_photo(story: Story, subject: str) -> dict | None:
    """A photo further down the story's page that the outlet's own photographer took, credited by name, whose caption names
    the headline's subject: {"image", "caption", "credit"}, else None (render 1089)."""
    if not subject:
        return None
    lead = re.sub(r"\s+", " ", story.extra.get("page_caption") or "").strip()[:120]
    own = _OWN_NEWSROOMS.get((story.source or "").lower(), (story.source or "",))
    for fig in story.extra.get("page_figures") or []:
        caption = re.sub(r"\s+", " ", str((fig or {}).get("caption") or "")).strip()
        image = str((fig or {}).get("image") or "")
        if not caption or not image or (lead and caption[:120] == lead):
            continue                                       # the lead photo itself
        caption = drop_repeated_credit(caption)
        m = _CLOSING_CREDIT_RE.search(caption) or _PAREN_CREDIT_RE.search(caption)
        credit = m.group(1).strip() if m else ""
        if not credit or not any(o and o.lower() in credit.lower() for o in own):
            continue                                       # not credited to the outlet's own photographer
        if _THIRD_PARTY_RE.search(caption) or _WIRE_TAG_RE.search(caption):
            continue
        rest = _FELLOWSHIP_RE.sub(" ", credit)
        for o in own:
            rest = re.sub(re.escape(o), " ", rest, flags=re.I) if o else rest
        rest = re.sub(r"\b(?:photo|photos|by|for|the|staff|credit|via)\b|[|/,:()\-–—]", " ", rest, flags=re.I)
        if not re.search(r"\b[A-Z][a-z]+\b", rest) or _NEWSROOM_CREDIT_RE.search(rest) or _INSTITUTION_CREDIT_RE.search(rest):
            continue                                       # no photographer named, or another newsroom's or an institution's
        if not caption_names(caption[:m.start()], subject):
            continue                                       # a photo of something else in the story
        return {"image": image, "caption": caption, "credit": credit}
    return None


def lead_photo_unusable(story: Story) -> bool:
    """The page's lead photo is not the outlet's to share (third_party_photo), names no photographer (named_credit), or shows a
    place the story never names (other_place_photo)."""
    return third_party_photo(story) or not named_credit(story) or bool(other_place_photo(story))


# Dec 23, render 1205: with the sheriff's booking photo read as the sheriff's, the Report's "Former Fort Worth councilman Cary
# Moon arrested on second DWI charge" would have taken the page's later photo, "Heritage Homeowners Association President Brian
# Black, second from right, announces ... Legal task force members Kyle Carney, Alicia Ortiz and Cary Moon stand alongside him."
# (a news conference a week before): four people on a DWI arrest card. A story about something that happened takes a picture of
# that happening or none (subject.happened); a later photo on its page is another day's, a stand-in like the building
def profile_subject(story: Story) -> str:
    """Dec 27, render 1347: the Fort Worth Report's "Fort Worth ISD mom advocates for students, public education amid state
    takeover" (a 52 Faces of Community profile) led with a courtesy photo of the parent and had the Report's own photo of her
    further down; the headline names her only by role, so the later photo had no subject to match and the card fell to a
    school bus. A profile whose headline names its person by role ("Fort Worth ISD mom", "this senior", "Army veteran") is
    about the first person its lead names, when the lead photo's caption names that person too; else ""."""
    from .library import _PERSON_PROFILE_RE
    from .subject import describes_person, entities, looks_like_person
    title, summary = story.title or "", story.summary or ""
    named = entities(title, summary)
    if any(looks_like_person(n) and n.lower() in title.lower() for n in named):
        return ""                          # the headline names its person: plan_subject's primary is that person
    if not (any(describes_person(n, title) for n in named) or _PERSON_PROFILE_RE.search(title)):
        return ""
    people = [n for n in entities(summary, "") if looks_like_person(n)]
    if not people:
        return ""
    person = people[0]
    return person if caption_names(story.extra.get("page_caption") or "", person) else ""


def take_later_photo(story: Story, category: str) -> bool:
    """When the lead photo cannot be used, take the page's own later photo of the headline's subject (own_later_photo): the
    story's image, caption and credit become that photo's. True when one was taken."""
    if story.official or not lead_photo_unusable(story):
        return False
    from .subject import happened
    if happened(story.title or "", story.source_kind):
        return False                       # an arrest, a crash, a fire: a picture of it or none (render 1205)
    from .subject import plan_subject
    later = own_later_photo(story, plan_subject(story.title, story.summary or "", category).primary or profile_subject(story))
    if not later:
        return False
    log.info("lead photo cannot be used; the page's own later photo of the subject: %s", later["caption"][:80])
    story.image_url = later["image"]
    story.image_credit = f"Photo: {later['credit']}"
    story.extra["page_caption"], story.extra["page_credit"] = later["caption"], later["credit"]
    story.extra["later_photo"] = True
    return True


# a beat search for a view of a city ("Fort Worth skyline", "Fort Worth downtown street") rather than for anything in the story
_CITY_VIEW_QUERY_RE = re.compile(r"\b(?:skyline|downtown)\b", re.I)


# a food story that names barbecue may take the food desk's default "Texas barbecue plate" search; any other food story may not
_BARBECUE_RE = re.compile(r"\b(?:barbe?cues?|bbq|brisket|smokehouses?|smoked meats?|pitmasters?|burnt ends)\b", re.I)


def plan_image(draft: PostDraft, settings: Settings, state: State, workdir: Path, exclude_photos: set[str] | None = None) -> ImageAsset | None:
    """A real licensed/public photo when possible. In `plain` style a story without a photo returns None (-> link post);
    in `headline` style the branded placeholder card is used instead."""
    story, copy = draft.story, draft.copy
    workdir.mkdir(parents=True, exist_ok=True)
    brand = settings.brand
    label = CATEGORY_LABELS.get(copy.category, "FORT WORTH")
    background: Path | None = None
    credit = "Illustration: " + brand.get("short_name", "FTW TV")
    license_ = "placeholder"
    provider = "placeholder"
    photo_id = None
    source_url = None
    fit = "cover"
    subline = None
    tz = settings.tz

    if story.source_kind == "nws_alert":
        label = "WEATHER ALERT" if story.severity in ("severe", "extreme") else "WEATHER"
        ends = story.extra.get("ends")
        if ends:
            from dateutil import parser as dtparse
            subline = f"{story.extra.get('severity', '')} · until {fmt_time(dtparse.isoparse(ends), tz)}"
        from .subject import radar_fits
        if story.image_url and not settings.offline and radar_fits(story.extra.get("event", "")):   # a freeze shows on no radar:
            background = _download(story.image_url, workdir / "radar", headers={"User-Agent": settings.nws_user_agent})   # its photo
            if background:                                                                     # comes from the weather topics below
                credit, license_, provider, fit = "Radar: NWS Fort Worth (public domain)", "public-domain", "nws", "contain"
    elif story.source_kind == "nws_forecast":
        label = "FORECAST"
        high, short = story.extra.get("high"), story.extra.get("short")
        if high and short:
            subline = f"{high}° · {short}"
    elif story.source_kind in ("event", "event_roundup"):
        label = "THIS WEEKEND" if story.source_kind == "event_roundup" else "EVENTS"
        if story.extra.get("when") or story.extra.get("venue"):
            subline = " · ".join(x for x in (story.extra.get("when"), story.extra.get("venue")) if x)
        if story.image_url and not settings.offline:
            background = _download(story.image_url, workdir / "event")
            if background:
                credit, license_, provider, source_url = story.image_credit or "Image: Ticketmaster", "ticketmaster", "ticketmaster", story.url
    elif story.image_policy == "source_image" and story.image_url and not settings.offline:
        crime_cfg = brand.get("crime", {}) or {}
        if copy.category != "crime" and not story.official:
            take_later_photo(story, copy.category)     # the lead is not ours to share: the page's own later photo (render 1089)
        if copy.category == "crime" and crime_cfg.get("mugshots", "official_releases_only") == "never":
            background = None
        elif not story.official and third_party_photo(story):
            background = None                      # a courtesy rendering or a wire photo on the outlet's page is not covered by its CC terms
            log.info("source photo is not the outlet's own (%s): no picture", (story.extra.get("page_caption") or "")[:80])
        elif not story.official and not named_credit(story):
            background = None                      # the outlet's terms cover its staff's photos, credited by name; no name, no proof
            log.info("source photo has no photographer's credit (%s): no picture", story.title[:60])
        elif not story.official and other_place_photo(story):
            background = None                      # a file photo of a town the story never names (render 959)
            log.info("source photo shows %s, which the story never names: no picture", other_place_photo(story))
        else:
            background = _download(story.image_url, workdir / "source")
        if background:
            credit, license_, provider, source_url = story.image_credit or f"Photo: {story.source}", story.image_license or "official", "source", story.url
            page_credit = photo_credit_line(story)
            if page_credit and not story.official and page_credit.lower() not in credit.lower() and not _THIRD_PARTY_RE.search(page_credit) \
                    and not _WIRE_TAG_RE.search(page_credit):
                credit = f"Photo: {page_credit}" if story.source.lower() in page_credit.lower() else f"Photo: {page_credit} / {story.source}"
            credit = rendering_credit(story, credit)       # render 891: the source's design image is a rendering, not a photo
            lic = str(license_).lower()
            if lic.startswith("cc"):
                tag = lic.upper().replace("CC-", "CC ")
                credit = f"{credit} ({tag})" if tag not in credit else credit
            if lic.startswith("cc") and "nd" in lic.split("-") or lic == "republish-ok":
                fit = "contain"          # NoDerivatives, or a newsroom's own republishing terms: the photo is shown whole, never cropped
            if copy.category == "crime":
                fit = "contain"  # booking photos are portraits: never crop a face, show on a blurred backdrop like TV news does
                text = story.text()
                label = "WANTED" if any(w in text for w in ("wanted", "seeking", "searching for", "looking for", "help identify")) else "ARRESTED" if any(w in text for w in ("arrest", "charged", "custody", "booked", "indicted")) else "CRIME"
                subline = story.source.upper()

    if story.source_kind == "arrest_log":
        label, subline = "ARREST LOG", story.source.upper()
    if story.source_kind == "culture":
        label = CATEGORY_LABELS.get(copy.category, "FORT WORTH")
        copy = copy.model_copy(update={"image_query": story.extra.get("image_query") or copy.image_query})
    if story.source_kind == "wanted":
        label = "WANTED"
        subline = f"{story.extra.get('charge', '')} · {short_agency(story.extra.get('agency', story.source))}"[:70]

    if background is None and copy.category == "traffic":
        cam = cameras.snapshot_for(story, settings, workdir)
        if cam:
            background, credit, license_, provider, label = cam.path, cam.credit, cam.license, cam.provider, "LIVE TRAFFIC"

    subject_label: str | None = None if background is None else "own"
    if background is None:
        # The photo must show what the headline is about (images/subject.py). A named subject gets its own library topic
        # or a provider photo whose file name carries the subject's words; an institution gets the beat that depicts it
        # (buses for a school district); a story with no named subject gets the beats and the city as before; and when
        # nothing verified exists the card goes out with no photo rather than the wrong one.
        from .library import PROVIDER_FIRST, avoid_words_for, pick as pick_library, topics_for
        from .subject import plan_subject
        scope = str(story.extra.get("scope", "local"))
        # the planner reads names from capitals, so it gets the summary as written: story.text() is lowercased (Nov 23: every
        # Title Case headline lost its names and drew a Stockyards beat photo, Justin Timberlake's documentary among them)
        sp = plan_subject(story.title, story.summary or "", copy.category)
        moment_query = ""
        if story.source_kind == "culture" and sp.mode == "search" and str(story.extra.get("photo_words") or ""):
            # Dec 31, render 1482: the calendar's "Happy New Year Fort Worth 🎆" (New Year's Eve, photo words "fireworks|new
            # year ...") was read as a named subject, "New Year Fort Worth": its search found no file that names it, and the
            # library, whose fireworks topic holds three files of fireworks over North Texas, was never asked, so the moment
            # went without a picture all day. A greeting's capitals name no one: the moment is its beat, its own search phrase
            # ("Fort Worth skyline fireworks") names the library topics, and its photo words still hold every file. A place
            # the library knows ("Christmas in the Stockyards") stays the place, held to the same words
            moment_query = str(story.extra.get("image_query") or "")
            sp = type(sp)(primary=None, mode="beat")
        weather_text = " ".join(str(x) for x in (story.title, story.extra.get("short"), story.extra.get("event"))).lower()
        if story.source_kind == "nws_alert":
            # Nov 28, render 327: a Wind Advisory for 46 counties drew a rain photo from "Rains" County in its headline's
            # list: an alert's weather is its event, never its counties
            weather_text = " ".join(str(x) for x in (story.extra.get("event") or story.title.split(":", 1)[0],
                                                     story.extra.get("short"))).lower()
        lib_sky = None
        if story.source_kind in ("nws_forecast", "nws_alert") or copy.category == "weather" and sp.mode == "beat":
            from .subject import names_conditions, period_weather, weather_response, weather_sky, weather_topics
            if story.source_kind not in ("nws_forecast", "nws_alert") and not names_conditions(weather_text):
                weather_text = f"{weather_text} {(story.summary or '').lower()}"   # a headline with no conditions: its lead's (render 1374)
            # Dec 13, render 817: "Partly Sunny then Rain Showers" (87%) is a day of rain, never a cloudless blue sky
            lib_topics = weather_topics(period_weather(weather_text) if story.source_kind == "nws_forecast" else weather_text)
            lib_sky = weather_sky(lib_topics)       # a sunny afternoon is never the overcast 2015 skyline (render 1374)
            if weather_response(story.title):
                lib_topics = []           # Dec 14, render 870: an overflow shelter is not the 2015 skyline: a text card
            sp.mode = "beat"
        elif sp.mode == "entity":
            lib_topics = list(sp.entity_topics)
            from .library import CITY_STAND_INS, story_elsewhere
            if story_elsewhere(story.title, story.summary or "", scope):
                # Dec 19, render 1031: the Texas Tribune's "Lawsuit blaming Texas' abortion ban for San Antonio woman's death can
                # continue, judge rules" (a Bexar County judge) drew the Tarrant County Courthouse through its first word: a
                # named subject's courthouse, city hall, police or skyline from the library is Fort Worth's, and a story set
                # elsewhere never takes it (a Fort Worth venue the story names, Dickies Arena or the Kimbell, it still takes)
                lib_topics = [t for t in lib_topics if t not in CITY_STAND_INS]
        elif sp.mode == "institution":
            lib_topics = list(sp.fallback_topics)
            from .library import FORT_WORTH_ONLY, story_elsewhere
            # (Dec 7, render 629: a headline that names another city is set there, whatever its body mentions in passing)
            if story_elsewhere(story.title, story.summary or "", scope):
                # Dec 3, render 479: KHOU's (HOUSTON) "Supreme Court weighs AR-15 bans. Here's how a Texas group is responding"
                # drew the Tarrant County Courthouse through "court": the library's courthouse, police cars, fire trucks and
                # city hall are Fort Worth's, never a stand-in for another city's or the nation's institution
                lib_topics = [t for t in lib_topics if t not in FORT_WORTH_ONLY]
        elif sp.mode == "search":
            lib_topics = []
        else:
            lib_topics = topics_for(story.text(), copy.category, scope, title=story.title)
            if moment_query:
                own = topics_for(moment_query.lower(), copy.category, scope, title=moment_query)
                lib_topics = own + [t for t in lib_topics if t not in own]
        from .library import WORK_STAND_INS, names_a_work
        if names_a_work(story.title):
            # Dec 20, render 1096: a named film, series or album takes its own picture, its stage or none; the library's theater
            # seats, TV remote or turntable never stand in, whichever mode reached them (Netflix's own topic is the TV remote)
            lib_topics = [t for t in lib_topics if t not in WORK_STAND_INS]
        from .library import court_elsewhere
        if "courthouse" in lib_topics and court_elsewhere(f"{story.title} {story.summary or ''}"):
            # Dec 22, render 1137: a suit filed in California is not Tarrant County's case, whichever mode reached the courthouse
            lib_topics = [t for t in lib_topics if t != "courthouse"]
        from .library import STAGE_TOPICS, drop_stadiums_of_another_sport, drop_stadiums_off_the_field
        lib_topics = drop_stadiums_off_the_field(lib_topics, f"{story.title} {story.summary or ''}")
        from .subject import story_sport as _story_sport
        # Dec 31, render 1494: a basketball preview took TCU's football stadium; the feed names the sport its text may not
        lib_topics = drop_stadiums_of_another_sport(lib_topics, f"{story.title} {story.summary or ''}",
                                                    _story_sport(story.source, story.url), title=story.title)
        from .subject import death_story
        if sp.mode == "beat" and death_story(story.title):
            lib_topics = []          # Dec 15, render 910: a death is the one who died, never the library's stand-in (subject.death_story)
        if copy.category in ("events", "culture") and sp.mode in ("entity", "search"):
            stages = [t for t in topics_for(story.text(), copy.category, scope, title=story.title) if t in STAGE_TOPICS]
            if stages:                                    # the stage is a picture the reader knows; another cast is not this one
                lib_topics = stages[:1] + [t for t in lib_topics if t not in stages]
                sp.mode = "entity"
        log.info("photo subject for %r: %s (%s)", story.title[:60], sp.mode, sp.primary or ", ".join(lib_topics[:3]))
        avoid = avoid_words_for(story.text())
        from .subject import happened as _happened, presents_pictures
        visual_event = _happened(story.title, story.source_kind)   # a play, a crash, a ceremony: a picture of it or none, never the venue
        # "Here are the first photos from NASA's new Roman Space Telescope": one of those photos or none, never the telescope
        # in its clean room a year before (render 637)
        visual_event = visual_event or presents_pictures(story.title, story.source_kind)
        from .subject import obituary_of, obituary_role
        obituary = sp.mode == "search" and obituary_of(story.title, sp.primary)
        if visual_event and obituary:
            visual_event = False      # Dec 27, render 1359: a named person's death of age or illness is the person's portrait
        # Dec 27, render 1361: the portrait of any age is a file that names who the headline says the person was, never the name
        # alone (a young man of the same name for the former congressman); an obituary that says no role keeps the age bar
        portrait_role = obituary_role(story.title, sp.primary) if obituary else ""
        library_first = (sp.mode in ("entity", "institution") or (copy.category not in PROVIDER_FIRST and story.source_kind not in ("event", "event_roundup"))) and not visual_event

        # a culture moment is what its picture shows: Dec 1, render 429, the calendar's "The Stockyards in December is a
        # whole vibe" (Christmas in the Stockyards) drew the Stock Yards arch under June-green trees. A moment with
        # photo words takes a file that names one of them (christmas, wreaths, fireworks ...) or no picture at all.
        moment_words = str(story.extra.get("photo_words") or "") if story.source_kind == "culture" else ""
        from .subject import HOLIDAY_TREE_WORDS, HOLIDAY_WORDS, HOME_LIGHT_WORDS, holiday_season, holiday_tree, home_lights
        home_lit = home_lights(story.title)
        if home_lit:
            # Dec 9, render 702: "Best Fort Worth-area neighborhoods and homes for 2026 Christmas lights" drew a giant lit gift
            # box in a Warsaw square: lights on homes are a house in lights, from the library's Christmas files or none
            moment_words = HOME_LIGHT_WORDS
            lib_topics = [t for t in lib_topics if t == "christmas"]
        if not moment_words and holiday_tree(story.title):
            moment_words = HOLIDAY_TREE_WORDS              # Dec 2, render 471: a tree's arrival is not the plaza in spring
        if not moment_words and sp.mode == "beat" and holiday_season(story.title, copy.category):
            moment_words = HOLIDAY_WORDS                   # Dec 4, render 512: the season's festivities are not a June skyline

        def from_library():
            if not lib_topics:
                return None
            return pick_library(settings.root, lib_topics, used=exclude_photos,
                                recently_used=state.photo_recently_used if state is not None else None,
                                last_seen=state.photo_last_seen if state is not None else None,
                                text=f"{story.title} {story.summary or ''}", title_words=moment_words or None, sky=lib_sky)

        def label_for_library(photo):
            return f"topic:{photo.topic}" if sp.mode in ("entity", "institution") else f"beat:{photo.topic}"

        lib_photo = from_library() if library_first else None
        if lib_photo is None and not settings.offline:
            if sp.mode in ("entity", "search"):
                from datetime import datetime as _dt, timedelta, timezone as _tz
                from .judge import available as judge_available
                from .subject import provider_queries, wants_recent_picture, with_recent_years
                import os as _os
                reviewed = _os.environ.get("FTWTV_PHOTO_REVIEW", "").lower() == "session"   # a person looks at every card before it is posted
                local_city = str(brand.get("city", "Fort Worth")) if str(story.extra.get("scope", "local")) == "local" else ""
                pairs = provider_queries(sp, story.title, copy.category, people_allowed=judge_available(settings) or reviewed, city=local_city)
                if not portrait_role:   # an obituary's portrait of any age needs no search for this year's photos (render 1362)
                    pairs = with_recent_years(pairs, story.published or _dt.now(_tz.utc))
                queries, labels = [q for q, _ in pairs], [lab for _, lab in pairs]
                recent_flags = [False] * len(queries)
                recent_after = ""
                if wants_recent_picture(story.title, copy.category, story.source_kind):
                    # a picture taken in the two weeks around the story comes first (newest-first queries with a date bar);
                    # the same queries without the bar follow, so an old picture of the venue is the fallback, never the first choice
                    stamp = story.published or _dt.now(_tz.utc)
                    recent_after = (stamp - timedelta(days=14)).date().isoformat()
                    fresh = [(q, lab) for q, lab in pairs if str(q[0]).startswith("fresh:")]
                    queries = [q for q, _ in fresh] + queries
                    labels = [lab for _, lab in fresh] + labels
                    recent_flags = [True] * len(fresh) + [False] * len(pairs)
            elif sp.mode == "institution":
                queries, labels = [], []
            else:
                # Nov 25: an Openverse/Flickr result for "Sundance Square Fort Worth" was Bass Hall's angels on a rainy day, for the
                # Sundance Square tree lighting; a beat is looked for on Wikimedia Commons only, where file titles describe the file
                queries, labels = [f"commons:{copy.image_query}"], [f"beat:{copy.image_query}"]
                if not (copy.image_query or "").strip():
                    # Dec 15, render 887: WFAA's "... another North Texas city is working to regulate the shops that sell the
                    # products" had no search phrase (the writer gives a shop or building story none rather than the skyline),
                    # and the beat search ran "commons:" with nothing after it: Commons answered with any file at all, a young
                    # dragonfly in Mannheim. No phrase is no search
                    queries, labels = [], []
                scope = str(story.extra.get("scope", "local"))
                low_text = f"{story.title} {story.summary or ''}".lower()
                from ..writer import DEFAULT_IMAGE_QUERIES
                if copy.category in ("culture", "community", "business", "events", "other", "sports") and \
                        copy.image_query == DEFAULT_IMAGE_QUERIES.get(copy.category):
                    # Nov 25: the culture default ("Fort Worth Stockyards") went on a Disney film review and a weekly film
                    # listings page; a story with no subject of its own gets no landmark standing in for it.
                    # Dec 15, render 910: nor a stadium: the sports default ("football stadium Texas") found an aerial of
                    # Texas Stadium, torn down in 2010, for NBC 5's story on a 17-year-old golfer's death. A team, a venue
                    # or a sport the headline names has its own search (writer.TOPIC_IMAGE_QUERIES) or library topic
                    queries, labels = [], []
                if copy.category == "food" and copy.image_query == DEFAULT_IMAGE_QUERIES.get("food") and \
                        not _BARBECUE_RE.search(low_text):
                    # Dec 21, render 1102: the Fort Worth Report's "Made in Tarrant: Colleyville bakery rises to the occasion
                    # making bread, creating community" (GrainRoot Sourdough Breads and Pastry, whose own photos were courtesy
                    # photos) found "Barbecue from Terry Black's", a brisket tray at another restaurant, through the food
                    # desk's default search: a bakery, a restaurant or a dish takes its own picture or none, and the barbecue
                    # plate stands only for barbecue
                    queries, labels = [], []
                from .library import city_view_misfit
                if copy.category == "politics" and _CITY_VIEW_QUERY_RE.search(copy.image_query or "") and \
                        city_view_misfit(story.title or "", copy.category, ("skyline", "downtown")):
                    # Dec 11, render 768: NBC 5's runoff story ("North Texas voters head back to the polls Saturday ...") had no
                    # library picture once the Dallas skyline was out, and the beat search came next with the writer's default
                    # for politics, "Fort Worth skyline": a government or an election searches for no city view unless its
                    # headline names one (library.city_view_misfit)
                    queries, labels = [], []
                if home_lit:
                    # a house in lights, found by what the file shows (a holiday word and a house word), never downtown
                    from .subject import HOME_LIGHT_AVOID, HOME_LIGHT_FILE_WORDS
                    queries = [("commons:christmas lights house", HOME_LIGHT_AVOID, (HOME_LIGHT_FILE_WORDS,))]
                    labels = ["beat:christmas lights house"]
                from ..writer import EV_CHARGING_QUERY
                if copy.image_query == EV_CHARGING_QUERY:
                    # Dec 12, render 799: a story about electric-vehicle chargers takes a charger, found by what the file
                    # says it shows, or no picture (the skyline was the library's stand-in)
                    queries = [requiring(q, EV_CHARGER_FILE_WORDS) for q in queries]
                if story.source_kind in ("nws_forecast", "nws_alert") or copy.category == "weather":
                    # Nov 25: the NWS "sunny, high near 54" went out with a summer skyline; a weather picture comes from the
                    # library's weather topics, checked for the season, or the post is a text card (never a web search)
                    queries, labels = [], []
                from ..writer import police_beat_misfit
                if police_beat_misfit(copy.image_query or "", copy.category or "other"):
                    # Dec 3, render 478: a community story about an officer's mentorship program drafted with "police car
                    # lights" (blue lights over marchers on a night street): the police beat is for crimes, crashes and breaking news
                    queries, labels = [], []
                if copy.category in ("crime", "breaking"):
                    # Dec 1, renders 433 and 434: the crime beat's web search "police car lights night" found two model cars in
                    # a display case, then "Police_car_lights.jpg", a crowd of strangers marching at night, for CBS's Dallas gas
                    # station attack. A crime's picture is of the crime, the library's police beat (checked for the agency), or
                    # a text card: never a web file of people or toys standing in.
                    queries, labels = [], []
                if (scope in ("texas", "national") and "fort worth" in (copy.image_query or "").lower()
                        and "fort worth" not in low_text and "tarrant" not in low_text):
                    # Nov 25: The Hollywood Reporter's Avengers/Dune box office story was drafted with the downtown Fort Worth
                    # skyline (the business beat's default query); a story that never names Fort Worth gets no Fort Worth picture
                    queries, labels = [], []
                from .library import OTHER_CITIES, TARRANT_TOWNS, headline_elsewhere, phrase_in
                q_low = (copy.image_query or "").lower()
                if headline_elsewhere(story.title) and _CITY_VIEW_QUERY_RE.search(q_low) and \
                        not any(phrase_in(c, q_low) for c in OTHER_CITIES + TARRANT_TOWNS):
                    # Dec 17, render 952: WFAA's "Grapevine education program sues city over zoning restrictions ..." had the
                    # writer's "Fort Worth downtown" (its summary's "downtown location" is downtown Grapevine) once the library's
                    # downtown Fort Worth was out: a headline set in another city takes no skyline or downtown but its own
                    # ("Arlington Texas downtown" stays with city_view_misfit), never Fort Worth's and never a downtown of
                    # nowhere in particular ("Christmas lights downtown", which the home check fills with Fort Worth's)
                    queries, labels = [], []
                venue = story.extra.get("venue")
                if story.source_kind in ("event", "event_roundup") and venue:
                    # generic genre photo first; a venue photo only when the file is clearly of the building, never another artist's show
                    from .providers import PERFORMANCE_WORDS
                    from .subject import venue_interior_avoid
                    venue_avoid = PERFORMANCE_WORDS + venue_interior_avoid(story.title)   # never its locker room (render 581)
                    venue_words = tuple(w for w in venue.lower().split() if len(w) > 2)
                    queries = [(f"category:{venue}", venue_avoid), copy.image_query,
                               (f"{venue} exterior", venue_avoid, venue_words), (f"{venue} building", venue_avoid, venue_words)]
                    labels = [f"entity:{venue.lower()}", f"beat:{copy.image_query}", f"entity:{venue.lower()}", f"entity:{venue.lower()}"]
                if death_story(story.title):
                    # Dec 15, render 910: NBC 5's "Golf community mourns sudden loss of gifted teen" named no one, and the
                    # sports beat found an aerial of Texas Stadium: a death is the one who died or no picture at all
                    queries, labels = [], []
            from .judge import photo_fits
            if sp.mode not in ("entity", "search"):
                recent_after, recent_flags = "", [False] * len(queries)
            from datetime import datetime as _dt2, timezone as _tz2
            from .subject import photo_age_bar, sports_photo_bar, story_sport
            # the city skyline stands in only for a story about the city: Nov 25, render 257, CBS Sports' national halftime-shows
            # list found no AT&T Stadium file and fell back to a 2007 downtown Fort Worth skyline (an Arlington story would too)
            home_words = (str(settings.brand.get("city", "Fort Worth")).lower(), "tarrant")
            skyline_ok = sp.mode == "beat" and any(w in f"{story.title} {story.summary or ''}".lower() for w in home_words)
            from .library import _ANIMAL_SUBJECT_RE, _DINING_SUBJECT_RE, _FACILITY_SUBJECT_RE, _THING_SUBJECT_RE, part_of_town
            if _FACILITY_SUBJECT_RE.search(story.title or ""):
                skyline_ok = False                    # Nov 30: a pets roundup or a library award is never the skyline
            if _THING_SUBJECT_RE.search(story.title or ""):
                skyline_ok = False                    # Dec 12, render 799: nor are electric-vehicle chargers (or robots)
            if _ANIMAL_SUBJECT_RE.search(story.title or ""):
                skyline_ok = False                    # Dec 16, render 949: nor the Nature Center's bison
            if _DINING_SUBJECT_RE.search(story.title or ""):
                skyline_ok = False                    # Dec 18, render 999: nor a restaurant or a meal out
            if part_of_town(story.title):
                skyline_ok = False                    # Dec 13, render 839: nor a 9-acre site in far north Fort Worth
            stamp_all = story.published or _dt2.now(_tz2.utc)
            if immigration_enforcement(f"{story.title} {(story.summary or '')[:300]}"):
                # Dec 1, render 431: KVUE's "Dallas County Sheriff signs controversial agreement with ICE" drew a Flickr photo
                # of deputies at a traffic stop beside a man and a towed car: next to "ICE", a picture of people or a stop says
                # something about those people. An immigration story takes a library building or goes out as a text card.
                queries, labels, recent_flags = [], [], []
            from .subject import missing_person
            if missing_person(story.title or ""):
                # Dec 12, render 799: NBC 5's "Amber Alert issued for missing teen from Pilot Point" searched the town the teen
                # was last seen in and drew a Catholic church there. A missing person's picture is the one the police send
                # with the alert (an official source brings it); a search finds the town, a building, or a stranger with
                # the same name, so there is none, not even a fresh one, and the post goes out as a text card
                queries, labels, recent_flags = [], [], []
            if moment_words:
                queries = [requiring(q, moment_words) for q in queries]
                skyline_ok = False                    # the skyline is not the Stockyards at Christmas
            for query, lab, recent in zip(queries, labels, recent_flags):
                if visual_event and not recent:
                    continue                                  # only a picture taken at the event will do
                # a 2012 team photo is not the 2026 team; but an obituary's portrait is the person at any age (Dec 27, render 1360:
                # Martin Frost left Congress in 2005, and the three-year bar on a person refused every picture of him), from a file
                # that names who the person was (render 1361)
                any_age = bool(portrait_role)
                if any_age:
                    query = requiring(query, portrait_role)
                bar = max(recent_after if recent else "", "" if any_age else photo_age_bar(lab, stamp_all))
                if (copy.category or story.category) == "sports":
                    bar = max(bar, sports_photo_bar(lab, "sports", stamp_all))   # a school in a sports story is its team
                place_check = place_words(lab, stamp_all, avoid)
                # Dec 4, render 507: a local story's stand-in picture is taken here when the file says where it was taken
                # (Natchitoches, Louisiana's riverbank lights were drafted for CultureMap's guide to Fort Worth's lights)
                stand_in = lab.startswith("beat:")
                home = FORT_WORTH if stand_in and str(story.extra.get("scope", "local")) == "local" else None
                # Dec 8, render 658: a Waymo test car in Munich (German plates) for Waymo's Dallas service area
                at_home = abroad_matters(lab, str(story.extra.get("scope", "local")))
                # Dec 15, render 895: Lockheed Martin's Colorado campus for its office lease in Fort Worth
                home_story = str(story.extra.get("scope", "local")) in HOME_SCOPES
                cand = find_photo([query], settings, state, exclude=exclude_photos, avoid_words=place_check, fallback=skyline_ok,
                                  story_text=f"{story.title} {story.summary or ''} {story_sport(story.source, story.url)}",
                                  taken_after=bar, headline=story.title or "", stand_in=stand_in, home=home, at_home=at_home,
                                  home_story=home_story, any_age=any_age)
                if not cand:
                    continue
                background = _download(cand.url, workdir / "photo")
                if background and sp.mode in ("entity", "search"):
                    verdict = photo_fits(settings, headline=copy.headline or story.title, summary=story.summary or "",
                                         title=cand.title or cand.source_url.rsplit("/", 1)[-1].replace("_", " "), alt=cand.alt or "",
                                         credit=cand.credit, path=str(background))
                    if verdict is False:
                        log.info("photo judged off-subject for %r: %s", story.title[:50], cand.source_url)
                        if exclude_photos is not None:
                            exclude_photos.add(cand.id)
                        background = None
                        continue
                if background:
                    credit, license_, provider, photo_id, source_url = cand.credit, cand.license, cand.provider, cand.id, cand.source_url
                    subject_label = lab
                    if exclude_photos is not None:
                        exclude_photos.update({cand.id, cand.family})
                    if cand.download_hook and settings.unsplash_access_key:  # Unsplash API guideline: register the download
                        try:
                            from .. import http as _http
                            _http.get(cand.download_hook, headers={"Authorization": f"Client-ID {settings.unsplash_access_key}"}, timeout=10)
                        except Exception:
                            pass
                    break
        if background is None and lib_photo is None and not visual_event:
            lib_photo = from_library()
        if background is None and lib_photo is not None:
            background = lib_photo.path
            credit, license_, provider, photo_id, source_url = lib_photo.credit, lib_photo.license, "library", lib_photo.id, lib_photo.source_url
            subject_label = label_for_library(lib_photo)
            if exclude_photos is not None:
                exclude_photos.add(lib_photo.id)
        if background is None:
            log.info("no %s of %r: the card goes out without one", "picture of the event itself" if visual_event else "verified photo",
                     sp.primary or story.title[:60])

    card_cfg = brand.get("card", {}) or {}
    style = card_cfg.get("style", "tweet")
    if style == "tweet":
        logo = settings.root / str(card_cfg.get("logo") or brand.get("logo") or "assets/logo.png")
        own_photo = provider in ("placeholder", "source", "nws", "ticketmaster")
        show_credit = bool(card_cfg.get("photo_credit_on_card", False)) and not own_photo
        headline = copy.headline or story.title
        out = render_tweet_card(name=brand.get("page_name", ""), handle=brand.get("instagram_handle") or brand.get("handle") or "",
                                headline=headline, photo=background, logo=logo, out_path=workdir / "post.jpg", fonts_dir=settings.fonts_dir,
                                verified=bool(card_cfg.get("verified_badge", False)), credit=credit if show_credit else None)
        with Image.open(out) as im:
            w, h = im.size
        return ImageAsset(path=out, credit=credit if provider != "placeholder" else f"Card: {brand.get('short_name', 'FTW TV')}",
                          license=license_ if provider != "placeholder" else "card", provider=provider if provider != "placeholder" else "card",
                          source_url=source_url, photo_id=photo_id, width=w, height=h, subject=subject_label)
    if style == "quoted" and story.source_kind not in ("culture",):
        author, handle, text, when, bold = quote_fields(story, settings)
        out = render_quote_card(author=author, handle=handle, when=when, text=text, photo=background, out_path=workdir / "quote.jpg",
                                brand=brand, fonts_dir=settings.fonts_dir, bold_first_line=bold,
                                watermark=(brand.get("instagram_handle") or brand.get("handle")) if card_cfg.get("watermark_handle", True) else None,
                                footer=quote_footer(story, credit if provider != "placeholder" else None))
        with Image.open(out) as im:
            w, h = im.size
        return ImageAsset(path=out, credit=credit if provider != "placeholder" else f"Card: {brand.get('short_name', 'FTW TV')}",
                          license=license_ if provider != "placeholder" else "card", provider=provider if provider != "placeholder" else "quote",
                          source_url=source_url, photo_id=photo_id, width=w, height=h, subject=subject_label)
    if style in ("plain", "quoted"):
        if background is None:
            if not card_cfg.get("placeholder_when_no_photo", False):
                return None
        else:
            handle = brand.get("instagram_handle") or brand.get("handle")
            out = render_plain(background, workdir / "photo.jpg", brand=brand, fonts_dir=settings.fonts_dir,
                               watermark=handle if card_cfg.get("watermark_handle", True) else None,
                               max_side=int(card_cfg.get("max_side", 1440)))
            from PIL import Image as _Image
            with _Image.open(out) as im:
                width, height = im.size
            return ImageAsset(path=out, credit=credit, license=license_, provider=provider, source_url=source_url, photo_id=photo_id,
                              width=width, height=height, subject=subject_label)

    mood = {"nws_forecast": "sunrise", "nws_alert": "storm", "event": "dusk", "event_roundup": "dusk"}.get(story.source_kind) or \
        {"food": "day", "business": "day", "community": "day", "weather": "day", "culture": "sunrise", "sports": "dusk"}.get(copy.category, "night")
    out = render_card(
        background=background, headline=copy.headline or story.title, category_label=label, brand=brand,
        out_path=workdir / "card.jpg", fonts_dir=settings.fonts_dir,
        source_line=f"Source: {story.source}", photo_credit=credit if provider != "placeholder" else None,
        subline=subline, fit=fit, logo_path=settings.assets_dir / "logo.png", mood=mood,
    )
    return ImageAsset(path=out, credit=credit, license=license_, provider=provider, source_url=source_url, photo_id=photo_id,
                      width=brand.get("card", {}).get("size", [1080, 1350])[0], height=brand.get("card", {}).get("size", [1080, 1350])[1],
                      subject=subject_label)
