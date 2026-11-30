import { ArrowDownLeft, ArrowUpRight, MapPin } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { api, type PersonDetail } from '../api'
import { CATEGORICAL, type Theme } from '../colors'
import { ESTUDIOS, eventLabel, RELACION, SITUACION, TRANSACCION, VIVIENDA, eur, eurShort, label } from '../format'
import { Loading, Section, Sparkline, Stat, StatusStrip, initials } from '../ui'
import { EntityLink } from './common'

const STATUS_ORDER = ['empleado', 'parado', 'jubilado', 'estudiante', 'inactivo']

export default function PersonPanel({ run, id, theme, color, onSelect, mes }: {
  run: string; id: string; theme: Theme; color: string; onSelect: (id: string) => void; mes?: number
}) {
  const [d, setD] = useState<PersonDetail | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [showAllFlows, setShowAllFlows] = useState(false)
  useEffect(() => {
    let live = true
    setD(null); setErr(null); setShowAllFlows(false)
    api.person(run, id).then(r => live && setD(r)).catch(e => live && setErr(String(e)))
    return () => { live = false }
  }, [run, id])

  const groups = useMemo(() => {
    const g = new Map<string, PersonDetail['relaciones']>()
    for (const r of d?.relaciones ?? []) g.set(r.tipo, [...(g.get(r.tipo) ?? []), r])
    return [...g.entries()]
  }, [d])

  if (err) return <div className="empty">No se pudo cargar la persona: {err}</div>
  if (!d) return <Loading />
  // situación en el mes elegido en la barra de tiempo (o la más cercana anterior)
  const at = mes === undefined ? d.serie.length - 1 : d.serie.reduce((k, m, i) => (m.mes <= mes ? i : k), -1)
  const cur = at >= 0 ? d.serie[at] : d.serie[0] ?? d.actual
  const lastMes = d.serie[d.serie.length - 1]?.mes
  const notice = mes === undefined ? null
    : at < 0 ? `En el mes ${mes} aún no forma parte de la simulación (entra en el mes ${d.serie[0]?.mes}).`
    : lastMes !== undefined && mes > lastMes ? `Falleció en el mes ${lastMes + 1}; se muestra su último mes.` : null
  const marker = at >= 0 ? at : undefined
  const xs = d.serie.map(m => m.mes)
  const statusColor = (k: string) => {
    const i = STATUS_ORDER.indexOf(k)
    return i < 0 ? 'var(--faded)' : CATEGORICAL[theme][i]
  }
  const flows = showAllFlows ? d.flujos : d.flujos.slice(0, 8)
  const first = d.serie[0]

  return (
    <div className="detail">
      <div className="hero">
        <div className="avatar" style={{ background: color }}>{initials(d.nombre)}</div>
        <div>
          <h2>{d.nombre}</h2>
          <div className="hero-meta">
            <span>{Math.floor(cur.edad)} años</span>
            <span className="dot" />
            <span><MapPin size={12} /> {d.region}</span>
            <span className="dot" />
            <span className="mono muted">{d.id}</span>
          </div>
          <span className="badge"><i style={{ background: statusColor(cur.situacion) }} />{label(SITUACION, cur.situacion)}</span>
        </div>
      </div>

      {notice && <div className="notice">{notice}</div>}
      <div className="stats3">
        <Stat label="Saldo" value={eurShort(cur.saldo)}
          sub={first && cur !== first && <span>{cur.saldo >= first.saldo ? '+' : '−'}{eurShort(Math.abs(cur.saldo - first.saldo))} desde el mes {first.mes}</span>} />
        <Stat label="Ingresos / mes" value={eur(cur.ingresos)} />
        <Stat label="Gasto / mes" value={eur(cur.gasto)} />
      </div>

      <Section title="Trayectoria" aside={<span className="muted tiny">mes {cur.mes}</span>}>
        <Sparkline values={d.serie.map(m => m.saldo)} fmt={eur} label="Saldo bancario" zero xs={xs} marker={marker} />
        <Sparkline values={d.serie.map(m => m.ingresos)} fmt={eur} label="Ingresos netos del mes" height={40} color="var(--series-3)" xs={xs} marker={marker} />
        <div className="spark-label">Situación laboral</div>
        <StatusStrip items={d.serie.map(m => m.situacion)} colorOf={statusColor} labelOf={k => label(SITUACION, k)} xs={xs} marker={marker} />
      </Section>

      <Section title="Gustos e intereses">
        <div className="chips">{d.intereses.map(i => <span key={i} className="chip">{i}</span>)}</div>
      </Section>

      <Section title="Perfil">
        <dl className="kv">
          <dt>Sexo</dt><dd>{d.sexo === 'mujer' ? 'Mujer' : 'Hombre'}</dd>
          <dt>Estudios</dt><dd>{label(ESTUDIOS, d.estudios)}</dd>
          <dt>Jornada</dt><dd>{d.jornada_horas} h/semana · turno {d.turno}</dd>
          <dt>Vivienda</dt><dd>{label(VIVIENDA, d.vivienda)}</dd>
          <dt>Empleador</dt><dd><EntityLink id={cur.empleador} name={d.relaciones.find(r => r.tipo === 'trabaja_en')?.nombre ?? null} onSelect={onSelect} />
            {d.companeros > 0 && <span className="muted"> · {d.companeros} compañeros</span>}</dd>
          {cur.salario_bruto > 0 && <><dt>Salario bruto</dt><dd>{eur(cur.salario_bruto)} / mes</dd></>}
        </dl>
      </Section>

      <Section title="Relaciones" aside={<span className="count">{d.relaciones.length}</span>}>
        {groups.length === 0 && <div className="muted">Sin relaciones registradas.</div>}
        {groups.map(([tipo, rs]) => (
          <div key={tipo} className="rel-group">
            <div className="rel-title">{label(RELACION, tipo)}</div>
            <div className="links">{rs.map(r => <EntityLink key={r.id + tipo} id={r.id} name={r.nombre} onSelect={onSelect} />)}</div>
          </div>
        ))}
      </Section>

      <Section title="Flujos de dinero" aside={<span className="count">{d.flujos.length}</span>}>
        <table className="table">
          <thead><tr><th>Con</th><th>Concepto</th><th className="r">Total</th></tr></thead>
          <tbody>
            {flows.map((f, i) => (
              <tr key={i}>
                <td><EntityLink id={f.con} name={f.con_nombre} onSelect={onSelect} /></td>
                <td><span className="muted">{label(TRANSACCION, f.tipo)}</span><div className="tiny muted">{f.n}× · meses {f.desde}–{f.hasta}</div></td>
                <td className="r mono">
                  {f.sentido === 'entrada' ? <ArrowDownLeft size={12} className="in" /> : <ArrowUpRight size={12} className="out" />}
                  {f.sentido === 'entrada' ? '+' : '−'}{eurShort(f.total)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {d.flujos.length > 8 && (
          <button className="link-btn" onClick={() => setShowAllFlows(v => !v)}>
            {showAllFlows ? 'Ver menos' : `Ver los ${d.flujos.length}`}
          </button>
        )}
      </Section>

      <Section title="Historial" aside={<span className="count">{d.eventos.length}</span>}>
        {d.eventos.length === 0 && <div className="muted">Sin eventos en esta legislatura.</div>}
        <ol className="timeline">
          {d.eventos.map((e, i) => (
            <li key={i}>
              <span className="t-month">mes {e.mes}</span>
              <div>
                <b>{eventLabel(e.tipo, e.rol)}</b>
                {e.con && <> · <EntityLink id={e.con} name={e.con_nombre} onSelect={onSelect} /></>}
                {e.detalle && 'salario_bruto' in e.detalle && <span className="muted"> · {eur(Number(e.detalle.salario_bruto))} brutos</span>}
              </div>
            </li>
          ))}
        </ol>
      </Section>

      <Section title="Últimos movimientos" aside={<span className="muted tiny">sin consumo</span>}>
        <ul className="moves">
          {d.recientes.map((t, i) => (
            <li key={i}>
              <span className="t-month">mes {t.mes}</span>
              <span className="grow">{label(TRANSACCION, t.tipo)} <span className="muted">· {t.con_nombre ?? t.con}</span></span>
              <span className="mono">{t.sentido === 'entrada' ? '+' : '−'}{eur(t.importe)}</span>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  )
}
