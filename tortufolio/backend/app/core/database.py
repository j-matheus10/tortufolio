from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

# echo=False: no se imprime cada consulta SQL en los logs.
# hide_parameters=True: tampoco se muestran los datos (correos, hashes de contraseñas) cuando una consulta falla.
engine = create_async_engine(settings.DATABASE_URL, echo=False, hide_parameters=True)

async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db():
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
