import os
import tempfile
import zipfile
from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from app.core.database import get_db
from app.core.enums import EstadoProyecto, RolUsuario
from app.models.document import Document
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User
from app.routers.auth import get_current_user, require_role
from app.routers.proyectos import GESTORES, get_visible_project
from app.schemas.document import DocumentRead
from app.services import auditoria, storage
from app.services.eventos import Evento, TipoEvento, bus

MAX_ARCHIVOS = 15   # RS-09: máximo de archivos activos por proyecto (cada versión cuenta como un archivo)

# Dos routers en este archivo:
#  - router_proyecto: lo que depende de UN proyecto (subir, listar, descarga masiva)
#  - router: lo que se identifica por el id del documento (detalle, descarga, versiones, archivar)
router_proyecto = APIRouter(prefix="/proyectos/{project_id}/documentos", tags=["Documentos"])
router = APIRouter(prefix="/documentos", tags=["Documentos"])


# --- Funciones auxiliares ---

async def _cargar_documento(db: AsyncSession, doc_id: UUID) -> Document | None:
    """Busca un documento con su uploader ya cargado (selectinload), listo para serializar."""
    stmt = (
        select(Document)
        .options(selectinload(Document.uploader))      # sin esto: MissingGreenlet al leer .uploader
        .where(Document.id == doc_id)
        .execution_options(populate_existing=True)     # recarga también columnas que puso PostgreSQL
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def _get_visible_document(db: AsyncSession, doc_id: UUID, user: User) -> tuple[Document, Project]:
    """Busca un documento aplicando la regla de visibilidad. Devuelve (documento, proyecto).
    Quien no puede verlo recibe 404, igual que con los proyectos."""
    doc = await _cargar_documento(db, doc_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Documento no encontrado")
    # Reutiliza la regla de proyectos: si no ve el proyecto, no ve sus documentos.
    project = await get_visible_project(db, doc.project_id, user)
    # El investigador no ve documentos archivados; la DIT y TI sí (para poder revisarlos).
    if doc.archivado_en is not None and user.rol == RolUsuario.alto:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Documento no encontrado")
    return doc, project


async def _verificar_puede_subir(db: AsyncSession, project: Project, user: User) -> None:
    """Reglas para subir un archivo nuevo o una versión: rol, participación y estado del proyecto."""
    if user.rol == RolUsuario.alto:
        # El investigador retirado sigue VIENDO el proyecto, pero ya no sube nada.
        activo = await db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == user.id,
                ProjectMember.retirado_en.is_(None),
            )
        )
        if activo.scalar_one_or_none() is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Ya no participas en este proyecto: solo puedes ver y descargar sus documentos",
            )
    if project.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está archivado")
    if project.status == EstadoProyecto.cerrado:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está cerrado")


async def _verificar_cupo(db: AsyncSession, project: Project) -> None:
    """Bloquea la fila del proyecto y comprueba que haya cupo (RS-09). Lo usan subir y desarchivar."""
    # Bloquea la fila del proyecto hasta el commit: dos operaciones simultáneas no pueden leer
    # "14 archivos" a la vez y dejar 16. La segunda espera a que la primera termine.
    await db.execute(select(Project.id).where(Project.id == project.id).with_for_update())
    activos = (await db.execute(
        select(func.count()).select_from(Document).where(
            Document.project_id == project.id, Document.archivado_en.is_(None)
        )
    )).scalar_one()
    if activos >= MAX_ARCHIVOS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El proyecto ya tiene {MAX_ARCHIVOS} archivos. Archiva alguno para continuar",
        )


async def _guardar_documento(
    db: AsyncSession,
    project: Project,
    user: User,
    upload: UploadFile,
    version_group_id: UUID | None,
) -> Document:
    """Valida, guarda el archivo en disco y crea la fila. version_group_id=None crea un documento nuevo
    (versión 1); con un grupo existente crea la versión siguiente de ese documento."""
    nombre = storage.sanitize_filename(upload.filename)
    if not nombre:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo no tiene nombre")
    ext = storage.validar_extension(nombre)               # 415 si no es .pdf/.docx/.xlsx/.pptx/.jpg

    # Bloquea la fila del proyecto hasta el commit. Sin esto, dos subidas simultáneas podrían leer
    # "14 archivos" a la vez, pasar ambas el límite y dejar 16. Con el bloqueo, la segunda espera.
    await _verificar_cupo(db, project)

    if version_group_id is None:
        grupo, version = uuid4(), 1
    else:
        # Número siguiente = el mayor del grupo + 1, contando también las versiones archivadas
        # (así un número de versión nunca se reutiliza).
        mayor = (await db.execute(
            select(func.max(Document.version)).where(Document.version_group_id == version_group_id)
        )).scalar_one()
        grupo, version = version_group_id, mayor + 1

    ruta, tamano = await storage.guardar_archivo(upload, f"proyectos/{project.id}", ext)   # 413 / 400 si el archivo no sirve

    doc = Document(
        filename=nombre,
        file_path=ruta,
        file_type=ext,
        file_size=tamano,
        version=version,
        version_group_id=grupo,
        project_id=project.id,
        uploaded_by=user.id,
        updated_by=str(user.id),
    )
    db.add(doc)
    try:
        await db.flush()                  # inserta sin cerrar la transacción: así doc.id ya existe
        auditoria.registrar(              # RS-04: mismo commit que el documento
            db, user,
            auditoria.DOCUMENTO_SUBIR if version_group_id is None else auditoria.DOCUMENTO_VERSION,
            "documento", doc.id, project.id,
            {"filename": [None, nombre], "version": [None, version], "file_size": [None, tamano]},
        )
        await db.commit()
    except Exception:
        storage.borrar_archivo(ruta)    # si la BD falla no se deja el archivo huérfano en disco
        raise
    return await _cargar_documento(db, doc.id)


def _vigentes(project_id: UUID):
    """Consulta de la versión vigente de cada documento del proyecto: la no archivada con el número más alto."""
    mayor = (
        select(Document.version_group_id, func.max(Document.version).label("version"))
        .where(Document.project_id == project_id, Document.archivado_en.is_(None))
        .group_by(Document.version_group_id)
        .subquery()
    )
    return (
        select(Document)
        .join(mayor, and_(
            Document.version_group_id == mayor.c.version_group_id,
            Document.version == mayor.c.version,
        ))
    )


def _abrir_archivo(doc: Document) -> str:
    """Devuelve la ruta real del archivo, o 404 si el registro existe pero el archivo ya no está en disco."""
    ruta = storage.ruta_absoluta(doc.file_path)
    if not ruta.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="El archivo no está disponible en el servidor",
        )
    return str(ruta)


# --- Endpoints de un proyecto ---

@router_proyecto.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def subir_documento(
    project_id: UUID,
    tareas: BackgroundTasks,                            # FastAPI las ejecuta tras responder
    archivo: UploadFile = File(...),                    # multipart/form-data con el campo "archivo"
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Sube un documento nuevo (versión 1). Medio y bajo en cualquier proyecto activo;
    el investigador solo en proyectos donde participa actualmente."""
    project = await get_visible_project(db, project_id, current_user)
    await _verificar_puede_subir(db, project, current_user)
    doc = await _guardar_documento(db, project, current_user, archivo, None)
    # Ya está guardado (commit hecho): se anuncia el hecho y los suscriptores deciden qué hacer con él.
    tareas.add_task(bus.publicar, Evento.de(TipoEvento.DOCUMENTO_NUEVO, project, current_user, documento=doc.filename))
    return doc


@router_proyecto.get("", response_model=list[DocumentRead])
async def listar_documentos(
    project_id: UUID,
    tipo: str | None = Query(default=None, description="Extensión: pdf, docx, xlsx, pptx o jpg"),
    desde: date | None = Query(default=None, description="Subido desde esta fecha (inclusive, UTC)"),
    hasta: date | None = Query(default=None, description="Subido hasta esta fecha (inclusive, UTC)"),
    subido_por: UUID | None = Query(default=None, description="Id del usuario que lo subió"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lista la versión vigente de cada documento no archivado, con los filtros de RS-03."""
    project = await get_visible_project(db, project_id, current_user)

    stmt = _vigentes(project.id).options(selectinload(Document.uploader)).order_by(Document.created_at.desc())
    if tipo:
        stmt = stmt.where(Document.file_type == tipo.lower().lstrip("."))
    if desde:
        # Se convierte el día a un instante exacto en UTC: 00:00 de ese día
        stmt = stmt.where(Document.created_at >= datetime.combine(desde, time.min, tzinfo=timezone.utc))
    if hasta:
        # "hasta" incluye todo ese día: se compara contra las 00:00 del día siguiente, sin incluirlas
        stmt = stmt.where(Document.created_at < datetime.combine(hasta + timedelta(days=1), time.min, tzinfo=timezone.utc))
    if subido_por:
        stmt = stmt.where(Document.uploaded_by == subido_por)
    return (await db.execute(stmt)).scalars().all()


@router_proyecto.get("/archivados", response_model=list[DocumentRead])
async def listar_archivados(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),    # el investigador no ve archivados
):
    """Lista cada versión archivada del proyecto (una fila por versión), la más recién archivada primero."""
    project = await get_visible_project(db, project_id, current_user)
    stmt = (
        select(Document)
        .options(selectinload(Document.uploader))
        .where(Document.project_id == project.id, Document.archivado_en.is_not(None))
        .order_by(Document.archivado_en.desc())
    )
    return (await db.execute(stmt)).scalars().all()


@router_proyecto.get("/descargar-todo")
async def descargar_todo(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),    # RS-18: solo la DIT (y TI)
):
    """Descarga un ZIP con la versión vigente de todos los documentos activos del proyecto."""
    project = await get_visible_project(db, project_id, current_user)
    docs = (await db.execute(_vigentes(project.id).order_by(Document.created_at))).scalars().all()
    if not docs:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El proyecto no tiene documentos para descargar")

    # Dos documentos pueden llamarse igual: a la segunda se le agrega " (2)", etc.
    usados: dict[str, int] = {}
    entradas: list[tuple[str, str]] = []
    for doc in docs:
        nombre = doc.filename
        if nombre in usados:
            usados[nombre] += 1
            base, punto, ext = nombre.rpartition(".")
            nombre = f"{base} ({usados[nombre]}){punto}{ext}"
        else:
            usados[nombre] = 1
        entradas.append((_abrir_archivo(doc), nombre))

    def armar_zip() -> str:
        tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)   # en disco, no en memoria: pueden ser ~150 MB
        tmp.close()
        with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as zf:
            for ruta, nombre in entradas:
                zf.write(ruta, arcname=nombre)
        return tmp.name

    ruta_zip = await run_in_threadpool(armar_zip)                        # comprimir bloquea: va a un hilo aparte
    nombre_zip = f"{storage.limpiar_nombre(project.name) or 'proyecto'}.zip"   # el nombre del proyecto no es una ruta: "/" no corta
    return FileResponse(
        ruta_zip,
        media_type="application/zip",
        filename=nombre_zip,
        background=BackgroundTask(os.remove, ruta_zip),                  # borra el ZIP temporal al terminar de enviarlo
    )


# --- Endpoints de un documento ---

@router.get("/{doc_id}", response_model=DocumentRead)
async def obtener_documento(
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Detalle de una versión de un documento."""
    doc, _ = await _get_visible_document(db, doc_id, current_user)
    return doc


@router.get("/{doc_id}/descargar")
async def descargar_documento(
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Descarga el archivo. Todo el que ve el documento puede descargarlo (incluido el investigador retirado)."""
    doc, _ = await _get_visible_document(db, doc_id, current_user)
    return FileResponse(
        _abrir_archivo(doc),
        media_type=storage.TIPOS_PERMITIDOS[doc.file_type],
        filename=doc.filename,        # al pasar filename, FastAPI envía Content-Disposition: attachment
    )


@router.get("/{doc_id}/versiones", response_model=list[DocumentRead])
async def listar_versiones(
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Historial completo del documento: todas sus versiones, de la más nueva a la más antigua.
    El investigador no ve las archivadas."""
    doc, _ = await _get_visible_document(db, doc_id, current_user)
    stmt = (
        select(Document)
        .options(selectinload(Document.uploader))
        .where(Document.version_group_id == doc.version_group_id)
        .order_by(Document.version.desc())
    )
    if current_user.rol == RolUsuario.alto:
        stmt = stmt.where(Document.archivado_en.is_(None))
    return (await db.execute(stmt)).scalars().all()


@router.post("/{doc_id}/versiones", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def subir_version(
    doc_id: UUID,
    tareas: BackgroundTasks,
    archivo: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Sube una versión nueva de un documento existente (mismo grupo, versión + 1)."""
    doc, project = await _get_visible_document(db, doc_id, current_user)
    if doc.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El documento está archivado")
    await _verificar_puede_subir(db, project, current_user)
    nueva = await _guardar_documento(db, project, current_user, archivo, doc.version_group_id)
    tareas.add_task(
        bus.publicar,
        Evento.de(TipoEvento.DOCUMENTO_VERSION, project, current_user, documento=nueva.filename, version=nueva.version),
    )
    return nueva


@router.post("/{doc_id}/archivar", response_model=DocumentRead)
async def archivar_documento(
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Borrado lógico de UNA versión: guarda la fecha de archivado. El archivo queda en disco."""
    doc, _ = await _get_visible_document(db, doc_id, current_user)
    if doc.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El documento ya está archivado")

    doc.archivado_en = func.now()                 # lo evalúa PostgreSQL, igual que created_at
    doc.updated_by = str(current_user.id)
    auditoria.registrar(db, current_user, auditoria.DOCUMENTO_ARCHIVAR, "documento", doc.id, doc.project_id,
                        {"archivado": [False, True]})
    await db.commit()
    return await _cargar_documento(db, doc.id)    # recarga: archivado_en pasó de expresión a valor real


@router.post("/{doc_id}/desarchivar", response_model=DocumentRead)
async def desarchivar_documento(
    doc_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Deshace el archivado de UNA versión. Respeta las mismas reglas que subir: el proyecto debe estar
    activo (ni cerrado ni archivado) y debe haber cupo de 15 archivos."""
    doc, project = await _get_visible_document(db, doc_id, current_user)
    if doc.archivado_en is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El documento no está archivado")
    if project.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está archivado")
    if project.status == EstadoProyecto.cerrado:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está cerrado")
    await _verificar_cupo(db, project)           # recuperar un archivo también ocupa un lugar de los 15

    doc.archivado_en = None
    doc.updated_by = str(current_user.id)
    auditoria.registrar(db, current_user, auditoria.DOCUMENTO_DESARCHIVAR, "documento", doc.id, doc.project_id,
                        {"archivado": [True, False]})
    await db.commit()
    return await _cargar_documento(db, doc.id)
