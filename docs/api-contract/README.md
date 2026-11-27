# Nitrá API contract

The authoritative business contract is the II3120 Project Report (Laporan Tugas Besar II3120), particularly the REST API specification in the service design section. Changes to its semantics require coordination and approval. This guide also documents supporting implementation interfaces separately from the original business operations.

## API surface

- All 18 original business operations under `/api/v1/ponds...` are registered in the backend.
- Authentication (`/api/v1/auth/login`, `/api/v1/auth/me`), user management, notifications, hosted simulation and technical health checks are separate from the original business-operation count.
- `/health` and `/ready` expose technical health and readiness. Readiness verifies database connectivity rather than complete functional acceptance.
- With `APP_ENV=development`, use `/openapi.json` and Swagger `/docs` to inspect the running backend's request and response schemas. The hosted production configuration does not expose these documentation routes.

## Contract invariants

- `POST /api/v1/ponds/{pondId}/readings` accepts `sourceType`, `recordedAt`, `measurements[]`, and either a registered `deviceId` for IoT or `sourceIdentifier` for simulation and manual inputs.
- `GET /api/v1/ponds/{pondId}/readings/latest` distinguishes measurement validity, freshness, threshold assessment and unavailable values.
- `GET /api/v1/ponds/{pondId}/predictions/latest` returns independent prediction readiness for `DO`, `PH`, `TEMPERATURE` and `SALINITY`. An unavailable prediction has a `null` value. Synthetic model inference occurs outside the GET handler and publishes through the existing internal prediction service. The forecast scope is limited to DO, pH and temperature.
- `POST /api/v1/ponds/{pondId}/aerators/{aeratorId}/commands` returns `202 Accepted` and an initial queued command. A software-controller acknowledgment is not a physical confirmation.
- Preserve the provenance of `iot`, `simulation` and `manual` readings. Enforce the applicable authorization rules in the [security guide](../security.md).

### History retrieval

`GET /api/v1/ponds/{pondId}/readings` accepts optional `from`, `to`, `parameterCode` and `limit` query parameters. Timestamps require timezone offsets, and `from` must be earlier than or equal to `to`. The default limit is 50. Ordinary requests support up to 100 records. A hosted P001 query may request up to 2,100 records when it specifies one parameter and both endpoints of a window no longer than seven days. Requests exceeding these constraints return HTTP 422.

## Supporting hosted simulation interfaces

These interfaces support the additional hosted demonstration and do not change the 18 business operations defined in the report. They require explicit server-side activation of hosted simulation and a compatible isolated database.

| Method and path | Authorization | Purpose |
|---|---|---|
| `POST /api/v1/demo/tick` | Manager or operator bearer token | Advance due observations, eligible forecasts and authorized software commands |
| `GET /api/v1/demo/control` | Bearer token with allowlisted account ID | Read shared P001 scenario and telemetry state |
| `PATCH /api/v1/demo/control` | Bearer token with allowlisted account ID | Change scenario or pause state |

`POST /api/v1/demo/tick` accepts the query parameter `pondId` with `P001` (default) or `P-HYBRID`. A P001 response includes `readingsAdded`, `predictionsAdded`, `forecastUnavailable`, `commandChanged`, `commandStatus`, `nextPollMs`, `paused` and `latestRecordedAt`. The hybrid response contains `readingsAdded`, `predictionsAdded`, `commandChanged` and `nextPollMs`. The hybrid publisher does not generate forecasts or commands. A zero reading count may indicate that no observation is due.

The control response includes `pondId`, `mode`, `paused`, `changedAt`, `latestReadingId`, `latestRecordedAt` and `values` for DO, pH and temperature. A PATCH body may contain `mode`, `paused` or both. Valid modes are `automatic`, `stable`, `decline`, `hold` and `recover`. For example:

```json
{"mode": "decline", "paused": false}
```

Hold continues publishing observations. Pause suspends P001 telemetry and forecast publication, but does not cancel previously authorized software commands. Recovery is a synthetic scenario, not an effect of an aerator. Scenario changes are shared across authorized presenters.

| Status | Meaning |
|---|---|
| 401 | Missing or invalid bearer authentication |
| 403 | Insufficient role or presenter permission |
| 404 | Hosted simulation is disabled |
| 409 | Incompatible or uninitialized simulation state |
| 422 | Invalid query or control request, including a PATCH with neither field |

### Source restrictions

In hosted mode, external reading submissions to P001 are rejected. The internal publisher uses `SIM-DEMO-001`. When hosted hybrid DO is enabled, external synthetic submissions to P-HYBRID are also rejected. P-HYBRID reserves pH and temperature for `SEN-HYBRID-001` and synthetic DO for `SIM-DO-001`. External simulation ingestion is limited to development mode. Registered IoT ingestion uses its separate source-specific authentication policy.

The [backend acceptance plan](../test-cases/acceptance-test-plan.md) retains the original business-operation checks. The [AI demonstration tests](../test-cases/ai-demonstration.md) supplement them with hosted simulation and synthetic decision-support verification. Contract tests inspect OpenAPI method and path pairs. Existing business cases remain applicable to the unchanged contract.
