from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints, field_validator

# Primero se quitan los espacios de los extremos y después se mide el largo.
Mensaje = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]


class FeedbackCreate(BaseModel):
    """Lo único que manda el cliente. El autor sale del token, nunca del cuerpo de la petición."""
    mensaje: Mensaje

    @field_validator("mensaje")
    @classmethod
    def sin_caracter_nulo(cls, valor: str) -> str:
        # PostgreSQL no puede guardar el carácter nulo en un texto: sin esto sería un error 500.
        if "\x00" in valor:
            raise ValueError("El mensaje contiene caracteres no permitidos")
        return valor


class FeedbackRead(BaseModel):
    """Lo que recibe quien envía: la confirmación de su mensaje."""
    id: UUID
    mensaje: str
    created_at: datetime

    model_config = {"from_attributes": True}      # permite construirlo desde el objeto de SQLAlchemy


class FeedbackDetalle(FeedbackRead):
    """Lo que ve TI: hereda los campos de arriba y agrega el autor y la revisión."""
    enviado_por: UUID
    autor_nombre: str
    autor_email: str                # para poder contactarlo si reporta un error
    revisado_en: datetime | None
    revisado_por: UUID | None
