"""Checklist de metas por proyecto (RS-14). La gestionan TI y DIT; la ve quien puede ver el proyecto."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencias import GESTORES, get_current_user, require_role
from app.core.enums import EstadoProyecto
from app.models.meta import Meta
from app.models.project import Project
from app.models.user import User
from app.schemas.meta import ChecklistRead, MetaCreate, MetaRead, MetaUpdate
from app.services import auditoria
from app.services.metas import porcentaje
from app.services.permisos import get_visible_project

# Dos routers (como en documentos): crear y listar cuelgan del proyecto; el resto actúa sobre una meta por su id.
router_proyecto = APIRouter(prefix="/proyectos/{project_id}/metas", tags=["Metas"])
router = APIRouter(prefix="/metas", tags=["Metas"])


# --- Funciones auxiliares ---

def _exigir_proyecto_abierto(project: Project) -> None:
    """Un proyecto archivado o cerrado no admite cambios en su checklist."""
    if project.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está archivado")
    if project.status == EstadoProyecto.cerrado:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está cerrado")


async def _meta_modificable(db: AsyncSession, meta_id: UUID, user: User) -> Meta:
    """Busca la meta y comprueba que su proyecto admita cambios. La usan editar, archivar y desarchivar."""
    meta = await db.get(Meta, meta_id)                      # búsqueda por clave primaria
    if meta is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meta no encontrada")
    _exigir_proyecto_abierto(await get_visible_project(db, meta.project_id, user))
    return meta


async def _metas_de(db: AsyncSession, project_id: UUID, *, archivadas: bool) -> list[Meta]:
    """Metas vigentes o archivadas de un proyecto, en el orden en que se crearon."""
    filtro = Meta.archivado_en.is_not(None) if archivadas else Meta.archivado_en.is_(None)
    stmt = select(Meta).where(Meta.project_id == project_id, filtro).order_by(Meta.created_at, Meta.id)
    return list((await db.execute(stmt)).scalars().all())


async def _guardar(db: AsyncSession, meta: Meta) -> Meta:
    """Un solo commit guarda la meta y su registro de auditoría; luego recarga las fechas que puso PostgreSQL."""
    await db.commit()
    await db.refresh(meta)
    return meta


def _auditar(db: AsyncSession, user: User, accion: str, meta: Meta, cambios: dict) -> None:
    auditoria.registrar(db, user, accion, "meta", meta.id, meta.project_id, cambios)


# --- Endpoints ---

@router_proyecto.post("", response_model=MetaRead, status_code=status.HTTP_201_CREATED)
async def crear_meta(
    project_id: UUID,
    data: MetaCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),   # el investigador recibe 403
):
    """Agrega una meta pendiente a la checklist."""
    _exigir_proyecto_abierto(await get_visible_project(db, project_id, current_user))
    meta = Meta(
        project_id=project_id,
        descripcion=data.descripcion,
        creada_por=current_user.id,
        updated_by=str(current_user.id),
    )
    db.add(meta)
    await db.flush()                                         # inserta sin cerrar la transacción: ya existe meta.id
    _auditar(db, current_user, auditoria.META_CREAR, meta, {"descripcion": [None, meta.descripcion]})
    return await _guardar(db, meta)


@router_proyecto.get("", response_model=ChecklistRead)
async def ver_checklist(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),          # cualquier rol, si puede ver el proyecto
):
    """Metas vigentes con el porcentaje completado. Se puede consultar aunque el proyecto esté cerrado."""
    await get_visible_project(db, project_id, current_user)  # 404 si no puede verlo
    metas = await _metas_de(db, project_id, archivadas=False)
    completadas = sum(m.completada for m in metas)           # True cuenta como 1 y False como 0
    return ChecklistRead(
        metas=[MetaRead.model_validate(m) for m in metas],
        total=len(metas),
        completadas=completadas,
        porcentaje_avance=porcentaje(completadas, len(metas)),
    )


@router_proyecto.get("/archivadas", response_model=list[MetaRead])
async def listar_archivadas(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Metas quitadas de la checklist (para poder recuperarlas)."""
    await get_visible_project(db, project_id, current_user)
    return await _metas_de(db, project_id, archivadas=True)


@router.patch("/{meta_id}", response_model=MetaRead)
async def editar_meta(
    meta_id: UUID,
    data: MetaUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Cambia el texto y/o marca la meta como completada o pendiente."""
    meta = await _meta_modificable(db, meta_id, current_user)
    if meta.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La meta está archivada")

    nuevos = data.model_dump(exclude_unset=True)             # solo lo que el cliente envió
    cambios = auditoria.diferencias(meta, nuevos)            # solo lo que cambia de verdad
    if not cambios:                                          # mismos valores: ni se toca ni se registra
        return meta

    for campo, valor in nuevos.items():
        setattr(meta, campo, valor)
    meta.updated_by = str(current_user.id)
    _auditar(db, current_user, auditoria.META_EDITAR, meta, cambios)
    return await _guardar(db, meta)


@router.post("/{meta_id}/archivar", response_model=MetaRead)
async def archivar_meta(
    meta_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Quita la meta de la checklist (borrado lógico)."""
    meta = await _meta_modificable(db, meta_id, current_user)
    if meta.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La meta ya está archivada")
    meta.archivado_en = datetime.now(timezone.utc)
    meta.updated_by = str(current_user.id)
    _auditar(db, current_user, auditoria.META_ARCHIVAR, meta, {"archivado": [False, True]})
    return await _guardar(db, meta)


@router.post("/{meta_id}/desarchivar", response_model=MetaRead)
async def desarchivar_meta(
    meta_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Devuelve la meta a la checklist, con el estado (completada o no) que tenía."""
    meta = await _meta_modificable(db, meta_id, current_user)
    if meta.archivado_en is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La meta no está archivada")
    meta.archivado_en = None
    meta.updated_by = str(current_user.id)
    _auditar(db, current_user, auditoria.META_DESARCHIVAR, meta, {"archivado": [True, False]})
    return await _guardar(db, meta)
