# Contributing to THOTH

Thanks for helping. The most useful contributions are **new local-language sources**, **better keywords** and
**watchlist companies**, because they extend what THOTH can see. THOTH started with a focus on **APAC**, so sources,
keywords and companies for **Europe, the Americas, Africa and the Middle East** are especially welcome. If you'd rather
not edit TOML, open an issue with a list of sources (name, URL, language) or companies (name, local-script name,
ticker, country) and we'll add them.

## Setup

```bash
git clone https://github.com/carbon-evolution/THOTH.git && cd THOTH
make env && make up
```

Everything runs in Docker: run tasks with `make` (see `make help`), not on the host.

## Adding a source

1. Add a `[[source]]` entry to `config/sources/<country>.toml` (RSS, Google News query, or an HTML page).
2. `make up`, then `make check ARGS="<source-id>"` to test it without storing anything.
3. Only set `verified = true` after the check reports `ok`.

## Keywords and topics

* `config/keywords/<lang>.toml` holds the terms for the 12 topics in `config/categories.toml` (plus `_ambiguous`),
  in 49 languages. Every file uses the same topic ids.
* ASCII terms match as whole words; ASCII terms of 2–5 uppercase letters are case-sensitive; non-ASCII terms match as
  substrings. General cybersecurity words go in `network`.
* After a change: `make test`, then `make reclassify`.

## Watchlist companies

Add entries to `config/watchlist.toml` with an `id`, `name`, `country`, optional `ticker` and `aliases`. Avoid aliases
that hide inside common words (for example 台電 inside 一台電腦). Then `make up && make reclassify`.

## Code changes

* Schema changes go in a new `migrations/NNNN_name.sql`; never edit an applied migration.
* If you change `web/styles.css`, `web/app.js` or `web/viz3d.js`, bump the `?v=` tag in `web/index.html`.
* Store only headline, snippet and link: never full article text.
* Parsers of untrusted input (`cybernews/fetchers/feed.py`, `classify.story_key` / `canonical_url`) have Hypothesis
  properties in `tests/test_fuzz.py`. When one finds a crash, fix the parser and pin the case with `@example`.

## Before opening a pull request

```bash
make validate   # configs
make test       # ruff + pytest (the same as CI)
```

Describe what you changed and why, and for new sources include the `make check` output. Never commit `.env` or API keys.
