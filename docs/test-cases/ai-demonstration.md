# AI and software demonstration verification

Use this guide with the [application demonstration](../../ai/demo/README.md). It consolidates the existing model, backend and browser scenarios. All data and equipment acknowledgments in these cases are synthetic. Physical validation is a separate activity. Record observed results from the tested checkout, not the expected result or historical reference metrics.

## Execution and evidence

From the repository root, build the AI image, train DO and both auxiliary models and configure the local services as described in the demonstration guide. Keep `.env`, tokens and generated artifacts out of Git. Use isolated test fixtures for automated verification. For browser cases use an explicitly synthetic P001 database with development opt-in, all trusted artifacts, the manager and operator accounts, and the reserved unconnected software aerator. Do not use a physical pond or delete history.

```powershell
$repo = (Get-Location).Path
docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace `
  -e NITRA_DEMO_TEST_AUX_ROOT=/workspace/ai/artifacts/demo-aux-models `
  nitra-ai-research:local python -m unittest discover -s ai/demo/tests -v

docker run --rm --mount "type=bind,source=$repo,target=/workspace" -w /workspace `
  nitra-ai-research:local python -m unittest discover -s ai/forecasting/tests -v

docker compose run --rm backend python -m ruff check app tests
docker compose run --rm backend python -m pytest -q tests

docker compose -f docker-compose.yml -f ai/demo/compose.demo.yml run --rm `
  -e NITRA_DEMO_TEST_MODEL_DIR=/workspace/ai/artifacts/demo-do-model `
  -e NITRA_DEMO_TEST_AUX_ROOT=/workspace/ai/artifacts/demo-aux-models `
  demo-ai python -m pytest -v `
    backend/tests/test_demo_auxiliary.py `
    backend/tests/test_demo_forecast.py `
    backend/tests/test_demo_history.py `
    backend/tests/test_demo_scenario.py `
    backend/tests/test_demo_predictive_alerts.py `
    backend/tests/test_demo_aerator.py

docker compose exec backend python -m app.scripts.run_acceptance
```

Expected targeted counts on the documented implementation: 30 AI demo tests and 59 backend demonstration tests when trusted artifacts are supplied. The standalone backend image intentionally skips model-artifact-dependent cases. Some model tests train in temporary directories when an auxiliary artifact root is not set. Use the full model test environment to verify those cases. The historical research suite is independent of the demonstration models. PostgreSQL acceptance uses a separate disposable database. Do not reset the normal `nitra` database.

For every execution record commit (`git rev-parse HEAD`), date/time, tester, environment, library versions where relevant and evidence path. Status choices are Pass, Fail, Skip, or Not run. Save terminal logs and screenshots under `docs/evidence/` or an approved evidence location after redacting secrets. Record IDs, source identity, reading and target timestamps, and model artifact checksum when relevant. The tables intentionally leave actual results and evidence locations blank for a new run. Reference test method or evidence type is provided where available. Test scenarios are not necessarily one-to-one with automated test methods.

## DO model

Preconditions: Isolated test fixture and the documented model environment. Reference: `ai/demo/tests/test_demo_do.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| AI-DEMO-01 | Reproducible data generation | Generate twice using the fixed scenario seeds | Byte-identical files, 60 distinct scenarios, no overwrite | Not recorded | Not run | `test_generation_is_reproducible_and_splits_are_disjoint` — location: — |
| AI-DEMO-02 | Detect dataset tampering | Modify a generated value | Training input is rejected | Not recorded | Not run | `test_changed_data_is_rejected` — location: — |
| AI-DEMO-03 | Detect missing observations | Remove a sample | Missing sequence is rejected | Not recorded | Not run | `test_missing_samples_rejected` — location: — |
| AI-DEMO-04 | Prevent target leakage and cross-scenario windows | Two distinct 24-point histories | Exact 60-minute targets and no windows spanning scenarios | Not recorded | Not run | `test_windows_have_exact_future_target_and_no_cross_scenario_rows` — location: — |
| AI-DEMO-05 | Validate numeric features | Boolean, string, nonfinite, or out-of-range values | Feature calculation rejects invalid input | Not recorded | Not run | `test_features_reject_bad_values` — location: — |
| AI-DEMO-06 | Select and evaluate a learned model | Fit on 36 training and 12 validation scenarios, evaluate on 12 held-out scenarios | Selected learned model beats persistence on validation and test MAE for the fixed synthetic fixture | Not recorded | Not run | `test_model_selected_on_validation_and_evaluated_on_test` — location: — |
| AI-DEMO-07 | Numerical offline prediction | Infer on the independent example history | Numerical forecast with correct target, source ID, version, and demonstration-only status | Not recorded | Not run | `test_numeric_prediction_preserves_source_and_scope` — location: — |
| AI-DEMO-08 | Require explicit artifact trust | Load without explicit trust | No joblib deserialization | Not recorded | Not run | `test_untrusted_artifact_never_loaded` — location: — |
| AI-DEMO-09 | Detect artifact corruption | Replace model bytes after training | Checksum mismatch, no deserialization | Not recorded | Not run | `test_tampered_artifact_never_loaded` — location: — |
| AI-DEMO-10 | Verify manifest compatibility | Change manifest interval | Incompatible manifest rejected without deserialization | Not recorded | Not run | `test_incompatible_manifest_never_loaded` — location: — |
| AI-DEMO-11 | Handle missing artifacts | Missing artifact directory contents | Forecast unavailable | Not recorded | Not run | `test_missing_artifact_refused` — location: — |
| AI-DEMO-12 | Preserve generated artifacts | Train into an existing model directory | Existing artifact metadata remains unchanged | Not recorded | Not run | `test_existing_artifacts_not_overwritten` — location: — |
| AI-DEMO-13 | Enforce pond and source scope | Use the wrong pond/source combination | Forecast refused | Not recorded | Not run | `test_reject_non_demo_pond` — location: — |
| AI-DEMO-14 | Validate parameter and provenance | Mixed source identity, wrong parameter or unit, invalid status | Forecast refused | Not recorded | Not run | `test_reject_wrong_sources_parameters_units_and_invalid_measurements` — location: — |
| AI-DEMO-15 | Require explicit device provenance | Omit device provenance | Forecast refused | Not recorded | Not run | `test_missing_provenance_rejected` — location: — |
| AI-DEMO-16 | Validate input length and identity | Insufficient history or repeated reading ID | Forecast refused | Not recorded | Not run | `test_reject_insufficient_and_duplicate_history` — location: — |
| AI-DEMO-17 | Enforce timestamp cadence and order | Five-second cadence or reverse ordering | Forecast refused | Not recorded | Not run | `test_reject_five_second_replay_and_disordered_history` — location: — |
| AI-DEMO-18 | Enforce full history grid | Accumulated clock drift beyond tolerance | Forecast refused | Not recorded | Not run | `test_reject_cumulative_clock_drift` — location: — |
| AI-DEMO-19 | Enforce clock and freshness | Stale, future, or timezone-naive timestamp | Forecast refused | Not recorded | Not run | `test_reject_stale_future_and_naive_timestamps` — location: — |
| AI-DEMO-20 | Reject nonfinite input | Nonfinite inference value | Forecast refused before model load | Not recorded | Not run | `test_reject_bad_inference_values_before_loading` — location: — |
| AI-DEMO-21 | Reject invalid model output | Model emits out-of-range forecast | Forecast refused without clipping | Not recorded | Not run | `test_model_output_outside_range_is_not_clipped` — location: — |
| AI-DEMO-22 | Verify offline replay CLI | Run inference CLI on the independent offline example | Evaluation time matches the latest reading and output remains demonstration-only | Not recorded | Not run | `test_offline_cli_forecast_at_latest_timestamp` — location: — |

## Auxiliary models

Preconditions: Isolated test fixture and the documented model environment. Reference: `ai/demo/tests/test_auxiliary.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| AI-AUX-01 | Reproducible disjoint scenarios | Generate twice for each parameter | Identical data, 60 distinct trajectories per parameter | Not recorded | Not run | `test_disjoint_reproducible_scenarios` — location: — |
| AI-AUX-02 | Independent selection | Inspect fitted manifests | Learned model wins validation MAE and records test metadata | Not recorded | Not run | `test_validation_selection_and_test_metadata` — location: — |
| AI-AUX-03 | Numerical inference | Twelve valid synthetic observations per parameter | Matching units and 60-minute target, no writes | Not recorded | Not run | `test_inference_correct_parameter_and_units` — location: — |
| AI-AUX-04 | Artifact isolation | Wrong parameter artifact or absent trust flag | Refused | Not recorded | Not run | `test_cross_parameter_and_untrusted_artifacts_rejected` — location: — |
| AI-AUX-05 | Scope isolation | Physical pond or source | Refused | Not recorded | Not run | `test_physical_pond_and_wrong_sources_rejected` — location: — |
| AI-AUX-06 | pH validation | Missing unit field or out-of-range value | Refused | Not recorded | Not run | `test_explicit_ph_unit_and_range_required` — location: — |
| AI-AUX-07 | Unsupported parameter | Salinity | Refused | Not recorded | Not run | `test_salinity_not_supported` — location: — |
| AI-AUX-08 | Artifact preservation | Train into existing directory | Refused | Not recorded | Not run | `test_no_overwrite` — location: — |

## DO publication

Preconditions: Isolated test fixture and the documented model environment. Reference: `backend/tests/test_demo_forecast.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| AI-INT-01 | Persist and retrieve | Twelve valid synthetic readings and a configured threshold | DO forecast and test risk returned. Other parameters unavailable when not published | Not recorded | Not run | Pytest log — location: — |
| AI-INT-02 | Insufficient history | Eleven readings | Rejected without a forecast | Not recorded | Not run | Pytest log — location: — |
| AI-INT-03 | Accelerated cadence | Five-second readings | Rejected | Not recorded | Not run | Pytest log — location: — |
| AI-INT-04 | Stale origin | Latest reading older than five minutes | Rejected | Not recorded | Not run | Pytest log — location: — |
| AI-INT-05 | Mixed source | Different synthetic source identifier | Rejected | Not recorded | Not run | Pytest log — location: — |
| AI-INT-06 | Missing evidence | Legacy reading without provenance | Rejected | Not recorded | Not run | Pytest log — location: — |
| AI-INT-07 | Invalid measurement | Invalid latest reading | Rejected | Not recorded | Not run | Pytest log — location: — |
| AI-INT-08 | Duplicate timestamp | Two readings on one nominal interval | Rejected | Not recorded | Not run | Pytest log — location: — |
| AI-INT-09 | Superseded forecast | New invalid reading after a stored prediction | Existing record retained, numeric API output unavailable | Not recorded | Not run | Pytest log — location: — |
| AI-INT-10 | Disabled or production environment | Remove opt-in or change APP_ENV | Numeric hybrid forecast unavailable | Not recorded | Not run | Pytest log — location: — |
| AI-INT-11 | Scope enforcement | Unregistered pond/source pair or non-demo model version | Publication rejected | Not recorded | Not run | Pytest log — location: — |
| AI-INT-12 | Trained model round trip | Self-trained artifact and twelve valid readings | Numerical model output stored and retrieved, repeated publication does not duplicate the prediction | Not recorded | Not run | Pytest log — location: — |

## Synthetic history

Preconditions: Isolated test fixture and the documented model environment. Reference: `backend/tests/test_demo_history.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| DEMO-01 | Seed labeled measurements | Empty registered P001, unconnected aerator | 73 readings, 219 measurements and evidence records for DO, pH and temperature, hybrid pond unchanged | Not recorded | Not run | Pytest log — location: — |
| DEMO-02 | Preserve existing data | Repeat immediately after seeding and modify threshold | No duplicate readings or replacement of settings | Not recorded | Not run | Pytest log — location: — |
| DEMO-03 | Generate actual alert | Low DO scenario | Existing actual threshold logic creates a DO warning | Not recorded | Not run | Pytest log — location: — |
| DEMO-04 | Prevent unintended seeding | No confirmation or non-development environment | No writes | Not recorded | Not run | Pytest log — location: — |
| DEMO-05 | Isolate physical equipment | Connected aerator | Seeder refuses | Not recorded | Not run | Pytest log — location: — |
| DEMO-06 | Avoid overlapping history | Existing recent observation | Seeder refuses without deletion | Not recorded | Not run | Pytest log — location: — |
| DEMO-07 | Isolate source identity | Synthetic P001 source submitted to hybrid pond | HTTP 422, no write | Not recorded | Not run | Pytest log — location: — |
| DEMO-08 | Preserve transactional integrity | Roll back after seeding | All new readings, context and thresholds rolled back | Not recorded | Not run | Pytest log — location: — |
| DEMO-09 | Verify actual model inference | Self-trained local artifact and seeded history | Numeric DO forecast stored and returned. Other forecasts unavailable when not published. A connected physical aerator withdraws the demo forecast | Not recorded | Not run | Pytest log — location: — |

## Interactive telemetry

Preconditions: Isolated test fixture and the documented model environment. Reference: `backend/tests/test_demo_scenario.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| SCN-01 | Prevent future or duplicate observations | Seed history one minute before current time. Request decline. | Waiting status, no new reading, next origin exactly five minutes after latest. | Not recorded | Not run | Pytest log — location: — |
| SCN-02 | Maintain cadence and provenance | Seed declining history five minutes before current time. Advance decline and repeat immediately. | One new reading at the due origin, DO 4.5, all three measurements explicitly simulated, repeat adds zero. | Not recorded | Not run | Pytest log — location: — |
| SCN-03 | Explicit synthetic catch-up | Seed 15 minutes before current time. Request decline without catch-up, then with it. | First request refuses. Second appends three observations with DO 4.8, 4.8 and 4.5. | Not recorded | Not run | Pytest log — location: — |
| SCN-04 | Resolve actual warning | Seed low history five minutes before current time with default threshold. Advance recovery. | Synthetic DO 4.2 and existing actual DO alert resolves. | Not recorded | Not run | Pytest log — location: — |
| SCN-05 | Isolate physical equipment | Seed history, mark demo aerator connected, request hold. | Refusal with no new readings. | Not recorded | Not run | Pytest log — location: — |
| SCN-06 | Restrict execution environment | Seed in development, switch to production and request hold. | Refusal with no writes. | Not recorded | Not run | Pytest log — location: — |
| SCN-07 | Bound synthetic catch-up | Seed more than six hours before current time and request catch-up. | Refusal without history changes. | Not recorded | Not run | Pytest log — location: — |
| SCN-08 | Verify bounded scenarios | Call value generator near decline and recovery limits. | DO changes toward respective limits, hold preserves values, pH and temperature unchanged. | Not recorded | Not run | Pytest log — location: — |
| SCN-09 | Refresh actual model output | Advance seeded history and run the locally trained model. Read existing prediction service. | Numeric prediction refers to new reading, matches saved forecast, deployment eligibility false. | Not recorded | Not run | Pytest log — location: — |
| SCN-10 | Reject incompatible evidence | Change latest pH evidence to observed-unverified and request hold. | Refusal with no new reading. | Not recorded | Not run | Pytest log — location: — |
| SCN-11 | Preserve transactions | Advance a due origin and roll back the transaction. | Original 73 readings and 219 evidence records remain. | Not recorded | Not run | Pytest log — location: — |

## Predictive warnings

Preconditions: Isolated test fixture and the documented model environment. Reference: `backend/tests/test_demo_predictive_alerts.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| AI-WARN-01 | Create a predictive warning | Seed DO 4.8 and publish 3.8 against minimum 4.0 | Active predictive alert with synthetic source and target, linked recommendations, no actual alert or invented observation | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-02 | Avoid duplicate warnings | Reconcile the same current forecast twice | One stored alert, no duplicate | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-03 | Resolve superseded warnings | Replace warning with a normal prediction | Prior alert resolved, no predictive recommendation | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-04 | Prioritize actual alerts | Seed current DO 3.8 and publish low forecast | Actual alert takes precedence, no duplicate predictive recommendation | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-05 | Reject invalid latest history | Append a newer invalid DO reading | Old warning no longer active in read view, no recommendation, explicit reconciliation resolves stored record | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-06 | Invalidate outdated threshold assessment | Change minimum threshold after prediction | Stored warning no longer current | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-07 | Enforce development opt-in | Disable demo inference | No active demonstration predictive warning or recommendation | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-08 | Preserve transaction integrity | Roll back forecast publication | Both forecast and associated warning absent | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-09 | Isolate pond scope | Publish P001 demonstration forecast with another pond present | Other pond receives no predictive alert | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-10 | Verify trained-model warning | Run the self-trained artifact on declining seed | Numerical forecast below demo threshold and matching stored warning, repeat is idempotent | Not recorded | Not run | Pytest output and model manifest — location: — |
| AI-WARN-11 | Expire stale warnings | Advance the freshness-check clock six minutes | Stale forecast is not an active warning | Not recorded | Not run | Pytest output — location: — |
| AI-WARN-12 | Project notification freshness | Read alert notification before and after disabling demo inference | Notification reflects current or resolved warning without mutating database on read | Not recorded | Not run | Pytest output — location: — |

## Auxiliary publication

Preconditions: Isolated test fixture and the documented model environment. Reference: `backend/tests/test_demo_auxiliary.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| BE-AUX-01 | Independent publication | Seed P001 and publish pH and temperature | Only those forecasts are available | Not recorded | Not run | `test_parameter_independent_publication` — location: — |
| BE-AUX-02 | Version isolation | pH with a temperature model version | Refused | Not recorded | Not run | `test_bad_parameter_version_rejected` — location: — |
| BE-AUX-03 | Scope | Request hybrid pH or temperature or P001 salinity history | Refused | Not recorded | Not run | `test_hybrid_and_salinity_history_rejected` — location: — |
| BE-AUX-04 | Independent read-side validity | Invalidate newest pH measurement | pH hidden, temperature remains valid | Not recorded | Not run | `test_bad_ph_input_hides_only_ph_forecast` — location: — |
| BE-AUX-05 | Actual model persistence | Seed fresh P001 and publish each trusted artifact twice | One prediction per parameter and origin | Not recorded | Not run | `test_real_auxiliary_models_and_idempotency` — location: — |

## Software controller

Preconditions: Isolated test fixture and the documented model environment. Reference: `backend/tests/test_demo_aerator.py`.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| AER-SIM-01 | Idle behavior | Seed P001 and poll with no command | No command or event is generated | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-02 | Authorized ON and OFF | Queue each command through the existing command service and poll twice | Queued, dispatched, executed events with preserved actor. No duplicate event, no physical verification, model history remains readable | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-03 | Expiration | Queue a command with an elapsed expiry | Expired, no ON or OFF state claim | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-04 | Physical isolation | Mark aerator connected | Controller refuses | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-05 | Verified equipment isolation | Mark physical state verified | Controller refuses | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-06 | Environment and consent | Omit confirmation or use production | Controller refuses without changes | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-07 | Human authorization evidence | Insert a queued command without a human request event | Controller refuses without executing | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-08 | Measurement isolation | Add a manual reading to P001 | Controller refuses | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-09 | Independent recovery | Seed low DO, acknowledge ON, then manually advance recovery | Command does not change readings. Explicit recovery generates a new reading and resolves actual alert | Not recorded | Not run | Pytest log — location: — |
| AER-SIM-10 | Transaction integrity | Dispatch then roll back | Original queued command and original audit event remain | Not recorded | Not run | Pytest log — location: — |

## Browser predicted-risk workflow

Preconditions: Running local development services, seeded P001, fresh history, authenticated roles, and the relevant artifacts/controller. Reference: Browser and authenticated services.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| DEMO-WARN-01 | Dashboard and warning notification | Manager selects P001 with declining seed and current forecast | Dashboard shows predicted risk, synthetic source and predicted-risk notification | Not recorded | Not run | Dashboard screenshot — location: — |
| DEMO-WARN-02 | Manager assignment | Manager assigns field check from predictive alert to active operator | Assigned action linked to predictive alert, visible to operator | Not recorded | Not run | Manager and operator screenshots — location: — |
| DEMO-WARN-03 | Operator completion | Operator completes predictive field check | Completed treatment history, no fabricated actual baseline or impact claim | Not recorded | Not run | Treatment detail and notification — location: — |
| DEMO-WARN-04 | Treatment evaluation with actual alert | Publish actual low synthetic DO and later recovery, link actual alert treatment to validated recheck | Actual alert and existing treatment evaluation reflect the synthetic readings, not physical aerator performance | Not recorded | Not run | Alert and treatment history screenshots — location: — |
| DEMO-WARN-05 | Withdraw stale warning | Stop runner until forecast becomes stale | No current predicted-risk recommendation, prior warning remains in notification history | Not recorded | Not run | Dashboard and API responses — location: — |

## Browser auxiliary forecasts

Preconditions: Running local development services, seeded P001, fresh history, authenticated roles, and the relevant artifacts/controller. Reference: Browser and publisher.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| MAN-AUX-01 | Browser integration | Start the three-model runner with fresh P001 history, log in and select P001 | Three numerical demonstration forecasts, salinity unavailable, no automatic aerator command | Not recorded | Not run | Screenshot of metrics and trend charts, publisher output — location: — |

## Browser control and treatment

Preconditions: Running local development services, seeded P001, fresh history, authenticated roles, and the relevant artifacts/controller. Reference: Browser, controller and scenario publisher.

| ID | Objective | Input and procedure | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|---|---|
| AER-MAN-01 | Browser command workflow | Manager requests ON while controller runs | Actual API request, simulated acknowledgment and unverified ON visible. Capture command ID and controller log | Not recorded | Not run | Browser screenshot and audit IDs — location: — |
| AER-MAN-02 | Treatment feedback | Link an actual alert to a field check, record completion and associate a later valid synthetic recheck | Evaluation improved when distance to threshold decreases. Capture before/after values and treatment history | Not recorded | Not run | Browser screenshot and audit IDs — location: — |
| AER-MAN-03 | Predictive-only evaluation | Complete a predictive-alert field check without an actual-alert baseline | Evaluation unavailable, not an invented improvement | Not recorded | Not run | Browser screenshot and audit IDs — location: — |
