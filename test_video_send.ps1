# Test Video Send Script
# This script tests sending a video through WhatsApp API

$API_KEY = "samunu_652bd379e0962ea14432c80715ebe13bdac43e818d2f2a72c9eef7c41992ce46"
$API_URL = "http://localhost:3000/send-message"
$RECIPIENT = "8801771551656@c.us"
$VIDEO_PATH = "E:/teton_movinet/violence_detection/violence_events/violence_event_20260114_143413.mp4"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "WhatsApp Video Send Test" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Check if video file exists
if (!(Test-Path $VIDEO_PATH)) {
    Write-Host "ERROR: Video file not found: $VIDEO_PATH" -ForegroundColor Red
    exit 1
}

$fileSize = (Get-Item $VIDEO_PATH).Length / 1MB
Write-Host "Video file: $(Split-Path $VIDEO_PATH -Leaf)" -ForegroundColor Yellow
Write-Host "File size: $([math]::Round($fileSize, 2)) MB" -ForegroundColor Yellow
Write-Host ""

# Check WhatsApp service status
try {
    $status = Invoke-RestMethod -Uri "http://localhost:3000/wa/status" -Method Get -TimeoutSec 5
    Write-Host "WhatsApp Status:" -ForegroundColor Green
    Write-Host "  Connected: $($status.connected)" -ForegroundColor $(if ($status.connected) {"Green"} else {"Red"})
    Write-Host "  Ready: $($status.ready)" -ForegroundColor $(if ($status.ready) {"Green"} else {"Red"})
    Write-Host "  User: $($status.user)" -ForegroundColor Green
    Write-Host ""
    
    if (!$status.ready) {
        Write-Host "ERROR: WhatsApp service is not ready!" -ForegroundColor Red
        exit 1
    }
} catch {
    Write-Host "ERROR: Cannot connect to WhatsApp service: $_" -ForegroundColor Red
    exit 1
}

# Prepare request
$headers = @{
    "Content-Type" = "application/json"
    "x-api-key" = $API_KEY
}

$body = @{
    id = @($RECIPIENT)
    message = "Test: Violence Detection Video (3.93 MB)"
    filePaths = @($VIDEO_PATH)
} | ConvertTo-Json

Write-Host "Sending video to $RECIPIENT ..." -ForegroundColor Cyan
Write-Host "This may take up to 3 minutes with retry logic..." -ForegroundColor Yellow
Write-Host ""

$startTime = Get-Date

try {
    # Send with 5-minute timeout
    $result = Invoke-RestMethod -Uri $API_URL -Method Post -Headers $headers -Body $body -TimeoutSec 300
    
    $endTime = Get-Date
    $duration = ($endTime - $startTime).TotalSeconds
    
    Write-Host "========================================" -ForegroundColor Green
    Write-Host "Send Complete!" -ForegroundColor Green
    Write-Host "========================================" -ForegroundColor Green
    Write-Host "Duration: $([math]::Round($duration, 1)) seconds" -ForegroundColor Green
    Write-Host ""
    Write-Host "Result:" -ForegroundColor Cyan
    $result | ConvertTo-Json -Depth 5 | Write-Host
    Write-Host ""
    
    if ($result.data.success -gt 0) {
        Write-Host "SUCCESS: Video sent to $($result.data.success)/$($result.data.total) recipients!" -ForegroundColor Green
    } else {
        Write-Host "FAILED: Video not sent. Errors:" -ForegroundColor Red
        $result.data.errors | ForEach-Object {
            Write-Host "  - $($_.id): $($_.error)" -ForegroundColor Red
        }
    }
    
} catch {
    Write-Host "========================================" -ForegroundColor Red
    Write-Host "ERROR During Send" -ForegroundColor Red
    Write-Host "========================================" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Check WhatsApp service logs for details:" -ForegroundColor Yellow
    Write-Host "  Get-Content E:\teton_movinet\violence_detection\WhatsApp-Web-JS\logs\*.log -Tail 20" -ForegroundColor Yellow
    exit 1
}
