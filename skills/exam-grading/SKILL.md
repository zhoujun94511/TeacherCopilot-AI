# Skill: `exam-grading`（多模态 AI 试卷与作业批改）

- **所属 Agent**：`OfficeAssistantAgent`
- **人工确认门**：强制。模型输出仅落库 `ai_task_results`（任务状态 `review_required`），教师复核并点击「采纳」后才由确定性事务写入 `exam_scores`。
- **安全护栏**：
  1. 拦截 HEIC/HEIF 等不支持图片格式；
  2. 参考答案与学生作答统一包裹 `<DATA_ONLY>` 防 Prompt 注入；
  3. 逐题独立输出 0–100 `confidence`（`<60` 标记低置信度优先复核）；
  4. 保留 `raw_ai_output` 与 `teacher_edited_output` 双轨不可覆盖。
