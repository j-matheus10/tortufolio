from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.models.project_member import ProjectMember
from app.models.user import User
from app.routers.auth import get_current_user, politica_actual, require_role
from app.routers.proyectos import GESTORES, get_visible_project
from app.schemas.project_member import MemberAdd, MemberRead
from app.services.permisos import PoliticaAcceso

# {project_id} está en el prefijo: todas las rutas lo reciben como parámetro
router = APIRouter(prefix="/proyectos/{project_id}/miembros", tags=["Miembros"])


# --- Funciones auxiliares ---

async def _load_member(db: AsyncSession, project_id: UUID, user_id: UUID) -> ProjectMember | None:
    """Busca una membresía con su usuario ya cargado (selectinload), lista para serializar."""
    stmt = (
        select(ProjectMember)
        .options(selectinload(ProjectMember.user))     # sin esto: MissingGreenlet al leer .user
        .where(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        .execution_options(populate_existing=True)     # fuerza a recargar columnas (updated_at) del objeto
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def _member_or_404(db: AsyncSession, project_id: UUID, user_id: UUID) -> ProjectMember:
    member = await _load_member(db, project_id, user_id)
    if member is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El usuario no es miembro de este proyecto")
    return member


# --- Endpoints ---

@router.post("", response_model=MemberRead, status_code=status.HTTP_201_CREATED)
async def asignar_miembro(
    project_id: UUID,
    data: MemberAdd,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Asigna un usuario activo a un proyecto."""
    project = await get_visible_project(db, project_id, current_user)   # 404 si el proyecto no existe

    user = await db.get(User, data.user_id)                              # búsqueda por clave primaria
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El usuario está desactivado")

    existing = await _load_member(db, project.id, user.id)
    if existing is not None:
        detail = (
            "El usuario ya es miembro de este proyecto"
            if existing.retirado_en is None
            else "El usuario fue retirado de este proyecto; usa reactivar"
        )
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)

    db.add(ProjectMember(user_id=user.id, project_id=project.id, updated_by=str(current_user.id)))
    await db.commit()
    return await _member_or_404(db, project.id, user.id)                 # recarga con user cargado


@router.get("", response_model=list[MemberRead])
async def listar_miembros(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    politica: PoliticaAcceso = Depends(politica_actual),
):
    """Lista los miembros del proyecto. Medio y bajo ven todos; el investigador solo ve a los activos."""
    project = await get_visible_project(db, project_id, current_user)   # alto sin acceso: 404

    stmt = (
        select(ProjectMember)
        .options(selectinload(ProjectMember.user))
        .where(ProjectMember.project_id == project.id)
        .order_by(ProjectMember.created_at)
    )
    if not politica.ve_miembros_retirados():
        stmt = stmt.where(ProjectMember.retirado_en.is_(None))           # no se muestran los retirados
    result = await db.execute(stmt)
    return result.scalars().all()


@router.post("/{user_id}/retirar", response_model=MemberRead)
async def retirar_miembro(
    project_id: UUID,
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Retira a un miembro: guarda la fecha en retirado_en (la fila no se borra)."""
    project = await get_visible_project(db, project_id, current_user)
    member = await _member_or_404(db, project.id, user_id)
    if member.retirado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El miembro ya fue retirado")

    member.retirado_en = datetime.now(timezone.utc)
    member.updated_by = str(current_user.id)
    await db.commit()
    return await _member_or_404(db, project.id, user_id)


@router.post("/{user_id}/reactivar", response_model=MemberRead)
async def reactivar_miembro(
    project_id: UUID,
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Reactiva a un miembro retirado (retirado_en vuelve a NULL)."""
    project = await get_visible_project(db, project_id, current_user)
    member = await _member_or_404(db, project.id, user_id)
    if member.retirado_en is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El miembro ya está activo")

    member.retirado_en = None
    member.updated_by = str(current_user.id)
    await db.commit()
    return await _member_or_404(db, project.id, user_id)
