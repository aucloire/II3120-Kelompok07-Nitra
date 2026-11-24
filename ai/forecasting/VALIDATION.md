# Nitrá — Forecasting model validation

**Environment:** Python 3.13.5, numpy 2.3.5, scikit-learn 1.8.0 (local reproduction on 24 November 2026).
**Source:** Montería Hourly Data normalized without resampling to 5-minute intervals.
**Source CSV SHA-256:** `320c64d9d8b01e278c18b29e8cc4b1e812bf02aceab7691fab864a450640d268`.

## Research-only results

Chronological train/validation/test split, with target purging at split boundaries. The **model selection decision uses validation MAE only**. Test MAE/RMSE is a held-out evaluation, not a tuning target.

| Parameter | Train / Val / Test windows | Val MAE persistence | Val MAE RF | Test MAE persistence | Test MAE RF | Test RMSE persistence | Test RMSE RF | Research selection |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| DO | 2819 / 650 / 868 | 0.7138 | 0.4996 | 0.7088 | 0.4993 | 0.8844 | 0.6312 | research_selected |
| PH | 2819 / 650 / 868 | 0.2427 | 0.1690 | 0.2355 | 0.1675 | 0.2974 | 0.2103 | research_selected |
| TEMPERATURE | 2819 / 650 / 868 | 0.7154 | 0.5100 | 0.7031 | 0.4898 | 0.8649 | 0.6183 | research_selected |

## Chronological test diagnostics

Test is partitioned into three successive chronological segments **for diagnostics only**. Lower MAE is better.

| Target | Test third | Persistence MAE | Random Forest MAE |
|---|---:|---:|---:|
| DO | 1 | 0.6969 | 0.4944 |
| DO | 2 | 0.6844 | 0.5098 |
| DO | 3 | 0.7450 | 0.4939 |
| PH | 1 | 0.2237 | 0.1651 |
| PH | 2 | 0.2278 | 0.1574 |
| PH | 3 | 0.2549 | 0.1799 |
| TEMPERATURE | 1 | 0.7152 | 0.4991 |
| TEMPERATURE | 2 | 0.6795 | 0.4929 |
| TEMPERATURE | 3 | 0.7146 | 0.4775 |

## What this establishes

- All three Random Forest models beat persistence on validation and held-out test in this **specific source dataset**; all three also beat persistence in each test third.
- Exported model artifacts are reproducible for the normalized CSV, with parameter-specific SHA-256 and feature schema metadata. The model is fitted on the original training split, not refitted on validation/test.
- Six consecutive hourly historical inputs can be checked and replayed through a common training/inference feature builder.
- The repository provides no salinity training series; SALINITY is unavailable.

## What remains unverified

- The dataset’s original timestamp timezone, instrument calibration, and measurement units have not been independently established. Metrics use source numeric scales, not validated operational units.
- No independent site, live device or seasonal follow-up evaluation has been performed. Consistent test scores from one dataset **do not establish generalization**.
- The backend requires valid `source_reading_id`, verified UTC timestamps, parameter-specific canonical units, and appropriate input freshness; the research interface does **not** satisfy that contract.
- These outputs are **not** evidence of accurate early-warning alert classification or a deployed AI service.

**Deployment decision: NOT APPROVED.** Keep FastAPI predictions `unavailable` until the above are verified and an integration job is tested.
