import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
} from 'chart.js'
import './App.css'
import ViewTabs from './components/ViewTabs'
import WhatsAppCard from './components/WhatsAppCard'
import CameraCard from './components/CameraCard'
import LiveMonitorCard from './components/LiveMonitorCard'
import LibraryCard from './components/LibraryCard'

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend
)

const API_URL = 'http://localhost:8000'
const WS_URL = 'ws://localhost:8000/ws/stream'
const MAX_CAMERAS = 3
const MAX_RECIPIENTS = 3

function App() {
  const [whatsAppStatus, setWhatsAppStatus] = useState({ status: 'booting', connected: false, qr: null, user: null })
  const [recipients, setRecipients] = useState([])
  const [numbersInput, setNumbersInput] = useState('')
  const [cameraForm, setCameraForm] = useState({ id: 'cam1', label: 'Entrance', rtsp: '' })
  const [cameras, setCameras] = useState({})
  const [activeCameraId, setActiveCameraId] = useState(null)
  const [activeView, setActiveView] = useState('setup')
  const [statusMessage, setStatusMessage] = useState('Ready')
  const [statusTone, setStatusTone] = useState('ready')
  const [uploadScores, setUploadScores] = useState([])
  const [uploadVideoUrl, setUploadVideoUrl] = useState('')
  const [uploadCursor, setUploadCursor] = useState(0)
  const [incidents, setIncidents] = useState([])
  const [showIncidents, setShowIncidents] = useState(false)
  const [selectedIncident, setSelectedIncident] = useState(null)

  const canvasRefs = useRef({})
  const wsRef = useRef(null)
  const videoRef = useRef(null)
  const isDraggingRef = useRef(false)

  const getNextCameraId = (cameraMap) => {
    for (let i = 1; i <= MAX_CAMERAS; i += 1) {
      const id = `cam${i}`
      if (!cameraMap[id]) return id
    }
    return `cam${Object.keys(cameraMap).length + 1}`
  }

  const formatTime = useCallback((seconds) => {
    const hours = Math.floor(seconds / 3600)
    const mins = Math.floor((seconds % 3600) / 60)
    const secs = Math.floor(seconds % 60)
    if (hours > 0) return `${hours}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
    return `${mins}:${secs.toString().padStart(2, '0')}`
  }, [])

  const formatBDTTime = useCallback((unixSeconds) => {
    if (!unixSeconds) return ''
    try {
      return new Date(unixSeconds * 1000).toLocaleTimeString('en-GB', {
        timeZone: 'Asia/Dhaka',
        hour12: false,
      })
    } catch {
      return ''
    }
  }, [])

  const refreshWhatsAppStatus = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/whatsapp/status`)
      const data = await res.json()
      setWhatsAppStatus(data.status || {})
      setRecipients(data.recipients || [])
    } catch (err) {
      console.error('WhatsApp status fetch failed', err)
    }
  }, [])

  const connectWebSocket = useCallback(function connectWebSocketFn() {
    const ws = new WebSocket(WS_URL)
    ws.onopen = () => setStatusMessage('Connected to control channel')
    ws.onmessage = (event) => {
      const data = JSON.parse(event.data)
      const cameraId = data.camera_id

      if (data.type === 'cameras' && Array.isArray(data.cameras)) {
        const mapped = {}
        data.cameras.forEach((cam, idx) => {
          mapped[cam.camera_id || `cam${idx + 1}`] = {
            id: cam.camera_id || `cam${idx + 1}`,
            label: cam.camera_id || `Camera ${idx + 1}`,
            rtsp: cam.rtsp_url || '',
            status: cam.active ? 'connected' : 'idle',
            streamStart: cam.stream_start_time || null,
            scoreHistory: [],
            verificationEvents: [],
            streamUpdateCounter: 0,
            streamCursor: 0,
            recordingInfo: null,
            lastServerTs: null,
          }
        })
        setCameras(mapped)
        if (Object.keys(mapped).length > 0) {
          setActiveCameraId((prev) => prev || Object.keys(mapped)[0])
        }
        return
      }

      if (!cameraId) return

      setCameras((prev) => {
        const existing = prev[cameraId] || {
          id: cameraId,
          label: cameraId,
          rtsp: '',
          status: 'idle',
          streamStart: null,
          scoreHistory: [],
          verificationEvents: [],
          streamUpdateCounter: 0,
          streamCursor: 0,
          recordingInfo: null,
          lastServerTs: null,
        }

        if (data.type === 'status') {
          const nextStatus = data.status
          const update = {
            ...existing,
            status: nextStatus,
            streamStart: nextStatus === 'connected' ? Date.now() : existing.streamStart,
            scoreHistory: nextStatus === 'connected' ? [] : existing.scoreHistory,
            verificationEvents: nextStatus === 'connected' ? [] : existing.verificationEvents,
            streamUpdateCounter: nextStatus === 'connected' ? 0 : existing.streamUpdateCounter,
          }
          if (nextStatus === 'connected') setStatusTone('connected')
          return { ...prev, [cameraId]: update }
        }

        if (data.type === 'frame') {
          const canvas = canvasRefs.current[cameraId]
          if (canvas) {
            const ctx = canvas.getContext('2d')
            const img = new Image()
            img.onload = () => {
              canvas.width = img.width
              canvas.height = img.height
              ctx.drawImage(img, 0, 0)
            }
            img.src = 'data:image/jpeg;base64,' + data.image
          }
          return prev
        }

        if (data.type === 'score') {
          const elapsed = existing.streamStart ? (Date.now() - existing.streamStart) / 1000 : 0
          const labelTime = data.timestamp ? formatBDTTime(data.timestamp) : formatBDTTime(Date.now() / 1000)
          const WINDOW_SECONDS = 120
          const cutoff = elapsed - WINDOW_SECONDS
          const filtered = (existing.scoreHistory || []).filter((p) => p.time >= cutoff)
          const newEntry = { time: elapsed, server_ts: data.timestamp, score: data.score, label: labelTime }
          return {
            ...prev,
            [cameraId]: {
              ...existing,
              scoreHistory: [...filtered, newEntry],
              streamCursor: elapsed,
              streamUpdateCounter: (existing.streamUpdateCounter || 0) + 1,
              lastServerTs: data.timestamp || existing.lastServerTs,
            },
          }
        }

        if (data.type === 'verification') {
          const start = data.start_time ?? 0
          const end = data.end_time ?? data.start_time ?? 0
          const status = data.status || 'unverified'
          const history = existing.scoreHistory || []
          const tagged = history.map((entry) => {
            const ts = entry.server_ts || 0
            if (ts >= start - 2 && ts <= end + 2) {
              return { ...entry, verdict: status }
            }
            return entry
          })
          const events = [...(existing.verificationEvents || []), { start_time: start, end_time: end, status, file: data.file || null }]
          return {
            ...prev,
            [cameraId]: {
              ...existing,
              scoreHistory: tagged,
              verificationEvents: events.slice(-30),
              streamUpdateCounter: (existing.streamUpdateCounter || 0) + 1,
            },
          }
        }

        if (data.type === 'recording') {
          const path = data.path || (data.filename ? `/stream/recordings/${data.filename}` : data.file ? `/stream/recordings/${data.file}` : '')
          return {
            ...prev,
            [cameraId]: {
              ...existing,
              recordingInfo: {
                status: data.status,
                file: data.file || data.filename,
                path,
                startTime: data.start_time,
                startTimeBDT: data.start_time_bdt,
              },
            },
          }
        }

        if (data.type === 'error') {
          setStatusMessage(data.message || 'Stream error')
          setStatusTone('error')
        }

        return { ...prev, [cameraId]: existing }
      })
    }
    ws.onerror = () => setStatusMessage('Connection error')
    ws.onclose = () => setTimeout(connectWebSocketFn, 2000)
    wsRef.current = ws
  }, [formatBDTTime])

  const handleFileUpload = async (e) => {
    const file = e.target.files[0]
    if (!file) return
    setStatusMessage('Processing upload...')
    const formData = new FormData()
    formData.append('video', file)
    try {
      const res = await fetch(`${API_URL}/upload`, { method: 'POST', body: formData })
      const data = await res.json()
      setUploadScores(data.scores)
      const videoPath = `${API_URL}/video/${data.video}`
      setUploadVideoUrl(videoPath)
      setUploadCursor(0)
      setStatusMessage('Upload processed')
      console.log('Video loaded:', videoPath, 'Scores:', data.scores.length)
    } catch (error) {
      setStatusMessage('Upload failed')
      setStatusTone('error')
      console.error('Upload error:', error)
    }
  }

  const loadIncidents = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/incidents`)
      const data = await res.json()
      setIncidents(data.incidents || [])
    } catch (error) {
      console.error('Failed to load incidents:', error)
    }
  }, [])

  const playIncident = (incident) => {
    setSelectedIncident(incident)
    setUploadVideoUrl(`${API_URL}/incidents/${incident.filename}`)
    setUploadScores([])
    setStatusMessage('Reviewing recorded incident')
  }

  useEffect(() => {
    connectWebSocket()
    refreshWhatsAppStatus()
    loadIncidents()
    const poll = setInterval(refreshWhatsAppStatus, 6000)
    return () => {
      clearInterval(poll)
      wsRef.current?.close()
    }
  }, [connectWebSocket, refreshWhatsAppStatus, loadIncidents])

  useEffect(() => {
    const video = videoRef.current
    if (!video || !uploadVideoUrl) return

    const sync = () => setUploadCursor(video.currentTime)

    video.addEventListener('timeupdate', sync)
    video.addEventListener('seeked', sync)
    video.addEventListener('play', sync)
    video.addEventListener('pause', sync)

    return () => {
      video.removeEventListener('timeupdate', sync)
      video.removeEventListener('seeked', sync)
      video.removeEventListener('play', sync)
      video.removeEventListener('pause', sync)
    }
  }, [uploadVideoUrl])

  useEffect(() => {
    const nextId = getNextCameraId(cameras)
    if (!cameraForm.id || cameras[cameraForm.id]) {
      setCameraForm((prev) => ({ ...prev, id: nextId }))
    }
  }, [cameras, cameraForm.id])

  const addCamera = () => {
    const total = Object.keys(cameras).length
    if (total >= MAX_CAMERAS) {
      setStatusMessage('Camera limit reached (3)')
      setStatusTone('error')
      return
    }
    const id = (cameraForm.id || `cam${total + 1}`).trim()
    if (cameras[id]) {
      setStatusMessage('Camera ID already exists')
      setStatusTone('error')
      return
    }
    setCameras((prev) => ({
      ...prev,
      [id]: {
        id,
        label: cameraForm.label || `Camera ${total + 1}`,
        rtsp: cameraForm.rtsp,
        status: 'idle',
        streamStart: null,
        scoreHistory: [],
        verificationEvents: [],
        streamUpdateCounter: 0,
        streamCursor: 0,
        recordingInfo: null,
      },
    }))
    setActiveCameraId(id)
    setCameraForm({ id: getNextCameraId({ ...cameras, [id]: true }), label: '', rtsp: '' })
  }

  const updateCameraRtsp = (cameraId) => {
    setCameras((prev) => ({
      ...prev,
      [cameraId]: {
        ...prev[cameraId],
        rtsp: cameraForm.rtsp || prev[cameraId]?.rtsp,
      },
    }))
  }

  const toggleCamera = (cameraId, action = 'start') => {
    const camera = cameras[cameraId]
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      setStatusMessage('WebSocket not ready')
      return
    }
    if (action === 'start' && !camera?.rtsp) {
      setStatusMessage('Provide RTSP URL')
      setStatusTone('error')
      return
    }
    wsRef.current.send(
      JSON.stringify({
        action: action === 'start' ? 'start' : 'stop',
        camera_id: cameraId,
        rtsp_url: camera?.rtsp,
      })
    )
  }

  const persistRecipients = async (numbers) => {
    try {
      await fetch(`${API_URL}/whatsapp/recipients`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ numbers }),
      })
      setRecipients(numbers)
      setNumbersInput('')
    } catch (err) {
      console.error('Failed to save recipients', err)
    }
  }

  const addRecipient = () => {
    const cleaned = numbersInput
      .split(',')
      .map((n) => n.trim())
      .filter(Boolean)
    const combined = Array.from(new Set([...(recipients || []), ...cleaned])).slice(0, MAX_RECIPIENTS)
    persistRecipients(combined)
  }

  const colorForStatus = (status) => {
    if (status === 'violent') return '#ff4d4f'
    if (status === 'false_positive') return '#f7b733'
    if (status === 'pending') return '#f7b733'
    return '#4fd1c5'
  }

  const activeCamera = activeCameraId ? cameras[activeCameraId] : null

  const cursorPlugin = useMemo(() => {
    const updateUploadCursor = (chart, event) => {
      if (uploadScores.length === 0) return
      const { scales } = chart
      if (!scales?.x) return
      const rect = chart.canvas.getBoundingClientRect()
      const x = event.clientX - rect.left
      const value = scales.x.getValueForPixel(x)
      const clamped = Math.max(0, Math.min(value, uploadScores.length - 1))
      setUploadCursor(clamped)
      if (videoRef.current) videoRef.current.currentTime = clamped
    }

    return {
      id: 'cursorLine',
      afterInit(chart) {
        const canvas = chart.canvas
        if (!canvas) return

        const handleDown = (event) => {
          isDraggingRef.current = true
          updateUploadCursor(chart, event)
        }
        const handleMove = (event) => {
          if (!isDraggingRef.current) return
          updateUploadCursor(chart, event)
        }
        const handleUp = () => {
          isDraggingRef.current = false
        }

        canvas.addEventListener('mousedown', handleDown)
        canvas.addEventListener('mousemove', handleMove)
        window.addEventListener('mouseup', handleUp)
        chart.$cursorCleanup = () => {
          canvas.removeEventListener('mousedown', handleDown)
          canvas.removeEventListener('mousemove', handleMove)
          window.removeEventListener('mouseup', handleUp)
        }
      },
      beforeDestroy(chart) {
        if (chart.$cursorCleanup) chart.$cursorCleanup()
      },
      afterDatasetsDraw(chart) {
        const { ctx, chartArea, scales } = chart
        if (!chartArea || !scales.x || !scales.y) return
        const xPos = scales.x.getPixelForValue(uploadCursor)
        if (xPos < chartArea.left || xPos > chartArea.right) return
        ctx.save()
        ctx.strokeStyle = '#ff4d4f'
        ctx.lineWidth = 3
        ctx.setLineDash([])
        ctx.beginPath()
        ctx.moveTo(xPos, chartArea.top)
        ctx.lineTo(xPos, chartArea.bottom)
        ctx.stroke()
        ctx.restore()
      },
    }
  }, [uploadScores.length, uploadCursor])

  const streamChart = useMemo(() => {
    if (!activeCamera || !activeCamera.scoreHistory) {
      return {
        datasets: [
          {
            label: 'Violence Score',
            data: [{ x: 0, y: 0 }],
            borderColor: '#4fd1c5',
            backgroundColor: 'rgba(79, 209, 197, 0.12)',
            borderWidth: 3,
            pointRadius: 0,
            tension: 0.25,
          },
        ],
      }
    }

    const points = activeCamera.scoreHistory.map((entry) => ({
      x: entry.time || 0,
      y: entry.score,
      verdict: entry.verdict,
      label: entry.label || formatBDTTime(entry.server_ts)
    }))
    
    return {
      datasets: [
        {
          label: 'Violence Score',
          data: points,
          borderColor: '#4fd1c5',
          backgroundColor: 'rgba(79, 209, 197, 0.12)',
          borderWidth: 3,
          pointRadius: (ctx) => {
            const entry = points[ctx.dataIndex]
            const verdict = entry?.verdict
            return verdict === 'violent' || verdict === 'false_positive' ? 5 : 0
          },
          pointBackgroundColor: (ctx) => {
            const entry = points[ctx.dataIndex]
            return colorForStatus(entry?.verdict)
          },
          segment: {
            borderColor: (ctx) => {
              const entry = points[ctx.p1DataIndex]
              if (!entry || !entry.verdict) return '#4fd1c5'
              return colorForStatus(entry.verdict)
            },
            borderWidth: (ctx) => {
              const entry = points[ctx.p1DataIndex]
              return entry?.verdict === 'violent' ? 4 : 3
            },
          },
          tension: 0.25,
          fill: false,
        },
      ],
    }
  }, [activeCamera, formatBDTTime])

  const setCanvasRef = (cameraId) => (node) => {
    canvasRefs.current[cameraId] = node
  }

  return (
    <div className="app">
      <header className="hero">
        <div>
          <p className="eyebrow">Teton | Multi-Cam Violence Watch</p>
          <h1>Real-time monitoring, auto-alerts to WhatsApp</h1>
          <p className="lede">Link WhatsApp, add up to three control-room cameras, and stream or review incidents without touching the core detection logic.</p>
        </div>
        <div className="status-chip">
          <span className={`dot ${statusTone}`}></span>
          {statusMessage}
        </div>
      </header>

      <ViewTabs activeView={activeView} onChange={setActiveView} />

      <main className="grid">
        {activeView === 'setup' && (
          <>
            <WhatsAppCard
              whatsAppStatus={whatsAppStatus}
              recipients={recipients}
              numbersInput={numbersInput}
              setNumbersInput={setNumbersInput}
              refreshWhatsAppStatus={refreshWhatsAppStatus}
              addRecipient={addRecipient}
            />
            <CameraCard
              cameras={cameras}
              cameraForm={cameraForm}
              setCameraForm={setCameraForm}
              addCamera={addCamera}
              toggleCamera={toggleCamera}
              activeCameraId={activeCameraId}
              setActiveCameraId={setActiveCameraId}
              updateCameraRtsp={updateCameraRtsp}
              setCanvasRef={setCanvasRef}
              maxCameras={MAX_CAMERAS}
            />
          </>
        )}

        {activeView === 'monitor' && (
          <LiveMonitorCard
            cameras={cameras}
            activeCamera={activeCamera}
            activeCameraId={activeCameraId}
            setActiveCameraId={setActiveCameraId}
            streamChart={streamChart}
            formatBDTTime={formatBDTTime}
            setCanvasRef={setCanvasRef}
          />
        )}

        {activeView === 'library' && (
          <LibraryCard
            handleFileUpload={handleFileUpload}
            uploadVideoUrl={uploadVideoUrl}
            uploadScores={uploadScores}
            uploadCursor={uploadCursor}
            cursorPlugin={cursorPlugin}
            formatTime={formatTime}
            videoRef={videoRef}
            showIncidents={showIncidents}
            incidents={incidents}
            selectedIncident={selectedIncident}
            playIncident={playIncident}
            setShowIncidents={setShowIncidents}
            loadIncidents={loadIncidents}
          />
        )}
      </main>

      <footer>Clips auto-deliver to WhatsApp with severity notes, even when Gemini says "not violent".</footer>
    </div>
  )
}

export default App
