# Nitrá HTTP telemetry simulator

This development-only simulator generates synthetic water-quality readings and submits them to the existing ingestion API. It does not read physical sensors, perform AI inference, or issue aerator commands. The backend rejects simulation sources outside `APP_ENV=development`.

For the integrated AI demonstration, use the [local scenario runner or hosted internal publisher](../../ai/demo/README.md) instead. **The examples below are restricted to an isolated local regression database.** They use P001 with `SIM-001` and may include salinity or short measurement intervals. Mixing these records into active demonstration history can invalidate forecasts and prevent scenario advancement. Do not target hosted P001 or P-HYBRID.

## Setup and execution

From the repository root in PowerShell, configure `.env` with `APP_ENV=development` and a random `NITRA_INGEST_API_KEY` of at least 16 characters rather than the example placeholder. Use the separate Compose project below to create an independent named database volume. Stop all demo workers and the main development containers before using the same localhost ports. Do not use this project name if it already belongs to a different application.

```powershell
docker compose stop
docker compose -p nitra-iot-regression up -d db backend
docker compose -p nitra-iot-regression exec backend alembic upgrade head
docker compose -p nitra-iot-regression exec backend python -m app.scripts.seed_demo
python -m pip install -r iot/simulator/requirements.txt

# Preview a payload without credentials or network access.
python -m iot.simulator.send_readings --dry-run

# Load the configured key without printing it.
$env:NITRA_SIMULATION_API_KEY = ((Get-Content .env | Where-Object { $_ -like 'NITRA_INGEST_API_KEY=*' } | Select-Object -First 1) -split '=', 2)[1]

# Send three synthetic readings at two-second intervals.
python -m iot.simulator.send_readings --mode normal --count 3 --interval-seconds 2
```

`NITRA_SIMULATION_API_KEY` is an environment variable for the sender process, not the backend configuration name. The backend uses the development fallback `NITRA_INGEST_API_KEY` if `NITRA_SIMULATION_API_KEYS_JSON` is empty. With a source-specific mapping, supply the corresponding key for `SIM-001` instead. Never put secrets in CLI arguments, Git, or screenshots. After the test, run `Remove-Item Env:NITRA_SIMULATION_API_KEY`.

## Sending modes

| `--mode` | Synthetic input | Expected response |
|---|---|---|
| `normal` (default) | Small variations in DO, pH, temperature and salinity | HTTP 201, `validationStatus=valid` |
| `low_do` | Low DO (approximately 2 mg/L), other parameters normal | HTTP 201, `valid`. An actual alert depends on the configured threshold |
| `partial` | DO and pH only | HTTP 201, `valid` |
| `invalid` | DO `-1`, outside the backend engineering range | HTTP 201, `invalid` intentionally |

Examples for the isolated regression database:

```powershell
python -m iot.simulator.send_readings --mode partial
python -m iot.simulator.send_readings --mode invalid
python -m iot.simulator.send_readings --mode low_do
python -m iot.simulator.send_readings --base-url http://localhost:8002 --pond-id P001 --source-id SIM-001 --count 5 --interval-seconds 60
```

Each outgoing reading uses its actual UTC send-time timestamp with an offset, not the static timestamp in `example_reading.json`. It always includes `sourceType=simulation` and `sourceIdentifier`, never `deviceId`. Deterministic variations are illustrative, not sensor estimates or a calibrated water-quality model.

## Failures and verification

- HTTP 401 indicates rejected authentication. Check the matching keys. HTTP 404 indicates a missing pond, 409 an inactive pond, and 422 a contract violation. Treat 503 as a failure.
- Only connection-establishment failures are retried within a limit (`--connect-retries`, default 2). After an ambiguous read/write timeout or a non-201 response, the simulator does not automatically repeat the POST because the ingestion endpoint has no idempotency key. Inspect history before manually resending.
- Check `readingId` and `validationStatus`. The invalid mode can store an invalid reading with HTTP 201. Storage success is not evidence of safe water quality.
- Inspect the dashboard or `GET /api/v1/ponds/P001/readings/latest` with a manager/operator bearer token. The ingestion key does not authorize history reads.
- A low-DO alert from this simulator is not evidence of physical detection.

## Testing

```powershell
python -m unittest discover -s iot/simulator/tests -v
python -m iot.simulator.send_readings --help
```

The unit tests use `httpx.MockTransport` without sending data to the backend. Physical hardware acceptance is separate.

## Inspect stored telemetry

Use `python -m iot.telemetry_preflight` with a monitoring bearer token. See the [IoT guide](../README.md) for login instructions, example commands and provenance limitations. Three synthetic POST requests two seconds apart do not meet the five-minute cadence. An unavailable result in this case is the intended safety behavior.

## Return to the integrated demonstration

Stop any legacy sender or Wokwi relay first. With the same root repository and `.env`, stop the isolated project and restart your normal development project:

```powershell
docker compose -p nitra-iot-regression down
docker compose up -d db backend frontend
```

This does not delete either project's database volume. Check the active backend URL before resuming the integrated demo worker. If the default ports were changed, adjust the sender's `--base-url` to match the isolated backend while testing.

For heuristic preview curves and separate HTTP regression scenarios, see [scenario-based simulation](SCENARIOS.md). For the hybrid pond's dedicated DO source, see [DO replay](DO_REPLAY.md).
