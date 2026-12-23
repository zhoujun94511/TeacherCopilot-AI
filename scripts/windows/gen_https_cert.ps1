<#
.SYNOPSIS
  Generate a self-signed / LAN SAN HTTPS certificate for TeacherCopilot-AI Nginx deployment.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\windows\gen_https_cert.ps1 -TargetHost 192.168.1.100 -Days 365
#>
param(
    [string]$TargetHost = "localhost",
    [int]$Days = 365,
    [string]$OutDir = "deploy\nginx\certs"
)

$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$openssl = Get-Command openssl -ErrorAction SilentlyContinue
if (-not $openssl) {
    throw "openssl not found on PATH. Install Git for Windows (includes openssl) or OpenSSL for Windows."
}

$san = "DNS:localhost,IP:127.0.0.1"
if ($TargetHost -match '^\d+\.\d+\.\d+\.\d+$') {
    $san = "$san,IP:$TargetHost"
} elseif ($TargetHost -ne "localhost") {
    $san = "$san,DNS:$TargetHost"
}

$keyFile = Join-Path $OutDir "privkey.pem"
$certFile = Join-Path $OutDir "fullchain.pem"

Write-Host "[https-cert] Generating RSA-2048 certificate for $TargetHost (SAN: $san, $Days days)..."
& $openssl.Source req -x509 -nodes -newkey rsa:2048 `
    -keyout $keyFile `
    -out $certFile `
    -days $Days `
    -subj "/CN=$TargetHost/O=TeacherCopilot-AI" `
    -addext "subjectAltName=$san"

Write-Host "[https-cert] Generated:"
Write-Host "  Certificate : $certFile"
Write-Host "  Private Key : $keyFile"
Write-Host "[https-cert] Mount $OutDir to /etc/nginx/certs and enable the 443 server block in deploy/nginx/nginx.conf."
