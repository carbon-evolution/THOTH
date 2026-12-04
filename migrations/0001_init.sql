-- 0001: initial schema (PostgreSQL 15+).
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Mirror of config/sources/*.toml plus run health.
CREATE TABLE sources (
    id           text PRIMARY KEY,
    name         text NOT NULL,
    country      text NOT NULL,
    region       text NOT NULL,
    language     text NOT NULL,
    priority     smallint NOT NULL CHECK (priority BETWEEN 1 AND 3),
    kind         text NOT NULL,
    type         text NOT NULL,
    url          text,
    focus        text,
    enabled      boolean NOT NULL DEFAULT true,
    last_run     timestamptz,
    last_status  text,              -- ok | empty | error
    last_items   integer,
    last_error   text,
    ok_runs      integer NOT NULL DEFAULT 0,
    fail_runs    integer NOT NULL DEFAULT 0,
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- Article metadata only: headline, snippet and link (never the full text).
CREATE TABLE articles (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    url           text NOT NULL UNIQUE,
    source_id     text NOT NULL REFERENCES sources(id) ON UPDATE CASCADE,
    publisher     text,
    country       text NOT NULL,
    region        text NOT NULL,
    language      text NOT NULL,
    kind          text NOT NULL,
    priority      smallint NOT NULL,
    title         text NOT NULL,
    summary       text,
    title_en      text,             -- translation step (phase 2)
    summary_en    text,
    story_key     text NOT NULL,    -- normalised-title hash, groups one story across sources
    categories    text[] NOT NULL DEFAULT '{}',
    keywords      text[] NOT NULL DEFAULT '{}',
    cves          text[] NOT NULL DEFAULT '{}',
    score         real NOT NULL DEFAULT 0,
    published_at  timestamptz NOT NULL,
    fetched_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX articles_published_idx ON articles (published_at DESC);
CREATE INDEX articles_country_idx   ON articles (country, published_at DESC);
CREATE INDEX articles_region_idx    ON articles (region, published_at DESC);
CREATE INDEX articles_story_idx     ON articles (story_key);
CREATE INDEX articles_categories_gin ON articles USING gin (categories);
CREATE INDEX articles_cves_gin       ON articles USING gin (cves);
CREATE INDEX articles_keywords_gin   ON articles USING gin (keywords);
-- Multilingual substring search (CJK, Hebrew, Latin) through trigrams.
CREATE INDEX articles_text_trgm ON articles
    USING gin ((coalesce(title,'') || ' ' || coalesce(summary,'') || ' ' || coalesce(title_en,'')) gin_trgm_ops);

-- CISA Known Exploited Vulnerabilities catalogue.
CREATE TABLE kev (
    cve            text PRIMARY KEY,
    vendor         text,
    product        text,
    name           text,
    date_added     date,
    due_date       date,
    ransomware_use text
);

CREATE TABLE fetch_log (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      uuid NOT NULL,
    source_id   text NOT NULL,
    started_at  timestamptz NOT NULL,
    duration_ms integer,
    status      text NOT NULL,
    items_seen  integer,
    items_new   integer,
    error       text
);
CREATE INDEX fetch_log_source_idx ON fetch_log (source_id, started_at DESC);

-- One row per collection run, for the dashboard and /metrics.
CREATE TABLE collection_runs (
    id          uuid PRIMARY KEY,
    started_at  timestamptz NOT NULL,
    finished_at timestamptz,
    sources     integer,
    ok          integer,
    failed      integer,
    items_seen  integer,
    items_new   integer
);
