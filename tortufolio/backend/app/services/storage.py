"""Almacenamiento de archivos en disco y validación de lo que se sube.

Este módulo no sabe nada de la base de datos ni de permisos: solo valida nombres, extensiones y
tamaño, y lee/escribe/borra archivos dentro de STORAGE_DIR. Los routers lo usan.
"""
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.core.config import settings

# Reglas del ERS (RS-09)
MAX_BYTES = 10 * 1024 * 1024        # 10 MB por archivo
CHUNK = 1024 * 1024                 # se lee de a 1 MB para no cargar el archivo entero en memoria

# Extensión permitida (sin punto) -> tipo MIME con el que se descarga
TIPOS_PERMITIDOS = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "jpg": "image/jpeg",
}


def storage_root() -> Path:
    """Carpeta raíz de los archivos, ya resuelta a ruta absoluta."""
    return Path(settings.STORAGE_DIR).resolve()


def limpiar_nombre(texto: str) -> str:
    """Reemplaza lo peligroso o prohibido de un texto para usarlo como nombre de archivo."""
    # Caracteres de control y los que Windows prohíbe en nombres de archivo (incluye / y \) -> "_"
    nombre = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', "_", texto)
    # Espacios y puntos al borde (Windows los descarta y confunden)
    nombre = nombre.strip(" .")
    # Máximo 255 caracteres (String(255)), cuidando de no cortar la extensión
    if len(nombre) > 255:
        sufijo = Path(nombre).suffix
        nombre = nombre[: 255 - len(sufijo)] + sufijo
    return nombre


def sanitize_filename(raw: str | None) -> str:
    """Deja el nombre ORIGINAL de un archivo subido listo para guardarlo en la BD y mostrarlo.
    El archivo en disco NO usa este nombre (usa un UUID), así que esto protege sobre todo
    lo que se muestra y el nombre con el que se descarga."""
    if not raw:
        return ""
    # Algunos navegadores mandan la ruta completa ("C:\Users\ana\informe.pdf"): nos quedamos con lo
    # que va después del último "\" o "/". (Se separa a mano: PureWindowsPath trataría "x:" como una unidad de disco.)
    ultimo = re.split(r"[\\/]", raw)[-1]
    return limpiar_nombre(ultimo)


def validar_extension(filename: str) -> str:
    """Devuelve la extensión en minúsculas y sin punto, o lanza 415 si no está permitida."""
    ext = Path(filename).suffix.lower().lstrip(".")
    if ext not in TIPOS_PERMITIDOS:
        permitidas = ", ".join(f".{e}" for e in TIPOS_PERMITIDOS)
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Tipo de archivo no permitido. Formatos aceptados: {permitidas}",
        )
    return ext


def ruta_absoluta(ruta_relativa: str) -> Path:
    """Convierte la ruta guardada en la BD en ruta real, y se asegura de que no se salga de STORAGE_DIR."""
    raiz = storage_root()
    ruta = (raiz / ruta_relativa).resolve()
    if not ruta.is_relative_to(raiz):                  # defensa extra contra rutas con ".."
        raise RuntimeError("Ruta de archivo fuera del almacenamiento")
    return ruta


async def guardar_archivo(upload: UploadFile, carpeta: str, ext: str) -> tuple[str, int]:
    """Escribe el archivo subido en disco leyéndolo por partes.
    'carpeta' es relativa a STORAGE_DIR y la fija el código, nunca el usuario: "proyectos/{id}" o "plantillas".
    Devuelve (ruta_relativa, tamaño_en_bytes). Si algo falla, no deja nada a medio escribir."""
    relativa = f"{carpeta}/{uuid.uuid4()}.{ext}"   # el nombre en disco es un UUID: sin choques ni nombres raros
    destino = storage_root() / relativa
    destino.parent.mkdir(parents=True, exist_ok=True)           # crea la carpeta la primera vez

    tamano = 0
    try:
        with open(destino, "wb") as salida:
            while True:
                trozo = await upload.read(CHUNK)
                if not trozo:                                   # b"" = se terminó el archivo
                    break
                tamano += len(trozo)
                if tamano > MAX_BYTES:                          # se corta apenas se pasa de 10 MB, sin leer el resto
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="El archivo supera el máximo de 10 MB",
                    )
                await run_in_threadpool(salida.write, trozo)    # la escritura bloquea: va a un hilo aparte
        if tamano == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo está vacío")
    except BaseException:                                       # incluye cancelaciones: no queda basura en disco
        destino.unlink(missing_ok=True)
        raise
    return relativa, tamano


def borrar_archivo(ruta_relativa: str) -> None:
    """Borra un archivo del disco (se usa solo para limpiar cuando falla el guardado en la BD)."""
    ruta_absoluta(ruta_relativa).unlink(missing_ok=True)
