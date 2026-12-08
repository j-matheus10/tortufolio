// Todo lo relacionado con subir y bajar archivos.
import { api } from './client.js'
import { mensajeDeError } from './errores.js'

// Mismas reglas que backend/app/services/storage.py (RS-09). El backend igual las revisa:
// aquí solo evitan enviar un archivo que de todos modos sería rechazado.
export const EXTENSIONES = ['pdf', 'docx', 'xlsx', 'pptx', 'jpg']
export const ACEPTA = EXTENSIONES.map((e) => `.${e}`).join(',')     // para <input type="file" accept>
const MAX_BYTES = 10 * 1024 * 1024

// Los archivos tardan más que una consulta normal (que corta a los 15 s).
const ESPERA_SUBIDA = 2 * 60 * 1000
const ESPERA_DESCARGA = 5 * 60 * 1000     // el ZIP de un proyecto puede pesar unos 150 MB

// Devuelve el problema del archivo elegido, o '' si se puede enviar.
export function problemaDelArchivo(archivo) {
  if (!archivo) return 'Selecciona un archivo.'
  const ext = archivo.name.split('.').pop().toLowerCase()
  if (!EXTENSIONES.includes(ext)) return `Tipo de archivo no permitido. Formatos aceptados: ${ACEPTA}`
  if (archivo.size > MAX_BYTES) return 'El archivo supera el máximo de 10 MB'
  if (archivo.size === 0) return 'El archivo está vacío'
  return ''
}

// Envía un formulario con archivo (multipart). "campos" son los demás datos, si los hay.
export function subir(url, archivo, campos = {}) {
  const formulario = new FormData()
  formulario.append('archivo', archivo)                          // el backend espera el campo "archivo"
  for (const [clave, valor] of Object.entries(campos)) formulario.append(clave, valor)
  return api.post(url, formulario, { timeout: ESPERA_SUBIDA })
}

// El servidor manda el nombre en la cabecera Content-Disposition (con o sin tildes).
function nombreEnCabecera(cabecera = '') {
  const conTildes = cabecera.match(/filename\*=utf-8''([^;]+)/i)
  if (conTildes) return decodeURIComponent(conTildes[1])
  return cabecera.match(/filename="([^"]+)"/i)?.[1]
}

// Un enlace normal <a href> NO sirve: no enviaría el token. Por eso se pide el archivo con axios,
// se guarda en memoria (blob) y se "hace clic" en un enlace temporal que apunta a esa copia.
export async function descargar(url, nombre) {
  let respuesta
  try {
    respuesta = await api.get(url, { responseType: 'blob', timeout: ESPERA_DESCARGA })
  } catch (error) {
    // Como se pidió un blob, el mensaje de error del backend también llega como blob: se convierte.
    if (error.response?.data instanceof Blob) {
      try {
        error.response.data = JSON.parse(await error.response.data.text())
      } catch { /* no era JSON: queda el mensaje genérico */ }
    }
    throw new Error(mensajeDeError(error))
  }
  const direccion = URL.createObjectURL(respuesta.data)
  const enlace = document.createElement('a')
  enlace.href = direccion
  enlace.download = nombre || nombreEnCabecera(respuesta.headers['content-disposition']) || 'descarga'
  document.body.appendChild(enlace)
  enlace.click()
  enlace.remove()
  setTimeout(() => URL.revokeObjectURL(direccion), 1000)          // libera la memoria
}
