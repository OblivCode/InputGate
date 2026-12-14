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
  const [watchCountdown, setWatchCountdown] = useState(true)
  const [syncFailed, setSyncFailed] = useState(false)
  const [theme, setTheme] = useState(getInitialTheme)
  const pending = useRef(false)
  // Invalidate any background response when a user action starts.
  const revision = useRef(0)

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

  // Read-only polling never owns the user-action lock.
  // Stop polling once recovery has ended and the device list is synchronised.
  useEffect(() => {
    if (!ready || !watchCountdown) return
    let cancelled = false
    let polling = false

    const poll = async () => {
      if (pending.current || polling) return
      polling = true
      const current = revision.current

      try {
        const remaining = await api.getCountdown()
        // Recover a missed device snapshot as soon as the connection responds.
        const result = remaining === 0 || syncFailed ? await api.getDevices() : null

        // A newer user action takes precedence over an older poll response.
        if (cancelled || current !== revision.current || pending.current) return
        setCountdown(remaining)
        setSyncFailed(false)
        if (result !== null) {
          setDevices(result)
        }
        if (remaining === 0) setWatchCountdown(false)
      } catch (error) {
        if (!cancelled && current === revision.current && !pending.current) {
          setSyncFailed(true)
          console.warn('Unable to update recovery countdown:', error)
        }
      } finally {
        polling = false
      }
    }

    const interval = setInterval(poll, 250)
    poll()
    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [ready, watchCountdown, syncFailed])

  // Serialise user actions, but never discard one because of a background read.
  const runAction = async (operation, errorMessage) => {
    if (pending.current) return
    pending.current = true
    revision.current += 1
    setBusy(true)
    setWatchCountdown(true)

    try {
      await operation()
    } catch (error) {
      showError(errorMessage + error)
    } finally {
      // Always reconcile actual state, including after a failed mute request.
      try {
        const remaining = await api.getCountdown()
        const result = await api.getDevices()
        setCountdown(remaining)
        setDevices(result)
        setSyncFailed(false)
        setWatchCountdown(remaining > 0)
      } catch (error) {
        // Keep polling until the authoritative service responds again.
        setSyncFailed(true)
        console.warn('Unable to synchronise device states:', error)
      } finally {
        pending.current = false
        setBusy(false)
      }
    }
  }

  const cancelCountdown = () => runAction(async () => {
    // False means recovery already ended; synchronise the resulting state.
    await api.cancelCountdown()
  }, 'Unable to cancel countdown: ')

  const refreshDevices = () => runAction(async () => {
    setDevices(await api.refreshDevices())
  }, 'Failed to refresh devices: ')

  const handleMute = (device) => runAction(async () => {
    const mute = !device.is_muted
    const is_muted = await api.setMuted(device.id, mute)
    if (typeof is_muted !== 'boolean' || is_muted !== mute) {
      throw new Error('Unable to set the requested mute state for ' + device.name)
    }
  }, 'Failed to set mute state: ')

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
        {syncFailed && (
          <p role="status" className="status-message">Device status unavailable. Retrying connection...</p>
        )}
        {!syncFailed && countdown > 0 && (
          <section role="status" aria-live="polite">
            <p>Restoring input in {countdown}s.</p>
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
