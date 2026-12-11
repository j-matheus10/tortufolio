"""Plantillas en blanco (RS-17). TI y DIT las administran; cualquier usuario con sesión las descarga."""
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.plantilla import Plantilla
from app.models.user import User
from app.routers.auth import get_current_user, politica_actual, require_role
from app.routers.proyectos import GESTORES
from app.schemas.plantilla import PlantillaRead
from app.services import auditoria, storage
from app.services.permisos import PoliticaAcceso

router = APIRouter(prefix="/plantillas", tags=["Plantillas"])

# La subida es un formulario (multipart), no un JSON, así que las reglas se declaran aquí.
# Se quitan los espacios de los extremos y después se mide el largo.
Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Descripcion = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


# --- Funciones auxiliares ---

async def _plantilla_o_404(db: AsyncSession, plantilla_id: UUID) -> Plantilla:
    plantilla = await db.get(Plantilla, plantilla_id)          # búsqueda por clave primaria
    if plantilla is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plantilla no encontrada")
    return plantilla


async def _listar(db: AsyncSession, *, archivadas: bool) -> list[Plantilla]:
    """Disponibles o archivadas, ordenadas por nombre sin distinguir mayúsculas."""
    filtro = Plantilla.archivado_en.is_not(None) if archivadas else Plantilla.archivado_en.is_(None)
    stmt = select(Plantilla).where(filtro).order_by(func.lower(Plantilla.nombre), Plantilla.id)
    return list((await db.execute(stmt)).scalars().all())


def _auditar(db: AsyncSession, user: User, accion: str, plantilla: Plantilla, cambios: dict) -> None:
    # project_id = None: una plantilla no pertenece a ningún proyecto.
    auditoria.registrar(db, user, accion, "plantilla", plantilla.id, None, cambios)


# --- Endpoints ---
# "/archivadas" no choca con otra ruta: no existe GET /{plantilla_id} a secas.

@router.post("", response_model=PlantillaRead, status_code=status.HTTP_201_CREATED)
async def subir_plantilla(
    nombre: Annotated[Nombre, Form()],
    archivo: UploadFile = File(...),
    descripcion: Annotated[Descripcion | None, Form()] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),     # el investigador recibe 403
):
    """Sube una plantilla. Mismos formatos y máximo de 10 MB que los documentos."""
    filename = storage.sanitize_filename(archivo.filename)
    if not filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo no tiene nombre")
    ext = storage.validar_extension(filename)                                   # 415
    ruta, tamano = await storage.guardar_archivo(archivo, "plantillas", ext)    # 413 / 400

    plantilla = Plantilla(
        nombre=nombre,
        descripcion=descripcion or None,      # "" o solo espacios se guarda como NULL
        filename=filename,
        file_path=ruta,
        file_type=ext,
        file_size=tamano,
        subida_por=current_user.id,
        updated_by=str(current_user.id),
    )
    db.add(plantilla)
    try:
        await db.flush()                      # ya existe plantilla.id para la auditoría
        _auditar(db, current_user, auditoria.PLANTILLA_SUBIR, plantilla,
                 {"nombre": [None, nombre], "filename": [None, filename]})
        await db.commit()
    except Exception:
        storage.borrar_archivo(ruta)          # si la BD falla no queda un archivo huérfano
        raise
    await db.refresh(plantilla)
    return plantilla


@router.get("", response_model=list[PlantillaRead])
async def listar_plantillas(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),            # cualquier rol, esté o no en un proyecto
):
    return await _listar(db, archivadas=False)


@router.get("/archivadas", response_model=list[PlantillaRead])
async def listar_archivadas(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    return await _listar(db, archivadas=True)


@router.get("/{plantilla_id}/descargar")
async def descargar_plantilla(
    plantilla_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    politica: PoliticaAcceso = Depends(politica_actual),
):
    plantilla = await _plantilla_o_404(db, plantilla_id)
    # Para quien su política no permite ver archivados (el investigador) una plantilla archivada "no existe".
    if plantilla.archivado_en is not None and not politica.ve_archivados():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plantilla no encontrada")
    ruta = storage.ruta_absoluta(plantilla.file_path)
    if not ruta.is_file():                    # la fila existe pero el archivo ya no está en disco
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El archivo no está disponible en el servidor")
    return FileResponse(ruta, media_type=storage.TIPOS_PERMITIDOS[plantilla.file_type], filename=plantilla.filename)


@router.post("/{plantilla_id}/archivar", response_model=PlantillaRead)
async def archivar_plantilla(
    plantilla_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    plantilla = await _plantilla_o_404(db, plantilla_id)
    if plantilla.archivado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La plantilla ya está archivada")
    plantilla.archivado_en = datetime.now(timezone.utc)
    plantilla.updated_by = str(current_user.id)
    _auditar(db, current_user, auditoria.PLANTILLA_ARCHIVAR, plantilla, {"archivado": [False, True]})
    await db.commit()
    await db.refresh(plantilla)
    return plantilla


@router.post("/{plantilla_id}/desarchivar", response_model=PlantillaRead)
async def desarchivar_plantilla(
    plantilla_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    plantilla = await _plantilla_o_404(db, plantilla_id)
    if plantilla.archivado_en is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="La plantilla no está archivada")
    plantilla.archivado_en = None
    plantilla.updated_by = str(current_user.id)
    _auditar(db, current_user, auditoria.PLANTILLA_DESARCHIVAR, plantilla, {"archivado": [True, False]})
    await db.commit()
    await db.refresh(plantilla)
    return plantilla
