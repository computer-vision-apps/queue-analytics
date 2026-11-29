CREATE TABLE queue_configs (
    id TEXT PRIMARY KEY,
    version INTEGER NOT NULL CHECK (version > 0),
    payload TEXT NOT NULL CHECK (json_valid(payload))
) STRICT;
CREATE TABLE queue_runs (
    id TEXT PRIMARY KEY,
    queue_id TEXT NOT NULL REFERENCES queue_configs(id) ON DELETE CASCADE,
    config_version INTEGER NOT NULL CHECK (config_version > 0),
    config TEXT NOT NULL CHECK (json_valid(config)),
    clip_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('RUNNING','STOPPED','COMPLETED','FAILED','INTERRUPTED')),
    speed REAL NOT NULL CHECK (speed > 0),
    created REAL NOT NULL,
    ended REAL,
    error TEXT
) STRICT;
CREATE INDEX queue_runs_by_queue ON queue_runs(queue_id, created);
CREATE TABLE queue_transitions (
    event_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES queue_runs(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version >= 0),
    seconds REAL NOT NULL CHECK (seconds >= 0),
    outcome TEXT NOT NULL CHECK (outcome IN ('ENTERED_QUEUE','REACHED_SERVICE','LEFT_UNSERVED','LOST')),
    confidence REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    dwell REAL CHECK (dwell IS NULL OR (dwell >= 0 AND outcome = 'REACHED_SERVICE'))
) STRICT;
CREATE INDEX transitions_by_run ON queue_transitions(run_id, seconds, event_id);
CREATE TABLE queue_aggregate_windows (
    run_id TEXT NOT NULL REFERENCES queue_runs(id) ON DELETE CASCADE,
    second INTEGER NOT NULL CHECK (second >= 0),
    length INTEGER CHECK (length >= 0),
    confidence REAL CHECK (confidence BETWEEN 0 AND 1),
    PRIMARY KEY (run_id, second)
) STRICT;
CREATE TABLE processing_health (
    run_id TEXT PRIMARY KEY REFERENCES queue_runs(id) ON DELETE CASCADE,
    frame INTEGER NOT NULL CHECK (frame >= 0),
    seconds REAL NOT NULL CHECK (seconds >= 0),
    updated REAL NOT NULL,
    last_usable REAL,
    length INTEGER CHECK (length >= 0),
    confidence REAL CHECK (confidence BETWEEN 0 AND 1),
    unusable INTEGER NOT NULL CHECK (unusable >= 0)
) STRICT;
CREATE TABLE evaluation_annotations (
    id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES queue_runs(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version > 0),
    seconds REAL NOT NULL CHECK (seconds >= 0),
    outcome TEXT NOT NULL CHECK (outcome IN ('ENTERED_QUEUE','REACHED_SERVICE','LEFT_UNSERVED','LOST')),
    reason TEXT NOT NULL CHECK (length(reason) BETWEEN 1 AND 300),
    actor TEXT NOT NULL DEFAULT 'local operator',
    created REAL NOT NULL,
    PRIMARY KEY (id, version)
) STRICT;
CREATE INDEX annotations_by_run ON evaluation_annotations(run_id, id, version);
