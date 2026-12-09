"""Fetchers turn one configured source into a list of raw items.

Each item is a dict: url, title, summary, published (aware datetime or None), publisher.
Add a new source type by writing `fetch(source, http, cfg) -> list[dict]` in a module here
and registering it in FETCHERS.
"""
from . import dart, edgar, feed, gnews, html, kev, mops, ransomwarelive

FETCHERS = {
    "rss": feed.fetch,
    "gnews": gnews.fetch,
    "html": html.fetch,
    "kev": kev.fetch,
    "mops": mops.fetch,
    "edgar": edgar.fetch,
    "dart": dart.fetch,
    "ransomwarelive": ransomwarelive.fetch,  # leak-site claims per country
}
