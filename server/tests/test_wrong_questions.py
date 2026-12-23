import json

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_wrong_questions_aggregation_and_practice_generation(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "wq_teacher",
            "email": "wq_teacher@example.com",
            "password": "Password123",
            "display_name": "错题老师",
        },
    )
    assert reg.status_code == 200
    d = reg.json()["data"]
    headers = {"Authorization": f"Bearer {d['access_token']}", "X-Workspace-Id": d["workspaces"][0]["id"]}

    cls_id = (
        await client.post("/api/v1/classes", headers=headers, json={"name": "六年级1班", "grade_level": "六年级"})
    ).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=headers, json={"name": "陈小安", "student_no": "601"})
    ).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=headers,
            json={"title": "月考数学", "subject": "数学", "exam_date": "2026-12-20", "full_score": 100},
        )
    ).json()["data"]["id"]

    task_id = (
        await client.post(
            "/api/v1/ai/tasks",
            headers=headers,
            json={"task_type": "exam_grading", "class_id": cls_id, "source_type": "exam", "source_id": exam_id, "student_id": stu_id},
        )
    ).json()["data"]["id"]

    raw_json = json.dumps(
        {
            "total_score": 82,
            "full_score": 100,
            "overall_comment": "应用题审题粗心",
            "questions": [
                {"no": "1", "question": "计算 5 + 5", "score": 10, "full_score": 10, "confidence": 95, "comment": "正确"},
                {"no": "3", "question": "3.5 吨等于多少千克？", "score": 2, "full_score": 10, "confidence": 65, "standard_answer": "3500", "comment": "单位换算错误"},
                {"no": "5", "question": "将 6/8 化为最简分数", "score": 0, "full_score": 10, "confidence": 55, "standard_answer": "3/4", "comment": "未化简分数"},
            ],
        },
        ensure_ascii=False,
    )
    ingest = await client.post(f"/api/v1/ai/tasks/{task_id}/ingest-result", headers=headers, json={"raw_model_text": raw_json})
    assert ingest.status_code == 200

    # Before teacher adoption, default wrong-questions excludes unconfirmed review_required tasks
    wq_before = await client.get(f"/api/v1/classes/{cls_id}/wrong-questions", headers=headers)
    assert wq_before.status_code == 200
    assert len(wq_before.json()["data"]["items"]) == 0

    wq_unconfirmed = await client.get(
        f"/api/v1/classes/{cls_id}/wrong-questions",
        params={"include_unconfirmed": "true"},
        headers=headers,
    )
    assert wq_unconfirmed.status_code == 200
    assert {i["question_no"] for i in wq_unconfirmed.json()["data"]["items"]} == {"3", "5"}

    adopt = await client.post(f"/api/v1/ai/tasks/{task_id}/adopt", headers=headers)
    assert adopt.status_code == 200

    wq = await client.get(f"/api/v1/classes/{cls_id}/wrong-questions", headers=headers)
    assert wq.status_code == 200
    items = wq.json()["data"]["items"]
    assert len(items) == 2
    assert {i["question_no"] for i in items} == {"3", "5"}
    assert any("3.5 吨" in i["question"] for i in items)

    gen = await client.post(f"/api/v1/classes/{cls_id}/wrong-questions/generate-practice", headers=headers, json={"exam_id": exam_id})
    assert gen.status_code == 200
    hw_id = gen.json()["data"]["homework_id"]
    assert gen.json()["data"]["question_count"] == 2

    hws = await client.get(f"/api/v1/classes/{cls_id}/homeworks", headers=headers)
    matched = [h for h in hws.json()["data"]["items"] if h["id"] == hw_id]
    assert len(matched) == 1
    assert "3.5 吨" in (matched[0]["content"] or "")
