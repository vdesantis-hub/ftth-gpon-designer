import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import Header from '../components/Header'
import { SECTIONS } from '../manual/sections'

export default function ManualPage() {
  const { hash } = useLocation()
  // Arrivando da «Apri a pagina intera» (/manuale#parte) porta alla parte giusta.
  useEffect(() => {
    if (hash) document.getElementById(decodeURIComponent(hash.slice(1)))?.scrollIntoView({ block: 'start' })
  }, [hash])
  return (
    <>
      <Header />
      <div className="page manual">
        <nav className="manual-toc">
          <h2>Istruzioni</h2>
          <ol>
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#${s.id}`}>{s.title}</a>
              </li>
            ))}
          </ol>
          <button className="secondary" onClick={() => window.print()}>
            Stampa o salva in PDF
          </button>
        </nav>
        <main className="manual-body">
          {SECTIONS.map((s) => (
            <section key={s.id} id={s.id}>
              <h2>{s.title}</h2>
              {s.body}
            </section>
          ))}
        </main>
      </div>
    </>
  )
}
