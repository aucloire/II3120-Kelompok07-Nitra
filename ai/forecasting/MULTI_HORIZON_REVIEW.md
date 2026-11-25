# Bidirectional multi-horizon review — research only

This command **reads** two existing `nitra-multi-horizon-v1` JSON reports and compares exactly the same forecast horizons for the **same two datasets in opposite training directions**. It does not fit models, change the validation-selected candidate, export predictors, or enable live Nitra inference.

It verifies the source/target pond IDs and SHA-256 hashes, the same timestamp cadence, feature settings, candidate/selection contract, and horizon set. For every independently evaluated DO, PH, TEMPERATURE, and SALINITY horizon, it checks that the recorded selected model agrees with **source-only** validation and that its target scores are consistent. Unavailable measurements stay unavailable; an unavailable direction is never silently interpreted as zero error.

The report preserves all candidate MAE improvements relative to persistence **within the same held-out windows**; it also identifies when the **source-selected** model regresses after transfer, including cases where its MAE is at least twice that of persistence. A separate `candidateEvidence` section describes whether each candidate had a 5%-or-greater improvement in *both* directions. This is **post-hoc** evidence, not a criterion for choosing a model using the target pond. When persistence MAE is zero, percentage comparisons are `null`, not `0%` or an infinity.

## PowerShell (from the repository root)

```powershell
$repo = (Get-Location).Path

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace `
  nitra-ai-research:local `
  python -m unittest discover -s ai/forecasting/tests -q

if ($LASTEXITCODE -ne 0) { throw "Forecasting tests failed" }

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace `
  nitra-ai-research:local `
  python -m ai.forecasting.multi_horizon_review `
    --forward ai/artifacts/forecasting/multi-horizon-pond3-to-pond4.json `
    --reverse ai/artifacts/forecasting/multi-horizon-pond4-to-pond3.json `
    --output ai/artifacts/forecasting/multi-horizon-generalization-review.json

if ($LASTEXITCODE -ne 0) { throw "Review generation failed" }
```

To inspect the most important source-selection regression cases:

```powershell
$review = Get-Content 'ai/artifacts/forecasting/multi-horizon-generalization-review.json' -Raw | ConvertFrom-Json
$review.summary | ConvertTo-Json -Depth 8
$review.results.TEMPERATURE.'60' | ConvertTo-Json -Depth 8
$review.results.DO.'720' | ConvertTo-Json -Depth 8
```

**Cautions:** The original cross-pond experiments are already analyzed and do not count as new blind external validation. These scores are not verified physical operating units, particularly for the Kaggle DO column. Holdout consistency is not deployment authorization. Collect independent, time-aligned, calibrated pond measurements before assessing operational eligibility. Missing salinity must remain explicitly unavailable.
