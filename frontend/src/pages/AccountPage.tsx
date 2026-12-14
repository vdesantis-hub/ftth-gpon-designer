import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import Header from '../components/Header'

const RULES = 'Almeno 12 caratteri, con almeno tre tipi tra minuscole, maiuscole, cifre e simboli, senza il tuo nome.'

/** Il mio account: cambio password (obbligatorio al primo accesso), codici di recupero, uscita ovunque. */
export default function AccountPage({ forced = false }: { forced?: boolean }) {
  const { user, refresh, logout } = useAuth()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [repeat, setRepeat] = useState('')
  const [msg, setMsg] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [codes, setCodes] = useState<string[] | null>(null)
  const [busy, setBusy] = useState(false)

  async function changePassword(e: FormEvent) {
    e.preventDefault()
    if (next !== repeat) return setMsg({ kind: 'error', text: 'Le due password nuove non coincidono.' })
    setBusy(true)
    setMsg(null)
    try {
      await api.changePassword(current, next)
      setCurrent('')
      setNext('')
      setRepeat('')
      setMsg({ kind: 'ok', text: 'Password cambiata. Gli altri dispositivi sono stati disconnessi.' })
      await refresh()
    } catch (err) {
      setMsg({ kind: 'error', text: err instanceof Error ? err.message : 'Errore' })
    } finally {
      setBusy(false)
    }
  }

  async function regenerate() {
    const password = window.prompt('Per generare nuovi codici di recupero scrivi la tua password:')
    if (!password) return
    try {
      setCodes((await api.newRecoveryCodes(password)).recovery_codes)
    } catch (err) {
      setMsg({ kind: 'error', text: err instanceof Error ? err.message : 'Errore' })
    }
  }

  return (
    <>
      {!forced && <Header />}
      <main className="page narrow">
        <section className="card">
          <h2>{forced ? 'Scegli una nuova password' : 'Il mio account'}</h2>
          <p>
            {user?.name} · {user?.email} · <strong>{user?.role_label}</strong>
          </p>
          {forced && <p>La password che hai ricevuto è provvisoria: sceglierne una tua per continuare.</p>}
          <form onSubmit={changePassword}>
            <label>
              Password attuale
              <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
            </label>
            <label>
              Nuova password
              <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} required />
            </label>
            <label>
              Ripeti la nuova password
              <input type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} required />
            </label>
            <p className="muted small">{RULES}</p>
            {msg && <p className={msg.kind === 'ok' ? 'ok' : 'error'}>{msg.text}</p>}
            <div className="row">
              <button type="submit" disabled={busy}>
                Cambia password
              </button>
              {forced && (
                <button type="button" className="secondary" onClick={() => logout()}>
                  Esci
                </button>
              )}
            </div>
          </form>
        </section>

        {!forced && (
          <section className="card">
            <h2>Sicurezza</h2>
            <p>
              Verifica in due passi: <strong>{user?.totp_enabled ? 'attiva' : 'non attiva'}</strong>
            </p>
            <div className="row">
              <button className="secondary" onClick={regenerate}>
                Nuovi codici di recupero
              </button>
              <button
                className="secondary"
                onClick={async () => {
                  if (window.confirm('Chiudere la sessione su tutti i dispositivi, compreso questo?')) {
                    await api.logoutAll()
                    window.dispatchEvent(new Event('ftth:logout'))
                  }
                }}
              >
                Esci da tutti i dispositivi
              </button>
            </div>
            {codes && (
              <>
                <p>Nuovi codici (i vecchi non valgono più). Salvali ora: non verranno più mostrati.</p>
                <ol className="recovery-codes">
                  {codes.map((c) => (
                    <li key={c}>
                      <code>{c}</code>
                    </li>
                  ))}
                </ol>
              </>
            )}
            <p className="muted small">
              Telefono cambiato o perso? Usa un codice di recupero per entrare, poi chiedi all'amministratore di azzerare
              la verifica: al prossimo accesso la riattivi sul telefono nuovo.
            </p>
          </section>
        )}
      </main>
    </>
  )
}
