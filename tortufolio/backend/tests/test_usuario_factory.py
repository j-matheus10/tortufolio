"""Tests de la fábrica de usuarios (services/usuario_factory.py) y de su uso en seed.py.

Son livianos: la fábrica no toca la base de datos, así que casi todo se prueba sin llamar a la API.
Que register y POST /usuarios sigan funcionando igual ya lo comprueban test_auth.py y test_usuarios.py.
"""
import pytest
from sqlalchemy import select

from app.core.enums import Facultad, RolUsuario
from app.core.security import verify_password
from app.services.usuario_factory import (
    FabricaInvestigador, FabricaMiembroDIT, FabricaTI, UsuarioFactory, fabrica_para,
)

DATOS = dict(email="  Ana.Perez@UAHurtado.CL ", password="Clave12345", full_name="Ana Pérez")


# --- Qué fábrica corresponde a cada rol ---

@pytest.mark.parametrize("rol, clase", [
    (RolUsuario.alto, FabricaInvestigador),
    (RolUsuario.medio, FabricaMiembroDIT),
    (RolUsuario.bajo, FabricaTI),
])
def test_fabrica_para_devuelve_la_del_rol(rol, clase):
    fabrica = fabrica_para(rol)
    assert isinstance(fabrica, clase)
    assert fabrica.rol == rol


def test_la_base_no_se_puede_instanciar():
    # Es abstracta: sin rol no tiene sentido fabricar nada.
    with pytest.raises(TypeError):
        UsuarioFactory()


# --- Lo que fabrica ---

@pytest.mark.parametrize("rol", list(RolUsuario))
def test_crea_usuario_con_el_rol_correcto(rol):
    user = fabrica_para(rol).crear(**DATOS, facultad=Facultad.derecho)
    assert user.rol == rol
    assert user.facultad == Facultad.derecho
    assert user.full_name == "Ana Pérez"


def test_normaliza_el_correo():
    user = fabrica_para(RolUsuario.alto).crear(**DATOS, facultad=Facultad.educacion)
    assert user.email == "ana.perez@uahurtado.cl"          # sin espacios y en minúsculas


def test_guarda_el_hash_y_no_la_contrasena():
    user = fabrica_para(RolUsuario.alto).crear(**DATOS, facultad=Facultad.educacion)
    assert user.hashed_password != "Clave12345"
    assert verify_password("Clave12345", user.hashed_password)


def test_updated_by_solo_si_se_indica():
    fabrica = fabrica_para(RolUsuario.medio)
    sin = fabrica.crear(**DATOS, facultad=Facultad.derecho)
    con = fabrica.crear(**DATOS, facultad=Facultad.derecho, updated_by="abc")
    assert sin.updated_by is None
    assert con.updated_by == "abc"


# --- Facultad ---

def test_ti_sin_facultad_queda_en_ingenieria():
    assert fabrica_para(RolUsuario.bajo).crear(**DATOS).facultad == Facultad.ingenieria


def test_ti_con_facultad_respeta_la_indicada():
    user = fabrica_para(RolUsuario.bajo).crear(**DATOS, facultad=Facultad.derecho)
    assert user.facultad == Facultad.derecho


@pytest.mark.parametrize("rol", [RolUsuario.alto, RolUsuario.medio])
def test_investigador_y_dit_exigen_facultad(rol):
    with pytest.raises(ValueError):
        fabrica_para(rol).crear(**DATOS)


# --- seed.py usa la fábrica de TI ---

async def test_seed_crea_el_ti_inicial_una_sola_vez(monkeypatch, capsys):
    from app.core.database import async_session
    from app.models import User
    from app.seed import crear_ti_inicial

    monkeypatch.setenv("TI_EMAIL", "Admin@UAHurtado.cl")
    monkeypatch.setenv("TI_PASSWORD", "ClaveTI12345")
    monkeypatch.setenv("TI_NOMBRE", "Admin Inicial")

    await crear_ti_inicial()
    await crear_ti_inicial()               # segunda vez: no debe crear otro

    async with async_session() as db:
        usuarios = (await db.execute(select(User))).scalars().all()
    assert len(usuarios) == 1
    ti = usuarios[0]
    assert ti.email == "admin@uahurtado.cl"
    assert ti.rol == RolUsuario.bajo
    assert ti.facultad == Facultad.ingenieria
    assert ti.updated_by == "seed"
    assert verify_password("ClaveTI12345", ti.hashed_password)
    assert "Ya existe un usuario TI" in capsys.readouterr().out
