WITH s AS (SELECT seg_id, icao, callsign, ac_type, snapshot_ts, dist_to_apt_nm d, alt_ft, gs_kt, vrate_fpm, is_grounded, inbound_flag FROM skywatch.stream.gold_tracks WHERE date(snapshot_ts) = '2026-12-01'),
segs AS (SELECT seg_id, first(icao) icao, first(callsign) callsign, first(ac_type) ac_type, min(d) min_d, max(CAST(inbound_flag AS INT)) any_inb, count(*) n,
   min_by(alt_ft, d) alt_at_min_d, min_by(gs_kt, d) gs_at_min_d, min_by(snapshot_ts, d) closest_ts, max_by(d, snapshot_ts) last_d, max_by(alt_ft, snapshot_ts) last_alt,
   max_by(gs_kt, snapshot_ts) last_gs, max(snapshot_ts) last_ts, min(snapshot_ts) first_ts, max(CAST(is_grounded AS INT)) any_grounded, sum(CASE WHEN d <= 5 THEN 1 ELSE 0 END) n_within5
   FROM s GROUP BY seg_id),
cand AS (SELECT g.* FROM segs g WHERE g.any_inb = 1 AND g.min_d <= 5 AND NOT EXISTS (SELECT 1 FROM skywatch.stream.gold_touchdowns t WHERE t.seg_id = g.seg_id)),
after AS (SELECT c.seg_id, max(s.alt_ft) max_alt_after FROM cand c JOIN s ON s.seg_id = c.seg_id AND s.snapshot_ts > c.closest_ts GROUP BY c.seg_id),
j AS (SELECT c.*, a.max_alt_after,
  CASE WHEN c.any_grounded = 1 AND c.min_d <= 3 THEN 'A grounded near KATL, no touchdown row'
       WHEN c.last_d <= 5 AND c.last_alt - 1026 <= 1500 THEN 'B track ends low (under 1,500 ft AGL) within 5 nm: likely landed, detection missed or signal lost'
       WHEN c.alt_at_min_d - 1026 <= 2500 AND coalesce(a.max_alt_after, 0) >= c.alt_at_min_d + 1500 THEN 'C low approach then climbs away: go-around, missed approach or low pass'
       WHEN c.alt_at_min_d - 1026 > 3000 THEN 'D passes within 5 nm at altitude (over 3,000 ft AGL): no approach'
       ELSE 'E other' END cls
  FROM cand c LEFT JOIN after a ON a.seg_id = c.seg_id)
