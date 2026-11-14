import sqlalchemy as sa
from alembic import op

revision = "a3c01f6e2d94"
down_revision = "f3b017d6a842"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("username", sa.String(80), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('manager', 'operator')", name="ck_app_users_role"),
    )
    with op.batch_alter_table("action_events") as batch:
        batch.add_column(
            sa.Column(
                "actor_user_id", sa.String(36),
                sa.ForeignKey("app_users.id", ondelete="SET NULL", name="fk_action_events_actor_user_id"),
            )
        )
    with op.batch_alter_table("aerator_command_events") as batch:
        batch.add_column(sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("app_users.id", ondelete="SET NULL", name="fk_aerator_events_actor_user_id")))
        batch.drop_constraint("ck_aerator_command_events_actor_role", type_="check")
        batch.create_check_constraint(
            "ck_aerator_command_events_actor_role",
            "actor_role IN ('manager_key', 'manager', 'system', 'controller')",
        )


def downgrade() -> None:
    with op.batch_alter_table("aerator_command_events") as batch:
        batch.drop_constraint("ck_aerator_command_events_actor_role", type_="check")
        batch.create_check_constraint(
            "ck_aerator_command_events_actor_role",
            "actor_role IN ('manager_key', 'system', 'controller')",
        )
        batch.drop_column("actor_user_id")
    with op.batch_alter_table("action_events") as batch:
        batch.drop_column("actor_user_id")
    op.drop_table("app_users")
