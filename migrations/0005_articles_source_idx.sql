-- Source health counts each source's recent articles: without this index that was one full scan of articles
-- per source (718 sources), several seconds per request.
CREATE INDEX IF NOT EXISTS articles_source_idx ON articles (source_id, published_at DESC);
