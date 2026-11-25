# Research dataset quality and multi-horizon forecast coverage

`ai.forecasting.forecast_coverage` is an **offline, read-only audit** of the exact
source and target histories used by `ai.forecasting.multi_horizon`. It does not
fit a model, alter source-only model selection, export model artifacts, approve
forecasts, or modify the Nitra backend.

## Why two coverage measures?

The audit separates **past-only feature readiness** from **retrospective
scorability** for every DO, PH, TEMPERATURE, SALINITY × 1/3/6/12/24-hour pair:

- `observedOrigins`: accepted, cadence-aligned readings where one could try
  issuing a forecast; not the total possible clock ticks in the dataset.
- `pastOnlyFeatureReadyOrigins`: origins with **all required observed past
  values** for the experiment's actual feature set (including the chosen
  auxiliary readings), without depending on future labels.
- `retrospectivelyScorableOrigins`: past-ready origins where the measured
  outcome also exists at exactly `origin + horizon`. This matches the
  experiment's `usableSourceWindows` / `usableTargetWindows` when present.
- `futureLabelAvailableOrigins`: origins with an observed future label,
  regardless of history completeness.
- `excludedMissingTargetHistory`, `excludedMissingAuxiliaryHistory`, and
  `excludedMissingFutureLabel`: **mutually exclusive** counts whose sum plus
  retrospective scorability equals `observedOrigins`. Classification is by
  checking target history, then optional auxiliary history, then future label.

Each percentage states its denominator: e.g.
`pastOnlyFeatureCoveragePctOfObservedOrigins` and
`historicalLabelCoveragePctOfFeatureReadyOrigins` describe **different
questions**. A missing future label near the end of the recorded period is
normal for offline evaluation; it is **not** evidence that a live sensor is
broken. Similarly, past-only feature availability is **not** approval to issue
an operational forecast. These audits do not estimate live uptime.

The 24-hour context and seasonal references follow the **same exact lags** as
`horizon_features.build_horizon_windows`; no interpolation, padding, or
forward-filling occurs. The audit respects each experiment's recorded
`auxiliaryParameters`, including target-only fallback if sparsity made
auxiliary features unusable. It rejects a report if recounting does not match
recorded window counts, or if the loaded dataset/member hashes or identities
are different. Both Kaggle 5-minute buckets and hourly CSVs are supported.

## Measurement integrity and provenance

`measurements.source` and `measurements.target` report, independently for each
parameter, the number of accepted buckets, count of unobserved cadence buckets
*inside the observed time span*, largest timestamp gap, adjacent equal-value
pairs, and longest uninterrupted exact-value run. Counts are based on
**already parsed and aggregated** observations, not on raw packets. Unverified
source-local timestamps and daylight-saving conventions can affect apparent
gaps; repeated values may reflect quantization or stable conditions rather
than stuck probes. The loader's raw-row and invalid/missing counters are
preserved separately under `provenance.source.loaderAudit` and
`provenance.target.loaderAudit`.

Physical units, timezone-to-UTC mapping, calibration, and pond independence are
**not verified by this program**. In particular, the Kaggle DO field's `g/ml`
header cannot be treated as calibrated mg/L. Missing Kaggle salinity remains
`missing_observations`/`unavailable`; TDS is not substituted for salinity.

## Run in Windows PowerShell with your research Docker image

From the repository root, after generating the two `walk-forward-*.json`
experiments:

```powershell
$repo = (Get-Location).Path

foreach ($direction in @('pond3-to-pond4', 'pond4-to-pond3')) {
    docker run --rm `
      --mount "type=bind,source=$repo,target=/workspace" `
      -w /workspace nitra-ai-research:local `
      python -m ai.forecasting.forecast_coverage `
        --dataset kaggle `
        --input ai/data/kaggle-aquaponics.zip `
        --experiment "ai/artifacts/forecasting/walk-forward-$direction.json" `
        --output "ai/artifacts/forecasting/coverage-$direction.json"

    if ($LASTEXITCODE -ne 0) { throw "Coverage audit failed: $direction" }
}
```

No retraining or new input observations are required. `--experiment` supplies
recorded dataset identities, exact SHA-256 checksums, the feature list, and
horizons; the CLI reloads the matching raw data to verify these claims. The
output is separate from the original experiment and never overwrites it.

An example for the separate hourly-source CSV workflow:

```powershell
docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m ai.forecasting.forecast_coverage `
    --dataset hourly `
    --source ai/data/pondA.csv --target ai/data/pondB.csv `
    --experiment ai/artifacts/forecasting/walk-forward-hourly.json `
    --output ai/artifacts/forecasting/coverage-hourly.json
```

Inspect the nested values:

```powershell
$audit = Get-Content `
  'ai/artifacts/forecasting/coverage-pond3-to-pond4.json' `
  -Raw | ConvertFrom-Json

$audit.measurements.target.DO | ConvertTo-Json -Depth 8
$audit.coverage.TEMPERATURE.'180'.target | ConvertTo-Json -Depth 8
$audit.coverage.SALINITY.'1440' | ConvertTo-Json -Depth 8
$audit.provenance.source.loaderAudit | ConvertTo-Json -Depth 8
```

Use these results to decide what independently sourced, calibrated history
Nitra needs next. **Do not** use these already-inspected holdouts to tune
model-selection criteria or claim independent field validation. Never infer
safe aerator decisions, calibrated DO units, or production forecast readiness
from offline coverage.
