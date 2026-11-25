# Forecast transfer robustness diagnostics

**Research only.** This adds descriptive diagnostics to the existing
`multivariate_transfer` JSON, without changing any trained model, source-only
validation selection, forecast horizon, or backend behavior.

For each target with enough data, `targetDiagnostics` reports:

- Median, 90th, and 99th percentile and maximum absolute forecast errors;
  these describe the chosen model and the persistence baseline on exactly the
  same target-pond held-out labels.
- MAE/RMSE in three contiguous chronological portions of the held-out set;
  worsening scores may suggest temporal instability, but do not establish its
  cause. Each portion reports its source-local timestamp range in seconds.
- Fraction of held-out forecast origins preceded by a **three-hour exact-value
  run**, plus selected-model error summaries in flagged and unflagged contexts.
  Runs use only sensor observations at or before the forecast origin. A gap
  resets the run. A flagged run is a screening clue, **not** proof of failure.

None of these statistics is used for fitting, model selection, threshold
calibration, or deployment decisions. No evaluation is available for salinity
without adequate source and target measurements. The Kaggle dataset's DO units,
clock offsets, sensor quality, and field applicability remain unverified.

## Docker / PowerShell

From the repository root, using the reusable image created previously:

```powershell
$repo = (Get-Location).Path

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m unittest discover -s ai/forecasting/tests -v

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m ai.forecasting.multivariate_transfer `
    --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
    --source-member IoTPond3.csv --target-member IoTPond4.csv `
    --output ai/artifacts/forecasting/multivariate-pond3-to-pond4.json

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m ai.forecasting.transfer_diagnostics `
    --input ai/artifacts/forecasting/multivariate-pond3-to-pond4.json
```

The JSON report remains the authoritative detailed output; the last command
prints a compact diagnostic summary for all four forecast targets.

## Source-calibrated change and distribution audit

The multivariate JSON report now includes `shiftDiagnostics` for each evaluated
parameter. The cutoff for an unusually large **60-minute observed change** is
fixed using the **90th percentile of absolute label-minus-latest differences in
the source pond's training split**. The target pond's held-out future labels
are used only to *describe* error within or above this fixed cutoff, **never**
to choose a model, alter the cutoff, or make predictions.

The report includes source-training versus target-heldout label distributions,
the fraction of target labels outside source-training P10/P90, the fraction of
target windows with large changes, and how much of the selected forecaster's
total held-out absolute error falls in those large-change windows. It reports
`unavailable` when the source cutoff is zero, instead of treating all changes
as unusual. A missing group is reported with `null` MAE, not a fictitious zero.

Run the existing commands to regenerate the multivariate JSON and then run
`python -m ai.forecasting.transfer_diagnostics --input <report.json>` again.
The printed diagnostic includes `large-change fraction` and `error share`.

**Important:** A large-change group is defined using the *future* observation
and therefore **cannot serve as a real-time detection flag**. Units, source
clock offsets, cross-pond calibration, drift, and instrument health are still
unverified. These analyses do not change model selection or deployment status.
