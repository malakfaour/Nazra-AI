# One-command start (Windows PowerShell):  .\scripts\start.ps1
# Starts memory ingestion as well as MediaMTX, Postgres, and the backend.
# The grabber waits for an authorized phone stream; it does not open a camera.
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

$visionPython = Join-Path $root 'vision\.venv\Scripts\python.exe'
$backendPython = Join-Path $root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $visionPython) -or -not (Test-Path -LiteralPath $backendPython)) {
    throw 'Backend and Vision Python environments are required. Install their requirements first.'
}
$logDir = Join-Path $root 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$runId = Get-Date -Format 'yyyyMMdd-HHmmss'
$visionProc = $null
$grabberProc = $null
try {
    $visionListening = Get-NetTCPConnection -State Listen -LocalPort 8001 -ErrorAction SilentlyContinue
    if (-not $visionListening) {
        Write-Host 'Starting Vision API (memory indexing)...' -ForegroundColor Cyan
        $visionProc = Start-Process -FilePath $visionPython -WorkingDirectory (Join-Path $root 'vision') `
            -ArgumentList @('-u','-m','uvicorn','api:create_app','--factory','--host','0.0.0.0','--port','8001') `
            -RedirectStandardOutput (Join-Path $logDir "vision-$runId.out.log") `
            -RedirectStandardError (Join-Path $logDir "vision-$runId.err.log") `
            -WindowStyle Hidden -PassThru
    }
    $deadline = (Get-Date).AddMinutes(3)
    $visionReady = $false
    while ((Get-Date) -lt $deadline) {
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8001/health' -TimeoutSec 2
            if ($health.status -eq 'ok') {
                $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8001/frames?limit=1' -TimeoutSec 5
                $visionReady = $true
                break
            }
        } catch { }
        if ($visionProc -and $visionProc.HasExited) { break }
        Start-Sleep -Seconds 2
    }
    if (-not $visionReady) { throw "Vision API did not become ready. Check logs\vision-$runId.err.log" }

    $existingGrabber = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'grabber\.py' }
    if (-not $existingGrabber) {
        Write-Host 'Starting frame grabber (waits for phone stream)...' -ForegroundColor Cyan
        $grabberProc = Start-Process -FilePath $visionPython -WorkingDirectory (Join-Path $root 'vision') `
            -ArgumentList @('-u','grabber.py') `
            -RedirectStandardOutput (Join-Path $logDir "grabber-$runId.out.log") `
            -RedirectStandardError (Join-Path $logDir "grabber-$runId.err.log") `
            -WindowStyle Hidden -PassThru
        Start-Sleep -Seconds 2
        if ($grabberProc.HasExited) { throw "Frame grabber exited. Check logs\grabber-$runId.err.log" }
    }

    Write-Host 'Starting backend on http://localhost:8000/docs (Ctrl+C to stop)' -ForegroundColor Cyan
    Set-Location (Join-Path $root 'backend')
    & $backendPython -m uvicorn app.main:app --host 0.0.0.0 --port 8000
} finally {
    Set-Location $root
    if ($grabberProc -and -not $grabberProc.HasExited) { Stop-Process -Id $grabberProc.Id -ErrorAction SilentlyContinue }
    if ($visionProc -and -not $visionProc.HasExited) { Stop-Process -Id $visionProc.Id -ErrorAction SilentlyContinue }
}
