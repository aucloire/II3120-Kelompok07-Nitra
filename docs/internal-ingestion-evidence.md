# Internal measurement provenance for the Nitra prototype

This is an **internal database addition only**. It does **not** create, rename, or change any HTTP business endpoint or request/response schema. Deliverable 2 BAB 3.3 and `docs/api-contract/README.md` remain authoritative. The existing `POST /api/v1/ponds/{pondId}/readings` operation and all other documented routes behave as before.

## Storage

Each newly ingested measurement gets a `measurement_evidence` sidecar in the **same transaction** as the existing `readings`/`measurements` rows:

- `measurement_id` references the accepted, stored measurement and thereby its pond, source type, device ID or source identifier, server receipt time, and UTC-normalized recorded time.
- `record_kind=direct_input`: this is a request measurement, **not** a Kaggle CSV row or an aggregate produced by a research loader.
- `input_decimal_text` is the parsed decimal rendered as text. It is **not** a byte-for-byte representation of the submitted JSON.
- `submitted_timestamp_with_offset` is the parsed timestamp rendered with its original offset, not a verification of device clock accuracy. Original `Reading.recorded_at` remains UTC-normalized.
- `declared_unit_token` retains the accepted API unit string (`mg/L` for DO, `°C` for temperature, `ppt` for salinity, and null for pH). API unit validation only verifies schema conformance: **it does not establish correct physical sensor units**.
- `quality_status` is `simulated`, `observed_unverified` or `review_recommended`; `quality_signals` include `simulated_source` and/or the existing plausibility rejection reason, if present.
- `physical_unit_verification`, `clock_verification`, `calibration_verification`, and `sensor_provenance_verification` all remain `unverified`. Credentials and registered IDs provide access control and traceability, not proof of calibration or physical sensor readings.

Existing readings remain unchanged, and legacy records have no sidecar. **Do not backfill guesses** about historic units or calibration. Reading `validation_status` and alert logic are unaffected.

## Migrations and inspection

Before starting the updated backend with a persistent development database:

```powershell
# From the repository root, with the existing .env configured
# First stop any older running backend that could write concurrently
# docker compose stop backend

docker compose up -d db
docker compose run --rm backend alembic upgrade head
```

To inspect internal evidence, use an authorized database query, **not a new endpoint**:

```sql
SELECT r.pond_id, r.source_type, r.device_id, r.source_identifier,
       r.recorded_at, r.received_at, m.parameter_code, m.value, m.unit,
       e.input_decimal_text, e.submitted_timestamp_with_offset,
       e.quality_status, e.quality_signals, e.calibration_verification
FROM readings AS r
JOIN measurements AS m ON m.reading_id = r.id
LEFT JOIN measurement_evidence AS e ON e.measurement_id = m.id
ORDER BY r.received_at DESC
LIMIT 20;
```

The SQL query is a **development/debugging check**, not an application interface. Limit direct DB access to authorized team members. Existing API endpoints continue to serve their established contracts.

## Research and operational boundaries

- No changes to model training, inference, forecast eligibility, alerts, or aerator commands.
- Neither `observed_unverified` nor `valid` confirms true environmental safety or calibrated hardware.
- We intentionally do **not** apply the Kaggle/Pond 3 DO `5.08` finding or a fixed five-minute flatline rule to incoming IoT streams. Sampling rates and physical sensor characteristics must be established first.
- Use database migration and automated tests to demonstrate evidence persistence, without expanding the 18 business endpoints defined in Deliverable 2.
