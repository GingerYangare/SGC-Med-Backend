from app.database import SessionLocal
from app.services.notifications import send_due_reminders

if __name__ == "__main__":
    db = SessionLocal()
    try:
        print(send_due_reminders(db))
    finally:
        db.close()
