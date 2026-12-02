import { useEffect, useRef, useState } from 'react'
import Plot from '../components/Plot.jsx'
import MapPanel from '../components/MapPanel.jsx'
import FusionPanel from '../components/FusionPanel.jsx'

const B = '#f59e0b' // 1 receptor
const A = '#2563eb' // diferencial
const GREY = '#8b95a8'
const f = (v, d = 1) => (v == null || Number.isNaN(v) ? '—' : v.toFixed(d))

const STEPS = [
  ['uno', '1 · Un receptor'],
  ['dos', '2 · Con diferencial'],
  ['comparar', '3 · Comparar'],
]

const circle = (r, color, name, dash, width = 1.8) => {
  const t = Array.from({ length: 121 }, (_, i) => (i * 2 * Math.PI) / 120)
  return {
    x: t.map((a) => r * Math.cos(a)), y: t.map((a) => r * Math.sin(a)), mode: 'lines', name,
    line: { color, width, dash }, hoverinfo: 'name',
  }
}

const points = (s, color, name, opacity = 0.65) => ({
  x: s.map((p) => p[0]), y: s.map((p) => p[1]), mode: 'markers', name,
  marker: { size: 5, color, opacity },
})

async function api(path) {
  const r = await fetch(path)
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.detail || `Error ${r.status}`)
  return j
}


const WorseNote = ({ data }) => (
  <p className="warn" style={{ margin: '10px 0' }}>
    <strong>En estos datos la corrección no mejoró: la nube creció un {f(-data.improvement.cep95, 0)} %.</strong>{' '}
    El diferencial solo elimina errores <em>compartidos</em> por los dos receptores (atmósfera, órbitas, relojes de los satélites).
    Aquí el error dominante es el <em>ruido propio</em> de cada receptor (señal débil, 4 o 5 satélites, receptores de bajo costo), que es independiente:
    al restarlo, se suma el ruido de la referencia al del móvil. Cuando el ruido propio domina, el diferencial en dominio de posición
    no ayuda: más abajo, «Dos antenas como un solo receptor» promedia las medidas en lugar de restarlas.
    {data.epochs.same_sats < 100 && ` Además solo ${data.epochs.same_sats} épocas tenían exactamente los mismos satélites en ambos receptores.`}
  </p>
)

const Lesson = ({ step, data }) => {
  const b = data.before, a = data.after, imp = data.improvement
  const bl = data.baseline
  if (step === 'uno') return (
    <>
      <h3>1 · Un solo receptor</h3>
      <p>Cada punto naranja es <strong>lo que el GPS dijo en un segundo</strong>. El receptor está quieto, pero las lecturas se esparcen sobre el mapa: ese esparcimiento es el <strong>error</strong>.</p>
      <p>Viene de la atmósfera (ionosfera y troposfera retrasan la señal), de pequeños errores de reloj y de órbita de los satélites, y del ruido del propio receptor.</p>
      <ul>
        <li><strong>Círculo continuo (CEP50):</strong> la mitad de las lecturas cae dentro, a menos de <strong>{f(b.cep50)} m</strong>.</li>
        <li><strong>Círculo punteado (CEP95):</strong> el 95 % cae dentro, a menos de <strong>{f(b.cep95)} m</strong>.</li>
      </ul>
      <p className="muted">Con un solo receptor no hay forma de saber cuánto se equivocó cada lectura: solo se ve la nube.</p>
    </>
  )
  if (step === 'dos') return (
    <>
      <h3>2 · Se agrega un segundo receptor</h3>
      <p>El receptor <strong style={{ color: '#0f9d6b' }}>de referencia</strong> está en un punto cuya posición se conoce. Como sabe dónde está, <strong>puede calcular cuánto se equivoca el GPS en cada instante</strong>.</p>
      <p>Si el móvil está cerca{bl ? ` (a ${f(bl.dgps_len_mean, 0)} m)` : ''}, ve casi la misma atmósfera y los mismos satélites, así que <strong>comparte ese error</strong>. Se lo resta, y las lecturas se agrupan.</p>
      <ul>
        <li><strong>Círculo gris punteado:</strong> el CEP95 de antes, {f(b.cep95)} m.</li>
        <li><strong>Círculo azul:</strong> el CEP95 ahora, <strong>{f(a.cep95)} m</strong>.</li>
      </ul>
      {imp.cep95 >= 0
        ? <p>La nube se encogió un <strong>{f(imp.cep95, 0)} %</strong>.</p>
        : <WorseNote data={data} />}
    </>
  )
  return (
    <>
      <h3>3 · El resultado</h3>
      <p>Las mismas lecturas, con y sin corrección, sobre el mismo mapa y la misma escala.</p>
      <table className="mini">
        <thead><tr><th></th><th style={{ color: '#f59e0b' }}>1 receptor</th><th style={{ color: '#2563eb' }}>Diferencial</th><th>Mejora</th></tr></thead>
        <tbody>
          <tr><td>CEP50</td><td>{f(b.cep50)} m</td><td>{f(a.cep50)} m</td><td>{f(imp.cep50, 0)} %</td></tr>
          <tr><td>CEP95</td><td>{f(b.cep95)} m</td><td>{f(a.cep95)} m</td><td>{f(imp.cep95, 0)} %</td></tr>
          <tr><td>2DRMS</td><td>{f(b['2drms'])} m</td><td>{f(a['2drms'])} m</td><td>{f(imp['2drms'], 0)} %</td></tr>
        </tbody>
      </table>
      {imp.cep95 >= 0
        ? <p>Un círculo más chico significa que se puede <strong>confiar más en la posición</strong>: por ejemplo, ubicar el equipo dentro de {f(a.cep95, 0)} m en lugar de {f(b.cep95, 0)} m.</p>
        : <WorseNote data={data} />}
      <p className="muted">La corrección solo se aplica en las épocas en que los dos receptores usaron los mismos satélites ({f(data.epochs.same_sats_pct, 0)} % aquí).</p>
    </>
  )
}

export default function ComparisonView({ result }) {
  const [loaded, setLoaded] = useState(null) // {para: result, d: análisis cargado del selector}
  const data = loaded && loaded.para === result ? loaded.d : result
  const [sessions, setSessions] = useState([])
  const [sid, setSid] = useState('')
  const [step, setStep] = useState('uno')
  const [playing, setPlaying] = useState(false)
  const [err, setErr] = useState('')
  const timers = useRef([])

  useEffect(() => {
    api('/api/analysis/experiments').then((l) => setSessions(l.filter((s) => s.summary))).catch(() => {})
    return () => timers.current.forEach(clearTimeout)
  }, [])

  const load = async (id) => {
    setSid(id)
    setErr('')
    if (!id) return
    try {
      setLoaded({ para: result, d: await api(`/api/analysis/sessions/${encodeURIComponent(id)}/result`) })
      setStep('uno')
    } catch (e) {
      setErr(e instanceof TypeError ? 'No se pudo contactar al backend (¿uvicorn en :8000?)' : e.message)
    }
  }

  const stop = () => { timers.current.forEach(clearTimeout); timers.current = []; setPlaying(false) }
  const play = () => {
    stop()
    setPlaying(true)
    setStep('uno')
    timers.current = [
      setTimeout(() => setStep('dos'), 3500),
      setTimeout(() => { setStep('comparar'); setPlaying(false) }, 7500),
    ]
  }
  const pick = (k) => { stop(); setStep(k) }

  const cur = sessions.find((s) => s.id === (sid || data?.session?.id))

  if (!data) {
    return (
      <section className="card">
        <h2>Antes y después de la corrección diferencial</h2>
        <p className="muted">Calcule un diferencial en el módulo <strong>Diferencial</strong>, o cargue una sesión ya analizada:</p>
        <div className="fields">
          <label>Sesión analizada
            <select value={sid} onChange={(e) => load(e.target.value)}>
              <option value="">— elegir —</option>
              {sessions.map((s) => <option key={s.id} value={s.id}>{s.id} · {s.mode}</option>)}
            </select>
          </label>
        </div>
        {err && <p className="error">{err}</p>}
      </section>
    )
  }

  const eb = data.series.before
  const ea = data.series.after
  const rmax = Math.max(1e-9, ...eb.map(([e, n]) => Math.hypot(e, n)), ...ea.map(([e, n]) => Math.hypot(e, n)),
    data.before.cep95, data.after.cep95) * 1.12
  const axes = {
    xaxis: { title: { text: 'Este (m)' }, range: [-rmax, rmax], zeroline: true },
    yaxis: { title: { text: 'Norte (m)' }, range: [-rmax, rmax], scaleanchor: 'x', zeroline: true },
  }

  let traces
  let label
  if (step === 'uno') {
    label = 'Un solo receptor (sin corrección)'
    traces = [
      points(eb, B, '1 receptor'),
      circle(data.before.cep50, B, `CEP50 ${f(data.before.cep50)} m`, 'solid'),
      circle(data.before.cep95, B, `CEP95 ${f(data.before.cep95)} m`, 'dash'),
    ]
  } else if (step === 'dos') {
    label = 'Dos receptores: corrección diferencial'
    traces = [
      circle(data.before.cep95, GREY, `CEP95 antes ${f(data.before.cep95)} m`, 'dot', 1.4),
      circle(data.before.cep50, GREY, `CEP50 antes ${f(data.before.cep50)} m`, 'dot', 1.4),
      points(ea, A, 'Diferencial'),
      circle(data.after.cep50, A, `CEP50 ${f(data.after.cep50)} m`, 'solid'),
      circle(data.after.cep95, A, `CEP95 ${f(data.after.cep95)} m`, 'dash'),
    ]
  } else {
    label = 'Superpuestos'
    traces = [
      points(eb, B, '1 receptor', 0.45),
      points(ea, A, 'Diferencial', 0.6),
      circle(data.before.cep95, B, `CEP95 1 receptor ${f(data.before.cep95)} m`, 'dash'),
      circle(data.after.cep95, A, `CEP95 diferencial ${f(data.after.cep95)} m`, 'dash'),
      circle(data.before.cep50, B, `CEP50 1 receptor ${f(data.before.cep50)} m`, 'solid'),
      circle(data.after.cep50, A, `CEP50 diferencial ${f(data.after.cep50)} m`, 'solid'),
    ]
  }

  const m = step === 'uno' ? data.before : data.after
  const color = step === 'uno' ? B : A
  const imp = data.improvement

  const bars = [['CEP50', 'cep50'], ['CEP95', 'cep95'], ['2DRMS', '2drms'], ['RMSE', 'rmse_h']]

  return (
    <>
      {cur?.maqueta && (
        <p className="warn">
          <strong>Maqueta.</strong> El receptor móvil de esta sesión es <strong>sintético</strong> (la referencia desplazada más ruido
          independiente); la mejora que se ve aquí no es una medición. Sirve solo para probar la vista.
        </p>
      )}
      {!data.accuracy && (
        <p className="warn">
          Sin verdad del móvil: las cifras miden <strong>precisión</strong> (dispersión respecto a la propia media), no exactitud.
        </p>
      )}

      <section className="card">
        <div className="ctrl-head">
          <div className="seg">
            {STEPS.map(([k, l]) => (
              <button key={k} className={step === k ? 'on' : ''} onClick={() => pick(k)}>{l}</button>
            ))}
          </div>
          <div className="ctrl-actions">
            {sessions.length > 0 && (
              <select value={sid || data.session?.id || ''} onChange={(e) => load(e.target.value)} aria-label="Sesión">
                {!sid && !data.session?.id && <option value="">— sesión —</option>}
                {sessions.map((s) => <option key={s.id} value={s.id}>{s.id}</option>)}
              </select>
            )}
            <button className={`btn-primary${playing ? ' stop' : ''}`} onClick={playing ? stop : play}>
              {playing ? 'Detener' : '▶ Reproducir'}
            </button>
          </div>
        </div>
        {err && <p className="error">{err}</p>}
      </section>

      <div className="kpis">
        {step === 'comparar' ? (
          <>
            <div className="kpi">
              <span>CEP50</span>
              <strong><span style={{ color: B }}>{f(data.before.cep50)}</span> → <span style={{ color: A }}>{f(data.after.cep50)}</span> m</strong>
              <small>mejora {f(imp.cep50, 0)} %</small>
            </div>
            <div className="kpi">
              <span>CEP95</span>
              <strong><span style={{ color: B }}>{f(data.before.cep95)}</span> → <span style={{ color: A }}>{f(data.after.cep95)}</span> m</strong>
              <small>mejora {f(imp.cep95, 0)} %</small>
            </div>
            <div className="kpi">
              <span>2DRMS</span>
              <strong><span style={{ color: B }}>{f(data.before['2drms'])}</span> → <span style={{ color: A }}>{f(data.after['2drms'])}</span> m</strong>
              <small>mejora {f(imp['2drms'], 0)} %</small>
            </div>
            <div className="kpi">
              <span>Épocas comparadas</span>
              <strong>{data.epochs.same_sats}</strong>
              <small>{f(data.epochs.same_sats_pct, 0)} % con los mismos satélites</small>
            </div>
          </>
        ) : (
          <>
            <div className="kpi">
              <span>CEP50 · {step === 'uno' ? '1 receptor' : 'diferencial'}</span>
              <strong style={{ color }}>{f(m.cep50)} m</strong>
              <small>{step === 'dos' ? `antes ${f(data.before.cep50)} m · mejora ${f(imp.cep50, 0)} %` : 'la mitad de las épocas cae dentro'}</small>
            </div>
            <div className="kpi">
              <span>CEP95 · {step === 'uno' ? '1 receptor' : 'diferencial'}</span>
              <strong style={{ color }}>{f(m.cep95)} m</strong>
              <small>{step === 'dos' ? `antes ${f(data.before.cep95)} m · mejora ${f(imp.cep95, 0)} %` : '95 % de las épocas cae dentro'}</small>
            </div>
            <div className="kpi">
              <span>2DRMS</span>
              <strong style={{ color }}>{f(m['2drms'])} m</strong>
              <small>{step === 'dos' ? `antes ${f(data.before['2drms'])} m` : 'error horizontal ≈ 95 %'}</small>
            </div>
            <div className="kpi">
              <span>Épocas</span>
              <strong>{m.n}</strong>
              <small>1 muestra por época</small>
            </div>
          </>
        )}
      </div>

      <div className="grid2">
        <section className="card" style={{ gridColumn: 'span 2' }}>
          <h2>Sobre el mapa · {label}</h2>
          <MapPanel data={data} step={step} />
          <p className="muted note">
            Mapa © colaboradores de OpenStreetMap. Los círculos están en metros reales; la escala no cambia entre pasos.
          </p>
        </section>
        <section className="card lesson">
          <Lesson step={step} data={data} />
        </section>
      </div>

      <div className="grid2">
        <section className="card">
          <h2>{label}</h2>
          <Plot data={traces} layout={axes} height={420} />
          <p className="muted note">
            La escala es la misma en los tres pasos: lo que cambia es el tamaño de la nube.
            {step === 'dos' && ' Los círculos grises punteados son los de un solo receptor.'}
          </p>
        </section>
        <section className="card">
          <h2>Métricas: 1 receptor vs. diferencial (m)</h2>
          <Plot
            data={[
              { type: 'bar', x: bars.map(([l]) => l), y: bars.map(([, k]) => data.before[k]), name: '1 receptor', marker: { color: B },
                opacity: step === 'dos' ? 0.35 : 1 },
              { type: 'bar', x: bars.map(([l]) => l), y: bars.map(([, k]) => (step === 'uno' ? null : data.after[k])), name: 'Diferencial', marker: { color: A } },
            ]}
            layout={{ barmode: 'group', yaxis: { title: { text: 'm' }, rangemode: 'tozero' } }}
            height={420}
          />
          <p className="muted note">
            {step === 'uno' ? 'Paso 1: solo la medición sin corrección. Pase al paso 2 para ver el diferencial.'
              : `El diferencial reduce el CEP95 un ${f(imp.cep95, 0)} %.`}
          </p>
        </section>
      </div>

      <FusionPanel sessionId={data.session?.id} />
    </>
  )
}
