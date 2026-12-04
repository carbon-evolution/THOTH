-- 0003: watched companies mentioned in each article (config/watchlist.toml ids), for incident tracking.
ALTER TABLE articles ADD COLUMN entities text[] NOT NULL DEFAULT '{}';
CREATE INDEX articles_entities_gin ON articles USING gin (entities);
