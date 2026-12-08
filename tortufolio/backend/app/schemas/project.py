from datetime import date, datetime            # tipos de fecha (date = solo día, datetime = día + hora)
from uuid import UUID                          # UUID de la librería estándar (no el de SQLAlchemy)

from pydantic import BaseModel, Field, model_validator

from app.core.enums import EstadoDocumentacion, EstadoProyecto


class ProjectCreate(BaseModel):
    """Lo que manda el cliente al crear un proyecto (POST /proyectos)."""
    name: str = Field(min_length=1, max_length=200)   # mismo largo que String(200) del modelo
    description: str | None = None                    # opcional
    start_date: date | None = None                    # opcional
    end_date: date | None = None                      # opcional
    # No hay owner_id ni status: los pone el backend (owner = usuario logueado, status = activo).
    # Lo que no está en el schema, el cliente no puede enviarlo.

    @model_validator(mode="after")                    # corre cuando todos los campos ya fueron validados
    def fechas_coherentes(self):
        # Solo compara si existen las dos fechas (ambas pueden ser None)
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date no puede ser anterior a start_date")  # FastAPI responde 422
        return self


class ProjectUpdate(BaseModel):
    """Lo que manda el cliente al editar (PATCH /proyectos/{id}). Todos los campos son opcionales."""
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    status: EstadoProyecto | None = None

    @model_validator(mode="after")
    def no_nulos_en_obligatorios(self):
        # model_fields_set = campos que el cliente SÍ envió (aunque fueran null).
        # name y status son NOT NULL en la BD: enviar "name": null reventaría con un 500.
        for campo in ("name", "status"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"{campo} no puede ser null")
        return self
    # La coherencia entre fechas se revisa en el router, porque ahí también
    # se conoce la fecha ya guardada cuando el cliente manda solo una de las dos.


class EstadoDocumentacionUpdate(BaseModel):
    """Lo que manda el cliente en PUT /proyectos/{id}/estado-documentacion (RS-16)."""
    estado: EstadoDocumentacion        # solo acepta los 4 valores del enum; otro valor: 422 automático


class ProjectRead(BaseModel):
    """Lo que devuelve la API de un proyecto."""
    id: UUID
    name: str
    description: str | None
    start_date: date | None
    end_date: date | None
    status: EstadoProyecto
    estado_documentacion: EstadoDocumentacion
    archivado_en: datetime | None        # None = no archivado
    owner_id: UUID
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}   # permite construirlo desde el objeto de SQLAlchemy
