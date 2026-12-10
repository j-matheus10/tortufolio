// Punto de entrada: monta React dentro de <div id="root">.
import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import App from './App.jsx'
import { AuthProvider } from './context/AuthContext.jsx'
import './styles/global.css'              // colores y estilos base: se cargan una sola vez

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode> {/* solo en desarrollo: ayuda a detectar errores */}
    {/* BrowserRouter lee la dirección del navegador y decide qué pantalla mostrar. */}
    <BrowserRouter>
      <AuthProvider> {/* todo lo de adentro puede saber quién inició sesión */}
        <App />
      </AuthProvider>
    </BrowserRouter>
  </React.StrictMode>,
)
