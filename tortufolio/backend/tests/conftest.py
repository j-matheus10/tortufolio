"""Configuración compartida de los tests.

Qué hace, en orden:
  1. Apunta la aplicación a una base de datos APARTE (tortufolio_test), nunca a la de desarrollo.
  2. Crea esa base desde cero y le aplica tus migraciones de Alembic (así también se prueban las migraciones).
  3. Antes de cada test vacía las tablas, para que ningún test vea datos de otro.
  4. Entrega herramientas listas: cliente HTTP, fábrica de usuarios con token y un proyecto de ejemplo.
"""
import os
import smtplib
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import httpx
import psycopg2
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url

BACKEND = Path(__file__).resolve().parents[1]        # carpeta backend/
NOMBRE_BD_TEST = "tortufolio_test"
CLAVE = "Clave12345"                                 # contraseña de todos los usuarios de prueba


# --- 1. Apuntar la app a la base de datos de prueba ---
# Esto se hace al importar conftest, ANTES de que cualquier test importe "app": app/core/config.py
# lee las variables de entorno una sola vez, al importarse, y las variables de entorno tienen
# prioridad sobre el archivo .env.

def _preparar_entorno() -> None:
    original = os.environ.get("DATABASE_URL")
    if not original:
        pytest.exit(
            "Falta la variable DATABASE_URL. Corre los tests dentro del contenedor: "
            "docker compose exec backend pytest",
            returncode=2,
        )
    url = make_url(original)                                     # separa usuario, clave, host, puerto y base
    os.environ["DATABASE_URL"] = url.set(database=NOMBRE_BD_TEST).render_as_string(hide_password=False)
    os.environ.setdefault("SECRET_KEY", "clave-solo-para-tests")


_preparar_entorno()


def _conexion_admin():
    """Conexión (psycopg2, síncrona) a la base 'postgres', desde donde se puede crear y borrar otras bases."""
    url = make_url(os.environ["DATABASE_URL"])
    conexion = psycopg2.connect(
        host=url.host, port=url.port, user=url.username, password=url.password, dbname="postgres"
    )
    conexion.autocommit = True        # CREATE/DROP DATABASE no pueden correr dentro de una transacción
    return conexion


# --- 2. Crear y migrar la base de datos de prueba (una vez por sesión de pytest) ---

@pytest.fixture(scope="session", autouse=True)
def base_de_datos():
    conexion = _conexion_admin()
    with conexion.cursor() as cur:
        # WITH (FORCE) expulsa conexiones que hayan quedado abiertas de una corrida anterior
        cur.execute(f'DROP DATABASE IF EXISTS "{NOMBRE_BD_TEST}" WITH (FORCE)')
        cur.execute(f'CREATE DATABASE "{NOMBRE_BD_TEST}"')

    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(config, "head")   # alembic/env.py toma DATABASE_URL del entorno: ya apunta a la base de prueba

    yield                              # aquí corren todos los tests

    with conexion.cursor() as cur:
        cur.execute(f'DROP DATABASE IF EXISTS "{NOMBRE_BD_TEST}" WITH (FORCE)')
    conexion.close()


@pytest_asyncio.fixture(scope="session", loop_scope="session", autouse=True)
async def motor(base_de_datos):
    """El motor de SQLAlchemy de la app. Al terminar la sesión cierra sus conexiones."""
    from app.core.database import engine

    engine.sync_engine.echo = False    # database.py lo crea con echo=True: imprimiría cada consulta SQL
    yield engine
    await engine.dispose()


# --- 3. Aislamiento: tablas vacías antes de cada test ---

@pytest_asyncio.fixture(autouse=True)
async def limpiar_tablas(motor):
    from app.models import Base

    # Seguro de vida: si por algún error el motor apuntara a otra base, NO se vacía nada.
    assert motor.url.database == NOMBRE_BD_TEST, f"¡Los tests apuntan a {motor.url.database}! Se aborta."

    tablas = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)   # alembic_version no está en metadata
    async with motor.begin() as conexion:
        await conexion.execute(text(f"TRUNCATE {tablas} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def almacenamiento(tmp_path, monkeypatch):
    """Cada test guarda sus archivos en una carpeta temporal propia, nunca en tu storage/."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path))   # monkeypatch deshace el cambio al terminar el test
    return tmp_path


@pytest.fixture(autouse=True)
def avisos(monkeypatch):
    """Buzón en memoria de los avisos automáticos (Observer, services/eventos.py).
    Es automático para TODOS los tests: ninguno intenta conectarse a un servidor de correo cuando sube un
    documento o cambia un estado. Los tests de test_eventos.py leen este buzón. Las direcciones que se
    pongan en avisos.fallan lanzan un error al "enviar". (correo.enviar real se prueba en test_newsletter.py:
    aquí solo se reemplaza el 'correo' que ve eventos.py, no el módulo.)"""
    from app.services import eventos

    class Buzon(list):
        fallan: set = set()

    caja = Buzon()
    caja.fallan = set()

    def enviar(destinatario, asunto, cuerpo):
        if destinatario in caja.fallan:
            raise smtplib.SMTPRecipientsRefused({destinatario: (550, b"no existe")})
        caja.append((destinatario, asunto, cuerpo))

    monkeypatch.setattr(eventos, "correo", SimpleNamespace(enviar=enviar))
    return caja


# --- 4. Herramientas para los tests ---

@pytest_asyncio.fixture
async def client():
    """Cliente HTTP que llama a la aplicación directamente, sin levantar un servidor."""
    from app.main import app

    transporte = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transporte, base_url="http://test") as cliente:
        yield cliente


@pytest.fixture(scope="session")
def clave_hasheada() -> str:
    """bcrypt es lento a propósito (~0.2 s): se calcula UNA vez y se reutiliza en todos los usuarios."""
    from app.core.security import hash_password

    return hash_password(CLAVE)


@dataclass
class Usuario:
    id: uuid.UUID
    email: str
    headers: dict          # {"Authorization": "Bearer <token>"}, listo para pasar a cada petición


@pytest_asyncio.fixture
async def crear_usuario(clave_hasheada):
    """Devuelve una función que inserta un usuario directo en la BD y le fabrica un token válido."""
    from app.core.database import async_session
    from app.core.enums import Facultad
    from app.core.security import create_access_token
    from app.models import User

    async def _crear(rol, nombre="usuario", *, activo=True, email=None) -> Usuario:
        correo = (email or f"{nombre}-{uuid.uuid4().hex[:8]}@uahurtado.cl").lower()
        async with async_session() as db:
            usuario = User(
                email=correo,
                hashed_password=clave_hasheada,
                full_name=nombre,
                facultad=Facultad.ingenieria,
                rol=rol,
                is_active=activo,
            )
            db.add(usuario)
            await db.commit()
            await db.refresh(usuario)
        # Se firma el token directo: así los tests no pagan un login (bcrypt) por cada petición.
        token = create_access_token({"sub": correo, "rol": rol.value})
        return Usuario(usuario.id, correo, {"Authorization": f"Bearer {token}"})

    return _crear


@pytest_asyncio.fixture
async def escenario(client, crear_usuario):
    """Un proyecto con todos los personajes de las reglas de permisos:
       ti, dit  -> gestores (rol bajo y medio)
       a        -> investigador ACTIVO en el proyecto
       b        -> investigador RETIRADO (sigue viendo el proyecto porque "participó")
       c        -> investigador sin ninguna relación con el proyecto
       pid      -> id del proyecto (texto)"""
    from app.core.enums import RolUsuario

    ti = await crear_usuario(RolUsuario.bajo, "ti")
    dit = await crear_usuario(RolUsuario.medio, "dit")
    a = await crear_usuario(RolUsuario.alto, "activo")
    b = await crear_usuario(RolUsuario.alto, "retirado")
    c = await crear_usuario(RolUsuario.alto, "ajeno")

    r = await client.post("/proyectos", json={"name": "Proyecto de prueba"}, headers=dit.headers)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    for investigador in (a, b):
        r = await client.post(f"/proyectos/{pid}/miembros", json={"user_id": str(investigador.id)}, headers=dit.headers)
        assert r.status_code == 201, r.text
    r = await client.post(f"/proyectos/{pid}/miembros/{b.id}/retirar", headers=dit.headers)
    assert r.status_code == 200, r.text

    return SimpleNamespace(ti=ti, dit=dit, a=a, b=b, c=c, pid=pid)


@pytest_asyncio.fixture
async def nuevo_proyecto(client, escenario):
    """Devuelve una función que crea otro proyecto con los mismos miembros (a activo, b retirado)."""

    async def _crear(nombre="Otro proyecto") -> str:
        r = await client.post("/proyectos", json={"name": nombre}, headers=escenario.dit.headers)
        assert r.status_code == 201, r.text
        pid = r.json()["id"]
        for investigador in (escenario.a, escenario.b):
            await client.post(f"/proyectos/{pid}/miembros", json={"user_id": str(investigador.id)}, headers=escenario.dit.headers)
        await client.post(f"/proyectos/{pid}/miembros/{escenario.b.id}/retirar", headers=escenario.dit.headers)
        return pid

    return _crear
