from datetime import datetime, timedelta
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.models import (Appointment, Patient, Doctor, MedicalSchedule, ScheduleException, AppointmentChangeLog)
from app.repositories.core import AppointmentRepository
from app.schemas import AppointmentCreate, AppointmentChange


def _validate_slot(db: Session, doctor_id: int, day, start, end, exclude_id=None):
    doctor = db.get(Doctor, doctor_id)
    if not doctor or not doctor.active:
        raise HTTPException(404, "El médico no existe o está inactivo.")
    if start >= end:
        raise HTTPException(400, "La hora de inicio debe ser anterior a la hora de fin.")
    weekday = day.weekday()
    schedules = db.query(MedicalSchedule).filter_by(doctor_id=doctor_id, weekday=weekday).all()
    if not schedules:
        raise HTTPException(409, "El médico no tiene horario configurado para ese día.")
    matches = [s for s in schedules if s.start_time <= start and s.end_time >= end]
    if not matches:
        raise HTTPException(409, "La franja está fuera del calendario de atención del médico.")
    exception = db.query(ScheduleException).filter_by(doctor_id=doctor_id, exception_date=day).all()
    for item in exception:
        if item.blocks_day and item.start_time is None:
            raise HTTPException(409, f"El calendario está bloqueado: {item.reason}.")
        if item.start_time and item.end_time and item.start_time < end and item.end_time > start:
            raise HTTPException(409, f"La franja coincide con una excepción: {item.reason}.")
    existing = AppointmentRepository(db).overlapping(doctor_id, day, start, end, exclude_id)
    if existing:
        raise HTTPException(409, "El médico ya tiene una cita en ese horario. Seleccione otra franja.")


def create_appointment(db: Session, data: AppointmentCreate, user_id: int) -> Appointment:
    patient = db.get(Patient, data.patient_id)
    if not patient:
        raise HTTPException(404, "Paciente no encontrado.")
    _validate_slot(db, data.doctor_id, data.appointment_date, data.start_time, data.end_time)
    schedule = db.query(MedicalSchedule).filter_by(doctor_id=data.doctor_id, weekday=data.appointment_date.weekday()).first()
    duration = int((datetime.combine(data.appointment_date, data.end_time) - datetime.combine(data.appointment_date, data.start_time)).total_seconds() / 60)
    if schedule and duration != schedule.interval_minutes:
        raise HTTPException(400, f"La duración de la cita debe ser de {schedule.interval_minutes} minutos.")
    item = Appointment(**data.model_dump(), created_by_id=user_id, status="Pendiente")
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def change_appointment(db: Session, item: Appointment, data: AppointmentChange, cancel=False, user_id=None) -> Appointment:
    if item.status != "Pendiente":
        raise HTTPException(409, "Solo se pueden modificar o cancelar citas Pendientes.")
    previous_date, previous_start, previous_end = item.appointment_date, item.start_time, item.end_time
    if cancel:
        item.status = "Cancelada"
        item.change_reason = data.reason
        db.add(AppointmentChangeLog(appointment_id=item.id, previous_date=previous_date,
                                    previous_start=previous_start, previous_end=previous_end,
                                    new_date=None, new_start=None, new_end=None,
                                    reason=data.reason, action="Cancelación", changed_by_id=user_id))
    else:
        new_date = data.appointment_date or item.appointment_date
        new_start = data.start_time or item.start_time
        new_end = data.end_time or item.end_time
        _validate_slot(db, item.doctor_id, new_date, new_start, new_end, item.id)
        schedule = db.query(MedicalSchedule).filter_by(doctor_id=item.doctor_id, weekday=new_date.weekday()).first()
        duration = int((datetime.combine(new_date, new_end) - datetime.combine(new_date, new_start)).total_seconds() / 60)
        if schedule and duration != schedule.interval_minutes:
            raise HTTPException(400, f"La duración de la cita debe ser de {schedule.interval_minutes} minutos.")
        item.appointment_date, item.start_time, item.end_time = new_date, new_start, new_end
        item.change_reason = data.reason
        db.add(AppointmentChangeLog(appointment_id=item.id, previous_date=previous_date,
                                    previous_start=previous_start, previous_end=previous_end,
                                    new_date=new_date, new_start=new_start, new_end=new_end,
                                    reason=data.reason, action="Reprogramación", changed_by_id=user_id))
    db.commit()
    db.refresh(item)
    return item
