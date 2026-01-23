import React from 'react'
import { Line } from 'react-chartjs-2'

export default function LibraryCard({
  handleFileUpload,
  uploadVideoUrl,
  uploadScores,
  uploadCursor,
  cursorPlugin,
  formatTime,
  videoRef,
  showIncidents,
  incidents,
  selectedIncident,
  playIncident,
  setShowIncidents,
  loadIncidents,
}) {
  return (
    <section className="card incidents">
      <div className="card-header">
        <div>
          <p className="eyebrow">Library</p>
          <h3>Upload & recorded incidents</h3>
        </div>
        <button
          className="ghost"
          onClick={() => {
            setShowIncidents((v) => !v)
            loadIncidents()
          }}
        >
          {showIncidents ? 'Hide list' : `Show incidents (${incidents.length})`}
        </button>
      </div>

      <div className="upload-block">
        <p className="helper">Offline video check</p>
        <div className="input-row">
          <input type="file" accept=".mp4,.avi,.mov,.mkv,.webm,.flv" onChange={handleFileUpload} />
        </div>
        {uploadVideoUrl && (
          <div className="upload-preview">
            <video ref={videoRef} src={uploadVideoUrl} controls />
            <div className="upload-chart">
              <Line
                key={`upload-${uploadCursor}`}
                data={{
                  datasets: [
                    {
                      data: uploadScores.map((s, i) => ({ x: i, y: s })),
                      borderColor: '#4fd1c5',
                      borderWidth: 3,
                      pointRadius: 0,
                      tension: 0.2,
                    },
                  ],
                }}
                options={{
                  responsive: true,
                  maintainAspectRatio: false,
                  animation: false,
                  scales: {
                    y: { min: 0, max: 1.1, grid: { color: '#1f2c3d' }, ticks: { color: '#cdd5e0' } },
                    x: {
                      type: 'linear',
                      grid: { color: '#1f2c3d' },
                      ticks: {
                        color: '#cdd5e0',
                        callback: (value) => formatTime(value),
                        autoSkip: true,
                        maxTicksLimit: 12,
                      },
                      title: { display: true, text: 'Elapsed Time (MM:SS)', color: '#cdd5e0' },
                    },
                  },
                  plugins: { legend: { display: false } },
                }}
                plugins={[cursorPlugin]}
              />
            </div>
          </div>
        )}
      </div>

      {showIncidents && (
        <div className="incident-list">
          {incidents.map((incident) => (
            <div
              key={incident.filename}
              className={`incident ${selectedIncident?.filename === incident.filename ? 'active' : ''}`}
              onClick={() => playIncident(incident)}
            >
              <div>
                <strong>{incident.timestamp}</strong>
                <p className="helper">
                  Duration {incident.duration}s · {incident.size_mb} MB
                </p>
              </div>
              <span>▶</span>
            </div>
          ))}
          {incidents.length === 0 && <p className="helper">No incidents yet</p>}
        </div>
      )}
    </section>
  )
}
