// "Hook" propio: pide datos a la API y entrega { datos, error, recargar }.
import { useCallback, useEffect, useState } from 'react'

import { api } from '../api/client.js'
import { mensajeDeError } from '../api/errores.js'

export function useCargar(url, parametros) {
  const [datos, setDatos] = useState(null)        // null = todavía no llega
  const [error, setError] = useState('')
  const [vuelta, setVuelta] = useState(0)         // sumar 1 obliga a pedir de nuevo
  // Los parámetros son un objeto nuevo en cada dibujo; como texto se puede saber si de verdad cambiaron.
  const consulta = JSON.stringify(parametros || {})

  useEffect(() => {
    if (!url) {                                   // url null = no hay nada que pedir
      setDatos(null)                              // y no se guarda lo anterior (p. ej. un filtro viejo)
      setError('')
      return undefined
    }
    let vigente = true                            // una respuesta atrasada no debe pisar a una nueva
    setError('')
    api.get(url, { params: JSON.parse(consulta) })
      .then((r) => { if (vigente) setDatos(r.data) })
      .catch((e) => { if (vigente) { setDatos(null); setError(mensajeDeError(e)) } })
    return () => { vigente = false }              // React lo llama antes de repetir el efecto
  }, [url, consulta, vuelta])

  const recargar = useCallback(() => setVuelta((v) => v + 1), [])
  return { datos, error, recargar }
}
