// RS-17: plantillas en blanco. Todos descargan; DIT y TI además suben, archivan y recuperan.
import { useState } from 'react'

import { ACEPTA, descargar, problemaDelArchivo, subir } from '../../api/archivos.js'
import { api } from '../../api/client.js'
import { mensajeDeError } from '../../api/errores.js'
import { ROL } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { tamano } from '../../formato.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import estilos from './Documentos.module.css'

export default function Plantillas() {
  const { usuario } = useAuth()
  const gestor = usuario.rol !== ROL.INVESTIGADOR
  const [verArchivadas, setVerArchivadas] = useState(false)
  const disponibles = useCargar('/plantillas')
  const archivadas = useCargar(verArchivadas ? '/plantillas/archivadas' : null)
  const [aviso, setAviso] = useState(null)
  const [ocupado, setOcupado] = useState(false)

  async function ejecutar(accion, exito) {
    setAviso(null)
    setOcupado(true)
    try {
      await accion()
      if (exito) {                                    // solo las acciones que cambian algo
        setAviso({ tipo: 'exito', texto: exito })
        disponibles.recargar()
        archivadas.recargar()
      }
      return true
    } catch (e) {
      setAviso({ tipo: 'error', texto: e.response ? mensajeDeError(e) : e.message })
      return false
    } finally {
      setOcupado(false)
    }
  }

  async function enviar(evento) {
    evento.preventDefault()
    const formulario = evento.currentTarget
    const { nombre, descripcion, archivo } = formulario.elements
    const problema = problemaDelArchivo(archivo.files[0])
    if (problema) {
      setAviso({ tipo: 'error', texto: problema })
      return
    }
    const bien = await ejecutar(
      () => subir('/plantillas', archivo.files[0], { nombre: nombre.value, descripcion: descripcion.value }),
      'Plantilla subida.',
    )
    if (bien) formulario.reset()
  }

  const bajar = (p) => ejecutar(() => descargar(`/plantillas/${p.id}/descargar`, p.filename))

  function archivar(p) {
    if (!window.confirm(`¿Archivar la plantilla "${p.nombre}"? Los investigadores dejarán de verla.`)) return
    ejecutar(() => api.post(`/plantillas/${p.id}/archivar`), 'Plantilla archivada.')
  }

  const desarchivar = (p) => ejecutar(() => api.post(`/plantillas/${p.id}/desarchivar`), 'Plantilla recuperada.')

  // La misma tabla sirve para disponibles y archivadas; solo cambia el segundo botón.
  function tabla(carga, vacio, etiqueta, accion, titulo) {
    if (carga.error) return <p className={ui.error} role="alert">{carga.error}</p>
    if (!carga.datos) return <p role="status">Cargando plantillas…</p>
    if (carga.datos.length === 0) return <p className={ui.nota}>{vacio}</p>
    return (
      <table aria-label={titulo}>
        <thead>
          <tr><th>Plantilla</th><th>Archivo</th><th>Acciones</th></tr>
        </thead>
        <tbody>
          {carga.datos.map((p) => (
            <tr key={p.id}>
              <td>
                <strong>{p.nombre}</strong>
                {p.descripcion && <small className={estilos.detalleFila}>{p.descripcion}</small>}
              </td>
              <td>{p.filename} <small>({tamano(p.file_size)})</small></td>
              <td className={estilos.acciones}>
                <button className={estilos.accion} onClick={() => bajar(p)} disabled={ocupado}
                        aria-label={`Descargar ${p.nombre}`}>Descargar</button>
                {gestor && (
                  <button className={estilos.accion} onClick={() => accion(p)} disabled={ocupado}
                          aria-label={`${etiqueta} ${p.nombre}`}>{etiqueta}</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    )
  }

  return (
    <>
      <div className={ui.tarjeta}>
        <h2>Plantillas de la DIT</h2>
        <div role="alert">{aviso?.tipo === 'error' && <p className={ui.error}>{aviso.texto}</p>}</div>
        <div role="status">{aviso?.tipo === 'exito' && <p className={ui.exito}>{aviso.texto}</p>}</div>
        {tabla(disponibles, 'Todavía no hay plantillas.', 'Archivar', archivar, 'Plantillas disponibles')}
      </div>

      {gestor && (
        <>
          <form className={ui.tarjeta} onSubmit={enviar}>
            <h2>Subir plantilla</h2>
            <p className={ui.sub}>{ACEPTA.replaceAll(',', ' ')} · máximo 10 MB</p>
            <label className={ui.campo}>
              Nombre
              <input type="text" name="nombre" maxLength={150} required />
            </label>
            <label className={ui.campo}>
              Descripción (opcional)
              <input type="text" name="descripcion" maxLength={500} />
            </label>
            <label className={ui.campo}>
              Seleccionar archivo
              <input type="file" name="archivo" accept={ACEPTA} required />
            </label>
            <button className={ui.boton} disabled={ocupado}>{ocupado ? 'Espera…' : 'Subir plantilla'}</button>
          </form>

          <div className={ui.tarjeta}>
            <label>
              <input type="checkbox" checked={verArchivadas} onChange={(e) => setVerArchivadas(e.target.checked)} />{' '}
              Ver archivados
            </label>
            {verArchivadas &&
              tabla(archivadas, 'No hay plantillas archivadas.', 'Desarchivar', desarchivar, 'Plantillas archivadas')}
          </div>
        </>
      )}
    </>
  )
}
