# Test Video Upload via Multipart Form-Data
# This sends the video as an uploaded file instead of a file path

$API_KEY = "samunu_652bd379e0962ea14432c80715ebe13bdac43e818d2f2a72c9eef7c41992ce46"
$API_URL = "http://localhost:3000/send-message"
$RECIPIENT = "8801771551656@c.us"
$VIDEO_PATH = "E:\teton_movinet\violence_detection\violence_events\violence_event_20260114_143413.mp4"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "WhatsApp Video Upload Test (Multipart)" -ForegroundColor Cyan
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

Write-Host "Uploading video to $RECIPIENT via multipart form-data..." -ForegroundColor Cyan
Write-Host "This may take several minutes..." -ForegroundColor Yellow
Write-Host ""

$startTime = Get-Date

try {
    # Create multipart form data
    $boundary = [System.Guid]::NewGuid().ToString()
    $LF = "`r`n"
    
    $bodyLines = (
        "--$boundary",
        "Content-Disposition: form-data; name=`"id[]`"$LF",
        $RECIPIENT,
        "--$boundary",
        "Content-Disposition: form-data; name=`"message`"$LF",
        "Violence Detection Alert - Test Upload",
        "--$boundary",
        "Content-Disposition: form-data; name=`"files`"; filename=`"$(Split-Path $VIDEO_PATH -Leaf)`"",
        "Content-Type: video/mp4$LF",
        [System.Text.Encoding]::UTF8.GetString([System.IO.File]::ReadAllBytes($VIDEO_PATH)),
        "--$boundary--$LF"
    ) -join $LF
    
    $headers = @{
        "x-api-key" = $API_KEY
        "Content-Type" = "multipart/form-data; boundary=$boundary"
    }
    
    # Send with 5-minute timeout
    $result = Invoke-RestMethod -Uri $API_URL -Method Post -Headers $headers -Body $bodyLines -TimeoutSec 300
    
    $endTime = Get-Date
    $duration = ($endTime - $startTime).TotalSeconds
    
    Write-Host "========================================" -ForegroundColor Green
    Write-Host "Upload Complete!" -ForegroundColor Green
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
    Write-Host "ERROR During Upload" -ForegroundColor Red
    Write-Host "========================================" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Check WhatsApp service logs:" -ForegroundColor Yellow
    Write-Host "  Get-Content E:\teton_movinet\violence_detection\WhatsApp-Web-JS\logs\*.log -Tail 20" -ForegroundColor Yellow
    exit 1
}
