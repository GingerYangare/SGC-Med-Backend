from datetime import datetime, timedelta

from app.config import settings
from app.models import Appointment, GeneralParameter
from app.services.notifications import send_due_reminders
from tests.conftest import add_patient, add_doctor


class FakeSMTP:
    sent_messages = []

    def __init__(self, host, port, timeout=15):
        self.host = host
        self.port = port
        self.timeout = timeout

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def starttls(self):
        return None

    def login(self, user, password):
        return None

    def send_message(self, message):
        self.sent_messages.append(message)


def test_send_due_reminder_uses_smtp_and_updates_status(db_session, monkeypatch):
    from app.services import notifications
    FakeSMTP.sent_messages = []
    monkeypatch.setattr(notifications.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "no-reply@sgcmed.test")
    monkeypatch.setattr(settings, "smtp_user", None)
    monkeypatch.setattr(settings, "smtp_password", None)

    patient = add_patient(db_session, email="ana@sgcmed.test")
    doctor = add_doctor(db_session)
    now = datetime.now()
    appointment_date = now.date()
    start = (now + timedelta(hours=1)).time().replace(second=0, microsecond=0)
    from datetime import time
    end_dt = now + timedelta(hours=1, minutes=30)
    appointment = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, appointment_date=appointment_date,
        start_time=time(start.hour, start.minute), end_time=time(end_dt.hour, end_dt.minute),
        motive="Control", status="Pendiente", reminder_status="Pendiente",
    )
    db_session.add(GeneralParameter(key="reminder_hours", value="24"))
    db_session.add(appointment)
    db_session.commit()

    result = send_due_reminders(db_session)
    db_session.refresh(appointment)
    assert result == {"sent": 1, "not_sent": 0}
    assert appointment.reminder_status == "Enviado"
    assert len(FakeSMTP.sent_messages) == 1
    assert FakeSMTP.sent_messages[0]["To"] == "ana@sgcmed.test"


def test_reminder_without_patient_email_is_marked_not_sent(db_session, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
    monkeypatch.setattr(settings, "smtp_from", "no-reply@sgcmed.test")
    patient = add_patient(db_session, identification="1710034066", email=None)
    doctor = add_doctor(db_session)
    now = datetime.now()
    from datetime import time
    start_dt = now + timedelta(hours=1)
    end_dt = start_dt + timedelta(minutes=30)
    appointment = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, appointment_date=now.date(),
        start_time=time(start_dt.hour, start_dt.minute), end_time=time(end_dt.hour, end_dt.minute),
        motive="Control", status="Pendiente", reminder_status="Pendiente",
    )
    db_session.add(appointment)
    db_session.commit()
    result = send_due_reminders(db_session)
    db_session.refresh(appointment)
    assert result == {"sent": 0, "not_sent": 1}
    assert appointment.reminder_status == "No enviado"
