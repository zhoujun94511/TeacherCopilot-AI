import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_p4_homework_evaluation_recitation_resources_and_communication(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "p4_teacher",
            "email": "p4@school.edu.cn",
            "password": "Password123",
            "display_name": "刘老师",
        },
    )
    data = reg.json()["data"]
    headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Workspace-Id": data["workspaces"][0]["id"],
    }
    cls_id = (await client.post("/api/v1/classes", json={"name": "四年级2班"}, headers=headers)).json()["data"]["id"]
    s1 = (
        await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "孙小华", "student_no": "01"}, headers=headers)
    ).json()["data"]["id"]
    await client.post(
        f"/api/v1/classes/{cls_id}/students", json={"name": "钱小丽", "student_no": "02"}, headers=headers
    )

    # 1. Homework two-level + completion rate
    hw_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/homeworks",
            json={"title": "口算练习册 P12", "subject": "数学", "answer_ref": {"mode": "text", "text": "1. 42"}},
            headers=headers,
        )
    ).json()["data"]["id"]
    await client.put(
        f"/api/v1/homeworks/{hw_id}/submissions",
        json={"submissions": [{"student_id": s1, "status": "graded", "score": 95}]},
        headers=headers,
    )
    hw_stats = (await client.get(f"/api/v1/homeworks/{hw_id}/stats", headers=headers)).json()["data"]
    assert hw_stats["total"] == 2
    assert hw_stats["completed"] == 1
    assert hw_stats["completion_rate"] == 50.0

    # 2. Configurable evaluation dimensions + deterministic weighted score & grade
    await client.post("/api/v1/evaluation-dimensions", json={"name": "学业表现", "weight": 0.6}, headers=headers)
    await client.post("/api/v1/evaluation-dimensions", json={"name": "品德素养", "weight": 0.4}, headers=headers)
    ev = (
        await client.post(
            f"/api/v1/classes/{cls_id}/evaluations",
            json={
                "student_id": s1,
                "term_label": "2026秋",
                "dimension_scores": {"学业表现": 95, "品德素养": 85},
                "teacher_comment": "综合表现优秀",
            },
            headers=headers,
        )
    ).json()["data"]
    assert ev["total_score"] == 91.0
    assert ev["final_grade"] == "A"

    # 3. Recitation two-level + Resources
    rec_id = (
        await client.post(f"/api/v1/classes/{cls_id}/recitations", json={"title": "背诵《望庐山瀑布》"}, headers=headers)
    ).json()["data"]["id"]
    r_upd = await client.put(
        f"/api/v1/recitations/{rec_id}/record",
        json={"student_id": s1, "status": "passed"},
        headers=headers,
    )
    assert r_upd.status_code == 200

    res_create = await client.post(
        "/api/v1/resources",
        json={"class_id": cls_id, "category": "教案", "title": "古诗三首教学设计", "tags": ["语文", "古诗"]},
        headers=headers,
    )
    assert res_create.status_code == 200

    # 4. Home-school communication: unconfirmed AI draft must be rejected!
    unconfirmed = await client.post(
        f"/api/v1/classes/{cls_id}/communications",
        json={
            "student_id": s1,
            "channel": "wechat",
            "summary": "AI 草稿未确认",
            "ai_draft_used": True,
            "teacher_confirmed": False,
        },
        headers=headers,
    )
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["code"] == "AI_CONFIRMATION_REQUIRED"

    confirmed = await client.post(
        f"/api/v1/classes/{cls_id}/communications",
        json={
            "student_id": s1,
            "channel": "wechat",
            "summary": "向家长反馈本周数学进步明显",
            "ai_draft_used": True,
            "teacher_confirmed": True,
            "followup_note": "下周复查错题本",
        },
        headers=headers,
    )
    assert confirmed.status_code == 200
