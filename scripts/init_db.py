#!/usr/bin/env python3
"""
TeacherCopilot-AI 数据库一键快速维护与还原脚本（macOS / Linux / Windows 通用）
同时兼容本地 SQLite 开发库与 Docker PostgreSQL 16 集群。

常用命令:
    python scripts/init_db.py status                  # 查看当前数据库状态、表行数、Alembic 版本与可用备份
    python scripts/init_db.py init                    # 执行迁移并初始化默认管理员（幂等，不覆盖已有数据）
    python scripts/init_db.py backup [--name tag]     # 一键热备当前数据库到 backups/db/
    python scripts/init_db.py restore --latest        # 一键还原最新备份（也可指定备份文件路径或文件名）
    python scripts/init_db.py clear                   # 清空所有业务数据（保留表结构并执行 VACUUM，清空前自动安全备份）
    python scripts/init_db.py clear --keep-admin      # 仅清空业务数据，保留管理员账号、工作空间与 AI 模型配置
    python scripts/init_db.py reset [--seed]          # 一键重置至干净初始库并重建管理员（可选 --seed 灌入演示数据）
    python scripts/init_db.py list-backups            # 列出所有可还原的历史备份快照
    python scripts/init_db.py vacuum                  # 收缩数据库体积并刷新统计信息

参数说明:
    --target auto|sqlite|docker   指定维护目标（默认 auto：若 Docker postgres 运行中则选 docker，否则选本地 sqlite）
    --db-path <path>              自定义 SQLite 数据库文件路径（默认 server/dev_teacher_copilot.db）
    -y, --yes                     跳过交互二次确认（适用于脚本/CI 自动化）
    --no-backup                   clear / reset / restore 前跳过自动安全备份
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = PROJECT_ROOT / "server"
COMPOSE_FILE = PROJECT_ROOT / "deploy" / "docker-compose.yml"
ENV_FILE = PROJECT_ROOT / ".env"
DEFAULT_SQLITE_DB = SERVER_DIR / "dev_teacher_copilot.db"
BACKUP_ROOT = PROJECT_ROOT / "backups"
DB_BACKUP_DIR = BACKUP_ROOT / "db"

CORE_STAT_TABLES = (
    "users", "workspaces", "classes", "students",
    "attendance_sessions", "attendance_records", "leave_requests", "point_records",
    "exams", "exam_scores", "homeworks", "recitation_tasks", "evaluation_records",
    "ai_providers", "ai_tasks", "ai_conversations", "files", "notifications", "sync_conflicts",
)

ADMIN_PRESERVED_TABLES = frozenset({"alembic_version", "users", "workspaces", "workspace_members", "ai_providers"})


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError, AttributeError):
                pass


def _resolve_venv_python() -> Path | None:
    candidates = (
        PROJECT_ROOT / ".venv" / "Scripts" / "python.exe",
        PROJECT_ROOT / ".venv" / "bin" / "python",
        PROJECT_ROOT / ".venv" / "bin" / "python3",
    )
    for c in candidates:
        if c.is_file():
            return c
    return None


def _ensure_venv_if_needed() -> None:
    """Transparently re-exec with repo .venv Python when invoked via bare system python3."""
    if os.environ.get("_TC_INIT_DB_REEXEC") == "1":
        return
    try:
        import alembic  # noqa: F401
        import sqlalchemy  # noqa: F401
        return
    except ImportError:
        venv_py = _resolve_venv_python()
        if venv_py is None:
            return
        if Path(sys.executable).resolve() == venv_py.resolve():
            return
        env = os.environ.copy()
        env["_TC_INIT_DB_REEXEC"] = "1"
        res = subprocess.run([str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        raise SystemExit(res.returncode) from None


def _parse_dotenv(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def _env_val(key: str, default: str = "") -> str:
    dotenv = _parse_dotenv(ENV_FILE)
    return os.environ.get(key) or dotenv.get(key) or default


def _format_bytes(size: int) -> str:
    val = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{size} B"


def _utc_stamp() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y%m%d_%H%M%S")


def _safe_label(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw or "").strip()).strip("_")
    return cleaned[:40]


def _confirm(prompt: str, *, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        print("[init_db] 非交互终端执行破坏性操作，请显式追加 -y / --yes 参数确认。")
        return False
    try:
        answer = input(f"{prompt} [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n[init_db] 已取消操作。")
        return False
    return answer in ("y", "yes")


def _compose_cmd(*args: str) -> list[str]:
    cmd = ["docker", "compose"]
    if ENV_FILE.is_file():
        cmd.extend(["--env-file", str(ENV_FILE)])
    cmd.extend(["-f", str(COMPOSE_FILE), *args])
    return cmd


def _docker_postgres_running() -> bool:
    if shutil.which("docker") is None or not COMPOSE_FILE.is_file():
        return False
    try:
        res = subprocess.run(
            _compose_cmd("ps", "--status", "running", "--services"),
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            return False
        services = {s.strip() for s in res.stdout.splitlines() if s.strip()}
        return "postgres" in services
    except (OSError, subprocess.SubprocessError):
        return False


def resolve_target(requested: str, db_path_override: str | None) -> str:
    if db_path_override:
        return "sqlite"
    if requested in ("sqlite", "docker"):
        return requested
    return "docker" if _docker_postgres_running() else "sqlite"


def _pg_credentials() -> tuple[str, str]:
    pg_user = _env_val("POSTGRES_USER", "teacher_copilot")
    pg_db = _env_val("POSTGRES_DB", "teacher_copilot")
    return pg_user, pg_db


def _admin_defaults() -> tuple[str, str, str, str]:
    username = _env_val("INITIAL_ADMIN_USERNAME", "admin")
    email = _env_val("INITIAL_ADMIN_EMAIL", "admin@teachercopilot.local")
    display_name = _env_val("INITIAL_ADMIN_DISPLAY_NAME", "系统管理员")
    password = _env_val("INITIAL_ADMIN_PASSWORD", "AdminPass2026")
    return username, email, display_name, password


def _prepare_server_import_for_sqlite(db_path: Path) -> None:
    if str(SERVER_DIR) not in sys.path:
        sys.path.insert(0, str(SERVER_DIR))
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.resolve().as_posix()}"
    from app.core.config import get_settings
    from app.core.database import reset_engine

    get_settings.cache_clear()
    reset_engine()


def _stamp_legacy_sqlite_if_needed(db_path: Path, env: dict[str, str] | None = None) -> str | None:
    """Stamp legacy pre-Alembic SQLite DBs before running upgrade head."""
    if not db_path.is_file():
        return None
    conn = sqlite3.connect(str(db_path))
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "users" not in tables:
            return None
        if "alembic_version" in tables and conn.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone():
            return None
        rec_cols = {r[1] for r in conn.execute("PRAGMA table_info(recitation_records)").fetchall()}
        target_rev = "20261222_09" if "version" not in rec_cols else "head"
    finally:
        conn.close()
    run_env = env.copy() if env is not None else os.environ.copy()
    run_env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.resolve().as_posix()}"
    if str(SERVER_DIR) not in run_env.get("PYTHONPATH", "").split(os.pathsep):
        run_env["PYTHONPATH"] = str(SERVER_DIR) + (os.pathsep + run_env["PYTHONPATH"] if run_env.get("PYTHONPATH") else "")
    res = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(SERVER_DIR / "alembic.ini"), "stamp", target_rev],
        cwd=SERVER_DIR, env=run_env, capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Alembic stamp {target_rev} failed:\n{res.stderr or res.stdout}")
    return target_rev


def _sqlite_alembic_upgrade(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.resolve().as_posix()}"
    env["PYTHONPATH"] = str(SERVER_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    stamped = _stamp_legacy_sqlite_if_needed(db_path, env=env)
    if stamped:
        print(f"[init_db] 检测到旧版未标记 SQLite 库，已自动 stamp {stamped} 后继续升级...")
    res = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(SERVER_DIR / "alembic.ini"), "upgrade", "head"],
        cwd=SERVER_DIR, env=env, capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Alembic upgrade failed:\n{res.stderr or res.stdout}")


def _sqlite_read_alembic_rev(db_path: Path) -> str:
    if not db_path.is_file():
        return "(数据库文件不存在)"
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'")
        if cur.fetchone() is None:
            return "(未初始化 alembic_version)"
        row = conn.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
        return str(row[0]) if row else "(空)"
    finally:
        conn.close()


def _sqlite_list_tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [str(r[0]) for r in rows]


def _sqlite_clear_data(db_path: Path, *, keep_admin: bool) -> dict[str, int]:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite 数据库文件不存在: {db_path}")
    deleted: dict[str, int] = {}
    conn = sqlite3.connect(str(db_path))
    try:
        tables = _sqlite_list_tables(conn)
        conn.execute("PRAGMA foreign_keys = OFF")
        admin_username = _admin_defaults()[0].strip().lower()
        keep_user_ids: list[str] = []
        keep_ws_ids: list[str] = []
        if keep_admin and "users" in tables:
            keep_user_ids = [
                str(r[0])
                for r in conn.execute("SELECT id FROM users WHERE lower(username) = ?", (admin_username,)).fetchall()
            ]
            if keep_user_ids and "workspaces" in tables:
                placeholders = ",".join("?" for _ in keep_user_ids)
                keep_ws_ids = [
                    str(r[0])
                    for r in conn.execute(
                        f"SELECT id FROM workspaces WHERE owner_id IN ({placeholders})", keep_user_ids
                    ).fetchall()
                ]

        for table in tables:
            if table == "alembic_version":
                continue
            if keep_admin and table in ADMIN_PRESERVED_TABLES and keep_user_ids:
                if table == "users":
                    ph = ",".join("?" for _ in keep_user_ids)
                    cur = conn.execute(f'DELETE FROM "users" WHERE id NOT IN ({ph})', keep_user_ids)
                elif table == "workspaces" and keep_ws_ids:
                    ph = ",".join("?" for _ in keep_ws_ids)
                    cur = conn.execute(f'DELETE FROM "workspaces" WHERE id NOT IN ({ph})', keep_ws_ids)
                elif table == "workspace_members" and keep_ws_ids:
                    ph_u = ",".join("?" for _ in keep_user_ids)
                    ph_w = ",".join("?" for _ in keep_ws_ids)
                    cur = conn.execute(
                        f'DELETE FROM "workspace_members" WHERE user_id NOT IN ({ph_u}) OR workspace_id NOT IN ({ph_w})',
                        [*keep_user_ids, *keep_ws_ids],
                    )
                elif table == "ai_providers" and keep_ws_ids:
                    ph = ",".join("?" for _ in keep_ws_ids)
                    cur = conn.execute(f'DELETE FROM "ai_providers" WHERE workspace_id NOT IN ({ph})', keep_ws_ids)
                else:
                    cur = conn.execute(f'DELETE FROM "{table}"')
            else:
                cur = conn.execute(f'DELETE FROM "{table}"')
            if cur.rowcount and cur.rowcount > 0:
                deleted[table] = int(cur.rowcount)
        conn.commit()
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
        conn.execute("ANALYZE")
    finally:
        conn.close()
    return deleted


def _sqlite_backup(db_path: Path, *, label: str = "") -> Path:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite 数据库文件不存在，无法备份: {db_path}")
    DB_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    suffix = f"_{_safe_label(label)}" if _safe_label(label) else ""
    dest = DB_BACKUP_DIR / f"tc_sqlite_{_utc_stamp()}{suffix}.db"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dest


def _sqlite_restore(db_path: Path, backup_file: Path) -> None:
    if not backup_file.is_file() or backup_file.stat().st_size == 0:
        raise FileNotFoundError(f"备份文件不存在或为空: {backup_file}")
    if backup_file.suffix.lower() not in (".db", ".sqlite", ".sqlite3"):
        raise ValueError(f"SQLite 目标不支持还原该文件格式: {backup_file.name}（仅支持 .db / .sqlite）")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = db_path.with_suffix(".restoring.tmp")
    src = sqlite3.connect(str(backup_file))
    dst = sqlite3.connect(str(tmp_target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    for ext in ("-wal", "-shm"):
        sidecar = Path(f"{db_path}{ext}")
        if sidecar.exists():
            sidecar.unlink()
    os.replace(tmp_target, db_path)


def _sqlite_vacuum(db_path: Path) -> tuple[int, int]:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite 数据库文件不存在: {db_path}")
    before = db_path.stat().st_size
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("VACUUM")
        conn.execute("ANALYZE")
    finally:
        conn.close()
    after = db_path.stat().st_size
    return before, after


async def _bootstrap_admin_sqlite(db_path: Path) -> None:
    _prepare_server_import_for_sqlite(db_path)
    from app.cli import create_admin
    from app.core.database import get_engine, reset_engine

    username, email, display_name, password = _admin_defaults()
    try:
        await create_admin(username, email, display_name, password)
    finally:
        await get_engine().dispose()
        reset_engine()


def _docker_run_psql(sql: str, *, capture: bool = False) -> subprocess.CompletedProcess[str]:
    pg_user, pg_db = _pg_credentials()
    return subprocess.run(
        _compose_cmd("exec", "-T", "postgres", "psql", "-v", "ON_ERROR_STOP=1", "-U", pg_user, "-d", pg_db, "-tAc", sql),
        cwd=PROJECT_ROOT, capture_output=capture, text=True, check=True,
    )


def _docker_backup(*, label: str = "") -> Path:
    pg_user, pg_db = _pg_credentials()
    DB_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    suffix = f"_{_safe_label(label)}" if _safe_label(label) else ""
    dest = DB_BACKUP_DIR / f"tc_pg_{_utc_stamp()}{suffix}.dump"
    res = subprocess.run(
        _compose_cmd("exec", "-T", "postgres", "pg_dump", "--format=custom", "--no-owner", "-U", pg_user, pg_db),
        cwd=PROJECT_ROOT, capture_output=True, check=True,
    )
    if not res.stdout:
        raise RuntimeError("pg_dump 产出为空，请确认 Docker postgres 容器运行正常。")
    dest.write_bytes(res.stdout)
    return dest


def _docker_restore(backup_file: Path) -> None:
    if not backup_file.is_file() or backup_file.stat().st_size == 0:
        raise FileNotFoundError(f"备份文件不存在或为空: {backup_file}")
    pg_user, pg_db = _pg_credentials()
    print("[init_db] 正在停止 api / worker 以避免并发写入...")
    subprocess.run(_compose_cmd("stop", "api", "worker"), cwd=PROJECT_ROOT, check=True)
    try:
        data = backup_file.read_bytes()
        if backup_file.suffix.lower() == ".sql":
            print(f"[init_db] 正在通过 psql 还原 SQL 备份 {backup_file} ...")
            subprocess.run(
                _compose_cmd("exec", "-T", "postgres", "psql", "-v", "ON_ERROR_STOP=1", "-U", pg_user, "-d", pg_db),
                cwd=PROJECT_ROOT, input=data, check=True,
            )
        elif backup_file.suffix.lower() == ".dump":
            print(f"[init_db] 正在通过 pg_restore 还原备份 {backup_file} ...")
            subprocess.run(
                _compose_cmd("exec", "-T", "postgres", "pg_restore", "--clean", "--if-exists", "--no-owner", "--no-privileges", "-U", pg_user, "-d", pg_db),
                cwd=PROJECT_ROOT, input=data, check=True,
            )
        else:
            raise ValueError(f"Docker PostgreSQL 不支持还原该文件格式: {backup_file.name}（仅支持 .dump / .sql）")
    finally:
        print("[init_db] 正在重启 api / worker ...")
        subprocess.run(_compose_cmd("start", "api", "worker"), cwd=PROJECT_ROOT, check=True)
    subprocess.run(_compose_cmd("exec", "-T", "api", "alembic", "upgrade", "head"), cwd=PROJECT_ROOT, check=True)


def _docker_clear_data(*, keep_admin: bool) -> list[str]:
    tables_raw = _docker_run_psql(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version' ORDER BY tablename;",
        capture=True,
    ).stdout
    tables = [t.strip() for t in tables_raw.splitlines() if t.strip()]
    if not tables:
        return []
    if keep_admin:
        biz_tables = [t for t in tables if t not in ADMIN_PRESERVED_TABLES]
        if biz_tables:
            quoted = ", ".join(f'"{t}"' for t in biz_tables)
            _docker_run_psql(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE;")
        admin_user = _admin_defaults()[0].strip().lower().replace("'", "''")
        cleanup_sql = (
            f"DELETE FROM ai_providers WHERE workspace_id NOT IN "
            f"(SELECT id FROM workspaces WHERE owner_id IN (SELECT id FROM users WHERE lower(username) = '{admin_user}')); "
            f"DELETE FROM workspace_members WHERE workspace_id NOT IN "
            f"(SELECT id FROM workspaces WHERE owner_id IN (SELECT id FROM users WHERE lower(username) = '{admin_user}')) "
            f"OR user_id NOT IN (SELECT id FROM users WHERE lower(username) = '{admin_user}'); "
            f"DELETE FROM workspaces WHERE owner_id NOT IN (SELECT id FROM users WHERE lower(username) = '{admin_user}'); "
            f"DELETE FROM users WHERE lower(username) <> '{admin_user}';"
        )
        _docker_run_psql(cleanup_sql)
        _docker_run_psql("VACUUM ANALYZE;")
        return biz_tables
    quoted = ", ".join(f'"{t}"' for t in tables)
    _docker_run_psql(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE;")
    _docker_run_psql("VACUUM ANALYZE;")
    return tables


def _docker_init_admin() -> None:
    username, email, display_name, password = _admin_defaults()
    subprocess.run(_compose_cmd("exec", "-T", "api", "alembic", "upgrade", "head"), cwd=PROJECT_ROOT, check=True)
    subprocess.run(
        _compose_cmd("exec", "-T", "api", "python", "-m", "app.cli", "create-admin", "--username", username, "--email", email, "--display-name", display_name, "--password", password),
        cwd=PROJECT_ROOT, check=True,
    )


def discover_backups(target: str | None = None) -> list[Path]:
    search_dirs = (DB_BACKUP_DIR, BACKUP_ROOT / "pg", BACKUP_ROOT / "demo")
    sqlite_exts = {".db", ".sqlite", ".sqlite3"}
    docker_exts = {".dump", ".sql"}
    allowed_exts = sqlite_exts if target == "sqlite" else docker_exts if target == "docker" else (sqlite_exts | docker_exts)
    found: list[Path] = []
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for item in directory.iterdir():
            if not item.is_file():
                continue
            name_lower = item.name.lower()
            effective_ext = Path(name_lower[:-4]).suffix if name_lower.endswith(".enc") else item.suffix.lower()
            if effective_ext in allowed_exts:
                found.append(item)
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found


def _decrypt_backup_if_needed(backup_file: Path) -> tuple[Path, Path | None]:
    """If backup_file ends with .enc, decrypt via OpenSSL AES-256-CBC (PBKDF2) into a temp file."""
    if not backup_file.name.lower().endswith(".enc"):
        return backup_file, None
    key = _env_val("BACKUP_ENCRYPTION_KEY", "")
    if not key:
        raise RuntimeError(f"加密备份 {backup_file.name} 需要配置 BACKUP_ENCRYPTION_KEY 环境变量或 .env 密钥。")
    import tempfile

    inner_suffix = Path(backup_file.name[:-4]).suffix or ".dump"
    fd, tmp_path_str = tempfile.mkstemp(prefix="tc_restore_", suffix=inner_suffix)
    os.close(fd)
    tmp_path = Path(tmp_path_str)
    env = os.environ.copy()
    env["BACKUP_ENCRYPTION_KEY"] = key
    try:
        subprocess.run(
            [
                "openssl",
                "enc",
                "-d",
                "-aes-256-cbc",
                "-pbkdf2",
                "-iter",
                "100000",
                "-in",
                str(backup_file),
                "-out",
                str(tmp_path),
                "-pass",
                "env:BACKUP_ENCRYPTION_KEY",
            ],
            check=True,
            env=env,
        )
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return tmp_path, tmp_path


def resolve_backup_file(spec: str | None, *, target: str, use_latest: bool) -> Path:
    if spec:
        direct = Path(spec).expanduser()
        if direct.is_file():
            return direct.resolve()
        for base in (DB_BACKUP_DIR, BACKUP_ROOT / "pg", BACKUP_ROOT / "demo", PROJECT_ROOT):
            candidate = base / spec
            if candidate.is_file():
                return candidate.resolve()
        raise FileNotFoundError(f"找不到指定的备份文件: {spec}")

    backups = discover_backups(target=target)
    if not backups:
        raise FileNotFoundError(f"未找到适用于 {target} 的历史备份，请先执行: python scripts/init_db.py backup")
    if use_latest:
        return backups[0]
    if not sys.stdin.isatty():
        raise ValueError("非交互模式下请指定备份文件路径或追加 --latest 参数。")

    print(f"\n[init_db] 可还原的 {target} 备份列表（按时间倒序）：")
    for idx, p in enumerate(backups[:15], start=1):
        mtime = dt.datetime.fromtimestamp(p.stat().st_mtime, tz=dt.UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        print(f"  [{idx}] {p.name:<42} {_format_bytes(p.stat().st_size):>10}   {mtime}")
    choice = input("\n请输入要还原的编号（默认 1，输入 q 取消）: ").strip().lower()
    if choice == "q":
        raise SystemExit(0)
    idx_num = 1 if not choice else int(choice)
    if idx_num < 1 or idx_num > min(len(backups), 15):
        raise ValueError(f"无效编号: {choice}")
    return backups[idx_num - 1]


def cmd_status(target: str, db_path: Path) -> None:
    print("=" * 64)
    print(f"TeacherCopilot-AI 数据库状态体检  [目标引擎: {target.upper()}]")
    print("=" * 64)
    if target == "sqlite":
        exists = db_path.is_file()
        size_str = _format_bytes(db_path.stat().st_size) if exists else "0 B (未创建)"
        print(f"数据库文件 : {db_path}")
        print(f"文件大小   : {size_str}")
        print(f"Alembic版本: {_sqlite_read_alembic_rev(db_path)}")
        if exists:
            conn = sqlite3.connect(str(db_path))
            try:
                tables = _sqlite_list_tables(conn)
                print(f"数据表总数 : {len(tables)}")
                print("\n核心业务表行数:")
                for tbl in CORE_STAT_TABLES:
                    if tbl in tables:
                        cnt = int(conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0])
                        print(f"  - {tbl:<24} {cnt:>8}")
            finally:
                conn.close()
    else:
        pg_user, pg_db = _pg_credentials()
        size_str = _docker_run_psql(f"SELECT pg_size_pretty(pg_database_size('{pg_db}'));", capture=True).stdout.strip()
        existing_raw = _docker_run_psql(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public';", capture=True
        ).stdout
        existing = {x.strip() for x in existing_raw.splitlines() if x.strip()}
        rev = (
            _docker_run_psql("SELECT version_num FROM alembic_version LIMIT 1;", capture=True).stdout.strip()
            if "alembic_version" in existing
            else "(未初始化 alembic_version)"
        )
        print(f"Docker PG  : {pg_db} (user={pg_user})")
        print(f"数据库体积 : {size_str}")
        print(f"Alembic版本: {rev or '(空)'}")
        print(f"数据表总数 : {len(existing)}")
        print("\n核心业务表行数:")
        valid_parts = [f"SELECT '{t}' AS tbl, COUNT(*) AS cnt FROM \"{t}\"" for t in CORE_STAT_TABLES if t in existing]
        if valid_parts:
            rows_raw = _docker_run_psql(" UNION ALL ".join(valid_parts) + ";", capture=True).stdout
            for line in rows_raw.splitlines():
                if "|" in line:
                    t_name, cnt = line.split("|", 1)
                    print(f"  - {t_name.strip():<24} {cnt.strip():>8}")

    backups = discover_backups(target=target)
    print(f"\n历史备份数 : {len(backups)} 份（目录: {DB_BACKUP_DIR}）")
    for p in backups[:5]:
        mtime = dt.datetime.fromtimestamp(p.stat().st_mtime, tz=dt.UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        print(f"  * {p.name:<42} {_format_bytes(p.stat().st_size):>10}   {mtime}")
    print("=" * 64)


def cmd_init(target: str, db_path: Path, *, seed: bool) -> None:
    if target == "sqlite":
        print(f"[init_db] 正在执行 SQLite Alembic 迁移 -> {db_path} ...")
        _sqlite_alembic_upgrade(db_path)
        print("[init_db] 正在初始化默认管理员与工作空间（幂等）...")
        asyncio.run(_bootstrap_admin_sqlite(db_path))
        print(f"[init_db] 初始化完成，当前 Alembic 版本: {_sqlite_read_alembic_rev(db_path)}")
    else:
        print("[init_db] 正在执行 Docker PostgreSQL 迁移与默认管理员初始化...")
        _docker_init_admin()
        print("[init_db] Docker PostgreSQL 初始化完成。")

    if seed:
        print("[init_db] 正在通过 API 灌入 K-12 演示数据（需后端服务已启动）...")
        seed_env = os.environ.copy()
        admin_user, _, _, admin_pass = _admin_defaults()
        default_api = "http://127.0.0.1:8000/api/v1" if target == "sqlite" else "http://127.0.0.1:8080/api/v1"
        seed_env.setdefault("TC_API_BASE", default_api)
        seed_env.setdefault("TC_ADMIN_USER", admin_user)
        seed_env.setdefault("TC_ADMIN_PASS", admin_pass)
        subprocess.run([sys.executable, str(PROJECT_ROOT / "scripts" / "seed_demo_data.py")], cwd=PROJECT_ROOT, env=seed_env, check=True)


def _auto_safety_backup(target: str, db_path: Path, *, label: str, enabled: bool) -> None:
    if not enabled:
        return
    try:
        bpath = _sqlite_backup(db_path, label=label) if target == "sqlite" else _docker_backup(label=label)
        print(f"[init_db] 已自动生成安全备份以防回滚: {bpath}")
    except FileNotFoundError:
        pass


def cmd_clear(
    target: str, db_path: Path, *, keep_admin: bool, reinit_admin: bool, auto_backup: bool, assume_yes: bool
) -> None:
    mode_desc = "保留管理员与 AI 模型配置，仅清空业务表" if keep_admin else "清空全部表数据（含账号，保留表结构）"
    if not _confirm(f"⚠️  即将对 [{target.upper()}] 执行【{mode_desc}】，是否继续？", assume_yes=assume_yes):
        print("[init_db] 已取消清空操作。")
        return
    _auto_safety_backup(target, db_path, label="pre_clear", enabled=auto_backup)

    if target == "sqlite":
        deleted = _sqlite_clear_data(db_path, keep_admin=keep_admin)
        print(f"[init_db] SQLite 清空完成（共删除 {sum(deleted.values())} 条记录，覆盖 {len(deleted)} 张表，已执行 VACUUM）。")
        if reinit_admin and not keep_admin:
            asyncio.run(_bootstrap_admin_sqlite(db_path))
    else:
        tables = _docker_clear_data(keep_admin=keep_admin)
        print(f"[init_db] Docker PostgreSQL 清空完成（已 TRUNCATE {len(tables)} 张表并执行 VACUUM ANALYZE）。")
        if reinit_admin and not keep_admin:
            _docker_init_admin()


def cmd_reset(target: str, db_path: Path, *, seed: bool, auto_backup: bool, assume_yes: bool) -> None:
    if not _confirm(f"⚠️  即将彻底重置 [{target.upper()}] 数据库至干净初始态并重建管理员，是否继续？", assume_yes=assume_yes):
        print("[init_db] 已取消重置操作。")
        return
    _auto_safety_backup(target, db_path, label="pre_reset", enabled=auto_backup)

    if target == "sqlite":
        for candidate in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
            if candidate.exists():
                candidate.unlink()
        cmd_init("sqlite", db_path, seed=seed)
    else:
        _docker_clear_data(keep_admin=False)
        cmd_init("docker", db_path, seed=seed)
    print(f"[init_db] [{target.upper()}] 一键重置完成。")


def cmd_backup(target: str, db_path: Path, *, label: str) -> Path:
    dest = _sqlite_backup(db_path, label=label) if target == "sqlite" else _docker_backup(label=label)
    print(f"[init_db] 备份成功 ({_format_bytes(dest.stat().st_size)}): {dest}")
    return dest


def cmd_restore(
    target: str, db_path: Path, *, backup_spec: str | None, use_latest: bool, auto_backup: bool, assume_yes: bool
) -> None:
    backup_file = resolve_backup_file(backup_spec, target=target, use_latest=use_latest)
    if not _confirm(f"⚠️  即将用备份 [{backup_file.name}] 覆盖还原 [{target.upper()}] 数据库，是否继续？", assume_yes=assume_yes):
        print("[init_db] 已取消还原操作。")
        return
    _auto_safety_backup(target, db_path, label="pre_restore", enabled=auto_backup)

    effective_file, tmp_decrypted = _decrypt_backup_if_needed(backup_file)
    try:
        if target == "sqlite":
            _sqlite_restore(db_path, effective_file)
            _sqlite_alembic_upgrade(db_path)
            print(f"[init_db] SQLite 还原并迁移校验完成，当前版本: {_sqlite_read_alembic_rev(db_path)}")
        else:
            _docker_restore(effective_file)
            print("[init_db] Docker PostgreSQL 还原并重启验证完成。")
    finally:
        if tmp_decrypted is not None and tmp_decrypted.exists():
            tmp_decrypted.unlink()


def cmd_list_backups(target: str | None) -> None:
    backups = discover_backups(target=target)
    if not backups:
        print(f"[init_db] 暂无可用备份文件（目录: {DB_BACKUP_DIR}）。")
        return
    print(f"共找到 {len(backups)} 份备份快照（按时间倒序）：")
    for idx, p in enumerate(backups, start=1):
        mtime = dt.datetime.fromtimestamp(p.stat().st_mtime, tz=dt.UTC).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        kind = "SQLite" if p.suffix.lower() in (".db", ".sqlite", ".sqlite3") else "PostgreSQL"
        print(f"  [{idx:>2}] [{kind:<10}] {_format_bytes(p.stat().st_size):>10}  {mtime}  {p}")


def cmd_vacuum(target: str, db_path: Path) -> None:
    if target == "sqlite":
        before, after = _sqlite_vacuum(db_path)
        print(f"[init_db] SQLite VACUUM & ANALYZE 完成: {_format_bytes(before)} -> {_format_bytes(after)}")
    else:
        _docker_run_psql("VACUUM ANALYZE;")
        print("[init_db] Docker PostgreSQL VACUUM ANALYZE 完成。")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/init_db.py",
        description="TeacherCopilot-AI 数据库一键快速维护与还原工具（兼容 SQLite 与 Docker PostgreSQL）",
    )
    parser.add_argument("-t", "--target", choices=["auto", "sqlite", "docker"], default="auto", help="目标数据库引擎（默认 auto：检测到运行中的 Docker postgres 选 docker，否则选本地 sqlite）")
    parser.add_argument("--db-path", default=None, help=f"指定 SQLite 数据库文件路径（默认 {DEFAULT_SQLITE_DB}）")

    sub = parser.add_subparsers(dest="action", help="维护操作")

    sub.add_parser("status", help="查看数据库引擎、Alembic 版本、表行数与备份清单")

    p_init = sub.add_parser("init", help="执行 Alembic 迁移并幂等创建默认管理员")
    p_init.add_argument("--seed", action="store_true", help="初始化后通过 API 灌入 K-12 演示数据")

    p_clear = sub.add_parser("clear", help="清空数据库数据（保留表结构并执行 VACUUM）")
    p_clear.add_argument("--keep-admin", action="store_true", help="保留管理员账号、工作空间与 AI 模型配置，仅清业务数据")
    p_clear.add_argument("--reinit-admin", action="store_true", help="全清后立即重建默认管理员账号")
    p_clear.add_argument("--no-backup", action="store_true", help="清空前跳过自动安全备份")
    p_clear.add_argument("-y", "--yes", action="store_true", help="跳过交互确认")

    p_reset = sub.add_parser("reset", help="一键彻底重置至干净初始库并重建管理员")
    p_reset.add_argument("--seed", action="store_true", help="重置后通过 API 灌入演示数据")
    p_reset.add_argument("--no-backup", action="store_true", help="重置前跳过自动安全备份")
    p_reset.add_argument("-y", "--yes", action="store_true", help="跳过交互确认")

    p_backup = sub.add_parser("backup", help="一键热备当前数据库到 backups/db/")
    p_backup.add_argument("--name", default="", help="可选备份标签（例如 before_upgrade）")

    p_restore = sub.add_parser("restore", help="一键还原历史备份（支持指定路径、文件名或 --latest）")
    p_restore.add_argument("file", nargs="?", default=None, help="备份文件路径或文件名（省略时交互选择）")
    p_restore.add_argument("--latest", action="store_true", help="一键还原最新一份匹配目标引擎的备份")
    p_restore.add_argument("--no-backup", action="store_true", help="还原前跳过自动保护备份")
    p_restore.add_argument("-y", "--yes", action="store_true", help="跳过交互确认")

    p_list = sub.add_parser("list-backups", aliases=["backups"], help="列出全部可还原的历史备份")
    p_list.add_argument("--all", action="store_true", help="列出所有引擎（SQLite + PostgreSQL）的备份")

    sub.add_parser("vacuum", help="收缩数据库体积并刷新查询统计信息")
    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.action:
        parser.print_help()
        return 0

    target = resolve_target(args.target, args.db_path)
    db_path = Path(args.db_path).expanduser().resolve() if args.db_path else DEFAULT_SQLITE_DB.resolve()

    if args.action == "status":
        cmd_status(target, db_path)
    elif args.action == "init":
        cmd_init(target, db_path, seed=args.seed)
    elif args.action == "clear":
        cmd_clear(target, db_path, keep_admin=args.keep_admin, reinit_admin=args.reinit_admin, auto_backup=not args.no_backup, assume_yes=args.yes)
    elif args.action == "reset":
        cmd_reset(target, db_path, seed=args.seed, auto_backup=not args.no_backup, assume_yes=args.yes)
    elif args.action == "backup":
        cmd_backup(target, db_path, label=args.name)
    elif args.action == "restore":
        cmd_restore(target, db_path, backup_spec=args.file, use_latest=args.latest, auto_backup=not args.no_backup, assume_yes=args.yes)
    elif args.action in ("list-backups", "backups"):
        cmd_list_backups(None if args.all else target)
    elif args.action == "vacuum":
        cmd_vacuum(target, db_path)
    return 0


if __name__ == "__main__":
    _ensure_venv_if_needed()
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"[init_db] 执行失败: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
