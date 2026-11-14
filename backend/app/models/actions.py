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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class TreatmentAction(Base):
    __tablename__ = "actions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'assigned', 'in_progress', 'completed', 'cancelled')",
            name="ck_actions_status",
        ),
        CheckConstraint(
            "evaluation_status IN ('pending', 'unavailable', 'improved', 'unchanged', 'worsened')",
            name="ck_actions_evaluation_status",
        ),
        Index("ix_actions_pond_created", "pond_id", "created_at"),
        Index("ix_actions_pond_status", "pond_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False
    )
    decision_type: Mapped[str] = mapped_column(String(60), nullable=False)
    action_type: Mapped[str | None] = mapped_column(String(60))
    assignee_id: Mapped[str | None] = mapped_column(String(36))
    alert_id: Mapped[str | None] = mapped_column(
        ForeignKey("alerts.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(2000))
    aerator_id: Mapped[str | None] = mapped_column(String(32))
    aerator_command_id: Mapped[str | None] = mapped_column(String(36))
    recheck_reading_id: Mapped[str | None] = mapped_column(
        ForeignKey("readings.id", ondelete="RESTRICT")
    )
    performed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evaluation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'")
    )
    evaluation_parameter_code: Mapped[str | None] = mapped_column(String(16))
    evaluation_before_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    evaluation_after_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ActionEvent(Base):
    __tablename__ = "action_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('created', 'updated')", name="ck_action_events_type"),
        Index("ix_action_events_action_created", "action_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action_id: Mapped[str] = mapped_column(
        ForeignKey("actions.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    notes: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
