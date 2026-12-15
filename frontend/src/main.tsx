import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import 'maplibre-gl/dist/maplibre-gl.css'
import './index.css'
import App from './App.tsx'
import { AuthProvider } from './auth.tsx'
import { HelpProvider } from './help.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <HelpProvider>
          <App />
        </HelpProvider>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
