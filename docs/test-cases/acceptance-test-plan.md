# Nitrá backend acceptance tests

## Purpose

Verify the original business REST API operations from Chapter 3.3 of the service-design report using isolated operational scenarios. These tests verify backend behavior, not physical sensor calibration, physical aerator execution, or model accuracy.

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
| AC-01 | TR-N08, TR-F01 | Log in as manager and operator. Read with and without a token, then attempt a manager-only operation as operator. | HTTP 200 with authorized access, 401 without credentials, and 403 for a prohibited operator operation. | Not recorded for this run | Not run | Pending |
| AC-02 | TR-F01–TR-F04, TR-F07, TR-N05 | Set a minimum DO threshold of 4.0. Ingest DO 3.2 followed by 5.1. | Actual alert becomes active with recheck and aeration-evaluation recommendations, then resolves on the in-range reading. | Not recorded for this run | Not run | Pending |
| AC-03 | TR-F08, TR-F12 (partial), TR-N09 (partial) | Create a task, update it as operator, queue an ON command as manager, and record a DO recheck of 5.0. | Action history and audit records are retained. Evaluation is improved where the linked actual baseline permits it. The command remains queued and idempotent without a controller. Physical state is unverified. | Not recorded for this run | Not run | Pending |
| AC-04 | TR-N01, TR-N05, TR-N07 | Ingest implausible DO, stale pH, and omit other parameters. | Unavailable status is explicit. No false actual alert from invalid data. | Not recorded for this run | Not run | Pending |
| AC-05 | TR-F06, TR-N07 | Read predictions in the isolated database before publishing any prediction. | HTTP 200 with `predictionStatus=unavailable` and `predictedValue=null` for all four parameters. | Not recorded for this run | Not run | Pending |
| AC-06 | TR-F09, TR-F11, TR-N03 | Ingest simulated and IoT readings, then record a manual aerator context report. | Provenance stays distinct. Controller status stays unknown in the fixture. Device activity reflects IoT input only. | Not recorded for this run | Not run | Pending |
| AC-07 | Chapter 3.3 contract | Inspect OpenAPI method/path pairs. | All 18 original business operations exist. Additional authentication and supporting endpoints remain separate. | Not recorded for this run | Not run | Pending |
| AC-08 | Safe acceptance execution | Supply a database target outside the permitted development Docker environment. | Runner refuses the unsafe target without modifying its database. | Not recorded for this run | Not run | Pending |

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

Earlier local Docker pytest success was reported by the developer. It is not a substitute for archived terminal output from the current commit. Capture the command, output, date, commit hash, environment and tester. Store appropriate redacted evidence under `docs/evidence/` or reference a controlled evidence location. Check CI results on GitHub Actions independently of local results. An existing workflow file is not proof of a successful run.

The matrix above intentionally starts blank for a new acceptance run. For model MAE/RMSE, predictive alerts, software-controller acknowledgments, and browser workflows, see [AI demonstration verification](ai-demonstration.md). For physical sensor assembly, calibration, and hardware acceptance, use the [IoT testing guide](../../iot/esp32/physical/TESTING.md). Do not use SQLite or synthetic test success as proof of PostgreSQL connectivity, field forecasting accuracy, or physical aerator effectiveness.
