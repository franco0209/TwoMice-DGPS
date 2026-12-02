import { useEffect, useState } from 'react'
import Plot from './Plot.jsx'

const f = (v, d = 1) => (v == null || Number.isNaN(v) ? '—' : v.toFixed(d))
const COLOR = {
  rover_raw: '#f59e0b', ref_raw: '#9aa3b2', fused_raw: '#10b981', rover_smooth: '#8b5cf6', fused_smooth: '#2563eb',
}

const circle = (r, color, name, dash) => {
  const t = Array.from({ length: 121 }, (_, i) => (i * 2 * Math.PI) / 120)
  return { x: t.map((a) => r * Math.cos(a)), y: t.map((a) => r * Math.sin(a)), mode: 'lines', name, line: { color, width: 1.8, dash }, hoverinfo: 'name' }
}

async function call(path, method = 'GET') {
  const r = await fetch(path, { method })
  const j = await r.json().catch(() => ({}))
  return { ok: r.ok, status: r.status, j }
}

/** Dos antenas fusionadas a nivel de pseudorango + suavizado por portadora (alternativa al diferencial en posición). */
export default function FusionPanel({ sessionId }) {
  const [st, setSt] = useState({ id: null, state: 'loading', data: null, msg: '' }) // loading | ready | pending | na | busy | error
  const [show, setShow] = useState('fused_smooth')
  const cur = st.id === sessionId ? st : { id: sessionId, state: 'loading', data: null, msg: '' }

  useEffect(() => {
    if (!sessionId) return undefined
    let live = true
    call(`/api/analysis/sessions/${encodeURIComponent(sessionId)}/fusion`)
      .then(({ ok, status, j }) => {
        if (!live) return
        if (ok) setSt({ id: sessionId, state: 'ready', data: j, msg: '' })
        else if (status === 404) setSt({ id: sessionId, state: 'pending', data: null, msg: '' })
        else setSt({ id: sessionId, state: 'na', data: null, msg: j.detail || '' })
      })
      .catch(() => live && setSt({ id: sessionId, state: 'error', data: null, msg: 'No se pudo contactar al backend (¿uvicorn en :8000?)' }))
    return () => { live = false }
  }, [sessionId])

  const compute = async () => {
    setSt({ id: sessionId, state: 'busy', data: null, msg: '' })
    try {
      const { ok, j } = await call(`/api/analysis/sessions/${encodeURIComponent(sessionId)}/fusion`, 'POST')
      setSt(ok ? { id: sessionId, state: 'ready', data: j, msg: '' } : { id: sessionId, state: 'error', data: null, msg: j.detail || 'Error' })
    } catch {
      setSt({ id: sessionId, state: 'error', data: null, msg: 'No se pudo contactar al backend (¿uvicorn en :8000?)' })
    }
  }

  if (!sessionId || cur.state === 'loading') return null
  if (cur.state === 'na') {
    return (
      <section className="card">
        <h2>Dos antenas como un solo receptor</h2>
        <p className="muted">Esta sesión no incluye las observaciones (RINEX) de los dos receptores, así que no se puede fusionar. {cur.msg}</p>
      </section>
    )
  }
  if (cur.state !== 'ready') {
    return (
      <section className="card">
        <h2>Dos antenas como un solo receptor</h2>
        <p>Restar posiciones no funciona cuando domina el ruido propio de cada receptor. Alternativa: <strong>promediar</strong> las medidas de ambas antenas
          (pseudorangos) en una sola solución y reducir el ruido con la <strong>fase de portadora</strong>.</p>
        {cur.state === 'error' && <p className="error">{cur.msg}</p>}
        <button className="btn-primary" disabled={cur.state === 'busy'} onClick={compute}>
          {cur.state === 'busy' ? 'Calculando…' : 'Calcular fusión'}
        </button>
      </section>
    )
  }

  const d = cur.data
  const base = d.methods.find((m) => m.key === d.baseline)
  const sel = d.methods.find((m) => m.key === show) || d.methods[0]
  const rmax = Math.max(base.cep95, sel.cep95, ...base.series.map(([e, n]) => Math.hypot(e, n)), ...sel.series.map(([e, n]) => Math.hypot(e, n))) * 1.12
  const pts = (m, op) => ({ x: m.series.map((p) => p[0]), y: m.series.map((p) => p[1]), mode: 'markers', name: m.label, marker: { size: 5, color: COLOR[m.key], opacity: op } })
  const best = d.methods.reduce((a, b) => (b.cep95 < a.cep95 ? b : a))
  const fusedSm = d.methods.find((m) => m.key === 'fused_smooth')
  const roverSm = d.methods.find((m) => m.key === 'rover_smooth')

  return (
    <>
      <section className="card">
        <h2>Dos antenas como un solo receptor · fusión + portadora</h2>
        <p>
          El diferencial en posición resta el error de la referencia. Aquí el error dominante es <strong>ruido propio</strong> e independiente en cada antena,
          así que en lugar de restarlo se <strong>promedia</strong>: las medidas de las dos antenas (pseudorangos, ponderadas por su señal) entran juntas en
          <em> una</em> sola solución, con un reloj por receptor. Además, la <strong>fase de portadora</strong> (muy poco ruidosa) suaviza el código de cada satélite.
        </p>
      </section>

      <div className="kpis">
        <div className="kpi"><span>1 receptor · CEP95</span><strong style={{ color: COLOR.rover_raw }}>{f(base.cep95)} m</strong><small>punto de partida (el móvil solo)</small></div>
        <div className="kpi"><span>Fusión de las dos · CEP95</span><strong style={{ color: COLOR.fused_raw }}>{f(d.methods.find((m) => m.key === 'fused_raw').cep95)} m</strong>
          <small>mejora {f(d.methods.find((m) => m.key === 'fused_raw').improvement_cep95, 0)} %</small></div>
        <div className="kpi"><span>Fusión + portadora · CEP95</span><strong style={{ color: COLOR.fused_smooth }}>{f(fusedSm.cep95)} m</strong>
          <small>mejora {f(fusedSm.improvement_cep95, 0)} % (IC95 {f(fusedSm.improvement_ci[0], 0)} a {f(fusedSm.improvement_ci[1], 0)} %)</small></div>
        <div className="kpi"><span>Épocas</span><strong>{d.epochs}</strong><small>C/N0 medio ref {f(d.mean_cn0.ref, 0)} · móvil {f(d.mean_cn0.rover, 0)} dB-Hz</small></div>
      </div>

      <div className="grid2">
        <section className="card">
          <h2>CEP95 por método (m)</h2>
          <Plot
            data={[{ type: 'bar', orientation: 'h', y: d.methods.map((m) => m.label), x: d.methods.map((m) => m.cep95),
              marker: { color: d.methods.map((m) => COLOR[m.key]) }, text: d.methods.map((m) => `${f(m.cep95)} m`), textposition: 'outside' }]}
            layout={{ margin: { l: 230, r: 40, t: 10, b: 40 }, xaxis: { title: { text: 'm (menor es mejor)' }, rangemode: 'tozero' }, yaxis: { autorange: 'reversed' }, showlegend: false }}
            height={330}
          />
          <p className="muted note">Dispersión alrededor de la mediana de cada método, sobre las mismas {d.epochs} épocas. Es <strong>precisión</strong>, no exactitud.</p>
        </section>
        <section className="card">
          <h2>Nube de lecturas</h2>
          <div className="fields">
            <label>Comparar el 1 receptor con:
              <select value={show} onChange={(e) => setShow(e.target.value)}>
                {d.methods.filter((m) => m.key !== d.baseline).map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
              </select>
            </label>
          </div>
          <Plot
            data={[pts(base, 0.4), pts(sel, 0.7), circle(base.cep95, COLOR[base.key], `CEP95 ${f(base.cep95)} m`, 'dash'), circle(sel.cep95, COLOR[sel.key], `CEP95 ${f(sel.cep95)} m`, 'dash')]}
            layout={{ xaxis: { title: { text: 'Este (m)' }, range: [-rmax, rmax] }, yaxis: { title: { text: 'Norte (m)' }, range: [-rmax, rmax], scaleanchor: 'x' } }}
            height={330}
          />
        </section>
      </div>

      <section className="card lesson">
        <table className="mini">
          <thead><tr><th>Método</th><th>CEP50</th><th>CEP95</th><th>Mejora CEP95 vs 1 receptor</th></tr></thead>
          <tbody>
            {d.methods.map((m) => (
              <tr key={m.key}>
                <td style={{ color: COLOR[m.key] }}>{m.label}</td><td>{f(m.cep50)} m</td><td>{f(m.cep95)} m</td>
                <td>{m.improvement_cep95 == null ? '—' : `${f(m.improvement_cep95, 0)} %  (IC95 ${f(m.improvement_ci[0], 0)} a ${f(m.improvement_ci[1], 0)} %)`}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          <strong>Lectura.</strong> Promediar dos antenas con ruido independiente reduce el error cerca de lo esperado (√2 ≈ 29 %), y la portadora aporta la
          mayor parte de la ganancia. El mejor método aquí es <strong>{best.label}</strong> ({f(best.cep95)} m).
          {roverSm && fusedSm && fusedSm.cep95 >= roverSm.cep95 && ' Con portadora, la segunda antena no mejora a la antena sola: la referencia es más débil y aporta ruido.'}
        </p>
        <p className="muted">
          Límites: intervalos por bootstrap de bloques de {d.block_s} s (las épocas consecutivas están correlacionadas); la altura se fija en {f(d.height, 1)} m
          y no se mide exactitud (sin posición verdadera, no se ve el sesgo común como la atmósfera); dos antenas en el mismo punto, sin línea base.
        </p>
      </section>
    </>
  )
}
