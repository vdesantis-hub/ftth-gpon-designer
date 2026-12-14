import * as maplibregl from 'maplibre-gl'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, type PlaceResult } from '../api'

const KIND_LABEL: Record<PlaceResult['kind'], string> = {
  progetto: 'nel progetto',
  via: 'via',
  civico: 'civico',
  luogo: 'luogo',
}

/** Casella di ricerca di vie e civici: prima quelli del progetto, poi OpenStreetMap. Cerca all'invio. */
export default function MapSearch({ map, projectId }: { map: maplibregl.Map | null; projectId?: number }) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<PlaceResult[] | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const marker = useRef<maplibregl.Marker | null>(null)

  const [pinned, setPinned] = useState(false)

  useEffect(
    () => () => {
      marker.current?.remove()
    },
    [],
  )

  async function search(e: FormEvent) {
    e.preventDefault()
    const q = query.trim()
    if (q.length < 2 || !map) return
    setBusy(true)
    setMessage(null)
    try {
      const b = map.getBounds()
      const r = await api.searchPlaces(q, projectId, [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()])
      setResults(r.results)
      if (r.results.length === 0) setMessage(r.warning ?? 'Nessun risultato.')
      else if (r.warning) setMessage(r.warning)
      if (r.results.length === 1) go(r.results[0])
    } catch (err) {
      setResults(null)
      setMessage(err instanceof Error ? err.message : 'Errore')
    } finally {
      setBusy(false)
    }
  }

  function go(r: PlaceResult) {
    if (!map) return
    marker.current?.remove()
    marker.current = new maplibregl.Marker({ color: '#e8590c' }).setLngLat(r.coordinates).addTo(map)
    setPinned(true)
    if (r.kind === 'via' && r.bbox) {
      const [w, s, e, n] = r.bbox
      map.fitBounds([w, s, e, n], { padding: 60, maxZoom: 18, duration: 600 })
    } else {
      map.flyTo({ center: r.coordinates, zoom: Math.max(map.getZoom(), 18), duration: 600 })
    }
    setResults(null)
    setMessage(null)
  }

  function clear() {
    setQuery('')
    setResults(null)
    setMessage(null)
    marker.current?.remove()
    marker.current = null
    setPinned(false)
  }

  return (
    <div className="map-search">
      <form onSubmit={search}>
        <input
          type="text"
          enterKeyHint="search"
          placeholder="Cerca via o civico (es. via Appia Nuova 10)"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Escape' && clear()}
          aria-label="Cerca via o civico"
        />
        <button type="submit" disabled={busy || query.trim().length < 2}>
          {busy ? '…' : 'Cerca'}
        </button>
        {(query || pinned) && (
          <button type="button" className="secondary" title="Pulisci" onClick={clear}>
            ✕
          </button>
        )}
      </form>
      {(results?.length || message) && (
        <ul className="map-search-results">
          {results?.map((r, i) => (
            <li key={`${r.label}-${i}`}>
              <button type="button" className="link" onClick={() => go(r)} title={r.description ?? undefined}>
                <span>{r.label}</span>
                <span className="muted small"> · {KIND_LABEL[r.kind]}</span>
              </button>
            </li>
          ))}
          {message && <li className="muted small">{message}</li>}
        </ul>
      )}
    </div>
  )
}
