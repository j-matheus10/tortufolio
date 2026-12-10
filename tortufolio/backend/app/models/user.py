from sqlalchemy import Column, DateTime, Integer, String, Boolean, Enum as SAEnum
from sqlalchemy.orm import relationship
import uuid
from sqlalchemy.dialects.postgresql import UUID
from app.models.base import Base, AuditMixin
from app.core.enums import RolUsuario, Facultad


class User(AuditMixin, Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(150), nullable=False)
    facultad = Column(
        SAEnum(Facultad),       # SAEnum convierte nuestro enum de Python a un tipo
        nullable=False,         # ENUM de PostgreSQL — la BD misma rechaza valores inválidos
    )
    rol = Column(SAEnum(RolUsuario), nullable=False, default=RolUsuario.alto)
    is_active = Column(Boolean, default=True)

    # --- Protección contra fuerza bruta (RNF-05) ---
    # Cuántos logins fallidos seguidos lleva la cuenta. Vuelve a 0 con un login correcto o al bloquear.
    # server_default="0": al agregar la columna con una migración, las filas que ya existen reciben 0
    # (sin esto fallaría, porque la columna es NOT NULL).
    intentos_fallidos = Column(Integer, nullable=False, default=0, server_default="0")
    # Hasta cuándo está bloqueada la cuenta. NULL = no bloqueada.
    bloqueado_hasta = Column(DateTime(timezone=True), nullable=True)

    # Relación: un usuario puede tener muchos proyectos
    projects = relationship("Project", back_populates="owner")
