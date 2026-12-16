import { useState } from 'react'
import {
  api, ODF_CAPACITIES, type OdfCapacity, type OdfInfo, type OdfPortRef, type OdfPortSave, type SplicePlan,
} from '../api'
import { FiberLabel } from './SpliceDialog'
import { HelpLink } from '../help'

/** Una fibra si attesta sull'ODF se in questo nodo non è giuntata né già su un ODF. */
const ATTESTABILE = new Set(['libera', 'splitter', 'percorso'])

interface Props {
  projectId: number
  nodeId: number
  plan: SplicePlan
  busy: boolean
  run: (action: () => Promise<SplicePlan | void>) => Promise<boolean>
}

const odfName = (o: { number: number; name: string | null }) => `ODF ${o.number}${o.name ? ` · ${o.name}` : ''}`
const key = (odfId: number, port: number) => `${odfId}:${port}`

/** Cosa c'è su ogni porta degli ODF del nodo: retro (fibra), fronte (bretella, PON, splitter) e note. */
function portMap(plan: SplicePlan) {
  const patchAt = new Map<string, { other: OdfPortRef; notes: string | null }>()
  for (const x of plan.patches) {
    patchAt.set(key(x.a.odf_id, x.a.port), { other: x.b, notes: x.notes })
    patchAt.set(key(x.b.odf_id, x.b.port), { other: x.a, notes: x.notes })
  }
  const backAt = new Map(plan.odfs.flatMap((o) => o.ports.map((p) => [key(o.id, p.port), p] as const)))
  const frontAt = new Map(plan.odfs.flatMap((o) => o.fronts.map((f) => [key(o.id, f.port), f] as const)))
  const frontText = (odfId: number, port: number): string | null => {
    const patch = patchAt.get(key(odfId, port))
    if (patch) return `${odfName({ number: patch.other.odf_number, name: patch.other.odf_name })} · porta ${patch.other.port}`
    return frontAt.get(key(odfId, port))?.label ?? null
  }
  const isUsed = (odfId: number, port: number) =>
    backAt.has(key(odfId, port)) || patchAt.has(key(odfId, port)) || !!frontAt.get(key(odfId, port))?.kind
  return { patchAt, backAt, frontAt, frontText, isUsed }
}
type PortMap = ReturnType<typeof portMap>

/** ODF del nodo: elenco delle porte con retro e fronte, scheda di ogni porta, riempimento in blocco. */
export default function OdfSection({ projectId, nodeId, plan, busy, run }: Props) {
  const [capacity, setCapacity] = useState<OdfCapacity>(48)
  const [name, setName] = useState('')
  const ports = portMap(plan)

  return (
    <section className="odf-section">
      <h3>
        ODF <HelpLink section="giunzioni" />
      </h3>
      {plan.odfs.length === 0 && <p className="muted small">Nessun ODF in questo nodo.</p>}
      {plan.odfs.map((o) => (
        <OdfPanel key={o.id} odf={o} projectId={projectId} plan={plan} ports={ports} busy={busy} run={run} />
      ))}
      <div className="row">
        <select value={capacity} onChange={(e) => setCapacity(Number(e.target.value) as OdfCapacity)}>
          {ODF_CAPACITIES.map((c) => (
            <option key={c} value={c}>
              ODF da {c} porte
            </option>
          ))}
        </select>
        <input placeholder="Nome o posizione (facoltativo)" value={name} maxLength={64} onChange={(e) => setName(e.target.value)} />
        <button
          disabled={busy}
          onClick={async () => {
            if (await run(() => api.addOdf(projectId, nodeId, capacity, name.trim() || null))) setName('')
          }}
        >
          + Aggiungi ODF
        </button>
      </div>
    </section>
  )
}

interface PanelProps {
  odf: OdfInfo
  projectId: number
  plan: SplicePlan
  ports: PortMap
  busy: boolean
  run: Props['run']
}

function OdfPanel({ odf, projectId, plan, ports, busy, run }: PanelProps) {
  const [open, setOpen] = useState(true)
  const [editing, setEditing] = useState<number | null>(null)
  const [filling, setFilling] = useState(false)
  const [onlyUsed, setOnlyUsed] = useState(false)
  const [renaming, setRenaming] = useState<string | null>(null)

  const all = Array.from({ length: odf.capacity }, (_, i) => i + 1)
  const used = all.filter((p) => ports.isUsed(odf.id, p)).length
  const shown = onlyUsed ? all.filter((p) => ports.isUsed(odf.id, p)) : all
  const label = odfName(odf)

  return (
    <section className="tray odf odf-card">
      <div className="odf-card-head">
        <button className="link odf-toggle" onClick={() => setOpen(!open)} title={open ? 'Chiudi l’elenco delle porte' : 'Apri l’elenco delle porte'}>
          {open ? '▾' : '▸'}
        </button>
        <div className="odf-title">
          <span className="odf-kicker">▦ ODF {odf.number}</span>
          <strong>{odf.name || 'Senza nome'}</strong>
          <span className={`muted small ${used >= odf.capacity ? 'full' : ''}`}>
            {used} di {odf.capacity} porte usate
          </span>
        </div>
        <div className="odf-card-actions">
          <select
            value={odf.capacity}
            disabled={busy}
            title="Capienza"
            onChange={(e) => run(() => api.updateOdf(projectId, odf.id, { capacity: Number(e.target.value) as OdfCapacity }))}
          >
            {ODF_CAPACITIES.map((c) => (
              <option key={c} value={c}>
                da {c}
              </option>
            ))}
          </select>
          <button
            className="secondary small"
            disabled={busy}
            title="Cambia il nome (o la posizione) dell'ODF"
            onClick={() => setRenaming(renaming === null ? (odf.name ?? '') : null)}
          >
            {renaming !== null ? 'Chiudi' : odf.name ? '✎ Rinomina' : '✎ Dai un nome'}
          </button>
          <button
            className="link danger"
            disabled={busy}
            title="Elimina l'ODF"
            onClick={() => window.confirm(`Eliminare ${label} e i suoi collegamenti?`) && run(() => api.deleteOdf(projectId, odf.id))}
          >
            Elimina
          </button>
        </div>
      </div>
      {renaming !== null && (
        <form
          className="row odf-rename-form"
          onSubmit={async (e) => {
            e.preventDefault()
            if (await run(() => api.updateOdf(projectId, odf.id, { name: renaming.trim() || null }))) setRenaming(null)
          }}
        >
          <input
            autoFocus
            placeholder="Nome o posizione, es. Rack 1 ripiano 2"
            value={renaming}
            maxLength={64}
            onChange={(e) => setRenaming(e.target.value)}
          />
          <button type="submit" disabled={busy}>
            Salva
          </button>
        </form>
      )}

      {open && editing !== null && (
        <PortEditor
          key={editing}
          odf={odf}
          port={editing}
          projectId={projectId}
          plan={plan}
          ports={ports}
          busy={busy}
          run={run}
          onClose={() => setEditing(null)}
        />
      )}

      {open && editing === null && filling && <FillPorts odf={odf} projectId={projectId} plan={plan} busy={busy} run={run} onClose={() => setFilling(false)} />}

      {open && editing === null && !filling && (
        <>
          <div className="odf-list-tools">
            <label className="check small">
              <input type="checkbox" checked={onlyUsed} onChange={(e) => setOnlyUsed(e.target.checked)} /> Solo porte usate
            </label>
            <button className="secondary" disabled={busy} onClick={() => setFilling(true)} title="Attesta in ordine le fibre di un cavo sulle porte">
              ☰ Riempi porte
            </button>
          </div>
          {shown.length === 0 ? (
            <p className="muted small">Nessuna porta usata.</p>
          ) : (
            <ul className="odf-ports">
              {shown.map((p) => {
                const back = ports.backAt.get(key(odf.id, p))
                const front = ports.frontText(odf.id, p)
                const notes = ports.frontAt.get(key(odf.id, p))?.notes
                return (
                  <li key={p}>
                    <button className="odf-port" onClick={() => setEditing(p)} title={`Apri la porta ${p}`}>
                      <span className="odf-port-num">{p}</span>
                      <span className="odf-side">
                        <span className="odf-side-label">Retro</span>
                        {back ? (
                          <span>
                            <strong>{back.end.cable_code}</strong>
                            {back.end.toward && <span className="muted small"> → {back.end.toward}</span>} <FiberLabel f={back.end} />
                          </span>
                        ) : (
                          <span className="muted">Non collegata</span>
                        )}
                      </span>
                      <span className="odf-side">
                        <span className="odf-side-label">Fronte</span>
                        {front ? <span>{front}</span> : <span className="muted">Non collegata</span>}
                        {notes && <span className="muted small odf-port-notes">{notes}</span>}
                      </span>
                      <span className="odf-port-edit" aria-hidden>
                        ✎
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </>
      )}
    </section>
  )
}

type FrontKind = OdfPortSave['front']['kind']

/** Scheda di una porta: retro (fibra del cavo), fronte e note, salvati insieme. */
function PortEditor({ odf, port, projectId, plan, ports, busy, run, onClose }: PanelProps & { port: number; onClose: () => void }) {
  const here = key(odf.id, port)
  const back0 = ports.backAt.get(here)
  const patch0 = ports.patchAt.get(here)
  const front0 = ports.frontAt.get(here)

  const [back, setBack] = useState<{ cable_id: number; fiber: number } | null>(
    back0 ? { cable_id: back0.end.cable_id, fiber: back0.end.fiber } : null,
  )
  const [picking, setPicking] = useState(false)
  const [cableId, setCableId] = useState<number | ''>(back0?.end.cable_id ?? '')
  const [kind, setKind] = useState<FrontKind>(patch0 ? 'odf' : front0?.kind ?? 'nessuno')
  const [oltPort, setOltPort] = useState<number | ''>(front0?.olt_port ?? '')
  const [otherOdf, setOtherOdf] = useState<number | ''>(patch0?.other.odf_id ?? '')
  const [otherPort, setOtherPort] = useState<number | ''>(patch0?.other.port ?? '')
  const [splitterId, setSplitterId] = useState<number | ''>(front0?.splitter_id ?? plan.splitters[0]?.id ?? '')
  const [splitterPort, setSplitterPort] = useState<number | ''>(front0?.splitter_port ?? '')
  const [notes, setNotes] = useState(front0?.notes ?? '')
  const [msg, setMsg] = useState<string | null>(null)

  const cable = plan.cables.find((c) => c.id === cableId)
  const fiberChoices = cable?.fibers.filter((f) => ATTESTABILE.has(f.status) || (back0 && back0.end.cable_id === cable.id && back0.end.fiber === f.fiber)) ?? []
  const backCable = back ? plan.cables.find((c) => c.id === back.cable_id) : undefined
  const backFiber = backCable?.fibers.find((f) => f.fiber === back?.fiber)

  // PON: porte già sul fronte di un'altra porta ODF del nodo.
  const ponTaken = new Map<number, string>()
  for (const o of plan.odfs)
    for (const f of o.fronts)
      if (f.kind === 'pon' && f.olt_port !== null && key(o.id, f.port) !== here) ponTaken.set(f.olt_port, `${odfName(o)} porta ${f.port}`)
  const ponTarget = new Map(plan.pon_ports.map((x) => [x.port, x.target]))
  const ponMax = Math.max(64, ...plan.pon_ports.map((x) => x.port + 8), ...[...ponTaken.keys()].map((n) => n + 8))

  const target = plan.odfs.find((o) => o.id === otherOdf)
  const splitter = plan.splitters.find((s) => s.id === splitterId)
  const splitterTaken = new Map<string, string>()
  for (const o of plan.odfs)
    for (const f of o.fronts)
      if (f.kind === 'splitter' && key(o.id, f.port) !== here) splitterTaken.set(`${f.splitter_id}:${f.splitter_port}`, `${odfName(o)} porta ${f.port}`)

  function otherPortBusy(o: OdfInfo, p: number): string | null {
    if (o.id === odf.id && p === port) return 'questa porta'
    const pa = ports.patchAt.get(key(o.id, p))
    if (pa && key(pa.other.odf_id, pa.other.port) !== here) return 'ha già una bretella'
    if (ports.frontAt.get(key(o.id, p))?.kind) return 'fronte già collegato'
    return null
  }

  async function save() {
    let front: OdfPortSave['front'] = { kind: 'nessuno' }
    if (kind === 'pon') {
      if (oltPort === '') return setMsg('Scegli la porta PON.')
      front = { kind, olt_port: oltPort }
    } else if (kind === 'odf') {
      if (otherOdf === '' || otherPort === '') return setMsg("Scegli l'ODF e la porta.")
      front = { kind, odf_id: otherOdf, port: otherPort }
    } else if (kind === 'splitter') {
      if (splitterId === '' || splitterPort === '') return setMsg('Scegli lo splitter e la sua porta.')
      front = { kind, splitter_id: splitterId, splitter_port: splitterPort }
    }
    setMsg(null)
    if (await run(() => api.saveOdfPort(projectId, odf.id, port, { back, front, notes: notes.trim() || null }))) onClose()
  }

  return (
    <div className="odf-port-editor">
      <button className="link odf-back" onClick={onClose}>
        ‹ Porte
      </button>
      <h4>Porta {port}</h4>

      <div className="odf-field">
        <div className="odf-field-label">Retro</div>
        {back ? (
          <p className="odf-current">
            <strong>{backCable?.code ?? back0?.end.cable_code}</strong>
            {backCable?.toward && <span className="muted small"> → {backCable.toward}</span>}{' '}
            {backFiber ? <FiberLabel f={backFiber} /> : `F${back.fiber}`}
          </p>
        ) : (
          <p className="muted odf-current">Non collegata</p>
        )}
        {picking ? (
          <div className="row odf-pick">
            <select
              value={cableId}
              onChange={(e) => {
                setCableId(e.target.value ? Number(e.target.value) : '')
              }}
            >
              <option value="">Cavo in arrivo…</option>
              {plan.cables.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.code} ({c.fiber_count} fo){c.toward ? ` → ${c.toward}` : ''}
                </option>
              ))}
            </select>
            <select
              value={back && back.cable_id === cableId ? back.fiber : ''}
              disabled={cableId === ''}
              onChange={(e) => {
                if (e.target.value && cableId !== '') {
                  setBack({ cable_id: cableId, fiber: Number(e.target.value) })
                  setPicking(false)
                }
              }}
            >
              <option value="">{cableId === '' ? 'Fibra…' : `Fibra (${fiberChoices.length} libere)`}</option>
              {fiberChoices.map((f) => (
                <option key={f.fiber} value={f.fiber}>
                  T{f.tube} {f.tube_color} · F{f.fiber} {f.color}
                </option>
              ))}
            </select>
            <button className="secondary" onClick={() => setPicking(false)}>
              Annulla
            </button>
          </div>
        ) : (
          <div className="row">
            <button className="secondary" onClick={() => setPicking(true)}>
              {back ? 'Cambia fibra' : 'Scegli una fibra'}
            </button>
            {back && (
              <button className="link danger" onClick={() => setBack(null)}>
                Scollega la fibra
              </button>
            )}
          </div>
        )}
      </div>

      <div className="odf-field">
        <div className="odf-field-label">Fronte</div>
        <select value={kind} onChange={(e) => setKind(e.target.value as FrontKind)}>
          <option value="nessuno">Nessuno</option>
          <option value="pon">Porta PON</option>
          <option value="odf">Porta di un altro ODF (bretella)</option>
          <option value="splitter" disabled={plan.splitters.length === 0}>
            Porta di splitter{plan.splitters.length === 0 ? ' (nessuno splitter nel nodo)' : ''}
          </option>
        </select>
        {kind === 'pon' && (
          <select value={oltPort} onChange={(e) => setOltPort(e.target.value ? Number(e.target.value) : '')}>
            <option value="">Porta PON dell'OLT…</option>
            {Array.from({ length: ponMax }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n} disabled={ponTaken.has(n)}>
                Porta PON {n}
                {ponTarget.has(n) ? ` → ${ponTarget.get(n)}` : ''}
                {ponTaken.has(n) ? ` (già su ${ponTaken.get(n)})` : ''}
              </option>
            ))}
          </select>
        )}
        {kind === 'odf' && (
          <div className="row odf-pick">
            <select
              value={otherOdf}
              onChange={(e) => {
                setOtherOdf(e.target.value ? Number(e.target.value) : '')
                setOtherPort('')
              }}
            >
              <option value="">ODF…</option>
              {plan.odfs.map((o) => (
                <option key={o.id} value={o.id}>
                  {odfName(o)}
                  {o.id === odf.id ? ' (questo)' : ''}
                </option>
              ))}
            </select>
            <select value={otherPort} disabled={!target} onChange={(e) => setOtherPort(e.target.value ? Number(e.target.value) : '')}>
              <option value="">Porta…</option>
              {target &&
                Array.from({ length: target.capacity }, (_, i) => i + 1).map((p) => {
                  const why = otherPortBusy(target, p)
                  const fiber = ports.backAt.get(key(target.id, p))
                  return (
                    <option key={p} value={p} disabled={!!why}>
                      Porta {p}
                      {fiber ? ` (${fiber.end.cable_code} F${fiber.end.fiber} ${fiber.end.color})` : ''}
                      {why ? ` · ${why}` : ''}
                    </option>
                  )
                })}
            </select>
          </div>
        )}
        {kind === 'splitter' && (
          <div className="row odf-pick">
            <select
              value={splitterId}
              onChange={(e) => {
                setSplitterId(e.target.value ? Number(e.target.value) : '')
                setSplitterPort('')
              }}
            >
              {plan.splitters.map((s) => (
                <option key={s.id} value={s.id}>
                  Splitter {s.number} (1:{s.ratio})
                </option>
              ))}
            </select>
            <select value={splitterPort} disabled={!splitter} onChange={(e) => setSplitterPort(e.target.value === '' ? '' : Number(e.target.value))}>
              <option value="">Porta dello splitter…</option>
              {splitter &&
                Array.from({ length: splitter.ratio + 1 }, (_, i) => i).map((n) => {
                  const taken = splitterTaken.get(`${splitter.id}:${n}`)
                  const info = n === 0 ? splitter.input?.source : splitter.outputs.find((o) => o.output === n)?.target
                  return (
                    <option key={n} value={n} disabled={!!taken}>
                      {n === 0 ? 'Ingresso' : `Uscita ${n}`}
                      {info ? ` · ${info}` : ''}
                      {taken ? ` (già su ${taken})` : ''}
                    </option>
                  )
                })}
            </select>
          </div>
        )}
      </div>

      <div className="odf-field">
        <div className="odf-field-label">Note</div>
        <textarea rows={3} value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} placeholder="Es. bretella gialla 2 m, OLT slot 1" />
      </div>

      {msg && <p className="error small">{msg}</p>}
      <div className="row end odf-editor-actions">
        <button className="secondary" onClick={onClose}>
          Annulla
        </button>
        <button disabled={busy} onClick={save}>
          Salva
        </button>
      </div>
    </div>
  )
}

/** Riempi porte: attesta in ordine le fibre libere di un cavo sulle porte libere, da una fibra e una porta. */
function FillPorts({ odf, projectId, plan, busy, run, onClose }: Omit<PanelProps, 'ports'> & { onClose: () => void }) {
  const [cableId, setCableId] = useState<number | ''>('')
  const [fiber, setFiber] = useState<number | ''>('')
  const [port, setPort] = useState<number | ''>('')
  const [count, setCount] = useState<number | ''>('')
  const [msg, setMsg] = useState<string | null>(null)

  const taken = new Set(odf.ports.map((p) => p.port))
  const freePorts = Array.from({ length: odf.capacity }, (_, i) => i + 1).filter((p) => !taken.has(p))
  const cable = plan.cables.find((c) => c.id === cableId)
  const fibers = cable?.fibers.filter((f) => ATTESTABILE.has(f.status)) ?? []

  async function fill() {
    if (cableId === '') return setMsg('Scegli il cavo.')
    setMsg(null)
    const before = odf.used
    await run(async () => {
      const next = await api.connectOdf(projectId, odf.id, {
        cable_id: cableId,
        from_fiber: fiber === '' ? 1 : fiber,
        start_port: port === '' ? 1 : port,
        count: count === '' ? null : count,
      })
      const after = next.odfs.find((o) => o.id === odf.id)?.used ?? before
      setMsg(`✓ Attestate ${after - before} fibre di ${cable?.code} sul retro.`)
      return next
    })
  }

  return (
    <div className="odf-port-editor">
      <button className="link odf-back" onClick={onClose}>
        ‹ Porte
      </button>
      <h4>Riempi porte</h4>
      <p className="muted small">
        Attesta sul retro, in ordine, le fibre libere di un cavo sulle porte libere ({freePorts.length}). Il fronte e le note si danno
        poi porta per porta.
      </p>
      <div className="odf-fill">
        <label>
          Cavo
          <select
            value={cableId}
            onChange={(e) => {
              setCableId(e.target.value ? Number(e.target.value) : '')
              setFiber('')
            }}
          >
            <option value="">Cavo in arrivo…</option>
            {plan.cables.map((c) => (
              <option key={c.id} value={c.id}>
                {c.code} ({c.fiber_count} fo){c.toward ? ` → ${c.toward}` : ''}
              </option>
            ))}
          </select>
        </label>
        <label>
          Dalla fibra
          <select value={fiber} disabled={cableId === ''} onChange={(e) => setFiber(e.target.value ? Number(e.target.value) : '')}>
            <option value="">{cableId === '' ? '—' : `Prima libera (${fibers.length} libere)`}</option>
            {fibers.map((f) => (
              <option key={f.fiber} value={f.fiber}>
                T{f.tube} {f.tube_color} · F{f.fiber} {f.color}
              </option>
            ))}
          </select>
        </label>
        <label>
          Dalla porta
          <select value={port} onChange={(e) => setPort(e.target.value ? Number(e.target.value) : '')}>
            <option value="">Prima libera</option>
            {freePorts.map((p) => (
              <option key={p} value={p}>
                Porta {p}
              </option>
            ))}
          </select>
        </label>
        <label>
          Quante
          <input
            type="number"
            min={1}
            max={144}
            placeholder="Tutte"
            value={count}
            onChange={(e) => setCount(e.target.value ? Math.max(1, Number(e.target.value)) : '')}
          />
        </label>
      </div>
      {msg && <p className={msg.startsWith('✓') ? 'ok small' : 'error small'}>{msg}</p>}
      <div className="row end odf-editor-actions">
        <button className="secondary" onClick={onClose}>
          Chiudi
        </button>
        <button disabled={busy || cableId === '' || freePorts.length === 0} onClick={fill}>
          Riempi
        </button>
      </div>
    </div>
  )
}
