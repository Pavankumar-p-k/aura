from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
import sys; sys.path.insert(0, "apps/backend")
from config import settings

engine = create_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)
db = SessionLocal()
sid = "00000000-0000-0000-0000-000000000000"

print("=== LEARNING EVENTS ===")
rows = db.execute(text("SELECT event_type, score, duration_seconds, concept_id::text FROM learning_events WHERE student_id = :sid ORDER BY occurred_at"), {"sid": sid}).fetchall()
for r in rows:
    print(f"  {r.event_type:25s} score={str(r.score):5s} dur={str(r.duration_seconds):5s} concept={str(r.concept_id)[:12] if r.concept_id else 'None'}")

print("\n=== MASTERY RECORDS ===")
rows = db.execute(text("SELECT score, interval_days, easiness_factor, total_review_count, forgetting_risk FROM mastery_records WHERE student_id = :sid"), {"sid": sid}).fetchall()
for r in rows:
    print(f"  score={r.score:.2f} interval={r.interval_days}d ef={r.easiness_factor:.2f} reviews={r.total_review_count} risk={r.forgetting_risk:.2f}")

print("\n=== CONFUSION PATTERNS ===")
rows = db.execute(text("SELECT consecutive_failures, detected_reason FROM confusion_patterns WHERE student_id = :sid"), {"sid": sid}).fetchall()
for r in rows:
    print(f"  failures={r.consecutive_failures} reason='{r.detected_reason}'")

print("\n=== MEMORY INSIGHTS ===")
rows = db.execute(text("SELECT insight_type, surface_text FROM memory_insights WHERE student_id = :sid"), {"sid": sid}).fetchall()
for r in rows:
    print(f"  {r.insight_type:25s} text='{(r.surface_text or '')[:100]}'")

db.close()
