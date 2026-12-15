import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, type ImportResult, type ReferenceLayer, type WfsLayer, type WfsServer } from '../api'
import { HelpLink } from '../help'

interface Props {
  projectId: number
  /** Riquadro visibile della mappa: ovest, sud, est, nord. */
  getView: () => [number, number, number, number] | null
  onClose: () => void
  onLayer: (layer: ReferenceLayer, warning: string | null) => void
  onBuildings: (result: ImportResult) => void
}

export default function WfsDialog({ projectId, getView, onClose, onLayer, onBuildings }: Props) {
  const [servers, setServers] = useState<WfsServer[]>([])
  const [serverId, setServerId] = useState<number | null>(null)
  const [layers, setLayers] = useState<WfsLayer[] | null>(null)
  const [filter, setFilter] = useState('')
  const [typename, setTypename] = useState('')
  const [target, setTarget] = useState<'riferimento' | 'edifici'>('riferimento')
  const [defaultUnits, setDefaultUnits] = useState(1)
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.wfsServers().then(
      (s) => {
        setServers(s)
        if (s.length) setServerId(s[0].id)
      },
      (e: Error) => setError(e.message),
    )
  }, [])

  useEffect(() => {
    if (serverId === null) return
    let cancelled = false
    api.wfsLayers(serverId).then(
      (l) => !cancelled && setLayers(l),
      (e: Error) => !cancelled && setError(e.message),
    )
    return () => {
      cancelled = true
    }
  }, [serverId])

  const loadingLayers = serverId !== null && layers === null && !error

  const shown = useMemo(() => {
    const q = filter.trim().toLowerCase()
    if (!layers) return []
    return q ? layers.filter((l) => l.title.toLowerCase().includes(q) || l.name.toLowerCase().includes(q)) : layers
  }, [layers, filter])

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (serverId === null) return setError('Nessun servizio WFS configurato sul server')
    if (!typename) {
      return setError(
        layers === null ? 'Attendi che arrivi l’elenco degli strati dal geoportale.' : 'Scegli uno strato dall’elenco (clic sul nome).',
      )
    }
    const bbox = getView()
    if (!bbox) return setError('Mappa non pronta')
    const layer = layers?.find((l) => l.name === typename)
    setBusy(true)
    setError(null)
    try {
      const res = await api.wfsDownload(projectId, {
        server_id: serverId,
        typename,
        title: layer?.title,
        bbox,
        target,
        default_units: defaultUnits,
        replace,
      })
      if (res.target === 'riferimento') onLayer(res.layer, res.warning)
      else onBuildings(res.result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download non riuscito')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <form className="card dialog" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <h2>
          Scarica da servizio WFS <HelpLink section="mappa" />
        </h2>
        <p className="muted">
          Scarica gli elementi dello strato scelto nell'area visibile della mappa. Avvicina la mappa sulla zona che ti
          serve prima di scaricare.
        </p>
        {servers.length > 1 && (
          <label>
            Servizio
            <select
              value={serverId ?? ''}
              onChange={(e) => {
                setLayers(null)
                setTypename('')
                setError(null)
                setServerId(Number(e.target.value))
              }}
            >
              {servers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {servers.length === 1 && <p className="small">Servizio: {servers[0].name}</p>}
        <label>
          Cerca strato
          <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="es. edifici, civici, strade" />
        </label>
        <label>
          Strato {layers && <span className="muted small">({shown.length} di {layers.length})</span>}
          <select
            className="wfs-layers"
            size={8}
            value={typename}
            onChange={(e) => {
              setTypename(e.target.value)
              setError(null)
            }}
          >
            {loadingLayers && <option disabled>Caricamento degli strati dal geoportale…</option>}
            {layers && shown.length === 0 && <option disabled>Nessuno strato con questo nome</option>}
            {shown.map((l) => (
              <option key={l.name} value={l.name} title={l.name}>
                {l.title}
              </option>
            ))}
          </select>
        </label>
        {typename && (
          <p className="small">
            Scelto: <strong>{layers?.find((l) => l.name === typename)?.title ?? typename}</strong>
          </p>
        )}
        <fieldset className="wfs-target">
          <label className="check">
            <input type="radio" checked={target === 'riferimento'} onChange={() => setTarget('riferimento')} />
            Strato di riferimento sulla mappa (solo consultazione)
          </label>
          <label className="check">
            <input type="radio" checked={target === 'edifici'} onChange={() => setTarget('edifici')} />
            Edifici e civici del progetto (da collegare ai PTE)
          </label>
        </fieldset>
        {target === 'edifici' && (
          <div className="row">
            <label>
              UI per edificio se manca il dato
              <input type="number" min={0} value={defaultUnits} onChange={(e) => setDefaultUnits(Number(e.target.value))} />
            </label>
            <label className="check">
              <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
              Sostituisci gli edifici esistenti
            </label>
          </div>
        )}
        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button type="button" className="secondary" onClick={onClose}>
            Chiudi
          </button>
          <button type="submit" disabled={busy}>
            {busy ? 'Scaricamento…' : 'Scarica'}
          </button>
        </div>
      </form>
    </div>
  )
}

interface PanelProps {
  layers: ReferenceLayer[]
  onChange: (layer: ReferenceLayer, changes: { visible?: boolean; color?: string }) => void
  onDelete: (layer: ReferenceLayer) => void
  readOnly?: boolean
}

/** Elenco degli strati WFS scaricati: visibilità, colore, eliminazione. */
export function ReferenceLayersPanel({ layers, onChange, onDelete, readOnly = false }: PanelProps) {
  if (!layers.length) return null
  return (
    <div className="panel ref-layers">
      <h3>Strati WFS</h3>
      <ul>
        {layers.map((l) => (
          <li key={l.id}>
            <input
              type="checkbox"
              checked={l.visible}
              title={l.visible ? 'Nascondi' : 'Mostra'}
              onChange={(e) => onChange(l, { visible: e.target.checked })}
            />
            <input type="color" value={l.color} title="Colore" disabled={readOnly} onChange={(e) => onChange(l, { color: e.target.value })} />
            <span className="ref-name" title={`${l.source} · ${l.typename}`}>
              {l.name} <span className="muted small">({l.feature_count})</span>
            </span>
            {!readOnly && (
              <button
                className="link danger-text"
                title="Elimina lo strato"
                onClick={() => window.confirm(`Eliminare lo strato ${l.name}?`) && onDelete(l)}
              >
                ✕
              </button>
            )}
          </li>
        ))}
      </ul>
      <p className="muted small">Clic su un elemento per vederne gli attributi.</p>
    </div>
  )
}
