import { useState, useEffect, useRef } from 'react'
import './App.css'

const API_TIMEOUT = 5000 // 5 seconds

export function showError(message) {
  const dialog = document.getElementById('error-dialog')
  const msgEl = document.getElementById('error-dialog-message')

  if (dialog && msgEl) {
    msgEl.textContent = message
    if (!dialog.open) dialog.showModal()
  } else {
    console.error(message)
  }
}

const api = {
  getDevices: () => window.pywebview.api.getDevices(),
  getCountdown: () => window.pywebview.api.getCountdown(),
  cancelCountdown: () => window.pywebview.api.cancelCountdown(),
  refreshDevices: () => window.pywebview.api.refreshDevices(),
  setMuted: (device_id, mute) => window.pywebview.api.setMuted(device_id, mute),
}

function getInitialTheme() {
  try {
    const theme = localStorage.getItem('inputgate-theme')
    if (theme === 'light' || theme === 'dark') return theme
  } catch {
    // Storage may be unavailable in some webview environments.
  }

  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function App() {
  const [devices, setDevices] = useState([])
  const [loading, setLoading] = useState(true)
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [countdown, setCountdown] = useState(0)
  const [watchCountdown, setWatchCountdown] = useState(false)
  const [theme, setTheme] = useState(getInitialTheme)
  const pending = useRef(false)

  useEffect(() => {
    document.documentElement.dataset.theme = theme

    try {
      localStorage.setItem('inputgate-theme', theme)
    } catch {
      // Theme still works for the current session.
    }
  }, [theme])

  // Retrieve the cached device list when the Python bridge is ready.
  useEffect(() => {
    let cancelled = false
    let started = false

    const connect = async () => {
      if (started || cancelled) return

      // The API object can exist before pywebview exposes its methods.
      const bridge = window.pywebview?.api
      if (
        typeof bridge?.getDevices !== 'function' ||
        typeof bridge?.refreshDevices !== 'function' ||
        typeof bridge?.setMuted !== 'function' ||
        typeof bridge?.getCountdown !== 'function' ||
        typeof bridge?.cancelCountdown !== 'function'
      ) return

      started = true
      clearInterval(interval)
      clearTimeout(timeout)
      window.removeEventListener('pywebviewready', connect)

      try {
        const result = await api.getDevices()
        if (!cancelled) setDevices(result)
      } catch (error) {
        if (!cancelled) showError('Failed to get devices: ' + error)
      } finally {
        if (!cancelled) {
          setReady(true)
          setLoading(false)
        }
      }
    }

    const interval = setInterval(connect, 100)
    const timeout = setTimeout(() => {
      clearInterval(interval)
      window.removeEventListener('pywebviewready', connect)
      if (!cancelled) {
        setLoading(false)
        showError('Failed to connect to backend API within timeout.')
      }
    }, API_TIMEOUT)

    // Handle both a newly injected bridge and one already ready on mount.
    window.addEventListener('pywebviewready', connect)
    connect()

    return () => {
      cancelled = true
      clearInterval(interval)
      clearTimeout(timeout)
      window.removeEventListener('pywebviewready', connect)
    }
  }, [])

  // The service owns the deadline. Poll only while recovery may be active.
  useEffect(() => {
    if (!ready || !watchCountdown) return
    let cancelled = false

    const interval = setInterval(async () => {
      if (pending.current) return
      pending.current = true
      try {
        const remaining = await api.getCountdown()
        if (cancelled) return
        setCountdown(remaining)
        if (remaining === 0) {
          const result = await api.getDevices()
          if (!cancelled) {
            setDevices(result)
            setWatchCountdown(false)
          }
        }
      } catch (error) {
        if (!cancelled) console.warn('Unable to update recovery countdown:', error)
      } finally {
        pending.current = false
      }
    }, 250)

    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [ready, watchCountdown])

  const cancelCountdown = async () => {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    try {
      await api.cancelCountdown()
      setCountdown(await api.getCountdown())
      setDevices(await api.getDevices())
    } catch (error) {
      showError('Unable to cancel countdown: ' + error)
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  const refreshDevices = async () => {
    if (pending.current) return
    pending.current = true
    setBusy(true)

    try {
      const result = await api.refreshDevices()
      setDevices(result)
    } catch (error) {
      showError('Failed to refresh devices: ' + error)
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  const handleMute = async (device) => {
    if (pending.current) return
    pending.current = true
    setBusy(true)

    try {
      const mute = !device.is_muted
      const is_muted = await api.setMuted(device.id, mute)

      if (typeof is_muted !== 'boolean') {
        throw new Error('Invalid mute state returned by backend.')
      }

      // Replace the selected device using the actual state reported by Python.
      setDevices(previous => {
        const updated_devices = []

        for (const item of previous) {
          if (item.id === device.id) {
            updated_devices.push({ ...item, is_muted: is_muted })
          } else {
            updated_devices.push(item)
          }
        }

        return updated_devices
      })

      const remaining = await api.getCountdown()
      setCountdown(remaining)
      setWatchCountdown(remaining > 0)
      if (remaining === 0) setDevices(await api.getDevices())

      if (is_muted !== mute) {
        showError('Unable to set the requested mute state for ' + device.name)
      }
    } catch (error) {
      showError('Failed to set mute state: ' + error)
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  let muted_count = 0
  for (const device of devices) {
    if (device.is_muted) muted_count += 1
  }

  return (
    <div className="app-container">
      <dialog id="error-dialog" className="error-dialog">
        <h3>Error</h3>
        <p id="error-dialog-message"></p>
        <button type="button" onClick={() => document.getElementById('error-dialog')?.close()}>
          Close
        </button>
      </dialog>

      <header className="app-header">
        <h1>InputGate</h1>
        <div className="header-actions">
          <button type="button" disabled={!ready || busy} onClick={refreshDevices}>
            Refresh
          </button>
          <button
            type="button"
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          >
            {theme === 'dark' ? 'Light' : 'Dark'}
          </button>
        </div>
      </header>

      <main className="app-main">
        {countdown > 0 && (
          <section role="status" aria-live="polite">
            <p>All devices muted. Restoring input in {countdown}s.</p>
            <button type="button" disabled={busy} onClick={cancelCountdown}>
              Cancel countdown (keep muted)
            </button>
          </section>
        )}
        {loading && <p className="status-message">Loading devices...</p>}
        {!loading && ready && devices.length === 0 && (
          <p className="status-message">No input devices detected.</p>
        )}

        <div className="device-list">
          {devices.map(device => (
            <div key={device.id} className={`device-card ${device.is_muted ? 'muted' : ''}`}>
              <h3 className="device-name">{device.name}</h3>
              <button
                type="button"
                className="btn-toggle"
                aria-pressed={device.is_muted}
                aria-label={`${device.is_muted ? 'Unmute' : 'Mute'} ${device.name}`}
                disabled={busy}
                onClick={() => handleMute(device)}
              >
                {device.is_muted ? 'Muted' : 'Mute'}
              </button>
            </div>
          ))}
        </div>

        {ready && <p className="device-summary">{devices.length} devices · {muted_count} muted</p>}
      </main>
    </div>
  )
}

export default App
