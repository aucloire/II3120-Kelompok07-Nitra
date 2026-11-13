"""app/models/monitoring.py"""

from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Pond(Base):
    __tablename__ = "ponds"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. P001
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    commodity: Mapped[str | None] = mapped_column(String(60))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # e.g. SEN-001
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('iot', 'manual', 'simulation')", name="ck_readings_source_type"
        ),
        CheckConstraint(
            "validation_status IN ('pending', 'valid', 'invalid')",
            name="ck_readings_validation_status",
        ),
        CheckConstraint(
            "device_id IS NOT NULL OR source_identifier IS NOT NULL",
            name="ck_readings_source_identified",
        ),
        Index("ix_readings_pond_recorded_at", "pond_id", "recorded_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False
    )
    device_id: Mapped[str | None] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT"), nullable=True
    )
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_identifier: Mapped[str | None] = mapped_column(String(80))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    validation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )


class Measurement(Base):
    __tablename__ = "measurements"
    __table_args__ = (
        UniqueConstraint("reading_id", "parameter_code", name="uq_measurements_reading_param"),
        CheckConstraint(
            "parameter_code IN ('DO', 'PH', 'TEMPERATURE', 'SALINITY')",
            name="ck_measurements_parameter_code",
        ),
        CheckConstraint(
            "validation_status IN ('pending', 'valid', 'invalid')",
            name="ck_measurements_validation_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reading_id: Mapped[str] = mapped_column(
        ForeignKey("readings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parameter_code: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(16))  # PH has no unit
    validation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )
    validation_reason: Mapped[str | None] = mapped_column(String(240))


class Threshold(Base):
    __tablename__ = "thresholds"
    __table_args__ = (
        UniqueConstraint("pond_id", "parameter_code", name="uq_thresholds_pond_param"),
        CheckConstraint(
            "parameter_code IN ('DO', 'PH', 'TEMPERATURE', 'SALINITY')",
            name="ck_thresholds_parameter_code",
        ),
        CheckConstraint(
            "min_value IS NOT NULL OR max_value IS NOT NULL",
            name="ck_thresholds_has_bound",
        ),
        CheckConstraint(
            "min_value IS NULL OR max_value IS NULL OR min_value <= max_value",
            name="ck_thresholds_bounds_order",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False
    )
    parameter_code: Mapped[str] = mapped_column(String(16), nullable=False)
    min_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    max_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    unit: Mapped[str | None] = mapped_column(String(16))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    updated_by_id: Mapped[str | None] = mapped_column(String(36))
