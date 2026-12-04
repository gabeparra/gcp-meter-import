WITH revisions AS (
  SELECT day, meters, watt_hours,
         ROW_NUMBER() OVER (PARTITION BY site, day ORDER BY created DESC, generation DESC) AS sequence_number
  FROM `demo-meter-import.usage.batch_revisions`
)
SELECT day, COUNT(*) AS sites, SUM(meters) AS meters, SUM(watt_hours) AS watt_hours
FROM revisions
WHERE sequence_number = 1
GROUP BY day
ORDER BY day
