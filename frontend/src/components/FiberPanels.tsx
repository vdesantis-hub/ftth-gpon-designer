import { useState } from 'react'
import { HelpLink } from '../help'
import { BudgetTable } from './DesignPanels'
import { FIBERS_PER_TUBE, TIA_COLORS, colorHex, standardTubeColor } from '../fiberColors'
import {
  formatMeters,
  type CableFeature,
  type NodeKind,
  type OltPorts,
  type OpticalPath,
  type PathStep,
  type SplitterInfo,
} from '../network'

type Source = { olt: { node_id: number; port: number } } | { splitter: { splitter_id: number; output: number } }

interface SplittersProps {
  nodeId: number
  nodeKind: NodeKind
  /** Il nodo contiene una muffola (pozzetto o palo): allora può avere splitter. */
  hasClosure?: boolean
  splitters: SplitterInfo[]
  oltPorts: OltPorts[]
  onAdd: (ratio: number) => Promise<void>
  onDelete: (splitterId: number) => Promise<void>
  onFeed: (splitterId: number, source: Source | null) => Promise<void>
}

/** Opzioni di alimentazione: porte OLT libere e uscite libere degli splitter di altri nodi. */
function sourceOptions(target: SplitterInfo, all: SplitterInfo[], olts: OltPorts[]) {
  const options: { value: string; label: string; source: Source }[] = []
  if (target.level === 1) {
    for (const pop of olts) {
      for (let port = 1; port <= pop.ports; port++) {
        const usedBy = pop.used[String(port)]
        if (usedBy !== undefined && usedBy !== target.id) continue
        options.push({
          value: `olt:${pop.node_id}:${port}`,
          label: `${pop.node_code} · porta PON ${port}`,
          source: { olt: { node_id: pop.node_id, port } },
        })
      }
    }
  } else {
    for (const s of all) {
      if (s.id === target.id || s.level >= target.level) continue
      for (let out = 1; out <= s.ratio; out++) {
        const current = target.source && 'splitter' in target.source && target.source.splitter.splitter_id === s.id && target.source.splitter.output === out
        if (s.used_outputs.includes(out) && !current) continue
        options.push({
          value: `spl:${s.id}:${out}`,
          label: `${s.node_code} · 1:${s.ratio} uscita ${out}`,
          source: { splitter: { splitter_id: s.id, output: out } },
        })
      }
    }
  }
  return options
}

function currentValue(s: SplitterInfo): string {
  if (!s.source) return ''
  if ('olt' in s.source) return `olt:${s.source.olt.node_id}:${s.source.olt.port}`
  return `spl:${s.source.splitter.splitter_id}:${s.source.splitter.output}`
}

export function SplittersSection({ nodeId, nodeKind, hasClosure = false, splitters, oltPorts, onAdd, onDelete, onFeed }: SplittersProps) {
  const here = splitters.filter((s) => s.node_id === nodeId)
  const [ratio, setRatio] = useState(8)
  const [busy, setBusy] = useState(false)
  // In un pozzetto o un palo lo splitter sta dentro una muffola: la sezione compare quando ce n'è una.
  if (nodeKind === 'ont' || ((nodeKind === 'pozzetto' || nodeKind === 'palo') && !hasClosure)) return null

  async function run(action: () => Promise<void>) {
    setBusy(true)
    try {
      await action()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="splitters">
      <div className="ducts-head">
        <span>Splitter</span>
      </div>
      {here.length === 0 && <p className="muted small">Nessuno splitter.</p>}
      {here.map((s) => {
        const options = sourceOptions(s, splitters, oltPorts)
        return (
          <div key={s.id} className="splitter">
            <div className="splitter-head">
              <strong>
                1:{s.ratio} · livello {s.level}
              </strong>
              <span className="muted small">{s.loss_db.toLocaleString("it-IT")} dB</span>
              <button className="link danger" disabled={busy} onClick={() => window.confirm('Eliminare lo splitter?') && run(() => onDelete(s.id))}>
                ×
              </button>
            </div>
            <label className="small">
              Alimentato da
              <select
                value={currentValue(s)}
                disabled={busy}
                onChange={(e) => {
                  const opt = options.find((o) => o.value === e.target.value)
                  run(() => onFeed(s.id, opt ? opt.source : null))
                }}
              >
                <option value="">— non collegato —</option>
                {currentValue(s) && !options.some((o) => o.value === currentValue(s)) && (
                  <option value={currentValue(s)}>collegamento attuale</option>
                )}
                {options.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            {s.fibers.length > 0 && (
              <p className="muted small">
                Fibre: {s.fibers.map((f) => `${f.cable_code} f${f.fiber}`).join(' → ')}
              </p>
            )}
            {s.used_outputs.length > 0 && (
              <p className="muted small">
                Uscite usate: {s.used_outputs.length}/{s.ratio}
              </p>
            )}
          </div>
        )
      })}
      <div className="row">
        <select value={ratio} onChange={(e) => setRatio(Number(e.target.value))}>
          {[2, 4, 8, 16, 32, 64].map((r) => (
            <option key={r} value={r}>
              1:{r}
            </option>
          ))}
        </select>
        <button className="secondary" disabled={busy} onClick={() => run(() => onAdd(ratio))}>
          Aggiungi splitter
        </button>
      </div>
    </div>
  )
}

interface CablePanelProps {
  cable: CableFeature
  onSave: (changes: {
    code: string
    fiber_count: number
    slack_m: number
    cable_type: string
    notes: string | null
    fibers_per_tube: number
    tube_colors: string[] | null
  }) => Promise<void>
  onDelete: () => Promise<void>
}

export function CablePanel({ cable, onSave, onDelete }: CablePanelProps) {
  const p = cable.properties
  const [code, setCode] = useState(p.code)
  const [fibers, setFibers] = useState(p.fiber_count)
  const [slack, setSlack] = useState(p.slack_m)
  const [type, setType] = useState(p.cable_type)
  const [notes, setNotes] = useState(p.notes ?? '')
  const [perTube, setPerTube] = useState(p.fibers_per_tube ?? 12)
  const [custom, setCustom] = useState(p.custom_tube_colors ?? false)
  const [tubeColors, setTubeColors] = useState<string[]>((p.tubes ?? []).map((t) => t.color))
  const [busy, setBusy] = useState(false)
  const tubeCount = Math.max(1, Math.ceil(Math.max(fibers, 1) / perTube))
  const colorOf = (i: number) => (custom ? tubeColors[i] : undefined) ?? standardTubeColor(i + 1)
  const setTube = (i: number, color: string) => {
    setTubeColors(Array.from({ length: tubeCount }, (_, j) => (j === i ? color : colorOf(j))))
    setCustom(true)
  }
  return (
    <div className="panel">
      <h3>
        Cavo {p.code} · {formatMeters(p.length_m)}
      </h3>
      <p className="muted small">
        Da {p.start_code} a {p.end_code} su {p.route_ids.length} tratte · fibre usate {p.used_fibers}/{p.fiber_count}
      </p>
      <label>
        Codice
        <input value={code} onChange={(e) => setCode(e.target.value)} maxLength={64} />
      </label>
      <div className="row">
        <label>
          Fibre
          <input type="number" min={1} value={fibers} onChange={(e) => setFibers(Number(e.target.value))} />
        </label>
        <label>
          Scorta (m)
          <input type="number" min={0} value={slack} onChange={(e) => setSlack(Number(e.target.value))} />
        </label>
      </div>
      <label>
        Tipo di fibra
        <select value={type} onChange={(e) => setType(e.target.value)}>
          {['G.657A2', 'G.657A1', 'G.652D'].map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </label>
      <label>
        Fibre per tubetto
        <select value={perTube} onChange={(e) => setPerTube(Number(e.target.value))}>
          {FIBERS_PER_TUBE.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </label>
      <div className="tube-list">
        <div className="tube-list-head">
          <span>
            Colori dei tubetti ({tubeCount}) <HelpLink section="fibra" />
          </span>
          {custom && (
            <button type="button" className="link small" onClick={() => setCustom(false)} title="Torna ai colori TIA/EIA-598 in ordine">
              Colori standard
            </button>
          )}
        </div>
        {Array.from({ length: tubeCount }, (_, i) => {
          const first = i * perTube + 1
          const last = Math.min((i + 1) * perTube, fibers)
          const color = colorOf(i)
          return (
            <label key={i} className="tube-row">
              <span className="fiber-dot" style={{ background: colorHex(color) }} />
              <span className="tube-name">
                T{i + 1} <span className="muted small">F{first}{last > first ? `–${last}` : ''}</span>
              </span>
              <select value={color} onChange={(e) => setTube(i, e.target.value)} aria-label={`Colore del tubetto ${i + 1}`}>
                {TIA_COLORS.map((c) => (
                  <option key={c.name} value={c.name}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
          )
        })}
      </div>
      <label>
        Note
        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} maxLength={1000} />
      </label>
      <div className="row end">
        <button className="secondary danger-text" disabled={busy} onClick={() => window.confirm(`Eliminare il cavo ${p.code}?`) && onDelete()}>
          Elimina
        </button>
        <button
          disabled={busy}
          onClick={async () => {
            setBusy(true)
            try {
              await onSave({
                code: code.trim() || p.code,
                fiber_count: fibers,
                slack_m: slack,
                cable_type: type,
                notes: notes.trim() || null,
                fibers_per_tube: perTube,
                tube_colors: custom ? Array.from({ length: tubeCount }, (_, i) => colorOf(i)) : null,
              })
            } finally {
              setBusy(false)
            }
          }}
        >
          Salva
        </button>
      </div>
    </div>
  )
}

function stepText(step: PathStep): string {
  switch (step.type) {
    case 'olt':
      return `OLT ${step.node_code} · porta PON ${step.port}`
    case 'fiber':
      return `${step.cable_code} fibra ${step.fiber} · ${step.from_code} → ${step.to_code} · ${formatMeters(step.length_m)}`
    case 'splice':
      return `Giunzione in ${step.node_code}`
    case 'splitter':
      return `Splitter 1:${step.ratio} in ${step.node_code} (${step.loss_db.toLocaleString("it-IT")} dB)${step.output ? ` · uscita ${step.output}` : ''}`
    case 'drop':
      return step.cable_code
        ? `Cavo drop ${step.cable_code} · ${step.pte_code} → ${step.ont_code} · ${step.length_m !== null ? formatMeters(step.length_m) : '?'}`
        : `Collegamento d'utente dal ${step.pte_code} · ${step.length_m !== null ? formatMeters(step.length_m) : '?'} in linea d'aria`
    case 'building':
      return `${step.address ?? 'Edificio'} · ${step.units} UI`
  }
}

export function BuildingPanel({ path }: { path: OpticalPath | null }) {
  if (!path) return <div className="panel muted">Caricamento…</div>
  return (
    <div className="panel">
      <h3>{path.address ?? `Edificio ${path.building_id}`}</h3>
      <p className="muted small">
        {path.units} unità immobiliari · {path.pte_code ? `servito da ${path.pte_code}` : 'nessun PTE assegnato'}
      </p>
      {path.steps.length > 0 && (
        <ol className="path">
          {path.steps.map((s, i) => (
            <li key={i} className={`step-${s.type}`}>
              {stepText(s)}
            </li>
          ))}
        </ol>
      )}
      {path.budget && path.steps.length > 0 && <BudgetTable budget={path.budget} />}
      {path.steps.length > 0 && (
        <table className="compact">
          <tbody>
            <tr>
              <td>Lunghezza ottica totale</td>
              <td className="num">{formatMeters(path.total_length_m)}</td>
            </tr>
            <tr>
              <td>Giunzioni</td>
              <td className="num">{path.splices}</td>
            </tr>
            <tr>
              <td>Perdita splitter</td>
              <td className="num">{path.splitter_loss_db.toLocaleString('it-IT')} dB</td>
            </tr>
          </tbody>
        </table>
      )}
      {path.problems.map((p) => (
        <p key={p} className="error small">
          {p}
        </p>
      ))}
      {path.complete && <p className="ok small">Percorso completo fino alla porta PON.</p>}
    </div>
  )
}

export function AssignBuildings({ onAssign }: { onAssign: (maxDistance: number, replace: boolean) => Promise<string[]> }) {
  const [distance, setDistance] = useState(200)
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)
  const [messages, setMessages] = useState<string[]>([])
  return (
    <div className="assign">
      <h3>
        Edifici → PTE <HelpLink section="import" />
      </h3>
      <div className="row">
        <label className="small">
          Distanza massima (m)
          <input type="number" min={1} value={distance} onChange={(e) => setDistance(Number(e.target.value))} />
        </label>
      </div>
      <label className="check small">
        <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
        Riassegna anche gli edifici già collegati
      </label>
      <button
        className="secondary"
        disabled={busy}
        onClick={async () => {
          setBusy(true)
          try {
            setMessages(await onAssign(distance, replace))
          } finally {
            setBusy(false)
          }
        }}
      >
        Assegna al PTE più vicino
      </button>
      {messages.map((m) => (
        <p key={m} className="muted small">
          {m}
        </p>
      ))}
    </div>
  )
}
