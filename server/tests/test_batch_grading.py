import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_batch_create_grading_auto_matches_students_and_assigns_unmatched(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "batch_teacher",
            "email": "batch_teacher@example.com",
            "password": "Password123",
            "display_name": "批量老师",
        },
    )
    assert reg.status_code == 200
    d = reg.json()["data"]
    headers = {"Authorization": f"Bearer {d['access_token']}", "X-Workspace-Id": d["workspaces"][0]["id"]}

    cls_id = (
        await client.post("/api/v1/classes", headers=headers, json={"name": "四年级2班", "grade_level": "四年级"})
    ).json()["data"]["id"]
    stu1 = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=headers, json={"name": "张小明", "student_no": "40201"})
    ).json()["data"]["id"]
    stu2 = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=headers, json={"name": "李小红", "student_no": "40202"})
    ).json()["data"]["id"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            headers=headers,
            json={"title": "期中语文", "subject": "语文", "exam_date": "2026-12-21", "full_score": 100},
        )
    ).json()["data"]["id"]

    # Upload 2 exam photos: 1 matches by student_no/name in filename, 1 unmatched
    import io

    from PIL import Image

    jpg_buf = io.BytesIO()
    Image.new("RGB", (48, 48), (250, 250, 250)).save(jpg_buf, format="JPEG")
    valid_jpg = jpg_buf.getvalue()
    up1 = await client.post(
        "/api/v1/files/upload",
        headers=headers,
        files={"file": ("40201_张小明_期中.jpg", valid_jpg, "image/jpeg")},
    )
    up2 = await client.post(
        "/api/v1/files/upload",
        headers=headers,
        files={"file": ("scan_unknown_02.jpg", valid_jpg, "image/jpeg")},
    )
    assert up1.status_code == 200 and up2.status_code == 200
    f1, f2 = up1.json()["data"]["id"], up2.json()["data"]["id"]

    batch = await client.post(
        "/api/v1/ai/tasks/batch-create",
        headers=headers,
        json={"class_id": cls_id, "exam_id": exam_id, "file_ids": [f1, f2]},
    )
    assert batch.status_code == 200
    bdata = batch.json()["data"]
    assert bdata["created_count"] == 2
    assert bdata["matched_count"] == 1
    assert bdata["unmatched_count"] == 1
    assert bdata["items"][0]["student_id"] == stu1
    assert bdata["items"][1]["needs_student_match"] is True

    # Manually assign student 2 to the unmatched task
    unmatched_tid = bdata["items"][1]["task_id"]
    assigned = await client.patch(
        f"/api/v1/ai/tasks/{unmatched_tid}/assign-student",
        headers=headers,
        json={"student_id": stu2},
    )
    assert assigned.status_code == 200
    assert assigned.json()["data"]["student_id"] == stu2
