"""Tests de routers/miembros.py: asignar, listar, retirar y reactivar miembros de un proyecto."""
import uuid

from sqlalchemy import func, select

from app.core.database import async_session
from app.core.enums import RolUsuario
from app.models import ProjectMember


def _url(pid, *partes):
    return "/".join([f"/proyectos/{pid}/miembros", *map(str, partes)])


async def _contar(pid, user_id) -> int:
    async with async_session() as db:
        return (await db.execute(
            select(func.count()).select_from(ProjectMember).where(
                ProjectMember.project_id == uuid.UUID(pid), ProjectMember.user_id == user_id)
        )).scalar_one()


# =====================================================================================
# Asignar
# =====================================================================================

async def test_asignar_investigador(client, escenario, crear_usuario):
    nuevo = await crear_usuario(RolUsuario.alto, "nuevo")
    r = await client.post(_url(escenario.pid), json={"user_id": str(nuevo.id)}, headers=escenario.dit.headers)
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["user_id"] == str(nuevo.id) and m["project_id"] == escenario.pid
    assert m["retirado_en"] is None and m["created_at"]
    # el usuario anidado solo expone nombre y facultad
    assert m["user"] == {"full_name": "nuevo", "facultad": "Ingenieria"}
    async with async_session() as db:
        fila = (await db.execute(select(ProjectMember).where(ProjectMember.user_id == nuevo.id))).scalar_one()
    assert fila.updated_by == str(escenario.dit.id)
    # ahora el investigador ya ve el proyecto
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=nuevo.headers)).status_code == 200


async def test_asignar_permisos(client, escenario, crear_usuario):
    nuevo = await crear_usuario(RolUsuario.alto, "nuevo")
    cuerpo = {"user_id": str(nuevo.id)}
    assert (await client.post(_url(escenario.pid), json=cuerpo, headers=escenario.ti.headers)).status_code == 201
    otro = await crear_usuario(RolUsuario.alto, "otro")
    for quien in (escenario.a, escenario.b, escenario.c):
        assert (await client.post(_url(escenario.pid), json={"user_id": str(otro.id)}, headers=quien.headers)).status_code == 403
    assert await _contar(escenario.pid, otro.id) == 0


async def test_asignar_casos_de_error(client, escenario, crear_usuario):
    h = escenario.dit.headers
    # proyecto inexistente
    assert (await client.post(_url(uuid.uuid4()), json={"user_id": str(escenario.a.id)}, headers=h)).status_code == 404
    # usuario inexistente
    r = await client.post(_url(escenario.pid), json={"user_id": str(uuid.uuid4())}, headers=h)
    assert r.status_code == 404 and "Usuario" in r.json()["detail"]
    # usuario desactivado
    inactivo = await crear_usuario(RolUsuario.alto, "inactivo", activo=False)
    r = await client.post(_url(escenario.pid), json={"user_id": str(inactivo.id)}, headers=h)
    assert r.status_code == 409 and "desactivado" in r.json()["detail"]
    # ya es miembro activo
    r = await client.post(_url(escenario.pid), json={"user_id": str(escenario.a.id)}, headers=h)
    assert r.status_code == 409 and "ya es miembro" in r.json()["detail"]
    # fue retirado: hay que reactivar
    r = await client.post(_url(escenario.pid), json={"user_id": str(escenario.b.id)}, headers=h)
    assert r.status_code == 409 and "reactivar" in r.json()["detail"]
    # cuerpo inválido
    assert (await client.post(_url(escenario.pid), json={"user_id": "x"}, headers=h)).status_code == 422
    assert (await client.post(_url(escenario.pid), json={}, headers=h)).status_code == 422
    # nunca se duplicó nada
    assert await _contar(escenario.pid, escenario.a.id) == 1 and await _contar(escenario.pid, escenario.b.id) == 1


async def test_se_puede_asignar_a_un_gestor(client, escenario, crear_usuario):
    """El código no restringe el rol de quien se asigna: se documenta ese comportamiento."""
    otro_dit = await crear_usuario(RolUsuario.medio, "dit2")
    r = await client.post(_url(escenario.pid), json={"user_id": str(otro_dit.id)}, headers=escenario.dit.headers)
    assert r.status_code == 201


# =====================================================================================
# Listar
# =====================================================================================

async def test_gestores_ven_activos_y_retirados(client, escenario):
    for quien in (escenario.dit, escenario.ti):
        r = await client.get(_url(escenario.pid), headers=quien.headers)
        assert r.status_code == 200
        por_id = {m["user_id"]: m for m in r.json()}
        assert set(por_id) == {str(escenario.a.id), str(escenario.b.id)}
        assert por_id[str(escenario.a.id)]["retirado_en"] is None
        assert por_id[str(escenario.b.id)]["retirado_en"] is not None


async def test_investigador_solo_ve_miembros_activos(client, escenario):
    for quien in (escenario.a, escenario.b):                              # el retirado también puede mirar, pero sin retirados
        r = await client.get(_url(escenario.pid), headers=quien.headers)
        assert r.status_code == 200
        assert [m["user_id"] for m in r.json()] == [str(escenario.a.id)]


async def test_listar_orden_por_fecha_de_asignacion(client, escenario, crear_usuario):
    h = escenario.dit.headers
    posteriores = []
    for n in range(3):
        u = await crear_usuario(RolUsuario.alto, f"inv{n}")
        await client.post(_url(escenario.pid), json={"user_id": str(u.id)}, headers=h)
        posteriores.append(str(u.id))
    ids = [m["user_id"] for m in (await client.get(_url(escenario.pid), headers=h)).json()]
    assert ids[-3:] == posteriores                                        # los más nuevos al final


async def test_listar_sin_acceso(client, escenario):
    assert (await client.get(_url(escenario.pid), headers=escenario.c.headers)).status_code == 404   # ajeno
    assert (await client.get(_url(uuid.uuid4()), headers=escenario.dit.headers)).status_code == 404
    assert (await client.get(_url(escenario.pid))).status_code in (401, 403)


async def test_investigador_pierde_acceso_si_archivan_el_proyecto(client, escenario):
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    assert (await client.get(_url(escenario.pid), headers=escenario.a.headers)).status_code == 404
    assert (await client.get(_url(escenario.pid), headers=escenario.dit.headers)).status_code == 200


# =====================================================================================
# Retirar y reactivar
# =====================================================================================

async def test_retirar_y_reactivar_ciclo_completo(client, escenario):
    h = escenario.dit.headers
    r = await client.post(_url(escenario.pid, escenario.a.id, "retirar"), headers=h)
    assert r.status_code == 200 and r.json()["retirado_en"] is not None
    # retirado: sigue viendo el proyecto, pero ya no sube documentos
    assert (await client.get(f"/proyectos/{escenario.pid}", headers=escenario.a.headers)).status_code == 200
    # ya no se puede retirar de nuevo
    r = await client.post(_url(escenario.pid, escenario.a.id, "retirar"), headers=h)
    assert r.status_code == 409 and "ya fue retirado" in r.json()["detail"]

    r = await client.post(_url(escenario.pid, escenario.a.id, "reactivar"), headers=escenario.ti.headers)
    assert r.status_code == 200 and r.json()["retirado_en"] is None
    r = await client.post(_url(escenario.pid, escenario.a.id, "reactivar"), headers=h)
    assert r.status_code == 409 and "ya está activo" in r.json()["detail"]
    assert await _contar(escenario.pid, escenario.a.id) == 1              # la fila nunca se duplicó ni borró


async def test_retirar_registra_quien_lo_hizo(client, escenario):
    await client.post(_url(escenario.pid, escenario.a.id, "retirar"), headers=escenario.ti.headers)
    async with async_session() as db:
        fila = (await db.execute(select(ProjectMember).where(ProjectMember.user_id == escenario.a.id))).scalar_one()
    assert fila.updated_by == str(escenario.ti.id)


async def test_retirar_reactivar_errores_y_permisos(client, escenario):
    h = escenario.dit.headers
    for accion in ("retirar", "reactivar"):
        # no es miembro de este proyecto
        r = await client.post(_url(escenario.pid, escenario.c.id, accion), headers=h)
        assert r.status_code == 404 and "no es miembro" in r.json()["detail"]
        # proyecto inexistente
        assert (await client.post(_url(uuid.uuid4(), escenario.a.id, accion), headers=h)).status_code == 404
        # uuid inválido
        assert (await client.post(_url(escenario.pid, "x", accion), headers=h)).status_code == 422
        # un investigador no gestiona miembros
        assert (await client.post(_url(escenario.pid, escenario.a.id, accion), headers=escenario.a.headers)).status_code == 403


async def test_miembro_de_otro_proyecto_no_se_puede_retirar_aqui(client, escenario, nuevo_proyecto):
    otro = await nuevo_proyecto("Otro")
    nuevo = await client.post(f"/proyectos/{otro}/miembros", json={"user_id": str(escenario.c.id)}, headers=escenario.dit.headers)
    assert nuevo.status_code == 201
    r = await client.post(_url(escenario.pid, escenario.c.id, "retirar"), headers=escenario.dit.headers)
    assert r.status_code == 404                                           # la membresía es por proyecto
