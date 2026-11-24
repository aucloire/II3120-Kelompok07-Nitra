# Nitrá — Cross-Pond Forecasting & DO Risk Diagnostics

**Status: research-only; external field validation is not achieved.** No code here is used by the API or the production prediction service. This investigation uses the Kaggle *Sensor Based Aquaponics Fish Pond Datasets* archive containing `IoTPond3.csv` and `IoTPond4.csv`. Both ponds are freshwater catfish/aquaponics settings, not validated shrimp-pond or Nitrá IoT data.

## Run

From the repository root, with the original downloaded ZIP at `ai/data/kaggle-aquaponics.zip`:

```powershell
python -m ai.forecasting.cross_pond_validation `
  --input ai/data/kaggle-aquaponics.zip `
  --min 4 `
  --output ai/artifacts/forecasting/cross-pond-do4.json

python -m unittest discover -s ai/forecasting/tests -v
```

The tool reads the two original CSVs, does not require the Montería `.joblib` files, and creates **only JSON**, not a deployable model. `--min 4` is an *exploratory numeric threshold on the raw Kaggle source scale*, **not an approved biological or Nitrá safety limit**. The DO header is literally `Dissolved Oxygen(g/ml)`; no validated unit conversion is applied.

## Data preparation and audit

- Each numeric parameter is filtered independently using engineering ranges already in `experiment.py` (DO 0–40, pH 0–14, temperature -5–60). These are **not** proof that a sensor reading is scientifically valid.
- Aggregate valid readings by median per **completed 5-minute interval**. A sample has six consecutive historical five-minute readings and a target exactly 60 minutes after its origin. No imputation of missing buckets.
- `IoTPond4.csv` contains 47 extra *date-only fish-growth rows* such as `9/10/2021` with **no sensor measurements**. These are counted and excluded, not interpreted as midnight. Rows with date-only timestamps **and nonempty sensor measurements** raise an error.
- Dates retain their source-local `CET`/`CEST` spelling without a verified absolute UTC conversion; timestamps are not suitable for live backend ingestion.
- Detect exact-value flatline runs lasting at least **36 successive five-minute buckets (3 hours)**. This is an audit *flag*, not an automatic diagnosis or a post-hoc exclusion from the evaluated data.
- Check for exact matching `(DO, PH, temperature)` triples across the two ponds at overlapping five-minute timestamps. Zero exact matches does not establish complete statistical independence.

| Raw audit (uploaded ZIP) | IoTPond3 | IoTPond4 |
|---|---:|---:|
| CSV rows | 169,185 | 89,844 |
| Date-only growth rows excluded | 0 | 47 |
| DO five-minute buckets | 17,013 | 12,799 |
| Usable DO windows | 15,621 | 9,533 |
| Invalid/non-finite DO raw readings | 18 | 224 |
| DO buckets in exact flatline runs >= 3 hours | 25.1% | 0.0% |
| Longest exact-value DO run | 815 buckets (~67.9 hours) | 3 buckets (15 minutes) |

A particularly significant diagnostic: **8,509/17,013 (50.0%)** of Pond3 DO buckets have exactly the numeric value **5.08**. The longest 5.08 plateau runs ~67.9 hours. This may indicate sensor flatlining, clamping, or stale readings; the data alone cannot distinguish these causes. **Do not interpret low persistence MAE on the affected series as proven generalization.** Pond4 pH also has an exact flatline run of 81 five-minute buckets (~6.75 hours).

Across 12,564 overlapping timestamps where all three parameters are present, **0 exact full-parameter triples** matched across Pond3 and Pond4. The two files therefore do not exhibit the kind of complete copied rows previously detected between other ponds; nonetheless, simultaneous shared environmental conditions and sensor biases are possible.

## Fixed transfer protocol

For each direction (`IoTPond3 -> IoTPond4`, and the reverse), and each parameter separately:

1. Build 60-minute-ahead windows. Apply the existing **65% training / 15% validation / 20% test** chronological split with time-boundary purging independently to each pond.
2. Train one fixed Random Forest regressor **only on the source pond's training split**, and keep persistence as the comparator. Decide which has lower MAE **only on the source pond's validation split** (ties go to persistence).
3. Score both regressors on the **target pond's held-out test split**, without refitting, selecting, calibrating, or adjusting to target test data. Additionally show source within-pond test scores as a diagnostic. Test results do not determine the selected model.
4. For DO, define `actualLow = target DO < 4` on the **unverified source scale**. Train a class-balanced Random Forest classifier **only** on source-train examples if both classes have at least 10 training examples and source validation has at least 10 positive examples. Fix a risk-score cutoff using **at most 10% alerts on source validation**. Compare persistence, transferred DO regression, and the fixed risk classifier on target held-out test.
5. Include confusion counts, precision/recall, five-minute target-level F2, consecutive-low-value episode recall, and false-positive runs. Empty denominators are `null`.

No hyperparameter search or target-label adaptation is performed. **This is cross-pond transfer diagnostics, not a pristine blind result:** the project has already inspected portions of the Kaggle test distributions and tried related models; these results cannot establish fresh, independent field accuracy.

## Reproduced results

### Cross-pond test MAE (lower is better; source numeric scale)

| Direction | Parameter | Persistence | Random Forest | Model selected on source validation |
|---|---|---:|---:|---|
| 3 -> 4 | DO | **1.8573** | 2.3883 | Persistence |
| 3 -> 4 | pH | **0.0154** | 0.1260 | Persistence |
| 3 -> 4 | Temperature | 0.0792 | **0.0619** | Persistence (source validation) |
| 4 -> 3 | DO | **0.1465** | 0.7668 | Persistence |
| 4 -> 3 | pH | **0.0707** | 0.6836 | Persistence |
| 4 -> 3 | Temperature | **0.0679** | 0.2566 | Random Forest (source validation) |

The apparent Random Forest improvement in temperature for **3 -> 4** does not justify switching models: the source validation selected persistence. In **4 -> 3**, validation selected Random Forest but the target test favoured persistence. Model selection must never be revised by inspecting target-test errors. We must not retroactively choose models by peeking at target test.

### DO < 4 source-scale warning scenario

| Direction | Method | Actual low targets | TP | FP | FN | Recall |
|---|---|---:|---:|---:|---:|---:|
| 3 -> 4 | Persistence | 1,462 / 1,907 | 1,122 | 289 | 340 | **76.7%** |
| 3 -> 4 | Regression RF | 1,462 / 1,907 | 658 | 175 | 804 | 45.0% |
| 3 -> 4 | Risk classifier | 1,462 / 1,907 | 774 | 204 | 688 | 52.9% |
| 4 -> 3 | Persistence | 109 / 3,125 | 6 | 87 | 103 | **5.5%** |
| 4 -> 3 | Regression RF | 109 / 3,125 | 0 | 7 | 109 | 0.0% |
| 4 -> 3 | Risk classifier | 109 / 3,125 | 0 | 0 | 109 | 0.0% |

Pond4 test has **76.7%** samples below the numeric threshold, whereas Pond3 test has **3.5%**. This dramatic prevalence shift, plus Pond3's exact-value plateau, undermines any attempt to quote a single warning accuracy number. Warning recall is computed on **five-minute target samples**; the forecast horizon remains 60 minutes. This is *not a measured first-onset lead time*.

## Decision

- **Do not deploy** the transported models for Nitrá predictions or early warnings; leave prediction unavailable for unverified sources. Salinity still has no suitable model.
- Prioritize a **data-quality/readiness gate**: verified DO units and time zone, spike and flatline diagnostics, calibration provenance, source-domain identification, missing-gap rules, and a truly independent sensor/pond evaluation.
- Maintain actual alerts based on **verified measured data** independently of these exploratory predictions.
- If modeling is extended, pre-register a scenario threshold and evaluation protocol **before** acquiring a new held-out dataset. Do not select the winner using already examined target data.
