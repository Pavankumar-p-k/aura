"""Check memory data in database"""
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import sys, os, uuid
sys.path.insert(0, 'apps/backend')
from config import settings

engine = create_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)
db = SessionLocal()

print('=== STUDENTS ===')
rows = db.execute(text('SELECT id, name, email FROM students')).fetchall()
for r in rows:
    print(f'  id={r[0]} name={r[1]} subject={r[2]}')

print()
print('=== MASTERY RECORDS ===')
rows = db.execute(text('SELECT student_id, concept_id, score, interval_days, total_review_count, forgetting_risk FROM mastery_records')).fetchall()
for r in rows:
    print(f'  student={str(r[0])[:12]} concept={str(r[1])[:12]} score={r[2]:.2f if r[2] else 0} interval={r[3] or 0}d reviews={r[4] or 0} risk={r[5]:.2f if r[5] else 0}')
cnt = db.execute(text('SELECT COUNT(*) FROM mastery_records')).scalar()
print(f'  Total: {cnt}')

print()
print('=== CONFUSION PATTERNS ===')
rows = db.execute(text('SELECT student_id, concept_id, detected_reason, flagged_for_review FROM confusion_patterns')).fetchall()
for r in rows:
    print(f'  student={str(r[0])[:12]} concept={str(r[1])[:12]} reason={r[2][:50]} flagged={r[3]}')

print()
print('=== MEMORY INSIGHTS ===')
rows = db.execute(text('SELECT student_id, concept_id, surface_text, shown_to_student FROM memory_insights')).fetchall()
for r in rows:
    print(f'  student={str(r[0])[:12]} concept={str(r[1])[:12]} shown={r[3]} text={str(r[2])[:80]}')
cnt = db.execute(text('SELECT COUNT(*) FROM memory_insights')).scalar()
print(f'  Total: {cnt}')

print()
print('=== CONCEPTS ===')
rows = db.execute(text('SELECT id, name, subject_id FROM concepts')).fetchall()
for r in rows:
    print(f'  id={str(r[0])[:12]} name={r[1]} subject={str(r[2])[:12]}')

db.close()
