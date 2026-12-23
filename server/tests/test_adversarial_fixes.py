"""Unit & integration tests for backend adversarial audit fixes (P0-1~4, P1-1~2, P2-1~4)."""

from __future__ import annotations

import asyncio
import base64
import gc
import io
import json
import os
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.ocr_adapter import OCRBlock, OCRResult, PaddleOCRAdapter
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.http_pool import close_shared_http_client, get_shared_http_client
from app.models.ai import AITask, AITaskLog, AITaskResult
from app.models.core_business import AttendanceRecord, AttendanceSession
from app.models.sync import SyncOperation
from app.models.workspace import ClassMember
from app.modules.ai.grading_helpers import get_inprocess_grading_semaphore
from app.modules.dashboard.router import clear_dashboard_summary_cache
from app.workers.ai_tasks import execute_ai_task


async def _reg(client: AsyncClient, username: str, email: str, password: str = "Pass123456!") -> dict:
    r = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "display_name": username,
            "device_identifier": f"dev-{username}",
            "platform": "web",
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    return {
        "access_token": data["access_token"],
        "workspace_id": data["workspaces"][0]["id"],
        "user_id": data["user"]["id"],
        "device_id": data["device_id"],
    }


def _headers(sess: dict) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {sess['access_token']}",
        "X-Workspace-Id": sess["workspace_id"],
        "X-Sync-Protocol-Version": "1.0",
    }


def _tiny_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (24, 24), color=(235, 235, 235))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# P0-1 & P2-2: Concurrent idempotency IntegrityError rollback must NOT trigger MissingGreenlet
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_p0_1_tasks_and_batch_create_concurrent_idempotency_rollback(client: AsyncClient):
    sess = await _reg(client, "p01_teacher", "p01@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "六年级1班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "林知行", "student_no": "601"})
    ).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "单元测试", "subject": "数学", "exam_date": "2026-12-23", "full_score": 100},
        )
    ).json()["data"]["id"]

    # 1. Single task POST /ai/tasks concurrent idempotency race (pre-check misses, flush raises IntegrityError)
    single_idem = f"single-race-{uuid.uuid4().hex}"
    r_first = await client.post(
        "/api/v1/ai/tasks",
        headers=h,
        json={
            "class_id": cls_id,
            "task_type": "exam_grading",
            "source_type": "exam",
            "source_id": exam_id,
            "student_id": stu_id,
            "idempotency_key": single_idem,
            "input_payload": {},
        },
    )
    assert r_first.status_code == 200, r_first.text
    first_task_id = r_first.json()["data"]["id"]

    orig_scalar = None
    import app.modules.ai.tasks_router as tasks_router_mod

    orig_scalar = tasks_router_mod.db_scalar_one_or_none
    call_count = 0

    async def _miss_first_scalar(db, stmt):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return None
        return await orig_scalar(db, stmt)

    with patch.object(tasks_router_mod, "db_scalar_one_or_none", side_effect=_miss_first_scalar):
        r_race = await client.post(
            "/api/v1/ai/tasks",
            headers=h,
            json={
                "class_id": cls_id,
                "task_type": "exam_grading",
                "source_type": "exam",
                "source_id": exam_id,
                "student_id": stu_id,
                "idempotency_key": single_idem,
                "input_payload": {},
            },
        )
    assert r_race.status_code == 200, r_race.text
    assert r_race.json()["data"]["reused"] is True
    assert r_race.json()["data"]["id"] == first_task_id

    # 2. Batch create POST /ai/tasks/batch-create concurrent idempotency race + student_name mapping + count check
    up1 = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("601_林知行.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    up2 = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("unknown_paper.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    assert up1.status_code == 200 and up2.status_code == 200
    f1, f2 = up1.json()["data"]["id"], up2.json()["data"]["id"]

    batch_idem = f"batch-race-{uuid.uuid4().hex}"
    b1 = await client.post(
        "/api/v1/ai/tasks/batch-create",
        headers=h,
        json={"class_id": cls_id, "exam_id": exam_id, "file_ids": [f1], "idempotency_key": batch_idem},
    )
    assert b1.status_code == 200, b1.text
    created_batch_tid = b1.json()["data"]["items"][0]["task_id"]

    # P2-2: Mismatched file count on same batch idempotency key MUST return 409
    b_mismatch = await client.post(
        "/api/v1/ai/tasks/batch-create",
        headers=h,
        json={"class_id": cls_id, "exam_id": exam_id, "file_ids": [f1, f2], "idempotency_key": batch_idem},
    )
    assert b_mismatch.status_code == 409
    assert b_mismatch.json()["code"] == "IDEMPOTENCY_CONFLICT"

    # Simulate concurrent batch-create: first _reuse_existing_batch_tasks returns None, flush hits IntegrityError,
    # rollback runs, recovery path queries using snapshotted ws_id and maps student_name cleanly.
    import app.modules.ai.batch_grading_router as batch_mod

    orig_reuse = batch_mod._reuse_existing_batch_tasks
    reuse_calls = 0

    async def _miss_first_reuse(*args, **kwargs):
        nonlocal reuse_calls
        reuse_calls += 1
        if reuse_calls == 1:
            return None
        return await orig_reuse(*args, **kwargs)

    with patch.object(batch_mod, "_reuse_existing_batch_tasks", side_effect=_miss_first_reuse):
        b_race = await client.post(
            "/api/v1/ai/tasks/batch-create",
            headers=h,
            json={"class_id": cls_id, "exam_id": exam_id, "file_ids": [f1], "idempotency_key": batch_idem},
        )
    assert b_race.status_code == 200, b_race.text
    b_data = b_race.json()["data"]
    assert b_data["reused"] is True
    assert b_data["items"][0]["task_id"] == created_batch_tid
    assert b_data["items"][0]["student_name"] == "林知行"


@pytest.mark.asyncio
async def test_p0_1_and_p2_1_worker_rollback_safe_and_preserves_file_error_log(client: AsyncClient):
    sess = await _reg(client, "p01_worker", "p01w@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "六年级2班"})).json()["data"]["id"]

    # Create task with malformed file_id to exercise P2-1 warning log preservation across L207 rollback
    t_resp = await client.post(
        "/api/v1/ai/tasks",
        headers=h,
        json={
            "class_id": cls_id,
            "task_type": "exam_grading",
            "input_payload": {"file_id": "not-a-valid-uuid"},
        },
    )
    assert t_resp.status_code == 200
    task_id = t_resp.json()["data"]["id"]

    # Cancel task right during OCR/preprocess by patching db.rollback? No: let's test both paths separately!
    # First run execute_ai_task with no provider so stage 2 commits preprocess_logs (including invalid file_id warning)
    res_no_prov = await execute_ai_task(task_id)
    assert res_no_prov["status"] == "failed"

    async with get_session_factory()() as db:
        logs = (
            await db.execute(select(AITaskLog).where(AITaskLog.task_id == uuid.UUID(task_id)))
        ).scalars().all()
        assert any("读取试卷原图记录失败" in lg.message for lg in logs)

    # Now test P0-1 in worker: task is cancelled concurrently before locked_pre check -> no MissingGreenlet
    t2_resp = await client.post(
        "/api/v1/ai/tasks",
        headers=h,
        json={"class_id": cls_id, "task_type": "exam_grading", "input_payload": {}},
    )
    t2_id = t2_resp.json()["data"]["id"]

    orig_rollback = AsyncSession.rollback
    cancelled_once = False

    async def _cancel_concurrently_on_rollback(self_db):
        nonlocal cancelled_once
        await orig_rollback(self_db)
        if not cancelled_once:
            cancelled_once = True
            async with get_session_factory()() as other_db:
                t_row = await other_db.get(AITask, uuid.UUID(t2_id))
                if t_row is not None and t_row.status == "processing":
                    t_row.status = "cancelled"
                    await other_db.commit()

    with patch.object(AsyncSession, "rollback", _cancel_concurrently_on_rollback):
        out = await execute_ai_task(t2_id)
    assert out["status"] == "cancelled"
    assert out["skipped"] is True


# ---------------------------------------------------------------------------
# P0-2: GET /ai/tasks/{task_id} dynamically hydrates crop_data_url without mutating DB
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_p0_2_task_detail_hydrates_crop_data_url_without_db_mutation(client: AsyncClient):
    sess = await _reg(client, "p02_crop", "p02@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "六年级3班"})).json()["data"]["id"]
    prov = await client.post(
        "/api/v1/ai/providers",
        headers=h,
        json={
            "provider_type": "openai",
            "display_name": "Test Vision",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test-p02-key-123456",
            "model_name": "gpt-4o",
            "is_default": True,
        },
    )
    assert prov.status_code == 200

    jpeg_bytes = _tiny_jpeg_bytes()
    crop_b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    up = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("exam.jpg", jpeg_bytes, "image/jpeg")},
    )
    assert up.status_code == 200
    fid = up.json()["data"]["id"]

    t_resp = await client.post(
        "/api/v1/ai/tasks",
        headers=h,
        json={"class_id": cls_id, "task_type": "exam_grading", "input_payload": {"file_id": fid}},
    )
    task_id = t_resp.json()["data"]["id"]

    mock_ocr = MagicMock(spec=PaddleOCRAdapter)
    mock_ocr.recognize_image_bytes = AsyncMock(
        return_value=OCRResult(
            status="ok",
            full_text="1. 4+5=9",
            blocks=[OCRBlock(text="1. 4+5=9", confidence=0.98)],
            avg_confidence=0.98,
            low_confidence_blocks=0,
            question_crops=[{"no": "1", "crop_data_url": f"data:image/jpeg;base64,{crop_b64}"}],
            elapsed_ms=10,
        )
    )
    fake_llm = json.dumps(
        {
            "total_score": 10,
            "full_score": 10,
            "overall_comment": "不错",
            "questions": [
                {
                    "no": "1",
                    "question": "4+5=?",
                    "student_answer": "9",
                    "standard_answer": "9",
                    "score": 10,
                    "full_score": 10,
                    "result": "correct",
                    "confidence": 96,
                    "comment": "正确",
                }
            ],
        },
        ensure_ascii=False,
    )
    fake_adapter = MagicMock()
    fake_adapter.chat_completion = AsyncMock(return_value=fake_llm)

    with patch("app.workers.ai_tasks.get_provider_adapter", return_value=fake_adapter):
        res_out = await execute_ai_task(task_id, ocr_adapter=mock_ocr)
    assert res_out["status"] == "review_required"

    # Save teacher review
    rev = await client.put(
        f"/api/v1/ai/tasks/{task_id}/review",
        headers=h,
        json={"total_score": 9, "overall_comment": "人工微调", "questions": [{"no": "1", "score": 9, "full_score": 10}]},
    )
    assert rev.status_code == 200

    # Detail API must inject data:image/jpeg;base64,... into BOTH raw_ai_output & teacher_edited_output
    detail = await client.get(f"/api/v1/ai/tasks/{task_id}", headers=h)
    assert detail.status_code == 200, detail.text
    result_obj = detail.json()["data"]["result"]
    raw_q0 = result_obj["raw_ai_output"]["questions"][0]
    edit_q0 = result_obj["teacher_edited_output"]["questions"][0]
    assert raw_q0["crop_file_id"]
    assert raw_q0["crop_data_url"] == f"data:image/jpeg;base64,{crop_b64}"
    assert edit_q0["crop_data_url"] == f"data:image/jpeg;base64,{crop_b64}"

    # Verify DB itself still has NO crop_data_url stored
    async with get_session_factory()() as db:
        tr = (await db.execute(select(AITaskResult).where(AITaskResult.task_id == uuid.UUID(task_id)))).scalar_one()
        assert "crop_data_url" not in tr.raw_ai_output["questions"][0]
        assert "crop_data_url" not in tr.teacher_edited_output["questions"][0]


# ---------------------------------------------------------------------------
# P0-3: Mobile offline recitation update with base_version=0 must NOT false-conflict
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_p0_3_recitation_offline_base_version_zero_no_false_conflict(client: AsyncClient):
    sess = await _reg(client, "p03_rec", "p03@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "五年级3班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "周明轩", "student_no": "503"})
    ).json()["data"]["id"]
    task_id = (
        await client.post(f"/api/v1/classes/{cls_id}/recitations", headers=h, json={"title": "《静夜思》"})
    ).json()["data"]["id"]

    # Online update creates version 1, then version 2
    r1 = await client.put(
        f"/api/v1/recitations/{task_id}/record",
        headers=h,
        json={"student_id": stu_id, "status": "needs_retry"},
    )
    assert r1.status_code == 200
    rec_id = r1.json()["data"]["id"]
    r2 = await client.put(
        f"/api/v1/recitations/{task_id}/record",
        headers=h,
        json={"student_id": stu_id, "status": "passed"},
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["entity_version"] == 2

    # GET /recitations/{task_id}/records exposes real version for optimistic concurrency (v9 BE-P0-1)
    recs = (await client.get(f"/api/v1/recitations/{task_id}/records", headers=h)).json()["data"]["items"]
    assert recs[0]["version"] == 2

    # Stale base_version=0 against existing v2 MUST trigger VERSION_CONFLICT (escape hatch removed in v9)
    stale_push = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": cls_id,
                    "entity_type": "recitation_record",
                    "entity_id": rec_id,
                    "operation_type": "update",
                    "base_version": 0,
                    "payload": {"task_id": task_id, "student_id": stu_id, "status": "needs_retry", "remark": "旧版本覆盖"},
                }
            ],
        },
    )
    assert stale_push.status_code == 200, stale_push.text
    stale_item = stale_push.json()["data"]["results"][0]
    assert stale_item["status"] == "conflict"
    assert stale_item["conflict"]["conflict_type"] == "VERSION_CONFLICT"
    assert stale_item["conflict"]["server_version"] == 2

    # Offline update carrying real base_version=2 applies cleanly to version 3
    push = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": cls_id,
                    "entity_type": "recitation_record",
                    "entity_id": rec_id,
                    "operation_type": "update",
                    "base_version": 2,
                    "payload": {"task_id": task_id, "student_id": stu_id, "status": "needs_retry", "remark": "移动端离线改"},
                }
            ],
        },
    )
    assert push.status_code == 200, push.text
    item = push.json()["data"]["results"][0]
    assert item["status"] == "applied"
    assert item["entity_version"] == 3


# ---------------------------------------------------------------------------
# P0-4: Savepoint IntegrityError drops SyncBatchCache so subsequent ops persist cleanly
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_p0_4_sync_push_savepoint_rollback_degrades_cache_and_subsequent_ops_succeed(client: AsyncClient):
    sess = await _reg(client, "p04_sync", "p04@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "四年级1班"})).json()["data"]["id"]
    stu1 = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "甲同学", "student_no": "401"})
    ).json()["data"]["id"]
    stu2 = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "乙同学", "student_no": "402"})
    ).json()["data"]["id"]

    sess_id = str(uuid.uuid4())
    rec1_id = str(uuid.uuid4())

    # Seed session (v1) + attendance record for stu1 (id=rec1_id, v1)
    seed = await client.post(
        "/api/v1/sync/push",
        headers=h,
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": cls_id,
                    "entity_type": "attendance_session",
                    "entity_id": sess_id,
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {"session_date": "2026-12-23", "period_label": "早自习"},
                },
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": cls_id,
                    "entity_type": "attendance_record",
                    "entity_id": rec1_id,
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {"session_id": sess_id, "student_id": stu1, "status": "present"},
                },
            ],
        },
    )
    assert seed.status_code == 200
    assert [r["status"] for r in seed.json()["data"]["results"]] == ["applied", "applied"]

    # Now push a batch where:
    # - Op 1 updates sess_id AND collides on SyncOperation PK (simulated concurrent insert after prefetch)
    #   -> savepoint rolls back and expires sess_id in session!
    # - Op 2 updates the SAME sess_id (must NOT crash with MissingGreenlet or treat sess_id as missing!)
    # - Op 3 creates an attendance record for stu2 using colliding PK rec1_id -> real SQLite IntegrityError
    # - Op 4 updates rec1_id for stu1 (base_version=1) -> must re-query DB and apply cleanly to v2!
    op1_id = str(uuid.uuid4())
    op2_id = str(uuid.uuid4())
    op3_id = str(uuid.uuid4())
    op4_id = str(uuid.uuid4())

    import app.modules.sync.router as sync_router_mod

    orig_prefetch = sync_router_mod.prefetch_sync_batch

    async def _prefetch_then_inject_concurrent_op(session, ws_id, operations):
        cache = await orig_prefetch(session, ws_id, operations)
        # Simulate another concurrent worker committing op1_id right after prefetch
        async with get_session_factory()() as other_db:
            other_db.add(
                SyncOperation(
                    operation_id=uuid.UUID(op1_id),
                    device_id=uuid.UUID(sess["device_id"]),
                    user_id=uuid.UUID(sess["user_id"]),
                    workspace_id=uuid.UUID(sess["workspace_id"]),
                    entity_type="attendance_session",
                    entity_id=uuid.UUID(sess_id),
                    operation_type="update",
                    base_version=1,
                    result_status="applied",
                    response_snapshot={
                        "operation_id": op1_id,
                        "status": "applied",
                        "entity_version": 1,
                        "conflict": None,
                        "error": None,
                    },
                )
            )
            await other_db.commit()
        return cache

    with patch.object(sync_router_mod, "prefetch_sync_batch", side_effect=_prefetch_then_inject_concurrent_op):
        push2 = await client.post(
            "/api/v1/sync/push",
            headers=h,
            json={
                "protocol_version": "1.0",
                "operations": [
                    {
                        "operation_id": op1_id,
                        "class_id": cls_id,
                        "entity_type": "attendance_session",
                        "entity_id": sess_id,
                        "operation_type": "update",
                        "base_version": 1,
                        "payload": {"period_label": "并发冲突更新"},
                    },
                    {
                        "operation_id": op2_id,
                        "class_id": cls_id,
                        "entity_type": "attendance_session",
                        "entity_id": sess_id,
                        "operation_type": "update",
                        "base_version": 1,
                        "payload": {"period_label": "回滚后正常更新"},
                    },
                    {
                        "operation_id": op3_id,
                        "class_id": cls_id,
                        "entity_type": "attendance_record",
                        "entity_id": rec1_id,  # collides with stu1's AttendanceRecord PK!
                        "operation_type": "create",
                        "base_version": 0,
                        "payload": {"session_id": sess_id, "student_id": stu2, "status": "late"},
                    },
                    {
                        "operation_id": op4_id,
                        "class_id": cls_id,
                        "entity_type": "attendance_record",
                        "entity_id": rec1_id,
                        "operation_type": "update",
                        "base_version": 1,
                        "payload": {"session_id": sess_id, "student_id": stu1, "status": "late"},
                    },
                ],
            },
        )
    assert push2.status_code == 200, push2.text
    res = push2.json()["data"]["results"]
    assert res[0]["status"] == "duplicate"
    assert res[1]["status"] == "applied"
    assert res[1]["entity_version"] == 2
    assert res[2]["status"] == "rejected"
    assert res[2]["error"]["code"] == "INTEGRITY_ERROR"
    assert res[3]["status"] == "applied"
    assert res[3]["entity_version"] == 2

    # Verify DB state persisted cleanly
    async with get_session_factory()() as db:
        s_row = await db.get(AttendanceSession, uuid.UUID(sess_id))
        r_row = await db.get(AttendanceRecord, uuid.UUID(rec1_id))
        assert s_row is not None and s_row.period_label == "回滚后正常更新" and s_row.version == 2
        assert r_row is not None and r_row.status == "late" and r_row.version == 2


# ---------------------------------------------------------------------------
# P1-1: Repeated asyncio.run() must never hit Event loop is closed via id(loop) ABA
# ---------------------------------------------------------------------------
def test_p1_1_http_pool_and_semaphore_safe_across_repeated_asyncio_run():
    seen_clients: list[httpx.AsyncClient] = []
    seen_semaphores: list[asyncio.Semaphore] = []
    seen_loop_ids: list[int] = []

    async def _one_run(close_client: bool) -> tuple[httpx.AsyncClient, asyncio.Semaphore, int]:
        loop = asyncio.get_running_loop()
        c1 = get_shared_http_client()
        c2 = get_shared_http_client()
        assert c1 is c2
        assert not c1.is_closed

        # Verify semaphore is bound to this live loop and acquires cleanly
        sem = get_inprocess_grading_semaphore()
        assert sem is get_inprocess_grading_semaphore()
        async with sem:
            await asyncio.sleep(0)

        if close_client:
            await close_shared_http_client()
            assert c1.is_closed
        return c1, sem, id(loop)

    # Run 20 consecutive asyncio.run() cycles — intentionally leave half unclosed so
    # old id(loop)-keyed cache would suffer ABA reuse and bind to a closed event loop.
    for idx in range(20):
        c_obj, sem_obj, lid = asyncio.run(_one_run(close_client=(idx % 2 == 0)))
        # Even if id(loop) was reused by CPython allocator, each loop MUST get a distinct client & semaphore!
        if seen_clients:
            assert c_obj is not seen_clients[-1]
            assert sem_obj is not seen_semaphores[-1]
        seen_clients.append(c_obj)
        seen_semaphores.append(sem_obj)
        seen_loop_ids.append(lid)
        gc.collect()

    assert len(seen_clients) == 20
    assert len(seen_semaphores) == 20


# ---------------------------------------------------------------------------
# P2-4: Dashboard summary verifies ClassMember access BEFORE hitting 5s cache
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_p2_4_dashboard_summary_checks_permission_before_cache(client: AsyncClient):
    owner = await _reg(client, "p24_owner", "p24o@example.com")
    teacher = await _reg(client, "p24_teacher", "p24t@example.com")
    ho = _headers(owner)
    cls_id = (await client.post("/api/v1/classes", headers=ho, json={"name": "三年级1班"})).json()["data"]["id"]

    # Invite teacher to workspace + class
    inv = await client.post(
        f"/api/v1/workspaces/{owner['workspace_id']}/members",
        headers=ho,
        json={"identifier": "p24_teacher", "role": "teacher"},
    )
    assert inv.status_code == 200, inv.text
    cm = await client.post(
        f"/api/v1/classes/{cls_id}/members",
        headers=ho,
        json={"user_id": teacher["user_id"], "role": "subject_teacher"},
    )
    assert cm.status_code == 200, cm.text

    ht = {
        "Authorization": f"Bearer {teacher['access_token']}",
        "X-Workspace-Id": owner["workspace_id"],
    }

    old_env = os.environ.get("APP_ENV")
    try:
        os.environ["APP_ENV"] = "production"
        get_settings.cache_clear()
        clear_dashboard_summary_cache()

        # First call populates 5s cache
        r1 = await client.get(f"/api/v1/dashboard/summary?class_id={cls_id}", headers=ht)
        assert r1.status_code == 200, r1.text

        # Immediately revoke ClassMember in DB (within 5s TTL window)
        async with get_session_factory()() as db:
            await db.execute(
                delete(ClassMember).where(
                    ClassMember.class_id == uuid.UUID(cls_id),
                    ClassMember.user_id == uuid.UUID(teacher["user_id"]),
                )
            )
            await db.commit()

        # Immediate second call MUST be denied with 403 (must NOT serve stale 5s cache!)
        r2 = await client.get(f"/api/v1/dashboard/summary?class_id={cls_id}", headers=ht)
        assert r2.status_code == 403
        assert r2.json()["code"] == "PERMISSION_DENIED"
    finally:
        clear_dashboard_summary_cache()
        if old_env is None:
            os.environ.pop("APP_ENV", None)
        else:
            os.environ["APP_ENV"] = old_env
        get_settings.cache_clear()
