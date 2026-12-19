-- Landed-to-queryable time of the files that landed since :'since'.
-- Run: psql -d <database> -v since='2026-12-19T16:00:00Z' -f loadtest/latency_summary.sql
SELECT count(*) AS files, sum(data_rows) AS rows,
       round(sum(data_rows) / extract(epoch FROM max(landed_at) - min(landed_at)), 1) AS rows_per_s,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds)::numeric, 1) AS median_s,
       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY seconds)::numeric, 1) AS p95_s,
       round(max(seconds), 1) AS worst_s,
       count(*) FILTER (WHERE seconds > 30) AS files_over_30_s
FROM file_latency
WHERE landed_at >= :'since';
