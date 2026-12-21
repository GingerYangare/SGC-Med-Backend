from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.database import Base, engine, SessionLocal
from app.models import User, AccountingAccount, GeneralParameter
from app.security import hash_password
from app.controllers import auth, patients, doctors, appointments, public_api, consultations, certificates, accounting, configuration, reports

Base.metadata.create_all(bind=engine)


def seed_initial_data():
    db = SessionLocal()
    try:
        admin = db.query(User).filter_by(username=settings.admin_username).first()
        if not admin:
            admin = User(identification="ADMIN-SGC-MED", names="Administrador inicial",
                         email=settings.admin_email, username=settings.admin_username,
                         password_hash=hash_password(settings.admin_password), role="Administrador")
            db.add(admin)
        seed_accounts = [
            ("1.1.01", "Caja general", "Activo", "Deudora", 2),
            ("4.1.01", "Ingresos por servicios médicos", "Ingreso", "Acreedora", 2),
            ("5.1.01", "Gastos operativos", "Gasto", "Deudora", 2),
        ]
        for code, name, kind, nature, level in seed_accounts:
            if not db.query(AccountingAccount).filter_by(code=code).first():
                db.add(AccountingAccount(code=code, name=name, account_type=kind, nature=nature, level=level))
        parameters = {"iva_rate": str(settings.iva_rate), "appointment_duration_minutes": "30", "reminder_hours": "24"}
        for key, value in parameters.items():
            if not db.query(GeneralParameter).filter_by(key=key).first():
                db.add(GeneralParameter(key=key, value=value))
        db.commit()
    finally:
        db.close()


seed_initial_data()
app = FastAPI(
    title="API del Sistema de Gestión de Citas Médicas (SGC-Med)",
    description="""
    Backend del Sistema de Gestión de Citas para un Consultorio Médico.

    Esta API REST permite gestionar:

    - Usuarios y perfiles de acceso.
    - Pacientes y colaboradores.
    - Citas médicas y calendarios de atención.
    - Consultas e historias clínicas.
    - Prescripciones y órdenes médicas.
    - Certificados médicos.
    - Ingresos, egresos y contabilidad.
    - Reportes del consultorio.

    Incluye autenticación mediante tokens y control de acceso por perfiles.
    """,
    version="1.0.0",
    openapi_url=f"{settings.api_v1_prefix}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

api = settings.api_v1_prefix
app.include_router(auth.router, prefix=api)
app.include_router(patients.router, prefix=api)
app.include_router(doctors.router, prefix=api)
app.include_router(appointments.router, prefix=api)
app.include_router(public_api.router, prefix=api)
app.include_router(consultations.router, prefix=api)
app.include_router(certificates.router, prefix=api)
app.include_router(accounting.router, prefix=api)
app.include_router(configuration.router, prefix=api)
app.include_router(reports.router, prefix=api)


@app.get("/", tags=["Estado"])
def root():
    return {"system": "SGC-Med", "status": "running", "docs": "/docs", "api": api}


@app.get("/health", tags=["Estado"])
def health():
    return {"status": "ok"}
