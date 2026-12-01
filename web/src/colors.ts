// Paletas y modos de color del grafo. La paleta categórica es la de referencia de la
// guía de visualización (validada para daltonismo); el orden de los huecos es fijo.
import type { GNode } from './api'
import { ESTUDIOS, SITUACION, VIVIENDA, cisScale } from './format'

export type Theme = 'light' | 'dark'

export const CATEGORICAL: Record<Theme, string[]> = {
  light: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'],
  dark: ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'],
}

export const INK: Record<Theme, {
  bg: string; text: string; text2: string; surface: string; edge: string; faded: string
  other: string; firm: string; mid: string; edgeSoft: string; land: string; border: string; regionLabel: string
}> = {
  light: { bg: '#f6f6f3', text: '#191919', text2: '#666666', surface: '#ffffff', edge: '#e0e0da',
    faded: '#e4e4e0', other: '#a3a3a3', firm: '#3a3a3a', mid: '#c4c4c4', edgeSoft: 'rgba(120,120,110,0.09)',
    land: 'rgba(255,255,255,0.75)', border: '#c2c2ba', regionLabel: 'rgba(25,25,25,0.45)' },
  dark: { bg: '#121212', text: '#efefef', text2: '#9c9c9c', surface: '#1c1c1c', edge: '#2e2e2e',
    faded: '#262626', other: '#6b6b6b', firm: '#d6d6d6', mid: '#555555', edgeSoft: 'rgba(255,255,255,0.045)',
    land: 'rgba(255,255,255,0.035)', border: '#363636', regionLabel: 'rgba(239,239,239,0.42)' },
}

const SEQ: Record<Theme, string[]> = {
  light: ['#b6d5f8', '#6aabf1', '#257de0', '#1757ac', '#0e3d7e'],
  dark: ['#173f73', '#1b64be', '#338ced', '#84b9f3', '#cce3fd'],
}
// divergente rojo (negativo) ↔ gris (0) ↔ azul (positivo)
const DIV: Record<Theme, string[]> = {
  light: ['#b3261e', '#ec4647', '#f4a5a5', '#c4c4c4', '#9dc8f7', '#257de0', '#0e3d7e'],
  dark: ['#ff9a9a', '#eb6263', '#8a3838', '#555555', '#1b64be', '#338ced', '#9dc8f7'],
}

function hexToRgb(h: string): [number, number, number] {
  const n = parseInt(h.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}
function lerpStops(stops: string[], t: number): string {
  const x = Math.min(1, Math.max(0, t)) * (stops.length - 1)
  const i = Math.min(stops.length - 2, Math.floor(x))
  const f = x - i
  const a = hexToRgb(stops[i]), b = hexToRgb(stops[i + 1])
  const c = a.map((v, k) => Math.round(v + (b[k] - v) * f))
  return `#${c.map(v => v.toString(16).padStart(2, '0')).join('')}`
}

export function quantile(values: number[], q: number): number {
  if (!values.length) return 0
  const s = [...values].sort((a, b) => a - b)
  return s[Math.min(s.length - 1, Math.max(0, Math.floor(q * (s.length - 1))))]
}

export type ColorMode = 'situacion' | 'ideologia' | 'econ' | 'cult' | 'satisfaccion' | 'saldo' | 'renta' | 'edad' | 'seguidores' | 'region' | 'estudios' | 'vivienda' | 'sexo' | 'tipo'

export const COLOR_MODES: { key: ColorMode; label: string; hint: string }[] = [
  { key: 'situacion', label: 'Situación laboral', hint: 'empleado, parado, jubilado…' },
  { key: 'ideologia', label: 'Ideología', hint: 'izquierda ↔ derecha (escala del CIS)' },
  { key: 'econ', label: 'Eje económico', hint: 'redistribución ↔ mercado' },
  { key: 'cult', label: 'Eje cultural', hint: 'progresista ↔ conservador' },
  { key: 'satisfaccion', label: 'Satisfacción con el gobierno', hint: '' },
  { key: 'saldo', label: 'Riqueza', hint: 'saldo bancario (rojo = números rojos)' },
  { key: 'renta', label: 'Renta mensual', hint: 'ingresos netos del mes' },
  { key: 'edad', label: 'Edad', hint: '' },
  { key: 'seguidores', label: 'Seguidores en redes', hint: 'influencia en la red social' },
  { key: 'region', label: 'Comunidad autónoma', hint: '7 mayores + otras' },
  { key: 'estudios', label: 'Estudios', hint: '' },
  { key: 'vivienda', label: 'Vivienda', hint: '' },
  { key: 'sexo', label: 'Sexo', hint: '' },
  { key: 'tipo', label: 'Tipo de nodo', hint: 'personas, empresas, Estado' },
]

export interface Category { key: string; label: string; color: string }
export type Legend =
  | { kind: 'categorical'; title: string; categories: Category[]; attr: keyof GNode | 'tipo' }
  | { kind: 'continuous'; title: string; stops: string[]; ticks: { t: number; label: string }[] }

export interface ColorScale { color: (n: GNode) => string; legend: Legend }

const TOP_REGIONS = ['Andalucía', 'Cataluña', 'Madrid', 'C. Valenciana', 'Galicia', 'Castilla y León', 'Canarias']

function categorical(theme: Theme, title: string, attr: keyof GNode, entries: [string, string][],
  otherLabel?: string): ColorScale {
  const pal = CATEGORICAL[theme]
  const cats: Category[] = entries.map(([key, label], i) => ({ key, label, color: pal[i] }))
  if (otherLabel) cats.push({ key: '__otras', label: otherLabel, color: INK[theme].other })
  const byKey = new Map(cats.map(c => [c.key, c.color]))
  return {
    color: n => n.tipo !== 'persona' ? INK[theme].firm
      : byKey.get(String(n[attr])) ?? INK[theme].other,
    legend: { kind: 'categorical', title, categories: cats, attr },
  }
}

/** Escala de color para un modo, con dominio calculado sobre los datos visibles. */
export function makeScale(mode: ColorMode, nodes: GNode[], theme: Theme, fmt: (v: number) => string): ColorScale {
  const persons = nodes.filter(n => n.tipo === 'persona')
  const ink = INK[theme]
  switch (mode) {
    case 'situacion':
      return categorical(theme, 'Situación laboral', 'situacion',
        ['empleado', 'parado', 'jubilado', 'estudiante', 'inactivo'].map(k => [k, SITUACION[k]]))
    case 'region':
      return categorical(theme, 'Comunidad autónoma', 'region', TOP_REGIONS.map(r => [r, r]), 'Otras CCAA')
    case 'estudios':
      return categorical(theme, 'Estudios', 'estudios', Object.entries(ESTUDIOS))
    case 'vivienda':
      return categorical(theme, 'Vivienda', 'vivienda',
        ['propietario', 'alquiler', 'cedida'].map(k => [k, VIVIENDA[k]]))
    case 'sexo':
      return categorical(theme, 'Sexo', 'sexo', [['mujer', 'Mujer'], ['hombre', 'Hombre']])
    case 'tipo': {
      const pal = CATEGORICAL[theme]
      const cats = [
        { key: 'persona', label: 'Persona', color: pal[0] },
        { key: 'empresa', label: 'Empresa', color: pal[1] },
        { key: 'ministerio', label: 'Empleador público', color: pal[2] },
      ]
      const m = new Map(cats.map(c => [c.key, c.color]))
      return { color: n => m.get(n.tipo)!, legend: { kind: 'categorical', title: 'Tipo de nodo', categories: cats, attr: 'tipo' } }
    }
    case 'saldo': {
      // escala simétrica logarítmica: separa bien 0 €, 5.000 € y 500.000 €
      const vals = persons.map(n => n.saldo ?? 0)
      const hi = Math.max(1, quantile(vals, 0.97))
      const lo = Math.max(1, -quantile(vals, 0.01))
      const sl = (v: number) => Math.log10(1 + Math.abs(v) / 500)
      const t = (v: number) => v >= 0 ? 0.5 + 0.5 * sl(v) / sl(hi) : 0.5 - 0.5 * sl(v) / sl(lo)
      const stops = DIV[theme]
      return {
        color: n => n.tipo !== 'persona' ? ink.firm : lerpStops(stops, t(n.saldo ?? 0)),
        legend: { kind: 'continuous', title: 'Saldo bancario', stops, ticks: [
          { t: 0, label: fmt(-lo) }, { t: 0.5, label: '0 €' }, { t: 1, label: fmt(hi) }] },
      }
    }
    case 'ideologia':
    case 'econ':
    case 'cult': {
      // divergente: rojo = izquierda / redistribución / progresista · azul = derecha / mercado / conservador
      const stops = DIV[theme]
      const val = (n: GNode) => n.econ === undefined || n.cult === undefined ? null
        : mode === 'econ' ? n.econ : mode === 'cult' ? n.cult : (cisScale(n.econ, n.cult) - 5.5) / 4.5
      const title = mode === 'econ' ? 'Eje económico' : mode === 'cult' ? 'Eje cultural' : 'Ideología (escala 1–10 del CIS)'
      const ticks = mode === 'econ' ? ['Redistribución', 'Mixto', 'Mercado']
        : mode === 'cult' ? ['Progresista', 'Moderado', 'Conservador'] : ['Izquierda (1)', 'Centro (5,5)', 'Derecha (10)']
      return {
        color: n => { if (n.tipo !== 'persona') return ink.firm; const v = val(n); return v === null ? ink.other : lerpStops(stops, 0.5 + 0.5 * v) },
        legend: { kind: 'continuous', title, stops, ticks: ticks.map((label, i) => ({ t: i / 2, label })) },
      }
    }
    case 'satisfaccion': {
      const stops = SEQ[theme]
      return {
        color: n => n.tipo !== 'persona' ? ink.firm : n.sat === undefined ? ink.other : lerpStops(stops, n.sat),
        legend: { kind: 'continuous', title: 'Satisfacción con el gobierno', stops, ticks: [
          { t: 0, label: '0 %' }, { t: 0.5, label: '50 %' }, { t: 1, label: '100 %' }] },
      }
    }
    case 'seguidores': {
      // escala logarítmica: la mayoría tiene pocos seguidores y unos pocos, cientos
      const vals = persons.map(n => n.seguidores ?? 0)
      const hi = Math.max(2, quantile(vals, 0.99))
      const t = (v: number) => Math.log1p(v) / Math.log1p(hi)
      const stops = SEQ[theme]
      return {
        color: n => n.tipo !== 'persona' ? ink.firm : (n.seguidores ?? 0) === 0 && (n.siguiendo ?? 0) === 0 ? ink.other : lerpStops(stops, t(n.seguidores ?? 0)),
        legend: { kind: 'continuous', title: 'Seguidores en redes (gris = sin cuenta)', stops, ticks: [
          { t: 0, label: '0' }, { t: t(Math.round(Math.sqrt(hi))), label: String(Math.round(Math.sqrt(hi))) }, { t: 1, label: `${Math.round(hi)}+` }] },
      }
    }
    case 'renta':
    case 'edad': {
      const vals = persons.map(n => (mode === 'renta' ? n.renta : n.edad) ?? 0)
      const lo = quantile(vals, 0.02), hi = Math.max(lo + 1, quantile(vals, 0.98))
      const stops = SEQ[theme]
      const f = mode === 'renta' ? fmt : (v: number) => `${Math.round(v)} años`
      return {
        color: n => n.tipo !== 'persona' ? ink.firm
          : lerpStops(stops, (((mode === 'renta' ? n.renta : n.edad) ?? 0) - lo) / (hi - lo)),
        legend: { kind: 'continuous', title: mode === 'renta' ? 'Renta neta mensual' : 'Edad', stops,
          ticks: [{ t: 0, label: f(lo) }, { t: 0.5, label: f((lo + hi) / 2) }, { t: 1, label: f(hi) }] },
      }
    }
  }
}

/** color de una posición ideológica (−1…+1) con la paleta divergente */
export const ideologyColor = (v: number, theme: Theme) => lerpStops(DIV[theme], 0.5 + 0.5 * Math.max(-1, Math.min(1, v)))

export const EDGE_TYPES = [
  { key: 'trabajo', label: 'Trabajo' },
  { key: 'familia', label: 'Familia' },
  { key: 'amistad', label: 'Amistad' },
  { key: 'alquiler', label: 'Alquiler' },
  { key: 'propiedad', label: 'Propiedad de empresa' },
  { key: 'red_social', label: 'Red social (sigue a)' },
] as const

export const edgeColor = (tipo: string, theme: Theme) => {
  const i = EDGE_TYPES.findIndex(e => e.key === tipo)
  return CATEGORICAL[theme][i < 0 ? 7 : i]
}
