"""Multilingual keyword classifier, CVE extraction and importance scoring.

Matching rules (so one dictionary format works for every script):
* Terms with any non-ASCII character match as case-insensitive substrings (CJK, Hebrew,
  accented Latin), because those scripts have no reliable word boundaries.
* ASCII terms match as whole words, case-insensitive.
* ASCII terms of 2-5 characters written in UPPERCASE (APT, IAM, OT, CVE) are case-sensitive,
  so "OT" does not match "not" and "PAM" does not match "spam".
Every article is checked against ALL languages: local outlets mix English acronyms and
product names into local-language text.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit

CVE_RE = re.compile(r"\bCVE-(\d{4})-(\d{4,7})\b", re.I)
# Categories that on their own are too generic to prove an article is about security.
WEAK = {"cloud", "identity", "network", "regulation", "ai"}

# "PLC" is a programmable logic controller, and also the suffix of British-style company names ("Barclays PLC").
PLC_RE = re.compile(r"(?<![A-Za-z0-9])PLC(?![A-Za-z0-9])")
_NAME_BEFORE = re.compile(r"[A-Z][A-Za-z0-9&'’.\-]*[ \u00a0]+$")
_CONTROLLER_AFTER = re.compile(
    r"\W{0,3}(?:flaw|vulnerab|bug|firmware|malware|exploit|program|logic|device|controller|variable|code|network)", re.I)
_INDUSTRIAL = re.compile(
    r"\b(?:industrial|controllers?|automation|SCADA|ICS|OT|HMIs?|Modbus|DNP3|PROFINET|CODESYS|SIMATIC|S7|PLCs|"
    r"Siemens|Rockwell|Allen-Bradley|Schneider|Modicon|Unitronics|Omron|Mitsubishi|Beckhoff|WAGO|Phoenix Contact|"
    r"water (?:system|utilit|treatment)\w*)\b|工控|工業控制|工业控制|制御|산업", re.I)


def plc_is_controller(text: str) -> bool:
    """Does "PLC" mean a controller here? Not when every PLC follows a capitalised name and nothing in the text is
    industrial: that is a company."""
    if _INDUSTRIAL.search(text):
        return True
    return any(not _NAME_BEFORE.search(text[max(0, m.start() - 80):m.start()]) or _CONTROLLER_AFTER.match(text, m.end())
               for m in PLC_RE.finditer(text))


@dataclass
class Match:
    categories: dict[str, int]
    keywords: list[str]
    cves: list[str]
    decisive: int = 0  # hits in a strong topic from an unambiguous term

    @property
    def relevant(self) -> bool:
        """Is this cyber news? Used to filter mainstream and search-based sources."""
        return bool(self.cves) or self.decisive >= 1 or len(self.keywords) >= 2


# "Leader hacked to death", "hacked 38 people to death": a killing, not a cyber attack.
KILLING = re.compile(r"\bhack(?:ed|ing|s)?(?:\s+\w+){0,3}\s+to\s+death\b", re.I)


class Classifier:
    def __init__(self, keywords: dict[str, dict[str, list[str]]], weights: dict[str, int]):
        self.weights = weights
        # category -> list of (term, compiled regex | None, needle)
        self.rules: dict[str, list[tuple[str, re.Pattern | None, str]]] = {}
        self.ambiguous: set[str] = set()
        for lang_terms in keywords.values():
            self.ambiguous.update(lang_terms.get("_ambiguous", []))
            for cat, terms in lang_terms.items():
                if cat.startswith("_"):
                    continue
                bucket = self.rules.setdefault(cat, [])
                for t in terms:
                    if any(r[0] == t for r in bucket):
                        continue
                    if t.isascii():
                        flags = 0 if (t.isupper() and 2 <= len(t) <= 5) else re.I
                        rx = re.compile(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", flags)
                        bucket.append((t, rx, ""))
                    else:
                        bucket.append((t, None, norm(t)))

    def classify(self, title: str, summary: str = "") -> Match:
        text = KILLING.sub(" ", f"{title}\n{summary}")
        low = norm(text)
        cats: dict[str, int] = {}
        kws: list[str] = []
        decisive = 0
        for cat, rules in self.rules.items():
            n = 0
            for term, rx, needle in rules:
                if (rx.search(text) if rx else needle in low):
                    if term == "PLC" and not plc_is_controller(text):
                        continue
                    n += 1
                    kws.append(term)
                    if cat not in WEAK and term not in self.ambiguous:
                        decisive += 1
            if n:
                cats[cat] = n
        cves = sorted({f"CVE-{y}-{n}" for y, n in CVE_RE.findall(text)})
        if cves:
            cats.setdefault("vulnerability", 1)
        return Match(cats, sorted(set(kws)), cves, decisive)

    def score(self, m: Match, priority: int, kind: str, kev_hits: int, max_cvss: float | None = None) -> float:
        s = {1: 3.0, 2: 2.0, 3: 1.0}.get(priority, 1.0)
        if m.categories:
            s += max(self.weights.get(c, 1) for c in m.categories)
            s += min(len(m.categories) - 1, 3) * 0.5
        if kind in ("gov", "cert"):
            s += 1
        if m.cves:
            s += 1
        s += 2 * min(kev_hits, 2)
        if max_cvss is not None:
            s += 2 if max_cvss >= 9 else 1 if max_cvss >= 7 else 0
        return round(min(s, 15.0), 2)


_TOKEN = re.compile(r"[A-Za-z0-9]+")
# Japanese and Korean headlines write a count straight after a name: DHC1911万件, GMO5,000円. Only a number with a
# counter splits, so product names (COBOL2002, WLX202) stay whole.
_NAME_COUNT = re.compile(r"(?<![A-Za-z0-9])([A-Z]{3,5})(?=[0-9][0-9,.]*(?:万|億|千|件|人|円|名|萬|만|억|천|건|명|원))")


class AliasIndex:
    """Names (company or vendor aliases) found in text, with the keyword rules above: ASCII aliases as whole words
    (2–5 uppercase letters case-sensitive), non-ASCII aliases as substrings.

    An ASCII alias can only match where its longest [A-Za-z0-9] run occurs in the text as a whole run, so the text is
    split into runs once and only those aliases are tested: the same result as testing every alias, with a handful of
    regex searches instead of thousands. Patterns are compiled on first use."""

    def __init__(self, items: list[tuple[object, str]]):
        self.by_token: dict[str, list[tuple[object, str]]] = {}
        self.substr: list[tuple[object, str]] = []
        self._rx: dict[str, re.Pattern] = {}
        for key, a in items:
            if not a:
                continue
            if a.isascii():
                toks = _TOKEN.findall(a)
                tok = max(toks, key=len).lower() if toks else ""
                self.by_token.setdefault(tok, []).append((key, a))
            else:
                self.substr.append((key, norm(a)))

    def _pat(self, a: str) -> re.Pattern:
        rx = self._rx.get(a)
        if rx is None:
            flags = 0 if (a.isupper() and 2 <= len(a) <= 5) else re.I
            rx = self._rx[a] = re.compile(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])", flags)
        return rx

    def matches(self, text: str):
        """Yields (key, position) for every alias found; positions are in the NFKC form of the text (non-ASCII
        aliases: in norm(text))."""
        if not text:
            return
        # Full-width Latin (ＫＤＤＩ, ＭＳ＆ＡＤ: Kyodo copy in Japanese regional papers) must match ASCII aliases too.
        text = _NAME_COUNT.sub(r"\1 ", unicodedata.normalize("NFKC", text))
        toks = {t.lower() for t in _TOKEN.findall(text)}
        toks.add("")  # aliases with no letters or digits at all
        for t in toks:
            for key, a in self.by_token.get(t, ()):
                m = self._pat(a).search(text)
                if m:
                    yield key, m.start()
        low = norm(text)
        for key, needle in self.substr:
            p = low.find(needle)
            if p >= 0:
                yield key, p


class EntityMatcher:
    """Finds watched companies (config/watchlist.toml) in a headline + snippet, with the keyword rules above."""

    def __init__(self, entities: list[dict]):
        self.order = [e["id"] for e in entities]
        self.index = AliasIndex([(e["id"], a) for e in entities for a in e["aliases"]])
        # phrases that cancel a match: a different organisation with the same short name ("TCS-Camping")
        self.exclude = {e["id"]: [norm(x) for x in e.get("exclude", [])] for e in entities if e.get("exclude")}

    def find(self, title: str, summary: str = "") -> list[str]:
        if LEAK_POST.match(title or ""):
            # a leak-site post: the victim is named in the headline; the snippet is the group's own text, which names
            # the victim's clients and partners (JKS Architects' post names Toyota)
            summary = ""
        text = f"{title}\n{summary}"
        hit = {eid for eid, _ in self.index.matches(text)}
        if hit & self.exclude.keys():
            low = norm(text)
            hit = {eid for eid in hit if not any(x in low for x in self.exclude.get(eid, ()))}
        return [eid for eid in self.order if eid in hit]  # watchlist order, as before


# A leak-site post names its group first: the ransomware.live RSS ("🏴‍☠️ Qilin has just published a new victim : X")
# and the ransomwarelive fetcher ("Qilin ransomware group claims X on its leak site").
LEAK_POST = re.compile(r"^\W*(.+?) (?:has just published a new victim|ransomware group claims)\b", re.I)
# A ransomware story, for group names that are also ordinary words (Play, Akira, Everest, 麒麟)
RANSOM_CONTEXT = re.compile(
    r"ransom|勒索|贖金|赎金|ランサム|身代金|랜섬|leak.?site|extort|恐嚇|恐吓|暗網|暗网|ダークウェブ|다크웹|dark ?web|"
    r"threat (?:actor|group)|hack(?:er|ing) group|cybercrim|\bgang\b|駭客組織|黑客組織|黑客组织|ハッカー集団|해킹 ?조직|해커 ?조직|"
    r"tebusan|chuộc|เรียกค่าไถ่|फिरौती|rançon|erpress|rescate|resgate|new victim", re.I)


class ActorMatcher:
    """Finds ransomware groups (config/actors.toml) in a headline + snippet. A leak-site post is about its own group
    only (the victim's name may contain another group's name: 'Eclipse Foundation' posted by Qilin)."""

    def __init__(self, actors: list[dict]):
        from .config import actor_key
        self.key = actor_key
        self.order = [a["id"] for a in actors]
        self.index = AliasIndex([(a["id"], x) for a in actors for x in a["aliases"]])
        self.context = {a["id"] for a in actors if a["context"]}
        self.by_slug = {k: a["id"] for a in actors for k in a["slugs"]}

    def leak_group(self, title: str) -> str | None:
        """The group of a leak-site post title, as an actor id (None: not a post, or a group not in actors.toml)."""
        m = LEAK_POST.match(title or "")
        return self.by_slug.get(self.key(m.group(1))) if m else None

    def find(self, title: str, summary: str = "", categories=()) -> list[str]:
        if LEAK_POST.match(title or ""):
            g = self.leak_group(title)
            return [g] if g else []
        text = f"{title}\n{summary}"
        hit = {aid for aid, _ in self.index.matches(text)}
        if hit & self.context and not ("ransomware" in categories or RANSOM_CONTEXT.search(text)):
            hit -= self.context
        return [aid for aid in self.order if aid in hit]


def severity(score: float, kev_hits: int = 0, max_cvss: float | None = None) -> str:
    """critical | high | medium | low. Exploited (KEV) or CVSS 9+ CVEs are always critical."""
    if kev_hits or (max_cvss or 0) >= 9 or score >= 11:
        return "critical"
    if score >= 8 or (max_cvss or 0) >= 7:
        return "high"
    if score >= 5:
        return "medium"
    return "low"


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def story_key(title: str) -> str:
    """Hash of the title with punctuation and spacing removed, for cross-source grouping."""
    t = re.sub(r"[\W_]+", "", norm(title))
    return hashlib.sha1(t.encode()).hexdigest()[:16]


TRACKING = re.compile(r"([?&])(utm_[^=&]+|fbclid|gclid|ref|cmpid)=[^&#]*")


def canonical_url(url: str) -> str:
    """The article's dedupe key (articles.url is UNIQUE): no fragment, no tracking parameters, no empty separators.

    The fragment goes first: trimming "?" before it left "a?utm_source=x#top" as "a?", a different key from "a" (#37).
    """
    url = TRACKING.sub(r"\1", url.split("#", 1)[0].strip())
    url = re.sub(r"&{2,}", "&", re.sub(r"\?&+", "?", url))  # what a removed parameter leaves: "?&id=3", "a=1&&b=2"
    return re.sub(r"[?&\s]+$", "", url)


WEB_SCHEMES = {"http", "https"}
URL_CONTROL = re.compile(r"[\x00-\x1f\x7f]")  # C0 controls and DEL: browsers drop tabs/newlines inside a URL ("java\tscript:")


def web_url(url: str) -> str | None:
    """`url` if it is an absolute http(s) link with a host, with the scheme in lower case, else None (#42).

    Feeds are untrusted: a `<link>javascript:alert(1)</link>`, `data:` or `vbscript:` link must never reach an href.
    Leading and trailing spaces and C0 controls are stripped as a browser would; a control character left inside
    (which browsers silently remove, so "java\nscript:" is "javascript:") rejects the link instead of being trusted.
    """
    u = url.strip("".join(map(chr, range(0x21))))
    if not u or URL_CONTROL.search(u):
        return None
    try:
        parts = urlsplit(u)
        host = parts.hostname
    except ValueError:  # e.g. an unbalanced "[" in the host
        return None
    if parts.scheme.lower() not in WEB_SCHEMES or not host:
        return None
    return parts.scheme.lower() + u[len(parts.scheme):]
