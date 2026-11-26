# Historical forecasting research

This guide reproduces Nitrá's offline forecasting experiments and measurement-quality investigations. It is separate from the [synthetic application demonstration](../demo/README.md). Read [Results and interpretation](RESULTS.md) for the numerical findings and limits. Historical artifacts are research-only, not compatible operational models. No command here publishes a backend prediction, activates a warning or controls an aerator.

## Contents

- [Datasets and environment](#datasets-and-environment)
- [Single-dataset baselines and risk evaluation](#single-dataset-baselines-and-risk-evaluation)
- [Cross-pond and multivariate transfer](#cross-pond-and-multivariate-transfer)
- [DO model and preprocessing comparisons](#do-model-and-preprocessing-comparisons)
- [Multi-horizon and walk-forward selection](#multi-horizon-and-walk-forward-selection)
- [Coverage, constant runs and measurement evidence](#coverage-constant-runs-and-measurement-evidence)
- [Constant-reading training sensitivity](#constant-reading-training-sensitivity)
- [Shadow compatibility and historical replay](#shadow-compatibility-and-historical-replay)

## Datasets and environment

Use [source-manifest.csv](../data/source-manifest.csv) for source identity and [dataset sourcing](../../docs/data-sourcing.md) for eligibility checks. Obtain the original files from their listed publishers, verify permissions and record license and download date only when known. Do not commit them. Use the following filenames:

| Dataset | Local file | Sampling and limitations |
|---|---|---|
| [Montería Hourly Aquaculture](https://data.mendeley.com/datasets/dgdr2kfbyt/) | `ai/data/Monteria_Aquaculture_Data.xlsx` | Sheet `Hourly Data`, 4,345 observations at hourly cadence. Time remains source-local without verified UTC offset. No measured salinity in the workbook. |
| [Kaggle Sensor-Based Aquaponics](https://www.kaggle.com/datasets/ogbuokiriblessing/sensor-based-aquaponics-fish-pond-datasets) | `ai/data/kaggle-aquaponics.zip` | ZIP members `IoTPond3.csv` and `IoTPond4.csv`. Complete five-minute median buckets. The DO header `Dissolved Oxygen(g/ml)` is not verified mg/L. CET/CEST labels do not establish verified UTC conversion. |

Missing salinity stays unavailable. TDS is not salinity. Do not substitute a generated series or inferred measurement. Separate hourly CSV files may have `timestamp,DO,PH,TEMPERATURE` and optionally measured `SALINITY`, using the normalized source-local hourly convention. Use distinct, independently identified ponds for transfer. Verify units, clocks, calibration and permissions independently before drawing physical conclusions.

All commands are from the repository root in PowerShell. Build the image and define a reusable wrapper in the current terminal. This keeps dependencies and flags consistent without repeating long Docker commands. The wrapper forwards all module arguments and stops on nonzero exit.

```powershell
docker build -f ai/Dockerfile.research -t nitra-ai-research:local .
if ($LASTEXITCODE -ne 0) { throw 'AI image build failed' }
$repo = (Get-Location).Path
$directions = @(
    @{ Source = 'IoTPond3.csv'; Target = 'IoTPond4.csv'; Label = 'pond3-to-pond4' },
    @{ Source = 'IoTPond4.csv'; Target = 'IoTPond3.csv'; Label = 'pond4-to-pond3' }
)
function Invoke-Research {
    docker run --rm --mount "type=bind,source=$repo,target=/workspace" `
      -w /workspace nitra-ai-research:local python -m @args
    if ($LASTEXITCODE -ne 0) { throw 'Research command failed' }
}
Invoke-Research unittest discover -s ai/forecasting/tests -v
```

Alternatively, activate the Python 3.12 environment in the [AI overview](../README.md), install `ai/requirements.txt`, and replace `Invoke-Research` with `python -m` in the commands below. The separate `requirements.txt` in this directory documents experiment-specific dependencies. Use `--help` on any module for its accepted arguments. Outputs belong under `ai/artifacts/forecasting/`. Retain input files and reports for their dependent audits and use distinct output paths to preserve existing evidence.

## Single-dataset baselines and risk evaluation

The baseline uses six consecutive causal observations, lag and historical-change features, mean and standard deviation, and cyclical time-of-day features. The measured target is exactly 60 minutes after the origin. Montería uses hourly observations. Kaggle uses median aggregation of completed five-minute buckets. For Pond 4, 47 rows with dates but no times or sensor readings are excluded rather than assigned invented timestamps. Engineering ranges (DO 0–40, PH 0–14, temperature −5–60) are screening rules, not verified calibration or biological limits.

Use chronological 65/15/20 train/validation/test splits with boundary purging. Select by validation MAE versus persistence. The original Random Forest uses 80 trees, maximum depth 12, minimum leaf 3 and seed 42. Compare models on the same eligible windows. A missing target or insufficient history makes that parameter unavailable. Never interpolate a gap or use future data in features.

```powershell
Invoke-Research ai.forecasting.normalize_monteria `
  --input ai/data/Monteria_Aquaculture_Data.xlsx `
  --output ai/data/monteria_hourly.csv
Invoke-Research ai.forecasting.experiment --dataset monteria `
  --input ai/data/monteria_hourly.csv `
  --output ai/artifacts/forecasting/monteria.json
Invoke-Research ai.forecasting.experiment --dataset kaggle `
  --input ai/data/kaggle-aquaponics.zip --pond-file IoTPond3.csv `
  --output ai/artifacts/forecasting/kaggle_pond3.json

Invoke-Research ai.forecasting.export_research `
  --input ai/data/monteria_hourly.csv `
  --output-dir ai/artifacts/forecasting/research-models
Invoke-Research ai.forecasting.inference `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --as-of 2024-05-24T20:00:00
```

The exported `manifest.json` records model versions and checksums. Replay is historical only. Load only self-trained trusted local joblib artifacts. SHA-256 is an integrity check, not authentication or a guarantee of safe deserialization.

Evaluate risk on the original source scale. Threshold crossings use strict `< min` or `> max`. A regression improvement does not establish event detection. Precision and recall may be null if there are no positive cases. Early-warning classification compares balanced logistic regression and balanced Random Forest on early validation for calibration, with a maximum 10% warning budget, and assesses on late validation. The DO 6 scenario is post-hoc, not confirmatory.

```powershell
Invoke-Research ai.forecasting.evaluate_warnings `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --min 6 `
  --output ai/artifacts/forecasting/warnings-do6.json
Invoke-Research ai.forecasting.early_warning_research `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --min 6 --output ai/artifacts/forecasting/risk-do6.json
```

The independent input quality gate audits completeness of six readings, cadence, freshness, range, spikes, flatlines, context, units and time basis. `ready` means input checks pass, `degraded` means incomplete provenance or screening flags, and `unavailable` means necessary trustworthy inputs are missing or invalid. Readiness is not model eligibility. The historical inference CLI does not automatically call this preflight.

```powershell
Invoke-Research ai.forecasting.data_quality `
  --dataset monteria --input ai/data/monteria_hourly.csv `
  --parameter DO --as-of 2024-05-24T20:00:00 `
  --output ai/artifacts/forecasting/quality-monteria-do.json
Invoke-Research ai.forecasting.data_quality `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --pond-file IoTPond3.csv --parameter DO `
  --as-of 2021-07-28T17:00:00 `
  --output ai/artifacts/forecasting/quality-pond3-flatline.json
```

## Cross-pond and multivariate transfer

The initial cross-pond comparison fits only on source train and selects using source validation. The `transfer_validation` experiment evaluates all four parameters independently with chronological purging. A seeded RF is selected only if it beats persistence by at least 5% on source validation. A tie or zero-error persistence chooses persistence. Target train and validation are not used. Report source test and target holdout MAE/RMSE, not fitting or selection based on target labels. Identical source and target data and near-identical matched sensor vectors are rejected where independent timestamp comparisons are available.

The matched `multivariate_transfer` comparison adds three candidates on identical eligible windows: persistence, univariate RF (six target lags and existing derived features), and multivariate RF (same features plus six past readings of each other shared parameter). Missing required covariates exclude the window. No future values or interpolation. Shared salinity is optional and missing salinity stays unavailable. The fixed model must improve source-validation MAE by at least 5%, with ties preferring simpler candidates. Source test and target holdout are descriptive.

```powershell
Invoke-Research ai.forecasting.cross_pond_validation `
  --input ai/data/kaggle-aquaponics.zip --min 4 `
  --output ai/artifacts/forecasting/cross-pond-do4.json

foreach ($direction in $directions) {
    Invoke-Research ai.forecasting.transfer_validation `
      --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
      --source-member $direction.Source --target-member $direction.Target `
      --output "ai/artifacts/forecasting/transfer-$($direction.Label).json"
    Invoke-Research ai.forecasting.multivariate_transfer `
      --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
      --source-member $direction.Source --target-member $direction.Target `
      --output "ai/artifacts/forecasting/multivariate-$($direction.Label).json"
}
```

For two independent normalized hourly sources, use the equivalent module with `--dataset hourly --source ai/data/pond_a_hourly.csv --target ai/data/pond_b_hourly.csv --output <new-report.json>`. Salinity can only be assessed if both files contain enough measured values.

### Transfer diagnostics and review

The multivariate JSON records `validation`, `sourceTest`, `targetHeldout`, `targetDiagnostics` and `shiftDiagnostics`. The diagnostics compare persistence and the source-selected model on the same target holdout: median, P90, P99 and maximum absolute error, MAE/RMSE in three chronological portions with source-local timestamps, and error strata for past-only uninterrupted three-hour exact-value runs. Missing intervals break runs.

The unusual observed 60-minute change cutoff is the P90 of absolute label-minus-latest differences on source training. The target holdout's future labels describe the magnitude of change and error share only. They never determine the cutoff or the forecast. Report source versus target label distributions, the fraction outside source-training P10/P90 and the error share of large-change windows. Zero source cutoff is unavailable and absent strata have null MAE. Large-change groups use future labels, so they are not real-time detection flags.

```powershell
Invoke-Research ai.forecasting.transfer_diagnostics `
  --input ai/artifacts/forecasting/multivariate-pond3-to-pond4.json
Invoke-Research ai.forecasting.transfer_diagnostics `
  --input ai/artifacts/forecasting/multivariate-pond4-to-pond3.json
Invoke-Research ai.forecasting.generalization_review `
  --forward ai/artifacts/forecasting/multivariate-pond3-to-pond4.json `
  --reverse ai/artifacts/forecasting/multivariate-pond4-to-pond3.json `
  --output ai/artifacts/forecasting/bidirectional-generalization.json
$review = Get-Content 'ai/artifacts/forecasting/bidirectional-generalization.json' -Raw | ConvertFrom-Json
$review.results | Format-List
```

The read-only review validates opposite source/target identities and SHA-256 hashes, the same 60-minute horizon and compatible selection settings. It keeps `sourceSelectedCandidate` unchanged. `relativeMaeImprovementPercentVsPersistence` is positive for improvement and null when persistence MAE is zero. `selectedUnderperformsPersistenceOnTarget` identifies regressions. `candidateEvidence` describes whether candidates improve both inspected holdouts, not a model-selection criterion. `distributionContext` is descriptive when shift diagnostics exist. Missing parameters/directions stay unavailable or `incomplete_bidirectional_evidence`. Do not rank raw errors across different target ponds or select candidates using inspected holdouts.

## DO model and preprocessing comparisons

`do_model_improvement` compares persistence, damped trend, Ridge and Random Forest at 60 minutes using matched six-reading DO, pH and temperature windows. Learned candidates use DO-only or auxiliary features. Select by chronologically purged source validation, requiring at least 5% MAE improvement over persistence. Target labels and test labels do not select models. Optional `--export-research-model` exports only a selected learned candidate with checksum and research manifest. It is not automatically compatible with the historical inference or shadow replay artifact and is not an operational predictor.

```powershell
Invoke-Research ai.forecasting.do_model_improvement `
  --dataset monteria --input ai/data/monteria_hourly.csv `
  --low-do-cutoff 4 --export-research-model `
  --output ai/artifacts/forecasting/do-improvement-monteria.json
foreach ($direction in $directions) {
    Invoke-Research ai.forecasting.do_model_improvement `
      --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
      --pond-file $direction.Source --target-pond-file $direction.Target `
      --low-do-cutoff 4 `
      --output "ai/artifacts/forecasting/do-improvement-$($direction.Label).json"
}
```

`do_preprocessing_ablation` compares completed five- or fifteen-minute bucket workflows for Kaggle, or the original hourly data for Montería. Use the same pond identities for each comparison. Do not rank absolute MAE across cadences or different ponds because target aggregation changes label semantics. Low-DO cutoffs are exploratory source-scale numbers.

```powershell
foreach ($direction in $directions) {
    foreach ($cadence in @(5, 15)) {
        Invoke-Research ai.forecasting.do_preprocessing_ablation `
          --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
          --pond-file $direction.Source --target-pond-file $direction.Target `
          --aggregate-minutes $cadence --low-do-cutoff 4 `
          --output "ai/artifacts/forecasting/do-ablation-$($direction.Label)-$cadence.json"
    }
}
Invoke-Research ai.forecasting.do_preprocessing_ablation `
  --dataset monteria --input ai/data/monteria_hourly.csv `
  --aggregate-minutes 60 --low-do-cutoff 4 `
  --output ai/artifacts/forecasting/do-ablation-monteria.json
```

## Multi-horizon and walk-forward selection

The direct multi-horizon experiment evaluates DO, PH, TEMPERATURE and SALINITY independently at 1, 3, 6, 12 and 24 hours. Compare persistence, seasonal naïve at `origin + horizon - 24h`, scaled Ridge, histogram gradient boosting and Random Forest with fixed hyperparameters. Features use target lags 0/1/3/6/12/24h, past-hour mean and standard deviation, cyclical hour, seasonal reference and available DO/pH/temperature auxiliaries at 0/1/6/24h. Salinity is never required as an auxiliary. If core auxiliary history is too sparse the evaluator records `auxiliaryFallbackReason` and uses target-only features. Labels must exist at the exact horizon. No interpolation or future features.

The single-split method uses chronological 65/15/20 with purging for the full 24-hour lookback. Source-validation MAE must improve by 5% and ties prefer simpler candidates. The preferred research comparison uses `--selection-method walk-forward`: three expanding, chronological source-only validation folds, purged so training labels precede the oldest validation features and all development windows precede the final source test. Selection requires at least 5% pooled validation MAE improvement, positive improvement in at least two of three folds and no fold regression over 5%. A zero-error persistence fold prevents promotion. Refit fixed-hyperparameter candidates on eligible source development history and score source test and target final 20% only. `sourceWalkForward` records fold scores and weights and `sourceValidation` records pooled out-of-fold scores. A missing horizon is explicitly unavailable.

```powershell
foreach ($direction in $directions) {
    Invoke-Research ai.forecasting.multi_horizon `
      --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
      --source-member $direction.Source --target-member $direction.Target `
      --horizons '1,3,6,12,24' --selection-method single-split `
      --output "ai/artifacts/forecasting/multi-horizon-$($direction.Label).json"
    Invoke-Research ai.forecasting.multi_horizon `
      --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
      --source-member $direction.Source --target-member $direction.Target `
      --horizons '1,3,6,12,24' --selection-method walk-forward `
      --output "ai/artifacts/forecasting/walk-forward-$($direction.Label).json"
}
Invoke-Research ai.forecasting.multi_horizon_review `
  --forward ai/artifacts/forecasting/multi-horizon-pond3-to-pond4.json `
  --reverse ai/artifacts/forecasting/multi-horizon-pond4-to-pond3.json `
  --output ai/artifacts/forecasting/multi-horizon-generalization-review.json
Invoke-Research ai.forecasting.multi_horizon_review `
  --forward ai/artifacts/forecasting/walk-forward-pond3-to-pond4.json `
  --reverse ai/artifacts/forecasting/walk-forward-pond4-to-pond3.json `
  --output ai/artifacts/forecasting/walk-forward-generalization-review.json
```

For an hourly pair:

```powershell
Invoke-Research ai.forecasting.multi_horizon `
  --dataset hourly --source ai/data/pondA.csv --target ai/data/pondB.csv `
  --horizons '1,3,6,12,24' --selection-method walk-forward `
  --output ai/artifacts/forecasting/walk-forward-hourly.json
```

A smoke run may use `--horizons 1` with a separate output. Unrequested horizons are not imputed. No operational models are exported. JSON is nested by parameter and horizon in minutes (`results.DO.'360'` is +6h). The bidirectional review validates identities, fingerprints, cadence, feature schema, horizons, selection method, folds, temporal separation, metrics and selected-candidate consistency. Compare only reports with the same selection method. Legacy reports without a method are `single_split`. The review flags target regressions including MAE at least twice persistence and reports post-hoc candidate evidence in both directions. Baseline-relative percentages are null for zero persistence error. It never refits or promotes a model based on target labels.

```powershell
$review = Get-Content 'ai/artifacts/forecasting/walk-forward-generalization-review.json' -Raw | ConvertFrom-Json
$review.summary | ConvertTo-Json -Depth 8
$review.results.TEMPERATURE.'60' | ConvertTo-Json -Depth 8
$review.results.DO.'720' | ConvertTo-Json -Depth 8
```

## Coverage, constant runs and measurement evidence

These audits are read-only and require matching archived source data and walk-forward experiment reports. They do not train models or change accepted observations. Run in dependency order: coverage, timestamp-aligned constant-run audit, then measurement evidence. Outputs retain exact dataset hashes and identities and reject inconsistent inputs.

### Forecast coverage

For each parameter/horizon, `forecast_coverage` separates past-only feature readiness from retrospective scorability. `observedOrigins` counts accepted cadence-aligned observations, not total clock ticks. `pastOnlyFeatureReadyOrigins` requires all observed feature lags without future labels. `retrospectivelyScorableOrigins` requires the exact future label as well and must match the saved experiment window count. `futureLabelAvailableOrigins` counts exact future labels regardless of past readiness. Missing target history, auxiliary history and future label are mutually exclusive exclusion counts in that checking order. Report denominators explicitly (`pastOnlyFeatureCoveragePctOfObservedOrigins`, `historicalLabelCoveragePctOfFeatureReadyOrigins`). Missing tail labels are normal in offline evaluation. This does not estimate real-time uptime or operational eligibility.

The audit respects recorded auxiliary choices and target-only fallback, 24-hour context, seasonal references and exact feature lags. It reports accepted bucket count, missing cadence buckets inside observed span, maximum gap, adjacent equal-value pairs and longest exact-value run per pond and parameter. Counts describe accepted aggregates, not raw packets. Loader counters remain separate under `provenance.source.loaderAudit` and `provenance.target.loaderAudit`. Unverified source clock conventions may affect apparent gaps.

```powershell
foreach ($direction in $directions) {
    Invoke-Research ai.forecasting.forecast_coverage `
      --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
      --experiment "ai/artifacts/forecasting/walk-forward-$($direction.Label).json" `
      --output "ai/artifacts/forecasting/coverage-$($direction.Label).json"
}
$audit = Get-Content 'ai/artifacts/forecasting/coverage-pond3-to-pond4.json' -Raw | ConvertFrom-Json
$audit.measurements.source.DO | ConvertTo-Json -Depth 8
$audit.coverage.TEMPERATURE.'180'.target | ConvertTo-Json -Depth 8
$audit.coverage.SALINITY.'1440' | ConvertTo-Json -Depth 8
$audit.provenance.source.loaderAudit | ConvertTo-Json -Depth 8
```

For hourly experiments use `--dataset hourly --source ai/data/pondA.csv --target ai/data/pondB.csv --experiment ai/artifacts/forecasting/walk-forward-hourly.json --output ai/artifacts/forecasting/coverage-hourly.json` instead of the corresponding Kaggle flags.

### Timestamp-aligned constant runs

`constant_run_audit` reloads the exact coverage sources and verifies hashes and measurement summaries. It reports uninterrupted maximal runs of exactly equal accepted values with a configurable 180-minute sample-coverage threshold. Gaps break runs. `longRunBucketFractionOfObserved` measures observed buckets in qualifying runs, not failed sensors. `pastOnlyFlaggedOriginFractionOfObserved` marks origins only once the run has already elapsed. `topRuns` lists up to ten by default with both elapsed and sample-coverage durations (36 five-minute buckets cover 180 sample minutes but span 175 elapsed minutes). `otherParametersAtSameTimestamps` records co-observed counts, coverage, distinct readings and changed adjacent pairs. Concurrent variation is not proof of which sensor or logger is responsible. Exact equality may reflect precision, stable conditions, aggregation or errors.

```powershell
Invoke-Research ai.forecasting.constant_run_audit `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --coverage ai/artifacts/forecasting/coverage-pond3-to-pond4.json `
  --output ai/artifacts/forecasting/constant-runs-pond3-to-pond4.json
$runs = Get-Content 'ai/artifacts/forecasting/constant-runs-pond3-to-pond4.json' -Raw | ConvertFrom-Json
$runs.results.source.DO | Select-Object longConstantRuns, longRunBucketFractionOfObserved, pastOnlyFlaggedOriginFractionOfObserved
$runs.results.source.DO.topRuns | Select-Object -First 3 | ConvertTo-Json -Depth 8
```

One forward audit contains both ponds. For a reverse view use the reverse coverage file and a distinct output. Hourly sources use the hourly coverage report and `--dataset hourly --source <source.csv> --target <target.csv>`.

### Measurement provenance

`measurement_provenance` preserves dataset identity and screening signals without changing data, quality acceptance, training or selection. Frozen `MeasurementEvidence` records have mutually exclusive `original_csv_field` (row number, original text, header, source-local label and dataset hash, not proof of numerical acceptance) and `accepted_aggregated_bucket` (finite accepted numeric value, completed source-local bucket, source column and hash). For aggregates original row number and field text are null because a median can represent multiple rows. The original CSV is the authoritative raw reference. Optional JSONL contains accepted aggregates, not original packets.

Both record kinds keep physical units, calibration, timestamp clock and sensor provenance unverified, with `operationalForecastEligible: false`. `declaredUnitTokenUnverified` transcribes a printed header such as `g/ml` or `C`, not unit validation or conversion. Hourly parameter headers without unit tokens have null tokens. `past_constant_run_at_least_threshold` only applies at origins where the run has already reached the threshold. `prior_cadence_bucket_missing` describes an observed-history gap, not a diagnosis. `qualityStatus` is `review_recommended` with a signal and `observed_unverified` otherwise. A missing parameter is unavailable with no evidence records. No reading is automatically trusted, discarded or labeled faulty.

```powershell
Invoke-Research ai.forecasting.measurement_provenance `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --coverage ai/artifacts/forecasting/coverage-pond3-to-pond4.json `
  --run-audit ai/artifacts/forecasting/constant-runs-pond3-to-pond4.json `
  --output ai/artifacts/forecasting/measurement-provenance.json
$evidence = Get-Content 'ai/artifacts/forecasting/measurement-provenance.json' -Raw | ConvertFrom-Json
$evidence.parameters.source.DO | ConvertTo-Json -Depth 8
$evidence.parameters.target.DO | ConvertTo-Json -Depth 8
$evidence.parameters.source.SALINITY | ConvertTo-Json -Depth 8
```

Append `--records-output ai/artifacts/forecasting/measurement-evidence.jsonl` to export every accepted aggregate. This can be large and must remain local. The command checks member hashes, loader metadata, threshold, run-audit parent coverage checksum and accepted reading consistency. For hourly CSVs supply matching hourly reports and source/target flags. Verified status requires independent calibration, units, source identity and UTC evidence. For application ingestion see [internal ingestion evidence](../../docs/internal-ingestion-evidence.md), which is distinct from offline aggregates.

## Constant-reading training sensitivity

Use the existing walk-forward experiment and matching timestamp-aligned audit to compare identical DO candidate architectures. Reconstruct the same source final-fit indices, source test and target holdout. Refit the three deterministic learned models on all final-fit source windows and require reproduction of saved MAE/RMSE before comparing a masked training arm. Persistence and seasonal naïve need no fitting. Flag source origins only when the 180-minute exact-value run has already elapsed. Remove only flagged source final-fit origins in the masked arm. Do not impute features, change future labels, filter validation/test/holdout windows or alter the selected candidate. Both arms score on identical complete source test and target holdout denominators. Report exclusions and target past-only constant strata. A gap or changed value resets the flag. No model or filtering rule is exported or deployed.

```powershell
foreach ($direction in $directions) {
    Invoke-Research ai.forecasting.do_quality_sensitivity `
      --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
      --experiment "ai/artifacts/forecasting/walk-forward-$($direction.Label).json" `
      --run-audit ai/artifacts/forecasting/constant-runs-pond3-to-pond4.json `
      --output "ai/artifacts/forecasting/do-quality-sensitivity-$($direction.Label).json"
}
$r = Get-Content 'ai/artifacts/forecasting/do-quality-sensitivity-pond3-to-pond4.json' -Raw | ConvertFrom-Json
$r.results.'60'.sourceTrainExcluded
$r.results.'60'.candidates | ConvertTo-Json -Depth 8
$r.results.'60'.targetPastOnlyStrata | ConvertTo-Json -Depth 8
```

The forward run audit includes both ponds, so the reverse comparison is a useful negative control. If no source origin meets the rule, the masked arm is identical by design. Do not tune the threshold or reselect candidates on target labels. Removing stable periods may harm legitimate observations or reduce sample diversity. The result is sensitivity evidence, not a diagnosis or permission to filter.

## Shadow compatibility and historical replay

The read-only `ai.shadow_inference` runner checks the compatibility of backend telemetry with the historical research manifest without writing to the backend. Use a host Python environment for local HTTP access and obtain `NITRA_MONITORING_TOKEN` through the login procedure in the [IoT guide](../../iot/README.md). Use a permitted source identity that actually matches the stored history. The example assumes the original simulator source `SIM-001`, not the reserved software demonstration source `SIM-DEMO-001`.

```powershell
python -m ai.shadow_inference telemetry `
  --pond-id P001 --parameter DO --interval-minutes 5 `
  --expected-source-type simulation --expected-source-id SIM-001 `
  --model-dir ai/artifacts/forecasting/research-models `
  --output ai/artifacts/forecasting/shadow-telemetry-do.json
```

Telemetry mode only GETs history and checks six observations, quality, cadence, feature schema, artifact checksum, units, time basis and domain. It does not load joblib or produce live numerical predictions. Hourly source-local Montería history is incompatible with typical five-minute UTC-offset telemetry. `shadowPrediction=null`, `predictionStatus=unavailable` and `deploymentEligible=false` are intentional.

Historical replay requires the exact normalized Montería CSV matching the manifest checksum, a self-trained trusted export and a source-local timestamp:

```powershell
Invoke-Research ai.shadow_inference replay `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --as-of 2024-05-24T20:00:00 `
  --trusted-local-artifacts `
  --output ai/artifacts/forecasting/shadow-replay-do.json
```

The `shadowPrediction.predictedValueSourceScale` is not verified mg/L and is not an API forecast. Neither mode writes a prediction or generates a warning or command. Use the [synthetic demonstration](../demo/README.md) for runnable backend inference, not historical research artifacts.
