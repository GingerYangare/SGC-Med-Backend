from datetime import datetime
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.models import Patient, AuditLog
from app.repositories.core import PatientRepository
from app.schemas import PatientCreate, PatientUpdate


def valid_ecuadorian_id(value: str) -> bool:
    if not value.isdigit() or len(value) != 10:
        return False
    province = int(value[:2])
    if not 1 <= province <= 24 or int(value[2]) >= 6:
        return False
    total = 0
    for index, char in enumerate(value[:9]):
        digit = int(char) * (2 if index % 2 == 0 else 1)
        total += digit - 9 if digit > 9 else digit
    verifier = (10 - total % 10) % 10
    return verifier == int(value[9])


def _audit(db: Session, user_id: int, patient_id: int, action: str, details: str):
    db.add(AuditLog(user_id=user_id, patient_id=patient_id, action=action, details=details))


def create_patient(db: Session, data: PatientCreate, user_id: int) -> Patient:
    repo = PatientRepository(db)
    if data.identification_type == "CEDULA" and not valid_ecuadorian_id(data.identification):
        raise HTTPException(400, "La cédula ecuatoriana no es válida. Verifique sus 10 dígitos.")
    if repo.by_identification(data.identification):
        raise HTTPException(409, "El paciente ya está registrado con esa identificación.")
    if not data.consent:
        consent_at, consent_by = None, None
    else:
        consent_at, consent_by = datetime.utcnow(), user_id
    patient = Patient(**data.model_dump(exclude={"consent"}), consent_at=consent_at, consent_by_id=consent_by)
    db.add(patient)
    db.flush()
    _audit(db, user_id, patient.id, "CREACIÓN", "Registro inicial del paciente.")
    db.commit()
    db.refresh(patient)
    return patient


def update_patient(db: Session, patient: Patient, data: PatientUpdate, user_id: int) -> Patient:
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(patient, key, value)
    patient.updated_at = datetime.utcnow()
    _audit(db, user_id, patient.id, "MODIFICACIÓN", f"Campos actualizados: {', '.join(changes.keys())}.")
    db.commit()
    db.refresh(patient)
    return patient


def audit_patient_access(db: Session, patient_id: int, user_id: int, action: str):
    _audit(db, user_id, patient_id, action, "Acceso a información del paciente/historia clínica.")
    db.commit()
