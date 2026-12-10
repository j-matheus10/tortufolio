"""Dashboard "línea de tiempo" (RS-11). Solo LEE datos: no modifica nada, por eso no registra auditoría."""
from datetime import date, datetime, timezone
from uuid import UUID
from zoneinfo import ZoneInfo              # zonas horarias de la librería estándar

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.enums import EstadoDocumentacion, EstadoProyecto, RolUsuario
from app.models.auditoria import AuditoriaLog
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User
from app.routers.auth import get_current_user
from app.routers.proyectos import get_visible_project
from app.schemas.auditoria import AuditoriaRead
from app.schemas.dashboard import LineaDeTiempo, ProyectoLinea, TotalesLinea
from app.services.metas import avance_por_proyecto

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

ZONA_CHILE = ZoneInfo("America/Santiago")  # sabe cuándo hay horario de verano e invierno


# --- Reglas de negocio (funciones sin base de datos: fáciles de leer y de probar) ---

def hoy_chile(ahora: datetime | None = None) -> date:
    """Qué día es en Chile. El contenedor corre en UTC, así que date.today() ya diría "mañana" en la noche.
    'ahora' solo lo usan los tests para fijar un instante concreto."""
    ahora = ahora or datetime.now(timezone.utc)
    return ahora.astimezone(ZONA_CHILE).date()


def clasificar(estado: EstadoProyecto, inicio: date | None, hoy: date) -> str:
    """Decide la fase. Manda el estado y después la fecha de inicio:
       cerrado                       -> "pasado" (tenga las fechas que tenga)
       activo que empieza después    -> "futuro"
       cualquier otro activo         -> "actual" (incluye los sin fechas y los atrasados)"""
    if estado == EstadoProyecto.cerrado:
        return "pasado"
    if inicio is not None and inicio > hoy:     # '>' estricto: el que empieza HOY ya es actual
        return "futuro"
    return "actual"


def esta_atrasado(estado: EstadoProyecto, termino: date | None, hoy: date) -> bool:
    """Atrasado = sigue activo y su término fue ANTES de hoy (el día del término todavía está a tiempo)."""
    return estado == EstadoProyecto.activo and termino is not None and termino < hoy


def _clave_orden(fecha: date | None, descendente: bool, proyecto: ProyectoLinea) -> tuple:
    """Clave para sorted(). Python compara las tuplas elemento por elemento:
       1) los sin fecha al final (False va antes que True)
       2) la fecha convertida a número de días; con signo negativo se invierte el orden
       3) nombre e id para desempatar, así el orden es siempre el mismo"""
    numero = 0 if fecha is None else fecha.toordinal()
    return (fecha is None, -numero if descendente else numero, proyecto.name.lower(), str(proyecto.id))


# --- Endpoints ---

@router.get("/timeline", response_model=LineaDeTiempo)
async def linea_de_tiempo(
    # La variable se llama 'estado' para no tapar el 'status' importado de FastAPI; en la URL es ?status=
    estado: EstadoProyecto | None = Query(default=None, alias="status"),
    estado_documentacion: EstadoDocumentacion | None = Query(default=None),
    desde: date | None = Query(default=None, description="Proyectos cuyo período llegue hasta este día o después"),
    hasta: date | None = Query(default=None, description="Proyectos cuyo período empiece este día o antes"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),          # cualquier rol logueado
):
    """Proyectos no archivados agrupados en pasado, actual y futuro."""
    if desde and hasta and hasta < desde:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="hasta no puede ser anterior a desde"
        )
    hoy = hoy_chile()          # se calcula UNA vez: toda la respuesta usa el mismo "hoy"

    stmt = select(Project).where(Project.archivado_en.is_(None))      # los archivados nunca aparecen
    if current_user.rol == RolUsuario.alto:
        # Misma regla que GET /proyectos: sus proyectos, esté activo o retirado en ellos.
        stmt = stmt.join(ProjectMember, ProjectMember.project_id == Project.id).where(
            ProjectMember.user_id == current_user.id
        )
    if estado:
        stmt = stmt.where(Project.status == estado)
    if estado_documentacion:
        stmt = stmt.where(Project.estado_documentacion == estado_documentacion)

    # Rango de fechas: entra todo proyecto cuyo período SE CRUCE con [desde, hasta].
    # Una fecha vacía cuenta como "abierta", por eso cada condición acepta NULL.
    if desde:
        llega = or_(Project.end_date.is_(None), Project.end_date >= desde)
        if desde <= hoy:
            # Un atrasado sigue vigente hasta hoy, aunque su end_date sea anterior a 'desde'.
            llega = or_(llega, and_(Project.status == EstadoProyecto.activo, Project.end_date < hoy))
        stmt = stmt.where(llega)
    if hasta:
        stmt = stmt.where(or_(Project.start_date.is_(None), Project.start_date <= hasta))

    proyectos = (await db.execute(stmt)).scalars().all()      # UNA sola consulta, sin importar cuántos sean
    # Segunda y última consulta: el avance de todos esos proyectos a la vez (RS-14).
    avances = await avance_por_proyecto(db, [p.id for p in proyectos])

    fases: dict[str, list[ProyectoLinea]] = {"pasado": [], "actual": [], "futuro": []}
    for p in proyectos:
        fases[clasificar(p.status, p.start_date, hoy)].append(
            ProyectoLinea(
                id=p.id,
                name=p.name,
                start_date=p.start_date,
                end_date=p.end_date,
                status=p.status,
                estado_documentacion=p.estado_documentacion,
                atrasado=esta_atrasado(p.status, p.end_date, hoy),
                porcentaje_avance=avances.get(p.id),     # .get: None si no tiene metas
            )
        )

    # Orden de cada grupo: lo más relevante primero.
    fases["pasado"].sort(key=lambda p: _clave_orden(p.end_date, True, p))      # terminado más recientemente
    fases["actual"].sort(key=lambda p: _clave_orden(p.end_date, False, p))     # vence antes (atrasados arriba)
    fases["futuro"].sort(key=lambda p: _clave_orden(p.start_date, False, p))   # empieza antes

    # **fases reparte el diccionario como pasado=..., actual=..., futuro=...
    return LineaDeTiempo(**fases, totales=TotalesLinea(**{fase: len(lista) for fase, lista in fases.items()}))


@router.get("/timeline/{project_id}/historial", response_model=list[AuditoriaRead])
async def historial_de_proyecto(
    project_id: UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Eventos de UN proyecto, del más reciente al más antiguo. A diferencia de /auditoria, aquí también entra
    el investigador, pero solo en proyectos que puede ver (activo o retirado, ve todo el historial)."""
    # Es la barrera de permisos: lanza 404 si no existe o no lo puede ver. Va ANTES de leer el historial.
    await get_visible_project(db, project_id, current_user)

    stmt = (
        select(AuditoriaLog)
        .where(AuditoriaLog.project_id == project_id)             # columna ya indexada
        .order_by(AuditoriaLog.created_at.desc(), AuditoriaLog.id.desc())   # id desempata entre páginas
        .offset(skip)
        .limit(limit)
    )
    return (await db.execute(stmt)).scalars().all()
