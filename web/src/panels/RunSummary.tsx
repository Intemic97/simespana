import { useEffect, useState } from 'react'
import { api, type Escala } from '../api'
import type { Fiscal, GNode, GraphData, Metrics, RunInfo } from '../api'
import IdeologyPlane from '../IdeologyPlane'
import type { Theme } from '../colors'
import { dec, eur, int, mm, pct } from '../format'
import { BarList, Section, Sparkline } from '../ui'

const KPIS: { key: string; label: string; fmt: (v: number) => string }[] = [
  { key: 'tasa_paro', label: 'Paro', fmt: v => pct(v) },
  { key: 'pib_real_anualizado_mm', label: 'PIB real (mm €)', fmt: v => int(v) },
  { key: 'gini_riqueza', label: 'Gini de riqueza', fmt: v => v.toFixed(3).replace('.', ',') },
  { key: 'riesgo_pobreza', label: 'Riesgo de pobreza', fmt: v => pct(v) },
  { key: 'saldo_mediano', label: 'Saldo mediano', fmt: v => eur(v) },
  { key: 'empresas_activas', label: 'Empresas activas', fmt: v => int(v) },
]

// cuentas del Estado (todas en miles de millones de € anualizados)
const STATE: { key: string; label: string; get: (m: Metrics) => number; fmt: (v: number) => string }[] = [
  { key: 'deuda', label: 'Deuda pública', get: m => m.deuda_pct_pib * m.pib_anualizado_mm, fmt: mm },
  { key: 'deuda_pct', label: 'Deuda (% PIB)', get: m => m.deuda_pct_pib, fmt: v => pct(v, 0) },
  { key: 'ingresos', label: 'Recaudación / año', get: m => m.ingresos_publicos_mm, fmt: mm },
  { key: 'gasto', label: 'Gasto / año', get: m => m.gasto_publico_mm, fmt: mm },
  { key: 'saldo', label: 'Saldo público / año', get: m => m.ingresos_publicos_mm - m.gasto_publico_mm, fmt: v => (v >= 0 ? '+' : '−') + mm(Math.abs(v)) },
  { key: 'deficit', label: 'Déficit (% PIB)', get: m => m.deficit_pct_pib, fmt: v => pct(v) },
]

const INGRESOS: Record<string, string> = {
  cotizaciones: 'Cotizaciones sociales', irpf: 'IRPF', iva: 'IVA', sociedades: 'Impuesto de Sociedades',
  ahorro: 'Impuesto sobre dividendos',
}
const PARTIDAS: Record<string, string> = {
  pensiones: 'Pensiones', sanidad: 'Sanidad', educacion: 'Educación', desempleo: 'Desempleo',
  imv: 'Ingreso mínimo vital', interior: 'Interior y seguridad', defensa: 'Defensa',
  infraestructuras: 'Infraestructuras', otros: 'Otras administraciones',
}

function partidas(m: Metrics) {
  const g = new Map<string, { personal: number; compras: number; total: number }>()
  for (const [k, v] of Object.entries(m.gastos_por_tipo ?? {})) {
    const [kind, name] = k.includes(':') ? k.split(':') : ['transferencia', k]
    const e = g.get(name) ?? { personal: 0, compras: 0, total: 0 }
    if (kind === 'personal') e.personal += v
    if (kind === 'compras') e.compras += v
    e.total += v
    g.set(name, e)
  }
  return [...g.entries()].sort((a, b) => b[1].total - a[1].total)
}

const OPINION: { key: string; label: string; fmt: (v: number) => string }[] = [
  { key: 'ideologia_cis_media', label: 'Autoubicación media (1–10)', fmt: v => dec(v) },
  { key: 'ideologia_dispersion', label: 'Polarización (dispersión)', fmt: v => v.toFixed(2).replace('.', ',') },
  { key: 'ideologia_izquierda', label: 'A la izquierda (< 4,5)', fmt: v => pct(v, 0) },
  { key: 'ideologia_derecha', label: 'A la derecha (> 6,5)', fmt: v => pct(v, 0) },
  { key: 'satisfaccion_gobierno', label: 'Satisfacción con el gobierno', fmt: v => pct(v, 0) },
  { key: 'confianza_institucional', label: 'Confianza institucional', fmt: v => pct(v, 0) },
]

export default function RunSummary({ run, metrics, data, mes, fiscal, onSpot, theme }: {
  run: RunInfo | undefined; metrics: Metrics[]; data: GraphData | null; mes?: number
  fiscal: Fiscal | null; onSpot: (pred: ((n: GNode) => boolean) | null) => void; theme: Theme
}) {
  const at = mes === undefined ? metrics.length - 1 : Math.min(mes, metrics.length - 1)
  const m = metrics[at]
  const maxPct = Math.max(...(fiscal?.tramos.map(t => t.pct_recaudacion) ?? [1]), 1e-9)
  const toMM = (v: number) => (fiscal ? (v * 12 * fiscal.escala) / 1e9 : 0)
  const spotTramo = (key: string | null) => {
    const t = fiscal?.tramos.find(x => x.tramo === key)
    onSpot(t ? (nd: GNode) => nd.tipo === 'persona' && (nd.renta ?? 0) >= t.desde && (t.hasta === null || (nd.renta ?? 0) < t.hasta) : null)
  }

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
      <p className="hint">Haz clic en un nodo para ver su ficha. Pasa el ratón por la leyenda o por los tramos de renta para resaltarlos en el grafo.</p>

      <Section title="Economía" aside={<span className="muted tiny">mes {at}</span>}>
        <div className="kpis">
          {KPIS.map(k => {
            const vals = metrics.map(x => Number(x[k.key] ?? 0))
            return (
              <div className="kpi" key={k.key}>
                <div className="stat-label">{k.label}</div>
                <div className="stat-value">{vals[at] === undefined ? '—' : k.fmt(vals[at])}</div>
                <Sparkline values={vals} fmt={k.fmt} height={30} marker={at} />
              </div>
            )
          })}
        </div>
      </Section>

      {m && m.ideologia_cis_media !== undefined && (
        <Section title="Opinión pública" aside={<span className="muted tiny">homofilia {(m.homofilia_ideologica ?? 0).toFixed(2).replace('.', ',')}</span>}>
          <div className="kpis">
            {OPINION.map(k => {
              const vals = metrics.map(x => Number(x[k.key] ?? 0))
              return (
                <div className="kpi" key={k.key}>
                  <div className="stat-label">{k.label}</div>
                  <div className="stat-value">{k.fmt(vals[at])}</div>
                  <Sparkline values={vals} fmt={k.fmt} height={30} marker={at} />
                </div>
              )
            })}
          </div>
          {data && (
            <div style={{ marginTop: 12 }}>
              <div className="spark-label">Cada punto es una persona · mes {data.mes}</div>
              <IdeologyPlane theme={theme} size={400}
                points={data.nodes.filter(n => n.tipo === 'persona' && n.econ !== undefined).map(n => ({ id: n.id, econ: n.econ!, cult: n.cult! }))} />
            </div>
          )}
          <p className="hint block">Dos ejes: económico (redistribución ↔ mercado) y cultural (progresista ↔ conservador); la escala 1–10 los combina, como la autoubicación del CIS. «Homofilia» = parecido ideológico entre personas conectadas (0 = ninguno).</p>
        </Section>
      )}

      <Section title="Cuentas del Estado" aside={<span className="muted tiny">anualizado · España</span>}>
        <div className="kpis">
          {STATE.map(k => {
            const vals = metrics.map(k.get)
            return (
              <div className="kpi" key={k.key}>
                <div className="stat-label">{k.label}</div>
                <div className="stat-value">{vals[at] === undefined ? '—' : k.fmt(vals[at])}</div>
                <Sparkline values={vals} fmt={k.fmt} height={30} marker={at} zero={k.key === 'saldo'} />
              </div>
            )
          })}
        </div>
      </Section>

      {m && (
        <Section title="De dónde sale el dinero" aside={<span className="muted tiny">{mm(m.ingresos_publicos_mm)} / año</span>}>
          <BarList fmt={mm} items={Object.entries(m.ingresos_por_tipo ?? {}).sort((a, b) => b[1] - a[1])
            .map(([k, v]) => ({ key: k, label: INGRESOS[k] ?? k, value: v, sub: pct(v / m.ingresos_publicos_mm, 0) }))} />
        </Section>
      )}

      {m && (
        <Section title="En qué se gasta" aside={<span className="muted tiny">{mm(m.gasto_publico_mm)} / año</span>}>
          <BarList fmt={mm} color="var(--series-2)" items={partidas(m).map(([k, v]) => ({
            key: k, label: PARTIDAS[k] ?? k, value: v.total,
            sub: pct(v.total / m.gasto_publico_mm, 0),
            title: v.personal && v.compras ? `Personal ${mm(v.personal)} · compras a empresas ${mm(v.compras)}` : undefined,
          }))} />
        </Section>
      )}

      {fiscal && (
        <Section title="Quién paga los impuestos" aside={<span className="muted tiny">por ingresos netos / mes</span>}>
          <table className="table tramos" onMouseLeave={() => spotTramo(null)}>
            <thead><tr><th>Ingresos / mes</th><th className="r">Personas</th><th className="r">Paga</th><th className="r">Recibe</th><th className="r">% recaud.</th></tr></thead>
            <tbody>
              {fiscal.tramos.map(t => (
                <tr key={t.tramo} onMouseEnter={() => spotTramo(t.tramo)}>
                  <td>{t.tramo}</td>
                  <td className="r mono">{int(t.personas)}</td>
                  <td className="r mono">{eur(t.paga_media)}</td>
                  <td className="r mono muted">{eur(t.recibe_media)}</td>
                  <td className="r"><div className="share"><span style={{ width: `${(t.pct_recaudacion / maxPct) * 50}px` }} /><b className="mono">{pct(t.pct_recaudacion, 0)}</b></div></td>
                </tr>
              ))}
              <tr className="foot">
                <td colSpan={4}>Impuesto de Sociedades <span className="muted">(lo pagan las empresas)</span></td>
                <td className="r mono">{pct(fiscal.recaudacion.sociedades / fiscal.recaudacion.total, 0)}</td>
              </tr>
            </tbody>
          </table>
          <p className="hint">
            «Paga» y «Recibe» son medias por persona y mes. «Paga» suma IRPF, cotizaciones (también la parte de la empresa), IVA estimado e impuesto sobre dividendos.
            «Recibe» = pensión, desempleo e IMV. Personas + Sociedades = {mm(toMM(fiscal.recaudacion.total))} recaudados al año.
          </p>
        </Section>
      )}

      {data && <ScaleSection data={data} />}
    </div>
  )
}

/** Escala del modelo y estructura de empresas comparada con España (÷ escala). */
function ScaleSection({ data }: { data: GraphData }) {
  const [esc, setEsc] = useState<Escala | null>(null)
  useEffect(() => { api.escala().then(setEsc).catch(() => {}) }, [])
  const persons = data.nodes.filter(n => n.tipo === 'persona').length
  const firms = data.nodes.filter(n => n.tipo === 'empresa')
  const byClass = new Map<string, { n: number; emp: number }>()
  for (const f of firms) {
    const e = byClass.get(f.clase ?? '') ?? { n: 0, emp: 0 }
    e.n++; e.emp += f.empleados ?? 0
    byClass.set(f.clase ?? '', e)
  }
  const empModel = firms.reduce((a, f) => a + (f.empleados ?? 0), 0) || 1
  const empReal = esc?.empresas.reduce((a, c) => a + c.empleo, 0) ?? 1
  return (
    <Section title={`Escala y estructura · mes ${data.mes}`}>
      {esc && <p className="hint block">Cada persona del modelo representa a <b>{int(esc.escala)}</b> adultos reales:
        {' '}{int(persons)} agentes ≈ {int(persons * esc.escala / 1e6)} millones de adultos (el modelo no simula menores).</p>}
      <table className="table">
        <thead><tr><th>Empresas</th><th className="r">Modelo</th><th className="r">España ÷ {esc ? int(esc.escala) : '…'}</th><th className="r">Empleo modelo</th><th className="r">España</th></tr></thead>
        <tbody>
          {(esc?.empresas ?? []).map(c => {
            const m = byClass.get(c.clase) ?? { n: 0, emp: 0 }
            return (
              <tr key={c.clase}>
                <td>{c.etiqueta}</td>
                <td className="r mono">{int(m.n)}</td>
                <td className="r mono muted">{(c.empresas / esc!.escala).toFixed(1).replace('.', ',')}</td>
                <td className="r mono">{pct(m.emp / empModel, 0)}</td>
                <td className="r mono muted">{pct(c.empleo / empReal, 0)}</td>
              </tr>
            )
          })}
          <tr className="foot"><td>Total</td><td className="r mono">{int(firms.length)}</td>
            <td className="r mono muted">{esc ? int(esc.empresas.reduce((a, c) => a + c.empresas, 0) / esc.escala) : ''}</td><td /><td /></tr>
        </tbody>
      </table>
      <p className="hint block">Las grandes empresas reales serían 0,6 a esta escala: el modelo usa 2 nacionales para respetar su peso en el empleo (≈ 39 %) sin depender de una sola.
        {esc && <> Fuente: {esc.fuente}.</>} Empleadores públicos: {int(data.nodes.filter(n => n.tipo === 'ministerio').length)}.</p>
    </Section>
  )
}
