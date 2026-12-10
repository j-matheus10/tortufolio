// Newsletter (RS-06, RS-08), solo DIT y TI. Los 5 pasos arriba y el historial de envíos abajo.
import { useState } from 'react'

import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { fechaHora } from '../../formato.js'
import { useAccion } from '../../hooks/useAccion.js'
import { useCargar } from '../../hooks/useCargar.js'
import estilos from '../../styles/listas.module.css'
import ui from '../../styles/ui.module.css'
import HistorialEnvios from './HistorialEnvios.jsx'

const VACIO = { asunto: '', cuerpo: '', incluir_dit: false }
const personas = (n) => `${n} ${n === 1 ? 'persona' : 'personas'}`

export default function Newsletter() {
  const envios = useCargar('/newsletters')
  const [origen, setOrigen] = useState('')                 // paso 1: '' = nuevo, o el id del envío copiado
  const [datos, setDatos] = useState(VACIO)
  const [escrito, setEscrito] = useState(false)            // ¿hay texto puesto a mano que se pueda perder?
  const [verLista, setVerLista] = useState(false)
  const [nuevoId, setNuevoId] = useState(null)             // el recién enviado se muestra desplegado
  const destinatarios = useCargar('/newsletters/destinatarios', { incluir_dit: datos.incluir_dit })
  const { aviso, ocupado, ejecutar, avisar } = useAccion()

  const cambiar = (campo, valor) => {
    setDatos({ ...datos, [campo]: valor })
    if (campo !== 'incluir_dit') setEscrito(true)
  }

  // Paso 1: "Nuevo" deja el formulario en blanco; un envío anterior copia sus textos.
  async function seleccionar(id) {
    if (escrito && !window.confirm('Se reemplazará lo que escribiste. ¿Continuar?')) return
    const bien = await ejecutar(async () => {
      if (!id) return setDatos(VACIO)
      const { data } = await api.get(`/newsletters/${id}`)
      return setDatos({ asunto: data.asunto, cuerpo: data.cuerpo, incluir_dit: data.incluir_dit })
    })
    if (bien) {
      setOrigen(id)
      setEscrito(false)
    }
  }

  // Paso 5.
  async function enviar(evento) {
    evento.preventDefault()
    if (!datos.asunto.trim() || !datos.cuerpo.trim()) {
      return avisar({ tipo: 'error', texto: 'Escribe el asunto y el cuerpo.' })
    }
    let enviado = null
    await ejecutar(async () => {
      // Se pregunta de nuevo justo antes de confirmar, para que el número sea el real.
      const { data: lista } = await api.get('/newsletters/destinatarios', { params: { incluir_dit: datos.incluir_dit } })
      // Si no hay nadie no se pregunta: el servidor responde "No hay destinatarios".
      const pregunta = `Se enviará "${datos.asunto.trim()}" a ${personas(lista.length)}. ¿Continuar?`
      if (lista.length > 0 && !window.confirm(pregunta)) return
      enviado = (await api.post('/newsletters', datos)).data
    })
    if (!enviado) return undefined
    avisar({ tipo: 'exito', texto: `Envío iniciado a ${personas(enviado.total)}.` })
    setDatos(VACIO)
    setOrigen('')
    setEscrito(false)
    setNuevoId(enviado.id)
    return envios.recargar()
  }

  const lista = destinatarios.datos
  return (
    <>
      <h1>Newsletter</h1>
      <p className={ui.sub}>Un mismo correo para todos los investigadores activos.</p>

      <form className={ui.tarjeta} onSubmit={enviar}>
        <div className={estilos.formulario}>
          <Aviso aviso={aviso} />
          <label className={ui.campo}>
            1. Seleccionar envío
            <select value={origen} onChange={(e) => seleccionar(e.target.value)} disabled={ocupado}>
              <option value="">Nuevo envío</option>
              {envios.datos?.map((n) => (
                <option key={n.id} value={n.id}>Copiar: {n.asunto} ({fechaHora(n.created_at)})</option>
              ))}
            </select>
          </label>
          <label className={ui.campo}>
            2. Escribir asunto
            <input type="text" value={datos.asunto} maxLength={150} required
                   onChange={(e) => cambiar('asunto', e.target.value)} />
          </label>
          <label className={ui.campo}>
            3. Escribir cuerpo
            <textarea rows={8} value={datos.cuerpo} maxLength={10000} required
                      onChange={(e) => cambiar('cuerpo', e.target.value)} />
          </label>
          <label className={estilos.casilla}>
            4. <input type="checkbox" checked={datos.incluir_dit}
                      onChange={(e) => cambiar('incluir_dit', e.target.checked)} /> Incluir a la DIT como destinataria
          </label>
          <div className={estilos.botones}>
            <button className={ui.boton} disabled={ocupado}>5. Enviar</button>
            {lista && <span>Lo recibirán {personas(lista.length)}.</span>}
            {lista?.length > 0 && (
              <button type="button" className={ui.secundario} aria-expanded={verLista}
                      onClick={() => setVerLista(!verLista)}>
                {verLista ? 'Ocultar lista' : 'Ver lista'}
              </button>
            )}
          </div>
          {destinatarios.error && <p className={ui.error} role="alert">{destinatarios.error}</p>}
          {verLista && (
            <ul className={estilos.lista} aria-label="Destinatarios">
              {lista?.map((d) => <li key={d.user_id}>{d.nombre} · {d.email}</li>)}
            </ul>
          )}
        </div>
      </form>

      <HistorialEnvios envios={envios} abrir={nuevoId} />
    </>
  )
}
