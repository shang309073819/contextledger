-- ContextLedger Relational Policy & Decision Trace Schema
-- Compatible with PostgreSQL 15+ and YugabyteDB YSQL

CREATE TABLE IF NOT EXISTS policy_rules (
    rule_id          TEXT PRIMARY KEY,
    category         TEXT NOT NULL,
    severity         TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium')),
    title            TEXT NOT NULL,
    requirement      TEXT NOT NULL,
    source_kind      TEXT NOT NULL CHECK (source_kind IN ('knowledge_base', 'promoted_memory', 'self_learning_gap')),
    meko_ref_id      TEXT,
    active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pr_reviews (
    pr_id            TEXT PRIMARY KEY,
    title            TEXT NOT NULL,
    author_agent     TEXT NOT NULL,
    reviewer_agent   TEXT NOT NULL,
    session_mode     TEXT NOT NULL CHECK (session_mode IN ('baseline_isolated', 'meko_shared')),
    status           TEXT NOT NULL CHECK (status IN ('BLOCKED', 'APPROVED', 'PAUSED_FOR_RESUME')),
    rules_checked    INTEGER NOT NULL,
    rules_passed     INTEGER NOT NULL,
    violations_json  TEXT NOT NULL,
    meko_conv_id     TEXT,
    artifact_sha256  TEXT,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS decision_traces (
    trace_id         TEXT PRIMARY KEY,
    pr_id            TEXT NOT NULL REFERENCES pr_reviews(pr_id),
    step_order       INTEGER NOT NULL,
    agent_id         TEXT NOT NULL,
    tool_role        TEXT NOT NULL,
    action           TEXT NOT NULL,
    verdict          TEXT NOT NULL,
    reasoning        TEXT NOT NULL,
    plan_json        TEXT NOT NULL,
    meko_conv_id     TEXT,
    meko_message_id  TEXT,
    meko_citations   TEXT NOT NULL,
    prompt_tokens    INTEGER NOT NULL,
    completion_tokens INTEGER NOT NULL,
    latency_ms       INTEGER NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS token_benchmarks (
    bench_id         TEXT PRIMARY KEY,
    pr_id            TEXT NOT NULL,
    step_name        TEXT NOT NULL,
    agent_id         TEXT NOT NULL,
    baseline_tokens  INTEGER NOT NULL,
    meko_tokens      INTEGER NOT NULL,
    tokens_saved     INTEGER NOT NULL,
    reduction_pct    DOUBLE PRECISION NOT NULL,
    baseline_passed  BOOLEAN NOT NULL,
    meko_passed      BOOLEAN NOT NULL,
    recorded_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_decision_traces_pr ON decision_traces(pr_id, step_order);
CREATE INDEX IF NOT EXISTS idx_pr_reviews_status ON pr_reviews(status);
