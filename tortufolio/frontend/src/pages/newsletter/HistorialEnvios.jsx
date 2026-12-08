// Historial de envíos: resultado general y por persona, con "Reintentar" para los que no salieron.
import { Fragment, useEffect, useState } from 'react'

import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { fechaHora } from '../../formato.js'
import { useAccion } from '../../hooks/useAccion.js'
import { useCargar } from '../../hooks/useCargar.js'
import estilos from '../../styles/listas.module.css'
import ui from '../../styles/ui.module.css'
import comunes from '../documentos/Documentos.module.css'     // mismas tablas que Documentos

const CADA_MS = 3000                                           // cada cuánto se consulta un envío en curso
const ESTADOS = {
  enviado: { texto: 'Enviado', simbolo: '✔', color: 'ok' },
  fallido: { texto: 'Falló', simbolo: '✖', color: 'mal' },
  pendiente: { texto: 'Pendiente', simbolo: '○', color: 'aviso' },
}

export default function HistorialEnvios({ envios, abrir }) {
  const [abierto, setAbierto] = useState(null)
  const { aviso, ocupado, ejecutar } = useAccion()
  const { datos, error, recargar } = envios

  useEffect(() => { if (abrir) setAbierto(abrir) }, [abrir])

  // Mientras haya un envío en curso, se vuelve a pedir la lista cada pocos segundos.
  const enCurso = datos?.some((n) => n.en_curso)
  useEffect(() => {
    if (!enCurso) return undefined
    const reloj = setTimeout(recargar, CADA_MS)
    return () => clearTimeout(reloj)                           // al salir de la pantalla se detiene
  }, [enCurso, datos, recargar])

  async function reintentar(n) {
    if (await ejecutar(() => api.post(`/newsletters/${n.id}/reintentar`), 'Reintentando el envío.')) recargar()
  }

  return (
    <section className={ui.tarjeta} aria-label="Envíos anteriores">
      <h2>Envíos anteriores</h2>
      <Aviso aviso={aviso} />
      {error && (
        <>
          <p className={ui.error} role="alert">{error}</p>
          <button className={ui.secundario} onClick={recargar}>Reintentar la carga</button>
        </>
      )}
      {datos?.length === 0 && <p className={ui.nota}>Todavía no se ha enviado ninguna newsletter.</p>}
      {datos?.length > 0 && (
        <div className={comunes.conDesplazamiento}>
          <table>
            <thead>
              <tr><th>Fecha</th><th>Asunto</th><th>Resultado</th><th>Acciones</th></tr>
            </thead>
            <tbody>
              {datos.map((n) => (
                <Fragment key={n.id}>
                  <tr>
                    <td>{fechaHora(n.created_at)}</td>
                    <td>{n.asunto}</td>
                    <td>
                      {n.en_curso && <strong className={comunes.aviso}>Enviando… </strong>}
                      {n.enviados} de {n.total} enviados
                      {n.fallidos > 0 && <span className={comunes.mal}> · {n.fallidos} con error</span>}
                      {n.pendientes > 0 && ` · ${n.pendientes} pendientes`}
                    </td>
                    <td className={comunes.acciones}>
                      <button className={comunes.accion} aria-expanded={abierto === n.id}
                              aria-label={`Ver detalle de ${n.asunto}`}
                              onClick={() => setAbierto(abierto === n.id ? null : n.id)}>
                        {abierto === n.id ? 'Ocultar' : 'Ver detalle'}
                      </button>
                      {!n.en_curso && n.enviados < n.total && (
                        <button className={comunes.accion} disabled={ocupado} onClick={() => reintentar(n)}
                                aria-label={`Reintentar ${n.asunto}`}>Reintentar</button>
                      )}
                    </td>
                  </tr>
                  {abierto === n.id && (
                    <tr>
                      <td colSpan={4}><Detalle envio={n} /></td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function Detalle({ envio }) {
  // "avance" cambia cuando cambian los totales: así el detalle se refresca junto con la lista.
  const detalle = useCargar(`/newsletters/${envio.id}`, { avance: `${envio.enviados}-${envio.fallidos}-${envio.en_curso}` })
  if (detalle.error) return <p className={ui.error} role="alert">{detalle.error}</p>
  if (!detalle.datos) return <p role="status">Cargando…</p>
  return (
    <>
      <p className={estilos.texto}>{detalle.datos.cuerpo}</p>
      <ul className={estilos.lista}>
        {detalle.datos.destinatarios.map((d) => {
          const estado = ESTADOS[d.estado]
          return (
            <li key={d.user_id}>
              <strong className={comunes[estado.color]}>{estado.simbolo} {estado.texto}</strong>
              {' · '}{d.nombre} · {d.email}
              {d.error && <span className={comunes.detalleFila}>{d.error}</span>}
            </li>
          )
        })}
      </ul>
    </>
  )
}
