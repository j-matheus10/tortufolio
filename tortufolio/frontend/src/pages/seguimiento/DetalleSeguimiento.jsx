// Detalle de un proyecto: datos, estado de la documentación (RS-16), metas, miembros e historial.
import { useState } from 'react'
import { Link } from 'react-router-dom'

import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { ESTADO_DOCUMENTACION, ROL } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { fecha } from '../../formato.js'
import { useAccion } from '../../hooks/useAccion.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import comunes from '../documentos/Documentos.module.css'
import FormularioProyecto from './FormularioProyecto.jsx'
import Historial from './Historial.jsx'
import Metas from './Metas.jsx'
import Miembros from './Miembros.jsx'
import estilos from './Seguimiento.module.css'

// "resumen" viene de la línea de tiempo (trae "atrasado"); el resto se pide aquí (trae la descripción).
export default function DetalleSeguimiento({ resumen, alCambiar, alArchivar }) {
  const { usuario } = useAuth()
  const gestor = usuario.rol !== ROL.INVESTIGADOR
  const [revision, setRevision] = useState(0)                 // sube con cada cambio
  const proyecto = useCargar(`/proyectos/${resumen.id}`, { r: revision })
  const [editando, setEditando] = useState(false)
  const { aviso, ocupado, ejecutar } = useAccion()

  // Tras cualquier cambio: se vuelven a pedir el proyecto, el historial y la línea de tiempo.
  function refrescar() {
    setRevision((r) => r + 1)
    alCambiar()
  }

  if (proyecto.error) return <p className={ui.error} role="alert">{proyecto.error}</p>
  const p = proyecto.datos
  if (!p) return <p role="status">Cargando proyecto…</p>
  const cerrado = p.status === 'cerrado'
  const estado = ESTADO_DOCUMENTACION[p.estado_documentacion]

  async function guardarEdicion(datos) {
    await api.patch(`/proyectos/${p.id}`, datos)              // si falla, el formulario muestra el error
    setEditando(false)
    refrescar()
  }

  async function cambiarStatus() {
    const nuevo = cerrado ? 'activo' : 'cerrado'
    if (!cerrado && !window.confirm(`¿Cerrar "${p.name}"? Dejará de aceptar archivos y cambios en las metas.`)) return
    const exito = cerrado ? 'Proyecto reabierto.' : 'Proyecto cerrado.'
    if (await ejecutar(() => api.patch(`/proyectos/${p.id}`, { status: nuevo }), exito)) refrescar()
  }

  async function archivar() {
    if (!window.confirm(`¿Archivar "${p.name}"? Saldrá de las listas y los investigadores dejarán de verlo.`)) return
    if (await ejecutar(() => api.post(`/proyectos/${p.id}/archivar`))) alArchivar()
  }

  async function guardarEstado(evento) {
    evento.preventDefault()
    const nuevo = evento.currentTarget.elements.estado.value
    const accion = () => api.put(`/proyectos/${p.id}/estado-documentacion`, { estado: nuevo })
    if (await ejecutar(accion, 'Estado actualizado.')) refrescar()
  }

  if (editando) return <FormularioProyecto proyecto={p} guardar={guardarEdicion} cancelar={() => setEditando(false)} />

  return (
    <>
      <div className={ui.tarjeta}>
        <h2>{p.name}</h2>
        <p>
          {cerrado ? 'Cerrado' : 'Activo'}
          {' · '}Inicio: {p.start_date ? fecha(p.start_date) : 'sin fecha'}
          {' · '}Término: {p.end_date ? fecha(p.end_date) : 'sin fecha'}
          {resumen.atrasado && <>{' · '}<strong className={estilos.atrasado}>⚠ Atrasado</strong></>}
        </p>
        {p.description && <p className={estilos.descripcion}>{p.description}</p>}
        <p>
          Documentación: <strong className={comunes[estado.color]}>{estado.simbolo} {estado.texto}</strong>
          {' · '}<Link to={`/documentos?proyecto=${p.id}`}>Ver documentos</Link>
        </p>
        <Aviso aviso={aviso} />

        {gestor && (
          <>
            {/* RS-16: elegir y guardar. La "key" actualiza la lista cuando cambia el estado guardado. */}
            <form className={estilos.enLinea} onSubmit={guardarEstado}>
              <label className={ui.campo}>
                Nuevo estado de la documentación
                <select name="estado" key={p.estado_documentacion} defaultValue={p.estado_documentacion}>
                  {Object.entries(ESTADO_DOCUMENTACION).map(([valor, e]) => (
                    <option key={valor} value={valor}>{e.texto}</option>
                  ))}
                </select>
              </label>
              <button className={ui.boton} disabled={ocupado}>Guardar estado</button>
            </form>
            <div className={estilos.botones}>
              <button className={ui.secundario} onClick={() => setEditando(true)} disabled={ocupado}>Editar datos</button>
              <button className={ui.secundario} onClick={cambiarStatus} disabled={ocupado}>
                {cerrado ? 'Reabrir proyecto' : 'Cerrar proyecto'}
              </button>
              <button className={ui.secundario} onClick={archivar} disabled={ocupado}>Archivar proyecto</button>
            </div>
          </>
        )}
      </div>

      <Metas projectId={p.id} gestor={gestor} cerrado={cerrado} alCambiar={refrescar} />
      <Miembros projectId={p.id} rol={usuario.rol} alCambiar={refrescar} />
      <Historial projectId={p.id} revision={revision} />
    </>
  )
}
