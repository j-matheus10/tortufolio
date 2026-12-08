from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints, model_validator

# Texto de una meta: primero se le quitan los espacios de los extremos y DESPUÉS se mide.
# Así "   " cuenta como vacío y se rechaza. max_length coincide con String(300) del modelo.
Descripcion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class MetaCreate(BaseModel):
    """Lo que manda el cliente al crear una meta. 'completada' no está: toda meta nace pendiente."""
    descripcion: Descripcion


class MetaUpdate(BaseModel):
    """PATCH /metas/{id}: se envía descripcion, completada o ambas."""
    descripcion: Descripcion | None = None
    completada: bool | None = None

    @model_validator(mode="after")
    def sin_nulos(self):
        # Las dos columnas son NOT NULL: un "completada": null enviado a propósito reventaría con un 500.
        for campo in self.model_fields_set:               # solo los campos que el cliente SÍ envió
            if getattr(self, campo) is None:
                raise ValueError(f"{campo} no puede ser null")
        return self


class MetaRead(BaseModel):
    """Lo que devuelve la API de una meta."""
    id: UUID
    project_id: UUID
    descripcion: str
    completada: bool
    archivado_en: datetime | None
    creada_por: UUID
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChecklistRead(BaseModel):
    """GET /proyectos/{id}/metas: las metas vigentes y su resumen."""
    metas: list[MetaRead]
    total: int
    completadas: int
    porcentaje_avance: float | None      # None = no hay metas (distinto de 0 %: hay metas y ninguna lista)
