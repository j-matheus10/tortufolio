// RS-14: checklist de metas con porcentaje. DIT y TI la manejan; el investigador la lee.
import { useState } from 'react'

import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { useAccion } from '../../hooks/useAccion.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import comunes from '../documentos/Documentos.module.css'
import estilos from './Seguimiento.module.css'

export default function Metas({ projectId, gestor, cerrado, alCambiar }) {
  const base = `/proyectos/${projectId}/metas`
  const checklist = useCargar(base)
  const [verQuitadas, setVerQuitadas] = useState(false)
  const quitadas = useCargar(verQuitadas ? `${base}/archivadas` : null)
  const [editando, setEditando] = useState(null)               // { id, texto } de la meta en edición
  const { aviso, ocupado, ejecutar } = useAccion()
  const puedeCambiar = gestor && !cerrado

  // Hace el cambio y, si resulta, vuelve a pedir las listas (el porcentaje lo calcula el backend).
  async function cambiar(accion) {
    const bien = await ejecutar(accion)
    if (bien) {
      checklist.recargar()
      quitadas.recargar()
      alCambiar()
    }
    return bien
  }

  async function agregar(evento) {
    evento.preventDefault()
    const formulario = evento.currentTarget
    const descripcion = formulario.elements.descripcion.value
    if (await cambiar(() => api.post(base, { descripcion }))) formulario.reset()
  }

  async function guardarTexto(evento) {
    evento.preventDefault()
    if (await cambiar(() => api.patch(`/metas/${editando.id}`, { descripcion: editando.texto }))) setEditando(null)
  }

  const datos = checklist.datos
  return (
    <section className={ui.tarjeta} aria-label="Metas del proyecto">
      <h2>Metas del proyecto</h2>
      {checklist.error && <p className={ui.error} role="alert">{checklist.error}</p>}
      <Aviso aviso={aviso} />
      {datos && datos.total === 0 && <p className={ui.nota}>Este proyecto todavía no tiene metas.</p>}
      {datos && datos.total > 0 && (
        <>
          <strong>{datos.porcentaje_avance} % completado ({datos.completadas} de {datos.total})</strong>
          <div className={estilos.barra} role="progressbar" aria-label="Avance" aria-valuemin={0}
               aria-valuemax={100} aria-valuenow={datos.porcentaje_avance}>
            <div style={{ width: `${datos.porcentaje_avance}%` }} />
          </div>
        </>
      )}
      <ul className={estilos.sinVinetas}>
        {datos?.metas.map((m) => (
          <li key={m.id} className={estilos.fila}>
            {editando?.id === m.id ? (
              <form className={estilos.enLinea} onSubmit={guardarTexto}>
                <input type="text" value={editando.texto} maxLength={300} required autoFocus aria-label="Texto de la meta"
                       onChange={(e) => setEditando({ id: m.id, texto: e.target.value })} />
                <button className={comunes.accion} disabled={ocupado}>Guardar</button>
                <button type="button" className={comunes.accion} onClick={() => setEditando(null)}>Cancelar</button>
              </form>
            ) : (
              <>
                {gestor ? (
                  <label>
                    <input type="checkbox" checked={m.completada} disabled={!puedeCambiar || ocupado}
                           onChange={(e) => cambiar(() => api.patch(`/metas/${m.id}`, { completada: e.target.checked }))} />
                    {' '}{m.descripcion}
                  </label>
                ) : (
                  // Quien no puede marcar ve un símbolo con texto, no una casilla apagada.
                  <span>
                    <span aria-hidden="true">{m.completada ? '✔' : '○'} </span>
                    {m.descripcion} <small>({m.completada ? 'completada' : 'pendiente'})</small>
                  </span>
                )}
                {puedeCambiar && (
                  <span className={estilos.botones}>
                    <button className={comunes.accion} disabled={ocupado} aria-label={`Editar ${m.descripcion}`}
                            onClick={() => setEditando({ id: m.id, texto: m.descripcion })}>Editar</button>
                    <button className={comunes.accion} disabled={ocupado} aria-label={`Quitar ${m.descripcion}`}
                            onClick={() => cambiar(() => api.post(`/metas/${m.id}/archivar`))}>Quitar</button>
                  </span>
                )}
              </>
            )}
          </li>
        ))}
      </ul>

      {puedeCambiar && (
        <form className={estilos.enLinea} onSubmit={agregar}>
          <input type="text" name="descripcion" maxLength={300} required placeholder="Nueva tarea" aria-label="Nueva tarea" />
          <button className={ui.secundario} disabled={ocupado}>Agregar</button>
        </form>
      )}
      {gestor && cerrado && <p className={ui.nota}>El proyecto está cerrado: sus metas no se pueden cambiar.</p>}

      {gestor && (
        <div className={ui.nota}>
          <label>
            <input type="checkbox" checked={verQuitadas} onChange={(e) => setVerQuitadas(e.target.checked)} />
            {' '}Ver metas quitadas
          </label>
          {verQuitadas && quitadas.error && <p className={ui.error} role="alert">{quitadas.error}</p>}
          {verQuitadas && quitadas.datos?.length === 0 && <p>No hay metas quitadas.</p>}
          {verQuitadas && quitadas.datos?.map((m) => (
            <p key={m.id} className={estilos.fila}>
              {m.descripcion}
              {puedeCambiar && (
                <button className={comunes.accion} disabled={ocupado} aria-label={`Recuperar ${m.descripcion}`}
                        onClick={() => cambiar(() => api.post(`/metas/${m.id}/desarchivar`))}>Recuperar</button>
              )}
            </p>
          ))}
        </div>
      )}
    </section>
  )
}
