// Convierte un registro de auditoría en una frase. Las claves son las de backend/app/services/auditoria.py.
import { ESTADO_DOCUMENTACION } from '../../constantes.js'
import { fecha } from '../../formato.js'

const CAMPOS = { name: 'nombre', description: 'descripción', start_date: 'inicio', end_date: 'término' }
const ACCIONES = {
  'proyecto.crear': 'Creó el proyecto',
  'proyecto.archivar': 'Archivó el proyecto',
  'proyecto.desarchivar': 'Desarchivó el proyecto',
  'documento.subir': 'Subió un archivo',
  'documento.version': 'Subió una versión nueva',
  'documento.archivar': 'Archivó una versión de un archivo',
  'documento.desarchivar': 'Recuperó una versión de un archivo',
  'meta.crear': 'Agregó una meta',
  'meta.archivar': 'Quitó una meta',
  'meta.desarchivar': 'Recuperó una meta',
  'plantilla.subir': 'Subió una plantilla',
  'plantilla.archivar': 'Archivó una plantilla',
  'plantilla.desarchivar': 'Recuperó una plantilla',
}

// "cambios" viene como { campo: [antes, después] }.
const despues = (e, campo) => e.cambios?.[campo]?.[1]
const estado = (valor) => ESTADO_DOCUMENTACION[valor]?.texto ?? valor

export function describir(e) {
  if (e.accion === 'proyecto.estado_documentacion') {
    const [antes, ahora] = e.cambios.estado_documentacion
    return `Cambió la documentación de "${estado(antes)}" a "${estado(ahora)}"`
  }
  if (e.accion === 'proyecto.editar') {
    const partes = Object.entries(e.cambios ?? {}).map(([campo, [, valor]]) => {
      if (campo === 'status') return valor === 'cerrado' ? 'cerró el proyecto' : 'reabrió el proyecto'
      if (campo === 'description') return 'cambió la descripción'
      if (campo.endsWith('_date')) return `${CAMPOS[campo]}: ${valor ? fecha(valor) : 'sin fecha'}`
      return `${CAMPOS[campo] ?? campo}: ${valor}`
    })
    const frase = partes.join(', ')
    return frase.charAt(0).toUpperCase() + frase.slice(1)
  }
  if (e.accion === 'meta.editar') {
    if (e.cambios?.completada) return despues(e, 'completada') ? 'Completó una meta' : 'Marcó una meta como pendiente'
    return `Editó una meta: "${despues(e, 'descripcion')}"`
  }
  const base = ACCIONES[e.accion] ?? e.accion                  // una acción nueva se muestra tal cual
  // Si el registro trae el nombre o el texto, se agrega.
  const detalle = despues(e, 'nombre') ?? despues(e, 'filename') ?? despues(e, 'descripcion') ?? despues(e, 'name')
  return detalle ? `${base}: "${detalle}"` : base
}
