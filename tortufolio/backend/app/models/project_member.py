from sqlalchemy import Column, DateTime, ForeignKey      # tipos de columna y FK (genéricos de SQLAlchemy)
from sqlalchemy.orm import relationship                  # para navegar a User y Project desde la membresía
from sqlalchemy.dialects.postgresql import UUID          # tipo nativo uuid de PostgreSQL
from app.models.base import Base, AuditMixin             # Base declarativa + columnas de auditoría


class ProjectMember(AuditMixin, Base):                   # AuditMixin: created_at, updated_at, updated_by
    __tablename__ = "project_members"                    # nombre de la tabla en PostgreSQL

    # PK compuesta: las dos columnas llevan primary_key=True, por lo que el PAR no puede repetirse.
    # FK simple, sin ondelete: PostgreSQL impide borrar un usuario/proyecto con membresías.
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id"), primary_key=True)

    # NULL = sigue participando; con fecha = fue retirado ese día (no se borra la fila).
    retirado_en = Column(DateTime(timezone=True), nullable=True)

    # Relaciones unidireccionales (sin back_populates): User y Project no conocen esta clase.
    user = relationship("User")                          # membership.user
    project = relationship("Project")                    # membership.project
