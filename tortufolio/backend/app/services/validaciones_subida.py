"""Validaciones de una subida de archivo (patrón Chain of Responsibility).

Antes, las reglas estaban repartidas entre _verificar_puede_subir y _guardar_documento (documentos.py). Ahora cada
regla es un ESLABÓN: una clase con un solo trabajo que mira la solicitud y, si no se cumple, lanza el error HTTP
que corresponde. Los eslabones forman una cadena ordenada; el primero que falla corta la cadena, como un
semáforo: si la regla 2 falla, las reglas 3 a 6 ni se miran.

    permiso → proyecto no archivado → proyecto no cerrado → nombre → extensión → cupo

Las plantillas reutilizan los eslabones de nombre y extensión (CADENA_DE_PLANTILLA).

El orden importa y es el mismo de antes:
  * las reglas baratas van primero y no tocan la base de datos más que lo necesario;
  * el cupo va ÚLTIMO porque bloquea la fila del proyecto hasta el commit (with_for_update): así el bloqueo
    solo se toma si todo lo demás ya pasó, y se retiene el menor tiempo posible.

Lo que NO está en la cadena: el tamaño máximo (413). Se comprueba mientras se escribe el archivo en disco, en
services/storage.py, porque saber el tamaño exige leerlo.

Para agregar una regla nueva: escribir un eslabón y ponerlo en CADENA_DE_SUBIDA en su lugar. No hay que tocar
los endpoints.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import EstadoProyecto
from app.models.document import Document
from app.models.project import Project
from app.models.user import User
from app.services import storage
from app.services.permisos import politica_para

MAX_ARCHIVOS = 15   # RS-09: máximo de archivos activos por proyecto (cada versión cuenta como un archivo)


@dataclass
class SolicitudDeArchivo:
    """Lo mínimo de cualquier archivo que se sube: el archivo mismo y lo que se descubre al validarlo.
    Los campos 'nombre' y 'extension' empiezan vacíos: los llenan los eslabones ValidarNombre y ValidarExtension,
    y quien guarda el archivo los lee después, ya validados. Las plantillas usan esta solicitud tal cual."""
    archivo: UploadFile
    nombre: str = ""          # nombre limpio, lo llena ValidarNombre
    extension: str = ""       # extensión en minúsculas y sin punto, la llena ValidarExtension


@dataclass(kw_only=True)
class SolicitudDeSubida(SolicitudDeArchivo):
    """La subida de un documento a un proyecto: el archivo más el contexto que piden las reglas de negocio
    (quién sube, a qué proyecto y la sesión de la base). kw_only: se arma siempre con nombres."""
    db: AsyncSession
    proyecto: Project
    usuario: User


class Eslabon(ABC):
    """Un paso de la cadena."""

    @abstractmethod
    async def validar(self, solicitud) -> None:
        """No devuelve nada si la regla se cumple; si no, lanza HTTPException."""


class ValidarPermiso(Eslabon):
    """¿Puede este usuario subir a este proyecto? Lo decide la política de su rol (services/permisos.py)."""

    async def validar(self, solicitud: SolicitudDeSubida) -> None:
        politica = politica_para(solicitud.usuario.rol)
        if not await politica.puede_subir(solicitud.db, solicitud.proyecto, solicitud.usuario):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Ya no participas en este proyecto: solo puedes ver y descargar sus documentos",
            )


class ValidarProyectoNoArchivado(Eslabon):
    async def validar(self, solicitud: SolicitudDeSubida) -> None:
        if solicitud.proyecto.archivado_en is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está archivado")


class ValidarProyectoNoCerrado(Eslabon):
    async def validar(self, solicitud: SolicitudDeSubida) -> None:
        if solicitud.proyecto.status == EstadoProyecto.cerrado:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El proyecto está cerrado")


class ValidarNombre(Eslabon):
    """El archivo debe traer un nombre. Lo deja limpio en solicitud.nombre. Sirve para cualquier SolicitudDeArchivo."""

    async def validar(self, solicitud: SolicitudDeArchivo) -> None:
        nombre = storage.sanitize_filename(solicitud.archivo.filename)
        if not nombre:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo no tiene nombre")
        solicitud.nombre = nombre


class ValidarExtension(Eslabon):
    """La extensión debe ser una de las permitidas (415 si no). La deja en solicitud.extension.
    Va después de ValidarNombre porque lee solicitud.nombre. Sirve para cualquier SolicitudDeArchivo."""

    async def validar(self, solicitud: SolicitudDeArchivo) -> None:
        solicitud.extension = storage.validar_extension(solicitud.nombre)


async def verificar_cupo(db: AsyncSession, project: Project) -> None:
    """Bloquea la fila del proyecto y comprueba que haya cupo (RS-09). Lo usan la subida (eslabón ValidarCupo)
    y el desarchivado de un documento, por eso es una función suelta y no solo parte del eslabón."""
    # Bloquea la fila del proyecto hasta el commit: dos operaciones simultáneas no pueden leer
    # "14 archivos" a la vez y dejar 16. La segunda espera a que la primera termine.
    await db.execute(select(Project.id).where(Project.id == project.id).with_for_update())
    activos = (await db.execute(
        select(func.count()).select_from(Document).where(
            Document.project_id == project.id, Document.archivado_en.is_(None)
        )
    )).scalar_one()
    if activos >= MAX_ARCHIVOS:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El proyecto ya tiene {MAX_ARCHIVOS} archivos. Archiva alguno para continuar",
        )


class ValidarCupo(Eslabon):
    """El proyecto no puede pasar de MAX_ARCHIVOS archivos activos. Es el último: toma el bloqueo."""

    async def validar(self, solicitud: SolicitudDeSubida) -> None:
        await verificar_cupo(solicitud.db, solicitud.proyecto)


# La cadena, en orden. Los eslabones no guardan estado, así que se crean una sola vez.
CADENA_DE_SUBIDA: tuple[Eslabon, ...] = (
    ValidarPermiso(),
    ValidarProyectoNoArchivado(),
    ValidarProyectoNoCerrado(),
    ValidarNombre(),
    ValidarExtension(),
    ValidarCupo(),
)


# Las plantillas no pertenecen a un proyecto: solo se revisan el nombre y la extensión, con los MISMOS eslabones.
CADENA_DE_PLANTILLA: tuple[Eslabon, ...] = (
    ValidarNombre(),
    ValidarExtension(),
)


async def _recorrer(cadena: tuple[Eslabon, ...], solicitud) -> None:
    """Pasa la solicitud por cada eslabón, en orden. El primero que falla lanza su error y corta el recorrido."""
    for eslabon in cadena:
        await eslabon.validar(solicitud)


async def validar_subida(solicitud: SolicitudDeSubida) -> None:
    """Valida la subida de un documento a un proyecto con la cadena completa."""
    await _recorrer(CADENA_DE_SUBIDA, solicitud)


async def validar_plantilla(solicitud: SolicitudDeArchivo) -> None:
    """Valida la subida de una plantilla: nombre y extensión."""
    await _recorrer(CADENA_DE_PLANTILLA, solicitud)
