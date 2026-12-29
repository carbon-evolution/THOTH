"""Korea OpenDART (FSS): listed-company disclosures that report a cyber incident.

Korean companies report hacking or personal-data leaks mostly as voluntary "other management matters"
(기타경영사항 / 투자판단관련주요경영사항), and an attack that stops their plants or services as a production or business
halt (생산중단 / 영업정지: LG Energy Solution, 2026-12-07, names the cyber attack only in the text). Rumour replies
(풍문또는보도에대한해명) answer press reports of a breach. A filing is kept when its title names a cyber term, or, for
these types, when the document text does (each document is read once; the verdict is remembered for RETAIN days). Needs DART_API_KEY in .env; the key never appears in errors.
"""
from __future__ import annotations

import io
import json
import os
import re
import urllib.parse
import zipfile
from datetime import date, datetime, timedelta, timezone

from .feed import strip_tags

API = "https://opendart.fss.or.kr/api"
KST = timezone(timedelta(hours=9))
LOOKBACK_DAYS = 7  # a stack that was off for a few days still catches up; about 1,100 exchange filings a week
MAX_PAGES = 20
RETAIN = 14 * 86400
MAX_FAILED = 3  # documents that may fail in one run; they are tried again on the next
CYBER = re.compile(r"해킹|사이버\s?(공격|침해|보안\s?사고)|침해\s?사고|개인정보\s?(유출|침해)|정보\s?유출|고객\s?정보\s?유출|"
                   r"랜섬웨어|악성\s?코드|디도스|DDoS|보안\s?사고|무단\s?접근|해커")
MATTERS = re.compile(r"기타경영사항|주요경영사항|생산중단|생산재개|영업정지|영업재개|풍문또는보도에대한해명")
# A filing document is a few hundred kB of XML. Members are checked against these caps before they are read (#43).
MAX_MEMBERS = 50
MAX_MEMBER_BYTES = 10 * 1024 * 1024
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024


class DocumentTooLarge(Exception):
    """A DART document ZIP is over the member-count or size caps (a compression bomb, or not a filing)."""


def _key() -> str:
    key = os.environ.get("DART_API_KEY", "")
    if not key:
        raise RuntimeError("DART_API_KEY is not set in .env")
    return key


def _url(path: str, **params) -> str:
    return f"{API}/{path}?" + urllib.parse.urlencode({"crtfc_key": _key(), **params})


def text_of(zipped: bytes) -> str | None:
    """Plain text of a DART document ZIP, or None if DART has not published the file yet."""
    if zipped[:2] != b"PK":
        return None
    zf = zipfile.ZipFile(io.BytesIO(zipped))
    members = [i for i in zf.infolist() if not i.is_dir()]
    if len(members) > MAX_MEMBERS:
        raise DocumentTooLarge(f"DART document has {len(members)} files, over the limit of {MAX_MEMBERS}")
    declared = 0
    for info in members:
        declared += info.file_size
        if info.file_size > MAX_MEMBER_BYTES or declared > MAX_DOCUMENT_BYTES:
            raise DocumentTooLarge(f"DART document is over the size limit ({MAX_MEMBER_BYTES} bytes a file, "
                                   f"{MAX_DOCUMENT_BYTES} in all)")
    parts = []
    for info in members:
        # the header's file_size is the attacker's word: read at most one byte past it, so a lie can't inflate more
        with zf.open(info) as f:
            data = f.read(info.file_size + 1)
        if len(data) > info.file_size:
            raise DocumentTooLarge("DART document file is larger than its ZIP header says")
        parts.append(data.decode("utf-8", "ignore"))
    return plain(" ".join(parts))


def plain(raw: str) -> str:
    """Text of a filing. Nothing after the last </style> can be a style block, so unclosed ones aren't rescanned."""
    last = max((m.end() for m in re.finditer(r"</style>", raw, re.I)), default=0)
    raw = re.sub(r"<style.*?</style>", " ", raw[:last], flags=re.S | re.I) + raw[last:]
    return re.sub(r"\s+", " ", strip_tags(raw)).strip()


def snippet(text: str, m: re.Match, width: int = 150) -> str:
    return text[max(0, m.start() - width): m.end() + width].strip()


def item(r: dict, snip: str) -> dict:
    day = r["rcept_dt"]
    report = re.sub(r"\s+", " ", r["report_nm"]).strip()
    return {
        "url": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={r['rcept_no']}",
        "title": f"{r['corp_name']} 공시: {report}",
        "summary": snip[:360],
        "published": datetime(int(day[:4]), int(day[4:6]), int(day[6:]), 12, tzinfo=KST),
        "publisher": f"{r['corp_name']} via DART",
    }


def fetch(source, http, cfg) -> list[dict]:
    key = _key()
    try:
        return _fetch(http, source)
    except Exception as exc:  # never let the key reach logs or the dashboard
        # A new RuntimeError, not type(exc)(...): HTTPError and others can't be rebuilt from one argument.
        raise RuntimeError(f"{type(exc).__name__}: {exc}".replace(key, "<DART_API_KEY>")) from None


def _fetch(http, source) -> list[dict]:
    end = date.today()
    start = end - timedelta(days=LOOKBACK_DAYS)
    rows, page = [], 1
    while page <= MAX_PAGES:
        d = json.loads(http.get(_url("list.json", bgn_de=f"{start:%Y%m%d}", end_de=f"{end:%Y%m%d}", pblntf_ty="I",
                                     page_count=100, page_no=page), timeout=source.timeout or None).body)
        if d.get("status") == "013":  # no filings in range
            break
        if d.get("status") != "000":
            raise RuntimeError(f"DART status {d.get('status')}: {d.get('message')}")
        rows += d.get("list", [])
        if page >= int(d.get("total_page") or 1):
            break
        page += 1
    out, failed = [], 0
    for r in rows:
        name = r.get("report_nm", "")
        m = CYBER.search(name)
        if m:
            out.append(item(r, name))
            continue
        if not MATTERS.search(name) or "자회사" in name:
            continue
        memo = f"cn:dart:{r['rcept_no']}"
        seen = http.r.get(memo)
        if seen is not None:
            if seen:
                out.append(item(r, seen.decode()))
            continue
        try:
            text = text_of(http.get(_url("document.xml", rcept_no=r["rcept_no"]), timeout=source.timeout or None).body)
        except Exception:
            failed += 1
            if failed > MAX_FAILED:
                raise
            continue
        if text is None:
            continue  # not published yet; try again next run
        m = CYBER.search(text)
        snip = snippet(text, m) if m else ""
        http.r.set(memo, snip, ex=RETAIN)
        if m:
            out.append(item(r, snip))
    return out
