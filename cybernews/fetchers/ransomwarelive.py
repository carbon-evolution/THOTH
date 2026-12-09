"""ransomware.live API v2: ransomware leak-site claims against one country's organisations.

Source url: https://api.ransomware.live/v2/countryvictims/<CC> (60 days of one country), or /v2/recentvictims (the
latest 100 claims worldwide, about 3 days: enough for the daily run). Each item carries the victim's country. Each claim becomes a headline + snippet + link:
  "<Group> ransomware group claims <victim> on its leak site"
  "Unverified claim · <country> · <sector> · posted <date> · discovered <date> by ransomware.live"
linking to the ransomware.live victim page (the same URL as its RSS item, so the two dedupe). The group's own post
(.onion) and its description (ransom notes, contact addresses) are never stored. A claim is not a confirmed breach;
insights.watch() files a leak-site report as "claimed".
"""
from __future__ import annotations

import base64
import json
import urllib.error
from datetime import datetime, timedelta, timezone

from ..config import actor_key
from ..countries import COUNTRY_NAMES

LOOKBACK_DAYS = 60  # the endpoint returns every claim since 2017; older ones are history, not monitoring
NO_SECTOR = {"", "not found", "n/a", "unknown"}


def victim_url(post_title: str, group: str) -> str:
    """ransomware.live's page for one claim: /id/ + base64url('<post title>@<group>'), unpadded."""
    return "https://www.ransomware.live/id/" + base64.urlsafe_b64encode(f"{post_title}@{group}".encode()).decode().rstrip("=")


def _when(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def items_from(data, country: str, actors: list[dict], now: datetime | None = None) -> list[dict]:
    if not isinstance(data, list):  # {"error": "No victims found for country code 'BN'."}
        return []
    names = {k: a["name"] for a in actors for k in a["slugs"]}
    since = (now or datetime.now(timezone.utc)) - timedelta(days=LOOKBACK_DAYS)
    out = []
    for v in data:
        # countryvictims: post_title, group_name, website, published · recentvictims: victim, group, domain, attackdate, url
        post = (v.get("post_title") or v.get("victim") or "").strip()
        group = (v.get("group_name") or v.get("group") or "").strip()
        found, posted = _when(v.get("discovered")), _when(v.get("published") or v.get("attackdate"))
        if not post or not group or not found or found < since:
            continue
        victim = post
        site = (v.get("website") or v.get("domain") or "").strip()
        if site and actor_key(site.removeprefix("www.")) not in actor_key(post):
            victim += f" ({site.removeprefix('www.')})"
        sector = (v.get("activity") or "").strip()
        cc = (v.get("country") or "").upper() if (v.get("country") or "").upper() in COUNTRY_NAMES else country
        bits = ["Unverified claim", COUNTRY_NAMES.get(cc, "country not given") if cc != "INT" else "country not given"]
        if sector.casefold() not in NO_SECTOR:
            bits.append(sector)
        bits.append(f"posted {(posted or found):%Y-%m-%d} · discovered {found:%Y-%m-%d} by ransomware.live")
        out.append({
            "url": v["url"] if str(v.get("url") or "").startswith("https://www.ransomware.live/") else victim_url(post, group),
            "title": f"{names.get(actor_key(group), group)} ransomware group claims {victim} on its leak site",
            "summary": " · ".join(bits),
            "published": posted or found,
            "publisher": "ransomware.live",
            "country": cc,  # the victim's, which the article is filed under (not the source's)
        })
    return out


def fetch(source, http, cfg) -> list[dict]:
    try:
        data = json.loads(http.get(source.url, timeout=source.timeout or None).body)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # "No victims found for country code 'BN'": nothing claimed there yet
            return []
        raise
    return items_from(data, source.country, cfg.actors)
