# Windows 开发环境迁移与运维指南

本项目已完成 Windows 后端与前端的跨平台适配（包含 ASR 临时文件独占锁修复、`aiosqlite` 依赖、`run.py` 进程树清理、Celery `solo` 池自动切换与 `.gitattributes` LF 约束）。

> iOS 端（`apps/ios`）编译与真机签名依赖 macOS + Xcode；Windows 上可正常阅读和修改代码，打包需在 macOS 环境完成。

---

## 1. 前置环境

- Git for Windows（仓库已配置 [.gitattributes](../../.gitattributes) 强制 LF 换行）
- Docker Desktop for Windows（推荐启用 WSL2 后端，用于运行完整 9 服务集群）
- Python 3.11 – 3.13 与 Node.js 20+
- Android Studio + JDK 17/21 + Android SDK（API 35，如需编译 Android 客户端）

---

## 2. 初始化环境（PowerShell）

```powershell
# 1. 克隆仓库
git clone https://github.com/zhoujun94511/TeacherCopilot-AI.git
cd TeacherCopilot-AI

# 2. 初始化环境变量
Copy-Item .env.example .env

# 3. 创建 Python 虚拟环境并安装后端依赖
python -m venv .venv
.\.venv\Scripts\pip install -e "server[dev]"

# 可选：Windows 原生直跑本地 OCR / ASR 时安装
.\.venv\Scripts\pip install -r services\ocr\requirements.txt
.\.venv\Scripts\pip install -r services\asr\requirements.txt

# 4. 安装 Web 前端依赖
Push-Location apps\web; npm install; Pop-Location
```

---

## 3. 启动服务

### 方式一：Windows 一键脚本套件（推荐）

双击 [scripts/windows/start.bat](../../scripts/windows/start.bat) 打开交互菜单，或在 PowerShell 中运行：

```powershell
# Docker 全栈启动并初始化管理员
powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1

# Docker 全栈启动并还原 backups\db\*.dump 备份
powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1 -RestoreBackup

# 本地源码开发模式（无需 Docker，自动降级 SQLite + 启动 run.py）
powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_and_start.ps1 -Mode local

# 放行局域网防火墙端口（供同 Wi-Fi 手机真机直连）
powershell -ExecutionPolicy Bypass -File .\scripts\windows\open_firewall.ps1

# 一键停止全部服务
powershell -ExecutionPolicy Bypass -File .\scripts\windows\stop_all.ps1 -KillLocalDev
```

### 方式二：Docker Desktop 手动启动

```powershell
docker compose --env-file .env -f deploy\docker-compose.yml up -d --build
docker compose --env-file .env -f deploy\docker-compose.yml run --rm api alembic upgrade head
docker compose --env-file .env -f deploy\docker-compose.yml run --rm api `
  python -m app.cli create-admin `
  --username admin `
  --email admin@teachercopilot.local `
  --display-name "系统管理员" `
  --password "AdminPass2026"
Invoke-RestMethod http://localhost:8080/api/v1/health/ready
```

### 方式三：Windows 原生轻量直跑

```powershell
.\.venv\Scripts\python.exe run.py
# 暂不需要本地 OCR / ASR 时：
.\.venv\Scripts\python.exe run.py --no-ocr --no-asr
```

原生模式会自动降级为本地 SQLite（`server/dev_teacher_copilot.db`）与本地文件存储；按 `Ctrl+C` 会自动清理包括 Vite 在内的子进程树。

---

## 4. 局域网手机真机联调

1. 运行 `.\scripts\windows\open_firewall.ps1` 放行入站 TCP `8080` / `8000` 端口。
2. 执行 `ipconfig` 获取本机局域网 IPv4（如 `192.168.1.100`）。
3. Android / iOS 登录页服务器地址填 `192.168.1.100`（Docker 模式自动补全 `:8080/api/v1`；原生开发模式填 `192.168.1.100:8000`）。

---

## 5. Android 一键打包

```powershell
# Debug APK（注入局域网 IP 并安装到已连接真机）
powershell -ExecutionPolicy Bypass -File .\scripts\windows\build_android.ps1 `
  -BuildType debug -UseLanIp -Install

# Release APK
powershell -ExecutionPolicy Bypass -File .\scripts\windows\build_android.ps1 `
  -BuildType release -Format apk
```

macOS / Linux 可使用 `./scripts/build_android.sh` 与 `./scripts/build_ios.sh`。

---

## 6. 数据库维护与跨机迁移（全平台通用）

`scripts/init_db.py` 自动识别本地 SQLite 与 Docker PostgreSQL（也支持 `.enc` 加密备份还原）：

```bash
python scripts/init_db.py status               # 查看库状态、Alembic 版本与表行数
python scripts/init_db.py init                 # 幂等迁移与初始化管理员
python scripts/init_db.py backup --name pre    # 热备到 backups/db/
python scripts/init_db.py restore --latest     # 还原最新备份（支持 .dump.enc）
python scripts/init_db.py clear --keep-admin   # 清空业务数据但保留管理员与模型配置
python scripts/init_db.py reset --seed         # 重置为干净库并灌入演示数据
python scripts/init_db.py vacuum               # 收缩体积并刷新统计信息
python scripts/init_db.py list-backups         # 查看全部备份快照
```

跨机迁移（macOS → Windows）时，在原机执行 `backup` 后将 `backups/db/` 中的 `.dump` 或 `.db` 拷贝到目标机执行 `restore` 即可。

---

## 7. 常用本地验证命令

```powershell
.\.venv\Scripts\ruff.exe check server services scripts run.py
.\.venv\Scripts\python.exe scripts\static_audit.py --strict
.\.venv\Scripts\python.exe scripts\check_i18n.py
.\.venv\Scripts\python.exe scripts\verify_contracts_and_tokens.py
Push-Location server; ..\.venv\Scripts\pytest.exe -q; Pop-Location
Push-Location apps\web; npm run typecheck; npm run test:unit; Pop-Location
```
