import React from 'react'
import { Line } from 'react-chartjs-2'

export default function LiveMonitorCard({
  cameras,
  activeCamera,
  activeCameraId,
  setActiveCameraId,
  streamChart,
  formatBDTTime,
  setCanvasRef,
}) {
  const cameraList = Object.values(cameras)

  return (
    <section className="card live">
      <div className="card-header">
        <div>
          <p className="eyebrow">Monitor</p>
          <h3>Live stream + detection</h3>
        </div>
        <span className="pill neutral">{activeCamera?.label || 'Select a camera'}</span>
      </div>

      {cameraList.length > 0 && (
        <div className="camera-switch">
          {cameraList.map((cam) => (
            <button
              key={cam.id}
              className={`chip-button ${activeCameraId === cam.id ? 'active' : ''}`}
              onClick={() => setActiveCameraId(cam.id)}
            >
              {cam.label || cam.id}
            </button>
          ))}
        </div>
      )}

      <div className="live-grid">
        <div className="live-video">
          {activeCamera ? (
            <canvas ref={setCanvasRef(activeCamera.id)} className="live-canvas" />
          ) : (
            <div className="empty">Choose a camera to view</div>
          )}
        </div>
        <div className="chart-wrap">
          {activeCamera && (activeCamera.scoreHistory?.length || 0) > 0 ? (
            <div style={{ flex: 1, minHeight: 0, position: 'relative' }}>
              <Line
                key={`stream-${activeCamera?.streamUpdateCounter || 0}`}
                data={streamChart}
                options={{
                  responsive: true,
                  maintainAspectRatio: false,
                  animation: false,
                  parsing: false,
                  scales: {
                    y: { min: 0, max: 1.1, grid: { color: '#1f2c3d' }, ticks: { color: '#cdd5e0' } },
                    x: {
                      type: 'linear',
                      grid: { color: '#1f2c3d' },
                      ticks: {
                        color: '#cdd5e0',
                        callback: (value) => {
                          const point = activeCamera?.scoreHistory?.find((p) => Math.abs((p.time || 0) - value) < 0.5)
                          return point?.label || formatBDTTime(point?.server_ts) || ''
                        },
                        autoSkip: true,
                        maxTicksLimit: 8,
                      },
                      title: { display: true, text: '← Server Time (BDT)', color: '#cdd5e0' },
                    },
                  },
                  plugins: {
                    legend: { display: false },
                    tooltip: {
                      callbacks: {
                        title: (context) => {
                          const dataIndex = context[0].dataIndex
                          const point = activeCamera?.scoreHistory?.[dataIndex]
                          return point?.label || formatBDTTime(point?.server_ts) || ''
                        },
                        label: (context) => `Score: ${context.parsed.y.toFixed(3)}`,
                      },
                    },
                  },
                }}
              />
            </div>
          ) : (
            <div className="chart-placeholder">No live scores yet. Start a camera or use the upload tester below.</div>
          )}
          <div className="info-row">
            <div>
              <p className="helper">Server time (BDT)</p>
              <strong>{activeCamera?.lastServerTs ? formatBDTTime(activeCamera.lastServerTs) : '—'}</strong>
            </div>
            <div>
              <p className="helper">Recording</p>
              <strong>{activeCamera?.recordingInfo?.file || '—'}</strong>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
