import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource, MapLayerMouseEvent, MapMouseEvent, StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { FeatureCollection, LineString, Point } from 'geojson'
import { useEffect, useRef, useState } from 'react'
import type { BuildingProperties } from '../api'
import {
  LAYING_COLORS,
  LAYING_LABELS,
  NODE_COLORS,
  NODE_LABELS,
  type Coordinate,
  type Network,
  type NodeKind,
  type Selection,
  type Tool,
} from '../network'

// Con Vite il worker di MapLibre va indicato esplicitamente.
maplibregl.setWorkerUrl(workerUrl)

const ORTHO_TILES = import.meta.env.VITE_ORTHO_TILES as string | undefined
const ORTHO_ATTRIBUTION = (import.meta.env.VITE_ORTHO_ATTRIBUTION as string | undefined) ?? ''

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }
const ITALY_CENTER: [number, number] = [12.5, 42.5]
/** Distanza in pixel entro cui il cursore si aggancia a nodi e vertici. */
const SNAP_PX = 12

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

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!)
}

function matchExpression(colors: Record<string, string>, property: string, fallback: string) {
  return ['match', ['get', property], ...Object.entries(colors).flat(), fallback] as unknown as maplibregl.ExpressionSpecification
}

interface Props {
  buildings: FeatureCollection | null
  footprints: FeatureCollection | null
  network: Network | null
  bbox: [number, number, number, number] | null
  tool: Tool
  selection: Selection
  onCreateNode: (kind: NodeKind, coordinates: Coordinate) => void
  onCreateRoute: (coordinates: Coordinate[]) => void
  onMoveNode: (id: number, coordinates: Coordinate) => void
  onSelect: (selection: Selection) => void
  onCancelTool: () => void
}

export default function NetworkMap(props: Props) {
  const { buildings, footprints, network, bbox, tool, selection } = props
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const [ready, setReady] = useState(false)
  const [ortho, setOrtho] = useState(false)
  const [draftCount, setDraftCount] = useState(0)

  // Valori letti dai gestori di eventi registrati una sola volta.
  const live = useRef({ props, draft: [] as Coordinate[], network })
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
    })
    m.addControl(new maplibregl.NavigationControl(), 'top-right')
    m.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left')

    const setDraft = (coords: Coordinate[], cursor?: Coordinate) => {
      live.current.draft = coords
      setDraftCount(coords.length)
      const line = cursor ? [...coords, cursor] : coords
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
      const coords = live.current.draft.filter((c, i, all) => i === 0 || c[0] !== all[i - 1][0] || c[1] !== all[i - 1][1])
      setDraft([])
      showSnap(null)
      if (coords.length >= 2) live.current.props.onCreateRoute(coords)
    }

    let dragging: { id: number; moved: boolean } | null = null

    m.on('load', () => {
      m.addSource('footprints', { type: 'geojson', data: EMPTY })
      m.addSource('buildings', { type: 'geojson', data: EMPTY })
      m.addSource('routes', { type: 'geojson', data: EMPTY, promoteId: 'id' })
      m.addSource('nodes', { type: 'geojson', data: EMPTY, promoteId: 'id' })
      m.addSource('draft', { type: 'geojson', data: EMPTY })
      m.addSource('snap', { type: 'geojson', data: EMPTY })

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
        id: 'buildings',
        type: 'circle',
        source: 'buildings',
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['get', 'units'], 0, 2.5, 1, 3.5, 10, 6, 50, 10],
          'circle-color': ['case', ['==', ['get', 'units'], 0], '#9aa5b1', '#e64980'],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1,
        },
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
      m.addLayer({
        id: 'snap',
        type: 'circle',
        source: 'snap',
        paint: { 'circle-radius': 9, 'circle-color': 'rgba(0,0,0,0)', 'circle-stroke-color': '#fab005', 'circle-stroke-width': 3 },
      })
      setReady(true)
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
      const hit = m.queryRenderedFeatures(
        [
          [e.point.x - 4, e.point.y - 4],
          [e.point.x + 4, e.point.y + 4],
        ],
        { layers: ['nodes', 'routes', 'buildings'] },
      )[0]
      if (!hit) return live.current.props.onSelect(null)
      if (hit.layer.id === 'nodes') return live.current.props.onSelect({ type: 'node', id: Number(hit.properties.id) })
      if (hit.layer.id === 'routes') return live.current.props.onSelect({ type: 'route', id: Number(hit.properties.id) })
      const p = hit.properties as BuildingProperties
      const address = [p.address, p.house_number].filter(Boolean).join(' ') || 'Indirizzo non indicato'
      const kind = p.kind ? `<br>Tipo: ${escapeHtml(String(p.kind))}` : ''
      new maplibregl.Popup()
        .setLngLat((hit.geometry as Point).coordinates as Coordinate)
        .setHTML(`<strong>${escapeHtml(address)}</strong><br>Unità immobiliari: ${Number(p.units)}${kind}`)
        .addTo(m)
    })

    m.on('dblclick', (e) => {
      if (live.current.props.tool.type !== 'route') return
      e.preventDefault()
      finishRoute()
    })

    m.on('mousemove', (e) => {
      const { tool: t } = live.current.props
      const canvas = m.getCanvas()
      if (dragging) {
        dragging.moved = true
        const coord: Coordinate = [e.lngLat.lng, e.lngLat.lat]
        const nodes = live.current.network?.nodes
        if (nodes) {
          ;(m.getSource('nodes') as GeoJSONSource).setData({
            ...nodes,
            features: nodes.features.map((f) =>
              f.properties.id === dragging!.id ? { ...f, geometry: { type: 'Point', coordinates: coord } } : f,
            ),
          })
        }
        return
      }
      if (t.type === 'route') {
        const { coord, snapped } = snap(e)
        showSnap(snapped ? coord : null)
        if (live.current.draft.length) setDraft(live.current.draft, coord)
        canvas.style.cursor = 'crosshair'
        return
      }
      if (t.type === 'node') {
        canvas.style.cursor = 'crosshair'
        return
      }
      const over = m.queryRenderedFeatures(e.point, { layers: ['nodes', 'routes', 'buildings'] }).length > 0
      canvas.style.cursor = over ? 'pointer' : ''
    })

    m.on('mousedown', 'nodes', (e: MapLayerMouseEvent) => {
      const { tool: t, selection: sel } = live.current.props
      const id = Number(e.features?.[0]?.properties.id)
      // Si trascina solo il nodo già selezionato, per evitare spostamenti involontari.
      if (t.type !== 'select' || sel?.type !== 'node' || sel.id !== id) return
      e.preventDefault()
      dragging = { id, moved: false }
      m.getCanvas().style.cursor = 'grabbing'
    })

    m.on('mouseup', (e) => {
      if (!dragging) return
      const { id, moved } = dragging
      dragging = null
      m.getCanvas().style.cursor = ''
      if (moved) live.current.props.onMoveNode(id, [e.lngLat.lng, e.lngLat.lat])
    })

    const onKey = (ev: KeyboardEvent) => {
      if (live.current.props.tool.type === 'select') return
      if ((ev.target as HTMLElement)?.closest?.('input, textarea, select')) return
      if (ev.key === 'Escape') {
        if (live.current.draft.length) {
          setDraft([])
          showSnap(null)
        } else {
          live.current.props.onCancelTool()
        }
      } else if (ev.key === 'Enter') {
        finishRoute()
      } else if (ev.key === 'Backspace' && live.current.draft.length) {
        ev.preventDefault()
        setDraft(live.current.draft.slice(0, -1))
      }
    }
    window.addEventListener('keydown', onKey)

    map.current = m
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
    ;(map.current!.getSource('footprints') as GeoJSONSource).setData(footprints ?? EMPTY)
  }, [ready, footprints])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    ;(m.getSource('nodes') as GeoJSONSource).setData(network?.nodes ?? EMPTY)
    ;(m.getSource('routes') as GeoJSONSource).setData(network?.routes ?? EMPTY)
  }, [ready, network])

  useEffect(() => {
    if (!ready) return
    const m = map.current!
    const nodeId = selection?.type === 'node' ? selection.id : -1
    const routeId = selection?.type === 'route' ? selection.id : -1
    m.setFilter('routes-selected', ['==', ['get', 'id'], routeId])
    m.setPaintProperty('nodes', 'circle-stroke-color', ['case', ['==', ['get', 'id'], nodeId], '#fab005', '#ffffff'])
    m.setPaintProperty('nodes', 'circle-stroke-width', ['case', ['==', ['get', 'id'], nodeId], 4, 2])
  }, [ready, selection])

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
    if (!ready || !ORTHO_TILES) return
    map.current!.setLayoutProperty('ortho', 'visibility', ortho ? 'visible' : 'none')
  }, [ready, ortho])

  let hint: string | null = null
  if (tool.type === 'node') hint = `Clic sulla mappa per posizionare: ${NODE_LABELS[tool.kind]}. Esc per uscire.`
  if (tool.type === 'route')
    hint =
      draftCount === 0
        ? `${LAYING_LABELS[tool.laying]}: clic per il primo punto. Gli estremi si agganciano ai nodi vicini.`
        : 'Clic per aggiungere punti, doppio clic o Invio per finire, Backspace annulla un punto, Esc annulla.'
  if (tool.type === 'select' && selection?.type === 'node') hint = 'Trascina il nodo selezionato per spostarlo.'

  return (
    <div className="map-wrap">
      <div ref={container} className="map" />
      {hint && <div className="map-hint">{hint}</div>}
      {ORTHO_TILES && (
        <div className="map-toggle">
          <button className={ortho ? 'secondary' : ''} onClick={() => setOrtho(false)}>
            Mappa
          </button>
          <button className={ortho ? '' : 'secondary'} onClick={() => setOrtho(true)}>
            Ortofoto
          </button>
        </div>
      )}
    </div>
  )
}

