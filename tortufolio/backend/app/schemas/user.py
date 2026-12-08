from typing import ClassVar
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.enums import RolUsuario, Facultad

# Dominio del correo institucional (RS-12). Se exige solo en el registro público.
DOMINIO_INSTITUCIONAL = "uahurtado.cl"


class UserRegister(BaseModel):
    """Registro público de un investigador (POST /auth/register).
    No tiene campo 'rol' a propósito: si el cliente manda uno, Pydantic lo ignora
    (por defecto descarta los campos que no conoce) y el router fija el rol 'alto'."""
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    facultad: Facultad

    @field_validator("email")
    @classmethod
    def email_institucional(cls, v: str) -> str:
        v = v.strip().lower()                              # un solo formato: evita duplicados por mayúsculas
        if not v.endswith("@" + DOMINIO_INSTITUCIONAL):    # con la '@' para rechazar x@otro.uahurtado.cl
            raise ValueError(f"Debes usar tu correo institucional (@{DOMINIO_INSTITUCIONAL})")
        return v


class UserCreate(BaseModel):
    """Alta de una cuenta por un usuario bajo (POST /usuarios). Aquí sí se elige el rol.
    No exige el dominio institucional: los usuarios medio externos (p. ej. Vicerrectoría) pueden tener otro."""
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    facultad: Facultad
    rol: RolUsuario                                        # obligatorio: TI debe decidirlo explícitamente

    @field_validator("email")
    @classmethod
    def email_en_minusculas(cls, v: str) -> str:
        return v.strip().lower()


class UserRead(BaseModel):
    """Schema para devolver datos de un usuario (respuesta de la API)."""
    id: UUID
    email: EmailStr
    full_name: str
    facultad: Facultad
    rol: RolUsuario
    is_active: bool

    model_config = {"from_attributes": True}


class _PatchBase(BaseModel):
    """Base de los schemas de PATCH: impide enviar null en campos que son NOT NULL en la BD."""
    obligatorios: ClassVar[tuple[str, ...]] = ()           # ClassVar: es de la clase, no un campo del schema

    @model_validator(mode="after")
    def no_nulos(self):
        # model_fields_set = campos que el cliente SÍ envió (aunque fueran null)
        for campo in self.obligatorios:
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError(f"{campo} no puede ser null")
        return self


class UserUpdate(_PatchBase):
    """Edición de un usuario por TI (PATCH /usuarios/{id}). Activar o desactivar usa endpoints propios."""
    obligatorios: ClassVar[tuple[str, ...]] = ("full_name", "facultad", "rol")
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    facultad: Facultad | None = None
    rol: RolUsuario | None = None


class UserSelfUpdate(_PatchBase):
    """Lo que un usuario puede editar de sí mismo (PATCH /auth/me). Sin rol ni is_active."""
    obligatorios: ClassVar[tuple[str, ...]] = ("full_name", "facultad")
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    facultad: Facultad | None = None


class PasswordChange(BaseModel):
    """Cambio de contraseña propia (POST /auth/cambiar-password)."""
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ClaveTemporal(BaseModel):
    """Respuesta de POST /usuarios/{id}/clave-temporal. Es la única vez que la clave se puede leer."""
    password: str


class Token(BaseModel):
    """Schema para la respuesta del login."""
    access_token: str
