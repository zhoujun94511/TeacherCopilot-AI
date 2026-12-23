"""Tests for Batch 1 Stitch-aligned backend APIs (leave reject, audit logs, class members, dashboard, homework remind)."""

from __future__ import annotations

import pytest


async def _register_and_login(client, username: str, email: str, password: str = "Teacher2026!"):
    r = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "display_name": username,
            "password": password,
            "device_name": "pytest",
        },
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    return {
        "token": data["access_token"],
        "workspace_id": data["workspaces"][0]["id"],
        "user_id": data["user"]["id"],
    }


@pytest.mark.asyncio
async def test_batch1_leave_reject_audit_class_members_dashboard_and_remind(client):
    owner = await _register_and_login(client, "b1_owner", "b1_owner@example.com")
    teacher = await _register_and_login(client, "b1_teacher", "b1_teacher@example.com")
    headers = {
        "Authorization": f"Bearer {owner['token']}",
        "X-Workspace-Id": owner["workspace_id"],
    }

    # 1. Create class & student
    c_resp = await client.post(
        "/api/v1/classes",
        json={"name": "三年级2班", "grade_level": "三年级"},
        headers=headers,
    )
    assert c_resp.status_code == 200
    class_id = c_resp.json()["data"]["id"]

    s_resp = await client.post(
        f"/api/v1/classes/{class_id}/students",
        json={"student_no": "202601", "name": "林子涵"},
        headers=headers,
    )
    assert s_resp.status_code == 200
    student_id = s_resp.json()["data"]["id"]

    # 2. Invite teacher to workspace & assign to class
    inv = await client.post(
        f"/api/v1/workspaces/{owner['workspace_id']}/members",
        json={"identifier": "b1_teacher", "role": "teacher"},
        headers=headers,
    )
    assert inv.status_code == 200

    cm_add = await client.post(
        f"/api/v1/classes/{class_id}/members",
        json={"user_id": teacher["user_id"], "role": "subject_teacher", "can_approve_leave": True},
        headers=headers,
    )
    assert cm_add.status_code == 200
    cm_id = cm_add.json()["data"]["id"]

    cm_list = await client.get(f"/api/v1/classes/{class_id}/members", headers=headers)
    assert cm_list.status_code == 200
    assert any(m["user_id"] == teacher["user_id"] for m in cm_list.json()["data"]["items"])

    # 3. Create leave request -> verify enriched dashboard summary -> reject leave
    lv_resp = await client.post(
        f"/api/v1/classes/{class_id}/leaves",
        json={
            "student_id": student_id,
            "leave_type": "personal",
            "start_at": "2026-12-17T08:00:00Z",
            "end_at": "2026-12-17T17:00:00Z",
            "reason": "家庭事务",
        },
        headers=headers,
    )
    assert lv_resp.status_code == 200
    leave_id = lv_resp.json()["data"]["id"]

    dash = await client.get("/api/v1/dashboard/summary", headers=headers)
    assert dash.status_code == 200
    dash_data = dash.json()["data"]
    assert dash_data["pending_leaves"] == 1
    assert "pending_ai_review_count" in dash_data
    assert "today_schedules" in dash_data
    assert len(dash_data["recent_pending_leaves"]) == 1
    assert dash_data["recent_pending_leaves"][0]["student_name"] == "林子涵"

    rej = await client.post(
        f"/api/v1/leaves/{leave_id}/reject",
        json={"reason": "需家长电话确认"},
        headers={**headers, "Accept-Language": "en-US"},
    )
    assert rej.status_code == 200
    assert rej.json()["message"] == "Leave rejected"
    assert rej.json()["data"]["status"] == "rejected"

    # Rejecting a non-pending leave returns 409
    rej_again = await client.post(f"/api/v1/leaves/{leave_id}/reject", json={}, headers=headers)
    assert rej_again.status_code == 409

    # 4. Homework remind endpoint
    hw_resp = await client.post(
        f"/api/v1/classes/{class_id}/homeworks",
        json={"title": "数学口算第12页", "subject": "数学"},
        headers=headers,
    )
    assert hw_resp.status_code == 200
    hw_id = hw_resp.json()["data"]["id"]

    rem = await client.post(f"/api/v1/homeworks/{hw_id}/remind", headers=headers)
    assert rem.status_code == 200
    rem_data = rem.json()["data"]
    assert rem_data["unsubmitted_count"] == 1
    assert rem_data["unsubmitted_students"][0]["name"] == "林子涵"
    assert "林子涵" in rem_data["draft_notice"]

    # 5. Audit logs (admin allowed, teacher denied fail-closed)
    logs = await client.get("/api/v1/audit-logs?page=1&page_size=20", headers=headers)
    assert logs.status_code == 200
    actions = {item["action"] for item in logs.json()["data"]["items"]}
    assert "leave.reject" in actions
    assert "class.member_assign" in actions
    assert "homework.remind" in actions

    teacher_headers = {
        "Authorization": f"Bearer {teacher['token']}",
        "X-Workspace-Id": owner["workspace_id"],
    }
    logs_denied = await client.get("/api/v1/audit-logs", headers=teacher_headers)
    assert logs_denied.status_code == 403

    # 6. Remove class member
    cm_del = await client.delete(f"/api/v1/classes/{class_id}/members/{cm_id}", headers=headers)
    assert cm_del.status_code == 200
