import { useEffect, useState, type ChangeEvent } from 'react'
import { api, type DocHeader, type DocSection, type PdfBackground } from '../api'
import type { Coordinate } from '../network'
import { HelpLink } from '../help'

const STORAGE_KEY = 'ftth:intestazione'
const MAX_LOGO_BYTES = 1_000_000

const SECTIONS: { id: DocSection; label: string }[] = [
  { id: 'tavola', label: 'Tavola (planimetria A3 con legenda e cartiglio)' },
  { id: 'distinta', label: 'Distinta materiali' },
  { id: 'edifici', label: 'Edifici e budget ottico' },
  { id: 'giunzioni', label: 'Piani di giunzione dei nodi' },
  { id: 'controlli', label: 'Controlli (errori e avvisi)' },
]

const BACKGROUNDS: Record<PdfBackground, string> = { mappa: 'Mappa OpenStreetMap', google: 'Satellite Google', google_ibrido: 'Ibrido Google (satellite con strade e nomi)', esri: 'Satellite Esri', esri_ibrido: 'Ibrido Esri (satellite con strade e nomi)', ortofoto: 'Ortofoto', nessuno: 'Nessuno' }

function loadHeader(projectName: string): DocHeader {
  const empty: DocHeader = { azienda: '', titolo: '', sottotitolo: '', redatto_da: '', revisione: '', note: '', logo: null }
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') as Partial<DocHeader>
    return { ...empty, ...saved, titolo: saved.titolo || projectName }
  } catch {
    return { ...empty, titolo: projectName }
  }
}

interface Props {
  projectId: number
  projectName: string
  area: Coordinate[] | null
  onRedraw: () => void
  onClose: () => void
}

export default function DocDialog({ projectId, projectName, area, onRedraw, onClose }: Props) {
  const [header, setHeader] = useState<DocHeader>(() => loadHeader(projectName))
  const [sections, setSections] = useState<DocSection[]>(SECTIONS.map((s) => s.id))
  const [backgrounds, setBackgrounds] = useState<PdfBackground[]>(['mappa', 'nessuno'])
  const [background, setBackground] = useState<PdfBackground>('mappa')
  const [busy, setBusy] = useState<'pdf' | 'zip' | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.exportOptions(projectId).then((o) => setBackgrounds(o.backgrounds), () => undefined)
  }, [projectId])

  const field = (key: keyof Omit<DocHeader, 'logo'>, label: string, placeholder = '') => (
    <label>
      {label}
      <input value={header[key]} placeholder={placeholder} onChange={(e) => setHeader({ ...header, [key]: e.target.value })} />
    </label>
  )

  function pickLogo(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    if (file.size > MAX_LOGO_BYTES) {
      setError('Il logo deve essere più piccolo di 1 MB')
      return
    }
    const reader = new FileReader()
    reader.onload = () => setHeader((h) => ({ ...h, logo: String(reader.result) }))
    reader.readAsDataURL(file)
  }

  async function download(formato: 'pdf' | 'zip') {
    setBusy(formato)
    setError(null)
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(header))
    } catch {
      /* spazio esaurito: si stampa comunque */
    }
    try {
      await api.documentation(projectId, {
        area: area ? { type: 'Polygon', coordinates: [[...area, area[0]]] } : null,
        header,
        sections,
        sfondo: background,
        formato,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="card dialog doc-dialog" onClick={(e) => e.stopPropagation()}>
        <h2>
          Documentazione {area ? "dell'area selezionata" : 'di tutto il progetto'} <HelpLink section="stampa" />
        </h2>
        <p className="muted small">
          {area
            ? "Comprende gli elementi che toccano l'area disegnata in arancione sulla mappa."
            : 'Comprende tutti gli elementi del progetto.'}{' '}
          <button className="link" onClick={onRedraw}>
            {area ? "Ridisegna l'area" : "Disegna un'area"}
          </button>
        </p>

        <h3>Intestazione</h3>
        <div className="doc-grid">
          {field('azienda', 'Azienda / ente')}
          {field('titolo', 'Titolo del documento')}
          {field('sottotitolo', 'Area o località', 'es. Latina, quartiere nord')}
          {field('redatto_da', 'Redatto da')}
          {field('revisione', 'Revisione', 'es. A')}
          {field('note', 'Note')}
        </div>
        <div className="doc-logo">
          {header.logo ? <img src={header.logo} alt="Logo" /> : <span className="muted small">Nessun logo</span>}
          <label className="secondary file-button">
            Scegli logo (PNG o JPEG)
            <input type="file" accept="image/png,image/jpeg" onChange={pickLogo} hidden />
          </label>
          {header.logo && (
            <button className="link danger" onClick={() => setHeader({ ...header, logo: null })}>
              Togli
            </button>
          )}
        </div>
        <p className="muted small">L'intestazione resta salvata in questo browser per le prossime stampe.</p>

        <h3>Contenuto</h3>
        {SECTIONS.map((s) => (
          <label key={s.id} className="check">
            <input
              type="checkbox"
              checked={sections.includes(s.id)}
              onChange={(e) =>
                setSections(e.target.checked ? SECTIONS.map((x) => x.id).filter((id) => id === s.id || sections.includes(id)) : sections.filter((id) => id !== s.id))
              }
            />
            {s.label}
          </label>
        ))}
        <label className="export-bg">
          Sfondo della tavola
          <select value={background} onChange={(e) => setBackground(e.target.value as PdfBackground)}>
            {backgrounds.map((b) => (
              <option key={b} value={b}>
                {BACKGROUNDS[b]}
              </option>
            ))}
          </select>
        </label>

        {error && <p className="error">{error}</p>}
        <div className="row end">
          <button className="secondary" onClick={onClose}>
            Chiudi
          </button>
          <button className="secondary" disabled={busy !== null || sections.length === 0} onClick={() => download('zip')}>
            {busy === 'zip' ? 'Preparo…' : 'Pacchetto ZIP (PDF, Excel, DXF, GeoPackage)'}
          </button>
          <button disabled={busy !== null || sections.length === 0} onClick={() => download('pdf')}>
            {busy === 'pdf' ? 'Preparo…' : 'Scarica PDF'}
          </button>
        </div>
      </div>
    </div>
  )
}
