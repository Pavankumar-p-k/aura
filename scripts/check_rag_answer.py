import sys, json
sys.path.insert(0, "apps/backend")
from fastapi.testclient import TestClient
from main import app
client = TestClient(app)

sid = "00000000-0000-0000-0000-000000000001"

qs = [
    "What is virtual memory?",
    "Explain process scheduling",
    "What is deadlock?",
    "How does paging work?",
]

for q in qs:
    resp = client.post("/api/search/query", json={"subject_id": sid, "question": q})
    d = resp.json()
    ans = d.get("answer","")[:400]
    src = d.get("sources",[])
    print(f"\n=== {q} ===")
    print(f"  ANSWER: {ans}")
    print(f"  SOURCES ({len(src)}):")
    for s in src[:3]:
        print(f"    page={s['page_number']} resource={s['resource_id'][:12]}...")
    print()
