-- Latest value per series with 1w / 1m / 1y change, 52-week range and position.
-- Same definitions as the Python metrics and the Power BI measures, so all three
-- reconcile: "N days ago" = last close on or before (last date - N calendar days);
-- 52-week window = dates strictly after (last date - 365 days).
WITH last AS (
    SELECT series_id, MAX(date_key) AS d FROM fact_price GROUP BY series_id
), x AS (
    SELECT l.series_id, l.d AS last_date,
        (SELECT value FROM fact_price f WHERE f.series_id = l.series_id AND f.date_key = l.d) AS last_value,
        (SELECT value FROM fact_price f WHERE f.series_id = l.series_id AND f.date_key <= date(l.d, '-7 days')
            ORDER BY date_key DESC LIMIT 1) AS value_7d,
        (SELECT value FROM fact_price f WHERE f.series_id = l.series_id AND f.date_key <= date(l.d, '-30 days')
            ORDER BY date_key DESC LIMIT 1) AS value_30d,
        (SELECT value FROM fact_price f WHERE f.series_id = l.series_id AND f.date_key <= date(l.d, '-365 days')
            ORDER BY date_key DESC LIMIT 1) AS value_365d,
        (SELECT MAX(value) FROM fact_price f WHERE f.series_id = l.series_id AND f.date_key > date(l.d, '-365 days')) AS high_52w,
        (SELECT MIN(value) FROM fact_price f WHERE f.series_id = l.series_id AND f.date_key > date(l.d, '-365 days')) AS low_52w
    FROM last l
)
SELECT x.series_id, s.name, s.unit, last_date, last_value,
       100.0 * (last_value / value_7d - 1)   AS chg_1w_pct,
       100.0 * (last_value / value_30d - 1)  AS chg_1m_pct,
       100.0 * (last_value / value_365d - 1) AS chg_1y_pct,
       high_52w, low_52w,
       CASE WHEN high_52w > low_52w THEN 100.0 * (last_value - low_52w) / (high_52w - low_52w) END AS pos_in_52w_range_pct
FROM x JOIN dim_series s USING (series_id)
ORDER BY x.series_id;
