# 安全、权限与未成年人数据保护设计

> **核心底线**：服务端 Fail-Closed 授权、密码与凭据零明文存储、私有文件强鉴权、未成年人数据最小化与全链路审计。

---

## 1. 认证与会话安全

1. **密码安全**：
   - 使用 **Argon2id**（`argon2-cffi`）进行密码哈希，强制最小密码强度策略（≥ 8 位且包含字母与数字）。
   - 生产初始化禁止写死默认弱密码（如 `admin123`）；首次部署通过 CLI 交互或环境变量一次性引导创建管理员。
   - 修改密码后更新 `users.password_changed_at`，立即吊销该用户除当前设备外的全部 Refresh Token。
2. **双 Token 轮换机制**：
   - **Access Token (JWT)**：短期有效（默认 **15 分钟**），含 `sub` (`user_id`)、`device_id`、`iat`、`exp`、`jti`，采用强随机签名密钥（HS256 或 RS256）。
   - **Refresh Token**：有效 **30 天**，数据库仅存 **SHA-256 哈希**，绑定 `device_id` 与 `token_family_id`。每次刷新严格轮换（旧 Token 标记 `replaced_by_id` 并失效）；若检测到已轮换的旧 Token 被重放，立即吊销整个 `token_family_id` 强制重新登录。
3. **登录限流与异常防护**：
   - 基于 Redis 对 IP + 用户名实施滑动窗口登录限流（如 15 分钟内连续失败 5 次触发退避锁定），记录安全审计事件。
4. **客户端凭据保护**：
   - **Android**：使用 `Android Keystore`（`SecureTokenStore.kt`，AES-256-GCM）加密保护 Token 与本地敏感配置；禁止明文存 SharedPreferences。
   - **iOS**：使用 `Keychain Services`（`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`）存储 Access/Refresh Token 与设备密钥；禁止存 `UserDefaults`。
   - **Web**：Refresh Token 优先使用 `HttpOnly + Secure + SameSite=Lax` Cookie 或严格内存态 Access Token 配合受控刷新，防范 XSS 窃取。

---

## 2. Fail-Closed 权限模型

- **双层校验**：
  1. 校验当前用户是否为目标 `workspace_id` 的 `active` 成员（否则 `403 WORKSPACE_ACCESS_DENIED`）。
  2. 涉及班级或学生接口时，校验用户角色（`owner`/`admin` 全空间通行；`teacher`/`viewer` 必须存在对应 `class_members` 记录，且操作动作匹配角色能力，否则 `403 CLASS_ACCESS_DENIED`）。
- **禁止静默回退**：任何无效、缺失或无权的 `workspace_id`/`class_id` 必须直接拒绝，绝不回退到默认班级。
- **对象级防越权（IDOR 防护）**：所有按 `student_id` / `file_id` / `task_id` / `session_id` 查询的接口，必须在 SQL 条件中联带 `workspace_id` 及授权 `class_id` 集合。

---

## 3. 数据安全与私有文件访问控制

1. **数据库与查询安全**：全链路使用 SQLAlchemy 2.x 参数化查询，杜绝 SQL 注入；PostgreSQL、Redis、MinIO 仅暴露于 Docker 内网，**绝不直接暴露公网端口**。
2. **MinIO 私有文件鉴权**：
   - 所有桶设为私有（Private），禁止公网匿名读。
   - 上传文件强制校验 MIME 类型、文件头魔数（Magic Bytes）、扩展名白名单与体积上限，生成随机 UUID `object_key`（防止路径穿越与文件名枚举）。
   - 下载/预览必须经后端鉴权接口校验 `files.workspace_id` 与关联实体班级权限后，签发**极短期预签名 URL（默认 5 分钟）**或由后端流式代理返回。
3. **AI 供应商密钥保护**：`ai_providers.api_key_encrypted` 由 `server/app/core/crypto.py` 使用服务端主密钥（`APP_ENCRYPTION_KEY`，AES-256-GCM / Fernet）加密落库；接口展示一律脱敏掩码（如 `sk-a****9f2c`），日志中间件自动过滤 `Authorization`、`api_key`、`password`、`phone` 等敏感字段。
4. **敏感接口 AES-256-GCM 传输加解密与可配置接口白名单**：
   - **密钥协商（`POST /api/v1/security/handshake`）**：Web（WebCrypto）、Android（`KeyAgreement("ECDH")`）、iOS（`CryptoKit.P256`）通过 **ECDH P-256 + RFC 5869 HKDF-SHA256**（`info = teachercopilot-aes-transport-v1`）动态派生 256 位会话密钥（会话密钥本身不经网络明文传输，TTL 2 小时）；纯 HTTP 局域网浏览器在 `window.crypto.subtle` 不可用时自动降级 `compat` 协商模式配合零依赖纯 TS AES-256-GCM。
   - **传输信封与自动重握手**：敏感写接口（`POST`/`PUT`/`PATCH`）携带 `X-TC-Encrypted: aes-256-gcm-v1`、`X-TC-Key-Id`、`X-TC-Accept-Encrypted: aes-256-gcm-v1`，载荷封装为 `{"alg":"AES-256-GCM","v":"aes-256-gcm-v1","iv":"<12B>","ct":"<ciphertext||16B tag>"}`；服务端中间件（`server/app/core/aes_transport.py`）仅加解密 `application/json`（不干扰 SSE 流与二进制上传下载）；密钥过期返回 HTTP `428 / AES_KEY_EXPIRED`，四端客户端自动重新握手并重试一次。
   - **接口白名单配置（高优先级放行）**：支持通过 `.env`（`AES_TRANSPORT_ENABLED`、`AES_TRANSPORT_ENFORCE_REQUIRED`、`AES_TRANSPORT_WHITELIST_PATHS`、`AES_TRANSPORT_ENCRYPTED_PATHS`）及管理员接口 `GET/PUT /api/v1/security/aes-whitelist`（Web 设置页可视化面板，写入 `security.aes_whitelist_update` 审计日志）配置通配符路径规则；健康检查、握手接口与策略接口内置为不可移除白名单防止误配置锁死。
5. **移动端注销与本地清理**：用户主动退出登录或设备被远程吊销时，强制清理本地 Keychain/Keystore 凭据，并按当前账号清理该账号本地缓存的学生档案与业务库（若存在未同步考勤则先提示确认）。

---

## 4. 未成年人个人信息保护（合规边界说明）

本项目涉及中小学未成年人姓名、考勤、成绩、监护人联系方式与答卷图片，设计上严格贯彻：
- **数据最小化**：移动端离线缓存仅下发点名必需字段（姓名、学号、分组、特殊标记），不下发家庭住址与全部监护人详情。
- **AI 数据脱敏**：严禁将监护人手机号、住址发送给外部 LLM；支持本地 Ollama/vLLM 部署以实现“数据不出校/不出内网”。
- **可审计与可删除**：敏感查看、导出、修改与 AI 采纳全部写入 `audit_logs`；支持按学校/监管要求执行数据归档与彻底清理。
- **法律合规边界声明**：上述措施为技术与工程侧安全保障，**不构成法律合规认证**；正式部署前仍须结合实际所在国家/地区法规（如《个人信息保护法》《未成年人网络保护条例》或当地教育主管部门要求）完成制度与告知同意流程。
