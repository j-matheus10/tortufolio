// Historial de eventos del proyecto (RS-11): plegado, y de a 20 con "Ver más".
import { useEffect, useState } from 'react'

import { api } from '../../api/client.js'
import { mensajeDeError } from '../../api/errores.js'
import { fechaHora } from '../../formato.js'
import ui from '../../styles/ui.module.css'
import { describir } from './describir.js'
import estilos from './Seguimiento.module.css'

const PAGINA = 20

export default function Historial({ projectId, revision }) {
  const [abierto, setAbierto] = useState(false)
  return (
    <section className={ui.tarjeta} aria-label="Historial">
      <button className={ui.secundario} aria-expanded={abierto} onClick={() => setAbierto(!abierto)}>
        {abierto ? '▾' : '▸'} Historial de cambios
      </button>
      {/* key: tras un cambio se crea de nuevo y vuelve a pedir desde el evento más reciente */}
      {abierto && <Eventos key={revision} projectId={projectId} />}
    </section>
  )
}

function Eventos({ projectId }) {
  const [eventos, setEventos] = useState([])
  const [hayMas, setHayMas] = useState(false)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState('')
  const [pedidos, setPedidos] = useState(PAGINA)               // cuántos se quieren ver

  useEffect(() => {
    let vigente = true
    setCargando(true)
    setError('')
    // Se piden de una vez todos los que se quieren ver, más uno: si ese uno llega, hay más.
    // limit admite hasta 200, así que sobre esa cifra se piden por tramos.
    async function pedir() {
      const lista = []
      while (lista.length < pedidos + 1) {
        const limit = Math.min(200, pedidos + 1 - lista.length)
        const { data } = await api.get(`/dashboard/timeline/${projectId}/historial`, { params: { skip: lista.length, limit } })
        lista.push(...data)
        if (data.length < limit) break                         // no quedan más en el servidor
      }
      return lista
    }
    pedir()
      .then((lista) => {
        if (!vigente) return
        setEventos(lista.slice(0, pedidos))
        setHayMas(lista.length > pedidos)
      })
      .catch((e) => { if (vigente) setError(mensajeDeError(e)) })
      .finally(() => { if (vigente) setCargando(false) })
    return () => { vigente = false }
  }, [projectId, pedidos])

  return (
    <>
      {error && <p className={ui.error} role="alert">{error}</p>}
      {!cargando && !error && eventos.length === 0 && <p className={ui.nota}>Sin eventos registrados.</p>}
      <ol className={`${estilos.sinVinetas} ${estilos.eventos}`}>
        {eventos.map((e) => (
          <li key={e.id}>
            <small>{fechaHora(e.created_at)} · {e.actor_nombre}</small>
            <div>{describir(e)}</div>
          </li>
        ))}
      </ol>
      {cargando && <p role="status">Cargando historial…</p>}
      {hayMas && !cargando && (
        <button className={ui.secundario} onClick={() => setPedidos((n) => n + PAGINA)}>Ver más</button>
      )}
      <p className={ui.nota}>Los cambios de miembros no quedan registrados en el historial.</p>
    </>
  )
}
