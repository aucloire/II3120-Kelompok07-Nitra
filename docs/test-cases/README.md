# Nitrá verification and evidence

Choose the relevant guide:

| Scope | Guide |
|---|---|
| Backend API, authentication and database acceptance | [Backend acceptance plan](acceptance-test-plan.md) |
| AI models, synthetic telemetry, predictions, warnings, role workflow and software control | [AI and software demonstration](ai-demonstration.md) |
| Historical forecasting methods and quality audits | [Research methodology](../../ai/forecasting/README.md) and [results](../../ai/forecasting/RESULTS.md) |
| Physical ESP32 tests | [Physical sensor testing](../../iot/esp32/physical/TESTING.md) |

For each case record ID, requirement, prerequisites, input, procedure, expected and actual results, status, date, tester, source commit, environment and evidence location. Store relevant terminal output and screenshots under `docs/evidence/` or an approved evidence location. Redact secrets. Local Docker, CI, SQLite, PostgreSQL and physical testing are distinct sources of evidence.

Backend unit and API tests are under `backend/tests/`. The fast acceptance suite uses isolated SQLite. The PostgreSQL acceptance runner (`python -m app.scripts.run_acceptance` inside the backend container) creates a temporary `nitra_acceptance_...` database. `AC-07` verifies the 18 documented business method/path pairs through OpenAPI rather than assuming all FastAPI route objects have `.path`.

Invalid, missing or stale data remains unavailable rather than safe by default. Evaluate AI models against persistence per parameter and horizon with explicit split design. Synthetic data must remain distinct from physical readings. Queued requests, software controller acknowledgment, and verified physical equipment state are different claims. Record dashboard and end-to-end results only after executing those scenarios. A synthetic treatment improvement does not establish physical aerator effectiveness.
