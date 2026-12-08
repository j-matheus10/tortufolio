// El ÚNICO lugar que habla con la API. Las pantallas importan "api" desde aquí.
import axios from 'axios'

const CLAVE = 'tortufolio_token'            // nombre con el que se guarda en el navegador

// sessionStorage sobrevive a recargar la página y se borra al cerrar la pestaña.
export const leerToken = () => sessionStorage.getItem(CLAVE)
export const guardarToken = (token) => sessionStorage.setItem(CLAVE, token)
export const borrarToken = () => sessionStorage.removeItem(CLAVE)

export const api = axios.create({
  baseURL: '/api',                          // el proxy de Vite lo reenvía al backend
  timeout: 15000,                           // 15 s: no dejar la pantalla esperando para siempre
})

// Interceptor de IDA: antes de cada petición agrega el token, si hay uno.
api.interceptors.request.use((config) => {
  const token = leerToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// Quien quiera enterarse de que la sesión venció se registra aquí (lo hace AuthContext).
let alVencer = () => {}
export const cuandoVenzaLaSesion = (funcion) => { alVencer = funcion }

// Interceptor de VUELTA: revisa cada respuesta con error.
api.interceptors.response.use(
  (respuesta) => respuesta,                 // las respuestas correctas pasan sin cambios
  (error) => {
    const token = leerToken()
    // Solo si el 401 es de una petición hecha con el token ACTUAL. Así un login fallido
    // (que no lleva token) o una respuesta atrasada de otra sesión no cierran nada.
    if (error.response?.status === 401 && token && error.config.headers.Authorization === `Bearer ${token}`) {
      borrarToken()
      alVencer()
    }
    return Promise.reject(error)            // la pantalla igual recibe el error
  },
)
