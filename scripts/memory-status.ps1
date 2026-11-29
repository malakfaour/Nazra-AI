# Development-only, read-only memory health check. Does not print OCR text or images.
$now = (Get-Date).ToUniversalTime()
Write-Host "NAZRA_MEMORY_STATUS checked_at_utc=$($now.ToString('o'))"

try {
    $paths = Invoke-RestMethod -Uri 'http://127.0.0.1:9997/v3/paths/list' -TimeoutSec 3
    $phone = @($paths.items | Where-Object { $_.name -eq 'phone' })
    Write-Host "MediaMTX reachable=true phone_stream_ready=$([bool]($phone | Where-Object ready))"
} catch {
    if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 401) {
        Write-Host 'MediaMTX reachable=true phone_stream_ready=unknown (control API requires authentication)'
    } else {
        Write-Host "MediaMTX reachable=unknown reason=$($_.Exception.GetType().Name)"
    }
}

try {
    $grabber = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction Stop |
        Where-Object { $_.CommandLine -match 'grabber\.py' }
    Write-Host "Frame grabber running=$([bool]$grabber)"
} catch {
    Write-Host "Frame grabber running=unknown reason=$($_.Exception.GetType().Name)"
}

try {
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8001/health' -TimeoutSec 3
    Write-Host "Vision API reachable=$($health.status -eq 'ok')"
} catch {
    Write-Host "Vision API reachable=unknown reason=$($_.Exception.GetType().Name)"
}

try {
    $latest = Invoke-RestMethod -Uri 'http://127.0.0.1:8001/frames?limit=1' -TimeoutSec 10
    if ($latest.frames.Count -gt 0) {
        $stamp = [datetimeoffset]::Parse($latest.frames[0].timestamp)
        $age = [math]::Round(($now - $stamp.UtcDateTime).TotalSeconds)
        Write-Host "PostgreSQL reachable=true latest_id=$($latest.frames[0].id) latest_capture_age_s=$age"
        if ($latest.frames[0].saved_at) {
            $saved = [datetimeoffset]::Parse($latest.frames[0].saved_at)
            $savedAge = [math]::Round(($now - $saved.UtcDateTime).TotalSeconds)
            Write-Host "Latest_captured_frame_saved_age_s=$savedAge"
        } else {
            Write-Host 'Latest_captured_frame_saved_age_s=unknown (Vision API needs restart with current code)'
        }
    } else {
        Write-Host 'PostgreSQL reachable=true observations=0'
    }
    $start = [uri]::EscapeDataString($now.AddMinutes(-5).ToString('o'))
    $recent = Invoke-RestMethod -Uri "http://127.0.0.1:8001/frames?start=$start&limit=500" -TimeoutSec 10
    Write-Host "Observations_last_5_minutes=$($recent.frames.Count)"
} catch {
    Write-Host "PostgreSQL/recent-observations=unknown reason=$($_.Exception.GetType().Name)"
}
