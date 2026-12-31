-- SkyWatch arrivals desk: trusted SQL functions for the Genie space (docs/M2_GENIE_DESK_PLAN.md, G2).
-- Design rule: the ML models predict; these functions only read what the models wrote.
-- Reads only: skywatch.stream.predictions, skywatch.stream.demand_forecast,
--             skywatch.stream.predictions_scored, skywatch.ml.eta_interval.
-- There is no gate or crew data, so no function returns a crew or gate count.
-- Every run-based function returns the run time (scored_at) and its age, because the demo data is a replay.
-- Not applied yet: applying it changes the workspace (plan, section 7).
-- One CREATE per block, separated by a line that holds only "-- ;;" (the test splits on it).

CREATE SCHEMA IF NOT EXISTS skywatch.genie
  COMMENT 'SkyWatch arrivals desk: trusted functions for the Genie space';
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.arrivals_in_next(
  minutes INT COMMENT 'Look-ahead in minutes, 1 to 180')
RETURNS TABLE (rank INT, callsign STRING, ac_type STRING, eta_min DOUBLE, eta_low_min DOUBLE,
               eta_high_min DOUBLE, touchdown_utc STRING, dist_nm DOUBLE, phase STRING,
               scored_at TIMESTAMP, run_age_min DOUBLE)
COMMENT 'Aircraft that Model 1 predicts will land at KATL within the next N minutes of the latest run, soonest first. Each row has the predicted minutes to touchdown, the range (low to high, about 8 in 10 landings fall inside), the touchdown time (HH:MM UTC), distance (nm) and phase. run_age_min says how old the run is; a large value means the data is a replay or stale. Use it for: who lands in the next 20 minutes, list the next arrivals.'
RETURN
  SELECT rank, callsign, ac_type, eta_min, eta_low_min, eta_high_min, touchdown_utc, dist_nm, phase,
         scored_at, run_age_min
  FROM (
    SELECT CAST(row_number() OVER (ORDER BY predicted_eta_min) AS INT) AS rank,
           coalesce(nullif(trim(callsign), ''), icao) AS callsign,
           ac_type,
           round(predicted_eta_min, 1) AS eta_min,
           round(eta_lo_min, 1) AS eta_low_min,
           round(eta_hi_min, 1) AS eta_high_min,
           date_format(predicted_touchdown_ts, 'HH:mm') AS touchdown_utc,
           round(dist_to_apt_nm, 0) AS dist_nm,
           phase,
           scored_at,
           round((unix_timestamp(current_timestamp()) - unix_timestamp(scored_at)) / 60, 0) AS run_age_min
    FROM skywatch.stream.predictions
    WHERE scored_at = (SELECT max(scored_at) FROM skywatch.stream.predictions)
      AND predicted_eta_min <= least(greatest(minutes, 1), 180)
  )
  ORDER BY rank;
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.arrivals_count_next(
  minutes INT COMMENT 'Look-ahead in minutes, 1 to 180')
RETURNS TABLE (look_ahead_min INT, expected_arrivals INT, surely_within INT, possibly_within INT,
               model_version BIGINT, scored_at TIMESTAMP, run_age_min DOUBLE)
COMMENT 'How many aircraft Model 1 predicts will land at KATL within the next N minutes of the latest run. expected_arrivals uses the predicted time. surely_within counts aircraft whose whole range ends inside N minutes. possibly_within counts aircraft whose range starts inside N minutes. The three numbers show how sure the prediction is. No rows means Model 1 has not run.'
RETURN
  SELECT p.n,
         CAST(count_if(t.predicted_eta_min <= p.n) AS INT),
         CAST(count_if(t.eta_hi_min <= p.n) AS INT),
         CAST(count_if(t.eta_lo_min <= p.n) AS INT),
         max(t.model_version), max(t.scored_at),
         round((unix_timestamp(current_timestamp()) - unix_timestamp(max(t.scored_at))) / 60, 0)
  FROM skywatch.stream.predictions t
  CROSS JOIN (SELECT least(greatest(minutes, 1), 180) AS n) p
  WHERE t.scored_at = (SELECT max(scored_at) FROM skywatch.stream.predictions)
  GROUP BY p.n
  HAVING count(*) > 0;
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.flight_eta(
  cs STRING COMMENT 'Callsign such as DAL906, or the ICAO24 hex code')
RETURNS TABLE (callsign STRING, ac_type STRING, eta_min DOUBLE, eta_low_min DOUBLE, eta_high_min DOUBLE,
               touchdown_utc STRING, dist_nm DOUBLE, phase STRING, scored_at TIMESTAMP)
COMMENT 'One inbound aircraft by callsign (case-insensitive) or ICAO24: predicted minutes to touchdown with its range (low to high), touchdown time (HH:MM UTC), distance (nm) and phase, from the latest Model 1 run. No rows means the aircraft is not in the latest run.'
RETURN
  SELECT coalesce(nullif(trim(callsign), ''), icao), ac_type, round(predicted_eta_min, 1),
         round(eta_lo_min, 1), round(eta_hi_min, 1), date_format(predicted_touchdown_ts, 'HH:mm'),
         round(dist_to_apt_nm, 0), phase, scored_at
  FROM skywatch.stream.predictions
  WHERE scored_at = (SELECT max(scored_at) FROM skywatch.stream.predictions)
    AND (upper(trim(callsign)) = upper(trim(cs)) OR lower(icao) = lower(trim(cs)));
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.capacity_risk(
  aar_per_hour DOUBLE COMMENT 'Airport acceptance rate: landings per hour the airport can take. The user must give it; the demo repo uses 90 for KATL (unverified).')
RETURNS TABLE (bin_start_utc STRING, predicted DOUBLE, upper DOUBLE, capacity_per_15min DOUBLE,
               risk STRING, scored_at TIMESTAMP, forecast_age_min DOUBLE)
COMMENT 'Model 2 arrival-demand forecast for KATL, one row per 15-minute bin, compared with a capacity (AAR per hour divided by 4). risk is OVER when predicted arrivals exceed capacity, AT_RISK when only the upper end of the forecast range exceeds it, and OK otherwise. It says nothing about gates or crews: SkyWatch has no gate or crew data. forecast_age_min says how old the forecast is.'
RETURN
  SELECT date_format(bin_start_ts, 'HH:mm'),
         round(predicted_mean, 1),
         round(predicted_q90, 1),
         round(aar_per_hour / 4, 1),
         CASE WHEN predicted_mean > aar_per_hour / 4 THEN 'OVER'
              WHEN predicted_q90 > aar_per_hour / 4 THEN 'AT_RISK'
              ELSE 'OK' END,
         scored_at,
         round((unix_timestamp(current_timestamp()) - unix_timestamp(scored_at)) / 60, 0)
  FROM skywatch.stream.demand_forecast
  WHERE scored_at = (SELECT max(scored_at) FROM skywatch.stream.demand_forecast)
  ORDER BY horizon_step;
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.capacity_risk_summary(
  aar_per_hour DOUBLE COMMENT 'Airport acceptance rate: landings per hour. The user must give it.')
RETURNS TABLE (next_hour_predicted DOUBLE, next_hour_capacity DOUBLE, bins_over INT, bins_at_risk INT,
               first_over_bin_utc STRING, next_hour_risk STRING, scored_at TIMESTAMP, forecast_age_min DOUBLE)
COMMENT 'One-row answer to: is the next hour going to be heavy? From the Model 2 forecast, the first 4 bins (one hour): predicted arrivals, capacity (AAR per hour), how many 15-minute bins are OVER capacity and how many AT_RISK, the first OVER bin, and an overall risk (OVER, AT_RISK or OK). It does not say how many crews are needed: SkyWatch has no gate or crew data. No rows means no forecast exists.'
RETURN
  SELECT round(sum(t.predicted_mean), 1),
         round(p.aar, 1),
         CAST(count_if(t.predicted_mean > p.aar / 4) AS INT),
         CAST(count_if(t.predicted_mean <= p.aar / 4 AND t.predicted_q90 > p.aar / 4) AS INT),
         date_format(min(CASE WHEN t.predicted_mean > p.aar / 4 THEN t.bin_start_ts END), 'HH:mm'),
         CASE WHEN sum(t.predicted_mean) > p.aar OR count_if(t.predicted_mean > p.aar / 4) > 0 THEN 'OVER'
              WHEN count_if(t.predicted_q90 > p.aar / 4) > 0 THEN 'AT_RISK'
              ELSE 'OK' END,
         max(t.scored_at),
         round((unix_timestamp(current_timestamp()) - unix_timestamp(max(t.scored_at))) / 60, 0)
  FROM skywatch.stream.demand_forecast t
  CROSS JOIN (SELECT aar_per_hour AS aar) p
  WHERE t.scored_at = (SELECT max(scored_at) FROM skywatch.stream.demand_forecast)
    AND t.horizon_step < 4
  GROUP BY p.aar
  HAVING count(*) > 0;
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.eta_range_info()
RETURNS TABLE (model_version BIGINT, halfwidth_min DOUBLE, target_coverage DOUBLE, check_coverage DOUBLE,
               check_days STRING, n_errors BIGINT, source STRING, calibrated_at TIMESTAMP)
COMMENT 'How the Model 1 prediction range is built for the model version in the latest run: half-width in minutes (range = prediction plus or minus this, low end not below 0), the coverage aimed for, the coverage measured on later check days, how many errors set the width, and where the width came from. No rows means the version has no calibrated range.'
RETURN
  SELECT model_version, round(halfwidth_min, 2), target_coverage, round(check_coverage, 3), check_days,
         n_errors, source, created_at
  FROM skywatch.ml.eta_interval
  WHERE model_version = (SELECT max(model_version) FROM skywatch.stream.predictions
                         WHERE scored_at = (SELECT max(scored_at) FROM skywatch.stream.predictions))
  ORDER BY created_at DESC
  LIMIT 1;
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.range_scorecard()
RETURNS TABLE (n_scored BIGINT, n_covered BIGINT, coverage DOUBLE, status STRING)
COMMENT 'How often the real landing time fell inside the predicted range, over all scored predictions. coverage is NULL and status is insufficient_data when fewer than 200 predictions are scored (there is no coverage to quote then), below_floor when coverage is under 0.70, otherwise ok. In the demo this is mostly insufficient_data, because live scoring is paused.'
RETURN
  SELECT count(*), count_if(covered),
         CASE WHEN count(*) < 200 THEN NULL ELSE round(count_if(covered) / count(*), 3) END,
         CASE WHEN count(*) < 200 THEN 'insufficient_data'
              WHEN count_if(covered) * 10 < count(*) * 7 THEN 'below_floor'
              ELSE 'ok' END
  FROM skywatch.stream.predictions_scored
  WHERE covered IS NOT NULL
  HAVING count(*) > 0;
-- ;;
-- PROPOSED FOR V2 (not applied; docs/M2_GENIE_DESK_PLAN.md, "v2 proposal (not run)"). The two functions below
-- are new. The seven above are unchanged. Both exist because Genie ignored instructions for B03 (listed 3
-- flights, not the first) and B05 (returned a count, not the callsign list): the shape is fixed in SQL.
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.next_arrival()
RETURNS TABLE (rank INT, callsign STRING, ac_type STRING, eta_min DOUBLE, eta_low_min DOUBLE,
               eta_high_min DOUBLE, touchdown_utc STRING, dist_nm DOUBLE, phase STRING,
               scored_at TIMESTAMP, run_age_min DOUBLE)
COMMENT 'The ONE aircraft that Model 1 predicts will land next at KATL, from the latest run: exactly one row (rank 1), the smallest predicted minutes to touchdown. It has the range (low to high, about 8 in 10 landings fall inside), the touchdown time (HH:MM UTC), distance (nm) and phase. run_age_min says how old the run is; a large value means the data is a replay or stale. Use it for: which flight lands next, who lands first. Do not use it for a list. No rows means Model 1 has not run.'
RETURN
  SELECT CAST(1 AS INT) AS rank,
         coalesce(nullif(trim(callsign), ''), icao) AS callsign,
         ac_type,
         round(predicted_eta_min, 1) AS eta_min,
         round(eta_lo_min, 1) AS eta_low_min,
         round(eta_hi_min, 1) AS eta_high_min,
         date_format(predicted_touchdown_ts, 'HH:mm') AS touchdown_utc,
         round(dist_to_apt_nm, 0) AS dist_nm,
         phase,
         scored_at,
         round((unix_timestamp(current_timestamp()) - unix_timestamp(scored_at)) / 60, 0) AS run_age_min
  FROM skywatch.stream.predictions
  WHERE scored_at = (SELECT max(scored_at) FROM skywatch.stream.predictions)
  ORDER BY predicted_eta_min, icao
  LIMIT 1;
-- ;;
CREATE OR REPLACE FUNCTION skywatch.genie.arrivals_surely_within(
  minutes INT COMMENT 'Window in minutes, 1 to 180')
RETURNS TABLE (callsign STRING, ac_type STRING, eta_min DOUBLE, eta_low_min DOUBLE,
               eta_high_min DOUBLE, touchdown_utc STRING, scored_at TIMESTAMP, run_age_min DOUBLE)
COMMENT 'The LIST of aircraft (one row each, callsign first) that Model 1 predicts will surely land at KATL within the next N minutes: the whole range ends inside N minutes (eta_high_min at most N), in the latest run, soonest end of range first. It is a list, not a count: for a count use arrivals_count_next (surely_within). run_age_min says how old the run is; a large value means the data is a replay or stale. Use it for: which aircraft are surely landing within N minutes, list the aircraft whose whole range is inside N minutes. No rows means none, or Model 1 has not run.'
RETURN
  SELECT coalesce(nullif(trim(callsign), ''), icao) AS callsign,
         ac_type,
         round(predicted_eta_min, 1) AS eta_min,
         round(eta_lo_min, 1) AS eta_low_min,
         round(eta_hi_min, 1) AS eta_high_min,
         date_format(predicted_touchdown_ts, 'HH:mm') AS touchdown_utc,
         scored_at,
         round((unix_timestamp(current_timestamp()) - unix_timestamp(scored_at)) / 60, 0) AS run_age_min
  FROM skywatch.stream.predictions
  WHERE scored_at = (SELECT max(scored_at) FROM skywatch.stream.predictions)
    AND eta_hi_min <= least(greatest(minutes, 1), 180)
  ORDER BY eta_hi_min, callsign;
