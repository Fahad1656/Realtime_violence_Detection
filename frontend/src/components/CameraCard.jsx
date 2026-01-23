import React from 'react'

export default function CameraCard({
  cameras,
  cameraForm,
  setCameraForm,
  addCamera,
  toggleCamera,
  activeCameraId,
  setActiveCameraId,
  updateCameraRtsp,
  setCanvasRef,
  maxCameras,
}) {
  const total = Object.keys(cameras).length

  return (
    <section className="card cameras">
      <div className="card-header">
        <div>
          <p className="eyebrow">Step 2</p>
          <h3>Add up to three CC cams</h3>
        </div>
        <span className="pill neutral">
          {total}/{maxCameras} linked
        </span>
      </div>
      <div className="form-grid">
        <input
          value={cameraForm.id}
          onChange={(e) => setCameraForm({ ...cameraForm, id: e.target.value })}
          placeholder="ID (cam1)"
        />
        <input
          value={cameraForm.label}
          onChange={(e) => setCameraForm({ ...cameraForm, label: e.target.value })}
          placeholder="Label (Lobby)"
        />
        <input
          value={cameraForm.rtsp}
          onChange={(e) => setCameraForm({ ...cameraForm, rtsp: e.target.value })}
          placeholder="rtsp://user:pass@ip:port/path"
        />
        <button onClick={addCamera} disabled={total >= maxCameras}>
          Add camera
        </button>
      </div>

      <div className="camera-list">
        {Object.values(cameras).map((cam) => (
          <div
            key={cam.id}
            className={`camera-item ${activeCameraId === cam.id ? 'active' : ''}`}
            onClick={() => setActiveCameraId(cam.id)}
          >
            <div className="camera-meta">
              <div>
                <p className="eyebrow">{cam.id}</p>
                <strong>{cam.label}</strong>
                <p className="helper">{cam.rtsp || 'No RTSP set'}</p>
              </div>
              <span className={`pill ${cam.status === 'connected' ? 'success' : 'neutral'}`}>{cam.status}</span>
            </div>
            <div className="camera-controls">
              <canvas ref={setCanvasRef(cam.id)} className="mini-canvas" />
              <div className="btn-row">
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    toggleCamera(cam.id, cam.status === 'connected' ? 'stop' : 'start')
                  }}
                >
                  {cam.status === 'connected' ? 'Stop' : 'Start'}
                </button>
                <button
                  className="ghost"
                  onClick={(e) => {
                    e.stopPropagation()
                    updateCameraRtsp(cam.id)
                  }}
                >
                  Update RTSP
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
