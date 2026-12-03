// Tipos y llamadas a la API de simespana (src/simespana/api.py).

export type NodeType = 'persona' | 'empresa' | 'ministerio'
export type EdgeType = 'trabajo' | 'familia' | 'amistad' | 'alquiler' | 'propiedad' | 'red_social'

export interface RunInfo {
  id: string
  escenario: string
  descripcion: string
  semilla: number
  personas: number
  meses: number
  modificado?: number
  bytes?: number
}

export interface GNode {
  id: string
  tipo: NodeType
  nombre: string
  // persona
  situacion?: string
  saldo?: number
  renta?: number
  edad?: number
  sexo?: string
  region?: string
  estudios?: string
  vivienda?: string
  /** red social: cuentas que le siguen / a las que sigue */
  seguidores?: number
  siguiendo?: number
  /** ideología (−1…+1) y satisfacción con el gobierno (0–1) */
  econ?: number
  cult?: number
  sat?: number
  // empresa / ministerio
  sector?: string
  empleados?: number
  ventas?: number
  clase?: string
  nacional?: boolean
}

/** en `red_social`, s sigue a t */
export interface GEdge { s: string; t: string; tipo: EdgeType }
export interface GraphData { mes: number; meses: number; nodes: GNode[]; edges: GEdge[] }

export interface Ref { id: string; nombre: string | null }

export interface PersonMonth {
  mes: number
  situacion: string
  empleador: string | null
  saldo: number
  ingresos: number
  gasto: number
  salario_bruto: number
  edad: number
}

export interface PersonDetail {
  id: string
  nombre: string
  sexo: string
  edad_inicial: number
  region: string
  estudios: string
  jornada_horas: number
  turno: string
  vivienda: string
  intereses: string[]
  actual: PersonMonth
  serie: PersonMonth[]
  relaciones: (Ref & { tipo: string; desde?: number })[]
  companeros: number
  eventos: { mes: number; tipo: string; rol?: string; con: string | null; con_nombre: string | null; detalle: Record<string, unknown> | null }[]
  flujos: { tipo: string; con: string; con_nombre: string; sentido: 'entrada' | 'salida'; n: number; total: number; desde: number; hasta: number; estimado?: boolean }[]
  impuestos: TaxMonth[]
  creencias?: { mes: number; econ: number; cult: number; sat: number; trust: number }[]
  recientes: { mes: number; tipo: string; sentido: 'entrada' | 'salida'; con: string; con_nombre: string; importe: number }[]
}

export interface FirmDetail {
  id: string
  nombre: string
  sector: string
  region: string
  creada_mes: number
  propietario: Ref
  clase?: string
  nacional?: boolean
  duenio_trabaja?: boolean
  /** gran tenedor: pisos en propiedad, alquilados al final y retirados del alquiler */
  viviendas?: { total: number; alquiladas: number; retiradas: number } | null
  impuestos?: { mes: number; sociedades: number; cot_empresa: number; iva: number; irpf_retenido: number; cot_trabajador: number; dividendos: number }[]
  serie: { mes: number; empleados: number; saldo: number; ventas: number; coste_laboral: number; activa: number }[]
  plantilla: Ref[]
  eventos: { mes: number; tipo: string; rol?: string; con: string | null; con_nombre: string | null }[]
}

export interface MinistryDetail {
  id: string
  nombre: string
  serie: { mes: number; empleados: number }[]
  plantilla: Ref[]
}

export interface TaxMonth {
  mes: number
  irpf_trabajo: number; irpf_pension: number; irpf_alquiler: number
  cot_trabajador: number; cot_empresa: number; iva: number; dividendos: number
  pension: number; desempleo: number; imv: number
  paga: number; recibe: number
}

export interface Escala {
  escala: number
  poblacion_adulta: number
  empresas: { clase: string; etiqueta: string; empresas: number; empleo: number }[]
  fuente: string
}

export interface Fiscal {
  mes: number
  /** adultos reales que representa cada agente */
  escala: number
  tipo_iva_efectivo: number
  /** € del mes en la simulación (multiplicar por escala·12 para € anuales de España) */
  recaudacion: { irpf: number; cotizaciones: number; iva: number; dividendos: number; sociedades: number; total: number }
  atribuido_personas: number
  tramos: { tramo: string; desde: number; hasta: number | null; personas: number; renta_media: number
    paga_media: number; recibe_media: number; paga_total: number; recibe_total: number; pct_recaudacion: number }[]
  distribucion: number[]
}

export type Metrics = Record<string, number> & {
  mes: number
  ingresos_por_tipo: Record<string, number>
  gastos_por_tipo: Record<string, number>
}

async function get<T>(path: string, params: Record<string, string | number | undefined> = {}): Promise<T> {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v))
  const r = await fetch(`/api/${path}?${q}`)
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return r.json() as Promise<T>
}

export const api = {
  runs: () => get<RunInfo[]>('runs'),
  graph: (run: string, mes?: number) => get<GraphData>('graph', { run, mes }),
  metrics: (run: string) => get<Metrics[]>('metrics', { run }),
  fiscal: (run: string, mes?: number) => get<Fiscal>('fiscal', { run, mes }),
  escala: () => get<Escala>('escala'),
  person: (run: string, id: string) => get<PersonDetail>(`person/${id.slice(1)}`, { run }),
  firm: (run: string, id: string) => get<FirmDetail>(`firm/${id.slice(1)}`, { run }),
  ministry: (run: string, id: string) => get<MinistryDetail>(`ministry/${id.slice(4)}`, { run }),
}

// ---------------------------------------------------------------- escenarios
export interface Lever {
  key: string; grupo: string; etiqueta: string; ayuda?: string; unidad: string
  tipo: string; campo: string; extra?: Record<string, unknown>; escala?: number
  defecto: number | null; nullable?: boolean; min: number; max: number; paso: number
}
export interface KpiDef { key: string; etiqueta: string; fmt: 'pct' | 'pct0' | 'mm' | 'eur' | 'int' | 'dec1' | 'dec2' | 'dec3' }
export type Action = { mes: number; tipo: string } & Record<string, unknown>
/** cuenta de la red social de la población de referencia (emisor de la difusión por redes) */
export interface SocialAccount {
  id: number; nombre: string; seguidores: number; rango: number; edad: number; region: string; intereses: string[]
}
export interface Scenario {
  id: string; nombre: string; descripcion: string; acciones: Action[]; protegido?: boolean
  simulaciones?: { semillas: number[]; desactualizadas: number; personas: number | null; runs: string[] }
}
export interface Job {
  id: string; escenario: string; estado: 'en_cola' | 'ejecutando' | 'terminado' | 'error'
  error: string | null; progreso: number; inicio: number | null; fin: number | null
  tareas: { escenario: string; semillas: number }[]
}
export interface Comparison {
  base: { id: string; nombre: string; semillas: number[] }
  escenario: { id: string; nombre: string; semillas: number[] }
  emparejado: boolean; semillas_comunes: number; meses: number; cola_meses: number
  kpis: (KpiDef & {
    base: { media: number; ic: number | null }
    escenario: { media: number; ic: number | null }
    diferencia: { media: number; ic: number | null; significativa: boolean; relativa: number | null }
    serie: { media: number[]; ic: (number | null)[] }
  })[]
}

async function send<T>(method: 'POST' | 'DELETE', path: string, body?: unknown): Promise<T> {
  const r = await fetch(`/api/${path}`, {
    method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined,
  })
  if (!r.ok) {
    let msg = await r.text()
    try { msg = JSON.parse(msg).detail ?? msg } catch { /* texto plano */ }
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
  }
  return r.json() as Promise<T>
}

export const scenariosApi = {
  levers: () => get<{ palancas: Lever[]; kpis: KpiDef[] }>('levers'),
  list: () => get<Scenario[]>('scenarios'),
  save: (s: Partial<Scenario> & { nombre: string; acciones: Action[] }) => send<Scenario>('POST', 'scenarios', s),
  remove: (id: string) => send<{ ok: boolean }>('DELETE', `scenarios/${id}`),
  simulate: (escenario: string, semillas: number) => send<Job>('POST', 'simulations', { escenario, semillas }),
  jobs: () => get<Job[]>('simulations'),
  compare: (escenario: string, base = 'base') => get<Comparison>('compare', { escenario, base }),
  accounts: (q: string, limit = 12) =>
    get<{ semilla: number; total: number; cuentas: SocialAccount[] }>('social/accounts', { q, limit }),
  deleteRuns: (runs: string[]) => send<{ borradas: string[]; bytes_liberados: number }>('POST', 'runs/delete', { runs }),
}
