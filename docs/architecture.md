# Nitrá architecture

The service architecture follows the BPMN, SOAML and REST API specifications in the II3120 Project Report (Laporan Tugas Besar II3120), particularly its service and system design sections. This guide describes the implemented prototype and its integration boundaries without replacing the report's business contract.

## Application architecture

Nitrá implements the seven logical SOAML services as modules of a single FastAPI application rather than independently deployed microservices. React/Vite provides the user interface, and PostgreSQL persists measurements, forecasts, treatment records and service state.

| Component | Local demonstration | Hosted demonstration |
|---|---|---|
| Frontend | React/Vite in Docker Compose | Cloudflare Pages |
| Backend | FastAPI in Docker Compose | FastAPI on Vercel |
| Database | Local PostgreSQL | PostgreSQL on Neon |
| Synthetic telemetry | Explicitly enabled local worker | Internal publisher triggered by authenticated requests |
| AI inference | Trusted local trained model artifacts | Exported Random Forest JSON evaluated within the backend |
| Aerator controller | Explicitly enabled software worker | Internal software controller for authorized pending commands |

The hosted environment is an additional means of accessing and demonstrating the prototype. Deployment supplements the academic implementation and testing scope and does not replace the local verification environment.

The 18 original business operations remain under `/api/v1`. Actual assessment is provided by `GET /ponds/{pondId}/readings/latest`. Authentication, staff, notifications, health checks and hosted simulation control are supporting interfaces. See the [API contract](api-contract/README.md).

## Implemented components and scope

| Component | Functionality | Prototype boundary |
|---|---|---|
| Monitoring and context | Ingest labeled readings, validate units and plausibility, show history and thresholds | Synthetic and physical source identities remain distinct |
| AI | DO, pH and temperature forecasts on P001 using models trained on synthetic trajectories | One-hour forecasts within the synthetic domain. Salinity is outside the forecast scope |
| Decision support | Actual alerts, DO predictive alerts, rule-based recommendations and notifications | Predictive warnings are distinct from observed threshold violations |
| Treatment tracking | Manager/operator assignments, events, rechecks and evaluation | Evaluation uses a linked actual-alert baseline and subsequent valid recheck. Synthetic improvement is not evidence of physical effectiveness |
| Aerator | Human-authorized requests, queue, lifecycle events and software acknowledgments | Unconnected software equipment. Physical actuation and autonomous commands are outside the scope |
| Authentication | JWT, manager/operator roles, presenter account allowlist and audit records | Application access control for a supervised prototype |
| Verification | Model, unit, API, acceptance and browser workflows | Physical hardware acceptance and field model validation are separate activities |

Actual threshold assessments remain independent of AI. Forecast eligibility, source compatibility and freshness are evaluated per parameter. Missing or invalid data is represented as unavailable rather than safe water quality.

## Hosted data flow

```mermaid
flowchart LR
    UI[Authenticated dashboard and presenter] --> API[FastAPI routes]
    API --> S[Internal synthetic publisher]
    S --> I[Ingestion and evidence]
    I --> DB[(PostgreSQL)]
    DB --> F[Eligible forecast history]
    M[Trained Random Forest JSON] --> F
    F --> P[Prediction service]
    P --> DB
    DB --> R[Monitoring and decision support]
    R --> UI
    UI --> C[Human-authorized command API]
    C --> DB
    DB --> A[Software aerator controller]
    A --> DB
    API --> A
```

Authenticated active browser sessions request `POST /api/v1/demo/tick`. The backend serializes simulation updates through database row locks, advances due observations and evaluates eligible forecasts. The internal prediction service persists results and related DO predictive alerts. GET handlers read stored predictions rather than training a model or running inference. The software controller advances only existing authorized commands. A `202 Accepted` response establishes queuing, not physical execution.

P001 starts with 2,016 synthetic five-minute reading batches, or 6,048 measurements. Updates use a nominal five-minute cadence. Catch-up is limited to 12 observations per request. Extended inactivity may leave gaps, and an explicit pause does not backfill paused time. Scenario state is shared across presenters and stored in PostgreSQL. Without active requests, the hosted prototype does not operate as a continuous background monitoring service.

## Separation of AI and IoT demonstrations

P001 provides a controlled synthetic domain for repeatable evaluation of forecasting, alert generation, treatment tracking and human-authorized software aeration. Its reserved source is `SIM-DEMO-001`. Scenario changes are independent of aerator acknowledgments.

P-HYBRID provides a separate integration environment for the ESP32 pH and temperature channels (`SEN-HYBRID-001`) and synthetic DO (`SIM-DO-001`). The separation maintains source provenance and prevents uncontrolled changes in physical sensor data from being treated as inputs within the synthetic model's training domain. The hosted hybrid publisher generates DO independently of physical pH and temperature, without operational AI forecasts or aerator controls. Its physical firmware reference is scoped to supervised private-network integration. Direct hosted hardware transport and field validation are distinct activities.

Local development workers remain available for isolated demonstrations. Historical research models remain offline and do not publish application predictions. The architecture preserves the distinction between software verification, sensor integration and physical validation.

See the [AI overview](../ai/README.md), [software demonstration](../ai/demo/README.md), [IoT guide](../iot/README.md), [security guide](security.md), [verification guide](test-cases/README.md) and [business API contract](api-contract/README.md).
