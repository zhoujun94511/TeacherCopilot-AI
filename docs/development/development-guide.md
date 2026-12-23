# TeacherCopilot-AI 本地开发指南

## 1. 环境前置
- Python 3.11+（本项目使用 `.venv` Python 3.13）
- Node.js 20+ & npm
- JDK 17+（Android Gradle 构建：`JAVA_HOME=/opt/homebrew/opt/openjdk@17`）
- Xcode / Swift 6（iOS 构建与 `swift test`）
- Docker & Docker Compose（用于一键启动 PostgreSQL 16 + Redis 7 + MinIO + Nginx）

## 2. 常用命令
```bash
# 1. 后端开发与测试
.venv/bin/pip install -e "./server[dev]"
cd server && ../.venv/bin/alembic upgrade head
cd server && ../.venv/bin/pytest -v
cd server && ../.venv/bin/uvicorn app.main:app --reload

# 2. 导出 OpenAPI 与校验三端契约
.venv/bin/python scripts/export_openapi.py
.venv/bin/python scripts/verify_contracts_and_tokens.py

# 3. Web 前端开发与构建
cd apps/web && npm install && npm run dev
cd apps/web && npm run build && npm run test:unit

# 4. Android & iOS 原生单测
cd apps/android && JAVA_HOME=/opt/homebrew/opt/openjdk@17 gradle :sync:test --no-daemon
cd apps/ios && swift test
```
