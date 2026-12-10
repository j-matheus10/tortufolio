// Estructura de las pantallas con sesión: menú lateral a la izquierda y contenido a la derecha.
import { NavLink, Outlet } from 'react-router-dom'

import { useAuth } from '../context/AuthContext.jsx'
import { SECCIONES } from '../secciones.js'
import estilos from './Marco.module.css'

export default function Marco() {
  const { usuario } = useAuth()
  const visibles = SECCIONES.filter((s) => s.roles.includes(usuario.rol))   // RS-13: menú según el rol

  return (
    <div className={estilos.marco}>
      <nav className={estilos.menu} aria-label="Principal">
        {visibles.map((s) => (
          // NavLink sabe si es la página actual: se le puede dar otro estilo
          <NavLink
            key={s.ruta}
            to={s.ruta}
            className={({ isActive }) => (isActive ? `${estilos.enlace} ${estilos.activo}` : estilos.enlace)}
          >
            {s.nombre}
          </NavLink>
        ))}
      </nav>
      <main className={estilos.contenido}>
        <Outlet /> {/* aquí aparece la pantalla elegida */}
      </main>
    </div>
  )
}
