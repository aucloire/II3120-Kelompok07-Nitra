# Database migrations

Alembic revisions in this directory define the database schema for Nitrá. The schema supports the original business services and the additional hosted simulation state. Revision `af873f954cd2` introduces the `hosted_demo_state` table. Apply migrations before starting a backend against a new or existing database.

## Local development

Run from the repository root with `.env` configured:

```powershell
docker compose up -d db
docker compose run --rm backend python -m alembic upgrade head
docker compose run --rm backend python -m alembic current
docker compose run --rm backend python -m alembic check
```

For the isolated local hosted demonstration, use the additional Compose configuration and named database described in the [demonstration guide](../../ai/demo/README.md#hosted-prototype). Use the same project and configuration for all subsequent commands. The ordinary development and acceptance environments remain separate.

## Additional hosted environment

The cloud deployment supplements the local academic demonstration. The release database is `nitra_demo_release` within the existing Neon project. Preserve the earlier database and deployment configuration for rollback. Use a direct Neon connection for administration and the pooled connection for application runtime. Both URLs must identify the same intended release database. For SQLAlchemy with psycopg, use the `postgresql+psycopg://` scheme and retain the provider's connection parameters.

Use an authorized local environment with the verified release source and its backend dependencies. The following PowerShell procedure reuses the local Docker image and overrides its database only for temporary administrative containers. The running local backend is unaffected.

```powershell
$secret = Read-Host "Direct Neon connection string" -AsSecureString
$env:DATABASE_URL = ([System.Net.NetworkCredential]::new('', $secret).Password) -replace '^postgresql://', 'postgresql+psycopg://'
Remove-Variable secret

$release = @(
    '--rm', '--no-deps',
    '-e', 'DATABASE_URL',
    '-e', 'APP_ENV=production',
    '-e', 'NITRA_ENABLE_HOSTED_DEMO=1',
    '-e', 'NITRA_ENABLE_DEMO_FORECASTS=0',
    '-e', 'NITRA_ENABLE_HOSTED_HYBRID_DO=1',
    '-e', 'NITRA_HOSTED_DEMO_DATABASE=nitra_demo_release'
)

docker compose run @release -T backend python -c "from app.core.config import validate_hosted_config; from app.db import get_engine; from sqlalchemy import text; validate_hosted_config(); c=get_engine().connect(); print(c.execute(text('SELECT current_database()')).scalar_one()); c.close()"
```

Verify that the output is `nitra_demo_release` before performing any write operation. Stop if the target differs. Then apply and inspect the schema:

```powershell
docker compose run @release -T backend python -m alembic upgrade head
docker compose run @release -T backend python -m alembic current
docker compose run @release -T backend python -m alembic check
```

On a clean release database, initialize the demonstration:

```powershell
docker compose run @release -T backend python -m app.scripts.initialize_hosted_demo --confirm-clean-demo-database
```

The initializer registers P001 and P-HYBRID, configures demonstration thresholds and context, creates persistent scenario state, and seeds 2,016 P001 reading batches with 6,048 synthetic measurements. A compatible initialized database returns `already_initialized` without adding history. An incompatible database is rejected. Initialization does not run automatically at application startup.

Create accounts through the same administrative environment. Passwords are entered interactively:

```powershell
docker compose run @release backend python -m app.scripts.create_user --username demo.manager --role manager
docker compose run @release backend python -m app.scripts.create_user --username demo.operator --role operator
docker compose run @release backend python -m app.scripts.create_user --username demo.presenter --role manager
```

Obtain the hosted presenter ID using the [security guide](../../docs/security.md#presenter-access), then configure the production backend according to the [hosted settings](../../ai/demo/README.md#hosted-configuration). Remove the temporary connection from the PowerShell environment after administration:

```powershell
Remove-Item Env:DATABASE_URL
```

A private `.env.cloud` may retain separate `DATABASE_URL` (pooled runtime) and `DIRECT_DATABASE_URL` (administrative convenience) values. The application reads `DATABASE_URL`, not `DIRECT_DATABASE_URL`. The root Compose file explicitly configures its local database URL, so an administrative run must supply the intended override. Keep all connection strings outside Git and public evidence.

## Schema verification and maintenance

Coordinate new schema revisions with the backend maintainer and preserve the [API contract](../../docs/api-contract/README.md). Review constraints, foreign keys and migration ordering before applying changes. Never reset or truncate a populated database to resolve a migration problem. Preserve the preceding database and configuration when changing the hosted release target. Verify schema compatibility before restoring an earlier deployment.

For isolated PostgreSQL acceptance testing, follow the [backend test plan](../../docs/test-cases/acceptance-test-plan.md). Migration success alone establishes schema compatibility, not complete application acceptance.
