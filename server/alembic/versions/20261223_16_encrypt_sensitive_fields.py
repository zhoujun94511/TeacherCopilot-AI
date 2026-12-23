"""Encrypt guardian contacts, teacher notes and leave reasons at rest.

Revision ID: 20261223_16
Revises: 20261223_15
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op
from app.core.crypto import decrypt_secret, encrypt_field

revision: str = "20261223_16"
down_revision: str | None = "20261223_15"
branch_labels = None
depends_on = None

_COLUMNS = {
    "student_guardians": ("phone", "wechat", "address"),
    "students": ("teacher_note",),
    "leave_requests": ("reason",),
}
_PREFIX = "enc:"


def _rewrite(transform, *, encrypted: bool) -> None:
    conn = op.get_bind()
    for table, columns in _COLUMNS.items():
        for column in columns:
            rows = conn.execute(
                sa.text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL AND {column} <> ''")
            ).fetchall()
            for row_id, value in rows:
                if value.startswith(_PREFIX) is encrypted:
                    conn.execute(
                        sa.text(f"UPDATE {table} SET {column} = :v WHERE id = :i"),
                        {"v": transform(value), "i": row_id},
                    )


def upgrade() -> None:
    with op.batch_alter_table("student_guardians") as batch:
        batch.alter_column("phone", existing_type=sa.String(32), type_=sa.Text(), existing_nullable=True)
        batch.alter_column("wechat", existing_type=sa.String(64), type_=sa.Text(), existing_nullable=True)
    _rewrite(encrypt_field, encrypted=False)


def downgrade() -> None:
    _rewrite(decrypt_secret, encrypted=True)
    with op.batch_alter_table("student_guardians") as batch:
        batch.alter_column("phone", existing_type=sa.Text(), type_=sa.String(32), existing_nullable=True)
        batch.alter_column("wechat", existing_type=sa.Text(), type_=sa.String(64), existing_nullable=True)
