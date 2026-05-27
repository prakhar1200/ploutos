-- ─────────────────────────────────────────────────────────
-- Ploutos — initial schema
-- Runs automatically when postgres container starts.
-- Owner: Platform team (observability service)
-- ─────────────────────────────────────────────────────────

-- Extensions
CREATE EXTENSION IF NOT EXISTS "pgcrypto";


-- ─── reasoning_log ────────────────────────────────────────
-- Every LLM reasoning decision is written here.
-- outcome and pnl_dollars are NULL until the trade closes —
-- the execution service back-fills them for the learning loop.

CREATE TABLE IF NOT EXISTS reasoning_log (
    id             UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id       UUID        UNIQUE NOT NULL,
    snapshot_id    UUID,
    ts             TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- signal
    signal         TEXT        NOT NULL CHECK (signal IN ('BULLISH','BEARISH','NO_SETUP')),
    confidence     FLOAT       NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    rationale      TEXT        NOT NULL,
    raw_llm        TEXT,                  -- full unprocessed LLM response

    -- market context at decision time
    features       JSONB       NOT NULL DEFAULT '{}',
    price          FLOAT,
    rsi_14         FLOAT,
    vwap           FLOAT,
    volume_ratio   FLOAT,

    -- skill metadata
    skill_version  TEXT        NOT NULL DEFAULT 'unknown',
    model          TEXT,

    -- learning loop (back-filled by execution service on trade close)
    outcome        TEXT        CHECK (outcome IN ('WIN','LOSS','EXPIRED','OPEN')),
    pnl_dollars    NUMERIC(10,2),
    trade_id       UUID,

    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_reasoning_log_ts       ON reasoning_log (ts DESC);
CREATE INDEX IF NOT EXISTS idx_reasoning_log_signal   ON reasoning_log (signal);
CREATE INDEX IF NOT EXISTS idx_reasoning_log_outcome  ON reasoning_log (outcome);
CREATE INDEX IF NOT EXISTS idx_reasoning_log_features ON reasoning_log USING gin (features);


-- ─── trade_log ────────────────────────────────────────────
-- Every executed trade (paper or live) is recorded here.

CREATE TABLE IF NOT EXISTS trade_log (
    id             UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    reasoning_id   UUID        REFERENCES reasoning_log(id),
    signal_event_id UUID,

    -- instrument
    symbol         TEXT        NOT NULL DEFAULT 'SPXW',
    option_type    TEXT        CHECK (option_type IN ('call','put')),
    strike         FLOAT,
    expiry         TEXT,
    quantity       INT         NOT NULL DEFAULT 1,

    -- execution
    direction      TEXT        NOT NULL CHECK (direction IN ('BULLISH','BEARISH')),
    entry_price    FLOAT       NOT NULL,
    exit_price     FLOAT,
    stop_price     FLOAT,
    target_price   FLOAT,
    order_id       TEXT,

    -- outcome
    status         TEXT        NOT NULL DEFAULT 'OPEN'
                               CHECK (status IN ('OPEN','CLOSED','CANCELLED')),
    outcome        TEXT        CHECK (outcome IN ('WIN','LOSS','EXPIRED')),
    pnl_dollars    NUMERIC(10,2),
    exit_reason    TEXT,       -- target_hit | stop_hit | time_exit | manual

    -- timing
    opened_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at      TIMESTAMPTZ,
    duration_secs  INT GENERATED ALWAYS AS (
        EXTRACT(EPOCH FROM (closed_at - opened_at))::INT
    ) STORED,

    -- mode
    execution_mode TEXT        NOT NULL DEFAULT 'alert'
                               CHECK (execution_mode IN ('alert','auto'))
);

CREATE INDEX IF NOT EXISTS idx_trade_log_opened_at ON trade_log (opened_at DESC);
CREATE INDEX IF NOT EXISTS idx_trade_log_status    ON trade_log (status);
CREATE INDEX IF NOT EXISTS idx_trade_log_outcome   ON trade_log (outcome);


-- ─── market_snapshots ─────────────────────────────────────
-- Optional: store raw snapshots for backtesting / replay.
-- Partition by day in production to manage size.

CREATE TABLE IF NOT EXISTS market_snapshots (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    event_id     UUID        UNIQUE NOT NULL,
    ts           TIMESTAMPTZ NOT NULL DEFAULT now(),
    symbol       TEXT        NOT NULL DEFAULT 'SPX',
    price        FLOAT       NOT NULL,
    open         FLOAT,
    high         FLOAT,
    low          FLOAT,
    volume       BIGINT,
    features     JSONB       NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_snapshots_ts     ON market_snapshots (ts DESC);
CREATE INDEX IF NOT EXISTS idx_snapshots_symbol ON market_snapshots (symbol, ts DESC);


-- ─── Views for common analytics queries ───────────────────

CREATE OR REPLACE VIEW v_win_loss_by_signal AS
SELECT
    r.signal,
    COUNT(*)                                          AS total_signals,
    COUNT(t.id)                                       AS trades_taken,
    COUNT(t.id) FILTER (WHERE t.outcome = 'WIN')      AS wins,
    COUNT(t.id) FILTER (WHERE t.outcome = 'LOSS')     AS losses,
    ROUND(
        COUNT(t.id) FILTER (WHERE t.outcome = 'WIN')::NUMERIC
        / NULLIF(COUNT(t.id), 0) * 100, 1
    )                                                 AS win_rate_pct,
    ROUND(SUM(t.pnl_dollars), 2)                      AS total_pnl
FROM reasoning_log r
LEFT JOIN trade_log t ON t.reasoning_id = r.id
WHERE r.signal != 'NO_SETUP'
GROUP BY r.signal;


CREATE OR REPLACE VIEW v_daily_summary AS
SELECT
    DATE(r.ts)                                        AS trade_date,
    COUNT(r.id)                                       AS reasoning_calls,
    COUNT(t.id)                                       AS trades,
    COUNT(t.id) FILTER (WHERE t.outcome = 'WIN')      AS wins,
    COUNT(t.id) FILTER (WHERE t.outcome = 'LOSS')     AS losses,
    ROUND(SUM(t.pnl_dollars), 2)                      AS daily_pnl,
    ROUND(AVG(r.confidence), 3)                       AS avg_confidence
FROM reasoning_log r
LEFT JOIN trade_log t ON t.reasoning_id = r.id
GROUP BY DATE(r.ts)
ORDER BY trade_date DESC;
