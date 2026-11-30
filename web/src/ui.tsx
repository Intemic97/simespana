import { useRef, useState, type ReactNode } from 'react'

/** Minigráfico de línea con cruceta y tooltip al pasar el ratón. */
export function Sparkline({ values, fmt, height = 56, color = 'var(--series-1)', label, zero = false, xs, marker }: {
  values: number[]; fmt: (v: number) => string; height?: number; color?: string; label?: string; zero?: boolean
  /** mes de cada punto (por defecto, su índice) */
  xs?: number[]
  /** índice del punto a marcar (el mes seleccionado en la barra de tiempo) */
  marker?: number
}) {
  const ref = useRef<SVGSVGElement>(null)
  const [hover, setHover] = useState<number | null>(null)
  if (values.length === 0) return null
  const W = 300, H = height, pad = 3
  let lo = Math.min(...values), hi = Math.max(...values)
  if (zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0) }
  if (hi === lo) { hi += 1; lo -= 1 }
  const x = (i: number) => (values.length === 1 ? W / 2 : (i / (values.length - 1)) * W)
  const y = (v: number) => pad + (1 - (v - lo) / (hi - lo)) * (H - 2 * pad)
  const d = values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('')
  const area = `${d}L${W},${H}L0,${H}Z`
  const onMove = (e: React.MouseEvent) => {
    const r = ref.current!.getBoundingClientRect()
    const i = Math.round(((e.clientX - r.left) / r.width) * (values.length - 1))
    setHover(Math.max(0, Math.min(values.length - 1, i)))
  }
  return (
    <div className="spark">
      {label && <div className="spark-label">{label}</div>}
      <div className="spark-plot" onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        <svg ref={ref} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" height={H}>
          <path d={area} fill={color} opacity={0.08} />
          {zero && lo < 0 && <line x1={0} x2={W} y1={y(0)} y2={y(0)} className="spark-zero" vectorEffect="non-scaling-stroke" />}
          <path d={d} fill="none" stroke={color} strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
          {marker !== undefined && marker >= 0 && marker < values.length - 1 && (
            <rect x={x(marker)} y={0} width={W - x(marker)} height={H} className="spark-future" />
          )}
          {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={0} y2={H} className="spark-cross" vectorEffect="non-scaling-stroke" />}
        </svg>
        {marker !== undefined && marker >= 0 && hover === null && (
          <span className="spark-dot" style={{ left: `${(x(marker) / W) * 100}%`, top: y(values[marker]), background: color }} />
        )}
        {hover !== null && (
          <>
            <span className="spark-dot" style={{ left: `${(x(hover) / W) * 100}%`, top: y(hover), background: color }} />
            <div className="spark-tip" style={{ left: `${(x(hover) / W) * 100}%` }}>
              <span className="muted">mes {xs?.[hover] ?? hover}</span> <b>{fmt(values[hover])}</b>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

/** Banda de colores por mes (p. ej. situación laboral) con tooltip. */
export function StatusStrip({ items, colorOf, labelOf, xs, marker }: {
  items: string[]; colorOf: (k: string) => string; labelOf: (k: string) => string; xs?: number[]; marker?: number
}) {
  const [hover, setHover] = useState<number | null>(null)
  return (
    <div className="strip" onMouseLeave={() => setHover(null)}>
      {items.map((k, i) => (
        <span key={i} style={{ background: colorOf(k), opacity: marker !== undefined && i > marker ? 0.3 : 1 }} onMouseEnter={() => setHover(i)} />
      ))}
      {hover !== null && (
        <div className="spark-tip" style={{ left: `${((hover + 0.5) / items.length) * 100}%` }}>
          <span className="muted">mes {xs?.[hover] ?? hover}</span> <b>{labelOf(items[hover])}</b>
        </div>
      )}
    </div>
  )
}

export function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="section">
      <header><h3>{title}</h3>{aside}</header>
      {children}
    </section>
  )
}

export function Stat({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
    </div>
  )
}

export function Segmented<T extends string>({ value, options, onChange }: {
  value: T; options: { key: T; label: string }[]; onChange: (v: T) => void
}) {
  return (
    <div className="segmented">
      {options.map(o => (
        <button key={o.key} className={o.key === value ? 'on' : ''} onClick={() => onChange(o.key)}>{o.label}</button>
      ))}
    </div>
  )
}

export function initials(name: string) {
  const p = name.split(' ')
  return ((p[0]?.[0] ?? '') + (p[1]?.[0] ?? '')).toUpperCase()
}

export function Loading() {
  return <div className="loading"><span /><span /><span /></div>
}
