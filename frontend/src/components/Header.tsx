import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth'

export default function Header({ children }: { children?: ReactNode }) {
  const { user, logout } = useAuth()
  return (
    <header className="header">
      <Link to="/" className="brand">
        FTTH GPON Designer
      </Link>
      <div className="header-middle">{children}</div>
      <span className="muted">{user?.name}</span>
      <button className="link" onClick={logout}>
        Esci
      </button>
    </header>
  )
}
