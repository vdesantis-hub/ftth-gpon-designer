import { useEffect, useState } from 'react'
import { api, type ChangeSet, type HistoryTable } from '../api'
import { describeChange } from '../history'
import { HelpLink } from '../help'

const when = (at: string) =>
  new Date(at.endsWith('Z') || at.includes('+') ? at : `${at}Z`).toLocaleString('it-IT', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' })

interface Props {
  projectId: number
  /** Solo le modifiche di un elemento. */
  filter?: { table: HistoryTable; pk: number; label: string }
  canUndoOthers: boolean
  userEmail?: string
  onClose: () => void
  onChanged: (message: string) => void
}

export default function HistoryDialog({ projectId, filter, canUndoOthers, userEmail, onClose, onChanged }: Props) {
  const [items, setItems] = useState<ChangeSet[] | null>(null)
  const [more, setMore] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState<number | null>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let stale = false
    api
      .history(projectId, filter && { table: filter.table, pk: filter.pk })
      .then((list) => {
        if (stale) return
        setItems(list)
        setMore(list.length === 100)
      })
      .catch((e: Error) => !stale && setError(e.message))
    return () => {
      stale = true
    }
  }, [projectId, filter, reload])

  async function loadMore() {
    if (!items?.length) return
    const next = await api.history(projectId, filter && { table: filter.table, pk: filter.pk }, items[items.length - 1].id)
    setItems([...items, ...next])
    setMore(next.length === 100)
  }

  async function act(cs: ChangeSet, redo: boolean) {
    setBusy(cs.id)
    setError(null)
    try {
      await (redo ? api.redo(projectId, cs.id) : api.undo(projectId, cs.id))
      onChanged(redo ? 'Modifica ripristinata' : 'Modifica annullata')
      setReload((k) => k + 1)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="card dialog history-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>
          Storico modifiche{filter ? ` di ${filter.label}` : ''} <HelpLink section="annulla" />
        </h2>
        {error && <p className="error">{error}</p>}
        {!items ? (
          <p className="muted">Caricamento…</p>
        ) : items.length === 0 ? (
          <p className="muted">Nessuna modifica registrata.</p>
        ) : (
          <ul className="history-list">
            {items.map((cs) => {
              const mine = cs.user_email === userEmail
              const allowed = cs.kind === 'modifica' && (mine || canUndoOthers)
              return (
                <li key={cs.id} className={cs.undone ? 'undone' : ''}>
                  <div className="history-when muted small">
                    {when(cs.at)} · {cs.user_email ?? 'utente eliminato'}
                    {cs.undone && ' · annullata'}
                  </div>
                  <div className="history-text">{describeChange(cs)}</div>
                  {allowed && (
                    <button className="link" disabled={busy !== null} onClick={() => act(cs, cs.undone)}>
                      {busy === cs.id ? '…' : cs.undone ? 'Ripristina' : 'Annulla'}
                    </button>
                  )}
                </li>
              )
            })}
          </ul>
        )}
        {more && (
          <button className="link" onClick={loadMore}>
            Mostra le precedenti
          </button>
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
