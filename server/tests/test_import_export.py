import pytest


@pytest.mark.asyncio
async def test_student_and_exam_score_csv_import_export(client):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "csv_teacher",
            "email": "csv_teacher@example.com",
            "password": "Password123",
            "display_name": "CSV老师",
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
        json={"name": "五年级3班", "grade_level": "五年级", "academic_year": "2026-2027"},
    )
    class_id = cls.json()["data"]["id"]

    # 1. Import students via CSV
    stu_csv = "学号,姓名,性别\n50301,陈晨,male\n50302,林悦,female\n"
    imp_stu = await client.post(
        f"/api/v1/classes/{class_id}/students/import",
        headers=headers,
        files={"file": ("students.csv", stu_csv.encode("utf-8"), "text/csv")},
    )
    assert imp_stu.status_code == 200
    assert imp_stu.json()["data"]["imported"] == 2

    # 2. Export students CSV
    exp_stu = await client.get(f"/api/v1/classes/{class_id}/students/export", headers=headers)
    assert exp_stu.status_code == 200
    assert "陈晨" in exp_stu.text and "50302" in exp_stu.text

    # 3. Create exam & import scores via CSV (including 1 invalid row)
    exam = await client.post(
        f"/api/v1/classes/{class_id}/exams",
        headers=headers,
        json={
            "title": "五年级数学月考",
            "subject": "数学",
            "exam_date": "2026-12-16",
            "full_score": 100,
        },
    )
    exam_id = exam.json()["data"]["id"]

    score_csv = "学号,姓名,成绩,评语\n50301,陈晨,95.5,发挥稳定\n50302,林悦,88,进步明显\n99999,不存在,90,\n"
    imp_score = await client.post(
        f"/api/v1/exams/{exam_id}/scores/import",
        headers=headers,
        files={"file": ("scores.csv", score_csv.encode("utf-8"), "text/csv")},
    )
    assert imp_score.status_code == 200
    body = imp_score.json()["data"]
    assert body["imported"] == 2
    assert body["error_count"] == 1

    # 4. Export scores CSV
    exp_score = await client.get(f"/api/v1/exams/{exam_id}/scores/export", headers=headers)
    assert exp_score.status_code == 200
    assert "95.5" in exp_score.text and "发挥稳定" in exp_score.text

    # 5. Formula injection neutralization + soft-deleted student filtering + EN headers
    s1 = await client.post(
        f"/api/v1/classes/{class_id}/students",
        headers=headers,
        json={"name": "=SUM(A1:A2)", "student_no": "60101", "teacher_note": "+cmd|' /C calc'!A0"},
    )
    s2 = await client.post(
        f"/api/v1/classes/{class_id}/students",
        headers=headers,
        json={"name": "已转学学生", "student_no": "60102"},
    )
    s1_id = s1.json()["data"]["id"]
    s2_id = s2.json()["data"]["id"]

    exp_csv = await client.get(
        f"/api/v1/classes/{class_id}/students/export?format=csv",
        headers={**headers, "Accept-Language": "en-US"},
    )
    assert exp_csv.status_code == 200
    assert "filename*=UTF-8''" in exp_csv.headers.get("content-disposition", "")
    assert "student_no,name" in exp_csv.text
    assert "'=SUM(A1:A2)" in exp_csv.text
    assert "'+cmd|' /C calc'!A0" in exp_csv.text

    # 6. Exam with openpyxl-illegal characters in title + soft-deleted student excluded
    exam2 = await client.post(
        f"/api/v1/classes/{class_id}/exams",
        headers=headers,
        json={
            "title": "2026/03 期中[数学]:测验*1?",
            "subject": "数学",
            "exam_date": "2026-12-16",
            "full_score": 100,
        },
    )
    exam2_id = exam2.json()["data"]["id"]
    put_scores = await client.put(
        f"/api/v1/exams/{exam2_id}/scores",
        headers=headers,
        json={
            "scores": [
                {"student_id": s1_id, "score": 92, "comment": '=HYPERLINK("http://evil")'},
                {"student_id": s2_id, "score": 85, "comment": "待删除"},
            ]
        },
    )
    assert put_scores.status_code == 200
    await client.delete(f"/api/v1/students/{s2_id}", headers=headers)

    exp_xlsx = await client.get(f"/api/v1/exams/{exam2_id}/scores/export?format=xlsx", headers=headers)
    assert exp_xlsx.status_code == 200
    assert exp_xlsx.content.startswith(b"PK\x03\x04")

    exp_scores_csv = await client.get(f"/api/v1/exams/{exam2_id}/scores/export?format=csv", headers=headers)
    assert exp_scores_csv.status_code == 200
    assert "已转学学生" not in exp_scores_csv.text
    assert "'=HYPERLINK" in exp_scores_csv.text

    # 7. Private file download with Chinese filename must not crash with latin-1 UnicodeEncodeError
    import io

    from PIL import Image

    png_buf = io.BytesIO()
    Image.new("RGB", (32, 32), (245, 245, 245)).save(png_buf, format="PNG")
    up = await client.post(
        "/api/v1/files/upload",
        headers=headers,
        files={"file": ("期中数学试卷_最终版.png", png_buf.getvalue(), "image/png")},
    )
    assert up.status_code == 200
    fid = up.json()["data"]["id"]
    dl = await client.get(f"/api/v1/files/{fid}/content", headers=headers)
    assert dl.status_code == 200
    assert "filename*=UTF-8''" in dl.headers.get("content-disposition", "")

    # 8. Attendance & Points export endpoints (xlsx + csv)
    sess = await client.post(
        f"/api/v1/classes/{class_id}/attendance/sessions",
        headers=headers,
        json={"session_date": "2026-12-19", "period_label": "第一节"},
    )
    assert sess.status_code == 200
    att_xlsx = await client.get(f"/api/v1/classes/{class_id}/attendance/export?format=xlsx", headers=headers)
    assert att_xlsx.status_code == 200 and att_xlsx.content.startswith(b"PK\x03\x04")
    att_csv = await client.get(f"/api/v1/classes/{class_id}/attendance/export?format=csv", headers=headers)
    assert att_csv.status_code == 200 and "第一节" in att_csv.text

    pt = await client.post(
        f"/api/v1/classes/{class_id}/points",
        headers=headers,
        json={"student_id": s1_id, "delta": 5, "reason": "课堂表现优秀"},
    )
    assert pt.status_code == 200
    pts_xlsx = await client.get(f"/api/v1/classes/{class_id}/points/export?format=xlsx", headers=headers)
    assert pts_xlsx.status_code == 200 and pts_xlsx.content.startswith(b"PK\x03\x04")
    pts_csv = await client.get(f"/api/v1/classes/{class_id}/points/export?format=csv", headers=headers)
    assert pts_csv.status_code == 200 and "课堂表现优秀" in pts_csv.text

    # 9. Export audit logs recorded
    logs = await client.get("/api/v1/audit-logs", headers=headers)
    assert logs.status_code == 200
    actions = {item["action"] for item in logs.json()["data"]["items"]}
    assert {"student.export_roster", "grade.export_scores", "attendance.export", "points.export"}.issubset(actions)

    # 10. Student profile maintenance: update (with birth_date + class transfer), duplicate student_no 409,
    #     import upsert dedup, and Guardian CRUD
    cls2 = await client.post(
        "/api/v1/classes",
        headers=headers,
        json={"name": "五年级4班", "grade_level": "五年级", "academic_year": "2026-2027"},
    )
    cls2_id = cls2.json()["data"]["id"]

    # Duplicate student_no in same class returns 409
    dup_stu = await client.post(
        f"/api/v1/classes/{class_id}/students",
        headers=headers,
        json={"name": "重复学号", "student_no": "60101"},
    )
    assert dup_stu.status_code == 409

    # Re-importing existing student_no updates rather than duplicating
    reimp = await client.post(
        f"/api/v1/classes/{class_id}/students/import",
        headers=headers,
        files={"file": ("students.csv", "学号,姓名,分组\n50301,陈晨(更新),第一组\n".encode(), "text/csv")},
    )
    assert reimp.status_code == 200
    assert reimp.json()["data"]["updated"] == 1
    assert reimp.json()["data"]["created"] == 0

    # Update student fields + transfer to cls2
    upd = await client.patch(
        f"/api/v1/students/{s1_id}",
        headers=headers,
        json={
            "name": "陈小明",
            "birth_date": "2015-06-01",
            "group_name": "培优组",
            "is_special_attention": True,
            "class_id": cls2_id,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["data"]["class_id"] == cls2_id
    assert upd.json()["data"]["birth_date"] == "2015-06-01"

    # Guardian CRUD
    g_add = await client.post(
        f"/api/v1/students/{s1_id}/guardians",
        headers=headers,
        json={"name": "陈爸爸", "relation": "父亲", "phone": "13800001111", "wechat": "chen_dad", "is_primary": True},
    )
    assert g_add.status_code == 200
    gid = g_add.json()["data"]["id"]

    g_upd = await client.patch(
        f"/api/v1/guardians/{gid}",
        headers=headers,
        json={"phone": "13900002222", "address": "幸福路88号"},
    )
    assert g_upd.status_code == 200
    assert g_upd.json()["data"]["phone"] == "13900002222"

    prof = await client.get(f"/api/v1/students/{s1_id}/profile", headers=headers)
    assert prof.status_code == 200
    assert len(prof.json()["data"]["guardians"]) == 1
    assert prof.json()["data"]["guardians"][0]["wechat"] == "chen_dad"

    g_del = await client.delete(f"/api/v1/guardians/{gid}", headers=headers)
    assert g_del.status_code == 200
    prof2 = await client.get(f"/api/v1/students/{s1_id}/profile", headers=headers)
    assert len(prof2.json()["data"]["guardians"]) == 0

    # 11. Class update/archive & notifications read-all
    cls_upd = await client.patch(
        f"/api/v1/classes/{cls2_id}",
        headers=headers,
        json={"name": "五年级4班(重点)", "grade_level": "五年级"},
    )
    assert cls_upd.status_code == 200
    assert cls_upd.json()["data"]["name"] == "五年级4班(重点)"

    read_all = await client.post("/api/v1/notifications/read-all", headers=headers)
    assert read_all.status_code == 200

    cls_arch = await client.delete(f"/api/v1/classes/{cls2_id}", headers=headers)
    assert cls_arch.status_code == 200
    assert cls_arch.json()["data"]["archived"] is True
