# Nitrá — AI Data Quality & Readiness Gate

This **offline research preflight** checks whether a time-series window is structurally usable for a 60-minute forecasting task. **It does not train or deploy a model, write predictions to PostgreSQL, or enable an operational warning.** The existing offline inference module remains separate; this stage does **not** silently change its behavior.

## Run from repository root (PowerShell)

Run against the **normalized Montería** CSV you already generated:

```powershell
python -m ai.forecasting.data_quality `
  --dataset monteria `
  --input ai/data/monteria_hourly.csv `
  --parameter DO `
  --as-of 2024-05-24T20:00:00 `
  --output ai/artifacts/forecasting/quality-monteria-do.json
```

Audit the **known long constant DO run in Kaggle Pond 3**:

```powershell
python -m ai.forecasting.data_quality `
  --dataset kaggle `
  --input ai/data/kaggle-aquaponics.zip `
  --pond-file IoTPond3.csv `
  --parameter DO `
  --as-of 2021-07-28T17:00:00 `
  --output ai/artifacts/forecasting/quality-pond3-flatline.json
```

Inspect the newest timestamp in Pond 4; `--as-of` can be omitted to select the final available aggregated observation:

```powershell
python -m ai.forecasting.data_quality `
  --dataset kaggle `
  --input ai/data/kaggle-aquaponics.zip `
  --pond-file IoTPond4.csv `
  --parameter DO `
  --output ai/artifacts/forecasting/quality-pond4-latest.json
```

Run unit tests:

```powershell
python -m unittest discover -s ai/forecasting/tests -v
python -m ruff check ai/forecasting
```

## State contract

| `status` | Meaning | Handling before future operational inference |
|---|---|---|
| `ready` | The supplied input and **asserted verified** metadata pass this rule set | May proceed to **separate model- and deployment-eligibility checks**; *not* automatic authorization |
| `degraded` | Potential quality issues, sensor anomalies, or unverified provenance | Do not promote to live forecasting; investigate and obtain verified metadata |
| `unavailable` | Input lacks required time steps, is stale, invalid, out-of-order, or has an incompatible verified unit | Do not infer; request fresh and valid data |

`inputQualityReady` is true **only** for `ready`. `researchOnly: true`, `deploymentEligible: false`, and `modelValidationPassed: false` are always present in offline reports. `ready` is **not** a biological safety judgment, a sensor-calibration certificate, or a claim that a model is generalizable.

The output includes `sourceSha256`, so the research result can be traced to the exact source file bytes; this checksum is not a signature or proof of trust.

Reasons are structured with `code`, `severity`, and a human-readable `message`. A report may include multiple reasons; any `unavailable` reason takes precedence over `degraded` reasons.

## Checks and assumptions

- **Timestamp and cadence:** six consecutively spaced historical measurements, either **hourly** (Montería) or **5-minute aggregate** (Kaggle), no gap filling. Timestamps are naive **source-local labels**; there is no invented UTC conversion.
- **Freshness:** final observed timestamp must be within the maximum input age of as-of time (60 minutes for hourly; 10 minutes for five-minute intervals). Future readings, duplicate timestamps, and out-of-order records are rejected. As-of time is historical for this CLI, **not** the current wall-clock time.
- **Context coverage:** last five hours of data (including final reading), with at least 90% expected buckets. The six required historical samples must always be present even when context coverage exceeds 90%.
- **Flatline:** unchanged **exact numeric** values on consecutive expected timestamps for at least **180 minutes** cause `SUSPECTED_FLATLINE` and `degraded`. The count resets across gaps. This is only a *suspicion*: deterministic rounding or a genuinely stable physical process can produce repeats. It is not equivalent to proof of hardware failure.
- **Spike:** an absolute consecutive-reading rate exceeding the **screening heuristic per hour**, currently DO 12, pH 2, temperature 12, salinity 20 **in the source numeric scale**, causes `SUSPECTED_SPIKE` and `degraded`. No comparison crosses a missing timestamp. These tunable research heuristics are **not biological thresholds** and should be calibrated using independently validated sensor data; `--max-change-per-hour` overrides the heuristic without changing any observations.
- **Engineering plausibility:** DO 0–40, pH 0–14, temperature −5–60 and salinity 0–100; a value outside a bound is unavailable. These are broad engineering filters, not safe aquaculture ranges.
- **Unit and provenance:** caller must name a source and declare its unit. If the unit or timezone has not been independently checked, status is at most `degraded`. A unit asserted as verified must match the Nitrá expected unit (DO `mg/L`, pH `unitless`, temperature `°C`, salinity `ppt`), otherwise `unavailable`. Verification flags are *caller assertions*, not independent evidence. CLI deliberately marks both flags **false** for public datasets.

The generic `assess_readiness(...)` function supports salinity when real sensor observations and metadata become available, **but no salinity training dataset or model has been validated**. The dataset CLI can only assess parameters actually found in the source: DO, pH and temperature.

### Important limit of the source loaders

The existing Montería and Kaggle loaders **filter invalid readings** and aggregate duplicate/near-duplicate time samples (Kaggle: median of completed five-minute buckets) *before* the new snapshot gate. Raw invalid values may therefore be visible only as missing buckets or in `sourceLoaderAudit.invalidOrMissingByParameter`; duplicate raw readings can be hidden after aggregation. `rawSensorDataAudited: false` in the report prevents the gate from claiming it has independently verified raw telemetry. Before any backend integration, evaluate raw ingest events **before** aggregation and preserve per-device quality flags.

## Expected research snapshots on the uploaded files

- Montería, DO at `2024-05-24T20:00:00`: input structurally complete, no flatline or spike in the five-hour window; `degraded` because unit/timezone are unverified.
- Kaggle Pond 3, DO at `2021-07-28T17:00:00`: `degraded` with `SUSPECTED_FLATLINE` (among other reasons), reproducing the documented constant-value problem.
- Kaggle Pond 4, final aggregated DO timestamp: `unavailable` due to missing required five-minute history at the end of the observed source, in addition to unverified provenance.

The two Kaggle pond records are not treated as independent proof of deployment validity. An offline quality gate is **not** equivalent to an external holdout test.

## Future backend contract (NOT implemented yet)

1. Obtain readings **scoped to a single pond, parameter, and physical device**; obtain the source timestamp, unit, calibration/provenance and recorded-at instant from the database. Do not combine two devices into one six-reading history without an explicit compatibility protocol.
2. Validate raw events before aggregation; only then apply feature-specific cadence and input-quality gate. Map `unavailable` to an unavailable prediction rather than fabricating a value; retain reason codes for audit.
3. Require `status == "ready"` **and independently validated, deployable model metadata**, confirmed units/time zone, compatible feature schema, and verified UTC timestamps before ever calling `record_prediction()`. A `ready` signal alone is insufficient.
4. Keep actual alerts based on actual readings separate from predictive warnings. No automatic aerator switching.
