"""Fábrica de usuarios (patrón Factory Method).

Antes, un User se armaba a mano en TRES lugares: el registro público (auth.py), el alta por TI
(usuarios.py) y el script seed.py. Cada uno repetía los mismos pasos (normalizar el correo, hashear
la contraseña, elegir el rol) y las reglas de cada tipo de usuario estaban repartidas.

Ahora hay una fábrica por tipo de usuario. Todas comparten el mismo procedimiento (crear) y cada una
solo declara lo que la distingue: su rol y, si corresponde, su facultad por defecto.

Esta fábrica solo CONSTRUYE el User: no toca la base de datos ni lanza errores HTTP. Comprobar que el
correo no esté repetido, o que quien crea la cuenta tenga permiso, sigue siendo tarea de cada endpoint.
"""
from abc import ABC, abstractmethod

from app.core.enums import Facultad, RolUsuario
from app.core.security import hash_password
from app.models.user import User


class UsuarioFactory(ABC):
    """Creador base: define el procedimiento común y deja que las subclases decidan el rol y la facultad."""

    @property
    @abstractmethod
    def rol(self) -> RolUsuario:
        """El rol que tendrán los usuarios que fabrica esta clase."""

    def facultad_por_defecto(self) -> Facultad | None:
        """Facultad que se usa si quien crea la cuenta no indica ninguna. None = la facultad es obligatoria."""
        return None

    def crear(
        self,
        *,
        email: str,
        password: str,
        full_name: str,
        facultad: Facultad | None = None,
        updated_by: str | None = None,
    ) -> User:
        """Arma un User listo para db.add(). El '*' obliga a nombrar cada dato (menos errores al llamarla)."""
        facultad = facultad or self.facultad_por_defecto()
        if facultad is None:
            raise ValueError(f"Un usuario con rol '{self.rol.value}' necesita una facultad")

        datos = {
            "email": email.strip().lower(),                # un solo formato: evita duplicados por mayúsculas
            "hashed_password": hash_password(password),    # se guarda el hash, nunca el texto plano
            "full_name": full_name,
            "facultad": facultad,
            "rol": self.rol,
        }
        # Solo se manda si viene: así, sin updated_by, la columna queda como siempre (NULL).
        if updated_by is not None:
            datos["updated_by"] = updated_by
        return User(**datos)


class FabricaInvestigador(UsuarioFactory):
    """Investigador (rol alto): ve solo los proyectos que le asignan. Debe indicar su facultad."""
    rol = RolUsuario.alto


class FabricaMiembroDIT(UsuarioFactory):
    """Miembro de la DIT (rol medio): gestiona proyectos y documentos. Debe indicar su facultad."""
    rol = RolUsuario.medio


class FabricaTI(UsuarioFactory):
    """TI (rol bajo): administra usuarios y la plataforma. Si no indica facultad, queda en Ingeniería
    (según lo acordado para el primer usuario TI que crea seed.py)."""
    rol = RolUsuario.bajo

    def facultad_por_defecto(self) -> Facultad:
        return Facultad.ingenieria


# Una fábrica por rol. Se crean una sola vez: no guardan estado, así que se pueden compartir.
_FABRICAS: dict[RolUsuario, UsuarioFactory] = {
    fabrica.rol: fabrica
    for fabrica in (FabricaInvestigador(), FabricaMiembroDIT(), FabricaTI())
}


def fabrica_para(rol: RolUsuario) -> UsuarioFactory:
    """Devuelve la fábrica que corresponde al rol. Es el único lugar donde se decide cuál usar."""
    return _FABRICAS[rol]
