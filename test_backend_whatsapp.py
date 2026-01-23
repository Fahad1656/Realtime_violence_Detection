# Test Backend WhatsApp Integration
# This simulates what the backend does when sending a violence alert

import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

# Set test location for camera
os.environ["CAMERA_CAM1_LOCATION"] = "Main Building Entrance, GPS: 23.8103° N, 90.4125° E"

from backend_fastapi import send_whatsapp_message_sync
from pathlib import Path
from datetime import datetime, timezone, timedelta

print("=" * 60)
print("Backend WhatsApp Integration Test - Formatted Message")
print("=" * 60)
print()

# Test video file
base_dir = Path(__file__).resolve().parent
video_path = base_dir / "violence_events" / "violence_event_20260114_143413.mp4"

if not video_path.exists():
    print(f"ERROR: Test video not found: {video_path}")
    sys.exit(1)

print(f"Test video: {video_path}")
print(f"File size: {video_path.stat().st_size / (1024*1024):.2f} MB")
print()

# Test recipients
recipients = ["8801771551656"]

# Simulate the alert message format with timing
bdt_tz = timezone(timedelta(hours=6))
now = datetime.now(bdt_tz)
start_time = now.strftime("%Y-%m-%d %H:%M:%S BDT")
duration = 12.5

# Test "Not Violent" message
print("=" * 60)
print("Test 1: NOT VIOLENT (Nothing Serious)")
print("=" * 60)
message_not_violent = (
    f"✅ False Alarm ✅\n"
    f"\n"
    f"📹 Camera: cam1\n"
    f"🔴 Severity: Nothing Serious\n"
    f"⏰ Start Time: {start_time}\n"
    f"⏱️ Duration: {duration:.1f} seconds\n"
    f"📍 Location: Main Building Entrance, GPS: 23.8103° N, 90.4125° E\n"
    f"\n"
    f"AI Verdict: not violent\n"
    f"Video evidence attached below ⬇️"
)

print("\nMessage Preview:")
print("-" * 60)
print(message_not_violent)
print("-" * 60)
print()

result = send_whatsapp_message_sync(message_not_violent, recipients, [str(video_path)])

if result.get("error"):
    print(f"❌ FAILED: {result['error']}")
elif result.get("data"):
    data = result["data"]
    success = data.get("success", 0)
    total = data.get("total", 0)
    if success == total:
        print(f"✅ SUCCESS: Sent to {success}/{total} recipients")
    else:
        print(f"⚠️  PARTIAL: Sent to {success}/{total} recipients")

print()
print("=" * 60)
print("Test 2: VIOLENT (Very Serious)")
print("=" * 60)

# Test "Violent" message
message_violent = (
    f"🚨 VIOLENCE DETECTED 🚨\n"
    f"\n"
    f"📹 Camera: cam1\n"
    f"🔴 Severity: ⚠️ VERY SERIOUS ⚠️\n"
    f"⏰ Start Time: {start_time}\n"
    f"⏱️ Duration: {duration:.1f} seconds\n"
    f"📍 Location: Main Building Entrance, GPS: 23.8103° N, 90.4125° E\n"
    f"\n"
    f"AI Verdict: violent\n"
    f"Video evidence attached below ⬇️"
)

print("\nMessage Preview:")
print("-" * 60)
print(message_violent)
print("-" * 60)
print("\nSending in 3 seconds...")
import time
time.sleep(3)

result = send_whatsapp_message_sync(message_violent, recipients, [str(video_path)])

if result.get("error"):
    print(f"❌ FAILED: {result['error']}")
elif result.get("data"):
    data = result["data"]
    success = data.get("success", 0)
    total = data.get("total", 0)
    if success == total:
        print(f"✅ SUCCESS: Sent to {success}/{total} recipients")
    else:
        print(f"⚠️  PARTIAL: Sent to {success}/{total} recipients")

