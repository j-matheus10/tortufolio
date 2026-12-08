// Registro público de investigadores (POST /auth/register). El rol lo fija el servidor.
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { api } from '../api/client.js'
import { mensajeDeError } from '../api/errores.js'
import { FACULTADES } from '../constantes.js'
import ui from '../styles/ui.module.css'

const VACIO = { full_name: '', email: '', facultad: '', password: '', repetida: '' }

export default function Registro() {
  const navegar = useNavigate()
  const [datos, setDatos] = useState(VACIO)     // un solo objeto para todo el formulario
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  // Devuelve la función que actualiza UN campo y deja los demás igual.
  const cambiar = (campo) => (e) => setDatos({ ...datos, [campo]: e.target.value })

  async function enviar(evento) {
    evento.preventDefault()
    setError('')
    const { repetida, ...cuerpo } = datos       // "repetida" se revisa aquí y no se envía
    if (cuerpo.password !== repetida) {
      setError('Las contraseñas no coinciden.')
      return
    }
    setEnviando(true)
    try {
      await api.post('/auth/register', cuerpo)
      navegar('/login', { state: { aviso: 'Cuenta creada. Ya puedes iniciar sesión.' } })
    } catch (e) {
      setError(mensajeDeError(e))               // correo repetido, dominio incorrecto, etc.
      setEnviando(false)
    }
  }

  return (
    <main>
      <form className={`${ui.tarjeta} ${ui.angosta}`} onSubmit={enviar}>
        <h1>Crear cuenta</h1>
        <p className={ui.sub}>Para investigadores con correo @uahurtado.cl.</p>
        {error && <p className={ui.error} role="alert">{error}</p>}

        <label className={ui.campo}>
          Nombre completo
          <input type="text" value={datos.full_name} onChange={cambiar('full_name')}
                 autoComplete="name" minLength={2} maxLength={150} required autoFocus />
        </label>
        <label className={ui.campo}>
          Correo institucional
          <input type="email" value={datos.email} onChange={cambiar('email')}
                 autoComplete="username" placeholder="nombre@uahurtado.cl" required />
        </label>
        <label className={ui.campo}>
          Facultad
          <select value={datos.facultad} onChange={cambiar('facultad')} required>
            <option value="">Elige una…</option>
            {FACULTADES.map((f) => <option key={f.valor} value={f.valor}>{f.texto}</option>)}
          </select>
        </label>
        <label className={ui.campo}>
          Contraseña (mínimo 8 caracteres)
          <input type="password" value={datos.password} onChange={cambiar('password')}
                 autoComplete="new-password" minLength={8} maxLength={128} required />
        </label>
        <label className={ui.campo}>
          Repite la contraseña
          <input type="password" value={datos.repetida} onChange={cambiar('repetida')}
                 autoComplete="new-password" required />
        </label>
        <button className={ui.boton} disabled={enviando}>{enviando ? 'Creando…' : 'Crear cuenta'}</button>

        <p className={ui.nota}>¿Ya tienes cuenta? <Link to="/login">Inicia sesión</Link></p>
      </form>
    </main>
  )
}
