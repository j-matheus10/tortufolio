import uuid                                              # para generar el id de cada registro
from sqlalchemy import Column, DateTime, String, func    # tipos de columna genéricos y func.now() (reloj de PostgreSQL)
from sqlalchemy.dialects.postgresql import JSONB, UUID   # tipos propios de PostgreSQL: JSON binario y uuid nativo
from app.models.base import Base                         # solo Base: este modelo NO usa AuditMixin (ver abajo)


class AuditoriaLog(Base):
    """Historial de cambios (RS-04): una fila por cada creación o modificación de proyectos, documentos, metas y plantillas.
    Es una tabla de SOLO AGREGAR: nada la edita ni la borra, por eso no lleva updated_at ni updated_by."""
    __tablename__ = "auditoria_log"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Cuándo ocurrió: lo pone PostgreSQL al insertar. Indexado porque el listado se ordena y filtra por fecha.
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

    # Quién lo hizo. Son datos COPIADOS, sin ForeignKey a propósito: así el historial sobrevive aunque
    # el usuario cambie de nombre o algún día se elimine. actor_nombre guarda el nombre de ESE momento.
    actor_id = Column(UUID(as_uuid=True), nullable=False, index=True)
    actor_nombre = Column(String(150), nullable=False)

    # Qué hizo y sobre qué: acción como "proyecto.editar", entidad "proyecto" | "documento" | "meta" | "plantilla" y el id de esa fila.
    accion = Column(String(50), nullable=False, index=True)
    entidad = Column(String(30), nullable=False, index=True)
    entidad_id = Column(UUID(as_uuid=True), nullable=False, index=True)

    # A qué proyecto pertenece el evento (para un proyecto es su propio id). Permite pedir "todo lo del proyecto X".
    # NULL = el evento no es de ningún proyecto (las plantillas son generales).
    project_id = Column(UUID(as_uuid=True), nullable=True, index=True)

    # Qué cambió, como {"campo": [antes, después]}. Solo los campos modificados. NULL si la acción no tiene detalle.
    cambios = Column(JSONB, nullable=True)
