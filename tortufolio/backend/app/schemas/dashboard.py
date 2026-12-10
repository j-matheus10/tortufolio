from datetime import date
from uuid import UUID

from pydantic import BaseModel

from app.core.enums import EstadoDocumentacion, EstadoProyecto


class ProyectoLinea(BaseModel):
    """Un proyecto dibujado en la línea de tiempo: solo lo necesario para la barra (sin descripción ni owner)."""
    id: UUID
    name: str
    start_date: date | None          # None = la barra no tiene comienzo definido
    end_date: date | None            # None = la barra no tiene término definido
    status: EstadoProyecto
    estado_documentacion: EstadoDocumentacion
    atrasado: bool                   # sigue activo pero su fecha de término ya pasó (no es columna: se calcula)
    porcentaje_avance: float | None  # de la checklist (RS-14); None = el proyecto no tiene metas


class TotalesLinea(BaseModel):
    """Cuántos proyectos hay en cada fase (ya contando los filtros)."""
    pasado: int
    actual: int
    futuro: int


class LineaDeTiempo(BaseModel):
    """Respuesta de GET /dashboard/timeline (RS-11)."""
    pasado: list[ProyectoLinea]
    actual: list[ProyectoLinea]
    futuro: list[ProyectoLinea]
    totales: TotalesLinea
