import secrets                                        # aleatorios seguros para contraseñas (random NO sirve)
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencias import require_role
from app.core.enums import Facultad, RolUsuario
from app.core.security import hash_password
from app.models.user import User
from app.schemas.user import ClaveTemporal, UserCreate, UserRead, UserUpdate
from app.services.cuentas import MENSAJE_EMAIL_REPETIDO, guardar_usuario_nuevo
from app.services.usuario_factory import fabrica_para

router = APIRouter(prefix="/usuarios", tags=["Usuarios"])

# Todo este router es solo para TI (rol bajo): cada endpoint lo exige con require_role(RolUsuario.bajo).
# Como quien actúa es siempre un bajo activo y no puede cambiarse el rol ni desactivarse a sí mismo,
# el sistema nunca se queda sin ningún usuario bajo activo.

# Contraseña temporal: sin 0/O ni 1/l/I, porque se dicta o se copia a mano.
ALFABETO_TEMPORAL = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LARGO_TEMPORAL = 12


# --- Funciones auxiliares ---

async def _get_user_or_404(db: AsyncSession, user_id: UUID) -> User:
    user = await db.get(User, user_id)                   # búsqueda por clave primaria
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    return user


# --- Endpoints ---

@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def crear_usuario(
    data: UserCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Crea una cuenta con el rol indicado (medio, bajo o alto)."""
    result = await db.execute(select(User).where(User.email == data.email))
    if result.scalar_one_or_none() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MENSAJE_EMAIL_REPETIDO)

    # fabrica_para elige la fábrica según el rol pedido; updated_by deja constancia de quién creó la cuenta.
    user = fabrica_para(data.rol).crear(
        email=data.email,
        password=data.password,
        full_name=data.full_name,
        facultad=data.facultad,
        updated_by=str(current_user.id),
    )
    return await guardar_usuario_nuevo(db, user)


@router.get("", response_model=list[UserRead])
async def listar_usuarios(
    rol: RolUsuario | None = None,                       # filtros opcionales: /usuarios?rol=alto&is_active=true
    facultad: Facultad | None = None,
    is_active: bool | None = None,
    skip: int = Query(0, ge=0),                          # cuántos saltar (para paginar)
    limit: int = Query(50, ge=1, le=200),                # cuántos devolver, máximo 200
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Lista usuarios con filtros y paginación."""
    stmt = select(User).order_by(User.full_name)
    if rol is not None:
        stmt = stmt.where(User.rol == rol)
    if facultad is not None:
        stmt = stmt.where(User.facultad == facultad)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    result = await db.execute(stmt.offset(skip).limit(limit))
    return result.scalars().all()


@router.get("/{user_id}", response_model=UserRead)
async def obtener_usuario(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    return await _get_user_or_404(db, user_id)


@router.patch("/{user_id}", response_model=UserRead)
async def editar_usuario(
    user_id: UUID,
    data: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Edita nombre, facultad o rol. Solo se aplican los campos enviados."""
    user = await _get_user_or_404(db, user_id)
    changes = data.model_dump(exclude_unset=True)

    nuevo_rol = changes.get("rol")
    if nuevo_rol is not None and nuevo_rol != user.rol:
        if user.id == current_user.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No puedes cambiar tu propio rol")

    for field, value in changes.items():
        setattr(user, field, value)
    user.updated_by = str(current_user.id)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/{user_id}/desactivar", response_model=UserRead)
async def desactivar_usuario(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Desactiva la cuenta (borrado lógico). Su token deja de servir de inmediato."""
    user = await _get_user_or_404(db, user_id)
    if user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No puedes desactivarte a ti mismo")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El usuario ya está desactivado")

    user.is_active = False
    user.updated_by = str(current_user.id)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/{user_id}/reactivar", response_model=UserRead)
async def reactivar_usuario(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Reactiva una cuenta desactivada."""
    user = await _get_user_or_404(db, user_id)
    if user.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El usuario ya está activo")

    user.is_active = True
    user.updated_by = str(current_user.id)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/{user_id}/desbloquear", response_model=UserRead)
async def desbloquear_usuario(
    user_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Emergencia: quita el bloqueo por intentos fallidos y deja el contador en cero.
    No falla si la cuenta no estaba bloqueada: también sirve para limpiar intentos acumulados."""
    user = await _get_user_or_404(db, user_id)

    user.intentos_fallidos = 0
    user.bloqueado_hasta = None
    user.updated_by = str(current_user.id)
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/{user_id}/clave-temporal", response_model=ClaveTemporal)
async def asignar_clave_temporal(
    user_id: UUID,
    response: Response,                                   # para agregar una cabecera a la respuesta
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Para quien olvidó su contraseña: genera una nueva, la devuelve UNA vez y desbloquea la cuenta.
    Cambiarla después es voluntario (POST /auth/cambiar-password)."""
    user = await _get_user_or_404(db, user_id)
    if user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Para cambiar tu propia contraseña usa Mi cuenta")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El usuario está desactivado")

    clave = "".join(secrets.choice(ALFABETO_TEMPORAL) for _ in range(LARGO_TEMPORAL))
    user.hashed_password = hash_password(clave)           # en la base solo queda el hash
    user.intentos_fallidos = 0                            # quien la olvidó suele haber quedado bloqueado
    user.bloqueado_hasta = None
    user.updated_by = str(current_user.id)
    await db.commit()

    response.headers["Cache-Control"] = "no-store"        # que ningún navegador ni intermediario la guarde
    return ClaveTemporal(password=clave)
