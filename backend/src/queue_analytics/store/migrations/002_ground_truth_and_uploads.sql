-- Migration 002: ground-truth queue-length annotations for real clips.
-- Stores per-second human-observed queue length alongside the existing
-- event-level annotations (evaluation_annotations).
CREATE TABLE ground_truth_lengths (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES queue_runs(id) ON DELETE CASCADE,
    second INTEGER NOT NULL CHECK (second >= 0),
    length INTEGER NOT NULL CHECK (length >= 0),
    annotator TEXT NOT NULL DEFAULT 'local operator',
    created REAL NOT NULL,
    UNIQUE (run_id, second)
) STRICT;
CREATE INDEX ground_truth_by_run ON ground_truth_lengths(run_id, second);

-- Add upload_id column to queue_runs so uploaded clips can be referenced.
-- Nullable: existing catalog-based runs have NULL here.
ALTER TABLE queue_runs ADD COLUMN upload_id TEXT;
