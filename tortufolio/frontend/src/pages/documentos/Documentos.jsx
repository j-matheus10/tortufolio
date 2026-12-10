// Pantalla Documentos (RS-10): pestaña "Archivos" (maestro-detalle) y pestaña "Plantillas" (RS-17).
import { useSearchParams } from 'react-router-dom'

import { useAuth } from '../../context/AuthContext.jsx'
import { ROL } from '../../constantes.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import DetalleProyecto from './DetalleProyecto.jsx'
import Plantillas from './Plantillas.jsx'
import estilos from './Documentos.module.css'

export default function Documentos() {
  // La pestaña y el proyecto elegido van en la dirección (?proyecto=...): así sobreviven al recargar.
  const [direccion, setDireccion] = useSearchParams()
  const enPlantillas = direccion.get('vista') === 'plantillas'

  return (
    <>
      <h1>Documentos</h1>
      <p className={ui.sub}>
        {enPlantillas
          ? 'Formatos en blanco de la DIT. Sirven para cualquier proyecto.'
          : 'A la izquierda se elige el proyecto; a la derecha se ve su detalle.'}
      </p>
      <div className={estilos.pestanas} role="group" aria-label="Vista">
        {/* aria-pressed le dice al lector de pantalla cuál está elegida */}
        <button className={estilos.pestana} aria-pressed={!enPlantillas} onClick={() => setDireccion({})}>
          Archivos
        </button>
        <button className={estilos.pestana} aria-pressed={enPlantillas}
                onClick={() => setDireccion({ vista: 'plantillas' })}>
          Plantillas
        </button>
      </div>
      {enPlantillas
        ? <Plantillas />
        : <Archivos elegido={direccion.get('proyecto')} elegir={(id) => setDireccion({ proyecto: id })} />}
    </>
  )
}

// Maestro (lista de proyectos) + detalle (el proyecto elegido).
function Archivos({ elegido, elegir }) {
  const { usuario } = useAuth()
  // El backend ya filtra: el investigador recibe solo sus proyectos.
  const { datos: proyectos, error, recargar } = useCargar('/proyectos')

  if (error) {
    return (
      <div className={ui.tarjeta}>
        <p className={ui.error} role="alert">{error}</p>
        <button className={ui.secundario} onClick={recargar}>Reintentar</button>
      </div>
    )
  }
  if (!proyectos) return <p role="status">Cargando proyectos…</p>
  if (proyectos.length === 0) {
    return (
      <div className={ui.tarjeta}>
        {usuario.rol === ROL.INVESTIGADOR ? 'Todavía no tienes proyectos asignados.' : 'Todavía no hay proyectos.'}
      </div>
    )
  }
  // Si la dirección no trae un proyecto válido, se muestra el primero.
  const actual = proyectos.find((p) => p.id === elegido) || proyectos[0]

  return (
    <div className={estilos.maestro}>
      <nav className={`${ui.tarjeta} ${estilos.lista}`} aria-label="Proyectos">
        <h2>Proyectos</h2>
        {proyectos.map((p) => (
          <button key={p.id} className={estilos.proyecto} aria-current={p.id === actual.id}
                  onClick={() => elegir(p.id)}>
            {p.name}
            {p.status === 'cerrado' && <small> · Cerrado</small>}
          </button>
        ))}
      </nav>
      {/* key: al cambiar de proyecto React crea un detalle nuevo, sin filtros ni mensajes del anterior */}
      <DetalleProyecto key={actual.id} proyecto={actual} />
    </div>
  )
}
