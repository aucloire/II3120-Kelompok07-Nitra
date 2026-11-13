import os


def database_url() -> str:
    return os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://nitra:change_this_local_only@localhost:5433/nitra",
    )


def app_env() -> str:
    return os.getenv("APP_ENV", "development")
