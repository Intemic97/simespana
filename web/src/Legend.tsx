import { ChevronDown } from 'lucide-react'
import { useState } from 'react'
import type { GNode } from './api'
import type { Legend as L } from './colors'

export default function Legend({ legend, counts, onSpot }: {
  legend: L; counts: Map<string, number>; onSpot: (pred: ((n: GNode) => boolean) | null) => void
}) {
  const [open, setOpen] = useState(true)
  return (
    <div className={`legend card ${open ? '' : 'closed'}`}>
      <button className="legend-title" onClick={() => setOpen(o => !o)} title={open ? 'Plegar leyenda' : 'Desplegar leyenda'}>
        <span className="grow">{legend.title}</span><ChevronDown size={14} />
      </button>
      {!open ? null : legend.kind === 'categorical' ? (
        <ul>
          {legend.categories.map(c => {
            const known = new Set(legend.categories.map(x => x.key))
            const pred = (n: GNode) => {
              if (legend.attr === 'tipo') return n.tipo === c.key
              if (n.tipo !== 'persona') return false
              const v = String(n[legend.attr as keyof GNode])
              return c.key === '__otras' ? !known.has(v) : v === c.key
            }
            return (
              <li key={c.key} onMouseEnter={() => onSpot(pred)} onMouseLeave={() => onSpot(null)}>
                <i style={{ background: c.color }} />
                <span className="grow">{c.label}</span>
                <span className="muted mono">{counts.get(c.key) ?? 0}</span>
              </li>
            )
          })}
        </ul>
      ) : (
        <div className="gradient">
          <div className="bar" style={{ background: `linear-gradient(90deg, ${legend.stops.join(',')})` }} />
          <div className="ticks">{legend.ticks.map(t => <span key={t.t} style={{ left: `${t.t * 100}%` }}>{t.label}</span>)}</div>
        </div>
      )}
      {open && <div className="legend-shapes">
        <span><i className="shape dot" />Persona</span>
        <span><i className="shape ring" />Empresa / sector público</span>
      </div>}
    </div>
  )
}
