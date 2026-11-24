"""Run HTTP IoT E2E on a disposable PostgreSQL database, NEVER the demo DB.

Requires the explicitly enabled development Docker/CI environment. Creates a
random database, migrates it, runs HTTP tests, and force-drops only that DB.
"""

import os
import secrets
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url

from app.core.config import app_env, database_url

PREFIX = "nitra_iot_e2e_"


def validate_base_database(url: URL, *, enabled: str, expected_name: str) -> None:
    """Never create/drop databases without explicit opt-in and strict local guard."""
    if enabled != "1":
        raise ValueError("IoT E2E requires NITRA_E2E_ENABLE=1")
    if app_env() != "development":
        raise ValueError("IoT E2E requires APP_ENV=development")
    if (
        url.get_backend_name() != "postgresql"
        or url.host != "db"
        or url.port != 5432
        or not url.username
        or not url.password
        or not expected_name
        or url.database != expected_name
        or url.database.startswith(PREFIX)
    ):
        raise ValueError("IoT E2E requires the explicit local Docker PostgreSQL base database at db:5432")


def main() -> int:
    try:
        source_url = make_url(database_url())
        validate_base_database(
            source_url,
            enabled=os.getenv("NITRA_E2E_ENABLE", ""),
            expected_name=os.getenv("NITRA_E2E_BASE_DATABASE", ""),
        )
    except (ValueError, TypeError) as exc:
        print(f"E2E refused: {exc}", file=sys.stderr)
        return 2

    name = PREFIX + secrets.token_hex(8)
    admin_url = source_url.set(database="postgres")
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    created = False
    try:
        with admin_engine.connect() as db:
            db.exec_driver_sql(f'CREATE DATABASE "{name}"')
            created = True
        child_env = os.environ.copy()
        temporary_url = source_url.set(database=name).render_as_string(hide_password=False)
        child_env.update({
            "DATABASE_URL": temporary_url,
            "NITRA_E2E_TEST_DATABASE_URL": temporary_url,
            "NITRA_E2E_TEST_ENABLED": "1",
            "NITRA_JWT_SECRET": secrets.token_urlsafe(48),
            "NITRA_OPERATOR_API_KEY": secrets.token_urlsafe(32),
            "NITRA_E2E_SOURCE_KEY_A": secrets.token_urlsafe(32),
            "NITRA_E2E_SOURCE_KEY_B": secrets.token_urlsafe(32),
            "APP_ENV": "development",
        })
        import json
        child_env["NITRA_SIMULATION_API_KEYS_JSON"] = json.dumps({
            "SIM-E2E-A": child_env["NITRA_E2E_SOURCE_KEY_A"],
            "SIM-E2E-B": child_env["NITRA_E2E_SOURCE_KEY_B"],
        })
        # This URL is bound only inside the test process; never emitted in logs.
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                       env=child_env, check=True)
        test_path = Path("iot/e2e/test_http_integration.py")
        if not test_path.is_file():
            test_path = Path("../iot/e2e/test_http_integration.py")
        if not test_path.is_file():
            raise RuntimeError("IoT E2E test module not mounted/found")
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             str(test_path)],
            env=child_env, check=False,
        )
        return result.returncode
    finally:
        if created:
            try:
                with admin_engine.connect() as db:
                    # name comes exclusively from token_hex, not from user input.
                    db.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            finally:
                admin_engine.dispose()
        else:
            admin_engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
