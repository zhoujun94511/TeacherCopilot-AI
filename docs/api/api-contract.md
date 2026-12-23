# TeacherCopilot-AI REST API 契约规范（`/api/v1`）

> **契约真相源**：FastAPI 自动生成的 OpenAPI 3.1 文档（导出并版本化至 `packages/api-contracts/openapi.json`）。  
> **版本前缀**：`/api/v1`  
> **安全边界**：除 `/auth/login`、`/auth/register`（若开放）、`/auth/refresh`、`/health` 外，所有接口必须携带 `Authorization: Bearer <access_token>`，并由服务端根据认证上下文与成员关系执行 Fail-Closed 权限校验。

---

## 1. 统一请求头与响应结构

### 1.1 标准请求头
- `Authorization: Bearer <access_token>`
- `X-Workspace-Id: <uuid>`（所有 Workspace 域接口必填；缺失或无权返回 `400`/`403`，**绝不回退默认空间**）
- `X-Device-Id: <uuid>`（移动端同步及设备绑定接口必填）
- `X-Request-Id: <uuid>`（可选，服务端若未收到则自动生成并在响应头回传）
- `Idempotency-Key: <string>`（创建型/采纳型/提交型高价值写接口支持）
- `X-Sync-Protocol-Version: 1.0`（同步接口必填）

### 1.2 统一成功响应
```json
{
  "code": "OK",
  "message": "success",
  "data": {},
  "request_id": "req_01J..."
}
```

### 1.3 统一分页响应
```json
{
  "code": "OK",
  "message": "success",
  "data": {
    "items": [],
    "pagination": {
      "page": 1,
      "page_size": 20,
      "total": 128,
      "has_more": true
    }
  },
  "request_id": "req_01J..."
}
```

### 1.4 统一错误响应与错误码规范
```json
{
  "code": "CLASS_ACCESS_DENIED",
  "message": "您没有该班级的访问权限",
  "details": {
    "class_id": "..."
  },
  "request_id": "req_01J..."
}
```

核心错误码（统一维护于 `packages/shared-schemas/error-codes.json`）：
- `AUTH_INVALID_CREDENTIALS` (401)、`AUTH_TOKEN_EXPIRED` (401)、`AUTH_TOKEN_REVOKED` (401)、`AUTH_RATE_LIMITED` (429)
- `WORKSPACE_ACCESS_DENIED` (403)、`CLASS_ACCESS_DENIED` (403)、`PERMISSION_DENIED` (403)
- `RESOURCE_NOT_FOUND` (404)、`VALIDATION_ERROR` (422)、`VERSION_CONFLICT` (409)、`IDEMPOTENCY_CONFLICT` (409)
- `SYNC_PROTOCOL_UNSUPPORTED` (426)、`SYNC_DEVICE_REVOKED` (401)、`SYNC_CONFLICT_REQUIRED` (409)
- `FILE_TYPE_NOT_ALLOWED` (400，含 HEIC 明确引导)、`FILE_TOO_LARGE` (413)
- `AI_PROVIDER_NOT_CONFIGURED` (400)、`AI_TASK_ALREADY_ADOPTED` (409)、`AI_UPSTREAM_TIMEOUT` (504)

---

## 2. 核心接口模块规划

| 模块 | 代表性端点 | 关键约束 |
|---|---|---|
| `health` | `GET /api/v1/health`, `GET /api/v1/health/ready` | 检查 PG/Redis/MinIO 连通性 |
| `auth` | `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `PUT /auth/password`, `GET /auth/devices`, `DELETE /auth/devices/{id}` | Refresh Token 轮换与家族盗用检测；改密撤销其他设备会话 |
| `users` | `GET /users/me`, `PATCH /users/me` | 更新教师姓名/头像/主题偏好 |
| `workspaces` | `GET/POST /workspaces`, `GET/PATCH /workspaces/{id}`, `GET/POST/PATCH/DELETE /workspaces/{id}/members` | Workspace 角色与成员管理 |
| `classes` | `GET/POST /classes`, `GET/PATCH/DELETE /classes/{id}`, `POST /classes/{id}/archive`, `GET/PUT /classes/{id}/members`, `GET/PUT /classes/{id}/seats`, `GET/PUT /classes/{id}/schedules` | 班主任/任课教师授权管理；座位表与课表 |
| `students` | `GET/POST /classes/{cid}/students`, `GET/PATCH/DELETE /students/{id}`, `POST /classes/{cid}/students/import`, `GET /classes/{cid}/students/export`, `GET /students/{id}/profile`, `GET/POST /students/{id}/guardians`, `GET/POST /students/{id}/records` | 监护人电话与住址按权限脱敏或拒绝 |
| `attendance` | `GET/POST /classes/{cid}/attendance/sessions`, `GET/PUT /attendance/sessions/{sid}/records`, `POST /attendance/sessions/{sid}/submit`, `GET /attendance/records/{rid}/events`, `GET /classes/{cid}/attendance/stats` | 修订留痕，关联已审批请假 |
| `leave` | `GET/POST /classes/{cid}/leaves`, `POST /leaves/{id}/approve`, `POST /leaves/{id}/reject`, `POST /leaves/{id}/return`, `GET /classes/{cid}/leaves/overdue` | 仅授权审批人可审批/销假 |
| `points` | `GET/POST/PATCH /point-rules`, `GET/POST /classes/{cid}/points`, `POST /points/{id}/void`, `GET /classes/{cid}/points/leaderboard` | 流水记账，冲正作废不覆盖历史 |
| `evaluation` | `GET/POST /evaluation-dimensions`, `GET/POST /classes/{cid}/evaluations`, `POST /classes/{cid}/evaluations/calculate`, `PATCH /evaluations/{id}`, `GET /classes/{cid}/evaluations/export` | 指标由确定性程序计算 |
| `courses` & `grades` | `GET/POST /classes/{cid}/courses`, `GET/POST /classes/{cid}/exams`, `GET/PUT /exams/{eid}/scores`, `POST /exams/{eid}/scores/import`, `GET /exams/{eid}/scores/export`, `GET /classes/{cid}/grades/analytics` | 均分/及格率/优秀率/趋势均程序计算 |
| `homeworks` | `GET/POST /classes/{cid}/homeworks`, `GET/PUT /homeworks/{hid}/submissions`, `PUT /homeworks/{hid}/answer-ref` | 两级结构 + 参考答案复用 |
| `resources` | `GET/POST/DELETE /resources`, `GET /resources/{id}/download` | 走 `files` 私有鉴权 |
| `communication` | `GET/POST/PATCH /classes/{cid}/communications`, `POST /communications/{id}/followups` | AI 草稿须经教师确认保存 |
| `files` | `POST /files/upload`, `GET /files/{id}/meta`, `GET /files/{id}/content`（或短期预签名 URL） | 强制校验权限、MIME/魔数与大小 |
| `ai` | `GET/POST/PATCH/DELETE /ai/providers`, `POST /ai/providers/{id}/test`, `POST /ai/tasks`, `POST /ai/tasks/batch`, `GET /ai/tasks`, `GET /ai/tasks/{id}`, `POST /ai/tasks/{id}/cancel`, `POST /ai/tasks/{id}/retry`, `POST /ai/tasks/{id}/review`, `POST /ai/tasks/{id}/adopt`, `POST /ai/conversations/{id}/messages` | 全程异步持久化，采纳接口幂等防重复入成绩 |
| `notifications` | `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/devices` | 站内未读 + APNs/FCM Token 注册 |
| `sync` | `POST /sync/push`, `GET /sync/pull`, `GET /sync/status`, `POST /sync/resolve-conflict` | 详见 [sync-protocol.md](../sync/sync-protocol.md) |

---

## 3. 三端契约同步与兼容性治理

1. **导出流程**：后端 CI/本地脚本执行 `python -m app.scripts.export_openapi` → 生成 `packages/api-contracts/openapi.json`。
2. **三端消费**：
   - **Web**：`openapi-typescript` 生成 `apps/web/src/api/types/generated.ts`。
   - **Android / iOS**：通过 `scripts/verify-api-contracts.py` 校验共享枚举（`packages/shared-schemas/`）与 Kotlin/Swift 模型字段一致性，避免三端手工漂移。
3. **演进规则**：新增字段必须可选或带默认值；删除/重命名字段需升级 API 版本或经历弃用公告期。
