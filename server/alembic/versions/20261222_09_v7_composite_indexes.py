"""v7 add missing composite indexes for points, ai_tasks, notifications, audit_logs

Revision ID: 20261222_09
Revises: 20261215_08
Create Date: 2026-12-22 12:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261222_09"
down_revision: str | None = "20261215_08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_point_records_ws_class_void_rec",
        "point_records",
        ["workspace_id", "class_id", "is_voided", "recorded_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_ai_tasks_ws_status_created",
        "ai_tasks",
        ["workspace_id", "status", "created_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_notifications_ws_user_read_created",
        "notifications",
        ["workspace_id", "user_id", "is_read", "created_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_audit_logs_ws_created",
        "audit_logs",
        ["workspace_id", "created_at"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_ws_created", table_name="audit_logs", if_exists=True)
    op.drop_index("ix_notifications_ws_user_read_created", table_name="notifications", if_exists=True)
    op.drop_index("ix_ai_tasks_ws_status_created", table_name="ai_tasks", if_exists=True)
    op.drop_index("ix_point_records_ws_class_void_rec", table_name="point_records", if_exists=True)
