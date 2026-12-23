#!/usr/bin/env python3
"""Cross-platform one-click demo data manager: snapshot | restore | seed | clean."""

import argparse
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPOSE_FILE = os.environ.get("COMPOSE_FILE", "deploy/docker-compose.yml")
ENV_FILE = os.environ.get("ENV_FILE", ".env")
PG_USER = os.environ.get("POSTGRES_USER", "teacher_copilot")
PG_DB = os.environ.get("POSTGRES_DB", "teacher_copilot")
BASELINE_DUMP = ROOT / "backups" / "demo" / "demo_baseline.dump"


def compose_cmd(*args: str) -> list[str]:
    return ["docker", "compose", "--env-file", ENV_FILE, "-f", COMPOSE_FILE, *args]


def cmd_snapshot() -> None:
    BASELINE_DUMP.parent.mkdir(parents=True, exist_ok=True)
    print(f"[demo] Capturing PostgreSQL demo baseline -> {BASELINE_DUMP} ...")
    res = subprocess.run(
        compose_cmd("exec", "-T", "postgres", "pg_dump", "--format=custom", "--no-owner", "-U", PG_USER, PG_DB),
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    if not res.stdout:
        raise RuntimeError("pg_dump produced empty output")
    BASELINE_DUMP.write_bytes(res.stdout)
    print(f"[demo] Snapshot saved ({len(res.stdout):,} bytes): {BASELINE_DUMP}")


def cmd_restore() -> None:
    if not BASELINE_DUMP.exists() or BASELINE_DUMP.stat().st_size == 0:
        raise FileNotFoundError(
            f"Baseline snapshot not found: {BASELINE_DUMP}. Run `python3 scripts/demo_data.py seed && python3 scripts/demo_data.py snapshot` first."
        )
    print(f"[demo] Stopping api & worker before restoring {BASELINE_DUMP} ...")
    subprocess.run(compose_cmd("stop", "api", "worker"), cwd=ROOT, check=True)
    try:
        print("[demo] Restoring PostgreSQL demo baseline ...")
        subprocess.run(
            compose_cmd(
                "exec",
                "-T",
                "postgres",
                "pg_restore",
                "--clean",
                "--if-exists",
                "--no-owner",
                "-U",
                PG_USER,
                "-d",
                PG_DB,
            ),
            cwd=ROOT,
            input=BASELINE_DUMP.read_bytes(),
            check=True,
        )
    finally:
        print("[demo] Restarting api & worker ...")
        subprocess.run(compose_cmd("start", "api", "worker"), cwd=ROOT, check=True)

    rev = subprocess.run(
        compose_cmd("exec", "-T", "api", "alembic", "current"),
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    print(f"[demo] Demo baseline restored cleanly. Alembic revision: {rev.stdout.strip()}")


def cmd_seed() -> None:
    print("[demo] Seeding realistic K-12 demo dataset ...")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "seed_demo_data.py")], cwd=ROOT, check=True)


def cmd_clean() -> None:
    print("[demo] Cleaning business tables (preserving admin user & workspace) ...")
    sql = (
        "TRUNCATE TABLE "
        "attendance_events, attendance_records, attendance_sessions, "
        "leave_requests, point_records, exam_scores, exams, courses, "
        "homework_submissions, homeworks, teaching_resources, communication_records, "
        "evaluation_records, evaluation_dimensions, class_schedules, "
        "student_guardians, students, class_members, classes, "
        "sync_conflicts, sync_changes, sync_operations, "
        "ai_task_results, ai_task_logs, ai_tasks, ai_messages, ai_conversations "
        "RESTART IDENTITY CASCADE;"
    )
    subprocess.run(
        compose_cmd("exec", "-T", "postgres", "psql", "-U", PG_USER, "-d", PG_DB, "-c", sql),
        cwd=ROOT,
        check=True,
    )
    print("[demo] Clean complete. Run `python3 scripts/demo_data.py restore` or `seed` anytime.")


def main() -> None:
    parser = argparse.ArgumentParser(description="TeacherCopilot one-click demo data manager")
    parser.add_argument("action", choices=["snapshot", "restore", "seed", "clean"])
    args = parser.parse_args()
    handlers = {
        "snapshot": cmd_snapshot,
        "restore": cmd_restore,
        "seed": cmd_seed,
        "clean": cmd_clean,
    }
    handlers[args.action]()


if __name__ == "__main__":
    main()
