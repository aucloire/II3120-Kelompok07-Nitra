import os
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url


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


def hosted_enabled() -> bool:
    return (
        os.getenv("NITRA_ENABLE_HOSTED_DEMO") == "1"
        and app_env() in {"development", "production"}
        and os.getenv("VERCEL_ENV", "production") in {"production", "preview"}
    )


def validate_hosted_config() -> None:
    if os.getenv("NITRA_ENABLE_HOSTED_DEMO") != "1":
        return
    if not hosted_enabled():
        raise ValueError("Hosted demonstration is not permitted in this environment")
    if os.getenv("VERCEL_ENV") in {"production", "preview"} and app_env() != "production":
        raise ValueError("Vercel hosted demonstration requires APP_ENV=production")
    target = os.getenv("NITRA_HOSTED_DEMO_DATABASE", "")
    url = make_url(database_url())
    if (not target.startswith("nitra_demo_") or url.database != target
            or url.get_backend_name() != "postgresql"):
        raise ValueError("Hosted demonstration requires an explicitly named nitra_demo_ PostgreSQL database")
    preview = os.getenv("VERCEL_ENV") == "preview"
    if preview != target.startswith("nitra_demo_preview_"):
        raise ValueError("Hosted preview and release require different database names")
    if os.getenv("NITRA_ENABLE_DEMO_FORECASTS") == "1":
        raise ValueError("Local demonstration workers must be disabled in hosted mode")


def presenter_ids() -> set[str]:
    return {value.strip() for value in os.getenv("NITRA_DEMO_PRESENTER_USER_IDS", "").split(",") if value.strip()}


def hybrid_do_enabled() -> bool:
    return hosted_enabled() and os.getenv("NITRA_ENABLE_HOSTED_HYBRID_DO") == "1"


def validate_security_config() -> None:
    cors_origins()
    validate_hosted_config()
    if app_env() != "development":
        from app.core.security import _jwt_secret, token_ttl_minutes

        _jwt_secret()
        token_ttl_minutes()
