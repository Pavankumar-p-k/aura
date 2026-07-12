"""
STEP 2: OSTEP Validation
Evaluates concept extraction quality, dependency logic, graph connectedness.
"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'apps', 'backend'))

from sqlalchemy import text
from database import SessionLocal
from models import Concept, ConceptDependency, ResourceChunk, Resource
from config import settings
from qdrant_client import QdrantClient
import uuid

db = SessionLocal()
qdrant = QdrantClient(host=settings.QDRANT_HOST, port=settings.QDRANT_PORT)

print("=" * 70)
print("STEP 2: OSTEP VALIDATION — Concept Graph Quality")
print("=" * 70)

# Find which subject owns the chunks
print("\n--- Subject of Chunk-owning Resources ---")
resources = db.query(Resource).all()
for r in resources:
    chunk_count = db.query(ResourceChunk).filter(ResourceChunk.resource_id == r.id).count()
    qdrant_subject = None
    pts, _ = qdrant.scroll(collection_name='aura_resources', limit=100, with_payload=True, with_vectors=False)
    for p in pts:
        if p.payload and p.payload.get('resource_id') == str(r.id):
            qdrant_subject = p.payload.get('subject_id', '')
            break
    print(f"  Resource '{r.file_name}': DB subject={str(r.subject_id)[:24]}..., Qdrant subject={str(qdrant_subject)[:24] if qdrant_subject else 'N/A'}, chunks={chunk_count}")

# Check connectedness: find the actual subject used in Qdrant
print(f"\n--- Qdrant Subject ID ---")
pts, _ = qdrant.scroll(collection_name='aura_resources', limit=1, with_payload=True, with_vectors=False)
if pts and pts[0].payload:
    actual_subject = pts[0].payload.get('subject_id', '')
    print(f"  Actual subject_id in Qdrant: {actual_subject}")

# Get concepts for THIS subject
print(f"\n--- Concepts for Qdrant Subject ---")
if pts and pts[0].payload:
    actual_subject = pts[0].payload.get('subject_id', '')
    concepts = db.query(Concept).filter(Concept.subject_id == uuid.UUID(actual_subject)).all()
    print(f"  Total concepts: {len(concepts)}")
    for c in concepts:
        print(f"    {str(c.id)[:16]}... {c.name}")

# Graph connectedness
print(f"\n--- Graph Connectedness ---")
if pts and pts[0].payload:
    actual_subject = pts[0].payload.get('subject_id', '')
    sid = uuid.UUID(actual_subject)
    concepts = db.query(Concept).filter(Concept.subject_id == sid).all()
    concept_ids = [c.id for c in concepts]
    cid_set = set(concept_ids)

    deps = db.query(ConceptDependency).filter(
        ConceptDependency.from_concept_id.in_(concept_ids) if concept_ids else False
    ).all()
    # Filter to only within-subject deps
    deps_in = [d for d in deps if d.from_concept_id in cid_set and d.to_concept_id in cid_set]
    deps_out = [d for d in deps if d.from_concept_id in cid_set and d.to_concept_id not in cid_set]
    deps_incoming = [d for d in deps if d.to_concept_id in cid_set and d.from_concept_id not in cid_set]

    print(f"  Within-subject dependencies: {len(deps_in)}")
    print(f"  Outgoing edges to other subjects: {len(deps_out)}")
    print(f"  Incoming edges from other subjects: {len(deps_incoming)}")

    # Find isolated nodes (concepts with 0 within-subject dependencies)
    connected_ids = set()
    for d in deps_in:
        connected_ids.add(d.from_concept_id)
        connected_ids.add(d.to_concept_id)
    isolated = [c for c in concepts if c.id not in connected_ids]
    print(f"  Isolated nodes (0 in-subject deps): {len(isolated)}/{len(concepts)}")
    if isolated:
        print(f"  Examples: {[c.name for c in isolated[:10]]}")

    # Edge density
    n = len(concepts)
    max_possible = n * (n - 1)  # directed graph
    actual = len(deps_in)
    density = actual / max_possible if max_possible > 0 else 0
    print(f"  Edge density: {density:.6f} ({actual}/{max_possible})")

    # Duplicate check
    print(f"\n--- Duplicate Concept Names ---")
    name_counts = {}
    for c in concepts:
        name_counts[c.name] = name_counts.get(c.name, 0) + 1
    dups = {k: v for k, v in name_counts.items() if v > 1}
    if dups:
        print(f"  Duplicate names found:")
        for name, cnt in sorted(dups.items(), key=lambda x: -x[1])[:15]:
            print(f"    '{name}' appears {cnt} times")
    else:
        print(f"  No duplicate concept names (all unique)")

    # Meaningfulness check
    print(f"\n--- Concept Description Check (first 15) ---")
    for c in concepts[:15]:
        print(f"  {c.name}")

    # What concepts match the actual chunk content?
    print(f"\n--- Chunk Content → Concept Match ---")
    pts, _ = qdrant.scroll(collection_name='aura_resources', limit=20, with_payload=True, with_vectors=False)
    for p in pts:
        pl = p.payload or {}
        text_preview = pl.get('text_preview', '')[:100]
        cid = pl.get('concept_id', '')
        concept_name = "NONE"
        if cid:
            c = db.query(Concept).filter(Concept.id == uuid.UUID(cid)).first()
            if c:
                concept_name = c.name
        print(f"  [{concept_name}] {text_preview}")

db.close()
