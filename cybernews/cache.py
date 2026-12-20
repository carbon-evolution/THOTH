"""Redis-backed caching and coordination.

* HttpCache  - fetched bodies with a freshness TTL, ETag/Last-Modified revalidation (HTTP 304)
               and per-host politeness shared by every collector process.
* api_cache  - JSON responses keyed by endpoint + params + data version; a collection run
               bumps the version, so the dashboard never shows stale numbers for long.
* lock       - a single-holder lock (one collection run at a time).
* heartbeat  - liveness signal from the collector, read by its healthcheck and /healthz.

Keys: cn:http:body:<sha1>, cn:http:meta:<sha1>, cn:http:fresh:<sha1>, cn:host:<host>,
      cn:api:<version>:<sha1>, cn:data_version, cn:lock:<name>, cn:heartbeat:<name>
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import random
import socket
import ssl
import time
import urllib.error
import urllib.request
import uuid
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import redis

_client: redis.Redis | None = None
STALE_KEEP = 7 * 86400  # keep bodies a week for conditional requests
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 3
# Untrusted responses are bounded (#43): the largest real body (KEV, ransomware.live) is a few MB, and up to
# max_workers fetches run at once inside the collector's 512 MB.
MAX_BODY_BYTES = 20 * 1024 * 1024     # bytes read from the socket
MAX_DECODED_BYTES = 20 * 1024 * 1024  # after gzip / deflate: a compression bomb stops here
READ_CHUNK = 64 * 1024
READ_DEADLINE_FACTOR = 6  # a whole body must arrive within 6x the socket timeout (a slow drip can't hold a worker)


class BodyTooLarge(Exception):
    """A response, or its decompressed form, is over the cap. Fails that source only; the message names the host
    and the limit, never the URL (query strings can hold API keys)."""


def read_body(r, host: str, limit: int = MAX_BODY_BYTES, deadline: float | None = None) -> bytes:
    """Read a response in chunks, stopping as soon as it is over `limit` bytes or past `deadline` (time.monotonic)."""
    declared = (r.headers.get("Content-Length") or "").strip()
    if declared.isdigit() and int(declared) > limit:
        raise BodyTooLarge(f"response from {host} declares {int(declared)} bytes, over the {limit}-byte limit")
    buf = bytearray()
    while chunk := r.read(READ_CHUNK):
        buf += chunk
        if len(buf) > limit:
            raise BodyTooLarge(f"response from {host} is over the {limit}-byte limit")
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError(f"response from {host} took too long to arrive ({len(buf)} bytes so far)")
    return bytes(buf)


def decode_body(raw: bytes, encoding: str, host: str, limit: int = MAX_DECODED_BYTES) -> bytes:
    """Undo Content-Encoding gzip / deflate, stopping at `limit` output bytes. Like gzip.decompress, a gzip body may
    hold several members; a truncated stream is an error, as before."""
    enc = (encoding or "").strip().lower()
    if enc in ("gzip", "x-gzip"):
        wbits = 16 + zlib.MAX_WBITS
    elif enc == "deflate":
        wbits = zlib.MAX_WBITS
    else:
        return raw
    if not raw:
        return raw  # an empty body labelled gzip (as gzip.decompress(b"") allowed)
    out, data = bytearray(), raw
    while True:
        d = zlib.decompressobj(wbits)
        out += d.decompress(data, limit + 1 - len(out))
        if len(out) > limit or d.unconsumed_tail:
            raise BodyTooLarge(f"response from {host} decompresses to over the {limit}-byte limit")
        if not d.eof:
            raise EOFError(f"compressed response from {host} ended before the end of the stream")
        data = d.unused_data
        if wbits == zlib.MAX_WBITS or not data:
            return bytes(out)


def backoff_delay(attempt: int, retry_after: str | None = None, base: float = 2.0, cap: float = 60.0) -> float:
    """Seconds to wait before retry `attempt` (1-based): Retry-After if given, else
    exponential backoff with full jitter (base * 2^(attempt-1), capped)."""
    if retry_after:
        try:
            return min(float(retry_after), cap)
        except ValueError:
            pass  # HTTP-date form: fall back to exponential
    return random.uniform(0, min(cap, base * 2 ** (attempt - 1)))


def client() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
                                       socket_timeout=5, socket_connect_timeout=5,
                                       health_check_interval=30)
    return _client


def _h(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()


BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "\
             "Chrome/131.0 Safari/537.36"


def source_headers(source) -> dict | None:
    """Per-source request headers: a browser User-Agent for the few sites that refuse THOTH's own."""
    return {"User-Agent": BROWSER_UA} if getattr(source, "browser_ua", False) else None


CA_DIR = Path(__file__).resolve().parent.parent / "config" / "ca"


@functools.cache
def tls_context() -> ssl.SSLContext:
    """System roots plus the vetted intermediates in config/ca/ (for sites that omit theirs). Verification stays on."""
    ctx = ssl.create_default_context()
    for pem in sorted(CA_DIR.glob("*.pem")) if CA_DIR.is_dir() else ():
        ctx.load_verify_locations(cafile=str(pem))
    return ctx


@dataclass
class Response:
    url: str
    status: int
    body: bytes
    from_cache: bool
    content_type: str = ""
    not_modified: bool = False  # server answered 304: nothing new since the last fetch

    def text(self) -> str:
        enc = "utf-8"
        if "charset=" in self.content_type:
            enc = self.content_type.split("charset=")[-1].split(";")[0].strip() or enc
        try:
            return self.body.decode(enc, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


class HttpCache:
    def __init__(self, ttl_minutes: int, user_agent: str, timeout: int,
                 per_host_delay: float, host_delays: dict | None = None):
        self.r = client()
        self.ttl = int(ttl_minutes * 60)
        self.ua = user_agent
        self.timeout = timeout
        self.delay = per_host_delay
        self.host_delays = host_delays or {}
        import threading
        self._local = threading.local()  # last response per worker thread
        self.store = True  # False: fetch without caching bodies (one-shot history backfill)

    def last_response(self) -> "Response | None":
        return getattr(self._local, "last", None)

    def _wait_for_host(self, host: str) -> None:
        """Atomic SET NX PX acts as a cross-process token: one request per host per delay."""
        ms = int(self.host_delays.get(host, self.delay) * 1000)
        while not self.r.set(f"cn:host:{host}", 1, nx=True, px=ms):
            left = self.r.pttl(f"cn:host:{host}")
            time.sleep(max(left, 50) / 1000)

    def _open(self, req: urllib.request.Request, timeout: float):
        """urlopen with retries on timeouts, connection errors, 429 and 5xx."""
        host = urlsplit(req.full_url).netloc
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._wait_for_host(host)
            try:
                return urllib.request.urlopen(req, timeout=timeout, context=tls_context())
            except urllib.error.HTTPError as e:
                if e.code not in RETRY_STATUS or attempt == MAX_ATTEMPTS:
                    raise
                time.sleep(backoff_delay(attempt, e.headers.get("Retry-After")))
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError):
                if attempt == MAX_ATTEMPTS:
                    raise
                time.sleep(backoff_delay(attempt))
        raise RuntimeError("unreachable")

    def _read(self, r, req: urllib.request.Request, timeout: float | None) -> bytes:
        """The decoded body, capped in size (raw and decompressed) and in total time."""
        host = urlsplit(req.full_url).hostname or "?"
        deadline = time.monotonic() + READ_DEADLINE_FACTOR * (timeout or self.timeout)
        raw = read_body(r, host, MAX_BODY_BYTES, deadline)
        return decode_body(raw, r.headers.get("Content-Encoding", ""), host, MAX_DECODED_BYTES)

    def post_json(self, url: str, payload: dict, timeout: float | None = None) -> Response:
        """POST a JSON body (never cached; same per-host pacing and retries as `get`)."""
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={
            "User-Agent": self.ua, "Content-Type": "application/json", "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate"})
        with self._open(req, timeout or self.timeout) as r:
            raw = self._read(r, req, timeout)
            self._local.last = Response(url, r.status, raw, False, r.headers.get("Content-Type", ""))
        return self._local.last

    def get(self, url: str, force: bool = False, timeout: float | None = None,
            headers: dict | None = None) -> Response:
        k = _h(url)
        body_k, meta_k, fresh_k = f"cn:http:body:{k}", f"cn:http:meta:{k}", f"cn:http:fresh:{k}"
        meta = {m.decode(): v.decode() for m, v in self.r.hgetall(meta_k).items()}
        if not force and self.ttl and self.r.exists(fresh_k):
            body = self.r.get(body_k)
            if body is not None:
                self._local.last = Response(url, int(meta.get("status", 200)), body, True, meta.get("content_type", ""))
                return self._local.last

        req = urllib.request.Request(url, headers={
            "User-Agent": self.ua,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, "
                      "application/json, text/html;q=0.9, */*;q=0.5",
            "Accept-Encoding": "gzip, deflate",
            **(headers or {}),
        })
        have_body = self.r.exists(body_k)
        if have_body and meta.get("etag"):
            req.add_header("If-None-Match", meta["etag"])
        if have_body and meta.get("last_modified"):
            req.add_header("If-Modified-Since", meta["last_modified"])

        try:
            with self._open(req, timeout or self.timeout) as r:
                raw = self._read(r, req, timeout)
                status, headers = r.status, r.headers
        except urllib.error.HTTPError as e:
            if e.code == 304 and have_body:
                self.r.set(fresh_k, 1, ex=max(self.ttl, 1))
                self.r.expire(body_k, STALE_KEEP)
                self._local.last = Response(url, 304, self.r.get(body_k), True, meta.get("content_type", ""), True)
                return self._local.last
            raise

        if not self.store:
            self._local.last = Response(url, status, raw, False, headers.get("Content-Type", ""))
            return self._local.last
        new_meta = {"status": status, "fetched_at": int(time.time()),
                    "etag": headers.get("ETag") or "", "last_modified": headers.get("Last-Modified") or "",
                    "content_type": headers.get("Content-Type", "")}
        p = self.r.pipeline()
        p.set(body_k, raw, ex=STALE_KEEP)
        p.delete(meta_k)
        p.hset(meta_k, mapping=new_meta)
        p.expire(meta_k, STALE_KEEP)
        if self.ttl:
            p.set(fresh_k, 1, ex=self.ttl)
        p.execute()
        self._local.last = Response(url, status, raw, False, new_meta["content_type"])
        return self._local.last


# ---------- API response cache ----------
def data_version() -> str:
    v = client().get("cn:data_version")
    return v.decode() if v else "0"


def bump_data_version() -> None:
    client().incr("cn:data_version")


def api_cache_version() -> str | None:
    """The data version a request starts with, or None when Redis is down. Read it before querying and pass it to
    both api_cache_get and api_cache_set: an answer read before a collection run ends must not be stored under the
    version that run creates."""
    try:
        return data_version()
    except redis.RedisError:
        return None


def api_cache_get(name: str, params: dict, version: str | None):
    if version is None:
        return None
    try:
        raw = client().get(f"cn:api:{version}:{_h(name + json.dumps(params, sort_keys=True))}")
        return json.loads(raw) if raw else None
    except redis.RedisError:
        return None  # cache is an optimisation, never a dependency


def api_cache_set(name: str, params: dict, value, version: str | None, ttl: int = 300) -> None:
    if version is None:
        return
    try:
        client().set(f"cn:api:{version}:{_h(name + json.dumps(params, sort_keys=True))}",
                     json.dumps(value, default=str), ex=ttl)
    except redis.RedisError:
        pass


# ---------- coordination ----------
@contextmanager
def lock(name: str, ttl: int = 300):
    """Yields True if acquired. The holder renews the TTL every ttl/3 seconds, so a crashed
    or killed holder frees the lock within `ttl` (no long-lived stale locks). Released only
    by its owner (compare-and-delete / compare-and-expire in Lua)."""
    import threading

    token = uuid.uuid4().hex
    key = f"cn:lock:{name}"
    r = client()
    got = r.set(key, token, nx=True, ex=ttl)
    done = threading.Event()

    def renew():
        while not done.wait(ttl / 3):
            try:
                r.eval("if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('expire',KEYS[1],ARGV[2]) end return 0",
                       1, key, token, ttl)
            except redis.RedisError:
                pass

    if got:
        threading.Thread(target=renew, daemon=True, name=f"lock-{name}").start()
    try:
        yield bool(got)
    finally:
        done.set()
        if got:
            r.eval("if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('del',KEYS[1]) end return 0",
                   1, key, token)


def heartbeat(name: str, ttl: int) -> None:
    client().set(f"cn:heartbeat:{name}", int(time.time()), ex=ttl)


def last_heartbeat(name: str) -> int | None:
    v = client().get(f"cn:heartbeat:{name}")
    return int(v) if v else None
