# Nitrá backend acceptance tests

## Purpose

Verify the original business REST API operations defined in the service design section of the II3120 Project Report using isolated operational scenarios. The cases establish backend behavior within the academic prototype scope. Sensor calibration, physical aerator operation and model evaluation follow separate protocols. The original acceptance matrix remains applicable to the unchanged business contract. Additional hosted simulation checks are recorded in the [AI demonstration guide](ai-demonstration.md#hosted-prototype-verification), with the later CI baseline in the [verification index](README.md#additional-hosted-implementation-baseline).

## Preconditions

- Configure the development `.env` and apply the existing Alembic migrations, including the authorization revision `a3c01f6e2d94`.
- Start the PostgreSQL and FastAPI services in Docker Compose.
- Use the test-specific synthetic readings and accounts in the acceptance fixtures. No field data is needed.
- The PostgreSQL runner creates a randomly named `nitra_acceptance_...` database using a Docker database role with `CREATE DATABASE` permission, applies Alembic, and drops only that temporary database.
- Never reset or truncate the working `nitra` database for acceptance testing.

## Acceptance matrix

Record the actual result, status, and evidence for each execution using the [verification instructions](README.md). All thresholds and measurements below are illustrative test inputs, not aquaculture operating guidance.

| ID | Requirement | Scenario and input | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| AC-01 | TR-N08, TR-F01 | Log in as manager and operator. Read with and without a token, then attempt a manager-only operation as operator. | HTTP 200 with authorized access, 401 without credentials, and 403 for a prohibited operator operation. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac01_contract_and_role_access` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| AC-02 | TR-F01–TR-F04, TR-F07, TR-N05 | Set a minimum DO threshold of 4.0. Ingest DO 3.2 followed by 5.1. | Actual alert becomes active with recheck and aeration-evaluation recommendations, then resolves on the in-range reading. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac02_actual_alert_and_recommendation_lifecycle` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| AC-03 | TR-F08, TR-F12 (partial), TR-N09 (partial) | Set DO minimum 4.0 and ingest simulated DO 3.0. Manager assigns recheck to operator. Operator starts the task and requests ON with an idempotency key. Retry the same command, attempt a competing OFF as manager, and attempt early completion. Inject an executed/controller-reported command in the test fixture, then ingest DO 5.0 and complete with that recheck. | Unauthenticated request returns 401. Operator receives 202 queued, retry returns the same command ID, competing command and premature completion return 409. Initial state is unknown and physically unverified. After fixture acknowledgment, completion returns 200 and `improved` with values 3.0 and 5.0. Command actor is operator and audit history is retained. This fixture does not run the software controller or physical equipment. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac03_treatment_and_manual_aerator_command` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| AC-04 | TR-N01, TR-N05, TR-N07 | Set minimum DO 4.0, ingest DO 55.0, then pH 7.8 with a timestamp three hours old. | Both requests return 201. DO is invalid (`outside_plausible_range`), pH is stale, both parameter statuses are unavailable, and no actual alert is created. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac04_invalid_and_stale_data_not_treated_as_safe` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| AC-05 | TR-F06, TR-N07 | Read predictions in the isolated database before publishing any prediction, then filter for SALINITY. | HTTP 200 with `predictionStatus=unavailable`, `riskStatus=unavailable` and `predictedValue=null` for all four parameters. Filtered request returns only unavailable SALINITY. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac05_prediction_unavailable_is_independent` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| AC-06 | TR-F09, TR-F11, TR-N03 | Manager records manual aerator ON in pond context. Ingest simulated temperature 29.0, then IoT temperature 29.1. | Manual report is distinct from controller state (unknown). Device data freshness is missing after simulation and fresh after IoT input. Both source types remain stored. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac06_device_source_provenance_and_context` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| AC-07 | Chapter 3.3 contract | Inspect OpenAPI method/path pairs. | All 18 original business operations exist. Additional authentication and supporting endpoints remain separate. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac07_exposed_routes_match_d2_contract` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| AC-08 | Safe acceptance execution | Set a development PostgreSQL URL on host `external-db`, then set a production environment with host `db`. | Both configurations are rejected with exit code 2 before connecting. Runner emits the development-only diagnostic. | Named test passed in the local backend suite. Isolated PostgreSQL acceptance also reported 8 passed. | Pass | `backend-tests.log` · `postgres-acceptance.log` · `test_ac08_acceptance_runner_rejects_unsafe_targets` · [CI-BE](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) · [CI-PG](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |

## Run the tests

Quick acceptance tests with an isolated SQLite fixture:

```powershell
docker compose exec backend pytest -q tests/test_acceptance_workflow.py
```

PostgreSQL acceptance with the actual migrations and a temporary database:

```powershell
docker compose exec backend python -m app.scripts.run_acceptance
```

Full backend checks:

```powershell
docker compose exec backend pytest -q
docker compose exec backend ruff check app tests
docker compose exec backend alembic current
```

Run these commands from the repository root with the backend running. The automated tests use their own fixtures rather than the live demonstration history.

## Evidence and scope

The November 26 local Docker logs have been inspected. All eight named acceptance tests passed in the standard backend log and the PostgreSQL runner reports eight passed with no skips. See the [recorded local execution](README.md#recorded-local-regression). Capture the command, output, date, commit hash, environment and tester. Store appropriate redacted evidence under `docs/evidence/` or reference a controlled evidence location. Check CI results on GitHub Actions independently of local results. An existing workflow file is not proof of a successful run.

The matrix above records local named-test success and CI suite-level success for main commit `2dad42cf400a15030a3132fb1d4d52bb4da45dca` on November 26, 2026. The CI PostgreSQL job completed migration upgrade/check and `run_acceptance` successfully. The runner executes `tests/test_acceptance_workflow.py` on a disposable database and returns pytest’s exit code. The unsafe-target guard case intentionally refuses a different configuration without opening that database. The PostgreSQL log is a quiet pytest summary, while the backend log identifies the individual named tests. Capture a separate result record for a fresh run rather than replacing this evidence snapshot. For model MAE/RMSE, predictive alerts, software-controller acknowledgments, and browser workflows, see [AI demonstration verification](ai-demonstration.md). For physical sensor assembly, calibration, and hardware acceptance, use the [IoT testing guide](../../iot/esp32/physical/TESTING.md). Do not use SQLite or synthetic test success as proof of PostgreSQL connectivity, field forecasting accuracy, or physical aerator effectiveness.
