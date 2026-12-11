"""Envío en segundo plano de una newsletter."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.core.database import async_session
from app.core.enums import EstadoDestinatario
from app.models.newsletter import Newsletter, NewsletterDestinatario
from app.services import correo

# Ids de los envíos que se están mandando ahora. Vive en memoria: sirve porque la API corre en UN solo
# proceso. Si el servidor se reinicia queda vacío, y los "pendientes" se pueden reintentar.
en_curso: set[UUID] = set()


def marcar_en_curso(newsletter_id: UUID) -> None:
    """Anota que este envío se está mandando. Los routers usan esto en vez de tocar el conjunto."""
    en_curso.add(newsletter_id)


def esta_en_curso(newsletter_id: UUID) -> bool:
    return newsletter_id in en_curso


async def despachar(newsletter_id: UUID) -> None:
    """Manda los correos que aún no salieron. Corre DESPUÉS de responder al cliente, por eso abre su
    propia sesión (la de la petición ya se cerró). El router ya agregó el id a en_curso."""
    try:
        async with async_session() as db:
            envio = await db.get(Newsletter, newsletter_id)
            filas = (await db.execute(
                select(NewsletterDestinatario).where(
                    NewsletterDestinatario.newsletter_id == newsletter_id,
                    NewsletterDestinatario.estado != EstadoDestinatario.enviado.value,          # a quien ya le llegó no se le repite
                )
            )).scalars().all()

            for fila in filas:
                try:
                    # En un hilo aparte: mientras espera al servidor, la API sigue atendiendo.
                    await run_in_threadpool(correo.enviar, fila.email, envio.asunto, envio.cuerpo)
                except Exception as error:          # que uno falle no detiene a los demás
                    fila.estado = EstadoDestinatario.fallido.value
                    fila.error = str(error)[:500] or type(error).__name__
                else:
                    fila.estado = EstadoDestinatario.enviado.value
                    fila.error = None
                    fila.enviado_en = datetime.now(timezone.utc)
                await db.commit()                   # uno por uno: si se corta, queda guardado lo avanzado
    finally:
        en_curso.discard(newsletter_id)             # pase lo que pase, deja de estar "en curso"
