import type { Feature, FeatureCollection, LineString, Point } from 'geojson'

export const NODE_KINDS = ['pop', 'armadio', 'muffola', 'pte', 'pozzetto', 'palo', 'ont'] as const
export type NodeKind = (typeof NODE_KINDS)[number]

export const LAYING_TYPES = ['scavo', 'minitrincea', 'aereo', 'esistente'] as const
export type LayingType = (typeof LAYING_TYPES)[number]

export const NODE_LABELS: Record<NodeKind, string> = {
  pop: 'POP / OLT',
  armadio: 'Armadio',
  muffola: 'Muffola',
  pte: 'PTE',
  pozzetto: 'Pozzetto',
  palo: 'Palo',
  ont: 'ONT cliente',
}

export type ElementStatus = 'progetto' | 'in_costruzione' | 'in_esercizio' | 'guasto' | 'dismesso'
export const ELEMENT_STATUSES: ElementStatus[] = ['progetto', 'in_costruzione', 'in_esercizio', 'guasto', 'dismesso']
export const STATUS_LABELS: Record<ElementStatus, string> = {
  progetto: 'In progetto',
  in_costruzione: 'In costruzione',
  in_esercizio: 'In esercizio',
  guasto: 'Guasto',
  dismesso: 'Dismesso',
}
export const STATUS_COLORS: Record<ElementStatus, string> = {
  progetto: '#4dabf7',
  in_costruzione: '#f59f00',
  in_esercizio: '#2f9e44',
  guasto: '#e03131',
  dismesso: '#adb5bd',
}

export const NODE_COLORS: Record<NodeKind, string> = {
  pop: '#7048e8',
  armadio: '#1c7ed6',
  muffola: '#0ca678',
  pte: '#f59f00',
  pozzetto: '#495057',
  palo: '#868e96',
  ont: '#d6336c',
}

export const LAYING_LABELS: Record<LayingType, string> = {
  scavo: 'Scavo tradizionale',
  minitrincea: 'Minitrincea',
  aereo: 'Aereo',
  esistente: 'Infrastruttura esistente',
}

export const LAYING_COLORS: Record<LayingType, string> = {
  scavo: '#c92a2a',
  minitrincea: '#e8590c',
  aereo: '#2b8a3e',
  esistente: '#5c7cfa',
}

export interface Duct {
  id?: number
  kind: 'tubo' | 'minitubo'
  diameter_mm: number
  color: string | null
  quantity: number
}

export interface NodeProps {
  id: number
  kind: NodeKind
  code: string | null
  notes: string | null
  status: ElementStatus
  attributes: Record<string, unknown>
  /** Muffole messe dentro il nodo (pozzetto, palo...). */
  closures?: number
}

export interface RouteProps {
  id: number
  laying: LayingType
  depth_cm: number | null
  notes: string | null
  status: ElementStatus
  length_m: number
  start_node_id: number | null
  end_node_id: number | null
  ducts: Duct[]
}

export type NodeFeature = Feature<Point, NodeProps>
export type RouteFeature = Feature<LineString, RouteProps>

export interface Network {
  nodes: FeatureCollection<Point, NodeProps>
  routes: FeatureCollection<LineString, RouteProps>
}

export interface NetworkSummary {
  nodes: Record<NodeKind, number>
  routes: { laying: LayingType; routes: number; length_m: number }[]
  ducts: { kind: string; diameter_mm: number; length_m: number }[]
  total_route_length_m: number
}

export type Coordinate = [number, number]

export interface CableProps {
  id: number
  code: string
  fiber_count: number
  used_fibers: number
  cable_type: string
  slack_m: number
  length_m: number
  start_node_id: number
  end_node_id: number
  start_code: string | null
  end_code: string | null
  notes: string | null
  status: ElementStatus
  fibers_per_tube: number
  custom_tube_colors: boolean
  tubes: CableTube[]
  route_ids: number[]
}

export interface CableTube {
  tube: number
  color: string
  hex: string
  first: number
  last: number
}

export type CableFeature = Feature<LineString, CableProps>
export type Cables = FeatureCollection<LineString, CableProps>

export const FIBER_COUNTS = [12, 24, 48, 96, 144] as const

/** Cavi drop verso l'utente, da 1 o 2 fibre. */
export const DROP_COUNTS = [1, 2] as const
export const isDrop = (fibers: number) => fibers <= 2

export const cableName = (fibers: number) =>
  isDrop(fibers) ? `Cavo drop da ${fibers} ${fibers === 1 ? 'fibra' : 'fibre'}` : `Cavo da ${fibers} fibre`

export interface SplitterInfo {
  id: number
  node_id: number
  node_code: string | null
  ratio: number
  level: number
  loss_db: number
  source:
    | { olt: { node_id: number; port: number; node_code: string | null } }
    | { splitter: { splitter_id: number; output: number; node_code: string | null; ratio: number } }
    | null
  used_outputs: number[]
  fibers: { cable_code: string; fiber: number; from_code: string | null; to_code: string | null }[]
}

export interface OltPorts {
  node_id: number
  node_code: string | null
  ports: number
  used: Record<string, number>
}

export type PathStep =
  | { type: 'olt'; node_code: string | null; port: number }
  | { type: 'fiber'; cable_code: string; fiber: number; from_code: string | null; to_code: string | null; length_m: number }
  | { type: 'splice'; node_code: string | null }
  | { type: 'splitter'; node_code: string | null; ratio: number; level: number; loss_db: number; output: number | null }
  | { type: 'drop'; pte_code: string | null; length_m: number | null; cable_code?: string; ont_code?: string }
  | { type: 'building'; address: string | null; units: number }

export interface OpticalPath {
  building_id: number
  address: string | null
  units: number
  pte_code: string | null
  drop_length_m: number | null
  ont_code: string | null
  steps: PathStep[]
  fiber_length_m: number
  total_length_m: number
  splices: number
  splitter_loss_db: number
  olt: { node_code: string | null; port: number } | null
  complete: boolean
  problems: string[]
  budget?: Budget
}

/** Strumento attivo sulla mappa. */
export type Tool =
  | { type: 'select' }
  | { type: 'node'; kind: NodeKind }
  | { type: 'route'; laying: LayingType }
  | { type: 'cable'; fiberCount: number }
  | { type: 'area'; purpose?: 'delete' | 'status' }
  | { type: 'measure' }

export type Selection =
  | { type: 'node'; id: number }
  | { type: 'route'; id: number }
  | { type: 'cable'; id: number }
  | { type: 'building'; id: number }
  | null

export const formatMeters = (m: number) =>
  m >= 1000 ? `${(m / 1000).toLocaleString('it-IT', { maximumFractionDigits: 2 })} km` : `${Math.round(m).toLocaleString('it-IT')} m`

export interface DesignRules {
  olt_class: string
  budget_db: number
  fiber_db_per_km: number
  splice_db: number
  connector_db: number
  fixed_connectors: number
  connectors_per_splitter: number
  margin_db: number
  max_ratio_per_pon: number
  max_drop_m: number
  ont_radius_m: number
  level1_ratio: number
  level2_ratio: number
  cable_fill_warning: number
}

export type BudgetStatus = 'ok' | 'fuori budget' | 'incompleto'

export interface Budget {
  fiber_db: number
  splices_db: number
  connectors_db: number
  splitters_db: number
  margin_db: number
  connectors: number
  total_db: number
  budget_db: number
  reserve_db: number
  status: BudgetStatus
}

export interface BudgetReport {
  summary: { ok: number; fuori_budget: number; incompleti: number }
  rows: ({ building_id: number; address: string | null; units: number; pte_code: string | null } & Budget)[]
}

export interface Issue {
  severity: 'errore' | 'avviso'
  code: string
  message: string
  target: { type: 'node' | 'route' | 'cable' | 'building'; id: number } | null
  coordinates: Coordinate | null
}

export interface Checks {
  errors: number
  warnings: number
  issues: Issue[]
}

export const BUDGET_COLORS: Record<BudgetStatus | 'non assegnato', string> = {
  ok: '#2f9e44',
  'fuori budget': '#e03131',
  incompleto: '#f08c00',
  'non assegnato': '#adb5bd',
}

export const formatDb = (v: number) => `${v.toLocaleString('it-IT', { maximumFractionDigits: 2 })} dB`

/** Lunghezza in metri di una spezzata in gradi (formula dell'emisenoverso). */
export function pathLength(coords: Coordinate[]): number {
  let total = 0
  for (let i = 1; i < coords.length; i++) total += distanceM(coords[i - 1], coords[i])
  return total
}

export function distanceM(a: Coordinate, b: Coordinate): number {
  const R = 6371008.8
  const rad = Math.PI / 180
  const dLat = (b[1] - a[1]) * rad
  const dLon = (b[0] - a[0]) * rad
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(h))
}
