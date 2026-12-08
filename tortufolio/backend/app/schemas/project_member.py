from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.core.enums import Facultad


class MemberAdd(BaseModel):
    """Lo que manda el cliente para asignar a alguien (POST /proyectos/{id}/miembros)."""
    user_id: UUID          # a quién asignar; el proyecto ya viene en la URL


class UserSummary(BaseModel):
    """Datos mínimos del usuario que se muestran dentro de un miembro.
    Sin email, rol ni is_active a propósito: los investigadores también ven esta lista."""
    full_name: str
    facultad: Facultad

    model_config = {"from_attributes": True}


class MemberRead(BaseModel):
    """Lo que devuelve la API de una membresía."""
    user_id: UUID
    project_id: UUID
    retirado_en: datetime | None     # None = participa; con fecha = fue retirado ese día
    created_at: datetime             # cuándo fue asignado (lo llena AuditMixin)
    user: UserSummary                # objeto anidado: se construye desde ProjectMember.user

    model_config = {"from_attributes": True}
