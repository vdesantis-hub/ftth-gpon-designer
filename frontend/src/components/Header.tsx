import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import logo from '../assets/alconn-logo.png'
import mark from '../assets/alconn-mark.png'
import { useAuth } from '../auth'

export default function Header({ children }: { children?: ReactNode }) {
  const { user, logout, can } = useAuth()
  return (
    <header className="header">
      <Link to="/" className="brand">
        <img className="brand-logo" src={logo} alt="Alconn" />
        <img className="brand-mark" src={mark} alt="Alconn" />
        <span className="brand-text">FTTH GPON Designer</span>
      </Link>
      <div className="header-middle">{children}</div>
      <Link to="/manuale" className="header-link" title="Manuale d'uso">
        <span className="manual-label">Manuale</span>
        <span className="manual-icon" aria-hidden="true">?</span>
      </Link>
      {can('utenti') && (
        <Link to="/utenti" className="header-link">
          Utenti
        </Link>
      )}
      <Link to="/account" className="muted header-user" title={user?.role_label} data-initials={initials(user?.name)}>
        {user?.name}
      </Link>
      <button className="link" onClick={() => logout()}>
        Esci
      </button>
    </header>
  )
}

/** Iniziali per il cerchietto dell'utente in alto a destra (es. "Mario Rossi" → "MR"). */
function initials(name?: string) {
  const parts = (name ?? '').trim().split(/\s+/).filter(Boolean)
  return parts.slice(0, 2).map((p) => p[0]!.toUpperCase()).join('')
}
