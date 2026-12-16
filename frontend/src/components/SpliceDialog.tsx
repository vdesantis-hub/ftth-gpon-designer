import { useEffect, useState, type ReactNode } from 'react'
import OdfSection from './OdfSection'
import SpliceColumns from './SpliceColumns'
import Attachments from './Attachments'
import { api, type ClosureInfo, type FiberInfo, type SpliceEnd, type SpliceInfo, type SplicePlan, type TrayCapacity, type TrayInfo } from '../api'
import { HelpLink } from '../help'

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

interface ClosureFormValues {
  name: string
  model: string
  maxTrays: string
  notes: string
}

function ClosureFields({ v, onChange, autoFocus = false }: { v: ClosureFormValues; onChange: (v: ClosureFormValues) => void; autoFocus?: boolean }) {
  return (
    <div className="closure-fields">
      <label>
        Nome
        <input
          value={v.name}
          maxLength={64}
          placeholder="es. M-Via Roma"
          autoFocus={autoFocus}
          onChange={(e) => onChange({ ...v, name: e.target.value })}
        />
      </label>
      <label>
        Modello
        <input value={v.model} maxLength={64} placeholder="es. 96 fo, a cupola" onChange={(e) => onChange({ ...v, model: e.target.value })} />
      </label>
      <label>
        Cartelle al massimo
        <input
          type="number"
          min={1}
          max={100}
          value={v.maxTrays}
          placeholder="nessun limite"
          onChange={(e) => onChange({ ...v, maxTrays: e.target.value })}
        />
      </label>
      <label className="wide">
        Note
        <input value={v.notes} maxLength={500} onChange={(e) => onChange({ ...v, notes: e.target.value })} />
      </label>
    </div>
  )
}

const closureValues = (c: ClosureInfo): ClosureFormValues => ({
  name: c.name ?? '',
  model: c.model ?? '',
  maxTrays: c.max_trays ? String(c.max_trays) : '',
  notes: c.notes ?? '',
})

const closureBody = (v: ClosureFormValues) => ({
  name: v.name.trim() || null,
  model: v.model.trim() || null,
  max_trays: v.maxTrays ? Number(v.maxTrays) : null,
  notes: v.notes.trim() || null,
})

/** Una muffola del nodo: dati modificabili, pulsanti per le cartelle, poi le sue cartelle. */
function ClosureSection({
  closure,
  busy,
  onSave,
  onDelete,
  onAddTray,
  children,
}: {
  closure: ClosureInfo
  busy: boolean
  onSave: (v: ClosureFormValues) => Promise<boolean>
  onDelete: () => void
  onAddTray: (capacity: TrayCapacity) => void
  children: ReactNode
}) {
  const [editing, setEditing] = useState(false)
  const [values, setValues] = useState(closureValues(closure))
  const full = closure.max_trays !== null && closure.trays >= closure.max_trays
  return (
    <section className="closure">
      <div className="closure-head">
        <span className="closure-dot" />
        <strong>
          Muffola {closure.number}
          {closure.name ? ` «${closure.name}»` : ''}
        </strong>
        {closure.model && <span className="muted small">{closure.model}</span>}
        <span className={`muted small ${full ? 'full' : ''}`}>
          {closure.trays}
          {closure.max_trays ? `/${closure.max_trays}` : ''} {closure.trays === 1 && !closure.max_trays ? 'cartella' : 'cartelle'}
        </span>
        <span className="spacer" />
        <button
          className="secondary small"
          disabled={busy}
          title="Cambia nome, modello, cartelle al massimo e note della muffola"
          onClick={() => {
            setValues(closureValues(closure))
            setEditing((e) => !e)
          }}
        >
          {editing ? 'Chiudi' : closure.name ? '✎ Rinomina e dati' : '✎ Dai un nome'}
        </button>
        <button
          className="link danger"
          disabled={busy}
          title="Toglie la muffola con le sue cartelle"
          onClick={onDelete}
        >
          Elimina
        </button>
      </div>
      {closure.notes && !editing && <p className="muted small">{closure.notes}</p>}
      {editing && (
        <div className="closure-edit">
          <ClosureFields v={values} onChange={setValues} autoFocus />
          <div className="row end">
            <button disabled={busy} onClick={async () => (await onSave(values)) && setEditing(false)}>
              Salva
            </button>
          </div>
        </div>
      )}
      <div className="row closure-add">
        {CAPACITIES.map((c) => (
          <button key={c} className="secondary small" disabled={busy || full} onClick={() => onAddTray(c)}>
            + Cartella da {c}
          </button>
        ))}
      </div>
      {children}
    </section>
  )
}

interface Props {
  projectId: number
  nodeId: number
  onClose: () => void
  /** Solo consultazione: si vede e si scarica il piano, senza modificarlo. */
  readOnly?: boolean
  /** Apre subito il modulo "Nuova muffola". */
  startNewClosure?: boolean
}

export default function SpliceDialog({ projectId, nodeId, onClose, readOnly = false, startNewClosure = false }: Props) {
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
  const [newClosure, setNewClosure] = useState<ClosureFormValues | null>(
    startNewClosure && !readOnly ? { name: '', model: '', maxTrays: '', notes: '' } : null,
  )
  const [newTrays, setNewTrays] = useState('1')
  const [newTrayCapacity, setNewTrayCapacity] = useState<TrayCapacity>(12)
  const [view, setView] = useState<'colonne' | 'elenco'>(() => (localStorage.getItem('splice-view') === 'elenco' ? 'elenco' : 'colonne'))
  const chooseView = (v: 'colonne' | 'elenco') => {
    setView(v)
    localStorage.setItem('splice-view', v)
  }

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
        text: added?.tray_label
          ? `Giunzione aggiunta in ${added.tray_label.toLowerCase()}, posizione ${added.position}.`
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
        .map((k) => ({ value: k, label: `${t.label} · pos. ${k.split(':')[1]}` })),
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

  const trayCard = (t: TrayInfo) => {
    if (!plan) return null
    const rows = plan.splices.filter((s) => s.tray_id === t.id)
    const title = t.closure_id === null ? t.label : `Cartella ${t.number}`
    return (
      <section key={t.id} className="tray">
        <div className="tray-head">
          <strong>{title}</strong>
          <span className={`muted small ${t.used >= t.capacity ? 'full' : ''}`}>
            {t.used}/{t.capacity} giunti
          </span>
          <select
            value={t.capacity}
            disabled={busy}
            title="Capienza"
            onChange={(e) => run(() => api.updateTray(projectId, t.id, { capacity: Number(e.target.value) as TrayCapacity }))}
          >
            {CAPACITIES.map((c) => (
              <option key={c} value={c}>
                da {c}
              </option>
            ))}
          </select>
          {plan.closures.length > 0 && (
            <select
              value={t.closure_id ?? ''}
              disabled={busy}
              title="Sposta la cartella in un'altra muffola"
              onChange={(e) =>
                run(() => api.updateTray(projectId, t.id, { closure_id: e.target.value === '' ? null : Number(e.target.value) }))
              }
            >
              {plan.closures.map((c) => (
                <option key={c.id} value={c.id}>
                  in muffola {c.number}
                </option>
              ))}
              <option value="">fuori dalle muffole</option>
            </select>
          )}
          <button
            className="link danger"
            disabled={busy}
            title="Elimina la cartella"
            onClick={() =>
              window.confirm(`Eliminare ${t.label.toLowerCase()}? Le sue giunzioni restano e passano nei posti liberi.`) &&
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
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <div className={`card dialog splice-dialog ${view === 'colonne' ? 'wide' : ''}`} onClick={(e) => e.stopPropagation()}>
        <div className="splice-head">
          <h2>{plan?.can_have_closures ? 'Muffole, giunzioni e ODF' : 'Giunzioni e ODF'} · {plan?.node_code ?? ''} <HelpLink section="giunzioni" />
          </h2>
          <div className="row">
            <div className="view-switch" role="group" aria-label="Vista">
              <button className={view === 'colonne' ? 'on' : ''} onClick={() => chooseView('colonne')} title="Cavo a sinistra, muffola al centro, cavo a destra: si giunta cliccando le fibre">
                Colonne
              </button>
              <button className={view === 'elenco' ? 'on' : ''} onClick={() => chooseView('elenco')} title="Muffole e cartelle una sotto l'altra, con i dati e gli spostamenti">
                Elenco
              </button>
            </div>
            {!readOnly && plan?.can_have_closures && (
              <button
                className="secondary"
                disabled={busy || newClosure !== null}
                title="Mette una muffola dentro questo nodo"
                onClick={() => setNewClosure({ name: '', model: '', maxTrays: '', notes: '' })}
              >
                + Muffola
              </button>
            )}
            {!readOnly && plan && plan.closures.length === 0 && CAPACITIES.map((c) => (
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
            {plan.trays.length === 0 && plan.closures.length === 0 && (
              <p className="muted">
                {plan.can_have_closures
                  ? 'Nessuna muffola né cartella: metti una muffola o aggiungi una cartella. Le giunzioni dei percorsi ottici vengono sistemate in automatico.'
                  : 'Nessuna cartella: aggiungine una, le giunzioni dei percorsi ottici vengono sistemate in automatico.'}
              </p>
            )}
            {newClosure && (
              <section className="closure new-closure">
                <div className="closure-head">
                  <span className="closure-dot" />
                  <strong>Nuova muffola</strong>
                </div>
                <ClosureFields v={newClosure} onChange={setNewClosure} autoFocus />
                <div className="row">
                  <label className="inline">
                    Cartelle da mettere subito
                    <input type="number" min={0} max={100} value={newTrays} onChange={(e) => setNewTrays(e.target.value)} />
                  </label>
                  <label className="inline">
                    da
                    <select value={newTrayCapacity} onChange={(e) => setNewTrayCapacity(Number(e.target.value) as TrayCapacity)}>
                      {CAPACITIES.map((c) => (
                        <option key={c} value={c}>
                          {c} giunti
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                {plan.closures.length === 0 && plan.trays.length > 0 && (
                  <p className="muted small">Le {plan.trays.length} cartelle già presenti nel nodo entrano in questa muffola.</p>
                )}
                <div className="row end">
                  <button className="secondary" disabled={busy} onClick={() => setNewClosure(null)}>
                    Annulla
                  </button>
                  <button
                    disabled={busy}
                    onClick={async () => {
                      const ok = await run(() =>
                        api.addClosure(projectId, nodeId, {
                          ...closureBody(newClosure),
                          trays: Number(newTrays) || 0,
                          tray_capacity: newTrayCapacity,
                        }),
                      )
                      if (ok) setNewClosure(null)
                    }}
                  >
                    Metti la muffola
                  </button>
                </div>
              </section>
            )}
            {view === 'colonne' && (
              <SpliceColumns projectId={projectId} nodeId={nodeId} plan={plan} busy={busy} readOnly={readOnly} run={run} />
            )}
            {view === 'elenco' && (
            <>
            {plan.closures.map((c) => (
              <ClosureSection
                key={c.id}
                closure={c}
                busy={busy}
                onSave={(v) => run(() => api.updateClosure(projectId, c.id, closureBody(v)))}
                onDelete={() =>
                  window.confirm(
                    `Togliere la muffola ${c.number}${c.name ? ` «${c.name}»` : ''} con le sue ${c.trays} cartelle? Le giunzioni restano nel nodo: quelle dei percorsi tornano nei posti liberi, le altre restano senza cartella.`,
                  ) && run(() => api.deleteClosure(projectId, c.id))
                }
                onAddTray={(capacity) => run(() => api.addTray(projectId, nodeId, capacity, c.id))}
              >
                {plan.trays.filter((t) => t.closure_id === c.id).length === 0 && <p className="muted small">Nessuna cartella.</p>}
                {plan.trays.filter((t) => t.closure_id === c.id).map(trayCard)}
              </ClosureSection>
            ))}
            {plan.closures.length > 0 && plan.trays.some((t) => t.closure_id === null) && (
              <h3 className="loose-trays">Cartelle fuori dalle muffole</h3>
            )}
            {plan.trays.filter((t) => t.closure_id === null).map(trayCard)}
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
                          {t.label} ({t.used}/{t.capacity})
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
            </>
            )}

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
