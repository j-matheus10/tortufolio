"""Tests del Strategy de permisos (services/permisos.py): una política por rol que responde las cuatro preguntas
(proyectos visibles, archivados, miembros retirados, puede subir).

Aquí se prueban las políticas por separado, con el escenario de siempre (ti, dit, a activo, b retirado, c ajeno).
Que los endpoints las usen bien ya lo comprueban los tests de cada router (test_documentos, test_proyectos...)."""
import uuid

import pytest
from sqlalchemy import select

from app.core.database import async_session
from app.core.enums import RolUsuario
from app.models import Project, User
from app.core.dependencias import politica_actual
from app.services.permisos import (
    PoliticaDIT,
    PoliticaGestion,
    PoliticaInvestigador,
    PoliticaTI,
    politica_para,
)


async def _usuario(u) -> User:
    async with async_session() as db:
        return (await db.execute(select(User).where(User.id == u.id))).scalar_one()


async def _proyecto(pid: str) -> Project:
    async with async_session() as db:
        return (await db.execute(select(Project).where(Project.id == uuid.UUID(pid)))).scalar_one()


async def _ve_proyecto(politica, escenario, quien) -> bool:
    """¿El proyecto del escenario aparece entre los visibles para este usuario según la política?"""
    usuario = await _usuario(quien)
    consulta = politica.filtrar_proyectos(select(Project), usuario)
    async with async_session() as db:
        return uuid.UUID(escenario.pid) in {p.id for p in (await db.execute(consulta)).scalars().all()}


# --- Qué política corresponde a cada rol ---

@pytest.mark.parametrize("rol, clase", [
    (RolUsuario.bajo, PoliticaTI),
    (RolUsuario.medio, PoliticaDIT),
    (RolUsuario.alto, PoliticaInvestigador),
])
def test_cada_rol_tiene_su_politica(rol, clase):
    politica = politica_para(rol)
    assert type(politica) is clase
    assert politica.rol == rol


def test_ti_y_dit_comparten_la_base_de_gestion_y_el_investigador_no():
    assert isinstance(politica_para(RolUsuario.bajo), PoliticaGestion)
    assert isinstance(politica_para(RolUsuario.medio), PoliticaGestion)
    assert not isinstance(politica_para(RolUsuario.alto), PoliticaGestion)


async def test_la_dependencia_entrega_la_politica_del_rol_del_usuario(escenario):
    for rol, quien in ((RolUsuario.bajo, escenario.ti), (RolUsuario.medio, escenario.dit), (RolUsuario.alto, escenario.a)):
        assert politica_actual(await _usuario(quien)) is politica_para(rol)


# --- Archivados y miembros retirados ---

@pytest.mark.parametrize("rol, ve", [(RolUsuario.bajo, True), (RolUsuario.medio, True), (RolUsuario.alto, False)])
def test_quien_ve_archivados_y_miembros_retirados(rol, ve):
    politica = politica_para(rol)
    assert politica.ve_archivados() is ve
    assert politica.ve_miembros_retirados() is ve


# --- Proyectos visibles ---

@pytest.mark.parametrize("rol", [RolUsuario.bajo, RolUsuario.medio])
async def test_los_gestores_ven_los_proyectos_sin_restriccion(escenario, rol):
    quien = escenario.ti if rol == RolUsuario.bajo else escenario.dit
    assert await _ve_proyecto(politica_para(rol), escenario, quien)


async def test_el_investigador_activo_ve_su_proyecto(escenario):
    assert await _ve_proyecto(politica_para(RolUsuario.alto), escenario, escenario.a)


async def test_el_investigador_retirado_sigue_viendo_el_proyecto(escenario):
    assert await _ve_proyecto(politica_para(RolUsuario.alto), escenario, escenario.b)


async def test_el_investigador_ajeno_no_ve_el_proyecto(escenario):
    assert not await _ve_proyecto(politica_para(RolUsuario.alto), escenario, escenario.c)


# --- Quién puede subir ---

@pytest.mark.parametrize("rol", [RolUsuario.bajo, RolUsuario.medio])
async def test_los_gestores_pueden_subir(escenario, rol):
    quien = escenario.ti if rol == RolUsuario.bajo else escenario.dit
    async with async_session() as db:
        assert await politica_para(rol).puede_subir(db, await _proyecto(escenario.pid), await _usuario(quien))


@pytest.mark.parametrize("quien, puede", [("a", True), ("b", False), ("c", False)])
async def test_el_investigador_solo_sube_si_participa_activamente(escenario, quien, puede):
    """a: activo → sí. b: retirado → no. c: ajeno → no."""
    async with async_session() as db:
        resultado = await politica_para(RolUsuario.alto).puede_subir(
            db, await _proyecto(escenario.pid), await _usuario(getattr(escenario, quien))
        )
    assert resultado is puede


async def test_el_investigador_retirado_recibe_403_pero_el_activo_sube(client, escenario):
    """Lo mismo de arriba, pero a través del endpoint real."""
    from tests.helpers import pdf, subir

    assert (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.a.headers)).status_code == 201
    r = await subir(client, escenario.pid, "b.pdf", pdf(), escenario.b.headers)
    assert r.status_code == 403 and "Ya no participas" in r.json()["detail"]


async def test_ser_miembro_activo_de_otro_proyecto_no_permite_subir_en_este(client, escenario):
    """a participa en el proyecto del escenario, pero no en este otro: ahí no puede subir."""
    r = await client.post("/proyectos", json={"name": "Proyecto ajeno a a"}, headers=escenario.dit.headers)
    assert r.status_code == 201, r.text
    otro = r.json()["id"]
    async with async_session() as db:
        assert not await politica_para(RolUsuario.alto).puede_subir(db, await _proyecto(otro), await _usuario(escenario.a))
