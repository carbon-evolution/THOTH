-- Threat actors (ransomware groups, config/actors.toml) named in an article, like entities for companies.
ALTER TABLE articles ADD COLUMN IF NOT EXISTS actors text[] NOT NULL DEFAULT '{}';
CREATE INDEX IF NOT EXISTS articles_actors_idx ON articles USING gin (actors);
