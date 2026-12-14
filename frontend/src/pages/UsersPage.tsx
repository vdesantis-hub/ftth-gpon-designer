import { useEffect, useState, type FormEvent } from 'react'
import { api, type AdminUser, type AuditEntry, type Role } from '../api'
import { useAuth } from '../auth'
import Header from '../components/Header'

const ROLES: { role: Role; label: string; text: string }[] = [
  { role: 'amministratore', label: 'Amministratore', text: 'tutto, compresi utenti e registro' },
  { role: 'progettista', label: 'Progettista', text: 'disegna e modifica progetti e rete' },
  { role: 'tecnico', label: 'Tecnico', text: 'cartelle, giunzioni e note dei nodi' },
  { role: 'consultazione', label: 'Consultazione', text: 'vede, stampa ed esporta' },
]

const ACTIONS: Record<string, string> = {
  accesso: 'Accesso',
  accesso_fallito: 'Accesso fallito',
  account_bloccato: 'Account bloccato',
  uscita: 'Uscita',
  uscita_ovunque: 'Uscita da tutti i dispositivi',
  verifica_attivata: 'App di autenticazione attivata',
  verifica_azzerata: 'Verifica azzerata',
  password_cambiata: 'Password cambiata',
  password_reimpostata: 'Password reimpostata',
  codici_recupero_rigenerati: 'Nuovi codici di recupero',
  utente_creato: 'Utente creato',
  utente_modificato: 'Utente modificato',
  account_sbloccato: 'Account sbloccato',
  sessioni_chiuse: 'Sessioni chiuse',
  modifica: 'Modifica',
}

const fmt = new Intl.DateTimeFormat('it-IT', { dateStyle: 'short', timeStyle: 'short' })
const date = (s: string | null) => (s ? fmt.format(new Date(s.endsWith('Z') ? s : `${s}Z`)) : '—')

/** Gestione utenti e registro (solo amministratori). */
export default function UsersPage() {
  const { user: me, refresh } = useAuth()
  const [users, setUsers] = useState<AdminUser[] | null>(null)
  const [log, setLog] = useState<AuditEntry[] | null>(null)
  const [tab, setTab] = useState<'utenti' | 'registro'>('utenti')
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState<Role>('consultazione')
  const [msg, setMsg] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)
  const [secret, setSecret] = useState<{ who: string; password: string } | null>(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    api.users().then(setUsers, (e: Error) => setMsg({ kind: 'error', text: e.message }))
    api.audit().then(setLog, () => undefined)
  }, [reload])

  async function act(action: () => Promise<unknown>, ok?: string) {
    setMsg(null)
    try {
      await action()
      if (ok) setMsg({ kind: 'ok', text: ok })
    } catch (err) {
      setMsg({ kind: 'error', text: err instanceof Error ? err.message : 'Errore' })
    } finally {
      setReload((k) => k + 1)
    }
  }

  function create(e: FormEvent) {
    e.preventDefault()
    act(async () => {
      const u = await api.createUser({ email, name, role })
      setSecret({ who: u.email, password: u.temporary_password })
      setEmail('')
      setName('')
    })
  }

  return (
    <>
      <Header />
      <main className="page">
        <div className="row tabs">
          <button className={tab === 'utenti' ? '' : 'secondary'} onClick={() => setTab('utenti')}>
            Utenti
          </button>
          <button className={tab === 'registro' ? '' : 'secondary'} onClick={() => setTab('registro')}>
            Registro accessi e modifiche
          </button>
        </div>
        {msg && <p className={msg.kind === 'ok' ? 'ok' : 'error'}>{msg.text}</p>}
        {secret && (
          <div className="notice secret-box">
            <p>
              Password provvisoria per <strong>{secret.who}</strong>: <code>{secret.password}</code>
            </p>
            <p className="muted small">
              Comunicala all'utente di persona o per telefono, non per email. Al primo accesso dovrà cambiarla e attivare
              l'app di autenticazione. Non verrà più mostrata.
            </p>
            <button className="secondary" onClick={() => setSecret(null)}>
              Fatto
            </button>
          </div>
        )}

        {tab === 'utenti' && (
          <>
            <section className="card">
              <h2>Nuovo utente</h2>
              <form className="row" onSubmit={create}>
                <input placeholder="Nome e cognome" value={name} onChange={(e) => setName(e.target.value)} required />
                <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
                <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
                  {ROLES.map((r) => (
                    <option key={r.role} value={r.role}>
                      {r.label}
                    </option>
                  ))}
                </select>
                <button type="submit">Crea</button>
              </form>
              <ul className="muted small roles-help">
                {ROLES.map((r) => (
                  <li key={r.role}>
                    <strong>{r.label}</strong>: {r.text}
                  </li>
                ))}
              </ul>
            </section>

            <section className="card">
              <h2>Utenti</h2>
              {!users ? (
                <p className="muted">Caricamento…</p>
              ) : (
                <table className="users">
                  <thead>
                    <tr>
                      <th>Nome</th>
                      <th>Email</th>
                      <th>Ruolo</th>
                      <th>Stato</th>
                      <th>Ultimo accesso</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.id} className={u.active ? '' : 'inactive'}>
                        <td>{u.name}</td>
                        <td>{u.email}</td>
                        <td>
                          <select
                            value={u.role}
                            disabled={u.id === me?.id}
                            onChange={(e) => act(() => api.updateUser(u.id, { role: e.target.value as Role }), `Ruolo di ${u.name} aggiornato`)}
                          >
                            {ROLES.map((r) => (
                              <option key={r.role} value={r.role}>
                                {r.label}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="small">
                          {!u.active ? 'disattivato' : u.locked ? 'bloccato' : 'attivo'}
                          {u.must_change_password && ' · password provvisoria'}
                          {!u.totp_enabled && ' · app non attivata'}
                        </td>
                        <td className="small">{date(u.last_login_at)}</td>
                        <td className="actions">
                          {u.locked && (
                            <button className="link" onClick={() => act(() => api.unlockUser(u.id), `${u.name} sbloccato`)}>
                              Sblocca
                            </button>
                          )}
                          <button
                            className="link"
                            onClick={() => {
                              const email = window.prompt(`Nuova email per ${u.name}:`, u.email)?.trim()
                              if (email && email !== u.email)
                                act(async () => {
                                  await api.updateUser(u.id, { email })
                                  if (u.id === me?.id) await refresh()
                                }, `Email di ${u.name} cambiata in ${email}: da ora si entra con questa`)
                            }}
                          >
                            Cambia email
                          </button>
                          <button
                            className="link"
                            onClick={() =>
                              window.confirm(`Reimpostare la password di ${u.name}? Riceverà una password provvisoria.`) &&
                              act(async () => setSecret({ who: u.email, password: (await api.resetPassword(u.id)).temporary_password }))
                            }
                          >
                            Reimposta password
                          </button>
                          <button
                            className="link"
                            onClick={() =>
                              window.confirm(`Azzerare l'app di autenticazione di ${u.name}? Al prossimo accesso la riattiverà.`) &&
                              act(() => api.reset2fa(u.id), `Verifica di ${u.name} azzerata`)
                            }
                          >
                            Azzera verifica
                          </button>
                          {u.id !== me?.id && (
                            <button
                              className="link danger"
                              onClick={() =>
                                act(() => api.updateUser(u.id, { active: !u.active }), u.active ? `${u.name} disattivato` : `${u.name} riattivato`)
                              }
                            >
                              {u.active ? 'Disattiva' : 'Riattiva'}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </>
        )}

        {tab === 'registro' && (
          <section className="card">
            <h2>Registro accessi e modifiche</h2>
            {!log ? (
              <p className="muted">Caricamento…</p>
            ) : (
              <table className="audit">
                <thead>
                  <tr>
                    <th>Quando</th>
                    <th>Utente</th>
                    <th>Indirizzo IP</th>
                    <th>Evento</th>
                    <th>Dettaglio</th>
                  </tr>
                </thead>
                <tbody>
                  {log.map((e) => (
                    <tr key={e.id} className={e.action.includes('fallito') || e.action.includes('bloccato') ? 'warn' : ''}>
                      <td className="small">{date(e.at)}</td>
                      <td>{e.user_email ?? '—'}</td>
                      <td className="small">{e.ip ?? '—'}</td>
                      <td>{ACTIONS[e.action] ?? e.action}</td>
                      <td className="small">{e.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )}
      </main>
    </>
  )
}
