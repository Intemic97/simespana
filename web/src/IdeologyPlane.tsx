import { useState } from 'react'
import { ideologyColor, type Theme } from './colors'
import { cisScale, cultLabel, econLabel, ideologyLabel } from './format'

/**
 * Plano ideológico: x = eje económico (redistribución ← → mercado), y = eje cultural
 * (progresista abajo, conservador arriba). Puntos de población, una trayectoria opcional,
 * un punto destacado y, con `onPick`, un selector de posición (clic en el plano).
 */
export default function IdeologyPlane({ points = [], trail, current, target, onPick, theme, size = 260, onHover }: {
  points?: { id: string; econ: number; cult: number }[]
  trail?: [number, number][]
  current?: [number, number]
  /** posición elegida (se dibuja como diana) */
  target?: [number, number]
  /** clic en el plano → posición (econ, cult) redondeada a 2 decimales */
  onPick?: (econ: number, cult: number) => void
  theme: Theme
  size?: number
  onHover?: (id: string | null) => void
}) {
  const [tip, setTip] = useState<{ x: number; y: number; e: number; c: number } | null>(null)
  const pad = 22, W = size, H = size
  const X = (v: number) => pad + ((v + 1) / 2) * (W - 2 * pad)
  const Y = (v: number) => H - pad - ((v + 1) / 2) * (H - 2 * pad)
  const col = (e: number, c: number) => ideologyColor((cisScale(e, c) - 5.5) / 4.5, theme)
  const toPlane = (ev: React.MouseEvent<SVGSVGElement>) => {
    const r = ev.currentTarget.getBoundingClientRect()
    const x = ((ev.clientX - r.left) / r.width) * W, y = ((ev.clientY - r.top) / r.height) * H
    const clamp = (v: number) => Math.round(Math.max(-1, Math.min(1, v)) * 100) / 100
    return { x, y, e: clamp(((x - pad) / (W - 2 * pad)) * 2 - 1), c: clamp(((H - pad - y) / (H - 2 * pad)) * 2 - 1) }
  }
  return (
    <div className={`plane ${onPick ? 'pickable' : ''}`} style={{ width: '100%', maxWidth: W }}>
      <svg viewBox={`0 0 ${W} ${H}`} onMouseLeave={() => { setTip(null); onHover?.(null) }}
        onMouseMove={onPick ? ev => setTip(toPlane(ev)) : undefined}
        onClick={onPick ? ev => { const p = toPlane(ev); onPick(p.e, p.c) } : undefined}>
        <rect x={pad} y={pad} width={W - 2 * pad} height={H - 2 * pad} className="plane-bg" />
        <line x1={X(0)} x2={X(0)} y1={pad} y2={H - pad} className="plane-axis" />
        <line x1={pad} x2={W - pad} y1={Y(0)} y2={Y(0)} className="plane-axis" />
        <text x={pad + 4} y={pad + 12} className="plane-q">Conservador</text>
        <text x={pad + 4} y={H - pad - 5} className="plane-q">Progresista</text>
        <text x={pad} y={H - 6} className="plane-ax">← Redistribución</text>
        <text x={W - pad} y={H - 6} className="plane-ax" textAnchor="end">Mercado →</text>
        {points.map(p => (
          <circle key={p.id} cx={X(p.econ)} cy={Y(p.cult)} r={points.length > 500 ? 1.8 : 2.6} fill={col(p.econ, p.cult)}
            opacity={current ? 0.35 : 0.75}
            onMouseEnter={() => { setTip({ x: X(p.econ), y: Y(p.cult), e: p.econ, c: p.cult }); onHover?.(p.id) }} />
        ))}
        {trail && trail.length > 1 && (
          <polyline points={trail.map(([e, c]) => `${X(e)},${Y(c)}`).join(' ')} className="plane-trail" />
        )}
        {trail && trail.length > 0 && <circle cx={X(trail[0][0])} cy={Y(trail[0][1])} r={3} className="plane-start" />}
        {current && <circle cx={X(current[0])} cy={Y(current[1])} r={6} fill={col(current[0], current[1])} className="plane-current" />}
        {target && <g className="plane-target">
          <circle cx={X(target[0])} cy={Y(target[1])} r={11} className="ring" />
          <circle cx={X(target[0])} cy={Y(target[1])} r={6} fill={col(target[0], target[1])} className="plane-current" />
        </g>}
      </svg>
      {tip && (
        <div className="spark-tip" style={{ left: `${(tip.x / W) * 100}%`, top: `${(tip.y / H) * 100}%`, bottom: 'auto', transform: 'translate(-50%, -130%)', pointerEvents: 'none' }}>
          <b>{ideologyLabel(cisScale(tip.e, tip.c))}</b> <span className="muted">· {econLabel(tip.e)}, {cultLabel(tip.c)}</span>
        </div>
      )}
    </div>
  )
}
