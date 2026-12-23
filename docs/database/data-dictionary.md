# 数据库数据字典（PostgreSQL 16）

> **通用约定**：
> - 主键统一 `id UUID PRIMARY KEY`。
> - 时间戳统一 `TIMESTAMPTZ`（UTC）。
> - 所有标注「同步实体」的表均含 `version INT NOT NULL DEFAULT 1`、`created_at`、`updated_at`、`deleted_at TIMESTAMPTZ`。
> - 归档/删除语义：核心档案与业务流水默认软删除（`deleted_at`）或归档状态（`status='archived'`），禁止级联物理清空历史成绩与考勤。

---

## 1. 用户、认证与设备

### `users`
| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | `UUID` | PK | 用户 ID |
| `email` | `VARCHAR(255)` | UNIQUE, NOT NULL | 登录邮箱（小写归一化） |
| `username` | `VARCHAR(64)` | UNIQUE, NOT NULL | 登录名 |
| `password_hash` | `TEXT` | NOT NULL | Argon2id 哈希 |
| `display_name` | `VARCHAR(100)` | NOT NULL | 教师姓名 |
| `avatar_file_id` | `UUID` | FK → `files.id`, NULL | 头像文件 |
| `is_active` | `BOOLEAN` | NOT NULL DEFAULT TRUE | 账号状态 |
| `password_changed_at` | `TIMESTAMPTZ` | NULL | 改密时间（用于失效旧会话） |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | NOT NULL | 审计时间 |

### `devices`
| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | `UUID` | PK | 设备 ID |
| `user_id` | `UUID` | FK → `users.id`, NOT NULL | 所属用户 |
| `device_identifier` | `VARCHAR(128)` | NOT NULL | 客户端唯一设备标识 |
| `platform` | `VARCHAR(16)` | NOT NULL | `web` / `android` / `ios` |
| `device_name` | `VARCHAR(128)` | NULL | 设备型号/浏览器名 |
| `app_version` | `VARCHAR(32)` | NULL | 客户端版本 |
| `is_revoked` | `BOOLEAN` | NOT NULL DEFAULT FALSE | 是否已注销/吊销 |
| `last_seen_at` | `TIMESTAMPTZ` | NOT NULL | 最近活跃时间 |
| **索引** | `UNIQUE(user_id, device_identifier)` | | |

### `refresh_tokens`
| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | `UUID` | PK | Token ID |
| `user_id` | `UUID` | FK → `users.id`, NOT NULL | 用户 |
| `device_id` | `UUID` | FK → `devices.id`, NOT NULL | 绑定设备 |
| `token_hash` | `CHAR(64)` | UNIQUE, NOT NULL | SHA-256 哈希（不存明文） |
| `token_family_id` | `UUID` | NOT NULL | 轮换家族 ID（检测重放盗用） |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL | 过期时间 |
| `revoked_at` | `TIMESTAMPTZ` | NULL | 撤销时间 |
| `replaced_by_id` | `UUID` | NULL | 轮换后的新 Token ID |
| **索引** | `IDX(user_id, device_id)`, `IDX(token_family_id)` | | |

---

## 2. Workspace 与班级管理

### `workspaces` & `workspace_members`
- `workspaces`: `id`, `name VARCHAR(120)`, `slug VARCHAR(80) UNIQUE`, `owner_id UUID FK(users)`, `plan_type VARCHAR(32) DEFAULT 'personal'`, `settings JSONB DEFAULT '{}'`, `archived_at TIMESTAMPTZ`, `created_at`, `updated_at`。
- `workspace_members`: `id`, `workspace_id UUID FK`, `user_id UUID FK`, `role VARCHAR(24)` (`owner`/`admin`/`teacher`/`viewer`), `status VARCHAR(16)` (`active`/`invited`/`disabled`), `created_at`, `updated_at`；唯一约束 `UNIQUE(workspace_id, user_id)`。

### `classes`（同步实体）
| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | `UUID` | PK | 班级 ID |
| `workspace_id` | `UUID` | FK → `workspaces.id`, NOT NULL | 所属工作空间 |
| `name` | `VARCHAR(100)` | NOT NULL | 班级名称（如“三年级2班”） |
| `grade_level` | `VARCHAR(32)` | NULL | 当前年级 |
| `enrollment_year` | `SMALLINT` | NULL | 入学年份（支持自动年级推进） |
| `seat_columns` | `SMALLINT` | NOT NULL DEFAULT 6 | 座位表列数（3–10） |
| `seat_layout` | `JSONB` | NULL | 座位网格布局 JSON |
| `status` | `VARCHAR(16)` | NOT NULL DEFAULT 'active' | `active` / `archived` |
| `version` / `created_at` / `updated_at` / `deleted_at` | | | 并发与软删 |
| **索引** | `IDX(workspace_id, status)` | | |

### `class_members` & `class_schedules`
- `class_members`: `id`, `workspace_id`, `class_id`, `user_id`, `role` (`homeroom_teacher`/`co_teacher`/`subject_teacher`/`viewer`), `can_approve_leave BOOLEAN DEFAULT FALSE`, `created_at`, `updated_at`；唯一约束 `UNIQUE(class_id, user_id)`。
- `class_schedules`（同步实体）: `id`, `workspace_id`, `class_id`, `course_id UUID NULL`, `week_day SMALLINT CHECK(1..7)`, `period SMALLINT CHECK(1..12)`, `subject VARCHAR(64)`, `teacher_name VARCHAR(64)`, `room VARCHAR(64)`, `color VARCHAR(16)`, `remark TEXT`, `version`, `created_at`, `updated_at`, `deleted_at`；唯一部分索引 `UNIQUE(class_id, week_day, period) WHERE deleted_at IS NULL`。

---

## 3. 学生管理

### `students`（同步实体）
| 字段 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | `UUID` | PK | 学生 ID |
| `workspace_id` | `UUID` | FK, NOT NULL | 工作空间 |
| `class_id` | `UUID` | FK → `classes.id`, NOT NULL | 所属班级 |
| `student_no` | `VARCHAR(32)` | NULL | 学号（同班非空唯一） |
| `name` | `VARCHAR(64)` | NOT NULL | 姓名 |
| `gender` | `VARCHAR(16)` | NULL | `male` / `female` / `other` |
| `birth_date` | `DATE` | NULL | 出生日期 |
| `group_name` | `VARCHAR(64)` | NULL | 班级分组 |
| `is_special_attention` | `BOOLEAN` | NOT NULL DEFAULT FALSE | 特殊关注标记 |
| `special_tags` | `JSONB` | NOT NULL DEFAULT '[]' | 特殊分类标签 |
| `teacher_note` | `TEXT` | NULL | 教师备注（权限受控） |
| `avatar_file_id` | `UUID` | FK → `files.id`, NULL | 头像 |
| `status` | `VARCHAR(16)` | NOT NULL DEFAULT 'active' | `active` / `transferred` / `graduated` |
| `version` / `created_at` / `updated_at` / `deleted_at` | | | |
| **索引** | `IDX(workspace_id, class_id, status)`, `UNIQUE(class_id, student_no) WHERE student_no IS NOT NULL AND deleted_at IS NULL` | | |

### `student_guardians` & `student_records`
- `student_guardians`: `id`, `workspace_id`, `student_id FK`, `name VARCHAR(64)`, `relation VARCHAR(32)`（父/母/祖父母等）, `phone VARCHAR(32)`（敏感字段）, `wechat VARCHAR(64)`, `address TEXT`（敏感字段）, `is_primary BOOLEAN DEFAULT FALSE`, `created_at`, `updated_at`, `deleted_at`。
- `student_records`: `id`, `workspace_id`, `class_id`, `student_id FK`, `category VARCHAR(32)`（成长/表扬/谈话/预警）, `title VARCHAR(120)`, `content TEXT`, `recorded_at TIMESTAMPTZ`, `created_by UUID FK(users)`, `created_at`, `updated_at`。

---

## 4. 考勤、请假、积分与综合素质评价

### `attendance_sessions`（同步实体）
- `id`, `workspace_id`, `class_id`, `course_id UUID NULL`, `session_date DATE NOT NULL`, `period_label VARCHAR(32)`（早读/第1节/下午等）, `status VARCHAR(16)` (`open`/`submitted`/`locked`), `created_by UUID`, `submitted_at TIMESTAMPTZ`, `note TEXT`, `version`, `created_at`, `updated_at`, `deleted_at`。
- 索引：`IDX(workspace_id, class_id, session_date DESC)`。

### `attendance_records`（同步实体）
- `id`, `workspace_id`, `class_id`, `session_id UUID FK`, `student_id UUID FK`, `status VARCHAR(16)` (`present`/`absent`/`late`/`leave`/`early_leave`), `leave_request_id UUID FK NULL`, `remark TEXT`, `marked_by UUID`, `marked_at TIMESTAMPTZ`, `version`, `created_at`, `updated_at`, `deleted_at`。
- 唯一约束：`UNIQUE(session_id, student_id) WHERE deleted_at IS NULL`。

### `attendance_events`（不可变修订流水）
- `id`, `workspace_id`, `attendance_record_id UUID FK`, `previous_status VARCHAR(16)`, `new_status VARCHAR(16)`, `reason TEXT`, `source VARCHAR(16)` (`online`/`offline_sync`/`conflict_resolution`), `operation_id UUID NULL`, `actor_id UUID`, `created_at TIMESTAMPTZ`。

### `leave_requests` & `leave_records`
- `leave_requests`（同步实体）: `id`, `workspace_id`, `class_id`, `student_id`, `leave_type VARCHAR(24)` (`sick`/`personal`/`official`/`other`), `start_at TIMESTAMPTZ`, `end_at TIMESTAMPTZ`, `reason TEXT`, `status VARCHAR(24)` (`pending`/`approved`/`rejected`/`returned`/`overdue`), `approved_by UUID NULL`, `approved_at TIMESTAMPTZ NULL`, `returned_at TIMESTAMPTZ NULL`, `returned_by UUID NULL`, `version`, `created_at`, `updated_at`, `deleted_at`。
- `leave_records`: 请假状态变更与销假审计轨迹（`leave_request_id`, `action`, `actor_id`, `note`, `created_at`）。

### `point_rules` & `point_records`
- `point_rules`: `id`, `workspace_id`, `class_id UUID NULL`（空表示全 Workspace 通用）, `name VARCHAR(80)`, `category VARCHAR(32)`, `default_delta INT NOT NULL`, `is_active BOOLEAN DEFAULT TRUE`, `created_at`, `updated_at`。
- `point_records`（同步实体，**流水制不可覆盖总分**）: `id`, `workspace_id`, `class_id`, `student_id`, `rule_id UUID NULL`, `delta INT NOT NULL`, `reason TEXT NOT NULL`, `is_voided BOOLEAN DEFAULT FALSE`, `void_reason TEXT NULL`, `recorded_by UUID`, `recorded_at TIMESTAMPTZ`, `version`, `created_at`, `updated_at`。
- 索引：`IDX(workspace_id, class_id, student_id, recorded_at DESC)`。

### `evaluation_dimensions`, `evaluation_rules`, `evaluation_records`
- `evaluation_dimensions`: `id`, `workspace_id`, `name VARCHAR(64)`, `weight NUMERIC(5,2)`, `sort_order INT`, `is_active BOOLEAN`。
- `evaluation_rules`: `id`, `workspace_id`, `dimension_id UUID FK`, `rule_config JSONB`（分数段/积分权重/等级映射）。
- `evaluation_records`: `id`, `workspace_id`, `class_id`, `student_id`, `term_label VARCHAR(32)`, `dimension_scores JSONB`, `total_score NUMERIC(6,2)`, `final_grade VARCHAR(16)`, `teacher_comment TEXT`, `status VARCHAR(16)` (`draft`/`published`), `evaluated_by UUID`, `created_at`, `updated_at`。

---

## 5. 教学、作业、考试、资源与家校沟通

- `courses`: `id`, `workspace_id`, `class_id`, `name`, `subject`, `teacher_id`, `term_label`, `created_at`, `updated_at`。
- `homeworks`（同步实体）: `id`, `workspace_id`, `class_id`, `course_id NULL`, `title`, `subject`, `content TEXT`, `answer_ref JSONB NULL`, `due_at TIMESTAMPTZ`, `status` (`draft`/`published`/`closed`), `created_by`, `version`, `created_at`, `updated_at`, `deleted_at`。
- `homework_submissions`: `id`, `workspace_id`, `homework_id`, `student_id`, `status` (`pending`/`submitted`/`graded`/`missing`), `score NUMERIC(6,2) NULL`, `feedback TEXT`, `ai_task_id UUID NULL`, `submitted_at`, `graded_at`, `version`, `created_at`, `updated_at`；`UNIQUE(homework_id, student_id)`。
- `exams`: `id`, `workspace_id`, `class_id`, `course_id NULL`, `title`, `subject`, `exam_type`, `exam_date DATE`, `full_score NUMERIC(6,2) DEFAULT 100`, `answer_ref JSONB NULL`, `created_by`, `created_at`, `updated_at`, `deleted_at`。
- `exam_questions`: `id`, `workspace_id`, `exam_id`, `question_no VARCHAR(24)`, `group_label VARCHAR(32)`, `content TEXT`, `standard_answer TEXT`, `full_score NUMERIC(6,2)`, `rubric JSONB`, `sort_order INT`。
- `exam_scores`: `id`, `workspace_id`, `class_id`, `exam_id`, `student_id`, `score NUMERIC(6,2)`, `full_score NUMERIC(6,2)`, `comment TEXT`, `detail_snapshot JSONB NULL`（采纳 AI 批改时的逐题快照）, `source` (`manual`/`excel_import`/`ai_adopted`), `ai_task_id UUID NULL`, `recorded_by`, `version`, `created_at`, `updated_at`；`UNIQUE(exam_id, student_id)`。
- `teaching_resources`: `id`, `workspace_id`, `class_id NULL`, `category VARCHAR(64)`, `title`, `tags JSONB`, `file_id UUID FK(files)`, `uploaded_by`, `created_at`, `updated_at`, `deleted_at`。
- `recitation_tasks` & `recitation_records` / `teacher_tasks`: 背书两级任务与教师日常待办。
- `communication_records` & `communication_followups`: 家校沟通记录（`student_id`, `channel` = `phone`/`wechat`/`in_person`/`sms`, `communicated_at`, `summary`, `result`, `ai_draft_used BOOLEAN`, `created_by`）及后续跟进项（`due_at`, `status`, `note`）。

---

## 6. AI、文件、通知、同步与审计

- `ai_providers`（Workspace 级配置）: `id`, `workspace_id`, `name`, `provider_type`, `base_url`, `api_key_encrypted BYTEA`, `model_name`, `capabilities JSONB`（`text`/`vision`/`ocr`）, `default_params JSONB`（`temperature`/`stream`/`thinking_mode`/`reasoning_limit`/`max_tokens`）, `is_active BOOLEAN`, `is_default BOOLEAN`, `created_at`, `updated_at`。
- `ai_conversations` & `ai_messages`: 对话会话与结构化消息（含 `token_usage JSONB`、`tool_calls JSONB`）。
- `ai_tasks`: `id`, `workspace_id`, `class_id NULL`, `created_by`, `task_type` (`exam_grading`/`homework_grading`/`ocr`/`lesson_plan`/`analysis`/`comment`), `idempotency_key VARCHAR(128)`, `source_type`, `source_id UUID NULL`, `student_id UUID NULL`, `status` (`pending`/`queued`/`processing`/`review_required`/`completed`/`failed`/`cancelled`), `provider_id UUID NULL`, `model_name`, `progress_payload JSONB`, `error_code`, `error_message`, `retry_count INT DEFAULT 0`, `celery_task_id`, `adopted_at TIMESTAMPTZ NULL`, `adopted_by UUID NULL`, `created_at`, `updated_at`；唯一索引 `UNIQUE(workspace_id, idempotency_key) WHERE idempotency_key IS NOT NULL`。
- `ai_task_logs` & `ai_task_results`: 任务阶段日志与结构化结果（保留 `raw_ai_output JSONB` 与 `teacher_edited_output JSONB` 双轨，严禁覆盖原始识别记录）。
- `files` & `file_relations`: `files(id, workspace_id, bucket, object_key UNIQUE, original_filename, mime_type, size_bytes, sha256, uploaded_by, created_at, deleted_at)`；`file_relations(id, workspace_id, file_id, entity_type, entity_id, role, created_at)`。
- `notifications` & `notification_devices`: 站内通知与 APNs/FCM Token 注册表。
- `sync_devices`, `sync_operations`, `sync_changes`:
  - `sync_operations`: `operation_id UUID PRIMARY KEY`, `device_id`, `user_id`, `workspace_id`, `entity_type`, `entity_id`, `operation_type`, `base_version`, `result_status` (`applied`/`duplicate`/`conflict`/`rejected`), `response_snapshot JSONB`, `created_at`。
  - `sync_changes`: `cursor BIGSERIAL PRIMARY KEY`, `workspace_id`, `class_id NULL`, `entity_type`, `entity_id`, `change_type` (`upsert`/`delete`), `entity_version INT`, `payload JSONB`, `origin_device_id UUID NULL`, `created_at`；索引 `IDX(workspace_id, cursor)`。
- `audit_logs`: `id`, `workspace_id`, `actor_id`, `device_id NULL`, `action VARCHAR(64)`, `entity_type`, `entity_id`, `before_state JSONB`, `after_state JSONB`, `request_id VARCHAR(64)`, `ip_address INET`, `created_at TIMESTAMPTZ`；索引 `IDX(workspace_id, created_at DESC)`, `IDX(entity_type, entity_id)`。
