"""Crea el primer usuario TI (rol bajo) a partir de variables de entorno.

Uso (desde la raíz del proyecto, con la BD ya migrada):
    docker compose exec backend python -m app.seed

Variables que lee del .env: TI_EMAIL, TI_PASSWORD, TI_NOMBRE.
Si ya existe algún usuario TI no hace nada, así que es seguro ejecutarlo más de una vez.
"""
import asyncio
import os
import sys

from sqlalchemy import select

from app.core.database import async_session      # fábrica de sesiones que ya usa la API
from app.core.enums import Facultad, RolUsuario
from app.core.security import hash_password
from app.models import User                      # al importar app.models se registran todos los modelos


async def crear_ti_inicial() -> None:
    email = (os.getenv("TI_EMAIL") or "").strip().lower()   # mismo formato con el que se guardan los correos
    password = os.getenv("TI_PASSWORD") or ""
    nombre = (os.getenv("TI_NOMBRE") or "").strip()

    # Sin las tres variables no se puede continuar: se avisa y se sale con código 1 (error)
    if not email or not password or not nombre:
        print("Faltan variables en el .env: TI_EMAIL, TI_PASSWORD y TI_NOMBRE son obligatorias.")
        sys.exit(1)
    if len(password) < 8:
        print("TI_PASSWORD debe tener al menos 8 caracteres.")
        sys.exit(1)

    async with async_session() as db:
        # ¿Ya hay algún TI (activo o no)? Entonces no se crea otro.
        hay_ti = (await db.execute(select(User).where(User.rol == RolUsuario.bajo))).scalars().first()
        if hay_ti is not None:
            print("Ya existe un usuario TI. No se hizo nada.")
            return

        # El email es único: si ya lo usa una cuenta que no es TI, no se puede reutilizar
        ocupado = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if ocupado is not None:
            print(f"El correo {email} ya está registrado con otro rol. Usa otro valor en TI_EMAIL.")
            sys.exit(1)

        db.add(User(
            email=email,
            hashed_password=hash_password(password),   # se guarda el hash, nunca el texto plano
            full_name=nombre,
            facultad=Facultad.ingenieria,              # fija, según lo acordado
            rol=RolUsuario.bajo,
            updated_by="seed",                         # marca de que lo creó este script
        ))
        await db.commit()
        print(f"Usuario TI creado: {email}")           # la contraseña nunca se imprime


if __name__ == "__main__":                              # solo corre al ejecutarlo con python -m app.seed
    asyncio.run(crear_ti_inicial())
