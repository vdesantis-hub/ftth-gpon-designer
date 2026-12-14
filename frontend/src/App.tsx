import { Navigate, Route, Routes } from 'react-router-dom'
import ManualPage from './pages/ManualPage'
import { useAuth } from './auth'
import AccountPage from './pages/AccountPage'
import LoginPage from './pages/LoginPage'
import ProjectMapPage from './pages/ProjectMapPage'
import ProjectsPage from './pages/ProjectsPage'
import UsersPage from './pages/UsersPage'

export default function App() {
  const { user, loading, can } = useAuth()
  if (loading) return <div className="centered">Caricamento…</div>
  if (!user) return <LoginPage />
  if (user.must_change_password) return <AccountPage forced />
  return (
    <Routes>
      <Route path="/" element={<ProjectsPage />} />
      <Route path="/progetti/:id" element={<ProjectMapPage />} />
      <Route path="/account" element={<AccountPage />} />
      <Route path="/manuale" element={<ManualPage />} />
      {can('utenti') && <Route path="/utenti" element={<UsersPage />} />}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
