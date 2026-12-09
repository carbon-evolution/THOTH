"""PostgreSQL access: connection pool, versioned migrations, writes used by the collector."""
from __future__ import annotations

import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import ROOT, Source

MIGRATIONS = ROOT / "migrations"
_pool: ConnectionPool | None = None


def dsn() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set (see .env.example)")
    return url


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(dsn(), min_size=1, max_size=int(os.environ.get("DB_POOL_MAX", 10)),
                               kwargs={"row_factory": dict_row, "autocommit": False},
                               name="cybernews", open=True,
                               timeout=float(os.environ.get("DB_POOL_TIMEOUT", 10)))
    return _pool


def close() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def conn():
    with pool().connection() as c:
        yield c


def migrate(log=print) -> list[str]:
    """Apply migrations/NNNN_*.sql in order, each in its own transaction.

    An advisory lock makes concurrent starts safe (only one migrator runs).
    """
    applied_now = []
    with psycopg.connect(dsn(), autocommit=True) as c:
        c.execute("SELECT pg_advisory_lock(727001)")
        try:
            c.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                           version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())""")
            done = {r[0] for r in c.execute("SELECT version FROM schema_migrations")}
            for f in sorted(MIGRATIONS.glob("*.sql")):
                version = f.stem
                if version in done:
                    continue
                with c.transaction():
                    c.execute(f.read_text(encoding="utf-8"))
                    c.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (version,))
                applied_now.append(version)
                log(f"migration applied: {version}")
        finally:
            c.execute("SELECT pg_advisory_unlock(727001)")
    if not applied_now:
        log("database schema up to date")
    return applied_now


def sync_sources(c: psycopg.Connection, sources: list[Source]) -> None:
    """Upsert the registry; sources removed from config are disabled, never deleted."""
    with c.cursor() as cur:
        cur.executemany(
            """INSERT INTO sources(id,name,country,region,language,priority,kind,type,url,focus,enabled,intel)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, country=EXCLUDED.country,
                 region=EXCLUDED.region, language=EXCLUDED.language, priority=EXCLUDED.priority,
                 kind=EXCLUDED.kind, type=EXCLUDED.type, url=EXCLUDED.url, focus=EXCLUDED.focus,
                 enabled=EXCLUDED.enabled, intel=EXCLUDED.intel, updated_at=now()""",
            [(s.id, s.name, s.country, s.region, s.language, s.priority, s.kind, s.type,
              s.url or (f"site:{s.site}" if s.site else s.query), s.focus, s.enabled, s.intel or None) for s in sources],
        )
        cur.execute("UPDATE sources SET enabled=false WHERE NOT (id = ANY(%s))", ([s.id for s in sources],))
    c.commit()


UPGRADE_INT = """ON CONFLICT (url) DO UPDATE SET source_id=EXCLUDED.source_id, publisher=EXCLUDED.publisher,
               country=EXCLUDED.country, region=EXCLUDED.region, kind=EXCLUDED.kind, priority=EXCLUDED.priority,
               title=EXCLUDED.title, summary=EXCLUDED.summary, story_key=EXCLUDED.story_key,
               categories=EXCLUDED.categories, keywords=EXCLUDED.keywords, score=EXCLUDED.score,
               severity=EXCLUDED.severity, published_at=EXCLUDED.published_at, entities=EXCLUDED.entities,
               actors=EXCLUDED.actors
           WHERE articles.country = 'INT' AND EXCLUDED.country <> 'INT'"""


def insert_article(c: psycopg.Connection, a: dict, upgrade_int: bool = False) -> bool:
    """Insert one classified article; False if its URL is already stored. upgrade_int: a stored copy filed under INT
    (the ransomware.live RSS has no victim country) is replaced by this country-specific one."""
    row = c.execute(
        """INSERT INTO articles(url,source_id,publisher,country,region,language,kind,priority,title,
               summary,story_key,categories,keywords,cves,score,severity,published_at,entities,actors)
           VALUES(%(url)s,%(source_id)s,%(publisher)s,%(country)s,%(region)s,%(language)s,%(kind)s,
               %(priority)s,%(title)s,%(summary)s,%(story_key)s,%(categories)s,%(keywords)s,%(cves)s,
               %(score)s,%(severity)s,%(published_at)s,%(entities)s,%(actors)s) """
        + (UPGRADE_INT if upgrade_int else "ON CONFLICT (url) DO NOTHING") + " RETURNING id",
        {"actors": [], **a},
    ).fetchone()
    return row is not None


def record_fetch(c: psycopg.Connection, run_id, source_id: str, started, ms: int, status: str,
                 seen: int, new: int, error: str | None, not_modified: bool = False,
                 consecutive_failures: int = 0, next_attempt_at=None) -> None:
    c.execute(
        """INSERT INTO fetch_log(run_id,source_id,started_at,duration_ms,status,items_seen,items_new,error)
           VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
        (run_id, source_id, started, ms, status, seen, new, error))
    common = (started, status, seen, error, ms, not_modified, consecutive_failures, next_attempt_at)
    sets = """last_run=%s, last_status=%s, last_items=%s, last_error=%s, last_duration_ms=%s,
              last_not_modified=%s, consecutive_failures=%s, next_attempt_at=%s"""
    if status != "error":
        c.execute(f"UPDATE sources SET {sets}, ok_runs=ok_runs+1, last_success_at=%s WHERE id=%s",
                  (*common, started, source_id))
    else:
        c.execute(f"UPDATE sources SET {sets}, fail_runs=fail_runs+1 WHERE id=%s", (*common, source_id))
