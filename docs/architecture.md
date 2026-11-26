# Nitrá architecture

The service design follows the BPMN, SOAML and business API contract in the course design report. This guide describes the implemented prototype and its integration boundaries. It does not replace the design contract.

## Application architecture

- Local deployment uses a FastAPI modular monolith, PostgreSQL, React/Vite, and a separate ESP32 or software telemetry source. The seven SOAML services are logical modules rather than seven independently deployed microservices.
- The 18 documented business endpoints are under `/api/v1`. Actual assessment is provided by `GET /ponds/{pondId}/readings/latest` rather than a separate assessment route. Authentication, staff, notifications, `/health` and `/ready` provide supporting functionality.
- Train the three synthetic models offline. An opt-in development worker publishes forecasts through the existing internal prediction service. GET requests read stored results rather than training or loading an estimator.
- Actual assessments remain available independently of AI. Forecast readiness, source compatibility, and freshness are evaluated per parameter. Missing or invalid data does not mean safe water quality.
- No AI output automatically authorizes aeration. Users confirm commands. `202 Accepted` indicates queuing, not execution or verified physical state.

## Implemented components

| Component | Functionality | Boundary |
|---|---|---|
| Monitoring and context | Ingest labeled readings, validate provenance and units, show history and thresholds | Software and physical measurements are distinct |
| AI | DO, pH and temperature forecasts on P001 from self-trained synthetic models | Synthetic domain only. Salinity unavailable. No physical model approved |
| Decision support | Actual alerts, DO predictive alerts, rule-based recommendations and notifications | Predictive warnings are not observed threshold violations |
| Treatment tracking | Manager/operator assignments, events, rechecks and evaluation | Evaluation requires measured baseline and recheck. Simulated improvement is not physical effectiveness |
| Aerator | Authorized requests, queue, lifecycle events and optional software controller | Simulator is unconnected to physical equipment. No automatic commands or verified physical state |
| Authentication | JWT, manager/operator roles and audit records | Prototype security. Public TLS, rate limiting, token revocation and per-pond authorization are outside current scope |
| Verification | Model, unit, API, acceptance and browser workflows | Execute the appropriate suite and record evidence. Physical testing remains separate |

## Data flow and isolation

```mermaid
flowchart LR
    S[Software telemetry] --> I[Ingestion and evidence]
    H[Physical ESP32 channels] --> I
    I --> DB[(PostgreSQL)]
    DB --> W[Development forecast worker]
    M[Trusted synthetic model artifacts] --> W
    W --> P[Prediction service]
    P --> DB
    DB --> API[Read and decision support APIs]
    API --> UI[Dashboard]
    UI --> C[Human-authorized command API]
    C --> DB
    DB --> A[Software aerator controller]
    A --> DB
```

P001 accepts the reserved synthetic demonstration source and uses the optional software controller. P-HYBRID is reserved for ESP32 pH and temperature readings and a separate synthetic DO source. Its dashboard suppresses forecasts and aerator control. The synthetic worker cannot publish auxiliary pH or temperature predictions on P-HYBRID. Historical research models remain offline and are not used by the worker. The controller never changes the measurement scenario. The presenter selects decline or recovery independently.

See the [AI overview](../ai/README.md), [software demonstration](../ai/demo/README.md), [IoT guide](../iot/README.md), [security guide](security.md), [verification guide](test-cases/README.md), and [business API contract](api-contract/README.md).
