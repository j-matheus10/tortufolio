// El detalle de un proyecto: estado, filtros, archivos, subida, descarga ZIP y archivados.
import { useState } from 'react'

import { ACEPTA, descargar, problemaDelArchivo, subir } from '../../api/archivos.js'
import { api } from '../../api/client.js'
import { mensajeDeError } from '../../api/errores.js'
import { ESTADO_DOCUMENTACION, ROL } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { diaLocal } from '../../formato.js'
import { useCargar } from '../../hooks/useCargar.js'
import ui from '../../styles/ui.module.css'
import Archivados from './Archivados.jsx'
import Filtros from './Filtros.jsx'
import TablaDocumentos from './TablaDocumentos.jsx'
import estilos from './Documentos.module.css'

// RS-03: aplica los filtros elegidos. Un filtro que no está en el objeto no descarta nada.
// Las fechas son texto AAAA-MM-DD, así que compararlas como texto respeta el orden.
function filtrar(documentos, { tipo, desde, hasta, subido_por: responsable }) {
  return documentos.filter((d) =>
    (!tipo || d.file_type === tipo) &&
    (!responsable || d.uploaded_by === responsable) &&
    (!desde || diaLocal(d.created_at) >= desde) &&
    (!hasta || diaLocal(d.created_at) <= hasta))
}

export default function DetalleProyecto({ proyecto }) {
  const { usuario } = useAuth()
  const gestor = usuario.rol !== ROL.INVESTIGADOR      // DIT o TI
  const cerrado = proyecto.status === 'cerrado'
  const base = `/proyectos/${proyecto.id}/documentos`

  const [filtros, setFiltros] = useState({})           // {} = sin filtrar
  const filtrando = Object.keys(filtros).length > 0
  // Se piden todos (son pocos: máximo 15) y el filtro se aplica aquí. Así "desde" y "hasta" usan el mismo
  // día que se ve en la tabla (hora de este computador); el filtro del backend cuenta los días en UTC.
  const todos = useCargar(base)
  const visibles = todos.datos && filtrar(todos.datos, filtros)

  // El investigador retirado ve y descarga, pero no sube. El backend solo le muestra los miembros
  // ACTIVOS, así que si él no aparece en la lista es porque fue retirado.
  const miembros = useCargar(gestor ? null : `/proyectos/${proyecto.id}/miembros`)
  const participa = gestor || Boolean(miembros.datos?.some((m) => m.user_id === usuario.id))
  const retirado = Boolean(miembros.datos) && !participa
  const puedeSubir = participa && !cerrado

  const [aviso, setAviso] = useState(null)             // { tipo: 'exito' | 'error', texto }
  const [ocupado, setOcupado] = useState(false)        // evita enviar dos veces
  const [revision, setRevision] = useState(0)          // cambia tras cada modificación
  const [verArchivados, setVerArchivados] = useState(false)

  function refrescar() {
    todos.recargar()
    setRevision((r) => r + 1)                          // versiones y archivados se vuelven a pedir
  }

  // Envoltorio común de todas las acciones: muestra el resultado o el error.
  async function ejecutar(accion, exito) {
    setAviso(null)
    setOcupado(true)
    try {
      await accion()
      if (exito) setAviso({ tipo: 'exito', texto: exito })
      return true
    } catch (e) {
      let texto = e.response ? mensajeDeError(e) : e.message
      // El backend dice "Archiva alguno", pero el investigador no puede archivar.
      if (!gestor && texto.includes('Archiva alguno')) {
        texto = 'El proyecto llegó al máximo de archivos. Pide a la DIT que archive alguno.'
      }
      setAviso({ tipo: 'error', texto })
      return false
    } finally {
      setOcupado(false)
    }
  }

  // Subir un documento nuevo (documento = undefined) o una versión nueva de uno existente.
  async function enviarArchivo(archivo, documento) {
    const problema = problemaDelArchivo(archivo)
    if (problema) {
      setAviso({ tipo: 'error', texto: problema })
      return false
    }
    const url = documento ? `/documentos/${documento.id}/versiones` : base
    const bien = await ejecutar(
      () => subir(url, archivo),
      documento ? `Nueva versión de "${documento.filename}" subida.` : `"${archivo.name}" subido.`,
    )
    if (bien) refrescar()
    return bien
  }

  async function archivar(documento) {
    const pregunta = [
      `¿Archivar la versión ${documento.version} de "${documento.filename}"?`,
      'Si es la versión vigente y hay una anterior sin archivar, la anterior pasará a ser la vigente.',
      cerrado ? 'El proyecto está cerrado: no podrás desarchivarla mientras siga así.' : '',
    ].filter(Boolean).join('\n\n')
    if (!window.confirm(pregunta)) return
    if (await ejecutar(() => api.post(`/documentos/${documento.id}/archivar`), 'Versión archivada.')) refrescar()
  }

  async function desarchivar(documento) {
    if (await ejecutar(() => api.post(`/documentos/${documento.id}/desarchivar`), 'Versión recuperada.')) refrescar()
  }

  const bajar = (documento) =>
    ejecutar(() => descargar(`/documentos/${documento.id}/descargar`, documento.filename))

  async function enviarFormulario(evento) {
    evento.preventDefault()
    const formulario = evento.currentTarget           // se guarda antes del "await"
    if (await enviarArchivo(formulario.archivo.files[0])) formulario.reset()
  }

  const estado = ESTADO_DOCUMENTACION[proyecto.estado_documentacion]
  const total = todos.datos?.length

  return (
    <div className={estilos.detalle}>
      <div className={ui.tarjeta}>
        <div className={estilos.encabezado}>
          <div>
            <h2>{proyecto.name}</h2>
            {/* RS-16: un estado por proyecto. Símbolo y texto: no depende solo del color. */}
            <p>
              Documentación:{' '}
              <strong className={estilos[estado.color]}>{estado.simbolo} {estado.texto}</strong>
              {cerrado && ' · Proyecto cerrado'}
            </p>
          </div>
          {gestor && (
            <button className={ui.secundario} disabled={ocupado || !total}
                    onClick={() => ejecutar(() => descargar(`${base}/descargar-todo`))}>
              ⬇ Descargar todo (.zip)
            </button>
          )}
        </div>

        <Filtros documentos={todos.datos || []} aplicar={setFiltros} />

        {/* Siempre presentes en la página: así el lector de pantalla anuncia el mensaje al aparecer */}
        <div role="alert">{aviso?.tipo === 'error' && <p className={ui.error}>{aviso.texto}</p>}</div>
        <div role="status">{aviso?.tipo === 'exito' && <p className={ui.exito}>{aviso.texto}</p>}</div>

        {todos.error && <p className={ui.error} role="alert">{todos.error}</p>}
        {!todos.error && !visibles && <p role="status">Cargando archivos…</p>}
        {visibles && (
          <>
            <p className={estilos.cuenta} role="status">
              {visibles.length} {visibles.length === 1 ? 'documento' : 'documentos'}
              {filtrando && ' con este filtro'}
            </p>
            {visibles.length > 0 && (
              <TablaDocumentos documentos={visibles} revision={revision} ocupado={ocupado}
                               puedeSubir={puedeSubir} gestor={gestor}
                               bajar={bajar} archivar={archivar} nuevaVersion={enviarArchivo} />
            )}
          </>
        )}
      </div>

      {puedeSubir && (
        <form className={ui.tarjeta} onSubmit={enviarFormulario}>
          <h2>Subir archivo</h2>
          <p className={ui.sub}>{ACEPTA.replaceAll(',', ' ')} · máximo 10 MB</p>
          <label className={ui.campo}>
            Seleccionar archivo
            <input type="file" name="archivo" accept={ACEPTA} required />
          </label>
          <button className={ui.boton} disabled={ocupado}>{ocupado ? 'Espera…' : 'Subir'}</button>
        </form>
      )}
      {cerrado && <p className={ui.nota}>Un proyecto cerrado no acepta archivos nuevos.</p>}
      {retirado && <p className={ui.nota}>Ya no participas en este proyecto: puedes ver y descargar.</p>}
      {miembros.error && <p className={ui.error} role="alert">{miembros.error}</p>}

      {gestor && (
        <div className={ui.tarjeta}>
          <label>
            <input type="checkbox" checked={verArchivados} onChange={(e) => setVerArchivados(e.target.checked)} />{' '}
            Ver archivados
          </label>
          {verArchivados && (
            <Archivados url={`${base}/archivados`} revision={revision} ocupado={ocupado}
                        puedeRecuperar={!cerrado} bajar={bajar} desarchivar={desarchivar} />
          )}
        </div>
      )}
    </div>
  )
}
