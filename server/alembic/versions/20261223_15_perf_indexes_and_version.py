"""add recitation_records.version, 7 composite/functional indexes, and PG partial unique indexes

Revision ID: 20261223_15
Revises: 20261222_09
Create Date: 2026-12-23 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261223_15"
down_revision: str | None = "20261222_09"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = sa.inspect(bind)

    # 1. Add optimistic concurrency version column to recitation_records
    rec_cols = {c["name"] for c in inspector.get_columns("recitation_records")}
    if "version" not in rec_cols:
        op.add_column(
            "recitation_records",
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        )

    # 2. Seven composite / functional indexes for high-frequency query paths
    op.create_index(
        "ix_sync_changes_ws_type_entity",
        "sync_changes",
        ["workspace_id", "entity_type", "entity_id"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_leave_requests_ws_cls_stu_status",
        "leave_requests",
        ["workspace_id", "class_id", "student_id", "status", "start_at", "end_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_attendance_sessions_ws_cls_date",
        "attendance_sessions",
        ["workspace_id", "class_id", "session_date", "deleted_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_notifications_ws_user_created",
        "notifications",
        ["workspace_id", "user_id", "created_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_sync_conflicts_ws_status_cls",
        "sync_conflicts",
        ["workspace_id", "status", "class_id"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_ai_tasks_ws_cls_status_created",
        "ai_tasks",
        ["workspace_id", "class_id", "status", "created_at"],
        unique=False,
        if_not_exists=True,
    )
    op.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_users_lower_username ON users (lower(username))"))

    # 3. PostgreSQL partial unique indexes for concurrency-safe uniqueness invariants
    if dialect == "postgresql":
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_students_active_class_sno "
                "ON students (workspace_id, class_id, student_no) "
                "WHERE deleted_at IS NULL AND student_no IS NOT NULL"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_student_guardians_primary "
                "ON student_guardians (student_id) "
                "WHERE deleted_at IS NULL AND is_primary = true"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_providers_ws_default "
                "ON ai_providers (workspace_id) "
                "WHERE is_default = true"
            )
        )
        op.execute(
            sa.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_eval_dim_ws_active_name "
                "ON evaluation_dimensions (workspace_id, lower(btrim(name))) "
                "WHERE is_active = true"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    inspector = sa.inspect(bind)

    if dialect == "postgresql":
        op.execute(sa.text("DROP INDEX IF EXISTS uq_eval_dim_ws_active_name"))
        op.execute(sa.text("DROP INDEX IF EXISTS uq_ai_providers_ws_default"))
        op.execute(sa.text("DROP INDEX IF EXISTS uq_student_guardians_primary"))
        op.execute(sa.text("DROP INDEX IF EXISTS uq_students_active_class_sno"))

    op.execute(sa.text("DROP INDEX IF EXISTS ix_users_lower_username"))
    op.drop_index("ix_ai_tasks_ws_cls_status_created", table_name="ai_tasks", if_exists=True)
    op.drop_index("ix_sync_conflicts_ws_status_cls", table_name="sync_conflicts", if_exists=True)
    op.drop_index("ix_notifications_ws_user_created", table_name="notifications", if_exists=True)
    op.drop_index("ix_attendance_sessions_ws_cls_date", table_name="attendance_sessions", if_exists=True)
    op.drop_index("ix_leave_requests_ws_cls_stu_status", table_name="leave_requests", if_exists=True)
    op.drop_index("ix_sync_changes_ws_type_entity", table_name="sync_changes", if_exists=True)

    rec_cols = {c["name"] for c in inspector.get_columns("recitation_records")}
    if "version" in rec_cols:
        op.drop_column("recitation_records", "version")
