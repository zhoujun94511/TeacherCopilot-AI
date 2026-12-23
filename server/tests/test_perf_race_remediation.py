"""Regression & unit tests for all 13 Backend performance, storm-protection, and race-condition remediations."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select

from app.ai.guardrails import RepetitionCircuitBreaker
from app.ai.math_verifier import verify_answer_equivalence
from app.ai.ocr_adapter import OCRBlock, OCRResult, PaddleOCRAdapter
from app.core.aes_transport import AesSessionKeyStore
from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.exceptions import AppError
from app.core.http_pool import close_shared_http_client, get_shared_http_client
from app.core.rate_limit import (
    MAX_MEMORY_BUCKETS,
    enforce_rate_limit,
    get_memory_bucket_count,
    reset_memory_rate_limiter,
)
from app.core.spreadsheet import build_xlsx_bytes, parse_tabular_upload
from app.models.ai import AITaskResult
from app.models.core_business import AttendanceRecord, AttendanceSession
from app.models.files_notifications import FileAsset, Notification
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
    }


def _headers(sess: dict) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {sess['access_token']}",
        "X-Workspace-Id": sess["workspace_id"],
        "X-Sync-Protocol-Version": "1.0",
    }


def _make_tiny_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (32, 32), color=(240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# BE-P0-01: PostgreSQL engine pool & timeout kwargs
# ---------------------------------------------------------------------------
def test_be_p0_01_pg_engine_pool_and_timeout_config():
    import app.core.database as db_mod

    captured: dict = {}

    def fake_create_async_engine(url: str, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return MagicMock()

    old_db_url = os.environ.get("DATABASE_URL")
    try:
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/tc"
        get_settings.cache_clear()
        db_mod.reset_engine()
        with patch.object(db_mod, "create_async_engine", side_effect=fake_create_async_engine):
            db_mod.get_engine()
        assert captured["kwargs"]["pool_size"] == 20
        assert captured["kwargs"]["max_overflow"] == 30
        assert captured["kwargs"]["pool_timeout"] == 10
        assert captured["kwargs"]["connect_args"]["command_timeout"] == 30
        assert (
            captured["kwargs"]["connect_args"]["server_settings"]["idle_in_transaction_session_timeout"]
            == "15000"
        )
    finally:
        db_mod.reset_engine()
        if old_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = old_db_url
        get_settings.cache_clear()


# ---------------------------------------------------------------------------
# BE-P0-02: Per-key LRU memory rate limiter, pure-IP login limit & passcode lockout
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_be_p0_02_memory_rate_limiter_lru_and_per_key_expiry():
    reset_memory_rate_limiter()
    req = MagicMock()
    req.client = MagicMock(host="10.0.0.5")
    req.headers = {}

    # Seed a hot key with a 15-minute window
    await enforce_rate_limit(req, scope="hot_scope", limit=2, window_seconds=900, subject="victim")
    # Flood with > MAX_MEMORY_BUCKETS distinct short-window subjects while refreshing hot key
    for i in range(MAX_MEMORY_BUCKETS + 50):
        await enforce_rate_limit(req, scope="flood", limit=10, window_seconds=1, subject=f"s{i}")
        if i == MAX_MEMORY_BUCKETS - 10:
            # Touch hot key once more so LRU moves it to the MRU end
            await enforce_rate_limit(req, scope="hot_scope", limit=2, window_seconds=900, subject="victim")

    # Hot key must NOT have been evicted by random subject flood; 3rd call must 429
    with pytest.raises(AppError) as exc_info:
        await enforce_rate_limit(req, scope="hot_scope", limit=2, window_seconds=900, subject="victim")
    assert exc_info.value.status_code == 429
    assert get_memory_bucket_count() <= MAX_MEMORY_BUCKETS + 5
    reset_memory_rate_limiter()


@pytest.mark.asyncio
async def test_be_p0_02_login_pure_ip_limit_and_public_passcode_lockout(client: AsyncClient):
    reset_memory_rate_limiter()
    # 1. Pure IP limit on /auth/login blocks rotating usernames after 120 requests
    for i in range(120):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"username_or_email": f"rot_user_{i}", "password": "wrong"},
        )
        assert resp.status_code == 401
    blocked = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "rot_user_121", "password": "wrong"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "RATE_LIMITED"
    reset_memory_rate_limiter()

    # 2. Public report card passcode failure lockout after 10 wrong passcodes
    sess = await _reg(client, "rl_rc_teacher", "rl_rc@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "七年级1班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "王小明", "student_no": "101"})
    ).json()["data"]["id"]
    share = (
        await client.post(
            f"/api/v1/students/{stu_id}/report-card/share",
            headers=h,
            json={"expires_in_hours": 24, "passcode": "6688"},
        )
    ).json()["data"]
    token = share["token"]

    for _ in range(10):
        bad = await client.get(f"/api/v1/public/report-cards/{token}", params={"passcode": "0000"})
        assert bad.status_code == 403
        assert bad.json()["code"] == "PASSCODE_INVALID"

    # 11th attempt even with correct passcode is locked out with 429
    locked = await client.get(f"/api/v1/public/report-cards/{token}", params={"passcode": "6688"})
    assert locked.status_code == 429
    assert locked.json()["code"] == "RATE_LIMITED"


# ---------------------------------------------------------------------------
# BE-P0-03 & BE-P0-04 & BE-P1-04: Recitation versioning, conflict, auth-before-lock
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_be_p0_04_p1_04_recitation_version_conflict_and_resolution(client: AsyncClient):
    sess = await _reg(client, "rec_ver_teacher", "rec_ver@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "五年级2班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "陈子墨", "student_no": "501"})
    ).json()["data"]["id"]
    task_id = (
        await client.post(f"/api/v1/classes/{cls_id}/recitations", headers=h, json={"title": "《登鹳雀楼》"})
    ).json()["data"]["id"]

    # Online update creates version 1, second update bumps to version 2
    r1 = await client.put(
        f"/api/v1/recitations/{task_id}/record",
        headers=h,
        json={"student_id": stu_id, "status": "needs_retry", "remark": "第一遍卡顿"},
    )
    assert r1.status_code == 200
    assert r1.json()["data"]["entity_version"] == 1
    rec_id = r1.json()["data"]["id"]

    r2 = await client.put(
        f"/api/v1/recitations/{task_id}/record",
        headers=h,
        json={"student_id": stu_id, "status": "passed"},
    )
    assert r2.status_code == 200
    assert r2.json()["data"]["entity_version"] == 2

    # Offline push with stale base_version=1 MUST trigger VERSION_CONFLICT (not silent overwrite)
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
                    "base_version": 1,
                    "payload": {"task_id": task_id, "student_id": stu_id, "status": "needs_retry", "remark": "离线改"},
                }
            ],
        },
    )
    assert push.status_code == 200
    res_item = push.json()["data"]["results"][0]
    assert res_item["status"] == "conflict"
    assert res_item["conflict"]["conflict_type"] == "VERSION_CONFLICT"
    assert res_item["conflict"]["server_version"] == 2

    # Resolve recitation conflict via /sync/resolve-conflict
    conflict_id = res_item["conflict"]["conflict_id"]
    resolved = await client.post(
        "/api/v1/sync/resolve-conflict",
        headers=h,
        json={"conflict_id": conflict_id, "strategy": "apply_client_as_new_revision", "note": "以离线为准"},
    )
    assert resolved.status_code == 200
    assert resolved.json()["data"]["entity_version"] == 3


@pytest.mark.asyncio
async def test_be_p0_04_workspace_lock_not_acquired_before_auth_check(client: AsyncClient):
    owner = await _reg(client, "lock_owner", "lock_owner@example.com")
    other = await _reg(client, "lock_other", "lock_other@example.com")
    h_owner = _headers(owner)
    h_other = _headers(other)

    cls_id = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "锁测试班"})).json()["data"]["id"]
    att_sess = (
        await client.post(
            f"/api/v1/classes/{cls_id}/attendance/sessions",
            headers=h_owner,
            json={"session_date": "2026-12-23", "period_label": "第一节"},
        )
    ).json()["data"]

    with patch("app.modules.attendance.router.acquire_workspace_sync_cursor_lock", new_callable=AsyncMock) as mock_lock:
        # Unauthorized caller in another workspace tries to submit owner's session -> 404 without taking lock
        r = await client.post(f"/api/v1/attendance/sessions/{att_sess['id']}/submit", headers=h_other)
        assert r.status_code == 404
        mock_lock.assert_not_awaited()


# ---------------------------------------------------------------------------
# BE-P1-01: Question crops stored as FileAsset crop_file_id, not inline Base64
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_be_p1_01_worker_uploads_question_crops_as_file_asset_and_review_strips_base64(client: AsyncClient):
    sess = await _reg(client, "crop_teacher", "crop@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "高二1班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "林清", "student_no": "201"})
    ).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "数学测试", "subject": "数学", "exam_date": "2026-12-23"},
        )
    ).json()["data"]["id"]
    await client.post(
        "/api/v1/ai/providers",
        headers=h,
        json={
            "name": "MockProvider",
            "provider_type": "openai_compatible",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-test-12345678",
            "model_name": "gpt-4o-mini",
            "is_default": True,
        },
    )

    jpeg_bytes = _make_tiny_jpeg_bytes()
    up = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("paper.jpg", jpeg_bytes, "image/jpeg")},
    )
    assert up.status_code == 200
    file_id = up.json()["data"]["id"]

    task_id = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=h,
            json={
                "task_type": "exam_grading",
                "class_id": cls_id,
                "source_type": "exam",
                "source_id": exam_id,
                "student_id": stu_id,
                "input_payload": {"file_id": file_id},
            },
        )
    ).json()["data"]["id"]

    crop_b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    mock_ocr = MagicMock(spec=PaddleOCRAdapter)
    mock_ocr.recognize_image_bytes = AsyncMock(
        return_value=OCRResult(
            status="ok",
            full_text="1. 2+3=5",
            blocks=[OCRBlock(text="1. 2+3=5", confidence=0.95)],
            avg_confidence=0.95,
            question_crops=[{"no": "1", "crop_data_url": f"data:image/jpeg;base64,{crop_b64}"}],
        )
    )
    fake_llm_reply = json.dumps(
        {
            "total_score": 10,
            "full_score": 10,
            "overall_comment": "解答正确",
            "questions": [
                {
                    "no": "1",
                    "question": "2+3=?",
                    "student_answer": "5",
                    "standard_answer": "5",
                    "score": 10,
                    "full_score": 10,
                    "result": "correct",
                    "confidence": 95,
                    "comment": "正确",
                }
            ],
        },
        ensure_ascii=False,
    )
    fake_adapter = MagicMock()
    fake_adapter.chat_completion = AsyncMock(return_value=fake_llm_reply)

    with patch("app.workers.ai_tasks.get_provider_adapter", return_value=fake_adapter):
        res_out = await execute_ai_task(task_id, ocr_adapter=mock_ocr)
    assert res_out["status"] == "review_required"

    async with get_session_factory()() as db:
        tr = (await db.execute(select(AITaskResult).where(AITaskResult.task_id == uuid.UUID(task_id)))).scalar_one()
        q0 = tr.raw_ai_output["questions"][0]
        assert "crop_data_url" not in q0
        assert "crop_file_id" in q0
        crop_asset = await db.get(FileAsset, uuid.UUID(q0["crop_file_id"]))
        assert crop_asset is not None
        assert crop_asset.size_bytes == len(jpeg_bytes)

    # Review update must NOT store crop_data_url in DB teacher_edited_output even if echoed
    rev = await client.put(
        f"/api/v1/ai/tasks/{task_id}/review",
        headers=h,
        json={
            "total_score": 10,
            "overall_comment": "复核确认",
            "questions": [{"no": "1", "score": 10, "full_score": 10, "crop_data_url": "data:image/jpeg;base64,HUGE"}],
        },
    )
    assert rev.status_code == 200
    async with get_session_factory()() as db:
        tr = (await db.execute(select(AITaskResult).where(AITaskResult.task_id == uuid.UUID(task_id)))).scalar_one()
        edited_q0 = tr.teacher_edited_output["questions"][0]
        assert "crop_data_url" not in edited_q0
        assert edited_q0["crop_file_id"] == q0["crop_file_id"]


# ---------------------------------------------------------------------------
# BE-P1-02: O(1) RepetitionCircuitBreaker & SymPy expression length guard
# ---------------------------------------------------------------------------
def test_be_p1_02_repetition_breaker_bounded_buffer_and_math_length_guard():
    breaker = RepetitionCircuitBreaker(window_size=24, max_repeats=4)
    for i in range(2000):
        piece, halted = breaker.feed(f"unique-segment-{i:05d}-")
        assert not halted
        assert piece
    assert len(breaker._buffer) <= breaker._max_buffer_len

    # Still catches degenerate loop cleanly (both >= window_size and shorter period)
    halted_now = False
    for _ in range(10):
        _, halted_now = breaker.feed("这是一个重复死循环的句子测试数据。")
        if halted_now:
            break
    assert halted_now is True

    # Oversized math expression (> 200 chars) immediately returns 'unknown'
    huge_expr = "+".join(["x"] * 120)
    assert len(huge_expr) > 200
    assert verify_answer_equivalence(huge_expr, "120*x") == "unknown"


# ---------------------------------------------------------------------------
# BE-P1-03: approve_leave batch backfill & homework_stats SQL GROUP BY
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_be_p1_03_approve_leave_batch_and_homework_stats_sql(client: AsyncClient):
    sess = await _reg(client, "batch_opt_teacher", "batch_opt@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "初三1班"})).json()["data"]["id"]
    s1 = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "甲", "student_no": "1"})).json()["data"]["id"]
    s2 = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "乙", "student_no": "2"})).json()["data"]["id"]

    # Create 2 open sessions on same day
    for lbl in ("早读", "数学"):
        r = await client.post(
            f"/api/v1/classes/{cls_id}/attendance/sessions",
            headers=h,
            json={"session_date": "2026-12-23", "period_label": lbl},
        )
        assert r.status_code == 200

    # Create & approve leave covering both sessions
    lv = (
        await client.post(
            f"/api/v1/classes/{cls_id}/leaves",
            headers=h,
            json={
                "student_id": s1,
                "leave_type": "sick",
                "start_at": "2026-12-23T00:00:00Z",
                "end_at": "2026-12-23T23:59:59Z",
                "reason": "发烧",
            },
        )
    ).json()["data"]
    app_r = await client.post(f"/api/v1/leaves/{lv['id']}/approve", headers=h)
    assert app_r.status_code == 200

    async with get_session_factory()() as db:
        recs = (
            await db.execute(
                select(AttendanceRecord)
                .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
                .where(AttendanceRecord.student_id == uuid.UUID(s1))
            )
        ).scalars().all()
        assert len(recs) == 2
        assert all(r.status == "leave" for r in recs)

    # Homework stats via SQL GROUP BY
    hw_id = (
        await client.post(f"/api/v1/classes/{cls_id}/homeworks", headers=h, json={"title": "练习一", "subject": "数学"})
    ).json()["data"]["id"]
    await client.put(
        f"/api/v1/homeworks/{hw_id}/submissions",
        headers=h,
        json={"submissions": [{"student_id": s1, "status": "submitted"}, {"student_id": s2, "status": "pending"}]},
    )
    st = (await client.get(f"/api/v1/homeworks/{hw_id}/stats", headers=h)).json()["data"]
    assert st == {"total": 2, "completed": 1, "pending": 1, "completion_rate": 50.0}


# ---------------------------------------------------------------------------
# BE-P1-05: Spreadsheet caps, Pydantic max_length, and Alembic upgrade/downgrade
# ---------------------------------------------------------------------------
def test_be_p1_05_spreadsheet_row_and_col_caps():
    # CSV row cap
    csv_over_rows = ("姓名,学号\n" + "\n".join(f"学生{i},{i}" for i in range(12))).encode("utf-8")
    with pytest.raises(AppError) as e_rows:
        parse_tabular_upload(csv_over_rows, "roster.csv", max_rows=10, max_cols=10)
    assert e_rows.value.status_code == 422

    # CSV col cap
    wide_csv = (",".join(f"c{i}" for i in range(15)) + "\n" + ",".join("1" for _ in range(15))).encode("utf-8")
    with pytest.raises(AppError) as e_cols:
        parse_tabular_upload(wide_csv, "wide.csv", max_rows=10, max_cols=10)
    assert e_cols.value.status_code == 422

    # XLSX row cap
    xlsx_bytes = build_xlsx_bytes("Sheet1", ["姓名", "学号"], [[f"学生{i}", str(i)] for i in range(12)])
    with pytest.raises(AppError) as e_xlsx:
        parse_tabular_upload(xlsx_bytes, "roster.xlsx", max_rows=10, max_cols=10)
    assert e_xlsx.value.status_code == 422


def test_be_p1_05_alembic_upgrade_and_downgrade_on_sqlite():
    fd, db_path = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
    server_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    try:
        up = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=server_dir,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert up.returncode == 0, up.stderr + up.stdout

        down = subprocess.run(
            [sys.executable, "-m", "alembic", "downgrade", "20261222_09"],
            cwd=server_dir,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert down.returncode == 0, down.stderr + down.stdout

        re_up = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=server_dir,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert re_up.returncode == 0, re_up.stderr + re_up.stdout
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)


# ---------------------------------------------------------------------------
# BE-P2-01 ~ BE-P2-04: HTTP pool, student_count, AES LRU/TTL, idempotency, cooldown
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_be_p2_01_shared_http_pool_reuses_and_closes():
    c1 = get_shared_http_client()
    c2 = get_shared_http_client()
    assert c1 is c2
    await close_shared_http_client()
    assert c1.is_closed
    c3 = get_shared_http_client()
    assert c3 is not c1
    await close_shared_http_client()


@pytest.mark.asyncio
async def test_be_p2_02_classes_include_student_count(client: AsyncClient):
    sess = await _reg(client, "cls_cnt_teacher", "cls_cnt@example.com")
    h = _headers(sess)
    c1 = (await client.post("/api/v1/classes", headers=h, json={"name": "一班"})).json()["data"]["id"]
    c2 = (await client.post("/api/v1/classes", headers=h, json={"name": "二班"})).json()["data"]["id"]
    await client.post(f"/api/v1/classes/{c1}/students", headers=h, json={"name": "张一"})
    await client.post(f"/api/v1/classes/{c1}/students", headers=h, json={"name": "张二"})

    cls_list = (await client.get("/api/v1/classes", headers=h)).json()["data"]["items"]
    counts = {item["id"]: item["student_count"] for item in cls_list}
    assert counts[c1] == 2
    assert counts[c2] == 0


@pytest.mark.asyncio
async def test_be_p2_03_aes_session_key_store_lru_and_redis_ttl():
    store = AesSessionKeyStore()
    k1 = b"\x01" * 32
    k2 = b"\x02" * 32
    k3 = b"\x03" * 32
    id1, id2, id3 = f"k_{'a' * 20}", f"k_{'b' * 20}", f"k_{'c' * 20}"

    with patch("app.core.aes_transport.MAX_SESSION_KEYS", 2), patch("app.core.aes_transport.get_aes_redis", return_value=None):
        await store._store_key(id1, k1, ttl=600)
        await store._store_key(id2, k2, ttl=600)
        # Access id1 so id2 becomes LRU
        resolved, _ = await store.resolve_key(id1)
        assert resolved == k1
        # Storing id3 should evict id2 (LRU), keeping id1
        await store._store_key(id3, k3, ttl=600)
        assert id1 in store._keys
        assert id2 not in store._keys
        assert id3 in store._keys

    # Redis fallback aligns local cache TTL with remaining Redis TTL
    fake_pipe = MagicMock()
    fake_pipe.get = MagicMock()
    fake_pipe.ttl = MagicMock()
    fake_pipe.execute = AsyncMock(return_value=[base64.b64encode(k2).decode("ascii"), 42])
    fake_redis = MagicMock()
    fake_redis.pipeline = MagicMock(return_value=fake_pipe)
    store.clear()
    with patch("app.core.aes_transport.get_aes_redis", return_value=fake_redis):
        resolved, _ = await store.resolve_key(id2)
        assert resolved == k2
        _, exp = store._keys[id2]
        assert exp - asyncio.get_running_loop().time() <= 1e12  # sanity check
        import time

        assert 35 <= (exp - time.time()) <= 45


@pytest.mark.asyncio
async def test_be_p2_04_batch_grading_idempotency_and_homework_remind_cooldown(client: AsyncClient):
    sess = await _reg(client, "idem_teacher", "idem@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "初二3班"})).json()["data"]["id"]
    await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "周明", "student_no": "301"})
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "英语测验", "subject": "英语", "exam_date": "2026-12-23"},
        )
    ).json()["data"]["id"]
    up = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("301_周明.jpg", _make_tiny_jpeg_bytes(), "image/jpeg")},
    )
    fid = up.json()["data"]["id"]

    # Batch create with idempotency_key -> second call reuses tasks without duplicating
    b1 = await client.post(
        "/api/v1/ai/tasks/batch-create",
        headers=h,
        json={"class_id": cls_id, "exam_id": exam_id, "file_ids": [fid], "idempotency_key": "batch-key-001"},
    )
    assert b1.status_code == 200
    assert b1.json()["data"]["reused"] is False
    task_id_1 = b1.json()["data"]["items"][0]["task_id"]

    b2 = await client.post(
        "/api/v1/ai/tasks/batch-create",
        headers=h,
        json={"class_id": cls_id, "exam_id": exam_id, "file_ids": [fid], "idempotency_key": "batch-key-001"},
    )
    assert b2.status_code == 200
    assert b2.json()["data"]["reused"] is True
    assert b2.json()["data"]["items"][0]["task_id"] == task_id_1

    # Homework remind cooldown within 5 minutes avoids duplicate Notification
    hw_id = (
        await client.post(f"/api/v1/classes/{cls_id}/homeworks", headers=h, json={"title": "听写", "subject": "英语"})
    ).json()["data"]["id"]
    r1 = await client.post(f"/api/v1/homeworks/{hw_id}/remind", headers=h)
    assert r1.status_code == 200
    assert r1.json()["data"]["cooldown_reused"] is False

    r2 = await client.post(f"/api/v1/homeworks/{hw_id}/remind", headers=h)
    assert r2.status_code == 200
    assert r2.json()["data"]["cooldown_reused"] is True

    async with get_session_factory()() as db:
        notifs = (
            await db.execute(select(Notification).where(Notification.category == "homework"))
        ).scalars().all()
        assert len(notifs) == 1
