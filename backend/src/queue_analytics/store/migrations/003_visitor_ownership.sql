-- Migration 003: public-demo visitor ownership and repeat-safe creation.
-- An empty owner is the local operator. Rows written before this migration keep it, so a public demo never shows
-- or purges them. Runs, events and annotations are owned through their queue configuration.
ALTER TABLE queue_configs ADD COLUMN owner TEXT NOT NULL DEFAULT '';
CREATE INDEX queue_configs_by_owner ON queue_configs(owner);

-- Only a SHA-256 of the cookie token is stored; `owner` is a separate random identifier.
CREATE TABLE visitor_sessions (
    token_hash TEXT PRIMARY KEY,
    owner TEXT NOT NULL UNIQUE,
    created REAL NOT NULL,
    expires REAL NOT NULL
) STRICT;

-- One row per Idempotency-Key, so a create repeated after a lost reply returns what the first one made.
CREATE TABLE operations (
    owner TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('queue','run')),
    key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    result TEXT NOT NULL,
    created REAL NOT NULL,
    PRIMARY KEY (owner, kind, key)
) STRICT;
