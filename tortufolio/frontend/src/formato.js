// Cómo se muestran fechas y tamaños.
const FECHA_HORA = new Intl.DateTimeFormat('es-CL', {
  day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
})

// La API envía la fecha en UTC; el navegador la muestra en la hora de este computador (RS-04).
export const fechaHora = (iso) => FECHA_HORA.format(new Date(iso))

// Las fechas sin hora ("2026-12-08") se dan vuelta como texto: con new Date() podrían correrse un día.
export const fecha = (dia) => dia.split('-').reverse().join('-')

// El día (AAAA-MM-DD) de un instante según la hora de este computador. Sirve para filtrar por fecha.
export function diaLocal(iso) {
  const d = new Date(iso)
  const dos = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`
}

export function tamano(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`
}
