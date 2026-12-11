"""Tests del Observer (services/eventos.py): avisos por correo a los miembros activos de un proyecto.
El buzón en memoria es la fixture automática `avisos` de conftest.py: nada sale a internet."""
import logging

import pytest
from sqlalchemy import update

from app.core.database import async_session
from app.core.enums import RolUsuario
from app.models import User
from app.services.eventos import BusDeEventos, Evento, Observador, TipoEvento, _una_linea
from tests.helpers import pdf, subir, subir_version


@pytest.fixture(autouse=True)
def logger_activo():
    """Alembic (alembic/env.py) llama a fileConfig, que por defecto APAGA los loggers que ya existían, y este
    archivo importa eventos.py al cargarse, antes de las migraciones. Solo en los tests: en el servidor las
    migraciones corren en otro proceso. Se vuelve a encender para poder comprobar los avisos del log."""
    logging.getLogger("tortufolio.eventos").disabled = False


@pytest.fixture
def otro_miembro(client, escenario, crear_usuario):
    """Devuelve una función que crea un investigador y lo asigna al proyecto del escenario."""
    async def _crear(nombre="otro"):
        u = await crear_usuario(RolUsuario.alto, nombre)
        r = await client.post(f"/proyectos/{escenario.pid}/miembros", json={"user_id": str(u.id)}, headers=escenario.dit.headers)
        assert r.status_code == 201, r.text
        return u
    return _crear


# --- Documento nuevo ---

async def test_documento_nuevo_avisa_a_los_miembros_activos(client, escenario, avisos):
    r = await subir(client, escenario.pid, "informe.pdf", pdf(), escenario.dit.headers)
    assert r.status_code == 201, r.text

    # Solo el investigador activo: no el retirado (b), ni el ajeno (c), ni quien subió el archivo (dit).
    assert [m[0] for m in avisos] == [escenario.a.email]
    _, asunto, cuerpo = avisos[0]
    assert "Nuevo documento" in asunto and "Proyecto de prueba" in asunto
    assert "Hola activo" in cuerpo and "informe.pdf" in cuerpo and "dit" in cuerpo


async def test_el_autor_no_recibe_su_propio_aviso(client, escenario, otro_miembro, avisos):
    d = await otro_miembro("companero")
    r = await subir(client, escenario.pid, "mio.pdf", pdf(), escenario.a.headers)    # sube el investigador a
    assert r.status_code == 201, r.text
    assert [m[0] for m in avisos] == [d.email]                                        # avisa al compañero, no a sí mismo


async def test_cuenta_desactivada_no_recibe(client, escenario, otro_miembro, avisos):
    d = await otro_miembro("inactivo")
    async with async_session() as db:
        await db.execute(update(User).where(User.id == d.id).values(is_active=False))
        await db.commit()
    await subir(client, escenario.pid, "x.pdf", pdf(), escenario.dit.headers)
    assert [m[0] for m in avisos] == [escenario.a.email]


async def test_si_la_subida_falla_no_se_avisa(client, escenario, avisos):
    r = await subir(client, escenario.pid, "virus.exe", b"x", escenario.dit.headers)   # extensión no permitida
    assert r.status_code == 415
    r = await subir(client, escenario.pid, "x.pdf", pdf(), escenario.c.headers)        # investigador ajeno
    assert r.status_code == 404
    assert avisos == []


async def test_no_avisa_a_miembros_de_otro_proyecto(client, escenario, crear_usuario, avisos):
    ajeno = await crear_usuario(RolUsuario.alto, "otroproyecto")
    r = await client.post("/proyectos", json={"name": "Otro proyecto"}, headers=escenario.dit.headers)
    otro = r.json()["id"]
    r = await client.post(f"/proyectos/{otro}/miembros", json={"user_id": str(ajeno.id)}, headers=escenario.dit.headers)
    assert r.status_code == 201, r.text

    await subir(client, escenario.pid, "x.pdf", pdf(), escenario.dit.headers)
    assert [m[0] for m in avisos] == [escenario.a.email]            # el miembro de "Otro proyecto" no se entera


async def test_el_asunto_no_lleva_saltos_de_linea(client, escenario, avisos):
    r = await client.patch(f"/proyectos/{escenario.pid}", json={"name": "Proyecto\nconfidencial"}, headers=escenario.dit.headers)
    assert r.status_code == 200, r.text
    r = await client.put(f"/proyectos/{escenario.pid}/estado-documentacion", json={"estado": "aprobada"}, headers=escenario.dit.headers)
    assert r.status_code == 200, r.text
    assert "\n" not in avisos[0][1] and "Proyecto confidencial" in avisos[0][1]


# --- Versión nueva ---

async def test_version_nueva_avisa_con_el_numero(client, escenario, avisos):
    doc = (await subir(client, escenario.pid, "plan.pdf", pdf(), escenario.dit.headers)).json()
    avisos.clear()
    r = await subir_version(client, doc["id"], "plan.pdf", pdf(marca=b"y"), escenario.dit.headers)
    assert r.status_code == 201, r.text
    assert [m[0] for m in avisos] == [escenario.a.email]
    _, asunto, cuerpo = avisos[0]
    assert "Nueva versión" in asunto and "plan.pdf" in asunto
    assert "versión 2" in cuerpo


# --- Cambio de estado ---

async def test_cambio_de_estado_avisa_y_repetirlo_no(client, escenario, avisos):
    url = f"/proyectos/{escenario.pid}/estado-documentacion"
    r = await client.put(url, json={"estado": "en_revision"}, headers=escenario.dit.headers)
    assert r.status_code == 200, r.text
    assert [m[0] for m in avisos] == [escenario.a.email]
    assert "En revisión" in avisos[0][1] and "En revisión" in avisos[0][2]

    r = await client.put(url, json={"estado": "en_revision"}, headers=escenario.dit.headers)    # mismo estado
    assert r.status_code == 200
    assert len(avisos) == 1                                                                        # sin aviso nuevo

    r = await client.put(url, json={"estado": "en_revision"}, headers=escenario.a.headers)      # investigador: 403
    assert r.status_code == 403
    assert len(avisos) == 1


# --- Un correo caído no rompe nada ---

async def test_un_correo_fallido_se_registra_y_los_demas_llegan(client, escenario, otro_miembro, avisos, caplog):
    d = await otro_miembro("companero")
    avisos.fallan = {escenario.a.email}                    # al investigador a no le llega
    with caplog.at_level(logging.WARNING, logger="tortufolio.eventos"):
        r = await subir(client, escenario.pid, "x.pdf", pdf(), escenario.dit.headers)

    assert r.status_code == 201, r.text                     # la subida salió bien igual
    assert [m[0] for m in avisos] == [d.email]              # el otro destinatario sí recibió el suyo
    assert "No se pudo enviar el aviso" in caplog.text
    assert escenario.a.email not in caplog.text             # el correo del usuario no se escribe en el log


# --- El bus ---

def _evento(tipo=TipoEvento.DOCUMENTO_NUEVO) -> Evento:
    import uuid
    return Evento(tipo, uuid.uuid4(), "P", uuid.uuid4(), "Ana", documento="a.pdf")


class _Anota(Observador):
    def __init__(self):
        self.recibidos = []

    async def actualizar(self, evento):
        self.recibidos.append(evento)


class _Falla(Observador):
    async def actualizar(self, evento):
        raise RuntimeError("boom")


async def test_bus_avisa_solo_a_los_suscritos_a_ese_tipo():
    bus, doc, estado = BusDeEventos(), _Anota(), _Anota()
    bus.suscribir(TipoEvento.DOCUMENTO_NUEVO, doc)
    bus.suscribir(TipoEvento.ESTADO_DOCUMENTACION, estado)
    ev = _evento()
    await bus.publicar(ev)
    assert doc.recibidos == [ev] and estado.recibidos == []


async def test_bus_suscribir_dos_veces_no_duplica():
    bus, obs = BusDeEventos(), _Anota()
    bus.suscribir(TipoEvento.DOCUMENTO_NUEVO, obs)
    bus.suscribir(TipoEvento.DOCUMENTO_NUEVO, obs)
    await bus.publicar(_evento())
    assert len(obs.recibidos) == 1


async def test_bus_sin_suscriptores_no_hace_nada():
    await BusDeEventos().publicar(_evento())               # no lanza error


async def test_un_observador_que_falla_no_impide_avisar_al_siguiente(caplog):
    bus, bueno = BusDeEventos(), _Anota()
    bus.suscribir(TipoEvento.DOCUMENTO_NUEVO, _Falla())
    bus.suscribir(TipoEvento.DOCUMENTO_NUEVO, bueno)
    with caplog.at_level(logging.WARNING, logger="tortufolio.eventos"):
        await bus.publicar(_evento())
    assert len(bueno.recibidos) == 1
    assert "RuntimeError" in caplog.text


def test_el_asunto_va_en_una_sola_linea():
    assert _una_linea("Proyecto\nA  B\r\nC") == "Proyecto A B C"
