import uuid

import pytest


async def _reg(client, username: str, email: str) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": email, "password": "Password123", "display_name": "测试教师"},
    )
    assert r.status_code == 200
    d = r.json()["data"]
    return {"access_token": d["access_token"], "workspace_id": d["workspaces"][0]["id"]}


@pytest.mark.asyncio
async def test_student_report_card_share_and_passcode_flow(client):
    sess = await _reg(client, "rc_teacher", "rc@example.com")
    headers = {"Authorization": f"Bearer {sess['access_token']}", "X-Workspace-Id": sess["workspace_id"]}

    cls_res = await client.post("/api/v1/classes", json={"name": "五年级3班", "grade_level": "五年级"}, headers=headers)
    class_id = cls_res.json()["data"]["id"]
    stu_res = await client.post(
        f"/api/v1/classes/{class_id}/students",
        json={"name": "陈子墨", "student_no": "202608", "teacher_note": "课堂发言积极"},
        headers=headers,
    )
    student_id = stu_res.json()["data"]["id"]

    # Create passcode-protected share link
    share_res = await client.post(
        f"/api/v1/students/{student_id}/report-card/share",
        json={"expires_in_hours": 48, "passcode": "6688", "teacher_note": "本周计算准确度明显提高"},
        headers=headers,
    )
    assert share_res.status_code == 200
    data = share_res.json()["data"]
    token = data["token"]
    assert data["has_passcode"] is True
    assert data["share_path"] == f"/share/report/{token}"

    # Unauthenticated request without passcode -> 403 PASSCODE_REQUIRED
    no_code = await client.get(f"/api/v1/public/report-cards/{token}")
    assert no_code.status_code == 403
    assert no_code.json()["code"] == "PASSCODE_REQUIRED"

    # Wrong passcode -> 403 PASSCODE_INVALID
    bad_code = await client.get(f"/api/v1/public/report-cards/{token}?passcode=0000")
    assert bad_code.status_code == 403
    assert bad_code.json()["code"] == "PASSCODE_INVALID"

    # Correct passcode -> 200 sanitized report
    ok_pub = await client.get(f"/api/v1/public/report-cards/{token}?passcode=6688")
    assert ok_pub.status_code == 200
    rep = ok_pub.json()["data"]["report"]
    assert rep["student_name"] == "陈子墨"
    assert rep["class_name"] == "五年级3班"
    assert "本周计算准确度明显提高" in rep["teacher_note"]

    # SVG download works
    svg_res = await client.get(f"/api/v1/students/{student_id}/report-card/svg", headers=headers)
    assert svg_res.status_code == 200
    assert "image/svg+xml" in svg_res.headers["content-type"]
    assert "陈子墨" in svg_res.text
    assert "课堂发言积极" not in svg_res.text

    # Internal teacher_note must never leak when no report-card note is provided
    for body in ({"expires_in_hours": 1}, {"expires_in_hours": 1, "teacher_note": "   "}):
        plain = await client.post(f"/api/v1/students/{student_id}/report-card/share", json=body, headers=headers)
        assert plain.status_code == 200
        pub = await client.get(f"/api/v1/public/report-cards/{plain.json()['data']['token']}")
        assert pub.json()["data"]["report"]["teacher_note"] == ""


@pytest.mark.asyncio
async def test_sync_push_supports_point_and_recitation_records(client):
    sess = await _reg(client, "sync_ext_teacher", "syncext@example.com")
    headers = {
        "Authorization": f"Bearer {sess['access_token']}",
        "X-Workspace-Id": sess["workspace_id"],
        "X-Sync-Protocol-Version": "1.0",
    }

    cls_res = await client.post("/api/v1/classes", json={"name": "六年级1班", "grade_level": "六年级"}, headers=headers)
    class_id = cls_res.json()["data"]["id"]
    stu_res = await client.post(
        f"/api/v1/classes/{class_id}/students",
        json={"name": "林小雅", "student_no": "202612"},
        headers=headers,
    )
    student_id = stu_res.json()["data"]["id"]
    rec_res = await client.post(
        f"/api/v1/classes/{class_id}/recitations",
        json={"title": "《静夜思》背诵", "subject": "语文"},
        headers=headers,
    )
    task_id = rec_res.json()["data"]["id"]

    pt_op_id = str(uuid.uuid4())
    pt_entity_id = str(uuid.uuid4())
    rc_op_id = str(uuid.uuid4())

    push_res = await client.post(
        "/api/v1/sync/push",
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": pt_op_id,
                    "class_id": class_id,
                    "entity_type": "point_record",
                    "entity_id": pt_entity_id,
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {"student_id": student_id, "delta": 3, "reason": "离线巡堂加分"},
                },
                {
                    "operation_id": rc_op_id,
                    "class_id": class_id,
                    "entity_type": "recitation_record",
                    "entity_id": task_id,
                    "operation_type": "update",
                    "base_version": 0,
                    "payload": {"task_id": task_id, "student_id": student_id, "status": "passed"},
                },
            ],
        },
        headers=headers,
    )
    assert push_res.status_code == 200
    results = push_res.json()["data"]["results"]
    assert all(r["status"] == "applied" for r in results)

    # Verify persisted points and recitation status
    pts = await client.get(f"/api/v1/classes/{class_id}/points", headers=headers)
    assert any(item["student_id"] == student_id and item["delta"] == 3 for item in pts.json()["data"]["items"])

    recs = await client.get(f"/api/v1/recitations/{task_id}/records", headers=headers)
    assert any(item["student_id"] == student_id and item["status"] == "passed" for item in recs.json()["data"]["items"])
