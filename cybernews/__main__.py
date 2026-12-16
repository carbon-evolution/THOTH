"""Command line: python -m cybernews <command>

  migrate                  apply database migrations (idempotent, safe to run concurrently)
  sources [--country TW]   list configured sources and their last status
  check  [ids...] [--country TW]   fetch sources once, bypassing the cache; nothing is stored
  collect [--only id,..] [--country TW,JP]   one collection run (fetch, classify, store)
  scheduler                long-running collection loop (the collector container)
  reclassify               re-apply keywords/scoring to stored articles
  backfill [--days 90] [--window 30] [--country DE] [--only id,..]   history via Google News date-range search + MOPS per-day filings
  prune                    delete articles past retention
  stats                    7-day summary
  export --days 1 [--country TW] [--out f.json]   articles as JSON (e.g. for the email brief)
  healthcheck collector|api       exit 0 if healthy (used by Docker healthchecks)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time

from .config import load
from .logs import setup as setup_logging


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cybernews", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("sources").add_argument("--country")
    ck = sub.add_parser("check")
    ck.add_argument("ids", nargs="*")
    ck.add_argument("--country")
    co = sub.add_parser("collect")
    co.add_argument("--only")
    co.add_argument("--country")
    co.add_argument("--force", action="store_true", help="include sources in backoff")
    bf = sub.add_parser("backfill")
    bf.add_argument("--days", type=int, default=90)
    bf.add_argument("--window", type=int, default=30)
    bf.add_argument("--country")
    bf.add_argument("--only")
    bf.add_argument("--delay", type=float, default=6.0, help="seconds between Google News requests (min 4)")
    bf.add_argument("--range", action="append", metavar="FROM:TO",
                    help="only these dates, e.g. 2026-12-03:2026-12-07 (repeatable; replaces --days)")
    for name in ("scheduler", "reclassify", "prune", "stats"):
        sub.add_parser(name)
    ex = sub.add_parser("export")
    ex.add_argument("--days", type=float, default=1)
    ex.add_argument("--country")
    ex.add_argument("--out", default="-")
    sub.add_parser("healthcheck").add_argument("target", choices=["collector", "api"])
    args = ap.parse_args(argv)

    if args.cmd == "healthcheck":
        return _healthcheck(args.target)

    setup_logging()
    errors: list[str] = []
    cfg = load(errors)
    for e in errors:
        logging.warning("config warning: %s", e)

    from . import db
    try:
        return _run(args, cfg)
    finally:
        db.close()


def _run(args, cfg) -> int:
    from . import cache, collector, db, insights

    if args.cmd == "migrate":
        db.migrate(log=lambda m: logging.info(m))
        with db.conn() as c:
            db.sync_sources(c, cfg.sources)
        logging.info("sources synced", extra={"count": len(cfg.sources)})
        try:  # a deploy can change sources/countries: drop cached API answers (meta lives 6 h)
            cache.bump_data_version()
        except Exception as exc:  # the cache is optional; never fail a migration over it
            logging.warning("could not reset the API cache", extra={"error": str(exc)})
    elif args.cmd == "sources":
        with db.conn() as c:
            for r in insights.sources(c, {})["rows"]:
                if args.country and r["country"] != args.country.upper():
                    continue
                print(f"{r['country']:<4} P{r['priority']} {r['kind']:<10} {r['type']:<5} "
                      f"{'on ' if r['enabled'] else 'off'} {r['last_status'] or '-':<6} {r['id']:<26} {r['name']}")
    elif args.cmd == "check":
        from concurrent.futures import ThreadPoolExecutor
        http = collector.make_http(cfg)
        http.ttl = 0  # bypass the freshness cache
        countries = set(args.country.upper().split(",")) if args.country else None
        todo = [s for s in cfg.sources if (not args.ids or s.id in args.ids)
                and (not countries or s.country in countries)]
        with ThreadPoolExecutor(8) as pool:
            for s, items, err, ms, _not_modified in pool.map(lambda s: collector._fetch_one(s, http, cfg), todo):
                mark = "FAIL " if err else ("EMPTY" if not items else "ok   ")
                print(f"{mark} {s.id:<26} {len(items):>3} items {ms:>5}ms  {err or (items[0]['title'][:60] if items else '')}",
                      flush=True)
    elif args.cmd == "backfill":
        t = collector.backfill(cfg, days=args.days, window_days=args.window,
                               countries=args.country.split(",") if args.country else None,
                               only=args.only.split(",") if args.only else None, delay=max(4.0, args.delay),
                               ranges=[collector.parse_range(r) for r in args.range] if args.range else None)
        print(json.dumps(t, indent=2))
    elif args.cmd == "collect":
        with collector.run_lock() as got:
            if not got:
                print("a collection is already running (scheduler holds the lock); try again later")
                return 1
            t = collector.run(cfg, only=args.only.split(",") if args.only else None,
                              countries=args.country.upper().split(",") if args.country else None,
                              force=args.force)
        print(json.dumps(t))
    elif args.cmd == "scheduler":
        collector.scheduler(cfg)
    elif args.cmd == "reclassify":
        print(json.dumps(collector.reclassify(cfg)))
    elif args.cmd == "prune":
        print(json.dumps({"deleted": collector.prune(cfg)}))
    elif args.cmd == "stats":
        with db.conn() as c:
            print(json.dumps(insights.overview(c, {"days": 7}), default=str, indent=2))
            for r in insights.countries(c, {"days": 7})["rows"]:
                print(f"  {r['country']:<4} {r['n']:>5} articles  avg score {r['avg_score']}")
    elif args.cmd == "export":
        p = {"days": args.days, "limit": 500, "sort": "score"}
        if args.country:
            p["country"] = args.country.upper()
        with db.conn() as c:
            data = json.dumps(insights.articles(c, p), ensure_ascii=False, indent=1, default=str)
        if args.out == "-":
            print(data)
        else:
            open(args.out, "w", encoding="utf-8").write(data)
    return 0


def _healthcheck(target: str) -> int:
    try:
        if target == "collector":
            from . import cache
            hb = cache.last_heartbeat("collector")
            return 0 if hb and time.time() - hb < 180 else 1
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:8000/healthz", timeout=3) as r:
            return 0 if r.status == 200 else 1
    except Exception:
        return 1


if __name__ == "__main__":
    sys.exit(main())
