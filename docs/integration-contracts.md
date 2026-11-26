# Nitrá integration contracts

FastAPI/OpenAPI and the [documented business API contract](api-contract/README.md) define the actual endpoints and schemas. This guide describes how the modules work together. It is not authorization to change a public interface.

## AI to backend

- The contract covers `DO`, `PH`, `TEMPERATURE` and `SALINITY`, with units `mg/L`, null, `°C` and `ppt`. Salinity remains unavailable in the current prototype.
- A model handoff records data origin and license, preprocessing, split design, validation and test MAE/RMSE against persistence, version, artifact checksum, horizon, feature schema and library versions. The historical research artifacts remain offline.
- Synthetic demonstration models use 12 valid, consecutive, timezone-aware five-minute readings and a 60-minute horizon. The publisher requires development opt-in, trusted local artifacts and verified compatibility with the reserved synthetic source. P001 supports DO, pH and temperature. P-HYBRID supports only the registered synthetic DO source. Physical inputs are never relabeled to obtain a forecast.
- The internal `record_prediction()` service accepts `pond_id`, parameter, numeric value, timezone-aware generated and target times, horizon, model version and valid fresh source reading ID. The local worker uses this service rather than a new public write endpoint. Historical experiments must not write to the application database.
- `GET /api/v1/ponds/{pondId}/predictions/latest` returns independently available results and null/unavailable for incompatible or missing predictions. Persisted predictive warnings and related decision support are DO-specific. Threshold assessments are demonstration evidence, not biological guidance. See the [AI guide](../ai/README.md).

## IoT to backend

- `POST /api/v1/ponds/{pondId}/readings` accepts JSON with the authorized source identity and `X-Device-Key` for the device ingestion interface.
- `simulation` requires `sourceIdentifier`. `iot` requires a registered `deviceId`. Do not exchange the two identities. P001 uses `SIM-DEMO-001` for the software demonstration. P-HYBRID reserves physical pH and temperature and synthetic DO from `SIM-DO-001`.
- `recordedAt` includes the original timezone offset. `measurements` contains 1–4 unique parameters with the correct units. `iot/simulator/example_reading.json` illustrates schema with synthetic values and a static timestamp, not live evidence.
- HTTP 201 returns `readingId`, `receivedAt` and `validationStatus`. `validationStatus=invalid` does not indicate a safe condition. Failed requests must be reported rather than treated as transmitted. Never log credentials.

## Frontend to backend

- Authenticate through `POST /api/v1/auth/login` and use `Authorization: Bearer ...`. Never embed shared manager/device keys or JWT secrets in JavaScript or Vite.
- Use existing business interfaces and role checks. Display loading, error, missing/stale data, synthetic sources and unavailable forecasts explicitly. Use the real backend for the application demonstration, not frontend mock mode.
- A human-authorized aerator request returns `202` and `queued`, not a physical ON/OFF confirmation. The optional software controller reports `controller_reported` with disconnected physical connection and `physicalStateVerified=false`. Neither the model nor controller changes the synthetic recovery mode.
- The default local API base is `http://localhost:8002/api/v1`, not a direct controller address.

## Verification and contribution

Record case ID, source commit, environment, input, expected/actual result, status and evidence. Separate model research, synthetic application demonstration, PostgreSQL acceptance, software controller and physical hardware verification. See the [verification guide](test-cases/README.md).

Contributors work on feature branches, maintain their module tests and attach executed evidence to pull requests. Review changes with the lead developer before merging to `main`. Coordinate changes to backend contracts, database migrations and shared files. Do not introduce new public interfaces without approval.
