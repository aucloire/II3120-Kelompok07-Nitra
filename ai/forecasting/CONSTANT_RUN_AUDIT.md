# Research-only timestamp-aligned constant-reading audit

`ai.forecasting.constant_run_audit` reloads the exact datasets used by a
previous `forecast_coverage` report, verifies the source and target CSV
SHA-256 hashes and measurement summaries, then examines uninterrupted runs
of **exactly equal accepted, aggregated 5-minute or hourly values**. It does
not train, select, evaluate or deploy a forecasting model, and never deletes,
interpolates or otherwise changes observations.

## What it measures

For each pond and each independent parameter (DO, PH, TEMPERATURE, SALINITY):

- `longConstantRuns`: maximal uninterrupted runs meeting a descriptive
  180-minute **sample-coverage** threshold (configurable for sensitivity
  analysis). Missing cadence buckets always break runs; equal readings on
  either side of a gap do not form one run.
- `longRunBucketFractionOfObserved`: fraction of observed, aligned buckets
  belonging to qualifying runs; this is **not** a sensor-fault percentage.
- `pastOnlyFlaggedOriginFractionOfObserved`: fraction of observed origins at
  which a qualifying run has **already elapsed**. At an earlier origin, later
  repeated readings do not change the flag. The denominator is all observed
  buckets, not only model-ready windows or target heldout windows.
- `topRuns`: longest qualifying intervals (10 by default), with source-local
  start/end labels, sample coverage, and elapsed first-to-last minutes.
  Both durations are exposed because a run of 36 five-minute buckets spans
  175 elapsed minutes but represents 180 minutes of sample coverage.
- `otherParametersAtSameTimestamps`: for each long run, exact-time observed
  bucket count, coverage, distinct readings, and count of changed adjacent
  pairs for other parameters. A `varied_during_interval` observation shows
  co-observed values changed; it **does not establish** which instrument or
  logger, if any, was responsible for the constant run.

The report includes each parameter even when missing. In Kaggle Ponds 3 and 4,
salinity remains `missing_observations`; TDS is **not** substituted.

Exact repeats can result from device precision, digital rounding, true stable
conditions, aggregation, or logging errors. A long DO constant run merits a
closer inspection but is **not a confirmed failed sensor**. Timestamps are
unverified source-local labels, not verified UTC instants. The Kaggle DO
column header says `Dissolved Oxygen(g/ml)`; numeric readings are not
calibrated or verified mg/L values. No result makes the system deployable.

## Use in PowerShell

First generate `coverage-pond3-to-pond4.json` with
`ai.forecasting.forecast_coverage` as in `FORECAST_COVERAGE.md`.

```powershell
$repo = (Get-Location).Path

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace `
  nitra-ai-research:local `
  python -m ai.forecasting.constant_run_audit `
    --dataset kaggle `
    --input ai/data/kaggle-aquaponics.zip `
    --coverage ai/artifacts/forecasting/coverage-pond3-to-pond4.json `
    --output ai/artifacts/forecasting/constant-runs-pond3-to-pond4.json

if ($LASTEXITCODE -ne 0) { throw "Constant-run audit failed" }
```

Inspect Pond 3's longest DO run and co-observed pH and temperature:

```powershell
$audit = Get-Content `
  "ai/artifacts/forecasting/constant-runs-pond3-to-pond4.json" `
  -Raw | ConvertFrom-Json

$audit.results.source.DO | Select-Object `
  longConstantRuns, longRunBucketFractionOfObserved, `
  pastOnlyFlaggedOriginFractionOfObserved

$audit.results.source.DO.topRuns | Select-Object -First 3 | ConvertTo-Json -Depth 8
```

Run the same command with `--coverage coverage-pond4-to-pond3.json` and a
matching second output file if desired. The audit will then name Pond 3 as
`target` rather than `source`; it uses recorded identities rather than guessing
which pond is which. Hourly datasets are supported with `--dataset hourly`,
`--source <source.csv>`, and `--target <target.csv>`.

**Interpretation constraint:** Historical data from these two ponds has already
been inspected during model development. This audit is for data provenance and
quality investigation, not for tuning thresholds to improve target MAE,
re-selecting forecast candidates, or claiming independent validation. For
forecast error stratification, use the separate diagnostics that score only
existing heldout predictions; this module deliberately does not recreate or
change those predictions.
