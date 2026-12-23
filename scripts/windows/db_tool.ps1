<#
.SYNOPSIS
    TeacherCopilot-AI Windows 数据库一键维护与备份还原包装脚本
.EXAMPLE
    .\scripts\windows\db_tool.ps1 -Action status
    .\scripts\windows\db_tool.ps1 -Action backup -Tag before-upgrade
    .\scripts\windows\db_tool.ps1 -Action restore
    .\scripts\windows\db_tool.ps1 -Action reset -Seed
#>
[CmdletBinding()]
param(
    [ValidateSet("status", "init", "backup", "restore", "clear", "reset", "list-backups", "vacuum")]
    [string]$Action = "status",
    [ValidateSet("auto", "docker", "sqlite")]
    [string]$Target = "auto",
    [string]$Tag = "",
    [string]$BackupFile = "",
    [switch]$Seed,
    [switch]$KeepAdmin,
    [switch]$Yes
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

try {
    [Console]::InputEncoding  = [System.Text.Encoding]::UTF8
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $ProjectRoot

$pyExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$pyPrefixArgs = @()
if (-not (Test-Path $pyExe)) {
    if (Get-Command "python" -ErrorAction SilentlyContinue) {
        $pyExe = "python"
    } elseif (Get-Command "py" -ErrorAction SilentlyContinue) {
        $pyExe = "py"
        $pyPrefixArgs = @("-3")
    } else {
        Write-Host "[ERR] 未找到 Python 3.11+，请先安装 Python 或运行 setup_and_start.ps1。" -ForegroundColor Red
        exit 1
    }
}

$cmdArgs = @()
$cmdArgs += $pyPrefixArgs
$cmdArgs += @("scripts\init_db.py", "--target", $Target)
if ($Yes) { $cmdArgs += "-y" }
$cmdArgs += $Action

switch ($Action) {
    "backup" {
        if ($Tag) { $cmdArgs += @("--name", $Tag) }
    }
    "restore" {
        if ($BackupFile) { $cmdArgs += $BackupFile } else { $cmdArgs += "--latest" }
    }
    "clear" {
        if ($KeepAdmin) { $cmdArgs += "--keep-admin" }
    }
    "reset" {
        if ($Seed) { $cmdArgs += "--seed" }
    }
}

Write-Host "执行命令: $pyExe $($cmdArgs -join ' ')" -ForegroundColor Cyan
& $pyExe @cmdArgs
exit $LASTEXITCODE
