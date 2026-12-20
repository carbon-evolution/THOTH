"""Fetchers against broken input: errors stay readable, parsing time stays proportional to the input."""
import time
import urllib.error

import pytest

from cybernews.fetchers import dart, feed, html


class Source:
    name = "Test"
    url = "https://x.test/list"
    timeout = 0
    link_pattern = "/news/"
    date_pattern = ""
    dated_only = False


class Page:
    def __init__(self, text):
        self._text = text

    def get(self, *_, **__):
        return self

    def text(self):
        return self._text


def test_dart_reports_the_real_error_without_the_key(monkeypatch):
    monkeypatch.setenv("DART_API_KEY", "k3y")

    class Down:
        def get(self, url, **_):
            raise urllib.error.HTTPError(url, 503, "Service Unavailable for crtfc_key=k3y", {}, None)

    with pytest.raises(Exception, match="HTTPError.*503") as e:
        dart.fetch(Source(), Down(), None)
    assert "k3y" not in str(e.value) and "k3y" not in repr(e.value)


@pytest.mark.parametrize("unit", ["<a ", '<a href="/news/1"> ', '<a href="/news/1" ', "<", "<a <b>", '<a href="/news/1'])
def test_malformed_page_parses_in_time_proportional_to_its_size(unit):
    t = time.perf_counter()
    html.fetch(Source(), Page(unit * (600_000 // len(unit))), None)
    assert time.perf_counter() - t < 3


@pytest.mark.parametrize("fn, unit", [(feed.clean, "<"), (feed.clean, "<a "), (dart.plain, "<style "), (dart.plain, "<style>a")])
def test_stripping_tags_takes_time_proportional_to_the_text(fn, unit):
    t = time.perf_counter()
    fn(unit * (600_000 // len(unit)))
    assert time.perf_counter() - t < 3


def test_listing_links_are_still_found():
    page = """<ul><li><a class='x' HREF = '/news/1'><b>First long enough title</b></A> 2026-12-03</li>
              <li><a name="top"><a href="/about">About this site, long</a></li>
              <li><a href="/news/2" title="t">Second long enough title</a> 2026-12-04</li></ul>"""
    assert [(i["url"], i["title"], i["published"].day) for i in html.fetch(Source(), Page(page), None)] == [
        ("https://x.test/news/1", "First long enough title", 3), ("https://x.test/news/2", "Second long enough title", 4)]


@pytest.mark.parametrize("junk", [b"</rss>", b"<p>x</p></rss></rss>", b"</channel></rss>", b"\xff</feed></rss>", b"&bad;<!-- </rss>"])
def test_feed_followed_by_junk_keeps_its_items(junk):
    body = b"<rss><channel><item><title>T &lt;/rss&gt;</title><link>https://x.test/1</link></item></channel></rss>\n"
    assert [i["url"] for i in feed.parse(body + junk)] == ["https://x.test/1"]


def test_truncated_feed_is_still_an_error():
    with pytest.raises(feed.ET.ParseError):
        feed.parse(b"<rss><channel><item><title>T</title></item>")
