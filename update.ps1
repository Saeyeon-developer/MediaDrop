$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot ".uv-cache"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "uv를 찾을 수 없습니다. https://docs.astral.sh/uv/ 에서 uv를 설치해 주세요." -ForegroundColor Red
  exit 1
}

uv run --frozen python engine.py
exit $LASTEXITCODE
