from apscheduler.schedulers.blocking import BlockingScheduler
from app.database import SessionLocal
from app.services.notifications import send_due_reminders


def job():
    db = SessionLocal()
    try:
        result = send_due_reminders(db)
        print(f"Recordatorios procesados: {result}")
    finally:
        db.close()


if __name__ == "__main__":
    scheduler = BlockingScheduler(timezone="America/Guayaquil")
    scheduler.add_job(job, "interval", minutes=5, id="sgc_med_reminders", replace_existing=True)
    print("Planificador de recordatorios activo. Intervalo: 5 minutos.")
    scheduler.start()
