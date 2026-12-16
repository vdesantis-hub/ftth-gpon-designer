import type { ChangeSet, HistoryTable } from './api'

const LABELS: Record<HistoryTable, [string, string]> = {
  nodes: ['nodo', 'nodi'],
  routes: ['tratta', 'tratte'],
  ducts: ['tubo', 'tubi'],
  cables: ['cavo', 'cavi'],
  cable_routes: ['passaggio di cavo', 'passaggi di cavi'],
  splitters: ['splitter', 'splitter'],
  links: ['alimentazione di splitter', 'alimentazioni di splitter'],
  link_fibers: ['fibra assegnata', 'fibre assegnate'],
  buildings: ['edificio', 'edifici'],
  splice_trays: ['cartella', 'cartelle'],
  splices: ['giunzione', 'giunzioni'],
  odfs: ['ODF', 'ODF'],
  odf_ports: ['porta ODF', 'porte ODF'],
  odf_patches: ['bretella', 'bretelle'],
  odf_fronts: ['fronte di porta ODF', 'fronti di porte ODF'],
  closures: ['muffola', 'muffole'],
}
// Righe di servizio: si nominano solo se la modifica non tocca altro.
const MINOR: HistoryTable[] = ['cable_routes', 'link_fibers', 'odf_ports', 'ducts']

function part(counts: Partial<Record<HistoryTable, number>> | undefined): string {
  const entries = Object.entries(counts ?? {}) as [HistoryTable, number][]
  const main = entries.filter(([t]) => !MINOR.includes(t))
  return (main.length ? main : entries).map(([t, n]) => `${n} ${LABELS[t]?.[n === 1 ? 0 : 1] ?? t}`).join(', ')
}

/** Riepilogo leggibile di una modifica: "Creati: 1 nodo · modificati: 2 tratte (ARM-001)". */
export function describeChange(cs: ChangeSet): string {
  const s = cs.summary
  const bits = [
    part(s.created) && `creati: ${part(s.created)}`,
    part(s.updated) && `modificati: ${part(s.updated)}`,
    part(s.deleted) && `cancellati: ${part(s.deleted)}`,
  ].filter(Boolean)
  const codes = [...(s.codes?.nodes ?? []), ...(s.codes?.cables ?? [])]
  let text = bits.join(' · ') || 'nessun cambiamento'
  if (codes.length) text += ` (${codes.slice(0, 6).join(', ')}${codes.length > 6 ? '…' : ''})`
  if (cs.kind === 'annulla') return `Annullata una modifica · ${text}`
  if (cs.kind === 'ripristina') return `Ripristinata una modifica · ${text}`
  return text[0].toUpperCase() + text.slice(1)
}
