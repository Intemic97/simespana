import { Building2, Landmark, MapPin } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api, type FirmDetail, type MinistryDetail } from '../api'
import { eventLabel, SECTOR, eur, eurShort, int, label } from '../format'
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

export function FirmPanel({ run, id, onSelect, mes }: { run: string; id: string; onSelect: (id: string) => void; mes?: number }) {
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
          <span className="badge">{!cur ? `Aún no existe (abre en el mes ${d.creada_mes})` : closed ? 'Cerrada' : d.creada_mes > 0 ? `Abierta en el mes ${d.creada_mes}` : 'Activa'}</span>
        </div>
      </div>
      {cur && (
        <div className="stats3">
          <Stat label="Empleados" value={int(cur.empleados)} />
          <Stat label="Saldo" value={eurShort(cur.saldo)} />
          <Stat label="Ventas / mes" value={eurShort(cur.ventas)} />
        </div>
      )}
      <Section title="Trayectoria">
        <Sparkline values={d.serie.map(m => m.empleados)} fmt={v => `${int(v)} empleados`} label="Plantilla" xs={xs} marker={mk} />
        <Sparkline values={d.serie.map(m => m.saldo)} fmt={eur} label="Saldo" zero color="var(--series-3)" height={44} xs={xs} marker={mk} />
        <Sparkline values={d.serie.map(m => m.ventas)} fmt={eur} label="Ventas mensuales" color="var(--series-2)" height={44} xs={xs} marker={mk} />
      </Section>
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
