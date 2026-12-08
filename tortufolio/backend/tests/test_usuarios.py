"""Tests de routers/usuarios.py: administración de cuentas, exclusiva del rol TI (bajo)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.database import async_session
from app.core.enums import RolUsuario
from app.models import User
from tests.conftest import CLAVE

NUEVO = {"email": "Nuevo@Ejemplo.cl", "password": "Clave12345", "full_name": "Nuevo Usuario",
         "facultad": "Derecho", "rol": "miembro DIT"}


async def _fila(user_id) -> User:
    async with async_session() as db:
        return (await db.execute(select(User).where(User.id == uuid.UUID(str(user_id))))).scalar_one()


# =====================================================================================
# Permisos: todo el router es solo para TI
# =====================================================================================

@pytest.mark.parametrize("metodo,ruta", [
    ("get", "/usuarios"),
    ("post", "/usuarios"),
    ("get", "/usuarios/{id}"),
    ("patch", "/usuarios/{id}"),
    ("post", "/usuarios/{id}/desactivar"),
    ("post", "/usuarios/{id}/reactivar"),
    ("post", "/usuarios/{id}/desbloquear"),
    ("post", "/usuarios/{id}/clave-temporal"),
])
async def test_solo_ti_accede(client, escenario, metodo, ruta):
    url = ruta.replace("{id}", str(escenario.a.id))
    cuerpo = NUEVO if (metodo, ruta) == ("post", "/usuarios") else ({"full_name": "Otro Nombre"} if metodo == "patch" else None)
    for quien in (escenario.dit, escenario.a):
        r = await getattr(client, metodo)(url, headers=quien.headers, **({"json": cuerpo} if cuerpo else {}))
        assert r.status_code == 403, (quien, r.text)
    r = await getattr(client, metodo)(url, **({"json": cuerpo} if cuerpo else {}))
    assert r.status_code in (401, 403)


# =====================================================================================
# Crear
# =====================================================================================

async def test_ti_crea_usuario_y_este_puede_entrar(client, escenario):
    r = await client.post("/usuarios", json=NUEVO, headers=escenario.ti.headers)
    assert r.status_code == 201, r.text
    u = r.json()
    assert u["email"] == "nuevo@ejemplo.cl"                               # se normaliza a minúsculas
    assert u["rol"] == "miembro DIT" and u["facultad"] == "Derecho" and u["is_active"] is True
    assert "password" not in u and "hashed_password" not in u
    fila = await _fila(u["id"])
    assert fila.hashed_password != NUEVO["password"] and fila.updated_by == str(escenario.ti.id)
    # el dominio NO tiene que ser institucional (a diferencia del registro público) y puede iniciar sesión
    login = await client.post("/auth/login", data={"username": "nuevo@ejemplo.cl", "password": "Clave12345"})
    assert login.status_code == 200 and login.json()["access_token"]


@pytest.mark.parametrize("rol", ["TI", "miembro DIT", "investigador"])
async def test_ti_puede_crear_cualquier_rol(client, escenario, rol):
    r = await client.post("/usuarios", json={**NUEVO, "rol": rol}, headers=escenario.ti.headers)
    assert r.status_code == 201 and r.json()["rol"] == rol


async def test_crear_email_duplicado_es_409_sin_importar_mayusculas(client, escenario):
    assert (await client.post("/usuarios", json=NUEVO, headers=escenario.ti.headers)).status_code == 201
    r = await client.post("/usuarios", json={**NUEVO, "email": "NUEVO@ejemplo.CL"}, headers=escenario.ti.headers)
    assert r.status_code == 409 and "Ya existe" in r.json()["detail"]


@pytest.mark.parametrize("cambio", [
    {"email": "no-es-correo"},
    {"password": "corta"},
    {"password": "x" * 129},
    {"full_name": "A"},
    {"facultad": "Magia"},
    {"rol": "admin"},
])
async def test_crear_datos_invalidos_da_422(client, escenario, cambio):
    r = await client.post("/usuarios", json={**NUEVO, **cambio}, headers=escenario.ti.headers)
    assert r.status_code == 422


async def test_crear_exige_rol(client, escenario):
    sin_rol = {k: v for k, v in NUEVO.items() if k != "rol"}
    assert (await client.post("/usuarios", json=sin_rol, headers=escenario.ti.headers)).status_code == 422


# =====================================================================================
# Listar y obtener
# =====================================================================================

async def test_listar_con_filtros(client, escenario, crear_usuario):
    inactivo = await crear_usuario(RolUsuario.alto, "zeta", activo=False)
    h = escenario.ti.headers
    todos = (await client.get("/usuarios", headers=h)).json()
    assert len(todos) == 6                                                # ti, dit, a, b, c + inactivo
    assert [u["full_name"] for u in todos] == sorted(u["full_name"] for u in todos)   # orden por nombre

    investigadores = (await client.get("/usuarios", params={"rol": "investigador"}, headers=h)).json()
    assert {u["full_name"] for u in investigadores} == {"activo", "retirado", "ajeno", "zeta"}
    assert [u["id"] for u in (await client.get("/usuarios", params={"is_active": "false"}, headers=h)).json()] == [str(inactivo.id)]
    assert len((await client.get("/usuarios", params={"is_active": "true"}, headers=h)).json()) == 5
    assert (await client.get("/usuarios", params={"facultad": "Derecho"}, headers=h)).json() == []
    combinado = (await client.get("/usuarios", params={"rol": "investigador", "is_active": "true"}, headers=h)).json()
    assert len(combinado) == 3


async def test_listar_paginacion(client, escenario):
    h = escenario.ti.headers
    pagina1 = (await client.get("/usuarios", params={"limit": 2}, headers=h)).json()
    pagina2 = (await client.get("/usuarios", params={"limit": 2, "skip": 2}, headers=h)).json()
    assert len(pagina1) == 2 and len(pagina2) == 2
    assert not {u["id"] for u in pagina1} & {u["id"] for u in pagina2}
    assert (await client.get("/usuarios", params={"skip": 100}, headers=h)).json() == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"skip": -1}, {"rol": "otro"}, {"is_active": "quizas"}])
async def test_listar_parametros_invalidos(client, escenario, params):
    assert (await client.get("/usuarios", params=params, headers=escenario.ti.headers)).status_code == 422


async def test_obtener_usuario(client, escenario):
    r = await client.get(f"/usuarios/{escenario.a.id}", headers=escenario.ti.headers)
    assert r.status_code == 200
    assert r.json()["email"] == escenario.a.email and r.json()["rol"] == "investigador"
    assert "hashed_password" not in r.json()
    assert (await client.get(f"/usuarios/{uuid.uuid4()}", headers=escenario.ti.headers)).status_code == 404
    assert (await client.get("/usuarios/no-uuid", headers=escenario.ti.headers)).status_code == 422


# =====================================================================================
# Editar
# =====================================================================================

async def test_editar_nombre_facultad_y_rol_de_otro(client, escenario):
    r = await client.patch(f"/usuarios/{escenario.a.id}", headers=escenario.ti.headers,
                           json={"full_name": "Nombre Nuevo", "facultad": "Educación", "rol": "miembro DIT"})
    assert r.status_code == 200, r.text
    assert r.json()["full_name"] == "Nombre Nuevo" and r.json()["facultad"] == "Educación" and r.json()["rol"] == "miembro DIT"
    assert (await _fila(escenario.a.id)).updated_by == str(escenario.ti.id)


async def test_editar_solo_lo_enviado_y_no_toca_email_ni_clave(client, escenario):
    antes = await _fila(escenario.a.id)
    r = await client.patch(f"/usuarios/{escenario.a.id}", json={"facultad": "Derecho"}, headers=escenario.ti.headers)
    despues = await _fila(escenario.a.id)
    assert r.status_code == 200 and despues.facultad.value == "Derecho"
    assert despues.full_name == antes.full_name and despues.email == antes.email
    assert despues.hashed_password == antes.hashed_password and despues.rol == antes.rol
    # campos que no están en el schema (email, is_active, password) se ignoran
    r = await client.patch(f"/usuarios/{escenario.a.id}", headers=escenario.ti.headers,
                           json={"email": "hack@x.cl", "is_active": False, "password": "OtraClave99"})
    assert r.status_code == 200
    final = await _fila(escenario.a.id)
    assert final.email == antes.email and final.is_active is True and final.hashed_password == antes.hashed_password


async def test_ti_no_puede_cambiar_su_propio_rol_pero_si_reenviar_el_mismo(client, escenario):
    r = await client.patch(f"/usuarios/{escenario.ti.id}", json={"rol": "investigador"}, headers=escenario.ti.headers)
    assert r.status_code == 409 and "propio rol" in r.json()["detail"]
    assert (await _fila(escenario.ti.id)).rol == RolUsuario.bajo
    # mandar el mismo rol no es un cambio
    assert (await client.patch(f"/usuarios/{escenario.ti.id}", json={"rol": "TI"}, headers=escenario.ti.headers)).status_code == 200
    # y sí puede cambiar su nombre
    assert (await client.patch(f"/usuarios/{escenario.ti.id}", json={"full_name": "Otro Nombre"}, headers=escenario.ti.headers)).status_code == 200


async def test_un_ti_puede_cambiar_el_rol_de_otro_ti(client, escenario, crear_usuario):
    otro_ti = await crear_usuario(RolUsuario.bajo, "ti2")
    r = await client.patch(f"/usuarios/{otro_ti.id}", json={"rol": "investigador"}, headers=escenario.ti.headers)
    assert r.status_code == 200 and r.json()["rol"] == "investigador"


@pytest.mark.parametrize("cuerpo", [{"full_name": None}, {"facultad": None}, {"rol": None},
                                    {"full_name": "A"}, {"facultad": "Magia"}, {"rol": "admin"}])
async def test_editar_invalido_da_422(client, escenario, cuerpo):
    assert (await client.patch(f"/usuarios/{escenario.a.id}", json=cuerpo, headers=escenario.ti.headers)).status_code == 422


async def test_editar_inexistente(client, escenario):
    assert (await client.patch(f"/usuarios/{uuid.uuid4()}", json={"full_name": "Otro Nombre"}, headers=escenario.ti.headers)).status_code == 404


# =====================================================================================
# Desactivar / reactivar
# =====================================================================================

async def test_desactivar_corta_el_acceso_de_inmediato_y_reactivar_lo_devuelve(client, escenario):
    assert (await client.get("/auth/me", headers=escenario.a.headers)).status_code == 200
    r = await client.post(f"/usuarios/{escenario.a.id}/desactivar", headers=escenario.ti.headers)
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert (await _fila(escenario.a.id)).updated_by == str(escenario.ti.id)
    # su token ya no sirve, ni puede iniciar sesión
    assert (await client.get("/auth/me", headers=escenario.a.headers)).status_code == 401
    login = await client.post("/auth/login", data={"username": escenario.a.email, "password": CLAVE})
    assert login.status_code == 403

    r = await client.post(f"/usuarios/{escenario.a.id}/reactivar", headers=escenario.ti.headers)
    assert r.status_code == 200 and r.json()["is_active"] is True
    assert (await client.get("/auth/me", headers=escenario.a.headers)).status_code == 200


async def test_desactivar_reglas(client, escenario):
    h = escenario.ti.headers
    r = await client.post(f"/usuarios/{escenario.ti.id}/desactivar", headers=h)
    assert r.status_code == 409 and "ti mismo" in r.json()["detail"]
    assert (await _fila(escenario.ti.id)).is_active is True
    await client.post(f"/usuarios/{escenario.a.id}/desactivar", headers=h)
    r = await client.post(f"/usuarios/{escenario.a.id}/desactivar", headers=h)
    assert r.status_code == 409 and "ya está desactivado" in r.json()["detail"]
    assert (await client.post(f"/usuarios/{uuid.uuid4()}/desactivar", headers=h)).status_code == 404


async def test_reactivar_reglas(client, escenario):
    r = await client.post(f"/usuarios/{escenario.a.id}/reactivar", headers=escenario.ti.headers)
    assert r.status_code == 409 and "ya está activo" in r.json()["detail"]
    assert (await client.post(f"/usuarios/{uuid.uuid4()}/reactivar", headers=escenario.ti.headers)).status_code == 404


async def test_un_ti_puede_desactivar_a_otro_ti(client, escenario, crear_usuario):
    otro_ti = await crear_usuario(RolUsuario.bajo, "ti2")
    assert (await client.post(f"/usuarios/{otro_ti.id}/desactivar", headers=escenario.ti.headers)).status_code == 200


# =====================================================================================
# Desbloquear
# =====================================================================================

async def test_desbloquear_cuenta_bloqueada(client, escenario):
    async with async_session() as db:
        u = (await db.execute(select(User).where(User.id == escenario.a.id))).scalar_one()
        u.intentos_fallidos = 3
        u.bloqueado_hasta = datetime.now(timezone.utc) + timedelta(minutes=10)
        await db.commit()
    assert (await client.post("/auth/login", data={"username": escenario.a.email, "password": CLAVE})).status_code == 423

    r = await client.post(f"/usuarios/{escenario.a.id}/desbloquear", headers=escenario.ti.headers)
    assert r.status_code == 200
    fila = await _fila(escenario.a.id)
    assert fila.intentos_fallidos == 0 and fila.bloqueado_hasta is None and fila.updated_by == str(escenario.ti.id)
    assert (await client.post("/auth/login", data={"username": escenario.a.email, "password": CLAVE})).status_code == 200


async def test_desbloquear_cuenta_no_bloqueada_limpia_intentos_y_no_falla(client, escenario):
    async with async_session() as db:
        u = (await db.execute(select(User).where(User.id == escenario.a.id))).scalar_one()
        u.intentos_fallidos = 2
        await db.commit()
    assert (await client.post(f"/usuarios/{escenario.a.id}/desbloquear", headers=escenario.ti.headers)).status_code == 200
    assert (await _fila(escenario.a.id)).intentos_fallidos == 0
    assert (await client.post(f"/usuarios/{uuid.uuid4()}/desbloquear", headers=escenario.ti.headers)).status_code == 404


# =====================================================================================
# Contraseña temporal
# =====================================================================================

async def test_clave_temporal_reemplaza_la_anterior_y_desbloquea(client, escenario):
    async with async_session() as db:
        u = (await db.execute(select(User).where(User.id == escenario.a.id))).scalar_one()
        u.intentos_fallidos = 3
        u.bloqueado_hasta = datetime.now(timezone.utc) + timedelta(minutes=10)
        await db.commit()

    r = await client.post(f"/usuarios/{escenario.a.id}/clave-temporal", headers=escenario.ti.headers)
    assert r.status_code == 200, r.text
    clave = r.json()["password"]
    assert len(clave) == 12 and not set(clave) & set("0O1lI")
    assert r.headers["cache-control"] == "no-store"
    fila = await _fila(escenario.a.id)
    assert fila.hashed_password != clave and fila.updated_by == str(escenario.ti.id)
    assert fila.intentos_fallidos == 0 and fila.bloqueado_hasta is None

    nueva = await client.post("/auth/login", data={"username": escenario.a.email, "password": clave})
    assert nueva.status_code == 200
    vieja = await client.post("/auth/login", data={"username": escenario.a.email, "password": CLAVE})
    assert vieja.status_code == 401

    otra = await client.post(f"/usuarios/{escenario.a.id}/clave-temporal", headers=escenario.ti.headers)
    assert otra.json()["password"] != clave                              # cada vez es distinta


async def test_clave_temporal_reglas(client, escenario):
    h = escenario.ti.headers
    antes = (await _fila(escenario.ti.id)).hashed_password
    r = await client.post(f"/usuarios/{escenario.ti.id}/clave-temporal", headers=h)
    assert r.status_code == 409 and "Mi cuenta" in r.json()["detail"]
    assert (await _fila(escenario.ti.id)).hashed_password == antes
    await client.post(f"/usuarios/{escenario.a.id}/desactivar", headers=h)
    r = await client.post(f"/usuarios/{escenario.a.id}/clave-temporal", headers=h)
    assert r.status_code == 409 and "desactivado" in r.json()["detail"]
    assert (await client.post(f"/usuarios/{uuid.uuid4()}/clave-temporal", headers=h)).status_code == 404
