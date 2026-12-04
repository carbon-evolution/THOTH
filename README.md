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

## What it shows

| Section | What it answers |
|---|---|
| **KPIs** | How many stories, how many critical, which exploited CVEs are in the news, how healthy the sources are |
| **Countries + 3D globe** | Where the news is coming from. Click any country to filter the whole dashboard to it |
| **Watchlist incidents (3D)** | Which watched companies are under attack, how fast the story spread, how confirmed it is (stock-exchange filing → CERT → press → national media) |
| **CVEs in the news (3D)** | Which vulnerabilities to patch first (exploited → CVSS 9+ → 7+), who makes the product and where the vendor is based |
| **Topics, keywords, timeline** | What kind of threats are trending (ransomware, breaches, fraud, OT…) and in which language |
| **News feed** | Every story with source, language, topics, CVEs and a translate link |
| **Source health** | Which feeds are working, failing or quiet, by region, type or intelligence category |

> A section-by-section tour with screenshots will be added here.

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

## Install

```bash
git clone https://github.com/<your-account>/THOTH.git
cd THOTH
make env      # once: creates .env with a random database password
make up       # builds the image and starts everything
```

Open **http://127.0.0.1:8787**. The first collection starts right away and takes 10 to 40 minutes to go through every
source. After that, THOTH collects at the top of every hour.

Check the stack:

```bash
make ps       # every service should be "healthy"
make logs     # follow the logs (S=collector to filter)
make stats    # 7-day summary in the terminal
```

### Fill in history (optional)

RSS feeds only carry their latest items, so a new install starts with a few days of news. To load the past 90 days
from the Google News sources:

```bash
make backfill ARGS="--days 90"                 # every country: several hours
make backfill ARGS="--days 90 --country DE,JP" # just some countries
```

`--only tw-twse-mops` backfills Taiwan listed/OTC cyber filings from MOPS day by day (one request per day, 3 s apart, all boards at once; `--days 365` takes about 20 minutes).

The backfill is polite: it waits while the hourly collection runs, keeps at least 4 seconds between Google News
requests, and can be re-run safely, because duplicates are skipped.

### Windows

Install Docker Desktop with the WSL 2 backend and a Linux distribution such as Ubuntu. Clone and run the commands
above inside WSL, not in PowerShell. `make` comes with `sudo apt install make`.

## Configuration

Everything is in `.env` (created by `make env`) and in plain TOML files under `config/`.

| Setting | Where | Default |
|---|---|---|
| Dashboard port (bound to 127.0.0.1 only) | `.env` → `WEB_PORT` | `8787` |
| Collection interval | `.env` → `COLLECT_INTERVAL_MINUTES` | `60` |
| NVD API key (optional: CVE scores load 10× faster) | `.env` → `NVD_API_KEY` | empty |
| Korea DART key (optional: Korean company incident filings) | `.env` → `DART_API_KEY` | empty |
| Sources (RSS, Google News, CERT sites) | `config/sources/<country>.toml` | 700+ |
| Intelligence category of a source (`intel`: incident_response, threat_research, ransomware_intelligence, vulnerability_research, vendor_psirt, threat_hunting, government_advisory, company_filing, internet_observatory) | the source's `intel` field | officials and filings get one automatically |
| Topic keywords, 49 languages | `config/keywords/<lang>.toml` | |
| Watched companies and their aliases | `config/watchlist.toml` | about 430 companies |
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
        │ hourly, rate-limited per host, cached in Redis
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

Issues and pull requests are welcome, especially new local-language sources and keyword improvements. Run
`make validate` and `make test` before opening a pull request.
