from sqlalchemy import Column, DateTime, Enum as SAEnum, String, Text, ForeignKey, Date
from sqlalchemy.orm import relationship
import uuid
from sqlalchemy.dialects.postgresql import UUID
from app.core.enums import EstadoDocumentacion, EstadoProyecto
from app.models.base import Base, AuditMixin


class Project(AuditMixin, Base):
    __tablename__ = "projects"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    status = Column(SAEnum(EstadoProyecto), nullable=False, default=EstadoProyecto.activo)
    archivado_en = Column(DateTime(timezone=True), nullable =True)
    # Estado de la documentación (RS-16). default: lo pone SQLAlchemy al crear desde Python.
    # server_default: lo pone PostgreSQL; la migración lo necesita para rellenar los proyectos que YA existen.
    estado_documentacion = Column(
        SAEnum(EstadoDocumentacion), nullable=False,
        default=EstadoDocumentacion.sin_iniciar, server_default=EstadoDocumentacion.sin_iniciar.name,
    )
    # FK: cada proyecto pertenece a un usuario (owner)
    owner_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    # Relaciones
    owner = relationship("User", back_populates="projects")
    documents = relationship("Document", back_populates="project")   # sin cascade: nada se borra en cadena
