WITH base AS (SELECT icao, snapshot_ts, dist_to_apt_nm, inbound_flag, is_grounded, gs_kt FROM skywatch.stream.gold_tracks WHERE snapshot_ts >= '2026-12-01' AND snapshot_ts < '2026-12-02'),
refs AS (SELECT DISTINCT snapshot_ts T FROM base WHERE minute(snapshot_ts) % 5 = 4),
latest AS (SELECT r.T, b.*, (unix_timestamp(r.T)-unix_timestamp(b.snapshot_ts))/60.0 age_min,
   row_number() OVER (PARTITION BY r.T, b.icao ORDER BY b.snapshot_ts DESC) rn FROM refs r JOIN base b ON b.snapshot_ts <= r.T AND b.snapshot_ts >= r.T - INTERVAL 20 MINUTES),
l AS (SELECT * FROM latest WHERE rn = 1 AND inbound_flag AND NOT is_grounded AND dist_to_apt_nm IS NOT NULL AND dist_to_apt_nm <= 120 AND gs_kt IS NOT NULL AND gs_kt > 40)
