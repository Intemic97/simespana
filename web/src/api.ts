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
  // empresa / ministerio
  sector?: string
  empleados?: number
  ventas?: number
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
  recientes: { mes: number; tipo: string; sentido: 'entrada' | 'salida'; con: string; con_nombre: string; importe: number }[]
}

export interface FirmDetail {
  id: string
  nombre: string
  sector: string
  region: string
  creada_mes: number
  propietario: Ref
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
  person: (run: string, id: string) => get<PersonDetail>(`person/${id.slice(1)}`, { run }),
  firm: (run: string, id: string) => get<FirmDetail>(`firm/${id.slice(1)}`, { run }),
  ministry: (run: string, id: string) => get<MinistryDetail>(`ministry/${id.slice(4)}`, { run }),
}
