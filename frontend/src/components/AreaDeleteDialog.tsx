import { useEffect, useState } from 'react'
import { api, type AreaDeleteSummary, type AreaDeleteType } from '../api'
import type { Coordinate } from '../network'
import { HelpLink } from '../help'

const TYPES: { id: AreaDeleteType; label: string }[] = [
  { id: 'nodi', label: 'Nodi (con splitter, cartelle, giunzioni e ODF)' },
  { id: 'tratte', label: "Tratte interamente dentro l'area" },
  { id: 'cavi', label: "Cavi che passano solo dentro l'area" },
  { id: 'edifici', label: 'Edifici e civici' },
]

interface Props {
  projectId: number
  area: Coordinate[]
  onRedraw: () => void
  onClose: () => void
  onDeleted: (summary: AreaDeleteSummary) => void
}

const list = (codes: string[]) => (codes.length > 12 ? `${codes.slice(0, 12).join(', ')} e altri ${codes.length - 12}` : codes.join(', '))

export default function AreaDeleteDialog({ projectId, area, onRedraw, onClose, onDeleted }: Props) {
  const [types, setTypes] = useState<AreaDeleteType[]>(TYPES.map((t) => t.id))
  const [preview, setPreview] = useState<{ key: string; summary: AreaDeleteSummary } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const key = types.join(',')

  useEffect(() => {
    if (!types.length) return
    let stale = false
    api
      .areaDelete(projectId, area, types, false)
      .then((summary) => !stale && setPreview({ key, summary }))
      .catch((e: Error) => !stale && setError(e.message))
    return () => {
      stale = true
    }
  }, [projectId, area, types, key])

  const summary = types.length && preview?.key === key ? preview.summary : null
  const total = summary ? summary.nodi + summary.tratte + summary.cavi + summary.cavi_collegati + summary.edifici : 0

  async function confirm() {
    setBusy(true)
    setError(null)
    try {
      onDeleted(await api.areaDelete(projectId, area, types, true))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="backdrop" onClick={busy ? undefined : onClose}>
      <div className="card dialog area-delete-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>
          Cancella nell'area selezionata <HelpLink section="gestione" />
        </h2>
        <p className="muted small">
          Scegli cosa cancellare dentro l'area disegnata sulla mappa.{' '}
          <button className="link" onClick={onRedraw} disabled={busy}>
            Ridisegna l'area
          </button>
        </p>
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
            </label>
          ))}
        </div>

        {!types.length ? (
          <p className="muted">Scegli almeno un tipo di elemento.</p>
        ) : !summary ? (
          !error && <p className="muted">Conto gli elementi…</p>
        ) : total === 0 ? (
          <p className="muted">Nell'area non c'è niente da cancellare con queste scelte.</p>
        ) : (
          <div className="area-delete-summary">
            <p>Verranno cancellati:</p>
            <ul>
              {types.includes('nodi') && (
                <li>
                  <strong>{summary.nodi}</strong> nodi{summary.codici_nodi.length > 0 && <span className="muted small"> ({list(summary.codici_nodi)})</span>}
                </li>
              )}
              {types.includes('tratte') && (
                <li>
                  <strong>{summary.tratte}</strong> tratte
                </li>
              )}
              {types.includes('cavi') && (
                <li>
                  <strong>{summary.cavi}</strong> cavi{summary.codici_cavi.length > 0 && <span className="muted small"> ({list(summary.codici_cavi)})</span>}
                </li>
              )}
              {summary.cavi_collegati > 0 && (
                <li>
                  <strong>{summary.cavi_collegati}</strong> cavi che escono dall'area ma partono, arrivano o passano da nodi o tratte cancellati
                  <span className="muted small"> ({list(summary.codici_cavi_collegati)})</span>
                </li>
              )}
              {types.includes('edifici') && (
                <li>
                  <strong>{summary.edifici}</strong> edifici
                </li>
              )}
            </ul>
            {summary.percorsi_ottici > 0 && (
              <p className="notice small">
                {summary.percorsi_ottici} percorsi ottici verso i clienti usano questi elementi e verranno scollegati.
              </p>
            )}
            <p className="muted small">Se ti sbagli, rimedi con ↶ Annulla (Ctrl/Cmd+Z) o dallo Storico.</p>
          </div>
        )}
        {error && <p className="error">{error}</p>}

        <div className="row end">
          <button className="secondary" onClick={onClose} disabled={busy}>
            Annulla
          </button>
          <button className="danger" onClick={confirm} disabled={busy || !summary || total === 0}>
            {busy ? 'Cancello…' : 'Cancella definitivamente'}
          </button>
        </div>
      </div>
    </div>
  )
}
