"""Formulario de feedback (RS-15). Cualquier usuario con sesión envía; solo TI lee y marca como revisado."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencias import get_current_user, require_role
from app.core.enums import RolUsuario
from app.models.feedback import Feedback
from app.models.user import User
from app.schemas.feedback import FeedbackCreate, FeedbackDetalle, FeedbackRead

router = APIRouter(prefix="/feedback", tags=["Feedback"])

# Límite de envíos por usuario, para que nadie llene la tabla durante la demo pública.
MAX_ENVIOS = 5
VENTANA = timedelta(hours=1)


# --- Funciones auxiliares ---

def _detalle(feedback: Feedback, autor: User) -> FeedbackDetalle:
    """Une la fila de feedback con los datos de su autor, que viven en la tabla users (3FN: no se copian)."""
    return FeedbackDetalle(
        id=feedback.id,
        mensaje=feedback.mensaje,
        created_at=feedback.created_at,
        enviado_por=feedback.enviado_por,
        autor_nombre=autor.full_name,
        autor_email=autor.email,
        revisado_en=feedback.revisado_en,
        revisado_por=feedback.revisado_por,
    )


# --- Endpoints ---

@router.post("", response_model=FeedbackRead, status_code=status.HTTP_201_CREATED)
async def enviar_feedback(
    datos: FeedbackCreate,                                     # 422 si el mensaje no cumple las reglas
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),            # cualquier rol; 401 sin sesión
):
    # Bloquea la fila de ESTE usuario hasta el commit (SELECT ... FOR NO KEY UPDATE). Si llegan varios envíos
    # suyos a la vez, entran de a uno y cada uno cuenta lo que guardó el anterior; sin esto, todos contarían
    # antes de que alguno guardara y se saltarían el límite. Los demás usuarios no esperan.
    await db.execute(select(User.id).where(User.id == current_user.id).with_for_update(key_share=True))

    # Ventana móvil: cuenta lo enviado en los últimos 60 minutos. Se usa el reloj de PostgreSQL (func.now()),
    # el mismo que puso created_at.
    stmt = select(func.count()).select_from(Feedback).where(
        Feedback.enviado_por == current_user.id,
        Feedback.created_at > func.now() - VENTANA,
    )
    if (await db.execute(stmt)).scalar_one() >= MAX_ENVIOS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Alcanzaste el máximo de {MAX_ENVIOS} envíos por hora. Intenta más tarde.",
        )

    feedback = Feedback(mensaje=datos.mensaje, enviado_por=current_user.id, updated_by=str(current_user.id))
    db.add(feedback)
    await db.commit()
    await db.refresh(feedback)                                 # trae created_at, que lo puso la base
    return feedback


@router.get("", response_model=list[FeedbackDetalle])
async def listar_feedback(
    revisado: bool | None = None,                              # ?revisado=true / false; sin él, todos
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),   # solo TI; los demás reciben 403
):
    # Un solo JOIN trae cada mensaje con su autor (evita una consulta extra por fila).
    stmt = (
        select(Feedback, User)
        .join(User, User.id == Feedback.enviado_por)
        .order_by(Feedback.created_at.desc(), Feedback.id)     # del más nuevo al más antiguo
    )
    if revisado is not None:
        stmt = stmt.where(Feedback.revisado_en.is_not(None) if revisado else Feedback.revisado_en.is_(None))
    return [_detalle(feedback, autor) for feedback, autor in (await db.execute(stmt)).all()]


@router.post("/{feedback_id}/revisar", response_model=FeedbackDetalle)
async def revisar_feedback(
    feedback_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(RolUsuario.bajo)),
):
    """Marca como revisado. No se puede deshacer, y no se registra en la auditoría (la ve también la DIT)."""
    feedback = await db.get(Feedback, feedback_id)             # búsqueda por clave primaria
    if feedback is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback no encontrado")
    if feedback.revisado_en is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El feedback ya está revisado")
    feedback.revisado_en = datetime.now(timezone.utc)
    feedback.revisado_por = current_user.id
    feedback.updated_by = str(current_user.id)
    await db.commit()
    await db.refresh(feedback)
    return _detalle(feedback, await db.get(User, feedback.enviado_por))
