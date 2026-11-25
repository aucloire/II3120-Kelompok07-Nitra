# Bidirectional research review (read-only)

This tool summarizes the **existing** multivariate transfer JSON reports for
both directions between the same two ponds. It **does not** fit, reselect,
export, or deploy a forecasting model. DO, PH, TEMPERATURE, and SALINITY are
reviewed independently. A missing parameter is explicitly `unavailable`.

## Run in PowerShell from the repository root

Generate both directional `multivariate_transfer` JSON reports first. The
reports must use the same two dataset identities and SHA-256 fingerprints in
reverse order; both must be research-only, use a 60-minute horizon, and use
compatible historical and selection settings.

```powershell
$repo = (Get-Location).Path

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m ai.forecasting.generalization_review `
    --forward ai/artifacts/forecasting/multivariate-pond3-to-pond4.json `
    --reverse ai/artifacts/forecasting/multivariate-pond4-to-pond3.json `
    --output ai/artifacts/forecasting/bidirectional-generalization.json

$review = Get-Content 'ai/artifacts/forecasting/bidirectional-generalization.json' -Raw | ConvertFrom-Json
$review.results | Format-List
```

Run focused tests using your existing research image:

```powershell
docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m unittest ai.forecasting.tests.test_generalization_review -v
```

## What the report means

- `candidateScores.*.relativeMaeImprovementPercentVsPersistence`: improvement
  of each candidate over persistence **on the same target-pond holdout
  windows**. Positive is better; negative is worse. `null` means baseline
  MAE was zero and the percentage is undefined.
- `sourceSelectedCandidate`: unchanged choice made using **source-only
  validation**, even when the other pond's held-out score is worse.
- `selectedUnderperformsPersistenceOnTarget`: notes a negative transfer of the
  *selected* non-persistence candidate, without automatically changing it.
- `candidateEvidence`: a **post-hoc descriptive** summary of the candidate's
  held-out baseline-relative MAE in both directions. `improves_both_heldouts`
  means the same source-validation improvement threshold is met on both
  previously inspected target holdouts. It is NOT proof of field generalization
  or permission to select models using held-out labels.
- `distributionContext`: only a distribution description when the underlying
  report contains a source-calibrated shift audit. It is not a confirmed
  sensor-fault diagnosis or an actionable alert.
- `unavailable` / `incomplete_bidirectional_evidence`: reports insufficient
  parameter coverage rather than silently treating it as a model failure.

**Important limitations:** opposite directions evaluate different target ponds
and therefore raw MAE across directions is not a valid head-to-head ranking.
Instrument units, calibration, timestamps, history provenance, and external
field validation are unresolved. These data have been repeatedly examined:
the results are exploratory. Regardless of held-out improvements, this tool
always outputs `researchOnly=true`, `fieldValidated=false`, and
`deploymentEligible=false`. Never feed its report into live FastAPI predictions,
predictive warnings, or device-control workflows.
