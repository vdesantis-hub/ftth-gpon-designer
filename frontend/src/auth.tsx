import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, type Permission, type User } from './api'

interface AuthState {
  user: User | null
  loading: boolean
  setUser: (user: User | null) => void
  refresh: () => Promise<void>
  logout: () => Promise<void>
  can: (permission: Permission) => boolean
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      setUser(await api.me())
    } catch {
      setUser(null)
    }
  }, [])

  useEffect(() => {
    // La sessione è nel cookie: si chiede al server chi siamo.
    api
      .me()
      .then(setUser, () => setUser(null))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    const onLogout = () => setUser(null)
    const onPassword = () => setUser((u) => (u ? { ...u, must_change_password: true } : u))
    window.addEventListener('ftth:logout', onLogout)
    window.addEventListener('ftth:password', onPassword)
    return () => {
      window.removeEventListener('ftth:logout', onLogout)
      window.removeEventListener('ftth:password', onPassword)
    }
  }, [])

  const logout = useCallback(async () => {
    try {
      await api.logout()
    } finally {
      setUser(null)
    }
  }, [])

  const can = useCallback((permission: Permission) => !!user?.permissions.includes(permission), [user])

  return <AuthContext.Provider value={{ user, loading, setUser, refresh, logout, can }}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth va usato dentro AuthProvider')
  return ctx
}
