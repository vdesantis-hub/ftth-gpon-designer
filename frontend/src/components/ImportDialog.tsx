import { useState, type FormEvent } from 'react'
import { api, type ImportResult } from '../api'
import { HelpLink } from '../help'

interface Props {
  projectId: number
  hasBuildings: boolean
  onClose: () => void
  onImported: (result: ImportResult) => void
}

export default function ImportDialog({ projectId, hasBuildings, onClose, onImported }: Props) {
  const [file, setFile] = useState<File | null>(null)
  const [unitsField, setUnitsField] = useState('')
  const [addressField, setAddressField] = useState('')
  const [numberField, setNumberField] = useState('')
  const [defaultUnits, setDefaultUnits] = useState(1)
  const [replace, setReplace] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    if (unitsField) form.append('units_field', unitsField)
    if (addressField) form.append('address_field', addressField)
    if (numberField) form.append('number_field', numberField)
    form.append('default_units', String(defaultUnits))
    form.append('replace', String(replace))
    setBusy(true)
    setError(null)
    try {
      onImported(await api.importBuildings(projectId, form))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Import non riuscito')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <form className="card dialog" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <h2>
          Importa civici o edifici <HelpLink section="import" />
        </h2>
        <p className="muted">
          GeoJSON, GeoPackage, KML o shapefile compresso in .zip. I poligoni diventano sagome con un punto interno; il
          sistema di riferimento viene convertito in automatico.
        </p>
        <label>
          File
          <input type="file" accept=".geojson,.json,.gpkg,.kml,.zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required />
        </label>
        <details>
          <summary>Campi del file (facoltativo)</summary>
          <p className="muted">Se li lasci vuoti, provo a riconoscerli da nomi comuni (indirizzo, civico, UI…).</p>
          <label>
            Campo unità immobiliari
            <input value={unitsField} onChange={(e) => setUnitsField(e.target.value)} placeholder="es. N_UI" />
          </label>
          <label>
            Campo indirizzo
            <input value={addressField} onChange={(e) => setAddressField(e.target.value)} placeholder="es. VIA" />
          </label>
          <label>
            Campo civico
            <input value={numberField} onChange={(e) => setNumberField(e.target.value)} placeholder="es. CIVICO" />
          </label>
        </details>
        <label>
          Unità immobiliari se mancanti
          <input type="number" min={0} value={defaultUnits} onChange={(e) => setDefaultUnits(Number(e.target.value))} />
        </label>
        {hasBuildings && (
          <label className="check">
            <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
            Sostituisci gli edifici già presenti
          </label>
        )}
        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button type="button" className="secondary" onClick={onClose}>
            Annulla
          </button>
          <button type="submit" disabled={busy || !file}>
            {busy ? 'Import in corso…' : 'Importa'}
          </button>
        </div>
      </form>
    </div>
  )
}
