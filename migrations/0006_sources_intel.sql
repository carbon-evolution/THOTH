-- Intelligence category of a specialist source (config `intel`): incident_response, threat_research,
-- ransomware_intelligence, vulnerability_research, vendor_psirt, threat_hunting, government_advisory,
-- internet_observatory. NULL = general news.
ALTER TABLE sources ADD COLUMN IF NOT EXISTS intel text;
CREATE INDEX IF NOT EXISTS sources_intel_idx ON sources (intel) WHERE intel IS NOT NULL;
