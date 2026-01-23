from __future__ import annotations
import os
import time
import json
import asyncio
import base64
from pathlib import Path
from typing import Optional, Dict
from datetime import datetime, timedelta, timezone
import cv2
import numpy as np
import urllib.request
import urllib.error
import urllib.parse
from fastapi import FastAPI, File, UploadFile, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import subprocess
from collections import deque

# Load environment variables from .env file
from dotenv import load_dotenv
load_dotenv()

# Import your violence detection modules
from movinet_classifier import MovinetClassifier
from activity_detection import run_video_processing
from signal_smoothing import smooth_scores

# Initialize FastAPI app
app = FastAPI(title="Violence Detection API")

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
VIOLENCE_EVENTS_DIR = Path("violence_events")
VIOLENCE_EVENTS_DIR.mkdir(exist_ok=True)
STREAM_RECORDINGS_DIR = Path("stream_recordings")
STREAM_RECORDINGS_DIR.mkdir(exist_ok=True)
ALLOWED_EXTENSIONS = {"mp4", "avi", "mov", "mkv", "webm", "flv"}

# WhatsApp integration and multi-device limits
WHATSAPP_API_URL = os.getenv("WHATSAPP_API_URL", "http://localhost:3000")
WHATSAPP_API_KEY = os.getenv("WHATSAPP_API_KEY") or os.getenv("API_KEY")
AUTO_START_WHATSAPP = os.getenv("AUTO_START_WHATSAPP", "0").lower() in {"1", "true", "yes"}
MAX_CAMERAS = 3
MAX_RECIPIENTS = 3
RECIPIENTS_FILE = Path("data/recipients.json")
RECIPIENTS_FILE.parent.mkdir(exist_ok=True)

print(f"[CONFIG] WHATSAPP_API_KEY loaded: {'Yes' if WHATSAPP_API_KEY else 'No (MISSING!)'}")
if WHATSAPP_API_KEY:
    print(f"[CONFIG] API Key first 10 chars: {WHATSAPP_API_KEY[:10]}...")

WHATSAPP_BOT_CWD = Path(__file__).parent / "WhatsApp-Web-JS"
WHATSAPP_PROCESS: Optional[subprocess.Popen] = None
WHATSAPP_LAST_ERROR: Optional[str] = None

# Violence detection threshold
VIOLENCE_THRESHOLD = 0.50

# Initialize classifier
path_movinet_model = './weights'
detector_models = ['./production_models/model_20.pt']
classifier = MovinetClassifier(path_movinet_model, detector_models, device='cpu')


class StreamSessionRecorder:
    """Record the full RTSP stream to a single file that stays playable while recording."""

    def __init__(self):
        self.process: Optional[subprocess.Popen] = None
        self.output_path: Optional[Path] = None
        self.start_epoch: Optional[float] = None
        self.start_bdt_iso: Optional[str] = None
        self.tz_bdt = timezone(timedelta(hours=6))
        self.log_handle = None
        self.recording_thread = None
        self.recording_active = False
        self.cap_for_recording = None
        self.video_writer = None

    def is_active(self) -> bool:
        return self.recording_active and (self.recording_thread is not None and self.recording_thread.is_alive())

    def current_info(self):
        if not self.output_path:
            return None
        return {
            "file_path": str(self.output_path),
            "filename": self.output_path.name,
            "path": f"/stream/recordings/{self.output_path.name}",
            "start_time": self.start_epoch,
            "start_time_bdt": self.start_bdt_iso,
        }

    def _recording_worker(self, rtsp_url: str, output_path: Path):
        """Background thread that reads RTSP stream, overlays BDT timestamp, and pipes to ffmpeg for fragmented MP4."""
        try:
            self.cap_for_recording = cv2.VideoCapture(rtsp_url)
            self.cap_for_recording.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            
            if not self.cap_for_recording.isOpened():
                print("Failed to open RTSP stream for recording")
                self.recording_active = False
                return
            
            # Get stream properties
            width = int(self.cap_for_recording.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(self.cap_for_recording.get(cv2.CAP_PROP_FRAME_HEIGHT))
            stream_fps = self.cap_for_recording.get(cv2.CAP_PROP_FPS)
            
            # Cap FPS at 25 for normal playback speed (RTSP streams often report inflated FPS)
            target_fps = 25
            fps = target_fps
            
            print(f"Stream FPS: {stream_fps}, Recording at: {fps} FPS")
            
            # Start ffmpeg process to create fragmented MP4 (playable while recording)
            ffmpeg_cmd = [
                'ffmpeg',
                '-y',
                '-f', 'rawvideo',
                '-vcodec', 'rawvideo',
                '-pix_fmt', 'bgr24',
                '-s', f'{width}x{height}',
                '-r', str(fps),
                '-i', '-',  # Read from stdin
                '-an',
                '-c:v', 'libx264',
                '-preset', 'ultrafast',
                '-tune', 'zerolatency',
                '-pix_fmt', 'yuv420p',
                '-movflags', 'frag_keyframe+empty_moov+default_base_moof',
                '-f', 'mp4',
                str(output_path)
            ]
            
            self.process = subprocess.Popen(
                ffmpeg_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            
            print(f"Started BDT recording with live playback: {output_path}")
            
            frame_interval = 1.0 / fps  # Time between frames
            
            while self.recording_active and self.process.poll() is None:
                frame_start = time.time()
                
                ret, frame = self.cap_for_recording.read()
                if not ret:
                    print("Failed to read frame from RTSP for recording")
                    time.sleep(0.1)
                    continue
                
                # Overlay BDT timestamp on frame
                bdt_now = datetime.now(self.tz_bdt)
                timestamp_text = bdt_now.strftime("%Y-%m-%d %H:%M:%S BDT")
                
                # Add black background box for text
                (text_width, text_height), baseline = cv2.getTextSize(
                    timestamp_text, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2
                )
                cv2.rectangle(frame, (10, 5), (10 + text_width + 10, 10 + text_height + baseline + 5), 
                             (0, 0, 0), -1)
                
                # Add white text
                cv2.putText(frame, timestamp_text, (15, 10 + text_height), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
                
                # Write frame to ffmpeg stdin
                try:
                    self.process.stdin.write(frame.tobytes())
                except Exception as e:
                    print(f"Error writing to ffmpeg: {e}")
                    break
                
                # Control frame rate - sleep to maintain consistent FPS
                elapsed = time.time() - frame_start
                sleep_time = frame_interval - elapsed
                if sleep_time > 0:
                    time.sleep(sleep_time)
            
            print("Recording thread finished")
            
        except Exception as e:
            print(f"Error in recording worker: {e}")
        finally:
            if self.process and self.process.stdin:
                try:
                    self.process.stdin.close()
                except Exception:
                    pass
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            if self.cap_for_recording:
                self.cap_for_recording.release()
            self.recording_active = False

    def start(self, rtsp_url: str):
        # Stop previous recorder if still running
        self.stop()

        start_dt_bdt = datetime.now(self.tz_bdt)
        self.start_epoch = time.time()
        self.start_bdt_iso = start_dt_bdt.isoformat()
        filename = start_dt_bdt.strftime("stream_%Y%m%d_%H%M%S_BDT.mp4")
        output_path = STREAM_RECORDINGS_DIR / filename

        # Start recording in background thread using OpenCV to overlay BDT timestamp
        self.recording_active = True
        self.output_path = output_path
        
        from threading import Thread
        self.recording_thread = Thread(target=self._recording_worker, args=(rtsp_url, output_path), daemon=True)
        self.recording_thread.start()
        
        # Give it a moment to start
        time.sleep(0.5)
        if not self.recording_active:
            raise RuntimeError("Recording failed to start")
        
        return self.current_info()

    def stop(self):
        """Stop the recording and clean up resources."""
        info = self.current_info()
        # Stop OpenCV recording thread
        if self.recording_active:
            self.recording_active = False
            if self.recording_thread and self.recording_thread.is_alive():
                self.recording_thread.join(timeout=3)
        
        # Legacy ffmpeg cleanup (if any)
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
        if self.log_handle:
            try:
                self.log_handle.close()
            except Exception:
                pass
        
        self.log_handle = None
        self.process = None
        self.recording_thread = None
        self.video_writer = None
        self.cap_for_recording = None
        self.output_path = None
        self.start_epoch = None
        self.start_bdt_iso = None
        return info

# Violence event recorder
class ViolenceEventRecorder:
    """Save incident clips by slicing the session recording (with pre-roll)."""

    def __init__(self, session_recorder: Optional[StreamSessionRecorder] = None, pre_event_seconds: float = 10.0):
        self.session_recorder = session_recorder
        self.pre_event_seconds = pre_event_seconds

        self.recording = False
        self.video_writer = None  # fallback writer if session recording is unavailable
        self.event_start_time = None
        self.event_start_wall = None
        self.event_start_offset = 0.0  # relative to stream start
        self.stream_start_epoch = None
        self.session_start_epoch = None
        self.session_file: Optional[Path] = None
        self.current_filename = None
        self.cooldown_frames = 0
        self.cooldown_threshold = 30  # Continue recording for 30 frames after violence stops
        self.frame_size = None
        self.fps = 20

    def _prepare_fallback_writer(self, frame_shape, fps, filename: Path):
        height, width = frame_shape[:2]
        tried = []
        for codec in ["mp4v", "avc1"]:
            fourcc = cv2.VideoWriter_fourcc(*codec)
            writer = cv2.VideoWriter(str(filename), fourcc, fps, (width, height))
            tried.append(codec)
            if writer.isOpened():
                self.video_writer = writer
                try:
                    self.video_writer.filename = str(filename)
                except Exception:
                    pass
                print(f"Started fallback event recording: {filename} using codec {codec}")
                return True
        print(f"Failed to start fallback recording (tried codecs {tried}); skipping event video")
        self.video_writer = None
        return False

    def start_recording(self, frame_shape, fps=20, start_time_wall=None, start_offset=0.0, stream_start_epoch=None):
        if self.recording:
            return

        self.recording = True
        self.event_start_time = datetime.now()
        self.event_start_wall = start_time_wall or time.time()
        self.event_start_offset = start_offset or 0.0
        self.stream_start_epoch = stream_start_epoch
        self.fps = fps
        self.frame_size = (frame_shape[1], frame_shape[0])

        timestamp = self.event_start_time.strftime("%Y%m%d_%H%M%S")
        filename = VIOLENCE_EVENTS_DIR / f"violence_event_{timestamp}.mp4"
        self.current_filename = str(filename)

        # Capture session recording metadata for clip extraction
        session_info = self.session_recorder.current_info() if self.session_recorder else None
        self.session_file = Path(session_info["file_path"]) if session_info and session_info.get("file_path") else None
        self.session_start_epoch = session_info.get("start_time") if session_info else None

        # Only use the fallback writer if the session recording is unavailable
        if not (self.session_file and self.session_file.exists()):
            self._prepare_fallback_writer(frame_shape, fps, filename)

    def write_frame(self, frame):
        # Write only when the fallback writer is active
        if self.recording and self.video_writer and self.video_writer.isOpened():
            self.video_writer.write(frame)

    def _extract_clip(self, clip_start_sec: float, clip_end_sec: float, output_path: Path) -> bool:
        if not self.session_file or not self.session_file.exists():
            return False

        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{clip_start_sec:.3f}",
            "-to",
            f"{clip_end_sec:.3f}",
            "-i",
            str(self.session_file),
            "-c",
            "copy",
            "-avoid_negative_ts",
            "1",
            str(output_path),
        ]
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode != 0:
            print(f"ffmpeg clip extraction failed: {result.stderr.decode(errors='ignore')}")
            return False
        return True

    def stop_recording(self, end_offset=None):
        info = None
        if not self.recording:
            return info

        # Determine offsets (relative to stream start) and include pre-roll
        end_offset = end_offset if end_offset is not None else (
            self.event_start_offset + ((datetime.now() - self.event_start_time).total_seconds() if self.event_start_time else 0.0)
        )
        clip_start_offset = max(0.0, (self.event_start_offset or 0.0) - self.pre_event_seconds)
        clip_end_offset = max(clip_start_offset, end_offset)

        # Align with session recording start (may differ slightly from stream start)
        offset_shift = 0.0
        if self.session_start_epoch is not None and self.stream_start_epoch is not None:
            offset_shift = self.stream_start_epoch - self.session_start_epoch
        clip_start_sec = max(0.0, clip_start_offset + offset_shift)
        clip_end_sec = max(clip_start_sec, clip_end_offset + offset_shift)

        event_path = Path(self.current_filename) if self.current_filename else VIOLENCE_EVENTS_DIR / (
            f"violence_event_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
        )

        extracted = False
        if self.session_file and self.session_file.exists():
            extracted = self._extract_clip(clip_start_sec, clip_end_sec, event_path)

        # Fallback to on-the-fly writer if extraction failed or session missing
        if not extracted and self.video_writer and self.video_writer.isOpened():
            self.video_writer.release()
            extracted = True  # The file already exists from the fallback writer

        duration = clip_end_offset - clip_start_offset if clip_end_offset >= clip_start_offset else 0.0
        info = {
            "file_path": str(event_path) if extracted else None,
            "start_offset": clip_start_offset,
            "end_offset": clip_end_offset,
            "duration": duration,
        }
        print(
            f"Stopped recording violence event. Start offset: {clip_start_offset:.2f}s, "
            f"End offset: {clip_end_offset:.2f}s, Pre-roll: {self.pre_event_seconds:.1f}s, "
            f"Source: {'session_clip' if extracted and self.session_file else 'fallback_writer'}"
        )

        # Reset state
        self.recording = False
        self.video_writer = None
        self.event_start_time = None
        self.event_start_wall = None
        self.event_start_offset = 0.0
        self.stream_start_epoch = None
        self.session_start_epoch = None
        self.session_file = None
        self.current_filename = None
        self.cooldown_frames = 0
        self.frame_size = None
        return info

# Global state for multi-camera streaming
class CameraSession:
    def __init__(self, camera_id: str, rtsp_url: str):
        self.camera_id = camera_id
        self.rtsp_url = rtsp_url
        self.active = False
        self.cap: Optional[cv2.VideoCapture] = None
        self.frame_buffer = deque(maxlen=16)
        self.session_recorder = StreamSessionRecorder()
        self.recorder = ViolenceEventRecorder(self.session_recorder)
        self.detection_in_progress = False
        self.stream_start_time = None
        self.frame_count = 0
        self.task: Optional[asyncio.Task] = None

    def snapshot(self):
        return {
            "camera_id": self.camera_id,
            "rtsp_url": self.rtsp_url,
            "active": self.active,
            "stream_start_time": self.stream_start_time,
            "recording": bool(self.session_recorder.current_info() and self.session_recorder.is_active()),
        }


class MultiCameraManager:
    def __init__(self, max_cameras: int = MAX_CAMERAS):
        self.sessions: Dict[str, CameraSession] = {}
        self.clients = set()
        self.max_cameras = max_cameras

    def list_cameras(self):
        return [session.snapshot() for session in self.sessions.values()]

    async def start_camera(self, camera_id: str, rtsp_url: str):
        if len(self.sessions) >= self.max_cameras and camera_id not in self.sessions:
            raise HTTPException(status_code=400, detail="Maximum camera limit reached")

        # Stop existing session for this camera_id if running
        if camera_id in self.sessions:
            await self.stop_camera(camera_id, broadcast=False)

        session = CameraSession(camera_id, rtsp_url)
        session.active = True
        session.frame_buffer.clear()
        session.frame_count = 0
        self.sessions[camera_id] = session
        session.task = asyncio.create_task(process_rtsp_stream(session))
        return session

    async def stop_camera(self, camera_id: str, broadcast: bool = True):
        session = self.sessions.get(camera_id)
        if not session:
            return None

        session.active = False
        if session.cap:
            session.cap.release()

        # Stop recorders
        if session.recorder.recording:
            session.recorder.stop_recording()
        rec_info = session.session_recorder.stop()

        if broadcast and rec_info:
            await broadcast_message({"type": "recording", "status": "stopped", "camera_id": camera_id, **rec_info})

        # Let process task exit gracefully
        self.sessions.pop(camera_id, None)
        return rec_info


stream_manager = MultiCameraManager()


@app.on_event("startup")
async def _startup_autostart_whatsapp():
    start_whatsapp_bot_if_needed()


@app.on_event("shutdown")
async def _shutdown_cleanup_whatsapp():
    global WHATSAPP_PROCESS
    if WHATSAPP_PROCESS and WHATSAPP_PROCESS.poll() is None:
        try:
            WHATSAPP_PROCESS.terminate()
        except Exception:
            pass

# Models
class StreamRequest(BaseModel):
    rtsp_url: str


class RecipientsPayload(BaseModel):
    numbers: list

# Helper functions
def allowed_file(filename: str) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def normalize_recipient(number: str) -> Optional[str]:
    if not number:
        return None
    digits = ''.join(ch for ch in str(number) if ch.isdigit())
    if not digits:
        return None
    if digits.endswith("@c.us"):
        return digits
    return f"{digits}@c.us"


def load_recipients() -> list:
    if RECIPIENTS_FILE.exists():
        try:
            return json.loads(RECIPIENTS_FILE.read_text())
        except Exception:
            return []
    return []


def save_recipients(numbers: list):
    RECIPIENTS_FILE.write_text(json.dumps(numbers, indent=2))


def _http_json_request(method: str, url: str, payload: Optional[dict] = None, headers: Optional[dict] = None, timeout: int = 10) -> dict:
    body = None
    req_headers = headers.copy() if headers else {}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp_body = resp.read()
            if not resp_body:
                return {}
            return json.loads(resp_body.decode("utf-8"))
    except Exception as exc:
        print(f"HTTP request failed for {url}: {exc}")
        return {"error": str(exc)}


def start_whatsapp_bot_if_needed():
    """Fire up the WhatsApp-Web-JS bot as a child process if not reachable and AUTO_START_WHATSAPP is enabled."""
    global WHATSAPP_PROCESS
    global WHATSAPP_LAST_ERROR

    WHATSAPP_LAST_ERROR = None
    if WHATSAPP_PROCESS and WHATSAPP_PROCESS.poll() is None:
        return

    if not AUTO_START_WHATSAPP:
        return

    # If status already responds, skip spawning
    status = fetch_whatsapp_status()
    if status and not status.get("error"):
        return

    if not WHATSAPP_BOT_CWD.exists():
        print(f"WhatsApp bot path missing: {WHATSAPP_BOT_CWD}")
        return

    try:
        WHATSAPP_PROCESS = subprocess.Popen(
            ["node", "app.js"],
            cwd=str(WHATSAPP_BOT_CWD),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP") else 0,
        )
        print("Started WhatsApp bot process (auto)")
    except FileNotFoundError:
        WHATSAPP_LAST_ERROR = "node_not_found"
        print("Node.js not found. Install Node to auto-start WhatsApp bot.")
    except Exception as exc:
        WHATSAPP_LAST_ERROR = str(exc)
        print(f"Failed to start WhatsApp bot: {exc}")


def fetch_whatsapp_status() -> dict:
    headers = {"x-api-key": WHATSAPP_API_KEY} if WHATSAPP_API_KEY else {}
    return _http_json_request("GET", f"{WHATSAPP_API_URL}/wa/status", headers=headers)


def send_whatsapp_message_sync(message: str, recipients: list, file_paths: Optional[list] = None) -> dict:
    target_ids = [normalize_recipient(num) for num in recipients[:MAX_RECIPIENTS] if normalize_recipient(num)]
    if not target_ids:
        return {"error": "no_recipients"}

    payload = {
        "id": target_ids,
        "message": message,
    }

    if file_paths:
        valid_paths = []
        for p in file_paths:
            try:
                path_obj = Path(p).resolve()
                if path_obj.exists():
                    # Convert to absolute path with forward slashes for Node.js
                    abs_path = str(path_obj.absolute()).replace('\\', '/')
                    valid_paths.append(abs_path)
                    print(f"[WhatsApp] Including file: {abs_path}")
                else:
                    print(f"[WhatsApp] File not found, skipping: {p}")
            except Exception as e:
                print(f"[WhatsApp] Error resolving path {p}: {e}")
                continue
        if valid_paths:
            payload["filePaths"] = valid_paths

    headers = {"x-api-key": WHATSAPP_API_KEY} if WHATSAPP_API_KEY else {}
    # Increase timeout to 300 seconds (5 minutes) for video file uploads
    # Videos are sent as documents which can take time with retries
    timeout = 300 if file_paths else 30
    print(f"[WhatsApp] Sending message with {len(valid_paths) if file_paths and valid_paths else 0} file(s), timeout={timeout}s")
    result = _http_json_request("POST", f"{WHATSAPP_API_URL}/send-message", payload=payload, headers=headers, timeout=timeout)
    
    # Log detailed result
    if result.get("error"):
        print(f"[WhatsApp] Send FAILED: {result['error']}")
    elif result.get("data"):
        success_count = result["data"].get("success", 0)
        total_count = result["data"].get("total", 0)
        if success_count == total_count:
            print(f"[WhatsApp] Send SUCCESS: {success_count}/{total_count} recipients")
        else:
            print(f"[WhatsApp] Send PARTIAL: {success_count}/{total_count} recipients")
            if result["data"].get("errors"):
                for err in result["data"]["errors"]:
                    print(f"[WhatsApp]   Failed for {err.get('id')}: {err.get('error')}")
    else:
        print(f"[WhatsApp] Send result: {result}")
    
    return result


async def dispatch_whatsapp_alert(session: CameraSession, verdict: str, event_info: dict, abs_start: float, abs_end: float):
    recipients = load_recipients()
    if not recipients:
        return

    bdt_tz = timezone(timedelta(hours=6))
    start_label = datetime.fromtimestamp(abs_start, tz=bdt_tz).strftime("%Y-%m-%d %H:%M:%S BDT") if abs_start else "N/A"
    end_label = datetime.fromtimestamp(abs_end, tz=bdt_tz).strftime("%Y-%m-%d %H:%M:%S BDT") if abs_end else "N/A"
    
    # Format severity based on Gemini verdict
    if verdict == "violent":
        severity_emoji = "🚨"
        severity_text = "⚠️ VERY SERIOUS ⚠️"
        alert_type = "VIOLENCE DETECTED"
    elif verdict in {"false_positive", "not violent", "not_violent"}:
        severity_emoji = "✅"
        severity_text = "Nothing Serious"
        alert_type = "False Alarm"
    else:
        severity_emoji = "⚠️"
        severity_text = "Needs Review"
        alert_type = "Alert"
    
    # Get location info if available (can be configured per camera)
    # TODO: Add GPS coordinates configuration for each camera
    location_text = ""
    camera_location = os.getenv(f"CAMERA_{session.camera_id.upper()}_LOCATION")
    if camera_location:
        location_text = f"\n📍 Location: {camera_location}"
    
    # Calculate duration
    duration = abs_end - abs_start if (abs_end and abs_start) else 0
    duration_text = f"{duration:.1f} seconds" if duration > 0 else "N/A"
    
    # Build clear, formatted message
    message = (
        f"{severity_emoji} {alert_type} {severity_emoji}\n"
        f"\n"
        f"📹 Camera: {session.camera_id}\n"
        f"🔴 Severity: {severity_text}\n"
        f"⏰ Start Time: {start_label}\n"
        f"⏱️ Duration: {duration_text}"
        f"{location_text}\n"
        f"\n"
        f"AI Verdict: {verdict}\n"
        f"Video evidence attached below ⬇️"
    )

    clip_path = event_info.get("file_path") if event_info else None
    file_list = [clip_path] if clip_path else None

    try:
        print(f"[WhatsApp] Sending alert: {alert_type} - {severity_text}")
        await asyncio.to_thread(send_whatsapp_message_sync, message, recipients, file_list)
    except Exception as exc:
        print(f"WhatsApp dispatch failed: {exc}")

def get_video_duration(path: str) -> int:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path],
        capture_output=True,
        text=True
    )
    return int(float(result.stdout))

def convert_to_mp4(src: str, dst: str):
    subprocess.run(
        ["ffmpeg", "-y", "-i", src, "-c:v", "libx264", "-c:a", "aac", dst],
        check=True
    )

def resize_scores(scores, T):
    scores = np.asarray(scores)
    L = len(scores)
    x_old = np.linspace(0, 1, L)
    x_new = np.linspace(0, 1, T)
    new_scores = np.interp(x_new, x_old, scores)
    return new_scores.tolist()

def annotate_violence_frame(frame, violence_score):
    """Add violence detection overlay to frame"""
    annotated_frame = frame.copy()
    
    if violence_score >= VIOLENCE_THRESHOLD:
        # Add red border for violence
        cv2.rectangle(annotated_frame, (0, 0), (frame.shape[1]-1, frame.shape[0]-1), (0, 0, 255), 10)
        
        # Add violence alert text with background
        alert_text = f'VIOLENCE DETECTED! Score: {violence_score:.3f}'
        text_size = cv2.getTextSize(alert_text, cv2.FONT_HERSHEY_SIMPLEX, 1.2, 3)[0]
        cv2.rectangle(annotated_frame, (5, 5), (text_size[0] + 15, text_size[1] + 20), (0, 0, 0), -1)
        cv2.putText(annotated_frame, alert_text, (10, text_size[1] + 15),
                   cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
    else:
        # Show normal score
        score_text = f'Score: {violence_score:.3f}'
        cv2.putText(annotated_frame, score_text, (10, 30),
                   cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    
    return annotated_frame

# API Routes
@app.get("/")
async def root():
    return {"message": "Violence Detection API"}

@app.post("/upload")
async def upload_video(video: UploadFile = File(...)):
    """Upload and process video file"""
    if not allowed_file(video.filename):
        raise HTTPException(status_code=400, detail="Invalid file format")
    
    # Save uploaded file
    ext = video.filename.rsplit('.', 1)[1]
    timestamp = int(time.time())
    raw_path = UPLOAD_DIR / f"raw_{timestamp}.{ext}"
    
    with open(raw_path, "wb") as f:
        content = await video.read()
        f.write(content)
    
    # Convert to MP4 if needed
    if ext != "mp4":
        mp4_path = UPLOAD_DIR / f"raw_{timestamp}.mp4"
        convert_to_mp4(str(raw_path), str(mp4_path))
        os.remove(raw_path)
    else:
        mp4_path = raw_path
    
    # Process video for violence detection
    scores = run_video_processing(str(mp4_path), classifier, 8, 8, 4)
    scores_smooth = smooth_scores(scores)
    
    duration = get_video_duration(str(mp4_path))
    resized_scores = resize_scores(scores_smooth, duration)
    
    # Create annotated video with person detection for violent segments
    annotated_path = UPLOAD_DIR / f"annotated_{timestamp}.mp4"
    cap = cv2.VideoCapture(str(mp4_path))
    fps = cap.get(cv2.CAP_PROP_FPS)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    
    # Use mp4v to avoid OpenH264 dependency; stays broadly playable.
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(str(annotated_path), fourcc, fps, (width, height))
    
    frame_idx = 0
    violence_events = []
    current_event_start = None
    current_event_frames = []
    
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
            
        # Get violence score for current frame
        score_idx = int((frame_idx / total_frames) * len(resized_scores))
        score_idx = min(score_idx, len(resized_scores) - 1)
        current_score = resized_scores[score_idx]
        
        # Add violence detection overlay
        annotated_frame = annotate_violence_frame(frame, current_score)
        out.write(annotated_frame)
        
        # Track violence events and collect frames
        if current_score >= VIOLENCE_THRESHOLD:
            if current_event_start is None:
                current_event_start = frame_idx / fps
            current_event_frames.append(annotated_frame.copy())
        elif current_event_start is not None:
            # End of violence event - save separate video file
            event_end_time = frame_idx / fps
            event_duration = event_end_time - current_event_start
            
            # Save violence event as separate video file
            event_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            event_filename = f"violence_event_{event_timestamp}.mp4"
            event_path = VIOLENCE_EVENTS_DIR / event_filename
            
            event_writer = cv2.VideoWriter(str(event_path), fourcc, fps, (width, height))
            for event_frame in current_event_frames:
                event_writer.write(event_frame)
            event_writer.release()
            
            violence_events.append({
                "start_time": current_event_start,
                "end_time": event_end_time,
                "duration": event_duration,
                "file": event_filename
            })
            
            print(f"Saved violence event: {event_filename} ({event_duration:.2f}s, {len(current_event_frames)} frames)")
            
            current_event_start = None
            current_event_frames = []
        
        frame_idx += 1
    
    # Close last event if still ongoing
    if current_event_start is not None:
        event_end_time = frame_idx / fps
        event_duration = event_end_time - current_event_start
        
        # Save final violence event
        event_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        event_filename = f"violence_event_{event_timestamp}.mp4"
        event_path = VIOLENCE_EVENTS_DIR / event_filename
        
        event_writer = cv2.VideoWriter(str(event_path), fourcc, fps, (width, height))
        for event_frame in current_event_frames:
            event_writer.write(event_frame)
        event_writer.release()
        
        violence_events.append({
            "start_time": current_event_start,
            "end_time": event_end_time,
            "duration": event_duration,
            "file": event_filename
        })
        
        print(f"Saved violence event: {event_filename} ({event_duration:.2f}s, {len(current_event_frames)} frames)")
    
    cap.release()
    out.release()
    
    return JSONResponse({
        "video": mp4_path.name,
        "annotated_video": annotated_path.name,
        "original_video": mp4_path.name,
        "scores": resized_scores,
        "duration": duration,
        "violence_events": violence_events,
        "violence_detected": len(violence_events) > 0
    })

@app.get("/video/{filename}")
async def get_video(filename: str):
    """Serve video file"""
    file_path = UPLOAD_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(file_path)

@app.get("/incidents")
async def list_incidents():
    """List all recorded violence incidents"""
    incidents = []
    
    if VIOLENCE_EVENTS_DIR.exists():
        for video_file in sorted(VIOLENCE_EVENTS_DIR.glob("*.mp4"), reverse=True):
            # Get file info
            stats = video_file.stat()
            created_time = datetime.fromtimestamp(stats.st_ctime)
            
            # Get video duration
            cap = cv2.VideoCapture(str(video_file))
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = frame_count / fps if fps > 0 else 0
            cap.release()
            
            incidents.append({
                "filename": video_file.name,
                "timestamp": created_time.strftime("%Y-%m-%d %H:%M:%S"),
                "duration": round(duration, 2),
                "size_mb": round(stats.st_size / (1024 * 1024), 2)
            })
    
    return JSONResponse({"incidents": incidents, "total": len(incidents)})

@app.get("/incidents/{filename}")
async def get_incident_video(filename: str):
    """Serve violence incident video file"""
    file_path = VIOLENCE_EVENTS_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Incident not found")
    return FileResponse(file_path)


@app.get("/whatsapp/status")
async def whatsapp_status():
    start_whatsapp_bot_if_needed()
    status = fetch_whatsapp_status()
    return {
        "status": status,
        "recipients": load_recipients(),
        "autostart": {
            "enabled": AUTO_START_WHATSAPP,
            "last_error": WHATSAPP_LAST_ERROR,
            "process_alive": bool(WHATSAPP_PROCESS and WHATSAPP_PROCESS.poll() is None),
        },
    }


@app.get("/whatsapp/recipients")
async def whatsapp_recipients():
    return {"recipients": load_recipients(), "max": MAX_RECIPIENTS}


@app.post("/whatsapp/recipients")
async def update_recipients(payload: RecipientsPayload):
    if not isinstance(payload.numbers, list):
        raise HTTPException(status_code=400, detail="numbers must be a list")
    normalized = []
    seen = set()
    for raw in payload.numbers:
        num = normalize_recipient(raw)
        if not num:
            continue
        if num in seen:
            continue
        normalized.append(num)
        seen.add(num)
        if len(normalized) >= MAX_RECIPIENTS:
            break
    save_recipients(normalized)
    return {"recipients": normalized, "max": MAX_RECIPIENTS}


@app.get("/stream/recording")
async def get_current_recording():
    """Return info about the ongoing stream recording, if any."""
    active = []
    for cam_id, session in stream_manager.sessions.items():
        info = session.session_recorder.current_info()
        if info:
            active.append({"camera_id": cam_id, **info})
    return JSONResponse({"recordings": active, "active": len(active) > 0})


@app.get("/stream/recordings/{filename}")
async def get_stream_recording(filename: str):
    """Serve the full-session recording file (playable while recording)."""
    file_path = STREAM_RECORDINGS_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Recording not found")
    return FileResponse(file_path)

@app.websocket("/ws/stream")
async def websocket_stream(websocket: WebSocket):
    """WebSocket endpoint for multi-camera RTSP streaming"""
    await websocket.accept()
    stream_manager.clients.add(websocket)

    # Share current camera snapshot and recordings with the freshly connected client
    await websocket.send_json({"type": "cameras", "cameras": stream_manager.list_cameras()})
    for cam_id, session in stream_manager.sessions.items():
        existing_recording = session.session_recorder.current_info()
        if existing_recording and session.session_recorder.is_active():
            await websocket.send_json({"type": "recording", "status": "started", "camera_id": cam_id, **existing_recording})

    try:
        while True:
            data = await websocket.receive_json()
            action = data.get("action")
            camera_id = data.get("camera_id") or "cam1"

            if action == "start":
                rtsp_url = data.get("rtsp_url")
                if not rtsp_url:
                    await websocket.send_json({"type": "error", "message": "No RTSP URL provided", "camera_id": camera_id})
                    continue

                try:
                    await websocket.send_json({"type": "status", "status": "starting", "camera_id": camera_id})
                    await stream_manager.start_camera(camera_id, rtsp_url)
                except HTTPException as http_exc:
                    await websocket.send_json({"type": "error", "message": http_exc.detail, "camera_id": camera_id})
                except Exception as exc:
                    await websocket.send_json({"type": "error", "message": str(exc), "camera_id": camera_id})

            elif action == "stop":
                await stream_manager.stop_camera(camera_id)
                await websocket.send_json({"type": "status", "status": "stopped", "camera_id": camera_id})

            elif action == "stop_all":
                for cid in list(stream_manager.sessions.keys()):
                    await stream_manager.stop_camera(cid)
                await websocket.send_json({"type": "status", "status": "stopped", "camera_id": "*"})

    except WebSocketDisconnect:
        stream_manager.clients.discard(websocket)
        print("Client disconnected")
    except Exception as e:
        print(f"WebSocket error: {e}")
        stream_manager.clients.discard(websocket)

async def process_rtsp_stream(session: CameraSession):
    """Process RTSP stream for a specific camera and send frames to all connected clients"""
    camera_id = session.camera_id
    rtsp_url = session.rtsp_url
    try:
        session.cap = cv2.VideoCapture(rtsp_url)
        session.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        if not session.cap.isOpened():
            await broadcast_message({"type": "error", "message": "Failed to connect to RTSP stream", "camera_id": camera_id})
            session.active = False
            return

        await broadcast_message({"type": "status", "status": "connected", "camera_id": camera_id})
        session.stream_start_time = time.time()
        print(f"Connected to RTSP stream ({camera_id}): {rtsp_url}")

        try:
            rec_info = session.session_recorder.start(rtsp_url)
            if rec_info:
                await broadcast_message({"type": "recording", "status": "started", "camera_id": camera_id, **rec_info})
        except FileNotFoundError:
            await broadcast_message({"type": "error", "message": "ffmpeg not found. Install ffmpeg to enable recording.", "camera_id": camera_id})
        except Exception as exc:
            await broadcast_message({"type": "error", "message": f"Recording failed: {exc}", "camera_id": camera_id})

        process_every_n_frames = 4  # Process every 4th frame for detection (was 8)
        send_frame_every = 2  # Send every 2nd frame to UI (was 3)

        while session.active:
            ret, frame = session.cap.read()
            if not ret:
                print(f"[{camera_id}] Failed to read frame, attempting reconnect...")
                await asyncio.sleep(0.5)
                session.cap.release()
                session.cap = cv2.VideoCapture(rtsp_url)
                session.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                continue

            session.frame_count += 1

            if session.frame_count % send_frame_every == 0:
                try:
                    display_frame = cv2.resize(frame, (640, 480))
                    ret_encode, buffer = cv2.imencode('.jpg', display_frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    if ret_encode:
                        frame_base64 = base64.b64encode(buffer).decode('utf-8')
                        await broadcast_message({
                            "type": "frame",
                            "camera_id": camera_id,
                            "image": frame_base64
                        })
                except Exception as e:
                    print(f"[{camera_id}] Error encoding frame: {e}")

            session.frame_buffer.append(frame.copy())

            if (
                session.frame_count % process_every_n_frames == 0
                and len(session.frame_buffer) >= 16
                and not session.detection_in_progress
            ):
                frames_to_process = list(session.frame_buffer)
                latest_frame = frame.copy()
                session.detection_in_progress = True
                asyncio.create_task(run_detection_task(session, frames_to_process, latest_frame, session.frame_count))

            await asyncio.sleep(0.1)

        if session.cap:
            session.cap.release()

        if session.recorder.recording:
            session.recorder.stop_recording()
        rec_info = session.session_recorder.stop()
        if rec_info:
            await broadcast_message({"type": "recording", "status": "stopped", "camera_id": camera_id, **rec_info})

        await broadcast_message({"type": "status", "status": "disconnected", "camera_id": camera_id})
        print(f"RTSP stream stopped for {camera_id}")

    except Exception as e:
        print(f"Error in RTSP stream processing for {camera_id}: {e}")
        await broadcast_message({"type": "error", "message": str(e), "camera_id": camera_id})
    finally:
        session.active = False
        if session.cap:
            session.cap.release()


async def run_detection_task(session: CameraSession, frames_to_process, frame, frame_count: int):
    """Run violence detection off the main capture loop to reduce lag"""
    camera_id = session.camera_id
    try:
        result = classifier([frames_to_process])
        score = result.item()

        annotated_frame = annotate_violence_frame(frame, score)

        if score >= VIOLENCE_THRESHOLD:
            if not session.recorder.recording:
                offset = time.time() - session.stream_start_time if session.stream_start_time else 0.0
                session.recorder.start_recording(
                    frame.shape,
                    fps=10,
                    start_time_wall=time.time(),
                    start_offset=offset,
                    stream_start_epoch=session.stream_start_time,
                )
            session.recorder.write_frame(annotated_frame)
            session.recorder.cooldown_frames = session.recorder.cooldown_threshold
        elif session.recorder.recording:
            session.recorder.cooldown_frames -= 1
            session.recorder.write_frame(annotated_frame)
            if session.recorder.cooldown_frames <= 0:
                end_offset = time.time() - session.stream_start_time if session.stream_start_time else None
                info = session.recorder.stop_recording(end_offset=end_offset)
                if info and info.get("file_path"):
                    try:
                        abs_start = (session.stream_start_time or time.time()) + float(info.get("start_offset", 0) or 0)
                        abs_end = (session.stream_start_time or time.time()) + float(info.get("end_offset", 0) or 0)
                        await broadcast_message({
                            "type": "verification",
                            "status": "pending",
                            "camera_id": camera_id,
                            "start_time": abs_start,
                            "end_time": abs_end,
                            "file": Path(info.get("file_path", "")).name if info.get("file_path") else None,
                        })
                    except Exception as e:
                        print(f"Error broadcasting pending verification: {e}")
                    asyncio.create_task(verify_and_notify(session, info))

        try:
            display_frame = cv2.resize(annotated_frame, (640, 480))
            ret_encode, buffer = cv2.imencode('.jpg', display_frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ret_encode:
                frame_base64 = base64.b64encode(buffer).decode('utf-8')
                await broadcast_message({"type": "frame", "image": frame_base64, "camera_id": camera_id})
        except Exception as e:
            print(f"Error encoding annotated frame: {e}")

        await broadcast_message({
            "type": "score",
            "camera_id": camera_id,
            "score": float(score),
            "frame_count": frame_count,
            "timestamp": time.time(),
            "violence_detected": bool(score >= VIOLENCE_THRESHOLD)
        })
    except Exception as e:
        print(f"Error in violence detection task for {camera_id}: {e}")
    finally:
        session.detection_in_progress = False

async def broadcast_message(message: dict):
    """Send message to all connected WebSocket clients"""
    disconnected = set()
    for client in stream_manager.clients:
        try:
            await client.send_json(message)
        except:
            disconnected.add(client)
    
    # Remove disconnected clients
    stream_manager.clients -= disconnected


# Optional Gemini verification for RTSP events
async def verify_and_notify(session: CameraSession, event_info: dict):
    api_key = os.getenv("GOOGLE_API_KEY")
    camera_id = session.camera_id
    abs_start = (session.stream_start_time or time.time()) + float(event_info.get("start_offset", 0) or 0)
    abs_end = (session.stream_start_time or time.time()) + float(event_info.get("end_offset", 0) or 0)
    file_path = event_info.get("file_path")

    if not api_key:
        print("Gemini verification skipped: GOOGLE_API_KEY not set")
        await broadcast_message({
            "type": "verification",
            "status": "unverified",
            "camera_id": camera_id,
            "start_time": abs_start,
            "end_time": abs_end,
            "file": Path(event_info.get("file_path", "")).name if event_info.get("file_path") else None
        })
        await dispatch_whatsapp_alert(session, "unverified", event_info, abs_start, abs_end)
        return

    if not file_path or not Path(file_path).exists():
        print("Gemini verification skipped: file missing")
        await dispatch_whatsapp_alert(session, "unverified", event_info, abs_start, abs_end)
        return

    def _run_sync():
        print(f"verify_and_notify: starting verification for {file_path}")
        try:
            from google import genai
        except ImportError:
            print("genai library not installed")
            return {"status": "unverified", "reason": "genai_not_installed"}
        try:
            client = genai.Client(api_key=api_key)
            print("genai client created, uploading file...")
            video_file = client.files.upload(file=str(file_path))
            for _ in range(6):
                if getattr(video_file.state, "name", "") != "PROCESSING":
                    break
                time.sleep(5)
                video_file = client.files.get(name=video_file.name)
            print("upload complete / processed, sending prompt to model")
            prompt = "Is this a violent video? Respond with 'violent' or 'not violent'."
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[video_file, prompt],
                config={"max_output_tokens": 512, "temperature": 0.2},
            )
            text = (response.text or "").lower()
            print(f"genai response text: {text}")
            if "violent" in text and "not violent" not in text:
                return {"status": "violent"}
            if "not violent" in text:
                return {"status": "false_positive"}
            return {"status": "unverified"}
        except Exception as e:
            print(f"Gemini verification error: {e}")
            return {"status": "unverified", "reason": str(e)}

    result = await asyncio.to_thread(_run_sync)
    verdict = result.get("status", "unverified")
    await broadcast_message({
        "type": "verification",
        "status": verdict,
        "camera_id": camera_id,
        "start_time": abs_start,
        "end_time": abs_end,
        "file": Path(event_info.get("file_path", "")).name if event_info.get("file_path") else None
    })
    await dispatch_whatsapp_alert(session, verdict, event_info, abs_start, abs_end)

# Serve static files (React build)
# app.mount("/", StaticFiles(directory="frontend/dist", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
