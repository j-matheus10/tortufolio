"""Políticas de acceso por rol (patrón Strategy).

Antes, los endpoints preguntaban "¿es investigador?" (`rol == RolUsuario.alto`) en muchos lugares, y cada
pregunta significaba algo distinto: qué proyectos ve, si ve archivados, si ve a los miembros retirados,
si puede subir. Cambiar una regla obligaba a tocar varios archivos.

Ahora cada rol tiene su política y los endpoints solo hacen la pregunta, sin mirar el rol:

    politica.filtrar_proyectos(consulta, usuario)   ¿qué proyectos ve?
    politica.ve_archivados()                        ¿ve lo archivado?
    politica.ve_miembros_retirados()                ¿ve a los miembros retirados?
    await politica.puede_subir(db, proyecto, usuario)   ¿puede subir documentos a este proyecto?

Qué NO decide una política: si un usuario puede llamar a un endpoint (eso lo sigue haciendo
require_role(*GESTORES) en los routers) ni el estado del proyecto (archivado o cerrado). Aquí solo se
decide qué datos ve y qué puede hacer cada rol dentro de lo que el endpoint ya le permitió.

TI y DIT responden igual a las cuatro preguntas, así que comparten una base (PoliticaGestion). Hay una
clase por cada rol de todos modos: si mañana difieren, se cambia solo la que corresponda.
"""
from abc import ABC, abstractmethod
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

from app.core.enums import RolUsuario
from app.models.project import Project
from app.models.project_member import ProjectMember
from app.models.user import User


class PoliticaAcceso(ABC):
    """La estrategia: lo que todo rol debe saber responder."""

    @property
    @abstractmethod
    def rol(self) -> RolUsuario:
        """El rol al que pertenece esta política."""

    @abstractmethod
    def filtrar_proyectos(self, consulta: Select, usuario: User) -> Select:
        """Recibe una consulta sobre Project y la restringe a los proyectos que este rol puede ver."""

    @abstractmethod
    def ve_archivados(self) -> bool:
        """¿Ve proyectos, documentos y plantillas archivados?"""

    @abstractmethod
    def ve_miembros_retirados(self) -> bool:
        """¿Ve en la lista de miembros a quienes ya fueron retirados del proyecto?"""

    @abstractmethod
    async def puede_subir(self, db: AsyncSession, proyecto: Project, usuario: User) -> bool:
        """¿Puede subir documentos a este proyecto? (Aparte de esto, el endpoint revisa que el proyecto
        no esté archivado ni cerrado.)"""


class PoliticaGestion(PoliticaAcceso):
    """Base de TI y DIT: ven todo y pueden subir en cualquier proyecto. Sigue siendo abstracta porque
    cada subclase debe declarar su rol."""

    def filtrar_proyectos(self, consulta: Select, usuario: User) -> Select:
        return consulta                                  # sin restricciones

    def ve_archivados(self) -> bool:
        return True                                      # para poder revisarlos y desarchivarlos

    def ve_miembros_retirados(self) -> bool:
        return True

    async def puede_subir(self, db: AsyncSession, proyecto: Project, usuario: User) -> bool:
        return True


class PoliticaTI(PoliticaGestion):
    """TI (rol bajo): administra usuarios y la plataforma."""
    rol = RolUsuario.bajo


class PoliticaDIT(PoliticaGestion):
    """Miembro de la DIT (rol medio): gestiona proyectos y documentos."""
    rol = RolUsuario.medio


class PoliticaInvestigador(PoliticaAcceso):
    """Investigador (rol alto): ve solo los proyectos donde participa o participó, nada archivado, y solo
    sube mientras sigue participando."""
    rol = RolUsuario.alto

    def filtrar_proyectos(self, consulta: Select, usuario: User) -> Select:
        # "Participa o participó": basta con tener una fila en project_members, retirado o no.
        # El join descarta todo lo demás, así que un proyecto ajeno responde 404 como si no existiera.
        return consulta.join(ProjectMember, ProjectMember.project_id == Project.id).where(
            ProjectMember.user_id == usuario.id
        )

    def ve_archivados(self) -> bool:
        return False

    def ve_miembros_retirados(self) -> bool:
        return False

    async def puede_subir(self, db: AsyncSession, proyecto: Project, usuario: User) -> bool:
        # El investigador retirado sigue VIENDO el proyecto, pero ya no sube nada.
        activo = await db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == proyecto.id,
                ProjectMember.user_id == usuario.id,
                ProjectMember.retirado_en.is_(None),
            )
        )
        return activo.scalar_one_or_none() is not None


# Una política por rol. No guardan estado, así que se crean una sola vez y se comparten.
_POLITICAS: dict[RolUsuario, PoliticaAcceso] = {
    politica.rol: politica
    for politica in (PoliticaTI(), PoliticaDIT(), PoliticaInvestigador())
}


def politica_para(rol: RolUsuario) -> PoliticaAcceso:
    """Devuelve la política del rol. Es el único lugar donde se decide cuál usar."""
    return _POLITICAS[rol]


async def get_visible_project(db: AsyncSession, project_id: UUID, user: User) -> Project:
    """Busca un proyecto aplicando la regla de visibilidad del rol del usuario. 404 si no existe o no lo ve.
    Es la barrera de permisos que usan todos los routers antes de tocar un proyecto o algo que cuelga de él."""
    politica = politica_para(user.rol)
    # La política del rol restringe los proyectos visibles (el investigador: solo donde participa o participó)...
    stmt = politica.filtrar_proyectos(select(Project).where(Project.id == project_id), user)
    if not politica.ve_archivados():              # ...y decide si los archivados cuentan como visibles
        stmt = stmt.where(Project.archivado_en.is_(None))
    result = await db.execute(stmt)
    project = result.scalar_one_or_none()
    if project is None:
        # 404 tanto si no existe como si no puede verlo: así no se revela que existe.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Proyecto no encontrado")
    return project
