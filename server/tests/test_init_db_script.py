import importlib.util
import sqlite3
import uuid
from pathlib import Path

import pytest


def _load_init_db_module():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "init_db.py"
    spec = importlib.util.spec_from_file_location("tc_init_db_script", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _count_rows(db_path: Path, table: str) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        return int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
    finally:
        conn.close()


def test_init_db_sqlite_full_lifecycle_init_backup_clear_restore_vacuum_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_init_db_module()
    backup_root = tmp_path / "backups"
    db_path = tmp_path / "test_maint.db"

    monkeypatch.setattr(mod, "BACKUP_ROOT", backup_root)
    monkeypatch.setattr(mod, "DB_BACKUP_DIR", backup_root / "db")

    # 1. init: runs Alembic upgrade head + bootstraps admin user & workspace
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "init"]) == 0
    assert db_path.is_file()
    assert _count_rows(db_path, "users") == 1
    assert _count_rows(db_path, "workspaces") == 1
    assert _count_rows(db_path, "alembic_version") == 1

    # Insert sample class row directly to simulate business data
    conn = sqlite3.connect(str(db_path))
    try:
        ws_id = conn.execute("SELECT id FROM workspaces LIMIT 1").fetchone()[0]
        conn.execute(
            "INSERT INTO classes (id, workspace_id, name, grade_level, enrollment_year, seat_columns, status, version, created_at, updated_at) "
            "VALUES (?, ?, '三年级1班', '三年级', 2026, 6, 'active', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)",
            (uuid.uuid4().hex, ws_id),
        )
        conn.commit()
    finally:
        conn.close()
    assert _count_rows(db_path, "classes") == 1

    # 2. status & backup
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "status"]) == 0
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "backup", "--name", "golden"]) == 0
    backups = mod.discover_backups(target="sqlite")
    assert len(backups) == 1
    assert "golden" in backups[0].name

    # 3. clear --keep-admin preserves admin & workspace while wiping classes
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "clear", "--keep-admin", "--no-backup", "-y"]) == 0
    assert _count_rows(db_path, "classes") == 0
    assert _count_rows(db_path, "users") == 1
    assert _count_rows(db_path, "workspaces") == 1
    assert _count_rows(db_path, "alembic_version") == 1

    # 4. clear (full) wipes users & workspaces too while preserving schema & alembic_version
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "clear", "--no-backup", "-y"]) == 0
    assert _count_rows(db_path, "users") == 0
    assert _count_rows(db_path, "workspaces") == 0
    assert _count_rows(db_path, "alembic_version") == 1

    # 5. restore --latest restores admin + classes cleanly
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "restore", "--latest", "--no-backup", "-y"]) == 0
    assert _count_rows(db_path, "users") == 1
    assert _count_rows(db_path, "classes") == 1

    # 6. vacuum & list-backups
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "vacuum"]) == 0
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "list-backups"]) == 0

    # 7. reset rebuilds a clean DB with fresh admin and 0 classes
    assert mod.main(["--target", "sqlite", "--db-path", str(db_path), "reset", "--no-backup", "-y"]) == 0
    assert _count_rows(db_path, "users") == 1
    assert _count_rows(db_path, "workspaces") == 1
    assert _count_rows(db_path, "classes") == 0
