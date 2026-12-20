"""Generic listing-page scraper for sites without a feed.

Finds every <a href> whose href matches the source's `link_pattern` regex and uses the
anchor text as the title. The enclosing table row / list item (or nearby text) becomes the
summary, so CVE IDs listed next to the link are picked up, and a date is looked for there:
  * the source's optional `date_pattern` regex with named groups y, m and optionally d
  * else common formats: 2026-12-03, 2026/12/03, 2026.12.03, 2026年12月3日
Items with no date are stamped with the fetch time by the collector.
Use only where the site's terms and robots.txt allow it.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime, timezone
from urllib.parse import urljoin

from ..cache import source_headers
from .feed import clean

A_OPEN = re.compile(r"<a\b", re.I)
A_CLOSE = re.compile(r"</a>", re.I)
HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)
DATE_RES = [
    re.compile(r"(?P<y>20\d{2})[-/.](?P<m>\d{1,2})[-/.](?P<d>\d{1,2})"),
    re.compile(r"(?P<y>20\d{2})年(?P<m>\d{1,2})月(?P<d>\d{1,2})日"),
    # "22 November 2026", "3 Dec. 2026"
    re.compile(r"\b(?P<d>\d{1,2})\s+(?P<mon>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(?P<y>20\d{2})\b", re.I),
]
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
FR_MONTHS = {m: i for i, m in enumerate(("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
                                          "septembre", "octobre", "novembre", "décembre"), 1)}
FR_MONTHS.update({"fevrier": 2, "aout": 8, "decembre": 12})
# "05 décembre 2026", "1er mars 2026" (French government and CERT sites)
FR_DATE = re.compile(r"\b(?P<d>\d{1,2})(?:er)?\s+(?P<fr>%s)\s+(?P<y>20\d{2})\b" % "|".join(sorted(FR_MONTHS, key=len, reverse=True)), re.I)
LEADING_INDEX = re.compile(r"^\d{1,3}\s+(?=\S)")
TRAILING_DATE = re.compile(r"\s*(20\d{2}[-/.]\d{1,2}[-/.]\d{1,2})\s*$")


def links(page: str) -> Iterator[tuple[int, int, str, str]]:
    """(start, end, href, inner HTML) of every <a href="…">…</a>.

    Walks the page once. A single regex for the whole element rescans the rest of the page from every <a that is
    never closed, which took 7 s on a malformed 192 KB page (#62)."""
    pos = 0
    while m := A_OPEN.search(page, pos):
        gt = page.find(">", m.end())
        if gt < 0:
            return
        h = HREF.search(page, m.end(), gt)
        if not h:
            pos = gt + 1
            continue
        close = A_CLOSE.search(page, gt + 1)
        if not close:
            return
        yield m.start(), close.end(), h[1], page[gt + 1:close.start()]
        pos = close.end()


def _container(page: str, start: int, end: int) -> str:
    """The <tr> or <li> holding the link, else a window of text around it."""
    for open_tag, close_tag in (("<tr", "</tr>"), ("<li", "</li>"), ("<article", "</article>")):
        o = page.rfind(open_tag, max(0, start - 2000), start)
        c = page.find(close_tag, end, end + 3000)
        if o != -1 and c != -1 and page.find(close_tag, o, start) == -1:
            return page[o:c]
    return page[max(0, start - 300): end + 300]


def date_in_text(text: str, custom: re.Pattern | None = None) -> datetime | None:
    """First date written in free text (ISO, CJK or "22 November 2026"), never in the future."""
    for rx in ([custom] if custom else []) + DATE_RES + [FR_DATE]:
        m = rx.search(text)
        if not m:
            continue
        g = m.groupdict()
        try:
            month = FR_MONTHS[g["fr"].lower()] if g.get("fr") else MONTHS[g["mon"].lower()] if g.get("mon") else int(g["m"])
            dt = datetime(int(g["y"]), month, int(g.get("d") or 1), tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
        return min(dt, datetime.now(timezone.utc))
    return None


def fetch(source, http, cfg) -> list[dict]:
    page = http.get(source.url, timeout=source.timeout or None, headers=source_headers(source)).text()
    pattern = re.compile(source.link_pattern)
    custom = re.compile(source.date_pattern) if source.date_pattern else None
    seen, items = set(), []
    for start, end, href, inner in links(page):
        if not pattern.search(href):
            continue
        url = urljoin(source.url, href.strip())
        raw_title = clean(inner, 300)
        title = TRAILING_DATE.sub("", LEADING_INDEX.sub("", raw_title))
        if len(title) < 8 or url in seen:
            continue
        seen.add(url)
        context = clean(_container(page, start, end), 600)
        published = date_in_text(raw_title, custom) or date_in_text(context, custom) or \
            (date_in_text(url, custom) if custom else None)  # a date written in the link itself (…/2026-11-01)
        if source.dated_only and not published:
            continue  # navigation or help links on an index page, not dated entries
        if len(title) < 20:  # bare link text such as "November": say what it is
            year = f" {published.year}" if published and not re.search(r"\d", title) else ""
            title = f"{source.name}: {title}{year}"
        items.append({"url": url, "title": title,
                      "summary": context if context != title else "",
                      "published": published,
                      "publisher": ""})
    return items
