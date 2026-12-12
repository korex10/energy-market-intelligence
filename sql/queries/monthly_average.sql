-- Monthly average price per series for the last 24 months, with month-on-month change.
SELECT series_id, year_month, ROUND(avg_value, 3) AS avg_value, trading_days,
       ROUND(100.0 * (avg_value / LAG(avg_value) OVER (PARTITION BY series_id ORDER BY year_month) - 1), 2) AS mom_pct
FROM v_monthly
WHERE year_month >= strftime('%Y-%m', date((SELECT MAX(date_key) FROM fact_price), '-24 months'))
ORDER BY series_id, year_month;
