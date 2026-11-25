import sqlalchemy as sa
from alembic import op

revision = "e9b53da0271c"
down_revision = "d8a42c9e170b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("aerator_command_events") as batch:
        batch.drop_constraint("ck_aerator_command_events_actor_role", type_="check")
        batch.create_check_constraint(
            "ck_aerator_command_events_actor_role",
            "actor_role IN ('manager_key', 'manager', 'operator', 'system', 'controller')",
        )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT COUNT(*) FROM aerator_command_events WHERE actor_role = 'operator'")).scalar():
        raise RuntimeError("Downgrade would invalidate existing operator audit records")
    with op.batch_alter_table("aerator_command_events") as batch:
        batch.drop_constraint("ck_aerator_command_events_actor_role", type_="check")
        batch.create_check_constraint(
            "ck_aerator_command_events_actor_role",
            "actor_role IN ('manager_key', 'manager', 'system', 'controller')",
        )
