"""Cálculo del avance de la checklist (RS-14). Lo usan el router de metas y la línea de tiempo,
así la fórmula está escrita en un solo lugar."""
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.meta import Meta


def porcentaje(completadas: int, total: int) -> float | None:
    """Porcentaje con un decimal. Sin metas no hay porcentaje (y se evita dividir por cero)."""
    if total == 0:
        return None
    valor = round(100 * completadas / total, 1)
    # El redondeo nunca debe mostrar 100 si falta alguna (p. ej. 1999 de 2000 redondearía a 100.0).
    return min(valor, 99.9) if completadas < total else valor


async def avance_por_proyecto(db: AsyncSession, project_ids: list[UUID]) -> dict[UUID, float]:
    """Avance de MUCHOS proyectos con una sola consulta (evita una consulta por proyecto).
    Los proyectos sin metas vigentes no aparecen en el diccionario: .get() devuelve None."""
    stmt = (
        select(
            Meta.project_id,
            func.count(),                                   # total de metas del grupo
            func.count().filter(Meta.completada),           # COUNT(*) FILTER (WHERE completada)
        )
        .where(Meta.project_id.in_(project_ids), Meta.archivado_en.is_(None))   # las archivadas no cuentan
        .group_by(Meta.project_id)                          # una fila de resultado por proyecto
    )
    filas = await db.execute(stmt)
    return {project_id: porcentaje(hechas, total) for project_id, total, hechas in filas}
