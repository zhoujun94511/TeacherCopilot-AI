<#
.SYNOPSIS
    TeacherCopilot-AI Windows 一键环境初始化与启动脚本
.DESCRIPTION
    支持两种运行模式：
      -Mode docker  (默认) 使用 Docker Compose 启动完整 9 服务集群 (http://localhost:8080)
      -Mode local   使用本机 Python (.venv) + Node.js 启动本地开发服务 (run.py)
.EXAMPLE
    .\scripts\windows\setup_and_start.ps1
    .\scripts\windows\setup_and_start.ps1 -Mode docker -RestoreBackup
    .\scripts\windows\setup_and_start.ps1 -Mode local
    .\scripts\windows\setup_and_start.ps1 -CheckOnly
#>
[CmdletBinding()]
param(
    [ValidateSet("docker", "local")]
    [string]$Mode = "docker",
    [switch]$RestoreBackup,
    [switch]$SeedDemo,
    [switch]$SkipBuild,
    [switch]$CheckOnly,
    [switch]$NoBrowser
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

try {
    [Console]::InputEncoding  = [System.Text.Encoding]::UTF8
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $ProjectRoot

function Write-Step([string]$Msg) {
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host "  $Msg" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor DarkCyan
}

function Write-Ok([string]$Msg)   { Write-Host "  [OK]   $Msg" -ForegroundColor Green }
function Write-Warn([string]$Msg) { Write-Host "  [WARN] $Msg" -ForegroundColor Yellow }
function Write-Err([string]$Msg)  { Write-Host "  [ERR]  $Msg" -ForegroundColor Red }

function New-RandomAlnum([int]$Length = 24) {
    $chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    $bytes = New-Object byte[] $Length
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    $sb = New-Object System.Text.StringBuilder
    for ($i = 0; $i -lt $Length; $i++) {
        [void]$sb.Append($chars[$bytes[$i] % $chars.Length])
    }
    return $sb.ToString()
}

function New-FernetKey() {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    return ([Convert]::ToBase64String($bytes)).Replace("+", "-").Replace("/", "_")
}

function Find-PythonCommand() {
    $venvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) { return @{ Exe = $venvPy; Args = @() } }
    if (Get-Command "python" -ErrorAction SilentlyContinue) {
        $ver = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver) { return @{ Exe = "python"; Args = @() } }
    }
    if (Get-Command "py" -ErrorAction SilentlyContinue) {
        $ver = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver) { return @{ Exe = "py"; Args = @("-3") } }
    }
    return $null
}

function Get-LanIpv4() {
    try {
        $addrs = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
            Where-Object {
                $_.IPAddress -notlike "127.*" -and
                $_.IPAddress -notlike "169.254.*" -and
                $_.InterfaceAlias -notmatch "vEthernet|WSL|Loopback|Docker|VirtualBox|VMware"
            } | Sort-Object InterfaceMetric
        if ($addrs) { return ($addrs | Select-Object -First 1).IPAddress }
    } catch {}
    try {
        $ip = [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName()) |
            Where-Object { $_.AddressFamily -eq "InterNetwork" -and $_.IPAddressToString -notlike "127.*" } |
            Select-Object -First 1
        if ($ip) { return $ip.IPAddressToString }
    } catch {}
    return "127.0.0.1"
}

function Ensure-EnvFile() {
    $envPath = Join-Path $ProjectRoot ".env"
    $examplePath = Join-Path $ProjectRoot ".env.example"
    if (-not (Test-Path $examplePath)) {
        throw "找不到 .env.example，请确认当前位于 TeacherCopilot-AI 仓库根目录。"
    }
    if (-not (Test-Path $envPath)) {
        Write-Warn "未检测到 .env，正在从 .env.example 生成并填充随机强密钥..."
        $raw = [System.IO.File]::ReadAllText($examplePath, [System.Text.Encoding]::UTF8)
        $pgPass    = New-RandomAlnum 24
        $redisPass = New-RandomAlnum 24
        $minioPass = New-RandomAlnum 24
        $jwtSecret = New-RandomAlnum 48
        $fernetKey = New-FernetKey

        $raw = $raw.Replace("CHANGE_ME_STRONG_PG_PASSWORD", $pgPass)
        $raw = $raw.Replace("CHANGE_ME_STRONG_REDIS_PASSWORD", $redisPass)
        $raw = $raw.Replace("CHANGE_ME_STRONG_MINIO_PASSWORD", $minioPass)
        $raw = $raw.Replace("CHANGE_ME_AT_LEAST_32_CHARS_RANDOM_SECRET_KEY", $jwtSecret)
        $raw = $raw.Replace("CHANGE_ME_FERNET_BASE64_KEY", $fernetKey)
        # 始终使用无 BOM UTF-8 + LF，避免 Docker Compose 解析异常
        $raw = $raw.Replace("`r`n", "`n")
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($envPath, $raw, $utf8NoBom)
        Write-Ok ".env 已自动生成（含随机数据库/Redis/MinIO/JWT/AES 密钥）"
    } else {
        $existing = [System.IO.File]::ReadAllText($envPath, [System.Text.Encoding]::UTF8)
        if ($existing -match "CHANGE_ME_") {
            Write-Warn "检测到 .env 中仍包含 CHANGE_ME_ 占位符，建议修改为强密钥后再部署生产环境。"
        } else {
            Write-Ok "已复用现有 .env 配置文件"
        }
    }
}

function Test-Prerequisites() {
    Write-Step "1. 检查 Windows 运行环境 (Mode=$Mode)"
    $hasError = $false

    $py = Find-PythonCommand
    if ($py) {
        $pyVer = & $py.Exe @($py.Args + @("--version")) 2>&1
        Write-Ok "Python: $pyVer ($($py.Exe))"
    } else {
        if ($Mode -eq "local") {
            Write-Err "未找到 Python 3.11+，请安装 Python 并勾选 'Add python.exe to PATH'"
            $hasError = $true
        } else {
            Write-Warn "未检测到本机 Python（Docker 模式可运行，但无法执行 scripts/init_db.py 辅助维护）"
        }
    }

    if ($Mode -eq "docker") {
        if (Get-Command "docker" -ErrorAction SilentlyContinue) {
            $dVer = & docker --version 2>&1
            Write-Ok "Docker CLI: $dVer"
            & docker info >$null 2>&1
            if ($LASTEXITCODE -eq 0) {
                Write-Ok "Docker Engine / Docker Desktop 正在运行"
            } else {
                Write-Err "Docker Desktop 未启动！请先打开 Docker Desktop 等待左下角变绿后重试。"
                $hasError = $true
            }
            & docker compose version >$null 2>&1
            if ($LASTEXITCODE -eq 0) {
                $cVer = & docker compose version 2>&1
                Write-Ok "Docker Compose: $cVer"
            } else {
                Write-Err "缺少 Docker Compose v2 插件。"
                $hasError = $true
            }
        } else {
            Write-Err "未安装 Docker Desktop for Windows（推荐启用 WSL2 后端）。"
            $hasError = $true
        }
    } else {
        if (Get-Command "node" -ErrorAction SilentlyContinue) {
            $nVer = & node --version 2>&1
            Write-Ok "Node.js: $nVer"
        } else {
            Write-Err "本地源码模式需要 Node.js 20+，请前往 https://nodejs.org 安装。"
            $hasError = $true
        }
        if (Get-Command "npm" -ErrorAction SilentlyContinue) {
            $npmVer = & npm --version 2>&1
            Write-Ok "npm: v$npmVer"
        } else {
            Write-Err "未找到 npm。"
            $hasError = $true
        }
    }

    # 检查是否存在 macOS 残留虚拟环境或 node_modules
    $macVenvBin = Join-Path $ProjectRoot ".venv\bin\python"
    if (Test-Path $macVenvBin) {
        Write-Warn "检测到 macOS 残留目录 .venv/bin/（Windows 无法执行），本地模式将自动重建 Windows .venv。"
    }
    $androidLocalProps = Join-Path $ProjectRoot "apps\android\local.properties"
    if (Test-Path $androidLocalProps) {
        $lpText = Get-Content $androidLocalProps -Raw -ErrorAction SilentlyContinue
        if ($lpText -match "/Users/|/Library/") {
            Write-Warn "检测到 apps\android\local.properties 含 macOS SDK 路径，已自动移除以便 Android Studio 重建。"
            Remove-Item $androidLocalProps -Force
        }
    }

    if ($hasError) {
        throw "环境检查未通过，请先按上方 [ERR] 提示修复后重试。"
    }
}

function Wait-HttpReady([string]$Url, [int]$TimeoutSeconds = 120) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    Write-Host "  等待服务就绪: $Url ..." -NoNewline
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
            if ($resp.StatusCode -eq 200) {
                Write-Host " 就绪!" -ForegroundColor Green
                return $true
            }
        } catch {}
        Write-Host "." -NoNewline
        Start-Sleep -Seconds 2
    }
    Write-Host " 超时!" -ForegroundColor Yellow
    return $false
}

function Start-DockerMode() {
    Ensure-EnvFile
    Write-Step "2. 构建并启动 Docker Compose 9 服务集群"
    $composeFile = Join-Path $ProjectRoot "deploy\docker-compose.yml"
    $envFile = Join-Path $ProjectRoot ".env"
    $composeArgs = @("compose", "--env-file", $envFile, "-f", $composeFile, "up", "-d")
    if (-not $SkipBuild) { $composeArgs += "--build" }

    & docker @composeArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose up 执行失败，请检查上方输出日志。"
    }

    Write-Step "3. 等待后端就绪并初始化数据库"
    $ready = Wait-HttpReady -Url "http://localhost:8080/api/v1/health/ready" -TimeoutSeconds 150
    if (-not $ready) {
        Write-Warn "健康检查暂未返回 200（可能 OCR/ASR 首次启动仍在加载模型），可执行 'docker compose -f deploy/docker-compose.yml ps' 查看进度。"
    }

    $py = Find-PythonCommand
    $backupDir = Join-Path $ProjectRoot "backups\db"
    $latestBackup = $null
    if (Test-Path $backupDir) {
        $latestBackup = Get-ChildItem -Path $backupDir -File |
            Where-Object { $_.Extension -in @(".dump", ".sql") } |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1
    }

    if ($RestoreBackup) {
        if (-not $latestBackup) {
            Write-Warn "未在 backups\db\ 找到 .dump / .sql 备份文件，将改为执行标准初始化。"
        } elseif ($py) {
            Write-Host "  正在还原最新数据库备份: $($latestBackup.Name) ..." -ForegroundColor Cyan
            & $py.Exe @($py.Args + @("scripts\init_db.py", "--target", "docker", "restore", "--latest", "-y", "--no-backup"))
        } else {
            Write-Warn "本机未安装 Python，请先安装 Python 3.11+ 后运行 scripts\windows\db_tool.ps1 -Action restore。"
        }
        $minioTar = Join-Path $ProjectRoot "backups\minio\minio_data.tar.gz"
        if (Test-Path $minioTar) {
            Write-Host "  检测到 MinIO 附件快照，正在还原至 MinIO 容器..." -ForegroundColor Cyan
            $tmpMinio = Join-Path ([System.IO.Path]::GetTempPath()) ("tc_minio_restore_" + [guid]::NewGuid().ToString("N"))
            New-Item -ItemType Directory -Path $tmpMinio -Force | Out-Null
            try {
                & tar -xzf $minioTar -C $tmpMinio
                $bucketDir = Join-Path $tmpMinio "teacher-copilot-private"
                if (Test-Path $bucketDir) {
                    & docker compose --env-file $envFile -f $composeFile cp $bucketDir minio:/data/
                    if ($LASTEXITCODE -eq 0) {
                        Write-Ok "MinIO 附件与试卷图片已还原"
                    } else {
                        Write-Warn "MinIO 附件还原未完全成功，可稍后手动复制 backups\minio\minio_data.tar.gz"
                    }
                }
            } finally {
                Remove-Item $tmpMinio -Recurse -Force -ErrorAction SilentlyContinue
            }
        }
    } elseif ($py) {
        Write-Host "  正在执行幂等数据库迁移与默认管理员初始化..." -ForegroundColor Cyan
        $initArgs = @("scripts\init_db.py", "--target", "docker", "init")
        if ($SeedDemo) {
            Write-Host "  已开启 -SeedDemo，迁移后将自动灌入 K-12 演示班级与教学数据..." -ForegroundColor Cyan
            $initArgs += "--seed"
        }
        & $py.Exe @($py.Args + $initArgs)
    } else {
        Write-Host "  通过 api 容器执行数据库迁移与默认管理员检查..." -ForegroundColor Cyan
        & docker compose --env-file $envFile -f $composeFile exec -T api alembic upgrade head
        $initPwd = $env:INITIAL_ADMIN_PASSWORD
        if ([string]::IsNullOrWhiteSpace($initPwd)) { $initPwd = "AdminPass2026" }
        & docker compose --env-file $envFile -f $composeFile exec -T api python -m app.cli create-admin --username admin --email admin@teachercopilot.local --display-name "系统管理员" --password $initPwd 2>$null
    }

    $lanIp = Get-LanIpv4
    Write-Step "4. 启动完成！访问信息"
    Write-Ok "Web 管理台:       http://localhost:8080"
    Write-Ok "局域网访问地址:   http://${lanIp}:8080"
    Write-Ok "OpenAPI 接口文档: http://localhost:8080/api/v1/docs"
    Write-Ok "默认管理员账号:   admin / AdminPass2026"
    Write-Ok "Android / iOS 登录页服务器地址直接填:  $lanIp"
    Write-Host ""
    Write-Host "  提示: 若手机同 Wi-Fi 下连不上 ${lanIp}:8080，请右键以管理员身份运行:" -ForegroundColor DarkGray
    Write-Host "        .\scripts\windows\open_firewall.ps1" -ForegroundColor DarkGray

    if (-not $NoBrowser) {
        Start-Process "http://localhost:8080"
    }
}

function Start-LocalMode() {
    Ensure-EnvFile
    Write-Step "2. 准备 Windows Python 虚拟环境 (.venv)"
    $venvDir = Join-Path $ProjectRoot ".venv"
    $venvPy  = Join-Path $venvDir "Scripts\python.exe"
    $macBin  = Join-Path $venvDir "bin"
    if (Test-Path $macBin) {
        Write-Warn "正在清理 macOS 残留 .venv..."
        Remove-Item $venvDir -Recurse -Force
    }
    if (-not (Test-Path $venvPy)) {
        $sysPy = Find-PythonCommand
        & $sysPy.Exe @($sysPy.Args + @("-m", "venv", $venvDir))
        if ($LASTEXITCODE -ne 0) { throw "创建 .venv 失败" }
        Write-Ok "Windows .venv 创建完成"
    }

    & $venvPy -m pip install --upgrade pip -q
    Write-Host "  正在安装后端依赖 (server[dev])..." -ForegroundColor Cyan
    & $venvPy -m pip install -e ".\server[dev]"
    if ($LASTEXITCODE -ne 0) { throw "后端 Python 依赖安装失败" }
    Write-Ok "后端依赖就绪"

    Write-Step "3. 准备 Web 前端依赖 (apps\web)"
    $webDir = Join-Path $ProjectRoot "apps\web"
    $nmDir  = Join-Path $webDir "node_modules"
    # 检测是否存在 macOS 原生二进制残留（缺少 win32 esbuild）
    $needNpmInstall = (-not (Test-Path $nmDir))
    if (-not $needNpmInstall) {
        $hasDarwinEsbuild = Test-Path (Join-Path $nmDir "@esbuild\darwin-arm64")
        $hasWinEsbuild    = Test-Path (Join-Path $nmDir "@esbuild\win32-x64")
        if ($hasDarwinEsbuild -and -not $hasWinEsbuild) {
            Write-Warn "检测到 macOS 残留 node_modules，正在清理并按 Windows 平台重装..."
            Remove-Item $nmDir -Recurse -Force
            $needNpmInstall = $true
        }
    }
    if ($needNpmInstall) {
        Push-Location $webDir
        try {
            & npm ci
            if ($LASTEXITCODE -ne 0) { & npm install }
            if ($LASTEXITCODE -ne 0) { throw "Web 前端依赖安装失败" }
        } finally {
            Pop-Location
        }
    }
    Write-Ok "Web 前端依赖就绪"

    Write-Step "4. 初始化本地 SQLite 数据库并启动全栈开发服务 (run.py)"
    & $venvPy "scripts\init_db.py" "--target" "sqlite" "init"
    if ($SeedDemo) {
        Write-Warn "本地源码模式下请等待 run.py 启动后，另开终端执行: .\scripts\windows\db_tool.ps1 -Action reset -Target sqlite -Seed"
    }

    $lanIp = Get-LanIpv4
    Write-Ok "即将拉起本地服务 (Web :5173 / API :8000)，局域网 IP: $lanIp"
    Write-Ok "默认账号: admin / AdminPass2026（按 Ctrl+C 停止全部子服务）"
    & $venvPy "run.py"
}

try {
    Test-Prerequisites
    if ($CheckOnly) {
        Write-Step "环境体检完成（仅检查模式，未启动服务）"
        exit 0
    }
    if ($Mode -eq "docker") {
        Start-DockerMode
    } else {
        Start-LocalMode
    }
} catch {
    Write-Err $_.Exception.Message
    exit 1
}
