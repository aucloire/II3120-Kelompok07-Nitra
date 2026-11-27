# Nitrá frontend

The frontend implements the monitoring and decision-support interface described in the II3120 Project Report. It uses React 19 and Vite 6 to present data from the FastAPI REST API. The dashboard is part of the academic prototype. The hosted deployment is an additional access mechanism for the same application.

## Operating environments

| Setting | Local integrated | Design preview | Hosted demonstration |
|---|---|---|---|
| `VITE_DEMO_MODE` | `false` | `true` | `false` |
| `VITE_HOSTED_DEMO` | `false` | `false` | `true` |
| `VITE_API_BASE_URL` | Local backend, default `http://localhost:8002/api/v1` | Not required for mock data | HTTPS backend URL ending in `/api/v1` |
| Data source | Authenticated backend and local publishers | Static design fixtures | Authenticated backend and internal publishers |
| Purpose | Integration and acceptance | Layout inspection only | Additional prototype demonstration |

The hosted configuration may also be evaluated locally using the isolated Compose environment in the [AI demonstration guide](../ai/demo/README.md#local-hosted-verification). The normal development environment and its workers remain independent. Static design fixtures are not evidence of backend integration.

## Setup and build

From the repository root, configure the backend, apply migrations and create manager and operator accounts using the [root setup guide](../README.md#8-instalasi-dan-konfigurasi-lokal) and [security guide](../docs/security.md). Start the existing Compose frontend service:

```powershell
docker compose up -d frontend
```

The default frontend URL is `http://localhost:5174`. In the separate hosted verification project, use `http://localhost:5176` and the corresponding backend on port 8004. The backend must allow the exact browser origin through CORS.

For standalone frontend development, use Node.js 22 as in CI. From `frontend/`, copy `.env.example` to `.env` and configure the intended API URL and mode:

```powershell
Copy-Item .env.example .env
npm ci
npm run dev
```

Vite configuration variables are public build inputs. Do not place database credentials, device keys or JWT signing secrets in them. For hosted builds, retain the existing Cloudflare Pages project, set the frontend root to `frontend`, use `npm run build`, and serve `dist`. Configure the production variables and rebuild when they change. The SPA entry point must be served for `/demo-control` as well as `/`. Keep preview execution isolated from the release database.

## User interaction and authorization

The dashboard at `/` presents the latest observations, parameter-specific forecasts, threshold assessments, historical charts, pond context, notifications, treatment history and available aerator controls. Backend authorization remains authoritative. Both manager and operator accounts use JWT sessions. Managers configure thresholds and context, assign field checks and manage invitations. Operators update their permitted treatment records. Both roles may submit human-authorized software aerator requests on an eligible pond.

`AuthGate.jsx` manages login, session expiry and user identity. Access tokens are held in browser `sessionStorage` and are removed on logout or session expiry. Use independent browser profiles or private sessions for simultaneous role demonstrations. The interface identifies unavailable values, invalid readings and stale data instead of treating their absence as a normal condition.

### Presenter controller

Open `/demo-control` on the same frontend origin and sign in with an allowlisted account. A presenter is ordinarily a manager account with additional account-ID authorization, not a third business role. Opening `/` still displays the normal dashboard. There is no automatic redirect or presenter menu in the dashboard.

The backend verifies the immutable account ID through `NITRA_DEMO_PRESENTER_USER_IDS`. See [presenter access](../docs/security.md#presenter-access) for account configuration. Multiple allowlisted accounts can use the controller concurrently. They share the same persisted P001 scenario. A designated presenter can coordinate changes during the demonstration.

| Scenario | Behavior |
|---|---|
| Automatic cycle | Advances through the configured synthetic cycle |
| Stable conditions | Moves toward stable synthetic conditions |
| Declining DO | Progressively reduces synthetic DO |
| Hold current conditions | Continues publishing observations while holding the current synthetic DO |
| Recovery | Progressively restores synthetic DO independently of aerator state |
| Pause telemetry | Suspends P001 observation and forecast publication without cancelling authorized software commands |

Resume retains the gap created by an explicit pause. Prediction availability depends on the next compatible input window. The controller is limited to the synthetic demonstration, and changes do not represent physical control.

## Data synchronization and visualization

| Mechanism | Behavior |
|---|---|
| Monitoring | Nominal 30-second refresh |
| Hosted P001 history | Nominal five-minute refresh and targeted updates |
| Ordinary history | Nominal one-minute refresh |
| Hosted simulation | Authenticated POST ticks with backend-directed scheduling |
| Visibility | Scheduled polling pauses while the document is hidden |
| Recovery from temporary failures | Serial polling, bounded exponential backoff and `Retry-After` support |
| History limits | Hosted P001 uses 100, 300 or 2,100 records for the 6H, 24H or 7D range respectively |
| Chart discontinuities | Hosted synthetic observations separated by more than 330 seconds form distinct line segments |
| Time display | WIB, with timezone-aware timestamps retained in the API |

The timing values describe nominal scheduling, not measured latency or a service-level guarantee. Polling resumes when the document becomes visible. A backend-directed tick advances due observations without duplicating concurrent writes. Inactive sessions do not constitute a continuous monitoring worker. The chart displays available validated points within the selected window rather than reconstructing missing data. Forecasts are distinct from observations and are shown only when eligible.

P001 provides the integrated synthetic AI workflow. P-HYBRID reserves pH and temperature for physical-source inputs and independently generated synthetic DO. The hybrid dashboard suppresses forecasts and aerator control to preserve the separate IoT integration scope. Salinity is outside the current measurement and prediction scope. See [architecture](../docs/architecture.md) and [integration contracts](../docs/integration-contracts.md).

## Verification

From `frontend/`:

```powershell
npm ci
node --test src/polling.test.js src/formatWib.test.js scripts/profile-build.test.mjs
npm run build
```

These commands verify utility behavior and production build compatibility. Functional acceptance uses the authenticated backend and existing business cases. Test the same assignment, notification, treatment, recheck and software controller workflows in the intended environment. Hosted-specific cases additionally cover presenter access, history, pause and resume. Record the environment and source revision. The [verification index](../docs/test-cases/README.md) and [optimization record](../docs/test-cases/optimization-verification.md) retain the corresponding evidence.

## Operational diagnosis

| Observation | Check |
|---|---|
| Presenter signs in and sees the regular dashboard | Open `/demo-control` directly |
| `Presenter permission required` | Compare the configured allowlist with the account ID in the intended database |
| `Hosted demonstration unavailable` | Verify explicit backend activation and compatible deployment environment |
| Browser cannot access API | Check the API base URL, backend readiness and exact CORS origin |
| Controller route returns a frontend page error | Check SPA fallback and the deployed frontend revision |
| Forecast unavailable after a pause | Allow compatible consecutive observations to accumulate and verify forecast freshness |

Use the [API contract](../docs/api-contract/README.md) for response semantics and [security guide](../docs/security.md) for access configuration. Do not disable authorization or relabel historical data to obtain a demonstration result.
