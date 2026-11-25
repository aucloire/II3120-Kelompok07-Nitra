# Direct multi-horizon cross-pond forecasting (research only)

**Scope:** DO, PH, TEMPERATURE and SALINITY, evaluated separately at **1, 3, 6, 12 and 24 hours**. This module does not create a live prediction, control aerators, modify database records, or approve a model for deployment.

## Candidate comparisons

Each source-pond parameter/horizon has its own strictly chronological 65%/15%/20% split. Training targets must precede the next split's oldest feature timestamp, including the 24-hour lookback. Every candidate uses the **same exact observations**, without interpolation or future covariates.

- **Persistence:** forecast the last observed value.
- **Seasonal naïve:** use the measurement at `origin + horizon - 24h`, always at or before the origin (at 24h, equivalent to persistence).
- **Ridge:** scaled 24-hour lag/rolling/time features.
- **Histogram gradient boosting:** fixed hyperparameters, fitted only to source training data.
- **Random Forest:** fixed hyperparameters, fitted only to source training data.

Features include target lags at 0/1/3/6/12/24h, past-hour mean and standard deviation, cyclical hour of day, 24-hour seasonal reference, and 0/1/6/24h lags of available DO/PH/temperature auxiliaries. Salinity is never required as an auxiliary for the other targets; it is an independently evaluated target only when measured in **both** sources. If optional core-parameter history is too sparse, the evaluator uses target-only features for that parameter/horizon and records `auxiliaryFallbackReason`; it does not interpolate missing values. Feature timestamps never exceed the prediction origin, and the label must exist at the *exact* target time.

The winner must improve validation MAE by at least 5% versus persistence (perfect persistence always wins). Ties prefer the simpler candidate. Only source validation decides; target-pond heldout metrics are **post-hoc scores**, not used to reselect a model. Scores are MAE and RMSE on the *source's original scale*, not verified physical units. No cross-horizon score is a direct claim of the same operational reliability.

**No `joblib` or operational artifacts are exported.** Each JSON entry is `evaluated_not_deployed` or explicitly `unavailable` with a reason. Results are historical research only, using source-local timestamps with unverified time zones and potential sensor issues. The heldout ponds have already been studied, so the transfer is not pristine field validation.

## PowerShell — reuse the AI research image

From the repository root:

```powershell
$repo = (Get-Location).Path

docker build -f ai/Dockerfile.research -t nitra-ai-research:local .

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace `
  nitra-ai-research:local `
  python -m unittest discover -s ai/forecasting/tests -q

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace `
  nitra-ai-research:local `
  python -m ai.forecasting.multi_horizon `
    --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
    --source-member IoTPond3.csv --target-member IoTPond4.csv `
    --horizons 1,3,6,12,24 `
    --output ai/artifacts/forecasting/multi-horizon-pond3-to-pond4.json
```

Reverse the `--source-member` and `--target-member` arguments to evaluate the opposite direction without using its results to refit the first direction.

For **separate hourly CSVs** with columns `timestamp,DO,PH,TEMPERATURE` and optional `SALINITY`, use:

```powershell
docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace `
  nitra-ai-research:local `
  python -m ai.forecasting.multi_horizon `
    --dataset hourly --source ai/data/pondA.csv --target ai/data/pondB.csv `
    --horizons 1,3,6,12,24 `
    --output ai/artifacts/forecasting/multi-horizon-hourly.json
```

The report is nested by parameter and horizon in minutes: `results.DO."360"` is the DO +6-hour evaluation.

```powershell
$report = Get-Content 'ai/artifacts/forecasting/multi-horizon-pond3-to-pond4.json' -Raw | ConvertFrom-Json
$report.results.DO.'360' | ConvertTo-Json -Depth 10
```

For a quick smoke check, add `--horizons 1`; results for other horizons remain unevaluated rather than being imputed. Inspect availability and exact sample counts before interpreting any metric. A failed or unavailable horizon does not block the others.
