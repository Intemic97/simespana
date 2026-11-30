// Geografía para el modo «mapa»: contornos simplificados de las comunidades autónomas
// (x = lon·0,78, y = lat; Canarias desplazada como recuadro) y colocación de cada nodo
// dentro del contorno de su comunidad, de forma determinista a partir de su id.
import ccaa from './data/ccaa.json'

type Ring = [number, number][]
export const REGIONS = (ccaa as unknown as { regiones: Record<string, Ring[]> }).regiones

function ringArea(r: Ring): number {
  let a = 0
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) a += (r[j][0] + r[i][0]) * (r[j][1] - r[i][1])
  return Math.abs(a / 2)
}

function ringCentroid(r: Ring): [number, number] {
  let a = 0, cx = 0, cy = 0
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const f = r[j][0] * r[i][1] - r[i][0] * r[j][1]
    a += f; cx += (r[j][0] + r[i][0]) * f; cy += (r[j][1] + r[i][1]) * f
  }
  return a ? [cx / (3 * a), cy / (3 * a)] : r[0]
}

function inRing(x: number, y: number, r: Ring): boolean {
  let inside = false
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const [xi, yi] = r[i], [xj, yj] = r[j]
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

interface RegionGeo { rings: Ring[]; areas: number[]; total: number; bbox: number[][]; label: [number, number] }

export const REGION_GEO: Record<string, RegionGeo> = Object.fromEntries(
  Object.entries(REGIONS).map(([name, rings]) => {
    const areas = rings.map(ringArea)
    const biggest = rings[areas.indexOf(Math.max(...areas))]
    return [name, {
      rings, areas, total: areas.reduce((a, b) => a + b, 0),
      bbox: rings.map(r => [Math.min(...r.map(p => p[0])), Math.min(...r.map(p => p[1])),
        Math.max(...r.map(p => p[0])), Math.max(...r.map(p => p[1]))]),
      label: ringCentroid(biggest),
    }]
  }),
)

/** Generador pseudoaleatorio determinista (mulberry32) sembrado con el id del nodo. */
function rng(id: string) {
  let h = 2166136261
  for (let i = 0; i < id.length; i++) h = Math.imul(h ^ id.charCodeAt(i), 16777619)
  let a = h >>> 0
  return () => {
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Punto dentro de la comunidad `region` (las islas, en proporción a su superficie). */
export function geoPosition(id: string, region: string | undefined): { x: number; y: number } {
  const g = REGION_GEO[region ?? 'Madrid'] ?? REGION_GEO['Madrid']
  const r = rng(id)
  let k = 0
  for (let u = r() * g.total; k < g.areas.length - 1 && u > g.areas[k]; k++) u -= g.areas[k]
  const [x0, y0, x1, y1] = g.bbox[k]
  for (let tries = 0; tries < 60; tries++) {
    const x = x0 + r() * (x1 - x0), y = y0 + r() * (y1 - y0)
    if (inRing(x, y, g.rings[k])) return { x, y }
  }
  return { x: g.label[0], y: g.label[1] }
}
