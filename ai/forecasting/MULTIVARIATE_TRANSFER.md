# Matched multivariate pond-transfer evaluation

**Research only.** The existing cross-pond report selected persistence for DO, pH,
and temperature when using Pond 3 as the source. This tool tests whether using
other historical water-quality parameters adds forecasting value; it does **not**
replace that result or deploy a model.

The comparison uses the same source-train, source-validation, source-test, and
target-held-out indices for three candidates on each target:

- **Persistence**: the target parameter's latest reading, carried forward 60 min.
- **Univariate RF**: six past readings of the target parameter plus delta, mean,
  standard deviation, and time-of-day features from the established feature schema.
- **Multivariate RF**: exactly the same features, plus six historical observations
  from each *other shared* parameter (DO, PH, TEMPERATURE, optionally SALINITY).

All additional features are taken at or before the forecast origin. A missing
required covariate excludes the affected window; data are never interpolated,
backfilled, or inferred from the target. A parameter without enough comparable
windows is individually `unavailable`.

Random Forest parameters are fixed. Models are fitted on **source train only**.
Candidates must reduce **source-validation MAE by at least 5%** compared with
persistence to be selected. Ties prefer simpler candidates. Source-test and
other-pond holdout scores are reported after selection and never alter it.
As in the previous experiment, historical source-local timestamps, physical
units, calibration, dataset independence, and biological safety thresholds
remain unverified.

## PowerShell / Docker

Build a reusable research image **once**, then run tests and experiments
without reinstalling Python dependencies at every invocation. From the
repository root with the Kaggle archive at `ai/data/kaggle-aquaponics.zip`:

```powershell
docker build -f ai/Dockerfile.research -t nitra-ai-research:local .
$root = (Get-Location).Path

docker run --rm `
  --mount "type=bind,source=$root,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m unittest discover -s ai/forecasting/tests -v

docker run --rm `
  --mount "type=bind,source=$root,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m ai.forecasting.multivariate_transfer `
    --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
    --source-member IoTPond3.csv --target-member IoTPond4.csv `
    --output ai/artifacts/forecasting/multivariate-pond3-to-pond4.json
```

For different physical ponds with **normalized hourly CSVs**, supply
`--dataset hourly --source path/to/source.csv --target path/to/target.csv`.
Each file needs `timestamp,DO,PH,TEMPERATURE` and may have an extra `SALINITY`
column. Both files must have distinct data. If salinity is missing in either,
it is excluded as a covariate for every target and the salinity forecast is
marked `unavailable`. A common time basis and consistent units are required
for scientific interpretation, but **not asserted** by this research tool.

Run focused tests:

```powershell
python -m unittest ai.forecasting.tests.test_multivariate_transfer -v
```

Review `validation`, `sourceTest`, and `targetHeldout` **for each target**.
A multivariate model is only an improvement if source validation supports
selection, and target holdout is diagnostically convincing. Success in a
research dataset is not a license to activate backend predictive warnings.
