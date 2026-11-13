from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        CheckConstraint(
            "parameter_code IN ('DO', 'PH', 'TEMPERATURE', 'SALINITY')",
            name="ck_predictions_parameter_code",
        ),
        CheckConstraint("horizon_minutes > 0", name="ck_predictions_positive_horizon"),
        CheckConstraint(
            "risk_status IN ('normal', 'warning', 'unavailable')",
            name="ck_predictions_risk_status",
        ),
        Index(
            "ix_predictions_pond_parameter_generated",
            "pond_id",
            "parameter_code",
            "generated_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False
    )
    parameter_code: Mapped[str] = mapped_column(String(16), nullable=False)
    predicted_value: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    target_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    horizon_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    source_reading_id: Mapped[str] = mapped_column(
        ForeignKey("readings.id", ondelete="RESTRICT"), nullable=False
    )
    risk_status: Mapped[str] = mapped_column(String(20), nullable=False)
    min_value_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    max_value_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
