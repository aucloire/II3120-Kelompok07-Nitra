# Implementation optimization and release verification

This record supplements the existing verification baseline and documents the optimization work and local browser testing reported on 27 November 2026 (WIB). The measurements and observations below refer to their original local environment and precede the hosted simulation merge. The [additional verification baseline](README.md#additional-hosted-implementation-baseline) records the later merged revision and CI check results. Earlier automated, manual and hosted evidence remain separate execution records. The hosted environment extends access to the prototype without changing the original academic verification objectives.

## Implementation changes

| Area | Change and intended behavior |
|---|---|
| Polling | Serial scheduling per loop; 30 s monitoring and notifications, 60 s chart history, 120 s cultivation context, 30 s idle aerator and 5 s pending command polling. Scheduled requests pause while hidden and resume on visibility, subject to retry deadlines. No global request deduplication is claimed. |
| Network resilience | Bounded GET timeout (45 s), retry backoff capped at 120 s except longer server Retry-After, stop on permanent/authentication errors. Mutations are not automatically retried by this GET scheduler. |
| Targeted refresh | Chart parameter/range changes refresh history; context changes refresh context; thresholds/treatments refresh monitoring and aerator; manual readings refresh monitoring, history and aerator. Threshold changes invalidate affected predictions and recommendations pending refresh. |
| Database access | Batch latest prediction IDs and thresholds; join latest readings with applicable thresholds; reuse DO bounds and avoid unnecessary measurement queries when no eligible recommendation exists. Preserve ordering, scope, freshness and provenance. |
| Serverless connection management | For production pooled Neon endpoints only, SQLAlchemy uses pool_size=2, max_overflow=2, pool_timeout=20, retaining pool_pre_ping. This bounds connections per warm instance, not globally. Local and direct endpoints retain their existing pool behavior. |
| Notifications | Account-creation cutoff filters earlier resolved/expired warnings and earlier treatment/command events while retaining eligible active alerts. Existing role scopes and independent read receipts remain. Feed limit 100. No deletion of history. |
| Dashboard UX | User-scoped pond/chart preferences, sticky header, stable modal and notification layout, responsive chart and decision support, clearer treatment cancellation and optional recheck guidance. Cancellation is an authorized terminal transition, not an approval workflow. |
| Hybrid pond | Skip AER-001 status polling on P-HYBRID, which has no registered aerator; keep controls disabled. |
| Frontend profiling | Reuse bounded date formatters and shared number formatter; production manifest profiler reports raw and estimated gzip/Brotli asset sizes. |

SQL SELECT-count fixture expectations: latest predictions with four valid parameters 9 to 3; latest readings 3 to 2; recommendations with an eligible actual alert 5 to 3, or 5 to 2 on the no-eligible-alert path. These are code/fixture-level query counts, not measured Neon latency, production throughput or billing reductions. Demo predictive-alert paths have separate provenance checks. The earlier formatter microbenchmark is not a whole-application performance measurement.

## Browser acceptance record

Executor: local developer; Windows PowerShell / Docker Compose, local FastAPI and PostgreSQL, browser frontend at localhost:5174. Production Vite preview was used for performance tests and isolated aerator/recovery tests. The original project retained historical and manual readings; the isolated `nitra-final-e2e` project contained purely synthetic P001 history. The reports below are developer-confirmed checklists unless specifically identified as inspected network evidence. They are not independently observed screenshots or exact test node counts.

| ID | Scope | Result and evidence status |
|---|---|---|
| E2E-01 | Login, role access and invitation registration | Reported workflow; invitation registration and reuse rejection confirmed in E2E-04. No separate complete checklist count supplied. |
| E2E-02 | Synthetic monitoring, DO/pH/temperature predictions and predicted risk | Reported 10/10 checks passed. |
| E2E-03 | Predictive alert assignment, completion, notification and unavailable baseline evaluation | Reported 8/8 checks passed. |
| E2E-04 | New account notification cutoff, active alerts, invitation reuse, assignment and independent read receipts | Reported 9/9 checks passed, original project. |
| E2E-05 | Human-authorized ON, command lifecycle, audit and unverified software state | Reported 10/10 checks passed, isolated project. |
| E2E-06 | Actual-alert field check, recovery recheck, improved evaluation and OFF | Reported 12/12 checks passed, isolated project. |
| E2E-07 | Forecast expiry, rule-based fallback and recovery | Restoration confirmed by developer; full 10-item checklist not separately confirmed. Active predictive-warning withdrawal transition not independently established in this run. |
| E2E-08 | Responsive dashboard, modal/notification behavior, user preferences and accessibility checks | Reported 12/12 checks passed. |
| E2E-09 | Polling cadence, visibility, chart/context invalidation and production build profile | HARs inspected, bundle output and hidden duration reported. Hybrid fix reported complete after the original capture; no post-fix HAR supplied. |

The reported improvement in E2E-06 describes synthetic recheck measurements relative to the original alert threshold. The independently controlled scenario does not establish a causal relationship with software aerator activation. Physical equipment acceptance is separate and not established by these results.

### Earlier automated regression

The developer reported all 12 command exit codes zero for backend lint, backend tests, PostgreSQL acceptance, frontend tests/build/profile, historical AI, demo AI, demo worker build, artifact integration, IoT simulator, IoT preflight, Wokwi relay and IoT E2E. This run preceded subsequent treatment UI and hybrid polling corrections. Exact test counts, skip reasons and tested SHA for that run were not supplied. The older inspected baseline in [the evidence index](README.md) remains a separate execution. A final full rerun was explicitly deferred; CI on the proposed PR should be recorded separately. A successful suite exit does not establish that every optional artifact case executed.

## Network evidence

Only API requests were counted, not browser assets or non-API requests. HAR filenames below identify local captures supplied for review; raw HAR files are not tracked in Git. Request spans are differences between first and last start times, not controlled observation durations. Initial loads are included. The operator capture used P-HYBRID, not P001.

| Capture | API requests | HTTP 200 | Other | Observed request span |
|---|---:|---:|---:|---:|
| localhost.har (manager, P001) | 63 | 63 | 0 | 173.188 s |
| operator-idle.har (operator, P-HYBRID) | 62 | 61 | 1 x 404 | 151.262 s |
| manager-background.har (P001; mine=true indicates operator) | 12 | 12 | 0 | 0.019 s |
| chart-refresh.har | 14 | 14 | 0 | 2.673 s |
| context-refresh.har (retest) | 13 | 13 | 0 | 13.932 s |

- Operator monitoring and assignments: approximately 30.15–30.25 s; notifications 30.05–30.11 s; chart 60.05–60.24 s; context 120.10 s. Manager idle aerator and monitoring normally repeated around 30 s with a longer capture gap. Both idle captures show one auth/me and one pond-list request.
- Background capture contains a single resume burst of 12 GETs; developer confirmed approximately two minutes hidden. HAR alone does not encode hidden duration. The filename suggests manager but the assignment request indicates an operator session. No scheduled GETs were recorded during the reported hidden interval.
- Chart parameter change: one history GET after 13 initial GETs; no coincident unrelated refresh.
- Context retest: PATCH context followed by GET context 42 ms after PATCH start, both HTTP 200. Separate refresh burst starts 13.919 s after PATCH; its trigger is not established by the HAR. The earlier context capture lacked a mutation, so the retest is the evidence for the save path.
- The operator capture contains one 404 for P-HYBRID/AER-001/status, with no repeated attempt. The hybrid-specific skip fix was subsequently reported applied and verified, but a post-fix capture is not available. Preserve the pre-fix failure in the record.

### Estimated steady-state request volume

For an idle, continuously visible P001 dashboard with no mutation, open activity view, error backoff or visibility refresh, based on source intervals:

| Role | Original GET/min | Optimized GET/min | Original GET/hour | Optimized GET/hour | Estimated reduction |
|---|---:|---:|---:|---:|---:|
| Manager | 34 | 19.5 | 2040 | 1170 | 42.6% |
| Operator | 36 | 21.5 | 2160 | 1290 | 40.3% |

Optimized manager: seven monitoring resources twice/minute, context 0.5/min, history 1/min, notifications 2/min, idle aerator 2/min. Operator adds personal assignments twice/minute. Original rates reflect earlier source scheduling, not a measured baseline. Requests may be fewer due to serial completion time. Active aerator polling, open filtered notifications, and targeted invalidation add traffic. No measured hourly comparison, production capacity or cloud-cost savings are claimed.

### Production bundle profile

Developer supplied local production profiler output (bytes; decimal kB when converted):

| Asset | Raw | Gzip estimate | Brotli estimate |
|---|---:|---:|---:|
| JavaScript | 343815 | 105899 | 91141 |
| CSS | 38774 | 8540 | 7527 |
| SVG favicon | 591 | 353 | 314 |
| HTML | 465 | 335 | 206 |
| Entry graph | 383180 | 114792 | 98982 |
| All output | 383645 | 115127 | 99188 |

Entry graph covers static manifest dependencies, not HTML, out-of-manifest CSS-triggered requests or API calls. Compression is a local estimate, not HTTP transfer. No before-build profile was supplied; no bundle-size reduction is claimed. The profile preceded the hybrid polling correction.

Reproduce from the repository root against a local development Compose environment (stop an existing frontend before binding its host port):

```powershell
docker compose stop frontend
docker compose run --rm --service-ports frontend sh -c "npm ci && npm run build -- --manifest && npm run preview -- --host 0.0.0.0 --port 5173 --strictPort"
```

Open http://localhost:5174 (host 5174 maps to container 5173). In another terminal:

```powershell
docker compose run --rm --no-deps frontend node scripts/profile-build.mjs dist
```

For repeatable network comparison, clear the sanitized Network log after initial loading; capture each role on P001 for a fixed four-minute visible interval, then separately capture a two-minute hidden interval and return. Do not export authorization headers, credentials, invite codes, raw response bodies containing sensitive data or unsanitized HARs into Git. Capture endpoint, method, status and timestamps only where possible. Compare equivalent builds, roles, ponds and interaction conditions.

## Known limitations and release gates

- Manual observations are valid application data but outside the exclusively synthetic P001 controller history. Forecast reseeding cannot change the controller's whole-history guard. Use separate Compose projects and preserve source evidence.
- Forecast input freshness (five minutes) is distinct from ordinary reading freshness (normally 60 minutes). Missing forecasts do not imply safe water quality. Recovery requires a fresh compatible input window. Local workers use explicit catch-up, while hosted requests perform bounded catch-up and preserve explicit pause gaps.
- P-HYBRID is a separate sensor integration environment without aerator control. Synthetic model inference and software command execution are evidence of the demonstration workflow rather than physical forecasting accuracy or actuator effectiveness.
- The standalone development forecast and aerator workers remain restricted to development. The additional hosted publisher and software controller are explicitly enabled only in a compatible demonstration database. Do not connect physical equipment to P001. Record cloud configuration, smoke checks and browser observations separately from local performance measurements.
