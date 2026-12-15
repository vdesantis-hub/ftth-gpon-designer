import { useState } from 'react'
import { api, ODF_CAPACITIES, type OdfCapacity, type OdfInfo, type OdfPortRef, type SplicePlan } from '../api'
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

/** ODF del nodo: pannelli di porte su cui si attestano le fibre dei cavi in arrivo. */
export default function OdfSection({ projectId, nodeId, plan, busy, run }: Props) {
  const [capacity, setCapacity] = useState<OdfCapacity>(48)
  const [name, setName] = useState('')

  return (
    <section className="odf-section">
      <h3>
        ODF <HelpLink section="giunzioni" />
      </h3>
      {plan.odfs.length === 0 && <p className="muted small">Nessun ODF in questo nodo.</p>}
      {plan.odfs.map((o) => (
        <OdfPanel key={o.id} odf={o} projectId={projectId} plan={plan} busy={busy} run={run} />
      ))}
      {plan.odfs.length > 0 && <Patches projectId={projectId} nodeId={nodeId} plan={plan} busy={busy} run={run} />}
      <div className="row">
        <select value={capacity} onChange={(e) => setCapacity(Number(e.target.value) as OdfCapacity)}>
          {ODF_CAPACITIES.map((c) => (
            <option key={c} value={c}>
              ODF da {c} fibre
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

const portName = (r: OdfPortRef) =>
  `ODF ${r.odf_number} · porta ${r.port}` + (r.end ? ` (${r.end.cable_code} F${r.end.fiber} ${r.end.color})` : ' (vuota)')

/** Bretelle tra porte degli ODF del nodo. */
function Patches({ projectId, nodeId, plan, busy, run }: Props) {
  const [a, setA] = useState('')
  const [b, setB] = useState('')
  const [notes, setNotes] = useState('')

  const patched = new Set(plan.patches.flatMap((x) => [`${x.a.odf_id}:${x.a.port}`, `${x.b.odf_id}:${x.b.port}`]))
  const fiberAt = new Map(plan.odfs.flatMap((o) => o.ports.map((p) => [`${o.id}:${p.port}`, p] as const)))
  // Porte senza bretella: prima quelle con una fibra attestata, poi le vuote.
  const options = plan.odfs.flatMap((o) =>
    Array.from({ length: o.capacity }, (_, i) => i + 1)
      .filter((port) => !patched.has(`${o.id}:${port}`))
      .map((port) => {
        const f = fiberAt.get(`${o.id}:${port}`)
        return {
          value: `${o.id}:${port}`,
          label: `ODF ${o.number} · porta ${port}` + (f ? ` (${f.end.cable_code} F${f.end.fiber} ${f.end.color})` : ' (vuota)'),
        }
      }),
  )

  async function add() {
    if (!a || !b) return
    const [oa, pa] = a.split(':').map(Number)
    const [ob, pb] = b.split(':').map(Number)
    const ok = await run(() =>
      api.addOdfPatch(projectId, nodeId, { a: { odf_id: oa, port: pa }, b: { odf_id: ob, port: pb }, notes: notes.trim() || null }),
    )
    if (ok) {
      setA('')
      setB('')
      setNotes('')
    }
  }

  return (
    <section className="tray odf-patches">
      <div className="tray-head">
        <strong>Bretelle</strong>
        <span className="muted small">{plan.patches.length}</span>
      </div>
      {plan.patches.length === 0 ? (
        <p className="muted small">Nessuna bretella. Una bretella collega due porte, anche di ODF diversi del nodo.</p>
      ) : (
        <table className="splices">
          <tbody>
            {plan.patches.map((x) => (
              <tr key={x.id}>
                <td>{portName(x.a)}</td>
                <td className="pos">↔</td>
                <td>
                  {portName(x.b)}
                  {x.notes && <div className="muted small">{x.notes}</div>}
                </td>
                <td className="actions">
                  <button
                    className="link danger"
                    disabled={busy}
                    title="Togli la bretella"
                    onClick={() => run(() => api.deleteOdfPatch(projectId, x.id))}
                  >
                    ×
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="odf-connect patch">
        <select value={a} onChange={(e) => setA(e.target.value)}>
          <option value="">Da porta…</option>
          {options.map((o) => (
            <option key={o.value} value={o.value} disabled={o.value === b}>
              {o.label}
            </option>
          ))}
        </select>
        <select value={b} onChange={(e) => setB(e.target.value)}>
          <option value="">A porta…</option>
          {options.map((o) => (
            <option key={o.value} value={o.value} disabled={o.value === a}>
              {o.label}
            </option>
          ))}
        </select>
        <input placeholder="Note (facoltative)" value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} />
        <button disabled={busy || !a || !b} onClick={add}>
          Aggiungi bretella
        </button>
      </div>
    </section>
  )
}

function OdfPanel({ odf, projectId, plan, busy, run }: { odf: OdfInfo } & Omit<Props, 'nodeId'>) {
  const [cableId, setCableId] = useState<number | ''>('')
  const [fiber, setFiber] = useState<number | ''>('')
  const [port, setPort] = useState<number | ''>('')
  const [msg, setMsg] = useState<string | null>(null)
  const [renaming, setRenaming] = useState<string | null>(null)

  const taken = new Set(odf.ports.map((p) => p.port))
  const freePorts = Array.from({ length: odf.capacity }, (_, i) => i + 1).filter((p) => !taken.has(p))
  const cable = plan.cables.find((c) => c.id === cableId)
  const fibers = cable?.fibers.filter((f) => ATTESTABILE.has(f.status)) ?? []
  const label = `ODF ${odf.number}${odf.name ? ` · ${odf.name}` : ''}`

  async function connectAll() {
    if (cableId === '') return setMsg('Scegli il cavo da attestare.')
    setMsg(null)
    const before = odf.used
    const ok = await run(async () => {
      const next = await api.connectOdf(projectId, odf.id, {
        cable_id: cableId,
        from_fiber: fiber === '' ? 1 : fiber,
        start_port: port === '' ? 1 : port,
      })
      const after = next.odfs.find((o) => o.id === odf.id)?.used ?? before
      setMsg(`Attestate ${after - before} fibre di ${cable?.code}.`)
      return next
    })
    if (ok) {
      setFiber('')
      setPort('')
    }
  }

  async function connectOne() {
    if (cableId === '' || fiber === '') return setMsg('Scegli cavo e fibra (e se vuoi la porta).')
    setMsg(null)
    if (await run(() => api.addOdfPort(projectId, odf.id, { cable_id: cableId, fiber, port: port === '' ? null : port }))) {
      setFiber('')
      setPort('')
    }
  }

  return (
    <section className="tray odf">
      <div className="tray-head">
        <strong>{label}</strong>
        <span className={`muted small ${odf.used >= odf.capacity ? 'full' : ''}`}>
          {odf.used}/{odf.capacity} porte
        </span>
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
          className="secondary small odf-rename"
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
          onClick={() => window.confirm(`Eliminare ${label} e i suoi ${odf.used} collegamenti?`) && run(() => api.deleteOdf(projectId, odf.id))}
        >
          Elimina
        </button>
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

      {odf.ports.length === 0 ? (
        <p className="muted small">Nessuna fibra attestata.</p>
      ) : (
        <table className="splices">
          <tbody>
            {odf.ports.map((p) => (
              <tr key={p.id}>
                <td className="pos" title="Porta">
                  {p.port}
                </td>
                <td>
                  <strong>{p.end.cable_code}</strong>
                  {p.end.toward && <span className="muted small"> → {p.end.toward}</span>}
                  {p.notes && <div className="muted small">{p.notes}</div>}
                </td>
                <td>
                  <FiberLabel f={p.end} />
                </td>
                <td className="actions">
                  <button
                    className="link danger"
                    disabled={busy}
                    title="Scollega la fibra dalla porta"
                    onClick={() => run(() => api.deleteOdfPort(projectId, p.id))}
                  >
                    ×
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {freePorts.length > 0 && (
        <div className="odf-connect">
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
          <select value={fiber} disabled={cableId === ''} onChange={(e) => setFiber(e.target.value ? Number(e.target.value) : '')}>
            <option value="">{cableId === '' ? 'Fibra…' : `Dalla prima libera (${fibers.length})`}</option>
            {fibers.map((f) => (
              <option key={f.fiber} value={f.fiber}>
                T{f.tube} {f.tube_color} · F{f.fiber} {f.color}
              </option>
            ))}
          </select>
          <select value={port} onChange={(e) => setPort(e.target.value ? Number(e.target.value) : '')}>
            <option value="">Prima porta libera</option>
            {freePorts.map((p) => (
              <option key={p} value={p}>
                Porta {p}
              </option>
            ))}
          </select>
          <button className="secondary" disabled={busy || cableId === ''} onClick={connectAll} title="Attesta in ordine tutte le fibre libere del cavo">
            Collega tutto il cavo
          </button>
          <button disabled={busy || cableId === '' || fiber === ''} onClick={connectOne} title="Attesta solo la fibra scelta">
            Collega la fibra
          </button>
        </div>
      )}
      {msg && <p className="muted small">{msg}</p>}
    </section>
  )
}
