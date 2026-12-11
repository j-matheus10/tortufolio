"""Dependencias de FastAPI que comparten TODOS los routers: quién es el usuario logueado, qué rol exige un
endpoint y qué política de acceso le toca a ese rol.

Antes vivían en routers/auth.py (y GESTORES en routers/proyectos.py), así que cada router dependía de otro
router solo para pedir cosas que no eran de ese router. Aquí quedan en un lugar neutro: los routers dependen
de este módulo, y este módulo no depende de ningún router.
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.enums import RolUsuario
from app.core.security import decode_access_token
from app.models.user import User
from app.services.permisos import PoliticaAcceso, politica_para

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

GESTORES = (RolUsuario.medio, RolUsuario.bajo)   # roles que pueden crear, editar y archivar


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Dependencia que protege cualquier endpoint.
    Uso: current_user: User = Depends(get_current_user)
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido o expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )

    try:
        payload = decode_access_token(token)
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise credentials_exception

    return user


def politica_actual(current_user: User = Depends(get_current_user)) -> PoliticaAcceso:
    """Dependencia que entrega la política de acceso del rol del usuario logueado (patrón Strategy).
    Uso: politica: PoliticaAcceso = Depends(politica_actual)
    El endpoint pregunta (politica.ve_archivados()) sin mirar el rol."""
    return politica_para(current_user.rol)


def require_role(*allowed_roles: RolUsuario):
    """
    Fábrica de dependencias que restringe un endpoint a ciertos roles.
    Uso: @router.get("/ruta", dependencies=[Depends(require_role(RolUsuario.bajo))])
    """
    async def role_checker(current_user: User = Depends(get_current_user)):
        if current_user.rol not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Se requiere rol: {', '.join(r.value for r in allowed_roles)}",
            )
        return current_user
    return role_checker
