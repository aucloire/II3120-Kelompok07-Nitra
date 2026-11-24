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
