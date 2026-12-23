# 离线考勤与跨端同步协议规范（Sync Protocol v1.0）

> **协议版本**：`1.0`（请求头 `X-Sync-Protocol-Version: 1.0`）  
> **适用端**：Android 原生（Room + WorkManager）与 iOS 原生（SwiftData + BackgroundTasks）独立实现 Sync Engine，通过**同一套服务端接口与协议测试套件**保证行为完全一致。  
> **核心保证**：断网可完整执行考勤点名 → 本地单事务落库 + Outbox → App 崩溃/重启不丢 → 网络恢复/回前台/手动触发自动同步 → 幂等不重复 → 冲突不静默覆盖 → 人工可解决。

---

## 1. 移动端本地数据模型

Android（Room）与 iOS（SwiftData）均维护以下逻辑表（全部按 `user_id` + `workspace_id` 隔离，支持账号切换与设备注销清理）：

1. `local_classes`：已授权班级缓存（含 `version`, `updated_at`, `deleted_at`）。
2. `local_students`：班级学生花名册缓存（含学号、姓名、分组、特殊标记、不含无需离线暴露的敏感家庭详情）。
3. `local_schedules`：课表缓存，辅助快速创建对应节次的考勤会话。
4. `local_attendance_sessions`：本地考勤会话（含 `sync_state`: `synced`/`pending`/`conflict`/`failed`, `server_version`）。
5. `local_attendance_records`：本地逐生考勤记录（同含 `sync_state`, `server_version`, `local_updated_at`）。
6. `outbox_operations`：离线待同步操作队列。
7. `sync_cursors`：按 `(user_id, workspace_id, device_id)` 记录服务端最后拉取成功的 `last_cursor`（BIGINT）。
8. `sync_conflicts`：待教师人工裁决的冲突快照（保存 `local_payload`、`server_payload`、`conflict_type`、`resolution_options`）。

*(P4 阶段按同一模式平滑扩展 `local_leave_requests`、`local_point_records`、`local_tasks`。)*

---

## 2. Outbox 操作模型与状态机

### 2.1 Outbox 字段定义
| 字段 | 类型 | 说明 |
|---|---|---|
| `operation_id` | `UUID` | 客户端生成的全局唯一操作 ID（幂等键） |
| `device_id` | `UUID` | 当前设备 ID |
| `user_id` | `UUID` | 当前操作用户 ID |
| `workspace_id` | `UUID` | 所属工作空间 ID |
| `class_id` | `UUID` | 所属班级 ID |
| `priority` | `INT` | 优先级（考勤会话/记录 = `10` 高优；普通记录 = `50`） |
| `entity_type` | `TEXT` | `attendance_session` / `attendance_record` / `leave_request` 等 |
| `entity_id` | `UUID` | 目标实体 UUID（离线新建时客户端生成） |
| `operation_type` | `TEXT` | `create` / `update` / `submit` / `delete` |
| `payload` | `JSON` | 业务变更内容 |
| `base_version` | `INT` | 本地修改所基于的服务端版本（新建为 `0`） |
| `status` | `TEXT` | `pending` → `syncing` → `synced` / `conflict` / `failed` |
| `retry_count` | `INT` | 已重试次数 |
| `next_retry_at` | `TIMESTAMPTZ` | 指数退避下次重试时间 |
| `last_error` | `TEXT` | 最近一次失败原因 |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | 本地记录时间 |

### 2.2 本地事务一致性硬约束
- 执行离线点名或提交考勤时，**写入业务表（`local_attendance_*`）与写入 `outbox_operations` 必须在同一个本地数据库事务中原子提交**。
- App 启动恢复时，若发现上次异常崩溃遗留 `status='syncing'` 的 Outbox 条目，必须自动重置为 `pending` 重新调度。

---

## 3. 服务端同步接口契约

### 3.1 `POST /api/v1/sync/push`（批量推送，按优先级与 `created_at` 有序）
**请求体**：
```json
{
  "protocol_version": "1.0",
  "device_id": "uuid",
  "workspace_id": "uuid",
  "operations": [
    {
      "operation_id": "uuid",
      "class_id": "uuid",
      "entity_type": "attendance_record",
      "entity_id": "uuid",
      "operation_type": "update",
      "base_version": 2,
      "payload": {
        "session_id": "uuid",
        "student_id": "uuid",
        "status": "late",
        "remark": "迟到5分钟",
        "marked_at": "2026-12-15T00:15:00Z"
      }
    }
  ]
}
```
**响应体**（逐条返回确定性结果，单条冲突不阻断同批其他无依赖操作）：
```json
{
  "code": "OK",
  "data": {
    "server_time": "2026-12-15T00:20:00Z",
    "results": [
      {
        "operation_id": "uuid",
        "status": "applied",
        "entity_version": 3,
        "conflict": null,
        "error": null
      }
    ]
  }
}
```
`results[].status` 枚举：`applied`（已生效）、`duplicate`（幂等命中，返回原处理结果）、`conflict`（产生冲突，附带 `conflict` 详情）、`rejected`（权限不足/校验非法/设备失效）。

### 3.2 `GET /api/v1/sync/pull`（增量拉取）
- **查询参数**：`workspace_id`、`cursor`（默认 `0`）、`limit`（默认 `200`，最大 `500`）、可选 `class_ids`。
- **游标机制**：严格使用服务端单调递增 `sync_changes.cursor (BIGSERIAL)`，**绝不依赖客户端时钟或 `updated_at`**。
- **权限过滤**：服务端仅返回当前用户在 `workspace_id` 下**当前仍有权访问**的班级变更；若用户被移出某班级，额外下发一条 `class_access_revoked` 控制事件，指示客户端清理该班本地缓存。
- **响应体**：`{ "changes": [...], "next_cursor": 1042, "has_more": false, "server_time": "..." }`。

### 3.3 `GET /api/v1/sync/status`
- 返回服务端最新 `head_cursor`、当前设备状态（有效/已吊销）、未解决冲突数量、协议兼容信息。

### 3.4 `POST /api/v1/sync/resolve-conflict`
- **请求体**：`{ "conflict_id": "uuid", "operation_id": "uuid", "strategy": "keep_server" | "apply_client_as_new_revision" | "manual_merge", "merged_payload": {} }`。
- **考勤特殊规则**：选择 `apply_client_as_new_revision` 或 `manual_merge` 时，服务端校验 `expected_server_version` 后递增 `version` 并写入一条新的 `attendance_events(source='conflict_resolution')`，**完整保留冲突前后的操作历史，严禁抹除历史痕迹**。

---

## 4. 冲突分类与处理矩阵（8 类冲突）

| 冲突类型 | 触发条件 | 服务端行为 | 客户端行为 |
|---|---|---|---|
| 1. `DUPLICATE_OPERATION` | `operation_id` 已在 `sync_operations` 存在 | 返回 `duplicate` + 原始结果快照 | 标记本地 Outbox 为 `synced` |
| 2. `VERSION_CONFLICT` | `base_version != server.version`（如两台设备改同一学生考勤） | 返回 `conflict` + 服务端最新快照与修订人 | 写入 `sync_conflicts`，UI 醒目提示人工处理 |
| 3. `ENTITY_DELETED` | 目标实体（如会话/学生）已在服务端软删 | 返回 `conflict(ENTITY_DELETED)` | 展示删除提示，允许放弃本地改动或转存备注 |
| 4. `SESSION_LOCKED` | 考勤会话已在服务端关闭/锁定 | 返回 `conflict(SESSION_LOCKED)` | 提示会话已锁定，需管理员解锁或放弃 |
| 5. `PERMISSION_CHANGED` | 用户角色降级（如变为 `viewer`） | 返回 `rejected(PERMISSION_DENIED)` | 暂停该类操作，提示权限变更并保留本地草稿供导出 |
| 6. `CLASS_MEMBER_REMOVED` | 用户已被移出该班级 | 返回 `rejected(CLASS_ACCESS_DENIED)` | 提示已移出班级，清理该班敏感缓存（保留未同步摘要提示） |
| 7. `DEVICE_REVOKED` | 设备已被远程注销 | 返回 `401 SYNC_DEVICE_REVOKED` | 停止同步、强制登出、按安全策略清理本地敏感库 |
| 8. `ACCOUNT_SWITCHED` | 本地 Outbox 的 `user_id` 与当前登录用户不符 | 客户端发送前即拦截 | 严格隔离各账号本地数据，注销/切换前提示存在未同步数据 |

---

## 5. 重试策略、后台限制与触发机制

1. **触发时机（组合拳保证最终一致）**：
   - 离线写入提交后若在线立即触发；
   - 系统网络从断开恢复为可用时触发（Android `ConnectivityManager` / iOS `NWPathMonitor`）；
   - App 启动及每次回到前台（`onStart` / `scenePhase == .active`）补偿检查；
   - 用户在同步状态栏点击「立即同步」；
   - 后台机会性调度：Android `WorkManager`（`NetworkType.CONNECTED` + 指数退避）与 iOS `BGAppRefreshTask` / `BGProcessingTask`。
2. **严守平台后台限制**：不假设 App 被强杀后后台任务准时执行；每次同步单批上限 50 条操作，网络超时/5xx 采用指数退避（`5s → 15s → 45s → 120s → 300s`，带随机抖动），达到 5 次转 `failed` 并提示用户手动重试。
3. **协议测试对齐**：`tests/sync-conformance/` 定义 20 项离线专项场景标准用例，Android、iOS 与后端三方均须通过。
