import sys, json, asyncio
sys.path.insert(0, "apps/backend")
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

results = []

def test(name, fn):
    try:
        resp = fn()
        ok = resp.status_code in (200, 201)
        results.append((name, "PASS" if ok else "FAIL", resp.status_code, resp.text[:200]))
        print(f"  {'OK' if ok else 'FAIL'}: {name} ({resp.status_code})")
        if not ok:
            print(f"    {resp.text[:200]}")
    except Exception as e:
        results.append((name, "ERROR", 0, str(e)))
        print(f"  ERR: {name}: {e}")

# 1. Health
print("=== HEALTH ===")
test("GET /health", lambda: client.get("/health"))

# 2. Subjects
print("\n=== SUBJECTS ===")
test("GET /api/subjects", lambda: client.get("/api/subjects"))

sid = "00000000-0000-0000-0000-000000000001"
stu = "00000000-0000-0000-0000-000000000000"

# 3. Resources
print("\n=== RESOURCES ===")
test("GET /api/resources", lambda: client.get("/api/resources"))

# 4. RAG Search
print("\n=== RAG SEARCH ===")
test("POST /api/search/query", lambda: client.post("/api/search/query", json={
    "subject_id": sid, "question": "What is virtual memory?"
}))

# 5. Graph
print("\n=== CONCEPT GRAPH ===")
test(f"GET /api/graph/{sid}", lambda: client.get(f"/api/graph/{sid}"))

# 6. Memory
print("\n=== MEMORY ===")
test("GET review-queue", lambda: client.get(f"/api/memory/review-queue?student_id={stu}"))
test("GET insights", lambda: client.get(f"/api/memory/insights?student_id={stu}"))
test("GET velocity", lambda: client.get(f"/api/memory/velocity?student_id={stu}"))
test("POST event", lambda: client.post("/api/memory/event", json={
    "student_id": stu, "event_type": "question_asked"
}))

# Summary
print(f"\n{'='*50}")
p = sum(1 for _,r,_,_ in results if r == "PASS")
print(f"  {p}/{len(results)} passed")
print(f"{'='*50}")
for name, r, code, text in results:
    print(f"  {'OK' if r=='PASS' else '--'}: {name:45s} {code}")
    if r == "PASS":
        # Show a snippet
        try:
            j = json.loads(text)
            if isinstance(j, list):
                print(f"       -> list with {len(j)} items")
            elif isinstance(j, dict):
                keys = list(j.keys())[:4]
                print(f"       -> keys: {keys}")
                if 'answer' in j:
                    print(f"       -> answer: {j['answer'][:120]}")
                if 'nodes' in j:
                    print(f"       -> {len(j['nodes'])} nodes, {len(j.get('edges',[]))} edges")
                if 'status' in j:
                    print(f"       -> status: {j['status']}")
        except:
            print(f"       -> {text[:80]}")
