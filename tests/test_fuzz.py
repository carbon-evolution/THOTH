"""Property-based fuzz tests (Hypothesis) for code that parses untrusted input.

Feed bodies, titles and URLs all come from third-party servers. These properties check that the parsers never fail
in a way their callers don't expect, on arbitrary input, not just the hand-picked samples in the other tests.
The run is derandomized (fixed seed) and bounded, so CI is deterministic and fast.
"""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from cybernews.classify import canonical_url, norm, story_key, web_url
from cybernews.fetchers.feed import clean, parse, parse_date

settings.register_profile(
    "ci", derandomize=True, max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)
settings.load_profile("ci")

ITEM_KEYS = {"url", "title", "summary", "published", "publisher"}

# Characters XML 1.0 can carry (no control characters, lone surrogates or U+FFFE/U+FFFF).
XML_CHARS = st.characters(blacklist_categories=("Cs", "Cc"), blacklist_characters="￾￿")
xml_text = st.text(alphabet=XML_CHARS, max_size=80)

# Fixed UTC offsets: a date at the edge of the calendar (year 1, year 9999) with an offset leaves the
# datetime range when converted to UTC.
offsets = st.timedeltas(min_value=timedelta(hours=-23, minutes=-59), max_value=timedelta(hours=23, minutes=59))
edge_dates = st.tuples(st.sampled_from([datetime.min, datetime.max]), offsets).map(
    lambda p: p[0].replace(tzinfo=timezone(p[1])).isoformat()
)
date_like = st.one_of(
    st.datetimes(timezones=st.none() | st.timezones()).map(lambda d: d.isoformat()),
    st.datetimes(timezones=st.just(timezone.utc)).map(lambda d: d.strftime("%a, %d %b %Y %H:%M:%S %z")),
    st.from_regex(r"\A\d{1,2}/\d{1,2}/\d{1,5} \d{1,2}:\d{2}(:\d{2})?( [AP]M)?\Z"),
    edge_dates,
)


def check_items(items):
    assert isinstance(items, list)
    for it in items:
        assert set(it) == ITEM_KEYS
        assert it["url"] and it["title"]
        assert len(it["title"]) <= 300 and len(it["summary"]) <= 600 and len(it["publisher"]) <= 120
        p = it["published"]
        assert p is None or (p.utcoffset() == timedelta(0) and p <= datetime.now(timezone.utc))


def parse_or_parse_error(body: bytes):
    """parse() may reject a body only with ET.ParseError, which the collector reports as a source error."""
    try:
        items = parse(body)
    except ET.ParseError:
        return None
    check_items(items)
    return items


@given(st.binary(max_size=2048))
@example(b'<?xml version="1.0" encoding="utf-4"?><rss/>')  # #37 (Atheris): an unknown encoding raised LookupError
@example(b'<?xml version="1.0" encoding="rot13"?><rss/>')  # a bytes-to-bytes codec name
@example(b"<?xml version='1.0' encoding='shift_jis'?><rss/>")  # expat refuses multi-byte codecs (ValueError)
@example(b'<?xml version="1.0" encoding="utf-7"?><rss>+3X0-</rss>')  # decodes to a lone surrogate
def test_parse_arbitrary_bytes(body):
    parse_or_parse_error(body)


@given(st.sampled_from([b"<rss><channel>", b"<?xml version='1.0'?><feed>", b"\xef\xbb\xbf<rss>"]), st.binary(max_size=512))
def test_parse_garbage_after_a_feed_prefix(head, tail):
    parse_or_parse_error(head + tail)


@given(
    st.lists(st.tuples(xml_text, xml_text, xml_text, st.one_of(date_like, xml_text)), max_size=5),
    st.sampled_from(["rss", "atom"]),
    st.binary(max_size=64),
)
@example([("t", "a", "", "0001-01-01T00:00:00+01:00")], "rss", b"")  # #35: one bad date used to fail the feed
@example([("t", "a", "", "")], "rss", b"</feed>")  # junk holding another feed's closing tag used to fail the feed
def test_well_formed_feeds_keep_every_titled_item(entries, flavour, trailer):
    """Random text in every field of an RSS or Atom feed, plus junk after the closing tag (some CMSs append it)."""
    parts = []
    for title, link, summary, date in entries:
        t, s, d = escape(title), escape(summary), escape(date)
        if flavour == "rss":
            parts.append(f"<item><title>{t}</title><link>https://x.test/{escape(link)}</link>"
                         f"<description>{s}</description><pubDate>{d}</pubDate></item>")
        else:
            href = escape(f"https://x.test/{link}", {'"': "&quot;"})
            parts.append(f'<entry><title>{t}</title><link href="{href}"/>'
                         f"<summary>{s}</summary><updated>{d}</updated></entry>")
    if flavour == "rss":
        doc = "<rss><channel>" + "".join(parts) + "</channel></rss>"
    else:
        doc = '<feed xmlns="http://www.w3.org/2005/Atom">' + "".join(parts) + "</feed>"
    items = parse_or_parse_error(doc.encode() + b"\n" + trailer)
    assert items is not None, "a well-formed feed must parse"
    assert len(items) == sum(1 for title, *_ in entries if clean(title, 300))


@given(st.one_of(st.text(max_size=40), date_like))
@example("0001-01-01T00:00:00+01:00")  # #35: converting to UTC used to raise OverflowError
@example("9999-12-31T23:59:59-05:00")
def test_parse_date_is_none_or_utc_not_in_future(value):
    dt = parse_date(value)
    assert dt is None or (dt.utcoffset() == timedelta(0) and dt <= datetime.now(timezone.utc))


@given(st.text(max_size=300), st.integers(min_value=0, max_value=700))
@example("0000000\r0", 8)  # a cut at whitespace used to leave a trailing space
def test_clean_strips_tags_and_respects_limit(text, limit):
    out = clean(text, limit)
    assert len(out) <= limit
    assert out == out.strip() and "  " not in out


@given(st.text(max_size=200))
def test_norm_is_idempotent(text):
    assert norm(norm(text)) == norm(text)


@given(st.text(max_size=200))
def test_story_key_ignores_case_punctuation_and_spacing(title):
    key = story_key(title)
    assert re.fullmatch(r"[0-9a-f]{16}", key)
    assert story_key(f"  {title.upper()} !?") == story_key(title.upper())
    assert story_key(" - ".join(title.split())) == story_key(title)


@given(
    st.text(max_size=200),
    st.sampled_from(["utm_source", "utm_campaign", "fbclid", "gclid", "ref", "cmpid"]),
    st.text(alphabet="abcXYZ019-_.", max_size=12),
)
@example("??????????#?", "ref", "")  # #37 (Atheris): "?" before a fragment survived, so a second pass changed it
@example("https://x.test/a #x", "ref", "")  # whitespace before a fragment
@example("https://x.test/a?&&b=1", "ref", "")  # "?&&" took two passes to collapse
def test_canonical_url_is_idempotent_and_drops_tracking(url, param, value):
    once = canonical_url(url)
    assert canonical_url(once) == once
    assert "#" not in once
    assert canonical_url(f"https://x.test/a?{param}={value}") == "https://x.test/a"


@pytest.mark.parametrize("encoding", ["shift_jis", "euc-jp", "euc-kr", "gb2312", "big5", "utf8mb4"])
def test_parse_feeds_in_encodings_expat_cannot_read(encoding):
    """#37: feeds declared in a multi-byte codec (or an unknown name such as utf8mb4) used to fail the whole source."""
    title = {"shift_jis": "ランサムウェア", "euc-jp": "情報漏えい", "euc-kr": "랜섬웨어", "gb2312": "勒索软件",
             "big5": "資安事件", "utf8mb4": "勒索軟體"}[encoding]
    doc = (f'<?xml version="1.0" encoding="{encoding}"?><rss><channel><item><title>{title}</title>'
           "<link>https://x.test/a</link></item></channel></rss>")
    items = parse(doc.encode("utf-8" if encoding == "utf8mb4" else encoding))
    assert [it["title"] for it in items] == [title]


@pytest.mark.parametrize("url", [
    "https://x.test/a", "https://x.test/a?utm_source=x#top", "https://x.test/a?#top", "https://x.test/a?fbclid=1&ref=2",
    " https://x.test/a? ",
])
def test_canonical_url_same_article_same_key(url):
    """#37: the same article with tracking and an anchor must map to the same UNIQUE url as the plain link."""
    assert canonical_url(url) == "https://x.test/a"


def test_canonical_url_keeps_real_parameters():
    assert canonical_url("https://x.test/a?b=1&utm_source=x&c=2#t") == "https://x.test/a?b=1&c=2"
    assert canonical_url("https://x.test/a?utm_source=fb&id=3#top") == "https://x.test/a?id=3"


# #42: link schemes. A browser strips leading C0 controls and spaces, and removes tabs and newlines anywhere, before it
# reads the scheme; so "\x01 Java\tScript:..." is still javascript:. Build such disguises and check none gets through.
BAD_SCHEMES = st.sampled_from(["javascript", "data", "vbscript", "file", "ftp", "blob", "about", "filesystem"])
C0 = st.text(alphabet=[chr(c) for c in range(0x21)], max_size=3)
HOSTS = st.from_regex(r"\A[a-z0-9]([a-z0-9-]{0,20}[a-z0-9])?(\.[a-z0-9]{1,10}){0,3}\Z")


@st.composite
def disguised(draw, scheme):
    chars = [c.upper() if draw(st.booleans()) else c for c in scheme]  # mixed case
    for _ in range(draw(st.integers(0, 2))):  # a tab or newline inside the scheme
        chars.insert(draw(st.integers(0, len(chars))), draw(st.sampled_from(["\t", "\n", "\r"])))
    return draw(C0) + "".join(chars) + ":" + draw(st.text(max_size=40))


@given(BAD_SCHEMES.flatmap(disguised))
@example("javascript:alert(1)")
@example(" \x00JaVa\tScRiPt:alert(1)")
@example("data:text/html,<script>alert(1)</script>")
def test_web_url_rejects_non_http_schemes(url):
    assert web_url(url) is None
    assert web_url(canonical_url(url)) is None


@given(st.text(max_size=200))
@example("https://[::1/a")  # ValueError from urlsplit: rejected, not raised
@example("HTTP://x.test/a")
def test_web_url_accepts_only_absolute_http_links(url):
    out = web_url(url)
    if out is None:
        return
    parts = urlsplit(out)
    assert parts.scheme in ("http", "https") and parts.hostname
    assert not re.search(r"[\x00-\x1f\x7f]", out) and out == out.strip()
    assert web_url(out) == out  # idempotent: stored links pass the check again


@given(st.sampled_from(["http", "https", "HTTP", "Https"]), HOSTS, st.text(alphabet="abcXYZ019-_./?=&", max_size=30))
def test_web_url_keeps_ordinary_links(scheme, host, path):
    url = f"{scheme}://{host}/{path}"
    assert web_url(url) == scheme.lower() + url[len(scheme):]
