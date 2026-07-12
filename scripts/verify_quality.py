import json, urllib.request, urllib.error, sys, time
from qdrant_client import QdrantClient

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
        return resp.status, json.loads(resp.read()), dt
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read()) if e.read() else {}, 0

def heading(t):
    print(f"\n{'='*70}")
    print(f"  {t}")
    print(f"{'='*70}")

# === Qdrant ===
heading("QDRANT STORAGE VERIFICATION")
qc = QdrantClient(host="localhost", port=6333)
info = qc.get_collection("aura_resources")
print(f"  Collection: aura_resources")
print(f"  Points:     {info.points_count}")
print(f"  Vector dim: {info.config.params.vectors.size}")
print(f"  Distance:   {info.config.params.vectors.distance}")

pts, _ = qc.scroll("aura_resources", limit=20, with_payload=True, with_vectors=False)
print(f"\n  All {len(pts)} points:")
for p in pts:
    pl = p.payload or {}
    txt = (pl.get('text','') or '')[:120].replace('\n',' | ')
    print(f"    [{p.id[:12]}] subj={str(pl.get('subject_id',''))[:12]} page={pl.get('page_number')} text='{txt}...'")

# === RAG Search ===
heading("RAG SEARCH VERIFICATION")
sid = "00000000-0000-0000-0000-000000000001"
questions = [
    "What is virtual memory?",
    "Explain processes in operating systems",
    "What is deadlock?"
]
for q in questions:
    print(f"\n  Q: {q}")
    status, data, dt = api("/api/search/query", "POST", {"subject_id": sid, "question": q})
    ans = data.get("answer","")[:300]
    src_count = len(data.get("sources", []))
    print(f"  A({dt:.1f}s): {ans}")
    print(f"  Sources: {src_count}")
    for s in data.get("sources", [])[:2]:
        print(f"    page={s.get('page_number')} preview='{s.get('text_preview','')[:60]}...'")

# === Graph ===
heading("CONCEPT GRAPH VERIFICATION")
status, data, dt = api(f"/api/graph/{sid}")
nodes = data.get("nodes", [])
edges = data.get("edges", [])
print(f"  Version: {data.get('version')}")
print(f"  Nodes:   {len(nodes)}")
print(f"  Edges:   {len(edges)}")
if nodes:
    print(f"\n  Sample nodes:")
    for n in nodes[:10]:
        desc = (n.get('description','') or '')[:60]
        print(f"    {n['name']:30s} diff={n.get('difficulty')} mastery={n.get('mastery')} desc='{desc}...'")
if edges:
    print(f"\n  Sample edges:")
    for e in edges[:5]:
        print(f"    {e['source'][:12]} -> {e['target'][:12]} conf={e.get('confidence')} reason='{e.get('reason','')[:40]}...'")

# === Memory ===
heading("MEMORY SYSTEM VERIFICATION")
stu = "00000000-0000-0000-0000-000000000000"
for endpoint in ["/api/memory/review-queue", "/api/memory/insights", "/api/memory/velocity"]:
    path = f"{endpoint}?student_id={stu}"
    status, data, dt = api(path)
    count = len(data) if isinstance(data, list) else 1
    print(f"  {endpoint:40s} ({dt:.1f}s): returned {count} items")
    if count > 0 and isinstance(data, list):
        print(f"    First item: {json.dumps(data[0], default=str)[:200]}")

print(f"\n{'='*70}")
print("  VERIFICATION COMPLETE")
print(f"{'='*70}")
