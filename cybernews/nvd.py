"""CVE enrichment from the NVD 2.0 API (CVSS score, severity, description).

Only CVEs that appear in collected news are looked up, a bounded number per run, newest
mentions first. CVEs NVD has not scored yet are re-checked after `nvd_retry_unscored_hours`.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error

log = logging.getLogger("cybernews.nvd")
API = "https://services.nvd.nist.gov/rest/json/cves/2.0?cveId={}"
# Preference order when several CVSS versions are present.
METRICS = ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2")


def parse(cve_id: str, payload: dict) -> dict:
    vulns = payload.get("vulnerabilities") or []
    if not vulns:
        return {"cve": cve_id, "nvd_status": "NOT_FOUND"}
    cve = vulns[0]["cve"]
    out = {
        "cve": cve_id,
        "nvd_status": cve.get("vulnStatus"),
        "published": cve.get("published"),
        "last_modified": cve.get("lastModified"),
        "description": next((d["value"] for d in cve.get("descriptions", []) if d.get("lang") == "en"), None),
        "cvss_score": None, "cvss_version": None, "severity": None, "vector": None,
    }
    out["cpe_vendors"], out["cpe_products"] = cpe_vendors(cve.get("configurations") or [])
    metrics = cve.get("metrics", {})
    for key in METRICS:
        entries = metrics.get(key) or []
        if not entries:
            continue
        # Prefer NVD's own ("Primary") assessment over a CNA's.
        m = next((e for e in entries if e.get("type") == "Primary"), entries[0])
        data = m.get("cvssData", {})
        out.update(cvss_score=data.get("baseScore"), cvss_version=data.get("version"),
                   severity=data.get("baseSeverity") or m.get("baseSeverity"), vector=data.get("vectorString"))
        break
    return out


def cpe_vendors(configurations: list) -> tuple[list[str], list[str]]:
    """Vendors and products marked vulnerable in NVD's CPE configurations, in first-seen order."""
    vendors: list[str] = []
    products: list[str] = []

    def walk(nodes):
        for n in nodes or []:
            for m in n.get("cpeMatch") or []:
                parts = (m.get("criteria") or "").split(":")
                if m.get("vulnerable", True) and len(parts) > 4:
                    if parts[3] not in vendors:
                        vendors.append(parts[3])
                    if parts[4] not in products:
                        products.append(parts[4])
            walk(n.get("children"))
    for cfg in configurations:
        walk(cfg.get("nodes"))
    return vendors[:8], products[:12]


def pending(c, limit: int, retry_hours: int) -> list[str]:
    rows = c.execute(
        """SELECT x.cve FROM articles a, unnest(a.cves) AS x(cve)
           LEFT JOIN cve_meta m ON m.cve = x.cve
           WHERE m.cve IS NULL
              OR (m.cvss_score IS NULL AND m.fetched_at < now() - make_interval(hours => %s))
              OR (m.cpe_vendors IS NULL AND m.nvd_status <> 'NOT_FOUND')  -- stored before 0004: fetch the CPEs once
           GROUP BY x.cve ORDER BY max(a.published_at) DESC LIMIT %s""", (retry_hours, limit)).fetchall()
    return [r["cve"] for r in rows]


def enrich(c, http, cfg) -> list[str]:
    """Look up pending CVEs; returns the CVEs whose metadata was stored."""
    ec = cfg.settings.get("enrichment", {})
    key = os.environ.get("NVD_API_KEY")
    if key:
        http.host_delays["services.nvd.nist.gov"] = 0.7
    headers = {"apiKey": key} if key else None
    done = []
    limit = ec.get("nvd_lookups_per_run_with_key", 200) if key else ec.get("nvd_lookups_per_run", 25)
    for cve_id in pending(c, limit, ec.get("nvd_retry_unscored_hours", 24)):
        try:
            body = http.get(API.format(cve_id), headers=headers, timeout=30).body
            row = parse(cve_id, json.loads(body))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                row = {"cve": cve_id, "nvd_status": "NOT_FOUND"}
            else:
                log.warning("nvd lookup failed", extra={"cve": cve_id, "error": str(e)})
                continue
        except Exception as e:  # network/parse problems: try again next run
            log.warning("nvd lookup failed", extra={"cve": cve_id, "error": str(e)})
            continue
        c.execute(
            """INSERT INTO cve_meta(cve, cvss_score, cvss_version, severity, vector, description, published,
                                    last_modified, nvd_status, cpe_vendors, cpe_products, fetched_at)
               VALUES (%(cve)s, %(cvss_score)s, %(cvss_version)s, %(severity)s, %(vector)s, %(description)s,
                       %(published)s, %(last_modified)s, %(nvd_status)s, %(cpe_vendors)s, %(cpe_products)s, now())
               ON CONFLICT (cve) DO UPDATE SET cvss_score=EXCLUDED.cvss_score, cvss_version=EXCLUDED.cvss_version,
                 severity=EXCLUDED.severity, vector=EXCLUDED.vector, description=EXCLUDED.description,
                 published=EXCLUDED.published, last_modified=EXCLUDED.last_modified,
                 nvd_status=EXCLUDED.nvd_status, cpe_vendors=EXCLUDED.cpe_vendors,
                 cpe_products=EXCLUDED.cpe_products, fetched_at=now()""",
            {"cvss_score": None, "cvss_version": None, "severity": None, "vector": None, "description": None,
             "published": None, "last_modified": None, "cpe_vendors": [], "cpe_products": []} | row)
        c.commit()
        done.append(cve_id)
    return done
