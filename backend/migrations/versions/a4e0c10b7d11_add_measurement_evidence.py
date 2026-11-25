"""Add non-destructive measurement provenance sidecars.

Existing measurements are not backfilled with invented calibration or origin
claims. They remain stored without evidence rows (legacy/unverified); there is no new API.
"""

import sqlalchemy as sa
from alembic import op

revision = "a4e0c10b7d11"
down_revision = "f3b017d6a842"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "measurement_evidence",
        sa.Column(
            "measurement_id",
            sa.Integer(),
            sa.ForeignKey("measurements.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("record_kind", sa.String(24), nullable=False),
        sa.Column("input_decimal_text", sa.String(40), nullable=False),
        sa.Column("submitted_timestamp_with_offset", sa.String(48), nullable=False),
        sa.Column("declared_unit_token", sa.String(16)),
        sa.Column("quality_status", sa.String(32), nullable=False),
        sa.Column("quality_signals", sa.JSON(), nullable=False),
        sa.Column(
            "physical_unit_verification", sa.String(16),
            server_default=sa.text("'unverified'"), nullable=False,
        ),
        sa.Column(
            "clock_verification", sa.String(16),
            server_default=sa.text("'unverified'"), nullable=False,
        ),
        sa.Column(
            "calibration_verification", sa.String(16),
            server_default=sa.text("'unverified'"), nullable=False,
        ),
        sa.Column(
            "sensor_provenance_verification", sa.String(16),
            server_default=sa.text("'unverified'"), nullable=False,
        ),
        sa.CheckConstraint("record_kind = 'direct_input'", name="ck_measurement_evidence_kind"),
        sa.CheckConstraint(
            "quality_status IN ('observed_unverified', 'review_recommended', 'simulated')",
            name="ck_measurement_evidence_quality_status",
        ),
        sa.CheckConstraint(
            "physical_unit_verification = 'unverified' AND "
            "clock_verification = 'unverified' AND "
            "calibration_verification = 'unverified' AND "
            "sensor_provenance_verification = 'unverified'",
            name="ck_measurement_evidence_unverified",
        ),
    )


def downgrade() -> None:
    op.drop_table("measurement_evidence")
