import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { SECTIONS } from './manual/sections'

type HelpContextValue = {
  /** Apre il pannello Istruzioni, eventualmente già sulla parte indicata (id di SECTIONS). */
  openHelp: (section?: string) => void
}

const HelpContext = createContext<HelpContextValue>({ openHelp: () => {} })

export function useHelp() {
  return useContext(HelpContext)
}

/** Fornisce il pannello «Istruzioni» a tutta l'app: si apre sopra la pagina senza lasciarla (la mappa resta com'è). */
export function HelpProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [section, setSection] = useState<string | undefined>()
  const [nonce, setNonce] = useState(0)

  const openHelp = useCallback((id?: string) => {
    setSection(id)
    setNonce((n) => n + 1)
    setOpen(true)
  }, [])

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'F1') {
        ev.preventDefault()
        setOpen((o) => !o)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const value = useMemo(() => ({ openHelp }), [openHelp])
  return (
    <HelpContext.Provider value={value}>
      {children}
      {open && <HelpDrawer section={section} nonce={nonce} onClose={() => setOpen(false)} />}
    </HelpContext.Provider>
  )
}

function HelpDrawer({ section, nonce, onClose }: { section?: string; nonce: number; onClose: () => void }) {
  const [query, setQuery] = useState('')
  const [visible, setVisible] = useState<Set<string> | null>(null)
  const bodyRef = useRef<HTMLDivElement>(null)

  // Porta alla parte richiesta (anche se il pannello era già aperto).
  useEffect(() => {
    setQuery('')
    const el = section ? bodyRef.current?.querySelector<HTMLElement>(`[data-section="${section}"]`) : null
    if (el) el.scrollIntoView({ block: 'start' })
    else bodyRef.current?.scrollTo({ top: 0 })
  }, [section, nonce])

  // Ricerca: tiene solo le parti che contengono tutte le parole scritte.
  useEffect(() => {
    const words = normalize(query).split(/\s+/).filter(Boolean)
    if (!words.length || !bodyRef.current) {
      setVisible(null)
      return
    }
    const found = new Set<string>()
    bodyRef.current.querySelectorAll<HTMLElement>('[data-section]').forEach((el) => {
      const text = normalize(el.textContent ?? '')
      if (words.every((w) => text.includes(w))) found.add(el.dataset.section!)
    })
    setVisible(found)
  }, [query])

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.stopPropagation()
        onClose()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [onClose])

  const goTo = (id: string) => bodyRef.current?.querySelector<HTMLElement>(`[data-section="${id}"]`)?.scrollIntoView({ block: 'start', behavior: 'smooth' })

  return (
    <div className="help-layer">
      <div className="help-scrim" onClick={onClose} />
      <aside className="help-drawer manual" role="dialog" aria-label="Istruzioni">
        <div className="help-head">
          <h2>Istruzioni</h2>
          <Link to={section ? `/manuale#${section}` : '/manuale'} className="help-full" onClick={onClose}>
            Apri a pagina intera
          </Link>
          <button className="help-close" onClick={onClose} title="Chiudi (Esc)" aria-label="Chiudi">
            ✕
          </button>
        </div>
        <input
          className="help-search"
          type="search"
          placeholder="Cerca nelle istruzioni (es. muffola, ODF, guasto)"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <nav className="help-chips">
          {SECTIONS.filter((s) => !visible || visible.has(s.id)).map((s) => (
            <button key={s.id} className={s.id === section ? 'active' : ''} onClick={() => goTo(s.id)}>
              {s.title}
            </button>
          ))}
        </nav>
        <div className="help-body manual-body" ref={bodyRef}>
          {SECTIONS.map((s) => (
            <section key={s.id} data-section={s.id} hidden={visible ? !visible.has(s.id) : false}>
              <h2>{s.title}</h2>
              {s.body}
            </section>
          ))}
          {visible && visible.size === 0 && <p className="muted">Nessuna parte delle istruzioni contiene «{query}».</p>}
        </div>
      </aside>
    </div>
  )
}

function normalize(s: string) {
  return s
    .toLowerCase()
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
}

/** Piccolo «?» accanto a un titolo: apre le istruzioni sulla parte giusta. */
export function HelpLink({ section, label }: { section: string; label?: string }) {
  const { openHelp } = useHelp()
  const title = SECTIONS.find((s) => s.id === section)?.title
  return (
    <button
      type="button"
      className="help-link"
      title={label ?? `Istruzioni: ${title ?? ''}`}
      aria-label={label ?? `Istruzioni: ${title ?? ''}`}
      onClick={(e) => {
        e.stopPropagation()
        openHelp(section)
      }}
    >
      ?
    </button>
  )
}
