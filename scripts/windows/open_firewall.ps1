<#
.SYNOPSIS
    放行 Windows Defender 防火墙入站端口，供同局域网 Android / iOS 真机直连本机服务
.DESCRIPTION
    放行 Private 网络配置下的 TCP 8080 (Docker Web/API)、8000 (本地 API)、5173 (本地 Vite)。
    需要管理员权限运行；传入 -Remove 可一键移除这些规则。
#>
[CmdletBinding()]
param(
    [switch]$Remove
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

try {
    [Console]::InputEncoding  = [System.Text.Encoding]::UTF8
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Write-Host "正在请求管理员权限以配置 Windows 防火墙..." -ForegroundColor Yellow
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Remove) { $argList += " -Remove" }
    Start-Process powershell.exe -Verb RunAs -ArgumentList $argList
    exit 0
}

$rules = @(
    @{ Name = "TeacherCopilot-Docker-8080"; Port = 8080; Desc = "TeacherCopilot-AI Docker Web/API (8080)" },
    @{ Name = "TeacherCopilot-Dev-API-8000"; Port = 8000; Desc = "TeacherCopilot-AI Local FastAPI (8000)" },
    @{ Name = "TeacherCopilot-Dev-Web-5173"; Port = 5173; Desc = "TeacherCopilot-AI Local Vite Web (5173)" }
)

foreach ($r in $rules) {
    $existing = Get-NetFirewallRule -DisplayName $r.Name -ErrorAction SilentlyContinue
    if ($Remove) {
        if ($existing) {
            Remove-NetFirewallRule -DisplayName $r.Name
            Write-Host "[OK] 已移除防火墙规则: $($r.Name)" -ForegroundColor Green
        } else {
            Write-Host "[SKIP] 规则不存在: $($r.Name)" -ForegroundColor DarkGray
        }
    } else {
        if ($existing) {
            Write-Host "[OK] 防火墙规则已存在: $($r.Name) (TCP $($r.Port))" -ForegroundColor Green
        } else {
            New-NetFirewallRule -DisplayName $r.Name `
                -Description $r.Desc `
                -Direction Inbound `
                -Action Allow `
                -Protocol TCP `
                -LocalPort $r.Port `
                -Profile Private | Out-Null
            Write-Host "[OK] 已放行入站端口 TCP $($r.Port) (仅专用局域网): $($r.Name)" -ForegroundColor Green
        }
    }
}

Write-Host ""
Write-Host "防火墙配置已完成。" -ForegroundColor Cyan
if ($Host.Name -eq "ConsoleHost") {
    Read-Host "按回车键退出"
}
