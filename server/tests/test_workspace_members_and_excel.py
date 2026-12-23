import pytest

from app.core.spreadsheet import XLSX_MEDIA_TYPE, build_xlsx_bytes, parse_tabular_upload


@pytest.mark.asyncio
async def test_workspace_members_crud_and_fail_closed(client):
    owner_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "ws_owner_1",
            "email": "ws_owner_1@example.com",
            "password": "Password123",
            "display_name": "张组长",
        },
    )
    assert owner_reg.status_code == 200
    owner_data = owner_reg.json()["data"]
    ws_id = owner_data["workspaces"][0]["id"]
    owner_headers = {"Authorization": f"Bearer {owner_data['access_token']}"}

    member_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "ws_teacher_2",
            "email": "ws_teacher_2@example.com",
            "password": "Password123",
            "display_name": "李老师",
        },
    )
    assert member_reg.status_code == 200
    teacher_headers = {"Authorization": f"Bearer {member_reg.json()['data']['access_token']}"}

    # Fail-Closed: non-member cannot list members
    denied = await client.get(f"/api/v1/workspaces/{ws_id}/members", headers=teacher_headers)
    assert denied.status_code == 403

    # Owner adds teacher by username
    add_resp = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=owner_headers,
        json={"identifier": "ws_teacher_2", "role": "teacher"},
    )
    assert add_resp.status_code == 200
    member_id = add_resp.json()["data"]["id"]
    assert add_resp.json()["data"]["role"] == "teacher"

    # Teacher can now list members, but cannot add/modify others (403)
    list_resp = await client.get(f"/api/v1/workspaces/{ws_id}/members", headers=teacher_headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()["data"]["items"]) == 2
    assert list_resp.json()["data"]["caller_role"] == "teacher"

    teacher_add_denied = await client.post(
        f"/api/v1/workspaces/{ws_id}/members",
        headers=teacher_headers,
        json={"identifier": "ws_owner_1", "role": "viewer"},
    )
    assert teacher_add_denied.status_code == 403

    # Owner promotes teacher -> admin
    patch_resp = await client.patch(
        f"/api/v1/workspaces/{ws_id}/members/{member_id}",
        headers=owner_headers,
        json={"role": "admin"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["data"]["role"] == "admin"

    # Cannot demote or remove the last owner
    owner_member = next(i for i in list_resp.json()["data"]["items"] if i["username"] == "ws_owner_1")
    last_owner_demote = await client.patch(
        f"/api/v1/workspaces/{ws_id}/members/{owner_member['id']}",
        headers=owner_headers,
        json={"role": "admin"},
    )
    assert last_owner_demote.status_code == 400

    # Owner removes member
    del_resp = await client.delete(
        f"/api/v1/workspaces/{ws_id}/members/{member_id}",
        headers=owner_headers,
    )
    assert del_resp.status_code == 200

    # Removed member is denied again
    after_del = await client.get(f"/api/v1/workspaces/{ws_id}/members", headers=teacher_headers)
    assert after_del.status_code == 403


@pytest.mark.asyncio
async def test_native_xlsx_student_and_exam_score_roundtrip(client):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "xlsx_teacher",
            "email": "xlsx_teacher@example.com",
            "password": "Password123",
            "display_name": "表格老师",
        },
    )
    assert reg.status_code == 200
    d = reg.json()["data"]
    headers = {
        "Authorization": f"Bearer {d['access_token']}",
        "X-Workspace-Id": d["workspaces"][0]["id"],
    }

    cls = await client.post(
        "/api/v1/classes",
        headers=headers,
        json={"name": "六年级2班", "grade_level": "六年级"},
    )
    class_id = cls.json()["data"]["id"]

    # 1. Import students from native .xlsx
    stu_xlsx = build_xlsx_bytes(
        "花名册",
        ["学号", "姓名", "性别", "分组", "备注"],
        [
            ["60201", "周明", "男", "第一组", "数学课代表"],
            ["60202", "苏晴", "女", "第二组", ""],
        ],
    )
    imp_stu = await client.post(
        f"/api/v1/classes/{class_id}/students/import",
        headers=headers,
        files={"file": ("roster.xlsx", stu_xlsx, XLSX_MEDIA_TYPE)},
    )
    assert imp_stu.status_code == 200
    assert imp_stu.json()["data"]["imported"] == 2

    # 2. Export students as native .xlsx and verify contents
    exp_stu = await client.get(f"/api/v1/classes/{class_id}/students/export?format=xlsx", headers=headers)
    assert exp_stu.status_code == 200
    assert exp_stu.headers["content-type"].startswith(XLSX_MEDIA_TYPE)
    parsed_stu = parse_tabular_upload(exp_stu.content, "students_roster.xlsx")
    assert len(parsed_stu) == 2
    assert {r["姓名"] for r in parsed_stu} == {"周明", "苏晴"}

    # 3. Create exam, import scores from .xlsx, export scores as .xlsx
    exam = await client.post(
        f"/api/v1/classes/{class_id}/exams",
        headers=headers,
        json={"title": "六年级期中数学", "subject": "数学", "exam_date": "2026-12-16", "full_score": 100},
    )
    exam_id = exam.json()["data"]["id"]

    score_xlsx = build_xlsx_bytes(
        "成绩单",
        ["学号", "姓名", "成绩", "评语"],
        [
            ["60201", "周明", 96, "计算严谨"],
            ["60202", "苏晴", 89.5, "应用题进步明显"],
        ],
    )
    imp_score = await client.post(
        f"/api/v1/exams/{exam_id}/scores/import",
        headers=headers,
        files={"file": ("scores.xlsx", score_xlsx, XLSX_MEDIA_TYPE)},
    )
    assert imp_score.status_code == 200
    assert imp_score.json()["data"]["imported"] == 2

    exp_score = await client.get(f"/api/v1/exams/{exam_id}/scores/export?format=xlsx", headers=headers)
    assert exp_score.status_code == 200
    assert exp_score.headers["content-type"].startswith(XLSX_MEDIA_TYPE)
    parsed_scores = parse_tabular_upload(exp_score.content, "exam_scores.xlsx")
    assert len(parsed_scores) == 2
    assert parsed_scores[0]["姓名"] == "周明"
    assert parsed_scores[0]["成绩"] == "96"
