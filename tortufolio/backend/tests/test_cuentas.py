"""Tests de services/cuentas.py: dos peticiones simultáneas con el mismo email no deben terminar en 500.

La carrera se fuerza SIN depender del azar: se frena a la primera petición justo antes de guardar, hasta que la
segunda también haya pasado la pregunta '¿ya existe este email?'. Así las dos creen que el email está libre y es
la base de datos quien decide, que es exactamente el caso que antes terminaba en 500."""
import asyncio

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.database import async_session
from app.core.enums import Facultad, RolUsuario
from app.models import User
from app.routers import auth, usuarios
from app.services.cuentas import MENSAJE_EMAIL_REPETIDO, guardar_usuario_nuevo
from tests.test_auth import registro
from tests.test_usuarios import NUEVO


def _forzar_carrera(monkeypatch, modulo):
    """Hace que la primera petición espere (justo antes de guardar) a que llegue la segunda."""
    original = modulo.guardar_usuario_nuevo
    llegadas, ambas = [], asyncio.Event()

    async def con_espera(db, usuario):
        llegadas.append(1)
        if len(llegadas) < 2:
            await ambas.wait()               # la primera espera: la segunda ya pasó su revisión previa
        else:
            ambas.set()
        return await original(db, usuario)

    monkeypatch.setattr(modulo, "guardar_usuario_nuevo", con_espera)


async def test_dos_registros_simultaneos_con_el_mismo_email_dan_201_y_409(client, monkeypatch):
    _forzar_carrera(monkeypatch, auth)
    respuestas = await asyncio.gather(
        client.post("/auth/register", json=registro()),
        client.post("/auth/register", json=registro(full_name="Otra Ana")),
    )
    assert sorted(r.status_code for r in respuestas) == [201, 409]
    assert {r.json()["detail"] for r in respuestas if r.status_code == 409} == {MENSAJE_EMAIL_REPETIDO}


async def test_dos_altas_simultaneas_de_ti_con_el_mismo_email_dan_201_y_409(client, escenario, monkeypatch):
    _forzar_carrera(monkeypatch, usuarios)
    respuestas = await asyncio.gather(
        client.post("/usuarios", json=NUEVO, headers=escenario.ti.headers),
        client.post("/usuarios", json=NUEVO, headers=escenario.ti.headers),
    )
    assert sorted(r.status_code for r in respuestas) == [201, 409]


async def test_la_carrera_deja_una_sola_cuenta(client, monkeypatch):
    _forzar_carrera(monkeypatch, auth)
    await asyncio.gather(client.post("/auth/register", json=registro()), client.post("/auth/register", json=registro()))
    async with async_session() as db:
        from sqlalchemy import func, select
        assert (await db.execute(select(func.count()).select_from(User).where(User.email == "ana@uahurtado.cl"))).scalar_one() == 1


async def test_guardar_usuario_nuevo_con_email_repetido_es_409(client):
    assert (await client.post("/auth/register", json=registro())).status_code == 201
    from fastapi import HTTPException
    async with async_session() as db:
        repetido = User(email="ana@uahurtado.cl", hashed_password="x", full_name="otra",
                        facultad=Facultad.ingenieria, rol=RolUsuario.alto)
        with pytest.raises(HTTPException) as error:
            await guardar_usuario_nuevo(db, repetido)
        assert error.value.status_code == 409 and error.value.detail == MENSAJE_EMAIL_REPETIDO


async def test_otro_error_de_integridad_no_se_disfraza_de_email_repetido():
    """Un campo obligatorio vacío es un problema real: debe seguir siendo un error, no un 409 engañoso."""
    async with async_session() as db:
        sin_nombre = User(email="sin-nombre@uahurtado.cl", hashed_password="x", full_name=None,
                          facultad=Facultad.ingenieria, rol=RolUsuario.alto)
        with pytest.raises(IntegrityError):
            await guardar_usuario_nuevo(db, sin_nombre)


async def test_guardar_usuario_nuevo_devuelve_la_cuenta_ya_recargada(client):
    async with async_session() as db:
        nuevo = User(email="ok@uahurtado.cl", hashed_password="x", full_name="ok",
                     facultad=Facultad.ingenieria, rol=RolUsuario.alto)
        guardado = await guardar_usuario_nuevo(db, nuevo)
        assert guardado is nuevo and guardado.id is not None and guardado.created_at is not None


# --- Cómo se reconoce el error de "email repetido" (unitario, con errores simulados) ---

def _error_de_integridad(sqlstate, constraint):
    """Un IntegrityError como el que arma SQLAlchemy: el error real de asyncpg viaja en orig.__cause__."""
    causa = Exception("error simulado de asyncpg")      # __cause__ debe ser una excepción de verdad
    causa.sqlstate, causa.constraint_name = sqlstate, constraint
    original = Exception("fallo simulado")
    original.__cause__ = causa
    return IntegrityError("INSERT ...", {}, original)


@pytest.mark.parametrize("sqlstate, restriccion, esperado", [
    ("23505", "ix_users_email", True),          # única + del email: el único caso que es un 409
    ("23505", "ix_users_otra_cosa", False),     # única, pero de otra columna
    ("23502", "ix_users_email", False),         # otro tipo de violación (campo obligatorio vacío)
    ("23505", None, False),                     # sin nombre de restricción
])
def test_solo_la_restriccion_unica_del_email_cuenta_como_email_repetido(sqlstate, restriccion, esperado):
    from app.services.cuentas import _es_email_repetido
    assert _es_email_repetido(_error_de_integridad(sqlstate, restriccion)) is esperado


async def test_la_sesion_sigue_siendo_usable_despues_del_409(client):
    """Tras el fallo se hace rollback: sin eso la sesión queda rota y la siguiente consulta también falla."""
    from fastapi import HTTPException
    from sqlalchemy import text
    assert (await client.post("/auth/register", json=registro())).status_code == 201
    async with async_session() as db:
        repetido = User(email="ana@uahurtado.cl", hashed_password="x", full_name="otra",
                        facultad=Facultad.ingenieria, rol=RolUsuario.alto)
        with pytest.raises(HTTPException):
            await guardar_usuario_nuevo(db, repetido)
        assert (await db.execute(text("SELECT 1"))).scalar_one() == 1
