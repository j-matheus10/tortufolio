// Pantalla provisoria para las secciones que aún no se construyen.
import ui from '../styles/ui.module.css'

export default function EnConstruccion({ seccion }) {
  return (
    <>
      <h1>{seccion.nombre}</h1>
      <p className={ui.sub}>En construcción.</p>
      <div className={ui.tarjeta}>Esta pantalla llega en el bloque {seccion.bloque} del frontend.</div>
    </>
  )
}
