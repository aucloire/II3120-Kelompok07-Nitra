# Predictive warnings and decision support

Nitrá's synthetic demonstration pond (`P001`) uses a locally trained DO regression model to identify a possible threshold violation before the current synthetic measurement is outside the configured bounds. The forecast is not a physical oxygen measurement or a field-validated prediction. No automatic aerator command is generated. The physical hybrid pond (`P-HYBRID`) remains isolated, with its existing hardware-source restrictions. No pH, temperature or salinity forecast is enabled by this integration.

## Setup and execution

Use Docker Desktop, a development `.env`, a local PostgreSQL database and the repository's backend and frontend. Follow [model training](README.md), [backend integration](BACKEND_INTEGRATION.md) and [demonstration history](DEMO_HISTORY.md) to train the artifact, create manager and operator accounts and register the demonstration pond. Run commands from the repository root in PowerShell.

Set `APP_ENV=development` and `NITRA_ENABLE_DEMO_FORECASTS=1` in `.env`. Keep frontend design-preview mode disabled. Ensure the registered P001 aerator is unconnected and unverified. Never connect physical equipment to this synthetic demonstration.

```powershell
docker compose up -d --force-recreate backend frontend
$compose = @('-f', 'docker-compose.yml', '-f', 'ai/demo/compose.demo.yml')
docker compose @compose run --rm demo-ai `
  python -m app.scripts.run_demo_forecast `
    --pond-id P001 --seed-demo-history declining --trusted-local-artifacts
```

Use this seeding command only on an eligible local demo pond. It retains existing history and refuses incompatible or overlapping measurements. If the pond already has recent compatible readings, use the existing [interactive scenario runner](SCENARIO_RUNNER.md) to continue the history. Select `decline` to decrease synthetic DO, `hold` to maintain it or `recover` to increase it. Use `--catch-up` only when the runner reports multiple elapsed intervals. A longer gap may require a new eligible seed window. Do not delete unrelated data or retimestamp old measurements.

The declining seed ends at 4.8 mg/L DO. With the default illustrative minimum of 4.0 mg/L, the locally trained Random Forest artifact predicts about 3.8 mg/L for this input. The exact forecast depends on the trained artifact and current history. An existing customized threshold or an existing reused seed can change the risk outcome.

## Demonstration workflow

Open `http://localhost:5174`, log in as a manager and select P001. The current reading should be above the demo minimum while the forecast indicates a potential threshold violation. Review the predicted-risk notification and use **Assign Field Check** to select an active operator and link the predictive alert. The operator can sign in, review the assigned treatment, record the performed time and complete the task. The manager can review the resulting activity history. For a longer demonstration, keep the scenario runner active at its real five-minute sampling cadence.

If the current measurement later falls below the threshold, the existing actual-alert workflow takes precedence. The presenter can authorize an aerator command manually. The existing aerator is unconnected, so a queued command does not establish execution. Switching the synthetic runner to recovery is an independent presenter decision, not evidence that aeration improved real water quality. Link a validated post-action synthetic recheck to an actual-alert treatment to demonstrate the existing distance-to-threshold evaluation. Predictive-alert-only actions intentionally have no actual measurement baseline and retain unavailable impact evaluation.

## Interfaces and lifecycle

| Existing interface | Behavior |
|---|---|
| `GET /api/v1/ponds/{pondId}/predictions/latest` | Returns the persisted model result and risk status |
| `GET /api/v1/ponds/{pondId}/alerts?type=predictive&status=active` | Returns a current early warning when applicable |
| `GET /api/v1/ponds/{pondId}/recommendations` | Provides linked demonstration field-check and manual aeration-review recommendations |
| Existing treatment and notification interfaces | Reuse the stored alert ID and existing authenticated role workflow |

The publisher writes predictions and new predictive alerts in the same transaction. A warning refers to its original synthetic source reading and forecast target time, with the evaluated threshold snapshot. The existing alert schema exposes the source reading reference, not a separate prediction ID. The alert does not store the forecast as an observed measurement. Repeated publication of the same warning origin is idempotent. A new warning origin can create a new notification, while superseded warnings remain in history.

A warning is current only while the latest demonstration forecast is fresh, valid, linked to the latest compatible history, below or above the corresponding threshold and still consistent with the threshold snapshot. When actual DO is outside its bounds, the actual alert takes precedence rather than duplicating the recommendation. Normal, expired, incompatible or superseded forecasts no longer produce an active predictive recommendation. The alert list and notification feed project obsolete warnings as resolved without writing on GET. The next successful publication reconciles the stored status. In this context, resolved means the warning is no longer current, not that a physical condition recovered. A read-only projected status can change if the opt-in or threshold is restored before reconciliation.

There are no new API routes, schema fields or database migrations. The runner still requires development opt-in, trusted local artifacts, synthetic provenance, compatible cadence and fresh history. The existing API contract remains unchanged. No controller execution, automatic treatment assignment or physical-effect verification is introduced.

## Automated test cases

The ordinary backend suite verifies lifecycle logic without loading scikit-learn. The real-model case requires the locally trained artifact and is skipped when that artifact is not configured. The model container can execute the targeted tests together:

```powershell
docker compose run --rm backend python -m ruff check app tests
docker compose run --rm backend python -m pytest -q tests

docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml `
  run --rm `
  -e NITRA_DEMO_TEST_MODEL_DIR=/workspace/ai/artifacts/demo-do-model `
  demo-ai python -m pytest -q `
    backend/tests/test_demo_predictive_alerts.py `
    backend/tests/test_demo_forecast.py `
    backend/tests/test_demo_history.py `
    backend/tests/test_demo_scenario.py
```

The expected targeted result is 44 passing cases with the trained artifact. The following scenarios correspond to `backend/tests/test_demo_predictive_alerts.py`. Actual outcomes, status, date, tested commit and evidence should be recorded from the executed test run. Use the provided test IDs when transferring results to the prototype report.

| Test ID | Scenario and input | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|
| AI-WARN-01 | Seed DO 4.8 and publish 3.8 against minimum 4.0 | Active predictive alert with synthetic source and target, linked recommendations, no actual alert or invented observation | Record after execution | Not recorded | Pytest output |
| AI-WARN-02 | Reconcile the same current forecast twice | One stored alert, no duplicate | Record after execution | Not recorded | Pytest output |
| AI-WARN-03 | Replace warning with a normal prediction | Prior alert resolved, no predictive recommendation | Record after execution | Not recorded | Pytest output |
| AI-WARN-04 | Seed current DO 3.8 and publish low forecast | Actual alert takes precedence, no duplicate predictive recommendation | Record after execution | Not recorded | Pytest output |
| AI-WARN-05 | Append a newer invalid DO reading | Old warning no longer active in read view, no recommendation, explicit reconciliation resolves stored record | Record after execution | Not recorded | Pytest output |
| AI-WARN-06 | Change minimum threshold after prediction | Stored warning no longer current | Record after execution | Not recorded | Pytest output |
| AI-WARN-07 | Disable demo inference | No active demonstration predictive warning or recommendation | Record after execution | Not recorded | Pytest output |
| AI-WARN-08 | Roll back forecast publication | Both forecast and associated warning absent | Record after execution | Not recorded | Pytest output |
| AI-WARN-09 | Publish P001 demonstration forecast with another pond present | Other pond receives no predictive alert | Record after execution | Not recorded | Pytest output |
| AI-WARN-10 | Run the self-trained artifact on declining seed | Numerical forecast below demo threshold and matching stored warning, repeat is idempotent | Record after execution | Not recorded | Pytest output and model manifest |
| AI-WARN-11 | Advance the freshness-check clock six minutes | Stale forecast is not an active warning | Record after execution | Not recorded | Pytest output |
| AI-WARN-12 | Read alert notification before and after disabling demo inference | Notification reflects current or resolved warning without mutating database on read | Record after execution | Not recorded | Pytest output |

## Manual acceptance evidence

| Test ID | Scenario and input | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|
| DEMO-WARN-01 | Manager selects P001 with declining seed and current forecast | Dashboard shows predicted risk, synthetic source and predicted-risk notification | Record after execution | Not recorded | Dashboard screenshot |
| DEMO-WARN-02 | Manager assigns field check from predictive alert to active operator | Assigned action linked to predictive alert, visible to operator | Record after execution | Not recorded | Manager and operator screenshots |
| DEMO-WARN-03 | Operator completes predictive field check | Completed treatment history, no fabricated actual baseline or impact claim | Record after execution | Not recorded | Treatment detail and notification |
| DEMO-WARN-04 | Publish actual low synthetic DO and later recovery, link actual alert treatment to validated recheck | Actual alert and existing treatment evaluation reflect the synthetic readings, not physical aerator performance | Record after execution | Not recorded | Alert and treatment history screenshots |
| DEMO-WARN-05 | Stop runner until forecast becomes stale | No current predicted-risk recommendation, prior warning remains in notification history | Record after execution | Not recorded | Dashboard and API responses |
