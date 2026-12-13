import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource, MapLayerMouseEvent, StyleSpecification } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useRef, useState } from 'react'
import type { BuildingProperties, FeatureCollection } from '../api'

const ORTHO_TILES = import.meta.env.VITE_ORTHO_TILES as string | undefined
const ORTHO_ATTRIBUTION = (import.meta.env.VITE_ORTHO_ATTRIBUTION as string | undefined) ?? ''

// Con Vite il worker di MapLibre va indicato esplicitamente.
maplibregl.setWorkerUrl(workerUrl)

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] }
const ITALY_CENTER: [number, number] = [12.5, 42.5]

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

interface Props {
  buildings: FeatureCollection | null
  footprints: FeatureCollection | null
  bbox: [number, number, number, number] | null
}

export default function NetworkMap({ buildings, footprints, bbox }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<maplibregl.Map | null>(null)
  const [ready, setReady] = useState(false)
  const [ortho, setOrtho] = useState(false)

  useEffect(() => {
    const m = new maplibregl.Map({ container: container.current!, style: baseStyle(), center: ITALY_CENTER, zoom: 5 })
    m.addControl(new maplibregl.NavigationControl(), 'top-right')
    m.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left')
    m.on('load', () => {
      m.addSource('footprints', { type: 'geojson', data: EMPTY })
      m.addSource('buildings', { type: 'geojson', data: EMPTY })
      m.addLayer({
        id: 'footprints-fill',
        type: 'fill',
        source: 'footprints',
        paint: { 'fill-color': '#4f6d8f', 'fill-opacity': 0.25 },
      })
      m.addLayer({
        id: 'footprints-line',
        type: 'line',
        source: 'footprints',
        paint: { 'line-color': '#4f6d8f', 'line-width': 1 },
      })
      m.addLayer({
        id: 'buildings',
        type: 'circle',
        source: 'buildings',
        paint: {
          // Raggio in base alle unità immobiliari: 1 UI piccolo, 50+ UI grande.
          'circle-radius': ['interpolate', ['linear'], ['get', 'units'], 0, 3, 1, 4, 10, 7, 50, 12],
          'circle-color': ['case', ['==', ['get', 'units'], 0], '#9aa5b1', '#d9480f'],
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.5,
        },
      })
      m.on('click', 'buildings', (e: MapLayerMouseEvent) => {
        const f = e.features?.[0]
        if (!f || f.geometry.type !== 'Point') return
        const p = f.properties as BuildingProperties
        const address = [p.address, p.house_number].filter(Boolean).join(' ') || 'Indirizzo non indicato'
        const kind = p.kind ? `<br>Tipo: ${escapeHtml(String(p.kind))}` : ''
        new maplibregl.Popup()
          .setLngLat(f.geometry.coordinates as [number, number])
          .setHTML(`<strong>${escapeHtml(address)}</strong><br>Unità immobiliari: ${Number(p.units)}${kind}`)
          .addTo(m)
      })
      m.on('mouseenter', 'buildings', () => (m.getCanvas().style.cursor = 'pointer'))
      m.on('mouseleave', 'buildings', () => (m.getCanvas().style.cursor = ''))
      setReady(true)
    })
    map.current = m
    return () => {
      m.remove()
      map.current = null
    }
  }, [])

  useEffect(() => {
    if (!ready) return
    ;(map.current!.getSource('buildings') as GeoJSONSource).setData(buildings ?? EMPTY)
  }, [ready, buildings])

  useEffect(() => {
    if (!ready) return
    ;(map.current!.getSource('footprints') as GeoJSONSource).setData(footprints ?? EMPTY)
  }, [ready, footprints])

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

  return (
    <div className="map-wrap">
      <div ref={container} className="map" />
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
