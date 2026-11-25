from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class PondContext(Base):
    __tablename__ = "pond_contexts"
    __table_args__ = (
        CheckConstraint(
            "estimated_biomass_kg IS NULL OR estimated_biomass_kg >= 0",
            name="ck_pond_contexts_biomass_nonnegative",
        ),
        CheckConstraint(
            "feeding_frequency_per_day IS NULL OR feeding_frequency_per_day BETWEEN 0 AND 24",
            name="ck_pond_contexts_feeding_frequency",
        ),
        CheckConstraint(
            "aerator_status IN ('unknown', 'on', 'off')",
            name="ck_pond_contexts_aerator_status",
        ),
        CheckConstraint(
            "aerator_status_source IN ('unavailable', 'manual_report')",
            name="ck_pond_contexts_aerator_status_source",
        ),
    )

    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="CASCADE"), primary_key=True
    )
    culture_stage: Mapped[str | None] = mapped_column(String(60))
    stocking_date: Mapped[date | None] = mapped_column(Date)
    feeding_frequency_per_day: Mapped[int | None] = mapped_column(Integer)
    estimated_biomass_kg: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    last_feeding_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    aerator_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'unknown'")
    )
    aerator_status_source: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'unavailable'")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
