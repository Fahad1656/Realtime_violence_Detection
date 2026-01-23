import React from 'react'

export default function WhatsAppCard({
  whatsAppStatus,
  recipients,
  numbersInput,
  setNumbersInput,
  refreshWhatsAppStatus,
  addRecipient,
}) {
  return (
    <section className="card whatsapp">
      <div className="card-header">
        <div>
          <p className="eyebrow">Step 1</p>
          <h3>Link WhatsApp device</h3>
        </div>
        <span className={`pill ${whatsAppStatus?.connected ? 'success' : 'warn'}`}>
          {whatsAppStatus?.connected ? 'Connected' : 'Scan to connect'}
        </span>
      </div>
      <div className="wa-grid">
        <div className="qr-box">
          {whatsAppStatus?.qr ? (
            <img
              alt="WhatsApp QR"
              src={`https://api.qrserver.com/v1/create-qr-code/?size=220x220&data=${encodeURIComponent(
                whatsAppStatus.qr
              )}`}
            />
          ) : (
            <div className="qr-placeholder">
              <p>{whatsAppStatus?.connected ? 'Device already linked' : 'Waiting for QR...'}</p>
            </div>
          )}
          <p className="helper">Status: {whatsAppStatus?.status || 'unknown'}</p>
          <button className="ghost" onClick={refreshWhatsAppStatus}>
            Refresh status
          </button>
        </div>
        <div className="recipients">
          <p className="eyebrow">Alert recipients (max 3)</p>
          <div className="chips">
            {(recipients || []).map((num) => (
              <span key={num} className="chip">
                {num}
              </span>
            ))}
          </div>
          <div className="input-row">
            <input
              value={numbersInput}
              onChange={(e) => setNumbersInput(e.target.value)}
              placeholder="8801XXXXXXXXX, 8801YYYYYYYYY"
            />
            <button onClick={addRecipient}>Save</button>
          </div>
          <p className="helper">
            Clips will be sent with severity tags: "very serious" for violent, "nothing serious" otherwise.
          </p>
        </div>
      </div>
    </section>
  )
}
