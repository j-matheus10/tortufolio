import uuid
from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.core.enums import EstadoDestinatario
from app.models.base import Base, AuditMixin


class Newsletter(AuditMixin, Base):
    """Un envío (RS-06). created_at (de AuditMixin) es cuándo se pidió enviar."""
    __tablename__ = "newsletters"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    asunto = Column(String(150), nullable=False)
    cuerpo = Column(Text, nullable=False)
    incluir_dit = Column(Boolean, nullable=False)                            # paso 4 de RS-08
    enviado_por = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)


class NewsletterDestinatario(Base):
    """El resultado para UNA persona. No hay totales guardados: se cuentan desde estas filas (3FN)."""
    __tablename__ = "newsletter_destinatarios"
    # Texto en vez de ENUM; esta restricción hace que PostgreSQL rechace cualquier otro valor.
    __table_args__ = (
        CheckConstraint(
            "estado IN (" + ", ".join(f"'{e.value}'" for e in EstadoDestinatario) + ")",   # los valores salen del Enum
            name="ck_destinatario_estado",
        ),
    )

    # PK compuesta: una persona aparece una sola vez en cada envío.
    newsletter_id = Column(UUID(as_uuid=True), ForeignKey("newsletters.id"), primary_key=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)

    # La dirección a la que se envió. Es un dato histórico: si la persona cambia de correo, esto no cambia.
    email = Column(String(255), nullable=False)
    estado = Column(String(10), nullable=False, default=EstadoDestinatario.pendiente.value)
    error = Column(String(500), nullable=True)                               # motivo, solo si falló
    enviado_en = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User")                                              # para mostrar el nombre
