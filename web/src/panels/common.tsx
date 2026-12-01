import { Building2, Landmark, User } from 'lucide-react'

export function EntityIcon({ id, size = 14 }: { id: string; size?: number }) {
  if (id.startsWith('GOV')) return <Landmark size={size} />
  if (id.startsWith('F')) return <Building2 size={size} />
  return <User size={size} />
}

/** Enlace a otro nodo del grafo (persona, empresa o empleador público). */
export function EntityLink({ id, name, onSelect }: { id: string | null; name: string | null; onSelect: (id: string) => void }) {
  if (!id) return <span className="muted">—</span>
  if (id === 'GOV') return <span className="entity static"><Landmark size={13} />Estado</span>
  return (
    <button className="entity" onClick={() => onSelect(id)} title={id}>
      <EntityIcon id={id} size={13} />
      <span>{name ?? id}</span>
    </button>
  )
}
