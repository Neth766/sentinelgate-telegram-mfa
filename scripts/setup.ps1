# SentinelGate local setup for Windows PowerShell. No admin rights or global installs required.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "==> Checking prerequisites" -ForegroundColor Cyan
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "Python 3.11+ not found. Install it from https://www.python.org/downloads/ (per-user install is fine)." }
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { throw "Node.js 20+ not found. Install it from https://nodejs.org/." }
python --version; node --version

Write-Host "==> Backend: virtual environment and dependencies" -ForegroundColor Cyan
Set-Location "$root\backend"
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip | Out-Null
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Windows Smart App Control / WDAC may block SQLAlchemy's optional compiled extensions.
& .\.venv\Scripts\python.exe -c "import sqlalchemy.orm" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "    SQLAlchemy C extensions blocked; reinstalling pure-Python build" -ForegroundColor Yellow
  $env:DISABLE_SQLALCHEMY_CEXT = "1"
  & .\.venv\Scripts\python.exe -m pip install --force-reinstall --no-deps --no-binary sqlalchemy sqlalchemy
}

if (-not (Test-Path ".env")) { & .\.venv\Scripts\python.exe -m app.cli init-env } else { Write-Host "    .env exists, keeping it" }
& .\.venv\Scripts\python.exe -m app.cli migrate

Write-Host "==> Frontend dependencies" -ForegroundColor Cyan
Set-Location "$root\frontend"
npm install --no-fund --no-audit

Set-Location $root
Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "  Terminal 1:  cd backend; .\.venv\Scripts\python -m app.cli serve"
Write-Host "  Terminal 2:  cd frontend; npm run dev"
Write-Host "  Open:        http://localhost:5173"
Write-Host "  Optional:    cd backend; .\.venv\Scripts\python -m app.cli seed-demo"
