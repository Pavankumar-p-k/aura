import json, sys, urllib.request, urllib.error, time

BASE = "http://localhost:8000"

def api(path, method="GET", data=None, timeout=30):
    req = urllib.request.Request(BASE + path, method=method)
    if data is not None:
        req.data = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    try:
        t0 = time.time()
        resp = urllib.request.urlopen(req, timeout=timeout)
        dt = time.time() - t0
        text = resp.read().decode()
        return resp.status, json.loads(text) if text else {}, dt
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read()) if e.read() else {}, 0
    except Exception as e:
        return 0, {"error": str(e)}, 0

results = []

def test(name, fn):
    try:
        status, data, dt = fn()
        ok = status in (200, 201) and data is not None
        results.append((name, "PASS" if ok else "FAIL", status, dt, data))
        icon = "[OK]" if ok else "[FAIL]"
        timing = f"({dt:.1f}s)" if dt > 0 else ""
        print(f"  {icon} {name:55s} {status} {timing}")
        if not ok and isinstance(data, dict) and data.get("detail"):
            print(f"    {data['detail']}")
    except Exception as e:
        results.append((name, "ERROR", 0, 0, str(e)))
        print(f"  ! {name}: {e}")

# ===== TIER 1: Health & Subjects =====
print("=== TIER 1: Core Infrastructure ===")
test("GET /health", lambda: api("/health"))
test("GET /api/subjects", lambda: api("/api/subjects"))

# Get a subject with data
sid = None
try:
    s, d, _ = api("/api/subjects")
    if s == 200 and d:
        for subj in d:
            if "Operating Systems" in subj.get("name",""):
                sid = subj["id"]
                break
        if not sid:
            sid = d[0]["id"]
        print(f"  Using subject: {sid}")
except:
    pass

# ===== TIER 2: Resources =====
print("\n=== TIER 2: Resources ===")
test("GET /api/resources", lambda: api("/api/resources"))

rid = None
try:
    s, d, _ = api("/api/resources")
    if s == 200 and d:
        for r in d:
            if r["status"] == "READY":
                rid = r["id"]
                break
        if rid:
            test(f"GET /api/resources/{rid}", lambda: api(f"/api/resources/{rid}"))
except:
    pass

# ===== TIER 3: Qdrant Direct Check =====
print("\n=== TIER 3: Qdrant Storage ===")
try:
    from qdrant_client import QdrantClient
    qc = QdrantClient(host="localhost", port=6333)
    info = qc.get_collection("aura_resources")
    count = info.points_count
    print(f"  Qdrant collection 'aura_resources': {count} points")
    results.append(("Qdrant points exist", "PASS" if count > 0 else "FAIL", 200, 0, {"count": count}))
    
    if count > 0:
        pts, _ = qc.scroll("aura_resources", limit=3, with_payload=True, with_vectors=False)
        for p in pts:
            pl = p.payload or {}
            txt = (pl.get('text','') or '')[:60]
            sid_p = pl.get('subject_id','?')[:8]
            print(f"    point={p.id[:16]} subject={sid_p} text='{txt}...'")
except Exception as e:
    print(f"  Qdrant check error: {e}")
    results.append(("Qdrant points exist", "ERROR", 0, 0, str(e)))

# ===== TIER 4: RAG Search =====
print("\n=== TIER 4: RAG Search ===")
if sid and count > 0:
    test("POST /api/search/query (simple)", lambda: api("/api/search/query", "POST",
        {"subject_id": sid, "question": "What is virtual memory?"}))
    test("POST /api/search/query (specific)", lambda: api("/api/search/query", "POST",
        {"subject_id": sid, "question": "Explain paging in operating systems"}))
else:
    print("  SKIP: no data for RAG search")

# ===== TIER 5: Concept Graph =====
print("\n=== TIER 5: Concept Graph ===")
if sid:
    test("GET /api/graph/{subject_id}", lambda: api(f"/api/graph/{sid}"))

# ===== TIER 6: Memory System =====
print("\n=== TIER 6: Memory System ===")
stu_id = "00000000-0000-0000-0000-000000000000"
test("GET /api/memory/review-queue", lambda: api(f"/api/memory/review-queue?student_id={stu_id}"))
test("GET /api/memory/insights", lambda: api(f"/api/memory/insights?student_id={stu_id}"))
test("GET /api/memory/velocity", lambda: api(f"/api/memory/velocity?student_id={stu_id}"))
test("POST /api/memory/event", lambda: api("/api/memory/event", "POST", {
    "student_id": stu_id, "event_type": "question_asked",
    "concept_id": None, "subject_id": sid or stu_id
}))

# ===== SUMMARY =====
p = sum(1 for _,r,_,_,_ in results if r == "PASS")
f = sum(1 for _,r,_,_,_ in results if r == "FAIL")
e = sum(1 for _,r,_,_,_ in results if r == "ERROR")
print(f"\n{'='*50}")
print(f"  TOTAL: {len(results)} tests | PASS={p} FAIL={f} ERROR={e}")
print(f"{'='*50}")
for name, result, status, dt, data in results:
    icon = "[OK]" if result == "PASS" else "[FAIL]"
    print(f"  {icon} {name:55s} {status}")
