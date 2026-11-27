# Nitrá integration contracts

FastAPI/OpenAPI and the [documented business API contract](api-contract/README.md) define the actual endpoints and schemas, following the II3120 Project Report. This guide describes module integration without authorizing changes to the business interfaces.

## AI to backend

- The contract covers `DO`, `PH`, `TEMPERATURE` and `SALINITY`, with units `mg/L`, null, `°C` and `ppt`. The demonstration forecast scope comprises DO, pH and temperature.
- A model handoff records data origin and license, preprocessing, split design, validation and test MAE/RMSE against persistence, version, artifact checksum, horizon, feature schema and library versions. Historical research artifacts remain offline.
- Synthetic demonstration models use 12 valid consecutive timezone-aware readings at a nominal five-minute interval with a 30-second tolerance and a 60-minute horizon. History must satisfy source, unit and freshness checks per parameter. The latest observation must be no more than five minutes old. Hosted publication uses a window of 60 seconds from the forecast origin.
- Local workers use trusted model artifacts with explicit development opt-in. Hosted inference uses the trained Random Forest JSON representation in `backend/app/services/model_inference.py`, with the shared feature definition. The `deploymentEligible=false` metadata limits operational use on physical ponds. It does not prevent controlled synthetic demonstration inference.
- Both publishers use the internal `record_prediction()` service with pond identity, parameter, numeric prediction, generated and target times, horizon, model version and valid source reading ID. Historical experiments do not write to the application database.
- `GET /api/v1/ponds/{pondId}/predictions/latest` returns independently available results and null/unavailable for incompatible or missing predictions. Persisted predictive warnings and related decision support are DO-specific. Demonstration thresholds are not biological guidance. See the [AI guide](../ai/README.md).

P001 provides a controlled domain for synthetic AI evaluation. P-HYBRID provides an independent sensor integration environment with synthetic DO and physical pH and temperature channels. The hosted hybrid publisher does not generate AI predictions. Physical inputs are never relabeled to satisfy synthetic forecast eligibility.

## IoT to backend

- `POST /api/v1/ponds/{pondId}/readings` accepts JSON with the authorized source identity and `X-Device-Key` for device ingestion.
- `simulation` requires `sourceIdentifier`. `iot` requires a registered `deviceId`. P001 uses `SIM-DEMO-001`. P-HYBRID reserves physical pH and temperature for `SEN-HYBRID-001` and synthetic DO for `SIM-DO-001`.
- `recordedAt` includes the original timezone offset. `measurements` contains 1–4 unique parameters with the correct units. `iot/simulator/example_reading.json` illustrates synthetic values with a static timestamp, not live evidence.
- HTTP 201 returns `readingId`, `receivedAt` and `validationStatus`. Successful storage is not proof of measurement validity. Failed requests are recorded according to the observed outcome. Credentials are excluded from logs.

External synthetic ingestion is restricted to development. In hosted mode, P001 uses the internal publisher and P-HYBRID may use an independent internal DO publisher. The ESP32 firmware reference is scoped to private-network HTTP integration. Public API access requires HTTPS and separate device transport verification. See the [IoT guide](../iot/README.md).

## Frontend to backend

- Authenticate through `POST /api/v1/auth/login` and use `Authorization: Bearer ...`. Shared manager/device keys and JWT signing secrets belong on the server, not in JavaScript or Vite variables.
- Use existing business interfaces and role checks. Display loading, errors, missing or stale data, synthetic sources and unavailable forecasts explicitly. Application verification uses the actual backend rather than frontend mock mode.
- In the hosted environment, active browser sessions request `POST /api/v1/demo/tick` and use the returned `nextPollMs`. The `/demo-control` page uses the supporting control interface, protected by an additional account-ID allowlist. All authorized presenters share the same persistent P001 scenario state.
- A human-authorized aerator request returns `202` and `queued`, not a physical ON/OFF confirmation. The software controller reports `controller_reported` with disconnected physical connection and `physicalStateVerified=false`. Neither the model nor controller automatically changes the synthetic recovery scenario.
- The default local API base is `http://localhost:8002/api/v1`. The additional hosted environment uses the HTTPS backend URL configured through `VITE_API_BASE_URL`.

## Verification and contribution

Record case ID, source commit, environment, input, expected and actual results, status and evidence. Separate model research, synthetic application demonstration, PostgreSQL acceptance, software controller and physical hardware verification. Existing business test cases remain relevant, with supplementary checks for hosted execution. See the [verification guide](test-cases/README.md).

Contributors work on feature branches, maintain module tests and attach executed evidence to pull requests. Review changes with the lead developer before merging to `main`. Coordinate changes to backend contracts, database migrations and shared files. Do not introduce new public interfaces without approval.
