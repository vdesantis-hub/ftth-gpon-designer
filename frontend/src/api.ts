export interface User {
  id: number
  email: string
  name: string
  is_admin: boolean
}

export interface Project {
  id: number
  name: string
  municipality: string | null
  status: string
  created_at: string
  updated_at: string
  building_count: number
  unit_count: number
  bbox: [number, number, number, number] | null
}

export interface ImportResult {
  imported: number
  skipped: number
  source_crs: string | null
  fields: string[]
  warnings: string[]
}

export interface BuildingProperties {
  id: number
  address: string | null
  house_number: string | null
  units: number
  kind: string | null
  pte_node_id: number | null
  drop_length_m: number | null
}

import type { FeatureCollection } from 'geojson'
import type {
  BudgetReport,
  CableFeature,
  Checks,
  DesignRules,
  Cables,
  Coordinate,
  Duct,
  LayingType,
  Network,
  NetworkSummary,
  NodeFeature,
  NodeKind,
  OltPorts,
  OpticalPath,
  RouteFeature,
  SplitterInfo,
} from './network'
export type { FeatureCollection }

const TOKEN_KEY = 'ftth.token'

export const tokenStore = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (token: string) => localStorage.setItem(TOKEN_KEY, token),
  clear: () => localStorage.removeItem(TOKEN_KEY),
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData) && !(init.body instanceof URLSearchParams)) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await fetch(`/api${path}`, { ...init, headers })
  if (res.status === 401 && token) {
    tokenStore.clear()
    window.dispatchEvent(new Event('ftth:logout'))
  }
  if (!res.ok) {
    let message = `Errore ${res.status}`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* risposta senza JSON */
    }
    throw new ApiError(res.status, message)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string }>('/auth/token', {
      method: 'POST',
      body: new URLSearchParams({ username: email, password }),
    }),
  me: () => request<User>('/auth/me'),

  listProjects: () => request<Project[]>('/projects'),
  getProject: (id: number) => request<Project>(`/projects/${id}`),
  createProject: (name: string, municipality: string | null) =>
    request<Project>('/projects', { method: 'POST', body: JSON.stringify({ name, municipality }) }),
  deleteProject: (id: number) => request<void>(`/projects/${id}`, { method: 'DELETE' }),

  buildings: (projectId: number) => request<FeatureCollection>(`/projects/${projectId}/buildings`),
  footprints: (projectId: number) => request<FeatureCollection>(`/projects/${projectId}/buildings/footprints`),
  importBuildings: (projectId: number, form: FormData) =>
    request<ImportResult>(`/projects/${projectId}/buildings/import`, { method: 'POST', body: form }),

  network: (projectId: number) => request<Network>(`/projects/${projectId}/network`),
  networkSummary: (projectId: number) => request<NetworkSummary>(`/projects/${projectId}/network/summary`),
  createNode: (projectId: number, kind: NodeKind, coordinates: Coordinate) =>
    request<NodeFeature>(`/projects/${projectId}/nodes`, { method: 'POST', body: JSON.stringify({ kind, coordinates }) }),
  updateNode: (
    projectId: number,
    nodeId: number,
    changes: { coordinates?: Coordinate; code?: string | null; notes?: string | null; attributes?: Record<string, unknown> },
  ) => request<NodeFeature>(`/projects/${projectId}/nodes/${nodeId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteNode: (projectId: number, nodeId: number) =>
    request<void>(`/projects/${projectId}/nodes/${nodeId}`, { method: 'DELETE' }),
  createRoute: (projectId: number, laying: LayingType, coordinates: Coordinate[]) =>
    request<RouteFeature>(`/projects/${projectId}/routes`, {
      method: 'POST',
      body: JSON.stringify({ laying, coordinates }),
    }),
  updateRoute: (
    projectId: number,
    routeId: number,
    changes: { laying?: LayingType; depth_cm?: number | null; notes?: string | null; ducts?: Duct[]; coordinates?: Coordinate[] },
  ) =>
    request<RouteFeature>(`/projects/${projectId}/routes/${routeId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteRoute: (projectId: number, routeId: number) =>
    request<void>(`/projects/${projectId}/routes/${routeId}`, { method: 'DELETE' }),

  cables: (projectId: number) => request<Cables>(`/projects/${projectId}/cables`),
  createCable: (projectId: number, startNodeId: number, endNodeId: number, fiberCount: number) =>
    request<CableFeature>(`/projects/${projectId}/cables`, {
      method: 'POST',
      body: JSON.stringify({ start_node_id: startNodeId, end_node_id: endNodeId, fiber_count: fiberCount }),
    }),
  updateCable: (
    projectId: number,
    cableId: number,
    changes: { code?: string; fiber_count?: number; cable_type?: string; slack_m?: number; notes?: string | null },
  ) => request<CableFeature>(`/projects/${projectId}/cables/${cableId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteCable: (projectId: number, cableId: number) =>
    request<void>(`/projects/${projectId}/cables/${cableId}`, { method: 'DELETE' }),

  splitters: (projectId: number) => request<SplitterInfo[]>(`/projects/${projectId}/splitters`),
  oltPorts: (projectId: number) => request<OltPorts[]>(`/projects/${projectId}/olt-ports`),
  createSplitter: (projectId: number, nodeId: number, ratio: number) =>
    request<SplitterInfo>(`/projects/${projectId}/nodes/${nodeId}/splitters`, { method: 'POST', body: JSON.stringify({ ratio }) }),
  deleteSplitter: (projectId: number, splitterId: number) =>
    request<void>(`/projects/${projectId}/splitters/${splitterId}`, { method: 'DELETE' }),
  setSplitterInput: (
    projectId: number,
    splitterId: number,
    source: { olt: { node_id: number; port: number } } | { splitter: { splitter_id: number; output: number } },
  ) =>
    request<SplitterInfo>(`/projects/${projectId}/splitters/${splitterId}/input`, { method: 'PUT', body: JSON.stringify(source) }),
  clearSplitterInput: (projectId: number, splitterId: number) =>
    request<void>(`/projects/${projectId}/splitters/${splitterId}/input`, { method: 'DELETE' }),

  assignBuildings: (projectId: number, maxDistance: number, replace: boolean) =>
    request<{ assigned: number; unassigned: number; warnings: string[] }>(`/projects/${projectId}/buildings/assign-pte`, {
      method: 'POST',
      body: JSON.stringify({ max_distance_m: maxDistance, replace }),
    }),
  opticalPath: (projectId: number, buildingId: number) =>
    request<OpticalPath>(`/projects/${projectId}/buildings/${buildingId}/optical-path`),

  rules: (projectId: number) => request<DesignRules>(`/projects/${projectId}/rules`),
  saveRules: (projectId: number, rules: DesignRules) =>
    request<DesignRules>(`/projects/${projectId}/rules`, { method: 'PUT', body: JSON.stringify(rules) }),
  budget: (projectId: number) => request<BudgetReport>(`/projects/${projectId}/budget`),
  checks: (projectId: number) => request<Checks>(`/projects/${projectId}/checks`),
  downloadBom: (projectId: number) => download(`/api/projects/${projectId}/bom.xlsx`, 'distinta.xlsx'),
  exportProject: (projectId: number, format: ExportFormat, background: PdfBackground = 'mappa') =>
    download(`/api/projects/${projectId}/export/${format}?sfondo=${background}`, `progetto.${format}`),
  splicePlan: (projectId: number, nodeId: number) => request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/splices`),
  addTray: (projectId: number, nodeId: number, capacity: TrayCapacity) =>
    request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/trays`, { method: 'POST', body: JSON.stringify({ capacity }) }),
  updateTray: (projectId: number, trayId: number, capacity: TrayCapacity) =>
    request<SplicePlan>(`/projects/${projectId}/splice-trays/${trayId}`, { method: 'PATCH', body: JSON.stringify({ capacity }) }),
  deleteTray: (projectId: number, trayId: number) =>
    request<SplicePlan>(`/projects/${projectId}/splice-trays/${trayId}`, { method: 'DELETE' }),
  addSplice: (projectId: number, nodeId: number, body: NewSplice) =>
    request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/splices`, { method: 'POST', body: JSON.stringify(body) }),
  moveSplice: (projectId: number, spliceId: number, body: { tray_id: number | null; position?: number | null; notes?: string | null }) =>
    request<SplicePlan>(`/projects/${projectId}/splices/${spliceId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteSplice: (projectId: number, spliceId: number) =>
    request<SplicePlan>(`/projects/${projectId}/splices/${spliceId}`, { method: 'DELETE' }),
  downloadSplices: (projectId: number, nodeId: number) =>
    download(`/api/projects/${projectId}/nodes/${nodeId}/splices.xlsx`, 'giunzioni.xlsx'),
  documentation: (projectId: number, body: DocRequest) =>
    download(`/api/projects/${projectId}/documentazione`, `documentazione.${body.formato}`, body),
  mapOptions: () => request<{ google: boolean }>('/maps/options'),
  googleAttribution: (style: GoogleStyle, zoom: number, north: number, south: number, east: number, west: number) =>
    request<{ copyright: string }>(`/maps/google/attribution?${new URLSearchParams({ style, zoom: String(zoom), north: String(north), south: String(south), east: String(east), west: String(west) })}`),
  wfsServers: () => request<WfsServer[]>('/wfs/servers'),
  wfsLayers: (serverId: number) => request<WfsLayer[]>(`/wfs/servers/${serverId}/layers`),
  wfsDownload: (projectId: number, body: WfsDownload) =>
    request<WfsDownloadResult>(`/projects/${projectId}/wfs-download`, { method: 'POST', body: JSON.stringify(body) }),
  referenceLayers: (projectId: number) => request<ReferenceLayer[]>(`/projects/${projectId}/reference-layers`),
  updateReferenceLayer: (projectId: number, id: number, changes: { name?: string; color?: string; visible?: boolean }) =>
    request<ReferenceLayer>(`/projects/${projectId}/reference-layers/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteReferenceLayer: (projectId: number, id: number) =>
    request<void>(`/projects/${projectId}/reference-layers/${id}`, { method: 'DELETE' }),
  exportOptions: (projectId: number) => request<{ backgrounds: PdfBackground[] }>(`/projects/${projectId}/export-options`),
}

export type ExportFormat = 'pdf' | 'dxf' | 'gpkg' | 'shp' | 'kml' | 'geojson'
export type PdfBackground = 'mappa' | 'google' | 'google_ibrido' | 'ortofoto' | 'nessuno'
export type GoogleStyle = 'satellite' | 'ibrido'

async function download(path: string, fallbackName: string, body?: unknown) {
  const headers: Record<string, string> = { Authorization: `Bearer ${tokenStore.get() ?? ''}` }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(path, body === undefined ? { headers } : { method: 'POST', headers, body: JSON.stringify(body) })
  if (!res.ok) {
    let message = `Errore ${res.status} nello scaricamento`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') message = data.detail
    } catch {
      /* risposta senza JSON */
    }
    throw new ApiError(res.status, message)
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') ?? '')?.[1] ?? fallbackName
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

export type TrayCapacity = 6 | 12 | 24

export interface FiberInfo {
  fiber: number
  tube: number
  color: string
  hex: string
  tube_color: string
  tube_hex: string
}

export interface SpliceEnd extends FiberInfo {
  cable_id: number
  cable_code: string
  toward: string | null
}

export interface SpliceInfo {
  id: number
  tray_id: number | null
  tray_number: number | null
  position: number | null
  kind: 'auto' | 'manuale'
  notes: string | null
  a: SpliceEnd
  b: SpliceEnd
}

export interface SplicePlan {
  node_id: number
  node_code: string | null
  trays: { id: number; number: number; capacity: TrayCapacity; used: number }[]
  splices: SpliceInfo[]
  cables: {
    id: number
    code: string
    fiber_count: number
    toward: string | null
    fibers: (FiberInfo & { status: 'libera' | 'giuntata' | 'splitter' | 'percorso' })[]
  }[]
  conflicts: { message: string; splice_id: number }[]
}

export interface NewSplice {
  a: { cable_id: number; fiber: number }
  b: { cable_id: number; fiber: number }
  tray_id?: number | null
  notes?: string | null
}

export type DocSection = 'tavola' | 'distinta' | 'edifici' | 'giunzioni' | 'controlli'

export interface DocHeader {
  azienda: string
  titolo: string
  sottotitolo: string
  redatto_da: string
  revisione: string
  note: string
  logo: string | null
}

export interface DocRequest {
  area: { type: 'Polygon'; coordinates: [number, number][][] } | null
  header: DocHeader
  sections: DocSection[]
  sfondo: PdfBackground
  formato: 'pdf' | 'zip'
}

export interface WfsServer {
  id: number
  name: string
  url: string
}

export interface WfsLayer {
  name: string
  title: string
  crs: string | null
}

export interface WfsDownload {
  server_id: number
  typename: string
  title?: string
  /** ovest, sud, est, nord in WGS84 */
  bbox: [number, number, number, number]
  target: 'riferimento' | 'edifici'
  default_units?: number
  replace?: boolean
}

export interface ReferenceLayer {
  id: number
  name: string
  source: string
  typename: string
  color: string
  visible: boolean
  feature_count: number
  data?: import('geojson').FeatureCollection
}

export type WfsDownloadResult =
  | { target: 'riferimento'; layer: ReferenceLayer; warning: string | null }
  | { target: 'edifici'; result: ImportResult }
