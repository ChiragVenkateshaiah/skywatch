WITH q AS (SELECT day FROM skywatch.stream.gold_day_quality WHERE usable),
g AS (SELECT icao, ac_type, snapshot_ts, dist_to_apt_nm, bearing_to_apt, heading_err_deg, alt_ft, gs_kt, vrate_fpm, closure_kt, turn_rate_dps, sel_altitude_ft, phase, inbound_flag, is_grounded, lat, lon,
        timestamp_seconds(CAST(ceil(unix_timestamp(snapshot_ts) / 900.0) * 900 AS BIGINT)) AS T
      FROM skywatch.stream.gold_tracks
      WHERE date(snapshot_ts) IN (SELECT day FROM q) OR date(snapshot_ts + INTERVAL 1 MINUTE) IN (SELECT day FROM q)),
near AS (SELECT * FROM g WHERE unix_timestamp(T) - unix_timestamp(snapshot_ts) BETWEEN 0 AND 60),
latest AS (SELECT *, row_number() OVER (PARTITION BY T, icao ORDER BY snapshot_ts DESC) rn FROM near),
c AS (SELECT minute_ts, sum(n_inbound) AS n_inbound_common_rings FROM skywatch.stream.gold_congestion WHERE ring IN ('00-40','40-100') AND apt_icao = 'KATL' GROUP BY 1)
SELECT l.T, l.icao, l.ac_type, l.snapshot_ts, l.dist_to_apt_nm, l.bearing_to_apt, l.heading_err_deg, l.alt_ft, l.gs_kt, l.vrate_fpm, l.closure_kt, l.turn_rate_dps, l.sel_altitude_ft, l.phase,
       coalesce(c.n_inbound_common_rings, 0) AS airport_inbound_count
FROM latest l LEFT JOIN c ON c.minute_ts = date_trunc('MINUTE', l.snapshot_ts)
WHERE l.rn = 1 AND l.inbound_flag AND NOT l.is_grounded AND l.dist_to_apt_nm IS NOT NULL AND l.dist_to_apt_nm <= 120 AND l.gs_kt IS NOT NULL AND l.gs_kt > 40
  AND date(l.T) IN (SELECT day FROM q)
