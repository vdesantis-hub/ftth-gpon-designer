import { useEffect, useState } from 'react'
import { api, type AcsLists, type MatchResult, type MonitorFault, type MonitoredOlt, type MonitoredOnt, type Monitoring, type OntLevel } from '../api'
import { HelpLink } from '../help'
import { dbm, ONT_LEVEL_COLORS, ONT_LEVEL_LABELS } from '../monitoring'


function age(s: number | null | undefined) {
  if (s == null) return ''
  if (s < 60) return 'adesso'
  if (s < 3600) return `${Math.round(s / 60)} min fa`
  return `${Math.round(s / 3600)} h fa`
}

function Legend() {
  return (
    <div className="monitor-legend small">
      {(['ok', 'segnale_basso', 'offline', 'spento', 'non_trovato'] as OntLevel[]).map((l) => (
        <span key={l}>
          <span className="ring-dot" style={{ borderColor: ONT_LEVEL_COLORS[l]! }} /> {ONT_LEVEL_LABELS[l]}
        </span>
      ))}
    </div>
  )
}

/** Ordine dell'elenco: prima gli ONT con problemi. */
const LEVEL_ORDER: OntLevel[] = ['offline', 'segnale_basso', 'spento', 'sconosciuto', 'non_trovato', 'ok', 'senza_seriale']

/** Riquadro nella barra laterale: solo i totali. Un clic apre la finestra con elenco, guasti e abbinamento. */
export function MonitoringPanel({
  data,
  projectId,
  canDraw,
  onShowFault,
  onShowOnt,
  onChanged,
}: {
  data: Monitoring
  projectId: number
  canDraw: boolean
  onShowFault: (f: MonitorFault) => void
  onShowOnt: (nodeId: number) => void
  onChanged: () => void
}) {
  const [open, setOpen] = useState(false)
  const onts = data.onts ?? []
  const count = (l: OntLevel) => onts.filter((o) => o.level === l).length
  const faults = data.faults ?? []

  return (
    <div className="panel monitor-panel">
      <h3>
        Monitoraggio ACS <HelpLink section="monitoraggio" />
      </h3>
      {data.error && <p className="error small">{data.error}</p>}
      <button className="monitor-summary" onClick={() => setOpen(true)} title="Apri l'elenco degli ONT">
        <span className="monitor-total ok-text">
          <strong>{count('ok') + count('segnale_basso')}</strong> online
        </span>
        <span className="monitor-total danger-text">
          <strong>{count('offline')}</strong> offline
        </span>
        <span className="monitor-more">Elenco ›</span>
      </button>
      <p className="muted small">
        {[
          count('segnale_basso') ? `${count('segnale_basso')} con segnale basso` : '',
          count('spento') ? `${count('spento')} spenti dal cliente` : '',
          count('sconosciuto') ? `${count('sconosciuto')} con stato sconosciuto (OLT non raggiungibile o lettura vecchia)` : '',
          data.age_s != null ? `letto ${age(data.age_s)}` : '',
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
      {faults.length > 0 && (
        <button className="fault-row" onClick={() => setOpen(true)}>
          <strong>⚠ {faults.length === 1 ? '1 guasto probabile' : `${faults.length} guasti probabili`}</strong>
        </button>
      )}
      {open && (
        <MonitoringDialog
          data={data}
          projectId={projectId}
          canDraw={canDraw}
          onClose={() => setOpen(false)}
          onShowFault={(f) => {
            setOpen(false)
            onShowFault(f)
          }}
          onShowOnt={(id) => {
            setOpen(false)
            onShowOnt(id)
          }}
          onChanged={onChanged}
        />
      )}
    </div>
  )
}

/** Finestra del monitoraggio: riepilogo, guasti probabili, elenco degli ONT e abbinamento per posizione. */
function MonitoringDialog({
  data,
  projectId,
  canDraw,
  onClose,
  onShowFault,
  onShowOnt,
  onChanged,
}: {
  data: Monitoring
  projectId: number
  canDraw: boolean
  onClose: () => void
  onShowFault: (f: MonitorFault) => void
  onShowOnt: (nodeId: number) => void
  onChanged: () => void
}) {
  const [match, setMatch] = useState<MatchResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [level, setLevel] = useState<OntLevel | 'tutti'>('tutti')
  const [query, setQuery] = useState('')
  const onts = data.onts ?? []
  const count = (l: OntLevel) => onts.filter((o) => o.level === l).length
  const linked = onts.filter((o) => o.serial).length
  const q = query.trim().toLowerCase()
  const list = onts
    .filter((o) => level === 'tutti' || o.level === level)
    .filter((o) => !q || [o.code, o.serial, o.description, o.olt_name, o.port].some((v) => v?.toLowerCase().includes(q)))
    .sort((a, b) => LEVEL_ORDER.indexOf(a.level) - LEVEL_ORDER.indexOf(b.level) || (a.code ?? '').localeCompare(b.code ?? '', 'it', { numeric: true }))

  async function runMatch(apply: boolean) {
    setBusy(true)
    setError(null)
    try {
      const r = await api.monitoringMatch(projectId, apply)
      setMatch(apply ? null : r)
      if (apply) onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="card dialog monitor-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>
          Monitoraggio ACS <HelpLink section="monitoraggio" />
        </h2>
        {data.error && <p className="error small">{data.error}</p>}
        <p className="small">
          <span className="ok-text">{count('ok')} online</span> · <span className="warn-text">{count('segnale_basso')} segnale basso</span> ·{' '}
          <span className="danger-text">{count('offline')} offline</span> · {count('spento')} spenti
          {data.age_s != null && <span className="muted"> · letto {age(data.age_s)}</span>}
        </p>
        <p className="muted small">
          {linked} nodi ONT collegati all'ACS su {onts.length}
          {data.acs_onts_unlinked ? ` · ${data.acs_onts_unlinked} ONT dell'ACS non ancora sulla mappa` : ''}.
        </p>
        <Legend />
        {(data.faults ?? []).length > 0 && (
          <div className="monitor-faults">
            <p className="small">
              <strong>Guasto probabile</strong>
            </p>
            {data.faults!.map((f) => (
              <button key={f.element} className="fault-row" onClick={() => onShowFault(f)} title="Mostra sulla mappa">
                {f.kind === 'comune' ? (
                  <>
                    <strong>{f.count} ONT offline</strong> ({f.ont_codes.slice(0, 4).join(', ')}
                    {f.count > 4 ? '…' : ''}): guasto probabile su {f.label}
                    {f.upstream_label ? `, subito dopo ${f.upstream_label}` : ''}
                  </>
                ) : (
                  <>
                    <strong>1 cliente offline</strong> ({f.ont_codes[0]}): guasto da {f.label} fino all'ONT, o ONT guasto
                  </>
                )}
              </button>
            ))}
          </div>
        )}
        <div className="row monitor-filter">
          <select value={level} onChange={(e) => setLevel(e.target.value as OntLevel | 'tutti')}>
            <option value="tutti">Tutti gli ONT ({onts.length})</option>
            {LEVEL_ORDER.map((l) => (
              <option key={l} value={l}>
                {ONT_LEVEL_LABELS[l]} ({count(l)})
              </option>
            ))}
          </select>
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Cerca codice, seriale, cliente…" />
        </div>
        {list.length === 0 ? (
          <p className="muted small">Nessun ONT.</p>
        ) : (
          <div className="monitor-table-wrap">
            <table className="monitor-table small">
              <thead>
                <tr>
                  <th>ONT</th>
                  <th>Cliente</th>
                  <th>Stato</th>
                  <th>Rx ONT</th>
                  <th>Rx OLT</th>
                  <th>Ultima caduta</th>
                </tr>
              </thead>
              <tbody>
                {list.map((o) => (
                  <tr key={o.node_id} onClick={() => onShowOnt(o.node_id)} title="Mostra sulla mappa">
                    <td>
                      <strong>{o.code ?? `#${o.node_id}`}</strong>
                      {o.serial && <div className="muted">{o.serial}</div>}
                    </td>
                    <td>{o.description ?? '—'}</td>
                    <td>
                      <span className="ring-dot" style={{ borderColor: ONT_LEVEL_COLORS[o.level] ?? 'transparent' }} /> {ONT_LEVEL_LABELS[o.level]}
                    </td>
                    <td className="num">{dbm(o.rx_power)}</td>
                    <td className="num">{dbm(o.olt_rx_power)}</td>
                    <td>{o.last_down_cause || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {canDraw && (
          <div className="row">
            <button className="secondary" disabled={busy} onClick={() => void runMatch(false)} title="Usa la posizione salvata nell'ACS per trovare il nodo ONT più vicino">
              Abbina ONT per posizione
            </button>
          </div>
        )}
        {match && (
          <div className="notice small">
            {match.pairs.length === 0 ? (
              <p>Nessun ONT dell'ACS con posizione entro {match.max_distance_m} m da un nodo ONT senza seriale.</p>
            ) : (
              <>
                <p>Abbinamenti proposti (entro {match.max_distance_m} m):</p>
                <ul className="match-list">
                  {match.pairs.map((p) => (
                    <li key={p.node_id}>
                      {p.node_code} ← {p.sn}
                      {p.description ? ` · ${p.description}` : ''} ({p.distance_m.toFixed(0)} m)
                    </li>
                  ))}
                </ul>
                <div className="row end">
                  <button className="secondary" onClick={() => setMatch(null)}>
                    Annulla
                  </button>
                  <button disabled={busy} onClick={() => void runMatch(true)}>
                    Abbina {match.pairs.length}
                  </button>
                </div>
              </>
            )}
          </div>
        )}
        {error && <p className="error small">{error}</p>}
        <div className="row end">
          <button className="secondary" onClick={onClose}>
            Chiudi
          </button>
        </div>
      </div>
    </div>
  )
}

function useAcsLists(projectId: number) {
  const [lists, setLists] = useState<AcsLists | null>(null)
  useEffect(() => {
    let cancelled = false
    api.monitoringAcs(projectId).then(
      (l) => !cancelled && setLists(l),
      () => undefined,
    )
    return () => {
      cancelled = true
    }
  }, [projectId])
  return lists
}

/** Scheda del nodo ONT: seriale e stato letto dall'ACS. */
export function OntMonitorSection({
  projectId,
  nodeId,
  serial,
  info,
  canDraw,
  onSave,
}: {
  projectId: number
  nodeId: number
  serial: string | null
  info: MonitoredOnt | undefined
  canDraw: boolean
  onSave: (serial: string | null) => Promise<void>
}) {
  const lists = useAcsLists(projectId)
  const [value, setValue] = useState(serial ?? '')
  const dirty = value.trim().toUpperCase() !== (serial ?? '').toUpperCase()
  const taken = lists?.onts.find((o) => o.sn === value.trim().toUpperCase() && o.linked_node_id && o.linked_node_id !== nodeId)
  const color = info ? ONT_LEVEL_COLORS[info.level] : null

  return (
    <div className="monitor-box">
      <h4>
        Monitoraggio ACS <HelpLink section="monitoraggio" />
      </h4>
      <label>
        Seriale ONT
        <input
          value={value}
          list={`acs-onts-${nodeId}`}
          placeholder="es. HWTC1A2B3C00"
          maxLength={32}
          disabled={!canDraw}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
      <datalist id={`acs-onts-${nodeId}`}>
        {lists?.onts
          .filter((o) => !o.linked_node_id || o.linked_node_id === nodeId)
          .map((o) => (
            <option key={o.sn} value={o.sn}>
              {[o.description, o.address, o.olt_name && `${o.olt_name} ${o.port ?? ''}`].filter(Boolean).join(' · ')}
            </option>
          ))}
      </datalist>
      {taken && <p className="warn-text small">Questo seriale è già su un altro nodo ONT.</p>}
      {canDraw && dirty && (
        <div className="row end">
          <button onClick={() => void onSave(value.trim().toUpperCase() || null)}>Salva seriale</button>
        </div>
      )}
      {info && info.level !== 'senza_seriale' && (
        <div className="monitor-state">
          <p>
            <span className="ring-dot" style={{ borderColor: color ?? '#adb5bd' }} /> <strong>{ONT_LEVEL_LABELS[info.level]}</strong>
            {info.description ? ` · ${info.description}` : ''}
          </p>
          {info.acs_id && (
            <dl className="stats small">
              <dt>Ricevuta dall'ONT</dt>
              <dd>{dbm(info.rx_power)}</dd>
              <dt>Ricevuta dall'OLT</dt>
              <dd>{dbm(info.olt_rx_power)}</dd>
              <dt>Trasmessa dall'ONT</dt>
              <dd>{dbm(info.tx_power)}</dd>
              <dt>Distanza dall'OLT</dt>
              <dd>{info.distance ? `${info.distance} m` : '—'}</dd>
              <dt>Ultima caduta</dt>
              <dd>{info.last_down_cause || '—'}</dd>
              <dt>OLT e porta</dt>
              <dd>
                {info.olt_name ?? '—'} {info.port ?? ''}
                {info.onu_id != null ? ` · ONT ${info.onu_id}` : ''}
              </dd>
            </dl>
          )}
          {info.warning && <p className="warn-text small">{info.warning}</p>}
          {info.link && (
            <a href={info.link} target="_blank" rel="noopener noreferrer" className="small">
              Apri nell'ACS
            </a>
          )}
        </div>
      )}
    </div>
  )
}

/** Scheda del nodo POP: quale OLT dell'ACS c'è dentro, e il suo stato. */
export function PopMonitorSection({
  projectId,
  oltId,
  info,
  canDraw,
  onSave,
}: {
  projectId: number
  oltId: string | null
  info: MonitoredOlt | undefined
  canDraw: boolean
  onSave: (oltId: string | null) => Promise<void>
}) {
  const lists = useAcsLists(projectId)
  return (
    <div className="monitor-box">
      <h4>
        OLT nell'ACS <HelpLink section="monitoraggio" />
      </h4>
      <label>
        OLT di questo POP
        <select value={oltId ?? ''} disabled={!canDraw || !lists} onChange={(e) => void onSave(e.target.value || null)}>
          <option value="">— nessuna —</option>
          {oltId && !lists?.olts.some((o) => o.id === oltId) && <option value={oltId}>{oltId}</option>}
          {lists?.olts.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </select>
      </label>
      {info && (
        <div className="monitor-state small">
          {!info.found ? (
            <p className="warn-text">OLT non trovata nell'ACS.</p>
          ) : (
            <>
              <p>
                <span className="ring-dot" style={{ borderColor: info.reachable ? '#2f9e44' : '#e03131' }} />{' '}
                <strong>{info.reachable ? 'Raggiungibile' : 'Non raggiungibile'}</strong> ·{' '}
                {info.reachable === false ? `${info.onts_unknown ?? 0} ONT con stato sconosciuto` : `${info.onts_online} ONT online, ${info.onts_offline} offline`}
              </p>
              {info.last_error && !info.reachable && <p className="muted">{info.last_error}</p>}
              {info.alarms.length > 0 && (
                <ul className="alarm-list">
                  {info.alarms.map((a, i) => (
                    <li key={i} className={a.severity === 'critical' || a.severity === 'major' ? 'danger-text' : ''}>
                      {a.text}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
          {info.link && (
            <a href={info.link} target="_blank" rel="noopener noreferrer">
              Apri nell'ACS
            </a>
          )}
        </div>
      )}
    </div>
  )
}
