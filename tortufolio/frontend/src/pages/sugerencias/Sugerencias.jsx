// Sugerencias y errores (RS-15). Todos envían; solo TI lee lo recibido y lo marca como revisado.
import { useState } from 'react'

import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { ROL } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { fechaHora } from '../../formato.js'
import { useAccion } from '../../hooks/useAccion.js'
import { useCargar } from '../../hooks/useCargar.js'
import estilos from '../../styles/listas.module.css'
import ui from '../../styles/ui.module.css'
import comunes from '../documentos/Documentos.module.css'

const MINIMO = 10                                     // los mismos límites que el backend
const MAXIMO = 2000

export default function Sugerencias() {
  const { usuario } = useAuth()
  const [mensaje, setMensaje] = useState('')
  const [enviados, setEnviados] = useState(0)         // sirve para refrescar la lista de TI
  const [corto, setCorto] = useState(false)
  const { aviso, ocupado, ejecutar } = useAccion()

  async function enviar(evento) {
    evento.preventDefault()
    // Los espacios de los extremos no cuentan: el backend los quita antes de medir.
    if (mensaje.trim().length < MINIMO) return setCorto(true)
    setCorto(false)
    if (await ejecutar(() => api.post('/feedback', { mensaje }), 'Gracias, recibimos tu mensaje.')) {
      setMensaje('')
      setEnviados((n) => n + 1)
    }
    return undefined
  }

  return (
    <>
      <h1>Sugerencias y errores</h1>
      <p className={ui.sub}>Ayúdanos a mejorar la plataforma.</p>

      <form className={ui.tarjeta} onSubmit={enviar}>
        <div className={estilos.formulario}>
          <Aviso aviso={corto ? { tipo: 'error', texto: `Escribe al menos ${MINIMO} caracteres.` } : aviso} />
          <label className={ui.campo}>
            Mensaje
            <textarea rows={5} value={mensaje} maxLength={MAXIMO} required
                      placeholder="Cuéntanos qué pasó o qué mejorarías"
                      onChange={(e) => setMensaje(e.target.value)} />
          </label>
          <div className={estilos.botones}>
            <button className={ui.boton} disabled={ocupado}>Enviar comentario</button>
            <span>{mensaje.length} / {MAXIMO}</span>
          </div>
        </div>
      </form>

      {usuario.rol === ROL.TI && <Recibidos enviados={enviados} />}
    </>
  )
}

const FILTROS = {
  pendientes: { texto: 'Pendientes', parametros: { revisado: false } },
  revisados: { texto: 'Revisados', parametros: { revisado: true } },
  todos: { texto: 'Todos', parametros: {} },
}

function Recibidos({ enviados }) {
  const [filtro, setFiltro] = useState('pendientes')
  const lista = useCargar('/feedback', { ...FILTROS[filtro].parametros, r: enviados })
  const { aviso, ocupado, ejecutar } = useAccion()

  async function revisar(f) {
    if (!window.confirm(`¿Marcar como revisado el mensaje de ${f.autor_nombre}? No se puede deshacer.`)) return
    await ejecutar(() => api.post(`/feedback/${f.id}/revisar`), 'Marcado como revisado.')
    lista.recargar()                                  // también si falló: otra persona de TI pudo marcarlo
  }

  return (
    <section className={ui.tarjeta} aria-label="Mensajes recibidos">
      <h2>Mensajes recibidos</h2>
      <label className={ui.campo}>
        Mostrar
        <select value={filtro} onChange={(e) => setFiltro(e.target.value)}>
          {Object.entries(FILTROS).map(([valor, f]) => <option key={valor} value={valor}>{f.texto}</option>)}
        </select>
      </label>
      <Aviso aviso={aviso} />
      {lista.error && <p className={ui.error} role="alert">{lista.error}</p>}
      {lista.datos?.length === 0 && <p className={ui.nota}>No hay mensajes.</p>}
      {lista.datos?.map((f) => (
        <article key={f.id} className={estilos.item}>
          <strong>{f.autor_nombre}</strong> · {f.autor_email} · {fechaHora(f.created_at)}
          <p className={estilos.texto}>{f.mensaje}</p>
          {f.revisado_en ? (
            <span className={comunes.ok}>✔ Revisado el {fechaHora(f.revisado_en)}</span>
          ) : (
            <button className={comunes.accion} disabled={ocupado} onClick={() => revisar(f)}
                    aria-label={`Marcar como revisado el mensaje de ${f.autor_nombre}`}>
              Marcar como revisado
            </button>
          )}
        </article>
      ))}
    </section>
  )
}
