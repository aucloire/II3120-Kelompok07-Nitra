# Synthetic DO forecast integration

Nitrá can publish a trained synthetic-domain DO forecast to the existing prediction service in a local development environment. The model uses the latest twelve consecutive five-minute DO readings from `P-HYBRID` and `SIM-DO-001`, or from `P001` and `SIM-DEMO-001`. It predicts one value sixty minutes after the latest observation. Physical pH and temperature remain monitoring channels. Salinity has no demonstration model.

This integration does not create a new HTTP endpoint, predictive alert record, recommendation, or aerator command. The hybrid pond remains non-operational. The dashboard still needs an explicit presentation-mode change to display hybrid forecasts.

## Prerequisites

- Docker Desktop with Docker Compose, the repository cloned locally, and the development `.env` configured.
- A migrated local PostgreSQL database and the registered hybrid pond (`python -m app.scripts.seed_hybrid` in the backend container).
- The local `nitra-ai-research:local` image and a self-trained model in `ai/artifacts/demo-do-model`. Follow [model usage](README.md) for data generation and training. Do not use downloaded pickle or joblib files.

Run commands from the repository root in PowerShell. Add `NITRA_ENABLE_DEMO_FORECASTS=1` to the local `.env` file. Do not commit that file. This opt-in only works when `APP_ENV=development`.

```powershell
docker compose up -d db backend
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed_hybrid
docker compose up -d --force-recreate backend
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml build demo-ai
```

The worker reuses the local training image so the model library versions match. It mounts the repository read-only and calls the backend's `record_prediction()` service. The worker is not a public HTTP service.

## Publish a forecast

Supply twelve valid synthetic readings through the existing ingestion API at five-minute intervals. Each must have ingestion evidence, the declared unit `mg/L`, and the registered synthetic source. The latest observation must be recent. The worker must compute within sixty seconds of that observation to retain the existing generation-time and horizon contract. Do not use the five-second accelerated replay as five-minute model history. For a fully synthetic presentation before physical hardware is ready, use the [demo history guide](DEMO_HISTORY.md).

```powershell
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml run --rm demo-ai `
  python -m app.scripts.run_demo_forecast --trusted-local-artifacts
```

For continuous local demonstration inference, run:

```powershell
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml run --rm demo-ai `
  python -m app.scripts.run_demo_forecast --trusted-local-artifacts --watch
```

Stop the worker with Ctrl+C. It checks the stored history every ten seconds. A successful run prints `published` and the prediction ID. `already_published` means the same model artifact and source observation already have a stored forecast. `unavailable` means the current history or artifact failed validation. A one-time unavailable result is printed without creating a prediction. The forecast is readable through `GET /api/v1/ponds/P-HYBRID/predictions/latest` using an authorized monitoring account. `modelVersion` includes the first twelve hexadecimal characters of the artifact SHA-256 digest. `generatedAt` is the inference time and `targetAt` is sixty minutes after the last observed reading. The existing one-minute horizon tolerance accommodates ingestion and computation latency.

If the source history changes, becomes stale, or the feature is disabled, the existing prediction endpoint returns unavailable instead of serving a superseded numeric forecast. The original database records are retained. The API does not load or recheck the artifact file on each GET. A previously stored forecast can remain visible while its original input is still current if the worker subsequently loses access to the artifact. Risk status is based on configured demonstration thresholds and is not an operational safety assessment. Removing `NITRA_ENABLE_DEMO_FORECASTS=1` and recreating the backend disables numerical hybrid forecasts.

## Tests

The ordinary backend test suite checks the history and persistence contract without loading an ML artifact. The optional real-artifact test requires the trusted model generated locally using the documented training command.

```powershell
docker compose run --rm backend python -m pytest -q tests/test_demo_forecast.py
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml run --rm `
  -e NITRA_DEMO_TEST_MODEL_DIR=/workspace/ai/artifacts/demo-do-model demo-ai `
  python -m pytest -q backend/tests/test_demo_forecast.py
```

Both commands use isolated SQLite databases for the tests, not the demo PostgreSQL database. The first command skips the optional artifact test. The second should execute it. Run the complete backend suite and lint before merging.

| ID | Test case | Input or precondition | Expected result |
|---|---|---|---|
| AI-INT-01 | Persist and retrieve | Twelve valid synthetic readings and a configured threshold | DO forecast and test risk returned, all other parameters unavailable |
| AI-INT-02 | Insufficient history | Eleven readings | Rejected without a forecast |
| AI-INT-03 | Accelerated cadence | Five-second readings | Rejected |
| AI-INT-04 | Stale origin | Latest reading older than five minutes | Rejected |
| AI-INT-05 | Mixed source | Different synthetic source identifier | Rejected |
| AI-INT-06 | Missing evidence | Legacy reading without provenance | Rejected |
| AI-INT-07 | Invalid measurement | Invalid latest reading | Rejected |
| AI-INT-08 | Duplicate timestamp | Two readings on one nominal interval | Rejected |
| AI-INT-09 | Superseded forecast | New invalid reading after a stored prediction | Existing record retained, numeric API output unavailable |
| AI-INT-10 | Disabled or production environment | Remove opt-in or change APP_ENV | Numeric hybrid forecast unavailable |
| AI-INT-11 | Scope enforcement | Unregistered pond/source pair or non-demo model version | Publication rejected |
| AI-INT-12 | Trained model round trip | Self-trained artifact and twelve valid readings | Numerical model output stored and retrieved, repeated publication does not duplicate the prediction |

Record the actual result, execution date, commit, test environment and evidence from each run. A passing synthetic test does not establish physical-pond forecast accuracy.
