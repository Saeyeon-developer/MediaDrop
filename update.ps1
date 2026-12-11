$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot ".uv-cache"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "uv를 찾을 수 없습니다. https://docs.astral.sh/uv/ 에서 uv를 설치해 주세요." -ForegroundColor Red
  exit 1
}

Write-Host "yt-dlp를 최신 버전으로 업데이트합니다..." -ForegroundColor Cyan
uv lock --upgrade-package yt-dlp
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv sync --frozen
if ($LASTEXITCODE -eq 0) { Write-Host "업데이트가 완료되었습니다." -ForegroundColor Green }
exit $LASTEXITCODE
