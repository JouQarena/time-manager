-- Time Manager SQLite schema, version 1.
-- Canonical DDL; applied by app/database/db.py (fresh create or migration).

PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS schema_version (
    version    INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rules (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    name                 TEXT NOT NULL,
    type                 TEXT NOT NULL CHECK (type IN ('APPLICATION','GAME','WEBSITE')),
    target               TEXT NOT NULL,
    executable           TEXT NULL,
    extra_executables    TEXT NOT NULL DEFAULT '[]',
    domain               TEXT NULL,
    daily_limit_seconds  INTEGER NULL CHECK (daily_limit_seconds IS NULL OR (daily_limit_seconds > 0 AND daily_limit_seconds <= 86400)),
    session_limit_seconds INTEGER NULL CHECK (session_limit_seconds IS NULL OR (session_limit_seconds > 0 AND session_limit_seconds <= 86400)),
    weekly_limit_seconds INTEGER NULL CHECK (weekly_limit_seconds IS NULL OR (weekly_limit_seconds > 0 AND weekly_limit_seconds <= 604800)),
    warning_seconds      TEXT NOT NULL DEFAULT '[600,300,60]',
    action               TEXT NOT NULL CHECK (action IN ('BLOCK','CLOSE','WAIT_FOR_SESSION_END','WARN_ONLY')),
    mode                 TEXT NOT NULL CHECK (mode IN ('NORMAL','STRICT')),
    schedule             TEXT NULL,
    enabled              INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    created_at           TEXT NOT NULL,
    updated_at           TEXT NOT NULL,
    CHECK (daily_limit_seconds IS NOT NULL OR session_limit_seconds IS NOT NULL
           OR weekly_limit_seconds IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_rules_type ON rules(type);
CREATE INDEX IF NOT EXISTS idx_rules_enabled ON rules(enabled);

CREATE TABLE IF NOT EXISTS usage_sessions (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id               INTEGER NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
    started_at            TEXT NOT NULL,
    ended_at              TEXT NULL,
    duration_seconds      INTEGER NOT NULL DEFAULT 0,
    monotonic_start       REAL NULL,
    session_type          TEXT NOT NULL DEFAULT 'FOREGROUND'
                          CHECK (session_type IN ('FOREGROUND','WEBSITE','GAME')),
    completed             INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0,1)),
    created_from_recovery INTEGER NOT NULL DEFAULT 0 CHECK (created_from_recovery IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_sessions_rule_start ON usage_sessions(rule_id, started_at);
CREATE INDEX IF NOT EXISTS idx_sessions_open ON usage_sessions(completed) WHERE completed = 0;

CREATE TABLE IF NOT EXISTS daily_usage (
    rule_id       INTEGER NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
    day           TEXT NOT NULL, -- local YYYY-MM-DD
    total_seconds INTEGER NOT NULL DEFAULT 0,
    updated_at    TEXT NOT NULL,
    PRIMARY KEY (rule_id, day)
);

CREATE TABLE IF NOT EXISTS enforcement_state (
    rule_id           INTEGER PRIMARY KEY REFERENCES rules(id) ON DELETE CASCADE,
    day               TEXT NOT NULL,
    state             TEXT NOT NULL CHECK (state IN ('NORMAL','WARNING','LIMIT_REACHED','WAITING_FOR_SESSION_END','ENFORCED','DISABLED')),
    warned_thresholds TEXT NOT NULL DEFAULT '[]',
    updated_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS browser_events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    browser      TEXT NOT NULL,
    domain       TEXT NOT NULL,
    active       INTEGER NOT NULL CHECK (active IN (0,1)),
    received_at  TEXT NOT NULL,
    monotonic_at REAL NOT NULL,
    processed    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_browser_domain_time ON browser_events(domain, received_at);

CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL, -- JSON-encoded
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clock_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at TEXT NOT NULL,
    monotonic   REAL NOT NULL,
    note        TEXT NULL
);

-- v2: audit trail for every enforcement action the agent took (or declined).
CREATE TABLE IF NOT EXISTS enforcement_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id      INTEGER NOT NULL REFERENCES rules(id) ON DELETE CASCADE,
    day          TEXT NOT NULL,      -- local YYYY-MM-DD
    action       TEXT NOT NULL,      -- CLOSE_APP|PREVENT_LAUNCH|BLOCK_WEBSITE|NOTIFY_ONLY
    mode         TEXT NOT NULL,      -- NORMAL|STRICT
    outcome      TEXT NOT NULL,      -- EXECUTED|SKIPPED|DEFERRED|FAILED|PROTECTED
    detail       TEXT NULL,          -- e.g. "pids=1234,5678" / "target not running"
    created_at   TEXT NOT NULL,
    monotonic_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_enforcement_rule_day
    ON enforcement_log(rule_id, day);

-- v3 (Phase 7): agent lifecycle + anti-bypass audit trail.
-- One row per security-relevant event: agent start/stop, unclean stops,
-- usage-floor tamper findings, startup repairs, watchdog changes,
-- extension-silence episodes, clock regressions. The user can always read
-- what the agent noticed and why (Settings -> audit / --status-json).
CREATE TABLE IF NOT EXISTS agent_audit (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at TEXT NOT NULL,   -- wall time, local offset ISO-8601
    monotonic   REAL NOT NULL,
    kind        TEXT NOT NULL,   -- START|STOP|UNEXPECTED_STOP|USAGE_TAMPERED|
                                 -- STARTUP_REPAIRED|WATCHDOG_INSTALLED|
                                 -- WATCHDOG_REMOVED|EXTENSION_SILENT|
                                 -- EXTENSION_RESTORED|CLOCK_REGRESSED
    severity    TEXT NOT NULL DEFAULT 'info'
                CHECK (severity IN ('info','warning','critical')),
    detail      TEXT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_audit_kind ON agent_audit(kind);
CREATE INDEX IF NOT EXISTS idx_agent_audit_time ON agent_audit(recorded_at);

-- v5 (study sessions): one dated sitting per row.
-- A session is not a rule: it is a single local date and start time, with the
-- allow-list that applies while it runs. `date` and `start_time` are local
-- wall clock, the same basis as a rule's schedule window, so a session moves
-- with the machine's own clock instead of firing an hour off after a DST
-- change. The unique index makes an import idempotent: the same sitting
-- imported twice is refused by the database, never duplicated.
CREATE TABLE IF NOT EXISTS study_sessions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    date              TEXT NOT NULL,            -- local YYYY-MM-DD
    start_time        TEXT NOT NULL,            -- local HH:MM
    duration_seconds  INTEGER NOT NULL CHECK (duration_seconds BETWEEN 60 AND 86400),
    subject           TEXT NOT NULL,
    name              TEXT NOT NULL,
    pdf_path          TEXT NOT NULL,
    allowed_apps_json TEXT NOT NULL DEFAULT '[]',
    counted_apps_json TEXT NOT NULL DEFAULT '[]',
    enabled           INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    -- v8: the plan entry this sitting came from, as a digest of its fields at
    -- import time. Editing the sitting keeps it, so "changed from the plan" is
    -- a comparison, not a second copy of the plan.
    plan_fingerprint  TEXT NULL,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_study_sessions_date ON study_sessions(date, start_time);
CREATE UNIQUE INDEX IF NOT EXISTS idx_study_sessions_identity
    ON study_sessions(date, start_time, subject, name);

-- v6 (study progress): where he stopped in each subject's file.
-- Keyed by the file, because that is what a reader can open; the subject is
-- carried along so the sessions screen can say which subject a page belongs
-- to without joining anything. One row per file, updated as he reads.
-- v6 also remembers where a subject's file actually lives. A plan carries a
-- name ("المنطق.pdf"), not a path, so the first time a subject is needed the
-- app asks once and stores the answer here. The imported session row is never
-- rewritten: its pdf_path stays exactly as the plan wrote it.
CREATE TABLE IF NOT EXISTS study_file_paths (
    subject       TEXT PRIMARY KEY,
    resolved_path TEXT NOT NULL,
    label         TEXT NOT NULL DEFAULT '',
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_progress (
    pdf_path   TEXT PRIMARY KEY,
    subject    TEXT NOT NULL,
    last_page  INTEGER NOT NULL CHECK (last_page >= 1),
    updated_at TEXT NOT NULL
);

-- v6 (study activity): seconds per classification for one sitting. Focus is
-- estimated from the reader's own signals, so the screen can say "active" or
-- "away" without claiming to measure attention.
CREATE TABLE IF NOT EXISTS study_activity (
    session_key     TEXT PRIMARY KEY,
    active_seconds  INTEGER NOT NULL DEFAULT 0,
    passive_seconds INTEGER NOT NULL DEFAULT 0,
    away_seconds    INTEGER NOT NULL DEFAULT 0,
    updated_at      TEXT NOT NULL
);

-- v7 (study pauses): a sitting that pauses because nobody is there.
-- `paused_seconds` is time already given back; `paused_since` is set while the
-- pause is live, so the remaining duration freezes instead of draining into an
-- empty chair. One row per sitting, keyed the way study_activity is keyed.
CREATE TABLE IF NOT EXISTS study_pauses (
    session_key    TEXT PRIMARY KEY,
    paused_seconds INTEGER NOT NULL DEFAULT 0,
    paused_since   TEXT NULL,
    updated_at     TEXT NOT NULL
);
