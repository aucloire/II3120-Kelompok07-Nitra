from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(
            "alert_type IN ('actual', 'predictive')", name="ck_alert_type"
        ),
        CheckConstraint(
            "parameter_code IN ('DO', 'PH', 'TEMPERATURE', 'SALINITY')",
            name="ck_alert_parameter_code",
        ),
        CheckConstraint(
            "severity IN ('warning')", name="ck_alert_severity"
        ),
        CheckConstraint(
            "status IN ('active', 'resolved')", name="ck_alert_status"
        ),
        Index("ix_alerts_pond_status_triggered", "pond_id", "status", "triggered_at"),
        Index(
            "uq_alerts_active_actual_parameter",
            "pond_id",
            "parameter_code",
            unique=True,
            postgresql_where=text("status = 'active' AND alert_type = 'actual'"),
            sqlite_where=text("status = 'active' AND alert_type = 'actual'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False
    )
    alert_type: Mapped[str] = mapped_column(String(20), nullable=False)
    parameter_code: Mapped[str] = mapped_column(String(16), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    target_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reading_id: Mapped[str | None] = mapped_column(
        ForeignKey("readings.id", ondelete="RESTRICT")
    )
    measurement_id: Mapped[int | None] = mapped_column(
        ForeignKey("measurements.id", ondelete="RESTRICT")
    )
    observed_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    min_value_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    max_value_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_reading_id: Mapped[str | None] = mapped_column(
        ForeignKey("readings.id", ondelete="RESTRICT")
    )
