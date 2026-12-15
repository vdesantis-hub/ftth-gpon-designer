import { useEffect, useRef, useState } from 'react'
import { api, type Attachment, type AttachmentTarget } from '../api'
import { useAuth } from '../auth'
import { HelpLink } from '../help'

const ACCEPT = 'image/*,.pdf,.txt,.csv,.xlsx,.xls,.docx,.doc,.zip,.sor,.heic,.heif'
const size = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1).replace('.', ',')} MB` : `${Math.max(1, Math.round(n / 1024))} kB`)

interface Props {
  projectId: number
  targetType: AttachmentTarget
  targetId: number
  /** Senza cornice di pannello (per esempio dentro la cartella di giunzione). */
  compact?: boolean
}

/** Foto e documenti di un elemento: miniature, caricamento (anche dalla fotocamera del telefono), didascalie. */
export default function Attachments({ projectId, targetType, targetId, compact = false }: Props) {
  const { can, user } = useAuth()
  const canUpload = can('giunzioni')
  const canDraw = can('disegno')
  const [items, setItems] = useState<Attachment[] | null>(null)
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState(!compact)
  const photoInput = useRef<HTMLInputElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!open) return
    let stale = false
    api
      .attachments(projectId, targetType, targetId)
      .then((list) => !stale && setItems(list))
      .catch((e: Error) => !stale && setError(e.message))
    return () => {
      stale = true
    }
  }, [projectId, targetType, targetId, reload, open])

  async function upload(files: FileList | null) {
    if (!files?.length) return
    setError(null)
    const list = Array.from(files)
    try {
      for (const [i, f] of list.entries()) {
        setBusy(list.length > 1 ? `Carico ${i + 1} di ${list.length}…` : 'Carico…')
        await api.uploadAttachment(projectId, targetType, targetId, f)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(null)
      setReload((k) => k + 1)
      if (photoInput.current) photoInput.current.value = ''
      if (fileInput.current) fileInput.current.value = ''
    }
  }

  async function edit(a: Attachment) {
    const caption = window.prompt('Didascalia', a.caption ?? '')
    if (caption === null) return
    try {
      await api.updateAttachment(projectId, a.id, caption.trim() || null)
      setReload((k) => k + 1)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function remove(a: Attachment) {
    if (!window.confirm(`Eliminare "${a.filename}"?`)) return
    try {
      await api.deleteAttachment(projectId, a.id)
      setReload((k) => k + 1)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const body = (
    <>
      {error && <p className="error small">{error}</p>}
      {items && items.length === 0 && <p className="muted small">Nessuna foto o documento.</p>}
      {items && items.length > 0 && (
        <ul className="attachments">
          {items.map((a) => {
            const mine = a.uploaded_by === user?.email
            return (
              <li key={a.id}>
                <a href={api.attachmentUrl(projectId, a.id)} target="_blank" rel="noopener noreferrer" className="attachment-thumb" title={a.filename}>
                  {a.has_thumbnail ? <img src={api.attachmentUrl(projectId, a.id, 'thumbnail')} alt={a.caption ?? a.filename} loading="lazy" /> : <span>{a.filename.split('.').pop()?.toUpperCase()}</span>}
                </a>
                <div className="attachment-info small">
                  <div className="attachment-name">{a.caption ?? a.filename}</div>
                  <div className="muted">
                    {size(a.size)} · {a.uploaded_by ?? ''}
                  </div>
                  <div className="attachment-actions">
                    <a href={api.attachmentUrl(projectId, a.id, 'file', true)}>Scarica</a>
                    {canUpload && (mine || canDraw) && (
                      <>
                        <button className="link" onClick={() => edit(a)}>
                          Didascalia
                        </button>
                        <button className="link danger" onClick={() => remove(a)}>
                          Elimina
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
      )}
      {canUpload && (
        <div className="row attachment-upload">
          <input ref={photoInput} type="file" accept="image/*" capture="environment" hidden onChange={(e) => upload(e.target.files)} />
          <input ref={fileInput} type="file" accept={ACCEPT} multiple hidden onChange={(e) => upload(e.target.files)} />
          <button className="secondary" disabled={!!busy} onClick={() => photoInput.current?.click()}>
            📷 Scatta foto
          </button>
          <button className="secondary" disabled={!!busy} onClick={() => fileInput.current?.click()}>
            📎 Allega file
          </button>
        </div>
      )}
      {busy && <p className="muted small">{busy}</p>}
    </>
  )

  if (compact) {
    return (
      <div className="attachments-compact">
        <button className="link small" onClick={() => setOpen((o) => !o)}>
          {open ? '▾' : '▸'} Foto e documenti{items && items.length ? ` (${items.length})` : ''}
        </button>
        {open && body}
      </div>
    )
  }
  return (
    <div className="panel">
      <h3>
        Foto e documenti <HelpLink section="foto" />
      </h3>
      {body}
    </div>
  )
}
