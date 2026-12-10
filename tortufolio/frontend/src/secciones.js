// Las secciones del menú. De esta única lista salen el menú Y las rutas, así no pueden contradecirse.
import { ROL } from './constantes.js'

const TODOS = [ROL.INVESTIGADOR, ROL.DIT, ROL.TI]
const GESTORES = [ROL.DIT, ROL.TI]          // mismo grupo que GESTORES en el backend

// bloque = en qué entrega del frontend se construye la pantalla
export const SECCIONES = [
  { ruta: '/seguimiento', nombre: 'Seguimiento', roles: TODOS, bloque: 3 },
  { ruta: '/documentos', nombre: 'Documentos', roles: TODOS, bloque: 2 },
  { ruta: '/newsletter', nombre: 'Newsletter', roles: GESTORES, bloque: 4 },
  { ruta: '/sugerencias', nombre: 'Sugerencias', roles: TODOS, bloque: 4 },
  { ruta: '/auditoria', nombre: 'Auditoría', roles: GESTORES, bloque: 4 },
  { ruta: '/usuarios', nombre: 'Usuarios', roles: [ROL.TI], bloque: 4 },
]

export const INICIO = '/seguimiento'        // a dónde se llega después de iniciar sesión
