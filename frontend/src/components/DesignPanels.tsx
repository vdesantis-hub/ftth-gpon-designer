import { useEffect, useState, type FormEvent } from 'react'
import { api, type ExportFormat, type PdfBackground } from '../api'
import { BUDGET_COLORS, formatDb, type Budget, type Checks, type DesignRules, type Issue } from '../network'
import { HelpLink } from '../help'

export function BudgetTable({ budget }: { budget: Budget }) {
  const rows: [string, number][] = [
    ['Fibra', budget.fiber_db],
    ['Giunzioni', budget.splices_db],
    [`Connettori (${budget.connectors})`, budget.connectors_db],
    ['Splitter', budget.splitters_db],
    ['Margine', budget.margin_db],
  ]
  const label = budget.status === 'ok' ? 'Entro il budget' : budget.status === 'fuori budget' ? 'Fuori budget' : 'Percorso incompleto'
  return (
    <div className="budget">
      <div className="budget-status" style={{ borderColor: BUDGET_COLORS[budget.status], color: BUDGET_COLORS[budget.status] }}>
        {label}
        {budget.status !== 'incompleto' && ` · riserva ${formatDb(budget.reserve_db)}`}
      </div>
      <table className="compact">
        <tbody>
          {rows.map(([name, value]) => (
            <tr key={name}>
              <td>{name}</td>
              <td className="num">{formatDb(value)}</td>
            </tr>
          ))}
          <tr className="total">
            <td>Totale / budget</td>
            <td className="num">
              {formatDb(budget.total_db)} / {formatDb(budget.budget_db)}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

interface ChecksProps {
  checks: Checks | null
  onFocus: (issue: Issue) => void
}

export function ChecksPanel({ checks, onFocus }: ChecksProps) {
  const [expanded, setExpanded] = useState(false)
  if (!checks) return null
  const shown = expanded ? checks.issues : checks.issues.slice(0, 8)
  return (
    <div className="checks">
      <h3>
        Controlli · <span className="err">{checks.errors} errori</span> · <span className="warn">{checks.warnings} avvisi</span>{' '}
        <HelpLink section="problemi" label="Istruzioni: problemi frequenti" />
      </h3>
      {checks.issues.length === 0 && <p className="ok small">Nessun problema rilevato.</p>}
      <ul>
        {shown.map((issue, i) => (
          <li key={i} className={issue.severity === 'errore' ? 'err' : 'warn'}>
            <button className="link" onClick={() => onFocus(issue)} disabled={!issue.coordinates}>
              {issue.message}
            </button>
          </li>
        ))}
      </ul>
      {checks.issues.length > 8 && (
        <button className="link small" onClick={() => setExpanded((e) => !e)}>
          {expanded ? 'Mostra meno' : `Mostra tutti (${checks.issues.length})`}
        </button>
      )}
    </div>
  )
}

const FIELDS: { key: keyof DesignRules; label: string; step?: number; unit?: string }[] = [
  { key: 'budget_db', label: 'Budget ottico della classe OLT', step: 0.5, unit: 'dB' },
  { key: 'fiber_db_per_km', label: 'Attenuazione della fibra', step: 0.01, unit: 'dB/km' },
  { key: 'splice_db', label: 'Perdita per giunzione', step: 0.01, unit: 'dB' },
  { key: 'connector_db', label: 'Perdita per connettore', step: 0.05, unit: 'dB' },
  { key: 'fixed_connectors', label: 'Connettori fissi (ODF + ONT)', step: 1 },
  { key: 'connectors_per_splitter', label: 'Connettori per splitter', step: 1 },
  { key: 'margin_db', label: 'Margine di sicurezza', step: 0.5, unit: 'dB' },
  { key: 'max_ratio_per_pon', label: 'Rapporto massimo per porta PON (1:N)', step: 1 },
  { key: 'max_drop_m', label: "Distanza massima edificio-PTE", step: 10, unit: 'm' },
  { key: 'ont_radius_m', label: "Raggio per collegare l'edificio al suo ONT (usa il cavo drop)", step: 5, unit: 'm' },
  { key: 'cable_fill_warning', label: 'Avviso riempimento cavo (0-1)', step: 0.05 },
]

export function RulesDialog({ projectId, onClose, onSaved }: { projectId: number; onClose: () => void; onSaved: () => void }) {
  const [rules, setRules] = useState<DesignRules | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.rules(projectId).then(setRules).catch((e: Error) => setError(e.message))
  }, [projectId])

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!rules) return
    setBusy(true)
    setError(null)
    try {
      await api.saveRules(projectId, rules)
      onSaved()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <form className="card dialog" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <h2>
          Regole di progetto <HelpLink section="budget" />
        </h2>
        {!rules && !error && <p className="muted">Caricamento…</p>}
        {rules && (
          <>
            <label>
              Classe OLT
              <input value={rules.olt_class} onChange={(e) => setRules({ ...rules, olt_class: e.target.value })} maxLength={16} />
            </label>
            <div className="rules-grid">
              {FIELDS.map((f) => (
                <label key={f.key}>
                  {f.label}
                  {f.unit ? ` (${f.unit})` : ''}
                  <input
                    type="number"
                    step={f.step}
                    value={rules[f.key] as number}
                    onChange={(e) => setRules({ ...rules, [f.key]: Number(e.target.value) })}
                  />
                </label>
              ))}
              <label>
                Splitter predefinito 1° livello
                <select value={rules.level1_ratio} onChange={(e) => setRules({ ...rules, level1_ratio: Number(e.target.value) })}>
                  {[2, 4, 8, 16, 32, 64].map((r) => (
                    <option key={r} value={r}>
                      1:{r}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Splitter predefinito 2° livello
                <select value={rules.level2_ratio} onChange={(e) => setRules({ ...rules, level2_ratio: Number(e.target.value) })}>
                  {[2, 4, 8, 16, 32, 64].map((r) => (
                    <option key={r} value={r}>
                      1:{r}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </>
        )}
        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button type="button" className="secondary" onClick={onClose}>
            Annulla
          </button>
          <button type="submit" disabled={busy || !rules}>
            Salva
          </button>
        </div>
      </form>
    </div>
  )
}

const EXPORTS: { format: ExportFormat; label: string; hint: string }[] = [
  { format: 'pdf', label: 'Tavola PDF', hint: 'Planimetria A3 con legenda e cartiglio, più la distinta' },
  { format: 'dxf', label: 'DXF', hint: 'Per AutoCAD: coordinate UTM in metri, un layer per tipo di elemento' },
  { format: 'gpkg', label: 'GeoPackage', hint: 'Per QGIS: tutti i livelli in un solo file' },
  { format: 'shp', label: 'Shapefile', hint: 'Archivio zip, un shapefile per livello' },
  { format: 'kml', label: 'KML', hint: 'Per Google Earth' },
  { format: 'geojson', label: 'GeoJSON', hint: 'Archivio zip, un file per livello' },
]

const BACKGROUND_LABELS: Record<PdfBackground, string> = { mappa: 'Mappa OpenStreetMap', google: 'Satellite Google', google_ibrido: 'Ibrido Google (satellite con strade e nomi)', esri: 'Satellite Esri', esri_ibrido: 'Ibrido Esri (satellite con strade e nomi)', ortofoto: 'Ortofoto', nessuno: 'Nessuno' }

export function ExportSection({ projectId, onDocArea, onDocAll }: { projectId: number; onDocArea: () => void; onDocAll: () => void }) {
  const [busy, setBusy] = useState<ExportFormat | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [backgrounds, setBackgrounds] = useState<PdfBackground[]>(['mappa', 'nessuno'])
  const [background, setBackground] = useState<PdfBackground>('mappa')

  useEffect(() => {
    api.exportOptions(projectId).then((o) => setBackgrounds(o.backgrounds), () => undefined)
  }, [projectId])

  async function run(format: ExportFormat) {
    setBusy(format)
    setError(null)
    try {
      await api.exportProject(projectId, format, background)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="export">
      <h3>
        Documentazione <HelpLink section="stampa" />
      </h3>
      <div className="export-doc">
        <button onClick={onDocArea} title="Disegna sulla mappa l'area da stampare">
          Stampa documentazione di un'area
        </button>
        <button className="secondary" onClick={onDocAll}>
          Stampa documentazione di tutto il progetto
        </button>
      </div>
      <h3 style={{ marginTop: 14 }}>Esporta progetto</h3>
      <div className="export-grid">
        {EXPORTS.map((e) => (
          <button key={e.format} className="secondary" title={e.hint} disabled={busy !== null} onClick={() => run(e.format)}>
            {busy === e.format ? 'Preparo…' : e.label}
          </button>
        ))}
      </div>
      <label className="export-bg">
        Sfondo PDF
        <select value={background} onChange={(e) => setBackground(e.target.value as PdfBackground)}>
          {backgrounds.map((b) => (
            <option key={b} value={b}>
              {BACKGROUND_LABELS[b]}
            </option>
          ))}
        </select>
      </label>
      {error && <p className="error">{error}</p>}
    </div>
  )
}
