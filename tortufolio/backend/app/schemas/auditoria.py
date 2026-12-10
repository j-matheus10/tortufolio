from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel


class AuditoriaRead(BaseModel):
    """Lo que devuelve la API de un registro del historial (GET /auditoria)."""
    id: UUID
    created_at: datetime          # cuándo ocurrió (con zona horaria)
    actor_id: UUID
    actor_nombre: str             # nombre que tenía quien actuó en ese momento
    accion: str                   # p. ej. "proyecto.editar"
    entidad: str                  # "proyecto" | "documento" | "meta" | "plantilla"
    entidad_id: UUID
    project_id: UUID | None       # None en los eventos de plantillas
    cambios: dict[str, Any] | None   # {"campo": [antes, después]} o None

    model_config = {"from_attributes": True}
