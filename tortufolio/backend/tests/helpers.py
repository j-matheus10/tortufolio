"""Funciones auxiliares que usan varios archivos de tests (no son tests ni fixtures)."""
from pathlib import Path

import httpx


def pdf(n: int = 100, marca: bytes = b"x") -> bytes:
    """Bytes de un 'PDF' de prueba. El sistema solo valida extensión y tamaño, no el contenido.
    'marca' permite fabricar contenidos distintos para saber qué versión se descargó."""
    return b"%PDF-1.4\n" + marca * n


async def subir(client: httpx.AsyncClient, project_id: str, nombre: str, datos: bytes, headers: dict) -> httpx.Response:
    """POST /proyectos/{id}/documentos con un archivo en el campo 'archivo' (multipart/form-data)."""
    return await client.post(
        f"/proyectos/{project_id}/documentos",
        files={"archivo": (nombre, datos, "application/octet-stream")},
        headers=headers,
    )


async def subir_version(client: httpx.AsyncClient, doc_id: str, nombre: str, datos: bytes, headers: dict) -> httpx.Response:
    """POST /documentos/{id}/versiones con un archivo en el campo 'archivo'."""
    return await client.post(
        f"/documentos/{doc_id}/versiones",
        files={"archivo": (nombre, datos, "application/octet-stream")},
        headers=headers,
    )


def archivos_en_disco(raiz: Path, project_id: str) -> list[str]:
    """Nombres de los archivos guardados en disco para un proyecto (lista vacía si la carpeta no existe)."""
    carpeta = raiz / "proyectos" / project_id
    return sorted(p.name for p in carpeta.glob("*")) if carpeta.exists() else []
