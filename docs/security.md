# Authentication and integration security

## Development environment

Set `NITRA_JWT_SECRET` to a unique random secret of at least 32 bytes, for example from `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

`NITRA_CORS_ORIGINS` is a comma-separated list of exact browser origins, e.g. `http://localhost:5174,http://127.0.0.1:5174`. It is evaluated when FastAPI starts. Recreate the backend container after changing it.

After `alembic upgrade head`, create a local account interactively:

```powershell
# Requires an interactive console

docker compose exec backend python -m app.scripts.create_user --username nitra-manager --role manager

docker compose exec backend python -m app.scripts.create_user --username nitra-operator --role operator
```

Passwords are entered interactively, not passed on the command line or included in `.env` or Git. Existing accounts can use `--reset-password`. The `app_users` table stores Argon2id hashes, not plaintext passwords.

Login:

```powershell
$credentials = Get-Credential -UserName 'nitra-manager' -Message 'Nitrá login'
$loginBody = @{ username = $credentials.UserName; password = $credentials.GetNetworkCredential().Password } | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8002/api/v1/auth/login -ContentType application/json -Body $loginBody
$headers = @{ Authorization = "Bearer $($login.accessToken)" }
Invoke-RestMethod -Uri http://localhost:8002/api/v1/auth/me -Headers $headers
Invoke-RestMethod -Uri http://localhost:8002/api/v1/ponds -Headers $headers
```

Do not write passwords directly in PowerShell commands or commit credentials to Git. Avoid logging or persisting the login request body. After use, remove the variables with `Remove-Variable credentials, loginBody, login, headers`.

With an authenticated user account, both manager and operator roles may read monitoring data, record permitted manual actions, update permitted treatment progress and explicitly submit aerator commands. Operators cannot assign field checks to other users. Managers additionally configure thresholds and pond context, assign field checks and manage invitations. An operator may update an assigned treatment only when it belongs to that operator or is unassigned. Manual readings are subject to the pond's source policy. Legacy API-key authorization is distinct from user-account authorization. In particular, a legacy `X-Operator-Key` cannot queue an aerator command. HTTP `Authorization: Bearer <token>` is supported alongside legacy headers, but a bad Bearer token never falls back to a legacy header. Legacy `X-Operator-Key`, `X-Manager-Key`, and `X-Device-Key` are accepted **only when `APP_ENV=development`** to keep earlier smoke tests and scripts functional.

For registered IoT device authentication, set `NITRA_IOT_API_KEYS_JSON` to a JSON mapping of the registered `deviceId` to a strong, unique secret. Once the mapping is configured, only keys matching that exact device are accepted. Likewise `NITRA_SIMULATION_API_KEYS_JSON` may restrict development simulators by `sourceIdentifier`. Neither mapping belongs in client-side JavaScript. Simulation submissions are disabled outside development.

## Integration and security boundaries

- Do **not** embed a shared device/operator/manager key or a JWT signing secret in React/Vite variables. Users should log in to receive their own short-lived bearer tokens. Keep bearer tokens in memory rather than permanent browser storage in this prototype.
- HTTPS/TLS termination is required before accessing the API across untrusted networks. The Docker Compose setup is for localhost development only.
- No seed accounts or default passwords are created.
- `X-Request-ID` identifies server requests and audit log entries. The audit logger deliberately omits HTTP bodies, query strings, passwords, and credential headers.
- `action_events.actor_user_id` and `aerator_command_events.actor_user_id` record the authenticated user when the operation uses a bearer token. Legacy development API-key requests have no attributable user identity.
- This is not production-ready identity management: login rate-limiting, account recovery, token revocation, external session management, per-pond user permissions, and TLS at a public ingress remain unimplemented.
- The opt-in software controller can acknowledge human-authorized commands for the reserved P001 demo aerator. Its physical connection remains disconnected and `physicalStateVerified=false`. Neither `202 Accepted`, `queued`, nor simulated `executed` establishes physical actuation. See the [demonstration guide](../ai/demo/README.md).
- Machine-to-machine ingestion is supported via source-scoped keys. Production-grade key lifecycle and rotation require additional controls.
