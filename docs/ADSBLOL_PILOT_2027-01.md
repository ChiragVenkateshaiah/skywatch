# adsb.lol archive pilot: 7 days, extracted off-platform, compact tables to Unity Catalog (2027-01-02)
User approved: "Do step 0 and also start 7-day pilot. We have enough storage in Databricks Free Edition. Let's push data there. Let's use the storage strategically." Bars below were written BEFORE any pilot table was looked at. Workspace job runs: **zero** (ledger stays 9 of 10); uploads are file and SQL-statement calls, not job runs.

## Design
- **Days:** 2026-12-07 to 2026-12-13 (seven consecutive days, every weekday once; production archive, about 3 GB each) **plus 2026-12-01** as a cross-source check day (the one day where ADS-B Exchange, already in gold, and adsb.lol overlap). The eighth day is a deliberate addition to the "7-day" pilot, for validation only.
- **Extractor:** `src/lib/trace_extract.py` + `scripts/extract_adsblol_day.py` (branch `feat/adsblol-extract`, 16 tests, mutation-checked): per-aircraft traces resampled to one row per minute within 120 nm of KATL (positions at most 60 s old), silver-shaped columns (phase, heading error, ...), plus per-minute counts of aircraft in rings 120-180, 180-250, 250-400 nm and how many head toward KATL. Raw archives stay off-platform and are deleted after extraction.
- **Storage (strategic):** a **separate schema `skywatch.adsblol`** (never mixed into `skywatch.stream` gold: one source per experiment) with small managed Delta tables: `positions_1m`, `far_ring_1m`, `day_manifest` (day, counts, extractor version, source, licence note). Compact derived data only (tens of MB per day, not the 3 GB archive). Files staged through a Volume.
- **Licence:** ODbL; attribution "Contains information from adsb.lol (ODbL)" in the manifest and README; not published anywhere.

## Bars
**Integrity (must all hold before any further use)**
- **I1:** unreadable trace files <= 0.1 % of files per day.
- **I2:** every day has >= 1,000 aircraft within 120 nm and no 15-minute gap of zero rows.
- **I3:** rows within the day, at most one row per aircraft per minute, no altitude outside -1500 to 60000 ft.
**Cross-source (2026-12-01, against gold's ADS-B Exchange rows, same 100 nm, same minutes)**
- **X1:** distinct aircraft within 100 nm: adsb.lol within **+-10 %** of ADS-B Exchange.
- **X2:** aircraft-present per quarter-hour: correlation >= 0.95 and the median ratio within **+-10 %**.
- **X3:** touchdown counts per quarter-hour (same detection rule as gold, when run): median ratio within +-15 %. If X1 or X2 fails the two sources are not interchangeable and pooled use needs a source flag.
**Value (nested leave-one-day-out, 38 old days plus 7 new days, pooled and weekday-specific profiles; touchdown counts need the gold detection rule)**
- **V1 (compatibility):** the 7 new days are forecast by the 38-day pooled profile with a MAE inside the range of the 38 old LODO day errors.
- **V2 (help):** adding the 7 days lowers pooled-profile LODO MAE on the 38 old days by >= 3 %. **My prediction from the learning curve: this will MISS** (pooled is flat from about 15 days). Stated in advance so a miss is not news.
- **V3 (weekday profile):** the weekday-specific profile's MAE falls by >= 5 % with the 7 days (it is still on the falling part of its curve), while staying worse than pooled.
A miss is reported as a miss. What a pass would not show: anything about live days, other seasons, or Model 1 accuracy.
