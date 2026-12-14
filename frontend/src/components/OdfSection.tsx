import { useState } from 'react'
import { api, ODF_CAPACITIES, type OdfCapacity, type OdfInfo, type SplicePlan } from '../api'
import { FiberLabel } from './SpliceDialog'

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
      <h3>ODF</h3>
      {plan.odfs.length === 0 && <p className="muted small">Nessun ODF in questo nodo.</p>}
      {plan.odfs.map((o) => (
        <OdfPanel key={o.id} odf={o} projectId={projectId} plan={plan} busy={busy} run={run} />
      ))}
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

function OdfPanel({ odf, projectId, plan, busy, run }: { odf: OdfInfo } & Omit<Props, 'nodeId'>) {
  const [cableId, setCableId] = useState<number | ''>('')
  const [fiber, setFiber] = useState<number | ''>('')
  const [port, setPort] = useState<number | ''>('')
  const [msg, setMsg] = useState<string | null>(null)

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
          className="link danger"
          disabled={busy}
          title="Elimina l'ODF"
          onClick={() => window.confirm(`Eliminare ${label} e i suoi ${odf.used} collegamenti?`) && run(() => api.deleteOdf(projectId, odf.id))}
        >
          Elimina
        </button>
      </div>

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
