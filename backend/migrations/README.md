# Database migrations

Alembic revisions in this directory define the database schema for Nitrá. Apply all existing revisions to the local development database before starting the demonstration:

```powershell
docker compose up -d db
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend alembic current
```

Run from the repository root with `.env` configured. Coordinate any new schema revision with the backend maintainer and preserve the [API contract](../../docs/api-contract/README.md). Review constraints, foreign keys and migration ordering before applying changes. Never reset or truncate a populated database to resolve a migration problem.

For isolated PostgreSQL acceptance testing, follow the [backend test plan](../../docs/test-cases/acceptance-test-plan.md).
