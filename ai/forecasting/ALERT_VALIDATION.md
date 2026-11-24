# Nitrá — Warning validation (research only)

This module evaluates how well a **60-minute numeric forecast** identifies an out-of-threshold future reading on the original, held-out chronological test split. This is **not** a field validation, an approved threshold recommendation, or evidence of real-time early-warning performance.

## Reproduce

First export locally trained research models with [`export_research.py`](export_research.py); use the *same byte-for-byte normalized Montería CSV* for warning evaluation. Run from repository root:

```powershell
python -m ai.forecasting.evaluate_warnings `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --min 4 `
  --output ai/artifacts/forecasting/warnings-do4.json `
  --details-csv ai/artifacts/forecasting/warnings-do4.csv

# Exploratory sensitivity scenario, NOT a biologically validated safe lower bound:
python -m ai.forecasting.evaluate_warnings `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter DO --min 6 `
  --output ai/artifacts/forecasting/warnings-do6-exploratory.json

python -m ai.forecasting.evaluate_warnings `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter PH --min 6.5 --max 8.5 `
  --output ai/artifacts/forecasting/warnings-ph.json

python -m ai.forecasting.evaluate_warnings `
  --input ai/data/monteria_hourly.csv `
  --model-dir ai/artifacts/forecasting/research-models `
  --parameter TEMPERATURE --min 24 --max 32 `
  --output ai/artifacts/forecasting/warnings-temperature.json
```

**Thresholds are illustrative scenario settings in the numeric units of the source dataset.** They are not universally safe ranges for any aquaculture species. Do not select/tune thresholds on the test set and then claim unbiased detection accuracy; the DO 6 sensitivity scenario was examined after inspecting test event availability.

## Observed results on Montería

Reproduced with source normalized CSV SHA-256 `320c64d9d8b01e278c18b29e8cc4b1e812bf02aceab7691fab864a450640d268`; 868 held-out target timestamps (source-local 2024-05-24 21:00 through 2024-06-30 00:00); paired prediction coverage 868/868. The source's original timezone and measurement units are not independently verified.

| Parameter / illustrative bounds | Actual warning targets | Persistence (TP/FP/FN/TN) | Random Forest (TP/FP/FN/TN) | RF recall |
|---|---:|---|---|---|
| DO < 4.0 | 0 | 0 / 0 / 0 / 868 | 0 / 0 / 0 / 868 | Undefined (no event) |
| DO < 6.0 — *post-hoc sensitivity only* | 57 | 3 / 54 / 54 / 757 | 0 / 0 / 57 / 811 | **0%** |
| PH outside 6.5–8.5 | 1 | 0 / 1 / 1 / 866 | 0 / 0 / 1 / 867 | **0%** |
| TEMPERATURE outside 24–32 | 0 | 0 / 0 / 0 / 868 | 0 / 0 / 0 / 868 | Undefined (no event) |

Under the DO < 6.0 sensitivity setting, persistence precision and recall were both 3/57 = **5.3%**; Random Forest issued no warnings, so precision is **undefined**, and recall is **0%**. Never report no-warning cases as 100% recall or 100% sensitivity. A model can have good regression MAE and still miss extreme values.

## Method and interpretation

- Uses exactly the **same chronological test indices** as training/evaluation, with training/validation purging already applied. Neither the model nor its hyperparameters are reselected here.
- Requires the original source SHA-256 and the exported artifact manifest to match. Loads only **trusted, locally generated** `.joblib` files (joblib uses pickle; hashes are not signatures).
- Target is the observed value **exactly 60 minutes after** each feature timestamp. `warning = (value < min) OR (value > max)`, matching the backend's strict threshold semantics. Equality with a boundary is normal.
- Reports TP, FP, FN, TN, precision, recall, specificity, false positive/negative rates and F1. Undefined metrics become JSON `null`, never a convenient zero or one.
- Regression and warning classification are measured on the **same paired-eligible test rows**, with invalid model outputs counted as unavailable and coverage separately disclosed. `--details-csv` writes auditable source-local timestamps and per-row labels.
- Rolling windows overlap, so 868 hourly samples are *not* 868 independent experimental trials. Precision/recall describe **target timestamps**, not distinct adverse events or episodes.
- The 60-minute horizon represents the difference between origin and target, **not measured lead time from first warning to a real-world event onset**. Event-onset lead time needs a separate evaluation protocol and physical or validated temporal observations.

## Decision

**Not suitable to claim operational predictive warning capability.** Leave Nitrá's prediction API `unavailable` for these unverified research models. Before considering any alert functionality, independently verify dataset units/timezone, establish application-specific thresholds, evaluate field/held-out-pond data, quantify event-based recall and false alarms, and consider explicit risk/event models or calibrated uncertainty-aware thresholds. DO not activate aerators automatically based on model output.
