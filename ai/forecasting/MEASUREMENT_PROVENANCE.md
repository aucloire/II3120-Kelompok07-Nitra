# Measurement evidence and quality status (research only)

Nitra must not equate an accepted aggregated number with a verified physical
measurement. This sidecar preserves the **input dataset identity** and reports
**screening signals separately from observations**. It never edits a CSV, imputes
a reading, changes model training/selection, enables backend inference, or
approves an operational threshold.

## Evidence contract

`measurement_provenance.MeasurementEvidence` is a frozen record with two
**mutually exclusive** types:

- `original_csv_field`: a source CSV row number, exact original raw field text,
  original header, source-local timestamp label, dataset identity and SHA-256.
  This is for future raw-data ingestion integrations. It does **not** assert
  that the raw field passed numerical acceptance checks.
- `accepted_aggregated_bucket`: a finite numeric value produced by the
  existing forecasting loader, completed source-local bucket label, source
  column, source dataset identity and SHA-256. The raw field text and CSV row
  number are **null**: many raw rows can map to one median-aggregated bucket,
  and the original text cannot be recovered. The unmodified source CSV remains
  the authoritative raw reference.

Both types have `operationalForecastEligible: false` and explicit `unverified`
statuses for calibration, physical units, timestamp clock and physical sensor
provenance. `declaredUnitTokenUnverified` only transcribes the **printed**
header token (e.g. Kaggle DO `g/ml`, temperature `C`); it is **not** unit
validation or conversion. Hourly `DO`, `PH`, `TEMPERATURE`, and `SALINITY`
headers do not declare units; their tokens remain `null`.

The optional JSONL file contains one `accepted_aggregated_bucket` record per
accepted five-minute/hourly observation, not the original sensor packets. It
can be used for subsequent inspection without modifying the research input.

## Quality signals and availability

`qualitySignals` contains only two screening signals:

- `past_constant_run_at_least_threshold`: a constant-value run has **already**
  reached the threshold in the source-local clock at the current bucket. No
  later reading or future label can trigger this flag for an earlier origin.
- `prior_cadence_bucket_missing`: the immediately previous *observed* bucket
  is more than one cadence interval before the current one. This is evidence
  of a gap **within the observed history**, not a hardware-failure diagnosis.

Signals do not overwrite the accepted numeric value. `qualityStatus` is
`review_recommended` when a signal is present or `observed_unverified` when
not. A missing parameter has `unavailable` status and zero evidence records;
salinity remains unavailable for the Kaggle aquaponics archive. **No reading
is automatically marked faulty or trusted.**

The command checks the actual member SHA-256 against the original coverage
audit and checks that the full timestamp-aligned run audit describes the
**same accepted readings**. It also verifies the run-audit parent coverage
checksum, threshold, and source loader metadata. Inconsistent inputs fail
closed. The source clock, units and calibration remain unverified.

## PowerShell usage

Start from the repository root after applying the preceding coverage,
constant-run and DO sensitivity patches:

```powershell
$repo = (Get-Location).Path

docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m unittest discover -s ai/forecasting/tests -q
if ($LASTEXITCODE -ne 0) { throw "Forecasting tests failed" }
```

Create a compact audit summary using the already-generated files:

```powershell
docker run --rm `
  --mount "type=bind,source=$repo,target=/workspace" `
  -w /workspace nitra-ai-research:local `
  python -m ai.forecasting.measurement_provenance `
    --dataset kaggle `
    --input ai/data/kaggle-aquaponics.zip `
    --coverage ai/artifacts/forecasting/coverage-pond3-to-pond4.json `
    --run-audit ai/artifacts/forecasting/constant-runs-all.json `
    --output ai/artifacts/forecasting/measurement-provenance.json
if ($LASTEXITCODE -ne 0) { throw "Evidence audit failed" }
```

To export **every accepted aggregate** as JSONL (could be a relatively large
local file), append:

```text
--records-output ai/artifacts/forecasting/measurement-evidence.jsonl
```

Do not treat the optional JSONL as raw sensor capture. It is the accepted,
aggregated loader output with a hash pointer to the original CSV member.

Inspect the summary:

```powershell
$evidence = Get-Content "ai/artifacts/forecasting/measurement-provenance.json" -Raw | ConvertFrom-Json
$evidence.parameters.source.DO | ConvertTo-Json -Depth 8
$evidence.parameters.target.DO | ConvertTo-Json -Depth 8
$evidence.parameters.source.SALINITY | ConvertTo-Json -Depth 8
```

To run with hourly CSVs, use `--dataset hourly --source <path>
--target <path>` in place of `--dataset kaggle --input <zip>` and provide
corresponding hourly coverage and run audits.

## Interpretation and next integration

A field-unit, calibration or provenance status must become `verified` **only
when independent source evidence supports it** (device model, measurement
protocol, calibration record, UTC offset and traceability). This module never
silently grants that status. A future real-time ingest interface can use
`MeasurementEvidence(record_kind="original_csv_field", ...)` as a reference
for preserving raw source fields, but should define its own actual hardware
packet identity and authenticated provenance. There is no production database
migration or API change in this patch.

These two ponds have been repeatedly examined. Neither the sidecar nor these
holdouts authorizes filtering, automatic aerator actions, live forecasts or
model deployment. For reliable operational eligibility, collect independent
real-pond observations with verified timestamps, units and calibration.
