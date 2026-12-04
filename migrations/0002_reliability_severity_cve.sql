-- 0002: per-source reliability (backoff), article severity, NVD CVE metadata.

-- Source health: consecutive failures drive exponential backoff (circuit breaker).
ALTER TABLE sources
    ADD COLUMN consecutive_failures integer NOT NULL DEFAULT 0,
    ADD COLUMN next_attempt_at      timestamptz,
    ADD COLUMN last_success_at      timestamptz,
    ADD COLUMN last_duration_ms     integer,
    ADD COLUMN last_not_modified    boolean;

-- Severity derived from score, CVSS and KEV: critical | high | medium | low.
ALTER TABLE articles ADD COLUMN severity text NOT NULL DEFAULT 'low'
    CHECK (severity IN ('critical', 'high', 'medium', 'low'));
UPDATE articles SET severity = CASE WHEN score >= 11 THEN 'critical' WHEN score >= 8 THEN 'high'
                                    WHEN score >= 5 THEN 'medium' ELSE 'low' END;
CREATE INDEX articles_severity_idx ON articles (severity, published_at DESC);
CREATE INDEX articles_kind_idx     ON articles (kind, published_at DESC);

-- CVE details from the NVD 2.0 API, fetched for CVEs that appear in the news.
CREATE TABLE cve_meta (
    cve            text PRIMARY KEY,
    cvss_score     real,
    cvss_version   text,
    severity       text,          -- NVD baseSeverity: CRITICAL | HIGH | MEDIUM | LOW | NONE
    vector         text,
    description    text,
    published      timestamptz,
    last_modified  timestamptz,
    nvd_status     text,          -- e.g. Analyzed, Awaiting Analysis, NOT_FOUND
    fetched_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX cve_meta_severity_idx ON cve_meta (severity);

-- Duration of each run, for metrics.
ALTER TABLE collection_runs ADD COLUMN skipped integer NOT NULL DEFAULT 0,
                            ADD COLUMN not_modified integer NOT NULL DEFAULT 0,
                            ADD COLUMN cves_enriched integer NOT NULL DEFAULT 0;
