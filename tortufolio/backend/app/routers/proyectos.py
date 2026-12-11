from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.enums import RolUsuario
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User
from app.routers.auth import get_current_user, require_role
from app.schemas.project import EstadoDocumentacionUpdate, ProjectCreate, ProjectRead, ProjectUpdate
from app.services import auditoria
from app.services.eventos import Evento, TipoEvento, bus

router = APIRouter(prefix="/proyectos", tags=["Proyectos"])   # todas las rutas empiezan con /proyectos

GESTORES = (RolUsuario.medio, RolUsuario.bajo)   # roles que pueden crear, editar y archivar


# --- Función auxiliar: busca un proyecto aplicando la regla de visibilidad ---

async def get_visible_project(db: AsyncSession, project_id: UUID, user: User) -> Project:
    stmt = select(Project).where(Project.id == project_id)
    if user.rol == RolUsuario.alto:
        # El investigador solo ve proyectos NO archivados donde tiene una fila en project_members
        # (retirado o no: "participa o participó"). El join descarta todo lo demás.
        stmt = (
            stmt.where(Project.archivado_en.is_(None))
            .join(ProjectMember, ProjectMember.project_id == Project.id)
            .where(ProjectMember.user_id == user.id)
        )
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()
    if project is None:
        # 404 tanto si no existe como si no puede verlo: así no se revela que existe.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proyecto no encontrado")
    return project


# --- Endpoints ---
# ORDEN IMPORTANTE: "/archivados" va ANTES de "/{project_id}"; si no, FastAPI intentaría
# leer la palabra "archivados" como un UUID y respondería 422.

@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def crear_proyecto(
    data: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),   # alto recibe 403
):
    """Crea un proyecto. El owner es el usuario logueado y el estado nace 'activo'."""
    project = Project(
        **data.model_dump(),                 # name, description, start_date, end_date
        owner_id=current_user.id,
        updated_by=str(current_user.id),     # updated_by es String en AuditMixin
    )
    db.add(project)
    await db.flush()                         # inserta sin cerrar la transacción: así project.id ya existe
    auditoria.registrar(                     # RS-04: queda en la MISMA transacción que el proyecto
        db, current_user, auditoria.PROYECTO_CREAR, "proyecto", project.id, project.id,
        {"name": [None, project.name]},
    )
    await db.commit()
    await db.refresh(project)                # recarga created_at/updated_at que puso PostgreSQL
    return project


@router.get("", response_model=list[ProjectRead])
async def listar_proyectos(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),          # cualquier rol logueado
):
    """Lista proyectos no archivados. 'alto' solo ve aquellos donde participa o participó."""
    stmt = select(Project).where(Project.archivado_en.is_(None)).order_by(Project.created_at.desc())
    if current_user.rol == RolUsuario.alto:
        stmt = stmt.join(ProjectMember, ProjectMember.project_id == Project.id).where(
            ProjectMember.user_id == current_user.id
        )
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/archivados", response_model=list[ProjectRead])
async def listar_archivados(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Lista los proyectos archivados (solo medio y bajo)."""
    stmt = select(Project).where(Project.archivado_en.is_not(None)).order_by(Project.archivado_en.desc())
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/{project_id}", response_model=ProjectRead)
async def obtener_proyecto(
    project_id: UUID,                        # FastAPI valida que sea un UUID; si no, 422
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Detalle de un proyecto, con la misma regla de visibilidad que el listado."""
    return await get_visible_project(db, project_id, current_user)


@router.patch("/{project_id}", response_model=ProjectRead)
async def editar_proyecto(
    project_id: UUID,
    data: ProjectUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Edita solo los campos enviados."""
    project = await get_visible_project(db, project_id, current_user)

    changes = data.model_dump(exclude_unset=True)   # solo lo que el cliente envió

    # Coherencia de fechas: se usa el valor nuevo si vino, y si no, el que ya está guardado
    start = changes.get("start_date", project.start_date)
    end = changes.get("end_date", project.end_date)
    if start and end and end < start:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end_date no puede ser anterior a start_date",
        )

    cambios = auditoria.diferencias(project, changes)   # {"campo": [antes, después]} solo de lo que cambia de verdad
    for field, value in changes.items():
        setattr(project, field, value)              # aplica cada cambio al objeto
    project.updated_by = str(current_user.id)       # quién hizo el último cambio
    if cambios:                                     # si reenvió los mismos valores no hubo modificación: no se registra
        auditoria.registrar(db, current_user, auditoria.PROYECTO_EDITAR, "proyecto", project.id, project.id, cambios)

    await db.commit()
    await db.refresh(project)                       # updated_at lo recalcula PostgreSQL
    return project


@router.put("/{project_id}/estado-documentacion", response_model=ProjectRead)
async def cambiar_estado_documentacion(
    project_id: UUID,
    data: EstadoDocumentacionUpdate,
    tareas: BackgroundTasks,                                  # FastAPI las ejecuta tras responder
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),    # el investigador lo ve, pero no lo cambia
):
    """RS-16: la DIT fija el estado de la documentación del proyecto. Se puede pasar de cualquier estado a
    cualquier otro. PUT (y no PATCH) porque reemplaza un valor completo y repetirlo no cambia nada."""
    project = await get_visible_project(db, project_id, current_user)
    if project.archivado_en is not None:          # un proyecto cerrado SÍ se puede actualizar; uno archivado, no
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está archivado")

    cambios = auditoria.diferencias(project, {"estado_documentacion": data.estado})
    if not cambios:                               # ya tenía ese estado: respuesta 200 sin tocar nada ni registrar
        return project

    project.estado_documentacion = data.estado
    project.updated_by = str(current_user.id)
    auditoria.registrar(db, current_user, auditoria.PROYECTO_ESTADO_DOC, "proyecto", project.id, project.id, cambios)
    await db.commit()
    await db.refresh(project)
    # Hubo un cambio real (si el estado era el mismo, ya se respondió arriba): se anuncia a los suscriptores.
    tareas.add_task(
        bus.publicar,
        Evento.de(TipoEvento.ESTADO_DOCUMENTACION, project, current_user, estado=data.estado.value),
    )
    return project


@router.post("/{project_id}/archivar", response_model=ProjectRead)
async def archivar_proyecto(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Borrado lógico: guarda la fecha de archivado."""
    project = await get_visible_project(db, project_id, current_user)
    if project.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto ya está archivado")

    project.archivado_en = datetime.now(timezone.utc)
    project.updated_by = str(current_user.id)
    auditoria.registrar(db, current_user, auditoria.PROYECTO_ARCHIVAR, "proyecto", project.id, project.id,
                        {"archivado": [False, True]})
    await db.commit()
    await db.refresh(project)
    return project


@router.post("/{project_id}/desarchivar", response_model=ProjectRead)
async def desarchivar_proyecto(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Revierte el archivado (archivado_en vuelve a NULL)."""
    project = await get_visible_project(db, project_id, current_user)
    if project.archivado_en is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto no está archivado")

    project.archivado_en = None
    project.updated_by = str(current_user.id)
    auditoria.registrar(db, current_user, auditoria.PROYECTO_DESARCHIVAR, "proyecto", project.id, project.id,
                        {"archivado": [True, False]})
    await db.commit()
    await db.refresh(project)
    return project
