"""Step 1: Qdrant Audit — exact API queries, no assumptions"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))
from config import settings
from qdrant_client import QdrantClient
import httpx

q = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT, check_compatibility=False)

# Collection info
col = q.get_collection("aura_resources")
print("=== COLLECTION INFO ===")
print(f"  name: aura_resources")
print(f"  status: {col.status}")
print(f"  points_count: {col.points_count}")
print(f"  indexed_vectors_count: {col.indexed_vectors_count}")
print(f"  segments_count: {col.segments_count}")

params = col.config.params
print(f"\n=== VECTOR CONFIG ===")
print(f"  vector_size: {params.vectors.size}")
print(f"  distance: {params.vectors.distance}")
print(f"  shard_number: {params.shard_number}")
print(f"  replication_factor: {params.replication_factor}")
print(f"  on_disk_payload: {params.on_disk_payload}")

hnsw = col.config.hnsw_config
print(f"\n=== HNSW CONFIG ===")
print(f"  m: {hnsw.m}")
print(f"  ef_construct: {hnsw.ef_construct}")
print(f"  full_scan_threshold: {hnsw.full_scan_threshold}")
print(f"  on_disk: {hnsw.on_disk}")

opt = col.config.optimizer_config
print(f"\n=== OPTIMIZER CONFIG ===")
print(f"  indexing_threshold: {opt.indexing_threshold}")
print(f"  deleted_threshold: {opt.deleted_threshold}")
print(f"  vacuum_min_vector_number: {opt.vacuum_min_vector_number}")

# Scroll all points
pts, next_pt = q.scroll(collection_name="aura_resources", limit=100, with_payload=True, with_vectors=False)
print(f"\n=== PAYLOAD SCHEMA (from {min(3, len(pts))} of {len(pts)} points) ===")
for p in pts[:3]:
    pl = p.payload or {}
    pid = str(p.id)[:12]
    print(f"  point {pid}:")
    for k, v in pl.items():
        val_str = str(v)[:80]
        print(f"    {k}: {type(v).__name__} = {val_str}")

# Vector sample
pts_v, _ = q.scroll(collection_name="aura_resources", limit=1, with_payload=False, with_vectors=True)
print(f"\n=== VECTOR SAMPLE ===")
if pts_v:
    v = pts_v[0].vector
    if isinstance(v, dict):
        for key, vec in v.items():
            print(f"  named '{key}': len={len(vec)}, first_5={vec[:5]}")
    else:
        print(f"  default: len={len(v)}, first_5={v[:5]}")

# Concept tag coverage
tagged = sum(1 for p in pts if p.payload and p.payload.get('concept_id', ''))
print(f"\n=== CONCEPT TAG COVERAGE ===")
print(f"  total_points: {len(pts)}")
print(f"  with_concept_id: {tagged}")
pct = tagged / len(pts) * 100 if len(pts) > 0 else 0
print(f"  pct_tagged: {pct:.1f}%")

concept_ids = {}
for p in pts:
    cid = (p.payload or {}).get('concept_id', '')
    if cid:
        concept_ids[cid] = concept_ids.get(cid, 0) + 1
print(f"  distinct_concept_ids: {len(concept_ids)}")
for cid, cnt in sorted(concept_ids.items()):
    print(f"    {cid[:20]}... : {cnt} points")

print(f"\n{'='*50}")
print(f"GATE: vectors >= 1500: {'PASS' if col.points_count >= 1500 else 'FAIL'} ({col.points_count}/1500)")
print(f"{'='*50}")
