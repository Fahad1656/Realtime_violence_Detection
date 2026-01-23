# Violence Detection with Person Tracking

## New Features Added

### 1. **Automatic Person Detection When Violence is Detected**
- Uses YOLOv11 nano model for real-time person detection
- Bounding boxes are **only shown when violence score >= 0.7**
- Red bounding boxes highlight all persons in the frame during violent events
- Each person box shows confidence score

### 2. **Violence Event Recording**
- Automatically records violent events to `violence_events/` directory
- Recordings include:
  - Video with annotated bounding boxes
  - Timestamp in filename: `violence_event_YYYYMMDD_HHMMSS.mp4`
  - Cooldown period: continues recording for 30 frames after violence stops
  
### 3. **Works for Both Modes**

#### Upload Video Mode:
- Processes entire video
- Creates annotated version with person detection on violent segments
- Returns violence event timestamps and durations
- Shows annotated video in player

#### RTSP Live Stream Mode:
- Real-time violence detection and person tracking
- Automatic event recording when violence detected
- Displays annotated stream with bounding boxes
- Records events to disk automatically

## Configuration

### Violence Threshold
```python
VIOLENCE_THRESHOLD = 0.7  # Adjust in backend_fastapi.py
```

### Output Directories
- `uploads/` - Uploaded videos and processed videos
- `violence_events/` - Recorded violent events

## How It Works

1. **Violence Detection**: MoViNet classifier analyzes video frames (buffer of 16 frames)
2. **Score Check**: If score >= 0.7, violence is detected
3. **Person Detection**: YOLOv11 detects all persons in the frame
4. **Annotation**: Red bounding boxes drawn around detected persons
5. **Recording**: Event automatically recorded with annotations
6. **Display**: Annotated frames shown in frontend

## API Response (Upload Mode)

```json
{
  "video": "annotated_1234567890.mp4",
  "original_video": "raw_1234567890.mp4",
  "scores": [0.1, 0.3, 0.8, 0.9, 0.4, ...],
  "duration": 60,
  "violence_events": [
    {
      "start_time": 12.5,
      "end_time": 18.3,
      "duration": 5.8
    }
  ],
  "violence_detected": true
}
```

## WebSocket Messages (Stream Mode)

```json
{
  "type": "score",
  "score": 0.85,
  "frame_count": 240,
  "timestamp": 1704567890.123,
  "violence_detected": true
}
```

## Installation

The required package is already added to `requirements_fastapi.txt`:
```bash
pip install ultralytics
```

YOLOv11 model will auto-download on first run (yolo11n.pt - ~6MB).

## Performance Notes

- YOLOv11 nano model used for speed
- Person detection only runs when violence detected (saves resources)
- Stream processing: ~8-10 FPS with detection
- Upload processing: depends on video length
