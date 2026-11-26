# Software aerator and treatment evaluation demonstration

The local software controller acknowledges human-authorized commands for the reserved `P001` demonstration pond and `AER-001` aerator. It does not interface with physical hardware. The controller preserves the existing command lifecycle and audit events. It never creates a command, changes a DO measurement or automatically completes a treatment. The `P-HYBRID` pond is excluded.

## Prerequisites

Use the development Docker environment with `APP_ENV=development` and `NITRA_ENABLE_DEMO_FORECASTS=1` in `.env`. Follow the [demonstration history guide](DEMO_HISTORY.md) to train the local model, prepare the synthetic pond history and configure the manager and operator accounts. Do not attach physical equipment to P001. The reserved aerator must retain its original `Aerator Demo (unconnected)` name before its first software-controller run. The controller refuses a connected or physically verified device, a different aerator, a pond with non-synthetic history, or a pond without the reserved synthetic source. It marks the aerator `Aerator Demo (software simulator)` in the database. No API contract or migration changes are needed.

## Start the controller

From the repository root in PowerShell:

```powershell
docker compose up -d db backend frontend
docker compose exec backend python -m app.scripts.run_demo_aerator `
  --confirm-simulation --watch
```

Leave this terminal running. The controller polls every two seconds. `idle` means there is no pending request. Use a separate terminal for the synthetic scenario runner and leave the dashboard open at `http://localhost:5174`. Select P001 and log in as manager. Request ON or OFF using the existing command confirmation dialog and provide a reason. The backend accepts the request as queued. The controller subsequently emits `dispatched` and `executed` for that command. The dashboard may skip the intermediate dispatched state between refreshes. Execution is a software acknowledgment only. The existing API reports `confirmationLevel=controller_reported`, `connectionStatus=disconnected` and `physicalStateVerified=false`. The displayed ON or OFF state is unverified physical state. No hardware connection or execution is claimed. Expired commands remain expired. Stopping with Ctrl+C stops acknowledgments without changing the last simulated state or sending an OFF command.

## Verify treatment evaluation

Treatment evaluation compares the actual-alert baseline measurement with a valid post-treatment measurement. Here both measurements are synthetic, even though the alert type is `actual` (it concerns a measurement rather than a prediction). A predictive alert cannot supply a measured baseline.

Start the decline scenario from the repository root:

```powershell
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml `
  run --rm demo-ai python -m app.scripts.run_demo_scenario `
    --mode decline --trusted-local-artifacts --watch
```

Use `--catch-up` only when requested by the runner. For an eligible history window, the `low` seed scenario in [the history guide](DEMO_HISTORY.md) provides an immediate actual warning. Never overwrite or retimestamp existing readings.

When the current DO is below the configured demonstration minimum, stop the declining scenario with Ctrl+C. Keep the software controller running. As manager, select the **actual** DO alert when assigning a field check to the operator. Use the aerator confirmation dialog to authorize ON with a demonstration reason. The controller reports execution. As operator, open the assigned field check and record when the check was performed. Complete it without a recheck if necessary. Then start the recovery scenario in a separate terminal:

```powershell
docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml `
  run --rm demo-ai python -m app.scripts.run_demo_scenario `
    --mode recover --trusted-local-artifacts --watch
```

Wait for a new synthetic DO measurement whose recorded timestamp is at or after the recorded treatment time. In the treatment details, choose the existing validated DO recheck reading and save it. If the field check was completed without a reading, link the recheck afterwards. Do not enter a fabricated manual sensor reading. The evaluation should show `improved` if the distance outside the alert's original threshold decreased. For example, an actual synthetic baseline of 3.8 mg/L followed by 4.2 mg/L with a 4.0 mg/L minimum is improved. A completed action linked only to a predictive alert stays unavailable. The recovery is presenter-controlled and does not prove aerator effectiveness. The manager can review the treatment record, evaluation and notifications and manually request OFF when the demonstration is complete.

## Test cases

Run the isolated SQLite cases from the repository root:

```powershell
docker compose run --rm backend python -m pytest -v tests/test_demo_aerator.py
docker compose run --rm backend python -m ruff check app tests
```

Record the actual result, pass or fail status, execution date, commit, environment and evidence after each execution. A successful software acknowledgment is not evidence of physical aerator movement.

| ID | Objective | Test input and procedure | Expected result |
|---|---|---|---|
| AER-SIM-01 | Idle behavior | Seed P001 and poll with no command | No command or event is generated |
| AER-SIM-02 | Authorized ON and OFF | Queue each command through the existing command service and poll twice | Queued, dispatched, executed events with preserved actor. No duplicate event, no physical verification, model history remains readable |
| AER-SIM-03 | Expiration | Queue a command with an elapsed expiry | Expired, no ON or OFF state claim |
| AER-SIM-04 | Physical isolation | Mark aerator connected | Controller refuses |
| AER-SIM-05 | Verified equipment isolation | Mark physical state verified | Controller refuses |
| AER-SIM-06 | Environment and consent | Omit confirmation or use production | Controller refuses without changes |
| AER-SIM-07 | Human authorization evidence | Insert a queued command without a human request event | Controller refuses without executing |
| AER-SIM-08 | Measurement isolation | Add a manual reading to P001 | Controller refuses |
| AER-SIM-09 | Independent recovery | Seed low DO, acknowledge ON, then manually advance recovery | Command does not change readings. Explicit recovery generates a new reading and resolves actual alert |
| AER-SIM-10 | Transaction integrity | Dispatch then roll back | Original queued command and original audit event remain |
| AER-MAN-01 | Browser command workflow | Manager requests ON while controller runs | Actual API request, simulated acknowledgment and unverified ON visible. Capture command ID and controller log |
| AER-MAN-02 | Treatment feedback | Link an actual alert to a field check, record completion and associate a later valid synthetic recheck | Evaluation improved when distance to threshold decreases. Capture before/after values and treatment history |
| AER-MAN-03 | Predictive-only evaluation | Complete a predictive-alert field check without an actual-alert baseline | Evaluation unavailable, not an invented improvement |
