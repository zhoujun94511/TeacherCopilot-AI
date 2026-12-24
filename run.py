#!/usr/bin/env python3
"""
TeacherCopilot-AI 跨平台一键启动脚本（macOS / Linux / Windows）
支持本机开发联调、局域网单端口生产托管与 Docker Compose 集群启动。

用法示例:
    python run.py                        # 默认开发模式：FastAPI(:8000) + Vite(:5173) + 本地 PP-OCRv5(:8090) + 本地 ASR(:8867)
    python run.py --mode prod            # 生产单端口模式：FastAPI 直接托管 apps/web/dist(:8000)
    python run.py --mode docker          # Docker Compose 9 服务模式(:8080)
    python run.py --open                 # 启动就绪后自动打开浏览器
    python run.py --no-ocr --no-asr      # 可选：按需关闭本地 OCR / ASR 微服务
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent
SERVER_DIR = PROJECT_ROOT / "server"
WEB_DIR = PROJECT_ROOT / "apps" / "web"
OCR_DIR = PROJECT_ROOT / "services" / "ocr"
ASR_DIR = PROJECT_ROOT / "services" / "asr"
DEPLOY_COMPOSE = PROJECT_ROOT / "deploy" / "docker-compose.yml"

_CHILD_PROCS: list[subprocess.Popen[bytes]] = []
_SHUTTING_DOWN = False


def _configure_stdio_utf8() -> None:
    """Prevent GBK UnicodeEncodeError on Windows terminals."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError, AttributeError):
                pass


def get_platform_label() -> str:
    return f"{platform.system()} {platform.release()} ({platform.machine()})"


def get_local_ip() -> str:
    """Best-effort LAN IPv4 detection without external network traffic."""
    for target in (("10.255.255.255", 1), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            continue
        finally:
            sock.close()
    try:
        hostname_ip = socket.gethostbyname(socket.gethostname())
        if hostname_ip and not hostname_ip.startswith("127."):
            return hostname_ip
    except OSError:
        pass
    return "127.0.0.1"


def resolve_python_executable() -> str:
    """Prefer repository .venv Python across Windows, macOS, and Linux."""
    candidates = (
        PROJECT_ROOT / ".venv" / "Scripts" / "python.exe",
        PROJECT_ROOT / ".venv" / "bin" / "python",
        PROJECT_ROOT / ".venv" / "bin" / "python3",
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def _find_executable(name: str) -> str | None:
    """Cross-platform executable lookup avoiding PyCharm PathLike-on-Windows warning."""
    # noinspection PyTypeChecker
    return shutil.which(name)


def resolve_npm_executable() -> str | None:
    """Resolve npm / npm.cmd cleanly on Windows, macOS, and Linux."""
    return _find_executable("npm") or _find_executable("npm.cmd")


def wait_for_tcp(host: str, port: int, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def stop_all_children() -> None:
    global _SHUTTING_DOWN
    if _SHUTTING_DOWN:
        return
    _SHUTTING_DOWN = True
    for proc in reversed(_CHILD_PROCS):
        if proc.poll() is not None:
            continue
        try:
            if sys.platform == "win32":
                # Terminate entire child process tree (e.g. npm.cmd -> node.exe Vite server)
                res = subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    check=False,
                )
                if res.returncode != 0:
                    proc.terminate()
            else:
                proc.send_signal(signal.SIGTERM)
        except OSError:
            pass
    deadline = time.monotonic() + 5.0
    for proc in reversed(_CHILD_PROCS):
        remaining = max(0.1, deadline - time.monotonic())
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except OSError:
                pass


def register_signal_handlers() -> None:
    def _handle_signal(_signum: int, _frame: object) -> None:
        print("\n[TeacherCopilot] 收到停止信号，正在优雅关闭所有服务...")
        stop_all_children()
        sys.exit(0)

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)


def spawn_process(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen[bytes]:
    proc = subprocess.Popen(cmd, cwd=str(cwd), env=env)
    _CHILD_PROCS.append(proc)
    return proc


def ensure_env_file() -> Path:
    env_file = PROJECT_ROOT / ".env"
    example_file = PROJECT_ROOT / ".env.example"
    if not env_file.exists() and example_file.exists():
        shutil.copy2(example_file, env_file)
        print(f"[TeacherCopilot] 已从 .env.example 自动初始化 {env_file}")
    return env_file


def open_browser_later(url: str, delay: float = 1.2) -> None:
    def _worker() -> None:
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except (OSError, webbrowser.Error):
            pass

    threading.Thread(target=_worker, daemon=True).start()


def print_banner(
    mode: str,
    lan_ip: str,
    api_port: int,
    web_port: int | None,
    ocr_port: int | None,
    asr_port: int | None = None,
) -> None:
    print("\n" + "=" * 68)
    print(f"  TeacherCopilot-AI 已就绪  |  模式: {mode.upper()}  |  平台: {get_platform_label()}")
    print("=" * 68)
    if web_port is not None:
        print(f"  本机 Web 入口     : http://127.0.0.1:{web_port}")
        print(f"  局域网 Web 入口   : http://{lan_ip}:{web_port}")
    else:
        print(f"  本机 Web/API 入口 : http://127.0.0.1:{api_port}")
        print(f"  局域网 Web/API    : http://{lan_ip}:{api_port}")
    print(f"  后端 API (局域网) : http://{lan_ip}:{api_port}/api/v1")
    print(f"  OpenAPI 文档      : http://{lan_ip}:{api_port}/api/v1/docs")
    if ocr_port is not None:
        print(f"  PP-OCRv5 服务     : http://127.0.0.1:{ocr_port}/health")
    if asr_port is not None:
        print(f"  开源 ASR 服务     : http://127.0.0.1:{asr_port}/health")
    if api_port == 8000:
        print(f"  Android/iOS 真机  : 登录页只需填 {lan_ip}（自动补全端口与路径）")
    else:
        print(f"  Android/iOS 真机  : 登录页只需填 {lan_ip}:{api_port}（自动补全协议与路径）")
    print("=" * 68 + "\n")


def run_docker_mode(lan_ip: str, open_ui: bool) -> int:
    env_file = ensure_env_file()
    docker_bin = _find_executable("docker")
    compose_bin = _find_executable("docker-compose")

    if docker_bin:
        probe = subprocess.run([docker_bin, "compose", "version"], capture_output=True)
        if probe.returncode == 0:
            base_cmd = [docker_bin, "compose"]
        elif compose_bin:
            base_cmd = [compose_bin]
        else:
            print("[ERROR] 未检测到 docker compose / docker-compose，请先安装 Docker Desktop 或 Colima。")
            return 1
    elif compose_bin:
        base_cmd = [compose_bin]
    else:
        print("[ERROR] 未检测到 Docker，请先安装 Docker Desktop（Windows/Mac）或 Docker Engine（Linux）。")
        return 1

    cmd = [*base_cmd, "--env-file", str(env_file), "-f", str(DEPLOY_COMPOSE), "up", "-d"]
    print(f"[TeacherCopilot] 执行: {' '.join(cmd)}")
    res = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
    if res.returncode != 0:
        return res.returncode

    print_banner("docker", lan_ip, api_port=8080, web_port=8080, ocr_port=None)
    if open_ui:
        open_browser_later(f"http://{lan_ip}:8080", delay=0.5)
    return 0


def _parse_dotenv(env_file: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_file.is_file():
        return values
    for raw_line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def _host_resolvable(hostname: str) -> bool:
    if not hostname or hostname in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        socket.getaddrinfo(hostname, None)
        return True
    except OSError:
        return False


def _extract_host(url_or_host: str) -> str | None:
    raw = (url_or_host or "").strip()
    if not raw:
        return None
    if "://" in raw:
        return urlparse(raw).hostname
    return urlparse(f"http://{raw}").hostname


def _stamp_legacy_sqlite_if_needed(
    db_path: Path,
    py_exe: str | None = None,
    env: dict[str, str] | None = None,
) -> str | None:
    """Stamp legacy pre-Alembic SQLite DBs before running upgrade head."""
    if not db_path.is_file():
        return None
    conn = sqlite3.connect(str(db_path))
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "users" not in tables:
            return None
        if "alembic_version" in tables and conn.execute("SELECT version_num FROM alembic_version LIMIT 1").fetchone():
            return None
        rec_cols = {r[1] for r in conn.execute("PRAGMA table_info(recitation_records)").fetchall()}
        target_rev = "20261222_09" if "version" not in rec_cols else "head"
    finally:
        conn.close()

    run_env = env.copy() if env is not None else os.environ.copy()
    run_env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.resolve().as_posix()}"
    if str(SERVER_DIR) not in run_env.get("PYTHONPATH", "").split(os.pathsep):
        run_env["PYTHONPATH"] = str(SERVER_DIR) + (
            os.pathsep + run_env["PYTHONPATH"] if run_env.get("PYTHONPATH") else ""
        )
    exe = py_exe or resolve_python_executable()
    res = subprocess.run(
        [exe, "-m", "alembic", "-c", str(SERVER_DIR / "alembic.ini"), "stamp", target_rev],
        cwd=str(SERVER_DIR),
        env=run_env,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Alembic stamp {target_rev} failed:\n{res.stderr or res.stdout}")
    return target_rev


def _prepare_native_host_env(env_file: Path, base_env: dict[str, str], py_exe: str) -> None:
    """Fallback unresolvable Docker-internal hostnames (postgres/redis/minio/ocr/asr) independently on host runs."""
    dotenv = _parse_dotenv(env_file)
    db_url = base_env.get("DATABASE_URL") or dotenv.get("DATABASE_URL", "")
    db_host = _extract_host(db_url)

    if db_host and not _host_resolvable(db_host):
        local_db_path = (SERVER_DIR / "dev_teacher_copilot.db").resolve()
        base_env["DATABASE_URL"] = f"sqlite+aiosqlite:///{local_db_path.as_posix()}"
        print(
            f"[TeacherCopilot] 检测到 .env 指向 Docker 内部数据库主机 ({db_host})，"
            "本机直跑自动切换为本地 SQLite（如需连接 Docker 集群请用 --mode docker）。"
        )
        try:
            stamped = _stamp_legacy_sqlite_if_needed(local_db_path, py_exe=py_exe, env=base_env)
            if stamped:
                print(f"[TeacherCopilot] 检测到旧版 SQLite 数据库，已自动标记 Alembic 基线 ({stamped})。")
        except RuntimeError as exc:
            print(f"[WARN] {exc}")
        # Run Alembic migrations so alembic_version stays aligned with scripts/init_db.py
        alembic_res = subprocess.run(
            [py_exe, "-m", "alembic", "-c", str(SERVER_DIR / "alembic.ini"), "upgrade", "head"],
            cwd=str(SERVER_DIR),
            env=base_env,
            check=False,
        )
        if alembic_res.returncode != 0:
            print("[WARN] 本地 SQLite Alembic 迁移返回非零退出码，请检查数据库状态或运行 python scripts/init_db.py status。")
        # Ensure bootstrap admin exists in local SQLite DB (idempotent). Demo default is AdminPass2026.
        bootstrap_pwd = (
            base_env.get("INITIAL_ADMIN_PASSWORD")
            or dotenv.get("INITIAL_ADMIN_PASSWORD")
            or "AdminPass2026"
        )
        init_script = (
            "import asyncio, os\n"
            "from app.cli import create_admin\n"
            "from app.core.database import get_engine\n"
            "async def _init():\n"
            "    try:\n"
            "        await create_admin(\n"
            "            os.environ.get('INITIAL_ADMIN_USERNAME', 'admin'),\n"
            "            os.environ.get('INITIAL_ADMIN_EMAIL', 'admin@teachercopilot.local'),\n"
            "            os.environ.get('INITIAL_ADMIN_DISPLAY_NAME', '系统管理员'),\n"
            "            os.environ['_TC_BOOTSTRAP_PWD'],\n"
            "        )\n"
            "    finally:\n"
            "        await get_engine().dispose()\n"
            "asyncio.run(_init())\n"
        )
        init_env = base_env.copy()
        init_env["_TC_BOOTSTRAP_PWD"] = str(bootstrap_pwd)
        subprocess.run([py_exe, "-c", init_script], cwd=str(SERVER_DIR), env=init_env, check=False)

    # Check Redis, MinIO, OCR, and ASR hosts independently of DATABASE_URL (BE-23)
    redis_url = base_env.get("REDIS_URL") or dotenv.get("REDIS_URL", "")
    redis_host = _extract_host(redis_url)
    if redis_host and not _host_resolvable(redis_host):
        base_env["REDIS_URL"] = ""
        base_env["CELERY_DISPATCH_ENABLED"] = "false"
        print(f"[TeacherCopilot] Redis 主机 ({redis_host}) 在本机不可解析，已自动禁用 Redis/Celery 改用内存回退。")

    minio_ep = base_env.get("MINIO_ENDPOINT") or dotenv.get("MINIO_ENDPOINT", "")
    minio_host = _extract_host(minio_ep)
    if minio_host and not _host_resolvable(minio_host):
        base_env["MINIO_ENDPOINT"] = ""
        base_env["STORAGE_BACKEND"] = "local"
        print(f"[TeacherCopilot] MinIO 主机 ({minio_host}) 在本机不可解析，已自动切换本地私有存储。")

    ocr_ep = base_env.get("PADDLE_OCR_ENDPOINT") or dotenv.get("PADDLE_OCR_ENDPOINT", "")
    ocr_host = _extract_host(ocr_ep)
    if ocr_host and not _host_resolvable(ocr_host):
        base_env["PADDLE_OCR_ENDPOINT"] = ""

    asr_ep = base_env.get("ASR_ENDPOINT") or dotenv.get("ASR_ENDPOINT", "")
    asr_host = _extract_host(asr_ep)
    if asr_host and not _host_resolvable(asr_host):
        base_env["ASR_ENDPOINT"] = ""


def run_native_mode(args: argparse.Namespace) -> int:
    env_file = ensure_env_file()
    py_exe = resolve_python_executable()
    lan_ip = get_local_ip()
    is_win = sys.platform == "win32"

    base_env = os.environ.copy()
    base_env["PYTHONIOENCODING"] = "utf-8"
    base_env["PYTHONPATH"] = str(SERVER_DIR) + (
        os.pathsep + base_env["PYTHONPATH"] if base_env.get("PYTHONPATH") else ""
    )
    base_env.setdefault("ALLOW_LAN_ORIGINS", "true")
    _prepare_native_host_env(env_file, base_env, py_exe)

    # Local PP-OCRv5 microservice (enabled by default unless --no-ocr)
    ocr_port: int | None = None
    if not args.no_ocr:
        ocr_check = subprocess.run([py_exe, "-c", "import rapidocr"], capture_output=True)
        if ocr_check.returncode == 0:
            ocr_port = args.ocr_port
            ocr_env = base_env.copy()
            ocr_env["PYTHONPATH"] = str(OCR_DIR)
            print(f"[TeacherCopilot] 启动本地 PP-OCRv5 微服务 (127.0.0.1:{ocr_port})...")
            spawn_process(
                [
                    py_exe,
                    "-m",
                    "uvicorn",
                    "app:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(ocr_port),
                    "--loop",
                    "asyncio",
                ],
                cwd=OCR_DIR,
                env=ocr_env,
            )
            base_env["PADDLE_OCR_ENDPOINT"] = f"http://127.0.0.1:{ocr_port}/ocr"
        else:
            print("[WARN] 未安装 rapidocr，跳过本地 OCR（可执行 pip install -r services/ocr/requirements.txt）")

    # Default HF mirror for local faster-whisper downloads (both standalone ASR service & in-process fallback)
    base_env.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

    # Local self-hosted ASR microservice (faster-whisper, enabled by default unless --no-asr)
    asr_port: int | None = None
    if not args.no_asr:
        asr_check = subprocess.run([py_exe, "-c", "import faster_whisper"], capture_output=True)
        if asr_check.returncode == 0:
            asr_port = args.asr_port
            asr_env = base_env.copy()
            asr_env["PYTHONPATH"] = str(ASR_DIR)
            asr_env.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
            print(f"[TeacherCopilot] 启动本地开源 ASR 微服务 (127.0.0.1:{asr_port})...")
            spawn_process(
                [
                    py_exe,
                    "-m",
                    "uvicorn",
                    "app:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(asr_port),
                    "--loop",
                    "asyncio",
                ],
                cwd=ASR_DIR,
                env=asr_env,
            )
            base_env["ASR_ENDPOINT"] = f"http://127.0.0.1:{asr_port}/v1/audio/transcriptions"
        else:
            print("[WARN] 未安装 faster-whisper，跳过本地 ASR（可执行 pip install -r services/asr/requirements.txt）")

    # Build uvicorn command (cross-platform: force asyncio loop on Windows, optional multi-worker on Unix prod)
    api_env = base_env.copy()
    if args.mode == "prod":
        api_env["SERVE_WEB_DIST"] = "true"
        api_env["WEB_DIST_DIR"] = str(WEB_DIR / "dist")
        if not (WEB_DIR / "dist" / "index.html").is_file():
            npm_bin = resolve_npm_executable()
            if npm_bin:
                print("[TeacherCopilot] 未检测到 apps/web/dist，正在自动构建前端生产包...")
                build_res = subprocess.run([npm_bin, "run", "build"], cwd=str(WEB_DIR))
                if build_res.returncode != 0:
                    print("[ERROR] 前端构建失败，请检查 apps/web 依赖是否已安装 (npm install)。")
                    return build_res.returncode

    uvicorn_cmd = [
        py_exe,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]
    dotenv = _parse_dotenv(env_file)
    effective_db_url = api_env.get("DATABASE_URL") if "DATABASE_URL" in api_env else dotenv.get("DATABASE_URL", "")
    effective_redis_url = api_env.get("REDIS_URL") if "REDIS_URL" in api_env else dotenv.get("REDIS_URL", "")
    uses_sqlite = (not effective_db_url) or effective_db_url.lower().startswith("sqlite")
    has_redis = bool((effective_redis_url or "").strip())

    if is_win:
        uvicorn_cmd.extend(["--loop", "asyncio"])
    if args.mode == "dev" and args.reload:
        uvicorn_cmd.append("--reload")
    elif args.mode == "prod" and not is_win:
        effective_workers = args.workers
        if effective_workers > 1 and (uses_sqlite or not has_redis):
            effective_workers = 1
            print(
                "[TeacherCopilot] 检测到使用 SQLite 或未配置 Redis，"
                "自动强制 --workers 1 以避免多进程内存状态不一致与锁冲突。"
            )
        uvicorn_cmd.extend(["--workers", str(max(1, effective_workers))])

    print(f"[TeacherCopilot] 启动 FastAPI 后端 ({args.host}:{args.port})...")
    api_proc = spawn_process(uvicorn_cmd, cwd=SERVER_DIR, env=api_env)

    if not wait_for_tcp("127.0.0.1", args.port, timeout=60.0):
        print(f"[ERROR] FastAPI 未在 60s 内监听 127.0.0.1:{args.port}")
        stop_all_children()
        return 1

    web_port: int | None = None
    if args.mode == "dev" and not args.no_web:
        npm_bin = resolve_npm_executable()
        if not npm_bin:
            print("[WARN] 未检测到 npm，跳过 Vite 前端开发服务；请先安装 Node.js 或使用 --mode prod。")
        else:
            target_web_port = int(args.web_port)
            web_port = target_web_port
            web_env = base_env.copy()
            web_env["VITE_API_PROXY_TARGET"] = f"http://127.0.0.1:{args.port}"
            print(f"[TeacherCopilot] 启动 Vite 前端服务 (0.0.0.0:{target_web_port})...")
            spawn_process(
                [npm_bin, "run", "dev", "--", "--host", "0.0.0.0", "--port", str(target_web_port)],
                cwd=WEB_DIR,
                env=web_env,
            )
            wait_for_tcp("127.0.0.1", target_web_port, timeout=30.0)

    print_banner(args.mode, lan_ip, api_port=args.port, web_port=web_port, ocr_port=ocr_port, asr_port=asr_port)
    if args.open:
        ui_port = web_port if web_port is not None else args.port
        open_browser_later(f"http://{lan_ip}:{ui_port}")

    try:
        return api_proc.wait()
    finally:
        stop_all_children()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="TeacherCopilot-AI 跨平台一键启动脚本（支持 macOS / Linux / Windows 与局域网访问）"
    )
    parser.add_argument(
        "--mode",
        choices=("dev", "prod", "docker"),
        default=os.getenv("TC_RUN_MODE", "dev"),
        help="启动模式：dev（默认，FastAPI+Vite 热更新）、prod（单端口托管前端 dist）、docker（8 服务集群）",
    )
    parser.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"), help="后端监听地址（默认 0.0.0.0 支持局域网）")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")), help="后端 API 端口（默认 8000）")
    parser.add_argument(
        "--web-port", type=int, default=int(os.getenv("WEB_PORT", "5173")), help="Vite 开发端口（默认 5173）"
    )
    parser.add_argument(
        "--ocr-port", type=int, default=int(os.getenv("OCR_PORT", "8090")), help="本地 OCR 服务端口（默认 8090）"
    )
    parser.add_argument(
        "--asr-port", type=int, default=int(os.getenv("ASR_PORT", "8867")), help="本地 ASR 语音服务端口（默认 8867）"
    )
    parser.add_argument("--workers", type=int, default=int(os.getenv("WORKERS", "2")), help="Unix prod 模式 worker 数")
    parser.add_argument("--no-ocr", action="store_true", help="跳过本地 PP-OCRv5 微服务（默认开启）")
    parser.add_argument("--no-asr", action="store_true", help="跳过本地 faster-whisper 语音微服务（默认开启）")
    parser.add_argument("--no-web", action="store_true", help="dev 模式下仅启动后端 API，不启动 Vite")
    parser.add_argument("--reload", action="store_true", help="dev 模式启用 uvicorn 热重载")
    parser.add_argument("--open", action="store_true", help="启动完成后自动打开默认浏览器")
    return parser.parse_args()


def main() -> int:
    _configure_stdio_utf8()
    register_signal_handlers()
    args = parse_args()
    if args.mode == "docker":
        return run_docker_mode(get_local_ip(), open_ui=args.open)
    return run_native_mode(args)


if __name__ == "__main__":
    raise SystemExit(main())
