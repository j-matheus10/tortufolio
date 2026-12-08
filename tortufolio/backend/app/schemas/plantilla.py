from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class PlantillaRead(BaseModel):
    """Lo que devuelve la API de una plantilla. No incluye file_path: la ruta interna no se expone."""
    id: UUID
    nombre: str
    descripcion: str | None
    filename: str
    file_type: str
    file_size: int
    subida_por: UUID
    archivado_en: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}
