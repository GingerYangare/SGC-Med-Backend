from datetime import date, time
from pydantic import BaseModel, ConfigDict, Field, EmailStr, field_validator
from typing import Literal


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    username: str
    password: str


class UserCreate(BaseModel):
    identification: str
    names: str
    email: EmailStr
    username: str
    password: str = Field(min_length=10)
    role: Literal["Administrador", "Médico", "Recepción", "Contador"]


class UserOut(ORMModel):
    id: int
    identification: str
    names: str
    email: str
    username: str
    role: str
    active: bool


class PatientCreate(BaseModel):
    identification_type: Literal["CEDULA", "PASAPORTE"] = "CEDULA"
    identification: str
    last_names: str
    first_names: str
    birth_date: date
    sex: str | None = None
    phone: str
    email: EmailStr | None = None
    address: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    consent: bool = False


class PatientUpdate(BaseModel):
    last_names: str | None = None
    first_names: str | None = None
    birth_date: date | None = None
    sex: str | None = None
    phone: str | None = None
    email: EmailStr | None = None
    address: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None


class PatientOut(ORMModel):
    id: int
    identification_type: str
    identification: str
    last_names: str
    first_names: str
    birth_date: date
    phone: str
    email: str | None
    consent_at: object | None


class ThirdPartyCreate(BaseModel):
    identification: str
    legal_name: str
    email: EmailStr | None = None
    address: str | None = None
    phone: str | None = None
    patient_ids: list[int] = []


class DoctorCreate(BaseModel):
    identification: str
    last_names: str
    first_names: str
    professional_registration: str
    phone: str
    email: EmailStr
    specialties: list[str] = []


class ScheduleCreate(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start_time: time
    end_time: time
    interval_minutes: int = Field(gt=0, le=240)


class ExceptionCreate(BaseModel):
    exception_date: date
    reason: str
    blocks_day: bool = True
    start_time: time | None = None
    end_time: time | None = None


class AppointmentCreate(BaseModel):
    patient_id: int
    doctor_id: int
    appointment_date: date
    start_time: time
    end_time: time
    motive: str = Field(min_length=3, max_length=250)


class AppointmentChange(BaseModel):
    reason: str = Field(min_length=3, max_length=250)
    appointment_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None


class ConsultationCreate(BaseModel):
    appointment_id: int
    motive: str
    history: str | None = None
    blood_pressure: str | None = None
    heart_rate: int | None = None
    temperature: float | None = None
    weight: float | None = None
    height: float | None = None
    physical_exam: str | None = None
    diagnosis_cie10: str
    treatment_plan: str


class AddendumCreate(BaseModel):
    content: str = Field(min_length=3)


class PrescriptionItemIn(BaseModel):
    medicine: str
    dose: str
    route: str
    frequency: str
    duration: str
    instructions: str | None = None


class PrescriptionCreate(BaseModel):
    consultation_id: int
    items: list[PrescriptionItemIn] = Field(min_length=1)


class MedicalOrderCreate(BaseModel):
    consultation_id: int
    exam_type: Literal["Laboratorio", "Imagen", "Otra"]
    clinical_indication: str
    priority: Literal["Normal", "Urgente"] = "Normal"


class CertificateCreate(BaseModel):
    consultation_id: int
    certificate_type: Literal["Salud", "Asistencia", "Reposo"]
    issue_date: date
    diagnosis: str | None = None
    rest_days: int | None = Field(default=None, ge=1)
    observations: str | None = None
    doctor_signature: str


class AccountCreate(BaseModel):
    code: str
    name: str
    account_type: Literal["Activo", "Pasivo", "Patrimonio", "Ingreso", "Gasto"]
    nature: Literal["Deudora", "Acreedora"]
    level: int = Field(ge=1, le=5)
    parent_id: int | None = None


class ParameterIn(BaseModel):
    key: str
    value: str


class InvoiceItemIn(BaseModel):
    description: str
    quantity: float = Field(gt=0)
    unit_price: float = Field(ge=0)


class InvoiceCreate(BaseModel):
    patient_id: int
    third_party_id: int | None = None
    establishment: str = "001"
    emission_point: str = "001"
    items: list[InvoiceItemIn] = Field(min_length=1)
    payment_method: Literal["Efectivo", "Transferencia", "Tarjeta"]


class ExpenseCreate(BaseModel):
    concept: str
    amount: float = Field(gt=0)
    payment_method: Literal["Efectivo", "Transferencia", "Tarjeta"]
    beneficiary: str
    expense_account_id: int


class CancelInvoiceIn(BaseModel):
    reason: str = Field(min_length=3)

