from sqlalchemy import Column, DateTime, Integer, String, BigInteger, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
import uuid
from sqlalchemy.dialects.postgresql import UUID
from app.models.base import Base, AuditMixin


class Document(AuditMixin, Base):
    __tablename__ = "documents"

    # Cada versión de un documento es UNA FILA. Dos versiones del mismo documento comparten
    # version_group_id y se distinguen por "version" (1, 2, 3...). Por eso esta restricción:
    # no puede haber dos filas con el mismo grupo y el mismo número de versión.
    __table_args__ = (
        UniqueConstraint("version_group_id", "version", name="uq_document_version"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    filename = Column(String(255), nullable=False)             # nombre ORIGINAL (ya sanitizado), solo para mostrar
    file_path = Column(String(500), nullable=False)            # ruta relativa a STORAGE_DIR: proyectos/{project_id}/{uuid}.ext
    file_type = Column(String(50), nullable=False, index=True) # extensión sin punto: pdf, docx, xlsx, pptx, jpg
    file_size = Column(BigInteger, nullable=False)             # tamaño en bytes
    version = Column(Integer, nullable=False, default=1)       # antes admitía NULL; ahora es obligatorio

    # Identifica "el documento" a través de todas sus versiones.
    version_group_id = Column(UUID(as_uuid=True), nullable=False, index=True)

    # Quién subió ESTA versión. A diferencia de updated_by (que cambia con cada edición), no cambia nunca.
    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    # Borrado lógico, igual que en proyectos: NULL = activo, con fecha = archivado ese día.
    archivado_en = Column(DateTime(timezone=True), nullable=True)

    # FK: cada documento pertenece a un proyecto
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False, index=True)

    # Relaciones
    project = relationship("Project", back_populates="documents")
    uploader = relationship("User")      # unidireccional: User no conoce a Document
