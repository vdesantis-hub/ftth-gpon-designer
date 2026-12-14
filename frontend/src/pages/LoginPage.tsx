import { useState, type FormEvent } from 'react'
import { api, type LoginStep, type User } from '../api'
import { useAuth } from '../auth'

type Stage =
  | { kind: 'password' }
  | { kind: 'codice'; pending: string }
  | { kind: 'attivazione'; pending: string; secret: string; qr: string }
  | { kind: 'codici'; user: User; codes: string[] }

/** Accesso in due passi: password, poi il codice a 6 cifre dell'app di autenticazione. */
export default function LoginPage() {
  const { setUser } = useAuth()
  const [stage, setStage] = useState<Stage>({ kind: 'password' })
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [useRecovery, setUseRecovery] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  function next(step: LoginStep) {
    setCode('')
    if (step.step === 'codice') setStage({ kind: 'codice', pending: step.pending })
    else if (step.step === 'attivazione') setStage({ kind: 'attivazione', pending: step.pending, secret: step.secret, qr: step.qr })
    else if (step.recovery_codes) setStage({ kind: 'codici', user: step.user, codes: step.recovery_codes })
    else {
      if (step.recovery_codes_left !== undefined && step.recovery_codes_left <= 3) {
        window.alert(`Ti restano ${step.recovery_codes_left} codici di recupero: generane di nuovi da "Il mio account".`)
      }
      setUser(step.user)
    }
  }

  async function run(action: () => Promise<LoginStep>) {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      next(await action())
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Accesso non riuscito'
      if (message.startsWith('Accesso scaduto')) {
        setStage({ kind: 'password' })
        setPassword('')
      }
      setError(message)
    } finally {
      setBusy(false)
    }
  }

  function submitPassword(e: FormEvent) {
    e.preventDefault()
    run(() => api.login(email, password))
  }

  function submitCode(e: FormEvent) {
    e.preventDefault()
    if (stage.kind !== 'codice' && stage.kind !== 'attivazione') return
    run(() => api.loginVerify(stage.pending, code))
  }

  if (stage.kind === 'codici') {
    return (
      <div className="centered">
        <div className="card login wide">
          <h1>Codici di recupero</h1>
          <p>
            L'app di autenticazione è attiva. Salva questi 10 codici in un posto sicuro (per esempio stampali): ognuno
            permette <strong>un</strong> accesso se perdi il telefono. Non verranno più mostrati.
          </p>
          <ol className="recovery-codes">
            {stage.codes.map((c) => (
              <li key={c}>
                <code>{c}</code>
              </li>
            ))}
          </ol>
          <div className="row">
            <button type="button" className="secondary" onClick={() => navigator.clipboard?.writeText(stage.codes.join('\n'))}>
              Copia
            </button>
            <button type="button" className="secondary" onClick={() => window.print()}>
              Stampa
            </button>
          </div>
          <button type="button" onClick={() => setUser(stage.user)}>
            Li ho salvati, entra
          </button>
        </div>
      </div>
    )
  }

  if (stage.kind === 'codice' || stage.kind === 'attivazione') {
    return (
      <div className="centered">
        <form className={stage.kind === 'attivazione' ? 'card login wide' : 'card login'} onSubmit={submitCode}>
          <h1>{stage.kind === 'attivazione' ? 'Attiva la verifica in due passi' : 'Codice di verifica'}</h1>
          {stage.kind === 'attivazione' ? (
            <>
              <p>
                Per proteggere l'accesso serve un'app di autenticazione sul telefono (Google Authenticator, Microsoft
                Authenticator o simili). Aprila, aggiungi un account e inquadra questo codice:
              </p>
              <img className="qr" src={stage.qr} alt="Codice QR per l'app di autenticazione" />
              <p className="muted small">
                Non puoi inquadrarlo? Inserisci a mano questa chiave: <code className="secret">{stage.secret}</code>
              </p>
              <p>Poi scrivi qui il codice a 6 cifre che mostra l'app.</p>
            </>
          ) : useRecovery ? (
            <p>Scrivi uno dei codici di recupero che hai salvato (es. abcd-1234). Ogni codice vale una volta sola.</p>
          ) : (
            <p>Apri l'app di autenticazione sul telefono e scrivi il codice a 6 cifre di FTTH GPON Designer.</p>
          )}
          <label>
            {useRecovery ? 'Codice di recupero' : 'Codice'}
            <input
              value={code}
              onChange={(e) => setCode(e.target.value)}
              inputMode={useRecovery ? 'text' : 'numeric'}
              autoComplete="one-time-code"
              pattern={useRecovery ? undefined : '[0-9 ]{6,7}'}
              maxLength={useRecovery ? 12 : 7}
              autoFocus
              required
            />
          </label>
          {error && <p className="error">{error}</p>}
          <button type="submit" disabled={busy}>
            {busy ? 'Verifica…' : stage.kind === 'attivazione' ? 'Attiva ed entra' : 'Entra'}
          </button>
          <div className="row between">
            <button
              type="button"
              className="link"
              onClick={() => {
                setStage({ kind: 'password' })
                setError(null)
              }}
            >
              ← Indietro
            </button>
            {stage.kind === 'codice' && (
              <button
                type="button"
                className="link"
                onClick={() => {
                  setUseRecovery((v) => !v)
                  setCode('')
                }}
              >
                {useRecovery ? 'Usa il codice dell’app' : 'Ho perso il telefono'}
              </button>
            )}
          </div>
        </form>
      </div>
    )
  }

  return (
    <div className="centered">
      <form className="card login" onSubmit={submitPassword}>
        <h1>FTTH GPON Designer</h1>
        <label>
          Email
          <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Password
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        {error && <p className="error">{error}</p>}
        {notice && <p className="muted">{notice}</p>}
        <button type="submit" disabled={busy}>
          {busy ? 'Accesso…' : 'Avanti'}
        </button>
        <p className="muted small">Password dimenticata? Chiedi all'amministratore di reimpostarla.</p>
      </form>
    </div>
  )
}
