import uuid                                                  # para generar el id de cada plantilla
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID              # tipo nativo uuid de PostgreSQL
from app.models.base import Base, AuditMixin                 # Base declarativa + created_at, updated_at, updated_by


class Plantilla(AuditMixin, Base):
    """Documento en blanco o formato que facilita la DIT (RS-17). Es general: no pertenece a un proyecto."""
    __tablename__ = "plantillas"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Lo que lee el investigador para elegir
    nombre = Column(String(150), nullable=False)
    descripcion = Column(String(500), nullable=True)

    # Datos del archivo, con los mismos tipos que en Document
    filename = Column(String(255), nullable=False)       # nombre original ya sanitizado: con él se descarga
    file_path = Column(String(500), nullable=False)      # ruta relativa: plantillas/{uuid}.ext
    file_type = Column(String(50), nullable=False)       # extensión sin punto
    file_size = Column(BigInteger, nullable=False)       # tamaño en bytes

    subida_por = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    # Borrado lógico: NULL = disponible; con fecha = retirada ese día.
    archivado_en = Column(DateTime(timezone=True), nullable=True)
