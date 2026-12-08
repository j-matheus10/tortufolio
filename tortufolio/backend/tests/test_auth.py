"""Tests de autenticación y autorización (routers/auth.py): registro, login, bloqueo, token, /me y contraseña."""
import re
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt
from sqlalchemy import select, update

from app.core.config import settings
from app.core.database import async_session
from app.core.enums import Facultad, RolUsuario
from app.core.security import ALGORITHM, decode_access_token
from app.models import User
from tests.conftest import CLAVE


async def login(client, correo: str, clave: str = CLAVE):
    """POST /auth/login. Usa form-data con el campo 'username' (así lo exige OAuth2 / Swagger)."""
    return await client.post("/auth/login", data={"username": correo, "password": clave})


async def leer_usuario(correo: str) -> User:
    """Lee un usuario directo de la BD, para comprobar lo que la API no muestra (contadores, bloqueo)."""
    async with async_session() as db:
        return (await db.execute(select(User).where(User.email == correo))).scalar_one()


def registro(**cambios) -> dict:
    datos = {"email": "ana@uahurtado.cl", "password": "Clave12345", "full_name": "Ana Pérez", "facultad": Facultad.derecho.value}
    datos.update(cambios)
    return datos


# =====================================================================================
# Registro público (RS-12, RS-13)
# =====================================================================================

async def test_registro_crea_investigador(client):
    r = await client.post("/auth/register", json=registro())
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert cuerpo["email"] == "ana@uahurtado.cl" and cuerpo["rol"] == RolUsuario.alto.value and cuerpo["is_active"] is True
    assert "hashed_password" not in cuerpo and "password" not in cuerpo        # nunca se devuelve la contraseña


async def test_registro_ignora_el_rol_que_mande_el_cliente(client):
    r = await client.post("/auth/register", json=registro(rol="TI"))          # intento de colarse como TI
    assert r.status_code == 201 and r.json()["rol"] == RolUsuario.alto.value


async def test_registro_guarda_hash_bcrypt_no_la_clave(client):
    await client.post("/auth/register", json=registro())
    usuario = await leer_usuario("ana@uahurtado.cl")
    assert usuario.hashed_password != "Clave12345" and usuario.hashed_password.startswith("$2")   # RNF-06


async def test_registro_normaliza_el_correo_a_minusculas(client):
    r = await client.post("/auth/register", json=registro(email="  ANA@UAHurtado.CL "))
    assert r.status_code == 201 and r.json()["email"] == "ana@uahurtado.cl"


async def test_registro_correo_duplicado_da_409(client):
    assert (await client.post("/auth/register", json=registro())).status_code == 201
    r = await client.post("/auth/register", json=registro(full_name="Otra Ana"))
    assert r.status_code == 409


@pytest.mark.parametrize("cambio", [
    {"email": "ana@gmail.com"},                    # dominio no institucional
    {"email": "ana@otro.uahurtado.cl"},            # subdominio: tampoco vale
    {"email": "no-es-un-correo"},
    {"password": "corta"},                         # menos de 8 caracteres
    {"full_name": "A"},                            # nombre demasiado corto
    {"facultad": "Facultad Inventada"},
])
async def test_registro_invalido_da_422(client, cambio):
    r = await client.post("/auth/register", json=registro(**cambio))
    assert r.status_code == 422


# =====================================================================================
# Login
# =====================================================================================

async def test_login_correcto_devuelve_token_con_sub_y_rol(client, crear_usuario):
    u = await crear_usuario(RolUsuario.medio, "dit")
    r = await login(client, u.email)
    assert r.status_code == 200
    payload = decode_access_token(r.json()["access_token"])
    assert payload["sub"] == u.email and payload["rol"] == RolUsuario.medio.value and "exp" in payload


async def test_login_normaliza_el_correo(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await login(client, f"  {u.email.upper()}  ")
    assert r.status_code == 200


async def test_login_clave_incorrecta_da_401(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await login(client, u.email, "mala-clave")
    assert r.status_code == 401 and "incorrectos" in r.json()["detail"]


async def test_login_correo_inexistente_da_el_mismo_401(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r_mala = await login(client, u.email, "mala-clave")
    r_nadie = await login(client, "nadie@uahurtado.cl")
    # misma respuesta en ambos casos: no se revela si el correo existe
    assert r_nadie.status_code == 401 and r_nadie.json() == r_mala.json()


async def test_login_cuenta_desactivada_da_403(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana", activo=False)
    r = await login(client, u.email)
    assert r.status_code == 403 and "desactivada" in r.json()["detail"]


# --- Bloqueo por fuerza bruta (RNF-05) ---

async def test_los_intentos_fallidos_se_cuentan_y_persisten(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    for _ in range(3):
        assert (await login(client, u.email, "mala")).status_code == 401
    # Si el contador no se guardara (la petición termina en error), esto valdría 0
    assert (await leer_usuario(u.email)).intentos_fallidos == 3


async def test_quinto_fallo_bloquea_la_cuenta_15_minutos(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    for _ in range(4):
        assert (await login(client, u.email, "mala")).status_code == 401
    r = await login(client, u.email, "mala")                          # el 5.º fallo
    assert r.status_code == 423 and "15 minuto" in r.json()["detail"]

    guardado = await leer_usuario(u.email)
    assert guardado.intentos_fallidos == 0                            # el contador vuelve a 0 al bloquear
    faltan = guardado.bloqueado_hasta - datetime.now(timezone.utc)
    assert timedelta(minutes=14) < faltan <= timedelta(minutes=15)


async def test_con_la_cuenta_bloqueada_ni_la_clave_correcta_sirve(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    for _ in range(5):
        await login(client, u.email, "mala")
    r = await login(client, u.email, CLAVE)                           # clave CORRECTA, pero la cuenta está bloqueada
    assert r.status_code == 423
    minutos = int(re.search(r"(\d+) minuto", r.json()["detail"]).group(1))
    assert 1 <= minutos <= 15


async def test_al_vencer_el_bloqueo_se_puede_entrar_y_se_limpia(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    for _ in range(5):
        await login(client, u.email, "mala")
    await _adelantar_bloqueo(u.email)                                 # simula que pasaron los 15 minutos
    r = await login(client, u.email, CLAVE)
    assert r.status_code == 200
    guardado = await leer_usuario(u.email)
    assert guardado.bloqueado_hasta is None and guardado.intentos_fallidos == 0


async def test_tras_vencer_el_bloqueo_el_contador_parte_de_cero(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    for _ in range(5):
        await login(client, u.email, "mala")
    await _adelantar_bloqueo(u.email)
    assert (await login(client, u.email, "mala")).status_code == 401  # un fallo nuevo: NO vuelve a bloquear
    assert (await leer_usuario(u.email)).intentos_fallidos == 1


async def test_un_login_correcto_reinicia_el_contador(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    for _ in range(4):
        await login(client, u.email, "mala")
    assert (await login(client, u.email, CLAVE)).status_code == 200
    assert (await leer_usuario(u.email)).intentos_fallidos == 0
    # y ahora hacen falta 5 fallos NUEVOS para bloquear: el 5.º todavía no bloqueó antes
    for _ in range(4):
        assert (await login(client, u.email, "mala")).status_code == 401


async def test_fallar_con_un_correo_inexistente_no_bloquea_a_nadie(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    for _ in range(10):
        assert (await login(client, "nadie@uahurtado.cl", "mala")).status_code == 401
    assert (await login(client, u.email, CLAVE)).status_code == 200


async def _adelantar_bloqueo(correo: str) -> None:
    """Mueve 'bloqueado_hasta' al pasado: equivale a esperar 15 minutos, sin esperar."""
    async with async_session() as db:
        await db.execute(
            update(User).where(User.email == correo).values(bloqueado_hasta=datetime.now(timezone.utc) - timedelta(minutes=1))
        )
        await db.commit()


# =====================================================================================
# get_current_user: qué hace con un token malo
# =====================================================================================

def _token(**payload) -> str:
    """Firma un token a mano con la clave de la app (para fabricar casos que el login nunca produciría)."""
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def _cabecera(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def test_sin_token_da_401(client):
    r = await client.get("/auth/me")
    assert r.status_code == 401


async def test_token_basura_da_401(client):
    r = await client.get("/auth/me", headers=_cabecera("esto-no-es-un-jwt"))
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


async def test_token_firmado_con_otra_clave_da_401(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    falso = jwt.encode({"sub": u.email, "exp": datetime.now(timezone.utc) + timedelta(hours=1)}, "otra-clave", algorithm=ALGORITHM)
    assert (await client.get("/auth/me", headers=_cabecera(falso))).status_code == 401


async def test_token_vencido_da_401(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    vencido = _token(sub=u.email, exp=datetime.now(timezone.utc) - timedelta(minutes=1))
    assert (await client.get("/auth/me", headers=_cabecera(vencido))).status_code == 401


async def test_token_sin_sub_da_401(client):
    sin_sub = _token(rol="TI", exp=datetime.now(timezone.utc) + timedelta(hours=1))
    assert (await client.get("/auth/me", headers=_cabecera(sin_sub))).status_code == 401


async def test_token_de_usuario_que_no_existe_da_401(client):
    fantasma = _token(sub="fantasma@uahurtado.cl", exp=datetime.now(timezone.utc) + timedelta(hours=1))
    assert (await client.get("/auth/me", headers=_cabecera(fantasma))).status_code == 401


async def test_token_valido_deja_de_servir_si_desactivan_la_cuenta(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    assert (await client.get("/auth/me", headers=u.headers)).status_code == 200
    async with async_session() as db:
        await db.execute(update(User).where(User.email == u.email).values(is_active=False))
        await db.commit()
    assert (await client.get("/auth/me", headers=u.headers)).status_code == 401      # sin esperar a que el token venza


# =====================================================================================
# require_role: autorización por rol (RS-13)
# =====================================================================================

async def test_require_role_deja_pasar_a_los_roles_permitidos(client, crear_usuario):
    for rol in (RolUsuario.medio, RolUsuario.bajo):
        u = await crear_usuario(rol, f"gestor-{rol.name}")
        r = await client.post("/proyectos", json={"name": "P"}, headers=u.headers)
        assert r.status_code == 201


async def test_require_role_rechaza_con_403_y_dice_que_rol_se_necesita(client, crear_usuario):
    inv = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.post("/proyectos", json={"name": "P"}, headers=inv.headers)
    assert r.status_code == 403
    assert "miembro DIT" in r.json()["detail"] and "TI" in r.json()["detail"]


async def test_endpoints_de_ti_rechazan_a_dit_e_investigador(client, crear_usuario):
    for rol in (RolUsuario.medio, RolUsuario.alto):
        u = await crear_usuario(rol, f"u-{rol.name}")
        assert (await client.get("/usuarios", headers=u.headers)).status_code == 403
    ti = await crear_usuario(RolUsuario.bajo, "ti")
    assert (await client.get("/usuarios", headers=ti.headers)).status_code == 200


# =====================================================================================
# /auth/me
# =====================================================================================

async def test_me_devuelve_los_datos_propios_sin_secretos(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.get("/auth/me", headers=u.headers)
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["email"] == u.email and cuerpo["rol"] == RolUsuario.alto.value
    assert "hashed_password" not in cuerpo


async def test_editar_me_cambia_nombre_y_facultad(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.patch("/auth/me", json={"full_name": "Ana María", "facultad": Facultad.derecho.value}, headers=u.headers)
    assert r.status_code == 200
    assert r.json()["full_name"] == "Ana María" and r.json()["facultad"] == Facultad.derecho.value
    assert (await leer_usuario(u.email)).updated_by == str(u.id)                  # RS-04


async def test_editar_me_solo_toca_lo_enviado(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.patch("/auth/me", json={"full_name": "Solo Nombre"}, headers=u.headers)
    assert r.status_code == 200 and r.json()["facultad"] == Facultad.ingenieria.value      # la facultad no cambió


async def test_editar_me_no_permite_cambiarse_el_rol_ni_desactivarse(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.patch("/auth/me", json={"rol": "TI", "is_active": False, "email": "otro@uahurtado.cl"}, headers=u.headers)
    assert r.status_code == 200                                    # los campos desconocidos se ignoran
    guardado = await leer_usuario(u.email)
    assert guardado.rol == RolUsuario.alto and guardado.is_active is True


@pytest.mark.parametrize("cuerpo", [{"full_name": None}, {"facultad": None}, {"full_name": "A"}, {"facultad": "Inventada"}])
async def test_editar_me_invalido_da_422(client, crear_usuario, cuerpo):
    u = await crear_usuario(RolUsuario.alto, "ana")
    assert (await client.patch("/auth/me", json=cuerpo, headers=u.headers)).status_code == 422


# =====================================================================================
# Cambiar contraseña
# =====================================================================================

async def test_cambiar_password_ok_y_la_nueva_sirve(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.post("/auth/cambiar-password", json={"current_password": CLAVE, "new_password": "NuevaClave99"}, headers=u.headers)
    assert r.status_code == 204 and r.content == b""                # 204: éxito sin cuerpo
    assert (await login(client, u.email, "NuevaClave99")).status_code == 200
    assert (await login(client, u.email, CLAVE)).status_code == 401  # la antigua ya no entra
    assert (await leer_usuario(u.email)).updated_by == str(u.id)


async def test_cambiar_password_con_la_actual_incorrecta_da_400(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.post("/auth/cambiar-password", json={"current_password": "no-es-esta", "new_password": "NuevaClave99"}, headers=u.headers)
    assert r.status_code == 400 and "actual" in r.json()["detail"]
    assert (await login(client, u.email, CLAVE)).status_code == 200  # la clave no cambió


async def test_cambiar_password_a_la_misma_da_400(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.post("/auth/cambiar-password", json={"current_password": CLAVE, "new_password": CLAVE}, headers=u.headers)
    assert r.status_code == 400 and "distinta" in r.json()["detail"]


async def test_cambiar_password_muy_corta_da_422(client, crear_usuario):
    u = await crear_usuario(RolUsuario.alto, "ana")
    r = await client.post("/auth/cambiar-password", json={"current_password": CLAVE, "new_password": "corta"}, headers=u.headers)
    assert r.status_code == 422


async def test_cambiar_password_sin_token_da_401(client):
    r = await client.post("/auth/cambiar-password", json={"current_password": CLAVE, "new_password": "NuevaClave99"})
    assert r.status_code == 401
