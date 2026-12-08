// Mapa de la aplicación: qué pantalla corresponde a cada dirección.
import { Navigate, Route, Routes } from 'react-router-dom'

import Cabecera from './components/Cabecera.jsx'
import Marco from './components/Marco.jsx'
import { RutaPorRol, RutaPrivada, RutaPublica } from './components/Rutas.jsx'
import EnConstruccion from './pages/EnConstruccion.jsx'
import Documentos from './pages/documentos/Documentos.jsx'
import Login from './pages/Login.jsx'
import MiCuenta from './pages/MiCuenta.jsx'
import Registro from './pages/Registro.jsx'
import Auditoria from './pages/auditoria/Auditoria.jsx'
import Newsletter from './pages/newsletter/Newsletter.jsx'
import Seguimiento from './pages/seguimiento/Seguimiento.jsx'
import Sugerencias from './pages/sugerencias/Sugerencias.jsx'
import Usuarios from './pages/usuarios/Usuarios.jsx'
import { INICIO, SECCIONES } from './secciones.js'

// Secciones ya construidas. Las que no están aquí muestran "En construcción".
const PANTALLAS = {
  '/seguimiento': <Seguimiento />,
  '/documentos': <Documentos />,
  '/newsletter': <Newsletter />,
  '/sugerencias': <Sugerencias />,
  '/auditoria': <Auditoria />,
  '/usuarios': <Usuarios />,
}

export default function App() {
  return (
    <>
      <Cabecera /> {/* va fuera de las rutas: se ve en todas las pantallas */}
      <Routes>
        {/* Solo SIN sesión */}
        <Route element={<RutaPublica />}>
          <Route path="/login" element={<Login />} />
          <Route path="/registro" element={<Registro />} />
        </Route>

        {/* Solo CON sesión: todas comparten el menú lateral (Marco) */}
        <Route element={<RutaPrivada />}>
          <Route element={<Marco />}>
            {/* "Mi cuenta" no va en el menú: se abre desde el nombre, arriba */}
            <Route path="/cuenta" element={<MiCuenta />} />
            {SECCIONES.map((s) => (
              <Route key={s.ruta} element={<RutaPorRol roles={s.roles} />}>
                <Route path={s.ruta} element={PANTALLAS[s.ruta] || <EnConstruccion seccion={s} />} />
              </Route>
            ))}
          </Route>
        </Route>

        {/* Cualquier otra dirección vuelve al inicio (y de ahí al login si no hay sesión) */}
        <Route path="*" element={<Navigate to={INICIO} replace />} />
      </Routes>
    </>
  )
}
