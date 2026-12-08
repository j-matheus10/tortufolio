// "Porteros" de las rutas. <Outlet /> significa "dibuja aquí la pantalla pedida".
// Ojo: esto solo ordena lo que se VE. La seguridad real la pone el backend en cada endpoint.
import { Navigate, Outlet, useLocation } from 'react-router-dom'

import { leerToken } from '../api/client.js'
import { useAuth } from '../context/AuthContext.jsx'
import { INICIO } from '../secciones.js'
import ui from '../styles/ui.module.css'

export function RutaPrivada() {
  const { usuario, cargando, errorCarga, recuperar, cerrarSesion } = useAuth()
  const aqui = useLocation()

  if (cargando) return <p className={ui.estado} role="status">Cargando…</p>

  // Hay token pero el servidor no respondió: se ofrece reintentar.
  if (!usuario && errorCarga && leerToken()) {
    return (
      <div className={`${ui.tarjeta} ${ui.angosta}`}>
        <p className={ui.error} role="alert">{errorCarga}</p>
        <button className={ui.boton} onClick={recuperar}>Reintentar</button>{' '}
        <button className={ui.secundario} onClick={cerrarSesion}>Salir</button>
      </div>
    )
  }

  // Sin sesión: al login, recordando a dónde quería ir.
  if (!usuario) return <Navigate to="/login" replace state={{ desde: aqui.pathname }} />
  return <Outlet />
}

export function RutaPublica() {
  const { usuario, cargando } = useAuth()
  const { state } = useLocation()
  if (cargando) return <p className={ui.estado} role="status">Cargando…</p>
  // Con sesión no tiene sentido ver el login: se va a donde quería, o al inicio.
  if (usuario) return <Navigate to={state?.desde || INICIO} replace />
  return <Outlet />
}

export function RutaPorRol({ roles }) {
  const { usuario } = useAuth()
  if (!roles.includes(usuario.rol)) return <Navigate to={INICIO} replace />
  return <Outlet />
}
