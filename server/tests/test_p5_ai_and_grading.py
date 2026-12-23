import pytest
from httpx import AsyncClient

from app.ai.guardrails import redact_minor_pii


@pytest.mark.asyncio
async def test_p5_ai_provider_masking_heic_guard_idempotent_grading_and_adopt(client: AsyncClient):
    # Minor PII redaction guardrail check
    redacted = redact_minor_pii("家长电话 13812345678，身份证 11010120150101123X")
    assert "13812345678" not in redacted
    assert "11010120150101123X" not in redacted
    assert "[PHONE_REDACTED]" in redacted
    assert "[ID_REDACTED]" in redacted

    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "p5_ai_teacher",
            "email": "p5@school.edu.cn",
            "password": "Password123",
            "display_name": "周老师",
        },
    )
    data = reg.json()["data"]
    headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Workspace-Id": data["workspaces"][0]["id"],
    }
    cls_id = (await client.post("/api/v1/classes", json={"name": "五年级3班"}, headers=headers)).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "吴小雨", "student_no": "05"}, headers=headers)
    ).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            json={"title": "期中数学卷", "subject": "数学", "exam_date": "2026-12-15"},
            headers=headers,
        )
    ).json()["data"]["id"]

    # 1. Create AI Provider -> API key must be masked in list response
    prov = await client.post(
        "/api/v1/ai/providers",
        json={
            "name": "本地 Ollama Qwen-VL",
            "provider_type": "ollama",
            "base_url": "http://127.0.0.1:11434/v1",
            "api_key": "sk-secret-1234567890",
            "model_name": "qwen2.5vl",
            "is_default": True,
        },
        headers=headers,
    )
    assert prov.status_code == 200
    provider_id = prov.json()["data"]["id"]

    plist = (await client.get("/api/v1/ai/providers", headers=headers)).json()["data"]["items"]
    assert plist[0]["api_key_masked"] == "sk-s****7890"
    assert "123456" not in plist[0]["api_key_masked"]

    # 2. HEIC image must be rejected upfront
    heic_resp = await client.post(
        "/api/v1/ai/tasks",
        json={
            "task_type": "exam_grading",
            "class_id": cls_id,
            "source_type": "exam",
            "source_id": exam_id,
            "student_id": stu_id,
            "provider_id": provider_id,
            "image_filenames": ["IMG_001.HEIC"],
        },
        headers=headers,
    )
    assert heic_resp.status_code == 400
    assert heic_resp.json()["code"] == "FILE_TYPE_NOT_ALLOWED"

    # 3. Idempotent task creation with valid JPG
    t1 = await client.post(
        "/api/v1/ai/tasks",
        json={
            "task_type": "exam_grading",
            "class_id": cls_id,
            "source_type": "exam",
            "source_id": exam_id,
            "student_id": stu_id,
            "provider_id": provider_id,
            "idempotency_key": f"grade-{exam_id}-{stu_id}",
            "image_filenames": ["page1.jpg"],
        },
        headers=headers,
    )
    assert t1.status_code == 200
    task_id = t1.json()["data"]["id"]
    assert t1.json()["data"]["reused"] is False

    t1_dup = await client.post(
        "/api/v1/ai/tasks",
        json={
            "task_type": "exam_grading",
            "class_id": cls_id,
            "source_type": "exam",
            "source_id": exam_id,
            "student_id": stu_id,
            "provider_id": provider_id,
            "idempotency_key": f"grade-{exam_id}-{stu_id}",
            "image_filenames": ["page1.jpg"],
        },
        headers=headers,
    )
    assert t1_dup.json()["data"]["id"] == task_id
    assert t1_dup.json()["data"]["reused"] is True

    # 4. Ingest malformed JSON (trailing comma + markdown fence) -> salvaged + low_confidence_count=1
    raw_llm_output = """```json
    {
      "full_score": 100,
      "total_score": 82,
      "overall_comment": "基础题掌握较好",
      "questions": [
        {"no": "1", "score": 50, "full_score": 50, "result": "correct", "confidence": 95, "comment": "全对"},
        {"no": "2", "score": 32, "full_score": 50, "result": "partial", "confidence": 45, "comment": "字迹略模糊"},
      ]
    }
    ```"""
    ing = await client.post(
        f"/api/v1/ai/tasks/{task_id}/ingest-result",
        json={"raw_model_text": raw_llm_output},
        headers=headers,
    )
    assert ing.status_code == 200
    assert ing.json()["data"]["status"] == "review_required"
    assert ing.json()["data"]["partial_salvaged"] is True
    assert ing.json()["data"]["low_confidence_count"] == 1

    # 5. Teacher reviews and adjusts score to 86 before adopting
    rev = await client.put(
        f"/api/v1/ai/tasks/{task_id}/review",
        json={"total_score": 86, "overall_comment": "人工复核第2题加4分"},
        headers=headers,
    )
    assert rev.status_code == 200

    # 6. Adopt -> writes official exam_scores; second adopt returns 409
    adopt = await client.post(f"/api/v1/ai/tasks/{task_id}/adopt", headers=headers)
    assert adopt.status_code == 200
    assert adopt.json()["data"]["adopted_score"] == 86.0

    adopt_again = await client.post(f"/api/v1/ai/tasks/{task_id}/adopt", headers=headers)
    assert adopt_again.status_code == 409
    assert adopt_again.json()["code"] == "AI_TASK_ALREADY_ADOPTED"

    # Official exam summary reflects 86.0
    summary = (await client.get(f"/api/v1/exams/{exam_id}/summary", headers=headers)).json()["data"]
    assert summary["stats"]["average"] == 86.0
