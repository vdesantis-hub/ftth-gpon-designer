import { useState } from 'react'
import { api, type OtdrResult } from '../api'
import type { Cables, Network } from '../network'
import { HelpLink } from '../help'

interface Props {
  projectId: number
  network: Network | null
  cables: Cables | null
  /** Cavo o edificio selezionato quando si apre. */
  initialCableId?: number
  buildingId?: number | null
  buildingLabel?: string
  canReport: boolean
  onResult: (result: OtdrResult | null) => void
  onReport: (result: OtdrResult) => void
  onClose: () => void
}

const STORAGE = 'ftth.otdr.excess'
const fmt = (m: number) => `${m.toLocaleString('it-IT', { maximumFractionDigits: 1 })} m`

/** Dalla distanza misurata con l'OTDR al punto sulla mappa. */
export default function OtdrDialog({ projectId, network, cables, initialCableId, buildingId, buildingLabel, canReport, onResult, onReport, onClose }: Props) {
  const [mode, setMode] = useState<'cavo' | 'edificio'>(buildingId && !initialCableId ? 'edificio' : 'cavo')
  const [cableId, setCableId] = useState<number | ''>(initialCableId ?? '')
  const cable = cables?.features.find((c) => c.properties.id === cableId)
  const [fromNode, setFromNode] = useState<number | ''>('')
  const [distance, setDistance] = useState('')
  const [excess, setExcess] = useState(() => localStorage.getItem(STORAGE) ?? '0')
  const [result, setResult] = useState<OtdrResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const code = (id: number) => network?.nodes.features.find((n) => n.properties.id === id)?.properties.code ?? `nodo ${id}`
  const from = fromNode || cable?.properties.start_node_id

  async function locate() {
    setBusy(true)
    setError(null)
    localStorage.setItem(STORAGE, excess)
    try {
      const r = await api.otdr(projectId, {
        distance_m: Number(distance),
        excess_pct: Number(excess) || 0,
        ...(mode === 'cavo' ? { cable_id: Number(cableId), from_node_id: from } : { building_id: buildingId! }),
      })
      setResult(r)
      onResult(r)
    } catch (e) {
      setError((e as Error).message)
      setResult(null)
      onResult(null)
    } finally {
      setBusy(false)
    }
  }

  const ready = Number(distance) > 0 && (mode === 'cavo' ? cableId !== '' && from : !!buildingId)

  return (
    <div className="otdr-panel card">
      <div className="otdr-head">
        <h3>
          Ricerca guasto OTDR <HelpLink section="guasti" />
        </h3>
        <button className="link" onClick={onClose} aria-label="Chiudi">
          ✕
        </button>
      </div>
      <div className="kind-choice">
        <label className="check">
          <input type="radio" checked={mode === 'cavo'} onChange={() => setMode('cavo')} /> Lungo un cavo
        </label>
        <label className="check">
          <input type="radio" checked={mode === 'edificio'} onChange={() => setMode('edificio')} /> Dall'OLT a un edificio
        </label>
      </div>
      {mode === 'cavo' ? (
        <>
          <label>
            Cavo
            <select
              value={cableId}
              onChange={(e) => {
                setCableId(e.target.value ? Number(e.target.value) : '')
                setFromNode('')
              }}
            >
              <option value="">Scegli…</option>
              {cables?.features.map((c) => (
                <option key={c.properties.id} value={c.properties.id}>
                  {c.properties.code} · {c.properties.start_code} → {c.properties.end_code}
                </option>
              ))}
            </select>
          </label>
          {cable && (
            <label>
              Strumento collegato in
              <select value={from} onChange={(e) => setFromNode(Number(e.target.value))}>
                <option value={cable.properties.start_node_id}>{code(cable.properties.start_node_id)}</option>
                <option value={cable.properties.end_node_id}>{code(cable.properties.end_node_id)}</option>
              </select>
            </label>
          )}
        </>
      ) : buildingId ? (
        <p className="small">Strumento sulla porta OLT, verso {buildingLabel ?? `l'edificio ${buildingId}`}.</p>
      ) : (
        <p className="muted small">Seleziona un edificio sulla mappa (clic sul suo punto), poi riapri questo pannello.</p>
      )}
      <div className="row otdr-inputs">
        <label>
          Distanza misurata (m)
          <input type="number" min={1} step={0.1} value={distance} onChange={(e) => setDistance(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && ready && locate()} />
        </label>
        <label title="Quanto la fibra è più lunga del cavo (dal datasheet del cavo)">
          Eccesso fibra (%)
          <input type="number" min={0} max={10} step={0.1} value={excess} onChange={(e) => setExcess(e.target.value)} />
        </label>
      </div>
      <button onClick={locate} disabled={!ready || busy}>
        {busy ? 'Calcolo…' : 'Trova sulla mappa'}
      </button>
      {error && <p className="error small">{error}</p>}
      {result && (
        <div className="otdr-result small">
          {result.beyond_end ? (
            <p>
              <strong>La distanza supera la fine del percorso</strong> ({fmt(result.path_length_m)}): il punto segnato è l'ultimo estremo.
            </p>
          ) : (
            <>
              <p>
                {result.where === 'scorta' && <strong>Nella scorta arrotolata in {result.previous_node?.code}. </strong>}
                {result.where === 'collegamento' && <strong>Sul {result.tail_label}. </strong>}
                {result.where === 'tratta' && <strong>Sul cavo {result.cable_code}. </strong>}
              </p>
              {result.previous_node && (
                <p>
                  {fmt(result.previous_node.distance_m)} dopo {result.previous_node.code}
                  {result.next_node && `, ${fmt(result.next_node.distance_m)} prima di ${result.next_node.code}`}.
                </p>
              )}
              <p className="muted">Percorso misurabile: {fmt(result.path_length_m)}.</p>
            </>
          )}
          {canReport && result.cable_id && !result.beyond_end && (
            <button className="secondary" onClick={() => onReport(result)}>
              ⚠ Segnala guasto qui
            </button>
          )}
        </div>
      )}
    </div>
  )
}
