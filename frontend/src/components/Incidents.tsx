import { useEffect, useRef, useState } from 'react'
import Attachments from './Attachments'
import { api, type Impact, type Incident, type IncidentKind, type IncidentStatus, type IncidentTarget } from '../api'
import type { Coordinate } from '../network'
import { HelpLink } from '../help'

const STATUS_LABELS: Record<IncidentStatus, string> = { aperto: 'Aperto', in_corso: 'In corso', chiuso: 'Chiuso' }

const when = (at: string) =>
  new Date(at.endsWith('Z') || at.includes('+') ? at : `${at}Z`).toLocaleString('it-IT', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' })

function ImpactSummary({ impact }: { impact: Impact | null }) {
  if (!impact) return <p className="muted small">Calcolo i clienti coinvolti…</p>
  if (!impact.buildings) return <p className="muted small">Nessun cliente collegato passa da qui.</p>
  return (
    <div className="impact">
      <p>
        <strong>{impact.buildings}</strong> edifici coinvolti, <strong>{impact.units}</strong> unità immobiliari.
      </p>
      <ul className="impact-list small">
        {impact.list.slice(0, 50).map((b) => (
          <li key={b.building_id}>
            {b.address ?? `Edificio ${b.building_id}`} · {b.units} UI{b.pte_code ? ` · ${b.pte_code}` : ''}
          </li>
        ))}
        {impact.list.length > 50 && <li className="muted">e altri {impact.buildings - 50}</li>}
      </ul>
    </div>
  )
}

interface NewProps {
  projectId: number
  target: IncidentTarget
  label: string
  fiberCount?: number
  coordinates?: Coordinate | null
  onClose: () => void
  onCreated: (incident: Incident) => void
  onImpact: (buildingIds: number[]) => void
}

/** Segnala un guasto o un intervento su un nodo, una tratta o un cavo, con i clienti coinvolti. */
export function NewIncidentDialog({ projectId, target, label, fiberCount, coordinates, onClose, onCreated, onImpact }: NewProps) {
  const [kind, setKind] = useState<IncidentKind>('guasto')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [fiber, setFiber] = useState('')
  const [markFaulty, setMarkFaulty] = useState(true)
  const [impact, setImpact] = useState<{ key: string; value: Impact } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const fiberNum = fiber && Number(fiber) >= 1 ? Number(fiber) : undefined
  const full: IncidentTarget = { ...target, fiber: target.cable_id ? fiberNum : undefined }
  const key = JSON.stringify(full)
  const onImpactRef = useRef(onImpact)
  useEffect(() => {
    onImpactRef.current = onImpact
  })

  useEffect(() => {
    let stale = false
    api
      .impact(projectId, JSON.parse(key) as IncidentTarget)
      .then((value) => {
        if (stale) return
        setImpact({ key, value })
        onImpactRef.current(value.building_ids)
      })
      .catch((e: Error) => !stale && setError(e.message))
    return () => {
      stale = true
    }
  }, [projectId, key])

  async function save() {
    setBusy(true)
    setError(null)
    try {
      onCreated(
        await api.createIncident(projectId, {
          ...full,
          kind,
          title: title.trim(),
          description: description.trim() || null,
          coordinates: coordinates ?? null,
          mark_faulty: markFaulty,
        }),
      )
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="card dialog incident-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>Guasto o intervento · {label}</h2>
        <div className="kind-choice">
          <label className="check">
            <input type="radio" checked={kind === 'guasto'} onChange={() => setKind('guasto')} /> Guasto
          </label>
          <label className="check">
            <input type="radio" checked={kind === 'intervento'} onChange={() => setKind('intervento')} /> Intervento programmato
          </label>
        </div>
        <label>
          Titolo
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="Es. cavo tranciato durante uno scavo" autoFocus />
        </label>
        <label>
          Descrizione
          <textarea value={description} onChange={(e) => setDescription(e.target.value)} rows={3} maxLength={4000} />
        </label>
        {target.cable_id && fiberCount && (
          <label>
            Fibra (vuoto = tutto il cavo)
            <input type="number" min={1} max={fiberCount} value={fiber} onChange={(e) => setFiber(e.target.value)} />
          </label>
        )}
        {kind === 'guasto' && (
          <label className="check">
            <input type="checkbox" checked={markFaulty} onChange={(e) => setMarkFaulty(e.target.checked)} />
            Metti l'elemento nello stato "Guasto"
          </label>
        )}
        <ImpactSummary impact={impact?.key === key ? impact.value : null} />
        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button className="secondary" onClick={onClose} disabled={busy}>
            Annulla
          </button>
          <button onClick={save} disabled={busy || !title.trim()}>
            {busy ? 'Salvo…' : kind === 'guasto' ? 'Segnala guasto' : 'Registra intervento'}
          </button>
        </div>
      </div>
    </div>
  )
}

interface ListProps {
  projectId: number
  incidents: Incident[]
  canEdit: boolean
  canDelete: boolean
  onClose: () => void
  onChanged: () => void
  onShow: (incident: Incident, buildingIds: number[]) => void
}

/** Elenco di guasti e interventi, aperti e chiusi. */
export function IncidentsDialog({ projectId, incidents, canEdit, canDelete, onClose, onChanged, onShow }: ListProps) {
  const [showClosed, setShowClosed] = useState(false)
  const [closing, setClosing] = useState<number | null>(null)
  const [resolution, setResolution] = useState('')
  const [restore, setRestore] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const list = incidents.filter((i) => showClosed || i.status !== 'chiuso')

  async function run(action: () => Promise<unknown>) {
    setError(null)
    try {
      await action()
      onChanged()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="card dialog history-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>
          Guasti e interventi <HelpLink section="guasti" />
        </h2>
        <label className="check">
          <input type="checkbox" checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)} /> Mostra anche quelli chiusi
        </label>
        {error && <p className="error">{error}</p>}
        {list.length === 0 ? (
          <p className="muted">Nessun guasto o intervento {showClosed ? 'registrato' : 'aperto'}.</p>
        ) : (
          <ul className="history-list incident-list">
            {list.map((i) => (
              <li key={i.id} className={i.status === 'chiuso' ? 'undone' : ''}>
                <div className="history-when muted small">
                  {i.kind === 'guasto' ? 'Guasto' : 'Intervento'} · {STATUS_LABELS[i.status]} · {when(i.opened_at)} · {i.opened_by ?? ''}
                  {i.closed_at && ` · chiuso il ${when(i.closed_at)}`}
                </div>
                <div className="history-text">
                  <strong>{i.title}</strong>
                  {i.target && ` · ${i.target.label}`} · {i.affected_buildings} edifici, {i.affected_units} UI
                  {i.description && <div className="small">{i.description}</div>}
                  {i.resolution && <div className="small">Soluzione: {i.resolution}</div>}
                  <Attachments projectId={projectId} targetType="incident" targetId={i.id} compact />
                  {closing === i.id && (
                    <div className="incident-close">
                      <textarea placeholder="Cosa è stato fatto" value={resolution} onChange={(e) => setResolution(e.target.value)} rows={2} maxLength={4000} />
                      {i.kind === 'guasto' && (
                        <label className="check small">
                          <input type="checkbox" checked={restore} onChange={(e) => setRestore(e.target.checked)} /> Rimetti l'elemento in esercizio
                        </label>
                      )}
                      <div className="row">
                        <button
                          onClick={() =>
                            run(async () => {
                              await api.updateIncident(projectId, i.id, { status: 'chiuso', resolution: resolution.trim() || null, restore_service: restore })
                              setClosing(null)
                            })
                          }
                        >
                          Chiudi {i.kind}
                        </button>
                        <button className="secondary" onClick={() => setClosing(null)}>
                          Annulla
                        </button>
                      </div>
                    </div>
                  )}
                </div>
                <div className="incident-actions">
                  <button className="link" onClick={() => api.incidentImpact(projectId, i.id).then((imp) => onShow(i, imp.building_ids))}>
                    Mostra
                  </button>
                  {canEdit && i.status === 'aperto' && (
                    <button className="link" onClick={() => run(() => api.updateIncident(projectId, i.id, { status: 'in_corso' }))}>
                      In corso
                    </button>
                  )}
                  {canEdit && i.status !== 'chiuso' && closing !== i.id && (
                    <button
                      className="link"
                      onClick={() => {
                        setClosing(i.id)
                        setResolution('')
                        setRestore(true)
                      }}
                    >
                      Chiudi
                    </button>
                  )}
                  {canEdit && i.status === 'chiuso' && (
                    <button className="link" onClick={() => run(() => api.updateIncident(projectId, i.id, { status: 'aperto' }))}>
                      Riapri
                    </button>
                  )}
                  {canDelete && (
                    <button
                      className="link danger"
                      onClick={() => window.confirm(`Eliminare "${i.title}" dall'elenco?`) && run(() => api.deleteIncident(projectId, i.id))}
                    >
                      Elimina
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
        <div className="row end">
          <button className="secondary" onClick={onClose}>
            Chiudi
          </button>
        </div>
      </div>
    </div>
  )
}
