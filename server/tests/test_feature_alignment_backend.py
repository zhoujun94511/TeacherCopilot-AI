"""Comprehensive backend tests for B1–B7 feature alignment and completeness."""

from __future__ import annotations

import base64
import io
import json
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select, update

from app.ai.skills_registry import reload_skills_registry, resolve_skill_system_prompt
from app.core.database import get_session_factory
from app.models.ai import AITask
from app.models.auth import RefreshToken
from app.models.base import utcnow
from app.models.files_notifications import Notification
from app.modules.ai.context_builder import build_class_context_block
from app.storage.object_store import LocalPrivateObjectStore
from app.workers.ai_tasks import execute_ai_task
from app.workers.celery_app import celery_app
from app.workers.maintenance_tasks import run_maintenance_sweep


async def _register(client: AsyncClient, username: str, email: str, display_name: str = "测试老师") -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": "Password123!",
            "display_name": display_name,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()["data"]


def _headers(sess: dict, ws_id: str | None = None) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {sess['access_token']}",
        "X-Workspace-Id": ws_id or sess["workspaces"][0]["id"],
    }


@pytest.mark.asyncio
async def test_b1_provider_real_http_connectivity_probe(client: AsyncClient):
    sess = await _register(client, "b1_teacher", "b1@example.com")
    h = _headers(sess)
    prov = (
        await client.post(
            "/api/v1/ai/providers",
            headers=h,
            json={
                "name": "OpenAI Probe",
                "provider_type": "openai",
                "api_key": "sk-test-probe-123456",
                "model_name": "gpt-4o-mini",
            },
        )
    ).json()["data"]

    def _make_client(side_effect=None, response=None):
        mc = AsyncMock()
        mc.__aenter__.return_value = mc
        if side_effect is not None:
            mc.post.side_effect = side_effect
        else:
            mc.post.return_value = response
        return mc

    # 1. 200 OK JSON -> ready=True
    with patch(
        "app.modules.ai.providers_router.httpx.AsyncClient",
        return_value=_make_client(response=httpx.Response(200, json={"choices": [{"message": {"content": "pong"}}]})),
    ):
        r_ok = (await client.post(f"/api/v1/ai/providers/{prov['id']}/test", headers=h)).json()["data"]
        assert r_ok["ready"] is True
        assert r_ok["status_code"] == 200
        assert r_ok["provider_name"] == "OpenAI Probe"
        assert r_ok["model"] == "gpt-4o-mini"
        assert isinstance(r_ok["latency_ms"], int) and r_ok["latency_ms"] >= 0

    # 2. 401 Auth Error -> ready=False
    with patch(
        "app.modules.ai.providers_router.httpx.AsyncClient",
        return_value=_make_client(response=httpx.Response(401, json={"error": "invalid_api_key"})),
    ):
        r_401 = (await client.post(f"/api/v1/ai/providers/{prov['id']}/test", headers=h)).json()["data"]
        assert r_401["ready"] is False
        assert r_401["status_code"] == 401
        assert "401" in r_401["message"]

    # 3. 404 Model not found -> ready=False
    with patch(
        "app.modules.ai.providers_router.httpx.AsyncClient",
        return_value=_make_client(response=httpx.Response(404, json={"error": "model_not_found"})),
    ):
        r_404 = (await client.post(f"/api/v1/ai/providers/{prov['id']}/test", headers=h)).json()["data"]
        assert r_404["ready"] is False
        assert r_404["status_code"] == 404
        assert "gpt-4o-mini" in r_404["message"]

    # 4. Timeout -> ready=False, status_code=None
    with patch(
        "app.modules.ai.providers_router.httpx.AsyncClient",
        return_value=_make_client(side_effect=httpx.ReadTimeout("timed out")),
    ):
        r_to = (await client.post(f"/api/v1/ai/providers/{prov['id']}/test", headers=h)).json()["data"]
        assert r_to["ready"] is False
        assert r_to["status_code"] is None
        assert "超时" in r_to["message"]

    # 5. Network error -> ready=False, status_code=None
    with patch(
        "app.modules.ai.providers_router.httpx.AsyncClient",
        return_value=_make_client(side_effect=httpx.ConnectError("connection refused")),
    ):
        r_net = (await client.post(f"/api/v1/ai/providers/{prov['id']}/test", headers=h)).json()["data"]
        assert r_net["ready"] is False
        assert r_net["status_code"] is None
        assert "无法连接" in r_net["message"]


@pytest.mark.asyncio
async def test_b2_dynamic_skills_registry_and_endpoint(client: AsyncClient):
    reload_skills_registry()
    sess = await _register(client, "b2_teacher", "b2@example.com")
    h = _headers(sess)

    resp = await client.get("/api/v1/ai/skills", headers=h)
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    assert len(items) == 16
    by_id = {it["id"]: it for it in items}
    assert "parent-message" in by_id
    assert by_id["parent-message"]["has_schema"] is True
    assert all(it["has_schema"] is True for it in items)
    assert by_id["lesson-planning"]["category"] == "teaching"
    assert by_id["student-profile"]["category"] == "analysis"

    prompt_pm = resolve_skill_system_prompt("parent-message")
    assert "teacher_confirmed=true" in prompt_pm
    prompt_sp = resolve_skill_system_prompt("student-profile")
    assert "学生个体画像" in prompt_sp


@pytest.mark.asyncio
async def test_b3_celery_revoke_homework_answer_ref_and_non_grading_worker(client: AsyncClient):
    sess = await _register(client, "b3_teacher", "b3@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "七年级1班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "林同学", "student_no": "701"})
    ).json()["data"]["id"]
    prov = (
        await client.post(
            "/api/v1/ai/providers",
            headers=h,
            json={"name": "WorkerMock", "provider_type": "openai", "api_key": "sk-mock-1234", "model_name": "gpt-4o"},
        )
    ).json()["data"]

    # 1. Celery dispatch persists celery_task_id & cancel invokes celery_app.control.revoke
    fake_delay = MagicMock(return_value=SimpleNamespace(id="celery-job-xyz-999"))
    fake_revoke = MagicMock()
    with (
        patch("app.modules.ai.grading_helpers.get_settings") as mock_settings,
        patch("app.workers.ai_tasks.run_grading_task.delay", fake_delay),
        patch("app.workers.celery_app.celery_app.control.revoke", fake_revoke),
    ):
        mock_settings.return_value = SimpleNamespace(celery_dispatch_enabled=True, app_env="test")
        t_create = (
            await client.post(
                "/api/v1/ai/tasks",
                headers=h,
                json={"task_type": "lesson_plan", "class_id": cls_id, "provider_id": prov["id"]},
            )
        ).json()["data"]
        tid = uuid.UUID(t_create["id"])
        async with get_session_factory()() as db:
            row = (await db.execute(select(AITask).where(AITask.id == tid))).scalar_one()
            assert row.celery_task_id == "celery-job-xyz-999"

        c_res = await client.post(f"/api/v1/ai/tasks/{t_create['id']}/cancel", headers=h)
        assert c_res.status_code == 200
        assert c_res.json()["data"]["celery_revoked"] is True
        fake_revoke.assert_called_once_with("celery-job-xyz-999", terminate=False)

    # 2. Homework grading reads Homework.answer_ref as answer_key fallback
    hw = (
        await client.post(
            f"/api/v1/classes/{cls_id}/homeworks",
            headers=h,
            json={
                "title": "一元一次方程练习",
                "subject": "数学",
                "content": "1. 解方程 2x + 4 = 10",
                "answer_ref": {"answer_key": "第1题：x = 3"},
            },
        )
    ).json()["data"]
    hw_task = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=h,
            json={
                "task_type": "homework_grading",
                "class_id": cls_id,
                "source_type": "homework",
                "source_id": hw["id"],
                "student_id": stu_id,
                "provider_id": prov["id"],
                "input_payload": {"student_text": "1. x = 3"},
            },
        )
    ).json()["data"]

    captured_messages: list = []

    async def _fake_hw_llm(_self, _cfg, messages):
        captured_messages.extend(messages)
        return json.dumps(
            {
                "total_score": 10,
                "full_score": 10,
                "overall_comment": "解答正确",
                "questions": [
                    {
                        "no": "1",
                        "question": "解方程 2x + 4 = 10",
                        "student_answer": "x = 3",
                        "standard_answer": "x = 3",
                        "score": 10,
                        "full_score": 10,
                        "result": "correct",
                        "confidence": 96,
                        "comment": "完全正确",
                    }
                ],
            },
            ensure_ascii=False,
        )

    with patch("app.ai.providers.base.BaseLLMProvider.chat_completion", _fake_hw_llm):
        out = await execute_ai_task(hw_task["id"])
        assert out["status"] == "review_required"
    assert any("x = 3" in str(m.get("content", "")) for m in captured_messages)

    # 3. Non-grading task (lesson_plan) generates markdown without OCR/grading JSON and marks completed
    lp_task = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=h,
            json={
                "task_type": "lesson_plan",
                "class_id": cls_id,
                "provider_id": prov["id"],
                "input_payload": {"subject": "语文", "prompt": "设计《背影》一课时教学设计"},
            },
        )
    ).json()["data"]

    async def _fake_text_llm(_self, _cfg, _messages):
        return "# 《背影》教学设计\n\n## 教学目标\n体会父爱细节描写。"

    with patch("app.ai.providers.base.BaseLLMProvider.chat_completion", _fake_text_llm):
        lp_out = await execute_ai_task(lp_task["id"])
        assert lp_out["status"] == "completed"

    detail = (await client.get(f"/api/v1/ai/tasks/{lp_task['id']}", headers=h)).json()["data"]
    assert detail["status"] == "completed"
    assert "《背影》教学设计" in detail["result"]["raw_ai_output"]["content"]
    assert detail["result"]["raw_ai_output"]["summary"] == detail["result"]["raw_ai_output"]["content"]


@pytest.mark.asyncio
async def test_b4_wrong_questions_export_md_and_csv(client: AsyncClient):
    sess = await _register(client, "b4_teacher", "b4@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "八年级2班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "周明", "student_no": "802"})
    ).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "期中物理", "subject": "物理", "exam_date": "2026-12-18", "full_score": 100},
        )
    ).json()["data"]["id"]
    task_id = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=h,
            json={"task_type": "exam_grading", "class_id": cls_id, "source_type": "exam", "source_id": exam_id, "student_id": stu_id},
        )
    ).json()["data"]["id"]
    await client.post(
        f"/api/v1/ai/tasks/{task_id}/ingest-result",
        headers=h,
        json={
            "raw_model_text": json.dumps(
                {
                    "total_score": 70,
                    "full_score": 100,
                    "overall_comment": "受力分析需加强",
                    "questions": [
                        {
                            "no": "7",
                            "question": "质量为 2kg 的物体在光滑水平面上受 6N 拉力，求加速度。",
                            "score": 0,
                            "full_score": 10,
                            "standard_answer": "3 m/s^2",
                            "confidence": 90,
                            "comment": "公式代错",
                        }
                    ],
                },
                ensure_ascii=False,
            )
        },
    )
    await client.post(f"/api/v1/ai/tasks/{task_id}/adopt", headers=h)

    md_resp = await client.get(f"/api/v1/classes/{cls_id}/wrong-questions/export?format=md", headers=h)
    assert md_resp.status_code == 200
    assert "text/markdown" in md_resp.headers["content-type"]
    assert "质量为 2kg" in md_resp.text
    assert "3 m/s^2" in md_resp.text

    csv_resp = await client.get(f"/api/v1/classes/{cls_id}/wrong-questions/export?format=csv", headers=h)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "质量为 2kg" in csv_resp.text


@pytest.mark.asyncio
async def test_b5_notifications_leave_ai_failure_sync_conflict_and_filters(client: AsyncClient):
    owner = await _register(client, "b5_owner", "b5_owner@example.com", "王校长")
    teacher = await _register(client, "b5_teacher", "b5_teacher@example.com", "李老师")
    ws_id = owner["workspaces"][0]["id"]
    h_owner = _headers(owner, ws_id)
    h_teacher = _headers(teacher, ws_id)

    # Add teacher to workspace and class
    add_m = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=h_owner,
        json={"identifier": "b5_teacher", "role": "teacher"},
    )
    assert add_m.status_code == 200
    cls_id = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "五年级1班"})).json()["data"]["id"]
    await client.post(
        f"/api/v1/classes/{cls_id}/members",
        headers=h_owner,
        json={"user_id": teacher["user"]["id"], "role": "subject_teacher"},
    )
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h_owner, json={"name": "赵小宇", "student_no": "501"})
    ).json()["data"]["id"]

    # 1. Teacher creates leave -> owner notified
    lv = (
        await client.post(
            f"/api/v1/classes/{cls_id}/leaves",
            headers=h_teacher,
            json={
                "student_id": stu_id,
                "leave_type": "sick",
                "start_at": "2026-12-24T08:00:00Z",
                "end_at": "2026-12-24T17:00:00Z",
                "reason": "发烧就医",
            },
        )
    ).json()["data"]
    owner_notifs = (await client.get("/api/v1/notifications?unread_only=true&limit=10&offset=0", headers=h_owner)).json()["data"]
    assert owner_notifs["unread_count"] >= 1
    assert any(n["category"] == "leave" and "赵小宇" in n["title"] for n in owner_notifs["items"])

    # 2. Owner approves leave -> teacher notified
    app_res = await client.post(f"/api/v1/leaves/{lv['id']}/approve", headers=h_owner)
    assert app_res.status_code == 200
    t_notifs = (await client.get("/api/v1/notifications?unread_only=true", headers=h_teacher)).json()["data"]
    assert t_notifs["unread_count"] >= 1
    assert any(n["category"] == "leave" and "批准" in n["title"] for n in t_notifs["items"])

    # 3. AI task failure notifies task creator (no provider configured -> immediate failure)
    fail_task = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=h_owner,
            json={"task_type": "exam_grading", "class_id": cls_id},
        )
    ).json()["data"]
    res_fail = await execute_ai_task(fail_task["id"])
    assert res_fail["status"] == "failed"

    # 4. Sync conflict emits sync notification
    sess_id = str(uuid.uuid4())
    p1 = await client.post(
        "/api/v1/sync/push",
        headers=h_owner,
        json={
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "entity_type": "attendance_session",
                    "entity_id": sess_id,
                    "class_id": cls_id,
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {"session_date": "2026-12-24", "period_label": "早读"},
                }
            ]
        },
    )
    assert p1.status_code == 200
    # Push stale base_version=99 -> VERSION_CONFLICT
    p2 = await client.post(
        "/api/v1/sync/push",
        headers=h_owner,
        json={
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "entity_type": "attendance_session",
                    "entity_id": sess_id,
                    "class_id": cls_id,
                    "operation_type": "update",
                    "base_version": 99,
                    "payload": {"period_label": "修改"},
                }
            ]
        },
    )
    assert p2.json()["data"]["results"][0]["status"] == "conflict"

    all_owner_notifs = (await client.get("/api/v1/notifications?limit=20&offset=0", headers=h_owner)).json()["data"]
    cats = {n["category"] for n in all_owner_notifs["items"]}
    assert {"leave", "ai_task", "sync"}.issubset(cats)
    assert all_owner_notifs["unread_count"] >= 3


@pytest.mark.asyncio
async def test_b6_core_crud_batch_filters_apply_actions_and_context(client: AsyncClient):
    sess = await _register(client, "b6_teacher", "b6@example.com")
    h = _headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "九年级3班"})).json()["data"]["id"]
    s1 = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "张一", "student_no": "901"})).json()["data"]["id"]
    s2 = (await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "李二", "student_no": "902"})).json()["data"]["id"]

    # 1. PATCH /auth/me
    me_upd = await client.patch("/api/v1/auth/me", headers=h, json={"display_name": "陈主任", "email": "b6_new@example.com"})
    assert me_upd.status_code == 200
    assert me_upd.json()["data"]["user"]["display_name"] == "陈主任"
    assert me_upd.json()["data"]["user"]["email"] == "b6_new@example.com"

    # 2. Exam PATCH / DELETE
    ex1 = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "一模数学", "subject": "数学", "exam_date": "2026-12-01", "full_score": 100},
        )
    ).json()["data"]
    ex2 = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "二模数学", "subject": "数学", "exam_date": "2026-12-15", "full_score": 100},
        )
    ).json()["data"]
    await client.put(f"/api/v1/exams/{ex1['id']}/scores", headers=h, json={"scores": [{"student_id": s1, "score": 80}]})
    await client.put(f"/api/v1/exams/{ex2['id']}/scores", headers=h, json={"scores": [{"student_id": s1, "score": 92}]})
    ex_patch = await client.patch(f"/api/v1/exams/{ex2['id']}", headers=h, json={"title": "二模数学(修订)"})
    assert ex_patch.status_code == 200 and ex_patch.json()["data"]["title"] == "二模数学(修订)"
    ex_del_target = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=h,
            json={"title": "临时测验", "subject": "数学", "exam_date": "2026-12-16"},
        )
    ).json()["data"]
    assert (await client.delete(f"/api/v1/exams/{ex_del_target['id']}", headers=h)).status_code == 200

    # 3. Homework answer_ref return + PATCH + DELETE
    hw = (
        await client.post(
            f"/api/v1/classes/{cls_id}/homeworks",
            headers=h,
            json={"title": "函数作业", "subject": "数学", "answer_ref": {"q1": "A"}},
        )
    ).json()["data"]
    hw_detail = (await client.get(f"/api/v1/homeworks/{hw['id']}", headers=h)).json()["data"]
    assert hw_detail["answer_ref"] == {"q1": "A"}
    hw_patch = await client.patch(
        f"/api/v1/homeworks/{hw['id']}",
        headers=h,
        json={"status": "closed", "answer_ref": {"q1": "B"}},
    )
    assert hw_patch.status_code == 200 and hw_patch.json()["data"]["status"] == "closed"
    hw_del = (
        await client.post(f"/api/v1/classes/{cls_id}/homeworks", headers=h, json={"title": "待删作业", "subject": "数学"})
    ).json()["data"]
    assert (await client.delete(f"/api/v1/homeworks/{hw_del['id']}", headers=h)).status_code == 200

    # 4. PointRule PATCH / DELETE + Batch Points
    rule = (
        await client.post("/api/v1/point-rules", headers=h, json={"name": "积极举手", "default_delta": 2})
    ).json()["data"]
    assert (await client.patch(f"/api/v1/point-rules/{rule['id']}", headers=h, json={"default_delta": 3})).json()["data"]["default_delta"] == 3
    batch_pt = await client.post(
        f"/api/v1/classes/{cls_id}/points/batch",
        headers=h,
        json={"student_ids": [s1, s2], "rule_id": rule["id"], "delta": 3, "reason": "小组展示优秀"},
    )
    assert batch_pt.status_code == 200 and batch_pt.json()["data"]["created"] == 2
    assert (await client.delete(f"/api/v1/point-rules/{rule['id']}", headers=h)).status_code == 200

    # 5. EvaluationDimension PATCH / DELETE + term_label filter + export
    dim = (
        await client.post("/api/v1/evaluation-dimensions", headers=h, json={"name": "德育", "weight": 2})
    ).json()["data"]
    assert (await client.patch(f"/api/v1/evaluation-dimensions/{dim['id']}", headers=h, json={"name": "品德发展"})).json()["data"]["name"] == "品德发展"
    await client.post(
        f"/api/v1/classes/{cls_id}/evaluations",
        headers=h,
        json={"student_id": s1, "term_label": "2026秋", "dimension_scores": {"品德发展": 95}, "status": "published"},
    )
    await client.post(
        f"/api/v1/classes/{cls_id}/evaluations",
        headers=h,
        json={"student_id": s1, "term_label": "2026春", "dimension_scores": {"品德发展": 88}, "status": "published"},
    )
    ev_fall = (await client.get(f"/api/v1/classes/{cls_id}/evaluations?term_label=2026秋", headers=h)).json()["data"]["items"]
    assert len(ev_fall) == 1 and ev_fall[0]["term_label"] == "2026秋"
    ev_csv = await client.get(f"/api/v1/classes/{cls_id}/evaluations/export?format=csv&term_label=2026秋", headers=h)
    assert ev_csv.status_code == 200 and "品德发展" in ev_csv.text
    ev_xlsx = await client.get(f"/api/v1/classes/{cls_id}/evaluations/export?format=xlsx&term_label=2026秋", headers=h)
    assert ev_xlsx.status_code == 200 and ev_xlsx.content[:2] == b"PK"
    assert (await client.delete(f"/api/v1/evaluation-dimensions/{dim['id']}", headers=h)).status_code == 200

    # 6. Recitation / Resource / Communication + Followups PATCH/DELETE
    recit = (await client.post(f"/api/v1/classes/{cls_id}/recitations", headers=h, json={"title": "出师表"})).json()["data"]
    assert (await client.patch(f"/api/v1/recitations/{recit['id']}", headers=h, json={"title": "出师表(前段)"})).status_code == 200
    assert (await client.delete(f"/api/v1/recitations/{recit['id']}", headers=h)).status_code == 200

    res_obj = (await client.post("/api/v1/resources", headers=h, json={"title": "复习提纲", "content": "# 提纲"})).json()["data"]
    assert (await client.patch(f"/api/v1/resources/{res_obj['id']}", headers=h, json={"title": "复习提纲V2", "tags": ["中考"]})).status_code == 200
    assert (await client.delete(f"/api/v1/resources/{res_obj['id']}", headers=h)).status_code == 200

    comm = (
        await client.post(
            f"/api/v1/classes/{cls_id}/communications",
            headers=h,
            json={"student_id": s1, "summary": "沟通作业习惯", "followup_note": "周五复查"},
        )
    ).json()["data"]
    comm_list = (await client.get(f"/api/v1/classes/{cls_id}/communications", headers=h)).json()["data"]["items"]
    assert len(comm_list) == 1 and len(comm_list[0]["followups"]) == 1
    fu_id = comm_list[0]["followups"][0]["id"]
    fu_patch = await client.patch(f"/api/v1/communications/followups/{fu_id}", headers=h, json={"status": "done"})
    assert fu_patch.status_code == 200 and fu_patch.json()["data"]["status"] == "done"
    assert (await client.patch(f"/api/v1/communications/{comm['id']}", headers=h, json={"result": "家长配合良好"})).status_code == 200
    assert (await client.delete(f"/api/v1/communications/{comm['id']}", headers=h)).status_code == 200

    # 7. AIConversation PATCH / DELETE & apply-action extensions & GET /ai/tasks filters
    conv = (await client.post("/api/v1/ai/conversations", headers=h, json={"title": "教研讨论", "class_id": cls_id})).json()["data"]
    assert (await client.patch(f"/api/v1/ai/conversations/{conv['id']}", headers=h, json={"title": "期中复盘"})).json()["data"]["title"] == "期中复盘"
    act_res = await client.post(
        f"/api/v1/ai/conversations/{conv['id']}/apply-action",
        headers=h,
        json={"action_type": "create_resource", "class_id": cls_id, "title": "AI教案", "content": "# 教案正文"},
    )
    assert act_res.status_code == 200
    act_comm_unconfirmed = await client.post(
        f"/api/v1/ai/conversations/{conv['id']}/apply-action",
        headers=h,
        json={"action_type": "create_communication", "class_id": cls_id, "student_id": s1, "content": "家长您好，孩子进步明显"},
    )
    assert act_comm_unconfirmed.status_code == 400
    assert act_comm_unconfirmed.json()["code"] == "AI_CONFIRMATION_REQUIRED"
    act_comm = await client.post(
        f"/api/v1/ai/conversations/{conv['id']}/apply-action",
        headers=h,
        json={
            "action_type": "create_communication",
            "class_id": cls_id,
            "student_id": s1,
            "content": "家长您好，孩子进步明显",
            "teacher_confirmed": True,
        },
    )
    assert act_comm.status_code == 200
    act_eval = await client.post(
        f"/api/v1/ai/conversations/{conv['id']}/apply-action",
        headers=h,
        json={
            "action_type": "update_evaluation_comment",
            "class_id": cls_id,
            "student_id": s1,
            "term_label": "2026秋",
            "content": "本学期表现优异，继续保持！",
        },
    )
    assert act_eval.status_code == 200
    assert (await client.delete(f"/api/v1/ai/conversations/{conv['id']}", headers=h)).status_code == 200

    # Create 2 tasks and test GET /ai/tasks filters
    t_a = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=h,
            json={"task_type": "exam_grading", "class_id": cls_id, "source_type": "exam", "source_id": ex2["id"], "student_id": s1},
        )
    ).json()["data"]
    await client.post("/api/v1/ai/tasks", headers=h, json={"task_type": "lesson_plan", "class_id": cls_id})
    filtered = (
        await client.get(
            f"/api/v1/ai/tasks?class_id={cls_id}&exam_id={ex2['id']}&status=queued&task_type=exam_grading&limit=10&offset=0",
            headers=h,
        )
    ).json()["data"]["items"]
    assert len(filtered) == 1 and filtered[0]["id"] == t_a["id"]

    # Context builder enrichment: unsubmitted homework stats + 3-exam trend + wrong-question hotspots
    await client.post(
        f"/api/v1/ai/tasks/{t_a['id']}/ingest-result",
        headers=h,
        json={
            "raw_model_text": json.dumps(
                {
                    "total_score": 85,
                    "full_score": 100,
                    "overall_comment": "不错",
                    "questions": [{"no": "9", "score": 2, "full_score": 10, "confidence": 85, "comment": "漏讨论正负号"}],
                },
                ensure_ascii=False,
            )
        },
    )
    await client.post(f"/api/v1/ai/tasks/{t_a['id']}/adopt", headers=h)

    from app.models.workspace import Workspace, WorkspaceMember

    async with get_session_factory()() as db:
        ws_obj = (await db.execute(select(Workspace).where(Workspace.id == uuid.UUID(sess["workspaces"][0]["id"])))).scalar_one()
        mem_obj = (
            await db.execute(
                select(WorkspaceMember).where(
                    WorkspaceMember.workspace_id == ws_obj.id,
                    WorkspaceMember.user_id == uuid.UUID(sess["user"]["id"]),
                )
            )
        ).scalar_one()
        fake_ctx = SimpleNamespace(workspace=ws_obj, membership=mem_obj, user=SimpleNamespace(id=mem_obj.user_id))
        ctx_text = await build_class_context_block(db, fake_ctx, uuid.UUID(cls_id), uuid.UUID(s1))  # type: ignore[arg-type]
        assert "近期考试趋势" in ctx_text
        assert "未交" in ctx_text
        assert "高频错题热点" in ctx_text and "第9题" in ctx_text


@pytest.mark.asyncio
async def test_b7_svg_viewer_file_lifecycle_ocr_dual_pass_docker_and_maintenance(client: AsyncClient, tmp_path: Path):
    # 1. SVG report card allows read-only viewer (require_write=False)
    owner = await _register(client, "b7_owner", "b7_owner@example.com")
    viewer = await _register(client, "b7_viewer", "b7_viewer@example.com")
    ws_id = owner["workspaces"][0]["id"]
    h_owner = _headers(owner, ws_id)
    h_viewer = _headers(viewer, ws_id)

    add_v = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=h_owner,
        json={"identifier": "b7_viewer", "role": "viewer"},
    )
    assert add_v.status_code == 200
    cls_id = (await client.post("/api/v1/classes", headers=h_owner, json={"name": "四年级2班"})).json()["data"]["id"]
    await client.post(
        f"/api/v1/classes/{cls_id}/members",
        headers=h_owner,
        json={"user_id": viewer["user"]["id"], "role": "subject_teacher"},
    )
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h_owner, json={"name": "孙小航", "student_no": "402"})
    ).json()["data"]["id"]

    svg_res = await client.get(f"/api/v1/students/{stu_id}/report-card/svg", headers=h_viewer)
    assert svg_res.status_code == 200
    assert "image/svg+xml" in svg_res.headers["content-type"]

    # 2. LocalPrivateObjectStore.delete (1-arg and 2-arg) + GET /files + DELETE /files/{id}
    local_store = LocalPrivateObjectStore(root=tmp_path)
    local_store.put_bytes("bkt", "a/test.txt", b"hello", "text/plain")
    assert local_store.get_bytes("bkt", "a/test.txt") == b"hello"
    local_store.delete("bkt", "a/test.txt")
    assert local_store.get_bytes("bkt", "a/test.txt") is None

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color=(120, 180, 200)).save(buf, format="PNG")
    up = await client.post(
        "/api/v1/files/upload",
        headers=h_owner,
        files={"file": ("sample.png", buf.getvalue(), "image/png")},
    )
    assert up.status_code == 200
    fid = up.json()["data"]["id"]
    flist = (await client.get("/api/v1/files", headers=h_owner)).json()["data"]["items"]
    assert any(f["id"] == fid for f in flist)
    fdel = await client.delete(f"/api/v1/files/{fid}", headers=h_owner)
    assert fdel.status_code == 200 and fdel.json()["data"]["deleted"] is True
    assert (await client.get(f"/api/v1/files/{fid}/meta", headers=h_owner)).status_code == 404

    # 3. services/ocr/app.py respects dual_pass flag
    import importlib.util

    ocr_app_path = Path(__file__).resolve().parents[2] / "services" / "ocr" / "app.py"
    spec = importlib.util.spec_from_file_location("ocr_service_app_test", ocr_app_path)
    assert spec is not None and spec.loader is not None
    ocr_mod = importlib.util.module_from_spec(spec)
    # Test via AST/source or direct import if cv2/rapidocr installed
    try:
        spec.loader.exec_module(ocr_mod)
        b64_img = base64.b64encode(buf.getvalue()).decode("ascii")
        call_counter = {"n": 0}

        def _stub_ocr(_img):
            call_counter["n"] += 1
            return [{"text": "1. 测试题", "confidence": 0.95, "bbox": [0, 0, 10, 0, 10, 10, 0, 10], "low_confidence": False}]

        with patch.object(ocr_mod, "_run_rapid_ocr", side_effect=_stub_ocr):
            ocr_mod.recognize(ocr_mod.OCRRequest(image_base64=b64_img, dual_pass=False))
            assert call_counter["n"] == 1
            ocr_mod.recognize(ocr_mod.OCRRequest(image_base64=b64_img, dual_pass=True))
            assert call_counter["n"] == 3
    except ImportError:
        src = ocr_app_path.read_text(encoding="utf-8")
        assert "dual_pass: bool = True" in src and "if req.dual_pass:" in src

    # 4. deploy/docker-compose.yml sets PADDLE_OCR_ENDPOINT on api and worker
    compose_text = (Path(__file__).resolve().parents[2] / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert compose_text.count("PADDLE_OCR_ENDPOINT:") >= 2

    # 5. Celery maintenance sweep recovers stale processing task & prunes expired revoked RefreshToken
    assert "ai-maintenance-sweep" in (celery_app.conf.beat_schedule or {})
    stale_task = (
        await client.post("/api/v1/ai/tasks", headers=h_owner, json={"task_type": "exam_grading", "class_id": cls_id})
    ).json()["data"]
    stale_tid = uuid.UUID(stale_task["id"])
    old_ts = utcnow() - timedelta(seconds=600)
    expired_rt_id = uuid.uuid4()
    async with get_session_factory()() as db:
        await db.execute(
            update(AITask)
            .where(AITask.id == stale_tid)
            .values(status="processing", updated_at=old_ts)
        )
        db.add(
            RefreshToken(
                id=expired_rt_id,
                user_id=uuid.UUID(owner["user"]["id"]),
                device_id=uuid.UUID(owner["device_id"]),
                token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                token_family_id=uuid.uuid4(),
                expires_at=old_ts,
                revoked_at=old_ts,
            )
        )
        await db.commit()

    sweep_res = await run_maintenance_sweep()
    assert sweep_res["recovered_tasks"] >= 1
    assert sweep_res["pruned_tokens"] >= 1

    async with get_session_factory()() as db:
        t_after = (await db.execute(select(AITask).where(AITask.id == stale_tid))).scalar_one()
        assert t_after.status == "failed"
        assert t_after.error_code == "AI_TASK_STALE_TIMEOUT"
        rt_after = (await db.execute(select(RefreshToken).where(RefreshToken.id == expired_rt_id))).scalar_one_or_none()
        assert rt_after is None
        notif = (
            await db.execute(
                select(Notification).where(
                    Notification.user_id == uuid.UUID(owner["user"]["id"]),
                    Notification.category == "ai_task",
                )
            )
        ).scalars().all()
        assert len(notif) >= 1
