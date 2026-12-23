import json
from unittest.mock import AsyncMock, patch

import pytest

from app.core.database import get_session_factory
from app.storage.object_store import LocalPrivateObjectStore
from app.workers.ai_tasks import execute_ai_task


async def _register_and_auth(client, username: str, email: str):
    r = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": "Password123",
            "display_name": username,
        },
    )
    assert r.status_code == 200
    token = r.json()["data"]["access_token"]
    ws_id = r.json()["data"]["workspaces"][0]["id"]
    return {"Authorization": f"Bearer {token}", "X-Workspace-Id": ws_id}


def test_local_object_store_blocks_path_traversal(tmp_path):
    store = LocalPrivateObjectStore(root=tmp_path)
    store.put_bytes("tc-bucket", "ws/abc/test.txt", b"hello-minio", "text/plain")
    assert store.get_bytes("tc-bucket", "ws/abc/test.txt") == b"hello-minio"
    assert store.get_bytes("tc-bucket", "ws/abc/missing.txt") is None
    with pytest.raises(ValueError):
        store.put_bytes("tc-bucket", "../../escape.txt", b"bad", "text/plain")


@pytest.mark.asyncio
async def test_celery_ai_task_execution_retry_and_cancel(client):
    h = await _register_and_auth(client, "b6_ai", "b6_ai@example.com")
    cls = (await client.post("/api/v1/classes", headers=h, json={"name": "六年级1班"})).json()["data"]

    # Configure a provider
    prov = (
        await client.post(
            "/api/v1/ai/providers",
            headers=h,
            json={
                "name": "Qwen Test",
                "provider_type": "qwen",
                "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                "api_key": "sk-test-qwen-key",
                "model_name": "qwen-vl-max",
                "is_default": True,
            },
        )
    ).json()["data"]

    task = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=h,
            json={
                "task_type": "exam_grading",
                "class_id": cls["id"],
                "provider_id": prov["id"],
                "input_payload": {"note": "学生 13800138000 试卷"},
            },
        )
    ).json()["data"]

    mock_json = json.dumps(
        {
            "total_score": 88,
            "full_score": 100,
            "overall_comment": "整体基础扎实",
            "questions": [
                {"q_no": "1", "score": 88, "full_score": 100, "confidence": 92, "comment": "步骤清晰"}
            ],
        }
    )

    with patch("app.ai.providers.base.BaseLLMProvider.chat_completion", new=AsyncMock(return_value=mock_json)):
        res = await execute_ai_task(task["id"], session_factory=get_session_factory())
    assert res["status"] == "review_required"

    detail = (await client.get(f"/api/v1/ai/tasks/{task['id']}", headers=h)).json()["data"]
    assert detail["status"] == "review_required"
    assert detail["result"]["total_score"] == 88.0
    assert len(detail["logs"]) >= 3

    # Verify in-app notification was created for teacher review
    notifs = (await client.get("/api/v1/notifications", headers=h)).json()["data"]["items"]
    assert any("AI 批改任务已完成" in n["title"] for n in notifs)

    # Test cancel & retry lifecycle
    c_res = await client.post(f"/api/v1/ai/tasks/{task['id']}/cancel", headers=h)
    assert c_res.status_code == 200
    assert c_res.json()["data"]["status"] == "cancelled"

    r_res = await client.post(f"/api/v1/ai/tasks/{task['id']}/retry", headers=h)
    assert r_res.status_code == 200
    assert r_res.json()["data"]["status"] == "queued"
    assert r_res.json()["data"]["retry_count"] == 1


@pytest.mark.asyncio
async def test_student_360_profile_and_fail_closed_isolation(client):
    h1 = await _register_and_auth(client, "b6_stu1", "b6_stu1@example.com")
    h2 = await _register_and_auth(client, "b6_stu2", "b6_stu2@example.com")

    cls = (await client.post("/api/v1/classes", headers=h1, json={"name": "五年级2班"})).json()["data"]
    stu = (
        await client.post(
            f"/api/v1/classes/{cls['id']}/students",
            headers=h1,
            json={"name": "陈小宇", "student_no": "50201"},
        )
    ).json()["data"]

    # Add points and an exam score
    await client.post(
        f"/api/v1/classes/{cls['id']}/points",
        headers=h1,
        json={"student_id": stu["id"], "delta": 5, "reason": "课堂积极回答"},
    )
    exam = (
        await client.post(
            f"/api/v1/classes/{cls['id']}/exams",
            headers=h1,
            json={"title": "期中数学", "subject": "数学", "exam_date": "2026-11-10", "full_score": 100},
        )
    ).json()["data"]
    sc_res = await client.put(
        f"/api/v1/exams/{exam['id']}/scores",
        headers=h1,
        json={"scores": [{"student_id": stu["id"], "score": 94.5}]},
    )
    assert sc_res.status_code == 200

    prof = await client.get(f"/api/v1/students/{stu['id']}/profile", headers=h1)
    assert prof.status_code == 200
    data = prof.json()["data"]
    assert data["student"]["name"] == "陈小宇"
    assert data["points_total"] == 5
    assert len(data["score_trends"]) == 1
    assert data["score_trends"][0]["score"] == 94.5

    # Cross-workspace Fail-Closed isolation
    forbidden = await client.get(f"/api/v1/students/{stu['id']}/profile", headers=h2)
    assert forbidden.status_code == 404
