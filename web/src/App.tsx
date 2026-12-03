import { FlaskConical, Info, Map as MapIcon, Minus, Moon, Plus, Scan, Search, SlidersHorizontal, Sun, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type Fiscal, type GNode, type GraphData, type Metrics, type RunInfo } from './api'
import { makeScale, type ColorMode, type Theme } from './colors'
import { CLASE_EMPRESA, SECTOR, SITUACION, eurShort, int, label } from './format'
import GraphView, { zoom, type SizeMode } from './GraphView'
import Legend from './Legend'
import Timeline from './Timeline'
import { MinistryPanel, FirmPanel } from './panels/OrgPanels'
import PersonPanel from './panels/PersonPanel'
import RunSummary from './panels/RunSummary'
import Scenarios from './panels/Scenarios'
import ViewPanel from './panels/ViewPanel'
import { ErrorBoundary, Loading } from './ui'

type Tab = 'detalle' | 'vista' | 'escenarios'

function useTheme(): [Theme, () => void] {
  const media = window.matchMedia('(prefers-color-scheme: dark)')
  const stored = (() => { try { return localStorage.getItem('theme') as Theme | null } catch { return null } })()
  const [theme, setTheme] = useState<Theme>(stored ?? (media.matches ? 'dark' : 'light'))
  useEffect(() => { document.documentElement.dataset.theme = theme }, [theme])
  const toggle = () => setTheme(t => {
    const n = t === 'dark' ? 'light' : 'dark'
    try { localStorage.setItem('theme', n) } catch { /* sin almacenamiento */ }
    return n
  })
  return [theme, toggle]
}

export default function App() {
  const [theme, toggleTheme] = useTheme()
  const [runs, setRuns] = useState<RunInfo[]>([])
  const [run, setRun] = useState<string>('')
  const [data, setData] = useState<GraphData | null>(null)
  const [metrics, setMetrics] = useState<Metrics[]>([])
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<string | null>(() => decodeURIComponent(location.hash.slice(1)) || null)
  const [hovered, setHovered] = useState<GNode | null>(null)
  const [spotlight, setSpotlight] = useState<((n: GNode) => boolean) | null>(null)
  const [tab, setTab] = useState<Tab>(() => (new URLSearchParams(location.search).get('panel') as Tab) || 'detalle')
  const [colorMode, setColorMode] = useState<ColorMode>(() => (new URLSearchParams(location.search).get('color') as ColorMode) || 'situacion')
  const [sizeMode, setSizeMode] = useState<SizeMode>('uniforme')
  const [edgeTypes, setEdgeTypes] = useState<Set<string>>(new Set())
  const [resetKey, setResetKey] = useState(0)
  const [query, setQuery] = useState('')
  const [mouse, setMouse] = useState({ x: 0, y: 0 })
  const [showMap, setShowMap] = useState(true)
  const [mes, setMes] = useState<number | null>(null)
  const [playing, setPlaying] = useState(false)
  // dominio de las escalas de color fijo por ejecución (si no, el color cambiaría de
  // significado al avanzar los meses): se calcula con el primer grafo cargado
  const [domain, setDomain] = useState<GraphData | null>(null)
  const cache = useRef(new Map<string, GraphData>())
  const [hoodDepth, setHoodDepth] = useState(() => Math.min(2, Number(new URLSearchParams(location.search).get('vecindario')) || 0))
  const [hoodSize, setHoodSize] = useState(0)
  const [fiscal, setFiscal] = useState<Fiscal | null>(null)
  const first0 = useRef(true)
  const canvasRef = useRef<HTMLDivElement>(null)
  const first = useRef(true)

  // la ficha abierta se refleja en la URL (#P123) para poder compartirla
  useEffect(() => {
    history.replaceState(null, '', selected ? `#${encodeURIComponent(selected)}` : location.pathname + location.search)
  }, [selected])

  // si la ejecución abierta deja de existir (p. ej. se ha borrado), se abre otra
  const refreshRuns = useCallback(() => {
    api.runs().then(rs => {
      setRuns(rs)
      setRun(cur => rs.some(r => r.id === cur) ? cur : (rs.find(x => x.id === 'base.db') ?? rs[0])?.id ?? '')
    }).catch(() => {})
  }, [])
  const openRun = useCallback((r: string) => { refreshRuns(); setRun(r); setTab('detalle'); setSelected(null) }, [refreshRuns])

  useEffect(() => {
    api.runs().then(rs => {
      setRuns(rs)
      setRun(r => r || (rs.find(x => x.id === 'base.db') ?? rs.find(x => !x.id.includes('/')) ?? rs[0])?.id || '')
    }).catch(e => setError(`No se pudo conectar con la API (${e}). ¿Está corriendo «uv run simespana servir»?`))
  }, [])

  useEffect(() => {
    if (!run) return
    setData(null); setMetrics([])
    const keep = first.current
    first.current = false
    if (!keep) setSelected(null)
    setResetKey(n => n + 1)
    setPlaying(false); setMes(null); setDomain(null)
    api.graph(run).then(g => {
      cache.current.set(`${run}|${g.mes}`, g)
      setDomain(g); setData(g)
      const q = Number(new URLSearchParams(location.search).get('mes'))
      setMes(first0.current && Number.isInteger(q) && q > 0 && q < g.meses ? q : g.mes)
      first0.current = false
    }).catch(e => setError(String(e)))
    api.metrics(run).then(setMetrics).catch(() => setMetrics([]))
  }, [run])

  const loadMonth = useCallback((m: number) => {
    const key = `${run}|${m}`
    const hit = cache.current.get(key)
    if (hit) return Promise.resolve(hit)
    return api.graph(run, m).then(g => { cache.current.set(key, g); return g })
  }, [run])

  // cambio de mes: mismo run, misma disposición (no se recoloca nada)
  useEffect(() => {
    if (mes === null || !data || data.mes === mes) return
    let live = true
    loadMonth(mes).then(g => { if (live) setData(g) }).catch(e => setError(String(e)))
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mes, loadMonth])

  // resumen fiscal del mes (no se pide mientras se reproduce: se carga al pausar)
  useEffect(() => {
    if (!run || mes === null || playing) return
    let live = true
    const t = setTimeout(() => api.fiscal(run, mes).then(f => live && setFiscal(f)).catch(() => {}), 120)
    return () => { live = false; clearTimeout(t) }
  }, [run, mes, playing])

  // reproducción: avanza un mes cuando el anterior ya está pintado
  useEffect(() => {
    if (!playing || !data || data.mes !== mes) return
    if (data.mes >= data.meses - 1) { setPlaying(false); return }
    loadMonth(data.mes + 1).catch(() => {})   // precarga
    const t = setTimeout(() => setMes(data.mes + 1), 650)
    return () => clearTimeout(t)
  }, [playing, data, mes, loadMonth])

  const scale = useMemo(() => makeScale(colorMode, (domain ?? data)?.nodes ?? [], theme, eurShort), [colorMode, domain, data, theme])
  const colorOf = scale.color
  const byId = useMemo(() => new Map((data?.nodes ?? []).map(n => [n.id, n])), [data])

  const legendCounts = useMemo(() => {
    const c = new Map<string, number>()
    const lg = scale.legend
    if (lg.kind !== 'categorical' || !data) return c
    const known = new Set(lg.categories.map(x => x.key))
    for (const n of data.nodes) {
      let k: string
      if (lg.attr === 'tipo') k = n.tipo
      else if (n.tipo !== 'persona') continue
      else { const v = String(n[lg.attr as keyof GNode]); k = known.has(v) ? v : '__otras' }
      c.set(k, (c.get(k) ?? 0) + 1)
    }
    return c
  }, [scale, data])

  const edgeCounts = useMemo(() => {
    const c = new Map<string, number>()
    for (const e of data?.edges ?? []) c.set(e.tipo, (c.get(e.tipo) ?? 0) + 1)
    return c
  }, [data])

  const results = useMemo(() => {
    const q = query.trim().toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '')
    if (q.length < 2 || !data) return []
    const out: GNode[] = []
    for (const n of data.nodes) {
      const name = n.nombre.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '')
      if (name.includes(q) || n.id.toLowerCase() === q || n.id.slice(1) === q) out.push(n)
      if (out.length >= 8) break
    }
    return out
  }, [query, data])

  const select = useCallback((id: string | null) => {
    setSelected(id)
    if (!id) setHoodDepth(0)
    if (id) setTab('detalle')
  }, [])
  const spot = useCallback((pred: ((n: GNode) => boolean) | null) => setSpotlight(() => pred), [])

  const runInfo = runs.find(r => r.id === run)
  const selColor = selected && byId.get(selected) ? colorOf(byId.get(selected)!) : 'var(--series-1)'

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand"><span className="logo"><i /><i /><i /></span>SimEspaña</div>
        <div className="run-select">
          <FlaskConical size={15} />
          <select value={run} onChange={e => setRun(e.target.value)}>
            {[...new Set(runs.map(r => r.id.includes('/') ? r.id.slice(0, r.id.lastIndexOf('/')) : ''))].map(dir => (
              <optgroup key={dir} label={dir ? `runs/${dir}` : 'runs'}>
                {runs.filter(r => (r.id.includes('/') ? r.id.slice(0, r.id.lastIndexOf('/')) : '') === dir).map(r =>
                  <option key={r.id} value={r.id}>{r.escenario} · semilla {r.semilla}</option>)}
              </optgroup>
            ))}
          </select>
        </div>

        <div className="search">
          <Search size={15} />
          <input placeholder="Buscar persona o empresa…" value={query} onChange={e => setQuery(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && results[0]) { select(results[0].id); setQuery('') } if (e.key === 'Escape') setQuery('') }} />
          {query && <button className="icon" onClick={() => setQuery('')}><X size={14} /></button>}
          {results.length > 0 && (
            <ul className="results card">
              {results.map(n => (
                <li key={n.id}><button onClick={() => { select(n.id); setQuery('') }}>
                  <i style={{ background: colorOf(n) }} className={n.tipo !== 'persona' ? 'ring' : ''} />
                  <span className="grow">{n.nombre}</span>
                  <span className="muted tiny">{n.tipo === 'persona' ? `${n.edad} años · ${n.region}` : n.tipo === 'empresa' ? label(SECTOR, n.sector) : 'Sector público'}</span>
                </button></li>
              ))}
            </ul>
          )}
        </div>
        <button className="icon theme" onClick={toggleTheme} title="Cambiar tema">{theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}</button>
      </header>

      <main className="main">
        <div className="canvas" ref={canvasRef} onMouseMove={e => {
          const r = canvasRef.current!.getBoundingClientRect()
          setMouse({ x: e.clientX - r.left, y: e.clientY - r.top })
        }}>
          {error && <div className="error card"><Info size={16} />{error}</div>}
          {!data && !error && <div className="center"><Loading /></div>}
          {data && (
            <GraphView data={data} theme={theme} colorOf={colorOf} sizeMode={sizeMode} edgeTypes={edgeTypes}
              resetKey={resetKey} showMap={showMap} hoodDepth={hoodDepth} onHoodSize={setHoodSize} selected={selected} spotlight={spotlight}
              onSelect={select} onHover={setHovered} />
          )}
          {data && (
            <div className="overlay-top">
              <span className="pill">{int(data.nodes.length)} nodos · {int(data.edges.length)} relaciones</span>
            </div>
          )}
          {data && <Legend legend={scale.legend} counts={legendCounts} onSpot={spot} />}
          {data && mes !== null && (
            <Timeline mes={mes} meses={data.meses} loading={data.mes !== mes} playing={playing}
              onChange={m => { setPlaying(false); setMes(m) }}
              onPlay={() => { if (mes >= data.meses - 1) setMes(0); setPlaying(v => !v) }} />
          )}
          {selected && data && byId.has(selected) && (
            <div className="hood card">
              <span className="muted">Vecindario de <b>{byId.get(selected)!.nombre.split(' ')[0]}</b></span>
              <div className="segmented">
                {[[0, 'Todo el grafo'], [1, '1 salto'], [2, '2 saltos']].map(([k, l]) => (
                  <button key={k} className={hoodDepth === k ? 'on' : ''} onClick={() => setHoodDepth(k as number)}>{l}</button>
                ))}
              </div>
              {hoodDepth > 0 && <span className="muted tiny">{int(hoodSize)} nodos</span>}
            </div>
          )}
          {data && (
            <button className={`map-toggle card ${showMap ? 'on' : ''}`} onClick={() => setShowMap(v => !v)} title="Mostrar u ocultar el mapa de comunidades">
              <MapIcon size={14} /> Mapa {showMap ? 'visible' : 'oculto'}
            </button>
          )}
          <div className="zoom card">
            <button onClick={() => zoom('in')} title="Acercar"><Plus size={15} /></button>
            <button onClick={() => zoom('out')} title="Alejar"><Minus size={15} /></button>
            <button onClick={() => zoom('reset')} title="Ver todo"><Scan size={15} /></button>
          </div>
          {hovered && (
            <div className="tooltip card" style={{ left: mouse.x + 14, top: mouse.y + 14 }}>
              <b>{hovered.nombre}</b>
              {hovered.tipo === 'persona' ? (
                <span className="muted">{hovered.edad} años · {hovered.region}<br />{label(SITUACION, hovered.situacion)} · {eurShort(hovered.saldo ?? 0)}{(hovered.seguidores ?? 0) > 0 && <><br />{int(hovered.seguidores!)} seguidores</>}</span>
              ) : hovered.tipo === 'empresa' ? (
                <span className="muted">{label(CLASE_EMPRESA, hovered.clase)} · {label(SECTOR, hovered.sector)}<br />{hovered.nacional ? 'Nacional' : hovered.region} · {int(hovered.empleados ?? 0)} {hovered.empleados === 1 ? 'trabajador' : 'trabajadores'}</span>
              ) : (
                <span className="muted">Empleador público<br />{int(hovered.empleados ?? 0)} empleados</span>
              )}
            </div>
          )}
        </div>

        <aside className="panel">
          <nav className="tabs">
            <button className={tab === 'detalle' ? 'on' : ''} onClick={() => setTab('detalle')}><Info size={14} />Detalle</button>
            <button className={tab === 'vista' ? 'on' : ''} onClick={() => setTab('vista')}><SlidersHorizontal size={14} />Vista</button>
            <button className={tab === 'escenarios' ? 'on' : ''} onClick={() => setTab('escenarios')}><FlaskConical size={14} />Escenarios</button>
            {selected && tab === 'detalle' && <button className="close" onClick={() => setSelected(null)} title="Cerrar ficha"><X size={15} /></button>}
          </nav>
          <div className="panel-body"><ErrorBoundary resetKey={`${tab}|${selected}|${run}`}>
            {tab === 'escenarios' ? (
              <Scenarios onOpenRun={openRun} onRunsChanged={refreshRuns} currentRun={run} theme={theme} />
            ) : tab === 'vista' ? (
              <ViewPanel theme={theme} colorMode={colorMode} setColorMode={setColorMode} sizeMode={sizeMode} setSizeMode={setSizeMode}
                edgeTypes={edgeTypes} setEdgeTypes={setEdgeTypes} edgeCounts={edgeCounts}
                showMap={showMap} setShowMap={setShowMap} />
            ) : !selected ? (
              <RunSummary run={runInfo} metrics={metrics} data={data} mes={mes ?? undefined} fiscal={fiscal} onSpot={spot} theme={theme} />
            ) : selected.startsWith('P') ? (
              <PersonPanel run={run} id={selected} theme={theme} color={selColor} onSelect={select} mes={mes ?? undefined} fiscal={fiscal} />
            ) : selected.startsWith('F') ? (
              <FirmPanel run={run} id={selected} onSelect={select} mes={mes ?? undefined} fiscal={fiscal} theme={theme} />
            ) : (
              <MinistryPanel run={run} id={selected} onSelect={select} mes={mes ?? undefined} />
            )}
          </ErrorBoundary></div>
        </aside>
      </main>
    </div>
  )
}
