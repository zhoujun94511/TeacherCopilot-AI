"""Targeted regression tests for v9 Backend/Services/Scripts/Deploy remediation (BE-P0-1..3, BE-P1-1..8, BE-P2-1..3)."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select, update

from app.ai.ocr_adapter import OCRBlock, OCRResult
from app.ai.url_guard import parse_safe_temperature, validate_provider_base_url
from app.cli import create_admin
from app.core.aes_policy import IMMUTABLE_WHITELIST_PATHS
from app.core.aes_transport import AES_ACCEPT_HEADER, AES_HEADER, AES_KEY_ID_HEADER, AES_VERSION, decrypt_json_envelope
from app.core.database import get_session_factory
from app.core.exceptions import AppError
from app.models.ai import AIConversation, AIMessage, AIProvider, AITask
from app.models.auth import Device, RefreshToken
from app.models.base import utcnow
from app.models.core_business import AttendanceRecord, AttendanceSession
from app.models.extended_business import RecitationRecord, TeachingResource
from app.models.files_notifications import FileAsset
from app.models.sync import SyncChange
from app.storage.object_store import get_object_store
from app.workers.ai_tasks import execute_ai_task
from app.workers.maintenance_tasks import run_maintenance_sweep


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


def _op(
    class_id: str,
    entity_type: str,
    entity_id: str,
    operation_type: str,
    payload: dict,
    base_version: int = 0,
) -> dict:
    return {
        "operation_id": str(uuid.uuid4()),
        "class_id": class_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "operation_type": operation_type,
        "base_version": base_version,
        "payload": payload,
    }


def _jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (240, 240, 240)).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_be_p0_1_sync_optimistic_concurrency_and_idempotent_session_create(client: AsyncClient):
    sess = await _register(client, "v9_p01", "v9_p01@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "九年1班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "林一一", "student_no": "901"})
    ).json()["data"]["id"]

    # 1. Point record delete with base_version=0 against v1 MUST trigger VERSION_CONFLICT
    pt_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/points",
            headers=h,
            json={"student_id": stu_id, "delta": 3, "reason": "课堂展示"},
        )
    ).json()["data"]["id"]
    p_zero = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={"operations": [_op(cls_id, "point_record", pt_id, "delete", {"void_reason": "误录"}, 0)]},
    )
    assert p_zero.json()["data"]["results"][0]["status"] == "conflict"
    assert p_zero.json()["data"]["results"][0]["conflict"]["conflict_type"] == "VERSION_CONFLICT"

    p_v1 = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={"operations": [_op(cls_id, "point_record", pt_id, "delete", {"void_reason": "确认作废"}, 1)]},
    )
    assert p_v1.json()["data"]["results"][0]["status"] == "applied"
    assert p_v1.json()["data"]["results"][0]["entity_version"] == 2

    # 2. Recitation record: GET returns version; delete/create with stale base_version=0 conflicts
    task_id = (await client.post(f"/api/v1/classes/{cls_id}/recitations", headers=h, json={"title": "出师表"})).json()["data"]["id"]
    rec_id = (
        await client.put(
            f"/api/v1/recitations/{task_id}/record",
            headers=h,
            json={"student_id": stu_id, "status": "passed", "remark": "熟练"},
        )
    ).json()["data"]["id"]
    recs = (await client.get(f"/api/v1/recitations/{task_id}/records", headers=h)).json()["data"]["items"]
    assert recs[0]["version"] == 1

    r_create = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={"operations": [_op(cls_id, "recitation_record", rec_id, "create", {"task_id": task_id, "student_id": stu_id, "status": "needs_retry"}, 0)]},
    )
    assert r_create.json()["data"]["results"][0]["status"] == "conflict"

    r_del = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={"operations": [_op(cls_id, "recitation_record", rec_id, "delete", {"task_id": task_id, "student_id": stu_id}, 0)]},
    )
    assert r_del.json()["data"]["results"][0]["status"] == "conflict"

    # 3. AttendanceSession idempotent create on existing session does NOT bump version or emit SyncChange
    sess_id = str(uuid.uuid4())
    for idx in range(2):
        res = await client.post(
            "/api/v1/sync/push",
            headers=h,
            json={"operations": [_op(cls_id, "attendance_session", sess_id, "create", {"session_date": "2026-12-23", "period_label": "早读"}, 0)]},
        )
        item = res.json()["data"]["results"][0]
        assert item["status"] == "applied" and item["entity_version"] == 1, f"create #{idx + 1} drifted"

    async with get_session_factory()() as db:
        sess_changes = (
            await db.execute(
                select(SyncChange).where(
                    SyncChange.entity_type == "attendance_session",
                    SyncChange.entity_id == uuid.UUID(sess_id),
                )
            )
        ).scalars().all()
        assert len(sess_changes) == 1


@pytest.mark.asyncio
async def test_be_p0_2_ssrf_fail_closed_dns_ollama_and_outbound_recheck(client: AsyncClient):
    # 1. Fail-closed on DNS failure when strict_dns=True
    with patch("asyncio.AbstractEventLoop.getaddrinfo", side_effect=OSError("DNS unreachable")):
        with pytest.raises(AppError) as exc_info:
            await validate_provider_base_url("https://nonexistent.invalid/v1", "openai", strict_dns=True)
        assert exc_info.value.code == "VALIDATION_ERROR"
        assert exc_info.value.status_code == 400

    # 2. Ollama MUST still block Docker internal services and private container IPs
    for blocked in (
        "http://postgres:5432", "http://redis:6379", "http://minio:9000", "http://ocr:8866",
        "http://asr:8867", "http://nginx:80", "http://web:80", "http://172.18.0.5:9000", "http://10.0.0.2:8000",
    ):
        with pytest.raises(AppError):
            await validate_provider_base_url(blocked, "ollama")

    assert await validate_provider_base_url("http://localhost:11434/v1", "ollama") == "http://localhost:11434/v1"
    assert await validate_provider_base_url("http://127.0.0.1:11434/v1", "ollama") == "http://127.0.0.1:11434/v1"
    assert await validate_provider_base_url("http://[::1]:11434/v1", "ollama") == "http://[::1]:11434/v1"
    fake_docker_ip = AsyncMock(return_value=[(2, 1, 6, "", ("192.168.65.254", 11434))])
    with patch.object(asyncio.get_running_loop(), "getaddrinfo", fake_docker_ip):
        assert await validate_provider_base_url("http://host.docker.internal:11434/v1", "ollama", strict_dns=True) == "http://host.docker.internal:11434/v1"
        with pytest.raises(AppError):
            await validate_provider_base_url("http://host.docker.internal:11434/v1", "openai", strict_dns=True)

    # 3. Outbound re-validation in /chat, /chat/stream, and worker blocks mutated SSRF URL
    sess = await _register(client, "v9_ssrf", "v9_ssrf@example.com")
    h = _headers(sess)
    prov = (
        await client.post(
            "/api/v1/ai/providers",
            headers=h,
            json={"name": "OpenAI", "provider_type": "openai", "api_key": "sk-test", "model_name": "gpt-5"},
        )
    ).json()["data"]
    conv_id = (
        await client.post("/api/v1/ai/conversations", headers=h, json={"title": "SSRF Test", "skill_name": "lesson-planning"})
    ).json()["data"]["id"]

    async with get_session_factory()() as db:
        await db.execute(update(AIProvider).where(AIProvider.id == uuid.UUID(prov["id"])).values(base_url="http://minio:9000/v1"))
        await db.commit()

    chat_r = await client.post(f"/api/v1/ai/conversations/{conv_id}/chat", headers=h, json={"prompt": "hi"})
    assert chat_r.status_code == 422 and chat_r.json()["code"] == "VALIDATION_ERROR"
    stream_r = await client.post(f"/api/v1/ai/conversations/{conv_id}/chat/stream", headers=h, json={"prompt": "hi"})
    assert stream_r.status_code == 422 and stream_r.json()["code"] == "VALIDATION_ERROR"

    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "SSRF班"})).json()["data"]["id"]
    task_id = (
        await client.post("/api/v1/ai/tasks", headers=h, json={"task_type": "lesson_plan", "class_id": cls_id, "provider_id": prov["id"]})
    ).json()["data"]["id"]
    assert (await execute_ai_task(task_id))["status"] == "failed"


@pytest.mark.asyncio
async def test_be_p0_3_aes_enforce_required_get_delete_and_immutable_whitelist(client: AsyncClient):
    await create_admin("admin", "admin_v9_aes@example.com", "超级管理员", "Password123")
    login = (await client.post("/api/v1/auth/login", json={"username_or_email": "admin", "password": "Password123"})).json()["data"]
    h = _headers(login)

    assert "/api/v1/ai/conversations/*/chat/stream" in IMMUTABLE_WHITELIST_PATHS
    assert "/api/v1/public/*" in IMMUTABLE_WHITELIST_PATHS

    upd = await client.put(
        "/api/v1/security/aes-whitelist",
        headers=h,
        json={
            "whitelist_paths": ["/api/v1/health"],
            "encrypted_paths": ["/api/v1/auth/login", "/api/v1/ai/providers", "/api/v1/ai/providers/*"],
            "enforce_required": True,
        },
    )
    assert upd.status_code == 200
    wl_data = upd.json()["data"]
    assert "/api/v1/ai/conversations/*/chat/stream" in wl_data["whitelist_paths"]
    assert "/api/v1/public/*" in wl_data["whitelist_paths"]

    plain_get = await client.get("/api/v1/ai/providers", headers=h)
    assert plain_get.status_code == 400 and plain_get.json()["code"] == "AES_ENCRYPTION_REQUIRED"
    plain_del = await client.delete(f"/api/v1/ai/providers/{uuid.uuid4()}", headers=h)
    assert plain_del.status_code == 400 and plain_del.json()["code"] == "AES_ENCRYPTION_REQUIRED"

    hs = (await client.post("/api/v1/security/handshake", json={"mode": "compat"})).json()["data"]
    key = base64.b64decode(hs["session_key"])
    enc_get = await client.get(
        "/api/v1/ai/providers",
        headers={**h, AES_ACCEPT_HEADER: AES_VERSION, AES_KEY_ID_HEADER: hs["key_id"]},
    )
    assert enc_get.status_code == 200 and enc_get.headers.get(AES_HEADER) == AES_VERSION
    assert json.loads(decrypt_json_envelope(enc_get.content, key).decode("utf-8"))["code"] == "OK"

    env_example = (Path(__file__).resolve().parents[2] / ".env.example").read_text(encoding="utf-8")
    assert "/api/v1/auth/qr-login/*," in env_example


@pytest.mark.asyncio
async def test_be_p1_1_cross_class_private_file_and_crop_isolation(client: AsyncClient):
    owner = await _register(client, "v9_f_owner", "v9_f_owner@example.com")
    t_a = await _register(client, "v9_f_ta", "v9_f_ta@example.com")
    t_b = await _register(client, "v9_f_tb", "v9_f_tb@example.com")
    ws_id = owner["workspaces"][0]["id"]
    h_owner = _headers(owner, ws_id)

    for usr in (t_a, t_b):
        add_m = await client.post(
            f"/api/v1/workspaces/{ws_id}/members",
            headers=h_owner,
            json={"identifier": usr["user"]["username"], "role": "teacher"},
        )
        assert add_m.status_code == 200, add_m.text

    h_ta, h_tb = _headers(t_a, ws_id), _headers(t_b, ws_id)
    cls_a = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "A班"})).json()["data"]["id"]
    cls_b = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "B班"})).json()["data"]["id"]
    await client.post(f"/api/v1/classes/{cls_a}/members", headers=h_owner, json={"user_id": t_a["user"]["id"], "role": "subject_teacher"})
    await client.post(f"/api/v1/classes/{cls_b}/members", headers=h_owner, json={"user_id": t_b["user"]["id"], "role": "subject_teacher"})

    priv_fid = (await client.post("/api/v1/files/upload", headers=h_owner, files={"file": ("secret.jpg", _jpeg_bytes(), "image/jpeg")})).json()["data"]["id"]
    exam_fid = (await client.post("/api/v1/files/upload", headers=h_owner, files={"file": ("cls_a_exam.jpg", _jpeg_bytes(), "image/jpeg")})).json()["data"]["id"]
    task_id = (
        await client.post("/api/v1/ai/tasks", headers=h_owner, json={"task_type": "exam_grading", "class_id": cls_a, "input_payload": {"file_id": exam_fid}})
    ).json()["data"]["id"]

    crop_id = uuid.uuid4()
    crop_key = f"ws/{ws_id}/crops/{task_id}/{crop_id.hex}.jpg"
    raw_crop = _jpeg_bytes()
    get_object_store().put_bytes("teacher-copilot-private", crop_key, raw_crop, "image/jpeg")
    async with get_session_factory()() as db:
        db.add(
            FileAsset(
                id=crop_id, workspace_id=uuid.UUID(ws_id), bucket="teacher-copilot-private",
                object_key=crop_key, original_filename="crop_q1.jpg", mime_type="image/jpeg",
                size_bytes=len(raw_crop), sha256="a" * 64, uploaded_by=uuid.UUID(owner["user"]["id"]),
            )
        )
        await db.commit()

    owner_files = (await client.get("/api/v1/files", headers=h_owner)).json()["data"]["items"]
    assert str(crop_id) not in {f["id"] for f in owner_files}

    tb_files = (await client.get("/api/v1/files", headers=h_tb)).json()["data"]["items"]
    assert {f["id"] for f in tb_files} == set()
    for path in (f"/api/v1/files/{priv_fid}/meta", f"/api/v1/files/{exam_fid}/meta", f"/api/v1/files/{exam_fid}/content", f"/api/v1/files/{crop_id}/meta", f"/api/v1/files/{crop_id}/content"):
        assert (await client.get(path, headers=h_tb)).status_code == 403

    ta_files = (await client.get("/api/v1/files", headers=h_ta)).json()["data"]["items"]
    assert {f["id"] for f in ta_files} == {exam_fid}
    assert (await client.get(f"/api/v1/files/{exam_fid}/meta", headers=h_ta)).status_code == 200
    assert (await client.get(f"/api/v1/files/{crop_id}/content", headers=h_ta)).status_code == 200
    assert (await client.get(f"/api/v1/files/{priv_fid}/meta", headers=h_ta)).status_code == 403


@pytest.mark.asyncio
async def test_be_p1_2_and_p1_3_sync_delete_conflict_soft_deleted_session_and_preauth(client: AsyncClient):
    sess = await _register(client, "v9_sync_c", "v9_sync_c@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "同步冲突班"})).json()["data"]["id"]
    stu_id = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "陈小乐", "student_no": "101"})).json()["data"]["id"]

    # BE-P1-3: All-unauthorized push skips cursor lock and prefetch_sync_batch
    with (
        patch("app.modules.sync.router.acquire_workspace_sync_cursor_lock") as mock_lock,
        patch("app.modules.sync.router.prefetch_sync_batch") as mock_prefetch,
    ):
        unauth_res = await client.post(
            "/api/v1/sync/push",
            headers=h,
            json={"operations": [_op(str(uuid.uuid4()), "attendance_session", str(uuid.uuid4()), "create", {"session_date": "2026-12-23", "period_label": "越权"})]},
        )
        assert unauth_res.json()["data"]["results"][0]["error"]["code"] == "CLASS_ACCESS_DENIED"
        mock_lock.assert_not_called()
        mock_prefetch.assert_not_called()

    # BE-P1-2 (1): attendance_record delete conflict -> apply_client soft-deletes record
    att_sess_id, att_rec_id = str(uuid.uuid4()), str(uuid.uuid4())
    await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={
            "operations": [
                _op(cls_id, "attendance_session", att_sess_id, "create", {"session_date": "2026-12-23", "period_label": "第1节"}),
                _op(cls_id, "attendance_record", att_rec_id, "create", {"session_id": att_sess_id, "student_id": stu_id, "status": "present"}),
            ]
        },
    )
    del_c = (
        await client.post(
            "/api/v1/sync/push",
            headers=h,
            json={"operations": [_op(cls_id, "attendance_record", att_rec_id, "delete", {"session_id": att_sess_id, "student_id": stu_id}, 99)]},
        )
    ).json()["data"]["results"][0]
    assert del_c["status"] == "conflict"
    assert (await client.post("/api/v1/sync/resolve-conflict", headers=h, json={"conflict_id": del_c["conflict"]["conflict_id"], "strategy": "apply_client_as_new_revision"})).status_code == 200
    async with get_session_factory()() as db:
        ar = (await db.execute(select(AttendanceRecord).where(AttendanceRecord.id == uuid.UUID(att_rec_id)))).scalar_one()
        assert ar.deleted_at is not None

    # BE-P1-2 (2): attendance_record conflict blocked when parent session is soft-deleted
    sess2_id, rec2_id = str(uuid.uuid4()), str(uuid.uuid4())
    await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={
            "operations": [
                _op(cls_id, "attendance_session", sess2_id, "create", {"session_date": "2026-12-24", "period_label": "第2节"}),
                _op(cls_id, "attendance_record", rec2_id, "create", {"session_id": sess2_id, "student_id": stu_id, "status": "present"}),
            ]
        },
    )
    c2 = (
        await client.post(
            "/api/v1/sync/push",
            headers=h,
            json={"operations": [_op(cls_id, "attendance_record", rec2_id, "update", {"session_id": sess2_id, "student_id": stu_id, "status": "late"}, 99)]},
        )
    ).json()["data"]["results"][0]["conflict"]["conflict_id"]
    async with get_session_factory()() as db:
        await db.execute(update(AttendanceSession).where(AttendanceSession.id == uuid.UUID(sess2_id)).values(deleted_at=utcnow()))
        await db.commit()
    assert (await client.post("/api/v1/sync/resolve-conflict", headers=h, json={"conflict_id": c2, "strategy": "apply_client_as_new_revision"})).status_code == 404

    # BE-P1-2 (3): recitation_record delete conflict -> apply_client deletes row
    rt_id = (await client.post(f"/api/v1/classes/{cls_id}/recitations", headers=h, json={"title": "春晓"})).json()["data"]["id"]
    rc_id = (await client.put(f"/api/v1/recitations/{rt_id}/record", headers=h, json={"student_id": stu_id, "status": "passed"})).json()["data"]["id"]
    rc_c = (
        await client.post(
            "/api/v1/sync/push",
            headers=h,
            json={"operations": [_op(cls_id, "recitation_record", rc_id, "delete", {"task_id": rt_id, "student_id": stu_id}, 99)]},
        )
    ).json()["data"]["results"][0]
    assert rc_c["status"] == "conflict"
    assert (await client.post("/api/v1/sync/resolve-conflict", headers=h, json={"conflict_id": rc_c["conflict"]["conflict_id"], "strategy": "apply_client_as_new_revision"})).status_code == 200
    async with get_session_factory()() as db:
        assert (await db.execute(select(RecitationRecord).where(RecitationRecord.id == uuid.UUID(rc_id)))).scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_be_p1_4_and_p1_5_temperature_concurrent_delete_and_deactivated_provider(client: AsyncClient):
    assert parse_safe_temperature({"temperature": None}, 0.3) == 0.3
    assert parse_safe_temperature({"temperature": "bad"}, 0.2) == 0.2
    assert parse_safe_temperature({"temperature": float("nan")}, 0.4) == 0.4
    assert parse_safe_temperature({"temperature": True}, 0.3) == 0.3
    assert parse_safe_temperature({"temperature": 0.7}, 0.3) == 0.7

    sess = await _register(client, "v9_ai_p1", "v9_ai_p1@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "AI班"})).json()["data"]["id"]
    exam_id = (await client.post(f"/api/v1/classes/{cls_id}/exams", headers=h, json={"title": "月考", "subject": "数学", "exam_date": "2026-12-23"})).json()["data"]["id"]
    fid = (await client.post("/api/v1/files/upload", headers=h, files={"file": ("p.jpg", _jpeg_bytes(), "image/jpeg")})).json()["data"]["id"]

    prov = (
        await client.post(
            "/api/v1/ai/providers",
            headers=h,
            json={"name": "Qwen", "provider_type": "qwen", "api_key": "sk-test", "model_name": "qwen-flash", "default_params": {"temperature": None}},
        )
    ).json()["data"]
    conv_id = (await client.post("/api/v1/ai/conversations", headers=h, json={"title": "并发删", "skill_name": "lesson-planning"})).json()["data"]["id"]

    async def _delete_conv_during_chat(_cfg, _msgs):
        async with get_session_factory()() as db:
            c = await db.get(AIConversation, uuid.UUID(conv_id))
            if c is not None:
                await db.delete(c)
                await db.commit()
        return "AI 草稿回复"

    mock_adapter = AsyncMock()
    mock_adapter.chat_completion.side_effect = _delete_conv_during_chat
    with patch("app.modules.ai.chat_router.get_provider_adapter", return_value=mock_adapter):
        r_chat = await client.post(f"/api/v1/ai/conversations/{conv_id}/chat", headers=h, json={"prompt": "帮我备课"})
        assert r_chat.status_code == 200 and r_chat.json()["data"]["reply"] == "AI 草稿回复"

    conv2_id = (await client.post("/api/v1/ai/conversations", headers=h, json={"title": "并发删2", "skill_name": "lesson-planning"})).json()["data"]["id"]

    async def _stream_then_delete(_cfg, _msgs):
        yield "流式片段"
        async with get_session_factory()() as db:
            c = await db.get(AIConversation, uuid.UUID(conv2_id))
            if c is not None:
                await db.delete(c)
                await db.commit()

    mock_adapter.stream_chat_completion = _stream_then_delete
    with patch("app.modules.ai.chat_router.get_provider_adapter", return_value=mock_adapter):
        r_stream = await client.post(f"/api/v1/ai/conversations/{conv2_id}/chat/stream", headers=h, json={"prompt": "流式备课"})
        assert r_stream.status_code == 200 and "event: done" in r_stream.text
    async with get_session_factory()() as db:
        assert (await db.execute(select(AIMessage).where(AIMessage.conversation_id == uuid.UUID(conv2_id)))).scalars().all() == []

    # BE-P1-5: Deactivated provider rejected in API and Worker
    queued_task_id = (
        await client.post("/api/v1/ai/tasks", headers=h, json={"task_type": "exam_grading", "class_id": cls_id, "provider_id": prov["id"]})
    ).json()["data"]["id"]
    assert (await client.put(f"/api/v1/ai/providers/{prov['id']}", headers=h, json={"is_active": False})).status_code == 200

    conv3_id = (await client.post("/api/v1/ai/conversations", headers=h, json={"title": "停用测试", "skill_name": "lesson-planning"})).json()["data"]["id"]
    for url, body in (
        ("/api/v1/ai/tasks", {"task_type": "exam_grading", "class_id": cls_id, "provider_id": prov["id"]}),
        ("/api/v1/ai/tasks/batch-create", {"class_id": cls_id, "exam_id": exam_id, "file_ids": [fid], "provider_id": prov["id"]}),
        (f"/api/v1/ai/conversations/{conv3_id}/chat", {"prompt": "hi", "provider_id": prov["id"]}),
        (f"/api/v1/ai/conversations/{conv3_id}/chat/stream", {"prompt": "hi", "provider_id": prov["id"]}),
    ):
        resp = await client.post(url, headers=h, json=body)
        assert resp.status_code == 400 and resp.json()["code"] == "INVALID_OPERATION", f"{url}: {resp.status_code}"

    w_res = await execute_ai_task(queued_task_id)
    assert w_res["status"] == "failed" and w_res["error_code"] == "AI_PROVIDER_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_be_p1_6_p2_1_p2_2_p2_3_replay_device_revoke_admin_flag_cleanup_and_sweep(client: AsyncClient):
    await create_admin("admin", "admin_v9_flag@example.com", "超级管理员", "Password123")
    admin_login = (await client.post("/api/v1/auth/login", json={"username_or_email": "admin", "password": "Password123"})).json()["data"]
    assert admin_login["user"]["is_platform_admin"] is True
    assert (await client.get("/api/v1/auth/me", headers=_headers(admin_login))).json()["data"]["user"]["is_platform_admin"] is True

    user_sess = await _register(client, "v9_regular", "v9_regular@example.com")
    assert user_sess["user"]["is_platform_admin"] is False
    assert (await client.get("/api/v1/auth/me", headers=_headers(user_sess))).json()["data"]["user"]["is_platform_admin"] is False

    # BE-P1-6: Refresh token replay revokes Device.is_revoked=True, blocking Access Token immediately
    old_refresh = user_sess["refresh_token"]
    refreshed = (await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})).json()["data"]
    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert replay.status_code == 401 and replay.json()["code"] == "AUTH_TOKEN_REVOKED"
    blocked_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refreshed['access_token']}", "X-Workspace-Id": user_sess["workspaces"][0]["id"]},
    )
    assert blocked_me.status_code == 401 and blocked_me.json()["code"] == "AUTH_TOKEN_REVOKED"
    async with get_session_factory()() as db:
        dev = await db.get(Device, uuid.UUID(user_sess["device_id"]))
        assert dev is not None and dev.is_revoked is True

    # BE-P2-2 (1): PATCH /resources/{id} deletes replaced old_object_key
    h_admin = _headers(admin_login)
    res_id = (await client.post("/api/v1/resources", headers=h_admin, json={"category": "教案", "title": "旧版教案", "content": "# V1"})).json()["data"]["id"]
    async with get_session_factory()() as db:
        tr = await db.get(TeachingResource, uuid.UUID(res_id))
        assert tr is not None and tr.object_key is not None
        old_key = tr.object_key
    assert get_object_store().get_bytes("teacher-copilot-private", old_key) is not None
    assert (await client.patch(f"/api/v1/resources/{res_id}", headers=h_admin, json={"content": "# V2"})).status_code == 200
    assert get_object_store().get_bytes("teacher-copilot-private", old_key) is None

    # BE-P2-2 (2): Cancelled grading task cleans up newly uploaded crop objects
    cls_id = (await client.post("/api/v1/classes", headers=h_admin, json={"name": "回收班"})).json()["data"]["id"]
    await client.post("/api/v1/ai/providers", headers=h_admin, json={"name": "Qwen", "provider_type": "qwen", "api_key": "sk-test", "model_name": "qwen-vl-max"})
    fid = (await client.post("/api/v1/files/upload", headers=h_admin, files={"file": ("e.jpg", _jpeg_bytes(), "image/jpeg")})).json()["data"]["id"]
    t_cancel_id = (
        await client.post("/api/v1/ai/tasks", headers=h_admin, json={"task_type": "exam_grading", "class_id": cls_id, "input_payload": {"file_id": fid}})
    ).json()["data"]["id"]
    crop_url = "data:image/jpeg;base64," + base64.b64encode(_jpeg_bytes()).decode("ascii")

    class _FakeOCR:
        async def recognize_image_bytes(self, _img: bytes, filename: str = "exam.jpg") -> OCRResult:
            return OCRResult(status="ok", full_text="1. 1+1=2", blocks=[OCRBlock(text="1. 1+1=2", confidence=0.98, bbox=[0, 0, 10, 10])], question_crops=[{"no": "1", "crop_data_url": crop_url}])

    async def _cancel_mid_llm(_cfg, _msgs):
        async with get_session_factory()() as cancel_db:
            await cancel_db.execute(update(AITask).where(AITask.id == uuid.UUID(t_cancel_id)).values(status="cancelled"))
            await cancel_db.commit()
        return '{"total_score": 10, "full_score": 10, "overall_comment": "ok", "questions": [{"no": "1", "score": 10, "full_score": 10, "confidence": 95}]}'

    deleted_keys: list[str] = []
    orig_delete = get_object_store().delete

    def _spy_delete(bucket: str, key: str | None = None):
        deleted_keys.append(key or bucket)
        return orig_delete(bucket, key)

    fake_llm = AsyncMock()
    fake_llm.chat_completion.side_effect = _cancel_mid_llm
    with (
        patch("app.workers.ai_tasks.get_provider_adapter", return_value=fake_llm),
        patch.object(get_object_store(), "delete", side_effect=_spy_delete),
    ):
        assert (await execute_ai_task(t_cancel_id, ocr_adapter=_FakeOCR()))["status"] == "cancelled"  # type: ignore[arg-type]
    assert any(f"/crops/{t_cancel_id}/" in k for k in deleted_keys)

    # BE-P2-3: maintenance_sweep prunes naturally expired (>24h) unrevoked RefreshTokens
    now = utcnow()
    old_exp_id, active_id = uuid.uuid4(), uuid.uuid4()
    async with get_session_factory()() as db:
        db.add_all([
            RefreshToken(id=old_exp_id, user_id=uuid.UUID(admin_login["user"]["id"]), device_id=uuid.UUID(admin_login["device_id"]), token_hash="h_old_" + old_exp_id.hex, token_family_id=uuid.uuid4(), expires_at=now - timedelta(hours=30), revoked_at=None),
            RefreshToken(id=active_id, user_id=uuid.UUID(admin_login["user"]["id"]), device_id=uuid.UUID(admin_login["device_id"]), token_hash="h_act_" + active_id.hex, token_family_id=uuid.uuid4(), expires_at=now + timedelta(days=5), revoked_at=None),
        ])
        await db.commit()
    assert (await run_maintenance_sweep())["pruned_tokens"] >= 1
    async with get_session_factory()() as db:
        assert await db.get(RefreshToken, old_exp_id) is None
        assert await db.get(RefreshToken, active_id) is not None

    # Static checks for BE-P1-7, BE-P1-8, BE-P2-1
    root = Path(__file__).resolve().parents[2]
    run_py = (root / "run.py").read_text(encoding="utf-8")
    assert "Base.metadata.create_all" not in run_py and '"alembic"' in run_py
    compose = (root / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "start_period: 30s" in compose and "api:\n        condition: service_healthy" in compose
    seed_py = (root / "scripts" / "seed_demo_data.py").read_text(encoding="utf-8")
    assert '"outcome":' not in seed_py and '"result": "已达成家校协同计划"' in seed_py
