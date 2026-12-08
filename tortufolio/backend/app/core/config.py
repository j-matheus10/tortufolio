from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    STORAGE_DIR: str = "/storage"   # carpeta raíz de los archivos subidos (volumen de Docker)

    # Correo (newsletter). Por defecto apunta a Mailpit, el servidor de prueba del docker-compose,
    # así que no hace falta agregar nada al .env. Para un servidor real se definen allí.
    SMTP_HOST: str = "mailpit"
    SMTP_PORT: int = 1025
    SMTP_FROM: str = "no-reply@tortufolio.local"
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = False

    class Config:
        env_file = ".env"


settings = Settings()
