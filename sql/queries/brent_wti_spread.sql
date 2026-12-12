-- Monthly Brent-minus-WTI spread ($/bbl): a market-structure signal and a data cross-check.
SELECT strftime('%Y-%m', date_key) AS year_month,
       ROUND(AVG(spread), 2) AS avg_spread, ROUND(MIN(spread), 2) AS min_spread,
       ROUND(MAX(spread), 2) AS max_spread, COUNT(*) AS common_days
FROM v_brent_wti_spread
WHERE date_key > date((SELECT MAX(date_key) FROM fact_price), '-365 days')
GROUP BY year_month
ORDER BY year_month;
