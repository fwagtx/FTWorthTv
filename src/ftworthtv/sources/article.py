"""Fetch an official release/article page and pull out what the feed did not give us: the photo, a summary, the date.

Used for government sources (police releases, city news) whose photos we are allowed to post. Reads Open Graph /
Twitter meta tags first, then the first real image inside the article body.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
import re
from html import unescape as _unescape
from urllib.parse import urljoin

from dateutil import parser as dtparse

from .. import http
from ..models import Story
from ..textutil import strip_html, truncate

log = logging.getLogger(__name__)

_META_RE = re.compile(r"<meta\s+[^>]*>", re.I)
US_ZONES = {"EST": -5 * 3600, "EDT": -4 * 3600, "CST": -6 * 3600, "CDT": -5 * 3600, "MST": -7 * 3600, "MDT": -6 * 3600,
            "PST": -8 * 3600, "PDT": -7 * 3600}
_ATTR_RE = re.compile(r'([a-zA-Z:_-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
_IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"'][^>]*>", re.I)
# Dec 7, render 635: "<p[^>]*>" also opened on an SVG icon's <path ...> (and <picture>, <param>, <pre>), so The Verge's
# lead ran from the byline's icon through the share buttons and the author card to the first real </p>: "Stevie Bonifield
# Dec 7, 2026, 11:46 PM UTC Link Share Gift Stevie Bonifield is a news writer covering all things consumer tech. Stevie
# started out at Laptop Mag ..." (Nov 27, render 316: the Yooka-Laylee draft's caption carried the weekend editor's bio)
_P_RE = re.compile(r"<p(?:\s[^>]*)?>(.*?)</p>", re.I | re.S)
_SKIP_IMG = ("logo", "icon", "sprite", "badge", "seal", ".svg", "pixel", "spacer", "avatar", "facebook", "twitter", "instagram", "youtube")
_FIGCAPTION_RE = re.compile(r"<figcaption[^>]*>(.*?)</figcaption>", re.I | re.S)
_NOT_STORY_RE = re.compile(r"<(figure|figcaption|aside|style|script|noscript)[^>]*>.*?</\1>", re.I | re.S)   # a photo caption or a sidebar is not a paragraph of the story
# a site's own notices are not the story: Nov 25, the City of Fort Worth's "Work session ..." page closed with its newsletter
# sign-up, its accessibility notice and the sign-up box's CSS, and the template caption ended "Accommodations are available
# for residents who have accessibility requirements."
# Dec 28, render 1383: the City of Arlington's release pages open their story block with the newsletter sign-up, "Stay informed
# with this twice-weekly e-newsletter sent right to your inbox.", and it led the page's text ahead of the release's own lead
_SITE_NOTICE_RE = re.compile(r"\b(?:get articles like this|subscribe to city news|accommodations are available|accessibility (?:requirements|"
                             r"accommodations)|request accommodations|solicitud de acomodaci|get email updates|get connected\. stay informed|"
                             r"mailing/physical address|stay informed with (?:this|our)\b[^.]{0,60}?\bnewsletter|"
                             r"(?:e-?)?newsletter sent (?:right |straight |directly )?to your inbox)|\{[^{}]*:[^{}]*;", re.I)
_CAPTION_BLOCK_RE = re.compile(r"<(div|span|p)\b[^>]*class=\"[^\"]*(?:caption|credit|photo-info|image-info)[^\"]*\"[^>]*>.*?</\1>", re.I | re.S)
# Dec 29, render 1415: FOX 4's "Feds indict 21 in $300M+ North Texas bank fraud, Spectra Bank bribery case" set a 2019 file
# photo halfway down the story as '<div class="full-width-image"><img ...> <div class="info"><p><span>The Justice Department
# building on a foggy morning on December 9, 2019 in Washington, DC.</span></p></div></div>', and the post's second sentence
# was that photo's caption: no rule read a block named "info". An "info" block that comes straight after a picture is the
# picture's caption
_IMAGE_INFO_RE = re.compile(r"(<img\b[^>]*>)\s*(?:<!--.*?-->\s*)*<div\b[^>]*\bclass=\"(?:[^\"]*\s)?info(?:\s[^\"]*)?\"[^>]*>.*?</div>",
                            re.I | re.S)
_BYLINE_TAIL_RE = re.compile(r"([A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+){1,3}) (?:for|/|\|) ((?:The )?[A-Z][\w&.'’ -]{3,40}?)\s*\.?\)?$")   # "Michael Cavazos for The Texas Tribune", "(Cristian ArguetaSoto | Fort Worth Report)"
# Dec 18, render 985: the Texas Tribune's "Drawn out of his seat, Fort Worth's Marc Veasey leaves Congress calling for fair maps
# in all 50 states" closed its caption "... midterm convention in Dallas. Camilo Diaz Jr. for The Texas Tribune": the two-word
# rule took "Diaz Jr." for the name, and the post credited "Diaz Jr. for The Texas Tribune". A suffix (Jr., Sr., II, III, IV)
# is part of the name before it, never a name of its own
_NAME_SUFFIX = r"(?:,? (?:Jr|Sr)\.?|,? (?:II|III|IV))"
_BYLINE_TAIL2_RE = re.compile(r"([A-Z][\w.'’-]+ [A-Z][\w.'’-]+" + _NAME_SUFFIX + r"?) (?:for|/|\|) ((?:The )?[A-Z][\w&.'’ -]{3,40}?)\s*\.?\)?$")
# a byline in parentheses is the whole name: "(Mary Abby Goss | Fort Worth Report)" lost "Mary" to the two-word rule (Nov 23)
# Dec 13, render 838: the Report's "'We gotta come take care of Momma': Fort Worth Catholics honor Our Lady of Guadalupe" led
# with a clip credited "(Elvis Martinez-Cartagena, Marissa Greene | Fort Worth Report)"; the parenthesis rule took one name
# only, the two-word rule then took the last name alone, and the post credited "Marissa Greene" only. Every name in a
# parenthesized credit list is the credit ("A, B | Outlet", "A and B for Outlet", "A & B / Outlet").
_BYLINE_NAME = r"[A-Z][\w.'’-]+(?: [A-Z][\w.'’-]+){1,3}"
# Dec 22, render 1162: the Fort Worth Report's "Fort Worth Texas House election set for Feb. 2 after Democratic winner ruled
# ineligible" led with Maria Crane's photo of voting signs, "(Maria Crane | Fort Worth Report/CatchLight Local/Report for
# America)": the "/" after the outlet ended the parenthesis rule's match, and the credit was read from the next caption on the
# page ("(Cecilia Lenzen | Fort Worth Report)", the reporter's own photo of a candidate). An outlet's credit may carry its
# fellowships after a "/", and a lead caption that closes on a "(Name | Outlet ...)" credit is never credited from another
_BYLINE_PAREN_RE = re.compile(r"\(\s*" + _BYLINE_NAME + r"(?:(?:,(?: and)?| and| &) " + _BYLINE_NAME + r")*"
                              r" (?:for|/|\|) (?:The )?[A-Z][\w&.'’ -]{3,40}?(?:\s*/\s*[A-Z][\w&.'’ -]{2,40}?)*\s*\)\s*\.?$")
_PAREN_CREDIT_RE = re.compile(r"\(([^()]{3,60}\|[^()]{2,90})\)\s*\.?$")
# Dec 18, render 986: the Texas Tribune's "Dan Patrick pushed to take power away from Texas universities. His efforts may
# endure." (co-published with the Houston Chronicle and ProPublica) captioned its lead collage "Emily Scherer for The Texas
# Tribune and ProPublica. Source images: The Texas Tribune and documents obtained by the Houston Chronicle.", and the credit
# line took the source list ("The Texas Tribune and documents obtained by the Houston Chro") for the credit. "Source images:"
# lists what a collage was made from, never who made it; a caption that opens on a byline sentence names its maker
# Dec 20, render 1089: the Fort Worth Report's "JPMorgan CEO bullish on Fort Worth, Texas with growing presence" captioned its lead
# "... (Courtesy | MP Materials)": the "|" after "Courtesy" ended the credit before it began, the lead's caption gave none, and the
# credit line was read from the next caption on the page ("Bob Francis | Fort Worth Report"), another photo's photographer.
# "Courtesy | X" is X's photo
_CREDIT_RE = re.compile(r"(?<!source )(?:(?:photo|image|picture)s?\s*(?:by|:|credit:?)|courtesy(?: of)?(?:\s*\|)?|credit:)\s*([^()|<\n/]{3,60})",
                        re.I)
_BYLINE_OPENING_RE = re.compile(r"^\s*(" + _BYLINE_NAME + r"(?:(?:,(?: and)?| and| &) " + _BYLINE_NAME + r")*"
                                r" (?:for|/|\|) (?:The )?[A-Z][\w&.'’ -]{3,60}?)\s*\.(?=\s|$)")


_REPEAT_RE = re.compile(r"^((?:\S+\s+){1,3}?\S+)\s+\1(?=\s|$)")

# Dec 4, render 512: the Fort Worth Report's holiday roundup sets each item's heading as a bold paragraph of its own
# ('<p><a href=...><strong>Have a yee-haw holiday at the Fort Worth Stockyards</strong></a></p>'); joined to the next paragraph it
# ran into the item's first sentence ("... at the Fort Worth Stockyards Head to the Stockyards' 25th annual Christmas celebration
# ..."), and the caption carried the run-on. A bold line with no full stop of its own is a heading, and a "Related:" line is the
# site's, not the story's: both go. A bold update keeps its words, and every line that ends without a full stop (an event's
# "What:" line, a release's "Where:" line) gets one, so it never runs into the next.
_BOLD_LINE_RE = re.compile(r"^\s*(?:<a\b[^>]*>\s*)?<(strong|b)\b[^>]*>(?:(?!</?(?:strong|b)\b).)*</\1>\s*(?:</a>\s*)?$", re.I | re.S)
_NOTICE_LINE_RE = re.compile(r"^(?:update[ds]?|editor'?s note|correction|breaking)\b", re.I)
_CHROME_LINE_RE = re.compile(r"^(?:related(?: stories| story| coverage)?|read more|see also|also read|recommended)\s*:", re.I)
_ZERO_WIDTH_RE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")
_SENTENCE_END_RE = re.compile(r"[.!?…\"'”’)\]:;,]$")
# a page's dateline or byline on a line of its own ("December 3, 2026 / 10:33 PM CST / CBS Texas", "By Paul L. Underwood")
_DATELINE_LINE_RE = re.compile(r"^(?:(?:updated|published|posted)(?: on)?:?\s*)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? "
                               r"\d{1,2},? \d{4}(?:\s*(?:/|,|at|-|·)\s*\d{1,2}:\d{2}\s*[ap]\.?m\.?(?:\s*[A-Z]{2,4})?)?"
                               r"(?:\s*/\s*[\w .&'’-]{2,40})?\.?$", re.I)
_BYLINE_LINE_RE = re.compile(r"^By\s+[A-Z][\w.'’-]*(?:\s+[A-Z][\w.'’-]*){0,4}"
                             r"(?:\s*(?:,|and|&)\s*[A-Z][\w.'’-]*(?:\s+[A-Z][\w.'’-]*){0,4})*\.?$")


def story_paragraph(raw: str) -> str:
    """One <p>'s text as a sentence of the story: '' for a heading or the site's own line, a full stop for a line without one."""
    text = _ZERO_WIDTH_RE.sub("", strip_html(raw)).strip()   # The Verge closes its dek with a zero-width no-break space
    if _DATELINE_LINE_RE.match(text) or _BYLINE_LINE_RE.match(text):
        return ""
    if not text or _SENTENCE_END_RE.search(text):
        return text
    if _CHROME_LINE_RE.match(text) or (_BOLD_LINE_RE.match(raw) and not _NOTICE_LINE_RE.match(text)):
        return ""
    return text + "." if re.search(r"\w$", text) else text


def _once(name: str) -> str:
    """'Bob Daemmrich Bob Daemmrich for The Texas Tribune' -> 'Bob Daemmrich for The Texas Tribune' (a hidden label and the
    visible credit both carry the name on some pages)."""
    return _REPEAT_RE.sub(r"\1", name.strip())


# Dec 23, render 1205: the Fort Worth Report's "Former Fort Worth councilman Cary Moon arrested on second DWI charge" led with
# the sheriff's booking photo, captioned "Cary Moon, in Tarrant County Sheriff's booking photo, Dec. 12, 2026 (Tarrant County
# Sheriff's Office)". No credit rule read an office's name in parentheses, so the credit was read from the next caption on the
# page ("(Matthew Sgroi | Fort Worth Report)", the Report's photo of a news conference a week earlier) and the card went out as
# the Report's own photo under its licence. A lead caption that closes on a parenthesis has said who made its photo: the
# parenthesis is the credit when it names a maker (an office, an agency, a courtesy), and the credit is unknown when it does
# not ("(File photo)"). Another photo's credit never is
_PAREN_TAIL_RE = re.compile(r"\(([^()]{2,90})\)\s*\.?\s*$")
_PAREN_NOTE_RE = re.compile(r"^(?:file(?:\s+(?:photo|image|art))?|photo illustration|illustration|graphic|rendering|screenshot|"
                            r"screen ?grab|video still|left|right|cent(?:er|re)|top|bottom|middle|above|below|inset|pictured|"
                            r"front|back|from left|from right|left to right|l-r|\d{4})$", re.I)
_PAREN_MAKER_RE = re.compile(r"[|/]|\b(?i:for|by|courtesy|handout|provided|credit)\b|\b(?:Office|Department|Police|Sheriff|"
                             r"County|City|ISD|District|University|College|Hospital|Agency|Bureau|Commission|Authority|Inc|LLC|"
                             r"Corp|Company|Foundation|Museum|Zoo)\b")


def photo_credit(html: str, meta: dict[str, str]) -> str:
    """Who took the page's lead photo, from the first figure caption ("Photo by Jane Doe / Fort Worth Report"), the
    image alt text, or a "(Courtesy ...)" tail. Empty when the page does not say."""
    for i, cap in enumerate(_FIGCAPTION_RE.findall(html)[:3]):
        text = strip_html(cap).strip()
        m = _CREDIT_RE.search(text)
        if m:
            return _once(m.group(1).strip(" .,-")[:80])
        tail = _BYLINE_PAREN_RE.search(text) or _BYLINE_TAIL2_RE.search(text) or _BYLINE_TAIL_RE.search(text)
        if tail:                                                   # no "Photo by": the byline at the caption's end is the credit
            return _once(tail.group(0).strip(" .,-()")[:80])     # (two-word names first: "... in Lago Vista Sergio Flores for
                                                                   #  The Texas Tribune" is Sergio Flores, Nov 23)
        opening = _BYLINE_OPENING_RE.search(text)
        if opening:                                                # a collage's caption opens on its maker (render 986)
            return _once(opening.group(1).strip(" .,-")[:80])
        paren = _PAREN_CREDIT_RE.search(text)
        if paren:                                                  # the lead's own "(... | ...)" credit, however it is written:
            return _once(paren.group(1).strip(" .,-")[:120])     # never another photo's (render 1162)
        if 0 < len(text) <= 60 and ("/" in text or " by " in text.lower()):
            return _once(text.strip(" .,-"))
        closing = _PAREN_TAIL_RE.search(text) if i == 0 else None
        if closing:                                                # the lead's own word on who made it (render 1205)
            inner = closing.group(1).strip(" .,-")
            return _once(inner[:120]) if _PAREN_MAKER_RE.search(inner) and not _PAREN_NOTE_RE.match(inner) else ""
    alt = meta.get("og:image:alt") or meta.get("twitter:image:alt") or ""
    m = _CREDIT_RE.search(strip_html(alt))
    return _once(m.group(1).strip(" .,-")[:80]) if m else ""


# Dec 20, render 1089: the same story led with MP Materials' photo of Jamie Dimon touring its magnet plant and, further down,
# showed the Report's own photo of him speaking to reporters, "(Bob Francis | Fort Worth Report)". Only the lead was read, and
# the story waited for a picture its page already had. Every captioned photo on the page is listed, in page order.
_FIGURE_RE = re.compile(r"<figure\b[^>]*>(.*?)</figure>", re.I | re.S)
_ORIG_FILE_RE = re.compile(r"\bdata-orig-file=[\"']([^\"']+)[\"']", re.I)


def page_figures(html: str, base_url: str = "") -> list[dict[str, str]]:
    """The page's captioned photos in page order: [{"image": url, "caption": text}]. A figure with no caption or no picture
    (a donation banner, a newsletter box) is left out; a WordPress figure's full-size file is taken over its thumbnail."""
    out: list[dict[str, str]] = []
    for block in _FIGURE_RE.findall(html or ""):
        cap = _FIGCAPTION_RE.search(block)
        caption = strip_html(cap.group(1)).strip() if cap else ""
        orig = _ORIG_FILE_RE.search(block)
        srcs = [s for s in _IMG_RE.findall(block) if not s.lower().startswith("data:")]
        src = orig.group(1) if orig else (srcs[0] if srcs else "")
        if caption and src:
            out.append({"image": urljoin(base_url, _unescape(src)), "caption": caption[:1200]})   # a long caption keeps its closing credit
    return out


def parse_article(html: str, base_url: str) -> dict:
    meta: dict[str, str] = {}
    for tag in _META_RE.findall(html):
        attrs = {k.lower(): (v1 if v1 is not None else v2) for k, v1, v2 in _ATTR_RE.findall(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key and attrs.get("content"):
            meta.setdefault(key, attrs["content"])
    image = meta.get("og:image") or meta.get("twitter:image") or meta.get("twitter:image:src")
    body = html
    # news pages carry several <article> blocks (teasers, "trending", the story itself): take the one that contains the
    # page's own description, else the longest; never the first one found
    blocks = [m.group(1) for m in re.finditer(r"<article[^>]*>(.*?)</article>", html, re.I | re.S)]
    if not blocks:
        m = re.search(r"<main[^>]*>(.*?)</main>", html, re.I | re.S)
        blocks = [m.group(1)] if m else []
    if blocks:
        desc = strip_html(meta.get("og:description") or meta.get("description") or "")[:60].lower()
        with_desc = [b for b in blocks if desc and desc in strip_html(b).lower()]
        if with_desc:
            body = max(with_desc, key=lambda b: len(strip_html(b)))
        else:                                      # no block carries the description: the block that shares the page's title, never just the longest
            title_words = _words(strip_html(meta.get("og:title") or ""))
            ranked = sorted(blocks, key=lambda b: (len(title_words & _words(strip_html(b)[:1500])), len(strip_html(b))), reverse=True)
            body = ranked[0] if title_words and len(title_words & _words(strip_html(ranked[0])[:1500])) >= 2 else max(blocks, key=lambda b: len(strip_html(b)))
    if not image:
        for src in _IMG_RE.findall(body):
            low = src.lower()
            if any(s in low for s in _SKIP_IMG) or low.startswith("data:"):
                continue
            image = src
            break
    if image:
        image = urljoin(base_url, image)
    paragraphs = [story_paragraph(p) for p in _P_RE.findall(_CAPTION_BLOCK_RE.sub(" ", _NOT_STORY_RE.sub(" ", _IMAGE_INFO_RE.sub(r"\1", body))))]
    paragraphs = [p for p in paragraphs if len(p) > 40 and not _SITE_NOTICE_RE.search(p)]
    paragraphs = list(dict.fromkeys(paragraphs))   # a dek set twice (one for phones, one for desktops) is said once
    published = None
    # Dec 22, render 1139: WFAA's pages carry "og:article:published_time" (and the JSON-LD "datePublished" as "8:14 PM CST
    # December 20, 2026", whose zone dateutil does not know without being told)
    for key in ("article:published_time", "og:article:published_time", "og:updated_time", "date", "dc.date", "pubdate"):
        if meta.get(key):
            try:
                published = dtparse.parse(meta[key], tzinfos=US_ZONES)
                break
            except (ValueError, OverflowError):
                continue
    if published is None:
        # Nov 28: NBC 5's pages carry no article:published_time meta, only the JSON-LD "datePublished"
        m = re.search(r'"datePublished"\s*:\s*"([^"]{8,40})"', html)
        if m:
            try:
                published = dtparse.parse(m.group(1), tzinfos=US_ZONES)
            except (ValueError, OverflowError):
                published = None
    # Dec 22, render 1143: the page's own record of its last edit, to tell a feed's re-send from an update (unedited_resend)
    modified = None
    for key in ("article:modified_time", "og:article:modified_time", "og:updated_time"):
        if meta.get(key):
            try:
                modified = dtparse.parse(meta[key], tzinfos=US_ZONES)
                break
            except (ValueError, OverflowError):
                continue
    if modified is None:
        m = re.search(r'"dateModified"\s*:\s*"([^"]{8,40})"', html)
        if m:
            try:
                modified = dtparse.parse(m.group(1), tzinfos=US_ZONES)
            except (ValueError, OverflowError):
                modified = None
    return {
        "title": strip_html(meta.get("og:title") or ""),
        "description": strip_html(meta.get("og:description") or meta.get("description") or ""),
        "summary": truncate(" ".join(paragraphs), 900),
        "text": " ".join(paragraphs)[:12000],         # the whole story, for finding where a feed's excerpt sits (render 1383)
        "image": image,
        "credit": photo_credit(html, meta),
        "caption": next((strip_html(c).strip()[:240] for c in _FIGCAPTION_RE.findall(html)[:1]), ""),
        "figures": page_figures(html, base_url),
        "published": published,
        "modified": modified,
    }


# Dec 7, render 626: the City of Fort Worth's "Library seeks public input to help shape flagship library" came with the page's
# description, the release's third sentence ("The space will allow construction of a modern, destination library ..."), and the
# caption opened on a space it never named: the 1.38 acres on Summit Avenue and the residents asked for ideas were in the two
# sentences before it. A release's description is whichever sentence its editor picked; when it comes from further down the
# page, the page's own lead goes first. Dec 28, render 1383: the City of Arlington's "Report Illegal Fireworks Activity in
# Arlington Through City Webpage" came with its eleventh sentence, "Residents may also call the Arlington Fire Department's
# non-emergency phone line ...", past the 900 characters of the page's summary, so it was never found there and the caption
# was that one sentence, "also" and all, with nothing of the webpage. The excerpt is looked for in the whole story
_WS_RE = re.compile(r"\s+")


def later_excerpt(summary: str, article: str) -> bool:
    """Is the feed's summary a passage from further down the article, with whole sentences of the article before it?"""
    s = _WS_RE.sub(" ", strip_html(summary or "")).strip()
    a = _WS_RE.sub(" ", strip_html(article or "")).strip()
    if len(s) < 40 or not a:
        return False
    i = a.lower().find(s[:60].lower())
    # a whole sentence ends before it ("... this past June. The space"); a dateline's "Dec. 7" ends none
    return i > 0 and bool(re.search(r"[a-z0-9)][.!?][\"'”’)]?\s+[\"“‘(]?[A-Z]", a[:i] + s[:1]))


def fetch_article(url: str) -> dict:
    resp = http.get(url, headers={"Accept": "text/html,application/xhtml+xml"})
    return parse_article(resp.text, str(resp.url))


def enrich(story: Story) -> Story:
    """For official sources: fill in the release photo and a fuller summary from the page itself."""
    try:
        info = fetch_article(story.url)
    except Exception as exc:
        log.info("article fetch failed for %s: %s", story.url, exc)
        return story
    from .opencities import generic_image
    # the page's image passes the same check as the listing's: Nov 25, render 252, the listing's rejected city-news-… image
    # came straight back as the page's og:image
    if not story.image_url and info.get("image") and not generic_image(info["image"], story.title):
        story.image_url = info["image"]
    if info.get("credit") and not story.extra.get("credit_fixed"):
        story.image_credit = f"Photo: {info['credit']}"
        if story.source.lower() not in info["credit"].lower():
            story.image_credit += f" / {story.source}"
    if ((len(story.summary) < 120 or later_excerpt(story.summary, info.get("text") or info.get("summary", "")))
            and (info.get("summary") or info.get("description"))):
        story.summary = info.get("summary") or info["description"]
    if story.published is None and info.get("published"):
        story.published = info["published"]
    story.extra["article_fetched"] = True
    return story


# Nov 30, render 411: Billboard's "Paul McGuinness, Former U2 Manager, Dies at 75" came back with the page's author box and share
# bar inside the text ("Ariel King More Stories by Ariel Severe Weather, Radius Clauses and ... View All Share on Facebook Share on
# X ... Post a Comment Share on Tumblr"), and "Severe Weather" in another story's headline made an obituary a weather story
_PAGE_CHROME_RE = re.compile(r"(?:\b[A-Z][a-z]+(?: [A-Z][a-z]+)? )?\bMore Stories by [A-Z][a-z]+\b.{0,600}?\bView All\b|"
                             r"\bShare on (?:Facebook|X|Twitter)\b(?:(?!\.\s+[A-Z]).){0,400}?"
                             r"\b(?:Share on Tumblr|Post a Comment|Print this article)\b"
                             r"(?:\s+(?:Post a Comment|Share on Tumblr|Print this article)\b)*", re.S)


REDATED_AFTER_HOURS = 6.0       # a wire story's page dated this much before the feed's date was edited, not published, then
_WIRE_DATELINE_RE = re.compile(r"\((?:AP|The Associated Press)\)\s*[—–-]")


def wire_story(story: Story, page_text: str = "") -> bool:
    """An Associated Press story an outlet runs as it comes (WFAA's "syndication" / "associatedpress" tags, or the
    "WINNIPEG, Manitoba (AP) —" dateline): the outlet's feed may carry the wire's re-sends as new dates."""
    tags = {str(t).strip().lower() for t in (story.extra.get("feed_tags") or [])}
    if tags & {"associatedpress", "associated press", "ap"}:
        return True
    return bool(_WIRE_DATELINE_RE.search(f"{story.summary or ''} {page_text or ''}"))


# Dec 29, render 1414: WFAA's article pages answer the render with 403, so the page's date that caught the re-dated Rantanen story
# (render 1139) is out of reach, and two AP stories the feed re-dated at 6:35 am Tuesday were drafted as fresh: "Pickens has
# another multi-TD game and 1,000-yard season, along with an uncertain future with Cowboys" (the AP's story of Sunday night's
# game) and "Rose Bowl matchup with Wake Forest a return to site of historic win for the Texas Longhorns" (NBC 5 carried it on
# Dec 21). The feed's photo for an AP story is the station's copy of the AP's, filed under the time it came in with the story:
# .../assets/AssociatedPress/images/<id>/20261228T050033/... is 11 pm Sunday, and Rantanen's photo came in at 02:15 UTC, the
# minute his page gives (02:14). A wire story whose feed date is hours after its photo came in is an older story re-sent
_WIRE_PHOTO_RE = re.compile(r"\bmedia\.tegna-media\.com/assets/AssociatedPress/images/[0-9a-f-]{36}/(\d{8}T\d{6})/", re.I)


def wire_photo_time(story: Story) -> datetime | None:
    """When the AP's photo for a wire story came in (UTC), read from the photo's address in the feed; None for a story that
    is not the AP's (a station's own story may use an AP file photo) or a photo with no time in its address."""
    m = _WIRE_PHOTO_RE.search(story.image_url or "")
    if not m or not wire_story(story):
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def wire_redated(story: Story) -> datetime | None:
    """The time a wire story came in, when its feed dates it more than REDATED_AFTER_HOURS later (the feed re-sent it);
    None otherwise."""
    photo = wire_photo_time(story)
    if photo is None or story.published is None:
        return None
    pub = story.published if story.published.tzinfo else story.published.replace(tzinfo=timezone.utc)
    return photo if (pub - photo).total_seconds() > REDATED_AFTER_HOURS * 3600 else None


def unedited_resend(info: dict, feed_date: datetime | None) -> bool:
    """The page's own record says it was last edited more than REDATED_AFTER_HOURS before the date the feed gives it: the feed
    re-sent the story, it did not carry an update. Dec 22, render 1143: ESPN's feed carried the AP's "Texas State drops 65
    points on Western Michigan in Potato Bowl rout" at 8:47 am Tuesday; the page says "datePublished" and "dateModified"
    5:31 pm Monday, under the dateline "BOISE, Idaho --", which ESPN prints without "(AP)"."""
    mod, pub = info.get("modified"), info.get("published")
    if mod is None or pub is None or feed_date is None or mod.tzinfo is None or pub.tzinfo is None:
        return False                                # a page time with no zone could be hours off: the feed's date stands
    return (feed_date - mod).total_seconds() > REDATED_AFTER_HOURS * 3600


# Dec 23, render 1183: WFAA's feed kept the dek of its Dec 16 story ("Scooby, a 3-year-old Belgian Malinois, required 23
# stitches to his face after the attack from a suspect who slashed him while standing on the other side of a fence.") under the
# page's updated headline "Dallas police arrest man who allegedly slashed dog's face with machete": 164 characters passed as a
# full summary, the page was never read, and the caption never said anyone had been arrested. A summary that says under a
# third of the headline's words is an older version's dek: the page is read, and its lead takes the dek's place when the
# lead tells the headline and the dek does not
def dek_misses_headline(title: str, summary: str) -> bool:
    """'Scooby, a 3-year-old Belgian Malinois, required 23 stitches ...' under 'Dallas police arrest man who allegedly slashed
    dog's face with machete' (2 of the headline's 9 words) -> True (render 1183)."""
    t = _words(title)
    if len(t) < 4 or not (summary or "").strip():
        return False
    return len(t & _words(summary)) < max(2, len(t) // 3)


# Dec 28, render 1384: FOX 4's "Victim identified in deadly Plano crash involving suspected drunk driver" came with its dek,
# "Police have identified the Colorado man killed early Sunday when a pickup truck driver leaving an earlier crash ran a red light
# and hit a passenger van in Plano." (161 characters): long enough to pass as a summary, so the page was never read, and the
# caption said police had identified the man without saying who he was, the one thing the post had to tell (the crash itself
# went out the day before). The page's second sentence named him. A headline that says someone was identified, over a summary
# that never says who, is a teaser: the page is read
_IDENTIFIED_TITLE_RE = re.compile(r"\b(?:identif(?:y|ies|ied|ying)|ID['’]d)\b|\bIDs\b|"
                                  r"\bnames? (?:the )?(?:victims?|man|woman|driver|teen|boy|girl|child|suspects?|shooter|gunman)\b")
_IDENTIFIED_WHO_RE = re.compile(r"\b(?:victims?|man|woman|men|women|drivers?|teens?|teenagers?|boy|girl|child|toddler|infant|baby|"
                                r"pedestrians?|motorcyclists?|cyclists?|bicyclists?|passengers?|residents?|suspects?|gunman|shooter|"
                                r"body|remains|officers?|deputy|deputies|trooper|firefighters?|workers?|students?|person|people|"
                                r"couple|father|mother|dad|mom|son|daughter|grandmother|grandfather|wife|husband|"
                                r"killed|dead|died|deadly|fatal)\b", re.I)
_NAME_GIVEN_RE = re.compile(r"\b(?:identified|named|identifies|names)\b[^.;]{0,90}?\bas\s+(?:\d{1,3}-year-old\s+)?[A-Z][\w'’-]+|"
                            r"\b[A-Z][a-z'’-]+(?:\s+[A-Z]\.)?\s+[A-Z][a-z'’-]+(?:\s+(?:Jr|Sr|II|III)\.?)?,\s+(?:age\s+)?\d{1,3},|"
                            r"\b(?:victim|man|woman|driver|passenger|pedestrian|suspect|teen|boy|girl),\s+[A-Z][a-z'’-]+\s+[A-Z][a-z'’-]+")


def identification_withheld(title: str, summary: str) -> bool:
    """'Victim identified in deadly Plano crash ...' over 'Police have identified the Colorado man killed early Sunday ...'
    (no name) -> True; over '... identified the victim as 52-year-old Jordan Avery of Boulder' -> False (render 1384)."""
    if not (summary or "").strip():
        return False
    t = title or ""
    if not (_IDENTIFIED_TITLE_RE.search(t) and _IDENTIFIED_WHO_RE.search(t)):
        return False
    return not _NAME_GIVEN_RE.search(summary)


def enrich_summary(story: Story, min_len: int = 160) -> Story:
    """For any outlet: when the feed gave only a teaser, read the article's description and lead paragraphs so the caption
    can be a real two-paragraph summary. Text only: a non-official outlet's photo is never taken."""
    from ..writer import cut_off
    undated = bool(story.extra.get("feed_date_unreliable"))
    stale = dek_misses_headline(story.title, story.summary or "")     # an older version's dek (render 1183)
    withheld = identification_withheld(story.title, story.summary or "")   # "Police have identified the man ..." (render 1384)
    if ((len(story.summary or "") >= min_len and not cut_off(story.summary or "")) and not undated and not stale
            and not withheld) or not story.url:
        return story                                # a 165-character teaser ending in "..." is still a teaser
    try:
        info = fetch_article(story.url)
    except Exception as exc:
        log.info("article fetch failed for %s: %s", story.url, exc)
        return story
    if undated and info.get("published") and story.published is None:
        pub = info["published"]                     # the feed's dates were its build time: the page's own date counts
        story.published = pub if pub.tzinfo else pub.replace(tzinfo=timezone.utc)
    elif info.get("published") and story.published and (wire_story(story, info.get("summary", ""))
                                                         or unedited_resend(info, story.published)):
        pub = info["published"] if info["published"].tzinfo else info["published"].replace(tzinfo=timezone.utc)
        if (story.published - pub).total_seconds() > REDATED_AFTER_HOURS * 3600:
            # Dec 22, renders 1138-1139: WFAA's feed dates an AP story by its last edit. "Stars' Mikko Rantanen goes on
            # injured reserve after taking a puck to the left hand" came at 7:21 am on Tuesday; its page says it was
            # published at 8:14 pm on Sunday ("dateModified": 7:21 AM). The page's own date is the story's
            story.extra["feed_redated"] = story.published.isoformat()
            story.published = pub
    if not same_subject(story.title, info.get("title", ""), info.get("description", ""), info.get("summary", "")):
        log.info("article text does not match the story (%s); keeping the feed summary", story.title[:50])
        return story
    if info.get("published"):
        # Dec 23, render 1183: the page's own first date. WFAA's dog-attack story was first published on Dec. 16 and updated
        # with the arrest on Dec. 22; its "... on Saturday" meant Dec. 12, and posted on Dec. 23 it reads as Dec. 19
        # (writer.drop_stale_weekdays)
        first = info["published"] if info["published"].tzinfo else info["published"].replace(tzinfo=timezone.utc)
        story.extra["page_published"] = first.isoformat()
    from ..writer import PLAYER_PLACEHOLDER_RE
    body = PLAYER_PLACEHOLDER_RE.sub(" ", _PAGE_CHROME_RE.sub(" ", info.get("summary", "") or ""))   # WFAA's player placeholder (Dec 2)
    body = re.sub(r"\s{2,}", " ", body).strip()
    t = _words(story.title)
    if body and len(t & _words(body[:800])) < max(2, len(t) // 3):
        log.info("article body does not match the story (%s); keeping the description only", story.title[:50])
        body = ""                                   # a "Home Alone" sequel under a fan's death: the page's longest block was another article
    description = (info.get("description", "") or "").strip()
    if description and body and truncated_copy(description, body):
        # Dec 3, render 473: the Fort Worth Business Press page's description was its lead cut at 160 characters, mid-word
        # ("... to host a large-scale holi"); the full stop added below made "holi." a sentence and the caption kept it while
        # the whole sentence, one line later, was dropped as its repeat: a cut copy of the lead is not a dek
        description = ""
    if stale and description and body and _alnum(description)[:120] == _alnum(story.summary or "")[:120] \
            and not dek_misses_headline(story.title, body[:400]):
        # the feed's summary was the older version's dek and the page still carries it; the page's lead tells the headline
        # (render 1183). A dek of its own beside the lead ("Reed suffered multiple unconfirmed injuries ...", Nov 28) stays
        description = ""
    if description and body and not re.search(r"[.!?…\"'”’)]$", description):
        # Nov 28, render 330: CBS Sports' dek "Reed suffered multiple unconfirmed injuries at WWE Crown Jewel on Nov. 7" ran
        # into the article's first sentence ("... on Nov. 7 Jermaine Haley, better known as ...") and the caption carried
        # the run-on: a dek without its own full stop gets one before the article's lead
        description += "."
    lead = " ".join(part for part in (description, body) if part)
    if not lead:
        log.info("article page gave no text for %s", story.url)
    if len(lead) > len(story.summary or ""):
        story.summary = truncate(lead, 900)
    return story


def _alnum(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def truncated_copy(description: str, body: str) -> bool:
    """Is the page's description only the article's lead cut short (often mid-word, without a full stop)? Punctuation and
    spacing are ignored ("Foundation,and" in one, "Foundation, and" in the other)."""
    d = (description or "").strip()
    if not d or re.search(r"[.!?\"'”’)]$", d):
        return False                                  # a dek that ends its own sentence is a dek, even when the lead repeats it
    head = _alnum(re.sub(r"[\s…]*\S*$", "", d.rstrip(". …")))   # the last, possibly cut, word goes
    return len(head) >= 40 and head in _alnum((body or "")[:len(d) + 400])


_STOP = {"the", "a", "an", "of", "in", "on", "at", "to", "for", "and", "or", "with", "after", "as", "by", "is", "are", "was", "from",
         "its", "it", "this", "that", "new", "says", "say", "said", "will", "over", "into", "up", "fort", "worth", "texas", "how", "why",
         "what", "who", "when", "where", "about", "than", "more", "most", "their", "his", "her", "they", "our", "your", "has", "have"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9'-]{2,}", (text or "").lower()) if w not in _STOP}


def same_subject(story_title: str, page_title: str, description: str, body: str) -> bool:
    """Is the fetched page the story we were sent to? A news page can hand back a teaser for a different article."""
    t = _words(story_title)
    if not t:
        return False
    pt = _words(page_title)
    if pt and len(t & pt) / max(1, min(len(t), len(pt))) >= 0.5:
        return True
    lead = _words(description) | _words(body[:600])
    return len(t & lead) >= max(2, len(t) // 3)


# Dec 29, render 1424: FOX 4's "Man walks into police station to confess after shooting family member on Christmas morning"
# ("Officers arrested a 39-year-old man after he walked into a public safety center and confessed to shooting a family member
# on Christmas morning.") was dropped as "not local enough (relevance 0 < 2)": neither the headline nor the feed's one sentence
# names a place, and FOX 4's feed files no county (WFAA's tag placed render 1325's story). The page opens "ARLINGTON, Texas -
# Officers arrested ...": the dateline is where the newsroom says the story happened, as surely as its county tag. A feed that
# sets `read_datelines` has the pages of its fresh items that name no place read for their datelines when they are collected
# (3 of the 25 items in FOX 4's local feed that morning), and the filter counts the dateline's place as the headline's. Placed,
# that story was judged on its own merit: a shooting and confession on Christmas morning, posted four days later, goes as a
# days-old crime story
_PAGE_DATELINE_RE = re.compile(r"^\s*([A-Z][A-Z.'’ -]{1,40}?[A-Z.])(?:,\s*(?:Texas|TEXAS|TX|Tex\.))?\s*"
                               r"(?:\((?:AP|FOX 4|KDFW|Nexstar)\)\s*)?(?:--|[-–—])\s+\S")
_NOT_DATELINES = frozenset({"update", "updated", "breaking", "breaking news", "developing", "watch", "live", "video", "photos",
                            "editor's note", "editor’s note", "correction", "note", "warning", "alert"})


def dateline_place(text: str) -> str:
    """'ARLINGTON, Texas - Officers arrested ...' -> 'arlington'; 'NORTH RICHLAND HILLS, Texas - ...' -> 'north richland
    hills'; 'DALLAS - ...' -> 'dallas'. A lead with no dateline, another state's ('ARLINGTON, Va. - ...') or a newsroom's
    'UPDATE - ' -> ''."""
    m = _PAGE_DATELINE_RE.match(text or "")
    if not m:
        return ""
    place = re.sub(r"\s+", " ", m.group(1)).strip(" .-").lower()
    return "" if place in _NOT_DATELINES else place


def read_dateline(story: Story) -> str:
    """Read the story's page for its dateline: the place goes in story.extra["dateline"] (render 1424); '' when the page
    cannot be read, is another story's or opens with no dateline."""
    try:
        info = fetch_article(story.url)
    except Exception as exc:
        log.info("article fetch failed for %s: %s", story.url, exc)
        return ""
    if not same_subject(story.title, info.get("title", ""), info.get("description", ""), info.get("summary", "")):
        return ""
    place = dateline_place(info.get("summary") or info.get("text") or "")
    if place:
        story.extra["dateline"] = place
    return place
