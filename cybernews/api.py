"""FastAPI service: read-only JSON API for the dashboard, health probes and metrics.

Static files are served by nginx in Docker; for local development without nginx the API
also mounts web/ at / when SERVE_STATIC=1.
"""
from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from redis import RedisError

from . import __version__, cache, db, insights
from .config import ROOT, load
from .logs import setup as setup_logging

setup_logging()
CFG = load()


@asynccontextmanager
async def lifespan(_app):
    db.pool()  # open the pool early so readiness reflects the database
    try:
        cache.bump_data_version()  # answers cached by the previous release may have another shape
    except RedisError:
        pass  # the cache is an optimisation: start without it
    yield
    db.pool().close()


app = FastAPI(title="THOTH API (Threat Horizon Observation & Tracking Hub)", version=__version__, lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

ENDPOINTS = {
    "overview": insights.overview, "articles": insights.articles, "timeline": insights.timeline,
    "heatmap": insights.heatmap, "countries": insights.countries, "cves": insights.cves,
    "keywords": insights.keywords, "sources": insights.sources, "runs": insights.runs,
    "pulse": insights.pulse, "watch": insights.watch, "companies": insights.companies, "actors": insights.actors,
}
ALLOWED = {"days", "country", "region", "category", "kind", "intel", "language", "priority", "source",
           "q", "cve", "limit", "offset", "sort", "severity", "entity", "company", "actor"}
# Redis TTLs per data type (seconds). A collection run that changes data bumps the cache
# version, so these are upper bounds, not staleness windows.
TTL = {"overview": 300, "articles": 300, "timeline": 1800, "heatmap": 1800, "countries": 1800,
       "keywords": 1800, "cves": 3600, "sources": 900, "runs": 300, "article": 1800, "meta": 21600, "pulse": 300, "watch": 300, "companies": 3600, "actors": 300}
# Browser/edge: fresh for 60 s, then served stale while revalidating in the background.
CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=300"


@app.get("/healthz", include_in_schema=False)
def healthz():
    """Liveness: the process is up."""
    return {"status": "ok", "version": __version__}


@app.get("/readyz", include_in_schema=False)
def readyz():
    """Readiness: database and cache reachable; reports collector heartbeat age."""
    checks = {}
    try:
        with db.conn() as c:
            c.execute("SELECT 1")
        checks["postgres"] = "ok"
    except Exception as exc:
        checks["postgres"] = f"error: {exc}"
    try:
        cache.client().ping()
        checks["redis"] = "ok"
        hb = cache.last_heartbeat("collector")
        checks["collector_heartbeat_age_s"] = int(time.time() - hb) if hb else None
    except Exception as exc:
        checks["redis"] = f"error: {exc}"
    ok = checks.get("postgres") == "ok" and checks.get("redis") == "ok"
    return JSONResponse(checks | {"status": "ok" if ok else "degraded"}, status_code=200 if ok else 503)


@app.get("/metrics", include_in_schema=False)
def metrics():
    with db.conn() as c:
        return PlainTextResponse(insights.metrics(c), media_type="text/plain; version=0.0.4")


@app.get("/api/meta")
def meta():
    version = cache.api_cache_version()
    cached = cache.api_cache_get("meta", {}, version)
    if cached is None:
        with db.conn() as c:
            cached = insights.meta(c, CFG)
        cache.api_cache_set("meta", {}, cached, version, ttl=TTL["meta"])
    return JSONResponse(cached, headers={"Cache-Control": CACHE_CONTROL})


@app.get("/api/article/{article_id}")
def article_detail(article_id: int):
    key = {"id": article_id}
    version = cache.api_cache_version()
    cached = cache.api_cache_get("article", key, version)
    if cached is None:
        with db.conn() as c:
            cached = insights.article(c, article_id)
        if cached is None:
            raise HTTPException(404, "article not found")
        cached = _jsonable(cached)
        cache.api_cache_set("article", key, cached, version, ttl=TTL["article"])
    return JSONResponse(cached, headers={"Cache-Control": CACHE_CONTROL})


@app.get("/api/{name}")
def endpoint(name: str, request: Request):
    if name not in ENDPOINTS:
        raise HTTPException(404, "unknown endpoint")
    params = {k: v for k, v in request.query_params.items() if k in ALLOWED}
    if any("\x00" in v for v in params.values()):  # PostgreSQL text can't hold one
        raise HTTPException(400, "parameters must not contain a null character")
    version = cache.api_cache_version()
    cached = cache.api_cache_get(name, params, version)
    if cached is not None:
        return JSONResponse(cached, headers={"X-Cache": "HIT", "Cache-Control": CACHE_CONTROL})
    try:
        with db.conn() as c:
            data = ENDPOINTS[name](c, params)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    data = _jsonable(data)
    cache.api_cache_set(name, params, data, version, ttl=TTL.get(name, 300))
    return JSONResponse(data, headers={"X-Cache": "MISS", "Cache-Control": CACHE_CONTROL})


def _jsonable(v):
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat()
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if type(v).__name__ in ("UUID", "Decimal"):
        return str(v) if type(v).__name__ == "UUID" else float(v)
    return v


if os.environ.get("SERVE_STATIC") == "1":
    app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
