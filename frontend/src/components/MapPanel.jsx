import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const B = '#f59e0b' // 1 receptor
const A = '#2563eb' // diferencial
const GREY = '#6b7385'

// Metros (Este, Norte) respecto a un origen -> [lat, lon]. Válido para distancias de decenas de metros.
const makeLL = (lat0, lon0) => (e, n) => [
  lat0 + n / 111132.92,
  lon0 + e / (111319.49 * Math.cos((lat0 * Math.PI) / 180)),
]

const pin = (color, text) => L.divIcon({
  className: '',
  iconSize: [0, 0],
  html: `<div style="transform:translate(-50%,-100%);display:flex;flex-direction:column;align-items:center;pointer-events:none">
    <span style="background:${color};color:#fff;font:600 11px Inter,system-ui,sans-serif;padding:3px 8px;border-radius:999px;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,.35)">${text}</span>
    <span style="width:2px;height:8px;background:${color}"></span>
    <span style="width:10px;height:10px;border-radius:50%;background:${color};border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.5)"></span>
  </div>`,
})

/** Mapa OpenStreetMap con la nube de posiciones del móvil: 1 receptor vs. diferencial. */
export default function MapPanel({ data, step, height = 460 }) {
  const el = useRef(null)
  const map = useRef(null)
  const layer = useRef(null)
  const fitted = useRef(null)

  useEffect(() => {
    fitted.current = null // un mapa nuevo (p. ej. el 2.º montaje de StrictMode) necesita encuadrarse de nuevo
    map.current = L.map(el.current, { maxZoom: 19, zoomSnap: 0.25, scrollWheelZoom: false })
    map.current.setView([0, 0], 2) // vista inicial para que Leaflet nunca quede «sin centro»
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>',
    }).addTo(map.current)
    layer.current = L.layerGroup().addTo(map.current)
    const ro = new ResizeObserver(() => map.current?.invalidateSize())
    ro.observe(el.current)
    return () => { ro.disconnect(); map.current.remove(); map.current = null }
  }, [])

  useEffect(() => {
    if (!map.current || !data) return
    const [lat0, lon0] = data.ref_known
    const LL = makeLL(lat0, lon0)
    const [ce, cn] = data.center_enu ?? [0, 0]
    const center = LL(ce, cn)
    const g = layer.current
    g.clearLayers()

    const cloud = (series, color, op) => series.forEach(([e, n]) =>
      L.circleMarker(LL(ce + e, cn + n), { radius: 3.5, color, weight: 0, fillColor: color, fillOpacity: op }).addTo(g))
    const ring = (r, color, dash, w = 2) =>
      L.circle(center, { radius: r, color, weight: w, dashArray: dash, fill: false, interactive: false }).addTo(g)

    if (step === 'uno') {
      cloud(data.series.before, B, 0.7)
      ring(data.before.cep50, B, null)
      ring(data.before.cep95, B, '6 5')
    } else if (step === 'dos') {
      ring(data.before.cep95, GREY, '2 6', 1.5)
      cloud(data.series.after, A, 0.75)
      ring(data.after.cep50, A, null)
      ring(data.after.cep95, A, '6 5')
    } else {
      cloud(data.series.before, B, 0.45)
      cloud(data.series.after, A, 0.7)
      ring(data.before.cep95, B, '6 5')
      ring(data.after.cep95, A, '6 5')
    }

    // referencia (posición conocida) y centro de la nube del móvil
    const refLL = [lat0, lon0]
    const d = map.current.distance(refLL, center)
    if (d > 0.5) {
      L.polyline([refLL, center], { color: GREY, weight: 2, dashArray: '4 6', interactive: false }).addTo(g)
    }
    L.marker(refLL, { icon: pin('#0f9d6b', 'Referencia (posición conocida)'), interactive: false }).addTo(g)
    if (d > 8) {
      L.marker(center, { icon: pin(GREY, data.accuracy ? 'Posición verdadera del móvil' : 'Centro de las lecturas del móvil'), interactive: false }).addTo(g)
    }

    // el encuadre se calcula una sola vez por resultado: así la escala no cambia entre pasos
    const key = `${data.session?.id}|${lat0}|${lon0}|${data.before.cep95}|${data.after.cep95}`
    if (fitted.current !== key) {
      fitted.current = key
      const r = Math.max(data.before.cep95, data.after.cep95, 5) * 1.25
      const b = L.latLngBounds([LL(ce - r, cn - r), LL(ce + r, cn + r)])
      b.extend(refLL)
      map.current.fitBounds(b, { padding: [24, 24], maxZoom: 19, animate: false })
    }
  }, [data, step])

  return <div ref={el} style={{ height, width: '100%', borderRadius: 12, overflow: 'hidden', border: '1px solid var(--line)' }} />
}
