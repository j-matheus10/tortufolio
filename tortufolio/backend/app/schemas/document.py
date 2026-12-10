from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.schemas.project_member import UserSummary   # reutiliza {full_name, facultad}: sin correo, igual que en miembros


class DocumentRead(BaseModel):
    """Lo que devuelve la API de un documento (una versión concreta).
    No incluye file_path a propósito: es una ruta interna del servidor y el cliente no debe conocerla."""
    id: UUID
    project_id: UUID
    version_group_id: UUID        # sirve para agrupar las versiones de un mismo documento
    filename: str                 # nombre original (sanitizado)
    file_type: str                # pdf, docx, xlsx, pptx, jpg
    file_size: int                # bytes
    version: int
    archivado_en: datetime | None # None = activo
    created_at: datetime          # cuándo se subió (RS-04)
    uploaded_by: UUID             # quién lo subió (RS-04)
    uploader: UserSummary         # nombre y facultad de quien lo subió

    model_config = {"from_attributes": True}
