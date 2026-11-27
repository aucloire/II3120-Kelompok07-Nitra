"""Persist the hosted synthetic demonstration controller state."""

import sqlalchemy as sa
from alembic import op

revision = "af873f954cd2"
down_revision = "f0a64be1382d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hosted_demo_state",
        sa.Column("pond_id", sa.String(32), sa.ForeignKey("ponds.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("resume_pending", sa.Boolean(), nullable=False),
        sa.Column("cycle_step", sa.Integer(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changed_by_id", sa.String(36), sa.ForeignKey("app_users.id", ondelete="RESTRICT")),
        sa.CheckConstraint("pond_id = 'P001'", name="ck_hosted_demo_pond"),
        sa.CheckConstraint("mode IN ('automatic', 'stable', 'decline', 'hold', 'recover')", name="ck_hosted_demo_mode"),
        sa.CheckConstraint("cycle_step >= 0", name="ck_hosted_demo_cycle"),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM hosted_demo_state")).scalar():
        raise RuntimeError("Refusing to remove initialized demonstration state")
    op.drop_table("hosted_demo_state")
