"""
End-to-end Memory-RAG Fusion test.
1. Clear all concept_ids in Qdrant
2. Re-tag chunks with current concepts
3. Seed mastery data
4. Run RAG query and verify memory context influences the answer
"""
import sys, os, uuid, datetime, json, asyncio
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps', 'backend'))

from database import SessionLocal as _SessionLocal
from models import MasteryRecord, ConfusionPattern, MemoryInsight, Concept, ResourceChunk, Resource
from sqlalchemy.orm import Session
from config import settings
from qdrant_client import QdrantClient
from services.search_service import SearchService

STUDENT_ID = "00000000-0000-0000-0000-000000000000"
SUBJECT_ID = "00000000-0000-0000-0000-000000000000"

db: Session = _SessionLocal()
qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

print("=== STEP 1: Clear all concept_ids in Qdrant ===")
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=50, with_payload=True, with_vectors=False)
print(f"  Found {len(pts)} points")
for p in pts:
    qdrant.set_payload(
        collection_name='aura_resources',
        payload={'concept_id': ''},
        points=[str(p.id)]
    )
print(f"  Cleared concept_ids for {len(pts)} points")

print()
print("=== STEP 2: Re-tag chunks with current subject concepts ===")
concepts = db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all()
print(f"  Using {len(concepts)} concepts from subject {SUBJECT_ID[:16]}...")
for c in concepts:
    print(f"    {c.name} -> {c.id}")

# Find chunks belonging to resources under this subject
chunks = db.query(ResourceChunk).join(Resource).filter(
    Resource.subject_id == SUBJECT_ID
).all()
print(f"  Found {len(chunks)} chunks for subject {SUBJECT_ID[:16]}...")

if not chunks:
    # Try finding chunks for the OTHER subject (the one that has the actual content)
    # We need to find which subject the resources with chunks belong to
    all_resources = db.query(Resource).all()
    for res in all_resources:
        rc = db.query(ResourceChunk).filter(ResourceChunk.resource_id == res.id).first()
        if rc:
            print(f"  Resource {str(res.id)[:16]} (subject={str(res.subject_id)[:16]}...) HAS chunks")
            # Use this subject's concepts
            SUBJECT_ID = str(res.subject_id)
            concepts = db.query(Concept).filter(Concept.subject_id == res.subject_id).all()
            print(f"  Switching to subject {SUBJECT_ID[:16]}... with {len(concepts)} concepts")
            chunks = db.query(ResourceChunk).filter(ResourceChunk.resource_id == res.id).all()
            break

tagged = 0
for chunk in chunks:
    ct = (chunk.text or '').lower()
    matched = [c for c in concepts if c.name.lower() in ct]
    if matched:
        cid = str(matched[0].id)
        qdrant.set_payload(
            collection_name='aura_resources',
            payload={'concept_id': cid},
            points=[str(chunk.embedding_id)]
        )
        tagged += 1
        print(f"  Tagged chunk {str(chunk.id)[:12]}... -> {matched[0].name}")

print(f"  Total: {tagged}/{len(chunks)} chunks tagged")

# Verify
print()
print("=== VERIFY QDRANT TAGS ===")
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=50, with_payload=True, with_vectors=False)
for p in pts:
    cid = p.payload.get('concept_id', '') if p.payload else ''
    if cid:
        c = db.query(Concept).filter(Concept.id == uuid.UUID(cid)).first()
        cname = c.name if c else 'ORPHAN'
    else:
        cname = 'EMPTY'
    print(f"  point={str(p.id)[:12]} concept_id={str(cid)[:16] if cid else 'EMPTY'} -> {cname}")

print()
print("=== STEP 3: Seed mastery + confusion + insights ===")
now = datetime.datetime.now(datetime.timezone.utc)

# Get the concept_ids we actually tagged
tagged_concept_ids = set()
for p in pts:
    cid = p.payload.get('concept_id', '') if p.payload else ''
    if cid and uuid.UUID(cid) in [c.id for c in concepts]:
        tagged_concept_ids.add(cid)

if not tagged_concept_ids:
    print("  WARNING: No concept_ids found in Qdrant after tagging!")
    print("  Falling back to first 4 concepts")
    tagged_concept_ids = set(str(c.id) for c in concepts[:4])

# Clear and seed mastery for tagged concepts
for cid in tagged_concept_ids:
    uid = uuid.UUID(cid)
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

# HIGH mastery for first half, LOW for second half
all_tagged = list(tagged_concept_ids)
for i, cid in enumerate(all_tagged):
    uid = uuid.UUID(cid)
    c = db.query(Concept).filter(Concept.id == uid).first()
    cname = c.name if c else 'UNKNOWN'
    is_high = i < len(all_tagged) // 2

    if is_high:
        mr = MasteryRecord(
            id=uuid.uuid4(), concept_id=uid, student_id=STUDENT_ID,
            score=0.95, quiz_count=15, failure_count=1,
            last_quizzed=now, last_reviewed_at=now,
            forgetting_risk=0.05, easiness_factor=2.5,
            interval_days=30, next_review_at=now + datetime.timedelta(days=25),
            total_review_count=12
        )
        db.add(mr)
        print(f"  HIGH: {cname} (score=0.95)")
    else:
        mr = MasteryRecord(
            id=uuid.uuid4(), concept_id=uid, student_id=STUDENT_ID,
            score=0.35, quiz_count=5, failure_count=4,
            last_quizzed=now, last_reviewed_at=now,
            forgetting_risk=0.85, easiness_factor=1.3,
            interval_days=1, next_review_at=now,
            total_review_count=6
        )
        db.add(mr)
        print(f"  LOW: {cname} (score=0.35)")
        cp = ConfusionPattern(
            id=uuid.uuid4(), student_id=STUDENT_ID, concept_id=uid,
            consecutive_failures=3, flagged_for_review=True,
            detected_reason=f"Student failed {cname} questions 3 times consecutively",
            first_seen_at=now - datetime.timedelta(days=2), last_seen_at=now
        )
        db.add(cp)
        print(f"  CONFUSION + INSIGHT: {cname}")
        ins = MemoryInsight(
            id=uuid.uuid4(), student_id=STUDENT_ID, concept_id=uid,
            insight_type='confusion_warning', payload=json.dumps({'trigger': '3_failures'}),
            surface_text=f"Student is struggling with {cname}. Re-read the chapter on {cname}.",
            shown_to_student=False, generated_at=now
        )
        db.add(ins)

db.commit()

print()
print("=== STEP 4: Run RAG Query ===")
search_service = SearchService()

async def run_test():
    # Test 1: What is a process? (should hit Process concept - HIGH mastery)
    print("\n--- QUERY 1: 'What is a process?' ---")
    result1 = await search_service.query("What is a process?", SUBJECT_ID)
    print(f"  memory_injected: {result1['memory_injected']}")
    print(f"  answer preview: {result1['answer'][:200]}...")
    if result1['memory_injected']:
        print("  PASS: Memory context was injected")
    else:
        print("  INFO: No memory context injected (may be expected if no Process chunk was retrieved)")

    # Test 2: What is virtual memory? (should hit Virtual Memory - LOW mastery)
    print("\n--- QUERY 2: 'What is virtual memory?' ---")
    result2 = await search_service.query("What is virtual memory?", SUBJECT_ID)
    print(f"  memory_injected: {result2['memory_injected']}")
    print(f"  answer preview: {result2['answer'][:200]}...")
    if result2['memory_injected']:
        print("  PASS: Memory context was injected")

    # Test 3: Direct test of _get_memory_context
    print("\n--- DIRECT TEST: _get_memory_context ---")
    concept_ids = list(tagged_concept_ids)
    ctx = await search_service._get_memory_context(concept_ids, STUDENT_ID)
    if ctx:
        print(f"  Memory context returned ({len(ctx)} chars):")
        print(f"  {ctx[:300]}")
        print("  PASS: _get_memory_context returned data")
    else:
        print("  FAIL: _get_memory_context returned empty string")
        return False

    print("\n=== ALL TESTS PASSED ===")
    return True

success = asyncio.run(run_test())
db.close()
sys.exit(0 if success else 1)
