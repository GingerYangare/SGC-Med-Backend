
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import LoginIn, UserCreate, UserOut
from app.security import (
    hash_password,
    verify_password,
    create_access_token,
    require_roles
)

router = APIRouter(
    prefix="/auth",
    tags=["Autenticación y usuarios"]
)


@router.post(
    "/login",
    summary="Iniciar sesión",
    description=(
        "Autentica a un usuario mediante su nombre de usuario y contraseña. "
        "Si las credenciales son correctas, genera un token de acceso. "
        "Después de cinco intentos fallidos consecutivos, la cuenta se "
        "bloquea temporalmente durante 15 minutos."
    ),
    response_description="Token de acceso y datos del usuario autenticado.",
    responses={
        401: {"description": "Usuario o contraseña incorrectos."},
        423: {"description": "La cuenta está bloqueada temporalmente."}
    }
)
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter_by(username=data.username).first()
    now = datetime.utcnow()

    if not user or not user.active:
        raise HTTPException(
            401,
            "Usuario o contraseña incorrectos."
        )

    if user.locked_until and user.locked_until > now:
        raise HTTPException(
            423,
            "La cuenta está bloqueada temporalmente. Intente nuevamente en 15 minutos."
        )

    if not verify_password(data.password, user.password_hash):
        user.failed_attempts += 1

        if user.failed_attempts >= 5:
            user.failed_attempts = 0
            user.locked_until = now + timedelta(minutes=15)

        db.commit()

        raise HTTPException(
            401,
            "Usuario o contraseña incorrectos."
        )

    user.failed_attempts = 0
    user.locked_until = None
    user.last_activity = now

    token = create_access_token(user)
    db.commit()

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in_minutes": 15,
        "user": {
            "id": user.id,
            "username": user.username,
            "role": user.role
        }
    }


@router.post(
    "/users",
    response_model=UserOut,
    summary="Registrar usuario",
    description=(
        "Permite al Administrador registrar nuevos usuarios del sistema. "
        "Se almacenan sus datos personales, correo electrónico, nombre "
        "de usuario, contraseña protegida mediante hash y perfil de acceso. "
        "No se permiten nombres de usuario, correos o identificaciones duplicadas."
    ),
    response_description="Información del usuario registrado.",
    responses={
        409: {"description": "Ya existe un usuario con esos datos."}
    }
)
def create_user(
    data: UserCreate,
    db: Session = Depends(get_db),
    _admin=Depends(require_roles("Administrador"))
):
    if db.query(User).filter(
        (User.username == data.username)
        | (User.email == data.email)
        | (User.identification == data.identification)
    ).first():
        raise HTTPException(
            409,
            "Ya existe un usuario con ese nombre, correo o identificación."
        )

    user = User(
        identification=data.identification,
        names=data.names,
        email=str(data.email),
        username=data.username,
        password_hash=hash_password(data.password),
        role=data.role
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


@router.patch(
    "/users/{user_id}",
    summary="Actualizar usuario",
    description=(
        "Permite al Administrador modificar los datos de un usuario existente. "
        "Se pueden actualizar los nombres, correo electrónico, perfil y estado. "
        "No se permite modificar la contraseña mediante este servicio."
    ),
    response_description="Datos actualizados del usuario.",
    responses={
        400: {"description": "Los datos o el perfil proporcionados no son válidos."},
        404: {"description": "No se encontró el usuario solicitado."},
        409: {"description": "El correo electrónico ya está registrado."}
    }
)
def update_user(
    user_id: int,
    data: dict,
    db: Session = Depends(get_db),
    _admin=Depends(require_roles("Administrador"))
):
    user = db.get(User, user_id)

    if not user:
        raise HTTPException(404, "Usuario no encontrado.")

    allowed = {"names", "email", "role", "active"}

    if set(data) - allowed:
        raise HTTPException(
            400,
            "Solo se pueden modificar nombres, correo, perfil y estado."
        )

    if "role" in data and data["role"] not in {
        "Administrador", "Médico", "Recepción", "Contador"
    }:
        raise HTTPException(400, "Perfil no válido.")

    if "email" in data:
        other = db.query(User).filter(
            User.email == data["email"],
            User.id != user_id
        ).first()

        if other:
            raise HTTPException(409, "El correo ya está registrado.")

    for key, value in data.items():
        setattr(user, key, value)

    db.commit()
    db.refresh(user)

    return {
        "id": user.id,
        "username": user.username,
        "names": user.names,
        "email": user.email,
        "role": user.role,
        "active": user.active
    }


@router.get(
    "/users",
    response_model=list[UserOut],
    summary="Consultar usuarios",
    description=(
        "Obtiene el listado de usuarios registrados en el sistema, "
        "ordenados alfabéticamente por nombres. Este servicio está "
        "disponible únicamente para el perfil Administrador."
    ),
    response_description="Listado de usuarios registrados."
)
def list_users(
    db: Session = Depends(get_db),
    _admin=Depends(require_roles("Administrador"))
):
    return db.query(User).order_by(User.names).all()


@router.patch(
    "/users/{user_id}/deactivate",
    summary="Inactivar usuario",
    description=(
        "Permite al Administrador inactivar una cuenta de usuario. "
        "El registro se conserva en la base de datos, pero el usuario "
        "ya no podrá iniciar sesión."
    ),
    response_description="Confirmación de la inactivación del usuario.",
    responses={
        404: {"description": "No se encontró el usuario solicitado."}
    }
)
def deactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    _admin=Depends(require_roles("Administrador"))
):
    user = db.get(User, user_id)

    if not user:
        raise HTTPException(404, "Usuario no encontrado.")

    user.active = False
    db.commit()

    return {"message": "Usuario inactivado."}
