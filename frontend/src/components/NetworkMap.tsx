import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource, MapLayerMouseEvent, MapMouseEvent, StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { FeatureCollection, Geometry, LineString, Point } from 'geojson'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { api, type MonitoredOnt, type ReferenceLayer } from '../api'
import MapSearch from './MapSearch'
import NodePreview from './NodePreview'
import {
  BUDGET_COLORS,
  cableName,
  distanceM,
  LAYING_COLORS,
  LAYING_LABELS,
  NODE_COLORS,
  STATUS_COLORS,
  NODE_LABELS,
  pathLength,
  type Cables,
  type Coordinate,
  type Network,
  type NodeKind,
  type Selection,
  type SplitterInfo,
  type Tool,
} from '../network'

// Con Vite il worker di MapLibre va indicato esplicitamente.
maplibregl.setWorkerUrl(workerUrl)

const ESRI_ATTRIBUTION =
  'Powered by <a href="https://www.esri.com" target="_blank" rel="noreferrer">Esri</a> | Esri, Maxar, Earthstar Geographics, TomTom, Garmin, © OpenStreetMap contributors, GIS User Community'
const ORTHO_TILES = import.meta.env.VITE_ORTHO_TILES as string | undefined
const ORTHO_ATTRIBUTION = (import.meta.env.VITE_ORTHO_ATTRIBUTION as string | undefined) ?? ''

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }

/** Schermo touch senza mouse (tablet, smartphone): il computer resta com'è. */
const TOUCH = typeof window !== 'undefined' && window.matchMedia?.('(pointer: coarse)').matches
const ITALY_CENTER: [number, number] = [12.5, 42.5]
/** Distanza in pixel entro cui il cursore si aggancia a nodi e vertici. */
const SNAP_PX = 12
/** Nodi che al passaggio del mouse mostrano il loro contenuto (ODF, splitter, cartelle). */
const PREVIEW_KINDS: string[] = ['armadio', 'pozzetto']

function baseStyle(): StyleSpecification {
  const style: StyleSpecification = {
    version: 8,
    sources: {
      osm: {
        type: 'raster',
        tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
        tileSize: 256,
        maxzoom: 19,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      },
    },
    layers: [{ id: 'osm', type: 'raster', source: 'osm' }],
  }
  if (ORTHO_TILES) {
    style.sources.ortho = { type: 'raster', tiles: [ORTHO_TILES], tileSize: 256, attribution: ORTHO_ATTRIBUTION }
    style.layers.push({ id: 'ortho', type: 'raster', source: 'ortho', layout: { visibility: 'none' } })
  }
  return style
}

function matchExpression(colors: Record<string, string>, property: string, fallback: string) {
  return ['match', ['get', property], ...Object.entries(colors).flat(), fallback] as unknown as maplibregl.ExpressionSpecification
}

interface Props {
  buildings: FeatureCollection | null
  footprints: FeatureCollection | null
  network: Network | null
  cables: Cables | null
  drops: FeatureCollection | null
  bbox: [number, number, number, number] | null
  focus: { coordinates: Coordinate; key: number } | null
  tool: Tool
  selection: Selection
  onCreateNode: (kind: NodeKind, coordinates: Coordinate) => void
  onCreateRoute: (coordinates: Coordinate[]) => void
  onCreateCable: (startNodeId: number, endNodeId: number) => void
  onMoveNode: (id: number, coordinates: Coordinate) => void
  /** Nuovo tracciato di una tratta (vertici trascinati, aggiunti o tolti). */
  onReshapeRoute?: (id: number, coordinates: Coordinate[]) => void
  onSelect: (selection: Selection) => void
  onCancelTool: () => void
  /** Progetto aperto: la ricerca mostra per primi i suoi civici. */
  projectId?: number
  /** Sola lettura (ruoli senza permesso di disegno): niente trascinamenti di nodi e tratte. */
  readOnly?: boolean
  /** Area disegnata con lo strumento "area" (anello aperto, almeno 3 vertici). */
  onAreaDrawn?: (coordinates: Coordinate[]) => void
  /** Area da evidenziare sulla mappa. */
  area?: Coordinate[] | null
  /** Strati di riferimento scaricati da WFS. */
  referenceLayers?: ReferenceLayer[]
  /** Riquadro visibile (ovest, sud, est, nord), a ogni spostamento della mappa. */
  onViewChange?: (bbox: [number, number, number, number]) => void
  /** Colori di nodi, tratte e cavi: per tipo (predefinito) o per stato. */
  colorBy?: 'tipo' | 'stato'
  /** Guasti aperti da segnare sulla mappa. */
  incidents?: { id: number; coordinates: Coordinate }[]
  /** Edifici da evidenziare (clienti coinvolti da un guasto). */
  highlightBuildings?: number[]
  /** Punto trovato con la ricerca OTDR. */
  otdrPoint?: Coordinate | null
  /** Monitoraggio dall'ACS: colore dell'anello attorno ai nodi ONT e guasti probabili da evidenziare. */
  monitor?: { rings: { nodeId: number; color: string }[]; faults: Geometry[] } | null
  /** Valori degli ONT letti dall'ACS, mostrati al passaggio del mouse sul nodo ONT (null = monitoraggio spento). */
  onts?: MonitoredOnt[] | null
  /** Splitter del progetto, per l'anteprima del contenuto dei nodi al passaggio del mouse. */
  splitters?: SplitterInfo[]
  /** Pannelli sopra la mappa. */
  children?: ReactNode
}

type RouteEdit = { id: number; coords: Coordinate[]; startLocked: boolean; endLocked: boolean }

/** Tratta selezionata pronta da modificare: gli estremi agganciati a un nodo non si trascinano. */
function buildRouteEdit(network: Network | null, routeId: number): RouteEdit | null {
  const f = network?.routes.features.find((r) => r.properties.id === routeId)
  if (!f) return null
  return {
    id: routeId,
    coords: f.geometry.coordinates.map((c) => [c[0], c[1]] as Coordinate),
    startLocked: f.properties.start_node_id !== null,
    endLocked: f.properties.end_node_id !== null,
  }
}

function renderRouteEditData(m: maplibregl.Map, edit: RouteEdit | null) {
  const source = m.getSource('route-edit') as GeoJSONSource | undefined
  if (!source) return
  if (!edit) return source.setData(EMPTY)
  const { coords } = edit
  const last = coords.length - 1
  const features: FeatureCollection['features'] = [
    { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: coords } },
  ]
  coords.forEach((c, i) => {
    if ((i === 0 && edit.startLocked) || (i === last && edit.endLocked)) return
    features.push({ type: 'Feature', properties: { kind: 'vertex', i }, geometry: { type: 'Point', coordinates: c } })
  })
  for (let i = 0; i < last; i++) {
    const [a, b] = [coords[i], coords[i + 1]]
    features.push({
      type: 'Feature',
      properties: { kind: 'mid', i },
      geometry: { type: 'Point', coordinates: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] },
    })
  }
  source.setData({ type: 'FeatureCollection', features })
}

/** Attributi dell'elemento di uno strato WFS sotto il clic, in un fumetto. */
function showReferencePopup(m: maplibregl.Map, e: MapMouseEvent) {
  const ids = m.getStyle().layers.filter((l) => l.id.startsWith('ref-') && m.getLayoutProperty(l.id, 'visibility') !== 'none').map((l) => l.id)
  if (!ids.length) return
  const box: [maplibregl.PointLike, maplibregl.PointLike] = [
    [e.point.x - 4, e.point.y - 4],
    [e.point.x + 4, e.point.y + 4],
  ]
  const hit = m.queryRenderedFeatures(box, { layers: ids })[0]
  if (!hit) return
  const table = document.createElement('table')
  table.className = 'ref-popup'
  for (const [key, value] of Object.entries(hit.properties ?? {})) {
    if (value === null || value === '' || value === undefined) continue
    const row = table.insertRow()
    row.insertCell().textContent = key
    row.insertCell().textContent = typeof value === 'object' ? JSON.stringify(value) : String(value)
  }
  new maplibregl.Popup({ maxWidth: '360px' }).setLngLat(e.lngLat).setDOMContent(table).addTo(m)
}

export default function NetworkMap(props: Props) {
  const { buildings, footprints, network, cables, drops, bbox, focus, tool, selection, area, readOnly, colorBy = 'tipo', incidents, highlightBuildings, otdrPoint, monitor } = props
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const [ready, setReady] = useState(false)
  const [mapInstance, setMapInstance] = useState<maplibregl.Map | null>(null)
  const [base, setBase] = useState<'mappa' | 'google' | 'google_ibrido' | 'esri' | 'esri_ibrido' | 'ortofoto'>('mappa')
  const [googleEnabled, setGoogleEnabled] = useState(false)
  const [esriEnabled, setEsriEnabled] = useState(false)
  const [googleCopyright, setGoogleCopyright] = useState('')
  const [draftCount, setDraftCount] = useState(0)
  // Nodo sotto il cursore: se ne mostra il contenuto (ODF, splitter, cartelle).
  const [hover, setHover] = useState<{ id: number; x: number; y: number; width: number; height: number } | null>(null)
  const [measureState, setMeasure] = useState<{ total: number; last: number; done: boolean; tool: Tool } | null>(null)
  // La misura vale solo per lo strumento con cui è stata fatta.
  const measure = measureState?.tool === props.tool ? measureState : null
  const [cableStartState, setCableStart] = useState<{ tool: Tool; code: string } | null>(null)
  // L'inizio del cavo vale solo per lo strumento con cui è stato scelto.
  const cableStart = cableStartState?.tool === tool ? cableStartState.code : null

  // Valori letti dai gestori di eventi registrati una sola volta.
  const live = useRef({
    props,
    draft: [] as Coordinate[],
    measureDone: false,
    network,
    cableStart: null as number | null,
    edit: null as RouteEdit | null,
  })
  // Comandi del disegno in corso, usati anche dai pulsanti a schermo (tablet e smartphone).
  const controls = useRef({ finish: () => {}, undo: () => {}, cancel: () => {} })
  useEffect(() => {
    live.current.props = props
    live.current.network = network
  })

  useEffect(() => {
    const m = new maplibregl.Map({
      container: container.current!,
      style: baseStyle(),
      center: ITALY_CENTER,
      zoom: 5,
      doubleClickZoom: false,
      // Le tessere servite dall'app (satellite Google) richiedono il login.
      transformRequest: (url) =>
        url.startsWith(`${window.location.origin}/api/`) ? { url, credentials: 'same-origin' } : { url },
    })
    m.addControl(new maplibregl.NavigationControl(), 'top-right')
    m.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left')

    const setDraft = (coords: Coordinate[], cursor?: Coordinate) => {
      live.current.draft = coords
      setDraftCount(coords.length)
      let line = cursor ? [...coords, cursor] : coords
      if (live.current.props.tool.type === 'area' && line.length >= 2) line = [...line, coords[0]]
      if (live.current.props.tool.type === 'measure') {
        setMeasure(
          line.length >= 2
            ? {
                total: pathLength(line),
                last: distanceM(line[line.length - 2], line[line.length - 1]),
                done: live.current.measureDone,
                tool: live.current.props.tool,
              }
            : null,
        )
      }
      ;(m.getSource('draft') as GeoJSONSource | undefined)?.setData({
        type: 'FeatureCollection',
        features: [
          ...(line.length >= 2 ? [{ type: 'Feature' as const, properties: {}, geometry: { type: 'LineString' as const, coordinates: line } }] : []),
          ...coords.map((c) => ({ type: 'Feature' as const, properties: {}, geometry: { type: 'Point' as const, coordinates: c } })),
        ],
      })
    }

    const showSnap = (c: Coordinate | null) => {
      ;(m.getSource('snap') as GeoJSONSource | undefined)?.setData(
        c ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: c } } : EMPTY,
      )
    }

    /** Aggancia il punto al nodo o al vertice di tratta più vicino entro SNAP_PX. */
    const snap = (e: MapMouseEvent): { coord: Coordinate; snapped: boolean } => {
      const box: [maplibregl.PointLike, maplibregl.PointLike] = [
        [e.point.x - SNAP_PX, e.point.y - SNAP_PX],
        [e.point.x + SNAP_PX, e.point.y + SNAP_PX],
      ]
      const candidates: Coordinate[] = []
      for (const f of m.queryRenderedFeatures(box, { layers: ['nodes'] })) {
        candidates.push((f.geometry as Point).coordinates as Coordinate)
      }
      if (candidates.length === 0) {
        for (const f of m.queryRenderedFeatures(box, { layers: ['routes'] })) {
          candidates.push(...((f.geometry as LineString).coordinates as Coordinate[]))
        }
        candidates.push(...live.current.draft)
      }
      let best: Coordinate | null = null
      let bestDist = SNAP_PX
      for (const c of candidates) {
        const p = m.project(c)
        const d = Math.hypot(p.x - e.point.x, p.y - e.point.y)
        if (d <= bestDist) {
          best = c
          bestDist = d
        }
      }
      return best ? { coord: best, snapped: true } : { coord: [e.lngLat.lng, e.lngLat.lat], snapped: false }
    }

    const finishRoute = () => {
      if (live.current.props.tool.type === 'measure') {
        // La misura resta sulla mappa; il prossimo clic ne inizia un'altra.
        live.current.measureDone = true
        setDraft(live.current.draft)
        showSnap(null)
        return
      }
      const coords = live.current.draft.filter((c, i, all) => i === 0 || c[0] !== all[i - 1][0] || c[1] !== all[i - 1][1])
      const isArea = live.current.props.tool.type === 'area'
      if (isArea && coords.length < 3) return
      setDraft([])
      showSnap(null)
      if (isArea) live.current.props.onAreaDrawn?.(coords)
      else if (coords.length >= 2) live.current.props.onCreateRoute(coords)
    }

    let dragging: { id: number; moved: boolean } | null = null

    const moveDrag = (lngLat: maplibregl.LngLat) => {
      if (!dragging) return
      dragging.moved = true
      const coord: Coordinate = [lngLat.lng, lngLat.lat]
      const nodes = live.current.network?.nodes
      if (nodes) {
        ;(m.getSource('nodes') as GeoJSONSource).setData({
          ...nodes,
          features: nodes.features.map((f) =>
            f.properties.id === dragging!.id ? { ...f, geometry: { type: 'Point', coordinates: coord } } : f,
          ),
        })
      }
    }

    const endDrag = (lngLat: maplibregl.LngLat) => {
      if (!dragging) return
      const { id, moved } = dragging
      dragging = null
      m.getCanvas().style.cursor = ''
      m.dragPan.enable()
      if (moved) live.current.props.onMoveNode(id, [lngLat.lng, lngLat.lat])
    }

    const cancelDraw = () => {
      if (live.current.cableStart !== null) {
        live.current.cableStart = null
        setCableStart(null)
        showSnap(null)
      } else if (live.current.draft.length) {
        setDraft([])
        showSnap(null)
      } else {
        live.current.props.onCancelTool()
      }
    }
    const undoPoint = () => {
      if (live.current.draft.length) setDraft(live.current.draft.slice(0, -1))
    }
    controls.current = { finish: () => finishRoute(), undo: undoPoint, cancel: cancelDraw }

    // --- Modifica del tracciato della tratta selezionata ---
    const renderRouteEdit = () => renderRouteEditData(m, live.current.edit)
    const resetRouteEdit = () => {
      const { selection: sel, tool: t } = live.current.props
      live.current.edit = sel?.type === 'route' && t.type === 'select' && !live.current.props.readOnly ? buildRouteEdit(live.current.network, sel.id) : null
      renderRouteEdit()
    }
    let vertexDrag: { index: number; moved: boolean; inserted: boolean } | null = null

    const startVertexDrag = (feature: maplibregl.MapGeoJSONFeature | undefined) => {
      const edit = live.current.edit
      if (!edit || !feature || live.current.props.tool.type !== 'select') return false
      const i = Number(feature.properties.i)
      if (feature.properties.kind === 'mid') {
        const a = edit.coords[i]
        const b = edit.coords[i + 1]
        edit.coords.splice(i + 1, 0, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2])
        vertexDrag = { index: i + 1, moved: false, inserted: true }
      } else {
        vertexDrag = { index: i, moved: false, inserted: false }
      }
      m.dragPan.disable()
      return true
    }

    const moveVertex = (e: MapMouseEvent) => {
      const edit = live.current.edit
      if (!vertexDrag || !edit) return
      vertexDrag.moved = true
      const { coord, snapped } = snap(e)
      showSnap(snapped ? coord : null)
      edit.coords[vertexDrag.index] = coord
      renderRouteEdit()
    }

    const endVertexDrag = () => {
      const edit = live.current.edit
      if (!vertexDrag || !edit) return
      const { moved } = vertexDrag
      vertexDrag = null
      m.dragPan.enable()
      showSnap(null)
      if (moved) live.current.props.onReshapeRoute?.(edit.id, edit.coords.map((c) => [...c] as Coordinate))
      else resetRouteEdit()
    }

    m.on('mousedown', 'route-vertices', (e: MapLayerMouseEvent) => {
      if (startVertexDrag(e.features?.[0])) e.preventDefault()
    })
    m.on('touchstart', 'route-vertices', (e) => {
      if (e.points.length === 1 && startVertexDrag(e.features?.[0])) e.preventDefault()
    })
    // Doppio clic su un vertice intermedio: lo toglie.
    m.on('dblclick', 'route-vertices', (e: MapLayerMouseEvent) => {
      const edit = live.current.edit
      const f = e.features?.[0]
      if (!edit || !f || f.properties.kind !== 'vertex') return
      e.preventDefault()
      const i = Number(f.properties.i)
      if (i === 0 || i === edit.coords.length - 1 || edit.coords.length <= 2) return
      const coords = edit.coords.filter((_c, k) => k !== i)
      live.current.props.onReshapeRoute?.(edit.id, coords)
    })

    const reportView = () => {
      const b = m.getBounds()
      live.current.props.onViewChange?.([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()])
    }
    m.on('moveend', reportView)

    m.on('load', () => {
      reportView()
      m.addSource('footprints', { type: 'geojson', data: EMPTY })
      m.addSource('buildings', { type: 'geojson', data: EMPTY })
      m.addSource('incidents', { type: 'geojson', data: EMPTY })
      m.addSource('otdr', { type: 'geojson', data: EMPTY })
      m.addSource('monitor', { type: 'geojson', data: EMPTY })
      m.addSource('monitor-faults', { type: 'geojson', data: EMPTY })
      m.addSource('routes', { type: 'geojson', data: EMPTY, promoteId: 'id' })
      m.addSource('nodes', { type: 'geojson', data: EMPTY, promoteId: 'id' })
      m.addSource('cables', { type: 'geojson', data: EMPTY })
      m.addSource('drops', { type: 'geojson', data: EMPTY })
      m.addSource('draft', { type: 'geojson', data: EMPTY })
      m.addSource('snap', { type: 'geojson', data: EMPTY })
      m.addSource('free-ends', { type: 'geojson', data: EMPTY })
      m.addSource('area', { type: 'geojson', data: EMPTY })
      m.addSource('route-edit', { type: 'geojson', data: EMPTY })

      m.addLayer({ id: 'area-fill', type: 'fill', source: 'area', paint: { 'fill-color': '#fd7e14', 'fill-opacity': 0.08 } })
      m.addLayer({
        id: 'area-line',
        type: 'line',
        source: 'area',
        paint: { 'line-color': '#d9480f', 'line-width': 2, 'line-dasharray': [3, 2] },
      })
      m.addLayer({ id: 'footprints-fill', type: 'fill', source: 'footprints', paint: { 'fill-color': '#4f6d8f', 'fill-opacity': 0.2 } })
      m.addLayer({ id: 'footprints-line', type: 'line', source: 'footprints', paint: { 'line-color': '#4f6d8f', 'line-width': 1 } })
      m.addLayer({
        id: 'routes-selected',
        type: 'line',
        source: 'routes',
        filter: ['==', ['get', 'id'], -1],
        paint: { 'line-color': '#fab005', 'line-width': 10, 'line-opacity': 0.6 },
        layout: { 'line-cap': 'round', 'line-join': 'round' },
      })
      // Frecce del verso della tratta selezionata: dicono quale è il lato sinistro e il destro.
      const arrow = document.createElement('canvas')
      arrow.width = arrow.height = 24
      const ctx = arrow.getContext('2d')!
      ctx.fillStyle = '#e67700'
      ctx.strokeStyle = '#ffffff'
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(5, 4)
      ctx.lineTo(20, 12)
      ctx.lineTo(5, 20)
      ctx.lineTo(9, 12)
      ctx.closePath()
      ctx.stroke()
      ctx.fill()
      m.addImage('route-arrow', ctx.getImageData(0, 0, 24, 24), { pixelRatio: 2 })
      m.addLayer({
        id: 'routes',
        type: 'line',
        source: 'routes',
        paint: {
          'line-color': matchExpression(LAYING_COLORS, 'laying', '#333'),
          'line-width': 4,
          'line-dasharray': ['match', ['get', 'laying'], 'aereo', ['literal', [2, 1.5]], ['literal', [1, 0]]],
        },
        layout: { 'line-cap': 'round', 'line-join': 'round' },
      })
      m.addLayer({
        id: 'routes-direction',
        type: 'symbol',
        source: 'routes',
        filter: ['==', ['get', 'id'], -1],
        layout: {
          'symbol-placement': 'line',
          'symbol-spacing': 60,
          'icon-image': 'route-arrow',
          'icon-size': 1.2,
          'icon-allow-overlap': true,
          'icon-ignore-placement': true,
          'icon-rotation-alignment': 'map',
        },
      })
      m.addLayer({
        id: 'drops',
        type: 'line',
        source: 'drops',
        paint: { 'line-color': '#868e96', 'line-width': 1, 'line-dasharray': [2, 2], 'line-opacity': 0.8 },
      })
      m.addLayer({
        id: 'cables-selected',
        type: 'line',
        source: 'cables',
        filter: ['==', ['get', 'id'], -1],
        paint: { 'line-color': '#fab005', 'line-width': 8, 'line-opacity': 0.7, 'line-offset': 5 },
        layout: { 'line-cap': 'round', 'line-join': 'round' },
      })
      m.addLayer({
        id: 'cables',
        type: 'line',
        source: 'cables',
        // Spostato di lato per restare visibile sopra la tratta che lo ospita.
        paint: {
          // I drop (1-2 fibre) sono più sottili e grigi.
          'line-color': ['case', ['<=', ['get', 'fiber_count'], 2], '#6c757d', '#212529'],
          'line-width': ['interpolate', ['linear'], ['get', 'fiber_count'], 2, 1, 12, 1.5, 144, 3],
          'line-offset': 5,
        },
        layout: { 'line-cap': 'round', 'line-join': 'round' },
      })
      m.addLayer({
        id: 'buildings-impact',
        type: 'circle',
        source: 'buildings',
        filter: ['in', ['get', 'id'], ['literal', []]],
        paint: { 'circle-radius': 10, 'circle-color': 'rgba(224,49,49,0.15)', 'circle-stroke-color': '#e03131', 'circle-stroke-width': 2 },
      })
      m.addLayer({
        id: 'buildings-selected',
        type: 'circle',
        source: 'buildings',
        filter: ['==', ['get', 'id'], -1],
        paint: { 'circle-radius': 12, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#fab005', 'circle-stroke-width': 3 },
      })
      m.addLayer({
        id: 'buildings',
        type: 'circle',
        source: 'buildings',
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['get', 'units'], 0, 2.5, 1, 3.5, 10, 6, 50, 10],
          'circle-color': matchExpression(BUDGET_COLORS, 'status', BUDGET_COLORS['non assegnato']),
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1,
        },
      })
      // Pozzetti, pali e armadi con una muffola dentro: anello del colore delle muffole attorno al nodo.
      m.addLayer({
        id: 'nodes-closure',
        type: 'circle',
        source: 'nodes',
        filter: ['all', ['>', ['coalesce', ['get', 'closures'], 0], 0], ['!=', ['get', 'kind'], 'muffola']],
        paint: {
          'circle-radius': ['match', ['get', 'kind'], 'pop', 14, 'armadio', 13, 'pte', 11, 9],
          'circle-color': NODE_COLORS.muffola,
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1,
        },
      })
      // Monitoraggio ACS: anello colorato attorno ai nodi ONT (verde online, arancione segnale basso, rosso offline…).
      m.addLayer({
        id: 'monitor-rings',
        type: 'circle',
        source: 'monitor',
        paint: { 'circle-radius': 10, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': ['get', 'color'], 'circle-stroke-width': 3 },
      })
      m.addLayer({
        id: 'nodes',
        type: 'circle',
        source: 'nodes',
        paint: {
          'circle-radius': ['match', ['get', 'kind'], 'pop', 10, 'armadio', 9, 'muffola', 7, 'pte', 7, 5],
          'circle-color': matchExpression(NODE_COLORS, 'kind', '#333'),
          'circle-stroke-color': ['case', ['==', ['get', 'id'], -1], '#fab005', '#ffffff'],
          'circle-stroke-width': ['case', ['==', ['get', 'id'], -1], 4, 2],
        },
      })
      // Guasti probabili calcolati dal monitoraggio: cavo o nodo in rosso tratteggiato.
      m.addLayer({
        id: 'monitor-fault-lines',
        type: 'line',
        source: 'monitor-faults',
        filter: ['!=', ['geometry-type'], 'Point'],
        paint: { 'line-color': '#e03131', 'line-width': 7, 'line-opacity': 0.55, 'line-dasharray': [1.5, 1] },
      })
      m.addLayer({
        id: 'monitor-fault-points',
        type: 'circle',
        source: 'monitor-faults',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: { 'circle-radius': 20, 'circle-color': 'rgba(224,49,49,0.15)', 'circle-stroke-color': '#e03131', 'circle-stroke-width': 3, 'circle-stroke-opacity': 0.8 },
      })
      m.addLayer({
        id: 'incidents',
        type: 'circle',
        source: 'incidents',
        paint: { 'circle-radius': 12, 'circle-color': 'rgba(224,49,49,0.2)', 'circle-stroke-color': '#e03131', 'circle-stroke-width': 3 },
      })
      m.addLayer({
        id: 'otdr-halo',
        type: 'circle',
        source: 'otdr',
        paint: { 'circle-radius': 18, 'circle-color': 'rgba(174,62,201,0.18)', 'circle-stroke-color': '#ae3ec9', 'circle-stroke-width': 2 },
      })
      m.addLayer({
        id: 'otdr',
        type: 'circle',
        source: 'otdr',
        paint: { 'circle-radius': 5, 'circle-color': '#ae3ec9', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 2 },
      })
      m.addLayer({
        id: 'draft-line',
        type: 'line',
        source: 'draft',
        filter: ['==', ['geometry-type'], 'LineString'],
        paint: { 'line-color': '#1f2933', 'line-width': 2, 'line-dasharray': [2, 2] },
      })
      m.addLayer({
        id: 'draft-points',
        type: 'circle',
        source: 'draft',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: { 'circle-radius': 4, 'circle-color': '#fff', 'circle-stroke-color': '#1f2933', 'circle-stroke-width': 2 },
      })
      // Vertici della tratta selezionata: si trascinano per cambiarne il tracciato.
      m.addLayer({
        id: 'route-edit-line',
        type: 'line',
        source: 'route-edit',
        filter: ['==', ['geometry-type'], 'LineString'],
        paint: { 'line-color': '#1f2933', 'line-width': 2, 'line-dasharray': [2, 2] },
      })
      m.addLayer({
        id: 'route-vertices',
        type: 'circle',
        source: 'route-edit',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': ['case', ['==', ['get', 'kind'], 'mid'], TOUCH ? 7 : 4, TOUCH ? 10 : 6],
          'circle-color': ['case', ['==', ['get', 'kind'], 'mid'], 'rgba(255,255,255,0.7)', '#ffffff'],
          'circle-stroke-color': '#1f2933',
          'circle-stroke-width': ['case', ['==', ['get', 'kind'], 'mid'], 1, 2],
        },
      })
      // Estremi di tratta non agganciati a un nodo: lì la rete è interrotta.
      m.addLayer({
        id: 'free-ends',
        type: 'circle',
        source: 'free-ends',
        paint: { 'circle-radius': 5, 'circle-color': '#ffffff', 'circle-stroke-color': '#e03131', 'circle-stroke-width': 2 },
      })
      m.addLayer({
        id: 'snap',
        type: 'circle',
        source: 'snap',
        paint: { 'circle-radius': 9, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#fab005', 'circle-stroke-width': 3 },
      })
      setReady(true)
      setMapInstance(m)
    })

    m.on('click', (e) => {
      const { tool: t } = live.current.props
      if (t.type === 'node') {
        live.current.props.onCreateNode(t.kind, [e.lngLat.lng, e.lngLat.lat])
        return
      }
      if (t.type === 'route') {
        const { coord } = snap(e)
        setDraft([...live.current.draft, coord])
        return
      }
      if (t.type === 'area') {
        setDraft([...live.current.draft, [e.lngLat.lng, e.lngLat.lat]])
        return
      }
      if (t.type === 'measure') {
        const { coord } = snap(e)
        const start = live.current.measureDone ? [] : live.current.draft
        live.current.measureDone = false
        setDraft([...start, coord])
        return
      }
      const box: [maplibregl.PointLike, maplibregl.PointLike] = [
        [e.point.x - 5, e.point.y - 5],
        [e.point.x + 5, e.point.y + 5],
      ]
      if (t.type === 'cable') {
        const node = m.queryRenderedFeatures(box, { layers: ['nodes'] })[0]
        if (!node) return
        const id = Number(node.properties.id)
        const start = live.current.cableStart
        if (start === null) {
          live.current.cableStart = id
          setCableStart({ tool: t, code: String(node.properties.code ?? id) })
          showSnap((node.geometry as Point).coordinates as Coordinate)
        } else if (start !== id) {
          live.current.cableStart = null
          setCableStart(null)
          showSnap(null)
          live.current.props.onCreateCable(start, id)
        }
        return
      }
      const hit = m.queryRenderedFeatures(box, { layers: ['nodes', 'cables', 'routes', 'buildings'] })[0]
      const select = live.current.props.onSelect
      if (!hit) {
        select(null)
        showReferencePopup(m, e)
        return
      }
      const id = Number(hit.properties.id)
      if (hit.layer.id === 'nodes') return select({ type: 'node', id })
      if (hit.layer.id === 'cables') return select({ type: 'cable', id })
      if (hit.layer.id === 'routes') return select({ type: 'route', id })
      select({ type: 'building', id })
    })

    m.on('dblclick', (e) => {
      const tt = live.current.props.tool.type
      if (tt !== 'route' && tt !== 'area' && tt !== 'measure') return
      e.preventDefault()
      finishRoute()
    })

    m.on('mousemove', (e) => {
      const { tool: t } = live.current.props
      const canvas = m.getCanvas()
      if (t.type !== 'select' || dragging || vertexDrag) setHover(null)
      if (dragging) return moveDrag(e.lngLat)
      if (vertexDrag) return moveVertex(e)
      if (t.type === 'route' || (t.type === 'measure' && !live.current.measureDone)) {
        const { coord, snapped } = snap(e)
        showSnap(snapped ? coord : null)
        if (live.current.draft.length) setDraft(live.current.draft, coord)
        canvas.style.cursor = 'crosshair'
        return
      }
      if (t.type === 'area') {
        if (live.current.draft.length) setDraft(live.current.draft, [e.lngLat.lng, e.lngLat.lat])
        canvas.style.cursor = 'crosshair'
        return
      }
      if (t.type === 'node') {
        canvas.style.cursor = 'crosshair'
        return
      }
      if (t.type === 'cable') {
        canvas.style.cursor = m.queryRenderedFeatures(e.point, { layers: ['nodes'] }).length ? 'pointer' : 'crosshair'
        return
      }
      if (live.current.edit && m.queryRenderedFeatures(e.point, { layers: ['route-vertices'] }).length) {
        canvas.style.cursor = 'move'
        return
      }
      const hits = m.queryRenderedFeatures(e.point, { layers: ['nodes', 'cables', 'routes', 'buildings'] })
      canvas.style.cursor = hits.length ? 'pointer' : ''
      // Armadi e pozzetti mostrano cosa contengono; gli ONT, se c'è il monitoraggio, i valori letti dall'ACS.
      const node = hits.find(
        (f) =>
          f.layer.id === 'nodes' &&
          (PREVIEW_KINDS.includes(f.properties.kind) ||
            Number(f.properties.closures ?? 0) > 0 ||
            (f.properties.kind === 'ont' && !!live.current.props.onts)),
      )
      setHover(
        node && !TOUCH && !e.originalEvent.buttons
          ? { id: Number(node.properties.id), x: e.point.x, y: e.point.y, width: canvas.clientWidth, height: canvas.clientHeight }
          : null,
      )
    })
    m.on('mouseout', () => setHover(null))
    m.on('mousedown', () => setHover(null))

    m.on('mousedown', 'nodes', (e: MapLayerMouseEvent) => {
      const { tool: t, selection: sel } = live.current.props
      const id = Number(e.features?.[0]?.properties.id)
      // Si trascina solo il nodo già selezionato, per evitare spostamenti involontari.
      if (live.current.props.readOnly || t.type !== 'select' || sel?.type !== 'node' || sel.id !== id) return
      e.preventDefault()
      dragging = { id, moved: false }
      m.getCanvas().style.cursor = 'grabbing'
    })

    m.on('mouseup', (e) => {
      endDrag(e.lngLat)
      endVertexDrag()
    })

    // Trascinamento del nodo selezionato con il dito.
    m.on('touchstart', 'nodes', (e) => {
      const { tool: t, selection: sel } = live.current.props
      const id = Number(e.features?.[0]?.properties.id)
      if (live.current.props.readOnly || t.type !== 'select' || sel?.type !== 'node' || sel.id !== id || e.points.length !== 1) return
      e.preventDefault()
      m.dragPan.disable()
      dragging = { id, moved: false }
    })
    m.on('touchmove', (e) => {
      if (dragging) {
        e.preventDefault()
        moveDrag(e.lngLat)
      } else if (vertexDrag) {
        e.preventDefault()
        moveVertex(e as unknown as MapMouseEvent)
      }
    })
    m.on('touchend', (e) => {
      endDrag(e.lngLat)
      endVertexDrag()
    })

    const onKey = (ev: KeyboardEvent) => {
      if (live.current.props.tool.type === 'select') return
      if ((ev.target as HTMLElement)?.closest?.('input, textarea, select')) return
      if (ev.key === 'Escape') {
        cancelDraw()
      } else if (ev.key === 'Enter') {
        finishRoute()
      } else if (ev.key === 'Backspace' && live.current.draft.length) {
        ev.preventDefault()
        undoPoint()
      }
    }
    window.addEventListener('keydown', onKey)

    map.current = m
    // Solo in sviluppo: accesso alla mappa per le prove automatiche.
    if (import.meta.env.DEV) (window as unknown as { __ftthMap?: maplibregl.Map }).__ftthMap = m
    return () => {
      window.removeEventListener('keydown', onKey)
      m.remove()
      map.current = null
    }
  }, [])

  // Cambiando strumento si scarta il disegno in corso.
  useEffect(() => {
    if (!ready) return
    const m = map.current!
    live.current.draft = []
    live.current.cableStart = null
    live.current.measureDone = false
    ;(m.getSource('draft') as GeoJSONSource).setData(EMPTY)
    ;(m.getSource('snap') as GeoJSONSource).setData(EMPTY)
    m.getCanvas().style.cursor = tool.type === 'select' ? '' : 'crosshair'
    if (tool.type === 'select') m.dragPan.enable()
  }, [ready, tool])

  useEffect(() => {
    if (!ready) return
    ;(map.current!.getSource('buildings') as GeoJSONSource).setData(buildings ?? EMPTY)
  }, [ready, buildings])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    ;(m.getSource('incidents') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: (incidents ?? []).map((i) => ({ type: 'Feature', properties: { id: i.id }, geometry: { type: 'Point', coordinates: i.coordinates } })),
    })
    m.setFilter('buildings-impact', ['in', ['get', 'id'], ['literal', highlightBuildings ?? []]])
    ;(m.getSource('otdr') as GeoJSONSource).setData(
      otdrPoint ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: otdrPoint } } : EMPTY,
    )
  }, [ready, incidents, highlightBuildings, otdrPoint])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    const where = new Map<number, Coordinate>()
    for (const f of network?.nodes.features ?? []) where.set(f.properties.id, f.geometry.coordinates as Coordinate)
    ;(m.getSource('monitor') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: (monitor?.rings ?? []).flatMap((r) => {
        const at = where.get(r.nodeId)
        return at ? [{ type: 'Feature' as const, properties: { color: r.color }, geometry: { type: 'Point' as const, coordinates: at } }] : []
      }),
    })
    ;(m.getSource('monitor-faults') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: (monitor?.faults ?? []).map((g) => ({ type: 'Feature' as const, properties: {}, geometry: g })),
    })
  }, [ready, monitor, network])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    const byStatus = colorBy === 'stato'
    const status = matchExpression(STATUS_COLORS, 'status', STATUS_COLORS.progetto)
    m.setPaintProperty('routes', 'line-color', byStatus ? status : matchExpression(LAYING_COLORS, 'laying', '#333'))
    m.setPaintProperty('nodes', 'circle-color', byStatus ? status : matchExpression(NODE_COLORS, 'kind', '#333'))
    m.setPaintProperty('cables', 'line-color', byStatus ? status : ['case', ['<=', ['get', 'fiber_count'], 2], '#6c757d', '#212529'])
  }, [ready, colorBy])

  useEffect(() => {
    if (!ready) return
    ;(map.current!.getSource('footprints') as GeoJSONSource).setData(footprints ?? EMPTY)
  }, [ready, footprints])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    ;(m.getSource('nodes') as GeoJSONSource).setData(network?.nodes ?? EMPTY)
    ;(m.getSource('routes') as GeoJSONSource).setData(network?.routes ?? EMPTY)
    ;(m.getSource('free-ends') as GeoJSONSource).setData({
      type: 'FeatureCollection',
      features: (network?.routes.features ?? []).flatMap((f) => {
        const coords = (f.geometry as GeoJSON.LineString).coordinates
        const ends: GeoJSON.Position[] = []
        if (f.properties.start_node_id === null) ends.push(coords[0])
        if (f.properties.end_node_id === null) ends.push(coords[coords.length - 1])
        return ends.map((c) => ({ type: 'Feature' as const, properties: {}, geometry: { type: 'Point' as const, coordinates: c } }))
      }),
    })
  }, [ready, network])

  useEffect(() => {
    if (!ready) return
    ;(map.current!.getSource('cables') as GeoJSONSource).setData(cables ?? EMPTY)
  }, [ready, cables])

  useEffect(() => {
    if (!ready) return
    ;(map.current!.getSource('drops') as GeoJSONSource).setData(drops ?? EMPTY)
  }, [ready, drops])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    const nodeId = selection?.type === 'node' ? selection.id : -1
    const routeId = selection?.type === 'route' ? selection.id : -1
    m.setFilter('routes-selected', ['==', ['get', 'id'], routeId])
    m.setFilter('routes-direction', ['==', ['get', 'id'], routeId])
    m.setFilter('cables-selected', ['==', ['get', 'id'], selection?.type === 'cable' ? selection.id : -1])
    m.setFilter('buildings-selected', ['==', ['get', 'id'], selection?.type === 'building' ? selection.id : -1])
    m.setPaintProperty('nodes', 'circle-stroke-color', ['case', ['==', ['get', 'id'], nodeId], '#fab005', '#ffffff'])
    m.setPaintProperty('nodes', 'circle-stroke-width', ['case', ['==', ['get', 'id'], nodeId], 4, 2])
  }, [ready, selection])

  // Vertici modificabili della tratta selezionata, aggiornati quando cambia la rete.
  useEffect(() => {
    if (!ready) return
    live.current.edit = selection?.type === 'route' && tool.type === 'select' && !readOnly ? buildRouteEdit(network, selection.id) : null
    renderRouteEditData(map.current!, live.current.edit)
  }, [ready, selection, network, tool, readOnly])

  useEffect(() => {
    if (!ready || !bbox) return
    map.current!.fitBounds(
      [
        [bbox[0], bbox[1]],
        [bbox[2], bbox[3]],
      ],
      { padding: 60, maxZoom: 18, duration: 0 },
    )
  }, [ready, bbox])

  useEffect(() => {
    if (!ready || !focus) return
    map.current!.flyTo({ center: focus.coordinates, zoom: Math.max(map.current!.getZoom(), 17), duration: 600 })
  }, [ready, focus])

  useEffect(() => {
    if (!ready) return
    ;(map.current!.getSource('area') as GeoJSONSource).setData(
      area && area.length >= 3
        ? { type: 'Feature', properties: {}, geometry: { type: 'Polygon', coordinates: [[...area, area[0]]] } }
        : EMPTY,
    )
  }, [ready, area])

  useEffect(() => {
    let cancelled = false
    api.mapOptions().then(
      (o) => {
        if (cancelled) return
        setGoogleEnabled(o.google)
        setEsriEnabled(!!o.esri)
      },
      () => undefined,
    )
    return () => {
      cancelled = true
    }
  }, [])

  // Strati di riferimento WFS: una sorgente per strato, sotto la rete.
  const referenceLayers = props.referenceLayers
  useEffect(() => {
    if (!ready) return
    const m = map.current!
    const wanted = new Set((referenceLayers ?? []).map((l) => `ref-${l.id}`))
    for (const id of Object.keys(m.getStyle().sources)) {
      if (!id.startsWith('ref-') || wanted.has(id)) continue
      for (const suffix of ['-fill', '-line', '-point']) if (m.getLayer(id + suffix)) m.removeLayer(id + suffix)
      m.removeSource(id)
    }
    for (const layer of referenceLayers ?? []) {
      const id = `ref-${layer.id}`
      if (!m.getSource(id)) {
        m.addSource(id, { type: 'geojson', data: layer.data ?? EMPTY })
        const polygons = ['match', ['geometry-type'], ['Polygon', 'MultiPolygon'], true, false] as maplibregl.FilterSpecification
        const lines = ['match', ['geometry-type'], ['LineString', 'MultiLineString', 'Polygon', 'MultiPolygon'], true, false] as maplibregl.FilterSpecification
        const points = ['match', ['geometry-type'], ['Point', 'MultiPoint'], true, false] as maplibregl.FilterSpecification
        m.addLayer({ id: `${id}-fill`, type: 'fill', source: id, filter: polygons, paint: { 'fill-opacity': 0.15 } }, 'footprints-fill')
        m.addLayer({ id: `${id}-line`, type: 'line', source: id, filter: lines, paint: { 'line-width': 1.5 } }, 'footprints-fill')
        m.addLayer(
          { id: `${id}-point`, type: 'circle', source: id, filter: points, paint: { 'circle-radius': 4, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1 } },
          'footprints-fill',
        )
      }
      const visibility = layer.visible ? 'visible' : 'none'
      m.setPaintProperty(`${id}-fill`, 'fill-color', layer.color)
      m.setPaintProperty(`${id}-line`, 'line-color', layer.color)
      m.setPaintProperty(`${id}-point`, 'circle-color', layer.color)
      for (const suffix of ['-fill', '-line', '-point']) m.setLayoutProperty(id + suffix, 'visibility', visibility)
    }
  }, [ready, referenceLayers])

  useEffect(() => {
    if (!ready || !googleEnabled) return
    const m = map.current!
    // Due sfondi Google: satellite semplice e ibrido (satellite con strade e nomi).
    for (const [id, style] of [['google', 'satellite'], ['google_ibrido', 'ibrido']] as const) {
      if (m.getSource(id)) continue
      m.addSource(id, {
        type: 'raster',
        tiles: [`${window.location.origin}/api/maps/google/${style}/{z}/{x}/{y}`],
        tileSize: 256,
        maxzoom: 22,
      })
      m.addLayer({ id, type: 'raster', source: id, layout: { visibility: 'none' } }, 'area-fill')
    }
  }, [ready, googleEnabled])

  useEffect(() => {
    if (!ready || !esriEnabled) return
    const m = map.current!
    // Sfondi Esri serviti dall'app con la chiave sul server. L'ibrido è il satellite (stesse tessere, già in cache)
    // con sopra lo strato trasparente di strade e nomi.
    if (m.getSource('esri')) return
    m.addSource('esri', {
      type: 'raster',
      tiles: [`${window.location.origin}/api/maps/esri/satellite/{z}/{x}/{y}`],
      tileSize: 256,
      maxzoom: 19,
      attribution: ESRI_ATTRIBUTION,
    })
    m.addSource('esri_labels', {
      type: 'raster',
      tiles: [`${window.location.origin}/api/maps/esri/labels/{z}/{x}/{y}`],
      tileSize: 256,
      maxzoom: 19,
    })
    m.addLayer({ id: 'esri', type: 'raster', source: 'esri', layout: { visibility: 'none' } }, 'area-fill')
    m.addLayer({ id: 'esri_labels', type: 'raster', source: 'esri_labels', layout: { visibility: 'none' } }, 'area-fill')
  }, [ready, esriEnabled])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    // OpenStreetMap si nasconde sotto gli altri sfondi: niente tessere inutili né attribuzioni sbagliate.
    m.setLayoutProperty('osm', 'visibility', base === 'mappa' ? 'visible' : 'none')
    if (m.getLayer('ortho')) m.setLayoutProperty('ortho', 'visibility', base === 'ortofoto' ? 'visible' : 'none')
    for (const id of ['google', 'google_ibrido'])
      if (m.getLayer(id)) m.setLayoutProperty(id, 'visibility', base === id ? 'visible' : 'none')
    if (m.getLayer('esri')) {
      m.setLayoutProperty('esri', 'visibility', base === 'esri' || base === 'esri_ibrido' ? 'visible' : 'none')
      m.setLayoutProperty('esri_labels', 'visibility', base === 'esri_ibrido' ? 'visible' : 'none')
    }
    if (base !== 'google' && base !== 'google_ibrido') return
    const style = base === 'google_ibrido' ? 'ibrido' : 'satellite'
    // Attribuzione di Google per l'area visibile, aggiornata a ogni spostamento.
    let timer: number | undefined
    const update = () => {
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        const b = m.getBounds()
        api
          .googleAttribution(style, Math.round(m.getZoom()), b.getNorth(), b.getSouth(), b.getEast(), b.getWest())
          .then((a) => setGoogleCopyright(a.copyright), () => undefined)
      }, 300)
    }
    update()
    m.on('moveend', update)
    return () => {
      window.clearTimeout(timer)
      m.off('moveend', update)
    }
  }, [ready, base, googleEnabled])

  let hint: string | null = null
  if (tool.type === 'node') hint = `Clic sulla mappa per posizionare: ${NODE_LABELS[tool.kind]}. Esc per uscire.`
  if (tool.type === 'route')
    hint =
      draftCount === 0
        ? `${LAYING_LABELS[tool.laying]}: clic per il primo punto. Gli estremi si agganciano ai nodi vicini.`
        : 'Clic per aggiungere punti, doppio clic o Invio per finire, Backspace annulla un punto, Esc annulla.'
  if (tool.type === 'cable')
    hint = cableStart
      ? `Cavo da ${cableStart}: clic sul nodo di arrivo. Il percorso segue le tratte più corte. Esc annulla.`
      : `${cableName(tool.fiberCount)}: clic sul nodo di partenza.`
  if (tool.type === 'area')
    hint =
      draftCount < 3
        ? tool.purpose === 'delete'
          ? "Cancella: clic per i vertici dell'area da svuotare (almeno 3). Prima di cancellare vedrai il riepilogo. Esc annulla."
          : tool.purpose === 'status'
            ? "Stato: clic per i vertici dell'area (almeno 3). Poi scegli lo stato da dare agli elementi. Esc annulla."
            : "Documentazione: clic per i vertici dell'area da stampare (almeno 3). Esc annulla."
        : "Clic per altri vertici, doppio clic o Invio per chiudere l'area, Backspace annulla un vertice."
  if (tool.type === 'measure') {
    const fmt = (m: number) => (m >= 1000 ? `${(m / 1000).toLocaleString('it-IT', { maximumFractionDigits: 3 })} km` : `${m.toLocaleString('it-IT', { maximumFractionDigits: 1 })} m`)
    hint = !measure
      ? 'Misura: clic per il primo punto (si aggancia a nodi e vertici). Esc per uscire.'
      : measure.done
        ? `Misura: ${fmt(measure.total)}. Clic per una nuova misura, Esc per uscire.`
        : `Misura: ${fmt(measure.total)} (ultimo tratto ${fmt(measure.last)}). Clic per altri punti, doppio clic o Invio per fermare, Backspace annulla un punto.`
  }
  if (readOnly) {
    // nessun suggerimento di trascinamento
  } else if (tool.type === 'select' && selection?.type === 'node') hint = 'Trascina il nodo selezionato per spostarlo.'
  if (!readOnly && tool.type === 'select' && selection?.type === 'route')
    hint = TOUCH
      ? 'Trascina i punti della tratta per cambiarne il percorso; i punti piccoli aggiungono un vertice.'
      : 'Trascina i punti della tratta per cambiarne il percorso; i punti piccoli aggiungono un vertice, doppio clic su un vertice lo toglie.'
  // Su tablet e smartphone: "tocca" al posto di "clic", e i pulsanti a schermo al posto di tastiera e doppio clic.
  if (hint && TOUCH) {
    hint = hint
      .replace(/doppio clic o Invio per (finire|chiudere l'area), Backspace annulla un (punto|vertice)(, Esc annulla)?\./, 'poi Fine.')
      .replace(/ Esc (annulla|per uscire)\./, '')
      .replace(/^Clic/, 'Tocca')
      .replace(/: clic/g, ': tocca')
      .replace(/clic /g, 'tocca ')
  }

  const hoverNode = hover ? (network?.nodes.features.find((f) => f.properties.id === hover.id)?.properties ?? null) : null

  return (
    <div className="map-wrap">
      <div ref={container} className="map" />
      {props.children}
      {hoverNode && props.projectId !== undefined && tool.type === 'select' && (
        <NodePreview
          projectId={props.projectId}
          node={hoverNode}
          splitters={props.splitters ?? []}
          ont={hoverNode.kind === 'ont' ? (props.onts?.find((o) => o.node_id === hoverNode.id) ?? null) : undefined}
          x={hover!.x}
          y={hover!.y}
          width={hover!.width}
          height={hover!.height}
        />
      )}
      {/* Durante il disegno la casella si nasconde: su tablet e telefono lascia posto ai pulsanti. */}
      <div hidden={tool.type !== 'select'}>
        <MapSearch map={mapInstance} projectId={props.projectId} />
      </div>
      {hint && <div className="map-hint">{hint}</div>}
      {TOUCH && (tool.type === 'route' || tool.type === 'area' || tool.type === 'measure' || tool.type === 'cable' || tool.type === 'node') && (
        <div className="draw-actions">
          {(tool.type === 'route' || tool.type === 'area' || tool.type === 'measure') && draftCount > 0 && (
            <>
              <button className="secondary" onClick={() => controls.current.undo()}>
                ↶ Punto
              </button>
              <button onClick={() => controls.current.finish()} disabled={draftCount < (tool.type === 'area' ? 3 : 2)}>
                ✓ Fine
              </button>
            </>
          )}
          <button className="secondary" onClick={() => controls.current.cancel()}>
            ✕ Annulla
          </button>
        </div>
      )}
      {(ORTHO_TILES || googleEnabled || esriEnabled) && (
        <div className="map-toggle">
          <button className={base === 'mappa' ? '' : 'secondary'} onClick={() => setBase('mappa')}>
            Mappa
          </button>
          {googleEnabled && (
            <button className={base === 'google' ? '' : 'secondary'} onClick={() => setBase('google')}>
              Satellite Google
            </button>
          )}
          {googleEnabled && (
            <button className={base === 'google_ibrido' ? '' : 'secondary'} onClick={() => setBase('google_ibrido')}>
              Ibrido Google
            </button>
          )}
          {esriEnabled && (
            <button className={base === 'esri' ? '' : 'secondary'} onClick={() => setBase('esri')}>
              Satellite
            </button>
          )}
          {esriEnabled && (
            <button className={base === 'esri_ibrido' ? '' : 'secondary'} onClick={() => setBase('esri_ibrido')}>
              Ibrido
            </button>
          )}
          {ORTHO_TILES && (
            <button className={base === 'ortofoto' ? '' : 'secondary'} onClick={() => setBase('ortofoto')}>
              Ortofoto
            </button>
          )}
        </div>
      )}
      {(base === 'google' || base === 'google_ibrido') && (
        <div className="google-attribution">
          <span className="google-logo" aria-label="Google Maps">
            Google Maps
          </span>
          <span>{googleCopyright}</span>
        </div>
      )}
    </div>
  )
}

