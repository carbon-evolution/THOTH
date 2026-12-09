"""Atheris (coverage-guided) fuzz target for the feed parser: raw bytes in, as served by a third-party server.

Asserts the same invariants as the Hypothesis properties in tests/test_fuzz.py:
* parse() returns well-formed items or raises only ET.ParseError (which the collector reports as a source error);
* parse_date() returns None or an aware UTC datetime that is not in the future;
* clean() strips surrounding whitespace, collapses runs of spaces and respects its limit.

Run (linux x86_64 only, see CONTRIBUTING.md):  python fuzz/fuzz_feed.py fuzz/corpus/feed -max_total_time=60
"""
import os
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

with atheris.instrument_imports():
    from cybernews.fetchers.feed import clean, parse, parse_date

ITEM_KEYS = {"url", "title", "summary", "published", "publisher"}


def check_date(dt):
    assert dt is None or (dt.utcoffset() == timedelta(0) and dt <= datetime.now(timezone.utc)), dt


def check_items(items):
    assert isinstance(items, list)
    for it in items:
        assert set(it) == ITEM_KEYS, it
        assert it["url"] and it["title"], it
        assert len(it["title"]) <= 300 and len(it["summary"]) <= 600 and len(it["publisher"]) <= 120, it
        check_date(it["published"])


def TestOneInput(data: bytes):
    # The whole input is a feed body.
    try:
        items = parse(data)
    except ET.ParseError:
        items = None
    if items is not None:
        check_items(items)

    # The same bytes, decoded, drive the text helpers.
    fdp = atheris.FuzzedDataProvider(data)
    limit = fdp.ConsumeIntInRange(0, 700)
    text = fdp.ConsumeUnicodeNoSurrogates(len(data))
    check_date(parse_date(text))
    out = clean(text, limit)
    assert len(out) <= limit and out == out.strip() and "  " not in out, (text, limit, out)


def main():
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
