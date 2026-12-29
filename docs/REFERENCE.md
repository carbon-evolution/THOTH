# THOTH technical reference

<img src="../web/img/thoth-192.png" width="96" alt="THOTH emblem">

Global threat monitoring (formerly *Cyber News Observatory*). Internal names (the `cybernews` package, Docker services,
database) are unchanged.

Cybersecurity news from **Taiwan, APAC and the world** in one database and dashboard. It
collects from local-language outlets, CERTs and government/standards bodies, tags every story
by topic in **49 languages**, and flags exploited CVEs (CISA KEV).

Coverage: 711 sources for 193 countries, plus the EU, international sources and four regional bodies, organised in three tiers: **global** (security press, commercial threat research, independent
research and community intelligence), **regional** (EU agencies, APCERT, AfricaCERT, CSIRTAmericas, OIC-CERT)
and **country** (government agencies, national CERTs, then local media: cyber-specialist press,
technology media, national media and investigative outlets, in the local language). Dashboard regions: APAC, Europe,
Americas, Middle East (incl. Central Asia and the Caucasus), Africa, International.
Deepest coverage is still APAC (TW, JP, KR, SG, MY, ID, PH, VN, TH, IN, AU) with local-language media.
Keyword languages (49): af, am, ar, az, bg, bn, cs, da, de, el, en, es, fa, fi, fr, ha, he, hi, hu, id, it, ja, kk, ko, ms, ne, nl, no, pl, pt, ro, ru, si, sl, sr, sv, sw, ta, th, tl, tr, uk, ur, uz, vi, yo, zh-Hans, zh-Hant, zu. The dictionaries map onto the 12 topics: general cybersecurity → network, data breach → breach, phishing and online fraud → fraud, APT, espionage and DDoS → cyberattack, critical infrastructure → ot, privacy law → regulation. en.toml also carries the global English terms used in every language (CVSS, XSS, SSRF, C2, EDR, SIEM, Modbus, PQC, SBOM, malware families).

Runs as a Docker Compose stack: PostgreSQL (data) · Redis (cache) · collector · FastAPI · nginx.
Collection runs **daily at 00:00 UTC** (`COLLECT_INTERVAL_MINUTES=1440`; set 60 for hourly). Optional profiles add Prometheus/Grafana monitoring and Caddy HTTPS
for a server.

```bash
cd THOTH
make env        # once: creates .env with a random database password
make up         # build + start everything; dashboard at http://127.0.0.1:8787
make ps         # health of every service
make logs S=collector
```

## Architecture

```
                         ┌─────────────── egress network ────────────────┐
                         │                                               ▼
  config/sources/*.toml ─┤  collector (daily at 00:00 UTC + jitter) ──► news sites, CERTs, Google News, NVD
  config/keywords/*.toml │      │   │
                         │      │   └──► redis: HTTP body cache (TTL + ETag/304), per-host pacing,
                         │      │              run lock, heartbeat, data-version counter
                         │      ▼
                         │   postgres: sources · articles (metadata only) · kev · fetch_log ·
                         │             collection_runs   — trigram index for CJK/Hebrew/Latin search
                         │      ▲
  browser ──► nginx :8787 ──► api (FastAPI, 2 workers) ──► redis: API response cache
              static web/      /api/*, /readyz, /metrics
              micro-cache 30s
```

| Service | Image | Role | Health check |
|---|---|---|---|
| `postgres` | postgres:17-alpine | Database, volume `pgdata` | `pg_isready` |
| `redis` | redis:8.8-alpine | Cache only: no persistence, `volatile-lru`, 512 MB | `redis-cli ping` |
| `migrate` | app image | One-shot: applies `migrations/*.sql`, syncs sources | exits 0 |
| `collector` | app image | `cybernews scheduler`: daily at 00:00 UTC (+0–120 s jitter; `COLLECT_INTERVAL_MINUTES`), NVD enrichment, daily prune | Redis heartbeat < 3 min old |
| `api` | app image | FastAPI on :8000 (internal) | `/healthz` |
| `web` | nginx-unprivileged 1.31 + Alpine updates (`deploy/nginx/Dockerfile`) | Dashboard + reverse proxy, the only published port (127.0.0.1) | `/nginx-health` |

Optional profiles:

| Profile | Command | Adds |
|---|---|---|
| `monitoring` | `make monitoring` | Prometheus (scrapes `/metrics`, 3 alert rules) + Grafana on http://127.0.0.1:3001 with a provisioned dashboard; the password is in `.env` |
| `public` | `make public` (set `DOMAIN` in `.env`) | Caddy on :80/:443 with automatic HTTPS, for running the same stack on a VPS |

### Reliability

* **Schedule:** the collector checks the wall clock every 15 s, so a run missed while the Mac slept happens on wake. If the last run is older than one interval at start-up, it runs at once.
* **One run at a time:** a Postgres advisory lock that the server frees if the process dies. `make collect` uses the same lock.
* **Per request:** a per-source `timeout`, then 3 attempts with exponential full-jitter backoff on timeouts, connection errors, 429 and 5xx (`Retry-After` is honoured).
* **Per source:** a circuit breaker. After 3 consecutive failures a source waits interval × 2ⁿ (max 24 h). `make collect ARGS=--force` ignores it.
* **Freshness signals:** `last_success_at`, `consecutive_failures` and 304 counts per source, plus run durations, appear in `/metrics` and Grafana.

**Hardening:**
- App containers run as non-root (uid 10001), on a read-only root filesystem with `cap_drop: ALL` and `no-new-privileges`.
- Postgres and Redis sit on an `internal` network: no internet access and no host port.
- Only the collector joins the egress network that reaches the internet.
- nginx sends a CSP, `X-Frame-Options` and `nosniff`; `/api` accepts GET/HEAD only, and `/metrics` and `/readyz` are restricted to private networks.
- The database password lives in `.env` (mode 600, git-ignored).
- Logs are JSON lines, rotated at 10 MB × 3 per container.

### Caching

| Layer | Where | What | Lifetime |
|---|---|---|---|
| Source fetch | Redis `cn:http:*` | Raw feed/page bodies + ETag/Last-Modified (`304 Not Modified` counted per run) | 30 min fresh, 7 days for 304 revalidation |
| Host pacing | Redis `cn:host:*` | One request per host per 2 s (Google News 4 s), shared by all workers | ms TTL |
| API | Redis `cn:api:<version>:*` | JSON responses | feed/overview 5 min · charts 30 min · article 30 min · CVEs 60 min · meta 6 h; a run that changes data bumps `cn:data_version` |
| Edge | nginx `proxy_cache` | API GETs | `max-age=60, stale-while-revalidate=300`, background refresh, stale content if the API is down |
| Browser | `web/app.js` | Identical requests within 60 s; concurrent duplicates share one fetch | 60 s |

### Database

CVE enrichment: every CVE that appears in the news is looked up in the **NVD 2.0 API** (CVSS
score, severity, description), newest first: 25 per run, or 200 per run when `NVD_API_KEY` is
set in `.env` (NVD then allows 10× the request rate). **Severity** for each article is *critical* for an exploited (KEV) CVE, a
CVSS 9+ CVE or score 11+; *high* for score 8+ or CVSS 7+; *medium* for score 5+; otherwise *low*.

Versioned SQL migrations in `migrations/`, applied in order under an advisory lock and
tracked in `schema_migrations`. Articles store **metadata only** (headline, snippet, link,
topics[], keywords[], cves[], score, published_at), never the full text. GIN indexes cover the
arrays, and a `pg_trgm` index serves multilingual substring search.

## Dashboard

Plain HTML/CSS/JS in `web/` (no build step, no CDN, strict CSP). Everything filters together and the filters live in the URL.

| Panel | Shows |
|---|---|
| KPI cards | articles, critical, high priority, exploited CVEs, countries, healthy sources. Numbers count up; sparklines draw in with a running light; exploited CVEs = radar sweep, countries = spinning globe, sources = health ring |
| Global threat picture | canvas globe with filled country shapes (`web/countries.json`, Natural Earth 1:50m) and a dot texture (`web/land-dots.json`). Each reporting country rises as a translucent glass block: height = stories, red = has critical stories; glass pins tag the top countries. Arcs = countries sharing a CVE or story. Drag to rotate, click to filter. Medium/High/Critical gauges below |
| Countries | each row has a small floating glass 3D silhouette of the country (height = stories); bars fill and shimmer, critical counts pulse |
| Signal stream | glowing stems with glass beads per time bucket on a glass floor; high priority reflected below, critical beads red (`/api/pulse`). A light source travels along the floor and lights the stems above and below like optical fibre |
| Topic spectrum | 3D dotted terrain on a flat glass floor (topic × day, height = stories) with glass pins at each topic's peak; drag to tilt. Below it, a straight barcode strip with one line per tagged story (critical/high marked); the glass lens sliding along the strip magnifies the terrain directly above it |
| Topic momentum | full-width animated ribbons, stories per topic per day |
| Threat flow | full width: top countries → topics they report |
| Trending keywords + source health | side by side. Source health: one strip per region (or per source type, switchable), one tick per source sorted healthy → failing, with the share working and a "Needs attention" list of failing sources and their last error |
| Watchlist incidents | right below the globe, as a 3D "incident spread" (switch to Cards for the card list): a staircase with one equal-height step per incident (biggest at the top, names in a fixed column), all starting at the incident's first report so steps compare how fast stories spread (time since the first report on a √ scale: first report, +1 h, +6 h, +1 day, +3 days, +7 days). One block per report, coloured by source tier (official/filing, security press, tech & investigative, national media); reports close in time stack up, so bursts rise; a company filing carries a flag. A playhead replays the spread on load (↻ Replay to run it again). Hover a block for the outlet, headline, time and origin; click opens the report. Click a company to show its full card beside the scene. Each incident also lists its CVEs (named in its reports, or in the company's own products via `config/vendors.toml`) |
| CVEs in the news | below the watchlist: tiles, a "Vendor based in" filter, then a rotating 3D "reactor" (switch to List for the card lanes). Rings = what to act on (inner: exploited, CISA KEV → CVSS 9+ → 7–8.9 → other), wedges = the vendor's home country (labels at the rim; click one, or a filter chip, to swing it to the front), one light stem per CVE: height steps by severity (critical > high > medium > low, a small rise within each step by score, a stub when not scored; a CVSS scale post at the left), bead size = news stories, pulsing floor ring = exploited (double = ransomware), a radar beam sweeps the floor. Hover a bead for details and arcs to the same vendor's other CVEs; click to filter the feed. A "Patch first" list beside it (exploited → ransomware → news attention) lights up its CVE in the scene. Drag to rotate or tilt; still with reduced motion |
| Activity feed | full width |

Light and dark themes; `prefers-reduced-motion` stops the animation, and canvases pause while scrolled out of view.
The 3D pieces live in `web/viz3d.js`. Rebuild the map data from Natural Earth (public domain) with
`python3 scripts/geo/countries.py ne_50m_admin_0_countries.geojson web/countries.json` and
`python3 scripts/geo/land_dots.py ne_110m_land.geojson web/land-dots.json`.

### Watchlist incidents: catching a company breach fast

The "Watchlist incidents" panel (top of the dashboard, `/api/watch`) answers "did something happen at company X, and how
sure are we?" in one card per incident, instead of 30 separate headlines in 9 languages.

1. **Primary source first: the company's own filing.**
   * Taiwan: listed (TWSE) and OTC (TPEx) companies must file a material-information notice (重大訊息) for a major
     cyber incident. `tw-twse-mops` and `tw-tpex-mops` (type `mops`) read the exchanges' OpenAPI on every collection run and keep only
     cyber filings.
   * US: since December 2023, Form 8-K Item 1.05 (material cybersecurity incident); many companies file updates under
     Item 8.01. `us-sec-8k-cyber` and `us-sec-8k-item105` (type `edgar`) use the EDGAR full-text search (no key; the
     SEC asks clients to identify themselves, and the collector's generic User-Agent carries no personal data).
     Earnings releases that only mention an old incident are skipped.
   * Korea: `kr-dart-cyber` (type `dart`, key `DART_API_KEY` in `.env` only) reads OpenDART exchange disclosures and keeps
     those whose title, or for "management matters", production or business halts and rumour replies the document
     text, reports hacking or a data leak. No Korean rule requires these, so it stays quiet: SK Telecom and Yes24 did
     not name their 2025 attacks in their filings, LG Energy Solution did (production halt, 2026-12-07). Korea's
     breach facts come mostly from PIPC and KISA (`kr-pipc`, `kr-kisa`).
   * A filing by a company that is not on the watchlist still gets its own incident card.
   * Not added: Japan TDnet (no free API), Hong Kong, Singapore, India, Australia (only unofficial interfaces, and cyber
     incidents are rarely separate notices), EU/UK (breach notices go privately to regulators). Example: Foxconn's filing of 2026-12-02 18:13 Taipei,
   "有關集團部分資訊系統遭受攻擊之說明" (an explanation that some of the group's IT systems were attacked).
2. **Every name, every script.** `config/watchlist.toml` lists companies with their aliases (Foxconn = Hon Hai = 鴻海 =
   鸿海 = 富士康 = フォックスコン = 폭스콘). Each article is tagged with the companies it names (`articles.entities`), and
   searching any alias finds the reports in every language.
3. **One incident, not 30 headlines.** Reports on the same company within 4 days form one incident. A single
   report counts only if it comes from an official source that names the company in its headline (CERT
   daily digests that just mention a vendor are ignored).
4. **Confidence**, strongest first: *company filing with the exchange* → *official source* → *company confirmed, per the
   press* → *corroborated by 3+ outlets incl. security press* → *attacker claim, not confirmed* → *few reports*.
5. **Sources in trust order:** official → security press & research → tech & investigative media → national media, one
   entry per outlet. The headline is an English report from the most trusted tier that leads with the company's name.
   Each card also shows who reported first, a timeline of the reports and an "All N reports" link.

To follow a customer or prospect, add it to `config/watchlist.toml`, then `make up && make reclassify`.

## Operations

| Task | Command |
|---|---|
| Collect now | `make collect` · `make collect ARGS="--country TW,JP"` |
| Test sources (nothing stored) | `make check ARGS="tw-ithome"` · `make check ARGS="--country KR"` |
| After editing keywords | `make reclassify` |
| Summary | `make stats` |
| Health + Prometheus metrics | `make health` (`/readyz`, `/metrics`) |
| SQL shell / Redis shell | `make psql` · `make redis-cli` |
| Backup / restore | `make backup` (keeps 14 in `backups/`) · `make restore FILE=backups/….dump` |
| Lint + unit tests | `make test` (Dockerfile `test` stage) |
| Validate compose / nginx / Caddy / Prometheus configs | `make validate` |
| Monitoring / public HTTPS | `make monitoring` · `make public` |
| Pin dependencies | edit `requirements.in` / `requirements-dev.in`, then `make lock` → hashed `requirements.txt` / `requirements-dev.txt` (`ARGS="--upgrade"` to bump) |
| Stop / wipe | `make down` · `make clean` (asks before deleting the volume) |

API docs (OpenAPI): http://127.0.0.1:8787/api/docs. CI: `.github/workflows/ci.yml` builds the
test stage, then starts the stack, collects a sample and runs `scripts/smoke.sh`.

## Adding sources

Sources are data, not code. Edit `config/sources/<cc>.toml`, using `_TEMPLATE.toml` as the
model. The source types are:

* **rss**: the site's own feed (best).
* **gnews**: a Google News search limited to one site, in the source's language. It covers
  mainstream outlets that have no cyber-only feed. `query = "*"` takes everything the site published.
* **html**: a listing page plus a `link_pattern` regex (optionally `date_pattern`).
* **kev**: the CISA KEV catalogue.

Each source has a **kind**, which is its trust class: `gov` and `cert` are official (they add 1 to
the importance score), `research` is a university or independent institute, `vendor` is
security-company research, `community` is community intelligence, `news` is the security
press and `mainstream` is general media. A country with no fetchable CERT site is
followed "in the news": a `gnews` query that names the CERT or the country plus cyber words.
These sources are `mainstream`, because they report media coverage rather than official statements.
Country names and regions live in `cybernews/countries.py`. Regional bodies use
private-use codes: XP (APAC), XA (Africa), XL (Americas) and XM (Middle East).
A source in a language without a keyword file (pt, it, ar, ...) needs an explicit `query`.

Local outlets without a usable feed are grouped per country into one `gnews` query,
`(site:a OR site:b ...) (local cyber words)`, so one request covers up to six outlets. The publisher
of each item is still recorded. Media kinds: `news` is the cyber-specialist press, `tech` is technology media,
`mainstream` is national media and `investigative` is investigative or digital-rights outlets.

`every_hours` spreads low-volume sources over the day. A source with `every_hours = 6` is fetched in one
fixed hour of every six, chosen from a hash of its id. Google News allows about one request every 4 s,
so the registry is tuned to about 200 Google News requests an hour, roughly 13 minutes of each run.
Taiwan and official sources stay hourly. Background media in core countries runs every 2 h, official
sites elsewhere every 3 h, and small-market media every 6 h.
With the default daily schedule (`COLLECT_INTERVAL_MINUTES=1440`) every source is fetched on every run, because a
source is always due when the collection interval is at least its `every_hours`. A full daily run takes about 40
minutes, most of it in Google News.

`config/` is baked into the image, so after editing it run `make up` (rebuild) and then
`make check ARGS="<id>"` or `make check ARGS="--country MY,TH"`. `make up` also clears the
API cache, so new countries appear in the dashboard at once.

Some government sites cannot be fetched from outside their country or are not indexed by
Google News every week (Vietnam's AIS/NCSC, the Philippines' CICC and DICT, CyberSecurity
Malaysia). These are followed through news coverage instead: a `gnews` source with a `query` naming
the agency, and "(in the news)" in its name. Feeds that give no item date (MyCERT) are dated
from the text ("Published date: 22 November 2026"); non-standard date formats are parsed too.

Keywords: each `config/keywords/<lang>.toml` holds the 12 topic ids plus an `_ambiguous`
list. Ambiguous words, such as 漏洞 meaning "loophole", still tag a topic but cannot on their
own pull a mainstream story in. "PLC" counts as a controller only when the text shows it is one, because British-style
company names end in PLC too ("Barclays PLC").

**Importance score (0–15):**
- priority: P1 3 · P2 2 · P3 1
- +1 for a CVSS 7+ CVE, +2 for CVSS 9+
- the highest topic weight
- 0.5 for each extra topic
- 1 for gov/CERT sources
- 1 for naming a CVE
- 2 for each CVE in KEV

A score of 8 or more counts as "high priority".

## Legal and etiquette

Only headlines, short snippets and links are stored. Fetches identify the client, are paced
per host and cached, so each site is hit at most every 30 minutes. Before switching a site to
`html` scraping, check its robots.txt and terms.

## Roadmap

* English translation of titles and summaries (`title_en`/`summary_en` columns are ready).
* Grouping one story across languages (today only identical headlines are grouped).
* Watchlist alerts (email or push) when a watched company gets a new incident; Japan TDnet filings.
* Native-speaker review of the starter dictionaries for af, am, ha, yo, zu, si, kk, uz and az.
* A source-coverage page (countries covered of 195, sources failing, per-source volume).
* Feeding an email brief from `cybernews export --days 1`.
* AI summaries and IOC extraction (asynchronous, local LM Studio/Ollama or a hosted API).
* A Go port of the API or collector if load ever outgrows Python.

### CVE → vendor → country

Each CVE in the news is linked to the company that makes the affected product, and that company's home country
(`cybernews/vendors.py`, data in `config/vendors.toml`, ~230 vendors). Evidence, in order: CISA KEV's vendor field,
NVD's CPE configurations (stored in `cve_meta.cpe_vendors`, migration 0004), then the first vendor or product name in
NVD's description or the headlines. `entity = "<watchlist id>"` links a vendor to a watched company. "Vendor based in"
is where the vendor is headquartered, not where the news came from (the flags on each card show that). Add a vendor
to `config/vendors.toml` when one shows up under "Not identified", then `make up`.

### Filtering by country

Clicking a country (globe, country list or the Country menu) filters every panel. The map and per-country panels
(globe, heat map, country list, live views) keep to the outlet's country; the other panels widen the filter on purpose:

* **Stories, overview, timeline and keywords:** that country's news **and** reports from anywhere about watched
  companies based there (`config/watchlist.toml` `country`), so Japan also lists Reuters on Asahi. A story listed only
  for that reason carries an "about <company>" label. A region filter works the same way (`insights._filters(...,
  companies=True)`).
* **CVEs in the news:** CVEs reported in that country's news (or in reports about its watched companies) **or** in
  products made by vendors based there (each CVE says which in its tooltip), so Taiwan also shows D-Link, Moxa,
  Synology flaws reported abroad.
* **Watchlist incidents:** incidents at companies based in that country. Incidents elsewhere that its news covered are
  listed on one line ("Also in Japan's news: 🇹🇼 Foxconn, 1 of 33 reports"; click to list those local reports), so a
  single local article does not make a foreign company's incident look local.
* **Source health:** only that country's sources (a region filter shows the region's).

A panel with nothing for that country says so (for example, no CVE IDs appeared in Singapore's news) instead of going
blank. Responses that arrive after the filters changed again are dropped, so a slow answer for the previous country
never paints over the current one.

### Branding

The dashboard is **THOTH** (Threat Horizon Observation & Tracking Hub). The emblem lives in `web/img/` (`thoth-32/64`
favicons, `thoth-128/192` header and touch icon), cropped from the artwork at 768 px. The header wordmark is CSS only
(no web font). Internal names (`cybernews` package, Compose project, database) were not renamed.

### API workers

uvicorn runs 2 workers with `--timeout-worker-healthcheck 30`: a worker busy with a heavy request missed the default
5 s supervisor ping, got killed and left its query running, which snowballed into 504s. Keep per-request work well under
that (every dashboard endpoint answers in under 1 s for 90 days); `articles_source_idx` (migration 0005) keeps source
health fast.

### History backfill

RSS feeds only carry their latest items, so a new source (or a new install) starts with a few days of news. Google
News sources can be backfilled: `make backfill ARGS="--days 90"` re-runs each Google News search over past date windows
(`after:`/`before:`, 30 days each, split in two when a window returns a full page) and stores the results through the
same classify/score/watchlist path as a normal collection. Inserts dedupe on URL, so it is safe to re-run.

* It waits while the scheduled collection runs (it only peeks at the run lock, so the scheduler never skips a cycle) and
  shares the cross-process Google News rate limit (`--delay`, 6 s by default, never under 4).
* It does not update source health, and does not cache fetched pages in Redis.
* `--country DE` or `--only de-spiegel,de-golem` narrows it. RSS-only sources (e.g. heise, CERT-Bund) are not
  backfilled: their feeds have no history.
* All 530 Google News sources over 90 days take several hours. Collection pauses while the Mac sleeps.

### Performance notes

* **Name matching** (watchlist companies, CVE vendors) uses `classify.AliasIndex`: the text is split into
  letter/digit runs once and only aliases whose longest run occurs are tested, with patterns compiled on first use.
  Same results as testing every alias (a unit test compares both), about 37x faster with 435 companies.
* **Motion budget** (`MOTION` in `web/viz3d.js`): ambient animation runs at 30 fps while the page is in use and stops
  after 45 s without input or while the tab is hidden; CSS loops pause through `html.still`. Input wakes everything.
  An always-open dashboard tab otherwise kept a CPU core busy all day.
* **Backfill splitting** counts only results dated inside the window: on narrow windows Google pads the page with
  the latest stories and ignores the dates, which used to split a busy source into ~90 requests.

