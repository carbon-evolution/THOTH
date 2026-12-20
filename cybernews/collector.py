"""Collection: fetch every enabled source in parallel, classify, store in PostgreSQL.

* `run()`        one collection: sources -> classify -> store -> NVD enrichment -> rescore.
* `scheduler()`  long-running loop for the collector container. Runs are aligned to the
                 wall clock (every COLLECT_INTERVAL_MINUTES, default 1440 = daily at 00:00 UTC)
                 plus a random 0..COLLECT_JITTER_SECONDS offset. The loop checks the clock
                 every 15 s, so a run missed while the Mac slept happens on wake.
Only one run at a time: a PostgreSQL advisory lock held on a dedicated connection, which
the server releases automatically if the collector dies.
Failing sources back off exponentially (circuit breaker) instead of being hit every hour.
"""
from __future__ import annotations

import logging
import os
import random
import signal
import threading
import time
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import psycopg

from . import cache, db, nvd
from .classify import ActorMatcher, Classifier, EntityMatcher, canonical_url, severity, story_key, web_url
from .config import REGIONS, Config, Source
from .fetchers import FETCHERS, feed, gnews, kev, mops

log = logging.getLogger("cybernews.collector")
RUN_LOCK_ID = 727002
BACKOFF_CAP = timedelta(hours=24)


# ---------- pure helpers (unit-tested) ----------
MAX_URL_BYTES = 2000  # longer links (some Google News redirects) are skipped, not stored

def next_boundary(now: datetime, interval_minutes: int) -> datetime:
    """Next wall-clock instant aligned to the interval, counted from midnight UTC
    (60 -> every top of the hour, 120 -> 00:00, 02:00, ...)."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elapsed = (now - midnight).total_seconds()
    step = interval_minutes * 60
    return midnight + timedelta(seconds=(int(elapsed // step) + 1) * step)


def backoff_until(now: datetime, consecutive_failures: int, interval_minutes: int) -> datetime | None:
    """When a failing source may be tried again. Failures 1-2: next cycle (transient);
    from the 3rd: interval * 2^(n-2), capped at 24 h."""
    if consecutive_failures < 3:
        return None
    wait = timedelta(minutes=interval_minutes) * 2 ** (consecutive_failures - 2)
    cap = BACKOFF_CAP
    if timedelta(minutes=interval_minutes) >= BACKOFF_CAP:
        cap -= timedelta(hours=1)  # daily runs: be due again by the next run, which may start a little earlier
    return now + min(wait, cap)


# ---------- building blocks ----------
def make_http(cfg: Config) -> cache.HttpCache:
    st, co = cfg.settings["storage"], cfg.settings["collector"]
    return cache.HttpCache(st["cache_ttl_minutes"], co["user_agent"], co["timeout_seconds"],
                           co["per_host_delay_seconds"], dict(co.get("host_delays", {})))


def make_classifier(cfg: Config) -> Classifier:
    return Classifier(cfg.keywords, {c.id: c.weight for c in cfg.categories})


def make_entities(cfg: Config) -> EntityMatcher:
    """Watched companies, with the ransomware groups (actors.toml) matcher riding along as .actors."""
    m = EntityMatcher(cfg.watchlist)
    m.actors = ActorMatcher(cfg.actors)
    return m


def interval_minutes() -> int:
    return max(5, int(os.environ.get("COLLECT_INTERVAL_MINUTES", 1440)))


def _fetch_one(source: Source, http: cache.HttpCache, cfg: Config):
    t0 = time.monotonic()
    try:
        items = FETCHERS[source.type](source, http, cfg)
        resp = http.last_response()
        return source, items, None, int((time.monotonic() - t0) * 1000), bool(resp and resp.not_modified)
    except Exception as exc:  # one bad source must never stop the run
        return source, [], f"{type(exc).__name__}: {exc}"[:500], int((time.monotonic() - t0) * 1000), False


@contextmanager
def run_lock():
    """Yields True if this process holds the cluster-wide collection lock."""
    with psycopg.connect(db.dsn(), autocommit=True) as c:
        got = c.execute("SELECT pg_try_advisory_lock(%s)", (RUN_LOCK_ID,)).fetchone()[0]
        try:
            yield got
        finally:
            if got:
                c.execute("SELECT pg_advisory_unlock(%s)", (RUN_LOCK_ID,))


def _score_row(clf: Classifier, m, src: Source, kev_set: set, cvss: dict) -> tuple[float, str]:
    kev_hits = sum(1 for x in m.cves if x in kev_set)
    scores = [cvss[x] for x in m.cves if cvss.get(x) is not None]
    max_cvss = max(scores) if scores else None
    s = clf.score(m, src.priority, src.kind, kev_hits, max_cvss)
    return s, severity(s, kev_hits, max_cvss)


def _rescore(c, clf: Classifier, cfg: Config, where: str = "TRUE", args=(), drop_irrelevant=False) -> dict:
    by_id = {s.id: s for s in cfg.sources}
    ents = make_entities(cfg)
    kev_set = {r["cve"] for r in c.execute("SELECT cve FROM kev")}
    cvss = {r["cve"]: r["cvss_score"] for r in c.execute("SELECT cve, cvss_score FROM cve_meta")}
    stats = {"checked": 0, "removed": 0}
    for row in c.execute(f"SELECT id, source_id, title, summary FROM articles WHERE {where}", args).fetchall():
        stats["checked"] += 1
        src = by_id.get(row["source_id"])
        m = clf.classify(row["title"], row["summary"] or "")
        if drop_irrelevant and src and src.needs_filter and not m.relevant:
            c.execute("DELETE FROM articles WHERE id=%s", (row["id"],))
            stats["removed"] += 1
            continue
        if not src:
            continue
        s, sev = _score_row(clf, m, src, kev_set, cvss)
        c.execute("UPDATE articles SET categories=%s, keywords=%s, cves=%s, score=%s, severity=%s, entities=%s, actors=%s "
                  "WHERE id=%s",
                  (list(m.categories), m.keywords, m.cves, s, sev, ents.find(row["title"], row["summary"] or ""),
                   ents.actors.find(row["title"], row["summary"] or "", m.categories), row["id"]))
    c.commit()
    return stats


# ---------- one collection run ----------
def _scheme(url: str) -> str:
    """What a rejected link starts with, for the log line (never the whole link: it is untrusted text)."""
    head = url.strip()[:16]
    return head.split(":", 1)[0].lower()[:12] + ":" if ":" in head else "(relative)"


def storable(text: str) -> str:
    """`text` without what PostgreSQL cannot hold: NUL, and lone surrogates (JSON "\\ud800"), which have no UTF-8 form."""
    return text.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")


def newest(items: list[dict], limit: int) -> list[dict]:
    """The `limit` most recent items. Feeds are not always newest first (#59). Undated items count as new."""
    if len(items) <= limit:
        return items
    latest = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(items, key=lambda it: it["published"] or latest, reverse=True)[:limit]


def _store(c, source: Source, items: list[dict], clf: Classifier, ents: EntityMatcher, kev_set: set, cvss: dict,
           cutoff: datetime, started: datetime) -> tuple[int, int]:
    """Classify, score and insert fetched items (headline + snippet + link only). Returns (new, kept)."""
    new = kept = 0
    for it in items:
        it = {**it, "title": storable(it["title"]), "summary": storable(it["summary"] or ""),
              "publisher": storable(it.get("publisher") or "")}
        m = clf.classify(it["title"], it["summary"])
        if source.needs_filter and not m.relevant:
            continue
        pub = it["published"] or started
        if pub < cutoff:
            continue
        url = web_url(canonical_url(it["url"]))
        # javascript:, data:, a relative path, a lone surrogate...: never stored, never an href (#42)
        if url is None or url != storable(url):
            log.warning("non-http(s) link, skipped", extra={"source": source.id, "scheme": _scheme(it["url"])})
            continue
        if len(url.encode()) > MAX_URL_BYTES:  # the unique url index cannot hold it (btree row limit ~2.7 kB)
            log.warning("url too long, skipped", extra={"source": source.id, "bytes": len(url.encode())})
            continue
        kept += 1
        s, sev = _score_row(clf, m, source, kev_set, cvss)
        row = {
            "url": url, "source_id": source.id,
            "publisher": it.get("publisher") or source.name,
            # an item may carry its own country (a leak-site claim: the victim's), else the source's
            "country": it.get("country") or source.country,
            "region": REGIONS.get(it["country"], source.region) if it.get("country") else source.region,
            "language": source.language, "kind": source.kind,
            "priority": source.priority, "title": it["title"],
            "summary": it["summary"], "story_key": story_key(it["title"]),
            "categories": list(m.categories), "keywords": m.keywords, "cves": m.cves,
            "score": s, "severity": sev, "published_at": pub,
            "entities": ents.find(it["title"], it["summary"]),
            "actors": ents.actors.find(it["title"], it["summary"], m.categories),
        }
        if db.insert_article(c, row, upgrade_int=source.type == "ransomwarelive"):
            new += 1
    return new, kept


def _store_kev(c, rows: list[tuple]) -> None:
    with c.cursor() as cur:
        cur.executemany(
            """INSERT INTO kev VALUES (%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (cve) DO UPDATE SET vendor=EXCLUDED.vendor, product=EXCLUDED.product,
                 name=EXCLUDED.name, date_added=EXCLUDED.date_added,
                 due_date=EXCLUDED.due_date, ransomware_use=EXCLUDED.ransomware_use""",
            [(r[0], r[1], r[2], r[3], r[4] or None, r[5] or None, r[6]) for r in rows])


def is_due(source, now: datetime, every_minutes: int = 60) -> bool:
    """True when this hour is the source's slot; the slot is spread over the cycle by a hash of the id.
    When collection runs no more often than the source's cycle (e.g. daily), every run is its slot."""
    n = max(1, source.every_hours)
    return n == 1 or n * 60 <= every_minutes or (int(now.timestamp() // 3600) % n) == zlib.crc32(source.id.encode()) % n


def run(cfg: Config, only: list[str] | None = None, countries: list[str] | None = None,
        force: bool = False) -> dict:
    http = make_http(cfg)
    clf = make_classifier(cfg)
    ents = make_entities(cfg)
    co = cfg.settings["collector"]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=cfg.settings["storage"]["retention_days"])
    run_id = uuid.uuid4()
    every = interval_minutes()

    sources = [s for s in cfg.sources if s.enabled]
    if only:
        sources = [s for s in sources if s.id in only]
    if countries:
        sources = [s for s in sources if s.country in countries]
    if not (force or only):  # low-volume sources: only in their own hour of each `every_hours` cycle
        sources = [s for s in sources if is_due(s, now, every)]

    totals = {"run_id": str(run_id), "sources": len(sources), "ok": 0, "failed": 0, "skipped": 0,
              "not_modified": 0, "seen": 0, "new": 0, "cves_enriched": 0}
    with db.conn() as c:
        db.sync_sources(c, cfg.sources)
        # Circuit breaker: leave sources in backoff alone unless forced or explicitly selected.
        if not (force or only):
            blocked = {r["id"] for r in c.execute(
                "SELECT id FROM sources WHERE next_attempt_at > now()")}
            totals["skipped"] = sum(1 for s in sources if s.id in blocked)
            sources = [s for s in sources if s.id not in blocked]
        # KEV first (fresh CVE flags); Google News last (one rate-limited host).
        sources.sort(key=lambda s: (s.type != "kev", s.type == "gnews"))
        c.execute("INSERT INTO collection_runs(id, started_at, sources) VALUES (%s, %s, %s)",
                  (run_id, now, len(sources)))
        c.commit()
        kev_set = {r["cve"] for r in c.execute("SELECT cve FROM kev")}
        cvss = {r["cve"]: r["cvss_score"] for r in c.execute("SELECT cve, cvss_score FROM cve_meta")}
        failures = {r["id"]: r["consecutive_failures"] for r in
                    c.execute("SELECT id, consecutive_failures FROM sources")}

        with ThreadPoolExecutor(max_workers=co["max_workers"]) as pool:
            futures = [pool.submit(_fetch_one, s, http, cfg) for s in sources]
            for fut in as_completed(futures):
                source, items, error, ms, not_modified = fut.result()
                started = datetime.now(timezone.utc)
                recent = newest(items, co["max_items_per_source"])
                if len(recent) < len(items):
                    log.warning("item cap reached, oldest items dropped",
                                extra={"source": source.id, "dropped": len(items) - len(recent)})
                new = kept = 0
                try:  # a savepoint: what one source cannot store is rolled back and fails only that source (#58)
                    with c.transaction():
                        if source.type == "kev" and kev.fetch.kev_rows:
                            _store_kev(c, kev.fetch.kev_rows)
                            kev_set = {r[0] for r in kev.fetch.kev_rows}
                        new, kept = _store(c, source, recent, clf, ents, kev_set, cvss, cutoff, started)
                except Exception as exc:
                    log.exception("storing failed", extra={"source": source.id})
                    error = f"{type(exc).__name__}: {exc}"[:500]
                error = storable(error) if error else None
                status = "error" if error else ("ok" if items else "empty")
                n_fail = failures.get(source.id, 0) + 1 if error else 0
                db.record_fetch(c, run_id, source.id, started, ms, status, len(items), new, error,
                                not_modified, n_fail, backoff_until(started, n_fail, every) if error else None)
                c.commit()
                totals["seen"] += len(items)
                totals["new"] += new
                totals["not_modified"] += int(not_modified)
                totals["failed" if error else "ok"] += 1
                log.info("source fetched", extra={"source": source.id, "status": status, "items": len(items),
                                                  "kept": kept, "new": new, "ms": ms, "not_modified": not_modified,
                                                  "error": error})

        # Enrich CVEs seen in the news with NVD scores, then rescore the affected articles.
        try:
            enriched = nvd.enrich(c, http, cfg)
        except Exception:
            log.exception("nvd enrichment failed")
            enriched = []
        if enriched:
            _rescore(c, clf, cfg, "cves && %s", (enriched,))
        totals["cves_enriched"] = len(enriched)

        c.execute("""UPDATE collection_runs SET finished_at=now(), ok=%s, failed=%s, items_seen=%s, items_new=%s,
                     skipped=%s, not_modified=%s, cves_enriched=%s WHERE id=%s""",
                  (totals["ok"], totals["failed"], totals["seen"], totals["new"], totals["skipped"],
                   totals["not_modified"], totals["cves_enriched"], run_id))
        c.commit()
    # Invalidate API caches only when the data actually changed.
    if totals["new"] or enriched:
        cache.bump_data_version()
    log.info("collection finished", extra=totals)
    return totals


# ---------- history backfill (Google News date-range search) ----------
FULL_PAGE = 90  # Google News RSS returns at most ~100 items: a window this full is split in two


def _wait_for_scheduler() -> None:
    """Wait while the hourly collection runs. Only peeks at the lock (never holds it), so the scheduler is never
    made to skip a cycle."""
    while True:
        with run_lock() as free:
            if free:
                return
        time.sleep(30)


ARCHIVE_PAGES = 20  # at most 20 pages of history per source (Blogger: 150 posts a page)


def _backfill_archive(c, source, http, since: datetime, clf, ents, kev_set, cvss, cutoff, totals) -> tuple[int, int]:
    """Page through a source's history feed, newest first, until the items are older than `since`."""
    start, new_total, requests = 1, 0, 0
    for _ in range(ARCHIVE_PAGES):
        started = datetime.now(timezone.utc)
        try:
            items = feed.parse(http.get(source.archive.format(start=start), timeout=source.timeout or None).body)
        except Exception as exc:
            totals["failed"] += 1
            log.warning("backfill page failed", extra={"source": source.id, "start": start, "error": str(exc)[:200]})
            break
        requests += 1
        totals["requests"] += 1
        if not items:
            break
        keep = [it for it in items if it["published"] and it["published"] >= since]
        new, _ = _store(c, source, keep, clf, ents, kev_set, cvss, cutoff, started)
        c.commit()
        totals["seen"] += len(items)
        new_total += new
        if len(keep) < len(items):  # reached posts older than the window
            break
        start += len(items)
    return new_total, requests


def _is_mops_history(source) -> bool:
    """MOPS's per-day listing covers TWSE and TPEx boards together, so the TWSE source stands for both."""
    return source.type == "mops" and "tpex" not in source.url


def _backfill_mops(c, source, http, days: int, clf, ents, kev_set, cvss, cutoff, totals) -> tuple[int, int]:
    """One listing request per calendar day (all boards at once), then a detail request per cyber headline."""
    new_total, requests = 0, 0
    for day in mops.history_days(days, datetime.now(mops.TAIPEI).date()):
        started = datetime.now(timezone.utc)
        try:
            items = mops.fetch_day(http, day)
        except Exception as exc:
            totals["failed"] += 1
            log.warning("backfill day failed", extra={"source": source.id, "day": day.isoformat(), "error": str(exc)[:200]})
            continue
        requests += 1
        totals["requests"] += 1
        new, _ = _store(c, source, items, clf, ents, kev_set, cvss, cutoff, started)
        c.commit()
        totals["seen"] += len(items)
        new_total += new
    return new_total, requests


def parse_range(text: str) -> tuple[date, date]:
    """'2026-12-03:2026-12-07' -> (2026-12-03, 2026-12-07), both days inclusive (pure)."""
    a, sep, b = text.partition(":")
    if not sep:
        raise ValueError(f"range must be FROM:TO (YYYY-MM-DD:YYYY-MM-DD), got {text!r}")
    after, before = date.fromisoformat(a.strip()), date.fromisoformat(b.strip())
    if before < after:
        raise ValueError(f"range ends before it starts: {text!r}")
    return after, before


def backfill_windows(today: date, days: int, window_days: int,
                     ranges: list[tuple[date, date]] | None = None) -> list[tuple[date, date]]:
    """Google News date windows to search (pure). Explicit `ranges` replace the days-back windows; each range is
    searched as after:FROM-1 before:TO+1, because Google's after:/before: are exclusive."""
    if ranges:
        return [(a - timedelta(days=1), b + timedelta(days=1)) for a, b in sorted(ranges)]
    end = today + timedelta(days=1)
    return [(end - timedelta(days=min(days, d + window_days)), end - timedelta(days=d))
            for d in range(0, days, window_days)]


def backfill(cfg: Config, days: int = 90, window_days: int = 30, countries: list[str] | None = None,
             only: list[str] | None = None, delay: float = 6.0,
             ranges: list[tuple[date, date]] | None = None) -> dict:
    """Re-run every Google News source over past date windows, and page through the history feed of RSS sources
    that name one (`archive`, e.g. Blogger sites), and walk MOPS's per-day listing of material-information filings
    (cyber ones only, TWSE + TPEx); other RSS feeds keep no history and are skipped.

    Serialised with the scheduler: waits while an hourly collection holds the run lock, so the two never hit
    news.google.com at once. Does not touch source health (no record_fetch). Safe to re-run: inserts dedupe on URL.
    """
    http = make_http(cfg)
    http.host_delays["news.google.com"] = max(delay, http.host_delays.get("news.google.com", 4))
    http.host_delays["mops.twse.com.tw"] = max(3.0, http.host_delays.get("mops.twse.com.tw", 0))
    http.store = False  # each date window is fetched once: don't fill Redis with week-long cached bodies
    clf, ents = make_classifier(cfg), make_entities(cfg)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=cfg.settings["storage"]["retention_days"])
    sources = [s for s in cfg.sources if s.enabled and (s.type == "gnews" or s.archive or _is_mops_history(s))]
    if only:
        sources = [s for s in sources if s.id in only]
    if countries:
        sources = [s for s in sources if s.country in countries]
    totals = {"sources": len(sources), "requests": 0, "seen": 0, "new": 0, "failed": 0, "split": 0}
    base = backfill_windows(now.date(), days, window_days, ranges)
    if ranges:  # archive / MOPS walkers go back to the earliest requested day
        days = (now.date() - min(a for a, _ in ranges)).days + 1
    with db.conn() as c:
        kev_set = {r["cve"] for r in c.execute("SELECT cve FROM kev")}
        cvss = {r["cve"]: r["cvss_score"] for r in c.execute("SELECT cve, cvss_score FROM cve_meta")}
        for n, source in enumerate(sources, 1):
            _wait_for_scheduler()
            if source.type == "mops":
                src_new, src_req = _backfill_mops(c, source, http, days, clf, ents, kev_set, cvss, cutoff, totals)
                totals["new"] += src_new
                log.info("backfill source done", extra={"source": source.id, "n": n, "of": len(sources),
                                                           "new": src_new, "requests": src_req})
                continue
            if source.archive:
                src_new, src_req = _backfill_archive(c, source, http, now - timedelta(days=days), clf, ents, kev_set,
                                                     cvss, cutoff, totals)
                totals["new"] += src_new
                log.info("backfill source done", extra={"source": source.id, "n": n, "of": len(sources),
                                                           "new": src_new, "requests": src_req})
                continue
            queue, src_new, src_req = list(base), 0, 0
            while queue:
                after, before = queue.pop(0)
                started = datetime.now(timezone.utc)
                try:
                    items = gnews.fetch(source, http, cfg, window=(after, before))
                except Exception as exc:
                    if "429" in str(exc):  # rate limited: cool down, then retry this window once
                        log.warning("backfill rate limited, pausing", extra={"source": source.id})
                        time.sleep(180)
                        try:
                            items = gnews.fetch(source, http, cfg, window=(after, before))
                        except Exception as exc2:
                            totals["failed"] += 1
                            log.warning("backfill window failed", extra={"source": source.id, "error": str(exc2)[:200]})
                            continue
                    else:
                        totals["failed"] += 1
                        log.warning("backfill window failed", extra={"source": source.id, "error": str(exc)[:200]})
                        continue
                totals["requests"] += 1
                src_req += 1
                # When a narrow window has few real matches, Google pads the page with the latest stories and ignores
                # the dates: only results dated inside the window count towards a full page worth splitting.
                inside = sum(1 for it in items if it["published"] and after <= it["published"].date() <= before)
                if inside >= FULL_PAGE and (before - after).days > 2:
                    mid = after + (before - after) / 2
                    queue[:0] = [(after, mid), (mid, before)]
                    totals["split"] += 1
                new, _ = _store(c, source, items, clf, ents, kev_set, cvss, cutoff, started)
                c.commit()
                totals["seen"] += len(items)
                src_new += new
            totals["new"] += src_new
            log.info("backfill source done", extra={"source": source.id, "n": n, "of": len(sources), "new": src_new,
                                                       "requests": src_req})
        enriched: list[str] = []
        for _ in range(20):  # NVD scores for the new CVEs, in batches
            try:
                got_ = nvd.enrich(c, http, cfg)
            except Exception:
                log.exception("nvd enrichment failed")
                break
            if not got_:
                break
            enriched += got_
            _rescore(c, clf, cfg, "cves && %s", (got_,))
        totals["cves_enriched"] = len(enriched)
        c.commit()
    if totals["new"] or totals["cves_enriched"]:
        cache.bump_data_version()
    log.info("backfill finished", extra=totals)
    return totals


def prune(cfg: Config) -> int:
    days = cfg.settings["storage"]["retention_days"]
    with db.conn() as c:
        n = c.execute("DELETE FROM articles WHERE published_at < now() - make_interval(days => %s)",
                      (days,)).rowcount
        c.execute("DELETE FROM fetch_log WHERE started_at < now() - interval '90 days'")
        c.execute("DELETE FROM collection_runs WHERE started_at < now() - interval '90 days'")
        c.commit()
    if n:
        cache.bump_data_version()
    log.info("prune finished", extra={"deleted": n})
    return n


def reclassify(cfg: Config) -> dict:
    """Re-apply keywords, CVSS/KEV scoring and severity to every stored article."""
    with db.conn() as c:
        stats = _rescore(c, make_classifier(cfg), cfg, drop_irrelevant=True)
    cache.bump_data_version()
    return stats


def scheduler(cfg: Config) -> None:
    """Long-running loop for the collector container."""
    every = interval_minutes()
    jitter = int(os.environ.get("COLLECT_JITTER_SECONDS", 120))
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())

    def beat():
        while not stop.is_set():
            try:
                cache.heartbeat("collector", ttl=180)
            except Exception as exc:
                log.warning("heartbeat failed", extra={"error": str(exc)})
            stop.wait(60)
    threading.Thread(target=beat, daemon=True).start()

    # Catch up at start if the last finished run is older than one interval.
    with db.conn() as c:
        last = c.execute("SELECT max(finished_at) AS t FROM collection_runs").fetchone()["t"]
    now = datetime.now(timezone.utc)
    due = now if not last or now - last > timedelta(minutes=every) else next_boundary(now, every)
    if due > now:
        due += timedelta(seconds=random.randint(0, jitter))
    last_prune = 0.0
    log.info("scheduler started", extra={"interval_minutes": every, "next_run": due.isoformat()})

    while not stop.is_set():
        if datetime.now(timezone.utc) >= due:
            try:
                with run_lock() as got:
                    if got:
                        run(cfg)
                        if time.time() - last_prune > 86400:
                            prune(cfg)
                            last_prune = time.time()
                    else:
                        log.info("another collection holds the lock; skipping this cycle")
            except Exception:
                log.exception("collection cycle failed")
            due = next_boundary(datetime.now(timezone.utc), every) + timedelta(seconds=random.randint(0, jitter))
            log.info("next run scheduled", extra={"next_run": due.isoformat()})
        stop.wait(15)  # wall-clock check: survives host sleep without drifting
    log.info("scheduler stopped")
