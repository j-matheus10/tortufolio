from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.auditoria import AuditoriaLog
from app.models.user import User
from app.routers.auth import require_role
from app.routers.proyectos import GESTORES
from app.schemas.auditoria import AuditoriaRead

router = APIRouter(prefix="/auditoria", tags=["Auditoría"])


@router.get("", response_model=list[AuditoriaRead])
async def listar_auditoria(
    entidad: Literal["proyecto", "documento", "meta", "plantilla"] | None = Query(default=None),   # otro valor: 422 automático
    accion: str | None = Query(default=None, description="Ej.: proyecto.editar, documento.archivar"),
    usuario: UUID | None = Query(default=None, description="Id de quien realizó la acción"),
    project_id: UUID | None = Query(default=None, description="Todo lo ocurrido en ese proyecto"),
    desde: date | None = Query(default=None, description="Desde este día (inclusive, UTC)"),
    hasta: date | None = Query(default=None, description="Hasta este día (inclusive, UTC)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),     # solo DIT y TI
):
    """Historial de cambios, del más reciente al más antiguo, con filtros y paginación."""
    # id desc como segundo criterio: si dos eventos tienen la misma fecha, el orden entre páginas no se mezcla
    stmt = select(AuditoriaLog).order_by(AuditoriaLog.created_at.desc(), AuditoriaLog.id.desc())
    if entidad:
        stmt = stmt.where(AuditoriaLog.entidad == entidad)
    if accion:
        stmt = stmt.where(AuditoriaLog.accion == accion)
    if usuario:
        stmt = stmt.where(AuditoriaLog.actor_id == usuario)
    if project_id:
        stmt = stmt.where(AuditoriaLog.project_id == project_id)
    if desde:
        stmt = stmt.where(AuditoriaLog.created_at >= datetime.combine(desde, time.min, tzinfo=timezone.utc))
    if hasta:
        # "hasta" incluye todo ese día: se compara contra las 00:00 del día siguiente, sin incluirlas
        stmt = stmt.where(AuditoriaLog.created_at < datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=timezone.utc))
    result = await db.execute(stmt.offset(skip).limit(limit))
    return result.scalars().all()
