# Contributing to THOTH

Thanks for helping. Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md), and
[GOVERNANCE.md](GOVERNANCE.md) explains how decisions are made and how contributors become maintainers. The most useful contributions are **new local-language sources**, **better keywords** and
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
* Parsers of untrusted input (`cybernews/fetchers/feed.py`, `classify.story_key` / `canonical_url` / `web_url`) have Hypothesis
  properties in `tests/test_fuzz.py`. When one finds a crash, fix the parser and pin the case with `@example`.

## Fuzzing (Atheris)

`fuzz/fuzz_feed.py` (`feed.parse` on raw bytes, `parse_date`, `clean`) and `fuzz/fuzz_classify.py` (`norm`,
`story_key`, `canonical_url`, `web_url`) are coverage-guided [Atheris](https://github.com/google/atheris) harnesses that assert the
same invariants as the Hypothesis properties. The CI `fuzz` job runs each for 45 s on every push and pull request and
uploads any crashing input as the `fuzz-crashes` artifact. Seed inputs live in `fuzz/corpus/<target>/`.

atheris ships wheels for linux x86_64 only, so run it in Docker (emulated on Apple Silicon, a few times slower):

```bash
make fuzz                 # each harness for 60 s (FUZZ_TIME=300 for longer)
# or by hand, one harness:
docker run --rm -it --platform linux/amd64 -v "$PWD":/src -w /src python:3.13-slim \
  sh -c "pip install -q --require-hashes -r fuzz/requirements.txt -r requirements.txt \
         && python fuzz/fuzz_feed.py /tmp/out fuzz/corpus/feed -max_total_time=60"
```

When a harness finds a crash: fix the code, add the input to `fuzz/corpus/<target>/` and pin it as an `@example` in
`tests/test_fuzz.py`. Dependencies are in `fuzz/requirements.in`; recompile the hashed lock with `make lock-fuzz`.

## Before opening a pull request

```bash
make validate   # configs
make test       # ruff + pytest with statement coverage (the same as CI)
```

`make test` prints the statement coverage of `cybernews/` per file. No minimum is enforced yet, but new code should
come with tests that keep the total from falling.

Describe what you changed and why, and for new sources include the `make check` output. Never commit `.env` or API keys.
