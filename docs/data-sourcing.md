# Dataset shortlist & eligibility — candidate only

## Source candidates
- Santi et al. (2026), DOI: 10.46604/peti.2026.16540: paper reports 6,741 shrimp pond records (2017–2025), DO/pH/temp/salinity; **public raw download not verified**, request authors if necessary.
- Suasono et al. (2026), DOI: 10.1016/j.aquaeng.2025.102648: 1,075 readings across two shrimp ponds with four targets; **raw data access not verified**; temporal coverage irregular.
- Cure4Aqua WP6, DOI 10.5281/zenodo.17278396: openly hosted spreadsheet of DO, pH, salinity, temperature in 4 fish tanks; frequency/timestamps and predictive suitability must be audited.
- Mendeley Data, DOI 10.17632/3g2b4sh65m.1: six months of hourly tilapia data DO/pH/temp/turbidity; **salinity absent**; use as partial-target research baseline, not full 4-target evidence.
- Mendeley Data, DOI 10.17632/y78ty2g293.2: classification-focused synthetic/threshold-derived samples; do not present as temporal forecasting evidence.

## Acceptance checklist
1. Origin, DOI/URL, publisher, licence and download date recorded.
2. Confirm observation timestamps, pond/culture IDs, time zone, sampling frequency, units and file schema.
3. Check continuity, duplicates, time gaps, sensor provenance, missing values and possible data leakage.
4. Split chronologically per pond/target; train/validation/test strictly ordered.
5. Define horizon matching observed cadence; no rows from future used in feature preparation.
6. Evaluate persistence/naive baseline as comparison to Random Forest, per target MAE/RMSE and risk-alert metrics where relevant.
7. If any parameter unavailable/invalid, mark its inference unavailable, do not manufacture training targets.
8. Keep raw large datasets outside Git; maintain source manifest and preprocessing script.
