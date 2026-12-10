"""Tests de los endpoints de documentos (routers/documentos.py), contra PostgreSQL real."""
import asyncio
import io
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from unittest import mock
from urllib.parse import unquote

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session
from app.models import Document
from tests.helpers import archivos_en_disco, pdf, subir, subir_version

MB10 = 10 * 1024 * 1024


# =====================================================================================
# Subida y permisos por rol
# =====================================================================================

async def test_dit_sube_pdf_y_se_registra_todo(client, escenario, almacenamiento):
    r = await subir(client, escenario.pid, "informe.pdf", pdf(200), escenario.dit.headers)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["version"] == 1 and doc["file_type"] == "pdf" and doc["file_size"] == len(pdf(200))
    assert doc["archivado_en"] is None
    # RS-04: queda registrado quién y cuándo
    assert doc["uploaded_by"] == str(escenario.dit.id) and doc["uploader"]["full_name"] == "dit"
    assert doc["created_at"]
    # La respuesta no expone la ruta interna ni el correo de quien subió
    assert "file_path" not in doc and "email" not in doc["uploader"]

    # En disco: un solo archivo con nombre UUID, no el original
    en_disco = archivos_en_disco(almacenamiento, escenario.pid)
    assert len(en_disco) == 1 and en_disco[0].endswith(".pdf") and "informe" not in en_disco[0]

    # En la BD: ruta relativa, y updated_by = quien subió
    async with async_session() as db:
        fila = (await db.execute(select(Document).where(Document.id == uuid.UUID(doc["id"])))).scalar_one()
    assert fila.file_path == f"proyectos/{escenario.pid}/{en_disco[0]}"
    assert fila.updated_by == str(escenario.dit.id)


@pytest.mark.parametrize("quien", ["ti", "dit", "a"])
async def test_pueden_subir_ti_dit_e_investigador_activo(client, escenario, quien):
    r = await subir(client, escenario.pid, "x.pdf", pdf(), getattr(escenario, quien).headers)
    assert r.status_code == 201, r.text


async def test_investigador_retirado_no_puede_subir(client, escenario):
    r = await subir(client, escenario.pid, "x.pdf", pdf(), escenario.b.headers)
    assert r.status_code == 403
    assert "Ya no participas" in r.json()["detail"]


async def test_investigador_sin_relacion_recibe_404(client, escenario):
    r = await subir(client, escenario.pid, "x.pdf", pdf(), escenario.c.headers)
    assert r.status_code == 404         # 404 y no 403: no se revela que el proyecto existe


async def test_subir_sin_token_da_401(client, escenario):
    r = await client.post(f"/proyectos/{escenario.pid}/documentos", files={"archivo": ("a.pdf", pdf(), "application/pdf")})
    assert r.status_code == 401


async def test_subir_sin_el_campo_archivo_da_422(client, escenario):
    r = await client.post(f"/proyectos/{escenario.pid}/documentos", headers=escenario.dit.headers)
    assert r.status_code == 422


async def test_subir_a_proyecto_inexistente_da_404(client, escenario):
    r = await subir(client, str(uuid.uuid4()), "x.pdf", pdf(), escenario.dit.headers)
    assert r.status_code == 404


# =====================================================================================
# Validación de archivos (RS-09)
# =====================================================================================

@pytest.mark.parametrize("nombre, tipo", [
    ("a.pdf", "pdf"), ("a.docx", "docx"), ("a.xlsx", "xlsx"), ("a.pptx", "pptx"), ("a.jpg", "jpg"), ("MAYUS.PDF", "pdf"),
])
async def test_formatos_permitidos(client, escenario, nombre, tipo):
    r = await subir(client, escenario.pid, nombre, pdf(), escenario.dit.headers)
    assert r.status_code == 201 and r.json()["file_type"] == tipo


@pytest.mark.parametrize("nombre", ["virus.exe", "foto.jpeg", "sin_extension", "doc.pdf.exe", ".pdf", "nota.txt"])
async def test_formatos_no_permitidos_dan_415(client, escenario, nombre):
    r = await subir(client, escenario.pid, nombre, pdf(), escenario.dit.headers)
    assert r.status_code == 415


async def test_archivo_vacio_da_400(client, escenario):
    r = await subir(client, escenario.pid, "vacio.pdf", b"", escenario.dit.headers)
    assert r.status_code == 400


async def test_nombre_que_queda_vacio_al_sanitizar_da_400(client, escenario):
    r = await subir(client, escenario.pid, "...", pdf(), escenario.dit.headers)
    assert r.status_code == 400 and "nombre" in r.json()["detail"]


async def test_mas_de_10_mb_da_413_y_no_deja_basura(client, escenario, almacenamiento):
    r = await subir(client, escenario.pid, "grande.pdf", b"a" * (MB10 + 1), escenario.dit.headers)
    assert r.status_code == 413
    assert archivos_en_disco(almacenamiento, escenario.pid) == []


async def test_exactamente_10_mb_se_acepta(client, escenario):
    r = await subir(client, escenario.pid, "justo.pdf", b"a" * MB10, escenario.dit.headers)
    assert r.status_code == 201 and r.json()["file_size"] == MB10


@pytest.mark.parametrize("enviado, guardado", [
    ("C:\\Users\\ana\\Informe final.pdf", "Informe final.pdf"),
    ("..\\..\\etc\\passwd.pdf", "passwd.pdf"),
    ("raro<>:|?*.pdf", "raro______.pdf"),
    ("ñandú é.pdf", "ñandú é.pdf"),
])
async def test_el_nombre_se_sanitiza(client, escenario, almacenamiento, enviado, guardado):
    r = await subir(client, escenario.pid, enviado, pdf(), escenario.dit.headers)
    assert r.status_code == 201 and r.json()["filename"] == guardado
    # Nada se escribió fuera de la carpeta del proyecto
    todos = [p for p in almacenamiento.rglob("*") if p.is_file()]
    assert len(todos) == 1 and todos[0].parent == almacenamiento / "proyectos" / escenario.pid


async def test_fallo_de_la_bd_al_guardar_no_deja_archivo_huerfano(client, escenario, almacenamiento):
    original = AsyncSession.commit
    llamadas = {"n": 0}

    async def commit_que_falla_la_primera_vez(self, *args, **kwargs):
        llamadas["n"] += 1
        if llamadas["n"] == 1:
            raise RuntimeError("fallo simulado de la BD")
        return await original(self, *args, **kwargs)

    with mock.patch.object(AsyncSession, "commit", commit_que_falla_la_primera_vez):
        with pytest.raises(RuntimeError):                 # el error se propaga, no se oculta
            await subir(client, escenario.pid, "falla.pdf", pdf(), escenario.dit.headers)
    assert archivos_en_disco(almacenamiento, escenario.pid) == []     # el archivo escrito se borró


# =====================================================================================
# Listado y filtros (RS-03)
# =====================================================================================

@pytest.fixture
async def tres_docs(client, escenario):
    """Tres documentos de tipos y autores distintos: uno.pdf (dit), dos.xlsx (a), tres.jpg (dit)."""
    d1 = (await subir(client, escenario.pid, "uno.pdf", pdf(), escenario.dit.headers)).json()
    d2 = (await subir(client, escenario.pid, "dos.xlsx", b"PK\x03\x04", escenario.a.headers)).json()
    d3 = (await subir(client, escenario.pid, "tres.jpg", b"\xff\xd8\xff", escenario.dit.headers)).json()
    return d1, d2, d3


async def _nombres(client, pid, headers, consulta=""):
    r = await client.get(f"/proyectos/{pid}/documentos{consulta}", headers=headers)
    assert r.status_code == 200, r.text
    return [d["filename"] for d in r.json()]


async def test_listado_orden_mas_reciente_primero(client, escenario, tres_docs):
    assert await _nombres(client, escenario.pid, escenario.dit.headers) == ["tres.jpg", "dos.xlsx", "uno.pdf"]


async def test_filtro_por_tipo(client, escenario, tres_docs):
    assert await _nombres(client, escenario.pid, escenario.dit.headers, "?tipo=pdf") == ["uno.pdf"]
    assert await _nombres(client, escenario.pid, escenario.dit.headers, "?tipo=.XLSX") == ["dos.xlsx"]   # normaliza punto y mayúsculas


async def test_filtro_por_responsable(client, escenario, tres_docs):
    assert await _nombres(client, escenario.pid, escenario.dit.headers, f"?subido_por={escenario.a.id}") == ["dos.xlsx"]


async def test_filtro_por_fecha(client, escenario, tres_docs):
    hoy = datetime.now(timezone.utc).date()
    h = escenario.dit.headers
    assert len(await _nombres(client, escenario.pid, h, f"?desde={hoy}&hasta={hoy}")) == 3      # "hasta" incluye todo el día
    assert await _nombres(client, escenario.pid, h, f"?desde={hoy + timedelta(days=1)}") == []
    assert await _nombres(client, escenario.pid, h, f"?hasta={hoy - timedelta(days=1)}") == []


async def test_filtros_combinados(client, escenario, tres_docs):
    nombres = await _nombres(client, escenario.pid, escenario.dit.headers, f"?tipo=pdf&subido_por={escenario.a.id}")
    assert nombres == []      # el pdf lo subió dit, no a


async def test_fecha_invalida_da_422(client, escenario):
    r = await client.get(f"/proyectos/{escenario.pid}/documentos?desde=basura", headers=escenario.dit.headers)
    assert r.status_code == 422


async def test_visibilidad_del_listado(client, escenario, tres_docs):
    assert len(await _nombres(client, escenario.pid, escenario.a.headers)) == 3       # activo: ve
    assert len(await _nombres(client, escenario.pid, escenario.b.headers)) == 3       # retirado: ve (participó)
    r = await client.get(f"/proyectos/{escenario.pid}/documentos", headers=escenario.c.headers)
    assert r.status_code == 404                                                       # sin relación: no ve


async def test_listar_proyecto_inexistente_o_id_malo(client, escenario):
    r = await client.get(f"/proyectos/{uuid.uuid4()}/documentos", headers=escenario.dit.headers)
    assert r.status_code == 404
    r = await client.get("/proyectos/no-es-uuid/documentos", headers=escenario.dit.headers)
    assert r.status_code == 422


# =====================================================================================
# Descarga individual
# =====================================================================================

@pytest.mark.parametrize("quien", ["ti", "dit", "a", "b"])
async def test_descarga_ti_dit_activo_y_retirado(client, escenario, quien):
    contenido = pdf(300, b"q")
    doc = (await subir(client, escenario.pid, "descarga.pdf", contenido, escenario.dit.headers)).json()
    r = await client.get(f"/documentos/{doc['id']}/descargar", headers=getattr(escenario, quien).headers)
    assert r.status_code == 200 and r.content == contenido
    assert "attachment" in r.headers["content-disposition"] and "descarga.pdf" in r.headers["content-disposition"]
    assert r.headers["content-type"] == "application/pdf"


@pytest.mark.parametrize("nombre, mime", [
    ("a.jpg", "image/jpeg"),
    ("a.xlsx", "spreadsheetml"),
    ("a.docx", "wordprocessingml"),
    ("a.pptx", "presentationml"),
])
async def test_tipo_mime_de_la_descarga(client, escenario, nombre, mime):
    doc = (await subir(client, escenario.pid, nombre, pdf(), escenario.dit.headers)).json()
    r = await client.get(f"/documentos/{doc['id']}/descargar", headers=escenario.dit.headers)
    assert mime in r.headers["content-type"]


async def test_descarga_con_tildes_en_el_nombre(client, escenario):
    doc = (await subir(client, escenario.pid, "ñandú é.pdf", pdf(), escenario.dit.headers)).json()
    r = await client.get(f"/documentos/{doc['id']}/descargar", headers=escenario.dit.headers)
    assert r.status_code == 200 and "filename*=" in r.headers["content-disposition"]    # codificación RFC 5987


async def test_descarga_sin_relacion_o_inexistente_da_404(client, escenario):
    doc = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.dit.headers)).json()
    assert (await client.get(f"/documentos/{doc['id']}/descargar", headers=escenario.c.headers)).status_code == 404
    assert (await client.get(f"/documentos/{uuid.uuid4()}/descargar", headers=escenario.dit.headers)).status_code == 404


async def test_descarga_sin_token_da_401(client, escenario):
    doc = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.dit.headers)).json()
    assert (await client.get(f"/documentos/{doc['id']}/descargar")).status_code == 401


async def test_detalle_del_documento(client, escenario):
    doc = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.a.headers)).json()
    r = await client.get(f"/documentos/{doc['id']}", headers=escenario.a.headers)
    assert r.status_code == 200 and r.json()["filename"] == "a.pdf"


async def test_fila_existe_pero_archivo_falta_en_disco_da_404_claro(client, escenario, almacenamiento):
    doc = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.dit.headers)).json()
    for archivo in (almacenamiento / "proyectos" / escenario.pid).glob("*"):
        archivo.unlink()
    r = await client.get(f"/documentos/{doc['id']}/descargar", headers=escenario.dit.headers)
    assert r.status_code == 404 and "servidor" in r.json()["detail"]


# =====================================================================================
# Versiones
# =====================================================================================

async def test_nueva_version_comparte_grupo_y_suma_uno(client, escenario):
    v1 = (await subir(client, escenario.pid, "contrato.pdf", pdf(10, b"1"), escenario.a.headers)).json()
    r = await subir_version(client, v1["id"], "contrato_v2.pdf", pdf(10, b"2"), escenario.a.headers)
    v2 = r.json()
    assert r.status_code == 201 and v2["version"] == 2 and v2["version_group_id"] == v1["version_group_id"]
    assert v2["filename"] == "contrato_v2.pdf"                # cada versión conserva su propio nombre
    # el listado muestra solo la vigente
    r = await client.get(f"/proyectos/{escenario.pid}/documentos", headers=escenario.dit.headers)
    assert [d["version"] for d in r.json()] == [2]
    # el historial muestra todas, y la v1 sigue descargable con su contenido
    r = await client.get(f"/documentos/{v1['id']}/versiones", headers=escenario.a.headers)
    assert [d["version"] for d in r.json()] == [2, 1]
    r = await client.get(f"/documentos/{v1['id']}/descargar", headers=escenario.a.headers)
    assert r.content == pdf(10, b"1")


async def test_version_puede_cambiar_de_tipo(client, escenario):
    v1 = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.dit.headers)).json()
    r = await subir_version(client, v1["id"], "a.docx", b"PK\x03\x04", escenario.dit.headers)
    assert r.status_code == 201 and r.json()["file_type"] == "docx"


async def test_version_permisos_y_validacion(client, escenario):
    v1 = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.dit.headers)).json()
    assert (await subir_version(client, v1["id"], "b.pdf", pdf(), escenario.b.headers)).status_code == 403   # retirado
    assert (await subir_version(client, v1["id"], "b.pdf", pdf(), escenario.c.headers)).status_code == 404   # sin relación
    assert (await subir_version(client, v1["id"], "b.exe", pdf(), escenario.a.headers)).status_code == 415   # extensión
    assert (await subir_version(client, str(uuid.uuid4()), "b.pdf", pdf(), escenario.dit.headers)).status_code == 404


async def test_archivar_version_cambia_la_vigente(client, escenario):
    v1 = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.a.headers)).json()
    v2 = (await subir_version(client, v1["id"], "a2.pdf", pdf(), escenario.a.headers)).json()
    v3 = (await subir_version(client, v1["id"], "a3.docx", b"PK\x03\x04", escenario.dit.headers)).json()

    r = await client.post(f"/documentos/{v3['id']}/archivar", headers=escenario.dit.headers)
    assert r.status_code == 200 and r.json()["archivado_en"] is not None

    r = await client.get(f"/proyectos/{escenario.pid}/documentos", headers=escenario.dit.headers)
    assert [d["version"] for d in r.json()] == [2]                                    # la vigente pasa a ser la v2
    # el investigador no ve la archivada en el historial; la DIT sí
    r = await client.get(f"/documentos/{v1['id']}/versiones", headers=escenario.a.headers)
    assert [d["version"] for d in r.json()] == [2, 1]
    r = await client.get(f"/documentos/{v1['id']}/versiones", headers=escenario.dit.headers)
    assert [d["version"] for d in r.json()] == [3, 2, 1]

    # el siguiente número es 4: no se reutiliza el 3 aunque esté archivado
    r = await subir_version(client, v2["id"], "a4.pdf", pdf(), escenario.a.headers)
    assert r.status_code == 201 and r.json()["version"] == 4


async def test_documento_archivado_visibilidad(client, escenario):
    doc = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.a.headers)).json()
    await client.post(f"/documentos/{doc['id']}/archivar", headers=escenario.dit.headers)
    assert (await client.get(f"/documentos/{doc['id']}", headers=escenario.a.headers)).status_code == 404       # investigador: no
    assert (await client.get(f"/documentos/{doc['id']}", headers=escenario.dit.headers)).status_code == 200     # DIT: sí
    assert (await client.get(f"/documentos/{doc['id']}/descargar", headers=escenario.ti.headers)).status_code == 200
    assert (await client.get(f"/proyectos/{escenario.pid}/documentos", headers=escenario.dit.headers)).json() == []


async def test_archivar_reglas(client, escenario):
    doc = (await subir(client, escenario.pid, "a.pdf", pdf(), escenario.a.headers)).json()
    # el investigador no puede archivar (ni su propio documento)
    assert (await client.post(f"/documentos/{doc['id']}/archivar", headers=escenario.a.headers)).status_code == 403
    assert (await client.post(f"/documentos/{doc['id']}/archivar", headers=escenario.dit.headers)).status_code == 200
    # ya archivado: 409, y tampoco admite versiones nuevas
    assert (await client.post(f"/documentos/{doc['id']}/archivar", headers=escenario.dit.headers)).status_code == 409
    r = await subir_version(client, doc["id"], "n.pdf", pdf(), escenario.dit.headers)
    assert r.status_code == 409 and "archivado" in r.json()["detail"]
    # el archivo físico se conserva (borrado lógico)
    r = await client.get(f"/documentos/{doc['id']}/descargar", headers=escenario.dit.headers)
    assert r.status_code == 200


# =====================================================================================
# Límite de 15 archivos (RS-09): cuentan las versiones, no los archivados
# =====================================================================================

async def test_limite_de_15_archivos(client, escenario, almacenamiento):
    h = escenario.dit.headers
    ids = []
    for i in range(14):
        r = await subir(client, escenario.pid, f"d{i}.pdf", pdf(), h)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])

    # una versión nueva ocupa el cupo 15
    assert (await subir_version(client, ids[0], "d0_v2.pdf", pdf(), h)).status_code == 201

    # el 16 se rechaza, sea archivo nuevo o versión, y no deja archivo huérfano
    r = await subir(client, escenario.pid, "extra.pdf", pdf(), h)
    assert r.status_code == 409 and "15" in r.json()["detail"]
    assert (await subir_version(client, ids[1], "d1_v2.pdf", pdf(), h)).status_code == 409
    assert len(archivos_en_disco(almacenamiento, escenario.pid)) == 15

    # archivar uno libera un cupo
    await client.post(f"/documentos/{ids[2]}/archivar", headers=h)
    assert (await subir(client, escenario.pid, "extra.pdf", pdf(), h)).status_code == 201


async def test_limite_bajo_concurrencia(client, escenario, almacenamiento):
    """6 subidas SIMULTÁNEAS con 14 existentes: solo 1 puede entrar. Prueba el bloqueo del proyecto."""
    h = escenario.dit.headers
    for i in range(14):
        assert (await subir(client, escenario.pid, f"c{i}.pdf", pdf(), h)).status_code == 201

    respuestas = await asyncio.gather(*[subir(client, escenario.pid, f"carrera{i}.pdf", pdf(), h) for i in range(6)])
    assert sorted(r.status_code for r in respuestas) == [201] + [409] * 5

    async with async_session() as db:
        activos = (await db.execute(
            select(func.count()).select_from(Document).where(
                Document.project_id == uuid.UUID(escenario.pid), Document.archivado_en.is_(None))
        )).scalar_one()
    assert activos == 15
    assert len(archivos_en_disco(almacenamiento, escenario.pid)) == 15


async def test_versiones_simultaneas_no_repiten_numero(client, escenario):
    h = escenario.dit.headers
    base = (await subir(client, escenario.pid, "base.pdf", pdf(), h)).json()
    respuestas = await asyncio.gather(*[subir_version(client, base["id"], f"v{i}.pdf", pdf(), h) for i in range(5)])
    assert [r.status_code for r in respuestas] == [201] * 5          # ninguna revienta con un 500
    assert sorted(r.json()["version"] for r in respuestas) == [2, 3, 4, 5, 6]


# =====================================================================================
# Estado del proyecto: cerrado y archivado no aceptan subidas
# =====================================================================================

async def test_proyecto_cerrado_no_acepta_subidas_pero_si_lecturas(client, escenario):
    doc = (await subir(client, escenario.pid, "previo.pdf", pdf(), escenario.dit.headers)).json()
    r = await client.patch(f"/proyectos/{escenario.pid}", json={"status": "cerrado"}, headers=escenario.dit.headers)
    assert r.status_code == 200

    for quien in (escenario.dit, escenario.a):
        r = await subir(client, escenario.pid, "nuevo.pdf", pdf(), quien.headers)
        assert r.status_code == 409 and "cerrado" in r.json()["detail"]
    assert (await subir_version(client, doc["id"], "v2.pdf", pdf(), escenario.dit.headers)).status_code == 409

    assert len(await _nombres(client, escenario.pid, escenario.a.headers)) == 1                    # se listan
    assert (await client.get(f"/documentos/{doc['id']}/descargar", headers=escenario.a.headers)).status_code == 200

    # al reabrir se vuelve a poder subir
    await client.patch(f"/proyectos/{escenario.pid}", json={"status": "activo"}, headers=escenario.dit.headers)
    assert (await subir(client, escenario.pid, "nuevo.pdf", pdf(), escenario.dit.headers)).status_code == 201


async def test_proyecto_archivado(client, escenario):
    doc = (await subir(client, escenario.pid, "previo.pdf", pdf(), escenario.dit.headers)).json()
    assert (await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)).status_code == 200

    r = await subir(client, escenario.pid, "otro.pdf", pdf(), escenario.dit.headers)
    assert r.status_code == 409 and "archivado" in r.json()["detail"]
    assert (await subir(client, escenario.pid, "otro.pdf", pdf(), escenario.a.headers)).status_code == 404   # el investigador ya no lo ve
    assert (await client.get(f"/documentos/{doc['id']}", headers=escenario.a.headers)).status_code == 404
    assert (await client.get(f"/documentos/{doc['id']}", headers=escenario.dit.headers)).status_code == 200


# =====================================================================================
# Descarga masiva en ZIP (RS-18)
# =====================================================================================

async def test_zip_trae_solo_vigentes_con_nombres_unicos(client, escenario):
    h = escenario.dit.headers
    await subir(client, escenario.pid, "acta.pdf", pdf(20, b"A"), h)
    await subir(client, escenario.pid, "acta.pdf", pdf(20, b"B"), escenario.a.headers)     # mismo nombre, otro documento
    plan = (await subir(client, escenario.pid, "plan.pdf", pdf(20, b"1"), h)).json()
    await subir_version(client, plan["id"], "plan.pdf", pdf(20, b"2"), h)                  # solo la v2 debe ir al ZIP
    archivado = (await subir(client, escenario.pid, "archivado.pdf", pdf(), h)).json()
    await client.post(f"/documentos/{archivado['id']}/archivar", headers=h)

    r = await client.get(f"/proyectos/{escenario.pid}/documentos/descargar-todo", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    zip_ = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(zip_.namelist()) == ["acta (2).pdf", "acta.pdf", "plan.pdf"]
    assert zip_.read("plan.pdf") == b"%PDF-1.4\n" + b"2" * 20            # trae el contenido de la versión vigente
    assert zip_.testzip() is None                                         # ZIP íntegro


async def test_zip_nombre_sanitizado_y_temporal_borrado(client, escenario, tmp_path, monkeypatch):
    import tempfile

    carpeta_temporal = tmp_path / "temporales"
    carpeta_temporal.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(carpeta_temporal))      # el ZIP temporal se arma aquí

    await client.patch(f"/proyectos/{escenario.pid}", json={"name": "Informe: Final/2026"}, headers=escenario.dit.headers)
    await subir(client, escenario.pid, "a.pdf", pdf(), escenario.dit.headers)
    r = await client.get(f"/proyectos/{escenario.pid}/documentos/descargar-todo", headers=escenario.dit.headers)
    assert "Informe_ Final_2026.zip" in unquote(r.headers["content-disposition"])
    assert list(carpeta_temporal.glob("*.zip")) == []                     # se borró tras enviarlo


async def test_zip_permisos_y_casos_borde(client, escenario, almacenamiento):
    url = f"/proyectos/{escenario.pid}/documentos/descargar-todo"
    # vacío: 404
    assert (await client.get(url, headers=escenario.dit.headers)).status_code == 404
    await subir(client, escenario.pid, "a.pdf", pdf(), escenario.dit.headers)
    # TI y DIT sí; investigadores no (ni activo ni retirado)
    assert (await client.get(url, headers=escenario.ti.headers)).status_code == 200
    assert (await client.get(url, headers=escenario.dit.headers)).status_code == 200
    assert (await client.get(url, headers=escenario.a.headers)).status_code == 403
    assert (await client.get(url, headers=escenario.b.headers)).status_code == 403
    # si falta un archivo en disco: 404 claro, no un ZIP roto
    for archivo in (almacenamiento / "proyectos" / escenario.pid).glob("*"):
        archivo.unlink()
    assert (await client.get(url, headers=escenario.dit.headers)).status_code == 404


# =====================================================================================
# Archivados: listado y desarchivar
# =====================================================================================

async def test_listar_archivados_una_fila_por_version_y_orden(client, escenario):
    h = escenario.dit.headers
    d1 = (await subir(client, escenario.pid, "uno.pdf", pdf(), h)).json()
    v2 = (await subir_version(client, d1["id"], "uno2.pdf", pdf(), h)).json()
    d2 = (await subir(client, escenario.pid, "dos.pdf", pdf(), h)).json()
    await subir(client, escenario.pid, "vivo.pdf", pdf(), h)                   # este NO se archiva

    # se archivan en este orden: d1 (v1), d2, v2
    for d in (d1, d2, v2):
        assert (await client.post(f"/documentos/{d['id']}/archivar", headers=h)).status_code == 200

    r = await client.get(f"/proyectos/{escenario.pid}/documentos/archivados", headers=h)
    assert r.status_code == 200
    filas = r.json()
    # una fila por versión archivada (3), la archivada más recientemente primero; el vivo no aparece
    assert [f["id"] for f in filas] == [v2["id"], d2["id"], d1["id"]]
    assert all(f["archivado_en"] is not None for f in filas)
    assert "file_path" not in filas[0]
    # el TI también puede
    assert (await client.get(f"/proyectos/{escenario.pid}/documentos/archivados", headers=escenario.ti.headers)).status_code == 200


async def test_listar_archivados_permisos(client, escenario):
    url = f"/proyectos/{escenario.pid}/documentos/archivados"
    # el investigador (activo o retirado) no es gestor: 403
    assert (await client.get(url, headers=escenario.a.headers)).status_code == 403
    assert (await client.get(url, headers=escenario.b.headers)).status_code == 403
    # sin token: 401/403 según el esquema de seguridad, pero nunca 200
    assert (await client.get(url)).status_code in (401, 403)
    # proyecto inexistente: 404
    assert (await client.get(f"/proyectos/{uuid.uuid4()}/documentos/archivados", headers=escenario.dit.headers)).status_code == 404


async def test_listar_archivados_vacio(client, escenario):
    r = await client.get(f"/proyectos/{escenario.pid}/documentos/archivados", headers=escenario.dit.headers)
    assert r.status_code == 200 and r.json() == []


async def test_desarchivar_restaura_y_vuelve_a_listarse(client, escenario):
    h = escenario.dit.headers
    doc = (await subir(client, escenario.pid, "x.pdf", pdf(), h)).json()
    await client.post(f"/documentos/{doc['id']}/archivar", headers=h)
    assert (await client.get(f"/documentos/{doc['id']}", headers=escenario.a.headers)).status_code == 404   # oculto al investigador

    r = await client.post(f"/documentos/{doc['id']}/desarchivar", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["archivado_en"] is None and r.json()["uploader"]["full_name"] == "dit"

    # vuelve a verse para el investigador, a la lista normal, y sale de archivados
    assert (await client.get(f"/documentos/{doc['id']}", headers=escenario.a.headers)).status_code == 200
    lista = (await client.get(f"/proyectos/{escenario.pid}/documentos", headers=h)).json()
    assert [d["id"] for d in lista] == [doc["id"]]
    assert (await client.get(f"/proyectos/{escenario.pid}/documentos/archivados", headers=h)).json() == []


async def test_desarchivar_registra_quien_lo_hizo(client, escenario):
    doc = (await subir(client, escenario.pid, "x.pdf", pdf(), escenario.dit.headers)).json()
    await client.post(f"/documentos/{doc['id']}/archivar", headers=escenario.dit.headers)
    await client.post(f"/documentos/{doc['id']}/desarchivar", headers=escenario.ti.headers)
    async with async_session() as db:
        fila = (await db.execute(select(Document).where(Document.id == uuid.UUID(doc["id"])))).scalar_one()
    assert fila.updated_by == str(escenario.ti.id)


async def test_desarchivar_version_antigua_no_cambia_la_vigente(client, escenario):
    h = escenario.dit.headers
    v1 = (await subir(client, escenario.pid, "doc.pdf", pdf(marca=b"1"), h)).json()
    v2 = (await subir_version(client, v1["id"], "doc.pdf", pdf(marca=b"2"), h)).json()
    await client.post(f"/documentos/{v1['id']}/archivar", headers=h)
    await client.post(f"/documentos/{v1['id']}/desarchivar", headers=h)
    # la lista sigue mostrando solo la más alta (v2), aunque v1 ya esté activa otra vez
    lista = (await client.get(f"/proyectos/{escenario.pid}/documentos", headers=h)).json()
    assert [d["id"] for d in lista] == [v2["id"]]
    # y el historial muestra las dos
    assert len((await client.get(f"/documentos/{v1['id']}/versiones", headers=h)).json()) == 2


async def test_desarchivar_permisos_y_estado(client, escenario):
    doc = (await subir(client, escenario.pid, "x.pdf", pdf(), escenario.dit.headers)).json()
    # no archivado -> 409
    r = await client.post(f"/documentos/{doc['id']}/desarchivar", headers=escenario.dit.headers)
    assert r.status_code == 409 and "no está archivado" in r.json()["detail"]
    await client.post(f"/documentos/{doc['id']}/archivar", headers=escenario.dit.headers)
    # investigador: 403 (el rol se valida antes que el documento)
    assert (await client.post(f"/documentos/{doc['id']}/desarchivar", headers=escenario.a.headers)).status_code == 403
    # documento inexistente: 404
    assert (await client.post(f"/documentos/{uuid.uuid4()}/desarchivar", headers=escenario.dit.headers)).status_code == 404
    # sigue archivado tras los intentos fallidos
    assert (await client.get(f"/documentos/{doc['id']}", headers=escenario.dit.headers)).json()["archivado_en"] is not None


async def test_desarchivar_respeta_limite_de_15(client, escenario):
    h = escenario.dit.headers
    ids = [(await subir(client, escenario.pid, f"d{i}.pdf", pdf(), h)).json()["id"] for i in range(15)]
    await client.post(f"/documentos/{ids[0]}/archivar", headers=h)                 # quedan 14 activos
    assert (await subir(client, escenario.pid, "nuevo.pdf", pdf(), h)).status_code == 201   # 15 activos otra vez

    r = await client.post(f"/documentos/{ids[0]}/desarchivar", headers=h)
    assert r.status_code == 409 and "15" in r.json()["detail"]
    # liberando un cupo ya se puede
    await client.post(f"/documentos/{ids[1]}/archivar", headers=h)
    assert (await client.post(f"/documentos/{ids[0]}/desarchivar", headers=h)).status_code == 200


async def test_desarchivar_en_proyecto_cerrado_o_archivado(client, escenario):
    h = escenario.dit.headers
    doc = (await subir(client, escenario.pid, "x.pdf", pdf(), h)).json()
    await client.post(f"/documentos/{doc['id']}/archivar", headers=h)

    await client.patch(f"/proyectos/{escenario.pid}", json={"status": "cerrado"}, headers=h)
    r = await client.post(f"/documentos/{doc['id']}/desarchivar", headers=h)
    assert r.status_code == 409 and "cerrado" in r.json()["detail"]

    await client.patch(f"/proyectos/{escenario.pid}", json={"status": "activo"}, headers=h)
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=h)
    r = await client.post(f"/documentos/{doc['id']}/desarchivar", headers=h)
    assert r.status_code == 409 and "archivado" in r.json()["detail"]

    # al reabrir el proyecto sí se puede
    await client.post(f"/proyectos/{escenario.pid}/desarchivar", headers=h)
    assert (await client.post(f"/documentos/{doc['id']}/desarchivar", headers=h)).status_code == 200


async def test_desarchivar_concurrente_no_pasa_de_15(client, escenario):
    """Con 14 activos y 4 archivados, 4 desarchivados SIMULTÁNEOS: solo 1 cabe."""
    h = escenario.dit.headers
    ids = [(await subir(client, escenario.pid, f"d{i}.pdf", pdf(), h)).json()["id"] for i in range(15)]
    for i in ids[:4]:
        await client.post(f"/documentos/{i}/archivar", headers=h)                  # 11 activos
    for n in range(4):
        assert (await subir(client, escenario.pid, f"n{n}.pdf", pdf(), h)).status_code == 201   # 15 activos
    for i in ids[4:8]:
        await client.post(f"/documentos/{i}/archivar", headers=h)                  # 11 activos, 8 archivados
    for n in range(3):
        assert (await subir(client, escenario.pid, f"m{n}.pdf", pdf(), h)).status_code == 201   # 14 activos

    rs = await asyncio.gather(*[client.post(f"/documentos/{i}/desarchivar", headers=h) for i in ids[:4]])
    assert sorted(r.status_code for r in rs) == [200, 409, 409, 409]
    async with async_session() as db:
        activos = (await db.execute(
            select(func.count()).select_from(Document).where(Document.archivado_en.is_(None))
        )).scalar_one()
    assert activos == 15
