"""Development-only client API-key gates; not a production identity/RBAC system."""

import os
from secrets import compare_digest

from fastapi import HTTPException

from app.schemas.monitoring import SourceType


def authorize_ingest(
    source_type: SourceType,
    device_key: str | None,
    operator_key: str | None,
) -> None:
    """Require a distinct operator key for manual entry and ingest key for IoT/simulation."""
    if source_type is SourceType.MANUAL:
        environment_name = "NITRA_OPERATOR_API_KEY"
        supplied = operator_key
    else:
        environment_name = "NITRA_INGEST_API_KEY"
        supplied = device_key

    configured = os.getenv(environment_name)
    if configured is None or len(configured) < 16:
        raise HTTPException(
            status_code=503,
            detail="Development ingestion authentication is not configured",
        )
    if supplied is None or not compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="Invalid ingestion credentials")
