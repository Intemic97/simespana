import { ArrowDownLeft, ArrowUpRight, MapPin } from 'lucide-react'
import { Fragment, useEffect, useMemo, useState } from 'react'
import { api, type Fiscal, type PersonDetail, type TaxMonth } from '../api'
import { CATEGORICAL, type Theme } from '../colors'
import IdeologyPlane from '../IdeologyPlane'
import { ESTUDIOS, cisScale, cultLabel, dec, econLabel, ideologyLabel, eventLabel, RELACION, SITUACION, TRANSACCION, VIVIENDA, eur, eurShort, int, label, mm, pct } from '../format'
import { Loading, Section, Sparkline, Stat, StatusStrip, initials } from '../ui'
import { EntityLink } from './common'

const STATUS_ORDER = ['empleado', 'parado', 'jubilado', 'estudiante', 'inactivo']

const TAX_PARTS: { key: string; label: string; get: (t: TaxMonth) => number }[] = [
  { key: 'irpf', label: 'IRPF', get: t => t.irpf_trabajo + t.irpf_pension + t.irpf_alquiler },
  { key: 'cot', label: 'Cotización (trabajador)', get: t => t.cot_trabajador },
  { key: 'cote', label: 'Cotización (a cargo de la empresa)', get: t => t.cot_empresa },
  { key: 'iva', label: 'IVA de sus compras (estimado)', get: t => t.iva },
  { key: 'div', label: 'Impuesto sobre dividendos', get: t => t.dividendos },
]

function IdeologySection({ d, mes, theme }: { d: PersonDetail; mes: number; theme: Theme }) {
  const cr = d.creencias ?? []
  if (!cr.length) return null
  const upto = cr.filter(c => c.mes <= mes)
  const cur = upto[upto.length - 1] ?? cr[0]
  const first = cr[0]
  const cis = cisScale(cur.econ, cur.cult), cis0 = cisScale(first.econ, first.cult)
  const moved = cis - cis0
  const xs = cr.map(c => c.mes)
  const marker = Math.max(0, cr.indexOf(cur))
  return (
    <Section title="Ideología" aside={<span className="muted tiny">mes {cur.mes}</span>}>
      <div className="ideo-head">
        <b>{ideologyLabel(cis)}</b>
        <span className="muted">{dec(cis)} en la escala 1–10</span>
      </div>
      <div className="ideo-grid">
        <IdeologyPlane theme={theme} size={200} trail={upto.map(c => [c.econ, c.cult])} current={[cur.econ, cur.cult]} />
        <div>
          <dl className="kv compact">
            <dt>Económico</dt><dd>{econLabel(cur.econ)} <span className="muted mono">{cur.econ.toFixed(2).replace('.', ',')}</span></dd>
            <dt>Cultural</dt><dd>{cultLabel(cur.cult)} <span className="muted mono">{cur.cult.toFixed(2).replace('.', ',')}</span></dd>
            <dt>Desde el mes {first.mes}</dt><dd>{Math.abs(moved) < 0.05 ? 'sin cambios' : `${moved > 0 ? '+' : '−'}${dec(Math.abs(moved))} hacia la ${moved > 0 ? 'derecha' : 'izquierda'}`}</dd>
          </dl>
          <Sparkline values={cr.map(c => c.sat)} fmt={v => pct(v, 0)} label="Satisfacción con el gobierno" height={34} xs={xs} marker={marker} />
          <Sparkline values={cr.map(c => c.trust)} fmt={v => pct(v, 0)} label="Confianza institucional" height={34} xs={xs} marker={marker} color="var(--series-3)" />
        </div>
      </div>
      <p className="hint">La línea es su trayectoria mes a mes (el círculo hueco, el punto de partida). Se mueve por su entorno —familia, amigos, compañeros y cuentas que sigue— y por lo que le pasa: despidos, desahucios, impuestos.</p>
    </Section>
  )
}

function TaxSection({ d, mes, fiscal, theme, he }: { d: PersonDetail; mes: number; fiscal: Fiscal | null; theme: Theme; he: boolean }) {
  if (d.impuestos.length === 0) return (
    <Section title="Impuestos y Estado">
      <div className="notice">La API en marcha es de una versión anterior y no envía los impuestos. Reiníciala (<span className="mono">uv run simespana servir</span>) y recarga.</div>
    </Section>
  )
  const t = d.impuestos.find(x => x.mes === mes)
  const pal = CATEGORICAL[theme]
  const parts = TAX_PARTS.map((p, i) => ({ ...p, v: t ? p.get(t) : 0, color: pal[i] })).filter(p => p.v > 0.005)
  const paga = t?.paga ?? 0, recibe = t?.recibe ?? 0
  const totPaga = d.impuestos.reduce((a, x) => a + x.paga, 0), totRecibe = d.impuestos.reduce((a, x) => a + x.recibe, 0)
  const dist = fiscal?.distribucion ?? []
  const below = dist.length ? dist.filter(v => v < paga).length / dist.length : null
  const escala = fiscal?.escala ?? 0
  const share = fiscal && fiscal.recaudacion.total ? paga / fiscal.recaudacion.total : 0
  const recibeParts = t ? [['Pensión', t.pension], ['Desempleo', t.desempleo], ['Ingreso mínimo vital', t.imv]].filter(([, v]) => (v as number) > 0) as [string, number][] : []
  return (
    <Section title="Impuestos y Estado" aside={<span className="muted tiny">mes {mes}</span>}>
      {paga > 0 && (
        <div className="tax-bar">{parts.map(p => <span key={p.key} style={{ width: `${(p.v / paga) * 100}%`, background: p.color }} title={`${p.label}: ${eur(p.v)}`} />)}</div>
      )}
      <dl className="tax-legend">
        {parts.map(p => <Fragment key={p.key}><dt><i style={{ background: p.color }} />{p.label}</dt><dd>{eur(p.v)}</dd></Fragment>)}
        <div className="total" style={{ display: 'contents' }}><dt>Paga al Estado este mes</dt><dd>{eur(paga)}</dd></div>
        {recibeParts.map(([k, v]) => <Fragment key={k}><dt>{k} <span className="muted">(recibe)</span></dt><dd>+{eur(v)}</dd></Fragment>)}
        <div className="total" style={{ display: 'contents' }}><dt>Balance con el Estado</dt><dd>{recibe - paga >= 0 ? '+' : '−'}{eur(Math.abs(recibe - paga))}</dd></div>
      </dl>
      {fiscal && (
        <div className="callout" style={{ marginTop: 12 }}>
          {below !== null && paga > 0 && <>Paga más impuestos que el <b>{pct(below, 0)}</b> de los adultos. </>}
          Cada agente representa a <b>{int(escala)}</b> adultos: {int(escala)} personas como {he ? 'él' : 'ella'} aportarían
          {' '}<b>{mm((paga * 12 * escala) / 1e9)}</b> al año, el <b>{pct(share, 2)}</b> de lo que recauda el Estado
          ({mm((fiscal.recaudacion.total * 12 * escala) / 1e9)}).
          <div className="muted" style={{ marginTop: 6 }}>
            En toda la legislatura ha pagado {eur(totPaga)} y recibido {eur(totRecibe)} ({totRecibe - totPaga >= 0 ? 'receptor neto' : 'contribuyente neto'}).
          </div>
        </div>
      )}
    </Section>
  )
}

export default function PersonPanel({ run, id, theme, color, onSelect, mes, fiscal }: {
  run: string; id: string; theme: Theme; color: string; onSelect: (id: string) => void; mes?: number; fiscal: Fiscal | null
}) {
  const [d, setD] = useState<PersonDetail | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [showAllFlows, setShowAllFlows] = useState(false)
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set())
  useEffect(() => {
    let live = true
    setD(null); setErr(null); setShowAllFlows(false)
    api.person(run, id).then(r => live && setD({ ...r, impuestos: r.impuestos ?? [] })).catch(e => live && setErr(String(e)))
    return () => { live = false }
  }, [run, id])

  const ORDER = ['trabaja_en', 'propietario_de', 'familia', 'amistad', 'casero', 'inquilino', 'sigue_a', 'seguidor']
  const groups = useMemo(() => {
    const g = new Map<string, PersonDetail['relaciones']>()
    for (const r of d?.relaciones ?? []) g.set(r.tipo, [...(g.get(r.tipo) ?? []), r])
    return [...g.entries()].sort((a, b) => ORDER.indexOf(a[0]) - ORDER.indexOf(b[0]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [d])
  const social = useMemo(() => ({
    siguiendo: d?.relaciones.filter(r => r.tipo === 'sigue_a').length ?? 0,
    seguidores: d?.relaciones.filter(r => r.tipo === 'seguidor').length ?? 0,
  }), [d])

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

      <IdeologySection d={d} mes={cur.mes} theme={theme} />

      <TaxSection d={d} mes={cur.mes} fiscal={fiscal && fiscal.mes === cur.mes ? fiscal : null} theme={theme} he={d.sexo !== 'mujer'} />

      <Section title="Gustos e intereses">
        <div className="chips">{d.intereses.map(i => <span key={i} className="chip">{i}</span>)}</div>
      </Section>

      <Section title="Perfil">
        <dl className="kv">
          <dt>Sexo</dt><dd>{d.sexo === 'mujer' ? 'Mujer' : 'Hombre'}</dd>
          <dt>Estudios</dt><dd>{label(ESTUDIOS, d.estudios)}</dd>
          <dt>Jornada</dt><dd>{d.jornada_horas} h/semana · turno {d.turno}</dd>
          <dt>Vivienda</dt><dd>{label(VIVIENDA, d.vivienda)}</dd>
          <dt>Red social</dt><dd>{social.siguiendo + social.seguidores === 0 ? <span className="muted">Sin cuenta</span>
            : <>sigue a <b>{int(social.siguiendo)}</b> · <b>{int(social.seguidores)}</b> seguidores</>}</dd>
          <dt>Empleador</dt><dd><EntityLink id={cur.empleador} name={d.relaciones.find(r => r.tipo === 'trabaja_en')?.nombre ?? null} onSelect={onSelect} />
            {d.companeros > 0 && <span className="muted"> · {d.companeros} compañeros</span>}</dd>
          {cur.salario_bruto > 0 && <><dt>Salario bruto</dt><dd>{eur(cur.salario_bruto)} / mes</dd></>}
        </dl>
      </Section>

      <Section title="Relaciones" aside={<span className="count">{d.relaciones.length}</span>}>
        {groups.length === 0 && <div className="muted">Sin relaciones registradas.</div>}
        {groups.map(([tipo, rs]) => (
          <div key={tipo} className="rel-group">
            <div className="rel-title">{label(RELACION, tipo)} <span className="muted">· {rs.length}</span></div>
            <div className="links">{(openGroups.has(tipo) ? rs : rs.slice(0, 18)).map(r => <EntityLink key={r.id + tipo} id={r.id} name={r.nombre} onSelect={onSelect} />)}</div>
            {rs.length > 18 && <button className="link-btn" onClick={() => setOpenGroups(g => { const n = new Set(g); if (n.has(tipo)) n.delete(tipo); else n.add(tipo); return n })}>
              {openGroups.has(tipo) ? 'Ver menos' : `Ver los ${rs.length}`}</button>}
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
                <td><span className="muted">{label(TRANSACCION, f.tipo)}{f.estimado && ' (estimado)'}</span><div className="tiny muted">{f.n}× · meses {f.desde}–{f.hasta}</div></td>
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
