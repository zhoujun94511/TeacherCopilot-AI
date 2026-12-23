# AI Agent、Skills、Tools 与异步试卷批改架构设计

> **核心原则**：AI 是教师的高效助理，不是正式业务数据的最终裁决者。所有 AI 能力均与核心业务解耦，严禁 Agent 直连数据库，严禁 AI 未经教师确认写入正式成绩、考勤、积分或发送家长消息。

---

## 1. 分层架构：`Main Agent → Domain Agents → Skills → Service Tools + Guardrails`

```mermaid
flowchart LR
    Client["Web / Android / iOS"] --> API["FastAPI AI Router"]
    API --> Guard["Guardrails\n权限过滤 / 最小数据 / 脱敏 / 注入防护"]
    Guard --> Orchestrator["Main Agent 路由器"]
    Orchestrator --> Agents["领域 Agents\nTeaching / ClassTeacher\nStudentAnalysis / OfficeAssistant"]
    Agents --> Skills["16 个业务 Skills\n(skills/<name>/SKILL.md + Schema)"]
    Skills --> Tools["Typed Service Tools\n仅调用后端 Service 层"]
    Tools --> Services["业务 Services (PostgreSQL)"]
    Agents --> Provider["LLM Provider Adapter\nOpenAI 兼容 / DeepSeek / Qwen / Ollama"]
    Agents -.->|可选| Dify["Dify Workflow Provider"]
    API --> TaskSvc["AI Task Service (PG 持久化)"]
    TaskSvc --> Celery["Redis + Celery Workers"]
    Celery --> OCR["PaddleOCR (可选前置)"]
    Celery --> Provider
```

---

## 2. 领域 Agents 与 16 个业务 Skills

### 2.1 领域 Agents（4 个，按真实教师场景划分，避免过度拆分）
1. **TeachingAgent**：备课、教案、课件大纲、试题/试卷生成、教学总结。
2. **ClassTeacherAgent**：班会材料、周报、考勤/请假汇总、积分与综合素质评价摘要、家校沟通草稿。
3. **StudentAnalysisAgent**：学生个体画像解读、成绩分析报告、作业情况分析、学期评语生成（所有正式指标由确定性程序先算出再交给 LLM 解读）。
4. **OfficeAssistantAgent**：试卷/作业批改任务编排、文档/图片结构化提取、教学知识库问答。

### 2.2 16 个标准化 Skills（位于仓库根目录 `skills/`，与 `.agents/skills/` 开发辅助 Skills 严格分离）
每个业务 Skill 均遵循统一目录结构：`SKILL.md`、`prompts/`、`input_schema.json`、`output_schema.json`、`examples/`、`tests/`：

| 分类 | Skill 清单 |
|---|---|
| 学生与学情 | `student-profile`, `student-analysis`, `grade-analysis`, `homework-analysis` |
| 班级事务与汇总 | `attendance-summary`, `leave-summary`, `points-analysis`, `evaluation-summary` |
| 备课与命题批改 | `lesson-planning`, `exam-generator`, `exam-grading` |
| 沟通与文案报告 | `parent-message`, `semester-comments`, `weekly-report`, `class-meeting`, `teaching-summary` |

---

## 3. Tools 与 AI 数据安全护栏（Guardrails）

1. **Tool 执行边界**：所有 Tool 必须通过后端 `Service` 层调用，显式声明输入/输出 Pydantic Schema，携带当前认证用户的 `user_id`、`workspace_id` 与授权 `class_id` 列表，**禁止任何 Tool 拼接 SQL 或直接操作 ORM Session**。
2. **数据最小化与脱敏**：
   - 发往外部 LLM 的学生上下文默认使用**匿名代号**（如 `学生A`）或仅传必要姓名与成绩指标，**严禁将监护人手机号、家庭住址、证件号等未成年人敏感 PII 发往第三方云端模型**。
   - 明确标注本地模型（Ollama/vLLM）与云端模型的数据出域边界。
3. **Prompt 注入防护与 Base64 通道隔离（防混入 JSON 打爆 Tokens）**：
   - **等比例 `< 2MB` 压缩组件**：Web（`ImageUploadCompressor.vue`）、Android（`ImageUploadCompressor.kt`）、iOS（`ImageUploadCompressor.swift`）在客户端即完成 EXIF 纠偏、等比例缩放（`maxSide ≤ 2048px`）与阶梯画质压缩（严格 `< 2MB`）；后端 `server/app/core/image_compressor.py` 在 `/files/upload` 与送模型前执行二次强兜底。
   - **Base64 物理隔离与清洗（`server/app/ai/prompt_isolation.py`）**：
     - 图片 Base64 仅允许作为结构化多模态媒体块传输（OpenAI `image_url` / Anthropic `image.source.base64` / Gemini `inlineData`），且在全部 Provider Adapter（`base.py`、`openai_compat.py`、`anthropic.py`、`gemini.py`、`dify_provider.py`）发送前强制校验解码后体积 `≤ 2MB`，彻底禁止将媒体对象 `str(part)` 串成文本。
     - `strip_inline_base64` 与 `sanitize_prompt_data` 递归清除文本提示词、历史消息及扩展 JSON 字段中的 `data:image/...;base64,...`、超长原始 Base64 块与二进制敏感键；`AIMessage` 数据库历史仅持久化脱敏纯文本与 `[已上传图片：filename]` 占位符，杜绝 Base64 回放导致多轮对话 Token 爆炸。
     - 试卷批改与对话提示词通过 `<exam_metadata_json>`、`<answer_key>`、`<untrusted_ocr_transcript>`、`<teacher_request>` 明确边界隔离不可信手写 OCR 文本与结构化指令，纯文本模型配置自动关闭图片块仅传隔离 OCR 文本。
4. **人工确认门（Human-in-the-Loop）**：
   - AI 批改结果仅落库 `ai_task_results`（任务状态 `review_required`），教师逐题复核修改并点击「采纳」后，才由确定性后端事务写入 `exam_scores` / `homework_submissions`。
   - 家校沟通草稿与学期评语仅作为草稿返回，须教师编辑确认后方可保存或发送。
5. **审计追踪**：每次 AI 数据读取与模型调用均记录 `ai_task_logs` 与 `audit_logs`（含脱敏摘要、模型名、Token 用量、耗时、操作人）。

---

## 4. 统一 LLM Provider Adapter 与 Dify 边界

- **Provider Adapter (`server/app/ai/providers/`)**：
  - 统一适配 OpenAI 兼容协议（DeepSeek、通义千问 Qwen-VL、OpenAI、兼容中转、本地 Ollama / LM Studio / vLLM）。
  - 能力声明：`supports_vision`、`supports_stream`、`supports_thinking_control`、`max_context_tokens`。
  - 关键稳健性参数：
    - 流式调用采用 **空闲超时（默认 300s）+ 定时进度心跳（2s）+ 总时长兜底（默认 45m）**；
    - 思考模式支持 `default` / `limited` / `suppress` 及 `reasoning_limit`（默认 15000 字），默认不下发过小 `max_tokens` 防止思考截断；
    - 启发式重复输出检测仅发告警提示、不自动误杀正常任务；
    - 内置多级 JSON 修复与容错打捞（触发打捞时强制标记 `partial_salvaged=true` 提醒教师逐题核对）；
    - Token 用量与成本统计、日志脱敏（严禁打印明文 API Key）。
- **Dify 可选边界**：作为 `DifyWorkflowProvider` 可插拔接入，仅用于可选知识库检索或自定义工作流编排；不得作为业务数据库或唯一执行入口。

---

## 5. AI 试卷/作业批改异步任务流水线（Redis + Celery）

```text
POST /api/v1/ai/tasks (Idempotency-Key + 照片/复用记录 + 参考答案)
  → 校验权限、图片白名单(拦截 HEIC)、总大小上限
  → 上传 MinIO 私有桶 → 写入 PostgreSQL ai_tasks(status='queued')
  → 投递 Celery 任务 (task_id 绑定)
  → Worker 消费：
      1. 状态置 processing，校验未取消
      2. 图片预处理（方向校正/分辨率保护，默认 max_edge=2048）
      3. [可选] PaddleOCR 提取版面、题目区域与文字
      4. LLM 多模态判题（流式进度写入 Redis + 定期落库心跳）
      5. 校验与归一化（最小计分单位拆分、分值自洽校验、0-100 独立置信度）
      6. 原始结果写入 ai_task_results.raw_ai_output，任务置 review_required
  → 教师复核修改 → 写入 teacher_edited_output
  → POST /api/v1/ai/tasks/{id}/adopt（事务 + 行锁防重复采纳）
      → 写入 exam_scores（含 detail_snapshot）+ audit_logs → 任务置 completed
```

**服务重启与故障恢复**：
- Celery 启用 `acks_late=True` 与 `task_reject_on_worker_lost=True`，配合定期巡检任务（Beat）识别超时失联的 `processing` 任务并按配置自动重试或标记可手动重试，彻底消除内存队列丢失问题。
