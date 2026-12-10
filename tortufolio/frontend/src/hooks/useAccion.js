// "Hook" para los botones que cambian algo: evita el doble envío y guarda el mensaje a mostrar.
import { useState } from 'react'

import { mensajeDeError } from '../api/errores.js'

export function useAccion() {
  const [aviso, setAviso] = useState(null)          // { tipo: 'exito' | 'error', texto }
  const [ocupado, setOcupado] = useState(false)

  // Devuelve true si resultó, para saber si hay que refrescar la pantalla.
  async function ejecutar(accion, exito) {
    setAviso(null)
    setOcupado(true)
    try {
      await accion()
      if (exito) setAviso({ tipo: 'exito', texto: exito })
      return true
    } catch (error) {
      setAviso({ tipo: 'error', texto: mensajeDeError(error) })
      return false
    } finally {
      setOcupado(false)
    }
  }

  // avisar: para mostrar un mensaje que no viene de una petición (por ejemplo, un campo vacío).
  return { aviso, ocupado, ejecutar, avisar: setAviso }
}
