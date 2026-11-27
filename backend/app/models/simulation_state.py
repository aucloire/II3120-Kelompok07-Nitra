from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SimulationState(Base):
    __tablename__ = "hosted_demo_state"
    __table_args__ = (
        CheckConstraint("pond_id = 'P001'", name="ck_hosted_demo_pond"),
        CheckConstraint("mode IN ('automatic', 'stable', 'decline', 'hold', 'recover')", name="ck_hosted_demo_mode"),
        CheckConstraint("cycle_step >= 0", name="ck_hosted_demo_cycle"),
    )

    pond_id: Mapped[str] = mapped_column(ForeignKey("ponds.id", ondelete="RESTRICT"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="automatic")
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    resume_pending: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cycle_step: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    changed_by_id: Mapped[str | None] = mapped_column(ForeignKey("app_users.id", ondelete="RESTRICT"))
