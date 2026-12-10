"""Atheris (coverage-guided) fuzz target for the classify keys built from untrusted titles and URLs.

Asserts the same invariants as the Hypothesis properties in tests/test_fuzz.py:
* norm() is idempotent;
* story_key() is 16 hex digits and ignores case, punctuation and spacing;
* canonical_url() is idempotent, drops the fragment and strips tracking parameters;
* web_url() (#42) only returns absolute http(s) links with a host and no control characters, and is idempotent.

These functions are straight-line Python over re / unicodedata / hashlib (C code), so libFuzzer sees almost no edges
(cov stays in single digits): this target is a fast random property check (millions of inputs a minute), not a
coverage-guided search. It found the canonical_url fragment bug (#37) that way.

Run (linux x86_64 only, see CONTRIBUTING.md):  python fuzz/fuzz_classify.py fuzz/corpus/classify -max_total_time=60
"""
import os
import re
import sys
from urllib.parse import urlsplit

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

with atheris.instrument_imports():
    from cybernews.classify import canonical_url, norm, story_key, web_url

HEX16 = re.compile(r"[0-9a-f]{16}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
TRACKING = ["utm_source", "utm_campaign", "fbclid", "gclid", "ref", "cmpid"]


def TestOneInput(data: bytes):
    fdp = atheris.FuzzedDataProvider(data)
    param = fdp.PickValueInList(TRACKING)
    value = "".join(fdp.PickValueInList(list("abcXYZ019-_.")) for _ in range(fdp.ConsumeIntInRange(0, 12)))
    text = fdp.ConsumeUnicodeNoSurrogates(fdp.remaining_bytes())

    once = norm(text)
    assert norm(once) == once, text

    key = story_key(text)
    assert HEX16.fullmatch(key), (text, key)
    upper = text.upper()
    assert story_key(f"  {upper} !?") == story_key(upper), text
    assert story_key(" - ".join(text.split())) == key, text

    url = canonical_url(text)
    assert canonical_url(url) == url, (text, url)
    assert "#" not in url, (text, url)
    assert canonical_url(f"https://x.test/a?{param}={value}") == "https://x.test/a", (param, value)

    for candidate in (text, url):
        safe = web_url(candidate)
        if safe is not None:
            parts = urlsplit(safe)
            assert parts.scheme in ("http", "https") and parts.hostname, (candidate, safe)
            assert not CONTROL.search(safe) and safe == safe.strip(), (candidate, safe)
            assert web_url(safe) == safe, (candidate, safe)


def main():
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
