# 数据库实体关系设计（ERD）与数据隔离模型

> **数据库引擎**：PostgreSQL 16  
> **主键规范**：全表使用 `UUID`（应用层或 `gen_random_uuid()` 生成，移动端离线创建支持客户端生成 UUIDv7/UUIDv4，避免自增主键冲突）  
> **时间规范**：所有时间戳统一使用 `TIMESTAMPTZ`（UTC 存储，客户端按本地时区展示）  
> **隔离原则**：所有核心业务表必须归属 `workspace_id`，班级维度的业务表同时归属 `class_id`；服务端所有查询与写入强制带入经认证上下文校验后的 `workspace_id` 与授权 `class_id` 列表。

---

## 1. 核心域实体关系图（ER Diagram）

```mermaid
erDiagram
    users ||--o{ refresh_tokens : has
    users ||--o{ devices : owns
    users ||--o{ workspace_members : joins
    workspaces ||--o{ workspace_members : contains

    workspaces ||--o{ classes : owns
    classes ||--o{ class_members : authorizes
    users ||--o{ class_members : assigned_to
    classes ||--o{ class_schedules : schedules
    classes ||--o{ students : enrolls

    students ||--o{ student_guardians : has
    students ||--o{ student_records : tracks

    classes ||--o{ attendance_sessions : conducts
    attendance_sessions ||--o{ attendance_records : contains
    students ||--o{ attendance_records : marked_in
    attendance_records ||--o{ attendance_events : audits

    classes ||--o{ leave_requests : manages
    students ||--o{ leave_requests : submits
    leave_requests ||--o{ leave_records : logs
    leave_requests ||--o{ attendance_records : links

    workspaces ||--o{ point_rules : defines
    classes ||--o{ point_records : records
    students ||--o{ point_records : earns_or_loses
    point_rules ||--o{ point_records : applies

    workspaces ||--o{ evaluation_dimensions : defines
    evaluation_dimensions ||--o{ evaluation_rules : configures
    classes ||--o{ evaluation_records : evaluates
    students ||--o{ evaluation_records : receives

    classes ||--o{ courses : offers
    classes ||--o{ homeworks : assigns
    homeworks ||--o{ homework_submissions : collects
    students ||--o{ homework_submissions : submits

    classes ||--o{ exams : holds
    exams ||--o{ exam_questions : contains
    exams ||--o{ exam_scores : scores
    students ||--o{ exam_scores : achieves
    classes ||--o{ teaching_resources : stores

    classes ||--o{ communication_records : logs
    students ||--o{ communication_records : concerns
    communication_records ||--o{ communication_followups : follows_up

    workspaces ||--o{ ai_conversations : scopes
    ai_conversations ||--o{ ai_messages : contains
    workspaces ||--o{ ai_tasks : runs
    ai_tasks ||--o{ ai_task_logs : logs
    ai_tasks ||--o{ ai_task_results : produces

    workspaces ||--o{ files : stores
    files ||--o{ file_relations : attaches

    users ||--o{ notifications : receives
    users ||--o{ notification_devices : registers

    users ||--o{ sync_devices : syncs_via
    sync_devices ||--o{ sync_operations : pushes
    workspaces ||--o{ sync_changes : emits

    workspaces ||--o{ audit_logs : audits
```

---

## 2. 多租户与班级数据隔离模型

1. **Workspace 边界**：
   - `workspaces` 代表个人教师空间或小型教师团队空间。
   - 用户注册或首次初始化时自动创建个人默认 Workspace（`role = owner`），亦可被邀请加入多个团队 Workspace。
2. **Class 授权边界**：
   - 每个班级归属唯一 `workspace_id`。
   - `class_members` 定义教师在具体班级中的角色（`homeroom_teacher` / `co_teacher` / `subject_teacher` / `viewer`）。
   - Workspace `owner` 与 `admin` 默认拥有本 Workspace 下所有班级的管理权限；`teacher` 与 `viewer` 仅能访问 `class_members` 中显式授权的班级。
3. **并发控制与同步字段**：
   - 所有支持移动端离线编辑或多人并发编辑的实体（`classes`, `students`, `attendance_sessions`, `attendance_records`, `leave_requests`, `point_records`, `exam_scores`, `homeworks`, `homework_submissions`）均包含：
     - `version INTEGER NOT NULL DEFAULT 1`（每次业务更新递增，用于乐观锁与同步冲突检测）
     - `deleted_at TIMESTAMPTZ NULL`（软删除时间戳，保障离线同步删除语义与审计可恢复）
     - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
     - `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`
4. **防越权约束**：
   - 严禁仅通过客户端传入的 `class_id` 或 `student_id` 跳过 `workspace_id` 过滤。
   - 跨表引用（如为某学生录入考勤/成绩/积分）必须在 Service 层校验 `student.class_id == target_class_id` 且 `student.workspace_id == current_workspace_id`。
