# Security assurance case

This document argues why THOTH's security requirements hold, and where they don't yet. Every claim points to the file
that implements it, so it can be checked against the code. It covers `main` as of 2026-12-10. Report problems
privately as described in [SECURITY.md](../SECURITY.md).

## 1. What THOTH is, and its security requirements

THOTH is a self-hosted Docker Compose stack ([docker-compose.yml](../docker-compose.yml)). A **collector** fetches public
news feeds, CERT advisories, company filings and leak-site trackers. It stores headline, snippet and link in
**PostgreSQL**, caches HTTP bodies and API responses in **Redis**, and serves a read-only JSON **API** (FastAPI) behind an
**nginx** web container that also serves the static dashboard.

Security requirements:

| ID | Requirement |
|---|---|
| R1 | Untrusted content (feeds, HTML pages, filings, JSON APIs) must not compromise the collector, the database, or a dashboard viewer's browser. |
| R2 | The API is read-only: no request from a browser can change stored data. |
| R3 | Secrets (`POSTGRES_PASSWORD`, `NVD_API_KEY`, `DART_API_KEY`) never appear in the repository, logs, errors or the dashboard. |
| R4 | The datastores are not reachable from the host or the internet. |
| R5 | THOTH stores headline + snippet + link only, never full article text, ransom notes or `.onion` posts. |
| R6 | The software supply chain (dependencies, base images, CI actions) is pinned and monitored. |
| R7 | THOTH is a good citizen towards the sites it reads (rate limits, caching, back-off). |

## 2. Threat model

### Assets

- The article database (integrity matters more than confidentiality: the content is public news).
- API keys and the database password in `.env`.
- The browsers of people viewing the dashboard.
- The host running the stack (CPU, memory, disk).
- The project's reputation with the sources it reads.

### Actors

| Actor | Capability |
|---|---|
| Hostile or compromised **feed publisher** | Controls the bytes of an RSS/Atom feed, HTML page, JSON response or ZIP that the collector fetches. |
| **Network attacker** between collector and source | Can tamper with plain-HTTP sources, and with HTTPS if certificate checks were off. |
| **Dashboard visitor** | Sends arbitrary GET requests to `/api/*`. On a localhost deployment this is the operator; behind `make public` it can be anyone who passes the operator's front-door authentication. |
| **Ransomware group** | Writes the text of leak-site posts that `ransomware.live` relays. |
| **Supply-chain attacker** | Publishes a malicious package version, image tag or action tag. |

### Trust boundaries and entry points

```
 internet sources ──(1)──► collector ──► postgres / redis   (backend network: internal, no host ports)
                                 ▲
 browser ──(2)──► nginx :8080 ──(3)──► api ──► postgres / redis
 (127.0.0.1 only;  (4) Caddy :443 when `make public`)
```

1. **Inbound content**: [cybernews/cache.py](../cybernews/cache.py) (`HttpCache.get` / `post_json`), parsed by
   [fetchers/feed.py](../cybernews/fetchers/feed.py), [fetchers/html.py](../cybernews/fetchers/html.py),
   [fetchers/mops.py](../cybernews/fetchers/mops.py), [fetchers/edgar.py](../cybernews/fetchers/edgar.py),
   [fetchers/dart.py](../cybernews/fetchers/dart.py) (ZIP documents), [fetchers/kev.py](../cybernews/fetchers/kev.py),
   [fetchers/ransomwarelive.py](../cybernews/fetchers/ransomwarelive.py), [nvd.py](../cybernews/nvd.py).
2. **Browser to nginx**: [deploy/nginx/default.conf](../deploy/nginx/default.conf).
3. **nginx to API**: query strings into [cybernews/api.py](../cybernews/api.py) and
   [cybernews/insights.py](../cybernews/insights.py).
4. **Optional public front**: [deploy/caddy/Caddyfile](../deploy/caddy/Caddyfile).

Out of scope: the host OS and Docker daemon, and the operator's own `.env`. Configuration in `config/` is
maintainer-reviewed and treated as trusted.

## 3. Secure design principles applied (Saltzer & Schroeder)

| Principle | How it is applied |
|---|---|
| **Economy of mechanism** | Four runtime dependencies ([requirements.in](../requirements.in)); HTTP via the standard library `urllib`; no build step for the web UI ([web/](../web/)). |
| **Fail-safe defaults** | The dashboard binds to `127.0.0.1` only (`ports:` of `web` in [docker-compose.yml](../docker-compose.yml)); nginx answers anything but GET/HEAD on `/api/` with 403 (`limit_except` in [default.conf](../deploy/nginx/default.conf)); TLS verification is never disabled (`tls_context` in [cache.py](../cybernews/cache.py) only *adds* vetted intermediates from `config/ca/`). |
| **Complete mediation** | Every `/api/{name}` request passes one handler that drops unknown endpoints and unknown query parameters (`ENDPOINTS`, `ALLOWED` in [api.py](../cybernews/api.py)) before any SQL is built in one place (`_filters` in [insights.py](../cybernews/insights.py)). |
| **Open design** | All code, config and this threat model are public; security rests on no secret mechanism. |
| **Separation of privilege** | Branch protection requires signed commits and green `test` + `e2e` checks on `main` ([GOVERNANCE.md](../GOVERNANCE.md)). |
| **Least privilege** | App containers run as UID 10001 ([Dockerfile](../Dockerfile)) with `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, memory limits; nginx is the unprivileged image ([deploy/nginx/Dockerfile](../deploy/nginx/Dockerfile)); CI runs with `permissions: contents: read` ([ci.yml](../.github/workflows/ci.yml)). |
| **Least common mechanism** | Three networks: `backend` is `internal: true` (no internet, no host); only the collector joins `egress`; only api, nginx and the optional monitoring/Caddy join `frontend` ([docker-compose.yml](../docker-compose.yml)). |
| **Psychological acceptability** | Secure defaults need no setup: `make env` generates a random database password and sets `.env` to mode 600 ([Makefile](../Makefile)). |

## 4. How common weaknesses are countered

| Weakness | Countermeasure | Where |
|---|---|---|
| **SQL injection** (CWE-89, OWASP A03) | All values are bound parameters (`%s`). The f-strings only splice in column names and `WHERE` fragments written in the code. `sort` picks one of two fixed `ORDER BY` strings. `limit` and `offset` go through `int()`, `limit` is clamped to 1–500, and an `offset` outside 0–100,000 or a `days` that isn't a finite number in (0, 365] is answered with 400 (`days_of`). `q` either escapes `\`, `%` and `_` before `ILIKE`, or, when it is a 2–5 character `[A-Z0-9&]` acronym, becomes a word-bounded regex built from those characters only. | [insights.py](../cybernews/insights.py) `_filters`, `days_of`, `articles`, `_search_pattern` |
| **Cross-site scripting** (CWE-79, A03) | The dashboard escapes every interpolated value with `esc()` before `innerHTML`, or uses `textContent`. Article links are checked twice: `classify.web_url` drops any link that isn't an absolute `http`/`https` URL with a host before it is stored (`javascript:`, `data:`, `vbscript:`, relative paths, mixed case and control-character disguises such as `java\tscript:`), and `app.js` only turns an `http:`/`https:` URL into an `href` (`isWeb` / `href`), rendering anything else as plain text. Hypothesis and Atheris check the scheme rule. CSP `script-src 'self'` with no `unsafe-inline` blocks injected and `javascript:` script, plus `frame-ancestors 'none'` and `base-uri 'none'`. | [classify.py](../cybernews/classify.py) `web_url`; [collector.py](../cybernews/collector.py) `_store`; [web/app.js](../web/app.js) `esc`, `href`; [security-headers.inc](../deploy/nginx/security-headers.inc) |
| **XML attacks** (CWE-611 XXE, CWE-776 entity expansion) | `xml.etree.ElementTree` never resolves external entities. The bundled expat (2.9.0 in the image) has billion-laughs protection. Atheris and Hypothesis fuzz `feed.parse` on raw bytes. | [feed.py](../cybernews/fetchers/feed.py); [fuzz/fuzz_feed.py](../fuzz/fuzz_feed.py); [tests/test_fuzz.py](../tests/test_fuzz.py) |
| **Parser crashes / ReDoS** (CWE-20, CWE-1333) | Parsers of untrusted input carry Hypothesis properties and Atheris harnesses in CI. Crashers are pinned as `@example`. A failing source is recorded per source and doesn't stop the run. | [tests/test_fuzz.py](../tests/test_fuzz.py); [fuzz/](../fuzz/); `_fetch_one` in [collector.py](../cybernews/collector.py) |
| **Secrets exposure** (CWE-532, CWE-209, A02) | Keys come only from the environment (`.env`, which git ignores). `dart.py` strips the key from any exception text before it propagates. HTTP cache keys are SHA-1 hashes of the URL, so a key in a query string isn't stored as a Redis key. | [fetchers/dart.py](../cybernews/fetchers/dart.py) `fetch`; [.gitignore](../.gitignore); [cache.py](../cybernews/cache.py) `_h` |
| **Broken access control** (A01) | The API has no write endpoints. nginx denies non-GET/HEAD on `/api/`. `/metrics`, `/readyz` and `/healthz` are limited to private address ranges in nginx and return 404 through Caddy. | [api.py](../cybernews/api.py); [default.conf](../deploy/nginx/default.conf); [Caddyfile](../deploy/caddy/Caddyfile) |
| **Security misconfiguration** (A05) | Postgres and Redis have no host ports. Redis has no persistence. nginx sets `server_tokens off`, `nosniff`, `X-Frame-Options DENY`, `Referrer-Policy` and `Permissions-Policy`. Caddy adds HSTS. | [docker-compose.yml](../docker-compose.yml); [security-headers.inc](../deploy/nginx/security-headers.inc) |
| **Vulnerable components** (A06) | Hash-pinned locks (`pip-compile --generate-hashes`, `--require-hashes` installs). The Python and nginx base images are pinned by digest. Every CI action is pinned by commit SHA. Dependabot covers pip, Docker, docker-compose and Actions. CodeQL and Scorecard run on the repository. | [requirements.txt](../requirements.txt); [Dockerfile](../Dockerfile); [ci.yml](../.github/workflows/ci.yml); [dependabot.yml](../.github/dependabot.yml) |
| **Integrity of data in transit** (A08) | Certificate verification stays on (`ssl.create_default_context`). Extra roots are only vetted intermediates committed in `config/ca/`. | [cache.py](../cybernews/cache.py) `tls_context` |
| **Content and legal risk** (R5) | Snippets are capped at 600 characters (`clean`). DART snippets are 360 characters. Leak-site entries are labelled "Unverified claim", and their link is only kept if it points to `https://www.ransomware.live/`. | [feed.py](../cybernews/fetchers/feed.py) `clean`; [dart.py](../cybernews/fetchers/dart.py); [ransomwarelive.py](../cybernews/fetchers/ransomwarelive.py) |
| **Resource exhaustion** (CWE-400, CWE-409) | Bodies are read in 64 kB chunks and refused past 20 MB (a larger `Content-Length` fails before any read), within a total deadline of 6× the socket timeout. gzip and deflate are undone with `zlib.decompressobj(max_length)` and stop at 20 MB of output, so a compression bomb fails only that source with an error that names the host, never the URL. DART ZIPs are checked against the member count (50), each `ZipInfo.file_size` (10 MB) and the total (20 MB) before reading, and no member is read past its declared size. API `days` and `offset` are bounded (above). Unit tests and Hypothesis properties use oversize bodies and gzip, deflate and ZIP bombs. | [cache.py](../cybernews/cache.py) `read_body`, `decode_body`; [dart.py](../cybernews/fetchers/dart.py) `text_of`; [tests/test_limits.py](../tests/test_limits.py) |
| **Abusing sources** (R7) | Per-host delays, shared through Redis across processes; ETag and Last-Modified conditional requests; at most 3 attempts with exponential back-off and jitter that honours `Retry-After`. | [cache.py](../cybernews/cache.py) `backoff_delay`, `_open`, `get` |

## 5. Known gaps and residual risks

These are real, and they are why parts of the OpenSSF silver table in the [README](../README.md#openssf-best-practices)
are not yet green.

1. **No authentication of its own.** The dashboard relies on binding to localhost. `make public` puts it on the
   internet with HTTPS but no login, and [SECURITY.md](../SECURITY.md) asks the operator to add one. Grafana falls back
   to `admin` / `change-me` when `GRAFANA_ADMIN_PASSWORD` is unset (localhost-bound, `monitoring` profile only).
2. **One database role.** The API connects as the same Postgres owner role that runs migrations. The API is read-only
   in code, not in the database. A read-only role for the API would turn R2 into a database-enforced guarantee.
3. **Service images pinned by tag, not digest.** `postgres:17-alpine`, `redis:8.8-alpine`, Prometheus, Grafana and Caddy
   in [docker-compose.yml](../docker-compose.yml) use tags; Dependabot watches them, but a retagged image would be
   pulled unseen.
4. **`/readyz` error text.** On failure it returns the exception message, which can include host names. It is
   reachable only from private ranges.
5. **`style-src 'unsafe-inline'`** is allowed for chart colour attributes. It allows CSS injection but not script.
6. **Test coverage is 50% of statements** (measured by `pytest-cov` in the Dockerfile `test` stage). The API handlers,
   the CLI and most database code are only exercised by the end-to-end smoke test, not by unit tests.
7. **Bus factor 1** (see [GOVERNANCE.md](../GOVERNANCE.md)): no second reviewer, and no independent security review yet.

## 6. Keeping this current

Update this file when a new entry point appears (a new fetcher type, an API endpoint, a new published port), when a
gap above is closed, or when a security advisory is published.
