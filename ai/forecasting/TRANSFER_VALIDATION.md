# Pond-to-pond forecasting transfer (research only)

The `transfer_validation` CLI evaluates **DO, PH, TEMPERATURE and SALINITY** separately. It uses the same feature windows, chronological purging, and metrics as the existing forecasting experiment. The research output is **not** a backend prediction, calibrated biological warning, or deployment approval.

## Run with existing Kaggle pond files

From the repository root in PowerShell, with `ai/requirements.txt` installed:

```powershell
python -m ai.forecasting.transfer_validation `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --source-member IoTPond3.csv --target-member IoTPond4.csv `
  --output ai/artifacts/forecasting/transfer-pond3-to-pond4.json

python -m ai.forecasting.transfer_validation `
  --dataset kaggle --input ai/data/kaggle-aquaponics.zip `
  --source-member IoTPond4.csv --target-member IoTPond3.csv `
  --output ai/artifacts/forecasting/transfer-pond4-to-pond3.json
```

The existing ZIP has no documented salinity measurements, so **SALINITY is explicitly `unavailable`**. The current Kaggle loader uses its DO/pH/temperature headers and does not infer salinity from other sensors or TDS. DO values remain in their **unverified source scale** (`Dissolved Oxygen(g/ml)`); they must not be labeled mg/L without evidence.

## Run with two pond-specific hourly CSV files

Each CSV must have `timestamp,DO,PH,TEMPERATURE` headers and may additionally contain `SALINITY` with independently observed values. Timestamps must follow the normalized source-local hourly convention. Files must refer to **different ponds**. No missing values are interpolated.

```powershell
python -m ai.forecasting.transfer_validation `
  --dataset hourly --source ai/data/pond_a_hourly.csv `
  --target ai/data/pond_b_hourly.csv `
  --output ai/artifacts/forecasting/transfer-a-to-b.json
```

Salinity is evaluated if **both** pond files have enough timestamped values to construct nonoverlapping chronological windows. If either does not, the other parameters are still assessed independently. These are research-only inputs: units, calibration, timestamp provenance, pond identities and dataset permissions must be verified separately.

## Evaluation contract

1. Split source measurements chronologically into train/validation/test using the existing purged-window helper. Fit a seeded Random Forest **only on source train**, and compare to persistence on source validation.
2. Select Random Forest only if its validation MAE improves on persistence by at least **5%**. A tie or zero-error persistence baseline always selects persistence.
3. Report both models' source test and target-pond held-out test MAE/RMSE. **Neither target labels nor target metrics affect fitting or selection.** Target data are split chronologically for comparable held-out reporting; target train and validation are not used.
4. Mark any parameter `unavailable` if observations or eligible windows are insufficient. Do not fill missing targets or fabricate salinity. Reject identical source/target content and near-identical matching sensor vectors where independently shared timestamps can be checked.
5. Do **not** deploy these models or turn results into safe/warning status. Generalization and event-detection claims require separately validated units, time basis, pond identity, calibration, data quality, and truly unseen pond data.

The JSON contains research status, source and target checksums, provenance summaries, selected candidates, independent sample counts, MAE/RMSE, and limitations. **Do not choose the model with the best target-pond test error after viewing the report**; that would use the holdout for selection and compromise the evaluation.

Tests: `python -m unittest ai.forecasting.tests.test_transfer_validation -v`.
