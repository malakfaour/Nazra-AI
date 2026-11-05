# One-command start (Windows PowerShell):  .\scripts\start.ps1
# Starts MediaMTX + Postgres (Docker), then runs the backend on port 8000.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example - edit it if needed." -ForegroundColor Yellow
}

Write-Host "Starting MediaMTX + Postgres..." -ForegroundColor Cyan
Push-Location infra
docker compose --env-file ../.env up -d
Pop-Location

Write-Host "Starting backend on http://localhost:8000/docs (Ctrl+C to stop)" -ForegroundColor Cyan
Set-Location backend
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
