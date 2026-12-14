import { useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Project } from '../api'
import Header from '../components/Header'
import { useAuth } from '../auth'

const dateFmt = new Intl.DateTimeFormat('it-IT', { dateStyle: 'short', timeStyle: 'short' })

export default function ProjectsPage() {
  const canDraw = useAuth().can('disegno')
  const navigate = useNavigate()
  const [projects, setProjects] = useState<Project[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [municipality, setMunicipality] = useState('')

  useEffect(() => {
    api.listProjects().then(setProjects).catch((e: Error) => setError(e.message))
  }, [])

  async function create(e: FormEvent) {
    e.preventDefault()
    try {
      const project = await api.createProject(name.trim(), municipality.trim() || null)
      navigate(`/progetti/${project.id}`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
    }
  }

  async function remove(project: Project) {
    if (!window.confirm(`Eliminare il progetto "${project.name}" e tutti i suoi dati?`)) return
    try {
      await api.deleteProject(project.id)
      setProjects((list) => list?.filter((p) => p.id !== project.id) ?? null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Errore')
    }
  }

  return (
    <>
      <Header />
      <main className="page">
        {canDraw && (
        <section className="card">
          <h2>Nuovo progetto</h2>
          <form className="row" onSubmit={create}>
            <input placeholder="Nome del progetto" value={name} onChange={(e) => setName(e.target.value)} required />
            <input placeholder="Comune (facoltativo)" value={municipality} onChange={(e) => setMunicipality(e.target.value)} />
            <button type="submit">Crea</button>
          </form>
        </section>
        )}

        {error && <p className="error">{error}</p>}

        <section className="card">
          <h2>Progetti</h2>
          {projects === null ? (
            <p className="muted">Caricamento…</p>
          ) : projects.length === 0 ? (
            <p className="muted">{canDraw ? 'Nessun progetto. Creane uno qui sopra.' : 'Nessun progetto.'}</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Nome</th>
                  <th>Comune</th>
                  <th>Stato</th>
                  <th className="num">Edifici</th>
                  <th className="num">Unità immobiliari</th>
                  <th>Aggiornato</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {projects.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <Link to={`/progetti/${p.id}`}>{p.name}</Link>
                    </td>
                    <td>{p.municipality ?? '—'}</td>
                    <td>{p.status}</td>
                    <td className="num">{p.building_count}</td>
                    <td className="num">{p.unit_count}</td>
                    <td>{dateFmt.format(new Date(p.updated_at))}</td>
                    <td className="num">
                      {canDraw && (
                        <button className="link danger" onClick={() => remove(p)}>
                          Elimina
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </main>
    </>
  )
}
