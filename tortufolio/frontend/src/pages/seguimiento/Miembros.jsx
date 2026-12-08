// Investigadores del proyecto. DIT y TI retiran y reactivan; solo TI agrega (es quien puede listar usuarios).
import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { ROL } from '../../constantes.js'
import { useAccion } from '../../hooks/useAccion.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import comunes from '../documentos/Documentos.module.css'
import estilos from './Seguimiento.module.css'

const MAXIMO = 200                                             // tope que permite GET /usuarios

export default function Miembros({ projectId, rol, alCambiar }) {
  const gestor = rol !== ROL.INVESTIGADOR
  const base = `/proyectos/${projectId}/miembros`
  const miembros = useCargar(base)                             // al investigador solo le llegan los activos
  const usuarios = useCargar(rol === ROL.TI ? '/usuarios' : null, { is_active: true, limit: MAXIMO })
  const { aviso, ocupado, ejecutar } = useAccion()

  async function cambiar(accion, exito) {
    const bien = await ejecutar(accion, exito)
    if (bien) {
      miembros.recargar()
      alCambiar()
    }
    return bien
  }

  async function agregar(evento) {
    evento.preventDefault()
    const formulario = evento.currentTarget
    const userId = formulario.elements.usuario.value
    if (await cambiar(() => api.post(base, { user_id: userId }), 'Miembro agregado.')) formulario.reset()
  }

  function retirar(m) {
    const pregunta = `¿Retirar a ${m.user.full_name}? Seguirá viendo el proyecto, pero no podrá subir archivos.`
    if (window.confirm(pregunta)) cambiar(() => api.post(`${base}/${m.user_id}/retirar`), 'Miembro retirado.')
  }

  // Quien ya está en la lista (activo o retirado) no se ofrece de nuevo: para el retirado está "Reactivar".
  const yaEstan = new Set(miembros.datos?.map((m) => m.user_id))
  const disponibles = usuarios.datos?.filter((u) => !yaEstan.has(u.id)) ?? []

  return (
    <section className={ui.tarjeta} aria-label="Miembros">
      <h2>Miembros</h2>
      {miembros.error && <p className={ui.error} role="alert">{miembros.error}</p>}
      <Aviso aviso={aviso} />
      {miembros.datos?.length === 0 && <p className={ui.nota}>No hay investigadores asignados.</p>}
      <ul className={estilos.sinVinetas}>
        {miembros.datos?.map((m) => (
          <li key={m.user_id} className={estilos.fila}>
            <span>
              {m.user.full_name} <small>· {m.user.facultad}{m.retirado_en && ' · Retirado'}</small>
            </span>
            {gestor && (
              <button className={comunes.accion} disabled={ocupado}
                      aria-label={`${m.retirado_en ? 'Reactivar' : 'Retirar'} a ${m.user.full_name}`}
                      onClick={() => (m.retirado_en
                        ? cambiar(() => api.post(`${base}/${m.user_id}/reactivar`), 'Miembro reactivado.')
                        : retirar(m))}>
                {m.retirado_en ? 'Reactivar' : 'Retirar'}
              </button>
            )}
          </li>
        ))}
      </ul>

      {rol === ROL.TI && (
        <form className={estilos.enLinea} onSubmit={agregar}>
          <label className={ui.campo}>
            Agregar miembro
            <select name="usuario" required defaultValue="">
              <option value="" disabled>Elige un usuario…</option>
              {disponibles.map((u) => (
                <option key={u.id} value={u.id}>{u.full_name} · {u.email} · {u.rol}</option>
              ))}
            </select>
          </label>
          <button className={ui.secundario} disabled={ocupado}>Agregar</button>
        </form>
      )}
      {usuarios.error && <p className={ui.error} role="alert">{usuarios.error}</p>}
      {usuarios.datos?.length === MAXIMO && <p className={ui.nota}>Se muestran solo los primeros {MAXIMO} usuarios.</p>}
      {rol === ROL.DIT && <p className={ui.nota}>Para agregar investigadores, pídelo a TI.</p>}
    </section>
  )
}
