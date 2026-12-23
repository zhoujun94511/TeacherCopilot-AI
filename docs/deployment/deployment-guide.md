# 自托管与 Docker Compose 部署架构指南

> **部署定位**：面向个人教师与小型教师团队的轻量级一键自托管部署。  
> **架构约束**：采用模块化单体 + 7 服务标准 Docker Compose 拓扑，不引入 Kubernetes 或微服务网格。

---

## 1. Docker Compose 服务拓扑（7 个核心服务）

```mermaid
flowchart LR
    Internet["浏览器 / Android / iOS\n(HTTPS 443 / HTTP 80)"] --> Nginx["nginx\n反向代理 + 静态路由"]
    Nginx -->|/| Web["web\nVue 3 构建产物"]
    Nginx -->|/api/v1| API["api\nFastAPI + Uvicorn"]
    API --> PG[("postgres\nPostgreSQL 16")]
    API --> Redis[("redis\nRedis 7 AOF")]
    API --> MinIO[("minio\n私有对象存储")]
    Worker["worker\nCelery Worker (AI/OCR/导出)"] --> PG
    Worker --> Redis
    Worker --> MinIO
```

| 服务名 | 镜像/构建 | 暴露端口 | 持久化卷 | 健康检查 |
|---|---|---|---|---|
| `nginx` | `nginx:1.27-alpine` | `80`, `443`（唯一对外入口） | 证书与配置挂载 | `wget -qO- http://localhost/healthz` |
| `web` | `apps/web/Dockerfile`（多阶段构建） | 仅内网 | 无状态 | 静态文件就绪检查 |
| `api` | `server/Dockerfile` | 仅内网 `8000` | 无状态 | `GET /api/v1/health/ready` |
| `worker` | 复用 `server/Dockerfile`（不同启动命令） | 无 | 可选 OCR 模型缓存卷 | `celery inspect ping` |
| `postgres` | `postgres:16-alpine` | 仅内网 `5432` | `pg_data:/var/lib/postgresql/data` | `pg_isready` |
| `redis` | `redis:7-alpine`（开启 `--appendonly yes`） | 仅内网 `6379` | `redis_data:/data` | `redis-cli ping` |
| `minio` | `minio/minio:latest` | 仅内网 `9000`/`9001` | `minio_data:/data` | `/minio/health/live` |

*(可选扩展：需使用 Dify 或独立 PaddleOCR HTTP 容器时，通过 `docker compose --profile ai-ocr up -d` 按需启用，不影响基础 7 服务启动。)*

---

## 2. 配置管理与首次初始化

1. **配置与代码严格分离**：所有密钥与环境参数通过 `.env` 注入，仓库仅提交 `.env.example`（所有密码/密钥均为占位符，严禁提交真实值）。
2. **必填安全环境变量**：
   - `POSTGRES_PASSWORD`、`REDIS_PASSWORD`、`MINIO_ROOT_PASSWORD`
   - `JWT_SECRET_KEY`（至少 32 字节强随机）
   - `APP_ENCRYPTION_KEY`（用于加密存储 `ai_providers.api_key_encrypted`）
   - `ALLOWED_ORIGINS`（CORS 白名单）
3. **首次管理员初始化（拒绝默认弱密码）**：
   - 启动基础设施并执行数据库迁移：`docker compose run --rm api alembic upgrade head`
   - 执行初始化命令：`docker compose run --rm api python -m app.cli create-admin`（交互输入或一次性环境变量创建首个 Owner 账号及默认 Workspace）。
   - 若使用 `python run.py` 本地一键启动或 `python scripts/seed_demo_data.py` 导入演示数据，系统会自动初始化默认管理员账号：`admin` / `AdminPass2026`（邮箱 `admin@teachercopilot.local`），生产环境请务必在「系统设置 -> 修改密码」中立即更换。
4. **可选 HTTPS 自签/局域网证书生成（默认部署保持 HTTP，按需启用 HTTPS）**：
   - Linux / macOS / Git Bash：`./scripts/gen_https_cert.sh <域名或局域网IP> 365`
   - Windows PowerShell：`powershell -ExecutionPolicy Bypass -File .\scripts\windows\gen_https_cert.ps1 -TargetHost <域名或局域网IP> -Days 365`
   - 证书生成在 `deploy/nginx/certs/`（已被 `.gitignore` 忽略），将目录挂载到 Nginx `/etc/nginx/certs` 并取消 `deploy/nginx/nginx.conf` 中 443 区块注释即可启用 HTTPS + HSTS。

---

## 3. 备份、恢复与升级回滚方案

### 3.1 数据备份（`scripts/backup.sh`）
- **PostgreSQL**：`pg_dump --format=custom --no-owner` 导出至 `/backups/pg/tc_YYYYMMDD_HHMM.dump`。
- **MinIO**：使用 `mc mirror` 同步私有桶至 `/backups/minio/`。
- **保留策略**：默认保留最近 7 天每日备份 + 最近 4 周每周备份。

### 3.2 恢复与恢复验证（`scripts/restore.sh` & `scripts/restore-verify.sh`）
- 恢复前停止 `api` 与 `worker` 写入 → 恢复 PostgreSQL dump 与 MinIO 桶 → 核对 `alembic current` → 重启服务并跑通健康检查。
- P7 阶段强制在临时隔离容器内执行一次完整备份→恢复→数据一致性校验，确保存档可用。

### 3.3 版本升级与回滚
1. 升级前强制执行 `scripts/backup.sh`。
2. 拉取新版本镜像 → 运行 `alembic upgrade head` → `docker compose up -d` → 检查 `/api/v1/health/ready`。
3. 如遇升级异常：切回旧镜像标签，若涉及表结构变更则执行 `alembic downgrade <prev_rev>` 或直接从升级前备份恢复。
