"""batch1 add classes seat_layout json column

Revision ID: 20261215_07
Revises: 20261215_06
Create Date: 2026-12-15 18:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261215_07"
down_revision: str | None = "20261215_06"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("classes", sa.Column("seat_layout", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("classes", "seat_layout")
