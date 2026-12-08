"""Tests de la checklist de metas (RS-14)."""
import uuid

import pytest
from sqlalchemy import select

from app.core.database import async_session
from app.models import AuditoriaLog, Meta
from app.services.metas import porcentaje


async def crear(client, usuario, pid, texto="Meta"):
    return await client.post(f"/proyectos/{pid}/metas", json={"descripcion": texto}, headers=usuario.headers)


async def nueva(client, escenario, texto="Meta", pid=None) -> str:
    r = await crear(client, escenario.dit, pid or escenario.pid, texto)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def editar(client, usuario, mid, **datos):
    return await client.patch(f"/metas/{mid}", json=datos, headers=usuario.headers)


async def accion(client, usuario, mid, nombre):
    return await client.post(f"/metas/{mid}/{nombre}", headers=usuario.headers)


async def checklist(client, usuario, pid) -> dict:
    r = await client.get(f"/proyectos/{pid}/metas", headers=usuario.headers)
    assert r.status_code == 200, r.text
    return r.json()


async def eventos(mid) -> list:
    async with async_session() as db:
        stmt = select(AuditoriaLog).where(AuditoriaLog.entidad_id == uuid.UUID(mid)).order_by(AuditoriaLog.created_at)
        return list((await db.execute(stmt)).scalars().all())


# --- Fórmula del porcentaje ---

@pytest.mark.parametrize("completadas, total, esperado", [
    (0, 0, None), (0, 3, 0.0), (1, 3, 33.3), (2, 3, 66.7), (3, 3, 100.0), (1999, 2000, 99.9),
])
def test_porcentaje(completadas, total, esperado):
    assert porcentaje(completadas, total) == esperado


# --- Crear ---

@pytest.mark.parametrize("quien", ["ti", "dit"])
async def test_gestores_crean_metas_pendientes(client, escenario, quien):
    usuario = getattr(escenario, quien)
    r = await crear(client, usuario, escenario.pid, "  Firmar convenio  ")
    assert r.status_code == 201, r.text
    meta = r.json()
    assert meta["descripcion"] == "Firmar convenio"          # sin espacios sobrantes
    assert meta["completada"] is False and meta["archivado_en"] is None
    assert meta["creada_por"] == str(usuario.id) and meta["project_id"] == escenario.pid
    async with async_session() as db:
        assert (await db.get(Meta, uuid.UUID(meta["id"]))).updated_by == str(usuario.id)


@pytest.mark.parametrize("datos", [{}, {"descripcion": ""}, {"descripcion": "   "}, {"descripcion": "x" * 301}])
async def test_descripcion_invalida_es_422(client, escenario, datos):
    r = await client.post(f"/proyectos/{escenario.pid}/metas", json=datos, headers=escenario.dit.headers)
    assert r.status_code == 422, r.text


async def test_descripcion_de_300_se_acepta(client, escenario):
    assert (await crear(client, escenario.dit, escenario.pid, "ñ" * 300)).status_code == 201


async def test_crear_en_proyecto_inexistente_es_404(client, escenario):
    assert (await crear(client, escenario.dit, uuid.uuid4())).status_code == 404


# --- Permisos ---

@pytest.mark.parametrize("quien", ["a", "b", "c"])
async def test_investigadores_no_gestionan_metas(client, escenario, quien):
    usuario = getattr(escenario, quien)
    mid = await nueva(client, escenario)
    assert (await crear(client, usuario, escenario.pid)).status_code == 403
    assert (await editar(client, usuario, mid, completada=True)).status_code == 403
    assert (await accion(client, usuario, mid, "archivar")).status_code == 403
    assert (await accion(client, usuario, mid, "desarchivar")).status_code == 403
    r = await client.get(f"/proyectos/{escenario.pid}/metas/archivadas", headers=usuario.headers)
    assert r.status_code == 403
    assert (await checklist(client, escenario.dit, escenario.pid))["completadas"] == 0


@pytest.mark.parametrize("quien", ["ti", "dit", "a", "b"])
async def test_quien_ve_el_proyecto_ve_la_checklist(client, escenario, quien):
    await nueva(client, escenario)
    assert (await checklist(client, getattr(escenario, quien), escenario.pid))["total"] == 1


async def test_investigador_ajeno_recibe_404(client, escenario):
    r = await client.get(f"/proyectos/{escenario.pid}/metas", headers=escenario.c.headers)
    assert r.status_code == 404


async def test_sin_token_es_401(client, escenario):
    assert (await client.get(f"/proyectos/{escenario.pid}/metas")).status_code == 401


# --- Checklist y porcentaje ---

async def test_checklist_vacia(client, escenario):
    assert await checklist(client, escenario.dit, escenario.pid) == {
        "metas": [], "total": 0, "completadas": 0, "porcentaje_avance": None,
    }


async def test_orden_totales_y_porcentaje(client, escenario, nuevo_proyecto):
    ids = [await nueva(client, escenario, texto) for texto in ("zeta", "alfa", "media")]
    await nueva(client, escenario, "de otro proyecto", pid=await nuevo_proyecto())
    await editar(client, escenario.dit, ids[1], completada=True)

    lista = await checklist(client, escenario.dit, escenario.pid)
    assert [m["descripcion"] for m in lista["metas"]] == ["zeta", "alfa", "media"]   # orden de creación
    assert (lista["total"], lista["completadas"], lista["porcentaje_avance"]) == (3, 1, 33.3)


# --- Editar ---

async def test_marcar_y_desmarcar(client, escenario):
    mid = await nueva(client, escenario)
    r = await editar(client, escenario.ti, mid, completada=True)
    assert r.status_code == 200 and r.json()["completada"] is True
    r = await editar(client, escenario.ti, mid, completada=False)
    assert r.json()["completada"] is False
    async with async_session() as db:
        assert (await db.get(Meta, uuid.UUID(mid))).updated_by == str(escenario.ti.id)


async def test_editar_solo_el_texto_no_toca_completada(client, escenario):
    mid = await nueva(client, escenario, "antes")
    await editar(client, escenario.dit, mid, completada=True)
    r = await editar(client, escenario.dit, mid, descripcion="después")
    assert r.json()["descripcion"] == "después" and r.json()["completada"] is True


async def test_repetir_los_mismos_valores_no_registra_nada(client, escenario):
    mid = await nueva(client, escenario, "igual")
    r = await editar(client, escenario.dit, mid, descripcion="igual", completada=False)
    assert r.status_code == 200
    assert (await editar(client, escenario.dit, mid)).status_code == 200      # cuerpo vacío
    assert [e.accion for e in await eventos(mid)] == ["meta.crear"]


@pytest.mark.parametrize("datos", [
    {"completada": None}, {"descripcion": None}, {"descripcion": "  "}, {"descripcion": "x" * 301},
    {"completada": "quizás"},
])
async def test_editar_con_datos_invalidos_es_422(client, escenario, datos):
    mid = await nueva(client, escenario)
    r = await client.patch(f"/metas/{mid}", json=datos, headers=escenario.dit.headers)
    assert r.status_code == 422, r.text


async def test_meta_inexistente_es_404(client, escenario):
    mid = uuid.uuid4()
    assert (await editar(client, escenario.dit, mid, completada=True)).status_code == 404
    assert (await accion(client, escenario.dit, mid, "archivar")).status_code == 404
    assert (await accion(client, escenario.dit, mid, "desarchivar")).status_code == 404


# --- Archivar y desarchivar ---

async def test_archivar_saca_la_meta_del_calculo_y_desarchivar_la_devuelve(client, escenario):
    hecha = await nueva(client, escenario, "hecha")
    pendiente = await nueva(client, escenario, "pendiente")
    await editar(client, escenario.dit, hecha, completada=True)

    r = await accion(client, escenario.dit, pendiente, "archivar")
    assert r.status_code == 200 and r.json()["archivado_en"] is not None
    lista = await checklist(client, escenario.dit, escenario.pid)
    assert (lista["total"], lista["porcentaje_avance"]) == (1, 100.0)
    r = await client.get(f"/proyectos/{escenario.pid}/metas/archivadas", headers=escenario.dit.headers)
    assert [m["id"] for m in r.json()] == [pendiente]

    r = await accion(client, escenario.ti, pendiente, "desarchivar")
    assert r.status_code == 200 and r.json()["archivado_en"] is None
    assert (await checklist(client, escenario.dit, escenario.pid))["porcentaje_avance"] == 50.0


async def test_conflictos_de_archivado(client, escenario):
    mid = await nueva(client, escenario)
    assert (await accion(client, escenario.dit, mid, "desarchivar")).status_code == 409
    await accion(client, escenario.dit, mid, "archivar")
    assert (await accion(client, escenario.dit, mid, "archivar")).status_code == 409
    assert (await editar(client, escenario.dit, mid, completada=True)).status_code == 409


# --- Proyecto cerrado o archivado ---

@pytest.mark.parametrize("como", ["cerrado", "archivado"])
async def test_proyecto_cerrado_o_archivado_no_admite_cambios(client, escenario, como):
    vigente = await nueva(client, escenario)
    quitada = await nueva(client, escenario)
    await accion(client, escenario.dit, quitada, "archivar")
    if como == "cerrado":
        r = await client.patch(f"/proyectos/{escenario.pid}", json={"status": "cerrado"}, headers=escenario.dit.headers)
    else:
        r = await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    assert r.status_code == 200, r.text

    for usuario in (escenario.dit, escenario.ti):
        respuestas = [
            await crear(client, usuario, escenario.pid),
            await editar(client, usuario, vigente, completada=True),
            await accion(client, usuario, vigente, "archivar"),
            await accion(client, usuario, quitada, "desarchivar"),
        ]
        assert [r.status_code for r in respuestas] == [409] * 4
        assert all(como in r.json()["detail"] for r in respuestas)
    # consultar sigue permitido
    assert (await checklist(client, escenario.dit, escenario.pid))["total"] == 1


# --- Auditoría ---

async def test_cada_cambio_queda_auditado(client, escenario):
    mid = await nueva(client, escenario, "Redactar informe")
    await editar(client, escenario.ti, mid, completada=True)
    await accion(client, escenario.dit, mid, "archivar")
    await accion(client, escenario.dit, mid, "desarchivar")

    filas = await eventos(mid)
    assert [(e.accion, e.cambios) for e in filas] == [
        ("meta.crear", {"descripcion": [None, "Redactar informe"]}),
        ("meta.editar", {"completada": [False, True]}),
        ("meta.archivar", {"archivado": [False, True]}),
        ("meta.desarchivar", {"archivado": [True, False]}),
    ]
    assert all(e.entidad == "meta" and str(e.project_id) == escenario.pid for e in filas)
    assert filas[1].actor_id == escenario.ti.id


async def test_los_eventos_salen_en_auditoria_y_en_el_historial(client, escenario):
    await nueva(client, escenario)
    r = await client.get("/auditoria", params={"entidad": "meta"}, headers=escenario.dit.headers)
    assert [e["accion"] for e in r.json()] == ["meta.crear"]
    r = await client.get(f"/dashboard/timeline/{escenario.pid}/historial", headers=escenario.a.headers)
    assert r.json()[0]["accion"] == "meta.crear"


# --- Avance en la línea de tiempo ---

async def test_la_linea_de_tiempo_muestra_el_avance_de_cada_proyecto(client, escenario, nuevo_proyecto):
    otro = await nuevo_proyecto("Otro")
    await nuevo_proyecto("Sin metas")
    hecha = await nueva(client, escenario)
    await nueva(client, escenario)
    quitada = await nueva(client, escenario)
    await accion(client, escenario.dit, quitada, "archivar")           # no cuenta
    await editar(client, escenario.dit, hecha, completada=True)
    await nueva(client, escenario, pid=otro)

    r = await client.get("/dashboard/timeline", headers=escenario.a.headers)
    avances = {p["name"]: p["porcentaje_avance"] for p in r.json()["actual"]}
    assert avances == {"Proyecto de prueba": 50.0, "Otro": 0.0, "Sin metas": None}
