// Crear una cuenta (con correo, contraseña y rol) o editar nombre, facultad y rol.
import { useState } from 'react'

import Aviso from '../../components/Aviso.jsx'
import { FACULTADES, ROLES } from '../../constantes.js'
import { useAccion } from '../../hooks/useAccion.js'
import estilos from '../../styles/listas.module.css'
import ui from '../../styles/ui.module.css'

export default function FormularioUsuario({ usuario, propio, guardar, cancelar }) {
  const [datos, setDatos] = useState(usuario
    ? { full_name: usuario.full_name, facultad: usuario.facultad, rol: usuario.rol }
    : { email: '', full_name: '', facultad: '', rol: '', password: '' })
  const { aviso, ocupado, ejecutar } = useAccion()

  const cambiar = (e) => setDatos({ ...datos, [e.target.name]: e.target.value })

  function enviar(evento) {
    evento.preventDefault()                     // los campos obligatorios los revisa el navegador
    ejecutar(() => guardar(datos))
  }

  return (
    <form className={ui.tarjeta} onSubmit={enviar} aria-label={usuario ? 'Editar usuario' : 'Nuevo usuario'}>
      <div className={estilos.formulario}>
        <h2>{usuario ? `Editar: ${usuario.email}` : 'Nuevo usuario'}</h2>
        <Aviso aviso={aviso} />
        {!usuario && (
          <label className={ui.campo}>
            Correo
            <input type="email" name="email" value={datos.email} onChange={cambiar} autoComplete="off" required autoFocus />
          </label>
        )}
        <label className={ui.campo}>
          Nombre completo
          <input type="text" name="full_name" value={datos.full_name} onChange={cambiar} minLength={2} maxLength={150} required />
        </label>
        <label className={ui.campo}>
          Facultad
          <select name="facultad" value={datos.facultad} onChange={cambiar} required>
            <option value="">Elige una…</option>
            {FACULTADES.map((f) => <option key={f.valor} value={f.valor}>{f.texto}</option>)}
          </select>
        </label>
        <label className={ui.campo}>
          Rol
          <select name="rol" value={datos.rol} onChange={cambiar} required disabled={propio}>
            <option value="">Elige uno…</option>
            {ROLES.map((r) => <option key={r.valor} value={r.valor}>{r.texto}</option>)}
          </select>
        </label>
        {propio && <p className={ui.sub}>No puedes cambiar tu propio rol.</p>}
        {!usuario && (
          <label className={ui.campo}>
            Contraseña inicial (mínimo 8 caracteres)
            <input type="password" name="password" value={datos.password} onChange={cambiar}
                   autoComplete="new-password" minLength={8} maxLength={128} required />
          </label>
        )}
        <div className={estilos.botones}>
          <button className={ui.boton} disabled={ocupado}>{usuario ? 'Guardar cambios' : 'Crear usuario'}</button>
          <button type="button" className={ui.secundario} onClick={cancelar}>Cancelar</button>
        </div>
      </div>
    </form>
  )
}
