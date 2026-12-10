"""Tests del historial de cambios (RS-04): qué se registra, qué NO, atomicidad y consulta GET /auditoria."""
import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest
from sqlalchemy import func, select, update

from app.core.database import async_session
from app.models import AuditoriaLog, Document, Project
from tests.helpers import archivos_en_disco, pdf, subir, subir_version


async def _filas(**filtros) -> list[AuditoriaLog]:
    """Lee el historial directo de la BD, del más antiguo al más nuevo."""
    async with async_session() as db:
        stmt = select(AuditoriaLog).order_by(AuditoriaLog.created_at, AuditoriaLog.id)
        for campo, valor in filtros.items():
            stmt = stmt.where(getattr(AuditoriaLog, campo) == valor)
        return list((await db.execute(stmt)).scalars().all())


async def _total() -> int:
    async with async_session() as db:
        return (await db.execute(select(func.count()).select_from(AuditoriaLog))).scalar_one()


async def _acciones(**filtros) -> list[str]:
    return [f.accion for f in await _filas(**filtros)]


# =====================================================================================
# Proyectos
# =====================================================================================

async def test_crear_proyecto_registra_quien_cuando_y_que(client, escenario):
    antes = datetime.now(timezone.utc)
    r = await client.post("/proyectos", json={"name": "Auditado"}, headers=escenario.ti.headers)
    pid = r.json()["id"]
    (fila,) = await _filas(entidad_id=uuid.UUID(pid))
    assert fila.accion == "proyecto.crear" and fila.entidad == "proyecto"
    assert fila.actor_id == escenario.ti.id and fila.actor_nombre == "ti"
    assert fila.project_id == uuid.UUID(pid)                          # para un proyecto, su propio id
    assert fila.cambios == {"name": [None, "Auditado"]}
    assert antes - timedelta(seconds=5) <= fila.created_at <= datetime.now(timezone.utc) + timedelta(seconds=5)


async def test_editar_registra_solo_los_campos_que_cambian(client, escenario):
    url, h = f"/proyectos/{escenario.pid}", escenario.dit.headers
    base = await _total()
    r = await client.patch(url, json={"name": "Nuevo nombre", "start_date": "2026-03-01", "status": "cerrado"}, headers=h)
    assert r.status_code == 200
    (fila,) = (await _filas(accion="proyecto.editar"))
    assert fila.actor_id == escenario.dit.id and fila.project_id == uuid.UUID(escenario.pid)
    assert fila.cambios == {
        "name": ["Proyecto de prueba", "Nuevo nombre"],
        "start_date": [None, "2026-03-01"],             # las fechas se guardan como texto ISO
        "status": ["activo", "cerrado"],               # los enums como su valor
    }
    assert await _total() == base + 1

    # solo cambia la descripción: el nombre reenviado igual NO aparece
    await client.patch(url, json={"name": "Nuevo nombre", "description": "d"}, headers=h)
    ultima = (await _filas(accion="proyecto.editar"))[-1]
    assert ultima.cambios == {"description": [None, "d"]}


async def test_editar_sin_cambios_reales_no_registra(client, escenario):
    base = await _total()
    r = await client.patch(f"/proyectos/{escenario.pid}", json={"name": "Proyecto de prueba"}, headers=escenario.dit.headers)
    assert r.status_code == 200 and await _total() == base
    r = await client.patch(f"/proyectos/{escenario.pid}", json={}, headers=escenario.dit.headers)
    assert r.status_code == 200 and await _total() == base


async def test_archivar_y_desarchivar_proyecto(client, escenario):
    h = escenario.dit.headers
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=h)
    await client.post(f"/proyectos/{escenario.pid}/desarchivar", headers=escenario.ti.headers)
    filas = await _filas(accion="proyecto.archivar") + await _filas(accion="proyecto.desarchivar")
    por_accion = {f.accion: f for f in filas}
    assert por_accion["proyecto.archivar"].cambios == {"archivado": [False, True]}
    assert por_accion["proyecto.archivar"].actor_id == escenario.dit.id
    assert por_accion["proyecto.desarchivar"].cambios == {"archivado": [True, False]}
    assert por_accion["proyecto.desarchivar"].actor_id == escenario.ti.id      # quien lo hizo, no quien archivó


# =====================================================================================
# Documentos
# =====================================================================================

async def test_documentos_registran_subida_version_archivar_y_desarchivar(client, escenario):
    h = escenario.dit.headers
    d1 = (await subir(client, escenario.pid, "informe.pdf", pdf(50), escenario.a.headers)).json()
    v2 = (await subir_version(client, d1["id"], "informe_v2.pdf", pdf(80), h)).json()
    await client.post(f"/documentos/{v2['id']}/archivar", headers=h)
    await client.post(f"/documentos/{v2['id']}/desarchivar", headers=h)

    (subida,) = await _filas(accion="documento.subir")
    assert subida.entidad == "documento" and subida.entidad_id == uuid.UUID(d1["id"])
    assert subida.project_id == uuid.UUID(escenario.pid)               # el proyecto, no el documento
    assert subida.actor_id == escenario.a.id and subida.actor_nombre == "activo"   # lo subió el investigador
    assert subida.cambios == {"filename": [None, "informe.pdf"], "version": [None, 1], "file_size": [None, len(pdf(50))]}

    (version,) = await _filas(accion="documento.version")
    assert version.entidad_id == uuid.UUID(v2["id"]) and version.actor_id == escenario.dit.id
    assert version.cambios["version"] == [None, 2] and version.cambios["filename"] == [None, "informe_v2.pdf"]

    (arch,) = await _filas(accion="documento.archivar")
    (desarch,) = await _filas(accion="documento.desarchivar")
    assert arch.entidad_id == desarch.entidad_id == uuid.UUID(v2["id"]) and arch.project_id == uuid.UUID(escenario.pid)
    assert arch.cambios == {"archivado": [False, True]} and desarch.cambios == {"archivado": [True, False]}


async def test_el_historial_de_un_proyecto_queda_en_orden_cronologico(client, escenario):
    h = escenario.dit.headers
    d = (await subir(client, escenario.pid, "a.pdf", pdf(), h)).json()
    await client.patch(f"/proyectos/{escenario.pid}", json={"description": "x"}, headers=h)
    await client.post(f"/documentos/{d['id']}/archivar", headers=h)
    assert await _acciones(project_id=uuid.UUID(escenario.pid)) == ["proyecto.crear", "documento.subir", "proyecto.editar", "documento.archivar"]   # crear: lo hizo la fixture


# =====================================================================================
# Lo que NO se registra
# =====================================================================================

async def test_intentos_rechazados_no_dejan_registro(client, escenario):
    h = escenario.dit.headers
    doc = (await subir(client, escenario.pid, "x.pdf", pdf(), h)).json()
    base = await _total()

    intentos = [
        client.post("/proyectos", json={"name": ""}, headers=h),                                       # 422
        client.post("/proyectos", json={"name": "x"}, headers=escenario.a.headers),                    # 403
        client.patch(f"/proyectos/{escenario.pid}", json={"name": None}, headers=h),                   # 422
        client.patch(f"/proyectos/{escenario.pid}", json={"start_date": "2026-05-02", "end_date": "2026-05-01"}, headers=h),  # 422
        client.post(f"/proyectos/{escenario.pid}/desarchivar", headers=h),                             # 409
        client.post(f"/documentos/{doc['id']}/desarchivar", headers=h),                                # 409
        subir(client, escenario.pid, "x.exe", b"MZ", h),                                               # 415
        subir(client, escenario.pid, "x.pdf", pdf(), escenario.b.headers),                             # 403 retirado
        client.post(f"/documentos/{doc['id']}/archivar", headers=escenario.a.headers),                 # 403
    ]
    import asyncio
    respuestas = await asyncio.gather(*intentos)
    assert [r.status_code for r in respuestas] == [422, 403, 422, 422, 409, 409, 415, 403, 403]
    assert await _total() == base


async def test_lecturas_y_descargas_no_registran(client, escenario):
    h = escenario.dit.headers
    doc = (await subir(client, escenario.pid, "x.pdf", pdf(), h)).json()
    base = await _total()
    for url in ("/proyectos", f"/proyectos/{escenario.pid}", f"/proyectos/{escenario.pid}/documentos",
                f"/documentos/{doc['id']}", f"/documentos/{doc['id']}/descargar",
                f"/documentos/{doc['id']}/versiones", f"/proyectos/{escenario.pid}/documentos/descargar-todo",
                f"/proyectos/{escenario.pid}/miembros", "/auditoria"):
        assert (await client.get(url, headers=h)).status_code == 200, url
    assert await _total() == base


# =====================================================================================
# Atomicidad: el cambio y su registro se guardan o se deshacen juntos
# =====================================================================================

def _falla_auditoria():
    return mock.patch("app.services.auditoria.registrar", side_effect=RuntimeError("falla la auditoría"))


async def test_si_falla_la_auditoria_no_se_crea_el_proyecto(client, escenario, monkeypatch):
    base_proyectos = await _contar_proyectos()
    with _falla_auditoria():
        with pytest.raises(RuntimeError):
            await client.post("/proyectos", json={"name": "Fantasma"}, headers=escenario.dit.headers)
    assert await _contar_proyectos() == base_proyectos


async def test_si_falla_la_auditoria_no_se_aplica_la_edicion_ni_el_archivado(client, escenario):
    h = escenario.dit.headers
    with _falla_auditoria():
        with pytest.raises(RuntimeError):
            await client.patch(f"/proyectos/{escenario.pid}", json={"name": "Cambiado"}, headers=h)
        with pytest.raises(RuntimeError):
            await client.post(f"/proyectos/{escenario.pid}/archivar", headers=h)
    p = (await client.get(f"/proyectos/{escenario.pid}", headers=h)).json()
    assert p["name"] == "Proyecto de prueba" and p["archivado_en"] is None


async def test_si_falla_la_auditoria_no_queda_documento_ni_archivo_huerfano(client, escenario, almacenamiento):
    with _falla_auditoria():
        with pytest.raises(RuntimeError):
            await subir(client, escenario.pid, "x.pdf", pdf(), escenario.dit.headers)
    async with async_session() as db:
        assert (await db.execute(select(func.count()).select_from(Document))).scalar_one() == 0
    assert archivos_en_disco(almacenamiento, escenario.pid) == []        # se borró el archivo ya guardado


async def test_si_falla_la_auditoria_no_se_archiva_el_documento(client, escenario):
    h = escenario.dit.headers
    doc = (await subir(client, escenario.pid, "x.pdf", pdf(), h)).json()
    with _falla_auditoria():
        with pytest.raises(RuntimeError):
            await client.post(f"/documentos/{doc['id']}/archivar", headers=h)
    assert (await client.get(f"/documentos/{doc['id']}", headers=h)).json()["archivado_en"] is None


async def _contar_proyectos() -> int:
    async with async_session() as db:
        return (await db.execute(select(func.count()).select_from(Project))).scalar_one()


async def test_el_nombre_del_autor_es_una_copia_del_momento(client, escenario):
    await client.post("/proyectos", json={"name": "P"}, headers=escenario.dit.headers)
    r = await client.patch(f"/usuarios/{escenario.dit.id}", json={"full_name": "Nombre Cambiado"}, headers=escenario.ti.headers)
    assert r.status_code == 200
    await client.post("/proyectos", json={"name": "Q"}, headers=escenario.dit.headers)
    nombres = [f.actor_nombre for f in await _filas(accion="proyecto.crear", actor_id=escenario.dit.id)]
    assert nombres == ["dit", "dit", "Nombre Cambiado"]   # 1.º lo creó la fixture; el antiguo conserva el nombre de entonces


# =====================================================================================
# GET /auditoria
# =====================================================================================

async def _historial_variado(client, escenario):
    """Genera eventos de varios tipos y autores. Devuelve el id del documento."""
    d, t = escenario.dit.headers, escenario.ti.headers
    doc = (await subir(client, escenario.pid, "a.pdf", pdf(), d)).json()
    await client.patch(f"/proyectos/{escenario.pid}", json={"description": "x"}, headers=t)
    await client.post(f"/documentos/{doc['id']}/archivar", headers=t)
    otro = (await client.post("/proyectos", json={"name": "Otro"}, headers=d)).json()["id"]
    return doc["id"], otro


async def test_get_auditoria_permisos(client, escenario):
    for quien in (escenario.dit, escenario.ti):
        assert (await client.get("/auditoria", headers=quien.headers)).status_code == 200
    for quien in (escenario.a, escenario.b, escenario.c):
        assert (await client.get("/auditoria", headers=quien.headers)).status_code == 403
    assert (await client.get("/auditoria")).status_code in (401, 403)


async def test_get_auditoria_formato_y_orden(client, escenario):
    await _historial_variado(client, escenario)
    r = await client.get("/auditoria", headers=escenario.dit.headers)
    filas = r.json()
    assert [f["accion"] for f in filas][:4] == ["proyecto.crear", "documento.archivar", "proyecto.editar", "documento.subir"]
    assert [f["created_at"] for f in filas] == sorted((f["created_at"] for f in filas), reverse=True)   # más reciente primero
    assert set(filas[0]) == {"id", "created_at", "actor_id", "actor_nombre", "accion", "entidad", "entidad_id", "project_id", "cambios"}
    assert filas[2]["cambios"] == {"description": [None, "x"]}


async def test_get_auditoria_filtros(client, escenario):
    doc_id, otro = await _historial_variado(client, escenario)
    h = escenario.dit.headers

    async def ids(**params):
        return [f["accion"] for f in (await client.get("/auditoria", params=params, headers=h)).json()]

    assert set(await ids(entidad="documento")) == {"documento.subir", "documento.archivar"}
    assert set(await ids(entidad="proyecto")) <= {"proyecto.crear", "proyecto.editar"}
    assert await ids(accion="proyecto.editar") == ["proyecto.editar"]
    assert await ids(accion="no.existe") == []
    por_ti = await ids(usuario=str(escenario.ti.id))
    assert sorted(por_ti) == ["documento.archivar", "proyecto.editar"]
    assert await ids(project_id=otro) == ["proyecto.crear"]
    assert sorted(await ids(project_id=escenario.pid)) == sorted(["proyecto.crear", "documento.subir", "proyecto.editar", "documento.archivar"])
    # filtros combinados
    assert await ids(entidad="documento", usuario=str(escenario.ti.id)) == ["documento.archivar"]


async def test_get_auditoria_filtro_por_fechas(client, escenario):
    await _historial_variado(client, escenario)
    h = escenario.dit.headers
    hoy = datetime.now(timezone.utc).date()
    total = len((await client.get("/auditoria", headers=h)).json())

    async def n(**p):
        return len((await client.get("/auditoria", params=p, headers=h)).json())

    assert await n(desde=hoy.isoformat(), hasta=hoy.isoformat()) == total                      # ambos extremos inclusivos
    assert await n(desde=(hoy + timedelta(days=1)).isoformat()) == 0                           # desde mañana: nada
    assert await n(hasta=(hoy - timedelta(days=1)).isoformat()) == 0                           # hasta ayer: nada
    # un evento "antiguo": se mueve su fecha 10 días atrás y deja de entrar en el rango de hoy
    async with async_session() as db:
        una = (await db.execute(select(AuditoriaLog.id).limit(1))).scalar_one()
        await db.execute(update(AuditoriaLog).where(AuditoriaLog.id == una)
                         .values(created_at=datetime.now(timezone.utc) - timedelta(days=10)))
        await db.commit()
    assert await n(desde=hoy.isoformat()) == total - 1
    assert await n(hasta=(hoy - timedelta(days=5)).isoformat()) == 1


async def test_get_auditoria_paginacion(client, escenario):
    await _historial_variado(client, escenario)
    h = escenario.dit.headers
    todos = [f["id"] for f in (await client.get("/auditoria", headers=h)).json()]
    p1 = [f["id"] for f in (await client.get("/auditoria", params={"limit": 2}, headers=h)).json()]
    p2 = [f["id"] for f in (await client.get("/auditoria", params={"limit": 2, "skip": 2}, headers=h)).json()]
    assert p1 + p2 == todos[:4]                                          # las páginas encajan sin repetir ni saltar
    assert (await client.get("/auditoria", params={"skip": 1000}, headers=h)).json() == []


@pytest.mark.parametrize("params", [{"entidad": "usuario"}, {"limit": 0}, {"limit": 201}, {"skip": -1},
                                    {"usuario": "x"}, {"project_id": "x"}, {"desde": "ayer"}])
async def test_get_auditoria_parametros_invalidos(client, escenario, params):
    assert (await client.get("/auditoria", params=params, headers=escenario.dit.headers)).status_code == 422


# =====================================================================================
# Funciones del servicio (unitarias, sin base de datos)
# =====================================================================================

def test_a_json_convierte_tipos_que_json_no_entiende():
    from datetime import date
    from app.core.enums import EstadoProyecto
    from app.services.auditoria import _a_json

    u = uuid.uuid4()
    assert _a_json(u) == str(u)
    assert _a_json(date(2026, 3, 1)) == "2026-03-01"
    assert _a_json(datetime(2026, 3, 1, 10, 30, tzinfo=timezone.utc)) == "2026-03-01T10:30:00+00:00"
    assert _a_json(EstadoProyecto.cerrado) == "cerrado"
    assert _a_json("texto") == "texto" and _a_json(None) is None and _a_json(3) == 3


def test_diferencias_ignora_lo_que_no_cambia():
    from types import SimpleNamespace
    from app.services.auditoria import diferencias

    obj = SimpleNamespace(a=1, b="x", c=None)
    assert diferencias(obj, {"a": 1, "b": "y", "c": None}) == {"b": ["x", "y"]}
    assert diferencias(obj, {"c": 5}) == {"c": [None, 5]}
    assert diferencias(obj, {}) == {}
