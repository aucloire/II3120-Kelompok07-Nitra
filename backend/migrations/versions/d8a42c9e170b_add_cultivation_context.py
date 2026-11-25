import sqlalchemy as sa
from alembic import op

revision = "d8a42c9e170b"
down_revision = "b7f42a610d02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("pond_contexts") as batch:
        batch.add_column(sa.Column("stocking_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("feeding_frequency_per_day", sa.Integer(), nullable=True))
        batch.create_check_constraint(
            "ck_pond_contexts_feeding_frequency",
            "feeding_frequency_per_day IS NULL OR feeding_frequency_per_day BETWEEN 0 AND 24",
        )


def downgrade() -> None:
    with op.batch_alter_table("pond_contexts") as batch:
        batch.drop_constraint("ck_pond_contexts_feeding_frequency", type_="check")
        batch.drop_column("feeding_frequency_per_day")
        batch.drop_column("stocking_date")
