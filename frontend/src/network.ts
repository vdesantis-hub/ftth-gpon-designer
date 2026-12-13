import type { Feature, FeatureCollection, LineString, Point } from 'geojson'

export const NODE_KINDS = ['pop', 'armadio', 'muffola', 'pte', 'pozzetto', 'palo'] as const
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
}

export const NODE_COLORS: Record<NodeKind, string> = {
  pop: '#7048e8',
  armadio: '#1c7ed6',
  muffola: '#0ca678',
  pte: '#f59f00',
  pozzetto: '#495057',
  palo: '#868e96',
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
  attributes: Record<string, unknown>
}

export interface RouteProps {
  id: number
  laying: LayingType
  depth_cm: number | null
  notes: string | null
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

/** Strumento attivo sulla mappa. */
export type Tool = { type: 'select' } | { type: 'node'; kind: NodeKind } | { type: 'route'; laying: LayingType }

export type Selection = { type: 'node'; id: number } | { type: 'route'; id: number } | null

export const formatMeters = (m: number) =>
  m >= 1000 ? `${(m / 1000).toLocaleString('it-IT', { maximumFractionDigits: 2 })} km` : `${Math.round(m).toLocaleString('it-IT')} m`
