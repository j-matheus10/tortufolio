"""Envío en segundo plano de una newsletter."""
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.core.database import async_session
from app.models.newsletter import Newsletter, NewsletterDestinatario
from app.services import correo

# Ids de los envíos que se están mandando ahora. Vive en memoria: sirve porque la API corre en UN solo
# proceso. Si el servidor se reinicia queda vacío, y los "pendientes" se pueden reintentar.
en_curso: set[UUID] = set()


async def despachar(newsletter_id: UUID) -> None:
    """Manda los correos que aún no salieron. Corre DESPUÉS de responder al cliente, por eso abre su
    propia sesión (la de la petición ya se cerró). El router ya agregó el id a en_curso."""
    try:
        async with async_session() as db:
            envio = await db.get(Newsletter, newsletter_id)
            filas = (await db.execute(
                select(NewsletterDestinatario).where(
                    NewsletterDestinatario.newsletter_id == newsletter_id,
                    NewsletterDestinatario.estado != "enviado",          # a quien ya le llegó no se le repite
                )
            )).scalars().all()

            for fila in filas:
                try:
                    # En un hilo aparte: mientras espera al servidor, la API sigue atendiendo.
                    await run_in_threadpool(correo.enviar, fila.email, envio.asunto, envio.cuerpo)
                except Exception as error:          # que uno falle no detiene a los demás
                    fila.estado = "fallido"
                    fila.error = str(error)[:500] or type(error).__name__
                else:
                    fila.estado = "enviado"
                    fila.error = None
                    fila.enviado_en = datetime.now(timezone.utc)
                await db.commit()                   # uno por uno: si se corta, queda guardado lo avanzado
    finally:
        en_curso.discard(newsletter_id)             # pase lo que pase, deja de estar "en curso"
