"""Read-side queries (PostgreSQL) that power the dashboard API.

Every function takes an open connection and a dict of query parameters:
days, country, region, category, kind, language, priority, source, q, cve.
"""
from __future__ import annotations

import math
import os
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from .classify import EntityMatcher, norm
from .config import COUNTRY_NAMES, INTEL, POLITICAL_REGIONS, REGIONS, SUBREGIONS, Config, load_actors, load_watchlist
from .vendors import resolve as resolve_vendor
from .vendors import vendors as vendor_list


@lru_cache(maxsize=1)
def watchlist() -> tuple[dict, ...]:
    return tuple(load_watchlist())


@lru_cache(maxsize=1)
def actor_list() -> tuple[dict, ...]:
    return tuple(load_actors())


@lru_cache(maxsize=1)
def _matcher() -> EntityMatcher:
    return EntityMatcher(list(watchlist()))


def _alias_pos(title: str, e: dict) -> int:
    """Where the company's name first appears in a headline (headlines that lead with it make the best summary)."""
    low = norm(title)
    pos = [low.find(norm(a)) for a in e["aliases"]]
    return min([p for p in pos if p >= 0], default=999)


def entity_for(q: str) -> str | None:
    """The watched company a search term names (any alias, any script), so 'Foxconn' also finds 鴻海."""
    k = q.strip().casefold()
    for e in watchlist():
        if k in {e["id"], e["name"].casefold(), *(a.casefold() for a in e["aliases"])}:
            return e["id"]
    return None


def company_of(p: dict) -> str | None:
    """The watched company the filters name: the Company filter (a watchlist id) or a company typed in the search box."""
    eid = (p.get("company") or "").strip()
    if eid and any(e["id"] == eid for e in watchlist()):
        return eid
    return entity_for(p.get("q") or "")


def companies(c, p: dict) -> dict:
    """Every watched company, for the Company filter's type-ahead (id, name, country, sector, ticker, a few aliases),
    with how many CVEs in the range are linked to it (its own products, vendors.toml) or named in its reports."""
    days = days_of(p, 30)
    window = c.execute("""SELECT x.cve, array_agg(DISTINCT e) FILTER (WHERE e IS NOT NULL) AS ents,
                                 (array_agg(a.title ORDER BY a.score DESC, a.published_at DESC))[1:5] AS titles
                          FROM articles a CROSS JOIN unnest(a.cves) AS x(cve) LEFT JOIN unnest(a.entities) AS e ON true
                          WHERE a.published_at >= now() - make_interval(secs => %s) GROUP BY x.cve""",
                       [days * 86400]).fetchall()
    # headlines too, as in cves(): a vendor named only in the news headline still counts
    info = cve_details(c, [r["cve"] for r in window], {r["cve"]: r["titles"] for r in window})
    n: dict[str, set] = {}
    for r in window:
        for eid in {*(r["ents"] or []), info.get(r["cve"], {}).get("entity") or ""} - {""}:
            n.setdefault(eid, set()).add(r["cve"])
    return {"days": days, "companies": [
        {"id": e["id"], "name": e["name"], "country": e["country"], "sector": e.get("sector", ""),
         "ticker": e.get("ticker", ""), "aliases": [a for a in e["aliases"] if a != e["name"]][:4],
         "cves": len(n.get(e["id"], ()))} for e in watchlist()]}


def _list(v: str) -> list[str]:
    return [x for x in v.split(",") if x]


@lru_cache(maxsize=256)
def local_entities(countries: frozenset[str] = frozenset(), regions: frozenset[str] = frozenset()) -> tuple[str, ...]:
    """Ids of watched companies based in (or operating in) these countries or regions: their news belongs there too."""
    return tuple(e["id"] for e in watchlist() if e.get("country") and in_place(e, countries, regions))


def places_of(e: dict) -> list[str]:
    """Home country first, then the countries the company also operates in (watchlist `operating`)."""
    return [e["country"], *e.get("operating", [])] if e.get("country") else list(e.get("operating", []))


def in_place(e: dict, countries=(), regions=()) -> bool:
    cs = places_of(e)
    return (not countries or any(c in countries for c in cs)) and \
        (not regions or any(REGIONS.get(c) in regions for c in cs))


MAX_DAYS = 365  # settings.toml retention_days: nothing older is stored
MAX_OFFSET = 100_000  # deep enough for a year of articles; deeper pages are a scan, not a dashboard view


def days_of(p: dict, default: float) -> float:
    """The `days` window from the query, checked (#43): a finite number with 0 < days <= MAX_DAYS. Anything else is a
    ValueError, which the API answers with 400 (it used to reach Postgres as an interval and fail with a 500)."""
    raw = p.get("days")
    if raw in (None, "", 0):
        return float(default)
    try:
        days = float(raw)
    except (TypeError, ValueError):
        raise ValueError("days must be a number") from None
    if not (math.isfinite(days) and 0 < days <= MAX_DAYS):
        raise ValueError(f"days must be more than 0 and at most {MAX_DAYS}")
    return days


def _filters(p: dict, days_offset: float = 0, companies: bool = False) -> tuple[str, list]:
    """WHERE clause shared by every endpoint. days_offset shifts the window back (comparisons).

    The country / region filter matches the outlet's country. companies=True (the sections that list or count news)
    also keeps articles about watched companies based there, wherever the outlet is (Reuters on Asahi). Maps and
    per-country breakdowns leave it off, so foreign outlets do not appear on them."""
    days = days_of(p, 7)
    where = ["a.published_at >= now() - make_interval(secs => %s)",
             "a.published_at <  now() - make_interval(secs => %s)"]
    args: list = [(days + days_offset) * 86400, days_offset * 86400]
    for key, col in (("country", "a.country"), ("region", "a.region")):
        if p.get(key):
            places = _list(p[key])
            ids = () if not companies else local_entities(frozenset(places)) if key == "country" else \
                local_entities(regions=frozenset(places))
            if ids:
                where.append(f"({col} = ANY(%s) OR a.entities && %s::text[])")
                args += [places, list(ids)]
            else:
                where.append(f"{col} = ANY(%s)")
                args.append(places)
    for key, col in (("kind", "a.kind"), ("language", "a.language"), ("source", "a.source_id")):
        if p.get(key):
            where.append(f"{col} = ANY(%s)")
            args.append(_list(p[key]))
    if p.get("intel"):  # intelligence category of the source (config `intel`)
        where.append("a.source_id IN (SELECT id FROM sources WHERE intel = ANY(%s))")
        args.append(_list(p["intel"]))
    if p.get("priority"):
        where.append("a.priority <= %s")
        args.append(int(p["priority"]))
    if p.get("category"):
        where.append("a.categories && %s")
        args.append(_list(p["category"]))
    if p.get("severity"):
        where.append("a.severity = ANY(%s)")
        args.append(_list(p["severity"]))
    # `@>` is served by the GIN index on each array column; `value = ANY(column)` is not and scans the window.
    if p.get("cve"):
        where.append("a.cves @> ARRAY[%s]::text[]")
        args.append(p["cve"].upper())
    if p.get("entity"):
        where.append("a.entities @> ARRAY[%s]::text[]")
        args.append(p["entity"])
    if p.get("actor") and p["actor"] in {a["id"] for a in actor_list()}:  # the Group filter (ransomware group)
        where.append("a.actors @> ARRAY[%s]::text[]")
        args.append(p["actor"])
    company = company_of({"company": p.get("company")}) if p.get("company") else None
    if company:  # the Company filter: that company's tagged reports, in every script
        where.append("a.entities @> ARRAY[%s]::text[]")
        args.append(company)
    q = (p.get("q") or "").strip()
    if q:
        eid = entity_for(q)
        if eid:  # a watched company: its tagged reports in every script ("SAP" must not find "WhatsApp")
            where.append("a.entities @> ARRAY[%s]::text[]")
            args.append(eid)
        else:  # trigram index serves 3+ characters; shorter CJK terms fall back to a scan
            op, pattern = _search_pattern(q)
            where.append(f"(coalesce(a.title,'') || ' ' || coalesce(a.summary,'') || ' ' || coalesce(a.title_en,'')) {op} %s")
            args.append(pattern)
    return " AND ".join(where), args


ACRONYM = re.compile(r"[A-Z0-9&]{2,5}")


def _search_pattern(q: str) -> tuple[str, str]:
    """SQL operator and pattern for a free-text search. Acronyms (2-5 capitals, like the keyword rules) match as
    case-sensitive whole words, so "NTT" or "SAP" does not hit "WhatsApp"; anything else is a substring."""
    if ACRONYM.fullmatch(q):
        return "~", r"\m" + re.escape(q) + r"\M"
    return "ILIKE", "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _search_hit(q: str):
    """The same rule as _search_pattern, in Python (for incidents, which are grouped after the query)."""
    if ACRONYM.fullmatch(q):
        rx = re.compile(r"(?<![A-Za-z0-9])" + re.escape(q) + r"(?![A-Za-z0-9])")
        return lambda t: bool(rx.search(t or ""))
    k = q.casefold()
    return lambda t: k in (t or "").casefold()


def cve_details(c, cves: list[str], titles: dict[str, list[str]] | None = None) -> dict[str, dict]:
    """CVSS, KEV status and the vendor (with its home country and watchlist company) for each CVE."""
    if not cves:
        return {}
    rows = c.execute(
        """SELECT x.cve, m.cvss_score, m.severity, m.description, m.cpe_vendors, m.cpe_products,
                  k.vendor AS kev_vendor, k.product AS kev_product, k.ransomware_use, (k.cve IS NOT NULL) AS in_kev
           FROM unnest(%s::text[]) AS x(cve) LEFT JOIN cve_meta m ON m.cve = x.cve LEFT JOIN kev k ON k.cve = x.cve""",
        (list(cves),)).fetchall()
    out = {}
    for r in rows:
        v = resolve_vendor(r["kev_vendor"], r["cpe_vendors"], r["description"], (titles or {}).get(r["cve"]))
        out[r["cve"]] = {"cve": r["cve"], "cvss": r["cvss_score"], "severity": (r["severity"] or "").lower(),
                         "kev": r["in_kev"], "ransomware": r["ransomware_use"] == "Known",
                         "vendor": v["name"], "vendor_country": v["country"], "entity": v["entity"], "via": v["via"],
                         "product": r["kev_product"] or ((r["cpe_products"] or [None])[0] or "").replace("_", " ")}
    return out


def articles(c, p: dict) -> dict:
    where, args = _filters(p, companies=True)
    limit = max(1, min(int(p.get("limit", 50)), 500))
    offset = int(p.get("offset", 0))
    if not 0 <= offset <= MAX_OFFSET:
        raise ValueError(f"offset must be between 0 and {MAX_OFFSET}")
    order = "a.score DESC, a.published_at DESC" if p.get("sort") == "score" else "a.published_at DESC"
    total = c.execute(f"SELECT count(*) AS n FROM articles a WHERE {where}", args).fetchone()["n"]
    rows = c.execute(
        f"""SELECT a.id, a.url, a.title, a.title_en, a.summary, a.publisher, a.country, a.region,
                   a.language, a.kind, a.priority, a.published_at, a.score, a.severity, a.story_key,
                   a.categories, a.cves, a.entities, s.name AS source_name,
                   (SELECT count(*) FROM articles b WHERE b.story_key = a.story_key) AS copies
            FROM articles a JOIN sources s ON s.id = a.source_id
            WHERE {where} ORDER BY {order} LIMIT %s OFFSET %s""",
        args + [limit, offset]).fetchall()
    titles: dict[str, list[str]] = {}
    for r in rows:
        for x in r["cves"]:
            titles.setdefault(x, []).append(r["title"])
    info = cve_details(c, list(titles), titles)
    via = _via_company(p)
    for r in rows:
        r["cve_info"] = [info[x] for x in r["cves"] if x in info]
        r["via_company"] = via(r)
    return {"total": total, "items": rows}


def _via_company(p: dict):
    """For the article list under a country / region filter: the local watched company a row is about, when the
    row is listed only because of it (a foreign outlet); '' otherwise."""
    ccs, rgs = frozenset(_list(p.get("country") or "")), frozenset(_list(p.get("region") or ""))
    if not (ccs or rgs):
        return lambda r: ""
    ids = set(local_entities(ccs, rgs))
    names = {e["id"]: e["name"] for e in watchlist()}

    def via(r: dict) -> str:
        if (not ccs or r["country"] in ccs) and (not rgs or r["region"] in rgs):
            return ""
        return next((names[e] for e in r["entities"] if e in ids), "")
    return via


def has_previous_period(c, days: float) -> bool:
    """Was THOTH already collecting during the whole period before this one? Articles from before its first run are
    only what the sources still listed then, so a comparison with them would always show a large rise."""
    first = c.execute("SELECT min(fetched_at) AS t FROM articles").fetchone()["t"]
    return first is not None and first <= datetime.now(UTC) - timedelta(days=2 * days)


def overview(c, p: dict) -> dict:
    where, args = _filters(p, companies=True)
    pwhere, pargs = _filters(p, days_offset=days_of(p, 7), companies=True)
    cur = c.execute(
        f"""SELECT count(*) AS articles,
                   count(*) FILTER (WHERE a.score >= 8) AS high_priority,
                   count(*) FILTER (WHERE a.severity = 'critical') AS critical,
                   count(DISTINCT a.country) AS countries
            FROM articles a WHERE {where}""", args).fetchone()
    prev = None
    if has_previous_period(c, days_of(p, 7)):
        prev = c.execute(f"SELECT count(*) AS n FROM articles a WHERE {pwhere}", pargs).fetchone()["n"]
    kev_news = c.execute(
        f"""SELECT count(DISTINCT cve) AS n FROM articles a, unnest(a.cves) AS cve
            WHERE {where} AND cve IN (SELECT cve FROM kev)""", args).fetchone()["n"]
    src = c.execute(
        """SELECT count(*) AS total, count(*) FILTER (WHERE enabled) AS enabled,
                  count(*) FILTER (WHERE enabled AND last_status = 'ok') AS healthy
           FROM sources""").fetchone()
    last = c.execute("SELECT max(finished_at) AS t FROM collection_runs").fetchone()["t"]
    return {**cur, "previous": prev, "kev_cves_in_news": kev_news, "sources_total": src["total"],
            "sources_enabled": src["enabled"], "sources_healthy": src["healthy"], "last_run": last,
            "interval_minutes": max(5, int(os.environ.get("COLLECT_INTERVAL_MINUTES", 1440)))}


def timeline(c, p: dict) -> dict:
    where, args = _filters(p, companies=True)
    rows = c.execute(
        f"""SELECT to_char(a.published_at AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS day, cat AS category,
                   count(*) AS n
            FROM articles a, unnest(a.categories) AS cat WHERE {where}
            GROUP BY 1, 2 ORDER BY 1""", args).fetchall()
    return {"rows": rows}


def heatmap(c, p: dict) -> dict:
    where, args = _filters(p)
    rows = c.execute(
        f"""SELECT a.country, cat AS category, count(*) AS n
            FROM articles a, unnest(a.categories) AS cat WHERE {where} GROUP BY 1, 2""", args).fetchall()
    return {"rows": rows}


def countries(c, p: dict) -> dict:
    where, args = _filters(p)
    rows = c.execute(
        f"""SELECT a.country, min(a.region) AS region, count(*) AS n,
                   round(avg(a.score)::numeric, 1)::float AS avg_score,
                   count(*) FILTER (WHERE a.score >= 8) AS high
            FROM articles a WHERE {where} GROUP BY a.country ORDER BY n DESC""", args).fetchall()
    return {"rows": [r | {"name": COUNTRY_NAMES.get(r["country"], r["country"])} for r in rows]}


# How many CVEs of each severity the dashboard gets. Each has its own places, so a long range full of critical
# CVEs does not push the medium and high ones out. Exploited ones get the most: they are the ones to patch first.
CVE_LANE_LIMITS = {"kev": 200, "crit": 60, "high": 60, "rest": 60}


def cve_lane(r: dict) -> str:
    """The dashboard's severity group: exploited, CVSS 9+, CVSS 7 to 8.9, and the rest (lower or not scored yet)."""
    score = r["cvss_score"] or 0
    return "kev" if r["in_kev"] else "crit" if score >= 9 else "high" if score >= 7 else "rest"


def shortlist(rows: list[dict]) -> list[dict]:
    """The most reported CVEs of every severity group."""
    out = []
    for lane, limit in CVE_LANE_LIMITS.items():
        group = [r for r in rows if cve_lane(r) == lane]
        group.sort(key=lambda r: (r["mentions"], r["cvss_score"] or 0, r["last_seen"]), reverse=True)
        out += group[:limit]
    return out


def cve_counts(rows: list[dict], now: datetime) -> dict[str, int]:
    """Totals over every CVE in the range, not only the ones in the shortlist."""
    counts = dict.fromkeys(CVE_LANE_LIMITS, 0) | {"ransomware": 0, "new": 0}
    for r in rows:
        counts[cve_lane(r)] += 1
        counts["ransomware"] += r["ransomware_use"] == "Known"
        counts["new"] += now - r["first_seen"] < timedelta(days=2)
    return counts


def cves(c, p: dict) -> dict:
    """CVEs in the news. With a country filter: CVEs reported in that country's news (or in reports about a watched
    company based there), or in products made by vendors based there (each row says which: `here` = news | vendor |
    both). The Company filter (or a search for a watched company) keeps the CVEs in its reports plus those in its
    own products (vendor linked to it in vendors.toml)."""
    only = set(_list(p["country"])) if p.get("country") else set()
    company = company_of(p)
    where, args = _filters({**p, "country": "" if only else p.get("country", ""), "q": "" if company else p.get("q", ""),
                            "company": ""})
    wide = bool(only or company)
    rows = c.execute(
        f"""SELECT x.cve, count(DISTINCT a.id) AS mentions, count(DISTINCT a.country) AS countries,
                   string_agg(DISTINCT a.country, ',') AS country_list, max(a.published_at) AS last_seen,
                   min(a.published_at) AS first_seen,
                   (array_agg(a.title ORDER BY a.score DESC, a.published_at DESC))[1] AS top_title,
                   (array_agg(a.url ORDER BY a.score DESC, a.published_at DESC))[1] AS top_url,
                   (array_agg(coalesce(a.publisher, '') ORDER BY a.score DESC, a.published_at DESC))[1] AS top_outlet,
                   (array_agg(a.title ORDER BY a.score DESC, a.published_at DESC))[1:5] AS titles,
                   max(m.cpe_vendors) AS cpe_vendors, max(m.cpe_products) AS cpe_products,
                   k.vendor, k.product, k.name AS kev_name, k.ransomware_use, k.date_added AS kev_added,
                   k.due_date AS kev_due, (k.cve IS NOT NULL) AS in_kev, m.cvss_score, m.severity AS cvss_severity,
                   m.nvd_status, m.description,
                   bool_or(a.entities @> %s::text[]) AS in_company,
                   bool_or(a.entities && %s::text[]) AS about_local
            FROM articles a, unnest(a.cves) AS x(cve)
            LEFT JOIN kev k ON k.cve = x.cve
            LEFT JOIN cve_meta m ON m.cve = x.cve
            WHERE {where}
            GROUP BY x.cve, k.cve, k.vendor, k.product, k.name, k.ransomware_use, k.date_added, k.due_date,
                     m.cvss_score, m.severity, m.nvd_status, m.description
            ORDER BY in_kev DESC, m.cvss_score DESC NULLS LAST, mentions DESC, last_seen DESC LIMIT %s""",
        [[company or ""], list(local_entities(frozenset(only))) if only else []] + args
        + [10000]).fetchall()  # all of them feed the totals and the per-country vendor summary
    total = None if wide else c.execute(
        f"SELECT count(DISTINCT x.cve) AS n FROM articles a, unnest(a.cves) AS x(cve) WHERE {where}", args).fetchone()["n"]
    ents = {e["id"]: e["name"] for e in watchlist()}
    by_country: dict[str, dict] = {}
    kept = []
    for r in rows:
        # the vendor from the whole NVD description (Jira's CVE-2026-21606 names Atlassian after 320 characters),
        # like cve_details(); the row carries the first 320 characters only
        v = resolve_vendor(r["vendor"], r.pop("cpe_vendors"), r["description"], r.pop("titles"))
        r["description"] = (r["description"] or "")[:320] or None
        r.update(vendor_name=v["name"], vendor_country=v["country"], vendor_via=v["via"],
                 entity=v["entity"], entity_name=ents.get(v["entity"], ""))
        if company and not (r["in_company"] or v["entity"] == company):
            continue
        if only:
            # news: reported by the country's outlets, or in reports about a watched company based there
            news = bool(only & set((r["country_list"] or "").split(","))) or r["about_local"]
            made = v["country"] in only
            if not (news or made):
                continue
            r["here"] = "both" if news and made else "news" if news else "vendor"
        kept.append(r)
    rows = shortlist(kept)
    if wide:
        total = len(kept)
    for r in rows:
        r.pop("in_company")
        r.pop("about_local")
        if not r["product"]:
            r["product"] = ((r.pop("cpe_products") or [None])[0] or "").replace("_", " ") or None
        else:
            r.pop("cpe_products")
    for r in kept:  # the summary counts every CVE in scope, not only those listed
        k = r["vendor_country"] or "?"  # this row's vendor (not the loop variable of the resolve pass)
        b = by_country.setdefault(k, {"country": k, "name": COUNTRY_NAMES.get(k, "Open source" if k == "OSS" else
                                                                         "Vendor not identified"),
                                      "cves": 0, "exploited": 0, "critical": 0, "vendors": {}, "rows": []})
        b["rows"].append(r)
        b["cves"] += 1
        b["exploited"] += int(bool(r["in_kev"]))
        b["critical"] += int((r["cvss_score"] or 0) >= 9)
        if r["vendor_name"]:
            b["vendors"][r["vendor_name"]] = b["vendors"].get(r["vendor_name"], 0) + 1
    countries = sorted(by_country.values(), key=lambda b: (b["country"] == "?", -b["exploited"], -b["cves"]))
    now = datetime.now(UTC)
    for b in countries:
        b["counts"] = cve_counts(b.pop("rows"), now)
        b["vendors"] = [{"name": n, "cves": k} for n, k in sorted(b["vendors"].items(), key=lambda x: -x[1])[:6]]
    scope = {"news": sum(1 for r in kept if r.get("here") in ("news", "both")),
             "vendor": sum(1 for r in kept if r.get("here") in ("vendor", "both"))} if only else None
    return {"rows": rows, "total": total, "counts": cve_counts(kept, now), "vendor_countries": countries,
            "scope": scope}


def keywords(c, p: dict) -> dict:
    """Top keywords in this window vs the previous window of equal length (`prev` is None when there is none)."""
    where, args = _filters(p, companies=True)
    pwhere, pargs = _filters(p, days_offset=days_of(p, 7), companies=True)
    cur = c.execute(f"""SELECT kw, count(*) AS n FROM articles a, unnest(a.keywords) kw
                        WHERE {where} GROUP BY kw ORDER BY n DESC, kw LIMIT 30""", args).fetchall()
    if not has_previous_period(c, days_of(p, 7)):
        return {"rows": [{"keyword": r["kw"], "n": r["n"], "prev": None} for r in cur]}
    prev = {r["kw"]: r["n"] for r in c.execute(
        f"""SELECT kw, count(*) AS n FROM articles a, unnest(a.keywords) kw
            WHERE {pwhere} AND kw = ANY(%s) GROUP BY kw""", pargs + [[r["kw"] for r in cur]])}
    return {"rows": [{"keyword": r["kw"], "n": r["n"], "prev": prev.get(r["kw"], 0)} for r in cur]}


def pulse(c, p: dict) -> dict:
    """Data for the live views: volume per time bucket, severity per topic and per country, and
    links between countries that report the same CVE or the same story (drawn as arcs on the globe)."""
    where, args = _filters(p)
    days = days_of(p, 7)
    minutes = 15 if days <= 1 else 60 if days <= 7 else 240 if days <= 30 else 720
    buckets = c.execute(
        f"""SELECT date_bin(make_interval(mins => %s), a.published_at, TIMESTAMPTZ '2000-01-01 00:00+00') AS t,
                   count(*) AS n, count(*) FILTER (WHERE a.score >= 8) AS high,
                   count(*) FILTER (WHERE a.severity = 'critical') AS critical
            FROM articles a WHERE {where} GROUP BY 1 ORDER BY 1""", [minutes] + args).fetchall()
    severity = {r["severity"]: r["n"] for r in c.execute(
        f"SELECT a.severity, count(*) AS n FROM articles a WHERE {where} GROUP BY 1", args)}
    topics = c.execute(
        f"""SELECT cat AS category, count(*) AS n,
                   count(*) FILTER (WHERE a.severity = 'critical') AS critical,
                   count(*) FILTER (WHERE a.severity = 'high') AS high
            FROM articles a, unnest(a.categories) AS cat WHERE {where} GROUP BY 1 ORDER BY n DESC""",
        args).fetchall()
    countries = c.execute(
        f"""SELECT a.country, count(*) AS n, count(*) FILTER (WHERE a.severity = 'critical') AS critical,
                   count(*) FILTER (WHERE a.severity = 'high') AS high
            FROM articles a WHERE {where} GROUP BY 1 ORDER BY n DESC""", args).fetchall()
    links = c.execute(
        f"""WITH x AS (SELECT DISTINCT a.country, k
                       FROM articles a, unnest(a.cves || ARRAY['story:' || a.story_key]) AS k
                       WHERE {where} AND a.country <> 'INT')
            SELECT x1.country AS a, x2.country AS b, count(*) AS n
            FROM x x1 JOIN x x2 ON x1.k = x2.k AND x1.country < x2.country
            GROUP BY 1, 2 ORDER BY n DESC LIMIT 40""", args).fetchall()
    return {"bucket_minutes": minutes, "buckets": buckets, "severity": severity, "topics": topics,
            "countries": [r | {"name": COUNTRY_NAMES.get(r["country"], r["country"])} for r in countries],
            "links": links}


def sources(c, p: dict) -> dict:
    rows = c.execute(
        """SELECT s.*, coalesce(n.recent, 0) AS recent
           FROM sources s
           LEFT JOIN (SELECT source_id, count(*) AS recent FROM articles
                      WHERE published_at >= now() - make_interval(secs => %s) GROUP BY source_id) n ON n.source_id = s.id
           WHERE (%s::text[] IS NULL OR s.country = ANY(%s)) AND (%s::text[] IS NULL OR s.region = ANY(%s))
           ORDER BY s.country, s.priority, s.name""",
        [days_of(p, 7) * 86400, cc := (_list(p["country"]) if p.get("country") else None), cc,
         rg := (_list(p["region"]) if p.get("region") else None), rg]).fetchall()
    return {"rows": rows}


# ---------- watchlist incidents ----------
INCIDENT_TOPICS = {"breach", "ransomware", "cyberattack", "malware", "fraud", "identity", "vulnerability", "ot"}
# An incident needs at least one report of an actual attack. "vulnerability" and "ot" alone are advisories or
# patch news (e.g. CISA ICS advisories for Siemens products), even from a CERT.
CORE_TOPICS = {"breach", "ransomware", "cyberattack", "malware"}
TIER = {"gov": 0, "cert": 0, "news": 1, "research": 1, "vendor": 1, "community": 1, "tech": 2, "investigative": 2,
        "mainstream": 3}
TIER_LABEL = ["Official", "Security press & research", "Tech & investigative media", "National media"]
FILING_TYPES = {"mops": "the Taiwan stock exchange", "edgar": "the US SEC", "dart": "Korea's FSS (DART)",
                "tdnet": "the Tokyo Stock Exchange (TDnet)"}
# Japanese timely disclosures arrive as Nikkei 会社情報DIGITAL headlines (via Google News), e.g.
# "ニトリホールディングス[9843]：当社システムへの不正アクセスによる…お知らせ 2026年11月9日(適時開示)". An incident
# notice (not a product launch or an earnings note) is the company's own filing.
TDNET = re.compile(r"^(?P<name>[^\[\]：:]{2,40})\[(?P<code>[0-9][0-9A-Z]{3})\]：.*適時開示")
TDNET_INCIDENT = re.compile(r"不正アクセス|サイバー攻撃|ランサムウェア|漏え?い|漏洩|流出|情報セキュリティ(?:インシデント|事案)")
TDNET_NOTICE = re.compile(r"お知らせ|お詫び|ご報告|について|最終報|第[一二三四五六七八九十0-9０-９]+報|続報")
# A new security officer is governance, not an attack (MOPS "資訊安全主管異動").
FILING_NOT_INCIDENT = re.compile(r"主管異動|資安長異動|資訊安全.{0,4}主管.{0,4}異動")
FILER_TICKER = re.compile(r"[(（](\d{4,6})[)）]")
# Headlines about a company's own security products, research, forecasts or awards: they mention attacks but are
# not an attack on the company (Hitachi launching a monitoring technology, a "hackathon" 黑客松, an award). Korean broker notes
# on who gains from hacking fears (수혜 beneficiary, 목표가 price target) are the same.
NOT_INCIDENT = re.compile(r"提供開始|を開発|技術開発|受賞|アワード|予測|セミナー|ウェビナー|構想を発表|預測|预测|黑客松|駭客松|"
                          r"hackathon|award|forecast|predict|webinar|partnership|"
                          r"출시|수상|전망|협약|수혜|목표가|인증 ?획득|실증|(?<![A-Za-z])MOU(?![A-Za-z])|세미나|칼럼|컬럼|인터뷰|기고|콘퍼런스|컨퍼런스|포럼|전략|"
                          r"インタビュー|寄稿|コラム|講演|專訪|专访|論壇|论坛|interview|column|op-ed|conference|"
                          # a denial is not an incident: "SingNet e-mail disrupted …; no cyberattack: Singtel"
                          r"\bno (?:signs? of |evidence of |indication of )?(?:an? )?cyber ?-?attack|"
                          r"\bnot (?:an? |caused by (?:an? )?)?cyber ?-?attack|ruled out (?:an? )?cyber|\bno (?:hacking|malicious)|"
                          r"bukan (?:akibat )?serangan siber|攻擊能力|攻击能力", re.I)
# Something happened to the company: at least one headline must say so (press-only incidents), so commentary such
# as an executive saying "AI hacking is a cyber pandemic" is not an incident at that company.
VICTIM = re.compile(r"breach|hack(?:ed|ers? (?:hit|target|breach|stole|claim))|attack(?:ed)?\b|ransomware|leak|compromis|"
                    r"stolen|exposed|outage|incident|intrusion|extort|victim|unauthori[sz]ed|disrupt|"
                    r"不正アクセス|漏えい|漏洩|流出|攻撃を受け|サイバー攻撃|被害|ランサム|障害|停止|"
                    r"遭駭|遭骇|遭駭客|遭黑客|外洩|外泄|洩漏|泄露|洩露|攻擊|攻击|入侵|勒索|駭客|黑客|資安事件|资安事件|个资|個資|"
                    r"유출|피해|해킹 ?(?:사고|공격|당|에|으로|피해)|해킹당|뚫|침해|랜섬웨어|공격|사고|"
                    r"serangan|bocor|kebocoran|diretas|peretas|digodam|penggodam|dibobol|bobol|diserang|ceroboh|tebusan|"
                    r"tấn công|rò rỉ|lộ lọt|lộ dữ liệu|đánh cắp|xâm nhập|tống tiền|na-hack|nahack|tagas|"
                    r"ถูกแฮก|ถูกแฮ็ก|โดนแฮก|โดนแฮ็ก|รั่วไหล|ข้อมูลหลุด|เรียกค่าไถ่|โจมตี|"
                    r"泄漏|網攻|网攻|竊取|窃取|盜取|盗取|被盜|被盗|被黑|未經授權|未经授权|異常存取|"
                    r"Cyberangriff|Datenleck|cyberattaque|fuite|ciberataque|filtración|violación", re.I)
# A flaw in a vendor's product (exploited at its customers) is not an incident at the vendor: for watchlist companies
# linked to a CVE vendor in vendors.toml, a report with CVEs or flaw wording does not count as an attack on them.
PRODUCT_FLAW = re.compile(r"CVE-\d|flaw|vulnerab|zero-day|0-day|exploit|patch|脆弱性|漏洞|弱點|취약점|güvenlik açığı|"
                          r"уязвим|podatno|ievainojam|server|gateway|firewall|appliance|VPN|サーバ|ゲートウェイ|伺服器|服务器|"
                          r"防火牆|防火墙|設備|设备|閘道|网关|PLC|сервер|서버|장비", re.I)


@lru_cache(maxsize=1)
def _vendor_entities() -> frozenset:
    return frozenset(v["entity"] for v in vendor_list() if v["entity"])


GAP = timedelta(days=4)  # reports further apart than this start a new incident
# The Cards view lists every card; the 3D view draws the first INC_LANES (app.js). The cap only guards the payload:
# a newest-first cap of 40 once hid a confirmed 37-outlet breach (TSMC, Nov 2026) at rank 95.
MAX_INCIDENTS = 1000
LEVEL_RANK = {"filing": 0, "official": 1, "confirmed": 2, "corroborated": 3, "claimed": 4, "reported": 5}
CONFIRMED = re.compile(r"證實|证实|確認|确认|首度回應|回應|回应|聲明|声明|発表|認め|확인|confirm|acknowledg|xác nhận|confirmó|"
                       r"confirma|bestätigt|επιβεβαιώνει|potwierdz|подтверд", re.I)
# A listed company disclosing its own incident (often relayed from a stock-exchange notice by one business outlet):
# one report is enough to list it, at "reported" confidence.
DISCLOSED = re.compile(r"\breports?\b|\bflag(?:s|ged)?\b|disclos|announc|notif|confirm|acknowledg|says|said|"
                       r"يعلن|تعلن|أعلن|يكشف|تكشف|إفصاح|أفصح|تؤكد|يؤكد|açıkla|duyurdu|doğruladı|"
                       r"מודיע|הודיע|发布公告|公告|發布重訊|重訊|適時開示|공시", re.I)
LEAK_SITE = "ransomware_intelligence"  # source intel of leak-site trackers (ransomware.live)
CLAIMED = re.compile(r"聲稱|声称|宣稱|宣称|揚言|嗆|暗網|暗网|claim|threat|dark web|leak site|主張|주장|tuyên bố|reivindic", re.I)


OUTLET_ALIASES = {"it chosun": "it조선", "zdnet korea": "지디넷코리아"}  # same outlet, English name


def _outlet_key(name: str) -> str:
    """'iThome 資安' and 'iThome', or 'X (Google News)' and 'X', are one outlet."""
    k = re.sub(r"\s*[(（][^)）]*[)）]|\s+from\s+.*$", "", name or "", flags=re.I)
    k = re.sub(r"\s+(資安|资安|security|news|新聞網|新闻网)$", "", k.strip(), flags=re.I)
    m = re.fullmatch(r"(\S*[^\x00-\x7f]\S*)\s+[A-Za-z][\w .&-]*", k)  # '데일리시큐 Dailysecu' -> '데일리시큐'
    if m:
        k = m.group(1)
    k = k.casefold()
    return OUTLET_ALIASES.get(k, k)


def _confidence(rows: list[dict]) -> tuple[str, str]:
    filed = [r["source_type"] for r in rows if r["source_type"] in FILING_TYPES]
    if filed:
        return "filing", f"Confirmed: company filing with {FILING_TYPES[filed[0]]}"
    if any(r["kind"] in ("gov", "cert") for r in rows):
        return "official", "Reported by an official source"
    outlets = {_outlet_key(r["publisher"] or r["source_name"]) for r in rows}
    press = any(TIER.get(r["kind"], 3) == 1 for r in rows)
    if sum(1 for r in rows if CONFIRMED.search(r["title"])) >= 2 or (press and any(CONFIRMED.search(r["title"]) for r in rows)):
        return "confirmed", "Company confirmed (per press reports)"
    if len(outlets) >= 3 and press:
        return "corroborated", f"Corroborated by {len(outlets)} outlets incl. security press"
    if any(r["source_intel"] == LEAK_SITE for r in rows):
        return "claimed", "Posted on a ransomware leak site, not confirmed yet"
    if any(CLAIMED.search(r["title"]) for r in rows):
        return "claimed", "Attacker claim, not confirmed yet"
    return "reported", "Single or few reports"


VERIFIED = {"filing", "official", "confirmed"}


def _significance(i: dict) -> tuple:
    """Biggest first: verified incidents (filed, official or company-confirmed) before unverified ones, then by how
    many outlets covered them, then confidence level, reports and recency. Outlets come before the exact level so a
    one-source stock-exchange filing does not outrank a company-confirmed breach covered by 37 outlets."""
    return (i["level"] not in VERIFIED, -i["outlets"], LEVEL_RANK[i["level"]], -i["reports"],
            -i["last_seen"].timestamp())


def one_card_per_company(incidents: list[dict]) -> list[dict]:
    """One card per company, led by its most significant incident in the range (a confirmed breach, not a later
    roundup that names the company); its other incidents are listed on the card, newest first. Cards are ranked
    by the significance of their lead incident."""
    cards: dict[str, dict] = {}
    for inc in sorted(incidents, key=_significance):
        card = cards.setdefault(inc["entity"]["id"], {**inc, "others": []})
        if card["first_seen"] != inc["first_seen"]:
            card["others"].append({"first_seen": inc["first_seen"], "last_seen": inc["last_seen"],
                                   "reports": inc["reports"], "level": inc["level"], "headline": inc["headline"],
                                   "headline_url": inc["headline_url"]})
    for card in cards.values():
        card["others"].sort(key=lambda o: o["first_seen"], reverse=True)
    return list(cards.values())


def _actors_named(rows: list[dict]) -> list[dict]:
    names = {a["id"]: a["name"] for a in actor_list()}
    n: dict[str, int] = {}
    for r in rows:
        for a in r.get("actors") or ():
            n[a] = n.get(a, 0) + 1
    return [{"id": a, "name": names.get(a, a), "reports": k} for a, k in sorted(n.items(), key=lambda x: -x[1])]


LEAK_VICTIM = re.compile(r"(?:ransomware group claims (.+) on its leak site|has just published a new victim\s*:\s*(.+))$")
LEAK_GROUP = re.compile(r"^\W*(.+?) has just published a new victim", re.I)


def actors(c, p: dict) -> dict:
    """Ransomware groups (config/actors.toml) in the filtered range: leak-site claims (unverified: a group posting a
    victim) and news reports naming the group, the victims' countries and latest victims. The place filter is the
    victim's country for claims (ransomware.live per-country sources) and the outlet's for news. Claims by groups
    not in actors.toml are counted under `unlisted`, so a group worth adding shows up."""
    where, args = _filters({**p, "actor": ""}, companies=True)
    rows = c.execute(
        f"""SELECT a.actors, (s.intel = %s) AS claim, a.country, a.title, a.url, a.published_at, a.entities
            FROM articles a JOIN sources s ON s.id = a.source_id
            WHERE {where} AND (a.actors <> '{{}}' OR s.intel = %s)
            ORDER BY a.published_at DESC""", [LEAK_SITE, *args, LEAK_SITE]).fetchall()
    known = {a["id"]: a for a in actor_list()}
    out = {aid: {"id": aid, "name": a["name"], "note": a["note"], "claims": 0, "news": 0, "countries": {},
                 "victims": [], "last_seen": None} for aid, a in known.items()}
    unlisted: dict[str, int] = {}
    claims = news = 0
    for r in rows:
        m = LEAK_VICTIM.search(r["title"] or "")
        if r["claim"] and m:
            claims += 1
            if not r["actors"]:
                g = LEAK_GROUP.match(r["title"]) or re.match(r"^(.+?) ransomware group claims", r["title"])
                if g:
                    unlisted[g.group(1)] = unlisted.get(g.group(1), 0) + 1
        elif r["actors"]:
            news += 1
        for aid in r["actors"]:
            if aid not in out:
                continue
            x = out[aid]
            x["last_seen"] = x["last_seen"] or r["published_at"]
            if r["claim"] and m:
                x["claims"] += 1
                if r["country"] != "INT":
                    x["countries"][r["country"]] = x["countries"].get(r["country"], 0) + 1
                if len(x["victims"]) < 6:
                    x["victims"].append({"name": (m.group(1) or m.group(2)).strip(), "country": r["country"],
                                         "url": r["url"], "published_at": r["published_at"],
                                         "entities": r["entities"]})
            else:
                x["news"] += 1
    groups = sorted((x for x in out.values() if x["claims"] or x["news"]),
                    key=lambda x: (-x["claims"] - x["news"], x["name"]))
    for x in groups:
        x["countries"] = dict(sorted(x["countries"].items(), key=lambda kv: -kv[1]))
    # ransomware incidents at watched companies, by the incident cards' own confidence (watch()): confirmed
    # (filing, official, company-confirmed) vs only claimed by a group vs reported by the press without either
    inc = [i for i in watch(c, {**p, "actor": ""})["incidents"] if "ransomware" in i["topics"]]
    incidents = {"confirmed": sum(i["level"] in VERIFIED for i in inc),
                 "claimed": sum(i["level"] == "claimed" for i in inc),
                 "reported": sum(i["level"] in ("reported", "corroborated") for i in inc)}
    return {"days": days_of(p, 7), "claims": claims, "news": news, "groups": groups, "incidents": incidents,
            "unlisted": [{"name": k, "claims": v} for k, v in sorted(unlisted.items(), key=lambda kv: -kv[1])[:12]],
            "all": [{"id": a["id"], "name": a["name"]} for a in actor_list()],
            # victim countries' regions and names, for the 3D view (countries grouped by region)
            "places": {cc: {"region": REGIONS.get(cc, "Other"), "name": COUNTRY_NAMES.get(cc, cc)}
                       for cc in {cc for g in groups for cc in g["countries"]}}}


def watch(c, p: dict) -> dict:
    """Security incidents at watched companies: reports grouped per company and time, confidence, trusted sources."""
    days = days_of(p, 7)
    ents = {e["id"]: e for e in watchlist()}
    rows = c.execute(
        """SELECT a.id, a.url, a.title, a.title_en, a.publisher, a.country, a.region, a.language, a.kind, a.priority, a.score,
                  a.severity, a.categories, a.entities, a.actors, a.cves, a.published_at, a.story_key, s.name AS source_name,
                  s.type AS source_type, s.intel AS source_intel
           FROM articles a JOIN sources s ON s.id = a.source_id
           WHERE (a.entities <> '{}' OR s.type = ANY(%s) OR a.title LIKE '%%(適時開示)%%')
             AND a.published_at >= now() - make_interval(secs => %s)
           ORDER BY a.published_at""", [list(FILING_TYPES), days * 86400]).fetchall()
    per: dict[str, list[list[dict]]] = {}
    for r in rows:
        td = TDNET.search(r["title"] or "")
        if td:
            if TDNET_INCIDENT.search(r["title"]) and TDNET_NOTICE.search(r["title"]):
                r["source_type"] = "tdnet"  # the company's own incident notice: a filing
            elif not r["entities"]:
                continue  # an untagged 適時開示 that is not an incident notice (earnings, a product)
        if r["source_type"] in FILING_TYPES and FILING_NOT_INCIDENT.search(r["title"]):
            continue  # a new security officer, not an attack
        if not (set(r["categories"]) & INCIDENT_TOPICS or r["kind"] in ("gov", "cert") or r["source_type"] == "tdnet"):
            continue
        if r["source_intel"] == "vendor_psirt" or r["source_type"] == "kev":
            continue  # a product advisory (or a CISA KEV entry) names the vendor whose product is affected, not a victim
        eids = list(r["entities"])
        if r["source_type"] in FILING_TYPES:
            # The filer is the victim: it gets its own card even when the filing also names a watched company (its
            # vendor, e.g. the Cyberbiz e-shop platform named in eight retailers' MOPS filings in Nov 2026).
            if r["source_type"] == "tdnet":
                name, tk = unicodedata.normalize("NFKC", td["name"]), td["code"]
            else:
                name = (r["publisher"] or r["source_name"]).split(" via ")[0]
                m = FILER_TICKER.search(r["title"])
                tk = m.group(1) if m else ""
            if not any((tk and ents.get(e, {}).get("ticker") == tk) or name in ents.get(e, {}).get("aliases", ())
                       for e in eids):
                eid = "filer:" + name.casefold()
                ents.setdefault(eid, {"id": eid, "name": name, "aliases": [name], "country": r["country"],
                                      "ticker": tk, "sector": "", "unwatched": True})
                eids.append(eid)
        for eid in eids:
            if eid not in ents:
                continue
            groups = per.setdefault(eid, [])
            if groups and r["published_at"] - groups[-1][-1]["published_at"] <= GAP:
                groups[-1].append(r)
            else:
                groups.append([r])
    sev_rank = {"critical": 3, "high": 2, "medium": 1, "low": 0}
    incidents = []
    for eid, groups in per.items():
        for g in groups:
            outlets = {_outlet_key(r["publisher"] or r["source_name"]) for r in g}
            level, why = _confidence(g)
            def _about_attack(r, eid=eid):
                if r["source_type"] in FILING_TYPES:
                    return True
                if eid in _vendor_entities() and (r["cves"] or PRODUCT_FLAW.search(r["title"])):
                    return False  # its product's flaw, exploited elsewhere
                return bool(set(r["categories"]) & CORE_TOPICS) and not NOT_INCIDENT.search(r["title"]) and \
                    (eid.startswith("filer:") or eid in _matcher().find(r["title"]))
            attack = {r["id"]: _about_attack(r) for r in g}  # once per report: the alias matcher is the costly part

            def about_attack(r, attack=attack):
                return attack[r["id"]]
            attack_titles = len({r["title"] for r in g if attack[r["id"]]})
            if level != "filing" and not any(about_attack(r) for r in g):
                continue  # fraud-awareness, patch news, CERT advisories or a passing mention are not an incident there
            named = eid.startswith("filer:") or eid in _matcher().find(g[0]["title"])
            # one report is enough for a leak-site post naming the company, or a listed company disclosing its own
            # incident (e.g. Argaam relaying a Tadawul notice)
            single = any(about_attack(r) and VICTIM.search(r["title"]) and
                         (r["source_intel"] == LEAK_SITE or
                          # a listed company's own disclosure, or an unlisted one its outlet covered in 3+ headlines
                          ((ents[eid].get("ticker") or attack_titles >= 3)
                           and DISCLOSED.search(r["title"])))
                         for r in g)
            if single and level == "reported" and len(outlets) < 2:
                why = "Single report: listed company disclosed it"
            if len(outlets) < 2 and not (level in ("filing", "official") and named) and not single:
                continue  # one passing mention (e.g. a CERT daily digest) is not an incident yet
            # one entry per outlet, best first: lower tier, then English, then score
            home = ents[eid].get("country")  # prefer the company's local outlets: they break and follow the story first
            seen, sources = set(), []
            for r in sorted(g, key=lambda r: (TIER.get(r["kind"], 3), r["country"] != home, r["language"] != "en",
                                               -r["score"])):
                key = _outlet_key(r["publisher"] or r["source_name"])
                if key in seen:
                    continue
                seen.add(key)
                sources.append({"id": r["id"], "url": r["url"], "title": r["title"], "title_en": r["title_en"],
                                "outlet": r["publisher"] or r["source_name"], "kind": r["kind"],
                                "tier": TIER.get(r["kind"], 3), "language": r["language"], "country": r["country"],
                                "published_at": r["published_at"], "filing": r["source_type"] in FILING_TYPES,
                                "about_attack": about_attack(r), "leak": r["source_intel"] == LEAK_SITE})
            if level not in ("filing", "official") and not any(x["about_attack"] and VICTIM.search(x["title"]) for x in sources):
                continue  # commentary or defence stories that name the company: nothing happened to it
            if level not in ("filing", "official") and sum(x["about_attack"] for x in sources) < 2 and not single:
                continue  # press only: at least two outlets must report an attack (not a product story naming the company)
            # headline: a report about the attack itself (not a patch advisory that names the company), from a
            # trusted source, naming the company early in the title
            # a leak-site post leads only when no outlet reported the attack (it is the group's word)
            lead = sorted(sources, key=lambda x: (not x["about_attack"], x["leak"], x["tier"] > 1, x["country"] != home,
                                                  _alias_pos(x["title"], ents[eid]), x["tier"]))
            en = [x for x in lead if x["language"] == "en"]
            english = [x for x in en if x["about_attack"] and x["tier"] <= 1 and not x["leak"]] or \
                [x for x in en if x["about_attack"] and not x["leak"]] or \
                [x for x in lead if x["about_attack"] and not x["leak"]][:1] or \
                [x for x in en if x["about_attack"] and x["tier"] <= 1] or [x for x in en if x["about_attack"]] or \
                [x for x in en if x["tier"] <= 1] or en or lead
            topics: dict[str, int] = {}
            for r in g:
                for t in r["categories"]:
                    if t in INCIDENT_TOPICS:
                        topics[t] = topics.get(t, 0) + 1
            first = g[0]
            incidents.append({
                "_rows": g, "entity": ents[eid], "level": level, "confidence": why,
                "headline": english[0]["title"], "headline_outlet": english[0]["outlet"], "headline_url": english[0]["url"],
                "headline_language": english[0]["language"],
                "reports": len(g), "outlets": len(outlets), "languages": sorted({r["language"] for r in g}),
                "countries": len({r["country"] for r in g}),
                "first_seen": first["published_at"], "first_outlet": first["publisher"] or first["source_name"],
                "last_seen": g[-1]["published_at"],
                "topics": sorted(topics, key=lambda t: -topics[t]),
                # ransomware groups named in its reports, most named first (a claim or attribution, not proof)
                "actors": _actors_named(g),
                "severity": max((r["severity"] for r in g), key=lambda v: sev_rank.get(v, 0)),
                # one point per report (headline + link only), for the spread view
                "timeline": [{"t": r["published_at"], "tier": TIER.get(r["kind"], 3), "url": r["url"], "title": r["title"][:180],
                              "outlet": r["publisher"] or r["source_name"], "cc": r["country"], "lang": r["language"],
                              "filing": r["source_type"] in FILING_TYPES} for r in g],
                "tiers": [{"label": TIER_LABEL[i], "sources": [x for x in sources if x["tier"] == i][:6],
                           "more": max(0, sum(1 for x in sources if x["tier"] == i) - 6)}
                          for i in range(4) if any(x["tier"] == i for x in sources)],
            })
    # country / region filter: incidents at companies based there. Incidents elsewhere that the country's (region's)
    # news covered are listed separately ("covered"), so one local article does not make a foreign company's
    # incident look local.
    covered: list[dict] = []
    if p.get("country") or p.get("region"):
        ccs, rgs = set(_list(p.get("country") or "")), set(_list(p.get("region") or ""))

        def based(inc: dict) -> bool:  # based there, or operating there (watchlist `operating`)
            return in_place(inc["entity"], ccs, rgs)

        def local(r: dict) -> bool:
            return (not ccs or r["country"] in ccs) and (not rgs or r["region"] in rgs)
        by_co: dict[str, dict] = {}  # one line per company, even when it had several separate incidents
        for i in incidents:
            if not based(i) and any(local(r) for r in i["_rows"]):
                loc = [r for r in i["_rows"] if local(r)]
                cv = by_co.setdefault(i["entity"]["id"], {"entity": i["entity"], "level": i["level"], "reports": 0,
                                                          "local_reports": 0, "alias": i["entity"]["aliases"][0],
                                                          "outlets": set()})
                cv["reports"] += i["reports"]
                cv["local_reports"] += len(loc)
                cv["outlets"] |= {r["publisher"] or r["source_name"] for r in loc}
                cv.setdefault("actors", set()).update(a["id"] for a in i["actors"])
        covered = sorted(by_co.values(), key=lambda x: -x["local_reports"])
        for cv in covered:
            cv["outlets"] = sorted(cv["outlets"])[:4]
            cv["actors"] = sorted(cv.get("actors", ()))
        incidents = [i for i in incidents if based(i)]
        for i in incidents:  # matched through an operating country, not the home country: say where
            home = i["entity"].get("country", "")
            if not ((not ccs or home in ccs) and (not rgs or REGIONS.get(home) in rgs)):
                i["operates_in"] = [c for c in places_of(i["entity"])[1:]
                                    if (not ccs or c in ccs) and (not rgs or REGIONS.get(c) in rgs)]
    # intelligence filter: incidents with at least one report from that kind of source (e.g. an incident-response
    # write-up); vendor_psirt reports never join an incident, so that filter shows none
    if p.get("intel"):
        wanted_intel = set(_list(p["intel"]))
        incidents = [i for i in incidents if any(r["source_intel"] in wanted_intel for r in i["_rows"])]
        covered = [x for x in covered if x["entity"]["id"] in {i["entity"]["id"] for i in incidents}]
    # search box: a watched company's name keeps that company's incidents; other text keeps incidents whose
    # company name or report headlines contain it (the same rule as the article search)
    q = (p.get("q") or "").strip()
    picked = company_of({"company": p.get("company")}) if p.get("company") else None
    if p.get("actor"):  # the Group filter: incidents whose reports name that ransomware group
        incidents = [i for i in incidents if any(a["id"] == p["actor"] for a in i["actors"])]
        covered = [x for x in covered if p["actor"] in x.get("actors", ())]
    if picked:  # the Company filter
        incidents = [i for i in incidents if i["entity"]["id"] == picked]
        covered = [x for x in covered if x["entity"]["id"] == picked]
    if q:
        eid = entity_for(q)
        if eid:
            def wanted(i: dict) -> bool:
                return i["entity"]["id"] == eid
        else:
            hit = _search_hit(q)

            def wanted(i: dict) -> bool:
                e = i["entity"]
                return any(hit(t) for t in (e["name"], *e["aliases"])) or \
                    any(hit(r["title"]) or hit(r["title_en"]) for r in i["_rows"])
        incidents = [i for i in incidents if wanted(i)]
        covered = [x for x in covered if wanted({"entity": x["entity"], "_rows": []})]
    # CVEs: those named in the incident's own reports, plus CVEs in the company's own products in the news
    # (vendor linked to the watchlist entry in vendors.toml)
    vendor_cves: dict[str, set[str]] = {}
    window = c.execute(
        """SELECT x.cve, (array_agg(a.title ORDER BY a.score DESC, a.published_at DESC))[1:5] AS titles,
                  array_agg(DISTINCT e) FILTER (WHERE e IS NOT NULL) AS ents
           FROM articles a CROSS JOIN unnest(a.cves) AS x(cve) LEFT JOIN unnest(a.entities) AS e ON true
           WHERE a.published_at >= now() - make_interval(secs => %s) GROUP BY x.cve""", [days * 86400]).fetchall()
    # the same vendor resolution as the CVE panel (headlines included), so card, profile and panel agree
    allinfo = cve_details(c, [r["cve"] for r in window], {r["cve"]: r["titles"] for r in window})
    for x, d in allinfo.items():
        if d["entity"]:
            vendor_cves.setdefault(d["entity"], set()).add(x)
    for inc in incidents:
        own = {x for r in inc.pop("_rows") for x in r["cves"]}
        ids = own | vendor_cves.get(inc["entity"]["id"], set())
        info = [allinfo.get(x) or {"cve": x} for x in ids]
        for d in info:
            d["in_reports"] = d["cve"] in own
        inc["cves"] = sorted(info, key=lambda d: (not d.get("kev"), -(d.get("cvss") or 0)))[:8]
        inc["cve_count"] = len(ids)
    incidents = one_card_per_company(incidents)
    profile = None
    if picked:  # the picked company, even with no incident in the range: what the CVE panel will list for it
        e = ents.get(picked) or next(x for x in watchlist() if x["id"] == picked)
        mine = vendor_cves.get(picked, set()) | {r["cve"] for r in window if picked in (r["ents"] or ())}
        profile = {"entity": e, "cves": len(mine), "product_cves": len(vendor_cves.get(picked, ())),
                   "exploited": sum(1 for x in mine if allinfo.get(x, {}).get("kev"))}
    return {"watched": len(watchlist()), "days": days, "total": len(incidents), "incidents": incidents[:MAX_INCIDENTS],
            "company": profile,
            "covered": covered[:10],
            "watched_here": sum(1 for e in watchlist() if in_place(e, _list(p.get("country") or ""),
                                                                   _list(p.get("region") or "")))}


def article(c, article_id: int) -> dict | None:
    """One article with its CVE details and the same story from other sources."""
    a = c.execute("""SELECT a.*, s.name AS source_name, s.url AS source_url FROM articles a
                     JOIN sources s ON s.id = a.source_id WHERE a.id = %s""", (article_id,)).fetchone()
    if not a:
        return None
    cves = c.execute(
        """SELECT x.cve, m.cvss_score, m.cvss_version, m.severity, m.vector, m.description, m.nvd_status,
                  (k.cve IS NOT NULL) AS in_kev, k.vendor, k.product, k.due_date, k.ransomware_use
           FROM unnest(%s::text[]) AS x(cve)
           LEFT JOIN cve_meta m ON m.cve = x.cve LEFT JOIN kev k ON k.cve = x.cve""", (a["cves"],)).fetchall()
    related = c.execute(
        """SELECT id, url, title, publisher, country, language, published_at FROM articles
           WHERE story_key = %s AND id <> %s ORDER BY published_at LIMIT 20""",
        (a["story_key"], article_id)).fetchall()
    return {"article": a, "cves": cves, "related": related}


def runs(c, p: dict) -> dict:
    rows = c.execute("""SELECT * FROM collection_runs ORDER BY started_at DESC LIMIT %s""",
                     [min(int(p.get("limit", 20)), 200)]).fetchall()
    return {"rows": rows}


def meta(c, cfg: Config) -> dict:
    present = [r["country"] for r in c.execute("SELECT DISTINCT country FROM sources ORDER BY country")]
    return {
        "categories": [{"id": x.id, "label": x.label, "weight": x.weight} for x in cfg.categories],
        "countries": [{"id": x, "name": COUNTRY_NAMES.get(x, x)} for x in present],
        "languages": sorted(cfg.keywords),
        "kinds": ["gov", "cert", "news", "mainstream", "vendor", "community"],
        "intel": [{"id": k, "label": v} for k, v in INTEL.items()],
        "actors": [{"id": a["id"], "name": a["name"]} for a in cfg.actors],  # ransomware groups, Group filter
        # only subregions with at least one source country; the dashboard filters by their member countries
        "subregions": [{"name": n, "countries": [x for x in cs if x in present]} for n, cs in SUBREGIONS.items()
                       if any(x in present for x in cs)],
        # blocs; one with the same countries as a subregion (GCC) is left to the subregion entry
        "political_regions": [{"name": n, "countries": [x for x in cs if x in present]}
                              for n, cs in POLITICAL_REGIONS.items() if any(x in present for x in cs)
                              and not any(set(cs) == set(sub) for sub in SUBREGIONS.values())],
    }


def metrics(c) -> str:
    """Prometheus text exposition (no client library needed)."""
    out: list[str] = []

    def gauge(name: str, help_: str, samples) -> None:
        out.append(f"# HELP {name} {help_}")
        out.append(f"# TYPE {name} gauge")
        for labels, value in samples:
            lbl = ",".join(f'{k}="{v}"' for k, v in labels.items())
            out.append(f"{name}{{{lbl}}} {value}" if lbl else f"{name} {value}")

    a = c.execute("""SELECT count(*) AS total,
                            count(*) FILTER (WHERE published_at >= now() - interval '24 hours') AS day
                     FROM articles""").fetchone()
    gauge("cybernews_articles_total", "Stored articles.", [({}, a["total"])])
    gauge("cybernews_articles_24h", "Articles published in the last 24 hours.", [({}, a["day"])])
    sev = c.execute("""SELECT severity, count(*) AS n FROM articles
                       WHERE published_at >= now() - interval '7 days' GROUP BY severity""").fetchall()
    gauge("cybernews_articles_7d", "Articles in the last 7 days by severity.",
          [({"severity": r["severity"]}, r["n"]) for r in sev])
    src = c.execute("""SELECT id, country, kind, enabled, last_status, consecutive_failures, last_duration_ms,
                              extract(epoch FROM last_success_at)::bigint AS last_ok,
                              (next_attempt_at > now()) AS backing_off
                       FROM sources WHERE enabled""").fetchall()
    gauge("cybernews_source_up", "1 if the source's last fetch succeeded.",
          [({"source": r["id"], "country": r["country"], "kind": r["kind"]}, int(r["last_status"] in ("ok", "empty")))
           for r in src])
    gauge("cybernews_source_consecutive_failures", "Consecutive failed fetches per source.",
          [({"source": r["id"]}, r["consecutive_failures"]) for r in src])
    gauge("cybernews_source_last_success_timestamp_seconds", "Last successful fetch per source.",
          [({"source": r["id"]}, r["last_ok"] or 0) for r in src])
    gauge("cybernews_sources_backing_off", "Sources skipped by the circuit breaker.",
          [({}, sum(1 for r in src if r["backing_off"]))])
    run = c.execute("""SELECT extract(epoch FROM finished_at)::bigint AS t,
                              extract(epoch FROM finished_at - started_at) AS secs,
                              items_new, ok, failed, not_modified, cves_enriched
                       FROM collection_runs WHERE finished_at IS NOT NULL
                       ORDER BY finished_at DESC LIMIT 1""").fetchone() or {}
    gauge("cybernews_last_collection_timestamp_seconds", "End of the last collection run.", [({}, run.get("t") or 0)])
    gauge("cybernews_last_collection_duration_seconds", "Duration of the last collection run.",
          [({}, round(run.get("secs") or 0, 1))])
    for key in ("items_new", "ok", "failed", "not_modified", "cves_enriched"):
        gauge(f"cybernews_last_collection_{key}", f"Last collection run: {key}.", [({}, run.get(key) or 0)])
    cv = c.execute("SELECT coalesce(severity,'UNSCORED') AS s, count(*) AS n FROM cve_meta GROUP BY 1").fetchall()
    gauge("cybernews_cves_by_severity", "CVEs seen in the news, by NVD severity.",
          [({"severity": r["s"]}, r["n"]) for r in cv])
    return "\n".join(out) + "\n"
