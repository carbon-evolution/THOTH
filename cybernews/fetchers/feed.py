"""RSS 2.0, Atom and RSS 1.0 (RDF) parser built on the standard library."""
from __future__ import annotations

import html as htmllib
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from ..cache import source_headers

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def strip_tags(text: str) -> str:
    """Replace every <tag> with a space. Text after the last ">" holds no tag: leaving it out keeps a run of
    unclosed "<" from being rescanned to the end each time."""
    end = text.rfind(">") + 1
    return TAG_RE.sub(" ", text[:end]) + text[end:]


def clean(text: str | None, limit: int = 600) -> str:
    if not text:
        return ""
    text = htmllib.unescape(strip_tags(htmllib.unescape(text)))
    text = WS_RE.sub(" ", text).strip()
    return text[:limit].rstrip()


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = " ".join(value.replace("\u202f", " ").replace("\xa0", " ").split())
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            dt = None
            # Non-standard feeds (Tuoi Tre): "12/1/2026 11:49:00 AM", "1/12/2026 23:49"
            for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
                try:
                    dt = datetime.strptime(value, fmt)
                    break
                except ValueError:
                    continue
            if dt is None:
                return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        dt = dt.astimezone(timezone.utc)
    except OverflowError:  # "0001-01-01T00:00:00+01:00" (CMS placeholder) is before year 1 in UTC
        return None
    return min(dt, datetime.now(timezone.utc))


DECLARED_ENCODING = re.compile(rb"""<\?xml[^>]*?\sencoding\s*=\s*["']([^"']*)["']""")


def _first_element(body: bytes | str) -> ET.Element | None:
    """The root element if it is complete, whatever follows it; None if the document breaks off before that."""
    parser = ET.XMLPullParser(("start", "end"))
    parser.feed(body)
    try:
        parser.close()
    except ET.ParseError:
        pass
    root, depth = None, 0
    try:
        for event, el in parser.read_events():
            if event == "start":
                root = el if root is None else root
                depth += 1
            else:
                depth -= 1
                if depth == 0:
                    return root
    except ET.ParseError:  # queued by feed() behind the events before it
        pass
    return None


def _fromstring(body: bytes, parse=ET.fromstring) -> ET.Element | None:
    """`parse` (ET.fromstring by default) that raises only ET.ParseError for a bad document.

    expat rejects a declared encoding Python doesn't know ("utf8mb4", typos: LookupError) and every multi-byte codec
    (Shift_JIS, EUC-JP, EUC-KR, GB2312, Big5: ValueError). Decode those bodies here and parse the text instead:
    expat ignores the declaration of an already-decoded string.
    """
    try:
        return parse(body)
    except (LookupError, ValueError):
        m = DECLARED_ENCODING.match(body)
        try:
            text = body.decode(m.group(1).decode("ascii", "replace") if m else "utf-8", "replace")
        except (LookupError, ValueError):  # unknown name, or a bytes-to-bytes codec such as "rot13" / "hex"
            text = body.decode("utf-8", "replace")
        # Some codecs (UTF-7, UTF-16) decode to lone surrogates, which expat can't take: replace them too.
        return parse(text.encode("utf-8", "replace").decode("utf-8"))


def _root(body: bytes) -> ET.Element:
    body = body.lstrip(b"\xef\xbb\xbf \r\n\t")
    try:
        return _fromstring(body)
    except ET.ParseError:
        # Some CMSs append warnings or tracking HTML after the feed, which may itself hold closing tags: take the feed
        # element if it was complete before the error.
        root = _fromstring(body, _first_element)
        if root is None:
            raise
        return root


def parse(body: bytes) -> list[dict]:
    root = _root(body)
    items = []
    for el in root.iter():
        if local(el.tag) not in ("item", "entry"):
            continue
        it = {"url": "", "title": "", "summary": "", "published": None, "publisher": ""}
        for child in el:
            name = local(child.tag)
            if name == "title":
                it["title"] = clean(child.text, 300)
            elif name == "link":
                href = child.get("href")
                rel = child.get("rel", "alternate")
                if href and rel == "alternate":
                    it["url"] = href.strip()
                elif child.text and not it["url"]:
                    it["url"] = child.text.strip()
            elif name in ("description", "summary", "content", "encoded") and not it["summary"]:
                it["summary"] = clean(child.text)
            elif name in ("pubdate", "published", "date", "updated", "issued") and not it["published"]:
                it["published"] = parse_date(child.text)
            elif name == "source":
                it["publisher"] = clean(child.text, 120)
        if not it["url"]:
            about = el.get("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about")
            it["url"] = about or ""
        if it["url"] and it["title"]:
            items.append(it)
    return items


def fetch(source, http, cfg) -> list[dict]:
    from .html import date_in_text
    items = parse(http.get(source.url, timeout=source.timeout or None, headers=source_headers(source)).body)
    custom = re.compile(source.date_pattern) if source.date_pattern else None
    for it in items:  # some feeds (MyCERT) put the date only in the text: "Published date: 22 November 2026"
        if not it["published"]:
            it["published"] = date_in_text(f'{it["title"]}\n{it["summary"]}', custom)
    return items
