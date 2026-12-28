from datetime import date, time, datetime

from app.models import (
    Patient, Doctor, MedicalSchedule, Appointment, Consultation,
    AccountingAccount, CashTransaction, JournalEntry, JournalDetail,
    GeneralParameter, Invoice, ThirdParty,
)
from app.schemas import AppointmentCreate
from app.services.appointments import create_appointment
from tests.conftest import add_patient, add_doctor


API = "/api/v1"


def _patient_payload(**overrides):
    payload = {
        "identification_type": "CEDULA", "identification": "1710034065",
        "last_names": "Pérez", "first_names": "Ana", "birth_date": "1990-01-01",
        "phone": "0999999999", "email": "ana@example.com", "consent": True,
    }
    payload.update(overrides)
    return payload


def _doctor_payload(**overrides):
    payload = {
        "identification": "DOC-API-01", "last_names": "Mora", "first_names": "Luis",
        "professional_registration": "REG-API-01", "phone": "0991111111",
        "email": "luis@example.com", "specialties": ["Medicina general"],
    }
    payload.update(overrides)
    return payload


def _create_appointment(db, patient, doctor, status="Pendiente"):
    item = Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=date(2026, 12, 28), start_time=time(9), end_time=time(9, 30),
        motive="Control médico", status=status,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def test_auth_login_success_returns_bearer_token(client, admin_user):
    response = client.post(f"{API}/auth/login", json={"username": admin_user.username, "password": "AdminPruebas123"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in_minutes"] == 15
    assert body["user"]["role"] == "Administrador"
    assert body["access_token"]


def test_auth_login_five_failed_attempts_lock_account(client, admin_user, db_session):
    for _ in range(5):
        response = client.post(f"{API}/auth/login", json={"username": admin_user.username, "password": "Incorrecta123"})
        assert response.status_code == 401
    db_session.refresh(admin_user)
    assert admin_user.failed_attempts == 0
    assert admin_user.locked_until is not None
    blocked = client.post(f"{API}/auth/login", json={"username": admin_user.username, "password": "AdminPruebas123"})
    assert blocked.status_code == 423


def test_auth_user_crud_and_duplicate_validation(client, db_session):
    payload = {
        "identification": "USER-NEW-01", "names": "María López",
        "email": "maria.lopez@example.com", "username": "mlopez",
        "password": "MariaSegura123", "role": "Recepción",
    }
    created = client.post(f"{API}/auth/users", json=payload)
    assert created.status_code == 200
    assert created.json()["username"] == "mlopez"
    duplicate = client.post(f"{API}/auth/users", json=payload)
    assert duplicate.status_code == 409

    listed = client.get(f"{API}/auth/users")
    assert listed.status_code == 200
    assert any(item["username"] == "mlopez" for item in listed.json())

    user_id = created.json()["id"]
    updated = client.patch(f"{API}/auth/users/{user_id}", json={"names": "María P. López", "active": True})
    assert updated.status_code == 200
    assert updated.json()["names"] == "María P. López"

    deactivated = client.patch(f"{API}/auth/users/{user_id}/deactivate")
    assert deactivated.status_code == 200
    assert deactivated.json()["message"] == "Usuario inactivado."
    db_user = db_session.get(__import__("app.models", fromlist=["User"]).User, user_id)
    assert db_user.active is False


def test_auth_admin_endpoint_rejects_reception_role(client, switch_user):
    switch_user("Recepción")
    response = client.get(f"{API}/auth/users")
    assert response.status_code == 403


def test_patient_registration_search_update_consent_and_third_party(client, db_session):
    created = client.post(f"{API}/patients", json=_patient_payload())
    assert created.status_code == 200
    patient_id = created.json()["id"]
    assert created.json()["identification"] == "1710034065"
    assert created.json()["consent_at"] is not None

    duplicate = client.post(f"{API}/patients", json=_patient_payload())
    assert duplicate.status_code == 409
    invalid = client.post(f"{API}/patients", json=_patient_payload(identification="1710034066"))
    assert invalid.status_code == 400

    searched = client.get(f"{API}/patients", params={"q": "Pérez"})
    assert searched.status_code == 200
    assert len(searched.json()) == 1

    detail = client.get(f"{API}/patients/{patient_id}")
    assert detail.status_code == 200
    updated = client.patch(f"{API}/patients/{patient_id}", json={"phone": "0988888888"})
    assert updated.status_code == 200
    assert updated.json()["phone"] == "0988888888"

    consent = client.post(f"{API}/patients/{patient_id}/consent")
    assert consent.status_code == 200
    assert consent.json()["message"] == "Consentimiento registrado."

    third = client.post(f"{API}/patients/third-parties", json={
        "identification": "1790012345001", "legal_name": "Empresa de prueba",
        "email": "facturacion@empresa.com", "patient_ids": [patient_id],
    })
    assert third.status_code == 200
    assert third.json()["patients"] == [patient_id]

    missing = client.get(f"{API}/patients/99999")
    assert missing.status_code == 404


def test_doctor_creation_schedule_exception_and_deactivation(client, db_session):
    response = client.post(f"{API}/doctors", json=_doctor_payload())
    assert response.status_code == 200
    doctor_id = response.json()["id"]
    assert response.json()["specialties"] == ["Medicina general"]
    assert client.get(f"{API}/doctors").status_code == 200

    schedule = client.post(f"{API}/doctors/{doctor_id}/schedules", json={
        "weekday": 0, "start_time": "08:00:00", "end_time": "12:00:00", "interval_minutes": 30,
    })
    assert schedule.status_code == 200
    invalid_schedule = client.post(f"{API}/doctors/{doctor_id}/schedules", json={
        "weekday": 0, "start_time": "12:00:00", "end_time": "08:00:00", "interval_minutes": 30,
    })
    assert invalid_schedule.status_code == 400

    partial_exception = client.post(f"{API}/doctors/{doctor_id}/exceptions", json={
        "exception_date": "2026-12-28", "reason": "Reunión", "blocks_day": False,
        "start_time": "09:00:00", "end_time": "10:00:00",
    })
    assert partial_exception.status_code == 200
    invalid_exception = client.post(f"{API}/doctors/{doctor_id}/exceptions", json={
        "exception_date": "2026-12-28", "reason": "Bloqueo inválido", "blocks_day": False,
    })
    assert invalid_exception.status_code == 400

    no_pending = client.patch(f"{API}/doctors/{doctor_id}/deactivate")
    assert no_pending.status_code == 200


def test_appointment_api_rejects_overlap_and_lists_schedule(client, db_session):
    patient = add_patient(db_session)
    doctor = add_doctor(db_session)
    db_session.add(MedicalSchedule(doctor_id=doctor.id, weekday=0, start_time=time(8), end_time=time(12), interval_minutes=30))
    db_session.commit()
    payload = {
        "patient_id": patient.id, "doctor_id": doctor.id,
        "appointment_date": "2026-12-28", "start_time": "09:00:00",
        "end_time": "09:30:00", "motive": "Control médico",
    }
    created = client.post(f"{API}/appointments", json=payload)
    assert created.status_code == 200
    assert created.json()["status"] == "Pendiente"

    overlap = client.post(f"{API}/appointments", json={**payload, "start_time": "09:15:00", "end_time": "09:45:00"})
    assert overlap.status_code == 409

    listed = client.get(f"{API}/appointments", params={"day": "2026-12-28", "doctor_id": doctor.id})
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["patient"] == "Ana Pérez"

    invalid_range = client.get(f"{API}/appointments", params={"start_date": "2026-12-29", "end_date": "2026-12-28"})
    assert invalid_range.status_code == 400


def test_appointment_reschedule_and_cancel_endpoints(client, db_session):
    patient = add_patient(db_session)
    doctor = add_doctor(db_session)
    db_session.add(MedicalSchedule(doctor_id=doctor.id, weekday=0, start_time=time(8), end_time=time(12), interval_minutes=30))
    db_session.commit()
    item = _create_appointment(db_session, patient, doctor)
    moved = client.patch(f"{API}/appointments/{item.id}/reschedule", json={
        "reason": "Cambio solicitado", "appointment_date": "2026-12-28",
        "start_time": "10:00:00", "end_time": "10:30:00",
    })
    assert moved.status_code == 200
    assert moved.json()["start_time"] == "10:00:00"
    canceled = client.patch(f"{API}/appointments/{item.id}/cancel", json={"reason": "No puede asistir"})
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "Cancelada"


def test_external_appointments_endpoint_groups_statuses(client, db_session):
    patient = add_patient(db_session)
    doctor = add_doctor(db_session)
    for status in ("Pendiente", "Atendida", "Cancelada"):
        _create_appointment(db_session, patient, doctor, status=status)
    response = client.get(f"{API}/pacientes/{patient.identification}/citas")
    assert response.status_code == 200
    body = response.json()
    assert len(body["pendientes"]) == 1
    assert len(body["atendidas"]) == 1
    assert len(body["canceladas"]) == 1
    assert body["pendientes"][0]["medico"] == "Luis Mora"
    assert client.get(f"{API}/pacientes/0000000000/citas").status_code == 404


def test_consultation_requires_patient_consent_and_closes_appointment(client, db_session, switch_user):
    switch_user("Médico")
    patient = add_patient(db_session, consent=False)
    doctor = add_doctor(db_session)
    item = _create_appointment(db_session, patient, doctor)
    payload = {
        "appointment_id": item.id, "motive": "Dolor de cabeza", "history": "Sin antecedentes relevantes",
        "blood_pressure": "120/80", "heart_rate": 72, "temperature": 36.5,
        "weight": 65, "height": 1.65, "physical_exam": "Sin hallazgos",
        "diagnosis_cie10": "R51", "treatment_plan": "Hidratación y control",
    }
    rejected = client.post(f"{API}/consultations", json=payload)
    assert rejected.status_code == 409

    patient.consent_at = datetime.utcnow()
    db_session.commit()
    created = client.post(f"{API}/consultations", json=payload)
    assert created.status_code == 200
    assert created.json()["status"] == "Cerrada"
    db_session.refresh(item)
    assert item.status == "Atendida"

    duplicate = client.post(f"{API}/consultations", json=payload)
    assert duplicate.status_code == 409


def test_consultation_addendum_prescription_and_order(client, db_session, switch_user):
    switch_user("Médico")
    patient = add_patient(db_session)
    doctor = add_doctor(db_session)
    item = _create_appointment(db_session, patient, doctor, status="Atendida")
    consultation = Consultation(appointment_id=item.id, motive="Control", diagnosis_cie10="Z00.0", treatment_plan="Seguimiento", status="Cerrada")
    db_session.add(consultation)
    db_session.commit()
    db_session.refresh(consultation)

    addendum = client.post(f"{API}/consultations/{consultation.id}/addenda", json={"content": "Se agrega observación clínica."})
    assert addendum.status_code == 200
    rx = client.post(f"{API}/consultations/prescriptions", json={
        "consultation_id": consultation.id,
        "items": [{"medicine": "Paracetamol", "dose": "500 mg", "route": "Oral", "frequency": "Cada 8 horas", "duration": "3 días"}],
    })
    assert rx.status_code == 200
    assert rx.json()["items"][0]["medicine"] == "Paracetamol"
    order = client.post(f"{API}/consultations/orders", json={
        "consultation_id": consultation.id, "exam_type": "Laboratorio",
        "clinical_indication": "Control general", "priority": "Normal",
    })
    assert order.status_code == 200
    assert order.json()["exam_type"] == "Laboratorio"


def test_certificate_requires_rest_days_and_assigns_sequence(client, db_session, switch_user):
    switch_user("Médico")
    patient = add_patient(db_session)
    doctor = add_doctor(db_session)
    appointment = _create_appointment(db_session, patient, doctor, status="Atendida")
    consultation = Consultation(appointment_id=appointment.id, motive="Control", diagnosis_cie10="Z00.0", treatment_plan="Reposo", status="Cerrada")
    db_session.add(consultation)
    db_session.commit()
    db_session.refresh(consultation)

    invalid = client.post(f"{API}/certificates", json={
        "consultation_id": consultation.id, "certificate_type": "Reposo", "issue_date": "2026-12-28",
        "doctor_signature": "Dr. Luis Mora",
    })
    assert invalid.status_code == 400
    created = client.post(f"{API}/certificates", json={
        "consultation_id": consultation.id, "certificate_type": "Reposo", "issue_date": "2026-12-28",
        "rest_days": 2, "doctor_signature": "Dr. Luis Mora",
    })
    assert created.status_code == 200
    assert created.json()["number"] == 1


def test_account_creation_validation_and_parameter_update(client, db_session):
    account = client.post(f"{API}/accounts", json={
        "code": "1", "name": "Activos", "account_type": "Activo", "nature": "Deudora", "level": 1,
    })
    assert account.status_code == 200
    child = client.post(f"{API}/accounts", json={
        "code": "1.1", "name": "Caja", "account_type": "Activo", "nature": "Deudora", "level": 2,
        "parent_id": account.json()["id"],
    })
    assert child.status_code == 200
    bad_parent = client.post(f"{API}/accounts", json={
        "code": "1.1.1", "name": "Bancos", "account_type": "Activo", "nature": "Deudora", "level": 3,
        "parent_id": account.json()["id"],
    })
    assert bad_parent.status_code == 400
    assert client.get(f"{API}/accounts").status_code == 200

    updated = client.put(f"{API}/configuration/parameters", json={"key": "reminder_hours", "value": "24"})
    assert updated.status_code == 200
    assert updated.json()["value"] == "24"
    listed = client.get(f"{API}/configuration/parameters")
    assert listed.status_code == 200


def test_expense_invoice_journal_and_cancel_routes(client, db_session):
    patient = add_patient(db_session)
    cash = AccountingAccount(code="1.1.01", name="Caja", account_type="Activo", nature="Deudora", level=2)
    revenue = AccountingAccount(code="4.1.01", name="Ingresos", account_type="Ingreso", nature="Acreedora", level=2)
    expense_account = AccountingAccount(code="5.1.01", name="Gastos", account_type="Gasto", nature="Deudora", level=2)
    db_session.add_all([cash, revenue, expense_account])
    db_session.commit()

    invoice = client.post(f"{API}/invoices", json={
        "patient_id": patient.id, "items": [{"description": "Consulta", "quantity": 1, "unit_price": 20}],
        "payment_method": "Efectivo",
    })
    assert invoice.status_code == 200
    assert invoice.json()["total"] == 23.0
    invoice_id = invoice.json()["id"]

    expense = client.post(f"{API}/expenses", json={
        "concept": "Material de oficina", "amount": 10, "payment_method": "Efectivo",
        "beneficiary": "Proveedor", "expense_account_id": expense_account.id,
    })
    assert expense.status_code == 200
    assert expense.json()["transaction_type"] == "Egreso"

    assert client.get(f"{API}/invoices").status_code == 200
    assert client.get(f"{API}/cash-transactions").status_code == 200
    journal = client.get(f"{API}/journal")
    assert journal.status_code == 200
    assert all(row["debit_total"] == row["credit_total"] for row in journal.json())

    canceled = client.patch(f"{API}/invoices/{invoice_id}/cancel", json={"reason": "Documento duplicado"})
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "Anulado"


def test_administrative_staff_requires_mandatory_fields(client):
    invalid = client.post(f"{API}/configuration/administrative-staff", json={"identification": "STAFF-1"})
    assert invalid.status_code == 400
    valid = client.post(f"{API}/configuration/administrative-staff", json={
        "identification": "STAFF-1", "last_names": "Gómez", "first_names": "Carla",
        "position": "Recepción", "phone": "0992222222", "email": "carla@sgcmed.test",
    })
    assert valid.status_code == 200
    assert valid.json()["first_names"] == "Carla"


def test_reports_export_pdf_and_xlsx(client, db_session):
    patient = add_patient(db_session)
    cash = AccountingAccount(code="1.1.01", name="Caja", account_type="Activo", nature="Deudora", level=2)
    revenue = AccountingAccount(code="4.1.01", name="Ingresos", account_type="Ingreso", nature="Acreedora", level=2)
    db_session.add_all([cash, revenue])
    db_session.commit()
    invoice = client.post(f"{API}/invoices", json={
        "patient_id": patient.id, "items": [{"description": "Consulta", "quantity": 1, "unit_price": 20}],
        "payment_method": "Efectivo",
    })
    assert invoice.status_code == 200

    start, end = "2026-01-01", "2026-12-31"
    for path in ("journal.pdf", "journal.xlsx", "invoices.pdf", "invoices.xlsx"):
        response = client.get(f"{API}/reports/{path}", params={"start": start, "end": end})
        assert response.status_code == 200
        assert len(response.content) > 100


def test_patient_and_public_route_not_found_cases(client):
    assert client.get(f"{API}/patients/98765").status_code == 404
    assert client.get(f"{API}/pacientes/0000000000/citas").status_code == 404



def test_clinical_history_and_document_pdfs(client, db_session):
    from app.models import (
        Prescription, PrescriptionItem, MedicalOrder, MedicalCertificate,
    )

    patient = add_patient(db_session)
    doctor = add_doctor(db_session)
    appointment = _create_appointment(db_session, patient, doctor, status="Atendida")
    consultation = Consultation(
        appointment_id=appointment.id, motive="Control preventivo",
        diagnosis_cie10="Z00.0", treatment_plan="Seguimiento anual", status="Cerrada",
    )
    db_session.add(consultation)
    db_session.flush()

    prescription = Prescription(consultation_id=consultation.id)
    db_session.add(prescription)
    db_session.flush()
    db_session.add(PrescriptionItem(
        prescription_id=prescription.id, medicine="Paracetamol", dose="500 mg",
        route="Oral", frequency="Cada 8 horas", duration="3 días",
        instructions="Después de alimentos",
    ))
    order = MedicalOrder(
        consultation_id=consultation.id, exam_type="Laboratorio",
        clinical_indication="Control general", priority="Normal",
    )
    certificate = MedicalCertificate(
        consultation_id=consultation.id, patient_id=patient.id, doctor_id=doctor.id,
        certificate_type="Salud", issue_date=date(2026, 12, 28),
        diagnosis="Control preventivo", doctor_signature="Dr. Luis Mora",
        year=2026, sequence_number=1,
    )
    db_session.add_all([order, certificate])
    db_session.commit()
    db_session.refresh(prescription)
    db_session.refresh(order)
    db_session.refresh(certificate)

    history = client.get(f"{API}/reports/patients/{patient.id}/history.pdf")
    assert history.status_code == 200
    assert history.headers["content-type"] == "application/pdf"
    assert history.content.startswith(b"%PDF")

    prescription_pdf = client.get(f"{API}/reports/consultations/prescriptions/{prescription.id}.pdf")
    assert prescription_pdf.status_code == 200
    assert prescription_pdf.content.startswith(b"%PDF")

    order_pdf = client.get(f"{API}/reports/consultations/orders/{order.id}.pdf")
    assert order_pdf.status_code == 200
    assert order_pdf.content.startswith(b"%PDF")

    certificate_pdf = client.get(f"{API}/reports/certificates/{certificate.id}.pdf", params={"copy": "true"})
    assert certificate_pdf.status_code == 200
    assert certificate_pdf.content.startswith(b"%PDF")

    assert client.get(f"{API}/reports/patients/99999/history.pdf").status_code == 404
    assert client.get(f"{API}/reports/consultations/prescriptions/99999.pdf").status_code == 404
    assert client.get(f"{API}/reports/consultations/orders/99999.pdf").status_code == 404
    assert client.get(f"{API}/reports/certificates/99999.pdf").status_code == 404
