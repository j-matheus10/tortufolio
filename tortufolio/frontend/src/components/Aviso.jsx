// Mensaje de resultado. Las dos cajas existen siempre: así el lector de pantalla anuncia lo que aparece.
import ui from '../styles/ui.module.css'

export default function Aviso({ aviso }) {
  return (
    <>
      <div role="alert">{aviso?.tipo === 'error' && <p className={ui.error}>{aviso.texto}</p>}</div>
      <div role="status">{aviso?.tipo === 'exito' && <p className={ui.exito}>{aviso.texto}</p>}</div>
    </>
  )
}
