import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_ai_apply_action_creates_homework_and_updates_student_note(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "grounding_teacher",
            "email": "grounding_teacher@example.com",
            "password": "Password123",
            "display_name": "上下文老师",
        },
    )
    assert reg.status_code == 200
    d = reg.json()["data"]
    headers = {"Authorization": f"Bearer {d['access_token']}", "X-Workspace-Id": d["workspaces"][0]["id"]}

    cls_res = await client.post("/api/v1/classes", headers=headers, json={"name": "五年级1班", "grade_level": "五年级"})
    assert cls_res.status_code == 200
    class_id = cls_res.json()["data"]["id"]

    stu_res = await client.post(
        f"/api/v1/classes/{class_id}/students",
        headers=headers,
        json={"name": "林小宇", "student_no": "501"},
    )
    assert stu_res.status_code == 200
    student_id = stu_res.json()["data"]["id"]

    conv_res = await client.post(
        "/api/v1/ai/conversations",
        headers=headers,
        json={"skill_name": "homework-analysis", "title": "分层作业草稿", "class_id": class_id},
    )
    assert conv_res.status_code == 200
    conv_id = conv_res.json()["data"]["id"]

    hw_apply = await client.post(
        f"/api/v1/ai/conversations/{conv_id}/apply-action",
        headers=headers,
        json={
            "action_type": "create_homework",
            "class_id": class_id,
            "title": "分数加减法分层练习",
            "subject": "数学",
            "content": "基础组完成教材P45 1-3题；提高组完成拓展应用题2道。",
        },
    )
    assert hw_apply.status_code == 200
    hw_id = hw_apply.json()["data"]["entity_id"]

    hws = await client.get(f"/api/v1/classes/{class_id}/homeworks", headers=headers)
    assert hws.status_code == 200
    assert any(h["id"] == hw_id and h["title"] == "分数加减法分层练习" for h in hws.json()["data"]["items"])

    note_apply = await client.post(
        f"/api/v1/ai/conversations/{conv_id}/apply-action",
        headers=headers,
        json={
            "action_type": "update_student_note",
            "class_id": class_id,
            "student_id": student_id,
            "content": "本学期数学思维活跃，建议加强计算验算习惯。",
        },
    )
    assert note_apply.status_code == 200

    prof = await client.get(f"/api/v1/students/{student_id}/profile", headers=headers)
    assert prof.status_code == 200
    assert "计算验算习惯" in (prof.json()["data"]["student"]["teacher_note"] or "")
