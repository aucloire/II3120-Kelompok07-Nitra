"""merge measurement evidence and existing schema

Revision ID: c0d6b3e2bce3
Revises: a3c01f6e2d94, a4e0c10b7d11
Create Date: 2026-11-25 05:45:35.583188

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c0d6b3e2bce3'
down_revision: Union[str, None] = ('a3c01f6e2d94', 'a4e0c10b7d11')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
