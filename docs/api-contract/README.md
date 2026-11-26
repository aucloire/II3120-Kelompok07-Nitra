# Nitrá API contract

The authoritative business contract is the final service-design report, Chapter 3.3, particularly Tables 3.1–3.9 and the examples in Section 3.3.5. Do not change its semantics without coordination and approval.

## API surface

- All 18 original business operations under `/api/v1/ponds...` are registered in the backend.
- Authentication (`/api/v1/auth/login`, `/api/v1/auth/me`), user management, notifications, and the technical health checks are separate from the original business-operation count.
- `/health` and `/ready` expose technical health and readiness.
- With `APP_ENV=development`, use `/openapi.json` and Swagger `/docs` to inspect the running backend's request and response schemas. Compare business operations with the design contract.

## Contract invariants

- `POST /api/v1/ponds/{pondId}/readings` accepts `sourceType`, `recordedAt`, `measurements[]`, and either a registered `deviceId` for IoT or `sourceIdentifier` for simulation and manual inputs.
- `GET /api/v1/ponds/{pondId}/readings/latest` distinguishes measurement validity, freshness, threshold assessment, and unavailable values.
- `GET /api/v1/ponds/{pondId}/predictions/latest` returns independent prediction readiness for `DO`, `PH`, `TEMPERATURE`, and `SALINITY`. An unavailable prediction has a `null` value. The synthetic models run outside the GET handler and publish through the existing internal service. Salinity forecasting remains unavailable.
- `POST /api/v1/ponds/{pondId}/aerators/{aeratorId}/commands` returns `202 Accepted` and an initial queued command. This does not confirm actuation. Software-controller acknowledgments do not establish physical execution.
- Preserve the provenance of `iot`, `simulation`, and `manual` readings. Enforce the applicable role and source authentication rules in the [security guide](../security.md).

The contract tests inspect OpenAPI rather than assuming every internal FastAPI `app.routes` entry has a `.path` attribute. The [backend acceptance plan](../test-cases/acceptance-test-plan.md) records the original business-operation checks. The [AI demonstration tests](../test-cases/ai-demonstration.md) cover integrated synthetic forecasts and decision support without introducing new business operations.
