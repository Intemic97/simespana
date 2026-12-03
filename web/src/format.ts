const eur0 = new Intl.NumberFormat('es-ES', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 })
const num0 = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 0 })
const num1 = new Intl.NumberFormat('es-ES', { maximumFractionDigits: 1, minimumFractionDigits: 1 })

export const eur = (v: number) => eur0.format(v)
export const int = (v: number) => num0.format(v)
export const pct = (v: number, d = 1) => `${(v * 100).toFixed(d).replace('.', ',')} %`
export const dec = (v: number) => num1.format(v)

/** 1.234.567 € → 1,2 M€ */
export function eurShort(v: number): string {
  const a = Math.abs(v)
  if (a >= 1e6) return `${dec(v / 1e6)} M€`
  if (a >= 1e4) return `${int(v / 1e3)} k€`
  return eur(v)
}

export function bytes(b: number): string {
  if (b >= 1e9) return `${dec(b / 1e9)} GB`
  if (b >= 1e6) return `${int(b / 1e6)} MB`
  return `${int(b / 1e3)} kB`
}

/** escala de autoubicación del CIS (1 = extrema izquierda, 10 = extrema derecha) */
export const cisScale = (econ: number, cult: number) => Math.min(10, Math.max(1, 5.5 + 4.5 * (0.5 * econ + 0.5 * cult)))

export function ideologyLabel(cis: number): string {
  if (cis < 2.5) return 'Extrema izquierda'
  if (cis < 4.25) return 'Izquierda'
  if (cis < 5) return 'Centro-izquierda'
  if (cis < 6) return 'Centro'
  if (cis < 6.75) return 'Centro-derecha'
  if (cis < 8.5) return 'Derecha'
  return 'Extrema derecha'
}
export const econLabel = (v: number) => v < -0.5 ? 'muy redistributivo' : v < -0.15 ? 'redistributivo' : v <= 0.15 ? 'mixto' : v <= 0.5 ? 'liberal' : 'muy liberal'
export const cultLabel = (v: number) => v < -0.5 ? 'muy progresista' : v < -0.15 ? 'progresista' : v <= 0.15 ? 'moderado' : v <= 0.5 ? 'conservador' : 'muy conservador'

export const mesLabel = (m: number) => `mes ${m}`

export const SITUACION: Record<string, string> = {
  empleado: 'Empleado', parado: 'Parado', jubilado: 'Jubilado',
  estudiante: 'Estudiante', inactivo: 'Inactivo', fallecido: 'Fallecido',
}
export const ESTUDIOS: Record<string, string> = { basica: 'Básicos', media: 'Medios', superior: 'Superiores' }
export const VIVIENDA: Record<string, string> = {
  propietario: 'Propietario', alquiler: 'Alquiler', cedida: 'Cedida (familia)', ninguna: '—',
}
export const SECTOR: Record<string, string> = {
  alimentacion: 'Alimentación', comercio: 'Comercio', hosteleria: 'Hostelería', transporte: 'Transporte',
  servicios: 'Servicios', industria: 'Industria', construccion: 'Construcción', inmobiliaria: 'Inmobiliaria (gran tenedor)',
}
export const RELACION: Record<string, string> = {
  familia: 'Familia', amistad: 'Amistad', casero: 'Casero', inquilino: 'Inquilino',
  trabaja_en: 'Trabaja en', propietario_de: 'Propietario de',
  sigue_a: 'Red social · sigue a', seguidor: 'Red social · le siguen',
}
export const EVENTO: Record<string, string> = {
  contratacion: 'Contratación', despido: 'Despido', despido_cierre: 'Despido por cierre',
  jubilacion: 'Jubilación', fallecimiento: 'Fallecimiento', baja_por_fallecimiento: 'Baja por fallecimiento',
  mayoria_de_edad: 'Cumple 18 años', entra_mercado_laboral: 'Busca su primer empleo',
  apertura_empresa: 'Apertura de empresa', cierre_empresa: 'Cierre de empresa',
  cambio_propietario: 'Cambio de propietario', actualizacion_anual: 'Actualización anual',
  impago_alquiler: 'Deja de pagar el alquiler', desahucio: 'Desahucio', nuevo_alquiler: 'Alquila un piso',
  difusion_redes: 'Difunde una campaña en redes', politica: 'Cambio de política',
  fin_contrato: 'El propietario no renueva el alquiler', piso_retirado: 'Retira un piso del alquiler',
  piso_vuelve_al_mercado: 'Vuelve a alquilar un piso',
}
export const TRANSACCION: Record<string, string> = {
  nomina: 'Nómina', alquiler: 'Alquiler', consumo: 'Consumo', pension: 'Pensión',
  prestacion_paro: 'Prestación por desempleo', subsidio_paro: 'Subsidio por desempleo',
  ingreso_minimo_vital: 'Ingreso mínimo vital', retenciones_y_cotizaciones: 'IRPF y cotizaciones',
  irpf_alquiler: 'IRPF del alquiler', dividendo: 'Dividendo', impuesto_dividendos: 'Impuesto sobre dividendos',
  herencia: 'Herencia', deuda_heredada: 'Deuda heredada', ayuda_familiar: 'Ayuda familiar',
  capital_inicial: 'Capital inicial', compra_publica: 'Compra pública', iva: 'IVA',
  impuesto_sociedades: 'Impuesto de Sociedades',
  irpf_nomina: 'IRPF retenido en nómina', cotizacion_trabajador: 'Cotización a la Seguridad Social',
  irpf_pension: 'IRPF de la pensión', iva_estimado: 'IVA de sus compras',
  alquiler_atrasado: 'Alquiler atrasado (devolución)', gastos_vivienda: 'Gastos del piso (IBI, comunidad, mantenimiento)',
}

/** miles de millones de € con un decimal si hace falta: 1.234 mm € / 8,8 mm € */
export const mm = (v: number) => `${Math.abs(v) >= 100 ? int(v) : dec(v)} mm €`
export const CLASE_EMPRESA: Record<string, string> = {
  autonomo: 'Autónomo', micro: 'Microempresa', pequena: 'Pequeña empresa', mediana: 'Mediana empresa', grande: 'Gran empresa',
  gran_tenedor: 'Gran tenedor de vivienda',
}

export const label = (dict: Record<string, string>, k: string | null | undefined) =>
  k ? dict[k] ?? k.replaceAll('_', ' ') : '—'

/** Texto de un evento visto desde la contraparte (p. ej. la empresa que contrata). */
const EVENTO_CONTRAPARTE: Record<string, string> = {
  fallecimiento: 'Hereda de', apertura_empresa: 'Abre la empresa', cierre_empresa: 'Cierra su empresa',
  cambio_propietario: 'Hereda la empresa', contratacion: 'Contrata a', despido: 'Despide a',
  despido_cierre: 'Despido por cierre', baja_por_fallecimiento: 'Fallece un empleado', jubilacion: 'Se jubila',
  impago_alquiler: 'Su inquilino deja de pagar', desahucio: 'Desahucia a', nuevo_alquiler: 'Nuevo inquilino',
  fin_contrato: 'No renueva el contrato a',
}
const EVENTO_EMPRESA: Record<string, string> = {
  apertura_empresa: 'Apertura · propietario', cierre_empresa: 'Cierre · propietario',
  cambio_propietario: 'Nuevo propietario',
}
export function eventLabel(tipo: string, rol: string | undefined, sujetoEsEmpresa = false): string {
  if (rol === 'contraparte') return EVENTO_CONTRAPARTE[tipo] ?? label(EVENTO, tipo)
  if (sujetoEsEmpresa) return EVENTO_EMPRESA[tipo] ?? label(EVENTO, tipo)
  if (tipo === 'fallecimiento') return 'Fallece · herencia para'
  if (tipo === 'jubilacion') return 'Jubilación'
  return label(EVENTO, tipo)
}
