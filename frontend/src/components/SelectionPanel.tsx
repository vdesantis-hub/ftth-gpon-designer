import { useState, type ReactNode } from 'react'
import {
  LAYING_LABELS,
  LAYING_TYPES,
  NODE_LABELS,
  formatMeters,
  type Duct,
  type LayingType,
  type NodeFeature,
  type RouteFeature,
} from '../network'
import type { RoadOptions } from '../api'

type RoadSide = RoadOptions['side']

interface NodeProps {
  node: NodeFeature
  routeCount: number
  onSave: (changes: { code?: string | null; notes: string | null; attributes?: Record<string, unknown> }) => Promise<void>
  onDelete: () => Promise<void>
  /** Il ruolo non può disegnare: codice e porte bloccati, niente Elimina. */
  readOnly?: boolean
  /** Il ruolo può comunque modificare le note (tecnico). */
  canEditNotes?: boolean
  children?: ReactNode
}

export function NodePanel({ node, routeCount, onSave, onDelete, readOnly = false, canEditNotes = true, children }: NodeProps) {
  const p = node.properties
  const initialPorts = String(p.attributes.pon_ports ?? 16)
  const [code, setCode] = useState(p.code ?? '')
  const [notes, setNotes] = useState(p.notes ?? '')
  const [ports, setPorts] = useState(initialPorts)
  const [busy, setBusy] = useState(false)
  const dirty = code !== (p.code ?? '') || notes !== (p.notes ?? '') || (p.kind === 'pop' && ports !== initialPorts)

  async function run(action: () => Promise<void>) {
    setBusy(true)
    try {
      await action()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="panel">
      <h3>{NODE_LABELS[p.kind]}</h3>
      <p className="muted small">
        {routeCount === 0 ? 'Nessuna tratta collegata' : `${routeCount} tratte collegate`}
      </p>
      {node.geometry?.coordinates && (
        <p className="muted small node-coords">
          Coordinate: {node.geometry.coordinates[1].toFixed(6)}, {node.geometry.coordinates[0].toFixed(6)}{' '}
          <a
            href={`https://www.google.com/maps/search/?api=1&query=${node.geometry.coordinates[1]},${node.geometry.coordinates[0]}`}
            target="_blank"
            rel="noopener noreferrer"
            title="Apre il punto in Google Maps (utile per arrivarci col navigatore)"
          >
            Apri in Google Maps
          </a>
        </p>
      )}
      <label>
        Codice
        <input value={code} onChange={(e) => setCode(e.target.value)} maxLength={64} disabled={readOnly} />
      </label>
      {p.kind === 'pop' && (
        <label>
          Porte PON dell'OLT
          <input type="number" min={1} max={256} value={ports} onChange={(e) => setPorts(e.target.value)} disabled={readOnly} />
        </label>
      )}
      <label>
        Note
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} maxLength={1000} disabled={!canEditNotes} />
      </label>
      {canEditNotes && (
      <div className="row end">
        {!readOnly && (
        <button
          className="secondary danger-text"
          disabled={busy}
          onClick={() => window.confirm(`Eliminare ${p.code ?? 'il nodo'}?`) && run(onDelete)}
        >
          Elimina
        </button>
        )}
        <button
          disabled={busy || !dirty}
          title={dirty ? undefined : 'Nessuna modifica da salvare'}
          onClick={() =>
            run(() =>
              onSave(
                readOnly
                  ? { notes: notes.trim() || null }
                  : {
                      code: code.trim() || null,
                      notes: notes.trim() || null,
                      attributes: p.kind === 'pop' ? { ...p.attributes, pon_ports: Number(ports) || 16 } : p.attributes,
                    },
              ),
            )
          }
        >
          Salva
        </button>
      </div>
      )}
      {children}
    </div>
  )
}

interface RouteProps {
  route: RouteFeature
  nodeCode: (id: number | null) => string | null
  onSave: (changes: { laying: LayingType; depth_cm: number | null; notes: string | null; ducts: Duct[] }) => Promise<void>
  onDelete: () => Promise<void>
  /** Riporta la tratta lungo il bordo della strada (se il server offre il servizio), sul lato scelto. */
  onFollowRoads?: (side: RoadSide, distance: number) => Promise<void>
  /** Lato e distanza proposti (gli ultimi usati). */
  roadDefaults?: { side: RoadSide; distance: number }
  /** Mette un pozzetto ogni N metri e divide la tratta. */
  onSplitEvery?: (intervalM: number) => Promise<void>
}

const NEW_DUCT: Duct = { kind: 'minitubo', diameter_mm: 10, color: null, quantity: 1 }

export function RoutePanel({ route, nodeCode, onSave, onDelete, onFollowRoads, roadDefaults, onSplitEvery }: RouteProps) {
  const [every, setEvery] = useState('30')
  const [roadDistance, setRoadDistance] = useState(String(roadDefaults?.distance ?? 3))
  const p = route.properties
  const [laying, setLaying] = useState<LayingType>(p.laying)
  const [depth, setDepth] = useState(p.depth_cm?.toString() ?? '')
  const [notes, setNotes] = useState(p.notes ?? '')
  const [ducts, setDucts] = useState<Duct[]>(p.ducts.map(({ kind, diameter_mm, color, quantity }) => ({ kind, diameter_mm, color, quantity })))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const updateDuct = (i: number, changes: Partial<Duct>) => setDucts((list) => list.map((d, j) => (j === i ? { ...d, ...changes } : d)))

  async function save() {
    setBusy(true)
    setError(null)
    try {
      await onSave({ laying, depth_cm: depth === '' ? null : Number(depth), notes: notes.trim() || null, ducts })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
    } finally {
      setBusy(false)
    }
  }

  const from = nodeCode(p.start_node_id) ?? 'libero'
  const to = nodeCode(p.end_node_id) ?? 'libero'

  return (
    <div className="panel">
      <h3>Tratta · {formatMeters(p.length_m)}</h3>
      <p className="muted small">
        Da {from} a {to}
      </p>
      <label>
        Tipo di posa
        <select value={laying} onChange={(e) => setLaying(e.target.value as LayingType)}>
          {LAYING_TYPES.map((l) => (
            <option key={l} value={l}>
              {LAYING_LABELS[l]}
            </option>
          ))}
        </select>
      </label>
      {laying !== 'aereo' && (
        <label>
          Profondità (cm)
          <input type="number" min={0} value={depth} onChange={(e) => setDepth(e.target.value)} />
        </label>
      )}
      <div className="ducts">
        <div className="ducts-head">
          <span>Tubi e minitubi</span>
          <button className="link" onClick={() => setDucts((list) => [...list, { ...NEW_DUCT }])}>
            + Aggiungi
          </button>
        </div>
        {ducts.length === 0 && <p className="muted small">Nessun tubo.</p>}
        {ducts.map((d, i) => (
          <div className="duct-row" key={i}>
            <input
              type="number"
              min={1}
              title="Quantità"
              value={d.quantity}
              onChange={(e) => updateDuct(i, { quantity: Math.max(1, Number(e.target.value)) })}
            />
            <span>×</span>
            <select value={d.kind} onChange={(e) => updateDuct(i, { kind: e.target.value as Duct['kind'] })}>
              <option value="minitubo">Minitubo</option>
              <option value="tubo">Tubo</option>
            </select>
            <span>Ø</span>
            <input
              type="number"
              min={1}
              title="Diametro in mm"
              value={d.diameter_mm}
              onChange={(e) => updateDuct(i, { diameter_mm: Math.max(1, Number(e.target.value)) })}
            />
            <span>mm</span>
            <input
              placeholder="colore"
              value={d.color ?? ''}
              onChange={(e) => updateDuct(i, { color: e.target.value || null })}
            />
            <button className="link danger" title="Rimuovi" onClick={() => setDucts((list) => list.filter((_, j) => j !== i))}>
              ×
            </button>
          </div>
        ))}
      </div>
      <label>
        Note
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} maxLength={1000} />
      </label>
      {error && <p className="error">{error}</p>}
      <div className="row end">
        <button className="secondary danger-text" disabled={busy} onClick={() => window.confirm('Eliminare la tratta?') && onDelete()}>
          Elimina
        </button>
        <button disabled={busy} onClick={save}>
          Salva
        </button>
      </div>
      {onSplitEvery && (
        <div className="row split-every">
          <span className="small">Pozzetti ogni</span>
          <input type="number" min={5} max={2000} step={1} value={every} onChange={(e) => setEvery(e.target.value)} />
          <span className="small">m</span>
          <button
            className="secondary"
            disabled={busy}
            onClick={() => {
              const n = Number(every)
              if (!(n >= 5)) return window.alert('Scegli una distanza di almeno 5 m')
              const count = Math.floor((route.properties.length_m - 1) / n)
              if (count < 1) return window.alert(`La tratta è lunga ${Math.round(route.properties.length_m)} m: non serve dividerla ogni ${n} m`)
              if (window.confirm(`Inserire ${count} pozzetti ogni ${n} m? La tratta viene divisa in ${count + 1} tratte con gli stessi tubi e dati.`))
                onSplitEvery(n)
            }}
          >
            Inserisci
          </button>
        </div>
      )}
      {onFollowRoads && (
        <div className="follow-roads">
          <div className="row follow-roads-head">
            <span className="small">Aggancia al bordo strada, a</span>
            <input
              type="number"
              min={0.5}
              max={30}
              step={0.5}
              value={roadDistance}
              onChange={(e) => setRoadDistance(e.target.value)}
              aria-label="Distanza dall'asse della strada in metri"
            />
            <span className="small">m dall'asse</span>
          </div>
          <div className="row follow-roads-sides">
            {(['sinistra', 'centro', 'destra'] as RoadSide[]).map((side) => (
              <button
                key={side}
                className={`secondary ${roadDefaults?.side === side ? 'active' : ''}`}
                disabled={busy}
                onClick={async () => {
                  const d = Number(roadDistance)
                  if (side !== 'centro' && !(d >= 0.5 && d <= 30)) return window.alert('Scegli una distanza tra 0,5 e 30 m')
                  setBusy(true)
                  setError(null)
                  try {
                    await onFollowRoads(side, side === 'centro' ? roadDefaults?.distance ?? 3 : d)
                  } catch (err) {
                    setError(err instanceof Error ? err.message : 'Errore')
                  } finally {
                    setBusy(false)
                  }
                }}
              >
                {side === 'sinistra' ? '◀ Lato sinistro' : side === 'destra' ? 'Lato destro ▶' : 'Al centro'}
              </button>
            ))}
          </div>
          <p className="muted small">
            Sinistra e destra guardando nel verso della tratta, da {nodeCode(p.start_node_id) ?? 'inizio'} verso{' '}
            {nodeCode(p.end_node_id) ?? 'fine'}: le frecce gialle sulla mappa lo indicano. Puoi ripetere per cambiare lato.
          </p>
        </div>
      )}
    </div>
  )
}
