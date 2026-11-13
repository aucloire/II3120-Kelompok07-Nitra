"""Import ORM models so Alembic can discover all tables."""

from app.models.monitoring import Device, Measurement, Pond, Reading, Threshold

__all__ = ["Pond", "Device", "Reading", "Measurement", "Threshold"]
