export type Role = 'amministratore' | 'progettista' | 'tecnico' | 'consultazione'
export type Permission = 'lettura' | 'giunzioni' | 'disegno' | 'utenti'

export interface User {
  id: number
  email: string
  name: string
  role: Role
  role_label: string
  is_admin: boolean
  permissions: Permission[]
  must_change_password: boolean
  totp_enabled: boolean
}

export interface AdminUser extends User {
  active: boolean
  locked: boolean
  last_login_at: string | null
  created_at: string
  recovery_codes_left: number
}

export interface AuditEntry {
  id: number
  at: string
  user_email: string | null
  ip: string | null
  action: string
  detail: string | null
}

export type LoginStep =
  | { step: 'codice'; pending: string }
  | { step: 'attivazione'; pending: string; secret: string; otpauth_uri: string; qr: string }
  | { step: 'fatto'; user: User; recovery_codes?: string[]; recovery_codes_left?: number }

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

import type { FeatureCollection, Geometry } from 'geojson'
import type {
  BudgetReport,
  CableFeature,
  Checks,
  DesignRules,
  Cables,
  Coordinate,
  ElementStatus,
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

/** La sessione è in un cookie protetto (HttpOnly): il codice della pagina non la vede.
 *  Ogni richiesta porta l'intestazione X-FTTH, che un sito esterno non può aggiungere. */
const BASE_HEADERS = { 'X-FTTH': '1' }
// Vecchie versioni salvavano qui il token: si cancella.
localStorage.removeItem('ftth.token')

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  headers.set('X-FTTH', '1')
  if (init.body && !(init.body instanceof FormData) && !(init.body instanceof URLSearchParams)) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await fetch(`/api${path}`, { ...init, headers, credentials: 'same-origin' })
  if (res.status === 401 && !path.startsWith('/auth/login')) {
    window.dispatchEvent(new Event('ftth:logout'))
  }
  if (res.status === 403 && path !== '/auth/password') {
    // Cambio password obbligatorio: l'app lo chiede subito.
    try {
      const body = await res.clone().json()
      if (typeof body.detail === 'string' && body.detail.startsWith('Devi cambiare la password')) {
        window.dispatchEvent(new Event('ftth:password'))
      }
    } catch {
      /* risposta senza JSON */
    }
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
    request<LoginStep>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  loginVerify: (pending: string, code: string) =>
    request<LoginStep>('/auth/login/verify', { method: 'POST', body: JSON.stringify({ pending, code }) }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  logoutAll: () => request<void>('/auth/logout-all', { method: 'POST' }),
  me: () => request<User>('/auth/me'),
  changePassword: (current_password: string, new_password: string) =>
    request<void>('/auth/password', { method: 'POST', body: JSON.stringify({ current_password, new_password }) }),
  newRecoveryCodes: (password: string) =>
    request<{ recovery_codes: string[] }>('/auth/recovery-codes', { method: 'POST', body: JSON.stringify({ password }) }),

  users: () => request<AdminUser[]>('/users'),
  createUser: (body: { email: string; name: string; role: Role }) =>
    request<AdminUser & { temporary_password: string }>('/users', { method: 'POST', body: JSON.stringify(body) }),
  updateUser: (id: number, changes: { email?: string; name?: string; role?: Role; active?: boolean }) =>
    request<AdminUser>(`/users/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  resetPassword: (id: number) => request<{ temporary_password: string }>(`/users/${id}/reset-password`, { method: 'POST' }),
  reset2fa: (id: number) => request<AdminUser>(`/users/${id}/reset-2fa`, { method: 'POST' }),
  unlockUser: (id: number) => request<AdminUser>(`/users/${id}/unlock`, { method: 'POST' }),
  logoutUser: (id: number) => request<void>(`/users/${id}/logout`, { method: 'POST' }),
  audit: (limit = 300) => request<AuditEntry[]>(`/audit?limit=${limit}`),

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
    changes: { coordinates?: Coordinate; code?: string | null; notes?: string | null; attributes?: Record<string, unknown>; status?: ElementStatus },
  ) => request<NodeFeature>(`/projects/${projectId}/nodes/${nodeId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteNode: (projectId: number, nodeId: number) =>
    request<void>(`/projects/${projectId}/nodes/${nodeId}`, { method: 'DELETE' }),
  createRoute: (projectId: number, laying: LayingType, coordinates: Coordinate[], roads?: RoadOptions) =>
    request<RouteFeature>(`/projects/${projectId}/routes`, {
      method: 'POST',
      body: JSON.stringify({
        laying,
        coordinates,
        ...(roads?.follow ? { follow_roads: true, road_offset_m: roads.side === 'centro' ? 0 : roads.side === 'destra' ? roads.distance : -roads.distance } : {}),
      }),
    }),
  updateRoute: (
    projectId: number,
    routeId: number,
    changes: { laying?: LayingType; depth_cm?: number | null; notes?: string | null; ducts?: Duct[]; coordinates?: Coordinate[]; status?: ElementStatus },
  ) =>
    request<RouteFeature>(`/projects/${projectId}/routes/${routeId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  splitRouteEvery: (projectId: number, routeId: number, intervalM: number) =>
    request<{ nodes: number; routes: number[] }>(`/projects/${projectId}/routes/${routeId}/split-every`, {
      method: 'POST',
      body: JSON.stringify({ interval_m: intervalM }),
    }),
  reconnectNetwork: (projectId: number) =>
    request<{ attached: number; split: number; junctions: number; free_ends: number }>(`/projects/${projectId}/network/reconnect`, { method: 'POST' }),
  followRoads: (projectId: number, routeId: number, roads: RoadOptions) =>
    request<RouteFeature>(`/projects/${projectId}/routes/${routeId}/follow-roads`, {
      method: 'POST',
      body: JSON.stringify({ road_offset_m: roads.side === 'centro' ? 0 : roads.side === 'destra' ? roads.distance : -roads.distance }),
    }),
  areaDelete: (projectId: number, area: Coordinate[], types: AreaDeleteType[], confirm: boolean) =>
    request<AreaDeleteSummary>(`/projects/${projectId}/area-delete`, {
      method: 'POST',
      body: JSON.stringify({ area: { type: 'Polygon', coordinates: [[...area, area[0]]] }, types, confirm }),
    }),
  areaStatus: (projectId: number, area: Coordinate[], status: ElementStatus, types: AreaStatusType[], confirm: boolean) =>
    request<AreaStatusSummary>(`/projects/${projectId}/area-status`, {
      method: 'POST',
      body: JSON.stringify({ area: { type: 'Polygon', coordinates: [[...area, area[0]]] }, status, types, confirm }),
    }),
  history: (projectId: number, filter?: { table: HistoryTable; pk: number }, beforeId?: number) => {
    const q = new URLSearchParams()
    if (filter) {
      q.set('table', filter.table)
      q.set('pk', String(filter.pk))
    }
    if (beforeId) q.set('before_id', String(beforeId))
    return request<ChangeSet[]>(`/projects/${projectId}/history?${q}`)
  },
  historyState: (projectId: number) => request<{ undo: ChangeSet | null; redo: ChangeSet | null }>(`/projects/${projectId}/history/state`),
  undo: (projectId: number, changesetId?: number) =>
    request<ChangeSet>(`/projects/${projectId}/history/undo`, { method: 'POST', body: JSON.stringify({ changeset_id: changesetId ?? null }) }),
  redo: (projectId: number, changesetId?: number) =>
    request<ChangeSet>(`/projects/${projectId}/history/redo`, { method: 'POST', body: JSON.stringify({ changeset_id: changesetId ?? null }) }),
  impact: (projectId: number, target: IncidentTarget) => {
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(target)) if (v != null) q.set(k, String(v))
    return request<Impact>(`/projects/${projectId}/impact?${q}`)
  },
  otdr: (projectId: number, body: { distance_m: number; excess_pct: number; cable_id?: number; from_node_id?: number; building_id?: number }) =>
    request<OtdrResult>(`/projects/${projectId}/otdr`, { method: 'POST', body: JSON.stringify(body) }),
  attachments: (projectId: number, targetType: AttachmentTarget, targetId: number) =>
    request<Attachment[]>(`/projects/${projectId}/attachments?target_type=${targetType}&target_id=${targetId}`),
  uploadAttachment: (projectId: number, targetType: AttachmentTarget, targetId: number, file: File, caption?: string) => {
    const body = new FormData()
    body.append('target_type', targetType)
    body.append('target_id', String(targetId))
    if (caption) body.append('caption', caption)
    body.append('file', file)
    return request<Attachment>(`/projects/${projectId}/attachments`, { method: 'POST', body })
  },
  updateAttachment: (projectId: number, id: number, caption: string | null) =>
    request<Attachment>(`/projects/${projectId}/attachments/${id}`, { method: 'PATCH', body: JSON.stringify({ caption }) }),
  deleteAttachment: (projectId: number, id: number) => request<void>(`/projects/${projectId}/attachments/${id}`, { method: 'DELETE' }),
  attachmentUrl: (projectId: number, id: number, kind: 'file' | 'thumbnail' = 'file', download = false) =>
    `/api/projects/${projectId}/attachments/${id}/${kind}${download ? '?download=true' : ''}`,
  incidents: (projectId: number) => request<Incident[]>(`/projects/${projectId}/incidents`),
  monitoring: (projectId: number) => request<Monitoring>(`/projects/${projectId}/monitoring`),
  monitoringAcs: (projectId: number) => request<AcsLists>(`/projects/${projectId}/monitoring/acs`),
  monitoringMatch: (projectId: number, apply: boolean) =>
    request<MatchResult>(`/projects/${projectId}/monitoring/match`, { method: 'POST', body: JSON.stringify({ apply }) }),
  incidentImpact: (projectId: number, id: number) => request<Impact>(`/projects/${projectId}/incidents/${id}/impact`),
  createIncident: (
    projectId: number,
    body: IncidentTarget & { kind: IncidentKind; title: string; description: string | null; coordinates?: Coordinate | null; mark_faulty: boolean },
  ) => request<Incident>(`/projects/${projectId}/incidents`, { method: 'POST', body: JSON.stringify(body) }),
  updateIncident: (
    projectId: number,
    id: number,
    changes: { status?: IncidentStatus; title?: string; description?: string | null; resolution?: string | null; restore_service?: boolean },
  ) => request<Incident>(`/projects/${projectId}/incidents/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteIncident: (projectId: number, id: number) => request<void>(`/projects/${projectId}/incidents/${id}`, { method: 'DELETE' }),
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
    changes: {
      code?: string
      fiber_count?: number
      cable_type?: string
      slack_m?: number
      notes?: string | null
      status?: ElementStatus
      fibers_per_tube?: number
      tube_colors?: string[] | null
    },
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
  addTray: (projectId: number, nodeId: number, capacity: TrayCapacity, closureId?: number | null) =>
    request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/trays`, {
      method: 'POST',
      body: JSON.stringify(closureId === undefined ? { capacity } : { capacity, closure_id: closureId }),
    }),
  updateTray: (projectId: number, trayId: number, changes: { capacity?: TrayCapacity; closure_id?: number | null }) =>
    request<SplicePlan>(`/projects/${projectId}/splice-trays/${trayId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  addClosure: (projectId: number, nodeId: number, body: NewClosure) =>
    request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/closures`, { method: 'POST', body: JSON.stringify(body) }),
  updateClosure: (projectId: number, closureId: number, changes: Partial<Omit<ClosureInfo, 'id' | 'number' | 'trays'>>) =>
    request<SplicePlan>(`/projects/${projectId}/closures/${closureId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteClosure: (projectId: number, closureId: number) =>
    request<SplicePlan>(`/projects/${projectId}/closures/${closureId}`, { method: 'DELETE' }),
  deleteTray: (projectId: number, trayId: number) =>
    request<SplicePlan>(`/projects/${projectId}/splice-trays/${trayId}`, { method: 'DELETE' }),
  addSplice: (projectId: number, nodeId: number, body: NewSplice) =>
    request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/splices`, { method: 'POST', body: JSON.stringify(body) }),
  moveSplice: (projectId: number, spliceId: number, body: { tray_id: number | null; position?: number | null; notes?: string | null }) =>
    request<SplicePlan>(`/projects/${projectId}/splices/${spliceId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteSplice: (projectId: number, spliceId: number) =>
    request<SplicePlan>(`/projects/${projectId}/splices/${spliceId}`, { method: 'DELETE' }),
  addOdf: (projectId: number, nodeId: number, capacity: OdfCapacity, name: string | null) =>
    request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/odfs`, { method: 'POST', body: JSON.stringify({ capacity, name }) }),
  updateOdf: (projectId: number, odfId: number, changes: { capacity?: OdfCapacity; name?: string | null }) =>
    request<SplicePlan>(`/projects/${projectId}/odfs/${odfId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteOdf: (projectId: number, odfId: number) => request<SplicePlan>(`/projects/${projectId}/odfs/${odfId}`, { method: 'DELETE' }),
  addOdfPort: (projectId: number, odfId: number, body: { cable_id: number; fiber: number; port?: number | null; notes?: string | null }) =>
    request<SplicePlan>(`/projects/${projectId}/odfs/${odfId}/ports`, { method: 'POST', body: JSON.stringify(body) }),
  connectOdf: (projectId: number, odfId: number, body: { cable_id: number; from_fiber?: number; count?: number | null; start_port?: number }) =>
    request<SplicePlan>(`/projects/${projectId}/odfs/${odfId}/connect`, { method: 'POST', body: JSON.stringify(body) }),
  addOdfPatch: (projectId: number, nodeId: number, body: { a: { odf_id: number; port: number }; b: { odf_id: number; port: number }; notes?: string | null }) =>
    request<SplicePlan>(`/projects/${projectId}/nodes/${nodeId}/odf-patches`, { method: 'POST', body: JSON.stringify(body) }),
  deleteOdfPatch: (projectId: number, patchId: number) =>
    request<SplicePlan>(`/projects/${projectId}/odf-patches/${patchId}`, { method: 'DELETE' }),
  saveOdfPort: (projectId: number, odfId: number, port: number, body: OdfPortSave) =>
    request<SplicePlan>(`/projects/${projectId}/odfs/${odfId}/ports/${port}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteOdfPort: (projectId: number, portId: number) =>
    request<SplicePlan>(`/projects/${projectId}/odf-ports/${portId}`, { method: 'DELETE' }),
  downloadSplices: (projectId: number, nodeId: number) =>
    download(`/api/projects/${projectId}/nodes/${nodeId}/splices.xlsx`, 'giunzioni.xlsx'),
  documentation: (projectId: number, body: DocRequest) =>
    download(`/api/projects/${projectId}/documentazione`, `documentazione.${body.formato}`, body),
  searchPlaces: (q: string, projectId: number | undefined, bbox: [number, number, number, number]) =>
    request<{ results: PlaceResult[]; warning: string | null }>(
      `/maps/search?${new URLSearchParams({ q, bbox: bbox.map((v) => v.toFixed(5)).join(','), ...(projectId ? { project_id: String(projectId) } : {}) })}`,
    ),
  mapOptions: () => request<{ google: boolean; esri?: boolean; roads?: boolean }>('/maps/options'),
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
export type PdfBackground = 'mappa' | 'google' | 'google_ibrido' | 'esri' | 'esri_ibrido' | 'ortofoto' | 'nessuno'
export type GoogleStyle = 'satellite' | 'ibrido'

async function download(path: string, fallbackName: string, body?: unknown) {
  const headers: Record<string, string> = { ...BASE_HEADERS }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(
    path,
    body === undefined
      ? { headers, credentials: 'same-origin' }
      : { method: 'POST', headers, body: JSON.stringify(body), credentials: 'same-origin' },
  )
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
  /** "Muffola 1 · cartella 2" oppure "Cartella 2". */
  tray_label: string | null
  position: number | null
  kind: 'auto' | 'manuale'
  notes: string | null
  a: SpliceEnd
  b: SpliceEnd
}

export type OdfCapacity = 12 | 24 | 48 | 96 | 144
export const ODF_CAPACITIES: OdfCapacity[] = [12, 24, 48, 96, 144]

export interface OdfInfo {
  id: number
  number: number
  capacity: OdfCapacity
  name: string | null
  used: number
  ports: { id: number; port: number; notes: string | null; end: SpliceEnd }[]
  /** Fronte delle porte collegato a una porta PON o a uno splitter del nodo, e note delle porte. Le bretelle verso
   *  altre porte ODF stanno in SplicePlan.patches. */
  fronts: OdfFrontInfo[]
}

export interface OdfFrontInfo {
  port: number
  kind: 'pon' | 'splitter' | null
  olt_port: number | null
  splitter_id: number | null
  /** 0 = ingresso, 1..n = uscite. */
  splitter_port: number | null
  label: string | null
  notes: string | null
}

export interface OdfPortSave {
  back: { cable_id: number; fiber: number } | null
  front:
    | { kind: 'nessuno' }
    | { kind: 'pon'; olt_port: number }
    | { kind: 'odf'; odf_id: number; port: number }
    | { kind: 'splitter'; splitter_id: number; splitter_port: number }
  notes: string | null
}

export interface OdfPortRef {
  odf_id: number
  odf_number: number
  odf_name: string | null
  port: number
  end: SpliceEnd | null
}

export interface OdfPatch {
  id: number
  notes: string | null
  a: OdfPortRef
  b: OdfPortRef
}

/** "Segui le strade" nel disegno delle tratte: lato rispetto al verso in cui si disegna, distanza dall'asse. */
export interface RoadOptions {
  follow: boolean
  side: 'destra' | 'sinistra' | 'centro'
  distance: number
}

export interface PlaceResult {
  label: string
  description: string | null
  coordinates: [number, number]
  bbox: [number, number, number, number] | null
  kind: 'progetto' | 'via' | 'civico' | 'luogo'
}

/** Muffola messa dentro un nodo (pozzetto, palo...). */
export interface ClosureInfo {
  id: number
  number: number
  name: string | null
  model: string | null
  max_trays: number | null
  notes: string | null
  /** Cartelle che contiene. */
  trays: number
}

export interface NewClosure {
  name?: string | null
  model?: string | null
  max_trays?: number | null
  notes?: string | null
  trays?: number
  tray_capacity?: TrayCapacity
}

export interface TrayInfo {
  id: number
  number: number
  capacity: TrayCapacity
  used: number
  closure_id: number | null
  closure_number: number | null
  label: string
}

export interface SplicePlan {
  node_id: number
  node_code: string | null
  odfs: OdfInfo[]
  patches: OdfPatch[]
  /** Porte PON dell'OLT di questo nodo che alimentano uno splitter nel progetto. */
  pon_ports: { port: number; target: string }[]
  node_kind: string
  /** Si possono mettere muffole dentro il nodo (pozzetto, palo, armadio, PTE, POP). */
  can_have_closures: boolean
  closures: ClosureInfo[]
  trays: TrayInfo[]
  splices: SpliceInfo[]
  cables: {
    id: number
    code: string
    fiber_count: number
    toward: string | null
    fibers: (FiberInfo & { status: 'libera' | 'giuntata' | 'odf' | 'splitter' | 'percorso' })[]
  }[]
  /** Splitter del nodo: ingresso e uscite, con la fibra di cavo che entra o esce dal nodo. */
  splitters: SplitterInPlan[]
  /** Unità immobiliari dei civici serviti da questo nodo (PTE). */
  units_served: number
  conflicts: { message: string; splice_id: number }[]
}

export interface SplitterInPlan {
  id: number
  number: number
  ratio: number
  level: number
  loss_db: number
  input: { source: string; end: SpliceEnd | null } | null
  outputs: { output: number; target: string | null; end: SpliceEnd | null }[]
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

export type AreaDeleteType = 'nodi' | 'tratte' | 'cavi' | 'edifici'

export interface AreaDeleteSummary {
  nodi: number
  tratte: number
  cavi: number
  cavi_collegati: number
  edifici: number
  percorsi_ottici: number
  codici_nodi: string[]
  codici_cavi: string[]
  codici_cavi_collegati: string[]
  confirmed: boolean
}

export type AreaStatusType = 'nodi' | 'tratte' | 'cavi'

export interface AreaStatusSummary {
  nodi: number
  tratte: number
  cavi: number
  status: ElementStatus
  confirmed: boolean
}

export type HistoryTable =
  | 'nodes' | 'routes' | 'ducts' | 'cables' | 'cable_routes' | 'splitters' | 'links' | 'link_fibers'
  | 'buildings' | 'splice_trays' | 'splices' | 'odfs' | 'odf_ports' | 'odf_patches' | 'odf_fronts' | 'closures'

export interface ChangeSet {
  id: number
  at: string
  user_email: string | null
  kind: 'modifica' | 'annulla' | 'ripristina'
  target_id: number | null
  undone: boolean
  summary: {
    created?: Partial<Record<HistoryTable, number>>
    updated?: Partial<Record<HistoryTable, number>>
    deleted?: Partial<Record<HistoryTable, number>>
    codes?: Partial<Record<HistoryTable, string[]>>
  }
}

export type IncidentKind = 'guasto' | 'intervento'
export type IncidentStatus = 'aperto' | 'in_corso' | 'chiuso'

export interface IncidentTarget {
  node_id?: number
  route_id?: number
  cable_id?: number
  fiber?: number
}

export interface Impact {
  buildings: number
  units: number
  building_ids: number[]
  list: { building_id: number; address: string | null; units: number; pte_code: string | null }[]
}

export interface Incident {
  id: number
  kind: IncidentKind
  status: IncidentStatus
  title: string
  description: string | null
  resolution: string | null
  target: { type: 'node' | 'route' | 'cable'; id: number; label: string } | null
  fiber: number | null
  coordinates: Coordinate | null
  affected_buildings: number
  affected_units: number
  opened_at: string
  opened_by: string | null
  closed_at: string | null
  closed_by: string | null
}

export interface OtdrResult {
  coordinates: Coordinate
  where: 'tratta' | 'scorta' | 'collegamento' | 'oltre'
  cable_id: number | null
  cable_code: string | null
  route_id: number | null
  previous_node: { code: string | null; distance_m: number } | null
  next_node: { code: string | null; distance_m: number } | null
  beyond_end: boolean
  path_length_m: number
  tail_label?: string
}

export type AttachmentTarget = 'node' | 'tray' | 'route' | 'cable' | 'incident'

export interface Attachment {
  id: number
  target_type: AttachmentTarget
  target_id: number
  filename: string
  content_type: string
  size: number
  caption: string | null
  is_image: boolean
  has_thumbnail: boolean
  uploaded_at: string
  uploaded_by: string | null
}

/** Stato di un ONT sulla mappa, letto dall'ACS. */
export type OntLevel = 'ok' | 'segnale_basso' | 'offline' | 'spento' | 'sconosciuto' | 'non_trovato' | 'senza_seriale'

export interface MonitoredOnt {
  node_id: number
  code: string | null
  serial: string | null
  level: OntLevel
  acs_id?: string
  status?: string
  rx_power?: number | null
  tx_power?: number | null
  olt_rx_power?: number | null
  distance?: string | null
  last_down_cause?: string | null
  description?: string | null
  olt_name?: string | null
  port?: string | null
  onu_id?: number
  updated_at?: string
  link?: string | null
  warning?: string
  /** Perché lo stato è sconosciuto (OLT o ACS non raggiungibili, lettura vecchia). */
  unknown_reason?: string
}

export interface MonitoredOlt {
  node_id: number
  code: string | null
  acs_olt_id: string
  found: boolean
  name: string | null
  reachable: boolean | null
  last_error: string | null
  onts_online: number
  onts_offline: number
  onts_unknown?: number
  alarms: { severity: string; kind: string; text: string; time: string }[]
  link: string | null
}

export interface MonitorFault {
  element: string
  upstream: string | null
  label: string
  upstream_label: string | null
  kind: 'comune' | 'singolo'
  count: number
  onts: number[]
  ont_codes: (string | null)[]
  geometry: Geometry | null
}

export interface Monitoring {
  enabled: boolean
  error?: string | null
  updated_at?: number | null
  age_s?: number | null
  rx_low_dbm?: number
  refresh_s?: number
  onts?: MonitoredOnt[]
  olts?: MonitoredOlt[]
  faults?: MonitorFault[]
  acs_onts_total?: number
  acs_onts_unlinked?: number
}

export interface AcsLists {
  enabled: boolean
  error?: string | null
  onts: { sn: string; description: string | null; address: string | null; olt_name: string | null; port: string | null; status: string | null; linked_node_id: number | null }[]
  olts: { id: string; name: string; reachable: boolean }[]
}

export interface MatchResult {
  enabled: boolean
  max_distance_m?: number
  pairs: { node_id: number; node_code: string | null; sn: string; description: string | null; address: string | null; distance_m: number }[]
  applied?: boolean
}
