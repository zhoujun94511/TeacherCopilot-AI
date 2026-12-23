"""Regression tests for v9 real-world scenario fixes (binary AES whitelist, AI file isolation, legacy SQLite upgrade, long lesson plan apply-action, mixed sync batch idempotency)."""

from __future__ import annotations

import importlib.util
import io
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import create_engine, select

from app.core.aes_policy import IMMUTABLE_WHITELIST_PATHS
from app.core.database import get_session_factory
from app.models.base import Base
from app.models.extended_business import TeachingResource
from app.storage.object_store import get_object_store

REPO_ROOT = Path(__file__).resolve().parents[2]


async def _register(client: AsyncClient, username: str, email: str, password: str = "Password123") -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "display_name": f"{username}老师",
            "device_identifier": f"dev-{username}",
            "platform": "web",
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _headers(sess: dict, ws_id: str | None = None) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {sess['access_token']}",
        "X-Workspace-Id": ws_id or sess["workspaces"][0]["id"],
        "X-Sync-Protocol-Version": "1.0",
    }


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (240, 240, 240)).save(buf, format="JPEG")
    return buf.getvalue()


def _op(
    class_id: str,
    entity_type: str,
    entity_id: str,
    operation_type: str,
    payload: dict,
    base_version: int = 0,
    operation_id: str | None = None,
) -> dict:
    return {
        "operation_id": operation_id or str(uuid.uuid4()),
        "class_id": class_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "operation_type": operation_type,
        "base_version": base_version,
        "payload": payload,
    }


@pytest.mark.asyncio
async def test_binary_get_immutable_whitelist_protects_files_and_svg(client: AsyncClient):
    from app.cli import create_admin

    assert "/api/v1/files/*" in IMMUTABLE_WHITELIST_PATHS
    assert "/api/v1/students/*/report-card/svg" in IMMUTABLE_WHITELIST_PATHS

    await create_admin("admin", "admin_v9_bin@example.com", "超级管理员", "Password123")
    login = (
        await client.post("/api/v1/auth/login", json={"username_or_email": "admin", "password": "Password123"})
    ).json()["data"]
    h = _headers(login)

    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "白名单班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "周子涵", "student_no": "01"})
    ).json()["data"]["id"]
    fid = (
        await client.post("/api/v1/files/upload", headers=h, files={"file": ("paper.jpg", _jpeg_bytes(), "image/jpeg")})
    ).json()["data"]["id"]

    # Admin attempts to tighten encrypted_paths over binary endpoints with enforce_required=True
    upd = await client.put(
        "/api/v1/security/aes-whitelist",
        headers=h,
        json={
            "whitelist_paths": ["/api/v1/health"],
            "encrypted_paths": [
                "/api/v1/auth/login",
                "/api/v1/files/*",
                "/api/v1/students/*/report-card/svg",
            ],
            "enforce_required": True,
        },
    )
    assert upd.status_code == 200, upd.text
    wl = upd.json()["data"]["whitelist_paths"]
    assert "/api/v1/files/*" in wl
    assert "/api/v1/students/*/report-card/svg" in wl

    # Binary downloads and SVG report card MUST remain accessible without AES headers
    file_resp = await client.get(f"/api/v1/files/{fid}/content", headers=h)
    assert file_resp.status_code == 200 and len(file_resp.content) > 0
    svg_resp = await client.get(f"/api/v1/students/{stu_id}/report-card/svg", headers=h)
    assert svg_resp.status_code == 200 and "<svg" in svg_resp.text


@pytest.mark.asyncio
async def test_file_isolation_bypass_blocked_across_ai_endpoints(client: AsyncClient):
    owner = await _register(client, "v9_iso_owner", "v9_iso_owner@example.com")
    t_a = await _register(client, "v9_iso_ta", "v9_iso_ta@example.com")
    t_a2 = await _register(client, "v9_iso_ta2", "v9_iso_ta2@example.com")
    t_b = await _register(client, "v9_iso_tb", "v9_iso_tb@example.com")
    ws_id = owner["workspaces"][0]["id"]
    h_owner = _headers(owner, ws_id)

    for usr in (t_a, t_a2, t_b):
        res = await client.post(
            f"/api/v1/workspaces/{ws_id}/members",
            headers=h_owner,
            json={"identifier": usr["user"]["username"], "role": "teacher"},
        )
        assert res.status_code == 200, res.text

    h_ta, h_ta2, h_tb = _headers(t_a, ws_id), _headers(t_a2, ws_id), _headers(t_b, ws_id)
    cls_a = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "隔离A班"})).json()["data"]["id"]
    cls_b = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "隔离B班"})).json()["data"]["id"]
    await client.post(f"/api/v1/classes/{cls_a}/members", headers=h_owner, json={"user_id": t_a["user"]["id"], "role": "subject_teacher"})
    await client.post(f"/api/v1/classes/{cls_a}/members", headers=h_owner, json={"user_id": t_a2["user"]["id"], "role": "subject_teacher"})
    await client.post(f"/api/v1/classes/{cls_b}/members", headers=h_owner, json={"user_id": t_b["user"]["id"], "role": "subject_teacher"})

    await client.post(
        "/api/v1/ai/providers",
        headers=h_owner,
        json={"name": "Qwen", "provider_type": "qwen", "api_key": "sk-test", "model_name": "qwen-vl-max"},
    )
    exam_b = (
        await client.post(
            f"/api/v1/classes/{cls_b}/exams",
            headers=h_tb,
            json={"title": "B班测试", "subject": "数学", "exam_date": "2026-12-23"},
        )
    ).json()["data"]["id"]
    conv_b = (
        await client.post(
            "/api/v1/ai/conversations",
            headers=h_tb,
            json={"title": "B班对话", "skill_name": "lesson-planning", "class_id": cls_b},
        )
    ).json()["data"]["id"]

    # Teacher A uploads a private file and a Class-A-linked file
    priv_fid = (
        await client.post("/api/v1/files/upload", headers=h_ta, files={"file": ("ta_priv.jpg", _jpeg_bytes(), "image/jpeg")})
    ).json()["data"]["id"]
    cls_a_fid = (
        await client.post("/api/v1/files/upload", headers=h_ta, files={"file": ("ta_clsa.jpg", _jpeg_bytes(), "image/jpeg")})
    ).json()["data"]["id"]
    ok_task = await client.post(
        "/api/v1/ai/tasks",
        headers=h_ta,
        json={"task_type": "exam_grading", "class_id": cls_a, "input_payload": {"file_id": cls_a_fid}},
    )
    assert ok_task.status_code == 200, ok_task.text

    # Teacher B MUST be denied (403) when trying to attach/read Teacher A's files across ALL AI endpoints
    for target_fid in (priv_fid, cls_a_fid):
        r_task = await client.post(
            "/api/v1/ai/tasks",
            headers=h_tb,
            json={"task_type": "exam_grading", "class_id": cls_b, "input_payload": {"file_id": target_fid}},
        )
        assert r_task.status_code == 403 and r_task.json()["code"] == "PERMISSION_DENIED"

        r_batch = await client.post(
            "/api/v1/ai/tasks/batch-create",
            headers=h_tb,
            json={"class_id": cls_b, "exam_id": exam_b, "file_ids": [target_fid]},
        )
        assert r_batch.status_code == 403 and r_batch.json()["code"] == "PERMISSION_DENIED"

        r_chat = await client.post(
            f"/api/v1/ai/conversations/{conv_b}/chat",
            headers=h_tb,
            json={"prompt": "帮我读这张图", "image_file_id": target_fid},
        )
        assert r_chat.status_code == 403 and r_chat.json()["code"] == "PERMISSION_DENIED"

        r_stream = await client.post(
            f"/api/v1/ai/conversations/{conv_b}/chat/stream",
            headers=h_tb,
            json={"prompt": "帮我读这张图", "image_file_id": target_fid},
        )
        assert r_stream.status_code == 403 and r_stream.json()["code"] == "PERMISSION_DENIED"

        r_qc = await client.post(
            "/api/v1/ai/grading/quality-check",
            headers=h_tb,
            json={"file_id": target_fid},
        )
        assert r_qc.status_code == 403 and r_qc.json()["code"] == "PERMISSION_DENIED"

    # Co-teacher in Class A CAN use cls_a_fid (linked to Class A task), but CANNOT use priv_fid
    assert (
        await client.post("/api/v1/ai/grading/quality-check", headers=h_ta2, json={"file_id": cls_a_fid})
    ).status_code == 200
    assert (
        await client.post("/api/v1/ai/grading/quality-check", headers=h_ta2, json={"file_id": priv_fid})
    ).status_code == 403

    # Non-existent valid UUID in create_ai_task returns 404
    r_missing = await client.post(
        "/api/v1/ai/tasks",
        headers=h_tb,
        json={"task_type": "exam_grading", "class_id": cls_b, "input_payload": {"file_id": str(uuid.uuid4())}},
    )
    assert r_missing.status_code == 404


@pytest.mark.asyncio
async def test_apply_ai_action_long_lesson_plan_and_non_resource_limit(client: AsyncClient):
    sess = await _register(client, "v9_long_lp", "v9_long_lp@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "教案班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "李明", "student_no": "02"})
    ).json()["data"]["id"]
    conv_id = (
        await client.post("/api/v1/ai/conversations", headers=h, json={"title": "长教案", "skill_name": "lesson-planning"})
    ).json()["data"]["id"]

    long_md = "# 长篇单元教学设计\n\n" + ("教学环节详述与板书设计示例。" * 950)
    assert len(long_md) > 12_000

    res_ok = await client.post(
        f"/api/v1/ai/conversations/{conv_id}/apply-action",
        headers=h,
        json={"action_type": "create_resource", "class_id": cls_id, "title": "单元长教案", "content": long_md},
    )
    assert res_ok.status_code == 200, res_ok.text
    entity_id = uuid.UUID(res_ok.json()["data"]["entity_id"])
    async with get_session_factory()() as db:
        tr = (await db.execute(select(TeachingResource).where(TeachingResource.id == entity_id))).scalar_one()
        assert tr.object_key is not None
        raw_bytes = get_object_store().get_bytes("teacher-copilot-private", tr.object_key)
        assert raw_bytes is not None and raw_bytes.decode("utf-8") == long_md.strip()

    # Non-create_resource actions MUST reject > 8000 chars with 422 VALIDATION_ERROR
    too_long = "A" * 8001
    for action_type in ("create_homework", "update_student_note", "create_communication", "update_evaluation_comment"):
        body = {
            "action_type": action_type,
            "class_id": cls_id,
            "student_id": stu_id,
            "content": too_long,
            "teacher_confirmed": True,
        }
        r = await client.post(f"/api/v1/ai/conversations/{conv_id}/apply-action", headers=h, json=body)
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR", f"{action_type}: {r.text}"

    # Boundary: exactly 8000 chars succeeds for create_homework
    r_exact = await client.post(
        f"/api/v1/ai/conversations/{conv_id}/apply-action",
        headers=h,
        json={"action_type": "create_homework", "class_id": cls_id, "title": "边界作业", "content": "B" * 8000},
    )
    assert r_exact.status_code == 200, r_exact.text


@pytest.mark.asyncio
async def test_mixed_authorized_unauthorized_sync_push_batch_idempotency(client: AsyncClient):
    owner = await _register(client, "v9_mix_owner", "v9_mix_owner@example.com")
    t_a = await _register(client, "v9_mix_ta", "v9_mix_ta@example.com")
    t_b = await _register(client, "v9_mix_tb", "v9_mix_tb@example.com")
    ws_id = owner["workspaces"][0]["id"]
    h_owner = _headers(owner, ws_id)

    for usr in (t_a, t_b):
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws_id}/members",
                headers=h_owner,
                json={"identifier": usr["user"]["username"], "role": "teacher"},
            )
        ).status_code == 200

    h_ta, h_tb = _headers(t_a, ws_id), _headers(t_b, ws_id)
    cls_a = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "混批A班"})).json()["data"]["id"]
    cls_b = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "混批B班"})).json()["data"]["id"]
    await client.post(f"/api/v1/classes/{cls_a}/members", headers=h_owner, json={"user_id": t_a["user"]["id"], "role": "subject_teacher"})
    await client.post(f"/api/v1/classes/{cls_b}/members", headers=h_owner, json={"user_id": t_b["user"]["id"], "role": "subject_teacher"})

    unauth_op_id = str(uuid.uuid4())
    auth_op1_id = str(uuid.uuid4())
    sess_a1 = str(uuid.uuid4())

    # Batch 1: Teacher A pushes unauthorized Class B op + authorized Class A op
    r1 = await client.post(
        "/api/v1/sync/push",
        headers=h_ta,
        json={
            "operations": [
                _op(cls_b, "attendance_session", str(uuid.uuid4()), "create", {"session_date": "2026-12-23", "period_label": "越权"}, operation_id=unauth_op_id),
                _op(cls_a, "attendance_session", sess_a1, "create", {"session_date": "2026-12-23", "period_label": "正常1"}, operation_id=auth_op1_id),
            ]
        },
    )
    assert r1.status_code == 200, r1.text
    res1 = r1.json()["data"]["results"]
    assert res1[0]["status"] == "rejected" and res1[0]["error"]["code"] == "CLASS_ACCESS_DENIED"
    assert res1[1]["status"] == "applied"

    # Batch 2: Replay SAME unauthorized op_id alongside a fresh authorized op_id (must hit persisted idempotency, no IntegrityError)
    sess_a2 = str(uuid.uuid4())
    r2 = await client.post(
        "/api/v1/sync/push",
        headers=h_ta,
        json={
            "operations": [
                _op(cls_b, "attendance_session", str(uuid.uuid4()), "create", {"session_date": "2026-12-23", "period_label": "越权"}, operation_id=unauth_op_id),
                _op(cls_a, "attendance_session", sess_a2, "create", {"session_date": "2026-12-24", "period_label": "正常2"}),
            ]
        },
    )
    assert r2.status_code == 200, r2.text
    res2 = r2.json()["data"]["results"]
    assert res2[0]["status"] == "rejected" and res2[0]["error"]["code"] == "CLASS_ACCESS_DENIED"
    assert res2[1]["status"] == "applied"

    # Cross-user operation_id collision on unauthorized op in mixed batch MUST return IDEMPOTENCY_CONFLICT
    r3 = await client.post(
        "/api/v1/sync/push",
        headers=h_tb,
        json={
            "operations": [
                _op(cls_a, "attendance_session", str(uuid.uuid4()), "create", {"session_date": "2026-12-23", "period_label": "撞ID"}, operation_id=auth_op1_id),
                _op(cls_b, "attendance_session", str(uuid.uuid4()), "create", {"session_date": "2026-12-23", "period_label": "B班正常"}),
            ]
        },
    )
    assert r3.status_code == 200, r3.text
    res3 = r3.json()["data"]["results"]
    assert res3[0]["status"] == "rejected" and res3[0]["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert res3[1]["status"] == "applied"


def _create_legacy_sqlite_db(db_path: Path, *, drop_recitation_version: bool) -> None:
    """Create a legacy create_all SQLite DB without alembic_version."""
    eng = create_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(eng)
    eng.dispose()
    if drop_recitation_version:
        conn = sqlite3.connect(str(db_path))
        try:
            conn.execute("ALTER TABLE recitation_records DROP COLUMN version")
            conn.commit()
        finally:
            conn.close()


def test_legacy_create_all_sqlite_auto_stamp_and_upgrade(tmp_path: Path):
    # 1. Legacy DB missing recitation_records.version -> stamps 20261222_09 then upgrades to 20261223_15
    legacy_db = tmp_path / "legacy_no_ver.db"
    _create_legacy_sqlite_db(legacy_db, drop_recitation_version=True)

    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "init_db.py"), "--target", "sqlite", "--db-path", str(legacy_db), "init"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"init failed:\nstdout={res.stdout}\nstderr={res.stderr}"

    conn = sqlite3.connect(str(legacy_db))
    try:
        rev = conn.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone()
        assert rev is not None and rev[0] >= "20261223_15"
        rec_cols = {r[1] for r in conn.execute("PRAGMA table_info(recitation_records)").fetchall()}
        assert "version" in rec_cols
        idx_names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        assert "ix_sync_changes_ws_type_entity" in idx_names
        assert "ix_users_lower_username" in idx_names
    finally:
        conn.close()

    # Re-running init on already upgraded DB is idempotent
    res2 = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "init_db.py"), "--target", "sqlite", "--db-path", str(legacy_db), "init"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert res2.returncode == 0, res2.stderr

    # 2. Test run.py::_stamp_legacy_sqlite_if_needed directly on both legacy variants
    spec = importlib.util.spec_from_file_location("tc_run_mod", REPO_ROOT / "run.py")
    assert spec is not None and spec.loader is not None
    run_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run_mod)

    db_old = tmp_path / "run_old.db"
    _create_legacy_sqlite_db(db_old, drop_recitation_version=True)
    assert run_mod._stamp_legacy_sqlite_if_needed(db_old, py_exe=sys.executable) == "20261222_09"
    # Second call sees alembic_version populated and returns None
    assert run_mod._stamp_legacy_sqlite_if_needed(db_old, py_exe=sys.executable) is None

    db_new = tmp_path / "run_new.db"
    _create_legacy_sqlite_db(db_new, drop_recitation_version=False)
    assert run_mod._stamp_legacy_sqlite_if_needed(db_new, py_exe=sys.executable) == "head"
