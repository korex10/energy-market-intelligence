-- Ten largest absolute daily % moves per series in the last 365 days.
WITH ranked AS (
    SELECT series_id, date_key, prev_value, value, pct_change,
           ROW_NUMBER() OVER (PARTITION BY series_id ORDER BY ABS(pct_change) DESC) AS rk
    FROM v_daily_change
    WHERE pct_change IS NOT NULL
      AND date_key > date((SELECT MAX(date_key) FROM fact_price), '-365 days')
)
SELECT series_id, rk, date_key, prev_value, value, ROUND(pct_change, 2) AS pct_change
FROM ranked WHERE rk <= 10
ORDER BY series_id, rk;
