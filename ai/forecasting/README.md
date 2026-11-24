# Nitrá — Offline AI Forecasting Experiments

Separate, **research-only** 60-minute forecasting experiments for DO, pH, and temperature. Salinity remains `unavailable` because neither dataset measures it. This code does not change the FastAPI backend or claim deployment readiness.

## Install

Run from the repository root using Python 3.12:

```powershell
python -m pip install -r ai/forecasting/requirements.txt
python -m unittest discover -s ai/forecasting/tests -v
```

## Source files

Keep large raw datasets and generated results outside Git (`ai/data/` and `ai/artifacts/` are ignored):

- `ai/data/monteria_hourly.csv`: CSV normalization of `Monteria_Aquaculture_Data.xlsx`, sheet `Hourly Data`, columns `timestamp,DO,PH,TEMPERATURE,TURBIDITY`. Create it with the command below or download the normalized copy. The original workbook contains 4,345 hourly observations. **Its timestamp lacks a verified UTC offset**, so the timestamp remains source-local. The converter reconstructs exact hours using the Excel `Date` and `Hour` columns, rather than floating-point `DateTime` serials.
- `ai/data/kaggle-aquaponics.zip`: untouched Kaggle aquaponics archive, with `IoTPond3.csv` inside. Record the original Kaggle URL, license and download date separately. Source timestamp suffix `CET` is preserved as local wall-clock for relative forecasting; no absolute UTC assertion is made.

The two datasets have different aquaculture conditions. **Never combine the rows** into one time series.

## Run

First normalize the original Excel file without changing any measured values:

```powershell
python -m ai.forecasting.normalize_monteria --input "ai/data/Monteria_Aquaculture_Data.xlsx" --output ai/data/monteria_hourly.csv
```

Then evaluate both datasets:

```powershell
python -m ai.forecasting.experiment --dataset monteria --input ai/data/monteria_hourly.csv --output ai/artifacts/forecasting/monteria.json
python -m ai.forecasting.experiment --dataset kaggle --input ai/data/kaggle-aquaponics.zip --pond-file IoTPond3.csv --output ai/artifacts/forecasting/kaggle_pond3.json
```

To additionally save exploratory model objects, add `--save-models`. Do not load `.joblib` files from untrusted sources.

## Method

- **Montería:** use original 60-minute observations; DO, pH and temperature filtered independently using Nitrá's engineering plausibility bounds.
- **Kaggle:** aggregate readings as the median within each *completed* five-minute interval; exclude non-finite/out-of-plausibility values **for the affected parameter only**. Input uses 6 consecutive historical measurements; target is exactly 12 buckets (60 minutes) ahead. No imputation across gaps.
- Six historical values, delta, historical mean/std, and hour sin/cos form each target-specific feature vector. No target variable from future observations enters the features.
- Chronological train 65%, validation 15%, test 20%. Purge boundary samples where a training target would overlap the next period's earliest feature time. Test data is not shuffled or used to tune parameters.
- Compare **persistence** (last observed value) against Random Forest (80 estimators, depth 12, min leaf 3, random seed 42). MAE and RMSE are reported for each target on the same test timestamps.

## Critical limitations

1. Kaggle `Dissolved Oxygen(g/ml)` header is inconsistent with typical DO sensor units. **DO is reported in raw source units**, not certified mg/L. Never ingest Kaggle DO values as physical `mg/L` or deploy the DO model until units are verified with the authors/publication.
2. Plausibility bounds (`DO 0–40`, `PH 0–14`, `TEMPERATURE -5–60`) only exclude clearly invalid technical values; they **do not confirm physical sensor accuracy**. Instrument calibration and implausible-but-in-range spikes require further analysis.
3. The time zone for Montería is unknown; the Kaggle source prints `CET` during dates that may require `CEST`. Relative 60-minute labels are valid within consistent source-local time, but absolute integration timestamps are not validated.
4. The numeric time-series may contain distribution drift, nonrepresentative experimental setups, or statistical dependence within sessions. Do not claim external generalization from one time-based test.
5. Train/test metrics **do not prove** real-time system quality; final inference service integration, artifact provenance, source-readiness checks, held-out-site evaluation and unit handling remain future work.

No experimental model is automatically deployed to `record_prediction()`. Only after source units, model validation and inference contracts are settled should the backend integration be implemented.

## Model validation and offline research inference

Run this only **after** creating `ai/data/monteria_hourly.csv` and completing the baseline experiment. It exports model files for **offline investigation only**; nothing is enabled in FastAPI or posted to the Nitrá prediction database.

```powershell
python -m ai.forecasting.export_research `
  --input ai/data/monteria_hourly.csv `
  --output-dir ai/artifacts/forecasting/research-models
```

This creates `manifest.json` and, for each parameter whose **validation MAE** beats persistence, a versioned `.joblib` file. The manifest includes source CSV SHA-256, artifact SHA-256, model/version, feature schema, train/validation/test sample counts, MAE/RMSE, and diagnostics over three chronological test segments. The models are trained on the **training split only**; the test split is **not** used for model selection. No retraining on validation or test data occurs at this stage.

Replay a forecast at an actual historical timestamp contained in the dataset:

```powershell
python -m ai.forecasting.inference `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO `
  --as-of 2024-05-24T20:00:00
```

The replay validates six consecutive hourly readings, plausible values, timestamp order and freshness **relative to the supplied historical `--as-of` time**, shared feature ordering, checksum and model/schema/version compatibility. It returns `researchOnly: true` and `deploymentEligible: false`. `asOfSourceLocal` and `targetAtSourceLocal` are **source-local clock labels, not absolute UTC timestamps**. Never copy these timestamps or predicted values into the live API as if they were operational predictions.

Check the AI tests independently of the backend tests:

```powershell
python -m unittest discover -s ai/forecasting/tests -v
```

**Requirements before backend integration:** confirm source parameter units and timezone, establish behavior on a genuinely independent pond/device, validate hardware-source preprocessing and feature compatibility, define fresh-data/readiness thresholds and provenance, and implement a separate authorized inference job that uses `record_prediction()` with verified UTC timestamps and valid source reading IDs. In particular, the current model is trained on **hourly** readings from Montería and cannot simply consume a five-minute simulator stream. Salinity remains unavailable. Do not load externally provided `.joblib` files: `joblib` uses pickle and can execute arbitrary code. The manifest hash detects accidental artifact changes; it is **not** a cryptographic signature or trust guarantee.

See [`VALIDATION.md`](VALIDATION.md) for the reproduced experiment results and limitations.

## Prediction-to-warning evaluation

A low regression MAE does **not** guarantee detection of abnormal readings. Run `python -m ai.forecasting.evaluate_warnings --help` to evaluate the untouched test split against **explicit scenario thresholds** and compare Random Forest with persistence using precision, recall, confusion counts and coverage. Read [`ALERT_VALIDATION.md`](ALERT_VALIDATION.md) for reproducible commands and observed results; thresholds are illustrative, source units remain unverified, and no predictive alerts are enabled in FastAPI.

## Exploratory DO risk model (early warning research)

After exporting the trusted Montería research models, run the **validation-only**
DO risk investigation. It does **not** evaluate a new classifier on the old test set
or export an operational warning model:

```powershell
python -m ai.forecasting.early_warning_research `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --min 6 `
  --output ai/artifacts/forecasting/risk-do6.json `
  --details-csv ai/artifacts/forecasting/risk-do6-assessment.csv
```

Read [`EARLY_WARNING_RESEARCH.md`](EARLY_WARNING_RESEARCH.md) for the selection
protocol, event-based evaluation, observed limitations, and why DO < 6 is a
**post-hoc source-scale sensitivity scenario**, not an approved safety threshold.

## Independent pond transfer and sensor-quality diagnostics

To audit Kaggle `IoTPond3` and `IoTPond4`, and test strictly separated
cross-pond regression / numeric DO-risk transfer, run:

```powershell
python -m ai.forecasting.cross_pond_validation `
  --input ai/data/kaggle-aquaponics.zip `
  --min 4 `
  --output ai/artifacts/forecasting/cross-pond-do4.json
```

This command never exports a deployable model. It excludes fish-growth-only
records with date-only timestamps and audits suspected sensor flatlining. See
[`CROSS_POND_VALIDATION.md`](CROSS_POND_VALIDATION.md) for results and the fixed
source-only selection protocol. The DO threshold and physical units **remain
unverified**. Neither the Kaggle results nor the Montería research models may
be used as a live Nitrá predictive warning service.

## AI data quality and readiness preflight

Use the offline `python -m ai.forecasting.data_quality` command to review the input
window's freshness, exact cadence, context coverage, probable flatline/spikes,
engineering value range, and source provenance. It produces a JSON decision of
`ready`, `degraded`, or `unavailable`, but **never marks a research model deployable**.
The existing offline inference CLI is not automatically altered by this preflight;
future authorized inference should explicitly require a successful gate **and**
independent model/unit/timezone verification before calling the backend.

See [`DATA_QUALITY.md`](DATA_QUALITY.md) for sample commands, machine-readable
reason codes, restrictions of median-aggregated Kaggle data, and next integration steps.
