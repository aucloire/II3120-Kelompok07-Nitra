# Nitrá verification and evidence

Choose the relevant guide:

| Scope | Guide |
|---|---|
| Backend API, authentication and database acceptance | [Backend acceptance plan](acceptance-test-plan.md) |
| AI models, synthetic telemetry, predictions, warnings, role workflow and software control | [AI and software demonstration](ai-demonstration.md) |
| Implementation optimization, browser E2E and network evidence | [Optimization and release verification](optimization-verification.md) |
| Historical forecasting methods and quality audits | [Research methodology](../../ai/forecasting/README.md) and [results](../../ai/forecasting/RESULTS.md) |
| Physical ESP32 tests | [Physical sensor testing](../../iot/esp32/physical/TESTING.md) |

For each case record ID, requirement, prerequisites, input, procedure, expected and actual results, status, date, tester, source commit, environment and evidence location. Store relevant terminal output and screenshots under `docs/evidence/` or an approved evidence location. Redact secrets. Local Docker, CI, SQLite, PostgreSQL and physical testing are distinct sources of evidence.

Backend unit and API tests are under `backend/tests/`. The fast acceptance suite uses isolated SQLite. The PostgreSQL acceptance runner (`python -m app.scripts.run_acceptance` inside the backend container) creates a temporary `nitra_acceptance_...` database. `AC-07` verifies the 18 documented business method/path pairs through OpenAPI rather than assuming all FastAPI route objects have `.path`.

Invalid, missing or stale data remains unavailable rather than safe by default. Evaluate AI models against persistence per parameter and horizon with explicit split design. Synthetic data must remain distinct from physical readings. Queued requests, software controller acknowledgment, and verified physical equipment state are different claims. Record dashboard and end-to-end results only after executing those scenarios. A synthetic treatment improvement does not establish physical aerator effectiveness.

## Additional hosted implementation baseline

The academic acceptance cases remain applicable to the business contract in the II3120 Project Report. The hosted environment extends the accessibility of the demonstration and adds verification of request-driven publication, presenter authorization and concurrency. It is supplementary to the required prototype and testing scope.

**Source commit:** `f62ebc3fda06d86c70162bf31737c6dcbcc4e817` (`main`, merged implementation of PR #15).

**Execution:** [GitHub Actions run 45964022786](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786), November 27, 2026. All six application CI jobs reported success in the inspected check metadata. The Cloudflare Pages check also reported success. These are suite-level results, not individual assertion counts or physical acceptance evidence.

| Evidence ID | Verification | Observed result | Evidence |
|---|---|---|---|
| RELEASE-BE | Ruff and backend pytest | Job succeeded | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786/job/140388297794) |
| RELEASE-PG | Alembic, business acceptance and hosted concurrency | Job succeeded | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786/job/140388297643) |
| RELEASE-UI | Frontend Node tests and production build | Job succeeded | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786/job/140388297647) |
| RELEASE-AI | Historical and synthetic AI test suites | Job succeeded | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786/job/140388297636) |
| RELEASE-IOT | Simulator and telemetry preflight | Job succeeded | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786/job/140388297372) |
| RELEASE-E2E | Isolated PostgreSQL IoT HTTP integration | Job succeeded | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45964022786/job/140388297638) |

Local model export reported 4,246 DO, 4,284 pH and 4,206 temperature parity cases, each with maximum absolute delta error of 0.0. The combined 12,736 cases establish numerical equivalence for the tested inputs, not field accuracy. Local regression, PostgreSQL concurrency and frontend tests were subsequently reported successful by the developer. The hosted deployment was reported successful. Preserve the actual execution logs, browser screenshots and sanitized API responses as separate evidence. Detailed hosted acceptance, including pause and resume, is recorded per case rather than inferred from CI or deployment success. The hardware protocol remains a separate verification environment.

## Recorded verification baseline

**Source commit:** `2dad42cf400a15030a3132fb1d4d52bb4da45dca` (`main`, after the AI and repository documentation merges).

**Execution:** [GitHub Actions run 45835063454](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454), November 26, 2026, 14:02–14:04 UTC (21:02–21:04 WIB). Executor: GitHub Actions. Environment: Ubuntu CI, Python 3.12, Node 22 and disposable PostgreSQL 16 where applicable. All six jobs and their relevant command steps reported success. These results were inspected through the Actions job metadata. Raw job logs and test counts were not retrieved. This is suite-level execution evidence, not a claim that each assertion log was independently inspected.

| Evidence ID | Executed command or check | Observed result | Evidence |
|---|---|---|---|
| CI-BE | Backend `python -m ruff check app tests` and `python -m pytest -q` | Both steps successful. Artifact-dependent tests are not enabled by this job. | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621328) |
| CI-PG | `python -m alembic upgrade head`, `python -m alembic check`, `python -m app.scripts.run_acceptance` | Migration/check and isolated PostgreSQL acceptance steps successful. | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620988) |
| CI-UI | `npm ci`, `npm run build` | Dependency installation and production build successful. No browser acceptance test is included. | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621093) |
| CI-IOT | `python -m unittest discover -s iot/simulator/tests -v`, `python -m unittest discover -s iot/tests -v` | Both suites successful. No physical hardware or Wokwi browser run. | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621052) |
| CI-E2E | `python -m app.scripts.run_iot_e2e` | Synthetic HTTP ingestion against isolated PostgreSQL successful. Not the complete AI/browser workflow. | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961620579) |
| CI-AI | `python -m unittest discover -s ai/forecasting/tests -v`, `python -m unittest discover -s ai/demo/tests -v` | Both suites successful. Demo tests train temporary synthetic models as needed. Not a validation of physical ponds. | [Job](https://github.com/aucloire/II3120-Kelompok07-Nitra/actions/runs/45835063454/job/139961621575) |

The [acceptance matrix](acceptance-test-plan.md) records eight passing cases. The [AI demonstration matrix](ai-demonstration.md) records all 89 automated cases as passed based on the local logs and retains nine browser cases as developer reports of varying completeness. These are documentation scenario counts, not a count of all test executions. Earlier browser observations used pre-merge feature revisions and are not independently evidenced on the merged revision. Physical hardware acceptance remains deferred.


## Recorded local regression

Evidence archive: `Nitra-Automated-Evidence.zip` (retained outside Git by the team). SHA-256: `a14ea9a15bd8debb4239a5d9ddde2d27e9ee8612d3bd17875c62fbb0db0080a1`. The uploaded archive was inspected, including `environment.txt`, `execution-index.csv`, all 11 command logs and three model manifests. Tested HEAD: `2dad42cf400a15030a3132fb1d4d52bb4da45dca`. The three test-documentation files had uncommitted changes, with no runtime changes listed. Executor: local developer. Execution: November 26, 2026, 21:37:10–21:42:33 WIB. Docker client/server 29.7.2, Compose 5.5.0, Python 3.12.16 and pytest 9.2.0 in backend tests. All 11 command exit codes were zero.

| Check | Observed result | Evidence file |
|---|---|---|
| Backend lint | All checks passed | `backend-lint.log` |
| Backend tests | 207 passed, 5 skipped, 1 warning | `backend-tests.log` |
| PostgreSQL acceptance | 8 passed, 1 warning | `postgres-acceptance.log` |
| Frontend build | Build succeeded | `frontend-build.log` |
| Historical AI | 304 tests, OK | `historical-ai.log` |
| Synthetic AI | 30 tests, OK | `demo-ai.log` |
| Trained-artifact integration | 59 passed, 2 warnings | `artifact-integration.log` |
| IoT simulator | 53 tests, OK | `iot-simulator.log` |
| Telemetry preflight | 46 tests, OK | `iot-preflight.log` |
| Wokwi relay | 20 tests, OK | `wokwi-relay.log` |
| IoT HTTP E2E | 10 passed | `iot-e2e.log` |

737 successful test executions across the nine test suites, not 737 unique cases. Five skips in ordinary backend testing were resolved by the separate artifact-enabled run, without deleting the original skip evidence. Starlette TestClient emitted a dependency deprecation warning. Docker progress on stderr was wrapped as `NativeCommandError` by Windows PowerShell, but the recorded commands completed with zero exit codes. The logs mix text encodings due to PowerShell redirection. Native hardware checks, PlatformIO compilation and browser acceptance are not evidenced in this archive.

| Original skipped test | Dedicated retest result |
|---|---|
| `test_real_artifact_round_trip` | PASSED (`artifact-integration.log`) |
| `test_real_auxiliary_models_and_idempotency` | PASSED (`artifact-integration.log`) |
| `test_real_model_after_advance` | PASSED (`artifact-integration.log`) |
| `test_real_model_creates_warning` | PASSED (`artifact-integration.log`) |
| `test_trained_model_from_seeded_history` | PASSED (`artifact-integration.log`) |

### Recorded model evaluation

Source: the three manifests in the archive's `models/` directory. Each model uses 36/12/12 disjoint training/validation/test scenarios, with 9,540/3,180/3,180 windows respectively. Model selection is based on validation MAE. All predict 60 minutes ahead from twelve five-minute observations. Software versions in the manifests: scikit-learn 1.9.1 and NumPy 2.5.5.

| Parameter | Validation persistence MAE | Validation Ridge MAE | Validation RF MAE | Test persistence MAE | Test RF MAE | Test persistence RMSE | Test RF RMSE | Test MAE reduction |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| DO | 0.631014 | 0.358876 | 0.262313 | 0.589651 | 0.237082 | 0.715613 | 0.376538 | 59.7929% |
| PH | 0.135841 | 0.069721 | 0.052959 | 0.125432 | 0.051409 | 0.157573 | 0.082302 | 59.0146% |
| TEMPERATURE | 0.497280 | 0.280967 | 0.226645 | 0.494674 | 0.194565 | 0.638394 | 0.311540 | 60.6680% |

| Model version | Manifest | Artifact SHA-256 |
|---|---|---|
| `demo-do-random-forest-v1` | `models/do-manifest.json` | `b706cd2c0080ab1f656068b5f1b20eb7dcb42670da842b826ae472ac6532d5fb` |
| `demo-ph-random-forest-v1` | `models/ph-manifest.json` | `020554db16b196b681ed9005a1aee1d83ae312cf6d54ee58a8317f847376cb39` |
| `demo-temperature-random-forest-v1` | `models/temperature-manifest.json` | `ce168ac3ff0626b16a884a12c577bc13a791f977ab7b587d50cc0c0cfcd9d8c5` |

All three selected Random Forest and declare `scope=synthetic_demonstration_only`, `deploymentEligible=false`. DO errors are in mg/L, pH errors in pH units and temperature errors in °C. The manifests report synthetic test performance, not field accuracy. The archive contains manifests, not model binaries or raw datasets, so the recorded artifact checksums are metadata rather than independently recomputed binary hashes. Historical research test success is not a fresh evaluation of every historical dataset.

### Status definitions

| Status | Meaning |
|---|---|
| CI suite passed | The test is mapped to a successfully executed CI command. Individual test output has not been retrieved. |
| Skipped by CI design | The test requires an artifact or environment that the CI job does not supply. A dedicated local run is needed. |
| Reported pass | The developer reported completing the relevant checklist or operation. Raw evidence is not archived. |
| Reported workflow only / Reported partial | A broader workflow or part of the expected result was reported. Remaining case-specific checks require evidence. |
| Pass / Fail | A named case was executed and its actual result and supporting evidence were inspected. |
| Skip / Blocked / Not run | The case did not execute, could not execute, or has no execution result. Record the reason. |

Keep failed attempts, skipped tests and subsequent successful retests separate. Never convert a successful build, fixture or model metric into a claim about an untested browser or physical device.

## Coverage and test source index

The test implementations are the detailed, executable case specifications for every assertion, including parametrized inputs and fixtures. The matrices cover business acceptance and AI application scenarios. Use the source index below to locate the remaining module-level cases and collect their exact names and results from verbose test output. All input data in the software tests are fixtures, unless the test explicitly replays a local research dataset. The historical datasets are not required for ordinary unit tests.

| Area | Test source (repository-relative) | Verification objective | Evidence baseline |
|---|---|---|---|
| Authentication, registration, invitations | `backend/tests/test_auth_security.py`, `test_registration_invitations.py` | Role checks, login and rejection paths, invitation lifecycle | CI-BE |
| Monitoring and ingestion | `backend/tests/test_ingest_readings.py`, `test_monitoring_get.py`, `test_monitoring_models.py`, `test_internal_ingestion_evidence.py`, `test_hybrid.py` | Validation, timestamps, provenance, missing and stale readings, source separation | CI-BE |
| Thresholds and warnings | `backend/tests/test_thresholds.py`, `test_alerts_recommendations.py`, `test_notifications.py` | Threshold configuration, actual warning lifecycle, recommendations and notification state | CI-BE |
| Predictions and registry | `backend/tests/test_predictions.py`, `test_model_registry.py` | Per-parameter availability, persistence and compatibility rules | CI-BE |
| Treatment and assignments | `backend/tests/test_actions.py`, `test_assignment_notifications.py`, `test_treatment_workflow.py` | Role-scoped assignments, lifecycle, rechecks, evaluation, audit | CI-BE |
| Aerator | `backend/tests/test_aerator_control.py`, `test_operator_aerator_lifecycle.py` | Human authorization, command lifecycle, idempotency, role and audit checks | CI-BE |
| Context and device state | `backend/tests/test_cultivation_context.py`, `test_device_context.py` | Context updates, device/source freshness and status | CI-BE |
| Readiness and acceptance | `backend/tests/test_health.py`, `test_acceptance_workflow.py`, `test_iot_e2e_runner.py` | Health, API contract, isolated acceptance and runner safeguards | CI-BE, CI-PG |
| AI application | `ai/demo/tests/`, `backend/tests/test_demo_*.py` | Data, features, models, forecasts, provenance, predictive alerts and controller | CI-AI, CI-BE and local artifact-enabled tests |
| Hosted simulation and model export | `backend/tests/test_hosted_demo.py`, `test_hosted_model.py`, `test_hosted_postgres.py`, `ai/demo/tests/test_export_hosted.py` | Initialization, model representation, access control and concurrent publication | RELEASE-BE, RELEASE-PG, RELEASE-AI |
| Frontend utility tests | `frontend/src/polling.test.js`, `formatWib.test.js`, `frontend/scripts/profile-build.test.mjs` | Polling behavior, timestamp formatting and build profiling | RELEASE-UI |
| Historical AI research | `ai/forecasting/tests/` | Temporal splits, data quality, leakage, baselines, transfer, model selection, provenance, shadow diagnostics | CI-AI |
| IoT HTTP simulator | `iot/simulator/tests/`, `iot/tests/` | Request handling, synthetic scenarios, replay, source metadata and preflight | CI-IOT |
| IoT HTTP integration | `iot/e2e/test_http_integration.py` | Real HTTP ingestion and database integration with synthetic inputs | CI-E2E |
| Wokwi relay | `iot/esp32/wokwi/tests/` | Preview/frame validation, forwarding and rejection | 20 local tests passed (`wokwi-relay.log`) |
| Native measurement and firmware | `iot/esp32/physical/tests/test_measurement.cpp`, PlatformIO target | Native calibration math and serialization, firmware compilation | No execution evidence in recorded CI |
| Browser and physical workflows | [AI demonstration](ai-demonstration.md), [physical acceptance](../../iot/esp32/physical/TESTING.md) | End-to-end role workflows, software controller, separate hardware acceptance | Developer reports only for synthetic browser workflow. Hardware not run. |

In rows listing multiple backend test filenames, all filenames are relative to `backend/tests/`. The CI workflow and test source define the exact scope, rather than broad feature labels. The standalone Wokwi relay and native firmware checks are not included in the recorded CI workflow.

## Collect a complete local regression record

Run from the repository root on the intended merged checkout in Windows PowerShell. Docker Desktop must be running. Reuse the local research image and trusted artifacts trained using the [application demonstration](../../ai/demo/README.md). If they are missing, follow its training instructions before running the artifact-enabled suite. Ensure `.env` is configured for development, not a physical deployment. Stop scenario and controller workers before automated regression. Backend tests use their test fixtures and the acceptance/E2E runners use temporary databases. Do not remove the working database or volumes. The following block captures the command, timestamp, exit code and verbose result for each suite. A successful exit code is not proof that no tests were skipped. Review the summaries and record skip reasons.

```powershell
$repo = (Get-Location).Path
$commit = (git rev-parse HEAD).Trim()
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$evidence = Join-Path $repo "docs/evidence/$stamp-$($commit.Substring(0, 8))"
New-Item -ItemType Directory -Path $evidence -Force | Out-Null
@("commit=$commit", "started=$((Get-Date).ToString('o'))", "tester=$env:USERNAME") |
  Set-Content (Join-Path $evidence 'environment.txt')
git status --short | Add-Content (Join-Path $evidence 'environment.txt')
docker version --format '{{.Client.Version}} / {{.Server.Version}}' |
  Add-Content (Join-Path $evidence 'environment.txt')
docker compose version | Add-Content (Join-Path $evidence 'environment.txt')

function Invoke-NitraCheck {
    param([string]$Name, [string[]]$DockerArgs)
    $log = Join-Path $evidence "$Name.log"
    "Started: $((Get-Date).ToString('o'))" | Set-Content $log
    "Command: docker $($DockerArgs -join ' ')" | Add-Content $log
    & docker @DockerArgs 2>&1 | Tee-Object -FilePath $log -Append
    $code = $LASTEXITCODE
    "Exit: $code | Finished: $((Get-Date).ToString('o'))" | Add-Content $log
    [pscustomobject]@{ Check=$Name; ExitCode=$code; Log="$Name.log" } |
      Export-Csv (Join-Path $evidence 'execution-index.csv') -NoTypeInformation -Append
    if ($code -ne 0) { Write-Warning "$Name failed (exit $code)" }
}

$mount = "type=bind,source=$repo,target=/workspace"
$research = @('run','--rm','--mount',$mount,'-w','/workspace','nitra-ai-research:local')
$demo = @('compose','-f','docker-compose.yml','-f','ai/demo/compose.demo.yml','run','--rm',
  '-e','NITRA_DEMO_TEST_MODEL_DIR=/workspace/ai/artifacts/demo-do-model',
  '-e','NITRA_DEMO_TEST_AUX_ROOT=/workspace/ai/artifacts/demo-aux-models','demo-ai')

Invoke-NitraCheck 'backend-lint' @('compose','run','--rm','backend','python','-m','ruff','check','app','tests')
Invoke-NitraCheck 'backend-tests' @('compose','run','--rm','backend','python','-m','pytest','-vv','-rA','tests')
Invoke-NitraCheck 'postgres-acceptance' @('compose','run','--rm','backend','python','-m','app.scripts.run_acceptance')
Invoke-NitraCheck 'frontend-build' @('compose','run','--rm','frontend','sh','-c','npm ci && npm run build')
Invoke-NitraCheck 'historical-ai' ($research + @('python','-m','unittest','discover','-s','ai/forecasting/tests','-v'))
Invoke-NitraCheck 'demo-ai' ($research + @('python','-m','unittest','discover','-s','ai/demo/tests','-v'))
Invoke-NitraCheck 'artifact-integration' ($demo + @('python','-m','pytest','-vv','-rA',
  'backend/tests/test_demo_auxiliary.py','backend/tests/test_demo_forecast.py',
  'backend/tests/test_demo_history.py','backend/tests/test_demo_scenario.py',
  'backend/tests/test_demo_predictive_alerts.py','backend/tests/test_demo_aerator.py'))
Invoke-NitraCheck 'iot-simulator' ($research + @('python','-m','unittest','discover','-s','iot/simulator/tests','-v'))
Invoke-NitraCheck 'iot-preflight' ($research + @('python','-m','unittest','discover','-s','iot/tests','-v'))
Invoke-NitraCheck 'wokwi-relay' ($research + @('python','-m','unittest','discover','-s','iot/esp32/wokwi/tests','-v'))
Invoke-NitraCheck 'iot-e2e' @('compose','-f','docker-compose.yml','-f','iot/e2e/compose.e2e.yml',
  'run','--build','--rm','backend-iot-e2e')
Get-Content (Join-Path $evidence 'execution-index.csv')
```

The research image includes HTTP client dependencies used by the simulator tests. The ordinary demo model test command trains temporary auxiliary artifacts. To validate your saved auxiliary artifacts instead, use the artifact-root environment option in the [AI demonstration matrix](ai-demonstration.md). The dedicated integration run above must exercise all five artifact-dependent cases without skips. If any command fails, diagnose and record the failure, then rerun with a new evidence directory after correcting it. Run the optional native C++ and PlatformIO build commands in the [physical verification guide](../../iot/esp32/physical/TESTING.md) separately and capture their exit codes. Never mark hardware cases passed based on compilation.

Archive the three local model manifests (not the joblib files or raw datasets), library versions, metrics and model artifact SHA-256 values. The [demo model evaluation](../../ai/demo/README.md#model-design-and-evaluation) contains reference synthetic scores. Compare your own manifest results without substituting the reference values for your execution. The [historical research results](../../ai/forecasting/RESULTS.md) remain offline research, not field validation.

## Individual execution record

For each acceptance case, browser case, skipped test or failure that needs a report entry, use a separate record. Verbose automated logs may serve as evidence for multiple cases, with the exact test name or node ID as the locator. Do not replace earlier records with new results.

| Field | Record for this execution |
|---|---|
| Case ID / exact test node | |
| Requirement or feature | |
| Objective and preconditions | |
| Commit, environment, executor and timestamp | |
| Input, source and fixture or model version | |
| Procedure / exact command | |
| Expected result | |
| Actual result (including values and error messages) | |
| Status and reason for skip/block/failure | |
| Evidence file, log line, URL or screenshot ID | |
| Correction / retest reference (if applicable) | |

Use screenshots and the sanitized API/runner records described in the [browser evidence guide](ai-demonstration.md#manual-evidence-capture-and-acceptance). Keep model reference metrics distinct from application execution. Include a test summary with counts of actual passed, failed and skipped cases, the tested commit and evidence links in the submission report. Do not add the 98 specification IDs to pytest or unittest counts.

`docs/evidence/` is intentionally ignored by Git except for `.gitkeep`. A clean repository therefore does not prove that local logs are absent from every contributor's computer. Inspect and redact logs, manifests and screenshots before sharing them through an approved report evidence location. Never force-add raw logs, `.env`, keys or tokens. This tracked Markdown snapshot records the public-to-team Actions references without embedding credentials. When the final merged revision is tested again, record the new commit and run URL separately.
