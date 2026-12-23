# TeacherCopilot-AI 产品业务拆解与模块设计

> **阶段**：P0  
> **日期**：2026-12-15  
> **设计原则**：以真实中小学教师/班主任工作流为核心，Web 端主攻复杂管理、数据分析与内容编辑；Android/iOS 原生端主攻随身记录、离线考勤、拍照上传、语音与通知；AI 负责辅助生成与判题，正式业务数据与统计指标由确定性程序和教师确认把关。

---

## 1. 业务域与后端模块划分 (`server/app/modules/`)

每个业务模块严格遵循 `models.py / schemas.py / repository.py / service.py / permissions.py / router.py / tests/` 七层职责分离，禁止跨模块绕过 Service 直接写他模块数据表。

| 模块 | 核心职责 | 核心实体 | 交付阶段 |
|---|---|---|---|
| `auth` | 登录、注册/管理员初始化、Access/Refresh Token 轮换与撤销、改密、设备会话管理 | `users`, `refresh_tokens`, `devices` | P1 |
| `user` | 教师个人信息、头像、个人偏好（主题/通知） | `users` | P1 |
| `workspace` | 个人/小团队工作空间创建、成员邀请、角色管理 | `workspaces`, `workspace_members` | P1–P2 |
| `class_management` | 多班级 CRUD/归档、教师班级授权、学生分组、座位表、课程表 | `classes`, `class_members`, `class_schedules`, `class_seats` | P2 |
| `student` | 学生档案、多监护人联系信息、特殊关注标记、成长记录、个体画像聚合 | `students`, `student_guardians`, `student_records` | P2 |
| `attendance` | 考勤会话（日期/时段/课程）、批量点名（正常/缺勤/迟到/请假/早退）、修订事件流、统计 | `attendance_sessions`, `attendance_records`, `attendance_events` | P2（在线）/ P3（离线） |
| `leave` | 请假登记、请假条图片、审批/确认状态、销假、逾期提醒、与考勤联动 | `leave_requests`, `leave_records` | P2 |
| `points` | 积分规则配置、正/负积分流水（不可覆盖）、排行榜与汇总统计 | `point_rules`, `point_records` | P2 |
| `grade` | 考试管理、成绩录入/导入导出、确定性统计（均分/及格率/优秀率/进退趋势） | `courses`, `exams`, `exam_scores` | P2（基础）/ P4（分析） |
| `homework` | 两级作业任务与学生提交/批改状态、参考答案、未交提醒 | `homeworks`, `homework_submissions` | P4 |
| `exam` | 试卷归档、试题结构、标准答案 `answer_ref`、关联教学资源 | `exams`, `exam_questions` | P4 |
| `teaching` | 教学计划、教学资源分类/上传/标签/搜索、背书任务与记录、班级待办任务 | `teaching_resources`, `recitation_tasks`, `recitation_records`, `teacher_tasks` | P4 |
| `evaluation` | 可配置综合素质评价维度与规则、阶段/学期评价、教师评语与导出 | `evaluation_dimensions`, `evaluation_rules`, `evaluation_records` | P4 |
| `communication` | 家校沟通记录（方式/内容/结果）、后续跟进事项、AI 沟通草稿（须确认） | `communication_records`, `communication_followups` | P4 |
| `file` | MinIO 私有文件上传校验（大小/格式/HEIC 拦截）、元数据、业务关联、鉴权下载/预览 | `files`, `file_relations` | P1–P2 |
| `notification` | 站内通知、未读状态、APNs/FCM 推送设备注册、考勤/请假/AI 任务通知 | `notifications`, `notification_devices` | P5–P6 |
| `audit` | 敏感操作（成绩修改、考勤修订、学生删除、权限变更、AI 采纳、文件访问）审计日志 | `audit_logs` | P1 起持续接入 |
| `sync` | 移动端离线 Outbox Push、增量游标 Pull、幂等去重、冲突检测与人工解决 | `sync_devices`, `sync_operations`, `sync_changes` | P3 |
| `ai` | 多供应商模型配置、会话与消息、持久化异步任务、试卷批改工作流、Skills & Tools | `ai_conversations`, `ai_messages`, `ai_tasks`, `ai_task_logs`, `ai_task_results` | P5 |

---

## 2. 角色与权限矩阵

系统采用 **Workspace 级角色 + 班级级授权（Class Member）** 双层模型，服务端严格 Fail-Closed：

| 权限能力 | Workspace `owner` | Workspace `admin` | Workspace `teacher` | Workspace `viewer` |
|---|---|---|---|---|
| 管理 Workspace 成员与角色 | 允许 | 允许（不可降级 owner） | 拒绝 | 拒绝 |
| 配置 AI 模型供应商与全局开关 | 允许 | 允许 | 拒绝（只读可用模型） | 拒绝 |
| 创建/归档班级 | 允许 | 允许 | 允许（自动成为该班班主任/负责人） | 拒绝 |
| 访问某班级数据 | 允许（全 Workspace） | 允许（全 Workspace） | **仅限已授权班级** | **仅限已授权班级（只读）** |
| 编辑学生敏感档案（监护人电话/家庭住址） | 允许 | 允许 | 仅该班 `homeroom_teacher` / `co_teacher` | 拒绝（脱敏或隐藏） |
| 点名考勤与修订 | 允许 | 允许 | 已授权班级允许 | 拒绝 |
| 审批/确认请假与销假 | 允许 | 允许 | 仅该班 `homeroom_teacher`（可配置） | 拒绝 |
| 录入/修改成绩与采纳 AI 批改结果 | 允许 | 允许 | 已授权班级允许 | 拒绝 |
| 查看审计日志 | 允许 | 允许 | 仅本人操作记录 | 拒绝 |

> **关键约束**：普通任课教师（`subject_teacher`）默认不具备跨班查看权与全班请假审批权；任何请求携带无权或不存在的 `workspace_id` / `class_id` 时一律返回 `403 FORBIDDEN` 或 `404 NOT_FOUND`，严禁回退默认班级。

---

## 3. 三端功能边界与协同分工

### 3.1 Web 端（复杂管理、大数据表格与深度编辑）
- **核心场景**：多班级全景看板、Excel 批量导入导出（学生花名册/成绩单/评价表）、课程表与座位表可视化编排、成绩分布与趋势 ECharts 图表分析、综合素质评价规则配置、AI 教案/试卷长文档编辑、AI 批改逐题明细并排复核、Workspace 成员与模型供应商配置、离线冲突集中排查。

### 3.2 Android / iOS 原生端（随身高频操作、拍照语音与离线能力）
统一 **5 大底部导航入口**：
1. **工作台（Dashboard）**：今日课程、一键开始点名、待处理请假、同步状态总览横幅、待办提醒、最近 AI 任务。
2. **班级（Classes）**：班级切换、学生快速检索与拨打/记录家校沟通、**离线点名考勤（核心高频）**、快速登记请假/销假（拍照传请假条）、课堂一键加减积分、作业/背书完成打卡。
3. **AI 助理（AI Assistant）**：拍照上传试卷/作业发起 AI 批改、查看批改进度与低置信度复核、语音输入生成家校沟通草稿/评语/周报。
4. **任务（Tasks）**：待办事项、作业/背书截止提醒、AI 异步任务进度列表、**离线同步队列与冲突处理中心**。
5. **我的（Profile / Settings）**：个人资料、Workspace 切换、离线缓存与手动同步、设备管理、通知设置、外观主题（跟随系统/浅色/深色）。

### 3.3 AI 能力边界（严格 Human-in-the-Loop）
- **AI 可以做**：生成教案/课件大纲/试题/周报/评语/家校沟通草稿；OCR 识别与逐题辅助判分（附 0–100 置信度）；基于程序计算出的统计结果生成自然语言学情解读。
- **AI 绝对不可以做**：
  - 不得自行计算正式均分、及格率、排名或总积分（必须由后端确定性代码计算）。
  - 不得绕过 Service 层直接查询或修改 PostgreSQL。
  - 不得未经教师点击「确认/采纳」直接写入正式成绩、考勤、积分或发送家长消息。

---

## 4. 核心业务闭环流程

### 4.1 离线考勤与请假联动闭环
1. 教师在手机进入班级 → 选择日期与时段 → 创建考勤会话（若当日有已确认请假学生，本地自动预标为 `leave` 并关联 `leave_request_id`）。
2. 默认全员出勤，教师单手快速点击缺勤/迟到/早退/请假学生并可填备注。
3. 点击提交 → 本地数据库**同一事务**写入 `local_attendance_sessions`、`local_attendance_records` 与 `outbox_operations`。
4. 联网后 Sync Engine 自动 Push → 服务端校验权限、幂等与版本 → 落库并写入 `attendance_events` 修订历史 → 生成 `sync_changes` 增量事件供 Web 与另一移动端 Pull 同步。

### 4.2 AI 试卷批改闭环
1. 教师选择试卷/作业（自动带出已存 `answer_ref`）→ 拍照/选图或复用已有学生答卷图 → 提交批改任务。
2. 后端校验图片格式（拦截 HEIC）与大小 → 存入 MinIO 私有桶 → 创建持久化 `ai_tasks(status='queued')` → 投递 Celery。
3. Worker 预处理图片 →（可选）PaddleOCR 提取版面与文字 → 调用 LLM Provider（流式 + 空闲超时 + 思考模式控制 + JSON 容错）→ 落库 `ai_task_results` 并将任务置为 `review_required`。
4. 教师在 Web/移动端按置信度从低到高复核、人工修改分值与评语 → 点击「采纳」→ 事务性写入 `exam_scores`（幂等防重复写入）并留存 `detail_snapshot` 与 `audit_logs`。
