// Pantalla Seguimiento (RS-11): proyectos agrupados por fase a la izquierda y su detalle a la derecha.
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { ESTADO_DOCUMENTACION, ROL } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { fecha } from '../../formato.js'
import { useAccion } from '../../hooks/useAccion.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import comunes from '../documentos/Documentos.module.css'     // mismo maestro-detalle que Documentos
import DetalleSeguimiento from './DetalleSeguimiento.jsx'
import FormularioProyecto from './FormularioProyecto.jsx'
import estilos from './Seguimiento.module.css'

// Las claves son las que envía el backend; el orden es el de la pantalla.
const FASES = [
  { clave: 'actual', titulo: 'Actuales' },
  { clave: 'futuro', titulo: 'Futuros' },
  { clave: 'pasado', titulo: 'Pasados' },
]

// Escribir "?proyecto=" también navega a /seguimiento. Si la persona ya pulsó otra opción del menú,
// no hay que escribirlo, o la devolvería aquí. window.location cambia en el mismo instante del clic.
const sigueEnSeguimiento = () => window.location.pathname === '/seguimiento'

export default function Seguimiento() {
  const { usuario } = useAuth()
  const gestor = usuario.rol !== ROL.INVESTIGADOR
  const [direccion, setDireccion] = useSearchParams()          // ?proyecto=... sobrevive al recargar
  const [filtro, setFiltro] = useState('')                     // estado de documentación; '' = todos
  const [creando, setCreando] = useState(false)
  const linea = useCargar('/dashboard/timeline')

  const todos = linea.datos ? FASES.flatMap((f) => linea.datos[f.clave]) : []
  const elegido = direccion.get('proyecto')
  const actual = todos.find((p) => p.id === elegido)
  const elegir = (id, opciones) => {
    if (!sigueEnSeguimiento()) return                          // p. ej. respondió el servidor tras salir
    setCreando(false)
    setDireccion(id ? { proyecto: id } : {}, opciones)
  }

  // Sin proyecto en la dirección se elige el primero y se anota: así no "salta" a otro
  // cuando un cambio (por ejemplo cerrar) lo mueve de grupo.
  const primero = todos[0]?.id
  useEffect(() => {
    if (!elegido && primero && sigueEnSeguimiento()) setDireccion({ proyecto: primero }, { replace: true })
  }, [elegido, primero, setDireccion])

  async function crear(datos) {
    const { data } = await api.post('/proyectos', datos)       // si falla, el formulario muestra el error
    linea.recargar()
    setFiltro('')
    elegir(data.id)
  }

  return (
    <>
      <h1>Seguimiento</h1>
      <p className={ui.sub}>Proyectos actuales, futuros y pasados, con su avance.</p>

      {linea.error && (
        <div className={ui.tarjeta}>
          <p className={ui.error} role="alert">{linea.error}</p>
          <button className={ui.secundario} onClick={linea.recargar}>Reintentar</button>
        </div>
      )}
      {!linea.error && !linea.datos && <p role="status">Cargando proyectos…</p>}

      {linea.datos && (
        <div className={comunes.maestro}>
          <div>
            <nav className={`${ui.tarjeta} ${comunes.lista}`} aria-label="Proyectos">
              {gestor && (
                <button className={`${ui.boton} ${estilos.nuevo}`} onClick={() => setCreando(true)}>
                  Nuevo proyecto
                </button>
              )}
              <label className={ui.campo}>
                Estado de la documentación
                <select value={filtro} onChange={(e) => setFiltro(e.target.value)}>
                  <option value="">Todos</option>
                  {Object.entries(ESTADO_DOCUMENTACION).map(([valor, e]) => (
                    <option key={valor} value={valor}>{e.texto}</option>
                  ))}
                </select>
              </label>
              {FASES.map(({ clave, titulo }) => {
                const grupo = linea.datos[clave].filter((p) => !filtro || p.estado_documentacion === filtro)
                return (
                  <section key={clave} aria-label={titulo}>
                    <h2 className={estilos.fase}>{titulo} ({grupo.length})</h2>
                    {grupo.map((p) => (
                      <button key={p.id} className={comunes.proyecto} aria-current={!creando && p.id === elegido}
                              onClick={() => elegir(p.id)}>
                        {p.name}
                        <small className={estilos.resumen}>
                          {p.porcentaje_avance === null ? 'Sin metas' : `${p.porcentaje_avance} % de avance`}
                          {p.end_date && ` · hasta ${fecha(p.end_date)}`}
                        </small>
                        {p.atrasado && <small className={estilos.atrasado}>⚠ Atrasado</small>}
                      </button>
                    ))}
                  </section>
                )
              })}
            </nav>
            {gestor && (
              <ProyectosArchivados total={todos.length} alRecuperar={(id) => { linea.recargar(); elegir(id) }} />
            )}
          </div>

          <div className={comunes.detalle}>
            {creando && <FormularioProyecto guardar={crear} cancelar={() => setCreando(false)} />}
            {!creando && actual && (
              <DetalleSeguimiento key={actual.id} resumen={actual} alCambiar={linea.recargar}
                                  alArchivar={() => { linea.recargar(); elegir(null, { replace: true }) }} />
            )}
            {!creando && !actual && (
              <div className={ui.tarjeta}>
                {todos.length > 0 && 'Elige un proyecto de la lista.'}
                {todos.length === 0 && (gestor ? 'Todavía no hay proyectos.' : 'Todavía no tienes proyectos asignados.')}
              </div>
            )}
          </div>
        </div>
      )}
    </>
  )
}

// Solo DIT y TI. La línea de tiempo nunca incluye archivados: se piden aparte.
// "total" es cuántos hay en la línea de tiempo: si cambia (se archivó uno), esta lista se vuelve a pedir.
function ProyectosArchivados({ total, alRecuperar }) {
  const [ver, setVer] = useState(false)
  const archivados = useCargar(ver ? '/proyectos/archivados' : null, { r: total })
  const { aviso, ocupado, ejecutar } = useAccion()

  async function desarchivar(p) {
    if (await ejecutar(() => api.post(`/proyectos/${p.id}/desarchivar`))) alRecuperar(p.id)
  }

  return (
    <div className={ui.tarjeta}>
      <label>
        <input type="checkbox" checked={ver} onChange={(e) => setVer(e.target.checked)} /> Ver archivados
      </label>
      <Aviso aviso={aviso} />
      {ver && archivados.error && <p className={ui.error} role="alert">{archivados.error}</p>}
      {ver && archivados.datos?.length === 0 && <p className={ui.nota}>No hay proyectos archivados.</p>}
      {ver && archivados.datos?.map((p) => (
        <p key={p.id} className={estilos.archivado}>
          {p.name}{' '}
          <button className={comunes.accion} onClick={() => desarchivar(p)} disabled={ocupado}
                  aria-label={`Desarchivar ${p.name}`}>Desarchivar</button>
        </p>
      ))}
    </div>
  )
}
