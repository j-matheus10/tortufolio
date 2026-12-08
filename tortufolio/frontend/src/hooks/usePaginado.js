// Listas largas "de a tandas": entrega las primeras filas y permite pedir más (botón "Ver más").
import { useEffect, useState } from 'react'

import { api } from '../api/client.js'
import { mensajeDeError } from '../api/errores.js'

const TOPE = 200                                  // máximo que admite el backend en "limit"

// parametros: lo que se envía a la API. aceptar/terminar: filtro extra que se aplica aquí (opcional).
// "clave" debe cambiar cuando cambie cualquiera de ellos: así se vuelve a empezar desde la primera tanda.
export function usePaginado(url, parametros, tanda, { aceptar = () => true, terminar = () => false, clave = '' } = {}) {
  const consulta = JSON.stringify(parametros) + clave
  const [pedido, setPedido] = useState({ consulta, cuantos: tanda })
  const cuantos = pedido.consulta === consulta ? pedido.cuantos : tanda
  const [estado, setEstado] = useState({ filas: null, hayMas: false, cargando: true, error: '' })
  const [vuelta, setVuelta] = useState(0)

  useEffect(() => {
    let vigente = true                            // una respuesta atrasada no debe pisar a una nueva
    setEstado((e) => ({ ...e, cargando: true, error: '' }))

    // Junta una fila más de las que se muestran: si llega, es que hay más.
    async function pedir() {
      const lista = []
      let saltar = 0
      while (lista.length <= cuantos) {
        const { data } = await api.get(url, { params: { ...parametros, skip: saltar, limit: TOPE } })
        lista.push(...data.filter(aceptar))
        saltar += data.length
        if (data.length < TOPE || terminar(data[data.length - 1])) break
      }
      return lista
    }

    pedir()
      .then((lista) => {
        if (vigente) setEstado({ filas: lista.slice(0, cuantos), hayMas: lista.length > cuantos, cargando: false, error: '' })
      })
      .catch((e) => {
        if (vigente) setEstado({ filas: null, hayMas: false, cargando: false, error: mensajeDeError(e) })
      })
    return () => { vigente = false }
  }, [url, consulta, cuantos, vuelta])

  return {
    ...estado,
    verMas: () => setPedido({ consulta, cuantos: cuantos + tanda }),
    recargar: () => setVuelta((v) => v + 1),
  }
}
