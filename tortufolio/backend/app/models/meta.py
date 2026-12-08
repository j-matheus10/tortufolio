import uuid                                                  # para generar el id de cada meta
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, false
from sqlalchemy.dialects.postgresql import UUID              # tipo nativo uuid de PostgreSQL
from app.models.base import Base, AuditMixin                 # Base declarativa + created_at, updated_at, updated_by


class Meta(AuditMixin, Base):
    """Una línea de la checklist de un proyecto (RS-14)."""
    __tablename__ = "metas"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # A qué proyecto pertenece. Indexada: siempre se consultan las metas "de un proyecto".
    # FK sin cascada, como el resto: nada se borra en cadena.
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id"), nullable=False, index=True)

    descripcion = Column(String(300), nullable=False)

    # default: lo pone SQLAlchemy al crear desde Python. server_default: lo pone PostgreSQL si se inserta por SQL.
    completada = Column(Boolean, nullable=False, default=False, server_default=false())

    # Borrado lógico: NULL = está en la checklist; con fecha = se quitó ese día y ya no cuenta.
    archivado_en = Column(DateTime(timezone=True), nullable=True)

    # Quién la ingresó. No cambia nunca (updated_by sí cambia con cada edición).
    creada_por = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    # No hay columna de porcentaje en ninguna tabla: se calcula desde estas filas (3FN, RS-05).
