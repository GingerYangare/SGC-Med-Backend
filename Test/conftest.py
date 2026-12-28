"""Fixtures compartidas para las pruebas automatizadas de SGC-Med."""
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.models import User
from app.security import get_current_user, hash_password
from app.controllers import (
    accounting,
    appointments,
    auth,
    certificates,
    configuration,
    consultations,
    doctors,
    patients,
    public_api,
    reports,
)


@pytest.fixture
def db_session():
    """Crea una base SQLite aislada en memoria para cada prueba."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def admin_user(db_session):
    user = User(
        identification="ADMIN-TEST-01",
        names="Administradora de prueba",
        email="admin.pruebas@sgcmed.test",
        username="admin_test",
        password_hash=hash_password("AdminPruebas123"),
        role="Administrador",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def api_app(db_session, admin_user):
    app = FastAPI(title="SGC-Med pruebas")
    prefix = "/api/v1"
    for router in (
        auth.router,
        patients.router,
        doctors.router,
        appointments.router,
        public_api.router,
        consultations.router,
        certificates.router,
        accounting.router,
        configuration.router,
        reports.router,
    ):
        app.include_router(router, prefix=prefix)

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: admin_user
    return app


@pytest.fixture
def client(api_app):
    with TestClient(api_app) as test_client:
        yield test_client


@pytest.fixture
def switch_user(api_app, db_session):
    """Permite cambiar el usuario autenticado en pruebas de permisos."""
    def _switch(role: str):
        user = User(
            identification=f"USER-{role}",
            names=f"Usuario {role}",
            email=f"{role.lower()}@sgcmed.test",
            username=f"user_{role.lower()}",
            password_hash=hash_password("UsuarioPrueba123"),
            role=role,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        api_app.dependency_overrides[get_current_user] = lambda: user
        return user
    return _switch


def add_patient(db_session, identification="1710034065", consent=True, email="ana@sgcmed.test"):
    from app.models import Patient
    from datetime import datetime

    patient = Patient(
        identification_type="CEDULA",
        identification=identification,
        last_names="Pérez",
        first_names="Ana",
        birth_date=date(1990, 1, 1),
        phone="0999999999",
        email=email,
        consent_at=datetime.utcnow() if consent else None,
    )
    db_session.add(patient)
    db_session.commit()
    db_session.refresh(patient)
    return patient


def add_doctor(db_session, identification="DOC-TEST-01"):
    from app.models import Doctor, Specialty

    specialty = Specialty(name="Medicina general")
    doctor = Doctor(
        identification=identification,
        last_names="Mora",
        first_names="Luis",
        professional_registration=f"REG-{identification}",
        phone="0991111111",
        email="luis.mora@sgcmed.test",
        specialties=[specialty],
    )
    db_session.add(doctor)
    db_session.commit()
    db_session.refresh(doctor)
    return doctor
