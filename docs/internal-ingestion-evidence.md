# Internal measurement provenance for the Nitrá prototype

The measurement evidence table records internal source provenance without changing the business request and response schemas. The II3120 Project Report and [API contract](api-contract/README.md) remain authoritative. The same evidence mechanism supports external ingestion and the internal hosted publisher.

## Storage

Each newly stored measurement receives a `measurement_evidence` sidecar in the **same transaction** as the existing `readings`/`measurements` rows:

- `measurement_id` references the accepted, stored measurement and thereby its pond, source type, device ID or source identifier, server receipt time, and UTC-normalized recorded time.
- `record_kind=direct_input`: this represents an application measurement input, including an internal synthetic payload. It is not a Kaggle CSV row or a research aggregate.
- `input_decimal_text` is the parsed decimal rendered as text. It is **not** a byte-for-byte representation of the submitted JSON.
- `submitted_timestamp_with_offset` is the parsed timestamp rendered with its original offset, not a verification of device clock accuracy. Original `Reading.recorded_at` remains UTC-normalized.
- `declared_unit_token` retains the accepted API unit string (`mg/L` for DO, `°C` for temperature, `ppt` for salinity, and null for pH). API unit validation only verifies schema conformance: **it does not establish correct physical sensor units**.
- `quality_status` is `simulated`, `observed_unverified` or `review_recommended`. `quality_signals` include `simulated_source` and/or the existing plausibility rejection reason, if present.
- `physical_unit_verification`, `clock_verification`, `calibration_verification`, and `sensor_provenance_verification` all remain `unverified`. Credentials and registered IDs provide access control and traceability, not proof of calibration or physical sensor readings.

Existing readings remain unchanged, and legacy records may have no sidecar. Do not backfill assumptions about historic units or calibration. Evidence supplements measurement validation and threshold assessment.

## Hosted initialization and publication

The release initializer creates historical P001 batches with `source_type=simulation` and `source_identifier=SIM-DEMO-001`. Each synthetic measurement receives its own evidence row. The initializer checks engineering plausibility and writes the historical batches within the initialization transaction, then uses the standard ingestion service to evaluate the final observation. Subsequent hosted publication uses the standard ingestion service. The hybrid internal DO publisher uses `SIM-DO-001` independently of the physical sensor channels. Synthetic evidence remains marked as simulated and does not establish physical measurement provenance. See the [database guide](../backend/migrations/README.md).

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

The SQL query is an authorized administrative inspection, not an application interface. Limit direct DB access to authorized team members. Existing API endpoints continue to serve their established contracts.

## Research and operational boundaries

- Evidence records complement the source and validity checks used by inference and alerts. They do not independently certify model eligibility or physical aerator state.
- Neither `observed_unverified` nor `valid` confirms true environmental safety or calibrated hardware.
- We intentionally do **not** apply the Kaggle/Pond 3 DO `5.08` finding or a fixed five-minute flatline rule to incoming IoT streams. Sampling rates and physical sensor characteristics must be established first.
- Use database migration and automated tests to demonstrate evidence persistence, without expanding the 18 business endpoints defined in the II3120 Project Report.
