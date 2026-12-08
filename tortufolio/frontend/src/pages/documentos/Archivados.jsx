// Versiones archivadas del proyecto (solo DIT y TI), con opción de recuperarlas.
import { fechaHora } from '../../formato.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import estilos from './Documentos.module.css'

export default function Archivados({ url, revision, ocupado, puedeRecuperar, bajar, desarchivar }) {
  const { datos, error } = useCargar(url, { r: revision })

  if (error) return <p className={ui.error} role="alert">{error}</p>
  if (!datos) return <p role="status">Cargando archivados…</p>
  if (datos.length === 0) return <p className={ui.nota}>No hay archivos archivados.</p>

  return (
    <div className={estilos.conDesplazamiento}>
      {!puedeRecuperar && <p className={ui.nota}>El proyecto está cerrado: no se pueden desarchivar.</p>}
      <table aria-label="Archivos archivados">
        <thead>
          <tr><th>Archivo</th><th>Archivado el</th><th>Acciones</th></tr>
        </thead>
        <tbody>
          {datos.map((d) => (
            <tr key={d.id}>
              <td>{d.filename} <small>(versión {d.version})</small></td>
              <td>{fechaHora(d.archivado_en)}</td>
              <td className={estilos.acciones}>
                <button className={estilos.accion} onClick={() => bajar(d)} disabled={ocupado}
                        aria-label={`Descargar ${d.filename} versión ${d.version}`}>Descargar</button>
                {puedeRecuperar && (
                  <button className={estilos.accion} onClick={() => desarchivar(d)} disabled={ocupado}
                          aria-label={`Desarchivar ${d.filename} versión ${d.version}`}>Desarchivar</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
