-- Pipeline reliability: last 20 runs.
SELECT run_id, run_date, mode, status, rows_inserted, rows_updated, rows_unchanged,
       checks_pass, checks_warn, checks_fail, ROUND(duration_s, 2) AS duration_s
FROM etl_run ORDER BY started_at DESC LIMIT 20;
