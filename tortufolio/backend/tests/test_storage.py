"""Tests unitarios de app/services/storage.py: no usan HTTP ni base de datos, solo las funciones."""
import io
import uuid

import pytest
from fastapi import HTTPException, UploadFile

from app.services import storage
from app.services.storage import MAX_BYTES


def _upload(datos: bytes, nombre: str = "a.pdf") -> UploadFile:
    """Fabrica un UploadFile como el que entrega FastAPI, pero desde bytes en memoria."""
    return UploadFile(file=io.BytesIO(datos), filename=nombre)


# --- Reglas del ERS (RS-09) ---

def test_formatos_permitidos_son_los_del_ers():
    assert set(storage.TIPOS_PERMITIDOS) == {"pdf", "docx", "xlsx", "pptx", "jpg"}


def test_limite_es_10_mb():
    assert MAX_BYTES == 10 * 1024 * 1024


# --- sanitize_filename: nombre original que se guarda y se muestra ---

@pytest.mark.parametrize("crudo, esperado", [
    ("informe.pdf", "informe.pdf"),                                  # normal: no cambia
    ("ñandú é.pdf", "ñandú é.pdf"),                                 # tildes y ñ se conservan
    ("C:\\Users\\ana\\Informe final.pdf", "Informe final.pdf"),     # ruta completa de Windows: solo el nombre
    ("/home/ana/informe.pdf", "informe.pdf"),                       # ruta de Linux
    ("..\\..\\etc\\passwd.pdf", "passwd.pdf"),                      # intento de salir de la carpeta
    ("../../etc/passwd.pdf", "passwd.pdf"),
    ('a<b>c:d"e|f?g*h.pdf', "a_b_c_d_e_f_g_h.pdf"),                 # caracteres prohibidos en Windows
    ("a\x00b.pdf", "a_b.pdf"),                                      # carácter de control (byte nulo)
    ("  .oculto.pdf  ", "oculto.pdf"),                              # espacios y puntos al borde se quitan
    ("informe.pdf.", "informe.pdf"),                                # punto final
    ("...", ""),                                                    # solo puntos: queda vacío
    ("", ""),
    (None, ""),
])
def test_sanitize_filename(crudo, esperado):
    assert storage.sanitize_filename(crudo) == esperado


def test_sanitize_filename_recorta_a_255_conservando_extension():
    resultado = storage.sanitize_filename("x" * 400 + ".pdf")
    assert len(resultado) == 255
    assert resultado.endswith(".pdf")


def test_limpiar_nombre_no_trata_la_barra_como_ruta():
    # Para nombres de proyecto (ZIP): "/" y ":" se reemplazan, no cortan el texto
    assert storage.limpiar_nombre("Informe: Final/2026") == "Informe_ Final_2026"


# --- validar_extension ---

@pytest.mark.parametrize("nombre, ext", [
    ("a.pdf", "pdf"), ("a.docx", "docx"), ("a.xlsx", "xlsx"), ("a.pptx", "pptx"), ("a.jpg", "jpg"),
    ("A.PDF", "pdf"),                       # mayúsculas: se normaliza a minúsculas
    ("a.b.c.pdf", "pdf"),                   # vale la última extensión
])
def test_validar_extension_acepta(nombre, ext):
    assert storage.validar_extension(nombre) == ext


@pytest.mark.parametrize("nombre", ["virus.exe", "foto.jpeg", "sin_extension", ".pdf", "doc.pdf.exe", "a.txt", ""])
def test_validar_extension_rechaza_con_415(nombre):
    with pytest.raises(HTTPException) as error:
        storage.validar_extension(nombre)
    assert error.value.status_code == 415
    assert ".pdf" in error.value.detail     # el mensaje lista los formatos aceptados


# --- ruta_absoluta: no permite salirse de STORAGE_DIR ---

def test_ruta_absoluta_dentro_del_almacenamiento(almacenamiento):
    ruta = storage.ruta_absoluta("proyectos/x/a.pdf")
    assert ruta == (almacenamiento / "proyectos" / "x" / "a.pdf").resolve()


@pytest.mark.parametrize("relativa", ["../fuera.txt", "proyectos/../../fuera.txt", "/etc/passwd"])
def test_ruta_absoluta_rechaza_rutas_que_se_salen(almacenamiento, relativa):
    with pytest.raises(RuntimeError):
        storage.ruta_absoluta(relativa)


# --- guardar_archivo ---

async def test_guardar_archivo_escribe_y_devuelve_ruta_y_tamano(almacenamiento):
    pid = uuid.uuid4()
    relativa, tamano = await storage.guardar_archivo(_upload(b"hola mundo"), f"proyectos/{pid}", "pdf")
    assert tamano == len(b"hola mundo")
    assert relativa.startswith(f"proyectos/{pid}/") and relativa.endswith(".pdf")
    assert (almacenamiento / relativa).read_bytes() == b"hola mundo"


async def test_guardar_archivo_nombre_en_disco_es_uuid(almacenamiento):
    relativa, _ = await storage.guardar_archivo(_upload(b"x", "informe secreto.pdf"), f"proyectos/{uuid.uuid4()}", "pdf")
    nombre_en_disco = relativa.rsplit("/", 1)[1]
    uuid.UUID(nombre_en_disco.removesuffix(".pdf"))         # si no es un UUID válido, falla
    assert "informe" not in nombre_en_disco


async def test_guardar_archivo_acepta_exactamente_10_mb(almacenamiento):
    _, tamano = await storage.guardar_archivo(_upload(b"a" * MAX_BYTES), f"proyectos/{uuid.uuid4()}", "pdf")
    assert tamano == MAX_BYTES


async def test_guardar_archivo_rechaza_mas_de_10_mb_y_no_deja_basura(almacenamiento):
    pid = uuid.uuid4()
    with pytest.raises(HTTPException) as error:
        await storage.guardar_archivo(_upload(b"a" * (MAX_BYTES + 1)), f"proyectos/{pid}", "pdf")
    assert error.value.status_code == 413
    assert list((almacenamiento / "proyectos" / str(pid)).glob("*")) == []     # el archivo parcial se borró


async def test_guardar_archivo_rechaza_vacio_y_no_deja_basura(almacenamiento):
    pid = uuid.uuid4()
    with pytest.raises(HTTPException) as error:
        await storage.guardar_archivo(_upload(b""), f"proyectos/{pid}", "pdf")
    assert error.value.status_code == 400
    assert list((almacenamiento / "proyectos" / str(pid)).glob("*")) == []


async def test_guardar_archivo_dos_subidas_no_se_pisan(almacenamiento):
    pid = uuid.uuid4()
    r1, _ = await storage.guardar_archivo(_upload(b"uno"), f"proyectos/{pid}", "pdf")
    r2, _ = await storage.guardar_archivo(_upload(b"dos"), f"proyectos/{pid}", "pdf")
    assert r1 != r2
    assert (almacenamiento / r1).read_bytes() == b"uno" and (almacenamiento / r2).read_bytes() == b"dos"


# --- borrar_archivo ---

async def test_borrar_archivo_elimina_y_es_idempotente(almacenamiento):
    relativa, _ = await storage.guardar_archivo(_upload(b"x"), f"proyectos/{uuid.uuid4()}", "pdf")
    storage.borrar_archivo(relativa)
    assert not (almacenamiento / relativa).exists()
    storage.borrar_archivo(relativa)         # borrar algo que ya no existe no es un error
