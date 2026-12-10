// Barra superior: logo, ayudas de accesibilidad (RNF-13) y, con sesión, quién eres y "Salir".
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { useAuth } from '../context/AuthContext.jsx'
import ui from '../styles/ui.module.css'
import estilos from './Cabecera.module.css'

const CLAVE = 'tortufolio_accesibilidad'

// Valores iniciales: lo guardado antes; si no hay nada, el modo oscuro sigue al sistema operativo.
function leerPreferencias() {
  const base = {
    oscuro: window.matchMedia('(prefers-color-scheme: dark)').matches,
    contraste: false,
    lupa: false,
  }
  try {
    return { ...base, ...JSON.parse(localStorage.getItem(CLAVE)) }
  } catch {
    return base                             // navegador sin almacenamiento o dato dañado
  }
}

const OPCIONES = [
  { clave: 'oscuro', texto: 'Modo oscuro' },
  { clave: 'contraste', texto: 'Alto contraste' },
  { clave: 'lupa', texto: 'Lupa' },
]

export default function Cabecera() {
  const { usuario, cerrarSesion } = useAuth()
  const [preferencias, setPreferencias] = useState(leerPreferencias)

  // Cada cambio se refleja en <html data-oscuro="true">, que global.css usa para cambiar colores.
  useEffect(() => {
    for (const { clave } of OPCIONES) document.documentElement.dataset[clave] = preferencias[clave]
    try {
      localStorage.setItem(CLAVE, JSON.stringify(preferencias))
    } catch { /* si no se puede guardar, solo dura hasta recargar */ }
  }, [preferencias])

  return (
    <header className={estilos.cabecera}>
      <div className={estilos.logo}>🐢 TortuFolio</div>
      <div className={estilos.derecha}>
        {OPCIONES.map(({ clave, texto }) => (
          <label key={clave}>
            <input
              type="checkbox"
              checked={preferencias[clave]}
              onChange={(e) => setPreferencias({ ...preferencias, [clave]: e.target.checked })}
            />{' '}
            {texto}
          </label>
        ))}
        {usuario && (
          <>
            <span className={estilos.quien}>
              <Link to="/cuenta" title="Mi cuenta" className={estilos.cuenta}>{usuario.full_name}</Link> · {usuario.rol}
            </span>
            <button className={ui.secundario} onClick={cerrarSesion}>Salir</button>
          </>
        )}
      </div>
    </header>
  )
}
