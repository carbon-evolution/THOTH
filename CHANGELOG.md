# Changelog

## Unreleased

### Changed

* **Watchlist incidents** in 3D is now a staircase: one step per company with its name in a fixed column, and one block
  per report. Company names no longer overlap in smaller windows
  ([#82](https://github.com/carbon-evolution/THOTH/issues/82)).

### Fixed

* **Korean company filings (DART)** never found anything. Companies report an attack that stops their plants as a
  production halt, and only the text names the attack, as LG Energy Solution did in December 2026. THOTH now reads
  production and business halts and replies to press rumours, and looks back 7 days instead of 3
  ([#11](https://github.com/carbon-evolution/THOTH/issues/11)).
* "Hacked to death" stories are no longer cyber news. Korean stock tips on who gains from hacking fears are no longer
  incidents. A company name with a count glued to it (DHC1911万件) is recognised. Run `make reclassify` to correct stored
  articles ([#11](https://github.com/carbon-evolution/THOTH/issues/11)).
* The Papua New Guinea search no longer brings US local news and PNG picture files
  ([#11](https://github.com/carbon-evolution/THOTH/issues/11)).
* Company names that end in PLC ("Barclays PLC") are no longer filed under **OT / ICS security**. Run `make reclassify`
  to correct stored articles ([#85](https://github.com/carbon-evolution/THOTH/issues/85)).
* The 3D views of **Watchlist incidents** and **CVEs in the news** stay inside their panels on wide windows
  ([#82](https://github.com/carbon-evolution/THOTH/issues/82)).
* **CVEs in the news** shows every severity at 30 and 90 days. Critical CVEs used to fill the whole list, so medium and
  high ones disappeared, and the totals counted only the CVEs that were sent
  ([#78](https://github.com/carbon-evolution/THOTH/issues/78)).
* **Watchlist incidents** follow the 24h and 7d ranges; they always covered at least 14 days. The confirmed, claimed
  and reported incidents under **Ransomware groups** do too
  ([#80](https://github.com/carbon-evolution/THOTH/issues/80)).
* **Changes against the previous period** appear only when THOTH was already collecting then. A new installation used to
  show rises of several hundred percent ([#80](https://github.com/carbon-evolution/THOTH/issues/80)).

## v1.1.1 — 2026-12-20

Dependency updates only; THOTH itself works as in v1.1.0.

### Upgrading

* Set `VERSION=1.1.1` in `.env`, then run `make up`. If you use the monitoring dashboards, also run `make monitoring`.
* Coming from v1.0.0? Follow the v1.1.0 upgrade steps too.

### Updated

* Prometheus 3.17.0, which includes security fixes, and Redis 8.12
  ([#68](https://github.com/carbon-evolution/THOTH/pull/68), [#69](https://github.com/carbon-evolution/THOTH/pull/69)).
* fastapi 0.168.1, uvicorn 0.58.0 and the Redis client 8.2.1
  ([#76](https://github.com/carbon-evolution/THOTH/pull/76)).
* Development and CI tools: ruff 0.17.7, hypothesis 6.177.1 and the CodeQL upload action 4.39.7.

## v1.1.0 — 2026-12-20

### Upgrading

* Set `VERSION=1.1.0` in `.env`, then run `make up`.
* Collection now runs once a day at 00:00 UTC by default. An existing `.env` keeps its own
  `COLLECT_INTERVAL_MINUTES`; set it to `1440` for daily or `60` for hourly.
* Run `make reclassify` once, so stored articles get ransomware groups and the new company matches.

### New

* **Ransomware groups:** a panel and a filter for the groups behind attacks, with leak-site claims per victim country
  from ransomware.live, always marked as unverified claims ([#15](https://github.com/carbon-evolution/THOTH/issues/15)).
* **Company filter:** type a name, an alias in any script or a ticker, and every panel narrows to that company. More
  APAC vendors' CVEs are linked to their companies ([#13](https://github.com/carbon-evolution/THOTH/issues/13)).
* **More APAC incidents:** 135 more watched organisations, better use of company filings, and matching of full-width
  names ([#10](https://github.com/carbon-evolution/THOTH/issues/10)).
* **Every incident card is listed**, biggest first, and each leads with the company's most significant incident
  ([#8](https://github.com/carbon-evolution/THOTH/issues/8)).

### Collection

* One bad item no longer stops a collection run. NUL and lone surrogates are removed from headlines, snippets and
  publishers, and any other storage error is recorded as a failure of that source while the run continues
  ([#58](https://github.com/carbon-evolution/THOTH/issues/58)).
* Up to 2,000 items per source and run are kept (was 100), newest first whatever the feed's order, and a source that
  still exceeds it logs `item cap reached, oldest items dropped`. Busy CERT feeds (Microsoft, JVN, CERT-Bund) lost
  advisories before. The first run after upgrading stores more history from such feeds than usual
  ([#59](https://github.com/carbon-evolution/THOTH/issues/59)).
* `backfill --range FROM:TO` (repeatable) searches only the given dates instead of counting back from today, e.g.
  `make backfill ARGS="--range 2026-12-03:2026-12-07 --range 2026-12-11:2026-12-16"` to fill gaps in Topic Momentum
  without re-querying the days in between ([#54](https://github.com/carbon-evolution/THOTH/issues/54)).
* A malformed HTML page or feed item parses in time proportional to its size (a broken 192 KB page took 7 s), a feed
  followed by junk that repeats its closing tag keeps its items, and a failed Korea DART request is recorded as what it
  was, still without the key ([#62](https://github.com/carbon-evolution/THOTH/issues/62)).

### Sources

* Singapore coverage gaps found while checking the Changi Airport Group breach ([#52](https://github.com/carbon-evolution/THOTH/issues/52)):
  new `sg-cna-singapore` (CNA's Singapore desk; the general CNA search hit Google News' 100-item cap) and
  `sg-corp-infra` (Changi Airport, SATS, PSA, SP Group, SMRT, SBS Transit, SingPost, ST Engineering, NCS);
  `sg-pdpc` now searches news about PDPC decisions (`site:pdpc.gov.sg` returned nothing since April);
  `sg-mothership` disabled (one stale item per run, and its `/feed/` is a sitemap). Simplified Chinese keywords gain
  Singapore / Hong Kong wording (资料外泄, 资料被窃, 网安事故…), so Zaobao's 护照资料被窃 headline is no longer dropped.

### Dashboard

* A section that can't load is hidden instead of keeping the previous filters' stories, with a message and **Try again**;
  the same message replaces the blank page when the API is down on first load. **Load more** adds each page once, however
  quickly it is clicked ([#63](https://github.com/carbon-evolution/THOTH/issues/63)).

### API

* CVE, company and ransomware-group filters use their GIN indexes, a null character in a filter is a 400 instead of a
  500, and an answer read while a collection run ends is no longer cached as the new data
  ([#61](https://github.com/carbon-evolution/THOTH/issues/61)).
* nginx limits each client to 10 API requests a second with a burst of 60, then answers 429. Behind Caddy the limit
  uses the visitor's own address ([#61](https://github.com/carbon-evolution/THOTH/issues/61)).

### Security

* Article links must be absolute `http`/`https` URLs with a host. Anything else from a feed (`javascript:`, `data:`,
  `vbscript:`, relative paths, mixed-case or control-character disguises) is dropped at ingest with a
  `non-http(s) link, skipped` log line, and the dashboard renders any such stored link as plain text instead of an
  `href` ([#42](https://github.com/carbon-evolution/THOTH/issues/42)). Before this change the CSP was the only defence.
  To check rows stored earlier, run `SELECT id, source_id, url FROM articles WHERE url !~* '^https?://[^/]';` in
  `make psql`; no migration is needed (the dashboard already renders them as text). On the maintainer's instance it
  returned 0 of 45,514 rows.
* Fetched bodies are capped (#43): responses are read in chunks and refused past 20 MB, or within 6× the socket
  timeout in total, and gzip/deflate output stops at 20 MB, so an oversized response or a compression bomb fails only
  that source with a clear error that names the host. DART document ZIPs are checked for member count and size before
  they are read ([#43](https://github.com/carbon-evolution/THOTH/issues/43)).
* The API answers 400 instead of running an expensive query or failing with a 500 when `days` isn't a finite number
  in (0, 365] or `offset` is outside 0–100,000 ([#43](https://github.com/carbon-evolution/THOTH/issues/43)).

## v1.0.0 — 2026-12-06

First public release.

* **Collection:** 900+ sources in 190+ countries (RSS, Google News, CERT and government pages, CISA KEV, NVD), read in
  their local language, collected hourly with per-host rate limits and back-off. 90-day history backfill from
  Google News.
* **Classification:** 12 topics in 49 languages, priority score and severity, CVE extraction with NVD scores and KEV
  exploitation, CVE → vendor → home country.
* **Watchlist incidents:** about 2,000 companies with aliases in local scripts; reports grouped into incidents with
  a confidence level (stock-exchange filing → CERT → security press → national media). Company filings from Taiwan
  MOPS, US SEC 8-K and Korea OpenDART. Ransomware leak-site posts are shown as attacker claims, and a single report of
  a listed company disclosing an incident is enough to list it.
* **Dashboard:** region tabs and filters kept in the URL, KPI tiles, 3D globe, incident lanes and cards, 3D CVE rings
  with a patch-first list, signal stream, topic spectrum and momentum, threat flow, trending keywords, source health
  and the news feed. Plain JavaScript and canvas, no CDN, strict CSP.
* **Operations:** Docker Compose stack (PostgreSQL 17, Redis 7, FastAPI, collector, nginx), backups, optional
  Prometheus/Grafana and Caddy HTTPS profiles, CI with unit and end-to-end tests.
