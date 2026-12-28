from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.models import User
from app.security import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)


def _user(db, username="security_user", role="Administrador", active=True):
    user = User(
        identification=f"ID-{username}", names="Usuario de prueba",
        email=f"{username}@sgcmed.test", username=username,
        password_hash=hash_password("Seguridad123"), role=role, active=active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_hash_password_rejects_without_digits_or_letters():
    with pytest.raises(ValueError):
        hash_password("SoloLetrasSinNumero")
    with pytest.raises(ValueError):
        hash_password("1234567890")
    assert verify_password("Seguridad123", hash_password("Seguridad123"))


def test_get_current_user_requires_token(db_session):
    with pytest.raises(HTTPException) as exc:
        get_current_user(None, db_session)
    assert exc.value.status_code == 401
    assert "Token" in exc.value.detail


def test_get_current_user_rejects_invalid_token(db_session):
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token-invalido")
    with pytest.raises(HTTPException) as exc:
        get_current_user(credentials, db_session)
    assert exc.value.status_code == 401
    assert "inválido" in exc.value.detail


def test_get_current_user_accepts_valid_token_and_updates_activity(db_session):
    user = _user(db_session)
    token = create_access_token(user)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    result = get_current_user(credentials, db_session)
    assert result.id == user.id
    assert result.last_activity is not None


def test_get_current_user_rejects_inactive_user(db_session):
    user = _user(db_session, active=False)
    token = create_access_token(user)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with pytest.raises(HTTPException) as exc:
        get_current_user(credentials, db_session)
    assert exc.value.status_code == 401


def test_get_current_user_rejects_expired_session_by_inactivity(db_session):
    user = _user(db_session)
    user.last_activity = datetime.utcnow() - timedelta(minutes=16)
    db_session.commit()
    token = create_access_token(user)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with pytest.raises(HTTPException) as exc:
        get_current_user(credentials, db_session)
    assert exc.value.status_code == 401
    assert "inactividad" in exc.value.detail


def test_role_dependency_rejects_wrong_profile(db_session):
    user = _user(db_session, role="Recepción")
    dependency = require_roles("Administrador")
    with pytest.raises(HTTPException) as exc:
        dependency(user)
    assert exc.value.status_code == 403


def test_role_dependency_accepts_allowed_profile(db_session):
    user = _user(db_session, role="Administrador")
    dependency = require_roles("Administrador", "Contador")
    assert dependency(user) is user
