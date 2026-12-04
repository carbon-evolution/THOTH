"""Link a CVE to the vendor that makes the affected product, and that vendor's home country.

Order of evidence: CISA KEV vendorProject → NVD CPE vendor slugs → the vendor/product name that appears first in
NVD's description, then in the news headlines (config/vendors.toml). Unknown vendors keep their KEV/CPE name.
"""
from __future__ import annotations

import re
from functools import lru_cache

from .classify import AliasIndex, norm
from .config import CONFIG, _read


@lru_cache(maxsize=1)
def vendors() -> tuple[dict, ...]:
    path = CONFIG / "vendors.toml"
    return tuple({"name": v["name"], "country": v.get("country", ""), "cpe": [c.lower() for c in v.get("cpe", [])],
                  "aliases": v.get("aliases", []), "entity": v.get("entity", "")}
                 for v in (_read(path).get("vendor", []) if path.exists() else []))


@lru_cache(maxsize=1)
def _index():
    by_key: dict[str, dict] = {}
    items: list[tuple[int, str]] = []
    for i, v in enumerate(vendors()):
        for k in [v["name"], *v["cpe"], *v["aliases"]]:
            by_key.setdefault(norm(k).replace(" ", ""), v)
        items += [(i, a) for a in v["aliases"]]
    return by_key, AliasIndex(items)


def _key(s: str) -> str:
    return norm(s or "").replace(" ", "").replace("_", "")


def _first_in(text: str) -> dict | None:
    """The vendor whose name appears earliest in the text."""
    if not text:
        return None
    _, index = _index()
    best = min(index.matches(text), key=lambda m: (m[1], m[0]), default=None)  # earliest; ties: file order
    return vendors()[best[0]] if best else None


def _pretty(slug: str) -> str:
    return " ".join(w.capitalize() if w.islower() else w for w in re.split(r"[_\s]+", slug)) if slug else ""


def resolve(kev_vendor: str | None = None, cpe_vendors: list[str] | None = None, description: str | None = None,
            titles: list[str] | None = None) -> dict:
    """{name, country, entity, via}; country '' when the vendor is not in vendors.toml, 'OSS' for open source."""
    by_key, _ = _index()
    if kev_vendor:
        plain = re.sub(r"\s*\([^)]*\)", "", kev_vendor)
        v = by_key.get(_key(plain)) or by_key.get(_key(kev_vendor)) or _first_in(kev_vendor)
        if v:
            return {**_pub(v), "via": "CISA KEV"}
    for slug in cpe_vendors or []:
        v = by_key.get(_key(slug))
        if v:
            return {**_pub(v), "via": "NVD CPE"}
    v = _first_in(description or "")
    if v:
        return {**_pub(v), "via": "NVD description"}
    for t in titles or []:
        v = _first_in(t)
        if v:
            return {**_pub(v), "via": "news headline"}
    name = kev_vendor or _pretty((cpe_vendors or [""])[0])
    return {"name": name, "country": "", "entity": "", "via": "CISA KEV" if kev_vendor else ("NVD CPE" if name else "")}


def _pub(v: dict) -> dict:
    return {"name": v["name"], "country": v["country"], "entity": v["entity"]}
