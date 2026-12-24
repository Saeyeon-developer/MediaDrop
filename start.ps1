$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot ".uv-cache"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "uv를 찾을 수 없습니다. https://docs.astral.sh/uv/ 에서 uv를 설치해 주세요." -ForegroundColor Red
  exit 1
}

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Write-Host "FFmpeg가 없어 이미지 저장만 가능합니다. 영상과 오디오를 저장하려면 FFmpeg를 설치해 주세요." -ForegroundColor Yellow
}

Write-Host "MediaDrop을 준비하고 있습니다..." -ForegroundColor Cyan
uv sync --frozen
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# 창 없이 실행한다. 브라우저 탭을 닫으면 스스로 꺼진다.
if (Get-Command uvw -ErrorAction SilentlyContinue) {
  $server = Start-Process uvw -ArgumentList "run", "--frozen", "python", "server.py" -PassThru
  $null = $server.Handle  # 이 줄이 있어야 ExitCode를 읽을 수 있다.
  if (-not $server.WaitForExit(2000) -or $server.ExitCode -eq 0) { exit 0 }
}

# 바로 꺼졌다면 오류가 보이도록 이 창에서 다시 실행한다.
uv run --frozen python server.py
exit $LASTEXITCODE
