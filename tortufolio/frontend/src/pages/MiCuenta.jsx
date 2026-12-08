// Mi cuenta (todos los roles): editar los datos propios y cambiar la contraseña.
import { useState } from 'react'

import { api } from '../api/client.js'
import Aviso from '../components/Aviso.jsx'
import { FACULTADES } from '../constantes.js'
import { useAuth } from '../context/AuthContext.jsx'
import { useAccion } from '../hooks/useAccion.js'
import estilos from '../styles/listas.module.css'
import ui from '../styles/ui.module.css'

export default function MiCuenta() {
  const { usuario } = useAuth()
  return (
    <>
      <h1>Mi cuenta</h1>
      <p className={ui.sub}>{usuario.email} · {usuario.rol}</p>
      <MisDatos />
      <MiContrasena />
    </>
  )
}

function MisDatos() {
  const { usuario, actualizarUsuario } = useAuth()
  const [datos, setDatos] = useState({ full_name: usuario.full_name, facultad: usuario.facultad })
  const { aviso, ocupado, ejecutar } = useAccion()
  const cambiar = (e) => setDatos({ ...datos, [e.target.name]: e.target.value })

  function enviar(evento) {
    evento.preventDefault()
    ejecutar(async () => {
      const { data } = await api.patch('/auth/me', datos)
      actualizarUsuario(data)                     // el nombre de arriba cambia al instante
    }, 'Datos guardados.')
  }

  return (
    <form className={ui.tarjeta} onSubmit={enviar} aria-label="Mis datos">
      <div className={estilos.formulario}>
        <h2>Mis datos</h2>
        <Aviso aviso={aviso} />
        <label className={ui.campo}>
          Nombre completo
          <input type="text" name="full_name" value={datos.full_name} onChange={cambiar} minLength={2} maxLength={150} required />
        </label>
        <label className={ui.campo}>
          Facultad
          <select name="facultad" value={datos.facultad} onChange={cambiar} required>
            {FACULTADES.map((f) => <option key={f.valor} value={f.valor}>{f.texto}</option>)}
          </select>
        </label>
        <button className={ui.boton} disabled={ocupado}>Guardar datos</button>
      </div>
    </form>
  )
}

const VACIO = { current_password: '', new_password: '', repetida: '' }

function MiContrasena() {
  const [datos, setDatos] = useState(VACIO)
  const [distintas, setDistintas] = useState(false)
  const { aviso, ocupado, ejecutar } = useAccion()
  const cambiar = (e) => setDatos({ ...datos, [e.target.name]: e.target.value })

  async function enviar(evento) {
    evento.preventDefault()
    const { repetida, ...cuerpo } = datos         // "repetida" se revisa aquí y no se envía
    if (cuerpo.new_password !== repetida) return setDistintas(true)
    setDistintas(false)
    if (await ejecutar(() => api.post('/auth/cambiar-password', cuerpo), 'Contraseña cambiada.')) setDatos(VACIO)
    return undefined
  }

  const campos = [
    { name: 'current_password', texto: 'Contraseña actual', auto: 'current-password', minimo: 1 },
    { name: 'new_password', texto: 'Contraseña nueva (mínimo 8 caracteres)', auto: 'new-password', minimo: 8 },
    { name: 'repetida', texto: 'Repite la contraseña nueva', auto: 'new-password', minimo: 8 },
  ]
  return (
    <form className={ui.tarjeta} onSubmit={enviar} aria-label="Cambiar contraseña">
      <div className={estilos.formulario}>
        <h2>Cambiar contraseña</h2>
        <Aviso aviso={distintas ? { tipo: 'error', texto: 'Las contraseñas nuevas no coinciden.' } : aviso} />
        {campos.map((c) => (
          <label key={c.name} className={ui.campo}>
            {c.texto}
            <input type="password" name={c.name} value={datos[c.name]} onChange={cambiar}
                   autoComplete={c.auto} minLength={c.minimo} maxLength={128} required />
          </label>
        ))}
        <button className={ui.boton} disabled={ocupado}>Cambiar contraseña</button>
      </div>
    </form>
  )
}
