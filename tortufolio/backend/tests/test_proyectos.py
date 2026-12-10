"""Tests de routers/proyectos.py: CRUD, visibilidad por rol, archivar y desarchivar."""
import uuid

import pytest
from sqlalchemy import select

from app.core.database import async_session
from app.models import Project


async def _crear(client, headers, **datos):
    datos.setdefault("name", "Proyecto X")
    return await client.post("/proyectos", json=datos, headers=headers)


# =====================================================================================
# Crear
# =====================================================================================

async def test_gestor_crea_proyecto_con_valores_por_defecto(client, escenario):
    r = await _crear(client, escenario.dit.headers, name="Nuevo", description="desc",
                     start_date="2026-01-10", end_date="2026-06-30")
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["name"] == "Nuevo" and p["description"] == "desc"
    assert p["status"] == "activo" and p["archivado_en"] is None       # nace activo y no archivado
    assert p["owner_id"] == str(escenario.dit.id)                     # el dueño es quien lo crea
    assert p["start_date"] == "2026-01-10" and p["end_date"] == "2026-06-30"
    async with async_session() as db:
        fila = (await db.execute(select(Project).where(Project.id == uuid.UUID(p["id"])))).scalar_one()
    assert fila.updated_by == str(escenario.dit.id)


async def test_ti_tambien_crea(client, escenario):
    assert (await _crear(client, escenario.ti.headers)).status_code == 201


async def test_investigador_no_crea(client, escenario):
    assert (await _crear(client, escenario.a.headers)).status_code == 403


async def test_crear_sin_token(client):
    assert (await client.post("/proyectos", json={"name": "x"})).status_code in (401, 403)


async def test_cliente_no_puede_fijar_owner_ni_estado(client, escenario):
    """owner_id y status no están en el schema: se ignoran aunque el cliente los envíe."""
    r = await _crear(client, escenario.dit.headers, owner_id=str(escenario.ti.id), status="cerrado")
    assert r.status_code == 201
    assert r.json()["owner_id"] == str(escenario.dit.id) and r.json()["status"] == "activo"


@pytest.mark.parametrize("datos", [
    {"name": ""},                                                         # vacío
    {"name": "x" * 201},                                                  # más largo que String(200)
    {},                                                                   # sin nombre
    {"name": "x", "start_date": "2026-05-01", "end_date": "2026-04-30"},  # fin antes que inicio
    {"name": "x", "start_date": "no-es-fecha"},
])
async def test_crear_datos_invalidos_da_422(client, escenario, datos):
    r = await client.post("/proyectos", json=datos, headers=escenario.dit.headers)
    assert r.status_code == 422


async def test_crear_con_nombre_de_200_caracteres_y_fechas_iguales(client, escenario):
    r = await _crear(client, escenario.dit.headers, name="x" * 200, start_date="2026-05-01", end_date="2026-05-01")
    assert r.status_code == 201


# =====================================================================================
# Listar y ver: visibilidad por rol
# =====================================================================================

async def test_gestores_ven_todos_los_proyectos_no_archivados(client, escenario, nuevo_proyecto):
    otro = await nuevo_proyecto("Otro")
    for quien in (escenario.dit, escenario.ti):
        ids = {p["id"] for p in (await client.get("/proyectos", headers=quien.headers)).json()}
        assert ids == {escenario.pid, otro}


async def test_investigador_solo_ve_los_suyos_activo_o_retirado(client, escenario, crear_usuario, nuevo_proyecto):
    solo_dit = (await _crear(client, escenario.dit.headers, name="Sin investigadores")).json()["id"]
    for quien in (escenario.a, escenario.b):                              # activo y retirado
        ids = [p["id"] for p in (await client.get("/proyectos", headers=quien.headers)).json()]
        assert escenario.pid in ids and solo_dit not in ids
        assert (await client.get(f"/proyectos/{escenario.pid}", headers=quien.headers)).status_code == 200
    # el ajeno no ve nada y recibe 404 (no 403) para no revelar que existe
    assert (await client.get("/proyectos", headers=escenario.c.headers)).json() == []
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.c.headers)).status_code == 404
    assert (await client.get(f"/proyectos/{solo_dit}", headers=escenario.a.headers)).status_code == 404


async def test_lista_ordenada_del_mas_nuevo_al_mas_antiguo(client, escenario):
    n2 = (await _crear(client, escenario.dit.headers, name="segundo")).json()["id"]
    n3 = (await _crear(client, escenario.dit.headers, name="tercero")).json()["id"]
    ids = [p["id"] for p in (await client.get("/proyectos", headers=escenario.dit.headers)).json()]
    assert ids == [n3, n2, escenario.pid]


async def test_investigador_con_dos_proyectos_no_duplica_filas(client, escenario, nuevo_proyecto):
    await nuevo_proyecto("Segundo")
    lista = (await client.get("/proyectos", headers=escenario.a.headers)).json()
    assert len(lista) == 2 and len({p["id"] for p in lista}) == 2


async def test_obtener_inexistente_y_uuid_invalido(client, escenario):
    assert (await client.get(f"/proyectos/{uuid.uuid4()}", headers=escenario.dit.headers)).status_code == 404
    assert (await client.get("/proyectos/no-es-uuid", headers=escenario.dit.headers)).status_code == 422


async def test_listar_sin_token(client):
    assert (await client.get("/proyectos")).status_code in (401, 403)


# =====================================================================================
# Editar
# =====================================================================================

async def test_editar_solo_cambia_lo_enviado(client, escenario):
    antes = (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.dit.headers)).json()
    r = await client.patch(f"/proyectos/{escenario.pid}", json={"description": "nueva"}, headers=escenario.ti.headers)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["description"] == "nueva" and p["name"] == antes["name"]
    assert p["updated_at"] >= antes["updated_at"]
    async with async_session() as db:
        fila = (await db.execute(select(Project).where(Project.id == uuid.UUID(escenario.pid)))).scalar_one()
    assert fila.updated_by == str(escenario.ti.id)                        # quedó registrado quién editó


async def test_editar_puede_borrar_descripcion_con_null(client, escenario):
    await client.patch(f"/proyectos/{escenario.pid}", json={"description": "algo"}, headers=escenario.dit.headers)
    r = await client.patch(f"/proyectos/{escenario.pid}", json={"description": None}, headers=escenario.dit.headers)
    assert r.status_code == 200 and r.json()["description"] is None


async def test_editar_cambiar_estado_a_cerrado_y_volver(client, escenario):
    for estado in ("cerrado", "activo"):
        r = await client.patch(f"/proyectos/{escenario.pid}", json={"status": estado}, headers=escenario.dit.headers)
        assert r.status_code == 200 and r.json()["status"] == estado


@pytest.mark.parametrize("cuerpo", [{"name": None}, {"status": None}, {"name": ""}, {"status": "otro"}, {"name": "x" * 201}])
async def test_editar_valores_invalidos_da_422(client, escenario, cuerpo):
    r = await client.patch(f"/proyectos/{escenario.pid}", json=cuerpo, headers=escenario.dit.headers)
    assert r.status_code == 422


async def test_editar_fechas_se_validan_contra_las_guardadas(client, escenario):
    url, h = f"/proyectos/{escenario.pid}", escenario.dit.headers
    assert (await client.patch(url, json={"start_date": "2026-03-01", "end_date": "2026-03-31"}, headers=h)).status_code == 200
    # solo se envía el fin: se compara con el inicio ya guardado
    assert (await client.patch(url, json={"end_date": "2026-02-28"}, headers=h)).status_code == 422
    # solo se envía el inicio: se compara con el fin ya guardado
    assert (await client.patch(url, json={"start_date": "2026-04-01"}, headers=h)).status_code == 422
    # las dos juntas y coherentes sí
    assert (await client.patch(url, json={"start_date": "2026-04-01", "end_date": "2026-05-01"}, headers=h)).status_code == 200
    # tras los rechazos no quedó nada a medias
    p = (await client.get(url, headers=h)).json()
    assert p["start_date"] == "2026-04-01" and p["end_date"] == "2026-05-01"


async def test_editar_permisos(client, escenario):
    url = f"/proyectos/{escenario.pid}"
    assert (await client.patch(url, json={"name": "x"}, headers=escenario.a.headers)).status_code == 403
    assert (await client.patch(url, json={"name": "x"}, headers=escenario.b.headers)).status_code == 403
    assert (await client.patch(f"/proyectos/{uuid.uuid4()}", json={"name": "x"}, headers=escenario.dit.headers)).status_code == 404


# =====================================================================================
# Archivar / desarchivar / listar archivados
# =====================================================================================

async def test_archivar_oculta_al_investigador_y_lo_deja_para_gestores(client, escenario):
    r = await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    assert r.status_code == 200 and r.json()["archivado_en"] is not None

    # no sale de la lista normal de nadie
    for quien in (escenario.dit, escenario.a):
        assert escenario.pid not in [p["id"] for p in (await client.get("/proyectos", headers=quien.headers)).json()]
    # el investigador (activo o retirado) ya no lo ve: 404
    for quien in (escenario.a, escenario.b):
        assert (await client.get(f"/proyectos/{escenario.pid}", headers=quien.headers)).status_code == 404
    # los gestores aún lo abren por id y lo ven en archivados
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.dit.headers)).status_code == 200
    arch = (await client.get("/proyectos/archivados", headers=escenario.ti.headers)).json()
    assert [p["id"] for p in arch] == [escenario.pid]


async def test_archivar_dos_veces_es_409_y_registra_quien(client, escenario):
    url = f"/proyectos/{escenario.pid}/archivar"
    assert (await client.post(url, headers=escenario.dit.headers)).status_code == 200
    r = await client.post(url, headers=escenario.ti.headers)
    assert r.status_code == 409 and "ya está archivado" in r.json()["detail"]
    async with async_session() as db:
        fila = (await db.execute(select(Project).where(Project.id == uuid.UUID(escenario.pid)))).scalar_one()
    assert fila.updated_by == str(escenario.dit.id)                       # el intento fallido no pisó el registro


async def test_desarchivar_restaura_visibilidad(client, escenario):
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    r = await client.post(f"/proyectos/{escenario.pid}/desarchivar", headers=escenario.ti.headers)
    assert r.status_code == 200 and r.json()["archivado_en"] is None
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.a.headers)).status_code == 200
    assert (await client.get("/proyectos/archivados", headers=escenario.dit.headers)).json() == []


async def test_desarchivar_no_archivado_es_409(client, escenario):
    r = await client.post(f"/proyectos/{escenario.pid}/desarchivar", headers=escenario.dit.headers)
    assert r.status_code == 409 and "no está archivado" in r.json()["detail"]


async def test_archivar_y_desarchivar_permisos(client, escenario):
    for ruta in ("archivar", "desarchivar"):
        assert (await client.post(f"/proyectos/{escenario.pid}/{ruta}", headers=escenario.a.headers)).status_code == 403
        assert (await client.post(f"/proyectos/{uuid.uuid4()}/{ruta}", headers=escenario.dit.headers)).status_code == 404


async def test_archivados_solo_gestores_y_ordenados(client, escenario, nuevo_proyecto):
    otro = await nuevo_proyecto("Otro")
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    await client.post(f"/proyectos/{otro}/archivar", headers=escenario.dit.headers)
    ids = [p["id"] for p in (await client.get("/proyectos/archivados", headers=escenario.dit.headers)).json()]
    assert ids == [otro, escenario.pid]                                   # el archivado más reciente primero
    assert (await client.get("/proyectos/archivados", headers=escenario.a.headers)).status_code == 403
