import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_batch3_csv_import_export_private_file_download_and_conflicts_list(client: AsyncClient):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "b3_teacher",
            "email": "b3@school.edu.cn",
            "password": "Password123",
            "display_name": "高老师",
        },
    )
    data = reg.json()["data"]
    headers = {"Authorization": f"Bearer {data['access_token']}", "X-Workspace-Id": data["workspaces"][0]["id"]}
    cls_id = (await client.post("/api/v1/classes", json={"name": "一年级3班"}, headers=headers)).json()["data"]["id"]

    # 1. Batch import students via CSV
    csv_bytes = "学号,姓名,性别,备注\n01,张小一,男,班长\n02,李小二,女,语文课代表\n03,,男,空名应跳过\n".encode()
    imp = await client.post(
        f"/api/v1/classes/{cls_id}/students/import",
        files={"file": ("roster.csv", csv_bytes, "text/csv")},
        headers=headers,
    )
    assert imp.status_code == 200
    assert imp.json()["data"]["imported"] == 2
    assert imp.json()["data"]["skipped"] == 1

    # 2. Export students CSV (UTF-8 BOM)
    exp = await client.get(f"/api/v1/classes/{cls_id}/students/export", headers=headers)
    assert exp.status_code == 200
    assert "张小一" in exp.text and "李小二" in exp.text

    # 3. Exam scores CSV export
    stus = (await client.get(f"/api/v1/classes/{cls_id}/students", headers=headers)).json()["data"]["items"]
    exam_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/exams",
            json={"title": "期末测试", "subject": "语文", "exam_date": "2026-12-15"},
            headers=headers,
        )
    ).json()["data"]["id"]
    await client.put(
        f"/api/v1/exams/{exam_id}/scores",
        json={"scores": [{"student_id": stus[0]["id"], "score": 96, "comment": "卷面整洁"}]},
        headers=headers,
    )
    score_csv = await client.get(f"/api/v1/exams/{exam_id}/scores/export", headers=headers)
    assert score_csv.status_code == 200
    assert "96.0" in score_csv.text

    # 4. Private file upload & authenticated content download (valid PNG)
    import io

    from PIL import Image

    png_buf = io.BytesIO()
    Image.new("RGB", (32, 32), (240, 240, 240)).save(png_buf, format="PNG")
    up = await client.post(
        "/api/v1/files/upload",
        files={"file": ("paper.png", png_buf.getvalue(), "image/png")},
        headers=headers,
    )
    assert up.status_code == 200
    file_id = up.json()["data"]["id"]

    dl = await client.get(f"/api/v1/files/{file_id}/content", headers=headers)
    assert dl.status_code == 200
    assert dl.content.startswith(b"\x89PNG")

    # 5. Conflicts list endpoint works cleanly
    confs = await client.get("/api/v1/sync/conflicts?status=open", headers=headers)
    assert confs.status_code == 200
    assert confs.json()["data"]["items"] == []
