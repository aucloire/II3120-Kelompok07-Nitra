# DO constant-reading training sensitivity (research only)

## Question

Pond 3 contains thirty uninterrupted DO runs of at least three hours, all at
an accepted aggregated numeric value of `5.08` (unit unverified). Their 4,264
observed buckets represent about 25.1% of the pond's accepted DO buckets. The
concurrent pH and temperature streams vary during the longest intervals. This
motivates a **controlled sensitivity experiment**, not a sensor-failure label.

Run `python -m ai.forecasting.do_quality_sensitivity` with a **previously
produced walk-forward multi-horizon experiment**, the corresponding
**timestamp-aligned constant-run audit**, and the identical unmodified archive.
Only DO is evaluated here; pH, temperature and salinity forecasting are not
modified.

## Exact comparison

For each already-reported DO horizon:

1. Reconstruct the *same* source/target features, source final-fit indices,
   source test, and target holdout as the existing walk-forward experiment.
2. Fit the same three deterministic estimators on **all source final-fit
   windows**, and require that their source-test and target-holdout metrics
   reproduce the saved experiment (MAE and RMSE). Persistence and seasonal
   naïve require no fitting.
3. Detect DO constant runs on the **source alone**. Flag an origin only once
   its current and prior 5-minute (or hourly) observations have remained
   *exactly equal* for **180 minutes of observed samples**. A gap or changing
   value breaks the run. No future DO reading or target-pond observation is
   used in this flag.
4. Fit otherwise-identical estimators while excluding **only flagged source
   final-fit origins**. Historical feature values, even where flat, are not
   imputed or modified. Future labels, validation intervals, source test and
   target holdout are **never filtered**.
5. Score both fitted models on the **identical, complete source-test and
   target-holdout windows**. Report training exclusions and show candidate MAE
   for target origins with and without a past-only constant-run flag.

The original **source-selected candidate remains fixed** and is reported only
as context. This sensitivity study fits *fixed* candidate architectures: it
never selects a new candidate or the filtered training rule using target
labels. The threshold is deliberately fixed to the prior 180-minute audit;
do not optimize it against these already-inspected holdouts.

An original candidate can look good because labels remain flat. Conversely,
excluding constant-run origins could hurt by removing legitimate stable
conditions or by reducing training sample diversity. The result is evidence
about sensitivity, not proof that `5.08` is a fallback or an invalid reading.

## Commands (PowerShell from repo root)

Run tests:

```powershell
$repo = (Get-Location).Path
docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m unittest discover -s ai/forecasting/tests -q
if ($LASTEXITCODE -ne 0) { throw "Forecasting tests failed" }
```

Investigate Pond 3 as the source. The *forward* constant-run audit already
covers **both ponds**, so it can also be reused for a reverse experiment:

```powershell
docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m ai.forecasting.do_quality_sensitivity `
    --dataset kaggle `
    --input ai/data/kaggle-aquaponics.zip `
    --experiment ai/artifacts/forecasting/walk-forward-pond3-to-pond4.json `
    --run-audit ai/artifacts/forecasting/constant-runs-pond3-to-pond4.json `
    --output ai/artifacts/forecasting/do-quality-sensitivity-pond3-to-pond4.json
if ($LASTEXITCODE -ne 0) { throw "DO sensitivity experiment failed" }
```

For the negative-control direction (Pond 4 as the source), replace only the
`--experiment` and `--output` paths with `walk-forward-pond4-to-pond3.json`
and `do-quality-sensitivity-pond4-to-pond3.json`. Retain the same `--run-audit`
path; the audit identifies ponds by member name and SHA-256, not direction.
If there are no source DO origins meeting the rule, the masked arm is identical
by design.

Inspect all candidate metrics (not just the original selected candidate):

```powershell
$r = Get-Content "ai/artifacts/forecasting/do-quality-sensitivity-pond3-to-pond4.json" -Raw | ConvertFrom-Json
$r.results.'60'.sourceTrainExcluded
$r.results.'60'.candidates | ConvertTo-Json -Depth 8
$r.results.'60'.targetPastOnlyStrata | ConvertTo-Json -Depth 8
```

## Safeguards and interpretation

- Inputs are checked against both experiment and constant-run audit pond IDs,
  CSV member SHA-256 hashes, and loader audit records. If the original fitted
  candidates cannot be reproduced, stop rather than compare different models.
- On each horizon, source test and target holdout indices and denominators
  remain fixed. No model-selection rule is modified.
- The exact-value flag begins **only after** the 180-minute run has accumulated;
  it cannot retroactively mark earlier origins.
- Results are vulnerable to shifts in the composition of training windows and
  do not infer why a DO value repeats. They are not blind external validation.
- Units, calibration, clock accuracy, original raw packets, and instrument
  provenance are unverified. **Never interpret `5.08` as confirmed mg/L**.
- No model or quality rule is exported, deployed, or connected to warnings,
  automated aerators, or live inference. This module is research-only.
