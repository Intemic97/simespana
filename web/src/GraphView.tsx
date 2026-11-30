import { createNodeBorderProgram } from '@sigma/node-border'
import Graph from 'graphology'
import forceAtlas2 from 'graphology-layout-forceatlas2'
import FA2Layout from 'graphology-layout-forceatlas2/worker'
import { useEffect, useRef, useState } from 'react'
import Sigma from 'sigma'
import type { NodeDisplayData, EdgeDisplayData } from 'sigma/types'
import type { GEdge, GNode, GraphData } from './api'
import { edgeColor, INK, type Theme } from './colors'
import { geoPosition, REGION_GEO } from './geo'

export type SizeMode = 'uniforme' | 'saldo' | 'conexiones'
export type LayoutMode = 'red' | 'mapa'

interface Props {
  data: GraphData
  theme: Theme
  colorOf: (n: GNode) => string
  sizeMode: SizeMode
  edgeTypes: Set<string>
  layoutMode: LayoutMode
  layoutNonce: number
  /** modo vecindario: 0 = todo el grafo; 1 o 2 = solo el nodo seleccionado y sus contactos a k saltos */
  hoodDepth: number
  onHoodSize?: (n: number) => void
  /** dibuja los contornos de las comunidades (solo en modo mapa) */
  showMap: boolean
  selected: string | null
  /** resalta solo los nodos que cumplen el predicado (p. ej. al pasar por la leyenda) */
  spotlight: ((n: GNode) => boolean) | null
  onSelect: (id: string | null) => void
  onHover: (n: GNode | null) => void
  onLayoutRunning: (running: boolean) => void
}

type NodeAttrs = { x: number; y: number; size: number; color: string; label: string; type: string; node: GNode; ring: string }
type EdgeAttrs = { tipo: GEdge['tipo']; color: string; size: number }

const LAYOUT_MS = 4000

function baseSize(n: GNode, mode: SizeMode, degree: number, maxSaldo: number): number {
  if (n.tipo === 'empresa') return 3.5 + 1.6 * Math.sqrt(n.empleados ?? 0)
  if (n.tipo === 'ministerio') return 5 + 1.2 * Math.sqrt(n.empleados ?? 0)
  if (mode === 'saldo') return 1.6 + 7 * Math.sqrt(Math.max(0, n.saldo ?? 0) / maxSaldo)
  if (mode === 'conexiones') return 1.4 + 1.1 * Math.sqrt(degree)
  return 2.6
}

export default function GraphView(p: Props) {
  const container = useRef<HTMLDivElement>(null)
  const sigmaRef = useRef<Sigma<NodeAttrs, EdgeAttrs> | null>(null)
  const graphRef = useRef<Graph<NodeAttrs, EdgeAttrs> | null>(null)
  const layoutRef = useRef<FA2Layout | null>(null)
  const hovered = useRef<string | null>(null)
  const lastNonce = useRef(p.layoutNonce)
  const version = useRef(0)
  const lastLayout = useRef<LayoutMode | null>(null)
  const mapCanvas = useRef<HTMLCanvasElement>(null)
  const hoodRef = useRef<() => Set<string> | null>(() => null)
  const props = useRef(p)
  props.current = p
  const [ready, setReady] = useState(0)

  // ---- instancia de sigma (una vez) -------------------------------------------------
  useEffect(() => {
    const graph = new Graph<NodeAttrs, EdgeAttrs>({ multi: true, type: 'undirected' })
    const BorderProgram = createNodeBorderProgram<NodeAttrs, EdgeAttrs>({
      borders: [
        { size: { value: 0.28 }, color: { attribute: 'color' } },
        { size: { fill: true }, color: { attribute: 'ring' } },
      ],
    })
    const sigma = new Sigma<NodeAttrs, EdgeAttrs>(graph, container.current!, {
      nodeProgramClasses: { border: BorderProgram },
      renderEdgeLabels: false,
      hideEdgesOnMove: true,
      labelFont: 'Inter, system-ui, sans-serif',
      labelSize: 12,
      labelWeight: '500',
      labelDensity: 0.35,
      labelGridCellSize: 90,
      labelRenderedSizeThreshold: 9,
      zIndex: true,
      minCameraRatio: 0.03,
      maxCameraRatio: 3,
      stagePadding: 40,
      defaultDrawNodeHover: (ctx, data) => {
        // solo un anillo: el detalle va en el tooltip HTML
        ctx.beginPath()
        ctx.arc(data.x, data.y, data.size + 3, 0, Math.PI * 2)
        ctx.lineWidth = 2
        ctx.strokeStyle = INK[props.current.theme].text
        ctx.stroke()
      },
      nodeReducer: (key, attrs) => reduceNode(key, attrs),
      edgeReducer: (key, attrs) => reduceEdge(key, attrs),
    })

    function focusSet(): Set<string> | null {
      const focus = hovered.current ?? props.current.selected
      if (!focus || !graph.hasNode(focus)) return null
      const s = new Set<string>([focus])
      graph.forEachEdge(focus, (_e, a, src, tgt) => {
        if (props.current.edgeTypes.has(a.tipo)) { s.add(src); s.add(tgt) }
      })
      return s
    }
    let focusCache: Set<string> | null = null
    let focusKey = ''
    let hoodCache: Set<string> | null = null
    let hoodKey = ''

    function currentHood(): Set<string> | null {
      const { selected, hoodDepth, edgeTypes } = props.current
      const k = `${version.current}|${selected}|${hoodDepth}|${[...edgeTypes].join()}`
      if (k !== hoodKey) {
        hoodKey = k
        hoodCache = null
        if (selected && hoodDepth > 0 && graph.hasNode(selected)) {
          hoodCache = new Set([selected])
          let frontier = [selected]
          for (let d = 0; d < hoodDepth; d++) {
            const next: string[] = []
            for (const n of frontier) {
              graph.forEachEdge(n, (_e, a, s1, t1) => {
                if (!edgeTypes.has(a.tipo)) return
                const o = s1 === n ? t1 : s1
                if (!hoodCache!.has(o)) { hoodCache!.add(o); next.push(o) }
              })
            }
            frontier = next
          }
        }
        props.current.onHoodSize?.(hoodCache?.size ?? 0)
      }
      return hoodCache
    }
    hoodRef.current = currentHood

    function currentFocus() {
      // en modo vecindario la selección ya aísla el subgrafo: solo resalta el hover
      if (currentHood() && !hovered.current) return null
      const k = `${version.current}|${hovered.current}|${props.current.selected}|${[...props.current.edgeTypes].join()}`
      if (k !== focusKey) { focusKey = k; focusCache = focusSet() }
      return focusCache
    }

    function reduceNode(key: string, a: NodeAttrs): Partial<NodeDisplayData> {
      const { theme, spotlight, selected } = props.current
      const ink = INK[theme]
      const res: Partial<NodeDisplayData> & { ring?: string } = { ...a, ring: a.type === 'border' ? ink.surface : a.ring }
      const hood = currentHood()
      if (hood && !hood.has(key)) return { ...res, hidden: true }
      const focus = currentFocus()
      if (hood && !focus) Object.assign(res, { zIndex: 1, forceLabel: hood.size <= 80 })
      if (focus) {
        if (!focus.has(key)) {
          Object.assign(res, { color: ink.faded, label: '', zIndex: 0 })
        } else {
          Object.assign(res, { zIndex: 2, forceLabel: key === selected || key === hovered.current || focus.size < 40 })
        }
      } else if (spotlight && !spotlight(a.node)) {
        Object.assign(res, { color: ink.faded, label: '', zIndex: 0 })
      } else if (spotlight) {
        res.zIndex = 1
      }
      if (key === selected) { res.highlighted = true; res.zIndex = 3 }
      return res
    }

    function reduceEdge(key: string, a: EdgeAttrs): Partial<EdgeDisplayData> {
      const { theme, edgeTypes } = props.current
      if (!edgeTypes.has(a.tipo)) return { hidden: true }
      const hood = currentHood()
      if (hood) {
        const [s1, t1] = graph.extremities(key)
        if (!hood.has(s1) || !hood.has(t1)) return { hidden: true }
      }
      const focus = currentFocus()
      if (focus) {
        const [s, t] = graph.extremities(key)
        const center = hovered.current ?? props.current.selected
        if (s !== center && t !== center) return { hidden: true }
        return { color: edgeColor(a.tipo, theme), size: 1.6, zIndex: 1 }
      }
      if (hood) return { color: edgeColor(a.tipo, theme), size: 1, zIndex: 1 }
      return { color: INK[theme].edge, size: 0.35 }
    }

    sigma.on('clickNode', ({ node }) => props.current.onSelect(node))
    sigma.on('clickStage', () => props.current.onSelect(null))
    sigma.on('enterNode', ({ node }) => {
      hovered.current = node
      props.current.onHover(graph.getNodeAttribute(node, 'node'))
      container.current!.style.cursor = 'pointer'
      sigma.refresh({ skipIndexation: true })
    })
    sigma.on('leaveNode', () => {
      hovered.current = null
      props.current.onHover(null)
      container.current!.style.cursor = ''
      sigma.refresh({ skipIndexation: true })
    })

    sigma.on('afterRender', () => drawMap())
    sigma.on('resize', () => drawMap())

    sigmaRef.current = sigma
    graphRef.current = graph
    current = sigma
    setReady(r => r + 1)
    return () => {
      layoutRef.current?.kill()
      sigma.kill()
      current = null
    }
  }, [])

  // ---- carga de datos y disposición ----------------------------------------------
  useEffect(() => {
    const sigma = sigmaRef.current, graph = graphRef.current
    if (!sigma || !graph) return
    layoutRef.current?.kill()
    layoutRef.current = null
    // mismo run y misma disposición (p. ej. cambio de mes): se conservan posiciones y cámara
    const continuing = p.layoutNonce === lastNonce.current && p.layoutMode === lastLayout.current && graph.order > 0
    const prev = new Map<string, { x: number; y: number }>()
    if (continuing && p.layoutMode === 'red') graph.forEachNode((k, a) => prev.set(k, { x: a.x, y: a.y }))
    lastNonce.current = p.layoutNonce
    lastLayout.current = p.layoutMode
    sigma.setCustomBBox(p.layoutMode === 'mapa' ? SPAIN_BBOX : null)
    graph.clear()

    for (const n of p.data.nodes) {
      const pos = prev.get(n.id) ?? geoPosition(n.id, n.region)
      graph.addNode(n.id, {
        ...pos, size: 3, color: '#999', label: n.nombre, node: n,
        type: n.tipo === 'persona' ? 'circle' : 'border', ring: '#fff',
      })
    }
    for (const e of p.data.edges) {
      if (graph.hasNode(e.s) && graph.hasNode(e.t)) graph.addEdge(e.s, e.t, { tipo: e.tipo, color: '#ccc', size: 0.5 })
    }
    version.current++
    applyStyle()
    const focusSelected = () => {
      const sel = props.current.selected
      if (sel && graph.hasNode(sel)) frameNode(sigma, graph, sel, props.current.edgeTypes)
    }

    if (continuing) return
    if (p.layoutMode === 'red') {
      const settings = forceAtlas2.inferSettings(graph)
      const layout = new FA2Layout(graph, {
        settings: { ...settings, linLogMode: true, outboundAttractionDistribution: true, barnesHutOptimize: true, barnesHutTheta: 0.6, gravity: 1, scalingRatio: 2, slowDown: 4, adjustSizes: false },
        getEdgeWeight: (_e, a) => (a.tipo === 'trabajo' ? 0.6 : a.tipo === 'amistad' ? 0.8 : 1.2),
      })
      layoutRef.current = layout
      layout.start()
      p.onLayoutRunning(true)
      const timer = setTimeout(() => { layout.stop(); p.onLayoutRunning(false); focusSelected() }, LAYOUT_MS)
      return () => { clearTimeout(timer); layout.kill(); p.onLayoutRunning(false) }
    }
    if (props.current.selected && graph.hasNode(props.current.selected)) {
      sigma.refresh()
      focusSelected()
    } else sigma.getCamera().animatedReset({ duration: 300 })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.data, p.layoutMode, p.layoutNonce, ready])

  // ---- contornos de las comunidades autónomas -------------------------------------
  function drawMap() {
    const canvas = mapCanvas.current, sigma = sigmaRef.current
    if (!canvas || !sigma) return
    const { width, height } = sigma.getDimensions()
    const dpr = window.devicePixelRatio || 1
    if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
      canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr)
      canvas.style.width = `${width}px`; canvas.style.height = `${height}px`
    }
    const ctx = canvas.getContext('2d')!
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, width, height)
    const { showMap, layoutMode, theme } = props.current
    if (!showMap || layoutMode !== 'mapa' || graphRef.current?.order === 0) return
    const ink = INK[theme]
    ctx.lineJoin = 'round'
    for (const g of Object.values(REGION_GEO)) {
      ctx.beginPath()
      for (const ring of g.rings) {
        ring.forEach(([x, y], i) => {
          const v = sigma.graphToViewport({ x, y })
          if (i) ctx.lineTo(v.x, v.y); else ctx.moveTo(v.x, v.y)
        })
        ctx.closePath()
      }
      ctx.fillStyle = ink.land
      ctx.fill()
      ctx.strokeStyle = ink.border
      ctx.lineWidth = 1
      ctx.stroke()
    }
    // nombres, solo si hay espacio (zoom suficiente)
    const ratio = sigma.getCamera().ratio
    ctx.font = `600 ${ratio < 0.5 ? 12 : 10.5}px Inter, system-ui, sans-serif`
    ctx.fillStyle = ink.regionLabel
    ctx.textAlign = 'center'
    for (const [name, g] of Object.entries(REGION_GEO)) {
      if (ratio > 0.75 && g.total < 0.5) continue
      const v = sigma.graphToViewport({ x: g.label[0], y: g.label[1] })
      ctx.fillText(name.toUpperCase(), v.x, v.y)
    }
  }
  useEffect(() => {
    drawMap()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.showMap, p.layoutMode, p.theme])

  // ---- estilo (color y tamaño) ---------------------------------------------------
  function applyStyle() {
    const graph = graphRef.current
    if (!graph) return
    const { colorOf, sizeMode, theme } = props.current
    const saldos = p.data.nodes.filter(n => n.tipo === 'persona').map(n => Math.max(0, n.saldo ?? 0)).sort((a, b) => a - b)
    const maxSaldo = Math.max(1, saldos[Math.floor(saldos.length * 0.98)] ?? 1)
    graph.updateEachNodeAttributes((key, a) => ({
      ...a,
      color: colorOf(a.node),
      ring: INK[theme].surface,
      size: baseSize(a.node, sizeMode, graph.degree(key), maxSaldo),
    }))
  }
  useEffect(() => {
    applyStyle()
    const s = sigmaRef.current
    if (s) {
      const ink = INK[p.theme]
      s.setSetting('labelColor', { color: ink.text })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.colorOf, p.sizeMode, p.theme])

  // ---- refrescos ligeros (selección, filtros, resaltado) --------------------------------
  useEffect(() => {
    sigmaRef.current?.refresh({ skipIndexation: true })
  }, [p.selected, p.edgeTypes, p.spotlight, p.hoodDepth])

  // al entrar en modo vecindario (o cambiar su profundidad), encuadrarlo
  useEffect(() => {
    const sigma = sigmaRef.current, graph = graphRef.current
    if (!sigma || !graph || !p.selected || !graph.hasNode(p.selected)) return
    const hood = hoodRef.current()
    if (hood) frameIds(sigma, [...hood])
    else frameNode(sigma, graph, p.selected, p.edgeTypes)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.hoodDepth])

  // ---- centrar la cámara en el nodo seleccionado -----------------------------------
  useEffect(() => {
    const sigma = sigmaRef.current
    if (!sigma || !p.selected || !graphRef.current?.hasNode(p.selected)) return
    const hood = hoodRef.current()
    if (hood) frameIds(sigma, [...hood])
    else frameNode(sigma, graphRef.current, p.selected, p.edgeTypes)
  }, [p.selected])

  return (
    <>
      <canvas ref={mapCanvas} className="map-layer" />
      <div ref={container} className="sigma-container" />
    </>
  )
}

let current: Sigma<NodeAttrs, EdgeAttrs> | null = null

const SPAIN_BBOX = (() => {
  const b = Object.values(REGION_GEO).flatMap(g => g.bbox)
  return {
    x: [Math.min(...b.map(q => q[0])), Math.max(...b.map(q => q[2]))] as [number, number],
    y: [Math.min(...b.map(q => q[1])), Math.max(...b.map(q => q[3]))] as [number, number],
  }
})()

/** Encuadra un nodo junto con sus vecinos visibles. */
function frameNode(sigma: Sigma<NodeAttrs, EdgeAttrs>, graph: Graph<NodeAttrs, EdgeAttrs>, id: string, edgeTypes: Set<string>) {
  const ids = [id]
  graph.forEachEdge(id, (_e, a, s, t) => { if (edgeTypes.has(a.tipo)) ids.push(s === id ? t : s) })
  frameIds(sigma, ids)
}

/** Encuadra un conjunto de nodos. */
function frameIds(sigma: Sigma<NodeAttrs, EdgeAttrs>, ids: string[]) {
  const pts: { x: number; y: number }[] = []
  for (const k of ids) { const d = sigma.getNodeDisplayData(k); if (d) pts.push(d) }
  if (!pts.length) return
  const xs = pts.map(q => q.x), ys = pts.map(q => q.y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const ratio = Math.min(1.1, Math.max(0.08, Math.max(x1 - x0, y1 - y0) * 1.35))
  sigma.getCamera().animate({ x: (x0 + x1) / 2, y: (y0 + y1) / 2, ratio }, { duration: 550 })
}

export function zoom(dir: 'in' | 'out' | 'reset') {
  const s = current
  if (!s) return
  const cam = s.getCamera()
  if (dir === 'in') cam.animatedZoom({ duration: 250 })
  else if (dir === 'out') cam.animatedUnzoom({ duration: 250 })
  else cam.animatedReset({ duration: 300 })
}
