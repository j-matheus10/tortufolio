// Gestión de usuarios, solo TI: listar, crear, editar, desactivar, reactivar, desbloquear y dar clave temporal.
import { useEffect, useRef, useState } from 'react'

import { api } from '../../api/client.js'
import Aviso from '../../components/Aviso.jsx'
import { FACULTADES, ROLES, textoFacultad } from '../../constantes.js'
import { useAuth } from '../../context/AuthContext.jsx'
import { useAccion } from '../../hooks/useAccion.js'
import { usePaginado } from '../../hooks/usePaginado.js'
import ui from '../../styles/ui.module.css'
import comunesBloque4 from '../../styles/listas.module.css'
import comunes from '../documentos/Documentos.module.css'
import FormularioUsuario from './FormularioUsuario.jsx'

export default function Usuarios() {
  const { usuario: yo, actualizarUsuario } = useAuth()
  const [filtros, setFiltros] = useState({ rol: '', facultad: '', is_active: '' })
  const [formulario, setFormulario] = useState(null)         // null = cerrado; 'nuevo' o el usuario a editar
  const parametros = Object.fromEntries(Object.entries(filtros).filter(([, v]) => v))
  const lista = usePaginado('/usuarios', parametros, 50)
  const { aviso, ocupado, ejecutar, avisar } = useAccion()
  const [temporal, setTemporal] = useState(null)             // { id, nombre, clave } mientras se muestra
  const [copiada, setCopiada] = useState(false)
  const cajaTemporal = useRef(null)

  // El botón está en la tabla, quizás muy abajo: al aparecer la caja se lleva la pantalla (y el foco) a ella.
  useEffect(() => { if (temporal) cajaTemporal.current?.focus() }, [temporal])

  const cambiar = (e) => setFiltros({ ...filtros, [e.target.name]: e.target.value })

  // Se llama desde el formulario. Si falla, el error se muestra allí y lo escrito se conserva.
  async function guardar(datos) {
    if (formulario === 'nuevo') {
      await api.post('/usuarios', datos)
    } else {
      const { data } = await api.patch(`/usuarios/${formulario.id}`, datos)
      if (data.id === yo.id) actualizarUsuario(data)         // para que cambie el nombre de arriba
    }
    avisar({ tipo: 'exito', texto: formulario === 'nuevo' ? 'Usuario creado.' : 'Cambios guardados.' })
    setFormulario(null)
    lista.recargar()
  }

  async function accion(u, nombre, exito) {
    await ejecutar(() => api.post(`/usuarios/${u.id}/${nombre}`), exito)
    lista.recargar()
  }

  function desactivar(u) {
    if (window.confirm(`¿Desactivar a ${u.full_name}? No podrá entrar hasta que la reactives.`)) {
      accion(u, 'desactivar', `${u.full_name}: cuenta desactivada.`)
    }
  }

  async function darClaveTemporal(u) {
    if (!window.confirm(`¿Generar una contraseña temporal para ${u.full_name}? La actual dejará de funcionar.`)) return
    setTemporal(null)
    setCopiada(false)
    await ejecutar(async () => {
      const { data } = await api.post(`/usuarios/${u.id}/clave-temporal`)
      setTemporal({ id: u.id, nombre: u.full_name, clave: data.password })   // solo vive en la memoria de la pantalla
    })
  }

  async function copiar() {
    try {
      await navigator.clipboard.writeText(temporal.clave)
      setCopiada(true)
    } catch {
      avisar({ tipo: 'error', texto: 'No se pudo copiar. Selecciona la contraseña y cópiala a mano.' })
    }
  }

  return (
    <>
      <h1>Usuarios</h1>
      <p className={ui.sub}>Cuentas del sistema.</p>

      {temporal && (
        <section className={ui.tarjeta} ref={cajaTemporal} tabIndex={-1} aria-label="Contraseña temporal">
          <h2>Contraseña temporal de {temporal.nombre}</h2>
          <p className={comunesBloque4.clave}><code>{temporal.clave}</code></p>
          <p>Entrégasela ahora: <strong>no se puede volver a ver</strong>. Puede cambiarla en Mi cuenta.</p>
          <div className={comunesBloque4.botones}>
            <button className={ui.boton} onClick={copiar}>Copiar</button>
            <button className={ui.secundario} onClick={() => setTemporal(null)}>Ocultar</button>
            <span role="status">{copiada && 'Copiada.'}</span>
          </div>
        </section>
      )}

      {formulario && (
        <FormularioUsuario key={formulario.id ?? 'nuevo'} usuario={formulario === 'nuevo' ? null : formulario}
                           propio={formulario.id === yo.id} guardar={guardar} cancelar={() => setFormulario(null)} />
      )}

      <section className={ui.tarjeta} aria-label="Lista de usuarios">
        <div className={comunes.filtros}>
          <label className={ui.campo}>
            Rol
            <select name="rol" value={filtros.rol} onChange={cambiar}>
              <option value="">Todos</option>
              {ROLES.map((r) => <option key={r.valor} value={r.valor}>{r.texto}</option>)}
            </select>
          </label>
          <label className={ui.campo}>
            Facultad
            <select name="facultad" value={filtros.facultad} onChange={cambiar}>
              <option value="">Todas</option>
              {FACULTADES.map((f) => <option key={f.valor} value={f.valor}>{f.texto}</option>)}
            </select>
          </label>
          <label className={ui.campo}>
            Estado
            <select name="is_active" value={filtros.is_active} onChange={cambiar}>
              <option value="">Todos</option>
              <option value="true">Activos</option>
              <option value="false">Desactivados</option>
            </select>
          </label>
          <button className={ui.boton} onClick={() => setFormulario('nuevo')}>Nuevo usuario</button>
        </div>

        <Aviso aviso={aviso} />
        {lista.error && <p className={ui.error} role="alert">{lista.error}</p>}
        {lista.filas?.length === 0 && !lista.cargando && <p>No hay usuarios con ese filtro.</p>}
        {lista.filas?.length > 0 && (
          <div className={comunes.conDesplazamiento}>
            <table>
              <thead>
                {/* Rol y facultad comparten columna para que las acciones quepan con la lupa */}
                <tr><th>Nombre</th><th>Rol y facultad</th><th>Estado</th><th>Acciones</th></tr>
              </thead>
              <tbody>
                {lista.filas.map((u) => (
                  <tr key={u.id}>
                    <td>{u.full_name}<span className={comunes.detalleFila}>{u.email}</span></td>
                    <td>
                      {ROLES.find((r) => r.valor === u.rol)?.texto ?? u.rol}
                      <span className={comunes.detalleFila}>{textoFacultad(u.facultad)}</span>
                    </td>
                    <td className={u.is_active ? comunes.ok : comunes.mal}>{u.is_active ? '✔ Activo' : '○ Desactivado'}</td>
                    <td className={comunes.acciones}>
                      <button className={comunes.accion} onClick={() => setFormulario(u)}
                              aria-label={`Editar a ${u.full_name}`}>Editar</button>
                      {u.id !== yo.id && (u.is_active ? (
                        <button className={comunes.accion} disabled={ocupado} onClick={() => desactivar(u)}
                                aria-label={`Desactivar a ${u.full_name}`}>Desactivar</button>
                      ) : (
                        <button className={comunes.accion} disabled={ocupado} aria-label={`Reactivar a ${u.full_name}`}
                                onClick={() => accion(u, 'reactivar', `${u.full_name}: cuenta reactivada.`)}>Reactivar</button>
                      ))}
                      <button className={comunes.accion} disabled={ocupado} aria-label={`Desbloquear a ${u.full_name}`}
                              onClick={() => accion(u, 'desbloquear', `${u.full_name}: intentos fallidos en cero.`)}>
                        Desbloquear
                      </button>
                      {u.id !== yo.id && u.is_active && (
                        <button className={comunes.accion} disabled={ocupado} onClick={() => darClaveTemporal(u)}
                                aria-label={`Dar contraseña temporal a ${u.full_name}`}>Clave temporal</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {lista.cargando && <p role="status">Cargando usuarios…</p>}
        {lista.hayMas && !lista.cargando && <button className={ui.secundario} onClick={lista.verMas}>Ver más</button>}
      </section>
    </>
  )
}
