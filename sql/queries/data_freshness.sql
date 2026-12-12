-- Freshness and provenance per series as of the latest successful load.
SELECT f.series_id, MAX(f.date_key) AS last_date,
       CAST(julianday((SELECT run_date FROM etl_run ORDER BY started_at DESC LIMIT 1)) - julianday(MAX(f.date_key)) AS INTEGER) AS days_old,
       COUNT(*) AS rows_total,
       (SELECT source FROM fact_price g WHERE g.series_id = f.series_id ORDER BY date_key DESC LIMIT 1) AS latest_source
FROM fact_price f
GROUP BY f.series_id
ORDER BY f.series_id;
