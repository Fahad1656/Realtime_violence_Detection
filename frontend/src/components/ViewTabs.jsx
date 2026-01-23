import React from 'react'

const tabs = [
  { id: 'setup', label: 'Setup' },
  { id: 'monitor', label: 'Monitor' },
  { id: 'library', label: 'Library' },
]

export default function ViewTabs({ activeView, onChange }) {
  return (
    <nav className="view-tabs">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          className={`tab ${activeView === tab.id ? 'active' : ''}`}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
        </button>
      ))}
    </nav>
  )
}
