# Authentication and integration security

Nitrá applies application-level access control within the scope of a supervised academic prototype. The additional hosted environment retains the same business roles and source policies.

## Account configuration

Set `NITRA_JWT_SECRET` to a unique random secret of at least 32 bytes. Generate a suitable value locally using a cryptographically secure generator, for example:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`NITRA_CORS_ORIGINS` contains comma-separated exact browser origins, for example `http://localhost:5174,http://127.0.0.1:5174` in local development. Production requires HTTPS origins. CORS configuration is evaluated when FastAPI starts. Recreate the local backend or deploy a new hosted backend after changing its configuration.

After `alembic upgrade head`, create local accounts interactively:

```powershell
docker compose exec backend python -m app.scripts.create_user --username nitra-manager --role manager
docker compose exec backend python -m app.scripts.create_user --username nitra-operator --role operator
```

Passwords are entered interactively and must not be passed as command-line arguments or committed to Git. Existing accounts can use `--reset-password` with the intended role. The `app_users` table stores Argon2id password hashes. The initializer does not create default user credentials. For hosted accounts, follow the [database migration and initialization guide](../backend/migrations/README.md).

## User authentication and authorization

Use `POST /api/v1/auth/login` to obtain a time-limited JWT and supply it as `Authorization: Bearer <token>`. The React application retains the access token in browser `sessionStorage`, verifies the user through `/api/v1/auth/me`, and clears the session on logout or expiry. Tokens and passwords are excluded from evidence captures.

| Capability | Manager | Operator |
|---|---|---|
| Read monitoring data and forecasts | Yes | Yes |
| Record permitted actions and manual readings | Yes | Yes |
| Update treatment progress | Yes | Own assigned or unassigned treatment, subject to existing workflow checks |
| Authorize an aerator request | Yes | Yes |
| Configure thresholds and pond context | Yes | No |
| Assign field checks and manage invitations | Yes | No |

Manual readings are subject to the pond's source policy. A legacy `X-Operator-Key` cannot queue an aerator command. Invalid bearer credentials never fall back to legacy keys. Shared legacy manager, operator and ingestion keys are restricted to development compatibility. Device-specific credentials follow the separate source authentication policy below.

## Presenter access

Presenter access is an additional permission rather than a third business role. Create a designated manager account through the existing account administration script and obtain its immutable ID from the intended database using an authorized administrative query:

```sql
SELECT id, username, role, is_active
FROM app_users
WHERE username = 'demo.presenter'
```

Configure `NITRA_DEMO_PRESENTER_USER_IDS` with that account ID. Multiple IDs may be separated by commas. Local and hosted accounts have independent IDs. Apply configuration changes through a backend restart or a new hosted deployment.

The frontend route `/demo-control` requires a valid session. The backend independently verifies the allowlist for `GET /api/v1/demo/control` and `PATCH /api/v1/demo/control`. Both business roles can invoke the authenticated tick interface when hosted simulation is enabled. Access to the regular dashboard does not confer permission to change scenarios. Concurrent presenters share one P001 scenario state. Separate accounts support attribution of scenario changes, and a designated controller can coordinate presentation activity.

## Source authentication

For registered IoT devices, `NITRA_IOT_API_KEYS_JSON` maps exact `deviceId` values to unique secrets of at least 16 characters. Supply the matching credential through `X-Device-Key`. This device-specific mechanism is supported in the hosted environment. In development, `NITRA_SIMULATION_API_KEYS_JSON` can similarly restrict synthetic senders by `sourceIdentifier`. The legacy shared ingestion fallback is development-only. Bearer tokens do not authorize device impersonation.

External simulation submissions are restricted to development. The hosted internal publisher is separately authorized through authenticated tick requests and the configured demonstration database. P001 rejects external reading submissions in hosted mode. Hosted hybrid DO is likewise isolated from external synthetic publishers when enabled.

## Hosted environment and scope

- Use platform HTTPS endpoints, exact CORS origins and secure server-side environment variables. The local Docker Compose environment is intended for development, with the physical node reference scoped to a trusted private LAN.
- Store database connections, device keys and JWT signing secrets in private environment configuration. Do not expose them in React/Vite variables or Git. The hosted release uses an explicitly named demonstration database. Preview deployments require separate database credentials or restricted execution. Existing deployments retain their own environment configuration.
- `X-Request-ID` identifies requests and audit log entries. Audit records exclude HTTP bodies, query strings, passwords and credential headers.
- `action_events.actor_user_id` and `aerator_command_events.actor_user_id` identify the authenticated user for bearer-authorized operations. Legacy key requests do not identify an individual user. Scenario updates record the changing account ID.
- The prototype scope comprises role-based access and source-scoped authentication. Enterprise identity management, account recovery, login rate limiting, token revocation, per-pond authorization and comprehensive key lifecycle management are outside this scope.
- Software aerator acknowledgments are restricted to the designated unconnected equipment. `202 Accepted`, `queued` and simulated `executed` do not establish physical operation. The software controller reports `physicalStateVerified=false`.

See the [integration contract](integration-contracts.md) and [demonstration guide](../ai/demo/README.md) for configuration and verification.
