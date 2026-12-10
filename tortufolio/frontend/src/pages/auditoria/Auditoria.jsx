// Auditoría (RS-04), solo DIT y TI: quién cambió qué y cuándo. El filtro por persona es solo de TI.
import { useState } from 'react'

import { ROL } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { diaLocal, fechaHora } from '../../formato.js'
import { useCargar } from '../../hooks/useCargar.js'
import { usePaginado } from '../../hooks/usePaginado.js'
import estilos from '../../styles/listas.module.css'
import ui from '../../styles/ui.module.css'
import comunes from '../documentos/Documentos.module.css'
import { describir } from '../seguimiento/describir.js'       // las mismas frases que el historial

const TIPOS = { proyecto: 'Proyectos', documento: 'Documentos', meta: 'Metas', plantilla: 'Plantillas' }
const VACIO = { entidad: '', project_id: '', usuario: '', desde: '', hasta: '' }

// Suma días a una fecha "AAAA-MM-DD". El mediodía evita saltos por cambios de hora.
function sumarDias(dia, n) {
  const d = new Date(`${dia}T12:00:00`)
  d.setDate(d.getDate() + n)
  return diaLocal(d)
}

export default function Auditoria() {
  const { usuario } = useAuth()
  const esTI = usuario.rol === ROL.TI
  const [valores, setValores] = useState(VACIO)               // lo que se está escribiendo
  const [filtros, setFiltros] = useState(VACIO)               // lo que se aplicó con "Filtrar"
  const [problema, setProblema] = useState('')

  // Para mostrar nombres de proyecto y armar las listas de los filtros.
  const activos = useCargar('/proyectos')
  const archivados = useCargar('/proyectos/archivados')
  const personas = useCargar(esTI ? '/usuarios' : null, { limit: 200 })
  const proyectos = [...(activos.datos ?? []), ...(archivados.datos ?? [])]
  const nombres = Object.fromEntries(proyectos.map((p) => [p.id, p.name]))

  // El backend cuenta los días en UTC: se le pide un día de más por cada lado y aquí se recorta
  // según la hora de este computador (la misma que se ve en la tabla).
  const { desde, hasta, ...otros } = filtros
  const parametros = Object.fromEntries(Object.entries(otros).filter(([, v]) => v))
  if (desde) parametros.desde = sumarDias(desde, -1)
  if (hasta) parametros.hasta = sumarDias(hasta, 1)
  const eventos = usePaginado('/auditoria', parametros, 50, {
    clave: `${desde}/${hasta}`,
    aceptar: (e) => (!desde || diaLocal(e.created_at) >= desde) && (!hasta || diaLocal(e.created_at) <= hasta),
    terminar: (ultimo) => Boolean(desde) && diaLocal(ultimo.created_at) < desde,   // ya no quedan más
  })

  const cambiar = (e) => setValores({ ...valores, [e.target.name]: e.target.value })

  function filtrar(evento) {
    evento.preventDefault()
    if (valores.desde && valores.hasta && valores.desde > valores.hasta) {
      return setProblema('"Desde" no puede ser posterior a "Hasta".')
    }
    setProblema('')
    return setFiltros(valores)
  }

  function limpiar() {
    setProblema('')
    setValores(VACIO)
    setFiltros(VACIO)
  }

  return (
    <>
      <h1>Auditoría</h1>
      <p className={ui.sub}>Cambios en proyectos, documentos, metas y plantillas.</p>

      <form className={`${ui.tarjeta} ${comunes.filtros}`} onSubmit={filtrar} aria-label="Filtrar registros">
        <label className={ui.campo}>
          Tipo
          <select name="entidad" value={valores.entidad} onChange={cambiar}>
            <option value="">Todos</option>
            {Object.entries(TIPOS).map(([valor, texto]) => <option key={valor} value={valor}>{texto}</option>)}
          </select>
        </label>
        <label className={ui.campo}>
          Proyecto
          <select name="project_id" value={valores.project_id} onChange={cambiar}>
            <option value="">Todos</option>
            {proyectos.map((p) => <option key={p.id} value={p.id}>{p.name}{p.archivado_en && ' (archivado)'}</option>)}
          </select>
        </label>
        {esTI && (
          <label className={ui.campo}>
            Persona
            <select name="usuario" value={valores.usuario} onChange={cambiar}>
              <option value="">Todas</option>
              {personas.datos?.map((u) => <option key={u.id} value={u.id}>{u.full_name} · {u.email}</option>)}
            </select>
          </label>
        )}
        <label className={ui.campo}>
          Desde
          <input type="date" name="desde" value={valores.desde} onChange={cambiar} />
        </label>
        <label className={ui.campo}>
          Hasta
          <input type="date" name="hasta" value={valores.hasta} onChange={cambiar} />
        </label>
        <div className={comunes.botones}>
          <button className={ui.boton}>Filtrar</button>
          <button type="button" className={ui.secundario} onClick={limpiar}>Limpiar</button>
        </div>
      </form>
      {problema && <p className={ui.error} role="alert">{problema}</p>}
      {personas.datos?.length === 200 && <p className={ui.nota}>La lista de personas muestra solo las primeras 200.</p>}

      <section className={ui.tarjeta} aria-label="Registros">
        {eventos.error && <p className={ui.error} role="alert">{eventos.error}</p>}
        {eventos.filas?.length === 0 && !eventos.cargando && <p>No hay registros.</p>}
        {eventos.filas?.length > 0 && (
          <div className={comunes.conDesplazamiento}>
            <table>
              <thead>
                <tr><th>Fecha y hora</th><th>Persona</th><th>Proyecto</th><th>Qué hizo</th></tr>
              </thead>
              <tbody>
                {eventos.filas.map((e) => (
                  <tr key={e.id}>
                    <td>{fechaHora(e.created_at)}</td>
                    <td>{e.actor_nombre}</td>
                    <td>{e.project_id ? nombres[e.project_id] ?? '—' : '—'}</td>
                    <td className={estilos.texto}>{describir(e)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {eventos.cargando && <p role="status">Cargando registros…</p>}
        {eventos.hayMas && !eventos.cargando && (
          <button className={ui.secundario} onClick={eventos.verMas}>Ver más</button>
        )}
      </section>
    </>
  )
}
