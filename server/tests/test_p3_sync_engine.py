import uuid

import pytest
from httpx import AsyncClient


async def _setup_class_and_student(client: AsyncClient, username: str):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": f"{username}@school.edu.cn",
            "password": "Password123",
            "display_name": f"{username}老师",
            "device_identifier": f"{username}-android",
            "platform": "android",
        },
    )
    data = reg.json()["data"]
    ws_id = data["workspaces"][0]["id"]
    android_headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Workspace-Id": ws_id,
        "X-Sync-Protocol-Version": "1.0",
    }
    # Second device (iOS) for the same teacher
    login_ios = await client.post(
        "/api/v1/auth/login",
        json={
            "username_or_email": username,
            "password": "Password123",
            "device_identifier": f"{username}-ios",
            "platform": "ios",
        },
    )
    ios_headers = {
        "Authorization": f"Bearer {login_ios.json()['data']['access_token']}",
        "X-Workspace-Id": ws_id,
        "X-Sync-Protocol-Version": "1.0",
    }
    cls_id = (
        await client.post("/api/v1/classes", json={"name": "六年级3班"}, headers=android_headers)
    ).json()["data"]["id"]
    stu_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/students",
            json={"name": "赵小强", "student_no": "09"},
            headers=android_headers,
        )
    ).json()["data"]["id"]
    return android_headers, ios_headers, cls_id, stu_id


@pytest.mark.asyncio
async def test_offline_push_idempotency_pull_and_dual_device_conflict_resolution(client: AsyncClient):
    android_h, ios_h, class_id, student_id = await _setup_class_and_student(client, "sync_u1")

    session_id = str(uuid.uuid4())
    record_id = str(uuid.uuid4())
    op_sess = str(uuid.uuid4())
    op_rec = str(uuid.uuid4())

    # 1. Android offline creates session + marks student absent -> Push
    push1 = await client.post(
        "/api/v1/sync/push",
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": op_sess,
                    "class_id": class_id,
                    "entity_type": "attendance_session",
                    "entity_id": session_id,
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {"session_date": "2026-12-15", "period_label": "离线早读"},
                },
                {
                    "operation_id": op_rec,
                    "class_id": class_id,
                    "entity_type": "attendance_record",
                    "entity_id": record_id,
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {
                        "session_id": session_id,
                        "student_id": student_id,
                        "status": "absent",
                        "remark": "断网点名缺勤",
                    },
                },
            ],
        },
        headers=android_h,
    )
    assert push1.status_code == 200
    res1 = push1.json()["data"]["results"]
    assert res1[0]["status"] == "applied"
    assert res1[1]["status"] == "applied"
    assert res1[1]["entity_version"] == 1

    # 2. Duplicate replay of exact same operation_id -> returns 'duplicate', no duplicate DB rows
    dup = await client.post(
        "/api/v1/sync/push",
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": op_rec,
                    "class_id": class_id,
                    "entity_type": "attendance_record",
                    "entity_id": record_id,
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {"session_id": session_id, "student_id": student_id, "status": "absent"},
                }
            ],
        },
        headers=android_h,
    )
    assert dup.status_code == 200
    assert dup.json()["data"]["results"][0]["status"] == "duplicate"

    # 3. iOS pulls incremental changes from cursor 0 -> receives both session & record
    pull_ios = await client.get("/api/v1/sync/pull?cursor=0", headers=ios_h)
    assert pull_ios.status_code == 200
    changes = pull_ios.json()["data"]["changes"]
    assert len(changes) == 2
    assert pull_ios.json()["data"]["next_cursor"] == changes[-1]["cursor"]

    # 4. Android updates record with base_version=1 -> applied (becomes version 2)
    upd_android = await client.post(
        "/api/v1/sync/push",
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": class_id,
                    "entity_type": "attendance_record",
                    "entity_id": record_id,
                    "operation_type": "update",
                    "base_version": 1,
                    "payload": {"session_id": session_id, "student_id": student_id, "status": "late"},
                }
            ],
        },
        headers=android_h,
    )
    assert upd_android.json()["data"]["results"][0]["status"] == "applied"
    assert upd_android.json()["data"]["results"][0]["entity_version"] == 2

    # 5. iOS concurrently pushes stale base_version=1 -> VERSION_CONFLICT (NEVER silently overwrites!)
    conflict_push = await client.post(
        "/api/v1/sync/push",
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": class_id,
                    "entity_type": "attendance_record",
                    "entity_id": record_id,
                    "operation_type": "update",
                    "base_version": 1,
                    "payload": {
                        "session_id": session_id,
                        "student_id": student_id,
                        "status": "present",
                        "remark": "iOS 线下确认已到校",
                    },
                }
            ],
        },
        headers=ios_h,
    )
    c_item = conflict_push.json()["data"]["results"][0]
    assert c_item["status"] == "conflict"
    assert c_item["conflict"]["conflict_type"] == "VERSION_CONFLICT"
    conflict_id = c_item["conflict"]["conflict_id"]

    # Sync status shows 1 open conflict
    st = (await client.get("/api/v1/sync/status", headers=ios_h)).json()["data"]
    assert st["open_conflicts"] == 1

    # 6. Teacher manually resolves conflict (apply_client_as_new_revision) -> version 3 + audit trail
    resolved = await client.post(
        "/api/v1/sync/resolve-conflict",
        json={
            "conflict_id": conflict_id,
            "strategy": "apply_client_as_new_revision",
            "note": "班主任核实学生确实已到校",
        },
        headers=ios_h,
    )
    assert resolved.status_code == 200
    assert resolved.json()["data"]["entity_version"] == 3

    # Verify attendance_events preserves complete history (absent -> late -> present via conflict_resolution)
    events = (await client.get(f"/api/v1/attendance/records/{record_id}/events", headers=ios_h)).json()["data"][
        "items"
    ]
    assert [e["new_status"] for e in events] == ["absent", "late", "present"]
    assert events[-1]["source"] == "conflict_resolution"


@pytest.mark.asyncio
async def test_sync_protocol_version_and_fail_closed_class_rejection(client: AsyncClient):
    android_h, _, _class_id, _ = await _setup_class_and_student(client, "sync_u2")

    # Unsupported protocol version -> 426
    bad_ver = await client.get(
        "/api/v1/sync/pull?cursor=0",
        headers={**android_h, "X-Sync-Protocol-Version": "9.9"},
    )
    assert bad_ver.status_code == 426
    assert bad_ver.json()["code"] == "SYNC_PROTOCOL_UNSUPPORTED"

    # Unauthorized class_id in push -> rejected (fail-closed)
    bad_cls = await client.post(
        "/api/v1/sync/push",
        json={
            "protocol_version": "1.0",
            "operations": [
                {
                    "operation_id": str(uuid.uuid4()),
                    "class_id": str(uuid.uuid4()),
                    "entity_type": "attendance_session",
                    "entity_id": str(uuid.uuid4()),
                    "operation_type": "create",
                    "base_version": 0,
                    "payload": {"session_date": "2026-12-15", "period_label": "越权测试"},
                }
            ],
        },
        headers=android_h,
    )
    assert bad_cls.status_code == 200
    assert bad_cls.json()["data"]["results"][0]["status"] == "rejected"
    assert bad_cls.json()["data"]["results"][0]["error"]["code"] == "CLASS_ACCESS_DENIED"
