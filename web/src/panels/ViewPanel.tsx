import { Map as MapIcon, Network, RefreshCw } from 'lucide-react'
import { COLOR_MODES, EDGE_TYPES, edgeColor, type ColorMode, type Theme } from '../colors'
import type { LayoutMode, SizeMode } from '../GraphView'
import { int } from '../format'
import { Section, Segmented } from '../ui'

export default function ViewPanel(p: {
  theme: Theme
  colorMode: ColorMode; setColorMode: (m: ColorMode) => void
  sizeMode: SizeMode; setSizeMode: (m: SizeMode) => void
  edgeTypes: Set<string>; setEdgeTypes: (s: Set<string>) => void
  edgeCounts: Map<string, number>
  layoutMode: LayoutMode; setLayoutMode: (m: LayoutMode) => void
  relayout: () => void; layoutRunning: boolean
  showMap: boolean; setShowMap: (v: boolean) => void
}) {
  const toggle = (k: string) => {
    const s = new Set(p.edgeTypes)
    if (s.has(k)) s.delete(k); else s.add(k)
    p.setEdgeTypes(s)
  }
  return (
    <div className="detail">
      <Section title="Colorear personas por">
        <div className="options">
          {COLOR_MODES.map(m => (
            <button key={m.key} className={`option ${m.key === p.colorMode ? 'on' : ''}`} onClick={() => p.setColorMode(m.key)}>
              <span className="radio" />
              <span><b>{m.label}</b>{m.hint && <span className="muted"> · {m.hint}</span>}</span>
            </button>
          ))}
        </div>
      </Section>
      <Section title="Tamaño de las personas">
        <Segmented value={p.sizeMode} onChange={p.setSizeMode} options={[
          { key: 'uniforme', label: 'Uniforme' }, { key: 'saldo', label: 'Riqueza' }, { key: 'conexiones', label: 'Conexiones' }]} />
        <p className="hint">Las empresas y los empleadores públicos se dibujan como anillos, con tamaño según su plantilla.</p>
      </Section>
      <Section title="Relaciones visibles">
        <div className="options">
          {EDGE_TYPES.map(e => (
            <label key={e.key} className="check">
              <input type="checkbox" checked={p.edgeTypes.has(e.key)} onChange={() => toggle(e.key)} />
              <i className="swatch-line" style={{ background: edgeColor(e.key, p.theme) }} />
              <span className="grow">{e.label}</span>
              <span className="muted mono">{int(p.edgeCounts.get(e.key) ?? 0)}</span>
            </label>
          ))}
        </div>
        <p className="hint">Al seleccionar un nodo, sus relaciones se colorean por tipo.</p>
      </Section>
      <Section title="Disposición">
        <Segmented value={p.layoutMode} onChange={p.setLayoutMode} options={[
          { key: 'red', label: 'Red social' }, { key: 'mapa', label: 'Mapa de España' }]} />
        <p className="hint">
          {p.layoutMode === 'red'
            ? <><Network size={12} /> Fuerzas (ForceAtlas2): quienes están conectados quedan cerca. Parte de la posición geográfica.</>
            : <><MapIcon size={12} /> Cada persona dentro de su comunidad autónoma, sin fuerzas.</>}
        </p>
        {p.layoutMode === 'mapa' && (
          <label className="check">
            <input type="checkbox" checked={p.showMap} onChange={e => p.setShowMap(e.target.checked)} />
            <span className="grow">Mostrar contornos y nombres de las comunidades</span>
          </label>
        )}
        {p.layoutMode === 'red' && (
          <button className="btn" onClick={p.relayout} disabled={p.layoutRunning}>
            <RefreshCw size={14} className={p.layoutRunning ? 'spin' : ''} /> {p.layoutRunning ? 'Organizando…' : 'Reorganizar'}
          </button>
        )}
      </Section>
    </div>
  )
}
