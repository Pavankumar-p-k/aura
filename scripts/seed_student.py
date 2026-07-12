"""
Seed default student record if one doesn't exist.
Run on every backend startup.
"""
import sys, os, uuid
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from config import settings

DEFAULT_STUDENT_ID = "00000000-0000-0000-0000-000000000000"

def ensure_default_student():
    engine = create_engine(settings.DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    try:
        existing = db.execute(
            text("SELECT id FROM students WHERE id = :sid"),
            {"sid": DEFAULT_STUDENT_ID}
        ).fetchone()
        if existing:
            print(f"Default student already exists: {DEFAULT_STUDENT_ID}")
            return
        db.execute(
            text("""
                INSERT INTO students (id, name, email, degree, semester, created_at)
                VALUES (:id, :name, :email, :degree, :semester, NOW())
            """),
            {
                "id": DEFAULT_STUDENT_ID,
                "name": "Default Student",
                "email": "default@aura.local",
                "degree": "Engineering",
                "semester": 1
            }
        )
        db.commit()
        print(f"Created default student: {DEFAULT_STUDENT_ID}")
    except Exception as e:
        print(f"Error seeding student: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    ensure_default_student()
