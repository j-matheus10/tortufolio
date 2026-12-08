// RS-03: filtrar por tipo de archivo, fecha de carga y responsable.
import { useState } from 'react'

import { EXTENSIONES } from '../../api/archivos.js'
import ui from '../../styles/ui.module.css'
import estilos from './Documentos.module.css'

const VACIO = { tipo: '', desde: '', hasta: '', subido_por: '' }

export default function Filtros({ documentos, aplicar }) {
  const [valores, setValores] = useState(VACIO)
  const [error, setError] = useState('')

  // Responsables = quienes subieron algo en este proyecto, sin repetir (Map guarda uno por id).
  const responsables = [...new Map(documentos.map((d) => [d.uploaded_by, d.uploader.full_name]))]

  const cambiar = (e) => setValores({ ...valores, [e.target.name]: e.target.value })

  function filtrar(evento) {
    evento.preventDefault()
    // Las fechas llegan como "2026-12-08", así que compararlas como texto respeta el orden.
    if (valores.desde && valores.hasta && valores.desde > valores.hasta) {
      setError('"Desde" no puede ser posterior a "Hasta".')
      return
    }
    setError('')
    // Solo se envían los filtros que tienen algo.
    aplicar(Object.fromEntries(Object.entries(valores).filter(([, v]) => v)))
  }

  function limpiar() {
    setValores(VACIO)
    setError('')
    aplicar({})
  }

  return (
    <form className={estilos.filtros} onSubmit={filtrar} aria-label="Filtrar archivos">
      <label className={ui.campo}>
        Tipo de archivo
        <select name="tipo" value={valores.tipo} onChange={cambiar}>
          <option value="">Todos</option>
          {EXTENSIONES.map((e) => <option key={e} value={e}>.{e}</option>)}
        </select>
      </label>
      <label className={ui.campo}>
        Desde
        <input type="date" name="desde" value={valores.desde} onChange={cambiar} />
      </label>
      <label className={ui.campo}>
        Hasta
        <input type="date" name="hasta" value={valores.hasta} onChange={cambiar} />
      </label>
      <label className={ui.campo}>
        Responsable
        <select name="subido_por" value={valores.subido_por} onChange={cambiar}>
          <option value="">Todos</option>
          {responsables.map(([id, nombre]) => <option key={id} value={id}>{nombre}</option>)}
        </select>
      </label>
      <div className={estilos.botones}>
        <button className={ui.boton}>Filtrar</button>
        <button type="button" className={ui.secundario} onClick={limpiar}>Limpiar</button>
      </div>
      {error && <p className={ui.error} role="alert">{error}</p>}
    </form>
  )
}
