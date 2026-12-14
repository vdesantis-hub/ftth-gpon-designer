import { useEffect, useState } from 'react'
import OdfSection from './OdfSection'
import Attachments from './Attachments'
import { api, type FiberInfo, type SpliceEnd, type SpliceInfo, type SplicePlan, type TrayCapacity } from '../api'

const CAPACITIES: TrayCapacity[] = [6, 12, 24]

function Dot({ hex, title }: { hex: string; title: string }) {
  return <span className="fiber-dot" style={{ background: hex }} title={title} />
}

export function FiberLabel({ f }: { f: FiberInfo }) {
  return (
    <span className="fiber-label">
      <Dot hex={f.tube_hex} title={`Tubetto ${f.tube} ${f.tube_color}`} />T{f.tube}
      <Dot hex={f.hex} title={`Fibra ${f.fiber} ${f.color}`} />F{f.fiber} <span className="muted">{f.color}</span>
    </span>
  )
}

function EndCell({ end }: { end: SpliceEnd }) {
  return (
    <td>
      <strong>{end.cable_code}</strong>
      {end.toward && <span className="muted small"> → {end.toward}</span>}
      <br />
      <FiberLabel f={end} />
    </td>
  )
}

interface Props {
  projectId: number
  nodeId: number
  onClose: () => void
  /** Solo consultazione: si vede e si scarica il piano, senza modificarlo. */
  readOnly?: boolean
}

export default function SpliceDialog({ projectId, nodeId, onClose, readOnly = false }: Props) {
  const [plan, setPlan] = useState<SplicePlan | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [cableA, setCableA] = useState<number | ''>('')
  const [fiberA, setFiberA] = useState<number | ''>('')
  const [cableB, setCableB] = useState<number | ''>('')
  const [fiberB, setFiberB] = useState<number | ''>('')
  const [trayId, setTrayId] = useState<number | ''>('')
  const [notes, setNotes] = useState('')
  const [formMsg, setFormMsg] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    let cancelled = false
    api.splicePlan(projectId, nodeId).then(
      (p) => !cancelled && setPlan(p),
      (err: Error) => !cancelled && setError(err.message),
    )
    return () => {
      cancelled = true
    }
  }, [projectId, nodeId])

  async function run(action: () => Promise<SplicePlan | void>) {
    setBusy(true)
    setError(null)
    try {
      const next = await action()
      if (next) setPlan(next)
      return true
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
      return false
    } finally {
      setBusy(false)
    }
  }

  const freeFibers = (cableId: number | '') =>
    plan?.cables.find((c) => c.id === cableId)?.fibers.filter((f) => f.status === 'libera') ?? []

  async function addSplice() {
    if (cableA === '' || fiberA === '' || cableB === '' || fiberB === '') {
      setFormMsg({ ok: false, text: 'Scegli cavo e fibra libera sia in "Da" sia in "A".' })
      return
    }
    setBusy(true)
    setFormMsg(null)
    try {
      const next = await api.addSplice(projectId, nodeId, {
        a: { cable_id: cableA, fiber: fiberA },
        b: { cable_id: cableB, fiber: fiberB },
        tray_id: trayId === '' ? null : trayId,
        notes: notes.trim() || null,
      })
      setPlan(next)
      const added = next.splices.find(
        (s) => s.kind === 'manuale' && s.a.cable_id === cableA && s.a.fiber === fiberA && s.b.cable_id === cableB && s.b.fiber === fiberB,
      )
      setFormMsg({
        ok: true,
        text: added?.tray_number
          ? `Giunzione aggiunta nella cartella ${added.tray_number}, posizione ${added.position}.`
          : 'Giunzione aggiunta, senza cartella: aggiungi una cartella o liberane un posto.',
      })
      setFiberA('')
      setFiberB('')
      setNotes('')
    } catch (err) {
      setFormMsg({ ok: false, text: err instanceof Error ? err.message : 'Errore' })
    } finally {
      setBusy(false)
    }
  }

  function moveTo(s: SpliceInfo, value: string) {
    if (value === '') return run(() => api.moveSplice(projectId, s.id, { tray_id: null }))
    const [tray, position] = value.split(':').map(Number)
    return run(() => api.moveSplice(projectId, s.id, { tray_id: tray, position }))
  }

  const freeSlots = (s: SpliceInfo) => {
    if (!plan) return []
    const taken = new Set(plan.splices.filter((o) => o.id !== s.id && o.tray_id).map((o) => `${o.tray_id}:${o.position}`))
    return plan.trays.flatMap((t) =>
      Array.from({ length: t.capacity }, (_, i) => `${t.id}:${i + 1}`)
        .filter((k) => !taken.has(k))
        .map((k) => ({ value: k, label: `Cartella ${t.number} · pos. ${k.split(':')[1]}` })),
    )
  }

  const unassigned = plan?.splices.filter((s) => s.tray_id === null) ?? []

  const spliceRow = (s: SpliceInfo) => (
    <tr key={s.id}>
      <td className="pos">{s.position ?? '—'}</td>
      <EndCell end={s.a} />
      <EndCell end={s.b} />
      <td>
        <span className={`tag ${s.kind}`}>{s.kind === 'auto' ? 'percorso' : 'manuale'}</span>
        {s.notes && <div className="muted small">{s.notes}</div>}
      </td>
      <td className="actions">
        <select
          value={s.tray_id ? `${s.tray_id}:${s.position}` : ''}
          disabled={busy}
          title="Sposta"
          onChange={(e) => moveTo(s, e.target.value)}
        >
          <option value="">Senza cartella</option>
          {freeSlots(s).map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        {s.kind === 'manuale' && (
          <button
            className="link danger"
            disabled={busy}
            title="Elimina la giunzione"
            onClick={() => window.confirm('Eliminare la giunzione?') && run(() => api.deleteSplice(projectId, s.id))}
          >
            ×
          </button>
        )}
      </td>
    </tr>
  )

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="card dialog splice-dialog" onClick={(e) => e.stopPropagation()}>
        <div className="splice-head">
          <h2>Giunzioni e ODF · {plan?.node_code ?? ''}</h2>
          <div className="row">
            {!readOnly && CAPACITIES.map((c) => (
              <button key={c} className="secondary" disabled={busy || !plan} onClick={() => run(() => api.addTray(projectId, nodeId, c))}>
                + Cartella da {c}
              </button>
            ))}
            <button className="secondary" disabled={!plan} onClick={() => run(() => api.downloadSplices(projectId, nodeId))}>
              Piano in Excel
            </button>
          </div>
        </div>
        {!plan && !error && <p className="muted">Caricamento…</p>}
        {error && <p className="error">{error}</p>}
        {plan?.conflicts.map((c) => (
          <p key={c.message} className="error small">
            {c.message}
          </p>
        ))}

        <fieldset className="plain" disabled={readOnly}>
        {plan && (
          <>
            {plan.trays.length === 0 && (
              <p className="muted">Nessuna cartella: aggiungine una, le giunzioni dei percorsi ottici vengono sistemate in automatico.</p>
            )}
            {plan.trays.map((t) => {
              const rows = plan.splices.filter((s) => s.tray_id === t.id)
              return (
                <section key={t.id} className="tray">
                  <div className="tray-head">
                    <strong>Cartella {t.number}</strong>
                    <span className={`muted small ${t.used >= t.capacity ? 'full' : ''}`}>
                      {t.used}/{t.capacity} giunti
                    </span>
                    <select
                      value={t.capacity}
                      disabled={busy}
                      title="Capienza"
                      onChange={(e) => run(() => api.updateTray(projectId, t.id, Number(e.target.value) as TrayCapacity))}
                    >
                      {CAPACITIES.map((c) => (
                        <option key={c} value={c}>
                          da {c}
                        </option>
                      ))}
                    </select>
                    <button
                      className="link danger"
                      disabled={busy}
                      title="Elimina la cartella"
                      onClick={() =>
                        window.confirm(`Eliminare la cartella ${t.number}? Le sue giunzioni restano e passano nei posti liberi.`) &&
                        run(() => api.deleteTray(projectId, t.id))
                      }
                    >
                      Elimina
                    </button>
                  </div>
                  {rows.length === 0 ? (
                    <p className="muted small">Vuota.</p>
                  ) : (
                    <table className="splices">
                      <tbody>{rows.map(spliceRow)}</tbody>
                    </table>
                  )}
                  <Attachments projectId={projectId} targetType="tray" targetId={t.id} compact />
                </section>
              )
            })}
            {unassigned.length > 0 && (
              <section className="tray unassigned">
                <div className="tray-head">
                  <strong>Senza cartella</strong>
                  <span className="muted small">{unassigned.length} giunti</span>
                </div>
                <table className="splices">
                  <tbody>{unassigned.map(spliceRow)}</tbody>
                </table>
              </section>
            )}

            <section className="new-splice">
              <h3>Nuova giunzione a mano</h3>
              {plan.cables.length < 1 ? (
                <p className="muted small">Nessun cavo arriva in questo nodo.</p>
              ) : (
                <>
                  <div className="new-splice-grid">
                    <span className="muted small">Da</span>
                    <select value={cableA} onChange={(e) => {
                        setCableA(e.target.value ? Number(e.target.value) : '')
                        setFiberA('')
                      }}>
                      <option value="">Cavo…</option>
                      {plan.cables.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.code} ({c.fiber_count} fo){c.toward ? ` → ${c.toward}` : ''}
                        </option>
                      ))}
                    </select>
                    <select value={fiberA} disabled={cableA === ''} onChange={(e) => setFiberA(e.target.value ? Number(e.target.value) : '')}>
                      <option value="">Fibra libera…</option>
                      {freeFibers(cableA).map((f) => (
                        <option key={f.fiber} value={f.fiber} disabled={cableA === cableB && f.fiber === fiberB}>
                          T{f.tube} {f.tube_color} · F{f.fiber} {f.color}
                        </option>
                      ))}
                    </select>
                    <span className="muted small">A</span>
                    <select value={cableB} onChange={(e) => {
                        setCableB(e.target.value ? Number(e.target.value) : '')
                        setFiberB('')
                      }}>
                      <option value="">Cavo…</option>
                      {plan.cables.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.code} ({c.fiber_count} fo){c.toward ? ` → ${c.toward}` : ''}
                        </option>
                      ))}
                    </select>
                    <select value={fiberB} disabled={cableB === ''} onChange={(e) => setFiberB(e.target.value ? Number(e.target.value) : '')}>
                      <option value="">Fibra libera…</option>
                      {freeFibers(cableB).map((f) => (
                        <option key={f.fiber} value={f.fiber} disabled={cableA === cableB && f.fiber === fiberA}>
                          T{f.tube} {f.tube_color} · F{f.fiber} {f.color}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="row">
                    <select value={trayId} onChange={(e) => setTrayId(e.target.value ? Number(e.target.value) : '')}>
                      <option value="">Prima cartella libera</option>
                      {plan.trays.map((t) => (
                        <option key={t.id} value={t.id} disabled={t.used >= t.capacity}>
                          Cartella {t.number} ({t.used}/{t.capacity})
                        </option>
                      ))}
                    </select>
                    <input placeholder="Note (facoltative)" value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} />
                    <button disabled={busy} onClick={addSplice}>
                      Aggiungi
                    </button>
                  </div>
                  {formMsg && <p className={formMsg.ok ? 'ok small' : 'error small'}>{formMsg.ok ? '✓ ' : ''}{formMsg.text}</p>}
                </>
              )}
            </section>

            <OdfSection projectId={projectId} nodeId={nodeId} plan={plan} busy={busy} run={run} />
          </>
        )}
        </fieldset>
        <div className="row end">
          <button className="secondary" onClick={onClose}>
            Chiudi
          </button>
        </div>
      </div>
    </div>
  )
}
