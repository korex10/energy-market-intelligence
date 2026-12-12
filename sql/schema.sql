-- Energy Market Intelligence: SQLite star schema + ETL audit tables.
-- Idempotent: safe to run on every refresh.
PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- dimensions
CREATE TABLE IF NOT EXISTS dim_series (
    series_id   TEXT PRIMARY KEY,            -- wti | brent | henry_hub
    name        TEXT NOT NULL,
    unit        TEXT NOT NULL,               -- $/bbl, $/MMBtu
    eia_route   TEXT NOT NULL,               -- e.g. petroleum/pri/spt
    eia_series  TEXT NOT NULL                -- e.g. RWTC
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key    TEXT PRIMARY KEY,            -- YYYY-MM-DD
    year        INTEGER NOT NULL,
    quarter     INTEGER NOT NULL,
    month       INTEGER NOT NULL,
    month_name  TEXT NOT NULL,
    year_month  TEXT NOT NULL,               -- YYYY-MM
    iso_week    INTEGER NOT NULL,
    is_weekday  INTEGER NOT NULL CHECK (is_weekday IN (0, 1))
);

-- ---------------------------------------------------------------- fact
-- One row per series per trading day. Re-loading the same data changes nothing;
-- a changed value (EIA revision) is updated and logged in fact_price_revision.
CREATE TABLE IF NOT EXISTS fact_price (
    series_id   TEXT NOT NULL REFERENCES dim_series(series_id),
    date_key    TEXT NOT NULL REFERENCES dim_date(date_key),
    value       REAL NOT NULL,
    source      TEXT NOT NULL CHECK (source IN ('api', 'mirror', 'sample')),
    loaded_run  TEXT NOT NULL,
    PRIMARY KEY (series_id, date_key)
);
CREATE INDEX IF NOT EXISTS ix_fact_price_date ON fact_price(date_key);

CREATE TABLE IF NOT EXISTS fact_price_revision (
    series_id   TEXT NOT NULL,
    date_key    TEXT NOT NULL,
    old_value   REAL NOT NULL,
    new_value   REAL NOT NULL,
    run_id      TEXT NOT NULL,
    PRIMARY KEY (series_id, date_key, run_id)
);

-- ---------------------------------------------------------------- ETL audit
CREATE TABLE IF NOT EXISTS etl_run (
    run_id        TEXT PRIMARY KEY,
    run_date      TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    mode          TEXT NOT NULL,             -- auto | api | mirror | sample
    status        TEXT,                      -- OK | OK_WITH_WARNINGS | BLOCKED_BY_DQ | ERROR
    rows_inserted INTEGER DEFAULT 0,
    rows_updated  INTEGER DEFAULT 0,
    rows_unchanged INTEGER DEFAULT 0,
    checks_pass   INTEGER DEFAULT 0,
    checks_warn   INTEGER DEFAULT 0,
    checks_fail   INTEGER DEFAULT 0,
    duration_s    REAL,
    error         TEXT                       -- redacted
);

CREATE TABLE IF NOT EXISTS source_extract (
    run_id      TEXT NOT NULL REFERENCES etl_run(run_id),
    series_id   TEXT NOT NULL,
    source      TEXT NOT NULL,
    raw_file    TEXT NOT NULL,
    bytes       INTEGER NOT NULL,
    sha256      TEXT NOT NULL,
    rows        INTEGER NOT NULL,
    units       TEXT,
    loaded      INTEGER NOT NULL,            -- 0 = quarantined by a FAIL check
    attempts    TEXT NOT NULL,               -- JSON, redacted
    PRIMARY KEY (run_id, series_id)
);

CREATE TABLE IF NOT EXISTS dq_check (
    run_id      TEXT NOT NULL REFERENCES etl_run(run_id),
    series_id   TEXT NOT NULL,
    check_name  TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('PASS', 'WARN', 'FAIL')),
    detail      TEXT
);
CREATE INDEX IF NOT EXISTS ix_dq_run ON dq_check(run_id);

-- ---------------------------------------------------------------- views
DROP VIEW IF EXISTS v_price_daily;
CREATE VIEW v_price_daily AS
SELECT f.date_key, f.series_id, s.name, s.unit, f.value, f.source
FROM fact_price f JOIN dim_series s USING (series_id);

DROP VIEW IF EXISTS v_daily_change;
CREATE VIEW v_daily_change AS
SELECT series_id, date_key, value,
       LAG(value) OVER w AS prev_value,
       CASE WHEN LAG(value) OVER w > 0 THEN 100.0 * (value / LAG(value) OVER w - 1) END AS pct_change
FROM fact_price
WINDOW w AS (PARTITION BY series_id ORDER BY date_key);

DROP VIEW IF EXISTS v_monthly;
CREATE VIEW v_monthly AS
SELECT f.series_id, d.year_month, d.year, d.month,
       AVG(f.value) AS avg_value, MIN(f.value) AS min_value, MAX(f.value) AS max_value,
       COUNT(*) AS trading_days
FROM fact_price f JOIN dim_date d USING (date_key)
GROUP BY f.series_id, d.year_month;

DROP VIEW IF EXISTS v_brent_wti_spread;
CREATE VIEW v_brent_wti_spread AS
SELECT b.date_key, b.value AS brent, w.value AS wti, b.value - w.value AS spread
FROM fact_price b JOIN fact_price w ON w.date_key = b.date_key AND w.series_id = 'wti'
WHERE b.series_id = 'brent';
