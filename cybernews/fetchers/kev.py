"""CISA Known Exploited Vulnerabilities catalogue.

Returns the most recently added entries as articles and exposes the full catalogue via
`kev_rows` so the collector can refresh the `kev` table (used to flag CVEs in news).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

LATEST = 40


def fetch(source, http, cfg) -> list[dict]:
    data = json.loads(http.get(source.url, timeout=source.timeout or None).body)
    vulns = data.get("vulnerabilities", [])
    fetch.kev_rows = [
        (v["cveID"], v.get("vendorProject"), v.get("product"), v.get("vulnerabilityName"),
         v.get("dateAdded"), v.get("dueDate"), v.get("knownRansomwareCampaignUse"))
        for v in vulns
    ]
    vulns = sorted(vulns, key=lambda v: v.get("dateAdded", ""), reverse=True)[:LATEST]
    items = []
    for v in vulns:
        cve = v["cveID"]
        items.append({
            "url": f"https://nvd.nist.gov/vuln/detail/{cve}",
            "title": f"{cve} added to CISA KEV: {v.get('vulnerabilityName', '')}",
            "summary": (f"{v.get('vendorProject', '')} {v.get('product', '')}. "
                        f"{v.get('shortDescription', '')} Ransomware use: "
                        f"{v.get('knownRansomwareCampaignUse', 'Unknown')}. "
                        f"Federal due date {v.get('dueDate', '')}."),
            "published": datetime.fromisoformat(v["dateAdded"]).replace(tzinfo=timezone.utc)
                         if v.get("dateAdded") else None,
            "publisher": "CISA",
        })
    return items


fetch.kev_rows = []
