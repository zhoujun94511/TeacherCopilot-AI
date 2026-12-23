import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_batch1_seats_schedules_evaluations_and_recitations_list(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "b1_teacher",
            "email": "b1@school.edu.cn",
            "password": "Password123",
            "display_name": "孙老师",
        },
    )
    data = reg.json()["data"]
    headers = {"Authorization": f"Bearer {data['access_token']}", "X-Workspace-Id": data["workspaces"][0]["id"]}
    cls_id = (await client.post("/api/v1/classes", json={"name": "二年级1班"}, headers=headers)).json()["data"]["id"]
    stu = (
        await client.post(f"/api/v1/classes/{cls_id}/students", json={"name": "陈小安", "student_no": "01"}, headers=headers)
    ).json()["data"]

    # Seats save & read
    save_seats = await client.put(
        f"/api/v1/classes/{cls_id}/seats",
        json={
            "seat_columns": 4,
            "seats": [{"row": 0, "col": 0, "student_id": stu["id"], "student_name": stu["name"]}],
        },
        headers=headers,
    )
    assert save_seats.status_code == 200
    seats_resp = (await client.get(f"/api/v1/classes/{cls_id}/seats", headers=headers)).json()["data"]
    assert seats_resp["seat_columns"] == 4
    assert seats_resp["seats"][0]["student_name"] == "陈小安"

    # Schedules save & read
    save_sch = await client.put(
        f"/api/v1/classes/{cls_id}/schedules",
        json={
            "items": [
                {"week_day": 1, "period": 1, "subject": "语文", "teacher_name": "孙老师", "room": "201"},
                {"week_day": 1, "period": 2, "subject": "数学", "teacher_name": "李老师", "room": "201"},
            ]
        },
        headers=headers,
    )
    assert save_sch.status_code == 200
    sch_items = (await client.get(f"/api/v1/classes/{cls_id}/schedules", headers=headers)).json()["data"]["items"]
    assert len(sch_items) == 2
    assert sch_items[0]["subject"] == "语文"

    # Evaluations list & Recitations list
    await client.post(
        f"/api/v1/classes/{cls_id}/evaluations",
        json={"student_id": stu["id"], "term_label": "2026秋", "dimension_scores": {"学业": 92}},
        headers=headers,
    )
    evals = (await client.get(f"/api/v1/classes/{cls_id}/evaluations", headers=headers)).json()["data"]["items"]
    assert len(evals) == 1
    assert evals[0]["final_grade"] == "A"

    await client.post(f"/api/v1/classes/{cls_id}/recitations", json={"title": "《静夜思》"}, headers=headers)
    recs = (await client.get(f"/api/v1/classes/{cls_id}/recitations", headers=headers)).json()["data"]["items"]
    assert len(recs) == 1
    assert recs[0]["title"] == "《静夜思》"
