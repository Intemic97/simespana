import { useState } from 'react'
import { ideologyColor, type Theme } from './colors'
import { cisScale, cultLabel, econLabel, ideologyLabel } from './format'

/**
 * Plano ideológico: x = eje económico (redistribución ← → mercado), y = eje cultural
 * (progresista abajo, conservador arriba). Puntos de población, una trayectoria opcional y
 * un punto destacado.
 */
export default function IdeologyPlane({ points = [], trail, current, theme, size = 260, onHover }: {
  points?: { id: string; econ: number; cult: number }[]
  trail?: [number, number][]
  current?: [number, number]
  theme: Theme
  size?: number
  onHover?: (id: string | null) => void
}) {
  const [tip, setTip] = useState<{ x: number; y: number; e: number; c: number } | null>(null)
  const pad = 22, W = size, H = size
  const X = (v: number) => pad + ((v + 1) / 2) * (W - 2 * pad)
  const Y = (v: number) => H - pad - ((v + 1) / 2) * (H - 2 * pad)
  const col = (e: number, c: number) => ideologyColor((cisScale(e, c) - 5.5) / 4.5, theme)
  return (
    <div className="plane" style={{ width: '100%', maxWidth: W }}>
      <svg viewBox={`0 0 ${W} ${H}`} onMouseLeave={() => { setTip(null); onHover?.(null) }}>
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
      </svg>
      {tip && (
        <div className="spark-tip" style={{ left: `${(tip.x / W) * 100}%`, top: `${(tip.y / H) * 100}%`, bottom: 'auto', transform: 'translate(-50%, -130%)' }}>
          <b>{ideologyLabel(cisScale(tip.e, tip.c))}</b> <span className="muted">· {econLabel(tip.e)}, {cultLabel(tip.c)}</span>
        </div>
      )}
    </div>
  )
}
