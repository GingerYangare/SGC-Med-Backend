from datetime import datetime, timedelta
import smtplib
from email.message import EmailMessage
from sqlalchemy.orm import Session
from app.config import settings
from app.models import Appointment, Patient, GeneralParameter


def send_due_reminders(db: Session) -> dict:
    """Envía recordatorios pendientes; puede ejecutarse periódicamente como tarea programada."""
    now = datetime.now()
    param = db.query(GeneralParameter).filter_by(key="reminder_hours").first()
    reminder_hours = int(param.value) if param else 24
    horizon = now + timedelta(hours=reminder_hours)
    candidates = db.query(Appointment).filter(
        Appointment.status == "Pendiente", Appointment.reminder_status == "Pendiente",
        Appointment.appointment_date >= now.date(),
    ).all()
    sent = 0
    not_sent = 0
    for appointment in candidates:
        appointment_dt = datetime.combine(appointment.appointment_date, appointment.start_time)
        if not (now <= appointment_dt <= horizon):
            continue
        patient = db.get(Patient, appointment.patient_id)
        if not patient or not patient.email:
            appointment.reminder_status = "No enviado"
            not_sent += 1
            continue
        if not all([settings.smtp_host, settings.smtp_from]):
            appointment.reminder_status = "No enviado"
            not_sent += 1
            continue
        message = EmailMessage()
        message["Subject"] = "Recordatorio de cita médica"
        message["From"] = settings.smtp_from
        message["To"] = patient.email
        message.set_content(
            f"Estimado/a {patient.first_names} {patient.last_names}: tiene una cita el "
            f"{appointment.appointment_date} a las {appointment.start_time.strftime('%H:%M')}."
        )
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if settings.smtp_user:
                    smtp.login(settings.smtp_user, settings.smtp_password or "")
                smtp.send_message(message)
            appointment.reminder_status = "Enviado"
            sent += 1
        except Exception:
            appointment.reminder_status = "No enviado"
            not_sent += 1
    db.commit()
    return {"sent": sent, "not_sent": not_sent}
