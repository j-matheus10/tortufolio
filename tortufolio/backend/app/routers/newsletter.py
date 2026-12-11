"""Newsletter (RS-06, RS-07, RS-08). Solo TI y DIT."""
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.dependencias import GESTORES, require_role
from app.core.enums import EstadoDestinatario, RolUsuario
from app.models.newsletter import Newsletter, NewsletterDestinatario
from app.models.user import User
from app.schemas.newsletter import (DestinatarioPrevio, DestinatarioResultado, NewsletterCreate,
                                    NewsletterDetalle, NewsletterResumen)
from app.services import newsletter as envios

router = APIRouter(prefix="/newsletters", tags=["Newsletter"])


# --- Funciones auxiliares ---

async def _destinatarios(db: AsyncSession, incluir_dit: bool) -> list[User]:
    """Investigadores activos y, si se pide, todo el nivel medio. TI no se incluye."""
    roles = [RolUsuario.alto] + ([RolUsuario.medio] if incluir_dit else [])
    stmt = select(User).where(User.is_active.is_(True), User.rol.in_(roles)).order_by(User.full_name, User.id)
    return list((await db.execute(stmt)).scalars().all())


def _resumen(envio: Newsletter, conteo: dict[str, int]) -> dict:
    """Campos de NewsletterResumen. 'conteo' es {estado: cantidad}."""
    return {
        "id": envio.id, "asunto": envio.asunto, "incluir_dit": envio.incluir_dit,
        "enviado_por": envio.enviado_por, "created_at": envio.created_at,
        "total": sum(conteo.values()),
        "enviados": conteo.get(EstadoDestinatario.enviado.value, 0),
        "fallidos": conteo.get(EstadoDestinatario.fallido.value, 0),
        "pendientes": conteo.get(EstadoDestinatario.pendiente.value, 0),
        "en_curso": envios.esta_en_curso(envio.id),
    }


async def _detalle(db: AsyncSession, newsletter_id: UUID) -> NewsletterDetalle:
    envio = await db.get(Newsletter, newsletter_id)
    if envio is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Envío no encontrado")
    stmt = (
        select(NewsletterDestinatario)
        .options(selectinload(NewsletterDestinatario.user))      # trae los usuarios de una vez
        .where(NewsletterDestinatario.newsletter_id == newsletter_id)
        .order_by(NewsletterDestinatario.email)
    )
    filas = (await db.execute(stmt)).scalars().all()
    conteo: dict[str, int] = {}
    for fila in filas:
        conteo[fila.estado] = conteo.get(fila.estado, 0) + 1
    return NewsletterDetalle(
        **_resumen(envio, conteo),
        cuerpo=envio.cuerpo,
        destinatarios=[
            DestinatarioResultado(user_id=f.user_id, nombre=f.user.full_name, email=f.email,
                                  estado=f.estado, error=f.error, enviado_en=f.enviado_en)
            for f in filas
        ],
    )


# --- Endpoints ---
# "/destinatarios" va ANTES de "/{newsletter_id}", o FastAPI intentaría leerlo como un UUID.

@router.get("/destinatarios", response_model=list[DestinatarioPrevio])
async def vista_previa(
    incluir_dit: bool = False,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """A quiénes les llegaría, sin enviar nada."""
    return [DestinatarioPrevio(user_id=u.id, nombre=u.full_name, email=u.email, rol=u.rol)
            for u in await _destinatarios(db, incluir_dit)]


@router.post("", response_model=NewsletterDetalle, status_code=status.HTTP_202_ACCEPTED)
async def enviar_newsletter(
    data: NewsletterCreate,
    tareas: BackgroundTasks,                                     # FastAPI las ejecuta tras responder
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Paso 5 de RS-08. Responde 202 ("aceptado") con todos en pendiente y envía después."""
    usuarios = await _destinatarios(db, data.incluir_dit)
    if not usuarios:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No hay destinatarios")

    envio = Newsletter(**data.model_dump(), enviado_por=current_user.id, updated_by=str(current_user.id))
    db.add(envio)
    await db.flush()                                             # ya existe envio.id
    db.add_all(NewsletterDestinatario(newsletter_id=envio.id, user_id=u.id, email=u.email) for u in usuarios)
    await db.commit()                                            # primero se guarda, después se envía

    envios.marcar_en_curso(envio.id)
    tareas.add_task(envios.despachar, envio.id)
    return await _detalle(db, envio.id)


@router.get("", response_model=list[NewsletterResumen])
async def historial(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Envíos del más reciente al más antiguo, con sus totales (dos consultas, sin importar cuántos haya)."""
    lista = (await db.execute(select(Newsletter).order_by(Newsletter.created_at.desc()))).scalars().all()
    filas = await db.execute(
        select(NewsletterDestinatario.newsletter_id, NewsletterDestinatario.estado, func.count())
        .group_by(NewsletterDestinatario.newsletter_id, NewsletterDestinatario.estado)
    )
    conteos: dict[UUID, dict[str, int]] = {}
    for newsletter_id, estado, cantidad in filas:
        conteos.setdefault(newsletter_id, {})[estado] = cantidad
    return [NewsletterResumen(**_resumen(n, conteos.get(n.id, {}))) for n in lista]


@router.get("/{newsletter_id}", response_model=NewsletterDetalle)
async def ver_envio(
    newsletter_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    return await _detalle(db, newsletter_id)


@router.post("/{newsletter_id}/reintentar", response_model=NewsletterDetalle, status_code=status.HTTP_202_ACCEPTED)
async def reintentar(
    newsletter_id: UUID,
    tareas: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_role(*GESTORES)),
):
    """Reenvía solo a quienes quedaron fallidos o pendientes."""
    detalle = await _detalle(db, newsletter_id)                  # 404 si no existe
    # Entre este 'if' y el 'add' no hay ningún await: dos clics seguidos no pueden pasar ambos.
    if envios.esta_en_curso(newsletter_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El envío sigue en curso")
    if detalle.enviados == detalle.total:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ya se envió a todos")
    envios.marcar_en_curso(newsletter_id)
    tareas.add_task(envios.despachar, newsletter_id)
    detalle.en_curso = True
    return detalle
