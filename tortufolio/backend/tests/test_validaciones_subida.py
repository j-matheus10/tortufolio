"""Tests de la cadena de validaciones de subida (services/validaciones_subida.py, patrón Chain of Responsibility).

Se prueba cada eslabón por separado, el ORDEN de la cadena y que el primer fallo corte el recorrido.
Que los endpoints respondan los mismos códigos de siempre lo siguen comprobando test_documentos.py y compañía."""
import io
import uuid

import pytest
from fastapi import HTTPException, UploadFile
from sqlalchemy import select

from app.core.database import async_session
from app.core.enums import EstadoProyecto
from app.models import Project, User
from app.services import validaciones_subida as vs
from app.services.validaciones_subida import (
    CADENA_DE_SUBIDA,
    SolicitudDeSubida,
    ValidarCupo,
    ValidarExtension,
    ValidarNombre,
    ValidarPermiso,
    ValidarProyectoNoArchivado,
    ValidarProyectoNoCerrado,
    validar_subida,
)
from tests.helpers import pdf, subir


def _archivo(nombre: str | None = "informe.pdf") -> UploadFile:
    return UploadFile(file=io.BytesIO(b"%PDF-1.4"), filename=nombre)


async def _solicitud(db, escenario, quien, nombre="informe.pdf") -> SolicitudDeSubida:
    usuario = (await db.execute(select(User).where(User.id == quien.id))).scalar_one()
    proyecto = (await db.execute(select(Project).where(Project.id == uuid.UUID(escenario.pid)))).scalar_one()
    return SolicitudDeSubida(db=db, proyecto=proyecto, usuario=usuario, archivo=_archivo(nombre))


async def _falla(eslabon, solicitud) -> HTTPException:
    with pytest.raises(HTTPException) as error:
        await eslabon.validar(solicitud)
    return error.value


# --- La cadena en sí ---

def test_la_cadena_tiene_los_seis_eslabones_en_este_orden():
    """El orden es parte de la regla: el cupo va último porque bloquea la fila del proyecto."""
    assert [type(e) for e in CADENA_DE_SUBIDA] == [
        ValidarPermiso, ValidarProyectoNoArchivado, ValidarProyectoNoCerrado,
        ValidarNombre, ValidarExtension, ValidarCupo,
    ]


async def test_una_subida_correcta_pasa_toda_la_cadena_y_deja_nombre_y_extension(escenario):
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.a, nombre=r"C:\Users\ana\Informe Final.PDF")
        await validar_subida(solicitud)
        assert solicitud.nombre == "Informe Final.PDF"
        assert solicitud.extension == "pdf"


async def test_el_primer_eslabon_que_falla_corta_la_cadena(monkeypatch):
    llamados = []

    class Espia(vs.Eslabon):
        def __init__(self, nombre, falla=False):
            self.nombre, self.falla = nombre, falla

        async def validar(self, solicitud):
            llamados.append(self.nombre)
            if self.falla:
                raise HTTPException(status_code=418, detail=self.nombre)

    monkeypatch.setattr(vs, "CADENA_DE_SUBIDA", (Espia("uno"), Espia("dos", falla=True), Espia("tres")))
    with pytest.raises(HTTPException) as error:
        await validar_subida(None)
    assert error.value.detail == "dos"
    assert llamados == ["uno", "dos"]            # el tercero ni se miró


async def test_cuando_fallan_varias_reglas_se_informa_la_primera_de_la_cadena(escenario):
    """Proyecto archivado Y archivo sin nombre: responde lo del proyecto (409), no lo del nombre (400)."""
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.dit, nombre=None)
        solicitud.proyecto.archivado_en = solicitud.proyecto.created_at
        with pytest.raises(HTTPException) as error:
            await validar_subida(solicitud)
        assert error.value.status_code == 409 and "archivado" in error.value.detail


async def test_el_permiso_se_revisa_antes_que_el_estado_del_proyecto(escenario):
    """Retirado en un proyecto archivado: 403 (permiso), no 409."""
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.b)
        solicitud.proyecto.archivado_en = solicitud.proyecto.created_at
        with pytest.raises(HTTPException) as error:
            await validar_subida(solicitud)
        assert error.value.status_code == 403


# --- Cada eslabón ---

@pytest.mark.parametrize("quien, pasa", [("a", True), ("dit", True), ("ti", True), ("b", False), ("c", False)])
async def test_permiso(escenario, quien, pasa):
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, getattr(escenario, quien))
        if pasa:
            await ValidarPermiso().validar(solicitud)
        else:
            error = await _falla(ValidarPermiso(), solicitud)
            assert error.status_code == 403 and "Ya no participas" in error.detail


async def test_proyecto_archivado(escenario):
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.dit)
        await ValidarProyectoNoArchivado().validar(solicitud)                 # activo: pasa
        solicitud.proyecto.archivado_en = solicitud.proyecto.created_at
        error = await _falla(ValidarProyectoNoArchivado(), solicitud)
        assert (error.status_code, error.detail) == (409, "El proyecto está archivado")


async def test_proyecto_cerrado(escenario):
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.dit)
        await ValidarProyectoNoCerrado().validar(solicitud)
        solicitud.proyecto.status = EstadoProyecto.cerrado
        error = await _falla(ValidarProyectoNoCerrado(), solicitud)
        assert (error.status_code, error.detail) == (409, "El proyecto está cerrado")


@pytest.mark.parametrize("nombre", [None, "", "   ", "\\", "/"])
async def test_nombre_vacio_es_400(escenario, nombre):
    async with async_session() as db:
        error = await _falla(ValidarNombre(), await _solicitud(db, escenario, escenario.dit, nombre=nombre))
        assert (error.status_code, error.detail) == (400, "El archivo no tiene nombre")


async def test_nombre_valido_queda_limpio_en_la_solicitud(escenario):
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.dit, nombre="C:\\x\\acta.docx")
        await ValidarNombre().validar(solicitud)
        assert solicitud.nombre == "acta.docx"


@pytest.mark.parametrize("nombre, ext", [("a.pdf", "pdf"), ("a.DOCX", "docx"), ("a.xlsx", "xlsx"), ("a.pptx", "pptx"), ("a.jpg", "jpg")])
async def test_extensiones_permitidas(escenario, nombre, ext):
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.dit, nombre=nombre)
        solicitud.nombre = nombre
        await ValidarExtension().validar(solicitud)
        assert solicitud.extension == ext


@pytest.mark.parametrize("nombre", ["virus.exe", "sin_extension", "script.py", "foto.png"])
async def test_extension_no_permitida_es_415(escenario, nombre):
    async with async_session() as db:
        solicitud = await _solicitud(db, escenario, escenario.dit, nombre=nombre)
        solicitud.nombre = nombre
        error = await _falla(ValidarExtension(), solicitud)
        assert error.status_code == 415 and solicitud.extension == ""


async def test_cupo_lleno_es_409_y_con_lugar_pasa(client, escenario, monkeypatch):
    monkeypatch.setattr(vs, "MAX_ARCHIVOS", 2)                         # con el límite real habría que subir 15 archivos
    async with async_session() as db:
        await ValidarCupo().validar(await _solicitud(db, escenario, escenario.dit))     # 0 de 2: pasa
    for n in range(2):
        assert (await subir(client, escenario.pid, f"d{n}.pdf", pdf(), escenario.dit.headers)).status_code == 201
    async with async_session() as db:
        error = await _falla(ValidarCupo(), await _solicitud(db, escenario, escenario.dit))
        assert error.status_code == 409 and "2 archivos" in error.detail


async def test_el_cupo_solo_cuenta_archivos_activos(client, escenario, monkeypatch):
    monkeypatch.setattr(vs, "MAX_ARCHIVOS", 1)
    r = await subir(client, escenario.pid, "uno.pdf", pdf(), escenario.dit.headers)
    assert (await client.post(f"/documentos/{r.json()['id']}/archivar", headers=escenario.dit.headers)).status_code == 200
    async with async_session() as db:
        await ValidarCupo().validar(await _solicitud(db, escenario, escenario.dit))     # el archivado ya no ocupa lugar


# --- Las plantillas reutilizan los eslabones de nombre y extensión ---

from app.services.validaciones_subida import CADENA_DE_PLANTILLA, SolicitudDeArchivo, validar_plantilla  # noqa: E402


def test_la_cadena_de_plantilla_son_solo_nombre_y_extension():
    assert [type(e) for e in CADENA_DE_PLANTILLA] == [ValidarNombre, ValidarExtension]


async def test_plantilla_valida_deja_nombre_y_extension():
    solicitud = SolicitudDeArchivo(archivo=_archivo(r"C:\docs\Formato Acta.DOCX"))
    await validar_plantilla(solicitud)
    assert (solicitud.nombre, solicitud.extension) == ("Formato Acta.DOCX", "docx")


async def test_plantilla_sin_nombre_es_400_y_extension_mala_es_415():
    with pytest.raises(HTTPException) as sin_nombre:
        await validar_plantilla(SolicitudDeArchivo(archivo=_archivo(None)))
    assert sin_nombre.value.status_code == 400
    with pytest.raises(HTTPException) as mala:
        await validar_plantilla(SolicitudDeArchivo(archivo=_archivo("virus.exe")))
    assert mala.value.status_code == 415


async def test_la_solicitud_de_subida_es_una_solicitud_de_archivo(escenario):
    """Los eslabones de nombre y extensión aceptan las dos porque la de subida hereda de la de archivo."""
    async with async_session() as db:
        assert isinstance(await _solicitud(db, escenario, escenario.a), SolicitudDeArchivo)
