<#
.SYNOPSIS
    TeacherCopilot-AI Windows 一键停止脚本
.DESCRIPTION
    默认安全停止 Docker Compose 容器（保留数据库与 MinIO 数据卷）。
    传入 -RemoveVolumes 时会二次确认后再清空容器数据卷。
#>
[CmdletBinding()]
param(
    [switch]$RemoveVolumes,
    [switch]$KillLocalDev
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

try {
    [Console]::InputEncoding  = [System.Text.Encoding]::UTF8
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $ProjectRoot

$composeFile = Join-Path $ProjectRoot "deploy\docker-compose.yml"
$envFile = Join-Path $ProjectRoot ".env"

if (Get-Command "docker" -ErrorAction SilentlyContinue) {
    & docker info >$null 2>&1
    if ($LASTEXITCODE -eq 0) {
        $argsList = @("compose")
        if (Test-Path $envFile) { $argsList += @("--env-file", $envFile) }
        $argsList += @("-f", $composeFile, "down")
        if ($RemoveVolumes) {
            Write-Host "[WARN] 您指定了 -RemoveVolumes，这会清空 Docker 中的数据库、Redis 与 MinIO 存储卷！" -ForegroundColor Yellow
            $ans = Read-Host "确认永久删除数据卷请输入 YES"
            if ($ans -ne "YES") {
                Write-Host "已取消删除数据卷，仅停止容器。" -ForegroundColor Cyan
            } else {
                $argsList += "-v"
            }
        }
        Write-Host "正在停止 TeacherCopilot-AI Docker 服务..." -ForegroundColor Cyan
        & docker @argsList
        if ($LASTEXITCODE -eq 0) {
            Write-Host "[OK] Docker 服务已安全停止。" -ForegroundColor Green
        }
    } else {
        Write-Host "[INFO] Docker Desktop 当前未运行，跳过容器停止。" -ForegroundColor DarkGray
    }
}

if ($KillLocalDev) {
    Write-Host "正在检查并清理本地开发端口 (8000 / 5173 / 8090 / 8867)..." -ForegroundColor Cyan
    foreach ($port in @(8000, 5173, 8090, 8867)) {
        try {
            $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
            foreach ($c in $conns) {
                $proc = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
                if ($proc -and $proc.ProcessName -match "python|node") {
                    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
                    Write-Host "  [OK] 已停止端口 $port 进程: $($proc.ProcessName) (PID=$($proc.Id))" -ForegroundColor Green
                }
            }
        } catch {}
    }
}
