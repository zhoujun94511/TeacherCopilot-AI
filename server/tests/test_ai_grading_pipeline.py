import json
from unittest.mock import AsyncMock, patch

import pytest

from app.ai.ocr_adapter import OCRBlock, OCRResult, PaddleOCRAdapter
from app.core.database import get_session_factory
from app.workers.ai_tasks import execute_ai_task


class _StubOCR(PaddleOCRAdapter):
    async def recognize_image_bytes(self, image_bytes: bytes, filename: str = "exam.png") -> OCRResult:
        _ = (image_bytes, filename)
        return OCRResult(
            status="ok",
            full_text="1. 3/4 × 8 = 6\n2. 应用题：小明走了 120 米",
            blocks=[
                OCRBlock(text="1. 3/4 × 8 = 6", confidence=0.98),
                OCRBlock(text="2. 应用题：小明走了 120 米", confidence=0.52),
            ],
        )


@pytest.mark.asyncio
async def test_full_ai_grading_ocr_review_adopt_and_exam_stats(client):
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "grading_lead",
            "email": "grading_lead@example.com",
            "password": "Password123",
            "display_name": "阅卷老师",
        },
    )
    assert reg.status_code == 200
    d = reg.json()["data"]
    headers = {
        "Authorization": f"Bearer {d['access_token']}",
        "X-Workspace-Id": d["workspaces"][0]["id"],
    }

    # 1. Class, Student, Exam, AI Provider
    cls = await client.post(
        "/api/v1/classes",
        headers=headers,
        json={"name": "六年级1班", "grade_level": "六年级", "academic_year": "2026-2027"},
    )
    class_id = cls.json()["data"]["id"]

    stu = await client.post(
        f"/api/v1/classes/{class_id}/students",
        headers=headers,
        json={"name": "周子涵", "student_no": "60101"},
    )
    student_id = stu.json()["data"]["id"]

    exam = await client.post(
        f"/api/v1/classes/{class_id}/exams",
        headers=headers,
        json={
            "title": "六年级数学单元卷",
            "subject": "数学",
            "exam_date": "2026-12-16",
            "full_score": 100,
            "pass_score": 60,
            "excellent_score": 85,
        },
    )
    exam_id = exam.json()["data"]["id"]

    prov = await client.post(
        "/api/v1/ai/providers",
        headers=headers,
        json={
            "name": "DeepSeek V4.1",
            "provider_type": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "api_key": "sk-test-key",
            "model_name": "deepseek-flash",
            "is_default": True,
        },
    )
    assert prov.status_code == 200

    # 2. Upload exam image (valid PNG)
    import io

    from PIL import Image

    png_buf = io.BytesIO()
    Image.new("RGB", (64, 64), (245, 245, 245)).save(png_buf, format="PNG")
    up = await client.post(
        "/api/v1/files/upload",
        headers=headers,
        files={"file": ("paper_60101.png", png_buf.getvalue(), "image/png")},
    )
    assert up.status_code == 200
    file_id = up.json()["data"]["id"]

    # 3. Create AI grading task linked to exam + student + file_id + answer_key
    task_resp = await client.post(
        "/api/v1/ai/tasks",
        headers=headers,
        json={
            "class_id": class_id,
            "task_type": "exam_grading",
            "source_type": "exam",
            "source_id": exam_id,
            "student_id": student_id,
            "image_filenames": ["paper_60101.png"],
            "input_payload": {
                "file_id": file_id,
                "answer_key": "1. 6 (50分)\n2. 150米 (50分)",
            },
        },
    )
    assert task_resp.status_code == 200
    task_id = task_resp.json()["data"]["id"]

    # 4. Run 5-stage pipeline (preprocess -> OCR -> LLM grading -> review_required)
    mock_llm_json = json.dumps(
        {
            "total_score": 82,
            "full_score": 100,
            "overall_comment": "计算准确，第2题字迹略模糊建议复核步骤分。",
            "questions": [
                {
                    "no": "1",
                    "question": "3/4 × 8",
                    "student_answer": "6",
                    "standard_answer": "6",
                    "score": 50,
                    "full_score": 50,
                    "result": "correct",
                    "confidence": 98,
                    "comment": "完全正确",
                },
                {
                    "no": "2",
                    "question": "路程应用题",
                    "student_answer": "120米",
                    "standard_answer": "150米",
                    "score": 32,
                    "full_score": 50,
                    "result": "partial",
                    "confidence": 52,
                    "comment": "算式正确但末位数字模糊，置信度偏低",
                },
            ],
        },
        ensure_ascii=False,
    )

    fake_adapter = AsyncMock()
    fake_adapter.chat_completion = AsyncMock(return_value=mock_llm_json)
    with patch("app.workers.ai_tasks.get_provider_adapter", return_value=fake_adapter):
        res = await execute_ai_task(task_id, session_factory=get_session_factory(), ocr_adapter=_StubOCR())
    assert res["status"] == "review_required"

    # 5. Verify detail endpoint includes OCR, student_name, exam_title, file_id, logs
    detail = await client.get(f"/api/v1/ai/tasks/{task_id}", headers=headers)
    assert detail.status_code == 200
    dd = detail.json()["data"]
    assert dd["status"] == "review_required"
    assert dd["student_name"] == "周子涵"
    assert dd["exam_title"] == "六年级数学单元卷"
    assert dd["file_id"] == file_id
    assert dd["result"]["low_confidence_count"] == 1
    assert dd["result"]["raw_ai_output"]["ocr"]["status"] == "ok"
    stages = [lg["stage"] for lg in dd["logs"]]
    assert "ocr" in stages and "llm_grading" in stages and "review_required" in stages

    # 6. Teacher reviews & adjusts Q2 score from 32 -> 40 (total 90)
    rev = await client.put(
        f"/api/v1/ai/tasks/{task_id}/review",
        headers=headers,
        json={
            "total_score": 90,
            "overall_comment": "复核字迹为150米步骤完整，调整为90分。",
            "questions": [
                {"no": "1", "score": 50, "full_score": 50, "confidence": 98, "comment": "完全正确"},
                {"no": "2", "score": 40, "full_score": 50, "confidence": 52, "comment": "教师复核加8分"},
            ],
        },
    )
    assert rev.status_code == 200

    # 7. Teacher adopts -> writes official exam_scores & returns updated class exam_stats
    adopt = await client.post(f"/api/v1/ai/tasks/{task_id}/adopt", headers=headers)
    assert adopt.status_code == 200
    ad = adopt.json()["data"]
    assert ad["status"] == "completed"
    assert ad["adopted_score"] == 90.0
    assert ad["exam_stats"]["count"] == 1
    assert ad["exam_stats"]["average"] == 90.0
    assert ad["exam_stats"]["pass_rate"] == 100.0
    assert ad["exam_stats"]["excellent_rate"] == 100.0

    # 8. Verify pre-upload quality check endpoint & green/yellow triage + batch-adopt
    qc_resp = await client.post("/api/v1/ai/grading/quality-check", headers=headers, json={"file_id": file_id})
    assert qc_resp.status_code == 200
    assert qc_resp.json()["data"]["pass_level"] in ("good", "warn", "retake")

    # Create a 2nd student + 2 tasks: one GREEN (0 low confidence) and one YELLOW (1 low confidence)
    stu2 = await client.post(
        f"/api/v1/classes/{class_id}/students",
        headers=headers,
        json={"student_no": "60102", "name": "陈思远", "gender": "male"},
    )
    student2_id = stu2.json()["data"]["id"]

    t_green_resp = await client.post(
        "/api/v1/ai/tasks",
        headers=headers,
        json={
            "task_type": "exam_grading",
            "class_id": class_id,
            "source_type": "exam",
            "source_id": exam_id,
            "student_id": student2_id,
            "input_payload": {"file_id": file_id},
        },
    )
    t_green_id = t_green_resp.json()["data"]["id"]

    green_llm_json = json.dumps(
        {
            "total_score": 96,
            "full_score": 100,
            "overall_comment": "全部题干清晰准确。",
            "questions": [
                {"no": "1", "score": 50, "full_score": 50, "result": "correct", "confidence": 99, "comment": "正确"},
                {"no": "2", "score": 46, "full_score": 50, "result": "partial", "confidence": 94, "comment": "单位略简"},
            ],
        },
        ensure_ascii=False,
    )
    fake_green = AsyncMock()
    fake_green.chat_completion = AsyncMock(return_value=green_llm_json)
    with patch("app.workers.ai_tasks.get_provider_adapter", return_value=fake_green):
        await execute_ai_task(t_green_id, session_factory=get_session_factory(), ocr_adapter=_StubOCR())

    # Check list_tasks returns triage_tier == 'green' and summary.green == 1
    list_resp = await client.get("/api/v1/ai/tasks", headers=headers)
    assert list_resp.status_code == 200
    ld = list_resp.json()["data"]
    assert ld["summary"]["green"] == 1
    green_item = next(it for it in ld["items"] if it["id"] == t_green_id)
    assert green_item["triage_tier"] == "green"

    # One-click batch adopt green tasks
    ba_resp = await client.post(
        "/api/v1/ai/tasks/batch-adopt",
        headers=headers,
        json={"exam_id": exam_id, "only_green": True},
    )
    assert ba_resp.status_code == 200
    bad = ba_resp.json()["data"]
    assert bad["adopted_count"] == 1
    assert t_green_id in bad["adopted_ids"]
    assert bad["exam_stats"]["count"] == 2
    assert bad["exam_stats"]["average"] == 93.0
