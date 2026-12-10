// Tabla de archivos vigentes. Cada fila puede desplegar su historial de versiones.
import { Fragment, useRef, useState } from 'react'

import { ACEPTA } from '../../api/archivos.js'
import { fechaHora, tamano } from '../../formato.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import estilos from './Documentos.module.css'

export default function TablaDocumentos({ documentos, ...acciones }) {
  const [abierto, setAbierto] = useState(null)       // version_group_id desplegado (uno a la vez)

  return (
    <div className={estilos.conDesplazamiento}>
      <table>
        <thead>
          <tr><th>Archivo</th><th>Modificado por</th><th>Fecha y hora</th><th>Acciones</th></tr>
        </thead>
        <tbody>
          {documentos.map((d) => (
            // La clave es el grupo (no el id): sigue siendo "el mismo documento" al subir una versión.
            <Fragment key={d.version_group_id}>
              <Fila documento={d} abierto={abierto === d.version_group_id} {...acciones}
                    alternar={() => setAbierto(abierto === d.version_group_id ? null : d.version_group_id)} />
              {abierto === d.version_group_id && <Versiones documento={d} {...acciones} />}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Fila({ documento, abierto, alternar, ocupado, puedeSubir, gestor, bajar, archivar, nuevaVersion }) {
  const selector = useRef(null)                      // el <input type="file"> oculto de esta fila
  const nombre = documento.filename

  async function elegido(evento) {
    const campo = evento.target
    const archivo = campo.files[0]
    if (archivo) await nuevaVersion(archivo, documento)
    campo.value = ''                                 // permite volver a elegir el mismo archivo
  }

  return (
    <tr>
      <td>
        <strong>{nombre}</strong>
        <small className={estilos.detalleFila}>Versión {documento.version} · {tamano(documento.file_size)}</small>
      </td>
      <td>{documento.uploader.full_name}</td>
      <td>{fechaHora(documento.created_at)}</td>
      <td className={estilos.acciones}>
        {/* aria-label: "Descargar" a secas no dice de cuál archivo se trata */}
        <button className={estilos.accion} onClick={() => bajar(documento)} disabled={ocupado}
                aria-label={`Descargar ${nombre}`}>Descargar</button>
        <button className={estilos.accion} onClick={alternar} aria-expanded={abierto}
                aria-label={`Versiones de ${nombre}`}>{abierto ? '▾' : '▸'} Versiones</button>
        {puedeSubir && (
          <>
            <button className={estilos.accion} onClick={() => selector.current.click()} disabled={ocupado}
                    aria-label={`Subir nueva versión de ${nombre}`}>Nueva versión</button>
            <input ref={selector} type="file" accept={ACEPTA} onChange={elegido} hidden />
          </>
        )}
        {gestor && (
          <button className={estilos.accion} onClick={() => archivar(documento)} disabled={ocupado}
                  aria-label={`Archivar ${nombre}`}>Archivar</button>
        )}
      </td>
    </tr>
  )
}

// Filas que aparecen debajo del documento. Se piden al desplegar.
function Versiones({ documento, revision, ocupado, gestor, bajar, archivar }) {
  // "revision" va como parámetro para que se vuelva a pedir tras un cambio (el backend lo ignora).
  const { datos, error } = useCargar(`/documentos/${documento.id}/versiones`, { r: revision })

  return (
    <tr className={estilos.versiones}>
      <td colSpan={4}>
        {error && <p className={ui.error} role="alert">{error}</p>}
        {!error && !datos && <p role="status">Cargando versiones…</p>}
        {datos && (
          <ul aria-label={`Historial de ${documento.filename}`}>
            {datos.map((v) => (
              <li key={v.id}>
                <span>
                  <strong>Versión {v.version}</strong>
                  {v.id === documento.id && ' (vigente)'}
                  {v.archivado_en && ' (archivada)'}
                  {' · '}{v.filename} · {v.uploader.full_name} · {fechaHora(v.created_at)}
                </span>
                <span className={estilos.acciones}>
                  <button className={estilos.accion} onClick={() => bajar(v)} disabled={ocupado}
                          aria-label={`Descargar versión ${v.version}`}>Descargar</button>
                  {gestor && !v.archivado_en && v.id !== documento.id && (
                    <button className={estilos.accion} onClick={() => archivar(v)} disabled={ocupado}
                            aria-label={`Archivar versión ${v.version}`}>Archivar</button>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </td>
    </tr>
  )
}
