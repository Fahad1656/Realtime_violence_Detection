# WhatsApp Alert Configuration Guide

## ✅ What's Working Now

Your WhatsApp alerts now include:
- ✅ Clear severity levels: "Nothing Serious" or "VERY SERIOUS"
- ✅ Start timing in BDT timezone
- ✅ Event duration
- ✅ Camera ID
- ✅ AI verdict (from Gemini)
- ✅ Video evidence attached as document
- ✅ Location support (when configured)

## Message Format

### For "Not Violent" (False Alarm)
```
✅ False Alarm ✅

📹 Camera: cam1
🔴 Severity: Nothing Serious
⏰ Start Time: 2026-01-14 15:05:57 BDT
⏱️ Duration: 12.5 seconds
📍 Location: Main Building Entrance, GPS: 23.8103° N, 90.4125° E

AI Verdict: not violent
Video evidence attached below ⬇️
```

### For "Violent" (Very Serious)
```
🚨 VIOLENCE DETECTED 🚨

📹 Camera: cam1
🔴 Severity: ⚠️ VERY SERIOUS ⚠️
⏰ Start Time: 2026-01-14 15:05:57 BDT
⏱️ Duration: 12.5 seconds
📍 Location: Main Building Entrance, GPS: 23.8103° N, 90.4125° E

AI Verdict: violent
Video evidence attached below ⬇️
```

## How to Add Locations for Your Cameras

### Option 1: Edit .env file

Add location for each camera in the `.env` file:

```env
# Camera locations
CAMERA_CAM1_LOCATION="Main Entrance, GPS: 23.8103° N, 90.4125° E"
CAMERA_CAM2_LOCATION="Parking Lot, Dhaka"
CAMERA_CAM3_LOCATION="Building A, Level 3"
```

**Note:** Use the camera ID in uppercase. For example:
- `cam1` → `CAMERA_CAM1_LOCATION`
- `cam2` → `CAMERA_CAM2_LOCATION`
- `front_gate` → `CAMERA_FRONT_GATE_LOCATION`

### Option 2: Get GPS from Google Maps

1. Open Google Maps
2. Right-click on your camera location
3. Click the coordinates (e.g., "23.8103, 90.4125")
4. Copy the coordinates
5. Add to .env: `CAMERA_CAM1_LOCATION="Your Address, GPS: 23.8103° N, 90.4125° E"`

### Option 3: Use Address Only

```env
CAMERA_CAM1_LOCATION="Main Building Entrance, Gulshan, Dhaka"
```

## How to Add More Recipients

### Option 1: Via API (Recommended)

Send POST request to `http://localhost:8000/whatsapp/recipients`:

```json
{
  "numbers": [
    "8801771551656",
    "8801234567890",
    "8809876543210"
  ]
}
```

### Option 2: Edit recipients.json directly

Edit `data/recipients.json`:

```json
[
  "8801771551656@c.us",
  "8801234567890@c.us",
  "8809876543210@c.us"
]
```

**Maximum:** 3 recipients allowed (configurable in backend_fastapi.py)

## Testing

Run the test script to see both message formats:

```bash
python test_backend_whatsapp.py
```

This will send two test messages:
1. "Nothing Serious" message
2. "Very Serious" message

Both with video evidence attached.

## Troubleshooting

### If message doesn't show properly
- Check that WhatsApp service is running: `http://localhost:3000/wa/status`
- Verify recipient number is valid WhatsApp number
- Check backend logs for errors

### If location doesn't appear
- Make sure you added `CAMERA_<CAMERA_ID>_LOCATION` to .env file
- Restart backend after editing .env
- Camera ID must match exactly (case-sensitive in .env, uppercase)

### If video doesn't send
- Videos are sent as documents (not inline video)
- Make sure video file exists in `violence_events` folder
- Check WhatsApp logs: `WhatsApp-Web-JS/logs/*.log`
