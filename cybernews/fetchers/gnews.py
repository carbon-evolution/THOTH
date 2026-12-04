"""Google News RSS search — reaches outlets that have no usable cyber feed.

The query is `site:<site>` plus either the source's own `query` or an OR-list of the
strongest keywords for the source's language. Links point at news.google.com and
redirect to the publisher.
"""
from __future__ import annotations

from urllib.parse import quote_plus

from ..config import GNEWS_EDITIONS
from . import feed

# Categories whose terms are specific enough to drive a search query.
QUERY_CATEGORIES = ("cyberattack", "ransomware", "breach", "vulnerability", "malware", "fraud")


def build_query(source, cfg, window=None) -> str:
    """window=(after, before) dates searches that range (history backfill) instead of the last 7 days."""
    # The date operator goes FIRST: Google truncates long queries (~32 words) and silently drops a trailing
    # after:/before:/when:, which returned years-old results for long company searches.
    when = f"after:{window[0]:%Y-%m-%d} before:{window[1]:%Y-%m-%d}" if window else "when:7d"
    if source.query == "*" and source.site and not window:  # everything the site published
        return f"{when} site:{source.site}"
    if source.query and source.query != "*":  # (Google ignores date ranges on a bare site: search)
        q = source.query
    else:
        kw = cfg.keywords.get(source.language, {})
        terms: list[str] = []
        for cat in QUERY_CATEGORIES:
            terms += kw.get(cat, [])[:2]
        q = " OR ".join(f'"{t}"' if " " in t else t for t in terms)
    if source.site:
        q = f"site:{source.site} ({q})"
    return f"{when} {q}"


def url_for(source, cfg, window=None) -> str:
    hl, gl, _ = GNEWS_EDITIONS.get(source.language, GNEWS_EDITIONS["en"])
    hl = source.hl or hl
    gl = source.gl or gl
    lang = source.language if hl.startswith("zh") else hl.split("-")[0]
    return (f"https://news.google.com/rss/search?q={quote_plus(build_query(source, cfg, window))}"
            f"&hl={hl}&gl={gl}&ceid={gl}:{lang}")


def fetch(source, http, cfg, window=None) -> list[dict]:
    items = feed.parse(http.get(url_for(source, cfg, window), timeout=source.timeout or None).body)
    for it in items:
        # Titles come as "Headline - Publisher"; split the publisher off.
        if " - " in it["title"]:
            head, _, pub = it["title"].rpartition(" - ")
            it["title"] = head.strip()
            it["publisher"] = it["publisher"] or pub.strip()
        # The description is just an HTML link to the title: drop it.
        if it["summary"].startswith(it["title"][:20]):
            it["summary"] = ""
    return items
