"""US SEC EDGAR: Form 8-K cybersecurity incident disclosures (full-text search API, no key).

Since December 2023 a US-listed company must file Item 1.05 ("Material Cybersecurity Incidents") within four
business days of deciding an incident is material; many file voluntary updates under Item 8.01 instead.
`url` is the EDGAR full-text search query; the last LOOKBACK_DAYS are appended. Kept:
* every hit filed under Item 1.05;
* Item 8.01 hits that are the 8-K itself (not an earnings or press-release exhibit that merely mentions an
  incident in its risk boilerplate) and carry no earnings item (2.02).
The SEC asks automated clients to identify themselves; the collector's User-Agent is used (no personal data).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone

LOOKBACK_DAYS = 14
PAGE = 100
MAIN_DOC = re.compile(r"8-?k|^[a-z]{2,6}-\d{8}", re.I)
EXHIBIT = re.compile(r"ex[-_]?\d|exh|exhibit|press|release|earn|dividend|presentation|deck|pricing", re.I)
ITEMS = {"1.05": "Item 1.05 material cybersecurity incident", "8.01": "Item 8.01 cybersecurity incident disclosure"}


def keep(items: list[str], filename: str) -> bool:
    if "1.05" in items:
        return True
    return "8.01" in items and "2.02" not in items and bool(MAIN_DOC.search(filename)) and not EXHIBIT.search(filename)


def company(display: str) -> str:
    """'Astrana Health, Inc.  (ASTH)  (CIK 0001083446)' -> 'Astrana Health, Inc. (ASTH)'."""
    name = re.sub(r"\s*\(CIK \d+\)", "", display)
    return re.sub(r"\s+", " ", name).strip()


def parse(payload: dict) -> list[dict]:
    items, seen = [], set()
    for h in payload.get("hits", {}).get("hits", []):
        s = h.get("_source", {})
        adsh, _, filename = h.get("_id", "").partition(":")
        its = s.get("items") or []
        if not adsh or adsh in seen or not keep(its, filename):
            continue
        seen.add(adsh)
        cik = str(int((s.get("ciks") or ["0"])[0]))
        name = company((s.get("display_names") or ["Unknown filer"])[0])
        what = ITEMS["1.05"] if "1.05" in its else ITEMS["8.01"]
        filed = s.get("file_date") or ""
        items.append({
            "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{filename}",
            "title": f"{name}: SEC Form 8-K, {what}",
            "summary": f"Form {s.get('form', '8-K')} filed {filed} by {name}. Items {', '.join(its)}. "
                       f"Period of report {s.get('period_ending') or 'n/a'}.",
            "published": datetime.fromisoformat(filed).replace(hour=21, tzinfo=timezone.utc) if filed else None,
            "publisher": f"{name} via SEC EDGAR",
        })
    return items


def fetch(source, http, cfg) -> list[dict]:
    end = date.today()
    start = end - timedelta(days=LOOKBACK_DAYS)
    out = []
    for offset in range(0, 5 * PAGE, PAGE):
        url = f"{source.url}&dateRange=custom&startdt={start}&enddt={end}&from={offset}"
        payload = json.loads(http.get(url, timeout=source.timeout or None).body)
        out += parse(payload)
        if len(payload.get("hits", {}).get("hits", [])) < PAGE:
            break
    return out
