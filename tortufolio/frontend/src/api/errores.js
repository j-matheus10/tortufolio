// Convierte un error de la API en una frase en español para mostrar.
const CAMPOS = {
  email: 'Correo', password: 'Contraseña', full_name: 'Nombre completo', facultad: 'Facultad',
  nombre: 'Nombre', descripcion: 'Descripción',
  asunto: 'Asunto', cuerpo: 'Cuerpo', mensaje: 'Mensaje',
  current_password: 'Contraseña actual', new_password: 'Contraseña nueva',
}

// Un error 422 trae una lista; cada elemento dice qué campo falló y por qué.
function traducirValidacion({ loc, msg, type, ctx }) {
  const campo = CAMPOS[loc[loc.length - 1]] || loc[loc.length - 1]
  if (type === 'string_too_short') return `${campo}: debe tener al menos ${ctx.min_length} caracteres`
  if (type === 'string_too_long') return `${campo}: admite como máximo ${ctx.max_length} caracteres`
  // Mensajes propios del backend (como el del correo institucional): ya vienen en español
  if (msg.startsWith('Value error, ')) return msg.slice('Value error, '.length)
  return `${campo}: valor no válido`        // el resto de Pydantic viene en inglés
}

export function mensajeDeError(error) {
  const respuesta = error.response
  if (!respuesta) return 'No se pudo conectar con el servidor. Revisa tu conexión.'
  if (respuesta.status >= 500) return 'El servidor no está disponible. Intenta de nuevo en unos minutos.'
  const detalle = respuesta.data?.detail
  if (typeof detalle === 'string') return detalle              // 401, 403, 409, 423: frase del backend
  if (Array.isArray(detalle)) return detalle.map(traducirValidacion).join('. ')
  return 'Ocurrió un error inesperado.'
}
