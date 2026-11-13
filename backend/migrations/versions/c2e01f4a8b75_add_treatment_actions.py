import sqlalchemy as sa
from alembic import op

revision = "c2e01f4a8b75"
down_revision = "b2d01a7c9e32"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pond_id", sa.String(32), sa.ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("decision_type", sa.String(60), nullable=False),
        sa.Column("action_type", sa.String(60)),
        sa.Column("assignee_id", sa.String(36)),
        sa.Column("alert_id", sa.String(36), sa.ForeignKey("alerts.id", ondelete="RESTRICT")),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("notes", sa.String(2000)),
        sa.Column("aerator_id", sa.String(32)),
        sa.Column("aerator_command_id", sa.String(36)),
        sa.Column("recheck_reading_id", sa.String(36), sa.ForeignKey("readings.id", ondelete="RESTRICT")),
        sa.Column("performed_at", sa.DateTime(timezone=True)),
        sa.Column("evaluation_status", sa.String(20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("evaluation_parameter_code", sa.String(16)),
        sa.Column("evaluation_before_value", sa.Numeric(10, 3)),
        sa.Column("evaluation_after_value", sa.Numeric(10, 3)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('pending', 'assigned', 'in_progress', 'completed', 'cancelled')",
            name="ck_actions_status",
        ),
        sa.CheckConstraint(
            "evaluation_status IN ('pending', 'unavailable', 'improved', 'unchanged', 'worsened')",
            name="ck_actions_evaluation_status",
        ),
    )
    op.create_index("ix_actions_pond_created", "actions", ["pond_id", "created_at"])
    op.create_index("ix_actions_pond_status", "actions", ["pond_id", "status"])
    op.create_table(
        "action_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("action_id", sa.String(36), sa.ForeignKey("actions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("notes", sa.String(2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("event_type IN ('created', 'updated')", name="ck_action_events_type"),
    )
    op.create_index(
        "ix_action_events_action_created", "action_events", ["action_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_action_events_action_created", table_name="action_events")
    op.drop_table("action_events")
    op.drop_index("ix_actions_pond_status", table_name="actions")
    op.drop_index("ix_actions_pond_created", table_name="actions")
    op.drop_table("actions")
