from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from app.core.enums import RolUsuario


class NewsletterCreate(BaseModel):
    """Los pasos 2, 3 y 4 de RS-08 en una sola petición."""
    # pattern: sin saltos de línea. El asunto es una cabecera del correo y un salto permitiría colar otras.
    asunto: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150,
                                             pattern=r"^[^\r\n]*$")]
    cuerpo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000)]
    incluir_dit: bool = False


class DestinatarioPrevio(BaseModel):
    """Alguien que recibiría el envío (vista previa antes de enviar)."""
    user_id: UUID
    nombre: str
    email: str
    rol: RolUsuario


class DestinatarioResultado(BaseModel):
    user_id: UUID
    nombre: str
    email: str
    estado: str                      # "pendiente" | "enviado" | "fallido"
    error: str | None
    enviado_en: datetime | None


class NewsletterResumen(BaseModel):
    id: UUID
    asunto: str
    incluir_dit: bool
    enviado_por: UUID
    created_at: datetime
    total: int
    enviados: int
    fallidos: int
    pendientes: int
    en_curso: bool                   # True = todavía se está enviando


class NewsletterDetalle(NewsletterResumen):
    """El resumen más el texto (sirve para "copiar un envío anterior") y el resultado por persona."""
    cuerpo: str
    destinatarios: list[DestinatarioResultado]
