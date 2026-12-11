"""Guardado de cuentas nuevas con la unicidad del email garantizada por la base de datos.

El problema: antes de guardar, los endpoints preguntan "¿ya existe este email?". Pero si llegan DOS peticiones a la
vez con el mismo email, ambas preguntan antes de que la otra guarde, ambas ven "no existe" y ambas intentan
insertar. La primera gana; la segunda choca con la restricción única de la columna email y la base lanza un
IntegrityError, que sin manejar terminaba como un error 500.

La solución: la pregunta previa se mantiene (sirve para responder rápido y con claridad el caso normal), pero
quien manda es la base. Si el INSERT falla por email repetido, se responde el mismo 409 de siempre.
"""
from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User

MENSAJE_EMAIL_REPETIDO = "Ya existe un usuario con este email"
_UNIQUE_VIOLATION = "23505"          # código estándar de PostgreSQL para "restricción única violada"


def _es_email_repetido(error: IntegrityError) -> bool:
    """True solo si el error es la restricción única del email. Otros errores de integridad
    (por ejemplo un campo obligatorio vacío) NO deben disfrazarse de 'email repetido'."""
    original = error.orig
    causa = getattr(original, "__cause__", None) or original      # el error real de asyncpg viene en __cause__
    return (
        getattr(causa, "sqlstate", None) == _UNIQUE_VIOLATION
        and "email" in (getattr(causa, "constraint_name", None) or "")
    )


async def guardar_usuario_nuevo(db: AsyncSession, usuario: User) -> User:
    """Inserta la cuenta y devuelve el usuario ya recargado. 409 si el email ya existe."""
    db.add(usuario)
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()                  # la transacción quedó rota: hay que deshacerla antes de seguir
        if _es_email_repetido(error):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=MENSAJE_EMAIL_REPETIDO) from None
        raise                                # cualquier otro error de integridad sí es un problema real
    await db.refresh(usuario)
    return usuario
