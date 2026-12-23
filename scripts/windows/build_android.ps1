<#
.SYNOPSIS
    TeacherCopilot-AI Android 一键打包脚本（Windows PowerShell，支持 Debug / Release、APK / AAB、真机一键安装）
.EXAMPLE
    .\scripts\windows\build_android.ps1
    .\scripts\windows\build_android.ps1 -BuildType debug -UseLanIp -Install
    .\scripts\windows\build_android.ps1 -BuildType release -ApiUrl "https://api.school.edu.cn/api/v1"
    .\scripts\windows\build_android.ps1 -BuildType release -Format aab -RunTests
#>
[CmdletBinding()]
param(
    [ValidateSet("debug", "release")]
    [string]$BuildType = "debug",
    [ValidateSet("apk", "aab")]
    [string]$Format = "apk",
    [string]$ApiUrl = "",
    [switch]$UseLanIp,
    [switch]$Install,
    [switch]$RunTests
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

try {
    [Console]::InputEncoding  = [System.Text.Encoding]::UTF8
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$AndroidDir  = Join-Path $ProjectRoot "apps\android"
$DistDir     = Join-Path $ProjectRoot "dist\android"

function Write-Ok([string]$Msg)   { Write-Host "  [OK]   $Msg" -ForegroundColor Green }
function Write-Warn([string]$Msg) { Write-Host "  [WARN] $Msg" -ForegroundColor Yellow }
function Write-Err([string]$Msg)  { Write-Host "  [ERR]  $Msg" -ForegroundColor Red }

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
    return "127.0.0.1"
}

function Normalize-ApiUrl([string]$Raw) {
    $u = $Raw.Trim()
    if (-not $u) { return "" }
    if ($u -notmatch "^https?://") {
        if ($u -notmatch ":\d+(/|$)") { $u = "${u}:8080" }
        $u = "http://$u"
    }
    $u = $u.TrimEnd("/")
    if ($u -notmatch "/api/v1$") { $u = "$u/api/v1" }
    return $u
}

Write-Host "============================================================" -ForegroundColor DarkCyan
Write-Host "  TeacherCopilot-AI Android 一键打包 ($BuildType / $Format)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor DarkCyan

# 1. 检测 Gradle 命令
$gradlewBat = Join-Path $AndroidDir "gradlew.bat"
if (Test-Path $gradlewBat) {
    $gradleExe = $gradlewBat
} elseif (Get-Command "gradle" -ErrorAction SilentlyContinue) {
    $gradleExe = "gradle"
} else {
    Write-Err "未找到 gradle 或 gradlew.bat，请安装 Gradle 或通过 Android Studio 打开 apps\android。"
    exit 1
}
Write-Ok "Gradle: $gradleExe"

# 2. 清理 macOS 残留 local.properties，并自动探测 Windows Android SDK
$localProps = Join-Path $AndroidDir "local.properties"
if (Test-Path $localProps) {
    $lpRaw = Get-Content $localProps -Raw -ErrorAction SilentlyContinue
    if ($lpRaw -match "/Users/|/Library/") {
        Write-Warn "检测到 macOS 残留 local.properties，正在自动移除..."
        Remove-Item $localProps -Force
    }
}
if (-not (Test-Path $localProps)) {
    $sdkCandidates = @(
        $env:ANDROID_HOME,
        $env:ANDROID_SDK_ROOT,
        (Join-Path $env:LOCALAPPDATA "Android\Sdk")
    ) | Where-Object { $_ -and (Test-Path $_) }
    $sdkDir = $sdkCandidates | Select-Object -First 1
    if ($sdkDir) {
        $escapedSdk = $sdkDir.Replace("\", "\\").Replace(":", "\:")
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($localProps, "sdk.dir=$escapedSdk`n", $utf8NoBom)
        Write-Ok "已自动生成 local.properties -> $sdkDir"
    } else {
        Write-Warn "未自动检测到 Android SDK，如构建提示缺少 SDK 请先安装 Android Studio 或设置 ANDROID_HOME。"
    }
}

# 3. 组装 Gradle 参数
$gradleArgs = @()
if ($RunTests) {
    $gradleArgs += @(":sync:test", ":app:testDebugUnitTest")
}

$capType = if ($BuildType -eq "release") { "Release" } else { "Debug" }
$taskName = if ($Format -eq "aab") { ":app:bundle$capType" } else { ":app:assemble$capType" }
$gradleArgs += $taskName

$resolvedUrl = ""
if ($ApiUrl) {
    $resolvedUrl = Normalize-ApiUrl $ApiUrl
} elseif ($UseLanIp -and $BuildType -eq "debug") {
    $lanIp = Get-LanIpv4
    $resolvedUrl = "http://${lanIp}:8080/api/v1"
}

if ($resolvedUrl) {
    $propKey = if ($BuildType -eq "release") { "TC_PROD_API_BASE_URL" } else { "TC_DEV_API_BASE_URL" }
    $gradleArgs += "-P${propKey}=$resolvedUrl"
    Write-Ok "注入后端地址 ($propKey): $resolvedUrl"
}

if ($BuildType -eq "release") {
    $relProps = Join-Path $AndroidDir "release.properties"
    if (-not (Test-Path $relProps) -and -not $env:TC_RELEASE_STORE_FILE) {
        Write-Warn "未检测到 apps\android\release.properties（可参考 release.properties.example 配置正式域名与签名密钥），当前将产出未签名 Release 包。"
    }
}

# 4. 执行构建
Write-Host "  执行: $gradleExe $($gradleArgs -join ' ')" -ForegroundColor Cyan
Push-Location $AndroidDir
try {
    & $gradleExe @gradleArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Gradle 构建失败 (ExitCode=$LASTEXITCODE)"
    }
} finally {
    Pop-Location
}

# 5. 定位产物并归档至 dist\android\
if ($Format -eq "aab") {
    $outSearchDir = Join-Path $AndroidDir "app\build\outputs\bundle\$BuildType"
    $artifact = Get-ChildItem -Path $outSearchDir -Filter "*.aab" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
} else {
    $outSearchDir = Join-Path $AndroidDir "app\build\outputs\apk\$BuildType"
    $artifact = Get-ChildItem -Path $outSearchDir -Filter "*.apk" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
}

if (-not $artifact) {
    Write-Err "构建完成但未在 $outSearchDir 找到输出产物。"
    exit 1
}

New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
$stamp = Get-Date -Format "yyyyMMdd_HHmm"
$destName = "TeacherCopilot-$BuildType-$stamp.$Format"
$destPath = Join-Path $DistDir $destName
Copy-Item -Path $artifact.FullName -Destination $destPath -Force

$sizeMB = [math]::Round($artifact.Length / 1MB, 2)
$sha256 = (Get-FileHash -Path $destPath -Algorithm SHA256).Hash.ToLower()

Write-Host ""
Write-Ok "构建成功！"
Write-Ok "产物路径: $destPath"
Write-Ok "文件体积: $sizeMB MB"
Write-Ok "SHA-256:  $sha256"

# 6. 可选一键安装到已连接 ADB 真机
if ($Install) {
    if ($Format -ne "apk") {
        Write-Warn "-Install 仅支持 APK 格式（当前为 AAB），已跳过真机安装。"
    } elseif (-not (Get-Command "adb" -ErrorAction SilentlyContinue)) {
        Write-Warn "未在 PATH 中找到 adb，无法自动安装。请手动安装: $destPath"
    } else {
        Write-Host "  正在通过 ADB 安装到已连接设备..." -ForegroundColor Cyan
        & adb install -r $destPath
        if ($LASTEXITCODE -eq 0) {
            & adb shell am start -n "com.teachercopilot.app/.MainActivity" >$null 2>&1
            Write-Ok "已安装并拉起 TeacherCopilot！"
        } else {
            Write-Warn "adb install 失败（若为未签名 Release 包请先在 release.properties 中配置签名密钥）。"
        }
    }
}
