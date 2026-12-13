import { Navigate, Route, Routes } from 'react-router-dom'
import { useAuth } from './auth'
import LoginPage from './pages/LoginPage'
import ProjectMapPage from './pages/ProjectMapPage'
import ProjectsPage from './pages/ProjectsPage'

export default function App() {
  const { user, loading } = useAuth()
  if (loading) return <div className="centered">Caricamento…</div>
  if (!user) return <LoginPage />
  return (
    <Routes>
      <Route path="/" element={<ProjectsPage />} />
      <Route path="/progetti/:id" element={<ProjectMapPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
