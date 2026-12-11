"""Avisos automáticos a los miembros de un proyecto (patrón Observer).

La idea: cuando algo importante pasa en un proyecto (se sube un documento, una versión nueva o cambia el
estado de la documentación), los endpoints solo ANUNCIAN el hecho: publican un Evento en el bus. Quien
quiera reaccionar se suscribe al bus. Así el router de documentos no sabe nada de correos, y mañana se
podría agregar otro suscriptor (por ejemplo, un aviso dentro de la app) sin tocar los endpoints.

    endpoint ──publica──▶ BusDeEventos ──avisa──▶ AvisoPorCorreo ──▶ correo.enviar

Reglas de este módulo (decididas con el usuario):
  - Se avisa a los miembros ACTIVOS del proyecto (no retirados, con la cuenta activa), SIN contar a quien
    ejecutó la acción.
  - Se publica DESPUÉS del commit y en segundo plano (BackgroundTasks): si la acción falla, no se avisa,
    y un servidor de correo lento no retrasa la respuesta.
  - Si un correo falla se escribe en el log y se sigue con los demás. No hay reintentos ni historial.
  - Un correo por evento: una subida de 15 archivos genera 15 avisos a cada miembro.
"""
import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.core.database import async_session
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User
from app.services import correo

logger = logging.getLogger("tortufolio.eventos")


class TipoEvento(str, Enum):
    DOCUMENTO_NUEVO = "documento.nuevo"
    DOCUMENTO_VERSION = "documento.version"
    ESTADO_DOCUMENTACION = "proyecto.estado_documentacion"


@dataclass(frozen=True)
class Evento:
    """Lo que ocurrió. Guarda datos simples (textos e ids), no objetos de la base de datos: el aviso se
    envía cuando la sesión de la petición ya se cerró, y un objeto de SQLAlchemy ya no serviría."""
    tipo: TipoEvento
    project_id: UUID
    project_nombre: str
    actor_id: UUID                    # quien hizo la acción: él no recibe el aviso
    actor_nombre: str
    documento: str | None = None      # nombre del archivo (eventos de documentos)
    version: int | None = None        # número de versión (solo DOCUMENTO_VERSION)
    estado: str | None = None         # nuevo estado (solo ESTADO_DOCUMENTACION)

    @classmethod
    def de(cls, tipo: TipoEvento, project: Project, actor: User, *,
           documento: str | None = None, version: int | None = None, estado: str | None = None) -> "Evento":
        """Arma el evento copiando de los objetos solo lo necesario."""
        return cls(tipo, project.id, project.name, actor.id, actor.full_name, documento, version, estado)


class Observador(ABC):
    """Quien quiere enterarse de los eventos: se suscribe al bus y éste lo llama con cada evento."""

    @abstractmethod
    async def actualizar(self, evento: Evento) -> None:
        ...


class BusDeEventos:
    """El 'Subject' del patrón: lleva la lista de observadores de cada tipo de evento y los avisa."""

    def __init__(self) -> None:
        self._observadores: dict[TipoEvento, list[Observador]] = {}

    def suscribir(self, tipo: TipoEvento, observador: Observador) -> None:
        lista = self._observadores.setdefault(tipo, [])
        if observador not in lista:                      # suscribir dos veces no duplica los avisos
            lista.append(observador)

    async def publicar(self, evento: Evento) -> None:
        # list(...): una copia, por si un observador se suscribe o se da de baja mientras se recorre
        for observador in list(self._observadores.get(evento.tipo, [])):
            try:
                await observador.actualizar(evento)
            except Exception as error:                   # que un observador falle no impide avisar a los demás
                logger.warning("Un observador falló con el evento %s (proyecto %s): %s",
                               evento.tipo.value, evento.project_id, type(error).__name__)


# --- El observador de correo ---

_ESTADOS = {                                              # texto legible de cada EstadoDocumentacion
    "sin_iniciar": "Sin iniciar",
    "en_progreso": "En progreso",
    "en_revision": "En revisión",
    "aprobada": "Aprobada",
}


def _una_linea(texto: str) -> str:
    """Un asunto no puede tener saltos de línea (el correo se rechazaría): se reemplazan por espacios."""
    return " ".join(texto.split())


def _redactar_documento_nuevo(evento: Evento) -> tuple[str, str]:
    proyecto, actor = evento.project_nombre, evento.actor_nombre
    return (f"Nuevo documento en «{proyecto}»",
            f"{actor} subió el documento «{evento.documento}» al proyecto «{proyecto}».")


def _redactar_documento_version(evento: Evento) -> tuple[str, str]:
    proyecto, actor = evento.project_nombre, evento.actor_nombre
    return (f"Nueva versión de «{evento.documento}» en «{proyecto}»",
            f"{actor} subió la versión {evento.version} del documento «{evento.documento}» "
            f"en el proyecto «{proyecto}».")


def _redactar_estado_documentacion(evento: Evento) -> tuple[str, str]:
    proyecto, actor = evento.project_nombre, evento.actor_nombre
    estado = _ESTADOS.get(evento.estado or "", evento.estado or "")
    return (f"Documentación de «{proyecto}»: {estado}",
            f"{actor} cambió el estado de la documentación del proyecto «{proyecto}» a: {estado}.")


# Cómo se redacta el correo de cada tipo de evento. Para agregar un tipo nuevo se escribe su función y se
# agrega aquí una línea: no hay que editar ninguna función existente (principio abierto/cerrado).
_REDACTORES: dict[TipoEvento, Callable[[Evento], tuple[str, str]]] = {
    TipoEvento.DOCUMENTO_NUEVO: _redactar_documento_nuevo,
    TipoEvento.DOCUMENTO_VERSION: _redactar_documento_version,
    TipoEvento.ESTADO_DOCUMENTACION: _redactar_estado_documentacion,
}


def _redactar(evento: Evento) -> tuple[str, str]:
    """Devuelve (asunto, frase principal) según el tipo de evento."""
    return _REDACTORES[evento.tipo](evento)


class AvisoPorCorreo(Observador):
    """Manda un correo a cada miembro activo del proyecto, menos a quien hizo la acción."""

    async def actualizar(self, evento: Evento) -> None:
        # Se abre una sesión propia (la de la petición ya se cerró) y se cierra ANTES de enviar:
        # no se mantiene una conexión a la base ocupada mientras se espera al servidor de correo.
        async with async_session() as db:
            filas = (await db.execute(
                select(User.id, User.full_name, User.email)
                .join(ProjectMember, ProjectMember.user_id == User.id)
                .where(
                    ProjectMember.project_id == evento.project_id,
                    ProjectMember.retirado_en.is_(None),         # el retirado ya no participa
                    User.is_active.is_(True),
                    User.id != evento.actor_id,                  # sin avisarle a quien hizo la acción
                )
                .order_by(User.full_name, User.id)
            )).all()

        asunto, frase = _redactar(evento)
        for user_id, nombre, email in filas:
            cuerpo = f"Hola {nombre},\n\n{frase}\n\nIngresa a TortuFolio para revisarlo.\n\n— TortuFolio"
            try:
                # En un hilo aparte: correo.enviar bloquea mientras espera al servidor SMTP.
                await run_in_threadpool(correo.enviar, email, _una_linea(asunto), cuerpo)
            except Exception as error:
                # Solo el tipo de error y el id: el correo del usuario no se escribe en los logs.
                logger.warning("No se pudo enviar el aviso (proyecto %s, usuario %s): %s",
                               evento.project_id, user_id, type(error).__name__)


# --- Puesta en marcha ---

bus = BusDeEventos()                    # el bus único de la aplicación
_aviso_por_correo = AvisoPorCorreo()    # sin estado: se puede compartir


def registrar_observadores() -> None:
    """Suscribe los observadores del sistema. main.py la llama una vez al arrancar."""
    for tipo in TipoEvento:
        bus.suscribir(tipo, _aviso_por_correo)
