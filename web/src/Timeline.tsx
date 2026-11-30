import { Pause, Play } from 'lucide-react'

/** Barra de tiempo: un punto por mes de la legislatura, con reproducción. */
export default function Timeline({ mes, meses, loading, playing, onChange, onPlay }: {
  mes: number; meses: number; loading: boolean; playing: boolean
  onChange: (m: number) => void; onPlay: () => void
}) {
  const years = Array.from({ length: Math.ceil(meses / 12) }, (_, i) => i)
  return (
    <div className="timeline-bar card">
      <button className="play" onClick={onPlay} title={playing ? 'Pausa' : 'Reproducir la legislatura'}>
        {playing ? <Pause size={15} /> : <Play size={15} />}
      </button>
      <div className="track">
        <input type="range" min={0} max={meses - 1} value={mes} onChange={e => onChange(Number(e.target.value))}
          style={{ ['--p' as string]: `${(mes / Math.max(1, meses - 1)) * 100}%` }} aria-label="Mes" />
        <div className="years">
          {years.map(y => (
            <span key={y} style={{ left: `${((y * 12) / Math.max(1, meses - 1)) * 100}%` }}>año {y + 1}</span>
          ))}
        </div>
      </div>
      <div className={`month ${loading ? 'loading-month' : ''}`}>
        <span className="muted">mes</span> <b>{mes}</b><span className="muted"> / {meses - 1}</span>
      </div>
    </div>
  )
}
