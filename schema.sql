-- TimescaleDB schema for Agent Reach Signal Tracker

CREATE TABLE IF NOT EXISTS agent_reach_signals (
    captured_at  TIMESTAMPTZ NOT NULL,
    platform     TEXT NOT NULL,
    query_topic  TEXT NOT NULL,
    item_id      TEXT NOT NULL,
    title        TEXT NOT NULL,
    author       TEXT,
    url          TEXT NOT NULL,
    published_at TIMESTAMPTZ,
    score        DOUBLE PRECISION DEFAULT 0,
    raw_meta     JSONB,
    PRIMARY KEY (platform, item_id, captured_at)
) WITH (
    tsdb.hypertable,
    tsdb.partition_column = 'captured_at',
    tsdb.enable_columnstore = true,
    tsdb.segmentby = 'platform',
    tsdb.orderby = 'captured_at DESC',
    tsdb.sparse_index = 'minmax(score)'
);

CREATE INDEX IF NOT EXISTS idx_reach_platform_time
    ON agent_reach_signals (platform, captured_at DESC);

CREATE MATERIALIZED VIEW IF NOT EXISTS agent_reach_hourly
WITH (timescaledb.continuous) AS
SELECT
    time_bucket(INTERVAL '1 hour', captured_at) AS bucket,
    platform,
    COUNT(*) AS signal_count,
    AVG(score) AS avg_score,
    MAX(score) AS max_score
FROM agent_reach_signals
GROUP BY bucket, platform;
