# Nitrá — DO risk classification study (research only)

This is a **separate early-warning research experiment**, not a replacement for the
DO/pH/temperature numeric Random Forest forecasters. No backend, model registry,
prediction endpoint, notification, or aerator behavior is changed. Salinity stays
`unavailable`. All observed values and bounds are in unverified Montería source
scale. The 60-minute horizon is **not** measured event-onset lead time.

## Run from repo root

```powershell
python -m ai.forecasting.early_warning_research `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --min 6 `
  --output ai/artifacts/forecasting/risk-do6.json `
  --details-csv ai/artifacts/forecasting/risk-do6-assessment.csv

python -m unittest discover -s ai/forecasting/tests -v
python -m ruff check ai/forecasting
```

The same **byte-for-byte normalized CSV** used for `export_research` is required.
Existing `.joblib` files must come from the trusted local export process; a hash
alone does not authenticate a malicious pickle. The report/CSV are produced under
ignored `ai/artifacts/` and must not be treated as live predictions.

For the alternative `--min 4` scenario, there are no positive examples in training,
so the script reports `insufficient_warning_examples` and **does not fit a risk
classifier**. Do not replace the missing recall with 100%.

## Protocol and controls

1. Form exactly one-hour-ahead labels from six past hourly DO values, reusing the
   original 65/15/20 chronological split and train/validation purge.
2. Train two **predeclared** classifiers on the original training split only:
   balanced logistic regression with standard scaling, and class-balanced random
   forest (100 trees, max depth 8, minimum leaf 8, fixed random seed).
3. Split the original 650 validation windows chronologically into **324
   calibration** windows and **325 later assessment** windows, purging one
   calibration window whose label touches the assessment boundary.
4. Each candidate chooses a cutoff using only its calibration scores, with a
   **maximum 10% calibration warning quota**. Pick a candidate by calibration
   F2 (recall-weighted), then fewer false positives on an exact tie. A 10% quota
   is an illustrative evaluation constraint, not a field alarm rate limit.
5. Freeze the classifier and cutoff; assess once on the **late validation** period
   against persistence and the existing RF regressor. Report per-timestamp
   confusion matrices, precision, recall, and 60-minute-warning event episodes.
   No test-set labels or predictions are used by this new experiment.
6. If fewer than ten positive training targets or five positive calibration targets
   exist, report **insufficient examples** instead of fitting a classifier.

**Important selection caveat:** DO < 6.0 was introduced as a *sensitivity scenario*
after looking at how often the old test set crossed that value. Even though this
script does not revisit the old test set, its scenario was informed by prior
analysis. Therefore **neither its selection results nor its late-validation results
should be called independent, unbiased confirmatory performance**. Changing
`--min`, `--max-alert-rate`, models, or feature engineering after inspecting the
assessment would also turn that period into further exploratory development data.
A genuinely new held-out site/period is still required.

## Observed Montería results: DO < 6.0 (exploratory)

Source CSV SHA-256:
`320c64d9d8b01e278c18b29e8cc4b1e812bf02aceab7691fab864a450640d268`.
Training contains **199 positive target-hours**, calibration **21**, and late
validation assessment **24**, among 2,819 / 324 / 325 windows respectively.
The selected candidate is **balanced random forest classifier**. Its validation
cutoff is an *uncalibrated model score*, not a trustworthy probability of risk.

| Later validation assessment | TP | FP | FN | TN | Precision | Recall |
|---|---:|---:|---:|---:|---:|---:|
| Persistence | 1 | 23 | 23 | 278 | 4.2% | 4.2% |
| Original RF value forecast (< 6.0) | 0 | 0 | 24 | 301 | Undefined | 0% |
| Selected risk classifier | **4** | **22** | **20** | **279** | **15.4%** | **16.7%** |

These 24 positive target-hours form **23 consecutive-hour episodes**. The selected
risk classifier detected at least one target within **4 of 23 episodes** and
identified **4 episode onsets**, while missing 19 episodes. Its 22 false-positive
target-hours occur in 19 runs, roughly **1.62 false-positive target-hours per 24
observed hours**. These quantities are descriptive for one dataset, not calibrated
false-alarm rates for an actual pond. Consecutive windows are correlated.

Relative to persistence, the selected risk classifier has more true warnings (4
versus 1), but it **still misses 20/24 abnormal target-hours**. This is not enough
for safety-critical early warning. If a classifier warned on every observation,
recall would be 100%, yet precision and alert usefulness would be terrible;
therefore the report includes false positives, alert fraction and event grouping,
not just recall or F2.

## Decision

- Keep operational Nitrá predictions `unavailable` for these research models.
- Do not attach the research classifier to backend alert/recommendation routes.
- Do not interpret `< 6.0` as an approved safe limit for shrimp farming: species,
  location, sensor calibration, and source measurement units are unresolved.
- Next require independently sourced **timestamped DO-low episodes**, verified
  units/timezone, field-calibrated thresholds, uncertainty/precision-recall analysis
  across new ponds or time periods, and an explicit false-alarm budget agreed with
  stakeholders before any predictive warning is considered for use.
