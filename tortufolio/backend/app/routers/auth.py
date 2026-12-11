import math
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from jose import JWTError

from app.core.database import get_db
from app.core.security import hash_password, verify_password, create_access_token, decode_access_token
from app.core.enums import RolUsuario
from app.models.user import User
from app.schemas.user import UserRegister, UserRead, UserSelfUpdate, PasswordChange, Token
from app.services.cuentas import MENSAJE_EMAIL_REPETIDO, guardar_usuario_nuevo
from app.services.permisos import PoliticaAcceso, politica_para
from app.services.usuario_factory import fabrica_para

router = APIRouter(prefix="/auth", tags=["Autenticación"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# Protección contra fuerza bruta (RNF-05)
MAX_INTENTOS = 5          # logins fallidos seguidos que se toleran
BLOQUEO_MINUTOS = 15      # cuánto dura el bloqueo


# --- Dependencias de seguridad ---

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


# --- Endpoints ---

@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
)
async def register(user_data: UserRegister, db: AsyncSession = Depends(get_db)):
    """
    Registro público de investigadores. El rol siempre es 'alto': el cliente no puede elegirlo.
    Las cuentas medio y bajo las crea un usuario bajo en POST /usuarios.
    """
    result = await db.execute(select(User).where(User.email == user_data.email))
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=MENSAJE_EMAIL_REPETIDO,
        )

    # El rol se fija aquí, en el servidor: el cliente no lo elige. La fábrica arma el User completo.
    new_user = fabrica_para(RolUsuario.alto).crear(
        email=user_data.email,
        password=user_data.password,
        full_name=user_data.full_name,
        facultad=user_data.facultad,
    )

    # Guarda y, si otra petición simultánea registró el mismo email justo antes, responde el mismo 409.
    return await guardar_usuario_nuevo(db, new_user)


@router.post("/login", response_model=Token)
async def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """
    Autentica un usuario y devuelve un JWT.
    Acepta form-data (Swagger/OAuth2) con campos 'username' y 'password'.
    El campo 'username' recibe el email del usuario.
    Tras MAX_INTENTOS fallos seguidos la cuenta se bloquea BLOQUEO_MINUTOS minutos (RNF-05).
    """
    email = form_data.username.strip().lower()           # mismo formato con el que se guardan los correos
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    ahora = datetime.now(timezone.utc)

    # 1) Cuenta bloqueada: se corta ANTES de mirar la contraseña, así acertarla durante el bloqueo no sirve.
    if user is not None and user.bloqueado_hasta is not None and user.bloqueado_hasta > ahora:
        minutos = max(1, math.ceil((user.bloqueado_hasta - ahora).total_seconds() / 60))
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail=f"Cuenta bloqueada temporalmente. Intenta de nuevo en {minutos} minuto(s)",
        )

    # 2) Credenciales incorrectas
    if user is None or not verify_password(form_data.password, user.hashed_password):
        if user is not None:                             # si el email no existe no hay contador que subir
            user.intentos_fallidos += 1
            bloqueada = user.intentos_fallidos >= MAX_INTENTOS
            if bloqueada:
                user.bloqueado_hasta = ahora + timedelta(minutes=BLOQUEO_MINUTOS)
                user.intentos_fallidos = 0               # el contador parte de cero al terminar el bloqueo
            # commit EXPLÍCITO antes de lanzar el error: get_db hace rollback si la petición termina
            # en excepción, y sin esto se perdería el intento fallido que acabamos de contar.
            await db.commit()
            if bloqueada:
                raise HTTPException(
                    status_code=status.HTTP_423_LOCKED,
                    detail=f"Cuenta bloqueada temporalmente. Intenta de nuevo en {BLOQUEO_MINUTOS} minuto(s)",
                )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o contraseña incorrectos",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cuenta desactivada — contacte al administrador",
        )

    # 3) Login correcto: se limpia cualquier rastro de intentos fallidos o bloqueo vencido
    if user.intentos_fallidos != 0 or user.bloqueado_hasta is not None:
        user.intentos_fallidos = 0
        user.bloqueado_hasta = None
        await db.commit()

    token = create_access_token({"sub": user.email, "rol": user.rol.value})

    return Token(access_token=token)


@router.get("/me", response_model=UserRead)
async def get_me(current_user: User = Depends(get_current_user)):
    """
    Devuelve los datos del usuario autenticado.
    Sirve para probar el JWT y para que el frontend sepa quién está logueado.
    """
    return current_user


@router.patch("/me", response_model=UserRead)
async def editar_me(
    data: UserSelfUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """El usuario edita su propio nombre y facultad. El rol no se puede tocar desde aquí."""
    for field, value in data.model_dump(exclude_unset=True).items():   # solo los campos enviados
        setattr(current_user, field, value)
    current_user.updated_by = str(current_user.id)
    await db.commit()
    await db.refresh(current_user)
    return current_user


@router.post("/cambiar-password", status_code=status.HTTP_204_NO_CONTENT)
async def cambiar_password(
    data: PasswordChange,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cambia la contraseña propia. Exige la actual, por si alguien usa una sesión ajena abierta."""
    if not verify_password(data.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La contraseña actual es incorrecta")
    if data.current_password == data.new_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La nueva contraseña debe ser distinta")

    current_user.hashed_password = hash_password(data.new_password)    # se guarda el hash, nunca el texto
    current_user.updated_by = str(current_user.id)
    await db.commit()
    # 204 = éxito sin cuerpo: no se devuelve nada
