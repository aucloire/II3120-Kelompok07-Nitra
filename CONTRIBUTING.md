# Contributing to Nitrá

Start with the [project overview](README.md), [architecture](docs/architecture.md) and [integration contracts](docs/integration-contracts.md). Consult the [frontend guide](frontend/README.md), [AI guide](ai/README.md) or [IoT guide](iot/README.md) for the relevant module. The II3120 Project Report defines the academic service design.

## Working conventions

- Work on a feature branch rather than directly on `main`. Suggested names include `feat/monitoring`, `feat/dashboard`, `feat/iot`, `feat/ai`, `fix/<issue>`, and `docs/<topic>`.
- Identify the module owner in the issue and review changes together before merging. The maintainer or lead developer approves architecture and API contract changes.
- Preserve the [business API contract](docs/api-contract/README.md), including the `/api/v1` prefix. Coordinate contract changes before implementing them.
- Preserve the distinction between `iot`, `manual`, and `simulation` readings. Use the appropriate authenticated source identity.
- Never turn a forecast into an automatic aerator command. Authorized users must decide whether to act. HTTP `202 Accepted` does not establish physical execution.
- Record test results only after running the tests. Include the commit, environment, and relevant evidence as described in the [verification guide](docs/test-cases/README.md).

## Definition of done

- Relevant requirements and service operations are identified.
- Normal and failure scenarios have appropriate tests.
- API behavior remains consistent with the design contract, or an approved change is documented in an architectural decision record.
- User-facing setup and operation instructions are updated.
- Exclude tokens, `.env` files, raw datasets, training trajectories, joblib artifacts and sensitive evidence from Git. The validated Random Forest JSON files in `backend/app/demo_models/` are the explicit deployment asset exception.

## Module responsibilities

| Area | Responsibilities |
|---|---|
| Lead / DevOps | Architecture, repository configuration, Docker, database, backend integration, CI |
| Frontend | React layout and application state using the backend contract |
| IoT | Monitoring ingestion, source identity, timestamps and device connectivity |
| AI | Data audit, temporal validation, parameter-specific forecasting, model eligibility metadata |
