# Historical forecasting results and interpretation

These are offline research observations, not evidence of accuracy for the physical Nitrá pond. All error scores use their original dataset scale. Kaggle DO has an unverified printed `g/ml` unit. Source clocks, instrument calibration, dataset independence and physical applicability remain unverified. The same target ponds have been inspected repeatedly, so bidirectional transfer comparisons are exploratory rather than new blind field validation. See the [reproduction guide](README.md) for commands, split design, checksums and report interpretation.

## Summary

| Research question | Finding | Consequence |
|---|---|---|
| Can regression improve on persistence within one dataset? | Random Forest improves held-out Montería MAE for DO, pH and temperature. | Useful baseline, not deployment approval. |
| Does lower regression MAE guarantee early warning? | The DO < 6 source-scale test misses all 57 positive cases with regression RF. | Evaluate event detection independently. |
| Can source-trained models generalize to a different pond? | Transfer performance is inconsistent, with persistence often stronger. | Select only on source validation and retain transfer failures as evidence. |
| Does better source validation solve transfer? | More robust walk-forward selection can reduce selection instability but cannot guarantee generalization. | Preserve per-horizon results and collect truly independent measurements. |
| Are accepted DO aggregates verified measurements? | Long constant runs and gaps merit review. The printed units and clock basis are unverified. | Preserve source evidence without automatic fault labels or filtering. |
| Is salinity supported by the available data? | No measured salinity in the supplied datasets. | Keep unavailable rather than substitute TDS. |

## Montería regression

Reference results for 60-minute forecasts on the original source scale (868 test windows per parameter):

| Parameter | Validation persistence MAE | Validation RF MAE | Test persistence MAE | Test RF MAE |
|---|---:|---:|---:|---:|
| DO | 0.7138 | 0.4996 | 0.7088 | 0.4994 |
| PH | 0.2427 | 0.1690 | 0.2355 | 0.1675 |
| TEMPERATURE | 0.7154 | 0.5100 | 0.7031 | 0.4898 |

Train/validation/test windows per parameter: 2,819/650/868. The reference normalized Montería CSV SHA-256 is `320c64d9d8b01e278c18b29e8cc4b1e812bf02aceab7691fab864a450640d268`. A changed CSV has a different hash. Exported artifacts include library versions, checksums and research status in their manifests. The result does not show generalization to an independent pond.

## Warning detection

All cutoffs are illustrative on the source numeric scale, not universal biological limits. The example counts below concern the Montería test set:

| Scenario | Abnormal targets | Persistence detections | RF regression detections |
|---|---:|---:|---:|
| DO < 4.0 | 0 | 0 | 0 |
| DO < 6.0 (post-hoc sensitivity) | 57 | 3 | 0 |
| PH outside 6.5–8.5 | 1 | 0 | 0 |
| TEMPERATURE outside 24–32 | 0 | 0 | 0 |

The RF regression misses 57/57 abnormal targets at DO < 6 despite lower MAE. A test with no positive events cannot establish 100% recall or precision. The DO 6 cutoff was considered after inspecting the test distribution and cannot be treated as confirmatory.

### DO risk classification

For DO < 6, training contains 199 positive targets, early-validation calibration 21, and late-validation assessment 24. The selected balanced RF risk classifier, calibrated with a maximum 10% warning budget, produces TP=4, FP=22, FN=20 and TN=279 in late validation (15.4% precision, 16.7% recall). Persistence on the same assessment subset produces TP=1, FP=23 and FN=23. These are exploratory results because the cutoff had already been examined. No risk model is trained for DO < 4 because training positives are insufficient. Neither model is approved for operational warning detection.

## Kaggle cross-pond regression

Reference original transfer evaluation on the source scale, fitted and selected only on the source pond:

| Transfer | Target | Persistence MAE | RF MAE |
|---|---|---:|---:|
| Pond 3 → 4 | DO | **1.8573** | 2.3887 |
| Pond 3 → 4 | PH | **0.0154** | 0.1261 |
| Pond 3 → 4 | TEMPERATURE | 0.0792 | **0.0619** |
| Pond 4 → 3 | DO | **0.1465** | 0.7649 |
| Pond 4 → 3 | PH | **0.0707** | 0.6836 |
| Pond 4 → 3 | TEMPERATURE | **0.0679** | 0.2566 |

At DO < 4, persistence recall is about 76.7% for Pond 3→4 and 5.5% for Pond 4→3. The risk classifier in the latter direction misses all 109 abnormal targets. This demonstrates inconsistent transfer, not evidence of a generally accurate operational model. The DO scale is not verified mg/L. Raw MAE for different target ponds cannot be directly ranked. Different aggregation cadences also alter label semantics.

### Multivariate and multi-horizon evaluation

The matched multivariate experiment compares identical eligible windows to isolate the effect of auxiliary features. The initial source-3 selection favored persistence for DO, pH and temperature. Adding other parameters does not itself establish improved transfer. The multi-horizon experiment compares per-parameter and per-horizon source-selected models to persistence and seasonal naïve, then scores the untouched source test and target holdout for that run. Source-only walk-forward selection evaluates stability across three folds, but neither a favorable holdout nor a lower error in both directions justifies a new selection using these already-inspected ponds.

Use the following generated reports as the authoritative detailed numerical evidence. Keep the original checksums, window counts and selected candidate together with metrics. Do not treat these filenames as existing committed results. Generate them using the reproduction guide.

| Question | Local output under `ai/artifacts/forecasting/` | Interpret |
|---|---|---|
| Single-dataset and warning baselines | `monteria.json`, `kaggle_pond3.json`, `warnings-do6.json`, `risk-do6.json` | MAE/RMSE and event counts on the original scale |
| Cross-pond transfer | `cross-pond-do4.json`, `transfer-*.json`, `multivariate-*.json` | Source selection vs source test and other-pond holdout |
| Transfer diagnostics | `bidirectional-generalization.json` and `multivariate-*.json` | Matched error quantiles, chronological slices, source-calibrated change groups and exact-run contexts |
| DO candidate comparisons | `do-improvement-*.json`, `do-ablation-*.json` | Source-only model selection, warning sensitivity and label semantics |
| Horizon and stability comparisons | `multi-horizon-*.json`, `walk-forward-*.json`, corresponding generalization reviews | MAE/RMSE, available horizons, per-fold stability, selected-model transfer regressions and matched persistence comparisons |
| Measurement audit | `coverage-*.json`, `constant-runs-*.json`, `measurement-provenance.json` | Accepted aggregates, observed gaps, past-only readiness and retrospective label availability |
| DO constant-run sensitivity | `do-quality-sensitivity-*.json` | Fixed-candidate scores with and without flagged source training origins on the same complete heldouts |

The review retains `researchOnly=true`, `fieldValidated=false` and `deploymentEligible=false`. An unavailable parameter or horizon does not mean zero error. Report positive, negative or null improvements according to the actual baseline and matched window counts. A zero-error persistence baseline gives an undefined percentage. A future observed change group is a retrospective diagnostic, not an input feature or actionable real-time flag.

## Measurement quality, forecast coverage and provenance

The input quality preflight for Montería at 2024-05-24 20:00 DO is `degraded` because `UNIT_UNVERIFIED` and `TIME_BASIS_UNVERIFIED` are present. No spike or flatline was flagged in the selected context. For Kaggle Pond 3 at 2021-07-28 17:00 DO it is also `degraded`, with `SUSPECTED_FLATLINE` (255 minutes) and `SUSPECTED_SPIKE` (7). A `ready` input would still not establish an eligible model. The preflight is independent of the historical inference CLI.

The timestamp-aligned audit identifies 30 uninterrupted Pond 3 DO runs of at least three hours, all at accepted aggregated numeric value `5.08`. Their 4,264 observed buckets are approximately 25.1% of accepted DO buckets. Co-observed pH and temperature vary during long intervals. Exact repeats may reflect quantization, stable water, aggregation, or recording errors. This finding does not establish which instrument failed or whether `5.08` is a fault value.

A reported local measurement-evidence summary has 17,013 accepted Pond 3 DO buckets. Of these, 3,214 have the past-only constant-run flag, 290 have an observed prior-cadence gap flag and 3,504 are marked for review. The same reported run has 12,799 accepted Pond 4 DO buckets, no past-only constant flags and 955 prior-gap flags marked for review. These are aggregate screening counts, not raw packet counts or sensor-failure rates. Record the exact local report, dataset fingerprints and execution environment if quoting these values. The evidence sidecar does not verify the physical unit, clock or calibration and never changes accepted values. Missing salinity stays unavailable.

Feature readiness and retrospective scorability answer different questions. Missing a future label at the end of a recorded dataset is not a broken sensor. Missing observed history can make a real input incompatible, but the offline audit does not estimate live uptime. Inspect denominators and the exact horizons rather than reporting a single coverage percentage as model accuracy.

### Constant-reading sensitivity

A controlled experiment removes only source final-fit windows whose constant run has already reached 180 minutes, keeping model architectures, selected candidate, feature values and all evaluation windows fixed. An apparent improvement on flat holdout labels may not represent genuine dynamic prediction. Removing constant periods could instead remove legitimate stable observations and reduce diversity. The sensitivity arm must reproduce the original scores before comparing the altered fit. The reverse direction is a negative control when there are no qualifying source origins. Use all candidate results and target past-only strata from the saved reports. No universal exclusion rule or new candidate is approved by this comparison.

## Operational boundary and future validation

Historical artifacts are not compatible with the local synthetic model service. Montería's hourly source-local histories cannot be given five-minute UTC-offset telemetry and interpreted as equivalent. Kaggle DO values cannot be labeled mg/L without evidence. No research score proves that the physical ESP32 is calibrated or that a predictive warning reliably identifies a real risk event.

For operational eligibility, independently verify dataset identity, permissions, time basis, physical units, sensor calibration and traceability. Collect genuinely unseen pond histories with valid exact-time labels. Evaluate per-target and per-horizon prediction error against baselines, event precision/recall, false alarms and lead time. Preserve raw evidence, coverage and quality flags. Keep salinity unavailable unless adequate measured observations exist. No model should automatically authorize an aerator command.

The [software demonstration](../demo/README.md) uses separately trained artificial trajectories, nominal canonical units and explicit synthetic source IDs. It supports a local development worker and an additional hosted JSON inference path. Its metrics establish synthetic-domain behavior only. A software controller acknowledgment is not physical operation, and a synthetic treatment comparison is not evidence of aeration benefit. Historical research artifacts remain offline.
