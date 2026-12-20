"""#43: untrusted responses, compressed bodies, DART ZIPs and API query bounds all have limits."""
import gzip
import io
import zipfile
import zlib
from contextlib import contextmanager

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cybernews import cache, insights
from cybernews.cache import BodyTooLarge, decode_body, read_body
from cybernews.fetchers import dart

KB = 1024


class FakeResponse:
    """Enough of http.client.HTTPResponse for HttpCache: chunked read(), headers, status."""

    def __init__(self, body: bytes, headers: dict | None = None, status: int = 200, chunk: int | None = None):
        self._buf = io.BytesIO(body)
        self.headers = headers or {}
        self.status = status
        self.reads = 0
        self._chunk = chunk

    def read(self, n: int = -1) -> bytes:
        self.reads += 1
        return self._buf.read(min(n, self._chunk) if self._chunk else n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---------- raw body ----------
def test_read_body_returns_small_bodies_whole():
    assert read_body(FakeResponse(b"x" * 100 * KB), "x.test", limit=200 * KB) == b"x" * 100 * KB


def test_read_body_stops_at_the_limit_without_reading_everything():
    r = FakeResponse(b"x" * 10 * 1024 * KB)
    with pytest.raises(BodyTooLarge, match="x.test.*1048576-byte limit"):
        read_body(r, "x.test", limit=1024 * KB)
    assert r.reads <= 1024 * KB // cache.READ_CHUNK + 1  # gave up right after crossing the cap


def test_read_body_rejects_a_declared_oversize_length_before_reading():
    r = FakeResponse(b"", {"Content-Length": str(50 * 1024 * KB)})
    with pytest.raises(BodyTooLarge, match="declares"):
        read_body(r, "x.test", limit=1024 * KB)
    assert r.reads == 0


def test_read_body_has_a_total_deadline(monkeypatch):
    clock = iter(range(0, 1000, 10))  # every chunk "takes" 10 s
    monkeypatch.setattr(cache.time, "monotonic", lambda: next(clock))
    with pytest.raises(TimeoutError, match="took too long"):
        read_body(FakeResponse(b"x" * 10 * KB, chunk=KB), "x.test", limit=1024 * KB, deadline=35)


# ---------- decompression ----------
def test_decode_body_round_trips_gzip_deflate_and_identity():
    body = b"<rss>" + b"a" * 5000 + b"</rss>"
    assert decode_body(gzip.compress(body), "gzip", "x.test") == body
    assert decode_body(gzip.compress(body), " GZIP ", "x.test") == body
    assert decode_body(zlib.compress(body), "deflate", "x.test") == body
    assert decode_body(body, "", "x.test") == body
    assert decode_body(body, "br", "x.test") == body  # not requested, passed through as before
    assert decode_body(b"", "gzip", "x.test") == b""
    # several gzip members, which gzip.decompress accepted
    assert decode_body(gzip.compress(b"ab") + gzip.compress(b"cd"), "gzip", "x.test") == b"abcd"


@pytest.mark.parametrize("encoding,compress", [("gzip", gzip.compress), ("deflate", zlib.compress)])
def test_decode_body_stops_a_compression_bomb(encoding, compress):
    bomb = compress(b"\0" * 64 * 1024 * KB)  # 64 MB of zeros in about 64 kB
    assert len(bomb) < 128 * KB
    with pytest.raises(BodyTooLarge, match="decompresses to over"):
        decode_body(bomb, encoding, "x.test", limit=1024 * KB)


def test_decode_body_bomb_split_over_gzip_members():
    member = gzip.compress(b"\0" * 600 * KB)
    with pytest.raises(BodyTooLarge):
        decode_body(member * 2, "gzip", "x.test", limit=1024 * KB)


def test_decode_body_rejects_a_truncated_stream():
    with pytest.raises(EOFError):
        decode_body(gzip.compress(b"a" * 10000)[:-12], "gzip", "x.test")


@settings(derandomize=True, max_examples=200, deadline=None)
@given(st.binary(max_size=2000), st.sampled_from(["gzip", "deflate"]))
def test_decode_body_is_bounded_on_arbitrary_bytes(data, encoding):
    """Any body either decodes to at most `limit` bytes or fails with one of the errors a source error expects."""
    try:
        out = decode_body(data, encoding, "x.test", limit=4096)
    except (BodyTooLarge, EOFError, zlib.error):
        return
    assert len(out) <= 4096


@settings(derandomize=True, max_examples=200, deadline=None)
@given(st.binary(max_size=8192), st.sampled_from([("gzip", gzip.compress), ("deflate", zlib.compress)]))
def test_decode_body_round_trips_up_to_the_limit(body, codec):
    encoding, compress = codec
    if len(body) <= 4096:
        assert decode_body(compress(body), encoding, "x.test", limit=4096) == body
    else:
        with pytest.raises(BodyTooLarge):
            decode_body(compress(body), encoding, "x.test", limit=4096)


# ---------- through HttpCache ----------
def _http(monkeypatch, response):
    h = cache.HttpCache(0, "THOTH-test", 5, 0)
    monkeypatch.setattr(h, "_open", lambda req, timeout: response)
    return h


def test_post_json_caps_compressed_bodies(monkeypatch):
    monkeypatch.setattr(cache, "MAX_DECODED_BYTES", 1024 * KB)
    bomb = gzip.compress(b"[" + b" " * 32 * 1024 * KB + b"]")
    h = _http(monkeypatch, FakeResponse(bomb, {"Content-Encoding": "gzip"}))
    with pytest.raises(BodyTooLarge) as err:
        h.post_json("https://api.example.test/x?crtfc_key=SECRET123", {})
    assert "api.example.test" in str(err.value) and "SECRET123" not in str(err.value)  # host only, never the URL


def test_post_json_caps_raw_bodies(monkeypatch):
    monkeypatch.setattr(cache, "MAX_BODY_BYTES", 1024 * KB)
    h = _http(monkeypatch, FakeResponse(b"x" * 4 * 1024 * KB))
    with pytest.raises(BodyTooLarge):
        h.post_json("https://api.example.test/x", {})


def test_post_json_reads_normal_bodies(monkeypatch):
    h = _http(monkeypatch, FakeResponse(gzip.compress(b'{"ok": 1}'), {"Content-Encoding": "gzip",
                                                                        "Content-Type": "application/json"}))
    assert h.post_json("https://api.example.test/x", {}).body == b'{"ok": 1}'


# ---------- DART ZIP ----------
def _zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_dart_text_of_reads_a_normal_document():
    doc = _zip({"1.xml": "<doc><p>해킹 사고 발생</p><style>x{}</style></doc>".encode()})
    assert dart.text_of(doc) == "해킹 사고 발생"


def test_dart_text_of_refuses_a_huge_member_before_reading_it():
    bomb = _zip({"1.xml": b"\0" * (dart.MAX_MEMBER_BYTES + 1)})
    assert len(bomb) < 64 * KB
    with pytest.raises(dart.DocumentTooLarge):
        dart.text_of(bomb)


def test_dart_text_of_caps_the_total_and_the_member_count():
    each = b"\0" * (dart.MAX_MEMBER_BYTES - 1)
    with pytest.raises(dart.DocumentTooLarge):
        dart.text_of(_zip({f"{i}.xml": each for i in range(3)}))
    with pytest.raises(dart.DocumentTooLarge, match="files"):
        dart.text_of(_zip({f"{i}.xml": b"x" for i in range(dart.MAX_MEMBERS + 1)}))


def test_dart_text_of_does_not_trust_a_lying_header():
    """A member whose header claims 10 bytes but inflates to far more is refused, not read in full."""
    doc = bytearray(_zip({"1.xml": b"A" * 100 * KB}))
    zf = zipfile.ZipFile(io.BytesIO(bytes(doc)))
    info = zf.infolist()[0]
    for off in (info.header_offset + 22, doc.rindex(b"PK\x01\x02") + 24):  # local and central file_size fields
        doc[off:off + 4] = (10).to_bytes(4, "little")
    with pytest.raises((dart.DocumentTooLarge, zipfile.BadZipFile)):
        dart.text_of(bytes(doc))


# ---------- API query bounds ----------
@pytest.mark.parametrize("value", ["0", "-1", "366", "1e9", "nan", "inf", "-inf", "abc", "7days"])
def test_days_out_of_range_is_a_value_error(value):
    with pytest.raises(ValueError, match="days"):
        insights.days_of({"days": value}, 7)


def test_days_in_range_and_default():
    assert insights.days_of({}, 7) == 7.0
    assert insights.days_of({"days": ""}, 30) == 30.0
    assert insights.days_of({"days": "0.5"}, 7) == 0.5
    assert insights.days_of({"days": "365"}, 7) == 365.0
    assert insights.days_of({"days": 90}, 7) == 90.0


@pytest.mark.parametrize("offset", ["-1", str(insights.MAX_OFFSET + 1), "9" * 30, "x"])
def test_offset_out_of_range_is_a_value_error(offset):
    with pytest.raises(ValueError):
        insights.articles(None, {"offset": offset})  # rejected before any query runs


def test_api_answers_400_for_out_of_range_parameters(monkeypatch):
    from fastapi.testclient import TestClient

    from cybernews import api

    @contextmanager
    def no_db():
        yield None

    monkeypatch.setattr(api.db, "conn", no_db)
    monkeypatch.setattr(api.cache, "api_cache_get", lambda name, params, version: None)
    client = TestClient(api.app)
    for path in ("/api/articles?days=1e308", "/api/articles?days=nan", "/api/articles?offset=999999999",
                 "/api/timeline?days=-5", "/api/watch?days=100000", "/api/companies?days=inf"):
        r = client.get(path)
        assert r.status_code == 400, (path, r.status_code, r.text)
