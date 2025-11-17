# Requires: Docker Desktop (WSL2) on Windows
# Usage: Right-click → Run with PowerShell (or double-click run.bat)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Go to this script directory
Set-Location -Path (Split-Path -Parent $MyInvocation.MyCommand.Path)

function Ensure-Folder($p) {
  if (-not (Test-Path -Path $p)) {
    New-Item -ItemType Directory -Force -Path $p | Out-Null
  }
}

Write-Host "=== MakeTxt_And_Upload launcher ===" -ForegroundColor Cyan

# Quick Docker check
try {
  docker version | Out-Null
} catch {
  Write-Host "Docker Desktop가 설치/실행되어 있지 않습니다. 먼저 Docker Desktop을 설치 후 실행해 주세요." -ForegroundColor Yellow
  Write-Host "다운로드: https://www.docker.com/products/docker-desktop/"
  exit 1
}

# Prepare data folders
Ensure-Folder ".\data"
Ensure-Folder ".\data\output"
Ensure-Folder ".\data\ssh"

if (-not (Test-Path ".\data\ssh\id_ed25519")) {
  Write-Host "[알림] 업로드용 SSH 키(.\data\ssh\id_ed25519)가 없습니다. 필요 시 생성/복사해 주세요." -ForegroundColor Yellow
}

Write-Host "컨테이너를 빌드/실행합니다..." -ForegroundColor Green

# Compose up
docker compose up -d --build
if ($LASTEXITCODE -ne 0) {
  Write-Host "실행 실패. docker compose 로그를 확인하세요." -ForegroundColor Red
  exit 1
}

Start-Sleep -Seconds 2

Write-Host "브라우저를 열고 대시보드에 접속합니다: http://localhost:8080" -ForegroundColor Green
try {
  Start-Process "http://localhost:8080"
} catch {
  Write-Host "브라우저 자동 열기 실패. 수동으로 http://localhost:8080 접속하세요." -ForegroundColor Yellow
}

Write-Host "완료." -ForegroundColor Cyan


