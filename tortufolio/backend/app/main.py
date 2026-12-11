from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.routers.auth import router as auth_router
from app.routers.proyectos import router as proyectos_router
from app.core.database import get_db
from app.routers.miembros import router as miembros_router
from app.routers.usuarios import router as usuarios_router
from app.routers.auditoria import router as auditoria_router
from app.routers.dashboard import router as dashboard_router
from app.routers.metas import router as metas_router, router_proyecto as metas_proyecto_router
from app.routers.plantillas import router as plantillas_router
from app.routers.newsletter import router as newsletter_router
from app.routers.feedback import router as feedback_router
from app.routers.documentos import router as documentos_router, router_proyecto as documentos_proyecto_router
from app.services.eventos import registrar_observadores


app = FastAPI(
    title="TortuFolio API",
    description="API de gestión documental para la DIT — UAH",
    version="0.1.0",
)
app.include_router(auth_router)
app.include_router(proyectos_router)
app.include_router(miembros_router)
app.include_router(usuarios_router)
app.include_router(documentos_proyecto_router)
app.include_router(documentos_router)
app.include_router(auditoria_router)
app.include_router(dashboard_router)
app.include_router(metas_proyecto_router)
app.include_router(metas_router)
app.include_router(plantillas_router)
app.include_router(newsletter_router)
app.include_router(feedback_router)

registrar_observadores()   # Observer: suscribe los avisos por correo a los eventos de proyectos y documentos

@app.get("/")
async def root():
    return {"status": "ok", "app": "TortuFolio"}


@app.get("/health/db")
async def health_db(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("SELECT 1"))
    result.scalar()
    return {"db": "connected"}
