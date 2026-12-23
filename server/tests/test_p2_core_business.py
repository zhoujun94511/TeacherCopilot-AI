import pytest
from httpx import AsyncClient


async def _bootstrap_teacher_and_class(client: AsyncClient, username: str):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": f"{username}@school.edu.cn",
            "password": "Password123",
            "display_name": f"{username}老师",
        },
    )
    assert reg.status_code == 200
    data = reg.json()["data"]
    headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Workspace-Id": data["workspaces"][0]["id"],
    }
    cls = await client.post(
        "/api/v1/classes",
        json={"name": "五年级1班", "grade_level": "五年级", "enrollment_year": 2022},
        headers=headers,
    )
    assert cls.status_code == 200
    return headers, cls.json()["data"]["id"]


@pytest.mark.asyncio
async def test_p2_end_to_end_teacher_core_workflow(client: AsyncClient):
    headers, class_id = await _bootstrap_teacher_and_class(client, "p2_main")

    # 1. Add 2 students
    s1 = (
        await client.post(
            f"/api/v1/classes/{class_id}/students",
            json={"name": "林小明", "student_no": "01", "gender": "male"},
            headers=headers,
        )
    ).json()["data"]
    s2 = (
        await client.post(
            f"/api/v1/classes/{class_id}/students",
            json={"name": "周小红", "student_no": "02", "gender": "female"},
            headers=headers,
        )
    ).json()["data"]

    # 2. Create & approve leave for s2 -> auto-prepopulates 'leave' in attendance session!
    lv = (
        await client.post(
            f"/api/v1/classes/{class_id}/leaves",
            json={
                "student_id": s2["id"],
                "leave_type": "sick",
                "start_at": "2026-12-15T00:00:00Z",
                "end_at": "2026-12-15T12:00:00Z",
                "reason": "发烧就医",
            },
            headers=headers,
        )
    ).json()["data"]
    ap = await client.post(f"/api/v1/leaves/{lv['id']}/approve", headers=headers)
    assert ap.status_code == 200
    assert ap.json()["data"]["status"] == "approved"

    # 3. Create attendance session -> verify s1=present, s2=leave
    sess = (
        await client.post(
            f"/api/v1/classes/{class_id}/attendance/sessions",
            json={"session_date": "2026-12-15", "period_label": "早读"},
            headers=headers,
        )
    ).json()["data"]
    recs = (await client.get(f"/api/v1/attendance/sessions/{sess['id']}/records", headers=headers)).json()["data"][
        "items"
    ]
    by_sid = {r["student_id"]: r for r in recs}
    assert by_sid[s1["id"]]["status"] == "present"
    assert by_sid[s2["id"]]["status"] == "leave"
    assert by_sid[s2["id"]]["leave_request_id"] == lv["id"]

    # Revise s1 to late -> verify attendance_events records revision trail!
    upd = await client.put(
        f"/api/v1/attendance/sessions/{sess['id']}/records",
        json={"records": [{"student_id": s1["id"], "status": "late", "remark": "迟到3分钟"}]},
        headers=headers,
    )
    assert upd.status_code == 200
    ev = (await client.get(f"/api/v1/attendance/records/{by_sid[s1['id']]['id']}/events", headers=headers)).json()[
        "data"
    ]["items"]
    assert len(ev) == 2
    assert ev[1]["previous_status"] == "present"
    assert ev[1]["new_status"] == "late"

    sub = await client.post(f"/api/v1/attendance/sessions/{sess['id']}/submit", headers=headers)
    assert sub.json()["data"]["status"] == "submitted"

    # Return leave (销假)
    ret = await client.post(f"/api/v1/leaves/{lv['id']}/return", headers=headers)
    assert ret.json()["data"]["status"] == "returned"

    # 4. Points ledger (add +5, add +3, void +3 -> deterministic total = 5)
    p1 = await client.post(
        f"/api/v1/classes/{class_id}/points",
        json={"student_id": s1["id"], "delta": 5, "reason": "课堂积极发言"},
        headers=headers,
    )
    assert p1.status_code == 200
    p2 = (
        await client.post(
            f"/api/v1/classes/{class_id}/points",
            json={"student_id": s1["id"], "delta": 3, "reason": "误录测试"},
            headers=headers,
        )
    ).json()["data"]
    void_resp = await client.post(
        f"/api/v1/points/{p2['id']}/void",
        json={"void_reason": "重复录入冲正"},
        headers=headers,
    )
    assert void_resp.status_code == 200

    lb = (await client.get(f"/api/v1/classes/{class_id}/points/leaderboard", headers=headers)).json()["data"]["items"]
    totals = {row["student_id"]: row["total_points"] for row in lb}
    assert totals[s1["id"]] == 5
    assert totals[s2["id"]] == 0

    # 5. Exam & deterministic grade summary
    exam = (
        await client.post(
            f"/api/v1/classes/{class_id}/exams",
            json={
                "title": "第一单元数学测验",
                "subject": "数学",
                "exam_date": "2026-12-15",
                "full_score": 100,
                "pass_score": 60,
                "excellent_score": 85,
            },
            headers=headers,
        )
    ).json()["data"]
    sc = await client.put(
        f"/api/v1/exams/{exam['id']}/scores",
        json={
            "scores": [
                {"student_id": s1["id"], "score": 90, "comment": "计算扎实"},
                {"student_id": s2["id"], "score": 50, "comment": "需巩固应用题"},
            ]
        },
        headers=headers,
    )
    assert sc.status_code == 200
    summary = (await client.get(f"/api/v1/exams/{exam['id']}/summary", headers=headers)).json()["data"]["stats"]
    assert summary["count"] == 2
    assert summary["average"] == 70.0
    assert summary["pass_rate"] == 50.0
    assert summary["excellent_rate"] == 50.0

    # 6. Dashboard summary reflects real data
    dash = (await client.get("/api/v1/dashboard/summary", headers=headers)).json()["data"]
    assert dash["class_count"] == 1
    assert dash["student_count"] == 2
    assert dash["exam_count"] == 1


@pytest.mark.asyncio
async def test_p2_cross_workspace_isolation_fail_closed(client: AsyncClient):
    headers_a, class_a = await _bootstrap_teacher_and_class(client, "iso_a")
    headers_b, _ = await _bootstrap_teacher_and_class(client, "iso_b")

    # Teacher B cannot read students, leaves, or points of Class A
    assert (await client.get(f"/api/v1/classes/{class_a}/students", headers=headers_b)).status_code == 403
    assert (await client.get(f"/api/v1/classes/{class_a}/leaves", headers=headers_b)).status_code == 403
    assert (await client.get(f"/api/v1/classes/{class_a}/points/leaderboard", headers=headers_b)).status_code == 403
    # Sanity check Teacher A can
    assert (await client.get(f"/api/v1/classes/{class_a}/students", headers=headers_a)).status_code == 200
