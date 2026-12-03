import { Building2, Landmark, MapPin } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type Fiscal, type FirmDetail, type MinistryDetail } from '../api'
import { CATEGORICAL, type Theme } from '../colors'
import { CLASE_EMPRESA, eventLabel, SECTOR, eur, eurShort, int, label, pct } from '../format'
import { Fragment } from 'react'
import { Loading, Section, Sparkline, Stat } from '../ui'
import { EntityLink } from './common'

function useFetch<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [d, setD] = useState<T | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    setD(null); setErr(null)
    fn().then(r => live && setD(r)).catch(e => live && setErr(String(e)))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return { d, err }
}

function Staff({ people, onSelect }: { people: { id: string; nombre: string | null }[]; onSelect: (id: string) => void }) {
  const [all, setAll] = useState(false)
  const shown = all ? people : people.slice(0, 24)
  return (
    <>
      <div className="links">{shown.map(r => <EntityLink key={r.id} id={r.id} name={r.nombre} onSelect={onSelect} />)}</div>
      {people.length > 24 && <button className="link-btn" onClick={() => setAll(v => !v)}>{all ? 'Ver menos' : `Ver los ${people.length}`}</button>}
    </>
  )
}

const atMonth = (serie: { mes: number }[], mes?: number) =>
  mes === undefined ? serie.length - 1 : serie.reduce((k, m, i) => (m.mes <= mes ? i : k), -1)

type FirmTax = NonNullable<FirmDetail['impuestos']>[number]
const FIRM_TAX: { key: keyof FirmTax; label: string; propio: boolean }[] = [
  { key: 'sociedades', label: 'Impuesto de Sociedades', propio: true },
  { key: 'cot_empresa', label: 'Cotización a cargo de la empresa', propio: true },
  { key: 'iva', label: 'IVA de sus ventas (lo pagan los clientes)', propio: false },
  { key: 'irpf_retenido', label: 'IRPF retenido a la plantilla', propio: false },
  { key: 'cot_trabajador', label: 'Cotización de los trabajadores', propio: false },
  { key: 'dividendos', label: 'Impuesto sobre dividendos (del propietario)', propio: false },
]

function FirmTaxes({ d, mes, fiscal, theme }: { d: FirmDetail; mes: number; fiscal: Fiscal | null; theme: Theme }) {
  const rows = d.impuestos ?? []
  if (!rows.length) return null
  const t = rows.find(r => r.mes === mes)
  const pal = CATEGORICAL[theme]
  const parts = FIRM_TAX.map((p, i) => ({ ...p, v: t ? (t[p.key] as number) : 0, color: pal[i] }))
  const total = parts.reduce((a, p) => a + p.v, 0)
  const propio = parts.filter(p => p.propio).reduce((a, p) => a + p.v, 0)
  const serieMes = d.serie.find(s => s.mes === mes)
  const beneficio = serieMes ? serieMes.ventas - serieMes.coste_laboral : null
  const legis = rows.reduce((a, r) => a + FIRM_TAX.reduce((b, p) => b + (r[p.key] as number), 0), 0)
  const legisPropio = rows.reduce((a, r) => a + r.sociedades + r.cot_empresa, 0)
  const share = fiscal && fiscal.mes === mes && fiscal.recaudacion.total ? total / fiscal.recaudacion.total : null
  return (
    <Section title="Impuestos que ingresa" aside={<span className="muted tiny">mes {mes}</span>}>
      {total > 0 && <div className="tax-bar">{parts.filter(p => p.v > 0).map(p =>
        <span key={p.key} style={{ width: `${(p.v / total) * 100}%`, background: p.color }} title={`${p.label}: ${eur(p.v)}`} />)}</div>}
      <dl className="tax-legend">
        {[true, false].map(own => (
          <Fragment key={String(own)}>
            <dt className="tax-group">{own ? 'Como empresa' : 'Por cuenta de otros'}</dt><dd />
            {parts.filter(p => p.propio === own).map(p => (
              <Fragment key={p.key}><dt><i style={{ background: p.color }} />{p.label}</dt><dd>{eur(p.v)}</dd></Fragment>
            ))}
          </Fragment>
        ))}
        <div className="total" style={{ display: 'contents' }}><dt>Ingresa en Hacienda este mes</dt><dd>{eur(total)}</dd></div>
      </dl>
      <div className="callout" style={{ marginTop: 12 }}>
        {beneficio !== null && <>Beneficio del mes (ventas sin IVA − coste laboral): <b>{eur(beneficio)}</b>
          {beneficio > 0 && t && <>; Sociedades se lleva el {pct(t.sociedades / beneficio, 0)}</>}. </>}
        Su carga propia es <b>{eur(propio)}</b> de los {eur(total)}; el resto lo recauda por cuenta de clientes, plantilla y propietario.
        {share !== null && <> Ingresa el <b>{pct(share, 2)}</b> de lo que recauda el Estado.</>}
        <div className="muted" style={{ marginTop: 6 }}>En la legislatura ha ingresado {eur(legis)}, de ellos {eur(legisPropio)} como carga propia.
          En «Quién paga los impuestos», el IVA, el IRPF y las cotizaciones se atribuyen a las personas; Sociedades va aparte.</div>
      </div>
    </Section>
  )
}

export function FirmPanel({ run, id, onSelect, mes, fiscal, theme }: { run: string; id: string; onSelect: (id: string) => void; mes?: number; fiscal: Fiscal | null; theme: Theme }) {
  const { d, err } = useFetch<FirmDetail>(() => api.firm(run, id), [run, id])
  if (err) return <div className="empty">No se pudo cargar la empresa: {err}</div>
  if (!d) return <Loading />
  const at = atMonth(d.serie, mes)
  const cur = at >= 0 ? d.serie[at] : undefined
  const closed = cur && !cur.activa
  const xs = d.serie.map(m => m.mes)
  const mk = at >= 0 ? at : undefined
  return (
    <div className="detail">
      <div className="hero">
        <div className="avatar ring"><Building2 size={20} /></div>
        <div>
          <h2>{d.nombre}</h2>
          <div className="hero-meta">
            <span>{label(SECTOR, d.sector)}</span><span className="dot" />
            <span><MapPin size={12} /> {d.region}</span><span className="dot" />
            <span className="mono muted">{d.id}</span>
          </div>
          <div className="badges">
            {d.clase && <span className="badge">{label(CLASE_EMPRESA, d.clase)}</span>}
            {d.nacional && <span className="badge">Nacional · vende y contrata en toda España</span>}
            {d.duenio_trabaja && <span className="badge">El dueño trabaja en ella</span>}
            <span className="badge">{!cur ? `Aún no existe (abre en el mes ${d.creada_mes})` : closed ? 'Cerrada' : d.creada_mes > 0 ? `Abierta en el mes ${d.creada_mes}` : 'Activa'}</span>
          </div>
        </div>
      </div>
      {cur && d.viviendas && (
        <div className="stats3">
          <Stat label="Pisos" value={int(d.viviendas.total)} />
          <Stat label="Alquilados (final)" value={int(d.viviendas.alquiladas)} />
          <Stat label="Retirados del alquiler" value={int(d.viviendas.retiradas)} />
        </div>
      )}
      {cur && d.viviendas && <p className="hint">Gran tenedor de vivienda: cobra alquileres, paga los gastos de los pisos e
        Impuesto de Sociedades, y reparte dividendos a su propietario. Si un tope hace que alquilar rinda menos que vender
        o el alquiler de temporada, retira pisos al quedar libres o al vencer los contratos (7 años).</p>}
      {cur && !d.viviendas && (
        <div className="stats3">
          <Stat label="Empleados" value={int(cur.empleados)} />
          <Stat label="Saldo" value={eurShort(cur.saldo)} />
          <Stat label="Ventas / mes" value={eurShort(cur.ventas)} />
        </div>
      )}
      <Section title="Trayectoria">
        <Sparkline values={d.serie.map(m => m.empleados)} fmt={v => `${int(v)} empleados`} label="Plantilla" xs={xs} marker={mk} />
        <Sparkline values={d.serie.map(m => m.saldo)} fmt={eur} label="Saldo" zero color="var(--series-3)" height={44} xs={xs} marker={mk} />
        <Sparkline values={d.serie.map(m => m.ventas)} fmt={eur} label={d.viviendas ? 'Alquileres cobrados al mes' : 'Ventas mensuales'} color="var(--series-2)" height={44} xs={xs} marker={mk} />
      </Section>
      {cur && <FirmTaxes d={d} mes={cur.mes} fiscal={fiscal} theme={theme} />}
      <Section title="Propiedad">
        <EntityLink id={d.propietario.id} name={d.propietario.nombre} onSelect={onSelect} />
      </Section>
      <Section title="Plantilla" aside={<span className="count">{d.plantilla.length}</span>}>
        <Staff people={d.plantilla} onSelect={onSelect} />
      </Section>
      <Section title="Historial reciente" aside={<span className="count">{d.eventos.length}</span>}>
        <ol className="timeline">
          {d.eventos.map((e, i) => (
            <li key={i}>
              <span className="t-month">mes {e.mes}</span>
              <div><b>{eventLabel(e.tipo, e.rol, true)}</b>{e.con && <> · <EntityLink id={e.con} name={e.con_nombre} onSelect={onSelect} /></>}</div>
            </li>
          ))}
        </ol>
      </Section>
    </div>
  )
}

export function MinistryPanel({ run, id, onSelect, mes }: { run: string; id: string; onSelect: (id: string) => void; mes?: number }) {
  const { d, err } = useFetch<MinistryDetail>(() => api.ministry(run, id), [run, id])
  if (err) return <div className="empty">No se pudo cargar: {err}</div>
  if (!d) return <Loading />
  const at = atMonth(d.serie, mes)
  const cur = at >= 0 ? d.serie[at] : undefined
  return (
    <div className="detail">
      <div className="hero">
        <div className="avatar ring"><Landmark size={20} /></div>
        <div>
          <h2>{d.nombre}</h2>
          <div className="hero-meta"><span>Empleador público</span><span className="dot" /><span className="mono muted">{d.id}</span></div>
        </div>
      </div>
      <div className="stats3">
        <Stat label="Empleados" value={int(cur?.empleados ?? 0)} sub={d.serie.length > 1 ? `${int(d.serie[0].empleados)} en el mes 0` : undefined} />
      </div>
      <Section title="Plantilla en el tiempo">
        <Sparkline values={d.serie.map(m => m.empleados)} fmt={v => `${int(v)} empleados`} xs={d.serie.map(m => m.mes)} marker={at >= 0 ? at : undefined} />
      </Section>
      <Section title="Plantilla" aside={<span className="count">{d.plantilla.length}</span>}>
        <Staff people={d.plantilla} onSelect={onSelect} />
      </Section>
    </div>
  )
}
