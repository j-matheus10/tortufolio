// Valores que deben coincidir EXACTAMENTE con backend/app/core/enums.py.
// Si cambia un enum en el backend, hay que cambiarlo también aquí.

// La API envía el "valor" del enum RolUsuario, no el nombre (alto/medio/bajo).
export const ROL = {
  INVESTIGADOR: 'investigador',   // RolUsuario.alto
  DIT: 'miembro DIT',             // RolUsuario.medio
  TI: 'TI',                       // RolUsuario.bajo
}

// Para las listas de selección de rol.
export const ROLES = [
  { valor: ROL.INVESTIGADOR, texto: 'Investigador' },
  { valor: ROL.DIT, texto: 'Miembro DIT' },
  { valor: ROL.TI, texto: 'TI' },
]

// RS-16: valores de EstadoDocumentacion. El símbolo y el texto acompañan al color.
export const ESTADO_DOCUMENTACION = {
  sin_iniciar: { texto: 'Sin iniciar', simbolo: '○', color: 'mal' },
  en_progreso: { texto: 'En progreso', simbolo: '◐', color: 'aviso' },
  en_revision: { texto: 'En revisión', simbolo: '●', color: 'aviso' },
  aprobada: { texto: 'Aprobada', simbolo: '✔', color: 'ok' },
}

// "valor" es lo que se envía a la API; "texto" es lo que lee la persona (con sus tildes).
export const FACULTADES = [
  { valor: 'Ciencias Sociales', texto: 'Ciencias Sociales' },
  { valor: 'Derecho', texto: 'Derecho' },
  { valor: 'Economia y Negocios', texto: 'Economía y Negocios' },
  { valor: 'Educación', texto: 'Educación' },
  { valor: 'Filosofía y Humanidades', texto: 'Filosofía y Humanidades' },
  { valor: 'Ingenieria', texto: 'Ingeniería' },
]

// El nombre con tildes de una facultad, a partir del valor que envía la API.
export const textoFacultad = (valor) => FACULTADES.find((f) => f.valor === valor)?.texto ?? valor
