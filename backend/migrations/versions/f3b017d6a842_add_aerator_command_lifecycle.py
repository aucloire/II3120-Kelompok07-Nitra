import sqlalchemy as sa
from alembic import op

revision = "f3b017d6a842"
down_revision = "e3a017c5d921"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "aerators",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("pond_id", sa.String(32), sa.ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("connection_status", sa.String(20), nullable=False, server_default=sa.text("'unknown'")),
        sa.Column("reported_state", sa.String(20), nullable=False, server_default=sa.text("'unknown'")),
        sa.Column("last_reported_at", sa.DateTime(timezone=True)),
        sa.Column("confirmation_level", sa.String(30), nullable=False, server_default=sa.text("'unavailable'")),
        sa.Column("physical_state_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.CheckConstraint(
            "connection_status IN ('unknown', 'connected', 'disconnected')",
            name="ck_aerators_connection_status",
        ),
        sa.CheckConstraint(
            "reported_state IN ('unknown', 'on', 'off')",
            name="ck_aerators_reported_state",
        ),
        sa.CheckConstraint(
            "confirmation_level IN ('unavailable', 'controller_reported', 'physical_verified')",
            name="ck_aerators_confirmation_level",
        ),
        sa.CheckConstraint(
            "physical_state_verified = false OR confirmation_level = 'physical_verified'",
            name="ck_aerators_verified_consistency",
        ),
    )
    op.create_index("ix_aerators_pond_id", "aerators", ["pond_id"])
    op.create_table(
        "aerator_commands",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pond_id", sa.String(32), sa.ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("aerator_id", sa.String(32), sa.ForeignKey("aerators.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("target_state", sa.String(3), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("related_action_id", sa.String(36), sa.ForeignKey("actions.id", ondelete="RESTRICT")),
        sa.Column("idempotency_key", sa.String(128)),
        sa.Column("command_status", sa.String(20), nullable=False, server_default=sa.text("'queued'")),
        sa.Column("confirmation_level", sa.String(30), nullable=False, server_default=sa.text("'unavailable'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("aerator_id", "idempotency_key", name="uq_aerator_commands_request_key"),
        sa.CheckConstraint("target_state IN ('on', 'off')", name="ck_aerator_commands_target_state"),
        sa.CheckConstraint(
            "command_status IN ('queued', 'dispatched', 'executed', 'failed', 'expired')",
            name="ck_aerator_commands_status",
        ),
        sa.CheckConstraint(
            "confirmation_level IN ('unavailable', 'controller_reported', 'physical_verified')",
            name="ck_aerator_commands_confirmation_level",
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_aerator_commands_expiry_order"),
    )
    op.create_index(
        "ix_aerator_commands_aerator_created", "aerator_commands", ["aerator_id", "created_at"]
    )
    op.create_index(
        "ux_aerator_commands_one_inflight",
        "aerator_commands",
        ["aerator_id"],
        unique=True,
        postgresql_where=sa.text("command_status IN ('queued', 'dispatched')"),
        sqlite_where=sa.text("command_status IN ('queued', 'dispatched')"),
    )
    op.create_table(
        "aerator_command_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("command_id", sa.String(36), sa.ForeignKey("aerator_commands.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("actor_role", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('queued', 'dispatched', 'executed', 'failed', 'expired')",
            name="ck_aerator_command_events_status",
        ),
        sa.CheckConstraint(
            "actor_role IN ('manager_key', 'system', 'controller')",
            name="ck_aerator_command_events_actor_role",
        ),
    )
    op.create_index("ix_aerator_command_events_command_id", "aerator_command_events", ["command_id"])


def downgrade() -> None:
    op.drop_index("ix_aerator_command_events_command_id", table_name="aerator_command_events")
    op.drop_table("aerator_command_events")
    op.drop_index("ux_aerator_commands_one_inflight", table_name="aerator_commands")
    op.drop_index("ix_aerator_commands_aerator_created", table_name="aerator_commands")
    op.drop_table("aerator_commands")
    op.drop_index("ix_aerators_pond_id", table_name="aerators")
    op.drop_table("aerators")
