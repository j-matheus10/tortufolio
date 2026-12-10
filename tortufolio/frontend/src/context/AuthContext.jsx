// Estado de la sesión, disponible para cualquier componente con useAuth().
import { createContext, useCallback, useContext, useEffect, useState } from 'react'

import { api, borrarToken, cuandoVenzaLaSesion, guardarToken, leerToken } from '../api/client.js'
import { mensajeDeError } from '../api/errores.js'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [usuario, setUsuario] = useState(null)               // lo que responde /auth/me, o null
  const [cargando, setCargando] = useState(Boolean(leerToken()))  // true mientras se recupera la sesión
  const [errorCarga, setErrorCarga] = useState('')           // el servidor no respondió al recuperar
  const [vencida, setVencida] = useState(false)              // para avisar "tu sesión expiró"

  // Pregunta a la API quién es el dueño del token guardado.
  const recuperar = useCallback(async () => {
    if (!leerToken()) return
    setCargando(true)
    setErrorCarga('')
    try {
      const { data } = await api.get('/auth/me')
      setUsuario(data)
    } catch (error) {
      // Un 401 ya lo manejó el interceptor. Otro error (servidor caído) NO borra el token:
      // se puede reintentar sin volver a escribir la contraseña.
      if (error.response?.status !== 401) setErrorCarga(mensajeDeError(error))
    } finally {
      setCargando(false)
    }
  }, [])

  // Al abrir o recargar la página.
  useEffect(() => {
    cuandoVenzaLaSesion(() => {                              // lo llama el interceptor ante un 401
      setUsuario(null)
      setVencida(true)
    })
    recuperar()
  }, [recuperar])

  async function iniciarSesion(email, password) {
    // El login de FastAPI (OAuth2) espera datos de formulario, no JSON, y el correo va en "username".
    const { data } = await api.post('/auth/login', new URLSearchParams({ username: email, password }))
    guardarToken(data.access_token)
    try {
      const yo = await api.get('/auth/me')                   // el login solo devuelve el token
      setVencida(false)
      setUsuario(yo.data)
    } catch (error) {
      borrarToken()                                          // sin saber quién es, no hay sesión
      throw error
    }
  }

  function cerrarSesion() {
    borrarToken()
    setVencida(false)
    setErrorCarga('')
    setUsuario(null)
  }

  // actualizarUsuario: cuando la persona edita sus datos, se reemplazan sin volver a iniciar sesión.
  const valor = { usuario, cargando, errorCarga, vencida, iniciarSesion, cerrarSesion, recuperar,
    actualizarUsuario: setUsuario }
  return <AuthContext.Provider value={valor}>{children}</AuthContext.Provider>
}

// Atajo: const { usuario } = useAuth()
export const useAuth = () => useContext(AuthContext)
