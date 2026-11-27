# Software demonstration: AI, monitoring and human-authorized control

This guide runs the application using trained synthetic models and the real backend, without physical sensors. P001 is the software demonstration pond. The separate P-HYBRID pond remains reserved for physical pH and temperature readings with synthetic DO. Neither model accuracy nor physical equipment effectiveness is established by this demonstration.

## Contents

- [Train the models](#train-the-models)
- [Model design and evaluation](#model-design-and-evaluation)
- [Configure local services](#configure-local-services)
- [Seed measurements and publish predictions](#seed-measurements-and-publish-predictions)
- [Run interactive telemetry](#run-interactive-telemetry)
- [Review predicted risk and assign a field check](#review-predicted-risk-and-assign-a-field-check)
- [Simulate aeration and evaluate a treatment](#simulate-aeration-and-evaluate-a-treatment)
- [Hybrid pond and offline inference](#hybrid-pond-and-offline-inference)
- [Input and publication contract](#input-and-publication-contract)
- [Troubleshooting](#troubleshooting)
- [Hosted prototype](#hosted-prototype)

For verification, use the [central AI demonstration test guide](../../docs/test-cases/ai-demonstration.md). For historical field dataset research, see the [research guide](../forecasting/README.md).

## Hosted prototype

The hosted application extends prototype accessibility beyond the local academic demonstration. It uses the existing FastAPI backend, React dashboard and PostgreSQL database without a continuous worker or browser-side mock values. Authenticated, visible browser sessions request `POST /api/v1/demo/tick`. Database locks serialize publishers, append due observations and advance existing human-authorized software commands. Without active requests, telemetry does not advance continuously. Catch-up is bounded to twelve observations, and extended inactivity may leave a visible gap. The `/demo-control` page and `GET` or `PATCH /api/v1/demo/control` require an allowlisted account ID. Ordinary business permissions are unchanged. See the [frontend guide](../../frontend/README.md) for presenter access.

### Export deployment models

Use the existing trusted local joblib artifacts and the training image. Do not download or load untrusted joblib files.

```powershell
$repo = (Get-Location).Path
docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace `
  nitra-ai-research:local python -m unittest ai.demo.tests.test_export_hosted -v
docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace `
  nitra-ai-research:local python -m ai.demo.export_hosted --trusted-local-artifacts
```

The exporter validates the source manifests, checksums and numerical parity against the original models. The intentional Git-tracked deployment assets are `backend/app/demo_models/do.json`, `ph.json` and `temperature.json`. They contain learned tree structures and source model metadata, not raw datasets or executable serialized objects. The exporter enforces a 12 MB limit per model. The reported export contained 5,277,141 bytes in total with zero absolute delta error across 12,736 tested inputs. This establishes tested numerical parity, not physical forecasting accuracy. Preserve the original artifact SHA-256 values in the exported metadata and keep raw training data and joblib files out of Git.

### Local hosted verification

Use a new Compose project and isolated database. The ordinary development environment and local worker commands in later sections remain supported separately.

```powershell
$env:POSTGRES_DB = "nitra_demo_local"
$env:FRONTEND_PORT = "5176"
$env:BACKEND_PORT = "8004"
$env:DB_PORT = "5436"
$env:VITE_API_BASE_URL = "http://localhost:8004/api/v1"
$dc = @("-p", "nitra-hosted-demo", "-f", "docker-compose.yml", "-f", "ai/demo/compose.hosted.yml")
docker compose @dc up -d --build db backend
docker compose @dc exec -T backend python -m alembic upgrade head
docker compose @dc exec -T backend python -m alembic check
docker compose @dc exec -T backend python -m app.scripts.initialize_hosted_demo --confirm-clean-demo-database
```

The initializer registers both ponds and seeds 2,016 five-minute P001 reading batches containing 6,048 synthetic measurements with provenance. Repeat initialization is non-destructive. An incompatible database is rejected. Use `python -m app.scripts.create_user --username <username> --role manager` or `--role operator` within the backend container to create accounts interactively. Set `NITRA_DEMO_PRESENTER_USER_IDS` to the designated account UUID, recreate the backend and start the frontend using `docker compose @dc up -d frontend`. Open `http://localhost:5176` or `/demo-control` with the appropriate authenticated account. Never publish credentials or tokens.

### Hosted configuration

The optional hosted environment uses Cloudflare Pages for the frontend, Vercel for the backend and Neon PostgreSQL for persistence. Apply migrations and initialize the dedicated `nitra_demo_release` database before enabling hosted execution. Preserve the earlier database and deployment configuration for rollback. Database initialization is an explicit administrative operation, not part of startup. See the [database administration guide](../../backend/migrations/README.md#additional-hosted-environment) for direct and pooled connections. Configure production and preview separately.

| Setting | Hosted release |
|---|---|
| `APP_ENV` | `production` |
| `DATABASE_URL` | Private connection to the clean release database |
| `NITRA_HOSTED_DEMO_DATABASE` | `nitra_demo_release` |
| `NITRA_ENABLE_HOSTED_DEMO` | `1` |
| `NITRA_ENABLE_DEMO_FORECASTS` | `0` |
| `NITRA_ENABLE_HOSTED_HYBRID_DO` | `1` for hosted synthetic hybrid DO |
| `NITRA_DEMO_PRESENTER_USER_IDS` | Comma-separated authorized account UUIDs |
| `VITE_HOSTED_DEMO` | `true` |
| `VITE_DEMO_MODE` | `false` |
| `VITE_API_BASE_URL` | Existing HTTPS API URL |

Retain secure JWT configuration, exact HTTPS CORS origins and device-specific credentials. Do not expose backend secrets in frontend variables. Disable preview deployments or configure an independent preview database and credentials before pushing a branch. Merely disabling hosted simulation does not disable ordinary authenticated write endpoints. If hosted preview simulation is enabled, its database name must begin with `nitra_demo_preview_`. Do not run local scenario, forecast, hybrid DO or aerator workers against the hosted database.

P001 accepts only the reserved hosted synthetic publisher and uses fresh, compatible 12-observation history for one-hour prediction. Hold continues emitting new observations. Pause stops telemetry and does not backfill the explicit pause interval. After a gap, a new compatible history may be needed before forecasts return. P-HYBRID retains separately authenticated physical pH and temperature and optional synthetic DO, with no operational AI or aerator. No salinity, physical actuator verification or causal aeration effect is claimed. Use the [verification guide](../../docs/test-cases/ai-demonstration.md#hosted-prototype-verification) for acceptance evidence.

## Train the models

Run commands from the repository root in Windows PowerShell. Docker Desktop must be running. Build the shared image once and use the same image for training and publishing. No database or devices are needed for training.

```powershell
docker build -f ai/Dockerfile.research -t nitra-ai-research:local .
$repo = (Get-Location).Path

docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace nitra-ai-research:local python -m ai.demo.generate_data --example-history ai/artifacts/demo-do-data/example-history.json

docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace nitra-ai-research:local python -m ai.demo.train

docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace nitra-ai-research:local python -m ai.demo.auxiliary
```

The DO generator creates `ai/artifacts/demo-do-data/trajectories.csv` and a separate offline example. The DO training command writes `ai/artifacts/demo-do-model/model.joblib` and `manifest.json`. Auxiliary training produces separate `ph/` and `temperature/` folders under `ai/artifacts/demo-aux-models/`, each containing `trajectories.json`, `model.joblib` and `manifest.json`.

The commands print validation and test results and refuse to overwrite existing training data or nonempty model directories. Reuse compatible artifacts when available. For new DO experiments, use distinct `--output`, `--example-history`, `--input` and `--output-dir` paths. For one auxiliary model use `--parameter PH` or `--parameter TEMPERATURE`, and use `--output-root` for a new artifact root. Pass custom paths using `--model-dir` or `--aux-model-root` on the local publisher. Keep generated training data and joblib files outside Git. Only the explicitly validated JSON deployment exports are tracked.

For a Python-only workflow, create the virtual environment described in the [AI overview](../README.md) and run the same `python -m ai.demo.*` commands directly. Training and inference must use matching NumPy and scikit-learn versions. Use `--trusted-local-artifacts` only for your own locally trained artifacts because joblib uses pickle-based serialization. A checksum verifies file integrity, not trust.

## Model design and evaluation

Each model uses 60 independently generated artificial 24-hour trajectories at a nominal five-minute interval (288 samples per scenario). The DO generator `synthetic-do-v1` includes variable declining, stable and recovering regimes, noise and periodic variation. The training loader verifies the DO data against the generator. pH and temperature each have independent artificial trajectories. The presentation history and replay CSV are not training or selection inputs.

| Partition | Independent scenarios per parameter | Forecast windows per parameter | Purpose |
|---|---:|---:|---|
| Training | 36 | 9,540 | Fit candidate models |
| Validation | 12 | 3,180 | Select by validation MAE |
| Test | 12 | 3,180 | Evaluate the selected refitted model |

Each window has 12 observations covering 55 elapsed minutes. The target is exactly 60 minutes after the origin. Windows never cross scenarios. The models predict a change from the current value using the 12 newest-first lags, mean, range, 15-minute change, 55-minute change and least-squares slope. Ridge uses scaled inputs with alpha 10. Random Forest uses 80 trees, maximum depth 12, minimum leaf size 8 and a fixed seed. Compare persistence (latest observation), Ridge and Random Forest on validation MAE. A learned model must outperform persistence on validation to be exported. Refit the winner on training plus validation and score on the held-out scenarios. The manifest records metrics, model/feature versions, dataset and artifact SHA-256 and library versions.

Reference validation MAE on artificial scenarios:

| Parameter | Persistence | Ridge | Random Forest | Selected model |
|---|---:|---:|---:|---|
| DO (mg/L) | 0.6310 | 0.3589 | 0.2623 | Random Forest |
| pH | 0.1358 | 0.0697 | 0.0530 | Random Forest |
| Temperature (°C) | 0.4973 | 0.2810 | 0.2266 | Random Forest |

Held-out test results for the selected models:

| Parameter | Persistence MAE | Model MAE | Persistence RMSE | Model RMSE | MAE improvement |
|---|---:|---:|---:|---:|---:|
| DO (mg/L) | 0.5897 | 0.2371 | 0.7156 | 0.3765 | 59.79% |
| pH | 0.1254 | 0.0514 | 0.1576 | 0.0823 | 59.01% |
| Temperature (°C) | 0.4947 | 0.1946 | 0.6384 | 0.3116 | 60.67% |

The DO reference is a reported local Docker training run. The auxiliary reference is a training run with NumPy 2.3.5 and scikit-learn 1.8.0. Reproduce metrics from the original manifests rather than assuming byte-identical models across library versions. All values describe synthetic generator performance. Independent synthetic scenarios are not independent physical ponds. The local scenario runner holds pH and temperature constant, whereas the hosted publisher varies all three synthetic channels. Neither demonstration represents an independent physical validation dataset.

## Configure local services

The following sections describe the local worker environment, distinct from hosted simulation. Use the [root setup guide](../../README.md) to configure local `.env` and authentication. Set `APP_ENV=development`, `NITRA_ENABLE_DEMO_FORECASTS=1` and keep `NITRA_ENABLE_HOSTED_DEMO` disabled. Disable frontend mock mode. Keep credentials outside Git. Reserve P001 for the synthetic demonstration and the unconnected software aerator. Physical-source history is incompatible with this workflow.

```powershell
docker compose up -d db backend frontend
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed_demo
docker compose up -d --force-recreate backend
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml build demo-ai
```

The `demo-ai` service is defined in the additional Compose file and mounts the repository read-only. Its image extends `nitra-ai-research:local`, retaining model dependency compatibility. It is a local worker, not a public HTTP service. If manager and operator accounts do not exist, create them with interactive passwords:

```powershell
docker compose exec backend python -m app.scripts.create_user --username demo-manager --role manager
docker compose exec backend python -m app.scripts.create_user --username demo-operator --role operator
```

### Preserve a purely synthetic P001 history

Do not record manual observations in P001 when preparing the software aerator demonstration. The forecast runner requires compatible latest input windows, whereas the software aerator rejects **any** non-simulation reading in P001, even an older manual observation. Reseeding can restore a compatible forecast window after enough time has elapsed, but cannot remove this controller restriction. Preserve the original records and use a separate local Compose project if needed. Never delete, relabel or retimestamp measurements to bypass provenance checks.

Stop the original project and all telemetry publishers before reusing its host ports. In each new command, add `-p nitra-final-e2e` immediately after `docker compose` (including commands using both Compose files). An unused project name creates separate database and dependency volumes while reusing source code and trusted model artifacts. Initialize migrations, seed the demo pond, create accounts and build the worker as above. Do not use `down -v`. Seed `low` for actual-alert evaluation; select a later synthetic reading for recheck instead of entering a manual observation. Return to the original project explicitly after stopping the isolated environment. See the [verification record](../../docs/test-cases/optimization-verification.md).

## Seed measurements and publish predictions

Stop other P001 publishers before seeding. The combined command appends up to 73 synthetic observations spanning six hours at five-minute intervals (219 individual measurements), adds missing illustrative thresholds and pond context without replacing existing settings, then publishes forecasts. All measurements use `simulation` / `SIM-DEMO-001` with no device ID.

```powershell
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml run --rm demo-ai `
  python -m app.scripts.run_demo_forecast --pond-id P001 `
    --seed-demo-history declining `
    --aux-model-root ai/artifacts/demo-aux-models `
    --trusted-local-artifacts
```

Expect `seeded` or `already_seeded`, then separate forecast statuses for DO, PH and TEMPERATURE. A successful forecast is `published` or `already_published`, with a numeric value, a prediction ID, model identity and `deploymentEligible=false`. Use the same command without `--seed-demo-history` to publish from existing fresh history. Omit `--aux-model-root` for DO-only inference. Add `--watch` to the forecast command to check every ten seconds without creating measurements.

The `declining` seed ends at DO 4.8 mg/L. At the illustrative minimum 4.0 mg/L, the locally trained Random Forest forecast is approximately 3.8 mg/L. Use `--seed-demo-history low` instead on an eligible window to end at 3.8 mg/L and produce an actual measurement warning. Existing thresholds and a reused seed may change the result. All thresholds are technical examples, not biological guidance. Open `http://localhost:5174`, sign in and select P001. Confirm the readings are simulated, forecasts are demonstration forecasts and salinity is unavailable.

The seeder never deletes or overwrites readings. Repeated invocation within sixty seconds of a compatible latest observation reuses the origin. Otherwise it appends only later timestamps and requires room for twelve new observations. If overlapping history prevents seeding, continue with the scenario runner or wait until the newest reading is more than 55 minutes old. A separate empty local development database is another option. Never retimestamp or delete existing observations to force publication.

## Run interactive telemetry

Use one runner for P001. The runner writes only elapsed five-minute grid observations and immediately publishes compatible forecasts for each selected model. Start with `hold`, `decline` or `recover` depending on the demonstration:

```powershell
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml run --rm demo-ai `
  python -m app.scripts.run_demo_scenario `
    --mode decline `
    --aux-model-root ai/artifacts/demo-aux-models `
    --trusted-local-artifacts --watch
```

| Mode | DO behavior per new observation | pH and temperature |
|---|---|---|
| `hold` | Retains latest value | Retain latest synthetic values |
| `decline` | Decreases by 0.3 mg/L toward 2.8 mg/L | Retain latest synthetic values |
| `recover` | Increases by 0.4 mg/L toward 6.2 mg/L | Retain latest synthetic values |

The polling interval is two seconds, not the measurement interval. `waiting` means no grid interval is due. `advanced` reports the new reading and next grid time. `waiting_for_next_origin` means the current observation is too old for new publication. `published` and `already_published` refer to the forecast, not sensor connectivity. `unavailable` includes the reason. Remove `--watch` for a single invocation. Stop with Ctrl+C and restart with another mode to change the scenario. Keep the auxiliary flag to continue all three forecasts.

If two or more grid intervals have elapsed, the runner requests explicit `--catch-up`. Add it to the same command only when needed. Missed intervals use the previous value and the selected mode applies to the newest elapsed origin. Catch-up is restricted to 72 intervals (six hours) and never overwrites records or invents historical transmissions. It does not publish retroactive forecasts. After a longer interruption, use an eligible seed window. Stopping the runner does not delete measurements. A forecast becomes unavailable when its original history is stale (normally five minutes after origin), even though its target is one hour after origin.

## Review predicted risk and assign a field check

With a declining seed, the current DO may be normal while the numerical forecast crosses the threshold. As manager, review the DO metric, trend, predicted-risk notification and recommendation. Select **Assign Field Check**, choose an active operator and link the predictive DO alert. As operator, open the assigned task, record the performed time and complete it. As manager, review the completed treatment and notification. A predictive alert has no measured before-treatment baseline, so the evaluation remains unavailable even when the task is completed.

| Existing interface | Behavior |
|---|---|
| `GET /api/v1/ponds/{pondId}/predictions/latest` | Persisted numerical result and risk per parameter |
| `GET /api/v1/ponds/{pondId}/alerts?type=predictive&status=active` | Current DO predictive warning when applicable |
| `GET /api/v1/ponds/{pondId}/recommendations` | Linked field check and manual aeration-review recommendations |
| Treatment and notification interfaces | Existing role workflow with linked alert IDs |

A DO prediction and new predictive warning are written in one transaction. The alert refers to the original synthetic source reading, forecast target and evaluated threshold snapshot, not a fabricated observed value. Repeated publication of the same origin is idempotent. A new warning origin can create a new notification. An actual threshold violation takes precedence to avoid duplicate recommendations. A normal, expired, incompatible or superseded forecast no longer produces a current predictive recommendation. Read interfaces project obsolete warnings as resolved without writing on GET. The next successful publication reconciles the stored state. A projected status can change if opt-in or threshold is restored before reconciliation. Resolved means the warning is no longer current, not that the pond has recovered. Persisted predictive alerts and aerator decision support are DO-specific. pH and temperature have numerical forecasts and threshold assessments only.

## Simulate aeration and evaluate a treatment

The standalone software controller described here is restricted to local development. Hosted mode advances authorized commands internally through authenticated ticks. Both mechanisms use the reserved P001 / AER-001, require explicit authorization and reject physical, verified, connected or incompatible equipment or history. Before the first local run the aerator must retain `Aerator Demo (unconnected)` or the compatible software simulator identity. The controller never creates commands or modifies measurements or treatment status.

In a separate PowerShell terminal with the backend running:

```powershell
docker compose exec backend python -m app.scripts.run_demo_aerator `
  --confirm-simulation --watch
```

The controller checks every two seconds. `idle` is normal before a human command. Either authenticated manager or operator can request ON/OFF in the existing confirmation dialog with a reason. The queued command progresses to dispatched and executed. The dashboard may skip the intermediate status between refreshes. Expired commands remain expired. The API reports `confirmationLevel=controller_reported`, `connectionStatus=disconnected` and `physicalStateVerified=false`. A software-reported ON/OFF state is not physical confirmation. Ctrl+C stops processing without automatically changing the last state or sending OFF.

To evaluate a treatment, use an **actual** low synthetic DO warning (the `low` seed or the `decline` runner). Stop decline, assign a field check linked to the actual alert, authorize the ON command and confirm software execution. The operator records the performed time and completes the field check, with or without a recheck yet. Restart the telemetry runner in `recover` mode. Select a valid synthetic DO recheck reading recorded at or after the treatment time and later than the actual alert baseline. Link it in the treatment details even if the action is already completed. Review before/after values and the evaluation as manager. The result is `improved` when distance outside the alert's original threshold decreases, `unchanged` or `worsened` otherwise. For example, a baseline of 3.93 mg/L followed by 4.20 mg/L at a 4.0 mg/L minimum is improved. The baseline is the alert's original measurement, not necessarily the latest low value. With no valid baseline or recheck, evaluation is unavailable. Do not fabricate manual sensor readings.

Recovery is presenter-controlled and never caused automatically by the command. Manually request OFF after the scenario and check its acknowledgement before stopping the controller. The simulated sequence demonstrates API, audit and decision-support behavior, not aerator effectiveness. For short presentations start from an eligible low or declining seed rather than accelerating the time grid. A forecast can still indicate declining risk after the first recovery reading because it uses the preceding 12 inputs.

## Hybrid pond and offline inference

The hybrid pond is a separate hardware integration environment. It preserves physical sensor provenance and separates acquisition and calibration from the repeatable synthetic AI workflow. Its hosted DO publisher is independent of physical inputs and supplies no operational forecasts or aerator controls. The following commands describe the separate local development compatibility workflow:

```powershell
docker compose exec backend python -m app.scripts.seed_hybrid
```

Use the [IoT guide](../../iot/README.md) to supply nominal five-minute DO measurements from `SIM-DO-001`, alongside actual registered ESP32 pH and temperature when available. Do not seed software-only pH or temperature into P-HYBRID. For a trusted current hybrid history, the backend DO publisher uses the default pond:

```powershell
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml run --rm demo-ai `
  python -m app.scripts.run_demo_forecast --pond-id P-HYBRID --trusted-local-artifacts --watch
```

The local development hybrid DO forecast can be read through the existing prediction API. The hybrid dashboard intentionally suppresses forecasts and aerator control in both operating modes. The hosted hybrid publisher does not publish predictions. Auxiliary models are restricted to P001, never physical readings. No physical aerator is registered for the hybrid pond. Accelerated five-second IoT replay exercises ingestion but is incompatible with the forecasting time grid.

The independent offline example does not require a database or device:

```powershell
$repo = (Get-Location).Path
docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace nitra-ai-research:local python -m ai.demo.inference --history ai/artifacts/demo-do-data/example-history.json --trusted-local-artifacts --as-of-latest
```

`--as-of-latest` or explicit `--as-of` is for offline replay only. Without either option use the real clock. The output contains `status: demonstration_forecast`, `predictedValue`, `sourceReadingId`, `asOf`, `inferredAt`, `targetAt`, `horizonMinutes: 60`, `deploymentEligible: false` and `writesPerformed: false`. Example reading IDs are not database records. Never persist example predictions as live forecasts.

## Input and publication contract

The history input has `pondId` and exactly 12 oldest-first readings. All rows must have distinct nonempty `readingId`, timezone-aware `recordedAt`, matching `parameterCode`, numeric finite `value`, explicit `unit`, `deviceId: null`, `sourceType: simulation`, matching `sourceIdentifier` and `validationStatus: valid`. DO uses mg/L and values 0–40. pH uses null unit and 0–14. Temperature uses °C and 0–40 for the auxiliary feature domain. These are engineering/model bounds, not safe limits. The backend checks ingestion evidence and does not silently skip invalid or mixed latest rows.

The nominal interval is 300 seconds with 30-second tolerance between adjacent readings and relative to the final origin. The latest reading must be at most five minutes old and not in the future. The target is exactly 60 minutes after the origin. Local inference records `asOf` and `inferredAt`. The backend generation timestamp must be within 60 seconds of the origin, allowing the existing horizon tolerance. No interpolation, clipping, future data or incompatible artifact loading is allowed. Model versions include the first twelve hexadecimal characters of the source artifact SHA-256. Publication deduplicates the same model and source reading. Local auxiliary publishers use separate transactions, while hosted publication uses independent savepoints. The read interface verifies current history and model versions without loading an artifact on every GET. A previously stored result may remain visible while its source history is current. To disable the local worker path, remove `NITRA_ENABLE_DEMO_FORECASTS=1` and recreate the backend. Hosted simulation is independently controlled by `NITRA_ENABLE_HOSTED_DEMO` and the supporting routes documented in the [API guide](../../docs/api-contract/README.md#supporting-hosted-simulation-interfaces).

## Troubleshooting

| Symptom | Resolution |
|---|---|
| `no such service: demo-ai` | Include both Compose files. Run `docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml config --services` to confirm. |
| Existing data or artifact directory | Reuse compatible artifacts or choose unused paths. Never overwrite to bypass safeguards. |
| Missing or incompatible artifact | Train in the same AI image, check the expected path and manifest. Never bypass the checksum or trust requirement. |
| `unavailable` or `waiting_for_next_origin` | Read the reason, verify opt-in, source and time grid. Let the runner reach a fresh observation. |
| Multiple elapsed intervals | Add `--catch-up` on explicit request. Reseed only an eligible window after a long gap. |
| Forecast remains unavailable after a new reading | Check unit, provenance, model version and exact parameter. Check the local artifact and enabled development environment. |
| No predicted warning | Inspect current history, numerical forecast and existing threshold. A warning is not guaranteed for every trajectory. |
| Command remains queued | Start the software controller, inspect its logs and expiration. Submit a new human-authorized command if the old one expired. |
| Evaluation unavailable | Link an actual alert and a valid later recheck. Predictive-only tasks do not establish impact. |

Capture model manifests, publisher output, dashboard screenshots, command IDs and treatment evidence using the [test guide](../../docs/test-cases/ai-demonstration.md).
