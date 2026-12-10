// Pantalla de acceso (RS-12). Misma tarjeta que la demo.
import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'

import { mensajeDeError } from '../api/errores.js'
import { useAuth } from '../context/AuthContext.jsx'
import ui from '../styles/ui.module.css'

export default function Login() {
  const { iniciarSesion, vencida } = useAuth()
  const { state } = useLocation()               // trae el aviso que deja la pantalla de registro
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  async function enviar(evento) {
    evento.preventDefault()                     // evita que el navegador recargue la página
    setError('')
    setEnviando(true)                           // desactiva el botón: no se envía dos veces
    try {
      await iniciarSesion(email, password)      // si resulta, RutaPublica redirige sola
    } catch (e) {
      setError(mensajeDeError(e))               // incluye "Cuenta bloqueada… N minuto(s)"
      setEnviando(false)
    }
  }

  return (
    <main>
      <form className={`${ui.tarjeta} ${ui.angosta}`} onSubmit={enviar}>
        <h1>Iniciar sesión</h1>
        <p className={ui.sub}>Acceso con correo institucional.</p>

        {state?.aviso && <p className={ui.exito} role="status">{state.aviso}</p>}
        {vencida && <p className={ui.exito} role="status">Tu sesión expiró. Vuelve a iniciar sesión.</p>}
        {error && <p className={ui.error} role="alert">{error}</p>}

        <label className={ui.campo}>
          Correo institucional
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                 autoComplete="username" placeholder="nombre@uahurtado.cl" required autoFocus />
        </label>
        <label className={ui.campo}>
          Contraseña
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                 autoComplete="current-password" required />
        </label>
        <button className={ui.boton} disabled={enviando}>{enviando ? 'Entrando…' : 'Entrar'}</button>

        <p className={ui.nota}>
          ¿Eres investigador y no tienes cuenta? <Link to="/registro">Regístrate</Link>
        </p>
        <p className={ui.nota}>Tras 5 intentos fallidos la cuenta se bloquea temporalmente. La sesión dura 60 minutos.</p>
      </form>
    </main>
  )
}
