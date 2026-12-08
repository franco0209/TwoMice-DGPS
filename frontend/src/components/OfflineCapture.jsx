import { useCallback, useEffect, useState } from 'react'

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : `Error ${r.status}`)
  return j
}

/** Grabar las dos antenas (IQ) y procesar después: dos RTL-SDR en tiempo real no caben en un portátil. */
export default function OfflineCapture({ onOpen }) {
  const [info, setInfo] = useState(null)
  const [job, setJob] = useState({ state: 'idle' })
  const [seconds, setSeconds] = useState(180)
  const [swap, setSwap] = useState(false)
  const [pair, setPair] = useState('')
  const [err, setErr] = useState('')
  const busy = job.state === 'recording' || job.state === 'processing'

  const refresh = useCallback(() => Promise.all([api('/api/offline/info'), api('/api/offline/status')])
    .then(([i, s]) => { setInfo(i); setJob(s); setErr('') })
    .catch(() => setErr('No se pudo contactar al backend (¿uvicorn en :8000?)')), [])

  useEffect(() => {
    const t = setTimeout(refresh, 0)
    return () => clearTimeout(t)
  }, [refresh])
  useEffect(() => {
    if (!busy) return undefined
    const t = setInterval(refresh, 1500)
    return () => clearInterval(t)
  }, [busy, refresh])

  const run = async (path, body) => {
    setErr('')
    try { setJob(await api(path, body)) } catch (e) { setErr(e.message) }
  }
  const open = async () => {
    try { onOpen(await api(`/api/analysis/sessions/${encodeURIComponent(job.result.session_id)}/result`)) } catch (e) { setErr(e.message) }
  }
  const process = () => {
    const [ref, rover] = pair.split('|')
    run('/api/offline/process', { ref, rover })
  }
  const res = job.result

  return (
    <section className="card">
      <h2>Grabar y procesar (dos RTL-SDR, offline)</h2>
      <p>Graba la señal cruda de las dos antenas a la vez y la procesa después con GNSS-SDR. Coloque las antenas a cielo abierto, juntas y quietas.
        Al terminar calcula el diferencial y la fusión.</p>
      {info?.missing_tools.length > 0 && <p className="error">Faltan herramientas: {info.missing_tools.join(', ')}</p>}
      <div className="fields">
        <label>Duración (s)
          <input type="number" min={info?.min_seconds ?? 60} max={info?.max_seconds ?? 900} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} />
        </label>
        <label className="inline"><input type="checkbox" checked={swap} onChange={(e) => setSwap(e.target.checked)} /> Intercambiar (dongle 1 = referencia)</label>
      </div>
      {info && <p className="muted note">Libre: {info.free_gb} GB · máximo que cabe: {info.max_seconds} s. Recomendado ≥ 180 s (hay que decodificar las efemérides).</p>}
      <div className="row">
        <button className="btn-primary" disabled={busy || !info || seconds > info.max_seconds || seconds < info.min_seconds}
          onClick={() => run('/api/offline/record', { seconds, swap })}>Grabar y procesar</button>
        {busy && <button className="btn-sec" onClick={() => run('/api/offline/cancel', {})}>Cancelar</button>}
      </div>
      {info?.recordings.length > 0 && (
        <div className="fields">
          <label>…o procesar una grabación guardada
            <select value={pair} onChange={(e) => setPair(e.target.value)}>
              <option value="">— elegir —</option>
              {info.recordings.map((r) => <option key={r.ref} value={`${r.ref}|${r.rover}`}>{r.ref} + {r.rover} ({r.seconds} s)</option>)}
            </select>
          </label>
          <button className="btn-sec" disabled={busy || !pair} onClick={process}>Procesar</button>
        </div>
      )}
      {job.state !== 'idle' && (
        <p className={job.state === 'error' ? 'error' : ''}>
          <strong>{{ recording: 'Grabando', processing: 'Procesando', done: 'Terminado', error: 'Error' }[job.state]}:</strong> {job.message}
        </p>
      )}
      {res && (
        <>
          <p>Sesión <strong>{res.session_id}</strong> · satélites comunes: {res.satellites.join(', ')}
            {res.fusion && ` · CEP95 móvil solo ${res.fusion.rover_raw.toFixed(1)} m, con portadora ${res.fusion.rover_smooth.toFixed(1)} m, fusión + portadora ${res.fusion.fused_smooth.toFixed(1)} m`}
          </p>
          {res.warnings.map((w) => <p key={w} className="warn">{w}</p>)}
          {res.differential && <button className="btn-primary" onClick={open}>Ver en Comparación</button>}
        </>
      )}
      {err && <p className="error">{err}</p>}
    </section>
  )
}
