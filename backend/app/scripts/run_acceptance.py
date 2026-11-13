import os
import subprocess
import sys
from secrets import token_hex

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from app.core.config import app_env, database_url


def main() -> int:
    url = make_url(database_url())
    if app_env() != "development" or url.get_backend_name() != "postgresql" or url.host != "db":
        print("Acceptance runner requires development Docker PostgreSQL at db.", file=sys.stderr)
        return 2

    name = f"nitra_acceptance_{token_hex(6)}"
    admin_engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    created = False
    try:
        with admin_engine.connect() as connection:
            connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
            created = True
        env = os.environ.copy()
        test_url = url.set(database=name).render_as_string(hide_password=False)
        env["DATABASE_URL"] = test_url
        env["NITRA_ACCEPTANCE_DATABASE_URL"] = test_url

        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, env=env)
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests/test_acceptance_workflow.py"],
            check=False,
            env=env,
        )
        return result.returncode
    finally:
        if created:
            try:
                with admin_engine.connect() as connection:
                    connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            finally:
                admin_engine.dispose()
        else:
            admin_engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
