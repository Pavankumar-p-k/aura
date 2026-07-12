"""
End-to-end memory system verification.
Tests: event logging, SM-2, confusion detection, insights, retrieval.
"""
import sys, json, uuid, time, asyncio
sys.path.insert(0, "apps/backend")
from fastapi.testclient import TestClient
from main import app
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from config import settings

client = TestClient(app)
STUDENT_ID = "00000000-0000-0000-0000-000000000000"
SUBJECT_ID = "00000000-0000-0000-0000-000000000001"
CONCEPT_ID = str(uuid.uuid4())

engine = create_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

def db_query(sql, params=None):
    db = SessionLocal()
    try:
        r = db.execute(text(sql), params or {})
        if r.returns_rows:
            return r.fetchall()
        db.commit()
        return []
    finally:
        db.close()

def heading(t):
    print(f"\n{'='*60}")
    print(f"  {t}")
    print(f"{'='*60}")

results = []

def test(name, fn):
    try:
        t0 = time.time()
        resp = fn()
        dt = time.time() - t0
        ok = resp.status_code in (200, 201)
        results.append((name, "PASS" if ok else "FAIL", dt, resp.status_code))
        tag = "OK" if ok else "FAIL"
        print(f"  [{tag}] {name:55s} {resp.status_code} ({dt:.1f}s)")
        if not ok:
            print(f"    {resp.text[:200]}")
        return resp
    except Exception as e:
        results.append((name, "ERROR", 0, 0))
        print(f"  [ERR] {name}: {e}")
        return None

# ===== 1. CREATE A CONCEPT =====
heading("STEP 1: Create concept (needed for mastery)")
resp = test("Create concept for testing", lambda: client.post(f"/api/graph/generate?subject_id={SUBJECT_ID}"))
# Just use the first concept from the graph
graph_resp = client.get(f"/api/graph/{SUBJECT_ID}")
if graph_resp.status_code == 200:
    data = graph_resp.json()
    nodes = data.get("nodes", [])
    print(f"  Graph has {len(nodes)} nodes, {len(data.get('edges',[]))} edges")
    if nodes:
        CONCEPT_ID = nodes[0]["id"]
        print(f"  Using concept: {nodes[0]['name']} ({CONCEPT_ID[:12]}...)")

# ===== 2. LOG EVENTS =====
heading("STEP 2: Log learning events")
events_to_log = [
    {"event_type": "concept_reviewed", "concept_id": CONCEPT_ID, "score": 0.8,
     "subject_id": SUBJECT_ID, "duration_seconds": 120},
    {"event_type": "concept_reviewed", "concept_id": CONCEPT_ID, "score": 0.9,
     "subject_id": SUBJECT_ID, "duration_seconds": 90},
    {"event_type": "concept_reviewed", "concept_id": CONCEPT_ID, "score": 0.95,
     "subject_id": SUBJECT_ID, "duration_seconds": 60},
]
for ev in events_to_log:
    test(f"POST event: {ev['event_type']}", lambda e=ev: client.post("/api/memory/event", json={
        "student_id": STUDENT_ID, **e
    }))
    time.sleep(0.5)  # Let background task complete

# ===== 2b. LOG FAILURE EVENT =====
heading("STEP 2b: Log failure events (for confusion detection)")
for i in range(3):
    test(f"POST failure event {i+1}/3", lambda: client.post("/api/memory/event", json={
        "student_id": STUDENT_ID,
        "event_type": "quiz_failed",
        "concept_id": CONCEPT_ID,
        "subject_id": SUBJECT_ID
    }))
    time.sleep(0.5)

# Wait for background tasks
time.sleep(3)

# ===== 3. VERIFY DB STATE =====
heading("STEP 3: Verify database state")
events = db_query("SELECT event_type, score, concept_id::text FROM learning_events WHERE student_id = :sid ORDER BY occurred_at", {"sid": STUDENT_ID})
print(f"  Learning events: {len(events)}")
for e in events:
    print(f"    {e.event_type:25s} score={e.score}")

records = db_query("SELECT score, interval_days, easiness_factor, total_review_count FROM mastery_records WHERE student_id = :sid", {"sid": STUDENT_ID})
print(f"  Mastery records: {len(records)}")
for r in records:
    print(f"    score={r.score:.2f} interval={r.interval_days}d ef={r.easiness_factor:.2f} reviews={r.total_review_count}")

patterns = db_query("SELECT consecutive_failures, detected_reason FROM confusion_patterns WHERE student_id = :sid", {"sid": STUDENT_ID})
print(f"  Confusion patterns: {len(patterns)}")
for p in patterns:
    print(f"    failures={p.consecutive_failures} reason='{p.detected_reason}'")

# ===== 4. TRIGGER INSIGHT GENERATION =====
heading("STEP 4: Generate memory insights")
test("POST /api/memory/generate-insights", lambda: client.get(f"/api/memory/generate-insights?student_id={STUDENT_ID}"))

insights = db_query("SELECT insight_type, surface_text, concept_id::text FROM memory_insights WHERE student_id = :sid", {"sid": STUDENT_ID})
print(f"  Memory insights: {len(insights)}")
for ins in insights:
    print(f"    {ins.insight_type:25s} text='{(ins.surface_text or '')[:80]}'")

# ===== 5. VERIFY READ ENDPOINTS =====
heading("STEP 5: Verify memory read endpoints")
test("GET /api/memory/review-queue", lambda: client.get(f"/api/memory/review-queue?student_id={STUDENT_ID}"))
test("GET /api/memory/insights", lambda: client.get(f"/api/memory/insights?student_id={STUDENT_ID}"))
test("GET /api/memory/velocity", lambda: client.get(f"/api/memory/velocity?student_id={STUDENT_ID}"))
test(f"GET /api/memory/concept/{CONCEPT_ID}", lambda: client.get(f"/api/memory/concept/{CONCEPT_ID}?student_id={STUDENT_ID}"))

# ===== 6. RAG WITH MEMORY CONTEXT =====
heading("STEP 6: RAG search (memory injection attempt)")
resp = test("POST /api/search/query", lambda: client.post("/api/search/query", json={
    "subject_id": SUBJECT_ID, "question": "What is virtual memory?"
}))
if resp:
    data = resp.json()
    print(f"  memory_injected: {data.get('memory_injected')}")
    print(f"  answer preview: {data.get('answer','')[:200]}")

# ===== SUMMARY =====
print(f"\n{'='*60}")
p = sum(1 for _,r,_,_ in results if r == "PASS")
f = sum(1 for _,r,_,_ in results if r == "FAIL")
e = sum(1 for _,r,_,_ in results if r == "ERROR")
print(f"  {p}/{len(results)} passed ({f} failed, {e} errors)")
print(f"{'='*60}")
for name, r, dt, code in results:
    tag = "OK" if r == "PASS" else "--"
    print(f"  {tag} {name:55s} {code}")
