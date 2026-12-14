SELECT agency,
       mode,
       CAST(SUBSTR(month, 1, 4) AS INTEGER) AS year,
       COUNT(*) AS months,
       SUM(boardings) AS boardings,
       SUM(hours) AS vehicle_revenue_hours
FROM monthly
GROUP BY agency, mode, year
ORDER BY agency, mode, year;
