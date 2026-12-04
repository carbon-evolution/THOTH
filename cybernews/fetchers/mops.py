"""Taiwan listed-company material information (重大訊息) from the TWSE / TPEx OpenAPI.

Listed (TWSE) and OTC (TPEx) companies must file a material-information notice for a major
cyber incident (clause 26 since 2021). The filing is the company's own statement, so it is the
most reliable source for an incident at a Taiwanese company. Clause 26 also covers fines and
other events, so a filing must also name a cyber term to be kept. Both endpoints return today's and
yesterday's filings as JSON; only cyber-related ones are kept. Headline + first lines only.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))
# subject: any of these; body (first lines): only the unambiguous ones (病毒 alone is also a biotech word)
CYBER = re.compile(r"資安|資訊安全|網路攻擊|網絡攻擊|駭客|黑客|勒索軟體|勒索病毒|資料外洩|資料外流|個資外洩|資訊系統遭|系統遭受|遭受攻擊|惡意程式")
CYBER_BODY = re.compile(r"資安事件|網路攻擊|駭客|勒索軟體|勒索病毒|資料外洩|個資外洩|資訊系統遭")
# appointing or changing the chief information security officer is a personnel filing, not an incident
CISO_ONLY = re.compile(r"資訊安全長|資安長")
INCIDENT = re.compile(r"事件|攻擊|外洩|外流|駭客|黑客|勒索|惡意|遭")
SNIPPET = 360


def _get(row: dict, *keys: str) -> str:
    for k in keys:
        for rk, v in row.items():
            if rk.strip() == k:
                return str(v or "").strip()
    return ""


def roc_datetime(day: str, hms: str = "") -> datetime | None:
    """'1151202' + '181350' (ROC calendar, Taipei time) -> aware datetime."""
    day = re.sub(r"\D", "", day)
    if len(day) < 7:
        return None
    hms = re.sub(r"\D", "", hms).zfill(6)[:6] if hms else "000000"
    try:
        return datetime(int(day[:-4]) + 1911, int(day[-4:-2]), int(day[-2:]),
                        int(hms[:2]), int(hms[2:4]), int(hms[4:]), tzinfo=TAIPEI)
    except ValueError:
        return None


def parse(rows: list[dict], board: str) -> list[dict]:
    items = []
    for r in rows:
        code = _get(r, "公司代號", "SecuritiesCompanyCode")
        name = _get(r, "公司名稱", "CompanyName")
        subject = re.sub(r"\s+", "", _get(r, "主旨"))
        body = _get(r, "說明")
        clause = _get(r, "符合條款")
        if CISO_ONLY.search(subject) and not INCIDENT.search(subject):
            continue
        if not (CYBER.search(subject) or CYBER_BODY.search(body[:400])):
            continue
        day, hms = _get(r, "發言日期"), _get(r, "發言時間")
        snippet = re.sub(r"\s+", " ", body)[:SNIPPET]
        items.append({
            "url": f"https://mops.twse.com.tw/mops/web/t05st01?co_id={code}&spoke_date={day}&spoke_time={hms}",
            "title": f"{name}({code}) 重大訊息：{subject}",
            "summary": f"[{board} {clause}] {snippet}",
            "published": roc_datetime(day, hms),
            "publisher": f"{name} via {board} MOPS",
        })
    return items


# ---- history: MOPS's own per-day listing (what the website's 即時重大訊息 page calls) ----
# One POST per calendar day returns every board (sii listed, otc, rotc, pub): the filings from 17:30 on the day
# before up to the end of that day, so consecutive days overlap slightly and weekends need their own request.
# Only the headline is in the listing; the detail call (clause + body) is made just for cyber-looking headlines.
LIST_URL = "https://mops.twse.com.tw/mops/api/t05st02"
DETAIL_URL = "https://mops.twse.com.tw/mops/api/t05st02_detail"
BOARDS = {"sii": "TWSE", "otc": "TPEx", "rotc": "TPEx", "pub": "TPEx"}


def day_request(day: date) -> dict:
    """JSON body for the listing of one calendar day (ROC year)."""
    return {"companyId": "", "dataType": "2", "enterDate": "", "marketKind": "sii", "year": str(day.year - 1911),
            "month": f"{day.month:02d}", "day": f"{day.day:02d}", "keyWord": "", "endDate": ""}


def history_days(days: int, today: date) -> list[date]:
    """The last `days` calendar days up to and including today, oldest first."""
    return [today - timedelta(days=d) for d in range(days, -1, -1)]


def parse_listing(payload: dict) -> list[dict]:
    """Listing rows that look cyber-related by headline -> dicts shaped like the OpenAPI rows (no body yet)."""
    out = []
    for r in (payload.get("result") or {}).get("data") or []:
        try:
            day, hms, code, name, subject, ref = r[0], r[1], r[2], r[3], r[4], r[5]
            params = ref["parameters"]
        except (IndexError, KeyError, TypeError):
            continue
        if not CYBER.search(re.sub(r"\s+", "", subject)):
            continue
        out.append({"公司代號": code, "公司名稱": name, "主旨": subject, "符合條款": "", "說明": "",
                    "發言日期": re.sub(r"\D", "", day), "發言時間": re.sub(r"\D", "", hms),
                    "_board": BOARDS.get(params.get("marketKind"), "TWSE"), "_ref": params})
    return out


def apply_detail(row: dict, payload: dict) -> dict:
    """Fill clause + body from a detail answer. The spokesperson's name and phone are never read."""
    try:
        d = payload["result"]["data"][0]
        row["符合條款"], row["說明"] = f"第{d[7]}款", str(d[9] or "")
    except (KeyError, IndexError, TypeError):
        pass
    return row


def fetch_day(http, day: date) -> list[dict]:
    """Cyber filings of one day, as article dicts (same shape and URLs as the live OpenAPI fetch)."""
    rows = parse_listing(json.loads(http.post_json(LIST_URL, day_request(day)).body))
    items = []
    for row in rows:
        ref = row.pop("_ref")
        board = row.pop("_board")
        try:
            apply_detail(row, json.loads(http.post_json(DETAIL_URL, ref).body))
        except Exception:  # keep the headline-only filing rather than lose it
            pass
        items += parse([row], board)
    return items


def fetch(source, http, cfg) -> list[dict]:
    board = "TPEx" if "tpex" in source.url else "TWSE"
    return parse(json.loads(http.get(source.url, timeout=source.timeout or None).body), board)
