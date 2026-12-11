"""Tests de las piezas que salieron de los routers en el refactor SOLID: estados del newsletter, redactores de
eventos, reglas de la línea de tiempo, encapsulado de 'en curso' y la regla de visibilidad de proyectos."""
import uuid
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from app.core.database import async_session
from app.core.dependencias import GESTORES
from app.core.enums import EstadoDestinatario, EstadoDocumentacion, EstadoProyecto, RolUsuario
from app.models import Project, User
from app.models.newsletter import NewsletterDestinatario
from app.schemas.dashboard import ProyectoLinea
from app.services import linea_tiempo, newsletter as envios
from app.services.eventos import _REDACTORES, Evento, TipoEvento, _redactar
from app.services.permisos import get_visible_project


# --- Estados del newsletter (enum en vez de textos sueltos) ---

def test_los_estados_del_destinatario_valen_lo_mismo_que_antes():
    assert [e.value for e in EstadoDestinatario] == ["pendiente", "enviado", "fallido"]
    assert EstadoDestinatario.enviado == "enviado"           # es un str: compara igual que el texto de siempre


def test_la_restriccion_de_la_base_sale_del_enum_y_no_cambia():
    restriccion = next(c for c in NewsletterDestinatario.__table__.constraints if c.name == "ck_destinatario_estado")
    assert str(restriccion.sqltext) == "estado IN ('pendiente', 'enviado', 'fallido')"


async def test_la_base_sigue_rechazando_un_estado_inventado(client, escenario):
    from sqlalchemy.exc import IntegrityError
    async with async_session() as db:
        with pytest.raises(IntegrityError):
            await db.execute(text(
                "INSERT INTO newsletter_destinatarios (newsletter_id, user_id, email, estado) "
                "VALUES (gen_random_uuid(), gen_random_uuid(), 'x@x.cl', 'inventado')"
            ))


# --- 'En curso' del newsletter, encapsulado ---

def test_marcar_y_consultar_en_curso():
    nid = uuid.uuid4()
    assert envios.esta_en_curso(nid) is False
    envios.marcar_en_curso(nid)
    try:
        assert envios.esta_en_curso(nid) is True
        assert nid in envios.en_curso
    finally:
        envios.en_curso.discard(nid)


# --- Redactores de eventos: una función por tipo ---

def _evento(tipo, **extra):
    return Evento(tipo=tipo, project_id=uuid.uuid4(), project_nombre="Proy", actor_id=uuid.uuid4(),
                  actor_nombre="Ana", documento=extra.get("documento"), version=extra.get("version"),
                  estado=extra.get("estado"))


def test_todo_tipo_de_evento_tiene_su_redactor():
    """Si se agrega un TipoEvento y se olvida su redactor, este test avisa antes de que falle un envío."""
    assert set(_REDACTORES) == set(TipoEvento)


@pytest.mark.parametrize("tipo, extra, en_asunto, en_frase", [
    (TipoEvento.DOCUMENTO_NUEVO, {"documento": "acta.pdf"}, "Nuevo documento", "subió el documento «acta.pdf»"),
    (TipoEvento.DOCUMENTO_VERSION, {"documento": "acta.pdf", "version": 3}, "Nueva versión", "versión 3"),
    (TipoEvento.ESTADO_DOCUMENTACION, {"estado": "en_revision"}, "En revisión", "a: En revisión"),
])
def test_cada_redactor_arma_asunto_y_frase(tipo, extra, en_asunto, en_frase):
    asunto, frase = _redactar(_evento(tipo, **extra))
    assert en_asunto in asunto and "Proy" in asunto
    assert en_frase in frase and "Ana" in frase


# --- Reglas de la línea de tiempo (ya fuera del router) ---

HOY = date(2026, 12, 11)


@pytest.mark.parametrize("estado, inicio, fase", [
    (EstadoProyecto.cerrado, None, "pasado"),
    (EstadoProyecto.cerrado, date(2030, 1, 1), "pasado"),
    (EstadoProyecto.activo, date(2026, 12, 12), "futuro"),
    (EstadoProyecto.activo, HOY, "actual"),               # el que empieza hoy ya es actual
    (EstadoProyecto.activo, None, "actual"),
])
def test_clasificar(estado, inicio, fase):
    assert linea_tiempo.clasificar(estado, inicio, HOY) == fase


@pytest.mark.parametrize("estado, termino, atrasado", [
    (EstadoProyecto.activo, date(2026, 12, 10), True),
    (EstadoProyecto.activo, HOY, False),                  # el día del término todavía está a tiempo
    (EstadoProyecto.activo, None, False),
    (EstadoProyecto.cerrado, date(2020, 1, 1), False),
])
def test_esta_atrasado(estado, termino, atrasado):
    assert linea_tiempo.esta_atrasado(estado, termino, HOY) is atrasado


def _linea(nombre, fin=None):
    return ProyectoLinea(id=uuid.uuid4(), name=nombre, start_date=None, end_date=fin, status=EstadoProyecto.activo,
                         estado_documentacion=EstadoDocumentacion.sin_iniciar, atrasado=False, porcentaje_avance=None)


def test_clave_orden_pone_los_sin_fecha_al_final_y_respeta_el_sentido():
    a, b, sin = _linea("a", date(2026, 1, 1)), _linea("b", date(2026, 6, 1)), _linea("c")
    asc = sorted([sin, b, a], key=lambda p: linea_tiempo.clave_orden(p.end_date, False, p))
    desc = sorted([sin, a, b], key=lambda p: linea_tiempo.clave_orden(p.end_date, True, p))
    assert [p.name for p in asc] == ["a", "b", "c"]
    assert [p.name for p in desc] == ["b", "a", "c"]


# --- Regla de visibilidad de proyectos (ahora en services/permisos.py) ---

async def _usuario(u) -> User:
    async with async_session() as db:
        return (await db.execute(select(User).where(User.id == u.id))).scalar_one()


@pytest.mark.parametrize("quien, ve", [("ti", True), ("dit", True), ("a", True), ("b", True), ("c", False)])
async def test_get_visible_project_segun_el_rol_y_la_participacion(escenario, quien, ve):
    async with async_session() as db:
        usuario = await _usuario(getattr(escenario, quien))
        if ve:
            assert str((await get_visible_project(db, uuid.UUID(escenario.pid), usuario)).id) == escenario.pid
        else:
            with pytest.raises(HTTPException) as error:
                await get_visible_project(db, uuid.UUID(escenario.pid), usuario)
            assert error.value.status_code == 404


async def test_un_proyecto_archivado_lo_ve_el_gestor_pero_no_el_investigador(client, escenario):
    assert (await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)).status_code == 200
    async with async_session() as db:
        assert await get_visible_project(db, uuid.UUID(escenario.pid), await _usuario(escenario.dit))
        with pytest.raises(HTTPException) as error:
            await get_visible_project(db, uuid.UUID(escenario.pid), await _usuario(escenario.a))
        assert error.value.status_code == 404


async def test_un_proyecto_que_no_existe_es_404(escenario):
    async with async_session() as db:
        with pytest.raises(HTTPException) as error:
            await get_visible_project(db, uuid.uuid4(), await _usuario(escenario.dit))
        assert error.value.status_code == 404 and error.value.detail == "Proyecto no encontrado"


# --- Dependencias compartidas ---

def test_gestores_son_dit_y_ti():
    assert set(GESTORES) == {RolUsuario.medio, RolUsuario.bajo}
