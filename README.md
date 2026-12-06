<p align="center">
  <img src="web/img/thoth-256.png" width="180" alt="THOTH emblem: an ibis inside a radar ring">
</p>

<h1 align="center">THOTH</h1>
<p align="center"><b>Threat Horizon Observation &amp; Tracking Hub</b><br>
Global threat monitoring from local-language news, CERT alerts and company filings</p>

---

THOTH is a self-hosted dashboard that collects cybersecurity news from **800+ sources in 190+ countries**, in the
local language. Sources include government agencies, national CERTs, security press and national media. THOTH
tags every story by topic in **49 languages**, links CVEs to the vendors and countries behind them, and groups reports
about the same company into incidents, so you can see a breach spreading across the world's media.

It runs entirely on your own machine as a Docker Compose stack. It needs no cloud account, and API keys are optional.

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.13-3776AB.svg">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-API-009688.svg">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-17-336791.svg">
  <img alt="Redis" src="https://img.shields.io/badge/Redis-7-DC382D.svg">
  <img alt="Docker Compose" src="https://img.shields.io/badge/Docker-Compose-2496ED.svg">
  <img alt="Languages" src="https://img.shields.io/badge/languages-49-8A2BE2.svg">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green.svg"></a>
  <a href="https://github.com/carbon-evolution/THOTH/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/carbon-evolution/THOTH/actions/workflows/ci.yml/badge.svg"></a>
</p>

### What makes THOTH different?

- **🌍 Local-language first:** sources are read in their own language (Korean, Japanese, Arabic, Hindi, Persian,
  Portuguese and 43 more), so a breach shows up when the local press breaks it, not days later in English.
- **🏢 Company incidents, not just headlines:** reports that name the same watched company are grouped into one
  incident, ranked by how trustworthy the best source is (stock-exchange filing → CERT → security press → national media).
- **🩹 Patch-first CVE view:** CVEs in the news are ranked by exploitation (CISA KEV), ransomware use and CVSS, and
  mapped to the vendor and the vendor's home country.
- **🔒 Private by design:** it runs on your own machine. No cloud account, no tracking, no third-party scripts or CDNs.
  API keys are optional.

## 🌏 Coverage today: built for APAC, open to every region

THOTH was built first for the **Asia-Pacific region**, and that is where its coverage is deepest. Other regions work,
but with fewer sources and far fewer watched companies:

| Region | Sources | Watched companies |
|---|---:|---:|
| **APAC** (Taiwan, Japan, Korea, Southeast Asia, India, Australia/NZ…) | **321** | **1,263** |
| Europe | 167 | 148 |
| Americas | 119 | 50 |
| Africa | 110 | 54 |
| Middle East | 98 | 476 |
| International (security press, CERTs, leak-site trackers) | 68 | – |

Outside APAC the source lists are thinner, and outside APAC and the Middle East so is the watchlist. That is where help is most valuable.

### 🤝 Help make it stronger for your region

If you know the cybersecurity news in your country, please contribute. Each of these is a small TOML change, and no
coding is needed:

* **Reliable sources:** national CERTs and government agencies, regulators, stock-exchange disclosure feeds, and
  trustworthy local security, tech and national news outlets (RSS feeds or Google News queries in the local language).
  Add them to `config/sources/<country>.toml` and test them with `make check ARGS="<source-id>"`.
* **Keywords in your language:** the words local media really use for ransomware, data breach, phishing and so on, in
  `config/keywords/<lang>.toml`. Native speakers catch false matches that machine translation misses.
* **Company names:** major listed companies, banks, telcos, hospitals, utilities, airlines and government suppliers in
  your country, with their local-script names, tickers and common short names, in `config/watchlist.toml`.
* **Other details:** company-filing sources (like Taiwan MOPS, SEC EDGAR or Korea DART for other exchanges), vendor
  names for CVE mapping in `config/vendors.toml`, and corrections when THOTH tags a story wrongly.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the format and checks, or
[open an issue](https://github.com/carbon-evolution/THOTH/issues) with a list of sources or companies if you'd rather
not edit the files yourself.

## 📸 Dashboard tour

Every section reacts to the filters at the top: **time window** (24 h, 7 d, 30 d, 90 d), **region tabs** (World, APAC,
Europe, Americas, Middle East, Africa, International), **country**, **topic**, **source type**, **intelligence
category**, **priority**, **severity** and a **free-text search** that works in any language. The filters are kept in
the URL, so you can bookmark or share a view.

### 1. Header, filters, KPIs and the 3D globe

![THOTH overview: region tabs, filter bar, KPI tiles, country list and the 3D threat globe](docs/screenshots/overview.png)

* **KPI tiles:** total articles in the window (with the change against the previous window and a sparkline),
  **critical** stories (exploited CVEs, CVSS 9+ or score 11+), **high-priority** stories, **exploited CVEs in the
  news** (listed in CISA KEV), how many **countries** are reporting, and **source health** (healthy feeds out of all
  enabled feeds).
* **Countries:** every country ranked by stories, with a red badge for its critical count. Click a country to filter
  the whole dashboard to it.
* **Global threat picture:** a 3D globe you can drag. Countries glow by volume, and arcs join countries that report the
  same CVE or the same story. The dials underneath split the window into medium, high and critical stories.

**Use it to:** see at a glance where the cyber news is coming from today and how much of it matters.

### 2. Watchlist incidents

![Watchlist incidents in 3D: one lane per company, beads for each report on a time axis](docs/screenshots/watchlist.png)

The **3D view** draws one lane per incident at a watched company (about 2,000 companies in `config/watchlist.toml`,
from Taiwan, Japan, Korea and the rest of APAC to Europe, the Americas and the Middle East). Every report is a bead on
a time axis that starts at the first report, coloured by source tier: official or filing, security press, tech
media, national media. You can see how fast a breach spread and who broke it. Click a company to open its card on the
right: headline, number of reports, outlets, languages and countries, the outlets grouped by tier, and the topics.

![Watchlist incidents as cards, filtered to the Middle East](docs/screenshots/watchlist-cards.png)

The **Cards view** (here filtered to the Middle East) lists every incident with its **confidence badge**:

| Badge | Meaning |
|---|---|
| ✓✓ Filing / official | The company filed it with a stock exchange or regulator (Taiwan MOPS, US SEC 8-K, Korea DART), or a CERT or government reported it |
| ✓ Company confirmed | The company confirmed it, per press reports |
| ≈ Corroborated | Three or more outlets, including security press |
| ? Claimed | An attacker claim: a ransomware leak-site post or a "hackers claim" story, not confirmed yet |
| · Reported | Few reports so far, or a single report of a listed company disclosing an incident |

"Also in …'s news" lists foreign companies whose incidents the selected region's media covered, so local coverage of
a foreign breach does not look like a local incident.

**Use it to:** know which customers, suppliers or peers are under attack, and how sure you can be.

### 3. CVEs in the news

![CVEs in the news: 3D rings by severity, vendor-country wedges and a patch-first list](docs/screenshots/cves.png)

* **Tiles:** CVEs exploited in the wild, used by ransomware, critical but not yet exploited, new in the last 48 hours,
  and all CVEs mentioned in the news.
* **Vendor based in:** chips filter by the vendor's home country (or open source).
* **3D view:** the inner ring holds CVEs exploited in the wild (CISA KEV), then CVSS 9+, then CVSS 7–8.9. Pin height is
  severity, size is the number of news stories, and wedges are vendor countries. A pulse means exploited; a double
  pulse means ransomware.
* **Patch first:** the ranked to-do list: CVE, CVSS, vendor and product, exploited/ransomware flags, the CISA due date
  and how many stories mention it. Switch to **List** for a sortable table.

**Use it to:** decide what to patch first and which vendors are in trouble this week.

### 4. Signal stream

![Signal stream: stories per 12-hour bucket above the axis, critical and high-priority stories below](docs/screenshots/signal-stream.png)

Story volume over time in 12-hour buckets. All stories rise above the axis; high-priority (orange) and critical (red)
stories hang below it, so a spike of noise is easy to tell from a spike of real trouble.

**Use it to:** spot the moment something big broke.

### 5. Topic spectrum

![Topic spectrum: a 3D terrain of topics by day with peak pins, and a strip of every story](docs/screenshots/topic-spectrum.png)

A terrain of topic × day: height is stories, and a pin marks each topic's peak day, its stories per day and how many
were critical. The strip underneath has one line per story, sized by topic share (red = critical, orange = high).
Click a topic to filter.

The 12 topics: cyberattacks, data breaches, vulnerabilities, ransomware, malware, fraud & phishing, OT/ICS, identity,
cloud, AI security, regulation & standards, and network security.

### 6. Topic momentum

![Topic momentum: stories per day for each topic, with yesterday's change](docs/screenshots/topic-momentum.png)

Stories per day for each topic, with yesterday's count and the change against the day before on the right. Hover a
line to focus it, click to filter.

**Use it to:** see which threat type is accelerating (for example a fraud wave or a ransomware campaign).

### 7. Threat flow

![Threat flow: the top countries on the left flowing into the topics they report on the right](docs/screenshots/threat-flow.png)

The top reporting countries (with their critical and high-priority share and average score) flow into the topics they
report. Line width is the number of stories.

**Use it to:** compare countries' threat profiles, for example breach-heavy Korea against vulnerability-heavy Taiwan.

### 8. Trending keywords and source health

![Trending keywords in many languages, and source health by region](docs/screenshots/keywords-health.png)

* **Trending keywords:** the most frequent matched terms in every language, with the change against the previous
  window. Click one to search for it.
* **Source health:** every feed as a cell, grouped **by region**, **by type** or **by intelligence category**: healthy,
  OK but quiet, empty, backing off, or failing. **Needs attention** lists the failing feeds with the error and when they
  last worked.

**Use it to:** trust the numbers. If a region's feeds are failing, its silence means nothing.

### 9. News feed

![The activity feed: every story with priority, country, source kind, topics and a translate link](docs/screenshots/news-feed.png)

Every story in the window, **newest** or **most important** first. Each one shows its priority, country, source kind,
publisher, topics, any CVEs, a **Details** link and a **Translate** link for non-English headlines. Similar stories
from other outlets are folded into "+N similar".

**Use it to:** read the actual reports behind any number on the page.

## Requirements

| | Minimum | Recommended |
|---|---|---|
| **OS** | macOS 12+, Linux (x86-64 or ARM64), Windows 10/11 with WSL 2 | macOS on Apple silicon or any modern Linux |
| **Docker** | Docker Engine 24+ with Compose v2 (Docker Desktop, OrbStack, Colima or native) | |
| **CPU** | 2 cores | 4 cores |
| **Memory** | 4 GB RAM free for Docker | 8 GB (the core stack is capped at about 3.8 GB) |
| **Disk** | 3 GB (images about 1 GB, plus the database) | 10 GB for a year of history |
| **Network** | Outbound HTTPS to news sites, Google News and NVD | |
| **Tools** | `git`, `make`, `openssl` (preinstalled on macOS and most Linux distributions) | |

Memory limits per container: PostgreSQL 2 GB, Redis 600 MB, collector 512 MB, API 512 MB, nginx 128 MB. Normal use
is far lower (around 400 MB in total). The optional monitoring profile (Prometheus and Grafana) adds about 900 MB.

The dashboard runs in any current browser (Chrome, Edge, Firefox, Safari). The 3D views use the HTML canvas, with no
WebGL or plugins.

## Install on your own computer

**1. Install Docker.**

* **macOS:** install [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or OrbStack or Colima) and start
  it. `git` and `make` come with the Xcode command-line tools: `xcode-select --install`.
* **Linux:** install Docker Engine with the Compose plugin
  ([guide](https://docs.docker.com/engine/install/)), then `sudo apt install git make` (or your distribution's
  equivalent). Add yourself to the `docker` group so you don't need `sudo`.
* **Windows:** see [Windows](#windows) below.

Check it works: `docker compose version` should print v2 or later.

**2. Download THOTH and start it.**

```bash
git clone https://github.com/carbon-evolution/THOTH.git
cd THOTH
make env      # once: creates .env with a random database password
make up       # builds the image and starts everything (first build: a few minutes)
```

You can also download the source archive of the [latest release](https://github.com/carbon-evolution/THOTH/releases/latest)
instead of cloning.

**3. Open the dashboard.**

Open **http://127.0.0.1:8787**. The dashboard is only reachable from your own computer. The first collection starts right away and takes 10 to 40 minutes to go through every
source. After that, THOTH collects **once a day at 00:00 UTC** (08:00 in Taipei). Set
`COLLECT_INTERVAL_MINUTES=60` in `.env` to collect every hour instead.

**4. Check the stack.**

```bash
make ps       # every service should be "healthy"
make logs     # follow the logs (S=collector to filter)
make stats    # 7-day summary in the terminal
```

**5. Stop, update or remove it.**

```bash
make down                      # stop (your data is kept)
git pull && make up            # update to the latest version
make clean                     # stop and delete all data (asks first)
```

### Fill in history (optional)

RSS feeds only carry their latest items, so a new install starts with a few days of news. To load the past 90 days
from the Google News sources:

```bash
make backfill ARGS="--days 90"                 # every country: several hours
make backfill ARGS="--days 90 --country DE,JP" # just some countries
```

`--only tw-twse-mops` backfills Taiwan listed/OTC cyber filings from MOPS day by day (one request per day, 3 s apart, all boards at once; `--days 365` takes about 20 minutes).

The backfill is polite: it waits while the daily collection runs, keeps at least 4 seconds between Google News
requests, and can be re-run safely, because duplicates are skipped.

### Windows

Install Docker Desktop with the WSL 2 backend and a Linux distribution such as Ubuntu. Clone and run the commands
above inside WSL, not in PowerShell. `make` comes with `sudo apt install make`.

## Configuration

Everything is in `.env` (created by `make env`) and in plain TOML files under `config/`.

| Setting | Where | Default |
|---|---|---|
| Dashboard port (bound to 127.0.0.1 only) | `.env` → `WEB_PORT` | `8787` |
| Collection interval (1440 = daily at 00:00 UTC, 60 = hourly) | `.env` → `COLLECT_INTERVAL_MINUTES` | `1440` |
| NVD API key (optional: CVE scores load 10× faster) | `.env` → `NVD_API_KEY` | empty |
| Korea DART key (optional: Korean company incident filings) | `.env` → `DART_API_KEY` | empty |
| Sources (RSS, Google News, CERT sites) | `config/sources/<country>.toml` | 700+ |
| Intelligence category of a source (`intel`: incident_response, threat_research, ransomware_intelligence, vulnerability_research, vendor_psirt, threat_hunting, government_advisory, company_filing, internet_observatory) | the source's `intel` field | officials and filings get one automatically |
| Topic keywords, 49 languages | `config/keywords/<lang>.toml` | |
| Watched companies and their aliases | `config/watchlist.toml` | about 2,000 companies |
| CVE vendors and their home countries | `config/vendors.toml` | |
| Retention, rate limits, user agent | `config/settings.toml` | 365 days |

The config is baked into the image. After editing it, run:

```bash
make validate          # check the files
make up                # rebuild and restart
make reclassify        # re-apply keywords and watchlist to stored articles
make check ARGS="de-heise"   # test a single source without storing anything
```

Free API keys: NVD at https://nvd.nist.gov/developers/request-an-api-key and OpenDART at https://opendart.fss.or.kr.
Keys live only in `.env`, which git ignores. Never commit it.

### Running on a server

`make public` starts the stack behind Caddy with automatic HTTPS for the `DOMAIN` set in `.env`. Put the dashboard
behind authentication (for example Caddy basic auth, a VPN or Cloudflare Access) before exposing it: it has no login of
its own. `make monitoring` adds Prometheus and Grafana on http://127.0.0.1:3001.

## Everyday commands

| Command | What it does |
|---|---|
| `make up` / `make down` | Start or stop the stack (data is kept) |
| `make collect ARGS="--country TW"` | Run a collection now |
| `make backfill ARGS="--days 90"` | Load past news from Google News |
| `make backup` / `make restore FILE=…` | Back up or restore the database (`backups/`, newest 14 kept) |
| `make test` | Lint and unit tests (the same as CI) |
| `make clean` | Stop and **delete all data** (asks first) |
| `make help` | List every target |

## How it works

```
sources (RSS · Google News · CERT pages · KEV · NVD · stock-exchange filings)
        │ daily (or hourly), rate-limited per host, cached in Redis
        ▼
collector ─ classify (49-language keywords) ─ score ─ CVE → vendor → country ─ watchlist match
        │
        ▼
PostgreSQL ──► FastAPI (cached 5 min) ──► nginx ──► dashboard (plain JS + canvas, no CDN)
```

* **Stack:** PostgreSQL 17, Redis 7, Python 3 (FastAPI and a collector), nginx. No external front-end libraries and no
  CDN: the page loads nothing from third parties (strict Content-Security-Policy).
* **Incidents:** reports that name the same watched company within a few days form one incident. Its confidence comes
  from the best source: a stock-exchange filing (Taiwan MOPS, US SEC 8-K, Korea DART), then a CERT or government
  source, then the security press, then national media.
* **CVEs:** scores come from NVD, exploitation from the CISA KEV list. The vendor comes from KEV, the NVD CPE data,
  the description or the headline, in that order, and is mapped to the vendor's home country.

More detail (architecture, caching, adding sources, operations) is in [docs/REFERENCE.md](docs/REFERENCE.md).

## Data and etiquette

THOTH stores only the **headline, a short snippet and the link** of each story, never the full article, and every
item links back to the publisher. It identifies itself with a plain user agent, honours per-host delays and HTTP
caching, and backs off from sources that fail. Respect each source's terms of use if you add your own.

## Contributing

Issues and pull requests are welcome, especially **sources, keywords and companies for regions outside APAC** (see
[Coverage today](#-coverage-today-built-for-apac-open-to-every-region)). See
[CONTRIBUTING.md](CONTRIBUTING.md). Run `make validate` and `make test` before opening a pull request. To report a
security issue, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 carbon-evolution. News headlines and snippets shown by the dashboard belong to their publishers.
