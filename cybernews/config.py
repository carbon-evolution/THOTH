"""Load settings, categories, keyword dictionaries and the source registry (TOML)."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"

VALID_TYPES = {"rss", "html", "gnews", "kev", "mops", "edgar", "dart", "ransomwarelive"}  # mops/edgar/dart: company incident filings
# gov = government agency, cert = national CERT/CSIRT, research = university / independent institute,
# vendor = security-company research, community = threat-intel community, news = cyber-specialist press,
# tech = technology / IT media, investigative = investigative / digital-rights media, mainstream = national media
VALID_KINDS = {"gov", "cert", "research", "vendor", "community", "news", "tech", "investigative", "mainstream"}

# Intelligence category (`intel` in the source files): what a specialist source publishes, so research is never read
# as a confirmed breach. Filing sources (mops, edgar, dart) are company_filing; other official sources (gov, cert)
# default to government_advisory. vendor_psirt items (product
# advisories and patches) never make or confirm a company incident.
INTEL = {
    "incident_response": "Incident response",          # investigations of real compromises
    "threat_research": "Threat research",              # malware, APTs, campaigns
    "ransomware_intelligence": "Ransomware intelligence",
    "vulnerability_research": "Vulnerability research",
    "vendor_psirt": "Vendor advisories (PSIRT)",       # product vulnerabilities and patches
    "threat_hunting": "Threat hunting",                # detection and attacker behaviour
    "government_advisory": "Government advisories",    # CISA, national CERTs, MS-ISAC
    "company_filing": "Company filings",               # stock-exchange / regulator incident disclosures
    "internet_observatory": "Internet observatory",    # internet-scale malicious infrastructure
}

# Country names and regions (APAC, Europe, Americas, Middle East, Africa, Global) live in countries.py.
from .countries import (  # noqa: E402,F401
    COUNTRY_NAMES,
    POLITICAL_REGIONS,
    REGIONS,
    SANCTIONS_SCREENING,
    SUBREGION_OF,
    SUBREGIONS,
    political_regions_of,
)

# Google News edition per keyword language, used when a gnews source gives no hl/gl.
GNEWS_EDITIONS = {
    "zh-Hant": ("zh-TW", "TW", "TW:zh-Hant"),
    "zh-Hans": ("zh-CN", "CN", "CN:zh-Hans"),
    "en": ("en-US", "US", "US:en"),
    "ja": ("ja", "JP", "JP:ja"),
    "ko": ("ko", "KR", "KR:ko"),
    "de": ("de", "DE", "DE:de"),
    "fr": ("fr", "FR", "FR:fr"),
    "es": ("es", "ES", "ES:es"),
    "he": ("he", "IL", "IL:he"),
    "ms": ("ms", "MY", "MY:ms"),
    "id": ("id", "ID", "ID:id"),
    "vi": ("vi", "VN", "VN:vi"),
    "th": ("th", "TH", "TH:th"),
    "hi": ("hi", "IN", "IN:hi"),
}


@dataclass
class Source:
    id: str
    name: str
    country: str
    language: str
    priority: int
    kind: str
    type: str
    url: str = ""
    site: str = ""
    query: str = ""
    hl: str = ""
    gl: str = ""
    link_pattern: str = ""
    date_pattern: str = ""
    dated_only: bool = False    # html: skip links without a date (index pages that also link help pages)
    archive: str = ""           # rss: paged history feed for `backfill`, "{start}" = 1-based item index (Blogger:
                                #   .../feeds/posts/default?orderby=published&max-results=150&start-index={start})
    timeout: float = 0          # seconds; 0 = collector default
    browser_ua: bool = False    # send a browser User-Agent (only for sites that refuse THOTH's own name)
    every_hours: int = 1        # fetch every N hours (spread by id), for low-volume sources
    filter: bool = False
    intel: str = ""             # intelligence category (INTEL); "" = general news
    focus: str = ""
    enabled: bool = True
    verified: bool = False
    file: str = ""

    @property
    def region(self) -> str:
        return REGIONS.get(self.country, "Other")

    @property
    def needs_filter(self) -> bool:
        # Mainstream and search-based sources are always keyword-filtered.
        return self.filter or self.kind == "mainstream" or self.type == "gnews"


@dataclass
class Category:
    id: str
    label: str
    weight: int = 1


@dataclass
class Config:
    settings: dict
    categories: list[Category]
    keywords: dict[str, dict[str, list[str]]]  # lang -> category -> terms
    sources: list[Source] = field(default_factory=list)
    watchlist: list[dict] = field(default_factory=list)  # companies to follow (config/watchlist.toml)
    actors: list[dict] = field(default_factory=list)  # ransomware groups (config/actors.toml)

    def path(self, rel: str) -> Path:
        return ROOT / rel

    @property
    def category_ids(self) -> list[str]:
        return [c.id for c in self.categories]


def _read(path: Path) -> dict:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def load_sources(errors: list[str] | None = None) -> list[Source]:
    errors = errors if errors is not None else []
    out: list[Source] = []
    seen: set[str] = set()
    for f in sorted((CONFIG / "sources").glob("*.toml")):
        if f.name.startswith("_"):
            continue
        for raw in _read(f).get("source", []):
            known = {k: v for k, v in raw.items() if k in Source.__dataclass_fields__}
            unknown = set(raw) - set(known)
            try:
                s = Source(**known, file=f.name)
            except TypeError as exc:
                errors.append(f"{f.name}: {raw.get('id', '?')}: {exc}")
                continue
            if unknown:
                errors.append(f"{f.name}: {s.id}: unknown fields {sorted(unknown)}")
            if s.id in seen:
                errors.append(f"{f.name}: duplicate id {s.id}")
                continue
            if s.type not in VALID_TYPES:
                errors.append(f"{f.name}: {s.id}: bad type {s.type!r}")
                continue
            if s.kind not in VALID_KINDS:
                errors.append(f"{f.name}: {s.id}: bad kind {s.kind!r}")
            if s.intel and s.intel not in INTEL:
                errors.append(f"{f.name}: {s.id}: bad intel {s.intel!r}")
            if not s.intel and s.type in ("mops", "edgar", "dart"):
                s.intel = "company_filing"
            elif not s.intel and s.kind in ("gov", "cert"):
                s.intel = "government_advisory"
            if s.type != "gnews" and not s.url:
                errors.append(f"{f.name}: {s.id}: url is required for type {s.type}")
                continue
            if s.archive and (s.type != "rss" or "{start}" not in s.archive):
                errors.append(f"{f.name}: {s.id}: archive needs type rss and a {{start}} placeholder")
            if s.type == "html" and not s.link_pattern:
                errors.append(f"{f.name}: {s.id}: html sources need link_pattern")
                continue
            seen.add(s.id)
            out.append(s)
    return out


def load_watchlist(errors: list[str] | None = None) -> list[dict]:
    """Watched companies: id, name, aliases in every script used by the press, optional country/ticker/sector."""
    errors = errors if errors is not None else []
    path = CONFIG / "watchlist.toml"
    if not path.exists():
        return []
    out, seen = [], set()
    for e in _read(path).get("entity", []):
        eid = e.get("id", "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", eid) or eid in seen:
            errors.append(f"watchlist.toml: bad or duplicate id {eid!r}")
            continue
        aliases = [a for a in e.get("aliases", []) if isinstance(a, str) and a.strip()]
        if not e.get("name") or not aliases:
            errors.append(f"watchlist.toml: {eid}: name and aliases are required")
            continue
        unknown = set(e) - {"id", "name", "aliases", "country", "ticker", "sector", "note", "exclude", "sanctions", "operating"}
        if unknown:
            errors.append(f"watchlist.toml: {eid}: unknown fields {sorted(unknown)}")
        if "sanctions" in e and not isinstance(e["sanctions"], bool):
            errors.append(f"watchlist.toml: {eid}: sanctions must be true or false")
        operating = e.get("operating", [])
        if not isinstance(operating, list) or any(not isinstance(x, str) or x not in COUNTRY_NAMES for x in operating):
            errors.append(f"watchlist.toml: {eid}: operating must be a list of known ISO country codes")
            operating = []
        seen.add(eid)
        country = e.get("country", "")
        out.append({"id": eid, "name": e["name"], "aliases": aliases, "country": country,
                    "subregion": SUBREGION_OF.get(country, ""),
                    "political_regions": political_regions_of(country),
                    # other countries with significant operations (a group's subsidiaries stay separate entities)
                    "operating": [x for x in dict.fromkeys(operating) if x != country],
                    # sanctions screening required: by country (SANCTIONS_SCREENING) unless the entry says otherwise
                    "sanctions": e["sanctions"] if isinstance(e.get("sanctions"), bool) else country in SANCTIONS_SCREENING,
                    "ticker": str(e.get("ticker", "")), "sector": e.get("sector", ""),
                    "exclude": [x for x in e.get("exclude", []) if isinstance(x, str) and x.strip()]})
    return out


def actor_key(name: str) -> str:
    """'The Gentlemen', 'thegentlemen' and 'TheGentlemen' are one leak-site name."""
    return re.sub(r"[^0-9a-z]", "", (name or "").casefold())


def load_actors(errors: list[str] | None = None) -> list[dict]:
    """Ransomware groups: id, name, aliases (keyword rules), ransomware.live slugs, context (alias is also a word)."""
    errors = errors if errors is not None else []
    path = CONFIG / "actors.toml"
    if not path.exists():
        return []
    out, seen, slugs = [], set(), {}
    for a in _read(path).get("actor", []):
        aid = a.get("id", "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", aid) or aid in seen:
            errors.append(f"actors.toml: bad or duplicate id {aid!r}")
            continue
        aliases = [x for x in a.get("aliases", []) if isinstance(x, str) and x.strip()]
        if not a.get("name") or not aliases:
            errors.append(f"actors.toml: {aid}: name and aliases are required")
            continue
        unknown = set(a) - {"id", "name", "aliases", "slugs", "context", "note"}
        if unknown:
            errors.append(f"actors.toml: {aid}: unknown fields {sorted(unknown)}")
        keys = {actor_key(x) for x in [*a.get("slugs", []), a["name"]] if actor_key(x)}
        for k in keys:
            if slugs.setdefault(k, aid) != aid:
                errors.append(f"actors.toml: {aid}: leak-site name {k!r} is already {slugs[k]}")
        seen.add(aid)
        out.append({"id": aid, "name": a["name"], "aliases": aliases, "slugs": sorted(keys),
                    "context": bool(a.get("context", False)), "note": a.get("note", "")})
    return out


def load(errors: list[str] | None = None) -> Config:
    settings = _read(CONFIG / "settings.toml")
    cats = [Category(**c) for c in _read(CONFIG / "categories.toml")["category"]]
    keywords: dict[str, dict[str, list[str]]] = {}
    for f in sorted((CONFIG / "keywords").glob("*.toml")):
        keywords[f.stem] = {k: list(v) for k, v in _read(f).items() if isinstance(v, list)}
        # `_ambiguous` is kept under its own key; the classifier treats it specially.
    return Config(settings=settings, categories=cats, keywords=keywords,
                  sources=load_sources(errors), watchlist=load_watchlist(errors), actors=load_actors(errors))
