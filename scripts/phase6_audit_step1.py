"""
STEP 1: Data Volume Audit
Measures everything from live DB + Qdrant. No assumptions.
"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))

from sqlalchemy import text
from database import SessionLocal
from models import Concept, MasteryRecord, ResourceChunk, Resource, LearningEvent, ConfusionPattern, MemoryInsight, ConceptDependency
from config import settings
from qdrant_client import QdrantClient
import uuid

db = SessionLocal()
qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

print("=" * 70)
print("STEP 1: DATA VOLUME AUDIT")
print("=" * 70)

# Collection info
col = qdrant.get_collection("aura_resources")
qdrant_points = col.points_count
indexed = col.indexed_vectors_count

print(f"\n{'Metric':<40} {'Count':>12}")
print("-" * 55)
rows = [
    ("Students (distinct)", db.execute(text("SELECT COUNT(DISTINCT id) FROM students")).scalar()),
    ("Subjects (distinct)", db.execute(text("SELECT COUNT(DISTINCT subject_id) FROM concepts")).scalar()),
    ("Resources", db.query(Resource).count()),
    ("Resource Chunks (DB)", db.query(ResourceChunk).count()),
    ("Qdrant Points", qdrant_points),
    ("Qdrant Indexed Vectors", indexed),
    ("Concepts (total)", db.query(Concept).count()),
    ("Concept Dependencies", db.query(ConceptDependency).count()),
    ("Learning Events", db.query(LearningEvent).count()),
    ("Mastery Records", db.query(MasteryRecord).count()),
    ("Confusion Patterns", db.query(ConfusionPattern).count()),
    ("Memory Insights", db.query(MemoryInsight).count()),
    ("Students with Mastery", db.execute(text("SELECT COUNT(DISTINCT student_id) FROM mastery_records")).scalar()),
    ("Concepts with Mastery Records", db.execute(text("SELECT COUNT(DISTINCT concept_id) FROM mastery_records")).scalar()),
    ("Chunks with concept_id (Qdrant)", 0),  # computed below
]
# Chunks with concept_id
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=100, with_payload=True, with_vectors=False)
tagged = sum(1 for p in pts if p.payload and p.payload.get('concept_id', ''))
rows[-1] = ("Chunks with concept_id (Qdrant)", tagged)

for name, val in rows:
    if isinstance(val, int):
        status = "OK" if val > 0 else "EMPTY"
    else:
        status = "OK"
    print(f"  {name:<38} {val:>12}  [{status}]")

# Qdrant payload schema
print(f"\n--- Qdrant Payload Fields (from first 3 points) ---")
for p in pts[:3]:
    pl = p.payload or {}
    print(f"  point {str(p.id)[:12]}: {json.dumps({k: str(v)[:40] for k, v in pl.items()})}")

# DB table row counts
print(f"\n--- Table Row Counts ---")
tables = ['students', 'resources', 'resource_chunks', 'concepts', 'concept_dependencies',
          'mastery_records', 'confusion_patterns', 'memory_insights', 'learning_events',
          'exam_topic_stats', 'past_exam_questions', 'exam_predictions',
          'revision_plans', 'revision_tasks']
for t in tables:
    try:
        cnt = db.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
        print(f"  {t:<30} {cnt:>8}")
    except Exception as e:
        print(f"  {t:<30} {'NO TABLE':>8}")

db.close()
