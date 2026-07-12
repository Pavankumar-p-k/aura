"""
Pre-build data audit for Exam Intelligence.
Verifies we have enough data before building prediction layers.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))

from sqlalchemy import text
from database import SessionLocal
from models import Concept, MasteryRecord, ResourceChunk, Resource, LearningEvent, ConfusionPattern, MemoryInsight

db = SessionLocal()

print("=" * 60)
print("EXAM INTELLIGENCE — DATA AUDIT")
print("=" * 60)

# Counts
checks = {
    "concepts": db.query(Concept).count(),
    "concept_dependencies": db.execute(text("SELECT COUNT(*) FROM concept_dependencies")).scalar() or 0,
    "mastery_records": db.query(MasteryRecord).count(),
    "learning_events": db.query(LearningEvent).count(),
    "resources": db.query(Resource).count(),
    "resource_chunks": db.query(ResourceChunk).count(),
    "confusion_patterns": db.query(ConfusionPattern).count(),
    "memory_insights": db.query(MemoryInsight).count(),
    "distinct_students": db.query(MasteryRecord.student_id).distinct().count(),
    "distinct_concepts_with_mastery": db.query(MasteryRecord.concept_id).distinct().count(),
}

print(f"\n{'Metric':<40} {'Count':>8} {'Status':>10}")
print("-" * 60)
for key, val in checks.items():
    if key == "concepts":
        status = "OK" if val >= 50 else "LOW"
    elif key == "resource_chunks":
        status = "OK" if val >= 500 else "LOW"
    elif key == "learning_events":
        status = "OK" if val >= 100 else "LOW"
    else:
        status = "OK" if val > 0 else "EMPTY"
    print(f"{key:<40} {val:>8} {status:>10}")

# Mastery distribution
print(f"\n--- Mastery Records per Concept ---")
rows = db.execute(text("""
    SELECT c.name, COUNT(mr.id), ROUND(AVG(mr.score)::numeric, 2), ROUND(AVG(mr.total_review_count)::numeric, 1)
    FROM mastery_records mr
    JOIN concepts c ON c.id = mr.concept_id
    GROUP BY mr.concept_id, c.name
    ORDER BY COUNT(mr.id) DESC
    LIMIT 20
""")).fetchall()
print(f"{'Concept':<35} {'Records':>8} {'Avg Score':>10} {'Avg Reviews':>12}")
print("-" * 65)
for r in rows:
    print(f"{r[0][:34]:<35} {r[1]:>8} {str(r[2] or 0):>10} {str(r[3] or 0):>12}")

# Subject breakdown
print(f"\n--- Concepts per Subject ---")
rows = db.execute(text("""
    SELECT c.subject_id, COUNT(c.id), STRING_AGG(c.name, ', ' ORDER BY c.name)
    FROM concepts c
    GROUP BY c.subject_id
    ORDER BY COUNT(c.id) DESC
""")).fetchall()
for r in rows:
    sid = str(r[0])[:20]
    names = r[2] if r[2] else ""
    print(f"  Subject {sid:<20} : {r[1]:>4} concepts  [{names[:60]}...]")

# Chunks per resource
print(f"\n--- Chunks per Resource ---")
rows = db.execute(text("""
    SELECT r.file_name, COUNT(rc.id), r.subject_id
    FROM resources r
    LEFT JOIN resource_chunks rc ON rc.resource_id = r.id
    GROUP BY r.id, r.file_name, r.subject_id
    ORDER BY COUNT(rc.id) DESC
""")).fetchall()
for r in rows:
    print(f"  {str(r[0])[:30]:<30} : {r[1]:>5} chunks  (subject={str(r[2])[:16]}...)")

# Concept tag coverage in Qdrant
print(f"\n--- Qdrant Concept Tag Coverage ---")
from qdrant_client import QdrantClient
from config import settings
qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=100, with_payload=True, with_vectors=False)
total = len(pts)
tagged = sum(1 for p in pts if p.payload and p.payload.get('concept_id', ''))
print(f"  Total Qdrant points: {total}")
print(f"  With concept_id:     {tagged} ({tagged/total*100:.0f}%)" if total else "  0 points")
if tagged:
    concept_ids_in_qdrant = set()
    for p in pts:
        cid = p.payload.get('concept_id', '') if p.payload else ''
        if cid:
            concept_ids_in_qdrant.add(cid)
    print(f"  Unique concept IDs:  {len(concept_ids_in_qdrant)}")
    # Check if these concept IDs exist in DB
    valid = 0
    for cid in concept_ids_in_qdrant:
        import uuid
        try:
            if db.query(Concept).filter(Concept.id == uuid.UUID(cid)).first():
                valid += 1
        except:
            pass
    print(f"  Valid (exist in DB): {valid}/{len(concept_ids_in_qdrant)}")

# Student risk assessment readiness
print(f"\n--- Student Risk Assessment Readiness ---")
student_count = db.execute(text("SELECT COUNT(DISTINCT student_id) FROM students")).scalar() or 0
print(f"  Students with profiles: {student_count}")
print(f"  Students with mastery:  {checks['distinct_students']}")
print(f"  Concepts with mastery:  {checks['distinct_concepts_with_mastery']}")

# Threshold checks
print(f"\n{'='*60}")
print("THRESHOLD VERDICT")
print(f"{'='*60}")
all_ok = True
for key, val in checks.items():
    if key == "concepts" and val < 50:
        print(f"  FAIL: Only {val} concepts (need >= 50)")
        all_ok = False
    elif key == "resource_chunks" and val < 500:
        print(f"  FAIL: Only {val} chunks (need >= 500)")
        all_ok = False
    elif key == "learning_events" and val < 100:
        print(f"  FAIL: Only {val} learning events (need >= 100)")
        all_ok = False
if all_ok:
    print(f"  PASS: All thresholds met. Exam Intelligence data foundation is viable.")
else:
    print(f"  WARNING: Some thresholds not met. Predictions will be noisy.")

db.close()
