-- ============================================================================================================
-- DRAFT, NOT DEPLOYED. Nothing in this file has been created in the workspace or run (docs/M3_WARNING_PLAN.md
-- step 4). It is text for review. Creating the alert changes the workspace and needs a go-ahead.
--
-- M3 warning: the Model 2 forecast shows more arrivals than the airport can take in the next hour.
-- Thresholds mirror lib/warning_rule.py (pinned by tests/test_m3_alert_sql.py):
--   window 4 bins (horizon_step < 4), capacity per bin = AAR / 4, strictly greater, >= 2 bins, run age <= 30 min.
-- :aar is the AAR in landings per hour. It is NOT known (plan D1); the caller must supply it, there is no default.
-- This is the "warn" test only. watch / ok / stale / no_forecast are not expressed here. There is no reminder: one message
-- when a warning starts (decision 2026-12-31); the alert's own re-notify setting is set to a day as a bound, its meaning unverified.
-- ============================================================================================================
WITH latest AS (
  SELECT max(scored_at) AS scored_at
  FROM skywatch.stream.demand_forecast
  WHERE apt_icao = 'KATL'
)
SELECT
  l.scored_at,
  timestampdiff(MINUTE, l.scored_at, current_timestamp())                      AS run_age_min,
  count_if(f.predicted_mean > :aar / 4)                                        AS bins_over,
  count_if(f.predicted_mean > :aar / 4) >= 2
    AND timestampdiff(MINUTE, l.scored_at, current_timestamp()) <= 30          AS warn
FROM latest l
LEFT JOIN skywatch.stream.demand_forecast f
  ON f.scored_at = l.scored_at AND f.apt_icao = 'KATL' AND f.horizon_step < 4
GROUP BY l.scored_at
