from datetime import date, time
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import Patient, Doctor, MedicalSchedule, AccountingAccount, User, JournalEntry, JournalDetail, AppointmentChangeLog, Appointment
from app.schemas import AppointmentCreate, AppointmentChange, InvoiceCreate, InvoiceItemIn
from app.services.patients import valid_ecuadorian_id
from app.services.appointments import create_appointment, change_appointment
from app.services.accounting import create_invoice
from app.security import hash_password, verify_password


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = Session()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_ecuadorian_id_validation():
    assert valid_ecuadorian_id("1710034065") is True
    assert valid_ecuadorian_id("1710034066") is False
    assert valid_ecuadorian_id("123") is False


def test_password_is_hashed_and_verified():
    encoded = hash_password("ClaveSegura123")
    assert encoded != "ClaveSegura123"
    assert verify_password("ClaveSegura123", encoded) is True
    assert verify_password("ClaveIncorrecta123", encoded) is False
    with pytest.raises(ValueError):
        hash_password("corta")


def test_appointment_rejects_overlapping_slot(db):
    patient = Patient(identification_type="CEDULA", identification="1710034065", last_names="Pérez",
                      first_names="Ana", birth_date=date(1990, 1, 1), phone="0999999999")
    doctor = Doctor(identification="DOC-1", last_names="Mora", first_names="Luis",
                    professional_registration="REG-1", phone="0991111111", email="doc@test.local")
    db.add_all([patient, doctor])
    db.flush()
    db.add(MedicalSchedule(doctor_id=doctor.id, weekday=0, start_time=time(8), end_time=time(12), interval_minutes=30))
    db.commit()
    first = AppointmentCreate(patient_id=patient.id, doctor_id=doctor.id,
                              appointment_date=date(2026, 12, 21), start_time=time(9),
                              end_time=time(9, 30), motive="Control")
    create_appointment(db, first, user_id=None)
    overlapping = AppointmentCreate(patient_id=patient.id, doctor_id=doctor.id,
                                    appointment_date=date(2026, 12, 21), start_time=time(9, 15),
                                    end_time=time(9, 45), motive="Solapamiento")
    with pytest.raises(HTTPException) as exc:
        create_appointment(db, overlapping, user_id=None)
    assert exc.value.status_code == 409


def test_invoice_and_accounting_entry_are_atomic_and_balanced(db):
    patient = Patient(identification_type="CEDULA", identification="1710034065", last_names="Pérez",
                      first_names="Ana", birth_date=date(1990, 1, 1), phone="0999999999")
    cash = AccountingAccount(code="1.1.01", name="Caja", account_type="Activo", nature="Deudora", level=2)
    revenue = AccountingAccount(code="4.1.01", name="Ingresos", account_type="Ingreso", nature="Acreedora", level=2)
    db.add_all([patient, cash, revenue]); db.commit()
    user = User(identification="U-1", names="Admin", email="admin@test.local", username="admin",
                password_hash=hash_password("Admin123456"), role="Administrador")
    db.add(user); db.commit()
    data = InvoiceCreate(patient_id=patient.id, items=[InvoiceItemIn(description="Consulta", quantity=1, unit_price=20)],
                         payment_method="Efectivo")
    invoice = create_invoice(db, data, user.id)
    assert invoice.total == 23.0
    entry = db.query(JournalEntry).filter_by(transaction_id=1).first()
    details = db.query(JournalDetail).filter_by(entry_id=entry.id).all()
    assert sum(x.debit for x in details) == sum(x.credit for x in details) == 23.0


def test_reschedule_records_change_history(db):
    patient = Patient(identification_type="CEDULA", identification="1710034065", last_names="Pérez",
                      first_names="Ana", birth_date=date(1990, 1, 1), phone="0999999999")
    doctor = Doctor(identification="DOC-2", last_names="Mora", first_names="Luis",
                    professional_registration="REG-2", phone="0991111111", email="doc2@test.local")
    db.add_all([patient, doctor]); db.flush()
    db.add(MedicalSchedule(doctor_id=doctor.id, weekday=0, start_time=time(8), end_time=time(12), interval_minutes=30))
    db.commit()
    data = AppointmentCreate(patient_id=patient.id, doctor_id=doctor.id,
                             appointment_date=date(2026, 12, 21), start_time=time(9),
                             end_time=time(9, 30), motive="Control")
    appointment = create_appointment(db, data, user_id=None)
    change = AppointmentChange(reason="Solicitud del paciente", appointment_date=date(2026, 12, 21),
                               start_time=time(10), end_time=time(10, 30))
    updated = change_appointment(db, appointment, change, cancel=False, user_id=None)
    log = db.query(AppointmentChangeLog).filter_by(appointment_id=appointment.id).one()
    assert updated.status == "Pendiente"
    assert updated.start_time == time(10)
    assert log.action == "Reprogramación"
    assert log.previous_start == time(9)
