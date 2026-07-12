"""
STEP 3: 10-query retrieval benchmark
STEP 4: Memory validation comparison
"""
import sys, os, asyncio, time, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps', 'backend'))
os.environ['OLLAMA_BASE_URL'] = 'http://localhost:11434'

from services.search_service import SearchService
from database import SessionLocal as _SessionLocal
from models import MasteryRecord, ConfusionPattern, MemoryInsight, Concept
from config import settings
from qdrant_client import QdrantClient
import uuid, datetime

search_service = SearchService()
db = _SessionLocal()
qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT, check_compatibility=False)

SUBJECT_ID = "00000000-0000-0000-0000-000000000000"
STUDENT_ID = "00000000-0000-0000-0000-000000000000"

# Ensure mastery exists for concept_ids in Qdrant
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=100, with_payload=True, with_vectors=False)
now = datetime.datetime.now(datetime.timezone.utc)
for p in pts:
    cid = p.payload.get('concept_id', '') if p.payload else ''
    if cid:
        try:
            uid = uuid.UUID(cid)
            existing = db.query(MasteryRecord).filter(
                MasteryRecord.student_id == STUDENT_ID,
                MasteryRecord.concept_id == uid
            ).first()
            if not existing:
                concept = db.query(Concept).filter(Concept.id == uid).first()
                if concept:
                    mr = MasteryRecord(
                        id=uuid.uuid4(), concept_id=uid, student_id=STUDENT_ID,
                        score=0.5, quiz_count=3, failure_count=2,
                        last_quizzed=now, last_reviewed_at=now,
                        forgetting_risk=0.5, easiness_factor=2.0,
                        interval_days=7, next_review_at=now + datetime.timedelta(days=7),
                        total_review_count=3
                    )
                    db.add(mr)
        except:
            pass
db.commit()

questions = [
    "What is a process?",
    "What is virtual memory?",
    "What is paging?",
    "What is a file system?",
    "What is deadlock?",
    "What is context switching?",
    "What is a page fault?",
    "What is the difference between paging and segmentation?",
    "What is a system call?",
    "What is a fork operation?",
]

async def bench():
    results = []
    for i, q in enumerate(questions):
        try:
            t0 = time.time()
            result = await search_service.query(q, SUBJECT_ID)
            elapsed = time.time() - t0

            answer = result.get('answer', '')
            sources = result.get('sources', [])
            memory = result.get('memory_injected', False)
            has_answer = bool(answer.strip())

            status = "OK" if has_answer else "NO_ANS"
            hl_patterns = ["i cannot", "i don't have enough", "i'm sorry", "i am sorry"]
            hallucinated = any(p in answer.lower()[:50] for p in hl_patterns)

            results.append({
                "q": q,
                "status": status,
                "time": round(elapsed, 1),
                "mem": memory,
                "src": len(sources),
                "len": len(answer),
                "hallucinated": hallucinated,
                "preview": answer[:150],
            })
            flag = " [HALLUCINATION?]" if hallucinated else ""
            print(f"  [{i+1}/10] {status} t={elapsed:.1f}s mem={memory} src={len(sources)} len={len(answer)}{flag}")
        except Exception as e:
            print(f"  [{i+1}/10] ERROR: {e}")
            results.append({"q": q, "status": "ERROR", "error": str(e)})

    print(f"\n=== BENCHMARK RESULTS ===")
    ok = sum(1 for r in results if r.get('status') == 'OK')
    ha = sum(1 for r in results if r.get('hallucinated'))
    me = sum(1 for r in results if r.get('mem'))
    src = sum(1 for r in results if r.get('src', 0) > 0)
    avg_time = sum(r.get('time', 0) for r in results if 'time' in r) / max(len([r for r in results if 'time' in r]), 1)
    print(f"  Successful: {ok}/10")
    print(f"  With sources: {src}/10")
    print(f"  Memory injected: {me}/10")
    print(f"  Potential hallucinations: {ha}/10")
    print(f"  Avg time: {avg_time:.1f}s")

    # Print full answers for review
    print(f"\n=== FULL ANSWERS ===")
    for r in results:
        print(f"\nQ: {r['q']}")
        print(f"Status: {r.get('status')} | Mem: {r.get('mem')} | Sources: {r.get('src')} | Time: {r.get('time')}s")
        print(f"A: {r.get('preview', '')}")
        if r.get('status') == 'OK':
            print(f"  [FULL: {r.get('len')} chars]")

    return results

results = asyncio.run(bench())

print(f"\n=== STEP 4: MEMORY VALIDATION ===")
print(f"Memory was injected in {sum(1 for r in results if r.get('mem'))}/10 queries")
print(f"Search service adds [STUDENT MEMORY CONTEXT] block when concept_ids are present in retrieved chunks")
print(f"Evidence: _get_memory_context() method at search_service.py:20 returns mastery/confusion/insight data")

db.close()
