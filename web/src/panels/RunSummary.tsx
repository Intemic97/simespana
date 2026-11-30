import type { GraphData, Metrics, RunInfo } from '../api'
import { EDGE_TYPES } from '../colors'
import { Fragment } from 'react'
import { eur, int, pct } from '../format'
import { Section, Sparkline } from '../ui'

const KPIS: { key: string; label: string; fmt: (v: number) => string; better?: 'up' | 'down' }[] = [
  { key: 'tasa_paro', label: 'Paro', fmt: v => pct(v) },
  { key: 'pib_real_anualizado_mm', label: 'PIB real (mm €)', fmt: v => int(v) },
  { key: 'deficit_pct_pib', label: 'Déficit (% PIB)', fmt: v => pct(v) },
  { key: 'deuda_pct_pib', label: 'Deuda (% PIB)', fmt: v => pct(v, 0) },
  { key: 'gini_riqueza', label: 'Gini de riqueza', fmt: v => v.toFixed(3).replace('.', ',') },
  { key: 'riesgo_pobreza', label: 'Riesgo de pobreza', fmt: v => pct(v) },
  { key: 'saldo_mediano', label: 'Saldo mediano', fmt: v => eur(v) },
  { key: 'empresas_activas', label: 'Empresas activas', fmt: v => int(v) },
]

export default function RunSummary({ run, metrics, data, mes }: { run: RunInfo | undefined; metrics: Metrics[]; data: GraphData | null; mes?: number }) {
  const at = mes === undefined ? metrics.length - 1 : Math.min(mes, metrics.length - 1)
  const counts = new Map<string, number>()
  for (const e of data?.edges ?? []) counts.set(e.tipo, (counts.get(e.tipo) ?? 0) + 1)
  const n = (t: string) => data?.nodes.filter(x => x.tipo === t).length ?? 0
  return (
    <div className="detail">
      <div className="hero plain">
        <div>
          <div className="eyebrow">Escenario</div>
          <h2>{run?.escenario ?? '—'}</h2>
          <p className="muted">{run?.descripcion}</p>
          {run && <div className="hero-meta"><span>{int(run.personas)} agentes</span><span className="dot" /><span>{run.meses} meses</span><span className="dot" /><span>semilla {run.semilla}</span></div>}
        </div>
      </div>
      <p className="hint">Haz clic en un nodo para ver su ficha. Pasa el ratón por la leyenda para resaltar un grupo.</p>
      <Section title="Indicadores de la legislatura" aside={<span className="muted tiny">valor en el mes {at}</span>}>
        <div className="kpis">
          {KPIS.map(k => {
            const vals = metrics.map(m => Number(m[k.key] ?? 0))
            const last = vals[at]
            return (
              <div className="kpi" key={k.key}>
                <div className="stat-label">{k.label}</div>
                <div className="stat-value">{last === undefined ? '—' : k.fmt(last)}</div>
                <Sparkline values={vals} fmt={k.fmt} height={30} marker={at} />
              </div>
            )
          })}
        </div>
      </Section>
      {data && (
        <Section title={`En el grafo · mes ${data.mes}`}>
          <dl className="kv">
            <dt>Personas</dt><dd>{int(n('persona'))}</dd>
            <dt>Empresas</dt><dd>{int(n('empresa'))}</dd>
            <dt>Empleadores públicos</dt><dd>{int(n('ministerio'))}</dd>
            {EDGE_TYPES.map(t => <Fragment key={t.key}><dt>{t.label}</dt><dd>{int(counts.get(t.key) ?? 0)} relaciones</dd></Fragment>)}
          </dl>
        </Section>
      )}
    </div>
  )
}
