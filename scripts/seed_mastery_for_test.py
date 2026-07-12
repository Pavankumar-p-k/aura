"""
Seed mastery data for the default student to demonstrate Memory-RAG effect.
Creates HIGH mastery for some concepts, LOW mastery + confusion for others.
"""
import sys, os, uuid, datetime, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps', 'backend'))

from sqlalchemy.orm import Session
from database import SessionLocal as _SessionLocal
from models import MasteryRecord, ConfusionPattern, MemoryInsight, Concept

STUDENT_ID = "00000000-0000-0000-0000-000000000000"
SUBJECT_ID = "00000000-0000-0000-0000-000000000000"

db: Session = _SessionLocal()

print(f"Seeding mastery for student {STUDENT_ID}...")

# Qdrant concept_ids found in chunks, with their actual names
concept_seeds = [
    # (concept_id, name, is_high_mastery)
    ("58fa517d-9580-41c2-8bcf-b248d2b24a52", "File Systems", True),
    ("daf22ca3-d08b-46c7-8de1-bbaabf0de1aa", "Process (daf)", True),
    ("11b8643c-ab3f-42ab-8a81-0ff5e30fbb7f", "Process (11b)", True),
    ("6ccd06ae-d6a3-49f0-bece-fdbb2b2f3ac2", "Operating Systems", True),
    ("53d5c52e-8810-41c1-a654-467692b37014", "Data Structures", False),
    ("91569b58-3851-49a9-aa42-1a0a78e7a46d", "Algorithms", False),
]

now = datetime.datetime.now(datetime.timezone.utc)

for cid_str, cname, is_high in concept_seeds:
    uid = uuid.UUID(cid_str)

    # Verify concept exists
    concept = db.query(Concept).filter(Concept.id == uid).first()
    if not concept:
        print(f"  WARNING: {cname} ({cid_str[:16]}) not found in concepts table!")
        continue

    # Clear existing
    db.query(MasteryRecord).filter(
        MasteryRecord.student_id == STUDENT_ID,
        MasteryRecord.concept_id == uid
    ).delete()
    db.query(ConfusionPattern).filter(
        ConfusionPattern.student_id == STUDENT_ID,
        ConfusionPattern.concept_id == uid
    ).delete()
    db.query(MemoryInsight).filter(
        MemoryInsight.student_id == STUDENT_ID,
        MemoryInsight.concept_id == uid
    ).delete()

    if is_high:
        mr = MasteryRecord(
            id=uuid.uuid4(),
            concept_id=uid,
            student_id=STUDENT_ID,
            score=0.95, quiz_count=15, failure_count=1,
            last_quizzed=now, last_reviewed_at=now,
            forgetting_risk=0.05, easiness_factor=2.5,
            interval_days=30, next_review_at=now + datetime.timedelta(days=25),
            total_review_count=12
        )
        db.add(mr)
        print(f"  HIGH: {cname} (score=0.95, interval=30d, reviews=12)")
    else:
        mr = MasteryRecord(
            id=uuid.uuid4(),
            concept_id=uid,
            student_id=STUDENT_ID,
            score=0.35, quiz_count=5, failure_count=4,
            last_quizzed=now, last_reviewed_at=now,
            forgetting_risk=0.85, easiness_factor=1.3,
            interval_days=1, next_review_at=now,
            total_review_count=6
        )
        db.add(mr)
        print(f"  LOW: {cname} (score=0.35, interval=1d, reviews=6)")

        cp = ConfusionPattern(
            id=uuid.uuid4(), student_id=STUDENT_ID, concept_id=uid,
            consecutive_failures=3, flagged_for_review=True,
            detected_reason=f"Student failed {cname} questions 3 times consecutively",
            first_seen_at=now - datetime.timedelta(days=2), last_seen_at=now
        )
        db.add(cp)
        print(f"  CONFUSION: {cname}")

        ins = MemoryInsight(
            id=uuid.uuid4(), student_id=STUDENT_ID, concept_id=uid,
            insight_type="confusion_warning",
            payload=json.dumps({"trigger": "3_failures"}),
            surface_text=f"Student is struggling with {cname}. Consider re-reading the chapter and doing practice exercises.",
            shown_to_student=False, generated_at=now
        )
        db.add(ins)
        print(f"  INSIGHT: {cname} (unshown)")

db.commit()

print("\n=== VERIFICATION ===")
records = db.query(MasteryRecord).filter(
    MasteryRecord.student_id == STUDENT_ID
).order_by(MasteryRecord.score.desc()).all()
for r in records:
    c = db.query(Concept).filter(Concept.id == r.concept_id).first()
    cname = c.name if c else "UNKNOWN"
    print(f"  {cname}: score={r.score:.2f} interval={r.interval_days}d reviews={r.total_review_count} risk={r.forgetting_risk:.2f}")

confuse = db.query(ConfusionPattern).filter(
    ConfusionPattern.student_id == STUDENT_ID,
    ConfusionPattern.flagged_for_review == True
).all()
for cp in confuse:
    c = db.query(Concept).filter(Concept.id == cp.concept_id).first()
    cname = c.name if c else "UNKNOWN"
    print(f"  CONFUSION: {cname} - {cp.detected_reason}")

insights = db.query(MemoryInsight).filter(
    MemoryInsight.student_id == STUDENT_ID,
    MemoryInsight.shown_to_student == False
).all()
for ins in insights:
    c = db.query(Concept).filter(Concept.id == ins.concept_id).first()
    cname = c.name if c else "UNKNOWN"
    print(f"  INSIGHT: {cname} - {ins.surface_text[:60]}...")

db.close()
print("\nDone! Default student now has differentiated mastery data.")
