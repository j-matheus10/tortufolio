"""Registro del historial de cambios (RS-04).

registrar() solo AGREGA la fila a la sesión; no hace commit. El endpoint que la llama hace UN commit que
guarda a la vez el cambio y su registro: si algo falla, PostgreSQL deshace los dos (nunca hay un cambio
sin rastro ni un rastro de un cambio que no ocurrió).
"""
from datetime import date, datetime
from enum import Enum
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auditoria import AuditoriaLog
from app.models.user import User

# Acciones posibles. Se usan constantes para no escribir el texto a mano (un error de tipeo no daría error).
PROYECTO_CREAR = "proyecto.crear"
PROYECTO_EDITAR = "proyecto.editar"
PROYECTO_ARCHIVAR = "proyecto.archivar"
PROYECTO_DESARCHIVAR = "proyecto.desarchivar"
PROYECTO_ESTADO_DOC = "proyecto.estado_documentacion"
DOCUMENTO_SUBIR = "documento.subir"
DOCUMENTO_VERSION = "documento.version"
DOCUMENTO_ARCHIVAR = "documento.archivar"
DOCUMENTO_DESARCHIVAR = "documento.desarchivar"
META_CREAR = "meta.crear"
META_EDITAR = "meta.editar"              # incluye marcar como completada o pendiente
META_ARCHIVAR = "meta.archivar"
META_DESARCHIVAR = "meta.desarchivar"
PLANTILLA_SUBIR = "plantilla.subir"
PLANTILLA_ARCHIVAR = "plantilla.archivar"
PLANTILLA_DESARCHIVAR = "plantilla.desarchivar"

ENTIDADES = ("proyecto", "documento", "meta", "plantilla")


def _a_json(valor: Any) -> Any:
    """Convierte un valor a algo que JSON entienda: fechas -> texto ISO, enums -> su valor, UUID -> texto."""
    if isinstance(valor, Enum):
        return valor.value
    if isinstance(valor, (date, datetime)):     # datetime es subclase de date: un solo caso cubre ambos
        return valor.isoformat()
    if isinstance(valor, UUID):
        return str(valor)
    return valor


def diferencias(objeto: Any, nuevos: dict[str, Any]) -> dict[str, list]:
    """Compara los valores actuales del objeto con los que se van a aplicar.
    Devuelve {"campo": [antes, después]} solo con los campos que REALMENTE cambian
    (si el cliente reenvía el mismo valor, no es un cambio)."""
    return {
        campo: [_a_json(getattr(objeto, campo)), _a_json(valor)]
        for campo, valor in nuevos.items()
        if getattr(objeto, campo) != valor
    }


def registrar(
    db: AsyncSession,
    usuario: User,
    accion: str,
    entidad: str,
    entidad_id: UUID,
    project_id: UUID | None,
    cambios: dict[str, Any] | None = None,
) -> None:
    """Agrega un registro de auditoría a la transacción en curso (sin commit)."""
    assert entidad in ENTIDADES, f"entidad desconocida: {entidad}"   # protege de errores de programación
    db.add(AuditoriaLog(
        actor_id=usuario.id,
        actor_nombre=usuario.full_name,      # copia del nombre de este momento
        accion=accion,
        entidad=entidad,
        entidad_id=entidad_id,
        project_id=project_id,
        cambios=cambios,
    ))
