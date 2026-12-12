-- Year-over-year change of the monthly average (same month, previous year).
SELECT cur.series_id, cur.year_month,
       ROUND(cur.avg_value, 3) AS avg_value, ROUND(prev.avg_value, 3) AS avg_value_prev_year,
       ROUND(100.0 * (cur.avg_value / prev.avg_value - 1), 2) AS yoy_pct
FROM v_monthly cur
JOIN v_monthly prev ON prev.series_id = cur.series_id AND prev.year = cur.year - 1 AND prev.month = cur.month
WHERE cur.year_month >= strftime('%Y-%m', date((SELECT MAX(date_key) FROM fact_price), '-12 months'))
ORDER BY cur.series_id, cur.year_month;
