import os
from urllib.parse import urlsplit


def database_url() -> str:
    return os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://nitra:change_this_local_only@localhost:5433/nitra",
    )


def app_env() -> str:
    return os.getenv("APP_ENV", "development").strip().lower()


def cors_origins() -> list[str]:
    raw = os.getenv("NITRA_CORS_ORIGINS")
    if raw is None:
        raw = "http://localhost:5174,http://127.0.0.1:5174" if app_env() == "development" else ""
    result = [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()]
    for origin in result:
        parsed = urlsplit(origin)
        if (
            origin == "*"
            or parsed.scheme not in ("http", "https")
            or not parsed.netloc
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or "*" in origin
        ):
            raise ValueError("NITRA_CORS_ORIGINS must contain exact HTTP(S) origins")
        if app_env() != "development" and parsed.scheme != "https":
            raise ValueError("Non-development CORS origins require HTTPS")
    return result


def validate_security_config() -> None:
    cors_origins()
    if app_env() != "development":
        from app.core.security import _jwt_secret, token_ttl_minutes

        _jwt_secret()
        token_ttl_minutes()
