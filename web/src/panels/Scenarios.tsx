import { ArrowLeft, ChevronDown, Copy, Map as MapIcon, Play, Plus, RotateCcw, Save, Trash2 } from 'lucide-react'
import { Fragment, useCallback, useEffect, useMemo, useState } from 'react'
import { api, scenariosApi, type RunInfo, type Action, type Comparison, type Job, type KpiDef, type Lever, type Scenario } from '../api'
import { bytes, dec, eur, int, mm, pct } from '../format'
import { Loading, Section } from '../ui'

type View = { kind: 'lista' } | { kind: 'editar'; scenario: Scenario | null } | { kind: 'comparar'; id: string }

const SEEDS = [1, 2, 3]
const DEFAULT_SEEDS = 3   // con 1 semilla no hay intervalos de confianza

// ------------------------------------------------------------------ formato de indicadores
function fmtKpi(fmt: KpiDef['fmt'], v: number): string {
  switch (fmt) {
    case 'pct': return pct(v)
    case 'pct0': return pct(v, 0)
    case 'mm': return mm(v)
    case 'eur': return eur(v)
    case 'int': return int(v)
    case 'dec1': return dec(v)
    case 'dec2': return v.toFixed(2).replace('.', ',')
    case 'dec3': return v.toFixed(3).replace('.', ',')
  }
}
/** diferencia: los porcentajes en puntos (pp) */
function fmtDiff(fmt: KpiDef['fmt'], v: number, sign = true): string {
  const s = sign ? (v > 0 ? '+' : v < 0 ? '−' : '±') : ''
  const a = Math.abs(v)
  if (fmt === 'pct' || fmt === 'pct0') return `${s}${(a * 100).toFixed(1).replace('.', ',')} pp`
  return s + fmtKpi(fmt, a)
}

// ------------------------------------------------------------------ palancas ↔ acciones
const matches = (lv: Lever, a: Action) =>
  a.tipo === lv.tipo && lv.campo in a && Object.entries(lv.extra ?? {}).every(([k, v]) => a[k] === v)

const SECTORES: Record<string, string> = { '*': 'todos los sectores', alimentacion: 'alimentación', comercio: 'comercio',
  hosteleria: 'hostelería', transporte: 'transporte', servicios: 'servicios', industria: 'industria', construccion: 'construcción' }
const signed = (v: number) => `${v > 0 ? '+' : ''}${String(v).replace('.', ',')}`

/** Descripción legible de acciones sin palanca en la interfaz. */
function describeRaw(a: Action): string {
  if (a.tipo === 'irpf_tipos') return `IRPF desde el ${Number(a.desde_tramo ?? 0) + 1}.º tramo: ${signed(Number(a.delta_puntos))} puntos`
  if (a.tipo === 'iva') {
    const what = `IVA (${SECTORES[String(a.sector ?? '*')] ?? a.sector})`
    return 'nuevo' in a ? `${what}: ${String(Number(a.nuevo) * 100).replace('.', ',')} %` : `${what}: ${signed(Number(a.delta_puntos))} puntos`
  }
  const rest = Object.entries(a).filter(([k]) => k !== 'mes' && k !== 'tipo').map(([k, v]) => `${k.replaceAll('_', ' ')} ${v}`).join(', ')
  return `${a.tipo.replaceAll('_', ' ')}: ${rest}`
}

function leverValue(lv: Lever, acts: Action[]): { value: number | null; action?: Action } {
  const a = acts.find(x => matches(lv, x))
  if (!a) return { value: lv.defecto }
  const raw = a[lv.campo] as number | null
  return { value: raw === null || raw === undefined ? null : Math.round((raw / (lv.escala ?? 1)) * 1e6) / 1e6, action: a }
}

function setLever(lv: Lever, acts: Action[], value: number | null, mes: number): Action[] {
  const rest = acts.filter(x => !matches(lv, x))
  const prev = acts.find(x => matches(lv, x))
  if (value === lv.defecto || (value === null && !lv.nullable)) return rest
  const v = value === null ? null : Math.round(value * (lv.escala ?? 1) * 1e6) / 1e6
  return [...rest, { mes: prev?.mes ?? mes, tipo: lv.tipo, ...(lv.extra ?? {}), [lv.campo]: v } as Action]
}

function describe(a: Action, levers: Lever[]): string {
  const lv = levers.find(l => matches(l, a))
  if (!lv) return describeRaw(a)
  const { value } = leverValue(lv, [a])
  if (value === null) return `${lv.etiqueta}: sin tope`
  const signed = lv.unidad === 'puntos' || lv.campo === 'cambio_pct'
  const v = `${signed && value > 0 ? '+' : ''}${String(value).replace('.', ',')}`
  return `${lv.etiqueta}: ${v} ${lv.unidad === 'puntos' ? 'p.' : lv.unidad}`
}

// ================================================================== panel
export default function Scenarios({ onOpenRun, onRunsChanged, currentRun }: { onOpenRun: (run: string) => void; onRunsChanged: () => void; currentRun: string }) {
  // ?comparar=<id> o ?editar=<id> abren directamente esa vista
  const [view, setView] = useState<View>(() => {
    const q = new URLSearchParams(location.search)
    if (q.get('comparar')) return { kind: 'comparar', id: q.get('comparar')! }
    return { kind: 'lista' }
  })
  const [list, setList] = useState<Scenario[] | null>(null)
  const [levers, setLevers] = useState<Lever[]>([])
  const [jobs, setJobs] = useState<Job[]>([])
  const [error, setError] = useState<string | null>(null)
  const [editId] = useState(() => new URLSearchParams(location.search).get('editar'))
  useEffect(() => {
    if (editId && list) {
      const s = list.find(x => x.id === editId)
      if (s) setView({ kind: 'editar', scenario: s })
    }
  }, [editId, list])

  const refresh = useCallback(() => {
    scenariosApi.list().then(setList).catch(e => setError(String(e.message ?? e)))
  }, [])
  useEffect(() => {
    refresh()
    scenariosApi.levers().then(r => setLevers(r.palancas)).catch(e => setError(String(e.message ?? e)))
    scenariosApi.jobs().then(setJobs).catch(() => {})
  }, [refresh])

  // sondeo del progreso mientras haya simulaciones en marcha
  const active = jobs.some(j => j.estado === 'en_cola' || j.estado === 'ejecutando')
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => {
      scenariosApi.jobs().then(js => {
        setJobs(js)
        if (!js.some(j => j.estado === 'en_cola' || j.estado === 'ejecutando')) { refresh(); onRunsChanged() }
      }).catch(() => {})
    }, 800)
    return () => clearInterval(t)
  }, [active, refresh, onRunsChanged])

  const simulate = async (id: string, seeds: number) => {
    setError(null)
    try {
      const j = await scenariosApi.simulate(id, seeds)
      setJobs(js => [j, ...js])
    } catch (e) { setError(String((e as Error).message ?? e)) }
  }

  if (error && !list) return <div className="empty">No se pudieron cargar los escenarios: {error}</div>
  if (!list) return <Loading />

  if (view.kind === 'editar') {
    return <Editor initial={view.scenario} levers={levers} onBack={() => { setView({ kind: 'lista' }); refresh() }}
      onSaved={(s, seeds) => { refresh(); if (seeds) simulate(s.id, seeds); setView({ kind: 'lista' }) }} />
  }
  if (view.kind === 'comparar') {
    return <Compare id={view.id} scenarios={list} onBack={() => setView({ kind: 'lista' })} onOpenRun={onOpenRun} />
  }

  const jobFor = (id: string) => jobs.find(j => j.escenario === id && (j.estado === 'en_cola' || j.estado === 'ejecutando'))
    ?? jobs.find(j => j.escenario === id && j.estado === 'error')
  return (
    <div className="detail">
      <div className="hero plain">
        <div>
          <div className="eyebrow">Laboratorio de políticas</div>
          <h2>Escenarios</h2>
          <p className="muted">Define cambios de política, simúlalos con varias semillas y compáralos con la base:
            al usar las mismas semillas, ambos parten de la misma población.</p>
        </div>
      </div>
      <button className="btn primary" onClick={() => setView({ kind: 'editar', scenario: null })}><Plus size={14} /> Nuevo escenario</button>
      {error && <div className="notice error-text">{error}</div>}
      <div className="scen-list">
        {list.map(s => {
          const sims = s.simulaciones!
          const job = jobFor(s.id)
          const running = job && job.estado !== 'error'
          return (
            <div key={s.id} className="scen-card">
              <div className="scen-head">
                <b className="grow">{s.nombre}</b>
                {sims.semillas.length > 0 && <span className="chip small">{sims.semillas.length} semillas</span>}
                {sims.desactualizadas > 0 && sims.semillas.length === 0 && <span className="chip small warn">desactualizado</span>}
              </div>
              {s.descripcion && <p className="muted scen-desc">{s.descripcion}</p>}
              <ul className="scen-actions">
                {s.acciones.slice(0, 4).map((a, i) => <li key={i}><span className="t-month">mes {a.mes}</span>{describe(a, levers)}</li>)}
                {s.acciones.length > 4 && <li className="muted">y {s.acciones.length - 4} {s.acciones.length - 4 === 1 ? 'cambio' : 'cambios'} más</li>}
                {s.acciones.length === 0 && <li className="muted">Sin cambios de política.</li>}
              </ul>
              {running && (
                <div className="progress"><span style={{ width: `${Math.round(job!.progreso * 100)}%` }} />
                  <em>{job!.estado === 'en_cola' ? 'En cola…' : `Simulando ${job!.tareas.map(t => t.escenario === s.id ? `${t.semillas} semillas` : 'base').join(' + ')} · ${Math.round(job!.progreso * 100)} %`}</em></div>
              )}
              {job?.estado === 'error' && <div className="notice error-text">Error: {job.error}</div>}
              <div className="scen-buttons">
                {!s.protegido && <button className="btn small" onClick={() => setView({ kind: 'editar', scenario: s })}>Editar</button>}
                <button className="btn small" onClick={() => setView({ kind: 'editar', scenario: { ...s, id: '', nombre: `${s.nombre} (copia)`, protegido: false } })}><Copy size={13} /> Duplicar</button>
                <SimulateButton disabled={!!running} onRun={n => simulate(s.id, n)} />
                {sims.semillas.length > 0 && s.id !== 'base' && <button className="btn small" onClick={() => setView({ kind: 'comparar', id: s.id })}>Comparar</button>}
                {sims.runs.length > 0 && <button className="btn small icon-only" title="Explorar en el mapa (primera semilla)" onClick={() => onOpenRun(sims.runs[0])}><MapIcon size={13} /></button>}
                {!s.protegido && <button className="btn small icon-only" title="Borrar escenario" onClick={async () => {
                  if (!confirm(`¿Borrar el escenario «${s.nombre}»? Sus simulaciones se conservan en runs/escenarios.`)) return
                  await scenariosApi.remove(s.id).catch(e => setError(String(e.message ?? e))); refresh()
                }}><Trash2 size={13} /></button>}
              </div>
            </div>
          )
        })}
      </div>
      <RunsManager currentRun={currentRun} busy={active} onChanged={() => { refresh(); onRunsChanged() }} />
    </div>
  )
}

// ================================================================== ejecuciones guardadas
function RunsManager({ currentRun, busy, onChanged }: { currentRun: string; busy: boolean; onChanged: () => void }) {
  const [runs, setRuns] = useState<RunInfo[] | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const load = useCallback(() => { api.runs().then(setRuns).catch(e => setMsg(String(e.message ?? e))) }, [])
  useEffect(() => { load() }, [load, busy])

  const groups = useMemo(() => {
    const g = new Map<string, { dir: string; escenario: string; runs: RunInfo[] }>()
    for (const r of runs ?? []) {
      const dir = r.id.includes('/') ? r.id.slice(0, r.id.lastIndexOf('/')) : ''
      const key = `${dir}|${r.escenario}`
      if (!g.has(key)) g.set(key, { dir, escenario: r.escenario, runs: [] })
      g.get(key)!.runs.push(r)
    }
    return [...g.entries()].sort((a, b) => a[1].dir.localeCompare(b[1].dir) || a[1].escenario.localeCompare(b[1].escenario))
  }, [runs])
  const total = (runs ?? []).reduce((a, r) => a + (r.bytes ?? 0), 0)

  const remove = async (ids: string[], what: string) => {
    if (!confirm(`¿Borrar ${what}? Se eliminarán ${ids.length} ${ids.length === 1 ? 'fichero' : 'ficheros'} .db; no se puede deshacer.`)) return
    try {
      const r = await scenariosApi.deleteRuns(ids)
      setMsg(`Borradas ${r.borradas.length} ejecuciones · ${bytes(r.bytes_liberados)} liberados.`)
      load(); onChanged()
    } catch (e) { setMsg(String((e as Error).message ?? e)) }
  }

  if (!runs) return null
  return (
    <Section title="Ejecuciones guardadas" aside={<span className="muted tiny">{runs.length} · {bytes(total)}</span>}>
      {msg && <div className="notice">{msg}</div>}
      <ul className="runs-list">
        {groups.map(([key, g]) => {
          const size = g.runs.reduce((a, r) => a + (r.bytes ?? 0), 0)
          const seeds = g.runs.map(r => r.semilla).sort((a, b) => a - b)
          const isOpen = open === key
          const hasCurrent = g.runs.some(r => r.id === currentRun)
          return (
            <li key={key}>
              <div className="runs-row">
                <button className="icon" onClick={() => setOpen(isOpen ? null : key)} title="Ver semillas"><ChevronDown size={14} className={isOpen ? '' : 'rot'} /></button>
                <div className="grow">
                  <b>{g.escenario}</b>{hasCurrent && <span className="chip small">abierta</span>}
                  <div className="tiny muted">runs/{g.dir ? `${g.dir}/` : ''} · {seeds.length === 1 ? `semilla ${seeds[0]}` : `${seeds.length} semillas (${seeds[0]}–${seeds[seeds.length - 1]})`} · {bytes(size)}</div>
                </div>
                <button className="btn small" onClick={() => remove(g.runs.map(r => r.id), `las ${g.runs.length} ejecuciones de «${g.escenario}» en runs/${g.dir}`)}><Trash2 size={13} /> Borrar</button>
              </div>
              {isOpen && (
                <ul className="runs-seeds">
                  {g.runs.sort((a, b) => a.semilla - b.semilla).map(r => (
                    <li key={r.id}>
                      <span className="grow mono">{r.id}</span>
                      <span className="muted tiny">{bytes(r.bytes ?? 0)}</span>
                      <button className="icon" title="Borrar esta ejecución" onClick={() => remove([r.id], r.id)}><Trash2 size={13} /></button>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          )
        })}
      </ul>
      <p className="hint">Las de runs/escenarios/ las crea la pestaña Escenarios; si las borras, el escenario aparecerá como «sin simular».</p>
    </Section>
  )
}

function SimulateButton({ disabled, onRun }: { disabled: boolean; onRun: (n: number) => void }) {
  const [n, setN] = useState(DEFAULT_SEEDS)
  return (
    <span className="sim-btn">
      <button className="btn small primary" disabled={disabled} onClick={() => onRun(n)}><Play size={12} /> Simular</button>
      <select value={n} onChange={e => setN(Number(e.target.value))} disabled={disabled} title="Semillas">
        {SEEDS.map(s => <option key={s} value={s}>{s} {s === 1 ? 'semilla' : 'semillas'}</option>)}
      </select>
    </span>
  )
}

// ================================================================== editor
function Editor({ initial, levers, onBack, onSaved }: {
  initial: Scenario | null; levers: Lever[]; onBack: () => void; onSaved: (s: Scenario, seeds?: number) => void
}) {
  const [nombre, setNombre] = useState(initial?.nombre ?? '')
  const [descripcion, setDescripcion] = useState(initial?.descripcion ?? '')
  const [acts, setActs] = useState<Action[]>(initial?.acciones ?? [])
  const [mes, setMes] = useState(12)
  const [seeds, setSeeds] = useState(DEFAULT_SEEDS)
  const [open, setOpen] = useState<Set<string>>(new Set(['Impuestos']))
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const groups = useMemo(() => {
    const g = new Map<string, Lever[]>()
    for (const lv of levers) g.set(lv.grupo, [...(g.get(lv.grupo) ?? []), lv])
    return [...g.entries()]
  }, [levers])
  const unmatched = acts.filter(a => !levers.some(lv => matches(lv, a)))
  const sorted = [...acts].sort((a, b) => a.mes - b.mes)

  const save = async (andRun: boolean) => {
    if (!nombre.trim()) { setError('Ponle un nombre al escenario.'); return }
    setSaving(true); setError(null)
    try {
      const s = await scenariosApi.save({ id: initial?.id || undefined, nombre, descripcion, acciones: acts })
      onSaved(s, andRun ? seeds : undefined)
    } catch (e) { setError(String((e as Error).message ?? e)) } finally { setSaving(false) }
  }

  return (
    <div className="detail">
      <button className="back" onClick={onBack}><ArrowLeft size={14} /> Escenarios</button>
      <div className="form">
        <label>Nombre<input value={nombre} onChange={e => setNombre(e.target.value)} placeholder="p. ej. Subida del SMI y tope al alquiler" /></label>
        <label>Descripción<textarea rows={2} value={descripcion} onChange={e => setDescripcion(e.target.value)} placeholder="Qué cambia y por qué" /></label>
        <label className="inline">Los cambios nuevos entran en vigor en el mes
          <input type="number" min={0} max={47} value={mes} onChange={e => setMes(Math.max(0, Math.min(47, Number(e.target.value))))} className="num" />
        </label>
      </div>

      {groups.map(([grupo, lvs]) => {
        const changed = lvs.filter(lv => leverValue(lv, acts).action).length
        const isOpen = open.has(grupo)
        return (
          <section key={grupo} className="lever-group">
            <button className="lever-group-head" onClick={() => setOpen(o => { const n = new Set(o); if (n.has(grupo)) n.delete(grupo); else n.add(grupo); return n })}>
              <ChevronDown size={14} className={isOpen ? '' : 'rot'} /><span className="grow">{grupo}</span>
              {changed > 0 && <span className="chip small">{changed} {changed === 1 ? 'cambio' : 'cambios'}</span>}
            </button>
            {isOpen && lvs.map(lv => {
              const { value, action } = leverValue(lv, acts)
              const set = (v: number | null) => setActs(a => setLever(lv, a, v, mes))
              return (
                <div key={lv.key} className={`lever ${action ? 'changed' : ''}`}>
                  <div className="lever-label">
                    <span className="grow" title={lv.ayuda}>{lv.etiqueta}</span>
                    {action && <>
                      <span className="muted tiny">desde el mes</span>
                      <input type="number" className="num tiny-num" min={0} max={47} value={action.mes}
                        onChange={e => setActs(a => a.map(x => x === action ? { ...x, mes: Math.max(0, Math.min(47, Number(e.target.value))) } : x))} />
                      <button className="icon" title="Volver al valor actual" onClick={() => set(lv.defecto)}><RotateCcw size={13} /></button>
                    </>}
                  </div>
                  <div className="lever-input">
                    <input type="range" min={lv.min} max={lv.max} step={lv.paso} value={value ?? lv.max}
                      className={value === null ? 'off' : ''} onChange={e => set(Number(e.target.value))} />
                    <input type="number" className="num" min={lv.min} max={lv.max} step={lv.paso}
                      value={value ?? ''} placeholder={lv.nullable ? 'sin tope' : ''}
                      onChange={e => set(e.target.value === '' ? (lv.nullable ? null : lv.defecto) : Number(e.target.value))} />
                    <span className="unit">{lv.unidad}</span>
                  </div>
                  {lv.ayuda && <div className="tiny muted">{lv.ayuda}{lv.defecto !== null && <> Actual: {String(lv.defecto).replace('.', ',')} {lv.unidad}.</>}</div>}
                </div>
              )
            })}
          </section>
        )
      })}

      <Section title="Calendario de cambios" aside={<span className="count">{acts.length}</span>}>
        {sorted.length === 0 && <div className="muted">Mueve alguna palanca para programar un cambio.</div>}
        <ul className="scen-actions">
          {sorted.map((a, i) => (
            <li key={i}><span className="t-month">mes {a.mes}</span><span className="grow">{describe(a, levers)}</span>
              <button className="icon" title="Quitar" onClick={() => setActs(x => x.filter(y => y !== a))}><Trash2 size={13} /></button></li>
          ))}
        </ul>
        {unmatched.length > 0 && <p className="hint">Hay {unmatched.length} acciones sin palanca en la interfaz (p. ej. IVA de un solo sector): se conservan tal cual.</p>}
      </Section>

      {error && <div className="notice error-text">{error}</div>}
      <div className="editor-foot">
        <button className="btn" disabled={saving} onClick={() => save(false)}><Save size={14} /> Guardar</button>
        <span className="sim-btn">
          <button className="btn primary" disabled={saving} onClick={() => save(true)}><Play size={13} /> Guardar y simular</button>
          <select value={seeds} onChange={e => setSeeds(Number(e.target.value))}>{SEEDS.map(s => <option key={s} value={s}>{s} {s === 1 ? 'semilla' : 'semillas'}</option>)}</select>
        </span>
      </div>
    </div>
  )
}

// ================================================================== comparación
function Compare({ id, scenarios, onBack, onOpenRun }: {
  id: string; scenarios: Scenario[]; onBack: () => void; onOpenRun: (run: string) => void
}) {
  const [base, setBase] = useState('base')
  const [data, setData] = useState<Comparison | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [openRow, setOpenRow] = useState<string | null>('tasa_paro')
  useEffect(() => {
    let live = true
    setData(null); setError(null)
    scenariosApi.compare(id, base).then(d => live && setData(d)).catch(e => live && setError(String(e.message ?? e)))
    return () => { live = false }
  }, [id, base])
  const bases = scenarios.filter(s => s.id !== id && (s.simulaciones?.semillas.length ?? 0) > 0)
  const me = scenarios.find(s => s.id === id)
  const sig = data?.kpis.filter(k => k.diferencia.significativa).length ?? 0

  return (
    <div className="detail">
      <button className="back" onClick={onBack}><ArrowLeft size={14} /> Escenarios</button>
      <div className="hero plain">
        <div>
          <div className="eyebrow">Comparación</div>
          <h2>{me?.nombre}</h2>
          <div className="hero-meta"><span>frente a</span>
            <select className="inline-select" value={base} onChange={e => setBase(e.target.value)}>
              {bases.map(b => <option key={b.id} value={b.id}>{b.nombre}</option>)}
            </select>
          </div>
        </div>
      </div>
      {error && <div className="notice error-text">{error}</div>}
      {!data && !error && <Loading />}
      {data && (
        <>
          <p className="hint block">
            Media de los últimos {data.cola_meses} meses. Δ = diferencia {data.emparejado ? <>emparejada por semilla ({data.semillas_comunes} semillas, misma población)</> : 'sin emparejar'} con IC 95 %.
            {' '}<b>{sig}</b> de {data.kpis.length} indicadores cambian de forma significativa (<span className="sig">*</span>).
          </p>
          <table className="table cmp">
            <thead><tr><th>Indicador</th><th className="r">{data.base.nombre}</th><th className="r">Escenario</th><th className="r">Δ</th></tr></thead>
            <tbody>
              {data.kpis.map(k => (
                <Fragment key={k.key}>
                  <tr className={`${k.diferencia.significativa ? 'is-sig' : ''} clickable`} onClick={() => setOpenRow(r => r === k.key ? null : k.key)}>
                    <td>{k.etiqueta}</td>
                    <td className="r mono muted">{fmtKpi(k.fmt, k.base.media)}</td>
                    <td className="r mono">{fmtKpi(k.fmt, k.escenario.media)}</td>
                    <td className="r mono">
                      <span className={k.diferencia.significativa ? 'sig' : 'muted'}>{fmtDiff(k.fmt, k.diferencia.media)}{k.diferencia.significativa && ' *'}</span>
                      {k.diferencia.ic !== null && <div className="tiny muted">± {fmtDiff(k.fmt, k.diferencia.ic, false)}</div>}
                    </td>
                  </tr>
                  {openRow === k.key && (
                    <tr className="chart-row"><td colSpan={4}>
                      <DiffChart media={k.serie.media} ic={k.serie.ic} fmt={v => fmtDiff(k.fmt, v)} />
                      <div className="tiny muted">Diferencia mes a mes con IC 95 %. La línea discontinua es el cero.</div>
                    </td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
          {me?.simulaciones?.runs[0] && (
            <button className="btn" onClick={() => onOpenRun(me.simulaciones!.runs[0])}><MapIcon size={14} /> Explorar este escenario en el mapa</button>
          )}
        </>
      )}
    </div>
  )
}

/** Diferencia mes a mes con banda de IC 95 % y línea de cero. */
function DiffChart({ media, ic, fmt }: { media: number[]; ic: (number | null)[]; fmt: (v: number) => string }) {
  const [hover, setHover] = useState<number | null>(null)
  const W = 300, H = 90, pad = 6
  const hi = media.map((m, i) => m + (ic[i] ?? 0)), lo = media.map((m, i) => m - (ic[i] ?? 0))
  let top = Math.max(0, ...hi), bot = Math.min(0, ...lo)
  if (top === bot) { top += 1; bot -= 1 }
  const x = (i: number) => (i / Math.max(1, media.length - 1)) * W
  const y = (v: number) => pad + (1 - (v - bot) / (top - bot)) * (H - 2 * pad)
  const line = media.map((m, i) => `${i ? 'L' : 'M'}${x(i)},${y(m)}`).join('')
  const band = hi.map((v, i) => `${i ? 'L' : 'M'}${x(i)},${y(v)}`).join('') + lo.map((_, i) => `L${x(lo.length - 1 - i)},${y(lo[lo.length - 1 - i])}`).join('') + 'Z'
  return (
    <div className="spark-plot diff-chart" onMouseLeave={() => setHover(null)} onMouseMove={e => {
      const r = (e.currentTarget as HTMLElement).getBoundingClientRect()
      setHover(Math.max(0, Math.min(media.length - 1, Math.round(((e.clientX - r.left) / r.width) * (media.length - 1)))))
    }}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" height={H}>
        <path d={band} fill="var(--series-1)" opacity={0.14} />
        <line x1={0} x2={W} y1={y(0)} y2={y(0)} className="spark-zero" vectorEffect="non-scaling-stroke" />
        <path d={line} fill="none" stroke="var(--series-1)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={0} y2={H} className="spark-cross" vectorEffect="non-scaling-stroke" />}
      </svg>
      {hover !== null && (
        <div className="spark-tip" style={{ left: `${(x(hover) / W) * 100}%` }}>
          <span className="muted">mes {hover}</span> <b>{fmt(media[hover])}</b>{ic[hover] !== null && <span className="muted"> ± {fmt(ic[hover]!).replace(/^[+−±]/, '')}</span>}
        </div>
      )}
    </div>
  )
}
