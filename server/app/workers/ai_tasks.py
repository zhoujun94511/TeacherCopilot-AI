import asyncio
import base64
import hashlib
import logging
import re
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.ai.guardrails import parse_and_normalize_grading_json
from app.ai.math_verifier import cross_verify_questions
from app.ai.ocr_adapter import OCRResult, PaddleOCRAdapter
from app.ai.prompt_isolation import build_isolated_grading_user_content
from app.ai.providers.adapter import ProviderConfig, get_provider_adapter, provider_supports_vision
from app.ai.url_guard import parse_safe_temperature, validate_provider_base_url
from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.core.database import db_get, db_scalar_one_or_none, get_session_factory
from app.core.http_pool import close_shared_http_client
from app.models.ai import AIProvider, AITask, AITaskLog, AITaskResult
from app.models.base import utcnow
from app.models.core_business import Exam, Student
from app.models.files_notifications import FileAsset, Notification
from app.storage.object_store import get_object_store
from app.workers.ai_task_helpers import (
    execute_non_grading_task,
    load_homework_context,
    notify_ai_task_failed,
)
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _decode_data_url_image(data_url: str) -> tuple[bytes, str, str] | None:
    """Decode a data:image/...;base64,... URL into (raw_bytes, mime_type, file_ext)."""
    if not isinstance(data_url, str) or not data_url.startswith("data:") or ";base64," not in data_url:
        return None
    header, b64_payload = data_url.split(";base64,", 1)
    mime = (header[5:] or "image/jpeg").strip().lower()
    if not mime.startswith("image/"):
        return None
    ext_map = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }
    ext = ext_map.get(mime, ".jpg")
    try:
        raw = base64.b64decode(b64_payload, validate=True)
    except Exception:
        return None
    if not raw or len(raw) > 5 * 1024 * 1024:
        return None
    return raw, mime, ext


async def _upload_question_crops(
    workspace_id: uuid.UUID,
    task_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    raw_crops: list[dict[str, Any]],
) -> tuple[dict[str, str], list[FileAsset]]:
    """Persist OCR question crop images to object storage and return (q_no -> file_id, FileAsset list)."""
    if not raw_crops:
        return {}, []
    store = get_object_store()
    bucket = get_settings().minio_bucket
    crop_file_by_no: dict[str, str] = {}
    assets: list[FileAsset] = []
    for item in raw_crops:
        if not isinstance(item, dict):
            continue
        q_no = str(item.get("no", "")).strip()
        data_url = item.get("crop_data_url")
        if not q_no or not data_url:
            continue
        decoded = _decode_data_url_image(str(data_url))
        if decoded is None:
            continue
        raw_bytes, mime_type, ext = decoded
        asset_id = uuid.uuid4()
        object_key = f"ws/{workspace_id}/crops/{task_id}/{asset_id.hex}{ext}"
        try:
            await asyncio.to_thread(store.put_bytes, bucket, object_key, raw_bytes, mime_type)
        except Exception as exc:
            logger.warning("Failed to upload question crop %s for task %s: %s", q_no, task_id, exc)
            continue
        crop_file_by_no[q_no] = str(asset_id)
        assets.append(
            FileAsset(
                id=asset_id,
                workspace_id=workspace_id,
                bucket=bucket,
                object_key=object_key,
                original_filename=f"crop_q{q_no}{ext}"[:255],
                mime_type=mime_type,
                size_bytes=len(raw_bytes),
                sha256=hashlib.sha256(raw_bytes).hexdigest(),
                uploaded_by=uploaded_by,
            )
        )
    return crop_file_by_no, assets


async def _cleanup_uploaded_crops(crop_assets: list[FileAsset]) -> None:
    """Best-effort object storage cleanup for newly uploaded crop images when a task does not commit."""
    if not crop_assets:
        return
    store = get_object_store()
    for asset in crop_assets:
        try:
            await asyncio.to_thread(store.delete, asset.bucket, asset.object_key)
        except Exception as exc:
            logger.warning("Best-effort crop cleanup failed for %s/%s: %s", asset.bucket, asset.object_key, exc)


def _add_log(db: Any, task: AITask, stage: str, message: str, level: str = "info") -> None:
    db.add(
        AITaskLog(
            workspace_id=task.workspace_id,
            task_id=task.id,
            level=level,
            stage=stage,
            message=message,
        )
    )


async def execute_ai_task(
    task_id: str,
    session_factory: Any = None,
    ocr_adapter: PaddleOCRAdapter | None = None,
) -> dict[str, Any]:
    """Execute a persisted AITask through 5 stages: preprocess -> OCR -> LLM grading -> review_required."""
    factory = session_factory or get_session_factory()
    tid = uuid.UUID(task_id)

    async with factory() as db:
        task: AITask | None = (
            await db.execute(select(AITask).where(AITask.id == tid).with_for_update())
        ).scalar_one_or_none()
        if task is None:
            return {"status": "not_found", "task_id": task_id}
        if task.status in ("cancelled", "completed", "review_required"):
            return {"status": task.status, "task_id": task_id, "skipped": True}
        # Allow reclaiming a stale "processing" task (> 240s without update) after worker crash/timeout
        if task.status == "processing":
            stale_cutoff = utcnow().timestamp() - 240
            if task.updated_at:
                from datetime import UTC

                upd = task.updated_at if task.updated_at.tzinfo else task.updated_at.replace(tzinfo=UTC)
                if upd.timestamp() > stale_cutoff:
                    return {"status": task.status, "task_id": task_id, "skipped": True}

        task.status = "processing"
        _add_log(db, task, "preprocess", "Worker 已领取批改任务，开始加载试卷素材与评分细则")
        await db.commit()

        try:
            return await _execute_ai_task_stages(db, task, tid, task_id, ocr_adapter)
        except Exception as exc:
            await db.rollback()
            task_ref = (
                await db.execute(select(AITask).where(AITask.id == tid).with_for_update())
            ).scalar_one_or_none()
            if task_ref is not None and task_ref.status == "processing" and task_ref.adopted_at is None:
                err_msg = str(exc)[:400]
                task_ref.status = "failed"
                task_ref.error_code = "AI_WORKER_ERROR"
                task_ref.error_message = err_msg
                _add_log(db, task_ref, "failed", f"批改任务异常中断：{err_msg}", level="error")
                notify_ai_task_failed(db, task_ref, err_msg)
                await db.commit()
            return {"status": task_ref.status if task_ref is not None else "failed", "task_id": task_id, "error": str(exc)[:400]}


async def _execute_ai_task_stages(
    db: Any,
    task: AITask,
    tid: uuid.UUID,
    task_id: str,
    ocr_adapter: PaddleOCRAdapter | None,
) -> dict[str, Any]:
        payload = dict(task.input_payload or {})
        file_id_str = str(payload.get("file_id") or "").strip()
        answer_key = str(payload.get("answer_key") or payload.get("rubric") or "").strip()

        exam_title = str(payload.get("exam_title") or "")
        exam_subject = str(payload.get("subject") or "")
        exam_full_score = float(payload.get("full_score") or 100.0)
        homework_content = str(payload.get("homework_content") or "")
        if task.source_type == "exam" and task.source_id:
            exam = await db_get(db, Exam, task.source_id)
            if (
                exam is not None
                and exam.workspace_id == task.workspace_id
                and exam.deleted_at is None
                and (task.class_id is None or exam.class_id == task.class_id)
            ):
                exam_title = exam.title
                exam_subject = exam.subject
                exam_full_score = float(exam.full_score)
        elif task.source_type == "homework" and task.source_id:
            hw_title, hw_subject, hw_content, answer_key = await load_homework_context(
                db, task, payload, answer_key
            )
            exam_title = exam_title or hw_title
            exam_subject = exam_subject or hw_subject
            homework_content = hw_content
            if homework_content and not payload.get("homework_content"):
                payload["homework_content"] = homework_content

        # Snapshot fields and release DB transaction before MinIO & OCR I/O (BE-11)
        task_ws_id = task.workspace_id
        task_class_id = task.class_id
        task_type = task.task_type
        task_created_by = task.created_by
        file_bucket: str | None = None
        file_key: str | None = None
        image_filename = "exam.jpg"
        preprocess_logs: list[tuple[str, str, str]] = []

        if file_id_str:
            try:
                file_obj: FileAsset | None = await db_get(db, FileAsset, uuid.UUID(file_id_str))
                if file_obj is not None and file_obj.deleted_at is None and file_obj.workspace_id == task_ws_id:
                    image_filename = file_obj.original_filename
                    file_bucket = file_obj.bucket
                    file_key = file_obj.object_key
            except Exception as exc:
                preprocess_logs.append(
                    ("preprocess", f"读取试卷原图记录失败，将仅使用文本材料：{str(exc)[:120]}", "warning")
                )

        await db.rollback()

        # Stage 1 & 2: Load exam image from MinIO (if attached) & run PaddleOCRAdapter without holding DB tx
        image_bytes: bytes | None = None
        ocr_summary: dict[str, Any] = {"status": "skipped", "full_text": "", "block_count": 0}

        if file_bucket and file_key:
            try:
                store = get_object_store()
                loaded_bytes = await asyncio.to_thread(store.get_bytes, file_bucket, file_key)
                if loaded_bytes is not None:
                    image_bytes = loaded_bytes
                    preprocess_logs.append(
                        (
                            "preprocess",
                            f"已读取试卷图片 {image_filename}（{round(len(loaded_bytes) / 1024, 1)} KB）",
                            "info",
                        )
                    )
            except Exception as exc:
                preprocess_logs.append(
                    ("preprocess", f"读取试卷原图失败，将仅使用文本材料：{str(exc)[:120]}", "warning")
                )

        ocr_res: OCRResult | None = None
        if image_bytes:
            adapter_ocr = ocr_adapter or PaddleOCRAdapter()
            ocr_res = await adapter_ocr.recognize_image_bytes(image_bytes, filename=image_filename)
            annotated_lines: list[str] = []
            for b in ocr_res.blocks:
                pct = round(b.confidence * 100)
                if b.confidence < 0.80:
                    annotated_lines.append(f"[⚠️低置信度 {pct}% 须结合原图核对] {b.text}")
                else:
                    annotated_lines.append(f"[置信度 {pct}%] {b.text}")
            ocr_summary = {
                "status": ocr_res.status,
                "full_text": ocr_res.full_text,
                "annotated_text": "\n".join(annotated_lines) if annotated_lines else ocr_res.full_text,
                "block_count": len(ocr_res.blocks),
                "selected_pass": ocr_res.selected_pass,
                "avg_confidence": ocr_res.avg_confidence,
                "low_confidence_blocks": ocr_res.low_confidence_blocks,
                "quality": ocr_res.quality,
                "question_crops": ocr_res.question_crops,
                "elapsed_ms": ocr_res.elapsed_ms,
                "error": ocr_res.error,
            }
            if ocr_res.status == "ok":
                pass_label = "阴影增强双通道" if ocr_res.selected_pass.startswith("enhanced") else "原图通道"
                preprocess_logs.append(
                    (
                        "ocr",
                        (
                            f"OCR 识别完成（{pass_label}，耗时 {ocr_res.elapsed_ms}ms）：提取 {len(ocr_res.blocks)} 个文本块，"
                            f"平均置信度 {round(ocr_res.avg_confidence * 100, 1)}%，"
                            f"低置信度字迹块 {ocr_res.low_confidence_blocks} 个"
                        ),
                        "info",
                    )
                )
                quality_warnings = ocr_res.quality.get("warnings") or []
                if quality_warnings:
                    preprocess_logs.append(
                        (
                            "ocr",
                            "图像质量预警（已启用原图+OCR双通道交叉核验）：" + "；".join(str(w) for w in quality_warnings),
                            "warning",
                        )
                    )
            elif ocr_res.status == "not_configured":
                preprocess_logs.append(("ocr", "未配置独立 OCR 服务，已自动切换多模态大模型直读试卷图片", "info"))
            else:
                preprocess_logs.append(
                    ("ocr", f"OCR 服务异常（{ocr_res.error}），自动回退至多模态大模型直读", "warning")
                )

        # Reload task with FOR UPDATE (populate_existing avoids stale expire_on_commit=False identity map)
        locked_pre: AITask | None = (
            await db.execute(
                select(AITask)
                .where(AITask.id == tid)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if locked_pre is None or locked_pre.status != "processing" or locked_pre.adopted_at is not None:
            locked_status = locked_pre.status if locked_pre is not None else "not_found"
            await db.rollback()
            return {
                "status": locked_status,
                "task_id": task_id,
                "skipped": True,
            }
        task = locked_pre
        for lg_stage, lg_msg, lg_level in preprocess_logs:
            _add_log(db, task, lg_stage, lg_msg, level=lg_level)

        if (
            ocr_res is not None
            and task.task_type in ("exam_grading", "homework_grading")
            and task.student_id is None
            and task.status == "processing"
            and task_class_id is not None
            and ocr_res.full_text
        ):
            header_text = ocr_res.full_text[:300].strip()
            if header_text:
                cls_students = (
                    await db.execute(
                        select(Student).where(
                            Student.class_id == task_class_id,
                            Student.workspace_id == task_ws_id,
                            Student.deleted_at.is_(None),
                        )
                    )
                ).scalars().all()
                matched_stu = next(
                    (
                        s
                        for s in sorted(cls_students, key=lambda x: -len((x.student_no or "").strip()))
                        if s.student_no
                        and s.student_no.strip()
                        and re.search(rf"(?<!\d){re.escape(s.student_no.strip())}(?!\d)", header_text)
                    ),
                    None,
                ) or next(
                    (s for s in sorted(cls_students, key=lambda x: -len(x.name)) if s.name and len(s.name) >= 2 and s.name in header_text),
                    None,
                )
                if matched_stu is not None:
                    task.student_id = matched_stu.id
                    updated_payload = dict(task.input_payload or {})
                    updated_payload["needs_student_match"] = False
                    task.input_payload = updated_payload
                    _add_log(db, task, "ocr", f"已从试卷卷头 OCR 自动匹配学生：{matched_stu.name}")
        await db.commit()

        # Non-grading text/markdown generation branch (analysis | comment | lesson_plan)
        if task_type in ("analysis", "comment", "lesson_plan"):
            try:
                return await execute_non_grading_task(
                    db,
                    task,
                    tid,
                    task_id,
                    payload=payload,
                    title_hint=exam_title,
                    subject_hint=exam_subject,
                    homework_content=homework_content,
                    ocr_text=str(ocr_summary.get("full_text") or ""),
                )
            except Exception as exc:
                await db.rollback()
                task_ref = (
                    await db.execute(select(AITask).where(AITask.id == tid).with_for_update())
                ).scalar_one_or_none()
                if task_ref is not None and task_ref.status == "processing" and task_ref.adopted_at is None:
                    task_ref.status = "failed"
                    task_ref.error_code = "AI_PROVIDER_ERROR"
                    task_ref.error_message = str(exc)[:400]
                    _add_log(db, task_ref, "failed", f"生成任务执行失败：{task_ref.error_message}", level="error")
                    notify_ai_task_failed(db, task_ref, task_ref.error_message)
                    await db.commit()
                return {
                    "status": task_ref.status if task_ref is not None else "failed",
                    "task_id": task_id,
                    "error": str(exc)[:400],
                }

        # Stage 3: Resolve active AI provider & invoke LLM grading
        provider: AIProvider | None = None
        if task.provider_id:
            provider = await db_get(db, AIProvider, task.provider_id)
            if provider is not None and (provider.workspace_id != task.workspace_id or not provider.is_active):
                err_msg = "任务指定的 AI 模型供应商已停用或不可用，请重新启用或切换模型后重试"
                task.status = "failed"
                task.error_code = "AI_PROVIDER_NOT_CONFIGURED"
                task.error_message = err_msg
                _add_log(db, task, "failed", err_msg, level="error")
                notify_ai_task_failed(db, task, err_msg)
                await db.commit()
                return {"status": "failed", "error_code": task.error_code}
        if provider is None:
            provider = await db_scalar_one_or_none(db,
                    select(AIProvider)
                    .where(
                        AIProvider.workspace_id == task.workspace_id,
                        AIProvider.is_active.is_(True),
                    )
                    .order_by(AIProvider.is_default.desc(), AIProvider.created_at.desc())
                    .limit(1)
                )

        if provider is None:
            err_msg = "未配置可用的 AI 模型供应商，请先在「AI 助理 → 多厂商模型配置」中添加模型密钥"
            task.status = "failed"
            task.error_code = "AI_PROVIDER_NOT_CONFIGURED"
            task.error_message = err_msg
            _add_log(db, task, "failed", err_msg, level="error")
            notify_ai_task_failed(db, task, err_msg)
            await db.commit()
            return {"status": "failed", "error_code": task.error_code}

        crop_assets: list[FileAsset] = []
        try:
            adapter = get_provider_adapter(provider.provider_type)
            try:
                plain_api_key = decrypt_secret(provider.api_key_encrypted)
            except Exception:
                err_msg = "模型 API Key 解密失败，请重新保存密钥"
                task.status = "failed"
                task.error_code = "AI_KEY_DECRYPT_FAILED"
                task.error_message = err_msg
                _add_log(db, task, "failed", err_msg, level="error")
                notify_ai_task_failed(db, task, err_msg)
                await db.commit()
                return {"status": "failed", "error_code": task.error_code}

            supports_vision = provider_supports_vision(provider)
            ocr_text_for_llm = ocr_summary.get("annotated_text") or ocr_summary.get("full_text", "")
            effective_image_bytes = image_bytes if supports_vision else None
            if image_bytes and not supports_vision:
                if ocr_text_for_llm.strip():
                    _add_log(
                        db,
                        task,
                        "llm_grading",
                        f"当前模型 {provider.model_name} 未启用视觉能力，将仅基于 OCR 识别文本进行批改",
                        level="warning",
                    )
                else:
                    err_msg = "当前模型不支持图像视觉且未提取到 OCR 文本，请切换支持视觉的模型或配置 OCR 服务"
                    task.status = "failed"
                    task.error_code = "AI_VISION_NOT_SUPPORTED"
                    task.error_message = err_msg
                    _add_log(db, task, "failed", err_msg, level="error")
                    notify_ai_task_failed(db, task, err_msg)
                    await db.commit()
                    return {"status": "failed", "error_code": task.error_code}

            p_type = provider.provider_type
            p_base_url = provider.base_url
            p_model = provider.model_name
            p_params = dict(provider.default_params or {})

            _add_log(db, task, "llm_grading", f"正在调用模型 {p_model} 进行逐题拆解、答案比对与置信度评分")
            await db.commit()

            validated_base_url = await validate_provider_base_url(p_base_url, p_type)
            cfg = ProviderConfig(
                provider_type=p_type,
                base_url=validated_base_url,
                api_key=plain_api_key,
                model_name=p_model,
                temperature=parse_safe_temperature(p_params, default=0.1),
                thinking_mode=str(p_params.get("thinking_mode", "default")),
            )

            system_prompt = (
                "你是中小学资深阅卷老师与 AI 试卷批改助手，遵循「成绩严肃、宁可提请复核、绝不猜测误判」原则。"
                "你会同时收到【试卷原图】与【带逐行置信度的 OCR 辅助文本】以及【标准答案/评分细则】。"
                "关键防误判规则："
                "1) 必须以试卷原图中的真实手写字迹为准，与 OCR 文本交叉核验；若 OCR 将手写数字/符号误认（如 1/7、3/8、5/S、x/×、分数线），以原图为准并在 comment 说明；"
                "2) 凡遇到字迹潦草、涂改、阴影遮挡、模糊、或对应 OCR 行标注为「⚠️低置信度」的题目，必须将 confidence 设为 < 60，并在 comment 明确指出需教师人工核对的字迹位置；"
                "3) 主观题、步骤题或存在多种等价解法时，若把握不足同样设 confidence < 60，绝不武断扣分或给满分。"
                "请仅输出严格 JSON："
                '{"total_score": number, "full_score": number, "overall_comment": string, '
                '"questions": [{"no": string, "question": string, "student_answer": string, '
                '"standard_answer": string, "score": number, "full_score": number, '
                '"result": "correct"|"partial"|"wrong", "confidence": number, "comment": string}]}。'
            )

            user_content, comp_meta = await asyncio.to_thread(
                build_isolated_grading_user_content,
                task_type=task_type,
                exam_title=exam_title,
                subject=exam_subject,
                full_score=exam_full_score,
                answer_key=answer_key,
                ocr_text=ocr_text_for_llm,
                ocr_quality_warnings=(ocr_summary.get("quality") or {}).get("warnings", []),
                ocr_avg_confidence=float(ocr_summary.get("avg_confidence", 0.0) or 0.0),
                extra_payload=payload,
                image_bytes=effective_image_bytes,
                image_filename=image_filename,
            )
            if comp_meta is not None and comp_meta.was_compressed:
                _add_log(
                    db,
                    task,
                    "preprocess",
                    (
                        f"试卷图片已等比压缩至 {round(comp_meta.compressed_bytes / 1024, 1)} KB"
                        f"（原 {round(comp_meta.original_bytes / 1024, 1)} KB，{comp_meta.width}x{comp_meta.height}，Q={comp_meta.quality}）"
                    ),
                )
                await db.commit()

            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ]
            raw_text = await adapter.chat_completion(cfg, messages)
            normalized = parse_and_normalize_grading_json(raw_text)

            # Upload per-question crops to object storage (store crop_file_id instead of inline Base64)
            # and run deterministic math/objective cross-verification
            crop_file_by_no, crop_assets = await _upload_question_crops(
                task_ws_id,
                tid,
                task_created_by,
                list(ocr_summary.get("question_crops") or []),
            )
            for q in normalized.get("questions", []):
                q_no = str(q.get("no", "")).strip()
                if q_no in crop_file_by_no:
                    q["crop_file_id"] = crop_file_by_no[q_no]
            try:
                math_conflicts = await asyncio.wait_for(
                    asyncio.to_thread(cross_verify_questions, normalized.get("questions", [])),
                    timeout=5.0,
                )
            except TimeoutError:
                logger.warning("Math cross-verification timed out for task %s", task.id)
                math_conflicts = 0
                _add_log(db, task, "llm_grading", "数学等价核验超时，已跳过并保留模型原始置信度", level="warning")
            if math_conflicts > 0:
                normalized["low_confidence_count"] = sum(
                    1
                    for q in normalized.get("questions", [])
                    if isinstance(q.get("confidence"), (int, float)) and q["confidence"] < 60
                )
                _add_log(
                    db,
                    task,
                    "llm_grading",
                    f"程序数学等价核验发现 {math_conflicts} 处与模型结论分歧，已自动降置信度并标黄提请复核",
                    level="warning",
                )

            normalized["ocr"] = {k: v for k, v in ocr_summary.items() if k != "question_crops"}
            normalized["question_crop_count"] = len(crop_file_by_no)
            if file_id_str:
                normalized["file_id"] = file_id_str

            locked_task: AITask | None = (
                await db.execute(
                    select(AITask)
                    .where(AITask.id == tid)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
            ).scalar_one_or_none()
            if (
                locked_task is None
                or locked_task.status != "processing"
                or locked_task.adopted_at is not None
            ):
                locked_status = locked_task.status if locked_task is not None else "not_found"
                await db.rollback()
                await _cleanup_uploaded_crops(crop_assets)
                crop_assets.clear()
                return {
                    "status": locked_status,
                    "task_id": task_id,
                    "skipped": True,
                }
            task = locked_task
            if crop_assets:
                db.add_all(crop_assets)

            existing_res = await db_scalar_one_or_none(db, select(AITaskResult).where(AITaskResult.task_id == task.id))
            if existing_res is None:
                db.add(
                    AITaskResult(
                        workspace_id=task.workspace_id,
                        task_id=task.id,
                        raw_ai_output=normalized,
                        total_score=Decimal(str(normalized["total_score"])),
                        full_score=Decimal(str(normalized["full_score"])),
                        overall_comment=normalized["overall_comment"],
                        low_confidence_count=normalized["low_confidence_count"],
                        partial_salvaged=normalized["partial_salvaged"],
                    )
                )
            else:
                existing_res.raw_ai_output = normalized
                existing_res.teacher_edited_output = None
                existing_res.total_score = Decimal(str(normalized["total_score"]))
                existing_res.full_score = Decimal(str(normalized["full_score"]))
                existing_res.overall_comment = normalized["overall_comment"]
                existing_res.low_confidence_count = normalized["low_confidence_count"]
                existing_res.partial_salvaged = normalized["partial_salvaged"]

            task.status = "review_required"
            task.model_name = p_model
            task.error_code = None
            task.error_message = None
            _add_log(
                db,
                task,
                "review_required",
                (
                    f"模型 {p_model} 批改完成：建议总分 {normalized['total_score']}/{normalized['full_score']}，"
                    f"共 {len(normalized.get('questions', []))} 题，低置信度 {normalized['low_confidence_count']} 题，等待教师人工复核"
                ),
            )
            db.add(
                Notification(
                    workspace_id=task.workspace_id,
                    user_id=task.created_by,
                    category="ai_task",
                    title="AI 批改任务已完成，请复核",
                    body=(
                        f"{exam_title or '试卷批改'}（模型 {p_model}）建议总分 "
                        f"{normalized['total_score']}/{normalized['full_score']}，低置信度 {normalized['low_confidence_count']} 题，请复核后采纳。"
                    ),
                )
            )
            await db.commit()
            crop_assets.clear()
            return {"status": "review_required", "task_id": task_id}
        except Exception as exc:
            await db.rollback()
            await _cleanup_uploaded_crops(crop_assets)
            crop_assets.clear()
            task_ref = (
                await db.execute(select(AITask).where(AITask.id == tid).with_for_update())
            ).scalar_one_or_none()
            if task_ref is not None and task_ref.status == "processing" and task_ref.adopted_at is None:
                task_ref.status = "failed"
                task_ref.error_code = "AI_PROVIDER_ERROR"
                task_ref.error_message = str(exc)[:400]
                _add_log(db, task_ref, "failed", f"批改执行失败：{task_ref.error_message}", level="error")
                notify_ai_task_failed(db, task_ref, task_ref.error_message)
                await db.commit()
            return {"status": task_ref.status if task_ref is not None else "failed", "task_id": task_id, "error": str(exc)[:400]}


async def _mark_task_timed_out(task_id: str) -> dict[str, Any]:
    factory = get_session_factory()
    tid = uuid.UUID(task_id)
    async with factory() as db:
        task_ref = (
            await db.execute(select(AITask).where(AITask.id == tid).with_for_update())
        ).scalar_one_or_none()
        if task_ref is not None and task_ref.status == "processing" and task_ref.adopted_at is None:
            err_msg = "批改任务执行超时，请点击重试"
            task_ref.status = "failed"
            task_ref.error_code = "AI_UPSTREAM_TIMEOUT"
            task_ref.error_message = err_msg
            _add_log(db, task_ref, "failed", "Celery 任务达到软超时上限 (180s)，已标记失败以便重试", level="error")
            notify_ai_task_failed(db, task_ref, err_msg)
            await db.commit()
        return {"status": task_ref.status if task_ref is not None else "failed", "task_id": task_id}


@celery_app.task(name="ai.run_grading_task", bind=True, max_retries=2)
def run_grading_task(_self, task_id: str) -> dict[str, Any]:
    """Celery worker entry point for persisted AI grading tasks with isolated per-loop engine lifecycle."""
    from celery.exceptions import SoftTimeLimitExceeded

    from app.core.database import get_engine, reset_engine

    async def _run_isolated() -> dict[str, Any]:
        reset_engine()
        try:
            return await execute_ai_task(task_id)
        finally:
            await close_shared_http_client()
            try:
                await get_engine().dispose()
            finally:
                reset_engine()

    try:
        return asyncio.run(_run_isolated())
    except SoftTimeLimitExceeded:
        async def _fail_isolated() -> dict[str, Any]:
            reset_engine()
            try:
                return await _mark_task_timed_out(task_id)
            finally:
                try:
                    await get_engine().dispose()
                finally:
                    reset_engine()

        return asyncio.run(_fail_isolated())
