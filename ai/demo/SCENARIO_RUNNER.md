# Interactive synthetic pond demonstration

The scenario runner maintains synthetic DO, pH and temperature readings on the existing `P001` demonstration pond. Every reading uses `sourceType=simulation` and `sourceIdentifier=SIM-DEMO-001`. No salinity reading or forecast is generated. Only DO uses the trained demonstration model. Physical pH and temperature sensors belong to the separate `P-HYBRID` pond and are not required for this software demonstration.

## Prerequisites

Follow [model training](README.md), [backend integration](BACKEND_INTEGRATION.md) and [demonstration history](DEMO_HISTORY.md) to configure Docker Desktop, the development environment, a locally trained model, the manager and operator accounts, and the seeded P001 pond. Run commands from the repository root in PowerShell. Set `APP_ENV=development` and `NITRA_ENABLE_DEMO_FORECASTS=1` in `.env`. Ensure P001 has no physical-source history and its registered aerator is unconnected and unverified or explicitly marked as the reserved software simulator. Never connect physical aeration equipment to this synthetic scenario.

Stop other P001 publishers and forecast workers before starting this runner. It publishes readings via the existing ingestion service and saves forecasts using the existing internal prediction service. There are no new HTTP routes, public write interfaces or database migrations.

## Run the scenario

Start with the declining history in the [demonstration history guide](DEMO_HISTORY.md) on an eligible pond. Keep the dashboard open at `http://localhost:5174`, select P001 and use the real backend rather than frontend design-preview mode.

```powershell
$compose = @('-f', 'docker-compose.yml', '-f', 'ai/demo/compose.demo.yml')
docker compose @compose run --rm demo-ai `
  python -m app.scripts.run_demo_scenario `
    --mode decline --trusted-local-artifacts --watch
```

The runner checks every two seconds but writes at most once per elapsed five-minute observation interval. It preserves the original time grid, does not generate future readings, and publishes a model forecast immediately after each fresh origin. If the runner starts between origins, `waiting` is normal. `waiting_for_next_origin` means the existing observation is too old for a new publication under the backend timestamp contract. An already stored forecast may still be visible until the next observation. Remove `--watch` to process only the currently elapsed intervals and exit.

| Mode | DO behavior per new observation | pH and temperature |
|---|---|---|
| `hold` | Retains latest DO | Retain latest synthetic values |
| `decline` | Decreases by 0.3 mg/L toward 2.8 mg/L | Retain latest synthetic values |
| `recover` | Increases by 0.4 mg/L toward 6.2 mg/L | Retain latest synthetic values |

These are manually chosen demonstration changes, not an oxygen dynamics model, not biological recommendations and not evidence of aerator effectiveness. The model's numerical prediction and risk are calculated separately. A warning forecast is not guaranteed for every trajectory.

To change the scenario, stop the running command with Ctrl+C and restart it with `--mode hold` or `--mode recover`. Do not run concurrent scenario publishers. Recovery is explicitly selected by the presenter and is never triggered automatically by an aerator command.

```powershell
docker compose @compose run --rm demo-ai `
  python -m app.scripts.run_demo_scenario `
    --mode recover --trusted-local-artifacts --watch
```

## Resume after downtime

If multiple grid intervals elapsed, the runner refuses to silently fill them. For synthetic P001 only, an explicit `--catch-up` generates the missed intervals at the previous value and applies the selected mode to the newest elapsed origin. At most 72 intervals can be appended. No prior record is overwritten. Catch-up is synthetic history, not evidence that readings were transmitted at their historical timestamps. No historical forecasts are published. If the newest elapsed origin is too old for publication, the runner waits for the next one. The existing seed command can prepare a new eligible history window after a longer gap.

```powershell
docker compose @compose run --rm demo-ai `
  python -m app.scripts.run_demo_scenario `
    --mode hold --catch-up --trusted-local-artifacts --watch
```

## Presentation and expected behavior

The declining seed ends at synthetic DO 4.8 mg/L. With the default illustrative minimum of 4.0 mg/L, the trained model may warn before the measured value crosses the threshold. Three subsequent decline observations reach 3.9 mg/L over 15 minutes. This generates an actual threshold alert through the existing service. The manager can review the risk, assign a field check and request a human-authorized aerator command. The operator can review and update assigned work. The optional [software aerator controller](AERATOR_DEMONSTRATION.md) acknowledges authorized commands without hardware. Selecting recovery produces new synthetic readings that can resolve the actual alert once the configured threshold is met. Associate the recheck using the existing treatment workflow. Record the synthetic nature of the scenario in the presentation.

For a shorter demonstration, seed the `low` scenario on an eligible local demo pond to show an actual alert immediately, then start recovery. Do not compress five-minute histories into five-second replay or retimestamp old readings to force fresh predictions. The model publisher creates predictive warnings as described in the [predictive warning guide](PREDICTIVE_WARNINGS.md). The scenario runner does not acknowledge controller commands or automatically complete treatment records. Use the separate [software aerator controller](AERATOR_DEMONSTRATION.md) for command acknowledgment. Use the existing workflow for treatment records. Keep pH and temperature forecasts unavailable and do not claim physical sensor integration until hardware testing has been performed.

## Test cases

Run the isolated SQLite tests with Docker. The real-model case requires the locally trained artifact. The ordinary backend suite can run without scikit-learn because the model import occurs only when inference is requested.

```powershell
docker compose run --rm backend python -m pytest -q tests/test_demo_scenario.py
docker compose @compose run --rm `
  -e NITRA_DEMO_TEST_MODEL_DIR=/workspace/ai/artifacts/demo-do-model `
  demo-ai python -m pytest -v backend/tests/test_demo_scenario.py
```

Record the actual result, status, execution date, source commit, environment and evidence after executing each case. An artifact-dependent skip is not a pass. The full artifact-enabled test module expects 11 passing cases.

| ID | Objective | Preconditions and test procedure | Expected result |
|---|---|---|---|
| SCN-01 | Prevent future or duplicate observations | Seed history one minute before current time. Request decline. | Waiting status, no new reading, next origin exactly five minutes after latest. |
| SCN-02 | Maintain cadence and provenance | Seed declining history five minutes before current time. Advance decline and repeat immediately. | One new reading at the due origin, DO 4.5, all three measurements explicitly simulated, repeat adds zero. |
| SCN-03 | Explicit synthetic catch-up | Seed 15 minutes before current time. Request decline without catch-up, then with it. | First request refuses. Second appends three observations with DO 4.8, 4.8 and 4.5. |
| SCN-04 | Resolve actual warning | Seed low history five minutes before current time with default threshold. Advance recovery. | Synthetic DO 4.2 and existing actual DO alert resolves. |
| SCN-05 | Isolate physical equipment | Seed history, mark demo aerator connected, request hold. | Refusal with no new readings. |
| SCN-06 | Restrict execution environment | Seed in development, switch to production and request hold. | Refusal with no writes. |
| SCN-07 | Bound synthetic catch-up | Seed more than six hours before current time and request catch-up. | Refusal without history changes. |
| SCN-08 | Verify bounded scenarios | Call value generator near decline and recovery limits. | DO changes toward respective limits, hold preserves values, pH and temperature unchanged. |
| SCN-09 | Refresh actual model output | Advance seeded history and run the locally trained model. Read existing prediction service. | Numeric prediction refers to new reading, matches saved forecast, deployment eligibility false. |
| SCN-10 | Reject incompatible evidence | Change latest pH evidence to observed-unverified and request hold. | Refusal with no new reading. |
| SCN-11 | Preserve transactions | Advance a due origin and roll back the transaction. | Original 73 readings and 219 evidence records remain. |
