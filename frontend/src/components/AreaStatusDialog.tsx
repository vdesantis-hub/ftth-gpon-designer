import { useEffect, useState } from 'react'
import { api, type AreaStatusSummary, type AreaStatusType } from '../api'
import { ELEMENT_STATUSES, STATUS_LABELS, type Coordinate, type ElementStatus } from '../network'
import { HelpLink } from '../help'

const TYPES: { id: AreaStatusType; label: string }[] = [
  { id: 'nodi', label: 'Nodi' },
  { id: 'tratte', label: "Tratte interamente dentro l'area" },
  { id: 'cavi', label: "Cavi che passano solo dentro l'area" },
]

interface Props {
  projectId: number
  area: Coordinate[]
  onRedraw: () => void
  onClose: () => void
  onDone: (summary: AreaStatusSummary) => void
}

export default function AreaStatusDialog({ projectId, area, onRedraw, onClose, onDone }: Props) {
  const [types, setTypes] = useState<AreaStatusType[]>(TYPES.map((t) => t.id))
  const [status, setStatus] = useState<ElementStatus>('in_esercizio')
  const [preview, setPreview] = useState<{ key: string; summary: AreaStatusSummary } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const key = types.join(',')

  useEffect(() => {
    if (!types.length) return
    let stale = false
    api
      .areaStatus(projectId, area, 'progetto', types, false)
      .then((summary) => !stale && setPreview({ key, summary }))
      .catch((e: Error) => !stale && setError(e.message))
    return () => {
      stale = true
    }
  }, [projectId, area, types, key])

  const summary = types.length && preview?.key === key ? preview.summary : null
  const total = summary ? summary.nodi + summary.tratte + summary.cavi : 0

  async function confirm() {
    setBusy(true)
    setError(null)
    try {
      onDone(await api.areaStatus(projectId, area, status, types, true))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="backdrop" onClick={busy ? undefined : onClose}>
      <div className="card dialog area-delete-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>
          Cambia stato nell'area selezionata <HelpLink section="gestione" />
        </h2>
        <p className="muted small">
          Dai lo stesso stato agli elementi dentro l'area disegnata sulla mappa.{' '}
          <button className="link" onClick={onRedraw} disabled={busy}>
            Ridisegna l'area
          </button>
        </p>
        <label>
          Nuovo stato
          <select value={status} onChange={(e) => setStatus(e.target.value as ElementStatus)} disabled={busy}>
            {ELEMENT_STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABELS[s]}
              </option>
            ))}
          </select>
        </label>
        <div className="area-delete-types">
          {TYPES.map((t) => (
            <label key={t.id} className="check">
              <input
                type="checkbox"
                checked={types.includes(t.id)}
                disabled={busy}
                onChange={(e) =>
                  setTypes(e.target.checked ? TYPES.map((x) => x.id).filter((id) => id === t.id || types.includes(id)) : types.filter((id) => id !== t.id))
                }
              />
              {t.label}
              {summary && types.includes(t.id) && <strong className="count">{summary[t.id]}</strong>}
            </label>
          ))}
        </div>
        {!types.length ? (
          <p className="muted">Scegli almeno un tipo di elemento.</p>
        ) : !summary ? (
          !error && <p className="muted">Conto gli elementi…</p>
        ) : total === 0 ? (
          <p className="muted">Nell'area non ci sono elementi di questi tipi.</p>
        ) : null}
        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button className="secondary" onClick={onClose} disabled={busy}>
            Annulla
          </button>
          <button onClick={confirm} disabled={busy || !summary || total === 0}>
            {busy ? 'Aggiorno…' : `Imposta "${STATUS_LABELS[status]}" su ${total} elementi`}
          </button>
        </div>
      </div>
    </div>
  )
}
