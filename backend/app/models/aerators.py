from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Aerator(Base):
    __tablename__ = "aerators"
    __table_args__ = (
        CheckConstraint(
            "connection_status IN ('unknown', 'connected', 'disconnected')",
            name="ck_aerators_connection_status",
        ),
        CheckConstraint(
            "reported_state IN ('unknown', 'on', 'off')",
            name="ck_aerators_reported_state",
        ),
        CheckConstraint(
            "confirmation_level IN ('unavailable', 'controller_reported', 'physical_verified')",
            name="ck_aerators_confirmation_level",
        ),
        CheckConstraint(
            "physical_state_verified = false OR confirmation_level = 'physical_verified'",
            name="ck_aerators_verified_consistency",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    connection_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unknown'")
    )
    reported_state: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unknown'")
    )
    last_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmation_level: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'unavailable'")
    )
    physical_state_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )


class AeratorCommand(Base):
    __tablename__ = "aerator_commands"
    __table_args__ = (
        UniqueConstraint(
            "aerator_id", "idempotency_key", name="uq_aerator_commands_request_key"
        ),
        CheckConstraint(
            "target_state IN ('on', 'off')", name="ck_aerator_commands_target_state"
        ),
        CheckConstraint(
            "command_status IN ('queued', 'dispatched', 'executed', 'failed', 'expired')",
            name="ck_aerator_commands_status",
        ),
        CheckConstraint(
            "confirmation_level IN ('unavailable', 'controller_reported', 'physical_verified')",
            name="ck_aerator_commands_confirmation_level",
        ),
        CheckConstraint(
            "expires_at > created_at", name="ck_aerator_commands_expiry_order"
        ),
        Index("ix_aerator_commands_aerator_created", "aerator_id", "created_at"),
        Index(
            "ux_aerator_commands_one_inflight",
            "aerator_id",
            unique=True,
            postgresql_where=text("command_status IN ('queued', 'dispatched')"),
            sqlite_where=text("command_status IN ('queued', 'dispatched')"),
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    pond_id: Mapped[str] = mapped_column(
        ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False
    )
    aerator_id: Mapped[str] = mapped_column(
        ForeignKey("aerators.id", ondelete="RESTRICT"), nullable=False
    )
    target_state: Mapped[str] = mapped_column(String(3), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    related_action_id: Mapped[str | None] = mapped_column(
        ForeignKey("actions.id", ondelete="RESTRICT")
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    command_status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'queued'")
    )
    confirmation_level: Mapped[str] = mapped_column(
        String(30), nullable=False, server_default=text("'unavailable'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AeratorCommandEvent(Base):
    __tablename__ = "aerator_command_events"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'dispatched', 'executed', 'failed', 'expired')",
            name="ck_aerator_command_events_status",
        ),
        CheckConstraint(
            "actor_role IN ('manager_key', 'manager', 'operator', 'system', 'controller')",
            name="ck_aerator_command_events_actor_role",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    command_id: Mapped[str] = mapped_column(
        ForeignKey("aerator_commands.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
