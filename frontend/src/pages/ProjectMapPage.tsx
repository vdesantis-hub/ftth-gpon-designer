import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { api, type FeatureCollection, type ImportResult, type Project } from '../api'
import Header from '../components/Header'
import ImportDialog from '../components/ImportDialog'
import NetworkMap from '../components/NetworkMap'

export default function ProjectMapPage() {
  const projectId = Number(useParams().id)
  const [project, setProject] = useState<Project | null>(null)
  const [buildings, setBuildings] = useState<FeatureCollection | null>(null)
  const [footprints, setFootprints] = useState<FeatureCollection | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [importOpen, setImportOpen] = useState(false)
  const [lastImport, setLastImport] = useState<ImportResult | null>(null)

  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    let cancelled = false
    Promise.all([api.getProject(projectId), api.buildings(projectId), api.footprints(projectId)])
      .then(([p, b, f]) => {
        if (cancelled) return
        setProject(p)
        setBuildings(b)
        setFootprints(f)
      })
      .catch((err: Error) => !cancelled && setError(err.message))
    return () => {
      cancelled = true
    }
  }, [projectId, reloadKey])

  function imported(result: ImportResult) {
    setImportOpen(false)
    setLastImport(result)
    setReloadKey((k) => k + 1)
  }

  return (
    <div className="map-page">
      <Header>{project && <strong>{project.name}</strong>}</Header>
      <div className="map-body">
        <aside className="sidebar">
          {error && <p className="error">{error}</p>}
          {project && (
            <>
              <h2>{project.name}</h2>
              <p className="muted">{project.municipality ?? 'Comune non indicato'} · {project.status}</p>
              <dl className="stats">
                <dt>Edifici</dt>
                <dd>{project.building_count}</dd>
                <dt>Unità immobiliari</dt>
                <dd>{project.unit_count}</dd>
              </dl>
              <button onClick={() => setImportOpen(true)}>Importa civici o edifici</button>
              {lastImport && (
                <div className="notice">
                  <p>
                    Importati {lastImport.imported} elementi
                    {lastImport.skipped > 0 && `, scartati ${lastImport.skipped}`}.
                  </p>
                  {lastImport.warnings.map((w) => (
                    <p key={w} className="muted">
                      {w}
                    </p>
                  ))}
                </div>
              )}
              <p className="muted small">
                Prossime fasi: disegno di tratte, nodi, cavi e splitter su questa mappa.
              </p>
            </>
          )}
        </aside>
        <NetworkMap buildings={buildings} footprints={footprints} bbox={project?.bbox ?? null} />
      </div>
      {importOpen && project && (
        <ImportDialog
          projectId={project.id}
          hasBuildings={project.building_count > 0}
          onClose={() => setImportOpen(false)}
          onImported={imported}
        />
      )}
    </div>
  )
}
