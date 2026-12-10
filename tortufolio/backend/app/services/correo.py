"""Envío de UN correo por SMTP. No sabe de la base de datos: así se puede reemplazar en los tests."""
import smtplib                          # cliente SMTP de la librería estándar
from email.message import EmailMessage

from app.core.config import settings

ESPERA = 8          # segundos máximos por operación: un servidor colgado no detiene el envío para siempre


def enviar(destinatario: str, asunto: str, cuerpo: str) -> None:
    """Manda un correo de texto. Si algo falla lanza una excepción.
    Es síncrona (bloquea): quien la llame debe hacerlo en un hilo aparte."""
    mensaje = EmailMessage()
    mensaje["From"] = settings.SMTP_FROM
    mensaje["To"] = destinatario                   # uno solo: nadie ve las direcciones de los demás
    mensaje["Subject"] = asunto                    # EmailMessage codifica las tildes y la ñ
    mensaje.set_content(cuerpo)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=ESPERA) as servidor:   # cierra al salir
        # Mailpit no usa ninguna de las dos cosas; un servidor real normalmente sí.
        if settings.SMTP_STARTTLS:
            servidor.starttls()                    # cifra la conexión ANTES de mandar la clave
        if settings.SMTP_USER:
            servidor.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        servidor.send_message(mensaje)
