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
}

import type { FeatureCollection } from 'geojson'
import type { Coordinate, Duct, LayingType, Network, NetworkSummary, NodeFeature, NodeKind, RouteFeature } from './network'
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
    changes: { coordinates?: Coordinate; code?: string | null; notes?: string | null },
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
    changes: { laying?: LayingType; depth_cm?: number | null; notes?: string | null; ducts?: Duct[] },
  ) =>
    request<RouteFeature>(`/projects/${projectId}/routes/${routeId}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteRoute: (projectId: number, routeId: number) =>
    request<void>(`/projects/${projectId}/routes/${routeId}`, { method: 'DELETE' }),
}
