import uuid                                                  # para generar el id de cada feedback
from sqlalchemy import Column, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID              # tipo nativo uuid de PostgreSQL
from app.models.base import Base, AuditMixin                 # Base declarativa + created_at, updated_at, updated_by


class Feedback(AuditMixin, Base):
    """Mensaje que un usuario deja desde el formulario de feedback (RS-15): sugerencias y errores."""
    __tablename__ = "feedback"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mensaje = Column(String(2000), nullable=False)

    # Autor. Se indexa porque cada envío cuenta cuántos lleva este usuario en la última hora.
    enviado_por = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)

    # La "fecha" del diagrama de clases es created_at (la pone PostgreSQL, viene de AuditMixin).

    # Revisión por TI: las dos en NULL = pendiente. La marca es definitiva.
    revisado_en = Column(DateTime(timezone=True), nullable=True)
    revisado_por = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
