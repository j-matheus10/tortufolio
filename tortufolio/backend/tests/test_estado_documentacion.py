"""Tests de RS-16: estado manual de la documentación de un proyecto (PUT /proyectos/{id}/estado-documentacion)."""
import uuid
from unittest import mock

import pytest
from sqlalchemy import select

from app.core.database import async_session
from app.models import AuditoriaLog, Project

ESTADOS = ["sin_iniciar", "en_progreso", "en_revision", "aprobada"]


def _url(pid) -> str:
    return f"/proyectos/{pid}/estado-documentacion"


async def _poner(client, pid, estado, headers):
    return await client.put(_url(pid), json={"estado": estado}, headers=headers)


async def _auditoria() -> list[AuditoriaLog]:
    async with async_session() as db:
        stmt = select(AuditoriaLog).where(AuditoriaLog.accion == "proyecto.estado_documentacion").order_by(AuditoriaLog.created_at)
        return list((await db.execute(stmt)).scalars().all())


async def _fila(pid) -> Project:
    async with async_session() as db:
        return (await db.execute(select(Project).where(Project.id == uuid.UUID(pid)))).scalar_one()


# =====================================================================================
# Valor inicial
# =====================================================================================

async def test_proyecto_nuevo_nace_sin_iniciar(client, escenario):
    r = await client.post("/proyectos", json={"name": "Nuevo"}, headers=escenario.dit.headers)
    assert r.status_code == 201 and r.json()["estado_documentacion"] == "sin_iniciar"
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.dit.headers)).json()["estado_documentacion"] == "sin_iniciar"


async def test_el_cliente_no_puede_fijar_el_estado_al_crear_ni_al_editar(client, escenario):
    h = escenario.dit.headers
    r = await client.post("/proyectos", json={"name": "X", "estado_documentacion": "aprobada"}, headers=h)
    assert r.json()["estado_documentacion"] == "sin_iniciar"          # el schema de creación lo ignora
    r = await client.patch(f"/proyectos/{escenario.pid}", json={"estado_documentacion": "aprobada", "name": "Y"}, headers=h)
    assert r.status_code == 200 and r.json()["estado_documentacion"] == "sin_iniciar"   # y el PATCH también


# =====================================================================================
# Cambiar el estado
# =====================================================================================

@pytest.mark.parametrize("estado", ESTADOS[1:])
@pytest.mark.parametrize("quien", ["dit", "ti"])
async def test_gestores_pueden_fijar_cualquier_estado(client, escenario, quien, estado):
    r = await _poner(client, escenario.pid, estado, getattr(escenario, quien).headers)
    assert r.status_code == 200, r.text
    assert r.json()["estado_documentacion"] == estado and r.json()["id"] == escenario.pid
    # persiste, y el investigador del proyecto lo ve
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.a.headers)).json()["estado_documentacion"] == estado
    assert (await _fila(escenario.pid)).estado_documentacion.value == estado


async def test_transiciones_son_libres_en_cualquier_direccion(client, escenario):
    h = escenario.dit.headers
    for estado in ["aprobada", "sin_iniciar", "en_revision", "en_progreso", "aprobada", "en_progreso"]:
        r = await _poner(client, escenario.pid, estado, h)
        assert r.status_code == 200 and r.json()["estado_documentacion"] == estado, estado


async def test_aparece_en_la_lista_de_proyectos(client, escenario):
    await _poner(client, escenario.pid, "en_revision", escenario.dit.headers)
    for quien in (escenario.dit, escenario.a):
        lista = (await client.get("/proyectos", headers=quien.headers)).json()
        assert [p["estado_documentacion"] for p in lista if p["id"] == escenario.pid] == ["en_revision"]


async def test_el_cambio_deja_registrado_quien_lo_hizo(client, escenario):
    await _poner(client, escenario.pid, "en_progreso", escenario.ti.headers)
    assert (await _fila(escenario.pid)).updated_by == str(escenario.ti.id)


async def test_no_modifica_otros_datos_del_proyecto(client, escenario):
    antes = (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.dit.headers)).json()
    despues = (await _poner(client, escenario.pid, "aprobada", escenario.dit.headers)).json()
    for campo in ("name", "description", "status", "start_date", "end_date", "archivado_en", "owner_id"):
        assert despues[campo] == antes[campo], campo


# =====================================================================================
# Mismo estado: no es un cambio
# =====================================================================================

async def test_repetir_el_mismo_estado_responde_200_sin_registrar_ni_tocar(client, escenario):
    await _poner(client, escenario.pid, "en_progreso", escenario.dit.headers)
    base = len(await _auditoria())
    r = await _poner(client, escenario.pid, "en_progreso", escenario.ti.headers)       # otro usuario repite
    assert r.status_code == 200 and r.json()["estado_documentacion"] == "en_progreso"
    assert len(await _auditoria()) == base
    assert (await _fila(escenario.pid)).updated_by == str(escenario.dit.id)            # no se pisó quién lo cambió
    # el valor inicial tampoco cuenta como cambio
    r = await _poner(client, escenario.pid, "sin_iniciar", escenario.dit.headers)
    assert r.status_code == 200 and len(await _auditoria()) == base + 1


# =====================================================================================
# Auditoría
# =====================================================================================

async def test_cada_cambio_queda_en_la_auditoria_con_antes_y_despues(client, escenario):
    await _poner(client, escenario.pid, "en_progreso", escenario.dit.headers)
    await _poner(client, escenario.pid, "aprobada", escenario.ti.headers)
    primero, segundo = await _auditoria()
    assert primero.cambios == {"estado_documentacion": ["sin_iniciar", "en_progreso"]}
    assert segundo.cambios == {"estado_documentacion": ["en_progreso", "aprobada"]}
    assert (primero.actor_id, segundo.actor_id) == (escenario.dit.id, escenario.ti.id)
    assert primero.entidad == "proyecto" and primero.entidad_id == primero.project_id == uuid.UUID(escenario.pid)
    # y se puede consultar por la API
    r = await client.get("/auditoria", params={"accion": "proyecto.estado_documentacion"}, headers=escenario.dit.headers)
    assert [f["cambios"]["estado_documentacion"][1] for f in r.json()] == ["aprobada", "en_progreso"]


async def test_si_falla_la_auditoria_no_cambia_el_estado(client, escenario):
    with mock.patch("app.services.auditoria.registrar", side_effect=RuntimeError("falla")):
        with pytest.raises(RuntimeError):
            await _poner(client, escenario.pid, "aprobada", escenario.dit.headers)
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.dit.headers)).json()["estado_documentacion"] == "sin_iniciar"


# =====================================================================================
# Permisos y errores
# =====================================================================================

async def test_investigadores_no_pueden_cambiarlo(client, escenario):
    for quien in (escenario.a, escenario.b, escenario.c):                 # activo, retirado y ajeno
        assert (await _poner(client, escenario.pid, "aprobada", quien.headers)).status_code == 403
    assert (await client.put(_url(escenario.pid), json={"estado": "aprobada"})).status_code in (401, 403)
    assert (await _fila(escenario.pid)).estado_documentacion.value == "sin_iniciar"
    assert await _auditoria() == []


async def test_proyecto_inexistente_o_id_invalido(client, escenario):
    assert (await _poner(client, uuid.uuid4(), "aprobada", escenario.dit.headers)).status_code == 404
    assert (await _poner(client, "no-es-uuid", "aprobada", escenario.dit.headers)).status_code == 422


async def test_proyecto_cerrado_si_se_puede_actualizar(client, escenario):
    await client.patch(f"/proyectos/{escenario.pid}", json={"status": "cerrado"}, headers=escenario.dit.headers)
    r = await _poner(client, escenario.pid, "aprobada", escenario.dit.headers)
    assert r.status_code == 200 and r.json()["estado_documentacion"] == "aprobada" and r.json()["status"] == "cerrado"


async def test_proyecto_archivado_no_se_puede_actualizar(client, escenario):
    await _poner(client, escenario.pid, "en_progreso", escenario.dit.headers)
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    base = len(await _auditoria())
    r = await _poner(client, escenario.pid, "aprobada", escenario.dit.headers)
    assert r.status_code == 409 and "archivado" in r.json()["detail"]
    assert len(await _auditoria()) == base
    # al desarchivarlo, vuelve a ser posible y conservó el estado que tenía
    await client.post(f"/proyectos/{escenario.pid}/desarchivar", headers=escenario.dit.headers)
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.dit.headers)).json()["estado_documentacion"] == "en_progreso"
    assert (await _poner(client, escenario.pid, "aprobada", escenario.dit.headers)).status_code == 200


@pytest.mark.parametrize("cuerpo", [{"estado": "otro"}, {"estado": "APROBADA"}, {"estado": ""}, {"estado": None}, {}, {"estado": 1}, []])
async def test_cuerpo_invalido_da_422(client, escenario, cuerpo):
    r = await client.put(_url(escenario.pid), json=cuerpo, headers=escenario.dit.headers)
    assert r.status_code == 422
    assert (await _fila(escenario.pid)).estado_documentacion.value == "sin_iniciar"
