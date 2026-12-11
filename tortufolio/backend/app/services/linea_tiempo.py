"""Reglas de la línea de tiempo (RS-11): en qué fase está un proyecto, si va atrasado y cómo se ordena.
Son funciones puras, sin base de datos ni FastAPI: se leen y se prueban solas. El router de dashboard las usa.
"""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo              # zonas horarias de la librería estándar

from app.core.enums import EstadoProyecto
from app.schemas.dashboard import ProyectoLinea

ZONA_CHILE = ZoneInfo("America/Santiago")  # sabe cuándo hay horario de verano e invierno


# --- Reglas de negocio (funciones sin base de datos: fáciles de leer y de probar) ---

def hoy_chile(ahora: datetime | None = None) -> date:
    """Qué día es en Chile. El contenedor corre en UTC, así que date.today() ya diría "mañana" en la noche.
    'ahora' solo lo usan los tests para fijar un instante concreto."""
    ahora = ahora or datetime.now(timezone.utc)
    return ahora.astimezone(ZONA_CHILE).date()


def clasificar(estado: EstadoProyecto, inicio: date | None, hoy: date) -> str:
    """Decide la fase. Manda el estado y después la fecha de inicio:
       cerrado                       -> "pasado" (tenga las fechas que tenga)
       activo que empieza después    -> "futuro"
       cualquier otro activo         -> "actual" (incluye los sin fechas y los atrasados)"""
    if estado == EstadoProyecto.cerrado:
        return "pasado"
    if inicio is not None and inicio > hoy:     # '>' estricto: el que empieza HOY ya es actual
        return "futuro"
    return "actual"


def esta_atrasado(estado: EstadoProyecto, termino: date | None, hoy: date) -> bool:
    """Atrasado = sigue activo y su término fue ANTES de hoy (el día del término todavía está a tiempo)."""
    return estado == EstadoProyecto.activo and termino is not None and termino < hoy


def clave_orden(fecha: date | None, descendente: bool, proyecto: ProyectoLinea) -> tuple:
    """Clave para sorted(). Python compara las tuplas elemento por elemento:
       1) los sin fecha al final (False va antes que True)
       2) la fecha convertida a número de días; con signo negativo se invierte el orden
       3) nombre e id para desempatar, así el orden es siempre el mismo"""
    numero = 0 if fecha is None else fecha.toordinal()
    return (fecha is None, -numero if descendente else numero, proyecto.name.lower(), str(proyecto.id))
