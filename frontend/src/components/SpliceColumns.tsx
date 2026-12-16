import { useEffect, useMemo, useState } from 'react'
import { api, type SpliceEnd, type SpliceInfo, type SplicePlan, type TrayCapacity } from '../api'

/** Vista a colonne del nodo: un cavo a sinistra, la muffola (cartelle e splitter) al centro, un cavo a destra.
 *  Si giunta cliccando una fibra libera da una parte e una dall'altra. */

type Fiber = SplicePlan['cables'][number]['fibers'][number]
type Cable = SplicePlan['cables'][number]
type Side = 'left' | 'right'

const CAPACITIES: TrayCapacity[] = [6, 12, 24]
const key = (cable: number, fiber: number) => `${cable}:${fiber}`

interface Where {
  /** Testo breve di dove va la fibra in questo nodo. */
  text: string
  kind: 'giunzione' | 'odf' | 'splitter'
  splice?: SpliceInfo
  partner?: SpliceEnd
}

function Dot({ hex, title }: { hex: string; title?: string }) {
  return <span className="fiber-dot" style={{ background: hex }} title={title} />
}

function EndShort({ end }: { end: SpliceEnd }) {
  return (
    <span className="col-end">
      <strong>{end.cable_code}</strong> <Dot hex={end.tube_hex} title={`Tubetto ${end.tube} ${end.tube_color}`} />T{end.tube}
      <Dot hex={end.hex} title={`Fibra ${end.fiber} ${end.color}`} />F{end.fiber}
    </span>
  )
}

interface Props {
  projectId: number
  nodeId: number
  plan: SplicePlan
  busy: boolean
  readOnly: boolean
  run: (action: () => Promise<SplicePlan | void>) => Promise<boolean>
}

export default function SpliceColumns({ projectId, nodeId, plan, busy, readOnly, run }: Props) {
  const cables = plan.cables
  const [left, setLeft] = useState<number | null>(cables[0]?.id ?? null)
  const [right, setRight] = useState<number | null>((cables[1] ?? cables[0])?.id ?? null)
  const [picked, setPicked] = useState<{ cable: number; fiber: number } | null>(null)
  const [focus, setFocus] = useState<string | null>(null)
  const [targetTray, setTargetTray] = useState<number | null>(null)
  const [count, setCount] = useState(1)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [open, setOpen] = useState<Record<Side, Set<number>>>({ left: new Set([1]), right: new Set([1]) })

  // Se un cavo sparisce dal nodo, ripiega sul primo disponibile.
  useEffect(() => {
    if (left !== null && !cables.some((c) => c.id === left)) setLeft(cables[0]?.id ?? null)
    if (right !== null && !cables.some((c) => c.id === right)) setRight((cables[1] ?? cables[0])?.id ?? null)
    if (targetTray !== null && !plan.trays.some((t) => t.id === targetTray)) setTargetTray(null)
  }, [cables, left, right, plan.trays, targetTray])

  /** Dove va ogni fibra dei cavi in questo nodo. */
  const where = useMemo(() => {
    const m = new Map<string, Where>()
    for (const s of plan.splices) {
      const text = s.tray_label ? `${s.tray_label}${s.position ? ` · pos. ${s.position}` : ''}` : 'senza cartella'
      m.set(key(s.a.cable_id, s.a.fiber), { text, kind: 'giunzione', splice: s, partner: s.b })
      m.set(key(s.b.cable_id, s.b.fiber), { text, kind: 'giunzione', splice: s, partner: s.a })
    }
    for (const o of plan.odfs)
      for (const p of o.ports)
        m.set(key(p.end.cable_id, p.end.fiber), { text: `ODF ${o.number}${o.name ? ` «${o.name}»` : ''} · porta ${p.port}`, kind: 'odf' })
    for (const sp of plan.splitters) {
      if (sp.input?.end) m.set(key(sp.input.end.cable_id, sp.input.end.fiber), { text: `Splitter ${sp.number} 1:${sp.ratio} · ingresso`, kind: 'splitter' })
      for (const o of sp.outputs)
        if (o.end) m.set(key(o.end.cable_id, o.end.fiber), { text: `Splitter ${sp.number} 1:${sp.ratio} · uscita ${o.output}`, kind: 'splitter' })
    }
    return m
  }, [plan])

  const cableById = (id: number | null) => cables.find((c) => c.id === id) ?? null
  const fiberOf = (cable: number, fiber: number): Fiber | undefined => cableById(cable)?.fibers[fiber - 1]

  /** Evidenzia una fibra e apre il tubetto del suo capo nelle colonne. */
  function show(end: { cable_id: number; fiber: number; tube: number }) {
    setFocus(key(end.cable_id, end.fiber))
    setOpen((o) => ({
      left: left === end.cable_id ? new Set([...o.left, end.tube]) : o.left,
      right: right === end.cable_id ? new Set([...o.right, end.tube]) : o.right,
    }))
    window.setTimeout(() => document.querySelectorAll(`[data-fiber="${key(end.cable_id, end.fiber)}"]`).forEach((el) => el.scrollIntoView({ block: 'nearest', behavior: 'smooth' })), 50)
  }

  async function splice(a: { cable: number; fiber: number }, b: { cable: number; fiber: number }) {
    const pairs: [number, number][] = []
    for (let i = 0; i < count; i++) {
      const fa = fiberOf(a.cable, a.fiber + i)
      const fb = fiberOf(b.cable, b.fiber + i)
      if (!fa || !fb || fa.status !== 'libera' || fb.status !== 'libera') break
      if (a.cable === b.cable && (a.fiber + i === b.fiber || b.fiber + i === a.fiber)) break
      pairs.push([a.fiber + i, b.fiber + i])
    }
    if (pairs.length === 0) {
      setMsg({ ok: false, text: 'Le due fibre devono essere libere.' })
      return
    }
    let done = 0
    let failure: string | null = null
    await run(async () => {
      let last: SplicePlan | undefined
      for (const [fa, fb] of pairs) {
        try {
          last = await api.addSplice(projectId, nodeId, {
            a: { cable_id: a.cable, fiber: fa },
            b: { cable_id: b.cable, fiber: fb },
            tray_id: targetTray,
          })
          done++
        } catch (err) {
          failure = err instanceof Error ? err.message : 'Errore'
          break
        }
      }
      return last
    })
    setPicked(null)
    const ca = cableById(a.cable)?.code
    const cb = cableById(b.cable)?.code
    const text =
      done === 0
        ? failure ?? 'Giunzione non fatta.'
        : `${done === 1 ? 'Giunzione fatta' : `${done} giunzioni fatte`}: ${ca} F${a.fiber}${done > 1 ? `–${a.fiber + done - 1}` : ''} ↔ ${cb} F${b.fiber}${done > 1 ? `–${b.fiber + done - 1}` : ''}.` +
          (count > done ? ` Fermato prima: ${failure ?? 'fibre non libere o finite'}.` : '')
    setMsg({ ok: done > 0, text })
    if (done > 0) setFocus(key(a.cable, a.fiber))
  }

  function clickFiber(cable: Cable, f: Fiber) {
    setMsg(null)
    const w = where.get(key(cable.id, f.fiber))
    if (f.status !== 'libera' || readOnly) {
      if (w?.partner) show(w.partner)
      setFocus(key(cable.id, f.fiber))
      return
    }
    if (!picked) {
      setPicked({ cable: cable.id, fiber: f.fiber })
      setFocus(null)
      return
    }
    if (picked.cable === cable.id && picked.fiber === f.fiber) {
      setPicked(null)
      return
    }
    void splice(picked, { cable: cable.id, fiber: f.fiber })
  }

  const focusSplice = focus ? where.get(focus)?.splice : undefined

  function column(side: Side) {
    const id = side === 'left' ? left : right
    const setId = side === 'left' ? setLeft : setRight
    const cable = cableById(id)
    const tubes = cable ? [...new Set(cable.fibers.map((f) => f.tube))] : []
    const usedAll = cable ? cable.fibers.filter((f) => f.status !== 'libera').length : 0
    return (
      <div className={`col-cable ${side}`}>
        <div className="col-cable-head">
          <select value={id ?? ''} onChange={(e) => setId(e.target.value ? Number(e.target.value) : null)} title="Cavo da mostrare in questa colonna">
            {cables.map((c) => (
              <option key={c.id} value={c.id}>
                {c.code} · {c.fiber_count} fo
              </option>
            ))}
          </select>
          {cable && (
            <div className="col-cable-sub">
              {cable.toward && <span className="muted small">→ {cable.toward}</span>}
              <span className={`col-count ${usedAll >= cable.fiber_count ? 'full' : ''}`}>
                {usedAll}/{cable.fiber_count}
              </span>
            </div>
          )}
        </div>
        {cable &&
          tubes.map((t) => {
            const fibers = cable.fibers.filter((f) => f.tube === t)
            const used = fibers.filter((f) => f.status !== 'libera').length
            const isOpen = open[side].has(t)
            const first = fibers[0]
            return (
              <div key={t} className="col-tube">
                <button
                  className="col-tube-head"
                  onClick={() =>
                    setOpen((o) => {
                      const next = new Set(o[side])
                      if (next.has(t)) next.delete(t)
                      else next.add(t)
                      return { ...o, [side]: next }
                    })
                  }
                >
                  <span className={`chev ${isOpen ? 'open' : ''}`}>▸</span>
                  <span>{t}</span>
                  <Dot hex={first.tube_hex} />
                  <span className="tube-name">{first.tube_color}</span>
                  <span className={`muted small ${used >= fibers.length ? 'full' : ''}`}>
                    {used}/{fibers.length} usate
                  </span>
                </button>
                {isOpen &&
                  fibers.map((f) => {
                    const k = key(cable.id, f.fiber)
                    const w = where.get(k)
                    const isPicked = picked?.cable === cable.id && picked.fiber === f.fiber
                    const isFocus = focus === k || (focusSplice !== undefined && w?.splice?.id === focusSplice.id)
                    return (
                      <button
                        key={f.fiber}
                        data-fiber={k}
                        className={`col-fiber st-${f.status} ${isPicked ? 'picked' : ''} ${isFocus ? 'focus' : ''}`}
                        disabled={busy}
                        title={
                          f.status === 'libera'
                            ? readOnly
                              ? 'Fibra libera'
                              : picked
                                ? 'Clicca per giuntarla con la fibra scelta'
                                : 'Clicca per sceglierla, poi clicca la fibra da giuntare'
                            : 'Clicca per vedere l\'altro capo'
                        }
                        onClick={() => clickFiber(cable, f)}
                      >
                        <span className="num">{f.fiber}</span>
                        <Dot hex={f.hex} />
                        <span className="name">{f.color}</span>
                        <span className="where">
                          {w?.partner ? (
                            <>
                              ↔ <EndShort end={w.partner} />
                            </>
                          ) : w ? (
                            w.text
                          ) : f.status === 'percorso' ? (
                            'in un percorso'
                          ) : f.status === 'splitter' ? (
                            'su splitter'
                          ) : null}
                        </span>
                      </button>
                    )
                  })}
              </div>
            )
          })}
      </div>
    )
  }

  const closureName = (id: number | null) => {
    const c = plan.closures.find((x) => x.id === id)
    return c ? `Muffola ${c.number}${c.name ? ` «${c.name}»` : ''}` : null
  }
  const pickedFiber = picked ? fiberOf(picked.cable, picked.fiber) : undefined

  return (
    <div className="splice-columns">
      {!readOnly && (
        <div className={`col-hint ${picked ? 'active' : ''}`}>
          {picked && pickedFiber ? (
            <>
              Fibra scelta: <strong>{cableById(picked.cable)?.code}</strong> <Dot hex={pickedFiber.tube_hex} />T{pickedFiber.tube}{' '}
              <Dot hex={pickedFiber.hex} />F{picked.fiber} {pickedFiber.color}. Ora clicca la fibra libera da giuntare.
              <button className="link" onClick={() => setPicked(null)}>
                Annulla
              </button>
            </>
          ) : (
            <>Clicca una fibra libera, poi quella da giuntare (di solito nell'altra colonna).</>
          )}
          <span className="spacer" />
          <label className="inline small" title="Giunta più fibre di seguito con un clic: 1→1, 2→2...">
            Fibre in fila
            <input type="number" min={1} max={144} value={count} onChange={(e) => setCount(Math.max(1, Number(e.target.value) || 1))} />
          </label>
        </div>
      )}
      {msg && <p className={msg.ok ? 'ok small' : 'error small'}>{msg.ok ? '✓ ' : ''}{msg.text}</p>}
      {cables.length === 0 ? (
        <p className="muted">Nessun cavo arriva in questo nodo.</p>
      ) : (
        <div className="col-grid">
          {column('left')}
          <div className="col-center">
            <div className="col-center-head">
              <span className="closure-dot" />
              <strong>{plan.node_code ?? 'Nodo'}</strong>
              <span className="muted small">
                {plan.closures.length === 0
                  ? plan.trays.length === 0
                    ? 'nessuna cartella'
                    : `${plan.trays.length} cartelle`
                  : plan.closures.map((c) => `Muffola ${c.number}${c.name ? ` «${c.name}»` : ''}`).join(', ')}
              </span>
              <button
                className="link col-swap"
                title="Scambia i cavi delle due colonne"
                onClick={() => {
                  setLeft(right)
                  setRight(left)
                  setOpen((o) => ({ left: o.right, right: o.left }))
                }}
              >
                ⇄
              </button>
            </div>

            {!readOnly && plan.trays.length > 0 && (
              <div className="col-target">
                <span className="muted small">Le nuove giunzioni vanno in</span>
                <select value={targetTray ?? ''} onChange={(e) => setTargetTray(e.target.value ? Number(e.target.value) : null)}>
                  <option value="">prima cartella libera</option>
                  {plan.trays.map((t) => (
                    <option key={t.id} value={t.id} disabled={t.used >= t.capacity}>
                      {t.label} ({t.used}/{t.capacity})
                    </option>
                  ))}
                </select>
              </div>
            )}
            {!readOnly && plan.trays.length === 0 && (
              <div className="col-target">
                <span className="muted small">Nessuna cartella: aggiungine una</span>
                {CAPACITIES.map((c) => (
                  <button key={c} className="secondary small" disabled={busy} onClick={() => run(() => api.addTray(projectId, nodeId, c, plan.closures[0]?.id))}>
                    + da {c}
                  </button>
                ))}
              </div>
            )}

            {plan.trays.map((t) => {
              const rows = plan.splices.filter((s) => s.tray_id === t.id)
              return (
                <div key={t.id} className={`col-tray ${targetTray === t.id ? 'target' : ''}`}>
                  <div className="col-tray-head" onClick={() => !readOnly && setTargetTray(targetTray === t.id ? null : t.id)} title={readOnly ? undefined : 'Clicca per mettere qui le nuove giunzioni'}>
                    <strong>{t.closure_id === null ? t.label : `Cartella ${t.number}`}</strong>
                    {t.closure_id !== null && plan.closures.length > 1 && <span className="muted small">{closureName(t.closure_id)}</span>}
                    <span className={`small ${t.used >= t.capacity ? 'full' : 'muted'}`}>
                      {t.used}/{t.capacity}
                    </span>
                  </div>
                  {rows.map((s) => (
                    <SpliceLine key={s.id} s={s} focus={focusSplice?.id === s.id} busy={busy} readOnly={readOnly} onShow={() => { show(s.a); show(s.b) }} onDelete={() => window.confirm('Togliere la giunzione?') && run(() => api.deleteSplice(projectId, s.id))} />
                  ))}
                </div>
              )
            })}
            {plan.splices.some((s) => s.tray_id === null) && (
              <div className="col-tray loose">
                <div className="col-tray-head">
                  <strong>Senza cartella</strong>
                </div>
                {plan.splices
                  .filter((s) => s.tray_id === null)
                  .map((s) => (
                    <SpliceLine key={s.id} s={s} focus={focusSplice?.id === s.id} busy={busy} readOnly={readOnly} onShow={() => { show(s.a); show(s.b) }} onDelete={() => window.confirm('Togliere la giunzione?') && run(() => api.deleteSplice(projectId, s.id))} />
                  ))}
              </div>
            )}

            {plan.splitters.map((sp) => (
              <div key={sp.id} className="col-splitter">
                <div className="col-splitter-head">
                  <strong>Splitter {sp.number}</strong>
                  <span className="tag">1:{sp.ratio}</span>
                  <span className="muted small">
                    livello {sp.level} · {sp.loss_db.toLocaleString('it-IT')} dB
                  </span>
                </div>
                <div className={`col-port input ${sp.input ? '' : 'free'}`}>
                  <span className="port-name">Ingresso</span>
                  {sp.input ? (
                    <span className="port-to">
                      {sp.input.end ? <EndShort end={sp.input.end} /> : null}
                      <span className="muted small">{sp.input.source}</span>
                    </span>
                  ) : (
                    <span className="muted small">non alimentato</span>
                  )}
                </div>
                {sp.outputs.map((o) => (
                  <div
                    key={o.output}
                    className={`col-port ${o.target ? '' : 'free'}`}
                    onClick={() => o.end && show(o.end)}
                  >
                    <span className="port-name">Uscita {o.output}</span>
                    {o.target ? (
                      <span className="port-to">
                        {o.end ? <EndShort end={o.end} /> : null}
                        <span className="muted small">→ {o.target}</span>
                      </span>
                    ) : (
                      <span className="muted small">libera</span>
                    )}
                  </div>
                ))}
              </div>
            ))}
            {plan.units_served > 0 && (
              <p className="muted small col-units">
                Questo nodo serve {plan.units_served} {plan.units_served === 1 ? 'unità immobiliare' : 'unità immobiliari'} (1 uscita di splitter ciascuna).
              </p>
            )}
            {plan.splitters.length === 0 && plan.trays.length === 0 && plan.splices.length === 0 && (
              <p className="muted small">Vuota. Le giunzioni dei percorsi ottici compaiono qui da sole.</p>
            )}
          </div>
          {column('right')}
        </div>
      )}
    </div>
  )
}

function SpliceLine({
  s,
  focus,
  busy,
  readOnly,
  onShow,
  onDelete,
}: {
  s: SpliceInfo
  focus: boolean
  busy: boolean
  readOnly: boolean
  onShow: () => void
  onDelete: () => void
}) {
  return (
    <div className={`col-splice ${focus ? 'focus' : ''}`} onClick={onShow} title={s.notes ?? 'Clicca per vedere le due fibre nelle colonne'}>
      <span className="pos">{s.position ?? '—'}</span>
      <EndShort end={s.a} />
      <span className="arrow">↔</span>
      <EndShort end={s.b} />
      <span className={`tag ${s.kind}`}>{s.kind === 'auto' ? 'percorso' : 'manuale'}</span>
      {!readOnly && s.kind === 'manuale' && (
        <button
          className="link danger"
          disabled={busy}
          title="Togli la giunzione"
          onClick={(e) => {
            e.stopPropagation()
            onDelete()
          }}
        >
          ×
        </button>
      )}
    </div>
  )
}
