// Formulario para crear un proyecto o editar sus datos (solo DIT y TI).
import { useState } from 'react'

import { ROL } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import Aviso from '../../components/Aviso.jsx'
import { useAccion } from '../../hooks/useAccion.js'
import ui from '../../styles/ui.module.css'
import estilos from './Seguimiento.module.css'

export default function FormularioProyecto({ proyecto, guardar, cancelar }) {
  const { usuario } = useAuth()
  const [valores, setValores] = useState({
    name: proyecto?.name ?? '',
    description: proyecto?.description ?? '',
    start_date: proyecto?.start_date ?? '',
    end_date: proyecto?.end_date ?? '',
  })
  const [problema, setProblema] = useState(null)
  const { aviso, ocupado, ejecutar } = useAccion()

  const cambiar = (e) => setValores({ ...valores, [e.target.name]: e.target.value })

  function enviar(evento) {
    evento.preventDefault()
    const { name, description, start_date: inicio, end_date: termino } = valores
    if (!name.trim()) return setProblema({ tipo: 'error', texto: 'Escribe el nombre del proyecto.' })
    if (inicio && termino && termino < inicio) {
      return setProblema({ tipo: 'error', texto: 'El término no puede ser anterior al inicio.' })
    }
    setProblema(null)
    // Un campo vacío se envía como null: así también se puede BORRAR una fecha o la descripción.
    return ejecutar(() => guardar({
      name: name.trim(),
      description: description.trim() || null,
      start_date: inicio || null,
      end_date: termino || null,
    }))
  }

  return (
    <form className={ui.tarjeta} onSubmit={enviar} noValidate>
      <h2>{proyecto ? 'Editar proyecto' : 'Nuevo proyecto'}</h2>
      <Aviso aviso={problema || aviso} />
      <label className={ui.campo}>
        Nombre
        <input type="text" name="name" value={valores.name} onChange={cambiar} maxLength={200} required autoFocus />
      </label>
      <label className={ui.campo}>
        Descripción (opcional)
        <textarea name="description" value={valores.description} onChange={cambiar} rows={4} />
      </label>
      <label className={ui.campo}>
        Fecha de inicio (opcional)
        <input type="date" name="start_date" value={valores.start_date} onChange={cambiar} />
      </label>
      <label className={ui.campo}>
        Fecha de término (opcional)
        <input type="date" name="end_date" value={valores.end_date} onChange={cambiar} />
      </label>
      {!proyecto && usuario.rol === ROL.DIT && (
        <p className={ui.sub}>Después de crearlo, pide a TI que asigne a los investigadores.</p>
      )}
      <div className={estilos.botones}>
        <button className={ui.boton} disabled={ocupado}>{proyecto ? 'Guardar cambios' : 'Crear proyecto'}</button>
        <button type="button" className={ui.secundario} onClick={cancelar}>Cancelar</button>
      </div>
    </form>
  )
}
